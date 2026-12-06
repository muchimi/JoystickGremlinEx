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

"""gauge data structures and rendering logic

analog gauges are assembled via layers, starting with a bezel, faceplate, tick marks, needle and a cover panel/overlay.
The layers are independent and may be optional depending on the desired effect.

The model is based on how most analog gauges are constructed for virtual panels and flight simulation.

"""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from PySide6 import QtCore, QtGui

GAUGE_LAYERS = (
    ("face_image", "Face"),
    ("tick_image", "Tick mark plate"),
    ("bezel_image", "Bezel"),
    ("cover_image", "Cover panels"),
)
NEEDLE_TYPES = ("Pointer", "Blade", "Line", "Altimeter", "Artwork")
NEEDLE_DETAIL_RANGES = {
    "edge_width": (0, 12),
    "center_line_width": (0, 12),
    "hub_diameter": (0, 60),
}
GAUGE_LAYOUTS = ("dial", "horizontal", "vertical")
CLOCK_SOURCES = {
    "clock_hour": "Clock hours (0–12)",
    "clock_minute": "Clock minutes (0–60)",
    "clock_second": "Clock seconds (0–60)",
}
NEEDLE_LIMIT = 32
MAJOR_TICK_LIMIT = 61
NEEDLE_SPEED_RANGE = (1, 36000)
NEEDLE_FRAME_MS = 16
_COLORS = ("#f6c45e", "#74d6ff", "#ff7b80", "#a9e68a")
_ARTWORK_DIR = Path(__file__).resolve().with_name("assets")


def default_needle(index=0, *, shape="Pointer"):
    altimeter = shape == "Altimeter"
    return {
        "name": f"Needle {index + 1}",
        "shape": shape,
        "color": _COLORS[index % len(_COLORS)],
        "anchor_x": 50.0,
        "anchor_y": 50.0,
        "length": 75.0,
        "width": 12.0 if altimeter else 5.0,
        "edge_width": 0.0,
        "edge_color": "#111820",
        "center_line_width": 0.0,
        "center_line_color": "#ffffff",
        "hub_diameter": 16.0 if altimeter else 8.0,
        "image_path": "",
        "image_pivot_x": 50.0,
        "image_pivot_y": 90.0,
        "input_min": -1.0,
        "input_max": 1.0,
        "angle_min": -135.0,
        "angle_max": 135.0,
        "wrap": False,
        "preview": -0.25,
        "binding": {"source": "physical", "input_type": "axis", "input_id": 0},
    }


def default_gauge():
    return {
        **dict.fromkeys((key for key, _ in GAUGE_LAYERS), ""),
        "layout": "dial",
        "travel_start": 10.0,
        "travel_end": 90.0,
        "needle_motion": "smooth",
        "needle_rotation_speed": 420.0,
        "needle_travel_speed": 270.0,
        "caption": "GAUGE",
        "units": "",
        "scale_min": 0.0,
        "scale_max": 100.0,
        "start": -135.0,
        "end": 135.0,
        "divisions": 10,
        "minor_ticks": 4,
        "tick_marks": None,
        "show_tick_labels": True,
        "legend": False,
        "needles": [default_needle()],
    }


def _number(value, fallback, low=-1e9, high=1e9):
    """ number clamp"""
    try:
        value = float(value)  # @IgnoreException
    except TypeError, ValueError, OverflowError:
        return fallback
    return min(high, max(low, value)) if math.isfinite(value) else fallback


