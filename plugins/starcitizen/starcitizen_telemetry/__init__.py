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


"""Star Citizen telemetry client

 updated for 5.0RC1 m77T131
 adds support for passkey and output actions

"""

import logging
import os
import threading
import time
import winreg
from dataclasses import dataclass
from functools import lru_cache
from hashlib import sha256
from itertools import chain
from pathlib import Path
from uuid import uuid4
from weakref import WeakSet

import win32cred
import winerror
from google.protobuf.message import DecodeError
from psygnal import Signal
from PySide6 import QtCore
from pywintypes import error as WindowsError

import gremlin.config
import gremlin.shared_state
from gremlin.input_types import InputType
from gremlin.singleton_decorator import SingletonDecorator
from gremlin.telemetry import TelemetryArgument, TelemetryCommand, TelemetryHub

from ..installation import read_build, running_build
from .diagnostics import TelemetryLog

DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 2942
ADDRESS = f"{DEFAULT_HOST}:{DEFAULT_PORT}"
ENVIRONMENT_FLAG = "GRPC_CLIENT_SERVER_ENABLED"
ADDRESS_ENVIRONMENT = "GRPC_CLIENT_SERVER_ADDRESS"
PORT_ENVIRONMENT = "GRPC_CLIENT_SERVER_PORT"
PASSPHRASE_ENVIRONMENT = "STAR_CITIZEN_TELEMETRY_PASSPHRASE"
PASSPHRASE_CHANNELS = ("LIVE", "PTU", "EPTU", "TECH_PREVIEW")
BUILTIN_REVISION = "4.10"
_PASSPHRASE_TARGET = "GremlinEx/StarCitizen/Telemetry"

syslog = logging.getLogger("system")
FRAME_MAX_AGE = 3.0


def _game_environment(name):
    value = os.getenv(name)
    if value is None:
        for hive, path in (
            (winreg.HKEY_CURRENT_USER, "Environment"),
            (winreg.HKEY_LOCAL_MACHINE, r"SYSTEM\CurrentControlSet\Control\Session Manager\Environment"),
        ):
            try:
                with winreg.OpenKey(hive, path) as key:  # @IgnoreException
                    value, _ = winreg.QueryValueEx(key, name)  # @IgnoreException
                break
            except OSError:
                continue
    return value


@lru_cache(maxsize=8)
def saved_telemetry_passphrase(channel=None):
    """Read the passphrase saved for this Windows user."""
    target = f"{_PASSPHRASE_TARGET}/{channel}" if channel else _PASSPHRASE_TARGET
    try:
        credential = win32cred.CredRead(target, win32cred.CRED_TYPE_GENERIC) # @IgnoreException
        return credential["CredentialBlob"].decode("utf-16-le")
    except WindowsError as error:
        if error.winerror != winerror.ERROR_NOT_FOUND:
            syslog.warning("Could not read the Star Citizen passphrase from Windows Credential Manager (%s)", error.winerror)
    except UnicodeDecodeError:
        syslog.warning("The saved Star Citizen passphrase is invalid.")
    return ""


def _normalize_passphrase(value):
    value = value.strip()
    if any(not 32 <= ord(character) <= 126 for character in value):
        raise ValueError("The telemetry passphrase must contain only printable ASCII characters.")
    return value


def save_telemetry_passphrase(value, channel=None):
    """Store a passphrase locally for this Windows user, or remove it if blank."""
    value = _normalize_passphrase(value)
    target = f"{_PASSPHRASE_TARGET}/{channel}" if channel else _PASSPHRASE_TARGET
    if value:
        win32cred.CredWrite({
            "Type": win32cred.CRED_TYPE_GENERIC,
            "TargetName": target,
            "CredentialBlob": value,
            "Persist": win32cred.CRED_PERSIST_LOCAL_MACHINE,
        }, 0)
    else:
        try:
            win32cred.CredDelete(target, win32cred.CRED_TYPE_GENERIC)
        except WindowsError as error:
            if error.winerror != winerror.ERROR_NOT_FOUND:
                raise
    saved_telemetry_passphrase.cache_clear()


def _channel_passphrase(channel):
    return saved_telemetry_passphrase(channel) or _game_environment(f"{PASSPHRASE_ENVIRONMENT}_{channel}") or ""


def _telemetry_passphrase(channel=None):
    if channel in PASSPHRASE_CHANNELS and (passphrase := _channel_passphrase(channel).strip()):
        return passphrase
    return saved_telemetry_passphrase() or _game_environment(PASSPHRASE_ENVIRONMENT) or ""


def _telemetry_metadata(channel=None):
    passphrase = _normalize_passphrase(_telemetry_passphrase(channel))
    return (("authorization", f"Bearer {passphrase}"),) if passphrase else ()


def telemetry_enabled():
    value = _game_environment(ENVIRONMENT_FLAG)
    return (
        bool(_telemetry_passphrase().strip())
        or str(value).strip().casefold() in {"true", "1", "yes", "on"}
        or any(_channel_passphrase(channel).strip() for channel in PASSPHRASE_CHANNELS)
    )


def _parse_port(value):
    text = str(value).strip()
    if len(text) <= 5 and text.isascii() and text.isdecimal():
        port = int(text)
        if 1 <= port <= 65535:
            return port
    return None


def telemetry_address():
    port = _parse_port(_game_environment(PORT_ENVIRONMENT))
    if port is not None:
        return f"{DEFAULT_HOST}:{port}"

    address = _game_environment(ADDRESS_ENVIRONMENT)
    if isinstance(address, str):
        address = address.strip().casefold()
        if address == "::1":
            address = "[::1]"
        loopback_hosts = (DEFAULT_HOST, "localhost", "[::1]")
        if address in loopback_hosts:
            return f"{address}:{DEFAULT_PORT}"
        host, _, port_text = address.rpartition(":")
        if host in loopback_hosts:
            port = _parse_port(port_text)
            if port is not None:
                return f"{host}:{port}"
    return ADDRESS


def test_telemetry_connection(value, scope):
    """Read one frame on a fresh channel without changing the running receiver."""
    import grpc

    from . import protocol

    address = telemetry_address()
    build = running_build(address)
    channel = build.channel if build else None
    if scope and channel and scope != channel:
        return False, f"Star Citizen is running on {channel}. Select {channel} to test its passphrase."
    if build is not None and build.revision == BUILTIN_REVISION:
        return False, "Star Citizen 4.10 telemetry is retired. Use a 5.x build."
    value = _normalize_passphrase(value)
    if not value:
        # Match the fallback used after clearing this scope in the dialog.
        if scope:
            value = _game_environment(f"{PASSPHRASE_ENVIRONMENT}_{scope}") or _telemetry_passphrase()
        else:
            value = _game_environment(PASSPHRASE_ENVIRONMENT) or ""
        value = _normalize_passphrase(value)
    metadata = (("authorization", f"Bearer {value}"),) if value else ()
    with grpc.insecure_channel(address, options=(("grpc.enable_http_proxy", 0),)) as probe:
        stream = probe.unary_stream(protocol.SERVICE + "TelemetryStream", response_deserializer=protocol.TelemetryFrame.FromString)
        try:
            next(stream(b"", metadata=metadata, timeout=5))
        except StopIteration:
            return False, "Star Citizen closed the connection without sending telemetry."
        except grpc.RpcError as error:
            if error.code() == grpc.StatusCode.UNAUTHENTICATED:
                return False, "Passphrase rejected. Copy the current Game Telemetry Passphrase from Star Citizen."
            if error.code() == grpc.StatusCode.UNAVAILABLE and "no passphrase yet" in (error.details() or "").casefold():
                return False, "Star Citizen has no telemetry passphrase yet. Check the game options and try again."
            if error.code() in (grpc.StatusCode.UNAVAILABLE, grpc.StatusCode.DEADLINE_EXCEEDED):
                return False, f"No telemetry at {address}. Check that Star Citizen is running and telemetry is enabled."
            return False, f"Telemetry test failed ({error.code().name})."
    if not scope and channel and _channel_passphrase(channel).strip():
        return True, f"Test passed. The {channel} override takes precedence. Select {channel} to update the live connection."
    return True, f"Test passed. Received telemetry from {build.label if build else address}."


