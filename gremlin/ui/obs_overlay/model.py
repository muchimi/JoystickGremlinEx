# Copyright (C) 2026 EMCS (Gremlin Ex (GEX) contributions)
# Module created by Lolo350 for GremlinEx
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

from __future__ import annotations

import copy
import json
import logging
import math
import os
import re
import time
import uuid
from typing import Any

from psygnal import Signal
from PySide6 import QtCore

import gremlin.config
import gremlin.event_handler
import gremlin.shared_state
import gremlin.util

from .blink import default_blink, normalize_blink
from .visibility_logic import VISIBILITY_JOIN_OPERATIONS, assign_condition_letters

syslog = logging.getLogger("system")

SCENE_VERSION = 4
OVERLAY_WINDOW_TITLE = "GEX Overlay"

# Nine screen/canvas anchors + cycle order used by runtime control.
ANCHOR_KEYS = ("tl", "tm", "tr", "ml", "center", "mr", "bl", "bm", "br")
ANCHOR_LABELS = {
    "tl": "Top left",
    "tm": "Top middle",
    "tr": "Top right",
    "ml": "Middle left",
    "center": "Center",
    "mr": "Middle right",
    "bl": "Bottom left",
    "bm": "Bottom middle",
    "br": "Bottom right",
}

RUNTIME_BINDING_ACTIONS = (
    "anchor_tl",
    "anchor_tm",
    "anchor_tr",
    "anchor_ml",
    "anchor_center",
    "anchor_mr",
    "anchor_bl",
    "anchor_bm",
    "anchor_br",
    "anchor_cycle",
    "nudge_up",
    "nudge_down",
    "nudge_left",
    "nudge_right",
    "toggle_mouse_reposition",
    "toggle_page_visible",
    "toggle_target_visible",
    "reset_layout",
    "save",
    "save_as",
    "open_control_panel",
)

RUNTIME_BINDING_LABELS = {
    "anchor_tl": "Anchor top left",
    "anchor_tm": "Anchor top middle",
    "anchor_tr": "Anchor top right",
    "anchor_ml": "Anchor middle left",
    "anchor_center": "Anchor center",
    "anchor_mr": "Anchor middle right",
    "anchor_bl": "Anchor bottom left",
    "anchor_bm": "Anchor bottom middle",
    "anchor_br": "Anchor bottom right",
    "anchor_cycle": "Cycle anchor",
    "nudge_up": "Nudge up",
    "nudge_down": "Nudge down",
    "nudge_left": "Nudge left",
    "nudge_right": "Nudge right",
    "toggle_mouse_reposition": "Toggle mouse repositioning",
    "toggle_page_visible": "Toggle page visibility",
    "toggle_target_visible": "Toggle target visibility",
    "reset_layout": "Reset layout",
    "save": "Save",
    "save_as": "Save as new page",
    "open_control_panel": "Open control panel",
}

# Hold-style actions: fire while the input stays active (poll loop).
RUNTIME_HOLD_ACTIONS = frozenset({"nudge_up", "nudge_down", "nudge_left", "nudge_right"})

RUNTIME_NUDGE_DELTA = {
    "nudge_up": (0, -1),
    "nudge_down": (0, 1),
    "nudge_left": (-1, 0),
    "nudge_right": (1, 0),
}

# Grouping for the runtime keybinds dialog / inspector sections.
RUNTIME_BINDING_GROUPS = (
    (
        "Anchor points",
        (
            "anchor_tl",
            "anchor_tm",
            "anchor_tr",
            "anchor_ml",
            "anchor_center",
            "anchor_mr",
            "anchor_bl",
            "anchor_bm",
            "anchor_br",
            "anchor_cycle",
        ),
    ),
    (
        "Nudge",
        ("nudge_up", "nudge_down", "nudge_left", "nudge_right", "toggle_mouse_reposition"),
    ),
    (
        "Visibility",
        ("toggle_page_visible", "toggle_target_visible"),
    ),
    (
        "Layout / Save",
        ("reset_layout", "save", "save_as"),
    ),
    (
        "Panel",
        ("open_control_panel",),
    ),
)


def overlay_window_title(page: dict[str, Any] | None = None, name: str | None = None) -> str:
    label = str(name if name is not None else (page or {}).get("name") or "Overlay").strip() or "Overlay"
    return f"{OVERLAY_WINDOW_TITLE} — {label}"


def _optional_int(value) -> int | None:
    if value is None or value == "":
        return None
    try:
        return int(value)
    except TypeError, ValueError:
        return None


TAPE_PRESETS = {
    "speed_tape": {"tape_min": 0, "tape_max": 600, "tape_span": 100, "tape_step": 10, "tape_units": "kt"},
    "altitude_tape": {"tape_min": -1000, "tape_max": 50000, "tape_span": 1000, "tape_step": 100, "tape_units": "ft"},
    "heading_tape": {"tape_min": 0, "tape_max": 360, "tape_span": 100, "tape_step": 5, "tape_units": "°"},
}
TAPE_WIDGET_TYPES = tuple(TAPE_PRESETS)
METER_POLL_WIDGET_TYPES = (
    "custom_gauge", "segment_display", "history", "sys_stats", "axis_graph", "axis_bars", *TAPE_WIDGET_TYPES,
)
METER_POLL_MIN_MS = 100
METER_POLL_DEFAULT_MS = 500
METER_POLL_MAX_MS = 60_000


def meter_poll_interval_ms(item: dict[str, Any]) -> int:
    style = item.get("style") or {}
    try:
        interval = int(style.get("poll_interval_ms", METER_POLL_DEFAULT_MS))
    except (TypeError, ValueError, OverflowError):
        return METER_POLL_DEFAULT_MS
    return max(METER_POLL_MIN_MS, min(METER_POLL_MAX_MS, interval))


def tape_scale(widget_type: str, style: dict) -> tuple[float, float, float, float]:
    """Return safe axis limits, visible span and tick interval."""
    defaults = TAPE_PRESETS[widget_type]

    def number(key):
        try:
            value = float(style.get(key, defaults[key]))
        except (TypeError, ValueError, OverflowError):
            return defaults[key]
        return value if math.isfinite(value) and abs(value) <= 1e9 else defaults[key]

    low, high = number("tape_min"), number("tape_max")
    if high - low < 0.01:
        low, high = defaults["tape_min"], defaults["tape_max"]
    span_limit = 360 if widget_type == "heading_tape" else high - low
    span = max(0.01, min(span_limit, number("tape_span")))
    return low, high, span, max(0.01, number("tape_step"))


BOEING_ROTARY_TYPES = (
    "boeing_course_knob", "boeing_speed_knob", "boeing_heading_knob", "boeing_altitude_knob", "boeing_vs_wheel",
)
THUMBWHEEL_TYPES = ("thumbwheel", "boeing_vs_wheel")

WIDGET_TYPES = (
    "custom_gauge",
    "custom_button",
    "axis_bar",
    "axis_radio",
    "axis_fader",
    "axis_radial",
    "axis_encoder",
    "axis_paddle",
    "axis_graph",
    "axis_bars",
    "history",
    "axis_stick_square",
    "axis_crosshair",
    "axis_stick_circle",
    "axis_mouse",
    "axis_xyz",
    "axis_polar",
    "axis_ternary",
    "axis_radar",
    "button",
    "push_button",
    "gps_button",
    "display_button",
    "led",
    *TAPE_WIDGET_TYPES,
    "hat",
    "switch_4way",
    "switch_2way",
    "switch_3way",
    "rocker_2way",
    "rocker_3way",
    "metal_rocker",
    "rotary_knob",
    "dual_shaft_knob",
    "thumbwheel",
    "fcu_speed_knob",
    "fcu_altitude_knob",
    "fcu_heading_knob",
    "efis_baro_knob",
    "efis_range_knob",
    *BOEING_ROTARY_TYPES,
    "selector_knob",
    "cockpit_panel",
    "toggle",
    "label",
    "backlit_label",
    "segment_display",
    "sys_stats",
    "stopwatch",
    "input_display",
    "shape",
    "image",
    "svg",
    "application",
    "remote_view",
    "streamdeck",
    "browser",
    "efb",
    "ocr",
    "panel",  # legacy alias of shape
    "axis_dial",  # legacy alias of axis_radial
)

PALETTE_TYPES = (
    "custom_gauge",
    "button",
    "push_button",
    "gps_button",
    "display_button",
    "led",
    *TAPE_WIDGET_TYPES,
    "hat",
    "switch_4way",
    "switch_2way",
    "switch_3way",
    "rocker_2way",
    "rocker_3way",
    "metal_rocker",
    "rotary_knob",
    "dual_shaft_knob",
    "thumbwheel",
    "fcu_speed_knob",
    "fcu_altitude_knob",
    "fcu_heading_knob",
    "efis_baro_knob",
    "efis_range_knob",
    *BOEING_ROTARY_TYPES,
    "selector_knob",
    "cockpit_panel",
    "toggle",
    "axis_bar",
    "axis_radio",
    "axis_fader",
    "axis_radial",
    "axis_encoder",
    "axis_paddle",
    "axis_stick_square",
    "axis_crosshair",
    "axis_stick_circle",
    "axis_mouse",
    "axis_xyz",
    "axis_polar",
    "axis_ternary",
    "axis_radar",
    "sys_stats",
    "stopwatch",
    "axis_graph",
    "axis_bars",
    "history",
    "label",
    "backlit_label",
    "segment_display",
    "input_display",
    "shape",
    "image",
    "svg",
    "application",
    "remote_view",
    "streamdeck",
    "browser",
    "efb",
    "ocr",
)

AIRCRAFT_CONTROL_PRESETS = {
    "landing_gear_lever": (
        "Landing Gear Lever", "rocker_2way", (84, 154),
        {"aircraft_landing_gear": True, "hardware_style": "modern", "fill": "#ced5dc"},
    ),
    "aircraft_flap_selector": (
        "Flap Selector", "selector_knob", (162, 162),
        {"selector_labels": ("UP", "10°", "20°", "FULL"), "fill": "#e4e0d0"},
    ),
    "aircraft_magneto_selector": (
        "Magneto Selector", "selector_knob", (170, 170),
        {"selector_labels": ("OFF", "R", "L", "BOTH"), "fill": "#383b40"},
    ),
    "aircraft_fuel_selector": (
        "Fuel Tank Selector", "selector_knob", (170, 170),
        {"selector_labels": ("OFF", "LEFT", "BOTH", "RIGHT"), "fill": "#9a4d42"},
    ),
    "aircraft_battery_master": (
        "Battery Master Switch", "metal_rocker", (65, 105),
        {"hardware_style": "retro", "fill": "#c57768"},
    ),
    "aircraft_trim_switch": (
        "Elevator Trim Switch", "switch_3way", (58, 120),
        {"fill": "#5d626b"},
    ),
    "aircraft_autopilot_selector": (
        "Autopilot Mode Selector", "selector_knob", (176, 176),
        {"selector_labels": ("OFF", "HDG", "NAV", "APR"), "hardware_style": "modern", "fill": "#69747f"},
    ),
    "aircraft_radio_tuning": (
        "Radio Tuning Knob", "dual_shaft_knob", (132, 132),
        {"hardware_style": "modern", "fill": "#444d56"},
    ),
    "airbus_recessed_panel": (
        "A320 Recessed Panel", "cockpit_panel", (460, 260),
        {"fill": "#485965", "panel_screw_style": "recessed"},
    ),
    "airbus_gear_indicator": (
        "A320 Gear Indicator", "led", (86, 92),
        {"airbus_gear_indicator": True, "led_variant": "dual", "led_orientation": "vertical",
         "led_left_color": "#ff5454", "led_right_color": "#6eee83"},
    ),
    "airbus_light_2way": (
        "A320 Two-position Light Switch", "rocker_2way", (56, 100),
        {"airbus_light_switch": True, "fill": "#d5d7d6", "hardware_style": "modern"},
    ),
    "airbus_light_3way": (
        "A320 Three-position Light Switch", "rocker_3way", (56, 112),
        {"airbus_light_switch": True, "fill": "#d5d7d6", "hardware_style": "modern"},
    ),
}

def _cockpit_toggle_preset(title, count, finish, *, ring="", cap="#e8e1cb", spring=()):
    return title, "custom_button", (82, 112), {
        "button_design": {
            "count": count,
            "template": f"rocker_{count}way",
            "template_style": {"cockpit_toggle": finish, "toggle_ring_color": ring, "toggle_cap_color": cap},
            "positions": {position: {"spring": True} for position in spring},
        },
    }


DEFAULT_ANNUNCIATOR_LENS = "#909294"

_ANNUNCIATOR_STYLE = {
    "gps_indicator": "annunciator", "gps_indicator_color": "#ff423a", "gps_transition_color": "#ffb52a",
    "annunciator_button_mode": "indicator", "fill": "#272622", "annunciator_lens": DEFAULT_ANNUNCIATOR_LENS,
    "font_color": "#181712", "font_size": 14, "font_bold": True, "font_shadow": False,
}

COCKPIT_PRESETS = {
    "annunciator_button": ("Annunciator Button", "gps_button", (84, 41), _ANNUNCIATOR_STYLE),
    "svg_annunciator": ("SVG Annunciator", "gps_button", (112, 56),
                        dict(_ANNUNCIATOR_STYLE, svg_annunciator=True, font_size=18)),
    "brushed_metal_panel": (
        "Brushed Metal Panel", "cockpit_panel", (640, 250),
        {"hardware_style": "modern", "fill": "#292a2a", "panel_screw_style": "flush",
         "panel_mount_holes": True, "panel_mount_caps": True},
    ),
    "metal_toggle_2way": _cockpit_toggle_preset("Metal Toggle · 2 Position", 2, "slim"),
    "metal_toggle_3way": _cockpit_toggle_preset("Metal Toggle · 3 Position", 3, "wide", ring="#d97224"),
    "metal_toggle_one_side_return": _cockpit_toggle_preset(
        "Metal Toggle · One-Side Return", 3, "slim", ring="#bd352d", spring=("last",),
    ),
    "metal_toggle_center_return": _cockpit_toggle_preset(
        "Metal Toggle · Center Return", 3, "wide", ring="#bd352d", spring=("first", "last"),
    ),
    "capped_toggle_2way": _cockpit_toggle_preset("Capped Toggle · 2 Position", 2, "plastic"),
    "capped_toggle_3way": _cockpit_toggle_preset("Capped Toggle · 3 Position", 3, "plastic", cap="#357bbd"),
    "capped_toggle_spring_return": _cockpit_toggle_preset(
        "Capped Toggle · Spring Return", 2, "plastic", cap="#ca3930", spring=("last",),
    ),
}
ANNUNCIATOR_LENSES = {
    "classic": "Twin lamp", "diffuse": "Diffuse", "led": "LED", "edge": "Edge light",
    "stacked": "Two vertical dots", "wide_bar": "Wide bottom bar", "window": "Small rectangle",
}


def _svg_lamp(title, size, color, effect, *, mode="indicator", round_face=False):
    style = dict(_ANNUNCIATOR_STYLE, svg_annunciator=True, annunciator_button_mode=mode,
                 gps_indicator_color=color, annunciator_effect=effect, annunciator_round=round_face, font_size=18)
    if effect in ("edge", "stacked", "wide_bar", "window"):
        style.update(fill="#25292f", annunciator_lens="#41494f", font_color="#eef4f8")
    if effect == "led":
        style.update(annunciator_lens="#354047", show_label=False)
    return title, "gps_button", size, style


SVG_CONTROL_PRESETS = {
    "svg_touch_button": ("SVG Touch Button", "push_button", (94, 94), {"web_svg": True}),
    "svg_display_button": ("SVG Display Button", "display_button", (100, 100), {"web_svg": True}),
    "svg_gps_button": ("SVG GPS Button", "gps_button", (96, 54), {"web_svg": True}),
    "svg_rocker_3way": ("SVG Three-position Rocker", "rocker_3way", (66, 112), {"web_svg": True}),
    "svg_toggle": ("SVG Toggle", "toggle", (110, 50), {"web_svg": True}),
    "svg_capped": ("SVG Capped Switch", "custom_button", (82, 112),
                   dict(COCKPIT_PRESETS["capped_toggle_3way"][3], web_svg=True)),
    "svg_thumbwheel": ("SVG Thumbwheel", "thumbwheel", (68, 132), {"web_svg": True}),
    "svg_encoder": ("SVG Encoder", "axis_encoder", (140, 140), {"web_svg": True}),
    "svg_rocker": ("SVG Rocker", "rocker_2way", (66, 112), {"web_svg": True}),
    "svg_flip": ("SVG Flip Switch", "metal_rocker", (68, 116), {"web_svg": True}),
    "svg_paddle": ("SVG Paddle", "axis_paddle", (156, 156), {"web_svg": True}),
    "svg_knob": ("SVG Rotary Knob", "rotary_knob", (126, 126), {"web_svg": True}),
    "svg_dual_knob": ("SVG Dual-shaft Knob", "dual_shaft_knob", (146, 146), {"web_svg": True}),
    "svg_selector": ("SVG Selector", "selector_knob", (150, 150), {"web_svg": True}),
    "svg_boeing_ap": _svg_lamp("SVG Boeing MCP", (80, 92), "#63ff92", "stacked", mode="momentary"),
    "svg_airbus_ap": _svg_lamp("SVG Airbus AP", (96, 88), "#60ff96", "window", mode="momentary"),
    "svg_garmin_ap": _svg_lamp("SVG Garmin GPS", (112, 58), "#69ff94", "wide_bar", mode="momentary"),
    "svg_master_caution": _svg_lamp("SVG Master Caution", (96, 96), "#ffae18", "diffuse", mode="momentary"),
    "svg_master_warning": _svg_lamp("SVG Master Warning", (96, 96), "#ff3026", "diffuse", mode="momentary"),
    "svg_round_lamp": _svg_lamp("SVG Round Lamp", (88, 88), "#42dd93", "diffuse", round_face=True),
    "svg_round_button": _svg_lamp("SVG Round Button", (96, 96), "#419bff", "diffuse", mode="momentary", round_face=True),
    "svg_led": _svg_lamp("SVG LED Lamp", (42, 42), "#40f87a", "led", round_face=True),
    "svg_edge": _svg_lamp("SVG Edge Button", (132, 62), "#48baff", "edge", mode="toggle"),
    "svg_power": _svg_lamp("SVG Power Button", (96, 96), "#47ff91", "edge", mode="toggle", round_face=True),
}
SVG_AIRCRAFT_PRESETS = {
    "svg_" + kind: ("SVG " + title, kind, (size, size), {"web_svg": True})
    for kind, title, size in (
        ("fcu_speed_knob", "Airbus Speed", 132), ("fcu_altitude_knob", "Airbus Altitude", 152),
        ("fcu_heading_knob", "Airbus Heading", 132), ("efis_baro_knob", "Airbus Baro", 152),
        ("efis_range_knob", "Airbus Range", 152), ("boeing_course_knob", "Boeing Course", 112),
        ("boeing_speed_knob", "Boeing IAS/Mach", 112), ("boeing_heading_knob", "Boeing Heading", 152),
        ("boeing_altitude_knob", "Boeing Altitude", 124),
    )
}
SVG_AIRCRAFT_PRESETS["svg_boeing_vs_wheel"] = ("SVG Boeing V/S Wheel", "boeing_vs_wheel", (72, 132), {"web_svg": True})
# Web components use an ordinary label for geometry and the editor placeholder.
# The browser resolves the component ID without importing a game plugin in the designer.
WEB_COMPONENTS = {
    "web_clock": ("Local Clock", "gex-clock", (240, 72), "mdi.clock-outline"),
    "web_shield_demo": ("Shield Simulator", "sc-shields-demo", (360, 590), "mdi.shield-outline"),
    "web_sc_limits": ("SC Flight Limits", "sc:main:limiters", (256, 500), "mdi.tune-vertical"),
    "web_sc_shields": ("SC Shields", "sc:main:shields", (400, 492), "mdi.shield"),
    "web_sc_scanner": ("SC Scanner", "sc:scanning:scanner", (540, 500), "mdi.radar"),
    "web_sc_vitals": ("SC Vitals", "sc:environment:readings", (720, 465), "mdi.heart-pulse"),
    "web_sc_emotes": ("SC Emotes", "sc:emotes:actions", (940, 460), "mdi.emoticon-outline"),
    "web_sc_ifcs": ("SC Flight Assist", "sc:ifcs:actions", (940, 460), "mdi.airplane"),
    "web_sc_target": ("SC Target", "sc:combat:target", (464, 356), "mdi.crosshairs-gps"),
    "web_sc_counts": ("SC Countermeasures", "sc:combat:countermeasure-counts", (464, 140), "mdi.counter"),
    "web_sc_turret": ("SC Turret Speed", "sc:combat:limiters", (110, 560), "mdi.speedometer"),
    "web_sc_laser": ("SC Laser Power", "sc:mining:limiters", (100, 580), "mdi.flash"),
    "web_sc_mining": ("SC Mining Gauges", "sc:mining:scanner", (606, 252), "mdi.pickaxe"),
    "web_sc_salvage": ("SC Salvage Gauges", "sc:salvage:scanner", (606, 252), "mdi.recycle"),
    "web_sc_charts": ("SC Frame Rate", "sc:debug:charts", (480, 320), "mdi.chart-line"),
    "web_sc_modes": ("SC Combat Modes", "sc:combat:actions", (940, 80), "mdi.toggle-switch"),
}
WEB_COMPONENT_PRESETS = {
    key: (title, "label", size, dict(web_component=component, fill="#132635", font_color="#83d6d3", font_size=16))
    for key, (title, component, size, _) in WEB_COMPONENTS.items()
}
WIDGET_PRESETS = {**AIRCRAFT_CONTROL_PRESETS, **COCKPIT_PRESETS, **SVG_CONTROL_PRESETS,
                  **SVG_AIRCRAFT_PRESETS, **WEB_COMPONENT_PRESETS}

PALETTE_GROUPS = (
    ("Buttons", ("custom_button", "button", "push_button", "gps_button", "display_button", "toggle", "rocker_2way", "rocker_3way", "metal_rocker",
                 "selector_knob", "hat", "switch_4way", "switch_2way", "switch_3way")),
    ("Encoders", ("axis_encoder", "rotary_knob", "dual_shaft_knob", "thumbwheel")),
    ("Aircraft", tuple(AIRCRAFT_CONTROL_PRESETS)),
    ("Cockpit", ("annunciator_grid", *COCKPIT_PRESETS, "cockpit_panel")),
    ("SVG controls", tuple(k for k, preset in SVG_CONTROL_PRESETS.items() if preset[3].get("web_svg"))),
    ("SVG annunciators", tuple(k for k, preset in SVG_CONTROL_PRESETS.items() if preset[3].get("svg_annunciator"))),
    ("SVG aircraft knobs", tuple(SVG_AIRCRAFT_PRESETS)),
    ("Single axis", ("axis_bar", "axis_radio", "axis_fader", "axis_radial", "axis_paddle")),
    ("Double axis", ("axis_stick_square", "axis_crosshair", "axis_stick_circle", "axis_mouse")),
    ("3 Axis", ("axis_xyz", "axis_polar", "axis_ternary", "axis_radar")),
    ("Meters", ("custom_gauge", "led", "segment_display", *TAPE_WIDGET_TYPES, "history", "sys_stats", "stopwatch")),
    ("Special", ("fcu_speed_knob", "fcu_heading_knob", "fcu_altitude_knob", "efis_baro_knob", "efis_range_knob",
                 *BOEING_ROTARY_TYPES)),
    ("Web components", tuple(WEB_COMPONENTS)),
    ("Other", ("axis_graph", "axis_bars", "label", "backlit_label", "input_display",
               "shape", "image", "svg", "application", "remote_view", "streamdeck", "browser", "efb", "ocr")),
)

DEFAULT_SIZES = {
    "custom_gauge": (220, 220),
    "custom_button": (84, 84),
    "speed_tape": (100, 250),
    "altitude_tape": (100, 250),
    "heading_tape": (300, 84),
    "axis_bar": (48, 180),
    "axis_radio": (220, 36),
    "axis_fader": (40, 180),
    "axis_radial": (150, 150),
    "axis_encoder": (150, 150),
    "axis_paddle": (160, 160),
    "axis_graph": (420, 180),
    "axis_bars": (220, 180),
    "history": (220, 96),
    "axis_dial": (150, 150),
    "axis_stick_square": (168, 168),
    "axis_stick_circle": (180, 180),
    "axis_crosshair": (220, 220),
    "axis_mouse": (180, 180),
    "axis_xyz": (240, 240),
    "axis_polar": (240, 240),
    "axis_ternary": (300, 280),
    "axis_radar": (240, 240),
    "button": (88, 32),
    "push_button": (72, 72),
    "gps_button": (104, 52),
    "display_button": (80, 80),
    "led": (72, 72),
    "toggle": (88, 32),
    "hat": (108, 108),
    "switch_4way": (120, 120),
    "switch_2way": (100, 100),
    "switch_3way": (48, 120),
    "rocker_2way": (58, 100),
    "rocker_3way": (58, 112),
    "metal_rocker": (58, 100),
    "rotary_knob": (100, 100),
    "dual_shaft_knob": (124, 124),
    "thumbwheel": (68, 124),
    "fcu_speed_knob": (132, 132),
    "fcu_altitude_knob": (152, 152),
    "fcu_heading_knob": (132, 132),
    "efis_baro_knob": (152, 152),
    "efis_range_knob": (152, 152),
    "boeing_course_knob": (112, 112),
    "boeing_speed_knob": (112, 112),
    "boeing_heading_knob": (152, 152),
    "boeing_altitude_knob": (124, 124),
    "boeing_vs_wheel": (72, 132),
    "selector_knob": (150, 150),
    "cockpit_panel": (460, 260),
    "label": (140, 28),
    "backlit_label": (148, 44),
    "segment_display": (236, 64),
    "sys_stats": (220, 88),
    "stopwatch": (180, 180),
    "input_display": (560, 220),
    "shape": (280, 160),
    "image": (200, 120),
    "svg": (240, 240),
    "application": (480, 270),
    "remote_view": (480, 270),
    "streamdeck": (320, 208),
    "browser": (640, 400),
    "efb": (720, 480),
    "ocr": (280, 120),
    "panel": (280, 160),
}

DEFAULT_LABELS = {
    "axis_bar": "",
    "axis_radio": "",
    "axis_fader": "",
    "axis_radial": "",
    "axis_encoder": "",
    "axis_paddle": "",
    "axis_graph": "",
    "axis_bars": "",
    "history": "History",
    "axis_dial": "",
    "axis_stick_square": "",
    "axis_stick_circle": "",
    "axis_crosshair": "",
    "axis_mouse": "",
    "axis_xyz": "",
    "axis_polar": "",
    "axis_ternary": "",
    "axis_radar": "",
    "button": "BTN",
    "display_button": "KEY",
    "fcu_speed_knob": "SPD",
    "fcu_heading_knob": "HDG",
    "fcu_altitude_knob": "ALT",
    "efis_baro_knob": "BARO",
    "efis_range_knob": "RANGE",
    "boeing_course_knob": "COURSE",
    "boeing_speed_knob": "IAS/MACH",
    "boeing_heading_knob": "HEADING",
    "boeing_altitude_knob": "ALTITUDE",
    "boeing_vs_wheel": "V/S",
    "thumbwheel": "",
    "toggle": "",
    "hat": "",
    "switch_4way": "",
    "switch_2way": "",
    "switch_3way": "",
    "label": "Label",
    "backlit_label": "STATUS",
    "sys_stats": "",
    "stopwatch": "",
    "input_display": "",
    "shape": "",
    "image": "",
    "svg": "",
    "application": "",
    "remote_view": "Remote",
    "streamdeck": "",
    "browser": "Browser",
    "efb": "SC EFB",
    "ocr": "OCR",
    "panel": "",
}


