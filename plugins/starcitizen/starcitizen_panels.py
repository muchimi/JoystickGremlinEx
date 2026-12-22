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


"""Native Overlay/Web pages delivered with the Star Citizen plugin."""

import json
import logging
from hashlib import sha256
from html import escape
from pathlib import Path
from uuid import NAMESPACE_URL, uuid5

from .cockpit_layout import PAGES as STATIONS

from gremlin import shared_state
from gremlin.ui.obs_overlay import OverlayManager
from gremlin.ui.obs_overlay.bindings import binding_is_configured
from gremlin.ui.obs_overlay.overlay_package import PackageImport, read_package
from gremlin.ui.obs_overlay.images import overlay_images_dir
from gremlin.ui.obs_overlay.package_media import install_media
from gremlin.ui.obs_overlay.overlay_input import restore_overlay_mappings_from_widgets

syslog = logging.getLogger("system")
ASSET_DIR = Path(__file__).resolve().parent / "panels"
PACKAGES = ("SC Ex Example.gexoverlay", "SC Flight Operations.gexoverlay", "SC Cockpit.gexoverlay")

LEGACY_LINKS = {
    "a266a5da-49d4-4d87-90c1-be37d539ec75": ("Star Citizen Telemetry", "main"),
    "dacbab3d-13c9-49e0-ba3c-4a9f8a5e9623": ("Star Citizen Flight Operations", "main"),
    "d123359b-f030-45da-aa61-3fae742eb309": ("Flight Control", "flight"),
    "4dcc2b47-8f32-46cb-bca7-d8fe0ed0c0fd": ("Power Allocation", "ship"),
    "5cae8321-4a37-4175-915f-598d6983975d": ("Targeting", "combat"),
    "80d99dfd-2d5f-4e41-bb0e-132a476e3443": ("Scanning", "scanning"),
    "12f96828-25d4-402e-ab6f-188b32630b0f": ("Mining", "mining"),
}
COCKPIT_IDS = {key: str(uuid5(NAMESPACE_URL, f"gex:star-citizen:cockpit:{key}")) for key in STATIONS}
PAGES = {**LEGACY_LINKS, **{ident: (f"SC · {STATIONS[key][0]}", key) for key, ident in COCKPIT_IDS.items()}}

# Geometry of the original variable-height stations. Never rearrange a user's custom layout.
_ORIGINAL_GEOMETRY = {
    "main": "e2ca7c4b0919b680", "flight": "60de3c58d2fdd89d", "combat": "cbf859103b12ccd5",
    "ship": "2c417ba13325070f", "mining": "65a5cf8b8d58cd28", "scanning": "065ef7e4247f7792",
    "salvage": "f13c73cf6c84450b", "ifcs": "57bb3fdda9b80b4a", "emotes": "d4b775515df39a37",
    "environment": "dc6db64a232a4a3f", "contract": "5937933643dbafb6", "debug": "2768dc59f1082e19",
}


# Stock geometry from versions 2 through 4 and the normalized widgets retired by this update.
# A changed readout, custom mapping or moved widget must never be discarded.
_LANDSCAPE_LAYOUTS = {
    "main": ("c4c5eeb4bbc8baa0", "5ff5f4fde552d497"),
    "flight": ("74031937f167babe", "a00a69e7815ee591"),
    "ship": ("0fdaa41038260495", "4c0d29117eff432d"),
    "ifcs": ("1184c8e6eae8fe8e", "d5719d7e7eac1600"),
    "combat": ("d9c96d1010dd0399", ("d8590d69cf4a24f5", "5b3b3128ebdbff0e")),
    "mining": ("a8c8162e79e4da81", None),
    "scanning": ("8c379fa401f7fbe9", None),
    "salvage": ("d42827a872a4e9cf", None),
    "emotes": ("510c3601b3ddb69d", None),
    "environment": ("394e438d628a8324", None),
    "contract": ("c5b07f94e522d96d", None),
    "debug": ("d6c30834ad9ed082", None),
}
_SVG_LAYOUTS = {
    "main": ("10d3008c617de7f3", "cad1e188a6798201"),
    "flight": ("66ee4cc796051ead", "b83f7cbc0e400e1f"),
    "ifcs": ("5f849a31ff582e38", None),
}
_STATION_LAYOUTS = {
    "main": ("0259009ef4eb9da9", "27ed646dacf65a88"),
    "ship": ("87f3e214652f34af", "cf2847929b73be83"),
    "mining": ("86fbd494e3056af2", None),
    "scanning": ("9e10fbdf93063b80", None),
    "salvage": ("37d318b79dec8c1c", None),
    "ifcs": ("f9e841a4d4eae5b1", None),
    "emotes": ("880e86592d73b876", None),
    "environment": ("6255245c14ab7789", None),
    "contract": ("a1f2ef063132053e", None),
    "debug": ("af66772d3943e135", None),
}


