"""Offscreen plugin viewer lifecycle and Star Citizen telemetry checks."""

import tempfile
import unittest
from threading import Thread
from types import SimpleNamespace
from unittest.mock import Mock, patch

from PySide6 import QtCore, QtTest, QtWidgets

from gremlin import base_profile, config, joystick_handling, shared_state
from gremlin.telemetry import PluginTelemetrySource, TelemetryArgument, TelemetryCommand
from gremlin.ui.input_viewer import InputViewerDialog
from gremlin.ui.user_plugin_management import AbstractPluginModule
from plugins.starcitizen.StarCitizen import StarCitizenTelemetryViewer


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
        self.assertIn("Flight  Speed=0 m/s, Gear=up", widget.log.toPlainText())

        def publish():
            for speed in range(1, 121):
                source.publish_frame({command.path: (speed, "down")})

        worker = Thread(target=publish)
        worker.start()
        worker.join()
        self.assertEqual(len(widget._pending), 30)
        QtTest.QTest.qWait(200)
        self.assertEqual(widget.log.blockCount(), 30)
        self.assertIn("Speed=120 m/s, Gear=down", widget.log.toPlainText())
        self.assertGreater(widget.log.verticalScrollBar().maximum(), 0)
        bar = widget.log.verticalScrollBar()
        self.assertEqual(bar.value(), bar.maximum())
        bar.setValue(5)
        source.publish_frame({command.path: (121, "up")})
        widget._flush()
        self.assertEqual(bar.value(), 4)
        self.assertEqual(widget.log.blockCount(), 30)
        for limit in (10, 50, 100, 30):
            QtTest.QTest.mouseClick(widget.buttons[limit], QtCore.Qt.MouseButton.LeftButton)
            self.assertEqual(widget.log.maximumBlockCount(), limit)
            self.assertEqual(config.Configuration().star_citizen_viewer_lines, limit)
            self.assertEqual(widget.log.blockCount(), 10)
            self.assertTrue(widget.buttons[limit].getUsed())
        source.publish_frame({})
        widget._flush()
        self.assertIn("unavailable", widget.log.toPlainText())
        widget.unhook()
        source.publish_frame({command.path: (200, "up")})
        self.assertFalse(widget._pending)


if __name__ == "__main__":
    unittest.main()
