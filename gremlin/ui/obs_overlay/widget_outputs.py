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

"""Overlay triggers, their mapping containers, and legacy output migration."""

import logging
from contextvars import ContextVar
from dataclasses import dataclass
from types import SimpleNamespace

from PySide6 import QtCore

import gremlin.shared_state
from gremlin.input_types import InputType

from .bindings import (
    binding_for_axis,
    binding_is_configured,
    binding_source,
    overlay_keys_from_binding,
    overlay_virtual_device,
    overlay_virtual_key,
    resolve_overlay_state,
    virtual_binding_writable,
    widget_needs_xy,
    widget_needs_xyz,
)
from .model import (
    BUTTON_WIDGET_TYPES,
    NO_BINDING_WIDGET_TYPES,
    SCENE_VERSION,
    TAPE_WIDGET_TYPES,
    switch_binding,
    switch_positions,
    web_button_target,
    widget_display_name,
    widget_is_switch,
)
from .overlay_input import (
    apply_overlay_mapping_xml,
    dump_overlay_mapping_xml,
    emit_overlay_event,
    ensure_overlay_input,
    find_overlay_input,
    overlay_device_guid,
    overlay_input_has_mappings,
    remap_overlay_mapping,
    remove_overlay_input,
)

log = logging.getLogger("system")
PRIMARY = "primary"
_pressed_modes = {}
_preview_pressed_modes = {}
browser_navigation = ContextVar("overlay_browser_navigation", default=None)


@dataclass(frozen=True)
class WidgetTrigger:
    key: str
    title: str
    input_type: InputType
    binding: dict
    toggle_state: bool = False


def widget_triggers(item):
    kind = item["type"]
    button = InputType.JoystickButton
    axis = InputType.JoystickAxis
    if kind in BUTTON_WIDGET_TYPES:
        yield WidgetTrigger(PRIMARY, "Button", button, item["binding"], toggle_state=True)
    elif kind == "custom_button":
        design = item["style"]["button_design"]
        for position, row in design["positions"].items():
            yield WidgetTrigger(position, position.title(), button, row["touch"])
        if design["guard"]:
            yield WidgetTrigger("guard", "Guard opened", button, design["guard_open_output"])
    elif kind == "input_display":
        from .input_display import key_lookup, overlay_keys_from_item
        from .model import serialize_overlay_key

        for key in overlay_keys_from_item(item):
            yield WidgetTrigger(
                key_lookup(key), key.name, button,
                {"source": "keyboard", "keys": [serialize_overlay_key(key)]},
            )
    elif widget_is_switch(kind):
        for position in switch_positions(item):
            yield WidgetTrigger(position, position.replace("_", " ").title(), button, switch_binding(item, position))
    elif kind == "hat":
        yield WidgetTrigger(PRIMARY, "Hat", InputType.JoystickHat, item["binding"])
    elif kind not in (*NO_BINDING_WIDGET_TYPES, *TAPE_WIDGET_TYPES, "history", "stopwatch", "segment_display", "ocr", "backlit_label"):
        if widget_needs_xyz(kind) or widget_needs_xy(kind):
            components = "xyz" if widget_needs_xyz(kind) else "xy"
            for component in components:
                yield WidgetTrigger(component, f"{component.upper()} axis", axis, binding_for_axis(item, component))
        else:
            yield WidgetTrigger(PRIMARY, "Axis", axis, item["binding"])


def trigger_id(item, key):
    return item["id"] if key == PRIMARY else f"{item['id']}:output:{key}"


def trigger_title(item, trigger):
    return f"{widget_display_name(item)} / {trigger.title}"


def has_widget_output(item, key=None):
    mappings = (item or {}).get("containers") or {}
    if key is None:
        return any(mappings.values())
    return bool(mappings.get(key))


def widget_output_is_mapped(item, trigger):
    """Report mappings in the layout or the native profile for editor indicators."""
    return has_widget_output(item, trigger.key) or overlay_input_has_mappings(find_overlay_input(trigger_id(item, trigger.key)))


def owns_widget_output(item, key):
    """Keep migrated and current-profile outputs separate from feedback bindings."""
    item = item or {}
    if key in (item.get("containers") or {}):
        return True
    profile = gremlin.shared_state.current_profile
    if not getattr(profile, "native_overlay_outputs", False) or key in (item.get("legacy_output_pending") or ()):
        return False
    binding = item.get("binding") if key == PRIMARY else (item.get("bindings") or {}).get(key)
    return binding_source(binding) != "mode"


