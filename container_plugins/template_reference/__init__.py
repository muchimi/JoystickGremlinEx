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


"""container for templated mappings

this container bridges the profile to an external template mapping entry.
The container also backs up the entries into the local profile in case the template is no longer available.

"""

import html
import logging
import sqlite3
import uuid
from contextlib import contextmanager
from io import BytesIO

from lxml import etree
from PySide6 import QtCore, QtWidgets

from gremlin.input_item import AbstractContainer, AbstractContainerWidget
from gremlin.plugin_manager import ActionPlugins, ContainerPlugins, clone_xml_for_paste, discard_pasted_conditions
from gremlin.template_catalog import TEMPLATE_SNAPSHOT_TAG, MappingTemplate, iter_live_xml, mapping_tree, normalized_kind, user_catalog
from gremlin.template_conditions import apply_condition_overrides, condition_groups, read_condition_overrides
from gremlin.template_inputs import apply_bindings, read_bindings, template_inputs
from gremlin.ui.ui_common import Icons, MessageBox, QDataPushButton, getHContainer

syslog = logging.getLogger("system")


def check_compatible(template, input_item):
    if template.input_kind != normalized_kind(input_item):
        raise ValueError("The template has a different input type.")
    manager = ContainerPlugins()
    names = input_item.get_valid_container_list()
    for node in mapping_tree(template.xml):
        factory = manager.tag_map.get(node.get("type"))
        if factory is None or factory.name not in names:
            raise ValueError(f"Container {node.get('type')!r} cannot be used on this input.")


def _linked_mapping_tree(template, bindings, condition_overrides):
    from gremlin.joystick_handling import active_loopback

    root = apply_bindings(mapping_tree(template.xml), bindings or {}, active_loopback())
    if condition_overrides:
        apply_condition_overrides(root, condition_overrides)
    return root


def materialize(template, input_item, bindings=None, *, condition_overrides=None, remapped_ids=None):
    check_compatible(template, input_item)
    root = _linked_mapping_tree(template, bindings, condition_overrides)
    return ContainerPlugins().load_template(BytesIO(etree.tostring(root)), input_item, remapped_ids=remapped_ids)


def dispose_mappings(containers):
    for container in containers:
        node = container.to_xml()
        if node is not None:
            discard_pasted_conditions(node)
        container.deleteLater()


class TemplateReferenceModel:
    """A projection over the input's ordered mapping model."""

    def __init__(self, input_item):
        self.input_item = input_item

    def __iter__(self):
        return (entry for entry in self.input_item.containers if isinstance(entry, TemplateReferenceContainer))

    def add(self, template, *, replace_mappings=False, bindings=None):
        item = self.input_item
        if item.locked:
            raise ValueError("Unlock the input before changing its mappings.")
        check_compatible(template, item)
        reference = TemplateReferenceContainer(item, template_id=template.id)
        reference._snapshot = template
        reference.input_bindings = dict(bindings or {})
        existing = [entry for entry in item.containers if not isinstance(entry, TemplateReferenceContainer)]
        model = item.containerModel
        model.pushSuspend()
        try:
            if replace_mappings:
                for entry in existing:
                    item.remove_container(entry)
            ContainerPlugins().set_container_data(item, reference)
            model.addContainer(reference)
        finally:
            model.popSuspend()
        return reference

    def detach(self, reference):
        item = self.input_item
        if item.locked or reference not in tuple(self):
            raise ValueError("This template entry cannot be changed.")
        containers = reference.instantiate()
        self.replace_references({reference: containers})
        return containers

    def replace_references(self, replacements):
        item = self.input_item
        model = item.containerModel
        manager = ContainerPlugins()
        desired = []
        for entry in model:
            desired.extend(replacements.get(entry, (entry,)))

        model.pushSuspend()
        try:
            for reference, containers in replacements.items():
                for container in containers:
                    if hasattr(container, "action_model"):
                        container.action_model = model
                    manager.set_container_data(item, container)
                    model.addContainer(container)
                item.remove_container(reference)
            for target, entry in enumerate(desired):
                current = model.unfilteredIndexOf(entry)
                if current != target:
                    model.swap(target, current, emit=False)
        finally:
            model.popSuspend()


def profile_template_references(profile):
    if profile is not None:
        for _, _, container, action_set, _ in profile._iter_mode_mappings():
            if action_set is None and isinstance(container, TemplateReferenceContainer):
                yield container