LED_COLOR_PRESETS = {
    "Red": "#ff383d",
    "Amber": "#ffbf25",
    "Orange": "#ff771c",
    "Green": "#40f87a",
    "Blue": "#389bff",
}
ANNUNCIATOR_COLORS = {name.lower(): LED_COLOR_PRESETS[name] for name in ("Green", "Amber", "Red", "Blue")}
PUSH_BUTTON_COLOR_PRESETS = {"Gray plastic": "#858b93", **LED_COLOR_PRESETS}
GPS_BUTTON_COLOR_PRESETS = {"Black plastic": "#272a2f", "Gray plastic": "#595e65", **LED_COLOR_PRESETS}
PUSH_BUTTON_TRANSITION = 2
PUSH_BUTTON_INDICATOR_STYLES = {
    "none": "None",
    "bar": "Bar",
    "dots": "Two horizontal dots",
    "airbus": "Airbus rectangle",
    "boeing": "Boeing stacked dots",
    "annunciator": "Annunciator face",
}
KNOB_RING_COLOR_PRESETS = {
    "Gray": "#34383f",
    **{name: LED_COLOR_PRESETS[name] for name in ("Green", "Amber", "Red", "Blue")},
}
LED_DEFAULT_COLORS = {"left": "Red", "middle": "Amber", "right": "Green"}
LED_VARIANTS = {
    "single": ("left",),
    "dual": ("left", "right"),
    "triple": ("left", "middle", "right"),
}


def led_lamp_slots(style: dict) -> tuple[str, ...]:
    if style.get("airbus_gear_indicator"):
        return LED_VARIANTS["dual"]
    return LED_VARIANTS.get(str(style.get("led_variant")), LED_VARIANTS["single"])


def led_is_vertical(style: dict) -> bool:
    return bool(style.get("airbus_gear_indicator")) or style.get("led_orientation") == "vertical"


def led_input_slots(style: dict) -> tuple[str, ...]:
    lamps = led_lamp_slots(style)
    return ("shared", *lamps) if len(lamps) == 2 else lamps


def widget_display_name(item: dict[str, Any] | None) -> str:
    """Inspector/pane name: explicit name, else on-screen label, else type."""
    if not item:
        return "Widget"
    name = str(item.get("name") or "").strip()
    if name:
        return name
    label = str(item.get("label") or "").strip()
    if label:
        return label
    widget_type = str(item.get("type") or "widget")
    fallback = DEFAULT_LABELS.get(widget_type) or widget_type.replace("_", " ").title()
    return fallback or "Widget"


def widget_is_locked(item: dict[str, Any] | None) -> bool:
    return bool(item and item.get("locked"))


def _new_id() -> str:
    return str(uuid.uuid4())


_VARIABLE_NAME_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
_VARIABLE_TOKEN_RE = re.compile(r"%([A-Za-z_][A-Za-z0-9_]*)%")


def overlay_variable_name(raw) -> str:
    """Strip wrapping % and whitespace from a variable name."""
    text = str(raw or "").strip()
    if len(text) >= 2 and text.startswith("%") and text.endswith("%"):
        text = text[1:-1].strip()
    return text.strip("%").strip()


def overlay_variable_token(name) -> str:
    cleaned = overlay_variable_name(name)
    return f"%{cleaned}%" if cleaned else ""


def resolve_overlay_text(text, scene=None) -> str:
    """Replace %name% tokens with current overlay variable values."""
    raw = str(text or "")
    if "%" not in raw:
        return raw
    if scene is None:
        try:
            from gremlin.ui.obs_overlay import OverlayManager

            scene = OverlayManager().scene
        except Exception:
            scene = None
    values: dict[str, str] = {}
    if scene is not None:
        for row in getattr(scene, "variables", None) or []:
            name = overlay_variable_name((row or {}).get("name"))
            if name:
                values[name.casefold()] = str((row or {}).get("value") if (row or {}).get("value") is not None else "")

    def _repl(match: re.Match) -> str:
        return values.get(match.group(1).casefold(), "")

    resolved = _VARIABLE_TOKEN_RE.sub(_repl, raw)
    resolved = re.sub(r"\s*,\s*,+", ", ", resolved)
    resolved = re.sub(r"^\s*,\s*", "", resolved)
    resolved = re.sub(r"\s*,\s*$", "", resolved)
    resolved = re.sub(r"\s{2,}", " ", resolved)
    return resolved.strip()


def overlay_variable_name_ok(name) -> bool:
    return bool(_VARIABLE_NAME_RE.match(overlay_variable_name(name)))


def default_overlay_variable(name: str = "") -> dict[str, Any]:
    cleaned = overlay_variable_name(name)
    return {
        "id": _new_id(),
        "name": cleaned,
        "default": "",
        "value": "",
        "reset_seconds": 5.0,
        "reset_timer": False,
        "reset_on_deactivate": False,
    }


def normalize_overlay_variable(raw) -> dict[str, Any] | None:
    if not isinstance(raw, dict):
        return None
    name = overlay_variable_name(raw.get("name"))
    if not overlay_variable_name_ok(name):
        return None
    try:
        reset_seconds = float(raw.get("reset_seconds") or 0)
    except TypeError, ValueError:
        reset_seconds = 0.0
    reset_seconds = max(0.0, reset_seconds)
    if "reset_timer" in raw:
        reset_timer = bool(raw.get("reset_timer"))
    else:
        reset_timer = reset_seconds > 0.0
    if reset_timer and reset_seconds <= 0.0:
        reset_seconds = 5.0
    ident = str(raw.get("id") or "").strip() or _new_id()
    return {
        "id": ident,
        "name": name,
        "default": str(raw.get("default") or ""),
        "value": str(raw.get("value") if raw.get("value") is not None else raw.get("default") or ""),
        "reset_seconds": reset_seconds,
        "reset_timer": reset_timer,
        "reset_on_deactivate": bool(raw.get("reset_on_deactivate")),
    }


def normalize_overlay_variables(raw) -> list[dict[str, Any]]:
    rows = []
    seen: set[str] = set()
    for entry in raw or []:
        item = normalize_overlay_variable(entry)
        if not item:
            continue
        key = item["name"].casefold()
        if key in seen:
            continue
        seen.add(key)
        rows.append(item)
    rows.sort(key=lambda row: str(row.get("name") or "").casefold())
    return rows


def default_style(widget_type: str) -> dict[str, Any]:
    """Default visual style for a widget type."""
    style: dict[str, Any] = {
        "fill": "#121826",
        "fill_on": "#ff6b35",
        "border": "#2c3a52",
        "border_on": "#ffb347",
        "border_width": 2.0,
        "border_enabled": True,
        "corner_radius": 6.0,
        "indicator": "#ff5a3c",
        "indicator_size": 12.0,
        "track": "#0b1220",
        "fill_bar": "#ff6b35",
        "grid": "#2a3a55",
        "grid_width": 1.0,
        "crosshair": "#5a6a84",
        "needle": "#ff5a3c",
        "needle_width": 3.0,
        "font_family": "Segoe UI",
        "font_size": 11,
        "font_bold": True,
        "font_italic": False,
        "font_underline": False,
        "font_strike": False,
        "font_shadow": False,
        "font_shadow_color": "#80000000",
        "font_shadow_angle": 135.0,
        "font_shadow_distance": 3.0,
        "font_shadow_spread": 0.0,
        "font_shadow_size": 0.0,
        "font_shadow_dx": 2,
        "font_shadow_dy": 2,
        "font_stroke_width": 0,
        "font_stroke_color": "#000000",
        "font_color": "#f4efe4",
        "shadow": False,
        "shadow_color": "#66000000",
        "shadow_angle": 135.0,
        "shadow_distance": 4.0,
        "shadow_spread": 0.0,
        "shadow_size": 6.0,
        "axis_label_font_family": "Segoe UI",
        "axis_label_font_size": 11,
        "axis_label_font_bold": True,
        "axis_label_font_italic": False,
        "axis_label_font_underline": False,
        "axis_label_font_strike": False,
        "axis_label_font_shadow": False,
        "axis_label_font_shadow_color": "#80000000",
        "axis_label_font_shadow_angle": 135.0,
        "axis_label_font_shadow_distance": 3.0,
        "axis_label_font_shadow_spread": 0.0,
        "axis_label_font_shadow_size": 0.0,
        "axis_label_font_shadow_dx": 2,
        "axis_label_font_shadow_dy": 2,
        "axis_label_font_stroke_width": 0,
        "axis_label_font_stroke_color": "#000000",
        "axis_label_font_color": "#f4efe4",
        "caption_font_family": "Segoe UI",
        "caption_font_size": 10,
        "caption_font_bold": True,
        "caption_font_italic": False,
        "caption_font_underline": False,
        "caption_font_strike": False,
        "caption_font_shadow": False,
        "caption_font_shadow_color": "#80000000",
        "caption_font_shadow_angle": 135.0,
        "caption_font_shadow_distance": 3.0,
        "caption_font_shadow_spread": 0.0,
        "caption_font_shadow_size": 0.0,
        "caption_font_shadow_dx": 2,
        "caption_font_shadow_dy": 2,
        "caption_font_stroke_width": 0,
        "caption_font_stroke_color": "#000000",
        "caption_font_color": "#f4efe4",
        "label_offset_x": 0,
        "label_offset_y": 0,
        "show_label": True,
        "show_axis_labels": True,
        "axis_label_n": "U",
        "axis_label_s": "D",
        "axis_label_e": "R",
        "axis_label_w": "L",
        "axis_label_spread": 100,
        "orientation": "vertical",
        "shape": "rounded",
        "ring_count": 3,
        "show_center_line": True,
        "show_dot_crosshair": False,
        "show_dot_shadow": True,
        "show_grid": True,
        "grid_fade": False,
        "indicator_shape": "circle",
        "angle_step": 0,
        "radio_steps": 5,
        "deadzone": 0.0,
        "invert_display": False,
        "opacity": 1.0,
        "auto_scale_font": False,
        "show_current_mode": False,
    }
    if widget_type == "axis_bar":
        style.update({"corner_radius": 6.0, "indicator_size": 14.0, "show_label": False, "show_dot_shadow": True})
    elif widget_type == "axis_radio":
        style.update({"orientation": "horizontal", "radio_steps": 5, "show_label": False})
    elif widget_type == "axis_fader":
        style.update(
            {
                "corner_radius": 4.0,
                "indicator_size": 0.0,
                "radio_steps": 8,
                "show_label": False,
                "fill_bar": "#b04a25",
            }
        )
    elif widget_type in ("axis_radial", "axis_dial"):
        style.update({"indicator_size": 10.0, "show_label": False, "needle_width": 14.0, "radio_steps": 11})
    elif widget_type == "axis_encoder":
        style.update({"show_label": False, "needle_width": 0.0, "radio_steps": 16})
    elif widget_type == "axis_paddle":
        style.update(
            {
                "show_label": False,
                "fill": "#6a6f78",
                "fill_on": "#c4c8d0",
                "border": "#1a1d22",
                "indicator": "#2a2e36",
                "indicator_size": 18.0,
                "paddle_start_deg": 0.0,
                "paddle_end_deg": 70.0,
                "paddle_direction": "cw",
                "paddle_image": "",
            }
        )
    elif widget_type == "axis_graph":
        style.update(
            {
                "show_label": False,
                "show_legend": True,
                "show_grid": True,
                "period_s": 8.0,
                "value_min": -1.0,
                "value_max": 1.0,
                "unit": "",
                "grid_width": 1.0,
            }
        )
    elif widget_type == "history":
        from .graph_track import DEFAULT_HISTORY_POINTS

        style.update(
            show_label=True,
            indicator="#6ce5cf",
            font_size=12,
            history_points=DEFAULT_HISTORY_POINTS,
            history_trend=False,
            unit="",
        )
    elif widget_type == "axis_bars":
        style.update(
            {
                "show_label": False,
                "show_legend": True,
                "show_grid": True,
                "orientation": "vertical",
                "range_auto": True,
                "value_min": 0.0,
                "value_max": 100.0,
                "unit": "%",
                "grid_width": 1.0,
            }
        )
    elif widget_type == "axis_stick_square":
        style.update(
            {
                "axis_label_n": "F",
                "axis_label_s": "A",
                "axis_label_e": "R",
                "axis_label_w": "L",
                "indicator_size": 14.0,
                "show_label": False,
            }
        )
    elif widget_type == "axis_stick_circle":
        style.update({"indicator_size": 14.0, "show_label": False, "ring_count": 2})
    elif widget_type == "axis_crosshair":
        style.update(
            {
                "fill": "#0a1220",
                "indicator_size": 14.0,
                "show_label": False,
                "ring_count": 3,
            }
        )
    elif widget_type == "axis_xyz":
        style.update(
            {
                "show_label": False,
                "corner_radius": 6.0,
                "indicator_size": 12.0,
                "indicator": "#ff5a3c",
                "indicator_shape": "circle",
                "show_dot_shadow": True,
                "show_dot_crosshair": False,
                "show_projection": True,
                "projection": "#ff5a3c",
                "projection_width": 2.5,
                "needle_width": 2.5,
                "axis_length": 0.30,
                "invert_x": False,
                "invert_y": False,
                "invert_z": False,
                "show_grid": True,
                "grid": "#2a3a55",
                "grid_width": 1.0,
                "grid_divisions": 4,
                "show_bounds_box": False,
                "box": "#5a6a84",
                "box_fill": "#20304040",
                "box_width": 1.2,
                "axis": "#e6e8ec",
                "axis_width": 0.5,
                "show_axis_arrows": True,
                "arrow_size": 7.0,
                "show_vector": False,
                "vector": "#ff5a3c",
                "vector_width": 2.5,
                "show_vector_arrow": True,
                "show_sphere": False,
                "sphere": {
                    "type": "gradient",
                    "style": "radial",
                    "angle": 135.0,
                    "scale": 130.0,
                    "smoothness": 100.0,
                    "stops": [
                        {"pos": 0.0, "color": "#fff2ebe0"},
                        {"pos": 42.0, "color": "#ffb0b0b0"},
                        {"pos": 100.0, "color": "#ff5a5a5a"},
                    ],
                    "midpoints": [0.45, 0.55],
                },
                "sphere_border": "#00000000",
                "sphere_width": 1.0,
            }
        )
    elif widget_type == "axis_polar":
        style.update(
            {
                "show_label": False,
                "corner_radius": 6.0,
                "indicator_size": 12.0,
                "indicator": "#ff5a3c",
                "indicator_shape": "circle",
                "show_dot_shadow": True,
                "show_dot_crosshair": False,
                "show_projection": True,
                "projection": "#ff5a3c",
                "projection_width": 2.0,
                "needle_width": 2.5,
                "axis_length": 0.30,
                "invert_x": False,
                "invert_y": False,
                "invert_z": False,
                "show_grid": True,
                "grid": "#2a3a55",
                "grid_width": 1.0,
                "grid_divisions": 4,
                "show_bounds_box": False,
                "box": "#5a6a84",
                "box_fill": "#20304040",
                "box_width": 1.2,
                "axis": "#e6e8ec",
                "axis_width": 0.5,
                "show_axis_arrows": True,
                "arrow_size": 7.0,
                "show_vector": True,
                "vector": "#ff5a3c",
                "vector_width": 2.5,
                "show_vector_arrow": True,
                "show_sphere": True,
                "sphere": "#c8c4bc",
                "sphere_border": "#2c4a6e",
                "sphere_width": 1.2,
                "show_sphere_equator": True,
            }
        )
    elif widget_type == "axis_ternary":
        style.update(
            {
                "show_label": False,
                "fill": "#00000000",
                "indicator_size": 12.0,
                "indicator": "#ff5a3c",
                "indicator_shape": "circle",
                "show_dot_shadow": True,
                "show_dot_crosshair": False,
                "axis": "#e6e8ec",
                "axis_width": 0.5,
                "show_axis_arrows": True,
                "arrow_size": 7.0,
            }
        )
    elif widget_type == "axis_radar":
        style.update(
            {
                "show_label": False,
                "fill": "#0a1220",
                "corner_radius": 0.0,
                "show_grid": True,
                "grid": "#2a3a55",
                "grid_width": 1.0,
                "ring_count": 5,
                "show_center_line": True,
                "crosshair": "#3a4a64",
                "axis": "#e6e8ec",
                "axis_width": 0.5,
                "show_axis_arrows": True,
                "arrow_size": 7.0,
                "show_slew_limits": True,
                "slew_left_deg": -60.0,
                "slew_right_deg": 60.0,
                "for_min_deg": 10.0,
                "for_max_deg": 180.0,
                "range_min": 0.0,
                "range_max": 100.0,
                "invert_x": False,
                "invert_y": False,
                "invert_z": False,
                "fov": "#ff5a3c",
                "fov_fill": "#40ff5a3c",
                "fov_width": 2.0,
                "show_fov_scan": True,
                "projection": "#ff5a3c",
                "projection_width": 1.5,
            }
        )
    elif widget_type == "axis_mouse":
        style.update(
            {
                "show_label": False,
                "show_axis_labels": False,
                "indicator_size": 28.0,
                "needle_width": 4.0,
                "mouse_mode": "vjoy",
                "mouse_max": 250,
                "mouse_idle_s": 1.0,
            }
        )
    elif widget_type in TAPE_WIDGET_TYPES:
        style.update(
            TAPE_PRESETS[widget_type],
            orientation="horizontal" if widget_type == "heading_tape" else "vertical",
            fill="#bd0c1720",
            border="#775d9a9d",
            font_color="#dafbf2",
            tape_tick_color="#92c7c1",
            tape_marker_color="#b9ff91",
            tape_major_every=2,
            tape_tick_length=18,
            tape_tick_width=1.0,
            tape_font_size=12,
            tape_show_ticks=True,
            tape_show_labels=True,
        )
    elif widget_type == "led":
        style.update(
            hardware_style="retro",
            led_variant="single",
            led_orientation="horizontal",
            led_reverse=False,
            led_bezel=True,
            **{f"led_{slot}_color": LED_COLOR_PRESETS[name] for slot, name in LED_DEFAULT_COLORS.items()},
        )
    elif widget_type == "button":
        style.update(
            {
                "fill": "#3a1518",
                "fill_on": "#ff6b35",
                "border": "#6a2a22",
                "border_on": "#ffcc66",
                "font_size": 10,
                "shape": "rounded",
                "corner_radius": 5.0,
                "appearance_mode": "press",
                "appearance_state": "",
                "appearance_state_id": "",
                "image_path": "",
                "image_path_on": "",
                "image_keep_aspect": True,
            }
        )
    elif widget_type == "push_button":
        style.update(
            hardware_style="retro",
            fill=PUSH_BUTTON_COLOR_PRESETS["Gray plastic"],
            image_path="",
            font_size=12,
            appearance_mode="press",
            appearance_state="",
            appearance_state_id="",
            gps_indicator="none",
            gps_indicator_color=LED_COLOR_PRESETS["Green"],
            gps_transition_color=LED_COLOR_PRESETS["Amber"],
        )
    elif widget_type == "gps_button":
        style.update(fill=GPS_BUTTON_COLOR_PRESETS["Black plastic"], font_size=12, font_color="#ffffff",
                     gps_indicator="bar", gps_indicator_color=LED_COLOR_PRESETS["Green"],
                     gps_transition_color=LED_COLOR_PRESETS["Amber"])
    elif widget_type == "display_button":
        style.update(fill="#132032", fill_on="#224a68", font_size=12,
                     image_path="", image_path_on="", appearance_mode="press")
    elif widget_type in ROCKER_WIDGET_TYPES:
        style.update(orientation="vertical", fill="#555b63", border="#13171b", show_label=False,
                     hardware_style="modern" if widget_type == "metal_rocker" else "retro")
    elif widget_type in ("rotary_knob", *SELECTOR_KNOB_TYPES):
        style.update(fill="#666a70", hardware_style="retro", knob_ridges=True, show_label=False,
                     selector_labels=list(DEFAULT_SELECTOR_LABELS))
    elif widget_type == "dual_shaft_knob":
        style.update(fill=KNOB_RING_COLOR_PRESETS["Gray"], hardware_style="retro", knob_ridges=True, show_label=False)
    elif widget_type == "thumbwheel":
        style.update(fill="#25282d", orientation="vertical", knob_ridges=True, show_label=False,
                     thumbwheel_self_center=False, thumbwheel_press=False)
    elif widget_type in AIRBUS_ROTARY_TYPES:
        style.update(fill="#575c64", indicator="#ffbf70", hardware_style="retro", knob_ridges=True, show_label=False)
    elif widget_type in BOEING_ROTARY_TYPES:
        color = "#333940" if widget_type in ("boeing_speed_knob", "boeing_vs_wheel") else "#747b83"
        style.update(fill=color, indicator="#ffbf70", hardware_style="retro", knob_ridges=True, show_label=False)
    elif widget_type == "cockpit_panel":
        style.update(fill="#363f47", hardware_style="retro", panel_screws=True, panel_screw_style="raised", show_label=False,
                     corner_radius=8.0)
    elif widget_type == "toggle":
        style.update(
            {
                "fill": "#1a2230",
                "fill_on": "#ff6b35",
                "border": "#3a4a62",
                "border_on": "#ffcc66",
                "border_width": 2.0,
                # Large radius clamps to half the short side → pill like other rounded widgets.
                "corner_radius": 100.0,
                "indicator": "#e8eaed",
                "indicator_shape": "circle",
                "orientation": "horizontal",
                "show_label": False,
            }
        )
    elif widget_type == "hat":
        style.update({"indicator_size": 12.0, "show_label": False, "show_axis_labels": True, "hat_positions": 4})
    elif widget_type == "switch_4way":
        style.update(
            {
                "switch_appearance": "arrows",
                "fill": "#1a2230",
                "fill_on": "#ff6b35",
                "border": "#3a4a62",
                "border_on": "#ffcc66",
                "border_width": 2.0,
                "indicator": "#2a3548",
                "indicator_size": 28.0,
                "show_label": False,
                "show_axis_labels": False,
                "axis_label_n": "N",
                "axis_label_s": "S",
                "axis_label_e": "E",
                "axis_label_w": "W",
                "track": "#0b1220",
                "crosshair": "#5a6a84",
            }
        )
    elif widget_type == "switch_2way":
        style.update(
            {
                "switch_appearance": "arrows",
                "fill": "#1a2230",
                "fill_on": "#ff6b35",
                "border": "#3a4a62",
                "border_on": "#ffcc66",
                "border_width": 2.0,
                "indicator": "#2a3548",
                "indicator_size": 28.0,
                "orientation": "vertical",
                "show_label": False,
                "show_axis_labels": False,
                "axis_label_n": "N",
                "axis_label_s": "S",
                "axis_label_e": "E",
                "axis_label_w": "W",
                "track": "#0b1220",
                "crosshair": "#5a6a84",
            }
        )
    elif widget_type == "switch_3way":
        style.update(
            {
                "fill": "#1a2230",
                "fill_on": "#ff6b35",
                "border": "#3a4a62",
                "border_on": "#ffcc66",
                "orientation": "vertical",
                "indicator_size": 10.0,
                "show_label": False,
                "show_axis_labels": True,
                "axis_label_n": "+",
                "axis_label_s": "−",
                "axis_label_e": "−",
                "axis_label_w": "+",
            }
        )
    elif widget_type == "label":
        style.update(
            {
                "fill": "#00000000",
                "border": "#ff2a2a",
                "border_width": 0.0,
                "border_enabled": False,
                "corner_radius": 4.0,
                "font_size": 13,
                "show_label": True,
            }
        )
    elif widget_type == "backlit_label":
        style.update(fill="#111820", fill_on=LED_COLOR_PRESETS["Amber"], backlight_style="face",
                     backlight_default=True, font_size=13)
    elif widget_type == "segment_display":
        style.update(fill="#09100f", fill_on=LED_COLOR_PRESETS["Green"], segment_layout="14",
                     segment_count=6, segment_decimals=-1, segment_min_digits=1, segment_power_default=True)
    elif widget_type == "sys_stats":
        style.update(
            {
                "fill": "#121826",
                "border": "#2c3a52",
                "border_width": 2.0,
                "corner_radius": 8.0,
                "font_size": 22,
                "caption_font_size": 9,
                "show_label": False,
                "show_caption": True,
                "stat": "time",
                "time_format": "24h",
                "temp_unit": "C",
                "orientation": "vertical",
            }
        )
    elif widget_type == "stopwatch":
        style.update(
            {
                "fill": "#121826",
                "border": "#2c3a52",
                "border_width": 2.0,
                "corner_radius": 8.0,
                "font_size": 22,
                "caption_font_size": 11,
                "show_label": False,
                "stopwatch_face": "digital",
                "stopwatch_format": "mmss",
                "needle_hour_color": "#f4efe4",
                "needle_hour_width": 5.0,
                "needle_hour_arrow": True,
                "needle_minute_color": "#f4efe4",
                "needle_minute_width": 3.5,
                "needle_minute_arrow": True,
                "needle_second_color": "#ff5a3c",
                "needle_second_width": 2.0,
                "needle_second_arrow": False,
            }
        )
    elif widget_type == "input_display":
        style.update(
            {
                "fill": "#1a1d22",
                "fill_on": "#4ec8ff",
                "border": "#e8eef8",
                "border_on": "#4ec8ff",
                "border_width": 2.0,
                "corner_radius": 6.0,
                "font_size": 11,
                "show_label": False,
                "show_keyboard": True,
                "show_mouse": True,
                "mouse_graphic": "silhouette",
                "input_preset": "wasd_mouse",
            }
        )
    elif widget_type in ("shape", "panel"):
        style.update(
            {
                "fill": "#101820",
                "border": "#1e2a3a",
                "border_width": 2.0,
                "corner_radius": 18.0,
                "opacity": 0.92,
                "show_label": False,
                "shape_kind": "rectangle",
                "shape_closed": True,
            }
        )
    elif widget_type in ("image", "svg"):
        style.update(
            {
                "fill": "#00000000",
                "border": "#1e2a3a",
                "border_width": 0.0,
                "border_enabled": False,
                "opacity": 1.0,
                "show_label": False,
                "image_path": "",
                "image_keep_aspect": True,
            }
        )
    elif widget_type == "application":
        style.update(
            {
                "fill": "#0a0c10",
                "border": "#2c3a52",
                "border_width": 2.0,
                "corner_radius": 6.0,
                "opacity": 1.0,
                "show_label": False,
                "window_title": "",
                "window_exe": "",
                "launch_path": "",
                "launch_args": "",
                "image_keep_aspect": True,
            }
        )
    elif widget_type == "ocr":
        style.update(
            {
                "fill": "#00000000",
                "border": "#3a6ea5",
                "border_on": "#6ecf8e",
                "border_width": 2.0,
                "border_width_on": 2.0,
                "border_style": "dashed",
                "border_style_on": "dashed",
                "border_dash_size": 8.0,
                "border_dash_size_on": 8.0,
                "border_dash_spacing": 4.0,
                "border_dash_spacing_on": 4.0,
                "border_dash_amount": 0,
                "border_dash_amount_on": 0,
                "border_enabled": True,
                "border_enabled_on": True,
                "corner_radius": 6.0,
                "opacity": 1.0,
                "show_label": True,
                "font_size": 12,
                "ocr_region": "widget",
                "ocr_confidence": 0.70,
                "ocr_engine": "auto",
                "ocr_interval_ms": 400,
                "ocr_miss_tolerance": 3,
                "ocr_arm_mode": "toggle",
                "ocr_arm_pulses": 5,
                "ocr_arm_pulse_spacing_ms": 500,
            }
        )
    elif widget_type == "remote_view":
        style.update(
            {
                "fill": "#0a0c10",
                "border": "#2c3a52",
                "border_width": 2.0,
                "corner_radius": 6.0,
                "opacity": 1.0,
                "show_label": False,
                "remote_client_id": 0,
                "image_keep_aspect": True,
            }
        )
    elif widget_type == "streamdeck":
        style.update(
            {
                "fill": "#1a1d22",
                "border": "#3a414c",
                "border_width": 2.0,
                "corner_radius": 14.0,
                "opacity": 1.0,
                "show_label": False,
                "streamdeck_device_id": "",
                "streamdeck_follow_page": True,
                "streamdeck_page": 1,
                "show_bezel": True,
            }
        )
    elif widget_type == "browser":
        style.update(
            {
                "fill": "#121418",
                "border": "#3a414c",
                "border_width": 2.0,
                "corner_radius": 6.0,
                "opacity": 1.0,
                "show_label": False,
                "url": "",
                "browser": "default",
                "show_url_bar": True,
                "show_scrollbars": True,
            }
        )
    elif widget_type == "efb":
        from .efb_host import default_section_buttons

        style.update(
            {
                "fill": "#121418",
                "border": "#3a414c",
                "border_width": 2.0,
                "corner_radius": 6.0,
                "opacity": 1.0,
                "show_label": False,
                "efb_root": "",
                "system": "Stanton",
                "section_id": "sfd",
                "discord_url": "https://discord.com/invite/p6PVqSk",
                "favorites": [],
                "section_buttons": default_section_buttons(),
            }
        )
    if widget_type == "custom_gauge":
        from .gauges import default_gauge

        style["gauge"] = default_gauge()
    if widget_type == "custom_button":
        from .custom_button import default_custom_button

        style["button_design"] = default_custom_button()
    if widget_type in METER_POLL_WIDGET_TYPES:
        style["poll_interval_ms"] = METER_POLL_DEFAULT_MS
    return style


