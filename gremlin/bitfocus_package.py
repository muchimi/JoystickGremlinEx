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


"""Portable Bitfocus drafts. Archive member names never become filesystem paths."""

import json
import math
import shutil
import tempfile
import zipfile
from dataclasses import asdict, fields
from hashlib import sha256
from pathlib import Path

from PySide6 import QtGui

from gremlin import bitfocus_module

SUFFIX = ".gexbitfocus"
FILTER = "Bitfocus panel package (*.gexbitfocus)"
MANIFEST = "bitfocus.json"
MODULE = "backing.py"
FORMAT = "gremlinex.bitfocus"
LIMIT = 256 * 1024 * 1024
IMAGE_TYPES = {".png", ".jpg", ".jpeg", ".webp", ".svg", ".gif", ".bmp", ".tif", ".tiff"}


def _artwork(data):
    for button in data["buttons"].values():
        for field in ("image", "active"):
            if button.get(field):
                yield button, field
        states = button.get("state_images", {})
        for state in states:
            yield states, state


def _validate(page):
    from gremlin.bitfocus import Button, action_sets, layer

    if not isinstance(page.name, str) or not page.name.strip() or not isinstance(page.panel, str):
        raise ValueError("Invalid Bitfocus page name or panel")
    if not isinstance(page.variables, list) or not isinstance(page.connection, str) or type(page.mirror_dials) is not bool:
        raise ValueError("Invalid Bitfocus page settings")
    for key, button in page.buttons.items():
        if key != ",".join(str(int(i)) for i in key.split(",")):
            raise ValueError("Invalid button coordinates")
        for field in fields(Button):
            value = getattr(button, field.name)
            if field.name in ("low", "high"):
                valid = type(value) in (int, float) and math.isfinite(value)
            elif field.name in ("state_images", "original"):
                valid = isinstance(value, dict)
            else:
                valid = type(value) is type(field.default)
            if not valid:
                raise ValueError(f"Invalid {field.name} at button {key}")
        if not (-1 <= button.destination <= 9999 and 0 <= button.argument <= 255):
            raise ValueError(f"Invalid navigation or feedback settings at button {key}")
        if not 1 <= button.size <= 144 or not -1 <= button.decimals <= 6:
            raise ValueError(f"Invalid text settings at button {key}")
        if button.original:
            action_sets(button.original)
            layer(button.original, "text")
            layer(button.original, "image")
    page.validate()


def _asset_name(raw, suffix):
    if suffix not in IMAGE_TYPES or not raw or QtGui.QImage.fromData(raw).isNull():
        raise ValueError("Missing or unsupported Bitfocus artwork")
    return "assets/" + sha256(raw).hexdigest() + suffix


def export_package(pages, path, module_path=""):
    """Snapshot the selection without modifying profile paths or live identities."""
    files = {}
    cache = {}
    layouts = []
    total = 0

    def add(name, raw):
        nonlocal total
        if name not in files:
            total += len(raw)
            if total > LIMIT or len(raw) > LIMIT // 4 or len(files) >= 4096:
                raise ValueError("Bitfocus package too large. Export fewer panels.")
            files[name] = raw

    if module_path:
        # Never copy an arbitrary file named by an untrusted profile.
        add(MODULE, bitfocus_module.approved_source(module_path))
    for page in pages:
        _validate(page)
        data = asdict(page)
        data.update(number=0, identity="", group="")
        for button in data["buttons"].values():
            button["target_group"] = ""
            if button["callback"] and not module_path:
                raise ValueError("Select the backing module before exporting callback buttons.")
        for owner, key in _artwork(data):
            source = Path(owner[key])
            if source not in cache:
                raw = source.read_bytes()
                name = _asset_name(raw, source.suffix.lower())
                add(name, raw)
                cache[source] = name
            owner[key] = cache[source]
        layouts.append(data)
    if not layouts:
        raise ValueError("Select at least one panel")
    manifest = {"format": FORMAT, "version": 1, "pages": layouts, "module": bool(module_path)}
    add(MANIFEST, json.dumps(manifest, allow_nan=False).encode())
    path = Path(path)
    with tempfile.TemporaryDirectory(dir=path.parent) as folder:
        temp = Path(folder, "package.zip")
        with zipfile.ZipFile(temp, "w", zipfile.ZIP_DEFLATED) as archive:
            for name, raw in files.items():
                archive.writestr(name, raw)
        temp.replace(path)


def read_package(path):
    """Validate the complete package in memory before offering any pages."""
    from gremlin.bitfocus import Page

    with zipfile.ZipFile(path) as archive:
        names = archive.namelist()
        if (len(names) > 4096 or len(set(names)) != len(names) or MANIFEST not in names
                or sum(i.file_size for i in archive.infolist()) > LIMIT
                or any(i.file_size > LIMIT // 4 for i in archive.infolist())):
            raise ValueError("Invalid or oversized Bitfocus package")
        data = json.loads(archive.read(MANIFEST))
        if data.get("format") != FORMAT or data.get("version") != 1 or not isinstance(data.get("pages"), list) or not data["pages"]:
            raise ValueError("Unsupported or empty Bitfocus package")
        files = {}
        if data.get("module"):
            files[MODULE] = archive.read(MODULE)
        pages = []
        for layout in data["pages"]:
            page = Page.read(layout)
            _validate(page)
            if (page.identity != "" or type(page.number) is not int or page.number != 0 or page.group != ""
                    or any(b.target_group for b in page.buttons.values())):
                raise ValueError("Expected local Bitfocus drafts")
            if MODULE not in files and any(b.callback for b in page.buttons.values()):
                raise ValueError("Missing Bitfocus backing module")
            for owner, key in _artwork(layout):
                name = owner[key]
                if name not in files:
                    if not name.startswith("assets/") or name not in names:
                        raise ValueError("Missing Bitfocus artwork")
                    raw = archive.read(name)
                    if name != _asset_name(raw, Path(name).suffix):
                        raise ValueError("Invalid Bitfocus artwork reference")
                    files[name] = raw
                elif name == MODULE:
                    raise ValueError("Invalid artwork reference")
            pages.append(page)
        if set(names) != {MANIFEST, *files}:
            raise ValueError("Unexpected files in Bitfocus package")
    return pages, files


def install(pages, files, root, existing_module=""):
    """Install selected artwork once. Never overwrite another import or approve code."""
    from gremlin.bitfocus import Page

    module = existing_module
    if MODULE in files and module and files[MODULE] != bitfocus_module.approved_source(module):
        raise ValueError("This profile uses a different backing module. Import into a new profile or detach the current module first.")
    root = Path(root)
    root.mkdir(parents=True, exist_ok=True)
    folder = Path(tempfile.mkdtemp(prefix="panels-", dir=root))
    try:
        if MODULE in files and not module:
            module = str(folder / MODULE)
            Path(module).write_bytes(files[MODULE])
        result = []
        for page in pages:
            data = asdict(page)
            for owner, key in _artwork(data):
                name = owner[key]
                target = folder / (sha256(files[name]).hexdigest() + Path(name).suffix)
                if not target.exists():
                    target.write_bytes(files[name])
                owner[key] = str(target)
            result.append(Page.read(data))
        return result, module
    except Exception:
        shutil.rmtree(folder)
        raise
