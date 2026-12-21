# Copyright (C) 2026 EMCS (Gremlin Ex (GEX) contributions)
#
# Written for Gremlin Ex by Muchimi
# Some portions are derived from the original 2019 Joystick Gremlin by Lionel Ott and other contributors.
#
# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU General Public License as published by
# the Free Software Foundation, either version 3 of the License, or
# (at your option) any later version.
#
# This program is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE. See the
# GNU General Public License for more details.
#
# You should have received a copy of the GNU General Public License
# along with this program. If not, see <https://www.gnu.org/licenses/>.
"""OSC receive-to-design-selection checks with real Qt and no sockets/devices.

Run: python tools/test_osc_input.py
Exercises the production receiver and editor highlight handler without rendering input rows.
"""

import ast
import copy
import enum
import json
import logging
import threading
import time
import unittest
from collections import OrderedDict
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import Mock, patch

from PySide6 import QtCore
from test_qt_marshalling import APP, flush_deletes

ROOT = Path(__file__).resolve().parents[1]


class ServiceImports(ast.NodeTransformer):
    def visit_Import(self, node):
        return None if all(alias.name.startswith("gremlin") for alias in node.names) else node

    def visit_ImportFrom(self, node):
        return None if node.module and node.module.startswith("gremlin") else node


def load_class(path, name, members, namespace, qobject=True):
    node = next(node for node in ast.parse((ROOT / path).read_bytes()).body
                if isinstance(node, ast.ClassDef) and node.name == name)
    node.body = [member for member in node.body if getattr(member, "name", None) in members]
    node.decorator_list = []
    node.bases = [ast.Attribute(value=ast.Name(id="QtCore", ctx=ast.Load()), attr="QObject", ctx=ast.Load())] if qobject else []
    module = ast.Module(body=[ast.ImportFrom(module="__future__", names=[ast.alias(name="annotations")], level=0), node], type_ignores=[])
    exec(compile(ast.fix_missing_locations(ServiceImports().visit(module)), path, "exec"), namespace)
    return namespace[name]


def load_function(path, name, namespace):
    node = next(node for node in ast.parse((ROOT / path).read_bytes()).body
                if isinstance(node, ast.FunctionDef) and node.name == name)
    exec(compile(ast.Module(body=[node], type_ignores=[]), path, "exec"), namespace)
    return namespace[name]


import sys

if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from gremlin.input_types import InputType
from gremlin.osc_triggers import (
    MessageConditionSample,
    OscPulse,
    OscTrigger,
    OscTriggerEvent,
    OscTriggerState,
    default_trigger,
    is_number,
    message_condition_matches,
)
from gremlin.telemetry import TelemetryArgument, TelemetryCommand, TelemetryHub, TelemetrySource
from gremlin.types import EventSourceType

CONFIG = NS(verbose_mode_osc=False, highlight_enabled=True, highlight_input_buttons=True,
            highlight_input_axis=True, highlight_autoswitch=False,
            osc_no_arg_autorelease=False, verbose_mode_exec=False)
STATE = NS(is_running=False, runtime_mode="Default", current_mode="Default", osc_tab_guid="osc",
           is_highlighting_suspended=Mock(return_value=False))
SERVICES = NS(config=NS(Configuration=lambda: CONFIG), shared_state=STATE,
              base_classes=NS(PickleTarget=type("PickleTarget", (), {})),
              util=NS(get_guid=lambda: "event"))
SERVICES.input_devices = NS(callback_registry=NS(registry={}))
NSPACE = dict(QtCore=QtCore, enum=enum, InputType=InputType, EventSourceType=EventSourceType, TelemetryHub=TelemetryHub,
              MessageConditionSample=MessageConditionSample,
              OscPulse=OscPulse, OscTriggerEvent=OscTriggerEvent, OscTriggerState=OscTriggerState,
              default_trigger=default_trigger, is_number=is_number,
              gremlin=SERVICES, time=time, threading=threading, json=json, copy=copy,
              syslog=logging.getLogger("osc-input-checks"))
