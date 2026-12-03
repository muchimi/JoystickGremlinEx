"""Build the loadable Overlay Demo profile from the bundled overlay packages.

Run from the repository root with `python -m tools.build_overlay_demo_profile`.
"""

from copy import deepcopy
from functools import lru_cache
import json
import os
from pathlib import Path
from uuid import NAMESPACE_URL, uuid5

from lxml import etree
from PySide6 import QtWidgets

from gremlin.profile import ProfileConverter
from gremlin.ui.loopback import AXIS, BUTTON, Loopback
from gremlin.ui.obs_overlay.gauges import example_gauge
from gremlin.ui.obs_overlay.model import (
    BUTTON_WIDGET_TYPES,
    OVERLAY_CONFIG_KEY,
    ROTARY_WIDGET_TYPES,
    SCENE_VERSION,
    SWITCH_WIDGET_TYPES,
    default_binding,
    default_page,
    default_stat_entry,
    default_visibility,
    default_visibility_condition,
    new_widget,
    web_button_target,
)
from gremlin.ui.obs_overlay.overlay_package import read_package
from gremlin.ui.obs_overlay.package_media import install_media, relativize_profile_images


EXAMPLES = Path(__file__).resolve().parents[1] / "examples"
DESTINATION = EXAMPLES / "Overlay Demo Profile"
PACKAGES = (
    "A320 Gear and Exterior Lights", "Cessna 172 Cockpit", "Fenix A320 FCU", "Hardware Monitor",
    "Overlay Module Demo", "Thermometer API Demo", "SC Ex Example", "SC Flight Operations",
)
BG, CARD, EDGE, TEXT, MUTED, ACCENT = "#121d26", "#21323e", "#435968", "#ecf3f6", "#b1c9d5", "#f1c381"


def identity(name):
    return str(uuid5(NAMESPACE_URL, "gremlinex:overlay-demo:" + name))


def new_page(name, width=1200, height=756):
    page = default_page(name)
    page["id"] = identity(name)
    page["canvas"].update(
        width=width, height=height, capture_width=width, capture_height=height,
        background_mode="websocket", chroma_color=BG, interactive=True, snap_to_grid=False,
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
        if kind in SWITCH_WIDGET_TYPES:
            item["bindings"] = {slot: self.bind(f"{prefix} / {slot}") for slot in item["bindings"]}
            if kind in ROTARY_WIDGET_TYPES and kind in ("fcu_altitude_knob", "efis_baro_knob", "boeing_heading_knob"):
                item["binding_y"] = self.bind(f"{prefix} / selector", AXIS)
        elif kind in BUTTON_WIDGET_TYPES and not web_button_target(item):
            item["binding"] = self.bind(prefix)
            if kind == "gps_button":
                item["binding_y"] = deepcopy(item["binding"])
        elif kind in ("axis_fader", "axis_bar", "history", "speed_tape", "altitude_tape", "heading_tape"):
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
                          chroma_color=BG, web_keyboard_window_title="", web_keyboard_window_exe="",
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
        for key in ("binding", "binding_y", "binding_z"):
            item[key] = default_binding()
        item.pop("mapping_xml", None)
        item["visibility"] = default_visibility()
        if item.get("blink"):
            item["blink"].update(enabled=False, binding=default_binding())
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
                      "GPU Usage Reading": 68, "Frame Rate Reading": 72}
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
    panel(page, "Sample inputs", 16, y + 5, width - 32, 94)
    for index, (label, gauge_name, history_name, start) in enumerate((
        ("CPU utilization", "CPU Usage Gauge", "CPU Usage History", -0.16),
        ("GPU utilization", "GPU Usage Gauge", "GPU Usage History", 0.36),
        ("Frame rate", None, "Frame Rate History", 0.0),
    )):
        x = 35 + index * ((width - 70) // 3)
        text(page, label + " sample", x, y + 10, 305, 25, 14)
        axis = controls.bind(f"Hardware Monitor · {label}", AXIS, start)
        fader = add(page, "axis_fader", label + " sample fader", x, y + 40, 305, 36,
                    orientation="horizontal")
        fader["binding"] = deepcopy(axis)
        history = named(page, history_name)
        history["binding"] = deepcopy(axis)
        history["style"].update(value_min=-1, value_max=1, unit="", poll_interval_ms=250)
        if gauge_name:
            named(page, gauge_name)["style"]["gauge"]["needles"][0]["binding"] = deepcopy(axis)
    next_z = max(item["z"] for item in page["widgets"][:-7]) + 1
    for index, item in enumerate(page["widgets"][-7:], next_z):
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
    home = new_page("Demo Home", height=790)
    header(home, "GEX OVERLAY DEMO", "Open a gallery or load a complete sample cockpit. All interactive input stays in Loopback.")
    titles = {"Fenix A320 FCU": "Fenix A320 FCU", "Module Demo": "Module Demo · Loopback",
              "Module Details": "Module Details · Loopback", "Thermometer": "Thermometer · Loopback",
              "Star Citizen Telemetry": "Star Citizen Telemetry · Sample"}
    for index, page in enumerate(pages):
        x, y = 40 + index % 3 * 380, 116 + index // 3 * 91
        link(home, page, titles.get(page["name"], page["name"]), x, y, 360, 68)
    text(home, "SAMPLE VALUES  ·  NO GAME OR PHYSICAL CONTROLLER REQUIRED", 49, 716, 1102, 38, 15, ACCENT)
    return home


def write_profile(controls):
    node = etree.Element("profile", version=str(ProfileConverter.current_version), guid=identity("profile"),
                         start_mode="Default", default_mode="Default", restore_last="False",
                         force_numlock="False", force_numlock_on="False")
    etree.SubElement(etree.SubElement(node, "modes"), "mode", name="Default")
    for tag in ("devices", "settings", "plugins"):
        etree.SubElement(node, tag)
    node.append(controls.device.to_xml())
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


def main():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    DESTINATION.mkdir(parents=True, exist_ok=True)
    controls = DemoControls()
    pages = [switch_gallery(controls), knob_gallery(controls), display_gallery(controls)]
    for name in PACKAGES:
        layout, assets = read_package(EXAMPLES / f"{name}.gexoverlay")
        if assets:
            install_media(layout, assets, DESTINATION / "artwork")
        for page in layout["pages"]:
            adapt_package_page(page, controls)
            pages.append(page)
    home = home_page(pages)
    for page in pages:
        footer(page, home)
    home["canvas"]["show_on_profile_start"] = True
    profile = write_profile(controls)
    relativize_profile_images(pages, profile)
    for page in (home, *pages):
        page["widgets"] = [compact_widget(item) for item in page["widgets"]]
    layout = {"version": SCENE_VERSION, "active_page_id": home["id"], "pages": [home, *pages]}
    profile.with_suffix(".json").write_text(
        json.dumps({OVERLAY_CONFIG_KEY: layout}, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8"
    )
    print(f"Wrote {profile.name} with {len(layout['pages'])} pages and {len(controls.assigned)} Loopback inputs.")
    return app


if __name__ == "__main__":
    main()
