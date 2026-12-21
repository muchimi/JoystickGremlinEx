"""Build the editable live stations with python -m tools.build_star_citizen_cockpit."""

import os
from pathlib import Path
from copy import deepcopy
from math import ceil

from lxml import etree
from PySide6 import QtWidgets

from tools.build_overlay_demo_profile import add, compact_widget, identity, new_page, panel, text
from gremlin.ui.obs_overlay.model import OverlayScene, SCENE_VERSION
from gremlin.ui.obs_overlay.overlay_package import _export_layout, read_package
from gremlin.ui.obs_overlay.widget_outputs import remap_widget_outputs
from plugins.starcitizen.cockpit import CONTROL_FEEDBACK
from plugins.starcitizen.cockpit_layout import (
    PAGES, IFCS_PANELS, Control, FLIGHT_CONTROLS, INSTRUMENTS, RELAY_AUDIO_ACTIONS, MASTER_MODES, OPERATOR_STATIONS,
)
from plugins.starcitizen.starcitizen_panels import ASSET_DIR, COCKPIT_IDS


def display(page, label, path, x, y, width, cells=16, height=38):
    item = add(page, "segment_display", label, x, y, width, height, segment_count=cells,
               segment_layout="14", segment_decimals=2, fill_on="#80e1d6", fill="#06181d")
    item["binding"].update(source="telemetry", telemetry_address="/star-citizen/" + path, telemetry_argument=1)
    item["style"]["web_component"] = "reading:" + path


def command_button(page, control, source, x, y, width, height, id_offset=0):
    status = CONTROL_FEEDBACK.get(control.action)
    annunciator = bool(status or control.action in {"v_atc_request", "v_atc_loading_area_request"} or control.label in {"NAV master mode", "SCM master mode", "Mining mode",
                                                   "Scanning mode", "Salvage mode", "Quantum mode"})
    if annunciator:
        caption = control.label.removeprefix("Toggle ").capitalize() if control.label.startswith("Toggle ") else control.label
        caption = {"Engage / disengage quantum": "Quantum drive", "LAMP · Night vision": "Night vision"}.get(caption, caption)
        item = add(page, "annunciator_button", control.label, x, y, width, height, caption,
                   annunciator_button_mode="momentary", gps_indicator_color="#65e7b9", font_size=14,
                   annunciator_lens="#a6bbb9", show_label=True, svg_annunciator=True,
                   annunciator_effect="diffuse")
        if status:
            path = status[0]
            if path in ("gear", "vtol", "wings", "vehicle/doors/open-state"):
                flash_in_transit(item)
            if path in ("gear", "vtol", "wings"):
                item["style"]["annunciator_state_colors"] = {"retracted": "#429cff"}
            if path in ("vehicle/doors/open-state", "vehicle/doors/lock-state"):
                item["style"].update(gps_indicator_color="#62efac",
                                     annunciator_state_colors={"opened": "#ffad24", "open": "#ffad24", "unlocked": "#ffad24"})
            match = {"gear": "deployed", "vtol": "deployed", "wings": "deployed",
                     "vehicle/doors/open-state": "closed", "vehicle/doors/lock-state": "locked",
                     "vehicle/quantum-travel/state": "traveling"}.get(path, "on")
            item["binding_y"].update(source="telemetry", telemetry_address="/star-citizen/" + path,
                                     telemetry_argument=1, telemetry_match=match,
                                     transition_values="deploying,retracting,opening,closing,transition")
    else:
        item = add(page, "button", control.label, x, y, width, height, control.label, show_label=True,
                   font_size=14, border="#446c80", fill="#203848", fill_on="#34736e", font_color="#e5f6ff")
    # Keep command and container identities from the original text-only station.
    index = len(page["widgets"]) - 1 + id_offset
    item["id"] = identity(f"{page['name']}:{index}:{control.label}")
    item["style"]["cockpit_sound"] = "relay" if control.action in RELAY_AUDIO_ACTIONS else control.audio or "push"
    item["style"]["web_component"] = "control:" + (control.action or control.widget)
    if control.widget and source[control.widget].get("containers"):
        item["containers"] = deepcopy(source[control.widget]["containers"])
        remap_widget_outputs(item)
    elif control.action:
        root = etree.Element("action_containers", **{"widget-id": item["id"], "type": "button", "title": control.label})
        container = etree.SubElement(root, "container", type="basic", container_id=identity(item["id"] + ":container"))
        actions = etree.SubElement(container, "action-set", guid=identity(item["id"] + ":set"))
        etree.SubElement(actions, "map-to-star-citizen", command=control.action, action_id=identity(item["id"] + ":action"))
        item["containers"] = {"primary": etree.tostring(root, encoding="unicode")}
    else:
        item["label"] += " · Assign"
        item["style"].update(font_color="#f4ba71", fill="#2a2927")


