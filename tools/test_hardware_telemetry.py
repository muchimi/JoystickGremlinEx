
"""Tests for hardware telemetry discovery, units, and delivery to overlay widgets."""

import json
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from io import StringIO
from pathlib import Path
from threading import Thread
from unittest.mock import patch

from PySide6 import QtWidgets

from gremlin.telemetry import TelemetryHub
from gremlin.telemetry.hardware_telemetry import (
    HardwareTelemetry,
    _LibreHardwareMonitor,
    _Reading,
    _windows_gpu_readings,
)
from gremlin.telemetry.picker import TelemetryCommandPicker
from gremlin.telemetry.presentmon import PresentMonSampler
from gremlin.ui.obs_overlay.bindings import read_widget_value
from gremlin.ui.obs_overlay.graph_track import HistoryOverlayTracker
from gremlin.ui.obs_overlay.model import OverlayScene
from gremlin.ui.obs_overlay.overlay_package import read_package
from tools.build_overlay_demo_profile import DemoControls, adapt_package_page


class HardwareTelemetryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication(["hardware-tests", "-platform", "offscreen"])

    def setUp(self):
        self.enterContext(patch.dict(TelemetryHub._channels, clear=True))
        self.enterContext(patch.dict(TelemetryHub._commands, clear=True))
        self.enterContext(patch.dict(TelemetryHub._module_names, clear=True))
        self.enterContext(patch.object(TelemetryHub, "_disabled", frozenset()))

    def test_standalone_demo_counter_and_history_read_live_hardware_fps(self):
        examples = Path(__file__).resolve().parents[1] / "examples"
        generated, _ = read_package(examples / "hardware monitor" / "Hardware Monitor.gexoverlay")
        adapt_package_page(generated["pages"][0], DemoControls())
        bundled = json.loads((examples / "Overlay Demo Profile" / "Overlay Demo.json").read_bytes())["obs_overlay"]
        source = HardwareTelemetry()
        tracker = HistoryOverlayTracker()
        self.addCleanup(tracker.retain, set())

        for name, layout in (("generated", generated), ("bundled", bundled)):
            with self.subTest(layout=name):
                tracker.retain(set())
                scene = OverlayScene()
                scene.from_dict(layout)
                page = next(page for page in scene.pages if page["name"] == "Hardware Monitor")
                widgets = {item["name"]: item for item in page["widgets"]}
                counter, history = widgets["Frame Rate Reading"], widgets["Frame Rate History"]
                self.assertNotIn("Frame rate sample fader", widgets)
                for now, fps in ((1.0, 120), (2.0, 143)):
                    source._publish({"gpu/frame-rate": _Reading(fps, "Application frame rate", "FPS")})
                    self.assertEqual(read_widget_value(counter)[0][1], str(fps))
                    reading = read_widget_value(history, now=now)
                    self.assertEqual(reading.current, fps)
                    self.assertEqual(reading.samples[-1], fps)

    def test_presentmon_uses_the_foreground_swap_chain_and_expires_old_frames(self):
        sampler = PresentMonSampler()
        with (
            patch("gremlin.telemetry.presentmon.sys.platform", "win32"),
            patch("gremlin.telemetry.presentmon.monotonic", return_value=10.0) as now,
            patch.object(sampler, "_start"),
        ):
            sampler._read_csv(StringIO(
                "ProcessID,SwapChainAddress,Runtime,msBetweenPresents\n"
                "100,main,Other,12\n100,main,Other,20\n100,main,Other,16\n"
                "100,aux,Other,2\n100,aux,Other,2\n"
                "100,aux,Other,NA\n100,aux,Other,0\n100,aux,Other,nan\n"
                "200,main,DXGI,10\n200,main,DXGI,10\n"
            ))
            self.assertEqual(sampler.sample(100), 62.5)
            self.assertEqual(sampler.sample(200), 100)
            self.assertEqual(sampler.sample(999), 100)
            now.return_value = 11.0
            self.assertIsNone(sampler.sample(100))

    def test_presentmon_accepts_frametime_from_newer_csv(self):
        sampler = PresentMonSampler()
        with patch("gremlin.telemetry.presentmon.sys.platform", "win32"), patch.object(sampler, "_start"):
            sampler._read_csv(StringIO(
                "Application,ProcessID,SwapChainAddress,FrameTime\n"
                "game.exe,100,main,10\n"
                "game.exe,100,main,15\n"
            ))
            self.assertEqual(sampler.sample(100), 80)

    def test_presentmon_keeps_rendering_apps_when_the_overlay_has_focus(self):
        sampler = PresentMonSampler()
        with (
            patch("gremlin.telemetry.presentmon.sys.platform", "win32"),
            patch("gremlin.telemetry.presentmon.monotonic", return_value=10.0) as now,
            patch.object(sampler, "_start") as start,
        ):
            self.assertIsNone(sampler.sample(0))
            start.assert_called_once()
            sampler._read_csv(StringIO(
                "Application,ProcessID,SwapChainAddress,PresentRuntime,FrameTime\n"
                "VulkanApp.exe,100,main,Other,10\nVulkanApp.exe,100,main,Other,10\n"
                "DirectXApp.exe,200,main,DXGI,20\nDirectXApp.exe,200,main,DXGI,20\n"
                "DirectXApp.exe,200,main,DXGI,20\n"
                "dwm.exe,300,main,DXGI,4\ndwm.exe,300,main,DXGI,4\n"
                "dwm.exe,300,main,DXGI,4\ndwm.exe,300,main,DXGI,4\n"
                f"GremlinEx.exe,{sampler._host_pid},main,DXGI,5\nGremlinEx.exe,{sampler._host_pid},main,DXGI,5\n"
            ))
            self.assertEqual(sampler.sample(0), 50)
            self.assertEqual(sampler.sample(100), 100)
            self.assertEqual(sampler.sample(sampler._host_pid), 100)
            self.assertEqual(sampler.sample(0), 100)
            self.assertEqual(sampler.sample(200), 50)
            self.assertEqual(sampler.sample(sampler._host_pid), 50)
            now.return_value = 10.75
            sampler._read_csv(StringIO(
                "Application,ProcessID,SwapChainAddress,PresentRuntime,FrameTime\n"
                "VulkanApp.exe,100,main,Other,10\nVulkanApp.exe,100,main,Other,10\n"
            ))
            now.return_value = 11.0
            self.assertEqual(sampler.sample(0), 100)
            now.return_value = 12.0
            self.assertIsNone(sampler.sample(0))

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
