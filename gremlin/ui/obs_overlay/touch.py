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

"""Live overlay touch / mouse → virtual device and GEX state writes."""

from __future__ import annotations

import logging
from collections import deque
from time import monotonic
from typing import Any

from PySide6 import QtCore
from shiboken6 import Shiboken

from .bindings import (
    binding_for_axis,
    binding_is_configured,
    binding_is_writable,
    binding_source,
    custom_button_value,
    push_button_feedback,
    read_widget_value,
    rotary_feedback,
    rotary_output_active,
    rotary_slot,
    rotate_knob,
    select_custom_button_position,
    set_switch_latch,
    toggle_custom_button_guard,
    toggle_mode,
    toggle_state,
    widget_accepts_touch,
    widget_is_enabled,
    widget_is_live_visible,
    widget_needs_xy,
    widget_needs_xyz,
    write_axis,
    write_button,
    write_hat,
    write_input_display_key,
    write_switch_position,
)
from .custom_button import button_hit
from .model import (
    AIRBUS_ROTARY_TYPES,
    BUTTON_WIDGET_TYPES,
    LATCHED_SWITCH_TYPES,
    MOMENTARY_BUTTON_TYPES,
    OUTER_ROTARY_SELECTORS,
    ROCKER_WIDGET_TYPES,
    ROTARY_DETENT,
    ROTARY_WIDGET_TYPES,
    SELECTOR_KNOB_TYPES,
    THUMBWHEEL_TYPES,
    annunciator_button_mode,
    is_interactive_overlay,
    is_websocket_mode,
    push_button_indicator,
    switch_binding,
    switch_positions,
    switch_rest_position,
    web_button_target,
    widget_is_switch,
)
from .button_sounds import play_state
from .widgets import knob_hot_zone, knob_pointer, value_from_point

syslog = logging.getLogger("system")
SPRING_TYPES = ("axis_stick_square", "axis_stick_circle", "axis_crosshair", "hat")
_GUARD_DOUBLE_TAP_SECONDS = 0.5
_latched_annunciators = {}


def annunciator_is_latched(widget_id):
    return widget_id in _latched_annunciators


from .widget_outputs import (
    PRIMARY,
    dispatch_widget_output,
    has_widget_output,
    owns_widget_output,
)


def write_widget_button(item, channel, binding, active, *, target_hwnd=None):
    if owns_widget_output(item, channel):
        return dispatch_widget_output(item, channel, active, target_hwnd=target_hwnd)
    return write_button(binding, active != bool(binding.get("invert")), target_hwnd=target_hwnd)


def write_widget_axis(item, channel, binding, value):
    if owns_widget_output(item, channel):
        return dispatch_widget_output(item, channel, value)
    return write_axis(binding, value)