def normalize_gauge(raw):
    """normalize gauge data for the renderer"""
    gauge = default_gauge()
    if not isinstance(raw, dict):
        return gauge
    for key in ("caption", "units", *(key for key, _ in GAUGE_LAYERS)):
        gauge[key] = str(raw.get(key, gauge[key]) or "")
    if raw.get("layout") in GAUGE_LAYOUTS:
        gauge["layout"] = raw["layout"]
    if raw.get("needle_motion") == "instant":
        gauge["needle_motion"] = "instant"
    for key in ("needle_rotation_speed", "needle_travel_speed"):
        gauge[key] = _number(raw.get(key), gauge[key], *NEEDLE_SPEED_RANGE)
    for key in ("travel_start", "travel_end"):
        gauge[key] = _number(raw.get(key), gauge[key], 0, 100)
    for key in ("scale_min", "scale_max", "start", "end"):
        limit = 3600 if key in ("start", "end") else 1e9
        gauge[key] = _number(raw.get(key), gauge[key], -limit, limit)
    gauge["divisions"] = int(_number(raw.get("divisions"), gauge["divisions"], 1, 60))
    gauge["minor_ticks"] = int(_number(raw.get("minor_ticks"), gauge["minor_ticks"], 0, 12))
    gauge["show_tick_labels"] = bool(raw.get("show_tick_labels", True))
    gauge["tick_marks"] = _normalize_tick_marks(raw.get("tick_marks"))
    gauge["legend"] = bool(raw.get("legend"))
    linear = gauge["layout"] != "dial"
    if linear:
        gauge["needles"][0]["shape"] = "Bar"
    needles = raw.get("needles")
    if not isinstance(needles, list):
        return gauge
    gauge["needles"] = []
    for entry in needles[:NEEDLE_LIMIT]:
        if not isinstance(entry, dict):
            continue
        shape = entry.get("shape")
        if linear and shape != "Artwork":
            shape = "Bar"
        elif shape not in NEEDLE_TYPES:
            shape = "Pointer"
        needle = default_needle(len(gauge["needles"]), shape=shape)
        needle["name"] = str(entry.get("name") or needle["name"])
        needle["image_path"] = str(entry.get("image_path") or "")
        for key in ("image_pivot_x", "image_pivot_y"):
            needle[key] = _number(entry.get(key), needle[key], 0, 100)
        for key in ("color", "edge_color", "center_line_color"):
            color = QtGui.QColor(str(entry.get(key) or ""))
            if color.isValid():
                needle[key] = color.name()
        for key in ("input_min", "input_max", "preview"):
            needle[key] = _number(entry.get(key), needle[key])
        for key in ("angle_min", "angle_max"):
            needle[key] = _number(entry.get(key), needle[key], -3600, 3600)
        for key in ("anchor_x", "anchor_y", "length", "width"):
            needle[key] = _number(entry.get(key), needle[key], 1 if key == "width" else 0, 24 if key == "width" else 100)
        for key, bounds in NEEDLE_DETAIL_RANGES.items():
            needle[key] = _number(entry.get(key), needle[key], *bounds)
        needle["wrap"] = bool(entry.get("wrap"))
        binding = entry.get("binding")
        if isinstance(binding, dict):
            source = binding.get("source")
            if source not in ("physical", "vjoy", "osc", "telemetry", "custom", "fixed", *CLOCK_SOURCES):
                source = "physical"
            needle["binding"].update(
                source=source,
                device_guid=str(binding.get("device_guid") or ""),
                device_name=str(binding.get("device_name") or ""),
                vjoy_id=int(_number(binding.get("vjoy_id"), 0, 0, 65535)),
                input_id=int(_number(binding.get("input_id"), 0, 0, 65535)),
                invert=bool(binding.get("invert")),
                custom_name=str(binding.get("custom_name") or "").strip(),
            )
            if isinstance(binding.get("disabled_binding"), dict):
                needle["binding"]["disabled_binding"] = binding["disabled_binding"]
            for message in ("osc", "telemetry"):
                needle["binding"][f"{message}_address"] = str(binding.get(f"{message}_address") or "")
                needle["binding"][f"{message}_argument"] = int(_number(binding.get(f"{message}_argument"), 1, 1, 256))
        gauge["needles"].append(needle)
    if not gauge["needles"]:
        gauge["needles"] = [default_needle()]
        if linear:
            gauge["needles"][0]["shape"] = "Bar"
    return gauge


