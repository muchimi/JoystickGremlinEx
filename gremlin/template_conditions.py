"""Condition groups stored on individual links to a catalog template."""

from dataclasses import dataclass

from lxml import etree


@dataclass(frozen=True)
class TemplateConditionGroup:
    key: str
    label: str
    activation: etree._Element
    overridden: bool


def _group_targets(root):
    for node in root.iterdescendants():
        if node.tag == "container":
            yield node, "activation-condition", f"container:{node.get('container_id')}"
        elif node.get("action_id"):
            yield node, "activation-condition", f"action:{node.get('action_id')}"
        elif node.tag == "mapping-condition" and node.get("condition_id"):
            yield node.getparent(), "mapping-condition", f"mapping:{node.get('condition_id')}"


def _find_group(owner, tag, key):
    if tag == "mapping-condition":
        return next(node for node in owner.findall(tag) if f"mapping:{node.get('condition_id')}" == key)
    return owner.find(tag)


def apply_condition_overrides(root, overrides):
    """Replace the selected groups in the private XML before action readers run."""
    for owner, tag, key in list(_group_targets(root)):
        if key not in overrides:
            continue
        replacement = etree.fromstring(overrides[key])
        previous = _find_group(owner, tag, key)
        replacement.tag = tag
        if tag == "mapping-condition":
            replacement.set("condition_id", previous.get("condition_id"))
        if previous is None:
            owner.append(replacement)
        else:
            owner.replace(previous, replacement)


def condition_groups(root, overrides, action_names, container_names):
    """List groups in mapping order, including empty groups that can be overridden."""
    for owner, tag, key in _group_targets(root):
        parts = []
        for node in (*reversed(list(owner.iterancestors())), owner):
            parent = node.getparent()
            siblings = parent.findall(node.tag) if parent is not None else []
            if node.tag == "container":
                name = node.get("type", "container")
                label = container_names.get(name, name.replace("-", " ").title())
            elif node.get("action_id"):
                label = action_names.get(node.tag, node.tag.replace("-", " ").title())
            elif node.tag == "action-set" and len(siblings) == 1 and not node.get("description"):
                continue
            elif node.tag in ("action-set", "gate", "range"):
                label = node.get("description") or node.tag.replace("-", " ").title()
            else:
                continue
            if len(siblings) > 1:
                label = f"{label} {siblings.index(node) + 1}"
            if node.get("comment"):
                label = f"{label} · {node.get('comment')}"
            parts.append(label)
        if tag == "mapping-condition":
            index = owner.findall(tag).index(_find_group(owner, tag, key)) + 1
            parts.append(f"Mapping conditions {index}")
        activation = _find_group(owner, tag, key)
        if activation is None:
            activation = etree.Element("activation-condition", rule="all")
        yield TemplateConditionGroup(key, " / ".join(parts), activation, key in overrides)


def read_condition_overrides(node):
    overrides = {}
    for child in node.findall("template-condition-override"):
        key = child.get("target")
        activation = child.find("activation-condition")
        if key and activation is not None and activation.get("rule") in ("all", "any"):
            overrides[key] = etree.tostring(activation)
    return overrides