def _refresh_font_scale_base(item: dict[str, Any], style_updates: dict[str, Any] | None = None):
    """Remember the widget size that the current font size was chosen at."""
    style = item.get("style") or {}
    if not style.get("auto_scale_font"):
        return
    updates = style_updates or {}
    if "font_scale_base" in updates:
        return
    if not (
        "auto_scale_font" in updates
        or "font_size" in updates
        or "axis_label_font_size" in updates
        or "caption_font_size" in updates
        or not style.get("font_scale_base")
    ):
        return
    style["font_scale_base"] = min(max(1, int(item.get("w") or 1)), max(1, int(item.get("h") or 1)))


OVERLAY_CONFIG_KEY = "obs_overlay"
XY_WIDGET_TYPES = ("axis_stick_square", "axis_stick_circle", "axis_crosshair")
XYZ_WIDGET_TYPES = ("axis_xyz", "axis_polar", "axis_ternary", "axis_radar")
POLAR_WIDGET_TYPES = ("axis_polar",)
RADAR_WIDGET_TYPES = ("axis_radar",)
# On type convert, old style is merged onto the new defaults — these keys must stay
# the destination widget's identity so e.g. axes→polar does not keep show_sphere=False.
STYLE_IDENTITY_KEYS = {
    "axis_xyz": (
        "show_sphere",
        "show_vector",
        "show_vector_arrow",
        "show_projection",
        "show_sphere_equator",
        "show_bounds_box",
        "show_grid",
        "grid_divisions",
        "axis_length",
        "fill",
    ),
    "axis_polar": (
        "show_sphere",
        "show_vector",
        "show_vector_arrow",
        "show_projection",
        "show_sphere_equator",
        "show_bounds_box",
        "show_grid",
        "grid_divisions",
        "axis_length",
        "sphere",
        "sphere_border",
        "sphere_width",
        "fill",
    ),
    "axis_ternary": (
        "fill",
        "show_axis_arrows",
        "axis_width",
        "arrow_size",
        "show_sphere",
        "show_vector",
        "show_projection",
    ),
    "axis_radar": (
        "fill",
        "ring_count",
        "slew_left_deg",
        "slew_right_deg",
        "for_min_deg",
        "for_max_deg",
        "range_min",
        "range_max",
        "fov",
        "fov_fill",
        "show_fov_scan",
        "show_slew_limits",
        "show_center_line",
    ),
}


def merge_converted_style(widget_type: str, old_style: dict[str, Any] | None) -> dict[str, Any]:
    """Merge prior Look onto new defaults without stomping type-defining flags."""
    fresh = default_style(widget_type)
    merged = dict(fresh)
    if isinstance(old_style, dict):
        merged.update(old_style)
    for key in STYLE_IDENTITY_KEYS.get(widget_type, ()):
        if key in fresh:
            merged[key] = copy.deepcopy(fresh[key])
    return merged


NO_CORNER_RADIUS_TYPES = (
    "axis_radio",
    "axis_radial",
    "axis_dial",
    "axis_encoder",
    "axis_paddle",
    "axis_crosshair",
    "axis_stick_circle",
    "axis_ternary",
    "axis_radar",
)
SINGLE_AXIS_TYPES = (
    *TAPE_WIDGET_TYPES,
    "history",
    "axis_bar",
    "axis_radio",
    "axis_fader",
    "axis_radial",
    "axis_encoder",
    "axis_paddle",
    "axis_dial",
)
SERIES_WIDGET_TYPES = ("axis_graph", "axis_bars")
NO_BINDING_WIDGET_TYPES = (
    "custom_gauge",
    "custom_button",
    "cockpit_panel",
    "led",
    "label",
    "panel",
    "shape",
    "image",
    "svg",
    "application",
    "remote_view",
    "streamdeck",
    "browser",
    "efb",
    "axis_mouse",
    "axis_graph",
    "axis_bars",
    "sys_stats",
    "input_display",
)
NO_DEADZONE_WIDGET_TYPES = NO_BINDING_WIDGET_TYPES + (
    *TAPE_WIDGET_TYPES,
    "history",
    "stopwatch",
    "ocr",
    "toggle",
    "switch_4way",
    "switch_2way",
    "switch_3way",
    "push_button",
    "gps_button",
    "display_button",
    "rocker_2way",
    "rocker_3way",
)

SQUARE_BUTTON_TYPES = ("push_button", "display_button")
MOMENTARY_BUTTON_TYPES = (*SQUARE_BUTTON_TYPES, "gps_button")
BUTTON_WIDGET_TYPES = ("button", *MOMENTARY_BUTTON_TYPES)
STATUS_PUSH_BUTTON_TYPES = ("push_button", "gps_button")
ROCKER_WIDGET_TYPES = ("rocker_2way", "rocker_3way", "metal_rocker")
SELECTOR_KNOB_TYPES = ("selector_knob", "efis_range_knob")
LATCHED_SWITCH_TYPES = ("toggle", *SELECTOR_KNOB_TYPES, *ROCKER_WIDGET_TYPES)
AIRBUS_ROTARY_TYPES = ("fcu_speed_knob", "fcu_altitude_knob", "fcu_heading_knob", "efis_baro_knob")
ROTARY_WIDGET_TYPES = ("rotary_knob", "dual_shaft_knob", "thumbwheel", *AIRBUS_ROTARY_TYPES, *BOEING_ROTARY_TYPES)
SWITCH_WIDGET_TYPES = ("switch_4way", "switch_2way", "switch_3way", *ROTARY_WIDGET_TYPES, *LATCHED_SWITCH_TYPES)
SVG_CONTROL_TYPES = (*BUTTON_WIDGET_TYPES, *SWITCH_WIDGET_TYPES, "custom_button", "axis_paddle", "axis_encoder")
DEFAULT_SELECTOR_LABELS = ("1", "2", "3")
ROTARY_DETENT = 15
SWITCH_4WAY_POSITIONS = ("n", "e", "s", "w", "center")
SWITCH_2WAY_POSITIONS = ("a", "center", "b")
SWITCH_3WAY_POSITIONS = ("up", "center", "down")
SWITCH_TOGGLE_POSITIONS = ("off", "on")
ALTITUDE_STEP_POSITIONS = ("step_100", "step_1000")
BOEING_BANK_ANGLES = (10, 15, 20, 25, 30)
OUTER_ROTARY_SELECTORS = {
    "fcu_altitude_knob": ((ALTITUDE_STEP_POSITIONS[0], "100"), (ALTITUDE_STEP_POSITIONS[1], "1000")),
    "efis_baro_knob": (("unit_inhg", "inHg"), ("unit_hpa", "hPa")),
    "boeing_heading_knob": tuple((f"bank_{angle}", str(angle)) for angle in BOEING_BANK_ANGLES),
}
EFIS_RANGE_LABELS = ("10", "20", "40", "80", "160", "320")
ROTARY_DIRECTION_TITLES = (("ccw", "Counterclockwise"), ("cw", "Clockwise"))
FCU_ROTARY_BINDING_TITLES = (*ROTARY_DIRECTION_TITLES, ("push", "Push"), ("pull", "Pull"))
SWITCH_POSITION_TITLES = {
    "switch_4way": (("n", "North"), ("e", "East"), ("s", "South"), ("w", "West"), ("center", "Center")),
    "switch_2way": (("a", "North / Position 1"), ("center", "Center"), ("b", "South / Position 2")),
    "switch_3way": (("up", "Up"), ("center", "Center"), ("down", "Down")),
    "toggle": (("off", "Off / Position 1"), ("on", "On / Position 2")),
    "rocker_2way": (("off", "Position 1"), ("on", "Position 2")),
    "rocker_3way": (("up", "Position 1"), ("center", "Center"), ("down", "Position 2")),
    "metal_rocker": (("off", "Position 1"), ("on", "Position 2")),
    "rotary_knob": (("ccw", "Counterclockwise"), ("cw", "Clockwise"), ("push", "Push")),
    "dual_shaft_knob": (
        ("outer_ccw", "Outer counterclockwise"), ("outer_cw", "Outer clockwise"),
        ("inner_ccw", "Inner counterclockwise"), ("inner_cw", "Inner clockwise"), ("push", "Center push"),
    ),
    "thumbwheel": (("ccw", "Down or left"), ("cw", "Up or right"), ("push", "Center press")),
    "fcu_speed_knob": FCU_ROTARY_BINDING_TITLES,
    "fcu_heading_knob": FCU_ROTARY_BINDING_TITLES,
    "fcu_altitude_knob": (
        *FCU_ROTARY_BINDING_TITLES,
        (ALTITUDE_STEP_POSITIONS[0], "Select 100 ft"), (ALTITUDE_STEP_POSITIONS[1], "Select 1,000 ft"),
    ),
    "efis_baro_knob": (
        *FCU_ROTARY_BINDING_TITLES[:2], ("push", "Push / QNH or QFE"), ("pull", "Pull / STD"),
        ("unit_inhg", "Select inHg"), ("unit_hpa", "Select hPa"),
    ),
    "boeing_course_knob": ROTARY_DIRECTION_TITLES,
    "boeing_speed_knob": ROTARY_DIRECTION_TITLES,
    "boeing_heading_knob": (
        *ROTARY_DIRECTION_TITLES,
        *((position, f"Bank limit {angle}°") for position, angle in OUTER_ROTARY_SELECTORS["boeing_heading_knob"]),
    ),
    "boeing_altitude_knob": ROTARY_DIRECTION_TITLES,
    "boeing_vs_wheel": (("ccw", "Down / decrease"), ("cw", "Up / increase")),
}
_SWITCH_POSITION_ALIASES = {
    "a": "up",
    "b": "down",
    "up": "a",
    "down": "b",
    "n": "up",
    "s": "down",
    "off": "a",
    "on": "b",
}


def widget_uses_series(widget_type: str) -> bool:
    return widget_type in SERIES_WIDGET_TYPES


def widget_is_switch(widget_type: str | None) -> bool:
    return canonical_widget_type(widget_type or "") in SWITCH_WIDGET_TYPES


def selector_labels(style, widget_type=None):
    if widget_type == "efis_range_knob":
        return EFIS_RANGE_LABELS
    raw = (style or {}).get("selector_labels")
    if not isinstance(raw, (list, tuple)):
        return DEFAULT_SELECTOR_LABELS
    labels = tuple(text for entry in raw[:12] if (text := str(entry).strip()))
    return labels if len(labels) >= 2 else DEFAULT_SELECTOR_LABELS


def switch_positions(widget_type: str | dict | None) -> tuple[str, ...]:
    item = widget_type if isinstance(widget_type, dict) else {}
    if isinstance(widget_type, dict):
        widget_type = item.get("type")
    kind = canonical_widget_type(widget_type or "")
    if kind == "switch_4way":
        return SWITCH_4WAY_POSITIONS
    if kind == "switch_2way":
        return SWITCH_2WAY_POSITIONS
    if kind in ("switch_3way", "rocker_3way"):
        return SWITCH_3WAY_POSITIONS
    if kind in ("toggle", "rocker_2way", "metal_rocker"):
        return SWITCH_TOGGLE_POSITIONS
    if kind in ROTARY_WIDGET_TYPES:
        return tuple(position for position, _ in SWITCH_POSITION_TITLES[kind])
    if kind in SELECTOR_KNOB_TYPES:
        return tuple(f"position_{index}" for index in range(1, len(selector_labels(item.get("style"), kind)) + 1))
    return ()


def switch_rest_position(widget_type: str | None) -> str | None:
    kind = canonical_widget_type(widget_type or "")
    if kind in ("switch_4way", "switch_3way", "switch_2way", "rocker_3way"):
        return "center"
    return None


def switch_channel(position: str) -> str:
    return f"bindings.{position}"


def normalize_switch_appearance(value) -> str:
    raw = str(value or "").strip().casefold()
    if raw in ("arcs", "arc"):
        return "arcs"
    if raw in ("bars", "bar", "slots", "slot", "toggle"):
        return "bars"
    return "arrows"


def normalize_paddle_direction(value) -> str:
    raw = str(value or "").strip().casefold()
    if raw in ("ccw", "counterclockwise", "counter-clockwise", "anticlockwise"):
        return "ccw"
    return "cw"


def switch_2way_cardinal_slots(item: dict[str, Any] | None) -> tuple[str, str]:
    """Visual cardinal slots for a 2-way: vertical N/S, horizontal W/E."""
    vertical = ((item or {}).get("style") or {}).get("orientation") or "vertical"
    if str(vertical).casefold() == "horizontal":
        return ("w", "e")
    return ("n", "s")


def switch_2way_value_to_cardinal(item: dict[str, Any] | None, value: str) -> str:
    first, second = switch_2way_cardinal_slots(item)
    if value == "a":
        return first
    if value == "b":
        return second
    return ""


def switch_2way_cardinal_to_value(item: dict[str, Any] | None, cardinal: str) -> str:
    first, second = switch_2way_cardinal_slots(item)
    if cardinal == first:
        return "a"
    if cardinal == second:
        return "b"
    return ""


def switch_binding(item: dict[str, Any] | None, position: str) -> dict[str, Any]:
    bindings = (item or {}).get("bindings")
    if isinstance(bindings, dict) and isinstance(bindings.get(position), dict):
        return bindings[position]
    return default_toggle_binding()


def default_switch_bindings(widget_type: str | dict | None) -> dict[str, Any]:
    return {position: default_toggle_binding() for position in switch_positions(widget_type)}


def normalize_switch_bindings(widget_type: str | dict | None, raw=None) -> dict[str, Any]:
    result = default_switch_bindings(widget_type)
    if isinstance(raw, dict):
        src = raw.get("bindings") if isinstance(raw.get("bindings"), dict) else raw
    else:
        src = {}
    if not isinstance(src, dict):
        src = {}
    for position in result:
        if position in src:
            result[position] = normalize_toggle_binding(src.get(position))
            continue
        alias = _SWITCH_POSITION_ALIASES.get(position)
        if alias and alias in src:
            result[position] = normalize_toggle_binding(src.get(alias))
    return result


def widget_binding_kind(widget_type: str) -> str:
    if widget_type == "segment_display":
        return "segment_display"
    if widget_type in XYZ_WIDGET_TYPES:
        return "xyz"
    if widget_type in XY_WIDGET_TYPES:
        return "xy"
    if widget_type in (*BUTTON_WIDGET_TYPES, "backlit_label", "stopwatch", "ocr"):
        return "button"
    if widget_type in SWITCH_WIDGET_TYPES:
        return "switch"
    if widget_type == "hat":
        return "hat"
    if widget_type in NO_BINDING_WIDGET_TYPES:
        return "none"
    if widget_type in SINGLE_AXIS_TYPES or str(widget_type).startswith("axis"):
        return "axis"
    return "none"


def serialize_overlay_key(key) -> dict[str, Any]:
    """JSON-safe keyboard/mouse key for overlay bindings."""
    try:
        scan_code = int(getattr(key, "scan_code", 0) or 0)
    except TypeError, ValueError:
        scan_code = 0
    return {
        "scan_code": scan_code,
        "is_extended": bool(getattr(key, "is_extended", False)),
        "is_mouse": bool(getattr(key, "is_mouse", False) or scan_code >= 0x1000),
        "name": str(getattr(key, "name", None) or ""),
    }


def deserialize_overlay_key(raw) -> Any:
    """Rebuild a GEX Key from overlay JSON (or pass a Key through)."""
    from gremlin.keyboard import Key, key_from_code

    if isinstance(raw, Key):
        return raw
    if isinstance(raw, (list, tuple)) and len(raw) >= 2:
        try:
            return key_from_code(int(raw[0]), bool(raw[1]))
        except Exception:
            return None
    if not isinstance(raw, dict):
        return None
    try:
        scan_code = int(raw.get("scan_code") or 0)
    except TypeError, ValueError:
        scan_code = 0
    is_mouse = bool(raw.get("is_mouse") or scan_code >= 0x1000)
    try:
        if is_mouse:
            return Key(scan_code=scan_code, is_mouse=True)
        return key_from_code(scan_code, bool(raw.get("is_extended")))
    except Exception:
        return None


def normalize_overlay_keys(raw) -> list[dict[str, Any]]:
    keys = []
    seen: set[tuple] = set()
    for item in raw or []:
        key = deserialize_overlay_key(item)
        if key is None:
            continue
        try:
            ident = (int(key.scan_code), bool(key.is_extended), bool(getattr(key, "is_mouse", False)))
        except Exception:
            continue
        if ident in seen:
            continue
        seen.add(ident)
        keys.append(serialize_overlay_key(key))
    return keys


MESSAGE_INPUT_SOURCES = ("telemetry", "osc")
VALUE_INPUT_SOURCES = (*MESSAGE_INPUT_SOURCES, "custom")
MESSAGE_INPUT_FIELDS = (
    "telemetry_address", "telemetry_argument", "telemetry_match",
    "osc_address", "osc_argument", "osc_match", "signal_min", "signal_max",
)


def default_binding(axis_id: int = 0) -> dict[str, Any]:
    """Empty binding by default — no device or input until the user assigns one."""
    return {
        "source": "physical",
        "device_guid": "",
        "device_name": "",
        "vjoy_id": 0,
        "input_type": "axis",
        "input_id": int(axis_id),
        "state_name": "",
        "state_id": "",
        "mode_name": "",
        "mode_id": "",
        "invert": False,
        "keys": [],
    }


GRAPH_SERIES_COLORS = (
    "#e41a1c",
    "#377eb8",
    "#4daf4a",
    "#984ea3",
    "#ff7f00",
    "#c9b037",
    "#9cad1c",
    "#2cb2f5",
)


def default_graph_series(index: int = 0) -> dict[str, Any]:
    color = GRAPH_SERIES_COLORS[int(index) % len(GRAPH_SERIES_COLORS)]
    return {
        "id": _new_id(),
        "source": "physical",
        "device_guid": "",
        "device_name": "",
        "vjoy_id": 0,
        "input_id": 0,
        "invert": False,
        "color": color,
        "label": "",
        "range_mode": "auto",
    }


def normalize_overlay_device_source(source, device_guid=None) -> str:
    source = str(source or "physical").casefold()
    if source == "virtual" or (
        source == "physical" and device_guid and gremlin.util.compare_guid(device_guid, gremlin.shared_state.loopback_tab_guid)
    ):
        return "vjoy"  # Keep the serialized token compatible with older overlay packages.
    return source


def normalize_graph_series(raw) -> list[dict[str, Any]]:
    series: list[dict[str, Any]] = []
    seen: set[str] = set()
    for index, item in enumerate(raw or []):
        if not isinstance(item, dict):
            continue
        entry = default_graph_series(index)
        entry.update({key: item[key] for key in entry.keys() if key in item})
        entry.update({key: item[key] for key in MESSAGE_INPUT_FIELDS if key in item})
        entry["custom_name"] = str(item.get("custom_name") or "").strip()
        if isinstance(item.get("disabled_binding"), dict):
            entry["disabled_binding"] = item["disabled_binding"]
        source = normalize_overlay_device_source(entry.get("source"), entry.get("device_guid"))
        entry["source"] = source if source in ("physical", "vjoy", *VALUE_INPUT_SOURCES) else "physical"
        entry["device_guid"] = str(entry.get("device_guid") or "")
        entry["device_name"] = str(entry.get("device_name") or "")
        entry["label"] = str(entry.get("label") or "")
        color = str(entry.get("color") or "").strip() or GRAPH_SERIES_COLORS[index % len(GRAPH_SERIES_COLORS)]
        entry["color"] = color
        try:
            entry["vjoy_id"] = int(entry.get("vjoy_id") or 0)
        except TypeError, ValueError:
            entry["vjoy_id"] = 0
        try:
            entry["input_id"] = int(entry.get("input_id") or 0)
        except TypeError, ValueError:
            entry["input_id"] = 0
        entry["invert"] = bool(entry.get("invert"))
        entry["range_mode"] = normalize_series_range_mode(entry.get("range_mode") or entry.get("centered"))
        cid = str(entry.get("id") or "")
        if not cid or cid in seen:
            entry["id"] = _new_id()
        seen.add(entry["id"])
        series.append(entry)
    return series


def default_stat_entry(index: int = 0, stat: str = "time") -> dict[str, Any]:
    from .sys_stats import normalize_stat

    color = "#f4efe4" if int(index) == 0 else GRAPH_SERIES_COLORS[int(index) % len(GRAPH_SERIES_COLORS)]
    return {
        "id": _new_id(),
        "stat": normalize_stat(stat),
        "color": color,
        "label": "",
        "step": 1,
        "value": 0,
        "binding": default_toggle_binding(),
        "binding_y": default_toggle_binding(),
        "binding_z": default_toggle_binding(),
    }


def normalize_stat_series(raw, fallback_stat: str = "time") -> list[dict[str, Any]]:
    from .sys_stats import normalize_stat

    series: list[dict[str, Any]] = []
    seen: set[str] = set()
    for index, item in enumerate(raw or []):
        if not isinstance(item, dict):
            continue
        entry = default_stat_entry(index, item.get("stat") or fallback_stat)
        entry.update({key: item[key] for key in entry.keys() if key in item})
        entry["stat"] = normalize_stat(entry.get("stat"))
        entry["label"] = str(entry.get("label") or "")
        if entry["stat"] == "custom":
            entry["custom_name"] = str(item.get("custom_name") or "").strip()
        if entry["stat"] == "telemetry" or "telemetry_address" in item:
            entry["telemetry_address"] = str(item.get("telemetry_address") or "").strip()
            try:
                entry["telemetry_argument"] = max(0, min(256, int(item.get("telemetry_argument") or 0)))
            except TypeError, ValueError:
                entry["telemetry_argument"] = 0
        color = str(entry.get("color") or "").strip() or GRAPH_SERIES_COLORS[index % len(GRAPH_SERIES_COLORS)]
        entry["color"] = color
        try:
            entry["step"] = max(1, int(entry.get("step") or 1))
        except TypeError, ValueError:
            entry["step"] = 1
        try:
            entry["value"] = int(entry.get("value") or 0)
        except TypeError, ValueError:
            entry["value"] = 0
        entry["binding"] = normalize_toggle_binding(entry.get("binding"))
        entry["binding_y"] = normalize_toggle_binding(entry.get("binding_y"))
        entry["binding_z"] = normalize_toggle_binding(entry.get("binding_z"))
        cid = str(entry.get("id") or "")
        if not cid or cid in seen:
            entry["id"] = _new_id()
        seen.add(entry["id"])
        series.append(entry)
    if not series:
        series.append(default_stat_entry(0, fallback_stat))
    return series


SERIES_RANGE_MODES = ("auto", "centered", "unipolar")
_UNIPOLAR_NAME_HINTS = (
    "throttle",
    "slider",
    "brake",
    "accelerator",
    "pedal",
    "collective",
    "s1",
    "s2",
)


def normalize_series_range_mode(value) -> str:
    raw = str(value or "auto").casefold().strip()
    if raw in ("centered", "bipolar", "yes", "true", "1"):
        return "centered"
    if raw in ("unipolar", "no", "false", "0"):
        return "unipolar"
    return "auto"


def series_is_centered(series: dict[str, Any] | None) -> bool:
    """True when this axis should plot −100..+100 instead of 0..100."""
    series = series or {}
    mode = normalize_series_range_mode(series.get("range_mode") or series.get("centered"))
    if mode == "centered":
        return True
    if mode == "unipolar":
        return False
    try:
        input_id = int(series.get("input_id") or 0)
    except TypeError, ValueError:
        input_id = 0
    names: list[str] = []
    try:
        import gremlin.joystick_handling

        names.append(gremlin.joystick_handling.get_axis_name(input_id) or "")
        guid = series.get("device_guid")
        if guid:
            device = gremlin.joystick_handling.getDevice(guid, show_error=False)
            getter = getattr(device, "get_axis_name", None) if device is not None else None
            if callable(getter):
                names.append(str(getter(input_id) or ""))
    except Exception:
        pass
    blob = " ".join(names).casefold()
    if any(hint in blob for hint in _UNIPOLAR_NAME_HINTS):
        return False
    if input_id in (7, 8):
        return False
    return True


def axis_display_percent(raw_value: float, centered: bool) -> float:
    """Map a GEX axis (−1..+1) to percent for bar-graph display."""
    try:
        value = max(-1.0, min(1.0, float(raw_value)))
    except TypeError, ValueError:
        value = 0.0
    if centered:
        return value * 100.0
    return (value + 1.0) * 50.0


def bars_value_range(item: dict[str, Any] | None) -> tuple[float, float]:
    """Min/max percent for a bar-graph widget, auto or custom."""
    style = (item or {}).get("style") or {}
    auto = bool(style.get("range_auto", True))
    if auto:
        series = (item or {}).get("series") or []
        bipolar = False
        any_axis = False
        for entry in series:
            if not isinstance(entry, dict):
                continue
            try:
                if int(entry.get("input_id") or 0) <= 0:
                    continue
            except TypeError, ValueError:
                continue
            any_axis = True
            if series_is_centered(entry):
                bipolar = True
                break
        if not any_axis:
            return (0.0, 100.0)
        return (-100.0, 100.0) if bipolar else (0.0, 100.0)
    try:
        lo = float(style.get("value_min") if style.get("value_min") is not None else 0.0)
    except TypeError, ValueError:
        lo = 0.0
    try:
        hi = float(style.get("value_max") if style.get("value_max") is not None else 100.0)
    except TypeError, ValueError:
        hi = 100.0
    if hi <= lo:
        hi = lo + 0.001
    return lo, hi


