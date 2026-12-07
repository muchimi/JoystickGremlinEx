# Copyright (C) 2026 EMCS (Gremlin Ex (GEX) contributions)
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

"""Add this file as a GEX profile plugin to capture a displayed hauling offer."""

import json
import logging
import re
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path

import psutil
import win32gui
import win32process
from PySide6 import QtCore, QtGui

from gremlin import shared_state
from gremlin.config import Configuration
from gremlin.event_handler import EventListener
from gremlin.input_devices import gremlin_start, gremlin_stop
from gremlin.input_types import InputType
from gremlin.remote_video import grab_screen_rect
from gremlin.ui.obs_overlay import OverlayManager
from gremlin.ui.obs_overlay.model import is_websocket_mode
from gremlin.ui.obs_overlay.websocket_server import register_http_get_mount, unregister_http_get_mount
from gremlin.ui.ui_common import MessageBoxWarning
from gremlin.user_plugin import (
    ButtonVariable, FloatVariable, IntegerVariable, ModeVariable, PhysicalInputVariable, SelectionVariable,
)
from gremlin.util import InvokeUiMethod, userprofile_path


# GEX loads profile plugins by filename, so resolve companions beside the plugin.
_PLUGIN_DIR = Path(__file__).resolve().parent


def _load_companion(name):
    spec = spec_from_file_location(f"gex_hauling_{name}", _PLUGIN_DIR / f"{name}.py")
    module = module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


_catalog_module = _load_companion("catalog")
_routing = _load_companion("routing")
_MOUNT = "/sc-hauling/"
_chart_data = (_PLUGIN_DIR / "chart.json").read_bytes()
_chart = _routing.Chart(json.loads(_chart_data))
_BROWSER_LOCATION = "(Use browser's last location)"


class HomeBaseVariable(SelectionVariable):
    def _process_registry_value(self, value):
        # SelectionVariable does not implement registry conversion in GEX.
        return value if value in self.options else _BROWSER_LOCATION


home_base = HomeBaseVariable(
    "Home base", "Default starting location for hauling routes.",
    [_BROWSER_LOCATION, *(_chart.label(point) for point in _chart.points)], is_optional=True,
)


def _configured_home_base():
    if _runtime_profile is not None:
        return home_base.value if home_base.value != _BROWSER_LOCATION else ""
    # The design-time instance stores values on the profile, outside the runtime registry.
    profile = shared_state.current_profile
    for plugin in getattr(profile, "plugins", ()):
        if not plugin.file_name or Path(plugin.file_name).resolve() != Path(__file__).resolve():
            continue
        for instance in plugin.instances:
            variable = instance.variables.get(home_base.label)
            if variable and variable.value in home_base.options and variable.value != _BROWSER_LOCATION:
                return variable.value
    return ""


def _open_catalog():
    config = Configuration()
    if not (config.startup_overlay_enabled and config.overlay_web_services_enabled):
        MessageBoxWarning("Hauling Catalog", "Enable the Overlay module and Web Services to open the catalog.")
        return
    if not shared_state.is_running:
        if not config.overlay_web_server_in_design_mode:
            MessageBoxWarning("Hauling Catalog", "Enable design-time Web Services or activate the profile to open the catalog.")
            return
        _mount_design_catalog()
        if not OverlayManager().web_index_url():
            _unmount_design_catalog()
            MessageBoxWarning("Hauling Catalog", "Could not start the Web server.")
            return
    url = QtCore.QUrl(f"http://127.0.0.1:{config.overlay_web_port}{_MOUNT}")
    if not QtGui.QDesktopServices.openUrl(url):
        MessageBoxWarning("Hauling Catalog", "Could not open the default browser.")


