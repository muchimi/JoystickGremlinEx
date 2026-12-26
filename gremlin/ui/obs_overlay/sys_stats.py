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

import math
import time
from typing import Any

from gremlin.singleton_decorator import SingletonDecorator
from gremlin.telemetry import TelemetryHub

STAT_CHOICES = (
    ("time", "Current time"),
    ("time_s", "Current time (seconds)"),
    ("date", "Date"),
    ("fps", "FPS"),
    ("cpu", "CPU usage"),
    ("cpu_clock", "CPU clock"),
    ("cpu_temp", "CPU temperature"),
    ("ram", "Memory usage"),
    ("gpu", "GPU usage"),
    ("gpu_temp", "GPU temperature"),
    ("cpu_power", "CPU package power"),
    ("gpu_power", "GPU power"),
    ("manual", "Manual counter"),
    ("telemetry", "Telemetry (OSC)"),
    ("custom", "Custom module"),
)

STAT_LABELS = {key: label for key, label in STAT_CHOICES}

_STAT_ALIASES = {
    "clock": "time",
    "clock_s": "time_s",
    "cpu_usage": "cpu",
    "cpu_freq": "cpu_clock",
    "frequency": "cpu_clock",
    "mhz": "cpu_clock",
    "memory": "ram",
    "temperature": "cpu_temp",
    "temp": "cpu_temp",
    "cpu_temperature": "cpu_temp",
    "gpu_usage": "gpu",
    "gpu_load": "gpu",
    "gpu_temperature": "gpu_temp",
    "overlay_fps": "fps",
    "count": "manual",
    "tally": "manual",
    "deaths": "manual",
}


def normalize_stat(value) -> str:
    key = str(value or "time").casefold().strip().replace(" ", "_").replace("-", "_")
    if key in STAT_LABELS:
        return key
    return _STAT_ALIASES.get(key, "time")


def stat_caption(key: str) -> str:
    kind = normalize_stat(key)
    if kind == "fps":
        return "FPS"
    if kind == "cpu_temp":
        return "CPU temp"
    if kind == "gpu_temp":
        return "GPU temp"
    if kind == "gpu":
        return "GPU"
    if kind == "manual":
        return "Count"
    return STAT_LABELS.get(kind, "Counter")


def _format_telemetry(entry, samples=None):
    address = entry.get("telemetry_address") or ""
    if not address or TelemetryHub().command(address) is None:
        return "n/a"
    try:
        args = TelemetryHub().latest(address)
    except ValueError:
        return "n/a"
    if args is None:
        return "n/a"
    index = entry.get("telemetry_argument") or 0
    if index:
        if index > len(args):
            return "n/a"
        args = args[index - 1:index]
    readings = []
    if samples is not None and len(args) == 1:
        samples.append(args[0])
    for value in args:
        if isinstance(value, bool):
            readings.append("On" if value else "Off")
        elif isinstance(value, float):
            readings.append(f"{value:.2f}".rstrip("0").rstrip("."))
        else:
            readings.append(str(value))
    return " / ".join(readings) or "—"


def _use_12h(style: dict[str, Any] | None) -> bool:
    value = str((style or {}).get("time_format") or "24h").casefold()
    return value in ("12h", "12", "ampm", "ap")


_HARDWARE_COUNTERS = {
    "fps": ("gpu/frame-rate", "", "FPS"),
    "cpu": ("cpu/utilization", "CPU", "%"),
    "cpu_clock": ("cpu/clock", "CPU", "MHz"),
    "cpu_temp": ("cpu/temperature", "CPU", "°C"),
    "cpu_power": ("cpu/power", "CPU", "W"),
    "ram": ("memory/utilization", "RAM", "%"),
    "gpu": ("gpu/utilization", "GPU", "%"),
    "gpu_temp": ("gpu/temperature", "GPU", "°C"),
    "gpu_power": ("gpu/power", "GPU", "W"),
}


def uses_hardware_stat(entry):
    kind = normalize_stat(entry.get("stat"))
    return (
        kind in _HARDWARE_COUNTERS
        or (kind == "telemetry" and str(entry.get("telemetry_address") or "").casefold().startswith("/hardware/"))
    )


