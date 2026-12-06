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
from typing import Any

from lxml import etree as ElementTree

import dinput
import gremlin.event_handler
import gremlin.input_item
import gremlin.joystick_handling
import gremlin.shared_state
from gremlin.input_types import InputType
from gremlin.types import DeviceCategory, DeviceType, EventSourceType
from gremlin.util import read_guid, safe_read

syslog = logging.getLogger("system")


def overlay_device_guid():
    return gremlin.shared_state.overlay_tab_guid


def ensure_overlay_device():
    guid = overlay_device_guid()
    if gremlin.joystick_handling.getDevice(guid) is None:
        placeholder = dinput.DeviceSummary()
        placeholder.name = "Overlay/Web"
        placeholder.device_guid = guid
        placeholder.device_type = DeviceType.Overlay
        placeholder.device_category = DeviceCategory.Special
        gremlin.joystick_handling.upsertSpecialDevice(placeholder)
    return guid


class OverlayInputItem(gremlin.input_item.InputItem):
    """Profile InputItem for an overlay trigger, dispatched by its message key."""

    def __init__(self, mode_object=None, device_guid=None, *, input_type=InputType.JoystickButton):
        self._widget_id = ""
        self._title = ""
        if device_guid is None and mode_object is not None and getattr(mode_object, "parent", None) is not None:
            device_guid = getattr(mode_object.parent, "device_guid", None)
        if device_guid is None:
            device_guid = overlay_device_guid()
        ensure_overlay_device()
        super().__init__(
            mode_object,
            InputType.OverlayButton,
            device_guid=device_guid,
            custom_input_id_handler=self._handle_input_id_callback,
            override_input_type=input_type,
        )
        self.setInputIdCallback(self._handle_input_id_callback)
        self.setInputType(InputType.OverlayButton)
        self.set_trigger_type(input_type)

    def set_trigger_type(self, input_type):
        self.setOverrideInputType(input_type)
        self._is_button = input_type == InputType.JoystickButton
        self.is_axis = input_type == InputType.JoystickAxis
        if not self.is_axis:
            self.setAxisValue(0.0)

    def _handle_input_id_callback(self):
        return self

    @property
    def message_key(self) -> str:
        return str(self._widget_id or "")

    @property
    def widget_id(self) -> str:
        return self._widget_id

    @widget_id.setter
    def widget_id(self, value: str):
        self._widget_id = str(value or "")

    @property
    def title(self) -> str:
        return self._title

    @title.setter
    def title(self, value: str):
        self._title = str(value or "")

    @property
    def display_name(self) -> str:
        title = (self._title or "").strip()
        if title:
            return f"Overlay/Web · {title}"
        key = self._widget_id[:8] if self._widget_id else "?"
        return f"Overlay/Web · Button {key}"

    def getDisplayName(self, full: bool = True) -> str:
        return self.display_name if full else (self._title or self._widget_id or "Overlay/Web button")

    def parse_xml(self, node, data=None, extra_data=None):
        if node.tag not in ("input", "overlay", "action_containers"):
            return
        if node.get("guid"):
            self.setId(read_guid(node, "guid"))
        self._widget_id = safe_read(node, "widget-id", str, "")
        self._title = safe_read(node, "title", str, "")
        self.set_trigger_type(self.xml_trigger_type(node) or self.getOverrideInputType())

    @staticmethod
    def xml_trigger_type(node):
        return {
            "axis": InputType.JoystickAxis,
            "hat": InputType.JoystickHat,
            "button": InputType.JoystickButton,
        }.get(node.get("type") or node.get("trigger-type"))

    def from_xml(self, node, data=None, extra_data=None, *, defer_containers=False, input_type_name=None):
        for child in node:
            if child.tag in ("input", "overlay"):
                self.parse_xml(child, data, extra_data)
        if node.tag in ("input", "overlay", "action_containers"):
            self.parse_xml(node, data, extra_data)
        parent = node.getparent()
        if parent is None or parent.tag not in ("mode", "gate", "states", "voices"):
            wrapper = ElementTree.Element("device")
            wrapper.set("type", "overlay")
            mode = ElementTree.SubElement(wrapper, "mode")
            mode.set("name", str(getattr(self, "profile_mode", None) or "Default"))
            mode.append(node)
        extra = dict(extra_data or {})
        extra.setdefault("input_item", self)
        input_type = self.getOverrideInputType()
        extra["input_type"] = InputType.OverlayButton
        extra["override_input_type"] = input_type
        extra.setdefault("mode_object", getattr(self, "parent", None))
        super().from_xml(node, data, extra, defer_containers=True)
        self.set_trigger_type(input_type)
        if not defer_containers:
            self._load_containers_from_xml(node, extra)

    def to_xml(self, parent_node=None):
        node = ElementTree.Element("overlay")
        node.set("guid", str(self.id))
        node.set("widget-id", self._widget_id or "")
        node.set("title", self._title or "")
        node.set("type", InputType.to_string(self.getOverrideInputType()))
        super().to_xml(node)
        return node

    def __hash__(self):
        key = self.message_key
        return hash(key) if key else hash(self.id)

    def __eq__(self, other):
        if isinstance(other, OverlayInputItem):
            return self.message_key == other.message_key
        if isinstance(other, str):
            return self.message_key == other
        return False


