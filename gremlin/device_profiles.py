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


"""device profile management  - manages friendly names for devices"""

import json
import logging
import re
from functools import lru_cache
from pathlib import Path

from gremlin.types import DeviceType

log = logging.getLogger("system")


def model(device):
    if getattr(device, "device_type", None) != DeviceType.Joystick:
        return None
    if getattr(device, "is_xinput", False):
        # DILL checks XINPUT_DEVSUBTYPE_GAMEPAD and publishes HID gamepad usage.
        # XInput's split triggers differ from the same pad's DirectInput layout.
        return "XInput-Gamepad" if device.is_gamepad else None
    vid, pid = getattr(device, "vendor_id", None), getattr(device, "product_id", None)
    if not all(isinstance(n, int) and 0 <= n <= 0xFFFF for n in (vid, pid)) or not (vid or pid):
        return None
    return f"{vid:04X}-{pid:04X}"


def _folder(user):
    import gremlin.util

    root = gremlin.util.userprofile_path() if user else gremlin.util.script_path()
    return Path(root) / "device profiles"


def _identity(key):
    if key == "XInput-Gamepad":
        return {"xinput_subtype": "gamepad"}
    vendor, product = key.split("-")
    return {"vendor_id": f"0x{vendor}", "product_id": f"0x{product}"}


def _usb_id(value):
    if isinstance(value, str) and re.fullmatch(r"(?:0[xX])?[0-9a-fA-F]{1,4}", value):
        return int(value, 16)
    if type(value) is int and 0 <= value <= 0xFFFF:
        return value
    raise ValueError(f"Invalid USB identifier {value!r}")


def _profile_key(path, data):
    # Older profiles only carried their identity in the filename.
    filename_key = None
    if re.fullmatch(r"[0-9a-fA-F]{4}-[0-9a-fA-F]{4}", path.stem):
        filename_key = path.stem.upper()
    elif path.stem.casefold() == "xinput-gamepad":
        filename_key = "XInput-Gamepad"

    usb = "vendor_id" in data or "product_id" in data
    if "xinput_subtype" in data:
        if usb or str(data["xinput_subtype"]).casefold() != "gamepad":
            raise ValueError("Conflicting USB and XInput identifiers or unsupported XInput subtype")
        key = "XInput-Gamepad"
    elif usb:
        vid, pid = _usb_id(data.get("vendor_id")), _usb_id(data.get("product_id"))
        key = f"{vid:04X}-{pid:04X}"
    else:
        key = filename_key
    if not key or key == "0000-0000":
        raise ValueError("Missing device identity")
    if filename_key and filename_key != key:
        log.warning("Device profile conflict in %s: filename identifies %s, using embedded %s", path, filename_key, key)
    return key


def _unique_fields(pairs):
    data = {}
    for field, value in pairs:
        if field in data:
            raise ValueError(f"Duplicate device profile field {field!r}")
        data[field] = value
    return data


def _read(path):
    data = json.loads(path.read_text(encoding="utf-8-sig"), object_pairs_hook=_unique_fields)
    if not isinstance(data, dict) or not isinstance(data.get("name", ""), str):
        raise TypeError(f"Invalid device profile in {path}")
    for section in ("axes", "buttons", "hats", "instances"):
        entries = data.get(section, {})
        if not isinstance(entries, dict) or not all(isinstance(v, str) for v in entries.values()):
            raise TypeError(f"Invalid {section} in {path}")
    return data


@lru_cache(maxsize=2)
def _index(user):
    """Resolve duplicates independently within each directory, once per load."""
    profiles = {}
    for path in sorted(_folder(user).glob("*.json"), key=lambda p: (p.name.casefold(), p.name)):
        try:
            data = _read(path)
            key = _profile_key(path, data)
        except (ValueError, OSError) as error:
            log.error("Cannot load device profile %s: %s", path, error)
            continue
        previous = profiles.get(key)
        if not previous or path.stem.casefold() == key.casefold():
            profiles[key] = path, data
        if previous:
            winner = profiles[key][0]
            ignored = previous[0] if winner == path else path
            log.warning("Duplicate device profiles for %s: using %s, ignoring %s", key, winner, ignored)
    return profiles


def _load(key, user):
    entry = _index(user).get(key)
    return entry[1] if entry else {}


def names(device, section, input_id, user):
    data = _load(model(device), user)
    return (
        data.get("name", "").strip(),
        data.get("instances", {}).get(device.device_id, "").strip() if user else "",
        data.get(section, {}).get(str(input_id), "").strip(),
    )


def device_label(device, base=None):
    base = base or device.name
    key = model(device)
    if not key:
        return base
    user = _load(key, True)
    name = user.get("instances", {}).get(device.device_id, "").strip() or user.get("name", "").strip() or _load(key, False).get("name", "").strip()
    return f"{base} ({name})" if name else base


def input_name(device, section, input_id):
    key = model(device)
    if key:
        for user in (True, False):
            name = _load(key, user).get(section, {}).get(str(input_id), "").strip()
            if name:
                return name
    return ""


def input_label(device, section, input_id, base):
    name = input_name(device, section, input_id)
    return f"{base} ({name})" if name else base


def save(device, section, input_id, name, instance, control):
    """Re-read before editing, so a malformed file is never silently overwritten."""
    from gremlin.config import Configuration

    key = model(device)
    if not key or section not in ("axes", "buttons", "hats"):
        raise ValueError("Unsupported device or input")
    _index.cache_clear()
    entry = _index(True).get(key)
    path = entry[0] if entry else _folder(True) / f"{key}.json"
    data = _read(path) if path.exists() else {}
    if _profile_key(path, data) != key:
        raise ValueError(f"{path} belongs to another device. Rename that file before saving.")
    data.update(_identity(key))
    if name.strip():
        data["name"] = name.strip()
    else:
        data.pop("name", None)
    for group, entry, value in (("instances", device.device_id, instance), (section, str(input_id), control)):
        if value.strip():
            data.setdefault(group, {})[entry] = value.strip()
        elif group in data:
            data[group].pop(entry, None)
            if not data[group]:
                del data[group]
    path.parent.mkdir(parents=True, exist_ok=True)
    if not Configuration()._write_json_atomic(str(path), data):
        raise OSError(f"Could not save {path}")
    _index.cache_clear()