class ProfileTemplateConversion:
    """Prepare regular mappings before saving or editing the profile."""

    def __init__(self, references):
        self.references = references
        self.replacements = {}

    def __enter__(self):
        try:
            for reference in self.references:
                self.replacements[reference] = reference.instantiate()
        except Exception:
            self.discard()
            raise
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        self.discard()

    def discard(self):
        for containers in self.replacements.values():
            dispose_mappings(containers)
        self.replacements.clear()

    def replace_xml(self, root):
        by_id = {reference.id: containers for reference, containers in self.replacements.items()}
        links = [node for node in iter_live_xml(root, "container") if node.get("type") == "template-reference"]
        for node in links:
            containers = by_id.pop(node.get("container_id"))
            for container in containers:
                node.addprevious(container.to_xml())
            node.getparent().remove(node)
        if by_id:
            raise ValueError("Some linked templates were omitted from the saved profile.")

    def apply(self):
        by_input = {}
        for reference, containers in self.replacements.items():
            by_input.setdefault(reference.input_item, {})[reference] = containers
        for item, replacements in by_input.items():
            item.templateModel.replace_references(replacements)
            for reference in replacements:
                del self.replacements[reference]


class TemplateReferenceContainerWidget(AbstractContainerWidget):
    header_class = "template_container_title"

    def __init__(self, input_item, container, parent=None):
        super().__init__(input_item, container, parent)
        from gremlin.ui.template_catalog import catalog_events

        catalog_events.changed.connect(self._refresh_template)

    def _get_window_title(self):
        if template := self.container.catalog_entry():
            return f"Template: {template.name}"
        if saved := self.container.saved_entry:
            return f"Warning: Template missing from catalog · {saved.name}"
        return "Warning: Template missing from catalog"

    def _create_action_ui(self, container=None):
        from gremlin.ui.template_inputs import TemplateLatchList

        self.warning_icon = QtWidgets.QLabel()
        self.warning_icon.setPixmap(Icons.to_pixmap(Icons.warningIcon(), pixels=48))
        self.warning_icon.setAccessibleName("Missing template warning")
        self.description = QtWidgets.QLabel()
        self.description.setTextFormat(QtCore.Qt.TextFormat.PlainText)
        self.description.setWordWrap(True)
        description = QtWidgets.QHBoxLayout()
        description.addWidget(self.warning_icon)
        description.addWidget(self.description, 1)
        self.action_layout.addLayout(description)
        self.edit_button = QDataPushButton(
            "Edit template…", parent=self, clicked=self._edit, tooltip="Edit the shared template details, containers, and actions"
        )
        self.remap_button = QDataPushButton(
            "Remap other inputs…",
            parent=self._title_bar_widget,
            clicked=self._remap_other_inputs,
            tooltip="Remap inputs used by conditions or by actions that read the control without latching it",
        )
        self._title_bar_widget.extra_layout.addWidget(self.remap_button)
        self.detach_button = QDataPushButton(
            "Convert to internal mapping",
            parent=self,
            clicked=self._detach,
            tooltip="Convert the template reference to a regular profile internal mapping.\nThis breaks the link to the template and replaces it with mappings internal to the profile.",
        )
        self.action_layout.addWidget(getHContainer([self.edit_button, self.detach_button], right_stretch=True, widget_only=True))
        self.latched_input_list = TemplateLatchList(self._set_latched_input, parent=self)
        self.action_layout.addWidget(self.latched_input_list)
        self._refresh_template()

    def _create_condition_ui(self, container=None):
        from gremlin.ui.template_conditions import TemplateConditionList

        self.template_condition_list = TemplateConditionList(self.container, parent=self)
        self.activation_condition_layout.addWidget(self.template_condition_list)
        self.template_condition_list.changed.connect(lambda: self._update_container_ui(self.container))
        self.template_condition_list.changed.connect(self.container_modified.emit)

    def _refresh_template(self):
        if self.container is None:
            return
        catalog = self.container.catalog_entry()
        template = catalog or self.container.saved_entry
        self.edit_button.setEnabled(catalog is not None)
        self.detach_button.setEnabled(template is not None)
        self.warning_icon.setVisible(catalog is None)
        if catalog is not None:
            description = catalog.description or catalog.name
        elif template is not None:
            description = "This template is missing from the catalog. Choose Convert to internal mapping to keep the copy saved in this profile."
        else:
            description = f"Template {self.container.template_id} is missing from the catalog. Import it before converting this entry to a regular mapping."
        self.description.setText(description)
        self._other_inputs = self.latched_input_list.refresh(template, self.container.input_bindings)
        self.remap_button.setVisible(bool(self._other_inputs))
        self.collapsible_widget.setTitle(self._get_header_title())
        if hasattr(self, "template_condition_list"):
            self.template_condition_list.refresh()
            self._update_container_ui(self.container)

    def _edit(self):
        from gremlin.ui.template_catalog import edit_template

        template = self.container.catalog_entry()
        if template and not self.input_item.locked:
            edit_template(self, self.input_item, template)
            self._refresh_template()
            self.input_item.notifyContentChanged()

    def _detach(self):
        try:
            self.input_item.templateModel.detach(self.container)
        except (ValueError, OSError, sqlite3.Error, etree.XMLSyntaxError) as error:
            MessageBox(title="Convert template", prompt=str(error))

    def _set_latched_input(self, input_key, binding):
        if self.input_item.locked:
            return
        bindings = self.container.input_bindings
        if binding == bindings.get(input_key):
            return
        if binding is None:
            bindings.pop(input_key, None)
        else:
            bindings[input_key] = binding
        self.input_item.notifyContentChanged()

    def _remap_other_inputs(self):
        from gremlin.ui.template_inputs import choose_template_inputs

        template = self.container.mapping_entry()
        if template and self._other_inputs and not self.input_item.locked:
            bindings = choose_template_inputs(self, template, self.container.input_bindings, entries=self._other_inputs)
            if bindings is not None and bindings != self.container.input_bindings:
                self.container.input_bindings = bindings
                self.input_item.notifyContentChanged()
                if hasattr(self, "template_condition_list"):
                    self.template_condition_list.refresh()


