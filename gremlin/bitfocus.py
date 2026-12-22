"""Bitfocus Companion page design, append-only publishing and live feedback.

Page numbers start at one. Rows and columns start at zero. All writes target
new pages or individually verified GEX copies. No direct database access.
"""

from __future__ import annotations

import base64
import copy
import gzip
import hashlib
import json
import logging
import math
import re
from time import monotonic
from functools import lru_cache
import os
from urllib.error import HTTPError
from urllib.parse import quote
import uuid
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass, field, replace
from pathlib import Path
from urllib.request import Request, urlopen

import pywintypes
import win32cred
import winerror
import winreg
from PySide6 import QtCore, QtGui, QtWidgets, QtWebSockets
from gremlin.bitfocus_widgets import KEY, SEGMENTS, default_gap, draw_instrument, draw_text, key_gap, key_pitch, save_key_gap

log = logging.getLogger("system")
LOCAL = "http://127.0.0.1:8010"
PANELS = {"Stream Deck XL": (4, 8), "Stream Deck": (3, 5), "Stream Deck Mini": (2, 3), "Stream Deck +": (3, 4), "Loupedeck Live": (4, 8)}
PNG = "data:image/png;base64,"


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
    result["connections"] = dict(items=result.pop("instances"), collections=result.pop("connectionCollections", []))
    for connection in result["connections"]["items"].values():
        connection.pop("config", None)
        connection.pop("secrets", None)
        connection.update(exported="reference", moduleVersionId=None, sortOrder=0, lastUpgradeIndex=0, updatePolicy="stable", isFirstInit=False)
    result["imageLibrary"] = dict(items=result.get("imageLibrary", []), collections=result.pop("imageLibraryCollections", []))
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
                    event = dict(type="press" if key == "down" else "release", controlEvents=True)
                elif key in ("rotate_left", "rotate_right"):
                    event = dict(type="rotate")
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
        request = dict(id=self.serial, method=method, params=dict(path=path, input=data))
        self.socket.sendTextMessage(json.dumps(request))

        def reply(raw):
            msg = json.loads(raw)
            if msg.get("id") == self.serial and msg.get("result", {}).get("type") != "started":
                return msg

        msg = self._wait(self.socket.textMessageReceived, reply)
        if "error" in msg:
            raise RuntimeError(msg["error"]["message"])
        if method == "subscription":
            self.socket.sendTextMessage(json.dumps(dict(id=self.serial, method="subscription.stop")))
        return msg["result"].get("data")

    def pages(self) -> list[dict]:
        snapshot = self.call("pages.watch", method="subscription")
        return [snapshot["pages"][key] for key in snapshot["order"]]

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
                dict(target=dict(type="page", pageNumber=number, includeSecrets=False), output=dict(format="json", filename="", notes="")),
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
        session = self.call(upload + "start", dict(name="GEX.companionconfig", size=len(raw)))
        for offset in range(0, len(raw), 131072):
            block = base64.b64encode(raw[offset : offset + 131072]).decode()
            self.call(upload + "uploadChunk", dict(sessionId=session, offset=offset, data=block))
        error, preview = self.call(upload + "complete", dict(sessionId=session, expectedChecksum=hashlib.sha1(raw).hexdigest(), userData=None))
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
            dict(targetPage=target, sourcePage=data["oldPageNumber"], connectionIdRemapping={key: key for key in data["instances"]}),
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
            if (actual["id"] != source["page"]["id"] or actual["name"] != expected["name"]
                    or positions(actual) != positions(expected)):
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
        return float(value) != 0 # @IgnoreException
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
        on = lit(value)
        pitch_x, pitch_y = self._pitch
        canvas = QtGui.QImage(KEY + pitch_x * (self.span - 1), KEY + pitch_y * (self.rows - 1),
                              QtGui.QImage.Format.Format_RGB32)
        canvas.fill(QtGui.QColor("#10151e"))
        painter = QtGui.QPainter(canvas)
        try:
            painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
            painter.setRenderHint(QtGui.QPainter.RenderHint.SmoothPixmapTransform)
            if self.mode == "Annunciator":
                _draw_lamp(painter, canvas, self, value)
                return canvas
            state = str(value).casefold() if value is not None else "unknown"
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
                        arc = QtCore.QRectF(0, 0, side * .85, side * .85)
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
    return dict(
        id=uuid.uuid4().hex,
        connectionId=connection,
        type="action",
        definitionId="send_float",
        options=dict(path=option(path), float=option(value)),
        upgradeIndex=0,
    )