def iter_gauge_artwork(gauge):
    """Yield the fields holding paths for the face layers and individual needles."""
    for key, _ in GAUGE_LAYERS:
        if gauge.get(key):
            yield gauge, key
    needles = gauge.get("needles")
    if isinstance(needles, list):
        for needle in needles:
            if isinstance(needle, dict) and needle.get("image_path"):
                yield needle, "image_path"


def _needle_fraction(needle, value):
    """Calculate the fractional position of the needle within its input range."""
    if value is None:
        value = needle["preview"]
    minimum, maximum = needle["input_min"], needle["input_max"]
    fraction = (value - minimum) / (maximum - minimum) if maximum != minimum else 0.0
    if needle["wrap"]:
        fraction = fraction % 1.0 if math.isfinite(fraction) else 0.0
    else:
        fraction = min(1.0, max(0.0, fraction))
    return fraction


def needle_angle(needle, value):
    """ angle clamp """
    return needle["angle_min"] + _needle_fraction(needle, value) * (needle["angle_max"] - needle["angle_min"])


def gauge_values(gauge, read_input, now=None):
    """ clock values for the current time """
    now = now or datetime.now()
    second = now.second + now.microsecond / 1e6
    minute = now.minute + second / 60
    clock = {
        "clock_second": second,
        "clock_minute": minute,
        "clock_hour": now.hour % 12 + minute / 60,
    }
    return tuple(
        clock[binding["source"]] if binding["source"] in clock else read_input(binding) for binding in (needle["binding"] for needle in gauge["needles"])
    )


def _needle_positions(gauge, values):
    measurements = values if isinstance(values, (tuple, list)) else ()
    linear = gauge.get("layout", "dial") != "dial"
    positions = []
    for index, needle in enumerate(gauge["needles"]):
        value = measurements[index] if index < len(measurements) else None
        position = 100 * _needle_fraction(needle, value) if linear else needle_angle(needle, value)
        positions.append(position)
    return tuple(positions)


@dataclass(frozen=True)
class GaugeReading:
    values: tuple
    positions: tuple[float, ...]


class GaugeNeedleMotion:
    """Follow sampled targets with a speed limit and a gradual start and stop."""

    def __init__(self):
        self.layout = None
        self.positions = ()
        self._targets = ()
        self._velocities = ()
        self._circular = ()
        self._speed = 0.0
        self._updated_at = 0.0

    @property
    def moving(self):
        return self.positions != self._targets

    def set_target(self, gauge, values, now):
        layout = gauge.get("layout", "dial")
        targets = _needle_positions(gauge, values)
        previous = self.positions
        if gauge["needle_motion"] == "instant" or layout != self.layout or len(targets) != len(previous):
            self.positions = targets
            self._velocities = (0.0,) * len(targets)
            self._updated_at = now
        elif not self.moving:
            self._updated_at = now
        self.layout = layout
        self._targets = targets
        self._speed = gauge["needle_rotation_speed"] if layout == "dial" else gauge["needle_travel_speed"]
        self._circular = tuple(
            layout == "dial"
            and (needle["wrap"] or needle["binding"]["source"] in CLOCK_SOURCES)
            and math.isclose(abs(needle["angle_max"] - needle["angle_min"]), 360.0)
            for needle in gauge["needles"]
        )
        return self.positions != previous

    def step(self, now):
        # Bound motion per frame after a delayed paint or a busy UI thread.
        elapsed = min(2 * NEEDLE_FRAME_MS / 1000, max(0.0, now - self._updated_at))
        self._updated_at = now
        if not elapsed or not self.moving:
            return False
        previous = self.positions
        positions, velocities = [], []
        blend = -math.expm1(-elapsed / 0.035)
        for current, target, velocity, circular in zip(previous, self._targets, self._velocities, self._circular):
            distance = target - current
            if circular:
                distance = math.remainder(distance, 360.0)
            # Slow down near the target and ramp up after a direction change.
            if distance * velocity <= 0:
                velocity = 0.0
            else:
                velocity = math.copysign(min(abs(velocity), self._speed), velocity)
            desired = math.copysign(min(self._speed, abs(distance) / 0.045), distance)
            next_velocity = velocity + (desired - velocity) * blend
            travel = (velocity + next_velocity) * elapsed / 2
            if abs(distance) <= max(abs(travel), 0.03):
                positions.append(target)
                velocities.append(0.0)
            else:
                positions.append(current + travel)
                velocities.append(next_velocity)
        self.positions = tuple(positions)
        self._velocities = tuple(velocities)
        return self.positions != previous