def _edit_mode() -> str | None:
    return gremlin.shared_state.edit_mode or gremlin.shared_state.current_mode


def _profile_mode_names(profile=None) -> list[str]:
    names: list[str] = []
    profile = profile or gremlin.shared_state.current_profile
    if profile is not None:
        try:
            raw = profile.get_modes() if hasattr(profile, "get_modes") else profile.mode_list()
            for mode in raw or []:
                name = mode if isinstance(mode, str) else str(getattr(mode, "name", "") or "")
                if name and name not in names:
                    names.append(name)
        except Exception:
            pass
    current = _edit_mode()
    if current and not names:
        names.append(current)
    master = getattr(gremlin.shared_state, "master_mode", None)
    if master:
        names = [name for name in names if name != master]
    if not names:
        names = ["Default"]
    return names


def _mode_node(mode: str | None = None, *, profile=None, create=False):
    profile = profile or gremlin.shared_state.current_profile
    if not hasattr(profile, "getDeviceNode"):
        return None
    if mode is None:
        names = _profile_mode_names(profile)
        edit_mode = _edit_mode()
        mode = edit_mode if edit_mode in names else names[0]
    guid = ensure_overlay_device() if create else overlay_device_guid()
    device_node = profile.getDeviceNode(guid, autocreate=create)
    if device_node is None:
        return None
    if not create:
        return device_node.modes.get(mode)
    device = gremlin.joystick_handling.getDevice(guid)
    if device is not None:
        device_node.device = device
    return device_node.ensure_mode_exists(mode)


def find_overlay_input(widget_id: str, mode: str | None = None, *, profile=None) -> OverlayInputItem | None:
    widget_id = str(widget_id or "")
    if not widget_id:
        return None
    if mode:
        return find_overlay_input_in_mode(widget_id, mode, profile=profile)
    mapped = None
    for name in _profile_mode_names(profile):
        item = find_overlay_input_in_mode(widget_id, name, profile=profile)
        if item is None:
            continue
        if overlay_input_has_mappings(item):
            return item
        if mapped is None:
            mapped = item
    return mapped


def find_overlay_input_in_mode(widget_id: str, mode: str | None, *, profile=None) -> OverlayInputItem | None:
    widget_id = str(widget_id or "")
    if not widget_id:
        return None
    mode_object = _mode_node(mode, profile=profile)
    if mode_object is None:
        return None
    config = mode_object.getConfig(InputType.OverlayButton) or {}
    item = config.get(widget_id)
    if isinstance(item, OverlayInputItem):
        return item
    for existing in config.values():
        if isinstance(existing, OverlayInputItem) and existing.widget_id == widget_id:
            return existing
    return None


def overlay_input_has_mappings(item: OverlayInputItem | None) -> bool:
    if item is None:
        return False
    try:
        if item.hasContainers:
            return True
    except Exception:
        pass
    return False