def main_instruments(page, source):
    panel(page, "Flight instruments", 640, 130, 640, 118, "#172a38")
    for index, (label, path, *_) in enumerate(INSTRUMENTS[:3]):
        left = 650 + 209 * index
        text(page, label.upper(), left, 134, 201, 32, 16, "#85c9dc")
        display(page, label, path, left, 169, 201, cells=9, height=69)

    panel(page, "Flight ready and access", 640, 819, 640, 241, "#172a38")
    text(page, "FLIGHT CONTROLS", 650, 824, 620, 26, 16, "#85c9dc")
    ready = add(page, "svg_annunciator", "Flight ready", 650, 854, 201, 90, "FLIGHT READY",
                annunciator_button_mode="indicator", annunciator_effect="diffuse", show_label=True,
                gps_indicator_color="#62efac", annunciator_lens="#85949d", font_size=17)
    ready["binding_y"].update(source="telemetry", telemetry_address="/star-citizen/flight-ready",
                              telemetry_argument=1, telemetry_match="on")
    for index, action in enumerate(("v_toggle_all_doors", "v_toggle_all_doorlocks",
                                    "v_light_amplification_toggle", "v_atc_request", "v_atc_loading_area_request"), 1):
        control = next(control for control in FLIGHT_CONTROLS if control.action == action)
        row, col = divmod(index, 3)
        command_button(page, control, source, 650 + col * 209, 854 + row * 100, 201, 90)
        widget = page["widgets"][-1]
        widget["label"] = widget["label"].upper()
        widget["style"].update(annunciator_effect="wide_bar", fill="#25292f", font_color="#eef4f8",
                               annunciator_lens="#41494f", font_size=17)
        if action == "v_light_amplification_toggle":
            widget["label"] = "LAMP"
            widget["style"].update(image_path=str((ASSET_DIR / "lamp.png").resolve()), annunciator_icon_scale=2.1)


def component(page, key, part, label, x, y, width, height):
    add(page, "label", label, x, y, width, height, label + "  ·  WEB", web_component=f"sc:{key}:{part}",
        font_color="#83d6d3", font_size=18, fill="#132635", border="#426476", show_label=True)


# Explicit station bays keep every page inside one landscape frame.
WIDTH, HEIGHT = 1920, 1080
TOP, BODY = 130, 930


def bays(key):
    # Each entry is x, y, width, height. Controls use the optional fifth value for columns.
    if key in ("flight", "combat"):
        slots = {"shields": (1430, TOP, 470, 362), "limiters": (1430, 502, 470, 158)}
        if key == "flight":
            slots["actions"] = (1430, 670, 470, 390)
        else:
            slots.update(actions=(1430, 670, 470, 188), collections=(1430, 868, 470, 192),
                         **{"countermeasure-counts": (20, 910, 550, 150)})
        return (20, TOP, 550, BODY if key == "flight" else 770), (584, TOP, 832, BODY, 4), slots
    if key == "main":
        return (20, TOP, 606, BODY), (640, 785, 640, 275, 3), {
            "shields": (640, 258, 640, 551), "actions": (1294, TOP, 606, BODY)}
    if key == "ship":
        return (20, TOP, 590, BODY), (624, TOP, 670, 678, 3), {
            "shields": (1308, TOP, 592, 490), "collections": (1308, 632, 592, 428),
            "actions": (624, 820, 670, 240)}
    if key in ("mining", "scanning", "salvage"):
        return (20, TOP, 890, 400), (924, TOP, 976, 406, 3), {
            "readings": (924, 550, 976, 510), "shields": (20, 540, 890, 520)}
    if key == "emotes":
        return None, (20, TOP, 640, 378, 3), {
            "actions": (674, TOP, 1226, BODY), "shields": (20, 518, 640, 542)}
    if key == "environment":
        return (20, TOP, 1200, BODY), (1234, TOP, 666, 252, 1), {"shields": (1234, 392, 666, 668)}
    if key == "ifcs":
        return (20, TOP, 790, BODY), None, {"actions": (824, TOP, 1076, 366), "shields": (824, 506, 1076, 554)}
    part = {"contract": "collections", "debug": "charts"}[key]
    return (20, TOP, 960, 400), None, {part: (994, TOP, 906, BODY), "shields": (20, 540, 960, 520)}


def flash_in_transit(item):
    item["style"].update(blink_transition_only=True, gps_transition_color="#ffad24")
    item["blink"].update(enabled=True, while_on=True, hz=1.5)