def mapped_axis_output(item):
    """Sample a single virtual axis destination without dispatching a new input."""
    from gremlin import joystick_handling
    from gremlin.types import VjoyAction

    target = None
    for container in item.containers:
        for action in container.getActions():
            if action.tag != "vjoyremap" or action.action_mode != VjoyAction.VJoyAxis:
                continue
            axis = (action.virtual_device, action.vjoy_input_id)
            if not all(axis) or (target is not None and target != axis):
                return None
            target = axis
    if target is not None:
        try:
            return joystick_handling.get_virtual_output_axis(*target)
        except (AssertionError, KeyError, IndexError, RuntimeError, ValueError):
            # A virtual device may disappear while its output target is being rebuilt.
            return None
    return None


def fader_output_value(widget_id):
    """Resolve the active mapping, including inherited profile modes."""
    state = gremlin.shared_state
    if not state.is_running or state.current_profile is None or not widget_id:
        return None
    mode = state.runtime_mode or state.master_mode
    while mode:
        item = find_overlay_input(widget_id, mode)
        if overlay_input_has_mappings(item):
            return mapped_axis_output(item)
        mode = state.current_profile.get_parent_mode(mode) if mode != state.master_mode else None
    return None


def dispatch_widget_output(item, key, value, *, target_hwnd=None, cancel_navigation=False):
    """Return True when the trigger handled a value, even in an inactive preview."""
    if not has_widget_output(item, key):
        return False
    ident = trigger_id(item, key)
    if not gremlin.shared_state.is_running:
        if isinstance(value, bool):
            _preview_widget_page_switch(item, ident, value, cancel_navigation)
        return True
    _preview_pressed_modes.pop(ident, None)
    mode = gremlin.shared_state.runtime_mode
    if isinstance(value, bool):
        if value:
            if ident in _pressed_modes:
                return True
            _pressed_modes[ident] = mode
        else:
            if ident not in _pressed_modes:
                return True
            mode = _pressed_modes.pop(ident)
    live = find_overlay_input(ident, mode)
    if not overlay_input_has_mappings(live):
        live = find_overlay_input(ident)
    if overlay_input_has_mappings(live):
        payload = {
            "overlay_keyboard_target": target_hwnd,
            "overlay_browser_navigation": browser_navigation.get(),
            "overlay_cancel_navigation": cancel_navigation,
        }
        emit_overlay_event(live, value, extra_data=payload, mode=mode)
    return True


def _preview_conditions_match(owner, event, value):
    if not owner.has_conditions:
        return True
    from gremlin.actions import convert_condition
    from gremlin.types import ActivationRule

    activation = owner.activation_condition
    evaluate = all if activation.rule == ActivationRule.All else any
    try:
        return evaluate(convert_condition(condition).process_event(event, value) for condition in activation.conditions)
    except Exception:
        log.exception("Could not evaluate a page switch condition in the overlay preview")
        return False


def _preview_widget_page_switch(widget, ident, pressed, cancel_navigation):
    """Preview a direct Switch Page mapping without dispatching an input to the profile."""
    profile = gremlin.shared_state.current_profile
    if profile is None:
        return
    if pressed:
        if ident in _preview_pressed_modes:
            return
        mode = gremlin.shared_state.edit_mode or gremlin.shared_state.current_mode
        _preview_pressed_modes[ident] = mode
    else:
        if ident not in _preview_pressed_modes:
            return
        mode = _preview_pressed_modes.pop(ident)
    if cancel_navigation:
        return

    hierarchy = profile.getModeHierarchy(mode) if mode else []
    modes = [hierarchy[0], *reversed(hierarchy[1:])] if hierarchy else [mode]
    live = next((entry for name in modes if overlay_input_has_mappings(entry := find_overlay_input(ident, name))), None)
    if live is None or not live.enabled:
        return

    from action_plugins.map_to_overlay import MapToOverlay, _switch_page_ui
    from gremlin.actions import Value

    for container in sorted(live.containers, key=lambda entry: entry.priority, reverse=True):
        if container.tag != "basic":
            continue
        for action in sorted(container.getActions(MapToOverlay), key=lambda entry: entry.priority, reverse=True):
            if action.overlay_action != "switch_page" or not action.switch_page_enabled:
                continue
            event = SimpleNamespace(is_pressed=pressed, extra_data={})
            value = Value(float(pressed), is_pressed=pressed)
            if not (_preview_conditions_match(container, event, value) and _preview_conditions_match(action, event, value)):
                continue
            destination = action.page_switch_destination(value.is_pressed)
            if destination:
                navigate = browser_navigation.get()
                # Wait for the touch handler to finish before hiding its source window.
                QtCore.QTimer.singleShot(0, lambda: _switch_page_ui(destination, navigate, widget["id"]))
                return


