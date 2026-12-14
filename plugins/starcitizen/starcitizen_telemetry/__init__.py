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


"""Star Citizen telemetry client, vehicle state transitions, and virtual inputs."""

import logging
import os
import threading
import time
import winreg
from dataclasses import dataclass
from functools import lru_cache
from itertools import chain

from psygnal import Signal
from weakref import WeakSet

from PySide6 import QtCore

import gremlin.config
import gremlin.shared_state
from gremlin.input_types import InputType
from gremlin.singleton_decorator import SingletonDecorator
from gremlin.telemetry import TelemetryArgument, TelemetryCommand, TelemetryHub

DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 2942
ADDRESS = f"{DEFAULT_HOST}:{DEFAULT_PORT}"
ENVIRONMENT_FLAG = "GRPC_CLIENT_SERVER_ENABLED"
ADDRESS_ENVIRONMENT = "GRPC_CLIENT_SERVER_ADDRESS"
PORT_ENVIRONMENT = "GRPC_CLIENT_SERVER_PORT"

syslog = logging.getLogger("system")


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


def telemetry_enabled():
    value = _game_environment(ENVIRONMENT_FLAG)
    return str(value).strip().casefold() in {"true", "1", "yes", "on"}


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


TELEMETRY_COMMANDS = (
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
BUTTONS = {item.button: item for item in _inputs_by_state.values()}
_BUILTIN_FIELDS = frozenset(item.field for item in BUTTONS.values())


@lru_cache(maxsize=1)
def _load_catalog(encoded_schema):
    from google.protobuf.message import DecodeError

    from .schema import build_catalog

    try:
        return build_catalog(bytes.fromhex(encoded_schema))
    except (ValueError, TypeError, KeyError, DecodeError) as error:
        syslog.warning("Could not load the saved Star Citizen telemetry schema: %s", error)
        return None


def _saved_catalog():
    encoded = gremlin.config.Configuration().star_citizen_telemetry_schema.get("descriptor")
    return _load_catalog(encoded) if isinstance(encoded, str) and encoded else None


def available_buttons():
    client = StarCitizenClient.instance
    return client.buttons if client is not None else _catalog_buttons(_saved_catalog())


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
        self._catalog = catalog
        self._buttons = _catalog_buttons(catalog)
        self._inputs = INPUTS if catalog is None else catalog.inputs
        self._held_inputs = HELD_INPUTS if catalog is None else catalog.held
        self._identity = None
        self._values = {}
        self._held_buttons = set()
        self._last_vehicle = None
        self._enabled = None

    def snapshot(self):
        if self._identity is None:
            return None
        return self._identity, dict(self._values)

    @property
    def held_buttons(self):
        return frozenset(self._held_buttons)

    def update(self, frame, now, enabled=None):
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
        if enabled is not None and not enabled:
            self._identity = None
            self._last_vehicle = None
        if self._last_vehicle is not None and now - self._last_vehicle > 2:
            self._identity = None
            self._values.clear()
            self._held_buttons.clear()
            self._last_vehicle = None
        if snapshot is None:
            return []

        identity, values = snapshot
        self._last_vehicle = now
        if identity != self._identity:
            self._identity = identity
            self._values.clear()
            self._held_buttons.clear()
        changes = []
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


@SingletonDecorator
class StarCitizenClient(QtCore.QObject):
    """Star Citizen client for handling telemetry and input events."""

    frame_changed = Signal(object)
    status_changed = QtCore.Signal(str)
    snapshot_changed = QtCore.Signal(object)
    input_preview_changed = QtCore.Signal(object, object)
    input_event = QtCore.Signal(object)
    actions_changed = QtCore.Signal()
    _transition = QtCore.Signal(object, object, object)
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
        self._held_buttons = set()
        self.preview_held_buttons = frozenset()
        self.status = "Waiting for Star Citizen"
        self.snapshot = None
        self._catalog = _saved_catalog()
        self._telemetry_sources = WeakSet()
        self._listener = EventListener()
        self._activation = None
        self._lock = threading.RLock()
        self._closed = threading.Event()
        self._channel = None
        self._actions = {}
        self._action_refresh_channel = None
        self._commands = set()
        self._worker = None
        self._plugin_users = 0
        self._legacy_user = False
        self._transition.connect(self._handle_telemetry_inputs, QtCore.Qt.ConnectionType.QueuedConnection)
        self._snapshot_ready.connect(self._set_snapshot, QtCore.Qt.ConnectionType.QueuedConnection)
        self._frame_ready.connect(self._emit_frame_changed, QtCore.Qt.ConnectionType.QueuedConnection)
        TelemetryHub.events().settings_changed.connect(self._telemetry_settings_changed)
        self._listener.profile_started.connect(self._profile_started)
        self._listener.profile_stopping.connect(self._profile_stopping)
        self._listener.profile_stop.connect(self._profile_stopping)
        self._listener.profile_unloaded.connect(self.close)
        self._listener.shutdown.connect(self.close)
        if telemetry_enabled():
            self._worker = threading.Thread(target=self._read_telemetry, name="Star Citizen telemetry", daemon=True)
            self._worker.start()
        else:
            self._set_status("Set GRPC_CLIENT_SERVER_ENABLED=true to enable telemetry")

    def _set_status(self, text):
        if text != self.status:
            self.status = text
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
        return button == self.current_button or button in self._held_buttons

    @property
    def buttons(self):
        return _catalog_buttons(self._catalog)

    def set_input_catalog(self, catalog):
        self._catalog = catalog
        self._set_snapshot(None)
        self._handle_telemetry_inputs(None, (), frozenset())

    def add_telemetry_source(self, source):
        """Send vehicle snapshots to a source owned by the Star Citizen plugin."""
        with self._lock:
            self._telemetry_sources.add(source)

    def _live_telemetry_source(self):
        with self._lock:
            return next((source for source in self._telemetry_sources if not source.closed), None)

    def _enabled_fields(self, catalog):
        enabled = _enabled_telemetry_paths(TelemetryHub().disabled_addresses())
        if catalog is not None:
            enabled = enabled | (catalog.fields.keys() - _BUILTIN_FIELDS)
        return enabled

    def _profile_started(self):
        with self._lock:
            self._activation = object()

    def _profile_stopping(self):
        with self._lock:
            self._activation = None
            self._held_buttons.clear()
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

    def _publish_vehicle_telemetry(self, snapshot):
        source = self._live_telemetry_source()
        if source is None:
            return
        if snapshot is None:
            source.clear()
            return
        (name, class_name), states = snapshot
        enabled = source.enabled_paths()
        frame = {field: (value,) for field, value in states.items() if field in enabled}
        if "vehicle/name" in enabled:
            frame["vehicle/name"] = (name,)
        if "vehicle/class" in enabled:
            frame["vehicle/class"] = (class_name,)
        source.publish_frame(frame)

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
            address = telemetry_address()
            channel = grpc.insecure_channel(address, options=(("grpc.enable_http_proxy", 0),))
            with self._lock:
                if self._closed.is_set():
                    channel.close()
                    return
                self._channel = channel
            try:
                if not _wait_for_channel(channel, grpc.ChannelConnectivity.READY):
                    if not self._closed.is_set():
                        self._set_status(f"Waiting for Star Citizen at {address}")
                    continue
                if self._closed.is_set():
                    return
                self._discover_actions(channel)
                stream = channel.unary_stream(
                    protocol.SERVICE + "TelemetryStream",
                    response_deserializer=protocol.TelemetryFrame.FromString,
                )  # @IgnoreException
                previous_frame = protocol.TelemetryFrame()
                catalog = self._catalog
                changes = StateChanges(catalog)
                previous_activation = None
                previous_held_buttons = frozenset()
                self._set_connected_status()
                for frame_number, frame in enumerate(stream(b""), 1):  # @IgnoreException
                    if frame_number == 1 and verbose:
                        syslog.info("STAR CITIZEN: receiving telemetry frames")
                    with self._lock:
                        activation = self._activation
                    catalog_changed = self._catalog is not catalog
                    if catalog_changed:
                        catalog = self._catalog
                        changes = StateChanges(catalog)
                    input_frame = frame if catalog is None else catalog.frame_class.FromString(frame.SerializeToString())
                    transitions = changes.update(input_frame, time.monotonic(), self._enabled_fields(catalog))
                    snapshot = changes.snapshot()
                    self._publish_vehicle_telemetry(snapshot)
                    if catalog_changed or snapshot != previous_snapshot:
                        if verbose:
                            self._log_snapshot_change(previous_snapshot, snapshot)
                        self._snapshot_ready.emit(snapshot)
                        previous_snapshot = snapshot
                    held_buttons = changes.held_buttons
                    if catalog_changed or transitions or held_buttons != previous_held_buttons or activation is not previous_activation:
                        self._transition.emit(activation, transitions, held_buttons)
                    previous_activation = activation
                    previous_held_buttons = held_buttons
                    if frame_number == 1 or frame != previous_frame:
                        previous_frame.CopyFrom(frame)
                        self._frame_ready.emit(frame)
            except grpc.RpcError as error:
                if not self._closed.is_set():
                    self._set_status(f"Star Citizen telemetry: {error.code().name}")
            finally:
                self._publish_vehicle_telemetry(None)
                channel.close()
                with self._lock:
                    self._channel = None
                    activation = self._activation
                self._set_actions(None, {})
                if not self._closed.is_set():
                    if previous_snapshot is not None and verbose:
                        syslog.info("STAR CITIZEN: telemetry stream ended")
                    self._snapshot_ready.emit(None)
                    self._transition.emit(activation, [], frozenset())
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

        held = [(self.buttons[button], "off", "on") for button in sorted(newly_pressed)]
        for item, previous, value in (*destinations, *held, *changed):
            if profile.settings.getInputVisible(self.device_guid, InputType.StarCitizen, item.button):
                self._listener.button_state_change.emit(self._button_event(item, previous, value, True))
                return

    def _emit_inputs(self, activation, transitions, held_buttons):

        if not gremlin.shared_state.is_running or self._activation is not activation:
            return

        released = self._held_buttons - held_buttons
        pressed = held_buttons - self._held_buttons
        self._held_buttons = set(held_buttons)
        osc = None
        if (released or pressed or transitions) and gremlin.config.Configuration().startup_osc_enabled:
            from gremlin.ui.osc_device import OscInterface

            osc = OscInterface()
        for button in sorted(released | pressed):
            if self._activation is not activation:
                return
            is_pressed = button in pressed
            previous, value = ("off", "on") if is_pressed else ("on", "off")
            self._emit_button(activation, self.buttons[button], previous, value, is_pressed, osc)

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
        self.input_event.emit(event)
        if self._activation is not activation:
            return
        self._listener.joystick_event.emit(event)
        if osc is not None and self._activation is activation:
            osc.osc_message.emit(item.address, (float(pressed),))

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

    def _set_actions(self, channel, actions):
        with self._lock:
            if channel is not self._channel or self._actions == actions:
                return
            self._actions = actions
        self.actions_changed.emit()
        if channel is not None and self.status.startswith("Connected to Star Citizen"):
            self._set_connected_status()

    def _set_connected_status(self):
        detail = "telemetry and actions" if self._actions else "read-only telemetry"
        self._set_status(f"Connected to Star Citizen ({detail})")

    def _discover_actions(self, channel):
        import grpc

        from . import protocol

        discover = channel.unary_unary(
            protocol.SERVICE + "ListTriggerableActions",
            response_deserializer=protocol.ActionList.FromString,
        )
        try:
            reply = discover(b"", timeout=1)  # @IgnoreException
        except grpc.RpcError as error:
            if error.code() == grpc.StatusCode.UNIMPLEMENTED:
                self._set_actions(channel, {})
            else:
                syslog.debug("Star Citizen action discovery: %s", error.code().name)
        else:
            self._set_actions(channel, {item.action_name: item.holdable for item in reply.actions if item.action_name})

    def refresh_actions(self):
        """Request a new list of commands from the running game without blocking Qt."""
        with self._lock:
            channel = self._channel
            if channel is None or channel is self._action_refresh_channel or self._closed.is_set():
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

    def trigger(self, action_name, hold_ms=0):
        """Submit an advertised command without waiting on the input thread."""
        with self._lock:
            if (
                self._activation is None
                or self._channel is None
                or action_name not in self._actions
                or (hold_ms and not self._actions[action_name])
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
            result = command.future(request, timeout=1)
            self._commands.add(result)
            result.add_done_callback(self._command_done)
            return True

    def _command_done(self, future):
        import grpc

        with self._lock:
            self._commands.discard(future)
        try:
            result = future.result()  # @IgnoreException
            if result.status != 1:
                syslog.warning("Star Citizen action rejected: %s (%s)", result.message, result.status)
        except grpc.FutureCancelledError:
            pass
        except grpc.RpcError as error:
            syslog.warning("Star Citizen action RPC: %s", error.code().name)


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


def is_button_pressed(button):
    """Read a virtual button without starting the telemetry client."""
    client = StarCitizenClient.instance
    return client is not None and client.is_pressed(button)
