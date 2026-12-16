"""Hardware-free checks for the SQLite mapping catalog and linked mappings."""

from dataclasses import replace
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from lxml import etree
from PySide6 import QtCore, QtTest, QtWidgets

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from gremlin import base_profile, event_handler, joystick_handling, keyboard, shared_state
from action_plugins.gated_axis import GatedAxis
from action_plugins.map_to_vjoy import MergeData, StepMode, VjoyRemap
from container_plugins import template_reference
from container_plugins.basic import BasicContainer
from container_plugins.switch import SwitchContainer, SwitchModeType
from gremlin.execution_graph import ExecutionContext
from gremlin.input_item import BaseModeCondition, ModeConditionWidget
from gremlin.template_catalog import MappingTemplate, TemplateCatalog, mapping_xml, read_export, write_export
from gremlin.template_inputs import InputBinding, apply_bindings, template_inputs
from gremlin.device_remap import guid_key
from gremlin.types import ActivationRule, VjoyAction
from gremlin.ui import mode_device, template_catalog, template_inputs as template_input_ui
from gremlin.ui.ui_common import Color, QStepTile
from gremlin.ui.loopback import AXIS, BUTTON, HAT


class CatalogTests(unittest.TestCase):
    def setUp(self):
        self.directory = Path(self.enterContext(TemporaryDirectory()))
        self.catalog = TemplateCatalog(self.directory / "templates.sqlite3")

    def test_identity_filter_export_and_archive(self):
        first = self.catalog.save(replace(MappingTemplate.new("linear"), name="Same", keywords="trim"))
        second = self.catalog.save(replace(MappingTemplate.new("momentary"), name="Same"))
        self.assertNotEqual(first.id, second.id)
        path = self.directory / "export.xml"
        write_export(path, [first, second])
        imported = read_export(path)
        self.assertEqual([entry.id for entry in imported], [first.id, second.id])
        self.assertEqual(imported[0].keywords, "trim")
        fresh_catalog = TemplateCatalog(self.directory / "portable.sqlite3")
        fresh_catalog.save(imported[1])
        self.assertIsNone(fresh_catalog.get(first.id))
        self.assertEqual(fresh_catalog.get(second.id).name, "Same")
        with self.assertRaises(ValueError):
            fresh_catalog.save_many([imported[0], replace(imported[1].duplicate(), name="")])
        self.assertIsNone(fresh_catalog.get(first.id))
        revised = self.catalog.save(replace(first, description="Edited"))
        with self.assertRaises(ValueError):
            self.catalog.save(first)
        self.catalog.delete(revised)
        self.assertEqual(self.catalog.entries("linear"), [])
        self.assertEqual(self.catalog.get(first.id).description, "Edited")
        self.assertTrue(self.catalog.get(first.id).archived)

    def test_nested_templates_are_rejected_on_save_import_and_export(self):
        original = self.catalog.save(replace(MappingTemplate.new("linear"), name="Original"))
        reference = f'<container type="template-reference" template-id="{original.id}"/>'.encode()
        for nested in (reference, b"<container_template/>"):
            xml = (b'<container_template><container type="basic"><action-set><gated-axis><axis>' + nested
                   + b'</axis></gated-axis></action-set></container></container_template>')
            invalid = replace(original, xml=xml)
            with self.subTest(nested=nested):
                with self.assertRaisesRegex(ValueError, "cannot contain other templates"):
                    self.catalog.save(invalid)
                self.assertEqual(self.catalog.get(original.id), original)
                path = self.directory / "catalog.xml"
                write_export(path, [original])
                before = path.read_bytes()
                with self.assertRaisesRegex(ValueError, "cannot contain other templates"):
                    write_export(path, [invalid])
                self.assertEqual(path.read_bytes(), before)
                export = etree.fromstring(before)
                entry = export.find("template")
                entry.replace(entry.find("container_template"), etree.fromstring(xml))
                path.write_bytes(etree.tostring(export))
                with self.assertRaisesRegex(ValueError, "cannot contain other templates"):
                    read_export(path)

    def test_secondary_input_fields_and_roles(self):
        device = "10000000000000000000000000000001"
        replacement = "10000000000000000000000000000002"
        root = etree.fromstring(f"""<container_template><container type="switch" container_id="switch-1">
          <switch index="1" device_id="{device}" input_id="4" input-type="hat"/>
          <action-set>
            <vjoyremap action_id="stepped" mode="VJoySetAxisStepped" button="91" step-mode="encoder"
              stepped-device-id="{device}" stepped-input-id="7" stepped-input-type="button"/>
            <vjoyremap action_id="keyboard" mode="VJoySetAxisStepped" step-mode="stepped" latched-input-type="keylatched">
              <latched-key virtual-code="65" scan-code="30" extended="False"/>
            </vjoyremap>
            <vjoyremap action_id="merge" mode="20" axis="92" merge_device_id="{device}" merge_input_id="8"/>
            <vjoyremap action_id="disabled" mode="22" latched="false" stepped-device-id="{device}" stepped-input-id="6"/>
            <map-to-osc-ex action_id="osc" command="/trim"><args><osc-arg id="osc-row" source-mode="device" device-guid="{device}" axis="9"/></args></map-to-osc-ex>
            <action action_id="condition-action"><activation-condition><condition condition-type="joystick"
              condition_id="condition-1" device-guid="{device}" id="5" input="button"/></activation-condition></action>
          </action-set>
        </container></container_template>""")
        entries = list(template_inputs(root))
        self.assertEqual([entry.kind for entry in entries], ["hat", "button", "keyboard", "axis", "axis", "button"])
        self.assertIn("Switch position 2", entries[0].location)
        self.assertIn("Virtual Remap 1 / Encoder secondary input", entries[1].location)
        self.assertIn("Map to OSC Ex · /trim / OSC argument 1 source", entries[4].location)
        apply_bindings(root, {entry.key: InputBinding(replacement, 12) for entry in entries if entry.kind != "keyboard"} |
                             {entries[2].key: InputBinding(keys=((66, 48, False),))})
        for entry in template_inputs(root):
            if entry.kind == "keyboard":
                self.assertEqual(entry.original.keys, ((66, 48, False),))
            else:
                self.assertEqual(entry.original, InputBinding(replacement, 12))
        self.assertEqual(root.xpath("//vjoyremap[@action_id='stepped']/@button"), ["91"])
        self.assertEqual(root.xpath("//vjoyremap[@action_id='merge']/@axis"), ["92"])


class LinkedMappingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

    def setUp(self):
        self.directory = Path(self.enterContext(TemporaryDirectory()))
        self.catalog = TemplateCatalog(self.directory / "templates.sqlite3")
        self.enterContext(patch.object(template_reference, "user_catalog", return_value=self.catalog))
        self.enterContext(patch.object(template_catalog, "user_catalog", return_value=self.catalog))
        self.enterContext(patch.object(base_profile.Profile, "initialize_regular_devices"))
        self.enterContext(patch.object(mode_device, "ensureMasterInputItems"))
        self.enterContext(patch.object(mode_device, "ensureModeInputItems"))
        self.enterContext(patch.object(joystick_handling, "_joystick_initialized", True))
        self.enterContext(patch.object(event_handler.EventListener(), "_keyboard_state", {}, create=True))
        self.enterContext(patch.object(event_handler.EventListener(), "queueJoystickEventList"))
        self.profile = base_profile.Profile()
        self.enterContext(patch.object(shared_state, "current_profile", self.profile))
        self.enterContext(patch.object(shared_state, "edit_mode", "Default"))
        self.enterContext(patch.object(shared_state, "runtime_mode", "Default"))
        self.enterContext(patch.object(shared_state, "current_mode", "Default"))
        self.loopback = self.profile.loopback
        self.output = self.loopback.add(BUTTON, "Output")
        self.loopback.add(BUTTON, "Second Output")
        self.source = self.loopback.add(BUTTON, "Source")
        self.other = self.loopback.add(BUTTON, "Other")
        self.axis = self.loopback.add(AXIS, "Axis")
        self.loopback.prepare_mode(self.profile, "Default")
        self.guid = self.loopback.device.device_guid
        self.item = self.profile.getInputItem(self.guid, "Default", BUTTON, self.source)
        self.other_item = self.profile.getInputItem(self.guid, "Default", BUTTON, self.other)
        container = BasicContainer(self.item)
        action = VjoyRemap(container)
        action.virtual_device = self.loopback.device
        action.action_mode = VjoyAction.VJoyButton
        action.vjoy_button_id = self.output
        container.add_action(action)
        self._condition(container, "equal")
        self.entry = self.catalog.save(replace(MappingTemplate.new("momentary", mapping_xml([container])), name="Linked"))

    def _condition(self, container, comparison):
        condition = BaseModeCondition(target=container)
        condition.mode = "Default"
        condition.comparison = comparison
        container.activation_condition.conditions.add(condition)

    def test_profile_roundtrip_and_detach_preserve_entry_conditions(self):
        first = self.item.templateModel.add(self.entry)
        self.other_item.templateModel.add(self.entry)
        self._condition(first, "equal")
        first.activation_condition.rule = ActivationRule.Any
        xml = self.profile.to_xml()
        root = etree.fromstring(xml)
        references = root.xpath("//container[@type='template-reference']")
        self.assertEqual([node.get("template-id") for node in references], [self.entry.id] * 2)
        self.assertFalse(root.xpath("//container[@type='template-reference']/action-set"))

        restored = base_profile.Profile()
        with patch.object(shared_state, "current_profile", restored):
            restored.from_xml(xml, fname_is_xml=True)
            item = restored.getInputItem(self.guid, "Default", BUTTON, self.source)
            reference = next(iter(item.templateModel))
            self.assertEqual(reference.activation_condition.rule, ActivationRule.Any)
            self.assertEqual(len(reference.activation_condition.conditions), 1)
            detached, = item.templateModel.detach(reference)
            self.assertFalse(list(item.templateModel))
            self.assertEqual(detached.mapping_conditions[0].rule, ActivationRule.Any)
            self.assertEqual(detached.to_xml().find("mapping-condition/condition").get("mode"), "Default")
            self.assertEqual(next(iter(restored.getInputItem(self.guid, "Default", BUTTON, self.other).templateModel)).template_id,
                             self.entry.id)

    def test_saving_a_mapping_rejects_links_until_converted(self):
        regular, = template_reference.materialize(self.entry, self.item)
        self.item.containerModel.addContainer(regular)
        linked = self.item.templateModel.add(self.entry)
        with patch.object(template_catalog, "show_error") as error, patch.object(template_catalog, "edit_template") as editor:
            template_catalog.save_input_mapping(None, self.item)
            editor.assert_not_called()
            self.assertIn("cannot contain other templates", str(error.call_args.args[1]))
        self.item.templateModel.detach(linked)
        with patch.object(template_catalog, "edit_template", return_value=None) as editor:
            template_catalog.save_input_mapping(None, self.item)
            saved_root = etree.fromstring(editor.call_args.args[2].xml)
            self.assertEqual(len(saved_root.findall("container")), 2)

    def test_runtime_gates_each_reference_and_refreshes_shared_contents(self):
        first = self.item.templateModel.add(self.entry)
        second = self.other_item.templateModel.add(self.entry)
        self._condition(first, "not_equal")
        self._condition(second, "equal")
        self._condition(second, "not_equal")
        second.activation_condition.rule = ActivationRule.Any
        axis = self.profile.getInputItem(self.guid, "Default", AXIS, self.axis)
        with self.assertRaises(ValueError):
            axis.templateModel.add(self.entry)

        context = ExecutionContext()
        context.reset(force_rebuild=True)
        self.assertFalse(context.getLastBuildError())
        self.assertNotEqual(first._expanded[0].id, second._expanded[0].id)
        for reference, item, expected in ((first, self.item, False), (second, self.other_item, True)):
            event = event_handler.Event(BUTTON, item.input_id, self.guid, value=True, is_pressed=True, mode="Default")
            callback, = reference.generate_callbacks()
            callback.callback(event)
            self.assertEqual(self.loopback.read(BUTTON, self.output), expected)

        changed = second._expanded[0]
        changed.action_sets[0][0].vjoy_button_id = self.output + 1
        revised = self.catalog.save(replace(self.entry, xml=mapping_xml([changed])))
        context.reset(force_rebuild=True)
        self.assertFalse(context.getLastBuildError())
        for reference in (first, second):
            self.assertEqual(reference._expanded[0].action_sets[0][0].vjoy_button_id, self.output + 1)
        self.assertEqual(revised.id, self.entry.id)

    def test_template_condition_overrides_are_visible_and_local_to_the_link(self):
        first = self.item.templateModel.add(self.entry)
        second = self.other_item.templateModel.add(self.entry)
        first_view = first.widget(self.item, first)
        try:
            conditions_tab = first_view.activation_condition_widget
            tiles = conditions_tab.findChildren(QStepTile)
            self.assertIn(Color().templateHeaderBackgroundColor(), tiles[0].styleSheet())
            rows = first_view.template_condition_list
            first_view.dock_tabs.setCurrentWidget(first_view.activation_condition_tab_widget)
            first_view.show()
            self.app.processEvents()
            self.assertTrue(first_view.activation_condition_tab_widget.isAncestorOf(rows))
            self.assertTrue(rows.isVisible())
            container_group, action_group = first.condition_groups()
            container_row = rows.sections[container_group.key]
            mode = container_row.findChild(ModeConditionWidget)
            self.assertEqual(mode.comparison_dropdown.currentData(), "equal")
            mode.comparison_dropdown.setCurrentIndex(mode.comparison_dropdown.findData("not_equal"))
            rows.refresh()
            self.assertIs(container_row.findChild(ModeConditionWidget), mode)
            self.assertEqual(mode.comparison_dropdown.currentData(), "not_equal")
            self.assertEqual(first.condition_overrides, {})
            mode._copy_condition()
            mode._paste_condition()
            self.assertEqual(len(container_row.activation.conditions), 2)
            self.assertFalse(first.activation_condition.conditions)
            container_row.reset_button.click()
            self.assertEqual(container_row.view.findChild(ModeConditionWidget).comparison_dropdown.currentData(), "equal")
            self.assertEqual(len(container_row.activation.conditions), 1)
            container_row.view._handle_remove(container_row.activation.conditions[0])
            container_row.apply_button.click()
            self.assertIn(container_group.key, first.condition_overrides)
            self.assertFalse(first.condition_groups()[0].activation.findall("condition"))
            container_row.reset_button.click()
            self.assertNotIn(container_group.key, first.condition_overrides)
            self.assertEqual(len(container_row.activation.conditions), 1)

            action_row = rows.sections[action_group.key]
            self.assertIn("Basic / Virtual Remap", action_row.view.title_widget.label.text())
            action_row.view.condition_selector.setCurrentText("Mode Condition")
            action_row.view._add_condition()
            mode = action_row.findChild(ModeConditionWidget)
            mode.comparison_dropdown.setCurrentIndex(mode.comparison_dropdown.findData("not_equal"))
            action_row.apply_button.click()
            self.assertIn(action_group.key, first.condition_overrides)
            self.assertEqual(action_row.source.text(), "This link")
        finally:
            first_view._cleanup_ui()
            first_view.deleteLater()

        context = ExecutionContext()
        context.reset(force_rebuild=True)
        self.assertFalse(context.getLastBuildError())
        for reference, item, expected in ((first, self.item, False), (second, self.other_item, True)):
            event = event_handler.Event(BUTTON, item.input_id, self.guid, value=True, is_pressed=True, mode="Default")
            callback, = reference.generate_callbacks()
            callback.callback(event)
            self.assertEqual(self.loopback.read(BUTTON, self.output), expected)

        first.set_condition_override(container_group.key, etree.Element("activation-condition", rule="all"))
        shared = self.catalog.get(self.entry.id)
        self.catalog.save(replace(shared, name="Renamed shared definition"))
        self.assertFalse(first.condition_groups()[0].activation.findall("condition"))
        self.assertTrue(second.condition_groups()[0].activation.findall("condition"))
        restored = base_profile.Profile()
        with patch.object(shared_state, "current_profile", restored):
            restored.from_xml(self.profile.to_xml(), fname_is_xml=True)
            item = restored.getInputItem(self.guid, "Default", BUTTON, self.source)
            restored_link, = item.templateModel
            self.assertEqual(set(restored_link.condition_overrides), {container_group.key, action_group.key})
            restored_link.set_condition_override(container_group.key)
            self.assertEqual(restored_link.condition_groups()[0].activation.find("condition").get("comparison"), "equal")
            detached, = item.templateModel.detach(restored_link)
            self.assertEqual(detached.getActions()[0].conditions[0].comparison, "not_equal")

    def test_catalog_pagination_and_draft_editor(self):
        for index in range(14):
            self.catalog.save(replace(self.entry.duplicate(), name=f"Template {index:02d}", keywords="flaps"))
        dialog = template_catalog.TemplateCatalogDialog(None, self.item)
        try:
            view = dialog.templates
            self.assertEqual(view.table.rowCount(), 10)
            view.paginator.setPageNumber(2)
            self.assertEqual(view.table.rowCount(), 5)
            view.search.setText("flaps 13")
            self.assertEqual(view.selected().name, "Template 13")
        finally:
            dialog.deleteLater()
        editor = template_catalog.TemplateEditor(None, self.item, self.entry)
        try:
            self.assertIsNot(editor.input_item, self.item)
            self.assertEqual(len(editor.input_item.containers), 1)
            editor.name_edit.setText("Renamed")
            editor._save()
            self.assertEqual(self.catalog.get(self.entry.id).name, "Renamed")
            self.assertFalse(self.item.containers)
        finally:
            editor.deleteLater()
        linked = self.item.templateModel.add(self.catalog.get(self.entry.id))
        view = linked.widget(self.item, linked)
        try:
            header = view.collapsible_widget
            self.assertEqual(header.title(), f"Template: Renamed ({linked.get_mode()})")
            self.assertEqual(header.toggleButton().text(), "")
            renamed = self.catalog.get(self.entry.id)
            self.catalog.save(replace(renamed, name="Renamed again"))
            template_catalog.catalog_events.changed.emit()
            self.assertEqual(header.title(), f"Template: Renamed again ({linked.get_mode()})")
            self.assertEqual(header.toggleButton().text(), "")
            self.assertIsNotNone(view.activation_condition_widget)
            self.assertFalse(linked.action_sets[0])
        finally:
            view._cleanup_ui()
            view.deleteLater()

    def test_standalone_catalog_manages_both_kinds_without_an_input(self):
        self.catalog.save(replace(MappingTemplate.new("linear"), name="Linear"))
        profile_before = self.profile.to_xml()
        dialog = template_catalog.TemplateCatalogDialog(None)
        try:
            self.assertEqual(dialog.templates.table.rowCount(), 2)
            self.assertNotIn("Add linked template", [button.text() for button in dialog.findChildren(QtWidgets.QPushButton)])
            with patch.object(template_catalog, "edit_template") as open_editor:
                dialog.templates.table.cellDoubleClicked.emit(0, 0)
                open_editor.assert_called_once_with(dialog, None, dialog.templates.selected())
        finally:
            dialog.deleteLater()

        editor = template_catalog.TemplateEditor(None, None, self.entry)
        try:
            editor.name_edit.setText("Renamed from Tools")
            editor._save()
            self.assertEqual(self.catalog.get(self.entry.id).name, "Renamed from Tools")
            self.assertEqual(self.profile.to_xml(), profile_before)
        finally:
            editor.deleteLater()

    def test_catalog_row_buttons_edit_and_delete_the_clicked_entry(self):
        second = self.catalog.save(replace(self.entry.duplicate(), name="Zebra"))
        dialog = template_catalog.TemplateCatalogDialog(None)
        try:
            dialog.show()
            self.app.processEvents()
            table = dialog.templates.table
            table.setCurrentCell(0, 1)
            self.assertEqual(dialog.templates.selected().id, self.entry.id)
            controls = table.cellWidget(1, 5).layout()
            details, mapping, delete = (controls.itemAt(index).widget() for index in range(3))
            self.assertEqual([details.text(), mapping.text(), delete.accessibleName()],
                             ["Edit template…", "Edit mapping…", "Delete Zebra"])
            with patch.object(template_catalog, "edit_template") as open_editor:
                details.click()
                open_editor.assert_called_once_with(dialog, None, second, section="details")
                open_editor.reset_mock()
                mapping.click()
                open_editor.assert_called_once_with(dialog, None, second, section="mapping")
            with patch.object(template_catalog, "ConfirmBox", return_value=False):
                QtTest.QTest.mouseClick(delete, QtCore.Qt.MouseButton.LeftButton)
            self.assertFalse(self.catalog.get(second.id).archived)
            with patch.object(template_catalog, "ConfirmBox", return_value=True):
                QtTest.QTest.mouseClick(delete, QtCore.Qt.MouseButton.LeftButton)
            self.assertTrue(self.catalog.get(second.id).archived)
            self.assertFalse(self.catalog.get(self.entry.id).archived)
            self.assertEqual(table.rowCount(), 1)
            dialog.include_removed.setChecked(True)
            self.assertFalse(table.cellWidget(1, 5).layout().itemAt(2).widget().isEnabled())
        finally:
            dialog.deleteLater()

    def test_catalog_details_and_mapping_edit_separate_parts_of_a_template(self):
        details = template_catalog.TemplateEditor(None, None, self.entry, section="details")
        try:
            self.assertIsNone(details.input_item)
            details.name_edit.setText("Edited details")
            details.description_edit.setPlainText("Toe brakes")
            details._save()
            saved = self.catalog.get(self.entry.id)
            self.assertEqual(saved.name, "Edited details")
            self.assertEqual(saved.xml, self.entry.xml)
        finally:
            details.deleteLater()

        mapping = template_catalog.TemplateEditor(None, None, saved, section="mapping")
        try:
            self.assertIsNone(mapping.name_edit)
            mapping.input_item.containers[0].getActions()[0].vjoy_button_id = self.output + 1
            mapping._save()
            mapped = self.catalog.get(self.entry.id)
            self.assertEqual((mapped.name, mapped.description), (saved.name, saved.description))
            self.assertEqual(next(etree.fromstring(mapped.xml).iter("vjoyremap")).get("button"), str(self.output + 1))
        finally:
            mapping.deleteLater()

    def test_linked_template_places_mapping_edit_next_to_template_details(self):
        link = self.item.templateModel.add(self.entry)
        view = link.widget(self.item, link)
        try:
            controls = view.action_layout.itemAt(1).widget().layout()
            details, mapping = (controls.itemAt(index).widget() for index in range(2))
            self.assertEqual([details.text(), mapping.text()], ["Edit template…", "Edit mapping…"])
            with patch.object(template_catalog, "edit_template") as open_editor:
                mapping.click()
                open_editor.assert_called_once_with(view, self.item, self.entry, section="mapping")
        finally:
            view._cleanup_ui()
            view.deleteLater()

    def test_new_template_from_mapping_prefers_description_then_action_summaries(self):
        container, = template_reference.materialize(self.entry, self.item)
        self.item.containerModel.addContainer(container)
        first = container.action_sets[0][0]
        second = VjoyRemap(container)
        second.virtual_device = self.loopback.device
        second.action_mode = VjoyAction.VJoyToggle
        second.vjoy_button_id = self.output + 1
        container.add_action(second)

        with patch.object(template_catalog, "edit_template", return_value=None) as editor:
            self.item.mapping_description = "  Landing lights  "
            template_catalog.save_input_mapping(None, self.item)
            self.assertEqual(editor.call_args.args[2].name, "Landing lights")
            self.item.mapping_description = " \t "
            template_catalog.save_input_mapping(None, self.item)
            self.assertEqual(editor.call_args.args[2].name, f"{first.display_name()} + {second.display_name()}")

    def test_unnamed_new_catalog_template_uses_configured_actions_on_save(self):
        editor = template_catalog.TemplateEditor(None, None, MappingTemplate.new("momentary"))
        try:
            container, = template_reference.materialize(self.entry, editor.input_item)
            editor.input_item.containerModel.addContainer(container)
            action = container.action_sets[0][0]
            action.vjoy_button_id = self.output + 1
            editor._save()
            self.assertEqual(self.catalog.get(editor.template.id).name, action.display_name())
        finally:
            editor.deleteLater()

    def test_linear_draft_does_not_hook_a_live_axis(self):
        editor = template_catalog.TemplateEditor(None, self.item, MappingTemplate.new("linear"))
        try:
            self.assertEqual(editor.input_item.getOverrideInputType(), AXIS)
            container = BasicContainer(editor.input_item)
            editor.input_item.containers.addContainer(container)
            action = GatedAxis(container)
            container.add_action(action)
            action.gate_data.hook()
            self.assertFalse(action.gate_data._hooked)
        finally:
            editor.reject()
            editor.deleteLater()

    def _merge_template(self):
        first = self.loopback.add(AXIS, "Merge first")
        second = self.loopback.add(AXIS, "Merge second")
        self.loopback.prepare_mode(self.profile, "Default")
        item = self.profile.getInputItem(self.guid, "Default", AXIS, self.axis)
        container = BasicContainer(item)
        action = VjoyRemap(container)
        action.virtual_device = self.loopback.device
        action.action_mode = VjoyAction.VJoyMergeAxis
        action.vjoy_input_id = self.axis
        action._merge_data = [MergeData(self.guid, first), MergeData(self.guid, second)]
        container.add_action(action)
        entry = self.catalog.save(replace(MappingTemplate.new("linear", mapping_xml([container])), name="Merge"))
        return entry, item, first, second

    def test_remaps_persist_per_link_across_editor_and_detach(self):
        template, item, first, second = self._merge_template()
        root = etree.fromstring(template.xml)
        for node in root.iter("merge-data"):
            del node.attrib["binding-id"]  # older exported templates get stable row IDs too
        template = self.catalog.save(replace(template, xml=etree.tostring(root)))
        entries = list(template_inputs(etree.fromstring(template.xml)))
        loopback_id = guid_key(self.guid)
        binding = InputBinding(loopback_id, second, self.loopback.controls[AXIS][second].guid)
        original = item.templateModel.add(template)
        remapped = item.templateModel.add(template, bindings={entries[0].key: binding})
        self.assertEqual([item.input_id for item in original.refresh_children()[0].action_sets[0][0]._merge_data], [first, second])
        self.assertEqual([item.input_id for item in remapped.refresh_children()[0].action_sets[0][0]._merge_data], [second, second])

        editor = template_catalog.TemplateEditor(None, item, template)
        try:
            action = editor.input_item.containers[0].action_sets[0][0]
            action._merge_data.reverse()
            editor._save()
            revised = self.catalog.get(template.id)
            self.assertEqual([entry.key for entry in template_inputs(etree.fromstring(revised.xml))],
                             [entries[1].key, entries[0].key])
        finally:
            editor.deleteLater()

        restored = base_profile.Profile()
        with patch.object(shared_state, "current_profile", restored):
            restored.from_xml(self.profile.to_xml(), fname_is_xml=True)
            restored_item = restored.getInputItem(self.guid, "Default", AXIS, self.axis)
            original, remapped = restored_item.templateModel
            self.assertEqual(remapped.input_bindings, {entries[0].key: binding})
            self.assertEqual(original.input_bindings, {})
            detached, = restored_item.templateModel.detach(remapped)
            self.assertEqual([row.input_id for row in detached.action_sets[0][0]._merge_data], [second, second])
            self.assertFalse(detached.to_xml().findall("template-input-binding"))
            self.assertEqual([row.input_id for row in original.refresh_children()[0].action_sets[0][0]._merge_data], [second, first])

    def test_remap_dialog_requires_input_and_cancel_preserves_mapping(self):
        entry, item, first, second = self._merge_template()
        entries = list(template_inputs(etree.fromstring(entry.xml)))
        dialog = template_input_ui.TemplateInputDialog(None, entry, entries, {})
        try:
            row = dialog.rows[entries[0].key]
            row.device.setCurrentIndex(row.device.findData(guid_key(self.guid)))
            self.assertFalse(dialog.ok.isEnabled())
            row.control.setCurrentIndex(row.control.findData(second))
            self.assertTrue(dialog.ok.isEnabled())
            self.assertEqual(dialog.bindings()[entries[0].key].input_guid, self.loopback.controls[AXIS][second].guid)
            row.device.setCurrentIndex(0)
            self.assertEqual(dialog.bindings(), {})

            dialog.show()
            row.listen_button.click()
            listener = row._listener
            wrong_type = event_handler.Event(BUTTON, self.source, self.guid, value=True, is_pressed=True)
            self.assertFalse(listener.filter_func(wrong_type))
            event = event_handler.Event(AXIS, second, self.guid, value=0.5)
            self.assertTrue(listener.filter_func(event))
            listener._selected_ui(event)
            self.assertIsNone(row._listener)
            self.assertEqual(dialog.bindings()[entries[0].key].input_id, second)
            row.listen_button.click()
            dialog.reject()
            self.assertIsNone(row._listener)
        finally:
            dialog.deleteLater()

        dialog = template_catalog.TemplateCatalogDialog(None, item)
        try:
            with patch.object(template_catalog, "choose_template_inputs", return_value=None):
                dialog._add()
            self.assertFalse(list(item.templateModel))
        finally:
            dialog.deleteLater()

    def test_inline_button_latch_can_listen_and_apply_a_keyboard_chord(self):
        container = BasicContainer(self.item)
        action = VjoyRemap(container)
        action.virtual_device = self.loopback.device
        action.action_mode = VjoyAction.VJoySetAxisStepped
        action.step_mode = StepMode.Encoder
        action.vjoy_input_id = self.axis
        action.stepped_device_guid = self.guid
        action.stepped_input_id = self.other
        action.stepped_input_type = BUTTON
        action.latched_input_type = BUTTON
        container.add_action(action)
        entry = self.catalog.save(replace(MappingTemplate.new("momentary", mapping_xml([container])), name="Encoder keys"))
        slot, = template_inputs(etree.fromstring(entry.xml))
        reference = self.item.templateModel.add(entry)

        view = reference.widget(self.item, reference)
        try:
            view.show()
            self.assertTrue(view.remap_button.isHidden())
            row = view.latched_input_list.rows[slot.key]
            row.listen_button.click()
            button = event_handler.Event(BUTTON, self.output + 1, self.guid, value=True, is_pressed=True)
            self.assertTrue(row._listener.filter_func(button))
            row._listener._selected_ui(button)
            self.assertEqual(reference.input_bindings[slot.key].input_id, self.output + 1)
            row.keyboard_picker.select_button.click()
            picker = row.keyboard_picker._picker
            self.assertIsNotNone(picker)
            key = keyboard.key_from_code(30, False)
            with patch.object(type(picker), "keys", [key]):
                picker.accept()
            bindings = dict(reference.input_bindings)
            self.assertEqual(bindings[slot.key].keys, ((key.virtual_code, key.scan_code, key.is_extended),))
            self.assertEqual(row.device.currentText(), "Keyboard")
            self.assertEqual(row.control.currentText(), key.name)
            child, = reference.refresh_children()
            effective = child.action_sets[0][0]
            self.assertEqual(effective.latched_input_type, template_input_ui.InputType.KeyboardLatched)
            self.assertEqual(effective.latched_keys[0].scan_code, key.scan_code)
            self.assertEqual(self.catalog.get(entry.id).xml, entry.xml)
            self.assertEqual(template_reference.read_bindings(reference.to_xml()), bindings)
        finally:
            view._cleanup_ui()
            view.deleteLater()

    def test_plain_axis_has_no_inline_latching_controls(self):
        item = self.profile.getInputItem(self.guid, "Default", AXIS, self.axis)
        container = BasicContainer(item)
        action = VjoyRemap(container)
        action.virtual_device = self.loopback.device
        action.action_mode = VjoyAction.VJoyAxis
        action.vjoy_input_id = self.axis
        container.add_action(action)
        template = self.catalog.save(replace(MappingTemplate.new("linear", mapping_xml([container])), name="Toe brakes"))
        reference = item.templateModel.add(template)
        self.assertEqual(template_input_ui.choose_template_inputs(None, template), {})

        view = reference.widget(item, reference)
        try:
            view.collapsible_widget.collapse(animate=False)
            view.show()
            self.app.processEvents()
            self.assertTrue(view.remap_button.isHidden())
            self.assertTrue(view.latched_input_list.isHidden())
            self.assertEqual(view.latched_input_list.rows, {})
            self.assertEqual(reference.input_bindings, {})
        finally:
            view._cleanup_ui()
            view.deleteLater()

    def test_inline_keyboard_latch_can_return_to_the_shared_chord(self):
        container = BasicContainer(self.item)
        action = VjoyRemap(container)
        action.virtual_device = self.loopback.device
        action.action_mode = VjoyAction.VJoySetAxisStepped
        action.step_mode = StepMode.Encoder
        action.vjoy_input_id = self.axis
        action.latched_input_type = template_input_ui.InputType.KeyboardLatched
        shared_key = keyboard.key_from_code(30, False)
        override_key = keyboard.key_from_code(48, False)
        action.setKeys([shared_key])
        container.add_action(action)
        entry = self.catalog.save(replace(MappingTemplate.new("momentary", mapping_xml([container])), name="Keyboard latch"))
        slot, = template_inputs(etree.fromstring(entry.xml))
        reference = self.item.templateModel.add(entry)
        view = reference.widget(self.item, reference)
        try:
            row = view.latched_input_list.rows[slot.key]
            self.assertEqual(row.summary.text(), shared_key.name)
            self.assertFalse(row.reset.isEnabled())
            row.keyboard_picker.keys_selected.emit([override_key])
            self.assertTrue(row.reset.isEnabled())
            self.assertEqual(row.summary.text(), override_key.name)
            self.assertEqual(reference.input_bindings[slot.key].keys[0][1], override_key.scan_code)
            row.reset.click()
            self.assertEqual(reference.input_bindings, {})
            self.assertEqual(row.summary.text(), shared_key.name)
        finally:
            view._cleanup_ui()
            view.deleteLater()

    def test_template_body_lists_only_latched_actions_and_can_edit_a_single_axis(self):
        template, item, first, second = self._merge_template()
        root = etree.fromstring(template.xml)
        container = root.find("container")
        etree.SubElement(container.find("action-set"), "vjoyremap", mode="VJoyAxis", axis="1")
        condition = etree.SubElement(container.find("activation-condition"), "condition", {"condition-type": "joystick"})
        condition.set("input", "button")
        condition.set("device-guid", str(self.guid))
        condition.set("id", str(self.source))
        template = self.catalog.save(replace(template, xml=etree.tostring(root)))
        axes = [entry for entry in template_inputs(etree.fromstring(template.xml)) if entry.kind == "axis"]
        bindings = {axes[0].key: InputBinding(guid_key(self.guid), second),
                    axes[1].key: InputBinding(guid_key(self.guid), first)}
        reference = item.templateModel.add(template, bindings=bindings)
        view = reference.widget(item, reference)
        try:
            summary = view.latched_input_list
            self.assertFalse(summary.isHidden())
            labels = [label.text() for label in summary.findChildren(QtWidgets.QLabel)]
            self.assertEqual(labels, ["Latched inputs", "Basic / Virtual Remap 1 / Merged axis 1",
                                      "Basic / Virtual Remap 1 / Merged axis 2"])
            self.assertEqual(list(summary.rows), [axis.key for axis in axes])
            self.assertEqual([source.node.tag for source in view._other_inputs], ["condition"])
            first_row = summary.rows[axes[0].key]
            self.assertEqual(first_row.control.currentData(), second)
            first_row.control.setCurrentIndex(first_row.control.findData(first))
            self.assertEqual(reference.input_bindings[axes[0].key].input_id, first)
            self.assertEqual(reference.input_bindings[axes[1].key], bindings[axes[1].key])
            first_row.device.setCurrentIndex(0)
            self.assertEqual(reference.input_bindings, {axes[1].key: bindings[axes[1].key]})
            first_row.device.setCurrentIndex(first_row.device.findData(guid_key(self.guid)))
            self.assertFalse(first_row.valid)
            self.assertEqual(reference.input_bindings, {axes[1].key: bindings[axes[1].key]})
            with patch.object(template_input_ui, "choose_template_inputs", return_value=None) as choose:
                view.remap_button.click()
            choose.assert_called_once_with(view, template, reference.input_bindings, entries=view._other_inputs)
        finally:
            view._cleanup_ui()
            view.deleteLater()

    def test_unassigned_merged_axis_can_be_bound_from_the_editor(self):
        template, item, first, _ = self._merge_template()
        root = etree.fromstring(template.xml)
        merge, _ = root.findall(".//merge-data")
        merge.set("device-id", "")
        merge.set("input-id", "0")
        template = self.catalog.save(replace(template, xml=etree.tostring(root)))
        entries = list(template_inputs(etree.fromstring(template.xml)))
        self.assertEqual(len(entries), 2)
        self.assertEqual(entries[0].original, InputBinding())

        dialog = template_input_ui.TemplateInputDialog(None, template, entries, {})
        try:
            row = dialog.rows[entries[0].key]
            event = event_handler.Event(AXIS, first, self.guid, value=0.5)
            row._capture(event)
            self.assertEqual(dialog.bindings()[entries[0].key].input_id, first)
            reference = item.templateModel.add(template, bindings=dialog.bindings())
            child, = reference.refresh_children()
            self.assertEqual(child.getActions()[0]._merge_data[0].input_id, first)
        finally:
            dialog.deleteLater()
    def test_merge_registers_each_device_and_checks_the_link_condition(self):
        template, item, first, _ = self._merge_template()
        entries = list(template_inputs(etree.fromstring(template.xml)))
        other_device = "c97c537916c747099befd74567ca230b"
        reference = item.templateModel.add(template, bindings={entries[1].key: InputBinding(other_device, 9)})
        self._condition(reference, "not_equal")
        handler = event_handler.EventHandler()
        with patch.object(handler, "latched_functors", {}):
            context = ExecutionContext()
            context.reset(force_rebuild=True)
            self.assertFalse(context.getLastBuildError())
            from gremlin.util import parse_guid

            for guid, input_id in ((self.guid, first), (parse_guid(other_device), 9)):
                event = event_handler.Event(AXIS, input_id, guid, value=0.5, mode="Default")
                functor, = handler._matching_functors(event)
                with patch.object(functor, "process_event") as process:
                    handler._trigger_functor_callbacks([functor], event)
                    process.assert_not_called()
                    with patch.object(functor.latched_condition_nodes[0], "execute", return_value=True):
                        handler._trigger_functor_callbacks([functor], event)
                    process.assert_called_once()

    def test_encoder_and_switch_register_remapped_controls(self):
        hat = self.loopback.add(HAT, "Switch hat")
        replacement_hat = self.loopback.add(HAT, "Replacement hat")
        self.loopback.prepare_mode(self.profile, "Default")
        switch = SwitchContainer(self.item)
        switch.position_data[0].input_type = HAT
        switch.position_data[0].input_id = hat
        switch.position_data[1].mode = SwitchModeType.OnChange
        switch_action = VjoyRemap(switch)
        switch_action.virtual_device = self.loopback.device
        switch_action.action_mode = VjoyAction.VJoyButton
        switch_action.vjoy_button_id = self.output
        switch.add_action(switch_action, index=1)
        switch_entry = self.catalog.save(replace(MappingTemplate.new("momentary", mapping_xml([switch])), name="Switch"))
        hat_input, button_input = template_inputs(etree.fromstring(switch_entry.xml))
        switch_ref = self.item.templateModel.add(switch_entry, bindings={
            hat_input.key: InputBinding(guid_key(self.guid), replacement_hat, self.loopback.controls[HAT][replacement_hat].guid),
            button_input.key: InputBinding(guid_key(self.guid), self.other),
        })

        container = BasicContainer(self.other_item)
        encoder = VjoyRemap(container)
        encoder.virtual_device = self.loopback.device
        encoder.action_mode = VjoyAction.VJoySetAxisStepped
        encoder.step_mode = StepMode.Encoder
        encoder.vjoy_input_id = self.axis
        encoder.stepped_device_guid = self.guid
        encoder.stepped_input_id = self.output
        encoder.stepped_input_type = BUTTON
        encoder.latched_input_type = BUTTON
        container.add_action(encoder)
        encoder_entry = self.catalog.save(replace(MappingTemplate.new("momentary", mapping_xml([container])), name="Encoder"))
        encoder_input, = template_inputs(etree.fromstring(encoder_entry.xml))
        encoder_ref = self.other_item.templateModel.add(encoder_entry, bindings={
            encoder_input.key: InputBinding(guid_key(self.guid), self.output + 1),
        })

        handler = event_handler.EventHandler()
        with patch.object(handler, "latched_functors", {}):
            context = ExecutionContext()
            context.reset(force_rebuild=True)
            self.assertFalse(context.getLastBuildError())
            self.assertEqual(switch_ref._expanded[0].position_data[0].input_id, replacement_hat)
            self.assertEqual(switch_ref._expanded[0].position_data[1].input_id, self.other)
            self.assertEqual(encoder_ref._expanded[0].action_sets[0][0].stepped_input_id, self.output + 1)
            for kind, old, new in ((HAT, hat, replacement_hat), (BUTTON, self.source, self.other),
                                   (BUTTON, self.output, self.output + 1)):
                self.assertFalse(handler._matching_functors(event_handler.Event(kind, old, self.guid, mode="Default")))
                self.assertEqual(len(handler._matching_functors(event_handler.Event(kind, new, self.guid, mode="Default"))), 1)
            signal = event_handler.Event(BUTTON, self.other, self.guid, value=True, is_pressed=True, mode="Default")
            switch_functor, = handler._matching_functors(signal)
            context.registerCallbacks({})
            switch_functor.profile_start()
            try:
                switch_functor.profile_started()
                handler._trigger_functor_callbacks([switch_functor], signal)
                self.assertTrue(self.loopback.read(BUTTON, self.output))
            finally:
                switch_functor.profile_stop()


if __name__ == "__main__":
    unittest.main(verbosity=2)
