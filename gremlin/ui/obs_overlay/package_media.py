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


"""Collect and restore the local media referenced by an overlay package."""

from __future__ import annotations

import base64
import hashlib
import json
import mimetypes
import os
import re
from contextlib import contextmanager
from pathlib import Path
from xml.etree import ElementTree

from lxml import etree
from PySide6 import QtCore

_IMAGES = {".png", ".jpg", ".jpeg", ".bmp", ".webp", ".gif", ".tif", ".tiff", ".svg"}
_AUDIO = {".wav", ".mp3", ".ogg", ".oga", ".flac", ".m4a", ".aac", ".aiff", ".opus"}
_VIDEO = {".mp4", ".webm", ".mov", ".m4v", ".ogv"}
_MEDIA = _IMAGES | _AUDIO | _VIDEO
_JPG = {".jpg", ".jpeg"}
_RANDOM_AUDIO = {".wav", ".mp3"}  # Play Sound's folder mode scans these extensions.
_ASSET_LIMIT = 64 * 1024 * 1024
_TOTAL_LIMIT = 256 * 1024 * 1024
_DIGEST = re.compile(r"[0-9a-f]{64}")
_ASSET = re.compile(r"assets/([0-9a-f]{64})(\.[a-z0-9]+)")


def _selected_media_url(value):
    if not isinstance(value, str):
        return False
    if _ASSET.fullmatch(value):
        return True
    url = QtCore.QUrl(value)
    return url.isLocalFile() and Path(url.toLocalFile()).suffix.lower() in _MEDIA


@contextmanager
def _media_references(layout, *, extended=True):
    references = list(_image_references(layout["pages"], extended=extended))
    mappings = []
    for page in layout["pages"]:
        for widget in page["widgets"]:
            style = widget.get("style") or {}
            if not extended:
                continue
            if widget.get("type") == "browser" and _selected_media_url(style.get("url")):
                references.append((style, "url", "url"))
            if widget.get("type") == "efb" and style.get("efb_root"):
                references.append((style, "efb_root", "charts"))
            for holder in [widget, *(widget.get("ocr_rules") or [])]:
                if not holder.get("mapping_xml"):
                    continue
                root = ElementTree.fromstring(holder["mapping_xml"])
                fields = []
                for action in root.iter("play-sound"):
                    randomize = str(action.get("randomize", "")).casefold() in ("true", "1")
                    if action.get("file") and action.get("mode", "audio").casefold() == "audio":
                        fields.append((action.attrib, "file", "playlist" if randomize else "audio"))
                    if action.get("tts_file"):
                        fields.append((action.attrib, "tts_file", "audio"))
                for action in root.iter("map-to-overlay"):
                    for field in ("chart-url", "page-url"):
                        if _selected_media_url(action.get(field)):
                            fields.append((action.attrib, field, "url"))
                if fields:
                    mappings.append((holder, root, fields, [owner[key] for owner, key, _ in fields]))
                    references.extend(fields)
    yield references
    for holder, root, fields, original in mappings:
        if original != [owner[key] for owner, key, _ in fields]:
            holder["mapping_xml"] = ElementTree.tostring(root, encoding="unicode")


def _image_references(pages, *, extended=True):
    from .custom_button import iter_button_artwork
    from .gauges import iter_gauge_artwork

    for page in pages:
        canvas = page.get("canvas") or {}
        for field in ("image_path", "background_image") if extended else ("image_path",):
            if canvas.get(field):
                yield canvas, field, "image"
        for widget in page.get("widgets", ()):
            style = widget.get("style") or {}
            for field in ("image_path", "image_path_on", "paddle_image"):
                if style.get(field):
                    yield style, field, "image"
            if extended and widget.get("type") == "custom_gauge" and isinstance(gauge := style.get("gauge"), dict):
                for owner, field in iter_gauge_artwork(gauge):
                    yield owner, field, "image"
            if extended and widget.get("type") == "custom_button" and isinstance(button := style.get("button_design"), dict):
                for owner, field in iter_button_artwork(button):
                    yield owner, field, "image"


