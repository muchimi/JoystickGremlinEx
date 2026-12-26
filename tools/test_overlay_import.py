import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

import win32con
import win32file
from PySide6 import QtWidgets

from gremlin.base_profile import Profile
from gremlin.ui.obs_overlay.model import OverlayScene
from gremlin.ui.obs_overlay.overlay_package import PackageImport, review_import


def linked_layout():
    return {
        "active_page_id": "source",
        "groups": {"controls": {"name": "Controls"}},
        "variables": [{"id": "variable", "name": "status", "value": "imported"}],
        "pages": [
            {"id": "destination", "name": "Destination", "canvas": {"background_mode": "websocket"}},
            {
                "id": "source",
                "name": "Source",
                "canvas": {"background_mode": "websocket"},
                "widgets": [{
                    "id": "button",
                    "type": "button",
                    "group": "controls",
                    "style": {"web_target_page_id": "destination"},
                    "visibility": {"conditions": [{"kind": "variable", "variable_id": "variable"}]},
                    "mapping_xml": (
                        '<overlay widget-id="button" guid="saved-input"><map_to_overlay target-kind="page">'
                        '<target id="destination"/>'
                        '</map_to_overlay></overlay>'
                    ),
                }],
            },
        ],
    }


class OverlayImportTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

    def test_profile_images_resolved_before_first_scene_change(self):
        with TemporaryDirectory() as folder:
            root = Path(folder).resolve()
            image = root / "overlay_images" / "shield.svg"
            image.parent.mkdir()
            image.write_text('<svg xmlns="http://www.w3.org/2000/svg" width="16" height="16"/>')
            relative = "./overlay_images/shield.svg"
            widget = {"type": "gps_button", "style": {"image_path": relative}}
            page = {"widgets": [widget]}
            for layout in ({"pages": [page]}, page):
                with self.subTest(legacy="pages" not in layout):
                    profile = SimpleNamespace(profile_file=str(root / "flight.xml"), overlay_layout_at_load=layout)
                    scene = OverlayScene(bind_events=False)
                    seen = []
                    scene.changed.connect(lambda: seen.append(scene.pages[0]["widgets"][0]["style"]["image_path"]))
                    self.assertTrue(scene.load_for_profile(profile))
                    self.assertTrue(seen)
                    self.assertEqual(Path(seen[0]), image)
                    self.assertEqual(widget["style"]["image_path"], relative)

    def test_demo_package_includes_all_profile_pages_and_artwork(self):
        from gremlin.ui.obs_overlay.overlay_package import read_package

        examples = Path(__file__).resolve().parents[1] / "examples"
        original = json.loads((examples / "Overlay Demo Profile/Overlay Demo.json").read_bytes())["obs_overlay"]
        layout, media = read_package(examples / "Overlay Demo.gexoverlay")
        self.assertTrue(media)
        for actual, expected in zip(layout["pages"], original["pages"], strict=True):
            self.assertEqual(actual["id"], expected["id"])
            self.assertEqual([w["id"] for w in actual["widgets"]], [w["id"] for w in expected["widgets"]])

    def test_package_adds_pages_and_remaps_reimported_references(self):
        scene = OverlayScene()
        scene.from_dict(linked_layout())
        original = scene.active_page()
        scene.variables[0].update(id="existing-variable", value="live")
        scene.show_control_panel_on_profile_start = True

        PackageImport(linked_layout(), {}).install(scene, {}, [])

        self.assertEqual([page["name"] for page in scene.pages], [
            "Destination", "Source", "Destination 2", "Source 2",
        ])
        self.assertIs(original, scene.page_by_id("source"))
        self.assertTrue(scene.show_control_panel_on_profile_start)
        self.assertEqual(scene.variables[0]["value"], "live")
        destination, source = scene.pages[-2:]
        self.assertIs(source, scene.active_page())
        self.assertNotEqual(source["id"], original["id"])
        button = source["widgets"][0]
        self.assertNotEqual(button["id"], original["widgets"][0]["id"])
        self.assertNotEqual(button["group"], original["widgets"][0]["group"])
        self.assertEqual(scene.group_display_name(button["group"]), "Controls")
        self.assertEqual(button["style"]["web_target_page_id"], destination["id"])
        self.assertIn(f'<target id="{destination["id"]}"/>', button["mapping_xml"])
        self.assertIn(f'widget-id="{button["id"]}"', button["mapping_xml"])
        self.assertNotIn("saved-input", button["mapping_xml"])
        self.assertEqual(button["visibility"]["conditions"][0]["variable_id"], "existing-variable")

    def test_package_replaces_pages_when_requested(self):
        scene = OverlayScene()
        PackageImport(linked_layout(), {}).install(scene, {}, [], replace=True)
        self.assertEqual([page["id"] for page in scene.pages], ["destination", "source"])

    def test_json_import_adds_legacy_page_or_replaces(self):
        scene = OverlayScene()
        original_id = scene.active_page_id
        with TemporaryDirectory() as directory:
            path = Path(directory) / "legacy.overlay.json"
            path.write_text(json.dumps({"canvas": {"width": 360}, "widgets": []}), encoding="utf-8")
            self.assertTrue(scene.load(path, replace=False))
            self.assertEqual(len(scene.pages), 2)
            self.assertIsNotNone(scene.page_by_id(original_id))
            self.assertEqual(scene.canvas["width"], 360)
            self.assertTrue(scene.load(path, replace=True))
            self.assertEqual(len(scene.pages), 1)
            self.assertIsNone(scene.page_by_id(original_id))

    def test_profile_artwork_is_relative_on_disk_and_resolves_after_moving(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            original = root / "original"
            original.mkdir()
            artwork = original / "cover.svg"
            artwork.write_text('<svg xmlns="http://www.w3.org/2000/svg" width="10" height="10"/>', encoding="utf-8")
            profile = SimpleNamespace(profile_file=str(original / "Demo.xml"), _readConfig=lambda **_: {})
            scene = OverlayScene()
            gauge = scene.add_widget("custom_gauge")
            gauge["style"]["gauge"]["cover_image"] = artwork.as_posix()
            gauge["style"]["gauge"]["needles"][0].update(shape="Artwork", image_path=artwork.as_posix())
            self.assertTrue(scene.save_to_profile(profile))
            saved = json.loads((original / "Demo.json").read_text(encoding="utf-8"))
            stored = saved["obs_overlay"]["pages"][0]["widgets"][0]["style"]["gauge"]
            self.assertEqual(stored["cover_image"], "./cover.svg")
            self.assertEqual(stored["needles"][0]["image_path"], "./cover.svg")
            self.assertEqual(gauge["style"]["gauge"]["cover_image"], artwork.as_posix())

            moved = original.rename(root / "moved")
            profile.profile_file = str(moved / "Demo.xml")
            restored = OverlayScene()
            self.assertTrue(restored.load_for_profile(profile))
            restored_gauge = restored.widgets[0]["style"]["gauge"]
            self.assertEqual(restored_gauge["cover_image"], (moved / "cover.svg").as_posix())
            self.assertEqual(restored_gauge["needles"][0]["image_path"], (moved / "cover.svg").as_posix())

    def test_locked_profile_sidecar_preserves_disk_and_reports_failed_overlay_save(self):
        with TemporaryDirectory() as directory:
            xml_path = Path(directory) / "Overlay Demo.xml"
            sidecar = xml_path.with_suffix(".json")
            config = {"streamdeck_pages": {"demo": ["Navigation"]}}
            original = json.dumps(config)
            sidecar.write_text(original, encoding="utf-8")
            profile = Profile.__new__(Profile)
            profile._configuration_data = None
            profile.setProfileFile(str(xml_path))
            scene = OverlayScene()
            scene.add_widget("sys_stats")
            scene._dirty = True

            handle = win32file.CreateFile(
                str(sidecar), win32con.GENERIC_READ, win32con.FILE_SHARE_READ,
                None, win32con.OPEN_EXISTING, win32con.FILE_ATTRIBUTE_NORMAL, None,
            )
            try:
                with self.assertLogs("system", level="WARNING") as logs:
                    self.assertFalse(scene.save_to_profile(profile))
                self.assertIn("overlay demo.json", logs.output[0].casefold())
                self.assertEqual(sidecar.read_text(encoding="utf-8"), original)
                self.assertTrue(scene._dirty)
                self.assertEqual(profile._readConfig(), config)
            finally:
                win32file.CloseHandle(handle)

            self.assertTrue(scene.save_to_profile(profile))
            saved = json.loads(sidecar.read_bytes())
            self.assertEqual(saved["streamdeck_pages"], config["streamdeck_pages"])
            self.assertIn("obs_overlay", saved)
            self.assertFalse(scene._dirty)

    def test_import_review_requires_opt_in_to_replace(self):
        for plan in (None, PackageImport(linked_layout(), {})):
            for replace in (False, True):
                with self.subTest(package=plan is not None, replace=replace):
                    def accept(dialog):
                        checkbox = dialog.findChild(QtWidgets.QCheckBox)
                        self.assertEqual(checkbox.text(), "Replace existing pages")
                        self.assertFalse(checkbox.isChecked())
                        checkbox.setChecked(replace)
                        return QtWidgets.QDialog.DialogCode.Accepted

                    with patch.object(QtWidgets.QDialog, "exec", accept):
                        self.assertEqual(review_import(None, plan), ({}, [], replace))
