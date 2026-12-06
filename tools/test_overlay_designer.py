import unittest
from unittest.mock import patch

from PySide6 import QtCore, QtGui, QtWidgets

from gremlin import shared_state
from gremlin.ui.obs_overlay.designer import DesignerCanvas
from gremlin.ui.obs_overlay.model import OverlayScene


class OverlayDesignerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

    def test_selection_stays_put_until_drag_threshold(self):
        self.enterContext(patch.object(shared_state, "is_running", False))
        self.enterContext(patch.object(QtWidgets.QApplication, "startDragDistance", return_value=10))
        scene = OverlayScene(bind_events=False)
        scene.canvas["snap_to_grid"] = False
        item = scene.add_widget("label", x=41, y=45, push_undo=False)
        scene.set_selection([])
        original = item["x"], item["y"]
        canvas = DesignerCanvas(scene)
        self.addCleanup(canvas.deleteLater)

        center = QtCore.QPointF(item["x"] + item["w"] / 2, item["y"] + item["h"] / 2)

        def mouse(kind, dx=0):
            pos = center + QtCore.QPointF(dx, 0)
            button = QtCore.Qt.NoButton if kind == QtCore.QEvent.MouseMove else QtCore.Qt.LeftButton
            buttons = QtCore.Qt.NoButton if kind == QtCore.QEvent.MouseButtonRelease else QtCore.Qt.LeftButton
            event = QtGui.QMouseEvent(kind, pos, canvas.mapToGlobal(pos), button, buttons, QtCore.Qt.NoModifier)
            QtWidgets.QApplication.sendEvent(canvas, event)

        mouse(QtCore.QEvent.MouseButtonPress)
        self.assertEqual(scene.selected_ids, [item["id"]])
        mouse(QtCore.QEvent.MouseMove, dx=3)
        mouse(QtCore.QEvent.MouseButtonRelease, dx=3)
        self.assertEqual((item["x"], item["y"]), original)
        self.assertFalse(scene.geometry_gesture)
        self.assertFalse(scene._undo)

        mouse(QtCore.QEvent.MouseButtonPress)
        mouse(QtCore.QEvent.MouseMove, dx=9)
        self.assertEqual((item["x"], item["y"]), original)
        mouse(QtCore.QEvent.MouseMove, dx=12)
        self.assertEqual((item["x"], item["y"]), (original[0] + 12, original[1]))
        self.assertTrue(scene.geometry_gesture)
        mouse(QtCore.QEvent.MouseButtonRelease, dx=12)
        self.assertFalse(scene.geometry_gesture)
        self.assertEqual(len(scene._undo), 1)
        scene.undo()
        restored = scene.widget_by_id(item["id"])
        self.assertEqual((restored["x"], restored["y"]), original)
