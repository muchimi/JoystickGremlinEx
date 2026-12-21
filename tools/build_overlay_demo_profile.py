"""Build the loadable Overlay Demo profile from the bundled overlay packages.

Run from the repository root with `python -m tools.build_overlay_demo_profile`.
"""

import json
import os
from copy import deepcopy
from functools import lru_cache
from pathlib import Path
from unittest.mock import patch
from uuid import NAMESPACE_URL, UUID, uuid5

from lxml import etree
from PySide6 import QtWidgets

from gremlin import base_profile, config, joystick_handling, shared_state
from gremlin.profile import ProfileConverter
from gremlin.shared_state import loopback_tab_guid
from gremlin.ui.loopback import AXIS, BUTTON, Loopback
from gremlin.ui.obs_overlay.bindings import binding_is_configured
from gremlin.ui.obs_overlay.gauges import example_gauge
from gremlin.ui.obs_overlay.model import (
    BUTTON_WIDGET_TYPES,
    OVERLAY_CONFIG_KEY,
    ROTARY_WIDGET_TYPES,
    SCENE_VERSION,
    SVG_AIRCRAFT_PRESETS,
    SELECTOR_KNOB_TYPES,
    SWITCH_WIDGET_TYPES,
    OverlayScene,
    annunciator_grid_items,
    default_binding,
    default_page,
    default_stat_entry,
    default_visibility,
    default_visibility_condition,
    new_widget,
    strip_custom_module_paths,
    web_button_target,
)
from gremlin.ui.obs_overlay.overlay_input import overlay_device_guid, restore_overlay_mappings_from_widgets
from gremlin.ui.obs_overlay.overlay_package import _export_layout, read_package
from gremlin.ui.obs_overlay.package_media import install_media, relativize_profile_images

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"
DESTINATION = EXAMPLES / "Overlay Demo Profile"
STAR_CITIZEN_PANELS = EXAMPLES.parent / "plugins" / "starcitizen" / "panels"
PACKAGES = (
    "A320 Gear and Exterior Lights", "Cessna 172 Cockpit", "Fenix A320 FCU", "Hardware Monitor",
    "Overlay Module Demo", "Thermometer API Demo", "SC Ex Example", "SC Flight Operations",
)
BG, CARD, EDGE, TEXT, MUTED, ACCENT = "#121d26", "#21323e", "#435968", "#ecf3f6", "#b1c9d5", "#f1c381"
GUARD_OPEN_WARNING = "Warning, button guard is removed"


def identity(name):
    return str(uuid5(NAMESPACE_URL, "gremlinex:overlay-demo:" + name))


def new_page(name, width=1200, height=756):
    page = default_page(name)
    page["id"] = identity(name)
    page["canvas"].update(
        width=width, height=height, capture_width=width, capture_height=height,
        background_mode="websocket", web_background_color=BG, interactive=True, snap_to_grid=False,
    )
    return page


def add(page, kind, name, x, y, w, h, label="", **style):
    item = new_widget(kind, x, y)
    item.update(id=identity(f"{page['name']}:{len(page['widgets'])}:{name}"), z=len(page["widgets"]),
                name=name, label=label, w=w, h=h)
    item["style"].update(style)
    page["widgets"].append(item)
    return item


def text(page, label, x, y, w, h, size=16, color=TEXT):
    return add(page, "label", label + " caption", x, y, w, h, label, font_size=size, font_color=color,
               show_label=True, fill="#00000000", border="#00000000", border_width=0)


def panel(page, name, x, y, w, h, fill=CARD):
    item = add(page, "label", name, x, y, w, h, fill=fill, border=EDGE, border_width=1,
               corner_radius=9, show_label=False)
    item["locked"] = True


def link(page, target, label, x, y, w, h):
    return add(page, "button", label, x, y, w, h, label, font_size=16, font_color=TEXT,
               fill="#2b4b60", fill_on="#4c738a", border="#7695a8", border_width=1,
               show_label=True, web_target_page_id=target["id"])


def page_mapping(item):
    xml = (item.get("containers") or {}).get("primary")
    if xml and etree.fromstring(xml).find(".//map_to_overlay[@overlay-action='switch_page']") is not None:
        return xml
    return None


def header(page, title, subtitle):
    panel(page, "Background", 0, 0, page["canvas"]["width"], page["canvas"]["height"], BG)
    text(page, title, 36, 18, 1128, 44, 31)
    text(page, subtitle, 36, 66, 1128, 30, 16, MUTED)


def footer(page, home):
    canvas = page["canvas"]
    width, y = canvas["width"], canvas["height"]
    canvas.update(height=y + 56, capture_height=y + 56)
    panel(page, "Demo navigation bar", 0, y, width, 56, BG)
    link(page, home, "← Demo home", 16, y + 9, 150, 37)
    text(page, "LOOPBACK DEMO  ·  Local controls and sample readings", 170, y + 9, width - 184, 37, 15, MUTED)
    next_z = max(widget["z"] for widget in page["widgets"][:-3]) + 1
    for index, item in enumerate(page["widgets"][-3:], next_z):
        item["z"] = index


