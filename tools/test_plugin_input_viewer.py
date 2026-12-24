"""Offscreen plugin viewer lifecycle and Star Citizen telemetry checks."""

import tempfile
import unittest
from pathlib import Path
from threading import Event, Thread
from types import SimpleNamespace
from unittest.mock import Mock, patch

from PySide6 import QtCore, QtTest, QtWidgets

from gremlin import base_profile, config, joystick_handling, shared_state
from gremlin.telemetry import PluginTelemetrySource, TelemetryArgument, TelemetryCommand
from gremlin.ui.input_viewer import InputViewerDialog
from gremlin.ui.user_plugin_management import AbstractPluginModule
from plugins.starcitizen.StarCitizen import StarCitizenTelemetryViewer
from plugins.starcitizen.starcitizen_telemetry import diagnostics


class PluginViewerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication(["viewer", "-platform", "offscreen"])

    def setUp(self):
        settings = config.Configuration()
        self.enterContext(patch.object(settings, "save"))
        self.enterContext(patch.dict(settings._data, {"input_viewer_plugins": ["missing:Old viewer"]}))
        settings._data.pop("star_citizen_viewer_lines", None)

    def test_lazy_selection_restore_and_unload_without_device(self):
        folder = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.object(shared_state, "data_path", folder))
        self.enterContext(patch.object(shared_state, "current_profile", None))
        self.enterContext(patch.object(shared_state, "ui", Mock(_get_tab_map=lambda: {})))
        self.enterContext(patch.object(joystick_handling, "_joystick_initialized", True))
        joystick_handling.registerSpecialDevices()
        profile = shared_state.current_profile = base_profile.Profile()
        profile.build_inheritance_tree()
        entry = base_profile.Plugin(profile)
        profile.plugins.append(entry)
        instance = base_profile.PluginInstance(entry)
        entry.instances.append(instance)
        module = instance.load_plugin_module(AbstractPluginModule)
        self.addCleanup(instance.unload_plugin_module)
        factory = Mock(side_effect=lambda: QtWidgets.QLabel("Live input"))
        viewer = InputViewerDialog()
        viewer._rail_timer.stop()
        viewer.show()
        self.addCleanup(viewer.deleteLater)
        self.addCleanup(viewer._closed)
        selector = viewer.plugin_selector
        self.assertFalse(selector.panels)
        module.registerInputViewerWidget("Monitor", factory)
        self.app.processEvents()
        key, = selector.selectors
        factory.assert_not_called()
        selector.selectors[key].findChild(QtWidgets.QCheckBox).click()
        factory.assert_called_once_with()
        panel = selector.panels[key]
        self.app.processEvents()
        self.assertTrue(panel.widget.isVisible())
        self.assertEqual(panel.widget.text(), "Live input")
        panel.widget.unhook = Mock()
        unhook = panel.widget.unhook
        viewer.reload()
        self.assertIs(selector.panels[key], panel)
        factory.assert_called_once_with()
        selector.panels[key].closed.emit(("plugin", key))
        unhook.assert_called_once_with()
        self.assertFalse(selector.panels)
        self.assertNotIn(key, config.Configuration().input_viewer_plugins)
        selector.toggle(key, True)
        instance.unload_plugin_module()
        self.app.processEvents()
        self.assertFalse(selector.selectors)
        self.assertFalse(selector.panels)
        viewer.reload()
        self.assertFalse(selector.panels)
        module.registerInputViewerWidget("Monitor", factory)
        self.app.processEvents()
        self.assertIn(key, selector.panels)
        viewer._clear_all()
        self.assertFalse(selector.panels)

    def test_schema_and_connection_update_without_telemetry_frames(self):
        class Receiver(QtCore.QObject):
            catalog_changed = QtCore.Signal()
            build_status_changed = QtCore.Signal(str)
            status_changed = QtCore.Signal(str)
            mapping_schema_changed = QtCore.Signal()
            build = None
            build_status = ""
            status = "Waiting for Star Citizen"
            connected = False
            schema_import_needed = False
            input_catalog = None

        receiver = Receiver()
        plugin = SimpleNamespace(service=receiver, mapping_schema="5.0", _settings_panel=receiver)
        widget = StarCitizenTelemetryViewer(plugin)
        self.addCleanup(widget.deleteLater)
        self.addCleanup(widget.unhook)
        self.assertEqual(widget.schema_label.text(), "Telemetry schema: 5.0 (profile)")
        self.assertEqual(widget.connection.icon.toolTip(), "Disconnected")
        plugin.mapping_schema = "5.1"
        receiver.mapping_schema_changed.emit()
        self.assertIn("5.1 (profile)", widget.schema_label.text())
        receiver.build = SimpleNamespace(revision="5.2")
        receiver.schema_import_needed = True
        receiver.catalog_changed.emit()
        self.assertIn("5.2 (import required)", widget.schema_label.text())
        receiver.schema_import_needed = False
        receiver.input_catalog = object()
        receiver.build_status_changed.emit("Schema ready")
        receiver.connected = True
        receiver.status_changed.emit("Connected to Star Citizen")
        self.assertEqual(widget.schema_label.text(), "Telemetry schema: 5.2")
        self.assertEqual(widget.connection.label.text(), "Connected to Star Citizen")
        self.assertEqual(widget.connection.icon.toolTip(), "Connected")
        receiver.connected = False
        receiver.status_changed.emit("Waiting for Star Citizen telemetry.")
        self.assertEqual(widget.connection.icon.toolTip(), "Disconnected")

    def test_log_caps_sessions_and_preserves_paused_page(self):
        folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(diagnostics, "userprofile_path", return_value=folder))
        self.enterContext(patch.object(diagnostics, "MAX_BYTES", 512))
        path = folder / "star_citizen_telemetry.log"
        path.write_bytes(b"prior run\n" * 80)
        log = diagnostics.TelemetryLog(persistent=True)
        self.addCleanup(log.close)
        viewer = StarCitizenTelemetryViewer()
        self.addCleanup(viewer.unhook)
        viewer._service = SimpleNamespace(telemetry_log=log)
        viewer.clear_filters.click()
        log.note("first page")
        log.flush()
        viewer._flush()
        viewer.pause.click()
        paused = viewer.log.toPlainText()
        self.assertIn("first page", paused)
        for n in range(20):
            log.note(f"{n} " + "\u2605" * 25)
            log.flush()
            self.assertLessEqual(path.stat().st_size, 512)
            self.assertEqual(path.read_bytes(), log.snapshot[0])
        viewer._flush()
        self.assertEqual(viewer.log.toPlainText(), paused)
        viewer.last.click()
        self.assertIn("19 " + "\u2605", viewer.log.toPlainText())
        self.assertNotIn("first page", viewer.log.toPlainText())
        previous = folder / "star_citizen_telemetry.log.1"
        self.assertLessEqual(previous.stat().st_size, 512)
        self.assertTrue(previous.read_bytes().endswith(b"prior run\n"))
        log.note("large" * 300)
        log.flush()
        self.assertLessEqual(path.stat().st_size, 512)
        self.assertIn("omitted", path.read_text(encoding="utf-8"))

    def test_blocked_writer_does_not_block_publisher_or_viewer(self):
        viewer = StarCitizenTelemetryViewer()
        self.addCleanup(viewer.unhook)
        log = viewer._source
        log.flush()
        started, release, published = Event(), Event(), Event()
        append = log._append

        def slow_write(data):
            started.set()
            release.wait(5)
            append(data)

        def publish():
            for i in range(10000):
                log.note(f"reading {i}")
            published.set()

        with patch.object(log, "_append", slow_write):
            try:
                log.note("stall")
                self.assertTrue(started.wait(2))
                worker = Thread(target=publish)
                worker.start()
                self.assertTrue(published.wait(1))
                worker.join()
                self.assertLessEqual(len(log._pending), log._pending.maxlen)
                with patch.object(log, "flush", side_effect=AssertionError("viewer waited on writer")):
                    viewer._flush()
            finally:
                release.set()
        log.flush()
        self.assertIn(b"readings dropped", log.snapshot[0])
        self.assertIn(b"reading 9999", log.snapshot[0])

    def test_log_rotates_once_per_run_and_records_without_viewer(self):
        folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(diagnostics, "userprofile_path", return_value=folder))
        command = TelemetryCommand("test/speed", "Speed", ())
        source = PluginTelemetrySource("star-citizen", commands=[command], module_name="Star Citizen")
        self.addCleanup(source.close)
        for run in range(4):
            with patch.object(diagnostics, "_started", set()):
                log = diagnostics.TelemetryLog(persistent=True)
                source.publish_frame({command.path: (run,)})
                log.close()
                reopened = diagnostics.TelemetryLog(persistent=True)
                reopened.note(f"End run {run}")
                reopened.close()
        path = folder / "star_citizen_telemetry.log"
        for suffix, run in (("", 3), (".1", 2), (".2", 1)):
            text = (folder / (path.name + suffix)).read_text(encoding="utf-8")
            self.assertIn(f"Speed  arg1={run}", text)
            self.assertIn(f"End run {run}", text)
            self.assertNotIn(f"End run {run - 1}", text)
        self.assertEqual(len(list(folder.iterdir())), 3)

    def test_viewer_switches_logs_and_leaves_recording_running(self):
        folder = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.object(diagnostics, "userprofile_path", return_value=folder))
        widget = StarCitizenTelemetryViewer()
        self.addCleanup(widget.deleteLater)
        self.addCleanup(widget.unhook)
        widget.clear_filters.click()
        temporary = widget._source
        persistent = diagnostics.TelemetryLog(persistent=True)
        self.addCleanup(persistent.close)
        widget._service = SimpleNamespace(telemetry_log=persistent)
        persistent.note("Recording started")
        persistent.flush()
        widget._flush()
        self.assertTrue(temporary.file.closed)
        self.assertIn("Recording started", widget.log.toPlainText())
        widget.unhook()
        persistent.note("Viewer closed")
        persistent.flush()
        self.assertIn("Viewer closed", persistent.path.read_text(encoding="utf-8"))
        persistent.close()
        widget._service.telemetry_log = None
        widget._source.flush()
        widget._flush()
        self.assertIsNone(widget._source.path)
        self.assertNotIn("Recording started", widget.log.toPlainText())

    def test_paused_viewer_pages_through_matching_log_entries(self):
        widget = StarCitizenTelemetryViewer()
        self.addCleanup(widget.deleteLater)
        self.addCleanup(widget.unhook)
        widget.include.setText("test/speed")
        widget.exclude.clear()
        widget._set_limit(10)
        command = TelemetryCommand("test/speed", "Speed", ())
        for n in range(30):
            widget._source.receive(command, None, (n,))
            widget._source.note("ignored")
        widget._source.flush()
        widget._flush()
        widget.pause.click()
        page = widget.log.toPlainText()
        widget._source.receive(command, None, (30,))
        widget._source.flush()
        widget._flush()
        self.assertEqual(widget.log.toPlainText(), page)
        widget.previous.click()
        self.assertIn("arg1=10 ", widget.log.toPlainText())
        widget.next_page.click()
        self.assertEqual(widget.log.toPlainText(), page)
        widget.last.click()
        self.assertIn("arg1=30 ", widget.log.toPlainText())
        self.assertTrue(widget.pause.isChecked())
        widget.pause.click()
        widget._source.receive(command, None, (31,))
        widget._source.flush()
        widget._flush()
        self.assertIn("arg1=31 ", widget.log.toPlainText())

    def test_telemetry_history_and_worker_updates(self):
        command = TelemetryCommand("test/flight", "Flight", (
            TelemetryArgument("Speed", "number", "m/s"), TelemetryArgument("Gear", "text"),
        ))
        source = PluginTelemetrySource("star-citizen", commands=[command], module_name="Star Citizen")
        self.addCleanup(source.close)
        source.publish_frame({command.path: (0, "up")})
        widget = StarCitizenTelemetryViewer()
        self.addCleanup(widget.deleteLater)
        self.addCleanup(widget.unhook)
        widget.show()
        self.assertEqual(widget.log.maximumBlockCount(), 30)
        widget._source.flush()
        widget._flush()
        self.assertIn("Flight  Speed=0 m/s, Gear=up", widget.log.toPlainText())

        def publish():
            for speed in range(1, 121):
                source.publish_frame({command.path: (speed, "down")})

        worker = Thread(target=publish)
        worker.start()
        worker.join()
        widget._source.flush()
        QtTest.QTest.qWait(200)
        self.assertEqual(widget.log.blockCount(), 30)
        self.assertIn("Speed=120 m/s, Gear=down", widget.log.toPlainText())
        self.assertGreater(widget.log.verticalScrollBar().maximum(), 0)
        bar = widget.log.verticalScrollBar()
        self.assertEqual(bar.value(), bar.maximum())
        bar.setValue(5)
        source.publish_frame({command.path: (121, "up")})
        widget._source.flush()
        widget._flush()
        self.assertEqual(bar.value(), 4)
        self.assertEqual(widget.log.blockCount(), 30)
        for limit in (10, 50, 100, 30):
            QtTest.QTest.mouseClick(widget.buttons[limit], QtCore.Qt.MouseButton.LeftButton)
            self.assertEqual(widget.log.maximumBlockCount(), limit)
            self.assertEqual(config.Configuration().star_citizen_viewer_lines, limit)
            self.assertEqual(widget.log.blockCount(), limit)
            self.assertTrue(widget.buttons[limit].getUsed())
        source.publish_frame({})
        widget._source.flush()
        widget._flush()
        self.assertIn("unavailable", widget.log.toPlainText())
        widget.unhook()
        source.publish_frame({command.path: (200, "up")})
        self.assertTrue(widget._source.file.closed)


if __name__ == "__main__":
    unittest.main()
