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

"""Custom button definitions, graphics layers and demo templates."""

from copy import deepcopy

from PySide6 import QtCore, QtGui

BUTTON_LAYERS = (
    ("face_image", "Face"),
    ("button_image", "Button graphic"),
    ("bezel_image", "Bezel"),
    ("cover_image", "Closed cover"),
    ("open_cover_image", "Open cover"),
)
POSITION_KEYS = {
    1: ("released", "pressed"),
    2: ("first", "last"),
    3: ("first", "middle", "last"),
}
POSITION_LABELS = {
    "released": "Released", "pressed": "Pressed",
    "first": "First", "middle": "Center", "last": "Last",
}
DEMO_BUTTONS = (
    ("Push button", "push_button"),
    ("Two-position switch", "toggle"),
    ("Two-position rocker", "rocker_2way"),
    ("Three-position rocker", "rocker_3way"),
    ("Metal rocker", "metal_rocker"),
    ("A320 two-position", "airbus_light_2way"),
    ("A320 three-position", "airbus_light_3way"),
    ("Spring-return switch", "switch_3way"),
    ("Elevator trim", "aircraft_trim_switch"),
    ("Landing gear lever", "landing_gear_lever"),
    ("Battery master", "aircraft_battery_master"),
    ("Guarded switch", "guarded"),
    ("Eject", "eject"),
)
_TEMPLATE_SLOTS = {
    "button": (False, True), "push_button": (False, True),
    "gps_button": (False, True), "display_button": (False, True),
    "toggle": ("off", "on"), "rocker_2way": ("off", "on"), "metal_rocker": ("off", "on"),
    "rocker_3way": ("up", "center", "down"), "switch_3way": ("up", "center", "down"),
}
_FALLBACKS = {1: "push_button", 2: "rocker_2way", 3: "rocker_3way"}


def default_custom_button():
    return normalize_custom_button({})


def normalize_custom_button(raw):
    from .model import normalize_toggle_binding

    raw = raw if isinstance(raw, dict) else {}
    count = raw.get("count")
    if not isinstance(count, int) or count not in POSITION_KEYS:
        count = 1
    keys = POSITION_KEYS[count]
    default = raw.get("default")
    if default not in keys or count == 1:
        default = "middle" if count == 3 else keys[0]
    template = raw.get("template")
    slots = _TEMPLATE_SLOTS.get(template, ()) if isinstance(template, str) else ()
    if len(slots) != len(keys) or isinstance(slots[0], bool) != (count == 1):
        template = _FALLBACKS[count]
    rows = raw.get("positions")
    rows = rows if isinstance(rows, dict) else {}
    positions = {}
    for key in keys:
        row = rows.get(key)
        row = row if isinstance(row, dict) else {}
        positions[key] = {
            **{layer: str(row.get(layer) or "") for layer, _ in BUTTON_LAYERS},
            "spring": key != default and bool(row.get("spring", key == "pressed")),
            "feedback": normalize_toggle_binding(row.get("feedback")),
            "touch": normalize_toggle_binding(row.get("touch")),
        }
    template_style = raw.get("template_style")
    return {
        **{layer: str(raw.get(layer) or "") for layer, _ in BUTTON_LAYERS},
        "count": count,
        "orientation": "horizontal" if raw.get("orientation") == "horizontal" else "vertical",
        "default": default,
        "guard": bool(raw.get("guard")),
        "start_open": bool(raw.get("start_open")),
        "guard_open_output": normalize_toggle_binding(raw.get("guard_open_output")),
        "template": template,
        "template_style": deepcopy(template_style) if isinstance(template_style, dict) else {},
        "label": str(raw.get("label") or ""),
        "positions": positions,
    }


def iter_button_artwork(design):
    positions = design.get("positions")
    for row in (design, *(positions.values() if isinstance(positions, dict) else ())):
        if isinstance(row, dict):
            for key, _ in BUTTON_LAYERS:
                if row.get(key):
                    yield row, key


def iter_button_bindings(design):
    if isinstance(design.get("guard_open_output"), dict):
        yield design["guard_open_output"]
    positions = design.get("positions")
    if isinstance(positions, dict):
        for row in positions.values():
            if isinstance(row, dict):
                for key in ("feedback", "touch"):
                    if isinstance(row.get(key), dict):
                        yield row[key]