class DemoControls:
    def __init__(self):
        self.device = Loopback()
        self.assigned = {}

    def bind(self, name, kind=BUTTON, start=None):
        key = kind, name
        if key not in self.assigned:
            index = self.device.add(kind, name)
            control = self.device.controls[kind][index]
            control.guid = identity(f"{kind}:{name}")
            if start is not None:
                control.start = start
            self.assigned[key] = index
        return {**default_binding(self.assigned[key]), "source": "vjoy",
                "input_type": "axis" if kind == AXIS else "button",
                "device_guid": str(self.device.device.device_guid), "device_name": "Loopback"}

    def wire(self, page, item):
        kind, name = item["type"], item["name"] or item["label"] or kind_name(item["type"])
        prefix = f"{page['name']} · {name} #{len(self.assigned) + 1}"
        if item["style"].get("svg_annunciator"):
            if item["style"].get("annunciator_button_mode") == "indicator":
                item["binding_y"] = self.bind(prefix + " / lamp", start=True)
            else:
                item["binding"] = self.bind(prefix)
                item["binding_y"] = deepcopy(item["binding"])
                # The Loopback play-sound actions supply both edges in this profile.
                item["style"].update(sound_pressed="", sound_released="", sound_on="", sound_off="")
        elif kind in SWITCH_WIDGET_TYPES:
            item["bindings"] = {slot: self.bind(f"{prefix} / {slot}") for slot in item["bindings"]}
            if kind in ROTARY_WIDGET_TYPES and kind in ("fcu_altitude_knob", "efis_baro_knob", "boeing_heading_knob"):
                item["binding_y"] = self.bind(f"{prefix} / selector", AXIS)
        elif kind in BUTTON_WIDGET_TYPES and not (web_button_target(item) or page_mapping(item)):
            item["binding"] = self.bind(prefix)
            if kind == "gps_button":
                item["binding_y"] = deepcopy(item["binding"])
        elif kind in ("axis_paddle", "axis_fader", "axis_bar", "history", "speed_tape", "altitude_tape", "heading_tape"):
            item["binding"] = self.bind(prefix, AXIS, 0.24)
        elif kind in ("axis_stick_circle", "axis_stick_square"):
            item["binding"] = self.bind(prefix + " X", AXIS)
            item["binding_y"] = self.bind(prefix + " Y", AXIS)

    def gauge(self, page, item):
        for index, needle in enumerate(item["style"]["gauge"]["needles"], 1):
            old = needle["binding"]
            if old["source"].startswith("clock_"):
                continue
            low, high = needle["input_min"], needle["input_max"]
            fraction = (needle["preview"] - low) / (high - low) if high != low else 0.5
            start = min(1.0, max(-1.0, fraction * 2 - 1))
            needle.update(input_min=-1, input_max=1, preview=start)
            needle["binding"] = self.bind(f"{page['name']} · {item['name']} / needle {index}", AXIS, start)

    def custom_button(self, page, item):
        for position, row in item["style"]["button_design"]["positions"].items():
            if binding_is_configured(row["touch"]):
                local = self.bind(f"{page['name']} · {item['name']} / {position}")
                row.update(touch=local, feedback=deepcopy(local))

    def bind_guard_outputs(self, pages):
        for page in pages:
            for item in page["widgets"]:
                if item["type"] == "custom_button":
                    design = item["style"]["button_design"]
                    if design["guard"] and not binding_is_configured(design.get("guard_open_output")):
                        name = f"{page['name']} · {item['name']} / guard open"
                        design["guard_open_output"] = self.bind(name)


def kind_name(kind):
    return kind.replace("_", " ").title()


def named(page, name):
    return next(item for item in page["widgets"] if item["name"] == name)


def lamp(item, binding, slot="left"):
    item.setdefault("led_inputs", {}).setdefault(slot, []).append(deepcopy(binding))


def visible_with(item, binding, when):
    condition = default_visibility_condition("vjoy")
    condition.update(id=identity(item["id"] + ":visible"), when=when,
                     device_guid=binding["device_guid"], device_name=binding["device_name"],
                     input_id=binding["input_id"])
    item["visibility"]["conditions"].append(condition)


def counter(item, label, increment=None, decrement=None, reset=None, value=0):
    stat = default_stat_entry(0, "manual")
    stat.update(id=identity(item["id"] + ":counter"), label=label, value=value)
    for key, binding in (("binding", increment), ("binding_y", decrement), ("binding_z", reset)):
        if binding:
            stat[key] = deepcopy(binding)
    item["stats"] = [stat]


