"""Qt checks for plugin selection, configuration and pane layout."""

import json
import tempfile
import unittest
from pathlib import Path
from threading import Thread
from time import monotonic
from types import SimpleNamespace
from unittest.mock import patch

from PySide6 import QtCore, QtGui, QtTest, QtWidgets
from shiboken6 import Shiboken

import dinput
from action_plugins.noop import NoOpAction, NoOpActionFunctor
from container_plugins.basic import BasicContainer
from gremlin import (
    base_profile,
    config,
    event_handler,
    execution_graph,
    joystick_handling,
    keyboard,
    shared_state,
    user_plugin,
)
from gremlin.input_types import InputType
from gremlin.types import DeviceType
from gremlin.ui.osc_device import InputOscClient, OscInputConfigDialog, OscInterface
from gremlin.ui.ui_common import QDataPushButton, QDoubleClickSpinBox, QFloatSpinBox, QLineEdit, QSideBarContainer
from gremlin.ui.user_plugin_management import (
    ModuleManagementController,
    ModuleManagementViewWidget,
    PluginMappingDialog,
    PluginOscAddressEdit,
    PluginOscBindingsDialog,
    PluginTrigger,
    PluginTriggerDialog,
)


SCREENSHOT_PLUGIN = Path(__file__).resolve().parent.parent / "plugins" / "screen snapshot" / "ScreenSnapShot.py"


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

    def test_bundled_plugins_seed_the_profile_and_the_picker_opens_that_folder(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            bundled = root / "bundle" / "plugins"
            screenshot = Path("screen snapshot", "ScreenSnapShot.py")
            (bundled / screenshot.parent).mkdir(parents=True)
            (bundled / screenshot).write_text("# bundled", encoding="utf-8")
            package = bundled / "sample"
            package.mkdir()
            (package / "index.html").write_text("<title>Sample</title>", encoding="utf-8")
            cache = bundled / "__pycache__"
            cache.mkdir()
            (cache / "plugin.pyc").touch()

            profile = root / "profile"
            configuration = SimpleNamespace(_profile_path=str(profile), ensureProfilePath=lambda: None)
            plugins_path = config.Configuration.klass.plugins_path
            configuration.plugins_path = lambda: plugins_path(configuration)
            view = ModuleManagementViewWidget()
            self.addCleanup(view.deleteLater)
            plugins = profile / "plugins"
            self.assertFalse(plugins.exists())
            with (
                patch.object(config, "Configuration", return_value=configuration),
                patch.object(
                    QtWidgets.QFileDialog,
                    "getOpenFileName",
                    return_value=("", ""),
                ) as picker,
            ):
                view._handle_add_module()
                picker.assert_called_once_with(view, "Path to Python plugin", str(plugins), "Python (*.py)")
            self.assertTrue(plugins.is_dir())

            personal = plugins / screenshot
            with patch("gremlin.util.resource_path", return_value=str(bundled)):
                config.Configuration.klass.setup_bundled_plugins(configuration)
                self.assertEqual(personal.read_text(encoding="utf-8"), "# bundled")
                personal.write_text("# user copy", encoding="utf-8")
                config.Configuration.klass.setup_bundled_plugins(configuration)
            self.assertEqual(personal.read_text(encoding="utf-8"), "# user copy")
            self.assertTrue((plugins / "sample" / "index.html").is_file())
            self.assertFalse((plugins / "__pycache__").exists())

            previous = root / "checkout" / "user_plugins" / "ScreenSnapShot.py"
            old_hauling = profile / "sc" / "hauling" / "plugin.py"
            new_hauling = plugins / "star_citizen_hauling" / "plugin.py"
            for file in (old_hauling, new_hauling):
                file.parent.mkdir(parents=True, exist_ok=True)
                file.touch()
            with patch.object(config, "Configuration", return_value=configuration):
                self.assertEqual(user_plugin.resolve_plugin_path(str(previous)), str(personal))
                old_flat = plugins / "ScreenSnapShot.py"
                self.assertEqual(user_plugin.resolve_plugin_path(str(old_flat)), str(personal))
                self.assertEqual(user_plugin.resolve_plugin_path(str(root / "old profile" / "plugins" / screenshot)), str(personal))
                old_flat.write_text("# existing user copy", encoding="utf-8")
                self.assertEqual(user_plugin.resolve_plugin_path(str(old_flat)), str(old_flat))
                self.assertEqual(user_plugin.resolve_plugin_path(str(old_hauling)), str(new_hauling))

    def test_plugin_sidebar_actions_keep_their_natural_width(self):
        panel = QtWidgets.QWidget()
        layout = QtWidgets.QVBoxLayout(panel)
        controller = SimpleNamespace(view=panel, _panel_widgets=[])
        page = SimpleNamespace(name="Status")
        opened = []
        plugin = SimpleNamespace(
            panels={},
            triggers={"Capture": object()},
            model=SimpleNamespace(rows=lambda: 1),
            web_panels=[page],
            open_web_panel=lambda item, _: opened.append(item),
        )
        ModuleManagementController._populate_plugin_module(controller, plugin, layout)
        panel.resize(860, 240)
        panel.show()
        self.addCleanup(panel.close)
        self.app.processEvents()

        buttons = panel.findChildren(QDataPushButton)
        self.assertEqual([button.text() for button in buttons], ["Configure Triggers", "Map Plugin Inputs", "Open Status"])
        for button in buttons:
            self.assertLessEqual(button.width(), button.sizeHint().width())
        buttons[-1].click()
        self.assertEqual(opened, [page])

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

            mapping = PluginMappingDialog(module)
            self.assertIsNotNone(mapping.view.getSelectedWidget())
            search = next(widget for widget in mapping.findChildren(QtWidgets.QLineEdit) if widget.placeholderText() == "Filter inputs")
            search.setText("no matching plugin input")
            self.assertEqual(mapping.model.count(), 0)
            search.clear()
            self.assertEqual(mapping.model.count(), 1)
            self.assertIsNotNone(mapping.view.getSelectedWidget())
            mapping.reject()
            controller._clear_instance_pane()

            (item,) = module.model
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
            (output,) = restored.model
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
            loop = QtCore.QEventLoop()
            timer = QtCore.QTimer(singleShot=True, interval=5000)
            timer.timeout.connect(loop.quit)

            def record(functor, event, value, extra_data=None):
                executed.append((event.is_pressed, list(Path(folder).glob("*.png"))))
                loop.quit()
                return True

            listener = event_handler.EventListener()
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
                handler.clear()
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
            self.assertEqual(view.configuration_title.text(), "No plugin selected")
            self.assertTrue(view.configuration_empty.isVisible())
            self.assertTrue(view.configuration_show.isHidden())
            self.assertFalse(view.configuration_close.icon().isNull())
            icon = view.configuration_empty.findChild(QtWidgets.QLabel)
            icon_center = icon.mapTo(view.configuration_panel, icon.rect().center())
            self.assertLess(abs(icon_center.y() - view.configuration_panel.height() / 2), 30)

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
