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


"""Bitfocus Companion page design, publishing and live feedback.

Page numbers start at one. Rows and columns start at zero. All writes target
new pages or verified Companion pages. No direct database access.
"""

from __future__ import annotations

import base64
import copy
import gzip
import hashlib
import json
import logging
import math
import os
import re
import socket
import uuid
import winreg
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass, field, replace
from functools import lru_cache
from pathlib import Path
from time import monotonic
from urllib.error import HTTPError
from urllib.parse import quote, unquote
from urllib.request import Request, urlopen

import pywintypes
import win32cred
import winerror
from PySide6 import QtCore, QtGui, QtWebSockets, QtWidgets

from gremlin import bitfocus_module, bitfocus_package
from gremlin.bitfocus_widgets import KEY, SEGMENTS, default_gap, draw_instrument, draw_text, key_gap, key_pitch, save_key_gap

log = logging.getLogger("system")
LOCAL = "http://127.0.0.1:8010"
PANELS = {"Stream Deck XL": (4, 8), "Stream Deck": (3, 5), "Stream Deck Mini": (2, 3), "Stream Deck +": (3, 4), "Loupedeck Live": (4, 8)}
PNG = "data:image/png;base64,"
_AUTO_OSC = "/gex/bitfocus/key/"


_TOKEN_TARGET = "GremlinEx/Bitfocus/Companion/127.0.0.1:8010"


_MIN_MANAGER_VERSION = (5, 2)
_COMPANION_UNINSTALL = r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\d830cb70-be01-5eab-89b0-5a55692fa6d8"


def _companion_executables():
    """Find custom and standard Windows installations without starting Companion."""
    for hive in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
        for view in (winreg.KEY_WOW64_64KEY, winreg.KEY_WOW64_32KEY):
            try:
                with winreg.OpenKey(hive, _COMPANION_UNINSTALL, 0, winreg.KEY_READ | view) as key:  # @IgnoreException
                    # Companion's installer can leave InstallLocation empty.
                    for field in ("InstallLocation", "DisplayIcon"):
                        try:
                            value = winreg.QueryValueEx(key, field)[0]  # @IgnoreException
                        except OSError:
                            continue
                        if not isinstance(value, str) or not value.strip():
                            continue
                        if field == "DisplayIcon":
                            value = value.removesuffix(",0")
                        path = Path(os.path.expandvars(value.strip().strip('"')))
                        yield path / "Companion.exe" if field == "InstallLocation" else path
            except OSError:
                continue
    for variable in ("ProgramW6432", "ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA"):
        if root := os.environ.get(variable):
            folder = Path(root) / "Programs" if variable == "LOCALAPPDATA" else Path(root)
            yield folder / "Companion" / "Companion.exe"


def manager_available() -> bool:
    """Check the installed executable, independent of server and API availability."""
    from gremlin.util import get_dll_version

    for path in set(_companion_executables()):
        if path.name.casefold() == "companion.exe" and path.is_file():
            version = get_dll_version(str(path), as_string=False)
            if version and version[:2] >= _MIN_MANAGER_VERSION:
                return True
    return False


def saved_companion_token() -> str:
    """Read the local Companion credential for the current Windows user."""
    try:
        entry = win32cred.CredRead(_TOKEN_TARGET, win32cred.CRED_TYPE_GENERIC)  # @IgnoreException
        return entry["CredentialBlob"].decode("utf-16-le")
    except (pywintypes.error, OSError) as exc:
        if exc.winerror != winerror.ERROR_NOT_FOUND:
            log.warning("Cannot read Companion token from Windows Credential Manager (%s)", exc.winerror)
    except UnicodeDecodeError:
        log.warning("Invalid Companion credential in Windows Credential Manager")
    return ""


def save_companion_token(value: str) -> None:
    """Save a local API token, or delete its credential when given an empty value."""
    value = value.strip()
    if value and not all(33 <= ord(char) <= 126 for char in value):
        raise ValueError("The Companion token must contain printable ASCII without spaces.")
    try:
        if value:
            win32cred.CredWrite(
                {
                    "Type": win32cred.CRED_TYPE_GENERIC,
                    "TargetName": _TOKEN_TARGET,
                    "CredentialBlob": value,
                    "Persist": win32cred.CRED_PERSIST_LOCAL_MACHINE,
                },
                0,
            )
        else:
            win32cred.CredDelete(_TOKEN_TARGET, win32cred.CRED_TYPE_GENERIC)
    except (pywintypes.error, OSError) as exc:
        if value or exc.winerror != winerror.ERROR_NOT_FOUND:
            raise RuntimeError(f"Windows Credential Manager could not update the Companion token ({exc.winerror}).") from None


def _controls(data):
    for row in data["page"]["controls"].values():
        yield from row.values()


def _read_v18(data: dict) -> dict:
    """Adapt a 5.2 page to the existing profile model without losing gesture settings."""
    data["instances"] = data["connections"]["items"]
    data["connectionCollections"] = data["connections"].get("collections", [])
    data["imageLibraryCollections"] = data.get("imageLibrary", {}).get("collections", [])
    data["imageLibrary"] = data.get("imageLibrary", {}).get("items", [])
    for control in _controls(data):
        for step in control.get("steps", {}).values():
            sets = step["action_sets"]
            step["_companion_events"] = {key: {k: v for k, v in event.items() if k != "actions"} for key, event in sets.items()}
            step["action_sets"] = {key: event["actions"] for key, event in sets.items()}
    return data


def _write_v18(data: dict) -> dict:
    """Convert a profile draft, including pre-5.2 controls, to a native 5.2 page."""
    result = copy.deepcopy(data)
    result["version"] = 18
    result["connections"] = {"items": result.pop("instances"), "collections": result.pop("connectionCollections", [])}
    for connection in result["connections"]["items"].values():
        connection.pop("config", None)
        connection.pop("secrets", None)
        connection.update(exported="reference", moduleVersionId=None, sortOrder=0, lastUpgradeIndex=0, updatePolicy="stable", isFirstInit=False)
    result["imageLibrary"] = {"items": result.get("imageLibrary", []), "collections": result.pop("imageLibraryCollections", [])}
    for control in _controls(result):
        for item in control["style"]["layers"]:
            if item["type"] != "canvas":
                item.setdefault("pinnedProperties", [])
        for step in control["steps"].values():
            previous = step.pop("_companion_events", {})
            held = step["options"].pop("runWhileHeld", [])
            for key, actions in step["action_sets"].items():
                if key in previous:
                    event = previous[key]
                elif key in ("down", "up"):
                    event = {"type": "press" if key == "down" else "release", "controlEvents": True}
                elif key in ("rotate_left", "rotate_right"):
                    event = {"type": "rotate"}
                else:
                    raise ValueError("Reimport this timed action from Companion 5.2 before publishing")
                if held:
                    raise ValueError("Reimport this held action from Companion 5.2 before publishing")
                step["action_sets"][key] = dict(event, actions=actions)
    return result


class Companion:
    """Session for Companion's local admin API. Use one session per worker."""

    def __init__(self, url: str = LOCAL):
        self.url = url.rstrip("/")
        # A Python executor thread needs a Qt event dispatcher before opening its socket.
        self._loop = QtCore.QEventLoop()
        self.socket = QtWebSockets.QWebSocket()
        self.serial = 0
        self._version = None
        self.token = ""
        if self.url == LOCAL:
            self.token = saved_companion_token() or os.environ.get("GEX_COMPANION_TOKEN", "").strip()

    def __enter__(self):
        self.socket.open(QtCore.QUrl(self.url.replace("http", "ws", 1) + "/trpc"))
        self._wait(self.socket.connected, lambda: True)
        return self

    def __exit__(self, *args):
        self.socket.abort()

    def _wait(self, signal, accept):
        loop = self._loop
        result = []

        def receive(*args):
            item = accept(*args)
            if item is not None:
                result.append(item)
                loop.quit()

        timer = QtCore.QTimer()
        timer.setSingleShot(True)
        timer.timeout.connect(loop.quit)
        signal.connect(receive)
        self.socket.errorOccurred.connect(loop.quit)
        timer.start(10000)
        loop.exec()
        timer.stop()
        signal.disconnect(receive)
        self.socket.errorOccurred.disconnect(loop.quit)
        if not result:
            raise ConnectionError(f"Companion at {self.url} did not respond. {self.socket.errorString()}")
        return result[0]

    def call(self, path: str, data=None, method="mutation"):
        self.serial += 1
        request = {"id": self.serial, "method": method, "params": {"path": path, "input": data}}
        self.socket.sendTextMessage(json.dumps(request))

        def reply(raw):
            msg = json.loads(raw)
            if msg.get("id") == self.serial and msg.get("result", {}).get("type") != "started":
                return msg

        msg = self._wait(self.socket.textMessageReceived, reply)
        if "error" in msg:
            raise RuntimeError(msg["error"]["message"])
        if method == "subscription":
            self.socket.sendTextMessage(json.dumps({"id": self.serial, "method": "subscription.stop"}))
        return msg["result"].get("data")

    def pages(self) -> list[dict]:
        snapshot = self.call("pages.watch", method="subscription")
        return [snapshot["pages"][key] for key in snapshot["order"]]

    def show_live_page(self, page):
        """Switch a connected surface without invoking a key or changing the layout."""
        group = page.group
        if not group or any(ch.isspace() for ch in group):
            return "Choose a connected device in Browse to show the page. You can still update it without a device."
        if not any(row[0] == group for row in surfaces(self)):
            return "The selected Companion surface is offline. Reconnect it and refresh the device list."
        config = self.call("userConfig.watchConfig", method="subscription")["config"]
        if not config.get("tcp_enabled"):
            return "Enable TCP control in Companion to show this page on the device. Editing and updating pages do not require TCP control."
        port = config["tcp_listen_port"]
        # Companion's page-set command uses a position, so verify the live ID
        # immediately before sending it, even for pages outside the profile.
        _verify_page_slot(self.pages(), page.number, page.identity, page.name)
        with socket.create_connection(("127.0.0.1", port), timeout=3) as connection:
            connection.sendall(f"surface {group} page-set {page.number}\n".encode())
            with connection.makefile("rb") as stream:
                reply = stream.readline(1024).strip()
        if reply == b"+OK Page not found" or reply.partition(b" ")[0] != b"+OK":
            raise RuntimeError(f"Companion could not show page {page.number}. Refresh the page list and check TCP control.")

    def version(self) -> str:
        if not self._version:
            info = self.call("appInfo.version", {"all": False}, "query")
            self._version = ".".join(info["appVersion"].split(".")[:2])
        parts = self._version.split(".")
        if len(parts) != 2 or not all(part.isdecimal() for part in parts) or tuple(map(int, parts)) < (5, 1):
            raise ValueError(f"Unsupported Companion version {self._version}")
        return self._version

    def uses_modern_export(self) -> bool:
        """Keep legacy 5.1 profile tools on the old export endpoint."""
        return tuple(map(int, self.version().split("."))) >= _MIN_MANAGER_VERSION

    def _rest(self, path: str) -> bytes:
        if not self.token:
            raise ValueError("Enter a Companion REST API token with read access in the designer.")
        if not path.startswith("/api/v2/"):
            raise ValueError("Unexpected Companion API path")
        request = Request(self.url + path)
        request.add_unredirected_header("Authorization", "Bearer " + self.token)
        try:
            with urlopen(request, timeout=6) as response:
                return response.read()
        except HTTPError as exc:
            if exc.code in (401, 403):
                raise ValueError("Check that Companion REST is enabled and the token has read access.") from exc
            raise

    def collection(self, resource: str) -> list[dict]:
        return json.loads(self._rest(f"/api/v2/{resource}/v1/"))["data"]

    def artwork(self, item: dict, directory: Path) -> str:
        raw = self._rest(item["urls"]["original"])
        image = QtGui.QImage.fromData(raw)
        if image.isNull():
            raise ValueError("Companion returned an unsupported image")
        directory.mkdir(parents=True, exist_ok=True)
        path = directory / (hashlib.sha256(raw).hexdigest() + ".png")
        if not path.exists() and not image.save(str(path), "PNG"):
            raise OSError(f"Could not save {path}")
        return str(path)

    def export(self, number: int, *, native=False) -> dict:
        pages = self.pages()
        if not 1 <= number <= len(pages):
            raise ValueError("Unknown Companion page")
        if self.uses_modern_export():
            token = self.call(
                "importExport.prepareExport",
                {"target": {"type": "page", "pageNumber": number, "includeSecrets": False}, "output": {"format": "json", "filename": "", "notes": ""}},
            )
            with urlopen(f"{self.url}/int/export/download/{quote(token, safe='')}", timeout=8) as f:
                data = json.load(f)
            expected = 18
        else:
            with urlopen(f"{self.url}/int/export/page/{number}?includeSecrets=false", timeout=8) as f:
                data = json.loads(gzip.decompress(f.read()))
            expected = 12
        if data["version"] != expected or data["page"]["id"] != pages[number - 1]["id"]:
            raise ValueError("Unexpected Companion export version or page changed during export")
        return _read_v18(data) if expected == 18 and not native else data

    def connections(self):
        if self.token:
            return {item["id"]: item for item in self.collection("connections")}
        with urlopen(self.url + "/api/connections", timeout=5) as f:
            return {item["id"]: item for item in json.load(f)}

    def append(self, data: dict) -> tuple[int, str]:
        """Import a single page, reusing existing connections without reconfiguration."""
        before = self.pages()
        name = data["page"]["name"]
        if any(p["name"] == name for p in before):
            raise ValueError(f"Page {name} already exists. Choose a new name for this revision.")
        self._import_page(data)
        after = self.pages()
        if len(after) != len(before) + 1 or after[-1]["name"] != name or [p["id"] for p in after[:-1]] != [p["id"] for p in before]:
            raise RuntimeError("Unexpected page order after import. Inspect Companion before retrying.")
        return len(after), after[-1]["id"]

    def _import_page(self, data, target=-1, source=None):
        available = self.connections()
        for key, instance in data["instances"].items():
            if available.get(key, {}).get("moduleId") != instance["moduleId"]:
                raise ValueError("Companion connection changed, reload the source page")
        payload = _write_v18(data) if self.uses_modern_export() else data
        raw = gzip.compress(json.dumps(payload).encode())
        upload = "importExport.prepareImport."
        session = self.call(upload + "start", {"name": "GEX.companionconfig", "size": len(raw)})
        for offset in range(0, len(raw), 131072):
            block = base64.b64encode(raw[offset : offset + 131072]).decode()
            self.call(upload + "uploadChunk", {"sessionId": session, "offset": offset, "data": block})
        error, preview = self.call(upload + "complete", {"sessionId": session, "expectedChecksum": hashlib.sha1(raw).hexdigest(), "userData": None})
        if error or not preview:
            raise ValueError(error or "Companion rejected this page")
        if set(preview.get("connections", {})) != set(data["instances"]):
            raise ValueError("Companion preview changed the connection references. Import cancelled.")
        if target != -1:
            current = self.pages()
            if not source or not 1 <= target <= len(current) or current[target - 1]["id"] != source["id"]:
                raise ValueError("Companion page order changed. Reload the page before updating.")
        self.call(
            "importExport.importSinglePage",
            {"targetPage": target, "sourcePage": data["oldPageNumber"], "connectionIdRemapping": {key: key for key in data["instances"]}},
        )

    def update_page(self, number, source, data, directory):
        """Back up the exact live export before updating the selected page slot."""
        native = self.export(number, native=True)
        current = _read_v18(copy.deepcopy(native)) if native["version"] == 18 else native
        if current["page"] != source["page"]:
            raise ValueError("The page changed in Companion. Reload it before updating.")
        directory.mkdir(parents=True, exist_ok=True)
        backup = directory / f"page-{number}-{uuid.uuid4().hex}.companionconfig"
        with backup.open("xb") as stream:
            stream.write(gzip.compress(json.dumps(native).encode()))
        try:
            self._import_page(data, number, source["page"])
            saved = self.export(number)
            actual = saved["page"]
            expected = data["page"]
            positions = lambda page: {(r, c) for r, row in page["controls"].items() for c in row}
            if actual["id"] != source["page"]["id"] or actual["name"] != expected["name"] or positions(actual) != positions(expected):
                raise RuntimeError("Companion returned a different page or key layout")
        except Exception as exc:
            raise RuntimeError(f"{exc}\nOriginal Companion backup: {backup}") from exc
        return saved, backup


def option(value):
    return {"value": value, "isExpression": False}


def action_sets(control):
    return control["steps"]["0"]["action_sets"]


def paths(control):
    return {
        event: next((a["options"]["path"]["value"] for a in actions if a["definitionId"].startswith("send_") and "path" in a["options"]), "")
        for event, actions in action_sets(control).items()
        if event in ("down", "rotate_left", "rotate_right")
    }


def layer(control, kind):
    return next(x for x in control["style"]["layers"] if x["type"] == kind)


def lit(value) -> bool:
    try:
        return float(value) != 0  # @IgnoreException
    except TypeError, ValueError:
        return str(value).lower() in ("true", "on", "deployed", "deploying", "active", "enabled", "extended")


def lamp_state(value) -> str:
    """Translate generic booleans, deployment states and alarm text to a lens state."""
    if value is None:
        return "unknown"
    text = str(value).strip().casefold()
    if text in ("deploying", "retracting", "transition", "transitioning", "opening", "closing", "aligning", "cooldown", "spooling"):
        return "transition"
    if text in ("minor", "minor-flashing", "warning"):
        return "warning"
    if text in ("major", "major-flashing", "fault", "error"):
        return "fault"
    if text in ("retracted", "stowed"):
        return "retracted"
    if text in ("off", "false", "inactive", "closed", "not-landed", "unlocked", "disengaged", "idle"):
        return "off"
    if text in ("true", "on", "deployed", "active", "powered", "landed", "open", "opened", "locked", "engaged", "nominal", "traveling", "extended", "enabled"):
        return "on"
    try:
        number = float(value)
        return ("on" if number else "off") if math.isfinite(number) else "unknown"
    except ValueError, TypeError:
        return "unknown"


