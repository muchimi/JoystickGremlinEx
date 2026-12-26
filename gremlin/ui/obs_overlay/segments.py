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


"""Glyphs, numeric formatting, and drawing for panel segment displays."""

import math
import re
from functools import lru_cache

from PySide6 import QtCore, QtGui

MIN_CELLS = 1
MAX_CELLS = 64  # Full vehicle names on editable cockpit panels.
_NUMBER = re.compile(r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)\Z")

_DIGITS = {
    "0": "abcdef", "1": "bc", "2": "abdeg", "3": "abcdg", "4": "bcfg",
    "5": "acdfg", "6": "acdefg", "7": "abc", "8": "abcdefg", "9": "abcdfg",
}
_SEVEN = {
    **_DIGITS, "A": "abcefg", "B": "cdefg", "C": "adef", "D": "bcdeg", "E": "adefg",
    "F": "aefg", "H": "bcefg", "I": "bc", "J": "bcde", "L": "def", "N": "ceg",
    "O": "abcdef", "P": "abefg", "R": "eg", "S": "acdfg", "T": "defg", "U": "bcdef",
    "Y": "bcdfg", "-": "g", "_": "d",
}
_FOURTEEN = {
    **{digit: parts.replace("g", "gh") for digit, parts in _DIGITS.items()},
    "A": "abcefgh", "B": "abcdhjm", "C": "adef", "D": "abcdjm", "E": "adefgh",
    "F": "aefgh", "G": "acdefh", "H": "bcefgh", "I": "adjm", "J": "bcde",
    "K": "efgkn", "L": "def", "M": "bcefik", "N": "bcefin", "O": "abcdef",
    "P": "abefgh", "Q": "abcdefn", "R": "abefghn", "S": "acdfgh", "T": "ajm",
    "U": "bcdef", "V": "efkl", "W": "bcefln", "X": "ikln", "Y": "ikm", "Z": "adkl",
    "-": "gh", "+": "ghjm", "_": "d", "/": "kl", "\\": "in", "=": "dgh",
}
_OUTER_LINES = {
    "a": (0.19, 0.08, 0.77, 0.08),
    "b": (0.84, 0.13, 0.84, 0.44),
    "c": (0.84, 0.55, 0.84, 0.86),
    "d": (0.19, 0.91, 0.77, 0.91),
    "e": (0.12, 0.55, 0.12, 0.86),
    "f": (0.12, 0.13, 0.12, 0.44),
}
_INNER_LINES = {
    "g": (0.18, 0.495, 0.452, 0.495),
    "h": (0.508, 0.495, 0.785, 0.495),
    "i": (0.20, 0.15, 0.435, 0.442),
    "j": (0.48, 0.14, 0.48, 0.44),
    "k": (0.76, 0.15, 0.525, 0.442),
    "l": (0.20, 0.84, 0.435, 0.55),
    "m": (0.48, 0.548, 0.48, 0.852),
    "n": (0.76, 0.84, 0.525, 0.55),
}


def _setting_int(value, minimum, maximum, default):
    try:
        return max(minimum, min(maximum, int(value)))
    except (TypeError, ValueError, OverflowError):
        return default


def segment_count(style):
    return _setting_int(style.get("segment_count"), MIN_CELLS, MAX_CELLS, 6)


def segment_decimals(style):
    return _setting_int(style.get("segment_decimals"), -1, 6, -1)


def segment_min_digits(style):
    return _setting_int(style.get("segment_min_digits"), 1, MAX_CELLS, 1)


def format_segment_value(value, decimals=-1, min_digits=1):
    """Keep incoming text intact and pad numeric values before the decimal point."""
    if isinstance(value, str):
        return value.strip()
    if isinstance(value, int):
        text = str(int(value)) + (f".{'0' * decimals}" if decimals > 0 else "")
    elif isinstance(value, float) and math.isfinite(value):
        text = f"{value:.{decimals}f}" if decimals >= 0 else f"{value:.3f}".rstrip("0").rstrip(".")
    else:
        return ""
    whole, point, fraction = text.partition(".")
    return whole.zfill(min_digits + whole.startswith("-")) + point + fraction


def segment_cells(text, count):
    """Pack text into cells, attaching a decimal point to the preceding glyph."""
    text = text.strip().upper()
    numeric = _NUMBER.fullmatch(text) is not None
    cells = []
    for char in text:
        if char == "." and cells and not cells[-1][1]:
            cells[-1] = (cells[-1][0], True)
        else:
            cells.append((" " if char == "." else char, char == "."))
        if len(cells) > count:
            if numeric:
                return [("-", False)] * count
            return cells[:count]
    padding = [(" ", False)] * (count - len(cells))
    return padding + cells if numeric else cells + padding


def _beveled_segment(line, thickness):
    x1, y1, x2, y2 = line
    start, end = QtCore.QPointF(x1, y1), QtCore.QPointF(x2, y2)
    delta = end - start
    direction = delta / math.hypot(delta.x(), delta.y())
    side = QtCore.QPointF(-direction.y(), direction.x()) * (thickness / 2)
    bevel = direction * (thickness * 0.36)
    return QtGui.QPolygonF([
        start, start + bevel + side, end - bevel + side, end,
        end - bevel - side, start + bevel - side,
    ])


@lru_cache(maxsize=2)
def _segments(fourteen):
    middle = _INNER_LINES if fourteen else {"g": (0.18, 0.495, 0.785, 0.495)}
    return tuple(
        (key, _beveled_segment(line, 0.054 if key in "ijklmn" else 0.081))
        for key, line in {**_OUTER_LINES, **middle}.items()
    )


@lru_cache(maxsize=2)
def web_segment_geometry(fourteen):
    """Use the same normalized LED outlines and character maps in both renderers."""
    return {
        "glyphs": _FOURTEEN if fourteen else _SEVEN,
        "segments": {key: [(p.x(), p.y()) for p in polygon] for key, polygon in _segments(fourteen)},
    }


def paint_segment_cells(painter, rect, *, text, count, fourteen, color, masks=None):
    """Draw lit glyphs on the dim segments of a powered display."""
    if rect.isEmpty():
        return
    # Keep the proportions of each LED aperture as the whole display is resized.
    height = min(rect.height(), rect.width() / (count * 0.66))
    width = height * 0.66
    origin = rect.center() - QtCore.QPointF(width * count / 2, height / 2)
    dim = QtGui.QColor(color)
    dim.setAlphaF(color.alphaF() * (0.09 if text.strip() else 0.20))
    glyphs = _FOURTEEN if fourteen else _SEVEN
    painter.save()
    painter.translate(origin)
    painter.scale(width, height)
    painter.setPen(QtCore.Qt.PenStyle.NoPen)
    if masks is None:
        cells = [(glyphs.get(char, ""), decimal) for char, decimal in segment_cells(text, count)]
    else:
        cells = [
            ("".join(key for bit, key in enumerate("abcdefg") if mask & (1 << bit)), bool(mask & 0x80))
            for mask in masks
        ]
    for active, decimal in cells:
        for key, outline in _segments(fourteen):
            painter.setBrush(color if key in active else dim)
            painter.drawPolygon(outline)
        painter.setBrush(color if decimal else dim)
        painter.drawEllipse(QtCore.QPointF(0.935, 0.897), 0.045, 0.029)
        painter.translate(1, 0)
    painter.restore()
