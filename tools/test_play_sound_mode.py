"""Check the shared Play Sound/TTS preference without writing user settings."""

import json
import sys
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from lxml import etree
from PySide6.QtWidgets import QApplication

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import gremlin.ui.user_plugin_management
from action_plugins import play_sound
from gremlin.types import PlayMode


class PlaySoundModeTests(unittest.TestCase):
    def test_mode_persists_across_actions_and_profile_loads(self):
        app = QApplication.instance() or QApplication([])
        config = gremlin.config.Configuration()
        self.enterContext(patch.object(config, "_data", {}))
        self.enterContext(patch.object(config, "save"))
        self.enterContext(patch.object(play_sound, "Sound"))
        self.enterContext(patch.object(gremlin.input_item.AbstractAction, "__init__", return_value=None))

        action = play_sound.PlaySound(None)
        self.assertEqual(action.mode, PlayMode.EdgeAI)
        widget = Mock(action_data=action)
        for mode in (PlayMode.Stop, PlayMode.AudioFile, PlayMode.PyTTS, PlayMode.EdgeAI):
            with self.subTest(mode=mode):
                config.save.reset_mock()
                play_sound.PlaySoundWidget._handle_mode_change(widget, Mock(data=mode), True)
                config.save.assert_called_once()
                self.assertEqual(action.mode, mode)
                config._data = json.loads(json.dumps(config._data))
                loaded = play_sound.PlaySound(None)
                self.assertEqual(loaded.mode, mode)
                loaded._parse_xml(etree.fromstring('<play-sound mode="audio"/>'))
                self.assertEqual(loaded.mode, PlayMode.AudioFile)
                self.assertEqual(config.play_sound_last_mode, mode)


if __name__ == "__main__":
    unittest.main()