@lru_cache(maxsize=4)
def _lens_svg(name: str) -> bytes:
    return (Path(__file__).parent / "ui" / "obs_overlay" / "web" / f"annunciator-{name}.svg").read_bytes()


@dataclass(frozen=True)
class _LampFrame:
    value: str
    dim: bool


def _draw_lamp(painter, canvas, button, value):
    from PySide6.QtSvg import QSvgRenderer

    dim = isinstance(value, _LampFrame) and value.dim
    if isinstance(value, _LampFrame):
        value = value.value
    state = lamp_state(value)
    colors = {"on": "#62efac", "retracted": "#429cff", "transition": "#ffad24", "warning": "#ffad24", "fault": "#ff7068"}
    color = "#88959e" if dim else colors.get(state, "#414e55")
    bounds = QtCore.QRectF(canvas.rect()).adjusted(8, 9, -8, -9)
    clip = QtGui.QPainterPath()
    clip.addRoundedRect(bounds, 10, 10)
    painter.setClipPath(clip)
    painter.fillRect(bounds, QtGui.QColor(color))
    for name in ("diffuse" if state in colors else "unlit", "cover"):
        renderer = QSvgRenderer(_lens_svg(name))
        renderer.setAspectRatioMode(QtCore.Qt.AspectRatioMode.IgnoreAspectRatio)
        renderer.render(painter, bounds)
    painter.setPen(QtGui.QColor("#0a191e" if state in colors else "#c5cfd3"))
    title = button.label.replace("{value}", "" if value is None else str(value))
    status = str(value).upper() if isinstance(value, str) else {"on": "ON", "off": "OFF"}.get(state, "—")
    if button.span > 1 or button.rows > 1:
        face = copy.copy(button)
        face.color = painter.pen().color().name()
        draw_text(painter, face, f"{title}\n{status}")
        return
    for label, box, size in ((title, bounds.adjusted(5, 4, -5, -32), button.size), (status, bounds.adjusted(5, 84, -5, -6), 17)):
        font = QtGui.QFont("Segoe UI")
        font.setBold(True)
        font.setPixelSize(size)
        while size > 9 and QtGui.QFontMetricsF(font).boundingRect(box, QtCore.Qt.AlignmentFlag.AlignCenter, label).width() > box.width():
            size -= 1
            font.setPixelSize(size)
        painter.setFont(font)
        painter.drawText(box, QtCore.Qt.AlignmentFlag.AlignCenter, label)


@dataclass
class Button:
    label: str = ""
    position: str = "center"
    color: str = "#ffffff"
    size: int = 32
    image: str = ""
    active: str = ""
    command: str = ""
    feedback: str = ""
    argument: int = 0
    decimals: int = -1
    left: str = ""
    right: str = ""
    mode: str = "Button"
    low: float = 0
    high: float = 100
    span: int = 1
    destination: int = 0
    target_group: str = ""
    original: dict = field(default_factory=dict)
    state_images: dict[str, str] = field(default_factory=dict)
    rows: int = 1
    callback: str = ""

    def offsets(self):
        for row in range(self.rows):
            for col in range(self.span):
                yield row, col

    # Set only on a temporary display copy. Never stored in the profile.
    _dial_captions = ("", "")
    _pitch = (KEY, KEY)

    def crop_key(self, image, row, col):
        return image.copy(col * self._pitch[0], row * self._pitch[1], KEY, KEY)

    def render(self, value=None) -> QtGui.QImage:
        image = self._content(value)
        left, right = self._dial_captions
        if not (left or right):
            return image
        # The stock Loupedeck integration only forwards fader colors to the
        # two strips. Reserve the top of the adjacent display for each dial.
        canvas = QtGui.QImage(image.size(), image.format())
        canvas.fill(QtGui.QColor("#10151e"))
        painter = QtGui.QPainter(canvas)
        try:
            painter.setRenderHint(QtGui.QPainter.RenderHint.SmoothPixmapTransform)
            painter.drawImage(0, 0, image)
            for text, x, is_left in ((left, 0, True), (right, image.width() - 144, False)):
                if not text:
                    continue
                painter.drawImage(QtCore.QRect(x, 36, 144, 108), image, QtCore.QRect(x, 0, 144, 144))
                caption = "\u25c0 " + text if is_left else text + " \u25b6"
                box = QtCore.QRect(x, 0, 144, 36)
                painter.fillRect(box, QtGui.QColor("#103850"))
                painter.setPen(QtGui.QColor("#b4ecff"))
                font = QtGui.QFont("Segoe UI")
                font.setBold(True)
                for size in range(25, 10, -1):
                    font.setPixelSize(size)
                    if QtGui.QFontMetrics(font).horizontalAdvance(caption) <= 136:
                        break
                painter.setFont(font)
                painter.drawText(box, QtCore.Qt.AlignmentFlag.AlignCenter, caption)
        finally:
            painter.end()
        return canvas

    def _content(self, value=None) -> QtGui.QImage:
        """Compose once across the entire strip, then split into individual keys."""
        image_state = None
        if isinstance(value, bitfocus_module.KeyDisplay):
            image_state, value = value.state, value.value
        on = lit(image_state if image_state is not None else value)
        pitch_x, pitch_y = self._pitch
        canvas = QtGui.QImage(KEY + pitch_x * (self.span - 1), KEY + pitch_y * (self.rows - 1), QtGui.QImage.Format.Format_RGB32)
        canvas.fill(QtGui.QColor("#10151e"))
        painter = QtGui.QPainter(canvas)
        try:
            painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
            painter.setRenderHint(QtGui.QPainter.RenderHint.SmoothPixmapTransform)
            if self.mode == "Annunciator":
                _draw_lamp(painter, canvas, self, value)
                return canvas
            state = image_state or (str(value).casefold() if value is not None else "unknown")
            state_image = self.state_images.get(state) or self.state_images.get(lamp_state(value))
            source = state_image or (self.active if on and self.active else self.image)
            if source:
                image = QtGui.QImage(source)
                if image.isNull():
                    raise ValueError(f"Cannot read image {source}")
                scaled = image.size().scaled(canvas.size(), QtCore.Qt.AspectRatioMode.KeepAspectRatio)
                rect = QtCore.QRect(QtCore.QPoint(), scaled)
                rect.moveCenter(canvas.rect().center())
                painter.drawImage(rect, image)
            if self.mode in ("Ring", "Bar", "Gauge", "Fader"):
                if self.high <= self.low:
                    raise ValueError("The maximum must exceed the minimum")
                try:
                    fraction = (float(value) - self.low) / (self.high - self.low)
                except ValueError, TypeError:
                    fraction = 0
                fraction = max(0, min(1, fraction))
                for ratio, color in ((1, "#354252"), (fraction, self.color)):
                    if self.mode == "Ring":
                        side = min(canvas.width(), canvas.height())
                        painter.setPen(QtGui.QPen(QtGui.QColor(color), side / 12))
                        arc = QtCore.QRectF(0, 0, side * 0.85, side * 0.85)
                        arc.moveCenter(QtCore.QRectF(canvas.rect()).center())
                        painter.drawArc(arc, 1440, -round(5760 * ratio))
                    elif self.mode == "Bar":
                        painter.fillRect(8, canvas.height() - 36, round((canvas.width() - 16) * ratio), 24, QtGui.QColor(color))
            elif on and not self.active and not state_image and self.mode == "Button":
                painter.setPen(QtGui.QPen(QtGui.QColor("#41ef96"), 7))
                painter.drawRoundedRect(canvas.rect().adjusted(4, 4, -4, -4), 13, 13)
            label = self.label or ("{value}" if self.mode != "Button" else "")
            if self.original and source and self.mode == "Button":
                layers = self.original["style"]["layers"]
                text = layer(self.original, "text")
                if label == text["text"]["value"] and layers.index(text) < layers.index(layer(self.original, "image")):
                    label = ""
            display = "—" if value is None else str(value)
            if self.decimals >= 0 and type(value) in (int, float):
                display = f"{value:.{self.decimals}f}"
            label = label.replace("{value}", display)
            if self.mode in ("Fader", "Gauge"):
                draw_instrument(painter, canvas, self, fraction, label)
                return canvas
            if self.mode in SEGMENTS or self.mode == "Readout" or self.span > 1 or self.rows > 1:
                draw_text(painter, self, label)
                return canvas
            font = QtGui.QFont("Segoe UI")
            font.setPixelSize(self.size)
            painter.setFont(font)
            painter.setPen(QtGui.QColor(self.color))
            flags = QtCore.Qt.AlignmentFlag
            align = flags.AlignCenter
            for word, flag, mask in (
                ("left", flags.AlignLeft, flags.AlignHorizontal_Mask),
                ("right", flags.AlignRight, flags.AlignHorizontal_Mask),
                ("top", flags.AlignTop, flags.AlignVertical_Mask),
                ("bottom", flags.AlignBottom, flags.AlignVertical_Mask),
            ):
                if word in self.position:
                    align = (align & ~mask) | flag
            painter.drawText(canvas.rect().adjusted(7, 7, -7, -7), align, label)
        finally:
            painter.end()
        return canvas

    def tiles(self, value=None):
        image = self.render(value)
        for dy, dx in self.offsets():
            buf = QtCore.QBuffer()
            buf.open(QtCore.QIODevice.OpenModeFlag.WriteOnly)
            self.crop_key(image, dy, dx).save(buf, "PNG")
            yield PNG + bytes(buf.data().toBase64()).decode()


def osc_action(connection, path, value):
    if not path.startswith("/") or any(x.isspace() for x in path):
        raise ValueError(f"Invalid OSC address {path!r}")
    return {
        "id": uuid.uuid4().hex,
        "connectionId": connection,
        "type": "action",
        "definitionId": "send_float",
        "options": {"path": option(path), "float": option(value)},
        "upgradeIndex": 0,
    }


def new_control():
    layers = [{"id": "canvas", "type": "canvas", "name": "Canvas", "usage": "auto", "decoration": option("default"), "showStatusIcons": option("default")}]
    for kind in ("box", "image", "text"):
        item = {
            "id": kind + "0",
            "type": kind,
            "name": kind.title(),
            "usage": "auto",
            "enabled": option(True),
            "x": option(0),
            "y": option(0),
            "width": option(100),
            "height": option(100),
            "opacity": option(100),
            "rotation": option(0),
        }
        if kind == "box":
            item.update(color=option(0), borderColor=option(0), borderWidth=option(0), borderPosition=option("inside"), cornerRadius=option(0))
        elif kind == "image":
            item.update(base64Image=option(""), halign=option("center"), valign=option("center"), fillMode=option("fit"))
        else:
            item.update(
                text=option(""),
                color=option(16777215),
                fontsize=option(24),
                fontsizeAllowShrink=option(True),
                halign=option("center"),
                valign=option("center"),
                weight=option("normal"),
                styles=option([]),
                outlineColor=option(4278190080),
                font=option("companion-sans"),
            )
        layers.append(item)
    return {
        "type": "button-layered",
        "style": {"layers": layers},
        "feedbacks": [],
        "localVariables": [],
        "options": {"stepProgression": "auto", "stepExpression": "", "rotaryActions": False, "canModifyStyleInApis": True, "notes": ""},
        "steps": {"0": {"action_sets": {"down": [], "up": []}, "options": {"runWhileHeld": []}}},
    }


@dataclass
class Page:
    name: str
    panel: str
    group: str = ""
    connection: str = ""
    number: int = 0
    identity: str = ""
    buttons: dict[str, Button] = field(default_factory=dict)
    variables: list = field(default_factory=list)
    mirror_dials: bool = True

    def display_button(self, key: str) -> Button:
        """Render dial captions consistently in the designer, published layout and live feed."""
        button = self.buttons[key]
        # Text-only readouts already allocate whole characters to each visible key.
        artwork = button.image or button.active or button.state_images
        if (button.span > 1 or button.rows > 1) and (artwork or button.mode in ("Bar", "Ring", "Gauge", "Fader", "Annunciator")):
            button = replace(button)
            button._pitch = key_pitch(self.panel)
        if not self.mirror_dials or self.panel != "Loupedeck Live":
            return button
        row, col = map(int, key.split(","))
        if row >= 3 or (col != 2 and col + button.span != 6):
            return button

        def caption(dial_col, strip_col):
            dial = self.buttons.get(f"{row},{dial_col}")
            if not dial or not (dial.left or dial.right):
                return ""
            strip = self.buttons.get(f"{row},{strip_col}")
            text = (strip.label if strip else "") or dial.label
            return " ".join(text.split())

        left = caption(0, 1) if col == 2 else ""
        right = caption(7, 6) if col + button.span == 6 else ""
        if not (left or right):
            return button
        face = copy.copy(button)
        face._dial_captions = left, right
        return face

    @classmethod
    def read(cls, data):
        return cls(**{**data, "buttons": {k: Button(**v) for k, v in data["buttons"].items()}})

    @classmethod
    def capture(cls, data: dict, panel: str, group: str, directory: Path):
        source = data["page"]
        directory.mkdir(parents=True, exist_ok=True)
        name = source["name"] or f"Page {data.get('oldPageNumber', '')}".strip()
        result = cls(name if name.startswith("GEX ") else "GEX " + name, panel, group, variables=copy.deepcopy(source.get("pageVariables", [])))
        defaults = new_control()
        for row, cells in source["controls"].items():
            for col, raw in cells.items():
                control = copy.deepcopy(raw)
                if control["type"] != "button-layered" or "0" not in control.get("steps", {}):
                    raise ValueError(f"Unsupported {control['type']} control at {row},{col}. Choose a layered button page.")
                # Companion allows users to delete the default text or image layer.
                layers = control["style"]["layers"]
                for kind in ("image", "text"):
                    if not any(item["type"] == kind for item in layers):
                        item = copy.deepcopy(layer(defaults, kind))
                        item["id"] = uuid.uuid4().hex
                        index = next((i for i, x in enumerate(layers) if x["type"] == "text"), len(layers))
                        layers.insert(index, item)
                image = layer(control, "image")["base64Image"]
                path = ""
                if str(image["value"]).startswith("$(image:"):
                    library = {item["info"]["name"]: item["originalImage"] for item in data["imageLibrary"]}
                    image["value"] = library[image["value"][8:-1]]
                if image["value"]:
                    if not image["value"].startswith(PNG):
                        raise ValueError("Only embedded PNG images can be imported")
                    raw_png = base64.b64decode(image["value"][len(PNG) :])
                    asset = directory / (hashlib.sha256(raw_png).hexdigest() + ".png")
                    if not asset.exists():
                        asset.write_bytes(raw_png)
                    path = str(asset)
                    image["value"] = ""
                text = layer(control, "text")
                commands = paths(control)
                for actions in action_sets(control).values():
                    for a in actions:
                        cid = a.get("connectionId")
                        if not result.connection and data.get("instances", {}).get(cid, {}).get("moduleId") == "generic-osc":
                            result.connection = cid
                pos = " ".join(text[k]["value"] for k in ("valign", "halign") if text[k]["value"] != "center")
                result.buttons[f"{row},{col}"] = Button(
                    label=text["text"]["value"],
                    size=int(text["fontsize"]["value"]),
                    position=pos or "center",
                    color=f"#{text['color']['value'] & 0xFFFFFF:06x}",
                    image=path,
                    original=control,
                    command=commands.get("down", ""),
                    left=commands.get("rotate_left", ""),
                    right=commands.get("rotate_right", ""),
                )
        result.validate()
        return result

    def validate(self):
        rows, cols = panel_size(self.panel)
        occupied = set()
        for key, button in self.buttons.items():
            row, col = map(int, key.split(","))
            if not (0 <= row < row + button.rows <= rows and 0 <= col < col + button.span <= cols):
                raise ValueError(f"Button {key} doesn't fit this panel")
            for dy, dx in button.offsets():
                if (row + dy, col + dx) in occupied:
                    raise ValueError(f"Overlapping buttons at {row + dy},{col + dx}")
                occupied.add((row + dy, col + dx))
            if button.feedback and not button.feedback.startswith("/"):
                raise ValueError("Feedback addresses must start with /")
            if not QtGui.QColor(button.color).isValid():
                raise ValueError("Choose a valid label color")

    def build(self, connections: dict, links: dict[int, int] | None = None, *, keys=None) -> dict:
        """Retain native action chains unless that gesture was explicitly edited."""
        self.validate()
        rows, cols = panel_size(self.panel)
        page = {
            "id": uuid.uuid4().hex,
            "name": self.name,
            "controls": {},
            "pageVariables": copy.deepcopy(self.variables),
            "gridSize": {"minColumn": 0, "minRow": 0, "maxColumn": cols - 1, "maxRow": rows - 1},
        }
        instances = {}
        for key, button in self.buttons.items():
            if keys is not None and key not in keys:
                continue
            row, col = key.split(",")
            face = self.display_button(key)
            for (dy, dx), tile in zip(face.offsets(), face.tiles(), strict=True):
                cells = page["controls"].setdefault(str(int(row) + dy), {})
                control = copy.deepcopy(button.original) if button.original and not (dx or dy) else new_control()
                cells[str(int(col) + dx)] = control
                control["options"]["canModifyStyleInApis"] = True
                text = layer(control, "text")
                image = layer(control, "image")
                native = (
                    face is button
                    and button.original
                    and button.mode == "Button"
                    and button.span == button.rows == 1
                    and button.label == text["text"]["value"]
                    and button.size == text["fontsize"]["value"]
                    and button.color == f"#{text['color']['value'] & 0xFFFFFF:06x}"
                    and button.position == (" ".join(text[k]["value"] for k in ("valign", "halign") if text[k]["value"] != "center") or "center")
                )
                if native and (not button.image or Path(button.image).suffix.lower() == ".png"):
                    image["base64Image"] = option(PNG + base64.b64encode(Path(button.image).read_bytes()).decode() if button.image else None)
                else:
                    image.update(base64Image=option(tile), enabled=option(True), fillMode=option("fit"))
                    text["text"] = option("")
                sets = action_sets(control)
                previous = paths(control)
                for event, path in (("down", button.command), ("rotate_left", button.left), ("rotate_right", button.right)):
                    if previous.get(event, "") != path:
                        sets[event] = [osc_action(self.connection, path, 1)] if path else []
                        if event == "down":
                            sets["up"] = [osc_action(self.connection, path, 0)] if path else []
                        elif path:
                            # Rotary gestures have no physical release event.
                            sets[event].append(osc_action(self.connection, path, 0))
                if button.left or button.right:
                    control["options"]["rotaryActions"] = True
                if button.destination:
                    if not (button.target_group or self.group):
                        raise ValueError("Select a surface for the page switch")
                    sets["down"] = [
                        {
                            "id": uuid.uuid4().hex,
                            "type": "action",
                            "definitionId": "set_page",
                            "connectionId": "internal",
                            "children": {},
                            "options": {
                                "surfaceId": option(button.target_group or self.group),
                                "page": option("back" if button.destination == -1 else button.destination),
                            },
                        }
                    ]
                    sets["up"] = []
                for step in control["steps"].values():
                    for action in (a for actions in step["action_sets"].values() for a in actions):
                        if action["connectionId"] == "internal":
                            if action["definitionId"] == "set_page" and links:
                                target = action["options"]["page"]
                                target["value"] = links.get(target["value"], target["value"])
                        else:
                            cid = action["connectionId"]
                            if cid not in connections:
                                raise ValueError("Missing Companion connection. Connect and select an available OSC connection.")
                            instances[cid] = {
                                "moduleInstanceType": "connection",
                                "moduleId": connections[cid]["moduleId"],
                                "label": connections[cid]["label"],
                                "config": {},
                                "enabled": True,
                            }
        return {
            "version": 12,
            "type": "page",
            "page": page,
            "instances": instances,
            "oldPageNumber": 1,
            "imageLibrary": [],
            "imageLibraryCollections": [],
            "connectionCollections": [],
        }

    def build_update(self, source, baseline, connections, *, redraw_spans=False):
        """Keep the original page and replace only the keys the user edited."""
        self.validate()
        result = copy.deepcopy(source)
        page = result["page"]
        page["name"] = self.name
        changed = {key for key in self.buttons.keys() | baseline.buttons.keys() if self.buttons.get(key) != baseline.buttons.get(key)}
        if redraw_spans:
            changed.update(key for key, button in self.buttons.items() if button.span > 1 or button.rows > 1)
        if baseline.connection and self.connection != baseline.connection:
            changed.update(self.buttons)
        for key in self.buttons.keys() & baseline.buttons.keys():
            if self.display_button(key)._dial_captions != baseline.display_button(key)._dial_captions:
                changed.add(key)
        if not changed and self.name == source["page"]["name"]:
            raise ValueError("No changes to update.")
        for key in changed:
            if key in baseline.buttons:
                row, col = key.split(",")
                for dy, dx in baseline.buttons[key].offsets():
                    r = str(int(row) + dy)
                    cells = page["controls"].get(r, {})
                    cells.pop(str(int(col) + dx), None)
                    if not cells:
                        page["controls"].pop(r, None)
        built = self.build(connections, keys=changed)
        for key in changed & baseline.buttons.keys() & self.buttons.keys():
            row, col = key.split(",")
            old = baseline.buttons[key]
            button = self.buttons[key]
            # A pasted control brings its own native actions and style. Only
            # merge edits with the old slot when editing the same control.
            if old.original != button.original:
                continue
            control = built["page"]["controls"][row][col]
            original = source["page"]["controls"][row][col]
            if old.destination and not button.destination and not button.command:
                action_sets(control)["down"] = []
            elif (old.command, old.left, old.right, old.destination, old.target_group, baseline.connection) == (
                button.command,
                button.left,
                button.right,
                button.destination,
                button.target_group,
                self.connection,
            ):
                control["steps"] = copy.deepcopy(original["steps"])
            # Editing a native label should leave image references, expressions and layer order intact.
            if (
                old.original
                and old.mode == button.mode == "Button"
                and old.span == button.span == old.rows == button.rows == 1
                and old.image == button.image
                and self.display_button(key) is button
            ):
                style = copy.deepcopy(original["style"])
                text = next((item for item in style["layers"] if item["type"] == "text"), None)
                if text is not None:
                    if button.label != old.label:
                        text["text"] = option(button.label)
                    if button.size != old.size:
                        text["fontsize"] = option(button.size)
                    if button.color != old.color:
                        text["color"] = option(QtGui.QColor(button.color).rgb() & 0xFFFFFF)
                    if button.position != old.position:
                        text["halign"] = option(next((v for v in ("left", "right") if v in button.position), "center"))
                        text["valign"] = option(next((v for v in ("top", "bottom") if v in button.position), "center"))
                    control["style"] = style
        for row, cells in built["page"]["controls"].items():
            page["controls"].setdefault(row, {}).update(cells)
        for cid, instance in built["instances"].items():
            result["instances"].setdefault(cid, instance)
        return result