def _format_system_stat(kind, style, browser_sample=None):
    if kind in ("time", "time_s"):
        seconds = ":%S" if kind == "time_s" else ""
        if _use_12h(style):
            return time.strftime(f"%I:%M{seconds} %p").lstrip("0")
        return time.strftime(f"%H:%M{seconds}")
    if kind == "date":
        return time.strftime("%Y-%m-%d")

    path, caption, unit = _HARDWARE_COUNTERS[kind]
    reading = TelemetryHub().latest(f"/hardware/{path}")
    value = reading[0] if reading else None
    prefix = caption if not style.get("show_caption", True) else ""
    if value is None:
        caption = "FPS" if unit == "FPS" and not style.get("show_caption", True) else prefix
        missing = "—" if kind in ("cpu", "cpu_clock", "ram") else "n/a"
        return f"{caption} {missing}" if caption else missing
    precision = 0
    if kind == "cpu_clock" and value >= 1000:
        value, unit, precision = value / 1000, "GHz", 2
    elif unit == "FPS" and style.get("show_caption", True):
        unit = ""
    elif unit == "°C" and str(style.get("temp_unit") or "C").casefold() == "f":
        value, unit = float(value) * 9 / 5 + 32, "°F"
    prefix = prefix + " " if prefix else ""
    suffix = " " + unit if unit else ""
    if browser_sample is not None and type(value) in (int, float) and math.isfinite(value):
        browser_sample.append((value, prefix, suffix, precision))
    return f"{prefix}{value:.{precision}f}{suffix}"


@SingletonDecorator
class ManualCounterTracker:
    """Edge-triggered increment / decrement / reset for Counter manual stats."""

    def __init__(self):
        self._state: dict[str, dict[str, Any]] = {}
        self._persist_dirty = False

    def retain(self, keys: set[str] | None):
        if not keys:
            self._state.clear()
            return
        for ident in list(self._state):
            if ident not in keys:
                self._state.pop(ident, None)

    def clear(self):
        """Drop runtime tallies (profile reload). Persisted entry values are the source of truth."""
        self._state.clear()
        self._persist_dirty = False

    def take_persist_dirty(self) -> bool:
        """True once since last call if any manual tally changed (for overlay save)."""
        dirty = self._persist_dirty
        self._persist_dirty = False
        return dirty

    def peek_value(self, widget_id: str, entry_id: str, default: int = 0) -> int:
        """Live tally if tracked, otherwise the persisted default."""
        try:
            fallback = max(0, int(default or 0))
        except (TypeError, ValueError):
            fallback = 0
        key = f"{widget_id}:{entry_id}"
        st = self._state.get(key)
        if st is None:
            return fallback
        try:
            return max(0, int(st.get("value") or 0))
        except (TypeError, ValueError):
            return fallback

    def set_value(self, widget_id: str, entry_id: str, value: int) -> int:
        """Force the live tally (designer edit). Returns the clamped value."""
        widget_id = str(widget_id or "")
        entry_id = str(entry_id or "")
        try:
            value = max(0, int(value))
        except (TypeError, ValueError):
            value = 0
        if not widget_id or not entry_id:
            return value
        key = f"{widget_id}:{entry_id}"
        st = self._state.get(key)
        if st is None:
            self._state[key] = {"inc": False, "dec": False, "reset": False, "value": value}
        else:
            st["value"] = value
        self._persist_dirty = True
        return value

    def sync_into_scene(self, scene) -> bool:
        """Copy live tallies onto scene widgets so to_dict() persists the displayed values."""
        if scene is None or not self._state:
            return False
        changed = False
        for key, st in list(self._state.items()):
            if ":" not in key:
                continue
            widget_id, entry_id = key.split(":", 1)
            if not widget_id or not entry_id:
                continue
            item = scene.widget_by_id(widget_id)
            if not item or item.get("type") != "sys_stats":
                continue
            try:
                value = max(0, int(st.get("value") or 0))
            except (TypeError, ValueError):
                value = 0
            for entry in item.get("stats") or []:
                if not isinstance(entry, dict):
                    continue
                if str(entry.get("id") or "") != entry_id:
                    continue
                if normalize_stat(entry.get("stat")) != "manual":
                    continue
                try:
                    prior = int(entry.get("value") or 0)
                except (TypeError, ValueError):
                    prior = 0
                if prior != value:
                    entry["value"] = value
                    changed = True
                break
        return changed

    def sample(self, item: dict[str, Any] | None, entry: dict[str, Any] | None) -> int:
        if not item or not entry:
            return 0
        widget_id = str(item.get("id") or "")
        entry_id = str(entry.get("id") or "")
        if not widget_id or not entry_id:
            return 0
        key = f"{widget_id}:{entry_id}"
        try:
            persisted = int(entry.get("value") or 0)
        except (TypeError, ValueError):
            persisted = 0
        try:
            step = max(1, int(entry.get("step") or 1))
        except (TypeError, ValueError):
            step = 1
        st = self._state.get(key)
        if st is None:
            st = {"inc": False, "dec": False, "reset": False, "value": persisted}
            self._state[key] = st
        current = int(st.get("value") or 0)
        before = current
        from .bindings import binding_is_configured, read_toggle_active

        reset_bind = entry.get("binding_z")
        if binding_is_configured(reset_bind):
            reset_on = bool(read_toggle_active(reset_bind))
            if reset_on and not st["reset"]:
                current = 0
            st["reset"] = reset_on
        else:
            st["reset"] = False

        inc_bind = entry.get("binding")
        if binding_is_configured(inc_bind):
            inc_on = bool(read_toggle_active(inc_bind))
            if inc_on and not st["inc"]:
                current += step
            st["inc"] = inc_on
        else:
            st["inc"] = False

        dec_bind = entry.get("binding_y")
        if binding_is_configured(dec_bind):
            dec_on = bool(read_toggle_active(dec_bind))
            if dec_on and not st["dec"]:
                current -= step
            st["dec"] = dec_on
        else:
            st["dec"] = False

        current = max(0, int(current))
        st["value"] = current
        entry["value"] = current
        for live in item.get("stats") or []:
            if isinstance(live, dict) and str(live.get("id") or "") == entry_id:
                live["value"] = current
                break
        if current != before:
            self._persist_dirty = True
        return current


