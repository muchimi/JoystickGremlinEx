"""Replay DirectInput's paired position events with deterministic timers."""

import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from PySide6.QtCore import QObject

from container_plugins.tempo import InputType, TempoContainer, TempoContainerFunctor
from container_plugins.tempoEx import TempoExContainer, TempoExContainerFunctor
from gremlin.actions import Value
from gremlin.event_handler import Event
from gremlin.input_item import ActionSelector, ContainerSelector
from action_plugins.map_to_vjoy import VjoyAction, VjoyRemap


class RecordingHat:
    def __init__(self, hat_id, outputs):
        self.hat_id = hat_id
        self.outputs = outputs

    def set_direction(self, direction):
        self.outputs.append((self.hat_id, direction))

    direction = property(fset=set_direction)


class TempoHatTests(unittest.TestCase):
    def setUp(self):
        self.pending = []
        self.outputs = []
        self.position = (0, 0)
        context = self.enterContext(patch("gremlin.execution_graph.ExecutionContext"))
        context.return_value.execute_node.side_effect = self.record
        self.remaps = {}

    def connect_virtual_hats(self):
        # Exercise Virtual Remap through the output-device boundary without a driver.
        self.enterContext(patch("gremlin.event_handler.EventListener"))
        self.enterContext(patch("gremlin.joystick_handling.VirtualDeviceUsageState"))
        config = self.enterContext(patch("gremlin.config.Configuration")).return_value
        config.verbose_mode_vjoy = config.verbose_mode_joystick = False
        target = self.enterContext(patch("gremlin.joystick_handling.get_output_target"))
        target.return_value.device.get_hat_input_ids.return_value = [1, 2, 3]
        output = self.enterContext(patch("gremlin.joystick_handling.get_output_device"))
        output.return_value.hat.side_effect = lambda index: RecordingHat(index, self.outputs)
        for index in (1, 2, 3):
            action = MagicMock(action_mode=VjoyAction.VJoyHat, virtual_device=None, virtual_id=1,
                               vjoy_hat_id=index, vjoy_input_id=1, button_range_min=-1, button_range_max=1)
            action.get_input_type.return_value = InputType.JoystickHat
            action.sendFlags.return_value = (True, False)
            self.remaps[index] = VjoyRemap.functor(action)

    def record(self, node, event, value, extra_data):
        if event.event_type == InputType.JoystickHat:
            self.assertEqual(event.value, value.current)
            self.assertTrue(self.remaps[node].process_event(event, value, extra_data))
        else:
            self.outputs.append((node, event.is_pressed))

    def configure(self, cls, mode="release"):
        # Skip profile/UI initialization, keeping the real gesture and dispatch methods.
        f = self.functor = cls.__new__(cls)
        QObject.__init__(f)
        f._timers = SimpleNamespace(active=True, schedule=self.schedule, cancel=self.pending.remove)
        f.valid = f.short_enabled = f.long_enabled = True
        f.short_nodes, f.long_nodes, f.dtap_nodes = [1], [2], [3]
        f.short_index = f.long_index = f.dtap_index = 0
        f.chain_short = f.chain_long = f.chain_double = True
        f.long_timeout = 0
        f.switch_on_press = f.verbose = f.hat_active = False
        f.dtap_enabled = f.waiting_second_tap = False
        f.timer = f.short_press_timer = f.long_press_timer = None
        f.trigger_mode = f.last_trigger = f.event_press = None
        f.delay, f.autorelease_delay, f.dtap_delay = 0.5, 0.25, 0.2
        f.container = SimpleNamespace(activate_on=mode)
        f.activate_on = mode

    def schedule(self, delay, callback):
        timer = (delay, callback)
        self.pending.append(timer)
        return timer

    def fire(self, expected_delay):
        delay, callback = self.pending.pop(0)
        self.assertEqual(delay, expected_delay)
        callback()

    def move(self, position):
        for direction, pressed in ((self.position, False), (position, True)):
            event = Event(InputType.JoystickHat, 1, None, value=direction, is_pressed=pressed)
            self.functor.process_event(event, Value(direction))
        self.position = position

    def test_hat_containers_and_virtual_remap_available(self):
        with patch("gremlin.plugin_manager.ContainerPlugins") as plugins:
            plugins.return_value.repository = {c.tag: c for c in (TempoContainer, TempoExContainer)}
            selector = SimpleNamespace(is_axis=False)
            self.assertEqual(ContainerSelector._valid_container_list(selector, InputType.JoystickHat), ["Tempo", "TempoEx"])
        with patch("gremlin.plugin_manager.ActionPlugins") as actions, patch("gremlin.config.Configuration"):
            actions.return_value.repository = {VjoyRemap.tag: VjoyRemap}
            self.assertIn(VjoyRemap.name, ActionSelector._valid_action_list(selector, InputType.JoystickHat))
        container = SimpleNamespace(input_item=SimpleNamespace(input_type=InputType.JoystickHat))
        self.assertEqual(TempoExContainer.get_input_type(container), InputType.JoystickHat)

    def test_tap_cancels_long_timer(self):
        self.connect_virtual_hats()
        for cls in (TempoContainerFunctor, TempoExContainerFunctor):
            with self.subTest(cls=cls):
                self.configure(cls)
                self.outputs.clear()
                self.move((0, 1))
                self.move((0, 0))
                if cls is TempoContainerFunctor:
                    self.fire(0)
                self.fire(0.25)
                self.assertEqual(self.outputs, [(1, (0, 1)), (1, (0, 0))])
                self.assertFalse(self.pending)

    def test_hold_tracks_direction_until_center(self):
        self.connect_virtual_hats()
        for cls in (TempoContainerFunctor, TempoExContainerFunctor):
            with self.subTest(cls=cls):
                self.configure(cls, "press")
                self.outputs.clear()
                self.move((0, 1))
                self.move((1, 1))
                self.fire(0.5)
                self.move((1, 0))
                self.move((0, 0))
                self.assertEqual(self.outputs, [(2, (1, 1)), (2, (1, 0)), (2, (0, 0))])
                self.assertFalse(self.pending)

    def test_alternating_gestures_use_separate_virtual_hats(self):
        self.connect_virtual_hats()
        for cls in (TempoContainerFunctor, TempoExContainerFunctor):
            with self.subTest(cls=cls):
                self.configure(cls, "press")
                self.outputs.clear()
                for direction, hold in [((0, 1), False), ((-1, -1), True), ((1, 0), False)]:
                    self.move(direction)
                    if hold:
                        self.fire(0.5)
                    self.move((0, 0))
                    if not hold:
                        if cls is TempoContainerFunctor:
                            self.fire(0)
                        self.fire(0.25)
                self.assertEqual(self.outputs, [
                    (1, (0, 1)), (1, (0, 0)),
                    (2, (-1, -1)), (2, (0, 0)),
                    (1, (1, 0)), (1, (0, 0)),
                ])
                self.assertFalse(self.pending)

    def test_tempoex_hold_on_release(self):
        self.connect_virtual_hats()
        self.configure(TempoExContainerFunctor)
        self.move((-1, 0))
        self.fire(0.5)
        self.assertFalse(self.outputs)
        self.move((0, 0))
        self.fire(0.25)
        self.assertEqual(self.outputs, [(2, (-1, 0)), (2, (0, 0))])
        self.assertFalse(self.pending)

    def test_tempoex_double_tap(self):
        self.connect_virtual_hats()
        self.configure(TempoExContainerFunctor)
        self.functor.dtap_enabled = True
        for _ in range(2):
            self.move((1, 0))
            self.move((0, 0))
        self.fire(0.25)
        self.assertEqual(self.outputs, [(3, (1, 0)), (3, (0, 0))])
        self.assertFalse(self.pending)

    def test_tempoex_button_hold_without_double_tap(self):
        self.configure(TempoExContainerFunctor)
        for pressed in (True, False):
            event = Event(InputType.JoystickButton, 1, None, value=pressed, is_pressed=pressed)
            self.functor.process_event(event, Value(pressed))
            if pressed:
                self.fire(0.5)
        self.fire(0.25)
        self.assertEqual(self.outputs, [(2, True), (2, False)])
        self.assertFalse(self.pending)
