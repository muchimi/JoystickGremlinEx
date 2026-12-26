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


"""Load a user-selected telemetry handler and bind it to one plugin instance."""

import inspect
import logging
from copy import deepcopy
from pathlib import Path

from lxml import etree
from PySide6 import QtCore

from gremlin import input_devices, user_plugin
from gremlin.config import Configuration
from gremlin.telemetry import PluginTelemetrySource, TelemetryModule

log = logging.getLogger("system")
_TRUSTED = "trusted_telemetry_module_paths"


def _handler_type(module):
    cls = getattr(module, "telemetry_class", None)
    if cls is None:
        candidates = {
            value
            for value in vars(module).values()
            if isinstance(value, type) and value.__module__ == module.__name__ and issubclass(value, TelemetryModule) and value is not TelemetryModule
        }
        if len(candidates) != 1:
            raise TypeError("Define one TelemetryModule subclass or select it with telemetry_class.")
        cls = candidates.pop()
    if not isinstance(cls, type) or cls is TelemetryModule or not issubclass(cls, TelemetryModule):
        raise TypeError("telemetry_class must be a subclass of TelemetryModule.")
    return cls


class TelemetryModuleHost(QtCore.QObject):
    """Keep script callbacks isolated from profile editing and other activations."""

    changed = QtCore.Signal(object, object, object, object, object)
    TAG = "telemetry-module"

    def __init__(self, plugin, node):
        super().__init__()
        self.plugin = plugin
        self.node = deepcopy(node)
        self.path = node.get("file-name", "")
        self.handler = None
        self.error = ""
        self._activation = None
        self._subscriptions = {}
        self._decorators = []
        self._state_callbacks = []
        self._stamp = None
        self.changed.connect(self._deliver)

    def load(self, *, selected=False, data=None, extra_data=None):
        """Only a local selection can authorize importing a path from profile XML."""
        path = Path(self.path).expanduser().resolve()
        if path.suffix.lower() != ".py":
            raise ValueError("Choose a Python (.py) file.")
        config = Configuration()
        trusted = config._get_data(_TRUSTED, [])
        if not isinstance(trusted, list):
            trusted = []
        if not selected and str(path) not in trusted:
            raise ValueError("Select this Python file locally before running it.")
        if not path.is_file():
            raise FileNotFoundError(f"Telemetry module not found: {path}")

        with input_devices.collect_decorators() as registrations:
            module = user_plugin.load_plugin_module(str(path), instance_name=self.plugin.id)
            cls = _handler_type(module)
            # Support the original name-taking base constructor and no-argument subclasses.
            try:
                inspect.signature(cls).bind()
            except TypeError:
                handler = cls(path.stem)
            else:
                handler = cls()
            handler._plugin = self.plugin
            if not selected or len(self.node) or len(self.node.attrib) > 1:
                restore = handler.from_xml
                context = {"data": data, "extra_data": extra_data}
                params = inspect.signature(restore).parameters
                restore(deepcopy(self.node), **{k: v for k, v in context.items() if k in params})
            # The initial two-argument API receives the latest reading. Handlers
            # accepting a third argument can also inspect the prior reading.
            signature = inspect.signature(handler.telemetry_changed)
            params = signature.parameters.values()
            self._include_old = any(p.kind == p.VAR_POSITIONAL for p in params) or sum(
                p.kind in (p.POSITIONAL_ONLY, p.POSITIONAL_OR_KEYWORD) for p in params
            ) >= 3
            signature.bind(*([None] * (3 if self._include_old else 2)))
        if handler.button_inputs or handler.axis_inputs:
            self.plugin._register_module_inputs(handler)
        if selected and str(path) not in trusted:
            config._set_data(_TRUSTED, [*trusted, str(path)])
        self.path = str(path)
        self._stamp = path.stat().st_mtime_ns
        self.handler = handler
        self._decorators = registrations
        self.error = ""

    def serialize(self):
        if self.handler is None:
            return deepcopy(self.node)
        node = etree.Element(self.TAG)
        node.set("file-name", self.path)
        try:
            method = self.handler.to_xml
            # Also accept the original to_xml() hook returning an element.
            child = method(node) if inspect.signature(method).parameters else method()
            if child is not None and child is not node and child.getparent() is not node:
                node.append(child)
            node.set("file-name", self.path)
            self.node = deepcopy(node)
        except Exception:
            log.exception("Could not serialize telemetry module %s", self.path)
            return deepcopy(self.node)
        return node

    def register_runtime(self):
        """Install standard GEX decorators before CodeRunner collects input callbacks."""
        try:
            self.node = self.serialize()
            if self.handler is None or Path(self.path).stat().st_mtime_ns != self._stamp:
                self.load(data=self.plugin.profile)
        except Exception as error:
            self.error = str(error)
            self.handler = None
            self._decorators = []
            log.warning("Cannot activate telemetry module %s: %s", self.path, error)
            return
        for registry, callback, args in self._decorators:
            if getattr(type(self.handler), callback.__name__, None) is callback:
                callback = getattr(self.handler, callback.__name__)
            registry.add(callback, *args)
            if registry is input_devices.state_registry:
                self._state_callbacks.append(callback)

    def start(self):
        if self.handler is None or self._activation is not None:
            return
        self._activation = object()
        try:
            self.handler.profile_start()
            for source in self.plugin._telemetry_sources.values():
                self.attach(source)
        except Exception:
            log.exception("Could not start telemetry module %s", self.path)
            self.stop()

    def attach(self, source: PluginTelemetrySource):
        token = self._activation
        if token is None or source in self._subscriptions or source.closed:
            return

        def notify(command, old, new):
            # Qt queues worker-thread updates onto the host's thread.
            self.changed.emit(token, source, command, old, new)

        unsubscribe, readings = source.subscribe_with_snapshot(notify)
        self._subscriptions[source] = unsubscribe
        for command, args in readings:
            self._deliver(token, source, command, None, args)

    @QtCore.Slot(object, object, object, object, object)
    def _deliver(self, token, source, command, old, new):
        if token is not self._activation or source.closed or source not in self._subscriptions:
            return
        try:
            if self._include_old:
                self.handler.telemetry_changed(command, old, new)
            else:
                self.handler.telemetry_changed(command, new)
        except Exception:
            log.exception("Telemetry module %s failed on %s", self.path, command.path)

    def disconnect_sources(self):
        for unsubscribe in self._subscriptions.values():
            unsubscribe()
        self._subscriptions.clear()

    def stop(self):
        for callback in self._state_callbacks:
            input_devices.state_registry.remove(callback)
        self._state_callbacks.clear()
        if self._activation is None:
            return
        self._activation = None
        self.disconnect_sources()
        try:
            self.handler.profile_stop()
        except Exception:
            log.exception("Could not stop telemetry module %s", self.path)
