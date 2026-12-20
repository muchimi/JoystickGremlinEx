# Copyright (C) 2026 EMCS (Gremlin Ex (GEX) contributions)
# Module created by Lolo350 for GremlinEx
#
# Written for Gremlin Ex by Muchimi
# Some portions are derived from the original 2019 Joystick Gremlin by Lionel Ott and other contributors.
#
# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU General Public License as published by
# the Free Software Foundation, either version 3 of the License, or
# (at your option) any later version.
#
# This program is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE. See the
# GNU General Public License for more details.
#
# You should have received a copy of the GNU General Public License
# along with this program. If not, see <https://www.gnu.org/licenses/>.

"""OBS chromakey overlay designer and capture window."""

from __future__ import annotations

import logging
import time

from psygnal import Signal
from PySide6 import QtCore
from shiboken6 import Shiboken

import gremlin.config
import gremlin.diagnostics
import gremlin.event_handler
import gremlin.shared_state
import gremlin.util
from gremlin.singleton_decorator import SingletonDecorator
from gremlin.telemetry import TelemetryHub

from .bindings import binding_is_configured, read_toggle_active, toggle_follows_level
from .designer import OverlayDesignerWidget
from .model import (
    ANCHOR_KEYS,
    RUNTIME_HOLD_ACTIONS,
    RUNTIME_NUDGE_DELTA,
    OverlayScene,
    _overlay_payload_has_content,
    is_websocket_mode,
    normalize_background_mode,
    normalize_runtime_bindings,
)
from .overlay_window import OverlayWindow, apply_onscreen_geometry
from . import websocket_server
from .websocket_server import OverlayWebsocketSession, wait_for_released_ports
from .widgets import live_window_is_layered

syslog = logging.getLogger("system")


