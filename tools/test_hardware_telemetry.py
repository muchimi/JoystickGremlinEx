
"""Tests for hardware telemetry discovery, units, and delivery to overlay widgets."""

from http.server import BaseHTTPRequestHandler, HTTPServer
import json
from threading import Thread
import unittest
from unittest.mock import patch

from PySide6 import QtWidgets

from gremlin.hardware_telemetry import HardwareTelemetry, _LibreHardwareMonitor, _windows_gpu_readings
from gremlin.telemetry import TelemetryHub
from gremlin.ui.obs_overlay.bindings import read_widget_value
from gremlin.ui.telemetry_picker import TelemetryCommandPicker


class HardwareTelemetryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication(["hardware-tests", "-platform", "offscreen"])

    def setUp(self):
        self.enterContext(patch.dict(TelemetryHub._channels, clear=True))
        self.enterContext(patch.dict(TelemetryHub._commands, clear=True))
        self.enterContext(patch.dict(TelemetryHub._module_names, clear=True))
        self.enterContext(patch.object(TelemetryHub, "_disabled", frozenset()))

    def test_libre_hardware_monitor_discovery_and_gauge_binding(self):
        def sensor(adapter, path, name, kind, raw, display=""):
            return {
                "SensorId": f"{adapter}/{path}", "Text": name, "Type": kind,
                "Value": display, "RawValue": raw, "Children": [],
            }

        def hardware(adapter, name, *sensors):
            return {"HardwareId": adapter, "Text": name, "Children": [{"Children": list(sensors)}]}

        tree = {"Children": [{"Text": "Test PC", "Children": [
            hardware("/intelcpu/0", "CPU",
                     sensor("/intelcpu/0", "temperature/0", "CPU Core", "Temperature", "55,0 °C"),
                     sensor("/intelcpu/0", "temperature/1", "CPU Package", "Temperature", "61,0 °C", "141.8 °F"),
                     sensor("/intelcpu/0", "power/0", "CPU Package", "Power", "42,0 W")),
            hardware("/gpu-amd/0", "First adapter",
                     sensor("/gpu-amd/0", "temperature/0", "GPU Core", "Temperature", "64,0 °C"),
                     sensor("/gpu-amd/0", "temperature/1", "GPU Memory", "Temperature", "88,0 °C"),
                     sensor("/gpu-amd/0", "power/3", "GPU Package", "Power", "120,0 W"),
                     sensor("/gpu-amd/0", "factor/0", "Fullscreen FPS", "Factor", "144,000")),
            hardware("/gpu-intel/1", "Second adapter",
                     sensor("/gpu-intel/1", "temperature/0", "GPU Core", "Temperature", 47),
                     sensor("/gpu-intel/1", "load/0", "GPU Core", "Load", "12,0 %"),
                     sensor("/gpu-intel/1", "factor/0", "Fullscreen FPS", "Factor", "-1.000")),
            hardware("/motherboard/0", "Motherboard",
                     sensor("/motherboard/0", "fan/0", "Case fan", "Fan", "1124 RPM"),
                     sensor("/motherboard/0", "voltage/0", "Unused", "Voltage", " V", "12 V")),
        ]}]}
        body = json.dumps(tree).encode("utf-8")
        received = []

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                received.append(self.path)
                self.send_response(200)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, format, *args):
                pass

        with HTTPServer(("127.0.0.1", 0), Handler) as server:
            worker = Thread(target=server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
            worker.start()
            try:
                reader = _LibreHardwareMonitor(server.server_port)
                readings = reader.sample()
            finally:
                server.shutdown()
                worker.join()
        self.assertEqual(received, ["/data.json"])
        source = HardwareTelemetry()
        address = "/hardware/gpu/monitor/gpu-amd/0/temperature"
        picker = TelemetryCommandPicker(address)
        self.addCleanup(picker.deleteLater)
        self.assertIn("Unavailable", picker.command_combo.currentText())
        source._publish(readings)
        self.app.processEvents()

        hub = TelemetryHub()
        self.assertEqual(picker.address, address)
        self.assertIn("First adapter", picker.command_combo.currentText())
        self.assertEqual(hub.latest("/hardware/cpu/temperature"), (61,))
        self.assertEqual(hub.latest("/hardware/cpu/power"), (42,))
        self.assertEqual(hub.latest("/hardware/gpu/power"), (120,))
        self.assertEqual(hub.latest("/hardware/gpu/frame-rate"), (144,))
        self.assertEqual(hub.latest("/hardware/gpu/monitor/gpu-intel/1/temperature"), (47,))
        self.assertIsNone(hub.latest("/hardware/gpu/monitor/gpu-intel/1/frame-rate"))
        self.assertEqual(hub.latest("/hardware/sensors/motherboard/0/fan/0"), (1124,))
        self.assertIsNone(hub.latest("/hardware/sensors/motherboard/0/voltage/0"))
        gauge = {
            "type": "custom_gauge",
            "style": {"gauge": {"needles": [{"binding": {"source": "telemetry", "telemetry_address": address}}]}},
        }
        self.assertEqual(read_widget_value(gauge), (64,))
        source._publish({})
        self.assertEqual(read_widget_value(gauge), (None,))
        self.assertIsNotNone(hub.command(address))

    def test_windows_gpu_counters_sum_processes_separately_per_adapter(self):
        slots = {}
        readings = _windows_gpu_readings([
            ("pid_10_luid_0x0_0x1_phys_0_eng_0_engtype_3D", 40),
            ("pid_20_luid_0x0_0x1_phys_0_eng_0_engtype_3D", 35),
            ("pid_10_luid_0x0_0x1_phys_0_eng_1_engtype_Copy", 20),
            ("pid_10_luid_0x0_0x2_phys_0_eng_0_engtype_3D", 15),
        ], slots)
        self.assertEqual(readings["gpu/windows/1/utilization"].value, 75)
        self.assertEqual(readings["gpu/windows/2/utilization"].value, 15)
        idle = _windows_gpu_readings([], slots)
        self.assertEqual(idle["gpu/windows/2/utilization"].value, 0)
