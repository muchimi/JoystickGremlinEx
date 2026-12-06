"""Check that browser URLs survive design-time overlay profile switches."""

import json
from pathlib import Path
import socket
import sys
import unittest
from unittest.mock import Mock, patch
from urllib.request import urlopen

from PySide6 import QtGui, QtWidgets

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import gremlin.base_profile
from gremlin.ui.obs_overlay import OverlayManager, websocket_server
from gremlin.ui.obs_overlay.model import DEFAULT_WEB_BACKGROUND, OverlayScene
from gremlin.ui.obs_overlay.overlay_window import OverlayView
from gremlin.ui.obs_overlay.widgets import canvas_fill_color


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
        server = websocket_server._OverlayHttpServer(("127.0.0.1", port), handler)
    except OSError:
        return None
    return server, None, port, 0


def free_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def web_page(page_id, name):
    return {"id": page_id, "name": name, "canvas": {"background_mode": "websocket"}}


def session_info(port, page_id=None):
    query = f"?page={page_id}" if page_id else ""
    with urlopen(f"http://127.0.0.1:{port}/api/session{query}", timeout=2) as response:
        return json.load(response)


class OverlayWebDirectoryTests(unittest.TestCase):
    def setUp(self):
        self.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication(["overlay-web-test", "-platform", "offscreen"])
        self.enterContext(patch.object(websocket_server, "_try_listen_pair", side_effect=local_http))
        self.enterContext(patch.object(websocket_server, "lan_ipv4_addresses", return_value=["127.0.0.1"]))
        self.manager = manager = OverlayManager.klass.__new__(OverlayManager.klass)
        self.addCleanup(manager._stop_all_ws_sessions)
        manager.scene = Scene()
        self.port = free_port()
        manager._web_options = (True, True, True, self.port)
        manager._profile_active = False
        manager._suspend_web_sync = False
        manager._page_chrome = {}
        manager._ws_sessions = {}
        manager._ws_directory_sessions = []
        manager._emit_visibility = Mock()
        manager._sync_telemetry_settings = Mock()
        manager._apply_all_onscreen = Mock()
        manager._refresh_page_chrome = Mock()
        manager._page_chrome_tuple = Mock(return_value=("websocket", False))

    def load_profile(self, *pages):
        self.manager.scene.next_pages = list(pages)
        self.manager._load_current_profile_scene()

    def test_web_page_uses_its_own_solid_background_in_the_jpeg(self):
        scene = OverlayScene()
        windowed = scene.active_page()
        self.assertEqual(canvas_fill_color(windowed["canvas"]).name(), "#00ff00")
        page = scene.add_page(output_mode="web")
        expected = QtGui.QColor(DEFAULT_WEB_BACKGROUND)
        self.assertEqual(canvas_fill_color(page["canvas"]), expected)

        view = OverlayView(scene, page_id=page["id"])
        self.addCleanup(view.close)
        session = websocket_server.OverlayWebsocketSession(scene, page["id"])
        session._view = view
        session._running = True
        for color in (expected, QtGui.QColor("#a34c70")):
            page["canvas"]["web_background_color"] = color.name()
            scene.changed.emit()
            session._on_frame_tick()
            jpeg = QtGui.QImage.fromData(session.latest_jpeg(), "JPG")
            self.assertFalse(jpeg.isNull())
            actual = jpeg.pixelColor(0, 0)
            for got, wanted in zip(actual.getRgb(), color.getRgb()):
                self.assertLessEqual(abs(got - wanted), 2)

        scene.set_page_output_mode("windowed")
        self.assertEqual(canvas_fill_color(page["canvas"]).name(), "#00ff00")
        scene.set_page_output_mode("web")
        self.assertEqual(canvas_fill_color(page["canvas"]).name(), "#a34c70")

    def test_legacy_web_color_is_preserved_when_loading_a_profile(self):
        scene = OverlayScene()
        scene.from_dict({"canvas": {"background_mode": "web", "chroma_color": "#766242"}, "widgets": []})
        self.assertEqual(scene.canvas["web_background_color"], "#766242")
        self.assertEqual(canvas_fill_color(scene.canvas).name(), "#766242")

    def test_pages_share_the_configured_port_across_profiles(self):
        old = web_page("old", "Old profile")
        other = web_page("old-extra", "Another old page")
        other["canvas"]["web_port"] = free_port()  # Old layouts can carry a per-page override.
        self.load_profile(old, other)
        first = self.manager._ws_sessions["old"]
        second = self.manager._ws_sessions["old-extra"]
        self.assertIs(second.listener, first.listener)
        self.assertEqual(first.http_port, self.port)
        self.assertEqual(second.http_port, self.port)
        self.assertEqual(session_info(self.port, "old-extra")["page_id"], "old-extra")
        self.assertEqual([page["id"] for page in session_info(self.port)["pages"]], ["old", "old-extra"])

        self.load_profile(web_page("new", "New profile"), web_page("new-extra", "New extra page"))
        self.assertIs(self.manager._ws_sessions["new"], first)
        self.assertIs(self.manager._ws_sessions["new-extra"], second)
        info = session_info(self.port, "new-extra")
        self.assertTrue(info["design_mode"])
        self.assertEqual(info["page_id"], "new-extra")
        self.assertEqual([page["id"] for page in info["pages"]], ["new", "new-extra"])
        old_link = session_info(self.port, "old-extra")
        self.assertEqual(old_link["page_id"], "")
        self.assertFalse(old_link["visible"])
        self.assertEqual(old_link["pages"], info["pages"])

    def test_listener_stays_online_for_empty_profiles(self):
        self.load_profile(web_page("old", "Old profile"))
        first = self.manager._ws_sessions["old"]
        self.load_profile()
        self.assertEqual(session_info(self.port)["pages"], [])
        self.manager._read_web_options = Mock(return_value=(True, True, False, self.port))
        self.manager._on_web_options_changed_ui()
        self.assertFalse(first.running)
        self.assertFalse(self.manager._ws_directory_sessions)

    def test_shutdown_releases_the_configured_port_and_restart_reuses_it(self):
        self.load_profile(web_page("first", "First"), web_page("second", "Second"))
        self.assertEqual(session_info(self.port, "second")["page_id"], "second")
        self.manager._stop_all_ws_sessions()
        self.load_profile(web_page("restarted", "Restarted"))
        self.assertEqual(session_info(self.port)["page_id"], "restarted")
        self.assertEqual(self.manager._ws_sessions["restarted"].http_port, self.port)

    def test_explicit_port_change_rebinds_all_pages(self):
        self.load_profile(web_page("first", "First"), web_page("second", "Second"))
        new_port = free_port()
        self.manager._read_web_options = Mock(return_value=(True, True, True, new_port))
        self.manager._on_web_options_changed_ui()
        self.assertEqual(session_info(new_port, "second")["page_id"], "second")
        self.assertEqual({page["http_port"] for page in session_info(new_port)["pages"]}, {new_port})
        self.assertTrue(websocket_server.port_is_bindable(self.port))

    def test_profile_unload_clears_old_pages_without_closing_the_browser_url(self):
        port = self.port
        self.load_profile(web_page("old", "Old profile"))
        self.manager._flush_dirty_scene = Mock()
        self.manager._stop_runtime_toggle = Mock()
        self.manager._hide_overlay_ui = Mock()
        with patch.object(gremlin.shared_state, "current_profile", None):
            self.manager._on_profile_unloaded_ui()
        self.assertEqual(session_info(port)["pages"], [])
        self.load_profile(web_page("new", "New profile"))
        self.assertEqual([page["id"] for page in session_info(port)["pages"]], ["new"])


if __name__ == "__main__":
    unittest.main()