def write_widget_button(item, key, binding, active, *, target_hwnd=None):
    if owns_widget_output(item, key):
        return dispatch_widget_output(item, key, active, target_hwnd=target_hwnd)
    from .bindings import write_button

    return write_button(binding, active != bool(binding.get("invert")), target_hwnd=target_hwnd)


def _legacy_action(trigger, container):
    binding = trigger.binding
    kind = trigger.input_type
    source = binding_source(binding)
    invert = bool(binding.get("invert"))
    if source == "keyboard" and kind == InputType.JoystickButton:
        from action_plugins.map_to_keyboard_ex import MapToKeyboardEx

        keys = overlay_keys_from_binding(binding)
        if keys:
            action = MapToKeyboardEx(container)
            action.setKeys(keys)
            action.invert_input = invert
            return action
    elif source == "state" and kind == InputType.JoystickButton:
        from action_plugins.map_to_state import MapToState

        state = resolve_overlay_state(binding)
        if state is not None:
            action = MapToState(container)
            action.state = state
            action.mode = "toggle" if trigger.toggle_state else ("invert" if invert else "actual")
            action.reset_default_on_stop = False
            return action
    elif source == "vjoy" and binding.get("input_type") == {
        InputType.JoystickAxis: "axis", InputType.JoystickButton: "button", InputType.JoystickHat: "hat",
    }[kind] and virtual_binding_writable(binding):
        from action_plugins.map_to_vjoy import VjoyAction, VjoyRemap

        device = overlay_virtual_device(overlay_virtual_key(binding))
        if device is not None:
            output = int(binding["input_id"])
            action = VjoyRemap(container)
            action.virtual_device = device
            action.input_type = kind
            action.vjoy_input_id = output
            if kind == InputType.JoystickAxis:
                action.vjoy_axis_id = output
                action.action_mode = VjoyAction.VJoyAxis
                action.invert_input = invert
            elif kind == InputType.JoystickHat:
                action.vjoy_hat_id = output
                action.action_mode = VjoyAction.VJoyHat
            else:
                action.action_mode = VjoyAction.VJoyButtonInverted if invert else VjoyAction.VJoyButton
            return action
    return None


def _migrate_trigger(item, trigger, profile):
    from container_plugins.basic import BasicContainer

    legacy = trigger.binding
    source = binding_source(legacy)
    ident = trigger_id(item, trigger.key)
    title = trigger_title(item, trigger)
    if trigger.key == PRIMARY:
        xml = item.get("mapping_xml")
        if xml:
            apply_overlay_mapping_xml(ident, title, xml, input_type=trigger.input_type, profile=profile)
    live = find_overlay_input(ident, profile=profile)
    if source in ("keyboard", "state", "vjoy") and binding_is_configured(legacy) and not (
        trigger.key == PRIMARY and web_button_target(item)
    ):
        live = live or ensure_overlay_input(ident, title, input_type=trigger.input_type, profile=profile)
        if live is None:
            return False
        container = BasicContainer(live)
        action = _legacy_action(trigger, container)
        if action is None:
            return False
        container.add_action(action)
        live.containers.addContainer(container)
    xml = dump_overlay_mapping_xml(live)
    if xml:
        item.setdefault("containers", {})[trigger.key] = xml
        if trigger.key == PRIMARY:
            item.pop("mapping_xml", None)
        return True
    return False


def legacy_output_layout(data):
    """Overlay packages carry their own version, independent of the profile."""
    try:
        return int(data.get("version", 0)) < SCENE_VERSION
    except (TypeError, ValueError):
        return False


