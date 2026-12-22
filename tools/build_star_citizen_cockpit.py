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
    ANNUNCIATOR_ICONS, COUPLED_MODE, PAGES, IFCS_PANELS, Control, FLIGHT_READINGS, MAIN_CONTROLS, INSTRUMENTS, RELAY_AUDIO_ACTIONS, MASTER_MODES, POWER,
)
from plugins.starcitizen.starcitizen_panels import ASSET_DIR, COCKPIT_IDS, configure_instruments


def display(page, label, path, x, y, width, cells=16, height=38):
    item = add(page, "segment_display", label, x, y, width, height, segment_count=cells,
               segment_layout="14", segment_decimals=2, fill_on="#80e1d6", fill="#06181d")
    item["binding"].update(source="telemetry", telemetry_address="/star-citizen/" + path, telemetry_argument=1)
    item["style"]["web_component"] = "reading:" + path


def command_button(page, control, source, x, y, width, height, id_offset=0, widget_id=None):
    status = CONTROL_FEEDBACK.get(control.action)
    annunciator = bool(status or control.action in {"v_atc_request", "v_atc_loading_area_request"} or control.label in {"NAV master mode", "SCM master mode", "Mining mode",
                                                   "Scanning mode", "Salvage mode", "Quantum mode"})
    if annunciator:
        caption = control.label.removeprefix("Toggle ").capitalize() if control.label.startswith("Toggle ") else control.label
        caption = {"Engage / disengage quantum": "Quantum drive", "LAMP · Night vision": "Night vision"}.get(caption, caption)
        item = add(page, "svg_annunciator", control.label, x, y, width, height, caption,
                   annunciator_button_mode="momentary", gps_indicator_color="#65e7b9", font_size=14,
                   show_label=True, svg_annunciator=True,
                   annunciator_effect="classic")
        if symbol := ANNUNCIATOR_ICONS.get(control.action):
            item["style"].update(image_path=str((ASSET_DIR / "icons" / f"{symbol}.svg").resolve()),
                                 annunciator_icon_position="left")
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
            if control.action == COUPLED_MODE.toggle:
                flash_when_decoupled(item)
    else:
        item = add(page, "button", control.label, x, y, width, height, control.label, show_label=True,
                   font_size=14, border="#446c80", fill="#203848", fill_on="#34736e", font_color="#e5f6ff")
    # Keep command and container identities from the original text-only station.
    index = len(page["widgets"]) - 1 + id_offset
    item["id"] = widget_id or identity(f"{page['name']}:{index}:{control.label}")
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
    # Keep the original widget IDs so profile mappings follow relocated controls.
    def old_id(index, name):
        return identity(f"{page['name']}:{index}:{name}")

    def bank_id(heading, name):
        return identity(f"{page['id']}:bank:{heading}:{name}")

    def heading(name, x, y, w, h):
        panel(page, name + " background", x, y, w, h, "#172a38")
        text(page, name.upper(), x + 10, y + 3, w - 20, 30, 20, "#85c9dc")
        for widget in page["widgets"][-2:]:
            widget["id"] = bank_id(name, widget["name"])

    heading("Ship power", 20, 130, 1000, 180)
    for index, (name, control) in enumerate(zip(("Power", "Engines", "Shields", "Weapons"), POWER, strict=True)):
        command_button(page, control, source, 30 + 246 * index, 166, 241, 134,
                       widget_id=bank_id("Ship power", name))
        page["widgets"][-1].update(name=name, label=name.upper())

    render_banks(page, (("Ship status", 2, (("Landed", "landed"),
        ("Breathable air", "actor/environment/breathable-atmosphere"),
        ("Sensors", "sensors"), ("Life support", "life-support"))),),
        (20, 322, 464, 178), pitch=70)
    render_banks(page, (("Ship mode", 2, tuple((label, "master-mode") for label in MASTER_MODES)),),
                 (496, 322, 524, 178), pitch=140)

    # Use half the mode bank for the two indicators and half for the jump control.
    for i, indicator in enumerate(page["widgets"][-2:]):
        indicator.update(x=506 + 126 * i, w=122)
    jump = next(c for c in MAIN_CONTROLS if c.action == "v_toggle_qdrive_engagement")
    command_button(page, jump, source, 758, 354, 252, 134, widget_id=bank_id("Ship mode", jump.label))
    page["widgets"][-1]["label"] = "QUANTUM / JUMP"

    start = len(page["widgets"])
    panel(page, "Flight instruments", 1034, 130, 866, 156, "#172a38")
    for index, (label, path, *_) in enumerate(INSTRUMENTS[:3]):
        left = 1044 + 284 * index
        text(page, label.upper(), left, 136, 278, 40, 20, "#85c9dc")
        display(page, label, path, left, 181, 278, cells=9, height=95)

    panel(page, "Flight ready and access", 20, 512, 1000, 548, "#172a38")
    text(page, "FLIGHT CONTROLS", 30, 516, 980, 32, 20, "#85c9dc")
    for index, widget in enumerate(page["widgets"][start:], 48):
        widget["id"] = old_id(index, widget["name"])
    actions = ("v_toggle_all_doors", "v_toggle_all_doorlocks", "v_lights",
               "v_atc_request", "v_atc_loading_area_request", "v_toggle_landing_system", "v_vtol_toggle", "v_transform_cycle")
    for index, action in enumerate(actions):
        control = next(control for control in MAIN_CONTROLS if control.action == action)
        if index < 5:
            wid = old_id(58 + index, control.label)
            if index < 3:
                rect = (774, 550 + index * 126, 235, 120)
            else:
                rect = (30 + (index - 3) * 492, 928, 486, 120)
            caption = "LIGHTS" if action == "v_lights" else control.label.removeprefix("Toggle ").upper()
        else:
            name = ("Landing gear", "VTOL", "Wings / transform")[index - 5]
            wid = bank_id("Flight configuration", name)
            row, col = divmod(index - 5, 2)
            rect = (30 + col * 372, 550 + row * 189, 366, 183)
            caption = ("GEAR", "VTOL", "TRANSFORM")[index - 5]
        command_button(page, control, source, *rect, widget_id=wid)
        widget = page["widgets"][-1]
        widget["label"] = caption
        widget["style"]["font_size"] = 22
        if index >= 5:
            widget["name"] = name
    command_button(page, Control("Coupled", COUPLED_MODE.toggle), source, 402, 739, 366, 183,
                   widget_id=bank_id("Flight configuration", "Coupled"))
    page["widgets"][-1]["label"] = "COUPLED"
    component(page, "main", "shields", "Shield faces", 1034, 298, 866, 762)
    page["widgets"][-1]["id"] = old_id(63, "Shield faces")


