# Copyright (C) 2026 EMCS (Gremlin Ex (GEX) contributions)
# Module created by Lolo350 for GremlinEx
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

from __future__ import annotations

import logging
import math
import operator
from time import monotonic
from typing import Any

from PySide6 import QtCore, QtWidgets
from shiboken6 import Shiboken

import gremlin.joystick_handling
import gremlin.shared_state
import gremlin.util
from gremlin.singleton_decorator import SingletonDecorator
from gremlin.telemetry import TelemetryHub

from .blink import blink_is_armed
from .custom_button import iter_button_bindings
from .gauges import CLOCK_SOURCES, NEEDLE_FRAME_MS, GaugeNeedleMotion, GaugeReading, gauge_values
from .model import (
    AIRBUS_ROTARY_TYPES,
    ANNUNCIATOR_COLORS,
    AXIS_CONDITION_KINDS,
    BUTTON_WIDGET_TYPES,
    LATCHED_SWITCH_TYPES,
    METER_POLL_DEFAULT_MS,
    METER_POLL_WIDGET_TYPES,
    MOMENTARY_BUTTON_TYPES,
    NO_BINDING_WIDGET_TYPES,
    OUTER_ROTARY_SELECTORS,
    PUSH_BUTTON_TRANSITION,
    ROCKER_WIDGET_TYPES,
    ROTARY_DETENT,
    ROTARY_WIDGET_TYPES,
    SELECTOR_KNOB_TYPES,
    TAPE_WIDGET_TYPES,
    VALUE_INPUT_SOURCES,
    WIDGET_STATE_BINDINGS,
    annunciator_button_mode,
    led_input_slots,
    led_lamp_slots,
    meter_poll_interval_ms,
    normalize_axis_threshold,
    normalize_visibility_variable_test,
    overlay_variable_name,
    push_button_indicator,
    switch_binding,
    switch_positions,
    switch_rest_position,
    tape_scale,
    widget_is_switch,
)
from .qt_guard import alive, on_ui
from .visibility_logic import (
    VISIBILITY_JOIN_OPERATIONS,
    VisibilityExprError,
    combine_boolean_inputs,
    default_join_expression,
    eval_visibility_node,
    normalize_letter,
    parse_visibility_expression,
)

syslog = logging.getLogger("system")

_logged_bind_errors: set[str] = set()


def _warn_once(key: str, message: str):
    if key in _logged_bind_errors:
        return
    _logged_bind_errors.add(key)
    try:
        syslog.warning(message)
    except RecursionError:
        pass


def overlay_input_types_for_kind(input_kind: str | None):
    """Map overlay binding kinds to GEX InputType lists (JoystickSelector / listen)."""
    from gremlin.input_types import InputType

    kind = (input_kind or "").casefold()
    if kind == "axis":
        return [InputType.JoystickAxis]
    if kind == "button":
        return [InputType.JoystickButton]
    if kind == "hat":
        return [InputType.JoystickHat]
    return [InputType.JoystickAxis, InputType.JoystickButton, InputType.JoystickHat]


def _device_has_input_types(device, valid_types) -> bool:
    from gremlin.input_types import InputType

    counts = {
        InputType.JoystickAxis: int(getattr(device, "axis_count", 0) or 0),
        InputType.JoystickButton: int(getattr(device, "button_count", 0) or 0),
        InputType.JoystickHat: int(getattr(device, "hat_count", 0) or 0),
    }
    return any(counts.get(input_type, 0) > 0 for input_type in valid_types)


def overlay_physical_devices(input_kind: str | None = None):
    """Connected, enabled *physical* joysticks only (never vJoy / Maestro)."""
    from gremlin.types import DeviceType

    valid_types = overlay_input_types_for_kind(input_kind)
    devices = []
    seen: set[str] = set()
    for dev in sorted(
        gremlin.joystick_handling.joystick_devices() or [],
        key=lambda x: ((x.name or "").casefold(), str(getattr(x, "device_guid", ""))),
    ):
        if getattr(dev, "is_virtual", False):
            continue
        if getattr(dev, "device_type", None) not in (DeviceType.Joystick, DeviceType.SpaceMouse):
            continue
        if getattr(dev, "disabled", False):
            continue
        if not getattr(dev, "connected", True):
            continue
        guid = str(getattr(dev, "device_guid", "") or "")
        if guid and guid in seen:
            continue
        if guid:
            seen.add(guid)
        if not _device_has_input_types(dev, valid_types):
            continue
        devices.append(dev)
    return devices


def overlay_virtual_devices(input_kind: str | None = None, *, include_loopback: bool = True):
    """Connected virtual devices and the profile's Loopback."""
    valid_types = overlay_input_types_for_kind(input_kind)
    joystick = gremlin.joystick_handling
    devices = joystick.virtual_devices(connected_only=True) + joystick.virtual_input_candidates()
    by_key = {}
    for device in devices:
        if not device.disabled and device.connected and _device_has_input_types(device, valid_types):
            by_key.setdefault(joystick.virtual_device_key(device), device)
    if include_loopback:
        loopback = joystick.active_loopback()
        if loopback is not None and not loopback.device.disabled and (
            input_kind != "hat" or loopback.device.hat_count
        ):
            by_key[joystick.virtual_device_key(loopback.device)] = loopback.device
    return sorted(by_key.values(), key=lambda dev: ((dev.name or "").casefold(), str(dev.device_guid)))


def overlay_button_choices(device) -> list[tuple[int, str]]:
    if device and device.device_guid == gremlin.shared_state.loopback_tab_guid:
        from gremlin.input_types import InputType

        loopback = gremlin.joystick_handling.active_loopback()
        return [(index, control.name) for index, control in sorted(loopback.controls[InputType.JoystickButton].items())] if loopback else []
    count = int(getattr(device, "button_count", 0) or 0)
    return [(index, f"Button {index}") for index in range(1, count + 1)]


def overlay_device_label(device) -> str:
    """Stable display name for a device summary."""
    if device is None:
        return ""
    return str(getattr(device, "name", "") or "")


def current_profile_mode() -> str:
    """Active edit mode, or runtime mode while the profile is running."""
    try:
        import gremlin.shared_state

        return str(gremlin.shared_state.current_mode or "Default")
    except Exception:
        return "Default"


def profile_mode_choices() -> list[tuple[str, str]]:
    """(display name, mode name) pairs for the current profile."""
    try:
        import gremlin.shared_state

        profile = gremlin.shared_state.current_profile
        if profile is None:
            return [("Default", "Default")]
        pairs = list(profile.get_mode_display_list() or [])
        seen = {name for _label, name in pairs}
        for name in profile.get_modes() or []:
            if name and name not in seen:
                pairs.append((name, name))
                seen.add(name)
        return pairs or [("Default", "Default")]
    except Exception:
        return [("Default", "Default")]


def overlay_id_str(value) -> str:
    return str(value).strip() if value is not None else ""


def overlay_ids_equal(left, right) -> bool:
    a = overlay_id_str(left)
    b = overlay_id_str(right)
    if not a or not b:
        return False
    if a == b:
        return True
    na = a.replace("-", "").replace("{", "").replace("}", "").casefold()
    nb = b.replace("-", "").replace("{", "").replace("}", "").casefold()
    return bool(na) and na == nb


def find_overlay_state(state_id=None, state_name=None):
    """Resolve a GEX state by unique ID, then by name. Returns the StateInputItem or None."""
    try:
        from gremlin.ui import state_device

        sd = state_device.StateData()
    except Exception:
        return None
    sid = overlay_id_str(state_id)
    if sid:
        state = sd.getStateById(sid)
        if state is not None:
            return state
    name = str(state_name or "").strip()
    if name:
        return sd.getState(name)
    return None


def resolve_overlay_state(data: dict[str, Any] | None, name_key: str = "state_name", id_key: str = "state_id"):
    """Look up a state from a binding/condition dict and rewrite cached name/id in place."""
    if not isinstance(data, dict):
        return None
    state = find_overlay_state(data.get(id_key), data.get(name_key))
    if state is None:
        return None
    data[id_key] = overlay_id_str(state.id)
    data[name_key] = state.key
    return state


def _iter_profile_modes():
    profile = gremlin.shared_state.current_profile
    if profile is None:
        return
    devices = getattr(profile, "devices", None) or {}
    for device in devices.values():
        modes = getattr(device, "modes", None) or {}
        for mode in modes.values():
            yield mode


def overlay_mode_id_for_name(mode_name: str) -> str:
    name = str(mode_name or "").strip()
    if not name:
        return ""
    for mode in _iter_profile_modes():
        if str(getattr(mode, "name", "") or "") == name:
            return overlay_id_str(getattr(mode, "id", ""))
    return ""


def resolve_overlay_mode(mode_id=None, mode_name=None) -> tuple[str, str]:
    """Return (mode_id, current_name) using ProfileModeNode.id, then name fallback."""
    mid = overlay_id_str(mode_id)
    if mid:
        for mode in _iter_profile_modes():
            if overlay_ids_equal(getattr(mode, "id", ""), mid):
                return mid, str(getattr(mode, "name", "") or "")
    name = str(mode_name or "").strip()
    if name:
        found = overlay_mode_id_for_name(name)
        return found, name
    return "", ""


def sync_overlay_mode_fields(data: dict[str, Any] | None, name_key: str = "mode_name", id_key: str = "mode_id") -> bool:
    if not isinstance(data, dict):
        return False
    if not data.get(id_key) and not data.get(name_key):
        return False
    mid, name = resolve_overlay_mode(data.get(id_key), data.get(name_key))
    changed = False
    if mid and data.get(id_key) != mid:
        data[id_key] = mid
        changed = True
    if name and data.get(name_key) != name:
        data[name_key] = name
        changed = True
    return changed


def sync_overlay_state_fields(
    data: dict[str, Any] | None,
    name_key: str = "state_name",
    id_key: str = "state_id",
) -> bool:
    if not isinstance(data, dict):
        return False
    if not data.get(id_key) and not data.get(name_key):
        return False
    before_id, before_name = data.get(id_key), data.get(name_key)
    state = resolve_overlay_state(data, name_key, id_key)
    if state is None:
        return False
    return data.get(id_key) != before_id or data.get(name_key) != before_name


def _iter_widget_references(item: dict[str, Any], *, active_led_only=False):
    for key in ("binding", "binding_y", "binding_z", *WIDGET_STATE_BINDINGS):
        value = item.get(key)
        if isinstance(value, dict):
            yield value
    bindings = item.get("bindings")
    if isinstance(bindings, dict):
        for value in bindings.values():
            if isinstance(value, dict):
                yield value
    vis = item.get("visibility")
    if isinstance(vis, dict):
        for cond in vis.get("conditions") or []:
            if isinstance(cond, dict):
                yield cond
    for key in ("style", "blink"):
        value = item.get(key)
        if isinstance(value, dict):
            yield value
    for series in item.get("series") or []:
        if isinstance(series, dict):
            yield series
    if item.get("type") == "custom_gauge":
        gauge = (item.get("style") or {}).get("gauge")
        if isinstance(gauge, dict):
            for needle in gauge.get("needles") or ():
                if isinstance(needle, dict) and isinstance(needle.get("binding"), dict):
                    yield needle["binding"]
    if item.get("type") == "custom_button":
        design = (item.get("style") or {}).get("button_design")
        if isinstance(design, dict):
            yield from iter_button_bindings(design)
    led_inputs = item.get("led_inputs") or {}
    slots = led_input_slots(item.get("style") or {}) if active_led_only else led_inputs
    for slot in slots:
        yield from led_inputs.get(slot, ())
    for stat in item.get("stats") or []:
        if not isinstance(stat, dict):
            continue
        if stat.get("stat") == "custom":
            yield stat
        for key in ("binding", "binding_y", "binding_z"):
            value = stat.get(key)
            if isinstance(value, dict):
                yield value


