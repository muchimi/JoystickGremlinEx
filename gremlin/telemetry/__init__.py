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


"""In-process telemetry using OSC addresses and ordered arguments."""

import logging
import re
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from threading import Lock, RLock
from time import monotonic
from typing import TYPE_CHECKING, ClassVar

from lxml import etree
from PySide6 import QtCore

if TYPE_CHECKING:
    from gremlin.ui.user_plugin_management import AbstractPluginModule

_plugin_source_lock = RLock()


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


TelemetryArgs = tuple[bool | int | float | str, ...]
TelemetryChangeHandler = Callable[[TelemetryCommand, TelemetryArgs | None, TelemetryArgs | None], None]


@dataclass(frozen=True, slots=True)
class MsfsTelemetryPoint:
    """A profile-defined scalar SimVar published under /msfs/custom/."""

    name: str
    label: str
    simvar: str
    unit: str
    kind: str = "number"

    def __post_init__(self):
        if not re.fullmatch(r"[a-z0-9][a-z0-9_-]*(?:/[a-z0-9][a-z0-9_-]*)*", self.name):
            raise ValueError("Use lowercase letters, numbers, dashes or underscores in the OSC path.")
        if not self.label.strip() or not self.label.isprintable():
            raise ValueError("Enter a display name.")
        if not re.fullmatch(r"(?:L:)?[A-Za-z][A-Za-z0-9_ -]*(?::[A-Za-z0-9_ -]+)?", self.simvar):
            raise ValueError("Enter a SimVar name, optionally followed by an index such as :1.")
        if self.kind not in ("number", "boolean"):
            raise ValueError("Choose a number or a boolean.")
        if self.kind == "number" and (
            not re.fullmatch(r"[ -~]+", self.unit)
            or not self.unit.strip()
            or self.unit.casefold().startswith("string")
            or self.unit.casefold() in {"bool", "boolean"}
        ):
            raise ValueError("Enter a numeric SimVar unit, such as Knots, Percent, or Number.")
        if self.kind == "boolean" and self.unit != "Bool":
            raise ValueError("Boolean points use the Bool unit.")

    @property
    def path(self):
        return f"custom/{self.name}"

    @property
    def address(self):
        return f"/msfs/{self.path}"

    @property
    def command(self):
        unit = self.unit if self.kind == "number" else ""
        return TelemetryCommand(
            self.path,
            self.label,
            (TelemetryArgument(self.label, self.kind, unit),),
            description=f"SimVar {self.simvar}",
        )


class _TelemetryEvents(QtCore.QObject):
    message_received = QtCore.Signal(str, object)
    address_cleared = QtCore.Signal(str)
    settings_changed = QtCore.Signal()
    commands_changed = QtCore.Signal()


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
        self._handlers: dict[object, TelemetryChangeHandler] = {}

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

    def _subscribe(self, callback: TelemetryChangeHandler) -> Callable[[], None]:
        token = object()
        with self._lock:
            self._handlers[token] = callback

        def unsubscribe() -> None:
            with self._lock:
                self._handlers.pop(token, None)

        return unsubscribe

    def _remove(self, addresses):
        """Called with the channel locked."""
        return {address: self._messages.pop(address)[0] for address in addresses}

    def _update(self, messages, max_age, *, complete, force=False):
        now = monotonic()
        changed = []
        hub = TelemetryHub()
        with self._lock:
            disabled = hub.disabled_addresses()
            if disabled:
                messages = {address: args for address, args in messages.items() if address not in disabled}
            removed = self._remove(self._messages.keys() - messages.keys()) if complete else {}
            for address, args in messages.items():
                previous = self._messages.get(address)
                if force or previous is None or previous[0] != args or previous[1] <= now:
                    old = previous[0] if previous is not None and previous[1] > now else None
                    changed.append((address, old, args))
                self._messages[address] = (args, now + max_age)
            return removed, changed, tuple(self._handlers)

    def _notify(self, removed, changed, handlers):
        """Dispatch only after committing the entire frame and releasing the locks."""
        hub = TelemetryHub()
        for address in sorted(removed):
            self._notify_change(handlers, address, removed[address], None)
            self.address_cleared.emit(address)
            hub.events().address_cleared.emit(address)
        for address, old, args in changed:
            if hub.is_enabled(address):
                self._notify_change(handlers, address, old, args)
                self.message_received.emit(address, args)
                hub.events().message_received.emit(address, args)

    def _notify_change(self, handlers: tuple[object, ...], address: str, old: TelemetryArgs | None, new: TelemetryArgs | None) -> None:
        if not handlers:
            return
        command = TelemetryHub().command(address)
        if command is None:
            return
        for token in handlers:
            with self._lock:
                callback = self._handlers.get(token)
            if callback is not None:
                try:
                    callback(command, old, new)
                except Exception:
                    logging.getLogger("system").exception("Telemetry handler failed for %s", address)

    def _discard(self, addresses):
        with self._lock:
            removed = self._remove(self._messages.keys() & addresses)
            handlers = tuple(self._handlers)
        self._notify(removed, (), handlers)


