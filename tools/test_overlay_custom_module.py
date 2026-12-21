import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

from PySide6 import QtCore, QtWidgets

from gremlin.event_handler import Event, EventListener
from gremlin.input_types import InputType
from gremlin.telemetry import TelemetrySource
from gremlin.ui.obs_overlay.bindings import read_widget_value, widget_is_live_visible
from gremlin.ui.obs_overlay.custom_modules import OverlayModuleRuntime
from gremlin.ui.obs_overlay.model import OverlayScene, new_widget
from gremlin.ui.obs_overlay.overlay_package import export_package, read_package
from gremlin.ui.obs_overlay.overlay_window import OverlayView

SCRIPT = """
from gremlin.overlay_api import on_input, on_start, on_telemetry

@on_start
def setup(ctx):
    ctx.page.widget("Alert").hide()

@on_telemetry("/overlay_module_test/reading")
def changed(ctx, value):
    ctx.publish("reading", value)
    ctx.page.widget("Dial").set_range(0, 120)
    ctx.page.widget("Dial").update(style={"gauge": {"caption": "LOAD"}})
    ctx.find_page("Second page").widget("Alert").update(label=str(value))

@on_input(input_type="JoystickButton", identifier=3)
def trigger(ctx, event):
    if event.is_pressed:
        ctx.page.widget("Alert").show()
"""


class CustomOverlayModuleTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

    def setUp(self):
        temp = self.enterContext(TemporaryDirectory())
        self.directory = Path(temp)
        self.path = self.directory / "panel.py"
        self.scene = OverlayScene()
        self.runtime = self.scene.custom_modules = OverlayModuleRuntime(self.scene)
        self.addCleanup(self.runtime.stop)
        self.scene.canvas["custom_module_path"] = str(self.path)
        self.approved = [str(self.path.resolve())]
        config = SimpleNamespace(_get_data=lambda key, default: self.approved)
        self.enterContext(patch("gremlin.ui.obs_overlay.custom_modules.gremlin.config.Configuration", return_value=config))

    def test_annunciator_callback_returns_color_or_falls_back_to_the_binding(self):
        from gremlin.ui.obs_overlay.bindings import push_button_feedback

        self.path.write_text("""
from gremlin.overlay_api import on_annunciator_color

@on_annunciator_color("Fuel")
def lamp(ctx, state, pressed):
    if state == "on" and pressed:
        return "#38FF8D"
    return None
""", encoding="utf-8")
        lamp = self.scene.add_widget("svg_annunciator")
        lamp["name"] = "Fuel"
        lamp["style"]["annunciator_button_mode"] = "momentary"
        self.runtime.start()
        item = self.scene.live_widget(lamp)
        self.assertEqual(push_button_feedback(item, pressed=True), (True, "#38ff8d"))
        self.assertEqual(push_button_feedback(item, pressed=False), (False, False))
        self.runtime.stop()
        self.assertEqual(push_button_feedback(lamp, pressed=True), (True, True))

    def test_live_callbacks_bindings_and_style_are_page_scoped(self):
        self.path.write_text(SCRIPT, encoding="utf-8")
        dial = new_widget("custom_gauge")
        dial["name"] = "Dial"
        dial["style"]["gauge"]["needles"][0]["binding"].update(source="custom", custom_name="reading")
        alert = new_widget("label")
        alert["name"] = "Alert"
        self.scene.add_widgets([dial, alert])
        first = self.scene.active_page()
        self.scene.add_page("Second page")
        self.scene.add_widgets([alert, dial])
        second = self.scene.active_page()
        source = TelemetrySource("overlay_module_test")
        self.addCleanup(source.clear)
        source.publish_frame({"reading": (42,)})
        self.runtime.start()

        gauge, warning = first["widgets"]
        self.assertFalse(widget_is_live_visible(self.scene.live_widget(warning, first["id"])))
        actual = self.scene.live_widget(gauge, first["id"])
        self.assertEqual(read_widget_value(actual), (42,))
        self.assertEqual(actual["style"]["gauge"]["scale_max"], 120)
        self.assertEqual(actual["style"]["gauge"]["caption"], "LOAD")
        second_warning, second_gauge = second["widgets"]
        self.assertEqual(self.scene.live_widget(second_warning, second["id"])["label"], "42")
        self.assertEqual(read_widget_value(self.scene.live_widget(second_gauge, second["id"])), (None,))

        source.publish_frame({"reading": (88,)})
        self.app.processEvents()
        self.assertEqual(read_widget_value(self.scene.live_widget(gauge, first["id"])), (88,))
        for identifier, expected in ((2, False), (3, True)):
            EventListener().joystick_event.emit(Event(InputType.JoystickButton, identifier, None, is_pressed=True))
            self.app.processEvents()
            self.assertEqual(widget_is_live_visible(self.scene.live_widget(warning, first["id"])), expected)

        self.runtime.stop()
        self.assertIs(self.scene.live_widget(gauge, first["id"]), gauge)
        self.assertNotEqual(gauge["style"]["gauge"]["scale_max"], 120)
        self.assertEqual(read_widget_value(gauge), (None,))
        self.assertTrue(warning["visible"])

    def test_missing_unapproved_and_invalid_files_do_not_execute(self):
        page_id = self.scene.active_page_id
        with self.assertLogs("system", level="ERROR"):
            self.runtime.start()
        self.assertIn("missing", self.runtime.status[page_id])
        self.path.write_text("raise RuntimeError('script ran')", encoding="utf-8")
        self.approved.clear()
        with self.assertLogs("system", level="ERROR"):
            self.runtime.start()
        self.assertIn("approve", self.runtime.status[page_id])
        self.approved.append(str(self.path.resolve()))
        with self.assertLogs("system", level="ERROR"):
            self.runtime.start()
        self.assertIn("script ran", self.runtime.status[page_id])

    def test_profile_keeps_assignment_and_shared_layouts_remove_it(self):
        snapshot = self.scene.to_dict()
        restored = OverlayScene()
        restored.from_dict(snapshot)
        self.assertEqual(restored.canvas["custom_module_path"], str(self.path))
        imported = OverlayScene()
        imported.import_layout(snapshot, replace=False)
        self.assertFalse(imported.canvas["custom_module_path"])
        package = self.directory / "shared.gexoverlay"
        export_package(self.scene, package)
        layout, _ = read_package(package)
        self.assertNotIn("custom_module_path", layout["pages"][0]["canvas"])

    def test_web_button_requires_release_on_the_same_widget_and_can_link(self):
        self.path.write_text(
            "from gremlin.overlay_api import on_start, on_widget_click\n"
            "@on_start\n"
            "def start(ctx):\n"
            "    ctx.page.widget('Details').link_to('Second page')\n"
            "@on_widget_click('Action')\n"
            "def clicked(ctx):\n"
            "    ctx.page.widget('Status').update(label='clicked')\n",
            encoding="utf-8",
        )
        scene = self.scene
        scene.set_page_output_mode("websocket")
        scene.canvas["interactive"] = True
        action = new_widget("button", 0, 0)
        action["name"] = "Action"
        details = new_widget("button", 130, 0)
        details["name"] = "Details"
        status = new_widget("label", 0, 150)
        status["name"] = "Status"
        scene.add_widgets([action, details, status])
        home = scene.active_page()
        destination = scene.add_page("Second page", output_mode="websocket")
        self.runtime.start()
        view = OverlayView(scene, touch_output=True, page_id=home["id"])
        self.addCleanup(view.detach_from_scene)
        touch = view._touch
        first, link, message = home["widgets"]
        point = QtCore.QPointF(first["x"] + 5, first["y"] + 5)
        self.assertTrue(touch.press(1, point))
        self.assertTrue(touch.release(1))
        self.assertNotEqual(scene.live_widget(message, home["id"])["label"], "clicked")
        self.assertTrue(touch.press(1, point))
        self.assertTrue(touch.release(1, QtCore.QPointF(600, 400)))
        self.assertNotEqual(scene.live_widget(message, home["id"])["label"], "clicked")
        self.assertTrue(touch.press(1, point))
        self.assertTrue(touch.release(1, point))
        self.assertEqual(scene.live_widget(message, home["id"])["label"], "clicked")
        self.assertEqual(scene.live_widget(link, home["id"])["style"]["web_target_page_id"], destination["id"])

    def test_widget_state_bindings_gate_web_input_and_can_be_replaced_by_scripts(self):
        from gremlin.ui.obs_overlay.custom_modules import Context

        self.path.write_text(
            "from gremlin.overlay_api import on_widget_click\n"
            "@on_widget_click('Action')\n"
            "def clicked(ctx):\n"
            "    ctx.page.widget('Action').update(label='clicked')\n",
            encoding="utf-8",
        )
        scene = self.scene
        scene.set_page_output_mode("websocket")
        scene.canvas["interactive"] = True
        scene.add_widgets([new_widget("button", 0, 0)])
        page = scene.active_page()
        item = page["widgets"][0]
        enabled = {"source": "custom", "custom_name": "ready"}
        visible = {"source": "custom", "custom_name": "hide", "invert": True}
        scene.apply_widget_update(item["id"], name="Action", enabled_binding=enabled, visibility_binding=visible)
        restored = OverlayScene()
        restored.from_dict(scene.to_dict())
        self.assertEqual(restored.widget_by_id(item["id"])["enabled_binding"], item["enabled_binding"])
        self.assertEqual(restored.widget_by_id(item["id"])["visibility_binding"], item["visibility_binding"])

        self.runtime.start()
        ctx = Context(self.runtime, page)
        action = ctx.page.widget("Action")
        action.show()
        ctx.publish("ready", False)
        ctx.publish("hide", False)
        self.assertFalse(action.enabled)
        self.assertTrue(action.visible)

        view = OverlayView(scene, touch_output=True, page_id=page["id"])
        self.addCleanup(view.detach_from_scene)
        view.attach_bus()
        point = QtCore.QPointF(5, 5)
        self.assertFalse(view._touch.press(1, point))
        ctx.publish("ready", True)
        self.assertTrue(action.enabled)
        view.bus.refresh()
        self.assertTrue(view._touch.press(1, point))
        ctx.publish("ready", False)
        view.bus.refresh()
        self.assertFalse(view._touch.release(1, point))
        self.assertNotEqual(self.runtime.widget(page["id"], item["id"])["label"], "clicked")

        ctx.publish("hide", True)
        self.assertFalse(action.visible)
        action.update(enabled_binding=None, visibility_binding={"source": "custom", "custom_name": "show"})
        self.assertTrue(action.enabled)
        self.assertFalse(action.visible)
        copy_of_binding = action.visibility_binding
        copy_of_binding["invert"] = True
        self.assertFalse(action.visibility_binding["invert"])
        ctx.publish("show", True)
        self.assertTrue(view._touch.press(1, point))
        self.assertTrue(view._touch.release(1, point))
        self.assertEqual(self.runtime.widget(page["id"], item["id"])["label"], "clicked")
        self.assertEqual(item["visibility_binding"]["custom_name"], "hide")

    def test_web_fader_and_rocker_send_values_to_the_module(self):
        self.path.write_text(
            "from gremlin.overlay_api import on_widget_change\n"
            "@on_widget_change('Setpoint')\n"
            "def fader(ctx, value):\n"
            "    ctx.publish('setpoint', value)\n"
            "@on_widget_change('Units')\n"
            "def rocker(ctx, value):\n"
            "    ctx.publish('units', value)\n",
            encoding="utf-8",
        )
        scene = self.scene
        scene.set_page_output_mode("websocket")
        scene.canvas["interactive"] = True
        fader = new_widget("axis_fader", 0, 0)
        fader.update(name="Setpoint", w=200, h=44)
        fader["style"]["orientation"] = "horizontal"
        rocker = new_widget("rocker_2way", 0, 80)
        rocker.update(name="Units", w=200, h=44)
        rocker["style"]["orientation"] = "horizontal"
        scene.add_widgets([fader, rocker])
        page_id = scene.active_page_id
        self.runtime.start()
        view = OverlayView(scene, touch_output=True, page_id=page_id)
        self.addCleanup(view.detach_from_scene)
        touch = view._touch
        left = QtCore.QPointF(4, 20)
        right = QtCore.QPointF(196, 20)
        with patch("gremlin.ui.obs_overlay.touch.write_axis") as write_axis, patch(
            "gremlin.ui.obs_overlay.touch.write_switch_position"
        ) as write_switch:
            self.assertTrue(touch.press(1, left))
            self.assertLess(self.runtime.values[page_id]["setpoint"], 0)
            self.assertTrue(touch.move(1, right))
            self.assertGreater(self.runtime.values[page_id]["setpoint"], 0)
            self.assertTrue(touch.release(1, right))
            for x, expected in ((8, "off"), (190, "on")):
                position = QtCore.QPointF(x, 100)
                self.assertTrue(touch.press(2, position))
                self.assertTrue(touch.release(2, position))
                self.assertEqual(self.runtime.values[page_id]["units"], expected)
            write_axis.assert_not_called()
            write_switch.assert_not_called()