def _dial_point(angle, radius):
    angle = math.radians(angle)
    return QtCore.QPointF(100 + radius * math.sin(angle), 100 - radius * math.cos(angle))


def _text(painter, rect, text, size, color="#e7eef4", bold=False):
    if not text:
        return
    font = QtGui.QFont(painter.font())
    font.setPixelSize(size)
    font.setBold(bold)
    painter.setFont(font)
    painter.setPen(QtGui.QColor(color))
    painter.drawText(rect, QtCore.Qt.AlignmentFlag.AlignCenter, text)


def _normalize_tick_marks(raw):
    if not isinstance(raw, list):
        return None
    marks = {}
    for entry in raw[:MAJOR_TICK_LIMIT]:
        if isinstance(entry, dict):
            value = _number(entry.get("value"), None)
            if value is not None:
                marks[value] = {"value": value, "label": str(entry.get("label") or "")[:32]}
    return list(marks.values())


def parse_tick_marks(text):
    """Read one major tick value and optional label per line for text tick mark defintions."""
    marks = []
    seen = set()
    for line_number, line in enumerate(text.splitlines(), 1):
        if not line.strip():
            continue
        number, separator, label = line.partition("|")
        try:
            value = float(number.strip())
        except ValueError:
            raise ValueError(f"Line {line_number} must start with a number.") from None
        if not math.isfinite(value) or abs(value) > 1e9:
            raise ValueError(f"Line {line_number} must start with a number between −1 billion and 1 billion.")
        if value in seen:
            raise ValueError(f"Line {line_number} repeats a tick value.")
        seen.add(value)
        marks.append({"value": value, "label": label.strip()[:32] if separator else f"{value:.4g}"})
        if len(marks) > MAJOR_TICK_LIMIT:
            raise ValueError(f"Use up to {MAJOR_TICK_LIMIT} major ticks.")
    if not marks:
        raise ValueError("Enter at least one major tick.")
    return marks


def generated_major_ticks(gauge):
    low, high = gauge["scale_min"], gauge["scale_max"]
    ticks = []
    for index in range(gauge["divisions"] + 1):
        value = low + (high - low) * index / gauge["divisions"]
        # Preserve the top label on older clock presets.
        label = "12" if _closed_dial(gauge) and index == 0 and (low, high) == (0, 12) else f"{value:.4g}"
        ticks.append({"value": value, "label": label})
    return ticks


def _closed_dial(gauge):
    if gauge.get("layout", "dial") != "dial":
        return False
    sweep = abs(gauge["end"] - gauge["start"])
    return sweep > 0 and math.isclose(math.remainder(sweep, 360), 0, abs_tol=1e-6)


def _tick_fractions(gauge):
    marks = gauge["tick_marks"]
    low, high = gauge["scale_min"], gauge["scale_max"]
    if marks is None:
        positions = [(index / gauge["divisions"], tick["label"]) for index, tick in enumerate(generated_major_ticks(gauge))]
    elif low != high:
        positions = sorted(((mark["value"] - low) / (high - low), mark["label"]) for mark in marks)
        positions = [(fraction, label) for fraction, label in positions if 0 <= fraction <= 1]
    else:
        return
    if not positions:
        return

    minor = gauge["minor_ticks"]
    for index, (position, label) in enumerate(positions):
        if index:
            previous = positions[index - 1][0]
            for offset in range(1, minor + 1):
                fraction = previous + (position - previous) * offset / (minor + 1)
                yield fraction, False, ""
        # A full revolution shares its first and last mark.
        if position == 1 and positions[0][0] == 0 and _closed_dial(gauge):
            continue
        yield position, True, label if gauge["show_tick_labels"] else ""


