"""Build separate Star Citizen flight profiles and append new Companion pages.

Run python -m tools.bitfocus_flight_decks --help. Does not run the StarDeck installer.
"""
from __future__ import annotations

import argparse
import copy
import hashlib
import json
import tempfile
import uuid
import zipfile
from dataclasses import asdict
from pathlib import Path

from lxml import etree
from PySide6 import QtWidgets

from gremlin.bitfocus import Button, Companion, Page, navigation, surfaces

SC = "/star-citizen/"
INSTR = SC + "vehicle/flight/instruments/"
SPEED_DOWN = "/gex/flight/speed/down"
SPEED_UP = "/gex/flight/speed/up"
XL = "Stream Deck XL"
LIVE = "Loupedeck Live"
# Legend, native GEX OSC button, telemetry path and optional local StarDeck image family.
SYSTEMS = {
    "gear": ("GEAR", "/gear_toggle", "gear", "gear"),
    "vtol": ("VTOL", "/vtol_toggle", "vtol", "vtol"),
    "wings": ("WINGS", "/extend_toggle", "wings", "transformation"),
    "power": ("POWER", "/power_toggle", "main-power", "pwr_all"),
    "engines": ("ENGINES", "/engine_toggle", "engines", "pwr_engines"),
    "lights": ("LIGHTS", "/lights_toggle", "lights", "lights"),
    "ready": ("READY", "/flight_ready", "flight-ready", ""),
    "shields": ("SHIELDS", "/shield_toggle", "shields", "pwr_shields"),
    "doors": ("DOORS", "/doors_toggle", "vehicle/doors/open-state", "doors_open"),
    "lock": ("LOCK", "/lock_toggle", "vehicle/doors/lock-state", "doors_lock"),
}


def artwork(package: Path, directory: Path) -> dict:
    """Copy only named static PNGs into the user's local artwork directory."""
    assets = {}
    directory.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(package) as archive:
        for key, (_, _, _, family) in SYSTEMS.items():
            if not family:
                continue
            states = {}
            for state in ("on", "off", "unknown", "deploying", "retracting"):
                filename = f"{family}_{state}.png"
                source = "com.cloudimperiumgames.stardeck.sdPlugin/imgs/derived/" + filename
                if source not in archive.namelist():
                    continue
                data = archive.read(source)
                if not data.startswith(b"\x89PNG\r\n\x1a\n"):
                    raise ValueError(f"Invalid art for {filename}")
                path = directory / filename
                if path.exists() and path.read_bytes() != data:
                    raise FileExistsError(path)
                if not path.exists():
                    path.write_bytes(data)
                states[state] = str(path)
            if "off" in states:
                states["retracted"] = states["off"]
            assets[key] = states
    return assets


def add_speed_inputs(tree):
    """Reuse the actual primary and latched wheel bindings, including their shared PID state."""
    stick, = tree.xpath('//devices/device[@name="LEFT VPC Stick WarBRD"]')
    step, = stick.xpath('./mode[@name="Default"]/button//vjoyremap[@mode="VJoySetAxisStepped" and @comment="speed axis increase"]')
    primary = step.xpath("ancestor::button")[0].get("id")
    secondary = step.get("stepped-input-id")
    if (not secondary or step.get("stepped-device-id") != stick.get("device-guid")
            or step.get("latched") != "True" or step.get("step-dir") != "1"):
        raise ValueError("Expected a latched wheel pair on the left VPC stick")
    mode, = tree.xpath('//devices/device[@name="OSC"]/mode[@name="Default"]')
    for address, target in ((SPEED_DOWN, secondary), (SPEED_UP, primary)):
        if mode.find(f"input[@cmd='{address}']") is not None:
            raise ValueError(f"OSC input already exists: {address}")
        item = etree.SubElement(mode, "input", guid=str(uuid.uuid4()), cmd=address, data="1.0", mode="button",
                                cmd_mode="cmd", source_index="0", min="0.0", max="1.0",
                                autorelease="True", autorelease_delay="50")
        container = etree.SubElement(item, "container", container_id=uuid.uuid4().hex, type="basic", priority="0")
        actions = etree.SubElement(container, "action-set", guid=uuid.uuid4().hex, **{"set-guid": uuid.uuid4().hex})
        etree.SubElement(actions, "trigger", id=uuid.uuid4().hex, action_id=uuid.uuid4().hex,
                         device=stick.get("device-guid"), input=target, mode="pulse", actual="False",
                         **{"input-type": "button", "exec-on-press": "True", "exec-on-release": "False",
                            "pulse-delay": "35"})
    return {item.get("cmd") for item in mode.findall("input") if item.find("container") is not None}


