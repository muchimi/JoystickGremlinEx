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

"""Render cockpit artwork with the same widget library as Overlay/Web pages."""

import base64
import math
import time
from concurrent.futures import Future, wait
from functools import lru_cache
from threading import Lock
from unicodedata import normalize

from PySide6 import QtCore, QtGui

from gremlin.ui.obs_overlay.graph_track import HistoryReading
from gremlin.ui.obs_overlay.model import PUSH_BUTTON_TRANSITION, new_widget
from gremlin.ui.obs_overlay.overlay_package import read_package
from gremlin.ui.obs_overlay.widgets import paint_recessed_panel_screw, paint_segment_display, paint_widget
from gremlin.util import load_icon

from .cockpit_layout import CHARTS, SWITCH_GROUPS
from .ship_names import MAX_DISPLAY_LENGTH
from .starcitizen_panels import ASSET_DIR

PAGE_ICONS = {
    "main": "mdi.space-station",
    "emotes": "mdi.emoticon-outline",
    "environment": "mdi.thermometer",
    "contract": "mdi.clipboard-text-outline",
    "ship": "mdi.rocket-launch-outline",
    "debug": "mdi.chart-timeline-variant",
    "flight": "mdi.compass-outline",
    "combat": "mdi.crosshairs",
    "mining": "mdi.pickaxe",
    "scanning": "mdi.radar",
    "salvage": "mdi.recycle",
    "ifcs": "mdi.tune-vertical",
}
KEY_ICONS = {
    "gear": "mdi.airplane-landing",
    "power": "mdi.power",
    "shield": "mdi.shield-outline",
    "light": "mdi.lightbulb-outline",
    "doors": "mdi.door",
    "atc": "mdi.radio-tower",
    "quantum": "mdi.star-four-points-outline",
    "flight": "mdi.compass-outline",
    "combat": "mdi.crosshairs",
    "visor": "mdi.wiper",
    "vertical": "mdi.arrow-up-down",
    "transform": "mdi.swap-horizontal",
    "engine": "mdi.engine-outline",
    "weapons": "mdi.target",
    "radar": "mdi.radar",
    "hud": "mdi.view-dashboard-outline",
    "locks": "mdi.lock-outline",
    "unlock": "mdi.lock-open-variant-outline",
    "speed": "mdi.speedometer",
    "ifcs": "mdi.tune-vertical",
    "gimbal": "mdi.crosshairs",
    "left": "mdi.arrow-left",
    "right": "mdi.arrow-right",
    "up": "mdi.arrow-up",
    "down": "mdi.arrow-down",
    "plus": "mdi.plus",
    "minus": "mdi.minus",
    "reset": "mdi.refresh",
    "mining": "mdi.pickaxe",
    "salvage": "mdi.recycle",
    "emote": "mdi.emoticon-outline",
    "helmet": "mdi.diving-helmet",
    "oxygen": "mdi.molecule",
    "health": "mdi.heart-pulse",
    "food": "mdi.food-apple-outline",
    "water": "mdi.water-outline",
    "temperature": "mdi.thermometer",
    "radiation": "mdi.radioactive",
    "fuel": "mdi.fuel",
    "altitude": "mdi.altimeter",
    "coolers": "mdi.snowflake",
    "network": "mdi.lan-connect",
    "mission": "mdi.clipboard-check-outline",
}
SWITCH_ART = {
    f"switch-{switch.preset}-{position}": (switch.preset, position)
    for groups in SWITCH_GROUPS.values() for _, switches in groups for switch in switches
    for position in ("first", "middle", "last")
}
ANNUNCIATOR_ART = {
    "annunciator-on": ("#41b778", True),
    "annunciator-off": ("", False),
    "annunciator-transit": ("#d99832", True),
    "annunciator-warning": ("#d99832", True),
    "annunciator-fault": ("#d24d45", True),
    "annunciator-unknown": ("", False),
}
ART = frozenset(
    ("screw", "ship-schematic", "key", "key-lit", "key-warning", "key-pressed",
     "lamp-on", "lamp-off", "lamp-transit", "lamp-warning", "lamp-fault", "lamp-unknown")
    + tuple(f"nav-{page}{suffix}" for page in PAGE_ICONS for suffix in ("", "-active"))
    + tuple(f"icon-{name}" for name in KEY_ICONS)
    + tuple(SWITCH_ART)
    + tuple(ANNUNCIATOR_ART)
)


