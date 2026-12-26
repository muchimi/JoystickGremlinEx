"""Qt checks for plugin selection, configuration and pane layout."""

import hashlib
import json
import sys
import tempfile
import unittest
from pathlib import Path
from threading import Thread
from time import monotonic
from types import SimpleNamespace
from unittest.mock import Mock, patch

from PySide6 import QtCore, QtGui, QtTest, QtWidgets
from shiboken6 import Shiboken

import dinput
from action_plugins.noop import NoOpAction, NoOpActionFunctor
from container_plugins.basic import BasicContainer
from gremlin import (
    base_profile,
    code_runner,
    config,
    delivered_plugins,
    event_handler,
    execution_graph,
    input_devices,
    joystick_handling,
    keyboard,
    shared_state,
    user_plugin,
)
from gremlin.input_types import InputType
from gremlin.tabstate import TabData
from gremlin.types import DeviceType, TabDeviceType
from gremlin.ui.osc_device import InputOscClient, OscInputConfigDialog, OscInterface
from gremlin.ui.ui_common import QDataPushButton, QDoubleClickSpinBox, QFloatSpinBox, QLineEdit, QRoundedGroupBox, QSideBarContainer
from gremlin.ui.user_plugin_management import (
    AbstractPluginModule,
    ModuleManagementController,
    ModuleManagementViewWidget,
    PluginDeviceTab,
    PluginMappingDialog,
    PluginModuleConditionsDialog,
    PluginOscAddressEdit,
    PluginOscBindingsDialog,
    PluginTrigger,
    PluginTriggerDialog,
)


SCREENSHOT_PLUGIN = delivered_plugins.application_root() / delivered_plugins.SCREENSHOT


class PluginPaneTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication(
            ["plugin-pane-test", "-platform", "offscreen"],
        )

    @staticmethod
    def settle():
        loop = QtCore.QEventLoop()
        QtCore.QTimer.singleShot(20, loop.quit)
        loop.exec()

    def test_optional_plugin_name_shares_the_definition_cache(self):
        with tempfile.TemporaryDirectory() as directory, patch.dict("sys.modules"):
            path = Path(directory) / "named.py"
            path.write_text(
                "from gremlin.user_plugin import StringVariable\n"
                'setting = StringVariable("Setting", "Test", "initial")\n'
                "def name():\n"
                '    return "Named Plugin"\n',
                encoding="utf-8",
            )
            self.assertEqual(user_plugin.get_plugin_name(path), "Named Plugin")
            (definition,) = user_plugin.get_variable_definitions(path)
            self.assertIs(user_plugin.get_variable_definitions(path)[0], definition)
            path.write_text("value = 1\n", encoding="utf-8")
            self.assertEqual(user_plugin.get_plugin_name(path), str(path))
            self.assertEqual(user_plugin.get_variable_definitions(path), ())

    def test_class_plugin_instance_limit_applies_to_add_and_copy(self):
        with (
            tempfile.TemporaryDirectory() as directory,
            patch.object(joystick_handling, "_joystick_initialized", True),
            patch.object(shared_state, "current_profile", None),
        ):
            joystick_handling.registerSpecialDevices()
            for option in ("", ", singleton=False"):
                with self.subTest(option=option):
                    path = Path(directory) / ("multiple.py" if option else "singleton.py")
                    path.write_text(
                        "from gremlin.ui.user_plugin_management import AbstractPluginModule\n"
                        "class TestPlugin(AbstractPluginModule):\n"
                        "    def __init__(self, profile=None, *, instance_id=None):\n"
                        f"        super().__init__(profile, instance_id=instance_id{option})\n",
                        encoding="utf-8",
                    )
                    profile = base_profile.Profile()
                    controller = ModuleManagementController(profile)
                    self.addCleanup(controller.view.deleteLater)
                    controller.new_module(str(path))
                    (entry,) = profile.plugins
                    (first,) = entry.instances
                    self.assertEqual(first.plugin_module.singleton, not option)
                    module_widget = controller.view.module_list.widget_list[0]
                    first_widget = controller.instance_widget_map[first]
                    self.assertEqual(module_widget.btn_add_instance.isEnabled(), bool(option))
                    self.assertEqual(first_widget.btn_copy.isEnabled(), bool(option))

                    module_widget.btn_add_instance.click()
                    first_widget.btn_copy.click()
                    self.assertEqual(len(entry.instances), 3 if option else 1)
                    if not option:
                        controller.create_new_module_instance(module_widget, entry)
                        controller.copy_instance(first, first_widget)
                        controller.new_module(str(path.parent) + "/./" + path.name)
                        self.assertEqual(profile.plugins, [entry])
                        self.assertEqual(entry.instances, [first])

                        controller.remove_instance(first, first_widget)
                        self.assertTrue(module_widget.btn_add_instance.isEnabled())
                        module_widget.btn_add_instance.click()
                        (replacement,) = entry.instances
                        self.assertIsNot(replacement, first)
                        self.assertFalse(module_widget.btn_add_instance.isEnabled())
                    controller.remove_module(str(path))

    def test_plugins_page_restores_profile_selection_and_defaults_to_first_on_add(self):
        with (
            tempfile.TemporaryDirectory() as directory,
            patch.object(joystick_handling, "_joystick_initialized", True),
            patch.object(shared_state, "current_profile", None),
        ):
            joystick_handling.registerSpecialDevices()
            root = Path(directory)
            first, second, third = (root / f"{name}.py" for name in ("first", "second", "third"))
            for path in (first, second, third):
                path.write_text(f"def name():\n    return {path.stem!r}\n", encoding="utf-8")

            profile = base_profile.Profile()
            controller = ModuleManagementController(profile)
            self.addCleanup(controller.view.deleteLater)
            controller.new_module(str(first))
            self.assertEqual(controller.view.configuration_title.text(), "first")
            controller.new_module(str(second))
            self.assertEqual(controller.view.configuration_title.text(), "first")
            controller.view.module_list.widget_list[1].btn_select.click()
            self.assertEqual(profile.getLastPluginSelection(), str(second))

            xml = root / "profile.xml"
            sidecar = xml.with_suffix(".json")
            sidecar.write_text(json.dumps({"obs_overlay": {"test": True}}), encoding="utf-8")
            profile.setProfileFile(str(xml))
            with (
                patch.object(profile, "to_xml"),
                patch.multiple(config, OVERLAY_ENABLED=False, AFCS_ENABLED=False, STREAMDECK_ENABLED=False),
            ):
                profile.save(backup=False)
            saved = json.loads(sidecar.read_text(encoding="utf-8"))
            self.assertEqual(saved["last_plugin_selection"], str(second))
            self.assertEqual(saved["obs_overlay"], {"test": True})

            reopened = base_profile.Profile()
            reopened.setProfileFile(str(xml))
            for module in reversed(profile.plugins):
                entry = base_profile.Plugin(reopened)
                entry.from_xml(module.to_xml())
                reopened.plugins.append(entry)
            restored = ModuleManagementController(reopened)
            self.addCleanup(restored.view.deleteLater)
            restored.view.show()
            self.assertEqual(restored.view.configuration_title.text(), "second")
            restored.refresh_module_list()
            self.assertTrue(restored.view.module_list.widget_list[0].btn_select.isChecked())
            restored.view.hide()
            restored._select(None, None)  # Simulate a page displayed without an active row.
            restored.view.show()
            self.assertEqual(restored.view.configuration_title.text(), "second")
            restored.view.hide()

            restored.remove_module(str(second))
            self.assertIsNone(reopened.getLastPluginSelection())
            restored.new_module(str(third))
            self.assertEqual(restored.view.configuration_title.text(), "first")
            self.assertEqual(reopened.getLastPluginSelection(), str(first))

    def test_restored_configuration_belongs_to_selected_row_after_model_reorder(self):
        with (
            tempfile.TemporaryDirectory() as directory,
            patch.object(joystick_handling, "_joystick_initialized", True),
            patch.object(shared_state, "current_profile", None),
            patch.dict(config.Configuration()._data, {"plugin_configuration_visible": True}),
        ):
            joystick_handling.registerSpecialDevices()
            profile = base_profile.Profile()
            controller = ModuleManagementController(profile)
            self.addCleanup(controller.view.deleteLater)
            for name in ("alpha", "beta"):
                path = Path(directory) / f"{name}.py"
                path.write_text(f"def name():\n    return {name!r}\n", encoding="utf-8")
                controller.new_module(str(path))
            first, second = controller.view.module_list.widget_list
            first.has_variables = second.has_variables = True
            selected = profile.plugins[1].instances[0]
            profile.setLastPluginSelection(selected.parent.file_name)
            controller._select(None, None)
            profile.plugins.reverse()
            controller.view.show()
            self.assertTrue(second.btn_select.isChecked())
            self.assertFalse(first.btn_select.isChecked())
            self.assertEqual(controller.view.configuration_title.text(), "beta")
            self.assertIs(controller._configured_instance, selected)

    def test_plugins_page_defaults_to_opentrack_with_missing_or_stale_selection(self):
        with (
            tempfile.TemporaryDirectory() as directory,
            patch.object(joystick_handling, "_joystick_initialized", True),
            patch.object(shared_state, "current_profile", None),
            patch.dict(config.Configuration()._data, {"plugin_configuration_visible": True}),
        ):
            joystick_handling.registerSpecialDevices()
            for key, selection in (("missing", {}), ("stale", {"last_plugin_selection": "removed.py"})):
                with self.subTest(selection=key):
                    profile = base_profile.Profile()
                    profile.build_inheritance_tree()
                    xml = Path(directory) / f"{key}.xml"
                    profile.setProfileFile(str(xml))
                    sidecar = xml.with_suffix(".json")
                    sidecar.write_text(json.dumps(selection), encoding="utf-8")
                    plugin = base_profile.Plugin(profile)
                    plugin.file_name = user_plugin.resolve_plugin_path("plugins/opentrack/OpenTrack.py")
                    instance = base_profile.PluginInstance(plugin)
                    instance.name = "Default"
                    plugin.instances.append(instance)
                    profile.plugins.append(plugin)

                    controller = ModuleManagementController(profile)
                    try:
                        controller.view.show()
                        self.assertTrue(controller.view.module_list.widget_list[0].btn_select.isChecked())
                        self.assertEqual(controller.view.configuration_title.text(), "OpenTrack")
                        self.assertIs(controller._configured_instance, instance)
                        self.assertEqual(json.loads(sidecar.read_text(encoding="utf-8"))["last_plugin_selection"],
                                         "plugins/opentrack/OpenTrack.py")
                    finally:
                        controller.view.close()
                        controller.view.deleteLater()
                        instance.unload_plugin_module()

    def test_plugin_instance_repairs_invalid_namespace_before_construction(self):
        from uuid import UUID
        from lxml import etree

        class TestPlugin(AbstractPluginModule):
            def __init__(self, profile, *, instance_id=None):
                self.constructor_id = UUID(instance_id)
                super().__init__(profile, instance_id=instance_id)

        self.enterContext(patch.object(joystick_handling, "_joystick_initialized", True))
        joystick_handling.registerSpecialDevices()
        profile = base_profile.Profile()
        for saved in ("legacy", "", None, "{83A59FDB-31F5-4299-AF09-E1ECA76F54A5}"):
            with self.subTest(saved=saved):
                instance = base_profile.PluginInstance(base_profile.Plugin(profile))
                instance.name = "Default"
                instance.plugin_xml = etree.Element("PLUGIN", name="Test")
                if saved is not None:
                    instance.plugin_xml.set("id", saved)
                plugin = instance.load_plugin_module(TestPlugin)
                self.assertEqual(plugin.constructor_id.hex, plugin.id)
                if saved and saved.startswith("{"):
                    self.assertEqual(UUID(saved), plugin.constructor_id)
                restored = base_profile.PluginInstance(instance.parent)
                restored.from_xml(instance.to_xml())
                next_plugin = restored.load_plugin_module(TestPlugin)
                self.assertEqual(plugin.id, next_plugin.id)
                self.assertEqual(plugin._input_device_guid(), next_plugin._input_device_guid())
                self.assertEqual(plugin._input_id("Jump"), next_plugin._input_id("Jump"))

    def test_runtime_loads_star_citizen_with_relative_imports(self):
        path = str(delivered_plugins.application_root() / delivered_plugins.STAR_CITIZEN)
        self.assertIsNotNone(user_plugin.get_plugin_class(path))
        module = Mock()
        instance = SimpleNamespace(name="Default", is_configured=lambda: True, variables={}, plugin_module=module)
        plugin = SimpleNamespace(file_name=path, instances=[instance])

        runner = SimpleNamespace(event_handler=object())
        with (
            patch.object(sys, "path", sys.path.copy()),
            patch.object(input_devices.start_registry, "add") as start,
            patch.object(input_devices.stop_registry, "add") as stop,
        ):
            code_runner.CodeRunner._load_user_plugins(runner, [plugin])

        start.assert_called_once_with(module._start_runtime)
        stop.assert_called_once_with(module._stop_runtime)
        module.register_runtime.assert_called_once_with(runner.event_handler)

    def test_runtime_preserves_legacy_instance_settings_and_isolates_plugin_folders(self):
        with (
            tempfile.TemporaryDirectory() as directory,
            patch.dict(sys.modules),
            patch.object(sys, "path", sys.path.copy()),
            patch.object(user_plugin, "variable_registry", user_plugin.VariableRegistry()),
            patch.object(input_devices.start_registry, "add") as start,
        ):
            plugins = []
            for folder_name in ("first", "second"):
                folder = Path(directory) / folder_name
                folder.mkdir()
                (folder / "__init__.py").write_text("from .helper import prefix\n", encoding="utf-8")
                (folder / "helper.py").write_text(f"prefix = {folder_name!r}\n", encoding="utf-8")
                path = folder / "plugin.py"
                path.write_text(
                    "from . import prefix\n"
                    "from gremlin.input_devices import gremlin_start\n"
                    "from gremlin.user_plugin import StringVariable\n"
                    'setting = StringVariable("Setting", "Test", "default")\n'
                    "if setting.variable_set:\n"
                    "    @gremlin_start()\n"
                    "    def on_start():\n"
                    "        return prefix, setting.value\n",
                    encoding="utf-8",
                )
                self.assertEqual(user_plugin.get_variable_definitions(path)[0].value, "default")
                instances = [
                    SimpleNamespace(name=value, is_configured=lambda: True, plugin_module=None,
                                    variables={"Setting": SimpleNamespace(name="Setting", value=value)})
                    for value in ("one", "two")
                ]
                plugins.append(SimpleNamespace(file_name=str(path), instances=instances))

            code_runner.CodeRunner._load_user_plugins(SimpleNamespace(), plugins)
            self.assertEqual(
                [call.args[0].__wrapped__() for call in start.call_args_list],
                [("first", "one"), ("first", "two"), ("second", "one"), ("second", "two")],
            )

    def test_vjoy_startup_and_repeater_read_plugin_axes(self):
        from action_plugins.map_to_vjoy import VJoyRemapFunctor, VjoyRemap
        from gremlin.types import SyncMode, VjoyAction

        with (
            patch.object(joystick_handling, "_joystick_initialized", True),
            patch.object(shared_state, "current_profile", None),
            patch.object(shared_state, "runtime_mode", None),
            patch.object(shared_state, "is_running", True),
            patch.object(joystick_handling, "VjoyStart") as startup,
        ):
            joystick_handling.registerSpecialDevices()
            profile = base_profile.Profile()
            profile.build_inheritance_tree()
            plugin = AbstractPluginModule(profile)
            axis = plugin.registerInputItem("Head yaw", input_type=InputType.JoystickAxis)
            profile.plugins.append(SimpleNamespace(instances=[SimpleNamespace(plugin_module=plugin)]))
            shared_state.current_profile = profile
            shared_state.runtime_mode = profile.get_start_mode()

            action = SimpleNamespace(
                hardware_device_guid=axis.device_guid, hardware_input_id=axis.input_id,
                hardware_raw_input_type=InputType.JoystickAxis, vjoy_id=1, sync_mode=SyncMode.Input,
                input_is_hardware=lambda: False,
                get_filtered_axis_value=lambda value, curves: value,
                get_ranged_axis_value=lambda value: value,
            )
            target = SimpleNamespace(device_guid=dinput.GUID_Virtual, data={}, name="Test output")
            functor = SimpleNamespace(
                _valid=True, _target_device=lambda _: target, _output_key=lambda vjoy_id: vjoy_id,
                _send_flags=lambda: (True, False), _can_broadcast=lambda: False,
                getSteppedIndexDataKey=lambda: "stepped", getCurveData=lambda *_: [],
                action_data=action, action_mode=VjoyAction.VJoyAxis, input_type=InputType.JoystickAxis,
                usage_data=Mock(), verbose=False, range_low=-1, range_high=1, vjoy_id=1, vjoy_input_id=1,
            )

            VJoyRemapFunctor.profile_start(functor)
            startup.return_value.setStartValue.assert_called_with(1, 1, 0.0)

            self.assertTrue(plugin.setAxisInputValue("Head yaw", -0.5))
            axis.curve_data = SimpleNamespace(curve_value=lambda value: value / 2)
            VJoyRemapFunctor.profile_start(functor)
            startup.return_value.setStartValue.assert_called_with(1, 1, -0.25)
            self.assertEqual(VjoyRemap.get_raw_axis_value(action), -0.25)
            for guid in (axis.device_guid, plugin.input_device.device_guid):
                self.assertEqual(joystick_handling.get_axis(guid, axis.input_id), -0.5)
                self.assertEqual(joystick_handling.get_curved_axis(guid, axis.input_id), -0.25)

            plugin._stop_runtime()
            shared_state.is_running = False
            self.assertEqual(VjoyRemap.get_raw_axis_value(action), 0.0)

            action.hardware_input_id = SimpleNamespace(getAxisValue=lambda: 0.75)
            self.assertEqual(VjoyRemap.get_raw_axis_value(action), 0.75)
            action.hardware_input_id = None
            self.assertIsNone(VjoyRemap.get_raw_axis_value(action))

    def test_bundled_plugins_resolve_from_the_application_and_preserve_custom_copies(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            manifest = (delivered_plugins.application_root() / delivered_plugins.MANIFEST).read_bytes()
            (root / delivered_plugins.MANIFEST).parent.mkdir()
            (root / delivered_plugins.MANIFEST).write_bytes(manifest)
            view = ModuleManagementViewWidget()
            self.addCleanup(view.deleteLater)
            with (
                patch.object(delivered_plugins, "application_root", return_value=root),
                patch.object(QtWidgets.QFileDialog, "getOpenFileName", return_value=("", "")) as picker,
            ):
                view._handle_add_module()
                picker.assert_called_once_with(view, "Path to Python plugin", str(root / "plugins"), "Python (*.py)")
                for reference in delivered_plugins.references():
                    self.assertEqual(user_plugin.resolve_plugin_path(reference), str(root / reference))
                    previous_install = root / "previous install" / reference
                    self.assertEqual(user_plugin.resolve_plugin_path(str(previous_install)), str(root / reference))
                    self.assertEqual(delivered_plugins.portable_path(str(root / reference)), reference)
                prior_reference = "plugins/screenshotplugin/ScreenSnapShot.py"
                prior_install = root / "previous install" / prior_reference
                prior_install.parent.mkdir(parents=True)
                prior_install.touch()
                for previous in (prior_reference, str(prior_install)):
                    self.assertEqual(user_plugin.resolve_plugin_path(previous), str(root / delivered_plugins.SCREENSHOT))
                    self.assertEqual(delivered_plugins.portable_path(previous), delivered_plugins.SCREENSHOT)
                legacy = root / "user plugins" / "screen snapshot" / "ScreenSnapShot.py"
                legacy.parent.mkdir(parents=True)
                legacy.write_bytes(b"# old stock\r\n")
                digest = hashlib.sha256(b"# old stock\n").hexdigest()
                with patch.object(delivered_plugins, "_SCREENSHOT_HASHES", {digest}):
                    self.assertEqual(user_plugin.resolve_plugin_path(str(legacy)), str(root / delivered_plugins.SCREENSHOT))
                    legacy.write_text("# user customization", encoding="utf-8")
                    self.assertEqual(user_plugin.resolve_plugin_path(str(legacy)), str(legacy))

    def test_plugin_sidebar_actions_keep_their_natural_width(self):
        panel = QtWidgets.QWidget()
        layout = QtWidgets.QVBoxLayout(panel)
        controller = SimpleNamespace(view=panel, _panel_widgets=[])
        pages = [SimpleNamespace(name="Status"), SimpleNamespace(name="Flight Operations")]
        opened = []
        plugin = SimpleNamespace(
            panels={},
            triggers={"Capture": object()},
            model=SimpleNamespace(rows=lambda: 1),
            web_panels=pages,
            open_web_panel=lambda item, _: opened.append(item),
        )
        ModuleManagementController._populate_plugin_module(controller, plugin, layout)
        panel.resize(860, 240)
        panel.show()
        self.addCleanup(panel.close)
        self.app.processEvents()

        buttons = panel.findChildren(QDataPushButton)
        (web_group,) = panel.findChildren(QRoundedGroupBox)
        self.assertEqual(web_group.title(), "Web Panels")
        web_buttons = web_group.findChildren(QDataPushButton)
        self.assertEqual([button.text() for button in web_buttons], ["Open Status", "Open Flight Operations"])
        self.assertEqual(web_buttons[0].size(), web_buttons[1].size())
        self.assertLess(web_group.width(), panel.width())
        actions = [button for button in buttons if button not in web_buttons]
        self.assertEqual([button.text() for button in actions], ["Configure Triggers", "Map Plugin Inputs", "Module Conditions"])
        for button in actions:
            self.assertLessEqual(button.width(), button.sizeHint().width())
        web_buttons[-1].click()
        self.assertEqual(opened, [pages[-1]])

    def test_web_panel_button_stays_live_while_plugin_editing_is_locked(self):
        view = ModuleManagementViewWidget()
        self.addCleanup(view.deleteLater)
        page = SimpleNamespace(name="Status", mounted_prefix="/status/", widget=None)
        plugin = SimpleNamespace(
            panels={},
            triggers={"Capture": object()},
            model=SimpleNamespace(rows=lambda: 1),
            web_panels=[page],
            _mount_web_panels=lambda *, on_demand: QtCore.QUrl("http://127.0.0.1:8080/"),
        )
        plugin.open_web_panel = lambda page, parent: AbstractPluginModule.open_web_panel(plugin, page, parent)
        controller = SimpleNamespace(view=view, _panel_widgets=[])
        ModuleManagementController._populate_plugin_module(
            controller, plugin, view.right_panel_widget.layout(), web_layout=view.web_panel_layout,
        )

        browser = view.web_panel_layout.itemAt(0).widget().findChild(QDataPushButton)
        trigger_button = view.right_panel_widget.findChild(QDataPushButton)
        with (
            patch.object(shared_state, "is_running", True),
            patch.object(QtGui.QDesktopServices, "openUrl") as open_url,
        ):
            view.set_profile_running(True)
            self.assertTrue(browser.isEnabled())
            self.assertFalse(trigger_button.isEnabled())
            self.assertFalse(view.add_widget.isEnabled())
            browser.click()
            open_url.assert_called_once_with(QtCore.QUrl("http://127.0.0.1:8080/status/"))
        view.set_profile_running(False)
        self.assertTrue(trigger_button.isEnabled())
        self.assertTrue(view.add_widget.isEnabled())

    def test_class_plugin_modes_apply_to_inputs_and_triggers_after_reload(self):
        triggered = []

        class ModePlugin(AbstractPluginModule):
            name = "Mode test"

            def __init__(self, profile, *, instance_id=None):
                super().__init__(profile, instance_id=instance_id)
                self.registerInputItem("Global")
                self.registerInputItem("Scoped button", mode="Flight")
                self.registerInputItem("Scoped axis", mode="Flight", input_type=InputType.JoystickAxis)
                self.registerTrigger("Scoped trigger", callback=self._trigger)

            def _trigger(self, name):
                triggered.append(name)
                return True

        with (
            patch.object(joystick_handling, "_joystick_initialized", True),
            patch.object(shared_state, "current_profile", None),
            patch.object(shared_state, "runtime_mode", None),
            patch.object(shared_state, "is_running", True),
            patch.dict(config.Configuration()._startup_options, {"osc_enabled": True}),
        ):
            joystick_handling.registerSpecialDevices()
            profile = base_profile.Profile()
            profile.build_inheritance_tree()
            profile.add_mode("Flight", emit=False)
            profile.add_mode("Landing", parent_name="Flight", emit=False)
            profile.add_mode("Garage", emit=False)
            original = ModePlugin(profile)
            binding = event_handler.Event(
                event_type=InputType.Keyboard, device_guid=dinput.GUID_Keyboard,
                identifier=keyboard.key_from_name("f8").index_tuple(), is_pressed=True,
            )
            trigger = original.triggers["Scoped trigger"]
            trigger.bind(binding)
            trigger.mode = "Flight"
            saved = original.to_xml()
            original.detach()
            plugin = ModePlugin(profile, instance_id=original.id)
            plugin.from_xml(saved)
            self.assertEqual([item.profile_mode for item in plugin.model], [shared_state.master_mode, "Flight", "Flight"])
            trigger = plugin.triggers["Scoped trigger"]
            self.assertEqual(trigger.mode, "Flight")

            shared_state.current_profile = profile
            handler = event_handler.EventHandler()
            handler.reset()
            self.addCleanup(handler.clear)
            plugin.register_runtime(handler)
            for mode, eligible in (("Flight", True), ("Landing", True), ("Garage", False)):
                with self.subTest(mode=mode):
                    handler.runtime_mode = mode
                    self.assertTrue(plugin.triggerInputItem("Global"))
                    self.assertEqual(plugin.triggerInputItem("Scoped button"), eligible)
                    self.assertEqual(plugin.setAxisInputValue("Scoped axis", 0.5), eligible)
                    triggered.clear()
                    handler.execute_event(binding)
                    self.assertEqual(triggered, ["Scoped trigger"] if eligible else [])
                    triggered.clear()
                    handler.dispatch_plugin_osc(trigger.osc_address, (1,))
                    handler.dispatch_plugin_osc(trigger.osc_address, (0,))
                    self.assertEqual(triggered, ["Scoped trigger"] if eligible else [])

    def test_plugin_input_handlers_observe_only_emitted_events(self):
        with (
            patch.object(joystick_handling, "_joystick_initialized", True),
            patch.object(shared_state, "current_profile", None),
            patch.object(shared_state, "is_running", True),
        ):
            joystick_handling.registerSpecialDevices()
            profile = shared_state.current_profile = base_profile.Profile()
            profile.build_inheritance_tree()
            plugin = AbstractPluginModule(profile)
            seen = []
            plugin.registerInputHandler(lambda item, event: seen.append((item, event.value)))
            button = plugin.registerInputItem("Display name", input_key="button")
            axis = plugin.registerInputItem("Axis", input_type=InputType.JoystickAxis)
            plugin.registerInputItem("Cancelled", callback=lambda name: False)
            scoped = Mock()
            unsubscribe = plugin.registerInputHandler(scoped, input_key="button")
            self.assertFalse(plugin.triggerInputItem("Cancelled"))
            self.assertTrue(plugin.triggerInputItem("button"))
            self.assertTrue(plugin.setAxisInputValue("Axis", 0.25))
            self.assertEqual(seen, [(button, True), (button, False), (axis, 0.25)])
            self.assertEqual(scoped.call_count, 2)
            unsubscribe()
            unsubscribe()
            plugin.setButtonInputState("button", True)
            plugin.setButtonInputState("button", False)
            self.assertEqual(seen[-2:], [(button, True), (button, False)])
            self.assertEqual(scoped.call_count, 2)
            shared_state.is_running = False
            plugin.setAxisInputValue("Axis", 0.5)
            self.assertEqual(len(seen), 5)
            plugin.detach()
            self.assertFalse(plugin._input_handlers)

    def test_plugins_can_register_publish_and_release_telemetry_points(self):
        from gremlin.telemetry import TelemetryArgument, TelemetryCommand, TelemetryHub

        module_name = "plugin-telemetry-test"
        address = f"/{module_name}/airspeed"
        reading = TelemetryCommand(
            "airspeed", "Airspeed", (TelemetryArgument("Speed", "number", "kt"),),
        )
        status = TelemetryCommand(
            "status", "Status", (TelemetryArgument("State", "text"),),
        )

        class TelemetryPlugin(AbstractPluginModule):
            name = "Flight monitor"

            def register_telemetry(self):
                self.changes = []
                self.source = self.registerTelemetrySource(
                    module_name, commands=(reading, status), module_name=self.name,
                    on_change=lambda *change: self.changes.append(change),
                )

        with (
            patch.object(joystick_handling, "_joystick_initialized", True),
            patch.object(shared_state, "current_profile", None),
        ):
            joystick_handling.registerSpecialDevices()
            profile = shared_state.current_profile = base_profile.Profile()
            profile.build_inheritance_tree()
            entry = base_profile.Plugin(profile)
            instance = base_profile.PluginInstance(entry)
            plugin = instance.load_plugin_module(TelemetryPlugin)
            self.addCleanup(instance.unload_plugin_module)
            other_instance = base_profile.PluginInstance(entry)
            other = other_instance.load_plugin_module(TelemetryPlugin)
            self.addCleanup(other_instance.unload_plugin_module)

            hub = TelemetryHub()
            self.assertEqual(hub.command(address), reading)
            self.assertEqual(hub.modules()[module_name], "Flight monitor")
            extra = Mock()
            unsubscribe = plugin.registerTelemetryHandler(module_name, extra)
            plugin.source.publish_frame({"airspeed": (125,), "status": ("flying",)})
            plugin.source.send_message(address, 125)
            self.assertEqual(plugin.changes, [(reading, None, (125,)), (status, None, ("flying",))])
            self.assertEqual(other.changes, plugin.changes)
            self.assertEqual(extra.call_count, 2)
            unsubscribe()
            self.assertEqual(hub.latest(address), (125,))
            self.assertEqual(hub.latest(f"/{module_name}/status"), ("flying",))

            with self.assertRaisesRegex(ValueError, "Undeclared"):
                plugin.source.send_message(f"/{module_name}/unknown", 1)
            with self.assertRaisesRegex(ValueError, "Conflicting"):
                AbstractPluginModule(profile).registerTelemetrySource(module_name, commands=(status,))
            self.assertEqual(hub.command(address), reading)

            plugin.source.publish_frame({"airspeed": (130,)})
            self.assertIsNone(hub.latest(f"/{module_name}/status"))
            self.assertEqual(plugin.changes[-2:], [(status, ("flying",), None), (reading, (125,), (130,))])
            self.assertEqual(extra.call_count, 2)
            other_instance.unload_plugin_module()
            self.assertEqual(hub.latest(address), (130,))
            plugin.source.clear()
            self.assertEqual(plugin.changes[-1], (reading, (130,), None))
            self.assertEqual(other.changes, plugin.changes[:-1])
            plugin.source.send_message(address, 135)
            self.assertEqual(plugin.changes[-1], (reading, None, (135,)))
            event_handler.EventListener().profile_unloaded.emit()
            self.assertNotIn(module_name, hub.modules())
            self.assertIsNone(hub.command(address))
            self.assertIsNone(hub.latest(address))
            plugin.source.send_message(address, 140)
            self.assertIsNone(hub.latest(address))

    def test_hub_change_handlers_receive_ordered_values_and_isolate_errors(self):
        from gremlin.telemetry import PluginTelemetrySource, TelemetryArgument, TelemetryCommand, TelemetryHub

        module = "plugin-handler-test"
        address = f"/{module}/position"
        point = TelemetryCommand("position", "Position", (TelemetryArgument("X", "number"), TelemetryArgument("Y", "number")))
        hub = TelemetryHub()
        source = PluginTelemetrySource(module, commands=(point,))
        self.addCleanup(source.close)
        stop = hub.register_change_handler(module, Mock(side_effect=RuntimeError("failed handler")))
        self.addCleanup(stop)
        changes = []
        unsubscribe = hub.register_change_handler(module, lambda *args: changes.append((*args, hub.latest(address))))
        self.addCleanup(unsubscribe)
        with self.assertLogs("system", level="ERROR"):
            source.send_message(address, 1, 2)
        stop()
        source.publish_frame({"position": (1, 3)}, complete=False)
        with patch("gremlin.telemetry.monotonic", return_value=monotonic() + 10):
            source.send_message(address, 1, 3)
        with patch.object(TelemetryHub, "_disabled", frozenset({address})):
            source.channel._discard({address})
            source.send_message(address, 2, 3)
        unsubscribe()
        source.send_message(address, 4, 5)
        self.assertEqual(changes, [
            (point, None, (1, 2), (1, 2)),
            (point, (1, 2), (1, 3), (1, 3)),
            (point, None, (1, 3), (1, 3)),
            (point, (1, 3), None, None),
        ])

    def test_screenshot_reveal_opens_the_selected_folder(self):
        with (
            tempfile.TemporaryDirectory() as directory,
            patch.object(config.Configuration(), "data_path", return_value=directory),
            patch.dict("sys.modules"),
            patch("gremlin.util.os.startfile") as open_path,
        ):
            module = user_plugin.load_module("gex_screenshot_panel_test", SCREENSHOT_PLUGIN)
            default_folder = Path(directory) / "screenshots"
            self.assertFalse(default_folder.exists())
            panel = module.ScreenshotPanel()
            self.assertEqual(Path(panel.save_path), default_folder)
            self.assertEqual(panel.path_widget.text(), "")
            self.assertTrue(default_folder.is_dir())
            folder = Path(directory) / "New screenshots"
            panel.path_widget.setText(str(folder))
            reveal = next(button for button in panel.findChildren(QtWidgets.QPushButton) if button.text() == "Reveal")
            reveal.click()

            self.assertTrue(folder.is_dir())
            open_path.assert_called_once_with(str(folder))
            self.assertEqual(panel.to_xml().get("save-path"), str(folder))

            default_folder.rmdir()
            panel.path_widget.setText("")
            reveal.click()
            self.assertTrue(default_folder.is_dir())
            open_path.assert_called_with(str(default_folder))

            panel.path_widget.setText("  ")
            self.assertEqual(Path(panel.save_path), default_folder)
            settings = panel.to_xml()
            self.assertIsNone(settings.get("save-path"))
            panel.path_widget.setText(str(folder))
            panel.from_xml(settings)
            self.assertEqual(panel.path_widget.text(), "")
            self.assertEqual(Path(panel.save_path), default_folder)
            reveal.click()
            open_path.assert_called_with(str(default_folder))

    def test_screenshot_plugin_restores_its_configuration_and_runs_the_mapped_action(self):
        filename = SCREENSHOT_PLUGIN
        device_state = {
            name: getattr(joystick_handling, name)
            for name in (
                "_all_devices_map",
                "_special_devices_map",
                "_special_devices",
                "_config_devices_map",
                "_config_devices",
            )
        }
        with (
            patch.multiple(joystick_handling, _joystick_initialized=True, **device_state),
            patch.object(shared_state, "current_profile", None),
            tempfile.TemporaryDirectory() as folder,
            patch.object(config.Configuration(), "data_path", return_value=folder),
        ):
            joystick_handling.registerSpecialDevices()
            profile = base_profile.Profile()
            shared_state.current_profile = profile
            profile.build_inheritance_tree()
            controller = ModuleManagementController(profile)
            controller.new_module(str(filename))
            plugin = profile.plugins[0]
            module = plugin.instances[0].plugin_module
            self.assertIsNotNone(module)
            controller.view._set_configuration_visible(True)
            controller._select_module(plugin, controller.view.module_list.widget_list[0])
            self.assertIsNotNone(controller._configured_instance)
            self.assertTrue(module.panels["Settings"].isVisibleTo(controller.view))
            conditions_button = next(
                button for button in controller.view.findChildren(QDataPushButton) if button.text() == "Module Conditions"
            )
            opened_dialogs = []
            with patch.object(PluginModuleConditionsDialog, "exec", lambda dialog: opened_dialogs.append(dialog)):
                conditions_button.click()
            (conditions_dialog,) = opened_dialogs
            try:
                (card,) = conditions_dialog.findChildren(QRoundedGroupBox)
                self.assertEqual(
                    [label.text() for label in card.findChildren(QtWidgets.QLabel)],
                    ["Screenshot enabled", "This Screenshot plugin instance is loaded in the profile."],
                )
            finally:
                conditions_dialog.reject()
            triggers = PluginTriggerDialog(module)
            self.assertEqual([triggers.device_widget.itemText(i) for i in range(3)], ["Keyboard", "OSC", "MIDI"])
            self.assertEqual(module.triggers["Take screenshot"].osc_address, "/plugin/screensnapshot/take-screenshot")
            triggers.reject()
            osc_bindings = PluginOscBindingsDialog(profile)
            fields = osc_bindings.findChildren(PluginOscAddressEdit)
            self.assertEqual(
                [field.text() for field in fields],
                [
                    "/plugin/screensnapshot/take-screenshot",
                    "/plugin/screensnapshot/reveal-screenshot-folder",
                ],
            )
            fields[1].setText(" /Custom/Open-Screenshots ")
            fields[1].editingFinished.emit()
            self.assertEqual(fields[1].text(), "/custom/open-screenshots")
            with patch("gremlin.ui.user_plugin_management.MessageBoxWarning") as warning:
                fields[0].setText(" /CUSTOM/Open-Screenshots ")
                fields[0].editingFinished.emit()
                warning.assert_called_once()
            self.assertEqual(fields[0].text(), "/plugin/screensnapshot/take-screenshot")
            osc_bindings.findChild(QtWidgets.QDialogButtonBox).button(QtWidgets.QDialogButtonBox.StandardButton.Cancel).click()
            reveal_trigger = module.triggers["Reveal screenshot folder"]
            self.assertEqual(reveal_trigger.osc_address, "/plugin/screensnapshot/reveal-screenshot-folder")

            osc_bindings = PluginOscBindingsDialog(profile)
            fields = osc_bindings.findChildren(PluginOscAddressEdit)
            fields[1].setText(" /Custom/Open-Screenshots ")
            osc_bindings.findChild(QtWidgets.QDialogButtonBox).button(QtWidgets.QDialogButtonBox.StandardButton.Ok).click()
            self.assertEqual(reveal_trigger.osc_address, "/custom/open-screenshots")

            accepted = []
            mapper = SimpleNamespace(
                _command="/CUSTOM/OPEN-SCREENSHOTS", _valid=True, is_telemetry=False,
                _update_message=lambda: None, _validate=lambda: None, accept=lambda: accepted.append(True),
            )
            with patch("gremlin.ui.user_plugin_management.MessageBoxWarning") as warning:
                OscInputConfigDialog._ok_button_cb(mapper)
                warning.assert_called_once()
                self.assertEqual(accepted, [])
                mapper._command = "/available-command"
                OscInputConfigDialog._ok_button_cb(mapper)
                self.assertEqual(accepted, [True])

            started_item, item = module.model
            self.assertEqual(
                [entry.short_display_name for entry in module.model],
                ["Screenshot started", "Screenshot saved"],
            )
            self.assertTrue(all(entry.input_type == InputType.JoystickButton for entry in module.model))
            mapping = PluginMappingDialog(module)
            self.assertEqual(list(mapping.model), [started_item, item])
            with patch.object(shared_state, "ui", SimpleNamespace()):
                tab = PluginDeviceTab(module)
                device = module.input_device
                tab.tabData = TabData(0, TabDeviceType.PluginDevice, device)
                tab.ensureLoaded()
                self.assertEqual(list(tab.inputItemListModel), list(mapping.model))
                tab._cleanup_ui()
                tab.deleteLater()
            self.assertIsNotNone(mapping.view.getSelectedWidget())
            search = next(widget for widget in mapping.findChildren(QtWidgets.QLineEdit) if widget.placeholderText() == "Filter inputs")
            search.setText("no matching plugin input")
            self.assertEqual(mapping.model.count(), 0)
            search.clear()
            self.assertEqual(mapping.model.count(), 2)
            self.assertIsNotNone(mapping.view.getSelectedWidget())
            mapping.reject()
            controller._clear_instance_pane()

            container = BasicContainer(item)
            container.add_action(NoOpAction(container))
            item.containers.add(container)
            key = event_handler.Event(
                event_type=InputType.Keyboard,
                device_guid=dinput.GUID_Keyboard,
                identifier=keyboard.key_from_name("rightcontrol").index_tuple(),
                is_pressed=True,
            )
            reveal_key = event_handler.Event(
                event_type=InputType.Keyboard,
                device_guid=dinput.GUID_Keyboard,
                identifier=(59, False),
                is_pressed=True,
            )
            module.triggers["Reveal screenshot folder"].bind(reveal_key)
            trigger = module.triggers["Take screenshot"]
            trigger.bind(key)
            profile.add_mode("Capture test", emit=False)
            for result in (QtWidgets.QDialogButtonBox.StandardButton.Cancel, QtWidgets.QDialogButtonBox.StandardButton.Ok):
                with patch.dict(config.Configuration()._startup_options, {"osc_enabled": True}):
                    settings = PluginTriggerDialog(module)
                settings.mode.setCurrentIndex(settings.mode.findData("Capture test"))
                settings.osc_address.setText("/custom/capture")
                settings.triggers.setCurrentRow(1)
                settings.clear_widget.click()
                self.assertIsNone(trigger.mode)
                self.assertEqual(trigger.osc_address, "/plugin/screensnapshot/take-screenshot")
                self.assertEqual(reveal_trigger.binding.callbackKey, reveal_key.callbackKey)
                settings.findChild(QtWidgets.QDialogButtonBox).button(result).click()
                if result == QtWidgets.QDialogButtonBox.StandardButton.Cancel:
                    self.assertIsNone(trigger.mode)
                    self.assertEqual(trigger.osc_address, "/plugin/screensnapshot/take-screenshot")
                    self.assertEqual(reveal_trigger.binding.callbackKey, reveal_key.callbackKey)

            self.assertEqual(trigger.mode, "Capture test")
            self.assertEqual(trigger.osc_address, "/custom/capture")
            self.assertIsNone(reveal_trigger.binding)
            reveal_trigger.bind(reveal_key)
            self.assertTrue(profile.rename_mode("Capture test", "Capture renamed"))
            self.assertEqual(trigger.mode, "Capture renamed")
            trigger.mode = None
            module.panels["Settings"].path_widget.setText(folder)

            restored_profile = base_profile.Profile()
            shared_state.current_profile = restored_profile
            restored_profile.build_inheritance_tree()
            restored_profile.from_xml(profile.to_xml(), fname_is_xml=True)
            restored = restored_profile.plugins[0].instances[0].load_plugin_module(type(module))
            started, output = restored.model
            self.assertEqual(started.input_id, started_item.input_id)
            self.assertEqual(output.input_id, item.input_id)
            self.assertEqual(output.containers[0].action_sets[0][0].tag, "noop")
            self.assertEqual(restored.panels["Settings"].save_path, folder)
            self.assertEqual(restored.triggers["Take screenshot"].binding.callbackKey, key.callbackKey)
            self.assertEqual(restored.triggers["Reveal screenshot folder"].binding.callbackKey, reveal_key.callbackKey)
            self.assertEqual(restored.triggers["Reveal screenshot folder"].osc_address, "/custom/open-screenshots")
            graph = execution_graph.ExecutionContext()
            graph.reset(force_rebuild=True)
            self.assertFalse(graph.getLastBuildError())
            self.assertIsNotNone(graph.getInputItemNode(output))

            handler = event_handler.EventHandler()
            handler.reset()
            output_event = event_handler.Event(
                event_type=output.input_type,
                device_guid=output.device_guid,
                identifier=output.input_id,
            )
            (callback,) = output.containers[0].generate_callbacks()
            osc_only_calls = []
            osc_only = restored.registerTrigger("OSC only", callback=osc_only_calls.append)
            self.assertIsNone(osc_only.binding)
            with patch.dict(config.Configuration()._startup_options, {"osc_enabled": False}):
                restored.register_runtime(handler)
                self.assertEqual(handler._plugin_osc_triggers, {})
            handler.clear()
            handler.registerInputItem(output.profile_mode, output)
            handler.addCallback(
                output.device_guid,
                output.profile_mode,
                output_event,
                callback.callback,
                extra_data={"input_item": output},
            )
            restored.register_runtime(handler)

            image = QtGui.QImage(20, 20, QtGui.QImage.Format.Format_RGB32)
            image.fill(QtCore.Qt.GlobalColor.blue)
            executed = []
            emitted = []

            def collect_pulse(event):
                if event.identifier in (started.input_id, output.input_id):
                    emitted.append((event.identifier, event.is_pressed))

            loop = QtCore.QEventLoop()
            timer = QtCore.QTimer(singleShot=True, interval=5000)
            timer.timeout.connect(loop.quit)

            def record(functor, event, value, extra_data=None):
                executed.append((event.is_pressed, list(Path(folder).glob("*.png"))))
                loop.quit()
                return True

            listener = event_handler.EventListener()
            listener.virtual_event.connect(collect_pulse)
            listener.virtual_event.connect(handler.execute_event)
            try:
                with (
                    patch.dict(
                        type(restored)._capture.__globals__,
                        foreground_window=lambda: 321,
                        grab_foreground_window=lambda hwnd: image if hwnd == 321 else None,
                    ),
                    patch.object(NoOpActionFunctor, "process_event", record),
                    patch.object(shared_state, "is_running", True),
                    patch("gremlin.util.os.startfile") as open_path,
                ):
                    handler.execute_event(reveal_key)
                    open_path.assert_called_once_with(folder)
                    receive = InputOscClient()._handle_osc_message_received
                    receive(osc_only.osc_address, (1,))
                    receive(osc_only.osc_address, (0,))
                    self.assertEqual(osc_only_calls, ["OSC only"])
                    receive("/plugin/screensnapshot/reveal-screenshot-folder", (1,))
                    receive("/custom/open-screenshots", (0,))
                    receive("/custom/open-screenshots", (2,))
                    open_path.assert_called_once_with(folder)
                    receive("/custom/open-screenshots", (1,))
                    receive("/custom/open-screenshots", (1,))
                    self.assertEqual(open_path.call_count, 2)
                    receive("/custom/open-screenshots", (0,))
                    receive("/custom/open-screenshots", (1,))
                    self.assertEqual(open_path.call_count, 3)
                    handler.execute_event(key)
                    timer.start()
                    loop.exec()
            finally:
                timer.stop()
                listener.virtual_event.disconnect(handler.execute_event)
                listener.virtual_event.disconnect(collect_pulse)
                handler.clear()
            self.assertEqual(emitted, [
                (started.input_id, True), (started.input_id, False),
                (output.input_id, True), (output.input_id, False),
            ])
            self.assertEqual([pressed for pressed, _ in executed], [True, False])
            paths, released_paths = (paths for _, paths in executed)
            self.assertEqual(paths, released_paths)
            self.assertEqual(len(paths), 1)
            self.assertEqual(QtGui.QImage(str(paths[0])).size(), image.size())

    def test_plugin_keyboard_picker_prefills_listens_and_runs_chords(self):
        from lxml import etree

        called = []
        trigger = PluginTrigger("Take screenshot", None, None, called.append)
        unbound = PluginTrigger("Other trigger", None, None, called.append)
        plugin = SimpleNamespace(
            name="Keyboard test",
            triggers={item.name: item for item in (trigger, unbound)},
            profile=SimpleNamespace(mode_list=list),
        )
        ctrl = keyboard.key_from_name("leftcontrol")
        key = keyboard.key_from_name("f8")
        keys = {ctrl.index_tuple(), key.index_tuple()}
        with patch.object(joystick_handling, "getValidJoystickDevicesMap", return_value={}):
            dialog = PluginTriggerDialog(plugin)
        self.addCleanup(lambda: dialog.close() if Shiboken.isValid(dialog) else None)
        dialog.show()
        picker = dialog.keyboard_input_widget
        self.assertFalse(picker.listen_button.isVisible())
        self.assertTrue(picker.select_button.isVisible())
        self.assertTrue(dialog.listen_button.isVisible())
        self.assertEqual(dialog.listen_button.text(), "Listen")
        self.assertTrue(dialog.binding.isVisible())
        self.assertEqual(dialog.binding.text(), "Unbound")
        self.assertFalse(dialog.binding_keys.isVisible())

        picker.select_button.click()
        virtual = picker._picker
        virtual.listen_widget.listen_button.click()
        listener = virtual.listen_widget._listener
        self.assertIsNotNone(listener)
        for member in (ctrl, key):
            listener._kb_event_ui(
                event_handler.Event(
                    event_type=InputType.Keyboard,
                    device_guid=dinput.GUID_Keyboard,
                    identifier=member.index_tuple(),
                    virtual_code=member.virtual_code,
                    is_pressed=True,
                )
            )
        QtTest.QTest.mouseClick(listener.ok_widget, QtCore.Qt.MouseButton.LeftButton)
        self.assertEqual({member.index_tuple() for member in virtual._get_keyboard_state()}, keys)
        virtual.ok_widget.click()
        self.assertEqual({member.index_tuple() for member in dialog.trigger.keyboard_keys()}, keys)
        self.assertEqual(trigger.keyboard_keys(), [])
        self.assertTrue(dialog.binding_keys.isVisible())
        self.assertFalse(dialog.binding.isVisible())

        def keycap_labels():
            layout = dialog.binding_keys.layout
            return [layout.itemAt(index).widget().text() for index in range(layout.count())]

        chord_labels = [keyboard.KeyMap.get_name(member) for member in keyboard.sort_keys([ctrl, key])]
        self.assertEqual(keycap_labels(), chord_labels)
        dialog.triggers.setCurrentRow(1)
        self.assertFalse(dialog.binding_keys.isVisible())
        self.assertEqual(dialog.binding.text(), "Unbound")
        dialog.triggers.setCurrentRow(0)
        self.assertEqual(keycap_labels(), chord_labels)

        picker.select_button.click()
        virtual = picker._picker
        self.assertIsNotNone(virtual)
        self.assertEqual({member.index_tuple() for member in virtual._get_keyboard_state()}, keys)
        virtual.cancel_widget.click()
        self.assertEqual({member.index_tuple() for member in dialog.trigger.keyboard_keys()}, keys)

        picker.select_button.click()
        virtual = picker._picker
        virtual._set_keyboard_state([key])
        virtual.ok_widget.click()
        self.assertEqual([member.index_tuple() for member in dialog.trigger.keyboard_keys()], [key.index_tuple()])
        self.assertEqual(keycap_labels(), [keyboard.KeyMap.get_name(key)])
        dialog.clear_widget.click()
        self.assertFalse(dialog.binding_keys.isVisible())
        self.assertEqual(dialog.binding.text(), "Unbound")

        dialog._key_selected([ctrl, key])
        dialog.findChild(QtWidgets.QDialogButtonBox).button(QtWidgets.QDialogButtonBox.StandardButton.Ok).click()
        root = etree.Element("triggers")
        trigger.to_xml(root)
        trigger.from_xml(root[0])
        self.assertEqual({member.index_tuple() for member in trigger.keyboard_keys()}, keys)

        handler = event_handler.EventHandler()
        handler.reset()
        self.addCleanup(handler.clear)
        handler.add_plugin_trigger(trigger.binding, trigger.execute)

        def press(member, held=(), pressed=True):
            handler.execute_event(
                event_handler.Event(
                    event_type=InputType.Keyboard,
                    device_guid=dinput.GUID_Keyboard,
                    identifier=member.index_tuple(),
                    virtual_code=member.virtual_code,
                    is_pressed=pressed,
                    data={item.index_tuple(): True for item in held},
                )
            )

        press(key)
        press(ctrl, held=[key], pressed=False)
        self.assertEqual(called, [])
        press(key, held=[ctrl])
        press(ctrl, held=[key])
        self.assertEqual(called, [trigger.name, trigger.name])

    def test_plugin_listen_chooses_the_detected_joystick_gamepad_osc_or_midi_device(self):
        from gremlin.util import get_guid

        targets = {
            shared_state.osc_tab_guid: (InputType.OpenSoundControl, "/test/capture"),
            shared_state.midi_tab_guid: (InputType.Midi, "test-port:note:60"),
        }
        devices = {}
        for guid, (kind, message_key) in targets.items():
            identifier = SimpleNamespace(message_key=message_key, display_name=message_key)
            item = SimpleNamespace(is_axis=False, is_telemetry=False, input_id=identifier, message=message_key, display_name=message_key)
            devices[guid] = SimpleNamespace(modes={"Default": SimpleNamespace(config={kind: {0: item}})})
        other_command = "/test/other-mode"
        devices[shared_state.osc_tab_guid].modes["Other mode"] = SimpleNamespace(config={
            InputType.OpenSoundControl: {0: SimpleNamespace(is_axis=True, is_telemetry=False, message=other_command)},
        })
        joystick_guid = get_guid()
        joystick = SimpleNamespace(
            name="Test joystick",
            connected=True,
            disabled=False,
            button_count=3,
            device_type=DeviceType.Joystick,
            device_guid=joystick_guid,
            get_button_input_ids=lambda: [1, 2, 3],
            get_button_name=lambda index: f"Button {index}",
        )
        gamepad = SimpleNamespace(
            **{
                **vars(joystick),
                "name": "Test virtual gamepad",
                "device_guid": get_guid(),
                "device_type": DeviceType.Maestro,
                "is_gamepad": True,
                "is_virtual": True,
            }
        )
        controllers = {device.device_guid: device for device in (joystick, gamepad)}
        trigger = PluginTrigger("Capture", None, None, lambda _: None)
        plugin = SimpleNamespace(
            name="Capture test",
            triggers={trigger.name: trigger},
            profile=SimpleNamespace(
                mode_list=list,
                getDeviceNode=devices.get,
                plugins=[],
                settings=SimpleNamespace(getVirtualAsInput=lambda device: device is gamepad),
            ),
        )

        with (
            patch.object(joystick_handling, "getValidJoystickDevicesMap", return_value=controllers),
            patch.object(joystick_handling, "getDevice", side_effect=controllers.get),
        ):
            dialog = PluginTriggerDialog(plugin)
            dialog.show()
            self.addCleanup(lambda: dialog.close() if Shiboken.isValid(dialog) else None)
            draft = dialog.trigger
            listener = event_handler.EventListener()

            def emit(signal, kind, guid, identifier, pressed=True, axis=False):
                event = event_handler.Event(
                    event_type=kind,
                    device_guid=guid,
                    identifier=identifier,
                    is_pressed=pressed,
                    is_axis=axis,
                )
                if kind in (InputType.OpenSoundControl, InputType.Midi):
                    worker = Thread(target=signal.emit, args=(event,))
                    worker.start()
                    worker.join()
                else:
                    signal.emit(event)
                self.app.processEvents()

            self.assertIsNone(dialog.device_widget.currentData())
            dialog.listen_button.click()
            emit(listener.joystick_event_ui, InputType.JoystickButton, joystick_guid, 1, pressed=False)
            emit(listener.joystick_event_ui, InputType.JoystickAxis, joystick_guid, 1, axis=True)
            emit(listener.osc_event, InputType.OpenSoundControl, shared_state.osc_tab_guid, "/unknown")
            self.assertIsNone(draft.binding)
            self.assertTrue(dialog._listening)
            emit(listener.joystick_event_ui, InputType.JoystickButton, joystick_guid, 3)
            self.assertEqual(dialog.device_widget.currentData(), joystick_guid)
            self.assertEqual(dialog.inputs.currentIndex(), 2)
            self.assertEqual(draft.binding.identifier, 3)
            self.assertFalse(dialog._listening)

            dialog.listen_button.click()
            emit(listener.joystick_event_ui, InputType.JoystickButton, gamepad.device_guid, 2)
            self.assertEqual(dialog.device_widget.currentData(), gamepad.device_guid)
            self.assertEqual(draft.binding.identifier, 2)
            self.assertFalse(dialog._listening)

            for signal, guid in (
                (listener.osc_event, shared_state.osc_tab_guid),
                (listener.midi_event, shared_state.midi_tab_guid),
            ):
                with self.subTest(guid=guid):
                    kind, message_key = targets[guid]
                    dialog.listen_button.click()
                    emit(signal, kind, guid, SimpleNamespace(message_key=message_key))
                    self.assertEqual(dialog.device_widget.currentData(), guid)
                    self.assertEqual(draft.binding.identifier, message_key)
                    self.assertEqual(draft.label, message_key)
                    self.assertFalse(dialog._listening)

            dialog.listen_button.click()
            QtTest.QTest.keyClick(dialog, QtCore.Qt.Key.Key_Escape)
            emit(listener.joystick_event_ui, InputType.JoystickButton, joystick_guid, 2)
            self.assertEqual(draft.binding.event_type, InputType.Midi)
            self.assertFalse(dialog._listening)
            self.assertTrue(dialog.isVisible())

            osc_type, command = targets[shared_state.osc_tab_guid]
            other_trigger = PluginTrigger("Other trigger", None, None, lambda _: None)
            other_trigger.mode = "Other mode"
            other_trigger.bind(event_handler.Event(
                event_type=osc_type, device_guid=shared_state.osc_tab_guid, identifier=command,
            ))
            other_module = SimpleNamespace(triggers={other_trigger.name: other_trigger})
            plugin.profile.plugins.append(SimpleNamespace(instances=[SimpleNamespace(name="Other plugin", plugin_module=other_module)]))
            editor = PluginOscAddressEdit(plugin.profile, dialog)
            editor.set_trigger(trigger)
            with patch("gremlin.ui.user_plugin_management.MessageBoxWarning") as warning:
                editor.setText(other_command.upper())
                editor.editingFinished.emit()
                warning.assert_called_once()
                self.assertEqual(editor.text(), trigger.osc_address)
                self.assertEqual(trigger.osc_address, "")

                warning.reset_mock()
                dialog.device_widget.setCurrentIndex(dialog.device_widget.findData(shared_state.osc_tab_guid))
                dialog.assign_widget.click()
                warning.assert_called_once()
                self.assertEqual(draft.binding.event_type, InputType.Midi)

                warning.reset_mock()
                dialog.listen_button.click()
                emit(listener.osc_event, osc_type, shared_state.osc_tab_guid, SimpleNamespace(message_key=command))
                warning.assert_called_once()
                self.assertEqual(draft.binding.event_type, InputType.Midi)

            dialog.listen_button.click()
            dialog.findChild(QtWidgets.QDialogButtonBox).button(QtWidgets.QDialogButtonBox.StandardButton.Cancel).click()
            emit(listener.joystick_event_ui, InputType.JoystickButton, joystick_guid, 2)
            self.assertEqual(draft.binding.event_type, InputType.Midi)
            self.assertIsNone(trigger.binding)

    def test_legacy_plugin_keyboard_variable_round_trips_an_extended_key(self):
        from gremlin.types import PluginVariableType

        key = keyboard.key_from_name("rightcontrol")
        self.assertTrue(key.is_extended)
        variable = user_plugin.PhysicalInputVariable("Keyboard", "", valid_types=[InputType.Keyboard])
        values = []
        variable.value_changed.connect(values.append)
        variable._set_keyboard_key([key])
        [value] = values

        profile_variable = base_profile.PluginVariable(None)
        profile_variable.name = "Keyboard"
        profile_variable.type = PluginVariableType.PhysicalInput
        profile_variable.value = value
        restored = base_profile.PluginVariable(None)
        restored.from_xml(profile_variable.to_xml())
        self.assertEqual(restored.value["input_type"], InputType.Keyboard)
        self.assertEqual(restored.value["input_id"], key.index_tuple())

    def test_plugin_trigger_persists_and_dispatches_osc_and_midi_by_message_key(self):
        class Message:
            def __init__(self, key):
                self.message_key = key
                self.display_name = key

        from lxml import etree

        handler = event_handler.EventHandler()
        handler.reset()
        self.addCleanup(handler.clear)
        for input_type, guid, key in (
            (InputType.OpenSoundControl, shared_state.osc_tab_guid, "/test/trigger"),
            (InputType.Midi, shared_state.midi_tab_guid, "test-port:note:60"),
        ):
            with self.subTest(input_type=input_type):
                called = []
                trigger = PluginTrigger("Trigger", None, None, lambda name: called.append(name))
                trigger.bind(event_handler.Event(event_type=input_type, device_guid=guid, identifier=Message(key)))
                root = etree.Element("triggers")
                trigger.to_xml(root)
                trigger.from_xml(root[0])
                handler.add_plugin_trigger(trigger.binding, trigger.execute)
                for pressed in (False, True):
                    handler.execute_event(
                        event_handler.Event(
                            event_type=input_type,
                            device_guid=guid,
                            identifier=Message(key),
                            is_pressed=pressed,
                        )
                    )
                self.assertEqual(called, ["Trigger"])

    def test_osc_trigger_queues_same_address_pulses_from_worker(self):
        interface = OscInterface()
        samples = []
        fired = []
        handler = event_handler.EventHandler()
        handler.reset()
        self.addCleanup(handler.clear)
        handler.add_plugin_osc_trigger("/plugin-test/pulse", lambda: fired.append("pulse"))
        handler.add_plugin_osc_trigger("/plugin-test/other", lambda: fired.append("other"))
        loop = QtCore.QEventLoop()

        def receive(address, args):
            if address.startswith("/plugin-test/"):
                samples.append((address, args, monotonic()))
                InputOscClient()._handle_osc_message_received(address, args)
                if len(samples) == 6:
                    loop.quit()

        def request_pulses():
            user_plugin.send_osc_trigger(" /plugin-test/Pulse ")
            user_plugin.send_osc_trigger("/plugin-test/pulse")
            user_plugin.send_osc_trigger("/plugin-test/other", duration_ms=25)

        settings = SimpleNamespace(startup_osc_enabled=True, verbose_mode_osc=False)
        interface.osc_message.connect(receive)
        try:
            with (
                patch.object(config, "Configuration", return_value=settings),
                patch.object(shared_state, "is_running", True),
            ):
                worker = Thread(target=request_pulses)
                worker.start()
                worker.join(timeout=1)
                self.assertFalse(worker.is_alive())
                QtCore.QTimer.singleShot(2000, loop.quit)
                loop.exec()
        finally:
            interface.osc_message.disconnect(receive)

        pulse = [(args, when) for address, args, when in samples if address == "/plugin-test/pulse"]
        other = [(args, when) for address, args, when in samples if address == "/plugin-test/other"]
        self.assertEqual([args for args, _ in pulse], [(1,), (0,), (1,), (0,)])
        self.assertEqual([args for args, _ in other], [(1,), (0,)])
        self.assertTrue(all(type(args[0]) is int for args, _ in pulse + other))
        self.assertLess(other[0][1], pulse[2][1])
        self.assertEqual(fired.count("pulse"), 2)
        self.assertEqual(fired.count("other"), 1)
        for (_, start), (_, finish) in zip(pulse, pulse[1:]):
            self.assertGreaterEqual(finish - start, 0.115)

    def test_selecting_plugin_and_instance_rows_opens_their_configuration(self):
        long_name = "A configuration option with a very long display name " * 4
        profile = SimpleNamespace(
            plugins=[],
            getLastPluginSelection=lambda: None,
            setLastPluginSelection=Mock(),
            mode_list=lambda: ["Test"],
            get_mode_display_list=lambda: [(long_name, "Test")],
            get_default_mode=lambda: "Test",
        )
        for filename, names in [("configured.py", ["Default", "Alternate"]), ("plain.py", ["Default"])]:
            module = base_profile.Plugin(profile)
            module.file_name = filename
            for name in names:
                instance = base_profile.PluginInstance(module)
                instance.name = name
                module.instances.append(instance)
            profile.plugins.append(module)

        edits = []
        physical = user_plugin.PhysicalInputVariable("Input assignment", "Choose an input")
        device = SimpleNamespace(
            name=long_name,
            device_guid="test-guid",
            device_type=DeviceType.VJoy,
            vjoy_id=1,
            disabled=False,
            axis_count=0,
            button_count=1,
            hat_count=0,
        )
        settings = config.Configuration.klass.__new__(config.Configuration.klass)
        QtCore.QObject.__init__(settings)
        settings._data = {}
        settings.save = lambda: None
        with (
            tempfile.TemporaryDirectory() as directory,
            patch.object(config, "Configuration", return_value=settings),
            patch.object(shared_state, "current_profile", profile),
            patch.object(user_plugin.joystick_handling, "virtual_devices"),
            patch.object(user_plugin.joystick_handling, "select_first_valid_vjoy_input", return_value=None),
            patch.object(user_plugin.joystick_handling, "virtual_output_devices", return_value=[device]),
            patch.object(
                user_plugin,
                "get_plugin_name",
                side_effect=lambda path: {
                    "configured.py": "Named Plugin",
                    "plain.py": path,
                }[path],
            ),
        ):
            settings.data_path = lambda: directory
            definitions = (
                user_plugin.StringVariable(long_name, "A test setting", "initial"),
                physical,
                user_plugin.ModeVariable("Mode", "Choose a mode"),
                user_plugin.VirtualInputVariable("Virtual output", "Choose an output", [InputType.JoystickButton]),
                user_plugin.SelectionVariable("Choice", "Choose an option", [long_name]),
                user_plugin.ButtonVariable("Run action", "Run the test action", lambda: edits.append(True), icon="mdi.web"),
                user_plugin.IntegerVariable("Count", "Choose a count", initial_value=4),
                user_plugin.FloatVariable("Scale", "Choose a scale", initial_value=0.5),
            )
            with patch.object(user_plugin, "get_variable_definitions", side_effect={"configured.py": definitions, "plain.py": ()}.__getitem__):
                controller = ModuleManagementController(profile)
                self._check_configuration(controller, long_name, physical, edits)

    def _check_configuration(self, controller, long_name, physical, edits):
        view = controller.view
        try:
            view.resize(980, 430)
            view.move(30, 130)
            view.show()
            self.settle()
            configured, plain = view.module_list.widget_list
            first, second = controller.profile_data.plugins[0].instances
            pane = view.right_panel_widget.layout()
            first_gear = controller.instance_widget_map[first].btn_configure
            second_gear = controller.instance_widget_map[second].btn_configure
            self.assertIsInstance(configured, QSideBarContainer)
            self.assertEqual(configured.btn_select.text(), "Named Plugin")
            self.assertEqual(plain.btn_select.text(), "plain.py")
            self.assertEqual(view.configuration_title.text(), "Named Plugin")
            self.assertIs(controller._configured_instance, first)
            self.assertTrue(view.configuration_show.isHidden())
            self.assertFalse(view.configuration_close.icon().isNull())

            plain.btn_select.click()
            QtTest.QTest.mouseClick(configured.vertical_bar, QtCore.Qt.MouseButton.LeftButton)
            self.assertIs(controller._configured_instance, first)
            self.assertTrue(configured.btn_select.isChecked())
            self.assertFalse(first_gear.isEnabled())
            self.assertFalse(second_gear.isEnabled())
            self.assertEqual(view.configuration_title.text(), "Named Plugin")
            self.assertFalse(view.configuration_empty.isVisible())
            name = pane.itemAt(0).widget()
            name.findChild(QtWidgets.QLineEdit).setText("Renamed")
            self.assertEqual(controller.instance_widget_map[first].btn_select.text(), "Renamed")
            field = pane.itemAt(2).layout().itemAtPosition(1, 0).widget()
            self.assertIsInstance(field, QLineEdit)
            field.setText("first value")
            self.settle()
            self.assertEqual(view.right_scroll.horizontalScrollBar().maximum(), 0)
            action = next(button for button in view.right_panel_widget.findChildren(QtWidgets.QPushButton) if button.text() == "Run action")
            self.assertIsInstance(action, QDataPushButton)
            self.assertFalse(action.icon().isNull())
            self.assertLess(action.width(), view.right_scroll.viewport().width() / 2)
            self.assertLess(name.findChild(QtWidgets.QLineEdit).width(), view.right_scroll.viewport().width())
            action.click()
            self.assertEqual(edits, [True])
            integer = view.right_panel_widget.findChild(QDoubleClickSpinBox)
            decimal = view.right_panel_widget.findChild(QFloatSpinBox)
            integer.stepUp()
            decimal.stepDown()
            self.assertEqual(first.get_variable("Count").value, 5)
            self.assertEqual(first.get_variable("Scale").value, -0.5)

            physical.value_changed.emit({"device_id": "test-guid", "device_name": long_name, "input_type": InputType.JoystickButton, "input_id": 1})
            binding = pane.itemAt(3).layout().itemAtPosition(1, 0).widget()
            self.assertIn("…", binding.text())
            self.assertIn(long_name, binding.toolTip())

            other = controller.instance_widget_map[second].btn_select
            other.setFocus()
            QtTest.QTest.keyClick(other, QtCore.Qt.Key.Key_Space)
            self.assertIs(controller._configured_instance, second)
            pane.itemAt(2).layout().itemAtPosition(1, 0).widget().setText("second value")
            self.assertEqual(first.get_variable(long_name).value, "first value")
            self.assertEqual(second.get_variable(long_name).value, "second value")

            first_row = controller.instance_widget_map[first]
            second_row = controller.instance_widget_map[second]
            for row, instance in [(first_row, first), (second_row, second)]:
                QtTest.QTest.mouseClick(row, QtCore.Qt.MouseButton.LeftButton, pos=QtCore.QPoint(5, row.height() // 2))
                self.assertIs(controller._configured_instance, instance)

            QtTest.QTest.mouseClick(configured.btn_select, QtCore.Qt.MouseButton.LeftButton)
            self.assertIs(controller._configured_instance, second)
            self.assertTrue(configured.btn_select.isChecked())
            view.configuration_close.click()
            self.assertTrue(view.configuration_panel.isHidden())
            self.assertTrue(view.configuration_show.isVisible())
            self.assertIs(view.configuration_show.parentWidget(), view.add_widget.parentWidget())
            self.assertTrue(first_gear.isEnabled())
            self.assertTrue(second_gear.isEnabled())
            self.assertEqual(pane.count(), 0)

            dialogs = []

            def edit_popup():
                dialog = self.app.activeModalWidget()
                if dialog is None:
                    return
                try:
                    center = dialog.mapToGlobal(dialog.rect().center())
                    dialogs.append((dialog.windowTitle(), center))
                    field = next(widget for widget in dialog.findChildren(QtWidgets.QLineEdit) if widget.text() == "second value")
                    field.setText("dialog value")
                finally:
                    dialog.reject()

            QtCore.QTimer.singleShot(0, edit_popup)
            second_gear.click()
            self.assertEqual([title for title, _ in dialogs], ["Named Plugin Configuration"])
            self.assertLessEqual((dialogs[0][1] - view.mapToGlobal(view.rect().center())).manhattanLength(), 8)
            self.assertTrue(view.configuration_panel.isHidden())
            self.assertEqual(second.get_variable(long_name).value, "dialog value")
            view.configuration_show.click()
            self.assertFalse(view.right_scroll.isHidden())
            self.assertTrue(view.configuration_show.isHidden())
            self.assertFalse(second_gear.isEnabled())
            self.assertIs(controller._configured_instance, second)

            QtTest.QTest.mouseClick(plain.content_widget, QtCore.Qt.MouseButton.LeftButton, pos=QtCore.QPoint(4, plain.content_widget.height() - 2))
            self.assertIsNone(controller._configured_instance)
            self.assertEqual(pane.count(), 0)
            self.assertFalse(configured.btn_select.isChecked())
            self.assertTrue(plain.btn_select.isChecked())
            self.assertTrue(first_gear.isEnabled())
            QtTest.QTest.mouseClick(configured.btn_add_instance, QtCore.Qt.MouseButton.LeftButton)
            self.assertEqual(len(controller.profile_data.plugins[0].instances), 3)
            self.assertTrue(plain.btn_select.isChecked())
        finally:
            view.deleteLater()
            self.settle()

    def test_splitter_restores_and_form_scrolls_only_when_needed(self):
        config_type = config.Configuration.klass
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "config.json"

            def load_config():
                settings = config_type.__new__(config_type)
                QtCore.QObject.__init__(settings)
                settings._data = json.loads(path.read_text()) if path.exists() else {}
                settings.data_path = lambda: directory
                settings.save = lambda: path.write_text(json.dumps(settings._data))
                return settings

            with patch.object(config, "Configuration", return_value=load_config()):
                view = ModuleManagementViewWidget()
                try:
                    view.resize(980, 430)
                    view.show()
                    self.settle()
                    left, right = view.sizes()
                    self.assertLessEqual(abs(left - 2 * right), 2)
                    view.moveSplitter(345, 1)
                    expected = view.sizes()
                    self.assertEqual(expected[0], 345)
                    self.assertEqual(json.loads(path.read_text())["plugin_splitter_sizes"], expected)
                    view.configuration_close.click()
                    self.assertFalse(json.loads(path.read_text())["plugin_configuration_visible"])
                finally:
                    view.deleteLater()
                    self.settle()

            with patch.object(config, "Configuration", return_value=load_config()):
                view = ModuleManagementViewWidget()
                try:
                    field = QtWidgets.QLineEdit()
                    field.setMinimumWidth(700)
                    view.right_panel_widget.layout().addWidget(field)
                    view.set_configuration_title("Wide plugin")
                    view.resize(980, 430)
                    view.show()
                    self.settle()
                    self.assertTrue(view.configuration_panel.isHidden())
                    view.configuration_show.click()
                    self.settle()
                    self.assertEqual(view.sizes(), expected)
                    scrollbar = view.right_scroll.horizontalScrollBar()
                    self.assertTrue(scrollbar.isVisible())
                    self.assertGreater(scrollbar.maximum(), 0)
                    scrollbar.setValue(scrollbar.maximum())
                    self.assertLess(field.geometry().right() - scrollbar.value(), view.right_scroll.viewport().width())

                    view.resize(1530, 430)
                    self.settle()
                    self.assertEqual(scrollbar.maximum(), 0)
                    self.assertFalse(scrollbar.isVisible())
                    self.assertEqual(view.right_panel_widget.width(), view.right_scroll.viewport().width())
                    self.assertEqual(json.loads(path.read_text())["plugin_splitter_sizes"], expected)
                finally:
                    view.deleteLater()
                    self.settle()


if __name__ == "__main__":
    unittest.main()
