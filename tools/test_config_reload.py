"""Regression coverage for configuration reload during a Windows file lock."""

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import win32con
import win32file
from PySide6 import QtCore

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import gremlin.base_profile  # Load the application modules in their normal order.
from gremlin.config import Configuration


class ConfigReloadTests(unittest.TestCase):
    def setUp(self):
        self.app = QtCore.QCoreApplication.instance() or QtCore.QCoreApplication([])
        folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.path = folder / "config.json"
        self.path.write_text('{"setting": "previous"}', encoding="utf-8")
        config_type = Configuration.klass
        self.enterContext(patch.object(config_type, "get_config", return_value=str(self.path)))
        self.enterContext(patch.object(config_type, "getLastVersion"))
        self.enterContext(patch.object(config_type, "data_path", return_value=str(folder)))
        self.enterContext(patch("gremlin.shared_state.data_path", str(folder)))
        self.config = config_type()
        self.config.start()
        self.addCleanup(self.config.stop)

    def test_locked_config_keeps_settings_and_retries_after_unlock(self):
        # The retry must work even if the watcher emits no second notification.
        self.config.watcher.blockSignals(True)
        handle = win32file.CreateFile(
            str(self.path), win32con.GENERIC_WRITE, 0, None, win32con.OPEN_EXISTING, 0, None,
        )
        try:
            win32file.WriteFile(handle, b'{"setting": "updated"}')
            win32file.SetEndOfFile(handle)
            with self.assertLogs("system", level="WARNING") as logs:
                self.config.reload(force=True)
            self.assertIn("unable to read", logs.output[0])
            self.assertEqual(self.config._data["setting"], "previous")
            self.assertTrue(self.config._reload_retry_timer.isActive())
        finally:
            handle.Close()

        loop = QtCore.QEventLoop()
        self.config._reload_retry_timer.timeout.connect(loop.quit)
        watchdog = QtCore.QTimer(loop)
        watchdog.setSingleShot(True)
        watchdog.timeout.connect(loop.quit)
        watchdog.start(2000)
        loop.exec()

        self.assertEqual(self.config._data["setting"], "updated")
        self.assertFalse(self.config._reload_retry_timer.isActive())
        self.assertEqual(json.loads(self.path.read_text(encoding="utf-8")), {"setting": "updated"})
        self.assertFalse(self.path.with_suffix(".corrupt.json").exists())

    def test_invalid_json_still_gets_archived(self):
        self.path.write_text('{"invalid"', encoding="utf-8")
        with self.assertLogs("system", level="WARNING"):
            self.config.reload(force=True)
        self.assertEqual(self.config._data["setting"], "previous")
        self.assertEqual(self.path.with_suffix(".corrupt.json").read_text(encoding="utf-8"), '{"invalid"')


if __name__ == "__main__":
    unittest.main()