SERVICES.util.scale_to_range = load_function("gremlin/util.py", "scale_to_range", NSPACE)
Identifier = load_class("gremlin/ui/osc_device.py", "OscInputItem", {
    "InputMode", "CommandMode", "toMessageKey", "trigger_key",
}, NSPACE)
Event = load_class("gremlin/event_handler.py", "Event",
                   {"__init__", "identifier", "getInputType", "set_extra_data"}, NSPACE, qobject=False)
AxisValues = load_class("gremlin/event_handler.py", "AxisValues", {"__init__"}, NSPACE, qobject=False)
SERVICES.event_handler = NS(Event=Event, AxisValues=AxisValues)
NSPACE["OscDeviceTabWidget"] = NS(device_guid="osc")
load_class("gremlin/repeater.py", "PulseWorker", {"__init__", "start", "stop", "_invoke_callback", "_run"}, NSPACE, qobject=False)
Client = load_class("gremlin/ui/osc_device.py", "InputOscClient", {
    "_handle_osc_message_received", "_mapped_inputs", "_osc_mapping_snapshot", "_telemetry_message", "_telemetry_cleared",
    "_add_osc_mapping", "registerInput",
    "_record_condition_message",
    "_clear_trigger_state", "_process_triggers", "_emit_trigger_event", "_telemetry_mode_changed", "_expire_telemetry_inputs",
    "_autorelease_callback", "_process_trigger_sample", "_update_trigger_pulse", "_trigger_pulse_phase", "_release_trigger_pulse",
}, NSPACE)
Callback = load_class("gremlin/execution_graph.py", "ContainerCallback", {"__call__"}, NSPACE, qobject=False)
Editor = load_class("gremlinEx.py", "GremlinUi", {"_highlight_osc_input", "_input_id_matches"}, NSPACE)


class Bus(QtCore.QObject):
    osc_event = QtCore.Signal(object)
    joystick_event_ui = QtCore.Signal(object)
    vjoy_output_event_ui = QtCore.Signal(object)
    profile_stop = QtCore.Signal()
    shutdown = QtCore.Signal()


class Input(Identifier):
    def __init__(self, message, mode=None, source_index=0):
        super().__init__()
        self.message = message
        self.mode = mode or self.InputMode.Button
        self.source_index = source_index
        self.message_key = self.toMessageKey(self.CommandMode.Message, message, source_index)
        self.autoRelease = False
        self.autorelease_delay = 0
        self._axis_values = []
        self.button_value = False

    def setButtonValue(self, value):
        self.button_value = value