def adapt_package_page(page, controls):
    page["canvas"].update(background_mode="websocket", interactive=True, show_on_profile_start=False,
                          web_background_color=BG, web_keyboard_window_title="", web_keyboard_window_exe="",
                          attach_to_window=False)
    for key in ("runtime_bindings", "toggle_binding", "custom_module_path"):
        page["canvas"].pop(key, None)

    name = page["name"]
    if name == "Fenix A320 FCU":
        hidden = {"SPEED / MACH decimal", "SPEED / MACH managed dashes", "HEADING / TRACK managed dashes",
                  "VERTICAL SPEED / FPA decimal", "VERTICAL SPEED / FPA managed dashes",
                  "Captain inHg", "Standard pressure"}
        page["widgets"] = [item for item in page["widgets"] if item["name"] not in hidden]
    for item in page["widgets"]:
        live_fps = name == "Hardware Monitor" and item["name"] in ("Frame Rate Reading", "Frame Rate History")
        for key in ("binding", "binding_y", "binding_z"):
            if key != "binding" or not live_fps:
                item[key] = default_binding()
        item.pop("mapping_xml", None)
        navigation = page_mapping(item)
        item["containers"] = {"primary": navigation} if navigation else {}
        item.pop("legacy_output_pending", None)
        item["visibility"] = default_visibility()
        if item.get("blink"):
            item["blink"].update(binding=default_binding())
            if not item["style"].get("svg_annunciator"):
                item["blink"]["enabled"] = False
        if live_fps:
            if item["type"] == "history":
                # Preserve the numbering slot used by the former history input.
                retired = item.copy()
                controls.wire(page, retired)
                controls.device.remove([(AXIS, retired["binding"]["input_id"])])
            continue
        controls.wire(page, item)
        kind = item["type"]
        if kind == "custom_gauge":
            controls.gauge(page, item)
        elif kind == "led":
            item["led_inputs"] = {}
        elif kind == "backlit_label":
            item["binding"] = controls.bind(f"{name} · {item['id'][:8]} status", start=True)
        elif kind == "segment_display" and not item["label"]:
            numbers = {"SPEED / MACH": "235", "HEADING / TRACK": "072", "ALTITUDE": "05400",
                       "VERTICAL SPEED / FPA": "450", "Captain hPa": "1013"}
            item["label"] = numbers.get(item["name"], "128")
        elif kind == "sys_stats":
            original = item.get("stats", [{}])[0]
            sample = {"CPU Usage Reading": 42, "CPU Temperature Reading": 58, "GPU Temperature Reading": 63,
                      "GPU Usage Reading": 68}
            counter(item, original.get("label") or "SAMPLE", value=sample.get(item["name"], 0))

    if name == "A320 Gear and Exterior Lights":
        lever, test = named(page, "Landing Gear Lever"), named(page, "Lamp Test")
        for gear in ("Nose", "Left", "Right"):
            indicator = named(page, f"{gear} Gear Lamps")
            lamp(indicator, test["binding"])
            lamp(indicator, test["binding"], "right")
            lamp(indicator, lever["bindings"]["on"], "right")
        named(page, "Gear Status")["label"] = "Hold LAMP TEST to illuminate all six lamps."
    elif name == "Star Citizen Telemetry":
        page["canvas"].update(width=1360, capture_width=1360)
        for status in ("Landing gear", "Wings", "Engines", "Flight Ready", "Main Power", "Lights", "Shields status"):
            command = "Shields command" if status == "Shields status" else status + " command"
            lamp(named(page, status), named(page, command)["binding"])
    elif name == "Hardware Monitor":
        add_hardware_sample_controls(page, controls)
    elif name == "Module Demo":
        cycle, alert, reset = (named(page, key) for key in ("Cycle Preset", "Toggle Alert", "Reset Demo"))
        cycle["label"], alert["label"], reset["label"] = "Count press", "Hold for alert", "Reset count"
        counter(named(page, "Change Counter"), "PRESSES", cycle["binding"], reset=reset["binding"])
        lamp(named(page, "Alert LED"), alert["binding"])
        visible_with(named(page, "Alert Message"), alert["binding"], "on")
        axis = controls.bind("Module Demo · Load", AXIS, 0.12)
        named(page, "Load Dial")["style"]["gauge"]["needles"][0]["binding"] = deepcopy(axis)
        named(page, "Load History")["binding"] = deepcopy(axis)
        for key, label in (
            ("Page introduction", "Try the local buttons and live Loopback readouts."),
            ("Preset", "Loopback sample"),
            ("Gauge caption", "The dial and history use the same Loopback axis."),
            ("Alert Message", "ALERT"),
            ("Setup hint", "See the original package for the Python API example."),
        ):
            named(page, key)["label"] = label
    elif name == "Module Details":
        for key, label in (
            ("Details introduction", "The standalone profile runs this example using Loopback."),
            ("Detail Preset", "Local sample"),
            ("Button behavior", "Buttons drive a Loopback tally and a status light."),
            ("Telemetry behavior", "The dial and history show a shared sample input."),
            ("Optional CPU", "See the Hardware Monitor page for sample hardware readings."),
        ):
            named(page, key)["label"] = label
    elif name == "Thermometer":
        adapt_thermometer(page)


def adapt_thermometer(page):
    dial = named(page, "Temperature Gauge")
    meter = named(page, "Numeric Temperature")
    fader = named(page, "Temperature Fader")
    unit = named(page, "Unit Rocker")["bindings"]["on"]
    mode = named(page, "Display Rocker")["bindings"]["on"]
    dial["style"]["gauge"]["needles"][0]["binding"] = deepcopy(fader["binding"])
    fahrenheit = deepcopy(dial)
    fahrenheit.update(id=identity("Thermometer °F dial"), name="Fahrenheit Dial")
    fahrenheit["style"]["gauge"].update(scale_min=32, scale_max=212, units="°F")
    page["widgets"].append(fahrenheit)
    visible_with(dial, unit, "off")
    visible_with(fahrenheit, unit, "on")
    for gauge in (dial, fahrenheit):
        visible_with(gauge, mode, "off")
    # A linear gauge is a native variable readout that shares the fader input.
    for gauge in (dial, fahrenheit):
        linear = deepcopy(gauge)
        linear.update(id=identity(gauge["id"] + ":linear"), name=gauge["name"] + " Bar",
                      x=meter["x"], y=meter["y"], w=meter["w"], h=meter["h"])
        linear["style"]["gauge"].update(layout="horizontal", caption="TEMPERATURE")
        linear["visibility"] = deepcopy(gauge["visibility"])
        linear["visibility"]["conditions"].pop()
        visible_with(linear, mode, "on")
        page["widgets"].append(linear)
    page["widgets"].remove(meter)
    named(page, "Reset")["label"] = "Adjust with fader"
    named(page, "Reset")["type"] = "label"
    named(page, "Reset")["binding"] = default_binding()
    for key, label in (("Setup hint", "Loopback fader drives the dial and bar."),
                       ("Fader Low", "MIN"), ("Fader High", "MAX"), ("Numeric mode", "Bar")):
        named(page, key)["label"] = label