def _wait_for_channel(channel, ready_state):
    ready = threading.Event()

    def update(state):
        if state == ready_state:
            ready.set()

    channel.subscribe(update, try_to_connect=True)
    try:
        return ready.wait(timeout=1)
    finally:
        channel.unsubscribe(update)


@dataclass(frozen=True)
class TelemetryInput:
    button: int
    label: str
    address: str
    field: str


DEPLOYMENT = {1: "retracted", 2: "deploying", 3: "deployed", 4: "retracting"}
ANNUNCIATOR = {1: "nominal", 2: "off", 3: "minor-flashing", 4: "minor", 5: "major-flashing", 6: "major"}
MASTER_MODE = {1: "navigation", 2: "scm", 3: "stealth"}
ON_OFF = ("on", "off")

# Button IDs are persisted in profiles. Append new groups after the existing groups.
_STATES = (
    ("gear", "Landing gear", DEPLOYMENT.values()),
    ("lights", "Lights", ON_OFF),
    ("shield-generators", "Shield generators", ON_OFF),
    ("shield-emitters", "Shield emitters", ON_OFF),
    ("shield-status", "Shield status", ANNUNCIATOR.values()),
    ("quantum-drive", "Quantum drive status", ANNUNCIATOR.values()),
    ("quantum-spool", "Quantum spool", ON_OFF),
    ("flight-ready", "Flight ready", ON_OFF),
    ("engines", "Engines", ON_OFF),
    ("wings", "Wing transformation", DEPLOYMENT.values()),
    ("vtol", "VTOL", DEPLOYMENT.values()),
    ("main-power", "Main power", ON_OFF),
    ("weapons-power", "Weapons power", ON_OFF),
    ("landed", "Landed", ON_OFF),
    ("master-mode", "Master mode", MASTER_MODE.values()),
)


_ADDITIONAL_POWER_STATES = (
    ("shields", "Shields", ON_OFF),
    ("coolers", "Coolers", ON_OFF),
    ("life-support", "Life support", ON_OFF),
    ("gravity-generators", "Gravity generators", ON_OFF),
    ("sensors", "Sensors", ON_OFF),
)

_STATE_DESCRIPTIONS = {
    "flight-ready": 'Reports "on" when main power and engines are both on.',
    "landed": 'Reports "on" when the vehicle reports it has landed.',
    "shields": 'Reports "on" when shield generators and shield emitters are both on.',
    "quantum-spool": 'Reports "on" when the quantum drive reports that it is spooled.',
}


def _describe_state(field, values):
    expected = ", ".join(f'"{value}"' for value in values)
    detail = _STATE_DESCRIPTIONS.get(field, "")
    return f"Expected values are {expected}. {detail}".rstrip()


DISPLAY_UNITS = {"altitude": ("m", "ft"), "speed": ("m/s", "kph", "mph")}
INSTRUMENT_ROOT = "vehicle/flight/instruments/"
DISPLAY_COMMANDS = (
    TelemetryCommand("altitude_display", "Altitude display", (TelemetryArgument("Altitude", "number"),)),
    TelemetryCommand("altitude_units", "Altitude units", (TelemetryArgument("Units", "text"),)),
    TelemetryCommand("speed_display", "Speed display", (TelemetryArgument("Speed", "number"),),
                     description="Read with speed_display_units. High speeds are shown as a percentage of light speed."),
    TelemetryCommand("speed_units", "Selected speed units", (TelemetryArgument("Units", "text"),)),
    TelemetryCommand("speed_display_units", "Speed readout units", (TelemetryArgument("Units", "text"),)),
)


def display_units() -> dict[str, str]:
    saved = gremlin.config.Configuration().star_citizen_display_units
    return {key: saved[key] if saved.get(key) in choices else choices[0] for key, choices in DISPLAY_UNITS.items()}


def instrument_values(key: str, raw: float | None, unit: str) -> dict[str, tuple]:
    """Convert game meters and meters per second without fabricating missing samples."""
    values = {key + "_units": (unit,)}
    if key == "speed":
        # Keep the nine-cell instrument readable during quantum travel.
        if raw is not None and abs(raw) >= 100_000:
            unit = "% c"
        values["speed_display_units"] = (unit,)
    if raw is not None:
        factor = {"m": 1, "ft": 1 / 0.3048, "m/s": 1, "kph": 3.6, "mph": 1 / 0.44704, "% c": 100 / 299_792_458}
        values[key + "_display"] = (raw * factor[unit],)
    return values


TELEMETRY_COMMANDS = (
    TelemetryCommand("vehicle/display-name", "Vehicle display name", (TelemetryArgument("Name", "text"),),
                     description="Human-readable ship name from the Star Citizen catalog."),
    TelemetryCommand("vehicle/name", "Vehicle name", (TelemetryArgument("Name", "text"),),
                     description="The vehicle name reported by the game. It can be blank."),
    TelemetryCommand("vehicle/class", "Vehicle class", (TelemetryArgument("Class", "text"),),
                     description="The vehicle class name reported by the game. It can be blank."),
) + tuple(
    TelemetryCommand(field, label, (TelemetryArgument("State", "text"),), description=_describe_state(field, values))
    for field, label, values in chain(_STATES, _ADDITIONAL_POWER_STATES)
)
@lru_cache(maxsize=4)
def _enabled_telemetry_paths(disabled):
    return frozenset(command.path for command in TELEMETRY_COMMANDS if f"/star-citizen/{command.path}" not in disabled)


def _make_inputs(states):
    for field, label, values in states:
        for value in ("changed", *values):
            yield field, value, f"{label} — {value.replace('-', ' ')}"

    for field, label, values in states:
        if "deployed" in values or "on" in values:
            active = "deployed" if "deployed" in values else "on"
            yield field, "state", f"{label} (held while {active})"


_inputs_by_state = {
    (field, value): TelemetryInput(index, label, f"/star-citizen/{field}/{value}", field)
    for index, (field, value, label) in enumerate(chain(_make_inputs(_STATES), _make_inputs(_ADDITIONAL_POWER_STATES)), 1)
}
INPUTS = {key: item for key, item in _inputs_by_state.items() if key[1] != "state"}
HELD_INPUTS = {field: item for (field, value), item in _inputs_by_state.items() if value == "state"}
# Reserve stable IDs above the sequential built-ins and below schema-generated IDs (>= 2**30).
TELEMETRY_CONNECTED = TelemetryInput(10000, "telemetry_connected", "/star-citizen/telemetry_connected", "telemetry_connected")
TELEMETRY_DISCONNECTED = TelemetryInput(10001, "telemetry_disconnected", "/star-citizen/telemetry_disconnected", "telemetry_disconnected")
TELEMETRY_START = TelemetryInput(10002, "telemetry_start", "/star-citizen/telemetry_start", "telemetry_start")
CONNECTION_BUTTONS = {item.button: item for item in (TELEMETRY_CONNECTED, TELEMETRY_DISCONNECTED, TELEMETRY_START)}
BUTTONS = {item.button: item for item in _inputs_by_state.values()}
BUTTONS.update(CONNECTION_BUTTONS)


@lru_cache(maxsize=16)
def _load_catalog(encoded_schema):
    from .schema import build_catalog

    try:
        return build_catalog(bytes.fromhex(encoded_schema))
    except (ValueError, TypeError, KeyError, DecodeError) as error:
        syslog.warning("Could not load the saved Star Citizen telemetry schema: %s", error)
        return None