def component(page, key, part, label, x, y, width, height):
    add(page, "label", label, x, y, width, height, label + "  ·  WEB", web_component=f"sc:{key}:{part}",
        font_color="#83d6d3", font_size=18, fill="#132635", border="#426476", show_label=True)


# Explicit station bays keep every page inside one landscape frame.
WIDTH, HEIGHT = 1920, 1080
TOP, BODY = 130, 930


def bays(key):
    # Each entry is x, y, width, height. Controls use the optional fifth value for columns.
    if key == "flight":
        return None, (20, TOP, 1320, BODY, 5), {
            "shields": (1354, TOP, 546, 404), "limiters": (1354, 544, 546, 150),
            "actions": (1354, 704, 546, 356)}
    if key == "combat":
        return (20, TOP, 550, 770), (584, TOP, 832, BODY, 4), {
            "shields": (1430, TOP, 470, 362), "limiters": (1430, 502, 470, 158),
            "actions": (1430, 670, 470, 188), "collections": (1430, 868, 470, 192),
            "countermeasure-counts": (20, 910, 550, 150)}
    if key == "main":
        return None, None, {}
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
    if key == "debug":
        return (682, 655, 604, 405), None, {
            "charts": (1300, TOP, 600, 400), "shields": (1300, 542, 600, 518)}
    return (20, TOP, 960, 400), None, {"collections": (994, TOP, 906, BODY), "shields": (20, 540, 960, 520)}


def flash_when_decoupled(item):
    item["binding_y"].update(telemetry_match="on", transition_values="")
    item["flash_binding"].update(source="telemetry", telemetry_address=item["binding_y"]["telemetry_address"],
                                 telemetry_argument=1, telemetry_match="off")
    item["style"]["annunciator_flash_color"] = "#429cff"
    item["blink"].update(enabled=True, hz=1.5)


def flash_in_transit(item):
    item["style"].update(blink_transition_only=True, gps_transition_color="#ffad24")
    item["blink"].update(enabled=True, while_on=True, hz=1.5)


def status_banks(key):
    power = ("Ship power", 4, (("Power", "main-power"), ("Engines", "engines"),
                               ("Shields", "shields"), ("Weapons", "weapons-power")))
    configuration = ("Flight configuration", 3, (("Landing gear", "gear"), ("VTOL", "vtol"),
                                                   ("Wings / transform", "wings")))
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


