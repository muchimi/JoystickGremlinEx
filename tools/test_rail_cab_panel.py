"""Verify the example cab package through the GEX Web panel runtime."""

import sys
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from PySide6 import QtWidgets

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from dinput import DILL, DeviceSummary, InputType as NativeInputType
from gremlin import base_profile, event_handler, joystick_handling, maestro, shared_state
from gremlin.actions import JoystickCondition
from gremlin.input_devices import JoystickProxy
from gremlin.input_types import InputType
from gremlin.rail_cab import AXIS_SELECTORS, PRODUCT_ID, PROFILE_ID, VENDOR_ID
from gremlin.telemetry.rail_cab import RailCabTelemetry
from gremlin.types import DeviceType
from gremlin.ui.obs_overlay.bindings import read_widget_value, widget_accepts_touch
from gremlin.ui.obs_overlay.model import OverlayScene
from gremlin.ui.obs_overlay.overlay_package import read_package
from gremlin.ui.obs_overlay.websocket_server import OverlayWebsocketSession


class CabPanelTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

    def test_package_controls_and_live_led_frames(self):
        layout, _ = read_package(ROOT / "examples/train cab/GEX Train Cab.gexoverlay")
        scene = OverlayScene()
        scene.from_dict(layout)
        page = scene.active_page()
        controls = [item for item in page["widgets"] if item["binding"].get("maestro_profile_id") == "gex-rail"]
        for kind, count in (("axis", 7), ("button", 44)):
            ids = sorted(item["binding"]["input_id"] for item in controls if item["binding"]["input_type"] == kind)
            self.assertEqual(ids, list(range(1, count + 1)))

        cab = DeviceSummary()
        cab.device_guid = "{00000001-0000-0000-0000-000000000000}"
        cab.device_type = DeviceType.Maestro
        cab.setConnected(True)
        cab.data["maestro_profile_id"] = "gex-rail"
        axes = [SimpleNamespace(value=value) for value in (0, 0, 1, 1, -1, -1, -1)]
        buttons = [SimpleNamespace(is_pressed=False) for _ in range(44)]
        output = SimpleNamespace(axis=lambda index: axes[index - 1], button=lambda index: buttons[index - 1])
        target = SimpleNamespace(device=cab, kind="maestro")
        self.enterContext(patch.object(joystick_handling, "maestro_devices", return_value=[cab]))
        self.enterContext(patch.object(joystick_handling, "get_virtual_device", return_value=cab))
        self.enterContext(patch.object(joystick_handling, "get_output_target", return_value=target))
        self.enterContext(patch.object(joystick_handling, "get_output_device", return_value=output))
        self.enterContext(patch.object(shared_state, "is_running", True))

        telemetry = RailCabTelemetry()
        self.addCleanup(telemetry.clear)
        telemetry.update(0, 0, 0, 0)
        session = OverlayWebsocketSession(scene, page["id"])
        self.addCleanup(session.stop)
        listener = Mock(http_port=50200, ws_port=50201)
        self.assertTrue(session.start(50200, listener=listener))

        def wait_for_frame(previous=None):
            deadline = time.monotonic() + 3
            while time.monotonic() < deadline:
                self.app.processEvents()
                jpeg = session.latest_jpeg()
                if jpeg and jpeg != previous:
                    return jpeg
                time.sleep(0.01)
            self.fail("The browser page did not receive an updated frame")

        initial = wait_for_frame()
        display = next(item for item in page["widgets"] if item["name"] == "Cab display")
        speaker = next(item for item in page["widgets"] if item["name"] == "Speaker status")
        telemetry.update(0x06, 0xDB, 0x4F, 1)
        self.assertEqual(read_widget_value(display), (0x06, 0xDB, 0x4F))
        self.assertTrue(read_widget_value(speaker))
        lit = wait_for_frame(initial)
        telemetry.update(0, 0, 0, 0)
        self.assertFalse(read_widget_value(speaker))
        wait_for_frame(lit)

        for item in controls:
            self.assertTrue(widget_accepts_touch(item), item["name"])
            binding = item["binding"]
            index = binding["input_id"] - 1
            event = {"clientId": "test", "_http_input_source": "127.0.0.1",
                     "x": item["x"] + item["w"] * 0.85, "y": item["y"] + item["h"] * 0.42}
            session._handle_input(None, {"event": "down", **event})
            if binding["input_type"] == "button":
                self.assertTrue(buttons[index].is_pressed, item["name"])
            elif index in (4, 5, 6):
                self.assertEqual(axes[index].value, 1, item["name"])
            session._handle_input(None, {"event": "up", **event})
            if binding["input_type"] == "button":
                self.assertFalse(buttons[index].is_pressed, item["name"])
            elif index == 4:
                self.assertEqual(axes[index].value, -1, item["name"])

        throttle = next(item for item in controls if item["name"] == "Throttle / Dynamic Brake")
        event = {"clientId": "test", "_http_input_source": "127.0.0.1",
                 "x": throttle["x"] + throttle["w"] / 2, "y": throttle["y"] + throttle["h"] / 2 + 3}
        session._handle_input(None, {"event": "down", **event})
        self.assertEqual(axes[1].value, 0)
        session._handle_input(None, {"event": "up", **event})


    def test_cab_is_a_virtual_joystick_for_mappings_and_conditions(self):
        backend_config = SimpleNamespace(vjoy_installed=True)
        with patch.object(maestro.gremlin.config, "Configuration", return_value=backend_config):
            bridge = maestro.Maestro.klass()
        bridge._client = Mock(host="127.0.0.1", port=8010, destination=("127.0.0.1", 8010))
        bridge._initialized = True
        controller = maestro.MaestroController(
            index=3, id="gex-4", name=PROFILE_ID, profile_id=PROFILE_ID,
            axis_count=7, button_count=44, hat_count=0,
            profile=SimpleNamespace(VendorId=VENDOR_ID, ProductId=PRODUCT_ID),
            axis_names=AXIS_SELECTORS, kind="profile", host="127.0.0.1", port=8010,
        )
        bridge._controller_map[3] = controller
        bridge._buffer_map[3] = bridge._neutral_buffer(controller)
        self.enterContext(patch.object(DILL, "initialized", False))
        self.enterContext(patch.object(joystick_handling, "_joystick_initialized", True))
        self.enterContext(patch.object(shared_state, "is_joystick_suspended", False))
        self.enterContext(patch.object(shared_state, "is_running", True))
        self.enterContext(patch.object(DILL, "device_exists", side_effect=AssertionError("Rail is software-backed")))
        self.addCleanup(joystick_handling.set_maestro_devices, [])
        bridge.populateDeviceList(inputs_scanned=True)

        cab, = [dev for dev in joystick_handling.virtual_input_candidates()
                if dev.data.get("maestro_profile_id") == PROFILE_ID]
        self.assertIn(cab, joystick_handling.virtual_output_devices())
        self.assertFalse(bridge._compare_list())
        guid = cab.device_guid
        self.addCleanup(JoystickProxy.joystick_devices.pop, guid, None)
        settings = base_profile.Settings(SimpleNamespace(profile_file=None))
        self.enterContext(patch.object(shared_state, "current_profile", SimpleNamespace(settings=settings)))
        self.assertNotIn(cab, joystick_handling.axis_input_devices())
        settings.setVirtualAsInput(cab, emit=False)
        self.assertIn(cab, joystick_handling.axis_input_devices())
        self.assertIn(cab, joystick_handling.button_input_devices())
        self.assertEqual(settings.getVirtualAsInputList(DeviceType.Maestro), [cab.device_id])
        self.assertTrue(settings.getVirtualAsInput(SimpleNamespace(
            device_type=DeviceType.Maestro, device_id=cab.device_id, virtual_id=5, data=cab.data,
        )))

        listener = Mock(_verbose_dinput=False, _verbose_dinput_extra=False)
        listener.js.inputIgnored.side_effect = lambda _: not settings.getVirtualAsInput(cab)
        listener._has_calibration.return_value = False
        listener._apply_curve_ex.side_effect = lambda guid, index, value: (value, False)
        input_filter = event_handler.EventListener.klass._dinput_event_filter
        listener._dinput_event_filter.side_effect = lambda device, event: (
            event.input_type == NativeInputType.Button
            and input_filter(listener, device, event)
        )
        process_sample = event_handler.EventListener.klass.process_joystick_input
        listener.process_joystick_input.side_effect = lambda event: process_sample(listener, event)
        self.enterContext(patch.object(event_handler, "EventListener", return_value=listener))
        self.enterContext(patch.object(event_handler, "AxisState"))
        self.enterContext(patch.object(event_handler, "DInputState"))

        def condition(kind, index, comparison, **fields):
            return JoystickCondition(SimpleNamespace(
                device_guid=guid, input_type=kind, input_id=index,
                comparison=comparison, delay=0, ignore_release=False, **fields,
            ))

        native_axis = InputType.JoystickAxis
        native_button = InputType.JoystickButton
        trigger = SimpleNamespace(is_pressed=True)
        axis = condition(native_axis, 7, "inside", use_calibrated_data=False, range=[0.7, 0.8])
        button = condition(native_button, 44, "pressed")
        bridge.setAxis(3, 7, 0.75)
        bridge.setButton(3, 44, True)
        bridge.setButton(3, 44, True)
        self.assertTrue(axis(trigger, None))
        self.assertTrue(button(trigger, None))
        self.assertAlmostEqual(JoystickProxy()[guid].axis(7).value, 0.75, places=4)
        bridge.setButton(3, 44, False)
        self.assertFalse(button(trigger, None))
        events = [call.args[0][0] for call in listener.queueJoystickEventList.call_args_list]
        self.assertEqual(
            [(event.event_type, event.identifier, event.is_pressed) for event in events],
            [(native_axis, 7, False), (native_button, 44, True), (native_button, 44, False)],
        )
        self.assertTrue(all(event.device_guid == guid and event.is_virtual for event in events))

        settings.setVirtualAsInput(cab, False, emit=False)
        listener.queueJoystickEventList.reset_mock()
        bridge.setButton(3, 44, True)
        listener.queueJoystickEventList.assert_not_called()
        self.assertNotIn(cab, joystick_handling.button_input_devices())


if __name__ == "__main__":
    unittest.main()