def sync_identity_dict(data: dict[str, Any] | None) -> bool:
    if not isinstance(data, dict):
        return False
    changed = sync_overlay_state_fields(data)
    changed = sync_overlay_mode_fields(data) or changed
    if "appearance_state" in data or "appearance_state_id" in data:
        changed = sync_overlay_state_fields(data, "appearance_state", "appearance_state_id") or changed
    return changed


def _condition_input_references(binding):
    rule = binding.get("condition_rule")
    if binding.get("source") == "condition" and isinstance(rule, dict):
        yield from (row for row in rule.get("conditions") or () if isinstance(row, dict))


def _binding_references(binding, *, include_disabled):
    yield binding
    yield from _condition_input_references(binding)
    saved = binding.get("disabled_binding")
    if include_disabled and isinstance(saved, dict):
        yield saved
        yield from _condition_input_references(saved)


def iter_overlay_references(pages, *, active_led_only=False):
    for page in pages:
        canvas = page.get("canvas") if isinstance(page, dict) else None
        if isinstance(canvas, dict):
            toggle = canvas.get("toggle_binding")
            if isinstance(toggle, dict):
                yield from _binding_references(toggle, include_disabled=not active_led_only)
            runtime = canvas.get("runtime_bindings")
            if isinstance(runtime, dict):
                for binding in runtime.values():
                    if isinstance(binding, dict):
                        yield from _binding_references(binding, include_disabled=not active_led_only)
        widgets = page.get("widgets") if isinstance(page, dict) else None
        for item in widgets or []:
            if not isinstance(item, dict):
                continue
            for binding in _iter_widget_references(item, active_led_only=active_led_only):
                yield from _binding_references(binding, include_disabled=not active_led_only)


def sync_scene_identity_refs(scene) -> bool:
    """Walk overlay pages and rewrite cached names from unique IDs."""
    changed = False
    for data in iter_overlay_references(scene.pages):
        changed = sync_identity_dict(data) or changed
    return changed


def populate_overlay_state_combo(combo, state_id=None, state_name=None):
    """Fill a combo with current GEX states; select by unique ID with name fallback."""
    combo.setEditable(False)
    combo.setInsertPolicy(QtWidgets.QComboBox.NoInsert)
    combo.clear()
    combo.addItem("", "")
    resolved = find_overlay_state(state_id, state_name)
    selected_id = overlay_id_str(resolved.id) if resolved is not None else overlay_id_str(state_id)
    index = 0
    try:
        from gremlin.ui import state_device

        states = list(state_device.StateData().getStates().values())
    except Exception:
        states = []
    for state in states:
        sid = overlay_id_str(state.id)
        combo.addItem(state.key, sid)
        if selected_id and overlay_ids_equal(sid, selected_id):
            index = combo.count() - 1
    if index == 0 and (selected_id or overlay_id_str(state_name)):
        label = (resolved.key if resolved is not None else overlay_id_str(state_name)) or selected_id
        combo.addItem(f"{label} (missing)", selected_id)
        index = combo.count() - 1
    combo.setCurrentIndex(index)


def populate_overlay_mode_combo(combo, mode_id=None, mode_name=None):
    """Fill a combo with profile modes; select by ProfileModeNode ID with name fallback."""
    combo.clear()
    combo.addItem("", "")
    _mid, name = resolve_overlay_mode(mode_id, mode_name)
    index = 0
    for display, stored in profile_mode_choices():
        combo.addItem(display, stored)
        if name and stored == name:
            index = combo.count() - 1
    if index == 0 and name:
        combo.addItem(f"{name} (missing)", name)
        index = combo.count() - 1
    combo.setCurrentIndex(index)


def overlay_state_combo_fields(combo) -> dict[str, str]:
    sid = overlay_id_str(combo.currentData())
    name = combo.currentText().replace(" (missing)", "").strip() if sid else ""
    return {"state_id": sid, "state_name": name, "input_type": "state"}


def overlay_mode_combo_fields(combo) -> dict[str, str]:
    name = overlay_id_str(combo.currentData())
    return {
        "mode_name": name,
        "mode_id": overlay_mode_id_for_name(name) if name else "",
        "input_type": "mode",
    }


def _set_profile_mode(mode_name: str) -> bool:
    name = str(mode_name or "").strip()
    if not name:
        return False
    try:
        import gremlin.event_handler

        gremlin.event_handler.EventHandler().set_mode(name)
        return True
    except Exception as err:
        _warn_once(f"write-mode:{name}", f"OBS OVERLAY: mode switch failed: {err}")
        return False


def _guid_key(value) -> str:
    if value is None or value == "":
        return ""
    try:
        return gremlin.util.normalize_guid(value) or ""
    except Exception:
        return str(value).casefold()


def _device_for_binding(binding: dict[str, Any]):
    if (binding.get("source") or "physical").casefold() == "vjoy":
        return _virtual_target(binding)[1]
    guid = binding.get("device_guid")
    return gremlin.joystick_handling.getDevice(guid, show_error=False) if guid else None


def _invert(value: float, enabled: bool) -> float:
    if not enabled:
        return value
    return -value


def _proxy_axis_value(vjoy_id: int, axis_id: int) -> float | None:
    """vJoy output cache. DirectInput does not echo our own SetAxis writes."""
    try:
        device = gremlin.joystick_handling.get_output_device(vjoy_id)
        axis = device.axis(int(axis_id)) if device is not None else None
        if axis is None:
            return None
        return float(axis.value)
    except Exception:
        return None


def _proxy_hat_direction(vjoy_id: int, input_id: int) -> tuple[int, int] | None:
    try:
        device = gremlin.joystick_handling.get_output_device(vjoy_id)
        hat = device.hat(int(input_id)) if device is not None else None
        if hat is None:
            return None
        direction = hat.direction
        return (int(direction[0]), int(direction[1]))
    except Exception:
        return None


def read_axis(binding: dict[str, Any], axis_id: int | None, invert: bool = False) -> float:
    value = _read_axis_sample(binding, axis_id, invert)
    return value if value is not None else 0.0


def _read_axis_sample(binding: dict[str, Any], axis_id: int | None, invert: bool = False) -> float | None:
    source = (binding.get("source") or "physical").casefold()
    if source in VALUE_INPUT_SOURCES:
        value = _message_number(_message_argument(binding))
        low = _message_number(binding.get("signal_min", 0))
        high = _message_number(binding.get("signal_max", 1))
        if value is None or low is None or high is None or not 0 < high - low < math.inf:
            return None
        value = max(low, min(high, value))
        return _invert(2 * ((value - low) / (high - low)) - 1, invert)
    if not axis_id:
        return None
    try:
        if source == "vjoy":
            key, device = _virtual_target(binding)
            if not key:
                return None
            value = None if _virtual_input_only(device) else _proxy_axis_value(key, int(axis_id))
            if value is None:
                value = gremlin.joystick_handling.get_axis(device, int(axis_id))
        else:
            guid = binding.get("device_guid")
            if not guid:
                return None
            # Physical axes: use the same calibrated + curve path as the event handler.
            value = gremlin.joystick_handling.get_curved_axis(guid, int(axis_id))
            if value is None:
                value = gremlin.joystick_handling.get_axis(guid, int(axis_id))
        if value is None:
            return None
        return _invert(float(value), invert)
    except RecursionError:
        return None
    except Exception as err:
        _warn_once(f"axis:{source}:{binding.get('device_guid')}:{axis_id}", f"OBS OVERLAY: axis read failed: {err}")
        return None


def read_button(binding: dict[str, Any]) -> bool:
    source = (binding.get("source") or "physical").casefold()
    if source == "condition":
        from .condition_input import read_condition_input

        return not isinstance(binding.get("disabled_binding"), dict) and read_condition_input(binding)
    if source in VALUE_INPUT_SOURCES:
        return bool(_read_message_button(binding))
    if source == "state":
        try:
            state = resolve_overlay_state(binding)
            if state is None:
                return False
            return bool(state.value)
        except Exception as err:
            _warn_once(f"state:{binding.get('state_id') or binding.get('state_name')}", f"OBS OVERLAY: state read failed: {err}")
            return False
    if source == "mode":
        _mid, name = resolve_overlay_mode(binding.get("mode_id"), binding.get("mode_name"))
        if name:
            binding["mode_name"] = name
            if _mid:
                binding["mode_id"] = _mid
        return bool(name) and current_profile_mode() == name
    if source in ("keyboard", "keyboard/mouse", "mouse"):
        return read_keyboard(binding)
    input_id = int(binding.get("input_id") or 0)
    if not input_id:
        return False
    try:
        if source == "vjoy":
            key, device = _virtual_target(binding)
            if not key:
                return False
            output = None if _virtual_input_only(device) else gremlin.joystick_handling.get_output_device(key)
            return bool(output.button(input_id).is_pressed if output is not None else device.get_button(input_id))
        guid = binding.get("device_guid")
        if not guid:
            return False
        return bool(gremlin.joystick_handling.get_button(guid, input_id))
    except Exception as err:
        _warn_once(f"button:{source}:{binding.get('device_guid')}:{input_id}", f"OBS OVERLAY: button read failed: {err}")
        return False


_MOUSE_VK = {
    1: 0x01,  # Left
    2: 0x02,  # Right
    3: 0x04,  # Middle
    4: 0x06,  # Forward / XBUTTON2
    5: 0x05,  # Back / XBUTTON1
}


def overlay_keys_from_binding(binding: dict[str, Any] | None) -> list:
    from .model import deserialize_overlay_key

    keys = []
    for raw in (binding or {}).get("keys") or []:
        key = deserialize_overlay_key(raw)
        if key is not None:
            keys.append(key)
    return keys


def _key_is_down(key) -> bool:
    try:
        import gremlin.event_handler

        if gremlin.event_handler.EventListener().get_key_state(key):
            return True
    except Exception:
        pass
    try:
        import ctypes

        if bool(getattr(key, "is_mouse", False)) or int(getattr(key, "scan_code", 0) or 0) >= 0x1000:
            scan = int(getattr(key, "scan_code", 0) or 0)
            button = scan - 0x1000 if scan >= 0x1000 else int(getattr(getattr(key, "mouse_button", None), "value", 0) or 0)
            vk = _MOUSE_VK.get(button)
            if not vk:
                return False
            return bool(ctypes.windll.user32.GetAsyncKeyState(vk) & 0x8000)
        vk = int(getattr(key, "virtual_code", 0) or 0)
        if not vk:
            from gremlin.keyboard import KeyMap

            vk = int(KeyMap.scan_code_to_virtual_code(int(key.scan_code), bool(key.is_extended)) or 0)
        if not vk:
            return False
        return bool(ctypes.windll.user32.GetAsyncKeyState(vk) & 0x8000)
    except Exception:
        return False


