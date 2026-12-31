"""Hardware-free checks for the SQLite mapping catalog and linked mappings."""

from contextlib import ExitStack, closing
from dataclasses import replace
from pathlib import Path
import sqlite3
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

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
from gremlin.plugin_manager import clone_xml_for_paste
from gremlin.template_catalog import MappingTemplate, TemplateCatalog, mapping_xml, read_export, write_export
from gremlin.template_inputs import InputBinding, apply_bindings, template_inputs
from gremlin.device_remap import guid_key, vjoy_references
from gremlin.types import ActivationRule, VjoyAction
from gremlin.ui import mode_device, template_catalog, template_inputs as template_input_ui
from gremlin.ui.ui_common import Color, QStepTile
from gremlin.ui.loopback import AXIS, BUTTON, HAT


class CatalogTests(unittest.TestCase):
    def setUp(self):
        self.directory = Path(self.enterContext(TemporaryDirectory()))
        self.catalog = TemplateCatalog(self.directory / "templates.sqlite3")

    def test_identity_filter_export_and_archive(self):
        first = self.catalog.save(replace(MappingTemplate.new("linear"), name="Same", keywords="trim",
                                          target_application=" Flight Simulator "))
        second = self.catalog.save(replace(MappingTemplate.new("momentary"), name="Same"))
        self.assertNotEqual(first.id, second.id)
        path = self.directory / "export.xml"
        write_export(path, [first, second])
        imported = read_export(path)
        self.assertEqual([entry.id for entry in imported], [first.id, second.id])
        self.assertEqual(imported[0].keywords, "trim")
        self.assertEqual(imported[0].target_application, "Flight Simulator")
        self.assertEqual(imported[1].target_application, "")
        legacy_export = etree.parse(path)
        for node in legacy_export.findall("template/target-application"):
            node.getparent().remove(node)
        legacy_export.write(path)
        self.assertEqual([entry.target_application for entry in read_export(path)], ["", ""])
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

    def test_existing_catalog_migrates_with_blank_target_application(self):
        path = self.directory / "legacy.sqlite3"
        entry = replace(MappingTemplate.new("linear"), name="Legacy", keywords="flight")
        with closing(sqlite3.connect(path)) as connection, connection:
            connection.execute("""
                CREATE TABLE mapping_templates (
                    id TEXT PRIMARY KEY, name TEXT NOT NULL, description TEXT NOT NULL,
                    keywords TEXT NOT NULL, input_kind TEXT NOT NULL, xml BLOB NOT NULL,
                    revision INTEGER NOT NULL, archived INTEGER NOT NULL DEFAULT 0
                )
            """)
            connection.execute("INSERT INTO mapping_templates VALUES (?, ?, ?, ?, ?, ?, 1, 0)",
                               (entry.id, entry.name, entry.description, entry.keywords, entry.input_kind, entry.xml))
        catalog = TemplateCatalog(path)
        self.assertEqual(catalog.get(entry.id), replace(entry, revision=1))
        saved = catalog.save(replace(catalog.get(entry.id), target_application="Elite Dangerous"))
        self.assertEqual(TemplateCatalog(path).get(entry.id), saved)
        self.assertEqual(catalog.target_applications(), ["Elite Dangerous"])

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

    def test_mapping_cache_switches_limits_without_rebuilding_live_pages(self):
        from gremlin.input_item import InputItemMappingWidget
        from gremlin.ui.ui_common import QSplitTabWidget, WidgetCacheTracker

        cache = WidgetCacheTracker()
        self.enterContext(patch.object(cache, "_widget_map", {}))
        self.enterContext(patch.object(cache, "_enabled", False))
        self.enterContext(patch.object(cache, "_max_widgets", 1))
        tab = QSplitTabWidget("test", self.guid, enable_filter=False)
        self.addCleanup(tab.deleteLater)
        keys = [("Default", self.guid, BUTTON, i) for i in (self.source, self.other)]
        pages = [InputItemMappingWidget(item) for item in (self.item, self.other_item)]
        for key, page in zip(keys, pages):
            tab.registerMappingWidget(key, page)
        for i in range(20):
            self.assertIs(tab.getRegisteredWidget(keys[i % 2]), pages[i % 2])
        cache._enabled = True
        cache._max_widgets = 0
        for key, page in zip(keys, pages):
            self.assertIs(tab.getRegisteredWidget(key), page)
        cache._max_widgets = 1
        for key, page in zip(keys, pages):
            self.assertIs(tab.getRegisteredWidget(key), page)
        self.app.processEvents()
        self.assertIsNone(tab.getRegisteredWidget(keys[0]))
        replacement = InputItemMappingWidget(self.item)
        index = tab.registerMappingWidget(keys[0], replacement)
        self.assertEqual(index, tab._right_panel_stacked_widget.indexOf(replacement))
        self.assertIsNone(tab.getRegisteredWidget(keys[1]))
        self.assertIs(tab.getRegisteredWidget(keys[0]), replacement)
        tab.unregisterAllWidgets()
        self.assertFalse(cache._widget_map)

    def test_macro_conversion_button_replaces_the_mapping_in_place(self):
        from action_plugins import macro as macro_plugin
        from container_plugins.sequence import SequenceMode
        from gremlin import macro, remote, sendinput
        from gremlin.input_item import InputItemMappingWidget
        from gremlin.types import MouseAction

        original = BasicContainer(self.item)
        following = BasicContainer(self.item)
        action = macro_plugin.Macro(original)
        original.add_action(action)
        original.comment = "Original mapping"
        action.comment = "Macro note"
        self._condition(original, "equal")
        self._condition(action, "equal")
        action.execute_on_press = False
        action.execute_on_release = True
        action.execution_mode = macro.MacroExecutionMode.Preemptive
        action.auto_restart = True
        action.repeat = macro.CountRepeat(2, 0.05)
        key = keyboard.key_from_name("F13")
        action.sequence.extend([
            macro.KeyAction(key, True),
            macro.PauseAction(0.01, 0.02, True),
            macro.KeyAction(key, False),
            macro.VJoyMacroAction(0, BUTTON, self.output, "press", device_guid=self.guid),
            macro.MouseMotionAction(15, -25),
        ])
        self.item.containers.addContainer(original)
        self.item.containers.addContainer(following)
        widget = InputItemMappingWidget(self.item)
        try:
            widget.redraw(force=True)
            editor = widget.findChild(macro_plugin.MacroWidget)
            self.assertIsNotNone(editor)
            with patch.object(macro_plugin, "ConfirmBox", return_value=True) as confirm:
                editor.convert_to_sequence_button.click()
            self.app.processEvents()

            sequence, adjacent = list(self.item.containers)
            self.assertIs(adjacent, following)
            self.assertEqual(sequence.tag, "sequence")
            self.assertEqual(sequence.mode, SequenceMode.Normal)
            self.assertEqual(sequence.execution_mode, macro.MacroExecutionMode.Preemptive)
            self.assertTrue(sequence.auto_restart)
            self.assertIn("apply to other Sequences", confirm.call_args.args[1])
            self.assertFalse(sequence.exec_on_press)
            self.assertTrue(sequence.exec_on_release)
            self.assertEqual(sequence.comment, "Original mapping\nMacro note")
            self.assertEqual(len(sequence.activation_condition.conditions), 1)
            self.assertEqual(len(sequence.mapping_conditions[0].conditions), 1)
            self.assertEqual([step[0].tag for step in sequence.action_sets], [
                "map-to-keyboard-ex", "description", "map-to-keyboard-ex", "vjoyremap", "map_to_mouse_ex", "description",
            ] * 2)
            self.assertEqual(sequence.action_sets[0][0].to_xml().find("key").get("scan-code"), str(key.scan_code))
            self.assertEqual(sequence.action_sets[3][0].vjoy_button_id, self.output)
            self.assertEqual(sequence.getOptions(0).getCount(), 1)
            self.assertEqual(sequence.getOptions(0).getAutoreleaseDelay(sequence.normal_autorelease_delay), 0)
            self.assertEqual(sequence.step_options[1].autorelease_min_delay, 10)
            self.assertEqual(sequence.step_options[1].autorelease_max_delay, 20)
            self.assertEqual(sequence.step_options[11].autorelease_min_delay, 50)
            move = sequence.action_sets[4][0]
            self.assertEqual(move.action_mode, MouseAction.MouseRelativeMotion)
            self.assertEqual((move.relative_x, move.relative_y), (15, -25))
            self.assertEqual(move.to_xml().get("dy"), "-25")
            functor = move.functor(move)
            with (
                patch.object(move, "sendFlags", return_value=(True, True)),
                patch.object(sendinput, "send_mouse_motion") as local_motion,
                patch.object(remote.remote_client, "send_mouse_motion") as remote_motion,
            ):
                functor.process_event(SimpleNamespace(is_pressed=True), None)
                functor.process_event(SimpleNamespace(is_pressed=False), None)
            local_motion.assert_called_once_with(15, -25)
            remote_motion.assert_called_once_with(15, -25, functor.client_list)
        finally:
            widget.deleteLater()

    def test_macro_conversion_refuses_an_unrepresentable_step(self):
        from action_plugins.macro import Macro
        from action_plugins.macro.sequence_conversion import build_sequence
        from gremlin import macro

        source = BasicContainer(self.item)
        action = Macro(source)
        source.add_action(action)
        action.sequence.append(macro.ProcessEventsAction())
        with self.assertRaisesRegex(ValueError, "Step 1.*ProcessEventsAction"):
            build_sequence(source, action)
        self.assertIs(source.getActions()[0], action)

    def test_macro_conversion_preserves_each_execution_mode_on_load(self):
        from io import BytesIO

        from action_plugins.macro import Macro
        from action_plugins.macro.sequence_conversion import build_sequence
        from container_plugins.sequence import SequenceMode
        from gremlin import macro
        from gremlin.plugin_manager import ContainerPlugins

        source = BasicContainer(self.item)
        action = Macro(source)
        source.add_action(action)
        action.sequence.append(macro.PauseAction(0.01))
        action.execute_on_press = True
        action.execute_on_release = False

        for execution_mode in macro.MacroExecutionMode:
            for repeat, run_pattern in (
                (None, SequenceMode.Normal),
                (macro.ToggleRepeat(), SequenceMode.Toggle),
                (macro.HoldRepeat(), SequenceMode.Loop),
            ):
                with self.subTest(execution_mode=execution_mode, run_pattern=run_pattern):
                    action.execution_mode = execution_mode
                    action.repeat = repeat
                    action.auto_stop = run_pattern is SequenceMode.Loop
                    action.auto_restart = True
                    document, warnings = build_sequence(source, action)
                    root = etree.Element("container_template")
                    root.append(document)
                    restored, = ContainerPlugins().load_template(BytesIO(etree.tostring(root)), self.item)
                    try:
                        self.assertIs(restored.execution_mode, execution_mode)
                        self.assertIs(restored.mode, run_pattern)
                        self.assertEqual(restored.auto_restart, run_pattern is not SequenceMode.Toggle)
                        if run_pattern is SequenceMode.Toggle:
                            self.assertTrue(any("Auto-restart will be turned off" in message for message in warnings))
                    finally:
                        restored.deleteLater()

    def test_macro_conversion_uses_toggle_and_loop_repeat_modes(self):
        from action_plugins.macro import Macro
        from action_plugins.macro.sequence_conversion import build_sequence
        from gremlin import macro

        source = BasicContainer(self.item)
        action = Macro(source)
        source.add_action(action)
        action.sequence.append(macro.PauseAction(0.01))
        action.execute_on_press = True
        action.execute_on_release = False
        action.auto_stop = False
        action.repeat = macro.ToggleRepeat(0.05)
        document, _ = build_sequence(source, action)
        self.assertEqual(document.get("mode"), "toggle")

        action.auto_stop = True
        action.repeat = macro.HoldRepeat(0.05)
        document, _ = build_sequence(source, action)
        self.assertEqual(document.get("mode"), "loop")
        self.assertEqual(document.get("ignore-release"), "False")
        self.assertEqual(document.findall("step-option")[-1].get("autorelease-min"), "50")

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

    def test_loaded_stepped_template_detaches_and_saves_remapped_momentary_input(self):
        from gremlin.momentary_input import MomentaryBinding

        container = BasicContainer(self.item)
        action = VjoyRemap(container)
        action.virtual_device = self.loopback.device
        action.action_mode = VjoyAction.VJoySetAxisStepped
        action.step_mode = StepMode.Encoder
        action.vjoy_input_id = self.axis
        action.latched_input_type = BUTTON
        action.stepped_momentary = MomentaryBinding(self.guid, BUTTON, self.output)
        container.add_action(action)
        entry = self.catalog.save(replace(MappingTemplate.new("momentary", mapping_xml([container])), name="Stepped"))
        slot, = template_inputs(etree.fromstring(entry.xml))
        self.item.templateModel.add(entry, bindings={slot.key: InputBinding(guid_key(self.guid), self.other)})
        linked_xml = self.profile.to_xml()

        loaded = base_profile.Profile()
        target = self.directory / "instanced.xml"
        with patch.object(shared_state, "current_profile", loaded):
            loaded.from_xml(linked_xml, fname_is_xml=True)
            item = loaded.getInputItem(self.guid, "Default", BUTTON, self.source)
            reference, = item.templateModel
            view = reference.widget(item, reference)
            try:
                view.detach_button.click()
            finally:
                view._cleanup_ui()
                view.deleteLater()
            self.assertFalse(list(item.templateModel))
            detached, = item.containers
            self.assertIsNone(detached.getActions()[0].stepped_device_id)
            loaded.getMappingHash()
            self.assertTrue(loaded.save(str(target)))

        restored = base_profile.Profile()
        with patch.object(shared_state, "current_profile", restored):
            restored.from_xml(str(target))
            item = restored.getInputItem(self.guid, "Default", BUTTON, self.source)
            self.assertFalse(list(item.templateModel))
            regular, = item.containers
            binding = regular.getActions()[0].stepped_momentary
            self.assertEqual(binding.input, (self.guid, BUTTON, self.other))
        self.assertEqual(self.catalog.get(entry.id), entry)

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

    def test_save_instantiated_profile_and_update_the_live_mappings(self):
        first = self.item.templateModel.add(self.entry)
        regular, = template_reference.materialize(self.entry, self.item)
        self.item.containerModel.addContainer(regular)
        self.item.templateModel.add(self.entry)
        self.other_item.templateModel.add(self.entry)
        self._condition(first, "equal")
        original = self.directory / "original.xml"
        target = self.directory / "instantiated.xml"
        self.profile.to_xml(str(original))

        with template_reference.ProfileTemplateConversion(template_reference.profile_template_references(self.profile)) as conversion:
            self.assertTrue(self.profile.save(str(target), template_conversion=conversion))
            self.assertEqual(len(list(template_reference.profile_template_references(self.profile))), 3)
            conversion.apply()

        self.assertFalse(list(template_reference.profile_template_references(self.profile)))
        self.assertIs(list(self.item.containers)[1], regular)
        self.assertEqual(len(list(self.item.containers)), 3)
        self.assertEqual(len(list(self.other_item.containers)), 1)
        self.assertEqual(len(etree.parse(original).findall(".//container[@type='template-reference']")), 3)
        saved = etree.parse(target)
        self.assertFalse(saved.findall(".//container[@type='template-reference']"))
        self.assertEqual(len(saved.findall(".//container/mapping-condition/condition")), 1)
        self.assertEqual(saved.xpath("//container/@container_id"), etree.fromstring(self.profile.to_xml()).xpath("//container/@container_id"))
        self.assertEqual(self.catalog.get(self.entry.id), self.entry)

    def test_catalog_converts_all_links_and_reports_missing_templates(self):
        self.other_item.templateModel.add(self.entry).template_id = "missing"
        self.item.templateModel.add(self.entry)
        dialog = template_catalog.TemplateCatalogDialog(None)
        self.addCleanup(dialog.deleteLater)
        self.assertTrue(dialog.convert_button.isEnabled())
        with patch.object(template_catalog, "show_error") as error:
            dialog.convert_button.click()
            error.assert_called_once()
        self.assertEqual(len(list(template_reference.profile_template_references(self.profile))), 2)

        next(iter(self.other_item.templateModel)).template_id = self.entry.id
        dialog.convert_button.click()
        self.assertFalse(dialog.convert_button.isEnabled())
        self.assertFalse(list(template_reference.profile_template_references(self.profile)))
        self.assertEqual(len(list(self.item.containers)), 1)
        self.assertEqual(len(list(self.other_item.containers)), 1)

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
            self.assertEqual(self.catalog.get(self.entry.id).xml, self.entry.xml)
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
            controls = table.cellWidget(1, table.columnCount() - 1).layout()
            self.assertEqual(controls.count(), 2)
            edit, delete = (controls.itemAt(index).widget() for index in range(2))
            self.assertEqual([edit.text(), delete.accessibleName()], ["Edit template…", "Delete Zebra"])
            with patch.object(template_catalog, "edit_template") as open_editor:
                edit.click()
                open_editor.assert_called_once_with(dialog, None, second)
            with patch.object(template_catalog, "ConfirmBox", return_value=False):
                QtTest.QTest.mouseClick(delete, QtCore.Qt.MouseButton.LeftButton)
            self.assertFalse(self.catalog.get(second.id).archived)
            with patch.object(template_catalog, "ConfirmBox", return_value=True):
                QtTest.QTest.mouseClick(delete, QtCore.Qt.MouseButton.LeftButton)
            self.assertTrue(self.catalog.get(second.id).archived)
            self.assertFalse(self.catalog.get(self.entry.id).archived)
            self.assertEqual(table.rowCount(), 1)
            dialog.include_removed.setChecked(True)
            self.assertFalse(table.cellWidget(1, table.columnCount() - 1).layout().itemAt(1).widget().isEnabled())
        finally:
            dialog.deleteLater()

    def test_catalog_editor_saves_details_and_mapping_together(self):
        editor = template_catalog.TemplateEditor(None, None, self.entry)
        try:
            details = editor.layout().itemAt(0).widget()
            mappings = editor.layout().itemAt(1).widget()
            self.assertIsInstance(details, template_catalog.QRoundedGroupBox)
            self.assertIsInstance(mappings, template_catalog.QRoundedGroupBox)
            self.assertTrue(details.isAncestorOf(editor.name_edit))
            self.assertTrue(mappings.isAncestorOf(editor.mapping))
            editor.name_edit.setText("Edited details")
            editor.description_edit.setPlainText("Toe brakes")
            editor.input_item.containers[0].getActions()[0].vjoy_button_id = self.output + 1
            editor._save()
            saved = self.catalog.get(self.entry.id)
            self.assertEqual((saved.name, saved.description), ("Edited details", "Toe brakes"))
            self.assertEqual(next(etree.fromstring(saved.xml).iter("vjoyremap")).get("button"), str(self.output + 1))
        finally:
            editor.deleteLater()

    def test_catalog_filters_persist_and_export_filtered_or_all(self):
        flight = self.catalog.save(replace(self.entry, name="Flaps control", keywords="trim, flaps", target_application="Flight Simulator"))
        self.catalog.save(replace(flight.duplicate(), name="Flaps spare", keywords="trimmed", target_application="Flight Simulator"))
        self.catalog.save(replace(flight.duplicate(), name="Radio control", target_application="Flight Simulator"))
        self.catalog.save(replace(flight.duplicate(), name="Flaps elsewhere", target_application="Other simulator"))
        config = SimpleNamespace(template_catalog_filters={})
        with patch.object(template_catalog, "Configuration", return_value=config):
            first = template_catalog.TemplateCatalogDialog(None)
            self.addCleanup(first.deleteLater)
            for key, value in (("name", "FLAP"), ("keywords", "Trim"), ("application", "flight sim")):
                first.templates.filters[key].setText(value)
            self.assertEqual(first.templates.filtered, [flight])
            first.reject()
            second = template_catalog.TemplateCatalogDialog(None)
            self.addCleanup(second.deleteLater)
            self.assertEqual(second.templates.filtered, [flight])
            self.assertEqual(second.templates.filters["application"].text(), "flight sim")
            for scope, count in (("Filtered entries", 1), ("All entries", 4)):
                path = self.directory / f"{scope}.xml"
                with (patch.object(QtWidgets.QInputDialog, "getItem", return_value=(scope, True)),
                      patch.object(QtWidgets.QFileDialog, "getSaveFileName", return_value=(str(path), ""))):
                    second._export()
                self.assertEqual(len(read_export(path)), count)

    def test_output_table_sorts_opens_and_confirms_delete_for_the_selected_template(self):
        osc, keys = [
            self.catalog.save(replace(MappingTemplate.new("momentary", b"<container_template><container type='basic'><action-set>"
                                                          + action + b"</action-set></container></container_template>"), name=name))
            for name, action in (
                ("OSC template", b"<map-to-osc command='/radio' server_ip='127.0.0.1' server_port='8000'/>"),
                ("Keyboard template", b"<map-to-keyboard><key scan-code='29' extended='False'/><key scan-code='30' extended='False'/></map-to-keyboard>"),
            )
        ]
        dialog = template_catalog.TemplateCatalogDialog(None)
        self.addCleanup(dialog.deleteLater)
        dialog.tabs.setCurrentWidget(dialog.outputs)
        table = dialog.outputs.table
        self.assertEqual(table.rowCount(), 3)
        table.sortItems(1, QtCore.Qt.SortOrder.AscendingOrder)
        results = [(table.item(row, 1).text(), table.item(row, 2).text(), table.item(row, 3).text()) for row in range(table.rowCount())]
        self.assertIn(("OSC", "OSC 127.0.0.1:8000", "/radio"), results)
        self.assertTrue(any(device_type == "Keyboard" and " + " in chord for device_type, _, chord in results))
        self.assertTrue(any(device_type == "Loopback" and control.startswith("Button") for device_type, _, control in results))
        osc_row = next(row for row in range(table.rowCount()) if table.item(row, 3).text() == "/radio")
        table.setCurrentCell(osc_row, 3)
        with patch.object(template_catalog, "edit_template") as edit:
            dialog.outputs.edit_button.click()
            edit.assert_called_once_with(dialog, None, osc)
        with patch.object(template_catalog, "ConfirmBox", return_value=False):
            dialog.outputs.delete_button.click()
        self.assertFalse(self.catalog.get(osc.id).archived)
        with patch.object(template_catalog, "ConfirmBox", return_value=True):
            dialog.outputs.delete_button.click()
        self.assertTrue(self.catalog.get(osc.id).archived)
        self.assertFalse(self.catalog.get(keys.id).archived)
        dialog.include_removed.setChecked(True)
        osc_row = next(row for row in range(table.rowCount()) if table.item(row, 3).text() == "/radio")
        table.setCurrentCell(osc_row, 3)
        self.assertEqual(dialog.outputs.delete_button.text(), "Delete permanently…")
        with patch.object(template_catalog, "ConfirmBox", return_value=False):
            dialog.outputs.delete_button.click()
        self.assertIsNotNone(self.catalog.get(osc.id))
        with patch.object(template_catalog, "ConfirmBox", return_value=True):
            dialog.outputs.delete_button.click()
        self.assertIsNone(self.catalog.get(osc.id))

    def test_target_application_dropdown_clear_recall_and_search(self):
        self.catalog.save(replace(self.entry, target_application="Flight Simulator"))
        config = SimpleNamespace(last_template_target_application="")
        with patch.object(template_catalog, "Configuration", return_value=config):
            editor = template_catalog.TemplateEditor(None, None, MappingTemplate.new("momentary"))
            self.addCleanup(editor.deleteLater)
            combo = editor.application_edit
            self.assertEqual(combo.currentText(), "")
            self.assertEqual(combo.itemText(0), "Flight Simulator")
            combo.completer().setCompletionPrefix("SIMUL")
            self.assertEqual(combo.completer().currentCompletion(), "Flight Simulator")
            recall = next(button for button in editor.findChildren(QtWidgets.QPushButton) if button.text() == "Recall last")
            self.assertFalse(recall.isEnabled())
            editor.name_edit.setText("New mapping")
            combo.setCurrentIndex(0)
            self.assertEqual(combo.currentText(), "Flight Simulator")
            combo.setEditText("Elite Dangerous")
            editor._save()
            saved = editor.saved
            self.assertEqual(saved.target_application, "Elite Dangerous")

            next_editor = template_catalog.TemplateEditor(None, None, MappingTemplate.new("momentary"))
            self.addCleanup(next_editor.deleteLater)
            self.assertEqual(next_editor.application_edit.currentText(), "")
            buttons = next_editor.findChildren(QtWidgets.QPushButton)
            next(button for button in buttons if button.text() == "Recall last").click()
            self.assertEqual(next_editor.application_edit.currentText(), saved.target_application)
            clear = next(button for button in buttons if button.accessibleName() == "Clear target application")
            self.assertFalse(clear.icon.isNull())
            clear.click()
            self.assertEqual(next_editor.application_edit.currentText(), "")
            next_editor.application_edit.setCurrentIndex(0)
            clear.click()
            self.assertEqual(next_editor.application_edit.currentIndex(), -1)
            self.assertEqual(next_editor.application_edit.currentText(), "")
            next_editor.name_edit.setText("No target")
            next_editor._save()
            self.assertEqual(next_editor.saved.target_application, "")
            self.assertEqual(config.last_template_target_application, saved.target_application)

        listing = template_catalog.TemplateList()
        self.addCleanup(listing.deleteLater)
        listing.set_entries(self.catalog.entries())
        listing.search.setText("danger")
        self.assertEqual(listing.filtered, [saved])

    def test_linked_template_opens_the_combined_editor(self):
        link = self.item.templateModel.add(self.entry)
        view = link.widget(self.item, link)
        try:
            controls = view.action_layout.itemAt(1).widget().layout()
            edit, convert = (controls.itemAt(index).widget() for index in range(2))
            self.assertEqual([edit.text(), convert.text()], ["Edit template…", "Convert to internal mapping"])
            with patch.object(template_catalog, "edit_template") as open_editor:
                edit.click()
                open_editor.assert_called_once_with(view, self.item, self.entry)
        finally:
            view._cleanup_ui()
            view.deleteLater()

    def test_missing_template_warns_in_header_and_body_and_guides_conversion(self):
        link = self.item.templateModel.add(self.entry)
        view = link.widget(self.item, link)
        legacy = None
        try:
            self.assertTrue(view.warning_icon.isHidden())
            self.assertNotIn("Warning", view.collapsible_widget.title())

            self.catalog.delete(self.entry)
            self.catalog.delete_permanently(self.catalog.get(self.entry.id))
            template_catalog.catalog_events.changed.emit()
            self.assertIn("Warning: Template missing from catalog", view.collapsible_widget.title())
            self.assertIn(self.entry.name, view.collapsible_widget.title())
            self.assertFalse(view.warning_icon.isHidden())
            self.assertGreaterEqual(view.warning_icon.pixmap().width(), 48)
            self.assertIn("Convert to internal mapping", view.description.text())
            self.assertTrue(view.detach_button.isEnabled())

            old_link = template_reference.TemplateReferenceContainer(self.other_item, template_id=self.entry.id)
            legacy = old_link.widget(self.other_item, old_link)
            self.assertFalse(legacy.warning_icon.isHidden())
            self.assertIn("Import it before converting", legacy.description.text())
            self.assertFalse(legacy.detach_button.isEnabled())

            self.catalog.save(replace(self.entry, revision=0))
            template_catalog.catalog_events.changed.emit()
            self.assertTrue(view.warning_icon.isHidden())
            self.assertNotIn("Warning", view.collapsible_widget.title())
        finally:
            for widget in (view, legacy):
                if widget is not None:
                    widget._cleanup_ui()
                    widget.deleteLater()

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

    def test_gate_trigger_does_not_replay_sibling_axis_remap(self):
        from gremlin.execution_graph import ExecutionGraphActionNode, ExecutionGraphGroupNode

        # The STECS profile in #538 has both actions in one basic action set.
        group = ExecutionGraphGroupNode()
        remap = ExecutionGraphActionNode()
        gate = ExecutionGraphActionNode()
        remap.parent = group
        gate.parent = group
        context = ExecutionContext()
        with (patch.object(context, "_functor_map", {"gate": []}),
              patch.object(context, "_exec_map", {"gate": gate}),
              patch.object(context, "execute_node", return_value=True) as execute):
            for pressed in (True, False):
                event = event_handler.Event(BUTTON, 1, self.guid, is_pressed=pressed)
                extra = {"source": "Gate Condition"}
                context.execute_functor_id("gate", event, pressed, extra, True)
                execute.assert_called_once_with(gate, event, pressed, extra, True)
                execute.reset_mock()

    def test_merge_step_invert_matches_reversing_only_the_secondary_axis(self):
        from action_plugins.map_to_vjoy import MergeOperationType

        template, item, first, second = self._merge_template()
        action = item.templateModel.add(template).refresh_children()[0].action_sets[0][0]
        step, next_step = action.merge_data
        action._merge_data = [step]
        values = {self.axis: 0.25, first: 0.6, second: 0.2}
        with (patch.object(joystick_handling, "get_curved_axis", side_effect=lambda guid, index: values[index]),
              patch.object(step, "override_is_pressed", return_value=True)):
            for operation in MergeOperationType:
                if operation == MergeOperationType.NotSet:
                    continue
                with self.subTest(operation=operation):
                    step.operation = operation
                    step.invert = False
                    values[first] = -0.6
                    expected = action.get_merged_axis_value()
                    step.invert = True
                    values[first] = 0.6
                    self.assertAlmostEqual(action.get_merged_axis_value(), expected)

            step.operation = next_step.operation = MergeOperationType.Add
            action.addMergeData(next_step)
            action.invert_merged_output = True
            self.assertAlmostEqual(action.get_merged_axis_value(), 0.15)

    def test_radial_hat_editor_latches_and_profile(self):
        from action_plugins.map_to_vjoy import MergeWidget
        from gremlin.momentary_input import MomentaryBinding

        _, item, first, second = self._merge_template()
        self.loopback.add(HAT, "Other hat")
        hat = self.loopback.add(HAT, "Radial hat")
        self.loopback.prepare_mode(self.profile, "Default")
        container = BasicContainer(item)
        action = VjoyRemap(container)
        action.virtual_device = self.loopback.device
        container.add_action(action)
        with patch.object(joystick_handling, "_all_joystick_devices", []):
            editor = action.widget(action)
            self.addCleanup(editor.deleteLater)
            modes = editor.cb_action_list
            modes.setCurrentIndex(modes.findData(VjoyAction.VJoyAxisToHat))
            self.assertEqual(action.action_mode, VjoyAction.VJoyAxisToHat)
            picker = editor.radial_widget
            self.assertIsInstance(picker, MergeWidget)
            self.assertEqual(picker.merge_selector_input_widget.findData(self.axis), -1)
            picker.merge_selector_input_widget.setCurrentIndex(picker.merge_selector_input_widget.findData(second))
            self.assertEqual(action.radial_hat.secondary.input_id, second)
            picker._update_merged_axis(event_handler.Event(AXIS, first, self.guid, is_axis=True))
            self.assertEqual(action.radial_hat.secondary.input_id, first)
            outputs = editor.virtual_output_selector_widget
            outputs.setCurrentIndex(outputs.findData(hat))
            self.assertEqual(action.vjoy_hat_id, hat)

        press = event_handler.Event(BUTTON, self.source, self.guid, is_pressed=True)
        action.radial_hat.modifier = MomentaryBinding.from_event(press)
        self.assertEqual([(entry.kind, entry.original.input_id) for entry in template_inputs(action.to_xml())],
                         [("axis", first), ("button", self.source)])
        restored = VjoyRemap(container)
        restored._parse_xml(action.to_xml())
        self.assertEqual(restored.action_mode, VjoyAction.VJoyAxisToHat)
        self.assertEqual(restored.vjoy_hat_id, hat)
        functor = restored.functor(restored)
        self.assertEqual(functor.latch_extra_inputs(), [(self.guid, AXIS, first, functor), (self.guid, BUTTON, self.source, functor)])
        with patch.object(joystick_handling, "get_curved_axis", side_effect=lambda guid, index: 1 if index == self.axis else 0):
            functor.profile_start()
            try:
                functor.process_event(press)
                self.assertEqual(self.loopback.hat(hat).direction, (1, 0))
                with patch.object(joystick_handling, "get_button", return_value=True):
                    functor.process_event(event_handler.Event(AXIS, first, self.guid, is_axis=True, value=-1.0))
                    self.assertEqual(self.loopback.hat(hat).direction, (1, 1))
                    functor.process_event(event_handler.Event(AXIS, self.axis, self.guid, is_axis=True, value=-1.0))
                    self.assertEqual(self.loopback.hat(hat).direction, (-1, 0))
                functor.process_event(press.release_event())
                self.assertEqual(self.loopback.hat(hat).direction, (0, 0))
            finally:
                functor.profile_stop()

    def test_virtual_remap_deflection_modes_select_signed_values_and_save(self):
        from action_plugins.map_to_vjoy import MergeOperationType, MergeWidget

        template, item, first, second = self._merge_template()
        reference = item.templateModel.add(template)
        action = reference.refresh_children()[0].action_sets[0][0]
        first_step, second_step = action.merge_data
        action._merge_data = [first_step]
        widget = MergeWidget(first_step, action_data=action)
        for operation, button in widget._merge_widgets_map.items():
            self.assertIn(MergeOperationType.to_description(operation), button.toolTip())
        values = {}
        try:
            with patch.object(joystick_handling, "get_curved_axis", side_effect=lambda guid, index: values[index]):
                for operation, token, cases in (
                    (MergeOperationType.MaximumDeflection, "maximum-deflection",
                     [(-0.8, 0.4, -0.8), (0.4, -0.8, -0.8), (-0.5, 0.5, 0.5), (0.5, -0.5, -0.5)]),
                    (MergeOperationType.ClosestToCenter, "closest-to-center",
                     [(-0.8, 0.4, 0.4), (0.8, -0.4, -0.4), (-0.5, 0.5, 0.5), (0.5, -0.5, -0.5), (-0.8, 0, 0)]),
                ):
                    widget._merge_widgets_map[operation].click()
                    self.assertEqual(first_step.operation, operation)
                    node = first_step.to_xml()
                    self.assertEqual(node.get("operation"), token)
                    restored = MergeData()
                    restored.from_xml(node)
                    self.assertEqual(restored.operation, operation)
                    for primary, added, expected in cases:
                        with self.subTest(operation=operation, primary=primary, added=added):
                            values.update({self.axis: primary, first: added})
                            self.assertAlmostEqual(action.get_merged_axis_value(), expected)

                first_step.operation = MergeOperationType.MaximumDeflection
                second_step.operation = MergeOperationType.ClosestToCenter
                action.addMergeData(second_step)
                values.update({self.axis: 0.2, first: -0.9, second: 0.5})
                self.assertAlmostEqual(action.get_merged_axis_value(), 0.5)
        finally:
            widget.deleteLater()

    def test_virtual_remap_weighted_blend_and_switch_override(self):
        from action_plugins.map_to_vjoy import MergeOperationType, MergeWidget
        from gremlin.momentary_input import MomentaryBinding

        template, item, first, _ = self._merge_template()
        reference = item.templateModel.add(template)
        action = reference.refresh_children()[0].action_sets[0][0]
        step = action.merge_data[0]
        action._merge_data = [step]
        widget = MergeWidget(step, action_data=action)
        event = event_handler.Event(BUTTON, self.source, self.guid, is_pressed=True)
        values = {self.axis: 0.2, first: 0.8}
        try:
            with patch.object(joystick_handling, "get_curved_axis", side_effect=lambda guid, index: values[index]):
                widget._merge_widgets_map[MergeOperationType.WeightedBlend].click()
                self.assertEqual(step.blend_weight, 50)
                for weight, expected in ((0, 0.2), (25, 0.35), (100, 0.8)):
                    widget.blend_weight_widget.setValue(weight)
                    self.assertAlmostEqual(action.get_merged_axis_value(), expected)
                widget.blend_weight_widget.setValue(25)
                restored = MergeData()
                restored.from_xml(step.to_xml())
                self.assertEqual((restored.operation, restored.blend_weight), (MergeOperationType.WeightedBlend, 25))

                widget._merge_widgets_map[MergeOperationType.SwitchOverride].click()
                self.assertAlmostEqual(action.get_merged_axis_value(event), 0.2)
                widget._set_override_binding(MomentaryBinding.from_event(event))
                self.assertTrue(action.isMergeEvent(event))
                self.assertAlmostEqual(action.get_merged_axis_value(event), 0.8)
                self.assertAlmostEqual(action.get_merged_axis_value(event.release_event()), 0.2)
                with patch.object(joystick_handling, "get_button", return_value=True):
                    self.assertAlmostEqual(action.get_merged_axis_value(), 0.8)
                with patch.object(joystick_handling, "get_button", return_value=False):
                    self.assertAlmostEqual(action.get_merged_axis_value(), 0.2)

                restored.from_xml(step.to_xml())
                self.assertEqual(restored.override_input, (self.guid, BUTTON, self.source))
                self.assertEqual(restored.blend_weight, 25)
                button_binding, = (entry for entry in template_inputs(action.to_xml()) if entry.kind == "button")
                self.assertEqual(button_binding.original.input_id, self.source)

                functor = action.functor(action)
                self.assertIn((self.guid, BUTTON, self.source, functor), functor.latch_extra_inputs())
                with patch.object(functor, "_process_event") as output:
                    functor.process_event(event)
                    functor.process_event(event.release_event())
                self.assertEqual(len(output.call_args_list), 2)
                for call, expected in zip(output.call_args_list, (0.8, 0.2)):
                    axis_event, value, _ = call.args
                    self.assertTrue(axis_event.is_axis)
                    self.assertAlmostEqual(value.current, expected)

                widget._set_override_binding(None)
                self.assertFalse(action.isMergeEvent(event))
                self.assertAlmostEqual(action.get_merged_axis_value(event), 0.2)
        finally:
            widget.deleteLater()

    def test_virtual_remap_override_accepts_keyboard_mouse_and_named_inputs(self):
        from action_plugins.map_to_vjoy import MergeOperationType
        from gremlin.input_types import InputType
        from gremlin.momentary_input import MomentaryBinding
        from gremlin.types import MouseButton

        template, item, first, _ = self._merge_template()
        with patch.object(joystick_handling, "active_loopback", return_value=self.loopback):
            self.assertIn(self.loopback.device, joystick_handling.button_input_devices())
        action = item.templateModel.add(template).refresh_children()[0].action_sets[0][0]
        step = action.merge_data[0]
        action._merge_data = [step]
        step.operation = MergeOperationType.SwitchOverride
        state = SimpleNamespace(id="state-id", input_id="state-key", value=False)
        osc = SimpleNamespace(id="osc-id", input_id="osc-message", button_value=False)
        midi = SimpleNamespace(id="midi-id", input_id="midi-message", getState=lambda: False)
        deck = SimpleNamespace(id="deck-id", input_id="deck-button")
        overlay = SimpleNamespace(id="overlay-id", input_id="overlay-button")
        functor = action.functor(action)
        handler = event_handler.EventHandler()
        left_mouse = keyboard.key_from_mousebutton(MouseButton.Left)
        key = keyboard.key_from_name("F13")
        cases = (
            (shared_state.keyboard_tab_guid, InputType.KeyboardLatched, key, InputType.Keyboard, key.key_tuple),
            (shared_state.keyboard_tab_guid, InputType.KeyboardLatched, left_mouse, InputType.Mouse, MouseButton.Left),
            (shared_state.osc_tab_guid, InputType.OpenSoundControl, osc.id, InputType.OpenSoundControl, osc.input_id),
            (shared_state.midi_tab_guid, InputType.Midi, midi.id, InputType.Midi, midi.input_id),
            (shared_state.state_tab_guid, InputType.State, state.id, InputType.State, state.input_id),
            (shared_state.streamdeck_tab_guid, InputType.StreamDeck, deck.id, InputType.StreamDeck, deck.input_id),
            (shared_state.overlay_tab_guid, InputType.OverlayButton, overlay.id, InputType.OverlayButton, overlay.input_id),
        )
        values = {self.axis: 0.2, first: 0.8}
        with (
            patch.object(handler, "latched_functors", {}),
            patch.object(handler, "process_callbacks", True),
            patch.object(joystick_handling, "get_curved_axis", side_effect=lambda guid, index: values[index]),
            patch("gremlin.momentary_input.profile_inputs", side_effect=lambda kind: {
                InputType.OpenSoundControl: [osc], InputType.Midi: [midi], InputType.State: [state],
                InputType.StreamDeck: [deck], InputType.OverlayButton: [overlay],
            }[kind]),
        ):
            for guid, kind, identifier, event_type, event_id in cases:
                with self.subTest(event_type=event_type):
                    step.override_binding = MomentaryBinding(guid, kind, identifier)
                    restored = MergeData()
                    restored.from_xml(step.to_xml())
                    self.assertEqual(restored.override_input, step.override_input)
                    action._merge_data = [restored]
                    handler.add_latched_functor(guid, "Default", event_handler.Event(kind, restored.override_input[2], guid), functor)
                    with patch.object(functor, "_process_event") as output:
                        for pressed in (True, False):
                            event = event_handler.Event(event_type, event_id, guid, is_pressed=pressed, mode="Default")
                            handler.execute_direct_momentary_event(event)
                    self.assertEqual(len(output.call_args_list), 2)
                    self.assertAlmostEqual(output.call_args_list[0].args[1].current, 0.8)
                    self.assertAlmostEqual(output.call_args_list[1].args[1].current, 0.2)
                    action._merge_data = [step]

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

    def test_profile_snapshot_is_used_only_when_the_catalog_entry_is_missing(self):
        template, item, _, second = self._merge_template()
        source = next(template_inputs(etree.fromstring(template.xml)))
        link = item.templateModel.add(template, bindings={source.key: InputBinding(guid_key(self.guid), second)})
        self._condition(link, "equal")
        path = self.directory / "template-backup.xml"
        self.profile.to_xml(str(path))
        xml = path.read_bytes()
        document = etree.fromstring(xml)
        saved_node = document.find(".//container[@type='template-reference']/template-snapshot")
        payload = saved_node.find("container_template")
        self.assertIsNotNone(payload.find("container/action-set/vjoyremap"))
        self.assertFalse((saved_node.text or "").strip())
        saved_node.text = etree.tostring(payload, encoding="unicode", with_tail=False)
        saved_node.remove(payload)
        legacy_xml = etree.tostring(document)

        root = etree.fromstring(template.xml)
        root.find("container").set("comment", "Updated catalog mapping")
        current = self.catalog.save(replace(template, xml=etree.tostring(root)))
        revised_profile = base_profile.Profile()
        with patch.object(shared_state, "current_profile", revised_profile):
            revised_profile.from_xml(xml, fname_is_xml=True)
            item = revised_profile.getInputItem(self.guid, "Default", AXIS, self.axis)
            revised_link, = item.templateModel
            self.assertEqual(revised_link.refresh_children()[0].comment, "Updated catalog mapping")
            updated_xml = revised_profile.to_xml()

        empty_catalog = TemplateCatalog(self.directory / "missing_catalog.sqlite3")
        with patch.object(template_reference, "user_catalog", return_value=empty_catalog):
            for profile_xml, comment in ((xml, None), (legacy_xml, None), (updated_xml, "Updated catalog mapping")):
                restored = base_profile.Profile()
                with patch.object(shared_state, "current_profile", restored):
                    restored.from_xml(profile_xml, fname_is_xml=True)
                    item = restored.getInputItem(self.guid, "Default", AXIS, self.axis)
                    saved_link, = item.templateModel
                    self.assertIsNone(saved_link.catalog_entry())
                    self.assertEqual(saved_link.saved_entry.id, current.id)
                    self.assertEqual(saved_link.refresh_children()[0].comment, comment)
                    self.assertIn("(saved mapping)", saved_link.report_details()[0])
                    detached, = item.templateModel.detach(saved_link)
                    self.assertEqual([row.input_id for row in detached.getActions()[0].merge_data], [second, second])
                    self.assertEqual(detached.to_xml().find("mapping-condition/condition").get("mode"), "Default")
                    self.assertFalse(list(item.templateModel))

    def test_saved_mapping_ids_stay_unchanged_when_pasting_a_link(self):
        link = self.item.templateModel.add(self.entry)
        self._condition(link, "equal")
        original = link.to_xml()
        pasted = clone_xml_for_paste(original)
        self.assertNotEqual(pasted.get("container_id"), original.get("container_id"))
        self.assertNotEqual(pasted.find("activation-condition/condition").get("condition_id"),
                            original.find("activation-condition/condition").get("condition_id"))
        self.assertEqual(etree.tostring(pasted.find("template-snapshot")), etree.tostring(original.find("template-snapshot")))

    def test_saved_mappings_do_not_add_vjoy_requirements_to_the_profile(self):
        root = etree.fromstring(b"""
            <profile><devices><device type="joystick"><mode><button>
                <container type="template-reference"><template-snapshot><container_template>
                    <container type="basic"><action-set><vjoyremap vjoy="16"/></action-set></container>
                </container_template></template-snapshot></container>
                <container type="basic"><action-set><vjoyremap vjoy="1"/></action-set></container>
            </button></mode></device></devices></profile>
        """)
        self.assertEqual(vjoy_references(root), {1: None})

    def test_reports_expand_template_mappings_and_show_resolved_bindings(self):
        from gremlin import reporting
        from gremlin.profile_statistics import collect_profile_statistics

        entry, item, _, second = self._merge_template()
        entry = self.catalog.save(replace(entry, name="Merge <flight> & trim"))
        source = next(template_inputs(etree.fromstring(entry.xml)))
        link = item.templateModel.add(entry, bindings={source.key: InputBinding(guid_key(self.guid), second)})
        self._condition(link, "equal")
        runtime_container, = link.refresh_children()
        missing = self.other_item.templateModel.add(self.entry)
        missing.template_id = "missing"
        before = self.profile.to_xml()

        stats = collect_profile_statistics(self.profile, shared_state.master_mode)
        template_rows = next(rows for section, _, rows in stats.sections() if section == "Template References")
        active = next(row for row in template_rows if row[3] == entry.name)
        self.assertIn("Merge second", active[4])
        self.assertNotIn("Merge first", active[4])
        self.assertIn("Missing template (missing)", stats.to_markdown())
        self.assertEqual(stats.actions["Virtual Remap"], 1)
        self.assertTrue(any("Template: Merge <flight> & trim [if " in row[4] for row in stats.output_bindings))

        with patch.object(reporting.ReportEngine.klass, "_locate_graphviz", return_value=True):
            engine = reporting.ReportEngine.klass()
        root = reporting.ReportNode(reporting.ReportNodeType.Root)
        with ExitStack() as resources:
            engine.generate_input_item(item, root, resources)
            engine.generate_input_item(self.other_item, root, resources)
            link_node, = root.children[0].children
            child, = link_node.children
            action, = child.children
            self.assertEqual(child.data.tag, "basic")
            self.assertEqual(action.data.name, "Virtual Remap")
            self.assertEqual([data.input_id for data in action.data.merge_data], [second, second])
            self.assertIn("Merge &lt;flight&gt; &amp; trim", engine._get_shape_label(link_node)[1])
            self.assertIn("Merge second", link.to_html())
            missing_node, = root.children[1].children
            self.assertFalse(missing_node.children)
            self.assertIn("Missing template (missing)", engine._get_shape_label(missing_node)[1])

        self.assertIs(link.refresh_children()[0], runtime_container)
        self.assertEqual(self.profile.to_xml(), before)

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

    def test_stepped_axis_save_with_optional_latch(self):
        from gremlin.momentary_input import MomentaryBinding

        container = BasicContainer(self.item)
        action = VjoyRemap(container)
        action.virtual_device = self.loopback.device
        action.action_mode = VjoyAction.VJoySetAxisStepped
        action.step_mode = StepMode.Encoder
        action.vjoy_input_id = self.axis
        action.latched_input_type = BUTTON
        container.add_action(action)
        self.item.containers.addContainer(container)

        for binding in (None, MomentaryBinding(self.guid, BUTTON, self.other)):
            with self.subTest(binding=binding):
                action.stepped_momentary = binding
                node = action.to_xml()
                for field in ("stepped-device-id", "stepped-input-id", "stepped-input-type"):
                    self.assertNotIn(field, node.attrib)
                restored = MomentaryBinding.from_xml(node.find("momentary-input"))
                if binding is None:
                    self.assertIsNone(restored)
                else:
                    self.assertEqual(restored.input, binding.input)
                self.profile.getMappingHash()

        action.stepped_momentary = None
        action.stepped_device_guid = self.guid
        action.stepped_input_type = BUTTON
        action.stepped_input_id = self.other
        node = action.to_xml()
        self.assertEqual(node.get("stepped-device-id"), str(self.guid))
        self.assertEqual(node.get("stepped-input-type"), "button")
        self.assertEqual(node.get("stepped-input-id"), str(self.other))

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

    def test_encoder_and_switch_share_momentary_picker_and_keyboard_routing(self):
        from gremlin.input_types import InputType
        from gremlin.ui.momentary_input import MomentaryBindingWidget

        key = keyboard.key_from_name("F13")
        selected = event_handler.Event(InputType.KeyboardLatched, key, shared_state.keyboard_tab_guid, is_pressed=True)
        container = BasicContainer(self.other_item)
        encoder = VjoyRemap(container)
        encoder.virtual_device = self.loopback.device
        encoder.action_mode = VjoyAction.VJoySetAxisStepped
        encoder.step_mode = StepMode.Encoder
        encoder.vjoy_input_id = self.axis
        container.add_action(encoder)
        editor = encoder.widget(encoder)
        self.addCleanup(editor.deleteLater)
        self.assertIsInstance(editor.step_binding_widget, MomentaryBindingWidget)
        editor.step_binding_widget._selected(selected)
        self.assertEqual(encoder.stepped_momentary.input_id.key_tuple, key.key_tuple)

        switch = SwitchContainer(self.item)
        switch_editor = switch.widget(self.item, switch)
        self.addCleanup(switch_editor.deleteLater)
        positions = switch_editor.findChildren(MomentaryBindingWidget)
        self.assertEqual(len(positions), 2)
        positions[0]._selected(selected)
        restored_switch = SwitchContainer(self.item)
        restored_switch._parse_xml(switch.to_xml())
        self.assertEqual(restored_switch.position_data[0].momentary_binding.input_id.key_tuple, key.key_tuple)

        template = self.catalog.save(replace(MappingTemplate.new("momentary", mapping_xml([container])), name="Encoder key"))
        reference = self.other_item.templateModel.add(template)
        restored_encoder = reference.refresh_children()[0].action_sets[0][0]
        self.assertEqual(restored_encoder.stepped_momentary.input_id.key_tuple, key.key_tuple)
        press = event_handler.Event(
            InputType.Keyboard, key.key_tuple, shared_state.keyboard_tab_guid, is_pressed=True, mode="Default",
        )
        handler = event_handler.EventHandler()
        with patch.object(handler, "latched_functors", {}), patch.object(handler, "process_callbacks", True):
            encoder_functor = restored_encoder.functor(restored_encoder)
            switch_functor = restored_switch.functor(restored_switch)
            for functor in (encoder_functor, switch_functor):
                for guid, kind, identifier, _ in functor.latch_extra_inputs():
                    handler.add_latched_functor(guid, "Default", event_handler.Event(kind, identifier, guid), functor)
            switch_functor.profile_start()
            encoder_functor._last_time = 0
            encoder_functor.encoder = SimpleNamespace(pulse=Mock(return_value=0.3))
            try:
                with patch.object(encoder_functor, "_set_axis") as set_axis, patch.object(switch_functor, "_trigger_press") as trigger:
                    handler.execute_direct_momentary_event(press)
                    handler.execute_direct_momentary_event(press.release_event())
                encoder_functor.encoder.pulse.assert_called_once()
                self.assertEqual(encoder_functor.encoder.pulse.call_args.args[0], -restored_encoder.encoder_direction)
                set_axis.assert_called_once()
                trigger.assert_called_once()
            finally:
                switch_functor.profile_stop()


if __name__ == "__main__":
    unittest.main(verbosity=2)
