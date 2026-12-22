import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from PySide6 import QtCore, QtTest, QtWidgets

from gremlin import base_profile  # Initialize profile types before input_item.
from gremlin.input_item import ConditionView
from gremlin.input_types import InputType
from gremlin.ui.joystick_device import BaseJoystickCondition
from gremlin.ui.obs_overlay import bindings
from gremlin.ui.obs_overlay.binding_dialog import WidgetBindingsDialog, _BindingPanel
from gremlin.ui.obs_overlay.inspector import OverlayInspector
from gremlin.ui.obs_overlay.model import OverlayScene, led_input_slots
from gremlin.ui.ui_common import Color, QDataCheckbox, QDataComboBox, QDataPushButton, QRememberDialog
from gremlin.util import parse_guid


class OverlayInputBindingDialogTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

    def binding_tabs(self, scene, item):
        dialog = WidgetBindingsDialog(scene, item)
        self.addCleanup(dialog.deleteLater)
        return dialog.findChild(_BindingPanel)

    def test_annunciator_flash_controls(self):
        scene = OverlayScene(bind_events=False)
        item = scene.add_widget("svg_annunciator")
        item["blink"]["enabled"] = True
        inspector = OverlayInspector(scene)
        self.addCleanup(inspector.deleteLater)
        for panel in (inspector, self.binding_tabs(scene, item)):
            combo = next(box for box in panel.findChildren(QDataComboBox) if box.findText("Current color") >= 0)
            self.assertEqual(combo.currentText(), "Current color")
            combo.setCurrentIndex(2)
            self.assertEqual(item["style"]["annunciator_flash_color"], combo.currentData())
            combo.setCurrentText("Current color")
            self.assertFalse(item["style"]["annunciator_flash_color"])
            for title, key in (("While pressed", "while_pressed"), ("While released", "while_released"),
                               ("During transition", "while_transition")):
                label = next(label for label in panel.findChildren(QtWidgets.QLabel) if label.text() == title)
                box = label.buddy()
                box.click()
                self.assertTrue(item["blink"][key])
                box.click()
                self.assertFalse(item["blink"][key])

    def test_annunciator_flash_enable_binding(self):
        from gremlin.ui.obs_overlay.blink import OverlayBlinkTracker, widget_blink_is_armed

        scene = OverlayScene(bind_events=False)
        item = scene.add_widget("svg_annunciator")
        item["blink"]["enabled"] = True
        panel = self.binding_tabs(scene, item)
        key = (item["id"], "flash_binding")
        self.assertIn(key, panel._binding_controls)
        panel._bind(*key, source="state", state_name="Gear warning")
        restored = OverlayScene(bind_events=False)
        restored.from_dict(scene.to_dict())
        lamp = restored.widget_by_id(item["id"])
        self.assertEqual(lamp["flash_binding"]["state_name"], "Gear warning")
        self.assertTrue(widget_blink_is_armed(lamp))
        tracker = OverlayBlinkTracker()
        self.addCleanup(tracker.forget, lamp["id"])
        with patch.object(bindings, "read_button", return_value=True) as state:
            self.assertTrue(tracker.observe(lamp, (False, False)))
            self.assertTrue(tracker.is_active(lamp, (False, False)))
            state.assert_called_with(lamp["flash_binding"])
            state.return_value = False
            self.assertTrue(tracker.observe(lamp, (False, False)))
            self.assertFalse(tracker.is_active(lamp, (False, False)))
            self.assertTrue(bindings.widget_is_enabled(lamp))
            lamp["blink"]["while_pressed"] = True
            self.assertFalse(tracker.is_active(lamp, (False, True)))
            state.return_value = True
            self.assertFalse(tracker.is_active(lamp, (False, False)))
            self.assertTrue(tracker.is_active(lamp, (False, True)))
            lamp["blink"]["enabled"] = False
            self.assertFalse(tracker.is_active(lamp, (False, True)))
        panel._clear_channel(*key)
        self.assertFalse(widget_blink_is_armed(item))

    def test_input_bindings_button_tracks_active_assignments(self):
        scene = OverlayScene(bind_events=False)
        item = scene.add_widget("axis_xyz")
        inspector = OverlayInspector(scene)
        self.addCleanup(inspector.deleteLater)
        button = next(
            button for button in inspector.findChildren(QDataPushButton)
            if button.text().startswith("Input Bindings")
        )
        self.assertTrue(button.icon().isNull())

        assignment = {"source": "osc", "osc_address": "/test/axis"}
        scene.apply_widget_update(item["id"], binding_y=assignment)
        self.assertFalse(button.icon().isNull())

        scene.apply_widget_update(item["id"], binding_y={**assignment, "disabled_binding": assignment})
        self.assertTrue(button.icon().isNull())

        scene.apply_widget_update(item["id"], visibility_binding={"source": "osc", "osc_address": "/test/show"})
        self.assertFalse(button.icon().isNull())

    def test_axis_and_state_bindings_have_themed_tabs_with_live_icons(self):
        scene = OverlayScene(bind_events=False)
        item = scene.add_widget("axis_xyz")
        scene.apply_widget_update(
            item["id"],
            binding_y={"source": "osc", "osc_address": "/test/axis", "input_type": "axis"},
            enabled_binding={"source": "osc", "osc_address": "/test/enable"},
        )
        panel = self.binding_tabs(scene, item)
        tabs = panel._tabs
        titles = [tabs.tabText(i) for i in range(tabs.count())]
        self.assertEqual(titles, [
            "Configuration", "Axis X", "Axis Y", "Axis Z", "Enabled input", "Visibility input", "Blinking",
        ])
        self.assertEqual(tabs.tabBar().styleSheet(), Color().cssTab())
        self.assertEqual([i for i in range(tabs.count()) if not tabs.tabIcon(i).isNull()], [2, 4])

        tabs.setCurrentIndex(2)
        checkbox = next(
            box for box in tabs.currentWidget().findChildren(QDataCheckbox)
            if box.text() == "Use this binding"
        )
        checkbox.setChecked(False)
        current = panel._tabs
        self.assertEqual(current.currentIndex(), 2)
        self.assertTrue(current.tabIcon(2).isNull())
        self.assertEqual(item["binding_y"]["disabled_binding"]["osc_address"], "/test/axis")

        checkbox = next(
            box for box in current.currentWidget().findChildren(QDataCheckbox)
            if box.text() == "Use this binding"
        )
        checkbox.setChecked(True)
        current = panel._tabs
        self.assertEqual(current.currentIndex(), 2)
        self.assertFalse(current.tabIcon(2).isNull())
        self.assertEqual(item["binding_y"]["osc_address"], "/test/axis")

    def test_unassigned_binding_starts_unchecked_and_can_be_configured(self):
        scene = OverlayScene(bind_events=False)
        item = scene.add_widget("axis_fader", push_undo=False)
        panel = self.binding_tabs(scene, item)
        panel._tabs.setCurrentIndex(1)

        def checkbox():
            return next(
                box for box in panel._tabs.currentWidget().findChildren(QDataCheckbox)
                if box.text() == "Use this binding"
            )

        self.assertFalse(checkbox().isChecked())
        self.assertTrue(panel._tabs.tabIcon(1).isNull())
        checkbox().setChecked(True)
        self.assertTrue(checkbox().isChecked())
        self.assertFalse(scene._undo)
        self.assertTrue(panel._tabs.tabIcon(1).isNull())

        panel._bind(item["id"], source="osc", rebuild=True)
        self.assertTrue(checkbox().isChecked())
        panel._bind(item["id"], osc_address="/test/fader")
        self.assertTrue(checkbox().isChecked())
        self.assertFalse(panel._tabs.tabIcon(1).isNull())

        row = checkbox().parentWidget()
        clear = next(button for button in row.findChildren(QDataPushButton) if button.text() == "Clear")
        self.assertEqual(row.layout().indexOf(clear), row.layout().indexOf(checkbox()) + 1)
        QtTest.QTest.mouseClick(clear, QtCore.Qt.LeftButton)
        self.assertFalse(checkbox().isChecked())
        self.assertTrue(panel._tabs.tabIcon(1).isNull())

    def test_configured_visibility_condition_has_own_tab(self):
        scene = OverlayScene(bind_events=False)
        item = scene.add_widget("label")
        scene.apply_widget_update(item["id"], visibility={
            "conditions": [{"kind": "osc", "osc_address": "/test/show"}],
        })
        tabs = self.binding_tabs(scene, item)._tabs
        icons = {tabs.tabText(i): not tabs.tabIcon(i).isNull() for i in range(tabs.count())}
        self.assertTrue(icons["Condition A"])
        self.assertTrue(icons["Configuration"])
        self.assertFalse(icons["Visibility input"])

    def test_custom_and_telemetry_stats_have_separate_binding_tabs(self):
        scene = OverlayScene(bind_events=False)
        item = scene.add_widget("sys_stats")
        scene.apply_widget_update(item["id"], stats=[
            {"stat": "custom", "custom_name": "reading"},
            {"stat": "telemetry"},
        ])
        tabs = self.binding_tabs(scene, item)._tabs
        icons = {tabs.tabText(i): not tabs.tabIcon(i).isNull() for i in range(tabs.count())}
        self.assertTrue(icons["Stat 1"])
        self.assertFalse(icons["Stat 2"])

    def test_configuration_adds_removes_and_combines_visibility_inputs(self):
        scene = OverlayScene(bind_events=False)
        item = scene.add_widget("label")
        scene.apply_widget_update(item["id"], visibility={
            "conditions": [
                {"kind": "osc", "osc_address": "/test/first"},
                {"kind": "osc", "osc_address": "/test/second"},
            ],
        })
        panel = self.binding_tabs(scene, item)
        config = panel._tabs.widget(0)
        self.assertEqual(panel._tabs.tabText(0), "Configuration")
        combo = next(box for box in config.findChildren(QDataComboBox) if box.findData("nand") >= 0)
        combo.setCurrentIndex(combo.findData("any"))
        self.assertEqual(item["visibility"]["join"], "any")
        self.assertEqual(item["visibility"]["expression"], "")
        with patch.object(bindings, "evaluate_visibility_condition", side_effect=[True, False]):
            self.assertTrue(bindings.widget_conditions_match(item))

        config = panel._tabs.widget(0)
        add = next(button for button in config.findChildren(QDataPushButton) if button.text() == "Add condition")
        QtTest.QTest.mouseClick(add, QtCore.Qt.LeftButton)
        self.assertEqual(len(item["visibility"]["conditions"]), 3)
        self.assertEqual(item["visibility"]["join"], "any")
        self.assertEqual(item["visibility"]["expression"], "")

        config = panel._tabs.widget(0)
        remove = next(button for button in config.findChildren(QDataPushButton) if button.text() == "Remove")
        QtTest.QTest.mouseClick(remove, QtCore.Qt.LeftButton)
        self.assertEqual(len(item["visibility"]["conditions"]), 2)

    def test_configuration_led_operator_applies_to_runtime_and_round_trips(self):
        scene = OverlayScene(bind_events=False)
        item = scene.add_widget("led")
        slot, = led_input_slots(item["style"])
        scene.apply_widget_update(item["id"], led_inputs={slot: [
            {"source": "osc", "osc_address": "/test/first"},
            {"source": "osc", "osc_address": "/test/second"},
        ]})
        panel = self.binding_tabs(scene, item)
        config = panel._tabs.widget(0)
        combo = next(box for box in config.findChildren(QDataComboBox) if box.findText("XOR") >= 0)
        combo.setCurrentText("AND")

        restored = OverlayScene(bind_events=False)
        restored.from_dict(scene.to_dict())
        loaded = restored.widget_by_id(item["id"])
        self.assertEqual(loaded["style"]["led_input_operations"][slot], "AND")
        with patch.object(bindings, "_read_led_input", side_effect=[True, False]):
            self.assertEqual(bindings._read_led(loaded), (False,))
        with patch.object(bindings, "_read_led_input", side_effect=[True, None]):
            self.assertEqual(bindings._read_led(loaded), (False,))
        with patch.object(bindings, "_read_led_input", return_value=True):
            self.assertEqual(bindings._read_led(loaded), (True,))

        delete = next(button for button in config.findChildren(QDataPushButton) if button.toolTip() == "Delete")
        QtTest.QTest.mouseClick(delete, QtCore.Qt.LeftButton)
        self.assertEqual(len(item["led_inputs"][slot]), 1)

    def test_graph_dataset_add_and_remove_controls_are_in_configuration(self):
        scene = OverlayScene(bind_events=False)
        item = scene.add_widget("axis_graph")
        panel = self.binding_tabs(scene, item)
        config = panel._tabs.widget(0)
        add = next(button for button in config.findChildren(QDataPushButton) if button.text() == "Add dataset")
        before = len(item["series"])
        QtTest.QTest.mouseClick(add, QtCore.Qt.LeftButton)
        self.assertEqual(len(item["series"]), before + 1)
        config = panel._tabs.widget(0)
        remove = next(button for button in config.findChildren(QDataPushButton) if button.text() == "Remove")
        QtTest.QTest.mouseClick(remove, QtCore.Qt.LeftButton)
        self.assertEqual(len(item["series"]), before)

    def test_clear_led_binding_keeps_the_slot_and_discards_saved_assignment(self):
        scene = OverlayScene(bind_events=False)
        item = scene.add_widget("led")
        slot, = led_input_slots(item["style"])
        scene.apply_widget_update(item["id"], led_inputs={slot: [
            {"source": "osc", "osc_address": "/test/led"},
        ]})
        panel = self.binding_tabs(scene, item)
        panel._tabs.setCurrentIndex(1)
        page = panel._tabs.currentWidget()
        checkbox = next(box for box in page.findChildren(QDataCheckbox) if box.text() == "Use this binding")
        self.assertTrue(checkbox.isChecked())
        checkbox.setChecked(False)
        self.assertEqual(item["led_inputs"][slot][0]["disabled_binding"]["osc_address"], "/test/led")

        page = panel._tabs.currentWidget()
        checkbox = next(box for box in page.findChildren(QDataCheckbox) if box.text() == "Use this binding")
        row = checkbox.parentWidget()
        clear = next(button for button in row.findChildren(QDataPushButton) if button.text() == "Clear")
        QtTest.QTest.mouseClick(clear, QtCore.Qt.LeftButton)

        binding, = item["led_inputs"][slot]
        self.assertFalse(binding.get("disabled_binding"))
        self.assertFalse(bindings.binding_is_configured(binding))
        self.assertTrue(panel._tabs.tabIcon(1).isNull())

    def test_condition_source_can_be_edited_and_read_after_reloading(self):
        scene = OverlayScene(bind_events=False)
        item = scene.add_widget("label")
        panel = self.binding_tabs(scene, item)
        panel._tabs.setCurrentIndex(1)
        source = next(
            combo for combo in panel._tabs.currentWidget().findChildren(QDataComboBox)
            if combo.findData("condition") >= 0
        )
        source.setCurrentIndex(source.findData("condition"))
        self.assertEqual(item["enabled_binding"]["source"], "condition")
        self.assertTrue(panel._tabs.tabIcon(1).isNull())
        edit = next(
            button for button in panel._tabs.currentWidget().findChildren(QDataPushButton)
            if button.text().startswith("Edit conditions")
        )

        def edit_rule(dialog):
            view = dialog.findChild(ConditionView)
            self.assertIn("Joystick", view.condition_map)
            self.assertIn("Virtual", view.condition_map)
            self.assertNotIn("Action", view.condition_map)
            view.condition_selector.setCurrentText("Mode Condition")
            view._add_condition()
            view.model.itemAt(0).mode = "Flight"
            combo = next(menu for menu in dialog.findChildren(QDataComboBox) if menu.findData("any") >= 0)
            combo.setCurrentIndex(combo.findData("any"))
            return QtWidgets.QDialog.Accepted

        profile = SimpleNamespace(mode_list=lambda: ["Default", "Flight", "Parking"])
        with (
            patch.object(bindings.gremlin.shared_state, "current_profile", profile),
            patch.object(bindings.gremlin.joystick_handling, "_joystick_initialized", True),
            patch.object(QRememberDialog, "exec", edit_rule),
        ):
            edit.click()
        self.assertFalse(panel._tabs.tabIcon(1).isNull())
        self.assertEqual(item["enabled_binding"]["condition_rule"]["join"], "any")
        self.assertIn('condition-type="mode"', item["enabled_binding"]["condition_xml"])

        restored = OverlayScene(bind_events=False)
        restored.from_dict(scene.to_dict())
        loaded = restored.widget_by_id(item["id"])
        with patch.object(bindings.gremlin.shared_state, "edit_mode", "Flight"), patch.object(bindings.gremlin.shared_state, "current_mode", "Flight"):
            self.assertTrue(bindings.widget_is_enabled(loaded))
        with patch.object(bindings.gremlin.shared_state, "current_mode", "Parking"):
            self.assertFalse(bindings.widget_is_enabled(loaded))
        self.assertFalse(bindings.binding_is_writable(loaded["enabled_binding"]))

    def test_condition_source_is_a_button_input_for_an_led(self):
        scene = OverlayScene(bind_events=False)
        item = scene.add_widget("led")
        slot, = led_input_slots(item["style"])
        rule = {"join": "all", "conditions": [
            {"letter": "A", "kind": "osc", "osc_address": "/test/first"},
            {"letter": "B", "kind": "osc", "osc_address": "/test/second"},
        ]}
        scene.apply_widget_update(item["id"], led_inputs={slot: [{"source": "condition", "condition_rule": rule}]})
        auto_binding, = item["led_inputs"][slot]
        self.assertEqual(auto_binding["source"], "condition")
        with patch.object(bindings, "_read_message_button", side_effect=[True, False]):
            self.assertEqual(bindings.read_widget_value(item), (False,))
        with patch.object(bindings, "_read_message_button", return_value=True):
            self.assertEqual(bindings.read_widget_value(item), (True,))

    def test_led_uses_axis_comparison_as_its_only_input_after_reload(self):
        scene = OverlayScene(bind_events=False)
        item = scene.add_widget("led")
        slot, = led_input_slots(item["style"])
        panel = self.binding_tabs(scene, item)
        panel._add_led_input(item, slot)
        panel.rebuild()
        panel._tabs.setCurrentIndex(1)
        source = next(
            combo for combo in panel._tabs.currentWidget().findChildren(QDataComboBox)
            if combo.findData("condition") >= 0
        )
        source.setCurrentIndex(source.findData("condition"))
        panel.rebuild()
        edit = next(
            button for button in panel._tabs.currentWidget().findChildren(QDataPushButton)
            if button.text().startswith("Edit conditions")
        )

        axis_guid = parse_guid("{B4CA5720-11D0-11E9-8002-444553540000}")

        def edit_rule(dialog):
            view = dialog.findChild(ConditionView)
            joystick = BaseJoystickCondition(target=view._container)
            joystick.device_guid = axis_guid
            joystick.input_type = InputType.JoystickAxis
            joystick.input_id = 1
            joystick.comparison = "inside"
            joystick.range = [0.5, 1.0]
            view.model.add(joystick)
            return QtWidgets.QDialog.Accepted

        with patch.object(bindings.gremlin.joystick_handling, "_joystick_initialized", True), patch.object(QRememberDialog, "exec", edit_rule):
            edit.click()

        restored = OverlayScene(bind_events=False)
        restored.from_dict(scene.to_dict())
        loaded = restored.widget_by_id(item["id"])
        native_binding, = loaded["led_inputs"][slot]
        self.assertIn('condition-type="joystick"', native_binding["condition_xml"])
        with patch("gremlin.input_devices.JoystickProxy", return_value=MagicMock()), patch.object(
            bindings.gremlin.joystick_handling, "get_curved_axis", side_effect=[0.49, 0.51],
        ) as read_axis:
            self.assertEqual(bindings.read_widget_value(loaded), (False,))
            self.assertEqual(bindings.read_widget_value(loaded), (True,))
            self.assertEqual(str(read_axis.call_args.args[0]), str(axis_guid))
            self.assertEqual(read_axis.call_args.args[1], 1)

    def test_virtual_axis_condition_uses_the_virtual_output_value(self):
        condition = {
            "kind": "vjoy_axis", "vjoy_id": 1, "input_id": 3,
            "axis_operator": "<=", "axis_threshold": -0.5,
        }
        device = SimpleNamespace(connected=True, disabled=False, axis_id_map={3: 1})
        with patch.object(bindings, "overlay_virtual_device", return_value=device), patch.object(
            bindings, "_virtual_input_only", return_value=False,
        ), patch.object(bindings, "_proxy_axis_value", side_effect=[-0.4, -0.5]) as read_axis:
            self.assertFalse(bindings.evaluate_visibility_condition(condition))
            self.assertTrue(bindings.evaluate_visibility_condition(condition))
            read_axis.assert_called_with(1, 3)
