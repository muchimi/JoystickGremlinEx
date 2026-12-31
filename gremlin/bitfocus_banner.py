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


"""One-shot startup animation for Companion surfaces with bitmap keys (this started as an experiment to verify on the device GEX is connected)"""

import hashlib
import json
import logging
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from PySide6 import QtCore, QtGui

import gremlin.config
from gremlin.bitfocus import PNG, Button, Companion, Page, _post, _surface_model, _verify, layer, new_control, option
from gremlin.bitfocus_widgets import key_gap

log = logging.getLogger("system")
ARTWORK = Path(__file__).resolve().parents[1] / "docs" / "assets" / "made-with-gex.png"
running = threading.Event()
WIPE_SECONDS = 0.45
HOLD_SECONDS = 1.1
_CACHE_VERSION = 1


def banner_enabled():
    return QtCore.QSettings("GremlinEx", "Bitfocus").value("startupBanner", True, type=bool)


def set_banner_enabled(enabled):
    QtCore.QSettings("GremlinEx", "Bitfocus").setValue("startupBanner", enabled)


def display_cells(surface, layout):
    """Return logical positions and native pixel dimensions for image-capable controls."""
    cells = {}
    offset = surface.get("offset") or {}
    presets = layout["stylePresets"]
    controls = layout["controls"].values()
    rows = 1 + max((c["row"] for c in controls), default=-1)
    cols = 1 + max((c["column"] for c in controls), default=-1)
    rotation = surface.get("rotation")
    for control in controls:
        preset = control.get("stylePreset", "default")
        bitmap = presets.get(preset, {}).get("bitmap")
        if not bitmap or preset.startswith("strip_"):
            continue
        row, col = control["row"], control["column"]
        if row < 0 or col < 0 or not (0 < bitmap["w"] <= 1024 and 0 < bitmap["h"] <= 1024):
            continue
        w, h = bitmap["w"], bitmap["h"]
        if rotation == "surface90":
            row, col, w, h = col, rows - row - 1, h, w
        elif rotation == "surface-90":
            row, col, w, h = cols - col - 1, row, h, w
        elif rotation == "surface180":
            row, col = rows - row - 1, cols - col - 1
        cells[row + offset.get("rows", 0), col + offset.get("columns", 0)] = w, h
    return cells


def banner_tiles(cells, artwork, gaps=None):
    """Fit the complete banner into the display's pixel aspect ratio before slicing it."""
    rows = sorted({r for r, c in cells})
    columns = sorted({c for r, c in cells})
    widths = {c: max(w for (y, x), (w, h) in cells.items() if x == c) for c in columns}
    heights = {r: max(h for (y, x), (w, h) in cells.items() if y == r) for r in rows}
    # Include bezels inside the canvas, then crop just the visible rectangles.
    gaps = gaps or {}

    def origins(sizes, axis):
        offsets = {}
        end = 0
        extent = 0
        for index, size in sizes.items():
            offsets[index] = end
            extent = end + size
            end = extent + max((gap[axis] for pos, gap in gaps.items() if pos[1 - axis] == index), default=0)
        return offsets, extent

    xs, width = origins(widths, 0)
    ys, height = origins(heights, 1)
    if width * height > 16_000_000:
        raise ValueError("Companion display exceeds the banner canvas limit")
    canvas = QtGui.QImage(width, height, QtGui.QImage.Format.Format_RGB32)
    canvas.fill(QtGui.QColor("#09182b"))
    bounds = QtCore.QRect(QtCore.QPoint(), artwork.size().scaled(canvas.size(), QtCore.Qt.AspectRatioMode.KeepAspectRatio))
    bounds.moveCenter(canvas.rect().center())
    with QtGui.QPainter(canvas) as painter:
        painter.setRenderHint(QtGui.QPainter.RenderHint.SmoothPixmapTransform)
        painter.drawImage(bounds, artwork)
    tiles = {}
    for row, col in cells:
        w, h = cells[row, col]
        tile = canvas.copy(xs[col], ys[row], w, h)
        # Companion accepts square key artwork and scales it to the device's native bitmap.
        tile = tile.scaled(144, 144, QtCore.Qt.AspectRatioMode.IgnoreAspectRatio, QtCore.Qt.TransformationMode.SmoothTransformation)
        final = encode(tile)
        with QtGui.QPainter(tile) as painter:
            glow = QtGui.QLinearGradient(0, 0, 0, 144)
            glow.setColorAt(0, QtGui.QColor("#0033cfff"))
            glow.setColorAt(0.84, QtGui.QColor("#5533cfff"))
            glow.setColorAt(0.94, QtGui.QColor("#a8faff"))
            glow.setColorAt(1, QtGui.QColor("#1887c8"))
            painter.fillRect(tile.rect(), glow)
        tiles[row, col] = encode(tile), final
    return tiles


