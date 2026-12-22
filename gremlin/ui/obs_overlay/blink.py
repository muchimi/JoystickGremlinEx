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

import time
from typing import Any

from gremlin.singleton_decorator import SingletonDecorator

_SWAP_KEYS = (
    ("fill", "fill_on"),
    ("border", "border_on"),
    ("image_path", "image_path_on"),
)


def default_blink() -> dict[str, Any]:
    return {
        "enabled": False,
        "off_to_on": False,
        "on_to_off": False,
        "while_on": False,
        "while_off": False,
        "while_pressed": False,
        "while_released": False,
        "while_transition": False,
        "state": False,
        "state_id": "",
        "state_name": "",
        "state_when": "on",
        "mode": "permanent",
        "duration_s": 1.0,
        "hz": 2.0,
    }


def normalize_blink(raw) -> dict[str, Any]:
    blink = default_blink()
    if not isinstance(raw, dict):
        return blink
    blink["off_to_on"] = bool(raw.get("off_to_on"))
    blink["on_to_off"] = bool(raw.get("on_to_off"))
    blink["while_on"] = bool(raw.get("while_on"))
    blink["while_off"] = bool(raw.get("while_off"))
    for key in ("while_pressed", "while_released", "while_transition"):
        blink[key] = bool(raw.get(key))
    blink["state"] = bool(raw.get("state"))
    blink["state_id"] = str(raw.get("state_id") or "")
    blink["state_name"] = str(raw.get("state_name") or "")
    when = str(raw.get("state_when") or "on").strip().casefold()
    blink["state_when"] = "off" if when == "off" else "on"
    mode = str(raw.get("mode") or "permanent").strip().casefold()
    blink["mode"] = "temporary" if mode in ("temporary", "temp", "burst", "once") else "permanent"
    try:
        blink["duration_s"] = max(0.05, min(30.0, float(raw.get("duration_s") or 1.0)))
    except (TypeError, ValueError):
        blink["duration_s"] = 1.0
    try:
        blink["hz"] = max(0.2, min(12.0, float(raw.get("hz") or 2.0)))
    except (TypeError, ValueError):
        blink["hz"] = 2.0
    if "enabled" in raw:
        blink["enabled"] = bool(raw.get("enabled"))
    else:
        # Legacy layouts: any configured trigger counted as blinking on.
        blink["enabled"] = blink_is_armed({**blink, "enabled": True})
    return blink


def blink_is_armed(blink: dict[str, Any] | None) -> bool:
    blink = blink or {}
    if not blink.get("enabled", True):
        return False
    return bool(
        blink.get("off_to_on")
        or blink.get("on_to_off")
        or blink.get("while_on")
        or blink.get("while_off")
        or blink.get("while_pressed")
        or blink.get("while_released")
        or blink.get("while_transition")
        or blink.get("state")
    )


def _flash_binding(item):
    from .bindings import binding_is_configured

    binding = item.get("flash_binding")
    if item.get("style", {}).get("gps_indicator") == "annunciator" and binding_is_configured(binding):
        return binding
    return None


def widget_blink_is_armed(item):
    blink = item.get("blink") or {}
    return blink_is_armed(blink) or bool(blink.get("enabled") and _flash_binding(item))


def _effective_blink(item):
    blink = normalize_blink(item.get("blink"))
    if not blink["enabled"]:
        return None
    if binding := _flash_binding(item):
        from .bindings import read_toggle_active

        if not read_toggle_active(binding):
            return None
        if not blink_is_armed(blink):
            # A standalone enable input works in every lamp state.
            blink["while_on"] = blink["while_off"] = True
    return blink if blink_is_armed(blink) else None


def value_is_on(value) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        key = value.strip().casefold()
        return bool(key) and key not in ("center", "off", "0", "none")
    if isinstance(value, (int, float)):
        return abs(float(value)) > 0.5
    if isinstance(value, (tuple, list)) and value:
        try:
            return any(abs(float(v)) > 0.15 for v in value)
        except (TypeError, ValueError):
            return False
    return False


def _blink_value(item, value):
    # An annunciator reports (button travel, lamp status) independently.
    if (item.get("style", {}).get("gps_indicator") == "annunciator"
            and isinstance(value, tuple) and len(value) == 2):
        if item["style"].get("blink_transition_only"):
            from .model import PUSH_BUTTON_TRANSITION

            return value[1] == PUSH_BUTTON_TRANSITION
        return value_is_on(value[1])
    return value_is_on(value)