def status_banks(key):
    power = ("Ship power", 4, (("Power", "main-power"), ("Engines", "engines"),
                               ("Shields", "shields"), ("Weapons", "weapons-power")))
    configuration = ("Flight configuration", 3, (("Landing gear", "gear"), ("VTOL", "vtol"),
                                                   ("Wings / transform", "wings")))
    if key == "main":
        return (power, configuration,
                ("Ship status", 3, (("Landed", "landed"), ("Breathable air", "actor/environment/breathable-atmosphere"),
                                    ("Lights", "lights"))),
                ("Ship mode", 2, tuple((label, "master-mode") for label in MASTER_MODES)),
                ("Operator stations", 3, (*((label, "actor/state/operator-mode") for label in OPERATOR_STATIONS),
                                          ("Emotes", None))))
    if key == "flight":
        return (configuration,)
    if key == "ship":
        return (power, ("Auxiliary systems", 3, (("Coolers", "coolers"), ("Life support", "life-support"),
                                                ("Gravity", "gravity-generators"), ("Sensors", "sensors"),
                                                ("Generators", "shield-generators"), ("Emitters", "shield-emitters"))))
    if key == "ifcs":
        modes = {m.path: (m.name, f"vehicle/flight/settings/ifcs-{m.path}/active") for m in IFCS_PANELS[key]}
        return tuple((heading, 2, tuple(modes[path] for path in paths)) for heading, paths in (
            ("Flight control", ("core", "command-behaviour", "coupled", "cruise-mode")),
            ("Limits and stability", ("g-safe", "speed-limiter", "stability", "esp")),
            ("Environmental assists", ("gravity-compensation", "wind-compensation",
                                       "proximity-assist", "proximity-assist-landing")),
        ))
    return ()


def render_banks(page, banks, box):
    x, y, width, height = box
    pitch = 92 if width > 700 else 76
    for heading, columns, entries in banks:
        first = len(page["widgets"])
        rows = ceil(len(entries) / columns)
        panel(page, heading + " background", x, y, width, 38 + rows * pitch, "#172a38")
        text(page, heading.upper(), x + 10, y + 2, width - 20, 28, 16, "#85c9dc")
        cell = (width - 16) // columns
        for i, (name, path) in enumerate(entries):
            row, col = divmod(i, columns)
            deployment = path in ("gear", "vtol", "wings")
            item = add(page, "svg_annunciator", name, x + 10 + col * cell, y + 32 + row * pitch,
                       cell - 4, pitch - 6, name.upper(), annunciator_button_mode="indicator",
                       annunciator_effect="diffuse", gps_indicator_color="#62efac", annunciator_lens="#85949d",
                       font_size=18 if width > 700 else 14, show_label=True)
            match = "deployed" if deployment else ""
            if path == "master-mode":
                match = MASTER_MODES[name]
                item["style"]["gps_indicator_color"] = "#6acbff" if name == "NAV" else "#ffb446"
            if name in OPERATOR_STATIONS or name == "Emotes":
                match, station = OPERATOR_STATIONS.get(name, ("", "emotes"))
                item["style"].update(annunciator_button_mode="momentary", cockpit_sound="navigation",
                                     web_target_page_id=COCKPIT_IDS[station], gps_indicator_color="#66d9ff",
                                     annunciator_effect="wide_bar", font_color="#eef4f8", fill="#25292f",
                                     annunciator_lens="#41494f", font_size=17)
            if path:
                item["binding_y"].update(source="telemetry", telemetry_address="/star-citizen/" + path,
                                         telemetry_argument=1, telemetry_match=match)
            if deployment:
                item["style"]["annunciator_state_colors"] = {"retracted": "#429cff"}
                item["binding_y"]["transition_values"] = "deploying,retracting"
                flash_in_transit(item)
        for widget in page["widgets"][first:]:
            widget["id"] = identity(f"{page['id']}:bank:{heading}:{widget['name']}")
        y += 48 + rows * pitch
    return x, y, width, height - (y - box[1])


def render_readings(page, groups, box):
    if not groups:
        return
    x, y, w, h = box
    count = sum(len(rows) for _, rows in groups)
    step = (h - 43 * len(groups) + 10) // count
    caption = min(360, round(w * .44))
    for heading, rows in groups:
        panel(page, heading + " background", x, y, w, 33 + step * len(rows), "#172a38")
        text(page, heading.upper(), x + 10, y + 2, w - 20, 28, 16, "#85c9dc")
        y += 31
        for label, path, *_ in rows:
            height = min(58, step - 5)
            top = y + (step - height) // 2
            label_item = text(page, label, x + 8, top, caption - 14, height, 14 if w < 650 else 18)
            if w < 650:
                label_item["label"] = {"Distance remaining (m)": "Remaining (m)",
                                       "Fallback convergence enabled": "Fallback convergence",
                                       "Turret light amplification": "Turret night vision"}.get(label, label)
            cells = 18 if w < 650 else (36 if path.endswith(("name", "text", "title")) else 20)
            display(page, label, path, x + caption, top, w - caption - 10, cells, height)
            y += step
        y += 12