def read_keyboard(binding: dict[str, Any] | None) -> bool:
    keys = overlay_keys_from_binding(binding)
    if not keys:
        return False
    return all(_key_is_down(key) for key in keys)


def read_hat(binding: dict[str, Any]) -> tuple[int, int]:
    input_id = int(binding.get("input_id") or 0)
    if not input_id:
        return (0, 0)
    source = (binding.get("source") or "physical").casefold()
    try:
        if source == "vjoy":
            key, device = _virtual_target(binding)
            if not key:
                return (0, 0)
            proxy_dir = None if _virtual_input_only(device) else _proxy_hat_direction(key, input_id)
            if proxy_dir is not None:
                return proxy_dir
            return gremlin.joystick_handling.get_hat_position(device, input_id)
        guid = binding.get("device_guid")
        if not guid:
            return (0, 0)
        return gremlin.joystick_handling.get_hat_position(guid, input_id)
    except Exception as err:
        _warn_once(f"hat:{source}:{binding.get('device_guid')}:{input_id}", f"OBS OVERLAY: hat read failed: {err}")
        return (0, 0)


def widget_needs_xy(widget_type: str) -> bool:
    return widget_type in ("axis_stick_square", "axis_stick_circle", "axis_crosshair")


def widget_needs_xyz(widget_type: str) -> bool:
    return widget_type in ("axis_xyz", "axis_polar", "axis_ternary", "axis_radar")


def binding_for_axis(item: dict[str, Any], axis: str = "x") -> dict[str, Any]:
    """X uses `binding`; Y uses `binding_y`; Z uses `binding_z`. Y keeps the legacy input_id_y fallback."""
    if axis == "z":
        z_bind = item.get("binding_z")
        return dict(z_bind) if isinstance(z_bind, dict) else {}
    x_bind = dict(item.get("binding") or {})
    if axis != "y":
        return x_bind
    y_bind = item.get("binding_y")
    if isinstance(y_bind, dict) and (
        y_bind.get("device_guid")
        or y_bind.get("vjoy_id")
        or y_bind.get("input_id")
        or y_bind.get("state_name")
        or y_bind.get("state_id")
        or y_bind.get("mode_name")
        or y_bind.get("mode_id")
    ):
        return dict(y_bind)
    if x_bind.get("input_id_y"):
        legacy = dict(x_bind)
        legacy["input_id"] = x_bind.get("input_id_y")
        legacy["invert"] = bool(x_bind.get("invert_y"))
        return legacy
    return dict(y_bind or x_bind)


def binding_source(binding: dict[str, Any] | None) -> str:
    if not isinstance(binding, dict):
        return "physical"
    source = (binding.get("source") or "physical").casefold()
    if source in ("condition", *VALUE_INPUT_SOURCES):
        return source
    kind = (binding.get("input_type") or "").casefold()
    if source == "mode" or kind == "mode":
        return "mode"
    if source == "state" or kind == "state":
        return "state"
    if source in ("keyboard", "keyboard/mouse", "mouse") or kind == "keyboard":
        return "keyboard"
    if source == "vjoy":
        return "vjoy"
    return "physical"


def binding_is_configured(binding: dict[str, Any] | None) -> bool:
    if not isinstance(binding, dict):
        return False
    source = (binding.get("source") or "physical").casefold()
    if source == "condition":
        from .condition_input import condition_input_configured

        return condition_input_configured(binding)
    if source == "custom":
        return bool(str(binding.get("custom_name") or "").strip())
    if source in VALUE_INPUT_SOURCES:
        return str(binding.get(f"{source}_address") or "").strip().startswith("/")
    kind = (binding.get("input_type") or "").casefold()
    if source == "mode" or kind == "mode":
        return bool(str(binding.get("mode_id") or binding.get("mode_name") or "").strip())
    if source == "state" or kind == "state":
        return bool(str(binding.get("state_id") or binding.get("state_name") or "").strip())
    if source in ("keyboard", "keyboard/mouse", "mouse") or kind == "keyboard":
        return bool(binding.get("keys"))
    try:
        if int(binding.get("input_id") or 0) <= 0:
            return False
    except (TypeError, ValueError):
        return False
    if source == "vjoy":
        try:
            if int(binding.get("vjoy_id") or 0) > 0:
                return True
        except (TypeError, ValueError):
            pass
        return bool(str(binding.get("device_guid") or binding.get("maestro_profile_id") or "").strip())
    return bool(str(binding.get("device_guid") or "").strip())


def binding_is_active_in_editor(binding: dict[str, Any] | None) -> bool:
    """Whether this assignment should show a green dot in the input editor."""
    if not binding or isinstance(binding.get("disabled_binding"), dict):
        return False
    source = binding.get("source")
    return source == "fixed" or source in CLOCK_SOURCES or binding_is_configured(binding)


def binding_description(binding: dict[str, Any]) -> str:
    """Return the same source description for the editor and the profile report."""
    source = binding_source(binding)
    raw_source = binding.get("source")
    if raw_source in CLOCK_SOURCES:
        return CLOCK_SOURCES[raw_source]
    if raw_source == "fixed":
        return "Fixed value"
    if not binding_is_configured(binding):
        return "Unassigned"
    if source in ("physical", "vjoy"):
        device = binding.get("device_name")
        if not device:
            device = f"vJoy {binding['vjoy_id']}" if source == "vjoy" and binding.get("vjoy_id") else (
                "Virtual device" if source == "vjoy" else "Physical device"
            )
        kind = str(binding.get("input_type") or "button").title()
        return f"{device} / {kind} {binding['input_id']}"
    if source == "keyboard":
        from gremlin.keyboard import KeyMap

        return " + ".join(KeyMap.get_name(key) or key.name for key in overlay_keys_from_binding(binding)) or "Keyboard/mouse"
    if source == "condition":
        rule = binding.get("condition_rule") or {}
        operation = rule.get("expression") or VISIBILITY_JOIN_OPERATIONS.get(rule.get("join"), "AND")
        return f"Condition ({operation})"
    if source == "state":
        return f"State {binding.get('state_name') or binding.get('state_id')}"
    if source == "mode":
        return f"Mode {binding.get('mode_name') or binding.get('mode_id')}"
    if source == "custom":
        return f"Custom module / {binding['custom_name']}"
    label = "OSC" if source == "osc" else source.title()
    return f"{label} {binding.get(f'{source}_address', '')}".strip()


def widget_has_input_bindings(item: dict[str, Any]) -> bool:
    """Check the widget's input assignments, including its optional state bindings."""
    if any(binding_is_active_in_editor(item.get(key)) for key in WIDGET_STATE_BINDINGS):
        return True
    if visibility_rule_configured(item) or blink_is_armed(item.get("blink")):
        return True

    kind = item["type"]
    style = item.get("style") or {}
    if kind == "custom_gauge":
        return any(binding_is_active_in_editor(needle["binding"]) for needle in style["gauge"]["needles"])
    if kind == "custom_button":
        return any(binding_is_active_in_editor(row["feedback"]) for row in style["button_design"]["positions"].values())
    if kind == "input_display":
        return bool(item.get("keys")) and not isinstance(style.get("disabled_input_display_keys"), list)
    if kind == "led":
        inputs = item.get("led_inputs") or {}
        return any(binding_is_active_in_editor(binding) for slot in led_input_slots(style) for binding in inputs.get(slot, ()))
    if kind in ("axis_graph", "axis_bars"):
        return any(binding_is_active_in_editor(series) for series in item.get("series", ()))
    if kind == "sys_stats":
        for stat in item.get("stats", ()):
            if stat["stat"] in ("telemetry", "custom") and binding_is_active_in_editor({**stat, "source": stat["stat"]}):
                return True
            if stat["stat"] == "manual" and any(binding_is_active_in_editor(stat.get(key)) for key in ("binding", "binding_y", "binding_z")):
                return True
        return False
    if kind in NO_BINDING_WIDGET_TYPES:
        return False
    if widget_is_switch(kind):
        return any(binding_is_active_in_editor(switch_binding(item, position)) for position in switch_positions(item)) or (
            kind in OUTER_ROTARY_SELECTORS and binding_is_active_in_editor(item.get("binding_y"))
        )
    return (
        binding_is_active_in_editor(item.get("binding"))
        or (widget_needs_xyz(kind) and binding_is_active_in_editor(item.get("binding_z")))
        or (
            (widget_needs_xyz(kind) or widget_needs_xy(kind) or kind in ("segment_display", "stopwatch") or push_button_indicator(item))
            and binding_is_active_in_editor(item.get("binding_y"))
        )
    )


def overlay_virtual_key(value):
    """Stable combo-box key for legacy indices and GUID-backed bindings."""
    if isinstance(value, dict):
        guid = value.get("device_guid")
        device = gremlin.joystick_handling.get_virtual_device(guid) if guid else None
        if device is not None:
            return gremlin.joystick_handling.virtual_device_key(device)
        profile_id = value.get("maestro_profile_id") if value.get("source") == "vjoy" else None
        value = guid or value.get("vjoy_id") or 0
        if not value and profile_id:
            joystick = gremlin.joystick_handling
            matches = [
                device for device in joystick.maestro_devices()
                if device.connected and not device.disabled and device.data.get("maestro_profile_id") == profile_id
            ]
            if len(matches) == 1:
                return joystick.virtual_device_key(matches[0])
    key = gremlin.joystick_handling.parse_virtual_device_key(value)
    return key if key and (not isinstance(key, int) or key > 0) else 0


def overlay_virtual_device(key):
    joystick = gremlin.joystick_handling
    device = joystick.get_virtual_device(key)
    if device is not None and _virtual_input_only(device):
        return device
    target = joystick.get_output_target(key)
    return target.device if target is not None else device


def _virtual_input_only(device) -> bool:
    profile = gremlin.shared_state.current_profile
    settings = getattr(profile, "settings", None)
    return settings is not None and settings.getVirtualAsInput(device)


def _virtual_target(binding: dict[str, Any] | None):
    """Resolve explicit GUIDs before legacy indices; never retarget a missing device."""
    binding = binding or {}
    key = overlay_virtual_key(binding)
    if not key:
        return 0, None
    device = overlay_virtual_device(key)
    if device is None or device.disabled or not device.connected:
        return 0, None
    return key, device


def binding_is_writable(binding: dict[str, Any] | None) -> bool:
    """True for supported virtual outputs, GEX state/mode, or keyboard bindings."""
    if not binding_is_configured(binding):
        return False
    if binding_source(binding) == "state":
        return True
    if binding_source(binding) == "mode":
        return True
    if binding_source(binding) == "keyboard":
        return bool(overlay_keys_from_binding(binding))
    return virtual_binding_writable(binding)


def virtual_binding_writable(binding: dict[str, Any] | None) -> bool:
    if not binding_is_configured(binding):
        return False
    if binding_source(binding) in ("state", "mode", "condition", *VALUE_INPUT_SOURCES):
        return False
    key, device = _virtual_target(binding)
    if not key or _virtual_input_only(device):
        return False
    joystick = gremlin.joystick_handling
    target = joystick.get_output_target(key)
    if target is None:
        return False
    kind = binding.get("input_type")
    input_id = int(binding["input_id"])
    if target.kind == "loopback":
        loopback = joystick.get_output_device(key, target=target)
        if loopback is None:
            return False
        if kind == "axis":
            return loopback.is_axis_valid(input_id)
        if kind == "hat":
            return loopback.is_hat_valid(input_id)
        return kind == "button" and loopback.is_button_valid(input_id)
    if kind == "hat":
        return input_id <= device.hat_count
    return True