def gauge_tick_positions(gauge):
    """Yield angle, major flag, and label for the generated dial."""
    start, end = gauge["start"], gauge["end"]
    for fraction, major, label in _tick_fractions(gauge):
        yield start + (end - start) * fraction, major, label


def _paint_ticks(painter, gauge):
    for angle, major, label in gauge_tick_positions(gauge):
        painter.setPen(QtGui.QPen(QtGui.QColor("#e9eef2" if major else "#8998a6"), 2 if major else 1))
        painter.drawLine(_dial_point(angle, 73 if major else 80), _dial_point(angle, 85))
        if label:
            point = _dial_point(angle, 63)
            _text(painter, QtCore.QRectF(point.x() - 23, point.y() - 8, 46, 16), label, 11, bold=True)


def _needle_outline(shape, length, width):
    outline = QtGui.QPainterPath()
    if shape == "Line":
        outline.moveTo(0, 8)
        outline.lineTo(0, -length)
        stroker = QtGui.QPainterPathStroker()
        stroker.setWidth(width)
        stroker.setCapStyle(QtCore.Qt.PenCapStyle.RoundCap)
        return stroker.createStroke(outline)

    points = [(-width / 2, 9), (width / 2, 9)]
    if shape == "Altimeter":
        shoulder = -length * 0.6
        points.extend(((width * 0.4, shoulder), (0, -length), (-width * 0.4, shoulder)))
    elif shape == "Blade":
        points.extend(((width * 0.26, -length), (-width * 0.26, -length)))
    else:
        points.append((0, -length))
    outline.addPolygon(QtGui.QPolygonF([QtCore.QPointF(x, y) for x, y in points]))
    outline.closeSubpath()
    return outline


def _paint_needle_image(painter, needle, origin):
    from .images import is_svg_path, render_svg, svg_default_size
    from .widgets import _paint_image_placeholder, _report_unavailable_image, _widget_image_pixmap

    path = needle["image_path"]
    if not path:
        return False
    svg = is_svg_path(path)
    if svg:
        size = svg_default_size(path)
    else:
        pixmap = _widget_image_pixmap(path)
        size = None if pixmap.isNull() else (pixmap.width(), pixmap.height())

    if size is None:
        _report_unavailable_image(path)
        side = 0.9 * needle["length"]
        _paint_image_placeholder(painter, QtCore.QRectF(origin.x() - side / 2, origin.y() - side, side, side))
        return True

    width, height = size
    scale = 0.9 * needle["length"] / max(width, height)
    if scale == 0:
        return True
    width, height = width * scale, height * scale
    target = QtCore.QRectF(
        origin.x() - width * needle["image_pivot_x"] / 100,
        origin.y() - height * needle["image_pivot_y"] / 100,
        width,
        height,
    )
    if svg:
        return render_svg(painter, path, target, keep_aspect=False)
    painter.drawPixmap(target, pixmap, QtCore.QRectF(pixmap.rect()))
    return True


def _paint_needle(painter, needle, angle):
    """ paints a single needle - vector or image based """
    painter.save()
    try:
        painter.translate(2 * needle["anchor_x"], 2 * needle["anchor_y"])
        painter.rotate(angle)

        # branch for image-based needle
        if needle["shape"] == "Artwork" and _paint_needle_image(painter, needle, QtCore.QPointF()):
            return
        color = QtGui.QColor(needle["color"])
        length = 0.9 * needle["length"]
        outline = _needle_outline(needle["shape"], length, needle["width"])
        painter.fillPath(outline, color)
        if needle["center_line_width"] > 0 and length > 0:
            painter.save()
            try:
                painter.setClipPath(outline, QtCore.Qt.ClipOperation.IntersectClip)
                pen = QtGui.QPen(QtGui.QColor(needle["center_line_color"]), needle["center_line_width"])
                pen.setCapStyle(QtCore.Qt.PenCapStyle.FlatCap)
                painter.setPen(pen)
                painter.drawLine(QtCore.QPointF(), QtCore.QPointF(0, -length))
            finally:
                painter.restore()
        if needle["edge_width"] > 0:
            pen = QtGui.QPen(QtGui.QColor(needle["edge_color"]), needle["edge_width"])
            pen.setJoinStyle(QtCore.Qt.PenJoinStyle.RoundJoin)
            painter.strokePath(outline, pen)
        radius = needle["hub_diameter"] / 2
        if radius > 0:
            painter.setPen(QtGui.QPen(color.lighter(150), 1))
            painter.setBrush(QtGui.QColor("#202833"))
            painter.drawEllipse(QtCore.QPointF(), radius, radius)
    finally:
        painter.restore()


