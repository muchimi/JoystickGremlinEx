"""Regression tests for the Star Citizen telemetry input transitions."""

import json
import os
import sys
import tempfile
import threading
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
from gremlin import delivered_plugins, user_plugin

plugin_path = user_plugin.resolve_plugin_path(delivered_plugins.STAR_CITIZEN)
plugin_type = user_plugin.get_plugin_class(plugin_path)
plugin_module = import_module(plugin_type.__module__)
plugin_package = plugin_module.__package__
bindings = import_module(f"{plugin_package}.bindings")
ship_names = import_module(f"{plugin_package}.ship_names")
configuration = import_module(f"{plugin_package}.configuration")
installation = import_module(f"{plugin_package}.installation")
mapping_ui = import_module(f"{plugin_package}.mapping")
telemetry = plugin_type.telemetry_backend
protocol = import_module(f"{telemetry.__name__}.protocol")
schema_module = import_module(f"{telemetry.__name__}.schema")
build_catalog = schema_module.build_catalog
read_executable = schema_module.read_executable
StarCitizenClient = telemetry.StarCitizenClient


def make_game_schema(*, lights=True, boost=False, idle=False, actions=False):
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
    if actions:
        for name in ("ListTriggerableActions", "TriggerGameAction"):
            service.method.add(
                name=name, input_type=f".{package}.TelemetryStreamRequest",
                output_type=f".{package}.TelemetryStreamResponse",
            )
    return descriptor_pb2.FileDescriptorSet(file=[api, types])


class StarCitizenSdkTests(unittest.TestCase):
    def setUp(self):
        self.catalog = telemetry._sdk_catalog()
        if self.catalog is None:
            self.skipTest("Install the optional 5.0 descriptor with tools/import_star_citizen_sdk.py")
        self.changes = telemetry.StateChanges(self.catalog)

    def test_events_are_pulses_and_do_not_replay(self):
        frame = self.catalog.frame_class()
        frame.header.sequence = 12
        for number in (1, 2, 3, 4, 5, 6, 0, 99, 3):
            frame.events.events.add(type=number)
        transitions = self.changes.update(frame, 0)
        self.assertEqual([value for _, _, value in transitions], [
            "actor-spawn", "actor-dead", "actor-enter-seat", "actor-leave-seat",
            "actor-respawn", "actor-downed", "actor-enter-seat",
        ])
        self.assertEqual(self.changes.update(frame, 1), [])
        self.assertEqual(self.changes.initial_transitions(), [])
        frame.header.sequence += 1
        filtered = self.changes.update(frame, 2, {"events/actor-spawn"})
        self.assertEqual([item.address for item, _, _ in filtered], ["/star-citizen/events/actor-spawn"])

    def test_contract_revision_and_session_boundaries(self):
        path = "actor/state/tracked-contract/details/title"

        def sample(revision, title=None):
            frame = self.catalog.frame_class()
            if revision is not None:
                contract = frame.actor.state.tracked_contract
                contract.revision = revision
                if title is not None:
                    contract.details.title = title
            self.changes.update(frame, 0)
            return self.catalog.output_values(frame, {path}).get(path)

        self.assertEqual(sample(1, "Delivery"), ("Delivery",))
        self.assertEqual(sample(1), ("Delivery",))
        self.assertIsNone(sample(2))
        self.assertEqual(sample(2, "Patrol"), ("Patrol",))
        self.assertEqual(sample(2), ("Patrol",))
        self.assertIsNone(sample(None))
        self.assertIsNone(sample(2))
        sample(2, "New")
        self.changes = telemetry.StateChanges(self.catalog)
        self.assertIsNone(sample(2))

    def test_ordered_location_names_and_ids(self):
        frame = self.catalog.frame_class()
        root = "actor/state/location/hierarchy/"
        paths = {root + "id", root + "display-name"}
        self.assertEqual(self.catalog.output_values(frame, paths), {})
        for key, name in (("sys", "Stanton"), ("planet", "Hurston")):
            frame.actor.state.location.hierarchy.add(id=key, display_name=name)
        self.assertEqual(self.catalog.output_values(frame, paths), {
            root + "id": ("sys / planet",), root + "display-name": ("Stanton / Hurston",),
        })
        self.assertTrue(all(self.catalog.supports_reading(path) for path in paths))

    def test_directional_shield_readings(self):
        frame = self.catalog.frame_class()
        faces = frame.vehicle.state.shields.faces
        prefix = "vehicle/shields/faces/"
        paths = {prefix + side for side in ("bubble", "front", "aft", "port", "starboard")}
        self.assertTrue(all(self.catalog.supports_reading(path) for path in paths))
        for layout, expected in (
            ([], {}),
            ([0.5], {"bubble": 0.5}),
            ([0], {"bubble": 0}),
            ([1.1], {}),
            ([1, 1, 1], {}),
            ([1, 0.5], {"front": 1, "aft": 0.5}),
            ([1, 0.5, 0.25, 0], {"front": 1, "aft": 0.5, "port": 0.25, "starboard": 0}),
            ([1, 1, 1, float("nan")], {"front": 1, "aft": 1, "port": 1}),
        ):
            faces[:] = layout
            self.assertEqual(self.catalog.output_values(frame, paths),
                             {prefix + key: (value,) for key, value in expected.items()})
        self.assertEqual(self.catalog.output_values(frame, set()), {})

    def test_offline_mapping_yields_to_imported_build(self):
        config = telemetry.gremlin.config.Configuration()
        settings = {}
        with patch.dict(config._data, {"star_citizen_telemetry_schema": settings}):
            self.assertIn("5.0", telemetry.schema_revisions())
            self.assertNotIn("5.0", telemetry.schema_revisions(include_sdk=False))
            self.assertIs(telemetry.mapping_catalog("5.0"), self.catalog)
            self.assertFalse(telemetry.has_synchronized_schema())
            descriptor = make_game_schema().SerializeToString().hex()
            settings["schema_revisions"] = {"5.0": {"build": descriptor}}
            self.assertIsNot(telemetry.mapping_catalog("5.0"), self.catalog)


class StarCitizenVoiceTests(unittest.TestCase):
    def test_backing_module_cues_and_cleanup(self):
        from lxml import etree
        from gremlin.telemetry.module import TelemetryModuleHost
        from gremlin.telemetry import PluginTelemetrySource, TelemetryCommand, TelemetryArgument
        from PySide6.QtWidgets import QApplication
        from action_plugins import play_sound
        from gremlin import base_profile, joystick_handling, shared_state
        from gremlin.types import PlayMode
        from gremlin.input_item import InputItem

        app = QApplication.instance() or QApplication(["sc-audio", "-platform", "offscreen"])
        joystick_handling.registerSpecialDevices()
        self.enterContext(patch.object(joystick_handling, "_joystick_initialized", True))
        profile = base_profile.Profile()
        self.enterContext(patch.object(shared_state, "current_profile", profile))
        mode = profile.getModeNode(shared_state.plugins_tab_guid, shared_state.master_mode, is_system=True, autocreate=True)
        item = InputItem(mode, input_type=InputType.JoystickButton, input_id=1)
        self.enterContext(patch.object(play_sound, "Sound"))
        played = []

        def record(action, blocking):
            played.append((action.mode, action.text, action.sound_file, blocking))

        path = Path(__file__).resolve().parents[1] / "docs/examples/star_citizen_voice_cues.py"
        role = "actor/state/crew-role"
        right = "vehicle/shields/faces/starboard"
        front, aft, port, bubble = ["vehicle/shields/faces/" + face for face in ("front", "aft", "port", "bubble")]
        overall = "vehicle/shields/level"
        source = PluginTelemetrySource("star-citizen", commands=[
            TelemetryCommand(overall, "Shield", (TelemetryArgument("Shield", "number"),)),
            TelemetryCommand(role, "Role", (TelemetryArgument("Role", "text"),)),
            *(TelemetryCommand(face, face, (TelemetryArgument("Health", "number"),))
              for face in (front, aft, port, right, bubble)),
        ])
        self.addCleanup(source.close)
        service = Mock()
        plugin = SimpleNamespace(id="voice-test", service=service, _register_module_inputs=Mock(),
                                 _inputs={"module:cockpit-audio": (item, None)}, _telemetry_sources={"test": source})
        host = TelemetryModuleHost(plugin, etree.Element("telemetry-module", {"file-name": str(path)}))
        with patch("gremlin.telemetry.module.Configuration") as config, patch.object(play_sound.PlaySound, "play", record):
            config.return_value._get_data.return_value = [str(path)]
            host.load()
            source.publish_frame({role: ("pilot",), right: (0.25,)})
            host.start()
            self.addCleanup(host.stop)
            plugin._register_module_inputs.assert_called_once_with(host.handler)
            receive = service.input_event.connect.call_args.args[0]
            host.handler.pilot = False
            receive(SimpleNamespace(is_pressed=True, extra_data={"osc_address": "/star-citizen/telemetry_start"}))
            self.assertTrue(host.handler.pilot)
            event = SimpleNamespace(is_pressed=True, extra_data={"osc_address": "/star-citizen/events/actor-enter-seat"})
            self.assertFalse(played)
            receive(event)
            event.is_pressed = False
            receive(event)
            source.publish_frame({role: ("gunner",)})
            event.is_pressed = True
            receive(event)
            for value in (0.25, 0.24, 0.1, 0, 0.25, 0):
                source.publish_frame({right: (value,)})
            source.clear()
            source.publish_frame({right: (0.1,)})
            source.publish_frame({overall: (0.1,), right: (0.8,)})  # Right takes priority.
            source.publish_frame({overall: (0.1,)})  # Right disappears, overall is already low.
            source.publish_frame({overall: (0.0,)})
            source.publish_frame({overall: (0.0,), right: (0.0,)})  # Can now identify the low face.
            source.clear()
            source.publish_frame({overall: (0.1,), right: (0.0,)})
            source.publish_frame({front: (.24,), aft: (0,), port: (.25,), right: (0,)})
            source.publish_frame({front: (.1,), aft: (0,), port: (.24,), right: (0,)})
            source.publish_frame({front: (.25,), aft: (0,), port: (.1,), right: (0,)})
            source.publish_frame({front: (0,), aft: (0,), port: (.1,), right: (0,)})
            source.publish_frame({bubble: (.2,), overall: (.2,)})
            host.handler.worker.submit(lambda: None).result(timeout=5)
            expected = ["pilot entered the seat", *(["warning, right shield low"] * 3),
                        "warning, shield low", "warning, right shield low", "warning, right shield low",
                        "warning, front and rear shields low", "warning, left shield low",
                        "warning, front shield low", "warning, bubble shield low"]
            self.assertEqual(played, [(PlayMode.EdgeAI, text, None, False) for text in expected])
            with patch.dict(receive.__func__.__globals__, USE_SEAT_WAV=True):
                source.publish_frame({role: ("pilot",)})
                receive(event)
                host.handler.worker.submit(lambda: None).result(timeout=5)
            self.assertEqual(len(played), len(expected) + 1)
            mode, text, sound_file, blocking = played[-1]
            self.assertEqual((mode, text, blocking), (PlayMode.AudioFile, None, False))
            self.assertEqual(Path(sound_file).name, "click1.wav")
            self.assertTrue(Path(sound_file).is_file())
            host.stop()
            self.assertIsNone(host.handler.worker)
            service.input_event.disconnect.assert_called_once_with(receive)