def panel_size(model):
    if model in PANELS:
        return PANELS[model]
    # Discovered grids carry their dimensions so saved drafts also open offline.
    rows, cols = map(int, model.rsplit(" · ", 1)[-1].split("×"))
    if not (1 <= rows <= 64 and 1 <= cols <= 64 and rows * cols <= 1024):
        raise ValueError("Invalid Companion panel dimensions")
    return rows, cols


def panel_fits(page, model):
    """Match occupied keys, keeping touch strips and encoders on their native hardware."""
    if page.panel == model:
        return True
    special = {"Stream Deck +", "Loupedeck Live"}
    if page.panel in special or model in special:
        return False
    try:
        rows, cols = panel_size(model)
    except ValueError:
        return False
    if not page.buttons:
        height, width = panel_size(page.panel)
        return height <= rows and width <= cols
    for key, button in page.buttons.items():
        row, col = map(int, key.split(","))
        if button.left or button.right or row + button.rows > rows or col + button.span > cols:
            return False
    return True


def _surface_model(surface):
    model = surface["type"].removeprefix("Elgato ")
    size = surface.get("size") or {}
    if model not in PANELS and size.get("rows") and size.get("columns"):
        model += f" · {size['rows']}×{size['columns']}"
    return model


def surfaces(client: Companion, *, details=False):
    """Keep the original three-column API for tools that only need surface groups."""
    if client.token:
        rows = ((s["groupId"], s["displayName"], s) for s in client.collection("surfaces"))
    else:
        batch = client.call("surfaces.watchSurfaces", method="subscription")
        groups = next(event["info"] for event in batch if event["type"] == "init")
        rows = ((group["id"], group["displayName"], s) for group in groups.values() for s in group["surfaces"])
    result = []
    for group, name, surface in rows:
        if not surface["isConnected"]:
            continue
        model = _surface_model(surface)
        row = (group, model, name)
        if details:
            # Surface IDs survive display-name edits and changes of group.
            row += (surface.get("id") or f"group:{group}:{model}",)
        result.append(row)
    return result


def _alias_settings():
    return QtCore.QSettings("GremlinEx", "Bitfocus")


def device_aliases():
    try:
        data = json.loads(_alias_settings().value("deviceAliases", "{}"))
        return (
            {key: row for key, row in data.items() if isinstance(row, list) and len(row) in (3, 4) and all(isinstance(v, str) for v in row)}
            if isinstance(data, dict)
            else {}
        )
    except ValueError, TypeError:
        return {}


def _device_labels(records, aliases, *, include_original=False):
    result = []
    seen = set()
    for group, model, label, uid in records:
        if uid in seen:
            continue
        seen.add(uid)
        alias = aliases.get(uid, ("",))[0]
        if alias:
            result.append((group, model, alias))
        if not alias or include_original:
            result.append((group, model, label))
    return result


def _offline_devices(records, aliases):
    """Use the last saved group for display only. OSC always requires a live match."""
    online = {uid for _, _, _, uid in records}
    return [(row[3], row[1], row[0]) for uid, row in aliases.items()
            if uid not in online and len(row) == 4 and row[3] and row[0]]


def _save_aliases(entries):
    """Reserve aliases for offline devices too. Do not shadow another device's display name."""
    saved = {}
    seen = set()
    for uid, (text, model, label, group) in entries.items():
        alias = text.strip()
        if not alias:
            continue
        key = alias.casefold()
        if key in seen or any(other != uid and name.strip().casefold() == key for other, (_, _, name, _) in entries.items()):
            raise ValueError(f"Choose a unique alias. {alias!r} is already in use.")
        if not alias.isprintable() or len(alias) > 64:
            raise ValueError("Use up to 64 printable characters for each alias.")
        seen.add(key)
        saved[uid] = [alias, model, label, group]
    settings = _alias_settings()
    settings.setValue("deviceAliases", json.dumps(saved))
    settings.sync()
    if settings.status() != QtCore.QSettings.Status.NoError:
        raise OSError("Could not save Bitfocus device aliases.")


def _named_surface(devices, name):
    """Companion switches whole groups. Never guess between duplicate display names."""
    groups = {group for group, _, label in devices if label.strip().casefold() == name.strip().casefold()}
    if len(groups) != 1:
        raise ValueError(f"Expected one connected Companion surface group named {name!r}")
    return groups.pop()


def _post(number, row, column, operation, payload):
    url = f"{LOCAL}/api/location/{number}/{row}/{column}/{operation}"
    request = Request(url, data=json.dumps(payload).encode(), headers={"Content-Type": "application/json"})
    with urlopen(request, timeout=4) as response:
        if response.read().strip() != b"ok":
            raise RuntimeError(f"Companion rejected {operation} at {number}/{row}/{column}")


def _verify(pages, number, identity, name, *, bound_display=False):
    if not identity or not (bound_display or name.startswith("GEX ")) or not 1 <= number <= len(pages):
        raise ValueError("Publish this page as a GEX copy first")
    _verify_page_slot(pages, number, identity, name)


def _verify_page_slot(pages, number, identity, name):
    if not identity or not 1 <= number <= len(pages):
        raise ValueError("The Companion page is no longer available. Refresh the page list.")
    current = pages[number - 1]
    if current["id"] != identity or current["name"] != name:
        raise ValueError(f"Page {number} changed in Companion. Reload the layout.")


def _deliver(batch, stopped, pages, sent=None):
    for (number, identity, name, row, col), (button, value) in batch.items():
        if stopped.is_set():
            return
        _verify(pages, number, identity, name, bound_display=bool(button.feedback))
        for (dy, dx), tile in zip(button.offsets(), button.tiles(value), strict=True):
            if stopped.is_set():
                return
            location = number, row + dy, col + dx
            if sent is not None and sent.get(location) == tile:
                continue
            _post(*location, "style", {"png64": tile, "text": ""})
            if sent is not None:
                sent[location] = tile


