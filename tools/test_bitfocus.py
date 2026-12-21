"""Offline tests for the Companion page designer. Never contact a local device."""
import os
import tempfile

import pywintypes
import winerror
import win32cred
import unittest
from pathlib import Path
from unittest.mock import patch

from lxml import etree
from PySide6 import QtWidgets

import gremlin.base_profile
from gremlin.bitfocus import Bitfocus, Button, Companion, Designer, Page, _verify, action_sets, lit, manager_available, navigation


class CompanionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication(["test", "-platform", "offscreen"])

    def setUp(self):
        self.credentials = {}
        self.enterContext(patch.dict(os.environ, {"GEX_COMPANION_TOKEN": ""}))

        def read(target, kind):
            if target not in self.credentials:
                raise pywintypes.error(winerror.ERROR_NOT_FOUND, "CredRead", "Not found")
            return {"CredentialBlob": self.credentials[target].encode("utf-16-le")}

        def write(entry, flags):
            self.credentials[entry["TargetName"]] = entry["CredentialBlob"]

        self.enterContext(patch.object(win32cred, "CredRead", side_effect=read))
        self.write = self.enterContext(patch.object(win32cred, "CredWrite", side_effect=write))
        self.enterContext(patch.object(win32cred, "CredDelete", side_effect=lambda target, kind: self.credentials.pop(target)))
        self.page = Page("GEX Cockpit", "Stream Deck XL", "group:deck", "osc")
        self.connections = {"osc": dict(moduleId="generic-osc", label="osc")}
        self.page.buttons["1,3"] = Button(command="/gear", feedback="/star-citizen/gear")

    def test_manager_requires_installed_companion_52_or_newer(self):
        with tempfile.TemporaryDirectory() as folder:
            exe = Path(folder) / "Companion.exe"
            with (patch("gremlin.bitfocus._companion_executables", return_value=[exe]),
                  patch("gremlin.util.get_dll_version") as version):
                self.assertFalse(manager_available())
                version.assert_not_called()
                exe.touch()
                for installed, enabled in ((None, False), ((5, 1, 99, 0), False), ((5, 2, 0, 0), True),
                                           ((5, 10, 0, 0), True), ((6, 0, 0, 0), True)):
                    with self.subTest(installed=installed):
                        version.return_value = installed
                        self.assertEqual(manager_available(), enabled)

    def test_companion_export_version_selection(self):
        client = Companion()
        for version, modern in (("5.1.9", False), ("5.2.0", True), ("5.10.1", True), ("6.0.0", True)):
            with self.subTest(version=version), patch.object(client, "call", return_value={"appVersion": version}):
                client._version = None
                self.assertEqual(client.uses_modern_export(), modern)

    def test_press_release_and_encoder_round_trip(self):
        button = self.page.buttons["1,3"]
        button.left, button.right = "/left", "/right"
        data = self.page.build(self.connections)
        control = data["page"]["controls"]["1"]["3"]
        actions = action_sets(control)
        self.assertEqual([actions[k][0]["options"]["float"]["value"] for k in ("down", "up")], [1, 0])
        self.assertTrue(control["options"]["rotaryActions"])
        actions["rotate_left"].insert(0, dict(connectionId="internal", definitionId="custom_variable_set_value"))
        with tempfile.TemporaryDirectory() as root:
            page = Page.capture(data, self.page.panel, self.page.group, Path(root))
            restored = page.build(self.connections)["page"]["controls"]["1"]["3"]
        self.assertEqual(action_sets(restored), actions)
        self.assertEqual(page.buttons["1,3"].right, "/right")

    def test_axis_tiles_and_limits(self):
        button = Button(mode="Bar", span=3, label="ALT {value} ft")
        self.assertEqual(len(list(button.tiles(100))), 3)
        self.assertNotEqual(list(button.tiles(0)), list(button.tiles(100)))
        self.page.buttons["1,2"] = button
        with self.assertRaises(ValueError):
            self.page.validate()
        button.mode = "Ring"
        button.high = button.low
        with self.assertRaises(ValueError):
            button.render(0)
        self.assertFalse(lit("0"))
        self.assertTrue(lit(-0.5))
        self.assertTrue(lit("deployed"))
        self.assertFalse(lit("retracted"))

    def test_profile_is_optional(self):
        root = etree.Element("PLUGIN")
        manager = Bitfocus()
        manager.to_xml(root)
        self.assertIsNone(root.find("bitfocus"))
        manager.pages.append(self.page)
        manager.to_xml(root)
        clone = Bitfocus()
        clone.from_xml(root)
        self.assertEqual(manager.pages, clone.pages)
        clone.start()
        self.assertFalse(clone.timer.isActive())

    def test_immutable_published_page(self):
        self.page.number, self.page.identity = 8, "uid"
        manager = Bitfocus()
        manager.pages = [self.page]
        editor = Designer(manager)
        editor._pick("1,3")
        editor.fields["label"].setText("Gear")
        editor._save()
        self.assertEqual(manager.pages[0].buttons["1,3"].label, "")
        self.assertEqual(manager.pages[1].identity, "")
        self.assertEqual(manager.pages[1].buttons["1,3"].label, "Gear")
        editor.close()

    def test_navigation_and_guard(self):
        self.page.number, self.page.identity = 1, "uid"
        info = [dict(name=self.page.name, id="uid")]
        _verify(info, 1, "uid", self.page.name)
        with self.assertRaises(ValueError):
            _verify(info, 1, "moved", self.page.name)
        nav = navigation([self.page], "GEX Navigation")
        data = nav.build({})
        action = action_sets(data["page"]["controls"]["0"]["0"])["down"][0]
        self.assertEqual(action["options"]["page"]["value"], 1)
        self.assertEqual(action["options"]["surfaceId"]["value"], "group:deck")
        with patch.object(Companion, "pages", return_value=info):
            with self.assertRaises(ValueError):
                Companion().append(self.page.build(self.connections))


    def test_feedback_sources_and_queue(self):
        from unittest.mock import Mock

        manager = Bitfocus()
        self.page.number, self.page.identity = 8, "uid"
        manager.pages = [self.page]
        manager._live = [{"id": "uid"}]
        manager._hub = Mock()
        manager._hub.command.return_value = None
        manager._hub.latest.side_effect = lambda address: ("deployed",) if address == "/star-citizen/gear" else None
        manager._osc = Mock()
        manager._osc.latest_message.return_value = (-0.25,)
        manager._job = Mock()
        manager._job.done.return_value = False
        self.page.buttons["0,0"] = Button(command="/pressed", active="pressed.png")
        manager._tick()
        self.assertEqual({value for button, value in manager._pending.values()}, {"deployed", -0.25})
        manager._pending.clear()
        manager._tick()
        self.assertFalse(manager._pending)
        manager.set_button(8, 1, 3, False)
        self.assertEqual(manager._pending[8, "uid", "GEX Cockpit", 1, 3][1], 0)

    def test_v18_encoder_and_reference_round_trip(self):
        from gremlin.bitfocus import _read_v18, _write_v18
        self.page.buttons["1,3"].left = "/left"
        source = self.page.build(self.connections)
        native = _write_v18(source)
        self.assertEqual(native["version"], 18)
        connection = native["connections"]["items"]["osc"]
        self.assertEqual(connection["exported"], "reference")
        self.assertNotIn("config", connection)
        events = action_sets(native["page"]["controls"]["1"]["3"])
        self.assertEqual(events["rotate_left"]["type"], "rotate")
        self.assertEqual(events["up"]["type"], "release")
        events["down"]["controlEvents"] = False
        converted = _read_v18(native)
        with tempfile.TemporaryDirectory() as root:
            page = Page.capture(converted, self.page.panel, self.page.group, Path(root))
            rebuilt = _write_v18(page.build(self.connections))
        self.assertEqual(events["down"]["actions"][0]["options"]["path"]["value"], "/gear")
        self.assertFalse(action_sets(rebuilt["page"]["controls"]["1"]["3"])["down"]["controlEvents"])
        self.assertEqual(source["version"], 12)

    def test_rest_discovery_and_artwork(self):
        from gremlin.bitfocus import surfaces
        import base64
        import json
        client = Companion()
        client.token = "session-only"
        surface = dict(type="Elgato Stream Deck XL", groupId="group:test", displayName="Deck", isConnected=True)
        with patch("gremlin.bitfocus.urlopen") as request:
            response = request.return_value.__enter__.return_value
            response.read.return_value = json.dumps({"data": [surface]}).encode()
            self.assertEqual(surfaces(client), [("group:test", "Stream Deck XL", "Deck")])
            req = request.call_args.args[0]
            self.assertEqual(req.get_header("Authorization"), "Bearer session-only")
            self.assertTrue(req.full_url.endswith("/api/v2/surfaces/v1/"))
            response.read.return_value = base64.b64decode(next(Button().tiles()).split(",")[1])
            with tempfile.TemporaryDirectory() as root:
                path = client.artwork({"urls": {"original": "/api/v2/image-library/v1/test/data/original/1"}}, Path(root))
                self.assertTrue(Path(path).is_file())
            with self.assertRaises(ValueError):
                client._rest("https://example.org/")

    def test_library_picker_search_and_preview(self):
        from gremlin.bitfocus import QtCore
        import base64
        editor = Designer(Bitfocus())
        items = [{"name": name, "mimeType": "image/png", "urls": {"preview": "/api/v2/test"}} for name in ("engine", "gear")]
        png = base64.b64decode(next(Button().tiles()).split(",")[1])
        with (patch.object(Companion, "collection", return_value=items),
              patch.object(Companion, "_rest", return_value=png) as preview,
              patch.object(Companion, "artwork", return_value="gear.png") as artwork):
            def choose():
                dialog = self.app.activeModalWidget()
                dialog.findChild(QtWidgets.QLineEdit).setText("GEAR")
                choices = dialog.findChild(QtWidgets.QListWidget)
                if choices.item(0).isHidden() and not choices.item(1).isHidden():
                    choices.setCurrentRow(1)
                QtCore.QTimer.singleShot(350, dialog.accept)
            QtCore.QTimer.singleShot(10, choose)
            editor._library("active")
            preview.assert_called_once_with("/api/v2/test")
            self.assertEqual(artwork.call_args.args[0], items[1])
            self.assertEqual(editor.fields["active"].text(), "gear.png")
        editor.close()

    def test_companion_credential_dialog(self):
        os.environ["GEX_COMPANION_TOKEN"] = "environment-token"
        manager = Bitfocus()
        manager.pages = [self.page]
        editor = Designer(manager)
        self.assertEqual(editor.token.text(), "environment-token")
        self.assertFalse(editor.forget_token.isEnabled())
        editor.token.setText("  stored-token  ")
        self.write.assert_not_called()
        editor.save_token.click()
        self.assertEqual(self.write.call_args.args[0]["Persist"], win32cred.CRED_PERSIST_LOCAL_MACHINE)
        self.assertEqual(Companion().token, "stored-token")
        self.assertEqual(Companion("http://another-host:8010").token, "")
        editor.close()
        editor = Designer(manager)
        self.assertEqual(editor.token.echoMode(), QtWidgets.QLineEdit.EchoMode.Password)
        self.assertEqual(editor.token.text(), "stored-token")
        self.assertTrue(editor.forget_token.isEnabled())
        editor.token.setText("replacement")
        editor.save_token.click()
        self.assertEqual(Companion().token, "replacement")
        node = etree.Element("PLUGIN")
        manager.to_xml(node)
        self.assertNotIn(b"replacement", etree.tostring(node))
        editor.forget_token.click()
        self.assertFalse(self.credentials)
        self.assertEqual(editor.token.text(), "environment-token")
        self.assertEqual(Companion().token, "environment-token")
        editor.close()

    def test_companion_credential_errors(self):
        from gremlin.bitfocus import save_companion_token
        with self.assertRaises(ValueError):
            save_companion_token("bad token")
        self.write.side_effect = pywintypes.error(5, "CredWrite", "Access denied")
        with self.assertRaisesRegex(RuntimeError, "Credential Manager"):
            save_companion_token("test-token")
        with patch.object(win32cred, "CredDelete", side_effect=pywintypes.error(1168, "CredDelete", "Not found")):
            save_companion_token("")

    def test_profile_pages_are_independent(self):
        from gremlin import base_profile, joystick_handling, shared_state
        with (patch.object(joystick_handling, "_joystick_initialized", True),
              patch.object(shared_state, "current_profile", None)):
            joystick_handling.registerSpecialDevices()
            first = shared_state.current_profile = base_profile.Profile()
            first.bitfocus.pages.append(self.page)
            self.assertFalse(first.empty())
            xml = first.to_xml()
            self.assertIsNotNone(etree.fromstring(xml).find("bitfocus"))
            second = shared_state.current_profile = base_profile.Profile()
            self.assertFalse(second.bitfocus.pages)
            second.from_xml(xml, fname_is_xml=True)
            self.assertEqual(second.bitfocus.pages, [self.page])
            editor = Designer(second.bitfocus)
            with patch.object(QtWidgets.QMessageBox, "question", return_value=QtWidgets.QMessageBox.StandardButton.Yes):
                editor.remove_page.click()
            self.assertFalse(second.bitfocus.pages)
            self.assertEqual(first.bitfocus.pages, [self.page])
            self.assertIsNone(etree.fromstring(second.to_xml()).find("bitfocus"))
            editor.close()

    def test_legacy_plugin_layout_migrates_once_without_loading_plugin(self):
        from gremlin import base_profile, joystick_handling, shared_state
        with (patch.object(joystick_handling, "_joystick_initialized", True),
              patch.object(shared_state, "current_profile", None)):
            joystick_handling.registerSpecialDevices()
            profile = shared_state.current_profile = base_profile.Profile()
            root = etree.fromstring(profile.to_xml())
            plugin = etree.SubElement(root.find("plugins"), "plugin", {"file-name": "plugins/starcitizen/StarCitizen.py"})
            instance = etree.SubElement(plugin, "instance", name="Star Citizen")
            legacy = etree.SubElement(instance, "PLUGIN", name="Star Citizen")
            manager = Bitfocus()
            manager.pages.append(self.page)
            manager.to_xml(legacy)
            profile.from_xml(etree.tostring(root), fname_is_xml=True)
            self.assertEqual(profile.bitfocus.pages, [self.page])
            saved = etree.fromstring(profile.to_xml())
            self.assertIsNotNone(saved.find("bitfocus"))
            self.assertEqual(len(saved.findall(".//bitfocus")), 1)
            profile.bitfocus.pages.clear()
            self.assertFalse(etree.fromstring(profile.to_xml()).findall(".//bitfocus"))

    def test_load_companion_page_as_profile_draft(self):
        from gremlin.bitfocus import LoadPageDialog, QtCore, new_control
        from unittest.mock import MagicMock

        manager = Bitfocus()
        editor = Designer(manager)
        client = MagicMock()
        client.__enter__.return_value = client
        client.pages.return_value = [{"id": "one", "name": "Home"}, {"id": "two", "name": "GEX Radio"}]
        client.connections.return_value = {}
        control = new_control()
        layers = control["style"]["layers"]
        layers[:] = [item for item in layers if item["type"] != "image"]
        layers[-1]["text"]["value"] = "Test"
        control["steps"]["1"] = {"action_sets": {"down": [], "up": []}, "options": {}}
        client.export.return_value = {"page": {"id": "two", "name": "GEX Radio",
                                               "controls": {"3": {"7": control}}, "pageVariables": [{"name": "frequency"}]}}

        def choose(dialog):
            dialog.search.setText("radio")
            self.assertEqual(dialog.listing.currentRow(), 1)
            dialog.panel.setCurrentIndex(next(i for i in range(dialog.panel.count())
                                              if dialog.panel.itemData(i)[0] == "Loupedeck Live"))
            return 1

        with (tempfile.TemporaryDirectory() as tmp,
              patch.object(QtCore.QStandardPaths, "writableLocation", return_value=tmp),
              patch.object(editor, "_client", return_value=client),
              patch("gremlin.bitfocus.surfaces", return_value=[]),
              patch.object(LoadPageDialog, "exec", choose)):
            editor._load_companion()
            client.export.assert_called_once_with(2)
            self.assertFalse(manager.pages)
            self.assertEqual(editor.draft.name, "GEX Radio (2)")
            editor._pick("3,7")
            self.assertEqual(editor.fields["label"].text(), "Test")
            editor._save()
            root = etree.Element("profile")
            manager.to_xml(root)
            restored = Bitfocus()
            restored.from_xml(root)
            page, = restored.pages
            self.assertEqual(page.panel, "Loupedeck Live")
            self.assertFalse(page.identity)
            self.assertEqual(page.number, 0)
            built = page.build({})["page"]
            self.assertEqual(built["pageVariables"], [{"name": "frequency"}])
            self.assertEqual(built["controls"]["3"]["7"]["steps"], control["steps"])
            client.append.assert_not_called()
            client.export.return_value["page"]["id"] = "reordered"
            with self.assertRaisesRegex(ValueError, "order changed"):
                editor._load_companion()
            self.assertEqual(len(manager.pages), 1)
        editor.close()

    def test_telemetry_arguments_rounding_expiry_and_osc_fallback(self):
        from unittest.mock import Mock
        manager = Bitfocus()
        manager._live = [{"id": "test"}]
        manager._job = Mock()
        manager._job.done.return_value = False
        manager._hub = Mock()
        manager._osc = Mock()
        self.page.number, self.page.identity = 1, "test"
        manager.pages = [self.page]
        button = self.page.buttons["1,3"]
        button.feedback, button.argument, button.decimals = "/future/sensor", 1, 1
        manager._hub.latest.return_value = (12, 0.04)
        manager._tick()
        self.assertEqual(list(manager._pending.values())[0][1], 0)
        manager._pending.clear()
        manager._hub.latest.return_value = (99, 0.03)
        manager._tick()
        self.assertFalse(manager._pending)
        manager._hub.latest.return_value = None
        manager._tick()
        self.assertIsNone(list(manager._pending.values())[0][1])
        manager._osc.latest_message.assert_not_called()
        manager._hub.command.return_value = None
        manager._osc.latest_message.return_value = (0, 24.32)
        manager._tick()
        self.assertEqual(list(manager._pending.values())[0][1], 24.3)

    def test_annunciator_and_readouts(self):
        from gremlin.bitfocus import lamp_state, _LampFrame
        button = Button(mode="Annunciator", label="GEAR")
        self.assertEqual(lamp_state("retracted"), "retracted")
        self.assertEqual(lamp_state("deploying"), "transition")
        self.assertEqual(lamp_state("retracting"), "transition")
        self.assertEqual(lamp_state("deployed"), "on")
        self.assertEqual(lamp_state(None), "unknown")
        samples = (None, "deployed", "retracted", "deploying", _LampFrame("deploying", True), "fault")
        self.assertEqual(len({next(button.tiles(s)) for s in samples}), len(samples))
        page = Button(mode="Readout", span=3, label="ALT\\n{value}", decimals=0)
        self.assertEqual(len(list(page.tiles(12345))), 3)

    def test_speed_wheel_mapping_and_panel_actions(self):
        from tools.bitfocus_flight_decks import add_speed_inputs, flight_pages, XL, LIVE, SPEED_UP, SPEED_DOWN
        tree = etree.fromstring(b"""<profile><devices>
            <device name="LEFT VPC Stick WarBRD" device-guid="stick"><mode name="Default">
            <button id="24"><vjoyremap mode="VJoySetAxisStepped" comment="speed axis increase"
             latched="True" stepped-input-id="23" stepped-device-id="stick" step-dir="1"/></button>
            </mode></device><device name="OSC"><mode name="Default"/></device>
            </devices></profile>""")
        self.assertEqual(add_speed_inputs(tree), {SPEED_DOWN, SPEED_UP})
        for address, target in ((SPEED_DOWN, "23"), (SPEED_UP, "24")):
            trigger = tree.find(f".//input[@cmd='{address}']//trigger")
            self.assertEqual((trigger.get("device"), trigger.get("input"), trigger.get("mode")), ("stick", target, "pulse"))
        pages = flight_pages(12, {XL: "xl", LIVE: "ld"}, "osc", {})
        for page in pages[2:]:
            actions = action_sets(page.build(self.connections)["page"]["controls"]["0"]["0"])
            for key, addr in (("rotate_left", SPEED_DOWN), ("rotate_right", SPEED_UP)):
                self.assertEqual([(a["options"]["path"]["value"], a["options"]["float"]["value"])
                                  for a in actions[key]], [(addr, 1), (addr, 0)])
            self.assertEqual(actions["down"][0]["definitionId"], "set_page")

    def test_telemetry_field_picker(self):
        from gremlin.telemetry import TelemetryArgument, TelemetryCommand, TelemetryHub
        editor = Designer(Bitfocus())
        fields = {"/msfs/flight": TelemetryCommand("flight", "Flight",
            (TelemetryArgument("Speed", "number"), TelemetryArgument("Altitude", "number", "ft")))}
        def choose(dialog):
            dialog.findChild(QtWidgets.QLineEdit).setText("msfs altitude")
            self.assertEqual(dialog.findChild(QtWidgets.QListWidget).currentRow(), 1)
            return 1
        with patch.object(TelemetryHub, "commands", return_value=fields), patch.object(QtWidgets.QDialog, "exec", choose):
            editor._choose_telemetry()
        button = editor.draft.buttons["0,0"]
        self.assertEqual((button.feedback, button.argument, button.mode), ("/msfs/flight", 1, "Readout"))
        editor.close()

    def test_live_dial_captions_survive_feedback_without_changing_actions(self):
        from tools.bitfocus_flight_decks import flight_pages, XL, LIVE
        pages = flight_pages(12, {XL: "xl", LIVE: "ld"}, "osc", {})
        for page in pages[2:]:
            page.number, page.identity = 14, "demo"
            manager = Bitfocus()
            manager.pages = [page]
            published = page.build(self.connections)["page"]["controls"]
            for r, labels in enumerate((("SPD", "SHLD"), ("ENG", "WPN"), ("VOL", "MFD"))):
                for col, label in zip((2, 5), labels):
                    x = col if f"{r},{col}" in page.buttons else col - 1
                    key = f"{r},{x}"
                    manager.set_value(14, r, x, 123)
                    button, value = manager._pending[14, "demo", page.name, r, x]
                    self.assertIn(label, button._dial_captions)
                    self.assertEqual(button.render(value).pixelColor((col - x) * 144, 0).name(), "#103850")
                    self.assertEqual(published[str(r)][str(col)]["style"]["layers"][2]["base64Image"]["value"],
                                     list(button.tiles())[col - x])
            page.mirror_dials = False
            self.assertIs(page.display_button("0,2"), page.buttons["0,2"])
            plain = page.build(self.connections)["page"]["controls"]
            self.assertEqual(action_sets(plain["0"]["0"])["rotate_left"][0]["options"],
                             action_sets(published["0"]["0"])["rotate_left"][0]["options"])

    def test_page_dropdown_reloads_grid_and_inspector(self):
        from PySide6 import QtCore, QtTest

        manager = Bitfocus()
        other = Page("GEX Radio", "Stream Deck Mini")
        other.buttons["0,0"] = Button(label="Radio", command="/radio")
        manager.pages = [self.page, other]
        editor = Designer(manager)
        self.addCleanup(editor.close)
        editor.show()
        self.app.processEvents()
        old_key = editor.keys["1,3"]
        editor.sample.setEditText("deployed")
        editor.pages.setCurrentIndex(1)
        self.assertTrue(old_key.isHidden())
        self.assertEqual(editor.index, 1)
        self.assertEqual(editor.name.text(), other.name)
        self.assertEqual(editor.devices.currentData()[0], other.panel)
        self.assertEqual(len(editor.keys), 6)
        self.assertEqual(editor.fields["command"].text(), "/radio")
        self.assertEqual(editor.sample.currentText(), "")
        editor.fields["label"].setText("COM")
        editor._save()
        self.assertEqual(editor.pages.currentIndex(), 1)
        self.assertEqual(manager.pages[1].buttons["0,0"].label, "COM")
        QtTest.QTest.keyClick(editor.pages, QtCore.Qt.Key.Key_Up)
        self.assertEqual(editor.index, 0)
        self.assertEqual(editor.draft.name, self.page.name)
        self.assertEqual(len(editor.keys), 32)
        editor._new()
        self.assertEqual(editor.pages.currentIndex(), -1)
        self.assertFalse(editor.draft.buttons)

    def test_missing_image_does_not_hide_remaining_page(self):
        manager = Bitfocus()
        broken = Page("GEX Test", "Stream Deck")
        broken.buttons["0,0"] = Button(image="missing-test-artwork.png")
        broken.buttons["0,1"] = Button(label="Visible")
        manager.pages = [self.page, broken]
        editor = Designer(manager)
        self.addCleanup(editor.close)
        editor.pages.setCurrentIndex(1)
        self.assertEqual(editor.keys["0,0"].text(), "!")
        self.assertFalse(editor.keys["0,1"].icon().isNull())
        editor.pages.setCurrentIndex(0)
        self.assertFalse(editor.keys["1,3"].icon().isNull())
