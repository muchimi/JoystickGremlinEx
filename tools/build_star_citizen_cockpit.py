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
    ANNUNCIATOR_ICONS, COUPLED_MODE, PAGES, Control, FLIGHT_READINGS, MAIN_CONTROLS, INSTRUMENTS, RELAY_AUDIO_ACTIONS, MASTER_MODES, POWER,
)
from plugins.starcitizen.starcitizen_panels import ASSET_DIR, COCKPIT_IDS, RETIRED_FLIGHT_ID, configure_instruments


def display(page, label, path, x, y, width, cells=16, height=38):
    item = add(page, "segment_display", label, x, y, width, height, segment_count=cells,
               segment_layout="14", segment_decimals=2, fill_on="#80e1d6", fill="#06181d")
    item["binding"].update(source="telemetry", telemetry_address="/star-citizen/" + path, telemetry_argument=1)
    item["style"]["web_component"] = "reading:" + path


def command_button(page, control, source, x, y, width, height, id_offset=0, widget_id=None):
    status = CONTROL_FEEDBACK.get(control.action)
    annunciator = bool(status or control.action in {"v_atc_request", "v_atc_loading_area_request", "v_invoke_ping"} or control.label in {"NAV master mode", "SCM master mode", "Mining mode",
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
                 (496, 322, 402, 178), pitch=140)

    # Use half the mode bank for the two indicators and half for the jump control.
    for i, indicator in enumerate(page["widgets"][-2:]):
        indicator.update(x=506 + 95 * i, w=91)
    jump = next(c for c in MAIN_CONTROLS if c.action == "v_toggle_qdrive_engagement")
    command_button(page, jump, source, 696, 354, 192, 134, widget_id=bank_id("Ship mode", jump.label))
    page["widgets"][-1]["label"] = "QUANTUM / JUMP"

    start = len(page["widgets"])
    panel(page, "Flight instruments", 1034, 130, 866, 156, "#172a38")
    for index, (label, path, *_) in enumerate(INSTRUMENTS[:3]):
        left = 1044 + 284 * index
        text(page, label.upper(), left, 136, 278, 40, 20, "#85c9dc")
        display(page, label, path, left, 181, 278, cells=9, height=95)

    panel(page, "Flight ready and access", 20, 512, 878, 548, "#172a38")
    text(page, "FLIGHT CONTROLS", 30, 516, 858, 32, 20, "#85c9dc")
    for index, widget in enumerate(page["widgets"][start:], 48):
        widget["id"] = old_id(index, widget["name"])
    actions = ("v_toggle_all_doors", "v_toggle_all_doorlocks", "v_lights",
               "v_atc_request", "v_atc_loading_area_request", "v_toggle_landing_system", "v_vtol_toggle", "v_transform_cycle")
    for index, action in enumerate(actions):
        control = next(control for control in MAIN_CONTROLS if control.action == action)
        if index < 5:
            wid = old_id(58 + index, control.label)
            if index < 3:
                rect = (686, 550 + index * 126, 202, 120)
            else:
                rect = (30 + (index - 3) * 288, 928, 282, 120)
            caption = "LIGHTS" if action == "v_lights" else control.label.removeprefix("Toggle ").upper()
        else:
            name = ("Landing gear", "VTOL", "Wings / transform")[index - 5]
            wid = bank_id("Flight configuration", name)
            row, col = divmod(index - 5, 2)
            rect = (30 + col * 328, 550 + row * 189, 322, 183)
            caption = ("GEAR", "VTOL", "TRANSFORM")[index - 5]
        command_button(page, control, source, *rect, widget_id=wid)
        widget = page["widgets"][-1]
        widget["label"] = caption
        widget["style"]["font_size"] = 22
        if action == "v_lights":
            widget["style"]["annunciator_icon_opacity"] = .75
        if index >= 5:
            widget["name"] = name
    command_button(page, Control("Coupled", COUPLED_MODE.toggle), source, 358, 739, 322, 183,
                   widget_id=bank_id("Flight configuration", "Coupled"))
    page["widgets"][-1]["label"] = "COUPLED"
    component(page, "main", "shields", "Shield faces", 912, 322, 600, 738)
    page["widgets"][-1]["id"] = old_id(63, "Shield faces")
    component(page, "main", "limiters", "Speed and acceleration", 1524, 322, 376, 738)
    command_button(page, Control("Ping", "v_invoke_ping"), source, 606, 928, 282, 120,
                   widget_id=bank_id("Flight configuration", "Ping"))
    page["widgets"][-1]["label"] = "PING"
    page["widgets"][-1]["style"]["font_size"] = 22


def component(page, key, part, label, x, y, width, height):
    add(page, "label", label, x, y, width, height, label + "  ·  WEB", web_component=f"sc:{key}:{part}",
        font_color="#83d6d3", font_size=18, fill="#132635", border="#426476", show_label=True)


# Explicit station bays keep every page inside one landscape frame.
WIDTH, HEIGHT = 1920, 1080
TOP, BODY = 130, 930


def combat_controls(page, source):
    # Preserve the original native mapping IDs across the new panel layout.
    targets, weapons, turrets = (group for _, group in PAGES["combat"][2][:3])

    def key(control, index, label, x, y, w, h):
        command_button(page, control, source, x, y, w, h,
                       widget_id=identity(f"{page['name']}:{index}:{control.label}"))
        widget = page["widgets"][-1]
        widget["label"] = label
        widget["style"]["font_size"] = 25 if h > 130 else 22

    text(page, "TARGETING", 20, 302, 550, 32, 20, "#85c9dc")
    for i, label in enumerate(("Reticle", "Attacker", "Hostile", "Friendly", "Cycle all", "Unlock", "Subsystem", "Hail")):
        key(targets[i], 59 + i, label, 20 + i % 2 * 280, 340 + i // 2 * 97, 272, 89)
    text(page, "WEAPONS", 20, 732, 550, 32, 20, "#85c9dc")
    for i, label in enumerate(("Lag PIP", "Preset −", "Preset +", "Convergence +", "Convergence −")):
        x = 20 if not i else 20 + (i - 1) % 2 * 280
        key(weapons[i + 2], 70 + i, label, x, 770 + ((i + 1) // 2) * 99, 552 if not i else 272, 91)
    for i, label in enumerate(("Gimbal lock", "Staggered")):
        key(weapons[i], 68 + i, label, 1296 + i * 234, 302, 226, 176)
    text(page, "REMOTE TURRET", 1296, 490, 460, 34, 20, "#85c9dc")
    for i, label in enumerate(("Turret 1", "Turret 2", "Turret 3", "Exit", "Next", "Recenter")):
        key(turrets[i], 76 + i, label, 1296 + i % 2 * 234, 532 + i // 2 * 179, 226, 170)


def bays(key):
    # Each entry is x, y, width, height. Controls use the optional fifth value for columns.
    if key == "combat":
        return None, None, {
            "actions": (20, TOP, 1880, 158), "target": (586, 302, 696, 534),
            "countermeasure-counts": (586, 850, 696, 210), "limiters": (1770, 302, 130, 758)}
    if key == "main":
        return None, None, {}
    if key == "ship":
        return (20, TOP, 590, BODY), (624, TOP, 670, 678, 3), {
            "shields": (1308, TOP, 592, 490), "collections": (1308, 632, 592, 428),
            "actions": (624, 820, 670, 240)}
    if key == "scanning":
        return None, None, {"scanner": (20, TOP, 1010, BODY), "shields": (1044, TOP, 856, BODY)}
    if key == "mining":
        return None, None, {"scanner": (20, TOP, 1010, 420), "shields": (1218, TOP, 682, BODY),
                            "limiters": (1044, TOP, 160, BODY)}
    if key == "salvage":
        return None, None, {"scanner": (20, TOP, 1010, 420), "shields": (1044, TOP, 856, BODY)}
    if key in ("emotes", "ifcs"):
        return None, None, {"actions": (20, TOP, 1880, BODY)}
    if key == "environment":
        return None, None, {"readings": (20, TOP, 1440, BODY)}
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


def environment_controls(page, controls, source):
    # Retain the original visor and helmet command IDs when moving the controls.
    for index, control in enumerate(controls):
        wid = identity(f"{page['name']}:{51 + index}:{control.label}")
        command_button(page, control, source, 1480, 330 - index * 200, 420, 188, widget_id=wid)
        widget = page["widgets"][-1]
        widget["label"] = "HELMET" if control.action == "toggleEquipHelmet" else "WIPE VISOR"
        widget["style"]["font_size"] = 32
    air = add(page, "svg_annunciator", "Breathable atmosphere", 1480, 530, 420, 150, "BREATHABLE AIR",
              annunciator_button_mode="indicator", annunciator_effect="classic", gps_indicator_color="#62efac",
              font_size=26, show_label=True)
    air["binding_y"].update(source="telemetry", telemetry_address="/star-citizen/actor/environment/breathable-atmosphere",
                            telemetry_argument=1)
    for index, (label, path) in enumerate((("Pressure", "actor/vitals/pressure"),
                                          ("Atmospheric density", "vehicle/flight/instruments/atmospheric-density"))):
        y = 694 + index * 190
        text(page, label.upper(), 1480, y, 420, 42, 23, "#85c9dc")
        display(page, label, path, 1480, y + 46, 420, cells=10, height=130)


def industry_controls(page, key, controls, source):
    # Keep the original command IDs so existing keyboard and plugin mappings survive.
    rows = ((0, 1), (2, 6), (3, 4, 5)) if key == "mining" else (
        (0, 1, 2), (3, 4, 5), (6, 7, 8), (9, 10, 11))
    pitch = 510 // len(rows)
    for row, indices in enumerate(rows):
        width = 1020 // len(indices)
        for col, index in enumerate(indices):
            control = controls[index]
            wid = identity(f"{page['name']}:{29 + index}:{control.label}")
            command_button(page, control, source, 20 + col * width, 560 + row * pitch,
                           width - 10, pitch - 10, widget_id=wid)
            widget = page["widgets"][-1]
            widget["style"]["font_size"] = 26
            widget["label"] = control.label.removeprefix("Toggle ").removeprefix("Use ").upper()


def build():
    stock, _ = read_package(ASSET_DIR / "SC Flight Operations.gexoverlay")
    source = {w["id"]: w for p in stock["pages"] for w in p["widgets"]}
    pages = {key: new_page("SC · " + row[0], WIDTH, HEIGHT) for key, row in PAGES.items() if key in COCKPIT_IDS}
    web = Path(__file__).resolve().parents[1] / "gremlin/ui/obs_overlay/web"
    sources = {"web_" + kind: (web / f"sc-cockpit.{kind}").read_text(encoding="utf-8") for kind in ("js", "css")}
    # Names and insertion order seed the original widget IDs, including native navigation mappings.
    pages["debug"]["name"] = "SC · Debug"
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
            if i in (1, 2):
                # Preserve widget IDs by reserving the former Flight and Ship slots.
                page["widgets"].append({"type": "reserved", "style": {}})
            label = PAGES[target][0]
            button = add(page, "svg_garmin_ap", "Debug" if target == "debug" else label, 20 + 188 * i, 64, 182, 58, label,
                         web_target_page_id=other["id"], cockpit_sound="navigation", font_size=16,
                         show_label=True, gps_indicator_color="#61ff99")
            # Unbound lamps normally rest dark. The current station starts illuminated.
            button["binding"]["invert"] = target == key
            button["name"] = label
        readings_box, commands_box, slots = bays(key)
        # The original layout used a panel and heading plus two widgets per reading.
        command_start = len(page["widgets"]) + sum(2 + 2 * len(rows) for _, rows in groups)
        if key == "environment":
            environment_controls(page, commands[0][1], source)
            groups = commands = ()
        if key in ("mining", "salvage"):
            industry_controls(page, key, commands[0][1], source)
            groups = commands = ()
        if key in ("main", "combat", "ifcs", "scanning"):
            groups = ()
        if key == "scanning":
            commands = ()
        banks = status_banks(key)
        if banks:
            replaced = {path for _, _, entries in banks for _, path in entries}
            groups = [(title, [row for row in rows if row[1] not in replaced]) for title, rows in groups]
            readings_box = render_banks(page, banks, readings_box)
        render_readings(page, groups, readings_box)
        if key == "main":
            commands = ()
            main_instruments(page, source)
        if key == "combat":
            commands = ()
            combat_controls(page, source)
        render_commands(page, commands, source, commands_box, command_start - len(page["widgets"]))
        labels = {
            "target": "Target and weapon status",
            "scanner": "Scan focus and contacts",
            "shields": "Shield faces", "limiters": "Flight limiters",
            "countermeasure-counts": "Countermeasures", "collections": "Live equipment and objectives",
            "charts": "Frame rate history", "actions": "Live switches and game actions",
            "readings": "Build-specific telemetry",
        }
        for part, bounds in slots.items():
            if part == "readings" and key == "environment":
                labels[part] = "Environment and vitals"
            if part == "scanner" and key in ("mining", "salvage"):
                labels[part] = title + " gauges"
            if part == "actions" and key in ("ifcs", "combat", "emotes"):
                labels[part] = "Emotes" if key == "emotes" else "IFCS modes"
            if part == "limiters" and key == "mining":
                labels[part] = "Laser power"
            if part == "limiters" and key == "combat":
                labels[part] = "Turret speed"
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
        page["widgets"][:] = [w for w in page["widgets"] if w["type"] != "reserved"]
        if key == "debug":
            page["name"] = "SC · Data"
            # Preserve the original readout IDs when moving them from Flight to Data.
            legacy = {"name": "SC · Flight", "id": RETIRED_FLIGHT_ID, "widgets": [None] * 14}
            render_banks(legacy, status_banks("flight"), (20, TOP, 648, 124))
            render_readings(legacy, FLIGHT_READINGS[:1], (20, 254, 648, 806))
            render_readings(legacy, FLIGHT_READINGS[1:], (682, TOP, 604, 513))
            for widget in legacy["widgets"][14:]:
                if widget["style"].get("fill") == "#172a38":
                    widget["style"]["fill"] = "#99172a38"
                page["widgets"].append(widget)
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
