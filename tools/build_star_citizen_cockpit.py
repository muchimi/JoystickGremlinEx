"""Build the editable live stations with python -m tools.build_star_citizen_cockpit."""

import os
from pathlib import Path
from copy import deepcopy
from math import ceil

from lxml import etree
from PySide6 import QtWidgets

from tools.build_overlay_demo_profile import add, compact_widget, identity, link, new_page, panel, text
from gremlin.ui.obs_overlay.model import OverlayScene, SCENE_VERSION
from gremlin.ui.obs_overlay.overlay_package import _export_layout, read_package
from gremlin.ui.obs_overlay.widget_outputs import remap_widget_outputs
from plugins.starcitizen.cockpit import CONTROL_FEEDBACK
from plugins.starcitizen.cockpit_layout import PAGES, IFCS_PANELS, Control, SHIELD_ALLOCATION, RELAY_AUDIO_ACTIONS
from plugins.starcitizen.starcitizen_panels import ASSET_DIR, COCKPIT_IDS


def display(page, label, path, x, y, width, cells=16, height=38):
    item = add(page, "segment_display", label, x, y, width, height, segment_count=cells,
               segment_layout="14", segment_decimals=2, fill_on="#80e1d6", fill="#06181d")
    item["binding"].update(source="telemetry", telemetry_address="/star-citizen/" + path, telemetry_argument=1)
    item["style"]["web_component"] = "reading:" + path


def command_button(page, control, source, x, y, width, height):
    status = CONTROL_FEEDBACK.get(control.action)
    annunciator = bool(status or control.label in {"NAV master mode", "SCM master mode", "Mining mode",
                                                   "Scanning mode", "Salvage mode", "Quantum mode"})
    if annunciator:
        caption = control.label.removeprefix("Toggle ").capitalize() if control.label.startswith("Toggle ") else control.label
        caption = {"Engage / disengage quantum": "Quantum drive", "LAMP · Night vision": "Night vision"}.get(caption, caption)
        item = add(page, "annunciator_button", control.label, x, y, width, height, caption,
                   annunciator_button_mode="momentary", gps_indicator_color="#65e7b9", font_size=14,
                   annunciator_lens="#a6bbb9", show_label=True)
        if status:
            path = status[0]
            match = {"gear": "deployed", "vtol": "deployed", "wings": "deployed",
                     "vehicle/doors/open-state": "open", "vehicle/doors/lock-state": "locked",
                     "vehicle/quantum-travel/state": "traveling"}.get(path, "on")
            item["binding_y"].update(source="telemetry", telemetry_address="/star-citizen/" + path,
                                     telemetry_argument=1, telemetry_match=match,
                                     transition_values="deploying,retracting,opening,closing,transition")
    else:
        item = add(page, "button", control.label, x, y, width, height, control.label, show_label=True,
                   font_size=14, border="#446c80", fill="#203848", fill_on="#34736e", font_color="#e5f6ff")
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
            "shields": (640, TOP, 640, 642), "actions": (1294, TOP, 606, BODY)}
    if key == "ship":
        return (20, TOP, 590, BODY), (624, TOP, 670, 678, 3), {
            "shields": (1308, TOP, 592, 490), "collections": (1308, 632, 592, 428),
            "actions": (624, 820, 670, 240)}
    if key in ("mining", "scanning", "salvage"):
        return (20, TOP, 890, BODY), (924, TOP, 976, 406, 3), {"readings": (924, 550, 976, 510)}
    if key == "emotes":
        return None, (20, TOP, 640, BODY, 3), {"actions": (674, TOP, 1226, BODY)}
    if key == "environment":
        return (20, TOP, 1200, BODY), (1234, TOP, 666, BODY, 1), {}
    part = {"ifcs": "actions", "contract": "collections", "debug": "charts"}[key]
    return (20, TOP, 960, BODY), None, {part: (994, TOP, 906, BODY)}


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


def render_commands(page, commands, source, box):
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
            if heading == "Shield allocation" and columns == 3 and control.label == "Aft":
                col = 1
            command_button(page, control, source, x + pitch * col, y + step * row, pitch - 6, step - 6)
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
            button = link(page, other, PAGES[target][0], 20 + 157 * i, 68, 151, 46)
            button["style"]["cockpit_sound"] = "navigation"
            if target == key:
                button["style"].update(fill="#22645f", border="#78d7c6")
        readings_box, commands_box, slots = bays(key)
        if key == "ifcs":
            groups = (("Flight control", tuple((mode.name, f"vehicle/flight/settings/ifcs-{mode.path}/active")
                                               for mode in IFCS_PANELS[key])), *groups)
        render_readings(page, groups, readings_box)
        if key == "main":
            commands = ()  # The interactive component bank includes live feedback and setter-only builds.
        if key in ("main", "ship"):
            commands = (*commands, ("Shield allocation", SHIELD_ALLOCATION))
        if key == "emotes":
            # The remaining emotes are discovered from the current game build.
            commands = (("Quick emotes", tuple(Control(name.title(), "emote_" + name) for name in
                         ("wave", "salute", "agree", "disagree", "cheer", "clap", "point", "bow", "wait"))),)
        render_commands(page, commands, source, commands_box)
        labels = {
            "shields": "Shield faces", "limiters": "Flight limiters",
            "countermeasure-counts": "Countermeasures", "collections": "Live equipment and objectives",
            "charts": "Frame rate history", "actions": "Live switches and game actions",
            "readings": "Build-specific telemetry",
        }
        for part, bounds in slots.items():
            component(page, key, part, labels[part], *bounds)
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