WIDGET_STATE_BINDINGS = ("enabled_binding", "visibility_binding", "flash_binding")


def default_toggle_binding() -> dict[str, Any]:
    binding = default_binding()
    binding["input_type"] = "button"
    binding["input_id"] = 0
    return binding


def normalize_toggle_binding(raw) -> dict[str, Any]:
    binding = default_toggle_binding()
    if isinstance(raw, dict):
        binding.update(raw)
    kind = str(binding.get("input_type") or "button").casefold()
    source = normalize_overlay_device_source(binding.get("source"), binding.get("device_guid"))
    binding["source"] = source
    if source in ("keyboard", "keyboard/mouse", "mouse"):
        binding["source"] = "keyboard"
        binding["input_type"] = "keyboard"
    else:
        binding["input_type"] = kind if kind in ("axis", "button", "hat", "state", "mode", "keyboard") else "button"
    try:
        binding["input_id"] = int(binding.get("input_id") or 0)
    except TypeError, ValueError:
        binding["input_id"] = 0
    binding["invert"] = bool(binding.get("invert"))
    binding["keys"] = normalize_overlay_keys(binding.get("keys"))
    if source == "condition":
        binding["condition_rule"] = normalize_visibility(binding.get("condition_rule"))
    return binding


def normalize_led_inputs(raw) -> dict[str, list[dict[str, Any]]]:
    if not isinstance(raw, dict):
        return {}
    result = {}
    for slot in ("shared", *LED_VARIANTS["triple"]):
        rows = raw.get(slot)
        if not isinstance(rows, list):
            continue
        result[slot] = []
        for row in rows:
            if not isinstance(row, dict):
                continue
            binding = normalize_toggle_binding(row)
            source = binding.get("source")
            binding["source"] = source if source in ("physical", "vjoy", "state", "condition", *VALUE_INPUT_SOURCES) else "physical"
            binding["input_type"] = "button"
            if source == "telemetry":
                binding["telemetry_address"] = str(row.get("telemetry_address") or "").strip()
                binding["telemetry_match"] = str(row.get("telemetry_match") or "").strip()
                try:
                    binding["telemetry_argument"] = max(1, min(256, int(row.get("telemetry_argument") or 1)))
                except TypeError, ValueError:
                    binding["telemetry_argument"] = 1
            result[slot].append(binding)
    return result


def default_runtime_bindings() -> dict[str, dict[str, Any]]:
    return {action: default_toggle_binding() for action in RUNTIME_BINDING_ACTIONS}


def normalize_runtime_bindings(raw) -> dict[str, dict[str, Any]]:
    result = default_runtime_bindings()
    if isinstance(raw, dict):
        for action in RUNTIME_BINDING_ACTIONS:
            if action in raw:
                result[action] = normalize_toggle_binding(raw.get(action))
    return result


def normalize_group_registry(raw) -> dict[str, dict[str, Any]]:
    """Map group_id -> {name}."""
    out: dict[str, dict[str, Any]] = {}
    if isinstance(raw, dict):
        for gid, meta in raw.items():
            key = str(gid or "").strip()
            if not key:
                continue
            if isinstance(meta, dict):
                name = str(meta.get("name") or "").strip()
            else:
                name = str(meta or "").strip()
            out[key] = {"name": name or "Group"}
    elif isinstance(raw, list):
        for entry in raw:
            if not isinstance(entry, dict):
                continue
            key = str(entry.get("id") or "").strip()
            if not key:
                continue
            out[key] = {"name": str(entry.get("name") or "").strip() or "Group"}
    return out


def normalize_anchor_key(value) -> str:
    key = str(value or "center").casefold().replace("-", "").replace(" ", "").replace("_", "")
    aliases = {
        "topleft": "tl",
        "topmiddle": "tm",
        "topcenter": "tm",
        "topright": "tr",
        "middleleft": "ml",
        "midleft": "ml",
        "middlecenter": "center",
        "midcenter": "center",
        "middleright": "mr",
        "midright": "mr",
        "bottomleft": "bl",
        "bottommiddle": "bm",
        "bottomcenter": "bm",
        "bottomright": "br",
        "c": "center",
    }
    key = aliases.get(key, key)
    return key if key in ANCHOR_KEYS else "center"


def _anchor_point_on_rect(x: float, y: float, w: float, h: float, anchor: str) -> tuple[float, float]:
    anchor = normalize_anchor_key(anchor)
    if anchor in ("tm", "center", "bm"):
        ax = x + w / 2.0
    elif anchor in ("tr", "mr", "br"):
        ax = x + w
    else:
        ax = x
    if anchor in ("ml", "center", "mr"):
        ay = y + h / 2.0
    elif anchor in ("bl", "bm", "br"):
        ay = y + h
    else:
        ay = y
    return ax, ay


def _clamp_rect_delta(x: float, y: float, w: float, h: float, dx: float, dy: float, rw: float, rh: float) -> tuple[int, int]:
    """Translate (x,y,w,h) by (dx,dy) then clamp fully inside (0,0,rw,rh)."""
    nx = x + dx
    ny = y + dy
    if w >= rw:
        nx = 0.0
    else:
        nx = max(0.0, min(rw - w, nx))
    if h >= rh:
        ny = 0.0
    else:
        ny = max(0.0, min(rh - h, ny))
    return int(round(nx - x)), int(round(ny - y))


AXIS_CONDITION_KINDS = ("physical_axis", "vjoy_axis")
AXIS_CONDITION_OPERATORS = (">", ">=", "<", "<=", "==", "!=")
VISIBILITY_KINDS = ("mode", "state", "physical", "vjoy", "keyboard", "variable", *AXIS_CONDITION_KINDS, *MESSAGE_INPUT_SOURCES)


def default_visibility() -> dict[str, Any]:
    return {"join": "all", "expression": "", "conditions": []}


def normalize_visibility_kind(kind) -> str:
    value = str(kind or "mode").casefold()
    if value in ("joystick", "button", "physical"):
        return "physical"
    if value in ("keyboard/mouse", "mouse"):
        return "keyboard"
    if value in ("variable", "var", "overlay_variable"):
        return "variable"
    if value in VISIBILITY_KINDS:
        return value
    return "mode"


def normalize_visibility_variable_test(value) -> str:
    """How a Variable visibility condition compares the overlay variable."""
    raw = str(value or "not_empty").casefold().replace("-", "_").replace(" ", "_")
    if raw in ("exact", "equals", "==", "match"):
        return "exact"
    if raw in ("contain", "contains", "in"):
        return "contain"
    if raw in ("value", "based_on_value"):
        return "exact"
    return "not_empty"


def normalize_axis_threshold(value) -> float:
    try:
        threshold = float(value)
    except (TypeError, ValueError, OverflowError):
        return 0.5
    return max(-1.0, min(1.0, threshold)) if math.isfinite(threshold) else 0.5


def default_visibility_condition(kind: str = "mode") -> dict[str, Any]:
    kind = normalize_visibility_kind(kind)
    condition = {
        "id": _new_id(),
        "letter": "",
        "kind": kind,
        "when": "on",
        "mode_name": "",
        "mode_id": "",
        "state_name": "",
        "state_id": "",
        "device_guid": "",
        "device_name": "",
        "vjoy_id": 0,
        "input_id": 0,
        "keys": [],
        "variable_name": "",
        "variable_id": "",
        "variable_test": "not_empty",
        "variable_value": "",
    }
    if kind in AXIS_CONDITION_KINDS:
        condition.update(axis_operator=">", axis_threshold=0.5)
    return condition


def normalize_visibility(raw) -> dict[str, Any]:
    vis = default_visibility()
    if not isinstance(raw, dict):
        return vis
    join = str(raw.get("join") or "all").casefold()
    vis["join"] = join if join in VISIBILITY_JOIN_OPERATIONS else "all"
    vis["expression"] = str(raw.get("expression") or "")
    seen: set[str] = set()
    conditions: list[dict[str, Any]] = []
    for cond in raw.get("conditions") or []:
        if not isinstance(cond, dict):
            continue
        item = default_visibility_condition(cond.get("kind"))
        item.update({key: cond[key] for key in item.keys() if key in cond})
        item.update({key: cond[key] for key in MESSAGE_INPUT_FIELDS if key in cond})
        kind = item["kind"]
        if kind in AXIS_CONDITION_KINDS:
            source = normalize_overlay_device_source(kind.removesuffix("_axis"), item.get("device_guid"))
            item["kind"] = f"{source}_axis"
            if item["axis_operator"] not in AXIS_CONDITION_OPERATORS:
                item["axis_operator"] = ">"
            item["axis_threshold"] = normalize_axis_threshold(item["axis_threshold"])
        else:
            item["kind"] = normalize_visibility_kind(normalize_overlay_device_source(kind, item.get("device_guid")))
        item["when"] = "off" if str(item.get("when") or "on").casefold() == "off" else "on"
        item["letter"] = str(item.get("letter") or "")
        item["mode_name"] = str(item.get("mode_name") or "")
        item["mode_id"] = str(item.get("mode_id") or "")
        item["state_name"] = str(item.get("state_name") or "")
        item["state_id"] = str(item.get("state_id") or "")
        item["device_guid"] = str(item.get("device_guid") or "")
        item["device_name"] = str(item.get("device_name") or "")
        try:
            item["vjoy_id"] = int(item.get("vjoy_id") or 0)
        except TypeError, ValueError:
            item["vjoy_id"] = 0
        try:
            item["input_id"] = int(item.get("input_id") or 0)
        except TypeError, ValueError:
            item["input_id"] = 0
        item["keys"] = normalize_overlay_keys(item.get("keys"))
        item["variable_name"] = overlay_variable_name(item.get("variable_name") or cond.get("variable_name"))
        item["variable_id"] = str(item.get("variable_id") or cond.get("variable_id") or "")
        test_raw = cond.get("variable_test")
        if test_raw is None:
            mode = str(cond.get("variable_mode") or cond.get("var_mode") or "").casefold()
            match = str(cond.get("variable_match") or cond.get("var_match") or "").casefold()
            if mode in ("value", "based_on_value") or match in ("exact", "contain", "contains"):
                test_raw = match if match in ("exact", "contain", "contains") else "exact"
            else:
                test_raw = "not_empty"
        item["variable_test"] = normalize_visibility_variable_test(test_raw)
        item["variable_value"] = str(
            item.get("variable_value") if item.get("variable_value") is not None else cond.get("variable_value") or cond.get("var_value") or ""
        )
        cid = str(item.get("id") or "")
        if not cid or cid in seen:
            item["id"] = _new_id()
        seen.add(item["id"])
        conditions.append(item)
    vis["conditions"] = assign_condition_letters(conditions)
    return vis


DEFAULT_WEB_BACKGROUND = "#121d26"


def default_canvas() -> dict[str, Any]:
    return {
        "width": 1280,
        "height": 720,
        "background_mode": "windowed",
        "custom_module_path": "",
        "chroma_color": "#00FF00",
        "image_path": "",
        "grid_size": 8,
        "snap_to_grid": True,
        "snap_to_widgets": True,
        "always_on_top": False,
        "frameless": False,
        "show_drag_bar": True,
        "show_on_profile_start": False,
        "interactive": False,
        "attach_to_window": False,
        "attach_window_title": "",
        "attach_window_exe": "",
        "toggle_binding": default_toggle_binding(),
        "runtime_bindings": default_runtime_bindings(),
        "monitor_index": 0,
        "monitor_name": "",
        "capture_width": 1280,
        "capture_height": 720,
        "guides": [],
        "web_keyboard_window_title": "",
        "web_keyboard_window_exe": "",
        "ws_fit_mode": "contain",
        "ws_device_preset": "custom",
    }


def strip_custom_module_paths(layout):
    """Keep a local script assignment out of shared layouts."""
    for page in [layout, *(layout.get("pages") or ())]:
        canvas = page.get("canvas") if isinstance(page, dict) else None
        if isinstance(canvas, dict):
            canvas.pop("custom_module_path", None)
    return layout


def default_page(name: str = "Overlay") -> dict[str, Any]:
    return {
        "id": _new_id(),
        "name": str(name).strip() or "Overlay",
        "visible": True,
        "window_x": None,
        "window_y": None,
        "canvas": default_canvas(),
        "widgets": [],
    }


DEFAULT_GUIDE_COLOR = "#c44cff"

# Ports reserved for other services. Overlay WebSocket uses HTTP port + 1.
WS_RESERVED_PORTS = frozenset({6012, 6013, 8000, 8001, 9020})


# Logical canvas size hints for tablet / phone browsing (id, label, width, height).
WS_DEVICE_PRESETS: tuple[tuple[str, str, int | None, int | None], ...] = (
    ("custom", "Custom (canvas size)", None, None),
    ("ipad_land", "iPad landscape", 1180, 820),
    ("ipad_port", "iPad portrait", 820, 1180),
    ("iphone_land", "iPhone landscape", 844, 390),
    ("iphone_port", "iPhone portrait", 390, 844),
    ("android_tab", "Android tablet", 1280, 800),
    ("android_phone", "Android phone", 412, 915),
)


def normalize_ws_fit_mode(value) -> str:
    mode = str(value or "contain").casefold().strip()
    if mode in ("cover", "stretch", "contain"):
        return mode
    if mode in ("auto", "auto-adjust", "fit"):
        return "contain"
    return "contain"


def normalize_ws_device_preset(value) -> str:
    raw = str(value or "custom").casefold().strip()
    known = {row[0] for row in WS_DEVICE_PRESETS}
    return raw if raw in known else "custom"


def ws_preset_size(preset_id: str) -> tuple[int, int] | None:
    pid = normalize_ws_device_preset(preset_id)
    for ident, _label, width, height in WS_DEVICE_PRESETS:
        if ident == pid and width and height:
            return int(width), int(height)
    return None


def normalize_guides(canvas: dict[str, Any] | None) -> list[dict[str, Any]]:
    canvas = canvas if isinstance(canvas, dict) else {}
    guides = []
    for raw in canvas.get("guides") or []:
        if not isinstance(raw, dict):
            continue
        axis = str(raw.get("axis") or "v").casefold()
        axis = "h" if axis.startswith("h") else "v"
        try:
            pos = float(raw.get("position") if raw.get("position") is not None else 0.5)
        except TypeError, ValueError:
            pos = 0.5
        if pos > 1.0:
            pos = pos / 100.0
        pos = max(0.0, min(1.0, pos))
        color = str(raw.get("color") or DEFAULT_GUIDE_COLOR)
        gid = str(raw.get("id") or "") or _new_id()
        guides.append({"id": gid, "axis": axis, "position": pos, "color": color})
    canvas["guides"] = guides
    return guides


def normalize_background_mode(value) -> str:
    mode = str(value or "windowed").casefold().replace("_", "-").replace(" ", "-")
    if mode in ("onscreen", "on-screen"):
        return "onscreen"
    if mode in ("web", "websocket", "web-socket", "ws"):
        return "websocket"
    # Legacy names: chroma / image → windowed capture window.
    return "windowed"


def is_onscreen_mode(canvas: dict[str, Any] | None) -> bool:
    return normalize_background_mode((canvas or {}).get("background_mode")) == "onscreen"


def is_websocket_mode(canvas: dict[str, Any] | None) -> bool:
    return normalize_background_mode((canvas or {}).get("background_mode")) == "websocket"


def normalize_ocr_region(value) -> str:
    raw = str(value or "widget").casefold()
    return "fullscreen" if raw in ("fullscreen", "full", "screen", "monitor") else "widget"


def normalize_ocr_engine(value) -> str:
    raw = str(value or "auto").casefold()
    if raw in ("rapid", "rapidocr", "onnx"):
        return "rapid"
    if raw in ("windows", "winocr", "winrt", "media"):
        return "windows"
    return "auto"


def normalize_ocr_confidence(value, default: float = 0.70) -> float:
    try:
        conf = float(value if value is not None else default)
    except TypeError, ValueError:
        conf = float(default)
    return round(max(0.10, min(1.0, conf)), 2)


def normalize_ocr_border_style(value) -> str:
    raw = str(value or "dashed").casefold()
    if raw in ("solid", "line", "continuous"):
        return "solid"
    if raw in ("dot", "dotted", "dots"):
        return "dotted"
    return "dashed"


def ocr_border_is_enabled(style: dict | None, *, armed: bool) -> bool:
    """Per-state border visibility for OCR widgets (defaults on)."""
    style = style or {}
    key = "border_enabled_on" if armed else "border_enabled"
    if key in style:
        return bool(style.get(key))
    return True


def normalize_ocr_arm_mode(value) -> str:
    """Normalize OCR arm mode.

    ``toggle`` / ``hold`` are continuous scanning (latch vs level).
    ``pulse`` runs one detection on arm edge; ``multi_pulse`` runs N spaced detections.
    """
    raw = str(value or "toggle").casefold().replace(" ", "_").replace("-", "_")
    if raw in (
        "hold",
        "while",
        "depressed",
        "while_depressed",
        "level",
        "press",
        "continuous_hold",
    ):
        return "hold"
    if raw in ("pulse", "single", "single_pulse", "once"):
        return "pulse"
    if raw in ("multi_pulse", "multiple", "pulses", "multi", "multipulse"):
        return "multi_pulse"
    return "toggle"


def normalize_ocr_arm_pulses(value, default: int = 5) -> int:
    """Number of detections for Multiple (pulses) arm mode."""
    try:
        n = int(value if value is not None else default)
    except TypeError, ValueError:
        n = int(default)
    return max(1, min(100, n))


def normalize_ocr_arm_pulse_spacing_ms(value, default: int = 500) -> int:
    """Milliseconds between Multiple (pulses) detections."""
    try:
        n = int(value if value is not None else default)
    except TypeError, ValueError:
        n = int(default)
    return max(50, min(10000, n))


def normalize_ocr_miss_tolerance(value, default: int = 3) -> int:
    """Consecutive non-matching scans before a held rule releases."""
    try:
        n = int(value if value is not None else default)
    except TypeError, ValueError:
        n = int(default)
    return max(1, min(20, n))


def normalize_ocr_match(value) -> str:
    raw = str(value or "contain").casefold()
    if raw in ("exact", "equals", "==", "full"):
        return "exact"
    if raw in ("any", "region", "capture", "handle"):
        return "any"
    return "contain"


def normalize_ocr_capture(value) -> str:
    raw = str(value or "").strip().casefold()
    if raw in ("region", "handle", "text", "any"):
        return raw
    return ""


def normalize_ocr_fire(value) -> str:
    """Legacy Edge/Hold — ignored at runtime (detection is always press-while-matched)."""
    raw = str(value or "edge").casefold()
    return "hold" if raw in ("hold", "level", "while", "latched") else "edge"


def split_ocr_texts(raw) -> list[str]:
    """Parse a texts list or semicolon/newline-separated string into unique needles.

    Semicolons separate values so a thousands comma (11,655) stays inside one value.
    """
    if isinstance(raw, (list, tuple)):
        parts = [str(p or "").strip() for p in raw]
    else:
        text = str(raw or "")
        parts = []
        for line in text.replace("\r", "\n").split("\n"):
            for chunk in line.split(";"):
                parts.append(chunk.strip())
    out: list[str] = []
    seen: set[str] = set()
    for part in parts:
        if not part:
            continue
        key = part.casefold()
        if key in seen:
            continue
        seen.add(key)
        out.append(part)
    return out


def normalize_ocr_base(raw) -> int | None:
    """Optional signature base for rock-count (count = signature // base)."""
    if raw is None or raw == "":
        return None
    try:
        value = int(raw)
    except TypeError, ValueError:
        return None
    return value if value > 0 else None


def default_ocr_rule(index: int = 0) -> dict[str, Any]:
    return {
        "id": _new_id(),
        "texts": [],
        "match": "contain",
        "capture": "",
        "base": None,
        "display_name": "",
        "mapping_xml": "",
        "name": f"Rule {int(index) + 1}",
    }


def normalize_ocr_rule(raw, index: int = 0) -> dict[str, Any]:
    base_rule = default_ocr_rule(index)
    if not isinstance(raw, dict):
        return base_rule
    rule_id = str(raw.get("id") or "").strip() or base_rule["id"]
    if "texts" in raw:
        texts = split_ocr_texts(raw.get("texts"))
    else:
        texts = split_ocr_texts(raw.get("text"))
    display_name = str(raw.get("display_name") or "").strip()
    name = str(raw.get("name") or "").strip()
    if not name:
        name = display_name or (texts[0][:24] if texts else base_rule["name"])
    if not display_name:
        display_name = name
    mapping_xml = str(raw.get("mapping_xml") or "")
    capture = normalize_ocr_capture(raw.get("capture"))
    match = normalize_ocr_match(raw.get("match"))
    if match == "any" and not capture:
        capture = "region"
    out = {
        "id": rule_id,
        "texts": texts,
        "match": match,
        "base": normalize_ocr_base(raw.get("base")),
        "display_name": display_name,
        "mapping_xml": mapping_xml,
        "name": name,
        "capture": capture,
        "text": "; ".join(texts),
        "fire": normalize_ocr_fire(raw.get("fire")),
        "binding": normalize_toggle_binding(raw.get("binding")) if raw.get("binding") else default_toggle_binding(),
    }
    for key in ("_runtime", "chart_url", "page_url", "chart_id", "image_widget", "pack_id"):
        if key in raw and raw.get(key) is not None:
            out[key] = raw.get(key)
    return out


def normalize_ocr_rules(raw) -> list[dict[str, Any]]:
    if not isinstance(raw, list):
        return []
    rules = []
    for index, entry in enumerate(raw):
        rules.append(normalize_ocr_rule(entry, index))
    return rules


def ocr_rule_input_id(widget_id: str, rule_id: str) -> str:
    """OverlayInputItem message_key for an OCR rule-as-button."""
    return f"{str(widget_id or '').strip()}:{str(rule_id or '').strip()}"


def detection_label_for_rule(rule: dict[str, Any], signature: int | None) -> str:
    """Build Quantainium ×2 style label when base is set; otherwise display_name/name."""
    display = str(rule.get("display_name") or rule.get("name") or "").strip() or "Match"
    base = normalize_ocr_base(rule.get("base"))
    if base and signature and signature % base == 0:
        count = signature // base
        if count >= 1:
            return f"{display} ×{count}"
    return display


def apply_ocr_style_fields(style: dict[str, Any]) -> None:
    """Clamp OCR capture settings stored on a widget style."""
    style["ocr_region"] = normalize_ocr_region(style.get("ocr_region"))
    style["ocr_engine"] = normalize_ocr_engine(style.get("ocr_engine"))
    style["ocr_arm_mode"] = normalize_ocr_arm_mode(style.get("ocr_arm_mode"))
    style["ocr_arm_pulses"] = normalize_ocr_arm_pulses(style.get("ocr_arm_pulses"))
    style["ocr_arm_pulse_spacing_ms"] = normalize_ocr_arm_pulse_spacing_ms(style.get("ocr_arm_pulse_spacing_ms"))
    style["ocr_confidence"] = normalize_ocr_confidence(style.get("ocr_confidence"))
    style["ocr_miss_tolerance"] = normalize_ocr_miss_tolerance(style.get("ocr_miss_tolerance"))
    try:
        style["ocr_interval_ms"] = max(100, min(5000, int(style.get("ocr_interval_ms") or 400)))
    except TypeError, ValueError:
        style["ocr_interval_ms"] = 400


def is_interactive_overlay(canvas: dict[str, Any] | None) -> bool:
    return bool((canvas or {}).get("interactive"))


def button_appearance_mode(item: dict[str, Any] | None) -> str:
    """How an overlay button's lit look is chosen: ``press`` (binding) or ``state``."""
    style = (item or {}).get("style") if isinstance(item, dict) else None
    raw = ""
    if isinstance(style, dict):
        raw = str(style.get("appearance_mode") or "").strip().casefold()
    if not raw and isinstance(item, dict):
        raw = str(item.get("appearance_mode") or "").strip().casefold()
    return "state" if raw == "state" else "press"


def push_button_indicator(item: dict[str, Any]) -> str | None:
    if item.get("type") in STATUS_PUSH_BUTTON_TYPES:
        indicator = (item.get("style") or {}).get("gps_indicator")
        if isinstance(indicator, str) and indicator in PUSH_BUTTON_INDICATOR_STYLES and indicator != "none":
            return indicator
    return None


ANNUNCIATOR_BUTTON_MODES = {
    "indicator": "Indicator only",
    "momentary": "Spring-loaded (momentary)",
    "toggle": "Toggle",
}


def annunciator_button_mode(item: dict[str, Any]) -> str | None:
    if push_button_indicator(item) != "annunciator":
        return None
    mode = item["style"].get("annunciator_button_mode")
    return mode if isinstance(mode, str) and mode in ANNUNCIATOR_BUTTON_MODES else None


def web_button_target(item: dict[str, Any]) -> str:
    if item.get("type") in BUTTON_WIDGET_TYPES and annunciator_button_mode(item) != "indicator":
        return str((item.get("style") or {}).get("web_target_page_id") or "")
    return ""


def button_appearance_state_name(item: dict[str, Any] | None) -> str:
    """GEX state name when button appearance follows a state (ON/OFF fills)."""
    style = (item or {}).get("style") if isinstance(item, dict) else None
    holder = style if isinstance(style, dict) else (item if isinstance(item, dict) else None)
    if not isinstance(holder, dict):
        return ""
    sid = str(holder.get("appearance_state_id") or "").strip()
    name = str(holder.get("appearance_state") or holder.get("appearance_state_name") or "").strip()
    if sid or name:
        try:
            from gremlin.ui import state_device

            sd = state_device.StateData()
            state = sd.getStateById(sid) if sid else None
            if state is None and name:
                state = sd.getState(name)
            if state is not None:
                holder["appearance_state"] = state.key
                holder["appearance_state_id"] = str(state.id)
                return state.key
        except Exception:
            pass
    return name


def canonical_widget_type(widget_type: str) -> str:
    if widget_type == "panel":
        return "shape"
    if widget_type == "axis_dial":
        return "axis_radial"
    return widget_type or "button"


