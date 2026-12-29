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

    def test_package_exchange_after_removing_sources(self):
        from gremlin import bitfocus_module, bitfocus_package as package
        from gremlin.config import Configuration
        from PySide6 import QtCore

        self.enterContext(patch.object(Configuration(), "_data", {}))
        self.enterContext(patch.object(Configuration(), "save"))
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            archive = root / "flight.gexbitfocus"
            with tempfile.TemporaryDirectory() as source:
                images = []
                for color in ("red", "green"):
                    path = Path(source, color, "lamp.svg")
                    path.parent.mkdir()
                    path.write_text(f'<svg xmlns="http://www.w3.org/2000/svg" width="10" height="10"><rect width="10" height="10" fill="{color}"/></svg>')
                    images.append(str(path))
                module = Path(source, "example.py")
                module.write_text("def gear(value): return ('down', value * 2)\n")
                approved, _ = bitfocus_module.approve(module)
                button = self.page.buttons["1,3"]
                button.image, button.active = images
                button.state_images = {"down": images[1]}
                button.callback = "gear"
                self.page.identity, self.page.number = "old-id", 12
                other = Page("Navigation", "Stream Deck", buttons={
                    "0,0": Button(image=images[0], destination=12, target_group="old-surface")})
                package.export_package([self.page, other], archive, approved)
                self.assertEqual(button.image, images[0])
                self.assertEqual(self.page.identity, "old-id")
            pages, files = package.read_package(archive)
            self.assertEqual(len(files), 3)
            self.assertEqual(pages[1].buttons["0,0"].target_group, "")
            self.assertEqual(pages[1].buttons["0,0"].destination, 12)
            manager = Bitfocus()
            editor = Designer(manager)
            self.addCleanup(editor.deleteLater)
            with patch.object(QtWidgets.QFileDialog, "getOpenFileName", return_value=(str(archive), "")), \
                    patch.object(QtCore.QStandardPaths, "writableLocation", return_value=str(root)), \
                    patch.object(editor, "_choose_panels", return_value=pages), patch.object(editor, "_client") as client:
                editor._import_panels()
                client.assert_not_called()
            self.assertEqual(len(manager.pages), 2)
            self.assertEqual((editor.draft.identity, editor.draft.number, editor.draft.group), ("", 0, ""))
            xml = etree.Element("profile")
            manager.to_xml(xml)
            restored = Bitfocus()
            restored.from_xml(xml)
            key = restored.pages[0].buttons["1,3"]
            self.assertEqual(key.command, "/gear")
            self.assertEqual(key.callback, "gear")
            self.assertEqual(key.image, restored.pages[1].buttons["0,0"].image)
            self.assertEqual(key.active, key.state_images["down"])
            self.assertNotEqual(Path(key.image).read_bytes(), Path(key.active).read_bytes())
            self.assertFalse(key.render("down").isNull())
            with self.assertRaises(ValueError):
                bitfocus_module.load(restored.module_path)
            bitfocus_module.approve(restored.module_path)
            self.assertEqual(bitfocus_module.load(restored.module_path)[key.callback](3), ("down", 6))
            drafts, same = package.install(pages[:1], files, root, restored.module_path)
            self.assertEqual(len(drafts), 1)
            self.assertEqual(same, restored.module_path)
            files[package.MODULE] = b"def gear(x): return 0"
            with self.assertRaisesRegex(ValueError, "different backing"):
                package.install(pages, files, root, same)

    def test_package_rejects_bad_assets_without_replacing_previous_export(self):
        import json
        import zipfile
        from gremlin import bitfocus_package as package

        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder, "one.gexbitfocus")
            package.export_package([self.page], path)
            valid = path.read_bytes()
            self.page.buttons["1,3"].image = str(Path(folder, "missing.png"))
            with self.assertRaises(FileNotFoundError):
                package.export_package([self.page], path)
            self.assertEqual(path.read_bytes(), valid)
            with zipfile.ZipFile(path) as archive:
                data = json.loads(archive.read(package.MANIFEST))
            for name in ("../outside.png", "assets/missing.png", "C:/local.png", "backing.py"):
                data["pages"][0]["buttons"]["1,3"]["image"] = name
                with zipfile.ZipFile(path, "w") as archive:
                    archive.writestr(package.MANIFEST, json.dumps(data))
                with self.assertRaises(ValueError):
                    package.read_package(path)

    def test_package_selection_and_cancel(self):
        from gremlin import bitfocus_package as package
        from PySide6 import QtCore

        manager = Bitfocus()
        manager.pages = [self.page]
        editor = Designer(manager)
        self.addCleanup(editor.deleteLater)
        def select_second():
            dialog = QtWidgets.QApplication.activeModalWidget()
            choices = dialog.findChild(QtWidgets.QTreeWidget)
            choices.topLevelItem(0).setCheckState(0, QtCore.Qt.CheckState.Unchecked)
            dialog.accept()
        QtCore.QTimer.singleShot(0, select_second)
        second = Page("Other", "Stream Deck")
        self.assertEqual(editor._choose_panels([self.page, second], False), [second])
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder, "one.gexbitfocus")
            package.export_package([self.page], path)
            with patch.object(QtWidgets.QFileDialog, "getOpenFileName", return_value=(str(path), "")), \
                    patch.object(QtCore.QStandardPaths, "writableLocation", return_value=folder), \
                    patch.object(editor, "_choose_panels", side_effect=[[], [self.page]]):
                editor._import_panels()
                self.assertEqual(manager.pages, [self.page])
                editor._import_panels()
                self.assertEqual(editor.draft.name, "GEX Cockpit (2)")
                self.assertIs(manager.pages[0], self.page)

    def test_package_matches_connected_grids_without_losing_offline_pages(self):
        from gremlin.bitfocus import QtCore, panel_fits
        editor = Designer(Bitfocus())
        self.addCleanup(editor.deleteLater)
        editor._populate_devices([("deck", "Stream Deck XL", "Cockpit")], {})
        small = Page("Flight", "Stream Deck", buttons={"0,0": Button(span=3)})
        dial = Page("Live", "Loupedeck Live", buttons={"0,0": Button(left="/decrease")})
        self.assertTrue(panel_fits(small, "Stream Deck XL"))
        self.assertFalse(panel_fits(small, "Companion · 4×2"))
        self.assertFalse(panel_fits(dial, "Stream Deck XL"))
        QtCore.QTimer.singleShot(0, lambda: QtWidgets.QApplication.activeModalWidget().accept())
        selected = editor._choose_panels([dial, small], False)
        self.assertEqual([(p.name, p.panel, p.group) for p in selected], [("Flight", "Stream Deck XL", "deck")])
        self.assertEqual(small.panel, "Stream Deck")
        editor._populate_devices([], {})
        QtCore.QTimer.singleShot(0, lambda: QtWidgets.QApplication.activeModalWidget().accept())
        self.assertEqual(editor._choose_panels([dial, small], False), [dial, small])

    def test_package_maps_each_draft_to_a_local_alias_or_offline(self):
        from gremlin import bitfocus_package as package
        from PySide6 import QtCore

        manager = Bitfocus()
        editor = Designer(manager)
        self.addCleanup(editor.deleteLater)
        devices = [("pilot", "Stream Deck XL", "SDXL"), ("copilot", "Stream Deck XL", "AUX"),
                   ("instruments", "Loupedeck Live", "LD")]
        editor._populate_devices(devices, {})
        options = []

        def map_devices():
            dialog = QtWidgets.QApplication.activeModalWidget()
            tree = dialog.findChild(QtWidgets.QTreeWidget)
            for i in range(tree.topLevelItemCount()):
                combo = tree.itemWidget(tree.topLevelItem(i), 2)
                options.append([combo.itemText(j) for j in range(combo.count())])
                combo.setCurrentIndex(i)
            dialog.accept()

        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder, "flight.gexbitfocus")
            package.export_package([Page(name, "Stream Deck XL") for name in ("Flight", "Systems", "Spare")], path)
            with patch.object(QtWidgets.QFileDialog, "getOpenFileName", return_value=(str(path), "")), \
                    patch.object(QtCore.QStandardPaths, "writableLocation", return_value=folder):
                QtCore.QTimer.singleShot(0, map_devices)
                editor._import_panels()
        self.assertEqual(options, [["SDXL", "AUX", "Layout only (offline)"]] * 3)
        root = etree.Element("profile")
        manager.to_xml(root)
        restored = Bitfocus()
        restored.from_xml(root)
        self.assertEqual([p.group for p in restored.pages], ["pilot", "copilot", ""])
        editor._load(1)
        self.assertEqual(editor.devices.currentText(), "AUX")
        editor._load(2)
        self.assertEqual(editor.devices.currentData(), ("Stream Deck XL", ""))

    def test_distributed_star_citizen_packages_render_and_rebind(self):
        from gremlin import bitfocus_package as package, bitfocus_module
        from PySide6 import QtCore
        from gremlin.config import Configuration

        self.enterContext(patch.object(Configuration(), "_data", {}))
        self.enterContext(patch.object(Configuration(), "save"))
        root = Path(__file__).resolve().parents[1] / "plugins/starcitizen/panels"
        local = {"new-osc": dict(moduleId="generic-osc", label="Local", enabled=True)}
        for model, count in (("Stream Deck", 1), ("Stream Deck XL", 4), ("Loupedeck Live", 3)):
            with self.subTest(model=model), tempfile.TemporaryDirectory() as folder:
                pages, files = package.read_package(root / f"SC {model}.gexbitfocus")
                self.assertEqual(len(pages), count)
                manager = Bitfocus()
                editor = Designer(manager)
                self.addCleanup(editor.deleteLater)
                editor._populate_devices([("local", model, "Local panel")], local)
                QtCore.QTimer.singleShot(0, lambda: QtWidgets.QApplication.activeModalWidget().accept())
                selected = editor._choose_panels(pages, package.MODULE in files)
                self.assertEqual(len(selected), count)
                manager.pages, manager.module_path = package.install(selected, files, folder)
                if manager.module_path:
                    bitfocus_module.approve(manager.module_path)
                editor = Designer(manager)
                self.addCleanup(editor.deleteLater)
                editor._populate_devices([("local", model, "Local panel")], local)
                for i, page in enumerate(manager.pages):
                    self.assertEqual(page.panel, model)
                    self.assertTrue(all(b.destination <= 0 for b in page.buttons.values()))
                    editor._load(i)
                    editor._prepare()
                    self.assertEqual(editor.draft.group, "local")
                    built = editor.draft.build(local)
                    self.assertEqual(set(built["instances"]), {"new-osc"})
                    self.assertTrue(built["page"]["controls"])

    def test_profile_module_requires_local_approval_and_preserves_callback(self):
        from gremlin import bitfocus_module
        from gremlin.config import Configuration

        config = Configuration()
        self.enterContext(patch.object(config, "_data", {}))
        self.enterContext(patch.object(config, "save"))
        manager = Bitfocus()
        manager.pages = [self.page]
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder, "feedback.py")
            path.write_text("def gear(value): return value\n", encoding="utf8")
            with self.assertRaises(ValueError):
                bitfocus_module.load(str(path))
            editor = Designer(manager)
            self.addCleanup(editor.deleteLater)
            editor._set_module(*bitfocus_module.approve(path))
            editor._pick("1,3")
            editor.callback_box.setCurrentText("gear")
            self.assertEqual(editor.draft.buttons["1,3"].callback, "gear")
            editor._pick("0,0")
            self.assertEqual(editor.callback_box.currentText(), "Direct feedback")
            editor._pick("1,3")
            self.assertEqual(editor.callback_box.currentText(), "gear")
            editor._save()
            root = etree.Element("profile")
            manager.to_xml(root)
            restored = Bitfocus()
            restored.from_xml(root)
            self.assertEqual(restored.module_path, str(path.resolve()))
            self.assertEqual(restored.pages[0].buttons["1,3"].callback, "gear")
            self.assertEqual(bitfocus_module.load(restored.module_path)["gear"](7), 7)
            path.write_text("raise RuntimeError('changed')\ndef gear(value): return value", encoding="utf8")
            with self.assertRaisesRegex(ValueError, "changed"):
                bitfocus_module.load(restored.module_path)
            # Selecting a file only parses its function names in the editor.
            self.assertEqual(bitfocus_module.approve(path)[1], ["gear"])

    def test_example_feedback_updates_image_and_number_independently(self):
        from unittest.mock import Mock
        from gremlin import bitfocus_module
        from gremlin.config import Configuration

        config = Configuration()
        self.enterContext(patch.object(config, "_data", {}))
        self.enterContext(patch.object(config, "save"))
        sample = Path(__file__).resolve().parents[1] / "docs/examples/bitfocus_panel_feedback.py"
        manager = Bitfocus()
        manager.module_path, _ = bitfocus_module.approve(sample)
        manager._callbacks = bitfocus_module.load(manager.module_path)
        manager._live = [{"id": "test"}]
        manager._job = Mock()
        manager._job.done.return_value = False
        manager._hub = Mock()
        manager._osc = Mock()
        self.page.number, self.page.identity = 1, "test"
        manager.pages = [self.page]
        gear = self.page.buttons["1,3"]
        gear.callback = "gear_image"
        speed = "/star-citizen/vehicle/flight/instruments/speed"
        self.page.buttons["0,0"] = Button(feedback=speed, callback="speed_kmh", decimals=1)
        self.page.buttons["0,1"] = Button(feedback=speed, callback="speed_image_and_value", decimals=1)
        readings = {gear.feedback: ("deploying",), speed: (100.04,)}
        manager._hub.latest.side_effect = readings.get
        manager._tick()
        def values():
            return {key[-2:]: data[1] for key, data in manager._pending.items()}
        self.assertEqual(values(), {(1, 3): "moving", (0, 0): 360.1,
                                    (0, 1): bitfocus_module.KeyDisplay("warning", 360.1)})
        manager._pending.clear()
        manager._tick()
        self.assertFalse(manager._pending)
        readings.clear()
        manager._tick()
        self.assertEqual(values(), {(1, 3): "unknown", (0, 0): None,
                                    (0, 1): bitfocus_module.KeyDisplay("unknown", None)})
        manager._callbacks["gear_image"] = Mock(side_effect=ValueError("bad gear"))
        readings.update({gear.feedback: ("deployed",), speed: (0,)})
        with self.assertLogs("system", level="ERROR"):
            manager._tick()
        self.assertIsNone(values()[1, 3])
        self.assertEqual(values()[0, 0], 0)
        manager._osc.latest_message.assert_not_called()

    def _ensure_test_font(self):
        from PySide6.QtGui import QFontDatabase
        if not QFontDatabase.families():
            # Windows Qt's offscreen platform does not enumerate system fonts.
            font = Path(os.environ["WINDIR"]) / "Fonts" / "segoeuib.ttf"
            font_id = QFontDatabase.addApplicationFont(str(font))
            self.assertGreaterEqual(font_id, 0)
            self.addCleanup(QFontDatabase.removeApplicationFont, font_id)

    def test_callback_selects_artwork_and_formats_a_value_on_the_same_key(self):
        self._ensure_test_font()
        from gremlin.bitfocus_module import KeyDisplay
        from PySide6.QtGui import QImage
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder, "warning.png")
            image = QImage(144, 144, QImage.Format_RGB32)
            image.fill(0xFFAB1200)
            self.assertTrue(image.save(str(path)))
            key = Button(label="{value}", state_images={"warning": str(path)}, decimals=1)
            first = key.render(KeyDisplay("warning", 385))
            self.assertEqual(first.pixelColor(7, 7).name(), "#ab1200")
            self.assertNotEqual(first, key.render(KeyDisplay("warning", 400)))
            self.assertNotEqual(first.pixelColor(7, 7), key.render(KeyDisplay("normal", 385)).pixelColor(7, 7))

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

    def test_rectangular_widget_round_trip_preview_and_shrink(self):
        from copy import deepcopy
        manager = Bitfocus()
        page = Page("GEX Gauges", "Stream Deck XL")
        page.buttons["1,2"] = Button(mode="Gauge", rows=2, span=2, feedback="/fuel", color="#82e8ff")
        manager.pages.append(page)
        root = etree.Element("profile")
        manager.to_xml(root)
        loaded = Bitfocus()
        loaded.from_xml(root)
        self.assertEqual(loaded.pages, manager.pages)
        editor = Designer(loaded)
        self.addCleanup(editor.close)
        editor._pick("2,3")
        self.assertEqual(editor.key, "1,2")
        self.assertEqual(editor.fields["rows"].value(), 2)
        self.assertEqual(editor.fields["span"].value(), 2)
        self.assertTrue(editor.keys["2,3"].isChecked())
        source = page.build({})
        cells = source["page"]["controls"]
        self.assertEqual({(r, c) for r in cells for c in cells[r]}, {("1", "2"), ("1", "3"), ("2", "2"), ("2", "3")})
        changed = deepcopy(page)
        changed.buttons["1,2"].rows = 1
        self.assertEqual(set(changed.build_update(source, page, {})["page"]["controls"]), {"1"})
        page.buttons["2,3"] = Button()
        with self.assertRaisesRegex(ValueError, "Overlapping"):
            page.validate()
        del page.buttons["2,3"]
        page.buttons["1,2"].rows = 4
        with self.assertRaisesRegex(ValueError, "fit"):
            page.validate()

    def test_segment_and_text_keys_keep_characters_together(self):
        from gremlin.bitfocus_widgets import split_line
        self._ensure_test_font()
        self.assertEqual(split_line("1234", 4, True), ["1", "2", "3", "4"])
        self.assertEqual(split_line("123.456", 3, True), ["12", "3.4", "56"])
        self.assertEqual(split_line("A\u0301B🚀", 3), ["A\u0301", "B", "🚀"])
        for mode in ("7-segment", "14-segment", "Readout"):
            button = Button(mode=mode, span=4, size=120, decimals=2)
            self.assertEqual(len(list(button.tiles(123.45))), 4)
            self.assertNotEqual(list(button.tiles(123.45)), list(button.tiles(123.46)))
            image = button.render(123456789.12)
            for boundary in (144, 288, 432):
                for x in (boundary - 1, boundary):
                    self.assertTrue(all(image.pixelColor(x, y).name() == "#10151e" for y in range(144)))

    def test_live_widget_delivery_updates_only_changed_keys(self):
        from gremlin.bitfocus import _deliver
        from threading import Event
        pages = [dict(id="stable", name="HOME_SD")]
        sent = {}
        fader = Button(mode="Fader", rows=4, feedback="/power")
        def deliver(value):
            _deliver({(1, "stable", "HOME_SD", 0, 3): (fader, value)}, Event(), pages, sent)
        with patch("gremlin.bitfocus._post") as post:
            deliver(10)
            self.assertEqual([c.args[:4] for c in post.call_args_list], [(1, r, 3, "style") for r in range(4)])
            post.reset_mock()
            deliver(10)
            post.assert_not_called()
            deliver(12)
            self.assertGreater(post.call_count, 0)
            self.assertLess(post.call_count, 4)
            pages[0]["id"] = "another"
            with self.assertRaisesRegex(ValueError, "changed"):
                deliver(100)

    def test_mappings_create_unique_paired_commands_without_setup_prompts(self):
        from gremlin import shared_state
        from unittest.mock import Mock

        manager = Bitfocus()
        manager.pages.append(self.page)
        editor = Designer(manager)
        self.addCleanup(editor.close)
        profile = Mock(bitfocus=manager)
        self.enterContext(patch.object(shared_state, "current_profile", profile))
        self.enterContext(patch.object(shared_state, "edit_mode", "Default"))
        self.enterContext(patch("gremlin.bitfocus.osc_inputs", return_value=[]))
        create = self.enterContext(patch("gremlin.bitfocus.create_osc_input"))
        edit = self.enterContext(patch.object(editor, "_edit_osc_actions"))
        confirm = self.enterContext(patch("gremlin.ui.ui_common.ConfirmBox"))
        addresses = set()
        for gesture in ("command", "left", "right"):
            field = editor.fields[gesture]
            action = editor.action_buttons[gesture]
            for value in ("gear", "/bad path"):
                field.setText(value)
                self.assertFalse(action.isEnabled())
                editor._actions(gesture)
                self.assertIn("OSC address", editor.note.text())
            field.setText("/gear")
            self.assertTrue(action.isEnabled())
            field.clear()
            self.assertTrue(action.isEnabled())
            create.reset_mock()
            action.click()
            address = field.text()
            self.assertRegex(address, rf"^/gex/bitfocus/key/[0-9a-f]{{32}}/{gesture}$")
            addresses.add(address.split("/")[-2])
            self.assertEqual(editor.fields["feedback"].text(), editor.fields["command"].text())
            create.assert_called_once_with(profile, "Default", address, rotary=gesture != "command")
            edit.assert_called_with(create.return_value, address)
        self.assertEqual(len(addresses), 3)
        confirm.assert_not_called()
        data = editor.draft.build(self.connections)
        sets = action_sets(data["page"]["controls"]["0"]["0"])
        for event, gesture, values in (("down", "command", [1]), ("up", "command", [0]), ("rotate_left", "left", [1, 0]), ("rotate_right", "right", [1, 0])):
            self.assertEqual([a["options"]["float"]["value"] for a in sets[event]], values)
            self.assertEqual([a["options"]["path"]["value"] for a in sets[event]], [editor.fields[gesture].text()] * len(values))
        editor._pick("1,3")
        editor.action_buttons["command"].click()
        create.assert_called_with(profile, "Default", "/gear", rotary=False)
        editor.fields["command"].clear()
        editor.action_buttons["command"].click()
        self.assertEqual(editor.fields["feedback"].text(), "/star-citizen/gear")
        editor._pick("1,0")
        editor.fields["destination"].setValue(4)
        confirm.return_value = False
        create.reset_mock()
        editor.action_buttons["command"].click()
        confirm.assert_called_once()
        create.assert_not_called()
        self.assertEqual(editor.fields["destination"].value(), 4)

    def test_offline_mapping_uses_only_unambiguous_enabled_osc_connection(self):
        from unittest.mock import Mock

        editor = Designer(Bitfocus())
        self.addCleanup(editor.close)
        editor.fields["command"].setText("/gex/bitfocus/key/test/command")
        client = Mock()
        connections = client.connections.return_value = {"off": dict(moduleId="generic-osc", enabled=False)}
        with self.assertRaisesRegex(ValueError, "enable"):
            editor._page_connections(client)
        connections["first"] = connections["second"] = dict(moduleId="generic-osc", enabled=True, label="OSC")
        with self.assertRaisesRegex(ValueError, "choose"):
            editor._page_connections(client)
        del connections["second"]
        data = editor.draft.build(editor._page_connections(client))
        self.assertEqual(action_sets(data["page"]["controls"]["0"]["0"])["down"][0]["connectionId"], "first")

    def test_generated_mapping_reopens_and_renames_without_losing_the_input(self):
        from gremlin import base_profile, joystick_handling, shared_state
        from gremlin.bitfocus import osc_inputs
        from gremlin.ui import osc_device

        self.enterContext(patch.object(joystick_handling, "_joystick_initialized", True))
        self.enterContext(patch.object(shared_state, "current_profile", None))
        self.enterContext(patch.object(shared_state, "edit_mode", "Default"))
        self.enterContext(patch.object(osc_device, "InputOscClient"))
        joystick_handling.registerSpecialDevices()
        profile = shared_state.current_profile = base_profile.Profile()
        editor = Designer(profile.bitfocus)
        self.addCleanup(editor.close)
        with patch.object(editor, "_edit_osc_actions") as edit:
            editor._actions("command")
            field = editor.fields["command"]
            address = field.text()
            item = edit.call_args.args[0]
            self.assertEqual(osc_inputs(profile, "Default", address), [item])
            editor._actions("command")
            edit.assert_called_with(item, address)
            field.setText("/cockpit/gear")
            field.editingFinished.emit()
            self.assertEqual(editor.fields["feedback"].text(), "/cockpit/gear")
            self.assertEqual(osc_inputs(profile, "Default", address), [])
            self.assertEqual(osc_inputs(profile, "Default", "/cockpit/gear"), [item])
            editor._actions("command")
            edit.assert_called_with(item, "/cockpit/gear")

    def test_generated_rotary_feedback_survives_both_edges_between_ticks(self):
        from unittest.mock import Mock
        from gremlin.bitfocus import _deliver

        manager = Bitfocus()
        self.page.number, self.page.identity = 1, "deck"
        manager.pages = [self.page]
        path = "/gex/bitfocus/key/abc/left"
        self.page.buttons = {"0,0": Button(left=path, feedback=path)}
        with patch.object(Bitfocus, "_tick"):
            manager.start()
        self.addCleanup(manager.stop)
        manager._live = [{"id": "deck", "name": self.page.name}]
        manager._hub = Mock()
        manager._hub.latest.return_value = None
        manager._hub.command.return_value = None
        manager._job = Mock()
        manager._job.done.return_value = False
        post = self.enterContext(patch("gremlin.bitfocus._post"))
        with patch.object(manager._osc, "latest_message", return_value=(0,)), patch("gremlin.bitfocus.monotonic") as clock:
            clock.return_value = 1.0
            manager._osc.osc_message.emit(path, (1,))
            manager._osc.osc_message.emit(path, (0,))
            manager._tick()
            self.assertEqual(next(iter(manager._pending.values()))[1], 1)
            _deliver(manager._pending, manager._stopped, manager._live)
            clock.return_value = 1.3
            manager._tick()
            self.assertEqual(next(iter(manager._pending.values()))[1], 0)
            _deliver(manager._pending, manager._stopped, manager._live)
        self.assertEqual([c.args[:4] for c in post.call_args_list], [(1, 0, 0, "style")] * 2)
        self.assertNotEqual(post.call_args_list[0].args[4]["png64"], post.call_args_list[1].args[4]["png64"])

    def test_live_dropdown_loads_directly_and_preserves_cancelled_edits(self):
        from unittest.mock import MagicMock
        from gremlin.bitfocus import QtCore

        editor = Designer(Bitfocus())
        self.addCleanup(editor.close)
        client = MagicMock()
        client.__enter__.return_value = client
        client.pages.return_value = [{"id": "home", "name": "HOME_SD"}, {"id": "sim", "name": "MSFS_SD"}]
        client.connections.return_value = self.connections
        data = self.page.build(self.connections)
        data["page"].update(id="sim", name="MSFS_SD")
        client.export.return_value = data
        with (tempfile.TemporaryDirectory() as temp,
              patch.object(QtCore.QStandardPaths, "writableLocation", return_value=temp),
              patch.object(editor, "_client", return_value=client),
              patch("gremlin.bitfocus.surfaces", return_value=[]),
              patch("gremlin.ui.ui_common.ConfirmBox", return_value=False)):
            editor.discover_pages()
            self.assertEqual(editor.pages.count(), 2)
            editor.pages.setCurrentIndex(1)
            self.assertEqual(editor.name.text(), "MSFS_SD")
            editor.fields["label"].setText("My edit")
            editor.pages.setCurrentIndex(0)
            self.assertEqual(editor.pages.currentIndex(), 1)
            self.assertEqual(editor.fields["label"].text(), "My edit")
            client.export.assert_called_once_with(2)

    def test_combined_page_selector_merges_by_identity_and_keeps_drafts(self):
        from unittest.mock import MagicMock

        manager = Bitfocus()
        self.page.number, self.page.identity = 2, "managed"
        manager.pages = [self.page, Page(self.page.name, self.page.panel), Page("Offline", "Stream Deck", number=9, identity="offline")]
        editor = Designer(manager)
        self.addCleanup(editor.close)
        client = MagicMock()
        client.__enter__.return_value = client
        data = self.page.build(self.connections)
        data["page"]["id"] = "managed"
        client.export.return_value = data
        self.enterContext(patch.object(editor, "_client", return_value=client))
        live = [dict(id="other", name=self.page.name), dict(id="managed", name=self.page.name)]
        editor._set_live_pages(live)
        self.assertEqual(editor.pages.count(), 4)
        self.assertEqual(editor.pages.currentIndex(), 1)
        editor.pages.activated.emit(1)
        client.export.assert_called_once_with(2)
        self.assertIs(editor.source, data)
        self.assertEqual(editor.index, 0)
        self.assertEqual(editor.draft.buttons, self.page.buttons)
        editor.pages.setCurrentIndex(2)
        self.assertEqual(editor.index, 1)
        self.assertIsNone(editor.source)
        editor.fields["label"].setText("Working")
        editor._set_live_pages(live + [dict(id="new", name="New")])
        self.assertEqual(editor.pages.currentIndex(), 3)
        self.assertEqual(editor.fields["label"].text(), "Working")
        editor._save()
        self.assertEqual(editor.pages.currentIndex(), 3)
        self.assertEqual(manager.pages[1].buttons["0,0"].label, "Working")
        editor.pages.setCurrentIndex(4)
        self.assertEqual(editor.draft.identity, "offline")
        client.export.assert_called_once()
        client.__enter__.side_effect = ConnectionError("offline")
        editor.discover_pages()
        self.assertEqual(editor.pages.count(), 3)
        self.assertEqual(editor.pages.currentIndex(), 2)
        editor.pages.setCurrentIndex(0)
        self.assertEqual(editor.draft.identity, "managed")
        self.assertIsNone(editor.source)
        client.export.assert_called_once()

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

    def test_startup_page_is_per_surface_and_persists(self):
        manager = Bitfocus()
        self.page.number, self.page.identity = 1, "first"
        other = Page("GEX Systems", "Stream Deck XL", "group:deck", number=2, identity="second")
        manager.pages = [self.page, other]
        editor = Designer(manager)
        self.addCleanup(editor.close)
        settings = editor.settings
        settings._populate({})
        self.assertEqual(settings.startup_page.currentIndex(), 0)
        settings.startup_page.setCurrentIndex(1)
        self.assertEqual(manager.startup_pages, {"group:deck": "first"})
        settings.startup_page.setCurrentIndex(2)
        root = etree.Element("profile")
        manager.to_xml(root)
        loaded = Bitfocus()
        loaded.from_xml(root)
        self.assertEqual(loaded.startup_pages, {"group:deck": "second"})
        settings.startup_page.setCurrentIndex(0)
        self.assertEqual(manager.startup_pages, {})
        loaded.from_xml(etree.Element("profile"))
        self.assertEqual(loaded.startup_pages, {})

    def test_startup_waits_for_companion_and_runs_once(self):
        from threading import Event
        from unittest.mock import Mock

        manager = Bitfocus()
        manager._pool = Mock()
        manager._stopped = Event()
        manager._startup_pending = True
        manager._retry.start()
        manager._tick()
        manager._pool.submit.assert_not_called()
        manager._live = [{"name": "GEX Cockpit", "id": "first"}]
        manager._tick()
        manager._tick()
        manager._pool.submit.assert_called_once()
        manager.stop()

    def test_startup_skips_other_surfaces_and_cancelled_requests(self):
        from threading import Event

        self.page.number, self.page.identity = 1, "first"
        layout = [self.page, Page("GEX Other", "Stream Deck XL", "group:other", number=2, identity="other")]
        stopped = Event()
        with patch.object(Bitfocus, "_navigate") as navigate:
            Bitfocus._show_startup_pages(layout, {"group:deck": "first"}, stopped)
            stopped.set()
            Bitfocus._show_startup_pages(layout, {"group:deck": "first"}, stopped)
            navigate.assert_called_once_with(layout, 1, stopped)

    def test_internal_osc_loopback_select_and_back(self):
        from gremlin.ui.osc_device import OscClient, OscInterface
        from gremlin import bitfocus_banner
        from unittest.mock import call

        manager = Bitfocus()
        self.page.number, self.page.identity = 1, "flight"
        other = Page("GEX Radio", "Stream Deck", "group:other", number=2, identity="radio")
        nav = navigation([self.page, other], "GEX Navigation")
        nav.number, nav.identity = 3, "navigation"
        manager.pages = [self.page, other, nav]
        interface = OscInterface()
        sender = OscClient(interface.hostIp, interface.hostPort)
        sender.start()
        self.addCleanup(sender.stop)
        self.assertTrue(sender.isLoopback)
        with patch.object(Bitfocus, "_tick"):
            manager.start()
        self.addCleanup(manager.stop)
        manager._live = [dict(id=p.identity, name=p.name) for p in manager.pages]
        from action_plugins.map_to_osc import MapToOscFunctor, MapToOscWidget, OscInputWidget
        from types import SimpleNamespace
        from unittest.mock import Mock
        parameter = OscInputWidget(enabled=True, is_press_integer=True, value_press=1, value_release=0)
        self.addCleanup(parameter.deleteLater)
        action = SimpleNamespace(command="/gex/bitfocus/select", input_is_axis=lambda: False, v1_enabled=True,
                                 v2_enabled=False, v1_is_send_on_press_enabled=True, v1_is_send_on_release_enabled=True,
                                 v1_is_press_integer=True, v1_is_release_integer=False)
        editor = SimpleNamespace(action_data=action, _v1_widget=parameter)
        parameter.setValuePressed(2)
        parameter._value_release_widget._is_int_widget.click()
        self.assertEqual(parameter.valueReleased(), 0)
        MapToOscWidget._v1_value_press_changed(editor)
        MapToOscWidget._v1_value_release_changed(editor)
        self.assertEqual((action.v1_press, action.v1_release), (2, 0))
        functor = SimpleNamespace(action_data=action, osc_client=sender, _start_client=Mock(return_value=True))
        for pressed in (True, False):
            MapToOscFunctor.process_event(functor, SimpleNamespace(is_pressed=pressed), None)
        sender.send("/gex/bitfocus/previous", 1)
        sender.send("/gex/bitfocus/previous", 0)
        sender.sendEx("/gex/bitfocus/select", ["gex cockpit"])
        sender.send("/gex/bitfocus/previous/2", 1)
        sender.send("/gex/bitfocus/select/1", 1)
        sender.send("/gex/bitfocus/select/1", 0)
        sender.send("/gex/bitfocus/select", 1.5)
        sender.send("/other", 1)
        self.assertEqual(list(manager._navigation_commands),
                         [(False, 2), (True, None), (False, "gex cockpit"), (True, 2), (False, 1)])
        manager._pending.clear()
        self.page.buttons.clear()
        with (patch("gremlin.bitfocus.Companion") as api, patch("gremlin.bitfocus._post") as post,
              patch.object(bitfocus_banner.running, "is_set", return_value=False)):
            client = api.return_value.__enter__.return_value
            client.pages.return_value = manager._live
            client.export.return_value = nav.build({})
            for _ in range(5):
                manager._tick()
                manager._job.result(timeout=2)
            manager._tick()
            self.assertEqual(post.call_args_list, [call(3, "0", str(col), "press", {}) for col in (1, 3, 0, 3, 0)])
            self.assertEqual(manager._last_surface, "group:deck")
            manager.stop()
            sender.send("/gex/bitfocus/previous", 1)
            self.assertFalse(manager._navigation_commands)

    def test_named_device_and_page_from_editor_and_map_to_osc_ex(self):
        from action_plugins.map_to_osc_ex import MapToOscEx, OscArg
        from gremlin.ui.osc_device import OscClient, OscInterface
        from gremlin import bitfocus_banner
        from types import SimpleNamespace
        from unittest.mock import Mock, call

        manager = Bitfocus()
        first = Page("GEX Flight / Power", "Stream Deck", "left", number=1, identity="first")
        second = Page(first.name, first.panel, "right", number=2, identity="second")
        nav = navigation([first, second], "GEX Navigation")
        nav.number, nav.identity = 3, "nav"
        manager.pages = [first, second, nav]
        devices = [("left", first.panel, "Pilot"), ("right", second.panel, "Co Pilot")]
        editor = Designer(manager)
        self.addCleanup(editor.deleteLater)
        self.assertTrue(editor.osc_selection.isReadOnly())
        self.assertEqual(editor.osc_selection.text(), "/gex/bitfocus/select/1")
        editor._populate_devices(devices, {})
        self.assertIn("/select/Pilot/", editor.osc_selection.text())
        editor._new()
        self.assertFalse(editor.osc_selection.text())
        self.assertFalse(editor.copy_osc.isEnabled())
        editor._load(1)
        editor._populate_devices(devices + [("duplicate", second.panel, "Co Pilot")], {})
        self.assertEqual(editor.osc_selection.text(), "/gex/bitfocus/select/2")
        editor._populate_devices(devices, {})
        self.assertTrue(editor.copy_osc.isEnabled())
        with patch.object(QtWidgets.QApplication, "clipboard") as clipboard:
            from PySide6 import QtCore, QtTest
            QtTest.QTest.mouseClick(editor.copy_osc, QtCore.Qt.MouseButton.LeftButton)
            address = clipboard.return_value.setText.call_args.args[0]
        self.assertEqual(address, editor.osc_selection.text())
        self.assertEqual(address, "/gex/bitfocus/select/Co%20Pilot/GEX%20Flight%20%2F%20Power")
        interface = OscInterface()
        sender = OscClient(interface.hostIp, interface.hostPort)
        sender.start()
        self.addCleanup(sender.stop)
        with patch.object(Bitfocus, "_tick"):
            manager.start()
        self.addCleanup(manager.stop)
        manager._live = [dict(id=p.identity, name=p.name) for p in manager.pages]
        sender.send(address, 1)
        sender.send(address, 0)
        args = [OscArg(0, "PILOT"), OscArg(1, "gex flight / power")]
        for arg in args:
            arg.setSourceMode("value")
        action = SimpleNamespace(command="/gex/bitfocus/select", args=args, osc_client=sender,
                                 input_is_axis=lambda: False, _start_client=Mock(return_value=True),
                                 exec_on_press=True, exec_on_release=False)
        for edge in (True, False):
            MapToOscEx.process_event(action, edge, None)
        sender.sendEx("/gex/bitfocus/select", ["Pilot", ""])
        self.assertEqual(len(manager._navigation_commands), 2)
        with (patch("gremlin.bitfocus.Companion") as api, patch("gremlin.bitfocus._post") as post,
              patch("gremlin.bitfocus.surfaces", return_value=[(*d, d[0]) for d in devices]) as discover,
              patch.object(bitfocus_banner.running, "is_set", return_value=False)):
            client = api.return_value.__enter__.return_value
            client.pages.return_value = manager._live
            client.export.return_value = nav.build({})
            for _ in range(2):
                manager._tick()
                manager._job.result(timeout=2)
            manager._tick()
            self.assertEqual(post.call_args_list, [call(3, "0", "1", "press", {}), call(3, "0", "0", "press", {})])
            self.assertEqual(manager._last_surface, "left")
            with self.assertLogs("system", level="WARNING"):
                for selector in [("Offline", first.name), ("Pilot", "Missing")]:
                    manager._run_navigation(manager.pages, False, selector, None, manager._stopped)
                discover.return_value = [(*d, d[0]) for d in devices] + [("other", first.panel, "pilot", "third")]
                manager._run_navigation(manager.pages, False, ("Pilot", first.name), None, manager._stopped)
            self.assertEqual(post.call_count, 2)

    def test_osc_navigation_rejects_ambiguous_or_modified_targets(self):
        from threading import Event

        self.page.number, self.page.identity = 1, "flight"
        other = Page("GEX Radio", "Stream Deck", "group:other", number=2, identity="radio")
        nav = navigation([self.page, other], "GEX Navigation")
        nav.number, nav.identity = 3, "navigation"
        layout = [self.page, other, nav, Page("Draft", "Stream Deck")]
        stop = Event()
        with (patch("gremlin.bitfocus.Companion") as api, patch("gremlin.bitfocus._post") as post,
              self.assertLogs("system", level="WARNING")):
            Bitfocus._run_navigation(layout, True, None, None, stop)
            Bitfocus._run_navigation(layout, False, "Draft", None, stop)
            Bitfocus._run_navigation(layout, False, 99, None, stop)
            api.assert_not_called()
            client = api.return_value.__enter__.return_value
            client.pages.return_value = [dict(id=p.identity, name=p.name) for p in layout[:3]]
            data = nav.build({})
            action_sets(data["page"]["controls"]["0"]["2"])["down"][0]["options"]["page"]["value"] = 2
            client.export.return_value = data
            Bitfocus._run_navigation(layout, True, 1, None, stop)
            stop.set()
            Bitfocus._run_navigation(layout, False, 1, None, stop)
            post.assert_not_called()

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

    def test_navigation_shortcuts_and_companion_history(self):
        manager = Bitfocus()
        manager.pages = [self.page, Page("GEX Navigation Flight", "Stream Deck XL", identity="index", number=2)]
        editor = Designer(manager)
        self.addCleanup(editor.close)
        editor._set_live_pages([dict(id="gear", name="Gear"), dict(id="index", name="GEX Navigation Flight")])
        with patch.object(QtWidgets.QInputDialog, "getItem", return_value=(editor.pages.itemText(0), True)):
            editor._quick_nav("page")
        editor._pick("0,1")
        editor._quick_nav("back")
        editor._pick("0,2")
        editor._quick_nav("index")
        controls = editor.draft.build(self.connections)["page"]["controls"]["0"]
        for col, target in enumerate((1, "back", 2)):
            action, = action_sets(controls[str(col)])["down"]
            self.assertEqual(action["definitionId"], "set_page")
            self.assertEqual(action["options"]["page"]["value"], target)
            self.assertEqual(action["options"]["surfaceId"]["value"], "self")

    def test_spacing_skips_bezels_in_banner_and_published_images(self):
        import base64
        from PySide6 import QtGui
        from gremlin.bitfocus_banner import banner_tiles
        from gremlin.bitfocus_widgets import KEY

        # Unequal horizontal and vertical gaps, with magenta marking hidden pixels.
        source = QtGui.QImage(2 * KEY + 36, 2 * KEY + 18, QtGui.QImage.Format.Format_RGB32)
        source.fill(QtGui.QColor("magenta"))
        colors = {(0, 0): "red", (0, 1): "green", (1, 0): "blue", (1, 1): "yellow"}
        with QtGui.QPainter(source) as painter:
            for (row, col), color in colors.items():
                painter.fillRect(col * (KEY + 36), row * (KEY + 18), KEY, KEY, QtGui.QColor(color))
        cells = dict.fromkeys(colors, (KEY, KEY))
        tiles = banner_tiles(cells, source, dict.fromkeys(colors, (36, 18)))
        with tempfile.TemporaryDirectory() as folder, patch("gremlin.bitfocus_widgets.key_gap", return_value=(25., 12.5)):
            filename = str(Path(folder) / "grid.png")
            self.assertTrue(source.save(filename))
            page = Page("GEX Grid", "Stream Deck XL")
            page.buttons["0,0"] = Button(image=filename, span=2, rows=2)
            published = page.build({})["page"]["controls"]
            for (row, col), color in colors.items():
                png = published[str(row)][str(col)]["style"]["layers"][2]["base64Image"]["value"]
                for data in (png, tiles[row, col][1]):
                    image = QtGui.QImage.fromData(base64.b64decode(data.split(",")[1]))
                    for x in (0, KEY - 1):
                        for y in (0, KEY - 1):
                            self.assertEqual(image.pixelColor(x, y), QtGui.QColor(color))
            self.assertEqual(page.buttons["0,0"]._pitch, (KEY, KEY))

    def test_banner_uses_reported_bitmap_geometry(self):
        from gremlin.bitfocus_banner import display_cells, banner_tiles, ARTWORK
        from PySide6.QtGui import QImage
        image = QImage(str(ARTWORK))
        self.assertFalse(image.isNull())
        for rows, cols in ((2, 3), (3, 5), (4, 8), (4, 12), (5, 2), (1, 6)):
            layout = {"stylePresets": {"default": {"bitmap": {"w": 96, "h": 96}}},
                      "controls": {(y, x): dict(row=y, column=x) for y in range(rows) for x in range(cols)}}
            cells = display_cells({}, layout)
            self.assertEqual(len(banner_tiles(cells, image)), rows * cols)
            rotated = display_cells({"rotation": "surface90"}, layout)
            self.assertEqual(set(rotated), {(x, y) for x in range(cols) for y in range(rows)})
        layout["stylePresets"]["strip_native"] = {"bitmap": {"w": 48, "h": 86}}
        layout["controls"][0, 0]["stylePreset"] = "strip_native"
        layout["controls"][0, 1]["stylePreset"] = "empty"
        self.assertEqual(set(display_cells({}, layout)), {(0, c) for c in range(2, 6)})

    def test_banner_waits_for_initial_profile(self):
        from gremlin import bitfocus_banner as banner
        from unittest.mock import Mock
        window = Mock()
        window.isProfileLoading.side_effect = [True, False]
        with (patch.object(banner, "banner_enabled", return_value=True) as enabled,
              patch.object(banner.QtCore.QTimer, "singleShot") as timer,
              patch.object(banner, "start") as start):
            banner.schedule(window)
            timer.call_args.args[-1]()
            start.assert_not_called()
            timer.call_args.args[-1]()
            start.assert_called_once_with()
            timer.reset_mock()
            enabled.return_value = False
            banner.schedule(window)
            timer.assert_not_called()

    def test_banner_retries_discovery_until_displays_connect(self):
        from gremlin import bitfocus_banner as banner
        from unittest.mock import MagicMock
        with (patch("socket.create_connection", side_effect=[OSError(), MagicMock(), MagicMock()]),
              patch.object(banner, "Companion"), patch.object(banner.time, "sleep"),
              patch.object(banner, "_play", side_effect=[False, True]) as play):
            banner._run()
            self.assertEqual(play.call_count, 2)

    def test_banner_cache_reuses_frames_and_rebuilds_after_changes(self):
        from gremlin import bitfocus_banner as banner
        from PySide6.QtGui import QImage, QColor

        cells = {(0, 0): (72, 72), (0, 1): (72, 72)}
        image = QImage(str(banner.ARTWORK))
        with (tempfile.TemporaryDirectory() as folder,
              patch.object(banner.QtCore.QStandardPaths, "writableLocation", return_value=folder),
              patch.object(banner, "banner_tiles", wraps=banner.banner_tiles) as render):
            first = banner._cached_tiles(cells, image, {})
            self.assertEqual(first, banner._cached_tiles(dict(reversed(cells.items())), QImage(str(banner.ARTWORK)), {}))
            self.assertEqual(render.call_count, 1)
            gaps = {(0, 0): (20, 0)}
            self.assertNotEqual(first, banner._cached_tiles(cells, image, gaps))
            image.fill(QColor("red"))
            red = banner._cached_tiles(cells, image, gaps)
            self.assertEqual(render.call_count, 3)
            next(Path(folder).rglob("*.json")).write_bytes(b"truncated")
            self.assertEqual(red, banner._cached_tiles(cells, image, gaps))
            self.assertEqual(render.call_count, 4)
            banner._cached_tiles({(0, 0): (96, 96)}, image, {})
            self.assertEqual(render.call_count, 5)

    def test_banner_preloads_all_keys_and_only_posts_final_tiles(self):
        from gremlin import bitfocus_banner as banner
        from gremlin.bitfocus import layer
        from unittest.mock import MagicMock

        client = MagicMock()
        pages = []
        client.pages.side_effect = lambda: list(pages)
        def append(data):
            pages.append(data["page"])
            return len(pages), data["page"]["id"]
        client.append.side_effect = append
        client.call.return_value = "ok"
        cells = {(0, 0): (96, 96), (0, 1): (96, 96), (1, 2): (72, 72)}
        frames = {pos: (f"glow{pos}", f"final{pos}") for pos in cells}
        with (patch.object(banner, "_targets", return_value=[("deck", cells, {})]),
              patch.object(banner, "_cached_tiles", return_value=frames),
              patch.object(banner, "_post") as post, patch.object(banner.time, "sleep")):
            self.assertTrue(banner._play(client, None))
        controls = pages[0]["controls"]
        for (row, col), (glow, _) in frames.items():
            control = controls[str(row)][str(col)]
            self.assertEqual(layer(control, "image")["base64Image"]["value"], glow)
            self.assertTrue(control["options"]["canModifyStyleInApis"])
        for col, destination in (("0", 1), ("1", "back")):
            action = action_sets(controls["0"][col])["down"][0]
            self.assertEqual(action["options"]["page"]["value"], destination)
        self.assertEqual(post.call_args_list[0].args, (1, 0, 0, "press", {}))
        self.assertEqual(post.call_args_list[-1].args, (1, 0, 1, "press", {}))
        writes = [call.args for call in post.call_args_list if call.args[3] == "style"]
        self.assertEqual(len(writes), len(cells))
        self.assertEqual({(r, c): data["png64"] for _, r, c, _, data in writes},
                         {pos: pair[1] for pos, pair in frames.items()})

    def test_banner_cleanup_after_failed_frame(self):
        from gremlin import bitfocus_banner as banner
        from PySide6.QtGui import QImage
        from unittest.mock import MagicMock
        client = MagicMock()
        pages = [dict(id="original", name="Home")]
        client.pages.side_effect = lambda: list(pages)
        def append(data):
            pages.append(data["page"])
            return len(pages), data["page"]["id"]
        client.append.side_effect = append
        client.call.return_value = "ok"
        with (patch.object(banner, "_targets", return_value=[("group:deck", {(0, 0): (72, 72)}, {})]),
              patch.object(banner, "_post", side_effect=[None, OSError("disconnected"), None]) as post,
              patch.object(banner.time, "sleep")):
            with self.assertRaises(OSError):
                banner._play(client, QImage(str(banner.ARTWORK)))
            self.assertEqual(post.call_args.args, (2, 0, 1, "press", {}))
            client.call.assert_called_once_with("pages.remove", {"pageNumber": 2})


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

    def test_device_settings_aliases_persist_and_route_by_id(self):
        from gremlin.bitfocus import device_aliases, _device_labels, _named_surface, surfaces
        from PySide6 import QtCore
        from threading import Event
        from unittest.mock import Mock

        folder = self.enterContext(tempfile.TemporaryDirectory())
        path = str(Path(folder, "bitfocus.ini"))
        self.enterContext(patch("gremlin.bitfocus._alias_settings",
                                side_effect=lambda: QtCore.QSettings(path, QtCore.QSettings.Format.IniFormat)))
        manager = Bitfocus()
        self.page.number, self.page.identity = 1, "flight"
        manager.pages = [self.page]
        editor = Designer(manager)
        self.addCleanup(editor.deleteLater)
        dialog = editor.settings
        client = Mock(token="test")
        deck = dict(type="Elgato Stream Deck XL", groupId="group:deck", displayName="Captain", id="usb1", isConnected=True)
        live = dict(type="Loupedeck Live", groupId="group:live", displayName="Copilot", id="usb2", isConnected=True)
        client.collection.return_value = [deck, live, dict(live, id="gone", isConnected=False)]
        dialog.discover(client)
        dialog._populate({})
        self.assertEqual(dialog.table.rowCount(), 2)
        dialog.table.cellWidget(0, 3).setText(" SDXL ")
        field = dialog.table.cellWidget(1, 3)
        for duplicate in ("sdxl", "CAPTAIN"):
            field.setText(duplicate)
            with self.assertRaisesRegex(ValueError, "unique alias"):
                dialog._save()
            self.assertFalse(device_aliases())
        field.setText("LD")
        dialog._save()
        self.assertEqual(device_aliases()["usb1"][0], "SDXL")
        self.assertEqual(device_aliases()["usb2"][0], "LD")
        from gremlin.bitfocus import LoadPageDialog
        client.collection.return_value = [deck, deck, live]
        devices = dialog.discover(client)
        dialog._populate(device_aliases())
        self.assertEqual(dialog.table.rowCount(), 2)
        self.assertEqual(dialog.startup_group.currentText(), "SDXL")
        editor._populate_devices(devices, {})
        editor._select_device()
        self.assertEqual(editor.devices.currentText(), "SDXL")
        self.assertEqual([editor.devices.itemText(i) for i in range(editor.devices.count())
                          if editor.devices.itemData(i)[1]], ["SDXL", "LD"])
        self.assertTrue(editor.heading.text().startswith("SDXL "))
        browser = LoadPageDialog([], devices, editor.devices.currentData(), editor)
        self.assertEqual(browser.panel.currentText(), "SDXL")
        self.assertIn("/select/SDXL/GEX%20Cockpit", editor.osc_selection.text())
        client.collection.return_value = []
        editor._populate_devices(dialog.discover(client), {})
        editor._select_device()
        self.assertEqual(editor.devices.currentText(), "SDXL (offline)")
        self.assertEqual(editor.osc_selection.text(), "/gex/bitfocus/select/1")
        deck["displayName"] = "Pilot"
        client.collection.return_value = [deck]
        self.assertEqual(dialog.discover(client), [("group:deck", "Stream Deck XL", "SDXL")])
        dialog._populate(device_aliases())
        self.assertEqual(dialog.table.item(1, 0).text(), "Offline")
        self.assertEqual(dialog.table.cellWidget(1, 3).text(), "LD")
        with patch("gremlin.bitfocus.Companion") as api, patch.object(Bitfocus, "_press_navigation") as press:
            api.return_value.__enter__.return_value = client
            for name in ("sDxL", "Pilot"):
                result = Bitfocus._run_navigation(manager.pages, False, (name, self.page.name), None, Event())
                self.assertEqual(result, "group:deck")
            self.assertEqual(press.call_count, 2)
        client.token = ""
        client.call.return_value = [dict(type="init", info={"group:deck": dict(
            id="group:deck", displayName="Pilot", surfaces=[deck])})]
        records = surfaces(client, details=True)
        self.assertEqual(_named_surface(_device_labels(records, device_aliases()), "sdxl"), "group:deck")
        dialog.table.cellWidget(0, 3).clear()
        dialog._save()
        self.assertNotIn("usb1", device_aliases())
        self.assertEqual(dialog.discover(client)[0][2], "Pilot")
        with patch.object(dialog, "prepare"), patch.object(dialog, "exec", return_value=1), patch.object(editor, "discover_pages"):
            editor._device_settings()
        self.assertEqual(editor.devices.currentText(), "Pilot")
        self.assertTrue(editor.heading.text().startswith("Pilot "))
        self.assertEqual(device_aliases()["usb2"][0], "LD")

    def test_companion_credential_dialog(self):
        os.environ["GEX_COMPANION_TOKEN"] = "environment-token"
        manager = Bitfocus()
        manager.pages = [self.page]
        designer = Designer(manager)
        self.addCleanup(designer.deleteLater)
        editor = designer.settings
        self.assertEqual(editor.token.text(), "environment-token")
        self.assertFalse(editor.forget_token.isEnabled())
        editor.token.setText("  stored-token  ")
        self.write.assert_not_called()
        editor.save_token.click()
        self.assertEqual(self.write.call_args.args[0]["Persist"], win32cred.CRED_PERSIST_LOCAL_MACHINE)
        self.assertEqual(Companion().token, "stored-token")
        self.assertEqual(Companion("http://another-host:8010").token, "")
        editor.close()
        designer = Designer(manager)
        self.addCleanup(designer.deleteLater)
        editor = designer.settings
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
            with patch("gremlin.ui.ui_common.ConfirmBox", return_value=True):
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

    def test_clear_selected_control_preserves_neighbors_and_clipboard(self):
        manager = Bitfocus()
        page = Page("GEX Controls", "Stream Deck +")
        page.buttons["0,0"] = Button(label="Fuel", span=2)
        page.buttons["0,2"] = Button(label="Keep")
        manager.pages.append(page)
        editor = Designer(manager)
        self.addCleanup(editor.close)
        editor._pick("0,1")
        editor.copy_key.click()
        editor.clear_key.click()
        self.assertFalse(editor.clear_key.isEnabled())
        self.assertEqual(editor.draft.buttons, {"0,2": page.buttons["0,2"]})
        editor.paste_key.click()
        self.assertTrue(editor.clear_key.isEnabled())
        self.assertEqual(editor.draft.buttons, page.buttons)

    def test_drop_key_moves_swaps_and_copies_whole_controls(self):
        from copy import deepcopy

        manager = Bitfocus()
        page = Page("GEX Keys", "Stream Deck XL")
        page.buttons = {
            "0,0": Button(label="Wide", span=2, feedback="/fuel", state_images={"low": ""}),
            "1,2": Button(label="Dial", left="/turn"),
            "2,7": Button(label="Edge"),
        }
        manager.pages = [page]
        editor = Designer(manager)
        self.addCleanup(editor.close)
        editor._copy_key()
        editor._drop_key("0,1", "1,2", False)
        self.assertEqual(editor.draft.buttons["0,0"].left, "/turn")
        self.assertEqual(editor.draft.buttons["1,2"].span, 2)
        self.assertEqual(editor.key, "1,2")
        editor._drop_key("1,2", "1,3", False)
        self.assertNotIn("1,2", editor.draft.buttons)
        self.assertEqual(editor.key, "1,3")
        before = deepcopy(editor.draft)
        editor._drop_key("1,3", "2,7", False)
        self.assertEqual(editor.draft, before)
        editor._drop_key("1,3", "2,6", True)
        self.assertEqual(editor.draft, before)
        with patch.object(editor, "_confirm", side_effect=[False, True]):
            editor._drop_key("1,4", "0,0", True)
            self.assertEqual(editor.draft, before)
            editor._drop_key("1,4", "0,0", True)
        editor.draft.buttons["0,0"].state_images.clear()
        self.assertEqual(editor.draft.buttons["1,3"].state_images, {"low": ""})
        self.assertEqual(editor._copied_button, page.buttons["0,0"])
        self.assertEqual(editor.baseline, page)

    def test_grid_drag_uses_control_modifier_at_drop(self):
        from PySide6 import QtCore, QtGui, QtTest

        manager = Bitfocus()
        manager.pages = [self.page]
        editor = Designer(manager)
        self.addCleanup(editor.close)
        editor.show()
        self.app.processEvents()
        left = QtCore.Qt.MouseButton.LeftButton
        modifiers = QtCore.Qt.KeyboardModifier
        source = editor.keys["1,3"]

        class Drop(QtGui.QDropEvent):
            def source(self):
                return source

        def simulate_drop(drag, actions, default):
            drop = Drop(QtCore.QPointF(10, 10), actions, drag.mimeData(), left, modifier)
            editor.eventFilter(editor.keys[target], drop)
            return drop.dropAction()

        with patch.object(QtGui.QDrag, "exec", simulate_drop):
            for target, modifier in (("0,0", modifiers.ControlModifier), ("0,1", modifiers.NoModifier)):
                QtTest.QTest.mousePress(source, left)
                QtTest.QTest.mouseMove(source, QtCore.QPoint(2, 2))
                QtTest.QTest.mouseRelease(source, left)
                self.assertEqual(editor.key, target)
                self.assertEqual(editor.draft.buttons[target].command, "/gear")
                self.assertEqual("1,3" in editor.draft.buttons, modifier == modifiers.ControlModifier)

    def test_image_only_clipboard_preserves_key_settings_across_pages(self):
        from dataclasses import replace
        from PySide6 import QtGui

        temp = self.enterContext(tempfile.TemporaryDirectory())
        path = str(Path(temp) / "button.png")
        image = QtGui.QImage(32, 32, QtGui.QImage.Format.Format_RGB32)
        image.fill(QtGui.QColor("green"))
        self.assertTrue(image.save(path))
        manager = Bitfocus()
        source = Page("GEX Artwork", "Stream Deck XL")
        source.buttons["0,0"] = Button(image=path, command="/source")
        manager.pages = [source, self.page]
        editor = Designer(manager)
        self.addCleanup(editor.close)
        tools = editor.image_tools
        self.assertFalse(tools["active"][1].isEnabled())
        editor.copy_key.click()
        tools["image"][0].click()
        editor._load(1)
        editor._pick("1,3")
        original = self.page.buttons["1,3"]
        tools["active"][1].click()
        self.assertEqual(editor.draft.buttons["1,3"], replace(original, active=path))
        self.assertEqual(editor.fields["active"].text(), path)
        self.assertFalse(tools["state"][1].isEnabled())
        editor.sample.setEditText("Warning")
        tools["active"][0].click()
        tools["state"][1].click()
        self.assertEqual(editor.draft.buttons["1,3"], replace(original, active=path, state_images={"warning": path}))
        tools["state"][0].click()
        editor._pick("0,0")
        tools["image"][1].click()
        self.assertEqual(editor.draft.buttons["0,0"], Button(image=path))
        self.assertEqual(editor._copied_button, source.buttons["0,0"])

    def test_copy_key_across_pages_preserves_independent_span_and_rejects_overlap(self):
        manager = Bitfocus()
        first = Page("GEX First", "Stream Deck XL")
        first.buttons["0,0"] = Button(label="Fuel", span=2, feedback="/fuel", state_images={"low": ""})
        second = Page("GEX Second", "Stream Deck Mini")
        second.buttons["0,2"] = Button(label="Keep")
        manager.pages = [first, second]
        editor = Designer(manager)
        self.addCleanup(editor.close)
        self.assertFalse(editor.paste_key.isEnabled())
        editor._pick("0,1")
        editor.copy_key.click()
        editor.fields["label"].setText("Changed")
        editor._load(1)
        for key in ("0,1", "1,2"):
            editor._pick(key)
            editor.paste_key.click()
            self.assertEqual(editor.draft.buttons, second.buttons)
            self.assertIn("Cannot paste", editor.note.text())
        for key in ("0,0", "1,0"):
            editor._pick(key)
            editor.paste_key.click()
            self.assertEqual(editor.draft.buttons[key], first.buttons["0,0"])
            self.assertEqual(editor.fields["label"].text(), "Fuel")
        editor.draft.buttons["1,0"].state_images.clear()
        self.assertEqual(editor.draft.buttons["0,0"].state_images, {"low": ""})
        self.assertEqual(set(second.buttons), {"0,2"})

    def test_paste_over_native_key_requires_confirmation_and_replaces_actions(self):
        from gremlin.bitfocus import new_control

        controls = {"0": new_control(), "1": new_control()}
        for col, control in controls.items():
            action_sets(control)["down"] = [dict(connectionId="internal", definitionId="native_" + col)]
        source = dict(page=dict(name="Live", id="live", controls={"0": controls}), instances={})
        editor = Designer(Bitfocus())
        self.addCleanup(editor.close)
        with tempfile.TemporaryDirectory() as temp:
            editor._open_existing(1, source, "Stream Deck XL", "", Path(temp))
            editor._copy_key()
            editor._pick("0,1")
            with patch("gremlin.ui.ui_common.ConfirmBox", side_effect=[False, True]):
                editor._paste_key()
                self.assertEqual(editor.draft, editor.baseline)
                editor._paste_key()
            updated = editor.draft.build_update(source, editor.baseline, {})
            self.assertEqual(action_sets(updated["page"]["controls"]["0"]["1"]), action_sets(controls["0"]))
            self.assertEqual(action_sets(controls["1"])["down"][0]["definitionId"], "native_1")

    def test_selection_outline_follows_dial_and_multi_key_artwork(self):
        from gremlin.ui.ui_common import Color

        manager = Bitfocus()
        page = Page("GEX Controls", "Stream Deck +")
        page.buttons["0,0"] = Button(mode="Gauge", rows=2, span=2, feedback="/fuel")
        manager.pages.append(page)
        editor = Designer(manager)
        self.addCleanup(editor.close)
        editor.show()
        self.app.processEvents()
        frame = editor.selection_frame
        grid = frame.parentWidget()
        for key, first, last in (("2,3", "2,3", "2,3"), ("1,1", "0,0", "1,1")):
            editor.keys[key].click()
            editor.grid.activate()
            rect = editor.keys[first].geometry().united(editor.keys[last].geometry())
            self.assertEqual(frame.geometry(), rect)
            self.assertIs(grid.childAt(editor.keys[key].geometry().center()), editor.keys[key])
            image = grid.grab().toImage()
            scale = image.devicePixelRatio()
            pixel = image.pixelColor(round((rect.x() + 1) * scale), round(rect.center().y() * scale))
            self.assertEqual(pixel.name(), Color().greenColor().lower())

    def test_show_draft_and_layout_only_pages_does_not_connect(self):
        editor = Designer(Bitfocus())
        self.addCleanup(editor.close)
        with patch.object(editor, "_client") as client, patch.object(editor.manager, "show_page") as show:
            editor._show()
            self.assertIn("Publish", editor.note.text())
            editor._edit(Page("HOME_SD", "Stream Deck XL", "", number=2, identity="home"), -1)
            editor._show()
            self.assertIn("no device", editor.note.text())
            client.assert_not_called()
            show.assert_not_called()

    def test_show_live_page_checks_surface_and_slot_before_switching(self):
        client = Companion()
        page = Page("HOME_SD", "Stream Deck XL", "group:deck", number=2, identity="home")
        with (
            patch("gremlin.bitfocus.surfaces", return_value=[("group:deck", page.panel, "Deck")]) as devices,
            patch.object(client, "call", return_value={"config": {"tcp_enabled": False}}) as call,
            patch.object(client, "pages", return_value=[{}, {"id": "moved", "name": page.name}]) as pages,
            patch("gremlin.bitfocus.socket.create_connection") as connect,
        ):
            self.assertIn("TCP control", client.show_live_page(page))
            call.return_value["config"].update(tcp_enabled=True, tcp_listen_port=16759)
            with self.assertRaisesRegex(ValueError, "changed in Companion"):
                client.show_live_page(page)
            connect.assert_not_called()
            pages.return_value[1]["id"] = "home"
            connection = connect.return_value.__enter__.return_value
            stream = connection.makefile.return_value.__enter__.return_value
            stream.readline.return_value = b"+OK If group:deck is connected\n"
            self.assertIsNone(client.show_live_page(page))
            connect.assert_called_once_with(("127.0.0.1", 16759), timeout=3)
            connection.sendall.assert_called_once_with(b"surface group:deck page-set 2\n")
            devices.return_value = []
            self.assertIn("offline", client.show_live_page(page))
            connect.assert_called_once()

    def test_device_save_publishes_once_then_updates_the_same_slot(self):
        from unittest.mock import MagicMock
        from PySide6 import QtCore, QtTest

        manager = Bitfocus()
        editor = Designer(manager)
        self.addCleanup(editor.close)
        editor.show()
        self.app.processEvents()
        client = MagicMock()
        client.__enter__.return_value = client
        client.connections.return_value = {}
        client.append.return_value = (1, "published")
        client.update_page.side_effect = lambda n, source, data, folder: (data, folder / "backup")
        self.enterContext(patch.object(editor, "_client", return_value=client))
        self.enterContext(patch.object(editor, "_confirm", return_value=True))
        warning = self.enterContext(patch("gremlin.ui.ui_common.MessageBoxWarning"))
        editor.fields["label"].setText("First")
        self.assertEqual(editor.save_device.text(), "Publish to device")
        editor.save_device.click()
        client.append.assert_called_once()
        source = client.append.call_args.args[0]
        source["page"]["id"] = "published"
        client.export.return_value = source
        self.assertEqual(editor.save_device.text(), "Save to device")
        field = editor.fields["label"]
        field.setText("Second")
        field.setFocus()
        QtTest.QTest.keyClick(field, QtCore.Qt.Key.Key_S, QtCore.Qt.KeyboardModifier.ControlModifier)
        self.app.processEvents()
        warning.assert_not_called()
        client.update_page.assert_called_once()
        number, original, update, _ = client.update_page.call_args.args
        self.assertEqual(number, 1)
        self.assertEqual(update["page"]["id"], "published")
        self.assertNotEqual(update["page"]["controls"], original["page"]["controls"])
        self.assertEqual(manager.pages[0].buttons["0,0"].label, "Second")
        field.setText("Third")
        editor.save_device.click()
        self.assertIs(client.update_page.call_args.args[1], update)
        self.assertEqual(client.update_page.call_count, 2)
        self.assertEqual(len(manager.pages), 1)
        client.append.assert_called_once()
        editor.save_device.click()
        self.assertEqual(client.update_page.call_count, 2)
        warning.assert_not_called()

    def test_device_save_rejects_replaced_profile_page_without_losing_edits(self):
        from unittest.mock import MagicMock

        manager = Bitfocus()
        self.page.number, self.page.identity = 1, "expected"
        manager.pages = [self.page]
        editor = Designer(manager)
        self.addCleanup(editor.close)
        client = MagicMock()
        client.__enter__.return_value = client
        client.export.return_value = {"page": {"id": "other", "name": self.page.name}}
        editor.fields["label"].setText("Keep this change")
        with patch.object(editor, "_client", return_value=client), patch.object(editor, "_confirm", return_value=True):
            with self.assertRaisesRegex(ValueError, "moved"):
                editor._save_to_device()
        client.update_page.assert_not_called()
        client.append.assert_not_called()
        self.assertTrue(editor.save_device.isEnabled())
        self.assertEqual(editor.draft.buttons["0,0"].label, "Keep this change")
        self.assertNotIn("0,0", manager.pages[0].buttons)

    def test_edit_existing_companion_page_keeps_native_actions_and_other_keys(self):
        from gremlin.bitfocus import new_control, layer, option
        from unittest.mock import MagicMock

        manager = Bitfocus()
        editor = Designer(manager)
        self.addCleanup(editor.close)
        button = new_control()
        layer(button, "text")["text"] = option("Before")
        action_sets(button)["down"] = [dict(connectionId="internal", definitionId="set_page",
                                            options=dict(surfaceId=option("group:deck"), page=option(3)))]
        source = dict(version=12, oldPageNumber=2, instances={}, imageLibrary=[],
                      page=dict(name="HOME_SD", id="home", controls={"0": {"0": button, "1": new_control()}},
                                pageVariables=[{"name": "status"}]))
        client = MagicMock()
        client.__enter__.return_value = client
        client.connections.return_value = {}
        with tempfile.TemporaryDirectory() as temp:
            editor._open_existing(2, source, "Stream Deck XL", "group:deck", Path(temp))
            self.assertEqual(editor.fields["destination"].value(), 3)
            editor.fields["label"].setText("After")
            client.update_page.side_effect = lambda n, current, data, path: (data, path / "backup")
            with patch.object(editor, "_client", return_value=client), patch("gremlin.ui.ui_common.ConfirmBox") as confirm:
                client.show_live_page.return_value = None
                editor._show()
                client.show_live_page.assert_called_once_with(editor.baseline)
                self.assertEqual(manager.pages, [])
                client.update_page.assert_not_called()
                confirm.return_value = False
                editor._update_existing()
                client.update_page.assert_not_called()
                confirm.return_value = True
                editor._update_existing()
            number, original, data, _ = client.update_page.call_args.args
            self.assertEqual((number, data["page"]["name"]), (2, "HOME_SD"))
            self.assertEqual(data["page"]["pageVariables"], original["page"]["pageVariables"])
            keys = data["page"]["controls"]["0"]
            self.assertEqual(keys["1"], original["page"]["controls"]["0"]["1"])
            self.assertEqual(keys["0"]["steps"], button["steps"])
            self.assertEqual(layer(keys["0"], "text")["text"], option("After"))
            self.assertEqual(layer(button, "text")["text"], option("Before"))
            client.append.assert_not_called()
            self.assertFalse(manager.pages)

    def test_existing_page_conflict_and_backup(self):
        import gzip
        import json
        from gremlin.bitfocus import _write_v18, _read_v18
        from copy import deepcopy

        client = Companion()
        native = _write_v18(self.page.build(self.connections))
        source = _read_v18(deepcopy(native))
        edited = deepcopy(source)
        edited["page"]["name"] = "New name"
        with tempfile.TemporaryDirectory() as temp, patch.object(client, "export") as export, patch.object(client, "_import_page") as send:
            export.return_value = native
            with self.assertRaisesRegex(ValueError, "changed"):
                client.update_page(1, edited, source, Path(temp))
            send.assert_not_called()
            export.side_effect = [native, edited]
            saved, backup = client.update_page(1, source, edited, Path(temp))
            self.assertEqual(json.loads(gzip.decompress(backup.read_bytes())), native)
            send.assert_called_once_with(edited, 1, source["page"])
            self.assertEqual(saved, edited)

    def test_companion_update_targets_the_existing_slot_and_rechecks_order(self):
        client = Companion()
        source = self.page.build(self.connections)
        source["oldPageNumber"] = 2
        pages = [{"id": "home"}, {"id": source["page"]["id"]}]
        with (patch.object(client, "uses_modern_export", return_value=True),
              patch.object(client, "connections", return_value=self.connections),
              patch.object(client, "pages", return_value=pages),
              patch.object(client, "call") as call):
            call.side_effect = ["upload", None, (None, {"connections": self.connections}), None]
            client._import_page(source, 2, source["page"])
            self.assertEqual(call.call_args.args, ("importExport.importSinglePage",
                             {"targetPage": 2, "sourcePage": 2, "connectionIdRemapping": {"osc": "osc"}}))
            pages.reverse()
            call.reset_mock()
            call.side_effect = ["upload", None, (None, {"connections": self.connections})]
            with self.assertRaisesRegex(ValueError, "order changed"):
                client._import_page(source, 2, source["page"])
            self.assertFalse(any(args.args[0] == "importExport.importSinglePage" for args in call.call_args_list))

    def test_discovered_surface_grid_reopens_offline(self):
        from gremlin.bitfocus import _surface_model
        model = _surface_model(dict(type="Other deck", size=dict(rows=5, columns=10)))
        page = Page("GEX Custom", model)
        page.buttons["4,9"] = Button(label="Last")
        self.assertEqual(page.build({})["page"]["gridSize"]["maxColumn"], 9)
        editor = Designer(Bitfocus())
        self.addCleanup(editor.close)
        editor._edit(page, -1)
        self.assertEqual(len(editor.keys), 50)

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
