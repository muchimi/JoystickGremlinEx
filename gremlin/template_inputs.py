"""Secondary input bindings in shared template XML."""

from dataclasses import dataclass
import json
import uuid

from lxml import etree

from gremlin.device_remap import guid_key
from gremlin.input_types import InputType


JOYSTICK_KINDS = ("axis", "button", "hat")


@dataclass(frozen=True)
class InputBinding:
    device: str = ""
    input_id: int = 0
    input_guid: str = ""
    keys: tuple = ()

    def to_xml(self, key):
        node = etree.Element("template-input-binding", key=key)
        if self.keys:
            for virtual, scan, extended in self.keys:
                etree.SubElement(node, "latched-key", attrib={
                    "virtual-code": str(virtual), "scan-code": str(scan), "extended": str(extended),
                })
        else:
            node.set("device", self.device)
            node.set("input-id", str(self.input_id))
            if self.input_guid:
                node.set("input-guid", self.input_guid)
        return node


@dataclass(frozen=True)
class TemplateInput:
    key: str
    location: str
    kind: str
    original: InputBinding
    node: etree._Element
    device_attr: str = ""
    input_attr: str = ""
    guid_attr: str = ""

    @property
    def accepts_keyboard(self):
        if self.kind == "keyboard":
            return True
        return (self.kind in ("button", "hat") and self.device_attr == "stepped-device-id"
                and self.node.get("latched", "true").casefold() in ("1", "true", "yes")
                and self.node.get("step-mode", "").casefold() != "velocity")


def _positive_id(value):
    try:
        number = int(value)
    except (TypeError, ValueError):
        return 0
    return number if number > 0 else 0


def _key_chord(nodes):
    keys = []
    for node in nodes:
        try:
            virtual = int(node.get("virtual-code", "0"))
            scan = int(node.get("scan-code", "0"))
        except ValueError:
            continue
        if virtual or scan:
            keys.append((virtual, scan, node.get("extended", "").lower() in ("1", "true")))
    return tuple(keys)


def read_bindings(node):
    bindings = {}
    for child in node.findall("template-input-binding"):
        key = child.get("key")
        if not key:
            continue
        keys = _key_chord(child.findall("latched-key"))
        if keys:
            bindings[key] = InputBinding(keys=keys)
            continue
        device = guid_key(child.get("device"))
        input_id = _positive_id(child.get("input-id"))
        if device and input_id:
            bindings[key] = InputBinding(device, input_id, child.get("input-guid", ""))
    return bindings


def _path(node):
    return node.getroottree().getelementpath(node)


def _owner_id(node):
    for owner in (node, *node.iterancestors()):
        for attr in ("condition_id", "action_id", "container_id"):
            if value := owner.get(attr):
                return guid_key(value) or value
    return _path(node)


def _action_label(node):
    label = {"vjoyremap": "Virtual Remap", "map-to-osc-ex": "Map to OSC Ex"}.get(
        node.tag, node.tag.replace("-", " ").title()
    )
    if node.tag == "map-to-osc-ex" and node.get("command"):
        label = f"{label} · {node.get('command')}"
    return label


def _location(node, role):
    parts = []
    for owner in (*reversed(list(node.iterancestors())), node):
        if owner.tag == "container":
            label = owner.get("type", "Container").replace("-", " ").title()
        elif owner.tag == "action-set" and len(owner.getparent().findall("action-set")) > 1:
            label = owner.get("description") or "Action set"
        elif owner.tag in ("gate", "range"):
            label = owner.tag.title()
        elif owner.get("action_id"):
            label = _action_label(owner)
        else:
            continue
        if owner.get("comment"):
            label = f"{label}: {owner.get('comment')}"
        parent = owner.getparent()
        siblings = parent.findall(owner.tag) if parent is not None else []
        if len(siblings) > 1:
            label = f"{label} {siblings.index(owner) + 1}"
        parts.append(label)
    return " / ".join([*parts, role])


