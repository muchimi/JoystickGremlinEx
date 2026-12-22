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

"""Evaluate the AFCS DAG and write vJoy. Live meters share the last pass."""

from __future__ import annotations

import logging
import threading
import time
from typing import Any

from lxml import etree as ElementTree
from PySide6 import QtCore, QtWidgets

import gremlin.curve_handler
import gremlin.event_handler
import gremlin.joystick_handling
import gremlin.remote
import gremlin.shared_state
import gremlin.types
import gremlin.util
from gremlin.input_types import InputType
from gremlin.ui.obs_overlay.bindings import binding_is_configured
from gremlin.util import clamp

from .model import AfcsDocument, when_is_active
from .ops import (
    LagLeadState,
    OverrideState,
    apply_deadzone,
    apply_input_display_range,
    apply_limiter,
    limiter_gain,
    merge_values,
    normalize_limiter_range,
    normalize_limiter_shape,
)

syslog = logging.getLogger("system")

_LAG_SETTLE_SEC = 0.01
_GUID_STRIP = str.maketrans("", "", "{}-")


def _guid_key(value) -> str:
    text = gremlin.util.normalize_guid(value) if value else ""
    if text:
        return str(text).translate(_GUID_STRIP).casefold()
    return str(value or "").translate(_GUID_STRIP).casefold()


class AfcsBus:
    """Named axis values and cached framework events. No device polling."""

    def __init__(self):
        self._values: dict[str, float] = {}
        self._axes: dict[tuple[str, int], float] = {}
        self._buttons: dict[tuple[str, int], bool] = {}
        self._hats: dict[tuple[str, int], tuple] = {}
        self._states: dict[str, bool] = {}
        self._keys: dict[str, bool] = {}
        self._lock = threading.Lock()

    def set(self, name: str, value: float) -> None:
        key = str(name or "").strip()
        if not key:
            return
        with self._lock:
            self._values[key] = clamp(float(value))

    def get(self, name: str) -> float | None:
        key = str(name or "").strip()
        if not key:
            return None
        with self._lock:
            if key not in self._values:
                return None
            return self._values[key]

    def set_axis(self, guid, axis_id: int, value: float) -> None:
        key = (_guid_key(guid), int(axis_id or 0))
        if not key[0] or key[1] <= 0:
            return
        with self._lock:
            self._axes[key] = clamp(float(value))

    def get_axis(self, guid, axis_id: int) -> float | None:
        key = (_guid_key(guid), int(axis_id or 0))
        if not key[0] or key[1] <= 0:
            return None
        with self._lock:
            if key not in self._axes:
                return None
            return self._axes[key]

    def set_button(self, guid, button_id: int, pressed: bool) -> None:
        key = (_guid_key(guid), int(button_id or 0))
        if not key[0] or key[1] <= 0:
            return
        with self._lock:
            self._buttons[key] = bool(pressed)

    def get_button(self, guid, button_id: int) -> bool | None:
        key = (_guid_key(guid), int(button_id or 0))
        if not key[0] or key[1] <= 0:
            return None
        with self._lock:
            if key not in self._buttons:
                return None
            return self._buttons[key]

    def set_hat(self, guid, hat_id: int, direction) -> None:
        key = (_guid_key(guid), int(hat_id or 0))
        if not key[0] or key[1] <= 0:
            return
        with self._lock:
            self._hats[key] = tuple(direction or (0, 0))

    def get_hat(self, guid, hat_id: int) -> tuple | None:
        key = (_guid_key(guid), int(hat_id or 0))
        if not key[0] or key[1] <= 0:
            return None
        with self._lock:
            if key not in self._hats:
                return None
            return self._hats[key]

    def set_state(self, name: str, value: bool) -> None:
        key = str(name or "").strip()
        if not key:
            return
        with self._lock:
            self._states[key.casefold()] = bool(value)

    def get_state(self, name: str) -> bool | None:
        key = str(name or "").strip()
        if not key:
            return None
        with self._lock:
            folded = key.casefold()
            if folded not in self._states:
                return None
            return self._states[folded]

    def set_key(self, identifier, pressed: bool) -> None:
        key = str(identifier or "").strip()
        if not key:
            return
        with self._lock:
            self._keys[key] = bool(pressed)

    def get_key(self, identifier) -> bool | None:
        key = str(identifier or "").strip()
        if not key:
            return None
        with self._lock:
            if key not in self._keys:
                return None
            return self._keys[key]

    def clear(self) -> None:
        with self._lock:
            self._values.clear()
            self._axes.clear()
            self._buttons.clear()
            self._hats.clear()
            self._states.clear()
            self._keys.clear()