def _track_position(gauge, fraction, rect, vertical):
    travel = (gauge["travel_start"] + (gauge["travel_end"] - gauge["travel_start"]) * fraction) / 100
    return rect.height() * (1 - travel) if vertical else rect.width() * travel


def _paint_linear_ticks(painter, gauge, rect, vertical):
    baseline = (rect.width() if vertical else rect.height()) * 0.77
    for fraction, major, label in _tick_fractions(gauge):
        position = _track_position(gauge, fraction, rect, vertical)
        length = 10 if major else 5
        painter.setPen(QtGui.QPen(QtGui.QColor("#e9eef2" if major else "#8998a6"), 2 if major else 1))
        if vertical:
            painter.drawLine(QtCore.QLineF(baseline - length, position, baseline, position))
            area = QtCore.QRectF(baseline + 3, position - 8, rect.width() - baseline - 10, 16)
        else:
            painter.drawLine(QtCore.QLineF(position, baseline - length, position, baseline))
            area = QtCore.QRectF(position - 26, baseline + 3, 52, 16)
        _text(painter, area, label, 13, bold=True)


def _paint_bar(painter, gauge, needle, travel, rect, vertical):
    position = _track_position(gauge, travel / 100, rect, vertical)
    cross_size = rect.width() if vertical else rect.height()
    cross_center = cross_size * needle["anchor_x" if vertical else "anchor_y"] / 100
    if needle["shape"] == "Artwork":
        origin = QtCore.QPointF(cross_center, position) if vertical else QtCore.QPointF(position, cross_center)
        if _paint_needle_image(painter, needle, origin):
            return
    half_length = cross_size * 0.45 * needle["length"] / 200
    thickness = needle["width"]
    if vertical:
        bar = QtCore.QRectF(cross_center - half_length, position - thickness / 2, 2 * half_length, thickness)
    else:
        bar = QtCore.QRectF(position - thickness / 2, cross_center - half_length, thickness, 2 * half_length)
    painter.fillRect(bar, QtGui.QColor(needle["color"]))