def _binding(node, role, kind, device_attr, input_attr, guid_attr="", *, slot="", allow_unassigned=False):
    device = guid_key(node.get(device_attr)) or ""
    input_id = _positive_id(node.get(input_attr))
    if kind not in JOYSTICK_KINDS or (not allow_unassigned and (not device or not input_id)):
        return None
    key = json.dumps((_owner_id(node), node.tag, device_attr, kind, slot), separators=(",", ":"))
    return TemplateInput(key, _location(node, role), kind,
                         InputBinding(device, input_id, node.get(guid_attr, "") if guid_attr else ""),
                         node, device_attr, input_attr, guid_attr)


def _row_id(node):
    # Give rows in older exports a stable identity before cloning them for editing.
    value = node.get("binding-id")
    if not value:
        value = uuid.uuid5(uuid.NAMESPACE_URL, f"gex-{node.tag}:{_owner_id(node)}:{_path(node)}").hex
        node.set("binding-id", value)
    return value


def template_inputs(root):
    """Find configured secondary controls without treating output fields as inputs."""
    for node in root.iter():
        parent = node.getparent()
        if node.tag == "container":
            attribute = "container_id"
        elif node.tag == "condition" and node.get("condition-type") == "joystick":
            attribute = "condition_id"
        elif parent is not None and parent.tag == "action-set":
            attribute = "action_id"
        else:
            continue
        if not node.get(attribute):
            node.set(attribute, uuid.uuid5(uuid.NAMESPACE_URL, f"gex-template:{_path(node)}").hex)

    for node in root.iter("vjoyremap", "merge-data", "switch", "osc-arg", "condition"):
        entry = None
        if node.tag == "merge-data":
            merge = node.getparent()
            action = merge.getparent()
            if action is not None and "merge_device_id" in action.attrib and "merge_input_id" in action.attrib:
                continue  # The Virtual Remap reader uses the legacy source when both forms are present.
            index = merge.findall("merge-data").index(node) + 1
            entry = _binding(node, f"Merged axis {index}", "axis", "device-id", "input-id", "input-guid",
                             slot=_row_id(node), allow_unassigned=True)
            override = node.find("override-input")
            if override is not None and override.get("input-type", "3") == "3" and node.get("operation") in ("switch-override", "16"):
                if entry is not None:
                    yield entry
                entry = _binding(override, f"Merge step {index} override button", "button", "device-guid", "input-id",
                                 "input-guid", slot=_row_id(node))
        elif node.tag == "vjoyremap":
            mode = node.get("mode", "").casefold().replace("-", "").replace("_", "")
            if mode in ("vjoymergeaxis", "20") and "merge_device_id" in node.attrib and "merge_input_id" in node.attrib:
                entry = _binding(node, "Merged axis", "axis", "merge_device_id", "merge_input_id", allow_unassigned=True)
            elif mode in ("vjoyaxistohat", "28"):
                yield _binding(node, "Hat Y axis", "axis", "y-device", "y-axis", "y-guid", allow_unassigned=True)
                modifier = node.find("hat-modifier")
                if modifier is not None and modifier.get("input-type") == "3":
                    entry = _binding(modifier, "Hat modifier", "button", "device-guid", "input-id", "input-guid")
            elif mode in ("vjoysetaxisstepped", "22"):
                step_mode = node.get("step-mode", "").casefold()
                latched = node.get("latched", "true").casefold() in ("1", "true", "yes")
                if latched or "pid" in step_mode:
                    role = "Encoder secondary input" if step_mode == "encoder" else "Stepped axis secondary input"
                    if "pid" in step_mode and node.get("stepped-input-type") == "axis":
                        role = "PID feedback axis"
                    latch_type = node.get("latched-input-type", "")
                    momentary = node.find("momentary-input")
                    if momentary is not None:
                        if momentary.get("input-type", "3") == "3":
                            entry = _binding(momentary, role, "button", "device-guid", "input-id", "input-guid")
                    elif latch_type in ("key", "keylatched", "keyboard", "keyboardlatched", "keyboard-latched"):
                        keys = _key_chord(node.findall("latched-key"))
                        if keys:
                            key = json.dumps((_owner_id(node), node.tag, "latched-key", "keyboard"), separators=(",", ":"))
                            entry = TemplateInput(key, _location(node, f"{role} / Keyboard"), "keyboard",
                                                  InputBinding(keys=keys), node)
                    else:
                        entry = _binding(node, role, node.get("stepped-input-type", "button"),
                                         "stepped-device-id", "stepped-input-id", "stepped-input-guid")
        elif node.tag == "switch" and node.get("index", "").isdigit():
            index = int(node.get("index"))
            action_sets = node.getparent().findall("action-set")
            actions = [_action_label(action) for action in action_sets[index] if action.get("action_id")] if index < len(action_sets) else []
            role = f"Switch position {index + 1}"
            if actions:
                role = f"{role} · {', '.join(actions)}"
            entry = _binding(node, role, node.get("input-type", "button"),
                             "device_id", "input_id", "input-guid", slot=_row_id(node))
        elif node.tag == "osc-arg" and node.get("source-mode") == "device":
            index = node.getparent().findall("osc-arg").index(node) + 1
            entry = _binding(node, f"OSC argument {index} source", "axis", "device-guid", "axis", "input-guid",
                             slot=node.get("id") or str(index))
        elif node.tag == "condition" and node.get("condition-type") == "joystick":
            siblings = node.getparent().findall("condition")
            role = f"Joystick condition {siblings.index(node) + 1}" if len(siblings) > 1 else "Joystick condition"
            entry = _binding(node, role, node.get("input"), "device-guid", "id", "input-guid")
        if entry is not None:
            yield entry