_AXIS_COMPARISONS = {
    ">": operator.gt, ">=": operator.ge, "<": operator.lt,
    "<=": operator.le, "==": operator.eq, "!=": operator.ne,
}


def visibility_binding(condition: dict[str, Any] | None) -> dict[str, Any]:
    """Turn a widget visibility condition into a button-style binding for read_button."""
    cond = condition or {}
    kind = str(cond.get("kind") or "mode").casefold()
    if kind in AXIS_CONDITION_KINDS:
        return {**cond, "source": kind.removesuffix("_axis"), "input_type": "axis"}
    if kind in VALUE_INPUT_SOURCES:
        return {**cond, "source": kind, "input_type": "button"}
    if kind == "mode":
        return {
            "source": "mode",
            "mode_name": str(cond.get("mode_name") or ""),
            "mode_id": str(cond.get("mode_id") or ""),
            "input_type": "mode",
        }
    if kind == "state":
        return {
            "source": "state",
            "state_name": str(cond.get("state_name") or ""),
            "state_id": str(cond.get("state_id") or ""),
            "input_type": "state",
        }
    if kind == "keyboard":
        return {"source": "keyboard", "input_type": "keyboard", "keys": list(cond.get("keys") or [])}
    if kind == "vjoy":
        return {
            "source": "vjoy",
            "vjoy_id": cond.get("vjoy_id") or 0,
            "device_guid": cond.get("device_guid") or "",
            "input_id": cond.get("input_id") or 0,
            "input_type": "button",
        }
    return {
        "source": "physical",
        "device_guid": cond.get("device_guid") or "",
        "input_id": cond.get("input_id") or 0,
        "input_type": "button",
    }


def visibility_condition_configured(condition: dict[str, Any] | None) -> bool:
    cond = condition or {}
    kind = str(cond.get("kind") or "mode").casefold()
    if kind == "variable":
        return bool(overlay_variable_name(cond.get("variable_name")))
    return binding_is_configured(visibility_binding(condition))


def _overlay_variable_current_value(condition: dict[str, Any]) -> str:
    name = overlay_variable_name(condition.get("variable_name"))
    if not name:
        return ""
    try:
        from gremlin.ui.obs_overlay import OverlayManager

        scene = OverlayManager().scene
        row = scene.overlay_variable_by_name(name)
        if row is None and condition.get("variable_id"):
            row = scene.overlay_variable_by_id(str(condition.get("variable_id") or ""))
        if row is None:
            return ""
        return str(row.get("value") if row.get("value") is not None else "")
    except Exception:
        return ""


def evaluate_visibility_condition(condition: dict[str, Any] | None) -> bool:
    if not visibility_condition_configured(condition):
        return False
    cond = condition or {}
    kind = str(cond.get("kind") or "mode").casefold()
    if kind == "variable":
        current = _overlay_variable_current_value(cond)
        test = normalize_visibility_variable_test(cond.get("variable_test"))
        if test == "not_empty":
            return bool(str(current).strip())
        needle = str(cond.get("variable_value") if cond.get("variable_value") is not None else "")
        if test == "contain":
            if not needle:
                return False
            return needle.casefold() in str(current).casefold()
        return str(current).casefold() == needle.casefold()
    binding = visibility_binding(condition)
    if kind in AXIS_CONDITION_KINDS:
        device = _device_for_binding(binding)
        if device is None or not device.connected or device.disabled:
            return False
        axis_id = int(binding["input_id"])
        axis_map = getattr(device, "axis_id_map", None)
        if axis_map and axis_id not in axis_map:
            return False
        value = _read_axis_sample(binding, axis_id)
        compare = _AXIS_COMPARISONS.get(str(cond.get("axis_operator")), operator.gt)
        return value is not None and math.isfinite(value) and compare(value, normalize_axis_threshold(cond.get("axis_threshold")))
    value = _read_message_button(binding) if kind in VALUE_INPUT_SOURCES else read_button(binding)
    if value is None:
        return False
    when = str(cond.get("when") or "on").casefold()
    return (not value) if when == "off" else bool(value)


def widget_conditions_match(item: dict[str, Any] | None) -> bool:
    """True when the widget's visibility conditions currently pass (or none are set)."""
    if not item:
        return False
    return condition_rule_matches(item.get("visibility"), empty_result=True)


def condition_rule_matches(rule, *, empty_result=False):
    """Evaluate the same expression used for visibility and condition inputs."""
    vis = rule if isinstance(rule, dict) else {}
    conditions = [c for c in (vis.get("conditions") or []) if isinstance(c, dict)]
    configured = [c for c in conditions if visibility_condition_configured(c)]
    if not configured:
        return empty_result
    env = {}
    for cond in conditions:
        letter = normalize_letter(cond.get("letter"))
        if not letter:
            continue
        env[letter] = evaluate_visibility_condition(cond) if visibility_condition_configured(cond) else False
    expression = str(vis.get("expression") or "").strip()
    if not expression:
        letters = [normalize_letter(c.get("letter")) for c in configured]
        expression = default_join_expression(letters, str(vis.get("join") or "all"))
    if not expression:
        return True
    try:
        node = parse_visibility_expression(expression)
    except VisibilityExprError:
        return False
    if node is None:
        return True
    return eval_visibility_node(node, env)


def visibility_rule_configured(item: dict[str, Any] | None) -> bool:
    """True when the widget has at least one visibility condition."""
    if not item:
        return False
    vis = item.get("visibility") or {}
    return any(
        isinstance(cond, dict) and visibility_condition_configured(cond)
        for cond in (vis.get("conditions") or [])
    )


def visibility_rule_signature(item: dict[str, Any] | None) -> tuple:
    """Snapshot of the inputs a visibility rule watches.

    A button, state, mode, or variable change produces a different tuple, which
    drops a manual show/hide override.
    """
    if not item:
        return ()
    vis = item.get("visibility") or {}
    parts = []
    if binding_is_configured(item.get("visibility_binding")):
        parts.append(("visibility_binding", widget_visibility_input_active(item)))
    for cond in vis.get("conditions") or []:
        if not isinstance(cond, dict) or not visibility_condition_configured(cond):
            continue
        letter = str(cond.get("letter") or "")
        kind = str(cond.get("kind") or "mode").casefold()
        try:
            if kind == "variable":
                state = _overlay_variable_current_value(cond)
            else:
                state = bool(read_button(visibility_binding(cond)))
        except Exception:
            state = None
        parts.append((letter, kind, state))
    return tuple(parts)


def _optional_binding_active(binding):
    return not binding_is_configured(binding) or read_toggle_active(binding)


def widget_is_enabled(item: dict[str, Any] | None) -> bool:
    if not item:
        return False
    if "_runtime_enabled" in item:
        return item["_runtime_enabled"]
    return _optional_binding_active(item.get("enabled_binding"))


def widget_visibility_input_active(item: dict[str, Any]) -> bool:
    return _optional_binding_active(item.get("visibility_binding"))


def widget_is_live_visible(item: dict[str, Any] | None, *, ignore_conditions: bool = False) -> bool:
    """True when the widget should appear on the live overlay window."""
    if not item:
        return False
    scene = None
    if not ignore_conditions:
        try:
            from gremlin.ui.obs_overlay import OverlayManager

            scene = OverlayManager().scene
        except Exception:
            pass
    preview = ignore_conditions or (scene is not None and scene.preview_show_all)
    input_active = preview or widget_visibility_input_active(item)
    if "_module_visible" in item:
        return input_active and item["_module_visible"]
    if not preview and scene is not None:
        try:
            forced = scene.active_visibility_override(item)
            if forced is not None:
                return input_active and bool(forced)
        except Exception:
            pass
    return input_active and bool(item.get("visible", True)) and (preview or widget_conditions_match(item))


def widget_accepts_touch(item: dict[str, Any] | None) -> bool:
    if not widget_is_enabled(item) or not widget_is_live_visible(item):
        return False
    if mode := annunciator_button_mode(item):
        return mode != "indicator"
    if item.get("containers"):
        from .widget_outputs import has_widget_output

        if has_widget_output(item):
            return True
    if item.get("_module_value_control"):
        return True
    widget_type = item.get("type")
    if widget_type == "custom_button":
        return True
    if item.get("style", {}).get("web_svg"):
        if widget_type in ("axis_paddle", "axis_encoder") and not binding_is_configured(item.get("binding")):
            return True
        if widget_type == "toggle" and not any(binding_is_configured(switch_binding(item, p)) for p in switch_positions(item)):
            return True
    if widget_type in TAPE_WIDGET_TYPES:
        return False
    if widget_type == "input_display":
        # Virtual keyboard / mouse pad — injects OS key/mouse events while Interactive.
        from .input_display import overlay_keys_from_item

        return bool(overlay_keys_from_item(item))
    if widget_type in NO_BINDING_WIDGET_TYPES:
        return False
    if widget_type in ("stopwatch", "backlit_label", "segment_display", "history"):
        return False
    if widget_type in BUTTON_WIDGET_TYPES:
        if item.get("_module_clickable"):
            return True
        binding = item.get("binding")
        return binding_is_writable(binding) or (widget_type in MOMENTARY_BUTTON_TYPES and not binding_is_configured(binding))
    if widget_type == "hat":
        return virtual_binding_writable(item.get("binding"))
    if widget_is_switch(widget_type):
        bindings = [switch_binding(item, position) for position in switch_positions(item)]
        return any(map(binding_is_writable, bindings)) or (
            widget_type in (*ROCKER_WIDGET_TYPES, *ROTARY_WIDGET_TYPES, *SELECTOR_KNOB_TYPES)
            and not any(map(binding_is_configured, bindings))
        )
    if widget_needs_xyz(widget_type):
        return any(virtual_binding_writable(binding_for_axis(item, axis)) for axis in ("x", "y", "z"))
    if widget_needs_xy(widget_type):
        return virtual_binding_writable(binding_for_axis(item, "x")) or virtual_binding_writable(binding_for_axis(item, "y"))
    return virtual_binding_writable(item.get("binding"))


def write_input_display_key(key, pressed: bool, *, target_hwnd: int | None = None) -> bool:
    """Inject a keyboard or mouse event for an input_display keycap."""
    if key is None:
        return False
    try:
        from gremlin.macro import _send_key_down, _send_key_up
        from gremlin.types import MouseButton
    except Exception as err:
        _warn_once("input-display-import", f"OBS OVERLAY: input_display inject unavailable: {err}")
        return False
    try:
        if target_hwnd is not None and not key.is_mouse:
            if not target_hwnd:
                return False
            import win32con

            from gremlin.keyboard import send_key_target

            flags = win32con.KEYEVENTF_SCANCODE
            if key.is_extended:
                flags |= win32con.KEYEVENTF_EXTENDEDKEY
            if not pressed:
                flags |= win32con.KEYEVENTF_KEYUP
            return send_key_target(target_hwnd, key, flags, link_input=False)
        button = getattr(key, "mouse_button", None)
        # Wheel / double-click: fire on press only (macro treats release as no-op for those).
        if button in (
            MouseButton.WheelUp,
            MouseButton.WheelDown,
            MouseButton.WheelLeft,
            MouseButton.WheelRight,
            MouseButton.DoubleLeft,
            MouseButton.DoubleRight,
            MouseButton.DoubleMiddle,
        ):
            if pressed:
                _send_key_down(key)
            return True
        if pressed:
            _send_key_down(key)
        else:
            _send_key_up(key)
        return True
    except Exception as err:
        _warn_once(f"input-display:{getattr(key, 'name', '?')}", f"OBS OVERLAY: input_display inject failed: {err}")
        return False


