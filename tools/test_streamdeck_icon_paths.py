"""Stream Deck icon recovery must stay inside the profile icons folder.

Run: python tools/test_streamdeck_icon_paths.py
"""

from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from gremlin.ui import streamdeck_surface as sd


_PNG = (
    b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
    b"\x08\x02\x00\x00\x00\x90wS\xde\x00\x00\x00\x0cIDATx\x9cc\xf8\xcf\xc0"
    b"\x00\x00\x00\x03\x00\x01\x00\x05\xfe\xd4\x00\x00\x00\x00IEND\xaeB`\x82"
)
_DATA_URL = "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="


class StreamDeckIconPathTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="sd_icon_paths_")
        self.work = Path(self._tmp.name)
        self.profile = self.work / "profile"
        self.icons = self.profile / "streamdeck_icons"
        self.outside = self.work / "outside"
        self.icons.mkdir(parents=True)
        self.outside.mkdir()
        self.source = self.work / "source.png"
        self.source.write_bytes(_PNG)
        self._ctx = sd._profile_dir_override_ctx(str(self.profile))
        self._ctx.__enter__()
        sd._invalidate_icon_index()

    def tearDown(self):
        self._ctx.__exit__(None, None, None)
        sd._invalidate_icon_index()
        self._tmp.cleanup()

    def test_rel_suffix_rejects_parent_segments(self):
        malicious = str(self.work / "gone" / "streamdeck_icons" / ".." / ".." / "outside" / "pwned.png")
        self.assertEqual(sd._streamdeck_rel_suffix(malicious), "")
        self.assertEqual(
            sd._streamdeck_rel_suffix("streamdeck_icons/companion_import/p01_r0_c0.png"),
            "streamdeck_icons/companion_import/p01_r0_c0.png",
        )

    def test_recovery_copy_stays_inside_icons_folder(self):
        dest = sd._materialize_icon_into_profile(
            str(self.source),
            "streamdeck_icons/../../outside/pwned.png",
            "pwned.png",
        )
        escaped = self.outside / "pwned.png"
        recovered = self.icons / "pwned.png"
        self.assertFalse(escaped.exists())
        self.assertTrue(recovered.is_file())
        self.assertEqual(os.path.abspath(dest), os.path.abspath(recovered))

    def test_nested_companion_path_still_copies(self):
        dest = sd._materialize_icon_into_profile(
            str(self.source),
            "streamdeck_icons/companion_import/p01_r0_c0.png",
            "p01_r0_c0.png",
        )
        expected = self.icons / "companion_import" / "p01_r0_c0.png"
        self.assertTrue(expected.is_file())
        self.assertEqual(os.path.abspath(dest), os.path.abspath(expected))

    def test_ensure_icon_rejects_traversal_preferred_path(self):
        rel = sd.ensure_icon_in_profile(
            str(self.source),
            "streamdeck_icons/../../outside/pwned.png",
        )
        self.assertFalse((self.outside / "pwned.png").exists())
        self.assertTrue(rel.replace("\\", "/").startswith("streamdeck_icons/"))
        written = self.profile / rel.replace("/", os.sep)
        self.assertTrue(written.is_file())
        self.assertTrue(sd._path_under_dir(str(written), str(self.icons)))

    def test_embedded_write_refuses_outside_destination(self):
        escaped = self.outside / "embedded.png"
        self.assertFalse(sd.write_data_url_file(_DATA_URL, str(escaped)))
        self.assertFalse(escaped.exists())
        inside = self.icons / "embedded.png"
        self.assertTrue(sd.write_data_url_file(_DATA_URL, str(inside)))
        self.assertTrue(inside.is_file())


if __name__ == "__main__":
    unittest.main()