def _mapping_note_text(value) -> str:
    text = str(value or "").strip()
    return text if text else "-"


def _mapping_type_name(obj, fallback: str) -> str:
    name = str(getattr(obj, "name", None) or "").strip()
    return name or fallback


def overlay_mapping_summary_lines(item: OverlayInputItem | None) -> list[str]:
    if item is None or not overlay_input_has_mappings(item):
        return ["No bindings"]
    description = str(getattr(item, "_description", None) or "").strip()
    lines = [f"Description: {description if description else '-'}"]
    try:
        containers = list(item.containers)
    except Exception:
        return lines
    for container in containers:
        actions = []
        try:
            for action_set in container.action_sets or []:
                if not action_set:
                    continue
                for action in action_set:
                    if action is not None:
                        actions.append(action)
        except Exception:
            actions = []
        lines.append(
            f"{_mapping_type_name(container, 'Container')}, Notes: {_mapping_note_text(getattr(container, 'comment', None))}"
        )
        for action in actions:
            lines.append(
                f"{_mapping_type_name(action, 'Action')}, Notes: {_mapping_note_text(getattr(action, 'comment', None))}"
            )
    return lines


def overlay_mapping_summary(item: OverlayInputItem | None) -> str:
    return "\n".join(overlay_mapping_summary_lines(item))


def dump_overlay_mapping_xml(item: OverlayInputItem | None) -> str:
    if item is None or not overlay_input_has_mappings(item):
        return ""
    try:
        node = item.to_xml()
        if node is None:
            return ""
        # Like gated-axis sub-inputs, portable mappings wrap an InputItem's
        # container children and declare the trigger's input type on the node.
        node.tag = "action_containers"
        return ElementTree.tostring(node, encoding="unicode")
    except Exception as err:
        syslog.error(f"OBS OVERLAY: mapping xml dump failed: {err}")
        return ""


def write_widget_mapping_xml(
    widget: dict[str, Any] | None,
    item: OverlayInputItem | None = None,
    *,
    persist_empty: bool = False,
):
    if not isinstance(widget, dict):
        return
    widget_id = str(widget.get("id") or "")
    live = item if item is not None else find_overlay_input(widget_id)
    xml = dump_overlay_mapping_xml(live)
    if xml:
        widget["mapping_xml"] = xml
    elif persist_empty:
        widget.pop("mapping_xml", None)


def _mapping_xml_root(fragment):
    if fragment.tag in ("overlay", "input", "action_containers"):
        return fragment
    for child in fragment.iter():
        if child.tag in ("overlay", "input", "action_containers"):
            return child
    return fragment


def _load_mapping_containers(item: OverlayInputItem, xml_text: str) -> bool:
    import gremlin.plugin_manager

    parser = ElementTree.XMLParser(resolve_entities=False, no_network=True)
    fragment = _mapping_xml_root(ElementTree.fromstring(xml_text, parser))
    if fragment.tag not in ("overlay", "input", "action_containers"):
        syslog.warning("OBS OVERLAY: mapping xml is not an overlay node")
        return False
    declared_type = item.xml_trigger_type(fragment)
    if declared_type is not None and declared_type != item.getOverrideInputType():
        syslog.warning("OBS OVERLAY: saved mapping has a different input type for %s", item.widget_id)
        return False
    extra = {
        "input_type": item.getOverrideInputType(),
        "input_item": item,
        "mode_object": getattr(item, "parent", None),
    }
    item.from_xml(fragment, item, extra)
    if overlay_input_has_mappings(item):
        item.setInputType(InputType.OverlayButton)
        return True
    plugin_manager = gremlin.plugin_manager.ContainerPlugins()
    item.containers.clear()
    extra = {"input_type": item.getOverrideInputType(), "input_item": item}
    for child in fragment.findall("container"):
        if child.tag != "container":
            continue
        tag = child.get("type")
        if tag not in plugin_manager.tag_map:
            continue
        new_container = plugin_manager.tag_map[tag](item, extra_data=extra)
        new_container.from_xml(child, item, extra)
        item.containers.addContainer(new_container)
    item.setInputType(InputType.OverlayButton)
    ok = overlay_input_has_mappings(item)
    if not ok:
        syslog.warning(f"OBS OVERLAY: mapping xml parsed with no containers ({item.widget_id})")
    return ok