class TemplateReferenceContainer(AbstractContainer):
    name = "Template"
    tag = "template-reference"
    catalog_only = True
    widget = TemplateReferenceContainerWidget

    def __init__(self, parent, node=None, extra_data=None, *, template_id=""):
        super().__init__(parent, node, custom_action_sets=True, extra_data=extra_data)
        self.template_id = template_id
        self.input_bindings = {}
        self.condition_overrides = {}
        self._snapshot = None
        self._expanded = []
        self._expanded_key = None
        self._virtual_button_enabled = False

    def catalog_entry(self):
        try:
            return user_catalog().get(self.template_id) if self.template_id else None
        except OSError, sqlite3.Error:
            syslog.exception("Unable to open the mapping template catalog")
            return None

    @property
    def saved_entry(self):
        return self._snapshot if self._snapshot is not None and self._snapshot.id == self.template_id else None

    def mapping_entry(self):
        return self.catalog_entry() or self.saved_entry

    def instantiate(self):
        template = self.mapping_entry()
        if template is None:
            raise ValueError(f"Import the missing template {self.template_id} before converting {self.input_item.display_name}.")
        item = self.input_item
        containers = materialize(template, item, self.input_bindings, condition_overrides=self.condition_overrides)
        try:
            for condition in (self.activation_condition, *self.mapping_conditions):
                if not condition.conditions:
                    continue
                for container in containers:
                    node = clone_xml_for_paste(condition.to_xml())
                    try:
                        container.load_mapping_condition(node, item.toExtraData())
                    except Exception:
                        discard_pasted_conditions(node)
                        raise
        except Exception:
            dispose_mappings(containers)
            raise
        return containers

    def _parse_xml(self, node, data=None, extra_data=None):
        try:
            self.template_id = str(uuid.UUID(node.get("template-id", "")))
        except ValueError:
            self.template_id = node.get("template-id", "")
        self.input_bindings = read_bindings(node)
        self.condition_overrides = read_condition_overrides(node)
        self._snapshot = None
        snapshot = node.find(TEMPLATE_SNAPSHOT_TAG)
        if snapshot is not None:
            try:
                payload = snapshot.find("container_template")
                if payload is not None:
                    xml = etree.tostring(payload, with_tail=False)
                elif snapshot.text and snapshot.text.strip():
                    # Older profiles stored the backup as escaped XML text.
                    xml = snapshot.text.encode("utf-8")
                else:
                    return
                payload = mapping_tree(xml)
                kind = snapshot.get("input-kind", normalized_kind(self.input_item))
                name = snapshot.get("name") or self.template_id
                self._snapshot = MappingTemplate(self.template_id, name, "", "", kind, etree.tostring(payload))
            except ValueError, etree.XMLSyntaxError:
                syslog.warning("Ignoring invalid saved mapping for template %s", self.template_id, exc_info=True)

    def _generate_xml(self):
        node = super()._generate_xml()
        node.set("template-id", self.template_id)
        for key, binding in sorted(self.input_bindings.items()):
            node.append(binding.to_xml(key))
        for key, activation in sorted(self.condition_overrides.items()):
            child = etree.SubElement(node, "template-condition-override", target=key)
            child.append(etree.fromstring(activation))
        template = self.mapping_entry()
        if template is not None:
            self._snapshot = template
            snapshot = etree.SubElement(node, TEMPLATE_SNAPSHOT_TAG, name=template.name, attrib={"input-kind": template.input_kind})
            snapshot.append(mapping_tree(template.xml))
        return node

    def condition_groups(self):
        template = self.mapping_entry()
        if template is None:
            return []
        root = _linked_mapping_tree(template, self.input_bindings, self.condition_overrides)
        actions = {tag: factory.name for tag, factory in ActionPlugins().tag_map.items()}
        containers = {tag: factory.name for tag, factory in ContainerPlugins().tag_map.items()}
        return list(condition_groups(root, self.condition_overrides, actions, containers))

    def set_condition_override(self, key, activation=None):
        if self.input_item.locked:
            return
        if activation is None:
            if self.condition_overrides.pop(key, None) is None:
                return
        else:
            self.condition_overrides[key] = etree.tostring(clone_xml_for_paste(activation))
        self.input_item.notifyContentChanged()

    def hasConditions(self):
        return super().hasConditions() or any(group.activation.find("condition") is not None for group in self.condition_groups())

    def report_details(self):
        from gremlin.device_remap import guid_key
        from gremlin.joystick_handling import active_loopback, all_joystick_devices
        from gremlin.ui.template_inputs import binding_label

        catalog = self.catalog_entry()
        template = catalog or self.saved_entry
        if template is None:
            return f"Missing template ({self.template_id})", []

        devices = {guid_key(device.device_guid): device for device in all_joystick_devices()}
        if loopback := active_loopback():
            devices[guid_key(loopback.device.device_guid)] = loopback.device
        try:
            root = apply_bindings(mapping_tree(template.xml), self.input_bindings)
            if self.condition_overrides:
                apply_condition_overrides(root, self.condition_overrides)
            title = template.name if catalog is not None else f"{template.name} (saved mapping)"
            return title, [(entry.location, binding_label(entry, entry.original, devices).replace("\n", " · ")) for entry in template_inputs(root)]
        except ValueError, etree.XMLSyntaxError, KeyError:
            syslog.exception("Unable to read report bindings for template %s", self.template_id)
            return f"{template.name} (unavailable)", []

    def to_html(self):
        """Render the link and its resolved secondary inputs as a visualizer label."""
        from gremlin.reporting import ReportTable

        title, bindings = self.report_details()
        table = ReportTable(cellpadding=4)
        table.addField("Template", html.escape(title))
        for role, control in bindings:
            table.addField(html.escape(role), html.escape(control))
        return table.to_html()

    @contextmanager
    def report_children(self):
        """Expose temporary mappings without replacing the runtime expansion."""
        template = self.mapping_entry()
        containers = []
        if template is not None:
            try:
                containers = materialize(template, self.input_item, self.input_bindings, condition_overrides=self.condition_overrides)
                containers.sort(key=lambda container: container.priority)
            except ValueError, OSError, etree.XMLSyntaxError, KeyError:
                syslog.exception("Unable to report template %s", self.template_id)
        try:
            yield containers
        finally:
            dispose_mappings(containers)

    def _generate_action_set_xml(self, parent_node):
        pass

    def _is_container_valid(self):
        # Missing catalog entries are retained in profile XML.
        return bool(self.template_id)

    def refresh_children(self):
        template = self.mapping_entry()
        key = (template.id, template.xml, normalized_kind(self.input_item), dict(self.input_bindings), dict(self.condition_overrides)) if template else None
        if key != self._expanded_key:
            dispose_mappings(self._expanded)
            self._expanded = []
            self._expanded_key = key
            if template is not None:
                try:
                    self._expanded = materialize(template, self.input_item, self.input_bindings, condition_overrides=self.condition_overrides)
                    self._expanded.sort(key=lambda container: container.priority)
                except ValueError, OSError, etree.XMLSyntaxError:
                    self._expanded_key = None
                    syslog.exception("Unable to load template %s for %s", self.template_id, self.input_item.display_name)
        if template is None:
            syslog.warning("Missing mapping template %s for %s", self.template_id, self.input_item.display_name)
        for child in self._expanded:
            child.template_entry = self
        return self._expanded

    def release_children(self):
        dispose_mappings(self._expanded)
        self._expanded = []
        self._expanded_key = None
        discard_pasted_conditions(self.to_xml())

    def hasOutput(self):
        return any(container.hasOutput() for container in self._expanded)

    def generate_callbacks(self, parent=None):
        for container in self._expanded:
            if container.hasOutput() and container.is_valid():
                yield from container.generate_callbacks(parent)


version = 1
name = "template-reference"
create = TemplateReferenceContainer
