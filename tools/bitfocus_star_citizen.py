"""Copy SC_SD, SC_LD and SC_SD_2 to fresh Companion pages and a new GEX profile.

Run from the source checkout with python -m tools.bitfocus_star_citizen.
Without --publish this only checks the exports and extracts local artwork.
"""
import argparse
import hashlib
import json
from dataclasses import asdict
from pathlib import Path

from lxml import etree
from PySide6.QtWidgets import QApplication

from gremlin.bitfocus import Companion, Page, surfaces, navigation, _read_v18, _write_v18

STATUS = {
    "/flight_ready": "flight-ready", "/power_toggle": "main-power", "/engine_toggle": "engines",
    "/lights_toggle": "lights", "/gear_toggle": "gear", "/extend_toggle": "wings", "/vtol_toggle": "vtol",
}
for system, field in (("weapons", "weapons-power"), ("to_shields", "shields"),
                      ("engine", "engines"), ("cooler", "coolers")):
    for direction in ("inc", "dec"):
        STATUS[f"/power_{system}_{direction}"] = field


def digest(obj):
    return hashlib.sha256(json.dumps(obj, sort_keys=True).encode()).hexdigest()


def steps(control):
    # Companion assigns new action IDs to every imported control.
    data = json.loads(json.dumps(control["steps"]))
    for step in data.values():
        for actions in step["action_sets"].values():
            for action in actions:
                action.pop("id", None)
    return data


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--profile", type=Path, default=Path.home() / "Joystick Gremlin Ex/sc ex.xml")
    parser.add_argument("--publish", action="store_true")
    args = parser.parse_args()
    target = args.profile.with_name(args.profile.stem + " - GEX Companion.xml")
    if target.exists():
        raise FileExistsError(target)
    tree = etree.parse(str(args.profile))
    plugin, = tree.xpath("//PLUGIN[@name='Star Citizen']")
    if tree.getroot().find("bitfocus") is not None or plugin.find("bitfocus") is not None:
        raise ValueError("Select the original profile without Companion pages")
    app = QApplication.instance() or QApplication([])
    with Companion() as client:
        pages = client.pages()
        numbers = {p["name"]: i for i, p in enumerate(pages, 1)}
        devices = {model: group for group, model, _ in surfaces(client)}
        originals = {n: digest(client.export(n)) for n in range(1, len(pages) + 1)}
        connections = client.connections()
        project = []
        links = {}
        for name, model in (("SC_SD", "Stream Deck XL"), ("SC_LD", "Loupedeck Live"), ("SC_SD_2", "Stream Deck XL")):
            if "GEX " + name in numbers:
                raise ValueError("A demo already exists")
            number = numbers[name]
            source = client.export(number)
            page = Page.capture(source, model, devices[model], target.parent / "GEX Companion artwork")
            for button in page.buttons.values():
                if button.command in STATUS:
                    button.feedback = "/star-citizen/" + STATUS[button.command]
                elif button.command and button.original["steps"]["0"]["action_sets"].get("up"):
                    button.feedback = button.command
            project.append(page)
            links[number] = len(pages) + len(project)
            print(page.name, len(page.buttons), "buttons,", sum(bool(b.feedback) for b in page.buttons.values()), "bindings")
        exports = [p.build(connections, links) for p in project]
        if not args.publish:
            return
        for page, data in zip(project, exports):
            if len(client.pages()) != len(pages) + project.index(page):
                raise RuntimeError("Page order changed during import")
            page.number, page.identity = client.append(data)
            print("Created", page.number, page.name, flush=True)
        nav = navigation(project, "GEX Navigation SC")
        data = nav.build(connections)
        nav.number, nav.identity = client.append(data)
        project.append(nav)
        exports.append(data)
        node = etree.SubElement(tree.getroot(), "bitfocus")
        node.text = json.dumps([asdict(p) for p in project])
        with target.open("xb") as f:
            tree.write(f, encoding="utf-8", xml_declaration=True)
        print(target)
        for n, checksum in originals.items():
            if digest(client.export(n)) != checksum:
                raise RuntimeError(f"Original export changed for page {n}")
        print("Verified all original exports")
        for page, data in zip(project, exports):
            if client.uses_modern_export():
                data = _read_v18(_write_v18(data))
            saved = client.export(page.number)["page"]
            assert saved["id"] == page.identity
            for row, cells in data["page"]["controls"].items():
                for col, raw in cells.items():
                    actual = saved["controls"][row][col]
                    assert actual["style"] == raw["style"], (page.name, row, col, "style")
                    assert steps(actual) == steps(raw), (page.name, row, col, "actions")
            print("Verified", page.name)


if __name__ == "__main__":
    main()