def paint_gauge(painter, item, values):
    from .widgets import _draw_image_path, _paint_image_placeholder

    gauge = item["style"]["gauge"]
    layout = gauge.get("layout", "dial")
    linear = layout != "dial"
    vertical = layout == "vertical"
    positions = values.positions if isinstance(values, GaugeReading) else _needle_positions(gauge, values)
    painter.save()
    try:
        painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
        painter.setRenderHint(QtGui.QPainter.RenderHint.SmoothPixmapTransform)
        painter.translate(item["x"], item["y"])
        if linear:
            scale = min(item["w"], item["h"]) / 200
            painter.scale(scale, scale)
            rect = QtCore.QRectF(0, 0, item["w"] / scale, item["h"] / scale)
        else:
            painter.scale(item["w"] / 200, item["h"] / 200)
            rect = QtCore.QRectF(0, 0, 200, 200)

        def outline(area):
            if linear:
                painter.drawRoundedRect(area, 9, 9)
            else:
                painter.drawEllipse(area)

        missing_layer = False

        def draw_layer(path):
            nonlocal missing_layer
            drawn = _draw_image_path(painter, path, rect, keep_aspect=False, placeholder=False)
            missing_layer |= bool(path) and not drawn
            return drawn

        if not draw_layer(gauge["face_image"]):
            painter.setPen(QtCore.Qt.PenStyle.NoPen)
            painter.setBrush(QtGui.QColor("#17212b"))
            outline(rect.adjusted(5, 5, -5, -5))
        if not draw_layer(gauge["tick_image"]):
            if linear:
                _paint_linear_ticks(painter, gauge, rect, vertical)
            else:
                _paint_ticks(painter, gauge)
        if linear:
            _text(painter, QtCore.QRectF(0, 12, rect.width(), 20), gauge["caption"], 17, bold=True)
            units_y = rect.height() - 25 if vertical else 32
            _text(painter, QtCore.QRectF(0, units_y, rect.width(), 14), gauge["units"], 11, "#aab8c7")
        else:
            _text(painter, QtCore.QRectF(30, 114, 140, 18), gauge["caption"], 12, bold=True)
            _text(painter, QtCore.QRectF(40, 133, 120, 15), gauge["units"], 10, "#aab8c7")
        for needle, position in zip(gauge["needles"], positions):
            if linear:
                _paint_bar(painter, gauge, needle, position, rect, vertical)
            else:
                _paint_needle(painter, needle, position)
        if gauge["legend"]:
            needles = gauge["needles"][:4]
            spacing = ((rect.width() - 20) if linear else 112) / len(needles)
            left, top = (10, rect.height() - (39 if vertical else 26)) if linear else (44, 148)
            for index, needle in enumerate(needles):
                area = QtCore.QRectF(left + spacing * index, top, spacing, 18)
                _text(painter, area, needle["name"], 9, needle["color"], True)
        if not draw_layer(gauge["bezel_image"]):
            painter.setBrush(QtCore.Qt.BrushStyle.NoBrush)
            painter.setPen(QtGui.QPen(QtGui.QColor("#394958"), 7))
            outline(rect.adjusted(4, 4, -4, -4))
            painter.setPen(QtGui.QPen(QtGui.QColor("#7b8691"), 1))
            outline(rect.adjusted(8, 8, -8, -8))
        draw_layer(gauge.get("cover_image"))
        if missing_layer:
            _paint_image_placeholder(painter, rect)
    finally:
        painter.restore()


GAUGE_EXAMPLES = (
    "Analog clock",
    "Piston aircraft airspeed",
    "Turboprop airspeed",
    "Cessna 172-style RPM",
    "Twin-engine RPM",
    "Four-engine RPM",
    "Cessna 172-style vertical speed",
    "Altimeter",
    "Car speedometer",
    "Car tachometer",
    "Temperature gauge",
    "Dual-tank aviation fuel gauge",
    "VU meter",
)


