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


"""Static widget samples for the Overlay Designer's palette."""

from functools import lru_cache
from html import escape

from PySide6 import QtCore, QtGui

from gremlin.util import load_icon

from .model import WEB_COMPONENTS, annunciator_grid_items, default_graph_series, new_widget
from .shapes import default_shape_points
from .widgets import paint_widget

PREVIEW_SIZE = QtCore.QSize(176, 112)

_SAMPLE_VALUES = {
    "button": True,
    "push_button": True,
    "gps_button": (False, True),
    "display_button": False,
    "backlit_label": True,
    "segment_display": "123.45",
    "led": (True,),
    "toggle": "on",
    "hat": (1, 1),
    "switch_4way": "n",
    "switch_2way": "a",
    "switch_3way": "up",
    "rocker_2way": "on",
    "rocker_3way": "center",
    "metal_rocker": "on",
    "rotary_knob": (30, False),
    "dual_shaft_knob": (45, -25, False, ""),
    "fcu_speed_knob": (30, False, False, ""),
    "fcu_altitude_knob": (30, False, False, "step_1000"),
    "fcu_heading_knob": (0, False, False, ""),
    "efis_baro_knob": (30, False, False, "unit_hpa"),
    "efis_range_knob": "position_4",
    "boeing_course_knob": (40, False),
    "boeing_speed_knob": (25, False),
    "boeing_heading_knob": (30, False, False, "bank_25"),
    "boeing_altitude_knob": (75, False),
    "boeing_vs_wheel": (15, False),
    "thumbwheel": (15, False),
    "selector_knob": "position_2",
    "axis_stick_square": (0.5, 0.4),
    "axis_stick_circle": (0.45, 0.55),
    "axis_crosshair": (-0.42, 0.49),
    "axis_mouse": (0.45, -0.56),
    "axis_xyz": (0.55, 0.34, 0.46),
    "axis_polar": (0.35, 0.54, 0.65),
    "axis_ternary": (0.32, 0.70, 0.40),
    "axis_radar": (0.36, 0.48, 0.7),
    "speed_tape": 142,
    "altitude_tape": 1350,
    "heading_tape": 78,
    "input_display": ("w", "a"),
    "sys_stats": (("speed", "142", "#f3efe5", "Speed"), ("altitude", "1,350", "#f3efe5", "Altitude")),
}

# Source-dependent widgets get static artwork so browsing the palette never
# opens a window, starts a capture, or contacts a device.
_STATIC_ICONS = {
    **{key: spec[3] for key, spec in WEB_COMPONENTS.items()},
    "image": "mdi.image-outline",
    "application": "mdi.application",
    "remote_view": "mdi.monitor-share",
    "streamdeck": "mdi.dialpad",
    "browser": "mdi.web",
    "efb": "mdi.tablet-dashboard",
    "ocr": "mdi.text-recognition",
    "axis_graph": "mdi.chart-line",
}


@lru_cache(maxsize=None)
def palette_preview(widget_type: str) -> QtGui.QImage:
    size = PREVIEW_SIZE * 2
    image = QtGui.QImage(size, QtGui.QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(QtCore.Qt.GlobalColor.transparent)
    painter = QtGui.QPainter(image)
    try:
        painter.scale(2, 2)
        painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
        frame = QtCore.QRectF(1, 1, PREVIEW_SIZE.width() - 2, PREVIEW_SIZE.height() - 2)
        painter.setPen(QtGui.QColor("#3e4c5e"))
        painter.setBrush(QtGui.QColor("#1d2633"))
        painter.drawRoundedRect(frame, 7, 7)
        bounds = frame.adjusted(10, 9, -10, -9)

        if widget_type == "annunciator_grid":
            plate, *lamps = annunciator_grid_items(3, 5, 0, 0, sample=True)
            width, height = plate["w"], plate["h"]
            scale = min(bounds.width() / width, bounds.height() / height)
            painter.translate(bounds.center())
            painter.scale(scale, scale)
            painter.translate(-width / 2, -height / 2)
            paint_widget(painter, plate, None, draw_shadow=False)
            for index, lamp in enumerate(lamps):
                paint_widget(painter, lamp, (False, index % 3 != 1), draw_shadow=False)
            return image

        if icon_name := _STATIC_ICONS.get(widget_type):
            icon = load_icon(icon_name, qta_color="#90c2eb")
            icon_rect = QtCore.QRect(0, 0, 66, 66)
            icon_rect.moveCenter(bounds.center().toPoint())
            icon.paint(painter, icon_rect)
            return image

        item = new_widget(widget_type, 0, 0)
        value = _SAMPLE_VALUES.get(item["type"], 0.43)
        design = item["style"].get("button_design") or {}
        if (design.get("template_style") or {}).get("cockpit_toggle"):
            value = ("last", True)
        elif widget_type == "airbus_gear_indicator":
            value = (True, True)
        elif widget_type == "axis_bars":
            item["series"] = [default_graph_series(index) for index in range(3)]
            item["style"].update(orientation="vertical", show_legend=False)
            value = tuple((series["id"], percent) for series, percent in zip(item["series"], (70, 42, 57)))
        elif widget_type == "history":
            from .graph_track import HistoryReading

            value = HistoryReading(64, (25, 31, 43, 36, 48, 42, 60, 53, 68, 64))
            item["style"]["unit"] = "%"
        elif widget_type == "shape":
            item["style"].update(shape_kind="triangle", fill="#365975")
            item["points"] = default_shape_points("triangle")
        elif widget_type == "push_button":
            item["label"] = "PUSH"
        elif widget_type == "gps_button":
            item["label"] = "GPS"
        elif widget_type == "display_button":
            item["label"] = "NAV"
        scale = min(bounds.width() / item["w"], bounds.height() / item["h"], 1.5)
        painter.translate(bounds.center())
        painter.scale(scale, scale)
        painter.translate(-item["w"] / 2, -item["h"] / 2)
        paint_widget(painter, item, value, draw_shadow=False)
    finally:
        painter.end()
    return image


def palette_icon(widget_type: str) -> QtGui.QIcon:
    pixmap = QtGui.QPixmap.fromImage(palette_preview(widget_type))
    pixmap.setDevicePixelRatio(2)
    return QtGui.QIcon(pixmap)


@lru_cache(maxsize=None)
def palette_tooltip(widget_type: str, title: str, description: str) -> str:
    buffer = QtCore.QBuffer()
    buffer.open(QtCore.QIODevice.OpenModeFlag.WriteOnly)
    palette_preview(widget_type).save(buffer, "PNG")
    png = bytes(buffer.data().toBase64()).decode("ascii")
    description_html = "<br>".join(escape(line) for line in description.splitlines())
    return (
        '<table width="240" cellspacing="0" cellpadding="3">'
        f'<tr><td align="center"><img width="{PREVIEW_SIZE.width()}" height="{PREVIEW_SIZE.height()}" '
        f'src="data:image/png;base64,{png}"></td></tr>'
        f'<tr><td><b>{escape(title)}</b><br>{description_html}</td></tr></table>'
    )