def add_hardware_sample_controls(page, controls):
    y = page["canvas"]["height"]
    width = page["canvas"]["width"]
    page["canvas"].update(height=y + 104, capture_height=y + 104)
    first_sample = len(page["widgets"])
    panel(page, "Sample inputs", 16, y + 5, width - 32, 94)
    column_width = (width - 70) // 2
    for index, (label, gauge_name, history_name, start) in enumerate((
        ("CPU utilization", "CPU Usage Gauge", "CPU Usage History", -0.16),
        ("GPU utilization", "GPU Usage Gauge", "GPU Usage History", 0.36),
    )):
        x = 35 + index * column_width
        text(page, label + " sample", x, y + 10, column_width - 32, 25, 14)
        axis = controls.bind(f"Hardware Monitor · {label}", AXIS, start)
        fader = add(page, "axis_fader", label + " sample fader", x, y + 40, column_width - 32, 36,
                    orientation="horizontal")
        fader["binding"] = deepcopy(axis)
        history = named(page, history_name)
        history["binding"] = deepcopy(axis)
        history["style"].update(value_min=-1, value_max=1, unit="", poll_interval_ms=250)
        named(page, gauge_name)["style"]["gauge"]["needles"][0]["binding"] = deepcopy(axis)
    # Retire the old FPS sample axis without shifting later demo input IDs.
    retired = controls.bind("Hardware Monitor · Frame rate", AXIS)
    controls.device.remove([(AXIS, retired["input_id"])])
    next_z = max(item["z"] for item in page["widgets"][:first_sample]) + 1
    for index, item in enumerate(page["widgets"][first_sample:], next_z):
        item["z"] = index