class OverlayTouchHandler:
    """Tracks pointer grabs on the live overlay and writes virtual devices / states."""

    def __init__(self, view):
        self.view = view
        self._grabs: dict[object, dict[str, Any]] = {}
        self._guard_tap = None
        self._button_pulse_queue = {}
        self._held_button_pulses = {}
        self._logged_ignore = False
        self._keyboard_hwnd = 0
        self._missing_keyboard_target = None

    def _keyboard_target(self) -> int | None:
        canvas = self.view.page_canvas
        title = canvas.get("web_keyboard_window_title") or ""
        exe = canvas.get("web_keyboard_window_exe") or ""
        if not is_websocket_mode(canvas) or not (title or exe):
            return None

        from .app_view import resolve_application_hwnd

        self._keyboard_hwnd = resolve_application_hwnd(title, exe, self._keyboard_hwnd)
        if self._keyboard_hwnd:
            self._missing_keyboard_target = None
        elif self._missing_keyboard_target != (title, exe):
            self._missing_keyboard_target = (title, exe)
            syslog.warning("OBS OVERLAY: Web keyboard target %s is unavailable", exe or title)
        return self._keyboard_hwnd

    def enabled(self) -> bool:
        # Mouse repositioning on the live overlay temporarily suspends interactive writes.
        if getattr(self.view.scene, "mouse_reposition_enabled", False):
            return False
        return bool(getattr(self.view, "touch_output", False)) and is_interactive_overlay(self.view.page_canvas)

    def _ignore(self, reason: str):
        if self._logged_ignore:
            return
        self._logged_ignore = True
        syslog.warning(
            f"OBS OVERLAY: touch ignored ({reason}). "
            "Check Interactive on the Overlay/Web toolbar, then click the live overlay window (not the designer)."
        )

    def press(self, pointer_id, scene_pos: QtCore.QPointF, *, pull=False, gesture_source=None) -> bool:
        if not self.enabled() or pointer_id in self._grabs:
            if not self.enabled():
                self._ignore("Interactive is off")
            return False
        first_tap, self._guard_tap = self._guard_tap, None
        item = self.view.scene.hit_test(scene_pos.x(), scene_pos.y(), self.view.page_id, live=True)
        if pull and (not item or item["type"] not in AIRBUS_ROTARY_TYPES):
            return False
        page_link = item and is_websocket_mode(self.view.page_canvas) and web_button_target(item)
        if not widget_is_enabled(item):
            return False
        annunciator_mode = annunciator_button_mode(item)
        if annunciator_mode == "indicator":
            return False
        if not page_link and not widget_accepts_touch(item):
            self._ignore(f"{item.get('type')} is not bound to a writable input (virtual devices, state, mode, or keyboard)")
            return False
        if any(grab.get("item_id") == item["id"] for grab in self._grabs.values()):
            # Allow multiple fingers on different input_display keys of the same widget.
            if item.get("type") != "input_display":
                return False
        widget_type = item.get("type")
        grab = {"item_id": item["id"], "type": widget_type, "held": False}
        if annunciator_mode and (not item.get("_module_clickable") or item["style"].get("svg_annunciator")):
            grab["lamp_click"] = item.get("_module_clickable")
            self._grabs[pointer_id] = grab
            if self._press_annunciator(item, grab, annunciator_mode, page_link):
                if annunciator_mode == "toggle":
                    play_state(item, "on" if annunciator_is_latched(item["id"]) else "off")
                else:
                    play_state(item, "pressed")
                    grab["release_sound"] = "released"
                return True
            self._grabs.pop(pointer_id, None)
            return False
        if widget_type == "custom_button":
            design = item["style"]["button_design"]
            current, opened = custom_button_value(item)
            position = button_hit(item, scene_pos)
            grab["kind"] = "custom_button"
            if position == "guard":
                if gesture_source is None:
                    gesture_source = pointer_id[0] if isinstance(pointer_id, tuple) else pointer_id
                key = (item["id"], gesture_source)
                previous_at = first_tap[1] if first_tap and first_tap[0] == key else None
                grab.update(kind="custom_guard", guard_key=key, pressed_at=monotonic(), previous_at=previous_at)
            elif opened:
                spring = design["positions"][position]["spring"]
                if design["count"] == 1 and not spring and current == position:
                    position = design["default"]
                target = self._keyboard_target()
                self._poke(item, select_custom_button_position(item, position, target))
                play_state(item, position)
                binding = design["positions"][position]["touch"]
                if not owns_widget_output(item, position) and binding_source(binding) == "keyboard" and target != 0:
                    if write_button(binding, True, target_hwnd=target):
                        grab["button_key"] = (dict(binding), target)
                if spring:
                    grab["return_button"] = (item, design["default"], target)
                    grab["release_sound"] = design["default"]
                elif owns_widget_output(item, position) and binding_source(binding) == "keyboard":
                    grab["mapped_output"] = (item, position, target)
            self._grabs[pointer_id] = grab
            return True
        if item.get("_module_value_control"):
            grab["kind"] = "module_value"
            self._grabs[pointer_id] = grab
            if self._apply_module_value(item, grab, scene_pos):
                return True
            self._grabs.pop(pointer_id, None)
            return False
        if widget_type == "input_display":
            key = value_from_point(item, scene_pos.x(), scene_pos.y())
            if key is None:
                return False
            # One finger per key lookup.
            from .input_display import key_lookup

            lookup = key_lookup(key)
            if any(g.get("kind") == "input_display" and g.get("lookup") == lookup for g in self._grabs.values()):
                return False
            target = self._keyboard_target() if not key.is_mouse else None
            if owns_widget_output(item, lookup):
                if not dispatch_widget_output(item, lookup, True, target_hwnd=target):
                    return False
                grab["mapped_output"] = (item, lookup, target)
            elif not write_input_display_key(key, True, target_hwnd=target):
                return False
            grab["kind"] = "input_display"
            grab["held"] = True
            grab["key"] = key
            grab["keyboard_target"] = target
            grab["lookup"] = lookup
            self._grabs[pointer_id] = grab
            self._poke_input_display(item)
            return True
        if widget_type in BUTTON_WIDGET_TYPES:
            binding = item.get("binding") or {}
            from .model import button_appearance_mode

            appearance_follows_press = (
                widget_type == "gps_button"
                or push_button_indicator(item) is not None
                or button_appearance_mode(item) == "press"
            )
            source = binding_source(binding)
            if has_widget_output(item, PRIMARY):
                target = self._keyboard_target()
                dispatch_widget_output(item, PRIMARY, True, target_hwnd=target)
                grab["mapped_output"] = (item, PRIMARY, target)
            if item.get("_module_clickable"):
                grab["kind"] = "module_button"
                self._poke(item, True)
            elif page_link or owns_widget_output(item, PRIMARY) or (widget_type in MOMENTARY_BUTTON_TYPES and not binding_is_configured(binding)):
                grab["kind"] = "visual_button"
                self._poke(item, True)
            elif source == "state":
                if toggle_state(binding) is None:
                    return False
                grab["kind"] = "state"
                self._poke(item, True if widget_type in MOMENTARY_BUTTON_TYPES else read_widget_value(item))
            elif source == "mode":
                if toggle_mode(binding) is None:
                    return False
                grab["kind"] = "mode"
                self._poke(item, True if widget_type in MOMENTARY_BUTTON_TYPES else read_widget_value(item))
            else:
                invert = bool(binding.get("invert"))
                down = not invert
                target = self._keyboard_target() if source == "keyboard" else None
                if not write_button(binding, down, target_hwnd=target):
                    return False
                grab["kind"] = "button"
                grab["held"] = True
                grab["up_value"] = invert
                grab["keyboard_target"] = target
                # State-driven look must not flash with the finger press.
                self._poke(item, True if appearance_follows_press else read_widget_value(item))
        elif widget_type in ROTARY_WIDGET_TYPES:
            angle, radius = knob_pointer(item, scene_pos.x(), scene_pos.y())
            zone = "pull" if pull else knob_hot_zone(item, radius, angle)
            if zone is None or zone == "center":
                return False
            selector_positions = tuple(position for position, _ in OUTER_ROTARY_SELECTORS.get(widget_type, ()))
            if zone in ("push", "pull", *selector_positions):
                binding = switch_binding(item, zone)
                target = self._keyboard_target()
                if write_widget_button(item, zone, binding, True, target_hwnd=target):
                    grab["rotary_output"] = (item, zone, binding, target)
                if zone in selector_positions:
                    set_switch_latch(item, zone)
                grab["kind"] = "rotary_control"
                self._poke(item, rotary_feedback(item, pushed=zone == "push", pulled=zone == "pull"))
            else:
                grab.update(kind="rotary", shaft=zone, angle=angle, remainder=0.0, keyboard_target=self._keyboard_target())
                self._poke(item, rotary_feedback(item, active_shaft=zone))
        elif widget_is_switch(widget_type):
            mapped = value_from_point(item, scene_pos.x(), scene_pos.y())
            position = mapped if isinstance(mapped, str) else (switch_rest_position(widget_type) or "")
            target = self._keyboard_target()
            if not self._select_switch_position(item, position, target):
                return False
            grab["kind"] = "switch"
            # 4-way / 3-way spring to center; 2-way and toggle latch the last side.
            grab["spring"] = widget_type in ("switch_4way", "switch_3way")
            grab["position"] = position
            grab["keyboard_target"] = target
            if widget_type in LATCHED_SWITCH_TYPES:
                set_switch_latch(item, position)
            self._poke(item, position)
        else:
            grab["kind"] = "value"
            grab["spring"] = widget_type in SPRING_TYPES
            if widget_type == "axis_radio":
                rest = (item.get("style") or {}).get("axis_rest")
                if type(rest) in (int, float) and -1 <= rest <= 1:
                    grab["return_axis"] = (item, dict(item.get("binding") or {}), rest)
            self._apply_value(item, scene_pos)
        if widget_type in BUTTON_WIDGET_TYPES:
            play_state(item, "pressed")
            grab["release_sound"] = "released"
        self._grabs[pointer_id] = grab
        return True

    def move(self, pointer_id, scene_pos: QtCore.QPointF) -> bool:
        grab = self._grabs.get(pointer_id)
        if not grab:
            return False
        if grab.get("kind") in ("input_display", "custom_button"):
            return True
        scene = self.view.scene
        item = scene.live_widget(scene.widget_by_id(grab["item_id"], self.view.page_id), self.view.page_id)
        if not widget_is_enabled(item) or not widget_is_live_visible(item):
            return self.release(pointer_id)
        if grab.get("kind") == "custom_guard":
            if item["type"] != "custom_button" or button_hit(item, scene_pos) != "guard":
                grab["cancelled"] = True
            return True
        if grab.get("kind") == "module_value":
            return self._apply_module_value(item, grab, scene_pos)
        if grab.get("kind") == "rotary":
            angle, radius = knob_pointer(item, scene_pos.x(), scene_pos.y())
            if item["type"] not in THUMBWHEEL_TYPES and knob_hot_zone(item, radius, angle) in ("push", "pull", "center"):
                grab["angle"] = None
                return True
            previous = grab["angle"]
            grab["angle"] = angle
            if previous is not None:
                delta = angle - previous
                if item["type"] not in THUMBWHEEL_TYPES:
                    delta = (delta + 180) % 360 - 180
                amount = grab["remainder"] + delta
                steps = int(amount / ROTARY_DETENT)
                grab["remainder"] = amount - steps * ROTARY_DETENT
                if steps:
                    shaft = grab["shaft"]
                    self._turn_knob(item, steps, grab["keyboard_target"], shaft, lock=True)
            return True
        if grab.get("kind") == "rotary_control":
            return True
        if grab.get("kind") == "switch":
            mapped = value_from_point(item, scene_pos.x(), scene_pos.y())
            position = mapped if isinstance(mapped, str) else (switch_rest_position(item.get("type")) or "")
            if position == grab.get("position"):
                return True
            if not self._select_switch_position(item, position, grab["keyboard_target"]):
                return False
            grab["position"] = position
            if item.get("type") in LATCHED_SWITCH_TYPES:
                set_switch_latch(item, position)
            self._poke(item, position)
            return True
        if grab.get("kind") != "value":
            return False
        self._apply_value(item, scene_pos)
        return True

    def wheel(self, scene_pos: QtCore.QPointF, steps: int) -> bool:
        if not steps or not self.enabled():
            return False
        item = self.view.scene.hit_test(scene_pos.x(), scene_pos.y(), self.view.page_id, live=True)
        if not item or item["type"] not in (*ROTARY_WIDGET_TYPES, *SELECTOR_KNOB_TYPES):
            return False
        if not widget_accepts_touch(item) or any(grab["item_id"] == item["id"] for grab in self._grabs.values()):
            return False

        if item["type"] in SELECTOR_KNOB_TYPES:
            positions = switch_positions(item)
            current = read_widget_value(item)
            index = positions.index(current)
            next_position = positions[max(0, min(len(positions) - 1, index + steps))]
            if next_position == current or not self._select_switch_position(item, next_position, self._keyboard_target()):
                return False
            set_switch_latch(item, next_position)
            self._poke(item, next_position, lock=False)
            return True

        angle, radius = knob_pointer(item, scene_pos.x(), scene_pos.y())
        zone = knob_hot_zone(item, radius, angle)
        if zone is None:
            return False
        # Wheel gestures turn the shaft even when the pointer is over its push cap.
        shaft = ""
        if item["type"] == "dual_shaft_knob":
            shaft = "outer" if zone == "outer" else "inner"
        self._turn_knob(item, steps, self._keyboard_target(), shaft, lock=False)
        if item["type"] == "thumbwheel" and item["style"].get("thumbwheel_self_center"):
            rotate_knob(item, center=True)
        return True

    def _press_annunciator(self, item, grab, mode, page_link):
        widget_id = item["id"]
        if mode == "toggle" and widget_id in _latched_annunciators:
            if not self._release_annunciator_latch(widget_id, cancel_navigation=False):
                return False
            self._poke(item, False, lock=False)
            return True

        binding = dict(item.get("binding") or {})
        if has_widget_output(item, PRIMARY):
            target = self._keyboard_target()

            def write(active, *, cancel_navigation=False):
                return dispatch_widget_output(item, PRIMARY, active, target_hwnd=target,
                                              cancel_navigation=cancel_navigation)
        elif not page_link and not owns_widget_output(item, PRIMARY) and binding_is_writable(binding):
            target = self._keyboard_target() if binding_source(binding) == "keyboard" else None

            def write(active, *, cancel_navigation=False):
                return write_button(binding, active != bool(binding.get("invert")), target_hwnd=target)
        else:
            def write(active, *, cancel_navigation=False):
                return True

        if mode == "toggle":
            _latched_annunciators[widget_id] = (self, write)
        else:
            grab["annunciator_output"] = write
        if not write(True):
            if mode == "toggle":
                _latched_annunciators.pop(widget_id, None)
            return False
        if mode == "toggle" and annunciator_is_latched(widget_id):
            self._poke(item, True, lock=False)
        elif grab.get("annunciator_output"):
            self._poke(item, True)
        return True

    def _release_annunciator_latch(self, widget_id, *, cancel_navigation=True):
        if entry := _latched_annunciators.pop(widget_id, None):
            _, write = entry
            if not write(False, cancel_navigation=cancel_navigation) and not cancel_navigation:
                _latched_annunciators[widget_id] = entry
                return False
        return True

    def release(self, pointer_id, scene_pos=None) -> bool:
        grab = self._grabs.pop(pointer_id, None)
        if not grab:
            return False
        scene = self.view.scene
        item = scene.live_widget(scene.widget_by_id(grab["item_id"], self.view.page_id), self.view.page_id)
        if not widget_is_enabled(item) or not widget_is_live_visible(item):
            scene_pos = None
        try:
            if scene_pos is not None and grab.get("release_sound"):
                play_state(item, grab["release_sound"])
            if grab.get("lamp_click") and scene_pos is not None and self.enabled():
                hit = scene.hit_test(scene_pos.x(), scene_pos.y(), self.view.page_id, live=True)
                if hit and hit["id"] == item["id"] and scene.custom_modules is not None:
                    scene.custom_modules.click_widget(self.view.page_id, item["id"])
            if write := grab.pop("annunciator_output", None):
                hit = scene.hit_test(scene_pos.x(), scene_pos.y(), self.view.page_id, live=True) if scene_pos is not None else None
                write(False, cancel_navigation=hit is None or hit["id"] != grab["item_id"])
                if item:
                    self._poke(item, False)
                return True
            if mapped := grab.get("mapped_output"):
                owner, key, target = mapped
                hit = scene.hit_test(scene_pos.x(), scene_pos.y(), self.view.page_id, live=True) if scene_pos is not None else None
                dispatch_widget_output(
                    owner, key, False, target_hwnd=target,
                    cancel_navigation=hit is None or hit["id"] != owner["id"],
                )
            if button_key := grab.get("button_key"):
                binding, target = button_key
                write_button(binding, False, target_hwnd=target)
            if return_button := grab.get("return_button"):
                source, position, target = return_button
                value = select_custom_button_position(source, position, target)
                if item:
                    self._poke(item, value)
            if return_axis := grab.get("return_axis"):
                owner, binding, rest = return_axis
                write_widget_axis(owner, PRIMARY, binding, rest)
                if item:
                    self._poke(item, rest)
            if output := grab.get("rotary_output"):
                owner, channel, binding, target = output
                write_widget_button(owner, channel, binding, False, target_hwnd=target)
            if not item:
                return True
            if grab.get("kind") == "custom_guard":
                self._release_guard(item, grab, scene_pos)
            elif grab.get("kind") == "input_display" and grab.get("held"):
                if "mapped_output" not in grab:
                    write_input_display_key(grab.get("key"), False, target_hwnd=grab.get("keyboard_target"))
                self._poke_input_display(item)
            elif grab.get("kind") in ("visual_button", "module_button"):
                self._poke(item, False)
                if grab["kind"] == "module_button" and scene_pos is not None and self.enabled():
                    hit = scene.hit_test(scene_pos.x(), scene_pos.y(), self.view.page_id, live=True)
                    if hit is not None and hit["id"] == item["id"] and scene.custom_modules is not None:
                        scene.custom_modules.click_widget(self.view.page_id, item["id"])
            elif grab.get("kind") == "module_value" and item["type"] == "axis_fader" and scene_pos is not None:
                self._apply_module_value(item, grab, scene_pos)
            elif grab.get("kind") in ("rotary", "rotary_control"):
                if (grab["kind"] == "rotary" and item["type"] == "thumbwheel"
                        and item["style"].get("thumbwheel_self_center")):
                    rotate_knob(item, center=True)
                self._poke(item, rotary_feedback(item))
            elif item.get("type") in MOMENTARY_BUTTON_TYPES and grab.get("kind") in ("state", "mode"):
                self._poke(item, read_widget_value(item))
            elif grab.get("kind") == "button" and grab.get("held"):
                write_button(item.get("binding"), bool(grab.get("up_value")), target_hwnd=grab.get("keyboard_target"))
                from .model import button_appearance_mode

                if item.get("type") == "gps_button" or push_button_indicator(item) or button_appearance_mode(item) == "press":
                    self._poke(item, False)
                else:
                    self._poke(item, read_widget_value(item))
            elif grab.get("kind") == "switch":
                widget_type = item.get("type")
                rest = switch_rest_position(widget_type) if grab.get("spring") else grab.get("position")
                if widget_type not in (*ROCKER_WIDGET_TYPES, *SELECTOR_KNOB_TYPES):
                    write_switch_position(item, rest or None, target_hwnd=grab.get("keyboard_target"))
                if widget_type in LATCHED_SWITCH_TYPES:
                    set_switch_latch(item, rest or "")
                self._poke(item, rest or "")
            elif grab.get("kind") == "value" and grab.get("spring"):
                self._spring(item)
            return True
        finally:
            self._unlock(grab.get("item_id"))

    def _release_guard(self, item, grab, scene_pos):
        if (
            scene_pos is None or grab.get("cancelled") or item["type"] != "custom_button"
            or not self.enabled() or not widget_accepts_touch(item) or button_hit(item, scene_pos) != "guard"
        ):
            return
        now = monotonic()
        if now - grab["pressed_at"] > _GUARD_DOUBLE_TAP_SECONDS:
            return
        _, opened = custom_button_value(item)
        previous_at = grab["previous_at"]
        if opened or (previous_at is not None and now - previous_at <= _GUARD_DOUBLE_TAP_SECONDS):
            value = toggle_custom_button_guard(item)
            play_state(item, "guard_open" if value[1] else "guard_close")
            self._poke(item, value, lock=False)
            output = item["style"]["button_design"].get("guard_open_output")
            if value[1] and (has_widget_output(item, "guard") or binding_source(output) == "vjoy"):
                self._queue_button_pulses(item, "guard", output, 1)
        else:
            self._guard_tap = (grab["guard_key"], now)

    def release_inactive(self):
        scene = self.view.scene
        for pointer_id, grab in list(self._grabs.items()):
            item = scene.live_widget(scene.widget_by_id(grab["item_id"], self.view.page_id), self.view.page_id)
            if (not widget_is_enabled(item) or not widget_is_live_visible(item)
                    or (grab.get("annunciator_output") and annunciator_button_mode(item) != "momentary")):
                self.release(pointer_id)
        for widget_id, (owner, _) in list(_latched_annunciators.items()):
            if owner is self:
                item = scene.live_widget(scene.widget_by_id(widget_id, self.view.page_id), self.view.page_id)
                if (not widget_is_enabled(item) or not widget_is_live_visible(item)
                        or annunciator_button_mode(item) != "toggle"):
                    self._release_annunciator_latch(widget_id)

    def release_all(self):
        self._guard_tap = None
        for pointer_id in list(self._grabs):
            self.release(pointer_id)
        for widget_id, (owner, _) in list(_latched_annunciators.items()):
            if owner is self:
                self._release_annunciator_latch(widget_id)
        self._button_pulse_queue.clear()
        held = self._held_button_pulses
        self._held_button_pulses = {}
        for widget_id, (item, channel, binding, target, shaft) in held.items():
            if shaft is not None:
                rotary_output_active.discard((widget_id, shaft))
            write_widget_button(item, channel, binding, False, target_hwnd=target)

    def release_gesture_source(self, source):
        for pointer in list(self._grabs):
            if isinstance(pointer, tuple) and pointer[0] == source:
                self.release(pointer)
        if self._guard_tap and self._guard_tap[0][1] == source:
            self._guard_tap = None

    def _select_switch_position(self, item, position, target):
        if item["type"] == "efis_range_knob":
            self._queue_button_pulses(item, position, switch_binding(item, position), 1, target, shaft="")
            return True
        return write_switch_position(item, position or None, target_hwnd=target)

    def _turn_knob(self, item, steps, target, shaft, *, lock):
        rotate_knob(item, steps, shaft)
        self._poke(item, rotary_feedback(item, active_shaft=shaft), lock=lock)
        self._queue_rotary_steps(item, steps, target, shaft)

    def _queue_rotary_steps(self, item, steps, target, shaft):
        channel = rotary_slot(shaft, "cw" if steps > 0 else "ccw")
        self._queue_button_pulses(item, channel, switch_binding(item, channel), abs(steps), target, shaft)

    def _queue_button_pulses(self, item, channel, binding, count, target=None, shaft=None):
        if not has_widget_output(item, channel) and (owns_widget_output(item, channel) or not binding_is_writable(binding)):
            return
        key = item["id"]
        queue = self._button_pulse_queue.setdefault(key, deque())
        for _ in range(count):
            queue.append((item, channel, binding, target, shaft))
        if key not in self._held_button_pulses:
            self._drive_button_pulses(key)

    def _drive_button_pulses(self, key):
        queue = self._button_pulse_queue.get(key)
        if not queue:
            self._button_pulse_queue.pop(key, None)
            return
        scene = self.view.scene
        item = scene.live_widget(scene.widget_by_id(key, self.view.page_id), self.view.page_id)
        if not widget_is_enabled(item) or not widget_is_live_visible(item):
            self._button_pulse_queue.pop(key, None)
            return
        output = queue.popleft()
        owner, channel, binding, target, shaft = output
        self._held_button_pulses[key] = output
        if shaft is not None:
            rotary_output_active.add((key, shaft))
        write_widget_button(owner, channel, binding, True, target_hwnd=target)

        def release_step():
            if self._held_button_pulses.get(key) is not output:
                return
            write_widget_button(owner, channel, binding, False, target_hwnd=target)

            def next_step():
                if self._held_button_pulses.get(key) is output:
                    if shaft is not None:
                        rotary_output_active.discard((key, shaft))
                    del self._held_button_pulses[key]
                    self._drive_button_pulses(key)

            QtCore.QTimer.singleShot(30, self.view, next_step)

        QtCore.QTimer.singleShot(40, self.view, release_step)

    def _poke_input_display(self, item: dict[str, Any]):
        """Light held keys on the widget while remote/local fingers are down."""
        held = tuple(
            sorted(
                {
                    str(g.get("lookup") or "")
                    for g in self._grabs.values()
                    if g.get("kind") == "input_display" and g.get("item_id") == item.get("id") and g.get("lookup")
                }
            )
        )
        self._poke(item, held)

    def _apply_module_value(self, item, grab, scene_pos):
        runtime = self.view.scene.custom_modules
        if runtime is None or not runtime.active or not self.enabled() or not item.get("_module_value_control"):
            return False
        if not widget_accepts_touch(item):
            return False
        value = value_from_point(item, scene_pos.x(), scene_pos.y())
        if value is None:
            return False
        if value != grab.get("value"):
            grab["value"] = value
            if isinstance(value, str):
                for position in switch_positions(item):
                    dispatch_widget_output(item, position, value == position, target_hwnd=self._keyboard_target())
            elif isinstance(value, (int, float)):
                dispatch_widget_output(item, PRIMARY, float(value))
            self._poke(item, value)
            runtime.change_widget(self.view.page_id, item["id"], value)
        return True

    def _apply_value(self, item: dict[str, Any], scene_pos: QtCore.QPointF):
        mapped = value_from_point(item, scene_pos.x(), scene_pos.y())
        widget_type = item.get("type")
        if widget_type == "hat":
            direction = mapped if isinstance(mapped, tuple) else (0, 0)
            direction = (int(direction[0]), int(direction[1]))
            if owns_widget_output(item, PRIMARY):
                dispatch_widget_output(item, PRIMARY, direction)
            else:
                write_hat(item.get("binding"), direction)
            self._poke(item, (int(direction[0]), int(direction[1])))
            return
        if widget_needs_xyz(widget_type):
            if not isinstance(mapped, tuple) or len(mapped) < 3:
                return
            x_val, y_val, z_val = float(mapped[0]), float(mapped[1]), float(mapped[2])
            for axis_name, axis_val in (("x", x_val), ("y", y_val), ("z", z_val)):
                axis_bind = binding_for_axis(item, axis_name)
                write_widget_axis(item, axis_name, axis_bind, axis_val)
            self._poke(item, (x_val, y_val, z_val))
            return
        if widget_needs_xy(widget_type):
            x_val, y_val = mapped if isinstance(mapped, tuple) else (0.0, 0.0)
            x_bind = binding_for_axis(item, "x")
            y_bind = binding_for_axis(item, "y")
            write_widget_axis(item, "x", x_bind, float(x_val))
            write_widget_axis(item, "y", y_bind, float(y_val))
            self._poke(item, (float(x_val), float(y_val)))
            return
        axis = float(mapped) if isinstance(mapped, (int, float)) else 0.0
        write_widget_axis(item, PRIMARY, item.get("binding"), axis)
        self._poke(item, axis)

    def _spring(self, item: dict[str, Any]):
        widget_type = item.get("type")
        if widget_type == "hat":
            if owns_widget_output(item, PRIMARY):
                dispatch_widget_output(item, PRIMARY, (0, 0))
            else:
                write_hat(item.get("binding"), (0, 0))
            self._poke(item, (0, 0))
            return
        if widget_needs_xy(widget_type):
            x_bind = binding_for_axis(item, "x")
            y_bind = binding_for_axis(item, "y")
            write_widget_axis(item, "x", x_bind, 0.0)
            write_widget_axis(item, "y", y_bind, 0.0)
            self._poke(item, (0.0, 0.0))

    def _poke(self, item: dict[str, Any], value, *, lock=True):
        view = self.view
        if view is None or not Shiboken.isValid(view):
            return
        bus = getattr(view, "bus", None)
        if bus is not None:
            if push_button_indicator(item) and isinstance(value, bool):
                value = push_button_feedback(item, pressed=value)
            bus.poke(item.get("id"), value, lock=lock)
        else:
            # Never partial-update a layered/onscreen view — leaves ghost trails.
            schedule = getattr(view, "_schedule_update", None)
            if callable(schedule):
                schedule(None)
            else:
                view.update()

    def _unlock(self, widget_id: str | None):
        bus = getattr(self.view, "bus", None)
        if bus is not None:
            bus.unlock(widget_id)
