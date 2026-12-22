"""Profile lifecycle and decorator integration for optional telemetry modules."""

import tempfile
import unittest
from pathlib import Path
from threading import Thread
from unittest.mock import Mock, patch

from lxml import etree
from PySide6 import QtWidgets

import gremlin.base_profile
from gremlin import config, delivered_plugins, input_devices, joystick_handling, shared_state, user_plugin
from gremlin.telemetry import TelemetryArgument, TelemetryCommand
from gremlin.ui.user_plugin_management import AbstractPluginModule


HANDLER = """
from gremlin.telemetry import TelemetryModule
from gremlin.input_devices import gremlin_start, gremlin_mode, keyboard, periodic
from .helper import DEFAULT

class Monitor(TelemetryModule):
    threshold = DEFAULT
    def from_xml(self, node):
        self.threshold = int(node.get("threshold", DEFAULT))
    def to_xml(self, parent):
        parent.set("threshold", str(self.threshold))
    @gremlin_start()
    def decorated(self):
        self.plugin.events.append("decorated")
    @gremlin_mode()
    def mode(self, name):
        self.plugin.events.append(name)
    @keyboard("f8", "Default")
    def key(self, event):
        self.plugin.events.append(event.is_pressed)
    @periodic(1)
    def periodic_tick(self):
        self.plugin.events.append("tick")
    def profile_start(self):
        self.plugin.events.append("start")
    def profile_stop(self):
        self.plugin.events.append("stop")
    def telemetry_changed(self, command, old, new):
        self.plugin.events.append((command.path, old, new))
        if new and new[0] > self.threshold:
            self.trigger_input("pulse")
            self.trigger_output("warn")
            self.send_osc("/test/speed", new[0])
"""


class TelemetryModuleTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication(["telemetry", "-platform", "offscreen"])

    def setUp(self):
        self.enterContext(patch.object(joystick_handling, "_joystick_initialized", True))
        self.enterContext(patch.object(shared_state, "current_profile", None))
        self.enterContext(patch.object(shared_state, "is_running", False))
        self.enterContext(patch.dict(config.Configuration()._data, {"trusted_telemetry_module_paths": []}))
        self.enterContext(patch.object(config.Configuration(), "save"))
        for registry in (input_devices.start_registry, input_devices.mode_registry, input_devices.periodic_registry, input_devices.callback_registry):
            self.enterContext(patch.object(registry, "_registry", {}))
        joystick_handling.registerSpecialDevices()
        self.profile = shared_state.current_profile = gremlin.base_profile.Profile()
        self.profile.build_inheritance_tree()
        folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        (folder / "helper.py").write_text("DEFAULT = 10")
        self.path = folder / "monitor.py"
        self.path.write_text(HANDLER)
        self.plugin = AbstractPluginModule(self.profile)
        self.addCleanup(self.plugin.detach)
        self.plugin.events = []
        self.commands = (TelemetryCommand("speed", "Speed", (TelemetryArgument("Speed", "number"),)),)

    def test_lifecycle_snapshot_decorators_outputs_and_reload(self):
        plugin = self.plugin
        self.assertIsNone(plugin.to_xml().find("telemetry-module"))
        handler = plugin.registerTelemetryModule(self.path)
        self.assertFalse(input_devices.start_registry._registry)
        self.assertFalse(input_devices.callback_registry.registry)
        self.assertEqual(handler.threshold, 10)
        handler.threshold = 20
        xml = plugin.to_xml()
        self.assertEqual(xml.find("telemetry-module").get("threshold"), "20")
        plugin.registerTelemetryModule(None)
        self.assertIsNone(plugin.telemetry_module)
        plugin.from_xml(xml)
        self.assertEqual(plugin.telemetry_module.threshold, 20)
        plugin.registerInputItem("pulse")
        seen = []
        plugin.registerInputHandler(lambda item, event: seen.append(event.is_pressed))
        output = Mock(return_value=True)
        plugin.registerTrigger("warn", callback=output)
        osc = self.enterContext(patch("gremlin.ui.osc_device.OscInterface")).return_value
        source = plugin.registerTelemetrySource("script-test", commands=self.commands)
        source.publish_frame({"speed": (15,)})
        self.assertFalse(plugin.events)
        shared_state.is_running = True
        plugin.register_runtime(Mock())
        self.assertEqual(len(input_devices.periodic_registry._registry), 1)
        modes, = input_devices.callback_registry.registry.values()
        callbacks, = modes["Default"].values()
        (key, _), = callbacks.values()
        key(Mock(is_pressed=True))
        self.assertEqual(plugin.events.pop(), True)
        input_devices.start_registry.start()
        self.addCleanup(input_devices.start_registry.stop)
        input_devices.mode_registry.runtime_mode_changed("Flight")
        plugin._start_runtime()
        self.assertEqual(plugin.events, ["decorated", "Flight", "start", ("speed", None, (15,))])
        source.publish_frame({"speed": (15,)})
        source.publish_frame({"speed": (25,)})
        self.assertEqual(plugin.events[-1], ("speed", (15,), (25,)))
        self.assertEqual(seen, [True, False])
        output.assert_called_once_with("warn")
        osc.send.assert_called_once_with("/test/speed", 25, None)
        source.clear()
        self.assertEqual(plugin.events[-1], ("speed", (25,), None))
        plugin._close_telemetry_sources()
        source = plugin.registerTelemetrySource("script-test", commands=self.commands)
        source.publish_frame({"speed": (12,)})
        self.assertEqual(plugin.events[-1], ("speed", None, (12,)))
        worker = Thread(target=source.publish_frame, args=({"speed": (14,)},))
        worker.start()
        worker.join()
        plugin._stop_runtime()
        self.app.processEvents()
        source.publish_frame({"speed": (16,)})
        self.assertEqual(plugin.events[-2:], [("speed", None, (12,)), "stop"])
        plugin._start_runtime()
        self.assertEqual(plugin.events[-2:], ["start", ("speed", None, (16,))])
        plugin._stop_runtime()

    def test_rejected_files_do_not_install_decorators_or_replace_a_working_selection(self):
        current = self.plugin.registerTelemetryModule(self.path)
        bad = self.path.with_name("bad.py")
        bad.write_text("from gremlin.input_devices import gremlin_start\n@gremlin_start()\ndef stray(): pass\nclass Wrong: pass")
        with self.assertRaisesRegex(TypeError, "TelemetryModule"):
            self.plugin.registerTelemetryModule(bad)
        self.assertIs(self.plugin.telemetry_module, current)
        self.assertFalse(input_devices.start_registry._registry)
        xml = self.plugin.to_xml()
        self.path.unlink()
        self.plugin.from_xml(xml)
        self.assertIsNone(self.plugin.telemetry_module)
        self.assertTrue(self.plugin.telemetry_module_error)
        self.assertEqual(etree.tostring(self.plugin.to_xml().find("telemetry-module")), etree.tostring(xml.find("telemetry-module")))

    def test_profile_paths_require_local_selection_and_preserve_settings(self):
        xml = self.plugin.to_xml()
        etree.SubElement(xml, "telemetry-module", {"file-name": str(self.path), "threshold": "35"})
        with patch("gremlin.user_plugin.load_plugin_module") as load:
            self.plugin.from_xml(xml)
            load.assert_not_called()
        self.assertIsNone(self.plugin.telemetry_module)
        self.assertEqual(self.plugin.registerTelemetryModule(self.path).threshold, 35)

    def test_star_citizen_picker_round_trip_and_example(self):
        plugin_type = user_plugin.get_plugin_class(user_plugin.resolve_plugin_path(delivered_plugins.STAR_CITIZEN))
        self.enterContext(patch.object(plugin_type.telemetry_backend, "telemetry_enabled", return_value=False))
        path = Path(__file__).resolve().parents[1] / "examples" / "star_citizen_telemetry_handler.py"
        first = plugin_type(self.profile)
        panel = first.panels["Settings"]
        with patch.object(QtWidgets.QFileDialog, "getOpenFileName", return_value=(str(path), "")):
            panel._browse_module.click()
        self.assertEqual(panel._module_file.text(), str(path))
        first.telemetry_module.address = "/my-panel/gear"
        xml = first.to_xml()
        first.detach()
        restored = plugin_type(self.profile, instance_id=first.id)
        self.addCleanup(restored.detach)
        restored.from_xml(xml, self.profile)
        restored.register_telemetry()
        panel = restored.panels["Settings"]
        self.assertEqual(panel._module_file.text(), str(path))
        source, = restored.telemetry_module.sources
        source.publish_frame({"gear": ("deployed",)})
        with (
            patch.object(restored, "_mount_web_panels"),
            patch.object(restored, "_install_web_panels"),
            patch("gremlin.ui.osc_device.OscInterface") as osc,
        ):
            restored._start_runtime()
            osc.return_value.send.assert_called_once_with("/my-panel/gear", "deployed", None)
            source.send_message("/star-citizen/gear", "retracted")
            osc.return_value.send.assert_called_with("/my-panel/gear", "retracted", None)
            restored._stop_runtime()
            self.app.processEvents()
        panel._clear_module.click()
        self.assertIsNone(restored.telemetry_module)
        self.assertIsNone(restored.to_xml().find("telemetry-module"))

    def test_module_inputs_restore_without_loading_untrusted_script(self):
        self.path.write_text("""
from gremlin.telemetry import TelemetryModule
class Controls(TelemetryModule):
    axis_inputs = {"module:power": "Power"}
    button_inputs = {"module:hold": "Hold"}
""")
        handler = self.plugin.registerTelemetryModule(self.path)
        self.assertFalse(handler.has_mapping("module:power"))
        seen = []
        self.plugin.registerInputHandler(lambda item, event: seen.append((item.plugin_input_name, event.value)))
        shared_state.is_running = True
        handler.set_axis("module:power", -.5)
        handler.set_button("module:hold", True)
        handler.set_button("module:hold", False)
        self.assertEqual(seen, [("Power", -.5), ("Hold", True), ("Hold", False)])
        shared_state.is_running = False
        xml = self.plugin.to_xml()
        ident = self.plugin._inputs["module:power"][0].input_id
        self.plugin.detach()
        restored = AbstractPluginModule(self.profile, instance_id=self.plugin.id)
        self.addCleanup(restored.detach)
        with patch.object(config.Configuration(), "_get_data", return_value=[]):
            restored.from_xml(xml)
        self.assertIsNone(restored.telemetry_module)
        self.assertEqual(restored._inputs["module:power"][0].input_id, ident)
        restored.registerTelemetryModule(self.path)
        self.assertEqual(len(restored._inputs), 2)

    def test_worker_delivery_and_script_changes_across_activations(self):
        plugin = self.plugin
        plugin.registerTelemetryModule(self.path)
        source = plugin.registerTelemetrySource("script-test", commands=self.commands)
        plugin.register_runtime(Mock())
        plugin._start_runtime()
        worker = Thread(target=source.publish_frame, args=({"speed": (3,)},))
        worker.start()
        worker.join()
        self.assertEqual(plugin.events, ["start"])
        self.app.processEvents()
        self.assertEqual(plugin.events[-1], ("speed", None, (3,)))
        plugin._stop_runtime()
        self.assertFalse(source._subscriptions)
        self.path.write_text(HANDLER.replace('append("start")', 'append("changed script")'))
        plugin.register_runtime(Mock())
        plugin._start_runtime()
        self.assertEqual(plugin.events[-2:], ["changed script", ("speed", None, (3,))])
        plugin._stop_runtime()

    def test_two_argument_handler_and_returned_xml(self):
        self.path.write_text("""
from lxml import etree
from gremlin.telemetry import TelemetryModule
class Monitor(TelemetryModule):
    def telemetry_changed(self, command, args):
        self.plugin.events.append(args)
    def to_xml(self):
        return etree.Element("settings")
""")
        self.plugin.registerTelemetryModule(self.path)
        self.assertIsNotNone(self.plugin.to_xml().find("telemetry-module/settings"))
        source = self.plugin.registerTelemetrySource("script-test", commands=self.commands)
        self.plugin._start_runtime()
        source.publish_frame({"speed": (0,)})
        self.assertEqual(self.plugin.events, [(0,)])
        self.plugin._stop_runtime()