def new_widget(widget_type: str, x: int = 40, y: int = 40) -> dict[str, Any]:
    preset_name = widget_type
    preset = WIDGET_PRESETS.get(widget_type)
    if preset:
        title, widget_type, size, style = preset
    widget_type = canonical_widget_type(widget_type)
    if widget_type not in WIDGET_TYPES:
        widget_type = "button"
    w, h = DEFAULT_SIZES[widget_type]
    item = {
        "id": _new_id(),
        "type": widget_type,
        "x": int(x),
        "y": int(y),
        "w": int(w),
        "h": int(h),
        "z": 0,
        "rotation": 0,
        "label": DEFAULT_LABELS.get(widget_type, ""),
        "name": "",
        "visible": True,
        "locked": False,
        "visibility": default_visibility(),
        **{key: default_toggle_binding() for key in WIDGET_STATE_BINDINGS},
        "group": "",
        "style": default_style(widget_type),
        "blink": default_blink(),
        "binding": default_binding(),
        "binding_y": default_binding(),
        "binding_z": default_binding(),
        "bindings": {},
        "containers": {},
        "points": [],
        "series": [],
        "keys": [],
        "stats": [],
        "ocr_rules": [],
    }
    if preset:
        item.update(name=title, w=size[0], h=size[1])
        item["style"].update(style)
        if preset_name in WEB_COMPONENTS:
            item["label"] = title
        elif widget_type == "gps_button" and item["style"].get("gps_indicator") == "annunciator":
            item["label"] = {
                "svg_master_caution": "MASTER\nCAUTION", "svg_master_warning": "MASTER\nWARNING",
                "svg_boeing_ap": "AP", "svg_airbus_ap": "AP 1", "svg_garmin_ap": "AP",
                "svg_round_button": "TEST", "svg_edge": "POWER", "svg_power": "POWER",
            }.get(preset_name, "STATUS")
            if preset_name == "svg_power":
                item["style"].update(image_path=os.path.join(os.path.dirname(__file__), "web", "power.svg"),
                                     show_label=False)
        elif widget_type == "custom_button":
            from .custom_button import normalize_custom_button

            item["style"]["button_design"] = normalize_custom_button(item["style"]["button_design"])
    if widget_uses_series(widget_type):
        item["series"] = [default_graph_series(0)]
    if widget_type == "sys_stats":
        item["stats"] = [default_stat_entry(0, (item["style"] or {}).get("stat") or "time")]
    if widget_type == "led":
        item["led_inputs"] = {}
    if widget_type == "input_display":
        from .input_display import DEFAULT_PRESET, default_widget_keys, preset_mouse_graphic

        item["keys"] = default_widget_keys()
        item["style"]["input_preset"] = DEFAULT_PRESET
        item["style"]["mouse_graphic"] = preset_mouse_graphic(DEFAULT_PRESET)
    if widget_type == "ocr":
        item["binding"] = default_toggle_binding()
        item["ocr_rules"] = [default_ocr_rule(0)]
        apply_ocr_style_fields(item["style"])
    if widget_type == "stopwatch":
        item["binding"] = default_toggle_binding()
        item["binding_y"] = default_toggle_binding()
    elif widget_type == "segment_display":
        item["binding_y"] = default_toggle_binding()
    elif widget_type in (*BUTTON_WIDGET_TYPES, "backlit_label"):
        item["binding"]["input_type"] = "button"
        if widget_type in STATUS_PUSH_BUTTON_TYPES:
            item["binding_y"] = default_toggle_binding()
    elif widget_type == "hat":
        item["binding"]["input_type"] = "hat"
    if widget_type in SWITCH_WIDGET_TYPES:
        item["bindings"] = default_switch_bindings(item)
    if widget_type == "shape":
        from .shapes import default_shape_points, normalize_shape_kind

        kind = normalize_shape_kind(item["style"].get("shape_kind"))
        item["points"] = default_shape_points(kind)
    return item


ANNUNCIATOR_GRID_LIMIT = 16
_SAMPLE_ANNUNCIATORS = (
    "OVER\nTEMP", "FUEL\nFILTER", "LOW\nVACUUM", "FUEL\nPRESSURE", "OIL\nPRESSURE",
    "GEN\nOUT", "LOW\nHYD OIL", "CHIP\nDETECT", "LOW\nFUEL", "AIR\nFILTER",
    "LOW\nHOPPER", "EMPTY\nHOPPER", "OVER\nTORQUE", "PITOT\nHEAT", "PROP IN\nBETA",
)


def annunciator_grid_items(rows, columns, x=40, y=40, *, backplate=True, sample=False):
    """Build ordinary overlay widgets in layer order, with one input per legend."""
    if not (1 <= rows <= ANNUNCIATOR_GRID_LIMIT and 1 <= columns <= ANNUNCIATOR_GRID_LIMIT):
        raise ValueError(f"Annunciator grid dimensions must be 1–{ANNUNCIATOR_GRID_LIMIT}.")
    width, height = COCKPIT_PRESETS["annunciator_button"][2]
    gap = 10
    grid_width = columns * (width + gap) - gap
    grid_height = rows * (height + gap) - gap
    items = []
    if backplate:
        margin_x, margin_y = 83, 49
        plate = new_widget("brushed_metal_panel", x, y)
        plate["w"] = grid_width + 2 * margin_x
        plate["h"] = grid_height + 2 * margin_y
        plate["style"]["panel_aperture"] = [
            margin_x / plate["w"], margin_y / plate["h"], grid_width / plate["w"], grid_height / plate["h"],
        ]
        items.append(plate)
        x, y = x + margin_x, y + margin_y
    for index in range(rows * columns):
        row, column = divmod(index, columns)
        lamp = new_widget("annunciator_button", x + column * (width + gap), y + row * (height + gap))
        if sample and (rows, columns) == (3, 5):
            lamp["label"] = _SAMPLE_ANNUNCIATORS[index]
            if index in (2, 6, 9, 10, 11, 13):
                lamp["style"]["gps_indicator_color"] = "#ffb316"
        else:
            lamp["label"] = f"STATUS {index + 1}"
        items.append(lamp)
    return items


def profile_xml_path(profile=None) -> str | None:
    profile = profile or gremlin.shared_state.current_profile
    if profile is None:
        return None
    return getattr(profile, "profile_file", None) or getattr(profile, "_profile_fname", None)


def profile_display_name(profile=None) -> str:
    profile = profile or gremlin.shared_state.current_profile
    if profile is None:
        return "No profile"
    name = getattr(profile, "name", None) or getattr(profile, "_profile_name", None)
    if name:
        return str(name)
    path = profile_xml_path(profile)
    if path:
        return os.path.splitext(os.path.basename(path))[0]
    return "Unsaved profile"


def overlay_path_for_profile(profile=None) -> str | None:
    """Suggested filename for Export overlay (not stored automatically)."""
    fname = profile_xml_path(profile)
    if not fname:
        return None
    return gremlin.util.swap_ext(fname, "overlay.json")


def profile_json_path(profile=None, dest_xml: str | None = None) -> str | None:
    fname = dest_xml or profile_xml_path(profile)
    if not fname:
        return None
    return gremlin.util.swap_ext(fname, "json")


def _same_profile_path(left: str | None, right: str | None) -> bool:
    if not left or not right:
        return False
    try:
        return os.path.normcase(os.path.abspath(left)) == os.path.normcase(os.path.abspath(right))
    except Exception:
        return str(left).casefold() == str(right).casefold()


def _overlay_payload_has_content(data: dict[str, Any] | None) -> bool:
    if not isinstance(data, dict):
        return False
    pages = data.get("pages")
    if isinstance(pages, list):
        for page in pages:
            if isinstance(page, dict) and page.get("widgets"):
                return True
    return bool(data.get("widgets"))