# Main before the enlarged flight controls, both packaged and installed (native navigation).
_FLIGHT_LAYOUTS = {"main": ("68a242e21ff53405", ("81c8adc327419d45", "806a46215a4a651f"))}


def _upgrade_main_light(page, template):
    # Use a new input ID so the old native night-vision keyboard mapping cannot
    # override the exterior-lights command when GEX restores profile containers.
    if page["id"] != COCKPIT_IDS["main"]:
        return False
    for index, old in enumerate(page["widgets"]):
        if (old["id"] == "034177d3-0340-52d6-889c-fd332ec156f0"
                and old["style"].get("web_component") == "control:v_light_amplification_toggle"
                and old["binding_y"].get("telemetry_address") == "/star-citizen/vehicle/flight/settings/flight-light-amplification"):
            new = next(w for w in template["widgets"] if w["style"].get("web_component") == "control:v_lights")
            page["widgets"][index] = {**new, **{field: old[field] for field in ("x", "y", "w", "h", "z")}}
            return True
    return False


def _upgrade_flight_data(scene, templates):
    """Move the original widgets together so saved bindings and artwork follow them."""
    flight, data = COCKPIT_IDS["flight"], COCKPIT_IDS["debug"]
    pages = [scene.page_by_id(key) for key in (flight, data)]
    for page, expected in zip(pages, ("7eac50d2181bbd21", "08f57d47cf79d018")):
        if not page or (page["canvas"]["width"], page["canvas"]["height"]) != (1920, 1080):
            return False
        geometry = sorted((w["id"], *(int(w[k]) for k in ("x", "y", "w", "h"))) for w in page["widgets"])
        if sha256(repr(geometry).encode()).hexdigest()[:16] != expected:
            return False
    previous = {w["id"]: w for page in pages for w in page["widgets"]}
    if previous.keys() != {w["id"] for key in (flight, data) for w in templates[key]["widgets"]}:
        return False
    for page in pages:
        widgets = []
        for new in templates[page["id"]]["widgets"]:
            widget = previous[new["id"]]
            widget.update({key: new[key] for key in ("x", "y", "w", "h", "z")})
            style = widget["style"]
            if style.get("font_size") in (14, 16, 18):
                style["font_size"] = new["style"]["font_size"]
            if style.get("web_component") in ("sc:flight:speed-units", "sc:flight:altitude-units"):
                style["web_component"] = new["style"]["web_component"]
            widgets.append(widget)
        page["widgets"] = widgets
    return True


def _rename_debug(page, template):
    changed = False
    if page["id"] == COCKPIT_IDS["debug"] and page["name"] == "SC · Debug":
        page["name"] = template["name"]
        changed = True
    defaults = {w["id"]: w for w in template["widgets"]}
    for widget in page["widgets"]:
        new = defaults.get(widget["id"])
        if new and new["label"] in ("Data", "STAR CITIZEN   /   DATA"):
            for field in ("label", "name"):
                if widget[field] == new[field].replace("Data", "Debug").replace("DATA", "DEBUG"):
                    widget[field] = new[field]
                    changed = True
    return changed