def resolve_profile_images(pages, profile_path):
    """Resolve explicitly profile-relative image paths for the renderers."""
    directory = Path(profile_path).resolve().parent
    resolved = False
    for owner, field, _ in _image_references(pages):
        value = owner[field]
        if isinstance(value, str) and value.startswith("./") and _safe_relative(value[2:]):
            owner[field] = (directory / value[2:]).as_posix()
            resolved = True
    return resolved


def rebase_backup_artwork(sidecar_path, original_profile):
    """Keep backup layouts linked to the original profile's artwork."""
    from .model import OVERLAY_CONFIG_KEY

    path = Path(sidecar_path)
    data = json.loads(path.read_bytes())
    layout = data.get(OVERLAY_CONFIG_KEY) if isinstance(data, dict) else None
    if not isinstance(layout, dict):
        return
    pages = layout.get("pages") or [layout]
    if not resolve_profile_images(pages, original_profile):
        return
    output = QtCore.QSaveFile(str(path))
    content = (json.dumps(data, ensure_ascii=False, separators=(",", ":")) + "\n").encode("utf-8")
    if (
        not output.open(QtCore.QIODevice.OpenModeFlag.WriteOnly)
        or output.write(content) != len(content)
        or not output.commit()
    ):
        raise OSError(output.errorString())


def relativize_profile_images(pages, profile_path):
    """Keep artwork stored alongside a saved profile portable."""
    directory = Path(profile_path).resolve().parent
    for owner, field, _ in _image_references(pages):
        value = owner[field]
        if not isinstance(value, str) or not Path(value).is_absolute():
            continue
        path = Path(value).resolve()
        if path.is_relative_to(directory):
            relative = path.relative_to(directory).as_posix()
            if _safe_relative(relative):
                owner[field] = "./" + relative


def _read_local(path):
    try:
        if path.stat().st_size > _ASSET_LIMIT:
            raise ValueError(f"Media file exceeds the package size limit: {path}")
        with path.open("rb") as handle:
            content = handle.read(_ASSET_LIMIT + 1)
    except OSError as err:
        raise ValueError(f"Could not read overlay media: {path}") from err
    if len(content) > _ASSET_LIMIT:
        raise ValueError(f"Media file exceeds the package size limit: {path}")
    return content


