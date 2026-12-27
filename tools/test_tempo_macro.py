"""Hardware-free regressions for TempoEx button chaining and macro state migration."""

import sys
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import Mock, patch
from uuid import uuid4

from lxml import etree
from PySide6 import QtCore, QtWidgets

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import dinput
import gremlin.base_profile
from action_plugins.macro import Macro, MacroActionEditor
from container_plugins.tempoEx import TempoExContainerFunctor
from gremlin import event_handler, execution_graph, joystick_handling, shared_state, util
from gremlin.actions import Value
from gremlin.input_types import InputType
from gremlin.macro import StateAction
from gremlin.types import DeviceType
from gremlin.ui import state_device


class ButtonChainingTests(unittest.TestCase):
    def setUp(self):
        self.guid = util.to_guid(str(uuid4()))
        self.queued = []
        listener = event_handler.EventListener.klass
        self.listener = listener.__new__(listener)
        QtCore.QObject.__init__(self.listener)
        el = self.listener
        el._profile_started = True
        el._verbose_vjoy = el._verbose_vjoy_extra = el._verbose_dinput = el._verbose_dinput_extra = False
        el._vjoy_events = {}
        el._vjoy_button_lock = threading.RLock()
        el._valid_device_map = {self.guid: True}
        el.js = NS(inputIgnored=Mock(return_value=False), getVirtualAsInput=Mock(return_value=True))
        el._dinput_event_filter = Mock(return_value=False)
        el._enqueue_joystick_event = self.queued.append
        el._verbose_queue = False
        device = NS(device_guid=self.guid, device_type=DeviceType.VJoy, is_virtual=True, vjoy_id=1, disabled=False)
        self.enterContext(patch.object(joystick_handling, "getDevice", return_value=device))
        self.enterContext(patch.object(joystick_handling, "joystick_initialized", return_value=True))
        self.enterContext(patch.object(joystick_handling, "vjoy_guid_from_id", return_value=self.guid))
        self.enterContext(patch.object(shared_state, "current_profile", NS(settings=el.js)))
        self.enterContext(patch.object(shared_state, "is_joystick_suspended", False))

    def output(self, pressed):
        self.listener._handle_vjoy_event(event_handler.VjoyEvent(1, InputType.JoystickButton, 1, pressed))

    def native(self, pressed):
        self.listener.process_joystick_input(NS(
            device_guid=self.guid, input_type=dinput.InputType.Button, input_index=1, value=int(pressed),
        ))

    def test_mixed_reports_deliver_each_edge_once_even_when_a_native_release_is_missing(self):
        self.native(True)
        self.output(True)
        self.output(False)
        self.native(True)
        self.output(True)
        self.native(False)
        self.output(False)
        self.assertEqual([e.is_pressed for e in self.queued], [True, False, True, False])
        self.assertTrue(all(e.is_virtual and e.value == e.is_pressed for e in self.queued))

    def test_output_only_ignored_and_stopped_devices_do_not_trigger_mappings(self):
        self.listener.js.getVirtualAsInput.return_value = False
        self.output(True)
        self.listener.js.getVirtualAsInput.return_value = True
        self.listener.js.inputIgnored.return_value = True
        self.output(True)
        self.listener.js.inputIgnored.return_value = False
        self.listener._profile_started = False
        self.output(True)
        self.assertEqual(self.queued, [])

    def test_tempo_long_press_on_release_replays_original_value_without_native_echo(self):
        f = TempoExContainerFunctor.__new__(TempoExContainerFunctor)
        QtCore.QObject.__init__(f)
        pending = []
        f._timers = NS(active=True, schedule=lambda delay, callback: pending.append(callback), cancel=Mock())
        f.container = NS(activate_on="release")
        f.activate_on = "release"
        f.long_enabled = f.valid = True
        f.verbose = f.dtap_enabled = f.chain_long = False
        f.long_press_timer = f.short_press_timer = f.last_trigger = f.trigger_mode = None
        f.delay, f.autorelease_delay = 0.5, 0.25
        f.long_timeout = f.long_index = 0
        f.long_nodes = [object()]

        def execute(node, event, value, extra_data):
            self.assertEqual(event.value, event.is_pressed)
            self.assertEqual(value.is_pressed, event.is_pressed)
            self.assertEqual(value.current, event.is_pressed)
            self.output(value.current)

        with patch.object(execution_graph, "ExecutionContext", return_value=NS(execute_node=execute)):
            for pressed in (True, False):
                event = event_handler.Event(InputType.JoystickButton, 7, self.guid, is_pressed=pressed, value=pressed)
                f.process_event(event, Value(pressed, is_pressed=pressed))
                pending.pop(0)()
        self.assertEqual([e.is_pressed for e in self.queued], [True, False])


class MacroStateTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication(["macro-state", "-platform", "offscreen"])

    def setUp(self):
        self.state = NS(id=str(uuid4()), key="Cruise")
        self.states = Mock()
        self.states.getState.return_value = self.state
        self.states.getStateById.return_value = None
        self.enterContext(patch.object(state_device, "StateData", return_value=self.states))

    def test_mixed_legacy_and_current_steps_survive_save_and_reload(self):
        xml = etree.fromstring(b"""<macro><properties/><actions>
            <state key="Cruise" value="True"/><state key="Cruise" value="False"/>
            <state key="Cruise" value="1"/><state key="Cruise" value="0"/>
            <state key="Cruise" action=" Toggle " value="False"/>
            <state key="Cruise" action="press" value="False"/>
            <state key="Cruise" action="release" value="True"/>
            <state key="Cruise" action="" value="True"/>
        </actions></macro>""")
        expected = ["press", "release", "press", "release", "toggle", "press", "release", "press"]
        for _ in range(2):
            macro = NS()
            Macro._parse_xml(macro, xml)
            self.assertEqual([step.action for step in macro.sequence], expected)
            self.assertTrue(all(step.state is self.state for step in macro.sequence))
            xml = Macro._generate_xml(macro)
        self.states.register.assert_not_called()

    def test_opening_editor_keeps_toggle_and_unresolved_target(self):
        self.states.getStates.return_value = {"Cruise": self.state}
        missing_id = str(uuid4())
        xml = etree.fromstring(f'<macro><actions><state id="{missing_id}" action="toggle"/></actions></macro>')
        macro = NS()
        with self.assertLogs("system", level="WARNING"):
            Macro._parse_xml(macro, xml)
        step = macro.sequence[0]
        parent = QtWidgets.QWidget()
        self.addCleanup(parent.deleteLater)
        editor = NS(model=NS(get_entry=lambda index: step), index=NS(row=lambda: 0),
                    action_layout=QtWidgets.QVBoxLayout(parent), ui_elements={},
                    _state_changed=Mock(), _state_mode_changed=Mock(), setStateDescription=Mock())
        editor.populate_state_selector = lambda action: MacroActionEditor.populate_state_selector(editor, action)
        MacroActionEditor._state_ui(editor)
        self.assertTrue(editor.ui_elements["state_toggle"].isChecked())
        self.assertEqual(editor.state_selector.currentIndex(), -1)
        self.assertIsNone(step.state)
        saved = Macro._generate_xml(macro).find("actions/state")
        self.assertEqual(saved.get("id"), util.write_guid(missing_id))
        self.assertEqual(saved.get("action"), "toggle")

    def test_legacy_serialized_value_and_explicit_toggle(self):
        step = StateAction()
        data = step.__getstate__()
        del data["action"]
        data["value"] = False
        step.__setstate__(data)
        self.assertEqual(step.action, "release")
        data["action"] = "toggle"
        step.__setstate__(data)
        self.assertEqual(step.action, "toggle")
        self.assertIsNone(step.value)


if __name__ == "__main__":
    unittest.main()