class OscInputTests(unittest.TestCase):
    def setUp(self):
        self.qt_errors = []
        self.exception_hook = patch.object(sys, "excepthook", lambda kind, value, tb: self.qt_errors.append(value))
        self.exception_hook.start()
        STATE.is_running = False
        STATE.is_highlighting_suspended.return_value = False
        CONFIG.highlight_enabled = CONFIG.highlight_input_buttons = CONFIG.highlight_input_axis = True
        CONFIG.highlight_autoswitch = False
        self.bus = Bus()
        SERVICES.event_handler.EventListener = lambda: self.bus
        SERVICES.util.safeJoin = lambda thread: thread.join(timeout=1)
        self.editor = Editor()
        self.editor.config = CONFIG
        self.editor._tabswitch_needed = Mock(return_value=False)
        self.editor._find_tab_index = Mock(return_value=0)
        self.view = NS(getSelectedWidget=Mock(return_value=None))
        self.editor.getRegisteredWidget = Mock(return_value=NS(inputItemListView=self.view))
        self.editor._select_input_handler = Mock(side_effect=self.assert_gui_thread)
        self.bus.osc_event.connect(self.editor._highlight_osc_input)
        self.events = []
        self.bus.osc_event.connect(self.events.append, QtCore.Qt.ConnectionType.QueuedConnection)
        self.client = Client()
        self.client._event_listener = self.bus
        self.client._event_handler = Mock()
        self.client._osc_map = {}
        self.client._osc_map_lock = threading.Lock()
        self.client._state_data = {}
        self.client._verbose = False
        self.client._started = True
        self.client._trigger_states = {}
        self.client._trigger_lock = threading.RLock()
        self.client._condition_messages = OrderedDict()

    def tearDown(self):
        workers = [worker for state in self.client._trigger_states.values() for _, worker in state.pulses.values()]
        for items in self.client._osc_map.values():
            for item in items:
                self.client._clear_trigger_state(item, emit_release=False)
        for worker in workers:
            worker.stop()
        for obj in (self.client, self.editor, self.bus):
            obj.deleteLater()
        flush_deletes()
        self.exception_hook.stop()
        self.assertEqual(self.qt_errors, [])

    def assert_gui_thread(self, *args, **kwargs):
        self.assertTrue(QtCore.QThread.isMainThread())

    def add_input(self, message, source_index=0, mode=None):
        identifier = Input(message, source_index=source_index, mode=mode)
        self.client._osc_map.setdefault(identifier.message_key, []).append(identifier)
        return identifier

    def add_trigger_input(self, address, rules=(), source_index=0, mode=None, limits=(0.0, 1.0), *, telemetry=True, registered=True):
        if mode is None and rules:
            mode = Identifier.InputMode.Trigger
        item = Input(address, source_index=source_index, mode=mode)
        if telemetry and registered:
            path = address[1:].partition("/")[2]
            TelemetryHub().register_command(address, TelemetryCommand(path, path, (TelemetryArgument("Value", "number"),)))
        item.profile_mode = STATE.current_mode
        item.is_telemetry = telemetry
        item.triggers = rules
        item.min_range, item.max_range = limits
        item.message_key = item.trigger_key(address, source_index, item.mode, telemetry, rules, *limits)
        self.client._osc_map.setdefault(item.message_key, []).append(item)
        return item

    def test_telemetry_lookup_uses_snapshot_when_a_mapping_is_registered(self):
        address = "/test-flight/snapshot"
        first = self.add_trigger_input(address)
        new = self.add_trigger_input(address, source_index=1)
        del self.client._osc_map[new.message_key]
        original_command = TelemetryHub.command

        def command(hub, name):
            self.client.registerInput(NS(input_id=new))
            return original_command(hub, name)

        with patch.object(TelemetryHub, "command", command):
            self.assertEqual(self.client._mapped_inputs(address, telemetry=True), [first])

        self.assertEqual(self.client._mapped_inputs(address, telemetry=True), [first, new])

    def test_unregistered_game_command_does_not_dispatch(self):
        item = self.add_trigger_input("/test-flight/unregistered", registered=False)
        self.client._telemetry_message(item.message, (1,))
        APP.processEvents()
        self.assertEqual(self.events, [])

    def test_low_altitude_mapping_presses_once_and_rearms(self):
        STATE.is_running = True
        address = "/test-flight/altitude/agl-ft"
        warning = self.add_trigger_input(address, (OscTrigger(0, "below", "500", offset=25),))
        hub = TelemetryHub()
        hub.events().message_received.connect(self.client._telemetry_message, QtCore.Qt.ConnectionType.QueuedConnection)
        hub.events().address_cleared.connect(self.client._telemetry_cleared, QtCore.Qt.ConnectionType.QueuedConnection)
        source = TelemetrySource("test-flight")
        for altitude in (700, 499, 450, 501, 524, 525, 499):
            source.send_message(address, altitude)
        source.clear()
        APP.processEvents()
        APP.processEvents()
        self.assertEqual([(event.is_pressed, event.raw_value) for event in self.events], [
            (True, 499), (False, 525), (True, 499), (False, None),
        ])
        self.assertTrue(all(event.identifier is warning for event in self.events))
        self.assertFalse(warning.button_value)
        self.assertNotIn(warning.message_key, self.client._state_data)
        self.events.clear()
        self.receive(address, [1])
        self.assertEqual(self.events, [])

    def test_telemetry_axis_and_text_match_use_selected_argument(self):
        axis = self.add_trigger_input("/test-flight/altitudes",
                                      source_index=1, mode=Identifier.InputMode.Axis, limits=(0.0, 1000.0))
        gear = self.add_trigger_input("/test-space/gear", (OscTrigger(0, "equals", "deployed"),))
        self.client._telemetry_message(axis.message, (50, 750))
        self.client._telemetry_message(gear.message, ("initializing",))
        self.client._telemetry_message(gear.message, ("deployed",))
        self.client._telemetry_message(gear.message, ("retracted",))
        APP.processEvents()
        self.assertEqual([(event.identifier, event.value) for event in self.events], [(axis, 0.5), (gear, True), (gear, False)])

    def test_udp_conditions_combine_boolean_state_across_arguments(self):
        item = self.add_trigger_input("/flight", (
            OscTrigger(0, "inside", "100", "200"),
            OscTrigger(1, "outside", "-10", "10"),
            OscTrigger(2, "different", "ready"),
        ), telemetry=False)
        for args in ((90, 0, "ready"), (100, 0, "ready"), (201, 11, "ready"),
                     (201, 0, "starting"), (201, 0, "ready")):
            self.receive(item.message, args)
        self.assertEqual([(event.data, event.value) for event in self.events], [(0, True), (2, False)])

    def test_numeric_offset_and_text_change_can_send_custom_payloads(self):
        item = self.add_trigger_input("/flight", (
            OscTrigger(0, "changed", offset=5, output="raw"),
            OscTrigger(1, "text_changed", output="number", output_value=42),
            OscTrigger(2, "above", "20", output="false"),
        ), telemetry=False)
        for args in ((100, "gate A", 0), (102, "gate A", 0), (104, "gate B", 0), (105, "gate B", 25)):
            self.receive(item.message, args)
        self.assertEqual([(event.data, event.value, event.is_pressed) for event in self.events], [
            (0, 100, True), (1, 42, True), (0, 105, True), (2, False, False),
        ])
        execute = Mock()
        with patch.dict(NSPACE, {"ExecutionContext": lambda: NS(execute_node=execute)}):
            with patch.object(SERVICES, "actions", NS(Value=lambda value: NS(current=value)), create=True):
                callback = Callback()
                callback._physical_button = None  # The test loads only __call__ for this OSC binding.
                callback.first_run = False
                callback.container_node = NS(ExecutionPoint=lambda: "action")
                callback(self.events[1])
        self.assertEqual(execute.call_args.args[2].current, 42)

    def test_udp_axis_uses_its_saved_range_and_ignores_identical_samples(self):
        item = self.add_input("/altitude", mode=Identifier.InputMode.Axis)
        item.min_range, item.max_range = -1000, 3000
        for value in (-2000, 1000, 1000, 3000):
            self.receive(item.message, (value,))
        self.assertEqual([event.value for event in self.events], [-1.0, 0.0, 1.0])

    def test_received_trigger_dispatches_empty_and_repeated_packets_with_raw_history(self):
        item = self.add_trigger_input("/sample", (OscTrigger(condition="received"),), telemetry=False)
        for args in ((), ("unchanged", 3.5), ("unchanged", 3.5)):
            self.receive(item.message, args)
        presses = [event for event in self.events if event.is_pressed]
        self.assertEqual(len(presses), 3)
        samples = [event.extra_data["message_condition_sample"] for event in presses]
        self.assertEqual([sample.args for sample in samples], [(), ("unchanged", 3.5), ("unchanged", 3.5)])
        self.assertEqual([sample.previous for sample in samples], [None, (), ("unchanged", 3.5)])
        self.assertTrue(all(sample.source == "osc" for sample in samples))
        self.assertEqual([event.is_pressed for event in self.events], [True, False] * 3)

    def test_telemetry_condition_history_is_removed_when_a_reading_clears(self):
        item = self.add_trigger_input("/test-flight/condition-history", (OscTrigger(condition="received"),))
        self.client._process_triggers(item, (0.5,), telemetry=True)
        self.client._telemetry_message(item.message, (1.5,))
        self.client._telemetry_message(item.message, (2.5,))
        self.client._telemetry_cleared(item.message)
        self.client._telemetry_message(item.message, (3.5,))
        APP.processEvents()
        samples = [event.extra_data["message_condition_sample"] for event in self.events if event.is_pressed]
        self.assertEqual([sample.previous for sample in samples], [None, (1.5,), None])
        self.assertTrue(all(sample.source == "telemetry" for sample in samples))

    def test_message_conditions_use_the_selected_argument_and_inclusive_range(self):
        for comparison, value, previous, expected in (
            ("received", (), None, True),
            ("changed", ("new", "left"), ("old", "left"), False),
            ("changed", ("name", "right"), ("name", "left"), True),
            ("changed", ("name", "right"), None, False),
            ("pressed", (0, -2.0), None, True),
            ("released", (2, 0.0), None, True),
            ("released", (2,), None, False),
            ("inside", (0, 1.25), None, True),
            ("inside", (0, True), None, False),
            ("range_enter", (0, 0.25), (0, 0.2), True),
            ("range_enter", (0, 0.25), (0, "unknown"), False),
            ("range_exit", (0, 1.3), (0, 1.25), True),
        ):
            with self.subTest(comparison=comparison, value=value, previous=previous):
                self.assertEqual(message_condition_matches(comparison, 1, 0.25, 1.25, value, previous), expected)

    def test_only_trigger_mode_uses_custom_rules(self):
        rules = (OscTrigger(0, "above", "500"),)
        button = self.add_trigger_input("/shared", rules, mode=Identifier.InputMode.Button, telemetry=False)
        trigger = self.add_trigger_input("/shared", rules, telemetry=False)
        for value in (1, 600, 1, 0):
            self.receive("/shared", (value,))
        self.assertEqual([(event.identifier, event.value) for event in self.events], [
            (button, True), (trigger, True), (trigger, False), (button, False),
        ])

    def test_telemetry_gate_directions_and_threshold_contact(self):
        address = "/test-flight/gate-height"
        any_gate = self.add_trigger_input(address, (OscTrigger(0, "gate", "500"),))
        rising = self.add_trigger_input(address, (OscTrigger(0, "gate_up", "500", output="raw"),))
        falling = self.add_trigger_input(address, (OscTrigger(0, "gate_down", "500", output="number", output_value=42),))
        for value in (480, 500, 500, 499, 500, 510, 520, 500, 490):
            self.client._telemetry_message(address, (value,))
        APP.processEvents()
        self.assertEqual([(event.identifier, event.raw_value, event.value) for event in self.events], [
            (any_gate, 510, True), (any_gate, 510, False), (rising, 510, 510), (rising, 510, False),
            (any_gate, 490, True), (any_gate, 490, False), (falling, 490, 42), (falling, 490, False),
        ])
        self.assertFalse(any_gate.button_value or rising.button_value or falling.button_value)

    def test_gate_resets_after_invalid_samples(self):
        address = "/test-flight/gate-reset"
        self.add_trigger_input(address, (OscTrigger(0, "gate", "0.5"),))
        for args in ((0,), (True,), (1,), ("unknown",), (0,), (float("nan"),), (1,), (), (0,), (1,)):
            self.client._telemetry_message(address, args)
        APP.processEvents()
        self.assertEqual([(event.raw_value, event.is_pressed) for event in self.events], [(1, True), (1, False)])
        for target in ("", "text", "nan", "inf"):
            self.assertIsNotNone(OscTrigger(0, "gate", target).validate())

    def test_gate_does_not_release_an_active_condition_state(self):
        item = self.add_trigger_input("/hold-and-gate", (
            OscTrigger(0), OscTrigger(1, "gate_up", "500"),
        ), telemetry=False)
        for args in ((1, 490), (1, 510), (0, 520)):
            self.receive(item.message, args)
        self.assertEqual([(event.data, event.is_pressed) for event in self.events], [(0, True), (1, True), (0, False)])

    def test_range_entries_and_exits_use_inclusive_bounds_and_explicit_outputs(self):
        address = "/test-flight/range"
        self.add_trigger_input(address, (
            OscTrigger(0, "range_enter", "100", "200", output="press"),
            OscTrigger(0, "range_exit", "100", "200", output="release"),
        ))
        for value in (150, 201, 200, 199, 100, 99, 98, 100):
            self.client._telemetry_message(address, (value,))
        APP.processEvents()
        self.assertEqual([(event.raw_value, event.value, event.is_pressed) for event in self.events], [
            (201, 0, False), (200, 1, True), (99, 0, False), (100, 1, True),
        ])
        self.assertTrue(all(type(event.value) is int for event in self.events))

    def test_range_enter_hold_releases_on_exit(self):
        address = "/test-flight/range-hold"
        self.add_trigger_input(address, (OscTrigger(0, "range_enter", "100", "200", output="hold"),))
        for value in (150, 99, 100, 200, 201):
            self.client._telemetry_message(address, (value,))
        APP.processEvents()
        self.assertEqual([(event.raw_value, event.is_pressed) for event in self.events], [(100, True), (201, False)])

    def test_gate_pulse_finishes_without_another_reading(self):
        address = "/test-flight/gate-pulse"
        self.add_trigger_input(address, (OscTrigger(0, "gate_up", "500", output="pulse", delay_ms=40),))
        self.client._telemetry_message(address, (490,))
        self.client._telemetry_message(address, (510,))
        self.wait_for_events(2)
        self.assertEqual([(event.value, event.is_pressed) for event in self.events], [(1, True), (0, False)])
        self.assertEqual([event.extra_data["message_condition_sample"].previous for event in self.events], [(490,), (490,)])

    def test_repeated_pulses_stop_when_the_reading_leaves_the_range(self):
        address = "/test-flight/range-repeat"
        self.add_trigger_input(address, (
            OscTrigger(0, "range_enter", "100", "200", output="pulse_repeat", delay_ms=20, interval_ms=15),
        ))
        self.client._telemetry_message(address, (90,))
        self.client._telemetry_message(address, (120,))
        self.wait_for_events(3)
        self.client._telemetry_message(address, (210,))
        self.wait_for_events(4)
        count = len(self.events)
        time.sleep(0.060)
        APP.processEvents()
        self.assertEqual(len(self.events), count)
        self.assertEqual([event.value for event in self.events[:4]], [1, 0, 1, 0])
        self.assertFalse(self.events[-1].is_pressed)

    def test_telemetry_clear_releases_an_active_repeat_and_resets_its_range(self):
        address = "/test-flight/repeat-clear"
        item = self.add_trigger_input(address, (
            OscTrigger(0, "range_enter", "100", "200", output="pulse_repeat", delay_ms=500, interval_ms=15),
        ))
        self.client._telemetry_message(address, (90,))
        self.client._telemetry_message(address, (120,))
        self.wait_for_events(1)
        _, worker = self.client._trigger_states[item.message_key].pulses[0]
        self.client._telemetry_cleared(address)
        worker.stop()
        self.client._telemetry_message(address, (120,))
        APP.processEvents()
        self.assertEqual([(event.value, event.is_pressed) for event in self.events], [(1, True), (0, False)])
        self.assertFalse(item.button_value)

    def wait_for_events(self, count):
        deadline = time.monotonic() + 1
        while len(self.events) < count and time.monotonic() < deadline:
            APP.processEvents()
            time.sleep(0.002)
        self.assertGreaterEqual(len(self.events), count)

    def test_trigger_mode_without_rules_does_not_dispatch(self):
        item = self.add_trigger_input("/empty", mode=Identifier.InputMode.Trigger, telemetry=False)
        self.receive(item.message, (1,))
        self.assertEqual(self.events, [])

    def test_legacy_change_and_argument_free_autorelease(self):
        self.add_input("/change", mode=Identifier.InputMode.OnChange)
        self.receive("/change", (0,))
        self.receive("/change", (0,))
        self.assertEqual([event.value for event in self.events], [0, 0])
        self.events.clear()
        button = self.add_input("/pulse")
        button.autoRelease = True
        button.autorelease_delay = 10
        self.receive("/pulse", ())
        deadline = time.monotonic() + 0.5
        while len(self.events) < 2 and time.monotonic() < deadline:
            APP.processEvents()
            time.sleep(0.005)
        self.assertEqual([event.value for event in self.events], [True, False])

    def assert_selection(self, message_key):
        self.editor._select_input_handler.assert_called_once_with(
            "osc", InputType.OpenSoundControl, message_key,
            force_switch=True, extra_data={"source": "osc_highlight"},
        )

    def receive(self, message, values):
        errors = []

        def send():
            try:
                self.client._handle_osc_message_received(message, values)
            except Exception as err:
                errors.append(err)

        worker = threading.Thread(target=send)
        worker.start()
        worker.join()
        self.assertEqual(errors, [])
        APP.processEvents()

    def test_press_requests_off_page_input_on_gui_thread(self):
        identifier = self.add_input("/vtol_toggle")
        self.receive("/vtol_toggle", [1.0])
        self.assert_selection("/vtol_toggle")
        self.assertIs(self.events[0].identifier, identifier)

    def test_second_parameter_input_is_matched_and_selected(self):
        other = self.add_input("/select")
        identifier = self.add_input("/select", source_index=1)
        self.receive("/select", [0.0, 1.0])
        self.assert_selection("/select 1")
        self.assertFalse(self.editor._input_id_matches(NS(input_id=other, message_key=other.message_key), "/select 1"))
        self.assertTrue(self.editor._input_id_matches(NS(input_id=identifier, message_key=identifier.message_key), "/select 1"))
        self.assertIs(self.events[-1].identifier, identifier)
        self.assertEqual(self.events[-1].raw_value, 1.0)

    def test_suspended_design_highlighting_does_not_select(self):
        self.add_input("/select")
        STATE.is_highlighting_suspended.return_value = True
        self.receive("/select", [1.0])
        self.editor._select_input_handler.assert_not_called()

    def test_disabled_button_highlighting_does_not_select(self):
        self.add_input("/select")
        CONFIG.highlight_input_buttons = False
        self.receive("/select", [1.0])
        self.editor._select_input_handler.assert_not_called()

    def test_button_release_does_not_select(self):
        self.add_input("/select")
        self.receive("/select", [0.0])
        self.editor._select_input_handler.assert_not_called()

    def test_unrelated_address_does_not_select(self):
        self.add_input("/select", source_index=1)
        self.receive("/select/other", [0.0, 1.0])
        self.editor._select_input_handler.assert_not_called()
        self.assertEqual(self.events, [])

    def test_detected_axis_selects_input_and_keeps_parameter_value(self):
        identifier = self.add_input("/axis", source_index=1, mode=Identifier.InputMode.Axis)
        self.receive("/axis", [0.0, 0.75])
        self.assert_selection("/axis 1")
        self.assertIs(self.events[0].identifier, identifier)
        self.assertEqual(self.events[0].raw_value, 0.75)
        self.assertEqual(self.events[0].value, 0.5)

    def test_suspended_axis_highlighting_does_not_select(self):
        self.add_input("/axis", mode=Identifier.InputMode.Axis)
        STATE.is_highlighting_suspended.return_value = True
        self.receive("/axis", [0.75])
        self.editor._select_input_handler.assert_not_called()

    def test_runtime_message_still_emits_event_without_selecting_design_row(self):
        identifier = self.add_input("/select", source_index=1)
        STATE.is_running = True
        self.receive("/select", [0.0, 1.0])
        self.editor._select_input_handler.assert_not_called()
        self.assertIs(self.events[0].identifier, identifier)
        self.assertTrue(self.events[0].is_pressed)

    def test_change_mode_input_selects_on_zero_value(self):
        identifier = self.add_input("/change", mode=Identifier.InputMode.OnChange)
        self.receive("/change", [0.0])
        self.assert_selection("/change")
        self.assertIs(self.events[0].identifier, identifier)
        self.assertEqual(self.events[0].value, 0.0)

    def test_other_device_tab_respects_auto_switch(self):
        self.add_input("/vtol_toggle")
        self.editor._tabswitch_needed.return_value = True
        self.receive("/vtol_toggle", [1.0])
        self.editor._select_input_handler.assert_not_called()

        CONFIG.highlight_autoswitch = True
        self.receive("/vtol_toggle", [0.0])
        self.receive("/vtol_toggle", [1.0])
        self.assert_selection("/vtol_toggle")

    def test_already_selected_visible_row_does_not_refresh(self):
        identifier = self.add_input("/vtol_toggle")
        self.view.getSelectedWidget.return_value = NS(selected=True, input_item=identifier)
        self.receive("/vtol_toggle", [1.0])
        self.editor._select_input_handler.assert_not_called()


if __name__ == "__main__":
    unittest.main()
