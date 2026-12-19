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
from html import escape
from pathlib import Path

from gremlin import shared_state
from gremlin.ui.obs_overlay import OverlayManager
from gremlin.ui.obs_overlay.overlay_package import PackageImport, read_package

syslog = logging.getLogger("system")
ASSET_DIR = Path(__file__).resolve().parent / "panels"
PACKAGES = ("SC Ex Example.gexoverlay", "SC Flight Operations.gexoverlay")

PAGES = {
    "a266a5da-49d4-4d87-90c1-be37d539ec75": ("Star Citizen Telemetry", "main"),
    "dacbab3d-13c9-49e0-ba3c-4a9f8a5e9623": ("Star Citizen Flight Operations", "main"),
    "d123359b-f030-45da-aa61-3fae742eb309": ("Flight Control", "flight"),
    "4dcc2b47-8f32-46cb-bca7-d8fe0ed0c0fd": ("Power Allocation", "ship"),
    "5cae8321-4a37-4175-915f-598d6983975d": ("Targeting", "combat"),
    "80d99dfd-2d5f-4e41-bb0e-132a476e3443": ("Scanning", "scanning"),
    "12f96828-25d4-402e-ab6f-188b32630b0f": ("Mining", "mining"),
}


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
            layout["pages"] = [page for page in layout["pages"] if page["id"] not in existing]
            if layout["pages"]:
                package = PackageImport(layout, assets)
                package.install(scene, {}, package.states, replace=False)
                existing.update(page["id"] for page in scene.pages)
    except (OSError, ValueError, RuntimeError):
        syslog.exception("Could not install the Star Citizen web panels")
        return False
    return PAGES.keys() <= existing
