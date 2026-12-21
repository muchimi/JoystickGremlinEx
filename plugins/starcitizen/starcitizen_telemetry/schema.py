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


"""Read the version-specific telemetry schema embedded in StarCitizen.exe."""

import mmap
import re
from dataclasses import dataclass
from hashlib import blake2s
from math import isfinite

from google.protobuf import descriptor_pb2, descriptor_pool, message_factory
from google.protobuf.descriptor import FieldDescriptor
from google.protobuf.message import DecodeError

from gremlin.telemetry import TelemetryArgument, TelemetryCommand

from . import (
    _ADDITIONAL_POWER_STATES,
    _STATES,
    ANNUNCIATOR,
    CONNECTION_BUTTONS,
    DEPLOYMENT,
    MASTER_MODE,
    ON_OFF,
    TELEMETRY_COMMANDS,
    TelemetryInput,
    _inputs_by_state,
    _make_inputs,
    _on_off,
)

_DESCRIPTOR_NAME = re.compile(rb"\x0a([\x01-\x7f])(sc/game/telemetry/[\w./-]+\.proto)")
_FILE_FIELDS = {field.number: 2 for field in descriptor_pb2.FileDescriptorProto.DESCRIPTOR.fields}
_FILE_FIELDS.update({10: 0, 11: 0, 14: 0})
_SERVICE_NAME = "sc.game.telemetry.v1.GameTelemetryService"
_VEHICLE_STATE = (3, 2)

# Wire paths preserve existing Gremlin labels, OSC addresses, and mapping IDs.
_LEGACY_FIELDS = {
    (5,): ("lights", None),
    (7, 4): ("shield-status", ANNUNCIATOR),
    (7, 6): ("quantum-drive", ANNUNCIATOR),
    (8, 1, 1): ("landed", None),
    (8, 1, 2): ("gear", DEPLOYMENT),
    (8, 1, 3): ("vtol", DEPLOYMENT),
    (8, 1, 4): ("wings", DEPLOYMENT),
    (9, 1): ("main-power", None),
    (9, 2): ("engines", None),
    (9, 3): ("weapons-power", None),
    (9, 4): ("coolers", None),
    (9, 5): ("life-support", None),
    (9, 6): ("gravity-generators", None),
    (9, 7): ("sensors", None),
    (9, 8): ("shield-generators", None),
    (9, 9): ("shield-emitters", None),
    (12, 1): ("master-mode", MASTER_MODE),
    (12, 2): ("quantum-spool", None),
}
_DERIVED = {
    "flight-ready": ("main-power", "engines"),
    "shields": ("shield-generators", "shield-emitters"),
}
_LEGACY_NAMES = {
    "lights": ("lights", "lights_enabled"),
    "shield-status": ("shields", "shld"),
    "quantum-drive": ("quantum_drive", "qdrv"),
    "landed": ("landed", "is_landed"),
    "wings": ("wings", "transformation"),
    "main-power": ("main", "powerplants"),
    "weapons-power": ("weapons",),
    "master-mode": ("mode",),
    "quantum-spool": ("spooled",),
}
_LABELS = {field: label for field, label, _ in (*_STATES, *_ADDITIONAL_POWER_STATES)}


def _varint(data, pos):
    value = 0
    for shift in range(0, 64, 7):
        byte = data[pos]
        pos += 1
        value |= (byte & 0x7f) << shift
        if byte < 128:
            return value, pos
    raise ValueError("Malformed descriptor varint")


def _read_descriptor(data, match):
    """Find protobuf field boundaries after the serialized descriptor name."""
    if len(match[2]) != match[1][0]:
        return None
    pos = match.end()
    ends = []
    last_field = 1
    try:
        while pos < len(data):
            tag, pos = _varint(data, pos)
            field, wire = divmod(tag, 8)
            if field <= 1 or field < last_field or _FILE_FIELDS.get(field) != wire:
                break
            value, pos = _varint(data, pos)
            if wire == 2:
                pos += value
            if pos > len(data) or pos - match.start() > 2_000_000:
                break
            ends.append(pos)
            last_field = field
    except (IndexError, ValueError):
        pass

    for end in reversed(ends):
        try:
            descriptor = descriptor_pb2.FileDescriptorProto.FromString(data[match.start():end])
        except DecodeError:
            continue
        if descriptor.message_type or descriptor.enum_type or descriptor.service:
            return descriptor
    return None


