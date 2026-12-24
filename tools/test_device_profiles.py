"""Hardware-free checks for shared joystick and gamepad labels."""

import json
import os
import tempfile
import unittest
import uuid
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6 import QtWidgets
from gremlin import base_profile, device_profiles as profiles
from gremlin.input_types import InputType
from gremlin.types import DeviceType
from gremlin.ui.joystick_device import DeviceNamesDialog
import dinput


class DeviceProfilesTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        self.enterContext(patch("gremlin.util.script_path", return_value=str(root)))
        self.enterContext(patch("gremlin.util.userprofile_path", return_value=str(root / "user")))
        profiles._index.cache_clear()
        self.addCleanup(profiles._index.cache_clear)
        self.default = root / "device profiles" / "1234-00AB.json"
        self.user = root / "user" / "device profiles" / self.default.name
        self.default.parent.mkdir()
        self.default.write_text(json.dumps({"name": "Stick", "axes": {"6": "Twist"}, "buttons": {"6": "Fire"}}))
        self.left = self.device("Alpha")
        self.right = self.device("Beta")

    def device(self, name):
        d = dinput.DeviceSummary()
        d.device_guid = str(uuid.uuid4())
        d.name = name
        d.device_type = DeviceType.Joystick
        d.vendor_id, d.product_id = 0x1234, 0xAB
        d.data["axis_names"] = {6: "RZ"}
        d.axis_count = 1
        d.axis_id_map = {6: 1}
        d.linear_id_map = {1: 6}
        return d

    def test_hat_positions_share_the_parent_name(self):
        self.left.hat_count = self.right.hat_count = 2
        self.default.write_text(json.dumps({"hats": {"1": "View"}}))
        profiles._index.cache_clear()
        self.assertEqual(self.left.get_button_name(1000), "View Center")
        self.assertEqual(self.left.get_button_name(2002), "Hat 2 North-East")
        dialog = DeviceNamesDialog(self.left, SimpleNamespace(input_type=InputType.JoystickButton, input_id=1002))
        self.assertEqual((dialog.section, dialog.input_id), ("hats", 1))
        dialog.control_name.setText("Trim")
        with patch.object(dialog, "_save_position"):
            dialog.accept()
        self.assertEqual(self.right.get_hat_input_name(1), "Trim")
        self.assertEqual(self.right.get_button_name(1002), "Trim North-East")
        self.assertEqual(self.right.get_button_name(1000), "Trim Center")
        self.assertNotIn("buttons", json.loads(self.user.read_text()))
        dialog = DeviceNamesDialog(self.right, SimpleNamespace(input_type=InputType.JoystickHat, input_id=1))
        self.assertEqual(dialog.control_name.text(), "Trim")
        dialog.control_name.clear()
        with patch.object(dialog, "_save_position"):
            dialog.accept()
        self.assertEqual(self.left.get_button_name(1002), "View North-East")

    def test_shared_names_and_individual_sticks(self):
        self.assertEqual(self.left.get_axis_name(6), "RZ (Twist)")
        profiles.save(self.left, "buttons", 6, "Flight", "Left", "Trigger")
        self.assertEqual(profiles.device_label(self.left), "Alpha (Left)")
        self.assertEqual(profiles.device_label(self.right), "Beta (Flight)")
        self.assertEqual(self.right.get_button_name(6), "Button 6 (Trigger)")
        self.assertEqual(self.right.get_axis_name(6), "RZ (Twist)")
        self.assertNotIn("axes", json.loads(self.user.read_text()))
        profiles.save(self.right, "axes", 6, "Flight", "Right", "Yaw")
        profiles.save(self.left, "buttons", 6, "", "", "  ")
        self.assertEqual(self.left.get_button_name(6), "Button 6 (Fire)")
        self.assertEqual(self.left.get_axis_name(6), "RZ (Yaw)")
        self.assertEqual(profiles.device_label(self.left), "Alpha (Stick)")
        self.assertEqual(profiles.device_label(self.right), "Beta (Right)")
        self.right.product_id += 1
        self.assertEqual(self.right.get_button_name(6), "Button 6")
        self.right.device_type = DeviceType.VJoy
        self.assertIsNone(profiles.model(self.right))

    def test_bad_override_preserved(self):
        self.user.parent.mkdir(parents=True)
        self.user.write_text("broken")
        with self.assertLogs("system", "ERROR"):
            self.assertEqual(self.left.get_button_name(6), "Button 6 (Fire)")
        with self.assertLogs("system", "ERROR"), self.assertRaises(ValueError):
            profiles.save(self.left, "buttons", 6, "", "", "Other")
        self.assertEqual(self.user.read_text(), "broken")

    def test_renamed_profiles_and_edits(self):
        shipped = self.default.with_name("Factory stick.json")
        shipped.write_text(json.dumps({"vendor_id": "1234", "product_id": "00ab", "name": "Factory", "axes": {"6": "Roll"}}))
        self.default.unlink()
        self.user.parent.mkdir(parents=True)
        custom = self.user.with_name("My flight gear.json")
        custom.write_text(json.dumps({"vendor_id": 0x1234, "product_id": 0xAB, "buttons": {"6": "Launch"}}))
        with self.assertNoLogs("system", "WARNING"):
            self.assertEqual(profiles.device_label(self.left), "Alpha (Factory)")
            self.assertEqual(self.left.get_button_name(6), "Button 6 (Launch)")
            profiles.save(self.left, "buttons", 6, "", "", "Release")
            self.assertEqual(self.left.get_axis_name(6), "RZ (Roll)")
        self.assertFalse(self.user.exists())
        data = json.loads(custom.read_text())
        self.assertEqual(data["buttons"]["6"], "Release")
        self.assertEqual((data["vendor_id"], data["product_id"]), ("0x1234", "0x00AB"))

    def test_duplicate_in_same_folder(self):
        other = self.default.with_name("000 copy.json")
        other.write_text(json.dumps({"vendor_id": "0x1234", "product_id": "0x00AB", "name": "Other"}))
        with self.assertLogs("system", "WARNING") as messages:
            self.assertEqual(profiles.device_label(self.left), "Alpha (Stick)")
            self.assertEqual(self.left.get_button_name(6), "Button 6 (Fire)")
        self.assertEqual(len(messages.output), 1)
        for text in ("Duplicate", self.default.name, other.name):
            self.assertIn(text, messages.output[0])

    def test_misnamed_file_is_not_overwritten(self):
        self.user.parent.mkdir(parents=True)
        other = '{"vendor_id":"1234","product_id":"00AC","name":"Other"}'
        self.user.write_text(other)
        self.right.product_id = 0xAC
        with self.assertLogs("system", "WARNING") as messages:
            self.assertEqual(profiles.device_label(self.right), "Beta (Other)")
            self.assertEqual(profiles.device_label(self.left), "Alpha (Stick)")
            with self.assertRaises(ValueError):
                profiles.save(self.left, "buttons", 6, "", "", "Launch")
        self.assertIn("conflict", messages.output[0])
        self.assertEqual(self.user.read_text(), other)

    def test_conflicting_fields_are_rejected(self):
        self.user.parent.mkdir(parents=True)
        for invalid in (
            '{"vendor_id":"1234","product_id":"00AB","xinput_subtype":"gamepad"}',
            '{"buttons":{"6":"Fire","6":"Jump"}}',
            '{"product_id":"00AB"}',
        ):
            profiles._index.cache_clear()
            self.user.write_text(invalid)
            with self.assertLogs("system", "ERROR"):
                self.assertEqual(self.left.get_button_name(6), "Button 6 (Fire)")

    def test_gamepad_dialog(self):
        self.left.setGamepad(True)
        item = SimpleNamespace(input_type=InputType.JoystickButton, input_id=6)
        dialog = DeviceNamesDialog(self.left, item)
        self.assertEqual(dialog.control_name.placeholderText(), "Fire")
        dialog.control_name.setText("Launch")
        dialog.model_name.setText("Pad")
        with patch.object(dialog, "_save_position"):
            dialog.accept()
        self.assertEqual(self.right.get_button_name(6), "Button 6 (Launch)")
        self.assertEqual(profiles.device_label(self.left), "Alpha (Pad)")
        self.assertEqual(self.left.name, "Alpha")

    def test_clear_buttons_only_clear_their_own_field(self):
        from gremlin.ui.ui_common import QDataDialogButtonBox

        profiles.save(self.left, "axes", 6, "Model", "Left", "Yaw")
        item = SimpleNamespace(input_type=InputType.JoystickAxis, input_id=6)
        dialog = DeviceNamesDialog(self.left, item)
        fields = [dialog.model_name, dialog.instance_name, dialog.control_name]
        expected = ["Model", "Left", "Yaw"]
        for index, field in enumerate(fields):
            clear = next(button for button in dialog.findChildren(QtWidgets.QPushButton) if getattr(button, "data", None) is field)
            self.assertFalse(clear.icon.isNull())
            clear.click()
            expected[index] = ""
            self.assertEqual([entry.text() for entry in fields], expected)
            self.assertEqual(profiles.device_label(self.left), "Alpha (Left)")
        buttons = dialog.findChild(QDataDialogButtonBox)
        with patch.object(dialog, "_save_position"):
            next(b for b in buttons.buttons() if buttons.buttonRole(b) == buttons.ButtonRole.AcceptRole).click()
        self.assertEqual(profiles.device_label(self.left), "Alpha (Stick)")
        self.assertEqual(self.left.get_axis_name(6), "RZ (Twist)")

    def test_cancel_keeps_defaults(self):
        item = SimpleNamespace(input_type=InputType.JoystickAxis, input_id=6)
        dialog = DeviceNamesDialog(self.left, item)
        dialog.control_name.setText("Discard")
        with patch.object(dialog, "_save_position"):
            dialog.reject()
        self.assertFalse(self.user.exists())
        self.assertEqual(self.left.get_axis_name(6), "RZ (Twist)")

    def test_delivered_layouts(self):
        root = Path(__file__).resolve().parents[1]
        with patch("gremlin.util.script_path", return_value=str(root)):
            for key, axes, count in (
                ("044F-0404", "12367", 32), ("044F-0407", "1234567", 31),
                ("3344-80CB", "123457", 31), ("3344-40CB", "123457", 31),
                ("XInput-Gamepad", "123456", 10), ("045E-02FF", "12345", 10),
                ("045E-02D1", "12345", 10), ("045E-028E", "12345", 10),
            ):
                with self.subTest(key=key):
                    data = profiles._load(key, False)
                    self.assertEqual(profiles._profile_key(Path("renamed.json"), data), key)
                    self.assertEqual(set(data["axes"]), set(axes))
                    self.assertEqual(set(data["buttons"]), {str(i + 1) for i in range(count)})
            self.left.vendor_id = self.left.product_id = 0
            self.assertIsNone(profiles.model(self.left))
            self.left.device_guid = "6456d62099d947b0ad7621ffedf4ae00"
            self.assertIsNone(profiles.model(self.left))
            self.left.setGamepad(True)
            self.assertEqual(profiles.model(self.left), "XInput-Gamepad")
            self.assertEqual(self.left.get_button_name(1), "Button 1 (A)")
            self.assertEqual(self.left.get_axis_name(6), "RZ (Right trigger)")
            profiles.save(self.left, "buttons", 1, "", "", "Jump")
            saved = self.user.with_name("XInput-Gamepad.json")
            self.assertEqual(json.loads(saved.read_text())["xinput_subtype"], "gamepad")
            saved.rename(self.user.with_name("My pad.json"))
            profiles._index.cache_clear()
            self.assertEqual(self.left.get_button_name(1), "Button 1 (Jump)")

    def test_reports_use_effective_names(self):
        from gremlin.input_item import InputItem
        from gremlin.profile_statistics import _Collector, InputBinding
        from gremlin.reporting import ReportEngine, ReportNode, ReportNodeType

        self.enterContext(patch("gremlin.joystick_handling.getDevice", return_value=self.left))
        self.enterContext(patch("gremlin.joystick_handling.all_joystick_devices", return_value=[self.left]))
        self.enterContext(patch("gremlin.joystick_handling.virtual_device_map", return_value={}))
        profiles.save(self.left, "buttons", 6, "Pilot", "Left & right", "Fire & hold")
        item = InputItem(base_profile.ProfileModeNode("Default"), InputType.JoystickButton, 6, device_guid=self.left.device_guid)
        profile = SimpleNamespace(name="Test", devices={}, state=SimpleNamespace(getStates=lambda: {}))
        collector = _Collector(profile, "Master", None)
        key = self.left.device_id
        collector.input_device(key, input_type=item.input_type, input_id=item.input_id)
        stats = collector.stats
        stats.bindings.append(InputBinding(key, stats.inputs[key][0], "Default", item))
        self.assertIn("Button 6 (Fire &amp; hold)", stats.to_markdown())
        report = stats.to_markdown(bindings=True)
        self.assertIn("Alpha (Left &amp; right)", report)
        self.assertIn("Button 6 (Fire &amp; hold)", report)
        node = SimpleNamespace(device=self.left, name=self.left.name, device_id=key, device_type=DeviceType.Joystick)
        engine = ReportEngine()
        for kind, data, expected in (
            (ReportNodeType.Device, node, "Alpha (Left &amp; right)"),
            (ReportNodeType.InputItem, item, "Button 6 (Fire &amp; hold)"),
        ):
            _, label = engine._get_shape_label(ReportNode(kind, data))
            self.assertIn(expected, label)

    def test_header_gear_refreshes_button(self):
        from gremlin.input_item import InputItem, InputItemWidget

        self.enterContext(patch("gremlin.joystick_handling.getDevice", return_value=self.left))
        self.enterContext(patch("gremlin.joystick_handling.get_button", return_value=False))
        mode = base_profile.ProfileModeNode("Default")
        item = InputItem(mode, InputType.JoystickButton, 6, device_guid=self.left.device_guid)
        widget = InputItemWidget(item)
        self.addCleanup(widget._cleanup_ui)

        def edit(dialog):
            dialog.control_name.setText("Release")
            dialog.accept()

        with patch.object(DeviceNamesDialog, "exec", edit), patch.object(DeviceNamesDialog, "_save_position"):
            widget._edit_button_widget.click()
        self.assertEqual(widget._title_text_widget._label_widget.text(), "Button 6 (Release)")

    def test_axis_header_uses_hardware_id(self):
        from gremlin.input_item import InputItem, InputItemWidget

        self.enterContext(patch("gremlin.joystick_handling.getDevice", return_value=self.left))
        self.enterContext(patch.object(InputItemWidget, "_update_repeater"))
        mode = base_profile.ProfileModeNode("Default")
        item = InputItem(mode, InputType.JoystickAxis, 6, device_guid=self.left.device_guid)
        widget = InputItemWidget(item)
        self.addCleanup(widget._cleanup_ui)
        self.assertIsNotNone(widget._edit_button_widget)
        dialog = DeviceNamesDialog(self.left, item)
        dialog.control_name.setText("Yaw")
        with patch.object(dialog, "_save_position"):
            dialog.accept()
        widget._update_display_name_ui()
        self.assertEqual(widget._title_text_widget._label_widget.text(), "RZ (Yaw)")
        self.assertEqual(self.left.get_axis_name(6, short_name=True), "RZ")
