"""Check that browser URLs survive design-time overlay profile switches."""

import importlib.util
import json
import socket
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import ANY, Mock, patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from PySide6 import QtCore, QtGui, QtTest, QtWebSockets, QtWidgets

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import gremlin.base_profile
from gremlin import joystick_handling
from gremlin.ui import user_plugin_management
from gremlin.ui.obs_overlay import OverlayManager, websocket_server
from gremlin.ui.obs_overlay.model import DEFAULT_WEB_BACKGROUND, OverlayScene, annunciator_grid_items
from gremlin.ui.obs_overlay.overlay_window import OverlayView
from gremlin.ui.obs_overlay.widgets import canvas_fill_color


LISTEN_PAIR = websocket_server._try_listen_pair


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
    server = websocket_server._try_listen_http(port, handler, host="127.0.0.1")
    return (server, None, port, 0) if server is not None else None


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
        manager._web_index_requested = False
        manager._page_chrome = {}
        manager._ws_sessions = {}
        manager._ws_directory_sessions = []
        manager._web_pending_starts = {}
        manager._web_bind_deadline = None
        manager._web_bind_reported = False
        manager._web_bind_retry = QtCore.QTimer()
        manager._web_bind_retry.setSingleShot(True)
        manager._web_bind_retry.timeout.connect(manager._sync_web_servers)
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

    def test_web_frame_renders_annunciators_with_independent_lens_states(self):
        scene = OverlayScene()
        page = scene.add_page(output_mode="web")
        scene.add_widgets(annunciator_grid_items(1, 2, 12, 12))
        _, first, second = scene.widgets
        view = OverlayView(scene, page_id=page["id"])
        self.addCleanup(view.close)
        session = websocket_server.OverlayWebsocketSession(scene, page["id"])
        session._view = view
        session._running = True
        view.bus.poke(first["id"], (False, True), lock=True)
        view.bus.poke(second["id"], (False, False), lock=True)
        session._on_frame_tick(force=True)
        frame = QtGui.QImage.fromData(session.latest_jpeg(), "JPG")
        self.assertFalse(frame.isNull())
        on = frame.pixelColor(first["x"] + 16, first["y"] + 16)
        off = frame.pixelColor(second["x"] + 16, second["y"] + 16)
        self.assertGreater(on.red() - on.green(), 35)
        self.assertLess(abs(off.red() - off.green()), 20)

    def test_web_pointer_input_respects_each_annunciator_button_mode(self):
        scene = OverlayScene()
        page = scene.add_page(output_mode="web")
        scene.canvas["interactive"] = True
        scene.add_widgets(annunciator_grid_items(1, 3, backplate=False))
        indicator, momentary, toggle = scene.widgets
        momentary["style"]["annunciator_button_mode"] = "momentary"
        toggle["style"]["annunciator_button_mode"] = "toggle"
        view = OverlayView(scene, page_id=page["id"], touch_output=True)
        self.addCleanup(view.close)
        self.addCleanup(view.release_touch)
        session = websocket_server.OverlayWebsocketSession(scene, page["id"])
        session._view = view

        def pointer(item, event):
            session._handle_input(None, {"event": event, "x": item["x"] + 42, "y": item["y"] + 21})
            return view.bus.value_for(item)

        self.assertEqual(pointer(indicator, "down"), (False, False))
        self.assertEqual(pointer(momentary, "down"), (True, True))
        self.assertEqual(pointer(momentary, "up"), (False, False))
        self.assertEqual(pointer(toggle, "down"), (True, True))
        self.assertEqual(pointer(toggle, "up"), (True, True))
        self.assertEqual(pointer(toggle, "down"), (False, False))
        self.assertEqual(pointer(toggle, "up"), (False, False))

    def test_web_frame_renders_capped_toggle_in_both_positions(self):
        scene = OverlayScene()
        page = scene.add_page(output_mode="web")
        item = scene.add_widget("capped_toggle_spring_return", 12, 12)
        view = OverlayView(scene, page_id=page["id"])
        self.addCleanup(view.close)
        view.attach_bus()
        self.addCleanup(view.detach_bus)
        session = websocket_server.OverlayWebsocketSession(scene, page["id"])
        session._view = view
        session._running = True
        bounds = QtCore.QRect(item["x"], item["y"], item["w"], item["h"])
        frames = []
        for position in ("first", "last"):
            view.bus.poke(item["id"], (position, True), lock=True)
            session._on_frame_tick(force=True)
            frame = QtGui.QImage.fromData(session.latest_jpeg(), "JPG")
            self.assertFalse(frame.isNull())
            frames.append(frame.copy(bounds))
        self.assertNotEqual(frames[0], frames[1])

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

    def test_web_components_and_source_follow_page_edits_and_require_local_trust(self):
        from gremlin.ui.obs_overlay import web_extensions as extensions
        from gremlin.ui.obs_overlay.model import new_widget
        from gremlin.ui.obs_overlay.overlay_package import export_package, read_package

        config = gremlin.config.Configuration()
        self.enterContext(patch.dict(config._data, {extensions.TRUSTED: []}))
        self.enterContext(patch.object(config, "save"))
        scene = OverlayScene()
        page = scene.add_page(output_mode="web")
        page["canvas"].update(web_js="window.example = true;", web_css="#stage { color: red; }")
        item = new_widget("label", 18, 26)
        item["style"]["web_component"] = "weather"
        scene.add_widgets([item])
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "roundtrip.gexoverlay"
            export_package(scene, path)
            layout, _ = read_package(path)
            scene.from_dict(layout)
        page = scene.active_page()
        session = websocket_server.OverlayWebsocketSession(scene, page["id"])
        self.addCleanup(session.stop)
        self.assertTrue(session.start(self.port, visible=False))
        info = session_info(self.port, page["id"])
        self.assertNotIn("web_js", info)
        self.assertNotIn("web_css", info)
        self.assertEqual(info["components"][0]["component"], "weather")
        for kind in ("js", "css"):
            extensions.approve(kind, page["canvas"]["web_" + kind])
        session._refresh_session_info()
        trusted = session_info(self.port, page["id"])
        self.assertEqual(trusted["web_js"], "window.example = true;")
        self.assertEqual(trusted["web_css"], "#stage { color: red; }")
        page["canvas"]["web_js"] += "changed()"
        page["widgets"][0]["x"] = 72
        session._refresh_session_info()
        changed = session_info(self.port, page["id"])
        self.assertNotIn("web_js", changed)
        self.assertGreater(changed["web_revision"], trusted["web_revision"])
        self.assertEqual(changed["components"][0]["x"], 72)

    def test_star_citizen_sample_serves_shield_widget_without_live_plugin(self):
        scene = OverlayScene()
        path = ROOT / "examples" / "Overlay Demo Profile" / "Overlay Demo.xml"
        self.assertTrue(scene.load_for_profile(SimpleNamespace(profile_file=str(path), _readConfig=lambda **_: {})))
        page = next(p for p in scene.pages if p["name"] == "Star Citizen Telemetry")
        session = websocket_server.OverlayWebsocketSession(scene, page["id"])
        self.addCleanup(session.stop)
        self.assertTrue(session.start(self.port, visible=False))
        info = session_info(self.port, page["id"])
        rect = info["shield_demo"]
        self.assertLessEqual(rect["x"] + rect["w"], info["canvas_w"])
        self.assertLessEqual(rect["y"] + rect["h"], info["canvas_h"])
        for asset, marker in (
            ("sc-shields-demo.html", b"<sc-shields"),
            ("sc-shields.js", b'customElements.define("sc-shields"'),
            ("sc-shields.css", b".shield-dial"),
            ("sc-ship.png", b"\x89PNG"),
        ):
            with urlopen(f"http://127.0.0.1:{self.port}/{asset}", timeout=2) as response:
                self.assertIn(marker, response.read())
        session.set_page(scene.pages[0]["id"])
        self.assertNotIn("shield_demo", session.session_info)

    def test_listener_stays_online_for_empty_profiles(self):
        self.load_profile(web_page("old", "Old profile"))
        first = self.manager._ws_sessions["old"]
        self.load_profile()
        info = session_info(self.port)
        self.assertEqual(info["pages"], [])
        self.assertEqual(info["gex_version"], websocket_server.APPLICATION_VERSION)
        self.assertEqual(info["panel_layout_version"], websocket_server.SCENE_VERSION)
        with urlopen(f"http://127.0.0.1:{self.port}/?index=1", timeout=2) as response:
            self.assertIn(b'src="/made-with-gex.png"', response.read())
        with urlopen(f"http://127.0.0.1:{self.port}/made-with-gex.png", timeout=2) as response:
            self.assertEqual(response.headers.get_content_type(), "image/png")
            self.assertEqual(response.read(8), b"\x89PNG\r\n\x1a\n")
        self.manager._read_web_options = Mock(return_value=(True, True, False, self.port))
        self.manager._on_web_options_changed_ui()
        self.assertFalse(first.running)
        self.assertFalse(self.manager._ws_directory_sessions)

    def test_design_mode_starts_listener_without_pages_or_an_index_request(self):
        handler = lambda path: (200, b"Plugin page", "text/plain; charset=utf-8")
        self.addCleanup(websocket_server.unregister_http_get_mount, "/design-demo/", handler)
        websocket_server.register_http_get_mount("/design-demo/", handler, page_name="Design demo")

        self.load_profile()

        self.assertFalse(self.manager._web_index_requested)
        info = session_info(self.port)
        self.assertTrue(info["design_mode"])
        self.assertEqual(info["pages"], [{"id": "mount:/design-demo/", "name": "Design demo", "href": "/design-demo/"}])
        with urlopen(f"http://127.0.0.1:{self.port}/design-demo/", timeout=2) as response:
            self.assertEqual(response.read(), b"Plugin page")

    def test_design_mode_setting_controls_listener_with_no_pages(self):
        manager = self.manager
        manager._web_options = (True, True, False, self.port)
        self.load_profile()
        self.assertTrue(websocket_server.port_is_bindable(self.port))

        manager._read_web_options = Mock(return_value=(True, True, True, self.port))
        manager._on_web_options_changed_ui()
        self.assertTrue(session_info(self.port)["design_mode"])

        new_port = free_port()
        manager._read_web_options.return_value = (True, True, True, new_port)
        manager._on_web_options_changed_ui()
        self.assertTrue(session_info(new_port)["design_mode"])
        self.assertTrue(websocket_server.port_is_bindable(self.port))

        manager._read_web_options.return_value = (True, True, False, new_port)
        manager._on_web_options_changed_ui()
        self.assertTrue(websocket_server.port_is_bindable(new_port))

    def test_index_starts_on_demand_without_an_overlay_page(self):
        manager = self.manager
        manager._ensure_current_profile_scene = Mock()
        manager._web_options = (True, True, False, self.port)
        self.load_profile()
        self.assertTrue(websocket_server.port_is_bindable(self.port))
        self.assertEqual(manager.web_index_url(), f"http://127.0.0.1:{self.port}/?index=1")
        session = manager._ws_directory_sessions[0]
        self.assertEqual(session_info(self.port)["pages"], [])
        self.assertTrue(session_info(self.port)["design_mode"])

        self.load_profile(web_page("panel", "Flight panel"))
        self.assertIs(manager._ws_sessions["panel"], session)
        manager._profile_active = True
        manager._sync_web_servers()
        self.assertFalse(session_info(self.port)["design_mode"])
        self.assertFalse(session_info(self.port)["visible"])
        self.assertEqual(manager.web_index_url(), f"http://127.0.0.1:{self.port}/?index=1")
        self.assertEqual([page["id"] for page in session_info(self.port)["pages"]], ["panel"])

        manager._read_web_options = Mock(return_value=(True, False, False, self.port))
        manager._on_web_options_changed_ui()
        self.assertIsNone(manager.web_index_url())
        self.assertTrue(websocket_server.port_is_bindable(self.port))

    def test_named_http_mount_is_listed_until_unregistered(self):
        self.load_profile(web_page("panel", "Flight panel"))
        handler = Mock(return_value=(200, b"Hauling catalog", "text/plain"))
        self.addCleanup(websocket_server.unregister_http_get_mount, "/sc-hauling/", handler)
        websocket_server.register_http_get_mount("/sc-hauling/", handler, page_name="Star Citizen Hauling Catalog")

        pages = session_info(self.port)["pages"]
        self.assertEqual(pages[0]["id"], "panel")
        self.assertEqual(pages[1], {
            "id": "mount:/sc-hauling/", "name": "Star Citizen Hauling Catalog", "href": "/sc-hauling/",
        })
        with urlopen(f"http://127.0.0.1:{self.port}{pages[1]['href']}", timeout=2) as response:
            self.assertEqual(response.read(), b"Hauling catalog")
        handler.assert_called_once_with("")

        websocket_server.unregister_http_get_mount("/sc-hauling/", handler)
        self.assertEqual([page["id"] for page in session_info(self.port)["pages"]], ["panel"])

    def _cockpit_plugin(self, *, open_index_first=False, web_enabled=True):
        from gremlin import delivered_plugins, user_plugin

        self.enterContext(patch.object(gremlin.shared_state, "current_profile", None))
        self.enterContext(patch.object(gremlin.shared_state, "profile_loading", False))
        self.enterContext(patch.object(gremlin.shared_state, "is_running", False))
        self.enterContext(patch.object(joystick_handling, "_joystick_initialized", True))
        joystick_handling.registerSpecialDevices()
        profile = gremlin.shared_state.current_profile = gremlin.base_profile.Profile()
        profile.build_inheritance_tree()
        self.manager._ensure_current_profile_scene = Mock()
        self.manager._web_options = (True, web_enabled, False, self.port)
        self.enterContext(patch("gremlin.ui.obs_overlay.OverlayManager", return_value=self.manager))
        config = SimpleNamespace(startup_overlay_enabled=True, overlay_web_services_enabled=web_enabled,
                                 overlay_web_server_in_design_mode=False, overlay_web_port=self.port)
        self.enterContext(patch.object(user_plugin_management, "Configuration", return_value=config))
        if open_index_first:
            self.assertTrue(self.manager.web_index_url())
            self.assertEqual(session_info(self.port)["pages"], [])
        path = user_plugin.resolve_plugin_path(delivered_plugins.STAR_CITIZEN)
        plugin_class = user_plugin.get_plugin_class(path)
        self.enterContext(patch.object(plugin_class.telemetry_backend, "telemetry_enabled", return_value=False))
        self.enterContext(patch.dict(plugin_class.on_added.__globals__, install_panels=lambda _: True))
        controller = user_plugin_management.ModuleManagementController(profile)
        controller.new_module(path)
        instance = profile.plugins[0].instances[0]
        self.addCleanup(instance.unload_plugin_module)
        return instance.plugin_module

    def test_on_demand_index_includes_star_citizen_cockpit(self):
        plugin = self._cockpit_plugin()
        self.assertTrue(websocket_server.port_is_bindable(self.port))
        self.assertTrue(self.manager.web_index_url())
        self.assertEqual([p["name"] for p in session_info(self.port)["pages"]], ["Star Citizen Cockpit"])
        with urlopen(f"http://127.0.0.1:{self.port}/star-citizen/", timeout=2) as response:
            self.assertIn(b"Telemetry schema", response.read())
        plugin._unmount_web_panels()
        self.assertEqual(session_info(self.port)["pages"], [])

    def test_adding_cockpit_to_running_index_registers_once(self):
        plugin = self._cockpit_plugin(open_index_first=True)
        plugin._check_web_panels()
        self.assertEqual([p["name"] for p in session_info(self.port)["pages"]], ["Star Citizen Cockpit"])
        self.manager.web_index_url()
        self.assertEqual([p["href"] for p in session_info(self.port)["pages"]], ["/star-citizen/"])

    def test_validation_button_reports_stopped_services_without_starting_them(self):
        plugin = self._cockpit_plugin()
        panel = plugin._settings_panel
        button = next(b for b in panel.findChildren(QtWidgets.QPushButton) if b.text().startswith("Validate GEX"))
        with (
            patch.object(plugin.telemetry_backend, "has_synchronized_schema", return_value=False),
            patch.object(QtWidgets.QMessageBox, "warning") as warning,
        ):
            button.click()
            report = warning.call_args.args[2]
            self.assertIn("Stopped", report)
            self.assertIn("Import / Update Schema", report)
            self.assertIn("Missing profile pages", report)
            self.assertTrue(websocket_server.port_is_bindable(self.port))
            self.assertIsNone(plugin._cockpit_panel.mounted_prefix)

    def test_validation_reports_live_cockpit_and_detects_unmounted_panels(self):
        plugin = self._cockpit_plugin(open_index_first=True)
        pages = plugin.on_added.__globals__["PAGES"]
        self.manager.scene.pages = [web_page(key, name) for key, (name, _) in pages.items()]
        with (
            patch.object(plugin.telemetry_backend, "has_synchronized_schema", return_value=True),
            patch.object(QtWidgets.QMessageBox, "information") as info,
            patch.object(QtWidgets.QMessageBox, "warning") as warning,
        ):
            plugin._settings_panel._validate_configuration()
            warning.assert_not_called()
            report = info.call_args.args[2]
            self.assertEqual(report.count("— Pass"), 3)
            self.assertIn(str(self.port), report)
            plugin._unmount_web_panels()
            plugin._settings_panel._validate_configuration()
            self.assertIn("not registered", warning.call_args.args[2])

    def test_cockpit_button_respects_disabled_web_services(self):
        plugin = self._cockpit_plugin(web_enabled=False)
        with patch.object(QtGui.QDesktopServices, "openUrl") as browser, patch.object(user_plugin_management, "MessageBoxWarning") as warning:
            plugin.open_web_panel(plugin._cockpit_panel)
            warning.assert_called_once()
            browser.assert_not_called()
        self.assertTrue(websocket_server.port_is_bindable(self.port))
        self.assertIsNone(plugin._cockpit_panel.mounted_prefix)

    def test_cockpit_button_starts_index_on_demand(self):
        self.enterContext(patch.object(websocket_server, "lan_ipv4_addresses", return_value=["192.168.1.42", "10.0.0.2"]))
        plugin = self._cockpit_plugin()
        with patch.object(QtGui.QDesktopServices, "openUrl") as browser, patch.object(user_plugin_management, "MessageBoxWarning") as warning:
            plugin.open_web_panel(plugin._cockpit_panel)
            warning.assert_not_called()
            browser.assert_called_once_with(QtCore.QUrl(f"http://192.168.1.42:{self.port}/star-citizen/"))
        self.assertEqual([p["name"] for p in session_info(self.port)["pages"]], ["Star Citizen Cockpit"])

    def _hauling_plugin(self, *, design_enabled=True):
        self.enterContext(patch.object(gremlin.shared_state, "current_profile", None))
        device_state = {name: getattr(joystick_handling, name) for name in (
            "_all_devices_map", "_special_devices_map", "_special_devices", "_config_devices_map", "_config_devices",
        )}
        self.enterContext(patch.multiple(joystick_handling, _joystick_initialized=True, **device_state))
        joystick_handling.registerSpecialDevices()
        profile = gremlin.base_profile.Profile()
        gremlin.shared_state.current_profile = profile
        profile.build_inheritance_tree()
        plugin_file = ROOT / "local_plugins/star_citizen_hauling/plugin.py"
        spec = importlib.util.spec_from_file_location("hauling_test", plugin_file)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        plugin = module.plugin_class(profile)
        self.addCleanup(plugin.stop)
        self.addCleanup(plugin.detach)
        manager = self.manager
        manager.scene = OverlayScene()
        manager._ensure_current_profile_scene = Mock()
        manager._web_options = (True, True, design_enabled, self.port)
        config = SimpleNamespace(startup_overlay_enabled=True, overlay_web_services_enabled=True,
                                 overlay_web_server_in_design_mode=design_enabled, overlay_web_port=self.port)
        self.enterContext(patch("gremlin.ui.obs_overlay.OverlayManager", return_value=manager))
        self.enterContext(patch.object(user_plugin_management, "Configuration", return_value=config))
        self.enterContext(patch.object(module, "Configuration", return_value=config))
        self.enterContext(patch.object(gremlin.shared_state, "is_running", False))
        data_dir = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.object(module, "userprofile_path", return_value=data_dir))
        return plugin, module, config, Path(data_dir)

    def test_hauling_plugin_serves_its_catalog_without_adding_an_overlay_page(self):
        plugin, _, _, _ = self._hauling_plugin(design_enabled=False)
        pages = list(self.manager.scene.pages)
        self.assertIsNone(plugin._mount_web_panels())
        with patch.object(gremlin.shared_state, "is_running", True):
            plugin._start_runtime()
        self.assertEqual(self.manager.scene.pages, pages)
        self.assertIn("Star Citizen Hauling Catalog", [page["name"] for page in session_info(self.port)["pages"]])
        with urlopen(f"http://127.0.0.1:{self.port}/sc-hauling/", timeout=2) as response:
            self.assertIn(b"<title>Hauling catalog</title>", response.read())
        plugin._stop_runtime()
        self.assertEqual(session_info(self.port)["pages"], [])

    def test_hauling_bot_autostart_reuses_an_existing_process(self):
        plugin, module, _, data_dir = self._hauling_plugin(design_enabled=False)
        processes = self.enterContext(patch.object(module.psutil, "process_iter", return_value=[]))
        launch = self.enterContext(patch.object(module.subprocess, "Popen"))
        launch.return_value.poll.return_value = None
        plugin.settings.update({"discord-server-id": "123456789012345678", "discord-user-id": "876543210987654321",
                                "discord-python": "C:/Python/python.exe"})
        plugin.start()
        launch.assert_not_called()
        plugin.stop()
        plugin.settings["discord-auto"] = True
        command = ["C:/Python/python.exe", str(Path(module.__file__).parent / "discord_bot.py"),
                   "--guild-id", plugin.settings["discord-server-id"], "--owner-id", plugin.settings["discord-user-id"],
                   "--origin", f"http://127.0.0.1:{self.port}", "--state-dir", str(data_dir / "sc-hauling"),
                   "--minimized-console"]
        processes.return_value = [SimpleNamespace(info={"cmdline": command})]
        plugin.start()
        launch.assert_not_called()
        plugin.stop()
        processes.return_value = []
        plugin.start()
        launch.assert_called_once_with(command, creationflags=module.subprocess.CREATE_NEW_CONSOLE, startupinfo=ANY)
        startup = launch.call_args.kwargs["startupinfo"]
        self.assertTrue(startup.dwFlags & module.subprocess.STARTF_USESHOWWINDOW)
        self.assertEqual(startup.wShowWindow, module.win32con.SW_SHOWMINNOACTIVE)
        plugin.stop()
        plugin.start()
        self.assertEqual(launch.call_count, 1)

    def test_hauling_catalog_opens_in_design_mode_and_survives_profile_run(self):
        plugin, module, config, data_dir = self._hauling_plugin()
        panel = plugin.panels["Hauling Settings"]
        chart_path = data_dir / "chart.json"
        chart_data = json.loads((Path(module.__file__).parent / "chart.json").read_bytes())
        chart_path.write_text(json.dumps(chart_data), encoding="utf-8")
        module._CHART_PATH = chart_path
        legacy = {"Default ship capacity (SCU)": SimpleNamespace(value=8)}
        self.assertEqual(plugin.migrate_variables(legacy), list(legacy))
        self.assertEqual(panel.values["capacity"], 8)
        url = f"http://127.0.0.1:{self.port}/sc-hauling/"
        with patch("PySide6.QtGui.QDesktopServices.openUrl", return_value=True) as open_url:
            plugin.open_web_panel(plugin.web_panels[0])
        self.assertEqual(open_url.call_args.args[0].toString(), url)
        self.assertIsNone(plugin._worker)
        with urlopen(url + "catalog.json", timeout=2) as response:
            catalog = json.load(response)
            self.assertIn("design mode", catalog["status"])
            self.assertEqual(catalog["ship_capacity_scu"], 8)

        ident = plugin.catalog().add({
            "title": "Scrap haul",
            "deliveries": [{"commodity": "Scrap", "destination": "Covalex Distribution Center S4DC05",
                            "scu": 16, "pickups": [{"location": "Port Tressler"}]}],
        }, b"")
        request = Request(url + "route", json.dumps({"ids": [ident], "start": "Port Tressler"}).encode(),
                          headers={"Origin": url.partition("/sc-hauling/")[0], "Content-Type": "application/json"})
        with urlopen(request, timeout=2) as response:
            route = json.load(response)
            self.assertEqual(route["capacity_scu"], 8)
            self.assertEqual([visit["load_scu"] for visit in route["visits"]], [8, 0, 8, 0])

        panel.editors["capacity"].setValue(16)
        payload = plugin.to_xml()
        panel.editors["capacity"].setValue(0)
        plugin.from_xml(payload)
        with patch.object(gremlin.shared_state, "is_running", True):
            plugin._start_runtime()
        with urlopen(url + "catalog.json", timeout=2) as response:
            catalog = json.load(response)
            self.assertIn("press the configured capture button", catalog["status"])
            self.assertEqual(catalog["ship_capacity_scu"], 16)
            previous_revision = catalog["chart_revision"]

        def refresh(callback_name, downloaded_chart):
            with (
                patch.object(module._chart_sources, "download_chart", return_value=downloaded_chart),
                patch.object(module, callback_name) as notice,
            ):
                self.assertTrue(module._chart_refresh_slot.acquire(blocking=False))
                module._download_star_chart(panel._chart_refreshed)
                return notice

        chart_data["source"]["build"] = "test chart update"
        refreshed = refresh("MessageBox", chart_data)
        self.assertIn("test chart update", refreshed.call_args.args[1])
        with urlopen(url + "catalog.json", timeout=2) as response:
            self.assertNotEqual(json.load(response)["chart_revision"], previous_revision)

        saved = chart_path.read_bytes()
        with self.assertLogs("system", level="WARNING"):
            notice = refresh("MessageBoxWarning", {**chart_data, "points": []})
        notice.assert_called_once()
        self.assertEqual(chart_path.read_bytes(), saved)
        plugin._stop_runtime()
        with urlopen(url + "catalog.json", timeout=2) as response:
            self.assertIn("design mode", json.load(response)["status"])
        config.overlay_web_server_in_design_mode = False
        plugin._check_web_panels()
        self.assertEqual(session_info(self.port)["pages"], [])

    def test_http_mount_post_requires_a_same_origin_json_request(self):
        self.load_profile(web_page("panel", "Flight panel"))
        handler = Mock(return_value=(404, b"", "text/plain"))
        post = Mock(return_value=(200, b'{"count":1}', "application/json"))
        self.addCleanup(websocket_server.unregister_http_get_mount, "/sc-hauling/", handler)
        websocket_server.register_http_get_mount("/sc-hauling/", handler, post_handler=post)
        origin = f"http://127.0.0.1:{self.port}"
        url = f"{origin}/sc-hauling/manage/screenshots"

        for origin_header in ({}, {"Origin": "http://example.invalid"}):
            request = Request(url, b'{"ids":[1]}', headers={"Content-Type": "application/json", **origin_header})
            with self.assertRaises(HTTPError) as error:
                urlopen(request, timeout=2)
            self.assertEqual(error.exception.code, 403)
            error.exception.close()
        post.assert_not_called()
        request = Request(url, b'{"ids":[1]}', headers={"Origin": origin, "Content-Type": "application/json"})
        with urlopen(request, timeout=2) as response:
            self.assertEqual(json.load(response), {"count": 1})
        post.assert_called_once_with("manage/screenshots", {"ids": [1]})

    def test_shutdown_releases_the_configured_port_and_restart_reuses_it(self):
        self.load_profile(web_page("first", "First"), web_page("second", "Second"))
        with socket.create_connection(("127.0.0.1", self.port), timeout=2) as client:
            client.sendall(b"GET /api/session?page=second HTTP/1.1\r\nHost: localhost\r\n\r\n")
            response = bytearray()
            while chunk := client.recv(4096):
                response.extend(chunk)
            info = json.loads(response.split(b"\r\n\r\n", 1)[1])
            self.assertEqual(info["page_id"], "second")
            # Leave the browser end open after the server sent its response and EOF.
            self.manager._stop_all_ws_sessions()
            with self.assertRaises(OSError):
                socket.create_connection(("127.0.0.1", self.port), timeout=0.5).close()
            self.load_profile(web_page("second", "Second"))
            restarted = session_info(self.port, "second")
            self.assertNotEqual(info["listener_id"], restarted["listener_id"])
            self.assertEqual(restarted["page_id"], "second")
            self.assertEqual(restarted["http_port"], self.port)

    def test_exit_releases_both_http_and_websocket_ports(self):
        port, ws_port = websocket_server.find_free_http_ws_ports(19100)
        self.manager._web_options = (True, True, True, port)
        with patch.object(websocket_server, "_try_listen_pair", side_effect=LISTEN_PAIR):
            self.load_profile(web_page("panel", "Panel"))
        session = self.manager._ws_sessions["panel"]
        self.assertEqual(session.ws_port, ws_port)
        listener = session.listener
        server = listener._ws_server
        server.newConnection.disconnect(listener._on_new_connection)

        def accept_test_client():
            sock = server.nextPendingConnection()
            sock.disconnected.connect(lambda: None)
            sock.textMessageReceived.connect(lambda _message: None)
            session._clients.append(sock)

        server.newConnection.connect(accept_test_client)
        client = QtWebSockets.QWebSocket()
        self.addCleanup(client.abort)
        client.open(QtCore.QUrl(f"ws://127.0.0.1:{ws_port}/"))
        for _ in range(40):
            if session.client_count:
                break
            QtTest.QTest.qWait(50)
        self.assertEqual(session.client_count, 1)
        self.assertEqual(self.manager.stop_web_for_exit(), ())
        self.assertEqual(session.client_count, 0)
        self.assertTrue(websocket_server.port_is_bindable(port))
        self.assertTrue(websocket_server.port_is_bindable(ws_port))

    def test_shutdown_port_check_waits_and_reports_a_port_still_in_use(self):
        with socket.socket() as blocker:
            blocker.bind(("127.0.0.1", 0))
            blocker.listen()
            port = blocker.getsockname()[1]
            self.assertEqual(websocket_server.wait_for_released_ports({port}, timeout=0), (port,))
            release = threading.Timer(0.1, blocker.close)
            release.start()
            try:
                self.assertEqual(websocket_server.wait_for_released_ports({port}, timeout=2), ())
            finally:
                release.join()

    def test_shutdown_disconnects_an_idle_http_client_before_rebinding(self):
        self.load_profile(web_page("first", "First"))
        server = self.manager._ws_sessions["first"].listener._http
        accepted = threading.Event()
        get_request = server.get_request

        def signal_accept():
            request = get_request()
            accepted.set()
            return request

        with patch.object(server, "get_request", side_effect=signal_accept):
            with socket.create_connection(("127.0.0.1", self.port), timeout=2) as client:
                self.assertTrue(accepted.wait(2))
                self.manager._stop_all_ws_sessions()
                self.assertEqual(client.recv(1), b"")
                self.assertTrue(websocket_server.port_is_bindable(self.port))

    def test_retries_a_temporarily_busy_port_for_all_pages(self):
        self.manager._overlays = {}
        with (
            self.assertNoLogs("system", level="ERROR"),
            patch("gremlin.ui.obs_overlay.apply_onscreen_geometry"),
            patch.object(websocket_server.OverlayWebsocketSession, "set_visible", autospec=True) as set_visible,
        ):
            with socket.socket() as blocker:
                blocker.bind(("127.0.0.1", self.port))
                blocker.listen()
                self.load_profile(web_page("first", "First"), web_page("second", "Second"))
                self.assertTrue(self.manager._web_bind_retry.isActive())
                self.assertEqual(self.manager.websocket_last_error(), "")
                self.manager._show_page_ui("second", auto=True)

            for _ in range(20):
                if not self.manager._web_bind_retry.isActive():
                    break
                QtTest.QTest.qWait(50)
            set_visible.assert_called_once_with(self.manager._ws_sessions["second"], True)
        self.assertEqual([page["id"] for page in session_info(self.port)["pages"]], ["first", "second"])
        self.assertIs(self.manager._ws_sessions["first"].listener, self.manager._ws_sessions["second"].listener)

    @unittest.skipUnless(hasattr(socket, "SO_EXCLUSIVEADDRUSE"), "Windows socket regression")
    def test_busy_port_skips_binding_without_a_first_chance_exception(self):
        with socket.socket() as blocker:
            blocker.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
            blocker.bind(("127.0.0.1", 0))  # A bound client socket need not be listening.
            port = blocker.getsockname()[1]
            self.manager._web_options = (True, True, True, port)
            self.manager._web_bind_deadline = 0  # The retry window has elapsed.
            self.manager._WEB_BIND_BUSY_RETRY_MS = 25
            errors = []

            def trace(frame, event, args):
                if event == "exception" and frame.f_globals is vars(websocket_server) and isinstance(args[1], (OSError, RuntimeError)):
                    errors.append(args[1])
                return trace

            original_trace = sys.gettrace()
            try:
                sys.settrace(trace)
                self.assertFalse(websocket_server.port_is_bindable(port))
                with self.assertLogs("system", level="ERROR") as logs:
                    self.load_profile(web_page("panel", "Panel"))
            finally:
                sys.settrace(original_trace)

            self.assertEqual(errors, [])
            self.assertFalse(self.manager._ws_sessions["panel"].running)
            self.assertIn(f"Could not open Web server port {port}", "\n".join(logs.output))

        with self.assertNoLogs("system", level="ERROR"):
            for _ in range(20):
                if not self.manager._web_bind_retry.isActive():
                    break
                QtTest.QTest.qWait(25)
        self.assertEqual(session_info(port)["pages"][0]["id"], "panel")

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
