"""HidHide access failures without a live driver or dialogs."""

import ctypes
import unittest
from unittest.mock import Mock, patch

import gremlin.base_profile
from gremlin.ui import hidhide as ui


class HidHideAccessTests(unittest.TestCase):
    def setUp(self):
        self.installed = self.enterContext(patch.object(ui.hidhide, "is_installed", return_value=True))
        self.running = self.enterContext(patch.object(ui.hidhide, "client_running", return_value=False))
        self.retry = self.enterContext(patch.object(ui, "_retry_startup", return_value=False))

    def test_absent_driver_skips_startup_and_pending_dialog(self):
        self.installed.return_value = False
        with patch.object(ui.hidhide, "HidHide") as client:
            ui.offer_startup_access()
            client.assert_not_called()
            self.running.assert_not_called()
        dialog = Mock()
        ui.HidHideStartupDialog._allow(dialog)
        dialog._client.allow_gex.assert_not_called()
        dialog._client.gex_allowed.assert_not_called()
        dialog.reject.assert_called_once()

    @patch.object(ui, "MessageBoxWarning")
    def test_warning_only_when_missing(self, warning):
        parent = Mock()
        ui.warn_if_missing(parent)
        warning.assert_not_called()
        self.installed.return_value = False
        ui.warn_if_missing(parent)
        warning.assert_called_once()
        self.assertIn("duplicate inputs", warning.call_args.kwargs["prompt"])
        self.assertIs(warning.call_args.kwargs["parent"], parent)

    def test_uninstalled_before_worker_runs_skips_changes_and_reads(self):
        change = Mock()
        with patch.object(ui, "WorkManager") as manager, patch.object(ui.hidhide, "read_devices") as read:
            ui.HidHideDeviceWidget._request(Mock(_busy=False), change)
            self.installed.return_value = False
            run = manager.return_value.submit.call_args.args[0]
            snapshot, message, _ = run(None)
        change.assert_not_called()
        read.assert_not_called()
        self.assertIsNone(snapshot)
        self.assertIn("not installed", message)

    def test_absent_driver_never_opens_control_device(self):
        self.installed.return_value = False
        with patch.object(ui.hidhide, "_kernel") as kernel:
            with self.assertRaisesRegex(RuntimeError, "not installed"):
                ui.hidhide.HidHide().gex_allowed()
            kernel.assert_not_called()

    def test_running_client_can_be_skipped_before_driver_access(self):
        self.running.return_value = True
        with patch.object(ui.hidhide, "HidHide") as client:
            ui.offer_startup_access()
        client.assert_not_called()
        self.assertIn("Close", self.retry.call_args.args[0])

    def test_retry_waits_for_client_to_close_before_checking(self):
        self.running.side_effect = [True, True, False]
        self.retry.return_value = True
        with patch.object(ui.hidhide.HidHide, "gex_allowed", return_value=True) as check:
            ui.offer_startup_access()
        self.assertEqual(self.retry.call_count, 2)
        check.assert_called_once()

    def test_denied_startup_retry_resumes_whitelist_prompt(self):
        self.retry.return_value = True
        with (
            patch.object(ui.hidhide.HidHide, "gex_allowed", side_effect=[ctypes.WinError(5), False]),
            patch.object(ui, "HidHideStartupDialog") as dialog,
            self.assertLogs(ui.log, "WARNING"),
        ):
            ui.offer_startup_access()
        self.retry.assert_called_once()
        dialog.return_value.exec.assert_called_once()

    def test_denied_startup_can_continue_without_traceback(self):
        with (
            patch.object(ui.hidhide.HidHide, "gex_allowed", side_effect=ctypes.WinError(5)),
            patch.object(ui, "HidHideStartupDialog") as dialog,
            self.assertLogs(ui.log, "WARNING") as logs,
        ):
            ui.offer_startup_access()
        dialog.assert_not_called()
        self.retry.assert_called_once()
        self.assertEqual([record.levelname for record in logs.records], ["WARNING"])
        self.assertIsNone(logs.records[0].exc_info)

    def test_denied_allow_keeps_dialog_open(self):
        dialog = Mock()
        dialog._client.allow_gex.side_effect = PermissionError()
        with self.assertLogs(ui.log, "WARNING"):
            ui.HidHideStartupDialog._allow(dialog)
        dialog.accept.assert_not_called()
        dialog._allow_button.setText.assert_called_once_with("Retry")
        dialog._error.show.assert_called_once()
        self.assertIn("denied", dialog._error.setText.call_args.args[0])

    def test_denied_update_and_reload_show_one_message(self):
        widget = Mock(_busy=False)
        with (
            patch.object(ui, "WorkManager") as manager,
            patch.object(ui.hidhide, "read_devices", side_effect=ctypes.WinError(5)),
            self.assertLogs(ui.log, "WARNING") as logs,
        ):
            ui.HidHideDeviceWidget._request(widget, Mock(side_effect=PermissionError()))
            run = manager.return_value.submit.call_args.args[0]
            snapshot, message, _ = run(None)
        self.assertIsNone(snapshot)
        self.assertEqual(message.count("denied"), 1)
        self.assertTrue(all(record.exc_info is None for record in logs.records))


class HidHideClientTests(unittest.TestCase):
    def test_only_configuration_client_matches(self):
        processes = [Mock(info={"name": name}) for name in (None, "HidHideWatchdog.exe", "HidHideCLI.exe")]
        with patch("psutil.process_iter", return_value=processes):
            self.assertFalse(ui.hidhide.client_running())
            processes.append(Mock(info={"name": "HIDHIDECLIENT.EXE"}))
            self.assertTrue(ui.hidhide.client_running())