@lru_cache(maxsize=1)
def _sdk_catalog():
    """Optional, locally compiled SDK descriptor for offline 5.0 mapping."""
    path = Path(os.environ["LOCALAPPDATA"]) / "Joystick Gremlin Ex" / "starcitizen" / "sdk-5.0.pb"
    try:
        return _load_catalog(path.read_bytes().hex())
    except FileNotFoundError:
        return None
    except OSError as error:
        syslog.warning("Cannot read Star Citizen SDK descriptor: %s", error)
        return None


def _saved_catalog():
    encoded = gremlin.config.Configuration().star_citizen_telemetry_schema.get("descriptor")
    return _load_catalog(encoded) if isinstance(encoded, str) and encoded else None


def available_buttons():
    client = StarCitizenClient.instance
    return client.buttons if client is not None else _catalog_buttons(_saved_catalog() or _sdk_catalog())


@lru_cache(maxsize=2)
def _load_catalog_set(descriptors):
    return tuple(catalog for descriptor in descriptors if (catalog := _load_catalog(descriptor)) is not None)


def _versioned_catalogs():
    settings = gremlin.config.Configuration().star_citizen_telemetry_schema
    descriptors = tuple(
        descriptor for schemas in settings.get("schema_revisions", {}).values() for descriptor in schemas.values()
    )
    return _load_catalog_set(descriptors)


def has_synchronized_schema():
    """The bundled catalog alone does not indicate a successful game sync."""
    return _saved_catalog() is not None or bool(_versioned_catalogs())


def schema_revisions(*, include_sdk=True):
    settings = gremlin.config.Configuration().star_citizen_telemetry_schema
    revisions = {
        revision for revision, schemas in settings.get("schema_revisions", {}).items()
        if schemas and len(revision.split(".")) == 2
        and all(part.isascii() and part.isdecimal() for part in revision.split("."))
    }
    if include_sdk and _sdk_catalog() is not None:
        revisions.add("5.0")
    return sorted(revisions - {BUILTIN_REVISION}, key=lambda revision: tuple(map(int, revision.split("."))))


def mapping_catalog(revision):
    settings = gremlin.config.Configuration().star_citizen_telemetry_schema
    schemas = settings.get("schema_revisions", {}).get(revision, {})
    preferred = settings.get("preferred_schemas", {}).get(revision)
    schema = schemas.get(preferred) or next(reversed(schemas.values()), None)
    if schema:
        return _load_catalog(schema)
    return _sdk_catalog() if revision == "5.0" else None


def mapping_buttons(revision):
    catalog = mapping_catalog(revision)
    return _catalog_buttons(catalog) if revision == BUILTIN_REVISION or catalog is not None else CONNECTION_BUTTONS


def schema_supports_actions(revision, catalog):
    return revision != BUILTIN_REVISION and catalog is not None and catalog.supports_actions


def mapping_actions(revision):
    if not schema_supports_actions(revision, mapping_catalog(revision)):
        return {}
    settings = gremlin.config.Configuration().star_citizen_telemetry_schema
    actions = settings.get("schema_actions", {}).get(revision, {})
    return {name: GameAction(category, holdable) for name, (category, holdable) in actions.items()}


def known_buttons(catalog=None):
    buttons = dict(BUTTONS)
    if (sdk := _sdk_catalog()) is not None:
        buttons.update(sdk.buttons)
    for remembered in _versioned_catalogs():
        buttons.update(remembered.buttons)
    selected = _saved_catalog()
    if selected is not None:
        buttons.update(selected.buttons)
    buttons.update(available_buttons())
    if catalog is not None:
        buttons.update(catalog.buttons)
    return buttons


def known_commands(catalog=None):
    commands = {command.path: command for command in (*TELEMETRY_COMMANDS, *DISPLAY_COMMANDS)}
    for version in _versioned_catalogs():
        commands.update((command.path, command) for command in version.commands)
    for version in (_sdk_catalog(), _saved_catalog(), catalog):
        if version is not None:
            commands.update((command.path, command) for command in version.commands)
    return tuple(commands.values())


def _cached_build_catalog(build):
    settings = gremlin.config.Configuration().star_citizen_telemetry_schema
    entry = settings.get("schema_builds", {}).get(str(build.executable).casefold(), {})
    if entry.get("fingerprint") != build.fingerprint:
        return None
    descriptor = settings.get("schema_revisions", {}).get(build.revision, {}).get(entry.get("schema"))
    return _load_catalog(descriptor) if descriptor else None


def _remember_build_schema(build, schema, *, preferred=False, settings=None):
    config = gremlin.config.Configuration()
    if settings is None:
        settings = config.star_citizen_telemetry_schema
    key = sha256(schema).hexdigest()
    revisions = dict(settings.get("schema_revisions", {}))
    revision = dict(revisions.get(build.revision, {}))
    revision[key] = schema.hex()
    revisions[build.revision] = revision
    builds = dict(settings.get("schema_builds", {}))
    builds[str(build.executable).casefold()] = {"fingerprint": build.fingerprint, "schema": key}
    defaults = dict(settings.get("preferred_schemas", {}))
    if preferred:
        defaults[build.revision] = key
    config.star_citizen_telemetry_schema = {
        **settings, "schema_revisions": revisions, "schema_builds": builds, "preferred_schemas": defaults,
    }


def _catalog_buttons(catalog):
    return BUTTONS if catalog is None else catalog.buttons


def _on_off(value):
    return "on" if value else "off"


def vehicle_snapshot(frame, enabled=None):
    """Decode only states whose containing message is present."""
    if not frame.vehicle.HasField("state"):
        return None
    state = frame.vehicle.state
    # A frame with no vehicle identity or state subsystems is not a snapshot.
    if not state.ListFields():
        return None
    wanted = enabled.__contains__ if enabled is not None else lambda _name: True
    values = {}
    if wanted("lights"):
        values["lights"] = _on_off(state.lights)
    if state.flight.HasField("state"):
        flight = state.flight.state
        if wanted("landed"):
            values["landed"] = _on_off(flight.landed)
        for name, attribute in (("gear", "gear"), ("vtol", "vtol"), ("wings", "transformation")):
            if wanted(name):
                value = getattr(flight, attribute)
                if value in DEPLOYMENT:
                    values[name] = DEPLOYMENT[value]
    if state.HasField("power"):
        power = state.power
        for name, attribute in (
            ("main-power", "main"), ("engines", "engines"), ("weapons-power", "weapons"),
            ("shield-generators", "shield_generators"), ("shield-emitters", "shield_emitters"),
            ("coolers", "coolers"), ("life-support", "life_support"),
            ("gravity-generators", "gravity_generators"), ("sensors", "sensors"),
        ):
            if wanted(name):
                values[name] = _on_off(getattr(power, attribute))
        if wanted("shields"):
            values["shields"] = _on_off(power.shield_generators and power.shield_emitters)
        if wanted("flight-ready"):
            values["flight-ready"] = _on_off(power.main and power.engines)
    if state.HasField("annunciators"):
        for name, attribute in (("shield-status", "shields"), ("quantum-drive", "quantum_drive")):
            if wanted(name):
                value = getattr(state.annunciators, attribute)
                if value in ANNUNCIATOR:
                    values[name] = ANNUNCIATOR[value]
    if state.HasField("master_mode"):
        if wanted("quantum-spool"):
            values["quantum-spool"] = _on_off(state.master_mode.spooled)
        if wanted("master-mode") and state.master_mode.mode in MASTER_MODE:
            values["master-mode"] = MASTER_MODE[state.master_mode.mode]
    return (state.name, state.class_name), values


