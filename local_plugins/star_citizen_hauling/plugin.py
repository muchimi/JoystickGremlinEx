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
import shutil
import subprocess
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from hashlib import sha256
from http.client import HTTPException
from importlib.util import module_from_spec, spec_from_file_location
from math import isfinite
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import NamedTuple

import psutil
import win32con
import win32gui
import win32process
from PySide6 import QtCore, QtWidgets

from gremlin import shared_state
from gremlin.config import Configuration
from gremlin.event_handler import Event
from gremlin.input_types import InputType
from gremlin.screenshot import grab_screen_rect
from gremlin.ui.ui_common import MessageBox, MessageBoxWarning, QDataLineEdit, QDataPushButton, QFloatSpinBox
from gremlin.ui.user_plugin_management import AbstractPluginModule, pluginPanelWidget
from gremlin.user_plugin import send_osc_trigger
from gremlin.util import InvokeUiMethod, parse_guid, userprofile_path

# GEX loads profile plugins by filename, so resolve companions beside the plugin.
_PLUGIN_DIR = Path(__file__).resolve().parent


def name() -> str:
    """Return the name of the plugin for display purposes"""
    return "Star Citizen Hauling"


def _load_companion(name):
    spec = spec_from_file_location(f"gex_hauling_{name}", _PLUGIN_DIR / f"{name}.py")
    module = module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


_catalog_module = _load_companion("catalog")
_routing = _load_companion("routing")
_chart_sources = _load_companion("chart_sources")
_MOUNT = "/sc-hauling/"
syslog = logging.getLogger("system")
_CHART_PATH = _PLUGIN_DIR / "chart.json"
_chart_lock = threading.Lock()
_chart_refresh_slot = threading.Lock()
_BROWSER_LOCATION = "(Use browser's last location)"
_MAX_CAPACITY_SCU = 2**31 - 1


class _ChartSnapshot(NamedTuple):
    data: bytes
    chart: _routing.Chart
    revision: str
    build: str


def _parse_chart(raw):
    data = json.loads(raw)
    chart = _routing.Chart(data)
    source = data["source"]
    if not chart.points or any(not isinstance(source[key], str) or not source[key].strip() for key in ("url", "build")):
        raise ValueError("The chart must contain locations and source information.")
    if len(chart.systems) != len(data["systems"]) or len(chart.points) != len(data["points"]):
        raise ValueError("The chart contains duplicate systems or locations.")
    for point in chart.points.values():
        if point["system"] not in chart.systems or any(
            type(point[key]) not in (int, float) or not isfinite(point[key]) for key in ("x", "y", "z")
        ):
            raise ValueError("The chart contains an invalid system or location coordinate.")
    if any(point not in chart.points for point in chart.gates):
        raise ValueError("A gateway link references a missing chart location.")
    return _ChartSnapshot(raw, chart, sha256(raw).hexdigest(), source["build"])


def _check_gateway_routes(chart):
    representatives = {}
    for point in chart.points.values():
        representatives.setdefault(point["system"], point["id"])
    for system in chart.systems:
        for target in chart.systems:
            if system != target:
                chart.segment(representatives[system], representatives[target])


def _chart_file_stamp():
    try:
        stat = _CHART_PATH.stat()
    except FileNotFoundError:
        return None
    return stat.st_mtime_ns, stat.st_size


_chart_stamp = _chart_file_stamp()
_chart_snapshot = _parse_chart(_CHART_PATH.read_bytes())
_chart_errors = (OSError, ValueError, KeyError, TypeError, AttributeError, OverflowError)


def _current_chart():
    global _chart_stamp, _chart_snapshot
    with _chart_lock:
        try:
            stamp = _chart_file_stamp()
            if stamp != _chart_stamp:
                _chart_stamp = stamp
                _chart_snapshot = _parse_chart(_CHART_PATH.read_bytes())
        except _chart_errors:
            syslog.warning("Could not reload the hauling star chart. The previous chart remains active.", exc_info=True)
        return _chart_snapshot


