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


"""Render GEX indicators in physical Companion key coordinates."""

import math
from functools import lru_cache

from PySide6 import QtCore, QtGui

KEY = 144
SEGMENTS = ("7-segment", "14-segment")


def default_gap(model):
    """Starting estimates in percent of one visible key, adjustable per model."""
    model = model.casefold()
    if "loupedeck" in model:
        return 12.5
    if "stream deck" in model or "streamdeck" in model:
        return 37.5 if "xl" in model else 30.
    return 0.


@lru_cache(maxsize=64)
def key_gap(model):
    settings = QtCore.QSettings("GremlinEx", "Bitfocus")
    default = default_gap(model)
    return tuple(max(0., min(100., settings.value(f"spacing/{model}/{axis}", default, type=float)))
                 for axis in ("horizontal", "vertical"))


def save_key_gap(model, horizontal, vertical):
    settings = QtCore.QSettings("GremlinEx", "Bitfocus")
    settings.setValue(f"spacing/{model}/horizontal", horizontal)
    settings.setValue(f"spacing/{model}/vertical", vertical)
    key_gap.cache_clear()


def key_pitch(model):
    return tuple(KEY + round(KEY * gap / 100) for gap in key_gap(model))


def split_line(text, count, segmented=False):
    """Balance whole characters across keys. Keep decimal points with their digits."""
    if text.isascii():
        chars = list(text)
    else:
        # Qt boundaries are offsets in UTF-16, not Python string indices.
        finder = QtCore.QTextBoundaryFinder(QtCore.QTextBoundaryFinder.BoundaryType.Grapheme, text)
        data = text.encode("utf-16-le")
        chars = []
        start = 0
        while (end := finder.toNextBoundary()) >= 0:
            chars.append(data[start * 2:end * 2].decode("utf-16-le"))
            start = end
    cells = []
    for char in chars:
        if char == "." and cells and (segmented or cells[-1].isdigit()) and not cells[-1].endswith("."):
            cells[-1] += char
        else:
            cells.append(char)
    used = min(len(cells), count)
    if not used:
        return [""] * count
    left = (count - used) // 2
    parts = [""] * count
    for i in range(used):
        parts[left + i] = "".join(cells[round(i * len(cells) / used):round((i + 1) * len(cells) / used)])
    return parts


def _draw_line(painter, boxes, text, button, size):
    segmented = button.mode in SEGMENTS
    parts = split_line(text, len(boxes), segmented)
    color = QtGui.QColor(button.color)
    if segmented:
        from gremlin.ui.obs_overlay.segments import _FOURTEEN, _SEVEN, paint_segment_cells

        counts = [max(1, len(part.replace(".", "")) + int(part.startswith("."))) for part in parts]
        height = min(boxes[0].height(), min(box.width() for box in boxes) / (.66 * max(counts)))
        glyphs = _FOURTEEN if button.mode == "14-segment" else _SEVEN
        for box, part, count in zip(boxes, parts, counts):
            if not part:
                continue
            rect = QtCore.QRectF(box)
            rect.setHeight(height)
            rect.moveCenter(box.center())
            # Units such as ° and % have no LED mask. Render them without losing a cell.
            if any(char.upper() not in glyphs and char not in " ." for char in part):
                from dataclasses import replace
                _draw_line(painter, [rect], part, replace(button, mode="Readout"), max(1, int(height)))
            else:
                paint_segment_cells(painter, rect, text=part, count=count, fourteen=button.mode == "14-segment", color=color)
        return

    font = QtGui.QFont("Segoe UI")
    font.setBold(True)
    font.setPixelSize(size)
    metrics = QtGui.QFontMetricsF(font)
    scale = min(1.0, boxes[0].height() / metrics.height(),
                *(box.width() / max(1, metrics.horizontalAdvance(part), metrics.boundingRect(part).width())
                  for box, part in zip(boxes, parts)))
    painter.save()
    painter.setFont(font)
    painter.setPen(color)
    for box, part in zip(boxes, parts):
        painter.save()
        painter.translate(box.center())
        painter.scale(scale, scale)
        bounds = metrics.tightBoundingRect(part)
        painter.drawText(QtCore.QPointF(-bounds.center().x(), metrics.capHeight() / 2), part)
        painter.restore()
    painter.restore()


def draw_text(painter, button, text, *, band=None):
    """Allocate each line to a physical row before fitting the text to its keys."""
    lines = text.splitlines() or [""]
    pitch_x, pitch_y = button._pitch
    rows = 1 if band is not None else button.rows
    if len(lines) == 1 and rows > 1:
        lines = split_line(lines[0], rows, button.mode in SEGMENTS)
    if button.mode == "Readout" and rows == 1 and button.span == 2 and len(lines) == 2 and band is None:
        for i, line in enumerate(lines):
            _draw_line(painter, [QtCore.QRectF(i * pitch_x + 6, 6, 132, 132)], line, button, button.size * (i + 1))
        return
    per_row = math.ceil(len(lines) / rows)
    for index, line in enumerate(lines):
        row, slot = divmod(index, per_row)
        area = band if band is not None else QtCore.QRectF(0, row * pitch_y, painter.device().width(), KEY)
        height = area.height() / per_row
        boxes = []
        for col in range(button.span):
            cell = QtCore.QRectF(col * pitch_x, area.top() + slot * height, KEY, height).intersected(area)
            if cell.width() > 16:
                boxes.append(cell.adjusted(6, height * .05, -6, -height * .05))
        if boxes:
            size = button.size
            if len(lines) > 1 and button.mode == "Readout" and index:
                size *= 2
            _draw_line(painter, boxes, line, button, size)


def draw_instrument(painter, canvas, button, fraction, label):
    """Use the same axis painters as the overlay, with a key-safe value band."""
    from gremlin.ui.obs_overlay.widgets import paint_axis_fader, paint_axis_radial

    width, height = canvas.width(), canvas.height()
    vertical = height >= width
    accent = QtGui.QColor(button.color)
    style = dict(show_label=False, track="#2b4053", fill="#0c1926", border="#426178", border_width=1,
                 grid="#597589", fill_bar=accent.name(), fill_on="#ecf7ff", indicator_size=24,
                 orientation="vertical" if vertical else "horizontal", radio_steps=11)
    axis = 2 * fraction - 1
    if button.mode == "Fader":
        if vertical:
            rect = (width * .22, 10, width * .56, height - 62)
        else:
            rect = (10, 10, width - 20, height - 62)
        x, y, w, h = rect
        paint_axis_fader(painter, dict(x=x, y=y, w=w, h=h, style=style), axis)
        band = QtCore.QRectF(0, height - 48, width, 46)
    else:
        side = min(width, height)
        painter.save()
        painter.translate((width - side) / 2, (height - side) / 2)
        painter.scale(side / KEY, side / KEY)
        paint_axis_radial(painter, dict(x=0, y=0, w=KEY, h=KEY, style=style), axis)
        painter.restore()
        band_height = min(side * .30, KEY * .85)
        row_top = button.rows // 2 * button._pitch[1]
        y = row_top + (KEY - band_height) / 2 if button.rows % 2 else row_top
        band = QtCore.QRectF((width - side * .60) / 2, y, side * .60, band_height)
    draw_text(painter, button, label, band=band)
