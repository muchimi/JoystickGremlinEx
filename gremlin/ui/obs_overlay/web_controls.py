"""SVG artwork for browser controls. Cache poses, send only feedback as controls move."""

import copy
import hashlib

from PySide6 import QtCore, QtGui, QtSvg

from . import widgets
from .bindings import widget_is_enabled
from .model import (
    AIRBUS_ROTARY_TYPES, BOEING_ROTARY_TYPES, BUTTON_WIDGET_TYPES, OUTER_ROTARY_SELECTORS,
    PUSH_BUTTON_TRANSITION, ROTARY_DETENT, SELECTOR_KNOB_TYPES, THUMBWHEEL_TYPES,
    normalize_paddle_direction, push_button_indicator, switch_positions,
)


def _artwork(item, value, *, label_only=False):
    buffer = QtCore.QBuffer()
    buffer.open(QtCore.QIODevice.WriteOnly)
    svg = QtSvg.QSvgGenerator()
    size = QtCore.QSize(max(1, int(item["w"])), max(1, int(item["h"])))
    svg.setOutputDevice(buffer)
    svg.setSize(size)
    svg.setViewBox(QtCore.QRect(QtCore.QPoint(), size))
    with QtGui.QPainter(svg) as painter:
        if label_only:
            rect = widgets.widget_rect(item)
            if item["type"] in (*BOEING_ROTARY_TYPES, *AIRBUS_ROTARY_TYPES, "dual_shaft_knob"):
                rect.adjust(0, rect.height() * .85, 0, 0)
            widgets._draw_label(painter, item, rect)
        else:
            widgets._PAINTERS[item["type"]](painter, item, value)
    return bytes(buffer.data())


def _poses(item):
    """Return the fixed artwork states and the radii of independently moving rings."""
    kind, style = item["type"], item["style"]
    if kind == "custom_button":
        design = style["button_design"]
        return ("press" if design["count"] == 1 else "rock"), [
            (position, opened) for opened in ((True, False) if design["guard"] else (True,))
            for position in design["positions"]
        ], []
    if kind in BUTTON_WIDGET_TYPES:
        if push_button_indicator(item):
            return "press", [(p, s) for p in (False, True) for s in (False, True, PUSH_BUTTON_TRANSITION)], []
        return "press", [False, True], []
    if kind in SELECTOR_KNOB_TYPES:
        return "selector", list(switch_positions(item)), [.32]
    if kind == "rotary_knob":
        return "rotate", [(0, False), (0, True)], [.40]
    if kind == "dual_shaft_knob":
        return "rotate", [(0, 0, p, shaft) for p in (False, True) for shaft in ("", "outer", "inner")], [
            widgets._DUAL_SHAFT_RADIUS, widgets._DUAL_INNER_RADIUS, widgets._DUAL_PUSH_RADIUS]
    if kind in THUMBWHEEL_TYPES:
        return "wheel", [(i * ROTARY_DETENT, p) for p in (False, True) for i in range(3)], []
    outer = [slot for slot, _ in OUTER_ROTARY_SELECTORS.get(kind, ())] or [""]
    if kind in AIRBUS_ROTARY_TYPES:
        return "rotate", [(0, p, pull, slot) for slot in outer for p, pull in
                          ((False, False), (True, False), (False, True))], [
            widgets._AIRBUS_SELECTOR_RADIUS if outer[0] else widgets._AIRBUS_EDGE_RADIUS, .232]
    if kind in BOEING_ROTARY_TYPES:
        return "rotate", [(0, False, False, slot) for slot in outer], [
            widgets._BOEING_BANK_RING_START if outer[0] else .425]
    if kind == "axis_paddle":
        return "paddle", [-1, 1], []
    if kind == "axis_encoder":
        return "encoder", [-1], []
    positions = list(switch_positions(item))
    if kind in ("switch_2way", "switch_3way", "switch_4way"):
        positions.insert(0, "")
    return ("slide" if kind == "toggle" else "rock"), positions, []


def _signature(item):
    return (item["type"], item["w"], item["h"], widgets._label_text(item),
            item.get("points"), item["style"])


class WebControl:
    def __init__(self, item):
        self.signature = copy.deepcopy(_signature(item))
        item = dict(item, x=0, y=0, rotation=0, _svg_neutral=True)
        style = item["style"]
        self.motion, self.poses, radii = _poses(item)
        self.assets = {}
        self.description = dict(motion=self.motion, radii=radii,
                                horizontal=style.get("button_design", style).get("orientation") == "horizontal")
        if self.motion in ("paddle", "encoder", "rotate") and widgets._label_text(item):
            self.description["caption"] = self._add(_artwork(item, None, label_only=True))
            item = dict(item, style=dict(style, show_label=False))
        if self.motion == "encoder":
            item = dict(item, style=dict(item["style"], invert_display=False, deadzone=0))
        if self.motion == "slide":
            thumb = dict(item, _svg_thumb=True, style=dict(style, show_label=False))
            self.description["thumb"] = self._add(_artwork(thumb, "off"))
            item["_svg_track"] = True
        self.description["frames"] = [self._add(_artwork(item, value)) for value in self.poses]
        self.hold = None

    def _add(self, data):
        digest = hashlib.sha256(data).hexdigest()
        self.assets[digest] = data
        return digest

    def matches(self, item):
        return self.signature == _signature(item)

    def feedback(self, item, value, now):
        kind, style = item["type"], item["style"]
        primary = secondary = 0
        pose = value
        if self.motion == "paddle":
            t = widgets._paddle_axis_t(value, style)
            start = widgets._paddle_deg(style.get("paddle_start_deg"), 0)
            end = widgets._paddle_deg(style.get("paddle_end_deg"), 70)
            sign = -1 if normalize_paddle_direction(style.get("paddle_direction")) == "ccw" else 1
            primary = round(start + sign * (((end - start) * sign) % 360) * t, 2)
            pose = 1 if t > .02 else -1
        elif self.motion == "encoder":
            count = max(4, int(style.get("radio_steps") or 16))
            primary = round(round(widgets._paddle_axis_t(value, style) * (count - 1)) * 360 / count, 3)
            pose = -1
        elif self.motion == "selector":
            stop = self.poses.index(value) if value in self.poses else 0
            primary = widgets._selector_angles(len(self.poses))[stop]
        elif self.motion in ("rotate", "wheel") and isinstance(value, tuple):
            primary = value[0]
            if self.motion == "wheel":
                pose = (round(primary / ROTARY_DETENT) % 3 * ROTARY_DETENT, value[1])
            elif kind == "dual_shaft_knob":
                secondary = value[1]
                pose = (0, 0, *value[2:])
            elif kind in BOEING_ROTARY_TYPES:
                pose = (0, False, False, value[3] if len(value) == 4 else "")
            else:
                pose = (0, *value[1:])
        elif kind in BUTTON_WIDGET_TYPES:
            if push_button_indicator(item):
                pose = value if isinstance(value, tuple) else (False, bool(value))
            else:
                pose = bool(value)
        index = self.poses.index(pose) if pose in self.poses else 0
        enabled = widget_is_enabled(item)
        if self.motion == "press" and enabled:
            down = pose[0] in (True, "pressed") if isinstance(pose, tuple) else bool(pose)
            if down and self.hold is None:
                self.hold = (now + .085, index)
            elif not down and self.hold:
                if now < self.hold[0]:
                    index = self.hold[1]
                else:
                    self.hold = None
        return [index, primary, secondary, int(not enabled)]