class Bitfocus(QtCore.QObject):
    """Profile-owned Companion controller. Public update calls may come from a telemetry thread."""

    _update = QtCore.Signal(int, int, int, object)

    def __init__(self):
        super().__init__()
        self.pages: list[Page] = []
        self.module_path = ""
        self._callbacks = {}
        self._callback_cache = {}
        self.startup_pages = {}  # surface group -> published Companion page ID
        self._startup_pending = False
        self._navigation_commands = deque()
        self._last_surface = None
        self.timer = QtCore.QTimer(self)
        self.timer.setInterval(125)
        self.timer.timeout.connect(self._tick)
        self._update.connect(self._queue)
        self._pending = {}
        self._pulse_until = {}
        self._sent_tiles = {}
        self._last = {}
        self._job = None
        self._pool = None
        self._watch = QtWebSockets.QWebSocket(parent=self)
        self._watch.connected.connect(self._subscribe)
        self._watch.textMessageReceived.connect(self._snapshot)
        self._watch.disconnected.connect(self._invalidate)
        self._live = []
        self._retry = QtCore.QElapsedTimer()

    def _subscribe(self):
        self._watch.sendTextMessage(json.dumps({"id": 1, "method": "subscription", "params": {"path": "pages.watch", "input": None}}))

    def _invalidate(self):
        self._live = []
        self._callback_cache.clear()
        self._sent_tiles = {}
        self._last.clear()
        if self._pool:
            self._stopped.set()

    def _snapshot(self, raw):
        from threading import Event

        data = json.loads(raw).get("result", {}).get("data")
        if not data or not self._pool:
            return
        self._invalidate()
        if data["type"] == "init":
            self._live = [data["pages"][key] for key in data["order"]]
            self._stopped = Event()
        else:
            # Re-read all IDs after inserts, reorders, deletions or renamed pages.
            self._watch.abort()

    def to_xml(self, parent):
        if self.pages or self.module_path:
            from lxml import etree

            node = etree.SubElement(parent, "bitfocus")
            node.text = json.dumps([asdict(page) for page in self.pages])
            if self.module_path:
                node.set("module", self.module_path)
            if self.startup_pages:
                node.set("startup-pages", json.dumps(self.startup_pages))

    def from_xml(self, parent):
        self.pages = [Page.read(data) for data in json.loads(parent.findtext("bitfocus") or "[]")]
        node = parent.find("bitfocus")
        self.module_path = node.get("module", "") if node is not None else ""
        selected = json.loads(node.get("startup-pages", "{}")) if node is not None else {}
        self.startup_pages = {}
        for page in self.pages:
            page.validate()
            if page.group and page.identity and selected.get(page.group) == page.identity:
                self.startup_pages[page.group] = page.identity

    def design(self, parent=None, *, profile_file: str | None = None):
        if self.timer.isActive():
            from gremlin.ui.ui_common import MessageBoxInfo

            MessageBoxInfo(title="Companion", prompt="Stop the profile before editing pages.", parent=parent)
            return
        dialog = Designer(self, parent)
        QtCore.QTimer.singleShot(0, dialog, dialog.discover_pages)
        profile_name = Path(profile_file).name if profile_file else "Unsaved profile"
        dialog.setWindowTitle(f"Bitfocus manager - {profile_name}")
        try:
            dialog.exec()
        finally:
            dialog.deleteLater()

    def start(self):
        if self.timer.isActive() or not any(p.identity for p in self.pages):
            return
        from threading import Event

        from gremlin.telemetry import TelemetryHub
        from gremlin.ui.osc_device import OscInterface

        try:
            self._callbacks = bitfocus_module.load(self.module_path)
        except Exception:
            log.exception("Cannot load Bitfocus backing module %s", self.module_path)
            self._callbacks = {}
        self._callback_cache.clear()
        self._stopped = Event()
        self._pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="Companion")
        self._hub = TelemetryHub()
        self._osc = OscInterface()
        # Rotary gestures send both edges together. Remember short presses
        # between display samples, without replaying the OSC command.
        self._pulse_until = {
            address.casefold(): 0.0
            for page in self.pages if page.identity
            for button in page.buttons.values() if button.feedback.startswith(_AUTO_OSC)
            for address in (button.command, button.left, button.right) if address.startswith(_AUTO_OSC)
        }
        if self._pulse_until:
            self._osc.osc_message.connect(self._record_press)
        from gremlin.event_handler import EventListener

        EventListener().osc_loopback.connect(self._osc_navigation)
        self._startup_pending = bool(self.startup_pages)
        self._retry.invalidate()
        self.timer.start()
        self._tick()

    def stop(self):
        if self.timer.isActive():
            from gremlin.event_handler import EventListener

            EventListener().osc_loopback.disconnect(self._osc_navigation)
            if self._pulse_until:
                self._osc.osc_message.disconnect(self._record_press)
                self._pulse_until.clear()
        self._navigation_commands.clear()
        self._last_surface = None
        self._startup_pending = False
        self.timer.stop()
        self._watch.abort()
        self._invalidate()
        if self._pool:
            self._stopped.set()
            self._pool.shutdown(wait=False, cancel_futures=True)
        self._pool = self._job = None
        self._callbacks.clear()
        self._pending.clear()
        self._last.clear()

    @QtCore.Slot(str, object)
    def _record_press(self, address, args):
        if address in self._pulse_until and args and args[0] == 1:
            self._pulse_until[address] = monotonic() + 0.2

    def set_button(self, page: int, row: int, column: int, pressed: bool):
        self.set_value(page, row, column, int(pressed))

    def set_value(self, page: int, row: int, column: int, value: str | float | None):
        """Set the indicator only. Does not run press actions or echo OSC."""
        self._update.emit(page, row, column, value)

    @QtCore.Slot(int, int, int, object)
    def _queue(self, page, row, column, value):
        for panel in self.pages:
            if panel.identity and panel.number == page:
                button = panel.buttons.get(f"{row},{column}")
                if button:
                    self._pending[page, panel.identity, panel.name, row, column] = panel.display_button(f"{row},{column}"), value
                return

    def _callback_value(self, index, button, value):
        # Feedback is sampled every 125 ms. Run user code only on a new sample.
        previous = self._callback_cache.get(index)
        if previous and type(previous[0]) is type(value) and previous[0] == value:
            return previous[1]
        callback = self._callbacks.get(button.callback)
        result = None
        if callback is None:
            if previous is None:
                log.warning("Bitfocus callback %s unavailable for %s", button.callback, index)
        else:
            try:
                result = bitfocus_module.transform(callback, value, button.decimals)
            except Exception:
                log.exception("Bitfocus callback %s failed for %s", button.callback, index)
        self._callback_cache[index] = value, result
        return result

    def _tick(self):
        from gremlin.bitfocus_banner import running

        if running.is_set():
            return
        if not self._live:
            if not self._retry.isValid() or self._retry.elapsed() > 4000:
                self._retry.start()
                self._watch.abort()
                self._watch.open(QtCore.QUrl(LOCAL.replace("http", "ws", 1) + "/trpc"))
            return
        if self._job and self._job.done():
            try:
                surface = self._job.result()
                if surface:
                    self._last_surface = surface
                self.timer.setInterval(125)
            except Exception as exc:
                log.warning("Companion feedback: %s", exc)
                self._last.clear()
                self.timer.setInterval(3000)
            self._job = None
        # Wait for Companion's initial page list. Reconnects must not undo manual navigation.
        if self._startup_pending and self._job is None:
            self._startup_pending = False
            self._job = self._pool.submit(self._show_startup_pages, tuple(self.pages), self.startup_pages.copy(), self._stopped)
        if self._navigation_commands and self._job is None:
            previous, selector = self._navigation_commands.popleft()
            self._job = self._pool.submit(self._run_navigation, tuple(self.pages), previous, selector, self._last_surface, self._stopped)
        for page in self.pages:
            if not page.identity:
                continue
            for key, button in page.buttons.items():
                address = button.feedback
                if not address and not button.callback and (button.active or button.state_images):
                    address = button.command
                if not address:
                    continue
                try:
                    args = self._hub.latest(address)
                except ValueError:
                    args = None
                if args is None and self._hub.command(address) is None:
                    args = self._osc.latest_message(address)
                value = args[button.argument] if args and 0 <= button.argument < len(args) else None
                if address.startswith(_AUTO_OSC) and button.mode == "Button" and not button.callback and button.argument == 0:
                    now = monotonic()
                    if any(self._pulse_until.get(path, 0) > now for path in (button.command, button.left, button.right)):
                        value = 1
                index = page.number, key
                if type(value) is float and not math.isfinite(value):
                    value = None
                if button.callback:
                    value = self._callback_value(index, button, value)
                elif type(value) is float and button.decimals >= 0:
                    value = round(value, button.decimals)
                if (
                    button.mode == "Annunciator"
                    and isinstance(value, str)
                    and (lamp_state(value) == "transition" or value.casefold() in ("minor-flashing", "major-flashing"))
                ):
                    value = _LampFrame(value, bool(int(monotonic() * 3) % 2))
                if index not in self._last or self._last[index] != value:
                    self._last[index] = value
                    row, col = map(int, key.split(","))
                    self._queue(page.number, row, col, value)
        if self._job is None and self._pending:
            self._job = self._pool.submit(_deliver, self._pending, self._stopped, self._live, self._sent_tiles)
            self._pending = {}

    @QtCore.Slot(object)
    def _osc_navigation(self, message):
        """Accept only internal Map to OSC loopback messages for this running profile."""
        if not self.timer.isActive():
            return
        address = message.address.casefold()
        if not address.startswith("/gex/bitfocus/"):
            return
        match = re.fullmatch(r"/gex/bitfocus/(select|previous)(?:/([1-9][0-9]{0,3}))?", address)
        named = re.fullmatch(r"/gex/bitfocus/select/([^/]+)/([^/]+)", address)
        args = message.params
        if named:
            if args and args[0] != 1:
                return
            selector = tuple(unquote(part).strip() for part in named.groups())
            if not all(selector):
                return
            command = "select"
        elif not match:
            return
        else:
            command, number = match.groups()
            value = args[0] if args else None
            if number or command == "previous":
                # Button form. Zero is the release edge and must never go Back twice.
                if value is not None and value != 1:
                    return
                selector = int(number) if number else None
            elif len(args) == 2 and all(isinstance(arg, str) and arg.strip() for arg in args):
                selector = tuple(arg.strip() for arg in args)
            elif isinstance(value, (int, float)) and 1 <= value <= 9999 and int(value) == value:
                selector = int(value)
            elif len(args) == 1 and isinstance(value, str) and value.strip():
                selector = value.strip()
            else:
                return
        if len(self._navigation_commands) < 32:
            self._navigation_commands.append((command == "previous", selector))

    @staticmethod
    def _run_navigation(layout, previous, selector, last_surface, stopped):
        """Resolve selectors on the worker so queued Back follows a successful selection."""
        if stopped.is_set():
            return
        try:
            targets = [p for p in layout if p.identity and p.number and p.group]
            if isinstance(selector, tuple):
                device, name = selector
                with Companion() as client:
                    records = surfaces(client, details=True)
                    group = _named_surface(_device_labels(records, device_aliases(), include_original=True), device)
                    matches = [p for p in targets if p.group == group and p.name.casefold() == name.casefold()]
                    if len(matches) != 1:
                        raise ValueError(f"Expected one published page named {name!r} on {device!r}")
                    Bitfocus._press_navigation(client, layout, matches[0], stopped, previous=False)
                    return None if stopped.is_set() else group
            if selector is None:
                groups = {p.group for p in targets}
                if last_surface is None and len(groups) != 1:
                    raise ValueError("Specify /gex/bitfocus/previous/<page> to choose a surface")
                group = last_surface or next(iter(groups))
                target = next(p for p in targets if p.group == group)
            else:
                matches = [p for p in targets if (p.number == selector if isinstance(selector, int) else p.name.casefold() == selector.casefold())]
                if len(matches) != 1:
                    raise ValueError(f"Expected one published surface page matching {selector!r}")
                target = matches[0]
            Bitfocus._navigate(layout, target.number, stopped, previous=previous)
            if not stopped.is_set():
                return target.group
        except Exception as exc:
            log.warning("Companion OSC navigation: %s", exc)

    def show_page(self, number: int):
        """Execute a verified navigation-only key on a GEX page."""
        self._navigate(self.pages, number)

    @staticmethod
    def _show_startup_pages(layout, selected, stopped):
        for page in layout:
            if stopped.is_set():
                return
            if page.identity and selected.get(page.group) == page.identity:
                try:
                    Bitfocus._navigate(layout, page.number, stopped)
                except Exception as exc:
                    log.warning("Companion startup page %s: %s", page.name, exc)

    @staticmethod
    def _navigate(layout, number, stopped=None, *, previous=False):
        target = next((p for p in layout if p.number == number), None)
        if not target:
            raise ValueError("Page is not in this profile")
        with Companion() as client:
            Bitfocus._press_navigation(client, layout, target, stopped, previous=previous)

    @staticmethod
    def _press_navigation(client, layout, target, stopped, *, previous):
        number = target.number
        pages = client.pages()
        _verify(pages, number, target.identity, target.name)
        destination = -1 if previous else number
        for page in layout:
            if not page.identity:
                continue
            for key, button in page.buttons.items():
                if button.destination != destination or (button.target_group or page.group) != target.group:
                    continue
                _verify(pages, page.number, page.identity, page.name)
                row, col = key.split(",")
                raw = client.export(page.number)["page"]["controls"][row][col]
                sets = action_sets(raw)
                down = sets["down"]
                if (
                    len(raw["steps"]) != 1
                    or len(down) != 1
                    or sets.get("up")
                    or down[0]["connectionId"] != "internal"
                    or down[0]["definitionId"] != "set_page"
                    or down[0].get("children")
                    or down[0]["options"]["page"] != option("back" if previous else number)
                    or down[0]["options"]["surfaceId"] != option(target.group)
                ):
                    raise ValueError("Navigation key changed in Companion")
                if stopped is None or not stopped.is_set():
                    _post(page.number, row, col, "press", {})
                return
        if previous:
            raise ValueError("Publish a new navigation page with a Back key for this surface")
        raise ValueError("Publish a navigation page for this layout first")


def navigation(pages: list[Page], name: str) -> Page:
    targets = [p for p in pages if p.identity and p.group and not p.name.startswith("GEX Navigation")]
    if not 1 <= len(targets) <= 32:
        raise ValueError("Select between one and 32 published surface pages")
    groups = list(dict.fromkeys(p.group for p in targets))
    # Additional rows can be invoked through the API even on a four-row deck.
    rows = max(4, math.ceil((len(targets) + len(groups)) / 8))
    result = Page(name, "Stream Deck XL" if rows == 4 else f"Companion · {rows}×8")
    for index, target in enumerate(targets):
        result.buttons[f"{index // 8},{index % 8}"] = Button(
            label=target.name.removeprefix("GEX ").replace("_", "\n"), size=24, color="#73d9ff", destination=target.number, target_group=target.group
        )
    for index, group in enumerate(groups, len(targets)):
        result.buttons[f"{index // 8},{index % 8}"] = Button(
            label="‹ BACK" if len(groups) == 1 else f"‹ BACK {index - len(targets) + 1}",
            size=22,
            color="#ffa94e",
            destination=-1,
            target_group=group,
        )
    return result


def osc_inputs(profile, mode: str, address: str) -> list:
    """Find the active OSC mapping, including the closest inherited mode."""
    from gremlin import shared_state
    from gremlin.input_types import InputType

    # A newly created profile may not have populated its inheritance tree yet.
    profile.mode_tree(as_tree=True)
    for name in [mode, *reversed(profile.get_mode_ancestors(mode))]:
        node = profile.getModeNode(shared_state.osc_tab_guid, name)
        if node:
            items = [
                item
                for item in node.config.get(InputType.OpenSoundControl, {}).values()
                if not item.is_telemetry and (item.message or "").casefold() == address.casefold()
            ]
            if items:
                return items
    return []


def create_osc_input(profile, mode: str, address: str, *, rotary: bool):
    from gremlin import shared_state
    from gremlin.ui.osc_device import OscInputItem

    node = profile.getModeNode(shared_state.osc_tab_guid, mode, autocreate=True)
    if not node:
        raise ValueError("Enable the GEX OSC device before adding a mapping.")
    item = OscInputItem(node)
    item.message = address
    item.autoRelease = rotary
    if rotary:
        item.autorelease_delay = 50
    node.addInputItem(item)
    from gremlin.event_handler import EventListener

    EventListener().profile_mappings_changed.emit()
    return item


def _add_device(combo, group, model, name):
    if model in PANELS or " · " in model:
        combo.addItem(name.strip() or model, (model, group))
        combo.setItemData(combo.count() - 1, model, QtCore.Qt.ItemDataRole.ToolTipRole)


class LoadPageDialog(QtWidgets.QDialog):
    """Choose a Companion page independently of the current profile's page list."""

    def __init__(self, pages: list[dict], devices, selected, parent=None):
        super().__init__(parent)
        from gremlin.ui.ui_common import QDataComboBox, QDataPushButton

        self.setWindowTitle("Load from Companion")
        self.resize(540, 440)
        layout = QtWidgets.QVBoxLayout(self)
        self.search = QtWidgets.QLineEdit()
        self.search.setPlaceholderText("Search by page name or number")
        layout.addWidget(self.search)
        self.listing = QtWidgets.QListWidget()
        layout.addWidget(self.listing)
        for number, page in enumerate(pages, 1):
            count = sum(len(row) for row in page.get("controls", {}).values())
            item = QtWidgets.QListWidgetItem(f"{number}   {page['name'] or '(untitled)'}    ({count} controls)")
            item.setData(QtCore.Qt.ItemDataRole.UserRole, (number, page["id"]))
            self.listing.addItem(item)
        self.panel = QDataComboBox()
        for group, model, name in devices:
            _add_device(self.panel, group, model, name)
        for model in PANELS:
            self.panel.addItem(f"{model} (layout only)", (model, ""))
        for i in range(self.panel.count()):
            model, group = self.panel.itemData(i)
            if model == selected[0] and (not selected[1] or selected[1] == group):
                self.panel.setCurrentIndex(i)
                break
        layout.addWidget(QtWidgets.QLabel("Target panel"))
        layout.addWidget(self.panel)
        layout.addWidget(QtWidgets.QLabel("Edit the selected page or load a separate copy into your profile."))
        self.edit_existing = False
        footer = QtWidgets.QHBoxLayout()
        layout.addLayout(footer)
        footer.addStretch()
        footer.addWidget(QDataPushButton("Cancel", clicked=self.reject))
        self.load_button = QDataPushButton("Load copy", clicked=self.accept)
        footer.addWidget(self.load_button)
        self.edit_button = QDataPushButton("Edit existing page", clicked=self._edit_existing)
        self.edit_button.setDefault(True)
        footer.addWidget(self.edit_button)
        self.search.textChanged.connect(self._filter)
        self.listing.itemDoubleClicked.connect(lambda _: self._edit_existing())
        self._filter("")

    def _edit_existing(self):
        self.edit_existing = True
        self.accept()

    def _filter(self, text):
        first = -1
        for index in range(self.listing.count()):
            item = self.listing.item(index)
            visible = text.casefold() in item.text().casefold()
            item.setHidden(not visible)
            if visible and first < 0:
                first = index
        self.listing.setCurrentRow(first)
        self.load_button.setEnabled(first >= 0)
        self.edit_button.setEnabled(first >= 0)