class StateChanges:
    def __init__(self, catalog=None):
        from .schema import ContractCache

        self._contracts = ContractCache()
        self._last_sequence = None
        self._catalog = catalog
        self._buttons = _catalog_buttons(catalog)
        self._inputs = INPUTS if catalog is None else catalog.inputs
        self._held_inputs = HELD_INPUTS if catalog is None else catalog.held
        self._identity = None
        self._values = {}
        self._held_buttons = set()
        self._last_vehicle = None
        self._enabled = None
        self.current_snapshot = None

    def snapshot(self):
        if self._identity is None:
            return None
        return self._identity, dict(self._values)

    @property
    def held_buttons(self):
        return frozenset(self._held_buttons)

    def initial_transitions(self):
        """Seed both pulse mappings from this frame only, without retained or inferred prior values."""
        if self.current_snapshot is None:
            return []
        return [
            (self._inputs[field, kind], None, value)
            for field, value in self.current_snapshot[1].items()
            for kind in ("changed", value)
        ]

    def update(self, frame, now, enabled=None):
        changes = []
        if self._catalog is not None:
            self._contracts.restore(frame)
            if self._catalog.event_names:
                header = getattr(frame, "header", None)
                sequence = getattr(header, "sequence", None) if header is not None and frame.HasField("header") else None
                if sequence is None or sequence != self._last_sequence:
                    for event in frame.events.events:
                        name = self._catalog.event_names.get(event.type)
                        if name and (enabled is None or "events/" + name in enabled):
                            changes.append((self._inputs["events", name], "off", name))
                self._last_sequence = sequence
        if enabled != self._enabled:
            self._enabled = enabled
            if enabled is not None:
                self._values = {field: value for field, value in self._values.items() if field in enabled}
                self._held_buttons = {button for button in self._held_buttons if self._buttons[button].field in enabled}
        snapshot = None
        if enabled is None or enabled:
            if self._catalog is None:
                snapshot = vehicle_snapshot(frame, enabled)
            else:
                snapshot = self._catalog.snapshot(frame, enabled)
        self.current_snapshot = snapshot
        if enabled is not None and not enabled:
            self._identity = None
            self._last_vehicle = None
        if self._last_vehicle is not None and now - self._last_vehicle > 2:
            self._identity = None
            self._values.clear()
            self._held_buttons.clear()
            self._last_vehicle = None
        if snapshot is None:
            return changes

        identity, values = snapshot
        self._last_vehicle = now
        if identity != self._identity:
            self._identity = identity
            self._values.clear()
            self._held_buttons.clear()
        for field, value in values.items():
            held_input = self._held_inputs.get(field)
            if held_input is not None:
                if value in ("on", "deployed"):
                    self._held_buttons.add(held_input.button)
                elif value in ("off", "retracted"):
                    self._held_buttons.discard(held_input.button)
            previous = self._values.get(field)
            if previous is not None and value != previous:
                changes.extend((self._inputs[field, kind], previous, value) for kind in ("changed", value))
        self._values.update(values)
        return changes


@dataclass(frozen=True)
class GameAction:
    category: str
    holdable: bool


@dataclass(frozen=True)
class CockpitFrame:
    session: str
    revision: str | None
    catalog: object
    frame: object
    values: dict
    received_at: float