def _clamp_axis(value: float) -> float:
    return max(-1.0, min(1.0, float(value)))


def write_axis(binding: dict[str, Any] | None, value: float) -> bool:
    if not virtual_binding_writable(binding):
        return False
    binding = binding or {}
    try:
        axis_id = int(binding.get("input_id") or 0)
    except (TypeError, ValueError):
        axis_id = 0
    vjoy_id, _device = _virtual_target(binding)
    if axis_id <= 0 or not vjoy_id:
        return False
    raw = _clamp_axis(value)
    if binding.get("invert"):
        raw = -raw
    try:
        device = gremlin.joystick_handling.get_output_device(vjoy_id)
        if device is None:
            return False
        device.axis(axis_id).value = raw
        return True
    except Exception as err:
        _warn_once(f"write-axis:{vjoy_id}:{axis_id}", f"OBS OVERLAY: axis write failed: {err}")
        return False


def write_button(binding: dict[str, Any] | None, pressed: bool, *, target_hwnd: int | None = None) -> bool:
    if not binding_is_writable(binding):
        return False
    binding = binding or {}
    source = binding_source(binding)
    if source == "state":
        try:
            state = resolve_overlay_state(binding)
            if state is None:
                return False
            from gremlin.ui import state_device

            state_device.StateData().setValue(state.key, bool(pressed), emit=True, force=True)
            return True
        except Exception as err:
            _warn_once(f"write-state:{binding.get('state_id') or binding.get('state_name')}", f"OBS OVERLAY: state write failed: {err}")
            return False
    if source == "mode":
        _mid, name = resolve_overlay_mode(binding.get("mode_id"), binding.get("mode_name"))
        if name:
            binding["mode_name"] = name
            if _mid:
                binding["mode_id"] = _mid
        if not name:
            return False
        if pressed:
            return _set_profile_mode(name)
        fallback = str(gremlin.shared_state.previous_runtime_mode or "").strip()
        names = {choice[1] for choice in profile_mode_choices()}
        if not fallback or fallback == name or fallback not in names:
            fallback = next((choice[1] for choice in profile_mode_choices() if choice[1] != name), name)
        return _set_profile_mode(fallback)
    if source == "keyboard":
        keys = overlay_keys_from_binding(binding)
        if not keys:
            return False
        ok = False
        for key in keys:
            if write_input_display_key(key, bool(pressed), target_hwnd=target_hwnd):
                ok = True
        return ok
    try:
        input_id = int(binding.get("input_id") or 0)
    except (TypeError, ValueError):
        input_id = 0
    vjoy_id, _device = _virtual_target(binding)
    if not vjoy_id or input_id <= 0:
        return False
    try:
        device = gremlin.joystick_handling.get_output_device(vjoy_id)
        if device is None:
            return False
        device.button(input_id).is_pressed = bool(pressed)
        return True
    except Exception as err:
        _warn_once(f"write-button:{vjoy_id}:{input_id}", f"OBS OVERLAY: button write failed: {err}")
        return False


def toggle_state(binding: dict[str, Any] | None) -> bool | None:
    """Invert a GEX state. Returns the new raw value, or None if it did not write."""
    if binding_source(binding) != "state" or not binding_is_configured(binding):
        return None
    new_value = not read_button(binding or {})
    if write_button(binding, new_value):
        return new_value
    return None


def toggle_mode(binding: dict[str, Any] | None) -> bool | None:
    """Enter the bound mode, or leave it if it is already current."""
    if binding_source(binding) != "mode" or not binding_is_configured(binding):
        return None
    entering = not read_button(binding or {})
    if write_button(binding, entering):
        return entering
    return None


def _switch_position_pressed(binding: dict[str, Any] | None) -> bool:
    if not binding_is_configured(binding):
        return False
    pressed = read_button(binding or {})
    if (binding or {}).get("invert"):
        pressed = not pressed
    return bool(pressed)


_custom_button_state = {}


def _button_state(item):
    design = item["style"]["button_design"]
    key = (design["count"], design["default"], design["guard"], design["start_open"])
    state = _custom_button_state.get(item["id"])
    if state is None or state["config"] != key:
        state = {"config": key, "position": design["default"], "feedback": None, "open": design["start_open"]}
        _custom_button_state[item["id"]] = state
    return design, state


def custom_button_value(item):
    design, state = _button_state(item)
    rows = design["positions"]
    active = [position for position, row in rows.items() if _switch_position_pressed(row["feedback"])]
    if active:
        # Prefer an active non-default position when its return contact overlaps.
        position = next((position for position in active if position != design["default"]), active[0])
        state["feedback"] = position
        if not rows[position]["spring"]:
            state["position"] = position
    else:
        previous = state["feedback"]
        if previous is not None and rows[previous]["spring"]:
            state["position"] = design["default"]
        state["feedback"] = None
        position = state["position"]
    return position, not design["guard"] or state["open"]


def toggle_custom_button_guard(item):
    _, state = _button_state(item)
    state["open"] = not state["open"]
    return custom_button_value(item)


def select_custom_button_position(item, position, target_hwnd=None):
    design, state = _button_state(item)
    state["position"] = position
    rows = design["positions"]
    from .widget_outputs import owns_widget_output, write_widget_button

    # Clear other outputs before asserting the selected output, even when they share a binding.
    for key in (*(key for key in rows if key != position), position):
        binding = rows[key]["touch"]
        if owns_widget_output(item, key) or binding_source(binding) in ("state", "vjoy"):
            write_widget_button(item, key, binding, key == position, target_hwnd=target_hwnd)
    return position, not design["guard"] or state["open"]


# A latching switch holds its last selected position between input edges.
_switch_latch: dict[str, str] = {}
_switch_prev_pressed: dict[str, set[str]] = {}


def set_switch_latch(item: dict[str, Any], position: str):
    """Remember the position chosen on an interactive overlay."""
    if (wid := item.get("id")) and position in switch_positions(item):
        _switch_latch[wid] = position


def _read_latched_switch(item: dict[str, Any], positions: tuple[str, ...] | None = None) -> str:
    widget_type = item["type"]
    positions = positions or switch_positions(item)
    wid = item.get("id")
    pressed = {position for position in positions if _switch_position_pressed(switch_binding(item, position))}
    rising = pressed - _switch_prev_pressed.get(wid, set())
    if wid:
        _switch_prev_pressed[wid] = pressed
    if widget_type == "efis_range_knob" and (wid, "") in rotary_output_active:
        rising = set()
    for position in positions:
        if position in rising:
            set_switch_latch(item, position)
            return position
    fallback = switch_rest_position(widget_type) or positions[0]
    latched = _switch_latch.get(wid)
    return latched if latched in positions else fallback


def read_switch_position(item: dict[str, Any] | None) -> str:
    """Active switch slot, or empty string when idle (spring rest is not lit)."""
    widget_type = (item or {}).get("type")
    if widget_type in LATCHED_SWITCH_TYPES:
        return _read_latched_switch(item)
    rest = switch_rest_position(widget_type)
    for position in switch_positions(widget_type):
        if position == rest:
            continue
        if _switch_position_pressed(switch_binding(item, position)):
            return position
    if rest:
        center = switch_binding(item, rest)
        if binding_is_configured(center) and _switch_position_pressed(center):
            return rest
        # Idle / spring rest — no slot is lit (do not treat rest as "active").
        return ""
    return ""


def write_switch_position(item: dict[str, Any] | None, position: str | None, *, target_hwnd: int | None = None) -> bool:
    """Write one slot on (and the others off) for Interactive overlay use."""
    if not item:
        return False
    widget_type = item.get("type")
    latchable = widget_type in (*ROCKER_WIDGET_TYPES, *SELECTOR_KNOB_TYPES) or (
        widget_type == "toggle" and item.get("style", {}).get("web_svg"))
    slots = switch_positions(item)
    if latchable and position in slots:
        slots = (*(slot for slot in slots if slot != position), position)
    bindings = [(slot, switch_binding(item, slot)) for slot in slots]
    from .widget_outputs import write_widget_button

    wrote = False
    for slot, binding in bindings:
        if write_widget_button(item, slot, binding, slot == position, target_hwnd=target_hwnd):
            wrote = True
    return wrote or (latchable and not any(binding_is_configured(binding) for _, binding in bindings))


_rotary_angles = {}
_rotary_edges = {}
rotary_output_active = set()


def rotary_slot(shaft, direction):
    return f"{shaft}_{direction}" if shaft else direction


def rotate_knob(item, steps=0, shaft="", *, center=False):
    key = item["id"], shaft
    if center:
        _rotary_angles.pop(key, None)
        return 0
    angle = (_rotary_angles.get(key, 0) + steps * ROTARY_DETENT) % 360
    if steps:
        _rotary_angles[key] = angle
    return angle


def rotary_feedback(item, pushed=False, active_shaft="", *, pulled=False):
    if item["type"] == "dual_shaft_knob":
        return rotate_knob(item, shaft="outer"), rotate_knob(item, shaft="inner"), pushed, active_shaft
    selector = OUTER_ROTARY_SELECTORS.get(item["type"])
    if selector or item["type"] in AIRBUS_ROTARY_TYPES:
        position = _switch_latch.get(item["id"], selector[0][0]) if selector else ""
        return rotate_knob(item), pushed, pulled, position
    return rotate_knob(item), pushed


def _read_rotary(item):
    widget_id = item["id"]
    shafts = ("outer", "inner") if item["type"] == "dual_shaft_knob" else ("",)
    for shaft in shafts:
        key = widget_id, shaft
        pressed = {
            direction for direction in ("ccw", "cw")
            if _switch_position_pressed(switch_binding(item, rotary_slot(shaft, direction)))
        }
        edges = pressed - _rotary_edges.get(key, set())
        _rotary_edges[key] = pressed
        if key not in rotary_output_active:
            rotate_knob(item, int("cw" in edges) - int("ccw" in edges), shaft)
    if selector := OUTER_ROTARY_SELECTORS.get(item["type"]):
        positions = tuple(position for position, _ in selector)
        feedback = item.get("binding_y") or {}
        if feedback.get("source") in VALUE_INPUT_SOURCES and binding_is_configured(feedback):
            value = _message_number(_message_argument(feedback))
            if value is not None and value.is_integer() and 0 <= value < len(positions):
                set_switch_latch(item, positions[int(value)])
        else:
            _read_latched_switch(item, positions)
    press_enabled = item["type"] != "thumbwheel" or bool(item["style"].get("thumbwheel_press"))
    return rotary_feedback(
        item,
        pushed=press_enabled and _switch_position_pressed(switch_binding(item, "push")),
        pulled=item["type"] in AIRBUS_ROTARY_TYPES and _switch_position_pressed(switch_binding(item, "pull")),
    )