def _replace_chart(snapshot):
    global _chart_stamp, _chart_snapshot
    with _chart_lock:
        staged = None
        try:
            with NamedTemporaryFile(mode="wb", dir=_CHART_PATH.parent, prefix=".chart-", suffix=".tmp", delete=False) as temp:
                staged = Path(temp.name)
                temp.write(snapshot.data)
            staged.replace(_CHART_PATH)
        finally:
            if staged is not None:
                staged.unlink(missing_ok=True)
        _chart_stamp = _chart_file_stamp()
        _chart_snapshot = snapshot


def _home_base_options(chart):
    return [_BROWSER_LOCATION, *sorted({chart.label(point) for point in chart.points})]


_discord_bot_process = None


def _discord_id(value):
    return isinstance(value, str) and bool(re.fullmatch(r"[1-9][0-9]{0,19}", value.strip()))


def _discord_bot_running():
    if _discord_bot_process is not None and _discord_bot_process.poll() is None:
        return True
    # Profile activation reloads the plugin, so the process handle can be lost
    # while the bot console is still open or waiting for its token.
    bot_options = {"--guild-id", "--owner-id", "--origin"}
    for process in psutil.process_iter(("cmdline",)):
        args = process.info["cmdline"] or ()
        if bot_options.issubset(args) and any(Path(arg).name.casefold() == "discord_bot.py" for arg in args[1:]):
            return True
    return False


def _discord_start_warning(message, automatic):
    if automatic:
        syslog.warning("Hauling Discord Bot: %s", message)
    else:
        MessageBoxWarning("Hauling Discord Bot", message)


def _start_discord_bot(settings, *, automatic=False):
    global _discord_bot_process
    if _discord_bot_running():
        if not automatic:
            MessageBox("Hauling Discord Bot", "The bot is already running. Open the hauling catalog on this PC to connect.", is_warning=False)
        return
    server = settings["discord-server-id"].strip()
    user = settings["discord-user-id"].strip()
    if not _discord_id(server) or not _discord_id(user):
        _discord_start_warning("Set both Discord IDs in the hauling plugin settings first.", automatic)
        return
    python = settings["discord-python"].strip()
    if not python:
        python = sys.executable if Path(sys.executable).name.casefold() == "python.exe" else shutil.which("python.exe")
    if not python:
        _discord_start_warning("Install Python with discord.py and enter its executable path in the plugin settings.", automatic)
        return
    origin = f"http://127.0.0.1:{Configuration().overlay_web_port}"
    state_dir = Path(userprofile_path()) / "sc-hauling"
    startup = subprocess.STARTUPINFO(
        dwFlags=subprocess.STARTF_USESHOWWINDOW,
        wShowWindow=win32con.SW_SHOWMINNOACTIVE,
    )
    try:
        _discord_bot_process = subprocess.Popen(
            [python, str(_PLUGIN_DIR / "discord_bot.py"), "--guild-id", server, "--owner-id", user,
             "--origin", origin, "--state-dir", str(state_dir), "--minimized-console"],
            creationflags=subprocess.CREATE_NEW_CONSOLE,
            startupinfo=startup,
        )
    except OSError as error:
        _discord_start_warning(f"Could not start the bot.\n\n{error}", automatic)


def _download_star_chart(on_refresh):
    try:
        data = _chart_sources.download_chart()
        raw = (json.dumps(data, ensure_ascii=False, allow_nan=False, indent=2) + "\n").encode("utf-8")
        snapshot = _parse_chart(raw)
        _check_gateway_routes(snapshot.chart)
        _replace_chart(snapshot)
    except (*_chart_errors, HTTPException) as error:
        syslog.warning("Could not update the hauling star chart.", exc_info=True)
        InvokeUiMethod(
            MessageBoxWarning, "Star chart", f"Could not download the chart update. The previous chart is still active.\n\n{error}",
        )
    else:
        InvokeUiMethod(on_refresh, snapshot)
    finally:
        _chart_refresh_slot.release()


def _refresh_star_chart(on_refresh):
    if not _chart_refresh_slot.acquire(blocking=False):
        return
    try:
        threading.Thread(target=_download_star_chart, args=(on_refresh,), name="sc-hauling-chart", daemon=True).start()
    except RuntimeError as error:
        _chart_refresh_slot.release()
        MessageBoxWarning("Star chart", f"Could not start the chart update.\n\n{error}")