def _legacy_output_candidate(item, trigger):
    return (
        binding_source(trigger.binding) in ("keyboard", "state", "vjoy")
        and binding_is_configured(trigger.binding)
        and not (trigger.key == PRIMARY and web_button_target(item))
    )


def _migrate_page_output(item, trigger, live):
    if trigger.key != PRIMARY or item["type"] not in BUTTON_WIDGET_TYPES or live is None:
        return False
    style = item["style"]
    active = web_button_target(item)
    destination = active or style.get("disabled_web_target_page_id")
    if not isinstance(destination, str) or not destination:
        return False

    from action_plugins.map_to_overlay import MapToOverlay
    from container_plugins.basic import BasicContainer
    from gremlin.types import VjoyAction

    if not any(
        isinstance(action, MapToOverlay) and action.overlay_action == "switch_page"
        and action.selected_ids == [destination]
        for container in live.containers for action in container.getActions()
    ):
        container = BasicContainer(live)
        action = MapToOverlay(container)
        action.overlay_action = "switch_page"
        action.selected_ids = [destination]
        action.button_mode = VjoyAction.VJoyButtonRelease
        action.switch_page_enabled = bool(active)
        container.add_action(action)
        live.containers.addContainer(container)
    item.setdefault("containers", {})[trigger.key] = dump_overlay_mapping_xml(live)
    style.pop("web_target_page_id", None)
    style.pop("disabled_web_target_page_id", None)
    return True


def prepare_widget_outputs(scene, *, pages=None, profile=None, migrate=False, prefer_native=False, retry=False):
    """Hydrate the typed inputs from native XML or portable layout mappings."""
    profile = profile or gremlin.shared_state.current_profile
    if profile is None:
        return False, False
    changed = pending = False
    for page in scene.pages if pages is None else pages:
        for item in page["widgets"]:
            unresolved = set(item.get("legacy_output_pending") or ())
            mappings = item.setdefault("containers", {})
            for trigger in widget_triggers(item):
                key = trigger.key
                ident = trigger_id(item, key)
                if key in unresolved and not _legacy_output_candidate(item, trigger):
                    unresolved.discard(key)
                try:
                    native = find_overlay_input(ident, profile=profile) if prefer_native else None
                    if overlay_input_has_mappings(native):
                        changed |= _migrate_page_output(item, trigger, native)
                        # Keep per-mode containers from the profile; this snapshot is for portable layouts.
                        mappings[key] = dump_overlay_mapping_xml(native)
                        unresolved.discard(key)
                        if key == PRIMARY:
                            item.pop("mapping_xml", None)
                        continue

                    if key not in mappings:
                        migrate_trigger = (migrate or (retry and key in unresolved)) and _legacy_output_candidate(item, trigger)
                        if migrate_trigger:
                            if _migrate_trigger(item, trigger, profile):
                                changed = True
                                unresolved.discard(key)
                            else:
                                unresolved.add(key)
                        elif key == PRIMARY and (legacy := item.get("mapping_xml")):
                            live = apply_overlay_mapping_xml(
                                ident, trigger_title(item, trigger), legacy, input_type=trigger.input_type, profile=profile,
                            )
                            if xml := dump_overlay_mapping_xml(live):
                                mappings[key] = xml
                                item.pop("mapping_xml", None)
                                changed = True
                    if mappings.get(key):
                        live = apply_overlay_mapping_xml(
                            ident, trigger_title(item, trigger), mappings[key],
                            input_type=trigger.input_type, profile=profile,
                        )
                    else:
                        if key in mappings:
                            remove_overlay_input(ident, profile=profile)
                        live = ensure_overlay_input(ident, trigger_title(item, trigger), input_type=trigger.input_type, profile=profile)
                    changed |= _migrate_page_output(item, trigger, live)
                except Exception:
                    if migrate and _legacy_output_candidate(item, trigger):
                        unresolved.add(key)
                    log.exception("Overlay output mapping failed for %s / %s", item["id"], key)
            if unresolved:
                item["legacy_output_pending"] = sorted(unresolved)
                pending = True
            else:
                item.pop("legacy_output_pending", None)

    if changed:
        scene._dirty = True
    return changed, pending


