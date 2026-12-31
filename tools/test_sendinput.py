# Copyright (C) 2026 EMCS (Gremlin Ex (GEX) contributions)
#
# Written for Gremlin Ex by Muchimi
# Some portions are derived from the original 2019 Joystick Gremlin by Lionel Ott and other contributors.
#
# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU General Public License as published by
# the Free Software Foundation, either version 3 of the License, or
# (at your option) any later version.
#
# This program is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE. See the
# GNU General Public License for more details.
#
# You should have received a copy of the GNU General Public License
# along with this program. If not, see <https://www.gnu.org/licenses/>.
"""Hardware-free SendInput regression checks.

Run with: python tools/test_sendinput.py
Win32 input injection and the application's device services are replaced by fakes.
"""

import ctypes
import importlib.util
import math
import sys
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, call, patch

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import gremlin
from gremlin.types import MouseButton


def load_sendinput(source=None):
    spec = importlib.util.spec_from_file_location("_sendinput_checks", ROOT / "gremlin/sendinput.py")
    module = importlib.util.module_from_spec(spec)
    util = SimpleNamespace(safeJoin=lambda thread: thread.join(timeout=1))
    user32 = SimpleNamespace(SendInput=Mock(return_value=1))
    with patch.dict(sys.modules, {"gremlin.util": util}), \
            patch.object(gremlin, "util", util, create=True), \
            patch.object(ctypes.windll, "user32", user32):
        if source is None:
            spec.loader.exec_module(module)
        else:
            exec(compile(source, str(spec.origin), "exec"), module.__dict__)
    return module


sendinput = load_sendinput()


class ProfileOutputWindowChecks(unittest.TestCase):
    def test_process_lookup_skips_denied_and_unreadable_windows(self):
        from gremlin import process

        target_path = r"C:\Games\StarCitizen.exe"
        unreadable_handle = 123
        target_handle = 456

        def enumerate_windows(callback, extra):
            for hwnd in (10, 20, 30):
                self.assertTrue(callback(hwnd, extra))

        def query_path(handle, flags, buffer, size):
            if handle == target_handle:
                buffer.value = target_path
                return True
            return False

        api = SimpleNamespace(
            OpenProcess=Mock(side_effect=lambda access, inherit, pid: {
                100: None, 200: unreadable_handle, 300: target_handle,
            }[pid]),
            QueryFullProcessImageNameW=Mock(side_effect=query_path),
            CloseHandle=Mock(),
        )
        gui = SimpleNamespace(
            EnumWindows=enumerate_windows,
            GetForegroundWindow=lambda: 10,
            IsWindow=lambda hwnd: True,
            IsWindowVisible=lambda hwnd: True,
            GetWindowText=lambda hwnd: f"Window {hwnd}",
            GetClassName=lambda hwnd: "TestWindow",
            error=process.win32gui.error,
        )
        profile = SimpleNamespace(settings=SimpleNamespace(output_process=target_path))
        with (
            patch.object(process, "_process_api", api),
            patch.object(process, "win32gui", gui),
            patch.object(process.win32process, "GetWindowThreadProcessId", side_effect=lambda hwnd: (1, hwnd * 10)),
            patch.object(process.gremlin.shared_state, "current_profile", profile),
        ):
            process._find_output_window.cache_clear()
            self.addCleanup(process._find_output_window.cache_clear)
            self.assertEqual(process.profile_output_window(), 30)

        self.assertEqual(api.CloseHandle.call_args_list, [call(unreadable_handle), call(target_handle)])