@SingletonDecorator
class OverlayManager:
    """Owns the shared scene, designer, and overlay windows (one per visible page)."""

    _WEB_BIND_GRACE_SECONDS = 5
    _WEB_BIND_RETRY_MS = 250
    _WEB_BIND_BUSY_RETRY_MS = 2000

    visibility_changed = Signal()
    websocket_status_changed = Signal()

    def __init__(self):
        self.scene = OverlayScene()
        from .custom_modules import OverlayModuleRuntime

        self._custom_modules = self.scene.custom_modules = OverlayModuleRuntime(self.scene)
        self._overlays: dict[str, OverlayWindow] = {}
        self._ws_sessions: dict[str, OverlayWebsocketSession] = {}
        self._ws_directory_sessions: list[OverlayWebsocketSession] = []
        self._web_pending_starts: dict[str, bool] = {}
        self._web_bind_deadline = None
        self._web_bind_reported = False
        self._web_bind_retry = QtCore.QTimer()
        self._web_bind_retry.setSingleShot(True)
        self._web_bind_retry.timeout.connect(self._sync_web_servers)
        self._profile_active = bool(gremlin.shared_state.is_running)
        self._suspend_web_sync = False
        self._web_index_requested = False
        self._web_options = self._read_web_options()
        self._hooks = False
        self._auto_shown = False
        self._page_chrome: dict[str, tuple] = {}
        self._page_visible_flags: dict[str, bool] = {}
        self._toggle_timer = None
        self._toggle_active: dict[str, bool] = {}
        self._runtime_binding_active: dict[str, bool] = {}
        self._runtime_nudge_ticks: dict[str, int] = {}
        self._recreate_pending: set[str] = set()
        self._stream_page_id: str | None = None
        self._bind_profile_hooks()
        self.scene.load_for_profile()
        self._sync_telemetry_settings()
        self._apply_all_onscreen()
        self._refresh_page_chrome()
        self.scene.changed.connect(self._on_scene_changed)
        self.scene.page_window_move_requested.connect(self._on_page_window_move)
        try:
            self.scene.mouse_reposition_changed.connect(self._on_mouse_reposition_banner)
        except Exception:
            pass
        self._sync_web_servers()

    def _bind_profile_hooks(self):
        if self._hooks:
            return
        el = gremlin.event_handler.EventListener()
        el.profile_loaded.connect(self._on_profile_loaded)
        el.profile_unloaded.connect(self._on_profile_unloaded)
        el.profile_started.connect(self._on_profile_started)
        el.profile_stop.connect(self._on_profile_stop)
        el.tabs_loaded.connect(self._on_tabs_loaded)
        el.config_option_changed.connect(self._on_web_options_changed)
        try:
            el.shutdown.connect(self._on_shutdown)
        except Exception:
            pass
        self._hooks = True

    def _on_shutdown(self, *_args):
        gremlin.util.InvokeUiMethod(self._on_shutdown_ui)

    def _on_shutdown_ui(self):
        from .ocr_track import OcrOverlayTracker

        self._suspend_web_sync = True
        self._custom_modules.stop()
        OcrOverlayTracker().stop_runtime()
        # Overlay disk writes happen only on profile save — sync tallies in memory.
        try:
            self.scene.save_now()
        except Exception as err:
            syslog.warning(f"OBS OVERLAY: shutdown sync failed: {err}")
        self._stop_all_ws_sessions()

    def stop_web_for_exit(self) -> tuple[int, ...]:
        """Stop Web sessions and wait for their ports before quitting GEX."""
        self._suspend_web_sync = True
        ports = {
            port
            for session in (*self._ws_sessions.values(), *self._ws_directory_sessions)
            for port in (session.http_port, session.ws_port)
            if port
        }
        self._stop_all_ws_sessions()
        return wait_for_released_ports(ports)

    def _apply_all_onscreen(self):
        for page in self.scene.pages:
            apply_onscreen_geometry(self.scene, emit=False, page_id=page["id"])

    def _page_chrome_tuple(self, page_id: str) -> tuple:
        canvas = self.scene.canvas_for(page_id)
        return (
            normalize_background_mode(canvas.get("background_mode")),
            live_window_is_layered(canvas),
        )

    def _refresh_page_chrome(self):
        self._page_chrome = {page["id"]: self._page_chrome_tuple(page["id"]) for page in self.scene.pages}
        self._page_visible_flags = {page["id"]: bool(page.get("visible", True)) for page in self.scene.pages}

    def _load_current_profile_scene(self):
        modules = getattr(self, "_custom_modules", None)
        if modules is not None:
            modules.stop()
            modules.status.clear()
        self._keep_design_web_listeners()
        self.scene.load_for_profile()
        self._sync_telemetry_settings()
        self._apply_all_onscreen()
        self._refresh_page_chrome()
        self._sync_web_servers()

    def _on_profile_loaded(self):
        # profile_loaded is a psygnal Signal and may fire on the profile-load
        # worker thread — never touch Qt widgets / scene emits from there.
        gremlin.util.InvokeUiMethod(self._on_profile_loaded_ui)

    def _flush_dirty_scene(self) -> bool:
        """Sync live tallies into memory before start/stop/reload. No disk write.

        Overlay layout is persisted only when the GEX profile is saved.
        """
        try:
            from .sys_stats import ManualCounterTracker

            if ManualCounterTracker().sync_into_scene(self.scene):
                self.scene._dirty = True
        except Exception:
            pass
        return True

    def _on_profile_loaded_ui(self):
        from .ocr_track import OcrOverlayTracker

        OcrOverlayTracker().stop_runtime()
        # Persist previous layout only to the profile that owned it, then always
        # replace the designer scene with the newly loaded profile's overlay.
        self._flush_dirty_scene()
        self._load_current_profile_scene()

    def _on_profile_unloaded(self):
        # Same as loaded: unload runs on WorkManager; inspector rebuild must
        # stay on the UI thread or GEX hangs (Not Responding).
        gremlin.util.InvokeUiMethod(self._on_profile_unloaded_ui)

    def _on_profile_unloaded_ui(self):
        self._flush_dirty_scene()
        modules = getattr(self, "_custom_modules", None)
        if modules is not None:
            modules.stop()
            modules.status.clear()
        self._stop_runtime_toggle()
        self._profile_active = False
        self._keep_design_web_listeners()
        was_suspended = self._suspend_web_sync
        self._suspend_web_sync = True
        try:
            self._hide_overlay_ui()
        finally:
            self._suspend_web_sync = was_suspended
        # current_profile is often None during a swap or File → New. Drop the
        # previous layout from memory so the Overlay tab does not keep showing
        # it. Overlay edits are not flushed to disk here — only a profile save
        # persists them. File open emits profile_loaded to replace this blank;
        # New Profile leaves the blank scene in place.
        if gremlin.shared_state.current_profile is None:
            self.scene._profile_key = None
            self.scene._path = None
            self.scene._reset_default_pages(emit=True)
            self.scene._dirty = False
            self._refresh_page_chrome()
            return
        # Worker already pointed current_profile at the next file — load it now
        # so the Overlay tab does not keep showing the previous layout.
        self._load_current_profile_scene()

    def _on_tabs_loaded(self):
        gremlin.util.InvokeUiMethod(self._ensure_current_profile_scene)

    def _on_profile_started(self):
        gremlin.util.InvokeUiMethod(self._on_profile_started_ui)

    def _on_profile_started_ui(self):
        gremlin.diagnostics.breadcrumb("overlay profile start")
        # Flush renames/edits before runtime so deactivate cannot reload stale names.
        self._flush_dirty_scene()
        # Runtime must honor widget visibility conditions (not designer Show-all).
        self.scene.set_preview_show_all(False)
        # Snapshot designed layout so the control panel can Reset to canvas settings.
        self.scene.capture_layout_baseline()
        self._profile_active = True
        modules = getattr(self, "_custom_modules", None)
        if modules is not None:
            modules.start()
        self._sync_web_servers()
        self._start_runtime_toggle()
        auto_ids = []
        for page in self.scene.pages:
            if not page.get("visible", True) or not page.get("canvas", {}).get("show_on_profile_start"):
                continue
            binding = page.get("canvas", {}).get("toggle_binding")
            # A released state toggle must not open the window at start.
            if toggle_follows_level(binding) and binding_is_configured(binding) and not read_toggle_active(binding):
                continue
            auto_ids.append(page["id"])
        if auto_ids:
            self._auto_shown = True
            QtCore.QTimer.singleShot(0, lambda: self.show_overlay(auto=True, page_ids=auto_ids) if self._profile_active else None)
        if self.scene.show_control_panel_on_profile_start:
            QtCore.QTimer.singleShot(0, lambda: self.open_control_panel())
        self._poll_toggle()

    def _on_profile_stop(self):
        gremlin.util.InvokeUiMethod(self._on_profile_stop_ui)

    def _on_profile_stop_ui(self):
        gremlin.diagnostics.breadcrumb("overlay profile stop")
        self._profile_active = False
        modules = getattr(self, "_custom_modules", None)
        if modules is not None:
            modules.stop()
        self._flush_dirty_scene()
        self._release_overlay_touch()
        try:
            self.scene.set_mouse_reposition(False)
        except Exception:
            pass
        try:
            self.scene.clear_visibility_overrides()
            self.scene.clear_enabled_overrides()
        except Exception:
            pass
        self._sync_mouse_reposition_banner()
        self._stop_runtime_toggle()
        try:
            if self.scene.reset_variables_on_deactivate():
                from .bindings import OverlayValueBus

                OverlayValueBus().refresh()
        except Exception:
            pass
        try:
            from .ocr_track import OcrOverlayTracker

            OcrOverlayTracker().stop_runtime()
        except Exception:
            pass
        auto = self._auto_shown or any(page.get("canvas", {}).get("show_on_profile_start") for page in self.scene.pages)
        attached = any(window is not None and Shiboken.isValid(window) and getattr(window, "_host_attached", False) for window in self._overlays.values())
        self._auto_shown = False
        # Always tear down live / app-share overlays on deactivate — a detached
        # child that Qt still thinks is hidden leaves a ghost HWND + host cursor
        # over GEX.
        if auto or attached or self._overlays or self._ws_sessions:
            self.hide_overlay()
        self._sync_web_servers()

    def _start_runtime_toggle(self):
        if not gremlin.util.is_ui_thread():
            gremlin.util.InvokeUiMethod(self._start_runtime_toggle)
            return
        self._toggle_active = {page["id"]: read_toggle_active(page.get("canvas", {}).get("toggle_binding")) for page in self.scene.pages}
        self._runtime_binding_active = {}
        for page in self.scene.pages:
            bindings = normalize_runtime_bindings(page.get("canvas", {}).get("runtime_bindings"))
            for action, binding in bindings.items():
                key = f"{page['id']}:{action}"
                self._runtime_binding_active[key] = read_toggle_active(binding) if binding_is_configured(binding) else False
        self._runtime_nudge_ticks = {}
        if self._toggle_timer is None:
            app = QtCore.QCoreApplication.instance()
            timer = QtCore.QTimer(app)
            timer.setTimerType(QtCore.Qt.TimerType.CoarseTimer)
            timer.setInterval(33)
            timer.timeout.connect(self._poll_toggle)
            self._toggle_timer = timer
        if not self._toggle_timer.isActive():
            self._toggle_timer.start()

    def _stop_runtime_toggle(self):
        if not gremlin.util.is_ui_thread():
            gremlin.util.InvokeUiMethod(self._stop_runtime_toggle)
            return
        if self._toggle_timer is not None:
            self._toggle_timer.stop()
        self._toggle_active = {}
        self._runtime_binding_active = {}
        self._runtime_nudge_ticks = {}

    def _poll_toggle(self):
        for page in self.scene.pages:
            page_id = page["id"]
            binding = page.get("canvas", {}).get("toggle_binding")
            if binding_is_configured(binding):
                active = read_toggle_active(binding)
                previous = self._toggle_active.get(page_id, False)
                self._toggle_active[page_id] = active
                visible = self.page_is_visible(page_id)
                if toggle_follows_level(binding):
                    # GEX states are latched: show while pressed, hide while released.
                    if active and not visible:
                        self._auto_shown = True
                        self.show_overlay(auto=True, page_ids=[page_id])
                    elif not active and visible:
                        self._auto_shown = False
                        self.hide_overlay_page(page_id)
                else:
                    rising = active and not previous
                    if rising:
                        if visible:
                            self._auto_shown = False
                            self.hide_overlay_page(page_id)
                        else:
                            self._auto_shown = True
                            self.show_overlay(auto=True, page_ids=[page_id])
            self._poll_runtime_bindings(page)

    def _poll_runtime_bindings(self, page: dict):
        page_id = page["id"]
        # Prefer active page for open_control_panel / anchors so one profile does not
        # fire every page's hotkeys; still allow bindings defined on each page canvas.
        bindings = normalize_runtime_bindings(page.get("canvas", {}).get("runtime_bindings"))
        for action, binding in bindings.items():
            key = f"{page_id}:{action}"
            if not binding_is_configured(binding):
                self._runtime_binding_active[key] = False
                self._runtime_nudge_ticks.pop(key, None)
                continue
            # One-shots: ignore state/mode level-follow.
            if toggle_follows_level(binding) and action not in RUNTIME_HOLD_ACTIONS:
                self._runtime_binding_active[key] = read_toggle_active(binding)
                continue
            active = read_toggle_active(binding)
            previous = self._runtime_binding_active.get(key, False)
            self._runtime_binding_active[key] = active

            if action in RUNTIME_HOLD_ACTIONS:
                if not active:
                    self._runtime_nudge_ticks.pop(key, None)
                    continue
                if page_id != self.scene.active_page_id and not self.page_is_visible(page_id):
                    continue
                dx, dy = RUNTIME_NUDGE_DELTA.get(action, (0, 0))
                # Latched state/mode bindings must not continuous-scroll the layout
                # (looks like a widget "drifting" after Center / even with mouse off).
                if toggle_follows_level(binding):
                    if previous:
                        continue
                    self.scene.nudge_control_target(dx * 8, dy * 8)
                    try:
                        self.scene.set_control_highlight(True)
                    except Exception:
                        pass
                    continue
                ticks = self._runtime_nudge_ticks.get(key, 0) + 1
                self._runtime_nudge_ticks[key] = ticks
                if ticks == 1:
                    self.scene.nudge_control_target(dx * 8, dy * 8)
                    try:
                        self.scene.set_control_highlight(True)
                    except Exception:
                        pass
                elif ticks >= 8 and (ticks - 8) % 2 == 0:
                    step = min(48, 8 + ((ticks - 8) // 2) * 4)
                    self.scene.nudge_control_target(dx * step, dy * step)
                continue

            if not (active and not previous):
                continue
            # Only fire anchors for the page that owns the binding when it is active,
            # or always for open_control_panel from any configured page.
            if action == "open_control_panel":
                self.open_control_panel()
                continue
            if action == "toggle_mouse_reposition":
                # Rising-edge toggle; do not steal focus with a confirm dialog.
                try:
                    self.scene.set_mouse_reposition(not self.scene.mouse_reposition_enabled)
                except Exception:
                    syslog.exception("OBS OVERLAY: toggle mouse reposition binding failed")
                continue
            if page_id != self.scene.active_page_id and not self.page_is_visible(page_id):
                continue
            try:
                self.scene.set_control_highlight(True)
            except Exception:
                pass
            if action == "anchor_cycle":
                self.scene.cycle_anchor()
            elif action.startswith("anchor_"):
                anchor = action[len("anchor_") :]
                if anchor in ANCHOR_KEYS:
                    self.scene.anchor_target(anchor)
            elif action == "toggle_page_visible":
                self._runtime_toggle_page_visible(page_id)
            elif action == "toggle_target_visible":
                self._runtime_toggle_target_visible(page_id)
            elif action == "reset_layout":
                if page_id and page_id not in (self.scene._layout_baseline or {}):
                    self.scene.capture_layout_baseline(page_id)
                self.scene.restore_layout_baseline(page_id)
            elif action == "save":
                try:
                    ui = gremlin.shared_state.ui
                    if ui is not None and hasattr(ui, "save_profile"):
                        ui.save_profile()
                        self.scene.capture_layout_baseline()
                    else:
                        syslog.warning("OBS OVERLAY: save the GEX profile to keep overlay changes")
                except Exception:
                    syslog.exception("OBS OVERLAY: runtime save binding failed")
            elif action == "save_as":
                gremlin.util.InvokeUiMethod(self._runtime_save_as_ui, page_id)

    def _runtime_toggle_page_visible(self, page_id: str):
        visible = self.page_is_visible(page_id)
        self.scene.set_page_visible(not visible, page_id=page_id)
        if visible:
            self._auto_shown = False
            self.hide_overlay_page(page_id)
        else:
            self._auto_shown = True
            self.show_overlay(auto=True, page_ids=[page_id])

    def _runtime_toggle_target_visible(self, page_id: str):
        from .bindings import widget_is_live_visible

        target = self.scene.control_target or {}
        ids = self.scene.control_target_widget_ids(target, page_id=page_id)
        if not ids:
            return
        currently = all(
            widget_is_live_visible(self.scene.live_widget(self.scene.widget_by_id(wid, page_id), page_id))
            for wid in ids
        )
        self.scene.set_runtime_visibility(ids, not currently, page_id=page_id)

    def _runtime_save_as_ui(self, page_id: str | None):
        from .control_panel import open_overlay_control_panel

        panel = open_overlay_control_panel(self.scene)
        if page_id:
            # Align panel page selection, then reuse its save-as flow.
            try:
                idx = panel._page_box.findData(page_id)
                if idx >= 0:
                    panel._page_box.setCurrentIndex(idx)
            except Exception:
                pass
        panel._save_as()

    def open_control_panel(self, parent=None):
        gremlin.util.InvokeUiMethod(self._open_control_panel_ui, parent)

    def _open_control_panel_ui(self, parent=None):
        from .control_panel import open_overlay_control_panel

        open_overlay_control_panel(self.scene, parent=parent)

    def _on_mouse_reposition_banner(self, *_args):
        gremlin.util.InvokeUiMethod(self._sync_mouse_reposition_banner)

    def _sync_mouse_reposition_banner(self):
        from .control_panel import sync_mouse_reposition_banner

        sync_mouse_reposition_banner(bool(self.scene.mouse_reposition_enabled))

    def _on_page_window_move(self, page_id: str, x: int, y: int):
        gremlin.util.InvokeUiMethod(self._on_page_window_move_ui, page_id, x, y)

    def _on_page_window_move_ui(self, page_id: str, x: int, y: int):
        window = self._overlays.get(page_id)
        if window is None or not Shiboken.isValid(window):
            return
        try:
            window.move(int(x), int(y))
            window._record_window_position()
        except RuntimeError:
            return

    def _ensure_current_profile_scene(self):
        if self.scene.belongs_to_profile():
            return
        self._flush_dirty_scene()
        self._load_current_profile_scene()

    def _on_scene_changed(self):
        # scene.changed is psygnal and may fire off the UI thread after profile work.
        gremlin.util.InvokeUiMethod(self._on_scene_changed_ui)

    def _on_scene_changed_ui(self):
        self._sync_telemetry_settings()
        live_ids = {page["id"] for page in self.scene.pages}
        for page_id in list(self._overlays):
            if page_id not in live_ids:
                self._hide_page_ui(page_id)
        for page_id in list(self._ws_sessions):
            if page_id not in live_ids:
                self._stop_ws_session(page_id)
        recreate = []
        for page in self.scene.pages:
            page_id = page["id"]
            chrome = self._page_chrome_tuple(page_id)
            previous = self._page_chrome.get(page_id)
            self._page_chrome[page_id] = chrome
            if previous is not None and previous != chrome and self.page_is_visible(page_id):
                recreate.append(page_id)
            elif not is_websocket_mode(page["canvas"]):
                self._stop_ws_session(page_id)
            visible = bool(page.get("visible", True))
            was_visible = self._page_visible_flags.get(page_id)
            self._page_visible_flags[page_id] = visible
            if was_visible is True and not visible:
                self._hide_page_ui(page_id)
        for page_id in recreate:
            if page_id in self._recreate_pending:
                continue
            self._recreate_pending.add(page_id)
            QtCore.QTimer.singleShot(0, lambda pid=page_id: gremlin.util.InvokeUiMethod(self._recreate_page_ui, pid))
        self._sync_stream_to_active_page()
        self._sync_web_servers()

    @staticmethod
    def _read_web_options() -> tuple[bool, bool, bool, int]:
        config = gremlin.config.Configuration()
        return (
            config.startup_overlay_enabled,
            config.overlay_web_services_enabled,
            config.overlay_web_server_in_design_mode,
            config.overlay_web_port,
        )

    def _on_web_options_changed(self, *_args):
        gremlin.util.InvokeUiMethod(self._on_web_options_changed_ui)

    def _on_web_options_changed_ui(self):
        options = self._read_web_options()
        if options == self._web_options:
            return
        _, _, was_enabled_in_design, previous_port = self._web_options
        self._web_options = options
        _, _, enabled_in_design, port = options
        if port != previous_port:
            self._web_bind_retry.stop()
            self._web_bind_deadline = None
            self._web_bind_reported = False
        if not self.web_services_enabled:
            self._web_index_requested = False
            self._stop_all_ws_sessions()
        elif was_enabled_in_design and not enabled_in_design and not self._profile_active and not self._web_index_requested:
            self._stop_all_ws_sessions()
        elif port != previous_port or (not enabled_in_design and not self._web_index_requested):
            self._stop_web_directory_sessions()
        self._sync_web_servers()
        self._emit_ws_status()

    @property
    def web_services_enabled(self) -> bool:
        module_enabled, enabled, _, _ = self._web_options
        return module_enabled and enabled

    def _keeping_web_servers(self) -> bool:
        _, _, enabled_in_design, _ = self._web_options
        return not self._suspend_web_sync and self.web_services_enabled and (
            self._profile_active or enabled_in_design or self._web_index_requested
        )

    @property
    def web_index_requested(self) -> bool:
        return self._web_index_requested

    def _sync_web_servers(self, *, plugin_request=False):
        if self._suspend_web_sync or not self.web_services_enabled or self._web_bind_retry.isActive():
            return
        _, _, enabled_in_design, port = self._web_options
        pages = [page for page in self.scene.pages if is_websocket_mode(page["canvas"])]
        page_ids = {page["id"] for page in pages}
        for page_id in self._web_pending_starts.keys() - page_ids:
            self._web_pending_starts.pop(page_id)
        for page in pages:
            page_id = page["id"]
            session = self._ws_sessions.get(page_id)
            if session is not None and session.running and session.http_port != port:
                self._web_pending_starts[page_id] = session.visible
                self._stop_ws_session(page_id)

        keep = self._keeping_web_servers()
        report_error = (
            not self._web_bind_reported and self._web_bind_deadline is not None
            and time.monotonic() >= self._web_bind_deadline
        )
        for page in pages:
            page_id = page["id"]
            session = self._ws_sessions.get(page_id)
            visible = self._web_pending_starts.get(page_id, False)
            if session is not None and session.running:
                if visible:
                    session.set_visible(True)
                session.set_design_mode(not self._profile_active)
            elif keep or page_id in self._web_pending_starts:
                if not self._start_ws_session(page_id, visible=visible, report_error=report_error):
                    self._retry_web_bind(report_error)
                    return
            self._web_pending_starts.pop(page_id, None)
        if (enabled_in_design or self._web_index_requested or plugin_request) and not pages and not self._ws_directory_sessions:
            session = self._new_ws_session("")
            if session.start(port, visible=False, report_error=report_error):
                self._ws_directory_sessions.append(session)
            else:
                session.deleteLater()
                self._retry_web_bind(report_error)
                return
        self._web_bind_deadline = None
        self._web_bind_reported = False
        for session in self._ws_directory_sessions:
            session.set_design_mode(not self._profile_active)
        # The index may start after plugins were added to a stopped profile.
        # Register their routes without requesting another server sync.
        if keep:
            for plugin in getattr(gremlin.shared_state.current_profile, "plugins", ()):
                for instance in plugin.instances:
                    module = getattr(instance, "plugin_module", None)
                    if getattr(module, "web_panels", None):
                        module._register_web_panels()
        self._refresh_websocket_directory()

    def _retry_web_bind(self, reported_error: bool):
        self._web_bind_reported |= reported_error
        if self._web_bind_deadline is None:
            self._web_bind_deadline = time.monotonic() + self._WEB_BIND_GRACE_SECONDS
        interval = self._WEB_BIND_BUSY_RETRY_MS if self._web_bind_reported else self._WEB_BIND_RETRY_MS
        self._web_bind_retry.start(interval)

    def _sync_telemetry_settings(self):
        profile = gremlin.shared_state.current_profile
        if profile is not None and profile.settings.disabled_telemetry and self.scene.belongs_to_profile(profile):
            addresses = self.scene.mapped_telemetry_addresses()
            if not profile.settings.disabled_telemetry.isdisjoint(addresses):
                TelemetryHub.apply_profile(profile, overlay_addresses=addresses)

    def _recreate_page_ui(self, page_id: str):
        self._recreate_pending.discard(page_id)
        was_visible = self.page_is_visible(page_id)
        self._hide_page_ui(page_id)
        if was_visible:
            self._show_page_ui(page_id)

    def launch_designer(self, parent=None):
        gremlin.util.InvokeUiMethod(self._launch_designer_ui, parent)

    def _launch_designer_ui(self, parent=None):
        self._ensure_current_profile_scene()
        ui = gremlin.shared_state.ui
        guid = gremlin.shared_state.overlay_tab_guid
        if ui is not None:
            ui.selectTabWidget(guid)
            return
        syslog.warning("OBS OVERLAY: main window is not ready; Overlay tab cannot be selected")

    def overlay_is_visible(self) -> bool:
        return any(self.page_is_visible(page_id) for page_id in set(self._overlays) | set(self._ws_sessions))

    def page_is_visible(self, page_id: str) -> bool:
        session = self._ws_sessions.get(page_id)
        if session is not None and session.running and session.visible:
            return True
        window = self._overlays.get(page_id)
        if window is None or not Shiboken.isValid(window):
            return False
        # After app-share SetParent, Qt can report isVisible()==False even though
        # the child HWND is live — that made the 16ms toggle poll reopen forever.
        if window.isVisible():
            return True
        return bool(getattr(window, "_host_attached", False))

    def websocket_client_count(self, page_id: str | None = None) -> int:
        if page_id:
            session = self._ws_sessions.get(page_id)
            return int(session.client_count) if session is not None else 0
        return sum(s.client_count for s in self._ws_sessions.values())

    def websocket_status_text(self, page_id: str | None = None) -> str:
        if not self.web_services_enabled:
            return "Web: disabled in Options"
        if page_id:
            session = self._ws_sessions.get(page_id)
            if session is None:
                return "Web: stopped"
            return session.status_text()
        total = self.websocket_client_count()
        n_pages = sum(session.running for session in self._ws_sessions.values())
        if not n_pages:
            return "Web: stopped"
        label = "client" if total == 1 else "clients"
        return f"Web: {total} {label} ({n_pages} page{'s' if n_pages != 1 else ''})"

    def any_websocket_clients(self) -> bool:
        return self.websocket_client_count() > 0

    def show_overlay(self, auto: bool = False, page_ids: list[str] | None = None):
        gremlin.util.InvokeUiMethod(self._show_overlay_ui, auto, page_ids)

    def hide_overlay_page(self, page_id: str):
        gremlin.util.InvokeUiMethod(self._hide_overlay_page_ui, page_id)

    def switch_output_page(self, page_id: str, browser_navigation=None, *, preview_widget_id=None):
        page = self.scene.page_by_id(page_id)
        if page is None:
            return
        if browser_navigation is not None and is_websocket_mode(page["canvas"]):
            if preview_widget_id is not None:
                if not self._start_ws_session(page_id, visible=False):
                    return
                self._refresh_websocket_directory()
            browser_navigation(page_id)
            return
        previous = self._stream_page_id
        if preview_widget_id is None:
            self.scene.set_page_visible(True, page_id=page_id)
        else:
            # The clicked page can differ from the current designer tab or stream.
            previous = next((source["id"] for source in self.scene.pages
                             if self.scene.widget_by_id(preview_widget_id, source["id"]) is not None), previous)
        self._show_overlay_ui(auto=preview_widget_id is None, page_ids=[page_id])
        if previous and previous != page_id and self.page_is_visible(page_id):
            self._hide_overlay_page_ui(previous)

    def _hide_overlay_page_ui(self, page_id: str):
        self._hide_page_ui(page_id)
        if not self.overlay_is_visible():
            self.scene.set_preview_show_all(False)

    def _show_overlay_ui(self, auto: bool = False, page_ids: list[str] | None = None):
        gremlin.diagnostics.breadcrumb("overlay show" if not auto else "overlay show auto")
        try:
            self._ensure_current_profile_scene()
            # Manual Show (designer / control panel) paints every designer-visible
            # widget so condition-gated HUDs are not an invisible layered window.
            # Profile-start auto-show keeps conditions for real runtime.
            self.scene.set_preview_show_all(not bool(auto))
            self._apply_all_onscreen()
            if page_ids is None:
                active = self.scene.active_page_id
                targets = [active] if active and self.scene.page_by_id(active) else []
            else:
                targets = [page_id for page_id in page_ids if self.scene.page_by_id(page_id)]
            opened = False
            for page_id in targets:
                already = self.page_is_visible(page_id)
                self._show_page_ui(page_id, auto=auto)
                self._stream_page_id = page_id
                if not already:
                    opened = True
            if auto and opened:
                syslog.info("OBS OVERLAY: window opened for profile start")
            self._emit_visibility()
            self._invalidate_remote_window_cache()
        except Exception as err:
            syslog.error(f"OBS OVERLAY: failed to open overlay window: {err}")

    def _new_ws_session(self, page_id: str) -> OverlayWebsocketSession:
        session = OverlayWebsocketSession(self.scene, page_id)
        session.set_design_mode(not self._profile_active)
        session.clients_changed.connect(lambda _n: self._on_ws_clients_changed())
        session.status_changed.connect(self._on_ws_clients_changed)
        session.page_requested.connect(self._show_websocket_requested)
        return session

    def _start_ws_session(self, page_id: str, *, visible: bool = True, report_error: bool = True) -> bool:
        if self._suspend_web_sync or not self.web_services_enabled:
            return False
        # Keep page Visible so the scene change handler does not immediately tear down.
        page = self.scene.page_by_id(page_id)
        if visible and page is not None and not page.get("visible", True):
            page["visible"] = True
            self._page_visible_flags[page_id] = True
            self.scene._dirty = True
        existing = self._ws_sessions.get(page_id)
        if existing is not None and existing.running:
            if visible:
                existing.set_visible(True)
            return True
        port = self._web_options[3]
        session = next((idle for idle in self._ws_directory_sessions if idle.http_port == port), None)
        if session is not None:
            if existing is not None:
                self._stop_ws_session(page_id)
            self._ws_directory_sessions.remove(session)
            session.set_page(page_id)
            session.set_design_mode(not self._profile_active)
            session.set_visible(visible)
        else:
            listener = next(
                (other.listener for other in self._ws_sessions.values()
                 if other.running and other.http_port == port),
                None,
            )
            session = existing if existing is not None else self._new_ws_session(page_id)
            if not session.start(port, visible=visible, listener=listener, report_error=report_error):
                if report_error:
                    self._ws_sessions[page_id] = session
                    self._emit_ws_status()
                elif existing is None:
                    session.deleteLater()
                return False
        self._ws_sessions[page_id] = session
        self._page_chrome[page_id] = self._page_chrome_tuple(page_id)
        self._emit_visibility()
        self._emit_ws_status()
        return True

    def _show_websocket_requested(self, page_id: str):
        session = self._ws_sessions.get(page_id)
        if session is not None and session.running and is_websocket_mode(self.scene.canvas_for(page_id)):
            self._show_overlay_ui(auto=self._profile_active, page_ids=[page_id])

    def _refresh_websocket_directory(self):
        pages = []
        for page in self.scene.pages:
            session = self._ws_sessions.get(page["id"])
            if session is not None and session.running and is_websocket_mode(page["canvas"]):
                pages.append(
                    {
                        "id": page["id"],
                        "name": page["name"],
                        "http_port": session.http_port,
                        "visible": session.visible,
                    }
                )
        for session in (*self._ws_sessions.values(), *self._ws_directory_sessions):
            session.set_available_pages(pages)

    def websocket_last_error(self, page_id: str | None = None) -> str:
        session = self._ws_sessions.get(page_id) if page_id else None
        if session is None and page_id is None:
            for s in self._ws_sessions.values():
                err = (s.metrics_snapshot().get("last_error") or "").strip()
                if err:
                    return err
            return ""
        if session is None:
            return ""
        return str(session.metrics_snapshot().get("last_error") or "")

    def websocket_live_urls(self, page_id: str | None = None) -> list[str]:
        session = self._ws_sessions.get(page_id) if page_id else None
        if session is None or not session.running:
            return []
        return list(session.urls)

    def websocket_http_port(self, page_id: str) -> int:
        session = self._ws_sessions.get(page_id)
        return session.http_port if session is not None and session.running else 0

    def web_link_target(self) -> tuple[str | None, int]:
        """Return the selected Web page and the shared HTTP port."""
        page = self.scene.page_by_id(self.scene.active_page_id)
        if page is None or not is_websocket_mode(page["canvas"]):
            page = next((page for page in self.scene.pages if is_websocket_mode(page["canvas"])), None)
        return page["id"] if page is not None else None, self._web_options[3]

    @property
    def running_web_port(self) -> int:
        """Return the active shared HTTP port without starting a preview."""
        port = self._web_options[3]
        sessions = (*self._ws_sessions.values(), *self._ws_directory_sessions)
        return port if any(session.running and session.http_port == port for session in sessions) else 0

    def web_index_url(self, *, on_demand=True) -> str | None:
        """Start the requested page index on the shared listener, if available."""
        if self._suspend_web_sync or not self.web_services_enabled:
            return None
        if on_demand:
            self._web_index_requested = True
        self._ensure_current_profile_scene()
        self._sync_web_servers(plugin_request=not on_demand)
        port = self.running_web_port
        if port:
            host = websocket_server.lan_ipv4_addresses()[0]
            return f"http://{host}:{port}/?index=1"
        return None

    def _stop_ws_session(self, page_id: str):
        session = self._ws_sessions.pop(page_id, None)
        if session is None:
            return
        try:
            session.stop()
            session.deleteLater()
        except Exception as err:
            syslog.warning(f"WEB: stop failed: {err}")
        self._emit_ws_status()

    def _stop_all_ws_sessions(self):
        self._web_bind_retry.stop()
        self._web_bind_deadline = None
        self._web_bind_reported = False
        self._web_pending_starts.clear()
        for page_id in list(self._ws_sessions):
            self._stop_ws_session(page_id)
        self._stop_web_directory_sessions()

    def _keep_design_web_listeners(self):
        """Keep open browser URLs reachable while their profile's pages are replaced."""
        _, _, enabled_in_design, _ = self._web_options
        if self._suspend_web_sync or self._profile_active or not self.web_services_enabled:
            return
        if not (enabled_in_design or self._web_index_requested):
            return
        sessions = list(self._ws_sessions.values())
        self._ws_sessions.clear()
        for session in sessions:
            if session.running:
                self._ws_directory_sessions.append(session)
                session.set_page("")
                session.set_design_mode(True)
            else:
                session.stop()
                session.deleteLater()
        if sessions:
            self._emit_ws_status()

    def _stop_web_directory_sessions(self):
        sessions = self._ws_directory_sessions
        self._ws_directory_sessions = []
        for session in sessions:
            session.stop()
            session.deleteLater()

    def _on_ws_clients_changed(self, *_args):
        self._emit_visibility()
        self._emit_ws_status()

    def _emit_ws_status(self):
        self._refresh_websocket_directory()
        try:
            self.websocket_status_changed.emit()
        except Exception:
            pass

    def _show_page_ui(self, page_id: str, auto: bool = False):
        apply_onscreen_geometry(self.scene, emit=False, page_id=page_id)
        canvas = self.scene.canvas_for(page_id)
        if is_websocket_mode(canvas):
            # Websocket pages never own a local HWND.
            window = self._overlays.pop(page_id, None)
            if window is not None and Shiboken.isValid(window):
                try:
                    window.detach_from_scene()
                    window.hide()
                    window.close()
                    gremlin.util.delete_widget(window)
                except Exception:
                    pass
            if self.web_services_enabled:
                if auto:
                    self._web_pending_starts[page_id] = True
                    self._sync_web_servers()
                elif not self._start_ws_session(page_id):
                    syslog.error("WEB: Show overlay could not start the LAN server")
            return

        # Windowed / on-screen: tear down any websocket session for this page.
        self._stop_ws_session(page_id)

        window = self._overlays.get(page_id)
        if window is not None and Shiboken.isValid(window):
            # Already live (including app-share child): avoid flag rebuild / re-show storms.
            if window.isVisible() or getattr(window, "_host_attached", False):
                if self.scene.canvas_for(page_id).get("attach_to_window"):
                    window._sync_host_attach()
                return
            window._apply_window_flags()
            window.show_without_activating()
            return
        window = OverlayWindow(self.scene, page_id=page_id)
        window.destroyed.connect(lambda *_args, pid=page_id: self._overlay_destroyed(pid))
        self._overlays[page_id] = window
        self._page_chrome[page_id] = self._page_chrome_tuple(page_id)
        window.show_without_activating()

    def _sync_stream_to_active_page(self):
        """Track designer selection only — do not auto show/hide live windows.

        Forcing show on tab change fought toggle + app-share and stole focus
        (game cursor appearing over GEX).
        """
        active = self.scene.active_page_id
        if active and self.page_is_visible(active):
            self._stream_page_id = active

    def _invalidate_remote_window_cache(self):
        try:
            import gremlin.remote_video as remote_video

            cache = getattr(remote_video, "_hwnd_cache", None)
            if isinstance(cache, dict):
                cache["checked_at"] = 0.0
                cache["hwnd"] = 0
        except Exception:
            pass

    def _overlay_destroyed(self, page_id: str):
        current = self._overlays.get(page_id)
        if current is None or not Shiboken.isValid(current):
            self._overlays.pop(page_id, None)
            self._emit_visibility()

    def hide_overlay(self):
        gremlin.util.InvokeUiMethod(self._hide_overlay_ui)

    def _hide_overlay_ui(self):
        from .ocr_track import OcrOverlayTracker

        OcrOverlayTracker().stop_runtime()
        gremlin.diagnostics.breadcrumb("overlay hide")
        for page_id in list(self._overlays):
            self._hide_page_ui(page_id)
        for page_id in list(self._ws_sessions):
            self._hide_page_ui(page_id)
        self.scene.set_preview_show_all(False)
        self._emit_visibility()

    def _hide_page_ui(self, page_id: str):
        self._web_pending_starts.pop(page_id, None)
        if self._keeping_web_servers() and is_websocket_mode(self.scene.canvas_for(page_id)):
            session = self._ws_sessions.get(page_id)
            if session is not None:
                session.set_visible(False)
        else:
            self._stop_ws_session(page_id)
        window = self._overlays.pop(page_id, None)
        if window is None:
            self._emit_visibility()
            return
        try:
            if Shiboken.isValid(window):
                # Tear down app-share parenting before hide/close so the host
                # cannot stay raised over GEX after profile deactivation.
                try:
                    window._stop_host_follow()
                    window._detach_host(activate_host=False, hide_window=True)
                except Exception:
                    pass
                window.detach_from_scene()
                window.hide()
                window.close()
                gremlin.util.delete_widget(window)
        except Exception as err:
            syslog.warning(f"OBS OVERLAY: failed to close overlay window: {err}")
        self._emit_visibility()

    def _release_overlay_touch(self):
        for window in list(self._overlays.values()):
            if window is None or not Shiboken.isValid(window):
                continue
            view = getattr(window, "view", None)
            if view is not None and Shiboken.isValid(view):
                view.release_touch()
        for session in list(self._ws_sessions.values()):
            view = getattr(session, "_view", None)
            if view is not None and Shiboken.isValid(view):
                try:
                    view.release_touch()
                except Exception:
                    pass

    def _emit_visibility(self):
        try:
            self.visibility_changed.emit()
        except Exception:
            pass


def launch_designer(parent=None):
    OverlayManager().launch_designer(parent)


def show_overlay(auto: bool = False):
    OverlayManager().show_overlay(auto=auto)


def hide_overlay():
    OverlayManager().hide_overlay()


def persist_for_profile(profile, dest_xml: str | None = None) -> bool:
    """Write the in-memory overlay next to the profile XML that was just saved."""
    try:
        if OverlayManager.instance is None:
            return False
        scene = OverlayManager.instance.scene
        try:
            from .sys_stats import ManualCounterTracker

            ManualCounterTracker().sync_into_scene(scene)
        except Exception:
            pass
        ok = scene.save_to_profile(profile, dest_xml=dest_xml)
        if not ok:
            syslog.warning("OBS OVERLAY: profile save did not write the overlay layout")
        return ok
    except Exception as err:
        syslog.warning(f"OBS OVERLAY: persist on profile save failed: {err}")
        return False


def current_scene() -> OverlayScene:
    return OverlayManager().scene


def mapped_telemetry_addresses(profile) -> set[str]:
    """Return telemetry dependencies from the current profile's live overlay."""
    manager = OverlayManager()
    if profile is gremlin.shared_state.current_profile:
        manager._ensure_current_profile_scene()
    if manager.scene.belongs_to_profile(profile):
        return manager.scene.mapped_telemetry_addresses()
    return set()
