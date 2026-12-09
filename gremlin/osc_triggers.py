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

"""Conditions and outputs shared by UDP OSC and game telemetry inputs."""

import re
from dataclasses import dataclass
from math import isfinite

OSC_TRIGGER_PULSE_MS = 125


def normalize_trigger_address(address: str) -> str:
    """Validate an OSC trigger address and return its case-insensitive key."""
    if not isinstance(address, str):
        raise TypeError("The OSC address must be a string")
    address = address.strip().casefold()
    if address and (address == "/noop" or not re.fullmatch(r"/[^\x00-\x20\x7f\s#,?*\[\]{}]+", address)):
        raise ValueError("Enter a literal OSC address starting with /")
    return address


GATE_CONDITIONS = {
    "gate": "Gate crossed",
    "gate_up": "Gate crossed (low to high)",
    "gate_down": "Gate crossed (high to low)",
}
RANGE_CONDITIONS = {
    "inside": "In range",
    "outside": "Outside range",
    "range_enter": "Range entered",
    "range_exit": "Range exited",
}
TIMED_OUTPUTS = {"pulse", "pulse_repeat"}

CONDITIONS = (
    ("received", "Message received"),
    ("nonzero", "Nonzero / zero"),
    *RANGE_CONDITIONS.items(),
    ("above", "Greater than"),
    ("below", "Less than"),
    *GATE_CONDITIONS.items(),
    ("changed", "Numeric change"),
    ("equals", "Text equals"),
    ("different", "Text differs"),
    ("text_changed", "Text changes"),
)
OUTPUTS = (
    ("state", "Condition state"),
    ("pulse", "Pulse"),
    ("hold", "Hold"),
    ("press", "Press"),
    ("release", "Release"),
    ("pulse_repeat", "Pulse repeat"),
    ("scaled", "Scaled argument"),
    ("raw", "Raw argument"),
    ("true", "True"),
    ("false", "False"),
    ("number", "Fixed number"),
)
_CHANGES = {"changed", "text_changed"}
_RANGE_EDGES = {"range_enter", "range_exit"}
_MISSING = object()

MESSAGE_CONDITIONS = (
    ("received", "Message received"),
    ("changed", "Argument changed"),
    ("pressed", "Pressed (nonzero)"),
    ("released", "Unpressed (zero)"),
    ("range_enter", "Range entered"),
    ("range_exit", "Range exited"),
    ("inside", "In range"),
)
MESSAGE_EVENT_CONDITIONS = frozenset(("received", "changed", "range_enter", "range_exit"))


@dataclass(frozen=True, slots=True)
class MessageConditionSample:
    source: str
    address: str
    args: tuple
    previous: tuple | None = None


def message_condition_matches(comparison, parameter, minimum, maximum, args, previous=None):
    """Evaluate a condition against original message arguments and the previous packet."""
    if args is None:
        return False
    if comparison == "received":
        return True
    if not 0 <= parameter < len(args):
        return False
    value = args[parameter]
    before = previous[parameter] if previous is not None and parameter < len(previous) else _MISSING
    if comparison == "changed":
        return before is not _MISSING and value != before
    if not is_number(value):
        return False
    if comparison == "pressed":
        return value != 0
    if comparison == "released":
        return value == 0
    if isinstance(value, bool):
        return False
    inside = minimum <= value <= maximum
    if comparison == "inside":
        return inside
    if comparison in _RANGE_EDGES and is_number(before) and not isinstance(before, bool):
        was_inside = minimum <= before <= maximum
        return was_inside != inside and inside == (comparison == "range_enter")
    return False


def default_trigger(mode, parameter):
    if mode == "Axis":
        return OscTrigger(parameter, "changed", output="scaled")
    if mode == "OnChange":
        return OscTrigger(parameter, "changed", output="raw")
    return OscTrigger(parameter)


def is_number(value):
    return isinstance(value, (int, float)) and isfinite(value)


@dataclass(frozen=True, slots=True)
class OscTrigger:
    parameter: int = 0
    condition: str = "nonzero"
    target: str = ""
    upper: str = ""
    offset: float = 0.0
    output: str = "state"
    output_value: float = 0.0
    delay_ms: int = 250
    interval_ms: int = 250

    def fields(self):
        fields = (str(self.parameter), self.condition, self.target, self.upper, str(float(self.offset)), self.output, str(float(self.output_value)))
        if self.output in TIMED_OUTPUTS:
            fields += (str(self.delay_ms), str(self.interval_ms))
        return fields

    def _numbers(self):
        return tuple(float(value) for value in (
            (self.target, self.upper) if self.condition in RANGE_CONDITIONS
            else (self.target,) if self.condition in ("above", "below") or self.condition in GATE_CONDITIONS else ()
        ))

    def validate(self):
        if self.parameter < 0 or self.condition not in dict(CONDITIONS) or self.output not in dict(OUTPUTS):
            return "Select a valid argument, condition, and output."
        try:
            numbers = self._numbers()
        except ValueError:
            return "Enter a numeric target or range."
        if not all(isfinite(number) for number in (*numbers, self.offset, self.output_value)) or self.offset < 0:
            return "Numbers must be finite and the offset cannot be negative."
        if len(numbers) == 2 and numbers[0] > numbers[1]:
            return "The range minimum must be less than or equal to its maximum."
        if self.output in TIMED_OUTPUTS and not all(0 <= value <= 60000 for value in (self.delay_ms, self.interval_ms)):
            return "Pulse delay and interval must be between 0 and 60,000 ms."
        if self.output == "pulse_repeat" and self.delay_ms == self.interval_ms == 0:
            return "Set a pulse delay or repeat interval greater than zero."
        return None

    def matches(self, value, active):
        if self.condition in ("equals", "different"):
            if isinstance(value, bool):
                names = ("true", "on", "1") if value else ("false", "off", "0")
                equal = self.target.casefold() in names
            elif isinstance(value, str):
                equal = value.casefold() == self.target.casefold()
            elif is_number(value):
                try:
                    equal = value == float(self.target)
                except ValueError:
                    return False
            else:
                return False
            return equal == (self.condition == "equals")
        if not is_number(value):
            return False
        if self.condition == "nonzero":
            return value != 0
        try:
            bounds = self._numbers()
        except ValueError:
            return False
        if self.condition == "above":
            return value > bounds[0] - (self.offset if active else 0)
        if self.condition == "below":
            return value < bounds[0] + (self.offset if active else 0)
        if len(bounds) == 2:
            inside = bounds[0] <= value <= bounds[1]
            return inside if self.condition == "inside" else not inside
        return False


