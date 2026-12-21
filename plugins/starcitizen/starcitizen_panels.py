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


def _upgrade_lamps(page, template):
    station = PAGES[page["id"]][1]
    if station not in _LANDSCAPE_LAYOUTS or page["canvas"]["height"] != 1080:
        return False
    items = sorted((w["id"], *(int(w[k]) for k in ("x", "y", "w", "h"))) for w in page["widgets"])
    signature = sha256(repr(items).encode()).hexdigest()[:16]
    for layouts in (_STATION_LAYOUTS, _SVG_LAYOUTS, _LANDSCAPE_LAYOUTS):
        if station in layouts and signature == layouts[station][0]:
            retired = layouts[station][1]
            break
    else:
        return False
    previous = {w["id"]: w for w in page["widgets"]}
    ids = {w["id"] for w in template["widgets"]}
    # Native containers vary per profile and stay in the profile's Overlay device.
    removed = [{k: v for k, v in widget.items() if k != "containers"}
               for ident, widget in previous.items() if ident not in ids]
    if removed:
        digest = sha256(json.dumps(removed, sort_keys=True).encode()).hexdigest()[:16]
        if digest not in (retired if isinstance(retired, tuple) else (retired,)):
            return False
    widgets = []
    for new in template["widgets"]:
        widget = previous.get(new["id"], new)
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
    replacements = {w["id"]: w for w in template["widgets"]}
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
                for template in layout["pages"]:
                    current = scene.page_by_id(template["id"])
                    if not current:
                        continue
                    upgrade = _upgrade_geometry if current["canvas"]["width"] == 1560 else _upgrade_lamps
                    if current["canvas"]["width"] in (1560, 1920) and upgrade(current, scene._normalize_page(template)):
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