class MaestroDesktopChecks(unittest.TestCase):
    def setUp(self):
        from gremlin import config, maestro_hid, process, raw_input

        self.client = Mock()
        self.config = SimpleNamespace(maestro_enabled=True, mouse_wheel_autorelease_delay=0.5)
        self.enterContext(patch.object(config, "Configuration", return_value=self.config))
        self.hid_client_type = maestro_hid.MaestroHidClient
        self.client_factory = self.enterContext(
            patch.object(maestro_hid, "MaestroHidClient", return_value=self.client),
        )
        self.capture = self.enterContext(patch.object(raw_input, "enable_maestro_capture", return_value=True))
        self.target = self.enterContext(patch.object(process, "profile_output_window", return_value=None))
        self.native = self.enterContext(patch.object(sendinput, "_SendInput", return_value=1))
        self.enterContext(patch.object(sendinput, "_maestro_output", sendinput._MaestroDesktopOutput()))

    def test_default_keyboard_mouse_media_and_absolute_reports(self):
        sendinput.send_key(0xa2, 0x1d, 0)
        sendinput.send_key(0x41, 0x1e, 0)
        sendinput.send_key(0x41, 0x1e, sendinput.KEYEVENTF_KEYUP)
        self.assertEqual(self.client.keyboard.call_args_list, [call(1, []), call(1, [4]), call(1, [])])
        sendinput.send_key(0xaf, 0x30, sendinput.KEYEVENTF_EXTENDEDKEY)
        sendinput.send_key(0xaf, 0x30, sendinput.KEYEVENTF_EXTENDEDKEY | sendinput.KEYEVENTF_KEYUP)
        self.assertEqual(self.client.consumer.call_args_list, [call([0xe9]), call([])])

        sendinput.mouse_press(MouseButton.Left)
        sendinput.send_mouse_motion(12, -7)
        sendinput.mouse_wheel(-130)
        sendinput.mouse_h_wheel(1)
        sendinput.mouse_release(MouseButton.Left)
        self.assertEqual(self.client.mouse.call_args_list, [
            call(1), call(1, 12, -7), call(1, wheel=-128, pan=0), call(1, wheel=-2, pan=0),
            call(1, wheel=0, pan=1), call(0),
        ])
        with patch.object(sendinput.win32api, "GetSystemMetrics", side_effect=[1001, 501]):
            sendinput.send_mouse_position(1000, 250, precise=False)
        self.client.position.assert_called_once_with(32767, 16384)
        self.client.connect.assert_called_once()
        self.capture.assert_called_once()
        self.native.assert_not_called()
        sendinput.close_maestro_output()
        self.client.close.assert_called_once()

    def test_profile_and_explicit_process_targets_keep_existing_delivery(self):
        from gremlin import keyboard

        self.target.return_value = 123
        with patch.object(keyboard, "send_key_codes_to_window", return_value=True) as key:
            self.assertEqual(sendinput.send_key(0x41, 0x1e, 0), 1)
            key.assert_called_once_with(123, 0x41, 0x1e, sendinput.win32con.KEYEVENTF_SCANCODE)
        with patch.object(sendinput, "_post_mouse_input", return_value=1) as mouse:
            sendinput.send_mouse_motion(1, -1)
            self.assertEqual(mouse.call_args.args[0], 123)
        self.assertEqual(sendinput.send_key(0x41, 0x1e, 0, use_profile_target=False, native=True), 1)
        self.native.assert_called_once()
        self.client.connect.assert_not_called()

    def test_disabled_or_unavailable_bridge_preserves_windows_delivery(self):
        self.config.maestro_enabled = False
        self.assertEqual(sendinput.send_key(0x41, 0x1e, 0), 1)
        self.client.connect.assert_not_called()
        self.config.maestro_enabled = True
        self.client.connect.side_effect = ConnectionError("No local HID endpoint")
        self.assertEqual(sendinput.send_key(0x41, 0x1e, sendinput.KEYEVENTF_KEYUP), 1)
        with self.assertLogs("system", level="WARNING"):
            self.assertEqual(sendinput.send_key(0x42, 0x30, 0), 1)
        self.assertEqual(sendinput.send_key(0x42, 0x30, sendinput.KEYEVENTF_KEYUP), 1)
        self.assertEqual(self.native.call_count, 4)
        self.client.connect.assert_called_once()

    def test_desktop_output_requires_the_keyboard_and_mouse_protocol(self):
        from gremlin import maestro_hid

        for case in ("missing endpoint", "endpoint disappeared", "legacy handshake", "different server", "supported"):
            with self.subTest(case=case):
                sendinput._maestro_output = sendinput._MaestroDesktopOutput()
                client = self.hid_client_type()
                self.client_factory.return_value = client
                self.native.reset_mock()
                self.capture.reset_mock()
                pipe = Mock()
                greetings = (0, b"\x01" if case == "legacy handshake" else b"\x02")
                missing = maestro_hid.pywintypes.error(2, "CreateFile", "Pipe not found")
                with (
                    patch.object(maestro_hid, "_wait_named_pipe", return_value=case != "missing endpoint") as probe,
                    patch.object(maestro_hid.psutil, "win_service_get", return_value=Mock(pid=Mock(return_value=42))),
                    patch.object(maestro_hid.win32file, "CreateFile", return_value=pipe,
                                 side_effect=missing if case == "endpoint disappeared" else None) as open_pipe,
                    patch.object(maestro_hid.win32pipe, "GetNamedPipeServerProcessId",
                                 return_value=99 if case == "different server" else 42),
                    patch.object(maestro_hid.win32file, "ReadFile", side_effect=[greetings, (0, b"\x00"), (0, b"\x00")]),
                    patch.object(maestro_hid.win32file, "WriteFile", side_effect=lambda _, data: (0, len(data))) as write,
                    patch.object(sendinput.syslog, "warning"),
                    patch.object(sendinput.syslog, "info") as info,
                ):
                    try:
                        sendinput.send_key(0x41, 0x1e, 0)
                        sendinput.send_mouse_motion(2, -1)
                        probe.assert_called_once_with(self.hid_client_type.PIPE, 1)
                        if case == "missing endpoint":
                            open_pipe.assert_not_called()
                        else:
                            self.assertEqual(open_pipe.call_args.args[0], self.hid_client_type.PIPE)
                        if case == "supported":
                            self.assertEqual(write.call_args_list, [
                                call(pipe, b"\x01\x00\x04"),
                                call(pipe, b"\x02\x00\x02\x00\xff\xff\x00\x00"),
                            ])
                            self.capture.assert_called_once_with()
                            self.native.assert_not_called()
                            info.assert_called_once_with(
                                "MAESTRO HID: keyboard/mouse pipe handshake accepted (protocol %d, Bridge PID %d)", 2, 42,
                            )
                        else:
                            info.assert_not_called()
                            write.assert_not_called()
                            self.capture.assert_not_called()
                            self.assertEqual(self.native.call_count, 2)
                    finally:
                        sendinput.close_maestro_output()
                if case not in ("missing endpoint", "endpoint disappeared"):
                    pipe.Close.assert_called_once_with()

    def test_device_capture_filters_bridge_reports_only(self):
        from gremlin import raw_input, windows_event_hook

        def device_name(handle, _command, buffer, size):
            if buffer is None:
                size._obj.value = 100
                return 0
            buffer.value = {1: r"HID\VID_0001&PID_4901", 2: r"HID\VID_1234&PID_4901"}[handle]
            return len(buffer.value)

        def raw_key(handle):
            def get_raw(_, __, data, *args):
                event = data._obj
                event.header.dwType = raw_input.RawInputCon.RIM_TYPEKEYBOARD
                event.header.hDevice = handle
                event.data.keyboard.vKey = 0x41
                event.data.keyboard.MakeCode = 0x1e
            return get_raw

        raw_input._is_maestro_output.cache_clear()
        self.addCleanup(raw_input._is_maestro_output.cache_clear)
        with (
            patch.object(raw_input, "maestro_capture_active", return_value=True),
            patch.object(raw_input, "_GetRawInputDeviceName", side_effect=device_name),
            patch.object(raw_input, "GetRawInputData", side_effect=raw_key(1)) as get_raw,
            patch.object(windows_event_hook, "dispatch_raw_key") as key,
        ):
            raw_input.handle_raw_input(0)
            key.assert_not_called()
            get_raw.side_effect = raw_key(2)
            raw_input.handle_raw_input(0)
            key.assert_called_once_with(0x41, 0x1e, False, True)


