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
                upgraded = False
                for template in layout["pages"]:
                    current = scene.page_by_id(template["id"])
                    if current and current["canvas"]["width"] == 1560:
                        upgraded |= _upgrade_geometry(current, scene._normalize_page(template))
                if upgraded:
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
