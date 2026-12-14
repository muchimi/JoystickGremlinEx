"""Regression tests for the Star Citizen telemetry input transitions."""

import os
import sys
import tempfile
import unittest
import zipfile
from importlib import import_module
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from google.protobuf import descriptor_pb2

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from gremlin.input_types import InputType
import gremlin.base_profile  # Load the app modules in their normal import order.
from gremlin.ui.star_citizen import telemetry_backend

telemetry = telemetry_backend()
protocol = import_module(f"{telemetry.__name__}.protocol")
schema_module = import_module(f"{telemetry.__name__}.schema")
build_catalog = schema_module.build_catalog
read_executable = schema_module.read_executable
StarCitizenClient = telemetry.StarCitizenClient


def make_game_schema(*, lights=True, boost=False, idle=False):
    package = "sc.game.telemetry.v1"
    types = descriptor_pb2.FileDescriptorProto(
        name="sc/game/telemetry/v1/types.proto", package=package, syntax="proto3",
    )
    field = descriptor_pb2.FieldDescriptorProto
    state = types.message_type.add(name="VehicleState")
    state.field.add(name="class_name", number=2, type=field.TYPE_STRING)
    if lights:
        state.field.add(name="lights_enabled", number=5, type=field.TYPE_BOOL)
    if boost:
        boost_state = types.enum_type.add(name="BoostState")
        boost_state.value.add(name="BOOST_STATE_UNSPECIFIED", number=0)
        boost_state.value.add(name="BOOST_STATE_ENGAGED", number=1)
        if idle:
            boost_state.value.add(name="BOOST_STATE_IDLE", number=2)
        state.field.add(name="boost", number=20, type=field.TYPE_ENUM, type_name=f".{package}.BoostState")
    vehicle = types.message_type.add(name="VehicleFrame")
    vehicle.field.add(name="state", number=2, type=field.TYPE_MESSAGE, type_name=f".{package}.VehicleState")

    api = descriptor_pb2.FileDescriptorProto(
        name="sc/game/telemetry/v1/api.proto", package=package, syntax="proto3", dependency=[types.name],
    )
    api.message_type.add(name="TelemetryStreamRequest")
    frame = api.message_type.add(name="TelemetryStreamResponse")
    frame.field.add(name="vehicle", number=3, type=field.TYPE_MESSAGE, type_name=f".{package}.VehicleFrame")
    service = api.service.add(name="GameTelemetryService")
    service.method.add(
        name="TelemetryStream", input_type=f".{package}.TelemetryStreamRequest",
        output_type=f".{package}.TelemetryStreamResponse", server_streaming=True,
    )
    return descriptor_pb2.FileDescriptorSet(file=[api, types])


