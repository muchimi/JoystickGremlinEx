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


"""Versioned default control mappings from Star Citizen's Data.p4k."""

import json
import mmap
import re
import struct
import tempfile
import zipfile
import zlib
from compression import zstd
from dataclasses import asdict, dataclass
from pathlib import Path

from lxml import etree

_PROFILE_ENTRY = re.compile(rb"data[/\\]libs[/\\]config[/\\]defaultprofile\.xml", re.IGNORECASE)
_CENTRAL_HEADER = struct.Struct("<4s6H3I5H2I")
_LIMIT = 8 * 1024 * 1024
_KINDS = ("keyboard", "mouse", "joystick")


def _crc32c(data):
    table = []
    for byte in range(256):
        for _ in range(8):
            byte = (byte >> 1) ^ (0x82F63B78 if byte & 1 else 0)
        table.append(byte)
    crc = 0xFFFFFFFF
    for byte in data:
        crc = (crc >> 8) ^ table[(crc ^ byte) & 0xFF]
    return crc ^ 0xFFFFFFFF


@dataclass(frozen=True)
class DefaultBinding:
    group: str
    action: str
    kind: str
    control: str
    activation: str = ""


def _zip64_values(extra, *values):
    position = 0
    while position + 4 <= len(extra):
        tag, size = struct.unpack_from("<HH", extra, position)
        position += 4
        if tag == 1:
            end = position + size
            result = []
            for value in values:
                if value == 0xFFFFFFFF:
                    if position + 8 > min(end, len(extra)):
                        raise ValueError("Incomplete ZIP64 fields for defaultProfile.xml.")
                    value, = struct.unpack_from("<Q", extra, position)
                    position += 8
                result.append(value)
            return result
        position += size
    if 0xFFFFFFFF in values:
        raise ValueError("Missing ZIP64 fields for defaultProfile.xml.")
    return values


def _read_profile_entry(archive):
    # Read only the ZIP directory and the selected payload. Building a ZipInfo
    # for every game asset is unnecessarily expensive on large installations.
    end = zipfile._EndRecData(archive)
    if end is None:
        raise ValueError("Data.p4k does not have a readable ZIP/ZIP64 directory.")
    size, offset = end[zipfile._ECD_SIZE], end[zipfile._ECD_OFFSET]
    if not size:
        raise ValueError("Data.p4k has an empty directory.")
    base = offset - offset % mmap.ALLOCATIONGRANULARITY
    with mmap.mmap(archive.fileno(), offset - base + size, access=mmap.ACCESS_READ, offset=base) as directory:
        for match in _PROFILE_ENTRY.finditer(directory, offset - base):
            position = match.start() - _CENTRAL_HEADER.size
            if position < offset - base or directory[position:position + 4] != b"PK\x01\x02":
                continue
            entry = _CENTRAL_HEADER.unpack_from(directory, position)
            if entry[10] != len(match[0]):
                continue
            raw_size, packed_size, local_offset = _zip64_values(
                directory[match.end():match.end() + entry[11]], entry[9], entry[8], entry[-1],
            )
            break
        else:
            raise ValueError("Data.p4k does not contain defaultProfile.xml.")

    if entry[3] & 1:
        raise ValueError("The default controls entry is encrypted.")
    if max(raw_size, packed_size) > _LIMIT:
        raise ValueError("The default controls entry is larger than expected.")
    archive.seek(local_offset)
    header = archive.read(30)
    if len(header) != 30 or header[:4] not in (b"PK\x03\x04", b"PK\x03\x14"):
        raise ValueError("Invalid archive header for defaultProfile.xml.")
    name_size, extra_size = struct.unpack_from("<HH", header, 26)
    if not _PROFILE_ENTRY.fullmatch(archive.read(name_size)):
        raise ValueError("The archive points to the wrong entry for defaultProfile.xml.")
    archive.seek(extra_size, 1)
    payload = archive.read(packed_size)
    match entry[4]:
        case 0:
            data = payload
        case 8:
            decoder = zlib.decompressobj(-15)
            data = decoder.decompress(payload, _LIMIT + 1)
            if not decoder.eof:
                raise ValueError("Incomplete deflate data for defaultProfile.xml.")
        case 20 | 93 | 100:
            decoder = zstd.ZstdDecompressor()
            data = decoder.decompress(payload, max_length=_LIMIT + 1)
            if not decoder.eof:
                raise ValueError("Incomplete Zstandard data for defaultProfile.xml.")
        case method:
            raise ValueError(f"Unsupported compression method {method} for defaultProfile.xml.")
    checksum = entry[7]
    if len(data) != raw_size or checksum not in (zlib.crc32(data), _crc32c(data)):
        raise ValueError("The default controls entry failed its integrity check.")
    return data