def render_banks(page, banks, box, pitch=None):
    x, y, width, height = box
    pitch = pitch or (92 if width > 700 else 76)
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
                       annunciator_effect="classic", gps_indicator_color="#62efac",
                       font_size=18 if width > 700 else 14, show_label=True)
            match = "deployed" if deployment else ""
            if path == "master-mode":
                match = MASTER_MODES[name]
                item["style"]["gps_indicator_color"] = "#6acbff" if name == "NAV" else "#ffb446"
            if path:
                item["binding_y"].update(source="telemetry", telemetry_address="/star-citizen/" + path,
                                         telemetry_argument=1, telemetry_match=match)
            if name == COUPLED_MODE.name:
                item["style"].update(image_path=str((ASSET_DIR / "icons" / "coupled.svg").resolve()),
                                     annunciator_icon_position="left")
                flash_when_decoupled(item)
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
    if page["id"] == COCKPIT_IDS["flight"]:
        # Keep the original command order and IDs. Each row groups related controls.
        start = len(page["widgets"])
        flight, power, allocation = groups
        controls = flight[1]
        rows = (controls[:5], controls[5:10], controls[10:16], controls[16:20], controls[20:])
        for (heading, buttons), lines in ((flight, rows), (power, (power[1],)), (allocation, ())):
            text(page, heading.upper(), x, y, w, 30, 19, "#85c9dc")
            y += 34
            if heading == "Flight controls":
                page["widgets"].append({"style": {}, "type": "reserved"})
            row_width = w
            if not lines:
                # Pair minus/plus horizontally and keep Reset away from the pairs.
                command_button(page, buttons[0], source, x + 1146, y, 174, 200, id_offset)
                lines = (buttons[1:7], buttons[7:])
                row_width = 1132
            for line in lines:
                pitch = (row_width + 8) // len(line)
                for col, control in enumerate(line):
                    command_button(page, control, source, x + col * pitch, y, pitch - 8, 96, id_offset)
                y += 103
        for widget in page["widgets"][start:]:
            if widget["type"] in ("button", "gps_button"):
                widget["style"]["font_size"] = 18
        return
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
    # Names and insertion order seed the original widget IDs, including native navigation mappings.
    pages["debug"]["name"] = "SC · Debug"
    moved_readings = []
    for key, page in pages.items():
        page["id"] = COCKPIT_IDS[key]
        page["canvas"].update(sources)
    for key, page in pages.items():
        title, groups, commands, _ = PAGES[key]
        heading = text(page, "STAR CITIZEN   /   " + ("DEBUG" if key == "debug" else title.upper()), 20, 9, 678, 48, 26, "#f4ba71")
        if key == "debug":
            heading["label"] = heading["label"].replace("DEBUG", "DATA")
            heading["name"] = heading["name"].replace("DEBUG", "DATA")
            groups = groups[-1:]
        heading["style"]["web_component"] = "station:" + key
        display(page, "Ship name", "vehicle/display-name", 726, 12, 1174, 56, 46)
        for i, (target, other) in enumerate(pages.items()):
            label = PAGES[target][0]
            button = add(page, "svg_garmin_ap", "Debug" if target == "debug" else label, 20 + 157 * i, 64, 151, 58, label,
                         web_target_page_id=other["id"], cockpit_sound="navigation", font_size=16,
                         show_label=True, gps_indicator_color="#61ff99")
            # Unbound lamps normally rest dark. The current station starts illuminated.
            button["binding"]["invert"] = target == key
            button["name"] = label
        readings_box, commands_box, slots = bays(key)
        if key == "flight":
            groups = FLIGHT_READINGS
        # The original layout used a panel and heading plus two widgets per reading.
        command_start = len(page["widgets"]) + sum(2 + 2 * len(rows) for _, rows in groups)
        if key == "main":
            groups = ()
        banks = status_banks(key)
        if key == "flight":
            # Build the old Flight widgets in their original ID sequence, then move them to Data.
            start = len(page["widgets"])
            render_banks(page, banks, (20, TOP, 648, 124))
            render_readings(page, groups[:1], (20, 254, 648, 806))
            render_readings(page, groups[1:], (682, TOP, 604, 513))
            moved_readings = page["widgets"][start:]
            groups = ()
        elif banks:
            replaced = {path for _, _, entries in banks for _, path in entries}
            groups = [(title, [row for row in rows if row[1] not in replaced]) for title, rows in groups]
            readings_box = render_banks(page, banks, readings_box)
        render_readings(page, groups, readings_box)
        if key == "main":
            commands = ()
            main_instruments(page, source)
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
        if key == "main":
            configure_instruments(page)
        for widget in page["widgets"]:
            style = widget["style"]
            if widget["type"] == "label" and style.get("fill") == "#172a38":
                style["fill"] = "#99172a38"
            if key == "main" and style.get("svg_annunciator") and widget["y"] > TOP:
                style["font_size"] = 17 if widget["h"] < 70 else 18 if widget["w"] < 210 else 22
        watermark = add(page, "image", "Cockpit watermark", 0, 0, WIDTH, HEIGHT,
                        image_path=str((ASSET_DIR / "cockpit-background.jpg").resolve()),
                        fill="#00000000", border_width=0, opacity=.42, show_label=False)
        if key == "flight":
            page["widgets"].remove(next(w for w in page["widgets"] if w["type"] == "reserved"))
            del page["widgets"][start:start + len(moved_readings)]
        if key == "debug":
            page["name"] = "SC · Data"
            page["widgets"].extend(moved_readings)
            configure_instruments(page)
        watermark["locked"] = True
        if key == "main":
            watermark["id"] = identity(f"{page['name']}:48:Cockpit watermark")
        page["widgets"].insert(0, page["widgets"].pop())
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