def read_executable(path):
    """Return the embedded FileDescriptorSet using read-only access."""
    files = {}
    with open(path, "rb") as source, mmap.mmap(source.fileno(), 0, access=mmap.ACCESS_READ) as data:
        for match in _DESCRIPTOR_NAME.finditer(data):
            descriptor = _read_descriptor(data, match)
            if descriptor is not None:
                previous = files.get(descriptor.name)
                if previous is None or descriptor.ByteSize() > previous.ByteSize():
                    files[descriptor.name] = descriptor
    if not files:
        raise ValueError("The selected StarCitizen.exe contains no telemetry schema.")
    return descriptor_pb2.FileDescriptorSet(file=[files[name] for name in sorted(files)]).SerializeToString(deterministic=True)


def _frame_class(schema):
    files = {
        file.name: file for file in descriptor_pb2.FileDescriptorSet.FromString(schema).file
    }
    pool = descriptor_pool.DescriptorPool()

    package, service_name = _SERVICE_NAME.rsplit(".", 1)
    service_file = next(
        (file.name for file in files.values()
         if file.package == package and any(service.name == service_name for service in file.service)),
        None,
    )
    if service_file is None:
        raise ValueError("The selected build has no Star Citizen telemetry service.")
    loaded = set()

    def add_file(name, parents=()):
        if name in loaded:
            return
        if name in parents or name not in files:
            raise ValueError(f"Missing or circular telemetry schema dependency: {name}")
        file = files[name]
        for dependency in file.dependency:
            add_file(dependency, (*parents, name))
        pool.Add(file)
        loaded.add(name)

    add_file(service_file)
    methods = pool.FindServiceByName(_SERVICE_NAME).methods_by_name
    method = methods.get("TelemetryStream")
    if method is None or not method.server_streaming:
        raise ValueError("The selected build has no compatible telemetry stream.")
    actions = all(name in methods for name in ("ListTriggerableActions", "TriggerGameAction"))
    return message_factory.GetMessageClass(method.output_type), actions


def _scalar_fields(message, path=(), parents=()):
    """Enumerate singular scalar fields with stable paths through the frame."""
    for field in message.fields:
        if field.is_repeated:
            continue
        child = (*path, field)
        if field.message_type is None:
            if field.type != FieldDescriptor.TYPE_BYTES:
                yield child
        elif field.message_type not in (*parents, message):
            yield from _scalar_fields(field.message_type, child, (*parents, message))


def _enum_values(field, legacy):
    enum = field.enum_type
    prefix = re.sub(r"(?<=[a-z])(?=[A-Z])", "_", enum.name).upper() + "_"
    values = {}
    for value in enum.values:
        if value.number == 0 and value.name.endswith(("_UNSPECIFIED", "_UNKNOWN")):
            continue
        symbol = value.name.removeprefix(prefix).lower().replace("_", "-")
        if legacy is ANNUNCIATOR and symbol in ("minor-on", "major-on"):
            symbol = symbol.removesuffix("-on")
        if symbol in ("changed", "state"):
            symbol = f"value-{symbol}"
        values.setdefault(value.number, symbol)
    return values


def _read_path(message, path):
    for field in path:
        if field.has_presence and not message.HasField(field.name):
            return None
        message = getattr(message, field.name)
    return message


@dataclass(frozen=True)
class InputCatalog:
    frame_class: type
    vehicle_path: tuple
    identity: tuple
    fields: dict
    derived: dict
    inputs: dict
    held: dict
    buttons: dict
    output_fields: dict
    commands: tuple
    supports_actions: bool

    def supports_reading(self, path):
        if path == "vehicle/display-name":
            return any(self.identity)
        if path == "vehicle/name":
            return bool(self.identity[0])
        if path == "vehicle/class":
            return bool(self.identity[1])
        return path in self.fields or path in self.derived or path in self.output_fields

    def vehicle_identity(self, frame):
        vehicle = _read_path(frame, self.vehicle_path)
        if vehicle is not None and vehicle.ListFields():
            return tuple(getattr(vehicle, name, "") for name in self.identity)
        return None

    def output_values(self, frame, enabled):
        values = {}
        for name in self.output_fields.keys() & enabled:
            value = _read_path(frame, self.output_fields[name])
            if value is not None and (not isinstance(value, float) or isfinite(value)):
                values[name] = (value,)
        return values

    def snapshot(self, frame, enabled=None):
        identity = self.vehicle_identity(frame)
        values = {}
        for name, (path, enum) in self.fields.items():
            if enabled is not None and name not in enabled and not any(
                name in dependencies and derived in enabled for derived, dependencies in self.derived.items()
            ):
                continue
            value = _read_path(frame, path)
            if value is not None:
                value = _on_off(value) if enum is None else enum.get(value)
                if value is not None:
                    values[name] = value
        for name, dependencies in self.derived.items():
            if all(dependency in values for dependency in dependencies):
                values[name] = _on_off(all(values[dependency] == "on" for dependency in dependencies))
        if enabled is not None:
            values = {name: value for name, value in values.items() if name in enabled}
        if identity is not None or values:
            return identity or ("", ""), values
        return None