def _upgrade_lamps(page, template):
    station = PAGES[page["id"]][1]
    if station not in _LANDSCAPE_LAYOUTS or page["canvas"]["height"] != 1080:
        return False
    # The old night-vision button has a different ID from the exterior light.
    # Normalize it before comparing geometry, even on the first profile load.
    light_updated = _upgrade_main_light(page, template)
    items = []
    for widget in page["widgets"]:
        x, y, width, height = (int(widget[k]) for k in ("x", "y", "w", "h"))
        # Some Main layouts used half-height status lamps. Accept that variant
        # only when the rest of the geometry still matches a known layout.
        if station == "main" and (y, width, height) == (354, 190, 67) and x in (30, 224, 418):
            height = 134
        items.append((widget["id"], x, y, width, height))
    signature = sha256(repr(sorted(items)).encode()).hexdigest()[:16]
    # Stock layouts before the Flight Ready button was retired.
    if (station == "main" and signature in ("27c8652665648f44", "9c33fa6d443412ba", "f551a944bbf429a9",
                                            "6985dd9cec1ada79", "b8ba1ca57f23c994")
            or station == "flight" and signature == "77c848437d35f6c6"):
        retired = None
    else:
        for layouts in (_FLIGHT_LAYOUTS, _STATION_LAYOUTS, _SVG_LAYOUTS, _LANDSCAPE_LAYOUTS):
            if station in layouts and signature == layouts[station][0]:
                retired = layouts[station][1]
                break
        else:
            return light_updated
    previous = {w["id"]: w for w in page["widgets"]}
    ids = {w["id"] for w in template["widgets"]}
    # The watermark ID used to depend on the number of controls on the page.
    if station == "main" and retired is None:
        backdrop = next(w for w in template["widgets"] if w["name"] == "Cockpit watermark")
        for item in page["widgets"]:
            if item["name"] == "Cockpit watermark" and item["type"] == "image":
                previous.pop(item["id"])
                previous[backdrop["id"]] = item
                break
    if station in ("main", "flight"):
        ids.update(("81237058-f916-5037-aecb-27969d6e55c5", "8efc95f2-74eb-5101-96d1-fa08d8c4786b"))
    # Earlier retirement digests predate removal of the redundant status lamp.
    indicator = previous.get("71498ede-6b68-5f5d-94d2-39745a1b1644")
    if (station == "main" and indicator and indicator["label"] == "LIGHTS"
            and indicator["style"].get("annunciator_button_mode") == "indicator"
            and indicator["binding_y"].get("telemetry_address") == "/star-citizen/lights"
            and not indicator.get("containers") and not indicator["style"].get("image_path")):
        ids.add(indicator["id"])
    # Native containers vary per profile and stay in the profile's Overlay device.
    removed = [{k: v for k, v in widget.items() if k != "containers"}
               for ident, widget in previous.items() if ident not in ids]
    if removed:
        digest = sha256(json.dumps(removed, sort_keys=True).encode()).hexdigest()[:16]
        if digest not in (retired if isinstance(retired, tuple) else (retired,)):
            return light_updated
    widgets = []
    for new in template["widgets"]:
        widget = previous.get(new["id"], new)
        if station == "main" and new["style"].get("annunciator_button_mode") == "momentary" and new["y"] > 120:
            if widget["style"].get("annunciator_button_mode") == "indicator":
                widget["style"].update(annunciator_button_mode="momentary",
                                       web_component=new["style"]["web_component"],
                                       cockpit_sound=new["style"]["cockpit_sound"])
                if not widget.get("containers"):
                    widget["containers"] = new["containers"]
                if widget["label"] == widget["name"].upper():
                    widget["label"] = new["label"]
        if station == "main" and (widget["style"].get("font_size") in (14, 16, 17, 18)
                                  or (new["h"] == 64 and widget["style"].get("font_size") == 22)):
            widget["style"]["font_size"] = new["style"].get("font_size", widget["style"]["font_size"])
        if widget["type"] == "button" and new["style"].get("cockpit_sound") == "navigation":
            # Keep the profile's page-switch mapping when replacing the flat cap.
            widget.update(type=new["type"], binding=new["binding"])
            widget["style"] = dict(new["style"])
            if widget.get("containers"):
                widget["style"].pop("web_target_page_id", None)
        if new["style"].get("web_component") in ("control:v_toggle_all_doors", "control:v_toggle_all_doorlocks"):
            widget["style"]["annunciator_state_colors"] = new["style"]["annunciator_state_colors"]
            widget["binding_y"]["telemetry_match"] = new["binding_y"]["telemetry_match"]
        widget.update({field: new[field] for field in ("x", "y", "w", "h", "z")})
        if widget is not new and new["style"].get("svg_annunciator") and widget["type"] == "gps_button":
            for field in ("svg_annunciator", "annunciator_effect"):
                widget["style"].setdefault(field, new["style"][field])
            if colors := new["style"].get("annunciator_state_colors"):
                widget["style"].setdefault("annunciator_state_colors", colors)
            if new["style"].get("blink_transition_only") and not widget["blink"]["enabled"]:
                widget["style"]["blink_transition_only"] = True
                widget["blink"] = new["blink"]
        widgets.append(widget)
    page["widgets"] = widgets
    return True