def curve_from_xml(xml: str) -> gremlin.curve_handler.AxisCurveData:
    data = gremlin.curve_handler.AxisCurveData()
    text = str(xml or "").strip()
    if not text:
        data.curve_update()
        return data
    try:
        node = ElementTree.fromstring(text)
        data._parse_xml(node)
    except Exception as err:
        syslog.warning(f"AFCS: curve parse failed: {err}")
    data.curve_update()
    return data


def curve_to_xml(data: gremlin.curve_handler.AxisCurveData) -> str:
    try:
        node = data._generate_xml()
        return ElementTree.tostring(node, encoding="unicode")
    except Exception:
        return ""


def _incoming(mode: dict[str, Any]) -> dict[str, dict[str, str]]:
    mapping: dict[str, dict[str, str]] = {}
    for conn in mode.get("connections") or []:
        mapping.setdefault(conn["to"], {})[conn["to_port"]] = conn["from"]
    return mapping


def _node_map(mode: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {node["id"]: node for node in mode.get("nodes") or []}


def _enrollment_axis(source_name: str, enrollments) -> tuple[str, int]:
    if not source_name:
        return "", 0
    for entry in enrollments or []:
        if str(entry.get("name") or "") != source_name:
            continue
        guid = str(entry.get("device_guid") or "")
        try:
            axis_id = int(entry.get("axis_id") or 0)
        except (TypeError, ValueError):
            axis_id = 0
        return guid, axis_id
    return "", 0


def _input_display_names(props: dict[str, Any], enrollments=None) -> tuple:
    names = [props.get("source_name"), props.get("device_name")]
    source_name = str(props.get("source_name") or "").strip()
    guid = str(props.get("device_guid") or "")
    try:
        axis_id = int(props.get("axis_id") or 0)
    except (TypeError, ValueError):
        axis_id = 0
    for entry in enrollments or []:
        if str(entry.get("name") or "") != source_name:
            continue
        names.append(entry.get("name"))
        names.append(entry.get("device_name"))
        guid = guid or str(entry.get("device_guid") or "")
        if not axis_id:
            try:
                axis_id = int(entry.get("axis_id") or 0)
            except (TypeError, ValueError):
                axis_id = 0
        break
    if axis_id:
        try:
            names.append(gremlin.joystick_handling.get_axis_name(axis_id))
        except Exception:
            pass
    return tuple(names)


def _read_input(node: dict[str, Any], bus: AfcsBus, enrollments=None) -> float:
    props = node.get("props") or {}
    source_name = str(props.get("source_name") or "").strip()
    value = bus.get(source_name) if source_name else None
    if value is None:
        guid = str(props.get("device_guid") or "")
        try:
            axis_id = int(props.get("axis_id") or 0)
        except (TypeError, ValueError):
            axis_id = 0
        if (not guid or not axis_id) and source_name:
            enrolled_guid, enrolled_axis = _enrollment_axis(source_name, enrollments)
            guid = guid or enrolled_guid
            axis_id = axis_id or enrolled_axis
        cached = bus.get_axis(guid, axis_id)
        value = 0.0 if cached is None else cached
    return apply_input_display_range(value, props, _input_display_names(props, enrollments))


def _write_output(vjoy_id, axis_id: int, value: float, is_local: bool = True,
                  is_remote: bool = False, client_list: list | None = None) -> None:
    key = gremlin.joystick_handling.parse_virtual_device_key(vjoy_id)
    aid, current = int(axis_id), float(value)
    if gremlin.joystick_handling.is_loopback_output(key):
        is_local, is_remote = True, False
    if is_local:
        if not gremlin.shared_state.is_running:
            return
        try:
            # The AFCS worker calls set_axis. T131 marshals SetAxis onto the
            # UI thread, and vJoy holds output_lock for that wait.
            gremlin.joystick_handling.set_axis(key, aid, current)
        except Exception as error:
            syslog.debug("AFCS: virtual output write failed %s:%s: %s", key, aid, error)
    if is_remote and (isinstance(key, str) or isinstance(key, int) and key > 0):
        try:
            gremlin.remote.remote_client.send_axis(key, aid, current, client_list=client_list)
        except Exception as error:
            syslog.debug("AFCS: remote output write failed %s:%s: %s", key, aid, error)


def _flush_outputs(pending: list[tuple]) -> None:
    """Write changed AFCS axes through the same set_axis path as Map to vJoy."""
    for item in pending:
        _write_output(*item)


def _cached_toggle_active(binding: dict[str, Any] | None, bus: AfcsBus) -> bool:
    """Resolve a mode binding from cached events or GEX state, never a device poll."""
    if not binding_is_configured(binding):
        return False
    binding = binding or {}
    kind = str(binding.get("input_type") or "button").casefold()
    source = str(binding.get("source") or "physical").casefold()
    invert = bool(binding.get("invert"))
    value = False
    if source in ("state",) or kind == "state":
        cached = bus.get_state(binding.get("state_name") or binding.get("state_id") or "")
        if cached is None:
            try:
                from gremlin.ui.obs_overlay.bindings import resolve_overlay_state

                state = resolve_overlay_state(binding)
                value = bool(state.value) if state is not None else False
            except Exception:
                value = False
        else:
            value = cached
    elif source == "mode" or kind == "mode":
        name = str(binding.get("mode_name") or "")
        current = str(getattr(gremlin.shared_state, "runtime_mode", None) or gremlin.shared_state.edit_mode or "")
        value = bool(name) and current == name
    elif source in ("keyboard", "keyboard/mouse", "mouse") or kind == "keyboard":
        keys = binding.get("keys") or []
        value = any(bool(bus.get_key(key)) for key in keys)
    elif kind == "axis":
        cached = bus.get_axis(binding.get("device_guid"), int(binding.get("input_id") or 0))
        value = cached is not None and float(cached) >= 0.5
        invert = False if not invert else invert
        if invert:
            value = float(cached or 0.0) <= -0.5
            invert = False
    elif kind == "hat":
        direction = bus.get_hat(binding.get("device_guid"), int(binding.get("input_id") or 0)) or (0, 0)
        value = direction != (0, 0)
    else:
        cached = bus.get_button(binding.get("device_guid"), int(binding.get("input_id") or 0))
        value = bool(cached)
    return (not value) if invert else bool(value)


def resolve_active_mode(document: AfcsDocument, bus: AfcsBus | None = None) -> dict[str, Any] | None:
    modes = document.modes()
    if not modes:
        return None
    cache = bus if bus is not None else AfcsBus()
    matched = []
    unbound = []
    for mode in modes:
        binding = mode.get("activation")
        if binding_is_configured(binding):
            if _cached_toggle_active(binding, cache):
                matched.append(mode)
        else:
            unbound.append(mode)
    if matched:
        return matched[0]
    if unbound:
        return unbound[0]
    return None


class AfcsRuntime:
    def __init__(self, document: AfcsDocument, bus: AfcsBus):
        self.document = document
        self.bus = bus
        self.last_values: dict[str, float] = {}
        self.last_gains: dict[str, float] = {}
        self.last_mode_id: str | None = None
        self._curves: dict[str, gremlin.curve_handler.AxisCurveData] = {}
        self._timer = None
        self._write = False
        self.output_configs: list = []
        self._dyn_state: dict[str, Any] = {}
        self._eval_time: float | None = None
        self._eval_lock = threading.RLock()
        self._write_lock = threading.Lock()
        self._hooked = False
        self._worker_thread: threading.Thread | None = None
        self._worker_wake = threading.Event()
        self._worker_stop = threading.Event()
        self._pending_writes: list[tuple] = []
        self._write_pending = False
        self._zero_pending = False
        self._last_outputs: dict[tuple, float] = {}
        self._listen_axes: set[tuple[str, int]] = set()
        self._listen_buttons: set[tuple[str, int]] = set()
        self._listen_hats: set[tuple[str, int]] = set()
        self._output_axes: set[tuple[str, int]] = set()
        self._zero_routing: tuple[bool, bool, list | None] | None = None
        self._outputs_armed = False
        self._arm_token = 0
        self._zero_token = 0

    def _output_routing(self, use_runtime_state: bool = True) -> tuple[bool, bool, list | None]:
        configs = self.output_configs or []
        if not configs:
            return True, False, None
        is_local = False
        is_remote = False
        clients: list = []
        saw_custom = False
        for cfg in configs:
            if not getattr(cfg, "isCustom", False):
                is_local = True
                continue
            saw_custom = True
            if use_runtime_state:
                loc, rem = cfg.state
            else:
                loc, rem = bool(cfg.local), bool(cfg.remote)
            is_local = is_local or loc
            is_remote = is_remote or rem
            if rem:
                clients.extend(cfg.getClientList() or [])
        if not saw_custom:
            return True, False, None
        if 0 in clients:
            client_list = [0]
        else:
            client_list = list(dict.fromkeys(clients)) or None
        return is_local, is_remote, client_list

    def reset(self, zero_outputs: bool = True) -> None:
        self.bus.clear()
        self.last_values = {}
        self.last_gains = {}
        self.last_mode_id = None
        self._dyn_state = {}
        self._eval_time = None
        self._last_outputs = {}
        if zero_outputs:
            self._request_zero_outputs(self._output_routing(use_runtime_state=False))

    def writing(self) -> bool:
        return bool(self._write and gremlin.shared_state.is_running)

    def start(self, write_outputs: bool = True) -> None:
        self.reset(zero_outputs=False)
        if write_outputs:
            self._zero_pending = False
            self._zero_token += 1
        self._write = write_outputs
        self._outputs_armed = False
        self._arm_token += 1
        self._rebuild_listen_index()
        self._bind_runtime()
        self._ensure_worker()
        # Evaluate from the event cache only. The first vJoy write waits until
        # the UI thread has left profile start.
        self.evaluate(write_outputs=False)
        if write_outputs:
            self._schedule_output_arm()
        else:
            self._write_pending = True
            self._worker_wake.set()

    def halt(self) -> None:
        """Stop runtime writes without acquiring or writing vJoy."""
        self._write = False
        self._outputs_armed = False
        self._arm_token += 1
        self._zero_token += 1
        self._write_pending = False
        self._zero_pending = False
        self._unbind_runtime()
        self._worker_wake.set()

    def stop(self) -> None:
        # Profile stop already resets and releases vJoy. A later AFCS write
        # would re-acquire the device after that teardown and can hang the UI.
        self.halt()
        self.bus.clear()
        self.last_values = {}
        self.last_gains = {}
        self.last_mode_id = None
        self._dyn_state = {}
        self._eval_time = None
        self._last_outputs = {}

    def start_preview(self) -> None:
        if gremlin.shared_state.is_running:
            return
        self.start(write_outputs=False)

    def pause_preview(self) -> None:
        if gremlin.shared_state.is_running:
            return
        self.halt()

    def on_input_changed(self) -> None:
        if self.writing() and not self._outputs_armed:
            return
        if not self.writing() and not self._hooked:
            return
        self._write_pending = True
        self._ensure_worker()
        self._worker_wake.set()

    def write_from_input(self) -> None:
        with self._write_lock:
            if not self._write or not self._outputs_armed or not gremlin.shared_state.is_running:
                return
            self.evaluate(write_outputs=True)

    def _schedule_output_arm(self) -> None:
        token = self._arm_token
        app = QtWidgets.QApplication.instance()
        if app is None or QtCore.QCoreApplication.closingDown() or not gremlin.util.is_ui_thread():
            self._arm_outputs(token)
            return
        QtCore.QTimer.singleShot(0, lambda: self._arm_outputs(token))

    def _arm_outputs(self, token: int) -> None:
        if token != self._arm_token or not self._write:
            return
        self._outputs_armed = True
        self.on_input_changed()

    def _schedule_zero_outputs(self, routing: tuple[bool, bool, list | None]) -> None:
        app = QtWidgets.QApplication.instance()
        if app is None or QtCore.QCoreApplication.closingDown() or not gremlin.util.is_ui_thread():
            self._request_zero_outputs(routing)
            return
        token = self._zero_token + 1
        self._zero_token = token
        QtCore.QTimer.singleShot(0, lambda: self._arm_zero_outputs(token, routing))

    def _arm_zero_outputs(self, token: int, routing: tuple[bool, bool, list | None]) -> None:
        if token != self._zero_token or self._write:
            return
        self._request_zero_outputs(routing)

    def _request_zero_outputs(self, routing: tuple[bool, bool, list | None]) -> None:
        self._zero_routing = routing
        self._zero_pending = True
        self._ensure_worker()
        self._worker_wake.set()

    def _zero_outputs(self, routing: tuple[bool, bool, list | None] | None = None) -> None:
        is_local, is_remote, client_list = routing if routing is not None else self._output_routing(use_runtime_state=False)
        for mode in self.document.modes():
            for node in mode.get("nodes") or []:
                if node.get("kind") != "output":
                    continue
                props = node.get("props") or {}
                try:
                    _write_output(
                        props.get("vjoy_id") or 1,
                        int(props.get("axis_id") or 1),
                        0.0,
                        is_local=is_local,
                        is_remote=is_remote,
                        client_list=client_list,
                    )
                except Exception:
                    pass

    def tick(self) -> None:
        self.on_input_changed()

    def evaluate(self, write_outputs: bool = False) -> dict[str, float]:
        if write_outputs and gremlin.util.is_ui_thread():
            self.on_input_changed()
            write_outputs = False
        pending: list[tuple] = []
        try:
            with self._eval_lock:
                self._pending_writes = []
                values = self._evaluate(write_outputs)
                pending = list(self._pending_writes)
                self._pending_writes = []
        except Exception as err:
            syslog.warning(f"AFCS: evaluate failed: {err}")
            return self.last_values
        if write_outputs:
            changed = []
            for item in pending:
                key = (item[0], int(item[1]))
                value = float(item[2])
                last = self._last_outputs.get(key)
                if last is not None and abs(last - value) <= 1e-5:
                    continue
                self._last_outputs[key] = value
                changed.append(item)
            _flush_outputs(changed)
        return values

    def snapshot_values(self) -> dict[str, float]:
        with self._eval_lock:
            return dict(self.last_values)

    def snapshot_gains(self) -> dict[str, float]:
        with self._eval_lock:
            return dict(self.last_gains)

    def _evaluate(self, write_outputs: bool = False) -> dict[str, float]:
        if write_outputs:
            mode = resolve_active_mode(self.document, self.bus)
        else:
            mode = self.document.active_mode() or resolve_active_mode(self.document, self.bus)
        self.last_mode_id = mode["id"] if mode else None
        if mode is None:
            self.last_values = {}
            self.last_gains = {}
            return self.last_values
        now = time.monotonic()
        dt = 0.05 if self._eval_time is None else min(0.25, max(0.001, now - self._eval_time))
        self._eval_time = now
        nodes = _node_map(mode)
        incoming = _incoming(mode)
        values: dict[str, float] = {}
        visiting: set[str] = set()
        routing = self._output_routing() if write_outputs else (True, False, None)
        gains: dict[str, float] = {}
        enrollments = self.document.enrollments()

        def value_of(node_id: str) -> float:
            if node_id in values:
                return values[node_id]
            if node_id in visiting:
                return 0.0
            node = nodes.get(node_id)
            if node is None:
                return 0.0
            visiting.add(node_id)
            kind = node.get("kind")
            props = node.get("props") or {}
            ports = incoming.get(node_id) or {}
            if not when_is_active(props):
                if kind in ("override", "laglead"):
                    self._dyn_state.pop(node_id, None)
                if kind == "limiter":
                    gains[node_id] = 1.0
                if "A" in ports:
                    value = value_of(ports["A"])
                elif "in" in ports:
                    value = value_of(ports["in"])
                elif "in_a" in ports:
                    value = value_of(ports["in_a"])
                else:
                    value = 0.0
                visiting.discard(node_id)
                values[node_id] = value
                return value
            if kind == "input":
                value = _read_input(node, self.bus, enrollments)
            elif kind == "merge":
                a = value_of(ports["in_a"]) if "in_a" in ports else 0.0
                b = value_of(ports["in_b"]) if "in_b" in ports else 0.0
                value = merge_values(props.get("operation"), a, b)
            elif kind == "curve":
                src = value_of(ports["in"]) if "in" in ports else 0.0
                xml = str(props.get("curve_xml") or "")
                curve = self._curves.get(xml)
                if curve is None:
                    curve = curve_from_xml(xml)
                    self._curves[xml] = curve
                value = clamp(float(curve.curve_value(src)))
            elif kind == "limiter":
                src = value_of(ports["in"]) if "in" in ports else 0.0
                limit = value_of(ports["limit"]) if "limit" in ports else 1.0
                range_mode = normalize_limiter_range(props.get("range_mode") if props.get("range_mode") is not None else props.get("centered"))
                shape = normalize_limiter_shape(props.get("shape"))
                gain = limiter_gain(limit, range_mode)
                gains[node_id] = gain
                xml = str(props.get("curve_xml") or "")
                curve = self._curves.get(xml)
                if curve is None:
                    curve = curve_from_xml(xml)
                    self._curves[xml] = curve
                value = apply_limiter(float(curve.curve_value(src)), limit, range_mode, shape)
            elif kind == "deadzone":
                src = value_of(ports["in"]) if "in" in ports else 0.0
                try:
                    center = float(props.get("center") if props.get("center") is not None else 0.05)
                except (TypeError, ValueError):
                    center = 0.05
                try:
                    outer = float(props.get("outer") or 0.0)
                except (TypeError, ValueError):
                    outer = 0.0
                value = apply_deadzone(src, center, outer)
            elif kind == "override":
                axis_a = value_of(ports["A"]) if "A" in ports else value_of(ports["in"]) if "in" in ports else 0.0
                axis_b = value_of(ports["B"]) if "B" in ports else value_of(ports["override"]) if "override" in ports else 0.0
                try:
                    touch = float(props.get("threshold") if props.get("threshold") is not None else 0.01)
                except (TypeError, ValueError):
                    touch = 0.01
                state = self._dyn_state.get(node_id)
                if not isinstance(state, OverrideState):
                    state = OverrideState()
                    self._dyn_state[node_id] = state
                value = state.process(axis_a, axis_b, touch)
            elif kind == "laglead":
                src = value_of(ports["in"]) if "in" in ports else 0.0
                try:
                    lag_ms = float(props.get("lag_ms") if props.get("lag_ms") is not None else 80.0)
                except (TypeError, ValueError):
                    lag_ms = 80.0
                try:
                    lead_ms = float(props.get("lead_ms") or 0.0)
                except (TypeError, ValueError):
                    lead_ms = 0.0
                state = self._dyn_state.get(node_id)
                if not isinstance(state, LagLeadState):
                    state = LagLeadState()
                    self._dyn_state[node_id] = state
                value = state.process(src, dt, lag_ms / 1000.0, lead_ms / 1000.0)
            elif kind == "output":
                value = value_of(ports["in"]) if "in" in ports else 0.0
                if write_outputs:
                    is_local, is_remote, client_list = routing
                    self._pending_writes.append(
                        (
                            props.get("vjoy_id") or 1,
                            int(props.get("axis_id") or 1),
                            value,
                            is_local,
                            is_remote,
                            client_list,
                        )
                    )
            else:
                value = 0.0
            visiting.discard(node_id)
            values[node_id] = value
            return value

        for node_id in nodes:
            value_of(node_id)
        self.last_values = values
        self.last_gains = gains
        return values

    def _bind_runtime(self) -> None:
        if self._hooked:
            return
        el = gremlin.event_handler.EventListener()
        el.joystick_event.connect(self._on_joystick_event)
        el.keyboard_event.connect(self._on_aux_event)
        el.state_event.connect(self._on_aux_event)
        el.runtime_mode_changed.connect(self._on_mode_changed)
        self._hooked = True

    def _unbind_runtime(self) -> None:
        if not self._hooked:
            return
        el = gremlin.event_handler.EventListener()
        for signal, handler in (
            (el.joystick_event, self._on_joystick_event),
            (el.keyboard_event, self._on_aux_event),
            (el.state_event, self._on_aux_event),
            (el.runtime_mode_changed, self._on_mode_changed),
        ):
            try:
                signal.disconnect(handler)
            except Exception:
                pass
        self._hooked = False

    def _on_joystick_event(self, event) -> None:
        # Output-axis loopback is an AFCS echo. Enrolled virtual axes such as
        # IFCS-Pitch still have to enter the cache.
        if getattr(event, "is_virtual", False) and not self._virtual_input_event(event):
            return
        self._cache_joystick_event(event)
        if self._event_affects_runtime(event):
            self.on_input_changed()

    def _on_aux_event(self, event=None) -> None:
        self._cache_aux_event(event)
        if event is None or self._event_affects_runtime(event):
            self.on_input_changed()

    def _on_mode_changed(self, mode=None) -> None:
        self.on_input_changed()

    def _cache_joystick_event(self, event) -> None:
        guid = getattr(event, "device_guid", "")
        try:
            input_id = int(getattr(event, "identifier", 0) or 0)
        except (TypeError, ValueError):
            input_id = 0
        if getattr(event, "is_axis", False):
            value = getattr(event, "curve_value", None)
            if value is None:
                value = getattr(event, "value", 0.0)
            self.bus.set_axis(guid, input_id, float(value or 0.0))
            self._cache_named_axis(guid, input_id, float(value or 0.0))
            return
        if getattr(event, "event_type", None) == InputType.JoystickHat:
            self.bus.set_hat(guid, input_id, getattr(event, "value", (0, 0)))
            return
        self.bus.set_button(guid, input_id, bool(getattr(event, "is_pressed", False)))

    def _cache_named_axis(self, guid, axis_id: int, value: float) -> None:
        guid_key = _guid_key(guid)
        if not guid_key or not axis_id:
            return
        for entry in self.document.enrollments():
            try:
                entry_axis = int(entry.get("axis_id") or 0)
            except (TypeError, ValueError):
                entry_axis = 0
            if _guid_key(entry.get("device_guid")) == guid_key and entry_axis == axis_id:
                name = str(entry.get("name") or "").strip()
                if name:
                    self.bus.set(name, value)

    def _rebuild_listen_index(self) -> None:
        axes: set[tuple[str, int]] = set()
        buttons: set[tuple[str, int]] = set()
        hats: set[tuple[str, int]] = set()
        outputs: set[tuple[str, int]] = set()
        enrollments = self.document.enrollments()
        for mode in self.document.modes():
            binding = mode.get("activation") or {}
            if binding_is_configured(binding):
                kind = str(binding.get("input_type") or "button").casefold()
                guid = _guid_key(binding.get("device_guid"))
                try:
                    input_id = int(binding.get("input_id") or 0)
                except (TypeError, ValueError):
                    input_id = 0
                if guid and input_id:
                    if kind == "axis":
                        axes.add((guid, input_id))
                    elif kind == "hat":
                        hats.add((guid, input_id))
                    else:
                        buttons.add((guid, input_id))
            for node in mode.get("nodes") or []:
                props = node.get("props") or {}
                if node.get("kind") == "input":
                    source_name = str(props.get("source_name") or "").strip()
                    guid = str(props.get("device_guid") or "")
                    try:
                        axis_id = int(props.get("axis_id") or 0)
                    except (TypeError, ValueError):
                        axis_id = 0
                    if (not guid or not axis_id) and source_name:
                        guid, axis_id = _enrollment_axis(source_name, enrollments)
                    if guid and axis_id:
                        axes.add((_guid_key(guid), int(axis_id)))
                elif node.get("kind") == "output":
                    try:
                        vjoy_id = int(props.get("vjoy_id") or 0)
                        axis_id = int(props.get("axis_id") or 0)
                    except (TypeError, ValueError):
                        continue
                    if vjoy_id and axis_id:
                        outputs.add((str(vjoy_id), axis_id))
        self._listen_axes = axes
        self._listen_buttons = buttons
        self._listen_hats = hats
        self._output_axes = outputs

    def _virtual_input_event(self, event) -> bool:
        if not getattr(event, "is_axis", False):
            return False
        guid = _guid_key(getattr(event, "device_guid", ""))
        try:
            input_id = int(getattr(event, "identifier", 0) or 0)
        except (TypeError, ValueError):
            input_id = 0
        return (guid, input_id) in getattr(self, "_listen_axes", set())

    def _event_affects_runtime(self, event) -> bool:
        event_type = getattr(event, "event_type", None)
        if event_type == InputType.State:
            return True
        if event_type in (InputType.Keyboard, InputType.KeyboardLatched):
            return True
        guid = _guid_key(getattr(event, "device_guid", ""))
        try:
            input_id = int(getattr(event, "identifier", 0) or 0)
        except (TypeError, ValueError):
            input_id = 0
        if getattr(event, "is_axis", False):
            return (guid, input_id) in getattr(self, "_listen_axes", set())
        if event_type == InputType.JoystickHat:
            return (guid, input_id) in getattr(self, "_listen_hats", set())
        return (guid, input_id) in getattr(self, "_listen_buttons", set())

    def _binding_matches_event(self, binding: dict[str, Any], event, guid: str, input_id: int) -> bool:
        if not binding_is_configured(binding):
            return False
        kind = str(binding.get("input_type") or "button").casefold()
        source = str(binding.get("source") or "physical").casefold()
        event_type = getattr(event, "event_type", None)
        if source == "state" or kind == "state":
            return event_type == InputType.State
        if source in ("keyboard", "keyboard/mouse", "mouse") or kind == "keyboard":
            return event_type in (InputType.Keyboard, InputType.KeyboardLatched)
        if _guid_key(binding.get("device_guid")) != guid:
            return False
        try:
            bound_id = int(binding.get("input_id") or 0)
        except (TypeError, ValueError):
            bound_id = 0
        if bound_id != input_id:
            return False
        if kind == "axis":
            return bool(getattr(event, "is_axis", False))
        if kind == "hat":
            return event_type == InputType.JoystickHat
        return event_type == InputType.JoystickButton

    def _cache_aux_event(self, event) -> None:
        if event is None:
            return
        event_type = getattr(event, "event_type", None)
        type_name = str(getattr(event_type, "name", event_type) or "").casefold()
        if "state" in type_name:
            item = (getattr(event, "extra_data", None) or {}).get("input_item")
            pressed = bool(getattr(event, "is_pressed", False) or getattr(event, "value", False))
            for name in (
                getattr(item, "key", None),
                getattr(item, "id", None),
                getattr(event, "identifier", None),
            ):
                if name:
                    self.bus.set_state(str(name), pressed)
            return
        self.bus.set_key(getattr(event, "identifier", None), bool(getattr(event, "is_pressed", False)))

    def _ensure_worker(self) -> None:
        thread = self._worker_thread
        if thread is not None and thread.is_alive():
            return
        self._worker_stop.clear()
        self._worker_thread = threading.Thread(target=self._worker_loop, daemon=True, name="afcs-runtime")
        self._worker_thread.start()

    def _worker_loop(self) -> None:
        while not self._worker_stop.is_set():
            # Stay asleep until an input or halt. A 50 ms idle poll made a
            # missed wake look like output lag on a single stick.
            timeout = _LAG_SETTLE_SEC if self.writing() and self._outputs_armed and self._lag_unsettled() else None
            self._worker_wake.wait(timeout)
            self._worker_wake.clear()
            try:
                self._drain_worker()
            except Exception as err:
                syslog.warning(f"AFCS: runtime worker failed: {err}")

    def _drain_worker(self) -> None:
        if self._zero_pending and not self._write:
            routing = self._zero_routing
            self._zero_pending = False
            self._zero_outputs(routing)
        while not self._worker_stop.is_set():
            pending = self._write_pending
            self._write_pending = False
            if pending:
                if self.writing() and self._outputs_armed:
                    self.write_from_input()
                elif self._hooked:
                    self.evaluate(write_outputs=False)
            if self.writing() and self._outputs_armed and self._lag_unsettled():
                # A new stick sample must interrupt settle. Sleeping here held the
                # latest multi-axis burst until the 10 ms timer finished.
                self._worker_wake.wait(_LAG_SETTLE_SEC)
                self._worker_wake.clear()
                if not self.writing() or not self._outputs_armed:
                    break
                try:
                    self.write_from_input()
                except Exception as err:
                    syslog.warning(f"AFCS: lag-lead settle failed: {err}")
                    break
                continue
            # A write can block on T131 SetAxis. Samples that arrived during
            # that wait must be written now, not after another wake.
            if self._write_pending and ((self.writing() and self._outputs_armed) or self._hooked):
                continue
            break

    def _lag_unsettled(self) -> bool:
        with self._eval_lock:
            for state in self._dyn_state.values():
                settled = getattr(state, "settled", None)
                if callable(settled) and not settled():
                    return True
        return False
