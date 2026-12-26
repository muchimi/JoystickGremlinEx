"""Hardware-free checks for the staged merge and its Qt selections."""
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import patch

from lxml import etree

from gremlin.profile_merge import ProfileMerge

EMPTY = b'<profile version="19" start_mode="Default"><modes><mode name="Default"/></modes><devices/><plugins/></profile>'


def profile(xml=EMPTY):
    return NS(to_xml=lambda: xml, _readConfig=lambda **kwargs: {"other": 1})


def device(key, name, kind="Joystick"):
    return NS(device_guid=key, name=name, connected=True, disabled=False, device_type=NS(name=kind),
              is_virtual=kind != "Joystick", button_count=4, hat_count=1, axis_index_list=lambda: [1, 3],
              virtual_id=7, data={})


def source(action, kind="joystick", port="button", number=1):
    return etree.XML(f"""<profile version="19"><modes><mode name="Flight" inherit="Base"/><mode name="Base"/></modes>
      <devices><device name="Stick" device-guid="old" type="{kind}"><mode name="Flight">
      <{port} id="{number}"><container container_id="original"><action-set>{action}</action-set></container></{port}>
      </mode></device></devices></profile>""")


class MergeTests(unittest.TestCase):
    def test_conflict_after_mode_and_device_mapping(self):
        old = source("<before/>")
        old.find("devices/device").set("device-guid", "new")
        job = ProfileMerge(profile(etree.tostring(old)), source("<after/>"), inventory=[device("new", "Stick")])
        for policy, actions in (("skip", ["before"]), ("replace", ["after"]), ("append", ["before", "after"])):
            result = job.preview({"inputs": {0}}, policy=policy)
            self.assertEqual(result.counts["Conflicts"], 1)
            self.assertEqual([n.tag for n in result.root.findall(".//action-set/*")], actions)
        self.assertEqual(job.source.find(".//container").get("container_id"), "original")

    def test_modes_and_references(self):
        xml = source('<switch-mode name="Base"/><condition condition-type="mode" mode="Base"/>'
                     '<temporary-mode-switch name="Flight" return-mode-enabled="True" return-mode="Base"/>'
                     '<cycle-modes><mode name="Base"/></cycle-modes>')
        job = ProfileMerge(profile(), xml, inventory=[device("old", "Stick")])
        result = job.preview({"inputs": {0}}, choices={"mode/Base": "Default"})
        self.assertEqual(result.root.find("modes/mode[@name='Flight']").get("inherit"), "Default")
        self.assertEqual(result.root.find(".//switch-mode").get("name"), "Default")
        self.assertEqual(result.root.find(".//condition").get("mode"), "Default")
        self.assertEqual(result.root.find(".//temporary-mode-switch").get("return-mode"), "Default")
        self.assertEqual(result.root.find(".//cycle-modes/mode").get("name"), "Default")
        self.assertEqual(result.root.get("start_mode"), "Default")
        self.assertIsNone(job.preview({"inputs": {0}}, choices={"mode/Base": ""}).root.find(".//container"))

    def test_ports_conditions_and_bridge(self):
        xml = source('<condition condition-type="joystick" device-guid="old" input="axis" id="9"/>'
                     '<remap vjoy="1" button="8"/>', port="axis", number=9)
        job = ProfileMerge(profile(), xml, inventory=[device("new", "Stick"), device("out", "gex-1", "Maestro")])
        result = job.preview({"inputs": {0}})
        self.assertIsNone(result.root.find(".//container"))
        choices = {"device/old": "new", "input/old/new/axis/9": "3", "output/output-device/vJoy/1/out/button/8": "2"}
        result = job.preview({"inputs": {0}}, choices=choices)
        self.assertEqual(result.root.find(".//axis").get("id"), "3")
        self.assertEqual(result.root.find(".//condition").get("device-guid"), "new")
        self.assertEqual(result.root.find(".//condition").get("id"), "3")
        out = result.root.find(".//vjoyremap")
        self.assertEqual((out.get("device-type"), out.get("virtual-id"), out.get("button")), ("Maestro", "7", "2"))

    def test_plugin_and_speech(self):
        xml = etree.XML('<profile><plugins><plugin file-name="star.py"><instance name="one"><PLUGIN name="Star Citizen">'
                        '<container><play-sound mode="pytts" pytts_speed="130"/></container></PLUGIN></instance></plugin>'
                        '<plugin file-name="excluded.py"/></plugins></profile>')
        result = ProfileMerge(profile(), xml, inventory=[]).preview({"plugins": {0}}, speech=True)
        self.assertEqual(len(result.root.findall("plugins/plugin")), 1)
        self.assertEqual(result.root.find(".//play-sound").get("etts_speed"), "30")
        self.assertTrue({"overlay_enabled", "osc_enabled", "overlay_web_services_enabled"} <= result.services)

    def test_invalid_condition_never_becomes_unconditional(self):
        xml = source('<condition condition-type="state" key="missing"/>', "osc")
        result = ProfileMerge(profile(), xml, inventory=[]).preview({"inputs": {0}})
        self.assertIsNone(result.root.find(".//container"))
        self.assertFalse(result.services)

    def test_empty_modes_and_existing_hierarchy(self):
        xml = source("<dummy/>")
        job = ProfileMerge(profile(), xml, inventory=[])
        result = job.preview({"modes": {0}})
        self.assertEqual(result.counts["Modes"], 2)
        self.assertEqual(result.root.find("modes/mode[@name='Flight']").get("inherit"), "Base")
        self.assertIsNone(result.root.find(".//container"))
        mapped = job.preview({"modes": {0}}, choices={"mode/Flight": "Default"})
        self.assertEqual(mapped.counts["Modes"], 0)
        self.assertIsNone(mapped.root.find("modes/mode").get("inherit"))

    def test_collapsed_modes_prompt_for_conflicting_input(self):
        xml = source("<first/>")
        mode = etree.SubElement(xml.find("devices/device"), "mode", name="Base")
        mode.append(etree.XML('<button id="1"><container><action-set><second/></action-set></container></button>'))
        job = ProfileMerge(profile(), xml, inventory=[device("old", "Stick")])
        result = job.preview({"inputs": {0, 1}}, choices={"mode/Flight": "Default", "mode/Base": "Default"}, policy="append")
        self.assertEqual(result.counts["Conflicts"], 1)
        self.assertEqual(len(result.root.findall("devices/device/mode/button/container")), 2)

    def test_missing_output_preserves_sibling_action(self):
        xml = source('<vjoyremap vjoy="1" button="3"/><other/>')
        result = ProfileMerge(profile(), xml, inventory=[device("old", "Stick")]).preview({"inputs": {0}})
        self.assertIsNone(result.root.find(".//vjoyremap"))
        self.assertIsNotNone(result.root.find(".//other"))

    def test_bitfocus_selection_and_availability(self):
        xml = etree.XML(EMPTY)
        etree.SubElement(xml, "bitfocus").text = json.dumps([
            {"name": name, "panel": "Stream Deck", "buttons": {}} for name in ("One", "Two")
        ])
        job = ProfileMerge(profile(), xml, inventory=[])
        with patch("gremlin.bitfocus.manager_available", return_value=True):
            result = job.preview({"panels": {1}})
            self.assertEqual([p["name"] for p in json.loads(result.root.findtext("bitfocus"))], ["Two"])
        with patch("gremlin.bitfocus.manager_available", return_value=False):
            self.assertIsNone(job.preview({"panels": {0}}).root.find("bitfocus"))

    def test_legacy_star_citizen_source_is_read_only(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "source.xml"
            original = b'<profile version="18"><devices><device type="star-citizen"/></devices></profile>'
            path.write_bytes(original)
            job = ProfileMerge(profile(), path, inventory=[])
            result = job.preview({"plugins": {0}})
            self.assertIn("osc_enabled", result.services)
            self.assertEqual(path.read_bytes(), original)
            self.assertEqual(list(path.parent.iterdir()), [path])

    def test_singleton_skip_replace_upgrade_and_duplicate_source(self):
        def plugin(instance, value):
            return f"""<plugin file-name="plugins/starcitizen/StarCitizen.py"><instance name="{instance}">
              <PLUGIN name="Star Citizen" id="{value}" local="{value}">
              <triggers><trigger name="{value}" type="key"/></triggers>
              <inputs><mode name="Default"><button name="Jump"><container><action-set>
              <{value}/></action-set></container></button></mode></inputs></PLUGIN></instance></plugin>"""

        target = etree.XML(EMPTY)
        target.find("plugins").append(etree.XML(plugin("A", "original")))
        original_id = "83a59fdb31f54299af09e1eca76f54a5"
        target.find(".//PLUGIN").set("id", original_id)
        xml = etree.XML(EMPTY)
        xml.find("plugins").append(etree.XML(plugin("B", "imported")))
        xml.find("plugins").append(etree.XML(plugin("C", "extra")))
        job = ProfileMerge(profile(etree.tostring(target)), xml, inventory=[])
        for option in ("skip", "upgrade", "replace"):
            result = job.preview({"plugins": {0, 1}}, choices={"singleton/star citizen": option}, policy="append")
            module, = result.root.findall("plugins/plugin/instance/PLUGIN")
            self.assertEqual(module.get("id"), original_id)
            self.assertEqual(module.get("local"), "imported" if option == "replace" else "original")
            self.assertEqual(len(module.findall("triggers/trigger")), 2 if option == "upgrade" else 1)
            self.assertEqual(len(module.findall(".//container")), 2 if option == "upgrade" else 1)
            self.assertIsNone(module.find(".//extra"))

    def test_invalid_plugin_id_is_repaired_in_copy_only(self):
        from uuid import UUID

        xml = etree.XML(EMPTY)
        xml.find("plugins").append(etree.XML(
            '<plugin file-name="star.py"><instance name="Default"><PLUGIN name="Star Citizen" id="legacy"/></instance></plugin>'
        ))
        result = ProfileMerge(profile(), xml, inventory=[]).preview({"plugins": {0}})
        self.assertEqual(xml.find(".//PLUGIN").get("id"), "legacy")
        self.assertEqual(UUID(result.root.find(".//PLUGIN").get("id")).version, 4)

    def test_live_multi_instance_plugin_can_add_instance(self):
        target = etree.XML(EMPTY)
        xml = etree.XML(EMPTY)
        for root, name in ((target, "A"), (xml, "B")):
            root.find("plugins").append(etree.XML(f'<plugin file-name="a.py"><instance name="{name}"><PLUGIN name="Test"/></instance></plugin>'))
        current = profile(etree.tostring(target))
        current.plugins = [NS(file_name="a.py", instances=[NS(plugin_module=NS(singleton=False))])]
        result = ProfileMerge(current, xml, inventory=[]).preview({"plugins": {0}})
        self.assertEqual(len(result.root.findall("plugins/plugin/instance")), 2)

    def test_missing_bridge_target_requires_explicit_creation(self):
        xml = source('<vjoyremap vjoy="5" button="3"/>')
        key = "output-device/vJoy/5"
        for enabled in (False, True):
            job = ProfileMerge(profile(), xml, inventory=[device("old", "Stick")], bridge_enabled=enabled)
            result = job.preview({"inputs": {0}}, choices={key: "create"})
            self.assertEqual(result.create, {key: "gex-5"} if enabled else {})
            self.assertIsNone(result.root.find(".//vjoyremap"))
        job.local["new"] = device("new", "gex-5", "Maestro")
        result = job.preview({"inputs": {0}}, choices={key: "new"})
        self.assertEqual(result.root.find(".//vjoyremap").get("virtual-id"), "7")

    def test_web_page_and_save(self):
        from gremlin.ui.obs_overlay.model import OverlayScene, default_page

        scene = OverlayScene(bind_events=False)
        web = default_page("Web")
        web["canvas"]["background_mode"] = "web"
        layout = {"pages": [default_page("Ignored"), web]}
        job = ProfileMerge(profile(), etree.XML(EMPTY), inventory=[], layout=layout)
        with patch("gremlin.ui.obs_overlay.current_scene", return_value=scene):
            result = job.preview({"pages": {1}})
        self.assertEqual(len(scene.pages), 1)
        self.assertEqual(result.counts["Web panels"], 1)
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "copy.xml"
            result.save_copy(path)
            data = json.loads(path.with_suffix(".json").read_bytes())
            self.assertEqual(data["other"], 1)
            self.assertEqual([p["name"] for p in data["obs_overlay"]["pages"]], ["Overlay", "Web"])
            with self.assertRaises(ValueError):
                result.save_copy(path)


class DialogRoundTrip(unittest.TestCase):
    def test_device_tree_overrides_blue_system_highlight(self):
        from PySide6 import QtGui, QtWidgets
        from gremlin.ui.profile_merge import MergeTree, ui

        app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        parent = QtWidgets.QWidget()
        self.addCleanup(parent.deleteLater)
        palette = parent.palette()
        roles = QtGui.QPalette.ColorRole
        for role in (roles.Highlight, roles.Accent):
            palette.setColor(role, QtGui.QColor("#0078d4"))
        parent.setPalette(palette)
        tree = MergeTree(parent)
        tree.setHeaderLabels(["Source", "Mode"])
        device = QtWidgets.QTreeWidgetItem(tree, ["Stick"])
        tree.setCurrentItem(device)
        parent.show()
        app.processEvents()
        expected = QtGui.QColor(ui.Color().selectColor())
        for group in (QtGui.QPalette.ColorGroup.Active, QtGui.QPalette.ColorGroup.Inactive):
            for role in (roles.Highlight, roles.Accent):
                self.assertEqual(tree.viewport().palette().color(group, role), expected)
        rect = tree.visualItemRect(device)
        image = tree.viewport().grab().toImage()
        scale = image.devicePixelRatio()
        self.assertEqual(image.pixelColor(int((rect.right() - 12) * scale), int(rect.center().y() * scale)), expected)

    def test_save_and_reload_mode_tree(self):
        from PySide6 import QtWidgets
        from gremlin import base_profile, joystick_handling, shared_state
        from gremlin.ui import mode_device, profile_merge
        from gremlin.ui.obs_overlay.model import OverlayScene
        from unittest.mock import Mock

        app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        with (
            tempfile.TemporaryDirectory() as folder,
            patch.object(base_profile.Profile, "initialize_regular_devices"),
            patch.object(mode_device, "ensureMasterInputItems"),
            patch.object(mode_device, "ensureModeInputItems"),
            patch.object(joystick_handling, "_joystick_initialized", True),
            patch.object(shared_state, "current_profile", None),
            patch.object(shared_state, "data_path", folder),
            patch("gremlin.ui.obs_overlay.current_scene", return_value=OverlayScene(bind_events=False)),
            patch.object(profile_merge.Choices, "exec", return_value=True),
            patch.object(profile_merge.Review, "exec", return_value=True),
            patch.object(profile_merge.QtCore, "QSettings", return_value=Mock(value=Mock(return_value="{}"))),
        ):
            current = base_profile.Profile()
            shared_state.current_profile = current
            job = current.merge_profile(source("<dummy/>"), inventory=[])
            dialog = profile_merge.MergeDialog(job, "source.xml")
            dialog.branches["inputs"].setCheckState(0, profile_merge.UNCHECKED)
            dialog.leaves["modes", 0].setCheckState(0, profile_merge.CHECKED)
            path = Path(folder) / "merged.xml"
            with (
                patch.object(QtWidgets.QFileDialog, "getSaveFileName", return_value=(str(path), "")),
                patch.object(shared_state, "__getattr__", wraps=shared_state.__getattr__) as lookup,
            ):
                dialog._review()
                self.assertNotIn(("__path__",), [call.args for call in lookup.call_args_list])
            self.assertEqual(dialog.destination, str(path))
            self.assertNotIn("Flight", current.get_modes())
            loaded = base_profile.Profile()
            shared_state.current_profile = loaded
            loaded.from_xml(str(path))
            saved = etree.fromstring(loaded.to_xml())
            self.assertEqual(saved.find("modes/mode[@name='Flight']").get("inherit"), "Base")
            self.assertIsNone(saved.find(".//dummy"))
            dialog.deleteLater()
            app.processEvents()


if __name__ == "__main__":
    unittest.main()

