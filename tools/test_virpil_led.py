"""Exercise Virpil profile transitions without accessing a physical device."""

import sys
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

import gremlin.base_profile
import gremlin.virpil_led_hid as backend
from action_plugins import virpil_led as plugin


class VirpilLedTests(unittest.TestCase):
    def setUp(self):
        for cached in (plugin._led_backend, plugin._warn_missing_executable):
            cached.cache_clear()
            self.addCleanup(cached.cache_clear)
        self.action = SimpleNamespace(
            device=SimpleNamespace(enabled=True, vendor_id=0x3344, product_id=0x1234),
            virpil_executable="VPC_LED_Control.exe",
            _channel_to_virpil_hex=plugin.VirpilAction._channel_to_virpil_hex,
        )
        self.launch = self.enterContext(patch.object(plugin.subprocess, "Popen"))

    def update(self):
        plugin.VirpilAction.setState(self.action, 255, 0, 120, 1)

    def test_profile_transitions_reuse_hid_and_close_on_stop(self):
        device = Mock()
        device.send_feature_report.return_value = backend.REPORT_SIZE
        hid = backend.VirpilLedHid.klass()
        functor = SimpleNamespace(action_data=self.action, _pulse_timer=None,
                                  _stop_blink=Mock(), _apply_deactivation=self.update)
        with (patch.object(backend, "VirpilLedHid", return_value=hid),
              patch.object(hid, "_candidate_paths", return_value=[b"mock"]),
              patch.object(backend, "_open_hid_handle", return_value=device) as opener):
            plugin.VirpilActionFunctor.profile_start(functor)
            plugin.VirpilActionFunctor.profile_stop(functor)
        opener.assert_called_once()
        self.assertEqual(device.send_feature_report.call_count, 2)
        device.close.assert_called_once()
        self.launch.assert_not_called()

    def test_missing_backend_warns_once_and_keeps_executable_fallback(self):
        with (patch.dict(sys.modules, {"gremlin.virpil_led_hid": None}),
              patch.object(plugin.os.path, "isfile", return_value=True),
              self.assertLogs("system", level="WARNING") as logs):
            self.update()
            self.update()
        self.assertEqual(len(logs.records), 1)
        self.assertEqual(self.launch.call_count, 2)
        self.assertEqual(self.launch.call_args.args[0][1:], ["3344", "1234", "1", "FF", "00", "80"])

    def test_missing_backend_and_executable_do_not_flood_log(self):
        with (patch.dict(sys.modules, {"gremlin.virpil_led_hid": None}),
              patch.object(plugin.os.path, "isfile", return_value=False),
              self.assertLogs("system", level="WARNING") as logs):
            for _ in range(50):
                self.update()
        self.assertEqual(len(logs.records), 2)
        self.launch.assert_not_called()