def apply_bindings(root, bindings, loopback=None):
    """Apply per-input overrides to a private copy before loading the actions."""
    for entry in template_inputs(root):
        binding = bindings.get(entry.key, entry.original)
        if binding.keys or entry.kind == "keyboard":
            if entry.accepts_keyboard and binding != entry.original and binding.keys:
                for child in entry.node.findall("latched-key"):
                    entry.node.remove(child)
                entry.node.extend(binding.to_xml(entry.key))
                entry.node.set("latched-input-type", "keylatched")
                entry.node.set("stepped-input-type", "keylatched")
                for attr in ("stepped-device-id", "stepped-input-id", "stepped-input-guid", "stepped-hat-position"):
                    entry.node.attrib.pop(attr, None)
            continue
        if not binding.device or not binding.input_id:
            continue
        input_id = binding.input_id
        if loopback is not None and binding.input_guid and guid_key(loopback.device.device_guid) == binding.device:
            kind = InputType.to_enum(entry.kind)
            input_id = next(
                (index for index, control in loopback.controls[kind].items() if guid_key(control.guid) == guid_key(binding.input_guid)),
                None,
            )
            if input_id is None:
                input_id = loopback.missing_reference_slot(kind, binding.input_guid, binding.input_id)
        if binding != entry.original:
            entry.node.set(entry.device_attr, binding.device)
            if entry.node.tag == "condition" and binding.device != entry.original.device:
                from gremlin.joystick_handling import getDevice

                device = getDevice(binding.device)
                entry.node.set("device-name", device.name if device else binding.device)
            if entry.guid_attr:
                if binding.input_guid:
                    entry.node.set(entry.guid_attr, binding.input_guid)
                else:
                    entry.node.attrib.pop(entry.guid_attr, None)
        if binding != entry.original or input_id != entry.original.input_id:
            entry.node.set(entry.input_attr, str(input_id))
    return root


def annotate_template_inputs(root, loopback):
    if loopback is None:
        return
    device = guid_key(loopback.device.device_guid)
    for entry in template_inputs(root):
        if entry.guid_attr and entry.original.device == device:
            guid = loopback.reference_guid(InputType.to_enum(entry.kind), entry.original.input_id)
            if guid:
                entry.node.set(entry.guid_attr, str(guid))