@lru_cache(maxsize=1)
def _stock_styles():
    layout, _ = read_package(ASSET_DIR / "SC Flight Operations.gexoverlay")
    widgets = layout["pages"][0]["widgets"]
    return {
        kind: next(item["style"] for item in widgets if item["type"] == kind)
        for kind in ("gps_button", "segment_display")
    }


def _widget(kind, width, height, **style):
    item = new_widget(kind, 2, 2)
    item.update(w=width, h=height, label="")
    item["style"].update(_stock_styles().get(kind, {}))
    item["style"].update(style)
    return item


def _png(width, height, draw):
    """Paint a two-times-resolution graphic on a transparent image."""
    image = QtGui.QImage((width + 4) * 2, (height + 4) * 2, QtGui.QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(QtCore.Qt.GlobalColor.transparent)
    painter = QtGui.QPainter(image)
    try:
        painter.scale(2, 2)
        painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
        draw(painter)
    finally:
        painter.end()
    buffer = QtCore.QBuffer()
    buffer.open(QtCore.QIODevice.OpenModeFlag.WriteOnly)
    image.save(buffer, "PNG")
    return bytes(buffer.data())


def _paint_icon(painter, name, color, x, y, size):
    rect = QtCore.QRect(0, 0, size, size)
    rect.moveCenter(QtCore.QPoint(x, y))
    load_icon(name, qta_color=color).paint(painter, rect)


def _widget_png(item, value, icon=None):
    width, height = item["w"], item["h"]

    def draw(painter):
        paint_widget(painter, item, value, draw_shadow=False)
        if icon:
            _paint_icon(painter, *icon, width // 2 + 2, height // 2, round(width * 0.57))

    return _png(width, height, draw)


def _draw_ship(painter):
    """Draw a generic flight-deck plan view, independent of the active ship model."""
    painter.translate(130, 106)
    pen = QtGui.QPen(QtGui.QColor("#2e6677"), 1)
    for radius in (41, 67, 88):
        painter.setPen(pen)
        painter.drawEllipse(QtCore.QPointF(), radius, radius)
    painter.setPen(QtGui.QPen(QtGui.QColor("#487d89"), 1, QtCore.Qt.PenStyle.DashLine))
    painter.drawLine(0, -98, 0, 98)
    painter.drawLine(-111, 0, 111, 0)
    for sign in (-1, 1):
        for offset in (-13, 13):
            y1, y2 = sorted((offset, offset + (13 if offset > 0 else -13)))
            x1, x2 = sorted((sign * 91, sign * 108))
            painter.setPen(QtGui.QPen(QtGui.QColor("#74b0ba"), 1.4))
            painter.drawLine(sign * 108, y1, sign * 108, y2)
            painter.drawLine(x1, offset, x2, offset)
    outline = [(-18, -46), (-33, -17), (-79, 19), (-71, 48), (-35, 38), (-24, 57), (0, 65)]
    points = [(0, -75), *outline, *((-x, y) for x, y in reversed(outline[:-1]))]
    hull = QtGui.QPolygonF([QtCore.QPointF(x, y) for x, y in points])
    fill = QtGui.QLinearGradient(0, -75, 0, 65)
    fill.setColorAt(0, QtGui.QColor("#244e59"))
    fill.setColorAt(1, QtGui.QColor("#102733"))
    painter.setPen(QtGui.QPen(QtGui.QColor("#81c9d2"), 1.6))
    painter.setBrush(fill)
    painter.drawPolygon(hull)
    for sign in (-1, 1):
        painter.setPen(QtGui.QPen(QtGui.QColor("#6ca7b2"), 1))
        painter.drawPolyline(QtGui.QPolygonF([QtCore.QPointF(sign * x, y) for x, y in ((16, -40), (24, -7), (60, 27), (32, 27), (20, 48))]))
        painter.setBrush(QtGui.QColor("#214f59"))
        painter.drawRect(QtCore.QRectF(sign * 13 - 4, 29, 8, 22))
    painter.setBrush(QtGui.QColor("#54b3bd"))
    painter.drawPolygon(QtGui.QPolygonF([QtCore.QPointF(x, y) for x, y in ((0, -49), (-10, -18), (0, -9), (10, -18))]))


@lru_cache(maxsize=len(ART))
def _art(name):
    if name in ANNUNCIATOR_ART:
        color, lit = ANNUNCIATOR_ART[name]
        item = new_widget("annunciator_button", 2, 2)
        item.update(label="", w=140, h=56)
        if name == "annunciator-unknown":
            item["style"]["annunciator_lens"] = "#84909b"
        if lit:
            item["style"]["gps_indicator_color"] = color
        return _widget_png(item, (False, lit))
    if name in SWITCH_ART:
        preset, position = SWITCH_ART[name]
        switch = new_widget(preset, 2, 2)
        design = switch["style"]["button_design"]
        if position == "middle" and position not in design["positions"]:
            neutral = new_widget("rocker_3way", 2, 2)
            neutral.update(w=switch["w"], h=switch["h"])
            neutral["style"].update(design["template_style"])
            return _widget_png(neutral, "center")
        return _widget_png(switch, (position, True))
    if name == "screw":
        return _png(20, 20, lambda painter: paint_recessed_panel_screw(painter, QtCore.QPointF(12, 12), 16, 35))
    if name == "ship-schematic":
        return _png(256, 208, _draw_ship)
    if name.startswith("key"):
        item = _widget("gps_button", 160, 68, gps_indicator="bar", gps_indicator_color="#70e8d6")
        light = PUSH_BUTTON_TRANSITION if name == "key-warning" else name == "key-lit"
        return _widget_png(item, (name == "key-pressed", light))
    if name.startswith("lamp-"):
        state = name.removeprefix("lamp-")
        color = {
            "on": "#68edb2", "off": "#68edb2", "transit": "#ffbc5b",
            "warning": "#ffbc5b", "fault": "#ff667c", "unknown": "#8a9cb2",
        }[state]
        item = _widget("led", 36, 36, hardware_style="modern", led_left_color=color)
        return _widget_png(item, (state != "off",))
    if name.startswith("icon-"):
        return _png(36, 36, lambda painter: _paint_icon(painter, KEY_ICONS[name[5:]], "#addef1", 20, 20, 30))
    page = name.removeprefix("nav-")
    active = page.endswith("-active")
    item = _widget("display_button", 76, 76, fill="#101f2c", fill_on="#143e48")
    return _widget_png(item, active, (PAGE_ICONS[page.removesuffix("-active")], "#8af3df" if active else "#a4c8e4"))


def _data_url(png):
    return "data:image/png;base64," + base64.b64encode(png).decode("ascii")


@lru_cache(maxsize=256)
def _segment(value):
    item = _widget("segment_display", 170, 40, segment_count=9, segment_layout="14", segment_decimals=0)
    return _data_url(_widget_png(item, value))


@lru_cache(maxsize=32)
def _ship_display(name):
    text = normalize("NFKD", name).encode("ascii", "ignore").decode().upper()
    if not text.strip() or len(text) > MAX_DISPLAY_LENGTH:
        return None  # The web panel can wrap an unknown, longer name as text.
    count = max(12, len(text))
    width, height = count * 15 + 14, 36
    item = _widget("segment_display", width, height, segment_layout="14")
    return _data_url(_png(width, height, lambda p: paint_segment_display(p, item, text, cell_count=count)))


@lru_cache(maxsize=64)
def _history(label, index, current, samples):
    item = _widget("history", 480, 154, fill="#0b1721", border="#345063", font_size=16,
                   indicator=("#76e5e0", "#eab482")[index])
    item["label"] = label
    return _data_url(_widget_png(item, HistoryReading(current, samples)))


GUI_WAIT_SECONDS = 1.5


class CockpitGraphics(QtCore.QObject):
    """Render on Qt's GUI thread, including the GEX font and icon resources."""

    _render = QtCore.Signal(object, object, object)

    def __init__(self, parent):
        super().__init__(parent)
        self._render.connect(self._run, QtCore.Qt.ConnectionType.QueuedConnection)
        self._artwork = {}
        self._history_lock = Lock()
        self._fps_session = None
        self._fps_samples = {}

    @QtCore.Slot(object, object, object)
    def _run(self, future, render, args):
        if future.set_running_or_notify_cancel():
            try:
                future.set_result(render(*args))
            except Exception as error:
                future.set_exception(error)

    def _on_gui(self, render, *args):
        app = QtGui.QGuiApplication.instance()
        if not isinstance(app, QtGui.QGuiApplication):
            return None
        if self.thread() == QtCore.QThread.currentThread():
            return render(*args)
        future = Future()
        self._render.emit(future, render, args)
        # A busy GUI is expected during profile changes. Do not raise a timeout
        # in the HTTP worker or mistake an exception from the renderer for one.
        done, _ = wait((future,), timeout=GUI_WAIT_SECONDS)
        if not done:
            future.cancel()
            return None
        return future.result()

    def ship_display(self, name):
        return self._on_gui(_ship_display, name) if name else None

    def art(self, name):
        if name not in ART:
            return None
        # These use only geometry on a private QImage, without fonts or QPixmaps.
        if name in ("ship-schematic", "screw"):
            return _art(name)
        # Serve immutable PNGs directly to the HTTP workers. Only the first
        # render of a widget or icon needs access to Qt's GUI resources.
        if name not in self._artwork:
            return self._on_gui(self._cache_art, name)
        return self._artwork[name]

    def _cache_art(self, name):
        png = _art(name)
        self._artwork[name] = png
        return png

    def instruments(self, readings):
        values = tuple((path, value) for path, value in readings if type(value) in (float, int) and math.isfinite(value))
        if not values:
            return {}
        return self._on_gui(self._instrument_images, values) or {}

    @staticmethod
    def _instrument_images(values):
        return {
            path: _segment(f"{math.floor(value + 0.5) % 360:03d}" if path == "vehicle/flight/instruments/heading" else round(value))
            for path, value in values
        }

    def charts(self, live, charts, disabled):
        second = int(time.monotonic())
        window = range(second - 59, second + 1)
        session = getattr(live, "session", None)
        with self._history_lock:
            if session and session != self._fps_session:
                self._fps_samples.clear()
                self._fps_session = session
            self._fps_samples = {key: values for key, values in self._fps_samples.items() if key in window}
            if live is not None:
                values = tuple(
                    live.values.get(path, (None,))[0] if f"/star-citizen/{path}" not in disabled else None
                    for _, path in CHARTS
                )
                self._fps_samples[second] = values
            history = tuple(self._fps_samples.get(key, (None, None)) for key in window)
        arguments = tuple(
            (chart["label"], index, chart["value"], tuple(values[index] for values in history))
            for index, chart in enumerate(charts) if chart["state"] in ("live", "not-reported")
        )
        if not arguments:
            return {}
        return self._on_gui(self._chart_images, arguments) or {}

    @staticmethod
    def _chart_images(arguments):
        return {args[0]: _history(*args) for args in arguments}