def _svg_content(path, ancestors=()):
    if path in ancestors:
        raise ValueError(f"Linked SVG images contain a cycle: {path}")
    content = _read_local(path)
    root = etree.fromstring(content, parser=etree.XMLParser(resolve_entities=False, no_network=True))
    size = len(content)
    changed = False
    for node in root.iter():
        if not isinstance(node.tag, str):
            continue
        tag = node.tag.rsplit("}", 1)[-1]
        if tag == "a":
            continue
        for key in ("href", "{http://www.w3.org/1999/xlink}href"):
            href = node.get(key, "").strip()
            if not href or href.startswith(("#", "data:", "http:", "https:", "//")):
                continue
            url = QtCore.QUrl(href)
            if tag not in ("image", "feImage"):
                raise ValueError(f"Embed the linked resource {href!r} in the SVG before exporting: {path}")
            if url.isLocalFile():
                href = url.toLocalFile()
            elif not Path(href).is_absolute():
                href = url.path()
            linked = _local_path(href, path.parent)
            suffix = linked.suffix.lower()
            if suffix not in _IMAGES:
                raise ValueError(f"Unsupported linked SVG image: {linked}")
            data = _svg_content(linked, (*ancestors, path)) if suffix == ".svg" else _read_local(linked)
            size += ((len(data) + 2) // 3) * 4
            if size > _ASSET_LIMIT:
                raise ValueError(f"SVG and its linked images exceed the package size limit: {path}")
            mime = mimetypes.guess_type(linked.name)[0] or "application/octet-stream"
            node.set(key, f"data:{mime};base64,{base64.b64encode(data).decode('ascii')}")
            changed = True
    if changed:
        content = etree.tostring(root, encoding="utf-8")
    if len(content) > _ASSET_LIMIT:
        raise ValueError(f"SVG and its linked images exceed the package size limit: {path}")
    return content


def _local_path(value, base):
    path = Path(value)
    candidate = base / path
    if not path.is_absolute() and not candidate.exists() and path.exists():
        candidate = path
    return candidate.resolve()


def _safe_relative(name):
    if not isinstance(name, str):
        return False
    for segment in name.split("/"):
        if (
            not segment or segment in (".", "..") or segment.endswith((".", " "))
            or re.search(r'[<>:"\\|?*\x00-\x1f]', segment)
            or re.fullmatch(r"(?i:CON|CONIN\$|CONOUT\$|PRN|AUX|NUL|COM[0-9¹²³]|LPT[0-9¹²³])", segment.split(".")[0])
        ):
            return False
    return True


def _group_digest(files):
    return hashlib.sha256(json.dumps(files, sort_keys=True).encode("ascii")).hexdigest()


def _chart_relative(value, root):
    path = Path(value)
    candidate = (root / path).resolve()
    try:
        result = candidate.relative_to(root)
    except ValueError as err:
        raise ValueError(f"Move the referenced chart or section into the EFB folder before exporting: {candidate}") from err
    return result.as_posix()


def collect_media(layout, base):
    assets = {}
    groups = {}
    saved = {}
    total = 0
    group_size = 0
    group_count = 0

    def add_file(path, allowed):
        nonlocal total
        suffix = path.suffix.lower()
        if suffix not in allowed:
            raise ValueError(f"Unsupported overlay media format: {path}")
        if path not in saved:
            content = _svg_content(path) if suffix == ".svg" else _read_local(path)
            member = f"assets/{hashlib.sha256(content).hexdigest()}{suffix}"
            if member not in assets:
                total += len(content)
                if total > _TOTAL_LIMIT or len(assets) >= 4095:
                    raise ValueError("Overlay media exceeds the package size limit.")
                assets[member] = content
            saved[path] = member
        return saved[path]

    def add_group(paths, allowed):
        nonlocal group_size, group_count
        files = {}
        casefolded = set()
        for name, path in paths:
            if not _safe_relative(name) or name.casefold() in casefolded:
                raise ValueError(f"Invalid media file name: {name}")
            casefolded.add(name.casefold())
            files[name] = add_file(path, allowed)
            if len(files) > 4095:
                raise ValueError("The configured media folder contains too many files.")
        if not files:
            raise ValueError("The configured media folder does not contain any supported files.")
        ident = _group_digest(files)
        if ident not in groups:
            group_size += sum(len(assets[member]) for member in files.values())
            group_count += len(files)
            if group_size > _TOTAL_LIMIT or group_count > 4095:
                raise ValueError("Overlay media folders exceed the package size limit.")
            groups[ident] = files
        return f"media/{ident}"

    with _media_references(layout) as refs:
        for owner, key, kind in refs:
            value = owner[key]
            if kind == "url":
                value = QtCore.QUrl(value).toLocalFile()
            source = _local_path(value, base)
            if kind == "playlist":
                add_file(source, _RANDOM_AUDIO)
                files = ((path.name, path) for path in source.parent.iterdir()
                         if path.is_file() and path.suffix.lower() in _RANDOM_AUDIO)
                owner[key] = f"{add_group(files, _RANDOM_AUDIO)}/{source.name}"
            elif kind == "charts":
                if not source.is_dir():
                    raise ValueError(f"EFB media folder does not exist: {source}")
                for button in owner.get("section_buttons") or []:
                    if isinstance(button, dict) and button.get("path"):
                        button["path"] = _chart_relative(button["path"], source)
                owner["favorites"] = [_chart_relative(value, source) for value in owner.get("favorites") or [] if value]
                plates = ((path.relative_to(source).as_posix(), path)
                          for path in source.rglob("*") if path.is_file() and path.suffix.lower() in _JPG)
                owner[key] = add_group(plates, _JPG)
            else:
                allowed = {"image": _IMAGES, "audio": _AUDIO, "url": _MEDIA}[kind]
                owner[key] = add_file(source, allowed)
    return assets, groups


def read_media(archive, layout, groups, *, extended):
    if not isinstance(groups, dict):
        raise ValueError("Invalid overlay media groups.")
    assets = {}
    files = {}
    total = 0
    group_size = 0
    group_count = 0

    def read_file(member, allowed):
        nonlocal total
        match = _ASSET.fullmatch(member) if isinstance(member, str) else None
        if match is None or match[2] not in allowed:
            raise ValueError("Invalid media reference in the overlay package.")
        if member not in assets:
            info = archive.getinfo(member)
            total += info.file_size
            if info.file_size > _ASSET_LIMIT or total > _TOTAL_LIMIT:
                raise ValueError("Overlay media exceeds the package size limit.")
            content = archive.read(info)
            if hashlib.sha256(content).hexdigest() != match[1]:
                raise ValueError("An overlay media file failed its integrity check.")
            assets[member] = content
        return assets[member]

    loaded_groups = set()
    with _media_references(layout, extended=extended) as refs:
        for owner, key, kind in refs:
            member = owner[key]
            if kind not in ("playlist", "charts"):
                allowed = {"image": _IMAGES, "audio": _AUDIO, "url": _MEDIA}[kind]
                files[member] = read_file(member, allowed)
                continue
            if not isinstance(member, str):
                raise ValueError("Invalid media folder in the overlay package.")  # noqa: TRY004
            prefix, _, remainder = member.partition("/")
            ident, _, name = remainder.partition("/")
            contents = groups.get(ident)
            if prefix != "media" or not _DIGEST.fullmatch(ident) or not isinstance(contents, dict) or not contents:
                raise ValueError("Invalid media folder in the overlay package.")
            if kind == "playlist" and name not in contents:
                raise ValueError("The selected sound is missing from its packaged folder.")
            if kind == "charts":
                chart_refs = [button.get("path") for button in owner.get("section_buttons") or [] if isinstance(button, dict)]
                chart_refs += owner.get("favorites") or []
                if member != f"media/{ident}" or any(value and value != "." and not _safe_relative(value) for value in chart_refs):
                    raise ValueError("Invalid path in the packaged EFB chart library.")
            allowed = _RANDOM_AUDIO if kind == "playlist" else _JPG
            if (ident, kind) in loaded_groups:
                continue
            if _group_digest(contents) != ident or len(contents) > 4095:
                raise ValueError("An overlay media folder failed its integrity check.")
            casefolded = set()
            for relative, asset in contents.items():
                if (
                    not _safe_relative(relative) or relative.casefold() in casefolded
                    or Path(relative).suffix.lower() not in allowed or (kind == "playlist" and "/" in relative)
                ):
                    raise ValueError("Invalid file name in the packaged media folder.")
                casefolded.add(relative.casefold())
                content = read_file(asset, allowed)
                if f"media/{ident}/{relative}" not in files:
                    group_size += len(content)
                    group_count += 1
                    if group_size > _TOTAL_LIMIT or group_count > 4095:
                        raise ValueError("Overlay media exceeds the package size limit.")
                files[f"media/{ident}/{relative}"] = content
            loaded_groups.add((ident, kind))
    return files


def install_media(layout, files, directory):
    def path_for(member):
        if member.startswith("assets/"):
            return directory / Path(member).name
        return directory.joinpath(*member.split("/"))

    root = directory.resolve()
    for member, content in files.items():
        path = path_for(member)
        if not path.resolve().is_relative_to(root):
            raise ValueError(f"Packaged media would be written outside the overlay directory: {path}")
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.is_file():
            if path.stat().st_size != len(content) or path.read_bytes() != content:
                raise ValueError(f"An existing overlay media file conflicts with the package: {path.name}")
            continue
        output = QtCore.QSaveFile(str(path))
        if not output.open(QtCore.QIODevice.OpenModeFlag.WriteOnly):
            raise OSError(output.errorString())
        if output.write(content) != len(content) or not output.commit():
            raise OSError(output.errorString())

    with _media_references(layout) as refs:
        for owner, key, kind in refs:
            member = owner[key]
            if member in files or (kind == "charts" and any(name.startswith(f"{member}/") for name in files)):
                path = path_for(member)
                owner[key] = QtCore.QUrl.fromLocalFile(str(path)).toString() if kind == "url" else path.as_posix()