def encode(image):
    buffer = QtCore.QBuffer()
    buffer.open(QtCore.QIODevice.OpenModeFlag.WriteOnly)
    image.save(buffer, "PNG")
    return PNG + bytes(buffer.data().toBase64()).decode()


def _cached_tiles(cells, artwork, gaps):
    """Reuse PNG pairs across launches. A spacing or artwork edit replaces the grid's cache."""
    root = QtCore.QStandardPaths.writableLocation(QtCore.QStandardPaths.StandardLocation.CacheLocation)
    if not root:
        return banner_tiles(cells, artwork, gaps)
    positions = sorted(cells)
    geometry = [(pos, cells[pos]) for pos in positions]
    grid = hashlib.sha256(json.dumps(geometry).encode()).hexdigest()
    path = Path(root) / "bitfocus-banner" / (grid + ".json")
    signature = hashlib.sha256(artwork.constBits())
    signature.update(json.dumps([_CACHE_VERSION, artwork.width(), artwork.height(),
                                 [gaps.get(pos, (0, 0)) for pos in positions]]).encode())
    key = signature.hexdigest()
    try:
        if path.stat().st_size <= 16 * 1024 * 1024: # @IgnoreException
            saved = json.loads(path.read_bytes())
            if isinstance(saved, dict) and saved.get("key") == key:
                frames = saved.get("frames")
                if (isinstance(frames, list) and len(frames) == len(positions)
                        and all(isinstance(pair, list) and len(pair) == 2
                                and all(isinstance(png, str) and png.startswith(PNG) for png in pair)
                                for pair in frames)):
                    return dict(zip(positions, map(tuple, frames)))
    except (OSError, ValueError, RecursionError):
        pass
    tiles = banner_tiles(cells, artwork, gaps)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        output = QtCore.QSaveFile(str(path))
        if output.open(QtCore.QIODevice.OpenModeFlag.WriteOnly):
            output.write(json.dumps({"key": key, "frames": [tiles[pos] for pos in positions]}).encode())
            output.commit()
    except OSError:
        log.debug("Companion banner cache unavailable", exc_info=True)
    return tiles


def _targets(client):
    layouts = client.call("surfaces.watchSurfaceLayouts", method="subscription")
    groups = client.call("surfaces.watchSurfaces", method="subscription")
    for group in next(e["info"] for e in groups if e["type"] == "init").values():
        cells = {}
        gaps = {}
        for surface in group["surfaces"]:
            if not surface["isConnected"] or surface.get("locked"):
                continue
            name = surface["type"].casefold()
            if not any(model in name for model in ("stream deck", "streamdeck", "loupedeck")):
                continue
            layout = layouts.get(surface["id"], {}).get("layout")
            if layout:
                visible = display_cells(surface, layout)
                gx, gy = key_gap(_surface_model(surface))
                if surface.get("rotation") in ("surface90", "surface-90"):
                    gx, gy = gy, gx
                cells.update(visible)
                gaps.update({pos: (round(w * gx / 100), round(h * gy / 100)) for pos, (w, h) in visible.items()})
        if cells:
            yield group["id"], cells, gaps


def _temporary_page(group, cells, number):
    # Keep the operational keys and their native Companion actions untouched.
    rows = 1 + max(y for y, x in cells)
    cols = max(2, 1 + max(x for y, x in cells))
    page = Page("GEX Startup " + uuid.uuid4().hex, f"Companion · {rows}×{cols}", group)
    page.buttons["0,0"] = Button(destination=number)
    page.buttons["0,1"] = Button(destination=-1)
    return page


def _initial_frame(page, tiles):
    """Include every lit tile in the import so the first visible frame is complete."""
    data = page.build({})
    controls = data["page"]["controls"]
    for (row, col), (glow, _) in tiles.items():
        line = controls.setdefault(str(row), {})
        if str(col) not in line:
            line[str(col)] = new_control()
        layer(line[str(col)], "image")["base64Image"] = option(glow)
    return data


