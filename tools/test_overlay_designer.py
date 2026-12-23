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

    def test_svg_presets_can_be_dropped_and_keep_their_configuration(self):
        from gremlin.ui.obs_overlay.designer import _PALETTE_MIME
        from gremlin.ui.obs_overlay.model import PALETTE_GROUPS, WIDGET_PRESETS
        from gremlin.ui.obs_overlay.palette_preview import palette_preview

        self.enterContext(patch.object(shared_state, "is_running", False))
        scene = OverlayScene(bind_events=False)
        scene.set_page_output_mode("web")
        scene.canvas["snap_to_grid"] = False
        canvas = DesignerCanvas(scene)
        self.addCleanup(canvas.deleteLater)
        presets = [key for _, entries in PALETTE_GROUPS for key in entries if key.startswith("svg_")]
        self.assertIn("svg_power", presets)
        self.assertIn("svg_boeing_ap", presets)
        for key in presets:
            with self.subTest(key=key):
                self.assertFalse(palette_preview(key).isNull())
                mime = QtCore.QMimeData()
                mime.setData(_PALETTE_MIME, key.encode("ascii"))
                event = QtGui.QDropEvent(QtCore.QPointF(230, 180), QtCore.Qt.CopyAction, mime,
                                         QtCore.Qt.LeftButton, QtCore.Qt.NoModifier)
                canvas.dropEvent(event)
                self.assertTrue(event.isAccepted())
                item = scene.primary_selection()
                self.assertEqual(item["name"], WIDGET_PRESETS[key][0])
                self.assertTrue(item["style"].get("web_svg") or item["style"].get("svg_annunciator"))
        self.assertEqual(len(scene.widgets), len(presets))
        scene.from_dict(scene.to_dict())
        self.assertEqual(len(scene.widgets), len(presets))

    def test_web_component_palette_tracks_output_and_rejects_desktop_drops(self):
        from gremlin.ui.obs_overlay.designer import OverlayDesignerWidget, WidgetPaletteButton, _PALETTE_MIME
        from gremlin.ui.obs_overlay.model import WEB_COMPONENTS

        self.enterContext(patch.object(shared_state, "is_running", False))
        scene = OverlayScene(bind_events=False)
        editor = OverlayDesignerWidget(scene)
        self.addCleanup(editor.deleteLater)
        for mode in ("windowed", "web", "onscreen", "web"):
            scene.set_page_output_mode(mode)
            editor._on_scene_ui()
            buttons = {b._widget_type: b for b in editor._palette_widgets_host.findChildren(WidgetPaletteButton)
                       if b.isVisibleTo(editor._palette_widgets_host)}
            self.assertIn("axis_fader", buttons)
            self.assertEqual(set(buttons).intersection(WEB_COMPONENTS), set(WEB_COMPONENTS) if mode == "web" else set())
            if mode != "web":
                mime = QtCore.QMimeData()
                mime.setData(_PALETTE_MIME, b"web_sc_limits")
                event = QtGui.QDropEvent(QtCore.QPointF(220, 300), QtCore.Qt.CopyAction, mime,
                                         QtCore.Qt.LeftButton, QtCore.Qt.NoModifier)
                editor.canvas.dropEvent(event)
                self.assertFalse(event.isAccepted())
        buttons["web_sc_limits"].click()
        self.assertEqual(scene.primary_selection()["style"]["web_component"], "sc:main:limiters")

    def test_web_presets_drop_and_round_trip(self):
        from gremlin.ui.obs_overlay.designer import _PALETTE_MIME
        from gremlin.ui.obs_overlay.model import WEB_COMPONENTS

        self.enterContext(patch.object(shared_state, "is_running", False))
        scene = OverlayScene(bind_events=False)
        scene.set_page_output_mode("web")
        canvas = DesignerCanvas(scene)
        self.addCleanup(canvas.deleteLater)
        for key, (title, component, size, _) in WEB_COMPONENTS.items():
            mime = QtCore.QMimeData()
            mime.setData(_PALETTE_MIME, key.encode("ascii"))
            event = QtGui.QDropEvent(QtCore.QPointF(500, 310), QtCore.Qt.CopyAction, mime,
                                     QtCore.Qt.LeftButton, QtCore.Qt.NoModifier)
            canvas.dropEvent(event)
            self.assertTrue(event.isAccepted(), key)
            item = scene.primary_selection()
            self.assertEqual((item["name"], item["w"], item["h"]), (title, *size))
            self.assertEqual(item["style"]["web_component"], component)
        scene.from_dict(scene.to_dict())
        self.assertEqual([w["style"]["web_component"] for w in scene.widgets],
                         [spec[1] for spec in WEB_COMPONENTS.values()])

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