def new_control():
    layers = [dict(id="canvas", type="canvas", name="Canvas", usage="auto", decoration=option("default"), showStatusIcons=option("default"))]
    for kind in ("box", "image", "text"):
        item = dict(
            id=kind + "0",
            type=kind,
            name=kind.title(),
            usage="auto",
            enabled=option(True),
            x=option(0),
            y=option(0),
            width=option(100),
            height=option(100),
            opacity=option(100),
            rotation=option(0),
        )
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
    return dict(
        type="button-layered",
        style=dict(layers=layers),
        feedbacks=[],
        localVariables=[],
        options=dict(stepProgression="auto", stepExpression="", rotaryActions=False, canModifyStyleInApis=True, notes=""),
        steps={"0": dict(action_sets=dict(down=[], up=[]), options=dict(runWhileHeld=[]))},
    )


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
        page = dict(
            id=uuid.uuid4().hex,
            name=self.name,
            controls={},
            pageVariables=copy.deepcopy(self.variables),
            gridSize=dict(minColumn=0, minRow=0, maxColumn=cols - 1, maxRow=rows - 1),
        )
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
                        dict(
                            id=uuid.uuid4().hex,
                            type="action",
                            definitionId="set_page",
                            connectionId="internal",
                            children={},
                            options=dict(surfaceId=option(button.target_group or self.group),
                                         page=option("back" if button.destination == -1 else button.destination)),
                        )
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
                            instances[cid] = dict(
                                moduleInstanceType="connection", moduleId=connections[cid]["moduleId"], label=connections[cid]["label"], config={}, enabled=True
                            )
        return dict(
            version=12, type="page", page=page, instances=instances, oldPageNumber=1, imageLibrary=[], imageLibraryCollections=[], connectionCollections=[]
        )


    def build_update(self, source, baseline, connections, *, redraw_spans=False):
        """Keep the original page and replace only the keys the user edited."""
        self.validate()
        result = copy.deepcopy(source)
        page = result["page"]
        page["name"] = self.name
        changed = {key for key in self.buttons.keys() | baseline.buttons.keys()
                   if self.buttons.get(key) != baseline.buttons.get(key)}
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
            control = built["page"]["controls"][row][col]
            original = source["page"]["controls"][row][col]
            if old.destination and not button.destination and not button.command:
                action_sets(control)["down"] = []
            elif (old.command, old.left, old.right, old.destination, old.target_group, baseline.connection) == (
                    button.command, button.left, button.right, button.destination, button.target_group, self.connection):
                control["steps"] = copy.deepcopy(original["steps"])
            # Editing a native label should leave image references, expressions and layer order intact.
            if (old.original and old.mode == button.mode == "Button" and old.span == button.span == old.rows == button.rows == 1
                    and old.image == button.image and self.display_button(key) is button):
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


def _surface_model(surface):
    model = surface["type"].removeprefix("Elgato ")
    size = surface.get("size") or {}
    if model not in PANELS and size.get("rows") and size.get("columns"):
        model += f" · {size['rows']}×{size['columns']}"
    return model


def surfaces(client: Companion):
    if client.token:
        return [(s["groupId"], _surface_model(s), s["displayName"]) for s in client.collection("surfaces") if s["isConnected"]]
    batch = client.call("surfaces.watchSurfaces", method="subscription")
    groups = next(event["info"] for event in batch if event["type"] == "init")
    return [(group["id"], _surface_model(s), group["displayName"]) for group in groups.values() for s in group["surfaces"] if s["isConnected"]]


def _post(number, row, column, operation, payload):
    url = f"{LOCAL}/api/location/{number}/{row}/{column}/{operation}"
    request = Request(url, data=json.dumps(payload).encode(), headers={"Content-Type": "application/json"})
    with urlopen(request, timeout=4) as response:
        if response.read().strip() != b"ok":
            raise RuntimeError(f"Companion rejected {operation} at {number}/{row}/{column}")