open_catalog = ButtonVariable(
    "Open Hauling Catalog", "Open the hauling catalog in your default browser.",
    callback=_open_catalog,
)
capture_button = PhysicalInputVariable(
    "Capture hauling contract", "Press this joystick button with a contract open in Star Citizen.",
    valid_types=[InputType.JoystickButton],
)
capture_mode = ModeVariable("Capture mode", "GEX mode in which the capture button is active.")
capture_scale = FloatVariable(
    "Contract UI scale", "Adjust all screenshot regions around the center of the game client.",
    initial_value=1.0, min_value=0.5, max_value=1.5, is_optional=True,
)
offset_x = IntegerVariable(
    "Horizontal crop offset", "Pixels to move the crop right (negative moves left).",
    initial_value=0, min_value=-2000, max_value=2000, is_optional=True,
)
offset_y = IntegerVariable(
    "Vertical crop offset", "Pixels to move the crop down (negative moves up).",
    initial_value=0, min_value=-1000, max_value=1000, is_optional=True,
)

_LOG = logging.getLogger("system")
_JSON = "application/json; charset=utf-8"
_catalog = None
_worker = None
_runtime_profile = None
_design_events = None
_capture_hint = "Open a hauling offer in Star Citizen and press the configured capture button."
_status = _capture_hint
_capture_slot = threading.Lock()


def _json(body, code=200):
    return code, json.dumps(body).encode("utf-8"), _JSON


def _serve(path):
    catalog = _catalog
    if path in ("", "index.html"):
        return 200, (_PLUGIN_DIR / "index.html").read_bytes(), "text/html; charset=utf-8"
    if path in ("app.js", "share-images.js"):
        return 200, (_PLUGIN_DIR / path).read_bytes(), "text/javascript; charset=utf-8"
    if path == "chart.json":
        return 200, _chart_data, _JSON
    if path == "catalog.json":
        return _json({
            "version": 2, "box_sizes_scu": _catalog_module.BOX_SIZES, "status": _status,
            "home_base": _configured_home_base(),
            "contracts": catalog.entries(),
        })
    match = re.fullmatch(r"contract/([1-9][0-9]{0,17})\.json", path)
    if match:
        contract = catalog.contract(int(match[1]))
        if contract:
            return _json(contract)
    match = re.fullmatch(r"capture/([1-9][0-9]{0,17})\.png", path)
    if match:
        screenshot = catalog.screenshot(int(match[1]))
        if screenshot:
            return 200, screenshot, "image/png"
    return 404, b"Not found", "text/plain; charset=utf-8"


def _post(path, payload):
    if path == "manage/clear":
        return _json({"count": _catalog.clear()})
    if path not in ("manage/screenshots", "manage/contracts", "route"):
        return _json({"error": "Unknown catalog operation."}, 404)
    ids = payload.get("ids")
    if (not isinstance(ids, list) or not ids
            or any(type(ident) is not int or not 0 < ident <= 2**53 - 1 for ident in ids)):
        return _json({"error": "Select one or more contracts."}, 400)
    ids = list(dict.fromkeys(ids))
    if path == "manage/screenshots":
        return _json({"count": _catalog.delete_screenshots(ids)})
    if path == "manage/contracts":
        return _json({"count": _catalog.delete_contracts(ids)})

    start = payload.get("start")
    anchors = payload.get("anchors", {})
    if not isinstance(start, str) or not isinstance(anchors, dict) or any(
        not isinstance(anchor, str) for anchor in anchors.values()
    ):
        return _json({"error": "Enter a starting location and use chart locations for any proxies."}, 400)
    contracts = _catalog.contracts(ids)
    if len(contracts) != len(ids):
        return _json({"error": "A selected contract was removed. Refresh the selection."}, 409)
    try:
        return _json(_routing.plan_route(_chart, start, contracts, anchors))
    except ValueError as error:
        return _json({"error": str(error)}, 400)


def _ensure_web_page(profile):
    if _worker is None or profile is None or profile is not shared_state.current_profile:
        return
    manager = OverlayManager()
    if not manager.web_services_enabled:
        return
    manager._ensure_current_profile_scene()
    scene = manager.scene
    if not any(is_websocket_mode(page["canvas"]) for page in scene.pages):
        scene.add_page("Hauling Web Host", activate=False, output_mode="web")


def _mount_catalog():
    global _catalog
    if _catalog is None:
        _catalog = _catalog_module.Catalog(Path(userprofile_path()) / "sc-hauling" / "catalog.sqlite3")
    register_http_get_mount(_MOUNT, _serve, page_name="Star Citizen Hauling Catalog", post_handler=_post)


