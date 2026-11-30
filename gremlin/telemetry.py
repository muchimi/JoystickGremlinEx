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


"""In-process game telemetry using OSC addresses and ordered arguments."""

from dataclasses import dataclass
from threading import Lock
from time import monotonic

from PySide6 import QtCore


@dataclass(frozen=True, slots=True)
class TelemetryArgument:
    name: str
    kind: str
    unit: str = ""


@dataclass(frozen=True, slots=True)
class TelemetryCommand:
    path: str
    label: str
    arguments: tuple[TelemetryArgument, ...]
    repeated_argument: bool = False
    description: str = ""


class _TelemetryEvents(QtCore.QObject):
    message_received = QtCore.Signal(str, object)
    address_cleared = QtCore.Signal(str)
    settings_changed = QtCore.Signal()


def _check_address(address):
    if (
        not isinstance(address, str)
        or not address.startswith("/")
        or any(not segment for segment in address[1:].split("/"))
        or any(char.isspace() or char in "#*,?[]{}" for char in address)
    ):
        raise ValueError(f"Invalid OSC telemetry address {address!r}")


class TelemetryChannel(QtCore.QObject):
    """One game's messages. Qt slots can subscribe to (address, args) updates."""

    message_received = QtCore.Signal(str, object)
    address_cleared = QtCore.Signal(str)
    requested = QtCore.Signal()

    def __init__(self):
        super().__init__()
        self._lock = Lock()
        self._messages = {}

    def latest(self, address):
        """Return the OSC argument tuple, or None if the reading is unavailable."""
        if not TelemetryHub().is_enabled(address):
            return None
        with self._lock:
            reading = self._messages.get(address)
            if reading is not None:
                args, expires_at = reading
                if monotonic() < expires_at:
                    return args
        return None

    def _publish(self, messages, max_age, *, complete):
        now = monotonic()
        changed = []
        hub = TelemetryHub()
        with self._lock:
            disabled = hub.disabled_addresses()
            if disabled:
                messages = {address: args for address, args in messages.items() if address not in disabled}
            removed = self._messages.keys() - messages.keys() if complete else ()
            for address in removed:
                del self._messages[address]
            for address, args in messages.items():
                previous = self._messages.get(address)
                if previous is None or previous[0] != args or previous[1] <= now:
                    changed.append((address, args))
                self._messages[address] = (args, now + max_age)
        for address in sorted(removed):
            self.address_cleared.emit(address)
            TelemetryHub.events().address_cleared.emit(address)
        for address, args in changed:
            if hub.is_enabled(address):
                self.message_received.emit(address, args)
                hub.events().message_received.emit(address, args)

    def _discard_disabled(self, addresses):
        with self._lock:
            removed = self._messages.keys() & addresses
            for address in removed:
                del self._messages[address]
        for address in sorted(removed):
            self.address_cleared.emit(address)
            TelemetryHub.events().address_cleared.emit(address)


class TelemetryHub:
    """Provides a shared channel for each game, independent of its transport."""

    _lock = Lock()
    _channels = {}
    _commands = {}
    _module_names = {}
    _events = None
    _disabled = frozenset()

    @classmethod
    def events(cls):
        with cls._lock:
            if cls._events is None:
                cls._events = _TelemetryEvents()
            return cls._events

    def channel(self, game):
        if not isinstance(game, str) or "/" in game:
            raise ValueError("A telemetry game must be a single OSC address segment")
        _check_address(f"/{game}")
        with self._lock:
            if game not in self._channels:
                self._channels[game] = TelemetryChannel()
            return self._channels[game]

    def latest(self, address):
        """Read a full OSC address such as /msfs/airspeed/indicated-kt."""
        _check_address(address)
        game, _, _ = address[1:].partition("/")
        with self._lock:
            channel = self._channels.get(game) if address not in self._disabled else None
        return channel.latest(address) if channel is not None else None

    def disabled_addresses(self):
        with self._lock:
            return self._disabled

    def is_enabled(self, address):
        return address not in self.disabled_addresses()

    @classmethod
    def apply_profile(cls, profile, *, overlay_addresses=()):
        disabled = profile.settings.disabled_telemetry if profile is not None else frozenset()
        if disabled:
            disabled = disabled.difference(profile.mapped_osc_telemetry_addresses(), overlay_addresses)
            profile.settings.disabled_telemetry = disabled
        with cls._lock:
            if cls._disabled == disabled:
                return
            cls._disabled = disabled
            channels = tuple(cls._channels.values())
        for channel in channels:
            channel._discard_disabled(disabled)
        cls.events().settings_changed.emit()

    def modules(self):
        """Return the names of modules with registered telemetry commands."""
        with self._lock:
            return dict(sorted(self._module_names.items(), key=lambda entry: entry[1].casefold()))

    def commands(self, module=None):
        """Return a snapshot of the registered OSC addresses and argument definitions."""
        prefix = f"/{module}/" if module else "/"
        with self._lock:
            return {address: command for address, command in sorted(self._commands.items()) if address.startswith(prefix)}

    def command(self, address):
        with self._lock:
            return self._commands.get(address)

    def register_command(self, address, command, module_name=None):
        _check_address(address)
        module, _, path = address[1:].partition("/")
        if not path or command.path != path:
            raise ValueError(f"Telemetry command {address} must use its module prefix and declared path")
        with self._lock:
            existing = self._commands.get(address)
            if existing is not None and existing != command:
                raise ValueError(f"Conflicting telemetry definitions for {address}")
            self._commands[address] = command
            if module_name:
                self._module_names[module] = module_name
            else:
                self._module_names.setdefault(module, module.replace("-", " ").title())


class TelemetrySource:
    """Base class for game adapters that publish read-only OSC messages."""

    def __init__(self, game, *, commands=(), module_name=None, max_age=2.0):
        hub = TelemetryHub()
        self.channel = hub.channel(game)
        self._prefix = f"/{game}/"
        self._max_age = max_age
        self._paths = {}
        self._selection = (None, frozenset())
        for command in commands:
            address = self._address(command.path)
            hub.register_command(address, command, module_name)
            self._paths[command.path] = address

    def enabled_paths(self):
        """Return the declared points the active profile wants from this source."""
        disabled = TelemetryHub().disabled_addresses()
        previous, enabled = self._selection
        if disabled is not previous:
            enabled = frozenset(path for path, address in self._paths.items() if address not in disabled)
            self._selection = disabled, enabled
        return enabled

    def _address(self, path):
        address = self._prefix + path
        _check_address(address)
        return address

    def send_message(self, address, *args):
        """Publish one OSC address with ordered arguments."""
        _check_address(address)
        if not address.startswith(self._prefix):
            raise ValueError(f"Telemetry address must start with {self._prefix}")
        self.channel._publish({address: args}, self._max_age, complete=False)

    def publish_frame(self, messages):
        """Publish a complete snapshot, removing addresses absent from the frame."""
        frame = {self._address(path): tuple(args) for path, args in messages.items()}
        self.channel._publish(frame, self._max_age, complete=True)

    def clear(self):
        self.publish_frame({})