def _discard_removed_inputs(scene, profile):
    from .model import ocr_rule_input_id

    device = profile.getDeviceNode(overlay_device_guid(), autocreate=False)
    if device is None:
        return
    valid = {
        trigger_id(item, trigger.key): trigger.input_type
        for page in scene.pages for item in page["widgets"] for trigger in widget_triggers(item)
    }
    valid.update(
        (ocr_rule_input_id(item["id"], rule["id"]), InputType.JoystickButton)
        for page in scene.pages for item in page["widgets"] for rule in item.get("ocr_rules", ())
    )
    for name, mode in list(device.modes.items()):
        for entry in list((mode.getConfig(InputType.OverlayButton) or {}).values()):
            ident = getattr(entry, "widget_id", None)
            if ident and valid.get(ident) != entry.getOverrideInputType():
                remove_overlay_input(ident, mode=name, profile=profile)


def reconcile_widget_outputs(scene, *, migrate=False):
    """Update the profile's device inputs when a layout is edited or restored."""
    from .overlay_input import restore_overlay_mappings_from_widgets

    _pressed_modes.clear()
    _preview_pressed_modes.clear()
    profile = gremlin.shared_state.current_profile
    if profile is None:
        return
    _discard_removed_inputs(scene, profile)
    _, pending = restore_overlay_mappings_from_widgets(scene, profile=profile, migrate=migrate, prefer_native=not migrate)
    if pending:
        profile.overlay_output_migration_pending = True


def load_profile_widget_outputs(profile):
    """After profile XML is hydrated, migrate the companion layout if its version check requested it."""
    from .model import OverlayScene
    from .overlay_input import restore_overlay_mappings_from_widgets

    _pressed_modes.clear()
    _preview_pressed_modes.clear()
    scene = OverlayScene(bind_events=False)
    data = scene.read_profile_layout(profile)
    if not data:
        profile.overlay_output_migration_pending = False
        return False
    scene.from_dict(data)
    _discard_removed_inputs(scene, profile)
    retry = profile.overlay_output_migration_pending
    changed, pending = restore_overlay_mappings_from_widgets(
        scene, profile=profile, migrate=retry and legacy_output_layout(data), prefer_native=True, retry=retry,
    )
    profile.overlay_layout_at_load = scene.to_dict()
    profile.overlay_output_migration_pending = pending
    return changed


def remap_widget_outputs(item, remaps=None, *, renamed=True):
    for key, xml in (item.get("containers") or {}).items():
        if xml:
            record = {"mapping_xml": xml}
            remap_overlay_mapping(
                record, remaps or {}, input_id=trigger_id(item, key) if renamed else None, regenerate_ids=renamed,
            )
            item["containers"][key] = record["mapping_xml"]


def update_widget_triggers(item, previous):
    """Synchronize just the inputs changed by editing a widget's trigger shape."""
    mappings = item.get("containers") or {}
    current = {trigger.key: trigger for trigger in widget_triggers(item)}
    for key, input_type in previous.items():
        trigger = current.get(key)
        if trigger is None or trigger.input_type != input_type:
            remove_overlay_input(trigger_id(item, key))
            if trigger is not None:
                mappings.pop(key, None)
    for key, trigger in current.items():
        if previous.get(key) != trigger.input_type:
            ident, title = trigger_id(item, key), trigger_title(item, trigger)
            if xml := mappings.get(key):
                apply_overlay_mapping_xml(ident, title, xml, input_type=trigger.input_type)
            elif gremlin.shared_state.current_profile is not None:
                ensure_overlay_input(ident, title, input_type=trigger.input_type)


def attach_copied_outputs(scene, widgets):
    """Load the portable mappings when widgets are created from a copy."""
    from .overlay_input import restore_overlay_mappings_from_widgets

    widgets = list(widgets)
    if widgets:
        restore_overlay_mappings_from_widgets(scene, pages=[{"widgets": widgets}])


def remove_widget_outputs(item):
    for trigger in widget_triggers(item):
        ident = trigger_id(item, trigger.key)
        _pressed_modes.pop(ident, None)
        _preview_pressed_modes.pop(ident, None)
        remove_overlay_input(ident)
    if item.get("type") == "ocr":
        from .model import ocr_rule_input_id

        for rule in item.get("ocr_rules") or ():
            remove_overlay_input(ocr_rule_input_id(item["id"], rule["id"]))
