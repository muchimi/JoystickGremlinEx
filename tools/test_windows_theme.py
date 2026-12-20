"""Check startup theme choices without changing Windows or user settings."""

import json
import sys
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import gremlin.config
import gremlin.ui.theme as theme


class WindowsThemeTests(unittest.TestCase):
    def setUp(self):
        self.config = gremlin.config.Configuration()
        self.enterContext(patch.object(self.config, "_data", {}))
        self.enterContext(patch.object(self.config, "_startup_options", {}))
        self.save = self.enterContext(patch.object(self.config, "save"))

    def test_new_and_existing_settings_follow_windows_without_saving(self):
        for data in ({}, {"last_profile": "existing.xml"}, {"theme": None}, {"theme": ""}, {"theme": "auto"}, {"theme": "unknown"}):
            with self.subTest(data=data), patch.object(self.config, "_data", data.copy()):
                self.assertEqual(self.config.startup_theme, "auto")
                with patch.object(theme, "theme", side_effect=["Dark", "Light"]):
                    self.assertTrue(theme.is_dark(self.config.startup_theme))
                    self.assertFalse(theme.is_dark(self.config.startup_theme))
                self.assertEqual(self.config._data, data)
        self.save.assert_not_called()

    def test_explicit_preferences_and_temporary_overrides(self):
        with patch.object(theme, "theme", return_value="Light"):
            self.config.theme = "dark"
            self.assertTrue(theme.is_dark(self.config.startup_theme))
            self.config.startup_theme = "auto"
            self.assertFalse(theme.is_dark(self.config.startup_theme))
            self.config.startup_theme = None
            self.assertEqual(self.config.startup_theme, "dark")
        with patch.object(theme, "theme", return_value="Dark"):
            self.config.theme = "light"
            self.assertFalse(theme.is_dark(self.config.startup_theme))
            self.config.theme = "custom"
            self.assertEqual(self.config.startup_theme, "custom")

    def test_decline_is_remembered_per_patch_including_rollback(self):
        self.config._data = {"theme": "light"}
        confirm = Mock(return_value=False)
        with patch.object(theme, "theme", return_value="Dark"):
            for version in ("patch1", "patch1", "patch2", "patch1"):
                self.assertFalse(theme.offer_windows_theme(self.config, version, confirm))
                self.config._data = json.loads(json.dumps(self.config._data))
        self.assertEqual(confirm.call_count, 2)
        self.assertEqual(self.config.theme, "light")
        self.assertEqual(self.config.windows_theme_prompt_versions, ["patch1", "patch2"])

    def test_accept_follows_windows_across_patches(self):
        self.config._data = {"theme": "dark"}
        confirm = Mock(return_value=True)
        with patch.object(theme, "theme", return_value="Light"):
            self.assertTrue(theme.offer_windows_theme(self.config, "patch1", confirm))
            self.assertEqual(self.config.startup_theme, "auto")
            self.assertFalse(theme.offer_windows_theme(self.config, "patch2", confirm))
        confirm.assert_called_once()
        self.assertEqual(self.config.windows_theme_prompt_versions, ["patch1"])

    def test_skip_without_consuming_prompt(self):
        confirm = Mock(return_value=False)
        with patch.object(theme, "theme", return_value="Dark"):
            for data in ({}, {"theme": "auto"}, {"theme": "custom"}, {"theme": "dark"}):
                self.config._data = data
                self.assertFalse(theme.offer_windows_theme(self.config, "patch1", confirm))
            self.config._data = {"theme": "light"}
            self.config.startup_theme = "light"
            self.assertFalse(theme.offer_windows_theme(self.config, "patch1", confirm))
            confirm.assert_not_called()
            self.save.assert_not_called()
            self.config.startup_theme = None
            theme.offer_windows_theme(self.config, "patch1", confirm)
            confirm.assert_called_once()


if __name__ == "__main__":
    unittest.main()