class InputChecks(unittest.TestCase):
    def setUp(self):
        self.events = []
        self.timeline = []
        self.native = Mock(side_effect=self.capture)
        self.native_patch = patch.object(sendinput, "_SendInput", self.native)
        self.native_patch.start()
        self.addCleanup(self.native_patch.stop)

    def capture(self, count, buffer, size):
        self.assertEqual(size, ctypes.sizeof(sendinput._INPUT))
        pointer = ctypes.cast(buffer, ctypes.POINTER(sendinput._INPUT))
        for index in range(count):
            event = sendinput._INPUT.from_buffer_copy(pointer[index])
            self.events.append(event)
            self.timeline.append((event.union.mi.dwFlags, event.union.mi.mouseData))
        return count

    def test_windows_structure_layout(self):
        is_64_bit = ctypes.sizeof(ctypes.c_void_p) == 8
        self.assertEqual(ctypes.sizeof(sendinput._INPUT), 40 if is_64_bit else 28)
        self.assertEqual(sendinput._INPUT.union.offset, 8 if is_64_bit else 4)
        self.assertEqual(ctypes.sizeof(sendinput._MOUSEINPUT), 32 if is_64_bit else 24)
        self.assertEqual(ctypes.sizeof(sendinput._KEYBDINPUT), 24 if is_64_bit else 16)

    def test_native_signature(self):
        module = load_sendinput()
        native = module._SendInput
        self.assertEqual(native.argtypes, (
            ctypes.wintypes.UINT, ctypes.POINTER(module._INPUT), ctypes.c_int,
        ))
        self.assertIs(native.restype, ctypes.wintypes.UINT)

    def test_ctypes_stdcall_boundary(self):
        received = []
        signature = ctypes.WINFUNCTYPE(
            ctypes.wintypes.UINT, ctypes.wintypes.UINT,
            ctypes.POINTER(sendinput._INPUT), ctypes.c_int,
        )

        @signature
        def native(count, inputs, size):
            received.append((count, size, [inputs[index].type for index in range(count)]))
            return count

        with patch.object(sendinput, "_SendInput", native):
            sendinput.send_mouse_motion(5, -5)
            sendinput.send_key(0x41, 0x1E, 2)
            self.assertEqual(sendinput._send_input(
                sendinput._mouse_input(1), sendinput._keyboard_input(0x41, 0x1E, 2),
            ), 2)
        size = ctypes.sizeof(sendinput._INPUT)
        self.assertEqual(received, [(1, size, [0]), (1, size, [1]), (2, size, [0, 1])])

    def test_single_input_uses_original_buffer(self):
        event = sendinput._mouse_input(sendinput.MOUSEEVENTF_MOVE, -20, 30)
        self.assertEqual(sendinput._send_input(event), 1)
        self.assertIs(self.native.call_args.args[1]._obj, event)
        actual = self.events[0]
        self.assertEqual(actual.type, sendinput.INPUT_MOUSE)
        self.assertEqual((actual.union.mi.dx, actual.union.mi.dy), (-20, 30))
        self.assertEqual(actual.union.mi.time, 0)
        self.assertFalse(actual.union.mi.dwExtraInfo)

    def test_batch_preserves_order_and_keyboard_flags(self):
        flags = sendinput.KEYEVENTF_KEYUP | sendinput.KEYEVENTF_EXTENDEDKEY
        mouse = sendinput._mouse_input(sendinput.MOUSEEVENTF_LEFTDOWN)
        keyboard = sendinput._keyboard_input(0x41, 0x1E, flags)
        self.assertEqual(sendinput._send_input(mouse, keyboard), 2)
        self.assertEqual([event.type for event in self.events], [0, 1])
        actual = self.events[1].union.ki
        self.assertEqual((actual.wVk, actual.wScan, actual.dwFlags), (0x41, 0x1E, flags))
        self.assertEqual(actual.time, 0)
        self.assertFalse(actual.wExtraInfo)

    def test_empty_batch_does_not_call_windows(self):
        self.assertEqual(sendinput._send_input(), 0)
        self.native.assert_not_called()

    def test_native_result_is_returned(self):
        self.native.side_effect = None
        self.native.return_value = 0
        self.assertEqual(sendinput._send_input(sendinput._mouse_input(1)), 0)
        self.native.return_value = 1
        self.assertEqual(sendinput._send_input(sendinput._mouse_input(1), sendinput._mouse_input(2)), 1)

    def test_public_keyboard_and_motion_helpers(self):
        sendinput.send_key(0x41, 0x1E, sendinput.KEYEVENTF_KEYUP)
        sendinput.send_mouse_motion(-15, 25)
        self.assertEqual(self.events[0].type, sendinput.INPUT_KEYBOARD)
        mouse = self.events[1].union.mi
        self.assertEqual((mouse.dx, mouse.dy, mouse.dwFlags), (-15, 25, sendinput.MOUSEEVENTF_MOVE))

    def test_absolute_position_reads_current_screen_dimensions(self):
        with patch.object(sendinput.win32api, "GetSystemMetrics", side_effect=[1920, 1080, 2560, 1440]):
            sendinput.send_mouse_position(960, 540)
            sendinput.send_mouse_position(1280, 720)
        for event in self.events:
            mouse = event.union.mi
            self.assertEqual((mouse.dx, mouse.dy), (32767, 32767))
            self.assertEqual(mouse.dwFlags, sendinput.MOUSEEVENTF_ABSOLUTE | sendinput.MOUSEEVENTF_MOVE)

    def button_cases(self):
        return (
            (MouseButton.Left, sendinput.MOUSEEVENTF_LEFTDOWN, sendinput.MOUSEEVENTF_LEFTUP, 0),
            (MouseButton.Right, sendinput.MOUSEEVENTF_RIGHTDOWN, sendinput.MOUSEEVENTF_RIGHTUP, 0),
            (MouseButton.Middle, sendinput.MOUSEEVENTF_MIDDLEDOWN, sendinput.MOUSEEVENTF_MIDDLEUP, 0),
            (MouseButton.Back, sendinput.MOUSEEVENTF_XDOWN, sendinput.MOUSEEVENTF_XUP, sendinput.XBUTTON1),
            (MouseButton.Forward, sendinput.MOUSEEVENTF_XDOWN, sendinput.MOUSEEVENTF_XUP, sendinput.XBUTTON2),
        )

    def test_button_press_and_release(self):
        for button, down, up, data in self.button_cases():
            with self.subTest(button=button):
                self.timeline.clear()
                sendinput.mouse_press(button)
                sendinput.mouse_release(button)
                self.assertEqual(self.timeline, [(down, data), (up, data)])

    def test_double_click_preserves_event_order_and_delays(self):
        for button, down, up, data in self.button_cases():
            with self.subTest(button=button), \
                    patch.object(sendinput.time, "sleep", side_effect=lambda delay: self.timeline.append(("sleep", delay))):
                self.timeline.clear()
                sendinput.mouse_press_double_click(button, 0.025)
                self.assertEqual(self.timeline, [
                    (down, data), ("sleep", 0.025), (up, data), ("sleep", 0.025),
                    (down, data), ("sleep", 0.025), (up, data),
                ])

    def test_unsupported_buttons_do_not_send_or_sleep(self):
        with patch.object(sendinput.time, "sleep") as sleep:
            for button in (MouseButton.NotSet, MouseButton.WheelUp, 999, None):
                sendinput.mouse_press(button)
                sendinput.mouse_release(button)
                sendinput.mouse_press_double_click(button)
        self.native.assert_not_called()
        sleep.assert_not_called()

    def test_directional_wheel_helpers_use_signed_dword_deltas(self):
        sendinput.send_mouse_wheel_up()
        sendinput.send_mouse_wheel_down()
        sendinput.send_mouse_wheel_left()
        sendinput.send_mouse_wheel_right()
        self.assertEqual([
            (event.union.mi.dwFlags, ctypes.c_int32(event.union.mi.mouseData).value)
            for event in self.events
        ], [
            (sendinput.MOUSEEVENTF_WHEEL, 120), (sendinput.MOUSEEVENTF_WHEEL, -120),
            (sendinput.MOUSEEVENTF_HWHEEL, -120), (sendinput.MOUSEEVENTF_HWHEEL, 120),
        ])

    def test_wheel_factors_preserve_sign_and_magnitude(self):
        for factor in (-3, 0, 2):
            sendinput.mouse_wheel(factor)
            sendinput.mouse_h_wheel(factor)
        self.assertEqual([
            ctypes.c_int32(event.union.mi.mouseData).value for event in self.events
        ], [-360, -360, 0, 0, 240, 240])

    def test_simultaneous_senders_do_not_change_cached_payloads(self):
        barrier = threading.Barrier(5)

        def send(case):
            button, down, up, data = case
            barrier.wait(timeout=2)
            for _ in range(20):
                sendinput.mouse_press(button)
                sendinput.mouse_release(button)

        with ThreadPoolExecutor(max_workers=5) as executor:
            list(executor.map(send, self.button_cases()))
        self.assertEqual(len(self.events), 200)
        for _, down, up, data in self.button_cases():
            self.assertEqual(self.timeline.count((down, data)), 20)
            self.assertEqual(self.timeline.count((up, data)), 20)