def _annunciator_trigger(item, value, blink):
    if item.get("style", {}).get("gps_indicator") != "annunciator":
        return False
    from .model import PUSH_BUTTON_TRANSITION

    pressed, light = value if isinstance(value, tuple) and len(value) == 2 else (value, value)
    if light == PUSH_BUTTON_TRANSITION:
        return blink["while_transition"]
    # Indicator-only lamps have no mechanical travel.
    if item["style"].get("annunciator_button_mode") == "indicator":
        pressed = value_is_on(light)
    return blink["while_pressed" if pressed else "while_released"]


def _gex_state_on(blink: dict[str, Any]) -> bool:
    from .bindings import find_overlay_state

    state = find_overlay_state(blink.get("state_id"), blink.get("state_name"))
    if state is None:
        return False
    try:
        from gremlin.ui import state_device

        on = bool(state_device.StateData().value(state.key))
    except Exception:
        on = False
    want_on = str(blink.get("state_when") or "on").casefold() != "off"
    return on if want_on else (not on)


def blink_phase_on(hz: float, now: float | None = None) -> bool:
    rate = max(0.2, float(hz or 2.0))
    stamp = time.monotonic() if now is None else float(now)
    return (stamp * rate) % 1.0 < 0.5


def _swap_appearance(item: dict[str, Any]) -> dict[str, Any]:
    style = dict(item.get("style") or {})
    for off_key, on_key in _SWAP_KEYS:
        style[off_key], style[on_key] = style.get(on_key), style.get(off_key)
    clone = dict(item)
    clone["style"] = style
    return clone


@SingletonDecorator
class OverlayBlinkTracker:
    """Tracks on/off edges and temporary blink bursts per widget."""

    def __init__(self):
        self._last_on: dict[str, bool] = {}
        self._until: dict[str, float] = {}
        self._phase: dict[str, bool] = {}

    def forget(self, widget_id: str | None):
        if not widget_id:
            return
        self._last_on.pop(widget_id, None)
        self._until.pop(widget_id, None)
        self._phase.pop(widget_id, None)

    def observe(self, item: dict[str, Any] | None, value) -> bool:
        """Update edge/burst state. True when the widget should repaint for blink."""
        if not item:
            return False
        widget_id = str(item.get("id") or "")
        blink = _effective_blink(item)
        if not widget_id or not blink:
            repaint = widget_id in self._phase
            self.forget(widget_id)
            return repaint
        now = time.monotonic()
        on = _blink_value(item, value)
        previous = self._last_on.get(widget_id)
        if previous is None:
            self._last_on[widget_id] = on
        elif previous != on:
            if on and blink.get("off_to_on"):
                self._until[widget_id] = now + float(blink.get("duration_s") or 1.0)
            elif (not on) and blink.get("on_to_off"):
                self._until[widget_id] = now + float(blink.get("duration_s") or 1.0)
            self._last_on[widget_id] = on
        active = _annunciator_trigger(item, value, blink) or self._is_active(widget_id, blink, on, now)
        if not active:
            if self._phase.pop(widget_id, None) is not None:
                return True
            return False
        phase = blink_phase_on(float(blink.get("hz") or 2.0), now)
        if self._phase.get(widget_id) != phase:
            self._phase[widget_id] = phase
            return True
        return False

    def _is_active(self, widget_id: str, blink: dict[str, Any], on: bool, now: float) -> bool:
        if blink.get("while_on") and on:
            return True
        if blink.get("while_off") and not on:
            return True
        if blink.get("state") and _gex_state_on(blink):
            return True
        until = self._until.get(widget_id)
        if until is not None:
            if now <= until:
                return True
            self._until.pop(widget_id, None)
        if str(blink.get("mode") or "permanent") == "permanent":
            if blink.get("off_to_on") and on:
                return True
            if blink.get("on_to_off") and not on:
                return True
        return False

    def is_active(self, item: dict[str, Any] | None, value) -> bool:
        if not item:
            return False
        widget_id = str(item.get("id") or "")
        blink = _effective_blink(item)
        if not widget_id or not blink:
            return False
        now = time.monotonic()
        on = _blink_value(item, value)
        self._last_on.setdefault(widget_id, on)
        return _annunciator_trigger(item, value, blink) or self._is_active(widget_id, blink, on, now)

    def should_swap(self, item: dict[str, Any] | None, value) -> bool:
        return self.is_active(item, value) and blink_phase_on(normalize_blink(item["blink"])["hz"])


def blink_paint_item(item: dict[str, Any] | None, value) -> dict[str, Any] | None:
    """Return the item, or a copy with off/on colors swapped for this blink frame."""
    if not item:
        return item
    tracker = OverlayBlinkTracker()
    if item.get("style", {}).get("gps_indicator") == "annunciator":
        if tracker.is_active(item, value):
            return {**item, "_flash_lamp": blink_phase_on(normalize_blink(item["blink"])["hz"])}
        return item
    if tracker.should_swap(item, value):
        return _swap_appearance(item)
    return item