def sample_counter_widget(item: dict[str, Any] | None, *, cached_rows=None) -> tuple:
    from .model import normalize_stat_series

    item = item or {}
    style = item.get("style") or {}
    tracker = ManualCounterTracker()
    stats = item.get("stats")
    if not isinstance(stats, list) or not stats:
        stats = normalize_stat_series(stats, style.get("stat") or "time")
        item["stats"] = stats
    rows = []
    browser = style.get("web_smooth") or style.get("web_whole")
    cached = {row[0]: row for row in cached_rows or ()}
    for entry in stats:
        if not isinstance(entry, dict):
            continue
        kind = normalize_stat(entry.get("stat"))
        entry_id = str(entry.get("id") or "")
        samples = []
        hardware = []
        if kind == "manual":
            count = tracker.sample(item, entry)
            text = str(count)
            samples.append(count)
        elif entry_id in cached:
            rows.append(cached[entry_id])
            continue
        elif kind == "telemetry":
            text = _format_telemetry(entry, samples if browser else None)
        elif kind == "custom":
            reading = (entry.get("_overlay_module_values") or {}).get(entry.get("custom_name"))
            text = "n/a" if reading is None else str(reading)
            samples.append(reading)
        else:
            text = _format_system_stat(kind, style, hardware if browser else None)
        color = str(entry.get("color") or style.get("font_color") or "#f4efe4")
        address = entry.get("telemetry_address") if kind == "telemetry" else None
        definition = TelemetryHub().command(address) if address else None
        caption = str(entry.get("label") or "").strip() or (definition.label if definition else address) or stat_caption(kind)
        row = (entry_id, text, color, caption)
        if browser:
            value = samples[0] if samples else None
            numeric = type(value) in (float, int) and math.isfinite(value)
            display = hardware[0] if hardware else (value if numeric else text, "", "", 0 if kind == "manual" else 2)
            row += (display,)
        rows.append(row)
    return tuple(rows)