class StarCitizenCockpitTests(unittest.TestCase):
    def setUp(self):
        from PySide6 import QtWidgets
        from gremlin import shared_state

        self.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication(["sc-cockpit", "-platform", "offscreen"])
        self.cockpit_module = import_module(f"{plugin_package}.cockpit")
        config = patch.object(self.cockpit_module, "Configuration", return_value=SimpleNamespace(
            star_citizen_cockpit_sounds=False, star_citizen_ship_names={},
        ))
        config.start()
        self.addCleanup(config.stop)
        self.catalog = build_catalog(make_game_schema(actions=True).SerializeToString())
        self.live = telemetry.CockpitFrame(
            "session", "5.0", self.catalog, self.catalog.frame_class(), {"lights": ("on",)}, 0,
        )
        actions = {"emote_wave": telemetry.GameAction("player_emotes", False)}
        self.client = SimpleNamespace(
            cockpit_frame=lambda: self.live,
            build=SimpleNamespace(revision="5.0"),
            build_status="Star Citizen PTU",
            status="Connected",
            actions_known=True,
            action_names=lambda: sorted(actions),
            action_details=actions.get,
            trigger=Mock(return_value=True),
        )
        profile = Mock()
        profile.get_parent_mode.return_value = None
        profile.getDeviceNode.return_value = None
        self.cockpit = self.cockpit_module.StarCitizenCockpit(
            SimpleNamespace(service=self.client, profile=profile, mapping_schema="4.10"),
        )
        for target, name, value in (
            (shared_state, "current_profile", profile),
            (shared_state, "is_running", True),
            (telemetry, "schema_revisions", lambda: ["4.10", "5.0"]),
            (telemetry, "mapping_catalog", lambda revision: self.catalog if revision == "5.0" else None),
            (telemetry, "mapping_actions", lambda revision: actions if revision == "5.0" else {}),
        ):
            patcher = patch.object(target, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def state(self, page, schema="auto"):
        status, body, _ = self.cockpit.get(f"state/{page}/{schema}")
        self.assertEqual(status, 200)
        return json.loads(body)

    def test_cockpit_separates_stale_data_from_disconnected_game(self):
        self.assertEqual(self.state("flight")["status"], "Connected")
        self.live = None
        self.client.connected = True
        delayed = self.state("flight")
        self.assertEqual(delayed["status"], "Telemetry delayed")
        self.assertIsNone(delayed["session"])
        self.client.connected = False
        self.client.status = "Waiting for telemetry"
        self.assertEqual(self.state("flight")["status"], "Game disconnected - Waiting for telemetry")

    def test_ship_display_handles_longest_name_and_catalog_refresh(self):
        import base64
        from PySide6 import QtGui

        key, name = max(ship_names.SHIP_NAMES.items(), key=lambda pair: len(pair[1]))
        self.live.values["vehicle/class"] = (key.lower() + "_12345",)
        result = self.state("flight")
        self.assertEqual(result["vehicle"], name)
        image = QtGui.QImage.fromData(base64.b64decode(result["vehicleImage"].split(",")[1]))
        self.assertGreater(image.width(), len(name) * 2 * 14)
        self.assertTrue(any(image.pixelColor(x, y).green() > 150
                            for x in range(image.width() - 48, image.width() - 14)
                            for y in range(22, image.height() - 22)))
        self.cockpit_module.Configuration().star_citizen_ship_names[key.lower()] = "Updated model"
        self.assertEqual(self.state("ship")["vehicle"], "Updated model")
        self.live.values.clear()
        self.assertIsNone(self.state("ship")["vehicleImage"])
        self.assertEqual(ship_names.ship_name(None, "@vehicle_NameAEGS_Gladius"), "Aegis Gladius")
        self.assertEqual(ship_names.ship_name("UNKNOWN_Class", "My Ship"), "My Ship")

    def test_navigation_and_schema_selection_show_shared_and_missing_readings(self):
        expected = ["main", "combat", "mining", "scanning",
                    "salvage", "ifcs", "emotes", "environment", "contract", "debug"]
        main = self.state("main", "4.10")
        self.assertEqual(main["revision"], "4.10")
        self.assertEqual(main["runningRevision"], "5.0")
        html_status, html_body, _ = self.cockpit.get("")
        self.assertEqual(html_status, 200)
        for markup in (b'src="/made-with-gex.png"', b'href="/?index=1"',
                       b'id="fit-panel"', b'id="panel-fullscreen"'):
            self.assertIn(markup, html_body)
        self.assertEqual([page["id"] for page in main["navigation"]], expected)
        self.assertEqual(main["navigation"][3]["label"], "Scan")
        self.assertNotIn("ship", main["overlayPages"])
        self.assertNotIn("flight", main["overlayPages"])
        self.assertEqual(main["navigation"][-1]["label"], "Data")
        self.assertEqual(self.state("flight")["groups"], [])
        data = self.state("debug")
        self.assertEqual(data["title"], "Data")
        self.assertEqual([group["title"] for group in data["groups"]],
                         ["Instruments", "Quantum travel", "Network and shard"])
        self.assertEqual([group["title"] for group in main["groups"]], ["Instruments"])
        self.assertNotIn(b"<header", html_body)
        self.assertEqual(html_body.count(b'href="/?index=1"'), 1)
        for item in (b'id="status"', b'id="schema"', b'id="fit-panel"', b'id="panel-fullscreen"'):
            self.assertIn(item, html_body.split(b"<footer")[1])
        self.assertEqual(self.state("main")["revision"], "5.0")
        for page in expected:
            with self.subTest(page=page):
                data = self.state(page)
                self.assertTrue(data["title"])
                self.assertEqual(data["gexVersion"], self.cockpit_module.APPLICATION_VERSION)
                self.assertEqual(data["panelVersion"], self.cockpit_module.COCKPIT_VERSION)
        self.assertEqual([chart["label"] for chart in self.state("debug")["charts"]], ["Game FPS", "Server FPS"])
        self.assertEqual(self.cockpit.get("state/main/9.9")[0], 404)

    def test_heading_rounds_to_three_digits_and_wraps_at_north(self):
        graphics = import_module(f"{plugin_package}.cockpit_graphics")
        path = "vehicle/flight/instruments/heading"
        with patch.object(graphics, "_segment", side_effect=lambda text: text):
            for value, expected in ((7.8, "008"), (359.6, "000"), (-1.2, "359")):
                self.assertEqual(graphics.CockpitGraphics._instrument_images([(path, value)])[path], expected)

    def test_cockpit_serves_native_widget_artwork(self):
        from PySide6.QtGui import QImage

        for name in (
            "screw", "ship-schematic", "key-lit", "lamp-transit", "nav-flight-active", "icon-gear",
            "annunciator-on", "annunciator-off", "switch-metal_toggle_2way-middle",
        ):
            with self.subTest(name=name):
                status, png, content_type = self.cockpit.get(f"art/{name}.png")
                self.assertEqual((status, content_type), (200, "image/png"))
                image = QImage.fromData(png, "PNG")
                self.assertFalse(image.isNull())
                if name == "screw":
                    self.assertEqual(image.width(), image.height())
        self.assertEqual(self.cockpit.get("art/unknown.png")[0], 404)
        status, logo, mime = self.cockpit.get("star-citizen.svg")
        self.assertEqual((status, mime), (200, "image/svg+xml"))
        self.assertIn(b"<svg", logo)

    def test_annunciators_distinguish_transit_off_and_unavailable(self):
        self.assertEqual(self.cockpit_module._lamp("deploying"), "transit")
        self.assertEqual(self.cockpit_module._lamp("retracting"), "transit")
        self.assertEqual(self.cockpit_module._lamp("retracted"), "off")
        self.assertEqual(self.cockpit_module._lamp("deployed"), "on")
        self.assertEqual(self.cockpit_module._lamp("opened"), "on")
        self.assertEqual(self.cockpit_module._lamp("major-flashing"), "fault")
        main = self.state("main")
        gear = next(button for group in main["actions"] for button in group["controls"]
                    if button["id"] == "v_toggle_landing_system")
        self.assertEqual(gear["lamp"], "unknown")

    def test_ifcs_uses_native_annunciator_and_schema_feedback(self):
        key = "vehicle/flight/settings/ifcs-coupled/active"
        self.live.values[key] = ("on",)
        supports = self.cockpit_module._supports
        with (
            patch.object(self.cockpit, "_mapped_item", return_value=Mock(hasContainers=True)),
            patch.object(
                self.cockpit_module, "_supports",
                side_effect=lambda catalog, revision, path: (path == key and revision == "5.0") or supports(catalog, revision, path),
            ),
        ):
            for page, schema, expected in (
                ("main", "auto", "on"), ("ifcs", "auto", "on"), ("flight", "auto", "on"), ("combat", "auto", "on"),
                ("ifcs", "4.10", "unknown"),
            ):
                with self.subTest(page=page, schema=schema):
                    state = self.state(page, schema)
                    matches = [control for group in state["actions"] for control in group["controls"]
                               if control["id"] == "v_ifcs_vector_decoupling_toggle"]
                    self.assertEqual(len(matches), 1)
                    coupled = matches[0]
                    self.assertEqual(coupled["source"], "profile")
                    self.assertTrue(coupled["annunciator"])
                    self.assertEqual(coupled["lamp"], expected)
                    self.assertFalse(any(reading["path"] == key
                                         for group in state["groups"] for reading in group["readings"]))

    def test_ifcs_hides_unavailable_commands_and_empty_action_groups(self):
        self.assertEqual(self.state("ifcs")["actions"], [])
        actions = {"v_ifcs_reset_gmeter_max": telemetry.GameAction("spaceship_movement", False)}
        self.client.action_names = lambda: list(actions)
        self.client.action_details = actions.get
        state = self.state("ifcs")
        self.assertTrue(state["groups"], "IFCS telemetry remains visible")
        self.assertEqual(state["actions"], [])
        for page in self.cockpit_module.PAGES:
            groups = [group for group in self.state(page)["actions"] if group["title"] == "Other game actions"]
            self.assertEqual(len(groups), int(page == "ship"))
            if groups:
                self.assertEqual([control["id"] for control in groups[0]["controls"]], ["v_ifcs_reset_gmeter_max"])

    def test_ifcs_annunciator_uses_game_toggle_or_live_directional_fallback(self):
        toggle = "v_ifcs_vector_decoupling_toggle"
        decouple = "v_ifcs_vector_decoupling_on"
        couple = "v_ifcs_vector_decoupling_off"
        key = "vehicle/flight/settings/ifcs-coupled/enabled"
        cruise = "vehicle/flight/settings/ifcs-cruise-mode/active"
        actions = {name: telemetry.GameAction("spaceship_movement", False) for name in (toggle, decouple, couple)}
        self.client.action_names = lambda: list(actions)
        self.client.action_details = actions.get
        supports = self.cockpit_module._supports
        with patch.object(
            self.cockpit_module, "_supports",
            side_effect=lambda catalog, revision, path: (
                (path in (key, cruise) and revision == "5.0") or supports(catalog, revision, path)
            ),
        ):
            for page in ("main", "ifcs", "flight", "combat"):
                with self.subTest(page=page):
                    self.live.values[key] = ("on",)
                    groups = self.state(page)["actions"]
                    ids = [control["id"] for group in groups for control in group["controls"]]
                    self.assertEqual(ids.count(toggle), 1)
                    self.assertNotIn(decouple, ids)
                    self.assertNotIn(couple, ids)
                    payload = {"page": page, "schema": "auto", "action": toggle, "session": "session"}
                    self.assertEqual(self.cockpit.post("action", payload)[0], 202)
                    self.client.trigger.assert_called_with(toggle, 0, expected_session="session")

            del actions[toggle]
            self.assertEqual(self.cockpit.post("action", payload)[0], 202)
            self.client.trigger.assert_called_with(decouple, 0, expected_session="session")
            self.live.values[key] = ("off",)
            self.assertEqual(self.cockpit.post("action", payload)[0], 202)
            self.client.trigger.assert_called_with(couple, 0, expected_session="session")
            del self.live.values[key]
            self.assertEqual(self.cockpit.post("action", payload)[0], 409)
            group = self.state("ifcs")["actions"][0]
            self.assertEqual(group["title"], "IFCS modes")
            by_id = {control["id"]: control for control in group["controls"]}
            self.assertIsNone(by_id[toggle]["source"])
            self.assertIsNone(by_id["ifcs-cruise-mode"]["source"])

    def test_flight_lights_use_one_lit_button_with_directional_fallback(self):
        actions = {name: telemetry.GameAction("lights_controller", False) for name in ("v_lights_on", "v_lights_off", "v_lights")}
        self.client.action_names = lambda: list(actions)
        self.client.action_details = actions.get
        flight = self.state("flight")
        lights = next(button for group in flight["actions"] for button in group["controls"] if button["id"] == "v_lights")
        self.assertEqual(lights["lamp"], "on")
        self.assertFalse(flight["switches"])
        del actions["v_lights"]
        self.live.values["lights"] = ("off",)
        flight = self.state("flight")
        lights = next(switch for group in flight["switches"] for switch in group["switches"] if switch["name"] == "Exterior lights")
        self.assertEqual(lights["position"], "first")
        action = {"page": "flight", "schema": "auto", "action": "v_lights_off", "session": "session"}
        self.assertEqual(self.cockpit.post("action", {**action, "page": "ifcs"})[0], 404)
        self.assertEqual(self.cockpit.post("action", action)[0], 202)
        self.client.trigger.assert_called_once_with("v_lights_off", 0, expected_session="session")
        legacy = self.state("flight", "4.10")
        self.assertTrue(any(button["id"] == "v_lights" for group in legacy["actions"] for button in group["controls"]))

    def test_cockpit_binds_press_sounds_to_accepted_widget_actions(self):
        presses = (
            ("flight", "v_toggle_landing_system", "spaceship_movement", "push"),
            ("flight", "v_atc_request", "seat_general", "push"),
            ("flight", "v_atc_loading_area_request", "seat_general", "push"),
            ("flight", "v_toggle_all_doors", "seat_general", "push"),
            ("ship", "v_ifcs_speed_limiter_up", "spaceship_movement", "momentary"),
            ("flight", "v_ifcs_toggle_esp", "spaceship_movement", "push"),
            ("combat", "v_ifcs_toggle_esp", "spaceship_movement", "push"),
            ("ship", "v_power_set_on", "spaceship_power", "relay"),
            ("ship", "v_power_toggle_thrusters", "spaceship_power", "relay"),
        )
        actions = {name: telemetry.GameAction(category, False) for _, name, category, _ in presses}
        self.client.action_names = lambda: list(actions)
        self.client.action_details = actions.get
        audio = Mock()
        self.cockpit._widget_audio.connect(audio)
        for page, action, _, expected_audio in presses:
            payload = {"page": page, "schema": "auto", "action": action, "session": "session"}
            self.assertEqual(self.cockpit.post("action", payload)[0], 202)
            audio.assert_called_once_with(expected_audio)
            audio.reset_mock()
        self.client.trigger.return_value = False
        self.assertEqual(self.cockpit.post("action", payload)[0], 409)
        audio.assert_not_called()

    def test_cockpit_sound_option_uses_gex_play_sound_queue(self):
        from gremlin import sound, util

        config = SimpleNamespace(star_citizen_cockpit_sounds=False)
        with (
            patch.object(self.cockpit_module, "Configuration", return_value=config),
            patch.object(util, "find_sound", side_effect=lambda sample: "sounds/" + sample),
            patch.object(sound, "Sound") as engine,
        ):
            self.cockpit._play_widget_audio("push")
            engine.assert_not_called()
            config.star_citizen_cockpit_sounds = True
            for binding in ("momentary", "push", "relay"):
                self.cockpit._play_widget_audio(binding)
        samples = [call.args[0].data.sound_file for call in engine.return_value.queueAction.call_args_list]
        self.assertEqual(samples, ["sounds/switch6.wav", "sounds/switch20.wav", "sounds/switch22.wav"])
        self.assertTrue(all(call.args[0].data.volume == 60 for call in engine.return_value.queueAction.call_args_list))

    def test_legacy_ifcs_widget_plays_its_sound_on_mapped_press(self):
        with (
            patch.object(self.cockpit, "_mapped_item", return_value=SimpleNamespace(hasContainers=True)),
            patch.object(self.cockpit_module, "emit_overlay_button_event", return_value=True) as emit,
            patch.object(self.cockpit, "_play_widget_audio") as play,
        ):
            payload = {"page": "ifcs", "schema": "4.10", "action": "v_ifcs_toggle_esp", "session": "session"}
            self.assertEqual(self.cockpit.post("action", payload)[0], 202)
            self.app.processEvents()
            play.assert_called_once_with("push")
            self.cockpit.release()
            play.assert_called_once_with("push")
            self.assertEqual([call.args[1] for call in emit.call_args_list], [True, False])

    def test_main_light_uses_exterior_lights_and_tracks_game_feedback(self):
        self.client.action_names = lambda: ["v_lights", "v_light_amplification_toggle"]
        self.client.action_details = lambda name: telemetry.GameAction("seat_general", False)
        for value in ("off", "on"):
            self.live.values["lights"] = (value,)
            controls = {button["id"]: button for group in self.state("main")["actions"] for button in group["controls"]}
            self.assertEqual(controls["v_lights"]["lamp"], value)
            self.assertTrue(controls["v_lights"]["annunciator"])
            self.assertNotIn("v_light_amplification_toggle", controls)
        request = {"page": "main", "schema": "auto", "session": "session", "action": "v_lights"}
        self.assertEqual(self.cockpit.post("action", request)[0], 202)
        self.client.trigger.assert_called_once_with("v_lights", 0, expected_session="session")

    def test_artwork_can_be_served_while_gui_is_busy(self):
        from concurrent.futures import ThreadPoolExecutor

        graphics = import_module(f"{plugin_package}.cockpit_graphics")
        cached = self.cockpit.get("art/lamp-on.png")
        self.assertEqual(cached[0], 200)
        # Block the GUI event loop while a worker makes real cockpit requests.
        with patch.object(graphics, "GUI_WAIT_SECONDS", 0.02), ThreadPoolExecutor(1) as pool:
            for name in ("ship-schematic", "screw", "lamp-on"):
                response = pool.submit(self.cockpit.get, f"art/{name}.png").result(timeout=2)
                self.assertEqual(response[0], 200)
                self.assertTrue(response[1].startswith(b"\x89PNG"))
            with patch.object(graphics, "_art", wraps=graphics._art) as render:
                response = pool.submit(self.cockpit.get, "art/lamp-off.png").result(timeout=2)
                self.assertEqual(response[0], 503)
                self.app.processEvents()
                render.assert_not_called()
            self.assertEqual(self.cockpit.get("art/lamp-off.png")[0], 200)
            self.assertEqual(pool.submit(self.cockpit.get, "art/lamp-off.png").result(timeout=2)[0], 200)

    def test_main_has_power_and_flight_annunciators(self):
        actions = {name: telemetry.GameAction("spaceship_power", False) for name in (
            "v_power_toggle", "v_power_set_thrusters_on", "v_power_toggle_shields", "v_power_toggle_weapons",
        )}
        self.client.action_names = lambda: list(actions)
        self.client.action_details = actions.get
        self.live.values.update({"main-power": ("on",), "engines": ("off",), "shields": ("on",),
                                 "weapons-power": ("off",), "coolers": ("on",)})
        with patch.object(self.cockpit_module, "_supports", return_value=True):
            components, flight = self.state("main")["actions"]
        self.assertEqual(components["title"], "Ship power")
        self.assertEqual(flight["title"], "Flight controls")
        self.assertTrue({"v_toggle_landing_system", "v_vtol_toggle", "v_transform_cycle"} <=
                        {button["id"] for button in flight["controls"] if button["annunciator"]})
        self.assertEqual([button["lamp"] for button in components["controls"]], ["on", "off", "on", "off"])
        self.assertTrue(all(button["annunciator"] for button in components["controls"]))
        self.assertEqual({button.get("command", button["id"]) for button in components["controls"]}, set(actions))
        self.assertNotIn("indicators", components)
        request = {"page": "main", "schema": "auto", "session": "session"}
        for action in actions:
            self.assertEqual(self.cockpit.post("action", {**request, "action": action})[0], 202)
            self.client.trigger.assert_called_with(action, 0, expected_session="session")
        actions["v_toggle_qdrive_engagement"] = telemetry.GameAction("spaceship_quantum", False)
        self.assertEqual(self.cockpit.post("action", {**request, "action": "v_toggle_qdrive_engagement"})[0], 202)
        self.client.trigger.assert_called_with("v_toggle_qdrive_engagement", 0, expected_session="session")
        self.assertEqual(self.cockpit.post("action", {**request, "action": "v_set_quantum_mode"})[0], 404)

    def test_percentage_meters_keep_raw_values_and_distinguish_zero_from_missing(self):
        for path, value, fraction, kind in (
            ("vehicle/health", 0, 0, "resource"),
            ("vehicle/shields/level", 1, 1, "resource"),
            ("vehicle/flight/instruments/hydrogen-fuel", .22, .22, "resource"),
            ("actor/vitals/hunger/current", 15, .15, "resource"),
            ("vehicle/quantum-travel/spool-ratio", 0, 0, "progress"),
            ("game/debug/network/packet-loss-percent", 2, .02, "loss"),
            ("vehicle/health", None, None, None),
            ("vehicle/health", 200, None, None),
        ):
            with self.subTest(path=path, value=value):
                reading = {"path": path, "value": value}
                self.cockpit_module._reading_graphics(reading, {"actor/vitals/hunger/max": 100})
                self.assertEqual(reading.get("fraction"), fraction)
                self.assertEqual(reading.get("meter"), kind)
                self.assertEqual(reading["value"], value)
                self.assertFalse(reading["instrument"])

    def test_cockpit_annunciators_push_buttons_and_combat_order(self):
        icons = {
            "v_power_toggle": "power", "v_power_toggle_thrusters": "engine",
            "v_power_toggle_shields": "shield", "v_power_toggle_weapons": "weapons",
            "v_toggle_landing_system": "gear", "v_vtol_toggle": "vertical",
        }
        push = ("v_atc_request", "v_atc_loading_area_request")
        icons.update(v_toggle_all_doors="doors", v_light_amplification_toggle="light", v_transform_cycle="transform")
        actions = {name: telemetry.GameAction("seat_general", False) for name in (*icons, *push)}
        self.client.action_names = lambda: list(actions)
        self.client.action_details = actions.get
        flight = self.state("flight")
        buttons = {item["id"]: item for group in flight["actions"] for item in group["controls"]}
        for key, icon in icons.items():
            self.assertTrue(buttons[key]["annunciator"])
            self.assertEqual(buttons[key]["icon"], icon)
        for button in buttons.values():
            if button["lamp"] is not None:
                self.assertTrue(button["annunciator"])
        for name in push:
            self.assertEqual(buttons[name]["source"], "game")
            self.assertFalse(buttons[name].get("annunciator"))
        self.assertEqual(buttons["v_light_amplification_toggle"]["lamp"], "unknown")
        self.assertNotIn("v_open_all_doors", buttons)
        self.assertFalse(flight["switches"])
        combat = self.state("combat")
        self.assertNotIn("Shield allocation", [group["title"] for group in combat["actions"]])
        self.assertFalse(combat["switches"])

    def test_flight_deployment_annunciators_follow_current_and_legacy_telemetry(self):
        actions = {
            action: telemetry.GameAction("spaceship_movement", False) for action in
            ("v_retract_landing_system", "v_deploy_landing_system", "v_toggle_landing_system",
             "v_vtol_off", "v_vtol_on", "v_transform_cycle")
        }
        self.client.action_names = lambda: list(actions)
        self.client.action_details = actions.get
        self.live.values.update(gear=("deployed",), vtol=("retracting",), wings=("retracted",))
        supports = self.cockpit_module._supports
        with patch.object(
            self.cockpit_module, "_supports",
            side_effect=lambda cat, rev, path: path in ("gear", "vtol", "wings") or supports(cat, rev, path),
        ):
            modern = self.state("flight")
            buttons = {item["id"]: item for group in modern["actions"] for item in group["controls"]}
            toggle = "v_toggle_landing_system"
            self.assertTrue(buttons[toggle]["gear"])
            self.assertNotIn("v_deploy_landing_system", buttons)
            self.assertNotIn("v_retract_landing_system", buttons)
            self.assertEqual(self.cockpit.post("action", {
                "page": "flight", "schema": "auto", "session": "session", "action": toggle,
            })[0], 202)
            self.client.trigger.assert_called_once_with(toggle, 0, expected_session="session")
            self.assertTrue(buttons["v_transform_cycle"]["deployment"])
            self.live.values["vtol"] = ("retracted",)
            vtol = next(item for group in self.state("flight")["actions"] for item in group["controls"]
                        if item["id"] == "v_vtol_toggle")
            self.assertEqual(vtol["command"], "v_vtol_on")
            self.live.values["vtol"] = ("retracting",)
            for schema in ("auto", "4.10"):
                buttons = {
                    item["id"]: item["lamp"] for group in self.state("flight", schema)["actions"]
                    for item in group["controls"] if item.get("annunciator") and item["icon"] in ("gear", "vertical")
                }
                self.assertEqual(buttons, {toggle: "on", "v_vtol_toggle": "transit"})
            self.live.values.pop("gear")
            original = next(item for group in self.state("flight", "4.10")["actions"] for item in group["controls"]
                            if item["id"] == "v_toggle_landing_system")
            self.assertEqual(original["lamp"], "unknown")

    def test_actions_are_scoped_to_page_schema_and_current_connection(self):
        action = {"page": "emotes", "schema": "auto", "action": "emote_wave", "session": "session"}
        self.assertEqual(self.cockpit.post("action", {**action, "page": "main"})[0], 404)
        self.assertEqual(self.cockpit.post("action", {**action, "schema": "4.10"})[0], 404)
        self.assertEqual(self.cockpit.post("action", {**action, "session": "old"})[0], 409)
        self.assertEqual(self.cockpit.post("action", {**action, "holdMs": 500})[0], 400)
        self.client.trigger.assert_not_called()
        self.assertEqual(self.cockpit.post("action", action)[0], 202)
        self.client.trigger.assert_called_once_with("emote_wave", 0, expected_session="session")

    def test_profile_control_uses_existing_overlay_mapping_and_releases(self):
        item = SimpleNamespace(hasContainers=True)
        with (
            patch.object(self.cockpit_module, "find_overlay_input_in_mode", return_value=item),
            patch.object(self.cockpit_module, "emit_overlay_button_event") as emit,
        ):
            action = {
                "page": "flight", "schema": "4.10", "action": "v_toggle_landing_system", "session": "session",
            }
            status, body, _ = self.cockpit.post("action", action)
            self.assertEqual((status, json.loads(body)["source"]), (202, "profile"))
            self.app.processEvents()
            emit.assert_called_once_with(item, True)
            self.cockpit.release()
            emit.assert_called_with(item, False)
        self.client.trigger.assert_not_called()

    def test_shield_health_uses_one_gauge_unless_hull_has_a_separate_source(self):
        self.live.values["vehicle/health"] = (0.0,)
        for paths in ({"vehicle/health"}, {"vehicle/health", "vehicle/hull/health"}):
            with patch.object(self.cockpit_module, "_supports", side_effect=lambda c, r, p: p in paths):
                self.live.values["vehicle/hull/health"] = (.72,)
                display = self.state("main")["collections"][0]
                if len(paths) == 1:
                    self.assertEqual(display["hull"], 0)
                    self.assertNotIn("vehicleHealth", display)
                else:
                    self.assertEqual(display["hull"], .72)
                    self.assertEqual(display["vehicleHealth"], 0)

    def test_shield_resource_gauges_use_remaining_fractions(self):
        paths = {"vehicle/flight/instruments/" + path: (value,) for path, value in (
            ("hydrogen-fuel", 0), ("quantum-fuel", .62), ("boost/reserves", .81), ("boost/output", .1))}
        self.live.values.update(paths)
        with patch.object(self.cockpit_module, "_supports", side_effect=lambda c, r, p: p in paths):
            display = self.state("main")["collections"][0]
            self.assertEqual((display["hydrogen"], display["quantum"], display["boost"]), (0, .62, .81))
            self.live.values.pop("vehicle/flight/instruments/quantum-fuel")
            self.live.values["vehicle/flight/instruments/boost/reserves"] = (1.1,)
            display = self.state("main")["collections"][0]
            self.assertIsNone(display["quantum"])
            self.assertIsNone(display["boost"])

    def test_shield_health_matches_telemetry_on_arcs_and_combat_readouts(self):
        self._setup_shield_frame()
        faces = self.live.frame.vehicle.state.shields.faces
        prefix = "vehicle/shields/faces/"
        for samples, labels in (
            ([0.25], ["bubble"]),
            ([0, 1], ["front", "aft"]),
            ([1, .5, .25, 0], ["front", "aft", "port", "starboard"]),
        ):
            faces[:] = samples
            state = self.state("combat")
            defense = next(g for g in state["groups"] if g["title"] == "Defense")
            meters = [r for r in defense["readings"] if r["path"].startswith(prefix)]
            self.assertEqual([r["path"] for r in meters], [prefix + label for label in labels])
            self.assertEqual([r["fraction"] for r in meters], samples)
            self.assertEqual([f["value"] for f in state["collections"][0]["faces"]], samples)
        faces[1] = 1.5
        with patch.object(self.cockpit_module.TelemetryHub, "disabled_addresses",
                          return_value={"/star-citizen/" + prefix + "port"}):
            display = self.state("main")["collections"][0]
            self.assertEqual([f["value"] for f in display["faces"]], [1, None, None, 0])
            self.assertEqual([row[1] for row in display["rows"]], [1, None, None, 0])
            self.assertNotIn("balance", display)

    def _setup_shield_frame(self):
        schema = make_game_schema(actions=True)
        types = schema.file[1]
        field = descriptor_pb2.FieldDescriptorProto
        shields = types.message_type.add(name="VehicleShields")
        shields.field.add(name="faces", number=2, type=field.TYPE_FLOAT, label=field.LABEL_REPEATED)
        types.message_type[0].field.add(name="shields", number=12, type=field.TYPE_MESSAGE,
                                        type_name=f".{types.package}.VehicleShields")
        self.catalog = build_catalog(schema.SerializeToString())
        frame = self.catalog.frame_class()
        self.live = telemetry.CockpitFrame("session", "5.0", self.catalog, frame, {}, 0)

    def test_ship_shields_follow_layout_and_dispatch_only_current_faces(self):
        self._setup_shield_frame()
        faces = self.live.frame.vehicle.state.shields.faces
        def display(page):
            return next(group["faces"] for group in self.state(page)["collections"] if group["title"] == "Shield faces")

        request = {"page": "main", "schema": "auto", "session": "session", "action": "reinforce:Bottom"}
        directions = ["Front", "Aft", "Port", "Starboard", "Top", "Bottom"]
        press = Mock()
        self.cockpit._mapped_press.disconnect(self.cockpit._dispatch_mapped)
        self.cockpit._mapped_press.connect(press)
        mapped = {control.widget: Mock() for control in self.cockpit_module.SHIELD_CONTROLS.values()}
        with patch.object(self.cockpit, "_mapped_item", side_effect=mapped.get):
            self.assertEqual(display("main"), [])
            faces.append(0)
            self.assertEqual(display("ship"), [{"label": "Bubble", "value": 0}])
            for size in (2, 4, 6):
                faces.extend([.5] * (size - len(faces)))
                for page in self.cockpit_module.PAGES:
                    result = display(page)
                    self.assertEqual([f["label"] for f in result], directions[:size])
                    for face in result:
                        payload = {**request, "page": page, "action": face["command"]}
                        self.assertEqual(self.cockpit.post("action", payload)[0], 202)
                        control = self.cockpit_module.SHIELD_CONTROLS[face["label"]]
                        press.assert_called_with(control.widget, "session", "push")
            balance = {**request, "action": "balance-shields"}
            self.assertEqual(self.cockpit.post("action", balance)[0], 202)
            press.assert_called_with(self.cockpit_module.SHIELD_CONTROLS["Balance"].widget, "session", "push")
            self.assertEqual(self.cockpit.post("action", {**balance, "session": "expired"})[0], 409)
            press.reset_mock()
            self.assertEqual(self.cockpit.post("action", {**request, "session": "expired"})[0], 409)
            self.assertEqual(self.cockpit.post("action", {**request, "page": "mining"})[0], 202)
            press.reset_mock()
            del faces[4:]
            self.assertEqual(self.cockpit.post("action", request)[0], 409)
            del faces[3:]
            self.assertEqual(self.cockpit.post("action", balance)[0], 409)
            self.assertFalse(any("command" in face for face in display("main")))
            press.assert_not_called()
        faces.append(.5)
        self.assertFalse(any("command" in face for face in display("ship")))

    def test_countermeasure_counts_use_the_schema_and_preserve_zero(self):
        schema = make_game_schema(actions=True)
        api, types = schema.file
        field = descriptor_pb2.FieldDescriptorProto
        weapons = types.message_type.add(name="WeaponsFrame")
        countermeasure = types.message_type.add(name="Countermeasure")
        countermeasure.field.add(name="name", number=1, type=field.TYPE_STRING)
        countermeasure.field.add(name="amount", number=2, type=field.TYPE_UINT32)
        weapons.field.add(
            name="countermeasures", number=1, type=field.TYPE_MESSAGE, label=field.LABEL_REPEATED,
            type_name=f".{types.package}.Countermeasure",
        )
        frame_message = next(message for message in api.message_type if message.name == "TelemetryStreamResponse")
        frame_message.field.add(name="weapons", number=5, type=field.TYPE_MESSAGE, type_name=f".{types.package}.WeaponsFrame")
        self.catalog = build_catalog(schema.SerializeToString())
        frame = self.catalog.frame_class()
        frame.weapons.countermeasures.add(name="Flare", amount=0)
        frame.weapons.countermeasures.add(name="Chaff", amount=8)
        self.live = telemetry.CockpitFrame("session", "5.0", self.catalog, frame, {}, 0)
        combat = self.state("combat")
        counters = combat["countermeasures"]
        self.assertNotIn("Countermeasures", [item["title"] for item in combat["collections"]])
        ship = self.state("ship")
        self.assertIn(counters, ship["collections"])
        self.assertIn("Weapons", [item["title"] for item in ship["collections"]])
        flight = self.state("flight")
        self.assertEqual([item["title"] for item in flight["collections"]], ["Shield faces"])
        self.assertNotIn("Weapons", [group["title"] for group in flight["actions"]])
        self.assertIn("Weapons", [group["title"] for group in combat["actions"]])
        self.assertEqual(counters["columns"], ["Type", "Ammo"])
        self.assertEqual(counters["rows"], [["Flare", 0], ["Chaff", 8]])
        self.assertEqual(counters["state"], "live")

    def test_main_fader_uses_only_writable_legacy_axis_outputs(self):
        module = self.cockpit_module
        speed = module.LIMITERS["main"]["speed"][1]
        binding = {"source": "vjoy", "input_type": "axis", "input_id": 1, "invert": True}
        fader = {"type": "axis_fader", "binding": binding}
        manager = Mock()
        manager.scene.widget_by_id.side_effect = lambda key: fader if key == speed else None
        payload = {"page": "main", "action": "speed", "schema": "auto", "session": "session", "value": .6}
        with (patch.object(module.OverlayManager, "instance", manager),
              patch.object(self.cockpit, "_mapped_item", return_value=None),
              patch.object(module, "owns_widget_output", return_value=False) as native,
              patch.object(module, "virtual_binding_writable", return_value=True),
              patch.object(module, "read_axis", return_value=.2) as read,
              patch.object(module, "write_axis") as write):
            axes = self.state("main")["axes"]
            self.assertEqual([axis["value"] for axis in axes], [.2, None])
            read.assert_called_once_with(binding, 1, True)
            self.assertEqual(self.cockpit.post("axis", payload)[0], 202)
            self.app.processEvents()
            write.assert_called_once_with(binding, .6)
            native.return_value = True
            self.assertEqual(self.cockpit.post("axis", payload)[0], 409)

    def test_flight_limits_follow_independent_virtual_outputs_without_echo(self):
        from gremlin import joystick_handling
        from gremlin.types import VjoyAction

        device = object()
        values = {1: -.8, 2: .5}
        mapped = {}
        for axis, name in enumerate(("speed", "acceleration"), 1):
            widget = self.cockpit_module.LIMITERS["main"][name][1]
            action = SimpleNamespace(tag="vjoyremap", virtual_device=device, action_mode=VjoyAction.VJoyAxis,
                                     vjoy_input_id=axis)
            container = Mock()
            container.getActions.return_value = [action]
            mapped[widget] = Mock(containers=[container], getOverrideInputType=lambda: InputType.JoystickAxis,
                                  getAxisValue=lambda: .33)

        def read(output, axis):
            self.assertIs(output, device)
            return values[axis]

        def sample(page):
            status, body, _ = self.cockpit.get("axes/" + page)
            self.assertEqual(status, 200)
            return {entry["id"]: entry["value"] for entry in json.loads(body)["axes"]}

        with (patch.object(self.cockpit, "_mapped_item", side_effect=mapped.get),
              patch.object(joystick_handling, "get_virtual_output_axis", side_effect=read),
              patch.object(self.cockpit_module, "emit_overlay_event") as emit,
              patch.object(self.cockpit_module, "write_axis") as write):
            self.assertEqual(sample("main"), {"speed": -.8, "acceleration": .5})
            for position in (-.65, -.35, 0, -.2):
                values[1] = position
                self.assertEqual(sample("flight"), {"speed": position, "acceleration": .5})
            values[2] = -.7
            self.assertEqual(sample("main"), {"speed": -.2, "acceleration": -.7})
            self.assertEqual([axis["value"] for axis in self.state("main")["axes"]], [-.2, -.7])
            self.live = None
            self.assertEqual(sample("main"), {"speed": None, "acceleration": None})
            emit.assert_not_called()
            write.assert_not_called()

    def test_limiter_axes_validate_page_session_mapping_and_range(self):
        mapped = {widget: Mock(containers=[], getOverrideInputType=lambda: InputType.JoystickAxis, getAxisValue=lambda: -.25)
                  for controls in self.cockpit_module.LIMITERS.values() for _, widget in controls.values()}
        with (
            patch.object(self.cockpit, "_mapped_item", side_effect=mapped.get),
            patch.object(self.cockpit_module, "emit_overlay_event") as emit,
        ):
            for page, keys in (("main", ["speed", "acceleration"]), ("flight", ["acceleration", "speed"]),
                               ("combat", ["turret"]), ("mining", ["laser"])):
                axes = self.state(page)["axes"]
                self.assertEqual([axis["id"] for axis in axes], keys)
                for axis in axes:
                    self.assertEqual(axis["value"], -.25)
                    payload = {"page": page, "action": axis["id"], "session": "session", "schema": "auto", "value": .75}
                    self.assertEqual(self.cockpit.post("axis", payload)[0], 202)
                    self.app.processEvents()
                    widget = self.cockpit_module.LIMITERS[page][axis["id"]][1]
                    emit.assert_called_once_with(mapped[widget], .75)
                    emit.reset_mock()
            self.assertEqual(self.cockpit.post("axis", {**payload, "page": "flight"})[0], 404)
            self.assertEqual(self.cockpit.post("axis", {**payload, "session": "old"})[0], 409)
            for invalid in (-1.1, 1.1, True, None, float("nan")):
                self.assertEqual(self.cockpit.post("axis", {**payload, "value": invalid})[0], 400)
            self.assertEqual(self.cockpit.post("axis", payload)[0], 202)
            mapped.clear()
            self.app.processEvents()
            emit.assert_not_called()
            self.assertEqual(self.cockpit.post("axis", payload)[0], 409)


class NumericConditionTests(unittest.TestCase):
    def test_numeric_comparisons_and_unavailable_values(self):
        from gremlin.actions import ModuleCondition
        from gremlin.input_item import BaseModuleCondition

        condition = BaseModuleCondition()
        condition.module_condition_id = "2224bd98-cf82-4beb-9710-000000000006"
        condition.input_key = "reading"
        condition.minimum, condition.maximum = -1.5, 2.5
        readings = (-2, -1.5, 0, 2.5, 3)
        for test, passing in {
            "equal": {-1.5}, "not_equal": {-2, 0, 2.5, 3},
            "less": {-2}, "greater": {0, 2.5, 3},
            "less_equal": {-2, -1.5}, "greater_equal": {-1.5, 0, 2.5, 3},
            "inside": {-1.5, 0, 2.5}, "outside": {-2, 3},
        }.items():
            with self.subTest(test=test):
                condition.comparison = test
                runtime = ModuleCondition(condition)
                self.assertEqual({n for n in readings if runtime.matches_number(n)}, passing)
                for missing in (None, False, "3", float("nan"), float("inf")):
                    self.assertFalse(runtime.matches_number(missing))


class StarCitizenPluginMigrationTests(unittest.TestCase):
    def test_viewer_filters_clocks_and_sequence_independently(self):
        from PySide6 import QtWidgets
        from gremlin import delivered_plugins, user_plugin
        from gremlin.config import Configuration
        from gremlin.telemetry import TelemetryCommand, TelemetryHub

        self.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication(["viewer", "-platform", "offscreen"])
        plugin = user_plugin.get_plugin_class(user_plugin.resolve_plugin_path(delivered_plugins.STAR_CITIZEN))
        viewer_type = plugin.__init__.__globals__["StarCitizenTelemetryViewer"]
        game = TelemetryCommand("header/game-time-unix-ms", "Game clock", ())
        universe = TelemetryCommand("game/debug/universe-time-unix-ms", "Universe clock", ())
        frame = TelemetryCommand("game/debug/frame-time-ms", "Frame time", ())
        sequence = TelemetryCommand("header/sequence", "Sequence", ())
        with (
            patch.dict(Configuration()._data, {"star_citizen_viewer_hide_time": False,
                                               "star_citizen_viewer_filters": {},
                                               "star_citizen_viewer_hide_sequence": False}),
            patch.object(Configuration(), "save"),
            patch.object(TelemetryHub, "commands", return_value={"clock": game, "frame": frame, "seq": sequence}),
            patch.object(TelemetryHub, "latest", return_value=(12,)),
        ):
            viewer = viewer_type()
            self.addCleanup(viewer.deleteLater)
            self.addCleanup(viewer.unhook)
            viewer._source.flush()
            viewer._flush()
            self.assertIn("Game clock", viewer.log.toPlainText())
            viewer._source.receive(universe, None, (15,))
            viewer.hide_time.click()
            self.assertIn("Sequence", viewer.log.toPlainText())
            viewer._source.receive(sequence, None, (13,))
            viewer.hide_sequence.click()
            viewer._source.receive(frame, None, (16,))
            for n in range(120):
                viewer._source.receive(game, None, (n,))
                viewer._source.receive(sequence, None, (n,))
            viewer._source.flush()
            viewer._flush()
            self.assertNotIn("clock", viewer.log.toPlainText())
            self.assertNotIn("Sequence", viewer.log.toPlainText())
            self.assertEqual(viewer.log.toPlainText().count("Frame time"), 2)
            reopened = viewer_type()
            self.addCleanup(reopened.deleteLater)
            self.addCleanup(reopened.unhook)
            self.assertTrue(reopened.hide_time.isChecked())
            self.assertTrue(reopened.hide_sequence.isChecked())
            self.assertNotIn("Game clock", reopened.log.toPlainText())
            reopened.hide_time.click()
            reopened._source.receive(universe, None, (17,))
            reopened._source.receive(sequence, None, (18,))
            reopened._source.flush()
            reopened._flush()
            self.assertIn("Universe clock", reopened.log.toPlainText())
            self.assertNotIn("Sequence", reopened.log.toPlainText())
            reopened.hide_sequence.click()
            reopened._source.receive(sequence, None, (19,))
            reopened._source.flush()
            reopened._flush()
            self.assertIn("Sequence", reopened.log.toPlainText())

    def test_viewer_include_exclude_and_clear_filters(self):
        from PySide6 import QtWidgets
        from gremlin import delivered_plugins, user_plugin
        from gremlin.config import Configuration
        from gremlin.telemetry import TelemetryArgument, TelemetryCommand, TelemetryHub

        self.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication(["viewer", "-platform", "offscreen"])
        plugin = user_plugin.get_plugin_class(user_plugin.resolve_plugin_path(delivered_plugins.STAR_CITIZEN))
        viewer_type = plugin.__init__.__globals__["StarCitizenTelemetryViewer"]
        gear = TelemetryCommand("gear", "Landing gear", (TelemetryArgument("State", "text"),))
        fuel = TelemetryCommand("vehicle/hydrogen-fuel", "Tank", ())
        target = TelemetryCommand("target/health", "Target health", ())
        with (
            patch.dict(Configuration()._data, {"star_citizen_viewer_hide_time": True,
                                               "star_citizen_viewer_hide_sequence": True,
                                               "star_citizen_viewer_filters": {"include": " LANDING, /vehicle/ ", "exclude": "target"}}),
            patch.object(Configuration(), "save"),
            patch.object(TelemetryHub, "commands", return_value={"gear": gear, "fuel": fuel, "target": target}),
            patch.object(TelemetryHub, "latest", return_value=(12,)),
        ):
            viewer = viewer_type()
            self.addCleanup(viewer.deleteLater)
            self.addCleanup(viewer.unhook)
            viewer._source.flush()
            viewer._flush()
            self.assertIn("Landing gear", viewer.log.toPlainText())
            self.assertIn("Tank", viewer.log.toPlainText())
            self.assertNotIn("Target", viewer.log.toPlainText())
            viewer.include.setText("state=deployed, fuel, health")
            viewer.exclude.setText("hydrogen, TARGET")
            self.assertFalse(viewer.log.toPlainText())
            viewer._source.receive(gear, None, ("deployed",))
            for n in range(120):
                viewer._source.receive(target, None, (n,))
                viewer._source.receive(fuel, None, (n,))
            viewer._source.flush()
            viewer._flush()
            self.assertEqual(viewer.log.blockCount(), 1)
            self.assertIn("State=deployed", viewer.log.toPlainText())
            viewer.clear_filters.click()
            self.assertFalse(viewer.clear_filters.isEnabled())
            self.assertFalse(viewer.hide_sequence.isChecked() or viewer.hide_time.isChecked())
            self.assertEqual(Configuration().star_citizen_viewer_filters, {"include": "", "exclude": ""})
            self.assertIn("Tank", viewer.log.toPlainText())
            viewer._source.receive(target, None, (75,))
            viewer._source.flush()
            viewer._flush()
            self.assertIn("Target health", viewer.log.toPlainText())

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
            prefs = config.Configuration()
            with patch.dict(prefs._data, {"star_citizen_display_units": {}}), patch.object(prefs, "save"):
                plugin = instance.plugin_module
                self.assertFalse(plugin.triggers["refresh_telemetry"].execute())
                instruments = Mock()
                instruments.vehicle_identity.return_value = None
                speed = telemetry.INSTRUMENT_ROOT + "speed"
                altitude = telemetry.INSTRUMENT_ROOT + "altitude"
                instruments.output_values.return_value = {speed: (0.0,), altitude: (304.8,)}
                client._publish_vehicle_telemetry(None, instruments, object())
                events = []
                unsubscribe = hub.register_change_handler("star-citizen", lambda c, old, new: events.append((c.path, old, new)))
                try:
                    self.assertTrue(plugin.triggers["switch_speed_units"].execute())
                    self.assertIn(("speed_display", (0.0,), (0.0,)), events)
                    self.assertEqual(hub.latest("/star-citizen/speed_units"), ("kph",))
                    self.assertTrue(plugin.triggers["switch_altitude_units"].execute())
                    self.assertAlmostEqual(hub.latest("/star-citizen/altitude_display")[0], 1000)
                    self.assertEqual(hub.latest("/star-citizen/altitude_units"), ("ft",))
                    self.assertEqual(plugin._cockpit.post("units", {"instrument": "speed"})[0], 200)
                    self.assertEqual(plugin._cockpit.post("units", {"instrument": "xyz"})[0], 400)
                    instruments.output_values.return_value = {speed: (44.704,)}
                    client._publish_vehicle_telemetry(None, instruments, object())
                    self.assertAlmostEqual(hub.latest("/star-citizen/speed_display")[0], 100)
                    self.assertIsNone(hub.latest("/star-citizen/altitude_display"))
                    instruments.output_values.return_value = {speed: (149_896_229.0,)}
                    client._publish_vehicle_telemetry(None, instruments, object())
                    self.assertAlmostEqual(hub.latest("/star-citizen/speed_display")[0], 50)
                    self.assertEqual(hub.latest("/star-citizen/speed_display_units"), ("% c",))
                    self.assertEqual(hub.latest("/star-citizen/speed_units"), ("mph",))
                    self.assertEqual(telemetry.instrument_values("speed", 10, "kph")["speed_display"], (36.0,))
                finally:
                    unsubscribe()
            viewer = plugin.input_viewers["Star Citizen Telemetry"]()
            self.addCleanup(viewer.deleteLater)
            self.addCleanup(viewer.unhook)
            client._publish_vehicle_telemetry((("My ship", "Gladius"), {"gear": "deployed"}))
            viewer._source.flush()
            viewer._flush()
            self.assertIn("Landing gear  State=deployed  /star-citizen/gear", viewer.log.toPlainText())
            self.assertEqual(hub.latest("/star-citizen/gear"), ("deployed",))
            self.assertEqual(hub.latest("/star-citizen/vehicle/class"), ("Gladius",))
            client._publish_vehicle_telemetry((("Entity_01", "AEGS_Gladius"), {}))
            self.assertEqual(hub.latest("/star-citizen/vehicle/display-name"), ("Aegis Gladius",))
            game_schema = make_game_schema(boost=True)
            types = next(file for file in game_schema.file if file.name.endswith('/types.proto'))
            api = next(file for file in game_schema.file if file.service)
            game = types.message_type.add(name="GameFrame")
            game.field.add(name="ready", number=1, type=descriptor_pb2.FieldDescriptorProto.TYPE_BOOL)
            game.field.add(name="fps", number=2, type=descriptor_pb2.FieldDescriptorProto.TYPE_FLOAT)
            response = next(message for message in api.message_type if message.name == "TelemetryStreamResponse")
            response.field.add(name="game", number=9, type=descriptor_pb2.FieldDescriptorProto.TYPE_MESSAGE,
                               type_name=".sc.game.telemetry.v1.GameFrame")
            catalog = build_catalog(game_schema.SerializeToString())
            panel = instance.plugin_module.panels["Settings"]
            with (
                patch.object(telemetry, "save_telemetry_schema"),
                patch.object(profile, "plugin_input_modules", return_value=(instance.plugin_module,)),
            ):
                panel._apply_schema("StarCitizen.exe", game_schema.SerializeToString(), catalog, "")
            self.assertIn(catalog.held["game/ready"].button, instance.plugin_module.service.buttons)
            for item in telemetry.CONNECTION_BUTTONS.values():
                self.assertIn(f"telemetry:{item.button}", instance.plugin_module._inputs)
                self.assertTrue(client.supports_input(item.button))
            self.assertEqual(hub.command("/star-citizen/game/fps").arguments[0].kind, "number")
            frame = catalog.frame_class()
            frame.game.ready = True
            frame.game.fps = 59.5
            client._publish_vehicle_telemetry(catalog.snapshot(frame), catalog, frame)
            self.assertEqual(hub.latest("/star-citizen/game/ready"), ("on",))
            self.assertEqual(hub.latest("/star-citizen/game/fps"), (59.5,))
            from gremlin.actions import convert_condition
            from gremlin.input_item import BaseModuleCondition, ModuleConditionWidget

            entry = next(e for e in instance.plugin_module.registered_conditions if e.name == "Star Citizen telemetry")
            condition = BaseModuleCondition()
            widget = ModuleConditionWidget(condition)
            self.addCleanup(widget.deleteLater)
            provider, inputs, tests = widget.findChildren(QtWidgets.QComboBox)
            provider.setCurrentIndex(provider.findData(entry.id))
            self.assertFalse(condition.is_valid())
            pulse = next(item for item in catalog.buttons.values() if item.address == "/star-citizen/game/ready/changed")
            inputs.setCurrentIndex(inputs.findData(pulse.address))
            self.assertEqual(tests.count(), 2)
            client.current_button = pulse.button
            self.assertTrue(convert_condition(condition)(None, None))
            tests.setCurrentIndex(tests.findData("false"))
            self.assertFalse(convert_condition(condition)(None, None))
            client.current_button = None
            self.assertTrue(convert_condition(condition)(None, None))
            inputs.setCurrentIndex(inputs.findData("/star-citizen/game/fps"))
            self.assertEqual(tests.count(), 8)
            lower, upper = widget.findChildren(QtWidgets.QDoubleSpinBox)
            lower.setValue(59.5)
            upper.setValue(60)
            for test, expected in {
                "equal": True, "not_equal": False, "less": False, "greater": False,
                "less_equal": True, "greater_equal": True, "inside": True, "outside": False,
            }.items():
                with self.subTest(test=test):
                    tests.setCurrentIndex(tests.findData(test))
                    self.assertEqual(upper.isHidden(), test not in ("inside", "outside"))
                    restored = BaseModuleCondition()
                    restored.from_xml(condition.to_xml())
                    self.assertEqual(restored.input_key, "/star-citizen/game/fps")
                    self.assertEqual(convert_condition(restored)(None, None), expected)
            lower.setValue(61)
            self.assertFalse(condition.is_valid())
            lower.setValue(60)
            self.assertTrue(convert_condition(condition)(None, None))
            tests.setCurrentIndex(tests.findData("not_equal"))
            numeric = convert_condition(condition)
            self.assertTrue(numeric(None, None))
            self.assertIsNone(hub.latest("/star-citizen/gear"))
            client._publish_vehicle_telemetry(None, catalog, catalog.frame_class())
            self.assertIsNone(hub.latest("/star-citizen/game/fps"))
            self.assertFalse(numeric(None, None))
            instance.unload_plugin_module()
            self.assertFalse(numeric(None, None))
            self.assertIsNone(hub.command("/star-citizen/game/fps"))
            self.assertFalse(evaluate_module_condition(condition_id, profile))
            self.assertIsNone(hub.latest("/star-citizen/gear"))

    def test_adding_plugin_installs_web_pages_and_preserves_command_bindings(self):
        from PySide6 import QtWidgets
        from gremlin import base_profile, config, delivered_plugins, joystick_handling, shared_state, user_plugin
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
            action_schema = build_catalog(make_game_schema(actions=True).SerializeToString())
            plugin.mapping_schema = "5.0"
            with patch.object(telemetry, "mapping_catalog", return_value=action_schema):
                self.assertTrue(plugin.mapping_supports_actions())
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
            self.assertEqual(len(settings_buttons), 5)
            self.assertIs(plugin.bitfocus, profile.bitfocus)
            self.assertIn("Validate GEX Configuration…", [button.text() for button in settings_buttons])
            self.assertEqual(len({(button.width(), button.height()) for button in settings_buttons}), 1)
            self.assertLess(settings_buttons[0].width(), settings_panel.width())
            dropdowns = settings_panel.findChildren(QtWidgets.QComboBox)
            self.assertEqual(len(dropdowns), 3)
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
            cockpit_gear = find_overlay_input("60df6ccf-a32f-4e6c-af87-5cb948cd6f4e", profile=profile)
            self.assertTrue(cockpit_gear.hasContainers)
            self.assertEqual(len(plugin.web_panels), 8)
            cockpit, = (page for page in plugin.web_panels if page.list_in_index)
            self.assertEqual(cockpit.name, "Star Citizen Cockpit")
            cockpit.mounted_prefix = "/test-cockpit/"
            status, body, mime = cockpit.handler("")
            self.assertEqual((status, mime), (200, "text/html; charset=utf-8"))
            self.assertIn(b"Telemetry schema", body)
            self.assertIn(b"/test-cockpit/#main", plugin.web_panels[0].handler("")[1])

            first = scene.pages[1]
            scene.rename_page("My custom Star Citizen panel", first["id"])
            plugin.on_added()
            self.assertEqual(len(scene.pages), len(panel_assets["PAGES"]) + 1)
            stations = panel_assets["COCKPIT_IDS"]
            self.assertEqual(len(stations), 10)
            self.assertNotIn("ship", stations)
            self.assertIsNone(scene.page_by_id(panel_assets["RETIRED_SHIP_ID"]))
            self.assertNotIn("flight", stations)
            self.assertIsNone(scene.page_by_id(panel_assets["RETIRED_FLIGHT_ID"]))
            for key, ident in stations.items():
                page = scene.page_by_id(ident)
                self.assertEqual(tuple(page["canvas"][k] for k in ("width", "height", "capture_width", "capture_height")),
                                 (1920, 1080, 1920, 1080))
                self.assertEqual(page["canvas"]["background_mode"], "websocket")
                self.assertTrue(any(w["name"] == "Ship name" for w in page["widgets"]))
                for item in page["widgets"]:
                    self.assertLessEqual(item["x"] + item["w"], page["canvas"]["width"], item["name"])
                    self.assertLessEqual(item["y"] + item["h"], page["canvas"]["height"], item["name"])
                self.assertEqual(any(w["style"].get("web_component") == f"sc:{key}:shields" for w in page["widgets"]),
                                 key not in ("combat", "emotes", "ifcs", "environment"))
                for destination in stations.values():
                    self.assertTrue(any(w["style"].get("web_target_page_id") == destination
                                        or destination in str(w.get("containers")) for w in page["widgets"]))
            main = scene.page_by_id(stations["main"])
            faders, = [w for w in main["widgets"] if w["style"].get("web_component") == "sc:main:limiters"]
            shields, = [w for w in main["widgets"] if w["style"].get("web_component") == "sc:main:shields"]
            self.assertGreater(faders["x"], shields["x"] + shields["w"])
            self.assertEqual((faders["y"], faders["h"]), (shields["y"], shields["h"]))
            self.assertGreaterEqual(faders["w"], 360)
            self.assertGreaterEqual(faders["h"], 700)
            self.assertFalse(any(w["name"] == "Vehicle class" for w in main["widgets"]))
            instruments = [w for w in main["widgets"] if w["name"] in ("Speed", "Altitude", "Heading")]
            self.assertEqual(len(instruments), 3)
            for display in instruments:
                self.assertEqual(display["style"]["segment_decimals"], 0)
                display["style"]["segment_decimals"] = 2
            self.assertTrue(panel_assets["configure_instruments"](main))
            self.assertTrue(all(w["style"]["segment_decimals"] == 0 for w in instruments))
            self.assertFalse(panel_assets["configure_instruments"](main))
            for key in ("speed", "altitude"):
                self.assertTrue(any(w["style"].get("web_component") == f"sc:main:{key}-units" for w in main["widgets"]))
                display, = [w for w in instruments if w["binding"]["telemetry_address"] == f"/star-citizen/{key}_display"]
                self.assertTrue(display["style"]["web_smooth"])
                self.assertTrue(display["style"]["web_whole"])
            self.assertEqual(len({w["y"] for w in instruments}), 1)
            for station in stations.values():
                page = scene.page_by_id(station)
                nav = [w for w in page["widgets"] if w["style"].get("cockpit_sound") == "navigation" and w["y"] == 64]
                self.assertEqual(len(nav), len(stations))
                self.assertEqual([w["label"] for w in nav if w["binding"]["invert"]], [page["name"].split()[-1]])
                self.assertFalse(any(w["label"] == "SHIELD ALLOCATION" for w in page["widgets"]))
            lamps = {w["name"]: w for w in main["widgets"] if w["type"] == "gps_button"}
            self.assertNotIn("Flight ready", lamps)
            jump = lamps["Quantum / Jump"]
            self.assertEqual(jump["binding_y"]["telemetry_match"], "traveling")
            self.assertEqual(jump["binding_y"]["telemetry_address"], "/star-citizen/vehicle/quantum-travel/state")
            mapped = find_overlay_input(jump["id"], profile=profile)
            self.assertEqual(next(iter(mapped.containers)).getActions()[0].command, "v_toggle_qdrive_engagement")
            self.assertEqual(lamps["ATC landing"]["w"], lamps["ATC loading"]["w"])
            self.assertEqual(lamps["Toggle doors"]["binding_y"]["telemetry_match"], "closed")
            self.assertEqual(lamps["Toggle door locks"]["binding_y"]["telemetry_match"], "locked")
            from gremlin.ui.obs_overlay import bindings
            from gremlin.ui.obs_overlay.blink import OverlayBlinkTracker
            from gremlin.ui.obs_overlay.widgets import _annunciator_color

            for name in ("Landing gear", "VTOL", "Wings / transform", "Toggle exterior lights", "Toggle doors",
                         "Toggle door locks", "Power", "Engines", "Shields", "Weapons", "Coupled"):
                widget = lamps[name]
                self.assertTrue(widget["label"])
                self.assertTrue(widget["style"]["show_label"])
                self.assertEqual(widget["style"]["annunciator_icon_position"], "left")
                self.assertTrue(Path(widget["style"]["image_path"]).is_file())
            coupled = lamps["Coupled"]
            self.assertEqual(coupled["binding_y"]["telemetry_address"], "/star-citizen/vehicle/flight/settings/ifcs-coupled/enabled")
            mapped = find_overlay_input(coupled["id"], profile=profile)
            self.assertEqual(next(iter(mapped.containers)).getActions()[0].command, "v_ifcs_vector_decoupling_toggle")
            ifcs = scene.page_by_id(stations["ifcs"])
            self.assertEqual([w["style"].get("web_component") for w in ifcs["widgets"] if w["y"] >= 130],
                             ["sc:ifcs:actions"])
            self.assertEqual(coupled["flash_binding"]["telemetry_address"], coupled["binding_y"]["telemetry_address"])
            self.assertEqual(coupled["flash_binding"]["telemetry_match"], "off")
            self.assertEqual(_annunciator_color(coupled["style"], False, True).name(), "#429cff")
            for state, light, flashing in (("on", True, False), ("off", False, True), (None, False, False)):
                with patch.object(bindings, "_message_argument", return_value=state):
                    value = bindings._push_button_state(coupled, pressed=False)
                    self.assertEqual(value, (False, light))
                    self.assertEqual(OverlayBlinkTracker().is_active(coupled, value), flashing)
            lamp = lamps["Toggle exterior lights"]
            self.assertEqual(lamp["label"], "LIGHTS")
            self.assertEqual(lamp["style"]["annunciator_icon_opacity"], .75)
            ping = lamps["Ping"]
            self.assertEqual(ping["style"]["web_component"], "control:v_invoke_ping")
            self.assertGreater(ping["x"], lamps["ATC loading"]["x"] + lamps["ATC loading"]["w"])
            native_ping = find_overlay_input(ping["id"], profile=profile)
            self.assertEqual(next(iter(native_ping.containers)).getActions()[0].command, "v_invoke_ping")
            self.assertEqual(lamp["binding_y"]["telemetry_address"], "/star-citizen/lights")
            self.assertEqual(lamp["binding_y"]["telemetry_match"], "on")
            native_light = find_overlay_input(lamp["id"], profile=profile)
            self.assertEqual(next(iter(native_light.containers)).getActions()[0].command, "v_lights")
            for item in (lamp, lamps["ATC landing"], lamps["ATC loading"], lamps["Toggle doors"], lamps["Toggle door locks"]):
                self.assertTrue(find_overlay_input(item["id"], profile=profile).hasContainers)
            self.assertNotIn("Lights", lamps)
            for primary in ("Landing gear", "VTOL", "Wings / transform", "Coupled"):
                for utility in ("Toggle doors", "Toggle door locks", "Toggle exterior lights"):
                    self.assertGreater(lamps[primary]["w"], lamps[utility]["w"])
                    self.assertGreater(lamps[primary]["h"], lamps[utility]["h"])
            for label in ("Landed", "Breathable air", "Sensors", "Life support", "NAV", "SCM"):
                self.assertEqual(lamps[label]["style"]["annunciator_button_mode"], "indicator")
            for top, bottom, path in (("Landed", "Sensors", "sensors"), ("Breathable air", "Life support", "life-support")):
                self.assertEqual(lamps[bottom]["binding_y"]["telemetry_address"], "/star-citizen/" + path)
                self.assertEqual(lamps[top]["x"], lamps[bottom]["x"])
                self.assertLess(lamps[top]["y"] + lamps[top]["h"], lamps[bottom]["y"])
                self.assertLessEqual(lamps[bottom]["y"] + lamps[bottom]["h"], 500)
            for label in ("Landing gear", "VTOL", "Wings / transform", "Power", "Engines", "Shields", "Weapons"):
                widget = lamps[label]
                self.assertEqual(widget["style"]["annunciator_button_mode"], "momentary")
                self.assertTrue(widget["style"]["svg_annunciator"])
                self.assertEqual(widget["style"]["annunciator_effect"], "classic")
                self.assertTrue(find_overlay_input(widget["id"], profile=profile).hasContainers)
            self.assertFalse(any(w["name"] in ("Vehicle status background", "Operator stations background",
                                              "Live switches and game actions") for w in main["widgets"]))
            self.assertTrue(Path(main["widgets"][0]["style"]["image_path"]).is_file())
            data = scene.page_by_id(stations["debug"])
            self.assertEqual(data["name"], "SC · Data")
            readings = {w["name"] for w in data["widgets"] if w["type"] == "segment_display"}
            self.assertTrue({"Speed", "Heading", "Boost reserves", "Destination", "Ping (ms)"} <= readings)
            for unit in ("speed", "altitude"):
                self.assertTrue(any(w["style"].get("web_component") == f"sc:debug:{unit}-units"
                                    for w in data["widgets"]))
            gear = lamps["Landing gear"]
            self.assertEqual(gear["style"]["annunciator_button_mode"], "momentary")
            self.assertEqual(gear["binding_y"]["telemetry_address"], "/star-citizen/gear")
            self.assertTrue(find_overlay_input(gear["id"], profile=profile).hasContainers)
            for station, expected in (("emotes", {"actions"}), ("scanning", {"scanner", "shields"}),
                                      ("environment", {"readings"}),
                                      ("mining", {"scanner", "shields", "limiters"}), ("salvage", {"scanner", "shields"}),
                                      ("combat", {"target", "actions", "limiters", "countermeasure-counts"})):
                widgets = [w for w in scene.page_by_id(stations[station])["widgets"] if w["y"] >= 130]
                components = [w["style"].get("web_component", "") for w in widgets]
                self.assertCountEqual([c for c in components if c.startswith("sc:")],
                                      [f"sc:{station}:{part}" for part in expected])
                if station == "environment":
                    self.assertEqual({w["name"] for w in widgets if w["type"] == "segment_display"},
                                     {"Pressure", "Atmospheric density"})
                    helmet = next(w for w in widgets if w["name"] == "Toggle helmet")
                    self.assertTrue(helmet["style"]["svg_annunciator"])
                    self.assertEqual(helmet["binding_y"]["telemetry_address"], "/star-citizen/actor/state/helmet-equipped")
                    self.assertTrue(find_overlay_input(helmet["id"], profile=profile).hasContainers)
                else:
                    self.assertFalse(any(w["type"] == "segment_display" for w in widgets))
                if station == "emotes":
                    self.assertEqual(len(widgets), 1)
            combat_widgets = scene.page_by_id(stations["combat"])["widgets"]
            for name in ("Toggle gimbal lock", "Toggle staggered fire", "Toggle lead / lag PIP"):
                button = next(w for w in combat_widgets if w["name"] == name)
                self.assertTrue(button["style"]["svg_annunciator"])
                self.assertTrue(button["binding_y"]["telemetry_address"])
                self.assertTrue(find_overlay_input(button["id"], profile=profile).hasContainers)
            self.assertEqual(scene.page_by_id(first["id"])["name"], "My custom Star Citizen panel")

            # Simulate a saved v13 profile with a customized Flight layout and stale Debug page.
            from gremlin.ui import obs_overlay
            from gremlin.ui.obs_overlay.model import OVERLAY_CONFIG_KEY

            old = scene.add_page("SC · Flight", activate=False, output_mode="web")
            old["id"] = panel_assets["RETIRED_FLIGHT_ID"]
            data["name"] = "SC · Debug"
            speed = next(w for w in data["widgets"] if w["name"] == "Speed")
            data["widgets"].remove(speed)
            speed.update(x=42)
            speed["binding"]["telemetry_address"] = "/custom/speed"
            old["widgets"].append(speed)
            scene.set_active_page(old["id"])
            previous = plugin.to_xml()
            previous.set("cockpit-layout-version", "13")
            with tempfile.TemporaryDirectory() as folder, patch.object(obs_overlay.OverlayManager, "instance", manager):
                filename = Path(folder) / "cockpit.xml"
                profile.setProfileFile(str(filename))
                plugin.from_xml(previous)
                plugin._install_web_panels()
                self.assertTrue(plugin._panels_installed)
                self.assertIn('cockpit-layout-version="21"', filename.read_text(encoding="utf-8"))
                saved = json.loads(filename.with_suffix(".json").read_text(encoding="utf-8"))[OVERLAY_CONFIG_KEY]
                for snapshot in (profile.overlay_layout_at_load, saved):
                    pages = {p["id"]: p for p in snapshot["pages"]}
                    self.assertNotIn(old["id"], pages)
                    self.assertEqual(pages[stations["debug"]]["name"], "SC · Data")
                    moved = next(w for w in pages[stations["debug"]]["widgets"] if w["id"] == speed["id"])
                    self.assertEqual(moved["binding"]["telemetry_address"], "/custom/speed")
                reopened = OverlayScene(bind_events=False)
                with patch.object(profile, "overlay_layout_at_load", None):
                    self.assertTrue(reopened.load_for_profile(profile))
                self.assertIsNone(reopened.page_by_id(old["id"]))
                self.assertEqual(reopened.page_by_id(stations["debug"])["name"], "SC · Data")
                self.assertEqual(reopened.widget_by_id(speed["id"])["binding"]["telemetry_address"], "/custom/speed")
                profile.setProfileFile(None)

            name = "Landing gear"
            plugin.set_game_command(name, "landing", 250)
            plugin.triggers[name].mode = "Default"
            xml = plugin.to_xml()
            plugin.detach()
            restored = plugin_class(profile, instance_id=plugin.id)
            self.addCleanup(restored.detach)
            restored.from_xml(xml)
            self.assertTrue(restored._panels_installed)
            self.assertEqual(restored.mapping_schema, "5.0")
            self.assertEqual(restored.triggers[name].mode, "Default")
            restored.service = Mock()
            restored.service.trigger.return_value = True
            self.assertTrue(restored.triggers[name].execute())
            restored.service.trigger.assert_called_once_with("landing", 250)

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
        for item in telemetry.CONNECTION_BUTTONS.values():
            for buttons in (telemetry.BUTTONS, catalog.buttons, other_build.buttons, telemetry.mapping_buttons("unknown")):
                self.assertEqual(buttons[item.button], item)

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

    def test_ship_catalog_refresh_is_independent_and_keeps_last_good_names(self):
        panel = SimpleNamespace(_set_refresh_status=Mock())
        config = SimpleNamespace(star_citizen_ship_names={})
        worker = configuration.SchemaRefresh()
        worker.names_ready.connect(lambda names, error: plugin_module.StarCitizenPanel._apply_ship_names(panel, names, error))
        with tempfile.TemporaryDirectory() as folder, patch.object(plugin_module, "Configuration", return_value=config):
            archive = Path(folder) / "Data.p4k"
            with zipfile.ZipFile(archive, "w", compression=zipfile.ZIP_DEFLATED) as pak:
                pak.writestr("Data/Localization/English/global.ini",
                             "\ufeffvehicle_NameTEST_Ship=New Model\nvehicle_NameTEST_Ship_short=Short\n")
            worker.refresh_names(archive)
            self.assertEqual(config.star_citizen_ship_names, {"test_ship": "New Model"})
            with zipfile.ZipFile(archive, "w") as pak:
                pak.writestr("Data/Localization/English/global.ini", "No labels")
            worker.refresh_names(archive)
            self.assertIn("failed", panel._set_refresh_status.call_args.args[0])
            self.assertEqual(config.star_citizen_ship_names, {"test_ship": "New Model"})

    def test_binding_schemas_follow_the_selected_archive(self):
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
                bindings.save_mapping_schema(root / f"{edition}.json", archive, bindings.read_default_bindings(archive))
            live_source, live = bindings.load_mapping_schema(root / "LIVE.json")
            eptu_source, eptu = bindings.load_mapping_schema(root / "EPTU.json")
            self.assertEqual(Path(live_source).parent.name, "LIVE")
            self.assertEqual(Path(eptu_source).parent.name, "EPTU")
            self.assertIn(bindings.DefaultBinding("flight", "landing", "keyboard", "j"), live)
            self.assertIn(bindings.DefaultBinding("flight", "landing", "keyboard", "ralt+k"), eptu)
            self.assertIn(bindings.DefaultBinding("flight", "landing", "joystick", "js2_button7"), eptu)
            self.assertIn(bindings.DefaultBinding("flight", "tilt", "unbound", ""), eptu)

    def test_installation_picker_supports_a_build_folder_and_a_shared_library(self):
        from PySide6 import QtWidgets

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
                self.assertEqual(installation.choose_build_file(None, executable, str(ptu / executable)), live / executable)
                self.assertEqual(browse.call_args.args[2], str(ptu))
            with (
                patch.object(QtWidgets.QFileDialog, "getExistingDirectory", return_value=str(cache)),
                patch.object(
                    QtWidgets.QInputDialog, "getItem", return_value=(str(ptu.relative_to(cache)), True),
                ) as select,
            ):
                self.assertEqual(installation.choose_build_file(None, "Data.p4k"), ptu / "Data.p4k")
                self.assertEqual(select.call_args.args[3], [str(live.relative_to(cache)), str(ptu.relative_to(cache))])
                self.assertEqual(installation.choose_build_file(None, executable, str(ptu / executable)), ptu / executable)
                self.assertEqual(select.call_args.args[4], 1)


class StarCitizenVersionTests(unittest.TestCase):
    def test_synchronized_schema_requires_a_readable_saved_catalog(self):
        from gremlin.config import Configuration

        settings = {}
        with patch.dict(Configuration()._data, {"star_citizen_telemetry_schema": settings}):
            self.assertFalse(telemetry.has_synchronized_schema())
            settings["descriptor"] = "invalid"
            self.assertFalse(telemetry.has_synchronized_schema())
            settings["descriptor"] = make_game_schema().SerializeToString().hex()
            self.assertTrue(telemetry.has_synchronized_schema())
            settings["schema_revisions"] = {"5.0": {"build": settings.pop("descriptor")}}
            self.assertTrue(telemetry.has_synchronized_schema())

    def test_listener_owner_selects_build_and_revision(self):
        from PySide6 import QtCore

        self.app = QtCore.QCoreApplication.instance() or QtCore.QCoreApplication([])
        with tempfile.TemporaryDirectory() as folder:
            live = Path(folder) / "LIVE" / "Bin64" / "StarCitizen.exe"
            ptu = Path(folder) / "PTU" / "Bin64" / "StarCitizen.exe"
            for path in (live, ptu):
                path.parent.mkdir(parents=True)
                path.touch()
            listeners = [
                SimpleNamespace(pid=101, status=installation.psutil.CONN_LISTEN,
                                laddr=SimpleNamespace(ip="127.0.0.1", port=2942)),
                SimpleNamespace(pid=102, status=installation.psutil.CONN_LISTEN,
                                laddr=SimpleNamespace(ip="127.0.0.1", port=3942)),
            ]
            paths = {101: live, 102: ptu}
            def version_info(path, _):
                return {
                    "FileVersionMS": (4 << 16) | 10 if Path(path) == live else 5 << 16,
                    "FileVersionLS": (205 << 16) | 26720,
                }

            with (
                patch.object(installation.psutil, "net_connections", return_value=listeners),
                patch.object(installation.psutil, "Process", side_effect=lambda pid: SimpleNamespace(exe=lambda: str(paths[pid]))),
                patch.object(installation.win32api, "GetFileVersionInfo", side_effect=version_info),
            ):
                live_build = installation.running_build("127.0.0.1:2942")
                ptu_build = installation.running_build("localhost:3942")
                self.assertEqual((live_build.channel, live_build.revision), ("LIVE", "4.10"))
                self.assertEqual((ptu_build.channel, ptu_build.revision, ptu_build.version), ("PTU", "5.0", "5.0.205.26720"))
                self.assertIsNone(installation.running_build("127.0.0.1:1111"))

    def test_schema_cache_reuses_exact_builds_and_deduplicates_patches_in_revision(self):
        from dataclasses import replace
        from gremlin.config import Configuration

        config = Configuration()
        old_schema = make_game_schema().SerializeToString()
        new_schema = make_game_schema(boost=True, idle=True).SerializeToString()
        tech_schema = make_game_schema(boost=True, idle=True).SerializeToString()
        live = installation.GameBuild(Path("C:/SC/LIVE/Bin64/StarCitizen.exe"), "LIVE", "4.10.201.48085", 121, 100)
        ptu = installation.GameBuild(Path("C:/SC/PTU/Bin64/StarCitizen.exe"), "PTU", "5.0.205.26720", 122, 101)
        ptu_patch = replace(ptu, version="5.0.206.128", modified_ns=102)
        tech = installation.GameBuild(Path("C:/SC/TECH-PREVIEW/Bin64/StarCitizen.exe"), "TECH_PREVIEW", "5.0.210.57", 125, 103)
        with (
            patch.dict(config._data, {"star_citizen_telemetry_schema": {}}),
            patch.object(config, "save"),
        ):
            for build, descriptor in ((live, old_schema), (ptu, new_schema), (tech, tech_schema)):
                telemetry._remember_build_schema(build, descriptor)
            revisions = config.star_citizen_telemetry_schema["schema_revisions"]
            self.assertEqual({revision: len(schemas) for revision, schemas in revisions.items()}, {"4.10": 1, "5.0": 1})
            self.assertIs(telemetry._cached_build_catalog(ptu), telemetry._cached_build_catalog(tech))
            self.assertIsNone(telemetry._cached_build_catalog(ptu_patch))
            old_catalog = telemetry._cached_build_catalog(live)
            new_catalog = telemetry._cached_build_catalog(ptu)
            self.assertEqual(old_catalog.held["lights"].button, new_catalog.held["lights"].button)
            self.assertNotIn(("vehicle/boost", "engaged"), old_catalog.inputs)
            self.assertIn(new_catalog.inputs["vehicle/boost", "engaged"].button, telemetry.known_buttons())
            self.assertIn("vehicle/boost", {command.path for command in telemetry.known_commands()})

    def test_patch_import_keeps_compatible_ids_and_deprecated_entries(self):
        from dataclasses import replace
        from gremlin.config import Configuration

        config = Configuration()
        original = installation.GameBuild(Path("C:/SC/PTU/Bin64/StarCitizen.exe"), "PTU", "5.0.205.1", 12, 1)
        updated = replace(original, version="5.0.206.1", modified_ns=2)
        before = make_game_schema(boost=True, idle=True, actions=True).SerializeToString()
        after = make_game_schema(boost=True, idle=False, actions=True).SerializeToString()
        with patch.dict(config._data, {"star_citizen_telemetry_schema": {}}), patch.object(config, "save"):
            telemetry._remember_build_schema(original, before, preferred=True)
            old = telemetry.mapping_catalog("5.0")
            retired = old.inputs["vehicle/boost", "idle"]
            unchanged = old.inputs["vehicle/boost", "engaged"]
            telemetry._remember_build_schema(updated, after, preferred=True)
            new = telemetry.mapping_catalog("5.0")
            self.assertEqual(new.inputs["vehicle/boost", "engaged"], unchanged)
            self.assertNotIn(retired.button, telemetry.mapping_buttons("5.0"))
            self.assertEqual(telemetry.known_buttons()[retired.button], retired)
            self.assertTrue(telemetry.schema_supports_actions("5.0", new))
            self.assertFalse(telemetry.schema_supports_actions("4.10", new))

    def test_replacing_an_unversioned_descriptor_retains_its_previous_capabilities(self):
        from gremlin.config import Configuration

        config = Configuration()
        old_schema = make_game_schema(boost=True, idle=True).SerializeToString()
        new_schema = make_game_schema(boost=True, idle=False).SerializeToString()
        old_catalog = build_catalog(old_schema)
        new_catalog = build_catalog(new_schema)
        build = installation.GameBuild(Path("C:/SC/PTU/Bin64/StarCitizen.exe"), "PTU", "5.0.205.1", 10, 1)
        with (
            patch.dict(config._data, {"star_citizen_telemetry_schema": {"descriptor": old_schema.hex()}}),
            patch.object(config, "save"),
            patch.object(telemetry, "read_build", return_value=build),
        ):
            self.assertEqual(telemetry.save_telemetry_schema(build.executable, new_schema, new_catalog), "5.0")
            retired = old_catalog.inputs["vehicle/boost", "idle"]
            self.assertIn(retired.button, telemetry.known_buttons())
            self.assertNotIn(retired.button, telemetry.mapping_buttons("5.0"))
            self.assertNotIn("unknown", telemetry.schema_revisions())

    def test_unknown_revision_waits_for_import_without_calling_the_game_rpc(self):
        from gremlin.config import Configuration

        build = installation.GameBuild(Path("C:/SC/PTU/Bin64/StarCitizen.exe"), "PTU", "5.0.205.1", 10, 1)
        channel = Mock()
        config = Configuration()
        descriptor = make_game_schema(actions=True).SerializeToString()
        with (
            patch.dict(config._data, {"star_citizen_telemetry_schema": {}}),
            patch.object(config, "save"),
            patch.object(telemetry, "telemetry_enabled", return_value=False),
            patch.object(telemetry, "running_build", return_value=build),
            patch.object(telemetry, "_wait_for_channel", return_value=True),
            patch("grpc.insecure_channel", return_value=channel),
        ):
            client = StarCitizenClient.klass()
            self.addCleanup(client.close)
            with patch.object(client._closed, "wait", side_effect=lambda _: client._closed.set()):
                client._read_telemetry()
            self.assertIn("compatible", client.status)
            channel.unary_stream.assert_not_called()
            channel.unary_unary.assert_not_called()
            telemetry._remember_build_schema(build, descriptor, preferred=True)
            catalog, extracted, error = client._select_running_catalog(build)
            self.assertFalse(error)
            self.assertIsNone(extracted)
            self.assertTrue(catalog.supports_actions)

    def test_retired_410_is_not_offered_or_streamed(self):
        build = installation.GameBuild(Path("C:/SC/LIVE/Bin64/StarCitizen.exe"), "LIVE", "4.10.201.48085", 10, 1)
        frame = protocol.TelemetryFrame()
        frame.vehicle.state.class_name = "test-ship"
        channel = Mock()
        channel.unary_stream.return_value.return_value = iter((frame,))
        with (
            patch.object(telemetry, "telemetry_enabled", return_value=False),
            patch.object(telemetry, "running_build", return_value=build),
            patch.object(telemetry, "_wait_for_channel", return_value=True),
            patch.object(telemetry, "read_telemetry_schema", side_effect=OSError("Unavailable")),
            patch.object(telemetry, "_cached_build_catalog", return_value=None),
            patch.object(telemetry, "_telemetry_metadata") as auth,
            patch("grpc.insecure_channel", return_value=channel),
        ):
            client = StarCitizenClient.klass()
            self.addCleanup(client.close)
            with patch.object(client._closed, "wait", side_effect=lambda _: client._closed.set()):
                client._read_telemetry()
            auth.assert_not_called()
            channel.unary_unary.assert_not_called()
            channel.unary_stream.assert_not_called()
            self.assertNotIn(build.revision, telemetry.schema_revisions())
            self.assertIn("retired", client._select_running_catalog(build)[2])

    def test_releasing_a_held_input_after_a_switch_uses_its_original_definition(self):
        from gremlin import shared_state

        with patch.object(telemetry, "telemetry_enabled", return_value=False):
            client = StarCitizenClient.klass()
        self.addCleanup(client.close)
        active = build_catalog(make_game_schema().SerializeToString())
        replacement = build_catalog(make_game_schema(lights=False).SerializeToString())
        client._catalog = active
        client._profile_started()
        button = active.held["lights"].button
        with (
            patch.object(shared_state, "is_running", True),
            patch.object(client, "_emit_button") as emit,
        ):
            client._emit_inputs(client._activation, (), frozenset({button}))
            client._catalog = replacement
            client._emit_inputs(client._activation, (), frozenset())
        self.assertEqual([call.args[1] for call in emit.call_args_list], [active.held["lights"]] * 2)
        self.assertEqual([call.args[4] for call in emit.call_args_list], [True, False])
        self.assertFalse(client.is_pressed(button))

    def test_channel_credentials_override_the_shared_fallback(self):
        def saved(channel=None):
            return {"PTU": "ptu-test", None: "common-test"}.get(channel, "")
        with (
            patch.object(telemetry, "saved_telemetry_passphrase", side_effect=saved),
            patch.dict(os.environ, {f"{telemetry.PASSPHRASE_ENVIRONMENT}_TECH_PREVIEW": "tech-test"}),
        ):
            self.assertEqual(telemetry._telemetry_metadata("LIVE"), (("authorization", "Bearer common-test"),))
            self.assertEqual(telemetry._telemetry_metadata("PTU"), (("authorization", "Bearer ptu-test"),))
            self.assertEqual(telemetry._telemetry_metadata("TECH_PREVIEW"), (("authorization", "Bearer tech-test"),))


class StarCitizenTelemetryTests(unittest.TestCase):
    def test_saved_passphrase_overrides_environment_and_can_be_cleared(self):
        telemetry.saved_telemetry_passphrase.cache_clear()
        self.addCleanup(telemetry.saved_telemetry_passphrase.cache_clear)
        with (
            patch.object(telemetry.win32cred, "CredWrite") as write,
            patch.object(telemetry.win32cred, "CredRead") as read,
            patch.object(telemetry.win32cred, "CredDelete") as delete,
            patch.dict(os.environ, {telemetry.PASSPHRASE_ENVIRONMENT: "test-env", telemetry.ENVIRONMENT_FLAG: "false"}),
        ):
            telemetry.save_telemetry_passphrase(" test-ui\n")
            self.assertEqual(write.call_args.args[0]["CredentialBlob"], "test-ui")
            read.return_value = {"CredentialBlob": "test-ui".encode("utf-16-le")}
            self.assertEqual(telemetry._telemetry_metadata(), (("authorization", "Bearer test-ui"),))
            telemetry.save_telemetry_passphrase(" ")
            delete.assert_called_once_with(telemetry._PASSPHRASE_TARGET, telemetry.win32cred.CRED_TYPE_GENERIC)
            read.side_effect = telemetry.WindowsError(telemetry.winerror.ERROR_NOT_FOUND, "CredRead", "")
            self.assertEqual(telemetry._telemetry_metadata(), (("authorization", "Bearer test-env"),))
            self.assertTrue(telemetry.telemetry_enabled())
            with patch.dict(os.environ, {telemetry.PASSPHRASE_ENVIRONMENT: ""}):
                self.assertEqual(telemetry._telemetry_metadata(), ())
                self.assertFalse(telemetry.telemetry_enabled())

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
        # Run just the input worker without installing global keyboard/mouse hooks.
        from gremlin.event_handler import EventListener
        from gremlin.fastqueue import FastQueue

        listener = EventListener()
        if getattr(listener, "_event_thread", None) is None:
            worker_state = patch.multiple(
                listener, create=True, _event_queue=FastQueue(), _event_event=threading.Event(), _event_thread=None
            )
            worker_state.start()
            cls.addClassCleanup(worker_state.stop)
            listener.startEventThread()
            cls.addClassCleanup(listener.stopEventThread)

    def setUp(self):
        from gremlin import base_profile, shared_state
        from gremlin.input_item import InputItem

        self.profile = base_profile.Profile()
        self.mode = self.profile.get_default_mode()
        self.guid = self.device.device_guid
        current_profile = patch.object(shared_state, "current_profile", self.profile)
        current_profile.start()
        self.addCleanup(current_profile.stop)
        device_node = self.profile.get_device_modes(self.guid, self.device.device_type, self.device.name)
        mode = device_node.ensure_mode_exists(self.mode)
        self.item = InputItem(mode, input_type=InputType.StarCitizen, input_id=1)
        mode.addInputItem(self.item)
        self.profile.setFilterDefaults(self.guid)

    def test_configure_dialog_follows_cursor_and_remembers_the_folder(self):
        from PySide6 import QtCore, QtGui, QtWidgets

        from gremlin import shared_state, util
        from gremlin.config import Configuration

        config = Configuration()
        source = Path("C:/RSI cache/StarCitizen/PTU/Bin64/StarCitizen.exe")
        main_window = QtWidgets.QMainWindow()
        main_window.getActiveScreen = self.app.primaryScreen
        center = self.app.primaryScreen().availableGeometry().center()
        main_window.setGeometry(80, 65, 640, 450)
        with (
            patch.dict(config._data, {"star_citizen_telemetry_schema": {}, "window_geo_loc": {}, "window_geo_size": {}}),
            patch.object(config, "save"),
            patch.object(shared_state, "ui", main_window),
            patch.object(QtGui.QCursor, "pos", return_value=center) as cursor,
            patch.object(configuration, "choose_build_file", return_value=source),
        ):
            panel = plugin_module.StarCitizenPanel(SimpleNamespace(
                profile=self.profile, service=None, mapping_schema=telemetry.BUILTIN_REVISION,
                telemetry_module_path="", telemetry_module_error="",
            ))
            panel.setParent(main_window)
            configure, = [
                button for button in panel.findChildren(QtWidgets.QPushButton)
                if button.text() == "Telemetry Configuration..."
            ]
            main_window.show()
            try:
                def first_open(dialog):
                    dialog.show()
                    self.app.processEvents()
                    self.assertLess((dialog.frameGeometry().center() - center).manhattanLength(), 15)
                    self.assertFalse(dialog._refresh_button.isEnabled())
                    self.assertFalse(dialog._names_button.isEnabled())
                    dialog._browse_button.click()
                    self.assertEqual(config.star_citizen_telemetry_schema["installation_folder"], str(source.parent.parent))
                    self.assertEqual(dialog._folder.text(), str(source.parent.parent))
                    with patch.object(panel, "_refresh_ship_names") as names:
                        dialog._names_button.click()
                        names.assert_called_once_with(source.parent.parent / "Data.p4k")
                        refresh.assert_not_called()
                    dialog._refresh_button.click()
                    dialog.move(110, 120)
                    dialog.reject()

                def reopen(dialog):
                    dialog.show()
                    self.app.processEvents()
                    self.assertLess((dialog.frameGeometry().center() - cursor.return_value).manhattanLength(), 15)
                    self.assertEqual(dialog._folder.text(), str(source.parent.parent))
                    dialog.reject()

                with (
                    patch.object(panel, "_refresh_telemetry") as refresh,
                    patch.object(configuration.StarCitizenConfigurationDialog, "exec", first_open),
                ):
                    configure.click()
                    refresh.assert_called_once_with(source)
                cursor.return_value = center + QtCore.QPoint(40, 25)
                with patch.object(configuration.StarCitizenConfigurationDialog, "exec", reopen):
                    configure.click()
            finally:
                util.delete_widget(panel)
                main_window.deleteLater()

    def test_passphrase_dialog_reflows_multiline_status_messages(self):
        from PySide6 import QtCore, QtTest, QtWidgets

        class Service(QtCore.QObject):
            status_changed = QtCore.Signal(str)
            status = "Waiting"

        parent = QtWidgets.QWidget()
        parent._schema_status_message = ""
        parent._schema_refresh_pending = False
        parent._plugin = SimpleNamespace(service=Service())
        self.addCleanup(parent.deleteLater)
        with patch.object(configuration, "saved_telemetry_passphrase", return_value=""):
            dialog = configuration.StarCitizenConfigurationDialog(parent)
        dialog.show()
        dialog.resize(480, 160)
        service = parent._plugin.service
        self.assertEqual(dialog._connection_row.icon.toolTip(), "Disconnected")
        service.connected = True
        service.status_changed.emit("Receiving telemetry")
        self.assertEqual(dialog._connection_row.icon.toolTip(), "Connected")
        service.connected = False
        message = "Connection failed.\n" + "Check the current telemetry passphrase in Star Citizen. " * 4
        dialog._show_result(message)
        parent._plugin.service.status_changed.emit(message)
        self.assertEqual(dialog._connection_row.icon.toolTip(), "Disconnected")
        dialog.set_refresh_state(message, False)
        QtTest.QTest.qWait(50)
        self.assertGreater(dialog.height(), 160)
        for label in (dialog._passphrase_status, dialog._connection_status, dialog._status):
            self.assertGreaterEqual(label.height(), label.heightForWidth(label.width()))
        dialog.set_refresh_state(message * 12, False)
        QtTest.QTest.qWait(50)
        self.assertGreater(dialog._scroll.verticalScrollBar().maximum(), 0)
        self.assertGreaterEqual(dialog._status.height(), dialog._status.heightForWidth(dialog._status.width()))
        dialog.hide()

    def test_options_masks_and_applies_telemetry_passphrase(self):
        from PySide6 import QtWidgets

        parent = QtWidgets.QWidget()
        parent._schema_status_message = ""
        parent._schema_refresh_pending = False
        parent._reconnect_telemetry = Mock()
        self.addCleanup(parent.deleteLater)
        with patch.object(configuration, "saved_telemetry_passphrase", return_value="test-saved"):
            dialog = configuration.StarCitizenConfigurationDialog(parent)
        self.assertEqual(dialog._passphrase.echoMode(), QtWidgets.QLineEdit.EchoMode.Password)
        self.assertEqual(dialog._passphrase.text(), "test-saved")
        toggle = dialog._show_passphrase
        self.assertFalse(toggle.icon().isNull())
        toggle.trigger()
        self.assertEqual(dialog._passphrase.echoMode(), QtWidgets.QLineEdit.EchoMode.Normal)
        self.assertEqual(dialog._passphrase.displayText(), "test-saved")
        self.assertEqual(toggle.toolTip(), "Hide passphrase")
        toggle.trigger()
        self.assertEqual(dialog._passphrase.echoMode(), QtWidgets.QLineEdit.EchoMode.Password)
        self.assertEqual(dialog._passphrase.text(), "test-saved")
        with patch.object(configuration, "saved_telemetry_passphrase", return_value="test-channel"):
            toggle.trigger()
            dialog._passphrase_scope.setCurrentIndex(1)
            self.assertFalse(toggle.isChecked())
            self.assertNotEqual(dialog._passphrase.displayText(), "test-channel")
            dialog._passphrase_scope.setCurrentIndex(0)
        with patch.object(configuration, "save_telemetry_passphrase") as save:
            dialog._passphrase.setText("test-new")
            toggle.trigger()
            dialog._apply_passphrase()
            self.assertEqual(dialog._passphrase.echoMode(), QtWidgets.QLineEdit.EchoMode.Password)
            save.assert_called_once_with("test-new")
            parent._reconnect_telemetry.assert_called_once()

    def test_paste_and_test_use_edited_text_and_ignore_stale_results(self):
        from PySide6 import QtTest, QtWidgets

        parent = QtWidgets.QWidget()
        parent._schema_status_message = ""
        parent._schema_refresh_pending = False
        parent._reconnect_telemetry = Mock()
        parent.set_connection_result = Mock()
        self.addCleanup(parent.deleteLater)
        with (
            patch.object(configuration, "saved_telemetry_passphrase", return_value="old"),
            patch.object(configuration, "save_telemetry_passphrase") as save,
            patch.object(QtWidgets.QApplication, "clipboard", return_value=Mock(text=lambda: "  edited\r\n")),
            patch.object(configuration, "test_telemetry_connection", return_value=(True, "Test passed.")) as probe,
        ):
            dialog = configuration.StarCitizenConfigurationDialog(parent)
            dialog._paste_passphrase.click()
            self.assertEqual(dialog._passphrase.text(), "edited")
            self.assertNotEqual(dialog._passphrase.displayText(), "edited")
            for _ in range(100):
                if dialog._test_button.isEnabled():
                    break
                QtTest.QTest.qWait(10)
            probe.assert_called_once_with("edited", None)
            result = dialog._passphrase_status.text()
            self.assertIn("Test passed", result)
            self.assertIn("passphrase saved", result)
            parent.set_connection_result.assert_called_with(result)
            save.assert_called_once_with("edited")
            parent._reconnect_telemetry.assert_called_once()
            dialog._test_button.click()
            dialog._passphrase.setText("another")
            QtTest.QTest.qWait(50)
            for _ in range(100):
                if dialog._test_button.isEnabled():
                    break
                QtTest.QTest.qWait(10)
            self.assertTrue(dialog._test_button.isEnabled())
            self.assertIn("Passphrase changed", dialog._passphrase_status.text())
            save.assert_called_once_with("edited")
            parent._reconnect_telemetry.assert_called_once()

    def test_tab_and_keyboard_paste_auto_test_only_save_current_valid_passphrase(self):
        from PySide6 import QtCore, QtTest, QtWidgets

        parent = QtWidgets.QWidget()
        parent._schema_status_message = ""
        parent._schema_refresh_pending = False
        parent._reconnect_telemetry = Mock()
        self.addCleanup(parent.deleteLater)
        with (
            patch.object(configuration, "saved_telemetry_passphrase", return_value="old"),
            patch.object(configuration, "save_telemetry_passphrase") as save,
            patch.object(QtWidgets.QApplication, "clipboard", return_value=Mock(text=lambda: "valid")),
            patch.object(configuration, "test_telemetry_connection", return_value=(False, "Rejected")) as probe,
        ):
            dialog = configuration.StarCitizenConfigurationDialog(parent)
            dialog.show()
            dialog._passphrase_scope.setCurrentIndex(1)
            field = dialog._passphrase
            field.setFocus()
            self.app.processEvents()
            field.setText("wrong")
            QtTest.QTest.keyClick(field, QtCore.Qt.Key.Key_Tab)
            QtTest.QTest.qWait(60)
            probe.assert_called_once_with("wrong", "LIVE")
            self.assertEqual(dialog._passphrase_status.text(), "Rejected")
            save.assert_not_called()
            parent._reconnect_telemetry.assert_not_called()
            probe.return_value = (True, "Test passed.")
            field.setFocus()
            QtTest.QTest.keyClick(field, QtCore.Qt.Key.Key_V, QtCore.Qt.KeyboardModifier.ControlModifier)
            QtTest.QTest.keyClick(field, QtCore.Qt.Key.Key_Tab)
            QtTest.QTest.qWait(60)
            self.assertEqual(probe.call_count, 2)
            save.assert_called_once_with("valid", "LIVE")
            parent._reconnect_telemetry.assert_called_once()
            field.setFocus()
            field.clear()
            QtTest.QTest.keyClick(field, QtCore.Qt.Key.Key_Tab)
            self.assertEqual(probe.call_count, 2)
            save.assert_called_once()
            dialog.hide()

    def test_default_mapping_generates_keyboard_mouse_and_virtual_actions(self):
        from dinput import DeviceSummary
        from gremlin.input_item import InputItem
        from gremlin.types import DeviceType, VjoyAction

        mode = self.profile.getDeviceNode(self.guid).modes[self.mode]
        axis = InputItem(mode, input_type=InputType.JoystickAxis, input_id=1)
        device = DeviceSummary()
        device.device_type = DeviceType.VJoy
        device.vjoy_id = 2

        chord = bindings.DefaultBinding("flight", "landing", "keyboard", "k+ralt")
        keyboard_action, = mapping_ui.default_mapping_container(self.item, chord).getActions()
        self.assertEqual(keyboard_action.tag, "map-to-keyboard-ex")
        self.assertEqual([key.lookup_name.casefold() for key in keyboard_action.keys], ["rightalt", "k"])

        mouse_action, = mapping_ui.default_mapping_container(axis, bindings.DefaultBinding("flight", "yaw", "mouse", "maxis_x")).getActions()
        self.assertTrue(mouse_action.motion_input)
        self.assertEqual(mouse_action.direction, 90)

        with patch.object(mapping_ui, "_matching_virtual_devices", return_value=[device]):
            binding = bindings.DefaultBinding("flight", "landing", "joystick", "js2_button7")
            button_action, = mapping_ui.default_mapping_container(self.item, binding, device).getActions()
            self.assertIs(button_action.virtual_device, device)
            self.assertEqual(button_action.action_mode, VjoyAction.VJoyButton)
            self.assertEqual(button_action.get_input_id(), 7)

            binding = bindings.DefaultBinding("flight", "roll", "joystick", "js2_rotz")
            axis_action, = mapping_ui.default_mapping_container(axis, binding, device).getActions()
            self.assertEqual(axis_action.action_mode, VjoyAction.VJoyAxis)
            self.assertEqual(axis_action.get_input_id(), 6)

    def test_failed_gear_toggle_uses_one_directional_command_only_for_stable_gear(self):
        with patch.object(telemetry, "telemetry_enabled", return_value=False):
            client = StarCitizenClient.klass()
        self.addCleanup(client.close)
        client._channel = Mock()
        client._activation = object()
        toggle = "v_toggle_landing_system"
        retract, deploy = "v_retract_landing_system", "v_deploy_landing_system"
        client._actions = {name: telemetry.GameAction("spaceship_movement", False) for name in (toggle, retract, deploy)}
        send = client._channel.unary_unary.return_value.future
        for gear, status, session, expected in (
            ("deployed", 5, "same", [toggle, retract]),
            ("retracted", 5, "same", [toggle, deploy]),
            ("deploying", 5, "same", [toggle]),
            ("retracted", 5, "new", [toggle]),
            ("deployed", 1, "same", [toggle]),
            ("retracted", 7, "same", [toggle]),
        ):
            with self.subTest(gear=gear, status=status, session=session):
                send.reset_mock()
                send.side_effect = [Mock(), Mock()]
                client.cockpit_frame = Mock(return_value=SimpleNamespace(session="same", values={"gear": (gear,)}))
                self.assertTrue(client.trigger(toggle))
                future, = client._commands
                client.cockpit_frame.return_value = SimpleNamespace(session=session, values={"gear": (gear,)})
                future.result.return_value = protocol.ActionResponse(status=status)
                future.add_done_callback.call_args.args[0](future)
                self.assertEqual([call.args[0].action_name for call in send.call_args_list], expected)
                client._commands.clear()

    def test_refresh_game_actions_emits_dropdown_update_for_same_connection(self):

        with patch.object(telemetry, "telemetry_enabled", return_value=False):
            client = StarCitizenClient.klass()
        self.addCleanup(client.close)
        channel = Mock()
        client._channel = channel
        changed = Mock()
        client.actions_changed.connect(changed)
        reply = protocol.ActionList()
        reply.actions.add(action_name="landing", category="flight", holdable=True)
        channel.unary_unary.return_value.return_value = reply
        client._discover_actions(channel)
        self.assertEqual(client.action_names(), ["landing"])
        self.assertEqual(client.action_details("landing"), telemetry.GameAction("flight", True))
        reply.actions[0].action_name = "lights"
        client._discover_actions(channel)
        self.assertEqual(client.action_names(), ["lights"])
        self.assertEqual(changed.call_count, 2)
        channel.unary_unary.assert_called_with(
            protocol.SERVICE + "ListTriggerableActions", response_deserializer=protocol.ActionList.FromString,
        )

    def test_plugin_adds_default_mapping_from_profile_schema(self):
        from PySide6 import QtWidgets
        from gremlin import shared_state
        commands = import_module(f"{plugin_package}.starcitizen_commands")
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "EPTU.bindings.json"
            bindings.save_mapping_schema(path, Path(folder) / "Data.p4k", (bindings.DefaultBinding("flight", "landing", "keyboard", "n"),))
            self.profile.setProfileFile(str(Path(folder) / "flight.xml"))
            self.profile.settings.star_citizen_mapping_schema = path.name
            settings_xml = self.profile.settings.to_xml()
            self.profile.settings.from_xml(settings_xml)
            self.assertEqual(self.profile.settings.star_citizen_mapping_schema, path.name)

            def pick_default(dialog):
                self.assertEqual(dialog.selected_binding.control, "n")
                dialog._add()
                return dialog.result()

            def choose_source(dialog):
                combo = dialog.findChild(QtWidgets.QComboBox)
                combo.setCurrentIndex(combo.findData(source))
                self.assertIs(combo.currentData(), source)
                return QtWidgets.QDialog.DialogCode.Accepted

            from gremlin.input_item import InputItem
            mode = self.profile.getDeviceNode(self.guid).modes[self.mode]
            source = InputItem(mode, input_type=InputType.JoystickButton, input_id=1)
            mode.addInputItem(source)
            with (
                patch.object(shared_state, "is_running", False),
                patch.object(mapping_ui.DefaultMappingDialog, "exec", pick_default),
                patch.object(QtWidgets.QDialog, "exec", choose_source),
            ):
                commands.add_default_mapping(self.profile, None)
            mapped, = source.containers[0].getActions()
            self.assertEqual(mapped.tag, "map-to-keyboard-ex")
            self.assertEqual(mapped.keys[0].lookup_name.casefold(), "n")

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

    def drain_inputs(self, service):
        done = threading.Event()
        service._listener.queueInputCallback(done.set)
        self.assertTrue(done.wait(3), "input worker did not drain telemetry events")

    def test_delayed_telemetry_dispatch_preserves_edges_and_drops_previous_activation(self):
        from gremlin import shared_state

        with patch.object(telemetry, "telemetry_enabled", return_value=False):
            service = StarCitizenClient.klass()
        self.addCleanup(service.close)
        listener = service._listener
        service._profile_started()
        field = "vehicle/flight/instruments/boost/engaged"
        boost = telemetry.TelemetryInput(1869702001, "Boost Engaged", f"/star-citizen/{field}/state", field)
        held = boost.button
        pulse = telemetry.BUTTONS[1]
        received = []

        def record(event):
            if event.device_guid == self.guid:
                received.append((threading.current_thread(), event.identifier, event.is_pressed, service.is_pressed(event.identifier)))

        listener.joystick_event.connect(record)
        self.addCleanup(listener.joystick_event.disconnect, record)
        with (
            patch.object(shared_state, "is_running", True),
            patch.object(telemetry, "_catalog_buttons", return_value={held: boost, pulse.button: pulse}),
        ):
            gate = threading.Event()
            listener.queueInputCallback(lambda: gate.wait(3))
            try:
                service._emit_inputs(service._activation, [], {held})
                service._profile_stopping()
                service._profile_started()
                service._emit_inputs(service._activation, [], {held})
                service._emit_inputs(service._activation, [(pulse, "off", "on")], set())
                self.assertEqual(received, [])
            finally:
                gate.set()
            self.drain_inputs(service)
        self.assertEqual(received, [
            (listener._event_thread, button, pressed, pressed)
            for button in (held, pulse.button) for pressed in (True, False)
        ])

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
            self.drain_inputs(service)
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
            self.drain_inputs(service)
        self.assertEqual(received, [(gear, True, True), (engines, True, True), (engines, False, False), (gear, False, False)])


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
        from gremlin.config import Configuration, VerboseMode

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
                    patch.object(telemetry, "running_build", return_value=None),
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

        with (
            patch.object(telemetry.StarCitizenClient, "instance", None),
            patch.object(telemetry, "telemetry_enabled", return_value=False),
        ):
            self.assertFalse(telemetry.is_button_pressed(self.item.input_id))
            self.assertIsNone(telemetry.StarCitizenClient.instance)
            client = telemetry.get_client()
            self.assertIs(telemetry.StarCitizenClient(), client)
            self.assertIs(telemetry.get_client(), client)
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
            patch.object(telemetry, "running_build", return_value=None),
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
        from gremlin import shared_state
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
            cleanup.enter_context(patch.object(telemetry, "saved_telemetry_passphrase", return_value=""))
            client = telemetry.get_client()
            cleanup.callback(client.close)
            cleanup.enter_context(patch.object(shared_state, "is_running", True))
            client._profile_started()
            pulses = []

            def record(event):
                if event.identifier in telemetry.CONNECTION_BUTTONS and event.device_guid == client.device_guid:
                    pulses.append((event.extra_data["osc_address"], event.is_pressed))

            client._listener.joystick_event.connect(record)
            cleanup.callback(client._listener.joystick_event.disconnect, record)
            connected = [("/star-citizen/telemetry_connected", edge) for edge in (True, False)]
            connected += [("/star-citizen/telemetry_start", edge) for edge in (True, False)]
            disconnected = [("/star-citizen/telemetry_disconnected", edge) for edge in (True, False)]
            snapshots = []
            client.snapshot_changed.connect(snapshots.append)

            wait_for(lambda: client._channel is not None, "the first connection attempt")
            wait_for(lambda: client._channel is None, "the first attempt to fail without a server")
            self.assertEqual(client.status, f"Waiting for Star Citizen at {address}")
            self.assertEqual(snapshots, [])
            self.assertEqual(pulses, [])

            reservation.close()
            first_server = start_service("first-ship")
            wait_for(lambda: len(snapshots) >= 1, "the first live snapshot")
            wait_for(lambda: len(pulses) >= 4, "the connection pulse")
            self.assertEqual(pulses, connected)
            self.assertTrue(client.status.startswith("Connected to Star Citizen"))

            self.assertTrue(first_server.stop(0).wait(5))
            wait_for(lambda: len(snapshots) >= 2, "the snapshot to clear after shutdown")
            wait_for(lambda: len(pulses) >= 6, "the disconnection pulse")
            wait_for(lambda: client._channel is not None, "a retry while the server is down")
            wait_for(lambda: client._channel is None, "the failed retry to finish")
            self.assertEqual(pulses, connected + disconnected)

            start_service("restarted-ship")
            wait_for(lambda: len(snapshots) >= 3, "a snapshot from the restarted service")
            wait_for(lambda: len(pulses) >= 10, "the reconnection pulse")
            self.assertEqual(pulses, connected + disconnected + connected)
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

    def test_passphrase_authenticates_all_rpcs_and_reconnects_after_rotation(self):
        import threading
        import time
        from concurrent.futures import ThreadPoolExecutor
        from contextlib import ExitStack

        import grpc
        from PySide6.QtTest import QTest

        expected = None
        discovery_attempts = []
        command_received = threading.Event()
        frame = protocol.TelemetryFrame()
        frame.vehicle.state.class_name = "test-ship"
        actions = protocol.ActionList()
        actions.actions.add(action_name="lights")

        def authenticate(context):
            if expected is None:
                context.abort(grpc.StatusCode.UNAVAILABLE, "Game telemetry has no passphrase yet. Retry later.")
            if dict(context.invocation_metadata()).get("authorization") != f"Bearer {expected}":
                context.abort(grpc.StatusCode.UNAUTHENTICATED, "Passphrase rejected")

        def stream(_request, context):
            authenticate(context)
            finished = threading.Event()
            if context.add_callback(finished.set):
                yield frame
                finished.wait(8)

        def discover(_request, context):
            discovery_attempts.append(expected)
            authenticate(context)
            return actions

        def command(request, context):
            authenticate(context)
            if request.action_name == "lights":
                command_received.set()
            return protocol.ActionResponse(status=1)

        def wait_for(predicate):
            deadline = time.monotonic() + 8
            while not predicate():
                if time.monotonic() >= deadline:
                    self.fail(f"Timed out waiting for telemetry. Client status: {client.status}")
                QTest.qWait(10)

        with ExitStack() as cleanup:
            executor = cleanup.enter_context(ThreadPoolExecutor(max_workers=3))
            server = grpc.server(executor)
            server.add_generic_rpc_handlers((grpc.method_handlers_generic_handler(
                protocol.SERVICE.strip("/"), {
                    "TelemetryStream": grpc.unary_stream_rpc_method_handler(
                        stream, response_serializer=protocol.TelemetryFrame.SerializeToString,
                    ),
                    "ListTriggerableActions": grpc.unary_unary_rpc_method_handler(
                        discover, response_serializer=protocol.ActionList.SerializeToString,
                    ),
                    "TriggerGameAction": grpc.unary_unary_rpc_method_handler(
                        command, request_deserializer=protocol.ActionRequest.FromString,
                        response_serializer=protocol.ActionResponse.SerializeToString,
                    ),
                },
            ),))
            port = server.add_insecure_port("127.0.0.1:0")
            server.start()
            cleanup.callback(lambda: server.stop(0).wait(5))
            cleanup.enter_context(patch.dict(os.environ, {
                telemetry.ENVIRONMENT_FLAG: "false",
                telemetry.PORT_ENVIRONMENT: str(port),
                telemetry.PASSPHRASE_ENVIRONMENT: "test-wrong",
            }))
            saved = cleanup.enter_context(patch.object(telemetry, "saved_telemetry_passphrase", return_value=""))
            client = StarCitizenClient.klass()
            cleanup.callback(client.close)
            wait_for(lambda: "no telemetry passphrase yet" in client.status)
            self.assertIn("no telemetry passphrase yet", telemetry.test_telemetry_connection("test-first", None)[1])
            expected = "test-first"
            wait_for(lambda: "rejected the telemetry passphrase" in client.status)
            self.assertIn("rejected", telemetry.test_telemetry_connection("test-wrong", None)[1])
            usable, message = telemetry.test_telemetry_connection(expected, None)
            self.assertTrue(usable, message)
            self.assertIn("Test passed", message)
            self.assertIsNone(client.snapshot)
            self.assertEqual(discovery_attempts, [])

            saved.return_value = expected
            client.reconnect()
            wait_for(lambda: client.snapshot is not None)
            self.assertEqual(discovery_attempts, [expected])
            self.assertEqual(client.action_names(), ["lights"])
            client._profile_started()
            self.assertTrue(client.trigger("lights"))
            wait_for(command_received.is_set)
            wait_for(lambda: not client._commands)

            expected = saved.return_value = "test-rotated"
            frame.vehicle.state.class_name = "rotated-ship"
            client.reconnect()
            wait_for(lambda: client.snapshot is not None and client.snapshot[0][1] == "rotated-ship")
            self.assertEqual(client.action_names(), ["lights"])

    def test_stream_consumes_only_local_cancellation_and_drops_late_frames(self):
        import grpc

        class Cancelled(grpc.RpcError):
            def code(self):
                return grpc.StatusCode.CANCELLED

        with patch.object(telemetry, "telemetry_enabled", return_value=False):
            client = StarCitizenClient.klass()
        self.addCleanup(client.close)
        channel = Mock()
        client._channel = channel

        def interrupted():
            yield "first"
            client.reconnect()
            raise Cancelled()

        def late():
            client.reconnect()
            yield "old frame"

        with patch.object(telemetry, "telemetry_enabled", return_value=False):
            self.assertEqual(list(client._telemetry_frames(channel, interrupted())), ["first"])
            client._channel = channel
            self.assertEqual(list(client._telemetry_frames(channel, late())), [])
        client._channel = channel
        with self.assertRaises(Cancelled):
            next(client._telemetry_frames(channel, Mock(__next__=Mock(side_effect=Cancelled()))))

    def test_profile_start_seeds_only_current_reported_inputs_once(self):
        from gremlin import shared_state
        from gremlin.telemetry import TelemetryHub

        with patch.object(telemetry, "telemetry_enabled", return_value=False):
            service = StarCitizenClient.klass()
        self.addCleanup(service.close)
        catalog = build_catalog(make_game_schema(boost=True, idle=True).SerializeToString())
        service.set_input_catalog(catalog)
        frame = catalog.frame_class()
        frame.vehicle.state.class_name = "ship"
        frame.vehicle.state.boost = 2
        service.connected = True
        service._cockpit_frame = telemetry.CockpitFrame("session", "5.0", catalog, frame, {}, telemetry.time.monotonic())
        events = []
        service.input_event.connect(events.append)
        with patch.object(shared_state, "is_running", True):
            service._profile_started()
            service._profile_started()
            self.app.processEvents()
            expected = {
                telemetry.TELEMETRY_START.button: "started",
                catalog.inputs["vehicle/boost", "changed"].button: "idle",
                catalog.inputs["vehicle/boost", "idle"].button: "idle",
                catalog.inputs["lights", "changed"].button: "off",
                catalog.inputs["lights", "off"].button: "off",
            }
            self.assertCountEqual(
                [(event.identifier, event.is_pressed, event.extra_data["previous"], event.extra_data["state"]) for event in events],
                [(button, pressed, None, value) for button, value in expected.items() for pressed in (True, False)],
            )
            service._profile_stopping()
            events.clear()
            # The merged snapshot still has boost. The latest frame no longer reports it.
            service.snapshot = (("", "ship"), {"vehicle/boost": "idle"})
            frame.vehicle.state.ClearField("boost")
            frame.vehicle.state.lights_enabled = True
            service._profile_started()
            self.app.processEvents()
            self.assertCountEqual([event.identifier for event in events if event.is_pressed], [
                telemetry.TELEMETRY_START.button,
                catalog.inputs["lights", "changed"].button, catalog.inputs["lights", "on"].button, catalog.held["lights"].button,
            ])
            events.clear()
            self.assertTrue(service.refresh_telemetry())
            self.app.processEvents()
            self.assertCountEqual([(event.identifier, event.is_pressed) for event in events], [
                (catalog.inputs["lights", kind].button, pressed)
                for kind in ("changed", "on") for pressed in (True, False)
            ])
            self.assertTrue(service.is_pressed(catalog.held["lights"].button))
            events.clear()
            self.assertTrue(service.refresh_telemetry())
            service._cockpit_frame = telemetry.CockpitFrame("new-session", "5.0", catalog, frame, {}, telemetry.time.monotonic())
            self.app.processEvents()
            self.assertFalse(events)
            self.assertTrue(service.refresh_telemetry())
            service._profile_stopping()
            self.app.processEvents()
            self.assertFalse(events)
            self.assertFalse(service.refresh_telemetry())
            with patch.object(TelemetryHub, "_disabled", frozenset({"/star-citizen/lights"})):
                service._profile_started()
                self.app.processEvents()
            self.assertEqual([(e.identifier, e.is_pressed) for e in events],
                             [(telemetry.TELEMETRY_START.button, edge) for edge in (True, False)])
            events.clear()
            service._profile_stopping()
            service._cockpit_frame = telemetry.CockpitFrame("session", "5.0", catalog, frame, {}, telemetry.time.monotonic() - 10)
            service._profile_started()
            self.app.processEvents()
            self.assertFalse(events)
            self.assertFalse(service.refresh_telemetry())

    def test_first_sdk_frame_delivers_event_and_connection_with_current_state(self):
        from gremlin import shared_state

        catalog = telemetry._sdk_catalog()
        if catalog is None:
            self.skipTest("Install the optional Star Citizen SDK descriptor")
        with patch.object(telemetry, "telemetry_enabled", return_value=False):
            service = StarCitizenClient.klass()
        self.addCleanup(service.close)
        service.set_input_catalog(catalog)
        frame = catalog.frame_class()
        frame.header.sequence = 173
        frame.actor.state.seat_name = "Pilot seat"
        frame.events.events.add(type=3)  # Actor entered a seat in the first delivered frame.
        wire = protocol.TelemetryFrame.FromString(frame.SerializeToString())
        channel = Mock()
        channel.unary_unary.return_value.return_value = protocol.ActionList()
        pulses = []

        def record(event):
            if event.is_pressed:
                pulses.append(event.extra_data["osc_address"])

        def responses():
            yield wire
            self.app.processEvents()
            self.assertEqual(service.cockpit_frame().frame.actor.state.seat_name, "Pilot seat")
            self.assertEqual(pulses.count("/star-citizen/telemetry_connected"), 1)
            self.assertEqual(pulses.count("/star-citizen/telemetry_start"), 1)
            self.assertEqual(pulses.count("/star-citizen/events/actor-enter-seat"), 1)
            yield wire
            self.assertTrue(service.refresh_telemetry())
            self.app.processEvents()
            self.assertEqual(pulses.count("/star-citizen/telemetry_connected"), 1)
            self.assertEqual(pulses.count("/star-citizen/telemetry_start"), 1)
            self.assertEqual(pulses.count("/star-citizen/events/actor-enter-seat"), 1)

        service.input_event.connect(record)
        channel.unary_stream.return_value.return_value = responses()
        with (
            patch.object(shared_state, "is_running", True),
            patch("grpc.insecure_channel", return_value=channel),
            patch.object(telemetry, "running_build", return_value=None),
            patch.object(telemetry, "_wait_for_channel", return_value=True),
            patch.object(service._closed, "wait", side_effect=lambda delay: service._closed.set()),
        ):
            service._profile_started()
            service._read_telemetry()
            self.app.processEvents()
        self.assertEqual(pulses.count("/star-citizen/telemetry_disconnected"), 1)

    def test_stream_pulses_once_per_connection_and_releases_held_inputs(self):
        from gremlin import shared_state

        with patch.object(telemetry, "telemetry_enabled", return_value=False):
            service = StarCitizenClient.klass()
        self.addCleanup(service.close)

        frame = protocol.TelemetryFrame()
        frame.vehicle.state.class_name = "test-ship"
        frame.vehicle.state.power.engines = True
        channel = Mock()
        channel.unary_unary.return_value.return_value = protocol.ActionList()
        # An empty attempt, duplicate samples, a reconnect, then a stream without a vehicle.
        channel.unary_stream.return_value.side_effect = [
            iter(()), iter((frame, frame)), iter((frame, frame)), iter((protocol.TelemetryFrame(),)),
        ]

        engine = telemetry.HELD_INPUTS["engines"].button
        edges = []
        pulses = []
        initial = []

        def record(event):
            if event.is_pressed and event.identifier not in telemetry.CONNECTION_BUTTONS:
                initial.append(event.extra_data["osc_address"])
            if event.identifier == engine:
                edges.append(event.is_pressed)
            if event.identifier in telemetry.CONNECTION_BUTTONS:
                pulses.append((event.identifier, event.is_pressed, service.is_pressed(event.identifier)))

        service._listener.joystick_event.connect(record)
        self.addCleanup(service._listener.joystick_event.disconnect, record)
        service._profile_started()

        with (
            patch.object(shared_state, "is_running", True),
            patch("grpc.insecure_channel", return_value=channel),
            patch.object(telemetry, "running_build", return_value=None),
            patch.object(telemetry, "_wait_for_channel", return_value=True),
            patch.object(service._closed, "wait", side_effect=lambda delay: channel.unary_stream.call_count == 4 and service._closed.set()),
        ):
            service._read_telemetry()
            self.app.processEvents()
            self.drain_inputs(service)

        self.assertEqual(edges, [True, False] * 2)
        self.assertEqual(initial.count("/star-citizen/engines/on"), 2)
        self.assertEqual(initial.count("/star-citizen/engines/changed"), 2)
        self.assertNotIn("/star-citizen/engines/off", initial)
        self.assertFalse(any(address.startswith("/star-citizen/gear/") for address in initial))
        self.assertFalse(service.is_pressed(engine))
        self.assertEqual(pulses, [
            (item.button, pressed, pressed)
            for item in (telemetry.TELEMETRY_CONNECTED, telemetry.TELEMETRY_START, telemetry.TELEMETRY_DISCONNECTED) * 3
            for pressed in (True, False)
        ])


if __name__ == "__main__":
    unittest.main()