def write_hat(binding: dict[str, Any] | None, direction: tuple[int, int]) -> bool:
    if not virtual_binding_writable(binding):
        return False
    binding = binding or {}
    try:
        input_id = int(binding.get("input_id") or 0)
    except (TypeError, ValueError):
        input_id = 0
    vjoy_id, device = _virtual_target(binding)
    if not vjoy_id or input_id <= 0:
        return False
    nx, ny = int(direction[0]), int(direction[1])
    if binding.get("invert"):
        nx = -nx
    if binding.get("invert_y"):
        ny = -ny
    try:
        if input_id not in device.get_hat_input_ids():
            return False
        output = gremlin.joystick_handling.get_output_device(vjoy_id)
        if output is None:
            return False
        output.hat(input_id).direction = (nx, ny)
        return True
    except Exception as err:
        _warn_once(f"write-hat:{vjoy_id}:{input_id}", f"OBS OVERLAY: hat write failed: {err}")
        return False


def toggle_follows_level(binding: dict[str, Any] | None) -> bool:
    """True when overlay visibility should track the input (pressed=show, released=hide)."""
    return binding_source(binding) in ("state", "mode")


def read_toggle_active(binding: dict[str, Any] | None) -> bool:
    """True while the assigned toggle input is held / past threshold."""
    if not binding_is_configured(binding):
        return False
    binding = binding or {}
    kind = (binding.get("input_type") or "button").casefold()
    source = (binding.get("source") or "physical").casefold()
    invert = bool(binding.get("invert"))
    if source in VALUE_INPUT_SOURCES and kind != "axis":
        value = _read_message_button(binding)
        return value is not None and value != invert
    if source in ("state", "mode", "condition") or kind in ("state", "mode"):
        value = read_button(binding)
    elif kind == "axis":
        value = read_axis(binding, binding.get("input_id"), invert) >= 0.5
        invert = False
    elif kind == "hat":
        x, y = read_hat(binding)
        value = x != 0 or y != 0
    else:
        value = read_button(binding)
    return (not value) if invert else bool(value)


def _streamdeck_state_look(bridge, device_id: str, page: int) -> tuple:
    """ON/OFF of each state-driven key, so the overlay repaints when a GEX state changes."""
    try:
        from gremlin.ui.streamdeck_surface import appearance_follows_state, appearance_state_is_on

        slots = bridge.overlay_slots(device_id, page)
    except Exception:
        return ()
    look = []
    for slot_key in sorted(slots, key=lambda key: (str(key[0]), int(key[1] or 0), int(key[2] or 0))):
        slot_item = slots.get(slot_key)
        if slot_item is None or not appearance_follows_state(slot_item):
            continue
        try:
            on = bool(appearance_state_is_on(slot_item))
        except Exception:
            on = False
        look.append((slot_key, on))
    return tuple(look)


def _streamdeck_overlay_value(item: dict[str, Any]):
    """Fingerprint so overlay views redraw when the mirrored deck changes."""
    try:
        from gremlin.ui.streamdeck_device import StreamDeckBridge, normalize_page

        bridge = StreamDeckBridge()
        style = item.get("style") or {}
        device_id = bridge.resolve_overlay_device_id(str(style.get("streamdeck_device_id") or ""))
        follow = bool(style.get("streamdeck_follow_page", True))
        if follow:
            page = bridge.get_active_page(device_id) if device_id else 1
        else:
            page = normalize_page(style.get("streamdeck_page") or 1)
        held = tuple(sorted(bridge.held_slot_keys(device_id))) if device_id else ()
        look = _streamdeck_state_look(bridge, device_id, page) if device_id else ()
        connected = bool(device_id and device_id in bridge.devices)
        return (
            device_id,
            page,
            held,
            look,
            connected,
            bridge.overlay_generation(),
            bool(bridge.plugin_is_connected),
        )
    except Exception:
        return ("", 0, (), (), False, 0, False)


def _read_axis_bars(item: dict[str, Any]):
    from .model import axis_display_percent, series_is_centered

    fingerprint = []
    for series in item.get("series") or []:
        if not isinstance(series, dict):
            continue
        series_id = str(series.get("id") or "")
        if not series_id:
            continue
        if not binding_is_configured(series):
            fingerprint.append((series_id, None))
            continue
        raw = read_axis(series, series.get("input_id"), bool(series.get("invert")))
        percent = axis_display_percent(raw, series_is_centered(series))
        fingerprint.append((series_id, round(percent, 2)))
    return tuple(fingerprint)


def _quantize_overlay_value(value):
    """Drop DirectInput noise so still axes do not repaint 60 times a second."""
    if isinstance(value, float):
        return round(value * 200.0) / 200.0
    if isinstance(value, tuple):
        return tuple(_quantize_overlay_value(item) for item in value)
    if isinstance(value, list):
        return [_quantize_overlay_value(item) for item in value]
    return value


def _label_variable_fingerprint(item: dict[str, Any] | None):
    """Resolved label text when it contains %variables%; else None."""
    if not item:
        return None
    label = item.get("label") or ""
    if "%" not in str(label):
        return None
    try:
        from .model import resolve_overlay_text

        return resolve_overlay_text(label)
    except Exception:
        return str(label)


def _message_argument(binding: dict[str, Any]):
    source = binding["source"]
    if source == "custom":
        return (binding.get("_overlay_module_values") or {}).get(binding.get("custom_name"))
    address = str(binding.get(f"{source}_address") or "").strip()
    if not address:
        return None
    try:
        index = int(binding.get(f"{source}_argument", 1)) - 1
        if source == "telemetry":
            args = TelemetryHub().latest(address)
        else:
            from gremlin.ui.osc_device import OscInterface

            interface = OscInterface.instance
            args = interface.latest_message(address) if interface is not None else None
    except (TypeError, ValueError, OverflowError):
        return None
    return args[index] if args is not None and 0 <= index < len(args) else None


def _message_number(value) -> float | None:
    try:
        number = float(value) # @IgnoreException
    except (TypeError, ValueError, OverflowError):
        return None
    return number if math.isfinite(number) else None


def _read_message_button(binding: dict[str, Any]) -> bool | None:
    return _match_message_button(binding, _message_argument(binding))


def _match_message_button(binding: dict[str, Any], value) -> bool | None:
    if value is None:
        return None
    text = str(value).strip().casefold()
    match = str(binding.get(f"{binding['source']}_match") or "").strip().casefold()
    if match:
        return text == match
    number = _message_number(value)
    if number is not None:
        return number != 0
    return text in ("true", "on", "yes")


def _read_tape(item: dict, binding: dict) -> float | None:
    widget_type = item["type"]
    low, high, _, _ = tape_scale(widget_type, item["style"])
    if binding.get("source") in VALUE_INPUT_SOURCES:
        value = _message_number(_message_argument(binding))
        if value is None:
            return None
    elif binding_is_configured(binding):
        axis = read_axis(binding, int(binding["input_id"]), bool(binding.get("invert")))
        value = low + (_clamp_axis(axis) + 1) * 0.5 * (high - low)
    else:
        return None
    return value % 360 if widget_type == "heading_tape" else max(low, min(high, value))


def _read_led_input(binding: dict[str, Any]) -> bool | None:
    source = binding["source"]
    if source in VALUE_INPUT_SOURCES:
        active = _read_message_button(binding)
        if active is None:
            return None
    elif not binding_is_configured(binding):
        return None
    elif source == "state":
        state = resolve_overlay_state(binding)
        if state is None:
            return None
        active = bool(state.value)
    else:
        active = read_button(binding)
    return active != binding["invert"]


def _read_led_inputs(rows: list[dict] | tuple, operation: str = "OR") -> bool | None:
    samples = [
        _read_led_input(row) for row in rows
        if not isinstance(row.get("disabled_binding"), dict) and binding_is_configured(row)
    ]
    if not any(value is not None for value in samples):
        return None
    return combine_boolean_inputs([bool(value) for value in samples], operation)


def _read_led(item: dict[str, Any]) -> tuple[bool, ...]:
    style = item["style"]
    slots = led_lamp_slots(style)
    inputs = item["led_inputs"]
    operations = style.get("led_input_operations") or {}

    def read(slot):
        return _read_led_inputs(inputs.get(slot, ()), operations.get(slot, "OR"))

    if len(slots) != 2:
        return tuple(read(slot) is True for slot in slots)
    shared = read("shared")
    on_slot = "left" if style.get("led_reverse") else "right"
    return tuple(
        read(slot) is True if inputs.get(slot)
        else shared is (slot == on_slot) for slot in slots
    )


def push_button_feedback(item, pressed=None):
    value = _push_button_state(item, pressed)
    if (callback := item.get("_module_lamp_color")) and isinstance(value, tuple):
        down, light = value
        state = "transition" if light == PUSH_BUTTON_TRANSITION else "on" if light else "off"
        if color := callback(state, bool(down)):
            return down, color
    return value


def _push_button_state(item, pressed=None):
    annunciator_mode = annunciator_button_mode(item)
    if pressed is None:
        if annunciator_mode == "toggle":
            from .touch import annunciator_is_latched

            pressed = annunciator_is_latched(item["id"])
        else:
            binding = item.get("binding") or {}
            pressed = bool(read_button(binding)) != bool(binding.get("invert"))
    if not push_button_indicator(item):
        return pressed
    status = item.get("binding_y") or {}
    unbound_light = pressed
    if annunciator_mode == "indicator":
        pressed = False
    if not binding_is_configured(status):
        return pressed, unbound_light
    transitions = status.get("transition_values")
    colors = item["style"].get("annunciator_state_colors") if annunciator_mode else None
    if status.get("source") in VALUE_INPUT_SOURCES and (annunciator_mode or (isinstance(transitions, str) and transitions.strip())):
        value = _message_argument(status)
        if value is None:
            return pressed, False
        state = str(value).strip().casefold()
        if isinstance(transitions, str) and state in (word.strip().casefold() for word in transitions.split(",") if word.strip()):
            return pressed, PUSH_BUTTON_TRANSITION
        if isinstance(colors, dict) and state in colors and isinstance(colors[state], str):
            return pressed, colors[state]
        if annunciator_mode and not status.get(f"{status['source']}_match") and not status.get("invert"):
            # Named lamp states supplement ordinary on/off and numeric bindings.
            name = state.replace("_", " ").replace("-", " ").removeprefix("lit ")
            if name in ANNUNCIATOR_COLORS:
                return pressed, ANNUNCIATOR_COLORS[name]
        return pressed, _match_message_button(status, value) != bool(status.get("invert"))
    return pressed, bool(_read_led_input(status))


