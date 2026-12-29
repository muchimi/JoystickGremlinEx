import unittest
from types import SimpleNamespace
from unittest.mock import patch

import gremlin.tts as tts


class TestVoiceDiscovery(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.object(tts.gremlin.util, "assert_ui_thread"))
        config = self.enterContext(patch.object(tts.gremlin.config, "Configuration"))
        config.return_value = SimpleNamespace(tts_enabled=True, verbose_mode_tts=False)
        self.com = self.enterContext(patch.object(tts, "pythoncom"))
        self.init = self.enterContext(patch.object(tts.pyttsx3, "init"))
        self.enterContext(patch.object(tts.TextToSpeech, "instance", None))

    def test_rejected_onecore_voice(self):
        self.init.side_effect = ValueError("unknown voice id %s", r"Speech_OneCore\Voices\Tokens\MSTTS_V110_enUS_MarkM")
        with self.assertLogs("system", level="ERROR") as log:
            speech = tts.TextToSpeech()
        self.assertIn("unknown voice id", log.output[0])
        self.assertIs(tts.TextToSpeech(), speech)
        self.assertFalse(speech.valid)
        self.assertEqual(speech.getVoices(), [])
        self.assertEqual(speech.getVoicesMap(), {})
        self.com.CoUninitialize.assert_called_once_with()

    def test_com_failure(self):
        self.com.CoInitialize.side_effect = RuntimeError("COM unavailable")
        with self.assertLogs("system", level="ERROR"):
            self.assertFalse(tts.TextToSpeech().valid)
        self.init.assert_not_called()
        self.com.CoUninitialize.assert_not_called()

    def test_enumeration_failure(self):
        engine = self.init.return_value
        engine.getProperty.side_effect = RuntimeError("cannot enumerate voices")
        with self.assertLogs("system", level="ERROR"):
            self.assertFalse(tts.TextToSpeech().valid)
        engine.stop.assert_called_once_with()
        self.com.CoUninitialize.assert_called_once_with()

    def test_available_voices(self):
        voices = [SimpleNamespace(name="Zira Desktop"), SimpleNamespace(name="David Desktop")]
        engine = self.init.return_value
        engine.getProperty.return_value = voices
        speech = tts.TextToSpeech()
        self.assertIs(speech.default_voice, voices[1])
        self.assertEqual(speech.getVoicesMap(), {0: "Zira Desktop", 1: "David Desktop"})
        engine.stop.assert_called_once_with()
        self.com.CoUninitialize.assert_called_once_with()