class OverlayScene(QtCore.QObject):
    """Versioned overlay layout: pages of canvas + widgets. canvas/widgets alias the active page."""

    changed = Signal()
    module_widgets_changed = Signal(object)
    # Position/size/rotation only — views should repaint; do not rebuild panels/trees.
    geometry_changed = Signal()
    selection_changed = Signal()
    # page_id, x, y — OverlayManager moves the live windowed OverlayWindow.
    page_window_move_requested = Signal(str, int, int)
    control_target_changed = Signal()
    control_highlight_changed = Signal()
    mouse_reposition_changed = Signal()

    def __init__(self, parent=None, *, bind_events=True):
        super().__init__(parent)
        self.custom_modules = None
        self.pages: list[dict[str, Any]] = []
        self.variables: list[dict[str, Any]] = []
        self._variable_reset_at: dict[str, float] = {}
        self.active_page_id: str | None = None
        self.canvas: dict[str, Any] = {}
        self.widgets: list[dict[str, Any]] = []
        self.selected_ids: list[str] = []
        self.groups: dict[str, dict[str, Any]] = {}
        self.control_target: dict[str, Any] = {"kind": "page", "id": None}
        self._last_anchor: str = "center"
        # Designed layout snapshot for runtime "Reset" (page_id -> geometry dict).
        self._layout_baseline: dict[str, dict[str, Any]] = {}
        # Live overlay cyan target outline (control panel interaction only).
        self._control_highlight = False
        # Runtime-only: drag control target on the live overlay (suspends interactive touch).
        self._mouse_reposition = False
        # Designer Show overlay: paint every visible widget, ignoring mode/state conditions.
        self._preview_show_all = False
        # Runtime eye override: widget id -> (forced visible, rule-input signature).
        # Not saved. Dropped when that rule's button, state, mode, or variable changes.
        self._visibility_overrides: dict[Any, tuple[bool, tuple]] = {}
        self._enabled_overrides: dict[str, bool] = {}
        # Persist: open Overlay control panel automatically when the profile starts.
        self.show_control_panel_on_profile_start = False
        self._widget_clipboard: list[dict[str, Any]] = []
        self._undo: list[str] = []
        self._redo: list[str] = []
        self._suspend = 0
        self._path: str | None = None
        self._profile_key: str | None = None
        self._dirty = False
        self._save_later_pending = False
        self._sorted_cache: list[dict[str, Any]] | None = None
        self._identity_hooks = False
        # True while the designer is mid move/resize/rotate — inspectors skip live churn.
        self.geometry_gesture = False
        # Transient alignment lines while snapping to other widgets (cleared on release).
        self.active_snap_lines: list[tuple[str, float]] = []
        self._geometry_pending = False
        self._geometry_timer = QtCore.QTimer(self)
        self._geometry_timer.setSingleShot(True)
        self._geometry_timer.setInterval(16)
        self._geometry_timer.timeout.connect(self._flush_geometry)
        self._reset_default_pages(emit=False)
        self._ensure_control_target()

        if bind_events:
            self._bind_identity_hooks()
            # Overlay layout is persisted on profile save.
            el = gremlin.event_handler.EventListener()
            el.update_sidecar.connect(self._handle_save_sidecar)

    def _handle_save_sidecar(self):
        """Sidecar flush is profile-save only — keep overlay edits in memory."""
        return

    def _bind_identity_hooks(self):
        """Keep overlay state/mode names in sync with GEX unique IDs."""
        if self._identity_hooks:
            return
        try:
            from gremlin.ui import state_device

            sd = state_device.StateData()
            sd.key_changed.connect(self._on_identity_changed)
            sd.crud.connect(self._on_identity_changed)
        except Exception:
            pass
        try:
            import gremlin.event_handler

            el = gremlin.event_handler.EventListener()
            el.mode_name_changed.connect(self._on_identity_changed)
        except Exception:
            pass
        self._identity_hooks = True

    def _on_identity_changed(self, *args):
        if getattr(gremlin.shared_state, "profile_loading", False):
            return
        # Must rewrite cached names while StateData still has the old key
        # (update_key deletes it after this signal returns).
        if gremlin.util.is_ui_thread():
            self.sync_identity_refs(emit=False)
            return
        gremlin.util.InvokeUiMethod(self._on_identity_changed_ui)

    def _on_identity_changed_ui(self):
        self.sync_identity_refs(emit=False)

    def sync_identity_refs(self, emit: bool = False) -> bool:
        """Rewrite cached state/mode names from unique IDs. Returns True if anything changed."""
        from .bindings import sync_scene_identity_refs

        changed = sync_scene_identity_refs(self)
        if changed:
            self._dirty = True
            if emit:
                self._emit()
        return changed

    def _reset_default_pages(self, emit: bool = True):
        self.clear_enabled_overrides()
        page = default_page("Overlay")
        self.pages = [page]
        self.variables = []
        self._variable_reset_at = {}
        self.active_page_id = page["id"]
        self.groups = {}
        self._sync_active_aliases()
        self.selected_ids = []
        self._ensure_control_target()
        if emit:
            self._emit()
            self.selection_changed.emit()
            self.control_target_changed.emit()

    def _sync_active_aliases(self):
        page = self.active_page()
        if page is None:
            page = default_page("Overlay")
            self.pages = [page]
            self.active_page_id = page["id"]
        self.canvas = page["canvas"]
        self.widgets = page["widgets"]
        self._sorted_cache = None

    def _set_active_widgets(self, widgets: list[dict[str, Any]]):
        page = self.active_page()
        if page is None:
            self.widgets = widgets
            return
        page["widgets"] = widgets
        self.widgets = widgets

    def _normalize_canvas(self, raw) -> dict[str, Any]:
        canvas = default_canvas()
        if isinstance(raw, dict):
            canvas.update(raw)
        canvas["background_mode"] = normalize_background_mode(canvas.get("background_mode"))
        if is_websocket_mode(canvas) and not canvas.get("web_background_color"):
            legacy_color = raw.get("chroma_color") if isinstance(raw, dict) else None
            canvas["web_background_color"] = legacy_color or DEFAULT_WEB_BACKGROUND
        canvas["custom_module_path"] = str(canvas.get("custom_module_path") or "").strip()
        for key in ("web_js", "web_css"):
            if key in canvas and not isinstance(canvas[key], str):
                canvas.pop(key)
        canvas["toggle_binding"] = normalize_toggle_binding(canvas.get("toggle_binding"))
        canvas["runtime_bindings"] = normalize_runtime_bindings(canvas.get("runtime_bindings"))
        canvas["attach_to_window"] = bool(canvas.get("attach_to_window"))
        canvas["attach_window_title"] = str(canvas.get("attach_window_title") or "").strip()
        canvas["attach_window_exe"] = str(canvas.get("attach_window_exe") or "").strip()
        # Older layouts could store a port per page. The listener now uses the application setting.
        canvas.pop("ws_port", None)
        canvas.pop("web_port", None)
        canvas["web_keyboard_window_title"] = str(canvas.get("web_keyboard_window_title") or "").strip()
        canvas["web_keyboard_window_exe"] = str(canvas.get("web_keyboard_window_exe") or "").strip()
        canvas["ws_fit_mode"] = normalize_ws_fit_mode(canvas.get("ws_fit_mode"))
        canvas["ws_device_preset"] = normalize_ws_device_preset(canvas.get("ws_device_preset"))
        normalize_guides(canvas)
        return canvas

    def _normalize_page(self, raw) -> dict[str, Any]:
        page = default_page()
        data = raw if isinstance(raw, dict) else {}
        page_id = str(data.get("id") or "").strip()
        if page_id:
            page["id"] = page_id
        name = str(data.get("name") or "").strip()
        if name:
            page["name"] = name
        page["visible"] = bool(data.get("visible", True))
        page["window_x"] = _optional_int(data.get("window_x"))
        page["window_y"] = _optional_int(data.get("window_y"))
        page["canvas"] = self._normalize_canvas(data.get("canvas"))
        page["widgets"] = [self._normalize_widget(item) for item in data.get("widgets") or [] if isinstance(item, dict)]
        return page

    def _legacy_page(self, data: dict[str, Any]) -> dict[str, Any]:
        page = default_page("Overlay")
        page["canvas"] = self._normalize_canvas(data.get("canvas"))
        page["widgets"] = [self._normalize_widget(item) for item in data.get("widgets") or [] if isinstance(item, dict)]
        page["visible"] = bool(data.get("visible", True))
        page["window_x"] = _optional_int(data.get("window_x"))
        page["window_y"] = _optional_int(data.get("window_y"))
        return page

    def page_by_id(self, page_id: str | None) -> dict[str, Any] | None:
        if not page_id:
            return None
        for page in self.pages:
            if page.get("id") == page_id:
                return page
        return None

    def active_page(self) -> dict[str, Any] | None:
        page = self.page_by_id(self.active_page_id)
        if page is not None:
            return page
        return self.pages[0] if self.pages else None

    def canvas_for(self, page_id: str | None = None) -> dict[str, Any]:
        page = self.page_by_id(page_id) if page_id else self.active_page()
        if page is None:
            if page_id:
                return default_canvas()
            return self.canvas if isinstance(self.canvas, dict) else default_canvas()
        return page["canvas"]

    def widgets_for(self, page_id: str | None = None) -> list[dict[str, Any]]:
        page = self.page_by_id(page_id) if page_id else self.active_page()
        if page is None:
            return [] if page_id else self.widgets
        return page["widgets"]

    def mapped_telemetry_addresses(self) -> set[str]:
        """Return telemetry addresses used by widgets and controls on all pages."""
        from .bindings import iter_overlay_references

        addresses = {
            binding["telemetry_address"]
            for binding in iter_overlay_references(self.pages, active_led_only=True)
            if (binding.get("kind") or binding.get("source")) == "telemetry" and binding.get("telemetry_address")
        }
        for page in self.pages:
            for widget in page["widgets"]:
                if widget["type"] == "sys_stats":
                    addresses.update(entry["telemetry_address"] for entry in widget["stats"] if entry["stat"] == "telemetry" and entry.get("telemetry_address"))
        return addresses

    def set_active_page(self, page_id: str | None, emit: bool = True) -> bool:
        page = self.page_by_id(page_id)
        if page is None:
            return False
        if self.active_page_id == page["id"] and self.canvas is page["canvas"] and self.widgets is page["widgets"]:
            return False
        self.active_page_id = page["id"]
        self._sync_active_aliases()
        self.selected_ids = []
        if emit:
            self._emit()
            self.selection_changed.emit()
        return True

    def _unique_page_name(self, base: str) -> str:
        base = str(base).strip() or "Page"
        names = {str(page.get("name") or "") for page in self.pages}
        if base not in names:
            return base
        index = 2
        while f"{base} {index}" in names:
            index += 1
        return f"{base} {index}"

    def set_page_output_mode(self, value: str):
        page = self.active_page()
        mode = normalize_background_mode(value)
        if page is None or mode == normalize_background_mode(page["canvas"].get("background_mode")):
            return
        self.push_undo()
        self._apply_page_output_mode(page, mode)
        self._dirty = True
        self._emit()

    def _apply_page_output_mode(self, page: dict[str, Any], mode: str):
        canvas = page["canvas"]
        was_onscreen = is_onscreen_mode(canvas)
        canvas["background_mode"] = mode
        if mode == "websocket":
            canvas.setdefault("web_background_color", DEFAULT_WEB_BACKGROUND)
        if mode == "onscreen":
            from .overlay_window import apply_onscreen_geometry

            canvas["capture_width"] = int(canvas.get("width") or 1280)
            canvas["capture_height"] = int(canvas.get("height") or 720)
            apply_onscreen_geometry(self, emit=False, page_id=page["id"])
        elif was_onscreen:
            canvas["width"] = int(canvas.get("capture_width") or 1280)
            canvas["height"] = int(canvas.get("capture_height") or 720)

    def add_page(
        self, name: str | None = None, activate: bool = True, *, output_mode: str = "windowed"
    ) -> dict[str, Any]:
        self.push_undo()
        page = default_page(self._unique_page_name(name or "Page"))
        self.pages.append(page)
        self._apply_page_output_mode(page, normalize_background_mode(output_mode))
        self._dirty = True
        if activate:
            self.set_active_page(page["id"], emit=True)
        else:
            self._emit()
        return page

    def duplicate_page(self, page_id: str | None = None, activate: bool = True) -> dict[str, Any] | None:
        src = self.page_by_id(page_id) or self.active_page()
        if src is None:
            return None
        self.push_undo()
        page = copy.deepcopy(src)
        page["id"] = _new_id()
        page["name"] = self._unique_page_name(f"{src.get('name') or 'Page'} copy")
        page["window_x"] = None
        page["window_y"] = None
        from .widget_outputs import attach_copied_outputs, remap_widget_outputs

        group_map: dict[str, str] = {}
        for item in page.get("widgets") or []:
            item["id"] = _new_id()
            remap_widget_outputs(item, {"page": {src["id"]: page["id"]}})
            old_group = str(item.get("group") or "").strip()
            if old_group:
                item["group"] = self._map_group_id(old_group, group_map)
        self.pages.append(page)
        attach_copied_outputs(self, page["widgets"])
        self._dirty = True
        if activate:
            self.set_active_page(page["id"], emit=True)
        else:
            self._emit()
        return page

    def delete_page(self, page_id: str | None = None) -> bool:
        if len(self.pages) <= 1:
            return False
        page = self.page_by_id(page_id) or self.active_page()
        if page is None:
            return False
        index = self.pages.index(page)
        self.push_undo()
        from .widget_outputs import remove_widget_outputs

        for item in page["widgets"]:
            remove_widget_outputs(item)
        self.pages = [item for item in self.pages if item is not page]
        neighbor = self.pages[min(index, len(self.pages) - 1)]
        self.active_page_id = neighbor["id"]
        self._sync_active_aliases()
        self.selected_ids = []
        self._dirty = True
        self._emit()
        self.selection_changed.emit()
        return True

    def reorder_pages(self, page_ids: list[str]) -> bool:
        by_id = {page["id"]: page for page in self.pages}
        ordered = [by_id[page_id] for page_id in page_ids if page_id in by_id]
        for page in self.pages:
            if page not in ordered:
                ordered.append(page)
        if [page["id"] for page in ordered] == [page["id"] for page in self.pages]:
            return False
        self.push_undo()
        self.pages = ordered
        self._dirty = True
        self._emit()
        return True

    def rename_page(self, name: str, page_id: str | None = None) -> bool:
        page = self.page_by_id(page_id) or self.active_page()
        if page is None:
            return False
        label = str(name).strip() or page.get("name") or "Overlay"
        if page.get("name") == label:
            return False
        page["name"] = label
        self._dirty = True
        self._emit()
        return True

    def set_page_visible(self, visible: bool, page_id: str | None = None) -> bool:
        page = self.page_by_id(page_id) or self.active_page()
        if page is None:
            return False
        flag = bool(visible)
        if bool(page.get("visible", True)) == flag:
            return False
        page["visible"] = flag
        self._dirty = True
        self._emit()
        return True

    def record_page_position(self, x: int, y: int, page_id: str | None = None, emit: bool = False):
        page = self.page_by_id(page_id) or self.active_page()
        if page is None:
            return
        xi, yi = int(x), int(y)
        if page.get("window_x") == xi and page.get("window_y") == yi:
            return
        page["window_x"] = xi
        page["window_y"] = yi
        self._dirty = True
        if emit:
            self._emit()

    def reset_page_position(self, page_id: str | None = None, emit: bool = True):
        page = self.page_by_id(page_id) or self.active_page()
        if page is None:
            return
        page["window_x"] = None
        page["window_y"] = None
        canvas = page.get("canvas") if isinstance(page.get("canvas"), dict) else None
        if canvas is not None and is_onscreen_mode(canvas):
            canvas["monitor_index"] = 0
            canvas["monitor_name"] = ""
        self._dirty = True
        if emit:
            self._emit()

    def capture_layout_baseline(self, page_id: str | None = None):
        """Snapshot designed positions (widgets + window) for later Reset."""
        pages = [self.page_by_id(page_id)] if page_id else list(self.pages)
        for page in pages:
            if page is None:
                continue
            pid = page["id"]
            widgets = []
            for item in page.get("widgets") or []:
                widgets.append(
                    {
                        "id": item["id"],
                        "x": int(item.get("x") or 0),
                        "y": int(item.get("y") or 0),
                        "w": int(item.get("w") or 1),
                        "h": int(item.get("h") or 1),
                        "visible": bool(item.get("visible", True)),
                    }
                )
            self._layout_baseline[pid] = {
                "window_x": page.get("window_x"),
                "window_y": page.get("window_y"),
                "widgets": widgets,
            }

    def restore_layout_baseline(self, page_id: str | None = None) -> bool:
        """Restore widget/window geometry from the last capture_layout_baseline()."""
        page = self.page_by_id(page_id) or self.active_page()
        if page is None:
            return False
        pid = page["id"]
        snap = self._layout_baseline.get(pid)
        if not isinstance(snap, dict):
            # No snapshot yet — fall back to clearing saved window offset only.
            self.reset_page_position(page_id=pid, emit=True)
            if not is_onscreen_mode(page.get("canvas")):
                sx, sy, sw, sh = self._available_screen_rect(page)
                cw, ch = self._canvas_size_for_page(page)
                nx = sx + max(0, (sw - cw) // 2)
                ny = sy + max(0, (sh - ch) // 2)
                self.record_page_position(nx, ny, page_id=pid, emit=False)
                self.page_window_move_requested.emit(pid, nx, ny)
            return True
        by_id = {w["id"]: w for w in (snap.get("widgets") or []) if isinstance(w, dict) and w.get("id")}
        changed = False
        for item in page.get("widgets") or []:
            src = by_id.get(item["id"])
            if not src:
                continue
            for key in ("x", "y", "w", "h"):
                try:
                    value = int(src.get(key))
                except TypeError, ValueError:
                    continue
                if int(item.get(key) or 0) != value:
                    item[key] = value
                    changed = True
            vis = bool(src.get("visible", True))
            if bool(item.get("visible", True)) != vis:
                item["visible"] = vis
                changed = True
        wx = snap.get("window_x")
        wy = snap.get("window_y")
        if page.get("window_x") != wx or page.get("window_y") != wy:
            page["window_x"] = wx
            page["window_y"] = wy
            changed = True
        if not is_onscreen_mode(page.get("canvas")):
            if wx is None or wy is None:
                sx, sy, sw, sh = self._available_screen_rect(page)
                cw, ch = self._canvas_size_for_page(page)
                nx = sx + max(0, (sw - cw) // 2)
                ny = sy + max(0, (sh - ch) // 2)
            else:
                nx, ny = int(wx), int(wy)
            self.page_window_move_requested.emit(pid, nx, ny)
        if changed:
            self._dirty = True
            self._emit()
        return True

    def to_dict(self) -> dict[str, Any]:
        self._sync_active_aliases()
        self._prune_group_registry()
        return {
            "version": SCENE_VERSION,
            "saved_at": time.time(),
            "active_page_id": self.active_page_id,
            "groups": copy.deepcopy(self.groups),
            "show_control_panel_on_profile_start": bool(self.show_control_panel_on_profile_start),
            "pages": copy.deepcopy(self.pages),
            "variables": copy.deepcopy(self.variables),
        }

    def _layout_pages(self, data: dict[str, Any]) -> list[dict[str, Any]]:
        raw_pages = data.get("pages")
        if isinstance(raw_pages, list) and raw_pages:
            return [self._normalize_page(raw) for raw in raw_pages]
        if data.get("canvas") is not None or data.get("widgets") is not None:
            return [self._legacy_page(data)]
        return []

    def from_dict(self, data: dict[str, Any] | None, *, profile_path=None):
        data = data or {}
        self.clear_enabled_overrides()
        pages = self._layout_pages(data)
        if profile_path:
            # Scene listeners can render synchronously on the first change.
            from .package_media import resolve_profile_images

            resolve_profile_images(pages, profile_path)
        seen: set[str] = set()
        for page in pages:
            pid = str(page.get("id") or "")
            if not pid or pid in seen:
                page["id"] = _new_id()
            seen.add(page["id"])
        self.pages = pages or [default_page("Overlay")]
        active = data.get("active_page_id")
        if not self.page_by_id(active):
            active = self.pages[0]["id"]
        self.active_page_id = active
        self.groups = normalize_group_registry(data.get("groups"))
        self.variables = normalize_overlay_variables(data.get("variables"))
        self._variable_reset_at = {}
        self.show_control_panel_on_profile_start = bool(data.get("show_control_panel_on_profile_start"))
        self._sync_active_aliases()
        self._ensure_group_registry_from_widgets()
        self.selected_ids = [wid for wid in self.selected_ids if self.widget_by_id(wid)]
        self._ensure_control_target()
        self._emit()
        self.selection_changed.emit()
        self.control_target_changed.emit()

    def overlay_variable_by_id(self, variable_id: str | None) -> dict[str, Any] | None:
        ident = str(variable_id or "")
        if not ident:
            return None
        for row in self.variables:
            if str(row.get("id") or "") == ident:
                return row
        return None

    def overlay_variable_by_name(self, name) -> dict[str, Any] | None:
        key = overlay_variable_name(name).casefold()
        if not key:
            return None
        for row in self.variables:
            if str(row.get("name") or "").casefold() == key:
                return row
        return None

    def add_overlay_variable(
        self,
        name: str,
        default: str = "",
        reset_seconds: float = 5.0,
        reset_timer: bool = False,
        reset_on_deactivate: bool = False,
    ) -> dict[str, Any] | None:
        cleaned = overlay_variable_name(name)
        if not overlay_variable_name_ok(cleaned):
            return None
        if self.overlay_variable_by_name(cleaned):
            return None
        row = default_overlay_variable(cleaned)
        row["default"] = str(default or "")
        row["value"] = row["default"]
        try:
            row["reset_seconds"] = max(0.0, float(reset_seconds if reset_seconds is not None else 5.0))
        except TypeError, ValueError:
            row["reset_seconds"] = 5.0
        row["reset_timer"] = bool(reset_timer)
        row["reset_on_deactivate"] = bool(reset_on_deactivate)
        if row["reset_timer"] and row["reset_seconds"] <= 0.0:
            row["reset_seconds"] = 5.0
        self.push_undo()
        self.variables.append(row)
        self.variables = normalize_overlay_variables(self.variables)
        self._dirty = True
        self._emit()
        return self.overlay_variable_by_name(cleaned)

    def update_overlay_variable(self, variable_id: str, **fields) -> bool:
        row = self.overlay_variable_by_id(variable_id)
        if not row:
            return False
        next_row = dict(row)
        if "name" in fields:
            cleaned = overlay_variable_name(fields.get("name"))
            if not overlay_variable_name_ok(cleaned):
                return False
            existing = self.overlay_variable_by_name(cleaned)
            if existing is not None and str(existing.get("id") or "") != str(row.get("id") or ""):
                return False
            next_row["name"] = cleaned
        if "default" in fields:
            next_row["default"] = str(fields.get("default") or "")
        if "value" in fields:
            next_row["value"] = str(fields.get("value") if fields.get("value") is not None else "")
        if "reset_seconds" in fields:
            try:
                next_row["reset_seconds"] = max(0.0, float(fields.get("reset_seconds") or 0))
            except TypeError, ValueError:
                next_row["reset_seconds"] = 0.0
        if "reset_timer" in fields:
            next_row["reset_timer"] = bool(fields.get("reset_timer"))
        if "reset_on_deactivate" in fields:
            next_row["reset_on_deactivate"] = bool(fields.get("reset_on_deactivate"))
        self.push_undo()
        row.update(next_row)
        self.variables = normalize_overlay_variables(self.variables)
        self._dirty = True
        self._emit()
        return True

    def _arm_variable_reset_timer(self, row: dict[str, Any] | None) -> None:
        if not row:
            return
        ident = str(row.get("id") or "")
        if not ident:
            return
        if not bool(row.get("reset_timer")):
            self._variable_reset_at.pop(ident, None)
            return
        try:
            seconds = float(row.get("reset_seconds") or 0)
        except TypeError, ValueError:
            seconds = 0.0
        if seconds <= 0.0:
            self._variable_reset_at.pop(ident, None)
            return
        self._variable_reset_at[ident] = time.monotonic() + seconds

    def set_overlay_variable_runtime_value(self, name: str, value: str) -> bool:
        """Update a variable's live value. Creating a missing name still records undo."""
        row = self.overlay_variable_by_name(name)
        if row is None:
            row = self.add_overlay_variable(name)
            if row is None:
                return False
        new_value = str(value if value is not None else "")
        old_value = str(row.get("value") if row.get("value") is not None else "")
        changed = old_value != new_value
        row["value"] = new_value
        self._arm_variable_reset_timer(row)
        return changed

    def tick_variable_resets(self) -> bool:
        """Restore timed-out variables to their defaults. Returns True if any changed."""
        if not self._variable_reset_at:
            return False
        now = time.monotonic()
        dirty = False
        for ident, deadline in list(self._variable_reset_at.items()):
            if now < float(deadline or 0):
                continue
            row = self.overlay_variable_by_id(ident)
            self._variable_reset_at.pop(ident, None)
            if row is None:
                continue
            default = str(row.get("default") or "")
            if str(row.get("value") if row.get("value") is not None else "") == default:
                continue
            row["value"] = default
            dirty = True
        return dirty

    def reset_variables_on_deactivate(self) -> bool:
        """Restore variables flagged for profile-deactivation reset."""
        dirty = False
        self._variable_reset_at.clear()
        for row in self.variables or []:
            if not bool(row.get("reset_on_deactivate")):
                continue
            default = str(row.get("default") or "")
            if str(row.get("value") if row.get("value") is not None else "") == default:
                continue
            row["value"] = default
            dirty = True
        return dirty

    def remove_overlay_variable(self, variable_id: str) -> bool:
        ident = str(variable_id or "")
        if not ident or not self.overlay_variable_by_id(ident):
            return False
        self.push_undo()
        self.variables = [row for row in self.variables if str(row.get("id") or "") != ident]
        self._variable_reset_at.pop(ident, None)
        self._dirty = True
        self._emit()
        return True

    def _normalize_widget(self, raw: dict[str, Any]) -> dict[str, Any]:
        from .shapes import default_shape_points, normalize_shape_kind, normalize_shape_points

        widget_type = canonical_widget_type(raw.get("type", "button"))
        item = new_widget(widget_type)
        item.update(
            {
                k: raw[k]
                for k in item.keys()
                if k in raw
                and k
                not in (
                    "style",
                    "binding",
                    "binding_y",
                    "binding_z",
                    "bindings",
                    *WIDGET_STATE_BINDINGS,
                    "points",
                    "visibility",
                    "series",
                    "keys",
                    "stats",
                    "ocr_rules",
                    "led_inputs",
                )
            }
        )
        style = default_style(widget_type)
        style.update(raw.get("style") or {})
        # Earlier profiles serialized the frosted gray preset as a literal color.
        if style.get("gps_indicator") == "annunciator" and style.get("annunciator_lens") == "#babfba":
            style["annunciator_lens"] = DEFAULT_ANNUNCIATOR_LENS
        if widget_type == "custom_gauge":
            from .gauges import normalize_gauge

            style["gauge"] = normalize_gauge(style.get("gauge"))
        if widget_type == "custom_button":
            from .custom_button import normalize_custom_button

            style["button_design"] = normalize_custom_button(style.get("button_design"))
        item["style"] = style
        if widget_type == "led":
            item["led_inputs"] = normalize_led_inputs(raw.get("led_inputs"))
        item["containers"] = {
            key: xml for key, xml in (raw.get("containers") or {}).items()
            if isinstance(key, str) and isinstance(xml, str)
        } if isinstance(raw.get("containers"), dict) else {}
        if isinstance(raw.get("legacy_output_pending"), list):
            item["legacy_output_pending"] = [key for key in raw["legacy_output_pending"] if isinstance(key, str)]
        if widget_type in BUTTON_WIDGET_TYPES and isinstance(raw.get("mapping_xml"), str):
            item["mapping_xml"] = raw["mapping_xml"]
        item["visibility"] = normalize_visibility(raw.get("visibility"))
        if isinstance(raw.get("crop"), dict):
            from .widgets import clamp_crop

            left, top, right, bottom = clamp_crop(
                item.get("w"),
                item.get("h"),
                raw["crop"].get("l"),
                raw["crop"].get("t"),
                raw["crop"].get("r"),
                raw["crop"].get("b"),
            )
            if left or top or right or bottom:
                item["crop"] = {"l": left, "t": top, "r": right, "b": bottom}
        item["name"] = str(item.get("name") or raw.get("name") or "")
        item["locked"] = bool(raw.get("locked") if "locked" in raw else item.get("locked"))
        item["blink"] = normalize_blink(raw.get("blink") if "blink" in raw else item.get("blink"))
        item["series"] = normalize_graph_series(raw.get("series") if widget_uses_series(widget_type) else [])
        if widget_uses_series(widget_type) and not item["series"]:
            item["series"] = [default_graph_series(0)]
        if widget_type == "sys_stats":
            item["stats"] = normalize_stat_series(raw.get("stats") if "stats" in raw else None, style.get("stat") or "time")
        else:
            item["stats"] = []
        if widget_type == "input_display":
            from .input_display import (
                DEFAULT_PRESET,
                default_widget_keys,
                normalize_input_preset,
                normalize_mouse_graphic,
            )

            item["keys"] = normalize_overlay_keys(raw.get("keys") if "keys" in raw else item.get("keys") or default_widget_keys())
            style["input_preset"] = normalize_input_preset(style.get("input_preset") or DEFAULT_PRESET)
            style["mouse_graphic"] = normalize_mouse_graphic(style.get("mouse_graphic"))
        else:
            item["keys"] = []
        if widget_type == "ocr":
            item["ocr_rules"] = normalize_ocr_rules(raw.get("ocr_rules") if "ocr_rules" in raw else item.get("ocr_rules"))
            if not item["ocr_rules"]:
                item["ocr_rules"] = [default_ocr_rule(0)]
            apply_ocr_style_fields(style)
        else:
            item["ocr_rules"] = []
        for key in WIDGET_STATE_BINDINGS:
            item[key] = normalize_toggle_binding(raw.get(key))
        item["binding"], item["binding_y"] = self._normalize_bindings(widget_type, raw)
        item["binding_z"] = default_binding()
        raw_z = raw.get("binding_z")
        if isinstance(raw_z, dict) and raw_z:
            item["binding_z"].update(raw_z)
        if widget_type == "stopwatch":
            item["binding"] = normalize_toggle_binding(item.get("binding"))
            item["binding_y"] = normalize_toggle_binding(item.get("binding_y"))
        elif widget_type in ("segment_display", *STATUS_PUSH_BUTTON_TYPES):
            item["binding_y"] = normalize_toggle_binding(item.get("binding_y"))
        if widget_type == "ocr":
            item["binding"] = normalize_toggle_binding(item.get("binding"))
        if widget_type in SWITCH_WIDGET_TYPES:
            item["bindings"] = normalize_switch_bindings(item, raw)
            if widget_type in ("switch_4way", "switch_2way"):
                style["switch_appearance"] = normalize_switch_appearance(style.get("switch_appearance"))
            if widget_type == "toggle":
                # Migrate older single-binding toggles onto the On position.
                legacy = raw.get("binding")
                on_bind = item["bindings"].get("on") if isinstance(item.get("bindings"), dict) else None
                if (
                    isinstance(legacy, dict)
                    and legacy
                    and not (isinstance(on_bind, dict) and (on_bind.get("device_guid") or on_bind.get("source") in ("state", "mode", "keyboard")))
                ):
                    item["bindings"]["on"] = normalize_toggle_binding(legacy)
                # First-ship cyan/silver palette → same housing/accent as other switches.
                _legacy_toggle = {
                    "fill": "#1a1d22",
                    "fill_on": "#2a3548",
                    "border": "#c8d0dc",
                    "border_on": "#c8d0dc",
                    "indicator": "#9fd6ff",
                }
                if all(str(style.get(k) or "").casefold() == v for k, v in _legacy_toggle.items()):
                    style.update(
                        {
                            "fill": "#1a2230",
                            "fill_on": "#ff6b35",
                            "border": "#3a4a62",
                            "border_on": "#ffcc66",
                            "border_width": 2.0,
                            "corner_radius": 100.0,
                            "indicator": "#e8eaed",
                        }
                    )
                style.setdefault("corner_radius", 100.0)
                style.setdefault("indicator_shape", "circle")
        else:
            item["bindings"] = {}
        if widget_type == "shape":
            kind = normalize_shape_kind(style.get("shape_kind"))
            style["shape_kind"] = kind
            raw_points = raw.get("points")
            item["points"] = normalize_shape_points(raw_points, kind) if raw_points else default_shape_points(kind)
        elif widget_type == "button" and (style.get("shape_kind") or raw.get("points")):
            if style.get("shape_kind"):
                style["shape_kind"] = normalize_shape_kind(style.get("shape_kind"))
            kind = style.get("shape_kind") or "freeform"
            raw_points = raw.get("points")
            item["points"] = normalize_shape_points(raw_points, kind) if raw_points else default_shape_points(kind)
        if not item.get("id"):
            item["id"] = _new_id()
        from .widgets import normalize_rotation

        item["rotation"] = normalize_rotation(item.get("rotation"))
        return item

    def _normalize_bindings(self, widget_type: str, raw: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
        raw_x = dict(raw.get("binding") or {})
        raw_y = raw.get("binding_y")
        x = default_binding()
        x.update(raw_x)
        legacy_y_id = x.pop("input_id_y", None)
        legacy_y_inv = x.pop("invert_y", None)
        y = default_binding()
        if isinstance(raw_y, dict) and raw_y:
            y.update(raw_y)
            y.pop("input_id_y", None)
            y.pop("invert_y", None)
        elif widget_type in XY_WIDGET_TYPES:
            for key in ("source", "device_guid", "device_name", "vjoy_id", "state_name", "state_id", "mode_name", "mode_id"):
                if x.get(key) not in (None, ""):
                    y[key] = x.get(key)
            y["input_type"] = "axis"
            if legacy_y_id is not None:
                try:
                    y["input_id"] = int(legacy_y_id)
                except TypeError, ValueError:
                    y["input_id"] = 0
            y["invert"] = bool(legacy_y_inv)
        for binding in (x, y):
            binding["source"] = normalize_overlay_device_source(binding.get("source"), binding.get("device_guid"))
            if binding["source"] in ("keyboard", "keyboard/mouse", "mouse"):
                binding["source"] = "keyboard"
                binding["input_type"] = "keyboard"
            binding["keys"] = normalize_overlay_keys(binding.get("keys"))
        return x, y

    def snapshot(self) -> str:
        return json.dumps(self.to_dict(), sort_keys=True)

    def restore_snapshot(self, blob: str):
        from .widget_outputs import reconcile_widget_outputs

        self.from_dict(json.loads(blob))
        reconcile_widget_outputs(self)
        self._dirty = True

    def push_undo(self):
        self._undo.append(self.snapshot())
        if len(self._undo) > 60:
            self._undo = self._undo[-60:]
        self._redo.clear()

    def undo(self):
        if not self._undo:
            return
        self._redo.append(self.snapshot())
        self.restore_snapshot(self._undo.pop())

    def redo(self):
        if not self._redo:
            return
        self._undo.append(self.snapshot())
        self.restore_snapshot(self._redo.pop())

    def _emit(self):
        self._sorted_cache = None
        if self.custom_modules is not None:
            self.custom_modules.invalidate_layout()
        if self._suspend <= 0:
            self.changed.emit()

    def _emit_geometry(self):
        """Notify views of a move/resize without rebuilding inspectors/panels.

        Coalesce rapid drag updates (~60 Hz) so large group rotates do not flood the UI thread.
        """
        if self.custom_modules is not None:
            self.custom_modules.invalidate_layout()
        if self._suspend > 0:
            return
        self._geometry_pending = True
        if not self._geometry_timer.isActive():
            self._geometry_timer.start()

    def _flush_geometry(self):
        if not self._geometry_pending:
            return
        self._geometry_pending = False
        if self._suspend <= 0:
            self.geometry_changed.emit()

    def flush_geometry(self):
        """Emit any coalesced geometry change immediately (end of a drag gesture)."""
        if self._geometry_timer.isActive():
            self._geometry_timer.stop()
        self._flush_geometry()

    def begin_geometry_gesture(self):
        self.geometry_gesture = True
        self.active_snap_lines = []
        try:
            from .widgets import set_interaction_paint

            set_interaction_paint(True)
        except Exception:
            pass

    def end_geometry_gesture(self):
        self.geometry_gesture = False
        self.active_snap_lines = []
        try:
            from .widgets import set_interaction_paint

            set_interaction_paint(False)
        except Exception:
            pass
        self.flush_geometry()

    def begin_edit(self):
        self.push_undo()
        self._suspend += 1

    def end_edit(self):
        self._suspend = max(0, self._suspend - 1)
        self._dirty = True
        self._emit()

    def widget_by_id(self, widget_id: str, page_id: str | None = None) -> dict[str, Any] | None:
        if page_id is not None:
            for item in self.widgets_for(page_id):
                if item.get("id") == widget_id:
                    return item
            return None
        # Ids are unique across the scene — search every page.
        for page in self.pages or []:
            for item in page.get("widgets") or []:
                if item.get("id") == widget_id:
                    return item
        return None

    def sorted_widgets(self, page_id: str | None = None) -> list[dict[str, Any]]:
        widgets = self.widgets_for(page_id)
        if page_id in (None, self.active_page_id):
            if self._sorted_cache is None:
                order = {id(widget): index for index, widget in enumerate(widgets)}
                self._sorted_cache = sorted(widgets, key=lambda w: (w.get("z", 0), order.get(id(w), 0)))
            return self._sorted_cache
        order = {id(widget): index for index, widget in enumerate(widgets)}
        return sorted(widgets, key=lambda w: (w.get("z", 0), order.get(id(w), 0)))

    def live_widget(self, item, page_id=None):
        if self.custom_modules is not None and self.custom_modules.active:
            item = self.custom_modules.project(item, page_id or self.active_page_id)
        if item is not None and item["id"] in self._enabled_overrides:
            return {**item, "_runtime_enabled": self._enabled_overrides[item["id"]]}
        return item

    def live_widgets(self, items, page_id=None):
        if not self._enabled_overrides and (self.custom_modules is None or not self.custom_modules.active):
            return items
        page_id = page_id or self.active_page_id
        return [self.live_widget(item, page_id) for item in items]

    def add_widget(self, widget_type: str, x: int = 40, y: int = 40, push_undo: bool = True) -> dict[str, Any]:
        from .widget_outputs import attach_copied_outputs

        if push_undo:
            self.push_undo()
        item = new_widget(widget_type, x, y)
        if item["type"] == "cockpit_panel":
            item["z"] = min((w.get("z", 0) for w in self.widgets), default=1) - 1
        else:
            item["z"] = max((w.get("z", 0) for w in self.widgets), default=-1) + 1
        if self.canvas.get("snap_to_grid"):
            grid = max(1, int(self.canvas.get("grid_size", 8)))
            item["x"] = int(round(item["x"] / grid) * grid)
            item["y"] = int(round(item["y"] / grid) * grid)
        self.widgets.append(item)
        attach_copied_outputs(self, [item])
        self.selected_ids = [item["id"]]
        self._dirty = True
        self._emit()
        self.selection_changed.emit()
        return item

    def convert_selected(self, widget_type: str) -> bool:
        """Change selected widgets to another type, keeping compatible settings.

        Returns False when nothing is selected so the caller can add a new widget.
        """
        widget_type = canonical_widget_type(widget_type)
        if widget_type not in WIDGET_TYPES:
            widget_type = "button"
        selected = self.selected_widgets()
        if not selected:
            return False
        if all(item.get("type") == widget_type for item in selected):
            return False
        self.push_undo()
        self._suspend += 1
        try:
            for item in selected:
                self._change_widget_trigger_type(item, widget_type)
        finally:
            self._suspend = max(0, self._suspend - 1)
            self._dirty = True
            self._emit()
            self.selection_changed.emit()
        return True

    def convert_widgets_to(self, items: list[dict[str, Any]], widget_type: str) -> bool:
        widget_type = canonical_widget_type(widget_type)
        if widget_type not in WIDGET_TYPES:
            widget_type = "button"
        targets = [item for item in items if item and item.get("type") != widget_type]
        if not targets:
            return False
        self.push_undo()
        self._suspend += 1
        try:
            for item in targets:
                self._change_widget_trigger_type(item, widget_type)
        finally:
            self._suspend = max(0, self._suspend - 1)
            self._dirty = True
            self._emit()
            self.selection_changed.emit()
        return True

    def _change_widget_trigger_type(self, item, widget_type):
        from .widget_outputs import update_widget_triggers, widget_triggers

        previous = {trigger.key: trigger.input_type for trigger in widget_triggers(item)}
        self._convert_widget(item, widget_type)
        update_widget_triggers(item, previous)

    def _convert_widget(self, item: dict[str, Any], widget_type: str):
        old_type = item.get("type") or "button"
        if old_type == widget_type:
            return
        old_style = dict(item.get("style") or {})
        new_style = merge_converted_style(widget_type, old_style)
        old_size = DEFAULT_SIZES.get(old_type)
        new_size = DEFAULT_SIZES.get(widget_type)
        keep_size = old_type in ("shape", "panel") and widget_type == "button"
        if old_type == "button" and widget_type in ("shape", "panel"):
            from .shapes import button_uses_shape_path

            keep_size = button_uses_shape_path(item)
        if old_type == "image" and widget_type in ("button", "axis_paddle"):
            keep_size = True
        if not keep_size and old_size and new_size and (int(item.get("w") or 0), int(item.get("h") or 0)) == tuple(int(v) for v in old_size):
            item["w"], item["h"] = int(new_size[0]), int(new_size[1])
        item["type"] = widget_type
        item["style"] = new_style
        if widget_type == "led":
            item["led_inputs"] = {}
        elif old_type == "led":
            item.pop("led_inputs", None)
        if old_type == "image" and widget_type == "button":
            new_style["show_label"] = False
            new_style["image_path"] = str(old_style.get("image_path") or "")
            new_style.setdefault("image_keep_aspect", True)
            new_style["fill"] = "#00000000"
            new_style["border"] = "#00000000"
            new_style["border_enabled"] = False
            item["label"] = ""
        elif old_type == "image" and widget_type == "axis_paddle":
            new_style["show_label"] = False
            new_style["paddle_image"] = str(old_style.get("image_path") or "")
            paddle_defaults = default_style("axis_paddle")
            new_style["fill"] = paddle_defaults.get("fill")
            new_style["fill_on"] = paddle_defaults.get("fill_on")
            item["label"] = ""
        if widget_uses_series(widget_type):
            item["series"] = normalize_graph_series(item.get("series"))
            if not item["series"]:
                item["series"] = [default_graph_series(0)]
        if widget_type == "shape":
            from .shapes import default_shape_points, normalize_shape_kind

            kind = normalize_shape_kind(new_style.get("shape_kind"))
            new_style["shape_kind"] = kind
            if not item.get("points"):
                item["points"] = default_shape_points(kind)
        if old_type in ("shape", "panel") and widget_type == "button":
            from .shapes import normalize_shape_kind

            kind = normalize_shape_kind(new_style.get("shape_kind"))
            new_style["shape_kind"] = kind
            new_style["shape_closed"] = True
            new_style.setdefault("fill_on", default_style("button").get("fill_on"))
            new_style.setdefault("border_on", default_style("button").get("border_on"))
        if widget_type == "input_display":
            from .input_display import default_widget_keys, normalize_mouse_graphic

            item["keys"] = normalize_overlay_keys(item.get("keys") or default_widget_keys())
            new_style["mouse_graphic"] = normalize_mouse_graphic(new_style.get("mouse_graphic"))
            new_style.setdefault("show_keyboard", True)
            new_style.setdefault("show_mouse", True)
        if widget_type == "sys_stats":
            item["stats"] = normalize_stat_series(item.get("stats"), new_style.get("stat") or "time")
        if widget_type == "ocr":
            item["ocr_rules"] = normalize_ocr_rules(item.get("ocr_rules"))
            if not item["ocr_rules"]:
                item["ocr_rules"] = [default_ocr_rule(0)]
            apply_ocr_style_fields(new_style)
            item["binding"] = normalize_toggle_binding(item.get("binding"))
        else:
            item["ocr_rules"] = []
        old_kind = widget_binding_kind(old_type)
        new_kind = widget_binding_kind(widget_type)
        saved_binding = dict(item.get("binding") or {})
        saved_bindings = item.get("bindings") if isinstance(item.get("bindings"), dict) else None
        if widget_type in SWITCH_WIDGET_TYPES:
            previous = saved_bindings if old_kind == "switch" else None
            if previous is not None and old_type in ROCKER_WIDGET_TYPES and widget_type in ROCKER_WIDGET_TYPES:
                old_positions = switch_positions(old_type)
                new_positions = switch_positions(widget_type)
                previous = {
                    new_positions[0]: previous.get(old_positions[0]),
                    new_positions[-1]: previous.get(old_positions[-1]),
                }
            item["bindings"] = normalize_switch_bindings(item, previous)
            if widget_type in ("switch_4way", "switch_2way"):
                new_style["switch_appearance"] = normalize_switch_appearance(new_style.get("switch_appearance"))
            if old_kind == "button":
                if widget_type == "toggle":
                    item["bindings"]["on"] = normalize_toggle_binding(saved_binding)
                else:
                    first = next(iter(switch_positions(widget_type)), None)
                    if first:
                        item["bindings"][first] = normalize_toggle_binding(saved_binding)
        elif old_kind == "switch":
            item["bindings"] = {}
        if new_kind == "none" or old_kind == new_kind:
            return
        if {old_kind, new_kind} <= {"axis", "xy", "xyz"}:
            binding = item.get("binding") or default_binding()
            if binding.get("input_type") != "axis":
                item["binding"] = default_binding()
            if new_kind in ("xy", "xyz"):
                y = item.get("binding_y")
                if not isinstance(y, dict) or not y:
                    item["binding_y"] = default_binding()
            if new_kind == "xyz":
                z = item.get("binding_z")
                if not isinstance(z, dict) or not z:
                    item["binding_z"] = default_binding()
            return
        item["binding"] = default_binding()
        item["binding_y"] = default_binding()
        item["binding_z"] = default_binding()
        if widget_type in ("segment_display", *STATUS_PUSH_BUTTON_TYPES):
            item["binding_y"] = default_toggle_binding()
        if new_kind == "button":
            item["binding"]["input_type"] = "button"
            if widget_type == "stopwatch":
                item["binding"] = default_toggle_binding()
                item["binding_y"] = default_toggle_binding()
            elif widget_type == "ocr":
                item["binding"] = default_toggle_binding()
        elif new_kind == "hat":
            item["binding"]["input_type"] = "hat"

    def add_widgets(self, items: list[dict[str, Any]], push_undo: bool = True):
        from .widget_outputs import attach_copied_outputs, remap_widget_outputs

        if push_undo:
            self.push_undo()
        ids = []
        z = max((w.get("z", 0) for w in self.widgets), default=-1)
        for raw in items:
            item = self._normalize_widget(raw)
            item["id"] = _new_id()
            remap_widget_outputs(item)
            z += 1
            item["z"] = z
            self.widgets.append(item)
            ids.append(item["id"])
        attach_copied_outputs(self, (self.widget_by_id(widget_id) for widget_id in ids))
        self.selected_ids = ids
        self._dirty = True
        self._emit()
        self.selection_changed.emit()

    def remove_selected(self):
        if not self.selected_ids:
            return
        self.push_undo()
        from .widget_outputs import remove_widget_outputs

        ids = set(self.selected_ids)
        for item in self.widgets:
            if item["id"] in ids:
                remove_widget_outputs(item)
        self._set_active_widgets([w for w in self.widgets if w["id"] not in ids])
        self.selected_ids = []
        self._dirty = True
        self._emit()
        self.selection_changed.emit()

    def clear_widgets(self):
        if not self.widgets:
            return
        self.push_undo()
        from .widget_outputs import remove_widget_outputs

        for item in self.widgets:
            remove_widget_outputs(item)
        self._set_active_widgets([])
        self.selected_ids = []
        self._dirty = True
        self._emit()
        self.selection_changed.emit()

    def duplicate_selected(self):
        from .widget_outputs import attach_copied_outputs, remap_widget_outputs

        if not self.selected_ids:
            return
        self.push_undo()
        copies = []
        group_map: dict[str, str] = {}
        grid = max(1, int(self.canvas.get("grid_size", 8)))
        for widget_id in list(self.selected_ids):
            src = self.widget_by_id(widget_id)
            if not src:
                continue
            item = copy.deepcopy(src)
            item["id"] = _new_id()
            remap_widget_outputs(item)
            item["x"] = int(item["x"]) + grid * 2
            item["y"] = int(item["y"]) + grid * 2
            item["z"] = max((w.get("z", 0) for w in self.widgets), default=0) + 1
            old_group = str(item.get("group") or "").strip()
            if old_group:
                item["group"] = self._map_group_id(old_group, group_map)
            self.widgets.append(item)
            copies.append(item["id"])
        attach_copied_outputs(self, (self.widget_by_id(widget_id) for widget_id in copies))
        self.selected_ids = copies
        self._dirty = True
        self._emit()
        self.selection_changed.emit()

    def copy_selected(self) -> bool:
        """Copy selected widgets into the scene widget clipboard (Ctrl+C)."""
        items = []
        for widget_id in list(self.selected_ids):
            src = self.widget_by_id(widget_id)
            if src:
                items.append(copy.deepcopy(src))
        self._widget_clipboard = items
        return bool(items)

    def has_widget_clipboard(self) -> bool:
        return bool(getattr(self, "_widget_clipboard", None))

    def paste_clipboard(self) -> bool:
        """Paste widgets from the scene widget clipboard (Ctrl+V)."""
        from .widget_outputs import attach_copied_outputs, remap_widget_outputs

        clip = list(getattr(self, "_widget_clipboard", None) or [])
        if not clip:
            return False
        self.push_undo()
        copies = []
        group_map: dict[str, str] = {}
        grid = max(1, int(self.canvas.get("grid_size", 8)))
        base_z = max((w.get("z", 0) for w in self.widgets), default=0)
        for index, src in enumerate(clip):
            item = copy.deepcopy(src)
            item["id"] = _new_id()
            remap_widget_outputs(item)
            item["x"] = int(item.get("x") or 0) + grid * 2
            item["y"] = int(item.get("y") or 0) + grid * 2
            item["z"] = base_z + 1 + index
            old_group = str(item.get("group") or "").strip()
            if old_group:
                item["group"] = self._map_group_id(old_group, group_map)
            self.widgets.append(item)
            copies.append(item["id"])
        attach_copied_outputs(self, (self.widget_by_id(widget_id) for widget_id in copies))
        self.selected_ids = copies
        self._dirty = True
        self._emit()
        self.selection_changed.emit()
        return bool(copies)

    def expand_group_ids(self, ids: list[str]) -> list[str]:
        """Include every widget that shares a group with any of the given ids."""
        seen: list[str] = []
        idset: set[str] = set()
        groups: set[str] = set()
        for widget_id in ids:
            if widget_id in idset:
                continue
            item = self.widget_by_id(widget_id)
            if not item:
                continue
            seen.append(widget_id)
            idset.add(widget_id)
            group = str(item.get("group") or "").strip()
            if group:
                groups.add(group)
        if not groups:
            return seen
        for item in self.widgets:
            group = str(item.get("group") or "").strip()
            if group in groups and item["id"] not in idset:
                seen.append(item["id"])
                idset.add(item["id"])
        return seen

    def group_selected(self, name: str | None = None) -> bool:
        ids = list(self.selected_ids)
        if len(ids) < 2:
            return False
        self.push_undo()
        gid = _new_id()
        for widget_id in ids:
            item = self.widget_by_id(widget_id)
            if item:
                item["group"] = gid
        label = str(name or "").strip() or self._next_group_name()
        self.groups[gid] = {"name": label}
        self._dirty = True
        self._emit()
        self.selection_changed.emit()
        return True

    def ungroup_selected(self):
        ids = self.expand_group_ids(list(self.selected_ids))
        if not ids:
            return
        self.push_undo()
        cleared: set[str] = set()
        for widget_id in ids:
            item = self.widget_by_id(widget_id)
            if item:
                gid = str(item.get("group") or "").strip()
                if gid:
                    cleared.add(gid)
                item["group"] = ""
        for gid in cleared:
            if not self._group_has_members(gid):
                self.groups.pop(gid, None)
        self._dirty = True
        self._emit()
        self.selection_changed.emit()

    def _map_group_id(self, old_group: str, group_map: dict[str, str], name_suffix: str = " copy") -> str:
        """Remap a group id for duplicate/paste and register a display name."""
        old_group = str(old_group or "").strip()
        if not old_group:
            return ""
        if old_group in group_map:
            return group_map[old_group]
        new_id = _new_id()
        group_map[old_group] = new_id
        meta = self.groups.get(old_group) or {}
        name = str(meta.get("name") or "").strip()
        if name:
            self.groups[new_id] = {"name": f"{name}{name_suffix}"}
        else:
            self.groups[new_id] = {"name": self._next_group_name()}
        return new_id

    def _next_group_name(self) -> str:
        used = {str(meta.get("name") or "") for meta in self.groups.values()}
        index = 1
        while f"Group {index}" in used:
            index += 1
        return f"Group {index}"

    def _group_has_members(self, group_id: str, page_id: str | None = None) -> bool:
        gid = str(group_id or "").strip()
        if not gid:
            return False
        pages = [self.page_by_id(page_id)] if page_id else self.pages
        for page in pages:
            if page is None:
                continue
            for item in page.get("widgets") or []:
                if str(item.get("group") or "").strip() == gid:
                    return True
        return False

    def _ensure_group_registry_from_widgets(self):
        """Register any widget group ids missing from the name map."""
        seen: set[str] = set()
        for page in self.pages:
            for item in page.get("widgets") or []:
                gid = str(item.get("group") or "").strip()
                if not gid or gid in seen:
                    continue
                seen.add(gid)
                if gid not in self.groups:
                    self.groups[gid] = {"name": self._next_group_name()}

    def _prune_group_registry(self):
        live = set()
        for page in self.pages:
            for item in page.get("widgets") or []:
                gid = str(item.get("group") or "").strip()
                if gid:
                    live.add(gid)
        for gid in list(self.groups):
            if gid not in live:
                self.groups.pop(gid, None)

    def group_display_name(self, group_id: str) -> str:
        gid = str(group_id or "").strip()
        meta = self.groups.get(gid) or {}
        name = str(meta.get("name") or "").strip()
        return name or "Group"

    def set_group_name(self, group_id: str, name: str) -> bool:
        gid = str(group_id or "").strip()
        if not gid:
            return False
        label = str(name or "").strip() or "Group"
        current = self.groups.get(gid) or {}
        if str(current.get("name") or "") == label and gid in self.groups:
            return False
        self.groups[gid] = {"name": label}
        self._dirty = True
        self._emit()
        return True

    def list_named_groups(self, page_id: str | None = None) -> list[dict[str, Any]]:
        """Groups that have at least one widget on the page (active page if omitted)."""
        page = self.page_by_id(page_id) if page_id else self.active_page()
        if page is None:
            return []
        found: dict[str, int] = {}
        for item in page.get("widgets") or []:
            gid = str(item.get("group") or "").strip()
            if not gid:
                continue
            found[gid] = found.get(gid, 0) + 1
        rows = []
        for gid, count in found.items():
            rows.append({"id": gid, "name": self.group_display_name(gid), "count": count})
        rows.sort(key=lambda r: (str(r["name"]).casefold(), r["id"]))
        return rows

    def set_control_target(self, kind: str, target_id: str | None = None, emit: bool = True) -> bool:
        kind = str(kind or "page").casefold()
        if kind not in ("page", "group", "widget"):
            kind = "page"
        tid = str(target_id or "").strip() or None
        if kind == "page":
            page = self.page_by_id(tid) if tid else self.active_page()
            if page is None:
                return False
            tid = page["id"]
        elif kind == "group":
            if not tid or not self._group_has_members(tid):
                return False
        else:
            if not tid or not self.widget_by_id(tid):
                return False
        new_target = {"kind": kind, "id": tid}
        if new_target == self.control_target:
            return False
        self.control_target = new_target
        if emit:
            self.control_target_changed.emit()
        return True

    def set_control_highlight(self, active: bool):
        """Show/hide the live-overlay cyan dashed target outline."""
        flag = bool(active)
        if bool(getattr(self, "_control_highlight", False)) == flag:
            return
        self._control_highlight = flag
        self.control_highlight_changed.emit()

    @property
    def control_highlight_active(self) -> bool:
        return bool(getattr(self, "_control_highlight", False))

    def set_mouse_reposition(self, enabled: bool):
        """Allow dragging the control target on the live overlay (session-only)."""
        flag = bool(enabled)
        if bool(getattr(self, "_mouse_reposition", False)) == flag:
            return
        self._mouse_reposition = flag
        if flag:
            self.set_control_highlight(True)
        self.mouse_reposition_changed.emit()

    @property
    def mouse_reposition_enabled(self) -> bool:
        return bool(getattr(self, "_mouse_reposition", False))

    def set_preview_show_all(self, enabled: bool):
        """When True, live windows paint all designer-visible widgets (ignore conditions).

        Used by the Overlay tab Show button so gated layouts are still visible for
        layout checks. Auto-show on profile start leaves this False.
        """
        flag = bool(enabled)
        if bool(getattr(self, "_preview_show_all", False)) == flag:
            return
        self._preview_show_all = flag
        self._emit()

    @property
    def preview_show_all(self) -> bool:
        return bool(getattr(self, "_preview_show_all", False))

    def _ensure_control_target(self):
        kind = str((self.control_target or {}).get("kind") or "page").casefold()
        tid = str((self.control_target or {}).get("id") or "").strip() or None
        if kind == "widget" and tid and self.widget_by_id(tid):
            self.control_target = {"kind": "widget", "id": tid}
            return
        if kind == "group" and tid and self._group_has_members(tid):
            self.control_target = {"kind": "group", "id": tid}
            return
        page = self.active_page()
        self.control_target = {"kind": "page", "id": page["id"] if page else None}

    def control_target_widget_ids(self, target: dict[str, Any] | None = None, page_id: str | None = None) -> list[str]:
        target = target if isinstance(target, dict) else self.control_target
        kind = str(target.get("kind") or "page").casefold()
        tid = str(target.get("id") or "").strip()
        page = self.page_by_id(page_id) if page_id else self.active_page()
        if kind == "widget":
            item = self.widget_by_id(tid)
            return [tid] if item else []
        if kind == "group":
            widgets = (page.get("widgets") if page else None) or self.widgets
            return [item["id"] for item in widgets if str(item.get("group") or "").strip() == tid]
        # Entire page
        widgets = (page.get("widgets") if page else None) or self.widgets
        if page and page.get("id"):
            # Prefer widgets on the targeted page when kind is page
            target_page = self.page_by_id(tid) if tid else page
            if target_page is not None:
                widgets = target_page.get("widgets") or []
        return [item["id"] for item in widgets]

    def _union_bounds_for_ids(self, ids: list[str], page_id: str | None = None) -> tuple[float, float, float, float] | None:
        left = top = None
        right = bottom = None
        for wid in ids:
            item = self.widget_by_id(wid) if not page_id else None
            if item is None and page_id:
                for candidate in self.widgets_for(page_id):
                    if candidate.get("id") == wid:
                        item = candidate
                        break
            if item is None:
                item = self.widget_by_id(wid)
            if not item or widget_is_locked(item):
                continue
            x = float(item.get("x") or 0)
            y = float(item.get("y") or 0)
            w = max(1.0, float(item.get("w") or 1))
            h = max(1.0, float(item.get("h") or 1))
            left = x if left is None else min(left, x)
            top = y if top is None else min(top, y)
            right = x + w if right is None else max(right, x + w)
            bottom = y + h if bottom is None else max(bottom, y + h)
        if left is None:
            return None
        return left, top, right - left, bottom - top

    def _translate_widget_ids(self, ids: list[str], dx: int, dy: int, page_id: str | None = None) -> bool:
        if dx == 0 and dy == 0:
            return False
        moved = False
        lookup = {item["id"]: item for item in (self.widgets_for(page_id) if page_id else self.widgets)}
        for wid in ids:
            item = lookup.get(wid) or self.widget_by_id(wid)
            if not item or widget_is_locked(item):
                continue
            item["x"] = int(item.get("x") or 0) + dx
            item["y"] = int(item.get("y") or 0) + dy
            moved = True
        return moved

    def _canvas_size_for_page(self, page: dict[str, Any] | None) -> tuple[int, int]:
        canvas = (page or {}).get("canvas") if isinstance(page, dict) else None
        canvas = canvas if isinstance(canvas, dict) else self.canvas
        try:
            w = int(canvas.get("width") or 1280)
        except TypeError, ValueError:
            w = 1280
        try:
            h = int(canvas.get("height") or 720)
        except TypeError, ValueError:
            h = 720
        return max(1, w), max(1, h)

    def _available_screen_rect(self, page: dict[str, Any] | None, hint_x: int | None = None, hint_y: int | None = None):
        from PySide6 import QtWidgets

        from .overlay_window import resolve_overlay_screen

        app = QtWidgets.QApplication.instance()
        canvas = (page or {}).get("canvas") if isinstance(page, dict) else self.canvas
        info = resolve_overlay_screen(canvas if isinstance(canvas, dict) else None)
        screen = None
        if app is not None and info is not None:
            screens = app.screens()
            index = int(info.get("index") or 0)
            if 0 <= index < len(screens):
                screen = screens[index]
        if screen is None and app is not None:
            if hint_x is not None and hint_y is not None:
                screen = app.screenAt(QtCore.QPoint(int(hint_x), int(hint_y)))
            if screen is None:
                screen = app.primaryScreen()
        if screen is None:
            return 0, 0, 1920, 1080
        geo = screen.availableGeometry()
        return int(geo.x()), int(geo.y()), int(geo.width()), int(geo.height())

    def nudge_control_target(self, dx: int, dy: int, target: dict[str, Any] | None = None) -> bool:
        target = target if isinstance(target, dict) else self.control_target
        kind = str(target.get("kind") or "page").casefold()
        if kind == "page":
            page = self.page_by_id(target.get("id")) or self.active_page()
            if page is None:
                return False
            if not is_onscreen_mode(page.get("canvas")):
                cw, ch = self._canvas_size_for_page(page)
                wx = page.get("window_x")
                wy = page.get("window_y")
                sx, sy, sw, sh = self._available_screen_rect(page, wx, wy)
                if wx is None or wy is None:
                    wx = sx + max(0, (sw - cw) // 2)
                    wy = sy + max(0, (sh - ch) // 2)
                desired_x = int(wx) + int(dx)
                desired_y = int(wy) + int(dy)
                sx, sy, sw, sh = self._available_screen_rect(page, desired_x, desired_y)
                cdx, cdy = _clamp_rect_delta(
                    float(desired_x - sx),
                    float(desired_y - sy),
                    float(cw),
                    float(ch),
                    0.0,
                    0.0,
                    float(sw),
                    float(sh),
                )
                nx = int(sx + (desired_x - sx) + cdx)
                ny = int(sy + (desired_y - sy) + cdy)
                self.record_page_position(nx, ny, page_id=page["id"], emit=False)
                self._dirty = True
                self.page_window_move_requested.emit(page["id"], nx, ny)
                self._emit_geometry()
                return True
        ids = self.control_target_widget_ids(target)
        if not ids:
            return False
        page = self.active_page()
        if kind == "page":
            page = self.page_by_id(target.get("id")) or page
        bounds = self._union_bounds_for_ids(ids, page_id=page["id"] if page else None)
        if bounds is None:
            return False
        cw, ch = self._canvas_size_for_page(page)
        cdx, cdy = _clamp_rect_delta(bounds[0], bounds[1], bounds[2], bounds[3], float(dx), float(dy), float(cw), float(ch))
        if not self._translate_widget_ids(ids, cdx, cdy, page_id=page["id"] if page else None):
            return False
        self._dirty = True
        self._emit_geometry()
        return True

    def anchor_target(self, anchor: str, target: dict[str, Any] | None = None) -> bool:
        """Align the control target to an anchor. Windowed pages emit page_window_move_requested."""
        anchor = normalize_anchor_key(anchor)
        target = target if isinstance(target, dict) else self.control_target
        kind = str(target.get("kind") or "page").casefold()
        self._last_anchor = anchor

        if kind == "page":
            page = self.page_by_id(target.get("id")) or self.active_page()
            if page is None:
                return False
            if not is_onscreen_mode(page.get("canvas")):
                return self._anchor_windowed_page(page, anchor)

        ids = self.control_target_widget_ids(target)
        if not ids:
            return False
        page = self.active_page()
        if kind == "page":
            page = self.page_by_id(target.get("id")) or page
        bounds = self._union_bounds_for_ids(ids, page_id=page["id"] if page else None)
        if bounds is None:
            return False
        x, y, w, h = bounds
        cw, ch = self._canvas_size_for_page(page)
        ax, ay = _anchor_point_on_rect(x, y, w, h, anchor)
        rx, ry = _anchor_point_on_rect(0.0, 0.0, float(cw), float(ch), anchor)
        dx, dy = rx - ax, ry - ay
        cdx, cdy = _clamp_rect_delta(x, y, w, h, dx, dy, float(cw), float(ch))
        if not self._translate_widget_ids(ids, cdx, cdy, page_id=page["id"] if page else None):
            return False
        self._dirty = True
        self._emit()
        return True

    def _anchor_windowed_page(self, page: dict[str, Any], anchor: str) -> bool:
        cw, ch = self._canvas_size_for_page(page)
        wx = page.get("window_x")
        wy = page.get("window_y")
        sx, sy, sw, sh = self._available_screen_rect(page, wx, wy)
        if wx is None or wy is None:
            wx = sx + max(0, (sw - cw) // 2)
            wy = sy + max(0, (sh - ch) // 2)
        ax, ay = _anchor_point_on_rect(float(wx), float(wy), float(cw), float(ch), anchor)
        rx, ry = _anchor_point_on_rect(float(sx), float(sy), float(sw), float(sh), anchor)
        desired_x = float(wx) + (rx - ax)
        desired_y = float(wy) + (ry - ay)
        cdx, cdy = _clamp_rect_delta(
            float(desired_x - sx),
            float(desired_y - sy),
            float(cw),
            float(ch),
            0.0,
            0.0,
            float(sw),
            float(sh),
        )
        nx = int(sx + (desired_x - sx) + cdx)
        ny = int(sy + (desired_y - sy) + cdy)
        self.record_page_position(nx, ny, page_id=page["id"], emit=False)
        self._dirty = True
        self.page_window_move_requested.emit(page["id"], nx, ny)
        self._emit()
        return True

    def cycle_anchor(self, target: dict[str, Any] | None = None) -> str:
        current = normalize_anchor_key(self._last_anchor)
        try:
            index = ANCHOR_KEYS.index(current)
        except ValueError:
            index = -1
        nxt = ANCHOR_KEYS[(index + 1) % len(ANCHOR_KEYS)]
        self.anchor_target(nxt, target=target)
        return nxt

    def active_visibility_override(self, item: dict[str, Any] | None) -> bool | None:
        """Forced show/hide while the visibility rule's inputs are unchanged."""
        if not item:
            return None
        wid = item.get("id")
        entry = self._visibility_overrides.get(wid)
        if not entry:
            return None
        from .bindings import visibility_rule_signature

        forced, signature = entry
        if signature != visibility_rule_signature(item):
            self._visibility_overrides.pop(wid, None)
            return None
        return bool(forced)

    def clear_visibility_overrides(self, widget_ids: list | None = None) -> None:
        if widget_ids is None:
            self._visibility_overrides.clear()
            return
        for wid in widget_ids:
            item = self.widget_by_id(wid)
            self._visibility_overrides.pop(item.get("id") if item else wid, None)

    def set_runtime_enabled(self, widget_ids, enabled):
        changed = False
        for wid in widget_ids:
            if self.widget_by_id(wid) is not None and self._enabled_overrides.get(wid) != enabled:
                self._enabled_overrides[wid] = enabled
                changed = True
        if changed:
            from .bindings import OverlayValueBus

            OverlayValueBus().refresh()

    def clear_enabled_overrides(self):
        self._enabled_overrides.clear()

    def set_runtime_visibility(self, widget_ids: list[str], visible: bool, *, page_id: str | None = None) -> bool:
        """Show or hide widgets on the live overlay only.

        Does not change the editor Visible flag and does not mark the profile dirty.
        When a visibility rule currently disagrees, the choice holds until that
        rule's button, state, mode, or variable changes. With no rule, it holds
        until toggled again or the profile stops.
        """
        from .bindings import visibility_rule_signature, widget_conditions_match, widget_visibility_input_active

        desired = bool(visible)
        changed = False
        for wid in widget_ids:
            item = self.live_widget(self.widget_by_id(wid, page_id), page_id)
            if not item:
                continue
            key = item.get("id")
            natural = (
                bool(item.get("visible", True))
                and widget_visibility_input_active(item)
                and widget_conditions_match(item)
            )
            if desired == natural:
                if self._visibility_overrides.pop(key, None) is not None:
                    changed = True
                continue
            entry = (desired, visibility_rule_signature(item))
            if self._visibility_overrides.get(key) != entry:
                self._visibility_overrides[key] = entry
                changed = True
        if changed:
            try:
                from .bindings import OverlayValueBus

                OverlayValueBus().refresh()
            except Exception:
                pass
        return changed

    def set_widgets_visible(self, widget_ids: list[str], visible: bool) -> bool:
        flag = bool(visible)
        changed = False
        cleared = False
        for wid in widget_ids:
            item = self.widget_by_id(wid)
            if not item:
                continue
            if self._visibility_overrides.pop(item.get("id"), None) is not None:
                cleared = True
            if bool(item.get("visible", True)) == flag:
                continue
            item["visible"] = flag
            changed = True
        if changed:
            self._dirty = True
        if changed or cleared:
            self._emit()
            if cleared:
                try:
                    from .bindings import OverlayValueBus

                    OverlayValueBus().refresh()
                except Exception:
                    pass
        return changed

    def set_group_widgets_visible(self, group_id: str, visible: bool, page_id: str | None = None) -> bool:
        ids = []
        widgets = self.widgets_for(page_id) if page_id else self.widgets
        gid = str(group_id or "").strip()
        for item in widgets:
            if str(item.get("group") or "").strip() == gid:
                ids.append(item["id"])
        return self.set_widgets_visible(ids, visible)

    def set_selection(self, ids: list[str], additive: bool = False):
        ids = [i for i in ids if self.widget_by_id(i)]
        if additive:
            merged = list(self.selected_ids)
            for i in ids:
                if i in merged:
                    merged.remove(i)
                else:
                    merged.append(i)
            new_ids = merged
        else:
            new_ids = ids
        if new_ids == list(self.selected_ids):
            return
        self.selected_ids = new_ids
        self.selection_changed.emit()

    def primary_selection(self) -> dict[str, Any] | None:
        if not self.selected_ids:
            return None
        return self.widget_by_id(self.selected_ids[-1])

    def bring_forward(self):
        self._shift_z_order(1)

    def send_backward(self):
        self._shift_z_order(-1)

    def _shift_z_order(self, delta: int):
        """Move selected widgets one paint-order step without hopping other selected items."""
        if not self.selected_ids:
            return
        selected = set(self.selected_ids)
        ordered = self.sorted_widgets()
        if len(ordered) < 2:
            return
        moved = False
        if delta > 0:
            for i in range(len(ordered) - 2, -1, -1):
                if ordered[i]["id"] in selected and ordered[i + 1]["id"] not in selected:
                    ordered[i], ordered[i + 1] = ordered[i + 1], ordered[i]
                    moved = True
        else:
            for i in range(1, len(ordered)):
                if ordered[i]["id"] in selected and ordered[i - 1]["id"] not in selected:
                    ordered[i], ordered[i - 1] = ordered[i - 1], ordered[i]
                    moved = True
        if not moved:
            return
        self.push_undo()
        for z, item in enumerate(ordered):
            item["z"] = z
        self._set_active_widgets(ordered)
        self._dirty = True
        self._emit()
        self.selection_changed.emit()

    def hit_test(self, x: float, y: float, page_id: str | None = None, *, live: bool = False) -> dict[str, Any] | None:
        from .bindings import widget_is_live_visible
        from .widgets import widget_contains_point

        widgets = self.sorted_widgets(page_id)
        if live:
            widgets = self.live_widgets(widgets, page_id)
        for item in reversed(widgets):
            if live and item.get("type") == "svg":
                continue
            if not (widget_is_live_visible(item) if live else item.get("visible", True)):
                continue
            if widget_contains_point(item, x, y):
                return item
        return None

    def widgets_in_rect(self, x: float, y: float, w: float, h: float) -> list[str]:
        from .widgets import widget_rotated_bounds

        x2, y2 = x + w, y + h
        x, x2 = min(x, x2), max(x, x2)
        y, y2 = min(y, y2), max(y, y2)
        ids = []
        for item in self.widgets:
            bounds = widget_rotated_bounds(item)
            if bounds.right() >= x and bounds.left() <= x2 and bounds.bottom() >= y and bounds.top() <= y2:
                ids.append(item["id"])
        return ids

    def snap_value(self, value: float) -> int:
        if not self.canvas.get("snap_to_grid"):
            return int(round(value))
        grid = max(1, int(self.canvas.get("grid_size", 8)))
        return int(round(value / grid) * grid)

    def guide_by_id(self, guide_id: str) -> dict[str, Any] | None:
        for guide in self.canvas.get("guides") or []:
            if guide.get("id") == guide_id:
                return guide
        return None

    def add_guide(self, axis: str, position: float = 0.5, color: str | None = None) -> dict[str, Any]:
        self.push_undo()
        axis = "h" if str(axis).casefold().startswith("h") else "v"
        pos = max(0.0, min(1.0, float(position)))
        existing = [float(g.get("position") or 0) for g in (self.canvas.get("guides") or []) if g.get("axis") == axis]
        if any(abs(pos - other) < 0.005 for other in existing):
            for candidate in (0.25, 0.75, 0.33, 0.67, 0.1, 0.9, 0.4, 0.6):
                if not any(abs(candidate - other) < 0.005 for other in existing):
                    pos = candidate
                    break
        guide = {
            "id": _new_id(),
            "axis": axis,
            "position": pos,
            "color": color or DEFAULT_GUIDE_COLOR,
        }
        self.canvas.setdefault("guides", []).append(guide)
        self._dirty = True
        self._emit()
        return guide

    def remove_guide(self, guide_id: str):
        guides = list(self.canvas.get("guides") or [])
        next_guides = [g for g in guides if g.get("id") != guide_id]
        if len(next_guides) == len(guides):
            return
        self.push_undo()
        self.canvas["guides"] = next_guides
        self._dirty = True
        self._emit()

    def update_guide(self, guide_id: str, **fields):
        guide = self.guide_by_id(guide_id)
        if not guide:
            return
        if "position" in fields:
            try:
                pos = float(fields["position"])
            except TypeError, ValueError:
                pos = float(guide.get("position") or 0.5)
            if pos > 1.0:
                pos = pos / 100.0
            guide["position"] = max(0.0, min(1.0, pos))
        if "color" in fields and fields["color"]:
            guide["color"] = str(fields["color"])
        if "axis" in fields:
            axis = str(fields["axis"]).casefold()
            guide["axis"] = "h" if axis.startswith("h") else "v"
        self._dirty = True
        self._emit()

    def _widget_snap_targets(self, exclude_ids: set[str] | None = None) -> tuple[list[float], list[float]]:
        """X and Y snap lines from other widgets (left/center/right and top/middle/bottom)."""
        from .widgets import widget_alignment_bounds

        exclude = {str(i) for i in (exclude_ids or set())}
        vertical: list[float] = []
        horizontal: list[float] = []
        for item in self.widgets:
            wid = str(item.get("id") or "")
            if not wid or wid in exclude:
                continue
            if not item.get("visible", True):
                continue
            try:
                bounds = widget_alignment_bounds(item)
            except Exception:
                continue
            if bounds.isNull() or bounds.width() <= 0 or bounds.height() <= 0:
                continue
            vertical.extend([bounds.left(), bounds.center().x(), bounds.right()])
            horizontal.extend([bounds.top(), bounds.center().y(), bounds.bottom()])
        return vertical, horizontal

    def snap_geom_to_guides(
        self,
        x: float,
        y: float,
        w: float,
        h: float,
        x_edges: tuple[str, ...] | None = None,
        y_edges: tuple[str, ...] | None = None,
        mode: str = "move",
        previous: tuple[float, float, float, float] | None = None,
        exclude_ids: set[str] | None = None,
        insets: tuple[float, float, float, float] | None = None,
    ) -> tuple[float, float, float, float]:
        guides = self.canvas.get("guides") or []
        snap_widgets = bool(self.canvas.get("snap_to_widgets", True))
        self.active_snap_lines = []
        if not guides and not snap_widgets:
            return x, y, w, h
        cw = max(1.0, float(self.canvas.get("width") or 1280))
        ch = max(1.0, float(self.canvas.get("height") or 720))
        threshold = float(max(8, int(self.canvas.get("grid_size") or 8)))
        if x_edges is None:
            x_edges = ("left", "center", "right")
        if y_edges is None:
            y_edges = ("top", "center", "bottom")
        vertical = [float(g.get("position") or 0) * cw for g in guides if g.get("axis") == "v"]
        horizontal = [float(g.get("position") or 0) * ch for g in guides if g.get("axis") == "h"]
        widget_v: list[float] = []
        widget_h: list[float] = []
        if snap_widgets:
            if exclude_ids is None:
                exclude_ids = {str(i) for i in self.selected_ids}
            widget_v, widget_h = self._widget_snap_targets(exclude_ids)
            vertical.extend(widget_v)
            horizontal.extend(widget_h)

        def _best(current: dict[str, float], targets: list[float], previous: dict[str, float] | None = None):
            # Engage when approaching a line; release after 1px away so one arrow key
            # or a tiny mouse nudge can leave a magnet without fighting the threshold.
            engage = threshold
            release = 1.0
            best_dist = engage + 1.0
            best = None
            for name, value in current.items():
                for target in targets:
                    dist = abs(value - target)
                    if dist < best_dist:
                        best_dist = dist
                        best = (name, target)
            if best is None:
                return None
            if previous is None:
                return best if best_dist <= engage else None
            name, target = best
            old = previous.get(name)
            new = current.get(name)
            if old is None or new is None:
                return best
            # Break free as soon as we move away from the locked line by `release`.
            if abs(old - target) <= 0.51 and abs(new - target) >= release and abs(new - target) > abs(old - target) + 0.01:
                return None
            # Also break if the nearest line is a different one we're leaving past release.
            if abs(new - target) > abs(old - target) + 0.01 and abs(new - target) >= release:
                return None
            return best

        crop_l, crop_t, crop_r, crop_b = (0.0, 0.0, 0.0, 0.0)
        if insets:
            crop_l, crop_t, crop_r, crop_b = (float(v or 0) for v in insets)

        x_map = {}
        if "left" in x_edges:
            x_map["left"] = x + crop_l
        if "center" in x_edges:
            x_map["center"] = x + (w + crop_l - crop_r) / 2.0
        if "right" in x_edges:
            x_map["right"] = x + w - crop_r
        prev_x = None
        if previous is not None:
            px, py, pw, ph = previous
            prev_x = {}
            if "left" in x_edges:
                prev_x["left"] = px + crop_l
            if "center" in x_edges:
                prev_x["center"] = px + (pw + crop_l - crop_r) / 2.0
            if "right" in x_edges:
                prev_x["right"] = px + pw - crop_r
        hit = _best(x_map, vertical, prev_x) if vertical else None
        if hit:
            edge, target = hit
            if any(abs(float(target) - t) < 0.05 for t in widget_v):
                self.active_snap_lines.append(("v", float(target)))
            if mode == "resize":
                if edge == "left":
                    right = x + w
                    x = target - crop_l
                    w = max(8.0, right - x)
                elif edge == "right":
                    w = max(8.0, target - x + crop_r)
                elif edge == "center":
                    x = target - (w + crop_l - crop_r) / 2.0
            else:
                if edge == "left":
                    x = target - crop_l
                elif edge == "right":
                    x = target - (w - crop_r)
                else:
                    x = target - (w + crop_l - crop_r) / 2.0

        y_map = {}
        if "top" in y_edges:
            y_map["top"] = y + crop_t
        if "center" in y_edges:
            y_map["center"] = y + (h + crop_t - crop_b) / 2.0
        if "bottom" in y_edges:
            y_map["bottom"] = y + h - crop_b
        prev_y = None
        if previous is not None:
            px, py, pw, ph = previous
            prev_y = {}
            if "top" in y_edges:
                prev_y["top"] = py + crop_t
            if "center" in y_edges:
                prev_y["center"] = py + (ph + crop_t - crop_b) / 2.0
            if "bottom" in y_edges:
                prev_y["bottom"] = py + ph - crop_b
        hit = _best(y_map, horizontal, prev_y) if horizontal else None
        if hit:
            edge, target = hit
            if any(abs(float(target) - t) < 0.05 for t in widget_h):
                self.active_snap_lines.append(("h", float(target)))
            if mode == "resize":
                if edge == "top":
                    bottom = y + h
                    y = target - crop_t
                    h = max(8.0, bottom - y)
                elif edge == "bottom":
                    h = max(8.0, target - y + crop_b)
                elif edge == "center":
                    y = target - (h + crop_t - crop_b) / 2.0
            else:
                if edge == "top":
                    y = target - crop_t
                elif edge == "bottom":
                    y = target - (h - crop_b)
                else:
                    y = target - (h + crop_t - crop_b) / 2.0
        return x, y, w, h

    def snap_selection_to_guides(self, previous: tuple[float, float, float, float] | None = None):
        primary = self.primary_selection()
        if not primary or widget_is_locked(primary):
            return
        from .widgets import widget_alignment_bounds

        bounds = widget_alignment_bounds(primary)
        prev_box = None
        if previous is not None:
            shifted = bounds.translated(
                float(previous[0]) - float(primary["x"]),
                float(previous[1]) - float(primary["y"]),
            )
            prev_box = (shifted.x(), shifted.y(), shifted.width(), shifted.height())
        nx, ny, nw, nh = self.snap_geom_to_guides(
            bounds.x(),
            bounds.y(),
            bounds.width(),
            bounds.height(),
            mode="move",
            previous=prev_box,
        )
        dx = int(round(nx - bounds.x()))
        dy = int(round(ny - bounds.y()))
        if dx == 0 and dy == 0:
            return
        for widget_id in self.selected_ids:
            item = self.widget_by_id(widget_id)
            if not item or widget_is_locked(item):
                continue
            item["x"] = int(item["x"]) + dx
            item["y"] = int(item["y"]) + dy

    def move_selected(self, dx: int, dy: int, snap: bool = True):
        if not self.selected_ids:
            return
        primary = self.primary_selection()
        previous = None
        if primary:
            previous = (float(primary["x"]), float(primary["y"]), float(primary["w"]), float(primary["h"]))
        moved = False
        for widget_id in self.selected_ids:
            item = self.widget_by_id(widget_id)
            if not item or widget_is_locked(item):
                continue
            nx = item["x"] + dx
            ny = item["y"] + dy
            item["x"] = self.snap_value(nx) if snap else int(nx)
            item["y"] = self.snap_value(ny) if snap else int(ny)
            moved = True
        if not moved:
            return
        if snap:
            self.snap_selection_to_guides(previous=previous)
        self._dirty = True
        self._emit_geometry()

    def apply_widget_update(self, widget_id: str, **fields):
        item = self.widget_by_id(widget_id)
        if not item:
            return
        previous = None
        style_fields = fields.get("style") or {}
        if "keys" in fields or {"button_design", "selector_labels"} & style_fields.keys():
            from .widget_outputs import update_widget_triggers, widget_triggers

            previous = {trigger.key: trigger.input_type for trigger in widget_triggers(item)}
        for key, value in fields.items():
            if key == "style":
                item["style"].update(value)
                if item.get("type") == "custom_gauge" and "gauge" in value:
                    from .gauges import normalize_gauge

                    item["style"]["gauge"] = normalize_gauge(value["gauge"])
                if item.get("type") == "custom_button" and "button_design" in value:
                    from .custom_button import normalize_custom_button

                    item["style"]["button_design"] = normalize_custom_button(value["button_design"])
                if item.get("type") == "selector_knob" and "selector_labels" in value:
                    item["bindings"] = normalize_switch_bindings(item, item["bindings"])
                if item.get("type") in ("switch_4way", "switch_2way") and "switch_appearance" in (value or {}):
                    item["style"]["switch_appearance"] = normalize_switch_appearance(item["style"].get("switch_appearance"))
                _refresh_font_scale_base(item, value)
            elif key in ("binding", "binding_y", "binding_z"):
                item.setdefault(key, default_binding()).update(value)
            elif key in WIDGET_STATE_BINDINGS:
                item[key] = normalize_toggle_binding(value)
                if key == "visibility_binding":
                    self._visibility_overrides.pop(widget_id, None)
            elif key == "bindings" and isinstance(value, dict):
                current = dict(item.get("bindings") or {})
                for position, fields in value.items():
                    entry = normalize_toggle_binding(current.get(position))
                    if isinstance(fields, dict):
                        entry.update(fields)
                        entry = normalize_toggle_binding(entry)
                    current[position] = entry
                item["bindings"] = normalize_switch_bindings(item, current)
            elif key == "visibility":
                item["visibility"] = normalize_visibility(value)
            elif key == "blink":
                item["blink"] = normalize_blink(value)
            elif key == "name":
                item["name"] = str(value or "")
            elif key == "locked":
                item["locked"] = bool(value)
            elif key == "visible":
                item["visible"] = bool(value)
                self._visibility_overrides.pop(item.get("id"), None)
            elif key == "series":
                item["series"] = normalize_graph_series(value)
            elif key == "keys":
                item["keys"] = normalize_overlay_keys(value)
            elif key == "stats":
                item["stats"] = normalize_stat_series(value, (item.get("style") or {}).get("stat") or "time")
            elif key == "ocr_rules":
                item["ocr_rules"] = normalize_ocr_rules(value)
            elif key == "led_inputs":
                item["led_inputs"] = normalize_led_inputs(value)
            elif key == "rotation":
                from .widgets import normalize_rotation

                item["rotation"] = normalize_rotation(value)
            elif key == "crop":
                from .widgets import clamp_crop

                raw = value if isinstance(value, dict) else {}
                left, top, right, bottom = clamp_crop(
                    item.get("w"),
                    item.get("h"),
                    raw.get("l"),
                    raw.get("t"),
                    raw.get("r"),
                    raw.get("b"),
                )
                if left == top == right == bottom == 0:
                    item.pop("crop", None)
                else:
                    item["crop"] = {"l": left, "t": top, "r": right, "b": bottom}
            else:
                item[key] = value
        if previous is not None:
            update_widget_triggers(item, previous)
        self._dirty = True
        self._emit()

    def apply_widget_updates(self, ids: list[str], **fields):
        ids = [i for i in ids if self.widget_by_id(i)]
        if not ids:
            return
        if len(ids) == 1:
            self.apply_widget_update(ids[0], **fields)
            return
        self._suspend += 1
        try:
            for widget_id in ids:
                self.apply_widget_update(widget_id, **fields)
        finally:
            self._suspend = max(0, self._suspend - 1)
            self._dirty = True
            self._emit()

    def selected_widgets(self) -> list[dict[str, Any]]:
        items = []
        seen = set()
        for widget_id in self.selected_ids:
            if widget_id in seen:
                continue
            item = self.widget_by_id(widget_id)
            if item:
                items.append(item)
                seen.add(widget_id)
        return items

    def default_path(self) -> str | None:
        return overlay_path_for_profile()

    def belongs_to_profile(self, profile=None) -> bool:
        path = profile_xml_path(profile)
        if not path:
            return self._profile_key is None
        if not self._profile_key:
            return False
        return _same_profile_path(self._profile_key, path)

    def read_stored_layout(self, profile=None, dest_xml: str | None = None) -> dict[str, Any] | None:
        """Overlay dict from the profile JSON, or None."""
        profile = profile or gremlin.shared_state.current_profile
        path = dest_xml or profile_xml_path(profile) or self._profile_key
        config_path = profile_json_path(profile, dest_xml=path)
        if not config_path or not os.path.isfile(config_path):
            return None
        try:
            with open(config_path, "r", encoding="utf-8") as handle:
                loaded = json.load(handle) or {}
            if not isinstance(loaded, dict):
                return None
            candidate = loaded.get(OVERLAY_CONFIG_KEY)
            return candidate if isinstance(candidate, dict) else None
        except Exception as err:
            syslog.warning(f"OBS OVERLAY: profile overlay read failed: {err}")
            return None

    def read_profile_layout(self, profile):
        """Read the effective sidecar layout without editing it."""
        data = None
        if profile is not None:
            try:
                cfg = profile._readConfig(force=True) or {}
                candidate = cfg.get(OVERLAY_CONFIG_KEY)
                if isinstance(candidate, dict):
                    data = candidate
            except Exception as err:
                syslog.warning(f"OBS OVERLAY: profile overlay read failed: {err}")
        if not isinstance(data, dict) or not (data.get("pages") or data.get("widgets") or data.get("canvas")):
            data = self.read_stored_layout(profile)
        # Prefer a newer *.overlay.json export/sidecar if profile.json is stale.
        # update_sidecar used to write only that file; load reads profile.json.
        legacy = self._read_json_file(overlay_path_for_profile(profile))
        if isinstance(legacy, dict) and _overlay_payload_has_content(legacy):
            if not _overlay_payload_has_content(data):
                data = legacy
            else:
                try:
                    legacy_ts = float(legacy.get("saved_at") or 0)
                    data_ts = float((data or {}).get("saved_at") or 0)
                except TypeError, ValueError:
                    legacy_ts, data_ts = 0.0, 0.0
                if legacy_ts > data_ts + 0.01:
                    syslog.info(f"OBS OVERLAY: adopting newer layout from .overlay.json (sidecar {legacy_ts:g} > profile {data_ts:g})")
                    data = legacy
        return data

    def load_for_profile(self, profile=None) -> bool:
        profile = profile or gremlin.shared_state.current_profile
        self._undo.clear()
        self._redo.clear()
        self.selected_ids = []
        try:
            from .sys_stats import ManualCounterTracker

            ManualCounterTracker().clear()
        except Exception:
            pass
        path = profile_xml_path(profile)
        json_path = profile_json_path(profile)
        loaded_layout = getattr(profile, "overlay_layout_at_load", None)
        data = loaded_layout if loaded_layout is not None else self.read_profile_layout(profile)
        if isinstance(data, dict) and (data.get("pages") or data.get("widgets") or data.get("canvas")):
            self._profile_key = path
            self._path = json_path
            self.from_dict(data, profile_path=path)
            self.sync_identity_refs(emit=False)
            self._dirty = False
            try:
                from .overlay_input import restore_overlay_mappings_from_widgets

                if loaded_layout is None and profile is not None:
                    restore_overlay_mappings_from_widgets(self, profile=profile, prefer_native=True)
            except Exception as err:
                syslog.warning(f"OBS OVERLAY: restore mappings failed: {err}")
            self._undo.clear()
            self._redo.clear()
            return True
        # Keep an in-memory draft only when this scene never belonged to a saved
        # profile and the current profile is still unsaved. After File → New
        # (or leaving a saved profile), clear so the Overlay tab does not keep
        # showing the previous layout under "Unsaved profile".
        previous_key = self._profile_key
        if not path and not previous_key and (self._dirty or _overlay_payload_has_content(self.to_dict())):
            return False
        self._profile_key = path
        self._path = json_path
        self._reset_default_pages(emit=True)
        self._dirty = False
        return False

    def load(self, path: str, *, replace: bool = True) -> bool:
        try:
            with open(path, "r", encoding="utf-8") as handle:
                data = json.load(handle)
            self.import_layout(data, replace=replace)
            return True
        except Exception as err:
            syslog.error(f"OBS OVERLAY: failed to load layout {path}: {err}")
            return False

    def _append_layout(self, data: dict, *, restore_mappings=True):
        from .overlay_input import remap_overlay_mapping, restore_overlay_mappings_from_widgets
        from .widget_outputs import legacy_output_layout, remap_widget_outputs

        pages = self._layout_pages(data)
        if not pages:
            raise ValueError("The overlay layout contains no pages.")

        page_ids = {page["id"] for page in self.pages}
        widget_ids = {widget["id"] for page in self.pages for widget in page["widgets"]}
        groups = normalize_group_registry(data.get("groups"))
        occupied_groups = self.groups.keys() | {widget["group"] for page in self.pages for widget in page["widgets"]}
        group_remap = {key: _new_id() for key in occupied_groups if key and key in groups}
        page_remap = {}
        widget_remap = {}
        renamed_widgets = set()
        active_import = None
        for page in pages:
            page_id = page["id"]
            if page_id in page_ids:
                page["id"] = _new_id()
            page_remap.setdefault(page_id, page["id"])
            page_ids.add(page["id"])
            if page_id == data.get("active_page_id") and active_import is None:
                active_import = page["id"]
            for widget in page["widgets"]:
                widget_id = widget["id"]
                if not widget_id or widget_id in widget_ids:
                    widget["id"] = _new_id()
                    renamed_widgets.add(widget["id"])
                if widget_id:
                    widget_remap.setdefault(widget_id, widget["id"])
                widget_ids.add(widget["id"])
                group_id = widget["group"]
                if group_id and group_id in occupied_groups:
                    if group_id not in group_remap:
                        group_remap[group_id] = _new_id()
                    widget["group"] = group_remap[group_id]

        variables_by_name = {row["name"].casefold(): row for row in self.variables}
        variable_ids = {row["id"] for row in self.variables}
        new_variables = []
        variable_remap = {}
        for variable in normalize_overlay_variables(data.get("variables")):
            original_id = variable["id"]
            existing = variables_by_name.get(variable["name"].casefold())
            if existing is not None:
                variable_remap[original_id] = existing["id"]
                continue
            if original_id in variable_ids:
                variable["id"] = _new_id()
                variable_remap[original_id] = variable["id"]
            variable_ids.add(variable["id"])
            new_variables.append(variable)

        page_remap = {old: new for old, new in page_remap.items() if old != new}
        widget_remap = {old: new for old, new in widget_remap.items() if old != new}
        remaps = {"page": page_remap, "group": group_remap, "widget": widget_remap}
        remap_actions = any(remaps.values())
        for page in pages:
            for widget in page["widgets"]:
                target_page = web_button_target(widget)
                if target_page in page_remap:
                    widget["style"]["web_target_page_id"] = page_remap[target_page]
                saved_target = widget["style"].get("disabled_web_target_page_id")
                if isinstance(saved_target, str) and saved_target in page_remap:
                    widget["style"]["disabled_web_target_page_id"] = page_remap[saved_target]
                for condition in widget["visibility"]["conditions"]:
                    if condition["variable_id"] in variable_remap:
                        condition["variable_id"] = variable_remap[condition["variable_id"]]
                widget_id = widget["id"]
                renamed = widget_id in renamed_widgets
                if remap_actions or renamed:
                    remap_widget_outputs(widget, remaps, renamed=renamed)
                    remap_overlay_mapping(widget, remaps, input_id=widget_id if renamed else None)
                    for rule in widget["ocr_rules"]:
                        input_id = ocr_rule_input_id(widget_id, rule["id"]) if renamed else None
                        remap_overlay_mapping(rule, remaps, input_id=input_id)

        for page in pages:
            page["name"] = self._unique_page_name(page["name"])
            self.pages.append(page)
        self.groups.update({group_remap.get(key, key): value for key, value in groups.items()})
        self._ensure_group_registry_from_widgets()
        self.variables.extend(new_variables)
        self.variables.sort(key=lambda row: row["name"].casefold())
        self.set_active_page(active_import or pages[0]["id"], emit=False)
        self._ensure_control_target()
        self.sync_identity_refs(emit=False)
        if restore_mappings:
            restore_overlay_mappings_from_widgets(self, pages=pages, migrate=legacy_output_layout(data), retry=True)
        return remaps

    def import_layout(self, data: dict, *, replace: bool = True):
        from .overlay_input import remove_overlay_input, restore_overlay_mappings_from_widgets
        from .widget_outputs import legacy_output_layout, trigger_id, widget_triggers

        def mapped_ids(pages):
            for page in pages:
                for widget in page["widgets"]:
                    for trigger in widget_triggers(widget):
                        yield trigger_id(widget, trigger.key)
                    if widget["type"] == "ocr":
                        for rule in widget["ocr_rules"]:
                            yield ocr_rule_input_id(widget["id"], rule["id"])

        if not isinstance(data, dict):
            raise ValueError("Invalid overlay layout.")
        data = strip_custom_module_paths(copy.deepcopy(data))
        if replace:
            previous = set(mapped_ids(self.pages))
            self.from_dict(data)
            self.sync_identity_refs(emit=False)
            for input_id in previous.difference(mapped_ids(self.pages)):
                remove_overlay_input(input_id)
            restore_overlay_mappings_from_widgets(self, migrate=legacy_output_layout(data), retry=True)
        else:
            self._append_layout(data)
        self._dirty = True
        self._undo.clear()
        self._redo.clear()
        if not replace:
            self._emit()
            self.selection_changed.emit()
            self.control_target_changed.emit()

    def save(self, path: str | None = None) -> bool:
        """Export to an explicit path, or persist with the GEX profile save path."""
        if path:
            try:
                from .overlay_input import sync_overlay_mappings_to_widgets

                sync_overlay_mappings_to_widgets(self)
            except Exception as err:
                syslog.warning(f"OBS OVERLAY: sync OCR/button mappings failed: {err}")
            return self._write_json_file(path, strip_custom_module_paths(self.to_dict()))
        return self.save_to_profile()

    def save_to_profile(self, profile=None, dest_xml: str | None = None) -> bool:
        """Write overlay into the profile JSON. Call only from profile save / export."""
        profile = profile or gremlin.shared_state.current_profile
        path = dest_xml or profile_xml_path(profile)
        if not path:
            syslog.warning("OBS OVERLAY: save the GEX profile first so the overlay can be stored with it")
            return False
        try:
            from .overlay_input import sync_overlay_mappings_to_widgets

            sync_overlay_mappings_to_widgets(self)
        except Exception as err:
            syslog.warning(f"OBS OVERLAY: sync OCR/button mappings failed: {err}")
        data = self.to_dict()
        from .package_media import relativize_profile_images

        relativize_profile_images(data["pages"], path)
        current = profile_xml_path(profile)
        # Prefer Profile._setConfig so we merge against the live sidecar and keep
        # _config_data in sync — a direct file write can be overwritten moments
        # later by Stream Deck / last_input using a stale in-memory cache.
        use_set_config = profile is not None and hasattr(profile, "_setConfig") and (not dest_xml or _same_profile_path(dest_xml, current))
        ok = False
        if use_set_config:
            try:
                if profile._setConfig(OVERLAY_CONFIG_KEY, copy.deepcopy(data)) is False:
                    return False
                ok = True
            except Exception as err:
                syslog.warning(f"OBS OVERLAY: profile _setConfig failed, falling back to file merge: {err}")
        if not ok:
            ok = self._persist_files(path, data)
        if ok:
            self._dirty = False
            self._profile_key = path
            self._path = gremlin.util.swap_ext(path, "json")
            if profile is not None and not use_set_config:
                cfg = getattr(profile, "_config_data", None)
                if not isinstance(cfg, dict):
                    cfg = {}
                    try:
                        profile._config_data = cfg
                    except Exception:
                        pass
                if isinstance(cfg, dict):
                    cfg[OVERLAY_CONFIG_KEY] = copy.deepcopy(data)
                    try:
                        profile._config_data_read = True
                    except Exception:
                        pass
            syslog.info(f"OBS OVERLAY: saved layout {gremlin.util.toUrl(self._path)}")
        return ok

    def _sync_runtime_into_scene(self):
        """Pull live tallies into the scene dict without writing disk."""
        try:
            from .sys_stats import ManualCounterTracker

            if ManualCounterTracker().sync_into_scene(self):
                self._dirty = True
        except Exception:
            pass

    def save_later(self):
        """Keep overlay edits in memory only — disk write happens on profile save.

        Must not call InvokeUiMethod(self.save_later): a false-negative UI-thread
        check + DirectConnection re-enters forever (RecursionError on tab switch).
        """
        if self._save_later_pending:
            return
        self._save_later_pending = True
        QtCore.QTimer.singleShot(0, self, self._save_later_run)

    def save_now(self) -> bool:
        """Sync live tallies into memory. Does not write the profile sidecar."""
        self._save_later_pending = False
        self._sync_runtime_into_scene()
        return True

    def _save_later_run(self):
        self._save_later_pending = False
        self._sync_runtime_into_scene()

    def save_owned(self) -> bool:
        """Legacy name — overlay disk writes are profile-save only."""
        return False

    def persist_owned(self) -> bool:
        """Legacy name — overlay disk writes are profile-save only."""
        return False

    def _write_json_file(self, path: str, data: dict[str, Any]) -> bool:
        try:
            folder = os.path.dirname(path)
            if folder and not os.path.isdir(folder):
                os.makedirs(folder, exist_ok=True)
            with open(path, "w", encoding="utf-8") as handle:
                json.dump(data, handle, indent=2)
            return True
        except Exception as err:
            syslog.error(f"OBS OVERLAY: failed to save layout {path}: {err}")
            return False

    def _read_json_file(self, path: str | None) -> dict[str, Any] | None:
        if not path or not os.path.isfile(path):
            return None
        try:
            with open(path, "r", encoding="utf-8") as handle:
                data = json.load(handle)
            return data if isinstance(data, dict) else None
        except Exception as err:
            syslog.warning(f"OBS OVERLAY: failed to load layout {path}: {err}")
            return None

    def _persist_files(self, profile_xml: str, data: dict[str, Any]) -> bool:
        config_path = gremlin.util.swap_ext(profile_xml, "json")
        merged: dict[str, Any] | None = {}
        if os.path.isfile(config_path):
            try:
                with open(config_path, "r", encoding="utf-8") as handle:
                    loaded = json.load(handle) or {}
                if not isinstance(loaded, dict):
                    syslog.error(f"OBS OVERLAY: profile config is not an object: {config_path}")
                    merged = None
                else:
                    merged = loaded
            except Exception as err:
                syslog.error(f"OBS OVERLAY: could not merge overlay into {config_path}: {err}")
                merged = None
        if merged is None:
            return False
        merged[OVERLAY_CONFIG_KEY] = data
        try:
            folder = os.path.dirname(config_path)
            if folder and not os.path.isdir(folder):
                os.makedirs(folder, exist_ok=True)
            if not gremlin.util.write_profile_json(config_path, merged):
                return False
            self._dirty = False
            return True
        except Exception as err:
            syslog.error(f"OBS OVERLAY: failed to write profile overlay config {config_path}: {err}")
            return False

    @property
    def dirty(self) -> bool:
        return self._dirty