def readout(title, path, width=1, digits=0, color="#7ed8ff"):
    return Button(mode="Readout", label=title + "\n{value}", feedback=INSTR + path, span=width,
                  color=color, size=34 if width > 1 else 23, decimals=digits)


def command(label, path):
    return Button(command=path, feedback=path, label=label, size=23, color="#e0edf5")


def system(key, assets=None):
    title, path, field, _ = SYSTEMS[key]
    images = (assets or {}).get(key)
    if images:
        return Button(command=path, feedback=SC + field, image=images.get("unknown", ""),
                      state_images=images, mode="Button")
    return Button(command=path, feedback=SC + field, mode="Annunciator", label=title, size=25)


def flight_pages(first, groups, connection, assets):
    flight, systems, live, instruments = [
        Page("GEX " + title, model, groups[model], connection)
        for title, model in (("Flight XL", XL), ("Systems XL", XL), ("Flight Live", LIVE), ("Instruments Live", LIVE))
    ]
    flight.buttons = {
        "0,0": readout("SPEED", "speed", 3), "0,3": readout("ALTITUDE", "altitude", 3),
        "0,6": readout("HEADING", "heading", 2),
        "2,0": readout("RADAR ALT", "radar-altitude", 2), "2,2": readout("VERT SPEED", "vertical-speed-indicator", 2, 1),
        "2,4": readout("G", "g-meter/current", 1, 1), "2,5": system("lock"), "2,6": system("doors"),
        "2,7": command("ATC", "/atc_request"),
        "3,0": command("LIMIT\n-", SPEED_DOWN), "3,1": command("LIMIT\n+", SPEED_UP),
        "3,2": command("NIGHT\nVISION", "/nightvision_toggle"), "3,3": command("SCAN", "/scan_mode"),
        "3,4": command("FLIGHT", "/flight_mode"), "3,5": command("DOCK", "/dock_request"),
        "3,6": command("OVERLAY", "/overlay_toggle"),
        "3,7": Button(label="SYSTEMS\n>", destination=first + 1, size=24, color="#ffa94e"),
    }
    for col, key in enumerate(("gear", "vtol", "wings", "ready", "power", "engines", "lights", "shields")):
        flight.buttons[f"1,{col}"] = system(key)
    for col, key in enumerate(("gear", "vtol", "wings", "power", "engines", "lights", "doors", "lock")):
        systems.buttons[f"0,{col}"] = system(key, assets)
    for col, (label, stem) in enumerate((("WPN", "weapons"), ("SHLD", "to_shields"), ("ENG", "engine"))):
        for row, sign, direction in ((1, "+", "inc"), (2, "-", "dec")):
            systems.buttons[f"{row},{col}"] = command(label + "\n" + sign, f"/power_{stem}_{direction}")
    for row, col, side in ((1, 4, "top"), (1, 5, "front"), (1, 6, "left"), (1, 7, "right"),
                           (2, 4, "bottom"), (2, 5, "back"), (2, 6, "reset")):
        systems.buttons[f"{row},{col}"] = command("SHIELD\n" + side.upper(), "/shield_" + side)
    systems.buttons.update({"1,3": command("MFD >", "/mfd_cycle_right"), "2,3": command("< MFD", "/mfd_cycle_left"),
                            "2,7": command("POWER\nEQUAL", "/power_equal"),
                            "3,0": readout("SPEED", "speed", 2), "3,2": readout("ALTITUDE", "altitude", 2),
                            "3,4": system("shields", assets), "3,5": system("ready"),
                            "3,6": command("ATC", "/atc_request"),
                            "3,7": Button(label="<\nFLIGHT", destination=first, size=24, color="#ffa94e")})
    for page, other in ((live, first + 3), (instruments, first + 2)):
        page.buttons = {
            "0,0": Button(left=SPEED_DOWN, right=SPEED_UP, destination=other, label="LIMIT", size=22),
            "0,1": Button(label="SPD", size=20),
            "1,0": Button(left="/power_engine_dec", right="/power_engine_inc", command="/power_equal", label="ENG"),
            "1,1": Button(label="ENG", size=20),
            "2,0": Button(left="/vol_dec", right="/vol_inc", command="/vol_mute", label="VOL"),
            "2,1": Button(label="VOL", size=20),
            "0,7": Button(left="/power_to_shields_dec", right="/power_to_shields_inc", command="/shield_reset", label="SHLD"),
            "0,6": Button(label="SHLD", size=20),
            "1,7": Button(left="/power_weapons_dec", right="/power_weapons_inc", command="/power_equal", label="WPN"),
            "1,6": Button(label="WPN", size=20),
            "2,7": Button(left="/mfd_cycle_left", right="/mfd_cycle_right", command="/mfd_mode_comms", label="MFD"),
            "2,6": Button(label="MFD", size=20),
            "3,0": Button(label="PAGE", destination=other),
            "3,1": command("ATC", "/atc_request"), "3,2": command("SCAN", "/scan_mode"),
            "3,3": command("FLIGHT", "/flight_mode"), "3,4": command("DOCK", "/dock_request"),
            "3,5": command("VISION", "/nightvision_toggle"), "3,6": command("DOORS", "/doors_toggle"),
            "3,7": command("LIGHTS", "/lights_toggle"),
        }
    live.buttons.update({"0,2": readout("SPEED", "speed", 2), "0,4": readout("ALTITUDE", "altitude", 2)})
    for index, key in enumerate(("gear", "vtol", "wings", "ready", "power", "engines", "lights", "shields")):
        live.buttons[f"{1 + index // 4},{2 + index % 4}"] = system(key)
    instruments.buttons.update({
        "0,2": readout("RADAR ALT", "radar-altitude", 2), "0,4": readout("VERT SPEED", "vertical-speed-indicator", 2, 1),
        "1,2": readout("HEADING", "heading", 2), "1,4": readout("G FORCE", "g-meter/current", 2, 1),
        "2,2": system("gear", assets), "2,3": system("vtol", assets), "2,4": system("wings", assets),
        "2,5": Button(label="< FLIGHT", size=22, destination=first + 2, color="#ffa94e"),
    })
    return [flight, systems, live, instruments]