class StarCitizenPluginMigrationTests(unittest.TestCase):
    def test_star_citizen_registers_its_stable_telemetry_addresses_from_the_plugin(self):
        from PySide6 import QtWidgets
        from gremlin import base_profile, config, delivered_plugins, joystick_handling, shared_state, user_plugin
        from gremlin.telemetry import TelemetryHub

        self.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication(["sc-plugin-telemetry", "-platform", "offscreen"])
        with (
            patch.object(joystick_handling, "_joystick_initialized", True),
            patch.object(shared_state, "current_profile", None),
            patch.object(telemetry, "telemetry_enabled", return_value=False),
        ):
            joystick_handling.registerSpecialDevices()
            profile = shared_state.current_profile = base_profile.Profile()
            profile.build_inheritance_tree()
            path = user_plugin.resolve_plugin_path(delivered_plugins.STAR_CITIZEN)
            plugin_type = user_plugin.get_plugin_class(path)
            client = telemetry.StarCitizenClient.klass()
            self.addCleanup(client.close)
            # The loaded plugin module may be cached from another test.
            with patch.dict(plugin_type.__init__.__globals__, {"acquire_client": lambda: client}):
                module_entry = base_profile.Plugin(profile)
                instance = base_profile.PluginInstance(module_entry)
                instance.load_plugin_module(plugin_type)
                self.addCleanup(instance.unload_plugin_module)

            from gremlin.module_conditions import evaluate_module_condition

            condition_id = "2224bd98-cf82-4beb-9710-000000000006"
            self.assertFalse(evaluate_module_condition(condition_id))
            self.assertTrue(evaluate_module_condition(condition_id, profile))
            hub = TelemetryHub()
            self.assertEqual(hub.command("/star-citizen/gear").label, "Landing gear")
            client._publish_vehicle_telemetry((("My ship", "Gladius"), {"gear": "deployed"}))
            self.assertEqual(hub.latest("/star-citizen/gear"), ("deployed",))
            self.assertEqual(hub.latest("/star-citizen/vehicle/class"), ("Gladius",))
            instance.unload_plugin_module()
            self.assertFalse(evaluate_module_condition(condition_id, profile))
            self.assertIsNone(hub.latest("/star-citizen/gear"))

    def test_adding_plugin_installs_web_pages_and_preserves_command_bindings(self):
        from PySide6 import QtWidgets
        from action_plugins.map_to_star_citizen import MapToStarCitizen
        from gremlin import base_profile, config, delivered_plugins, joystick_handling, shared_state, user_plugin
        from gremlin.plugin_manager import ActionPlugins
        from gremlin.ui.obs_overlay.model import OverlayScene
        from gremlin.ui.obs_overlay.overlay_input import find_overlay_input
        from gremlin.ui.ui_common import QDataPushButton
        from gremlin.ui.user_plugin_management import ModuleManagementController

        self.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication(["sc-plugin-panels", "-platform", "offscreen"])
        settings = config.Configuration()
        path = user_plugin.resolve_plugin_path(delivered_plugins.STAR_CITIZEN)
        plugin_class = user_plugin.get_plugin_class(path)
        panel_assets = plugin_class.on_added.__globals__["install_panels"].__globals__
        scene = OverlayScene()
        original = scene.pages[0]
        scene.rename_page("My panel", original["id"])
        manager = SimpleNamespace(scene=scene, _ensure_current_profile_scene=lambda: None)
        with (
            patch.object(joystick_handling, "_joystick_initialized", True),
            patch.object(shared_state, "current_profile", None),
            patch.object(shared_state, "profile_loading", False),
            patch.object(telemetry, "telemetry_enabled", return_value=False),
            patch.dict(panel_assets, {"OverlayManager": lambda: manager}),
            patch.object(plugin_class, "_mount_web_panels"),
        ):
            joystick_handling.registerSpecialDevices()
            profile = shared_state.current_profile = base_profile.Profile()
            profile.build_inheritance_tree()
            controller = ModuleManagementController(profile)
            controller.new_module(path)
            instance = profile.plugins[0].instances[0]
            plugin = instance.plugin_module
            self.addCleanup(instance.unload_plugin_module)
            self.assertTrue(plugin._panels_installed)
            self.assertEqual(set(panel_assets["PAGES"]), {page["id"] for page in scene.pages} - {original["id"]})
            self.assertEqual(scene.page_by_id(original["id"])["name"], "My panel")
            self.assertGreater(len(list(plugin.model)), 0)
            # Measure the settings panel on its own after Add Plugin selects it.
            controller._clear_instance_pane()
            settings_panel = plugin.panels["Settings"]
            settings_panel.resize(720, 300)
            settings_panel.show()
            self.app.processEvents()
            settings_buttons = settings_panel.findChildren(QDataPushButton)
            self.assertEqual(len(settings_buttons), 4)
            self.assertEqual(len({(button.width(), button.height()) for button in settings_buttons}), 1)
            self.assertLess(settings_buttons[0].width(), settings_panel.width())
            dropdowns = settings_panel.findChildren(QtWidgets.QComboBox)
            self.assertEqual(len(dropdowns), 2)
            wide_widths = [dropdown.width() for dropdown in dropdowns]
            long_label = "Long telemetry or profile mode name " * 10
            for dropdown in dropdowns:
                dropdown.addItem(long_label)
                dropdown.setCurrentIndex(dropdown.count() - 1)
            settings_panel.resize(320, 300)
            self.app.processEvents()
            self.assertEqual(settings_panel.width(), 320)
            for dropdown, wide_width in zip(dropdowns, wide_widths):
                self.assertLess(dropdown.width(), wide_width)
                self.assertLessEqual(dropdown.x() + dropdown.width(), settings_panel.width())
                self.assertEqual(dropdown.toolTip(), long_label)
            settings_panel.hide()
            # The stock landing gear control has a native keyboard mapping.
            gear = find_overlay_input("cd79ea2e-6f39-49c5-a9d7-a2dc94329700", profile=profile)
            self.assertTrue(gear.hasContainers)
            self.assertEqual(len(plugin.web_panels), 7)
            self.assertTrue(all(not page.list_in_index for page in plugin.web_panels))
            status, body, mime = plugin.web_panels[0].handler("")
            self.assertEqual((status, mime), (200, "text/html; charset=utf-8"))
            self.assertIn(b"/?page=a266a5da-49d4-4d87-90c1-be37d539ec75", body)

            first = scene.pages[1]
            scene.rename_page("My custom Star Citizen panel", first["id"])
            plugin.on_added()
            self.assertEqual(len(scene.pages), 8)
            self.assertEqual(scene.page_by_id(first["id"])["name"], "My custom Star Citizen panel")

            name = "Landing gear"
            plugin.set_game_command(name, "landing", 250)
            plugin.triggers[name].mode = "Default"
            xml = plugin.to_xml()
            plugin.detach()
            restored = plugin_class(profile, instance_id=plugin.id)
            self.addCleanup(restored.detach)
            restored.from_xml(xml)
            self.assertTrue(restored._panels_installed)
            self.assertEqual(restored.triggers[name].mode, "Default")
            restored.service = Mock()
            restored.service.trigger.return_value = True
            self.assertTrue(restored.triggers[name].execute())
            restored.service.trigger.assert_called_once_with("landing", 250)
            self.assertFalse(ActionPlugins().is_action_available(MapToStarCitizen))

    def test_receiver_stops_after_last_plugin_instance_releases_it(self):
        from PySide6 import QtWidgets

        self.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication(["sc-plugin-lifecycle", "-platform", "offscreen"])
        with (
            patch.object(StarCitizenClient, "instance", None),
            patch.object(telemetry, "telemetry_enabled", return_value=False),
        ):
            client = telemetry.acquire_client()
            self.addCleanup(client.close)
            self.assertIs(telemetry.acquire_client(), client)
            telemetry.release_client(client)
            self.assertFalse(client._closed.is_set())
            telemetry.release_client(client)
            self.assertTrue(client._closed.is_set())
            self.assertIsNone(StarCitizenClient.instance)

            replacement = telemetry.acquire_client()
            self.assertIsNot(replacement, client)
            telemetry.release_client(replacement)

    def test_profile_load_converts_native_mappings_with_modes_to_plugin(self):
        from lxml import etree
        from PySide6 import QtWidgets
        from gremlin import base_profile, config, delivered_plugins, event_handler, joystick_handling, shared_state, user_plugin
        from gremlin.ui.user_plugin_management import PluginDeviceTab, PluginMappingDialog, load_plugin_instance

        self.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication(["sc-plugin-migration", "-platform", "offscreen"])
        settings = config.Configuration()
        button = telemetry.INPUTS[("gear", "deployed")].button
        root = etree.Element("profile", version="18", start_mode="Default", default_mode="Default", guid="844f3b9f422942e5b849855dd1cccd20")
        modes = etree.SubElement(root, "modes")
        etree.SubElement(modes, "mode", name="Default")
        etree.SubElement(modes, "mode", name="Flight", inherit="Default")
        devices = etree.SubElement(root, "devices")
        device = etree.SubElement(devices, "device", {
            "name": "Star Citizen", "type": "star-citizen", "device-guid": str(shared_state.star_citizen_tab_guid),
        })
        for name in ("Default", "Flight"):
            item = etree.SubElement(etree.SubElement(device, "mode", name=name), "star-citizen", id=str(button))
            container = etree.SubElement(item, "container", type="basic")
            etree.SubElement(etree.SubElement(container, "action-set"), "noop")
        with (
            tempfile.TemporaryDirectory() as folder,
            patch.object(joystick_handling, "_joystick_initialized", True),
            patch.object(shared_state, "current_profile", None),
            patch.object(telemetry, "telemetry_enabled", return_value=False),
        ):
            joystick_handling.registerSpecialDevices()
            path = Path(folder) / "profile.xml"
            etree.ElementTree(root).write(path, xml_declaration=True, encoding="utf-8")
            old = path.read_bytes()
            profile = shared_state.current_profile = base_profile.Profile()
            profile.from_xml(str(path))
            self.assertEqual(path.with_suffix(".xml.v18").read_bytes(), old)
            self.assertEqual(etree.parse(path).getroot().get("version"), "19")
            self.assertEqual(len(profile.plugins), 1)
            entry = profile.plugins[0]
            self.assertEqual(entry.file_name, user_plugin.resolve_plugin_path(delivered_plugins.STAR_CITIZEN))
            self.assertIsNone(profile.getDeviceNode(shared_state.star_citizen_tab_guid))
            instance = entry.instances[0]
            load_plugin_instance(instance)
            self.addCleanup(instance.unload_plugin_module)
            plugin = instance.plugin_module
            mapped = [item for item in plugin.model if item.hasContainers]
            self.assertEqual([item.profile_mode for item in mapped], ["Default", "Flight"])
            self.assertEqual([item.containers[0].action_sets[0][0].tag for item in mapped], ["noop", "noop"])
            self.assertTrue(all(item.input_type == InputType.JoystickButton for item in mapped))
            events = []
            record_event = events.append
            listener = event_handler.EventListener()
            listener.virtual_event.connect(record_event)
            try:
                with patch.object(shared_state, "runtime_mode", "Flight"), patch.object(shared_state, "is_running", True):
                    self.assertEqual(plugin._mapped_key(button), f"telemetry:{button}:Flight")
                    plugin._handle_input(SimpleNamespace(identifier=button, is_pressed=True, extra_data={"state": "deployed"}))
                    shared_state.runtime_mode = "Default"
                    plugin._handle_input(SimpleNamespace(identifier=button, is_pressed=False, extra_data={"state": "deployed"}))
            finally:
                listener.virtual_event.disconnect(record_event)
            self.assertEqual([(event.identifier, event.is_pressed) for event in events], [(mapped[1].input_id, True), (mapped[1].input_id, False)])
            self.assertEqual(events[0].extra_data["state"], "deployed")
            dialog = PluginMappingDialog(plugin)
            tab = PluginDeviceTab(plugin)
            self.assertEqual(list(dialog.model), list(tab.inputItemListModel))
            dialog.reject()
            tab._cleanup_ui()
            self.assertEqual(entry.to_xml().get("file-name"), delivered_plugins.STAR_CITIZEN)