def switch_gallery(controls):
    page = new_page("Switch Gallery")
    header(page, page["name"], "Tap each position. The lamps show the selected or held Loopback output.")
    samples = (
        ("push_button", "Push button"), ("toggle", "Two-position switch"), ("rocker_2way", "Two-position rocker"),
        ("rocker_3way", "Three-position rocker"), ("metal_rocker", "Metal rocker"),
        ("airbus_light_2way", "A320 two-position"), ("airbus_light_3way", "A320 three-position"),
        ("switch_3way", "Spring-return switch"), ("switch_4way", "Four-way hat switch"),
        ("aircraft_trim_switch", "Elevator trim"), ("landing_gear_lever", "Landing gear lever"),
        ("aircraft_battery_master", "Battery master"),
    )
    for index, (kind, name) in enumerate(samples):
        col, row = index % 6, index // 6
        x, y = 35 + col * 190, 110 + row * 302
        panel(page, name + " card", x, y, 178, 285)
        text(page, name, x + 3, y + 12, 172, 30)
        size = new_widget(kind)
        w, h = size["w"], size["h"]
        item = add(page, kind, name, x + (178 - w) // 2, y + 51 + (167 - h) // 2, w, h)
        controls.wire(page, item)
        sources = list(item["bindings"].values()) if item.get("bindings") else [item["binding"]]
        for slot, binding in enumerate(sources):
            indicator_x = x + (178 - 28 * len(sources)) // 2 + slot * 28
            indicator = add(page, "led", name + f" output {slot + 1}", indicator_x, y + 233,
                            24, 24, led_left_color=("#62df91" if slot else "#ffbc66"))
            lamp(indicator, binding)
    return page


def wire_hardware_toggle(page, item, controls):
    for position, row in item["style"]["button_design"]["positions"].items():
        binding = controls.bind(f"{page['name']} · {item['name']} / {position}")
        row.update(touch=binding, feedback=deepcopy(binding))


def hardware_gallery(controls):
    page = new_page("Cockpit Hardware Gallery", height=684)
    header(page, page["name"], "Hold LAMP TEST, or move the switches and watch their annunciators.")
    plate, *cells = annunciator_grid_items(3, 5, 34, 145)
    legends = (
        "COUPLED", "G-SAFE", "SPEED\nLIMITER", "ESP", "PROXIMITY",
        "GRAVITY\nCOMP", "WIND\nCOMP", "STABILITY", "IFCS CORE", "CRUISE",
        "GEAR\nDOWN", "VTOL", "EXT\nLIGHTS", "MAIN\nPOWER", "ATC",
    )
    for item, name in [(plate, "Annunciator backplate"), *zip(cells, legends)]:
        item.update(id=identity(f"{page['name']}:{name}"), name=name.replace("\n", " "), z=len(page["widgets"]))
        page["widgets"].append(item)
    test = add(page, "annunciator_button", "Lamp Test", 82, 421, 170, 64, "LAMP TEST")
    controls.wire(page, test)
    text(page, "Each lens has its own feedback. Tap a lens to light it while held.", 72, 522, 550, 64)

    mounting = add(page, "brushed_metal_panel", "Switch backplate", 685, 132, 482, 518,
                   panel_mount_caps=False, panel_mount_holes=False)
    mounting["locked"] = True
    samples = (
        ("metal_toggle_2way", "Gear"), ("metal_toggle_3way", "VTOL"),
        ("metal_toggle_one_side_return", "One-side return"), ("metal_toggle_center_return", "ATC"),
        ("capped_toggle_2way", "Exterior lights"), ("capped_toggle_3way", "Main power"),
        ("capped_toggle_spring_return", "Momentary cap"),
    )
    switches = {}
    for index, (kind, name) in enumerate(samples):
        col, row = index % 4, index // 4
        x, y = 699 + col * 113, 181 + row * 236
        text(page, name, x - 4, y - 35, 108, 34, 13)
        item = add(page, kind, name, x + 8, y + 15, 82, 112)
        wire_hardware_toggle(page, item, controls)
        switches[name] = item
        design = item["style"]["button_design"]
        text(page, "SPRING RETURN" if any(row["spring"] for row in design["positions"].values()) else "LATCHED",
             x - 4, y + 135, 108, 30, 11, MUTED)

    linked = dict(zip(legends[-5:], ("Gear", "VTOL", "Exterior lights", "Main power", "ATC"), strict=True))
    for index, (cell, legend) in enumerate(zip(cells, legends, strict=True)):
        cell["label"] = "PROX\nASSIST" if legend == "PROXIMITY" else legend
        cell["style"].update(gps_indicator_color="#ffb82e" if index % 3 else "#ff5348")
        controls.wire(page, cell)
        cell["name"] += " annunciator"
        inputs = [cell["binding"], test["binding"]]
        if name := linked.get(legend):
            positions = switches[name]["style"]["button_design"]["positions"]
            inputs.append(positions["last"]["touch"])
            if name == "ATC":
                inputs.append(positions["first"]["touch"])
        rules = []
        for slot, source in enumerate(inputs):
            rule = default_visibility_condition("vjoy")
            rule.update(id=identity(f"{cell['id']}:{slot}"), letter=chr(65 + slot),
                        device_guid=source["device_guid"], device_name=source["device_name"], input_id=source["input_id"])
            rules.append(rule)
        cell["binding_y"] = {**default_binding(), "source": "condition", "input_type": "button",
                             "condition_rule": {"join": "any", "expression": "", "conditions": rules}}
    return page


def knob_gallery(controls):
    page = new_page("Knob Gallery")
    header(page, page["name"], "Tap a selector detent. Drag or scroll the encoder knobs to turn them.")
    samples = (
        ("rotary_knob", "Endless knob"), ("dual_shaft_knob", "Dual-shaft"),
        ("aircraft_radio_tuning", "Radio tuning"), ("aircraft_magneto_selector", "Magnetos"),
        ("aircraft_flap_selector", "Flaps"), ("aircraft_autopilot_selector", "Autopilot mode"),
        ("fcu_speed_knob", "Airbus speed"), ("fcu_altitude_knob", "Airbus altitude"),
        ("efis_baro_knob", "Airbus baro"), ("efis_range_knob", "Airbus range"),
        ("boeing_heading_knob", "Boeing heading"), ("boeing_vs_wheel", "Boeing V/S wheel"),
    )
    for index, (kind, name) in enumerate(samples):
        x, y = 35 + index % 6 * 190, 110 + index // 6 * 302
        panel(page, name + " card", x, y, 178, 285)
        text(page, name, x + 3, y + 12, 172, 30)
        size = new_widget(kind)
        fit = min(1.0, 164 / max(size["w"], size["h"]))
        w, h = round(size["w"] * fit), round(size["h"] * fit)
        item = add(page, kind, name, x + (178 - w) // 2, y + 48 + (170 - h) // 2, w, h)
        controls.wire(page, item)
        if kind in ROTARY_WIDGET_TYPES:
            binding = item["bindings"]
            output = add(page, "sys_stats", name + " count", x + 17, y + 221, 144, 51, font_size=16,
                         poll_interval_ms=100)
            counter(output, "STEPS", binding.get("cw") or binding.get("inner_cw"),
                    binding.get("ccw") or binding.get("inner_ccw"), value=50)
        else:
            text(page, "Latching detents", x + 7, y + 220, 164, 44, 14, MUTED)
    return page


def display_gallery(controls):
    page = new_page("Display Gallery")
    header(page, page["name"], "Move the sample axis to drive the gauge, bar, tape and history together.")
    for name, x, y, w, h in (("Live displays", 35, 113, 732, 611), ("Readout samples", 786, 113, 380, 611)):
        panel(page, name, x, y, w, h)
        text(page, name.upper(), x + 8, y + 9, w - 16, 30, 16, ACCENT)
    axis = controls.bind("Display Gallery · Sample axis", AXIS, 0.30)
    power = controls.bind("Display Gallery · Segment power ON", start=True)
    off = controls.bind("Display Gallery · Segment power OFF")
    fader = add(page, "axis_fader", "Sample axis", 69, 181, 126, 280, orientation="vertical")
    fader["binding"] = deepcopy(axis)
    text(page, "SAMPLE AXIS", 57, 472, 150, 30)
    gauge = example_gauge("Temperature gauge")
    gauge["needles"][0].update(input_min=-1, input_max=1, preview=0.30, binding=deepcopy(axis))
    add(page, "custom_gauge", "Analog temperature", 222, 163, 214, 214, gauge=gauge)
    add(page, "custom_gauge", "Linear temperature", 447, 185, 288, 145,
        gauge={**deepcopy(gauge), "layout": "horizontal"})
    history = add(page, "history", "Axis history", 219, 393, 512, 152, "SAMPLE HISTORY", show_label=True,
                  value_min=-1, value_max=1, history_trend=True, poll_interval_ms=250)
    history["binding"] = deepcopy(axis)
    tape = add(page, "heading_tape", "Heading tape", 221, 567, 510, 119)
    tape["binding"] = deepcopy(axis)
    power_control = add(page, "rocker_2way", "Segment power", 1052, 166, 65, 82)
    power_control["bindings"].update(off=off, on=power)
    segment = add(page, "segment_display", "Heading sample", 826, 174, 179, 59, "007",
                  segment_min_digits=3, font_size=34)
    segment["binding_y"] = deepcopy(power)
    text(page, "SEGMENT POWER", 810, 250, 334, 29, 14)
    for index, color in enumerate(("#fa645b", "#f5c45e", "#6edf9a")):
        control = add(page, "push_button", f"Lamp {index+1}", 842 + index * 98, 337, 53, 53, str(index + 1),
                      fill="#454f57", show_label=True)
        controls.wire(page, control)
        indicator = add(page, "led", f"Status lamp {index+1}", 853 + index * 98, 302, 31, 31,
                        led_left_color=color)
        lamp(indicator, control["binding"])
    text(page, "HOLD A BUTTON TO LIGHT ITS LAMP", 804, 405, 346, 29, 14, MUTED)
    plus = add(page, "button", "Count +", 824, 473, 139, 43, "COUNT +", font_size=15, show_label=True)
    reset = add(page, "button", "Reset", 977, 473, 145, 43, "RESET", font_size=15, show_label=True)
    for item in (plus, reset):
        controls.wire(page, item)
    tally = add(page, "sys_stats", "Manual counter", 826, 527, 290, 72, font_size=23, poll_interval_ms=100)
    counter(tally, "PRESSES", plus["binding"], reset=reset["binding"])
    add(page, "custom_gauge", "Analog clock", 929, 605, 92, 92, gauge=example_gauge("Analog clock"))
    return page


def home_page(pages):
    last_row_bottom = 116 + (len(pages) - 1) // 3 * 91 + 68
    home = new_page("Demo Home", height=max(790, last_row_bottom + 94))
    header(home, "GEX OVERLAY DEMO", "Open a gallery or load a complete sample cockpit. All interactive input stays in Loopback.")
    titles = {"Fenix A320 FCU": "Fenix A320 FCU", "Module Demo": "Module Demo · Loopback",
              "Module Details": "Module Details · Loopback", "Thermometer": "Thermometer · Loopback",
              "Star Citizen Telemetry": "Star Citizen Telemetry · Sample"}
    # Group gallery links without changing the order used to allocate Loopback IDs.
    def home_order(page):
        if page["name"] == "Module Demo":
            return 0
        return 1 if page["name"].endswith(" Gallery") else 2

    slots = {page["id"]: index for index, page in enumerate(sorted(pages, key=home_order))}
    for page in pages:
        index = slots[page["id"]]
        x, y = 40 + index % 3 * 380, 116 + index // 3 * 91
        link(home, page, titles.get(page["name"], page["name"]), x, y, 360, 68)
    text(home, "SAMPLE VALUES  ·  NO GAME OR PHYSICAL CONTROLLER REQUIRED",
         49, home["canvas"]["height"] - 74, 1102, 38, 15, ACCENT)
    return home


def widget_sounds(item):
    kind = item["type"]
    if kind in BUTTON_WIDGET_TYPES and not (web_button_target(item) or page_mapping(item)):
        press = {"display_button": "click2.wav", "push_button": "click1.wav",
                 "gps_button": "click1.wav"}.get(kind, "click3.wav")
        yield item.get("binding", {}), press, "click5.wav"
    elif kind in SWITCH_WIDGET_TYPES:
        knob = kind in (*ROTARY_WIDGET_TYPES, *SELECTOR_KNOB_TYPES)
        for slot, binding in item.get("bindings", {}).items():
            if knob and slot in ("push", "pull"):
                yield binding, "click1.wav", "click5.wav"
            else:
                yield binding, "rollover2.wav" if knob else "switch12.wav", None
    elif kind == "custom_button":
        design = item["style"]["button_design"]
        if design["guard"]:
            yield design.get("guard_open_output") or {}, GUARD_OPEN_WARNING, None
        positions = design["positions"]
        returned = binding_is_configured(positions[design["default"]]["touch"])
        for position, row in positions.items():
            press = "click1.wav" if design["count"] == 1 else "switch14.wav"
            if position == design["default"] and design["count"] == 1:
                press = "click4.wav"
            release = "click4.wav" if row["spring"] and not returned else None
            yield row["touch"], press, release


def wire_demo_audio(root, pages):
    guid = UUID(str(loopback_tab_guid)).hex
    controls = {int(button.get("id")): button.get("guid") for button in root.findall("./loopback/button")}
    sounds = {}
    for page in pages:
        for item in page["widgets"]:
            for binding, press, release in widget_sounds(item):
                index = binding.get("input_id")
                if (
                    index in controls
                    and binding.get("source") == "vjoy"
                    and binding.get("input_type") == "button"
                    and str(binding.get("device_guid", "")).replace("-", "").strip("{}").casefold() == guid
                ):
                    sounds.setdefault(index, (release, press) if binding.get("invert") else (press, release))

    devices = root.find("devices")
    device = next((node for node in devices.findall("device") if node.get("type") == "loopback"), None)
    if device is None:
        device = etree.SubElement(devices, "device", name="Loopback", label="Loopback", type="loopback",
                                  virtual="True", guid=identity("audio-device"), **{"device-guid": guid})
    mode = device.find("./mode[@name='Default']")
    if mode is None:
        mode = etree.SubElement(device, "mode", name="Default")
    inputs = {int(node.get("id")): node for node in mode.findall("button")}
    for index, clips in sorted(sounds.items()):
        button = inputs.get(index)
        if button is None:
            button = etree.SubElement(mode, "button", id=str(index), **{"input-guid": controls[index]})
        prefix = f"audio:{controls[index]}"
        container_id = UUID(identity(prefix)).hex
        old = next((node for node in button.findall("container")
                    if node.get("container_id", "").replace("-", "").casefold() == container_id), None)
        if old is not None:
            button.remove(old)
        container = etree.SubElement(button, "container", type="basic", container_id=container_id,
                                     priority="5", collapsed="True")
        actions = etree.SubElement(container, "action-set", guid=identity(f"{prefix}:set"))
        for edge, clip in zip(("press", "release"), clips):
            if clip is not None:
                speech = clip == GUARD_OPEN_WARNING
                media = {"mode": "etts", "text": clip} if speech else {"mode": "audio", "file": f"sounds/{clip}"}
                etree.SubElement(actions, "play-sound", action_id=identity(f"{prefix}:{edge}"),
                                 volume="65" if speech else "45", blocking="False",
                                 exec_on_press=str(edge == "press"), exec_on_release=str(edge == "release"),
                                 **{"playback-default": "True", "trim-all": "False"}, **media)
    return len(sounds)


def compile_outputs(layout, loopback=None):
    """Use the application's migration to compile demo controls without hardware."""
    scene = OverlayScene(bind_events=False)
    with (
        patch.object(config.Configuration(), "_startup_loopback_enabled", True),
        patch.object(joystick_handling, "_joystick_initialized", True),
        patch.object(shared_state, "current_profile", None),
    ):
        joystick_handling.registerSpecialDevices()
        profile = base_profile.Profile()
        if loopback is not None:
            profile.loopback = loopback
        shared_state.current_profile = profile
        scene.from_dict(layout)
        _, pending = restore_overlay_mappings_from_widgets(scene, profile=profile, migrate=True)
        if pending and loopback is not None:
            raise RuntimeError("A standalone demo output could not be mapped to Loopback.")
        device = profile.getDeviceNode(overlay_device_guid())
        return scene.pages, device.to_xml() if device is not None else None


def update_layout_outputs(layout, mapped_pages):
    """Merge the migrated outputs while keeping the artwork and input bindings."""
    layout["version"] = SCENE_VERSION
    for page, mapped_page in zip(layout["pages"], mapped_pages, strict=True):
        assert page["id"] == mapped_page["id"]
        for item, mapped in zip(page["widgets"], mapped_page["widgets"], strict=True):
            assert item["id"] == mapped["id"]
            for key in ("containers", "legacy_output_pending", "mapping_xml"):
                if mapped.get(key):
                    item[key] = mapped[key]
                else:
                    item.pop(key, None)
            for key in ("web_target_page_id", "disabled_web_target_page_id"):
                if key not in mapped["style"]:
                    item.get("style", {}).pop(key, None)


def move_counter_audio(root, layout, device):
    """Show two containers on Count + while keeping its original sound."""
    gallery = next(page for page in layout["pages"] if page["name"] == "Display Gallery")
    counter = named(gallery, "Count +")
    loopback_id = counter["binding"]["input_id"]
    button = root.find(f"./devices/device[@type='loopback']/mode/button[@id='{loopback_id}']")
    trigger = device.find(f".//overlay[@widget-id='{counter['id']}']")
    trigger.append(button.xpath("container[action-set/play-sound]")[0])
    fragment = deepcopy(trigger)
    fragment.tag = "action_containers"
    counter["containers"]["primary"] = etree.tostring(fragment, encoding="unicode")


def write_profile(controls, pages, home):
    node = etree.Element("profile", version=str(ProfileConverter.current_version), guid=identity("profile"),
                         start_mode="Default", default_mode="Default", restore_last="False",
                         force_numlock="False", force_numlock_on="False")
    etree.SubElement(etree.SubElement(node, "modes"), "mode", name="Default")
    for tag in ("devices", "settings", "plugins"):
        etree.SubElement(node, tag)
    node.append(controls.device.to_xml())
    wire_demo_audio(node, pages)
    layout = {"active_page_id": home["id"], "pages": [home, *pages]}
    mapped_pages, device = compile_outputs(layout, controls.device)
    update_layout_outputs(layout, mapped_pages)
    move_counter_audio(node, layout, device)
    node.find("devices").append(device)
    path = DESTINATION / "Overlay Demo.xml"
    etree.ElementTree(node).write(str(path), encoding="utf-8", xml_declaration=True, pretty_print=True)
    return path


@lru_cache(maxsize=None)
def widget_defaults(kind):
    return new_widget(kind)


def compact_widget(item):
    defaults = widget_defaults(item["type"])
    result = {key: value for key, value in item.items() if defaults.get(key) != value}
    result.update({key: item[key] for key in ("type", "id", "x", "y", "w", "h", "z", "label", "name")})
    result["style"] = {key: value for key, value in item["style"].items() if defaults["style"].get(key) != value}
    base_binding = default_binding()
    for key in ("binding", "binding_y", "binding_z"):
        if key in result:
            result[key] = {name: value for name, value in item[key].items() if base_binding.get(name) != value}
    return result


def demo_package_pages(name, controls):
    folder = STAR_CITIZEN_PANELS if name in ("SC Ex Example", "SC Flight Operations") else EXAMPLES
    filename = f"{name}.gexoverlay"
    matches = list(folder.rglob(filename))
    if len(matches) != 1:
        raise RuntimeError(f"Expected one {filename} under {folder}, found {len(matches)}.")
    layout, assets = read_package(matches[0])
    if assets:
        install_media(layout, assets, DESTINATION / "artwork")
    for page in layout["pages"]:
        adapt_package_page(page, controls)
    return layout["pages"]


def svg_systems_gallery(controls):
    page = new_page("SVG Ship Systems Gallery", width=1152, height=648)
    for name, file, x, y, width, height in (
        ("Backplate", "assets/cockpit-panels/a320-recessed-hex-socket.svg", 0, 0, 1152, 648),
        ("Radar sweep", "Radar Sweep.svg", 54, 105, 436, 436),
    ):
        path = EXAMPLES / file
        install_media({"pages": []}, {"assets/" + path.name: path.read_bytes()}, DESTINATION / "artwork")
        add(page, "svg", name, x, y, width, height, image_path=str(DESTINATION / "artwork" / path.name))
    text(page, "SHIP SYSTEMS   /   LOOPBACK", 60, 46, 1032, 42, 24)
    for row, (title, labels) in enumerate((
        ("POWER", ("SHIP", "ENGINES", "SHIELDS", "WEAPONS")),
        ("IFCS", ("COUPLED", "G-SAFE", "LIMITER", "ESP")),
        ("FLIGHT CONFIGURATION", ("GEAR", "VTOL", "WINGS")),
    )):
        y = 114 + row * 148
        text(page, title, 516, y, 566, 30, 16, ACCENT)
        pitch = 572 // len(labels)
        for column, label in enumerate(labels):
            item = add(page, "svg_annunciator", label, 516 + column * pitch, y + 36, pitch - 8, 84, label,
                       annunciator_button_mode="toggle", annunciator_effect="diffuse", font_size=16,
                       gps_indicator_color="#64eeac" if row != 1 else "#65caff")
            if row == 2:
                item["blink"].update(enabled=True, off_to_on=True, duration_s=1.5, hz=2)
            controls.wire(page, item)
    # The touch target overlaps both SVG layers and stays above the animated sweep.
    radar = add(page, "svg_edge", "Radar test", 190, 444, 164, 64, "RADAR TEST",
                annunciator_button_mode="momentary", gps_indicator_color="#50edcb")
    controls.wire(page, radar)
    marker = add(page, "svg_led", "Test contact", 305, 210, 28, 28, gps_indicator_color="#ffb331")
    marker["binding_y"] = deepcopy(radar["binding"])
    text(page, "Hold RADAR TEST to light the contact. Tap the system switches to latch them.", 80, 555, 992, 42, 17)
    return page


def svg_knob_gallery(controls):
    page = new_page("SVG Aircraft Knob Gallery", height=640)
    header(page, "AIRCRAFT KNOBS", "Turn a dial, push or pull a knob, or roll the vertical speed wheel.")
    for index, (preset, (title, _, (width, height), _)) in enumerate(SVG_AIRCRAFT_PRESETS.items()):
        row, column = divmod(index, 5)
        x, y = 30 + column * 230, 116 + row * 250
        panel(page, title + " mounting plate", x, y, 218, 232)
        text(page, title.removeprefix("SVG ").upper(), x + 4, y + 8, 210, 32, 15, ACCENT)
        knob = add(page, preset, title, x + (218 - width) // 2, y + 132 - height // 2, width, height)
        controls.wire(page, knob)
    return page


def add_shield_demo(page):
    # Append after the footer so all existing demo widget IDs stay stable.
    item = add(page, "label", "Shield simulator", 952, 112, 376, 616,
               "Shield simulator\nOpen in browser", web_component="sc-shields-demo",
               font_size=22, font_color=TEXT, fill=CARD, border=EDGE, show_label=True)
    item["locked"] = True


def export_demo_package(profile, layout, device):
    """Package the same compact pages and artwork as the standalone profile."""
    scene = OverlayScene(bind_events=False)
    scene._path = str(profile)
    with patch.object(joystick_handling, "active_loopback", return_value=device):
        _export_layout(scene, strip_custom_module_paths(deepcopy(layout)), EXAMPLES / "Overlay Demo.gexoverlay")


def main():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    DESTINATION.mkdir(parents=True, exist_ok=True)
    controls = DemoControls()
    pages = [switch_gallery(controls), knob_gallery(controls), display_gallery(controls)]
    for name in PACKAGES:
        pages.extend(demo_package_pages(name, controls))
    # Allocate new demo inputs after the existing controls so their IDs stay stable.
    for page in pages:
        for item in page["widgets"]:
            if item["type"] == "custom_button":
                controls.custom_button(page, item)
    pages.extend(demo_package_pages("Button Panel", controls))
    controls.bind_guard_outputs(pages)
    for page in pages:
        for item in page["widgets"]:
            design = item["style"].get("button_design") or {}
            if (design.get("template_style") or {}).get("cockpit_toggle"):
                wire_hardware_toggle(page, item, controls)
    pages.append(hardware_gallery(controls))
    for name in ("SVG Flight Controls", "SVG Annunciators"):
        for page in demo_package_pages(name, controls):
            for item in page["widgets"]:
                if item["type"] == "custom_button":
                    wire_hardware_toggle(page, item, controls)
            pages.append(page)
    pages.append(svg_knob_gallery(controls))
    pages.append(svg_systems_gallery(controls))
    home = home_page(pages)
    for page in pages:
        footer(page, home)
        if page["name"] == "Star Citizen Telemetry":
            add_shield_demo(page)
    home["canvas"]["show_on_profile_start"] = True
    profile = write_profile(controls, pages, home)
    relativize_profile_images(pages, profile)
    for page in (home, *pages):
        page["widgets"] = [compact_widget(item) for item in page["widgets"]]
    layout = {"version": SCENE_VERSION, "active_page_id": home["id"], "pages": [home, *pages]}
    profile.with_suffix(".json").write_text(
        json.dumps({OVERLAY_CONFIG_KEY: layout}, ensure_ascii=False, separators=(",", ":")) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    export_demo_package(profile, layout, controls.device)
    control_count = sum(len(rows) for rows in controls.device.controls.values())
    print(f"Wrote {profile.name} with {len(layout['pages'])} pages and {control_count} Loopback inputs.")
    return app


if __name__ == "__main__":
    main()
