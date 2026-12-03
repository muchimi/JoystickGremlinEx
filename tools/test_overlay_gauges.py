
"""Verify custom gauge scaling, drawing, and package portability."""

from datetime import datetime
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from PySide6 import QtCore, QtGui, QtWidgets

from gremlin.ui.obs_overlay import bindings
from gremlin.ui.obs_overlay.gauges import (
    GAUGE_EXAMPLES, NEEDLE_TYPES, example_gauge, gauge_tick_positions, gauge_values,
    needle_angle, normalize_gauge, paint_gauge, parse_tick_marks,
)
from gremlin.ui.obs_overlay.model import OverlayScene, new_widget
from gremlin.ui.obs_overlay.overlay_package import export_gauge_package, read_package
from gremlin.ui.obs_overlay.package_media import install_media


class CustomGaugeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication(["gauge-tests", "-platform", "offscreen"])

    def test_clock_and_altimeter_calibration(self):
        clock = example_gauge("Analog clock")
        values = gauge_values(clock, lambda _: None, datetime(2026, 12, 3, 15, 30))
        angles = [needle_angle(needle, value) for needle, value in zip(clock["needles"], values)]
        self.assertEqual(angles, [105, 180, 0])
        altimeter = example_gauge("Altimeter")
        self.assertAlmostEqual(needle_angle(altimeter["needles"][2], 12500), 180)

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
            )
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
