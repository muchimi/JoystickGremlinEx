"""Hardware-free regression checks for mapping editors and trigger routing."""

import sys
import unittest
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import Mock, call, patch

from PySide6 import QtWidgets

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from gremlin import base_profile, gamepad_handling, joystick_handling, remote
from gremlin.input_item import _ContainerTabs
from gremlin.input_types import InputType
from gremlin.types import GamePadOutput
from gremlin.ui.axis_calibration import CalibrationData, CalibrationDialogEx
from gremlin.ui.deadzone import DeadzoneWidget
from gremlin.ui.joystick_device import JoystickConditionWidget
from action_plugins.map_to_gamepad import MapToGamepad, MapToGamepadFunctor, MapToGamepadWidget
from vigem.vigem_gamepad import VX360Gamepad


class MappingEditorTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

    def test_condition_grab_and_live_preview_follow_calibration(self):
        editor = NS(condition=NS(device_guid="stick", input_id=1, input_type=InputType.JoystickAxis),
                    isVisible=lambda: True, _update_range_state=Mock(),
                    lower_widget=Mock(), upper_widget=Mock())
        editor._axis_value = lambda: JoystickConditionWidget._axis_value(editor)
        with (patch.object(joystick_handling, "get_axis", return_value=0.75),
              patch.object(joystick_handling, "get_curved_axis", return_value=-0.75)):
            for enabled, expected in ((True, -0.75), (False, 0.75)):
                editor.condition.use_calibrated_data = enabled
                JoystickConditionWidget._grab_low(editor)
                JoystickConditionWidget._grab_high(editor)
                JoystickConditionWidget._preview_axis(editor, NS(is_axis=True, device_guid="stick", identifier=1))
                editor.lower_widget.setValue.assert_called_with(expected)
                editor.upper_widget.setValue.assert_called_with(expected)
                editor._update_range_state.assert_called_with(expected)

    def test_hidden_conditions_do_not_expand_actions(self):
        tabs = _ContainerTabs()
        tabs.setTabPosition(QtWidgets.QTabWidget.East)
        for title, height in (("Actions", 70), ("Conditions", 700)):
            page = QtWidgets.QWidget()
            page.setMinimumHeight(height)
            tabs.addTab(page, title)
        for index in (0, 1, 0):
            tabs.setCurrentIndex(index)
            for size in (tabs.minimumSizeHint(), tabs.sizeHint()):
                self.assertEqual(size.height() >= 700, index == 1)

    def test_inverted_deadzone_edits_round_trip(self):
        data = CalibrationData()
        data.inverted = True
        widget = DeadzoneWidget(data)
        editor = NS(action_data=data, _deadzone_widget=widget)
        editor._deadzone_coordinates = lambda values: CalibrationDialogEx._deadzone_coordinates(editor, values)
        widget.changed.connect(lambda: CalibrationDialogEx._deadzone_changed(editor))
        for centered, original, displayed in (
            (True, [-0.9, -0.1, 0.2, 0.7], [-0.7, -0.2, 0.1, 0.9]),
            (False, [-0.9, 0.7], [-0.7, 0.9]),
        ):
            data.centered = centered
            widget.isCentered = centered
            data.deadzone = original
            self.assertEqual(editor._deadzone_coordinates(data.deadzone), displayed)
            widget.setValues(displayed)
            widget.left_lower._widget.setText("-0.65")
            widget.left_lower._widget.returnPressed.emit()
            self.assertEqual(data.deadzone, original[:-1] + [0.65])
            self.assertEqual(editor._deadzone_coordinates(data.deadzone)[0], -0.65)

    def test_saved_button_mapping_drives_only_the_selected_xbox_trigger(self):
        # Use the actual Xbox report methods without attaching a ViGEm device.
        class ReportPad:
            left_trigger = VX360Gamepad.left_trigger
            right_trigger = VX360Gamepad.right_trigger
            left_trigger_float = VX360Gamepad.left_trigger_float
            right_trigger_float = VX360Gamepad.right_trigger_float

            def get_index(self):
                return 3

        pad = ReportPad()
        pad.report = VX360Gamepad.get_default_report(pad)
        pad.update = Mock()
        action = NS(tag=MapToGamepad.tag, device_index=0, output_mode=GamePadOutput.NotSet,
                    get_input_type=lambda: InputType.JoystickButton, notifyContentChanged=Mock())
        editor = NS(action_data=action, output_widget=QtWidgets.QWidget(), setEnabled=Mock(),
                    device_selector=QtWidgets.QComboBox(), output_selector=QtWidgets.QComboBox())
        with patch.object(gamepad_handling, "_gamepad_devices", {2: pad}):
            MapToGamepadWidget._populate_ui(editor)
            self.assertEqual(editor.device_selector.currentData(), 2)
            for label, expected in (("Left Trigger", (255, 0)), ("Right Trigger", (0, 255))):
                editor.output_selector.setCurrentText(label)
                MapToGamepadWidget._output_mode_changed(editor)
                node = MapToGamepad._generate_xml(action)
                restored = NS(sendFlags=lambda: (True, False))
                MapToGamepad._parse_xml(restored, node)
                self.assertEqual(restored.device_index, 2)
                for pressed, result in ((True, expected), (False, (0, 0))):
                    event = NS(force_remote=False, is_axis=False, is_pressed=pressed)
                    MapToGamepadFunctor.process_event(NS(action_data=restored), event, NS(current=pressed))
                    self.assertEqual((pad.report.bLeftTrigger, pad.report.bRightTrigger), result)
                    self.assertEqual(pad.report.wButtons, 0)
            self.assertEqual(pad.update.call_count, 4)

    def test_button_triggers_local_remote_and_analog(self):
        action = NS(device_index=0, sendFlags=lambda: (True, True), get_input_type=lambda: InputType.JoystickButton)
        editor = NS(action_data=action, output_widget=QtWidgets.QWidget(), setEnabled=Mock(),
                    device_selector=QtWidgets.QComboBox(), output_selector=QtWidgets.QComboBox())
        pad = Mock()
        pad.get_index.return_value = 1
        with (patch.object(gamepad_handling, "gamepadDevices", return_value=[pad]),
              patch.object(gamepad_handling, "getGamepad", return_value=pad),
              patch.object(remote, "remote_client") as client):
            for mode, send in ((GamePadOutput.LeftTrigger, pad.left_trigger_float),
                               (GamePadOutput.RightTrigger, pad.right_trigger_float)):
                action.output_mode = mode
                MapToGamepadWidget._populate_ui(editor)
                self.assertEqual(editor.output_selector.currentData(), mode)
                for axis, pressed, current in ((False, True, True), (False, False, False), (True, False, 0.0)):
                    event = NS(force_remote=False, is_axis=axis, is_pressed=pressed)
                    MapToGamepadFunctor.process_event(editor, event, NS(current=current))
                self.assertEqual(send.call_args_list, [call(1.0), call(0.0), call(0.5)])
                self.assertEqual(client.send_gamepad_axis.call_args_list, [call(0, mode, v) for v in (1.0, 0.0, 0.5)])
                client.reset_mock()
            self.assertEqual(pad.update.call_count, 6)
            client.send_gamepad_button.assert_not_called()