def _verify(pages, number, identity, name, *, bound_display=False):
    if not identity or not (bound_display or name.startswith("GEX ")) or not 1 <= number <= len(pages):
        raise ValueError("Publish this page as a GEX copy first")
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
        self.startup_pages = {}  # surface group -> published Companion page ID
        self._startup_pending = False
        self.timer = QtCore.QTimer(self)
        self.timer.setInterval(125)
        self.timer.timeout.connect(self._tick)
        self._update.connect(self._queue)
        self._pending = {}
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
        self._watch.sendTextMessage(json.dumps(dict(id=1, method="subscription", params=dict(path="pages.watch", input=None))))

    def _invalidate(self):
        self._live = []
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
        if self.pages:
            from lxml import etree

            node = etree.SubElement(parent, "bitfocus")
            node.text = json.dumps([asdict(page) for page in self.pages])
            if self.startup_pages:
                node.set("startup-pages", json.dumps(self.startup_pages))

    def from_xml(self, parent):
        self.pages = [Page.read(data) for data in json.loads(parent.findtext("bitfocus") or "[]")]
        node = parent.find("bitfocus")
        selected = json.loads(node.get("startup-pages", "{}")) if node is not None else {}
        self.startup_pages = {}
        for page in self.pages:
            page.validate()
            if page.group and page.identity and selected.get(page.group) == page.identity:
                self.startup_pages[page.group] = page.identity

    def design(self, parent=None, *, profile_file: str | None = None):
        if self.timer.isActive():
            QtWidgets.QMessageBox.information(parent, "Companion", "Stop the profile before editing pages.")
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

        self._stopped = Event()
        self._pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="Companion")
        self._hub = TelemetryHub()
        self._osc = OscInterface()
        self._startup_pending = bool(self.startup_pages)
        self._retry.invalidate()
        self.timer.start()
        self._tick()

    def stop(self):
        self._startup_pending = False
        self.timer.stop()
        self._watch.abort()
        self._invalidate()
        if self._pool:
            self._stopped.set()
            self._pool.shutdown(wait=False, cancel_futures=True)
        self._pool = self._job = None
        self._pending.clear()
        self._last.clear()

    def set_button(self, page: int, row: int, column: int, pressed: bool):
        self.set_value(page, row, column, int(pressed))

    def set_value(self, page: int, row: int, column: int, value: str | float | int | None):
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
                self._job.result()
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
        for page in self.pages:
            if not page.identity:
                continue
            for key, button in page.buttons.items():
                address = button.feedback or (button.command if button.active or button.state_images else "")
                if not address:
                    continue
                try:
                    args = self._hub.latest(address)
                except ValueError:
                    args = None
                if args is None and self._hub.command(address) is None:
                    args = self._osc.latest_message(address)
                value = args[button.argument] if args and 0 <= button.argument < len(args) else None
                if type(value) is float:
                    if not math.isfinite(value):
                        value = None
                    elif button.decimals >= 0:
                        value = round(value, button.decimals)
                if (
                    button.mode == "Annunciator"
                    and isinstance(value, str)
                    and (lamp_state(value) == "transition" or value.casefold() in ("minor-flashing", "major-flashing"))
                ):
                    value = _LampFrame(value, bool(int(monotonic() * 3) % 2))
                index = page.number, key
                if index not in self._last or self._last[index] != value:
                    self._last[index] = value
                    row, col = map(int, key.split(","))
                    self._queue(page.number, row, col, value)
        if self._job is None and self._pending:
            self._job = self._pool.submit(_deliver, self._pending, self._stopped, self._live, self._sent_tiles)
            self._pending = {}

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
    def _navigate(layout, number, stopped=None):
        target = next((p for p in layout if p.number == number), None)
        if not target:
            raise ValueError("Page is not in this profile")
        with Companion() as client:
            pages = client.pages()
            _verify(pages, number, target.identity, target.name)
            for page in layout:
                for key, button in page.buttons.items():
                    if button.destination != number or (button.target_group or page.group) != target.group:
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
                        or down[0]["options"]["page"] != option(number)
                        or down[0]["options"]["surfaceId"] != option(target.group)
                    ):
                        raise ValueError("Navigation key changed in Companion")
                    if stopped is None or not stopped.is_set():
                        _post(page.number, row, col, "press", {})
                    return
        raise ValueError("Publish a navigation page for this layout first")


def navigation(pages: list[Page], name: str) -> Page:
    targets = [p for p in pages if p.identity and p.group and not p.name.startswith("GEX Navigation")]
    if not 1 <= len(targets) <= 32:
        raise ValueError("Select between one and 32 published surface pages")
    result = Page(name, "Stream Deck XL")
    for index, target in enumerate(targets):
        result.buttons[f"{index // 8},{index % 8}"] = Button(
            label=target.name.removeprefix("GEX ").replace("_", "\n"), size=24, color="#73d9ff", destination=target.number, target_group=target.group
        )
    return result


