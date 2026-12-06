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

"""Adapt GEX device conditions to a polled Overlay/Web button input."""

import logging
import math
from functools import lru_cache
from types import SimpleNamespace

from lxml import etree

from gremlin.actions import convert_condition
from gremlin.input_item import BaseActivationCondition
from gremlin.input_types import InputType
from gremlin.util import parse_guid

from .model import AXIS_CONDITION_KINDS, normalize_axis_threshold
from .visibility_logic import (
    LETTERS,
    VISIBILITY_JOIN_OPERATIONS,
    VisibilityExprError,
    combine_boolean_inputs,
    eval_visibility_node,
    parse_visibility_expression,
)

log = logging.getLogger("system")
# A polled input has no release event of its own.
_POLL_EVENT = SimpleNamespace(is_pressed=True, extra_data={})


def load_conditions(xml, target=None):
    root = etree.fromstring(xml, parser=etree.XMLParser(resolve_entities=False, no_network=True))
    if root.tag != "activation-condition":
        return []
    factories = BaseActivationCondition.condition_factories()
    conditions = []
    for node in root.findall("condition"):
        kind = node.get("condition-type")
        if kind == "action" or kind not in factories:
            continue
        condition = factories[kind](target=target)
        condition.from_xml(node)
        conditions.append(condition)
    return conditions


@lru_cache(maxsize=256)
def _saved_conditions(xml):
    try:
        return tuple(load_conditions(xml))
    except (ValueError, TypeError, AssertionError, etree.XMLSyntaxError):
        log.warning("Could not read saved overlay input conditions", exc_info=True)
        return ()


def condition_input_configured(binding):
    from .bindings import visibility_condition_configured

    xml = binding.get("condition_xml")
    if xml and not isinstance(xml, str):
        return False
    if xml:
        return any(condition.is_valid() for condition in _saved_conditions(xml))
    rule = binding.get("condition_rule")
    return isinstance(rule, dict) and any(
        visibility_condition_configured(row) for row in rule.get("conditions") or () if isinstance(row, dict)
    )


def read_condition_input(binding):
    from .bindings import condition_rule_matches

    xml = binding.get("condition_xml")
    if xml and not isinstance(xml, str):
        return False
    rule = binding.get("condition_rule") or {}
    if not xml:
        return condition_rule_matches(rule)

    values = []
    for condition in _saved_conditions(xml):
        active = False
        if condition.is_valid():
            try:
                active = bool(convert_condition(condition).process_event(_POLL_EVENT, None))
            except Exception:
                # A device may be disconnected or disabled while the overlay is polling.
                log.debug("Overlay input condition could not be evaluated", exc_info=True)
        values.append(active)
    expression = str(rule.get("expression") or "").strip()
    if expression and values:
        try:
            tree = parse_visibility_expression(expression)
        except VisibilityExprError:
            return False
        return tree is not None and eval_visibility_node(tree, dict(zip(LETTERS, values)))

    operation = VISIBILITY_JOIN_OPERATIONS.get(rule.get("join"), "AND")
    return bool(combine_boolean_inputs(values, operation))


def _axis_range(condition, comparison, threshold):
    lower = math.nextafter(threshold, -math.inf)
    upper = math.nextafter(threshold, math.inf)
    comparison, bounds = {
        ">": ("inside", [upper, 1.0]) if threshold < 1.0 else ("outside", [-1.0, 1.0]),
        ">=": ("inside", [threshold, 1.0]),
        "<": ("inside", [-1.0, lower]) if threshold > -1.0 else ("outside", [-1.0, 1.0]),
        "<=": ("inside", [-1.0, threshold]),
        "==": ("inside", [threshold, threshold]),
        "!=": ("outside", [threshold, threshold]),
    }.get(comparison, ("inside", [upper, 1.0]))
    condition.comparison = comparison
    condition.range = bounds


def import_legacy_condition(row, target):
    """Seed the shared editor with compatible rules from older overlay layouts."""
    from .bindings import overlay_keys_from_binding, resolve_overlay_mode, resolve_overlay_state

    factories = BaseActivationCondition.condition_factories()
    kind = row["kind"]
    active = row.get("when") != "off"
    if kind in ("physical", "vjoy", *AXIS_CONDITION_KINDS):
        virtual = kind in ("vjoy", "vjoy_axis")
        condition = factories["vjoy" if virtual else "joystick"](target=target)
        condition.input_id = row["input_id"]
        if virtual:
            condition.vjoy_id = row.get("device_guid") or row.get("vjoy_id") or 0
        else:
            condition.device_guid = parse_guid(row["device_guid"]) if row.get("device_guid") else 0
            condition.device_name = row.get("device_name", "")
        if kind in AXIS_CONDITION_KINDS:
            condition.input_type = InputType.JoystickAxis
            _axis_range(condition, row.get("axis_operator", ">"), normalize_axis_threshold(row.get("axis_threshold")))
        else:
            condition.input_type = InputType.JoystickButton
            condition.comparison = "pressed" if active else "released"
    elif kind == "mode":
        condition = factories["mode"](target=target)
        _, mode = resolve_overlay_mode(row.get("mode_id"), row.get("mode_name"))
        condition.mode = mode or row.get("mode_name") or ""
        condition.comparison = "equal" if active else "not_equal"
    elif kind == "state":
        condition = factories["state"](target=target)
        state = resolve_overlay_state(dict(row))
        condition.key = state.key if state is not None else row.get("state_name") or ""
        condition.comparison = "pressed" if active else "released"
    elif kind == "keyboard":
        condition = factories["keyboard"](target=target)
        keys = overlay_keys_from_binding(row)
        if keys:
            condition.key = keys[0]
            for key in keys[1:]:
                condition.key.addLatchedKey(key)
        condition.comparison = "pressed" if active else "released"
    else:
        return None
    return condition
