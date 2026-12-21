"""Exercise the custom button editor, runtime gestures, and portable artwork."""

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch
from xml.etree import ElementTree

from PySide6 import QtCore, QtGui, QtTest, QtWidgets

from gremlin.ui.obs_overlay import bindings
from gremlin.ui.obs_overlay.button_designer import ButtonDesigner
from gremlin.ui.obs_overlay.custom_button import DEMO_BUTTONS, eject_button_design, normalize_custom_button
from gremlin.ui.obs_overlay.model import OverlayScene, new_widget
from gremlin.ui.obs_overlay.overlay_package import export_package, read_package
from gremlin.ui.obs_overlay.overlay_window import OverlayView
from gremlin.ui.obs_overlay.package_media import install_media
from gremlin.ui.obs_overlay.widgets import paint_widget


class CustomButtonTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

    def test_guard_and_spring_return_on_the_interactive_overlay(self):
        scene = OverlayScene()
        scene.canvas.update(interactive=True, background_mode="websocket")
        item = new_widget("custom_button", 0, 0)
        item.update(w=120, h=90)
        item["style"]["button_design"] = normalize_custom_button({
            "count": 3, "guard": True, "orientation": "horizontal",
            "positions": {
                "first": {"touch": {"source": "state", "state_name": "left"}},
                "middle": {"touch": {"source": "state", "state_name": "center"}},
                "last": {"spring": True, "touch": {"source": "state", "state_name": "right"}},
            },
        })
        scene.add_widgets([item])
        item = scene.widgets[0]
        view = OverlayView(scene, touch_output=True)
        self.addCleanup(view.close)
        touch = view._touch
        guard, left, right = (QtCore.QPointF(x, y) for x, y in ((105, 10), (15, 48), (105, 48)))
        outputs = {}

        def write(binding, pressed, **_):
            outputs[binding["state_name"]] = pressed
            return True

        with patch.object(bindings, "write_button", side_effect=write):
            self.assertTrue(touch.press("pointer", right))
            touch.release("pointer")
            self.assertEqual(outputs, {})
            self.assertEqual(bindings.read_widget_value(item), ("middle", False))

            for contact in (("touch", 1), ("touch", 2)):
                self.assertTrue(touch.press(contact, guard))
                touch.release(contact, guard)
                self.assertEqual(bindings.read_widget_value(item), ("middle", contact[1] == 2))
            touch.press("pointer", left)
            touch.release("pointer")
            self.assertEqual(bindings.read_widget_value(item), ("first", True))
            self.assertEqual(outputs, {"left": True, "center": False, "right": False})

            touch.press("pointer", right)
            self.assertEqual(bindings.read_widget_value(item), ("last", True))
            self.assertTrue(outputs["right"])
            touch.release("pointer")
            self.assertEqual(bindings.read_widget_value(item), ("middle", True))
            self.assertEqual(outputs, {"left": False, "center": True, "right": False})

            touch.press("pointer", guard)
            touch.release("pointer", guard)
            touch.press("pointer", left)
            touch.release("pointer")
            self.assertEqual(bindings.read_widget_value(item), ("middle", False))
            self.assertEqual(outputs, {"left": False, "center": True, "right": False})

    def test_guard_ignores_slow_cancelled_and_unrelated_taps(self):
        scene = OverlayScene()
        scene.canvas.update(interactive=True, background_mode="websocket")
        item = new_widget("custom_button", 0, 0)
        item["style"]["button_design"] = eject_button_design()
        scene.add_widgets([item])
        item = scene.widgets[0]
        view = OverlayView(scene, touch_output=True)
        self.addCleanup(view.close)
        touch = view._touch
        guard = QtCore.QPointF(item["w"] - 8, 8)
        button = QtCore.QPointF(item["w"] / 2, item["h"] / 2)

        def tap(source="client"):
            self.assertTrue(touch.press("pointer", guard, gesture_source=source))
            self.assertTrue(touch.release("pointer", guard))
            return bindings.read_widget_value(item)[1]

        with patch("gremlin.ui.obs_overlay.touch.monotonic", return_value=1.0) as now:
            self.assertFalse(tap())
            now.return_value = 2.0
            self.assertFalse(tap())
            self.assertFalse(tap("other client"))
            self.assertTrue(touch.press("pointer", guard, gesture_source="other client"))
            self.assertTrue(touch.release("pointer"))
            self.assertFalse(tap("other client"))
            self.assertTrue(touch.press("pointer", guard, gesture_source="other client"))
            self.assertTrue(touch.move("pointer", button))
            self.assertTrue(touch.release("pointer", guard))
            self.assertFalse(tap("other client"))
            self.assertTrue(tap("other client"))
            self.assertFalse(tap("other client"))

    def test_position_feedback_and_single_button_latch(self):
        item = new_widget("custom_button")
        design = item["style"]["button_design"]
        row = design["positions"]["pressed"]
        row["feedback"].update(source="state", state_name="external")
        with patch.object(bindings, "read_button", return_value=True) as pressed:
            self.assertEqual(bindings.read_widget_value(item), ("pressed", True))
            pressed.return_value = False
            self.assertEqual(bindings.read_widget_value(item), ("released", True))
            row["spring"] = False
            pressed.return_value = True
            self.assertEqual(bindings.read_widget_value(item), ("pressed", True))
            pressed.return_value = False
            self.assertEqual(bindings.read_widget_value(item), ("pressed", True))

    def test_cockpit_toggle_can_latch_one_detent_and_release_the_other(self):
        scene = OverlayScene()
        scene.canvas.update(interactive=True, background_mode="websocket")
        item = scene.add_widget("metal_toggle_one_side_return", 0, 0)
        design = item["style"]["button_design"]
        self.assertEqual(design["default"], "middle")
        for key, row in design["positions"].items():
            row["touch"].update(source="state", state_name=key)
        view = OverlayView(scene, touch_output=True)
        self.addCleanup(view.close)
        touch = view._touch
        outputs = {}

        def write(binding, pressed, **_):
            outputs[binding["state_name"]] = pressed
            return True

        with patch.object(bindings, "write_button", side_effect=write):
            self.assertTrue(touch.press("finger", QtCore.QPointF(40, 12)))
            self.assertTrue(touch.release("finger"))
            self.assertEqual(bindings.read_widget_value(item), ("first", True))
            self.assertEqual(outputs, {"first": True, "middle": False, "last": False})

            self.assertTrue(touch.press("finger", QtCore.QPointF(40, 100)))
            self.assertEqual(bindings.read_widget_value(item), ("last", True))
            self.assertTrue(outputs["last"])
            self.assertTrue(touch.release("finger"))
            self.assertEqual(bindings.read_widget_value(item), ("middle", True))
            self.assertEqual(outputs, {"first": False, "middle": True, "last": False})

        restored = OverlayScene()
        restored.from_dict(scene.to_dict())
        saved = restored.widget_by_id(item["id"])["style"]["button_design"]
        self.assertEqual(saved["template_style"]["toggle_ring_color"], "#bd352d")
        self.assertTrue(saved["positions"]["last"]["spring"])
        self.assertFalse(saved["positions"]["first"]["spring"])

    def test_cockpit_toggle_keeps_material_when_edited_and_resized_to_three_positions(self):
        item = new_widget("capped_toggle_spring_return")
        designer = ButtonDesigner(OverlayScene(), item)
        self.addCleanup(designer.deleteLater)
        style = designer.design["template_style"]
        ring = QtWidgets.QPushButton()
        designer._set_cockpit_color("toggle_ring_color", "#d97224", ring, "Metal")
        self.assertEqual(style["toggle_ring_color"], "#d97224")
        designer._change_count(3)
        design = designer.result_widget()["style"]["button_design"]
        self.assertEqual((design["count"], design["template"]), (3, "rocker_3way"))
        self.assertEqual(design["template_style"]["cockpit_toggle"], "plastic")
        self.assertEqual(design["template_style"]["toggle_cap_color"], "#ca3930")
        self.assertEqual(design["template_style"]["toggle_ring_color"], "#d97224")
        self.assertTrue(design["positions"]["last"]["spring"])

    def test_star_citizen_eject_uses_a_guarded_keyboard_press_and_release(self):
        panels = Path(__file__).resolve().parents[1] / "plugins" / "starcitizen" / "panels"
        for package in ("SC Ex Example", "SC Flight Operations"):
            with self.subTest(package=package):
                scene = OverlayScene()
                scene.from_dict(read_package(panels / f"{package}.gexoverlay")[0])
                item = next(widget for widget in scene.widgets if widget["name"] == "Eject")
                mapping = ElementTree.fromstring(item["containers"]["pressed"])
                action = mapping.find("container/action-set/map-to-keyboard-ex")
                self.assertEqual(action.get("mode"), "hold")
                self.assertEqual([key.get("virtual-code") for key in action.findall("key")], ["165", "89"])
                view = OverlayView(scene, touch_output=True)
                self.addCleanup(view.close)
                touch = view._touch
                guard = QtCore.QPointF(item["x"] + item["w"] - 3, item["y"] + 4)
                center = QtCore.QPointF(item["x"] + item["w"] / 2, item["y"] + item["h"] / 2)
                with (
                    patch.object(touch, "_keyboard_target", return_value=1234),
                    patch("gremlin.ui.obs_overlay.widget_outputs.dispatch_widget_output", return_value=True) as dispatch,
                    patch("gremlin.ui.obs_overlay.touch.write_button") as legacy,
                ):
                    self.assertTrue(touch.press("finger", center))
                    touch.release("finger")
                    dispatch.assert_not_called()
                    for pointer in ("first tap", "second tap"):
                        self.assertTrue(touch.press(pointer, guard, gesture_source="browser"))
                        touch.release(pointer, guard)
                    dispatch.assert_not_called()
                    self.assertTrue(touch.press("finger", center))
                    self.assertEqual(bindings.read_widget_value(item), ("pressed", True))
                    self.assertEqual(dispatch.call_count, 1)
                    self.assertEqual(dispatch.call_args.args[1:], ("pressed", True))
                    self.assertEqual(dispatch.call_args.kwargs["target_hwnd"], 1234)
                    touch.release("finger")
                    self.assertEqual(dispatch.call_args.args[1:], ("pressed", False))
                    self.assertEqual(dispatch.call_args.kwargs["target_hwnd"], 1234)
                    self.assertEqual(dispatch.call_count, 2)
                    self.assertEqual(bindings.read_widget_value(item), ("released", True))
                    legacy.assert_not_called()

    def test_standalone_eject_uses_a_local_loopback_button(self):
        root = Path(__file__).resolve().parents[1] / "examples" / "Overlay Demo Profile"
        profile = ElementTree.parse(root / "Overlay Demo.xml")
        from gremlin.profile import ProfileConverter
        self.assertEqual(profile.getroot().get("version"), str(ProfileConverter.current_version))
        loopbacks = {int(node.get("id")): node.get("name") for node in profile.findall("./loopback/button")}
        scene = OverlayScene()
        source = SimpleNamespace(profile_file=str(root / "Overlay Demo.xml"), _readConfig=lambda **_: {})
        self.assertTrue(scene.load_for_profile(source))
        for name in ("Star Citizen Telemetry", "Star Citizen Flight Operations"):
            page = next(page for page in scene.pages if page["name"] == name)
            item = next(item for item in page["widgets"] if item["name"] == "Eject")
            row = item["style"]["button_design"]["positions"]["pressed"]
            outputs = profile.find("./devices/device[@type='overlay']/mode")
            pressed = outputs.find(f"./overlay[@widget-id='{item['id']}:output:pressed']")
            self.assertEqual(pressed.find("container/action-set/vjoyremap").get("device-type"), "Loopback")
            self.assertEqual(row["touch"], row["feedback"])
            self.assertEqual(row["touch"]["source"], "vjoy")
            self.assertEqual(loopbacks[row["touch"]["input_id"]], f"{name} · Eject / pressed")

            output = item["style"]["button_design"]["guard_open_output"]
            self.assertEqual(output["source"], "vjoy")
            self.assertEqual(loopbacks[output["input_id"]], f"{name} · Eject / guard open")
            action = profile.find(
                f"./devices/device[@type='loopback']/mode/button[@id='{output['input_id']}']"
                "/container/action-set/play-sound"
            )
            self.assertIsNotNone(action)
            self.assertEqual(action.get("mode"), "etts")
            self.assertEqual(action.get("text"), "Warning, button guard is removed")
            self.assertEqual(action.get("exec_on_press"), "True")
            self.assertEqual(action.get("exec_on_release"), "False")

    def test_demo_hardware_gallery_wires_all_lamps_and_switches_to_loopback(self):
        root = Path(__file__).resolve().parents[1] / "examples" / "Overlay Demo Profile"
        profile = ElementTree.parse(root / "Overlay Demo.xml")
        local = {int(node.get("id")) for node in profile.findall("./loopback/button")}
        scene = OverlayScene()
        self.assertTrue(scene.load_for_profile(SimpleNamespace(
            profile_file=str(root / "Overlay Demo.xml"), _readConfig=lambda **_: {},
        )))
        gallery = next(page for page in scene.pages if page["name"] == "Cockpit Hardware Gallery")
        home = next(page for page in scene.pages if page["name"] == "Demo Home")
        link = next(item for item in home["widgets"] if item["label"] == gallery["name"])
        target = ElementTree.fromstring(link["containers"]["primary"]).find(
            ".//map_to_overlay[@overlay-action='switch_page']/target"
        )
        self.assertEqual(target.get("id"), gallery["id"])
        display = next(item for item in home["widgets"] if item["label"] == "Display Gallery")
        self.assertEqual(link["y"], display["y"])
        lenses = [item for item in gallery["widgets"] if item["binding_y"]["source"] == "condition"]
        switches = [item for item in gallery["widgets"] if item["type"] == "custom_button"]
        lamp_test = next(item["binding"]["input_id"] for item in gallery["widgets"] if item["name"] == "Lamp Test")
        self.assertEqual(len(lenses), 15)
        self.assertEqual(len(switches), 7)
        for lens in lenses:
            inputs = {row["input_id"] for row in lens["binding_y"]["condition_rule"]["conditions"]}
            self.assertIn(lamp_test, inputs)
            self.assertLessEqual(inputs, local)
        for switch in switches:
            for row in switch["style"]["button_design"]["positions"].values():
                self.assertIn(row["touch"]["input_id"], local)
                self.assertEqual(row["touch"]["input_id"], row["feedback"]["input_id"])

    def test_guard_open_output_pulses_for_each_open_and_stays_silent_on_close(self):
        scene = OverlayScene()
        scene.canvas.update(interactive=True, background_mode="websocket")
        item = scene.add_widget("custom_button", 0, 0)
        design = item["style"]["button_design"] = eject_button_design()
        output = design["guard_open_output"]
        output.update(source="vjoy", vjoy_id=1, input_id=7)
        view = OverlayView(scene, touch_output=True)
        self.addCleanup(view.close)
        touch = view._touch
        guard = QtCore.QPointF(item["w"] - 8, 8)

        def tap():
            self.assertTrue(touch.press("pointer", guard, gesture_source="browser"))
            self.assertTrue(touch.release("pointer", guard))

        with (
            patch("gremlin.ui.obs_overlay.touch.binding_is_writable", return_value=True),
            patch("gremlin.ui.obs_overlay.touch.write_button", return_value=True) as write,
        ):
            tap()
            write.assert_not_called()
            tap()
            write.assert_called_once_with(output, True, target_hwnd=None)
            for _ in range(100):
                if not touch._held_button_pulses:
                    break
                QtTest.QTest.qWait(10)
            self.assertFalse(touch._held_button_pulses)
            write.assert_called_with(output, False, target_hwnd=None)
            write.reset_mock()
            tap()
            self.assertFalse(bindings.custom_button_value(item)[1])
            write.assert_not_called()
            tap()
            write.assert_not_called()
            tap()
            write.assert_called_once_with(output, True, target_hwnd=None)
            touch.release_all()
            write.assert_called_with(output, False, target_hwnd=None)

    def test_demo_buttons_can_be_loaded_and_previews_render(self):
        dialog = ButtonDesigner(OverlayScene())
        self.addCleanup(dialog.close)
        for index, (name, _) in enumerate(DEMO_BUTTONS):
            with self.subTest(name=name):
                dialog.examples.setCurrentIndex(index)
                dialog._load_example()
                self.assertEqual(dialog.result_widget()["name"], name)
                for row in range(dialog.position_picker.count()):
                    dialog.position_picker.setCurrentIndex(row)
                    self.assertFalse(dialog.preview.grab().isNull())
        self.assertEqual(dialog.result_widget()["style"]["button_design"], eject_button_design())

        path = Path(__file__).resolve().parents[1] / "examples" / "Overlay Demo Profile" / "Overlay Demo.json"
        with (
            patch.object(QtWidgets.QFileDialog, "getOpenFileName", return_value=(str(path), "")),
            patch.object(QtWidgets.QInputDialog, "getItem", return_value=("Switch Gallery / Spring-return switch", True)),
            patch.object(QtWidgets.QMessageBox, "warning") as warning,
        ):
            dialog._load_overlay()
            warning.assert_not_called()
        item = dialog.result_widget()
        self.assertEqual(item["name"], "Spring-return switch")
        self.assertTrue(item["style"]["button_design"]["positions"]["last"]["spring"])
        self.assertEqual(item["style"]["button_design"]["positions"]["last"]["touch"]["source"], "vjoy")
        for count, template in ((1, "push_button"), (2, "rocker_2way"), (3, "rocker_3way")):
            dialog._change_count(count)
            self.assertEqual(dialog.result_widget()["style"]["button_design"]["template"], template)

    def test_shared_and_position_artwork_survive_an_overlay_package(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            png, svg = root / "base.png", root / "active.svg"
            raster = QtGui.QImage(40, 40, QtGui.QImage.Format.Format_ARGB32)
            raster.fill(QtGui.QColor("#164c83"))
            self.assertTrue(raster.save(str(png)))
            svg.write_text(
                '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 40 40">'
                '<rect x="10" y="10" width="20" height="20" fill="#ff7744"/></svg>',
                encoding="utf-8",
            )
            scene = OverlayScene()
            item = new_widget("custom_button", 0, 0)
            item.update(w=80, h=80)
            item["style"]["button_design"] = normalize_custom_button({
                "face_image": str(png), "positions": {"pressed": {"button_image": str(svg)}},
            })
            scene.add_widgets([item])
            package = root / "button.gexoverlay"
            export_package(scene, package)
            png.unlink()
            svg.unlink()
            layout, assets = read_package(package)
            self.assertEqual(len(assets), 2)
            dialog = ButtonDesigner(OverlayScene())
            with (
                patch.object(QtWidgets.QFileDialog, "getOpenFileName", return_value=(str(package), "")),
                patch.object(QtWidgets.QInputDialog, "getItem", side_effect=lambda _p, _t, _l, labels, *_: (labels[0], True)),
                patch.object(QtWidgets.QMessageBox, "warning") as warning,
                patch("gremlin.ui.obs_overlay.button_designer.overlay_images_dir", return_value=str(root / "designer")),
            ):
                dialog._load_overlay()
                warning.assert_not_called()
            self.assertTrue(Path(dialog.design["face_image"]).is_file())
            self.assertTrue(Path(dialog.design["positions"]["pressed"]["button_image"]).is_file())
            install_media(layout, assets, root / "unpacked")
            scene.from_dict(layout)
            item = scene.widgets[0]
            frame = QtGui.QImage(80, 80, QtGui.QImage.Format.Format_ARGB32)
            for position, color in (("released", "#164c83"), ("pressed", "#ff7744")):
                frame.fill(0)
                painter = QtGui.QPainter(frame)
                try:
                    paint_widget(painter, item, (position, True), draw_shadow=False)
                finally:
                    painter.end()
                self.assertEqual(frame.pixelColor(40, 40).name(), color)
                self.assertEqual(frame.pixelColor(5, 5).name(), "#164c83")
