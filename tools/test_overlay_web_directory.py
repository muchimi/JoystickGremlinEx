"""Check that browser URLs survive design-time overlay profile switches."""

from http.server import ThreadingHTTPServer
import json
from pathlib import Path
import socket
import sys
import unittest
from unittest.mock import Mock, patch
from urllib.request import urlopen

from PySide6 import QtWidgets

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import gremlin.base_profile
from gremlin.ui.obs_overlay import OverlayManager, websocket_server


class Scene:
    def __init__(self):
        self.pages = []
        self.next_pages = []

    def load_for_profile(self):
        self.pages = self.next_pages

    def _reset_default_pages(self, emit):
        self.pages = []

    def page_by_id(self, page_id):
        return next((page for page in self.pages if page["id"] == page_id), None)

    def canvas_for(self, page_id):
        return self.page_by_id(page_id)["canvas"]

    def widgets_for(self, page_id):
        return []


def local_http(port, handler):
    if not websocket_server.port_is_bindable(port):
        return None
    try:
        server = ThreadingHTTPServer(("127.0.0.1", port), handler)
    except OSError:
        return None
    return server, None, port, 0


def free_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def web_page(page_id, name, port):
    return {"id": page_id, "name": name, "canvas": {"background_mode": "websocket", "web_port": port}}


def session_info(port):
    with urlopen(f"http://127.0.0.1:{port}/api/session", timeout=2) as response:
        return json.load(response)


class OverlayWebDirectoryTests(unittest.TestCase):
    def setUp(self):
        self.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication(["overlay-web-test", "-platform", "offscreen"])
        self.enterContext(patch.object(websocket_server, "_try_listen_pair", side_effect=local_http))
        self.enterContext(patch.object(websocket_server, "lan_ipv4_addresses", return_value=["127.0.0.1"]))
        self.manager = manager = OverlayManager.klass.__new__(OverlayManager.klass)
        self.addCleanup(manager._stop_all_ws_sessions)
        manager.scene = Scene()
        manager._web_options = (True, True, True, 9000)
        manager._profile_active = False
        manager._suspend_web_sync = False
        manager._page_chrome = {}
        manager._ws_sessions = {}
        manager._ws_directory_sessions = {}
        manager._emit_visibility = Mock()
        manager._sync_telemetry_settings = Mock()
        manager._apply_all_onscreen = Mock()
        manager._refresh_page_chrome = Mock()
        manager._page_chrome_tuple = Mock(return_value=("websocket", False))

    def load_profile(self, *pages):
        self.manager.scene.next_pages = list(pages)
        self.manager._load_current_profile_scene()

    def test_same_port_is_reused_and_directory_replaces_old_pages(self):
        preferred = free_port()
        self.load_profile(web_page("old", "Old profile", preferred), web_page("old-extra", "Another old page", preferred))
        first = self.manager._ws_sessions["old"]
        second = self.manager._ws_sessions["old-extra"]
        self.assertEqual([page["id"] for page in session_info(first.http_port)["pages"]], ["old", "old-extra"])

        self.load_profile(web_page("new", "New profile", preferred), web_page("new-extra", "New extra page", preferred))
        self.assertIs(self.manager._ws_sessions["new"], first)
        self.assertIs(self.manager._ws_sessions["new-extra"], second)
        info = session_info(first.http_port)
        self.assertTrue(info["design_mode"])
        self.assertEqual(info["page_id"], "new")
        self.assertEqual([page["id"] for page in info["pages"]], ["new", "new-extra"])

    def test_old_url_lists_new_ports_and_stays_online_for_empty_profiles(self):
        self.load_profile(web_page("old", "Old profile", free_port()))
        first = self.manager._ws_sessions["old"]
        old_port = first.http_port
        self.load_profile(web_page("new", "New profile", free_port()))
        new_port = self.manager._ws_sessions["new"].http_port
        self.assertNotEqual(old_port, new_port)
        info = session_info(old_port)
        self.assertEqual(info["page_id"], "")
        self.assertFalse(info["visible"])
        self.assertEqual(info["pages"], [{"id": "new", "name": "New profile", "http_port": new_port, "visible": False}])

        self.load_profile()
        self.assertEqual(session_info(old_port)["pages"], [])
        self.assertEqual(session_info(new_port)["pages"], [])
        self.manager._read_web_options = Mock(return_value=(True, True, False, 9000))
        self.manager._on_web_options_changed_ui()
        self.assertFalse(first.running)
        self.assertFalse(self.manager._ws_directory_sessions)

    def test_profile_unload_clears_old_pages_without_closing_the_browser_url(self):
        port = free_port()
        self.load_profile(web_page("old", "Old profile", port))
        self.manager._flush_dirty_scene = Mock()
        self.manager._stop_runtime_toggle = Mock()
        self.manager._hide_overlay_ui = Mock()
        with patch.object(gremlin.shared_state, "current_profile", None):
            self.manager._on_profile_unloaded_ui()
        self.assertEqual(session_info(port)["pages"], [])
        self.load_profile(web_page("new", "New profile", port))
        self.assertEqual([page["id"] for page in session_info(port)["pages"]], ["new"])


if __name__ == "__main__":
    unittest.main()