class DeviceSettings(QtWidgets.QDialog):
    """Manage local Companion credentials, device names and display preferences."""

    def __init__(self, editor):
        super().__init__(editor)
        from gremlin.ui.ui_common import QDataPushButton

        self.editor = editor
        self.records = []
        self.setWindowTitle("Bitfocus devices and settings")
        self.resize(820, 470)
        outer = QtWidgets.QVBoxLayout(self)
        auth = QtWidgets.QHBoxLayout()
        outer.addLayout(auth)
        auth.addWidget(QtWidgets.QLabel("REST API token"))
        self.token = QtWidgets.QLineEdit()
        self.token.setEchoMode(QtWidgets.QLineEdit.EchoMode.Password)
        self.token.setPlaceholderText("Optional for page editing. Required for Companion Library.")
        auth.addWidget(self.token, 1)
        self.token_status = QtWidgets.QLabel()
        auth.addWidget(self.token_status)
        self.save_token = QDataPushButton("Save token", clicked=lambda: self._run(self._save_token))
        self.save_token.setToolTip("Save for this Windows user in Windows Credential Manager")
        self.forget_token = QDataPushButton("Forget token", clicked=lambda: self._run(self._forget_token))
        self.forget_token.setToolTip("Remove the saved Companion token from Windows Credential Manager")
        auth.addWidget(self.save_token)
        auth.addWidget(self.forget_token)
        self.token.textChanged.connect(self._token_changed)
        self._load_token()
        bar = QtWidgets.QHBoxLayout()
        bar.addWidget(QtWidgets.QLabel("Button panels"))
        bar.addStretch()
        bar.addWidget(QDataPushButton("Refresh", clicked=self._discover))
        outer.addLayout(bar)
        self.table = QtWidgets.QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels(["Status", "Panel model", "Companion name", "Alias"])
        self.table.verticalHeader().hide()
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(QtWidgets.QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(0, QtWidgets.QHeaderView.ResizeMode.ResizeToContents)
        outer.addWidget(self.table, 1)
        self.status = QtWidgets.QLabel()
        self.status.setWordWrap(True)
        self.status.setTextFormat(QtCore.Qt.TextFormat.PlainText)
        outer.addWidget(self.status)
        outer.addWidget(QtWidgets.QLabel("Aliases are unique on this PC. Leave an alias blank to use the Companion name."))
        spacing = QtWidgets.QHBoxLayout()
        spacing.addWidget(QtWidgets.QLabel("Display model"))
        self.models = QtWidgets.QComboBox()
        spacing.addWidget(self.models)
        spacing.addWidget(QDataPushButton("Key spacing…", clicked=lambda: editor._edit_spacing(self.models.currentText())))
        spacing.addStretch()
        outer.addLayout(spacing)
        from gremlin.bitfocus_banner import banner_enabled, set_banner_enabled

        self.banner = QtWidgets.QCheckBox("Made with GEX on startup")
        self.banner.setToolTip("Show the animated banner on connected Companion displays when GEX opens.")
        self.banner.setChecked(banner_enabled())
        self.banner.clicked.connect(set_banner_enabled)
        outer.addWidget(self.banner)
        profile = QtWidgets.QGroupBox("Current profile")
        self.profile_layout = QtWidgets.QVBoxLayout(profile)
        outer.addWidget(profile)
        startup = QtWidgets.QHBoxLayout()
        self.profile_layout.addLayout(startup)
        self.startup_group = QtWidgets.QComboBox()
        self.startup_page = QtWidgets.QComboBox()
        startup.addWidget(QtWidgets.QLabel("Device"))
        startup.addWidget(self.startup_group, 1)
        startup.addWidget(QtWidgets.QLabel("Startup page"))
        startup.addWidget(self.startup_page, 1)
        self.startup_group.currentIndexChanged.connect(self._startup_options)
        self.startup_page.currentIndexChanged.connect(self._set_startup)
        actions = QtWidgets.QDialogButtonBox()
        actions.addButton("Save aliases", QtWidgets.QDialogButtonBox.ButtonRole.AcceptRole)
        actions.addButton(QtWidgets.QDialogButtonBox.StandardButton.Close)
        actions.accepted.connect(lambda: self._run(self._save))
        actions.rejected.connect(self.reject)
        outer.addWidget(actions)

    def _run(self, fn):
        try:
            fn()
        except Exception as exc:
            from gremlin.ui.ui_common import MessageBoxWarning

            MessageBoxWarning(title="Bitfocus settings", prompt=str(exc), parent=self)

    def discover(self, client):
        self.records = surfaces(client, details=True)
        return _device_labels(self.records, device_aliases())

    def prepare(self):
        self._populate(device_aliases())
        self.models.setCurrentText(self.editor.devices.currentData()[0])
        self._discover()

    def _discover(self):
        pending = self._entries()
        try:
            with self.editor._client() as client:
                self.discover(client)
        except Exception as error:
            self.status.setText(f"Refresh failed. Showing the last known devices. {error}")
            return
        self._populate(pending)

    def _populate(self, saved):
        current = self.models.currentText()
        self.models.clear()
        self.models.addItems(list(dict.fromkeys([*PANELS, *(model for _, model, _, _ in self.records)])))
        if current:
            self.models.setCurrentText(current)
        devices = {uid: (model, name, group) for group, model, name, uid in self.records}
        rows = list(devices.items())
        rows.extend((uid, (data[1], data[2], data[3] if len(data) == 4 else ""))
                    for uid, data in saved.items() if uid not in devices and data[0].strip())
        self.table.setRowCount(len(rows))
        for row, (uid, (model, label, group)) in enumerate(rows):
            for col, text in enumerate(("Connected" if uid in devices else "Offline", model, label)):
                item = QtWidgets.QTableWidgetItem(text)
                item.setFlags(item.flags() & ~QtCore.Qt.ItemFlag.ItemIsEditable)
                item.setToolTip(uid)
                self.table.setItem(row, col, item)
            field = QtWidgets.QLineEdit(saved.get(uid, ("",))[0])
            field.setPlaceholderText("Optional alias")
            field.setProperty("surface_id", uid)
            field.setProperty("surface_group", group)
            self.table.setCellWidget(row, 3, field)
        names = {}
        for group, model, label in _device_labels(self.records, saved) + _offline_devices(self.records, saved):
            names.setdefault(group, []).append(label or model)
        current_group = self.startup_group.currentData() or self.editor.draft.group
        with QtCore.QSignalBlocker(self.startup_group):
            self.startup_group.clear()
            for page in self.editor.manager.pages:
                if page.group and page.identity and self.startup_group.findData(page.group) < 0:
                    self.startup_group.addItem(" / ".join(names.get(page.group, [page.group])), page.group)
            self.startup_group.setCurrentIndex(max(0, self.startup_group.findData(current_group)))
        self._startup_options()
        self.status.setText(f"{len(devices)} connected. Hover over a device to see its Companion ID.")

    def _startup_options(self):
        group = self.startup_group.currentData()
        manager = self.editor.manager
        with QtCore.QSignalBlocker(self.startup_page):
            self.startup_page.clear()
            self.startup_page.addItem("Keep current page", "")
            for page in manager.pages:
                if group and page.group == group and page.identity:
                    self.startup_page.addItem(page.name, page.identity)
            self.startup_page.setCurrentIndex(max(0, self.startup_page.findData(manager.startup_pages.get(group, ""))))
            self.startup_page.setEnabled(bool(group))

    def _set_startup(self):
        group = self.startup_group.currentData()
        selected = self.editor.manager.startup_pages
        if identity := self.startup_page.currentData():
            selected[group] = identity
        else:
            selected.pop(group, None)
        self.editor.note.setText("Save the GEX profile to keep the startup page setting.")

    def _entries(self):
        entries = {}
        for row in range(self.table.rowCount()):
            field = self.table.cellWidget(row, 3)
            entries[field.property("surface_id")] = (field.text(), self.table.item(row, 1).text(), self.table.item(row, 2).text(), field.property("surface_group"))
        return entries

    def _save(self):
        _save_aliases(self._entries())
        self.accept()

    def _load_token(self):
        saved = saved_companion_token()
        self.token.setText(saved or os.environ.get("GEX_COMPANION_TOKEN", "").strip())
        self.forget_token.setEnabled(bool(saved))
        self.save_token.setEnabled(bool(self.token.text()) and not saved)
        self.token_status.setText("Saved in Windows" if saved else "Environment" if self.token.text() else "")

    def _token_changed(self, value: str):
        self.save_token.setEnabled(bool(value.strip()))
        self.token_status.setText("Session only" if value.strip() else "")

    def _save_token(self):
        value = self.token.text().strip()
        if value:
            save_companion_token(value)
            self._load_token()

    def _forget_token(self):
        save_companion_token("")
        self._load_token()


class Designer(QtWidgets.QDialog):
    """Edit profile drafts or a selected live Companion page."""

    def __init__(self, manager: Bitfocus, parent=None):
        super().__init__(parent)
        from gremlin.ui.ui_common import Buttons, Color, Icons, QDataComboBox, QDataPushButton

        self.manager = manager
        self.setWindowTitle("Bitfocus Companion  •  Page designer")
        self.resize(1110, 700)
        self.button = QDataPushButton
        self.loading = False
        self.key = None
        self.draft = None
        outer = QtWidgets.QVBoxLayout(self)
        self.settings = DeviceSettings(self)
        toolbar = QtWidgets.QHBoxLayout()
        outer.addLayout(toolbar)
        self._live_pages = []
        self.pages = QDataComboBox()
        self.pages.setPlaceholderText("Select a page or draft")
        self.pages.currentIndexChanged.connect(self._select_page)
        self.pages.activated.connect(self._reselect_page)
        page_label = QtWidgets.QLabel("Page")
        page_label.setBuddy(self.pages)
        toolbar.addWidget(page_label)
        toolbar.addWidget(self.pages, 1)
        toolbar.addWidget(QDataPushButton("New", clicked=lambda: self._discard_edits() and self._new()))
        toolbar.addWidget(QDataPushButton("Refresh", clicked=lambda: self._run(self._connect)))
        toolbar.addWidget(QDataPushButton("Browse...", clicked=lambda: self._run(self._load_companion)))
        toolbar.addWidget(QDataPushButton("Import…", clicked=lambda: self._run(self._import_panels)))
        toolbar.addWidget(QDataPushButton("Export…", clicked=lambda: self._run(self._export_panels)))
        self.connected_surfaces = []
        self.offline_surfaces = _offline_devices([], device_aliases())
        self.devices = QDataComboBox()
        for model in PANELS:
            self.devices.addItem(f"{model} (layout only)", (model, ""))
        device_row = QtWidgets.QHBoxLayout()
        outer.addLayout(device_row)
        device_label = QtWidgets.QLabel("Device")
        device_label.setBuddy(self.devices)
        device_row.addWidget(device_label)
        device_row.addWidget(self.devices, 1)
        self.connections = QDataComboBox()
        device_row.addWidget(QtWidgets.QLabel("OSC connection"))
        device_row.addWidget(self.connections, 1)
        device_row.addWidget(QDataPushButton("Devices && settings…", clicked=self._device_settings))
        module_row = QtWidgets.QHBoxLayout()
        self.settings.profile_layout.addLayout(module_row)
        module_row.addWidget(QtWidgets.QLabel("Profile backing module"))
        self.module_file = QtWidgets.QLineEdit(manager.module_path)
        self.module_file.setReadOnly(True)
        self.module_file.setPlaceholderText("Optional Python file for key feedback")
        module_row.addWidget(self.module_file, 1)
        module_row.addWidget(QDataPushButton("Browse…", clicked=lambda: self._run(self._choose_module)))
        module_row.addWidget(QDataPushButton("Detach", clicked=lambda: self._set_module("", [])))
        self.module_status = QtWidgets.QLabel()
        module_row.addWidget(self.module_status)
        try:
            self.callback_names = list(bitfocus_module.load(manager.module_path, inspect_only=True))
        except Exception as error:
            self.callback_names = []
            self.module_status.setText("Review module")
            self.module_status.setToolTip(str(error))
        body = QtWidgets.QHBoxLayout()
        outer.addLayout(body, 1)
        left = QtWidgets.QVBoxLayout()
        body.addLayout(left, 1)
        self.name = QtWidgets.QLineEdit()
        self.name.setPlaceholderText("Page name")
        left.addWidget(self.name)
        selection = QtWidgets.QHBoxLayout()
        selection.addWidget(QtWidgets.QLabel("OSC selection"))
        self.osc_selection = QtWidgets.QLineEdit()
        self.osc_selection.setReadOnly(True)
        selection.addWidget(self.osc_selection, 1)
        self.copy_osc = Buttons.getCopyWidget("Copy OSC selection command to clipboard")
        self.copy_osc.clicked.connect(self._copy_osc)
        selection.addWidget(self.copy_osc)
        left.addLayout(selection)
        keys_area = QtWidgets.QScrollArea()
        keys_area.setWidgetResizable(True)
        keys_area.setFrameShape(QtWidgets.QFrame.Shape.NoFrame)
        keys_grid = QtWidgets.QWidget()
        self._copied_button = None
        self._copied_image = ""
        self.image_tools = {}
        for standard, callback in (
            (QtGui.QKeySequence.StandardKey.Copy, self._copy_key),
            (QtGui.QKeySequence.StandardKey.Paste, self._paste_key),
        ):
            shortcut = QtGui.QShortcut(standard, keys_grid)
            shortcut.setContext(QtCore.Qt.ShortcutContext.WidgetWithChildrenShortcut)
            shortcut.activated.connect(callback)
        self.grid = QtWidgets.QGridLayout(keys_grid)
        self.grid.setAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
        # One outline spans the entire control, including gaps between tiles.
        self.selection_frame = QtWidgets.QFrame(keys_grid)
        self.selection_frame.setAttribute(QtCore.Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.selection_frame.setStyleSheet(
            f"background: transparent; border: 3px solid {Color().greenColor()}; border-radius: 10px;"
        )
        self._drag_start = None
        self._drop_target = None
        self._drop_frame = QtWidgets.QFrame(keys_grid)
        self._drop_frame.setAttribute(QtCore.Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self._drop_frame.setStyleSheet(f"background: transparent; border: 3px dashed {Color().greenColor()}; border-radius: 10px;")
        self._drop_frame.hide()
        keys_area.setWidget(keys_grid)
        left.addWidget(keys_area, 1)
        key_tools = QtWidgets.QHBoxLayout()
        self.copy_key = QDataPushButton(
            "Copy key", icon=Icons.copyIcon(), clicked=self._copy_key, tooltip="Copy the selected control (Ctrl+C in the grid)."
        )
        self.paste_key = QDataPushButton(
            "Paste key", icon=Icons.pasteIcon(), clicked=self._paste_key, tooltip="Paste at the selected key (Ctrl+V in the grid)."
        )
        self.paste_key.setEnabled(False)
        key_tools.addWidget(self.copy_key)
        key_tools.addWidget(self.paste_key)
        self.clear_key = QDataPushButton(
            "Clear key", icon=Icons.trashIcon(), clicked=self._clear, tooltip="Remove the selected button or dial and all its tiles from the draft."
        )
        key_tools.addWidget(self.clear_key)
        key_tools.addStretch()
        left.addLayout(key_tools)
        self.note = QtWidgets.QLabel()
        self.note.setWordWrap(True)
        left.addWidget(self.note)
        self.backups = Path(QtCore.QStandardPaths.writableLocation(QtCore.QStandardPaths.StandardLocation.AppLocalDataLocation)) / "Companion" / "Backups"
        self.preview = QtWidgets.QCheckBox("Preview pressed / maximum")
        self.preview.toggled.connect(self._draw)
        left.addWidget(self.preview)
        self.mirror_dials = QtWidgets.QCheckBox("Show dial labels on adjacent touch keys")
        self.mirror_dials.setToolTip(
            "The stock Live driver uses the side strips as faders. Use columns 1 and 6 for short labels or leave them blank to use the dial names."
        )
        self.mirror_dials.clicked.connect(self._mirror_changed)
        left.addWidget(self.mirror_dials)
        self.sample = QDataComboBox()
        self.sample.setEditable(True)
        self.sample.addItems(["", "deployed", "deploying", "retracting", "retracted", "on", "off", "warning", "fault", "unknown"])
        self.sample.lineEdit().setPlaceholderText("Preview a state or numeric value")
        self.sample.currentTextChanged.connect(self._draw)
        left.addWidget(self.sample)
        images = QtWidgets.QHBoxLayout()
        images.addWidget(QDataPushButton("Set image for preview state...", clicked=lambda: self._run(self._state_image)))
        images.addWidget(QDataPushButton("Clear state image", clicked=lambda: self._run(lambda: self._state_image(True))))
        self._add_image_tools(images, "state", "preview state")
        left.addLayout(images)
        inspector = QtWidgets.QWidget()
        form = QtWidgets.QFormLayout(inspector)
        scroll = QtWidgets.QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setMinimumWidth(380)
        scroll.setWidget(inspector)
        body.addWidget(scroll)
        self.fields = {}
        self.action_buttons = {}
        self.heading = QtWidgets.QLabel()
        self.heading.setTextFormat(QtCore.Qt.TextFormat.PlainText)
        form.addRow(self.heading)
        for key, caption in (
            ("mode", "Display"),
            ("label", "Label"),
            ("position", "Position"),
            ("size", "Font size"),
            ("color", "Color"),
            ("image", "Released"),
            ("active", "Pressed"),
            ("span", "Keys across"),
            ("rows", "Keys down"),
            ("low", "Minimum"),
            ("high", "Maximum"),
            ("command", "Press / release"),
            ("feedback", "Feedback"),
            ("argument", "Argument index"),
            ("decimals", "Decimal places"),
            ("left", "Rotate left"),
            ("right", "Rotate right"),
            ("destination", "Go to page"),
        ):
            if key in ("mode", "position"):
                field_widget = QDataComboBox()
                field_widget.addItems(
                    ["Button", "Readout", *SEGMENTS, "Gauge", "Fader", "Ring", "Bar", "Annunciator"]
                    if key == "mode"
                    else ["top left", "top", "top right", "left", "center", "right", "bottom left", "bottom", "bottom right"]
                )
                field_widget.currentIndexChanged.connect(self._changed)
            elif key in ("span", "rows", "size", "destination", "low", "high", "argument", "decimals"):
                field_widget = QtWidgets.QDoubleSpinBox() if key in ("low", "high") else QtWidgets.QSpinBox()
                field_widget.setRange(
                    *{"span": (1, 64), "rows": (1, 64), "size": (1, 144), "destination": (-1, 9999), "argument": (0, 255), "decimals": (-1, 6)}.get(
                        key, (-1e9, 1e9)
                    )
                )
                if key == "destination":
                    field_widget.setSpecialValueText("Back")
                    field_widget.setToolTip("0 disables navigation. Back returns to the previously viewed page.")
                if key == "decimals":
                    field_widget.setSpecialValueText("Auto")
                field_widget.valueChanged.connect(self._changed)
            else:
                field_widget = QtWidgets.QLineEdit()
                field_widget.textChanged.connect(self._changed)
            self.fields[key] = field_widget
            line = QtWidgets.QHBoxLayout()
            line.addWidget(field_widget)
            if key in ("image", "active", "color"):
                line.addWidget(QDataPushButton(icon=Icons.folderIcon(), tooltip="Browse for artwork", clicked=lambda checked=False, k=key: self._browse(k)))
            if key in ("image", "active"):
                line.addWidget(QDataPushButton("Library", clicked=lambda checked=False, k=key: self._run(lambda: self._library(k))))
                self._add_image_tools(line, key, caption.lower())
            if key in ("command", "left", "right"):
                field_widget.setPlaceholderText("/osc/address")
                action = QDataPushButton("Mappings…", clicked=lambda checked=False, k=key: self._run(lambda: self._actions(k)))
                self.action_buttons[key] = action
                line.addWidget(action)
                field_widget.textChanged.connect(lambda text, k=key: self._update_action_button(k))
                field_widget.editingFinished.connect(lambda k=key: self._finish_address_edit(k))
                self._update_action_button(key)
            if key == "feedback":
                line.addWidget(QDataPushButton("Telemetry...", clicked=lambda: self._run(self._choose_telemetry)))
            if key == "destination":
                for kind, title in (("page", "Page…"), ("back", "Back"), ("index", "Index")):
                    line.addWidget(QDataPushButton(title, clicked=lambda checked=False, k=kind: self._run(lambda: self._quick_nav(k))))
            form.addRow(caption, line)
            if key == "feedback":
                self.callback_box = QtWidgets.QComboBox()
                self.callback_box.setToolTip(
                    "Transform the selected feedback argument before displaying it. Choose a Python file under Profile backing module to add callbacks."
                )
                self.callback_box.currentIndexChanged.connect(self._changed)
                form.addRow("Update callback", self.callback_box)
        self.fields["label"].setPlaceholderText("ALT {value} ft")
        self.fields["mode"].setToolTip("Try a 2 × 2 gauge, a 1 × 3 vertical fader, or a 4 × 1 segmented readout.")
        self.fields["feedback"].setPlaceholderText("/telemetry/field or /osc/path")
        form.addRow(QDataPushButton("Suggest two-way OSC", clicked=self._suggest))
        help_text = QtWidgets.QLabel(
            "Choose the top-left key and extend across or down into empty keys. Bind Feedback to telemetry. "
            "Use {value} for the live reading. Faders run vertically unless wider than tall."
        )
        help_text.setWordWrap(True)
        form.addRow(help_text)
        footer = QtWidgets.QHBoxLayout()
        outer.addLayout(footer)
        self.save_device = QDataPushButton("Save to device", icon=Icons.saveIcon(), clicked=lambda: self._run(self._save_to_device))
        self.save_shortcut = QtGui.QShortcut(QtGui.QKeySequence.StandardKey.Save, self)
        self.save_shortcut.activated.connect(self.save_device.click)
        footer.addWidget(self.save_device)
        self.publish_copy = QDataPushButton("Publish as copy", clicked=lambda: self._run(self._publish))
        self.publish_copy.setToolTip("Give the copy a unique name to publish it as a separate Companion page.")
        footer.addWidget(self.publish_copy)
        for title, callback in (
            ("Save draft", self._save),
            ("Publish navigation", self._navigation),
            ("Show on device", self._show),
        ):
            footer.addWidget(QDataPushButton(title, clicked=lambda checked=False, fn=callback: self._run(fn)))
        self.remove_page = QDataPushButton("Remove from profile", clicked=self._remove_page)
        self.remove_page.setToolTip("Remove the local layout and its feedback bindings. Keep the page in Companion.")
        footer.addWidget(self.remove_page)
        footer.addStretch()
        footer.addWidget(QDataPushButton("Close", clicked=self.close))
        self._refresh()
        if manager.pages:
            self._load(0)
        else:
            self._new()

    def _run(self, fn):
        try:
            fn()
        except Exception as exc:
            from gremlin.ui.ui_common import MessageBoxWarning

            MessageBoxWarning(title="Companion", prompt=str(exc), parent=self)

    def _refresh(self):
        # Live rows use stable Companion IDs. Local rows use profile indices
        # because multiple unpublished drafts can have the same name.
        live_ids = {page["id"] for page in self._live_pages}
        with QtCore.QSignalBlocker(self.pages):
            self.pages.clear()
            for number, page in enumerate(self._live_pages, 1):
                self.pages.addItem(f"{number}  ·  {page['name'] or '(untitled)'}", page["id"])
            for index, page in enumerate(self.manager.pages):
                if page.identity and page.identity in live_ids:
                    continue
                label = f"Profile {page.number}" if page.identity else "Draft"
                self.pages.addItem(f"{label}  ·  {page.name}", index)
            self._sync_page_selection()

    def _choose_panels(self, pages, module, current=None):
        importing = current is None
        verb = "Import" if importing else "Export"
        dialog = QtWidgets.QDialog(self)
        dialog.setWindowTitle(f"{verb} Bitfocus panels")
        dialog.resize(760 if importing else 540, 350)
        layout = QtWidgets.QVBoxLayout(dialog)
        layout.addWidget(QtWidgets.QLabel(
            "Choose a local device for each panel. Imported panels are saved as drafts."
            if importing else "Select panels to share, including their artwork and button settings."
        ))
        choices = QtWidgets.QTreeWidget()
        choices.setRootIsDecorated(False)
        choices.setHeaderLabels(["Panel", "Source layout", "Local device"] if importing else ["Panel", "Device"])
        choices.header().setSectionResizeMode(0, QtWidgets.QHeaderView.ResizeMode.Stretch)
        choices.header().setSectionResizeMode(1, QtWidgets.QHeaderView.ResizeMode.ResizeToContents)
        if importing:
            choices.header().setSectionResizeMode(2, QtWidgets.QHeaderView.ResizeMode.Stretch)
        layout.addWidget(choices)
        checked = QtCore.Qt.CheckState.Checked
        unchecked = QtCore.Qt.CheckState.Unchecked
        targets = {}
        if importing and self.connected_surfaces:
            layout.addWidget(QtWidgets.QLabel("Unmatched panels are unchecked. Select one to edit it offline."))
        for i, page in enumerate(pages):
            prefix = "Current" if i == current else page.number or "Draft"
            title = page.name if importing else f"{prefix}  ·  {page.name}"
            device = page.panel if importing else self._device_name(page)
            item = QtWidgets.QTreeWidgetItem(choices, [title, device])
            item.setToolTip(0, title)
            active = importing or i == current
            if importing:
                combo = QtWidgets.QComboBox()
                combo.setAccessibleName(f"Local device for {page.name}")
                for group, model, name in self.connected_surfaces:
                    if panel_fits(page, model):
                        _add_device(combo, group, model, name)
                if combo.count():
                    preferred = self.devices.currentData()
                    combo.setCurrentIndex(min(range(combo.count()), key=lambda n: (
                        combo.itemData(n)[0] != page.panel, combo.itemData(n) != preferred
                    )))
                elif self.connected_surfaces:
                    active = False
                offline = "Layout only (offline)" if active else "No compatible device connected"
                combo.addItem(offline, (page.panel, ""))
                combo.setEnabled(combo.count() > 1)
                item.setSizeHint(2, combo.sizeHint())
                choices.setItemWidget(item, 2, combo)
                targets[i] = combo
            item.setCheckState(0, checked if active else unchecked)
        if current is not None:
            choices.scrollToItem(choices.topLevelItem(current))
        if module:
            note = QtWidgets.QLabel(
                "Includes Python code. Review and approve the module locally before use."
                if importing
                else f"The package will include the Python source from {module}"
            )
            note.setTextFormat(QtCore.Qt.TextFormat.PlainText)
            note.setWordWrap(True)
            layout.addWidget(note)
        if any(b.destination > 0 for p in pages for b in p.buttons.values()):
            layout.addWidget(QtWidgets.QLabel("Page links use Companion page numbers. Check destinations before publishing."))
        box = QtWidgets.QDialogButtonBox
        actions = box(box.StandardButton.Ok | box.StandardButton.Cancel)
        ok = actions.button(box.StandardButton.Ok)
        ok.setText(verb)

        def select_all(state):
            for i in range(choices.topLevelItemCount()):
                choices.topLevelItem(i).setCheckState(0, state)

        for title, state in (("Select all", checked), ("Clear", unchecked)):
            actions.addButton(title, box.ButtonRole.ActionRole).clicked.connect(lambda _, v=state: select_all(v))

        def selected():
            return [i for i in range(len(pages)) if choices.topLevelItem(i).checkState(0) == checked]

        ok.setEnabled(bool(selected()))
        choices.itemChanged.connect(lambda: ok.setEnabled(bool(selected())))
        actions.accepted.connect(dialog.accept)
        actions.rejected.connect(dialog.reject)
        layout.addWidget(actions)
        try:
            if not dialog.exec():
                return []
            result = []
            for i in selected():
                page = pages[i]
                if importing:
                    model, group = targets[i].currentData()
                    page = replace(page, panel=model, group=group)
                result.append(page)
            return result
        finally:
            dialog.deleteLater()

    def _export_panels(self):
        pages = list(self.manager.pages)
        current = self.index
        draft = replace(self.draft, name=self.name.text().strip())
        if current >= 0:
            pages[current] = draft
        else:
            current = len(pages)
            pages.append(draft)
        selected = self._choose_panels(pages, self.manager.module_path, current)
        if not selected:
            return
        dialog = QtWidgets.QFileDialog(self, "Export Bitfocus panels", "", bitfocus_package.FILTER)
        dialog.setAcceptMode(QtWidgets.QFileDialog.AcceptMode.AcceptSave)
        dialog.setDefaultSuffix(bitfocus_package.SUFFIX[1:])
        dialog.selectFile("Panels" + bitfocus_package.SUFFIX)
        try:
            if not dialog.exec():
                return
            path = dialog.selectedFiles()[0]
        finally:
            dialog.deleteLater()
        bitfocus_package.export_package(selected, path, self.manager.module_path)
        self.note.setText(f"Exported {len(selected)} panel(s) to {path}")

    def _import_panels(self):
        root = Path(__file__).resolve().parents[1]
        examples = root / "examples" / "plugins" / "starcitizen"
        if not examples.is_dir():
            examples = root / "plugins" / "starcitizen" / "panels"
        path, _ = QtWidgets.QFileDialog.getOpenFileName(self, "Import Bitfocus panels", str(examples), bitfocus_package.FILTER)
        if not path:
            return
        pages, files = bitfocus_package.read_package(path)
        selected = self._choose_panels(pages, bitfocus_package.MODULE in files)
        if not selected or not self._discard_edits():
            return
        root = Path(QtCore.QStandardPaths.writableLocation(QtCore.QStandardPaths.StandardLocation.AppLocalDataLocation))
        drafts, module = bitfocus_package.install(selected, files, root / "Companion", self.manager.module_path)
        names = {p.name.casefold() for p in self.manager.pages}
        for draft in drafts:
            base = draft.name
            suffix = 2
            while draft.name.casefold() in names:
                draft.name = f"{base} ({suffix})"
                suffix += 1
            names.add(draft.name.casefold())
        first = len(self.manager.pages)
        self.manager.pages.extend(drafts)
        message = f"Imported {len(drafts)} draft(s). Check surfaces, connections and page links. Save the GEX profile to keep them."
        if module != self.manager.module_path:
            self._set_module(module, [])
            self.module_status.setText("Review module")
            message += " Review backing.py and use Browse to approve it."
        self._refresh()
        self._load(first)
        self.note.setText(message)

    def _confirm(self, title, prompt):
        from gremlin.ui.ui_common import ConfirmBox

        return ConfirmBox(title=title, prompt=prompt, parent=self, default_no=True)

    def _choose_module(self):
        path, _ = QtWidgets.QFileDialog.getOpenFileName(self, "Choose a Bitfocus backing module", self.manager.module_path, "Python (*.py)")
        if not path:
            return
        if self._confirm(
            "Trust Bitfocus backing module?",
            f"{path}\n\nThis file runs as Python code when the profile starts. Only approve code you trust.",
        ):
            self._set_module(*bitfocus_module.approve(path))

    def _set_module(self, path, names):
        self.manager.module_path = path
        self.module_file.setText(path)
        self.module_status.clear()
        self.module_status.setToolTip("")
        self.callback_names = names
        self._refresh_callbacks()
        self.note.setText("Save the GEX profile to keep the module selection. Check each key’s Update callback.")

    def _refresh_callbacks(self):
        name = self.draft.buttons.get(self.key, Button()).callback
        with QtCore.QSignalBlocker(self.callback_box):
            self.callback_box.clear()
            self.callback_box.addItem("Direct feedback", "")
            for callback in self.callback_names:
                self.callback_box.addItem(callback, callback)
            if name and name not in self.callback_names:
                self.callback_box.addItem(f"Unavailable · {name}", name)
            self.callback_box.setCurrentIndex(self.callback_box.findData(name))

    def _device_settings(self):
        self.settings.prepare()
        if self.settings.exec():
            # Apply a local rename even when the subsequent server refresh fails.
            self._populate_devices(_device_labels(self.settings.records, device_aliases()), None)
            self._select_device()
        self.discover_pages()

    def _client(self):
        client = Companion()
        client.token = self.settings.token.text().strip()
        return client

    def discover_pages(self):
        try:
            self._connect()
        except Exception as exc:
            self.note.setText(f"Companion unavailable. Use Refresh to retry. {exc}")

    def _set_live_pages(self, pages):
        self._live_pages = list(pages)
        self._refresh()

    def _sync_page_selection(self):
        row = -1
        if self.draft is not None:
            if self.draft.identity:
                row = self.pages.findData(self.draft.identity)
            if row < 0 and self.index >= 0:
                row = self.pages.findData(self.index)
        with QtCore.QSignalBlocker(self.pages):
            self.pages.setCurrentIndex(row)

    def _discard_edits(self):
        if self.draft == self.baseline and self.name.text() == self.baseline.name:
            return True
        return self._confirm("Unsaved changes", "Discard the unsaved edits to this page?")

    def _reselect_page(self, index):
        # Discovery can merge the open local page with a live row without
        # changing its selection. Selecting that row again opens it in place.
        if self.source is None and index == self.pages.currentIndex() and 0 <= index < len(self._live_pages):
            self._select_page(index)

    def _select_page(self, index):
        if index < 0:
            return
        try:
            if not self._discard_edits():
                return
            identity = self.pages.itemData(index)
            if isinstance(identity, int):
                self._load(identity)
                return
            panel, group = self.devices.currentData()
            self.pages.setEnabled(False)
            with self._client() as client:
                data = client.export(index + 1)
            if data["page"]["id"] != identity:
                raise ValueError("Companion page order changed. Refresh the page list and try again.")
            root = Path(QtCore.QStandardPaths.writableLocation(QtCore.QStandardPaths.StandardLocation.AppLocalDataLocation))
            self._open_existing(index + 1, data, panel, group, root)
        except Exception as exc:
            from gremlin.ui.ui_common import MessageBoxWarning

            MessageBoxWarning(title="Companion", prompt=str(exc), parent=self)
        finally:
            self.pages.setEnabled(True)
            self._sync_page_selection()

    def _connect(self):
        try:
            with self._client() as client:
                version = client.version()
                self._set_live_pages(client.pages())
                devices = self.settings.discover(client)
                connections = client.connections()
        except OSError:
            # Stale live rows would hide their offline profile copies.
            self._set_live_pages([])
            raise
        self._populate_devices(devices, connections)
        self._select_device()
        api = "REST v2" if client.token else "local admin"
        self.note.setText(f"Companion {version} connected via {api}. {len(devices)} surfaces online. Select a numbered page to edit it in place.")

    def _populate_devices(self, devices, connections):
        self.connected_surfaces = list(devices)
        self.offline_surfaces = _offline_devices(self.settings.records, device_aliases())
        while self.devices.count() > len(PANELS):
            self.devices.removeItem(self.devices.count() - 1)
        for group, model, name in self.connected_surfaces:
            _add_device(self.devices, group, model, name)
        if self.key is not None:
            self._update_heading()
        if connections is not None:
            self.connections.clear()
            for cid, data in connections.items():
                if data["moduleId"] == "generic-osc" and data["enabled"]:
                    self.connections.addItem(data["label"], cid)
        self._refresh_osc_selection()

    def _device_name(self, page):
        return next((name for group, model, name in self.connected_surfaces + self.offline_surfaces
                     if group == page.group and model == page.panel and name), page.panel)

    def _update_heading(self):
        self.heading.setText(f"{self._device_name(self.draft)}   /   Key {self.key}")

    def _select_device(self):
        for i in reversed(range(self.devices.count())):
            panel, group = self.devices.itemData(i)
            if panel == self.draft.panel and self.draft.group == group:
                self.devices.setCurrentIndex(i)
                break
        else:
            self.devices.addItem(f"{self._device_name(self.draft)} (offline)", (self.draft.panel, self.draft.group))
            self.devices.setCurrentIndex(self.devices.count() - 1)
        i = self.connections.findData(self.draft.connection)
        if i >= 0:
            self.connections.setCurrentIndex(i)

    def _new(self):
        panel, group = self.devices.currentData()
        self._edit(Page("GEX New page", panel, group), -1)

    def _load_companion(self):
        if not self._discard_edits():
            return
        with self._client() as client:
            pages = client.pages()
            self._set_live_pages(pages)
            if not pages:
                raise ValueError("Companion has no pages to load.")
            devices = self.settings.discover(client)
            connections = client.connections()
            dialog = LoadPageDialog(pages, devices, self.devices.currentData(), self)
            try:
                if not dialog.exec() or not dialog.listing.currentItem():
                    return
                number, identity = dialog.listing.currentItem().data(QtCore.Qt.ItemDataRole.UserRole)
                panel, group = dialog.panel.currentData()
                existing = dialog.edit_existing
            finally:
                dialog.deleteLater()
            data = client.export(number)
        if data["page"]["id"] != identity:
            raise ValueError("The page order changed in Companion. Select the page again.")
        root = Path(QtCore.QStandardPaths.writableLocation(QtCore.QStandardPaths.StandardLocation.AppLocalDataLocation))
        if existing:
            self._populate_devices(devices, connections)
            self._open_existing(number, data, panel, group, root)
            return
        draft = Page.capture(data, panel, group, root / "Companion")
        names = {p["name"] for p in pages} | {p.name for p in self.manager.pages}
        base = draft.name
        revision = 2
        while draft.name in names:
            draft.name = f"{base} ({revision})"
            revision += 1
        self._populate_devices(devices, connections)
        self._edit(draft, -1)
        self.note.setText(f"Loaded Companion page {number} into a draft. Choose Save draft to keep it in this profile, then save the profile.")

    @QtCore.Slot(int)
    def _load(self, index):
        if 0 <= index < len(self.manager.pages):
            self._edit(copy.deepcopy(self.manager.pages[index]), index)

    def _open_existing(self, number, data, panel, group, root):
        source = data["page"]
        index = next((i for i, p in enumerate(self.manager.pages) if p.identity == source["id"]), -1)
        if index >= 0:
            # Published GEX keys can be rendered tiles. Keep their editable settings and bindings.
            draft = copy.deepcopy(self.manager.pages[index])
            if draft.number != number:
                raise ValueError("This profile's page has moved in Companion. Check the profile's page links first.")
        else:
            grid = source.get("gridSize", {})
            rows, cols = panel_size(panel)
            rows = max(rows, grid.get("maxRow", -1) + 1)
            cols = max(cols, grid.get("maxColumn", -1) + 1)
            if (rows, cols) != panel_size(panel):
                panel = f"Companion · {rows}×{cols}"
            draft = Page.capture(data, panel, group, root / "Companion")
            draft.mirror_dials = False
            draft.number, draft.identity = number, source["id"]
            for button in draft.buttons.values():
                sets = action_sets(button.original)
                down = sets.get("down", [])
                if len(down) != 1 or sets.get("up"):
                    continue
                action = down[0]
                if action.get("connectionId") != "internal" or action.get("definitionId") != "set_page" or action.get("children"):
                    continue
                options = action["options"]
                target = options.get("page", {}).get("value")
                device = options.get("surfaceId", {}).get("value")
                if (
                    (target == "back" or isinstance(target, int) and target > 0)
                    and device
                    and not any(o.get("isExpression") for o in options.values() if isinstance(o, dict))
                ):
                    button.destination, button.target_group = (-1 if target == "back" else target), device
        draft.name = source["name"]
        self._edit(draft, index)
        self.source = data
        self.backups = root / "Companion" / "Backups"
        self.devices.setEnabled(False)
        self.note.setText(f"Editing Companion page {number} · {draft.name}. Save to device updates this page in place.")

    def _save_to_device(self):
        """Save a linked page in place. Only an unpublished draft can append a page here."""
        if not self.save_device.isEnabled():
            return
        self.save_device.setEnabled(False)
        try:
            if self.baseline.identity:
                self._update_existing()
            else:
                self._publish()
        finally:
            self.save_device.setEnabled(True)

    def _update_existing(self):
        number = self.baseline.number
        if not self.baseline.identity or number < 1:
            raise ValueError("Select a published Companion page to save in place.")
        self._prepare(existing=True)
        if not self._redraw_spans and self.draft == self.baseline:
            self.note.setText("No changes to save.")
            return
        if self.index >= 0 and self.baseline.name.startswith("GEX ") and not self.draft.name.startswith("GEX "):
            raise ValueError("Keep the GEX prefix on a profile-managed page so its feedback and navigation stay active.")
        attach = self.index < 0 and any(b.feedback or b.span > 1 or b.rows > 1 or b.mode != "Button" for b in self.draft.buttons.values())
        detail = "\nThe widget settings and feedback bindings will also be added to this GEX profile." if attach else ""
        if not self._confirm(
            "Save to device",
            f"Save changes to Companion page {number} · {self.baseline.name}? Devices showing this page will update immediately.\n"
            f"A backup will be saved in {self.backups}.{detail}",
        ):
            return
        with self._client() as client:
            # A profile page can be open before Companion discovery, or have
            # just been published. Never use a matching number alone.
            source = self.source if self.source is not None else client.export(number)
            if source["page"]["id"] != self.baseline.identity or source["page"]["name"] != self.baseline.name:
                raise ValueError("The linked page moved or was renamed in Companion. Refresh and reopen it before saving.")
            connections = self._page_connections(client)
            update = self.draft.build_update(source, self.baseline, connections, redraw_spans=self._redraw_spans)
            saved, backup = client.update_page(number, source, update, self.backups)
        self.source = saved
        self._redraw_spans = False
        self.baseline = copy.deepcopy(self.draft)
        for page in self._live_pages:
            if page["id"] == self.draft.identity:
                page["name"] = self.draft.name
                break
        message = f"Saved to Companion page {number} · {self.draft.name}. Backup saved to {backup}"
        if attach:
            self.index = len(self.manager.pages)
            self.manager.pages.append(copy.deepcopy(self.draft))
            self.remove_page.setEnabled(True)
        if self.index >= 0:
            self.manager.pages[self.index] = copy.deepcopy(self.draft)
            self._refresh_osc_selection()
            message += "\nSave your GEX profile to keep the updated bindings."
        self._refresh()
        self.note.setText(message)

    def _edit(self, page, index):
        self.source = None
        self.baseline = copy.deepcopy(page)
        self._redraw_spans = False
        self.save_device.setText("Save to device" if page.identity else "Publish to device")
        self.save_device.setToolTip(
            f"Update Companion page {page.number} in place (Ctrl+S)." if page.identity else "Create a new page in Companion (Ctrl+S)."
        )
        self.publish_copy.setVisible(bool(page.identity))
        self.devices.setEnabled(True)
        self.draft = page
        self.mirror_dials.setVisible(page.panel == "Loupedeck Live")
        self.mirror_dials.setChecked(page.mirror_dials)
        self.index = index
        self._sync_page_selection()
        self.remove_page.setEnabled(index >= 0)
        self._refresh_osc_selection()
        self.name.setText(page.name)
        self._select_device()
        self.grid.removeWidget(self.selection_frame)
        while self.grid.count():
            old_key = self.grid.takeAt(0).widget()
            old_key.hide()
            old_key.deleteLater()
        self.keys = {}
        rows, cols = panel_size(page.panel)
        for row in range(rows):
            for col in range(cols):
                key = f"{row},{col}"
                widget = self.button("", data=key, clicked=lambda checked=False, k=key: self._pick(k))
                widget.setAcceptDrops(True)
                widget.installEventFilter(self)
                widget.setFixedSize(76, 76)
                widget.setIconSize(QtCore.QSize(68, 68))
                widget.setCheckable(True)
                widget.setToolTip(f"Row {row}, column {col}")
                self.keys[key] = widget
                self.grid.addWidget(widget, row, col)
        self.note.setText(
            f"Save to device updates Companion page {page.number} in place." if page.identity
            else "Publish to device creates a Companion page. Save draft keeps a local copy."
        )
        with QtCore.QSignalBlocker(self.sample):
            self.sample.setEditText("")
        self._pick("0,0")

    def _key_anchor(self, key):
        """Resolve any tile in a multi-key control to its editable key."""
        row, col = map(int, key.split(","))
        if key not in self.draft.buttons:
            for anchor, previous in self.draft.buttons.items():
                y, x = map(int, anchor.split(","))
                if y <= row < y + previous.rows and x <= col < x + previous.span:
                    return anchor
        return key

    def eventFilter(self, widget, event):
        # QDataPushButton handles clicks on press. Observe the gesture first
        # and let normal selection run until the drag threshold is reached.
        kind = event.type()
        events = QtCore.QEvent.Type
        left = QtCore.Qt.MouseButton.LeftButton
        actions = QtCore.Qt.DropAction
        if kind == events.MouseButtonPress and event.button() == left:
            self._drag_start = event.position().toPoint()
        elif kind == events.MouseButtonRelease:
            self._drag_start = None
        elif kind == events.MouseMove and self._drag_start is not None and event.buttons() & left:
            if (event.position().toPoint() - self._drag_start).manhattanLength() >= QtWidgets.QApplication.startDragDistance():
                start, self._drag_start = self._drag_start, None
                if self._key_anchor(widget.data) in self.draft.buttons:
                    drag = QtGui.QDrag(widget)
                    mime = QtCore.QMimeData()
                    mime.setData("application/x-gex-bitfocus-key", widget.data.encode())
                    drag.setMimeData(mime)
                    drag.setPixmap(widget.grab())
                    drag.setHotSpot(start)
                    self._drop_target = None
                    result = drag.exec(actions.MoveAction | actions.CopyAction, actions.MoveAction)
                    self._drop_frame.hide()
                    # Finish the native drag before opening an overwrite prompt.
                    if self._drop_target is not None and result != actions.IgnoreAction:
                        self._drop_key(widget.data, self._drop_target, result == actions.CopyAction)
                    return True
        elif kind == events.DragLeave:
            self._drop_frame.hide()
        elif kind in (events.DragEnter, events.DragMove, events.Drop):
            source = event.source()
            if source is None or source not in self.keys.values() or not event.mimeData().hasFormat("application/x-gex-bitfocus-key"):
                return False
            copying = bool(event.modifiers() & QtCore.Qt.KeyboardModifier.ControlModifier)
            event.setDropAction(actions.CopyAction if copying else actions.MoveAction)
            event.accept()
            if kind == events.Drop:
                self._drop_target = widget.data
            else:
                self._drop_frame.setGeometry(widget.geometry())
                self._drop_frame.raise_()
                self._drop_frame.show()
            return True
        return super().eventFilter(widget, event)

    def _pick(self, key):
        key = self._key_anchor(key)
        row, col = map(int, key.split(","))
        self.key = key
        self._update_heading()
        self.loading = True
        rows, columns = panel_size(self.draft.panel)
        self.fields["span"].setMaximum(columns - col)
        self.fields["rows"].setMaximum(rows - row)
        button = self.draft.buttons.get(key, Button())
        self._gesture_addresses = {gesture: getattr(button, gesture) for gesture in self.action_buttons}
        for field_name, widget in self.fields.items():
            value = getattr(button, field_name)
            if isinstance(widget, QtWidgets.QComboBox):
                widget.setCurrentText(value)
            elif isinstance(widget, QtWidgets.QLineEdit):
                widget.setText(value.replace("\n", "\\n"))
            else:
                widget.setValue(value)
        self._refresh_callbacks()
        self.loading = False
        self._draw()

    def _changed(self, *args):
        if self.loading:
            return
        button = self.draft.buttons.setdefault(self.key, Button())
        button.callback = self.callback_box.currentData() or ""
        for name, widget in self.fields.items():
            if isinstance(widget, QtWidgets.QComboBox):
                value = widget.currentText()
            elif isinstance(widget, QtWidgets.QLineEdit):
                value = widget.text()
                if name == "label":
                    value = value.replace("\\n", "\n")
            else:
                value = widget.value()
            setattr(button, name, value)
        self._draw()

    def _mirror_changed(self, enabled):
        self.draft.mirror_dials = enabled
        self._draw()

    def _edit_spacing(self, model):
        dialog = QtWidgets.QDialog(self.settings)
        dialog.setWindowTitle(f"Key spacing · {model}")
        form = QtWidgets.QFormLayout(dialog)
        form.addRow(
            QtWidgets.QLabel(
                "Measure the gap between visible images as a percentage of one image.\n"
                "For a 4 mm gap and a 16 mm image, use 25%. Zero disables compensation.\n"
                "Applies to this model on this PC, including the startup banner."
            )
        )
        fields = []
        for name, value in zip(("Horizontal gap", "Vertical gap"), key_gap(model)):
            field = QtWidgets.QDoubleSpinBox()
            field.setRange(0, 100)
            field.setDecimals(1)
            field.setSuffix(" %")
            field.setValue(value)
            form.addRow(name, field)
            fields.append(field)
        buttons = QtWidgets.QDialogButtonBox
        actions = buttons(buttons.StandardButton.Ok | buttons.StandardButton.Cancel | buttons.StandardButton.RestoreDefaults)
        actions.accepted.connect(dialog.accept)
        actions.rejected.connect(dialog.reject)

        def reset():
            for field in fields:
                field.setValue(default_gap(model))

        actions.button(buttons.StandardButton.RestoreDefaults).clicked.connect(reset)
        form.addRow(actions)
        if dialog.exec():
            save_key_gap(model, *(field.value() for field in fields))
            self.manager._last.clear()
            if self.draft.panel == model:
                self._redraw_spans = True
                self._draw()
            self.note.setText(f"Spacing saved for {model}. Update or publish to redraw static multi-key artwork.")
        dialog.deleteLater()

    def _draw(self):
        self.copy_key.setEnabled(self.key in self.draft.buttons)
        self.clear_key.setEnabled(self.key in self.draft.buttons)
        self._update_image_tools()
        gap_x, gap_y = key_gap(self.draft.panel)
        # The 76 px preview buttons already have 8 px of padding around their 68 px images.
        self.grid.setHorizontalSpacing(max(0, round(68 * gap_x / 100) - 8))
        self.grid.setVerticalSpacing(max(0, round(68 * gap_y / 100) - 8))
        row, col = map(int, self.key.split(","))
        selected = self.draft.buttons.get(self.key)
        rows, cols = panel_size(self.draft.panel)
        bounds = (row, col, min(selected.rows, rows - row), min(selected.span, cols - col)) if selected else (row, col, 1, 1)
        index = self.grid.indexOf(self.selection_frame)
        if index < 0 or self.grid.getItemPosition(index) != bounds:
            self.grid.removeWidget(self.selection_frame)
            self.grid.addWidget(self.selection_frame, *bounds)
            self.selection_frame.raise_()
        for key, widget in self.keys.items():
            row, col = map(int, key.split(","))
            encoder = (self.draft.panel == "Loupedeck Live" and col in (0, 7) and row < 3) or (self.draft.panel == "Stream Deck +" and row == 2)
            widget.setChecked(key == self.key)
            widget.setToolTip(f"Row {row}, column {col}")
            widget.setIcon(QtGui.QIcon())
            widget.setText("Dial" if encoder else "+")
        try:
            self.draft.validate()
            for key, button in self.draft.buttons.items():
                row, col = map(int, key.split(","))
                value = button.high if self.preview.isChecked() else 0
                if key == self.key and self.sample.currentText().strip():
                    value = self.sample.currentText().strip()
                    if button.decimals >= 0:
                        try:
                            value = float(value)
                        except ValueError:
                            pass
                try:
                    face = self.draft.display_button(key)
                    image = face.render(value)
                except (OSError, ValueError) as exc:
                    self.keys[key].setText("!")
                    self.keys[key].setToolTip(str(exc))
                    self.note.setText(f"Key {key}: {exc}")
                    continue
                for dy, dx in button.offsets():
                    widget = self.keys[f"{row + dy},{col + dx}"]
                    widget.setChecked(key == self.key)
                    widget.setToolTip(f"{button.mode} · {button.span} × {button.rows} · Key {key}\nDrag to move or swap. Ctrl+drag to copy.")
                    widget.setText("")
                    widget.setIcon(QtGui.QIcon(QtGui.QPixmap.fromImage(face.crop_key(image, dy, dx))))
        except ValueError as exc:
            self.note.setText(str(exc))

    def _add_image_tools(self, layout, slot, caption):
        from gremlin.ui.ui_common import Buttons

        copy_image = Buttons.getCopyWidget(f"Copy {caption} image only")
        paste_image = Buttons.getPasteWidget(f"Paste image as {caption} artwork only")
        copy_image.clicked.connect(lambda: self._copy_image(slot))
        paste_image.clicked.connect(lambda: self._paste_image(slot))
        for tool in (copy_image, paste_image):
            tool.setAccessibleName(tool.toolTip())
            layout.addWidget(tool)
        self.image_tools[slot] = copy_image, paste_image

    def _image_path(self, slot):
        button = self.draft.buttons.get(self.key)
        if not button:
            return ""
        if slot == "state":
            return button.state_images.get(self.sample.currentText().strip().casefold(), "")
        return getattr(button, slot)

    def _update_image_tools(self):
        for slot, (copy_image, paste_image) in self.image_tools.items():
            copy_image.setEnabled(bool(self._image_path(slot)))
            paste_image.setEnabled(bool(self._copied_image) and (slot != "state" or bool(self.sample.currentText().strip())))

    def _copy_image(self, slot):
        path = self._image_path(slot)
        if path:
            self._copied_image = path
            self._update_image_tools()
            self.note.setText(f"Copied image: {Path(path).name}")

    def _paste_image(self, slot):
        state = self.sample.currentText().strip().casefold()
        if not self._copied_image or (slot == "state" and not state):
            return
        button = self.draft.buttons.setdefault(self.key, Button())
        if slot == "state":
            button.state_images[state] = self._copied_image
        else:
            setattr(button, slot, self._copied_image)
            with QtCore.QSignalBlocker(self.fields[slot]):
                self.fields[slot].setText(self._copied_image)
        self.note.setText(f"Pasted {Path(self._copied_image).name} at key {self.key}.")
        self._draw()

    def _state_image(self, clear=False):
        state = self.sample.currentText().strip().casefold()
        if not state:
            raise ValueError("Select or enter the state to customize in the preview field.")
        if clear:
            if self.key in self.draft.buttons:
                self.draft.buttons[self.key].state_images.pop(state, None)
        else:
            path, _ = QtWidgets.QFileDialog.getOpenFileName(self, "Image for " + state, "", "Images (*.png *.jpg *.webp *.svg)")
            if path:
                self.draft.buttons.setdefault(self.key, Button()).state_images[state] = path
        self._draw()

    def _choose_telemetry(self):
        from gremlin.telemetry import TelemetryHub

        catalog = TelemetryHub().commands()
        dialog = QtWidgets.QDialog(self)
        dialog.setWindowTitle("Telemetry feedback")
        dialog.resize(740, 480)
        layout = QtWidgets.QVBoxLayout(dialog)
        search = QtWidgets.QLineEdit()
        search.setPlaceholderText("Search modules, addresses, or arguments")
        layout.addWidget(search)
        choices = QtWidgets.QListWidget()
        layout.addWidget(choices)
        rows = []
        for address, command in catalog.items():
            for index, argument in enumerate(command.arguments):
                unit = f" ({argument.unit})" if argument.unit else ""
                row = QtWidgets.QListWidgetItem(f"{address}   {command.label}   [{index}] {argument.name}{unit}")
                row.setToolTip(command.description)
                choices.addItem(row)
                rows.append((address, index, argument.kind))
        if not rows:
            dialog.deleteLater()
            raise ValueError("No telemetry fields registered. Enable a telemetry source or type an OSC address.")
        use = self.button("Bind selected value", clicked=dialog.accept)
        layout.addWidget(use)

        def filter_rows(query):
            first = -1
            for index in range(choices.count()):
                item = choices.item(index)
                visible = all(word in item.text().casefold() for word in query.casefold().split())
                item.setHidden(not visible)
                if visible and first < 0:
                    first = index
            choices.setCurrentRow(first)
            use.setEnabled(first >= 0)

        choices.itemDoubleClicked.connect(lambda _: dialog.accept())
        search.textChanged.connect(filter_rows)
        filter_rows("")
        if dialog.exec() and choices.currentRow() >= 0:
            address, index, kind = rows[choices.currentRow()]
            self.fields["feedback"].setText(address)
            self.fields["argument"].setValue(index)
            if self.fields["mode"].currentText() == "Button" and kind == "number":
                self.fields["mode"].setCurrentText("Readout")
        dialog.deleteLater()

    def _update_action_button(self, gesture):
        field = self.fields[gesture]
        address = field.text().strip()
        valid = not address or (address.startswith("/") and not any(ch.isspace() for ch in address))
        button = self.action_buttons[gesture]
        button.setEnabled(valid)
        hint = f"Edit GEX Mappings for {address}" if valid else "Enter an OSC address starting with / and containing no spaces."
        if not address:
            hint = "Open GEX mappings. A unique OSC address and feedback will be set up automatically."
        button.setToolTip(hint)
        field.setToolTip(hint)
        return valid

    def _finish_address_edit(self, gesture):
        """Keep a generated binding and its paired feedback together on rename."""
        if self.loading:
            return
        field = self.fields[gesture]
        address = field.text().strip()
        old = self._gesture_addresses[gesture]
        if address != field.text():
            field.setText(address)
        if address == old or not self._update_action_button(gesture):
            return
        self._gesture_addresses[gesture] = address
        if not old.startswith(_AUTO_OSC):
            return
        if self.fields["feedback"].text() == old:
            self.fields["feedback"].setText(address)
        if not address:
            return
        from gremlin import shared_state

        profile = shared_state.current_profile
        if not profile or profile.bitfocus is not self.manager or shared_state.is_running:
            return
        mode = shared_state.edit_mode or profile.get_default_mode()
        matches = osc_inputs(profile, mode, old)
        if len(matches) != 1 or matches[0].profile_mode != mode or osc_inputs(profile, mode, address):
            return
        # A pasted key may intentionally share its input with the original.
        for page in [self.draft, *self.manager.pages]:
            for key, button in page.buttons.items():
                if self.index >= 0 and page is self.manager.pages[self.index] and key == self.key:
                    continue
                if old in (button.command, button.left, button.right, button.feedback):
                    self.note.setText("Other keys use the previous address. Click Mappings to configure the new address separately.")
                    return
        from gremlin.event_handler import EventListener
        from gremlin.input_types import InputType

        item = matches[0]
        inputs = profile.getModeNode(shared_state.osc_tab_guid, mode).getConfig(InputType.OpenSoundControl)
        old_key = item.message_key
        if inputs.get(old_key) is not item or address in inputs:
            return
        item.message = address
        if item.message_key != old_key:
            inputs.pop(old_key, None)
            inputs[item.message_key] = item
        EventListener().profile_mappings_changed.emit()

    def _actions(self, gesture):
        if not self._update_action_button(gesture):
            field = self.fields[gesture]
            self.note.setText(field.toolTip())
            field.setFocus()
            field.selectAll()
            return

        from gremlin import shared_state

        address = self.fields[gesture].text().strip()
        profile = shared_state.current_profile
        if not profile or profile.bitfocus is not self.manager or shared_state.is_running:
            raise ValueError("Open the current profile in edit mode to configure OSC actions.")
        mode = shared_state.edit_mode or profile.get_default_mode()
        generated = not address
        if generated:
            button = self.draft.buttons.get(self.key)
            event = {"command": "down", "left": "rotate_left", "right": "rotate_right"}[gesture]
            if button:
                actions = action_sets(button.original) if button.original else {}
                replaces = actions.get(event) or (gesture == "command" and (button.destination or actions.get("up")))
                if replaces and not self._confirm("Replace Companion action?", "Updating Companion will replace this gesture’s existing action. Continue?"):
                    return
            address = self._suggested_address(gesture)
        matches = osc_inputs(profile, mode, address)
        if not matches:
            item = create_osc_input(profile, mode, address, rotary=gesture != "command")
        elif len(matches) == 1:
            item = matches[0]
        else:
            names = [f"{i + 1}. {m.display_name} (argument {m.source_index})" for i, m in enumerate(matches)]
            name, ok = QtWidgets.QInputDialog.getItem(self, "Choose OSC input", address, names, 0, False)
            if not ok:
                return
            item = matches[names.index(name)]
        if generated and gesture == "command":
            self.fields["destination"].setValue(0)
        self.fields[gesture].setText(address)
        self._gesture_addresses[gesture] = address
        feedback = self.fields["feedback"].text().strip()
        paired_dial = feedback.startswith(_AUTO_OSC) and feedback in (self.fields["left"].text(), self.fields["right"].text())
        if generated and (not feedback or (gesture == "command" and paired_dial)) and not self.callback_box.currentData():
            self.fields["feedback"].setText(address)
            self.fields["argument"].setValue(0)
        self._edit_osc_actions(item, address)
        if generated:
            self.note.setText("Mapping created. Press Ctrl+S to send the page to Companion, then save your GEX profile to keep the mapping.")

    def _edit_osc_actions(self, item, address):
        from gremlin.input_item import InputItemMappingWidget

        dialog = QtWidgets.QDialog(self)
        dialog.setWindowTitle(f"GEX mappings - {address} - {item.profile_mode}")
        dialog.resize(960, 680)
        layout = QtWidgets.QVBoxLayout(dialog)
        layout.addWidget(QtWidgets.QLabel("Changes apply to this profile's OSC input and all buttons using it."))
        scroll = QtWidgets.QScrollArea()
        scroll.setWidgetResizable(True)
        layout.addWidget(scroll)
        mapping = InputItemMappingWidget(item, input_type=item.getOverrideInputType(), object_name="BitfocusOSC", parent=scroll)
        scroll.setWidget(mapping)
        layout.addWidget(self.button("Done", clicked=dialog.accept))
        try:
            mapping.redraw(force=True)
            dialog.exec()
        finally:
            mapping._cleanup_ui()
            dialog.deleteLater()

    def _library(self, key):
        client = self._client()
        items = [i for i in client.collection("image-library") if i.get("mimeType")]
        if not items:
            raise ValueError("No artwork in the Companion image library")
        picker = QtWidgets.QDialog(self)
        picker.setWindowTitle("Companion artwork")
        picker.resize(640, 460)
        layout = QtWidgets.QVBoxLayout(picker)
        search = QtWidgets.QLineEdit()
        search.setPlaceholderText(f"Search {len(items):,} images by name or description")
        layout.addWidget(search)
        row = QtWidgets.QHBoxLayout()
        layout.addLayout(row)
        choices = QtWidgets.QListWidget()
        row.addWidget(choices, 1)
        preview = QtWidgets.QLabel("Select an image")
        preview.setFixedWidth(200)
        preview.setAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
        row.addWidget(preview)
        use = self.button("Use image", clicked=picker.accept)
        use.setEnabled(False)
        layout.addWidget(use)
        choices.itemDoubleClicked.connect(lambda _: picker.accept())
        timer = QtCore.QTimer(picker)
        timer.setSingleShot(True)
        choices.addItems([f"{i['name']}  {i.get('description', '')}" for i in items])

        def filter_items(text):
            choices.setCurrentRow(-1)
            term = text.casefold()
            for index in range(choices.count()):
                entry = choices.item(index)
                entry.setHidden(term not in entry.text().casefold())

        def selected(index):
            timer.stop()
            use.setEnabled(index >= 0)
            preview.setText("Loading..." if index >= 0 else "Select an image")
            if index >= 0:
                timer.start(200)

        def show_image():
            try:
                item = items[choices.currentRow()]
                image = QtGui.QPixmap()
                if not image.loadFromData(client._rest(item["urls"]["preview"])):
                    raise ValueError("Preview unavailable")
                preview.setPixmap(image.scaled(190, 190, QtCore.Qt.AspectRatioMode.KeepAspectRatio, QtCore.Qt.TransformationMode.SmoothTransformation))
            except OSError, ValueError, KeyError:
                preview.setText("Preview unavailable")

        timer.timeout.connect(show_image)
        choices.currentRowChanged.connect(selected)
        search.textChanged.connect(filter_items)
        search.setFocus()
        accepted = picker.exec()
        timer.stop()
        index = choices.currentRow()
        picker.deleteLater()
        if accepted and index >= 0:
            root = Path(QtCore.QStandardPaths.writableLocation(QtCore.QStandardPaths.StandardLocation.AppLocalDataLocation))
            self.fields[key].setText(client.artwork(items[index], root / "Companion"))

    def _browse(self, key):
        if key == "color":
            color = QtWidgets.QColorDialog.getColor(QtGui.QColor(self.fields[key].text()), self)
            path = color.name() if color.isValid() else ""
        else:
            path, _ = QtWidgets.QFileDialog.getOpenFileName(self, "Select artwork", "", "Images (*.png *.jpg *.webp *.svg)")
        if path:
            self.fields[key].setText(path)

    def _quick_nav(self, kind):
        if kind == "back":
            number, label = -1, "‹ BACK"
        else:
            if not self._live_pages:
                self._connect()
            choices = [self.pages.itemText(i) for i in range(len(self._live_pages))]
            if not choices:
                self.note.setText("No Companion pages available. Connect to Companion and refresh.")
                return
            if kind == "index":
                # Prefer the navigation index published with this profile.
                ids = {p.identity for p in self.manager.pages if p.name.startswith("GEX Navigation")}
                indexes = [i for i, page in enumerate(self._live_pages) if page["id"] in ids]
                if len(indexes) == 1:
                    number = indexes[0] + 1
                else:
                    selected, ok = QtWidgets.QInputDialog.getItem(self, "Page index", "Index page", choices, 0, False)
                    if not ok:
                        return
                    number = choices.index(selected) + 1
                label = "INDEX"
            else:
                selected, ok = QtWidgets.QInputDialog.getItem(self, "Go to page", "Destination", choices, 0, False)
                if not ok:
                    return
                number = choices.index(selected) + 1
                label = selected.split(" · ", 1)[-1].strip().removeprefix("GEX ")
        self.fields["destination"].setValue(number)
        self.draft.buttons[self.key].target_group = "self"
        self.fields["mode"].setCurrentText("Button")
        self.fields["label"].setText(label)

    def _suggested_address(self, gesture):
        return f"{_AUTO_OSC}{uuid.uuid4().hex}/{gesture}"

    def _suggest(self):
        path = self.fields["command"].text() or self._suggested_address("command")
        self.fields["command"].setText(path)
        self._gesture_addresses["command"] = path
        self.fields["feedback"].setText(path)

    def _copy_key(self):
        button = self.draft.buttons.get(self.key)
        if button is None:
            self.note.setText("Select a populated key to copy.")
            return
        self._copied_button = copy.deepcopy(button)
        self.paste_key.setEnabled(True)
        self.note.setText(f"Copied key {self.key}. Select a destination on this page or another page and paste.")

    def _paste_key(self):
        if self._copied_button is None:
            self.note.setText("Copy a key first.")
            return
        self._place_key(self._copied_button, self.key)

    def _drop_key(self, source, target, copying):
        origin = self._key_anchor(source)
        destination = self._key_anchor(target)
        if origin not in self.draft.buttons or source == target:
            return
        if destination == origin:
            # Let a wide control slide by one key into its own old footprint.
            if copying or target == origin:
                return
            destination = target
        self._place_key(self.draft.buttons[origin], destination, None if copying else origin)

    def _place_key(self, button, target, origin=None):
        """Validate both sides of the move before changing the draft."""
        buttons = self.draft.buttons.copy()
        previous = buttons.get(target)
        if origin is None and previous == button:
            self.note.setText("The selected key already matches the copied control.")
            return
        if origin is None:
            buttons[target] = copy.deepcopy(button)
            operation = "Copied"
        else:
            buttons[target] = buttons.pop(origin)
            if previous is not None:
                buttons[origin] = previous
            operation = "Swapped" if previous is not None else "Moved"
        try:
            replace(self.draft, buttons=buttons).validate()
        except ValueError as exc:
            action = "paste" if origin is None else "move or swap"
            self.note.setText(f"Cannot {action} here. {exc}")
            return
        if origin is None and previous is not None and not self._confirm("Paste key", f"Replace the control at key {target} with the copied control?"):
            return
        self.draft.buttons = buttons
        self._pick(target)
        self.note.setText(f"{operation} control at key {target}. Press Ctrl+S to send changes to Companion.")

    def _clear(self):
        self.draft.buttons.pop(self.key, None)
        self._pick(self.key)
        self.note.setText(f"Cleared key {self.key} in the draft.")

    def _page_connections(self, client):
        """Resolve an unassigned OSC connection when publishing an offline draft."""
        connections = client.connections()
        if not self.draft.connection and any(b.command or b.left or b.right for b in self.draft.buttons.values()):
            candidates = [cid for cid, info in connections.items() if info.get("moduleId") == "generic-osc" and info.get("enabled")]
            if not candidates:
                raise ValueError("Add or enable a Generic OSC connection to GEX in Companion, then click Refresh.")
            if len(candidates) > 1:
                raise ValueError("Click Refresh and choose the OSC connection that sends to GEX.")
            self.draft.connection = candidates[0]
        return connections

    def _prepare(self, *, existing=False):
        panel, group = self.devices.currentData()
        if self.draft.panel != panel:
            raise ValueError("Choose New to change panel type")
        if not existing:
            self.draft.group = group
        selected = self.connections.currentData()
        if selected and selected != self.draft.connection:
            for button in self.draft.buttons.values():
                if button.original:
                    for actions in action_sets(button.original).values():
                        for action in actions:
                            if action["connectionId"] == self.draft.connection:
                                action["connectionId"] = selected
            self.draft.connection = selected
        name = self.name.text().strip()
        if not name:
            raise ValueError("Enter a page name")
        self.draft.name = name if existing or name.startswith("GEX ") else "GEX " + name
        self.draft.validate()
        for key, button in self.draft.buttons.items():
            if button.callback and not button.feedback:
                raise ValueError(f"Key {key} needs a Feedback address for {button.callback}.")
            if button.callback and button.callback not in self.callback_names:
                raise ValueError(f"Key {key} needs {button.callback}. Choose a module or select Direct feedback.")

    def _store(self, page):
        if self.index < 0 or self.manager.pages[self.index].identity:
            self.index = len(self.manager.pages)
            self.manager.pages.append(copy.deepcopy(page))
        else:
            self.manager.pages[self.index] = copy.deepcopy(page)
        self._refresh()
        self._load(self.index)
        self.note.setText("Saved in memory. Save the GEX profile to keep your changes.")
        if page.identity:
            if len(self._live_pages) + 1 == page.number:
                self._live_pages.append({"id": page.identity, "name": page.name})
                self._refresh()
            else:
                self.discover_pages()

    def _remove_page(self):
        if self.index < 0:
            return
        page = self.manager.pages[self.index]
        if not self._confirm(
            "Remove from profile",
            f"Remove {page.name} and its feedback bindings from this profile? Any published page will remain in Companion.",
        ):
            return
        if self.manager.startup_pages.get(page.group) == page.identity:
            self.manager.startup_pages.pop(page.group, None)
        del self.manager.pages[self.index]
        self._refresh()
        if self.manager.pages:
            self._load(min(self.index, len(self.manager.pages) - 1))
        else:
            self._new()
        self.note.setText("Removed from this profile. Save the GEX profile to keep the change.")

    def _save(self):
        self._prepare()
        self.draft.identity = ""
        self.draft.number = 0
        self._store(self.draft)

    def _publish(self):
        self._prepare()
        if not self.draft.buttons:
            raise ValueError("Add at least one control before publishing")
        with self._client() as client:
            data = self.draft.build(self._page_connections(client))
            self.draft.number, self.draft.identity = client.append(data)
        self._store(self.draft)
        self.note.setText(f"Published Companion page {self.draft.number} · {self.draft.name}. Save your GEX profile to keep the page link.")

    def _navigation(self):
        name, ok = QtWidgets.QInputDialog.getText(self, "Publish navigation", "New page name", text="GEX Navigation")
        if not ok:
            return
        page = navigation(self.manager.pages, "GEX Navigation " + name.removeprefix("GEX Navigation").strip())
        page.name = page.name.strip()
        with self._client() as client:
            page.number, page.identity = client.append(page.build(client.connections()))
        self.index = -1
        self._store(page)

    def _refresh_osc_selection(self):
        """Use the published assignment, never an unsaved rename or draft device."""
        page = self.manager.pages[self.index] if self.index >= 0 else None
        address = ""
        hint = "Publish this page on a surface to get its OSC selection command."
        if page and page.identity and page.number and page.group:
            address = f"/gex/bitfocus/select/{page.number}"
            hint = "Using the page number. Connect the assigned device and click Refresh for a named command."
            device = next((name.strip() for group, model, name in self.connected_surfaces if group == page.group and model == page.panel), None)
            if device:
                try:
                    _named_surface(self.connected_surfaces, device)
                except ValueError:
                    hint = "Using the page number because more than one device has this name."
                else:
                    address = f"/gex/bitfocus/select/{quote(device, safe='')}/{quote(page.name, safe='')}"
                    hint = "Selects the published page. Send 1 on press and 0 on release."
        self.osc_selection.setText(address)
        self.osc_selection.setCursorPosition(0)
        self.osc_selection.setPlaceholderText(hint)
        self.osc_selection.setToolTip(hint)
        self.copy_osc.setEnabled(bool(address))

    def _copy_osc(self):
        address = self.osc_selection.text()
        if address:
            QtWidgets.QApplication.clipboard().setText(address)
            self.note.setText("OSC selection command copied. Send 1 on press and 0 on release.")

    def _show(self):
        page = self.baseline
        if not page.number or not page.identity:
            self.note.setText("Publish this draft or open a live Companion page before showing it on a device.")
            return
        if not page.group:
            self.note.setText("This layout has no device. Select a connected device in Browse to show it. You can still update the page.")
            return
        if self.index >= 0 and page.name.startswith("GEX "):
            self.manager.show_page(page.number)
        else:
            with self._client() as client:
                hint = client.show_live_page(page)
                if hint:
                    self.note.setText(hint)
                    return
        self.note.setText(f"Selected Companion page {page.number} · {page.name}. Unsaved edits stay in the editor.")