def _read_segment_display(item, binding):
    from .model import resolve_overlay_text
    from .segments import format_segment_value, segment_count, segment_decimals, segment_min_digits

    style = item.get("style") or {}
    power = item.get("binding_y") or {}
    powered = _read_led_input(power) if binding_is_configured(power) else style.get("segment_power_default", True)
    if not powered:
        return None

    source = binding.get("source")
    if style.get("segment_bitmask") and source == "telemetry" and binding_is_configured(binding):
        args = TelemetryHub().latest(binding["telemetry_address"])
        count = segment_count(style)
        if args is not None and len(args) == count and all(type(mask) is int and 0 <= mask <= 255 for mask in args):
            return tuple(args)
        return None
    if source in VALUE_INPUT_SOURCES and binding_is_configured(binding):
        value = _message_argument(binding)
    elif source == "state" and binding_is_configured(binding):
        state = resolve_overlay_state(binding)
        value = state.value if state is not None else None
    else:
        value = resolve_overlay_text(item.get("label"))
    # Preserve the source type for browser interpolation. Numeric-looking text
    # (for example a transponder code) must keep its original formatting.
    if (style.get("web_smooth") or style.get("web_whole")) and type(value) in (int, float) and math.isfinite(value):
        return value
    return format_segment_value(value, segment_decimals(style), segment_min_digits(style))


def read_gauge_input(binding: dict[str, Any]) -> float | None:
    source = binding.get("source")
    if source in VALUE_INPUT_SOURCES:
        return _message_number(_message_argument(binding))
    if source in ("physical", "vjoy") and binding_is_configured(binding):
        device = _device_for_binding(binding)
        if device is not None and device.connected and not device.disabled:
            return read_axis(binding, binding["input_id"], bool(binding.get("invert")))
    return None


def read_widget_value(item: dict[str, Any], *, now=None):
    """Return the live value used by a widget: float, (x,y), bool, or hat tuple."""
    widget_type = item.get("type")
    if widget_type == "custom_button":
        return custom_button_value(item)
    if widget_type == "history":
        from .graph_track import HistoryOverlayTracker

        binding = item.get("binding") or {}
        source = binding.get("source")
        if source == "state":
            state = resolve_overlay_state(binding)
            value = _message_number(state.value) if state is not None else None
        else:
            value = read_gauge_input(binding)
            if value is not None and source in VALUE_INPUT_SOURCES and binding.get("invert"):
                value = -value
        return HistoryOverlayTracker().sample(item, value, now=now)
    if widget_type == "custom_gauge":
        return gauge_values(item["style"]["gauge"], read_gauge_input)
    if widget_type == "led":
        return _read_led(item)
    binding = item.get("binding") or {}
    if widget_type == "axis_fader" and not binding_is_configured(binding):
        from .widget_outputs import fader_output_value

        output = fader_output_value(item.get("id"))
        if output is not None:
            return output
    if widget_type == "segment_display":
        return _read_segment_display(item, binding)
    if widget_type == "gps_button" or push_button_indicator(item):
        return push_button_feedback(item)
    if widget_type in TAPE_WIDGET_TYPES:
        return _read_tape(item, binding)
    invert = bool(binding.get("invert"))
    if widget_type == "backlit_label":
        if not binding_is_configured(binding):
            return bool((item.get("style") or {}).get("backlight_default", True))
        return bool(read_button(binding)) != invert
    if widget_type in ("label", "panel", "shape", "image"):
        if widget_type == "label" and (item.get("style") or {}).get("show_current_mode"):
            return current_profile_mode()
        return _label_variable_fingerprint(item)
    if widget_type == "application":
        from .app_view import ApplicationViewTracker

        return ApplicationViewTracker().sample(item)
    if widget_type == "streamdeck":
        return _streamdeck_overlay_value(item)
    if widget_type == "browser":
        style = item.get("style") or {}
        return (
            str(style.get("url") or ""),
            str(style.get("browser") or "default"),
            bool(style.get("show_url_bar", True)),
            bool(style.get("show_scrollbars", True)),
        )
    if widget_type == "efb":
        style = item.get("style") or {}
        buttons = style.get("section_buttons") or ()
        favorites = style.get("favorites") or ()
        return (
            str(style.get("efb_root") or ""),
            str(style.get("system") or "Stanton"),
            str(style.get("section_id") or "sfd"),
            str(style.get("discord_url") or ""),
            tuple(str(p) for p in favorites),
            tuple(
                (str(b.get("id") or ""), str(b.get("label") or ""), str(b.get("path") or ""))
                for b in buttons
                if isinstance(b, dict)
            ),
        )
    if widget_type == "remote_view":
        from gremlin.remote_video import RemoteVideoHub

        try:
            client_id = int((item.get("style") or {}).get("remote_client_id") or 0)
        except (TypeError, ValueError):
            client_id = 0
        return RemoteVideoHub().generation(client_id) if client_id else 0
    if widget_type == "axis_mouse":
        from .mouse_track import MouseOverlayTracker

        return MouseOverlayTracker().sample(item)
    if widget_type == "axis_graph":
        from .graph_track import GraphOverlayTracker

        return GraphOverlayTracker().sample(item)
    if widget_type == "axis_bars":
        return _read_axis_bars(item)
    if widget_type == "sys_stats":
        from .sys_stats import sample_counter_widget

        return sample_counter_widget(item)
    if widget_type == "stopwatch":
        from .stopwatch_track import StopwatchOverlayTracker

        return StopwatchOverlayTracker().sample(item)
    if widget_type == "ocr":
        from .ocr_track import OcrOverlayTracker

        return OcrOverlayTracker().sample(item)
    if widget_type == "input_display":
        from .input_display import KeyboardMouseTracker

        return KeyboardMouseTracker().sample(item)
    if widget_type in BUTTON_WIDGET_TYPES:
        from .model import button_appearance_mode, button_appearance_state_name

        if button_appearance_mode(item) == "state":
            name = button_appearance_state_name(item)
            if not name:
                return False
            try:
                from gremlin.ui import state_device

                return bool(state_device.StateData().getValue(name))
            except Exception as err:
                _warn_once(f"appearance_state:{name}", f"OBS OVERLAY: appearance state read failed: {err}")
                return False
        pressed = read_button(binding)
        return (not pressed) if invert else pressed
    if widget_type == "hat":
        x, y = read_hat(binding)
        if invert:
            x = -x
        if bool(binding.get("invert_y")):
            y = -y
        return (x, y)
    if widget_type in ROTARY_WIDGET_TYPES:
        return _read_rotary(item)
    if widget_is_switch(widget_type):
        return read_switch_position(item)
    if widget_needs_xyz(widget_type):
        axes = []
        for axis_name in ("x", "y", "z"):
            axis_bind = binding_for_axis(item, axis_name)
            axes.append(read_axis(axis_bind, axis_bind.get("input_id"), bool(axis_bind.get("invert"))))
        return tuple(axes)
    if widget_needs_xy(widget_type):
        x_bind = binding_for_axis(item, "x")
        y_bind = binding_for_axis(item, "y")
        x = read_axis(x_bind, x_bind.get("input_id"), bool(x_bind.get("invert")))
        y = read_axis(y_bind, y_bind.get("input_id"), bool(y_bind.get("invert")))
        return (x, y)
    return read_axis(binding, binding.get("input_id"), invert)


def _meter_uses_hardware(item):
    from .sys_stats import uses_hardware_stat

    return any(
        (ref.get("source") or ref.get("kind")) == "telemetry"
        and str(ref.get("telemetry_address") or "").casefold().startswith("/hardware/")
        for binding in _iter_widget_references(item, active_led_only=True)
        for ref in _binding_references(binding, include_disabled=False)
    ) or any(uses_hardware_stat(entry) for entry in item.get("stats") or ())


