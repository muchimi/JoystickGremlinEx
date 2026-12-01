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
from typing import Any

from PySide6 import QtCore
from shiboken6 import Shiboken

from .bindings import (
    binding_for_axis,
    binding_source,
    read_widget_value,
    set_toggle_latch,
    toggle_mode,
    toggle_state,
    virtual_binding_writable,
    widget_accepts_touch,
    widget_needs_xy,
    widget_needs_xyz,
    write_axis,
    write_button,
    write_hat,
    write_input_display_key,
    write_switch_position,
)
from .model import is_interactive_overlay, is_websocket_mode, switch_rest_position, widget_is_switch
from .widgets import value_from_point

syslog = logging.getLogger("system")
SPRING_TYPES = ("axis_stick_square", "axis_stick_circle", "axis_crosshair", "hat")


class OverlayTouchHandler:
    """Tracks pointer grabs on the live overlay and writes virtual devices / states."""

    def __init__(self, view):
        self.view = view
        self._grabs: dict[object, dict[str, Any]] = {}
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
            "Check Interactive on the Overlay toolbar, then click the live overlay window (not the designer)."
        )

    def press(self, pointer_id, scene_pos: QtCore.QPointF) -> bool:
        if not self.enabled() or pointer_id in self._grabs:
            if not self.enabled():
                self._ignore("Interactive is off")
            return False
        item = self.view.scene.hit_test(scene_pos.x(), scene_pos.y(), self.view.page_id)
        if not item or not widget_accepts_touch(item):
            if item and not widget_accepts_touch(item):
                self._ignore(f"{item.get('type')} is not bound to a writable input (virtual devices, state, mode, or keyboard)")
            return False
        if any(grab.get("item_id") == item["id"] for grab in self._grabs.values()):
            # Allow multiple fingers on different input_display keys of the same widget.
            if item.get("type") != "input_display":
                return False
        widget_type = item.get("type")
        grab = {"item_id": item["id"], "type": widget_type, "held": False}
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
            if not write_input_display_key(key, True, target_hwnd=target):
                return False
            grab["kind"] = "input_display"
            grab["held"] = True
            grab["key"] = key
            grab["keyboard_target"] = target
            grab["lookup"] = lookup
            self._grabs[pointer_id] = grab
            self._poke_input_display(item)
            return True
        if widget_type == "button":
            binding = item.get("binding") or {}
            from .model import button_appearance_mode

            appearance_follows_press = button_appearance_mode(item) == "press"
            source = binding_source(binding)
            if source == "state":
                if toggle_state(binding) is None:
                    return False
                grab["kind"] = "state"
                self._poke(item, read_widget_value(item))
            elif source == "mode":
                if toggle_mode(binding) is None:
                    return False
                grab["kind"] = "mode"
                self._poke(item, read_widget_value(item))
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
        elif widget_is_switch(widget_type):
            mapped = value_from_point(item, scene_pos.x(), scene_pos.y())
            position = mapped if isinstance(mapped, str) else (switch_rest_position(widget_type) or "")
            target = self._keyboard_target()
            if not write_switch_position(item, position or None, target_hwnd=target):
                return False
            grab["kind"] = "switch"
            # 4-way / 3-way spring to center; 2-way and toggle latch the last side.
            grab["spring"] = widget_type in ("switch_4way", "switch_3way")
            grab["position"] = position
            grab["keyboard_target"] = target
            if widget_type == "toggle":
                set_toggle_latch(item.get("id"), position or "off")
            self._poke(item, position)
        else:
            grab["kind"] = "value"
            grab["spring"] = widget_type in SPRING_TYPES
            self._apply_value(item, scene_pos)
        self._grabs[pointer_id] = grab
        return True

    def move(self, pointer_id, scene_pos: QtCore.QPointF) -> bool:
        grab = self._grabs.get(pointer_id)
        if not grab:
            return False
        if grab.get("kind") == "input_display":
            return True
        item = self.view.scene.widget_by_id(grab["item_id"], self.view.page_id)
        if not item:
            return False
        if grab.get("kind") == "switch":
            mapped = value_from_point(item, scene_pos.x(), scene_pos.y())
            position = mapped if isinstance(mapped, str) else (switch_rest_position(item.get("type")) or "")
            if position == grab.get("position"):
                return True
            if not write_switch_position(item, position or None, target_hwnd=grab.get("keyboard_target")):
                return False
            grab["position"] = position
            if item.get("type") == "toggle":
                set_toggle_latch(item.get("id"), position or "off")
            self._poke(item, position)
            return True
        if grab.get("kind") != "value":
            return False
        self._apply_value(item, scene_pos)
        return True

    def release(self, pointer_id) -> bool:
        grab = self._grabs.pop(pointer_id, None)
        if not grab:
            return False
        item = self.view.scene.widget_by_id(grab["item_id"], self.view.page_id)
        try:
            if not item:
                return True
            if grab.get("kind") == "input_display" and grab.get("held"):
                write_input_display_key(grab.get("key"), False, target_hwnd=grab.get("keyboard_target"))
                self._poke_input_display(item)
            elif grab.get("kind") == "button" and grab.get("held"):
                write_button(item.get("binding"), bool(grab.get("up_value")), target_hwnd=grab.get("keyboard_target"))
                from .model import button_appearance_mode

                if button_appearance_mode(item) == "press":
                    self._poke(item, False)
                else:
                    self._poke(item, read_widget_value(item))
            elif grab.get("kind") == "switch":
                rest = switch_rest_position(item.get("type")) if grab.get("spring") else grab.get("position")
                write_switch_position(item, rest or None, target_hwnd=grab.get("keyboard_target"))
                if item.get("type") == "toggle":
                    # Keep sticky On/Off after the finger lifts (and after keybind release).
                    set_toggle_latch(item.get("id"), rest or "off")
                    self._poke(item, rest or "off")
                else:
                    self._poke(item, rest or "")
            elif grab.get("kind") == "value" and grab.get("spring"):
                self._spring(item)
            return True
        finally:
            self._unlock(grab.get("item_id"))

    def release_all(self):
        for pointer_id in list(self._grabs):
            self.release(pointer_id)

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

    def _apply_value(self, item: dict[str, Any], scene_pos: QtCore.QPointF):
        mapped = value_from_point(item, scene_pos.x(), scene_pos.y())
        widget_type = item.get("type")
        if widget_type == "hat":
            direction = mapped if isinstance(mapped, tuple) else (0, 0)
            write_hat(item.get("binding"), (int(direction[0]), int(direction[1])))
            self._poke(item, (int(direction[0]), int(direction[1])))
            return
        if widget_needs_xyz(widget_type):
            if not isinstance(mapped, tuple) or len(mapped) < 3:
                return
            x_val, y_val, z_val = float(mapped[0]), float(mapped[1]), float(mapped[2])
            for axis_name, axis_val in (("x", x_val), ("y", y_val), ("z", z_val)):
                axis_bind = binding_for_axis(item, axis_name)
                if virtual_binding_writable(axis_bind):
                    write_axis(axis_bind, axis_val)
            self._poke(item, (x_val, y_val, z_val))
            return
        if widget_needs_xy(widget_type):
            x_val, y_val = mapped if isinstance(mapped, tuple) else (0.0, 0.0)
            x_bind = binding_for_axis(item, "x")
            y_bind = binding_for_axis(item, "y")
            if virtual_binding_writable(x_bind):
                write_axis(x_bind, float(x_val))
            if virtual_binding_writable(y_bind):
                write_axis(y_bind, float(y_val))
            self._poke(item, (float(x_val), float(y_val)))
            return
        axis = float(mapped) if isinstance(mapped, (int, float)) else 0.0
        write_axis(item.get("binding"), axis)
        self._poke(item, axis)

    def _spring(self, item: dict[str, Any]):
        widget_type = item.get("type")
        if widget_type == "hat":
            write_hat(item.get("binding"), (0, 0))
            self._poke(item, (0, 0))
            return
        if widget_needs_xy(widget_type):
            x_bind = binding_for_axis(item, "x")
            y_bind = binding_for_axis(item, "y")
            if virtual_binding_writable(x_bind):
                write_axis(x_bind, 0.0)
            if virtual_binding_writable(y_bind):
                write_axis(y_bind, 0.0)
            self._poke(item, (0.0, 0.0))

    def _poke(self, item: dict[str, Any], value):
        view = self.view
        if view is None or not Shiboken.isValid(view):
            return
        bus = getattr(view, "bus", None)
        if bus is not None:
            bus.poke(item.get("id"), value, lock=True)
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
