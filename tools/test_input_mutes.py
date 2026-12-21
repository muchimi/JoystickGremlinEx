"""Run with python tools/test_input_mutes.py. No hardware or profile writes."""
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from PySide6 import QtCore, QtTest, QtWidgets
import dinput
import gremlin.base_profile
import gremlin.shared_state
from gremlin.input_mutes import apply_input_mutes, native_rules
from gremlin.ui.input_mutes import MuteButton, MuteEditor, MuteSettings
from gremlin.ui.ui_common import Color, QUsedPushButton
from dinput import DILL

KEY = "6456d62099d947b0ad7621ffedf4ae00"
OTHER = "6456d62099d947b0ad7621ffedf4ae01"


class MuteTests(unittest.TestCase):
    def setUp(self):
        self.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication(["mute-test", "-platform", "offscreen"])
        folder = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.object(Color, "instance", None))
        self.config = SimpleNamespace(input_mutes={KEY: ["device"]}, verbose_mode_ui=False, data_path=lambda: folder)
        self.profile = SimpleNamespace(settings=SimpleNamespace(input_mutes={}), profile_file=None,
                                       isInputMapped=lambda guid, kind, index: index == 1)
        self.enterContext(patch("gremlin.config.Configuration", return_value=self.config))
        self.enterContext(patch.object(gremlin.shared_state, "current_profile", self.profile))
        self.enterContext(patch.object(DILL, "initialized", True))
        self.enterContext(patch.object(DILL, "supports_input_mutes", True))
        self.send = self.enterContext(patch.object(DILL, "set_input_mutes"))

    def test_native_button_and_hat_edges_survive_same_tick(self):
        listener = SimpleNamespace(_debounce_map={}, _button_debounce_seconds=0.01)
        device = SimpleNamespace(disabled=False, device_guid=dinput.GUID(KEY))
        check = gremlin.event_handler.EventListener.klass._dinput_event_filter
        for kind, values in ((2, (0, 1, 0, 1, 0)), (3, (-1, 0, 9000, 0, -1))):
            for value in values:
                row = dinput._JoystickInputData(device.device_guid.ctypes, kind, 1, 0, value)
                self.assertFalse(check(listener, device, dinput.InputEvent(row)))
        self.assertEqual(listener._debounce_map, {})
        device.disabled = True
        self.assertTrue(check(listener, device, dinput.InputEvent(row)))

    def test_profile_switch_replaces_previous_rules(self):
        self.profile.settings.input_mutes = {KEY: [], OTHER: ["button:128", "axis:8"]}
        apply_input_mutes()
        self.send.assert_called_once_with([(KEY, 0, 1), (OTHER, 2, 128), (OTHER, 1, 8)])
        gremlin.shared_state.current_profile = None
        apply_input_mutes()
        self.send.assert_called_with([(KEY, 0, 0)])
        self.config.input_mutes = {}
        apply_input_mutes()
        self.send.assert_called_with([])
        self.assertEqual(native_rules({KEY: ["device"]}, {KEY: ["axis:9"]}), [(KEY, 0, 0)])

    def test_xml_preserves_explicit_unmute_and_offline_controls(self):
        self.enterContext(patch.object(gremlin.base_profile.Settings, "loadFilterDefaults"))
        self.enterContext(patch("gremlin.event_handler.JoystickState"))
        settings = gremlin.base_profile.Settings(self.profile)
        settings.input_mutes = {KEY: [], OTHER: ["axis:6", "button:4"]}
        node = settings.to_xml()
        restored = gremlin.base_profile.Settings(self.profile)
        restored.from_xml(node)
        self.assertEqual(restored.input_mutes, settings.input_mutes)
        restored.from_xml(None)
        self.assertEqual(restored.input_mutes, {})

    def test_mute_indicators_follow_the_effective_profile_without_renaming_hardware(self):
        device = SimpleNamespace(name="Controller", device_id=KEY, device_guid=dinput.GUID(KEY), data={"default_mute": 1},
                                 axis_count=0, get_button_input_ids=lambda: [1, 2], hat_count=0)
        settings = MuteSettings()
        label = QtWidgets.QLabel("Controller (disconnected)")
        button = MuteButton(device, settings, label)
        self.addCleanup(button.close)
        self.assertFalse(button.icon().pixmap(16, 16).isNull())
        self.assertEqual(label.text(), "Controller (disconnected) (muted)")
        self.assertIn(Color().blueColor(), label.styleSheet())
        self.assertNotEqual(Color().blueColor(), Color().disconnectedColor())
        item = QtWidgets.QTableWidgetItem(device.name)
        table_button = MuteButton(device, settings, item)
        self.addCleanup(table_button.close)
        self.assertEqual(item.foreground().color().name(), Color().blueColor().lower())
        headers = []
        editor = MuteEditor(device, settings, lambda name, icon: headers.append((name, icon.isNull())))
        self.addCleanup(editor.close)
        self.assertEqual(headers[-1], ("Controller (muted)", False))
        editor.scope.setCurrentIndex(1)
        editor.inputs["button:1"].click()
        button._label(settings)
        self.assertEqual(headers[-1], ("Controller", True))
        self.assertEqual(label.text(), "Controller (disconnected)")
        self.assertEqual(label.styleSheet(), "")
        table_button._label(settings)
        self.assertEqual(item.foreground(), QtWidgets.QTableWidgetItem().foreground())
        self.assertTrue(button.text().startswith("1 muted"))
        editor.inputs["button:1"].click()
        self.assertEqual(headers[-1], ("Controller (muted)", False))
        editor._all(False)
        editor.scope.setCurrentIndex(0)
        button._label(settings)
        self.assertEqual(headers[-1], ("Controller", True))
        self.assertTrue(button.icon().isNull())
        self.assertEqual(device.name, "Controller")

    def test_unmuting_restores_disconnected_color_in_both_themes(self):
        from gremlin.ui.dialogs import ReorderDeviceListWidget, ReorderListWidget
        from gremlin.types import DeviceType

        device = SimpleNamespace(name="Controller", device_id=KEY, data={}, connected=False,
                                 device_type=DeviceType.Joystick)
        for theme in ("dark", "light"):
            with self.subTest(theme=theme):
                Color().setTheme(theme)
                view = ReorderListWidget()
                self.addCleanup(view.close)
                row = ReorderDeviceListWidget(device.name, True, lambda *_: None, device, view)
                settings = MuteSettings()
                label = row.name_widget
                button = MuteButton(device, settings, label)
                row.layout().addWidget(button)
                label.ensurePolished()
                self.assertEqual(label.palette().windowText().color().name(), Color().blueColor().lower())
                settings.overrides[KEY] = []
                button._label(settings)
                self.assertEqual(label.palette().windowText().color().name(), Color().disconnectedColor().lower())

    def test_editor_sparse_axes_and_scope(self):
        device = SimpleNamespace(device_id=KEY, device_guid=dinput.GUID(KEY), data={"default_mute": 1}, axis_count=2,
                                 axis_sequence_to_input_id=lambda i: (1, 6)[i],
                                 get_axis_name=lambda i, **kw: str(i),
                                 get_button_input_ids=lambda: [1, 2], hat_count=1)
        settings = MuteSettings()
        editor = MuteEditor(device, settings)
        self.addCleanup(editor.close)
        self.assertTrue(editor.whole.isChecked())
        editor.scope.setCurrentIndex(1)
        axis = editor.inputs["axis:6"]
        self.assertIsInstance(axis, QUsedPushButton)
        self.assertIn(Color().blueColor(), axis.styleSheet())
        self.assertTrue(editor.inputs["button:1"].getUsed())
        self.assertFalse(axis.getUsed())
        self.assertEqual(axis.toolTip(), "Unmute axis 6")
        QtTest.QTest.mouseClick(axis, QtCore.Qt.LeftButton)
        self.assertEqual(axis.toolTip(), "Mute axis 6")
        self.assertFalse(editor.whole.isChecked())
        self.assertEqual(settings.overrides[KEY], ["axis:1", "button:1", "button:2", "hat:1"])
        buttons = {b.text(): b for b in editor.findChildren(QtWidgets.QPushButton)}
        buttons["Mute all inputs"].click()
        self.assertEqual(len(settings.overrides[KEY]), 5)
        buttons["Unmute all inputs"].click()
        self.assertEqual(self.profile.settings.input_mutes, {})
        settings.save()
        self.send.assert_called_with([(KEY, 0, 1)])
        self.assertEqual(self.config.input_mutes, {KEY: ["device"]})
        editor.reset.click()
        self.assertTrue(editor.whole.isChecked())
        settings.save()
        self.send.assert_called_with([(KEY, 0, 0)])


if __name__ == "__main__":
    unittest.main()
