
"""Verify custom gauge scaling, drawing, and package portability."""

import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

from PySide6 import QtCore, QtGui, QtWidgets

from gremlin.ui.obs_overlay import bindings
from gremlin.ui.obs_overlay.gauge_designer import GaugeDesigner
from gremlin.ui.obs_overlay.gauges import (
    GAUGE_EXAMPLES,
    GAUGE_LAYERS,
    NEEDLE_TYPES,
    GaugeNeedleMotion,
    example_gauge,
    gauge_tick_positions,
    gauge_values,
    needle_angle,
    normalize_gauge,
    paint_gauge,
    parse_tick_marks,
)
from gremlin.ui.obs_overlay.inspector import OverlayInspector
from gremlin.ui.obs_overlay.model import OverlayScene, new_widget
from gremlin.ui.obs_overlay.overlay_package import export_gauge_package, read_package
from gremlin.ui.obs_overlay.package_media import install_media
from gremlin.ui.ui_common import QDataCheckbox


class CustomGaugeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication(["gauge-tests", "-platform", "offscreen"])

    def test_smoothing_checkbox_controls_the_same_setting_in_inspector_and_designer(self):
        scene = OverlayScene()
        item = scene.add_widget("custom_gauge")
        inspector = OverlayInspector(scene)
        self.addCleanup(inspector.close)
        inspector.rebuild()
        checkbox = next(box for box in inspector.findChildren(QDataCheckbox) if box.text() == "Smooth needle movement")
        self.assertTrue(checkbox.isChecked())
        checkbox.click()
        self.assertEqual(item["style"]["gauge"]["needle_motion"], "instant")

        designer = GaugeDesigner(scene, item)
        self.addCleanup(designer.close)
        self.assertFalse(designer._smooth_motion.isChecked())
        speed = designer._dial_controls["needle_rotation_speed"]
        self.assertFalse(speed.isEnabled())
        designer._smooth_motion.click()
        self.assertTrue(speed.isEnabled())
        scene.apply_widget_update(item["id"], style={"gauge": designer.result_widget()["style"]["gauge"]})
        self.app.processEvents()
        self.assertTrue(checkbox.isChecked())

    def test_clock_and_altimeter_calibration(self):
        clock = example_gauge("Analog clock")
        values = gauge_values(clock, lambda _: None, datetime(2026, 12, 3, 15, 30))
        angles = [needle_angle(needle, value) for needle, value in zip(clock["needles"], values)]
        self.assertEqual(angles, [105, 180, 0])
        altimeter = example_gauge("Altimeter")
        self.assertEqual(altimeter["needles"][2]["shape"], "Altimeter")
        self.assertAlmostEqual(needle_angle(altimeter["needles"][2], 12500), 180)

    def test_altimeter_needle_draws_pointed_body_edge_center_line_and_hub(self):
        item = new_widget("custom_gauge", 0, 0)
        item.update(w=200, h=200)
        # Keep font-dependent tick labels away from the needle silhouette sample.
        gauge = normalize_gauge({"show_tick_labels": False,
                                 "needles": [{"shape": "Altimeter", "angle_min": 0, "angle_max": 0}]})
        needle = gauge["needles"][0]
        self.assertEqual((needle["width"], needle["hub_diameter"]), (12, 16))
        needle.update(
            width=16, color="#e05022", edge_width=3, edge_color="#24ff20",
            center_line_width=3, center_line_color="#3388ff", hub_diameter=22,
        )
        item["style"]["gauge"] = gauge
        image = QtGui.QImage(200, 200, QtGui.QImage.Format.Format_ARGB32)
        image.fill(0)
        painter = QtGui.QPainter(image)
        try:
            paint_gauge(painter, item, None)
        finally:
            painter.end()
        for point, color in (
            ((100, 35), "#24ff20"), ((106, 35), "#17212b"),
            ((100, 65), "#3388ff"), ((103, 65), "#e05022"),
            ((106, 65), "#24ff20"), ((108, 104), "#202833"),
        ):
            self.assertEqual(image.pixelColor(*point).name(), color)

    def test_png_and_svg_needle_artwork_can_be_loaded_rendered_and_packaged(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            png, svg = root / "hand.png", root / "hand.svg"
            graphic = QtGui.QImage(20, 80, QtGui.QImage.Format.Format_ARGB32)
            graphic.fill(0)
            painter = QtGui.QPainter(graphic)
            painter.fillRect(8, 4, 4, 62, QtGui.QColor("#ff2244"))
            painter.end()
            self.assertTrue(graphic.save(str(png)))
            svg.write_text(
                '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 20 80">'
                '<rect x="8" y="4" width="4" height="62" fill="#44ee99"/></svg>',
                encoding="utf-8",
            )
            scene = OverlayScene()
            dialog = GaugeDesigner(scene)
            dialog.result_size = (200, 200)
            dialog._add_needle()
            for row, source in enumerate((png, svg)):
                dialog._needle_list.setCurrentRow(row)
                panel = dialog._needle_appearance.widget()
                panel.findChild(QtWidgets.QComboBox).setCurrentText("Artwork")
                form = panel.layout()
                for index in range(form.rowCount()):
                    label = form.itemAt(index, QtWidgets.QFormLayout.ItemRole.LabelRole).widget().text()
                    if label == "Needle width":
                        self.assertFalse(form.isRowVisible(index))
                    elif label == "Image pivot X" and row == 1:
                        pivot = form.itemAt(index, QtWidgets.QFormLayout.ItemRole.FieldRole).widget()
                        self.assertTrue(form.isRowVisible(index))
                        pivot.setValue(55)
                browse = next(button for button in panel.findChildren(QtWidgets.QAbstractButton)
                              if button.toolTip() == "Choose the needle artwork image")
                with patch.object(QtWidgets.QFileDialog, "getOpenFileName", return_value=(str(source), "")):
                    browse.click()
                needle = dialog.gauge["needles"][row]
                self.assertEqual(needle["image_path"], str(source))
                needle.update(length=80, angle_min=90 * row, angle_max=90 * row)

            profile_art = root / "profile_art"
            with patch("gremlin.ui.obs_overlay.gauge_designer.overlay_images_dir", return_value=str(profile_art)):
                dialog.accept()
            self.assertEqual(dialog.result(), QtWidgets.QDialog.DialogCode.Accepted)
            item = dialog.result_widget()
            self.assertTrue(all(Path(n["image_path"]).parent == profile_art for n in item["style"]["gauge"]["needles"]))
            png.unlink()
            svg.unlink()

            package = root / "needles.gexgauge"
            export_gauge_package(scene, item, package)
            restored = GaugeDesigner(scene)
            with (
                patch.object(QtWidgets.QFileDialog, "getOpenFileName", return_value=(str(package), "")),
                patch("gremlin.ui.obs_overlay.gauge_designer.overlay_images_dir", return_value=str(root / "imported")),
            ):
                restored._import_package()
            item = restored.result_widget()
            item.update(x=0, y=0)
            gauge = item["style"]["gauge"]
            self.assertEqual([n["shape"] for n in gauge["needles"]], ["Artwork", "Artwork"])
            self.assertEqual([n["image_pivot_x"] for n in gauge["needles"]], [50, 55])
            self.assertEqual([n["image_pivot_y"] for n in gauge["needles"]], [90, 90])
            image = QtGui.QImage(200, 200, QtGui.QImage.Format.Format_ARGB32)
            image.fill(0)
            painter = QtGui.QPainter(image)
            try:
                paint_gauge(painter, item, None)
            finally:
                painter.end()
            self.assertEqual(image.pixelColor(100, 50).name(), "#ff2244")
            self.assertEqual(image.pixelColor(150, 99).name(), "#44ee99")
            self.assertNotEqual(image.pixelColor(106, 50).name(), "#ff2244")

            gauge = normalize_gauge({**gauge, "layout": "horizontal", "needles": gauge["needles"][:1]})
            item["style"]["gauge"] = gauge
            painter = QtGui.QPainter(image)
            try:
                paint_gauge(painter, item, (1,))
            finally:
                painter.end()
            self.assertEqual(image.pixelColor(180, 50).name(), "#ff2244")
            self.assertNotEqual(image.pixelColor(100, 50).name(), "#ff2244")

    def test_needle_motion_preserves_polling_and_repaints_between_samples(self):
        gauges = [new_widget("custom_gauge") for _ in range(3)]
        fast, slow, instant = [item["style"]["gauge"] for item in gauges]
        self.assertEqual(fast["needle_motion"], "smooth")
        fast["needle_rotation_speed"] = 720
        slow["needle_rotation_speed"] = 360
        instant["needle_motion"] = "instant"

        bus = bindings.OverlayValueBus.klass()
        bus.set_widgets(gauges)
        changed = []
        bus.values_changed.connect(changed.append)
        clock = self.enterContext(patch.object(bindings, "monotonic", return_value=0))
        read = self.enterContext(patch.object(bindings, "read_gauge_input", return_value=-1))
        bus.refresh()
        clock.return_value = 0.5
        read.return_value = 1
        bus.refresh()
        self.assertEqual(bus.value_for(gauges[0]), (1,))
        self.assertEqual(bus.paint_value_for(gauges[0]).positions, (-135,))
        self.assertEqual(bus.paint_value_for(gauges[2]), (1,))

        read.reset_mock()
        changed.clear()
        positions = [-135]
        for frame in range(1, 9):
            clock.return_value = 0.5 + frame * 0.016
            bus._animate_gauges()
            positions.append(bus.paint_value_for(gauges[0]).positions[0])
        read.assert_not_called()
        self.assertEqual(len(changed), 8)
        for ids in changed:
            self.assertCountEqual(ids, [item["id"] for item in gauges[:2]])
        deltas = [end - start for start, end in zip(positions, positions[1:])]
        self.assertTrue(all(0 < delta <= 720 * 0.016 for delta in deltas))
        self.assertLess(deltas[0], deltas[1])
        self.assertLess(bus.paint_value_for(gauges[1]).positions[0], positions[-1])

        for frame in range(9, 100):
            clock.return_value = 0.5 + frame * 0.016
            bus._animate_gauges()
        self.assertEqual(bus.paint_value_for(gauges[0]).positions, (135,))
        self.assertEqual(bus.paint_value_for(gauges[1]).positions, (135,))
        read.assert_not_called()
        self.assertFalse(bus.gauges_animating(item["id"] for item in gauges))
        changed.clear()
        bus._animate_gauges()
        self.assertEqual(changed, [])

    def test_needle_motion_handles_wraparound_redirection_and_linear_travel(self):
        gauge = example_gauge("Analog clock")
        gauge["needle_rotation_speed"] = 16
        motion = GaugeNeedleMotion()
        motion.set_target(gauge, (0, 0, 59), 0)
        motion.set_target(gauge, (0, 0, 1), 1)
        for frame in range(1, 33):
            motion.step(1 + frame * 0.016)
        self.assertGreater(motion.positions[2], 360)
        self.assertLess(motion.positions[2], 366)
        for frame in range(33, 80):
            motion.step(1 + frame * 0.016)
        self.assertEqual(motion.positions, (0, 0, 6))

        gauge = normalize_gauge({"layout": "vertical", "needle_travel_speed": 100})
        motion.set_target(gauge, (-1,), 3)
        motion.set_target(gauge, (1,), 4)
        for frame in range(1, 17):
            motion.step(4 + frame * 0.016)
        turn = motion.positions[0]
        self.assertGreater(turn, 0)
        self.assertLess(turn, 25.6)
        motion.set_target(gauge, (-1,), 4.256)
        self.assertEqual(motion.positions[0], turn)
        motion.step(4.272)
        self.assertGreater(motion.positions[0], 0)
        self.assertLess(motion.positions[0], turn)
        for frame in range(18, 60):
            motion.step(4 + frame * 0.016)
        self.assertEqual(motion.positions, (0,))

    def test_vertical_speed_and_automotive_presets(self):
        vsi = example_gauge("Cessna 172-style vertical speed")
        needle = vsi["needles"][0]
        self.assertEqual(needle_angle(needle, 0), -90)
        self.assertEqual(needle_angle(needle, 1000), 0)
        self.assertEqual(needle_angle(needle, -1000), -180)
        labels = [label for _, major, label in gauge_tick_positions(vsi) if major]
        self.assertEqual(labels, ["20", "15", "10", "5 ↓", "0", "5 ↑", "10", "15"])
        self.assertEqual(example_gauge("Car speedometer")["needles"][0]["input_max"], 160)
        self.assertEqual(example_gauge("Car tachometer")["needles"][0]["input_max"], 8000)

    def test_dual_tank_preset_renders_cover_over_independent_needles(self):
        item = new_widget("custom_gauge", 0, 0)
        gauge = example_gauge("Dual-tank aviation fuel gauge")
        item.update(w=200, h=200)
        item["style"]["gauge"] = gauge
        left, right = gauge["needles"]
        self.assertEqual([needle["anchor_x"] for needle in (left, right)], [42, 58])
        self.assertEqual([needle_angle(left, value) for value in (0, 100)], [-145, -35])
        self.assertEqual([needle_angle(right, value) for value in (0, 100)], [145, 35])
        self.assertEqual(
            [needle["binding"]["osc_address"] for needle in (left, right)],
            ["/gauge/fuel/left", "/gauge/fuel/right"],
        )

        image = QtGui.QImage(200, 200, QtGui.QImage.Format.Format_ARGB32_Premultiplied)
        image.fill(QtCore.Qt.GlobalColor.transparent)
        painter = QtGui.QPainter(image)
        try:
            paint_gauge(painter, item, None)
        finally:
            painter.end()
        # The exact letter glyphs depend on available fonts. The cover fill
        # should still be visible within each pivot's four-pixel hub.
        for x in (84, 116):
            self.assertIn("#262d32", [image.pixelColor(x, y).name() for y in range(97, 104)])

    def test_rectangular_needles_follow_both_axes_and_reversed_travel(self):
        color = "#ab34ce"
        for layout, size, start, end in (
            ("horizontal", (400, 200), (80, 100), (320, 100)),
            ("vertical", (200, 400), (100, 320), (100, 80)),
        ):
            with self.subTest(layout=layout):
                item = new_widget("custom_gauge", 0, 0)
                item.update(w=size[0], h=size[1])
                gauge = item["style"]["gauge"]
                gauge.update(layout=layout, travel_start=20, travel_end=80)
                gauge["needles"][0].update(color=color, input_min=0, input_max=100, preview=0)
                gauge = item["style"]["gauge"] = normalize_gauge(gauge)
                self.assertEqual(gauge["needles"][0]["shape"], "Bar")
                image = QtGui.QImage(*size, QtGui.QImage.Format.Format_ARGB32_Premultiplied)
                for value, expected, previous in ((None, start, end), (100, end, start)):
                    image.fill(QtCore.Qt.GlobalColor.transparent)
                    painter = QtGui.QPainter(image)
                    try:
                        paint_gauge(painter, item, (value,))
                    finally:
                        painter.end()
                    self.assertEqual(image.pixelColor(*expected).name(), color)
                    self.assertNotEqual(image.pixelColor(*previous).name(), color)
                gauge.update(travel_start=80, travel_end=20)
                painter = QtGui.QPainter(image)
                try:
                    paint_gauge(painter, item, (100,))
                finally:
                    painter.end()
                self.assertEqual(image.pixelColor(*start).name(), color)

    def test_custom_major_ticks_and_minor_spacing(self):
        gauge = new_widget("custom_gauge")["style"]["gauge"]
        gauge.update(start=0, end=100, scale_min=0, scale_max=100, minor_ticks=1,
                     tick_marks=parse_tick_marks("0 | OFF\n20 |\n100 | MAX"))
        ticks = [(round(angle), major, label) for angle, major, label in gauge_tick_positions(gauge)]
        self.assertEqual(ticks, [
            (0, True, "OFF"), (10, False, ""), (20, True, ""), (60, False, ""), (100, True, "MAX"),
        ])
        gauge.update(scale_min=100, scale_max=0, show_tick_labels=False)
        ticks = [(round(angle), major, label) for angle, major, label in gauge_tick_positions(gauge)]
        self.assertEqual(ticks, [(0, True, ""), (40, False, ""), (80, True, ""), (90, False, ""), (100, True, "")])
        with self.assertRaisesRegex(ValueError, "repeats"):
            parse_tick_marks("1 | LOW\n1 | HIGH")

    def test_every_example_and_needle_type_renders(self):
        item = new_widget("custom_gauge", 0, 0)
        image = QtGui.QImage(220, 220, QtGui.QImage.Format.Format_ARGB32_Premultiplied)
        for example in GAUGE_EXAMPLES:
            with self.subTest(example=example):
                image.fill(QtCore.Qt.GlobalColor.transparent)
                gauge = example_gauge(example)
                for needle, shape in zip(gauge["needles"], NEEDLE_TYPES):
                    needle["shape"] = shape
                item["style"]["gauge"] = gauge
                painter = QtGui.QPainter(image)
                try:
                    paint_gauge(painter, item, None)
                finally:
                    painter.end()
                self.assertTrue(image.pixelColor(110, 110).alpha())

    def test_every_builtin_example_can_be_loaded_edited_and_applied(self):
        dialog = GaugeDesigner(OverlayScene())
        load_button = next(button for button in dialog.findChildren(QtWidgets.QPushButton) if button.text() == "Load example")
        with (
            tempfile.TemporaryDirectory() as directory,
            patch("gremlin.ui.obs_overlay.gauge_designer.overlay_images_dir", return_value=directory),
            patch.object(QtWidgets.QMessageBox, "warning") as warning,
        ):
            for index, name in enumerate(GAUGE_EXAMPLES):
                with self.subTest(example=name):
                    dialog.setResult(QtWidgets.QDialog.DialogCode.Rejected)
                    dialog._examples.setCurrentIndex(index)
                    load_button.click()
                    original = normalize_gauge(example_gauge(name))
                    self.assertEqual(dialog.result_widget()["style"]["gauge"], original)
                    self.assertFalse(dialog._preview.grab().isNull())
                    self.assertEqual(dialog._needle_list.count(), len(original["needles"]))
                    for row in range(dialog._needle_list.count()):
                        dialog._needle_list.setCurrentRow(row)
                    dialog._dial_controls["caption"].setText("Edited demo")
                    dialog.accept()
                    self.assertEqual(dialog.result(), QtWidgets.QDialog.DialogCode.Accepted)
                    applied = dialog.result_widget()["style"]["gauge"]
                    self.assertEqual(applied["caption"], "Edited demo")
                    self.assertEqual(applied["needles"], original["needles"])
                    self.assertEqual(applied["tick_marks"], original["tick_marks"])
            warning.assert_not_called()

    def test_every_bundled_overlay_gauge_can_be_selected_from_its_package(self):
        from gremlin.shared_state import loopback_tab_guid

        examples = Path(__file__).resolve().parents[1] / "examples"
        scene = OverlayScene()
        dialog = GaugeDesigner(scene)
        page_ids = [page["id"] for page in scene.pages]
        imported = 0
        for path in sorted(examples.glob("*.gexoverlay")):
            layout, assets = read_package(path)
            gauges = [item for page in layout["pages"] for item in page["widgets"] if item["type"] == "custom_gauge"]
            for index, item in enumerate(gauges):
                with self.subTest(package=path.name, gauge=item["name"]), tempfile.TemporaryDirectory() as directory:
                    def choose(_parent, _title, _label, choices, _current, _editable):
                        self.assertEqual(len(choices), len(gauges))
                        return choices[index], True

                    with (
                        patch.object(QtWidgets.QFileDialog, "getOpenFileName", return_value=(str(path), "")),
                        patch.object(QtWidgets.QInputDialog, "getItem", side_effect=choose),
                        patch.object(QtWidgets.QMessageBox, "warning") as warning,
                        patch("gremlin.ui.obs_overlay.gauge_designer.overlay_images_dir", return_value=directory),
                    ):
                        dialog.setResult(QtWidgets.QDialog.DialogCode.Rejected)
                        dialog._import_package()
                        expected = normalize_gauge(item["style"]["gauge"])
                        # No profile is active here. Loopback inputs are resolved by name
                        # during import and remain unassigned when the device is missing.
                        for needle in expected["needles"]:
                            binding = needle["binding"]
                            if binding.get("device_guid") == str(loopback_tab_guid):
                                binding.pop("package_loopback_name", None)
                                binding["input_id"] = 0
                        loaded = dialog.result_widget()
                        self.assertEqual(loaded["name"], item["name"])
                        self.assertEqual((loaded["w"], loaded["h"]), (item["w"], item["h"]))
                        members = set()
                        for key, _ in GAUGE_LAYERS:
                            if expected[key] in assets:
                                filename = Path(expected[key]).name
                                members.add(filename)
                                expected[key] = (Path(directory) / filename).as_posix()
                        self.assertEqual(loaded["style"]["gauge"], expected)
                        files = {file.name for file in Path(directory).iterdir()}
                        self.assertEqual(files, members)
                        self.assertFalse(dialog._preview.grab().isNull())
                        dialog._dial_controls["caption"].setText("Edited package gauge")
                        dialog.accept()
                        self.assertEqual(dialog.result(), QtWidgets.QDialog.DialogCode.Accepted)
                        self.assertEqual(dialog.result_widget()["style"]["gauge"]["caption"], "Edited package gauge")
                        warning.assert_not_called()
                    imported += 1
        self.assertGreater(imported, 1)
        self.assertEqual([page["id"] for page in scene.pages], page_ids)

    def test_multiple_needles_read_independent_inputs(self):
        item = new_widget("custom_gauge")
        item["style"]["gauge"] = example_gauge("Four-engine RPM")
        with patch.object(bindings, "_message_argument", side_effect=[1200, 1450, 1700, 2050]):
            self.assertEqual(bindings.read_widget_value(item), (1200, 1450, 1700, 2050))
        inputs = list(bindings.iter_overlay_references([{"widgets": [item]}]))
        self.assertEqual(
            [binding["osc_address"] for binding in inputs if binding.get("osc_address")],
            [f"/gauge/rpm/{index}" for index in range(1, 5)],
        )

    def test_portable_package_retains_png_svg_and_bindings(self):
        scene = OverlayScene()
        item = new_widget("custom_gauge")
        item["style"]["gauge"] = example_gauge("Temperature gauge")
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            face = root / "face.png"
            image = QtGui.QImage(20, 20, QtGui.QImage.Format.Format_ARGB32)
            image.fill(QtGui.QColor("#1d2734"))
            self.assertTrue(image.save(str(face)))
            ticks = root / "plate.svg"
            ticks.write_text(
                '<svg xmlns="http://www.w3.org/2000/svg" width="20" height="20">'
                '<path d="M 10 1 L 10 4" stroke="white"/></svg>',
                encoding="utf-8",
            )
            cover = Path(example_gauge("Dual-tank aviation fuel gauge")["cover_image"])
            item["style"]["gauge"].update(
                face_image=str(face), tick_image=str(ticks), tick_marks=parse_tick_marks("0 | FREEZING"),
                cover_image=str(cover),
                needle_motion="instant", needle_rotation_speed=123.5,
            )
            needle_style = dict(
                shape="Altimeter", width=15, edge_width=2.5, edge_color="#123456",
                center_line_width=1.5, center_line_color="#abcdef", hub_diameter=20,
            )
            item["style"]["gauge"]["needles"][0].update(needle_style)
            package = root / "temperature.gexgauge"
            export_gauge_package(scene, item, package)
            face.unlink()
            ticks.unlink()

            layout, assets = read_package(package)
            self.assertEqual(len(assets), 3)
            install_media(layout, assets, root / "imported")
            scene.add_widgets(layout["pages"][0]["widgets"])
            reloaded = OverlayScene()
            reloaded.from_dict(scene.to_dict())
            gauge = reloaded.widgets[0]["style"]["gauge"]
            self.assertTrue(Path(gauge["face_image"]).is_file())
            self.assertTrue(Path(gauge["tick_image"]).is_file())
            self.assertEqual(Path(gauge["cover_image"]).read_bytes(), cover.read_bytes())
            self.assertEqual(gauge["needles"][0]["binding"]["osc_address"], "/gauge/temperature")
            self.assertEqual(gauge["tick_marks"], [{"value": 0, "label": "FREEZING"}])
            self.assertEqual(gauge["needle_motion"], "instant")
            self.assertEqual(gauge["needle_rotation_speed"], 123.5)
            self.assertEqual({key: gauge["needles"][0][key] for key in needle_style}, needle_style)