@SingletonDecorator
class OverlayValueBus(QtCore.QObject):
    """Live physical, virtual and state values for overlay widgets.

    Steady ~30 Hz DirectInput poll. Per-event UI callbacks are not used:
    HID packets from every device starve Qt's paint timer and look worse.
    """

    values_changed = QtCore.Signal(object)
    POLL_INTERVAL_MS = 33  # ~30 Hz

    def __init__(self):
        super().__init__()
        self._refcount = 0
        self._connected = False
        self._poll = QtCore.QTimer(self)
        self._poll.setTimerType(QtCore.Qt.TimerType.CoarseTimer)
        self._poll.setInterval(self.POLL_INTERVAL_MS)
        self._poll.timeout.connect(self.refresh)
        self._gauge_timer = QtCore.QTimer(self)
        self._gauge_timer.setTimerType(QtCore.Qt.TimerType.PreciseTimer)
        self._gauge_timer.setInterval(NEEDLE_FRAME_MS)
        self._gauge_timer.timeout.connect(self._animate_gauges)
        self._moving_gauges: set[str] = set()
        self._cache: dict[str, Any] = {}
        self._meter_polls: dict[str, tuple[int, float]] = {}
        self._gauge_motion: dict[str, GaugeNeedleMotion] = {}
        self._hardware_poll_ms = METER_POLL_DEFAULT_MS
        self._visible_cache: dict[str, bool] = {}
        self._enabled_cache: dict[str, bool] = {}
        self._label_cache: dict[str, Any] = {}
        self._locked: set[str] = set()
        self._widget_sources: dict[int, list[dict[str, Any]]] = {}
        self._streamdeck_hooked = False
        self._streamdeck_bridge = None
        self._refresh_queued = False
        self._emit_all = False
        app = QtWidgets.QApplication.instance()
        if app is not None and QtCore.QThread.currentThread() is not app.thread():
            self.moveToThread(app.thread())

    def attach(self, widgets: list[dict[str, Any]] | None = None, source=None):
        self.set_widgets(widgets if widgets is not None else [], source=source)
        self._refcount += 1
        if self._refcount == 1:
            self._connect()
        self.refresh()

    def detach(self, source=None):
        if source is not None:
            self._widget_sources.pop(id(source), None)
        self._refcount = max(0, self._refcount - 1)
        if self._refcount == 0:
            # Last live listener — flush any pending counter tallies to the sidecar.
            try:
                from gremlin.ui.obs_overlay import OverlayManager

                from .sys_stats import ManualCounterTracker

                tracker = ManualCounterTracker()
                scene = OverlayManager().scene
                dirty = tracker.take_persist_dirty()
                if tracker.sync_into_scene(scene):
                    dirty = True
                if dirty:
                    scene._dirty = True
                    scene.save_to_profile()
            except Exception:
                pass
            self._widget_sources.clear()
            self._disconnect()

    def set_widgets(self, widgets: list[dict[str, Any]], source=None):
        key = id(source) if source is not None else 0
        self._widget_sources[key] = widgets or []
        for item in widgets or ():
            self._meter_polls.pop(item.get("id"), None)

    def _iter_widgets(self):
        seen: set[str] = set()
        for widgets in self._widget_sources.values():
            for item in widgets or []:
                widget_id = item.get("id")
                if not widget_id or widget_id in seen:
                    continue
                seen.add(widget_id)
                yield item

    def _connect(self):
        if self._connected:
            return
        # Timer poll is enough for axes/buttons/states. Extra DirectInput/state
        # callbacks used to run a second full refresh in the same frame.
        self._hook_streamdeck(True)
        self._poll.start()
        self._connected = True

    def _disconnect(self):
        if not self._connected:
            return
        from .graph_track import HistoryOverlayTracker

        HistoryOverlayTracker().retain(set())
        for widget_id in self._meter_polls:
            self._cache.pop(widget_id, None)
        self._meter_polls.clear()
        self._gauge_motion.clear()
        self._moving_gauges.clear()
        self._gauge_timer.stop()
        self._set_hardware_poll_interval(METER_POLL_DEFAULT_MS)
        self._hook_streamdeck(False)
        self._poll.stop()
        self._connected = False

    def _hook_streamdeck(self, enable: bool):
        if enable == self._streamdeck_hooked:
            return
        try:
            from gremlin.ui.streamdeck_device import StreamDeckBridge

            bridge = StreamDeckBridge()
        except Exception:
            return
        if enable:
            try:
                bridge.devices_changed.connect(self._on_streamdeck_event)
                bridge.virtual_page_changed.connect(self._on_streamdeck_event)
                bridge.inputs_changed.connect(self._on_streamdeck_event)
                bridge.slot_pressed.connect(self._on_streamdeck_event)
            except Exception:
                return
            self._streamdeck_bridge = bridge
            self._streamdeck_hooked = True
            return
        try:
            if self._streamdeck_bridge is not None:
                self._streamdeck_bridge.devices_changed.disconnect(self._on_streamdeck_event)
                self._streamdeck_bridge.virtual_page_changed.disconnect(self._on_streamdeck_event)
                self._streamdeck_bridge.inputs_changed.disconnect(self._on_streamdeck_event)
                self._streamdeck_bridge.slot_pressed.disconnect(self._on_streamdeck_event)
        except Exception:
            pass
        self._streamdeck_bridge = None
        self._streamdeck_hooked = False

    def _on_streamdeck_event(self, *args):
        """Stream Deck paint reads live bridge state; force every overlay view to redraw."""
        self._emit_all = True
        self.refresh()

    def _set_hardware_poll_interval(self, interval_ms):
        if self._hardware_poll_ms != interval_ms:
            from gremlin.telemetry.hardware_telemetry import set_overlay_poll_interval

            set_overlay_poll_interval(interval_ms)
            self._hardware_poll_ms = interval_ms

    def _read_meter(self, item, interval_ms, now, *, manual_counter=False):
        widget_id = item["id"]
        interval, sampled_at = self._meter_polls.get(widget_id, (0, 0.0))
        if interval != interval_ms or now >= sampled_at + interval_ms / 1000 or widget_id not in self._cache:
            self._meter_polls[widget_id] = (interval_ms, now)
            sample = read_widget_value(item, now=now)
            # Readouts need the original precision at the configured polling rate.
            if item["type"] in ("segment_display", "sys_stats"):
                return sample
            return _quantize_overlay_value(sample)
        value = self._cache[widget_id]
        if manual_counter:
            from .sys_stats import sample_counter_widget

            value = sample_counter_widget(item, cached_rows=value)
        return value

    def refresh(self, *args):
        # Poll timer and DirectInput reads belong on this QObject's thread.
        # Do not InvokeUiMethod here: that allocates a QObject every 16 ms.
        if QtCore.QThread.currentThread() is not self.thread():
            if self._refresh_queued:
                return
            self._refresh_queued = True
            QtCore.QTimer.singleShot(0, self, self.refresh)
            return
        self._refresh_queued = False
        if not alive(self):
            return
        try:
            from gremlin.ui.obs_overlay import OverlayManager

            if OverlayManager().scene.tick_variable_resets():
                self._emit_all = True
        except Exception:
            pass
        from gremlin.remote_video import RemoteVideoHub

        from .app_view import ApplicationViewTracker
        from .blink import OverlayBlinkTracker, widget_blink_is_armed
        from .graph_track import GraphOverlayTracker, HistoryOverlayTracker
        from .input_display import KeyboardMouseTracker
        from .mouse_track import MouseOverlayTracker
        from .stopwatch_track import StopwatchOverlayTracker
        from .sys_stats import ManualCounterTracker, normalize_stat

        blink_tracker = OverlayBlinkTracker()
        changed_ids = []
        mouse_ids = set()
        graph_keys = set()
        history_ids = set()
        stopwatch_ids = set()
        ocr_ids = set()
        input_display_ids = set()
        manual_ids = set()
        remote_ids = set()
        application_ids = set()
        meter_ids = set()
        gauge_ids = set()
        moving_gauges = set()
        hardware_interval_ms = METER_POLL_DEFAULT_MS
        now = monotonic()
        for item in self._iter_widgets():
            widget_id = item.get("id")
            widget_type = item.get("type")
            if widget_type == "axis_mouse" and widget_id:
                mouse_ids.add(widget_id)
            if widget_type == "axis_graph" and widget_id:
                for series in item.get("series") or []:
                    sid = str((series or {}).get("id") or "")
                    if sid:
                        graph_keys.add((widget_id, sid))
            if widget_type == "history" and widget_id:
                history_ids.add(widget_id)
            if widget_type == "stopwatch" and widget_id:
                stopwatch_ids.add(widget_id)
            if widget_type == "ocr" and widget_id:
                ocr_ids.add(widget_id)
            if widget_type == "input_display" and widget_id:
                input_display_ids.add(widget_id)
            manual_counter = False
            if widget_type == "sys_stats" and widget_id:
                for entry in item.get("stats") or []:
                    if normalize_stat(entry.get("stat")) == "manual":
                        sid = str(entry.get("id") or "")
                        manual_ids.add(f"{widget_id}:{sid}")
                        manual_counter = True
            if widget_type == "application" and widget_id:
                application_ids.add(widget_id)
            if widget_type == "remote_view":
                try:
                    cid = int((item.get("style") or {}).get("remote_client_id") or 0)
                except (TypeError, ValueError):
                    cid = 0
                if cid:
                    remote_ids.add(cid)
            if widget_type in METER_POLL_WIDGET_TYPES:
                meter_ids.add(widget_id)
                interval_ms = meter_poll_interval_ms(item)
                if interval_ms < hardware_interval_ms and _meter_uses_hardware(item):
                    hardware_interval_ms = interval_ms
                value = self._read_meter(item, interval_ms, now, manual_counter=manual_counter)
            elif widget_id not in self._locked:
                value = _quantize_overlay_value(read_widget_value(item))
            elif push_button_indicator(item):
                value = push_button_feedback(item, pressed=True)
            else:
                value = self._cache.get(widget_id)
            needle_dirty = False
            live = widget_is_live_visible(item)
            enabled = widget_is_enabled(item)
            if widget_type == "custom_gauge":
                gauge_ids.add(widget_id)
                motion = self._gauge_motion.get(widget_id)
                if motion is None:
                    motion = self._gauge_motion[widget_id] = GaugeNeedleMotion()
                if not live:
                    motion.step(now)
                needle_dirty = motion.set_target(item["style"]["gauge"], value, now)
                if live and motion.moving:
                    moving_gauges.add(widget_id)
            label_fp = _label_variable_fingerprint(item)
            blink_dirty = False
            if widget_blink_is_armed(item):
                blink_dirty = blink_tracker.observe(item, value)
            if (
                self._cache.get(widget_id) != value
                or self._label_cache.get(widget_id) != label_fp
                or self._visible_cache.get(widget_id) != live
                or self._enabled_cache.get(widget_id) != enabled
                or (live and needle_dirty)
                or blink_dirty
            ):
                self._cache[widget_id] = value
                self._label_cache[widget_id] = label_fp
                self._visible_cache[widget_id] = live
                self._enabled_cache[widget_id] = enabled
                changed_ids.append(widget_id)
        for widget_id in self._meter_polls.keys() - meter_ids:
            del self._meter_polls[widget_id]
        for widget_id in self._gauge_motion.keys() - gauge_ids:
            del self._gauge_motion[widget_id]
        self._moving_gauges = moving_gauges
        if not moving_gauges:
            self._gauge_timer.stop()
        elif self._connected and not self._gauge_timer.isActive():
            self._gauge_timer.start()
        self._set_hardware_poll_interval(hardware_interval_ms)
        MouseOverlayTracker().retain(mouse_ids)
        GraphOverlayTracker().retain(graph_keys)
        HistoryOverlayTracker().retain(history_ids)
        StopwatchOverlayTracker().retain(stopwatch_ids)
        from .ocr_track import OcrOverlayTracker

        OcrOverlayTracker().retain(ocr_ids)
        KeyboardMouseTracker().retain(input_display_ids)
        ManualCounterTracker().retain(manual_ids)
        ApplicationViewTracker().retain(application_ids)
        RemoteVideoHub().retain(remote_ids)
        if ManualCounterTracker().take_persist_dirty():
            self._persist_manual_counters()
        if self._emit_all:
            self._emit_all = False
            self.values_changed.emit([])
        elif changed_ids:
            self.values_changed.emit(changed_ids)

    def gauges_animating(self, widget_ids):
        return bool(self._moving_gauges) and not self._moving_gauges.isdisjoint(widget_ids)

    def _animate_gauges(self):
        now = monotonic()
        changed_ids = []
        for widget_id in tuple(self._moving_gauges):
            motion = self._gauge_motion[widget_id]
            if motion.step(now):
                changed_ids.append(widget_id)
            if not motion.moving:
                self._moving_gauges.discard(widget_id)
        if not self._moving_gauges:
            self._gauge_timer.stop()
        if changed_ids:
            self.values_changed.emit(changed_ids)

    def _persist_manual_counters(self):
        """Copy manual tallies into the scene and write the profile JSON sidecar."""
        try:
            from gremlin.ui.obs_overlay import OverlayManager

            from .sys_stats import ManualCounterTracker

            scene = OverlayManager().scene
            ManualCounterTracker().sync_into_scene(scene)
            scene._dirty = True
            # Counters are runtime state — persist immediately so a crash/quit
            # does not lose tallies. Designer layout still waits for profile save.
            if not scene.save_to_profile():
                import logging

                logging.getLogger("system").warning(
                    "OBS OVERLAY: manual counter changed but profile sidecar was not written"
                )
        except Exception as err:
            try:
                import logging

                logging.getLogger("system").warning(f"OBS OVERLAY: manual counter persist failed: {err}")
            except Exception:
                pass

    def value_for(self, item: dict[str, Any]):
        widget_id = item.get("id")
        is_meter = item.get("type") in METER_POLL_WIDGET_TYPES
        if widget_id in self._cache and (not is_meter or widget_id in self._meter_polls):
            return self._cache[widget_id]
        if is_meter:
            value = self._read_meter(item, meter_poll_interval_ms(item), monotonic())
        else:
            value = _quantize_overlay_value(read_widget_value(item))
        self._cache[widget_id] = value
        self._visible_cache[widget_id] = widget_is_live_visible(item)
        return value

    def paint_value_for(self, item: dict[str, Any]):
        value = self.value_for(item)
        if item.get("type") == "custom_gauge":
            gauge = item["style"]["gauge"]
            motion = self._gauge_motion.get(item["id"])
            if (
                motion is not None and gauge["needle_motion"] == "smooth"
                and motion.layout == gauge["layout"] and len(motion.positions) == len(gauge["needles"])
            ):
                return GaugeReading(value, motion.positions)
        return value

    def poke(self, widget_id: str, value, lock: bool = False):
        """Push a value immediately so paint does not wait for the next poll."""
        if not widget_id:
            return
        if QtCore.QThread.currentThread() is not self.thread():
            on_ui(self, self.poke, widget_id, value, lock)
            return
        if lock:
            self._locked.add(widget_id)
        quantized = _quantize_overlay_value(value)
        if self._cache.get(widget_id) == quantized:
            return
        self._cache[widget_id] = quantized
        self.values_changed.emit([widget_id])

    def unlock(self, widget_id: str | None):
        if widget_id:
            self._locked.discard(widget_id)