class TelemetryHub:
    """Provides a shared channel for each game, independent of its transport."""

    _lock = Lock()
    _channels: ClassVar[dict[str, TelemetryChannel]] = {}
    _commands: ClassVar[dict[str, TelemetryCommand]] = {}
    _module_names: ClassVar[dict[str, str]] = {}
    _plugin_modules: ClassVar[dict[str, tuple[dict[str, TelemetryCommand], int]]] = {}
    _events = None
    _disabled = frozenset()
    _msfs_points = ()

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

    def register_change_handler(self, module: str, callback: TelemetryChangeHandler) -> Callable[[], None]:
        """Subscribe to (TelemetryCommand, old_args, new_args) and return an unsubscribe function.

        Arguments are tuples, or None for an unavailable reading. Runs synchronously
        on the thread publishing or clearing the data, including profile changes.
        """
        if not callable(callback):
            raise TypeError("A telemetry change handler must be callable")
        return self.channel(module)._subscribe(callback)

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
        points = tuple(getattr(profile.settings, "msfs_telemetry_points", ())) if profile is not None else ()
        if disabled:
            disabled = disabled.difference(profile.mapped_osc_telemetry_addresses(), overlay_addresses)
            profile.settings.disabled_telemetry = disabled
        with cls._lock:
            if cls._disabled == disabled and cls._msfs_points == points:
                return
            cls._disabled = disabled
            cls._msfs_points = points
            channels = tuple(cls._channels.values())
        for channel in channels:
            channel._discard(disabled)
        cls.events().settings_changed.emit()

    def msfs_points(self):
        with self._lock:
            return self._msfs_points

    def replace_commands(self, module, commands, *, remove=()):
        """Update profile-defined commands belonging to a registered source."""
        prefix = f"/{module}/"
        addresses = {prefix + command.path: command for command in commands}
        for address in addresses:
            _check_address(address)
        with self._lock:
            if module in self._plugin_modules:
                raise ValueError(f"Telemetry namespace belongs to a plugin: {prefix}")
            removed = {prefix + path for path in remove} - addresses.keys()
            changed = {address for address, command in addresses.items() if self._commands.get(address) != command}
            for address in removed:
                self._commands.pop(address, None)
            self._commands.update(addresses)
            channel = self._channels[module]
        channel._discard(removed | changed)
        if removed or changed:
            self.events().commands_changed.emit()

    def _register_plugin_module(self, module, commands, module_name):
        prefix = f"/{module}/"
        definitions = {}
        for command in commands:
            address = prefix + command.path
            _check_address(address)
            if address in definitions:
                raise ValueError(f"Duplicate telemetry point {address}")
            definitions[address] = command
        if not definitions:
            raise ValueError("A plugin telemetry source requires at least one point")
        module_name = module_name or module.replace("-", " ").title()

        with self._lock:
            registration = self._plugin_modules.get(module)
            if registration is not None:
                registered, count = registration
                if definitions != registered or self._module_names[module] != module_name:
                    raise ValueError(f"Conflicting telemetry definitions for {prefix}")
                self._plugin_modules[module] = (registered, count + 1)
                return
            if module in self._module_names or any(address.startswith(prefix) for address in self._commands):
                raise ValueError(f"Telemetry namespace already registered: {prefix}")
            self._plugin_modules[module] = (definitions, 1)
            self._module_names[module] = module_name
            self._commands.update(definitions)
        self.events().commands_changed.emit()

    def _release_plugin_module(self, module):
        with self._lock:
            definitions, count = self._plugin_modules[module]
            if count > 1:
                self._plugin_modules[module] = (definitions, count - 1)
                return
            del self._plugin_modules[module]
            del self._module_names[module]
            for address in definitions:
                del self._commands[address]
            channel = self._channels[module]
        channel._discard(definitions.keys())
        self.events().commands_changed.emit()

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
            if module in self._plugin_modules:
                raise ValueError(f"Telemetry namespace belongs to a plugin: /{module}/")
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
        self._publish({address: args}, complete=False)

    def publish_frame(self, messages, *, complete=True, force: bool = False):
        """Remove absent points in complete snapshots. Force also notifies unchanged readings."""
        frame = {self._address(path): tuple(args) for path, args in messages.items()}
        self._publish(frame, complete=complete, force=force)

    def _publish(self, frame, *, complete, force=False):
        self.channel._notify(*self.channel._update(frame, self._max_age, complete=complete, force=force))

    def clear(self):
        self.publish_frame({})