def save_copy(original, destination, pages):
    tree = copy.deepcopy(original)
    root = tree.getroot()
    for node in root.xpath("./bitfocus | ./plugins/plugin/instance/PLUGIN/bitfocus"):
        node.getparent().remove(node)
    etree.SubElement(root, "bitfocus").text = json.dumps([asdict(page) for page in pages])
    with destination.open("xb") as file:
        tree.write(file, encoding="utf-8", xml_declaration=True)
    print("Saved", destination)


def fingerprint(client, number):
    return hashlib.sha256(json.dumps(client.export(number), sort_keys=True).encode()).hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--profile", type=Path, default=Path.home() / "Joystick Gremlin Ex/sc ex.xml")
    parser.add_argument("--package", type=Path, required=True)
    parser.add_argument("--publish", action="store_true", help="Append five pages and create two new profiles")
    args = parser.parse_args()
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    profile = etree.parse(str(args.profile))
    messages = add_speed_inputs(profile)
    targets = [args.profile.with_name(args.profile.stem + " - " + name + ".xml")
               for name in ("GEX Flight Decks", "GEX Loupedeck")]
    if args.publish and any(p.exists() for p in targets):
        raise FileExistsError("A demo profile already exists")
    with Companion() as client, tempfile.TemporaryDirectory() as tmp:
        before = client.pages()
        numbers = [p["id"] for p in before]
        groups = {panel: group for group, panel, _ in surfaces(client)}
        connections = client.connections()
        osc, = [cid for cid, info in connections.items() if info["moduleId"] == "generic-osc"
                and info["enabled"] and info["label"] == "osc"]
        asset_dir = args.profile.parent / "GEX Flight artwork" if args.publish else Path(tmp)
        assets = artwork(args.package, asset_dir)
        pages = flight_pages(len(before) + 1, groups, osc, assets)
        for page in pages:
            for key, button in page.buttons.items():
                for path in (button.command, button.left, button.right):
                    if path and path not in messages:
                        raise ValueError(f"Missing OSC action {path} on {page.name} {key}")
        exports = [page.build(connections) for page in pages]
        print("Validated", [page.name for page in pages], len(messages), "mapped OSC commands")
        if not args.publish:
            return
        if {p["name"] for p in before} & ({p.name for p in pages} | {"GEX Navigation Flight"}):
            raise ValueError("Flight pages already exist")
        hashes = [fingerprint(client, i + 1) for i in range(len(before))]
        for page, data in zip(pages, exports):
            if [p["id"] for p in client.pages()] != numbers:
                raise RuntimeError("Page order changed, stopping")
            page.number, page.identity = client.append(data)
            numbers.append(page.identity)
            print("Published", page.number, page.name, flush=True)
        nav = navigation(pages, "GEX Navigation Flight")
        nav.number, nav.identity = client.append(nav.build(connections))
        save_copy(profile, targets[0], [*pages, nav])
        save_copy(profile, targets[1], [pages[2], pages[3], nav])
        for i, checksum in enumerate(hashes, 1):
            if fingerprint(client, i) != checksum:
                raise RuntimeError(f"Original page {i} changed")
        print("Verified all original pages")


if __name__ == "__main__":
    main()