def _cry_profile(data):
    node = struct.Struct("<IIHHIIII")
    _, nodes, count, attrs, attr_count, children, child_count, strings, string_size = struct.unpack_from("<9I", data, 8)
    if not 0 < count <= _LIMIT // node.size or any(
        offset + size > len(data) for offset, size in (
            (nodes, count * node.size), (attrs, attr_count * 8), (children, child_count * 4), (strings, string_size),
        )
    ):
        raise ValueError("Invalid CryXmlB tables in defaultProfile.xml.")

    def read_string(offset):
        if offset >= string_size:
            raise ValueError("Invalid CryXmlB string offset.")
        start = strings + offset
        return data[start:data.index(0, start, strings + string_size)].decode("utf-8")

    visited = set()

    def read_node(index, depth=0):
        if index >= count or index in visited or depth > 64:
            raise ValueError("Invalid CryXmlB node.")
        visited.add(index)
        tag, _, n_attrs, n_children, _, first_attr, first_child, _ = node.unpack_from(data, nodes + index * node.size)
        if first_attr + n_attrs > attr_count or first_child + n_children > child_count:
            raise ValueError("Invalid CryXmlB node range.")
        attributes = {}
        for i in range(first_attr, first_attr + n_attrs):
            name, value = struct.unpack_from("<II", data, attrs + i * 8)
            attributes[read_string(name)] = read_string(value)
        element = etree.Element(read_string(tag), attributes)
        for i in range(first_child, first_child + n_children):
            child, = struct.unpack_from("<I", data, children + i * 4)
            element.append(read_node(child, depth + 1))
        return element

    return read_node(0)


def read_default_bindings(path):
    with Path(path).open("rb") as archive:
        data = _read_profile_entry(archive)
    if data.startswith(b"CryXmlB\0"):
        root = _cry_profile(data)
    else:
        parser = etree.XMLParser(resolve_entities=False, no_network=True)
        root = etree.fromstring(data, parser=parser)
    if root.tag != "profile" or root.find("actionmap") is None:
        raise ValueError("defaultProfile.xml contains no game action maps.")
    bindings = {}
    for actionmap in root.findall("actionmap"):
        for action in actionmap.findall("action"):
            group, name = actionmap.get("name"), action.get("name")
            if not group or not name:
                continue
            mode = action.get("activationMode", "")
            bound = False
            for kind in _KINDS:
                controls = [(action.get(kind, ""), mode)]
                controls.extend(
                    (child.get("input", ""), child.get("activationMode", mode)) for child in action.findall(kind)
                )
                for control, activation in controls:
                    control = control.strip().casefold()
                    if control:
                        binding = DefaultBinding(group, name, kind, control, activation)
                        bindings[binding] = None
                        bound = True
            if not bound:
                bindings[DefaultBinding(group, name, "unbound", "", mode)] = None
    return tuple(sorted(bindings, key=lambda entry: (entry.group, entry.action, entry.kind, entry.control, entry.activation)))


def save_mapping_schema(path, archive, bindings):
    path = Path(path)
    data = {"version": 1, "archive": str(archive), "bindings": [asdict(binding) for binding in bindings]}
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as stream:
            temporary = Path(stream.name)
            json.dump(data, stream, ensure_ascii=False, indent=2)
            stream.write("\n")
        temporary.replace(path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def load_mapping_schema(path):
    with Path(path).open(encoding="utf-8") as stream:
        content = stream.read(_LIMIT + 1)
    if len(content) > _LIMIT:
        raise ValueError("The Star Citizen mapping schema is larger than expected.")
    data = json.loads(content)
    if not isinstance(data, dict) or data.get("version") != 1 or not isinstance(data.get("archive"), str):
        raise ValueError("Unsupported Star Citizen mapping schema.")
    try:
        bindings = tuple(DefaultBinding(**entry) for entry in data["bindings"])
    except (KeyError, TypeError) as error:
        raise ValueError("Invalid binding entries in the mapping schema.") from error
    if any(
        not all(isinstance(value, str) for value in asdict(binding).values())
        or (binding.kind != "unbound" and (binding.kind not in _KINDS or not binding.control))
        for binding in bindings
    ):
        raise ValueError("Invalid binding entries in the mapping schema.")
    return data["archive"], bindings