class MotionChecks(unittest.TestCase):
    def setUp(self):
        self.clock = SimpleNamespace(monotonic=Mock(return_value=100.0))
        clock_patch = patch.object(sendinput, "time", self.clock)
        clock_patch.start()
        self.addCleanup(clock_patch.stop)

    def test_motion_discretization_and_axis_intervals(self):
        motion = sendinput.MouseMotion(150, -50)
        self.assertEqual(motion(), (2, -1))
        self.clock.monotonic.return_value = 100.015
        self.assertEqual(motion(), (2, 0))
        self.clock.monotonic.return_value = 100.025
        self.assertEqual(motion(), (0, -1))

    def test_zero_and_negligible_motion(self):
        for dx, dy in ((0, 0), (None, None), (1e-8, -1e-8)):
            with self.subTest(dx=dx, dy=dy):
                self.assertEqual(sendinput.MouseMotion(dx, dy)(), (0, 0))
        self.clock.monotonic.assert_not_called()

    def test_fixed_motion_waits_for_interval_and_recovers_after_pause(self):
        motion = sendinput.FixedMouseMotion(3, -4, rate=0.5)
        for timestamp, expected in (
            (100.0, (3, -4)), (100.49, (0, 0)), (100.5, (3, -4)),
            (105.0, (3, -4)), (105.1, (0, 0)),
        ):
            with self.subTest(timestamp=timestamp):
                self.clock.monotonic.return_value = timestamp
                self.assertEqual(motion(), expected)

    def test_fixed_default_interval_and_updates(self):
        motion = sendinput.FixedMouseMotion(None, 4)
        self.assertEqual(motion(), (0, 4))
        motion.set_dx(-7)
        motion.set_dy(2)
        self.clock.monotonic.return_value = 101.0
        self.assertEqual(motion(), (-7, 2))

    def test_nonpositive_fixed_rate_emits_on_every_call(self):
        for rate in (0, -1):
            with self.subTest(rate=rate):
                motion = sendinput.FixedMouseMotion(2, 3, rate=rate)
                self.assertEqual(motion(), (2, 3))
                self.assertEqual(motion(), (2, 3))

    def test_acceleration_reaches_maximum_without_repeated_trigonometry(self):
        motion = sendinput.AcceleratedMouseMotion(90, 10, 20, 0.1)
        with patch.object(sendinput.math, "cos", wraps=math.cos) as cosine, \
                patch.object(sendinput.math, "sin", wraps=math.sin) as sine:
            for step in range(15):
                self.clock.monotonic.return_value = 100.0 + step * 0.01
                motion()
                self.assertAlmostEqual(motion.current_velocity, min(20, 11 + step))
                self.assertAlmostEqual(motion.dx, motion.current_velocity)
                self.assertAlmostEqual(motion.dy, 0)
        cosine.assert_not_called()
        sine.assert_not_called()

    def test_maximum_speed_avoids_recalculating_steps(self):
        motion = sendinput.AcceleratedMouseMotion(45, 20, 20, 1)
        with patch.object(motion, "_compute_values", wraps=motion._compute_values) as compute:
            for _ in range(10):
                motion()
        compute.assert_not_called()

    def test_direction_changes_at_maximum_speed(self):
        motion = sendinput.AcceleratedMouseMotion(90, 20, 20, 1)
        motion.set_direction(180)
        self.assertEqual(motion(), (0, 1))
        self.assertAlmostEqual(motion.dx, 0)
        self.assertAlmostEqual(motion.dy, 20)

    def test_instant_acceleration_remains_capped(self):
        motion = sendinput.AcceleratedMouseMotion(270, 5, 15, 0)
        motion()
        self.assertEqual(motion.current_velocity, 15)
        self.assertAlmostEqual(motion.dx, -15)


