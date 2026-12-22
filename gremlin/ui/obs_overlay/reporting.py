"""Read-only Overlay/Web summaries for the Graphviz profile report."""

import html
from collections import defaultdict
from textwrap import wrap

from lxml import etree

import gremlin.shared_state
from gremlin.input_types import InputType
from gremlin.reporting import ReportTable
from gremlin.template_catalog import iter_live_xml
from gremlin.types import DeviceType

from . import OverlayManager
from .bindings import (
    binding_description,
    binding_for_axis,
    binding_is_active_in_editor,
    binding_source,
    visibility_binding,
    visibility_condition_configured,
    widget_needs_xy,
    widget_needs_xyz,
)
from .blink import blink_is_armed
from .custom_button import POSITION_KEYS
from .model import (
    NO_BINDING_WIDGET_TYPES,
    OUTER_ROTARY_SELECTORS,
    SELECTOR_KNOB_TYPES,
    SWITCH_POSITION_TITLES,
    OverlayScene,
    button_appearance_mode,
    led_input_slots,
    normalize_background_mode,
    ocr_rule_input_id,
    push_button_indicator,
    selector_labels,
    switch_binding,
    switch_positions,
    web_button_target,
    widget_display_name,
    widget_is_switch,
)
from .selection_pane import widget_type_title
from .widget_outputs import PRIMARY, trigger_id, widget_triggers


def _pages(profile):
    manager = OverlayManager.instance
    if manager is not None and profile is gremlin.shared_state.current_profile and manager.scene.belongs_to_profile(profile):
        return manager.scene.pages
    scene = OverlayScene(bind_events=False)
    data = getattr(profile, "overlay_layout_at_load", None) or scene.read_profile_layout(profile)
    return scene._layout_pages(data) if data else []


def _input_bindings(widget):
    kind, style = widget["type"], widget["style"]
    yield "Enabled", widget.get("enabled_binding")
    yield "Visibility", widget.get("visibility_binding")
    yield "Flash enabled", widget.get("flash_binding")
    if kind == "led":
        for slot in led_input_slots(style):
            for index, binding in enumerate(widget["led_inputs"].get(slot, ()), 1):
                yield f"{slot.replace('_', ' ').title()} {index}", binding
    elif kind == "custom_gauge":
        for needle in style["gauge"]["needles"]:
            yield needle["name"], needle["binding"]
    elif kind == "custom_button":
        design = style["button_design"]
        for position in POSITION_KEYS[design["count"]]:
            yield f"{position.title()} feedback", design["positions"][position]["feedback"]
    elif kind in ("axis_graph", "axis_bars"):
        for index, series in enumerate(widget["series"], 1):
            yield series.get("label") or f"Dataset {index}", {**series, "input_type": "axis"}
    elif kind == "sys_stats":
        from .sys_stats import stat_caption

        for stat in widget["stats"]:
            name = stat.get("label") or stat_caption(stat["stat"])
            if stat["stat"] in ("custom", "telemetry"):
                yield name, {**stat, "source": stat["stat"]}
            elif stat["stat"] == "manual":
                for field, command in (("binding", "Increment"), ("binding_y", "Decrement"), ("binding_z", "Reset")):
                    yield f"{name} / {command}", stat.get(field)
    elif kind == "input_display":
        keys = {"source": "keyboard", "keys": widget["keys"]}
        if isinstance(saved_keys := style.get("disabled_input_display_keys"), list):
            keys["disabled_binding"] = {"source": "keyboard", "keys": saved_keys}
        yield "Keyboard and mouse", keys
    elif widget_is_switch(kind):
        positions = switch_positions(widget)
        if kind in SELECTOR_KNOB_TYPES:
            names = dict(zip(positions, selector_labels(style, kind)))
        else:
            names = dict(SWITCH_POSITION_TITLES.get(kind, ()))
        for position in positions:
            yield names.get(position, position.replace("_", " ").title()), switch_binding(widget, position)
        if kind in OUTER_ROTARY_SELECTORS:
            yield "Outer control", widget.get("binding_y")
    elif widget_needs_xyz(kind) or widget_needs_xy(kind):
        for axis in "xyz" if widget_needs_xyz(kind) else "xy":
            yield f"Axis {axis.upper()}", binding_for_axis(widget, axis)
    elif kind not in NO_BINDING_WIDGET_TYPES:
        channels = {"segment_display": ("Data", "Power"), "stopwatch": ("Start / stop", "Reset")}
        if push_button_indicator(widget):
            channels[kind] = ("Push button", "Status light")
        first, second = channels.get(kind, ("Arm detection" if kind == "ocr" else "Input", None))
        yield first, widget.get("binding")
        if second:
            yield second, widget.get("binding_y")


def _input_summary(widget):
    for label, binding in _input_bindings(widget):
        disabled = (binding or {}).get("disabled_binding")
        selected = disabled if isinstance(disabled, dict) else binding
        if binding_is_active_in_editor(selected):
            flags = (" (inverted)" if selected.get("invert") else "") + (" (disabled)" if selected is disabled else "")
            yield f"{label} · {binding_description(selected)}{flags}"

    style = widget["style"]
    if button_appearance_mode(widget) == "state" and (state := style.get("appearance_state") or style.get("appearance_state_id")):
        yield f"Appearance · State {state}"
    for index, condition in enumerate(widget.get("visibility", {}).get("conditions", ()), 1):
        if visibility_condition_configured(condition):
            detail = f"Variable {condition['variable_name']}" if condition.get("kind") == "variable" else (
                binding_description(visibility_binding(condition))
            )
            yield f"Visibility condition {index} · {detail}"
    blink = widget.get("blink")
    if blink_is_armed(blink):
        state = blink.get("state_name") or blink.get("state_id")
        yield f"Blinking · State {state}" if blink.get("state") and state else "Blinking · Widget state"