class StarCitizenSchemaTests(unittest.TestCase):
    def test_extract_catalog_and_decode_version_specific_inputs(self):
        schema = make_game_schema(boost=True, idle=True)
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "StarCitizen.exe"
            path.write_bytes(b"MZ\0" + b"\0".join(file.SerializeToString() for file in schema.file) + b"\0")
            catalog = build_catalog(read_executable(path))

        self.assertEqual(catalog.held["lights"], telemetry.HELD_INPUTS["lights"])
        self.assertEqual(catalog.inputs["lights", "off"], telemetry.INPUTS["lights", "off"])
        boost = catalog.inputs["vehicle/boost", "engaged"]
        other_build = build_catalog(make_game_schema(lights=False, boost=True).SerializeToString())
        self.assertEqual(other_build.inputs["vehicle/boost", "engaged"], boost)
        self.assertNotIn(telemetry.HELD_INPUTS["lights"].button, other_build.buttons)
        self.assertNotIn(("vehicle/boost", "idle"), other_build.inputs)

        tracker = telemetry.StateChanges(catalog)
        frame = catalog.frame_class()
        frame.vehicle.state.class_name = "test-ship"
        frame.vehicle.state.boost = 2
        self.assertEqual(tracker.update(frame, 0), [])
        self.assertEqual(tracker.snapshot()[1], {"lights": "off", "vehicle/boost": "idle"})
        frame.vehicle.state.boost = 1
        # The bundled decoder retains unknown fields for the game-build decoder.
        wire = protocol.TelemetryFrame.FromString(frame.SerializeToString()).SerializeToString()
        transitions = tracker.update(catalog.frame_class.FromString(wire), 0.1)
        self.assertIn((boost, "idle", "engaged"), transitions)

    def test_executable_without_a_schema_cannot_refresh(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "StarCitizen.exe"
            path.write_bytes(b"MZ\0")
            with self.assertRaisesRegex(ValueError, "contains no telemetry schema"):
                read_executable(path)

    def test_binding_schemas_follow_the_selected_archive(self):
        from gremlin.ui.star_citizen.bindings import (
            DefaultBinding,
            load_mapping_schema,
            read_default_bindings,
            save_mapping_schema,
        )

        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            for edition, key in (("LIVE", "j"), ("EPTU", "ralt+k")):
                build = root / edition
                build.mkdir()
                archive = build / "Data.p4k"
                with zipfile.ZipFile(archive, "w", compression=zipfile.ZIP_DEFLATED) as pak:
                    pak.writestr(
                        "Data/Libs/Config/defaultProfile.xml",
                        f'<profile><actionmap name="flight"><action name="landing" keyboard="{key}">'
                        '<joystick input="js2_button7"/></action><action name="tilt"/></actionmap></profile>',
                    )
                save_mapping_schema(root / f"{edition}.json", archive, read_default_bindings(archive))
            live_source, live = load_mapping_schema(root / "LIVE.json")
            eptu_source, eptu = load_mapping_schema(root / "EPTU.json")
            self.assertEqual(Path(live_source).parent.name, "LIVE")
            self.assertEqual(Path(eptu_source).parent.name, "EPTU")
            self.assertIn(DefaultBinding("flight", "landing", "keyboard", "j"), live)
            self.assertIn(DefaultBinding("flight", "landing", "keyboard", "ralt+k"), eptu)
            self.assertIn(DefaultBinding("flight", "landing", "joystick", "js2_button7"), eptu)
            self.assertIn(DefaultBinding("flight", "tilt", "unbound", ""), eptu)

    def test_installation_picker_supports_a_build_folder_and_a_shared_library(self):
        from PySide6 import QtWidgets

        from gremlin.ui.star_citizen.installation import choose_build_file

        with tempfile.TemporaryDirectory() as folder:
            cache = Path(folder)
            library = cache / "StarCitizen"
            for name in ("LIVE", "PTU"):
                build = library / name
                (build / "Bin64").mkdir(parents=True)
                (build / "Bin64" / "StarCitizen.exe").touch()
                (build / "Data.p4k").touch()
            live = library / "LIVE"
            ptu = library / "PTU"
            executable = Path("Bin64/StarCitizen.exe")
            with patch.object(QtWidgets.QFileDialog, "getExistingDirectory", return_value=str(live)) as browse:
                self.assertEqual(choose_build_file(None, executable, str(ptu / executable)), live / executable)
                self.assertEqual(browse.call_args.args[2], str(ptu))
            with (
                patch.object(QtWidgets.QFileDialog, "getExistingDirectory", return_value=str(cache)),
                patch.object(
                    QtWidgets.QInputDialog, "getItem", return_value=(str(ptu.relative_to(cache)), True),
                ) as select,
            ):
                self.assertEqual(choose_build_file(None, "Data.p4k"), ptu / "Data.p4k")
                self.assertEqual(select.call_args.args[3], [str(live.relative_to(cache)), str(ptu.relative_to(cache))])
                self.assertEqual(choose_build_file(None, executable, str(ptu / executable)), ptu / executable)
                self.assertEqual(select.call_args.args[4], 1)


class StarCitizenTelemetryTests(unittest.TestCase):
    def test_custom_port_takes_precedence_over_loopback_address(self):
        settings = {telemetry.PORT_ENVIRONMENT: " 12942 ", telemetry.ADDRESS_ENVIRONMENT: "[::1]:2943"}
        with patch.object(telemetry, "_game_environment", side_effect=settings.get) as lookup:
            self.assertEqual(telemetry.telemetry_address(), "127.0.0.1:12942")
        lookup.assert_called_once_with(telemetry.PORT_ENVIRONMENT)

    def test_address_without_port_uses_default_port_on_requested_host(self):
        for address, host in (("127.0.0.1", "127.0.0.1"), (" LOCALHOST ", "localhost"), ("[::1]", "[::1]"), ("::1", "[::1]")):
            with self.subTest(address=address):
                settings = {telemetry.ADDRESS_ENVIRONMENT: address}
                with patch.object(telemetry, "_game_environment", side_effect=settings.get):
                    self.assertEqual(telemetry.telemetry_address(), f"{host}:2942")

    def test_missing_or_invalid_port_falls_back_to_address_then_default(self):
        for port in (None, "", "0", "65536", "²", "not a port"):
            for address, expected in (("[::1]:2943", "[::1]:2943"), ("192.0.2.1:2943", "127.0.0.1:2942")):
                with self.subTest(port=port, address=address):
                    settings = {telemetry.PORT_ENVIRONMENT: port, telemetry.ADDRESS_ENVIRONMENT: address}
                    with patch.object(telemetry, "_game_environment", side_effect=settings.get):
                        self.assertEqual(telemetry.telemetry_address(), expected)

    def make_vehicle(self, gear=1):
        frame = protocol.TelemetryFrame()
        state = frame.vehicle.state
        state.class_name = "test-ship"
        state.flight.state.gear = gear
        state.power.main = True
        state.power.engines = True
        return frame

    def test_gear_changes_emit_both_the_change_and_destination_address(self):
        tracker = telemetry.StateChanges()
        frame = self.make_vehicle()
        self.assertEqual(tracker.update(frame, 0), [])
        frame.vehicle.state.flight.state.gear = 3

        transitions = tracker.update(frame, 0.1)
        self.assertEqual(
            [(item.button, item.address, before, after) for item, before, after in transitions],
            [
                (1, "/star-citizen/gear/changed", "retracted", "deployed"),
                (4, "/star-citizen/gear/deployed", "retracted", "deployed"),
            ],
        )
        self.assertEqual(tracker.update(frame, 0.2), [])

    def test_optional_data_does_not_fabricate_state_changes(self):
        tracker = telemetry.StateChanges()
        frame = self.make_vehicle()
        frame.vehicle.state.flight.state.transformation = 3
        tracker.update(frame, 0)
        frame.vehicle.state.flight.state.ClearField("transformation")
        self.assertEqual(tracker.update(frame, 0.1), [])
        frame.vehicle.state.flight.state.transformation = 1
        self.assertEqual(
            [item.address for item, _, _ in tracker.update(frame, 0.2)],
            ["/star-citizen/wings/changed", "/star-citizen/wings/retracted"],
        )

    def test_vehicle_loss_and_switch_baseline_without_pulsing(self):
        tracker = telemetry.StateChanges()
        self.assertIsNone(tracker.snapshot())
        self.assertEqual(tracker.update(self.make_vehicle(), 0), [])
        first_snapshot = tracker.snapshot()
        self.assertEqual(first_snapshot[1]["gear"], "retracted")
        self.assertEqual(tracker.update(protocol.TelemetryFrame(), 3), [])
        self.assertIsNone(tracker.snapshot())
        frame = self.make_vehicle(gear=3)
        self.assertEqual(tracker.update(frame, 3.1), [])
        self.assertEqual(tracker.snapshot()[1]["gear"], "deployed")
        self.assertEqual(first_snapshot[1]["gear"], "retracted")
        frame.vehicle.state.class_name = "next-ship"
        frame.vehicle.state.flight.state.gear = 1
        self.assertEqual(tracker.update(frame, 3.2), [])
        self.assertEqual(tracker.snapshot()[0][1], "next-ship")

    def test_engine_loss_changes_derived_flight_ready(self):
        tracker = telemetry.StateChanges()
        frame = self.make_vehicle()
        tracker.update(frame, 0)
        frame.vehicle.state.power.engines = False
        addresses = {item.address for item, _, _ in tracker.update(frame, 0.1)}
        self.assertIn("/star-citizen/engines/off", addresses)
        self.assertIn("/star-citizen/flight-ready/off", addresses)

    def test_held_inputs_follow_stable_values_and_clear_after_vehicle_loss(self):
        tracker = telemetry.StateChanges()
        frame = self.make_vehicle(gear=3)
        flight = frame.vehicle.state.flight.state
        flight.vtol = 1
        gear, vtol, engines = (telemetry.HELD_INPUTS[key].button for key in ("gear", "vtol", "engines"))
        self.assertEqual(gear, 61)  # Keep the original held gear mapping ID.
        self.assertEqual(tracker.update(frame, 0), [])
        self.assertEqual(tracker.held_buttons & {gear, vtol, engines}, {gear, engines})

        flight.gear = 4
        flight.vtol = 2
        tracker.update(frame, 0.1)
        self.assertEqual(tracker.held_buttons & {gear, vtol, engines}, {gear, engines})

        flight.gear = 1
        flight.vtol = 3
        frame.vehicle.state.power.engines = False
        tracker.update(frame, 0.2)
        self.assertEqual(tracker.held_buttons & {gear, vtol, engines}, {vtol})
        tracker.update(protocol.TelemetryFrame(), 3)
        self.assertFalse(tracker.held_buttons)

    def test_additional_power_fields_supply_held_inputs_and_transition_pulses(self):
        tracker = telemetry.StateChanges()
        frame = self.make_vehicle()
        power = frame.vehicle.state.power
        fields = ("shields", "coolers", "life-support", "gravity-generators", "sensors")
        button_ids = {telemetry.HELD_INPUTS[field].button for field in fields}
        power.shield_generators = True
        tracker.update(frame, 0)
        self.assertFalse(tracker.held_buttons & button_ids)

        power.shield_emitters = True
        for field in fields[1:]:
            setattr(power, field.replace("-", "_"), True)
        transitions = tracker.update(frame, 0.1)
        self.assertEqual(tracker.held_buttons & button_ids, button_ids)
        self.assertTrue({telemetry.INPUTS[field, "on"] for field in fields}.issubset(
            {item for item, _, _ in transitions}
        ))
        self.assertEqual(tracker.update(frame, 0.2), [])

        power.shield_generators = False
        for field in fields[1:]:
            setattr(power, field.replace("-", "_"), False)
        transitions = tracker.update(frame, 0.3)
        self.assertFalse(tracker.held_buttons & button_ids)
        self.assertTrue({telemetry.INPUTS[field, "off"] for field in fields}.issubset(
            {item for item, _, _ in transitions}
        ))

    def test_deployment_transitions_have_individual_mappable_inputs(self):
        tracker = telemetry.StateChanges()
        frame = self.make_vehicle()
        flight = frame.vehicle.state.flight.state
        flight.vtol = 1
        self.assertEqual(tracker.update(frame, 0), [])

        flight.gear = 2
        flight.vtol = 2
        transitions = tracker.update(frame, 0.1)
        self.assertEqual(
            [item.address for item, _, _ in transitions],
            ["/star-citizen/gear/changed", "/star-citizen/gear/deploying",
             "/star-citizen/vtol/changed", "/star-citizen/vtol/deploying"],
        )

        flight.gear = 3
        flight.vtol = 3
        frame.vehicle.state.power.engines = False
        transitions = tracker.update(frame, 0.2)
        self.assertEqual(
            [item for item, _, _ in transitions if item.field in ("gear", "vtol", "engines")],
            [telemetry.INPUTS[key] for key in (
                ("gear", "changed"), ("gear", "deployed"), ("vtol", "changed"),
                ("vtol", "deployed"), ("engines", "changed"), ("engines", "off"),
            )],
        )


class StarCitizenInputTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PySide6.QtWidgets import QApplication

        from gremlin import base_profile, joystick_handling, shared_state
        from gremlin.config import Configuration

        cls.app = QApplication.instance() or QApplication([])
        config = Configuration()
        for override in (patch.dict(config._data, {"star_citizen_telemetry_schema": {}}), patch.object(config, "save")):
            override.start()
            cls.addClassCleanup(override.stop)
        joystick_handling.registerSpecialDevices()
        joystick_handling._joystick_initialized = True
        cls.device = joystick_handling.getDevice(shared_state.star_citizen_tab_guid)

    def setUp(self):
        from gremlin import base_profile, shared_state
        from gremlin.ui.star_citizen.tab import prepare_inputs

        self.profile = base_profile.Profile()
        self.mode = self.profile.get_default_mode()
        self.guid = self.device.device_guid
        current_profile = patch.object(shared_state, "current_profile", self.profile)
        current_profile.start()
        self.addCleanup(current_profile.stop)
        prepare_inputs(self.device, self.profile, self.mode)
        self.item = self.profile.devices[self.guid].modes[self.mode].getInputItem(InputType.StarCitizen, 1)

    def test_configure_dialog_centers_on_first_open_and_remembers_the_folder_and_position(self):
        from PySide6 import QtCore, QtWidgets

        from gremlin import shared_state, util
        from gremlin.config import Configuration
        from gremlin.ui.star_citizen.tab import StarCitizenConfigurationDialog, StarCitizenDeviceTabWidget

        config = Configuration()
        source = Path("C:/RSI cache/StarCitizen/PTU/Bin64/StarCitizen.exe")
        main_window = QtWidgets.QMainWindow()
        main_window.setGeometry(80, 65, 640, 450)
        with (
            patch.dict(config._data, {"star_citizen_telemetry_schema": {}, "window_geo_loc": {}, "window_geo_size": {}}),
            patch.object(config, "save"),
            patch.object(shared_state, "ui", main_window),
            patch.object(telemetry.StarCitizenClient, "instance", None),
            patch.object(telemetry, "telemetry_enabled", return_value=False),
            patch("gremlin.ui.star_citizen.tab.choose_build_file", return_value=source),
        ):
            tab = StarCitizenDeviceTabWidget(self.device, self.profile, self.mode, parent=main_window)
            configure, = [button for button in tab.findChildren(QtWidgets.QPushButton) if button.text() == "Configure…"]
            main_window.show()
            try:
                def first_open(dialog):
                    dialog.show()
                    self.app.processEvents()
                    self.assertEqual(dialog.frameGeometry().center(), main_window.frameGeometry().center())
                    self.assertFalse(dialog._refresh_button.isEnabled())
                    dialog._browse_button.click()
                    self.assertEqual(config.star_citizen_telemetry_schema["installation_folder"], str(source.parent.parent))
                    self.assertEqual(dialog._folder.text(), str(source.parent.parent))
                    dialog._refresh_button.click()
                    dialog.move(110, 120)
                    dialog.reject()

                def reopen(dialog):
                    dialog.show()
                    self.app.processEvents()
                    self.assertEqual(dialog.frameGeometry().topLeft(), QtCore.QPoint(110, 120))
                    self.assertEqual(dialog._folder.text(), str(source.parent.parent))
                    dialog.reject()

                with (
                    patch.object(tab, "_refresh_telemetry") as refresh,
                    patch.object(StarCitizenConfigurationDialog, "exec", first_open),
                ):
                    configure.click()
                    refresh.assert_called_once_with(source)
                with patch.object(StarCitizenConfigurationDialog, "exec", reopen):
                    configure.click()
            finally:
                tab._service.close()
                util.delete_widget(tab)
                main_window.deleteLater()

    def test_mapper_refresh_keeps_or_removes_unavailable_mappings_by_confirmation(self):
        from PySide6 import QtWidgets

        from container_plugins.basic import BasicContainer
        from gremlin import shared_state, util
        from gremlin.config import Configuration
        from gremlin.ui.star_citizen import update_button_summary
        from gremlin.ui.star_citizen.tab import StarCitizenDeviceTabWidget, prepare_inputs

        self.profile.add_mode("Flight", emit=False)
        prepare_inputs(self.device, self.profile, self.mode)
        device_node = self.profile.getDeviceNode(self.guid)
        old_id = telemetry.HELD_INPUTS["lights"].button
        for mode in (self.mode, "Flight"):
            item = device_node.modes[mode].getInputItem(InputType.StarCitizen, old_id)
            item.containers.append(BasicContainer(item))

        schema = make_game_schema(lights=False, boost=True).SerializeToString()
        catalog = build_catalog(schema)
        config = Configuration()
        with (
            patch.dict(config._data),
            patch.object(config, "save"),
            patch.object(shared_state, "is_running", False),
            patch.object(telemetry.StarCitizenClient, "instance", None),
            patch.object(telemetry, "telemetry_enabled", return_value=False),
            patch.object(QtWidgets.QMessageBox, "exec", return_value=QtWidgets.QMessageBox.StandardButton.No) as confirm,
        ):
            tab = StarCitizenDeviceTabWidget(self.device, self.profile, self.mode)
            try:
                tab._apply_schema("StarCitizen.exe", None, None, "No schema")
                confirm.assert_not_called()
                self.assertIn(old_id, self.device.get_button_input_ids())

                tab._apply_schema("StarCitizen.exe", schema, catalog, "")
                self.assertEqual(set(self.device.get_button_input_ids()), set(catalog.buttons))
                self.assertEqual(tab.model.rows(), len(catalog.buttons))
                for mode in (self.mode, "Flight"):
                    item = device_node.modes[mode].getInputItem(InputType.StarCitizen, old_id)
                    self.assertTrue(item.hasContainers)

                confirm.return_value = QtWidgets.QMessageBox.StandardButton.Yes
                tab._apply_schema("StarCitizen.exe", schema, catalog, "")
                for mode in (self.mode, "Flight"):
                    self.assertIsNone(device_node.modes[mode].getInputItem(InputType.StarCitizen, old_id))
                self.assertEqual(confirm.call_count, 2)
                self.assertEqual(config.star_citizen_telemetry_schema["descriptor"], schema.hex())
            finally:
                tab._service.close()
                util.delete_widget(tab)
                update_button_summary(self.device, telemetry.BUTTONS)

    def test_default_mapping_generates_keyboard_mouse_and_virtual_actions(self):
        from dinput import DeviceSummary
        from gremlin.input_item import InputItem
        from gremlin.types import DeviceType, VjoyAction
        from gremlin.ui.star_citizen.bindings import DefaultBinding
        from gremlin.ui.star_citizen.mapping import default_mapping_container

        mode = self.profile.getDeviceNode(self.guid).modes[self.mode]
        axis = InputItem(mode, input_type=InputType.JoystickAxis, input_id=1)
        device = DeviceSummary()
        device.device_type = DeviceType.VJoy
        device.vjoy_id = 2

        chord = DefaultBinding("flight", "landing", "keyboard", "k+ralt")
        keyboard_action, = default_mapping_container(self.item, chord).getActions()
        self.assertEqual(keyboard_action.tag, "map-to-keyboard-ex")
        self.assertEqual([key.lookup_name.casefold() for key in keyboard_action.keys], ["rightalt", "k"])

        mouse_action, = default_mapping_container(axis, DefaultBinding("flight", "yaw", "mouse", "maxis_x")).getActions()
        self.assertTrue(mouse_action.motion_input)
        self.assertEqual(mouse_action.direction, 90)

        with patch("gremlin.ui.star_citizen.mapping._matching_virtual_devices", return_value=[device]):
            binding = DefaultBinding("flight", "landing", "joystick", "js2_button7")
            button_action, = default_mapping_container(self.item, binding, device).getActions()
            self.assertIs(button_action.virtual_device, device)
            self.assertEqual(button_action.action_mode, VjoyAction.VJoyButton)
            self.assertEqual(button_action.get_input_id(), 7)

            binding = DefaultBinding("flight", "roll", "joystick", "js2_rotz")
            axis_action, = default_mapping_container(axis, binding, device).getActions()
            self.assertEqual(axis_action.action_mode, VjoyAction.VJoyAxis)
            self.assertEqual(axis_action.get_input_id(), 6)

    def test_refresh_game_actions_emits_dropdown_update_for_same_connection(self):

        with patch.object(telemetry, "telemetry_enabled", return_value=False):
            client = StarCitizenClient.klass()
        self.addCleanup(client.close)
        channel = Mock()
        client._channel = channel
        changed = Mock()
        client.actions_changed.connect(changed)
        reply = protocol.ActionList()
        reply.actions.add(action_name="landing", holdable=True)
        channel.unary_unary.return_value.return_value = reply
        client._discover_actions(channel)
        self.assertEqual(client.action_names(), ["landing"])
        reply.actions[0].action_name = "lights"
        client._discover_actions(channel)
        self.assertEqual(client.action_names(), ["lights"])
        self.assertEqual(changed.call_count, 2)
        channel.unary_unary.assert_called_with(
            protocol.SERVICE + "ListTriggerableActions", response_deserializer=protocol.ActionList.FromString,
        )

    def test_add_default_mapping_button_inserts_a_container_from_the_profile_schema(self):
        from PySide6 import QtWidgets

        from action_plugins.map_to_star_citizen import MapToStarCitizen, MapToStarCitizenWidget
        from container_plugins.basic import BasicContainer
        from gremlin import shared_state, util
        from gremlin.input_item import InputItemMappingWidget
        from gremlin.ui.star_citizen.bindings import DefaultBinding, save_mapping_schema
        from gremlin.ui.star_citizen.mapping import DefaultMappingDialog

        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "EPTU.bindings.json"
            save_mapping_schema(path, Path(folder) / "Data.p4k", (DefaultBinding("flight", "landing", "keyboard", "n"),))
            self.profile.setProfileFile(str(Path(folder) / "flight.xml"))
            self.profile.settings.star_citizen_mapping_schema = path.name
            settings_xml = self.profile.settings.to_xml()
            self.profile.settings.from_xml(settings_xml)
            self.assertEqual(self.profile.settings.star_citizen_mapping_schema, path.name)

            container = BasicContainer(self.item)
            action = MapToStarCitizen(container)
            container.add_action(action)
            self.item.containerModel.addContainer(container)
            mapping = InputItemMappingWidget(self.item)

            def pick_default(dialog):
                self.assertEqual(dialog.selected_binding.control, "n")
                dialog._add()
                return dialog.result()

            with (
                patch("action_plugins.map_to_star_citizen._get_enabled_device", return_value=None),
                patch.object(shared_state, "is_running", False),
                patch.object(DefaultMappingDialog, "exec", pick_default),
            ):
                widget = MapToStarCitizenWidget(action, parent=mapping)
                try:
                    button = next(
                        child for child in widget.findChildren(QtWidgets.QPushButton)
                        if child.text() == "Add Default Mapping…"
                    )
                    button.click()
                    self.app.processEvents()
                    self.assertEqual(len(self.item.containers), 2)
                    mapped, = self.item.containers[1].getActions()
                    self.assertEqual(mapped.tag, "map-to-keyboard-ex")
                    self.assertEqual(mapped.keys[0].lookup_name.casefold(), "n")
                finally:
                    util.delete_widget(mapping)

    def test_profile_round_trip_preserves_the_action_and_input_type(self):
        from lxml import etree

        from action_plugins.map_to_star_citizen import MapToStarCitizen
        from container_plugins.basic import BasicContainer
        from gremlin import base_profile, shared_state
        from gremlin.ui.star_citizen.tab import StarCitizenInputItemModel

        self.assertEqual(InputType.from_string(InputType.to_string(InputType.StarCitizen)), InputType.StarCitizen)
        self.assertEqual(InputType.to_display_name(InputType.StarCitizen), "Star Citizen")
        self.assertEqual(self.item.getInputType(), InputType.JoystickButton)
        model = StarCitizenInputItemModel(self.profile, self.guid, self.mode)
        model.refresh()
        self.assertEqual(model.rows(), len(telemetry.BUTTONS))
        self.assertEqual(model.getInputItemAt(0).input_id, telemetry.HELD_INPUTS["gear"].button)
        settings = self.profile.settings
        settings.setInputTypeVisibleDevice(self.device, InputType.StarCitizen, False)
        model.refresh()
        self.assertEqual(model.rowCount(), 0)
        settings.setDeviceDefault(self.device)
        model.refresh()
        self.assertEqual(model.rowCount(), len(telemetry.BUTTONS))

        container = BasicContainer(self.item)
        action = MapToStarCitizen(container)
        action.action_name = "test_action"
        container.add_action(action)
        self.item.containers.append(container)
        self.assertFalse(self.profile.empty())

        xml = self.profile.to_xml()
        self.assertIsNotNone(etree.fromstring(xml).find(".//mode/star-citizen[@id='1']"))
        loaded = base_profile.Profile()
        with patch.object(shared_state, "current_profile", loaded):
            loaded.from_xml(xml, fname_is_xml=True)
        item = loaded.devices[self.guid].modes[self.mode].getInputItem(InputType.StarCitizen, 1)
        self.assertEqual(item.containers[0].action_sets[0][0].action_name, "test_action")

    def test_last_input_selection_uses_the_numbered_telemetry_input(self):
        from gremlin import shared_state
        from gremlin.config import Configuration
        from gremlin.types import DeviceType

        config = Configuration()
        with patch.dict(shared_state.device_type_map, {self.guid: DeviceType.StarCitizen}):
            self.assertEqual(config._get_input_id(self.guid, None), (InputType.StarCitizen, 1, 1))
            self.assertEqual(config._get_input_id(self.guid, "4"), (InputType.StarCitizen, 4, 4))

        saved = {"last_input": {self.device.device_id: ["star-citizen", "4"]}}
        with patch.object(config, "_profile_data", saved):
            self.assertEqual(config.get_last_input(self.guid), (self.device.device_id, InputType.StarCitizen, 4))

    def test_telemetry_pulse_reaches_a_registered_button_callback(self):
        from gremlin import shared_state
        from gremlin.event_handler import Event, EventHandler

        with patch.object(telemetry, "telemetry_enabled", return_value=False):
            service = StarCitizenClient.klass()
        self.addCleanup(service.close)
        handler = EventHandler()
        self.addCleanup(handler.clear)
        event = Event(event_type=InputType.StarCitizen, device_guid=self.guid, identifier=1)
        handler.registerInputItem(self.mode, self.item)
        received = []
        handler.addCallback(self.guid, self.mode, event, received.append)
        service._listener.joystick_event.connect(handler.execute_event)
        self.addCleanup(service._listener.joystick_event.disconnect, handler.execute_event)

        service._profile_started()
        with patch.object(shared_state, "is_running", True), patch.object(shared_state, "runtime_mode", self.mode):
            service._emit_inputs(service._activation, [(telemetry.BUTTONS[1], "retracted", "deployed")], frozenset())
        self.assertEqual(
            [(event.event_type, event.getInputType(), event.identifier, event.is_pressed) for event in received],
            [
                (InputType.StarCitizen, InputType.JoystickButton, 1, True),
                (InputType.StarCitizen, InputType.JoystickButton, 1, False),
            ],
        )


    def test_held_inputs_emit_only_edges_and_report_their_pressed_state(self):
        from gremlin import joystick_handling, shared_state

        with patch.object(telemetry, "telemetry_enabled", return_value=False):
            service = StarCitizenClient.klass()
        self.addCleanup(service.close)
        gear, engines = (telemetry.HELD_INPUTS[key].button for key in ("gear", "engines"))
        received = []

        def record(event):
            pressed = joystick_handling.get_button(self.guid, event.identifier)
            received.append((event.identifier, event.is_pressed, pressed))

        service._listener.joystick_event.connect(record)
        self.addCleanup(service._listener.joystick_event.disconnect, record)
        service._profile_started()
        activation = service._activation
        with patch.object(shared_state, "is_running", True), patch.object(StarCitizenClient, "instance", service):
            service._emit_inputs(activation, [], {gear, engines})
            self.assertTrue(joystick_handling.get_button(self.guid, gear))
            self.assertTrue(joystick_handling.get_button(self.guid, engines))
            service._emit_inputs(activation, [], {gear, engines})
            service._emit_inputs(activation, [], {gear})
            service._emit_inputs(activation, [], set())
            self.assertFalse(joystick_handling.get_button(self.guid, gear))
        self.assertEqual(received, [(gear, True, True), (engines, True, True), (engines, False, False), (gear, False, False)])


    def test_gear_rows_show_live_input_state_with_profile_stopped(self):
        from gremlin import shared_state
        from gremlin.config import Configuration
        from gremlin.types import VerboseMode
        from gremlin.ui.star_citizen.tab import StarCitizenInputItemWidget
        from gremlin.ui.ui_common import QButtonStateWidget

        with patch.object(telemetry, "telemetry_enabled", return_value=False):
            service = StarCitizenClient.klass()
        self.addCleanup(service.close)
        held = telemetry.HELD_INPUTS["gear"].button
        held_item = self.profile.devices[self.guid].modes[self.mode].getInputItem(InputType.StarCitizen, held)

        def is_lit(row):
            return row.button_repeater_widget._last_state_value

        with patch.dict(Configuration()._data, {"verbose_mode": VerboseMode.NotSet, "show_input_axis": True}):
            changed_row = StarCitizenInputItemWidget(self.item, 0, service)
            held_row = StarCitizenInputItemWidget(held_item, 1, service)
        self.addCleanup(changed_row.deleteLater)
        self.addCleanup(held_row.deleteLater)
        self.assertTrue(changed_row._current.isHidden())
        self.assertIsInstance(changed_row.button_repeater_widget, QButtonStateWidget)
        self.assertIs(changed_row._repeater_container_widget.widget(), changed_row.button_repeater_widget)

        frames = []
        for gear in (1, 3, 1):
            frame = protocol.TelemetryFrame()
            frame.vehicle.state.class_name = "test-ship"
            frame.vehicle.state.flight.state.gear = gear
            frames.append(frame)

        observed = []

        def stream(_request):
            for frame in frames:
                yield frame
                self.app.processEvents()
                observed.append((is_lit(changed_row), is_lit(held_row)))
                if changed_row._pulse_timer.isActive():
                    changed_row._pulse_timer.stop()
                    changed_row._pulse_timer.timeout.emit()
                    self.assertFalse(is_lit(changed_row))

        channel = Mock()
        channel.unary_unary.return_value.return_value = protocol.ActionList()
        channel.unary_stream.return_value.side_effect = stream
        runtime_callback = Mock()
        service._listener.joystick_event.connect(runtime_callback)
        self.addCleanup(service._listener.joystick_event.disconnect, runtime_callback)
        with (
            patch.object(shared_state, "is_running", False),
            patch("grpc.insecure_channel", return_value=channel),
            patch.object(telemetry, "_wait_for_channel", return_value=True),
            patch.object(service._closed, "wait", side_effect=lambda delay: service._closed.set()),
        ):
            service._read_telemetry()
            self.app.processEvents()

        self.assertEqual(observed, [(False, False), (True, True), (True, False)])
        runtime_callback.assert_not_called()

    def test_removed_row_ignores_telemetry_and_config_changes(self):
        from gremlin import util
        from gremlin.config import Configuration
        from gremlin.types import VerboseMode
        from gremlin.ui.star_citizen.tab import StarCitizenInputItemWidget

        with patch.object(telemetry, "telemetry_enabled", return_value=False):
            service = StarCitizenClient.klass()
        self.addCleanup(service.close)
        config = Configuration()

        with patch.dict(config._data, {"verbose": True, "verbose_mode": VerboseMode.StarCitizen}):
            row = StarCitizenInputItemWidget(self.item, 0, service)
            field = row.definition.field
            service._set_snapshot((("test-ship", ""), {field: "test-value"}))
            self.assertEqual(row._current.text(), "Current value  test value")
            service.input_preview_changed.emit({row.definition.button}, set())
            self.assertTrue(row._pulse_timer.isActive())

            util.delete_widget(row)
            with patch("sys.excepthook") as excepthook:
                service._set_snapshot((("test-ship", ""), {field: "new-value"}))
                config.changed.emit("verbose_mode", VerboseMode.StarCitizen)
            excepthook.assert_not_called()
            self.assertFalse(row._pulse_timer.isActive())
            service.input_preview_changed.emit({row.definition.button}, set())
            self.assertFalse(row._pulse_timer.isActive())

    def test_telemetry_highlights_one_visible_input_only_when_enabled(self):
        from gremlin import shared_state
        from gremlin.config import Configuration

        with patch.object(telemetry, "telemetry_enabled", return_value=False):
            service = StarCitizenClient.klass()
        self.addCleanup(service.close)

        selected = Mock()
        service._listener.button_state_change.connect(selected)
        self.addCleanup(service._listener.button_state_change.disconnect, selected)
        changed = telemetry.INPUTS["gear", "changed"]
        destination = telemetry.INPUTS["gear", "deployed"]
        held = telemetry.HELD_INPUTS["gear"]
        transitions = [(item, "deploying", "deployed") for item in (changed, destination)]
        config = Configuration()
        with (
            patch.object(shared_state, "is_running", False),
            patch.object(shared_state, "is_highlighting_suspended", return_value=False),
            patch.dict(config._data, {"highlight_device": True, "highlight_input_buttons": True}),
        ):
            service._handle_telemetry_inputs(None, [], frozenset({held.button}))
            selected.assert_not_called()

            service._handle_telemetry_inputs(None, transitions, frozenset({held.button}))
            selected.assert_called_once()
            event = selected.call_args.args[0]
            self.assertEqual((event.event_type, event.identifier, event.is_pressed), (InputType.StarCitizen, destination.button, True))

            selected.reset_mock()
            self.profile.settings.setInputVisible(self.guid, InputType.StarCitizen, destination.button, False)
            service._handle_telemetry_inputs(None, [], frozenset())
            service._handle_telemetry_inputs(None, transitions, frozenset({held.button}))
            selected.assert_called_once()
            self.assertEqual(selected.call_args.args[0].identifier, held.button)

            selected.reset_mock()
            with patch.dict(config._data, {"highlight_input_buttons": False}):
                service._handle_telemetry_inputs(None, transitions, frozenset({held.button}))
            with patch.object(shared_state, "is_running", True):
                service._handle_telemetry_inputs(None, transitions, frozenset({held.button}))
            selected.assert_not_called()

    def test_verbose_telemetry_logs_state_changes_without_repeating_frames(self):
        from gremlin.config import Configuration
        from gremlin.types import VerboseMode

        config = Configuration()
        for verbose in (True, False):
            with self.subTest(verbose=verbose):
                with patch.object(telemetry, "telemetry_enabled", return_value=False):
                    service = StarCitizenClient.klass()
                self.addCleanup(service.close)

                frames = []
                for gear in (1, 1, 2, 2, 3, 3):
                    frame = protocol.TelemetryFrame()
                    frame.vehicle.state.class_name = "test-ship"
                    frame.vehicle.state.flight.state.gear = gear
                    frames.append(frame)

                channel = Mock()
                channel.unary_unary.return_value.return_value = protocol.ActionList()
                channel.unary_stream.return_value.return_value = iter(frames)
                verbose_mode = VerboseMode.StarCitizen if verbose else VerboseMode.NotSet
                with (
                    patch.dict(config._data, {"verbose": True, "verbose_mode": verbose_mode}),
                    patch("grpc.insecure_channel", return_value=channel),
                    patch.object(telemetry, "_wait_for_channel", return_value=True),
                    patch.object(service._closed, "wait", side_effect=lambda delay: service._closed.set()),
                    patch.object(telemetry.syslog, "info") as log,
                ):
                    service._read_telemetry()

                messages = [entry.args[0] % entry.args[1:] for entry in log.call_args_list]
                if verbose:
                    self.assertEqual(
                        messages,
                        [
                            "STAR CITIZEN: receiving telemetry frames",
                            "STAR CITIZEN: test-ship initial state: gear=retracted, landed=off, lights=off",
                            "STAR CITIZEN: test-ship gear: retracted -> deploying",
                            "STAR CITIZEN: test-ship gear: deploying -> deployed",
                            "STAR CITIZEN: telemetry stream ended",
                        ],
                    )
                else:
                    self.assertEqual(messages, [])

    def test_shared_client_publishes_distinct_frames_on_the_application_thread(self):
        from concurrent.futures import ThreadPoolExecutor

        from PySide6.QtCore import QThread

        from gremlin.ui.star_citizen import get_device

        with (
            patch.object(telemetry.StarCitizenClient, "instance", None),
            patch.object(telemetry, "telemetry_enabled", return_value=False),
        ):
            self.assertFalse(telemetry.is_button_pressed(self.item.input_id))
            self.assertIsNone(telemetry.StarCitizenClient.instance)
            client = telemetry.get_client()
            self.assertIs(telemetry.StarCitizenClient(), client)
            self.assertIs(telemetry.get_client(), client)
            self.assertIs(get_device(), client)
        self.addCleanup(client.close)

        initial = protocol.TelemetryFrame()
        initial.vehicle.state.class_name = "test-ship"
        duplicate = protocol.TelemetryFrame.FromString(initial.SerializeToString())
        changed = protocol.TelemetryFrame.FromString(initial.SerializeToString())
        changed.vehicle.state.lights = False
        self.assertEqual(telemetry.vehicle_snapshot(initial), telemetry.vehicle_snapshot(changed))

        channel = Mock()
        channel.unary_unary.return_value.return_value = protocol.ActionList()
        channel.unary_stream.return_value.return_value = iter((initial, duplicate, changed, changed, initial))
        received = []

        def record(frame):
            received.append((QThread.currentThread(), frame))

        client.frame_changed.connect(record)
        self.addCleanup(client.frame_changed.disconnect, record)
        with (
            patch("grpc.insecure_channel", return_value=channel),
            patch.object(telemetry, "_wait_for_channel", return_value=True),
            patch.object(client._closed, "wait", side_effect=lambda delay: client._closed.set()),
            ThreadPoolExecutor(max_workers=1) as worker,
        ):
            worker.submit(client._read_telemetry).result(timeout=5)
            self.assertEqual(received, [])
            self.app.processEvents()

        app_thread = self.app.thread()
        self.assertEqual(received, [(app_thread, initial), (app_thread, changed), (app_thread, initial)])

    def test_client_connects_after_service_starts_and_reconnects_after_restart(self):
        import socket
        import threading
        import time
        from concurrent.futures import ThreadPoolExecutor
        from contextlib import ExitStack

        import grpc
        from PySide6.QtTest import QTest

        def wait_for(predicate, description):
            deadline = time.monotonic() + 8
            while not predicate():
                if time.monotonic() >= deadline:
                    self.fail(f"Timed out waiting for {description}. Client status: {client.status}")
                QTest.qWait(10)

        def start_service(ship_name):
            frame = protocol.TelemetryFrame()
            frame.vehicle.state.class_name = ship_name

            def stream(_request, context):
                finished = threading.Event()
                if context.add_callback(finished.set):
                    yield frame
                    finished.wait()

            server = grpc.server(executor, options=(("grpc.so_reuseport", 0),))
            cleanup.callback(lambda: server.stop(0).wait(5))
            server.add_generic_rpc_handlers((grpc.method_handlers_generic_handler(
                protocol.SERVICE.strip("/"),
                {"TelemetryStream": grpc.unary_stream_rpc_method_handler(
                    stream, response_serializer=protocol.TelemetryFrame.SerializeToString
                )},
            ),))
            self.assertEqual(server.add_insecure_port(address), port)
            server.start()
            return server

        with ExitStack() as cleanup:
            reservation = cleanup.enter_context(socket.socket())
            reservation.bind(("127.0.0.1", 0))
            port = reservation.getsockname()[1]
            address = f"127.0.0.1:{port}"
            executor = cleanup.enter_context(ThreadPoolExecutor(max_workers=2))
            cleanup.enter_context(patch.dict(os.environ, {
                telemetry.ENVIRONMENT_FLAG: "true",
                telemetry.PORT_ENVIRONMENT: str(port),
                telemetry.ADDRESS_ENVIRONMENT: f"localhost:{port}",
            }))
            cleanup.enter_context(patch.object(telemetry.StarCitizenClient, "instance", None))
            client = telemetry.get_client()
            cleanup.callback(client.close)
            snapshots = []
            client.snapshot_changed.connect(snapshots.append)

            wait_for(lambda: client._channel is not None, "the first connection attempt")
            wait_for(lambda: client._channel is None, "the first attempt to fail without a server")
            self.assertEqual(client.status, f"Waiting for Star Citizen at {address}")
            self.assertEqual(snapshots, [])

            reservation.close()
            first_server = start_service("first-ship")
            wait_for(lambda: len(snapshots) >= 1, "the first live snapshot")
            self.assertTrue(client.status.startswith("Connected to Star Citizen"))

            self.assertTrue(first_server.stop(0).wait(5))
            wait_for(lambda: len(snapshots) >= 2, "the snapshot to clear after shutdown")

            start_service("restarted-ship")
            wait_for(lambda: len(snapshots) >= 3, "a snapshot from the restarted service")
            self.assertIs(telemetry.get_client(), client)
            self.assertTrue(client.status.startswith("Connected to Star Citizen"))
            self.assertEqual(
                snapshots,
                [
                    (("", "first-ship"), {"lights": "off"}),
                    None,
                    (("", "restarted-ship"), {"lights": "off"}),
                ],
            )

    def test_telemetry_stream_releases_held_inputs_on_disconnect(self):
        from gremlin import shared_state

        with patch.object(telemetry, "telemetry_enabled", return_value=False):
            service = StarCitizenClient.klass()
        self.addCleanup(service.close)

        frame = protocol.TelemetryFrame()
        frame.vehicle.state.class_name = "test-ship"
        frame.vehicle.state.power.engines = True
        channel = Mock()
        channel.unary_unary.return_value.return_value = protocol.ActionList()
        channel.unary_stream.return_value.return_value = iter((frame, frame))

        engine = telemetry.HELD_INPUTS["engines"].button
        edges = []

        def record(event):
            if event.identifier == engine:
                edges.append(event.is_pressed)

        service._listener.joystick_event.connect(record)
        self.addCleanup(service._listener.joystick_event.disconnect, record)
        service._profile_started()

        with (
            patch.object(shared_state, "is_running", True),
            patch("grpc.insecure_channel", return_value=channel),
            patch.object(telemetry, "_wait_for_channel", return_value=True),
            patch.object(service._closed, "wait", side_effect=lambda delay: service._closed.set()),
        ):
            service._read_telemetry()
            self.app.processEvents()

        self.assertEqual(edges, [True, False])
        self.assertFalse(service.is_pressed(engine))


if __name__ == "__main__":
    unittest.main()