def _upgrade_geometry(page, template):
    if not page or page["canvas"]["width"] != 1560:
        return False
    station = PAGES[page["id"]][1]
    original_height = {"main": 1322, "flight": 2130, "combat": 2342, "ship": 1730,
                       "ifcs": 930, "environment": 1002}.get(station, 720)
    if page["canvas"]["height"] != original_height:
        return False
    geometry = ("x", "y", "w", "h")
    items = sorted((w["id"], *(int(w[k]) for k in geometry)) for w in page["widgets"])
    if sha256(repr(items).encode()).hexdigest()[:16] != _ORIGINAL_GEOMETRY[station]:
        return False
    replacements = {w["id"]: w for w in template["widgets"] if w["name"] != "Cockpit watermark"}
    if replacements.keys() != {w["id"] for w in page["widgets"]}:
        return False
    for field in ("width", "height", "capture_width", "capture_height"):
        page["canvas"][field] = template["canvas"][field]
    for widget in page["widgets"]:
        new = replacements[widget["id"]]
        widget.update({k: new[k] for k in geometry})
        style = widget["style"]
        if kind := new["style"].get("cockpit_sound"):
            style.setdefault("cockpit_sound", kind)
        if widget["type"] == "button" and new["type"] == "gps_button" and style.get("fill") == "#203848":
            widget["type"] = new["type"]
            style.update(new["style"])
            if not binding_is_configured(widget["binding_y"]):
                widget["binding_y"] = new["binding_y"]
    return True


def open_page(prefix, page, path):
    if path:
        return 404, b"Not found", "text/plain; charset=utf-8"
    mounted_prefix = prefix()
    if mounted_prefix is None:
        return 503, b"Cockpit is unavailable", "text/plain; charset=utf-8"
    target = escape(f"{mounted_prefix}#{page}", quote=True)
    body = f'<meta http-equiv="refresh" content="0; url={target}"><a href="{target}">Open panel</a>'
    return 200, body.encode("utf-8"), "text/html; charset=utf-8"


def configure_instruments(page: dict) -> bool:
    """Upgrade stock readouts in place without moving widgets or replacing user bindings."""
    if page["id"] not in (COCKPIT_IDS["main"], COCKPIT_IDS["flight"], COCKPIT_IDS["debug"]):
        return False
    station = PAGES[page["id"]][1]
    changed = False
    for key in ("speed", "altitude"):
        path = "vehicle/flight/instruments/" + key
        for widget in page["widgets"]:
            if widget["type"] != "segment_display" or widget["style"].get("web_component") != "reading:" + path:
                continue
            binding = widget["binding"]
            if binding.get("source") != "telemetry" or binding.get("telemetry_address") != "/star-citizen/" + path:
                continue
            label = key.upper() if station == "main" else key.title()
            caption = next((item for item in page["widgets"] if item["type"] == "label"
                            and item["name"] == label + " caption" and item["label"] == label
                            and not item["style"].get("web_component")), None)
            if caption is not None:
                binding["telemetry_address"] = f"/star-citizen/{key}_display"
                caption["style"]["web_component"] = f"sc:{station}:{key}-units"
                changed = True
    return changed


# Replace only the bundled v9 artwork, preserving user-selected images.
_OLD_ICONS = {
    "control:v_power_toggle": "1f0f384005d59967f838abd516aaf9591cc392ee02ee5b3cc64bdcc3ec67a9ab.svg",
    "control:v_toggle_all_doors": "da55b5c0e77567079b2c849859d6d68faeaeaf3347fa681505eb402552951716.svg",
    "control:v_toggle_all_doorlocks": "4fa7eefefa0f024bc8ddd87f33e8a80296bc7c3e83c283d8676cf277307449e6.svg",
    "control:v_lights": "75987065e56bff0526b45d3b064de47e74b9814184c2c0014ec7a699394a0e2b.svg",
    "control:v_toggle_landing_system": "73254c7666ad5274a5f80ff3fb4fc4b2cfa6811b4697befcd8c9656edfc0afc6.svg",
    "control:v_vtol_toggle": "7b0cd70e913fe1be85441899144a4ecfd2478729c6d3e46eac15a746bd503e66.svg",
    "control:v_transform_cycle": "5d17356667a1caadca8d9968bcea6c60d7d3d39382e5a279987a2480d401284e.svg",
    "control:v_ifcs_vector_decoupling_toggle": "9230d9558e0610ec66249aaea7f82f22178260ac6f9df883460cab1a54fdd99c.svg",
}


