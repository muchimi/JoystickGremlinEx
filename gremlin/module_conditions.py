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


"""Registry for named condition callbacks exposed by GEX modules and plugins."""

import logging
from collections.abc import Callable
from dataclasses import dataclass
from threading import RLock
from uuid import UUID

syslog = logging.getLogger("system")
_registry_lock = RLock()


def _plugin_present():
    return True


@dataclass(frozen=True, slots=True)
class ModuleConditionInput:
    """One selectable reading. None means no sample is available."""

    label: str
    read: Callable[[], bool | int | float | None]
    numeric: bool = False


@dataclass(frozen=True, slots=True)
class ModuleConditionRegistration:
    """A predicate or a provider of individually testable inputs."""

    id: str  # unique ID of the module condition
    name: str  # name of the module condition
    callback: Callable[[], bool] | None
    description: str = ""  # optional description of the module condition
    shared: bool = False
    inputs: Callable[[], dict[str, ModuleConditionInput]] | None = None


class ModuleConditionRegistry:
    """Store registrations for the application, a profile, or a plugin instance."""

    def __init__(self):
        self._entries = {}
        self._shared_entries = {}

    def register_presence(self, condition_id: str, name: str, description: str = ""):
        """Register a presence condition shared by instances of a plugin."""
        return self._register(condition_id, name, _plugin_present, description, shared=True)

    def register(self, condition_id: str, name: str, callback: Callable[[], bool], description: str = ""):
        """Register a unique GUID and return its registration."""
        return self._register(condition_id, name, callback, description)

    def register_inputs(self, condition_id, name, inputs, description=""):
        """Resolve the current catalog on demand so schema changes are visible."""
        return self._register(condition_id, name, None, description, inputs=inputs)

    def _register(self, condition_id, name, callback, description, *, shared=False, inputs=None):
        if not isinstance(condition_id, str):
            raise TypeError("A module condition ID must be a GUID string")
        if not name or not name.strip():
            raise ValueError("A module condition requires a name")
        if not callable(inputs if inputs is not None else callback):
            raise TypeError("A module condition requires a callable")
        entry = ModuleConditionRegistration(str(UUID(condition_id)), name, callback, description or "", shared, inputs)
        self.add_entries((entry,))
        return entry

    def add_entries(self, entries):
        """Publish a group of registrations atomically."""
        additions = {}
        with _registry_lock:
            for entry in entries:
                existing = self._entries.get(entry.id)
                shared = entry.shared and existing == entry
                if entry.id in additions or (existing is not None and not shared) or (
                    self is not module_conditions and module_conditions.get(entry.id)
                ):
                    raise ValueError(f"Duplicate module condition ID: {entry.id}")
                additions[entry.id] = entry
            for condition_id, entry in additions.items():
                self._entries.setdefault(condition_id, entry)
                if entry.shared:
                    self._shared_entries.setdefault(condition_id, []).append(entry)

    def unregister(self, condition_id: str):
        """Remove a registration by GUID and return it if present."""
        with _registry_lock:
            key = str(UUID(condition_id))
            self._shared_entries.pop(key, None)
            return self._entries.pop(key, None)

    def discard(self, entry):
        """Remove a registration only if it is still the one supplied."""
        with _registry_lock:
            if entry.shared:
                owners = self._shared_entries.get(entry.id, ())
                for index, owner in enumerate(owners):
                    if owner is entry:
                        del owners[index]
                        if owners:
                            self._entries[entry.id] = owners[0]
                        else:
                            del self._shared_entries[entry.id]
                            del self._entries[entry.id]
                        break
            elif self._entries.get(entry.id) is entry:
                del self._entries[entry.id]

    def get(self, condition_id):
        with _registry_lock:
            return self._entries.get(condition_id)

    def entries(self):
        with _registry_lock:
            return tuple(self._entries.values())

    def clear(self):
        with _registry_lock:
            self._entries.clear()
            self._shared_entries.clear()


# Application-wide registrations outlive any one profile or plugin instance.
module_conditions = ModuleConditionRegistry()


def get_module_condition(condition_id, profile=None):
    """Resolve a canonical GUID for the current evaluation's profile."""
    entry = module_conditions.get(condition_id)
    if entry is None and profile is not None:
        entry = profile.module_conditions.get(condition_id)
    return entry


def available_module_conditions(profile=None):
    """Return a snapshot of registrations visible in the profile editor."""
    with _registry_lock:
        entries = module_conditions.entries()
        if profile is not None:
            entries += profile.module_conditions.entries()
    return sorted(entries, key=lambda entry: (entry.name.casefold(), entry.id))


def evaluate_module_condition(condition_id, profile=None) -> bool:
    """Evaluate a simple boolean registration."""
    entry = get_module_condition(condition_id, profile)
    if entry is None or entry.callback is None:
        return False
    try:
        return bool(entry.callback())
    except Exception:
        syslog.exception("Module condition %s (%s) failed", entry.name, entry.id)
        return False
