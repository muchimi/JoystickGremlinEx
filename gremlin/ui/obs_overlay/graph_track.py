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
from dataclasses import dataclass
from typing import Any

from gremlin.singleton_decorator import SingletonDecorator

from .model import meter_poll_interval_ms

MIN_HISTORY_POINTS = 2
MAX_HISTORY_POINTS = 600
DEFAULT_HISTORY_POINTS = 60


def history_points(style: dict[str, Any] | None) -> int:
    try:
        points = int((style or {}).get("history_points", DEFAULT_HISTORY_POINTS))
    except (TypeError, ValueError, OverflowError):
        return DEFAULT_HISTORY_POINTS
    return max(MIN_HISTORY_POINTS, min(MAX_HISTORY_POINTS, points))


@dataclass(frozen=True)
class HistoryReading:
    current: float | None = None
    samples: tuple[float | None, ...] = ()


@dataclass
class _HistoryBuffer:
    binding: dict[str, Any]
    interval: float
    sampled_at: float
    samples: tuple[float | None, ...]


@SingletonDecorator
class HistoryOverlayTracker:
    """Keep a bounded trail at the widget's polling interval."""

    def __init__(self):
        self._buffers: dict[str, _HistoryBuffer] = {}

    def retain(self, widget_ids: set[str]):
        for widget_id in self._buffers.keys() - widget_ids:
            del self._buffers[widget_id]

    def sample(self, item: dict[str, Any], value: float | None, *, now: float | None = None) -> HistoryReading:
        widget_id = item["id"]
        binding = item.get("binding") or {}
        if now is None:
            now = time.monotonic()
        interval = meter_poll_interval_ms(item) / 1000
        limit = history_points(item.get("style"))
        buffer = self._buffers.get(widget_id)
        if buffer is None or buffer.binding != binding or buffer.interval != interval:
            buffer = _HistoryBuffer(binding.copy(), interval, now, (value,))
            self._buffers[widget_id] = buffer
        else:
            if now >= buffer.sampled_at + interval:
                elapsed = max(1, int((now - buffer.sampled_at) / interval + 1e-9))
                # Leave a gap when the widget was not being sampled.
                missing = (None,) * min(limit - 1, elapsed - 1)
                buffer.samples += (*missing, value)
                buffer.sampled_at = now
            if len(buffer.samples) > limit:
                buffer.samples = buffer.samples[-limit:]
        return HistoryReading(value, buffer.samples)


def graph_period_s(style: dict[str, Any] | None) -> float:
    try:
        return max(0.5, min(120.0, float((style or {}).get("period_s") or 8.0)))
    except (TypeError, ValueError):
        return 8.0


def graph_value_range(style: dict[str, Any] | None) -> tuple[float, float]:
    try:
        lo = float((style or {}).get("value_min") if (style or {}).get("value_min") is not None else -1.0)
    except (TypeError, ValueError):
        lo = -1.0
    try:
        hi = float((style or {}).get("value_max") if (style or {}).get("value_max") is not None else 1.0)
    except (TypeError, ValueError):
        hi = 1.0
    if hi <= lo:
        hi = lo + 0.001
    return lo, hi


def graph_unit(style: dict[str, Any] | None) -> str:
    return str((style or {}).get("unit") or "").strip()


def graph_series_label(series: dict[str, Any] | None) -> str:
    series = series or {}
    custom = str(series.get("label") or "").strip()
    if custom:
        return custom
    source = str(series.get("source") or "physical").casefold()
    if source == "custom":
        return str(series.get("custom_name") or "Custom module")
    if source in ("telemetry", "osc"):
        return str(series.get(f"{source}_address") or ("Telemetry" if source == "telemetry" else "OSC"))
    try:
        input_id = int(series.get("input_id") or 0)
    except (TypeError, ValueError):
        input_id = 0
    try:
        axis_name = ""
        if input_id:
            import gremlin.joystick_handling

            axis_name = gremlin.joystick_handling.get_axis_name(input_id) or ""
    except Exception:
        axis_name = ""
    if source == "vjoy":
        try:
            vjoy_id = int(series.get("vjoy_id") or 0)
        except (TypeError, ValueError):
            vjoy_id = 0
        device = str(series.get("device_name") or "").strip() or (f"Virtual device {vjoy_id}" if vjoy_id > 0 else "Virtual")
    else:
        device = str(series.get("device_name") or "").strip() or "Physical"
    if axis_name:
        return f"{device} Axis {input_id} ({axis_name})"
    if input_id:
        return f"{device} Axis {input_id}"
    return f"{device} (not set)"


@SingletonDecorator
class GraphOverlayTracker:
    """Per-widget / per-series time history for overlay Temporal graph widgets."""

    def __init__(self):
        self._histories: dict[tuple[str, str], list[tuple[float, float]]] = {}

    def retain(self, keys: set[tuple[str, str]] | None):
        if not keys:
            self._histories.clear()
            return
        for ident in list(self._histories):
            if ident not in keys:
                self._histories.pop(ident, None)

    def sample(self, item: dict[str, Any] | None):
        """Append live samples and return a fingerprint so the overlay view redraws."""
        if not item:
            return ()
        widget_id = str(item.get("id") or "")
        if not widget_id:
            return ()
        from .bindings import binding_is_configured, read_axis

        now = time.monotonic()
        period = graph_period_s(item.get("style"))
        cutoff = now - period
        fingerprint = []
        for series in item.get("series") or []:
            if not isinstance(series, dict):
                continue
            series_id = str(series.get("id") or "")
            if not series_id:
                continue
            ident = (widget_id, series_id)
            hist = self._histories.setdefault(ident, [])
            if binding_is_configured(series):
                value = read_axis(series, series.get("input_id"), bool(series.get("invert")))
                value = float(value)
                if not hist or abs(hist[-1][1] - value) >= 0.005 or (now - hist[-1][0]) >= 0.033:
                    hist.append((now, value))
            while hist and hist[0][0] < cutoff:
                hist.pop(0)
            last = hist[-1][1] if hist else None
            # Time bucket at ~10 Hz so a still axis still scrolls the window
            # without forcing a full layered redraw every poll tick.
            fingerprint.append((series_id, round(last, 3) if last is not None else None, int(now * 10)))
        return tuple(fingerprint)

    def history(self, widget_id: str, series_id: str) -> list[tuple[float, float]]:
        return self._histories.get((str(widget_id), str(series_id)), [])