def render_commands(page, commands, source, box, id_offset):
    if not commands:
        return
    x, y, w, h, columns = box
    groups = [(title, [c for c in controls if c.widget or c.action]) for title, controls in commands]
    rows = sum(ceil(len(controls) / columns) for _, controls in groups)
    step = min(110, (h - 32 * len(groups)) // rows)
    pitch = (w + 6) // columns
    for heading, controls in groups:
        text(page, heading.upper(), x, y, w, 28, 16, "#85c9dc")
        y += 32
        for i, control in enumerate(controls):
            col, row = i % columns, i // columns
            command_button(page, control, source, x + pitch * col, y + step * row, pitch - 6, step - 6, id_offset)
        y += step * ceil(len(controls) / columns)


def build():
    stock, _ = read_package(ASSET_DIR / "SC Flight Operations.gexoverlay")
    source = {w["id"]: w for p in stock["pages"] for w in p["widgets"]}
    pages = {key: new_page("SC · " + row[0], WIDTH, HEIGHT) for key, row in PAGES.items()}
    web = Path(__file__).resolve().parents[1] / "gremlin/ui/obs_overlay/web"
    sources = {"web_" + kind: (web / f"sc-cockpit.{kind}").read_text(encoding="utf-8") for kind in ("js", "css")}
    for key, page in pages.items():
        page["id"] = COCKPIT_IDS[key]
        page["canvas"].update(sources)
    for key, page in pages.items():
        title, groups, commands, _ = PAGES[key]
        heading = text(page, "STAR CITIZEN   /   " + title.upper(), 20, 9, 678, 48, 26, "#f4ba71")
        heading["style"]["web_component"] = "station:" + key
        display(page, "Ship name", "vehicle/display-name", 726, 12, 1174, 56, 46)
        for i, (target, other) in enumerate(pages.items()):
            label = PAGES[target][0]
            button = add(page, "svg_garmin_ap", label, 20 + 157 * i, 64, 151, 58, label,
                         web_target_page_id=other["id"], cockpit_sound="navigation", font_size=16,
                         show_label=True, gps_indicator_color="#61ff99")
            # Unbound lamps normally rest dark. The current station starts illuminated.
            button["binding"]["invert"] = target == key
        readings_box, commands_box, slots = bays(key)
        # The original layout used a panel and heading plus two widgets per reading.
        command_start = len(page["widgets"]) + sum(2 + 2 * len(rows) for _, rows in groups)
        if key == "main":
            groups = [(heading, [row for row in rows if row[1] not in
                                 ("flight-ready", "vehicle/doors/open-state", "vehicle/doors/lock-state")])
                      for heading, rows in groups]
        banks = status_banks(key)
        if banks:
            replaced = {path for _, _, entries in banks for _, path in entries}
            groups = [(title, [row for row in rows if row[1] not in replaced]) for title, rows in groups]
            readings_box = render_banks(page, banks, readings_box)
        render_readings(page, groups, readings_box)
        if key == "main":
            commands = ()  # The interactive component bank includes live feedback and setter-only builds.
            main_instruments(page, source)
        if key == "combat":
            # Preserve the command IDs that followed the old allocation pad.
            command_start += 8
        if key == "emotes":
            # The remaining emotes are discovered from the current game build.
            commands = (("Quick emotes", tuple(Control(name.title(), "emote_" + name) for name in
                         ("wave", "salute", "agree", "disagree", "cheer", "clap", "point", "bow", "wait"))),)
        render_commands(page, commands, source, commands_box, command_start - len(page["widgets"]))
        labels = {
            "shields": "Shield faces", "limiters": "Flight limiters",
            "countermeasure-counts": "Countermeasures", "collections": "Live equipment and objectives",
            "charts": "Frame rate history", "actions": "Live switches and game actions",
            "readings": "Build-specific telemetry",
        }
        for part, bounds in slots.items():
            component(page, key, part, labels[part], *bounds)
        # Keep the non-overlapping lamps together above one shared background image.
        page["widgets"].sort(key=lambda widget: bool(widget["style"].get("svg_annunciator")))
        for z, widget in enumerate(page["widgets"]):
            widget["z"] = z
        page["widgets"] = [compact_widget(item) for item in page["widgets"]]
    layout = dict(version=SCENE_VERSION, active_page_id=COCKPIT_IDS["main"], pages=list(pages.values()))
    destination = ASSET_DIR / "SC Cockpit.gexoverlay"
    _export_layout(OverlayScene(bind_events=False), layout, destination)
    read_package(destination)
    print(f"Wrote {len(pages)} stations to {destination}")


if __name__ == "__main__":
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    build()