class ControllerChecks(unittest.TestCase):
    def make_controller(self):
        controller = object.__new__(sendinput.MouseController.klass)
        controller._motion_type = sendinput.MotionType.Fixed
        controller._delta_generator = None
        controller._accel_generator = None
        controller._stop = threading.Event()
        controller._motion_condition = threading.Condition()
        controller._thread = None
        return controller

    def test_partial_axis_updates_preserve_other_axis(self):
        controller = self.make_controller()
        controller.set_absolute_motion(10, 20)
        generator = controller._delta_generator
        controller.set_absolute_motion(dy=-5)
        controller.set_absolute_motion(dx=0)
        controller.set_absolute_motion()
        self.assertIs(controller._delta_generator, generator)
        self.assertEqual((generator.dx, generator.dy), (0, -5))

    def test_fixed_mode_does_not_resume_stale_acceleration(self):
        controller = self.make_controller()
        controller._accel_generator = Mock(return_value=(5, 6))
        with patch.object(sendinput, "send_mouse_motion") as send, \
                patch.object(controller._motion_condition, "wait", side_effect=controller._stop.set) as idle_wait, \
                patch.object(controller._stop, "wait") as tick_wait:
            controller._control_loop()
        controller._accel_generator.assert_not_called()
        send.assert_not_called()
        idle_wait.assert_called_once_with()
        tick_wait.assert_not_called()

    def test_control_loop_sends_motion_and_waits_each_tick(self):
        controller = self.make_controller()
        controller._motion_type = sendinput.MotionType.Accelerated
        controller._accel_generator = Mock(side_effect=[(2.9, -3.9), (0, 0)], current_velocity=1, max_velocity=10)
        with patch.object(sendinput, "send_mouse_motion") as send, \
                patch.object(controller._stop, "wait") as tick_wait:
            tick_wait.side_effect = lambda delay: controller._stop.set() if controller._accel_generator.call_count == 2 else None
            controller._control_loop()
        send.assert_called_once_with(2, -3)
        self.assertEqual(tick_wait.call_args_list, [call(0.01), call(0.01)])

    def test_stop_interrupts_long_wait_and_allows_restart(self):
        controller = self.make_controller()
        controller._delta_generator = sendinput.FixedMouseMotion(1, 0, rate=0)
        emitted = threading.Event()
        util = SimpleNamespace(safeJoin=lambda thread: thread.join(timeout=1))
        with patch.object(sendinput, "gremlin", SimpleNamespace(util=util)), \
                patch.object(sendinput.MouseMotion, "delta_t", 10), \
                patch.object(sendinput, "send_mouse_motion", side_effect=lambda *args: emitted.set()):
            try:
                for _ in range(2):
                    emitted.clear()
                    controller.start()
                    thread = controller._thread
                    controller.start()
                    self.assertIs(controller._thread, thread)
                    self.assertTrue(emitted.wait(timeout=1))
                    controller.stop()
                    self.assertFalse(thread.is_alive())
                    self.assertFalse(controller.started)
            finally:
                controller.stop()

    def test_idle_worker_blocks_until_motion_arrives_and_stops_when_idle(self):
        controller = self.make_controller()
        idle = threading.Event()
        emitted = threading.Event()
        original_wait = controller._motion_condition.wait

        def wait(timeout=None):
            self.assertIsNone(timeout)
            idle.set()
            return original_wait(timeout)

        util = SimpleNamespace(safeJoin=lambda thread: thread.join(timeout=1))
        with patch.object(sendinput, "gremlin", SimpleNamespace(util=util)), \
                patch.object(controller._motion_condition, "wait", side_effect=wait) as idle_wait, \
                patch.object(controller._stop, "wait", wraps=controller._stop.wait) as tick_wait, \
                patch.object(sendinput, "send_mouse_motion", side_effect=lambda *args: emitted.set()) as send:
            try:
                controller.start()
                self.assertTrue(idle.wait(timeout=1))
                self.assertEqual(idle_wait.call_count, 1)
                tick_wait.assert_not_called()
                send.assert_not_called()
                idle.clear()
                controller.set_absolute_motion(10, -20)
                self.assertTrue(emitted.wait(timeout=1))
                send.assert_called_with(1, -1)
                controller.set_absolute_motion(0, 0)
                self.assertTrue(idle.wait(timeout=1))
                thread = controller._thread
                controller.stop()
                self.assertFalse(thread.is_alive())
                self.assertFalse(controller.started)
            finally:
                controller.stop()

    def test_acceleration_from_zero_does_not_get_mistaken_for_idle(self):
        controller = self.make_controller()
        controller.set_accelerated_motion(90, 0, 100, 0.1)
        emitted = threading.Event()
        util = SimpleNamespace(safeJoin=lambda thread: thread.join(timeout=1))
        with patch.object(sendinput, "gremlin", SimpleNamespace(util=util)), \
                patch.object(sendinput, "send_mouse_motion", side_effect=lambda *args: emitted.set()) as send:
            try:
                controller.start()
                self.assertTrue(emitted.wait(timeout=1))
                self.assertGreater(send.call_args.args[0], 0)
            finally:
                controller.stop()

    def test_zero_accelerated_motion_blocks_without_timed_ticks(self):
        controller = self.make_controller()
        controller.set_accelerated_motion(90, 0, 0, 1)
        with patch.object(controller._motion_condition, "wait", side_effect=controller._stop.set) as idle_wait, \
                patch.object(controller._stop, "wait") as tick_wait, \
                patch.object(sendinput, "send_mouse_motion") as send:
            controller._control_loop()
        idle_wait.assert_called_once_with()
        tick_wait.assert_not_called()
        send.assert_not_called()

    def test_fixed_interval_gaps_do_not_put_active_motion_to_sleep(self):
        controller = self.make_controller()
        controller.set_absolute_motion(2, 3)
        clock = SimpleNamespace(monotonic=Mock(side_effect=[100.0, 100.1, 101.0]))
        ticks = []

        def wait(delay):
            ticks.append(delay)
            if len(ticks) == 3:
                controller._stop.set()

        with patch.object(sendinput, "time", clock), \
                patch.object(controller._stop, "wait", side_effect=wait), \
                patch.object(controller._motion_condition, "wait", side_effect=AssertionError("active motion slept indefinitely")), \
                patch.object(sendinput, "send_mouse_motion") as send:
            controller._control_loop()
        self.assertEqual(send.call_args_list, [call(1, 1), call(1, 1)])
        self.assertEqual(ticks, [.01, .01, .01])

    def test_motion_updates_keep_the_existing_active_tick(self):
        controller = self.make_controller()
        controller.set_absolute_motion(200, 300)
        ticks = []

        def wait(delay):
            ticks.append(delay)
            if len(ticks) == 1:
                controller.set_absolute_motion(dx=-700)
            else:
                controller._stop.set()

        with patch.object(sendinput, "time", SimpleNamespace(monotonic=Mock(side_effect=[100.0, 100.02]))), \
                patch.object(controller._stop, "wait", side_effect=wait), \
                patch.object(sendinput, "send_mouse_motion") as send:
            controller._control_loop()
        self.assertEqual(send.call_args_list, [call(2, 3), call(-7, 3)])
        self.assertEqual(ticks, [.01, .01])

    def test_profile_restart_replaces_worker_and_accepts_axis_motion(self):
        controller = self.make_controller()
        stop_event = controller._stop
        idle = threading.Event()
        original_wait = controller._motion_condition.wait

        def wait(timeout=None):
            idle.set()
            return original_wait(timeout)

        util = SimpleNamespace(safeJoin=lambda thread: thread.join(timeout=1))
        with patch.object(sendinput, "gremlin", SimpleNamespace(util=util)), \
                patch.object(controller._motion_condition, "wait", side_effect=wait):
            try:
                controller.start()
                self.assertTrue(idle.wait(timeout=1))
                thread = controller._thread
                controller.start_profile()
                self.assertFalse(thread.is_alive())
                self.assertTrue(controller.started)
                self.assertIs(controller._stop, stop_event)
                self.assertIsNone(controller._delta_generator)
                self.assertIsNone(controller._accel_generator)
                emitted = threading.Event()
                with patch.object(sendinput, "send_mouse_motion", side_effect=lambda *args: emitted.set()):
                    controller.set_absolute_motion(None, -15)
                    self.assertTrue(emitted.wait(timeout=1))
                    controller._profile_stop()
                self.assertFalse(controller.started)
                self.assertIs(controller._stop, stop_event)
            finally:
                controller.stop()

    def test_stop_from_input_callback_does_not_join_the_current_thread(self):
        controller = self.make_controller()
        controller.set_absolute_motion(1, 0)
        with patch.object(sendinput, "send_mouse_motion", side_effect=lambda *args: controller.stop()):
            controller.start()
            thread = controller._thread
            if thread is not None:
                thread.join(timeout=1)
                self.assertFalse(thread.is_alive())
            self.assertFalse(controller.started)

    def test_start_failure_keeps_controller_restartable(self):
        controller = self.make_controller()
        for factory in (Mock(side_effect=RuntimeError("start failed")), Mock(return_value=SimpleNamespace(start=Mock(side_effect=RuntimeError("start failed"))))):
            with self.subTest(factory=factory), patch.object(sendinput, "threading", SimpleNamespace(Thread=factory)):
                with self.assertRaisesRegex(RuntimeError, "start failed"):
                    controller.start()
            self.assertIsNone(controller._thread)
            self.assertTrue(controller._stop.is_set())

    def test_stop_keeps_live_thread_reference_until_it_exits(self):
        controller = self.make_controller()
        thread = SimpleNamespace(is_alive=Mock(return_value=True))
        controller._thread = thread
        util = SimpleNamespace(safeJoin=Mock())
        with patch.object(sendinput, "gremlin", SimpleNamespace(util=util)):
            controller.stop()
            self.assertIs(controller._thread, thread)
            controller.start()
            self.assertIs(controller._thread, thread)
            self.assertTrue(controller._stop.is_set())
            thread.is_alive.return_value = False
            controller.stop()
            self.assertIsNone(controller._thread)

    def test_simultaneous_starts_create_only_one_worker(self):
        controller = self.make_controller()
        barrier = threading.Barrier(3)
        factory = Mock(wraps=threading.Thread)
        thread_api = SimpleNamespace(Thread=factory, current_thread=threading.current_thread)
        util = SimpleNamespace(safeJoin=lambda thread: thread.join(timeout=1))

        def start():
            barrier.wait(timeout=1)
            controller.start()

        callers = [threading.Thread(target=start) for _ in range(2)]
        with patch.object(sendinput, "threading", thread_api), \
                patch.object(sendinput, "gremlin", SimpleNamespace(util=util)):
            try:
                for caller in callers:
                    caller.start()
                barrier.wait(timeout=1)
                for caller in callers:
                    caller.join(timeout=1)
                    self.assertFalse(caller.is_alive())
                self.assertEqual(factory.call_count, 1)
                self.assertTrue(controller.started)
            finally:
                controller.stop()


if __name__ == "__main__":
    unittest.main()