def apply_overlay_mapping_xml(widget_id: str, title: str, xml_text: str, *, input_type=InputType.JoystickButton, profile=None) -> OverlayInputItem | None:
    text = str(xml_text or "").strip()
    if not text:
        remove_overlay_input(widget_id, profile=profile)
        return None
    loaded = None
    for mode in _profile_mode_names(profile):
        item = ensure_overlay_input(widget_id, title, mode, input_type=input_type, profile=profile)
        if item is None:
            continue
        try:
            if dump_overlay_mapping_xml(item) == text or _load_mapping_containers(item, text):
                loaded = item
        except Exception as err:
            syslog.error(f"OBS OVERLAY: mapping xml load failed ({mode}): {err}")
    return loaded


def write_ocr_rule_mapping_xml(
    widget: dict[str, Any] | None,
    rule: dict[str, Any] | None,
    item: OverlayInputItem | None = None,
    *,
    persist_empty: bool = False,
):
    """Persist mapping XML onto an OCR rule (same pattern as button widgets)."""
    if not isinstance(widget, dict) or not isinstance(rule, dict):
        return
    from .model import ocr_rule_input_id

    input_id = ocr_rule_input_id(str(widget.get("id") or ""), str(rule.get("id") or ""))
    live = item if item is not None else find_overlay_input(input_id)
    xml = dump_overlay_mapping_xml(live)
    if xml:
        rule["mapping_xml"] = xml
    elif persist_empty:
        rule.pop("mapping_xml", None)


def sync_overlay_mappings_to_widgets(scene) -> None:
    if scene is None:
        return
    from .model import normalize_ocr_rules

    for page in getattr(scene, "pages", None) or []:
        for widget in page.get("widgets") or []:
            if widget.get("type") == "ocr":
                live = []
                for rule in normalize_ocr_rules(widget.get("ocr_rules")):
                    write_ocr_rule_mapping_xml(widget, rule)
                    live.append(rule)
                if live:
                    widget["ocr_rules"] = live


def remap_overlay_mapping(mapping, remaps, *, input_id=None, regenerate_ids=False) -> None:
    xml = mapping.get("mapping_xml")
    if not xml:
        return
    try:
        parser = ElementTree.XMLParser(resolve_entities=False, no_network=True)
        root = ElementTree.fromstring(xml, parser)
    except (ValueError, ElementTree.XMLSyntaxError):
        return
    changed = False
    if input_id is not None:
        fragment = _mapping_xml_root(root)
        fragment.set("widget-id", input_id)
        fragment.attrib.pop("guid", None)
        changed = True
    if regenerate_ids:
        from uuid import uuid4

        identities = {}
        for element in root.iter():
            for attr in ("container_id", "action_id", "set-guid", "condition_id"):
                if ident := element.get(attr):
                    if ident not in identities:
                        identities[ident] = uuid4().hex
            if element.tag == "action-set" and (ident := element.get("guid")):
                if ident not in identities:
                    identities[ident] = uuid4().hex
        for element in root.iter():
            for attr, value in element.attrib.items():
                if value in identities:
                    element.set(attr, identities[value])
        changed = True
    for action in root.iter("map_to_overlay"):
        ids = remaps.get(action.get("target-kind", "page"), {})
        for target in action.findall("target"):
            new_id = ids.get(target.get("id"))
            if new_id:
                target.set("id", new_id)
                changed = True
    if changed:
        mapping["mapping_xml"] = ElementTree.tostring(root, encoding="unicode")


