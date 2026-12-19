"""Hardware-free checks for button dispatch and hold key ownership."""

import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

import gremlin.base_profile
from gremlin import event_handler, execution_graph, keyboard
from gremlin.input_types import InputType
from gremlin.types import DeviceType
from action_plugins.map_to_keyboard_ex import KeyboardOutputMode, MapToKeyboardExFunctor


class ButtonEventIsolationTests(unittest.TestCase):
    def test_interleaved_reports_are_deduplicated_by_device_and_button(self):
        state = object.__new__(event_handler.DInputState.klass)
        state._data = {}

        event = SimpleNamespace(input_type=InputType.JoystickButton)
        def report(device, button, pressed):
            event.device_guid, event.input_index, event.value = device, button, pressed
            return state.shouldProcess(event)

        for button in (8, 26, 28):
            self.assertTrue(report("right", button, 1))
        for button in (26, 28):
            self.assertFalse(report("right", button, 1))
            self.assertTrue(report("left", button, 1))
            self.assertTrue(report("right", button, 0))
            self.assertFalse(report("right", button, 0))
            self.assertTrue(report("right", button, 1))
        state.reset()
        self.assertTrue(report("right", 26, 1))

    def test_target_and_overlay_events_cannot_run_physical_button_actions(self):
        container = Mock(spec=gremlin.input_item.AbstractContainer)
        container.input_item = SimpleNamespace(
            device_type=DeviceType.Joystick, input_type=InputType.JoystickButton, device_guid="right", input_id=26,
        )
        with (
            patch.object(execution_graph, "ContainerExecutionGraph"),
            patch.object(execution_graph, "ExecutionContext") as context,
            patch.object(gremlin.config, "Configuration", return_value=SimpleNamespace(verbose_mode_exec=False)),
        ):
            callback = execution_graph.ContainerCallback(container, Mock(spec=execution_graph.ExecutionGraphNode))
            execute = context.return_value.execute_node
            for kind, guid, index in (
                (InputType.OverlayButton, "panel", 26),
                (InputType.JoystickButton, "right", 8),
                (InputType.JoystickButton, "left", 26),
            ):
                callback(event_handler.Event(kind, index, guid, is_pressed=True, override_input_type=InputType.JoystickButton))
            execute.assert_not_called()
            callback(event_handler.Event(InputType.JoystickButton, 26, "right", is_pressed=True))
            execute.assert_called_once()

    def test_overlay_slider_preserves_signed_axis_value(self):
        container = Mock(spec=gremlin.input_item.AbstractContainer)
        container.input_item = SimpleNamespace(device_type=None)
        with (
            patch.object(execution_graph, "ContainerExecutionGraph"),
            patch.object(execution_graph, "ExecutionContext") as context,
            patch.object(gremlin.config, "Configuration", return_value=SimpleNamespace(verbose_mode_exec=False)),
        ):
            callback = execution_graph.ContainerCallback(container, Mock(spec=execution_graph.ExecutionGraphNode))
            callback(event_handler.Event(InputType.OverlayButton, 1, "panel", is_axis=True, value=-0.625,
                                         override_input_type=InputType.JoystickAxis))
            self.assertEqual(context.return_value.execute_node.call_args.args[2].current, -0.625)

    def test_hold_only_releases_a_key_it_pressed(self):
        key = SimpleNamespace(is_mouse=False)
        functor = SimpleNamespace(
            action_data=SimpleNamespace(mode=KeyboardOutputMode.Hold, invert_input=False, sendFlags=lambda: (True, False)),
            output_enabled=True, has_keys=True, use_macros=False, _hold_keys=[], _press_keys=[key], _release_keys=[key],
            target_hwnd=0, client_list=[], extra_data=None,
        )
        with (
            patch.object(keyboard, "send_key_down") as down,
            patch.object(keyboard, "send_key_up") as up,
            patch.object(gremlin.config, "Configuration", return_value=SimpleNamespace(verbose_mode_keyboard=False)),
        ):
            for pressed in (False, True, True, False, False):
                event = SimpleNamespace(is_pressed=pressed, is_virtual_button=False, extra_data={})
                MapToKeyboardExFunctor.process_event(functor, event, pressed)
            down.assert_called_once()
            up.assert_called_once()