def example_gauge(name):
    gauge = default_gauge()

    def needle(index, label, low, high, preview, source="osc", address="", length=75, width=None, wrap=False, shape="Pointer"):
        hand = default_needle(index, shape=shape)
        hand.update(
            name=label,
            input_min=low,
            input_max=high,
            preview=preview,
            length=length,
            wrap=wrap,
            angle_min=gauge["start"],
            angle_max=gauge["end"],
        )
        if width is not None:
            hand["width"] = width
        hand["binding"].update(source=source, osc_address=address, osc_argument=1)
        return hand

    if name == "Analog clock":
        gauge.update(caption="", start=0, end=360, scale_max=12, divisions=12)
        gauge["needles"] = [
            needle(0, "Hours", 0, 12, 10.15, "clock_hour", length=53, width=8),
            needle(1, "Minutes", 0, 60, 9.5, "clock_minute", length=75),
            needle(2, "Seconds", 0, 60, 30, "clock_second", length=87, width=2),
        ]
    elif name == "Cessna 172-style vertical speed":
        # Classic analog VSI: zero on the left, with increased climb clockwise from zero.
        gauge.update(caption="VERTICAL SPEED", units="FT/MIN × 100", start=-270, end=90, scale_min=-2000, scale_max=2000, divisions=8, minor_ticks=4)
        labels = ("20", "15", "10", "5 ↓", "0", "5 ↑", "10", "15", "20")
        gauge["tick_marks"] = [{"value": index * 500 - 2000, "label": label} for index, label in enumerate(labels)]
        gauge["needles"] = [needle(0, "Vertical speed", -2000, 2000, 650, address="/gauge/vertical-speed", width=4)]
        gauge["needles"][0]["color"] = "#eef1f4"
    elif name == "Car speedometer":
        gauge.update(caption="SPEED", units="MPH", scale_max=160, divisions=8, minor_ticks=3)
        gauge["needles"] = [needle(0, "Vehicle speed", 0, 160, 62, address="/gauge/car/speed")]
        gauge["needles"][0]["color"] = "#ff6548"
    elif name == "Car tachometer":
        gauge.update(caption="TACHOMETER", units="RPM × 1000", scale_max=8, divisions=8, minor_ticks=4)
        gauge["needles"] = [needle(0, "Engine speed", 0, 8000, 3450, address="/gauge/car/rpm")]
        gauge["needles"][0]["color"] = "#ff6548"
    elif name == "Altimeter":
        gauge.update(caption="ALT", units="FT", start=0, end=360, scale_max=10, divisions=10)
        gauge["needles"] = [
            needle(0, "10,000 ft", 0, 100000, 12340, address="/gauge/altitude", length=44, width=3, wrap=True),
            needle(1, "1,000 ft", 0, 10000, 12340, address="/gauge/altitude", length=57, width=8, wrap=True),
            needle(2, "100 ft", 0, 1000, 12340, address="/gauge/altitude", length=82, wrap=True, shape="Altimeter"),
        ]
    elif name in ("Cessna 172-style RPM", "Twin-engine RPM", "Four-engine RPM"):
        count = {"Cessna 172-style RPM": 1, "Twin-engine RPM": 2, "Four-engine RPM": 4}[name]
        gauge.update(caption="ENGINE RPM", units="RPM × 1000", scale_max=3, divisions=6, legend=count > 1)
        gauge["needles"] = [needle(i, f"E{i + 1}", 0, 3000, 2350 - i * 210, address=f"/gauge/rpm/{i + 1}", length=82 - i * 8) for i in range(count)]
    elif name == "Dual-tank aviation fuel gauge":
        gauge.update(
            caption="",
            tick_image=str(_ARTWORK_DIR / "fuel-dual-tank-ticks.svg"),
            cover_image=str(_ARTWORK_DIR / "fuel-dual-tank-cover.svg"),
        )
        # Mirror the two sweeps so each needle rises from E to F along its own scale.
        gauge["needles"] = []
        for index, (label, preview, anchor, direction) in enumerate((("Left", 78, 42, -1), ("Right", 24, 58, 1))):
            hand = needle(index, label, 0, 100, preview, address=f"/gauge/fuel/{label.lower()}", length=72, width=5)
            hand.update(anchor_x=anchor, angle_min=145 * direction, angle_max=35 * direction, color="#fff9e9")
            gauge["needles"].append(hand)
    else:
        caption, units, low, high, divisions, preview, address = {
            "Piston aircraft airspeed": ("AIRSPEED", "KT", 0, 200, 10, 105, "/gauge/airspeed"),
            "Turboprop airspeed": ("AIRSPEED", "KT", 0, 360, 9, 225, "/gauge/airspeed"),
            "Temperature gauge": ("TEMP", "°C", -40, 120, 8, 72, "/gauge/temperature"),
            "VU meter": ("VU", "dB", -20, 4, 8, -5, "/gauge/vu"),
        }[name]
        gauge.update(caption=caption, units=units, scale_min=low, scale_max=high, divisions=divisions)
        if name == "VU meter":
            gauge.update(start=-50, end=50, minor_ticks=2)
        gauge["needles"] = [needle(0, name, low, high, preview, address=address)]
    return gauge