def _play(client, artwork):
    displays = []
    shown = set()
    try:
        for group, cells, gaps in _targets(client):
            tiles = _cached_tiles(cells, artwork, gaps)
            page = _temporary_page(group, cells, len(client.pages()) + 1)
            page.number, page.identity = client.append(_initial_frame(page, tiles))
            displays.append((page, tiles))
            if page.number != page.buttons["0,0"].destination:
                raise ValueError("Companion page order changed during startup")
        if not displays:
            return False
        pages = client.pages()
        for page, tiles in displays:
            _verify(pages, page.number, page.identity, page.name)
            _post(page.number, 0, 0, "press", {})
            shown.add(page.identity)
        # Clear the glow one band at a time. Only independent key writes overlap.
        bands = []
        for page, tiles in displays:
            axis = 0 if len({r for r, c in tiles}) > 1 else 1
            lines = sorted({pos[axis] for pos in tiles})
            bands.append([[pos for pos in tiles if pos[axis] == line] for line in lines])
        count = max(map(len, bands))
        started = time.monotonic()
        with ThreadPoolExecutor(max_workers=4, thread_name_prefix="GEX-banner") as pool:
            for step in range(count):
                time.sleep(max(0, started + WIPE_SECONDS * (step + 1) / count - time.monotonic()))
                pages = client.pages()
                pending = []
                for (page, tiles), lines in zip(displays, bands):
                    if step >= len(lines):
                        continue
                    _verify(pages, page.number, page.identity, page.name)
                    for row, col in lines[step]:
                        style = {"png64": tiles[row, col][1], "text": ""}
                        pending.append(pool.submit(_post, page.number, row, col, "style", style))
                for job in pending:
                    job.result()
        verbose = gremlin.config.Configuration().verbose_mode_plugin
        if verbose:
            log.info("Companion: Made with GEX sent to %d display groups (%s image keys)", len(displays), ", ".join(str(len(tiles)) for _, tiles in displays))
        time.sleep(HOLD_SECONDS)
        return True
    finally:
        for page, _ in reversed(displays):
            try:
                pages = client.pages()
                _verify(pages, page.number, page.identity, page.name)
                if page.identity in shown:
                    try:
                        _post(page.number, 0, 1, "press", {})
                        time.sleep(0.08)
                    except Exception:
                        log.exception("Companion could not restore the previous page on %s", page.panel)
                # Only remove our own page, and never renumber a user's new page.
                pages = client.pages()
                _verify(pages, page.number, page.identity, page.name)
                if len(pages) == page.number:
                    if client.call("pages.remove", {"pageNumber": page.number}) != "ok":
                        log.warning("Companion did not remove %s", page.name)
                else:
                    log.warning("Companion page order changed. Retained %s to avoid renumbering other pages.", page.name)
            except Exception:
                log.exception("Companion could not retire startup page %s", page.name)


def _run():
    try:
        import socket

        image = QtGui.QImage(str(ARTWORK))
        if image.isNull():
            raise ValueError("Made with GEX artwork is unavailable")
        # Companion's listener can come up before its USB displays. Only retry
        # discovery, never replay a partially completed page operation.
        for attempt in range(4):
            if attempt:
                time.sleep(1)
            try:
                with socket.create_connection(("127.0.0.1", 8010), timeout=0.35):
                    pass
            except OSError:
                if attempt == 3:
                    log.info("Companion startup banner skipped: local server unavailable")
                    return
                continue
            with Companion() as client:
                if not client.uses_modern_export():
                    log.info("Companion startup banner requires Companion 5.2 or newer")
                    return
                if _play(client, image):
                    return
        log.info("Companion startup banner skipped: no connected, unlocked image displays")
    except Exception as exc:
        log.info("Companion startup banner unavailable: %s", exc)
    finally:
        running.clear()


def schedule(window):
    """Wait for startup profile loading without blocking Qt or replaying on profile switches."""
    if not banner_enabled():
        log.info("Companion startup banner disabled")
        return

    def after_load():
        if window.isProfileLoading():
            QtCore.QTimer.singleShot(250, window, after_load)
        else:
            start()

    QtCore.QTimer.singleShot(250, window, after_load)


def start():
    if banner_enabled() and not running.is_set():
        verbose = gremlin.config.Configuration().verbose_mode_plugin
        if verbose:
            log.info("Companion: starting Made with GEX display discovery")
        running.set()
        QtCore.QThreadPool.globalInstance().start(_run)