def _upgrade_surfaces(page, template):
    """Retain existing positions, bindings and custom artwork on earlier 16:9 stations."""
    if (page["canvas"]["width"], page["canvas"]["height"]) != (1920, 1080):
        return False
    changed = False
    defaults = {item["id"]: item for item in template["widgets"]}
    for widget in page["widgets"]:
        new = defaults.get(widget["id"])
        if not new:
            continue
        style = widget["style"]
        image = style.get("image_path")
        # Replace only the stock amber decoupling warning, preserving user bindings.
        flash = new.get("flash_binding") or {}
        if (flash.get("telemetry_match") == "off"
                and widget["binding_y"] == {**new["binding_y"], "transition_values": "off"}
                and widget["blink"] == {**new["blink"], "while_on": True}
                and style.get("blink_transition_only") and style.get("gps_transition_color") == "#ffad24"
                and not style.get("annunciator_flash_color")
                and not binding_is_configured(widget.get("flash_binding"))
                and not (widget.get("flash_binding") or {}).get("disabled_binding")):
            widget["binding_y"]["transition_values"] = ""
            widget["blink"]["while_on"] = False
            widget["flash_binding"] = flash
            style.pop("blink_transition_only", None)
            style["annunciator_flash_color"] = new["style"]["annunciator_flash_color"]
            changed = True
        if new["style"].get("annunciator_icon_position") == "left" and (
                not image or Path(image).name == _OLD_ICONS.get(style.get("web_component"))
                or (style.get("web_component") == "control:v_toggle_all_doors"
                    and Path(image).name == "26e35b2b851463fba8ebf5e374cb644e877b2b906446fbb903e225cbff675364.svg")):
            style.update(image_path=new["style"]["image_path"], annunciator_icon_position="left")
            changed = True
        if style.get("svg_annunciator") and new["style"].get("annunciator_effect") == "classic":
            if style.get("annunciator_lens") in ("#a6bbb9", "#85949d", "#41494f"):
                style["annunciator_lens"] = new["style"]["annunciator_lens"]
                changed = True
            if style.get("annunciator_effect") in ("diffuse", "wide_bar"):
                style["annunciator_effect"] = "classic"
                for field in ("fill", "font_color"):
                    style[field] = new["style"][field]
                changed = True
        if style.get("fill") == "#172a38" and new["style"].get("fill") == "#99172a38":
            style["fill"] = "#99172a38"
            changed = True
    backdrop = next((item for item in template["widgets"] if item["name"] == "Cockpit watermark"), None)
    if backdrop and not any(item["id"] == backdrop["id"] or item["type"] == "image" and
                            item["w"] >= 1920 and item["h"] >= 1080 for item in page["widgets"]):
        for widget in page["widgets"]:
            widget["z"] += 1
        page["widgets"].insert(0, backdrop)
        changed = True
    return changed


def install_panels(profile):
    """Append missing bundled pages and keep existing page edits and mappings."""
    if profile is not shared_state.current_profile:
        return False
    try:
        manager = OverlayManager()
        manager._ensure_current_profile_scene()
        scene = manager.scene
        existing = {page["id"] for page in scene.pages}
        for filename in PACKAGES:
            layout, assets = read_package(ASSET_DIR / filename)
            if filename == "SC Cockpit.gexoverlay":
                if assets:
                    install_media(layout, assets, Path(overlay_images_dir(scene)))
                    assets = {}
                upgraded = []
                templates = {p["id"]: scene._normalize_page(p) for p in layout["pages"] if p["id"] in existing}
                moved = _upgrade_flight_data(scene, templates)
                for normalized in templates.values():
                    current = scene.page_by_id(normalized["id"])
                    if not current:
                        continue
                    upgrade = _upgrade_geometry if current["canvas"]["width"] == 1560 else _upgrade_lamps
                    if current["id"] in (COCKPIT_IDS["flight"], COCKPIT_IDS["debug"]):
                        updated = moved
                    else:
                        updated = current["canvas"]["width"] in (1560, 1920) and upgrade(current, normalized)
                    updated |= _rename_debug(current, normalized)
                    updated |= _upgrade_surfaces(current, normalized)
                    if configure_instruments(current) or updated:
                        upgraded.append(current)
                if upgraded:
                    restore_overlay_mappings_from_widgets(scene, pages=upgraded, profile=profile, prefer_native=True)
                    scene._dirty = True
                    scene._emit()
            layout["pages"] = [page for page in layout["pages"] if page["id"] not in existing]
            if layout["pages"]:
                package = PackageImport(layout, assets)
                package.install(scene, {}, package.states, replace=False)
                existing.update(page["id"] for page in scene.pages)
    except (OSError, ValueError, RuntimeError):
        syslog.exception("Could not install the Star Citizen web panels")
        return False
    return PAGES.keys() <= existing