def restore_overlay_mappings_from_widgets(scene, *, pages=None, profile=None, migrate=False, prefer_native=False, retry=False):
    profile = profile or gremlin.shared_state.current_profile
    if scene is None or profile is None or not hasattr(profile, "getDeviceNode"):
        return False, False
    from .model import normalize_ocr_rules, ocr_rule_input_id
    from .widget_outputs import prepare_widget_outputs

    changed, pending = prepare_widget_outputs(
        scene, pages=pages, profile=profile, migrate=migrate, prefer_native=prefer_native, retry=retry,
    )
    for page in (scene.pages if pages is None else pages):
        for widget in page.get("widgets") or []:
            if widget.get("type") == "ocr":
                widget_id = str(widget.get("id") or "")
                rules = normalize_ocr_rules(widget.get("ocr_rules"))
                for rule in rules:
                    rule_id = str(rule.get("id") or "")
                    input_id = ocr_rule_input_id(widget_id, rule_id)
                    title = f"OCR · {rule.get('name') or rule.get('display_name') or 'Rule'}"
                    native = find_overlay_input(input_id, profile=profile) if prefer_native else None
                    if overlay_input_has_mappings(native):
                        rule["mapping_xml"] = dump_overlay_mapping_xml(native)
                    elif xml := rule.get("mapping_xml"):
                        apply_overlay_mapping_xml(input_id, title, str(xml), profile=profile)
                    else:
                        remove_overlay_input(input_id, profile=profile)
                widget["ocr_rules"] = rules
    if pending:
        profile.overlay_output_migration_pending = True
    return changed, pending

def ensure_overlay_input(widget_id: str, title: str = "", mode: str | None = None, *, input_type=InputType.JoystickButton, profile=None) -> OverlayInputItem | None:
    widget_id = str(widget_id or "")
    if not widget_id:
        return None
    profile = profile or gremlin.shared_state.current_profile
    if not hasattr(profile, "getDeviceNode"):
        return None
    mode_object = _mode_node(mode, profile=profile, create=True)
    if mode_object is None:
        return None
    existing = find_overlay_input_in_mode(widget_id, mode, profile=profile)
    if existing is not None:
        if existing.getOverrideInputType() != input_type:
            existing.set_trigger_type(input_type)
        if title:
            existing.title = title
        return existing
    guid = overlay_device_guid()
    item = OverlayInputItem(mode_object=mode_object, device_guid=guid, input_type=input_type)
    item.widget_id = widget_id
    item.title = title or ""
    mode_object.addInputItem(item)
    try:
        profile.registry.registerInputItem(item)
    except Exception:
        pass
    return item


def remove_overlay_input(widget_id: str, mode: str | None = None, *, profile=None):
    widget_id = str(widget_id or "")
    if not widget_id:
        return
    profile = profile or gremlin.shared_state.current_profile
    if profile is None:
        return
    modes = [mode] if mode else _profile_mode_names(profile)
    for name in modes:
        item = find_overlay_input_in_mode(widget_id, name, profile=profile)
        if item is None:
            continue
        try:
            profile.registry.removeInputItem(item)
        except Exception:
            pass
        try:
            mode_object = item.parent
            if mode_object is not None:
                mode_object.delete_data(InputType.OverlayButton, item)
        except Exception:
            pass


def copy_overlay_mappings(source_widget_id: str, dest_widget_id: str, dest_title: str = ""):
    src = find_overlay_input(source_widget_id)
    dest = ensure_overlay_input(dest_widget_id, dest_title)
    if src is None or dest is None:
        return dest
    try:
        import gremlin.plugin_manager

        plugin_manager = gremlin.plugin_manager.ContainerPlugins()
        dest.containers.clear()
        for container in list(src.containers):
            node = container.to_xml()
            if node is None:
                continue
            tag = node.get("type") or getattr(container, "tag", None)
            if tag not in plugin_manager.tag_map:
                continue
            new_container = plugin_manager.tag_map[tag](dest)
            extra = {"input_type": InputType.JoystickButton}
            new_container.from_xml(node, dest, extra)
            dest.containers.addContainer(new_container)
    except Exception as err:
        syslog.error(f"OBS OVERLAY: copy mappings failed: {err}")
    try:
        from gremlin.ui.obs_overlay import OverlayManager

        dest_widget = OverlayManager().scene.widget_by_id(dest_widget_id)
        write_widget_mapping_xml(dest_widget, dest)
    except Exception:
        pass
    return dest


