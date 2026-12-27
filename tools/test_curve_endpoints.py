"""Offscreen checks for editing response curve endpoints."""

import sys
import unittest
from pathlib import Path
from unittest.mock import patch

from PySide6 import QtCore, QtTest, QtWidgets

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import gremlin.base_profile
import gremlin.input_devices
from action_plugins import response_curve as legacy
from gremlin import curve_handler as curves, event_handler


class CurveEndpointTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication(["curves", "-platform", "offscreen"])

    def setUp(self):
        self.enterContext(patch.object(event_handler.EventListener(), "_keyboard_state", {}, create=True))

    def make_curve(self, module, bezier):
        data = curves.AxisCurveData()
        data.control_points = [(-1, -1), (0, 0), (1, 1)]
        if bezier:
            data.mapping_type = curves.CurveType.Bezier
            data.control_points = [(-1, -1), (-0.9, -0.9), (-0.1, -0.1), (0, 0),
                                   (0.1, 0.1), (0.9, 0.9), (1, 1)]
            return data, module.CubicBezierSplineModel(data)
        return data, module.CubicSplineModel(data)

    def test_drag_and_numeric_edit_survive_profile_roundtrip(self):
        for bezier in (False, True):
            with self.subTest(bezier=bezier):
                data, model = self.make_curve(curves, bezier)
                self.assertAlmostEqual(data.curve_value(0.5), 0.5)  # Warm the runtime lookup.
                editor = curves.ControlPointEditorWidget()
                scene = curves.CurveView(model, editor, False)
                view = curves.CurveGraphicsView(scene)
                self.addCleanup(view.close)
                self.addCleanup(editor.close)
                view.resize(600, 600)
                view.show()
                self.app.processEvents()

                def pixel(x, y):
                    return view.mapFromScene(QtCore.QPointF(x * curves.g_scene_size, -y * curves.g_scene_size))

                for side in (-1, 1):
                    target = pixel(side * 0.7, side * 0.8)
                    QtTest.QTest.mousePress(view.viewport(), QtCore.Qt.LeftButton, pos=pixel(side, side))
                    QtTest.QTest.mouseMove(view.viewport(), target, delay=10)
                    QtTest.QTest.mouseRelease(view.viewport(), QtCore.Qt.LeftButton, pos=target)
                    self.app.processEvents()
                    self.assertAlmostEqual(editor.x_input.value(), side * 0.7, delta=0.005)
                    self.assertAlmostEqual(editor.y_input.value(), side * 0.8, delta=0.005)
                    editor.x_input.setValue(side * 0.5)
                    editor.y_input.setValue(1.0 if side > 0 else -0.6)
                    self.app.processEvents()

                restored = curves.AxisCurveData()
                restored._parse_xml(data._generate_xml())
                self.assertEqual(len(restored.control_points), 7 if bezier else 3)
                preview = model.get_curve_function()
                for x, y in ((-1, -0.6), (-0.5, -0.6), (0, 0), (0.5, 1), (1, 1)):
                    self.assertAlmostEqual(preview(x), y)
                    self.assertAlmostEqual(data.curve_value(x), y)
                    self.assertAlmostEqual(restored.curve_value(x), y)
                view.close()

    def test_endpoints_remain_ordered_and_protected_in_both_editors(self):
        for module in (curves, legacy):
            for bezier in (False, True):
                with self.subTest(editor=module.__name__, bezier=bezier):
                    data, model = self.make_curve(module, bezier)
                    left, center, right = model.get_control_points()
                    right.set_center(curves.Point2D(0.5, 0.7))
                    self.assertAlmostEqual(model.get_curve_function()(0.9), 0.7)
                    model.remove_control_point(right)
                    model.add_control_point(curves.Point2D(0.8, 0.9))
                    self.assertEqual(model.get_control_points(), [left, center, right])
                    right.set_center(curves.Point2D(-0.5, 0.6))
                    self.assertGreater(right.center.x, center.center.x)
                    self.assertEqual(right.center.y, 0.6)
                    if bezier:
                        self.assertEqual(len(data.control_points), 7)
                        for handle in (center.handles[-1], right.handles[0]):
                            self.assertTrue(center.center.x <= handle.x <= right.center.x)

    def test_symmetry_and_locked_center(self):
        data, model = self.make_curve(curves, True)
        data.lock_center = True
        model.set_symmetry_mode(curves.SymmetryMode.Diagonal)
        left, center, right = model.get_control_points()
        right.set_center(curves.Point2D(0.6, 0.8))
        center.set_center(curves.Point2D(0.1, 0.2))
        self.assertEqual((center.x, center.y), (0, 0))
        self.assertEqual((left.x, left.y), (-0.6, -0.8))
        self.assertEqual((right.x, right.y), (0.6, 0.8))


if __name__ == "__main__":
    unittest.main()
