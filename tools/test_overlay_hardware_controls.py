"""Regression checks for square push buttons and rocker switches."""

import math
import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from PySide6 import QtCore, QtGui, QtTest, QtWidgets

from gremlin.ui.obs_overlay import bindings, model, touch, widgets
from gremlin.ui.obs_overlay.segments import segment_cells


class OverlayHardwareControlTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

    def setUp(self):
        self.scene = model.OverlayScene()
        self.scene.canvas["interactive"] = True
        self.view = QtWidgets.QWidget()
        self.addCleanup(self.view.deleteLater)
        self.view.scene = self.scene
        self.view.page_canvas = self.scene.canvas
        self.view.page_id = self.scene.active_page_id
        self.view.touch_output = True
        self.view.bus = Mock()
        self.handler = touch.OverlayTouchHandler(self.view)

    def test_svg_autopilot_presets_have_independent_feedback_and_output_edges(self):
        for index, (key, effect) in enumerate((("svg_boeing_ap", "stacked"), ("svg_airbus_ap", "window"),
                                                ("svg_garmin_ap", "wide_bar"))):
            item = self.scene.add_widget(key, index * 160, 0)
            self.assertEqual(item["style"]["annunciator_effect"], effect)
            self.assertEqual(model.annunciator_button_mode(item), "momentary")
            item["binding_y"].update(source="custom", custom_name="active")
            item["containers"] = {touch.PRIMARY: [Mock()]}
            point = widgets.widget_rect(item).center()
            with patch.object(touch, "dispatch_widget_output", return_value=True) as dispatch, \
                    patch.object(bindings, "_message_argument", return_value=False) as lamp:
                self.assertTrue(self.handler.press(index, point))
                self.view.bus.poke.assert_called_with(item["id"], (True, False), lock=True)
                lamp.return_value = True
                self.assertTrue(self.handler.release(index, point))
                self.view.bus.poke.assert_called_with(item["id"], (False, True), lock=True)
                self.assertEqual([call.args[2] for call in dispatch.call_args_list], [True, False])
            item["containers"] = {}

    def test_round_power_ring_hit_area_and_fixed_lamp(self):
        item = self.scene.add_widget("svg_power", 0, 0)
        item.update(w=160, h=96)
        self.assertTrue(widgets.widget_contains_point(item, 80, 48))
        self.assertFalse(widgets.widget_contains_point(item, 36, 4))
        self.assertFalse(widgets.widget_contains_point(item, 10, 48))
        self.assertTrue(Path(item["style"]["image_path"]).is_file())
        self.assertFalse(item["style"]["show_label"])
        self.assertFalse(bindings.widget_accepts_touch(model.new_widget("svg_led")))
        self.assertTrue(bindings.widget_accepts_touch(item))

    def test_push_button_stays_square_and_depresses_until_release(self):
        item = self.scene.add_widget("push_button", 10, 10)
        self.assertEqual((item["w"], item["h"]), (72, 72))
        self.assertEqual(item["style"]["fill"], model.PUSH_BUTTON_COLOR_PRESETS["Gray plastic"])
        item["w"] = 100
        item["h"] = 60
        item["label"] = "PUSH"
        self.assertFalse(widgets.widget_contains_point(item, 13, 40))

        point = QtCore.QPointF(60, 40)
        self.assertTrue(self.handler.press(1, point))
        self.view.bus.poke.assert_called_with(item["id"], True, lock=True)
        self.assertTrue(self.handler.release(1))
        self.view.bus.poke.assert_called_with(item["id"], False, lock=True)
        self.view.bus.unlock.assert_called_with(item["id"])

        raised = self.render(item, False)
        depressed = self.render(item, True)
        self.assertNotEqual(raised, depressed)
        self.assertEqual(raised.pixelColor(13, 40).alpha(), 0)
        self.assertGreater(raised.pixelColor(60, 40).alpha(), 0)

    def test_two_and_three_way_rockers_hit_and_latch_in_both_orientations(self):
        for offset, widget_type in enumerate(model.ROCKER_WIDGET_TYPES):
            with self.subTest(widget=widget_type):
                item = self.scene.add_widget(widget_type, 90 * offset, 0)
                positions = model.switch_positions(widget_type)
                self.assertEqual(tuple(item["bindings"]), positions)
                for vertical in (True, False):
                    item["style"]["orientation"] = "vertical" if vertical else "horizontal"
                    for index, position in enumerate(positions):
                        fraction = (index + 0.5) / len(positions)
                        x = item["x"] + item["w"] * (0.5 if vertical else fraction)
                        y = item["h"] * (fraction if vertical else 0.5)
                        self.assertEqual(widgets.value_from_point(item, x, y), position)
                        self.assertTrue(self.handler.press(1, QtCore.QPointF(x, y)))
                        self.assertTrue(self.handler.release(1))
                        self.assertEqual(bindings.read_widget_value(item), position)
                    self.assertNotEqual(self.render(item, positions[0]), self.render(item, positions[-1]))

    def test_landing_gear_lever_latches_and_retains_its_appearance(self):
        item = self.scene.add_widget("landing_gear_lever", 0, 0)
        self.assertEqual(item["name"], "Landing Gear Lever")
        for fraction, position in ((0.25, "off"), (0.75, "on")):
            point = QtCore.QPointF(item["w"] / 2, item["h"] * fraction)
            self.assertEqual(widgets.value_from_point(item, point.x(), point.y()), position)
            self.assertTrue(self.handler.press(1, point))
            self.assertTrue(self.handler.release(1))
            self.assertEqual(bindings.read_widget_value(item), position)
        self.assertNotEqual(self.render(item, "off"), self.render(item, "on"))
        restored = model.OverlayScene()
        restored.from_dict(self.scene.to_dict())
        self.assertTrue(restored.widget_by_id(item["id"])["style"]["aircraft_landing_gear"])

    def test_aircraft_selector_presets_create_bindings_for_every_detent(self):
        for key, (title, base_type, size, style) in model.AIRCRAFT_CONTROL_PRESETS.items():
            with self.subTest(preset=key):
                item = model.new_widget(key)
                self.assertEqual((item["name"], item["type"], item["w"], item["h"]), (title, base_type, *size))
                self.assertEqual(tuple(item["bindings"]), model.switch_positions(item))
                if base_type == "selector_knob":
                    self.assertEqual(model.selector_labels(item["style"]), style["selector_labels"])
                    self.assertEqual(len(item["bindings"]), len(style["selector_labels"]))

    def test_a320_gear_indicator_reads_separate_lamp_inputs(self):
        item = self.scene.add_widget("airbus_gear_indicator", 0, 0)
        self.scene.apply_widget_update(item["id"], led_inputs={
            "left": [{"source": "osc", "osc_address": "/a320/test/unlk"}],
            "right": [{"source": "osc", "osc_address": "/a320/test/down"}],
        })
        for unlocked, locked in ((False, False), (True, False), (False, True), (True, True)):
            values = {"/a320/test/unlk": unlocked, "/a320/test/down": locked}
            with patch.object(bindings, "_message_argument", side_effect=lambda b: values[b["osc_address"]]):
                self.assertEqual(bindings.read_widget_value(item), (unlocked, locked))
        unlk = self.render(item, (True, False))
        downlocked = self.render(item, (False, True))
        self.assertGreater(unlk.pixelColor(18, 21).red(), downlocked.pixelColor(18, 21).red())
        self.assertGreater(downlocked.pixelColor(43, 66).green(), unlk.pixelColor(43, 66).green())

    def test_push_button_holds_and_releases_its_bound_output(self):
        item = self.scene.add_widget("push_button", 0, 0)
        item["binding"].update(source="vjoy", vjoy_id=2, input_id=7)
        point = QtCore.QPointF(36, 36)
        with (
            patch.object(bindings, "binding_is_writable", return_value=True),
            patch.object(touch, "write_button", return_value=True) as output,
        ):
            self.assertTrue(self.handler.press(1, point))
            output.assert_called_once_with(item["binding"], True, target_hwnd=None)
            self.assertTrue(self.handler.release(1))
            output.assert_called_with(item["binding"], False, target_hwnd=None)

    def test_display_button_supports_label_and_separate_pressed_icon(self):
        item = self.scene.add_widget("display_button", 0, 0)
        item["label"] = "NAV"
        with tempfile.TemporaryDirectory() as folder:
            for key, color in (("image_path", "#47f9a3"), ("image_path_on", "#eb79fa")):
                icon = QtGui.QImage(24, 24, QtGui.QImage.Format.Format_ARGB32_Premultiplied)
                icon.fill(QtGui.QColor(color))
                path = str(Path(folder) / f"{key}.png")
                self.assertTrue(icon.save(path))
                item["style"][key] = path
            self.assertEqual(self.render(item, False).pixelColor(40, 30).name(), "#47f9a3")
            self.assertEqual(self.render(item, True).pixelColor(40, 30).name(), "#eb79fa")
            self.assertTrue(self.handler.press(1, QtCore.QPointF(40, 40)))
            self.view.bus.poke.assert_called_with(item["id"], True, lock=True)
            self.assertTrue(self.handler.release(1))
            self.view.bus.poke.assert_called_with(item["id"], False, lock=True)
            restored = model.OverlayScene()
            restored.from_dict(self.scene.to_dict())
            saved = restored.widget_by_id(item["id"])
            self.assertEqual(saved["label"], "NAV")
            self.assertEqual(saved["style"]["image_path_on"], item["style"]["image_path_on"])

    def test_missing_button_artwork_shows_a_placeholder_and_logs_each_path_once(self):
        item = self.scene.add_widget("display_button", 0, 0)
        item["label"] = ""
        unconfigured = self.render(item, False)
        with tempfile.TemporaryDirectory() as folder:
            artwork = Path(folder) / "artwork"
            off_path = artwork / "key.png"
            on_path = artwork / "pressed.svg"
            item["style"].update(image_path=str(off_path), image_path_on=str(on_path))
            with self.assertLogs("system", level="WARNING") as logs:
                placeholder = self.render(item, False)
                self.assertNotEqual(placeholder, unconfigured)
                self.assertEqual(self.render(item, False), placeholder)
                pressed_placeholder = self.render(item, True)
                self.assertEqual(self.render(item, True), pressed_placeholder)
            self.assertEqual(len(logs.records), 2)
            for record, path in zip(logs.records, (off_path, on_path)):
                self.assertIn("Image file not found", record.getMessage())
                self.assertIn(str(path), record.getMessage())

            artwork.mkdir()
            restored = QtGui.QImage(24, 24, QtGui.QImage.Format.Format_ARGB32)
            restored.fill(QtGui.QColor("#47f9a3"))
            self.assertTrue(restored.save(str(off_path)))
            self.assertEqual(self.render(item, False).pixelColor(40, 30).name(), "#47f9a3")
            on_path.write_text(
                '<svg xmlns="http://www.w3.org/2000/svg" width="24" height="24">'
                '<rect width="24" height="24" fill="#eb79fa"/></svg>',
                encoding="utf-8",
            )
            self.assertEqual(self.render(item, True).pixelColor(40, 30).name(), "#eb79fa")

    def test_gps_button_press_and_status_light_are_independent(self):
        item = self.scene.add_widget("gps_button", 0, 0)
        self.assertEqual(item["style"]["fill"], model.GPS_BUTTON_COLOR_PRESETS["Black plastic"])
        self.assertEqual(item["style"]["font_color"], "#ffffff")
        item["w"] = 140
        item["binding_y"].update(source="state", input_type="state", state_name="Enabled")
        with patch.object(bindings, "resolve_overlay_state", return_value=SimpleNamespace(value=True)):
            self.assertEqual(bindings.read_widget_value(item), (False, True))
            self.assertTrue(self.handler.press(1, QtCore.QPointF(10, 25)))
            self.view.bus.poke.assert_called_with(item["id"], (True, True), lock=True)
            self.assertTrue(self.handler.release(1))
            self.view.bus.poke.assert_called_with(item["id"], (False, True), lock=True)
        with patch.object(bindings, "resolve_overlay_state", return_value=SimpleNamespace(value=False)):
            self.assertEqual(bindings.push_button_feedback(item, pressed=True), (True, False))

        raised = self.render(item, (False, True))
        self.assertNotEqual(raised, self.render(item, (True, True)))
        self.assertNotEqual(raised, self.render(item, (False, False)))
        item["style"].update(gps_indicator="dots", gps_indicator_color=model.LED_COLOR_PRESETS["Blue"])
        self.assertNotEqual(raised, self.render(item, (False, True)))
        restored = model.OverlayScene()
        restored.from_dict(self.scene.to_dict())
        saved = restored.widget_by_id(item["id"])
        self.assertEqual(saved["binding_y"]["state_name"], "Enabled")
        self.assertEqual(saved["style"]["gps_indicator"], "dots")
        self.assertEqual(saved["style"]["gps_indicator_color"], model.LED_COLOR_PRESETS["Blue"])
        item["style"]["gps_indicator"] = "none"
        self.assertEqual(self.render(item, (False, True)), self.render(item, (False, False)))

    def test_annunciator_grid_cells_are_separate_saved_widgets(self):
        self.scene.add_widgets(model.annunciator_grid_items(3, 5, 10, 15, sample=True))
        plate, *lamps = self.scene.widgets
        self.assertEqual(len(lamps), 15)
        self.assertEqual(plate["type"], "cockpit_panel")
        self.assertEqual(plate["style"]["panel_screw_style"], "flush")
        self.assertEqual(lamps[0]["label"], "OVER\nTEMP")
        self.assertNotEqual(lamps[0]["style"]["gps_indicator_color"], lamps[2]["style"]["gps_indicator_color"])
        self.assertEqual(len({lamp["id"] for lamp in lamps}), 15)
        self.assertLess(plate["z"], lamps[0]["z"])
        self.scene.apply_widget_update(lamps[0]["id"], binding_y={"source": "osc", "osc_address": "/demo/warning"})
        self.scene.apply_widget_update(lamps[0]["id"], style={"annunciator_button_mode": "toggle"})
        self.assertNotEqual(lamps[1]["binding_y"].get("osc_address"), "/demo/warning")
        restored = model.OverlayScene()
        restored.from_dict(self.scene.to_dict())
        self.assertEqual(restored.widget_by_id(lamps[0]["id"])["binding_y"]["osc_address"], "/demo/warning")
        self.assertEqual(model.annunciator_button_mode(restored.widget_by_id(lamps[0]["id"])), "toggle")
        self.assertEqual(model.annunciator_button_mode(restored.widget_by_id(lamps[1]["id"])), "indicator")
        self.assertEqual(restored.widget_by_id(plate["id"])["style"]["panel_aperture"], plate["style"]["panel_aperture"])
        bare = model.annunciator_grid_items(2, 7, 0, 0, backplate=False)
        self.assertEqual(len(bare), 14)
        self.assertEqual(len({lamp["x"] for lamp in bare}), 7)
        self.assertEqual(len({lamp["y"] for lamp in bare}), 2)

    def test_annunciator_has_separate_press_feedback_and_transition_color(self):
        item = self.scene.add_widget("annunciator_button", 0, 0)
        item["style"]["annunciator_button_mode"] = "momentary"
        item["binding_y"].update(source="osc", osc_address="/demo/gear", transition_values="deploying")
        with patch.object(bindings, "_message_argument", return_value="deploying"):
            self.assertEqual(bindings.read_widget_value(item), (False, model.PUSH_BUTTON_TRANSITION))
            self.assertTrue(self.handler.press(1, QtCore.QPointF(42, 21)))
            self.view.bus.poke.assert_called_with(item["id"], (True, model.PUSH_BUTTON_TRANSITION), lock=True)
            self.assertTrue(self.handler.release(1))
            self.view.bus.poke.assert_called_with(item["id"], (False, model.PUSH_BUTTON_TRANSITION), lock=True)

        # Sample the lens without a glyph covering the test pixel.
        item["style"]["show_label"] = False
        off = self.render(item, (False, False)).pixelColor(18, 20)
        on = self.render(item, (False, True)).pixelColor(18, 20)
        amber = self.render(item, (False, model.PUSH_BUTTON_TRANSITION)).pixelColor(18, 20)
        self.assertGreater(on.red(), off.red())
        self.assertGreater(amber.green(), on.green())

    def test_annunciator_svg_states_and_press_travel(self):
        from gremlin.ui.obs_overlay import images, overlay_window

        item = self.scene.add_widget("annunciator_button", 0, 0)
        item["style"].update(show_label=False, annunciator_button_mode="momentary")
        item["binding_y"].update(source="telemetry", telemetry_address="/demo/lamp")
        with patch.object(images, "render_svg", wraps=images.render_svg) as render_svg:
            for state in ("not-lit", "lit green", "lit amber", "lit red", "lit blue"):
                with self.subTest(state=state), patch.object(bindings, "_message_argument", return_value=state):
                    expected = model.ANNUNCIATOR_COLORS.get(state.split()[-1], False)
                    for pressed in (True, False):
                        value = bindings.push_button_feedback(item, pressed)
                        self.assertEqual(value, (pressed, expected))
                        render_svg.reset_mock()
                        image = self.render(item, value)
                        self.assertEqual([Path(call.args[1]).name for call in render_svg.call_args_list], [
                            "annunciator-lit.svg" if expected else "annunciator-unlit.svg", "annunciator-cover.svg",
                        ])
                        center = image.pixelColor(42, 20)
                        if expected:
                            self.assertLess(abs(center.hue() - QtGui.QColor(expected).hue()), 8)
                        else:
                            self.assertLess(center.saturation(), 20)

        view = overlay_window.OverlayView(self.scene)
        self.addCleanup(view.close)
        with patch.object(overlay_window.time, "monotonic", return_value=0) as clock:
            def position(now, down):
                clock.return_value = now
                return view._lamp_pose(item, (down, True))["_lamp_travel"]

            self.assertEqual(position(0, False), 0)
            self.assertEqual(position(1, True), 0)
            self.assertAlmostEqual(position(1.0225, True), .5)
            self.assertEqual(position(1.050, True), 1)
            self.assertEqual(position(2, False), 1)
            self.assertAlmostEqual(position(2.0475, False), .5)
            self.assertEqual(position(2.100, False), 0)

    def test_annunciator_flash_states_and_colors(self):
        from gremlin.ui.obs_overlay.blink import OverlayBlinkTracker

        item = self.scene.add_widget("svg_annunciator", 0, 0)
        item["style"].update(annunciator_button_mode="momentary", gps_transition_color="#ff9900")
        tracker = OverlayBlinkTracker()
        self.addCleanup(tracker.forget, item["id"])
        states = [(True, "#3366ff"), (False, False), (True, model.PUSH_BUTTON_TRANSITION)]
        for index, trigger in enumerate(("while_pressed", "while_released", "while_transition")):
            item["blink"] = {"enabled": True, trigger: True}
            for i, value in enumerate(states):
                self.assertEqual(tracker.is_active(item, value), i == index)
            with patch("gremlin.ui.obs_overlay.blink.time.monotonic", return_value=10) as clock:
                bright = self.render(item, states[index])
                clock.return_value = 10.3
                self.assertNotEqual(bright, self.render(item, states[index]))
        style = item["style"]
        self.assertEqual(widgets._annunciator_color(style, "#3366ff", True).name(), "#3366ff")
        self.assertEqual(widgets._annunciator_color(style, False, True).name(), style["annunciator_lens"])
        self.assertEqual(widgets._annunciator_color(style, model.PUSH_BUTTON_TRANSITION, True).name(), "#ff9900")
        style["annunciator_flash_color"] = "#dd33ff"
        restored = model.OverlayScene()
        restored.from_dict(self.scene.to_dict())
        saved = restored.widget_by_id(item["id"])
        self.assertTrue(saved["blink"]["while_transition"])
        self.assertEqual(widgets._annunciator_color(saved["style"], True, True).name(), "#dd33ff")
        self.assertEqual(widgets._annunciator_color(saved["style"], True).name(), style["gps_indicator_color"])

    def test_deployment_flashes_only_in_transit(self):
        from gremlin.ui.obs_overlay.blink import OverlayBlinkTracker

        item = self.scene.add_widget("svg_annunciator", 0, 0)
        item["style"].update(annunciator_button_mode="indicator", blink_transition_only=True,
                             annunciator_state_colors={"retracted": "#429cff"})
        item["blink"].update(enabled=True, while_on=True)
        item["binding_y"].update(source="telemetry", telemetry_address="/star-citizen/gear",
                                 telemetry_match="deployed", transition_values="deploying,retracting")
        for value, lit, flashing in (("deploying", 2, True), ("deployed", True, False),
                                     ("retracting", 2, True), ("retracted", "#429cff", False), ("unknown", False, False), (None, False, False)):
            with patch.object(bindings, "_message_argument", return_value=value):
                result = bindings.read_widget_value(item)
                self.assertEqual(result, (False, lit))
                self.assertEqual(OverlayBlinkTracker().is_active(item, result), flashing)

    def test_annunciator_image_sits_above_the_label(self):
        item = self.scene.add_widget("annunciator_button", 0, 0)
        item.update(label="GEAR", w=100, h=70)
        with tempfile.TemporaryDirectory() as folder:
            icon = QtGui.QImage(20, 20, QtGui.QImage.Format.Format_RGB32)
            icon.fill(QtGui.QColor("#ff00ff"))
            path = str(Path(folder) / "gear.png")
            self.assertTrue(icon.save(path))
            item["style"]["image_path"] = path
            image = self.render(item, (False, False))
            # The transparent cover adds a small white highlight over the icon.
            sample = image.pixelColor(50, 23)
            self.assertGreaterEqual(min(sample.red(), sample.blue()), 245)
            self.assertLess(sample.green(), 24)
            self.assertTrue(any(image.pixelColor(x, y).lightness() < 60
                                for x in range(30, 70) for y in range(41, 60)))

    def test_sound_picker_distinguishes_silent_from_inherited(self):
        from gremlin.ui.obs_overlay import button_sounds

        def choose(dialog):
            press, release, other = dialog.findChildren(QtWidgets.QComboBox)
            self.assertEqual(press.currentText(), "Silent")
            press.setCurrentIndex(press.findData("click2.wav"))
            release.setCurrentIndex(1)
            other.setCurrentIndex(0)
            next(b for b in dialog.findChildren(QtWidgets.QPushButton) if b.text() == "Preview").click()
            return 1

        with (
            patch.object(button_sounds.shared_state, "root_path", str(Path(__file__).resolve().parents[1])),
            patch.object(QtWidgets.QDialog, "exec", choose),
            patch.object(button_sounds, "play_sample") as play,
        ):
            result = button_sounds.choose_sounds(self.view, {"pressed": "Press", "released": "Release", "on": "On"},
                                                  {"pressed": "", "on": "missing.wav"}, {})
            play.assert_called_once_with("click2.wav", "overlay-preview")
            self.assertEqual(result, {"pressed": "click2.wav", "released": "", "on": None})

    def test_configurable_annunciator_sound_edges_and_cockpit_mute(self):
        from gremlin.ui.obs_overlay import button_sounds

        item = self.scene.add_widget("annunciator_button", 0, 0)
        item["containers"] = {touch.PRIMARY: [Mock()]}
        item["style"].update(annunciator_button_mode="momentary", cockpit_sound="relay",
                             sound_pressed="click1.wav", sound_on="switch1.wav", sound_off="switch2.wav")
        point = QtCore.QPointF(42, 21)
        config = SimpleNamespace(star_citizen_cockpit_sounds=True, star_citizen_click_sounds={"release": "click4.wav"})
        with (
            patch.object(touch, "dispatch_widget_output", return_value=True),
            patch.object(button_sounds, "Configuration", return_value=config),
            patch.object(button_sounds, "play_sample") as play,
        ):
            def tap():
                self.assertTrue(self.handler.press(1, point))
                self.assertTrue(self.handler.release(1, point))

            tap()
            item["style"]["sound_released"] = ""
            tap()
            item["style"]["annunciator_button_mode"] = "toggle"
            tap()
            tap()
            config.star_citizen_cockpit_sounds = False
            tap()
            self.handler.release_all()
            self.assertEqual([call.args[0] for call in play.call_args_list],
                             ["click1.wav", "click4.wav", "click1.wav", "switch1.wav", "switch2.wav"])

    def test_annunciator_button_modes_emit_their_own_output_edges(self):
        item = self.scene.add_widget("annunciator_button", 0, 0)
        item["containers"] = {touch.PRIMARY: [Mock()]}
        point = QtCore.QPointF(42, 21)
        with patch.object(touch, "dispatch_widget_output", return_value=True) as dispatch:
            self.addCleanup(self.handler.release_all)
            self.assertFalse(self.handler.press(1, point))
            dispatch.assert_not_called()

            item["style"]["annunciator_button_mode"] = "momentary"
            self.assertTrue(self.handler.press(2, point))
            self.assertTrue(self.handler.release(2, point))
            self.assertEqual([call.args[2] for call in dispatch.call_args_list], [True, False])
            dispatch.reset_mock()

            item["style"]["annunciator_button_mode"] = "toggle"
            self.assertTrue(self.handler.press(("browser", 3), point))
            self.handler.release_gesture_source("browser")
            self.assertEqual(bindings.read_widget_value(item), (True, True))
            self.assertEqual([call.args[2] for call in dispatch.call_args_list], [True])
            self.assertTrue(self.handler.press(4, point))
            self.assertTrue(self.handler.release(4, point))
            self.assertEqual(bindings.read_widget_value(item), (False, False))
            self.assertEqual([call.args[2] for call in dispatch.call_args_list], [True, False])

            self.assertTrue(self.handler.press(5, point))
            self.handler.release_all()
            self.assertEqual(bindings.read_widget_value(item), (False, False))
            self.assertEqual([call.args[2] for call in dispatch.call_args_list], [True, False, True, False])

    def test_push_button_has_a_backlit_rectangle_and_stacked_dots(self):
        item = self.scene.add_widget("push_button", 0, 0)
        item["label"] = "AP"
        item["style"].update(gps_indicator="boeing", gps_indicator_color=model.LED_COLOR_PRESETS["Blue"])
        dots = self.render(item, (False, True))
        dim_dots = self.render(item, (False, False))
        for y in (39, 50):
            self.assertNotEqual(dots.pixel(36, y), dim_dots.pixel(36, y))
        self.assertEqual(dots.pixel(36, 44), dim_dots.pixel(36, 44))

        item["style"]["gps_indicator"] = "airbus"
        rectangle = self.render(item, (False, True))
        dim_rectangle = self.render(item, (False, False))
        for x in (26, 36, 46):
            self.assertNotEqual(rectangle.pixel(x, 44), dim_rectangle.pixel(x, 44))
        item["style"]["show_label"] = False
        self.assertEqual(rectangle.pixel(36, 44), self.render(item, (False, True)).pixel(36, 44))

        item["binding_y"].update(source="state", input_type="state", state_name="Armed")
        restored = model.OverlayScene()
        restored.from_dict(self.scene.to_dict())
        saved = restored.widget_by_id(item["id"])
        self.assertEqual(saved["binding_y"]["state_name"], "Armed")
        with patch.object(bindings, "resolve_overlay_state", return_value=SimpleNamespace(value=True)):
            self.assertEqual(bindings.read_widget_value(saved), (False, True))
            self.assertTrue(self.handler.press(1, QtCore.QPointF(36, 36)))
            self.view.bus.poke.assert_called_with(item["id"], (True, True), lock=True)
            self.assertTrue(self.handler.release(1))
            self.view.bus.poke.assert_called_with(item["id"], (False, True), lock=True)

    def test_telemetry_push_button_has_a_separate_transition_color(self):
        item = self.scene.add_widget("gps_button", 0, 0)
        item["style"]["gps_indicator"] = "airbus"
        item["binding_y"].update(source="telemetry", telemetry_address="/star-citizen/gear",
                                 telemetry_argument=1, telemetry_match="deployed",
                                 transition_values="deploying, retracting")
        images = {}
        for value, light in (("retracted", False), ("deployed", True), ("deploying", model.PUSH_BUTTON_TRANSITION),
                             ("retracting", model.PUSH_BUTTON_TRANSITION), (None, False)):
            with patch.object(bindings, "_message_argument", return_value=value):
                result = bindings.push_button_feedback(item, pressed=True)
                self.assertEqual(result, (True, light))
                images[value] = self.render(item, (False, result[1]))
        self.assertEqual(images["retracted"], images[None])
        self.assertEqual(images["deploying"], images["retracting"])
        self.assertNotEqual(images["deployed"], images["deploying"])
        self.assertNotEqual(images["retracted"], images["deploying"])

    def test_backlit_label_color_and_binding(self):
        item = self.scene.add_widget("backlit_label", 0, 0)
        self.assertTrue(bindings.read_widget_value(item))
        self.assertNotEqual(self.render(item, True), self.render(item, False))
        amber = self.render(item, True)
        item["style"]["fill_on"] = "#389bff"
        self.assertNotEqual(amber, self.render(item, True))
        item["style"]["backlight_default"] = False
        self.assertFalse(bindings.read_widget_value(item))
        item["binding"].update(source="state", input_type="state", state_name="Ready")
        with patch.object(bindings, "read_button", return_value=True):
            self.assertTrue(bindings.read_widget_value(item))
            item["binding"]["invert"] = True
            self.assertFalse(bindings.read_widget_value(item))
        self.assertFalse(bindings.widget_accepts_touch(item))

    def test_laser_cut_backlight_changes_the_letters_only(self):
        item = self.scene.add_widget("backlit_label", 0, 0)
        item["style"]["backlight_style"] = "laser"
        item["label"] = "NAV"
        lit = self.render(item, True)
        dim = self.render(item, False)
        self.assertNotEqual(lit, dim)
        self.assertEqual(lit.pixelColor(14, 15), dim.pixelColor(14, 15))
        self.assertEqual(lit.pixelColor(132, 30), dim.pixelColor(132, 30))
        item["style"]["show_label"] = False
        self.assertEqual(self.render(item, True), self.render(item, False))

        restored = model.OverlayScene()
        restored.from_dict(self.scene.to_dict())
        self.assertEqual(restored.widget_by_id(item["id"])["style"]["backlight_style"], "laser")

    def test_segment_display_power_blank_and_received_data(self):
        item = self.scene.add_widget("segment_display", 0, 0)
        item["style"].update(segment_count=4, segment_decimals=2)
        item["binding"].update(source="telemetry", telemetry_address="/flight/heading")
        item["binding_y"].update(source="state", input_type="state", state_name="Avionics")
        state = SimpleNamespace(value=False)
        with (
            patch.object(bindings, "resolve_overlay_state", return_value=state),
            patch.object(bindings, "_message_argument", return_value=None) as argument,
        ):
            off_value = bindings.read_widget_value(item)
            self.assertIsNone(off_value)
            argument.assert_not_called()
            state.value = True
            blank_value = bindings.read_widget_value(item)
            self.assertEqual(blank_value, "")
            argument.return_value = 0
            self.assertEqual(bindings.read_widget_value(item), "0.00")
            argument.return_value = "0019"
            self.assertEqual(bindings.read_widget_value(item), "0019")
            argument.return_value = "NAV"
            lit_value = bindings.read_widget_value(item)
            self.assertEqual(lit_value, "NAV")
        self.assertNotEqual(self.render(item, off_value), self.render(item, blank_value))
        self.assertNotEqual(self.render(item, blank_value), self.render(item, lit_value))
        fourteen = self.render(item, "1234")
        item["style"]["segment_layout"] = "7"
        self.assertNotEqual(fourteen, self.render(item, "1234"))
        item["style"]["fill_on"] = "#ff383d"
        self.assertNotEqual(fourteen, self.render(item, "1234"))
        self.assertFalse(bindings.widget_accepts_touch(item))

        restored = model.OverlayScene()
        restored.from_dict(self.scene.to_dict())
        saved = restored.widget_by_id(item["id"])
        self.assertEqual(saved["style"]["segment_count"], 4)
        self.assertEqual(saved["binding_y"]["state_name"], "Avionics")

    def test_segment_display_packs_decimals_and_preserves_numeric_overflow(self):
        self.assertEqual(segment_cells("12.3", 4), [(" ", False), ("1", False), ("2", True), ("3", False)])
        self.assertEqual(segment_cells("1234", 3), [("-", False)] * 3)
        self.assertEqual(segment_cells("NAV", 4), [("N", False), ("A", False), ("V", False), (" ", False)])

    def test_rocker_conversion_preserves_end_bindings_and_layout_round_trip(self):
        item = self.scene.add_widget("rocker_2way")
        item["bindings"]["off"].update(source="state", input_type="state", state_name="First")
        item["bindings"]["on"].update(source="state", input_type="state", state_name="Second")
        self.assertTrue(self.scene.convert_selected("rocker_3way"))
        self.assertEqual(item["bindings"]["up"]["state_name"], "First")
        self.assertEqual(item["bindings"]["down"]["state_name"], "Second")
        item["style"]["orientation"] = "horizontal"
        restored = model.OverlayScene()
        restored.from_dict(self.scene.to_dict())
        saved = restored.widget_by_id(item["id"])
        self.assertEqual(saved["type"], "rocker_3way")
        self.assertEqual(saved["style"]["orientation"], "horizontal")
        self.assertEqual(saved["bindings"]["up"]["state_name"], "First")

        with patch.object(bindings, "read_button", side_effect=(True, False, False, False)):
            self.assertEqual(bindings.read_widget_value(saved), "up")
            self.assertEqual(bindings.read_widget_value(saved), "up")

    @staticmethod
    def render(item, value):
        image = QtGui.QImage(360, 240, QtGui.QImage.Format.Format_ARGB32_Premultiplied)
        image.fill(QtCore.Qt.GlobalColor.transparent)
        painter = QtGui.QPainter(image)
        widgets.paint_widget(painter, item, value, draw_shadow=False)
        painter.end()
        return image

    def test_endless_knob_rotates_past_a_full_turn_and_pulses_bound_output(self):
        item = self.scene.add_widget("rotary_knob", 0, 0)
        item["bindings"]["cw"].update(source="vjoy", vjoy_id=1, input_id=7)
        item["bindings"]["push"].update(source="vjoy", vjoy_id=1, input_id=8)

        def point(angle):
            radians = math.radians(angle)
            return QtCore.QPointF(50 + math.sin(radians) * 35, 50 - math.cos(radians) * 35)

        with (
            patch.object(bindings, "binding_is_writable", return_value=True),
            patch.object(touch, "binding_is_writable", side_effect=bindings.binding_is_configured),
            patch.object(touch, "write_button", return_value=True) as output,
        ):
            self.assertTrue(self.handler.press(1, point(0)))
            self.assertTrue(self.handler.move(1, point(20)))
            self.assertTrue(self.handler.release(1))
            QtTest.QTest.qWait(85)
            self.assertEqual([call.args[1] for call in output.call_args_list], [True, False])
            self.assertEqual(bindings.rotate_knob(item), 15)
            self.assertTrue(self.handler.press(1, point(0)))
            for angle in (90, 180, 270, 360, 450):
                self.handler.move(1, point(angle))
            self.assertTrue(self.handler.release(1))
            self.handler.release_all()
            self.assertEqual(bindings.rotate_knob(item), 105)

            center = QtCore.QPointF(50, 50)
            self.assertTrue(self.handler.press(2, center))
            self.view.bus.poke.assert_called_with(item["id"], (105, True), lock=True)
            self.assertTrue(self.handler.release(2))
            output.assert_called_with(item["bindings"]["push"], False, target_hwnd=None)

    def test_airbus_rotaries_separate_push_pull_rotation_and_outer_selection(self):
        for kind, outer in (
            ("fcu_speed_knob", ()),
            ("fcu_heading_knob", ()),
            ("fcu_altitude_knob", ("step_100", "step_1000")),
            ("efis_baro_knob", ("unit_inhg", "unit_hpa")),
        ):
            with self.subTest(kind=kind):
                item = self.scene.add_widget(kind, 0, 0)
                self.assertEqual(tuple(item["bindings"]), ("ccw", "cw", "push", "pull", *outer))
                for index, binding in enumerate(item["bindings"].values(), 1):
                    binding.update(source="vjoy", vjoy_id=1, input_id=index)

                center = item["w"] / 2
                with (
                    patch.object(bindings, "binding_is_writable", return_value=True),
                    patch.object(touch, "binding_is_writable", return_value=True),
                    patch.object(touch, "write_button", return_value=True) as output,
                ):
                    initial = outer[0] if outer else ""
                    for offset, pressed, pulled, button in ((-10, True, False, 3), (10, False, True, 4)):
                        self.assertTrue(self.handler.press(1, QtCore.QPointF(center, center + offset)))
                        self.view.bus.poke.assert_called_with(item["id"], (0, pressed, pulled, initial), lock=True)
                        self.assertTrue(self.handler.release(1))
                        self.assertEqual([call.args[1] for call in output.call_args_list[-2:]], [True, False])
                        self.assertEqual(output.call_args.args[0]["input_id"], button)
                    rim = QtCore.QPointF(center, center - item["w"] * 0.28)
                    self.assertTrue(self.handler.press(1, rim, pull=True))
                    self.view.bus.poke.assert_called_with(item["id"], (0, False, True, initial), lock=True)
                    self.assertTrue(self.handler.release(1))
                    self.assertEqual(
                        [(call.args[0]["input_id"], call.args[1]) for call in output.call_args_list[-2:]],
                        [(4, True), (4, False)],
                    )
                    self.assertTrue(self.handler.press(1, rim))
                    self.assertTrue(self.handler.move(1, QtCore.QPointF(center + item["w"] * 0.28, center)))
                    self.assertTrue(self.handler.release(1))
                    self.view.bus.poke.assert_called_with(item["id"], (90, False, False, initial), lock=True)
                    self.assertEqual(output.call_args.args[0]["input_id"], 2)
                    self.handler.release_all()
                    if outer:
                        self.assertTrue(self.handler.press(1, QtCore.QPointF(center + item["w"] * 0.42, center)))
                        self.assertTrue(self.handler.release(1))
                        self.view.bus.poke.assert_called_with(item["id"], (90, False, False, outer[1]), lock=True)
                        self.assertEqual(output.call_args.args[0]["input_id"], 6)
                self.assertNotEqual(self.render(item, (0, True, False, initial)), self.render(item, (0, False, True, initial)))
                self.scene.remove_selected()

    def test_thumbwheel_can_rotate_center_and_press_in_either_orientation(self):
        for orientation in ("vertical", "horizontal"):
            with self.subTest(orientation=orientation):
                item = self.scene.add_widget("thumbwheel", 0, 0)
                if orientation == "horizontal":
                    item["w"], item["h"] = item["h"], item["w"]
                item["style"].update(orientation=orientation, thumbwheel_press=True, thumbwheel_self_center=True)
                for index, binding in enumerate(item["bindings"].values(), 1):
                    binding.update(source="vjoy", vjoy_id=1, input_id=index)

                def point(travel):
                    if orientation == "horizontal":
                        return QtCore.QPointF(item["w"] * travel, item["h"] / 2)
                    return QtCore.QPointF(item["w"] / 2, item["h"] * (1 - travel))

                with (
                    patch.object(bindings, "binding_is_writable", return_value=True),
                    patch.object(touch, "binding_is_writable", return_value=True),
                    patch.object(touch, "write_button", return_value=True) as output,
                ):
                    self.assertTrue(self.handler.press(1, point(0.34)))
                    self.assertTrue(self.handler.move(1, point(0.51)))
                    self.view.bus.poke.assert_called_with(item["id"], (15, False), lock=True)
                    self.assertTrue(self.handler.release(1))
                    self.view.bus.poke.assert_called_with(item["id"], (0, False), lock=True)
                    QtTest.QTest.qWait(90)
                    self.assertTrue(self.handler.press(2, point(0.5)))
                    self.view.bus.poke.assert_called_with(item["id"], (0, True), lock=True)
                    self.assertTrue(self.handler.release(2))
                    self.assertEqual([(call.args[0]["input_id"], call.args[1]) for call in output.call_args_list],
                                     [(2, True), (2, False), (3, True), (3, False)])
                    item["style"].update(thumbwheel_press=False, thumbwheel_self_center=False)
                    output.reset_mock()
                    self.assertTrue(self.handler.press(3, point(0.5)))
                    output.assert_not_called()
                    self.assertTrue(self.handler.move(3, point(0.33)))
                    self.assertTrue(self.handler.release(3))
                    self.view.bus.poke.assert_called_with(item["id"], (345, False), lock=True)
                    self.handler.release_all()
                item["style"]["thumbwheel_press"] = True
                self.assertNotEqual(self.render(item, (0, False)), self.render(item, (0, True)))
                restored = model.OverlayScene()
                restored.from_dict(self.scene.to_dict())
                saved = restored.widget_by_id(item["id"])
                self.assertEqual(saved["style"]["orientation"], orientation)
                self.assertEqual(saved["bindings"]["push"]["input_id"], 3)
                self.scene.remove_selected()

    def test_boeing_heading_has_five_independent_bank_limits(self):
        item = self.scene.add_widget("boeing_heading_knob", 0, 0)
        positions = ("bank_10", "bank_15", "bank_20", "bank_25", "bank_30")
        self.assertEqual(tuple(item["bindings"]), ("ccw", "cw", *positions))
        center = item["w"] / 2

        def point(degrees, radius):
            angle = math.radians(degrees)
            return QtCore.QPointF(center + math.sin(angle) * radius, center - math.cos(angle) * radius)

        for index, binding in enumerate(item["bindings"].values(), 1):
            binding.update(source="vjoy", vjoy_id=1, input_id=index)
        with (
            patch.object(bindings, "binding_is_writable", return_value=True),
            patch.object(touch, "binding_is_writable", return_value=True),
            patch.object(touch, "write_button", return_value=True) as output,
        ):
            for index, (angle, position) in enumerate(zip((-105, -52.5, 0, 52.5, 105), positions), 3):
                self.assertTrue(self.handler.press(1, point(angle, center * 0.8)))
                self.assertTrue(self.handler.release(1))
                self.view.bus.poke.assert_called_with(item["id"], (0, False, False, position), lock=True)
                self.assertEqual(
                    [(call.args[0]["input_id"], call.args[1]) for call in output.call_args_list[-2:]],
                    [(index, True), (index, False)],
                )
            self.assertTrue(self.handler.press(1, point(0, center * 0.45)))
            self.assertTrue(self.handler.move(1, point(20, center * 0.45)))
            self.assertTrue(self.handler.release(1))
            self.view.bus.poke.assert_called_with(item["id"], (15, False, False, "bank_30"), lock=True)
            self.assertEqual(output.call_args.args[0]["input_id"], 2)
            self.handler.release_all()
        self.assertNotEqual(self.render(item, (0, False, False, "bank_10")),
                            self.render(item, (0, False, False, "bank_30")))
        item["binding_y"].update(source="telemetry", telemetry_address="/msfs/bank-limit", telemetry_argument=1)
        with patch.object(bindings, "_message_argument", return_value=3):
            self.assertEqual(bindings.read_widget_value(item)[3], "bank_25")
        restored = model.OverlayScene()
        restored.from_dict(self.scene.to_dict())
        self.assertEqual(restored.widget_by_id(item["id"])["bindings"]["bank_30"]["input_id"], 7)

    def test_boeing_vertical_speed_wheel_uses_vertical_detents(self):
        item = self.scene.add_widget("boeing_vs_wheel", 0, 0)
        item["bindings"]["cw"].update(source="vjoy", vjoy_id=1, input_id=1)
        item["bindings"]["ccw"].update(source="vjoy", vjoy_id=1, input_id=2)
        with (
            patch.object(bindings, "binding_is_writable", return_value=True),
            patch.object(touch, "binding_is_writable", return_value=True),
            patch.object(touch, "write_button", return_value=True) as output,
        ):
            start = QtCore.QPointF(36, 66)
            self.assertTrue(self.handler.press(1, start))
            self.assertTrue(self.handler.move(1, QtCore.QPointF(47, 66)))
            output.assert_not_called()
            self.assertTrue(self.handler.move(1, QtCore.QPointF(47, 46)))
            self.assertTrue(self.handler.release(1))
            self.view.bus.poke.assert_called_with(item["id"], (15, False), lock=True)
            self.handler.release_all()
            self.assertTrue(self.handler.press(2, start))
            self.assertTrue(self.handler.move(2, QtCore.QPointF(36, 86)))
            self.assertTrue(self.handler.release(2))
            self.view.bus.poke.assert_called_with(item["id"], (0, False), lock=True)
            self.handler.release_all()
            self.assertEqual([(call.args[0]["input_id"], call.args[1]) for call in output.call_args_list],
                             [(1, True), (1, False), (2, True), (2, False)])
        self.assertNotEqual(self.render(item, (0, False)), self.render(item, (15, False)))

    def test_airbus_outer_selectors_can_follow_telemetry_without_changing_outputs(self):
        for kind, address, positions in (
            ("fcu_altitude_knob", "/msfs/custom/altitude-scale", ("step_100", "step_1000")),
            ("efis_baro_knob", "/msfs/custom/baro-units", ("unit_inhg", "unit_hpa")),
        ):
            with self.subTest(kind=kind):
                item = self.scene.add_widget(kind, 0, 0)
                item["bindings"][positions[1]].update(source="vjoy", vjoy_id=1, input_id=5)
                item["binding_y"].update(source="telemetry", telemetry_address=address, telemetry_argument=1)
                for value, expected in ((1, positions[1]), (42, positions[1]), (0, positions[0])):
                    with patch.object(bindings, "_message_argument", return_value=value):
                        self.assertEqual(bindings.read_widget_value(item)[3], expected)
                self.assertEqual(item["bindings"][positions[1]]["input_id"], 5)

    def test_airbus_range_selects_and_pulses_each_detent(self):
        item = self.scene.add_widget("efis_range_knob", 0, 0)
        self.assertEqual(model.selector_labels(item["style"], item["type"]), ("10", "20", "40", "80", "160", "320"))
        center = item["w"] / 2
        with (
            patch.object(bindings, "binding_is_writable", return_value=True),
            patch.object(touch, "binding_is_writable", return_value=True),
            patch.object(touch, "write_button", return_value=True) as output,
        ):
            for index, position in enumerate(model.switch_positions(item)):
                angle = math.radians(-135 + 54 * index)
                point = QtCore.QPointF(center + 62 * math.sin(angle), center - 62 * math.cos(angle))
                item["bindings"][position].update(source="vjoy", vjoy_id=1, input_id=index + 1)
                self.assertTrue(self.handler.press(1, point))
                self.assertTrue(self.handler.release(1))
                self.assertEqual(bindings.read_widget_value(item), position)
                QtTest.QTest.qWait(90)
                self.assertEqual([call.args[1] for call in output.call_args_list[-2:]], [True, False])
                self.assertEqual(output.call_args.args[0]["input_id"], index + 1)

    def test_mouse_wheel_pulses_the_hovered_encoder_shaft(self):
        item = self.scene.add_widget("dual_shaft_knob", 0, 0)
        for index, slot in enumerate(("outer_cw", "inner_ccw", "push"), 1):
            item["bindings"][slot].update(source="vjoy", vjoy_id=1, input_id=index)
        center = QtCore.QPointF(item["w"] / 2, item["h"] / 2)
        rim = QtCore.QPointF(center.x(), item["h"] * 0.1)

        with (
            patch.object(bindings, "binding_is_writable", side_effect=bindings.binding_is_configured),
            patch.object(touch, "binding_is_writable", side_effect=bindings.binding_is_configured),
            patch.object(touch, "write_button", return_value=True) as output,
        ):
            self.assertTrue(self.handler.wheel(rim, 2))
            self.assertTrue(self.handler.wheel(center, -1))
            self.view.bus.poke.assert_called_with(item["id"], (30, 345, False, "inner"), lock=False)
            QtTest.QTest.qWait(285)
            self.assertEqual(
                [(call.args[0]["input_id"], call.args[1]) for call in output.call_args_list],
                [(1, True), (1, False), (1, True), (1, False), (2, True), (2, False)],
            )
            self.scene.canvas["interactive"] = False
            self.assertFalse(self.handler.wheel(center, 1))
            self.assertEqual(bindings.rotate_knob(item, shaft="inner"), 345)

    def test_mouse_wheel_steps_selector_without_wrapping(self):
        item = self.scene.add_widget("selector_knob", 0, 0)
        center = QtCore.QPointF(item["w"] / 2, item["h"] / 2)
        self.assertFalse(self.handler.wheel(center, -1))
        self.assertTrue(self.handler.wheel(center, 2))
        self.assertEqual(bindings.read_widget_value(item), "position_3")
        self.assertFalse(self.handler.wheel(center, 1))
        self.assertTrue(self.handler.wheel(center, -1))
        self.assertEqual(bindings.read_widget_value(item), "position_2")

    def test_dual_shaft_knob_keeps_the_starting_ring_and_pushes_separately(self):
        item = self.scene.add_widget("dual_shaft_knob", 0, 0)
        self.assertEqual(tuple(item["bindings"]), ("outer_ccw", "outer_cw", "inner_ccw", "inner_cw", "push"))
        for index, binding in enumerate(item["bindings"].values(), 1):
            binding.update(source="vjoy", vjoy_id=1, input_id=index)

        def point(radius, angle=0):
            center = item["w"] / 2
            length = item["w"] * radius
            radians = math.radians(angle)
            return QtCore.QPointF(center + math.sin(radians) * length, center - math.cos(radians) * length)

        with (
            patch.object(bindings, "binding_is_writable", return_value=True),
            patch.object(touch, "binding_is_writable", return_value=True),
            patch.object(touch, "write_button", return_value=True) as output,
        ):
            self.assertFalse(self.handler.press(1, QtCore.QPointF(4, 4)))
            self.assertTrue(self.handler.press(1, point(0.4)))
            self.assertTrue(self.handler.move(1, point(0.22, 20)))
            self.view.bus.poke.assert_called_with(item["id"], (15, 0, False, "outer"), lock=True)
            self.assertTrue(self.handler.release(1))
            QtTest.QTest.qWait(90)

            self.assertTrue(self.handler.press(2, point(0.22)))
            self.assertTrue(self.handler.move(2, point(0.4, -20)))
            self.view.bus.poke.assert_called_with(item["id"], (15, 345, False, "inner"), lock=True)
            self.assertTrue(self.handler.release(2))
            QtTest.QTest.qWait(90)

            self.assertTrue(self.handler.press(3, point(0)))
            self.view.bus.poke.assert_called_with(item["id"], (15, 345, True, ""), lock=True)
            self.assertTrue(self.handler.release(3))
            self.assertEqual(
                [(call.args[0]["input_id"], call.args[1]) for call in output.call_args_list],
                [(2, True), (2, False), (3, True), (3, False), (5, True), (5, False)],
            )

        self.assertNotEqual(self.render(item, (15, 345, False, "outer")), self.render(item, (15, 345, False, "inner")))
        self.assertNotEqual(self.render(item, (15, 345, False, "")), self.render(item, (15, 345, True, "")))
        restored = model.OverlayScene()
        restored.from_dict(self.scene.to_dict())
        self.assertEqual(restored.widget_by_id(item["id"])["bindings"]["inner_ccw"]["input_id"], 3)

    def test_selector_uses_custom_detents_and_panel_goes_behind_it(self):
        item = self.scene.add_widget("selector_knob", 0, 0)
        labels = ["OFF", "AUX", "NAV", "APP", "TEST"]
        self.scene.apply_widget_update(item["id"], style={"selector_labels": labels})
        self.assertEqual(len(item["bindings"]), 5)
        point = QtCore.QPointF(75, 10)
        self.assertEqual(widgets.value_from_point(item, point.x(), point.y()), "position_3")
        panel = self.scene.add_widget("cockpit_panel", 0, 0)
        self.assertLess(panel["z"], item["z"])
        self.assertTrue(self.handler.press(1, point))
        self.assertTrue(self.handler.release(1))
        self.assertEqual(bindings.read_widget_value(item), "position_3")
        restored = model.OverlayScene()
        restored.from_dict(self.scene.to_dict())
        saved = restored.widget_by_id(item["id"])
        self.assertEqual(model.selector_labels(saved["style"]), tuple(labels))
        self.assertEqual(len(saved["bindings"]), 5)

    def test_hardware_finishes_render_differently(self):
        for widget_type, value in (
            ("led", (True,)), ("push_button", True), ("rocker_2way", "on"), ("metal_rocker", "on"),
            ("rotary_knob", (30, False)), ("selector_knob", "position_1"), ("cockpit_panel", None),
        ):
            with self.subTest(widget=widget_type):
                item = model.new_widget(widget_type, 5, 5)
                item["style"]["hardware_style"] = "retro"
                retro = self.render(item, value)
                item["style"]["hardware_style"] = "modern"
                self.assertNotEqual(self.render(item, value), retro)

    def test_a320_panel_has_four_recesses_and_can_hide_the_screw_heads(self):
        knob = self.scene.add_widget("fcu_heading_knob", 100, 40)
        panel = self.scene.add_widget("airbus_recessed_panel", 0, 0)
        self.assertEqual(panel["type"], "cockpit_panel")
        self.assertLess(panel["z"], knob["z"])
        panel.update(w=320, h=200)
        with_screws = self.render(panel, None)
        self.scene.apply_widget_update(panel["id"], style={"panel_screws": False})
        empty_recesses = self.render(panel, None)
        raised = model.new_widget("cockpit_panel", 0, 0)
        raised.update(w=320, h=200)
        raised["style"].update(fill=panel["style"]["fill"], panel_screws=False)
        plain = self.render(raised, None)
        for x, y in ((24, 23), (292, 23), (292, 170), (24, 170)):
            self.assertNotEqual(with_screws.pixelColor(x, y), empty_recesses.pixelColor(x, y))
            self.assertNotEqual(empty_recesses.pixelColor(x, y), plain.pixelColor(x, y))
        self.assertEqual(empty_recesses.pixelColor(160, 100), plain.pixelColor(160, 100))
        restored = model.OverlayScene()
        restored.from_dict(self.scene.to_dict())
        saved = restored.widget_by_id(panel["id"])
        self.assertEqual(saved["style"]["panel_screw_style"], "recessed")
        self.assertFalse(saved["style"]["panel_screws"])