def emit_overlay_button_event(
    input_item: OverlayInputItem,
    is_pressed: bool,
    *,
    extra_data: dict[str, Any] | None = None,
) -> bool:
    return emit_overlay_event(input_item, is_pressed, extra_data=extra_data)


def emit_overlay_event(input_item, value, *, extra_data=None, mode=None):
    if input_item is None:
        return False
    input_type = input_item.getOverrideInputType()
    is_axis = input_type == InputType.JoystickAxis
    is_pressed = bool(value) if input_type == InputType.JoystickButton else value != (0, 0) if not is_axis else False
    if is_axis:
        value = float(value)
        input_item.setAxisValue(value)
    elif input_type == InputType.JoystickButton:
        value = float(is_pressed)
    event = gremlin.event_handler.Event(
        InputType.OverlayButton,
        input_item,
        overlay_device_guid(),
        is_pressed=is_pressed,
        is_axis=is_axis,
        value=value,
        raw_value=value,
        mode=mode,
        override_input_type=input_type,
        extra_data={"input_item": input_item, **(extra_data or {})},
        source=EventSourceType.Overlay,
    )
    el = gremlin.event_handler.EventListener()
    try:
        el.overlay_event.emit(event)
    except Exception:
        pass
    try:
        el.joystick_event_ui.emit(event)
    except Exception:
        pass
    if not gremlin.shared_state.is_running:
        try:
            el.joystick_event.emit(event)
        except Exception:
            pass
    return True


def emit_overlay_widget_button(widget: dict[str, Any] | None, is_pressed: bool) -> bool:
    if not widget:
        return False
    widget_id = str(widget.get("id") or "")
    from .model import widget_display_name

    item = find_overlay_input(widget_id) or ensure_overlay_input(widget_id, widget_display_name(widget))
    if item is None or not overlay_input_has_mappings(item):
        return False
    return emit_overlay_button_event(item, is_pressed)


def _event_button_id(event) -> int | None:
    ident = getattr(event, "identifier", None)
    if isinstance(ident, bool):
        return None
    if isinstance(ident, int):
        return ident
    try:
        return int(ident)
    except (TypeError, ValueError):
        return None