class PluginTelemetrySource(TelemetrySource):
    """A declared telemetry namespace whose registration follows a plugin instance."""

    def __init__(
        self,
        module: str,
        *,
        commands: Iterable[TelemetryCommand],
        module_name: str | None = None,
        max_age: float = 2.0,
        on_change: TelemetryChangeHandler | None = None,
    ) -> None:
        if on_change is not None and not callable(on_change):
            raise TypeError("A telemetry change handler must be callable")
        super().__init__(module, max_age=max_age)
        commands = tuple(commands)
        self._module = module
        self._paths = {command.path: self._address(command.path) for command in commands}
        self._closed = False
        self._addresses = frozenset(self._paths.values())
        self._subscriptions: set[Callable[[], None]] = set()
        with _plugin_source_lock:
            TelemetryHub()._register_plugin_module(module, commands, module_name)
            if on_change is not None:
                self.register_change_handler(on_change)

    @property
    def closed(self):
        return self._closed

    def register_change_handler(self, callback: TelemetryChangeHandler) -> Callable[[], None]:
        """Tie a hub subscription to this source's lifetime."""
        with _plugin_source_lock:
            if self._closed:
                raise RuntimeError("Telemetry source is closed")
            remove = TelemetryHub().register_change_handler(self._module, callback)
            self._subscriptions.add(remove)

        def unsubscribe() -> None:
            with _plugin_source_lock:
                self._subscriptions.discard(remove)
                remove()

        return unsubscribe

    def subscribe_with_snapshot(self, callback: TelemetryChangeHandler) -> tuple[Callable[[], None], list[tuple[TelemetryCommand, TelemetryArgs]]]:
        """Subscribe and capture live points before another plugin frame can be committed."""
        with _plugin_source_lock:
            unsubscribe = self.register_change_handler(callback)
            hub = TelemetryHub()
            readings = [
                (command, args)
                for address in self._paths.values()
                if (command := hub.command(address)) is not None and (args := self.channel.latest(address)) is not None
            ]
        return unsubscribe, readings

    def _publish(self, frame, *, complete, force=False):
        with _plugin_source_lock:
            if self._closed:
                return
            undeclared = frame.keys() - self._addresses
            if undeclared:
                raise ValueError(f"Undeclared plugin telemetry point {min(undeclared)!r}")
            updates = self.channel._update(frame, self._max_age, complete=complete, force=force)
        self.channel._notify(*updates)

    def close(self):
        """Release this registration and clear its telemetry when the final owner leaves."""
        with _plugin_source_lock:
            if not self._closed:
                self._closed = True
                for unsubscribe in self._subscriptions:
                    unsubscribe()
                self._subscriptions.clear()
                TelemetryHub()._release_plugin_module(self._module)


class TelemetryModule:
    """Optional Python handler hosted by one AbstractPluginModule instance."""

    # Stable module:<name> keys mapped to display labels. The owner saves the
    # action containers like ordinary plugin inputs, even if the script moves.
    button_inputs: ClassVar[dict[str, str]] = {}
    axis_inputs: ClassVar[dict[str, str]] = {}

    def __init__(self, name: str = "") -> None:
        self._name = name or type(self).__name__

    @property
    def name(self) -> str:
        return self._name

    @property
    def plugin(self) -> AbstractPluginModule:
        """The owner exposes its profile, input mappings, triggers and plugin-specific API."""
        return self._plugin

    @property
    def sources(self) -> tuple[PluginTelemetrySource, ...]:
        """The current publishers, including replacements after a schema refresh."""
        return tuple(self.plugin._telemetry_sources.values())

    def trigger_input(self, input_key: str) -> bool:
        """Pulse a mappable button registered on the owning plugin."""
        return self.plugin.triggerInputItem(input_key)

    def set_button(self, input_key: str, pressed: bool) -> bool:
        """Hold or release a mapped button."""
        return self.plugin.setButtonInputState(input_key, pressed)

    def set_axis(self, input_key: str, value: float) -> bool:
        """Send a normalized sample in [-1, 1] through the mapped actions."""
        return self.plugin.setAxisInputValue(input_key, value)

    def has_mapping(self, input_key: str) -> bool:
        """Whether the input has any action containers in this profile."""
        entry = self.plugin._inputs.get(input_key)
        return bool(entry and entry[0].hasContainers)

    def trigger_output(self, name: str) -> bool:
        """Execute a named plugin trigger, such as a configured game command."""
        return self.plugin.triggers[name].execute()

    def send_osc(self, address: str, value: float | str | bool, second_value: float | str | bool | None = None) -> None:
        """Send OSC through the configured GEX output client."""
        from gremlin.ui.osc_device import OscInterface

        OscInterface().send(address, value, second_value)

    def profile_start(self) -> None:
        """Called before the first available readings of each activation."""

    def profile_stop(self) -> None:
        """Called after disconnecting telemetry callbacks."""

    def telemetry_changed(self, command: TelemetryCommand, args: TelemetryArgs | None) -> None:
        """Receive initial and changed argument tuples, or None when a point clears."""

    def from_xml(self, node: etree._Element, data=None, extra_data=None) -> None:
        """Restore custom settings from the parent telemetry-module element."""

    def to_xml(self, parent_node: etree._Element) -> etree._Element | None:
        """Write custom settings to parent_node or return a child to append."""