_SETTINGS = {
    "home-base": ("Home base", _BROWSER_LOCATION),
    "capacity": ("Default ship capacity (SCU)", 0),
    "route-osc": ("Route generated OSC address", ""),
    "discord-server-id": ("Discord server ID", ""),
    "discord-user-id": ("Discord user ID", ""),
    "discord-python": ("Discord bot Python executable", ""),
    "discord-auto": ("Auto-start Discord bot", False),
    "scale": ("Contract UI scale", 1.0),
    "offset-x": ("Horizontal crop offset", 0),
    "offset-y": ("Vertical crop offset", 0),
}


class HaulingPanel(pluginPanelWidget):
    def __init__(self):
        super().__init__("Hauling Settings")
        self.values = {key: default for key, (_, default) in _SETTINGS.items()}
        self.editors = {}
        form = QtWidgets.QFormLayout()
        self.main_layout.addLayout(form)
        for key, (label, default) in _SETTINGS.items():
            if key == "home-base":
                editor = QtWidgets.QComboBox()
                editor.addItems(_home_base_options(_current_chart().chart))
                editor.currentTextChanged.connect(lambda value, key=key: self._set(key, value))
            elif type(default) is bool:
                editor = QtWidgets.QCheckBox()
                editor.toggled.connect(lambda value, key=key: self._set(key, value))
            elif type(default) in (int, float):
                editor = QFloatSpinBox() if type(default) is float else QtWidgets.QSpinBox()
                ranges = {"capacity": (0, _MAX_CAPACITY_SCU), "scale": (0.5, 1.5),
                          "offset-x": (-2000, 2000), "offset-y": (-1000, 1000)}
                editor.setRange(*ranges[key])
                editor.valueChanged.connect(lambda value, key=key: self._set(key, value))
                if key == "scale":
                    editor.setSingleStep(0.05)
                elif key == "capacity":
                    editor.setSpecialValueText("Unlimited")
            else:
                editor = QDataLineEdit()
                editor.textChanged.connect(lambda value, key=key: self._set(key, value))
            self.editors[key] = editor
            form.addRow(label, editor)
            self.restore_value(key, default)
        buttons = QtWidgets.QHBoxLayout()
        self.main_layout.addLayout(buttons)
        buttons.addWidget(QDataPushButton("Refresh Star Chart", clicked=lambda: _refresh_star_chart(self._chart_refreshed)))
        buttons.addWidget(QDataPushButton("Start Discord Bot", clicked=lambda: _start_discord_bot(self.values)))
        buttons.addStretch()

    def _set(self, key, value):
        self.values[key] = value

    def restore_value(self, key, value):
        editor = self.editors[key]
        default = _SETTINGS[key][1]
        try:
            if key == "home-base":
                editor.setCurrentIndex(max(0, editor.findText(str(value))))
                value = editor.currentText()
            elif type(default) is bool:
                editor.setChecked(str(value).casefold() in ("1", "true", "yes"))
                value = editor.isChecked()
            elif type(default) in (int, float):
                editor.setValue(type(default)(value))
                value = editor.value()
            else:
                editor.setText(str(value or ""))
                value = editor.text()
        except (TypeError, ValueError, OverflowError):
            if value != default:
                self.restore_value(key, default)
            return
        self._set(key, value)

    def _chart_refreshed(self, snapshot):
        editor = self.editors["home-base"]
        current = self.values["home-base"]
        with QtCore.QSignalBlocker(editor):
            editor.clear()
            editor.addItems(_home_base_options(snapshot.chart))
        self.restore_value("home-base", current)
        MessageBox("Star chart", f"Updated chart.json for {snapshot.build}.", is_warning=False)

    def to_xml(self):
        node = super().to_xml()
        for key, value in self.values.items():
            node.set(key, str(value))
        return node

    def from_xml(self, node, data=None, extra_data=None):
        super().from_xml(node, data, extra_data)
        for key, (_, default) in _SETTINGS.items():
            self.restore_value(key, node.get(key, default))


def _valid_capacity(value):
    return type(value) is int and 0 < value <= _MAX_CAPACITY_SCU


_JSON = "application/json; charset=utf-8"
_CAPTURE_HINT = "Open a hauling offer in Star Citizen and press the configured capture button."