def _native_outputs(profile):
    result = defaultdict(list)
    for device in profile.devices.values():
        if device.device_type != DeviceType.Overlay:
            continue
        for name, mode in device.modes.items():
            for item in mode.config.get(InputType.OverlayButton, {}).values():
                if getattr(item, "widget_id", None) and item.containers:
                    label = gremlin.shared_state.master_mode_name if name == gremlin.shared_state.master_mode else name
                    result[item.widget_id].append((label, item))
    return result


def _action_name(action, page_names):
    if action.tag == "map_to_overlay" and action.overlay_action == "switch_page":
        targets = ", ".join(page_names.get(page, "Unavailable page") for page in action.selected_ids)
        return f"Switch Page → {targets or 'Unassigned'}" + (" (disabled)" if not action.switch_page_enabled else "")
    try:
        name = action.display_name()
    except Exception:
        # Some actions need a connected device to describe their destination.
        name = None
    return name if name and name != "Action" else action.name


def _saved_containers(xml, page_names):
    """Summarize portable mappings without loading actions into the profile."""
    if not xml:
        return
    try:
        root = etree.fromstring(xml, parser=etree.XMLParser(resolve_entities=False, no_network=True))
    except (etree.XMLSyntaxError, ValueError, TypeError):
        yield "Saved mapping unavailable"
        return
    for container in iter_live_xml(root, "container"):
        name = container.get("type", "Container").replace("_", " ").replace("-", " ").title()
        actions = []
        for action in container.findall("action-set/*"):
            if action.tag == "map_to_overlay" and action.get("overlay-action") == "switch_page":
                targets = ", ".join(page_names.get(target.get("id"), "Unavailable page") for target in action.findall("target"))
                suffix = " (disabled)" if action.get("switch-page-enabled", "True").casefold() == "false" else ""
                actions.append(f"Switch Page → {targets or 'Unassigned'}{suffix}")
            elif isinstance(action.tag, str):
                actions.append(action.tag.replace("_", " ").replace("-", " ").title())
        yield f"{name} · {', '.join(actions) or 'Empty container'}"


def _output_summary(widget, native, page_names):
    mappings = widget.get("containers") or {}
    triggers = [
        (trigger.title, trigger_id(widget, trigger.key), mappings.get(trigger.key) or (
            widget.get("mapping_xml") if trigger.key == PRIMARY else None
        ), trigger.binding)
        for trigger in widget_triggers(widget)
    ]
    for rule in widget.get("ocr_rules", ()):
        triggers.append((f"OCR / {rule['name']}", ocr_rule_input_id(widget["id"], rule["id"]), rule.get("mapping_xml"), None))

    for title, ident, xml, legacy in triggers:
        if native.get(ident):
            for mode, item in native[ident]:
                for container in item.containers:
                    actions = ", ".join(_action_name(action, page_names) for action in container.getActions())
                    yield f"{title} [{mode}] · {container.name} · {actions or 'Empty container'}"
        elif xml:
            for line in _saved_containers(xml, page_names):
                yield f"{title} · {line}"
        elif binding_source(legacy) == "mode" and binding_is_active_in_editor(legacy):
            yield f"{title} · {binding_description(legacy)}"
    target = web_button_target(widget)
    saved = widget["style"].get("disabled_web_target_page_id")
    if target or saved:
        yield f"Web page link → {page_names.get(target or saved, 'Unavailable page')}" + (" (disabled)" if not target else "")


def _cell(lines, width):
    if isinstance(lines, str):
        lines = (lines,)
    text = [html.escape(part, quote=False) for line in lines for part in wrap(str(line), width=width)]
    return '<BR ALIGN="LEFT"/>'.join(text) or "None"


def overlay_report_tables(profile):
    pages = _pages(profile)
    page_names = {page["id"]: page["name"] for page in pages}
    native = _native_outputs(profile)
    overview = ReportTable(cellpadding=4)
    overview.addField("<B>Overlay/Web</B>", f"{len(pages)} pages / {sum(len(page['widgets']) for page in pages)} widgets")
    tables = []
    for page in pages:
        table = ReportTable(cellpadding=4)
        mode = normalize_background_mode(page["canvas"].get("background_mode"))
        output = {"windowed": "Windowed", "onscreen": "On-screen", "websocket": "Web"}[mode]
        table.setCell(0, 0, f"<B>{_cell(page['name'], 38)}</B>")
        table.setCell(0, 1, output)
        table.setCell(0, 2, f"{len(page['widgets'])} widgets")
        table.setCell(0, 3, "Visible" if page["visible"] else "Hidden")
        for col, heading in enumerate(("Widget", "Type", "Input bindings", "Output mappings")):
            table.setCell(1, col, f"<B>{heading}</B>")
        for row, widget in enumerate(page["widgets"], 2):
            table.setCell(row, 0, _cell(widget_display_name(widget), 30))
            table.setCell(row, 1, _cell(widget_type_title(widget["type"]), 23))
            table.setCell(row, 2, _cell(_input_summary(widget), 42))
            table.setCell(row, 3, _cell(_output_summary(widget, native, page_names), 48))
        tables.append(table)
    return overview, tables