def _unmount_design_catalog():
    global _design_events
    events, _design_events = _design_events, None
    if events is None:
        return
    unregister_http_get_mount(_MOUNT, _serve)
    events.profile_started.disconnect(_unmount_design_catalog)
    events.profile_unloaded.disconnect(_unmount_design_catalog)
    events.shutdown.disconnect(_unmount_design_catalog)
    events.config_option_changed.disconnect(_check_design_catalog)


def _design_web_enabled():
    config = Configuration()
    return config.startup_overlay_enabled and config.overlay_web_services_enabled and config.overlay_web_server_in_design_mode


def _check_design_catalog():
    if not _design_web_enabled():
        _unmount_design_catalog()


def _mount_design_catalog():
    global _design_events, _status
    _mount_catalog()
    _status = "Catalog available in design mode. Activate the profile to capture new contracts."
    if _design_events is None:
        _design_events = events = EventListener()
        events.profile_started.connect(_unmount_design_catalog)
        events.profile_unloaded.connect(_unmount_design_catalog)
        events.shutdown.connect(_unmount_design_catalog)
        events.config_option_changed.connect(_check_design_catalog)


@gremlin_start()
def _start():
    global _worker, _runtime_profile, _status
    _unmount_design_catalog()
    _mount_catalog()
    _status = _capture_hint
    _runtime_profile = shared_state.current_profile
    _worker = ThreadPoolExecutor(max_workers=1, thread_name_prefix="sc-hauling")
    InvokeUiMethod(_ensure_web_page, _runtime_profile)
    _LOG.info("Star Citizen hauling catalog available at %s on the GEX Overlay/Web server", _MOUNT)


@gremlin_stop()
def _stop():
    global _worker, _runtime_profile
    profile, _runtime_profile = _runtime_profile, None
    worker, _worker = _worker, None
    if worker is not None:
        worker.shutdown(wait=False, cancel_futures=True)
    if profile is not None and profile is shared_state.current_profile and _design_web_enabled():
        _mount_design_catalog()
    elif _design_events is None:
        unregister_http_get_mount(_MOUNT, _serve)


def _capture(hwnd, captured_at):
    global _status
    try:
        if not hwnd or win32gui.GetForegroundWindow() != hwnd:
            raise ValueError("Keep the Star Citizen window in the foreground when capturing.")
        _, pid = win32process.GetWindowThreadProcessId(hwnd)
        if psutil.Process(pid).name().casefold() != "starcitizen.exe":
            raise ValueError("Bring Star Citizen to the foreground and try again.")
        x, y = win32gui.ClientToScreen(hwnd, (0, 0))
        _, _, width, height = win32gui.GetClientRect(hwnd)
        image = grab_screen_rect(x, y, width, height, max_width=width)
        if image is None or image.isNull() or win32gui.GetForegroundWindow() != hwnd:
            raise ValueError("Game capture failed. Keep the offer visible in borderless mode and retry.")
        contract, screenshot = _catalog_module.recognize_contract(
            image, scale=capture_scale.value, x_offset=offset_x.value, y_offset=offset_y.value,
        )
        _catalog.add(contract, screenshot, captured_at)
        _status = f"Saved {contract['title']}."
    except ValueError as error:
        _status = str(error)
        _LOG.warning("Star Citizen hauling capture: %s", error)
    except Exception:
        _status = "Capture failed. Check the GEX log for details."
        _LOG.exception("Star Citizen hauling capture failed")


if capture_button.value is not None:
    @capture_button.create_decorator(capture_mode.value).button(capture_button.input_id)
    def _capture_pressed(event):
        global _status
        worker = _worker
        if not event.is_pressed or worker is None or not _capture_slot.acquire(blocking=False):
            return
        _status = "Reading the displayed contract…"
        try:
            job = worker.submit(_capture, win32gui.GetForegroundWindow(), datetime.now(timezone.utc).isoformat())
        except Exception:
            _capture_slot.release()
            _status = "Could not start capture. Check the GEX log for details."
            _LOG.exception("Star Citizen hauling capture could not start")
        else:
            job.add_done_callback(lambda _: _capture_slot.release())