def _json(body, code=200):
    return code, json.dumps(body).encode("utf-8"), _JSON


class StarCitizenHauling(AbstractPluginModule):
    name = "Star Citizen Hauling"
    version = "2.0"
    CONTRACT_SAVED = "Contract saved"
    ROUTE_GENERATED = "Route generated"

    def __init__(self, profile=None, *, instance_id=None):
        super().__init__(profile, instance_id=instance_id)
        self._panel = self.registerPanelWidget("Hauling Settings", HaulingPanel())
        self.settings = self._panel.values
        self.capture_trigger = self.registerTrigger(
            "Capture hauling contract", "Press with a hauling offer open in Star Citizen.", callback=self._capture_pressed,
        )
        self.registerInputItem(self.CONTRACT_SAVED, description="Fires when OCR saves a contract.")
        self.registerInputItem(self.ROUTE_GENERATED, description="Fires when the catalog generates a route.")
        self.registerWebPanel("Star Citizen Hauling Catalog", prefix=_MOUNT, handler=self._serve, post_handler=self._post)
        self._catalog = None
        self._catalog_lock = threading.Lock()
        self._capture_slot = threading.Lock()
        self._worker = None
        self._status = "Catalog available in design mode. Activate the profile to capture contracts."

    def migrate_variables(self, variables):
        consumed = []
        for key, (label, _) in _SETTINGS.items():
            if label in variables:
                self._panel.restore_value(key, variables[label].value)
                consumed.append(label)
        if (binding := variables.get("Capture hauling contract")) is not None:
            value = binding.value
            if isinstance(value, dict) and value.get("device_id") and value.get("input_id"):
                self.capture_trigger.bind(Event(
                    event_type=InputType.JoystickButton, device_guid=parse_guid(value["device_id"]), identifier=value["input_id"],
                ))
            consumed.append("Capture hauling contract")
        if (mode := variables.get("Capture mode")) is not None:
            if mode.value not in (None, "", "none"):
                self.capture_trigger.mode = mode.value
            consumed.append("Capture mode")
        return consumed

    def catalog(self):
        with self._catalog_lock:
            if self._catalog is None:
                self._catalog = _catalog_module.Catalog(Path(userprofile_path()) / "sc-hauling" / "catalog.sqlite3")
            return self._catalog

    def start(self):
        self._status = _CAPTURE_HINT
        self._worker = ThreadPoolExecutor(max_workers=1, thread_name_prefix="sc-hauling")
        if self.settings["discord-auto"]:
            _start_discord_bot(self.settings, automatic=True)

    def stop(self):
        worker, self._worker = self._worker, None
        if worker is not None:
            worker.shutdown(wait=False, cancel_futures=True)
        self._status = "Catalog available in design mode. Activate the profile to capture contracts."

    def _configured_home_base(self, chart):
        value = self.settings["home-base"]
        return value if value != _BROWSER_LOCATION and chart.resolve(value) is not None else ""

    def _route_generated(self, worker):
        if worker is not self._worker or self.profile is not shared_state.current_profile:
            return
        address = self.settings["route-osc"]
        try:
            send_osc_trigger(address)
        except ValueError:
            syslog.warning("Invalid hauling route OSC address: %r", address)
        self.triggerInputItem(self.ROUTE_GENERATED)

    def _contract_saved(self, worker):
        if worker is self._worker:
            self.triggerInputItem(self.CONTRACT_SAVED)

    def _capture_pressed(self, name):
        worker = self._worker
        if worker is None or not self._capture_slot.acquire(blocking=False):
            return False
        self._status = "Reading the displayed contract…"
        try:
            job = worker.submit(self._capture, worker, win32gui.GetForegroundWindow(),
                                datetime.now(timezone.utc).isoformat(), self.settings.copy())
        except Exception:
            self._capture_slot.release()
            self._status = "Could not start capture. Check the GEX log for details."
            syslog.exception("Star Citizen hauling capture could not start")
            return False
        job.add_done_callback(lambda _: self._capture_slot.release())
        return True

    def _serve(self, path):
        if path in ("", "index.html"):
            return 200, (_PLUGIN_DIR / "index.html").read_bytes(), "text/html; charset=utf-8"
        if path in ("app.js", "share-images.js"):
            return 200, (_PLUGIN_DIR / path).read_bytes(), "text/javascript; charset=utf-8"
        if path == "chart.json":
            return 200, _current_chart().data, _JSON
        catalog = self.catalog()
        if path == "catalog.json":
            chart = _current_chart()
            return _json(
                {
                    "version": 2,
                    "box_sizes_scu": _catalog_module.BOX_SIZES,
                    "status": self._status,
                    "home_base": self._configured_home_base(chart.chart),
                    "chart_revision": chart.revision,
                    "ship_capacity_scu": self.settings['capacity'],
                    "contracts": catalog.entries(),
                }
            )
        match = re.fullmatch(r"contract/([1-9][0-9]{0,17})\.json", path)
        if match:
            contract = catalog.contract(int(match[1]))
            if contract:
                for delivery in contract.get("deliveries", ()):
                    for pickup, quantity in zip(delivery["pickups"], _routing.pickup_quantities(delivery)):
                        if pickup.get("scu") is None and quantity is not None:
                            pickup["estimated_scu"] = quantity
                return _json(contract)
        match = re.fullmatch(r"capture/([1-9][0-9]{0,17})\.png", path)
        if match:
            screenshot = catalog.screenshot(int(match[1]))
            if screenshot:
                return 200, screenshot, "image/png"
        return 404, b"Not found", "text/plain; charset=utf-8"


    def _post(self, path, payload):
        catalog = self.catalog()
        if path == "manage/clear":
            return _json({"count": catalog.clear()})
        if path not in ("manage/screenshots", "manage/contracts", "route"):
            return _json({"error": "Unknown catalog operation."}, 404)
        ids = payload.get("ids")
        if not isinstance(ids, list) or not ids or any(type(ident) is not int or not 0 < ident <= 2**53 - 1 for ident in ids):
            return _json({"error": "Select one or more contracts."}, 400)
        ids = list(dict.fromkeys(ids))
        if path == "manage/screenshots":
            return _json({"count": catalog.delete_screenshots(ids)})
        if path == "manage/contracts":
            return _json({"count": catalog.delete_contracts(ids)})

        start = payload.get("start")
        anchors = payload.get("anchors", {})
        if not isinstance(start, str) or not isinstance(anchors, dict) or any(not isinstance(anchor, str) for anchor in anchors.values()):
            return _json({"error": "Enter a starting location and use chart locations for any proxies."}, 400)
        capacity = payload["capacity_scu"] if "capacity_scu" in payload else self.settings['capacity'] or None
        if capacity is not None and not _valid_capacity(capacity):
            return _json({"error": "Enter a positive whole number for the ship capacity, or leave it blank."}, 400)
        box_limits = payload.get("box_limits", {})
        if not isinstance(box_limits, dict) or any(type(size) is not int or size not in _catalog_module.BOX_SIZES for size in box_limits.values()):
            return _json({"error": "Choose valid box sizes for the packing estimate."}, 400)
        contracts = catalog.contracts(ids)
        if len(contracts) != len(ids):
            return _json({"error": "A selected contract was removed. Refresh the selection."}, 409)
        worker = self._worker
        try:
            route = _routing.plan_route(
                _current_chart().chart, start, contracts, anchors, capacity=capacity,
                box_limits=box_limits, box_sizes=_catalog_module.BOX_SIZES,
            )
        except ValueError as error:
            return _json({"error": str(error)}, 400)
        if route.get("visits") and worker is not None:
            InvokeUiMethod(self._route_generated, worker)
        return _json(route)


    def _capture(self, worker, hwnd, captured_at, settings):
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
                image,
                scale=settings['scale'],
                x_offset=settings['offset-x'],
                y_offset=settings['offset-y'],
            )
            if worker is self._worker:
                self.catalog().add(contract, screenshot, captured_at)
                self._status = f"Saved {contract['title']}."
                InvokeUiMethod(self._contract_saved, worker)
        except ValueError as error:
            self._status = str(error)
            syslog.warning("Star Citizen hauling capture: %s", error)
        except Exception:
            self._status = "Capture failed. Check the GEX log for details."
            syslog.exception("Star Citizen hauling capture failed")



plugin_class = StarCitizenHauling