def button_example(item):
    """Turn a stock button or a two/three-position demo switch into a custom design."""
    from .model import normalize_toggle_binding, switch_binding

    if not isinstance(item, dict):
        return None
    kind = item.get("type")
    if kind == "custom_button":
        return normalize_custom_button(item["style"]["button_design"])
    slots = _TEMPLATE_SLOTS.get(kind)
    if slots is None:
        return None
    push = isinstance(slots[0], bool)
    count = 1 if push else len(slots)
    style = item.get("style") or {}
    design = normalize_custom_button({
        "count": count, "template": kind, "template_style": style,
        "orientation": style.get("orientation") or ("horizontal" if kind == "toggle" else "vertical"),
        "label": item.get("label"),
        "button_image": style.get("image_path"),
    })
    if style.get("image_path_on"):
        design["positions"][POSITION_KEYS[count][-1]]["button_image"] = str(style["image_path_on"])
    for key, slot in zip(POSITION_KEYS[count], slots):
        if push and not slot:
            continue
        binding = item.get("binding") if push else switch_binding(item, slot)
        binding = normalize_toggle_binding(binding)
        row = design["positions"][key]
        row["feedback"] = deepcopy(binding)
        if binding["source"] in ("vjoy", "state"):
            row["touch"] = binding
        if kind == "switch_3way":
            row["spring"] = key != design["default"]
    return design


def eject_button_design():
    return normalize_custom_button({
        "guard": True,
        "label": "EJECT",
        "template_style": {
            "fill": "#b72c26", "font_color": "#fffaf1", "font_size": 16,
            "show_label": True, "gps_indicator": "none",
        },
    })


def button_guard_rect(rect):
    width = min(60.0, rect.width() * 0.42)
    height = min(24.0, rect.height() * 0.28)
    return QtCore.QRectF(rect.right() - width, rect.top(), width, height)


def button_hit(item, point):
    from .widgets import scene_to_widget_local, widget_rect

    design = item["style"]["button_design"]
    rect = widget_rect(item)
    point = scene_to_widget_local(item, point.x(), point.y())
    if design["guard"] and button_guard_rect(rect).contains(point):
        return "guard"
    if design["count"] == 1:
        return "pressed"
    vertical = design["orientation"] == "vertical"
    offset = point.y() - rect.top() if vertical else point.x() - rect.left()
    length = rect.height() if vertical else rect.width()
    index = int(design["count"] * offset / max(1.0, length))
    return POSITION_KEYS[design["count"]][max(0, min(design["count"] - 1, index))]


def paint_custom_button(painter, item, value):
    from .model import default_style
    from .widgets import _PAINTERS, _draw_image_path, _paint_image_placeholder, widget_rect

    design = item["style"]["button_design"]
    position, opened = value if isinstance(value, tuple) and len(value) == 2 else (
        design["default"], not design["guard"] or design["start_open"],
    )
    if position not in design["positions"]:
        position = design["default"]
    row = design["positions"][position]
    rect = widget_rect(item)

    drawn = missing_layer = False
    for layer, _ in BUTTON_LAYERS[:3]:
        path = row[layer] or design[layer]
        layer_drawn = _draw_image_path(painter, path, rect, keep_aspect=False, placeholder=False)
        drawn |= layer_drawn
        missing_layer |= bool(path) and not layer_drawn
    if not drawn:
        template = design["template"]
        style = {**default_style(template), **design["template_style"], "orientation": design["orientation"]}
        native = {**item, "type": template, "style": style, "label": design["label"]}
        index = POSITION_KEYS[design["count"]].index(position)
        native_value = _TEMPLATE_SLOTS[template][index]
        if template == "rocker_2way" and style.get("aircraft_landing_gear") and design["orientation"] == "horizontal":
            # The stock gear lever always paints vertically.
            painter.save()
            try:
                painter.translate(rect.center())
                painter.rotate(-90)
                native.update(x=-rect.height() / 2, y=-rect.width() / 2, w=rect.height(), h=rect.width())
                _PAINTERS[template](painter, native, native_value)
            finally:
                painter.restore()
        else:
            _PAINTERS[template](painter, native, native_value)

    if design["guard"]:
        cover = "open_cover_image" if opened else "cover_image"
        path = row[cover] or design[cover]
        cover_drawn = _draw_image_path(painter, path, rect, keep_aspect=False, placeholder=False)
        missing_layer |= bool(path) and not cover_drawn
        if not cover_drawn and not opened:
            painter.fillRect(rect, QtGui.QColor(83, 21, 17, 135))
        grip = button_guard_rect(rect)
        painter.fillRect(grip, QtGui.QColor("#141c25"))
        painter.setPen(QtGui.QColor("#f2f5f8"))
        font = QtGui.QFont(painter.font())
        font.setPixelSize(max(1, int(min(grip.height() * 0.65, grip.width() / (3 if opened else 4.8)))))
        painter.setFont(font)
        painter.drawText(grip, QtCore.Qt.AlignmentFlag.AlignCenter, "Close" if opened else "2× Open")
    if missing_layer:
        _paint_image_placeholder(painter, rect)
