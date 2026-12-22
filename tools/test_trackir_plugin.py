"""Checks for the TrackIR user plugin without loading the vendor DLL."""

import ctypes
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from PySide6 import QtTest, QtWidgets

from action_plugins.noop import NoOpAction, NoOpActionFunctor
from container_plugins.basic import BasicContainer
from gremlin import base_profile, config, event_handler, execution_graph, joystick_handling, shared_state, user_plugin
from gremlin.input_types import InputType
from gremlin.tabstate import TabData
from gremlin.types import TabDeviceType
from gremlin.ui.user_plugin_management import ModuleManagementController, PluginDeviceTab, PluginMappingDialog

PLUGIN_PATH = Path(__file__).resolve().parents[1] / "examples" / "TrackIR" / "TrackIR.py"


class TrackIRPluginTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication(["trackir-plugin-test", "-platform", "offscreen"])

    def setUp(self):
        state = {
            name: getattr(joystick_handling, name)
            for name in ("_all_devices_map", "_special_devices_map", "_special_devices", "_config_devices_map", "_config_devices")
        }
        self.enterContext(patch.multiple(joystick_handling, _joystick_initialized=True, **state))
        self.enterContext(patch.object(shared_state, "current_profile", None))
        joystick_handling.registerSpecialDevices()

    def test_large_plugin_filters_once_per_typing_burst(self):
        profile = shared_state.current_profile = base_profile.Profile()
        profile.build_inheritance_tree()
        controller = ModuleManagementController(profile)
        controller.new_module(str(PLUGIN_PATH))
        instance = profile.plugins[0].instances[0]
        self.addCleanup(instance.unload_plugin_module)
        plugin = instance.plugin_module
        for number in range(40):
            plugin.registerInputItem(f"Gear {number:02}")
        mapping = PluginMappingDialog(plugin)
        self.addCleanup(mapping.reject)
        controls = mapping._filter_widget
        with patch.object(mapping.view, "create_ui", wraps=mapping.view.create_ui) as draw:
            QtTest.QTest.keyClicks(controls.search, "gear 3")
            draw.assert_not_called()
            QtTest.QTest.qWait(250)
            draw.assert_called_once()
            self.assertEqual(mapping.model.count(), 10)
            controls.search.setText("gear 39")
            controls.search.returnPressed.emit()
            self.assertEqual(mapping.model.count(), 1)
            controls.clear_button.click()
            self.assertEqual(controls.search.text(), "")
            self.assertEqual(mapping.model.count(), 46)
            self.assertEqual(mapping.view.getSelectedItem().short_display_name, "Gear 39")
            self.assertIs(mapping.view.getSelectedWidget().input_item, mapping.view.getSelectedItem())
            self.assertEqual(draw.call_count, 3)

    def test_axis_mapping_opens_round_trips_and_executes(self):
        profile = shared_state.current_profile = base_profile.Profile()
        profile.build_inheritance_tree()
        open_device = Mock(return_value=True)
        controller = ModuleManagementController(profile, open_input_device=open_device)
        devices_changed = Mock()
        controller.input_devices_changed.connect(devices_changed)
        controller.new_module(str(PLUGIN_PATH))
        devices_changed.assert_called_once_with()
        instance = profile.plugins[0].instances[0]
        plugin = instance.plugin_module
        plugin_class = type(plugin)
        device = plugin.input_device
        self.assertEqual(device.name, "TrackIR")
        self.assertIn(device, joystick_handling.display_devices(profile))
        self.assertIs(joystick_handling.getDevice(device.device_guid), device)
        inputs = list(plugin.model)
        self.assertEqual([item.short_display_name for item in inputs], ["X", "Y", "Z", "Yaw", "Pitch", "Roll"])
        self.assertTrue(all(item.is_axis for item in inputs))

        with patch.object(shared_state, "ui", Mock()):
            tab = PluginDeviceTab(plugin)
            tab.tabData = TabData(0, TabDeviceType.PluginDevice, device)
            tab.ensureLoaded()
            self.assertEqual(list(tab.inputItemListModel), inputs)
            tab.selectInputItemIndex(3, force=True)
            self.assertIs(tab.getSelectedInputItem(), inputs[3])
            controls = tab._filter_widget
            self.assertEqual(controls.counts.text(), "Viewing 6/6")
            pitch_row = tab.inputItemListView.widget(4)
            controls.order.setCurrentIndex(1)
            self.assertIs(tab.inputItemListView.widget(0), pitch_row)
            self.assertEqual([item.short_display_name for item in tab.inputItemListModel], ["Pitch", "Roll", "X", "Y", "Yaw", "Z"])
            self.assertIs(tab.getSelectedInputItem(), inputs[3])
            controls.search.setText("y")
            self.assertEqual(list(tab.inputItemListModel), [inputs[1], inputs[3]])
            self.assertEqual(controls.counts.text(), "Viewing 2/6")
            controls.order.setCurrentIndex(2)
            self.assertEqual(list(tab.inputItemListModel), [inputs[3], inputs[1]])
            controls.mapped.setChecked(True)
            self.assertEqual(controls.counts.text(), "Viewing 0/6")
            self.assertEqual(tab._right_panel_stacked_widget.currentIndex(), 0)
            controls.mapped.setChecked(False)
            self.assertIs(tab.getSelectedInputItem(), inputs[3])
            self.assertNotEqual(tab._right_panel_stacked_widget.currentIndex(), 0)
            controls.clear_button.click()
            controls.order.setCurrentIndex(0)
            self.assertIs(tab.inputItemListView.widget(4), pitch_row)
            self.assertEqual(list(tab.inputItemListModel), inputs)
            self.assertEqual(list(plugin.model), inputs)
            self.assertEqual(controls.counts.text(), "Viewing 6/6")
            tab._cleanup_ui()
            tab.deleteLater()

        controller._map_plugin_inputs(plugin)
        open_device.assert_called_once_with(device.device_guid)
        mapping = PluginMappingDialog(plugin)
        self.assertEqual(list(mapping.model), inputs)
        mapping.reject()
        self.assertIs(profile.first_input(device.device_guid), inputs[0])
        self.assertIs(profile.find_input(device.device_guid, inputs[3].input_id), inputs[3])

        axis = inputs[3]
        container = BasicContainer(axis)
        container.add_action(NoOpAction(container))
        axis.containers.add(container)
        mapping = PluginMappingDialog(plugin)
        mapping._filter_widget.mapped.setChecked(True)
        self.assertEqual(list(mapping.model), [axis])
        self.assertEqual(mapping._filter_widget.counts.text(), "Viewing 1/6")
        self.assertIs(mapping.view.getSelectedItem(), axis)
        mapping.reject()
        plugin.panels["Settings"].profile_id.setValue(12345)

        restored_profile = shared_state.current_profile = base_profile.Profile()
        restored_profile.build_inheritance_tree()
        restored = plugin_class(restored_profile, instance_id=plugin.id)
        restored.from_xml(plugin.to_xml(), restored_profile)
        yaw = list(restored.model)[3]
        self.assertEqual(yaw.input_id, axis.input_id)
        self.assertEqual(restored.input_device.device_guid, device.device_guid)
        self.assertIs(restored_profile.getDeviceNode(device.device_guid), None)
        self.assertEqual(restored.panels["Settings"].profile_id.value(), 12345)
        self.assertEqual(yaw.containers[0].action_sets[0][0].tag, "noop")

        graph = execution_graph.ExecutionContext()
        graph.reset(force_rebuild=True)
        self.assertFalse(graph.getLastBuildError())
        handler = event_handler.EventHandler()
        handler.reset()
        self.addCleanup(handler.clear)
        event = event_handler.Event(InputType.JoystickAxis, yaw.input_id, yaw.device_guid, is_axis=True)
        handler.registerInputItem(yaw.profile_mode, yaw)
        (callback,) = yaw.containers[0].generate_callbacks()
        handler.addCallback(yaw.device_guid, yaw.profile_mode, event, callback.callback, extra_data={"input_item": yaw})
        listener = event_handler.EventListener()
        listener.virtual_event.connect(handler.execute_event)
        self.addCleanup(listener.virtual_event.disconnect, handler.execute_event)
        with patch.object(shared_state, "is_running", True), patch.object(NoOpActionFunctor, "process_event", return_value=True) as execute:
            self.assertTrue(restored.setAxisInputValue("Yaw", 0.5))
            execute.assert_called_once()
            self.assertEqual(execute.call_args.args[0].value, 0.5)

    def test_device_visibility_and_instance_lifecycle(self):
        profile = shared_state.current_profile = base_profile.Profile()
        profile.build_inheritance_tree()
        controller = ModuleManagementController(profile, open_input_device=Mock(return_value=False))
        controller.new_module(str(PLUGIN_PATH))
        (entry,) = profile.plugins
        (original,) = entry.instances
        original_widget = controller.instance_widget_map[original]
        controller.copy_instance(original, original_widget)
        self.assertEqual(entry.instances, [original])
        (device,) = [module.input_device for module in profile.plugin_input_modules()]
        self.assertEqual(device.name, "TrackIR")

        with patch.object(type(config.Configuration()), "show_plugin_inputs_as_devices", False):
            self.assertNotIn(device, joystick_handling.display_devices(profile))
            with patch("gremlin.ui.user_plugin_management.PluginMappingDialog") as dialog:
                controller._map_plugin_inputs(original.plugin_module)
                dialog.assert_called_once_with(original.plugin_module, controller.view)
        module_widget = original_widget.module_widget
        controller.remove_instance(original, original_widget)
        self.assertEqual(list(profile.plugin_input_modules()), [])
        module_widget.btn_add_instance.click()
        (replacement,) = profile.plugin_input_modules()
        self.assertNotEqual(replacement.input_device.device_guid, device.device_guid)
        controller.remove_module(str(PLUGIN_PATH))
        self.assertEqual(list(profile.plugin_input_modules()), [])

    def test_native_frame_layout_and_fresh_normalized_samples(self):
        plugin_class = user_plugin.get_plugin_class(PLUGIN_PATH)
        bindings = plugin_class._poll.__globals__
        frame = bindings["_PoseFrame"]()
        self.assertEqual(ctypes.sizeof(frame), 68)
        self.assertEqual(ctypes.sizeof(bindings["_Signature"]), 400)
        client = bindings["_TrackIRClient"].__new__(bindings["_TrackIRClient"])
        client._frame = frame
        client._last_frame_id = None
        client._get_data = Mock(return_value=0)

        frame.frame_id = 1
        frame.angles[:] = (16383, -16383, 32766)
        frame.position[:] = (-16383, 0, 16383)
        self.assertEqual(client.read_axes(), (-1.0, 0.0, 1.0, 1.0, -1.0, 1.0))
        self.assertIsNone(client.read_axes())
        frame.frame_id = 2
        frame.status = 1
        self.assertIsNone(client.read_axes())


if __name__ == "__main__":
    unittest.main()