def osc_inputs(profile, mode: str, address: str) -> list:
    """Find the active OSC mapping, including the closest inherited mode."""
    from gremlin import shared_state
    from gremlin.input_types import InputType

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
    return item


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
            if model in PANELS or " · " in model:
                self.panel.addItem(f"{model} - {name}", (model, group))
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


class Designer(QtWidgets.QDialog):
    """Edit profile drafts or a selected live Companion page."""

    def __init__(self, manager: Bitfocus, parent=None):
        super().__init__(parent)
        from gremlin.ui.ui_common import QDataComboBox, QDataPushButton

        self.manager = manager
        self.setWindowTitle("Bitfocus Companion  •  Page designer")
        self.resize(1110, 700)
        self.button = QDataPushButton
        self.loading = False
        self.key = None
        self.draft = None
        outer = QtWidgets.QVBoxLayout(self)
        live = QtWidgets.QHBoxLayout()
        outer.addLayout(live)
        live.addWidget(QtWidgets.QLabel("Companion pages"))
        self.live_pages = QDataComboBox()
        self.live_pages.setPlaceholderText("Select a Companion page to edit")
        self.live_pages.currentIndexChanged.connect(self._select_live_page)
        live.addWidget(self.live_pages, 1)
        live.addWidget(QDataPushButton("Refresh", clicked=lambda: self._run(self._connect)))
        live.addWidget(QDataPushButton("Browse...", clicked=lambda: self._run(self._load_companion)))
        from gremlin.bitfocus_banner import banner_enabled, set_banner_enabled
        self.banner = QtWidgets.QCheckBox("Made with GEX on startup")
        self.banner.setToolTip("Show the animated banner on connected Companion displays when GEX opens.")
        self.banner.setChecked(banner_enabled())
        self.banner.clicked.connect(set_banner_enabled)
        live.addWidget(self.banner)
        toolbar = QtWidgets.QHBoxLayout()
        outer.addLayout(toolbar)
        self.pages = QDataComboBox()
        self.pages.setPlaceholderText("Profile pages")
        self.pages.currentIndexChanged.connect(self._select_profile_page)
        toolbar.addWidget(QtWidgets.QLabel("Profile pages"))
        toolbar.addWidget(self.pages, 1)
        self.devices = QDataComboBox()
        for model in PANELS:
            self.devices.addItem(model, (model, ""))
        toolbar.addWidget(self.devices)
        toolbar.addWidget(QDataPushButton("Key spacing…", clicked=self._edit_spacing))
        self.connections = QDataComboBox()
        toolbar.addWidget(self.connections)
        toolbar.addWidget(QDataPushButton("New", clicked=lambda: self._discard_edits() and self._new()))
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
        body = QtWidgets.QHBoxLayout()
        outer.addLayout(body, 1)
        left = QtWidgets.QVBoxLayout()
        body.addLayout(left, 1)
        self.name = QtWidgets.QLineEdit()
        self.name.setPlaceholderText("Page name")
        left.addWidget(self.name)
        keys_area = QtWidgets.QScrollArea()
        keys_area.setWidgetResizable(True)
        keys_area.setFrameShape(QtWidgets.QFrame.Shape.NoFrame)
        keys_grid = QtWidgets.QWidget()
        self.grid = QtWidgets.QGridLayout(keys_grid)
        self.grid.setAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
        keys_area.setWidget(keys_grid)
        left.addWidget(keys_area, 1)
        self.note = QtWidgets.QLabel()
        self.note.setWordWrap(True)
        left.addWidget(self.note)
        self.update_existing = QDataPushButton("Update Companion page", clicked=lambda: self._run(self._update_existing))
        left.addWidget(self.update_existing)
        self.preview = QtWidgets.QCheckBox("Preview pressed / maximum")
        self.preview.toggled.connect(self._draw)
        left.addWidget(self.preview)
        self.mirror_dials = QtWidgets.QCheckBox("Show dial labels on adjacent touch keys")
        self.mirror_dials.setToolTip(
            "The stock Live driver uses the side strips as faders. Use columns 1 and 6 for short labels or leave them blank to use the dial names."
        )
        self.mirror_dials.clicked.connect(self._mirror_changed)
        left.addWidget(self.mirror_dials)
        self.startup = QtWidgets.QCheckBox("Show on this device at profile start")
        self.startup.setToolTip("Select one published startup page per Companion surface group. Save the GEX profile to keep this choice.")
        self.startup.clicked.connect(self._startup_changed)
        left.addWidget(self.startup)
        self.sample = QDataComboBox()
        self.sample.setEditable(True)
        self.sample.addItems(["", "deployed", "deploying", "retracting", "retracted", "on", "off", "warning", "fault", "unknown"])
        self.sample.lineEdit().setPlaceholderText("Preview a state or numeric value")
        self.sample.currentTextChanged.connect(self._draw)
        left.addWidget(self.sample)
        images = QtWidgets.QHBoxLayout()
        images.addWidget(QDataPushButton("Set image for preview state...", clicked=lambda: self._run(self._state_image)))
        images.addWidget(QDataPushButton("Clear state image", clicked=lambda: self._run(lambda: self._state_image(True))))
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
                    *{"span": (1, 64), "rows": (1, 64), "size": (1, 144), "destination": (-1, 9999), "argument": (0, 255), "decimals": (-1, 6)}.get(key, (-1e9, 1e9))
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
                line.addWidget(QDataPushButton("…", clicked=lambda checked=False, k=key: self._browse(k)))
            if key in ("image", "active"):
                line.addWidget(QDataPushButton("Library", clicked=lambda checked=False, k=key: self._run(lambda: self._library(k))))
            if key in ("command", "left", "right"):
                field_widget.setPlaceholderText("/osc/address")
                action = QDataPushButton("Actions...", clicked=lambda checked=False, k=key: self._run(lambda: self._actions(k)))
                self.action_buttons[key] = action
                line.addWidget(action)
                field_widget.textChanged.connect(lambda text, k=key: self._update_action_button(k))
                self._update_action_button(key)
            if key == "feedback":
                line.addWidget(QDataPushButton("Telemetry...", clicked=lambda: self._run(self._choose_telemetry)))
            if key == "destination":
                for kind, title in (("page", "Page…"), ("back", "Back"), ("index", "Index")):
                    line.addWidget(QDataPushButton(title, clicked=lambda checked=False, k=kind: self._run(lambda: self._quick_nav(k))))
            form.addRow(caption, line)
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
        form.addRow(QDataPushButton("Clear key", clicked=self._clear))
        footer = QtWidgets.QHBoxLayout()
        outer.addLayout(footer)
        for title, callback in (
            ("Save draft", self._save),
            ("Publish new page", self._publish),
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
            QtWidgets.QMessageBox.warning(self, "Companion", str(exc))

    def _refresh(self):
        # Adding the first item can select it before the rest of the list is ready.
        with QtCore.QSignalBlocker(self.pages):
            self.pages.clear()
            for page in self.manager.pages:
                self.pages.addItem(f"{page.number or 'Draft'}  ·  {page.name}")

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

    def _client(self):
        client = Companion()
        client.token = self.token.text().strip()
        return client

    def discover_pages(self):
        try:
            self._connect()
        except Exception as exc:
            self.note.setText(f"Companion unavailable. Use Refresh to retry. {exc}")

    def _set_live_pages(self, pages):
        with QtCore.QSignalBlocker(self.live_pages):
            self.live_pages.clear()
            for number, page in enumerate(pages, 1):
                self.live_pages.addItem(f"{number}  ·  {page['name'] or '(untitled)'}", page["id"])
            self._sync_live_selection()

    def _sync_live_selection(self):
        with QtCore.QSignalBlocker(self.live_pages):
            self.live_pages.setCurrentIndex(self.live_pages.findData(self.source["page"]["id"]) if self.source else -1)

    def _discard_edits(self):
        if self.draft == self.baseline and self.name.text() == self.baseline.name:
            return True
        return QtWidgets.QMessageBox.question(
            self, "Unsaved changes", "Discard the unsaved edits to this page?",
            QtWidgets.QMessageBox.StandardButton.Discard | QtWidgets.QMessageBox.StandardButton.Cancel,
            QtWidgets.QMessageBox.StandardButton.Cancel,
        ) == QtWidgets.QMessageBox.StandardButton.Discard

    def _select_profile_page(self, index):
        if index >= 0 and self._discard_edits():
            self._load(index)
        else:
            with QtCore.QSignalBlocker(self.pages):
                self.pages.setCurrentIndex(self.index)

    def _select_live_page(self, index):
        if index < 0:
            return
        try:
            if not self._discard_edits():
                return
            identity = self.live_pages.itemData(index)
            panel, group = self.devices.currentData()
            self.live_pages.setEnabled(False)
            with self._client() as client:
                data = client.export(index + 1)
            if data["page"]["id"] != identity:
                raise ValueError("Companion page order changed. Refresh the page list and try again.")
            root = Path(QtCore.QStandardPaths.writableLocation(QtCore.QStandardPaths.StandardLocation.AppLocalDataLocation))
            self._open_existing(index + 1, data, panel, group, root)
        except Exception as exc:
            QtWidgets.QMessageBox.warning(self, "Companion", str(exc))
        finally:
            self.live_pages.setEnabled(True)
            self._sync_live_selection()

    def _connect(self):
        with self._client() as client:
            version = client.version()
            self._set_live_pages(client.pages())
            devices = surfaces(client)
            connections = client.connections()
        self._populate_devices(devices, connections)
        self._select_device()
        api = "REST v2" if client.token else "local admin"
        self.note.setText(f"Companion {version} connected via {api}. {len(devices)} surfaces online. Select a Companion page to edit it.")

    def _populate_devices(self, devices, connections):
        while self.devices.count() > len(PANELS):
            self.devices.removeItem(self.devices.count() - 1)
        for group, model, name in devices:
            if (model in PANELS or " · " in model) and self.devices.findData((model, group)) < 0:
                self.devices.addItem(f"{model} • {name}", (model, group))
        self.connections.clear()
        for cid, data in connections.items():
            if data["moduleId"] == "generic-osc" and data["enabled"]:
                self.connections.addItem(data["label"], cid)

    def _select_device(self):
        for i in reversed(range(self.devices.count())):
            panel, group = self.devices.itemData(i)
            if panel == self.draft.panel and (not self.draft.group or self.draft.group == group):
                self.devices.setCurrentIndex(i)
                break
        else:
            self.devices.addItem(f"{self.draft.panel} (offline)", (self.draft.panel, self.draft.group))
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
            devices = surfaces(client)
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
        if not group:
            self.devices.setCurrentIndex(list(PANELS).index(panel))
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
                if ((target == "back" or isinstance(target, int) and target > 0) and device
                        and not any(o.get("isExpression") for o in options.values() if isinstance(o, dict))):
                    button.destination, button.target_group = (-1 if target == "back" else target), device
        draft.name = source["name"]
        self._edit(draft, index)
        self.source = data
        self._sync_live_selection()
        self.backups = root / "Companion" / "Backups"
        self.devices.setEnabled(False)
        self.update_existing.setText(f"Update Companion page {number}")
        self.update_existing.show()
        self.note.setText(f"Editing Companion page {number} · {draft.name}. Update saves in place after confirmation. Publish new page creates a copy.")

    def _update_existing(self):
        if self.source is None:
            return
        self._prepare(existing=True)
        number = self.baseline.number
        if self.index >= 0 and self.baseline.name.startswith("GEX ") and not self.draft.name.startswith("GEX "):
            raise ValueError("Keep the GEX prefix on a profile-managed page so its feedback and navigation stay active.")
        attach = self.index < 0 and any(b.feedback or b.span > 1 or b.rows > 1 or b.mode != "Button"
                                        for b in self.draft.buttons.values())
        detail = "\nThe widget settings and feedback bindings will also be added to this GEX profile." if attach else ""
        answer = QtWidgets.QMessageBox.question(
            self, "Update Companion page",
            f"Replace page {number} · {self.source['page']['name']} in Companion with these edits?\n"
            f"A backup will be saved in {self.backups}.{detail}",
            QtWidgets.QMessageBox.StandardButton.Yes | QtWidgets.QMessageBox.StandardButton.No,
            QtWidgets.QMessageBox.StandardButton.No,
        )
        if answer != QtWidgets.QMessageBox.StandardButton.Yes:
            return
        with self._client() as client:
            update = self.draft.build_update(self.source, self.baseline, client.connections(),
                                             redraw_spans=self._redraw_spans)
            saved, backup = client.update_page(number, self.source, update, self.backups)
        self.source = saved
        self._redraw_spans = False
        self.baseline = copy.deepcopy(self.draft)
        self._sync_live_selection()
        if self.live_pages.currentIndex() >= 0:
            self.live_pages.setItemText(self.live_pages.currentIndex(), f"{number}  ·  {self.draft.name}")
        message = f"Updated page {number}. Backup saved to {backup}"
        if attach:
            self.index = len(self.manager.pages)
            self.manager.pages.append(copy.deepcopy(self.draft))
            self.remove_page.setEnabled(True)
        if self.index >= 0:
            self.manager.pages[self.index] = copy.deepcopy(self.draft)
            self._refresh()
            with QtCore.QSignalBlocker(self.pages):
                self.pages.setCurrentIndex(self.index)
            message += "\nSave your GEX profile to keep the updated bindings."
        self.note.setText(message)

    def _edit(self, page, index):
        self.source = None
        self._sync_live_selection()
        self.baseline = copy.deepcopy(page)
        self._redraw_spans = False
        self.update_existing.hide()
        self.devices.setEnabled(True)
        self.draft = page
        self.mirror_dials.setVisible(page.panel == "Loupedeck Live")
        self.mirror_dials.setChecked(page.mirror_dials)
        self.startup.setEnabled(bool(index >= 0 and page.group and page.identity))
        self.startup.setChecked(bool(page.identity and self.manager.startup_pages.get(page.group) == page.identity))
        self.index = index
        with QtCore.QSignalBlocker(self.pages):
            self.pages.setCurrentIndex(index)
        self.remove_page.setEnabled(index >= 0)
        self.name.setText(page.name)
        self._select_device()
        while self.grid.count():
            old_key = self.grid.takeAt(0).widget()
            old_key.hide()
            old_key.deleteLater()
        self.keys = {}
        rows, cols = panel_size(page.panel)
        for row in range(rows):
            for col in range(cols):
                key = f"{row},{col}"
                widget = self.button("", clicked=lambda checked=False, k=key: self._pick(k))
                widget.setFixedSize(76, 76)
                widget.setIconSize(QtCore.QSize(68, 68))
                widget.setCheckable(True)
                widget.setToolTip(f"Row {row}, column {col}")
                self.keys[key] = widget
                self.grid.addWidget(widget, row, col)
        self.note.setText("Editing a local copy. Select a Companion page above to edit it in place.")
        with QtCore.QSignalBlocker(self.sample):
            self.sample.setEditText("")
        self._pick("0,0")

    def _pick(self, key):
        row, col = map(int, key.split(","))
        if key not in self.draft.buttons:
            for anchor, previous in self.draft.buttons.items():
                y, x = map(int, anchor.split(","))
                if y <= row < y + previous.rows and x <= col < x + previous.span:
                    key, row, col = anchor, y, x
                    break
        self.key = key
        self.heading.setText(f"{self.draft.panel}   /   Key {key}")
        self.loading = True
        rows, columns = panel_size(self.draft.panel)
        self.fields["span"].setMaximum(columns - col)
        self.fields["rows"].setMaximum(rows - row)
        button = self.draft.buttons.get(key, Button())
        for field_name, widget in self.fields.items():
            value = getattr(button, field_name)
            if isinstance(widget, QtWidgets.QComboBox):
                widget.setCurrentText(value)
            elif isinstance(widget, QtWidgets.QLineEdit):
                widget.setText(value.replace("\n", "\\n"))
            else:
                widget.setValue(value)
        self.loading = False
        self._draw()

    def _changed(self, *args):
        if self.loading:
            return
        button = self.draft.buttons.setdefault(self.key, Button())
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

    def _startup_changed(self, enabled):
        page = self.manager.pages[self.index]
        if enabled:
            self.manager.startup_pages[page.group] = page.identity
        else:
            self.manager.startup_pages.pop(page.group, None)
        self.note.setText("Save the GEX profile to keep the startup page setting.")

    def _mirror_changed(self, enabled):
        self.draft.mirror_dials = enabled
        self._draw()

    def _edit_spacing(self):
        model, _ = self.devices.currentData()
        dialog = QtWidgets.QDialog(self)
        dialog.setWindowTitle(f"Key spacing · {model}")
        form = QtWidgets.QFormLayout(dialog)
        form.addRow(QtWidgets.QLabel("Measure the gap between visible images as a percentage of one image.\n"
                                     "For a 4 mm gap and a 16 mm image, use 25%. Zero disables compensation.\n"
                                     "Applies to this model on this PC, including the startup banner."))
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
        gap_x, gap_y = key_gap(self.draft.panel)
        # The 76 px preview buttons already have 8 px of padding around their 68 px images.
        self.grid.setHorizontalSpacing(max(0, round(68 * gap_x / 100) - 8))
        self.grid.setVerticalSpacing(max(0, round(68 * gap_y / 100) - 8))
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
                    widget.setToolTip(f"{button.mode} · {button.span} × {button.rows} · Key {key}")
                    widget.setText("")
                    widget.setIcon(QtGui.QIcon(QtGui.QPixmap.fromImage(face.crop_key(image, dy, dx))))
        except ValueError as exc:
            self.note.setText(str(exc))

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
        hint = f"Edit GEX actions for {address}" if valid else "Enter an OSC address starting with / and containing no spaces."
        if not address:
            hint = "Create an OSC command for this gesture and edit its GEX actions."
        button.setToolTip(hint)
        field.setToolTip(hint)
        return valid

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
            address = self._suggested_address(gesture)
        matches = osc_inputs(profile, mode, address)
        if generated or not matches:
            if matches:
                message = f"This gesture has no OSC command. Use the existing OSC input {address} in {mode}?"
            else:
                message = f"No OSC command exists for this gesture in {mode}. GEX will create it automatically.\n\n{address}"
            if generated:
                button = self.draft.buttons.get(self.key)
                event = {"command": "down", "left": "rotate_left", "right": "rotate_right"}[gesture]
                if button and ((gesture == "command" and button.destination)
                               or (button.original and action_sets(button.original).get(event))):
                    message += "\n\nUpdating Companion will replace this gesture’s existing action."
            if QtWidgets.QMessageBox.question(
                self, "Set up OSC command", message,
                QtWidgets.QMessageBox.StandardButton.Ok | QtWidgets.QMessageBox.StandardButton.Cancel,
                QtWidgets.QMessageBox.StandardButton.Cancel,
            ) != QtWidgets.QMessageBox.StandardButton.Ok:
                return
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
        self._edit_osc_actions(item, address)

    def _edit_osc_actions(self, item, address):
        from gremlin.input_item import InputItemMappingWidget

        dialog = QtWidgets.QDialog(self)
        dialog.setWindowTitle(f"OSC actions - {address} - {item.profile_mode}")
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
            if not self.live_pages.count():
                self._connect()
            choices = [self.live_pages.itemText(i) for i in range(self.live_pages.count())]
            if not choices:
                self.note.setText("No Companion pages available. Connect to Companion and refresh.")
                return
            if kind == "index":
                # Prefer the navigation index published with this profile.
                ids = {p.identity for p in self.manager.pages if p.name.startswith("GEX Navigation")}
                indexes = [i for i in range(len(choices)) if self.live_pages.itemData(i) in ids]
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
        name = re.sub(r"[^a-z0-9_-]+", "_", self.name.text().lower()).strip("_") or "page"
        path = f"/gex/{name}/{self.key.replace(',', '/')}"
        return path if gesture == "command" else f"{path}/{gesture}"

    def _suggest(self):
        path = self.fields["command"].text() or self._suggested_address("command")
        self.fields["command"].setText(path)
        self.fields["feedback"].setText(path)

    def _clear(self):
        self.draft.buttons.pop(self.key, None)
        self._pick(self.key)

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
            if self.live_pages.count() + 1 == page.number:
                with QtCore.QSignalBlocker(self.live_pages):
                    self.live_pages.addItem(f"{page.number}  ·  {page.name}", page.identity)
            else:
                self.discover_pages()

    def _remove_page(self):
        if self.index < 0:
            return
        page = self.manager.pages[self.index]
        answer = QtWidgets.QMessageBox.question(
            self,
            "Remove from profile",
            f"Remove {page.name} and its feedback bindings from this profile? Any published page will remain in Companion.",
            QtWidgets.QMessageBox.StandardButton.Yes | QtWidgets.QMessageBox.StandardButton.No,
            QtWidgets.QMessageBox.StandardButton.No,
        )
        if answer != QtWidgets.QMessageBox.StandardButton.Yes:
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
            data = self.draft.build(client.connections())
            self.draft.number, self.draft.identity = client.append(data)
        self._store(self.draft)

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

    def _show(self):
        self.manager.show_page(self.draft.number)
