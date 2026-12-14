"""Hardware-free integration checks for the optional OpenTrack device."""

import socket
import struct
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import call, patch

from PySide6 import QtWidgets

import gremlin.base_profile
from gremlin import base_profile, delivered_plugins, event_handler, joystick_handling, shared_state, user_plugin
from gremlin.module_conditions import evaluate_module_condition
from gremlin.types import DeviceType
from gremlin.ui.user_plugin_management import ModuleManagementController

PLUGIN = delivered_plugins.application_root() / 'plugins/opentrack/OpenTrack.py'


class OpenTrackTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication(["opentrack-tests", "-platform", "offscreen"])

    def make_plugin(self):
        self.enterContext(patch.object(joystick_handling, "_joystick_initialized", True))
        self.enterContext(patch.object(shared_state, "current_profile", None))
        self.enterContext(patch.object(shared_state, "is_running", True))
        joystick_handling.registerSpecialDevices()
        profile = shared_state.current_profile = base_profile.Profile()
        profile.build_inheritance_tree()
        controller = ModuleManagementController(profile)
        controller.new_module(str(PLUGIN))
        return profile, profile.plugins[0].instances[0].plugin_module

    def test_udp_publishes_six_mappable_plugin_axes(self):
        profile, plugin = self.make_plugin()
        device = plugin.input_device
        self.assertEqual(device.name, "OpenTrack")
        self.assertEqual(device.device_type, DeviceType.PluginDevice)
        self.assertIn(device, joystick_handling.display_devices(profile))
        items = list(plugin.model)
        self.assertEqual([item.short_display_name for item in items], ["X", "Y", "Z", "Yaw", "Pitch", "Roll"])
        self.assertTrue(all(item.is_axis for item in items))
        listener = event_handler.EventListener()
        events = []
        listener.virtual_event.connect(events.append)
        self.addCleanup(listener.virtual_event.disconnect, events.append)
        opentrack = sys.modules[type(plugin).__module__]
        open_socket = opentrack.open_pose_socket
        with (
            patch.object(opentrack, "Configuration", return_value=SimpleNamespace(startup_osc_enabled=False)),
            patch.object(opentrack, "open_pose_socket", side_effect=lambda _: open_socket(0)),
            patch.object(opentrack, "check_at_profile_start") as check,
        ):
            plugin.start()
            check.assert_called_once()
        self.addCleanup(plugin.stop)
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sender:
            sender.sendto(struct.pack("<6d", 25, -25, 50, 90, -90, -180), plugin._socket.getsockname())
            plugin._poll()
        self.assertEqual([event.identifier for event in events], [item.input_id for item in items])
        self.assertEqual([round(event.value, 2) for event in events], [0.5, -0.5, 1, 0.5, -0.5, -1])
        plugin.stop()
        self.assertEqual([event.value for event in events[-6:]], [0] * 6)

    def test_profile_osc_bindings_use_enable_and_disable_addresses(self):
        _, plugin = self.make_plugin()
        opentrack = sys.modules[type(plugin).__module__]
        plugin._settings.start_shortcut.setText("Ctrl+F9")
        plugin._settings.stop_shortcut.setText("Ctrl+F10")
        with (
            patch.object(opentrack, "is_running", return_value=True),
            patch.object(opentrack, "send_tracking_shortcut", return_value=True) as send,
        ):
            aliases = {trigger.osc_address: trigger for trigger in plugin.triggers.values()}
            aliases["/opentrack/enable"].execute()
            aliases["/opentrack/disable"].execute()
            self.assertEqual(send.call_args_list, [call("Ctrl+F9"), call("Ctrl+F10")])

    def test_settings_round_trip_and_presence_survives_removing_one_instance(self):
        profile, plugin = self.make_plugin()
        opentrack = sys.modules[type(plugin).__module__]
        settings = plugin._settings
        settings.port.setValue(4243)
        settings.executable = "C:/Test/opentrack.exe"
        settings.start_shortcut.setText(" Ctrl+F9 ")
        settings.stop_shortcut.setText("Ctrl+F10")
        condition_id = opentrack.PRESENCE_CONDITION_ID
        self.assertFalse(evaluate_module_condition(condition_id))
        self.assertTrue(evaluate_module_condition(condition_id, profile))
        other = base_profile.PluginInstance(profile.plugins[0])
        other.load_plugin_module(type(plugin))
        self.addCleanup(other.unload_plugin_module)

        xml = plugin.to_xml()
        self.assertIsNone(xml.find("panels/panel/pluginPanel").get("enabled"))
        plugin.detach()
        self.assertTrue(evaluate_module_condition(condition_id, profile))
        other.unload_plugin_module()
        self.assertFalse(evaluate_module_condition(condition_id, profile))

        restored = type(plugin)(profile, instance_id=plugin.id)
        self.addCleanup(restored.detach)
        restored.from_xml(xml)
        self.assertEqual(restored._settings.port.value(), 4243)
        self.assertEqual(restored._settings.executable, "C:/Test/opentrack.exe")
        self.assertEqual(restored._settings.start_chord, "Ctrl+F9")
        self.assertEqual(restored._settings.stop_chord, "Ctrl+F10")

    def test_shortcut_releases_keys_in_reverse_order(self):
        opentrack = sys.modules[user_plugin.get_plugin_class(PLUGIN).__module__]
        with patch.object(opentrack.sendinput, "send_key", return_value=1) as send:
            self.assertTrue(opentrack.send_tracking_shortcut("Ctrl+Shift+F9"))
        strokes = [(stroke.args[1], bool(stroke.args[2] & opentrack.win32con.KEYEVENTF_KEYUP)) for stroke in send.call_args_list]
        self.assertEqual(strokes, [(0x1D, False), (0x2A, False), (0x43, False), (0x43, True), (0x2A, True), (0x1D, True)])
        self.assertTrue(all(stroke.kwargs == {"use_profile_target": False} for stroke in send.call_args_list))

    def test_profile_start_can_launch_the_selected_executable(self):
        opentrack = sys.modules[user_plugin.get_plugin_class(PLUGIN).__module__]
        settings = SimpleNamespace(executable="")
        parent = None
        executable = Path("C:/OpenTrack/opentrack.exe")
        with (
            patch.object(opentrack, "is_running", return_value=False),
            patch.object(opentrack, "find_executable", return_value=executable),
            patch.object(QtWidgets.QMessageBox, "warning", return_value=QtWidgets.QMessageBox.StandardButton.Yes),
            patch.object(opentrack.QtCore.QProcess, "startDetached", return_value=(True, 123)) as launch,
        ):
            opentrack.check_at_profile_start(parent, settings)
        launch.assert_called_once_with(str(executable), [], str(executable.parent))
        self.assertEqual(settings.executable, str(executable))


if __name__ == "__main__":
    unittest.main()