def build_catalog(schema):
    """Build button definitions and a decoder from a complete game schema."""
    frame_class, supports_actions = _frame_class(schema)
    message = frame_class.DESCRIPTOR
    vehicle_path = []
    for number, name in zip(_VEHICLE_STATE, ("vehicle", "state")):
        field = message.fields_by_name.get(name) or message.fields_by_number.get(number)
        if field is None or field.is_repeated or field.message_type is None:
            raise ValueError("The selected build has no compatible vehicle telemetry.")
        vehicle_path.append(field)
        message = field.message_type
    identity = tuple(
        field.name if field is not None and field.type == FieldDescriptor.TYPE_STRING
        and not field.is_repeated else ""
        for field in (message.fields_by_number.get(1), message.fields_by_number.get(2))
    )
    vehicle_path = tuple(vehicle_path)
    fields = {}
    output_fields = {}
    commands = {command.path: command for command in TELEMETRY_COMMANDS}
    states = []
    for path in _scalar_fields(frame_class.DESCRIPTOR):
        in_vehicle_state = path[:len(vehicle_path)] == vehicle_path
        relative = path[len(vehicle_path):] if in_vehicle_state else path
        field = path[-1]
        name = "/".join(part.name.replace("_", "-") for part in relative)
        if in_vehicle_state:
            name = f"vehicle/{name}"
        label = " / ".join(part.replace("-", " ").capitalize() for part in name.split("/"))

        is_bool = field.type == FieldDescriptor.TYPE_BOOL
        if not is_bool and field.type != FieldDescriptor.TYPE_ENUM:
            if in_vehicle_state and len(relative) == 1 and field.name in identity:
                continue  # Vehicle name and class already have stable output addresses.
            kind = "text" if field.type == FieldDescriptor.TYPE_STRING else "number"
            output_fields[name] = path
            commands[name] = TelemetryCommand(name, label, (TelemetryArgument(label, kind),))
            continue

        legacy = _LEGACY_FIELDS.get(tuple(part.number for part in relative)) if in_vehicle_state else None
        enum_format = None
        if (
            legacy is not None and is_bool == (legacy[1] is None)
            and field.name in _LEGACY_NAMES.get(legacy[0], (legacy[0].replace("-", "_"),))
        ):
            name, enum_format = legacy
            label = _LABELS[name]

        enum = None if is_bool else _enum_values(field, enum_format)
        if enum is not None and not enum:
            continue
        fields[name] = (path, enum)
        states.append((name, label, ON_OFF if is_bool else tuple(dict.fromkeys(enum.values()))))
        if name not in commands:
            commands[name] = TelemetryCommand(name, label, (TelemetryArgument("State", "text"),))

    derived = {name: deps for name, deps in _DERIVED.items() if all(dep in fields for dep in deps)}
    states.extend((name, _LABELS[name], ON_OFF) for name in derived)
    inputs, held, buttons = {}, {}, dict(CONNECTION_BUTTONS)
    for name, value, label in _make_inputs(states):
        address = f"/star-citizen/{name}/{value}"
        item = _inputs_by_state.get((name, value))
        if item is None:
            # Keep new IDs stable across builds and within Qt's signed int range.
            digest = blake2s(address.encode(), digest_size=4).digest()
            button = (1 << 30) | (int.from_bytes(digest, "big") & ((1 << 30) - 1))
            item = TelemetryInput(button, label, address, name)
        if item.button in buttons:
            raise ValueError("The telemetry schema generated conflicting input IDs.")
        buttons[item.button] = item
        if value == "state":
            held[name] = item
        else:
            inputs[name, value] = item
    return InputCatalog(frame_class, vehicle_path, identity, fields, derived, inputs, held, buttons, output_fields, tuple(commands.values()), supports_actions)