@SingletonDecorator
class StarCitizenClient(QtCore.QObject):
    """Star Citizen client for handling telemetry and input events."""

    frame_changed = Signal(object)
    status_changed = QtCore.Signal(str)
    snapshot_changed = QtCore.Signal(object)
    input_preview_changed = QtCore.Signal(object, object)
    input_event = QtCore.Signal(object)
    units_changed = QtCore.Signal(str, str)
    actions_changed = QtCore.Signal()
    catalog_changed = QtCore.Signal()
    build_status_changed = QtCore.Signal(str)
    _build_ready = QtCore.Signal(object, object, object, str)
    _actions_discovered = QtCore.Signal(str, object)
    _transition = QtCore.Signal(object, object, object)
    _refresh_requested = QtCore.Signal(object, object)
    _snapshot_ready = QtCore.Signal(object)
    _frame_ready = QtCore.Signal(object)

    def __init__(self):
        super().__init__()
        from gremlin import shared_state
        from gremlin.event_handler import EventListener

        app = QtCore.QCoreApplication.instance()
        if app is not None and self.thread() != app.thread():
            self.moveToThread(app.thread())

        self.device_guid = shared_state.star_citizen_tab_guid
        self.current_button = None
        self._held_buttons = frozenset()
        self._dispatch_state = threading.local()
        self._held_definitions = {}
        self.preview_held_buttons = frozenset()
        self.status = "Waiting for Star Citizen"
        self.connected = False
        self.snapshot = None
        self._selected_catalog = _saved_catalog() or _sdk_catalog()
        self._catalog = self._selected_catalog
        self.build = None
        self._connection_build = None
        self.schema_import_needed = False
        self._announced_schema = None
        self.build_status = ""
        self._build_verified = False
        self._build_error = ""
        self._last_build_catalog = None
        self._telemetry_sources = WeakSet()
        self._listener = EventListener()
        self._activation = None
        self._started_session = None
        self._lock = threading.RLock()
        self._instrument_lock = threading.RLock()
        self._instrument_sample = {}
        self._instrument_time = 0.0
        self._closed = threading.Event()
        self._channel = None
        self._cockpit_frame = None
        self._rpc_metadata = ()
        self._actions = {}
        self._action_discovery_available = None
        self._action_refresh_channel = None
        self._commands = set()
        self._worker = None
        self._plugin_users = 0
        self._legacy_user = False
        self._refreshing = False
        self._refresh_requested.connect(self._replay_inputs, QtCore.Qt.ConnectionType.QueuedConnection)
        self._transition.connect(self._handle_telemetry_inputs, QtCore.Qt.ConnectionType.QueuedConnection)
        self._snapshot_ready.connect(self._set_snapshot, QtCore.Qt.ConnectionType.QueuedConnection)
        self._frame_ready.connect(self._emit_frame_changed, QtCore.Qt.ConnectionType.QueuedConnection)
        self._build_ready.connect(self._apply_build, QtCore.Qt.ConnectionType.QueuedConnection)
        self._actions_discovered.connect(self._save_schema_actions, QtCore.Qt.ConnectionType.QueuedConnection)
        TelemetryHub.events().settings_changed.connect(self._telemetry_settings_changed)
        self._listener.profile_started.connect(self._profile_started)
        self._listener.profile_stopping.connect(self._profile_stopping)
        self._listener.profile_stop.connect(self._profile_stopping)
        self._listener.profile_unloaded.connect(self.close)
        self._listener.shutdown.connect(self.close)
        self.telemetry_log = None
        self.set_log_telemetry(gremlin.config.Configuration().star_citizen_log_telemetry)
        self.reconnect()

    def set_log_telemetry(self, enabled):
        if enabled and self.telemetry_log is None:
            try:
                self.telemetry_log = TelemetryLog(persistent=True)
            except OSError:
                syslog.exception("Cannot open Star Citizen telemetry log")
                return False
            self.telemetry_log.note(self.status)
        elif not enabled and self.telemetry_log is not None:
            log, self.telemetry_log = self.telemetry_log, None
            log.close()
        return True

    def reconnect(self):
        """Start the receiver or close its current channel so it picks up new settings."""
        with self._lock:
            if self._closed.is_set():
                return
            channel = self._channel
            self._channel = None
            self._rpc_metadata = ()
            if self._worker is None:
                if telemetry_enabled():
                    self._worker = threading.Thread(target=self._read_telemetry, name="Star Citizen telemetry", daemon=True)
                    self._worker.start()
                else:
                    self._set_status("Set a passphrase in Telemetry Configuration, or enable legacy telemetry with GRPC_CLIENT_SERVER_ENABLED.")
        if channel is not None:
            channel.close()

    def _set_status(self, text, *, connected=False):
        if text != self.status or self.connected != connected:
            self.connected = connected
            self.status = text
            if log := getattr(self, "telemetry_log", None):
                log.note(text)
            self.status_changed.emit(text)

    @QtCore.Slot(object)
    def _set_snapshot(self, snapshot):
        if snapshot is not None and TelemetryHub().disabled_addresses():
            identity, values = snapshot
            enabled = self._enabled_fields(self._catalog)
            snapshot = (identity, {field: value for field, value in values.items() if field in enabled}) if enabled else None
        if self.snapshot != snapshot:
            self.snapshot = snapshot
            self.snapshot_changed.emit(snapshot)

    @QtCore.Slot(object)
    def _emit_frame_changed(self, frame):
        self.frame_changed.emit(frame)

    def is_pressed(self, button):
        state = getattr(self._dispatch_state, "buttons", None)
        if state is not None:
            held, pulse = state
            return button == pulse or button in held
        return button == self.current_button or button in self._held_buttons

    @property
    def buttons(self):
        return _catalog_buttons(self._catalog)

    @property
    def input_catalog(self):
        return self._catalog

    def supports_input(self, button):
        return button in CONNECTION_BUTTONS or (not self._build_error and button in self.buttons)

    def set_input_catalog(self, catalog):
        """Select the manual fallback without replacing a detected running schema."""
        self._selected_catalog = catalog
        if self.build is None:
            self._catalog = catalog
            self._set_snapshot(None)
            self._handle_telemetry_inputs(None, (), frozenset())

    def _select_running_catalog(self, build):
        if build is None:
            return self._selected_catalog, None, ""
        if not build.version:
            return None, None, "Could not read the running Star Citizen executable version."
        if build.revision == BUILTIN_REVISION:
            return None, None, "Star Citizen 4.10 telemetry is retired. Use a 5.x build."
        if build.revision not in schema_revisions(include_sdk=False):
            return None, None, f"Import a telemetry schema for Star Citizen {build.revision}."
        previous = self._last_build_catalog
        if previous is not None and previous[0] == build:
            return previous[1], None, ""
        catalog = _cached_build_catalog(build)
        schema = None
        if catalog is None:
            try:
                schema, catalog = read_telemetry_schema(build.executable)
            except (OSError, ValueError, TypeError, KeyError, DecodeError) as error:
                return None, None, str(error)
        self._last_build_catalog = (build, catalog)
        return catalog, schema, ""

    @QtCore.Slot(object, object, object, str)
    def _apply_build(self, build, catalog, schema, error):
        if self._closed.is_set():
            return
        if build is not None and schema is not None:
            _remember_build_schema(build, schema)
        import_needed = bool(build is not None and build.version and build.revision != BUILTIN_REVISION
                             and build.revision not in schema_revisions(include_sdk=False))
        changed = (build, catalog, error, import_needed) != self._announced_schema
        self._announced_schema = (build, catalog, error, import_needed)
        self.build = build
        self.schema_import_needed = import_needed
        self._build_verified = build is not None and not error
        self._build_error = error
        self._update_build_status()
        if changed:
            self.catalog_changed.emit()

    def _update_build_status(self):
        if self.build is None:
            message = "Running build could not be identified. Using the selected or bundled telemetry schema."
        elif not self._build_verified:
            message = f"{self.build.label}: telemetry unavailable. {self._build_error}"
        else:
            known_inputs = known_buttons()
            missing = len(known_inputs.keys() - self.buttons.keys())
            commands = known_commands(self._catalog)
            unsupported = sum(not self.supports_output(command.path) for command in commands)
            message = f"{self.build.label} (schema {self.build.revision})."
            if missing or unsupported:
                message += f" Unavailable on this build: {missing} inputs and {unsupported} outputs."
            if self.build.revision == BUILTIN_REVISION or self._action_discovery_available is False:
                message += " Game actions are unavailable on this build."
        if message != self.build_status:
            self.build_status = message
            self.build_status_changed.emit(message)

    def supports_output(self, path):
        if any(command.path == path for command in DISPLAY_COMMANDS):
            return True
        if self._build_error:
            return False
        catalog = self._catalog
        if catalog is None:
            return any(command.path == path for command in TELEMETRY_COMMANDS)
        return catalog.supports_reading(path)

    def cockpit_frame(self):
        """Return the latest complete frame from the current telemetry connection."""
        with self._lock:
            snapshot = self._cockpit_frame
            if snapshot is not None and time.monotonic() - snapshot.received_at < FRAME_MAX_AGE:
                return snapshot
        return None

    def add_telemetry_source(self, source):
        """Send vehicle snapshots to a source owned by the Star Citizen plugin."""
        with self._lock:
            self._telemetry_sources.add(source)

    def _live_telemetry_source(self):
        with self._lock:
            return next((source for source in self._telemetry_sources if not source.closed), None)

    def _enabled_fields(self, catalog):
        disabled = TelemetryHub().disabled_addresses()
        if catalog is None:
            return _enabled_telemetry_paths(disabled)
        paths = chain(catalog.fields, catalog.derived, (f"events/{name}" for name in catalog.event_names.values()))
        return frozenset(path for path in paths if f"/star-citizen/{path}" not in disabled)

    def _profile_started(self):
        with self._lock:
            if self._activation is not None:
                return
            self._activation = object()
            current = self._input_frame()
            if current is not None:
                initial = self._current_inputs(current)
                self._started_session = current.session
                transitions = [(TELEMETRY_START, None, "started"), *initial.initial_transitions()]
                self._transition.emit(self._activation, transitions, initial.held_buttons)

    def _input_frame(self) -> CockpitFrame | None:
        current = self.cockpit_frame()
        return current if self.connected and current is not None and current.catalog is self._catalog else None

    def _current_inputs(self, current: CockpitFrame) -> StateChanges:
        # Decode independently so omitted fields never come from an earlier frame.
        initial = StateChanges(current.catalog)
        initial.update(current.frame, current.received_at, self._enabled_fields(current.catalog))
        return initial

    def refresh_telemetry(self) -> bool:
        """Request a replay for the active profile and current game session."""
        with self._lock:
            current = self._input_frame()
            if self._refreshing or self._activation is None or current is None:
                return False
            self._refresh_requested.emit(self._activation, current.session)
            return True

    @QtCore.Slot(object, object)
    def _replay_inputs(self, activation: object, session: str) -> None:
        with self._lock:
            current = self._input_frame()
            if activation is not self._activation or current is None or current.session != session:
                return
            initial = self._current_inputs(current)
        # A replay pulses changed/state mappings without releasing held controls
        # omitted from a partial frame or synthesizing a connection event.
        self._refreshing = True
        try:
            self._handle_telemetry_inputs(activation, initial.initial_transitions(), self.preview_held_buttons)
        finally:
            self._refreshing = False

    def _profile_stopping(self):
        with self._lock:
            self._activation = None
            self._started_session = None
            self._held_buttons = frozenset()
            self._held_definitions.clear()
            pending = tuple(self._commands)
        for command in pending:
            command.cancel()

    def close(self):
        with _client_lock:
            if self._closed.is_set():
                return
            self._closed.set()
            if StarCitizenClient.instance is self:
                StarCitizenClient.instance = None
        self._listener.profile_started.disconnect(self._profile_started)
        self._listener.profile_stopping.disconnect(self._profile_stopping)
        self._listener.profile_stop.disconnect(self._profile_stopping)
        self._listener.profile_unloaded.disconnect(self.close)
        self._listener.shutdown.disconnect(self.close)
        TelemetryHub.events().settings_changed.disconnect(self._telemetry_settings_changed)
        self._profile_stopping()
        with self._lock:
            channel = self._channel
        if channel is not None:
            channel.close()
        if self._worker is not None and self._worker is not threading.current_thread():
            self._worker.join(timeout=1.25)
        self._publish_vehicle_telemetry(None)
        self.set_log_telemetry(False)

    def set_display_unit(self, key: str, unit: str | None = None) -> bool:
        """Cycle or set a preference and replay only that instrument, even at zero."""
        choices = DISPLAY_UNITS[key]
        with self._instrument_lock:
            units = display_units()
            if unit is None:
                unit = choices[(choices.index(units[key]) + 1) % len(choices)]
            if unit not in choices or unit == units[key]:
                return False
            units[key] = unit
            gremlin.config.Configuration().star_citizen_display_units = units
            source = self._live_telemetry_source()
            if source is not None:
                raw = self._instrument_sample.get(key) if time.monotonic() - self._instrument_time < 3 else None
                values = instrument_values(key, raw, unit)
                enabled = source.enabled_paths()
                source.publish_frame({k: v for k, v in values.items() if k in enabled}, complete=False, force=True)
        self.units_changed.emit(key, unit)
        return True

    def _publish_vehicle_telemetry(self, snapshot, catalog=None, input_frame=None):
        source = self._live_telemetry_source()
        if source is None:
            return {}
        enabled = source.enabled_paths()
        frame = {}
        identity = None
        if snapshot is not None:
            identity, states = snapshot
            frame.update((field, (value,)) for field, value in states.items() if field in enabled)
        if catalog is not None:
            # Derived outputs can be enabled independently of the raw OSC addresses.
            readings = catalog.output_values(input_frame, enabled | {INSTRUMENT_ROOT + key for key in DISPLAY_UNITS})
            frame.update((k, v) for k, v in readings.items() if k in enabled)
            identity = catalog.vehicle_identity(input_frame)
        if identity is not None:
            for path, value in zip(("vehicle/name", "vehicle/class"), identity, strict=True):
                if path in enabled:
                    frame[path] = (value,)
            if "vehicle/display-name" in enabled:
                from ..ship_names import ship_name

                name = ship_name(identity[1], identity[0], gremlin.config.Configuration().star_citizen_ship_names)
                if name:
                    frame["vehicle/display-name"] = (name,)
        with self._instrument_lock:
            self._instrument_sample = {}
            if catalog is not None or snapshot is not None:
                self._instrument_time = time.monotonic()
                for key, unit in display_units().items():
                    args = readings.get(INSTRUMENT_ROOT + key) if catalog is not None else None
                    if args:
                        self._instrument_sample[key] = args[0]
                    values = instrument_values(key, args[0] if args else None, unit)
                    frame.update((k, v) for k, v in values.items() if k in enabled)
            source.publish_frame(frame)
        return frame

    def _telemetry_frames(self, channel, responses):
        """End a superseded stream even if closing the channel interrupts a blocked read."""
        import grpc

        while not self._closed.is_set() and channel is self._channel:
            try:
                frame = next(responses, None)  # @IgnoreException
            except grpc.RpcError as error:
                if error.code() == grpc.StatusCode.CANCELLED and (self._closed.is_set() or channel is not self._channel):
                    return
                raise
            if frame is None or self._closed.is_set() or channel is not self._channel:
                return
            yield frame

    def _read_telemetry(self):
        try:
            import grpc

            from . import protocol
        except ImportError:
            self._set_status("Star Citizen telemetry requires grpcio and protobuf")
            return

        config = gremlin.config.Configuration()
        verbose = config.verbose_mode_star_citizen

        while not self._closed.is_set():
            previous_snapshot = None
            received_frame = False
            address = telemetry_address()
            with self._lock:
                if self._closed.is_set():
                    return
                channel = grpc.insecure_channel(address, options=(("grpc.enable_http_proxy", 0),))
                self._channel = channel
                self._rpc_metadata = ()
            metadata = ()
            try:
                if not _wait_for_channel(channel, grpc.ChannelConnectivity.READY):
                    if not self._closed.is_set():
                        self._set_status(f"Waiting for Star Citizen at {address}")
                    continue
                if self._closed.is_set():
                    return
                build = running_build(address)
                catalog, schema, schema_error = self._select_running_catalog(build)
                with self._lock:
                    if self._closed.is_set() or channel is not self._channel:
                        continue
                    self._catalog = catalog
                    self._connection_build = build
                    self._action_discovery_available = None
                if schema_error:
                    self._set_status("Waiting for a compatible Star Citizen telemetry schema.")
                    self._build_ready.emit(build, catalog, schema, schema_error)
                    continue
                try:
                    metadata = _telemetry_metadata(build.channel if build is not None else None)
                except ValueError:
                    self._set_status("The telemetry passphrase must contain only printable ASCII characters.")
                    continue
                with self._lock:
                    if self._closed.is_set() or channel is not self._channel:
                        continue
                    self._rpc_metadata = metadata
                discover_actions = build is None or schema_supports_actions(build.revision, catalog)
                if not discover_actions:
                    self._action_discovery_available = False
                self._build_ready.emit(build, catalog, schema, schema_error)
                stream = channel.unary_stream(
                    protocol.SERVICE + "TelemetryStream",
                    response_deserializer=protocol.TelemetryFrame.FromString,
                )  # @IgnoreException
                previous_frame = protocol.TelemetryFrame()
                session = uuid4().hex
                catalog = self._catalog
                changes = StateChanges(catalog)
                previous_held_buttons = frozenset()
                self._set_status(f"Waiting for Star Citizen telemetry at {address}")
                responses = stream(b"", metadata=metadata)  # @IgnoreException
                last_received = None
                for frame_number, frame in enumerate(self._telemetry_frames(channel, responses), 1): # @IgnoreException
                    if frame_number == 1:
                        # The game can listen before its telemetry passphrase is ready.
                        if discover_actions:
                            self._discover_actions(channel)
                        if self._closed.is_set() or channel is not self._channel:
                            break
                        self._set_connected_status()
                        if verbose:
                            syslog.info("STAR CITIZEN: receiving telemetry frames")
                    catalog_changed = self._catalog is not catalog
                    if catalog_changed:
                        catalog = self._catalog
                        changes = StateChanges(catalog)
                    input_frame = frame if catalog is None else catalog.frame_class.FromString(frame.SerializeToString())
                    received_at = time.monotonic()
                    if last_received is not None and received_at - last_received >= FRAME_MAX_AGE:
                        if log := getattr(self, "telemetry_log", None):
                            log.note(f"Telemetry delayed - resumed after {received_at - last_received:.2f} seconds")
                    last_received = received_at
                    transitions = changes.update(input_frame, received_at, self._enabled_fields(catalog))
                    snapshot = changes.snapshot()
                    output_snapshot = snapshot if catalog is None else changes.current_snapshot
                    values = self._publish_vehicle_telemetry(output_snapshot, catalog, input_frame)
                    with self._lock:
                        # Profile start either replays this frame or precedes its
                        # delivery to the new activation, never both.
                        activation = self._activation
                        # Also cover profile activation while the previous sample was stale.
                        if activation is not None and self._started_session != session:
                            self._started_session = session
                            transitions.insert(0, (TELEMETRY_START, None, "started"))
                            if not received_frame:
                                transitions.extend(changes.initial_transitions())
                        self._cockpit_frame = CockpitFrame(
                            session, build.revision if build is not None else None,
                            catalog, input_frame, values, received_at,
                        )
                    if catalog_changed or snapshot != previous_snapshot:
                        if verbose:
                            self._log_snapshot_change(previous_snapshot, snapshot)
                        self._snapshot_ready.emit(snapshot)
                        previous_snapshot = snapshot
                    held_buttons = changes.held_buttons
                    if not received_frame:
                        # Publish the initial readings before running any connection mappings.
                        received_frame = True
                        transitions.insert(0, (TELEMETRY_CONNECTED, "disconnected", "connected"))
                    if catalog_changed or transitions or held_buttons != previous_held_buttons:
                        self._transition.emit(activation, transitions, held_buttons)
                    previous_held_buttons = held_buttons
                    if frame_number == 1 or frame != previous_frame:
                        previous_frame.CopyFrom(frame)
                        self._frame_ready.emit(frame)
            except grpc.RpcError as error:
                if not self._closed.is_set() and channel is self._channel:
                    if error.code() == grpc.StatusCode.UNAUTHENTICATED:
                        if metadata:
                            self._set_status("Star Citizen rejected the telemetry passphrase. Update it in Telemetry Configuration.")
                        else:
                            self._set_status("Star Citizen requires a telemetry passphrase. Open Telemetry Configuration.")
                    elif error.code() == grpc.StatusCode.UNAVAILABLE and "no passphrase yet" in (error.details() or "").casefold():
                        self._set_status(
                            "Star Citizen is running but has no telemetry passphrase yet. Retrying automatically. "
                            "Check Game Telemetry Passphrase in the game options, then apply it in Telemetry Configuration."
                        )
                    else:
                        self._set_status(f"Star Citizen telemetry: {error.code().name}")
            except ValueError:
                # Closing a channel can race with starting an RPC on it.
                with self._lock:
                    if not self._closed.is_set() and channel is self._channel:
                        raise
            finally:
                if self.connected:
                    self._set_status("Waiting for Star Citizen telemetry.")
                self._publish_vehicle_telemetry(None)
                channel.close()
                with self._lock:
                    reconnect_requested = channel is not self._channel
                    self._channel = None
                    self._cockpit_frame = None
                    self._rpc_metadata = ()
                    self._connection_build = None
                    self._action_discovery_available = None
                    activation = self._activation
                self._set_actions(None, {})
                if not self._closed.is_set():
                    if previous_snapshot is not None and verbose:
                        syslog.info("STAR CITIZEN: telemetry stream ended")
                    self._snapshot_ready.emit(None)
                    # Failed attempts before the first frame have no matching disconnect.
                    transitions = [(TELEMETRY_DISCONNECTED, "connected", "disconnected")] if received_frame else []
                    self._transition.emit(activation, transitions, frozenset())
                if not reconnect_requested:
                    self._closed.wait(2)

    @staticmethod
    def _log_snapshot_change(previous, snapshot):
        if snapshot is None:
            syslog.info("STAR CITIZEN: vehicle telemetry unavailable")
            return

        identity, values = snapshot
        vehicle = identity[1] or identity[0] or "unknown vehicle"
        if previous is None or previous[0] != identity:
            state = ", ".join(f"{field}={value}" for field, value in sorted(values.items()))
            syslog.info("STAR CITIZEN: %s initial state: %s", vehicle, state)
            return

        previous_values = previous[1]
        updates = ", ".join(
            f"{field}: {previous_values.get(field, 'unavailable')} -> {values.get(field, 'unavailable')}"
            for field in sorted(previous_values.keys() | values.keys())
            if previous_values.get(field) != values.get(field)
        )
        syslog.info("STAR CITIZEN: %s %s", vehicle, updates)

    @QtCore.Slot(object, object, object)
    def _handle_telemetry_inputs(self, activation, transitions, held_buttons):
        disabled = TelemetryHub().disabled_addresses()
        buttons = self.buttons
        transitions = [
            transition for transition in transitions
            if transition[0].button in buttons and f"/star-citizen/{transition[0].field}" not in disabled
        ]
        held_buttons = frozenset(
            button for button in held_buttons
            if button in buttons and f"/star-citizen/{buttons[button].field}" not in disabled
        )
        if transitions or held_buttons != self.preview_held_buttons:
            newly_pressed = held_buttons - self.preview_held_buttons
            self.preview_held_buttons = held_buttons
            pulse_buttons = frozenset(item.button for item, _, _ in transitions)
            self.input_preview_changed.emit(pulse_buttons, held_buttons)
            if transitions:
                self._highlight_input(transitions, newly_pressed)
        if activation is not None:
            self._emit_inputs(activation, transitions, held_buttons)

    @QtCore.Slot()
    def _telemetry_settings_changed(self):
        self._set_snapshot(self.snapshot)
        self._handle_telemetry_inputs(self._activation, (), self.preview_held_buttons)

    def _highlight_input(self, transitions, newly_pressed):

        profile = gremlin.shared_state.current_profile
        if profile is None or gremlin.shared_state.is_running or gremlin.shared_state.is_highlighting_suspended():
            return
        config = gremlin.config.Configuration()
        if not config.highlight_enabled or not config.highlight_input_buttons:
            return

        # Each change supplies a destination and a generic pulse. Select one row
        # so a single frame cannot repeatedly change the input selection.
        destinations = []
        changed = []
        for item, previous, value in transitions:
            candidates = changed if item.address.endswith("/changed") else destinations
            candidates.append((item, previous, value))

        buttons = self.buttons
        held = [(buttons[button], "off", "on") for button in sorted(newly_pressed) if button in buttons]
        for item, previous, value in (*destinations, *held, *changed):
            if profile.settings.getInputVisible(self.device_guid, InputType.StarCitizen, item.button):
                self._listener.button_state_change.emit(self._button_event(item, previous, value, True))
                return

    def _emit_inputs(self, activation, transitions, held_buttons):

        if not gremlin.shared_state.is_running or self._activation is not activation:
            return

        definitions = self.buttons
        held_buttons = held_buttons & definitions.keys()
        released = self._held_buttons - held_buttons
        pressed = held_buttons - self._held_buttons
        previous_definitions = self._held_definitions
        self._held_buttons = frozenset(held_buttons)
        self._held_definitions = {button: definitions[button] for button in held_buttons}
        osc = None
        if (released or pressed or transitions) and gremlin.config.Configuration().startup_osc_enabled:
            from gremlin.ui.osc_device import OscInterface

            osc = OscInterface()
        for button in sorted(released | pressed):
            if self._activation is not activation:
                return
            is_pressed = button in pressed
            previous, value = ("off", "on") if is_pressed else ("on", "off")
            definition = definitions.get(button) if is_pressed else previous_definitions.get(button)
            if definition is not None:
                self._emit_button(activation, definition, previous, value, is_pressed, osc)

        for item, previous, value in transitions:
            try:
                for is_pressed in (True, False):
                    if self._activation is not activation:
                        return
                    self.current_button = item.button if is_pressed else None
                    self._emit_button(activation, item, previous, value, is_pressed, osc)
            finally:
                self.current_button = None

    def _emit_button(self, activation, item, previous, value, pressed, osc):
        event = self._button_event(item, previous, value, pressed)
        # The UI may have processed later frames by the time mappings query this edge.
        buttons = self._held_buttons, self.current_button
        self.input_event.emit(event)
        if self._activation is not activation:
            return
        self._listener.queueInputCallback(lambda: self._dispatch_button(activation, event, buttons))
        if osc is not None and self._activation is activation:
            osc.osc_message.emit(item.address, (float(pressed),))

    def _dispatch_button(self, activation, event, buttons):
        # Mappings can wait for UI-thread vJoy writes. Never run them on the UI thread.
        if self._activation is not activation or not gremlin.shared_state.is_running:
            return
        self._dispatch_state.buttons = buttons
        try:
            self._listener.joystick_event.emit(event)
        finally:
            del self._dispatch_state.buttons

    def _button_event(self, item, previous, value, pressed):
        from gremlin.event_handler import Event
        from gremlin.input_types import InputType
        from gremlin.types import EventSourceType

        return Event(
            event_type=InputType.StarCitizen,
            override_input_type=InputType.JoystickButton,
            device_guid=self.device_guid,
            identifier=item.button,
            is_pressed=pressed,
            value=pressed,
            is_virtual=True,
            source=EventSourceType.Virtual,
            extra_data={"osc_address": item.address, "previous": previous, "state": value},
        )

    def action_names(self):
        with self._lock:
            return sorted(self._actions)

    @property
    def actions_known(self):
        return self._action_discovery_available is not None

    def action_details(self, name):
        with self._lock:
            return self._actions.get(name)

    def _set_actions(self, channel, actions):
        with self._lock:
            if channel is not self._channel or self._actions == actions:
                return
            self._actions = actions
        self.actions_changed.emit()
        if channel is not None and self.connected:
            self._set_connected_status()

    def _set_connected_status(self):
        detail = "telemetry and actions" if self._actions else "telemetry"
        self._set_status(f"Connected to Star Citizen ({detail})", connected=True)

    def _discover_actions(self, channel):
        import grpc

        from . import protocol
        verbose = gremlin.config.Configuration().verbose_mode_star_citizen

        with self._lock:
            if channel is not self._channel:
                return
            metadata = self._rpc_metadata
            build = self._connection_build
            if build is not None and not schema_supports_actions(build.revision, self._catalog):
                return
        discover = channel.unary_unary(
            protocol.SERVICE + "ListTriggerableActions",
            response_deserializer=protocol.ActionList.FromString,
        )
        try:
            reply = discover(b"", timeout=1, metadata=metadata)  # @IgnoreException
        except grpc.RpcError as error:
            if error.code() == grpc.StatusCode.UNIMPLEMENTED:
                self._action_discovery_available = False
                self._set_actions(channel, {})
            else:
                if verbose:
                    syslog.info(f"Star Citizen action discovery: {error.code().name}")
        except ValueError:
            with self._lock:
                if not self._closed.is_set() and channel is self._channel:
                    raise
        else:
            self._action_discovery_available = True
            actions = {
                item.action_name: GameAction(item.category, item.holdable)
                for item in reply.actions if item.action_name
            }
            self._set_actions(channel, actions)
            if build is not None:
                self._actions_discovered.emit(build.revision, actions)

    @QtCore.Slot(str, object)
    def _save_schema_actions(self, revision, actions):
        config = gremlin.config.Configuration()
        settings = config.star_citizen_telemetry_schema
        cached = dict(settings.get("schema_actions", {}))
        entry = {name: [item.category, item.holdable] for name, item in actions.items()}
        if cached.get(revision) != entry:
            cached[revision] = entry
            config.star_citizen_telemetry_schema = {**settings, "schema_actions": cached}
            self.actions_changed.emit()

    def refresh_actions(self):
        """Request a new list of commands from the running game without blocking Qt."""
        with self._lock:
            channel = self._channel
            if channel is None or self._cockpit_frame is None or channel is self._action_refresh_channel or self._closed.is_set():
                return
            self._action_refresh_channel = channel

        def refresh():
            try:
                self._discover_actions(channel)
            finally:
                with self._lock:
                    if self._action_refresh_channel is channel:
                        self._action_refresh_channel = None

        threading.Thread(target=refresh, name="Star Citizen actions", daemon=True).start()

    def trigger(self, action_name, hold_ms=0, *, expected_session=None):
        """Submit an advertised command without waiting on the input thread."""
        with self._lock:
            if (
                self._activation is None
                or self._channel is None
                or (expected_session is not None and (
                    (snapshot := self.cockpit_frame()) is None or snapshot.session != expected_session
                ))
                or action_name not in self._actions
                or (hold_ms and not self._actions[action_name].holdable)
                or len(self._commands) >= 16
            ):
                return False
            from . import protocol

            command = self._channel.unary_unary(
                protocol.SERVICE + "TriggerGameAction",
                request_serializer=protocol.ActionRequest.SerializeToString,
                response_deserializer=protocol.ActionResponse.FromString,
            )
            request = protocol.ActionRequest(action_name=action_name)
            if hold_ms:
                request.hold_ms = hold_ms
            result = command.future(request, timeout=1, metadata=self._rpc_metadata)
            self._commands.add(result)
            gear_frame = self.cockpit_frame() if action_name == "v_toggle_landing_system" else None
            result.add_done_callback(lambda future: self._command_done(future, action_name, gear_frame))
            return True

    def _command_done(self, future, action_name, gear_frame):
        import grpc

        with self._lock:
            self._commands.discard(future)
        try:
            result = future.result()  # @IgnoreException
            if result.status != 1:
                syslog.warning(f"Star Citizen action {action_name} rejected: {result.message} ({result.status})")
                # Only FAILED permits a directional fallback. Never replay an ambiguous
                # timeout, a filtered command, or a toggle during gear travel.
                if result.status == 5 and gear_frame is not None:
                    gear = gear_frame.values.get("gear")
                    target = {
                        ("deployed",): "v_retract_landing_system",
                        ("retracted",): "v_deploy_landing_system",
                    }.get(gear)
                    live = self.cockpit_frame()
                    if target and live and live.session == gear_frame.session and live.values.get("gear") == gear:
                        self.trigger(target, expected_session=gear_frame.session)
        except grpc.FutureCancelledError:
            pass
        except grpc.RpcError as error:
            syslog.warning(f"Star Citizen action {action_name} RPC: {error.code().name}")