@dataclass(frozen=True, slots=True)
class OscTriggerEvent:
    parameter: int
    raw: object
    value: object
    pressed: bool


@dataclass(frozen=True, slots=True)
class OscPulse:
    rule_index: int
    parameter: int
    raw: object
    delay_ms: int | None = None  # None cancels the pulse
    interval_ms: int | None = None  # None sends one pulse


class OscTriggerState:
    """Tracks independent rule history and the combined Boolean condition output."""

    def __init__(self):
        self.active = {}
        self.previous = {}
        self.held = False
        self.last_button_output = None
        self.last_button_sample = None
        self.pulses = {}
        self.pressing_pulses = set()
        self.pulse_samples = {}

    def update(self, triggers, args, minimum, maximum, *, repeat_press=False, message_received=True):
        results = []
        momentary = []
        held = False
        state_rule = None
        for index, rule in enumerate(triggers):
            raw = args[rule.parameter] if rule.parameter < len(args) else _MISSING
            previous = self.active.get(index, False)
            edge = rule.condition in GATE_CONDITIONS or rule.condition in _RANGE_EDGES or rule.condition == "received"
            if rule.condition == "received":
                fired, active = message_received, False
            elif edge:
                fired, active = self._edge(index, rule, raw, previous)
            elif rule.condition in _CHANGES:
                fired, active = self._changed(index, rule, raw), False
            else:
                active = rule.matches(raw, previous)
                fired = active and not previous
            self.active[index] = active
            if rule.output in TIMED_OUTPUTS:
                if fired:
                    interval = rule.interval_ms if rule.output == "pulse_repeat" and active else None
                    results.append(OscPulse(index, rule.parameter, None if raw is _MISSING else raw,
                                            rule.delay_ms, interval))
                elif rule.output == "pulse_repeat" and previous and not active:
                    results.append(OscPulse(index, rule.parameter, raw))
                continue
            level = rule.condition not in _CHANGES and rule.condition not in ("gate", "received")
            if (rule.output == "state" and not edge and level) or (rule.output == "hold" and level):
                held |= active
                if state_rule is None or active != previous or (repeat_press and active):
                    state_rule = rule.parameter, raw
                continue
            if not fired:
                continue
            result = self._output(rule, raw, minimum, maximum)
            if result is not None:
                if (edge and rule.output not in ("press", "release")) or rule.output == "hold":
                    momentary.append(result)
                else:
                    results.append(result)
        if state_rule is not None and (held != self.held or (repeat_press and held)):
            parameter, raw = state_rule
            if held or not self.pressing_pulses:
                results.append(OscTriggerEvent(parameter, None if raw is _MISSING else raw, held, held))
        self.held = held
        for result in momentary:
            results.append(result)
            if result.pressed and not held and not self.pressing_pulses:
                results.append(OscTriggerEvent(result.parameter, result.raw, False, False))
        return results

    def _edge(self, index, rule, value, active):
        if not is_number(value) or isinstance(value, bool):
            self.previous.pop(index, None)
            return False, False
        target = float(rule.target)
        if rule.condition in _RANGE_EDGES:
            within = target <= value <= float(rule.upper)
            destination = within == (rule.condition == "range_enter")
        else:
            if value == target:
                # Keep the last side through readings that sit on the gate.
                return False, active
            within = value > target
            destination = rule.condition == "gate" or rule.condition == ("gate_up" if within else "gate_down")
        previous = self.previous.get(index)
        self.previous[index] = within
        fired = destination and previous is not None and previous != within
        return fired, destination and (active or fired)

    def _changed(self, index, rule, value):
        previous = self.previous.get(index, _MISSING)
        if rule.condition == "text_changed":
            if not isinstance(value, str):
                self.previous.pop(index, None)
                return False
            self.previous[index] = value
            return previous is not _MISSING and value != previous
        if not is_number(value):
            self.previous.pop(index, None)
            return False
        if previous is not _MISSING and (value == previous or abs(value - previous) < rule.offset):
            return False
        self.previous[index] = value
        return True

    @staticmethod
    def _output(rule, raw, minimum, maximum):
        if raw is _MISSING:
            raw = None
        if rule.output == "scaled":
            if not (is_number(raw) and is_number(minimum) and is_number(maximum) and minimum < maximum):
                return None
            value = 2 * ((max(minimum, min(maximum, raw)) - minimum) / (maximum - minimum)) - 1
        elif rule.output == "raw":
            value = raw
        elif rule.output == "number":
            value = rule.output_value
        elif rule.output in ("press", "release"):
            pressed = rule.output == "press"
            return OscTriggerEvent(rule.parameter, raw, int(pressed), pressed)
        else:
            value = rule.output != "false"
        return OscTriggerEvent(rule.parameter, raw, value, value if isinstance(value, bool) else True)