class OverlayLookForwarder:
    """While the profile runs, Follow-input look sources fire overlay Map… actions."""

    def __init__(self):
        self._hooked = False
        self._last: dict[str, bool] = {}
        self._forwarding = False

    def start(self):
        return

    def stop(self):
        if not self._hooked:
            return
        el = gremlin.event_handler.EventListener()
        for signal, slot in (
            (el.joystick_event, self._on_joystick),
            (el.vjoy_output_event, self._on_virtual_output),
            (el.state_event, self._on_state),
            (el.runtime_mode_changed, self._on_mode),
            (el.keyboard_event, self._on_keyboard),
        ):
            try:
                signal.disconnect(slot)
            except Exception:
                pass
        self._hooked = False
        self._last.clear()

    def _follow_buttons(self):
        from .model import BUTTON_WIDGET_TYPES, button_appearance_mode

        try:
            from gremlin.ui.obs_overlay import OverlayManager

            pages = OverlayManager().scene.pages or []
        except Exception:
            return
        for page in pages:
            for widget in page.get("widgets") or []:
                if widget.get("type") in BUTTON_WIDGET_TYPES and button_appearance_mode(widget) == "follow":
                    yield widget

    def _fire(self, widget: dict[str, Any], pressed: bool):
        if bool(widget.get("binding", {}).get("invert")):
            pressed = not pressed
        widget_id = str(widget.get("id") or "")
        if widget_id and self._last.get(widget_id) is pressed:
            return
        if self._forwarding:
            return
        self._forwarding = True
        try:
            if emit_overlay_widget_button(widget, pressed) and widget_id:
                self._last[widget_id] = pressed
        finally:
            self._forwarding = False

    def _on_joystick(self, event):
        if self._forwarding or not gremlin.shared_state.is_running:
            return
        if getattr(event, "event_type", None) != InputType.JoystickButton:
            return
        if getattr(event, "source", None) == EventSourceType.Overlay:
            return
        from .bindings import binding_source, overlay_virtual_device, overlay_virtual_key
        from gremlin.util import compare_guid

        bid = _event_button_id(event)
        if bid is None:
            return
        pressed = bool(getattr(event, "is_pressed", False))
        for widget in self._follow_buttons():
            binding = widget.get("binding") or {}
            source = binding_source(binding)
            want = int(binding.get("input_id") or 0)
            if want <= 0 or bid != want:
                continue
            if source == "physical":
                if compare_guid(event.device_guid, binding.get("device_guid")):
                    self._fire(widget, pressed)
            elif source == "vjoy":
                guid = binding.get("device_guid")
                device = overlay_virtual_device(overlay_virtual_key(binding))
                if (guid and compare_guid(event.device_guid, guid)) or (
                    device is not None and compare_guid(event.device_guid, device.device_guid)
                ):
                    self._fire(widget, pressed)

    def _on_virtual_output(self, event):
        if self._forwarding or not gremlin.shared_state.is_running:
            return
        event_type = getattr(event, "event_type", None) or getattr(event, "input_type", None)
        if event_type != InputType.JoystickButton:
            return
        from .bindings import binding_source, overlay_virtual_device, overlay_virtual_key
        from gremlin.util import compare_guid

        legacy_id = int(getattr(event, "vjoy_id", 0) or 0)
        guid = getattr(event, "device_guid", None)
        bid = _event_button_id(event) or int(getattr(event, "input_id", 0) or 0)
        pressed = bool(getattr(event, "value", False))
        for widget in self._follow_buttons():
            binding = widget.get("binding") or {}
            if binding_source(binding) != "vjoy" or int(binding.get("input_id") or 0) != bid or bid <= 0:
                continue
            key = overlay_virtual_key(binding)
            if guid:
                device = overlay_virtual_device(key)
                if compare_guid(guid, binding.get("device_guid")) or (
                    device is not None and compare_guid(guid, device.device_guid)
                ):
                    self._fire(widget, pressed)
            elif legacy_id > 0 and key == legacy_id:
                self._fire(widget, pressed)

    def _on_state(self, event):
        if self._forwarding or not gremlin.shared_state.is_running:
            return
        from .bindings import binding_source, resolve_overlay_state

        ident = getattr(event, "identifier", None)
        key = getattr(ident, "key", None) if ident is not None and not isinstance(ident, str) else ident
        key = str(key or "").strip()
        pressed = bool(getattr(event, "is_pressed", getattr(event, "value", False)))
        for widget in self._follow_buttons():
            binding = widget.get("binding") or {}
            if binding_source(binding) != "state":
                continue
            state = resolve_overlay_state(binding)
            name = str(getattr(state, "key", None) or binding.get("state_name") or "").strip()
            if name and name == key:
                self._fire(widget, pressed)

    def _on_mode(self, new_mode: str):
        if self._forwarding or not gremlin.shared_state.is_running:
            return
        from .bindings import binding_source, resolve_overlay_mode

        current = str(new_mode or "").strip()
        for widget in self._follow_buttons():
            binding = widget.get("binding") or {}
            if binding_source(binding) != "mode":
                continue
            _mid, name = resolve_overlay_mode(binding.get("mode_id"), binding.get("mode_name"))
            self._fire(widget, bool(name) and current == name)

    def _on_keyboard(self, event):
        if self._forwarding or not gremlin.shared_state.is_running:
            return
        from .bindings import binding_source, read_button

        for widget in self._follow_buttons():
            binding = widget.get("binding") or {}
            if binding_source(binding) != "keyboard":
                continue
            self._fire(widget, bool(read_button(binding)))


_look_forwarder = OverlayLookForwarder()


def start_look_forwarder():
    _look_forwarder.start()


def stop_look_forwarder():
    _look_forwarder.stop()
