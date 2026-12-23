import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import Mock, patch
from uuid import uuid4

from lxml import etree
from PySide6 import QtCore, QtTest, QtWidgets

from gremlin import base_profile, config, joystick_handling, shared_state
from gremlin.clipboard import Clipboard, EncoderType
from gremlin.event_handler import EventListener
from gremlin.execution_graph import ExecutionContext, ExecutionGraphNodeType
from gremlin.gated_handler import GateConditionEditorDialog, GateConditionType
from gremlin.input_item import InputItemMappingWidget
from gremlin.input_types import InputType
from gremlin.keyboard import key_from_name
from gremlin.profile import ProfileConverter
from gremlin.ui import mode_device, state_device
from gremlin.ui.obs_overlay import widget_outputs
from gremlin.ui.obs_overlay.binding_dialog import WidgetBindingsDialog
from gremlin.ui.obs_overlay.inspector import OverlayInspector
from gremlin.ui.obs_overlay.mapping_dialog import OverlayMappingDialog
from gremlin.ui.obs_overlay.model import OverlayScene, serialize_overlay_key, web_button_target
from gremlin.ui.obs_overlay.overlay_input import find_overlay_input, overlay_device_guid
from gremlin.ui.ui_common import Color, QDataPushButton, QDataTab


class OverlayWidgetOutputTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

    def setUp(self):
        with (
            patch.object(base_profile.Profile, "initialize_regular_devices"),
            patch.object(mode_device, "ensureMasterInputItems"),
            patch.object(mode_device, "ensureModeInputItems"),
        ):
            self.profile = base_profile.Profile()
        self.enterContext(patch.object(shared_state, "current_profile", self.profile))
        self.enterContext(patch.object(joystick_handling, "_joystick_initialized", True))
        self.enterContext(patch.object(EventListener(), "_keyboard_state", {}, create=True))
        if joystick_handling.getDevice(overlay_device_guid()) is None:
            self.addCleanup(joystick_handling.unregisterSpecialDevice, overlay_device_guid())
        self.addCleanup(ExecutionContext().reset, no_rebuild=True)
        self.scene = OverlayScene()

    def test_v17_file_load_migrates_to_native_overlay_device_xml(self):
        button = self.scene.add_widget("button")
        button["binding"].update(
            source="keyboard", input_type="keyboard", keys=[serialize_overlay_key(key_from_name("a"))],
        )
        label = self.scene.add_widget("label")
        label["enabled_binding"].update(
            source="keyboard", input_type="keyboard", keys=[serialize_overlay_key(key_from_name("b"))],
        )
        data = self.scene.to_dict()
        data["version"] = 3

        with TemporaryDirectory() as directory:
            path = Path(directory) / "legacy.xml"
            root = etree.fromstring(self.profile.to_xml())
            root.set("version", "17")
            path.write_bytes(etree.tostring(root))
            path.with_suffix(".json").write_text(json.dumps({"obs_overlay": data}), encoding="utf-8")
            self.assertTrue(self.profile.from_xml(str(path)))
            self.assertTrue(Path(f"{path}.v17").is_file())
            original = find_overlay_input(button["id"])
            self.assertIsNotNone(original)
            self.assertIsNone(find_overlay_input(label["id"]))
            self.profile.to_xml(str(path))

            saved = etree.parse(str(path))
            self.assertEqual(saved.getroot().get("version"), str(ProfileConverter.current_version))
            trigger = saved.find(".//device[@type='overlay']/mode/overlay")
            self.assertIsNotNone(trigger)
            self.assertEqual(trigger.get("type"), "button")
            self.assertIsNotNone(trigger.find("container/action-set/map-to-keyboard-ex"))
            self.assertIsNone(saved.getroot().get("overlay-output-migration"))

            # Reload the native XML with the old sidecar still in place. No
            # second migration should run or replace the saved containers.
            with (
                patch.object(base_profile.Profile, "initialize_regular_devices"),
                patch.object(mode_device, "ensureMasterInputItems"),
                patch.object(mode_device, "ensureModeInputItems"),
            ):
                reloaded = base_profile.Profile()
                with patch.object(shared_state, "current_profile", reloaded):
                    self.assertFalse(reloaded.from_xml(str(path)))
                    loaded = find_overlay_input(button["id"])
                    self.assertEqual(loaded.id, original.id)
                    self.assertEqual(len(loaded.containers), 1)
                    sidecar = reloaded.overlay_layout_at_load["pages"][0]["widgets"]
                    self.assertIn('<action_containers', sidecar[0]["containers"]["primary"])
                    self.assertEqual(sidecar[1]["enabled_binding"]["source"], "keyboard")

    def test_fenix_package_resolves_output_to_named_loopback_on_import(self):
        from gremlin.ui.obs_overlay.overlay_package import PackageImport, read_package

        package_path = Path(__file__).resolve().parents[1] / "examples" / "msfs" / "Fenix A320 FCU.gexoverlay"
        for replace in (True, False):
            with self.subTest(replace=replace):
                layout, assets = read_package(package_path)
                source = next(
                    item for item in layout["pages"][0]["widgets"]
                    if "primary" in item.get("legacy_output_pending", ())
                )
                binding = source["binding"]
                old_index = binding["input_id"]
                package_name = binding["package_loopback_name"]
                loopback = self.profile.loopback
                with patch.object(joystick_handling, "active_loopback", return_value=loopback):
                    existing = next(
                        (index for index, control in loopback.controls[InputType.JoystickButton].items()
                         if control.name == package_name),
                        None,
                    )
                    output = existing or loopback.add(InputType.JoystickButton, package_name)
                    if output == old_index:
                        loopback.remove([(InputType.JoystickButton, output)])
                        loopback.add(InputType.JoystickButton, "Reserved for another action")
                        output = loopback.add(InputType.JoystickButton, package_name)
                    self.assertNotEqual(output, old_index)
                    PackageImport(layout, assets).install(self.scene, {}, (), replace=replace)
                imported = next(widget for widget in self.scene.widgets if widget["name"] == source["name"])
                self.assertNotIn("primary", imported.get("legacy_output_pending", ()))
                item = find_overlay_input(imported["id"])
                action, = [action for container in item.containers for action in container.getActions()]
                self.assertEqual(action.vjoy_button_id, output)

    def test_unavailable_legacy_axis_retries_on_next_profile_load(self):
        fader = self.scene.add_widget("axis_fader")
        fader["binding"].update(source="vjoy", input_type="axis", input_id=1, vjoy_id=1)
        layout = self.scene.to_dict()
        layout["version"] = 3
        with TemporaryDirectory() as directory:
            path = Path(directory) / "legacy-axis.xml"
            root = etree.fromstring(self.profile.to_xml())
            root.set("version", "17")
            path.write_bytes(etree.tostring(root))
            path.with_suffix(".json").write_text(json.dumps({"obs_overlay": layout}), encoding="utf-8")
            with patch.object(widget_outputs, "virtual_binding_writable", return_value=False):
                self.assertTrue(self.profile.from_xml(str(path)))
                previous = find_overlay_input(fader["id"])
                self.assertEqual(len(previous.containers), 0)
                self.profile.to_xml(str(path))
            saved = etree.parse(str(path))
            self.assertEqual(saved.getroot().get("overlay-output-migration"), "True")
            self.assertIsNone(saved.find(".//device[@type='overlay']/mode/overlay"))

            with (
                patch.object(base_profile.Profile, "initialize_regular_devices"),
                patch.object(mode_device, "ensureMasterInputItems"),
                patch.object(mode_device, "ensureModeInputItems"),
            ):
                reloaded = base_profile.Profile()
            with (
                patch.object(shared_state, "current_profile", reloaded),
                patch.object(widget_outputs, "virtual_binding_writable", return_value=True),
                patch.object(widget_outputs, "overlay_virtual_device", return_value=reloaded.loopback.device),
            ):
                self.assertTrue(reloaded.from_xml(str(path)))
                reloaded.to_xml(str(path))
            saved = etree.parse(str(path))
            trigger = saved.find(".//device[@type='overlay']/mode/overlay")
            self.assertEqual(trigger.get("type"), "axis")
            self.assertIsNotNone(trigger.find("container/action-set/vjoyremap"))
            self.assertIsNone(saved.getroot().get("overlay-output-migration"))

    def test_widget_trigger_changes_update_the_device_and_keep_binding_editor(self):
        label = self.scene.add_widget("label")
        inspector = OverlayInspector(self.scene)
        buttons = inspector.findChildren(QDataPushButton)
        self.assertTrue(any(button.text().startswith("Input Bindings") for button in buttons))
        self.assertFalse(any(button.text().startswith("Output mappings") for button in buttons))
        self.assertIsNone(find_overlay_input(label["id"]))
        self.assertTrue(self.scene.convert_selected("axis_fader"))
        axis = find_overlay_input(label["id"])
        self.assertIs(axis.getOverrideInputType(), InputType.JoystickAxis)
        inspector.rebuild()
        self.assertTrue(any(button.text().startswith("Output mappings") for button in inspector.findChildren(QDataPushButton)
                            if button.isVisibleTo(inspector)))
        self.scene.remove_selected()
        self.assertIsNone(find_overlay_input(label["id"]))

    def test_profile_load_removes_stale_overlay_input_and_keeps_valid_mapping(self):
        from action_plugins.map_to_keyboard_ex import MapToKeyboardEx
        from container_plugins.basic import BasicContainer

        removed = self.scene.add_widget("button")
        kept = self.scene.add_widget("button")
        for widget in (removed, kept):
            item = find_overlay_input(widget["id"])
            container = BasicContainer(item)
            action = MapToKeyboardEx(container)
            action.setKeys([key_from_name("a")])
            container.add_action(action)
            item.containers.addContainer(container)

        layout = self.scene.to_dict()
        layout["pages"][0]["widgets"] = [kept]
        with TemporaryDirectory() as directory:
            path = Path(directory) / "stale.xml"
            path.write_bytes(self.profile.to_xml())
            path.with_suffix(".json").write_text(json.dumps({"obs_overlay": layout}), encoding="utf-8")
            self.profile.from_xml(str(path))

        self.assertIsNone(find_overlay_input(removed["id"]))
        surviving = find_overlay_input(kept["id"])
        self.assertEqual(len(surviving.containers), 1)

    def test_output_button_opens_container_editor_for_single_and_multiple_triggers(self):
        from action_plugins.map_to_keyboard_ex import MapToKeyboardEx
        from container_plugins.basic import BasicContainer

        for kind in ("button", "toggle"):
            with self.subTest(kind=kind):
                widget = self.scene.add_widget(kind)
                inspector = OverlayInspector(self.scene)
                self.addCleanup(inspector._detach_scene)
                triggers = tuple(widget_outputs.widget_triggers(widget))
                output_button = next(
                    button for button in inspector.findChildren(QDataPushButton)
                    if button.text().startswith("Output mappings") and button.isVisibleTo(inspector)
                )

                opened = []

                def edit(dialog):
                    opened.append(dialog)
                    tabs = next((tab for tab in dialog.findChildren(QDataTab)
                                 if tab.parent() is dialog), None)
                    self.assertEqual(tabs is not None, len(triggers) > 1)
                    if tabs is not None:
                        self.assertEqual(tabs.tabBar().styleSheet(), Color().cssTab())
                    for index, trigger in enumerate(triggers):
                        if tabs is not None:
                            self.assertEqual(tabs.tabText(index), trigger.title)
                            self.assertTrue(tabs.tabIcon(index).isNull())
                            tabs.setCurrentIndex(index)
                        item = dialog.input_item
                        self.assertEqual(item.widget_id, widget_outputs.trigger_id(widget, trigger.key))
                        container = BasicContainer(item)
                        action = MapToKeyboardEx(container)
                        action.setKeys([key_from_name("a")])
                        container.add_action(action)
                        item.containers.addContainer(container)
                        if tabs is not None:
                            self.assertFalse(tabs.tabIcon(index).isNull())
                    dialog.accept()

                self.assertTrue(output_button.icon().isNull())
                with patch.object(OverlayMappingDialog, "exec", edit):
                    output_button.click()
                self.assertEqual(len(opened), 1)
                for trigger in triggers:
                    self.assertIn("map-to-keyboard-ex", widget["containers"][trigger.key])
                mapped_button = next(
                    button for button in inspector.findChildren(QDataPushButton)
                    if button.text().startswith("Output mappings") and button.isVisibleTo(inspector)
                )
                self.assertFalse(mapped_button.icon().isNull())
                if len(triggers) > 1:
                    dialog = OverlayMappingDialog(widget, triggers=triggers)
                    self.assertTrue(all(not dialog._tabs.tabIcon(i).isNull() for i in range(len(triggers))))
                    container, = dialog.input_item.containers
                    row = dialog._mapping.getContainerView()._widget_map[container.id]
                    with patch("gremlin.input_item.ConfirmBox", return_value=True):
                        row._title_bar_widget.close_button.click()
                    self.assertTrue(dialog._tabs.tabIcon(0).isNull())
                    self.assertFalse(dialog._tabs.tabIcon(1).isNull())
                    dialog.accept()

    def test_first_modal_output_mapping_centers_on_a_small_work_area(self):
        widget = self.scene.add_widget("button")
        triggers = tuple(widget_outputs.widget_triggers(widget))
        main = QtWidgets.QMainWindow()
        self.addCleanup(main.close)
        main.setGeometry(0, 0, 800, 620)
        main.show()
        self.app.processEvents()
        area = QtCore.QRect(0, 0, 800, 620)
        screen = SimpleNamespace(availableGeometry=lambda: area)
        settings = config.Configuration()

        def open_dialog():
            dialog = OverlayMappingDialog(widget, parent=main, triggers=triggers)
            frames = []

            def capture():
                frames.append(dialog.frameGeometry())
                dialog.accept()

            QtCore.QTimer.singleShot(25, dialog, capture)
            dialog.exec()
            dialog.deleteLater()
            return frames[0]

        with (
            patch.object(shared_state, "ui", main),
            patch.object(main, "screen", return_value=screen),
            patch.object(QtWidgets.QApplication, "screens", return_value=[screen]),
            patch.object(QtWidgets.QApplication, "primaryScreen", return_value=screen),
            patch.object(settings, "getWindowSize", return_value=None) as saved_size,
            patch.object(settings, "getWindowLocation", return_value=None) as saved_position,
            patch.object(settings, "setWindowLocation"),
            patch.object(settings, "setWindowSize"),
            patch.object(settings, "save"),
        ):
            first = open_dialog()
            self.assertEqual(first.center(), main.frameGeometry().center())
            self.assertGreater(first.left(), area.left())
            self.assertGreater(first.top(), area.top())

            saved_size.return_value = (500, 390)
            saved_position.return_value = (32, 40)
            reopened = open_dialog()
            self.assertEqual(reopened.topLeft(), QtCore.QPoint(32, 40))

    def test_legacy_page_links_migrate_to_standard_output_actions(self):
        from action_plugins.map_to_overlay import MapToOverlay
        from gremlin.types import VjoyAction

        self.scene.set_page_output_mode("websocket")
        destination = self.scene.add_page("Destination", activate=False, output_mode="websocket")
        active = self.scene.add_widget("button")
        disabled = self.scene.add_widget("button")
        active["style"]["web_target_page_id"] = destination["id"]
        disabled["style"]["disabled_web_target_page_id"] = destination["id"]
        with TemporaryDirectory() as directory:
            path = Path(directory) / "legacy.xml"
            root = etree.fromstring(self.profile.to_xml())
            root.set("version", "17")
            path.write_bytes(etree.tostring(root))
            layout = self.scene.to_dict()
            path.with_suffix(".json").write_text(json.dumps({"obs_overlay": layout}), encoding="utf-8")
            self.assertTrue(self.profile.from_xml(str(path)))
            self.profile.to_xml(str(path))
            saved = etree.parse(str(path))
            self.assertEqual(saved.getroot().get("version"), str(ProfileConverter.current_version))
            actions = saved.findall(".//device[@type='overlay']/mode/overlay/container/action-set/map_to_overlay")
            self.assertEqual(len(actions), 2)
            for node in actions:
                self.assertEqual(node.get("overlay-action"), "switch_page")
                self.assertEqual(node.find("target").get("id"), destination["id"])
            self.assertEqual(sum(node.get("switch-page-enabled") == "False" for node in actions), 1)
            self.profile.from_xml(str(path))

        for widget, enabled in ((active, True), (disabled, False)):
            item = find_overlay_input(widget["id"])
            container, = item.containers
            action, = container.getActions()
            self.assertIsInstance(action, MapToOverlay)
            self.assertEqual(action.button_mode, VjoyAction.VJoyButtonRelease)
            self.assertEqual(action.switch_page_enabled, enabled)

        context = ExecutionContext()
        context.reset(force_rebuild=True)
        self.assertFalse(context.getLastBuildError())
        self.assertEqual(len(context.findActions("map_to_overlay")), 2)

        self.scene.from_dict(self.profile.overlay_layout_at_load)
        active = self.scene.widget_by_id(active["id"])
        self.assertEqual(web_button_target(active), "")
        self.assertIn("map_to_overlay", active["containers"]["primary"])
        inspector = OverlayInspector(self.scene)
        self.addCleanup(inspector._detach_scene)
        self.scene.set_selection([active["id"]])
        buttons = {button.text(): button for button in inspector.findChildren(QDataPushButton)
                   if button.isVisibleTo(inspector)}
        self.assertTrue(buttons["Input Bindings…"].icon().isNull())
        self.assertFalse(buttons["Output mappings…"].icon().isNull())
        for dialog in (WidgetBindingsDialog(self.scene, active), OverlayMappingDialog(
            active, triggers=tuple(widget_outputs.widget_triggers(active)),
        )):
            for tab in dialog.findChildren(QDataTab):
                self.assertNotIn("Open Web page", [tab.tabText(i) for i in range(tab.count())])
            dialog.accept()
            dialog.deleteLater()

    def test_page_switch_action_routes_the_web_input_to_its_browser(self):
        from action_plugins import map_to_overlay
        from gremlin.actions import Value
        from gremlin.ui.obs_overlay import OverlayManager
        from gremlin.ui.obs_overlay.overlay_window import OverlayView
        from gremlin.ui.obs_overlay.websocket_server import OverlayWebsocketSession

        self.scene.set_page_output_mode("websocket")
        self.scene.canvas["interactive"] = True
        page_id = self.scene.active_page_id
        destination = self.scene.add_page("Destination", activate=False, output_mode="websocket")
        button = self.scene.add_widget("button")
        button["style"]["web_target_page_id"] = destination["id"]
        widget_outputs.reconcile_widget_outputs(self.scene)
        container, = find_overlay_input(button["id"]).containers
        action, = container.getActions()
        functor = action.functor(action)
        session = OverlayWebsocketSession(self.scene, page_id)
        view = OverlayView(self.scene, touch_output=True, page_id=page_id)
        self.addCleanup(view.close)
        session._view = view
        page_info = {"id": destination["id"], "name": "Destination"}
        session.set_available_pages([page_info])
        manager = SimpleNamespace(scene=self.scene)
        manager.switch_output_page = OverlayManager.klass.switch_output_page.__get__(manager)

        def run_action(event):
            functor.process_event(event, Value(is_pressed=event.is_pressed))

        listener = EventListener()
        listener.overlay_event.connect(run_action)
        self.addCleanup(listener.overlay_event.disconnect, run_action)
        inside = {"x": button["x"] + button["w"] / 2, "y": button["y"] + button["h"] / 2}
        source = {"clientId": "browser", "_http_input_source": "127.0.0.1"}
        client = ("127.0.0.1", "browser")
        with patch.object(shared_state, "is_running", True), patch.object(map_to_overlay, "_overlay_manager", return_value=manager):
            session._handle_input(None, {"event": "down", **inside, **source})
            self.assertIsNone(session.take_browser_destination(client))
            session._handle_input(None, {"event": "up", "x": 0, "y": 0, **source})
            self.assertIsNone(session.take_browser_destination(client))
            session._handle_input(None, {"event": "down", **inside, **source})
            session._handle_input(None, {"event": "up", **inside, **source})
            self.assertIsNone(session.take_browser_destination(("127.0.0.1", "other-browser")))
            self.assertEqual(session.take_browser_destination(client), page_info["id"])
            self.assertIsNone(session.take_browser_destination(client))

            requester, other_browser = Mock(), Mock()
            session._clients.extend([requester, other_browser])
            session._handle_input(requester, {"event": "down", **inside})
            session._handle_input(requester, {"event": "up", **inside})
            requester_messages = [json.loads(call.args[0]) for call in requester.sendTextMessage.call_args_list]
            self.assertIn({"type": "switch_page", "page": page_info}, requester_messages)
            other_browser.sendTextMessage.assert_not_called()

        manager._start_ws_session = Mock(return_value=True)
        manager._refresh_websocket_directory = Mock()
        with (
            patch.object(shared_state, "is_running", False),
            patch.object(map_to_overlay, "_overlay_manager", return_value=manager),
            patch.object(widget_outputs, "emit_overlay_event") as emit,
        ):
            session._handle_input(None, {"event": "down", **inside, **source})
            session._handle_input(None, {"event": "up", **inside, **source})
            self.app.processEvents()
            emit.assert_not_called()
            manager._start_ws_session.assert_called_once_with(destination["id"], visible=False)
            self.assertEqual(session.take_browser_destination(client), destination["id"])
            self.assertIsNone(session.take_browser_destination(("127.0.0.1", "other-browser")))

    def test_stopped_profile_can_preview_page_switches_in_the_local_overlay(self):
        from action_plugins import map_to_overlay
        from action_plugins.map_to_keyboard_ex import MapToKeyboardEx
        from container_plugins.basic import BasicContainer
        from gremlin.types import VjoyAction
        from gremlin.ui.obs_overlay import OverlayManager
        from gremlin.ui.obs_overlay.overlay_window import OverlayView

        source = self.scene.active_page()
        source["canvas"]["interactive"] = True
        destination = self.scene.add_page("Destination", activate=False)
        destination["visible"] = False
        unrelated = self.scene.add_page("Unrelated", activate=False)
        button = self.scene.add_widget("button")
        trigger, = widget_outputs.widget_triggers(button)

        item = find_overlay_input(button["id"])
        container = BasicContainer(item)
        switch = map_to_overlay.MapToOverlay(container)
        switch.overlay_action = "switch_page"
        switch.button_mode = VjoyAction.VJoyButtonRelease
        switch.selected_ids = [destination["id"]]
        container.add_action(switch)
        keyboard = MapToKeyboardEx(container)
        keyboard.setKeys([key_from_name("a")])
        container.add_action(keyboard)
        item.containers.addContainer(container)
        widget_outputs.reconcile_widget_outputs(self.scene)
        self.assertTrue(widget_outputs.widget_output_is_mapped(button, trigger))

        view = OverlayView(self.scene, touch_output=True, page_id=source["id"])
        self.addCleanup(view.close)
        manager = SimpleNamespace(
            scene=self.scene, _stream_page_id=unrelated["id"], page_is_visible=Mock(return_value=True),
            _show_overlay_ui=Mock(), _hide_overlay_page_ui=Mock(),
        )
        manager.switch_output_page = OverlayManager.klass.switch_output_page.__get__(manager)
        inside = QtCore.QPointF(button["x"] + button["w"] / 2, button["y"] + button["h"] / 2)
        with (
            patch.object(shared_state, "is_running", False),
            patch.object(map_to_overlay, "_overlay_manager", return_value=manager),
            patch.object(widget_outputs, "emit_overlay_event") as emit,
        ):
            self.assertTrue(view._touch.press("pointer", inside))
            self.assertTrue(view._touch.release("pointer", QtCore.QPointF()))
            self.app.processEvents()
            manager._show_overlay_ui.assert_not_called()
            switch.switch_page_enabled = False
            self.assertTrue(view._touch.press("pointer", inside))
            self.assertTrue(view._touch.release("pointer", inside))
            self.app.processEvents()
            manager._show_overlay_ui.assert_not_called()
            switch.switch_page_enabled = True
            self.assertTrue(view._touch.press("pointer", inside))
            self.assertTrue(view._touch.release("pointer", inside))
            self.app.processEvents()
            manager._show_overlay_ui.assert_called_once_with(auto=False, page_ids=[destination["id"]])
            manager._hide_overlay_page_ui.assert_called_once_with(source["id"])
            self.assertFalse(destination["visible"])
            emit.assert_not_called()

    def test_enable_command_changes_live_widgets_only(self):
        from action_plugins import map_to_overlay
        from container_plugins.basic import BasicContainer
        from gremlin.actions import Value
        from gremlin.ui.obs_overlay.bindings import widget_is_enabled

        button = self.scene.add_widget("button")
        target = self.scene.add_widget("button")
        container = BasicContainer(find_overlay_input(button["id"]))
        action = map_to_overlay.MapToOverlay(container)
        action.overlay_action = "enabled"
        action.target_kind = "widget"
        action.selected_ids = [target["id"]]
        functor = action.functor(action)
        with patch.object(map_to_overlay, "_overlay_scene", return_value=self.scene):
            functor.process_event(SimpleNamespace(), Value(is_pressed=False))
        self.assertTrue(widget_is_enabled(target))
        self.assertFalse(widget_is_enabled(self.scene.live_widget(target)))
        self.scene.clear_enabled_overrides()
        self.assertTrue(widget_is_enabled(self.scene.live_widget(target)))

    def _edit_containers(self, mapping):
        from action_plugins.map_to_keyboard_ex import MapToKeyboardEx

        item = mapping.input_item
        actions = mapping.action_selector
        actions.action_dropdown.setCurrentText(MapToKeyboardEx.name)
        QtTest.QTest.mouseClick(actions.add_button, QtCore.Qt.LeftButton)
        basic, = item.containers
        self.assertEqual(basic.tag, "basic")
        basic.action_sets[0][0].setKeys([key_from_name("a")])

        selector = mapping.container_selector
        self.assertIsNot(selector.parent(), actions.parent())
        selector.container_dropdown.setCurrentText("Sequence")
        QtTest.QTest.mouseClick(selector.add_container_widget, QtCore.Qt.LeftButton)
        basic, sequence = item.containers
        self.assertEqual(sequence.tag, "sequence")
        action = MapToKeyboardEx(sequence)
        action.setKeys([key_from_name("b")])
        sequence.add_action(action)
        sequence.setPriority(0)
        basic.setPriority(20)

        selector.container_dropdown.setCurrentText("Basic")
        QtTest.QTest.mouseClick(selector.add_container_widget, QtCore.Qt.LeftButton)
        obsolete = list(item.containers)[-1]
        row = mapping.getContainerView()._widget_map[obsolete.id]
        with patch("gremlin.input_item.ConfirmBox", return_value=True) as confirm:
            row._title_bar_widget.close_button.click()
            confirm.assert_called_once()
        self.assertEqual(list(item.containers), [basic, sequence])
        return basic, sequence

    def test_container_clipboard_across_overlay_and_gated_axis_tabs(self):
        from action_plugins.gated_axis import GatedAxis
        from container_plugins.basic import BasicContainer

        clipboard = Clipboard()
        self.enterContext(patch.object(clipboard, "_data", None))
        self.enterContext(patch.object(clipboard, "_decode"))
        self.enterContext(patch.object(clipboard, "_persist_to_file", False))
        self.enterContext(patch.object(clipboard, "set_windows_clipboard_text"))

        def copy_and_paste(source, switch_tab, target):
            original = self._edit_containers(source)
            QtTest.QTest.mouseClick(source.container_selector.copy_button_widget, QtCore.Qt.LeftButton)
            self.assertEqual(clipboard.data.encoder_type, EncoderType.MultiContainer)
            switch_tab()
            mapping = target()
            paste = mapping.container_selector.paste_button_widget
            self.assertTrue(paste.isEnabled())
            QtTest.QTest.mouseClick(paste, QtCore.Qt.LeftButton)
            cloned = list(mapping.input_item.containers)
            self.assertEqual([container.tag for container in cloned], ["basic", "sequence"])
            self.assertEqual([container.priority for container in cloned], [20, 0])
            for before, after in zip(original, cloned):
                self.assertNotEqual(before.id, after.id)
                self.assertIs(after.input_item, mapping.input_item)
                original_action = before.action_sets[0][0]
                pasted_action = after.action_sets[0][0]
                self.assertNotEqual(original_action.id, pasted_action.id)
                self.assertEqual(original_action.display_name(), pasted_action.display_name())

            row = mapping.getContainerView()._widget_map[cloned[1].id]
            row._title_bar_widget.copy_button.click()
            self.assertEqual(clipboard.data.encoder_type, EncoderType.Container)
            QtTest.QTest.mouseClick(paste, QtCore.Qt.LeftButton)
            self.assertEqual([container.tag for container in mapping.input_item.containers], ["basic", "sequence", "sequence"])
            self.assertNotEqual(list(mapping.input_item.containers)[-1].id, cloned[1].id)

        widget = self.scene.add_widget("toggle")
        triggers = tuple(widget_outputs.widget_triggers(widget))
        overlay = OverlayMappingDialog(widget, triggers=triggers)
        copy_and_paste(overlay._mapping, lambda: overlay._tabs.setCurrentIndex(1), lambda: overlay._mapping)
        self.assertFalse(overlay._tabs.tabIcon(1).isNull())
        overlay.accept()
        self.assertEqual(set(widget["containers"]), {trigger.key for trigger in triggers})

        self.profile.loopback.add(InputType.JoystickAxis, "Throttle")
        axis, = self.profile.loopback.prepare_mode(self.profile, shared_state.current_mode)
        parent = BasicContainer(axis)
        gated = GatedAxis(parent)
        parent.add_action(gated)
        axis.containers.addContainer(parent)
        gate = gated.gate_data.getUsedGates()[0]
        editor = GateConditionEditorDialog(gated.gate_data, gate, gated, InputType.JoystickAxis)
        self.addCleanup(editor.close)
        source_page = editor._condition_pages[GateConditionType.OnCross]
        target_page = editor._condition_pages[GateConditionType.OnCrossIncrease]
        editor._condition_tab.setCurrentWidget(source_page)
        copy_and_paste(
            source_page.findChild(InputItemMappingWidget),
            lambda: editor._condition_tab.setCurrentWidget(target_page),
            lambda: target_page.findChild(InputItemMappingWidget),
        )

    def test_current_profile_builds_multiple_overlay_and_gated_containers(self):
        from action_plugins.gated_axis import GatedAxis
        from action_plugins.map_to_vjoy import VjoyAction, VjoyRemap
        from container_plugins.basic import BasicContainer

        widget = self.scene.add_widget("button")
        overlay = OverlayMappingDialog(widget, triggers=tuple(widget_outputs.widget_triggers(widget)))
        output_containers = self._edit_containers(overlay.findChild(InputItemMappingWidget))
        overlay.accept()

        self.profile.loopback.add(InputType.JoystickAxis, "Throttle")
        target = self.profile.loopback.add(InputType.JoystickAxis, "Target")
        axis, _ = self.profile.loopback.prepare_mode(self.profile, shared_state.current_mode)
        parent = BasicContainer(axis)
        gated = GatedAxis(parent)
        parent.add_action(gated)
        axis.containers.addContainer(parent)
        gate = gated.gate_data.getUsedGates()[0]
        editor = GateConditionEditorDialog(gated.gate_data, gate, gated, InputType.JoystickAxis)
        self.addCleanup(editor.close)
        page = editor._condition_pages[GateConditionType.OnCross]
        gate_containers = self._edit_containers(page.findChild(InputItemMappingWidget))
        editor.close()

        range_info = gated.gate_data.getUsedRanges()[0]
        range_item = range_info.itemData(GateConditionType.InRange)
        range_ids = []
        for priority in (20, 0):
            container = BasicContainer(range_item)
            container.setPriority(priority)
            action = VjoyRemap(container)
            action.virtual_device = self.profile.loopback.device
            action.input_type = InputType.JoystickAxis
            action.vjoy_input_id = target
            action.vjoy_axis_id = target
            action.action_mode = VjoyAction.VJoyAxis
            container.add_action(action)
            range_item.containers.addContainer(container)
            range_ids.append(container.id)

        with TemporaryDirectory() as directory:
            path = Path(directory) / "containers.xml"
            self.profile.to_xml(str(path))
            root = etree.parse(str(path))
            self.assertEqual(root.getroot().get("version"), str(ProfileConverter.current_version))
            for xpath in (".//device[@type='overlay']/mode/overlay/container", ".//gate/action_containers/container"):
                self.assertEqual([node.get("type") for node in root.findall(xpath)], ["basic", "sequence"])
            self.assertEqual(len(root.findall(".//range/range_containers/container")), 2)

            self.assertFalse(self.profile.from_xml(str(path)))
            context = ExecutionContext()
            context.reset(force_rebuild=True)
            self.assertFalse(context.getLastBuildError())
            by_id = {node.container.id: node for node in context._safe_preorder_iter(context.graph)
                     if node.nodeType == ExecutionGraphNodeType.Container}
            for basic, sequence in (output_containers, gate_containers):
                basic_node, sequence_node = by_id[basic.id], by_id[sequence.id]
                self.assertIs(basic_node.parent, sequence_node.parent)
                self.assertEqual([node.container.tag for node in basic_node.parent.children], ["sequence", "basic"])
                self.assertEqual(basic_node.container.get_input_type(), InputType.JoystickButton)
            first_range, second_range = (by_id[container_id] for container_id in range_ids)
            self.assertEqual(first_range.parent.children, (second_range, first_range))
            self.assertEqual(first_range.parent.parent.nodeType, ExecutionGraphNodeType.Range)
            axis_node = by_id[parent.id].parent.parent
            self.assertEqual(context.findContainerNode(axis_node), [by_id[parent.id]])
            gate_node = by_id[gate_containers[0].id]
            self.assertEqual(gate_node.container.input_item.getRawInputType(), InputType.JoystickButton)
            self.assertEqual(gate_node.parent.parent.nodeType, ExecutionGraphNodeType.Gate)
            self.assertEqual(by_id[output_containers[0].id].parent.parent.nodeType, ExecutionGraphNodeType.InputItem)

    def test_fader_tracks_mapped_output_unless_explicit_feedback_is_configured(self):
        from action_plugins.map_to_vjoy import VjoyRemap
        from container_plugins.basic import BasicContainer
        from gremlin.types import VjoyAction
        from gremlin.ui.obs_overlay.bindings import read_widget_value

        fader = self.scene.add_widget("axis_fader")
        item = find_overlay_input(fader["id"])
        container = BasicContainer(item)
        item.containers.addContainer(container)
        output = self.profile.loopback.add(InputType.JoystickAxis, "Limit")
        action = VjoyRemap(container)
        action.virtual_device = self.profile.loopback.device
        action.action_mode = VjoyAction.VJoyAxis
        action.vjoy_input_id = action.vjoy_axis_id = output
        container.add_action(action)
        with (patch.object(shared_state, "is_running", True),
              patch.object(shared_state, "runtime_mode", "Default"),
              patch.object(joystick_handling, "get_virtual_output_axis", return_value=.6) as read):
            self.assertEqual(read_widget_value(fader), .6)
            read.assert_called_once_with(action.virtual_device, output)
            read.return_value = -.5
            self.assertEqual(read_widget_value(fader), -.5)
            fader["binding"].update(source="physical", device_guid="other", input_id=1)
            with patch("gremlin.ui.obs_overlay.bindings.read_axis", return_value=.1):
                self.assertEqual(read_widget_value(fader), .1)
            self.assertEqual(read.call_count, 2)

    def test_overlay_axis_can_sync_virtual_remap_on_profile_start(self):
        from action_plugins.map_to_vjoy import VjoyRemap, VJoyRemapFunctor
        from container_plugins.basic import BasicContainer
        from gremlin.event_handler import AxisState
        from gremlin.types import SyncMode, VjoyAction
        from gremlin.ui.obs_overlay.overlay_input import emit_overlay_event

        fader = self.scene.add_widget("axis_fader")
        item = find_overlay_input(fader["id"])
        container = BasicContainer(item)
        item.containers.addContainer(container)
        output = self.profile.loopback.add(InputType.JoystickAxis, "Fader output")
        action = VjoyRemap(container)
        action.virtual_device = self.profile.loopback.device
        action.action_mode = VjoyAction.VJoyAxis
        action.vjoy_input_id = output
        action.vjoy_axis_id = output
        action.sync_mode = SyncMode.Input
        container.add_action(action)
        startup = Mock()

        with (
            patch.object(joystick_handling, "active_loopback", return_value=self.profile.loopback),
            patch.object(joystick_handling, "VjoyStart", return_value=startup),
            patch.object(shared_state, "runtime_mode", "Default"),
            patch.object(self.profile, "get_start_mode", return_value="Default"),
        ):
            functor = VJoyRemapFunctor(action)
            self.assertTrue(functor._valid)
            functor.profile_start()
            startup.setStartValue.assert_called_once_with(action.virtual_device_guid, output, 0.0)
            startup.reset_mock()

            emit_overlay_event(item, -0.625)
            values = AxisState().getAxisValues(item.device_guid, item)
            self.assertEqual((values.actual, values.raw), (-0.625, -0.625))
            self.assertEqual(joystick_handling.get_curved_axis(item.device_guid, item), -0.625)
            self.assertEqual(AxisState().getAxisValues(item.device_guid, item, value=0.25).actual, 0.25)
            functor.profile_start()
            startup.setStartValue.assert_called_once_with(action.virtual_device_guid, output, -0.625)

    def test_legacy_outputs_migrate_once_and_build_with_typed_inputs(self):
        button = self.scene.add_widget("button")
        button["binding"].update(
            source="keyboard", input_type="keyboard", keys=[serialize_overlay_key(key_from_name("a"))],
        )
        fader = self.scene.add_widget("axis_fader")
        fader["binding"].update(source="vjoy", input_type="axis", input_id=1, vjoy_id=1, invert=True)
        toggle = self.scene.add_widget("toggle")
        toggle["bindings"]["on"].update(source="vjoy", input_id=1, vjoy_id=1)
        with (
            patch.object(widget_outputs, "virtual_binding_writable", return_value=True),
            patch.object(widget_outputs, "overlay_virtual_device", return_value=self.profile.loopback.device),
        ):
            widget_outputs.reconcile_widget_outputs(self.scene, migrate=True)
        self.assertIn("map-to-keyboard-ex", button["containers"]["primary"])
        self.assertIn('invert-input="True"', fader["containers"]["primary"])
        self.assertIn("vjoyremap", toggle["containers"]["on"])
        self.assertIs(find_overlay_input(button["id"]).getOverrideInputType(), InputType.JoystickButton)
        axis = find_overlay_input(fader["id"])
        self.assertTrue(axis.is_axis)
        self.assertIs(axis.getOverrideInputType(), InputType.JoystickAxis)
        self.assertIs(axis.getRawInputType(), InputType.OverlayButton)

        restored = OverlayScene()
        restored.from_dict(self.scene.to_dict())
        widget_outputs.reconcile_widget_outputs(restored, migrate=True)
        self.assertEqual(len(find_overlay_input(button["id"]).containers), 1)
        self.assertEqual(len(find_overlay_input(fader["id"]).containers), 1)

        context = ExecutionContext()
        context.reset(force_rebuild=True)
        self.assertFalse(context.getLastBuildError())
        self.assertTrue(context.findActions("map-to-keyboard-ex"))
        self.assertTrue(context.findActions("vjoyremap"))

        received = []
        listener = EventListener()
        listener.overlay_event.connect(received.append)
        self.addCleanup(listener.overlay_event.disconnect, received.append)
        with patch.object(shared_state, "is_running", True):
            self.assertTrue(widget_outputs.dispatch_widget_output(fader, "primary", -0.37))
        self.assertEqual(len(received), 1)
        self.assertEqual(received[0].value, -0.37)
        self.assertIs(received[0].getInputType(), InputType.JoystickAxis)

    def test_legacy_state_toggle_uses_map_to_state(self):
        state = SimpleNamespace(key="ready", id=str(uuid4()))
        button = self.scene.add_widget("button")
        button["binding"].update(source="state", state_name=state.key)
        with (
            patch.object(widget_outputs, "resolve_overlay_state", return_value=state),
            patch.object(state_device.StateData(), "getStateById", return_value=state),
        ):
            widget_outputs.reconcile_widget_outputs(self.scene, migrate=True)
        xml = button["containers"]["primary"]
        self.assertIn("<map_to_state", xml)
        self.assertIn('key="ready"', xml)
        self.assertIn('mode="toggle"', xml)
        self.assertIn('default-reset="False"', xml)

    def test_profile_report_includes_live_overlay_pages_and_widget_bindings(self):
        from action_plugins.map_to_overlay import MapToOverlay
        from container_plugins.basic import BasicContainer
        from gremlin import reporting
        from gremlin.ui.obs_overlay import OverlayManager
        from gremlin.ui.obs_overlay.reporting import overlay_report_tables

        self.scene.rename_page("Panel <A> & HUD")
        destination = self.scene.add_page("Empty Web page", activate=False, output_mode="websocket")
        self.profile.overlay_layout_at_load = self.scene.to_dict()
        button = self.scene.add_widget("button")
        button["name"] = "Next panel"
        button["enabled_binding"].update(source="state", state_name="Ready")
        button["visibility_binding"]["disabled_binding"] = {"source": "mode", "mode_name": "Flight"}
        widget = self.scene.add_widget("label")
        widget["name"] = "Static instructions"
        widget["enabled_binding"].update(
            source="condition", condition_rule={"join": "any"},
            condition_xml='<activation-condition><condition condition-type="mode" mode="Flight" '
                          'comparison="equal"/></activation-condition>',
        )
        item = find_overlay_input(button["id"])
        container = BasicContainer(item)
        action = MapToOverlay(container)
        action.overlay_action = "switch_page"
        action.selected_ids = [destination["id"]]
        container.add_action(action)
        item.containers.addContainer(container)

        options = reporting.ReportOptions()
        options.open_files = False
        captured = []

        def capture(path):
            captured.append(Path(path).read_text(encoding="utf-8"))
            return Mock()

        with TemporaryDirectory() as directory:
            self.profile.setProfileFile(str(Path(directory) / "profile.xml"))
            self.scene._profile_key = self.profile.profile_file
            with (
                patch.object(OverlayManager, "instance", SimpleNamespace(scene=self.scene)),
                patch.object(reporting.ReportEngine.klass, "_locate_graphviz", return_value=True),
                patch.object(reporting.ReportEngine.klass, "_ensure_path", return_value=True),
                patch.object(reporting.graphviz.Source, "from_file", side_effect=capture),
            ):
                reporting.ReportEngine.klass().generate(options)
        self.assertEqual(len(captured), 2)
        for dot in captured:
            dot = dot.replace('<BR ALIGN="LEFT"/>', ' ')
            for text in ("Overlay/Web", "Panel &lt;A&gt; &amp; HUD", "Empty Web page", "Next panel", "Static instructions",
                         "Button", "Label", "Input bindings", "Output mappings", "State Ready", "Mode Flight (disabled)", "Condition (OR)",
                         "Basic", "Switch Page → Empty Web page"):
                self.assertIn(text, dot)
        with patch.object(OverlayManager, "instance", None):
            _, pages = overlay_report_tables(self.profile)
        self.assertEqual(len(pages), 2)
        self.assertNotIn("Next panel", pages[0].to_html())

    def test_duplicate_widget_gets_independent_container_identity(self):
        button = self.scene.add_widget("button")
        button["binding"].update(
            source="keyboard", input_type="keyboard", keys=[serialize_overlay_key(key_from_name("b"))],
        )
        widget_outputs.reconcile_widget_outputs(self.scene, migrate=True)
        self.scene.selected_ids = [button["id"]]
        self.scene.duplicate_selected()
        duplicate = self.scene.widget_by_id(self.scene.selected_ids[0])
        widget_outputs.reconcile_widget_outputs(self.scene, migrate=True)
        first = find_overlay_input(button["id"])
        second = find_overlay_input(duplicate["id"])
        self.assertNotEqual(first.id, second.id)
        self.assertNotEqual(next(iter(first.containers)).id, next(iter(second.containers)).id)
