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


"""Build the hauling chart from published navigation and location data."""

import json
import re
from urllib.request import Request, urlopen

_DUMPERS_REPO = "Sinedrone-Sentinel/dumpers_repo"
_QUANTUM_REPO = "Sammmy1036/Quantum"
_SYSTEMS = {"nyx", "pyro", "stanton"}
_NON_STOP_KINDS = {"star", "belt", "cluster", "jump_point", "comm_array"}
_MAX_DOWNLOAD_BYTES = 8 * 1024 * 1024
_SURFACE_SITES = (
    ("covalex-distribution-centre-s4dc05", "Covalex Distribution Centre S4DC05",
     ["Covalex Distribution Center S4DC05", "S4DC05"]),
    ("greycat-stanton-iv-production-complex-a", "Greycat Stanton IV Production Complex-A", []),
)


def _download_json(url):
    request = Request(url, headers={"User-Agent": "GremlinEx-Hauling", "Accept": "application/json"})
    with urlopen(request, timeout=15) as response:
        raw = response.read(_MAX_DOWNLOAD_BYTES + 1)
    if len(raw) > _MAX_DOWNLOAD_BYTES:
        raise ValueError(f"Online chart source exceeds the download limit: {url}")
    return json.loads(raw)


def _revision(repo, get_json):
    revision = get_json(f"https://api.github.com/repos/{repo}/commits/main")["sha"]
    if not isinstance(revision, str) or not re.fullmatch(r"[0-9a-f]{40}", revision):
        raise ValueError(f"Invalid chart source revision for {repo}.")
    return revision


def _surface_points(points, supplemental):
    body = points["stanton:microtech"]
    locations = {
        row["name"].casefold(): row["pos"]
        for row in supplemental["locations"]
        if row.get("body") == "microTech" and row.get("system") == "Stanton"
    }
    for suffix, name, aliases in _SURFACE_SITES:
        ident = f"stanton:{suffix}"
        if ident in points:
            continue
        x, y, z = locations[name.casefold()]
        # Match the bundled chart's fixed conversion from Quantum's body-local frame.
        points[ident] = {
            "id": ident, "name": name, "aliases": aliases, "system": "stanton", "kind": "surface",
            "x": round(body["x"] - x), "y": round(body["y"] - y), "z": round(body["z"] + z),
        }


def download_chart(get_json=_download_json):
    """Return a new chart without touching the active file or route planner."""
    revision = _revision(_DUMPERS_REPO, get_json)
    root = f"https://raw.githubusercontent.com/{_DUMPERS_REPO}/{revision}/src/data"
    nav = get_json(f"{root}/nav-systems.json")
    systems = nav["systems"]
    if not _SYSTEMS.issubset(system["id"] for system in systems) or not nav["links"]:
        raise ValueError("The online navigation data is missing required systems or gateway links.")
    points = {point["id"]: point for point in nav["points"]}
    for system in systems:
        ident = system["id"]
        if not re.fullmatch(r"[a-z0-9-]+", ident):
            raise ValueError("The online chart contains an invalid system ID.")
        markers = get_json(f"{root}/star-maps/{ident}.json")
        if markers["id"] != ident or not markers["markers"]:
            raise ValueError(f"The online chart for {ident} is empty or mismatched.")
        for marker in markers["markers"]:
            if marker["kind"] in _NON_STOP_KINDS or marker["id"] in points:
                continue
            point = {key: marker[key] for key in ("id", "name", "aliases", "kind", "x", "y", "z")}
            points[point["id"]] = {**point, "system": ident}

    quantum_revision = _revision(_QUANTUM_REPO, get_json)
    supplement = f"https://raw.githubusercontent.com/{_QUANTUM_REPO}/{quantum_revision}/locations.json"
    _surface_points(points, get_json(supplement))
    build = get_json(f"{root}/game-build-version.json")["launcherVersion"]
    return {
        "source": {
            "url": f"https://github.com/{_DUMPERS_REPO}/tree/{revision}/src/data/star-maps",
            "build": build, "revision": revision, "coordinates": "meters",
            "supplement": f"https://github.com/{_QUANTUM_REPO}/blob/{quantum_revision}/locations.json",
            "license": "Apache-2.0",
            "changes": "Combined chart markers and quantum links. Two microTech surface points use a static body-local projection.",
        },
        "systems": systems, "points": sorted(points.values(), key=lambda point: point["id"]), "links": nav["links"],
    }