_client_lock = threading.Lock()


def get_client():
    """Return the shared telemetry client.

    Connect to frame_changed to receive each distinct protobuf TelemetryFrame on
    the Qt application thread. Treat the frame as read-only. The first frame of
    each connection is delivered.
    """
    with _client_lock:
        client = StarCitizenClient()
        if not client._plugin_users:
            client._legacy_user = True
        return client


def acquire_client():
    """Keep the shared receiver running while a plugin instance uses it."""
    with _client_lock:
        client = StarCitizenClient()
        client._plugin_users += 1
        return client


def release_client(client):
    """Stop the receiver after the final plugin instance using it is removed."""
    with _client_lock:
        if StarCitizenClient.instance is not client or not client._plugin_users:
            return
        client._plugin_users -= 1
        if client._plugin_users or client._legacy_user:
            return
        StarCitizenClient.instance = None
    client.close()


def read_telemetry_schema(path):
    """Read a game executable's telemetry descriptor and build its input catalog."""
    from .schema import build_catalog, read_executable

    schema = read_executable(path)
    return schema, build_catalog(schema)


def save_telemetry_schema(path, schema, catalog):
    """Remember the installed game descriptor while preserving labels for old mappings."""
    build = read_build(path)
    if build.revision == BUILTIN_REVISION:
        raise ValueError("Star Citizen 4.10 telemetry is retired. Select a 5.x build.")
    if not build.version:
        raise ValueError("The game version could not be read from the selected executable.")
    config = gremlin.config.Configuration()
    settings = config.star_citizen_telemetry_schema
    labels = dict(settings.get("retired_labels", {}))
    labels.update(
        (str(button), definition.label) for button, definition in known_buttons().items()
        if button not in catalog.buttons and button not in BUTTONS
    )
    revisions = dict(settings.get("schema_revisions", {}))
    previous = settings.get("descriptor")
    if (
        isinstance(previous, str) and previous != schema.hex()
        and not any(previous in entries.values() for entries in revisions.values())
        and _load_catalog(previous) is not None
    ):
        # Old profiles had one unversioned descriptor. Keep its capabilities without
        # using that descriptor to approve or decode an unknown running revision.
        legacy = dict(revisions.get("unknown", {}))
        legacy[sha256(bytes.fromhex(previous)).hexdigest()] = previous
        revisions["unknown"] = legacy
    _remember_build_schema(build, schema, preferred=True, settings={
        **settings,
        "schema_revisions": revisions,
        "installation_folder": str(build.executable.parent.parent),
        "executable": str(build.executable),
        "descriptor": schema.hex(),
        "retired_labels": labels,
    })
    return build.revision


def is_button_pressed(button):
    """Read a virtual button without starting the telemetry client."""
    client = StarCitizenClient.instance
    return client is not None and client.is_pressed(button)
