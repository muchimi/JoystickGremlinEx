import unittest
from types import SimpleNamespace
from unittest.mock import patch

from PySide6 import QtGui, QtWidgets

from gremlin.ui.obs_overlay import bindings, graph_track
from gremlin.ui.obs_overlay.bindings import read_widget_value, widget_accepts_touch
from gremlin.ui.obs_overlay.graph_track import HistoryOverlayTracker, HistoryReading
from gremlin.ui.obs_overlay.model import OverlayScene, default_stat_entry, meter_poll_interval_ms, new_widget
from gremlin.ui.obs_overlay.sys_stats import ManualCounterTracker
from gremlin.ui.obs_overlay.widgets import paint_widget


class OverlayHistoryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

    def test_live_value_and_bounded_samples_with_gaps(self):
        item = new_widget("history")
        item["style"].update(history_points=3, poll_interval_ms=1000)
        item["binding"].update(source="telemetry", telemetry_address="/test/load", telemetry_argument=2)
        tracker = HistoryOverlayTracker()
        self.addCleanup(tracker.retain, set())
        time = self.enterContext(patch.object(graph_track, "time", SimpleNamespace(monotonic=lambda: 0)))
        numbers = self.enterContext(patch("gremlin.ui.obs_overlay.bindings._message_argument", return_value=32))
        self.assertEqual(read_widget_value(item), HistoryReading(32, (32,)))
        numbers.return_value = 47
        time.monotonic = lambda: 0.5
        self.assertEqual(read_widget_value(item), HistoryReading(47, (32,)))
        time.monotonic = lambda: 1
        self.assertEqual(read_widget_value(item), HistoryReading(47, (32, 47)))
        numbers.return_value = 63
        time.monotonic = lambda: 3
        self.assertEqual(read_widget_value(item), HistoryReading(63, (47, None, 63)))
        numbers.return_value = "unavailable"
        time.monotonic = lambda: 4
        self.assertEqual(read_widget_value(item), HistoryReading(None, (None, 63, None)))
        item["binding"]["telemetry_address"] = "/test/other"
        numbers.return_value = 5
        self.assertEqual(read_widget_value(item), HistoryReading(5, (5,)))
        item["style"]["poll_interval_ms"] = 250
        self.assertEqual(read_widget_value(item), HistoryReading(5, (5,)))
        numbers.return_value = 12
        time.monotonic = lambda: 4.25
        self.assertEqual(read_widget_value(item), HistoryReading(12, (5, 12)))

    def test_settings_save_and_trend_changes_render(self):
        scene = OverlayScene()
        item = new_widget("history", 0, 0)
        item["binding"].update(source="vjoy", input_id=1, vjoy_id=1)
        item["style"].update(history_points=12, history_trend=True, unit="%", poll_interval_ms=250)
        scene.add_widgets([item])
        loaded = OverlayScene()
        loaded.from_dict(scene.to_dict())
        item = loaded.widgets[0]
        self.assertFalse(widget_accepts_touch(item))
        self.assertEqual(item["style"]["history_points"], 12)
        self.assertEqual(item["style"]["unit"], "%")
        self.assertEqual(meter_poll_interval_ms(item), 250)
        self.assertTrue(item["style"]["history_trend"])

        def render():
            image = QtGui.QImage(item["w"], item["h"], QtGui.QImage.Format.Format_ARGB32)
            image.fill(0)
            painter = QtGui.QPainter(image)
            paint_widget(painter, item, HistoryReading(73, (29, 21, None, 51, 42, 73)))
            painter.end()
            return image

        with_trend = render()
        item["style"]["history_trend"] = False
        without_trend = render()
        self.assertNotEqual(with_trend, without_trend)
        self.assertNotEqual(without_trend.pixelColor(item["w"] - 12, 26).alpha(), 0)

    def test_meters_poll_independently_and_only_hardware_changes_provider_cadence(self):
        gauge = new_widget("custom_gauge")
        gauge["style"]["gauge"]["needles"][0]["binding"].update(
            source="telemetry", telemetry_address="/hardware/cpu/utilization"
        )
        counter = new_widget("sys_stats")
        counter["style"]["poll_interval_ms"] = 250
        bus = bindings.OverlayValueBus.klass()
        bus.set_widgets([gauge, counter])
        clock = self.enterContext(patch.object(bindings, "monotonic", return_value=0))
        read = self.enterContext(patch.object(bindings, "read_widget_value", return_value=()))
        provider = self.enterContext(patch("gremlin.telemetry.hardware_telemetry.set_overlay_poll_interval"))
        self.assertEqual(meter_poll_interval_ms(gauge), 500)

        bus.refresh()
        self.assertEqual([call.args[0] for call in read.call_args_list], [gauge, counter])
        clock.return_value = 0.25
        read.reset_mock()
        bus.refresh()
        self.assertEqual([call.args[0] for call in read.call_args_list], [counter])
        provider.assert_not_called()

        gauge["style"]["poll_interval_ms"] = 125
        clock.return_value = 0.3
        bus.refresh()
        self.assertIs(read.call_args.args[0], gauge)
        provider.assert_called_once_with(125)
        bus.set_widgets([counter])
        bus.refresh()
        self.assertEqual(provider.call_args.args, (500,))

    def test_manual_counter_still_captures_a_press_between_polls(self):
        counter = new_widget("sys_stats")
        manual = default_stat_entry(stat="manual")
        manual["binding"].update(source="telemetry", telemetry_address="/test/count")
        counter["stats"].append(manual)
        bus = bindings.OverlayValueBus.klass()
        bus.set_widgets([counter])
        self.addCleanup(ManualCounterTracker().clear)
        self.enterContext(patch.object(bus, "_persist_manual_counters"))
        clock = self.enterContext(patch.object(bindings, "monotonic", return_value=0))
        pressed = self.enterContext(patch.object(bindings, "read_toggle_active", return_value=False))
        stat = self.enterContext(patch("gremlin.ui.obs_overlay.sys_stats._format_system_stat", return_value="12:00"))
        bus.refresh()
        clock.return_value = 0.1
        pressed.return_value = True
        bus.refresh()
        clock.return_value = 0.2
        pressed.return_value = False
        bus.refresh()
        stat.assert_called_once()
        self.assertEqual(bus.value_for(counter)[1][1], "1")
