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


"""new m77T128+

   HID pipe dispatcher for keyboard/mouse and other devices - uses the HID virtual drivers if available (via the GEX bridge) and a specific process is not targetted

   Note: HID pipe requires elevated rights in debug mode, using the launcher option via ctrl-shift-D.  Packaged clients do not.

"""

import ctypes
import ctypes.wintypes
import enum
import logging
import math
import os
import threading
import time

import win32api
import win32con
import win32gui

import gremlin.util
from gremlin.singleton_decorator import SingletonDecorator
from gremlin.types import MouseButton

"""Defines flags used when specifying MOUSEINPUT structures.

https://msdn.microsoft.com/en-us/library/ms646273(v=VS.85).aspx
"""
WHEEL_DELTA = 120
XBUTTON1 = 0x0001
XBUTTON2 = 0x0002
MOUSEEVENTF_ABSOLUTE = 0x8000
MOUSEEVENTF_MOVE = 0x0001
MOUSEEVENTF_MOVE_NOCOALESCE = 0x2000
MOUSEEVENTF_LEFTDOWN = 0x0002
MOUSEEVENTF_LEFTUP = 0x0004
MOUSEEVENTF_RIGHTDOWN = 0x0008
MOUSEEVENTF_RIGHTUP = 0x0010
MOUSEEVENTF_MIDDLEDOWN = 0x0020
MOUSEEVENTF_MIDDLEUP = 0x0040
MOUSEEVENTF_VIRTUALDESK = 0x4000
MOUSEEVENTF_WHEEL = 0x0800
MOUSEEVENTF_HWHEEL = 0x1000
MOUSEEVENTF_XDOWN = 0x0080
MOUSEEVENTF_XUP = 0x0100
WM_MOUSEHWHEEL = 0x020E
WM_XBUTTONDOWN = 0x020B
WM_XBUTTONUP = 0x020C
MK_XBUTTON1 = 0x0020
MK_XBUTTON2 = 0x0040

KEYEVENTF_KEYUP = 0x0002
KEYEVENTF_EXTENDEDKEY = 0x0001


"""Defines data structure type for INPUT structures.

https://msdn.microsoft.com/en-us/library/ms646270(v=vs.85).aspx
"""
INPUT_MOUSE = 0
INPUT_KEYBOARD = 1

syslog = logging.getLogger("system")


class MotionType(enum.Enum):
    """Mouse motion types available."""

    Fixed = (1,)
    Accelerated = 2


class MouseMotion:
    """Base class of all mouse motion behaviours."""

    # Time step between calls
    delta_t = 0.01

    def __init__(self, dx=0, dy=0):
        """Creates a new instance.

        :param dx motion along the x axis in pixels per second
        :param dy motion along the y axis in pixels per second
        """
        self.dx = dx if dx is not None else 0
        self.dy = dy if dy is not None else 0

        self._tick_dx_value, self._tick_dx_time = self._compute_values(self.dx)
        self._tick_dy_value, self._tick_dy_time = self._compute_values(self.dy)

        self._dx_timestamp = 0
        self._dy_timestamp = 0

    def __call__(self):
        """Returns the change in x and y for this point in time.

        :return dx, dy for this time point
        """
        if self._tick_dx_value == 0 and self._tick_dy_value == 0:
            return 0, 0

        delta_x = 0
        delta_y = 0

        cur_time = time.monotonic()
        if self._dx_timestamp < cur_time:
            delta_x = self._tick_dx_value
            self._dx_timestamp = cur_time + self._tick_dx_time
        if self._dy_timestamp < cur_time:
            delta_y = self._tick_dy_value
            self._dy_timestamp = cur_time + self._tick_dy_time

        return delta_x, delta_y

    def _compute_values(self, delta):
        """Computes discretization values to send integer motions.

        :param delta the amount of change in pixels per second to discretize for
        """
        magnitude = abs(delta)
        magnitude = 0.0 if magnitude < 1e-6 else magnitude
        tick_value = math.ceil(magnitude * MouseMotion.delta_t)
        if tick_value == 0:
            tick_time = MouseMotion.delta_t
        else:
            tick_time = tick_value / magnitude
            tick_value = int(math.copysign(tick_value, delta))

        return tick_value, tick_time


class FixedMouseMotion(MouseMotion):
    """Motion generation with fixed speed - pixel ."""

    def __init__(self, dx, dy, rate=1.0):
        """Creates a new instance.

        :param dx motion along the x axis in pixels per rate
        :param dy motion along the y axis in pixels per rate
        :param rate: seconds between fixed steps, or None for pixels per second
        """
        super().__init__(dx, dy)
        self._call_time = None
        self._rate = None if rate is None else max(rate, 0)

    def set_dx(self, value):
        """Updates the x velocity.

        :param value speed in pixels per second along the x axis
        """
        if self._rate is None and value != self.dx:
            self._tick_dx_value, self._tick_dx_time = self._compute_values(value)
            if self.dx * value <= 0:
                self._dx_timestamp = 0
        self.dx = value

    def set_dy(self, value):
        """Updates the y velocity.

        :param value speed in pixels per second along the y axis
        """
        if self._rate is None and value != self.dy:
            self._tick_dy_value, self._tick_dy_time = self._compute_values(value)
            if self.dy * value <= 0:
                self._dy_timestamp = 0
        self.dy = value

    def __call__(self):
        if self._rate is None:
            return super().__call__()
        time_now = time.monotonic()
        if self._call_time is None or self._call_time <= time_now:
            self._call_time = time_now + self._rate  # next call time
            return self.dx, self.dy
        return 0, 0  # no movement as time hasn't lapsed


class AcceleratedMouseMotion(MouseMotion):
    """Motion generation with acceleration over time."""

    def __init__(self, direction, min_speed, max_speed, time_to_max_speed):
        """Creates a new instance.

        :param direction the direction of motion
        :param min_speed minimum speed in pixels per second
        :param max_speed maximum speed in pixels per second
        :param time_to_max_speed time to reach max_speed
        """
        super().__init__()

        self.min_velocity = min_speed
        self.max_velocity = max_speed
        # Make sure we don't get numerical issues with acceleration computation
        if time_to_max_speed < 0.001:
            self.acceleration = 1e6
        else:
            self.acceleration = (max_speed - min_speed) / time_to_max_speed

        self.current_velocity = self.min_velocity
        self.set_direction(direction)

    def set_direction(self, direction):
        """Sets the direction for which to emit position changes.

        :param direction new direction of travel
        """
        self.direction = direction - 90.0
        self._direction_x, self._direction_y = self._decompose_xy(self.direction, 1.0)
        self.dx = self._direction_x * self.current_velocity
        self.dy = self._direction_y * self.current_velocity
        self._tick_dx_value, self._tick_dx_time = self._compute_values(self.dx)
        self._tick_dy_value, self._tick_dy_time = self._compute_values(self.dy)

    def _decompose_xy(self, direction, value):
        """Returns x and y values corresponding to a direction and value.

        :param direction direction in degrees with 0 being pure motion along
            positive y
        :param value the length of the direction vector
        """
        radians = math.radians(direction)
        return value * math.cos(radians), value * math.sin(radians)

    def __call__(self):
        """Returns the change in x and y for this point in time.

        :return dx, dy for this time point
        """
        # Get values to return using current integration step values
        dx, dy = super().__call__()

        # Apply acceleration to obtain next integration step values
        velocity = min(self.max_velocity, self.current_velocity + self.acceleration * MouseMotion.delta_t)
        if velocity != self.current_velocity:
            self.current_velocity = velocity
            self.dx = self._direction_x * velocity
            self.dy = self._direction_y * velocity
            self._tick_dx_value, self._tick_dx_time = self._compute_values(self.dx)
            self._tick_dy_value, self._tick_dy_time = self._compute_values(self.dy)

        # Return cached values
        return dx, dy


@SingletonDecorator
class MouseController:
    """Centralizes sending mouse events in a organized manner."""

    def __init__(self):
        """Creates a new instance."""
        import gremlin.event_handler

        self._motion_type = MotionType.Fixed
        self._delta_generator = None
        self._accel_generator = None
        self._is_running = False
        self._stop = threading.Event()
        self._motion_condition = threading.Condition()
        self._thread = None
        el = gremlin.event_handler.EventListener()
        el.profile_stop.connect(self._profile_stop)

    def start_profile(self):
        """Reset before starting so profile_start callbacks can submit motion."""
        self._profile_stop()
        self.start()

    def _profile_stop(self):
        self.stop()
        with self._motion_condition:
            self._delta_generator = None
            self._accel_generator = None

    def set_absolute_motion(self, dx=None, dy=None):
        """Configures a motion using absolute velocities.

        If dx / dy are set to None their values will not be updated.

        :param dx velocity along the x axis in pixels per second
        :param dy velocity along the y axis in pixels per second
        """
        with self._motion_condition:
            self._motion_type = MotionType.Fixed
            if self._delta_generator is None:
                self._delta_generator = FixedMouseMotion(dx, dy, rate=None)
            else:
                if dx is not None:
                    self._delta_generator.set_dx(dx)
                if dy is not None:
                    self._delta_generator.set_dy(dy)
            self._motion_condition.notify()

    def set_accelerated_motion(self, direction, min_speed, max_speed, time_to_max_speed):
        """Configures a motion using acceleration.

        :param direction the direction of motion
        :param min_speed minimum speed in pixels per second
        :param max_speed maximum speed in pixels per second
        :param time_to_max_speed time to reach max_speed
        """
        with self._motion_condition:
            self._motion_type = MotionType.Accelerated
            self._accel_generator = AcceleratedMouseMotion(direction, min_speed, max_speed, time_to_max_speed)
            self._motion_condition.notify()

    def start(self):
        """Starts the thread that will send motions when required."""
        with self._motion_condition:
            if not self._thread or not self._thread.is_alive():
                self._stop.clear()
                try:
                    thread = threading.Thread(target=self._control_loop, name="MouseController", daemon=False)
                    self._thread = thread
                    thread.start()
                except BaseException:
                    self._thread = None
                    self._stop.set()
                    raise
                syslog.info("MouseController: start")

    @property
    def started(self) -> bool:
        """true if controller is running"""
        thread = self._thread
        return thread is not None and thread.is_alive()

    def stop(self):
        """Stops the thread that sends motion events."""
        with self._motion_condition:
            thread = self._thread
            self._stop.set()
            self._motion_condition.notify_all()
        if thread is not None and thread is not threading.current_thread():
            gremlin.util.safeJoin(thread)
            with self._motion_condition:
                if not thread.is_alive() and self._thread is thread:
                    self._thread = None
            syslog.info("MouseController: stop")

    def _control_loop(self):
        """Loop responsible for creating and sending mouse motion events."""

        try:
            while True:
                with self._motion_condition:
                    while not self._stop.is_set():
                        if self._motion_type == MotionType.Fixed:
                            generator = self._delta_generator
                            active = generator is not None and (generator.dx or generator.dy)
                        else:
                            generator = self._accel_generator
                            # A zero starting speed can still accelerate into motion.
                            active = generator is not None and (generator.current_velocity or generator.max_velocity)
                        if active:
                            dx, dy = generator()
                            break
                        self._motion_condition.wait()
                    else:
                        return

                # Native input hooks can reenter the controller; release the
                # motion lock before sending input or waiting for the next tick.
                if not self._stop.is_set() and (dx or dy):
                    send_mouse_motion(int(dx), int(dy))
                self._stop.wait(MouseMotion.delta_t)
        finally:
            with self._motion_condition:
                if self._thread is threading.current_thread():
                    self._thread = None


class _MOUSEINPUT(ctypes.Structure):
    """Defines the MOUSEINPUT structure.

    https://msdn.microsoft.com/en-us/library/ms646273(v=VS.85).aspx
    """

    _fields_ = (
        ("dx", ctypes.wintypes.LONG),
        ("dy", ctypes.wintypes.LONG),
        ("mouseData", ctypes.wintypes.DWORD),
        ("dwFlags", ctypes.wintypes.DWORD),
        ("time", ctypes.wintypes.DWORD),
        ("dwExtraInfo", ctypes.POINTER(ctypes.wintypes.ULONG)),
    )


class _KEYBDINPUT(ctypes.Structure):
    """Defines the KEYBDINPUT structure.

    https://msdn.microsoft.com/en-us/library/ms646271(v=vs.85).aspx
    """

    _fields_ = (
        ("wVk", ctypes.wintypes.WORD),
        ("wScan", ctypes.wintypes.WORD),
        ("dwFlags", ctypes.wintypes.DWORD),
        ("time", ctypes.wintypes.DWORD),
        ("wExtraInfo", ctypes.POINTER(ctypes.wintypes.ULONG)),
    )


def _keyboard_input(virtual_key, scan_code, flags):
    value = _INPUT()
    value.type = INPUT_KEYBOARD
    keyboard = value.union.ki
    keyboard.wVk = virtual_key
    keyboard.wScan = scan_code
    keyboard.dwFlags = flags
    return value


class _INPUTunion(ctypes.Union):
    """Defines the INPUT union type.

    https://msdn.microsoft.com/en-us/library/ms646270(v=vs.85).aspx
    """

    _fields_ = (("mi", _MOUSEINPUT), ("ki", _KEYBDINPUT))


class _INPUT(ctypes.Structure):
    """Defines the INPUT structure.

    https://msdn.microsoft.com/en-us/library/ms646270(v=vs.85).aspx
    """

    _fields_ = (("type", ctypes.wintypes.DWORD), ("union", _INPUTunion))


_INPUT_SIZE = ctypes.sizeof(_INPUT)
_SendInput = ctypes.windll.user32.SendInput
_SendInput.argtypes = (ctypes.wintypes.UINT, ctypes.POINTER(_INPUT), ctypes.c_int)
_SendInput.restype = ctypes.wintypes.UINT


def send_mouse_motion(dx, dy):
    """sends mouse relative motion"""
    # https://learn.microsoft.com/en-us/windows/win32/api/winuser/nf-winuser-mouse_event
    _send_input(_mouse_input(MOUSEEVENTF_MOVE, dx, dy))


def send_mouse_position(x, y, *, use_profile_target=True, precise=True, native=False):
    """sends absolute coordinates"""
    # https://learn.microsoft.com/en-us/windows/win32/api/winuser/nf-winuser-mouse_event

    from gremlin.process import profile_output_window

    target = profile_output_window() if use_profile_target else None
    if target is not None:
        if target:
            try:
                _, _, width, height = win32gui.GetClientRect(target)
                mouse = _mouse_input(MOUSEEVENTF_ABSOLUTE | MOUSEEVENTF_MOVE, round(x * 65535 / max(1, width - 1)), round(y * 65535 / max(1, height - 1)))
                _post_mouse_input(target, mouse.union.mi, False)
            except OSError, win32gui.error:
                pass
        return
    if not native and _maestro_output.submit(lambda: _maestro_output.position(x, y)):
        return
    if not precise:
        win32api.SetCursorPos((x, y))
        return

    width = win32api.GetSystemMetrics(win32con.SM_CXSCREEN)
    height = win32api.GetSystemMetrics(win32con.SM_CYSCREEN)
    fx = 65535 / width
    fy = 65535 / height
    dx = int(x * fx)
    dy = int(y * fy)
    _send_native_input(_mouse_input(MOUSEEVENTF_ABSOLUTE | MOUSEEVENTF_MOVE, dx, dy))


def send_mouse_wheel_up():
    """sends a mouse wheel up"""
    _send_input(_MOUSE_WHEEL_UP)


def send_mouse_wheel_down():
    """sends a mouse wheel down"""
    _send_input(_MOUSE_WHEEL_DOWN)


def send_mouse_wheel_left():
    """sends a mouse wheel left"""
    _send_input(_MOUSE_WHEEL_LEFT)


def send_mouse_wheel_right():
    """sends a mouse wheel right"""
    _send_input(_MOUSE_WHEEL_RIGHT)


def mouse_press(button):
    """sends a single click"""
    inputs = _MOUSE_BUTTON_INPUTS.get(button)
    if inputs is not None:
        _send_input(inputs[0])


def mouse_press_double_click(button, delay=0.05):
    """sends a double click (also releases the mouse)"""
    inputs = _MOUSE_BUTTON_INPUTS.get(button)
    if inputs is None:
        return

    press, release = inputs
    _send_input(press)
    time.sleep(delay)
    _send_input(release)
    time.sleep(delay)
    _send_input(press, double_click=True)
    time.sleep(delay)
    _send_input(release)


def mouse_release(button):
    inputs = _MOUSE_BUTTON_INPUTS.get(button)
    if inputs is not None:
        _send_input(inputs[1])


def mouse_wheel(factor: int):
    """send vertical mouse wheel

    :param factor: 1 for up, -1 for down, factor

    """
    _send_input(_mouse_input(MOUSEEVENTF_WHEEL, data=factor * WHEEL_DELTA))


def mouse_h_wheel(factor: int):
    """send horizontal mouse wheel
    :param factor: 1 for up, -1 for down, factor

    """
    _send_input(_mouse_input(MOUSEEVENTF_HWHEEL, data=factor * WHEEL_DELTA))


def mousePos():
    """gets the current mouse position in pixels"""
    x = gremlin.windows_event_hook._mouse_x
    y = gremlin.windows_event_hook._mouse_y
    return x, y


def _mouse_input(flags, dx=0, dy=0, data=0):
    value = _INPUT()
    mouse = value.union.mi
    mouse.dx = dx
    mouse.dy = dy
    mouse.mouseData = data
    mouse.dwFlags = flags
    return value


# These payloads are read-only after construction and safe to share across senders.
_MOUSE_BUTTON_INPUTS = {
    MouseButton.Left: (_mouse_input(MOUSEEVENTF_LEFTDOWN), _mouse_input(MOUSEEVENTF_LEFTUP)),
    MouseButton.Right: (_mouse_input(MOUSEEVENTF_RIGHTDOWN), _mouse_input(MOUSEEVENTF_RIGHTUP)),
    MouseButton.Middle: (_mouse_input(MOUSEEVENTF_MIDDLEDOWN), _mouse_input(MOUSEEVENTF_MIDDLEUP)),
    MouseButton.Back: (_mouse_input(MOUSEEVENTF_XDOWN, data=XBUTTON1), _mouse_input(MOUSEEVENTF_XUP, data=XBUTTON1)),
    MouseButton.Forward: (_mouse_input(MOUSEEVENTF_XDOWN, data=XBUTTON2), _mouse_input(MOUSEEVENTF_XUP, data=XBUTTON2)),
}
_MOUSE_WHEEL_UP = _mouse_input(MOUSEEVENTF_WHEEL, data=WHEEL_DELTA)
_MOUSE_WHEEL_DOWN = _mouse_input(MOUSEEVENTF_WHEEL, data=-WHEEL_DELTA)
_MOUSE_WHEEL_LEFT = _mouse_input(MOUSEEVENTF_HWHEEL, data=-WHEEL_DELTA)
_MOUSE_WHEEL_RIGHT = _mouse_input(MOUSEEVENTF_HWHEEL, data=WHEEL_DELTA)


def send_key(virtual_code, scan_code, flags, *, use_profile_target=True, native=False):
    """sends a key message via send input"""
    if use_profile_target:
        from gremlin.process import profile_output_window

        target = profile_output_window()
        if target is not None:
            if not target:
                return 0
            from gremlin.keyboard import send_key_codes_to_window

            if scan_code:
                flags |= win32con.KEYEVENTF_SCANCODE
            return int(send_key_codes_to_window(target, virtual_code, scan_code, flags))
    output = _send_native_input if native else _send_desktop_input
    return output(_keyboard_input(virtual_code, scan_code, flags))


def send_key_hwnd(hwnd, virtual_code, scan_code, flags):
    """sends a key to a specific process"""
    import win32gui

    win32gui.PostMessage(hwnd, _keyboard_input(virtual_code, scan_code, flags))


_MOUSE_MESSAGES = {
    MOUSEEVENTF_LEFTDOWN: (win32con.WM_LBUTTONDOWN, win32con.MK_LBUTTON, True),
    MOUSEEVENTF_LEFTUP: (win32con.WM_LBUTTONUP, win32con.MK_LBUTTON, False),
    MOUSEEVENTF_RIGHTDOWN: (win32con.WM_RBUTTONDOWN, win32con.MK_RBUTTON, True),
    MOUSEEVENTF_RIGHTUP: (win32con.WM_RBUTTONUP, win32con.MK_RBUTTON, False),
    MOUSEEVENTF_MIDDLEDOWN: (win32con.WM_MBUTTONDOWN, win32con.MK_MBUTTON, True),
    MOUSEEVENTF_MIDDLEUP: (win32con.WM_MBUTTONUP, win32con.MK_MBUTTON, False),
}
_target_mouse_lock = threading.Lock()
_target_mouse_window = 0
_target_mouse_position = (0, 0)
_target_mouse_buttons = 0


def _post_mouse_input(hwnd, mouse, double_click):
    """Route mouse messages using a client-area pointer without moving the desktop cursor."""
    global _target_mouse_window, _target_mouse_position, _target_mouse_buttons
    with _target_mouse_lock:
        _, _, width, height = win32gui.GetClientRect(hwnd)
        if not width or not height:
            return 0
        if _target_mouse_window != hwnd:
            x, y = win32gui.ScreenToClient(hwnd, win32gui.GetCursorPos())
            _target_mouse_position = (x, y) if 0 <= x < width and 0 <= y < height else (width // 2, height // 2)
            _target_mouse_buttons = 0
            _target_mouse_window = hwnd
        x, y = _target_mouse_position
        flags, data = mouse.dwFlags, mouse.mouseData
        high_word = 0
        if flags & MOUSEEVENTF_MOVE:
            if flags & MOUSEEVENTF_ABSOLUTE:
                x = round(mouse.dx * (width - 1) / 65535)
                y = round(mouse.dy * (height - 1) / 65535)
            else:
                x, y = x + mouse.dx, y + mouse.dy
            x, y = max(0, min(width - 1, x)), max(0, min(height - 1, y))
            _target_mouse_position = x, y
            message = win32con.WM_MOUSEMOVE
        elif flags in (MOUSEEVENTF_WHEEL, MOUSEEVENTF_HWHEEL):
            message = win32con.WM_MOUSEWHEEL if flags == MOUSEEVENTF_WHEEL else WM_MOUSEHWHEEL
            high_word = data
            x, y = win32gui.ClientToScreen(hwnd, (x, y))
        else:
            if flags in (MOUSEEVENTF_XDOWN, MOUSEEVENTF_XUP):
                pressed = flags == MOUSEEVENTF_XDOWN
                message = WM_XBUTTONDOWN if pressed else WM_XBUTTONUP
                mask = MK_XBUTTON1 if data == XBUTTON1 else MK_XBUTTON2
                high_word = data
            else:
                message, mask, pressed = _MOUSE_MESSAGES[flags]
            if pressed:
                _target_mouse_buttons |= mask
                if double_click:
                    message += 2  # WM_*BUTTONDBLCLK follows DOWN and UP for each button.
            else:
                _target_mouse_buttons &= ~mask

        modifiers = 0
        if win32api.GetKeyState(win32con.VK_SHIFT) < 0:
            modifiers |= win32con.MK_SHIFT
        if win32api.GetKeyState(win32con.VK_CONTROL) < 0:
            modifiers |= win32con.MK_CONTROL
        wparam = ((high_word & 0xFFFF) << 16) | _target_mouse_buttons | modifiers
        lparam = ((y & 0xFFFF) << 16) | (x & 0xFFFF)
        win32gui.PostMessage(hwnd, message, wparam, lparam)
        return 1


def _send_input(*inputs, double_click=False):
    from gremlin.process import profile_output_window

    target = profile_output_window()
    if target is None:
        return _send_desktop_input(*inputs)
    if not target:
        return 0
    try:
        return sum(_post_mouse_input(target, value.union.mi, double_click) for value in inputs)
    except OSError, win32gui.error:
        return 0


def _send_native_input(*inputs):
    # https://learn.microsoft.com/en-us/windows/win32/api/winuser/nf-winuser-sendinput
    count = len(inputs)
    if count == 1:
        return _SendInput(1, ctypes.byref(inputs[0]), _INPUT_SIZE)
    if count == 0:
        return 0

    buffer = (_INPUT * count)(*inputs)
    return _SendInput(count, buffer, _INPUT_SIZE)


class _MaestroDesktopOutput:
    """Serializes complete HID state across GEX's output threads."""

    def __init__(self):
        self.lock = threading.RLock()
        self.client = None
        self.retry_at = 0.0
        self.keys = set()
        self.consumer_keys = set()
        self.modifiers = 0
        self.buttons = 0
        self.native_held = set()
        self.enabled = False
        self.capturing = False
        self.controller_supported = True

    def close(self):
        with self.lock:
            if self.client is not None:
                self.client.close()
                self.client = None
            self.keys.clear()
            self.consumer_keys.clear()
            self.modifiers = self.buttons = 0
            self.capturing = False

    def _connected(self, *, capture=True):
        from gremlin.config import Configuration
        from gremlin.maestro_hid import MaestroHidClient
        from gremlin.raw_input import enable_maestro_capture

        enabled = os.environ.get("GEX_DEBUG_MAESTRO_PIPE") != "0" and Configuration().maestro_enabled
        if self.enabled != enabled:
            self.close()
            self.enabled = enabled
            self.retry_at = 0.0
        if not enabled or self.native_held or time.monotonic() < self.retry_at:
            return False
        if self.client is None:
            client = MaestroHidClient()
            if not client.pipe_available():
                if self.retry_at == 0.0:
                    syslog.warning("MAESTRO HID: local keyboard/mouse pipe unavailable, using Windows input")
                self.retry_at = time.monotonic() + 2.0
                return False
            client.connect()
            self.client = client
            self.retry_at = 0.0
        if capture and not self.capturing:
            if not enable_maestro_capture():
                self.close()
                raise ConnectionError("Device-aware keyboard and mouse capture is unavailable")
            self.capturing = True
        return True

    def controller(self, packet):
        """Share the profile's HID pipe with the controller debug transport."""
        import psutil
        import pywintypes

        with self.lock:
            if not self.controller_supported:
                return None
            try:
                if self._connected(capture=False):
                    return self.client.controller(packet)
            except (OSError, psutil.Error, pywintypes.error):
                if self.client is not None:
                    self.controller_supported = False
                    syslog.warning("MAESTRO HID: controller pipe request failed, using OSC for this debug run")
                self.close()
                self.retry_at = time.monotonic() + 2.0
            return None

    def submit(self, callback, held=None, pressed=None):
        """Return whether this output was handled. Hold the chosen transport until release."""
        import psutil
        import pywintypes

        with self.lock:
            try:
                if self._connected() and callback():
                    return True
            except OSError, psutil.Error, pywintypes.error:
                if self.retry_at == 0.0:
                    syslog.warning("MAESTRO HID: local keyboard/mouse output unavailable, using Windows input")
                self.close()
                self.retry_at = time.monotonic() + 2.0
            if held is not None:
                if pressed:
                    self.native_held.add(held)
                else:
                    self.native_held.discard(held)
            return False

    def keyboard(self, usage, pressed):
        if usage is None:
            return False
        kind, code = usage
        if kind == "consumer":
            keys = self.consumer_keys | {code} if pressed else self.consumer_keys - {code}
            if len(keys) > 8:
                return False
            self.client.consumer(sorted(keys))
            self.consumer_keys = keys
        else:
            if code >= 0xE0:
                bit = 1 << (code - 0xE0)
                modifiers = self.modifiers | bit if pressed else self.modifiers & ~bit
                keys = self.keys
            else:
                modifiers = self.modifiers
                keys = self.keys | {code} if pressed else self.keys - {code}
            if len(keys) > 32:
                return False
            self.client.keyboard(modifiers, sorted(keys))
            self.modifiers, self.keys = modifiers, keys
        return True

    def mouse(self, mouse, button):
        flags = mouse.dwFlags
        if button is not None:
            bit, pressed = button
            buttons = self.buttons | bit if pressed else self.buttons & ~bit
            self.client.mouse(buttons)
            self.buttons = buttons
        elif flags & MOUSEEVENTF_MOVE:
            return self.motion(mouse.dx, mouse.dy)
        elif flags in (MOUSEEVENTF_WHEEL, MOUSEEVENTF_HWHEEL):
            wheel, remainder = divmod(ctypes.c_int32(mouse.mouseData).value, WHEEL_DELTA)
            if remainder:
                return False
            while wheel:
                step = max(-128, min(127, wheel))
                self.client.mouse(self.buttons, wheel=step if flags == MOUSEEVENTF_WHEEL else 0, pan=step if flags == MOUSEEVENTF_HWHEEL else 0)
                wheel -= step
        else:
            return False
        return True

    def motion(self, x, y):
        while x or y:
            dx = max(-32767, min(32767, x))
            dy = max(-32767, min(32767, y))
            self.client.mouse(self.buttons, dx, dy)
            x, y = x - dx, y - dy
        return True

    def position(self, x, y):
        width = win32api.GetSystemMetrics(win32con.SM_CXSCREEN)
        height = win32api.GetSystemMetrics(win32con.SM_CYSCREEN)
        if 0 <= x < width and 0 <= y < height:
            self.client.position(round(x * 32767 / max(1, width - 1)), round(y * 32767 / max(1, height - 1)))
            return True
        # Absolute HID mouse reports address the primary monitor. Use relative
        # reports and observe the resulting Windows position on other monitors.
        for _ in range(16):
            current_x, current_y = win32gui.GetCursorPos()
            dx, dy = x - current_x, y - current_y
            if not (dx or dy):
                return True
            self.motion(max(-1024, min(1024, dx)), max(-1024, min(1024, dy)))
            time.sleep(0.002)
        return win32gui.GetCursorPos() == (x, y)


_maestro_output = _MaestroDesktopOutput()
_hid_mouse_buttons = {
    MOUSEEVENTF_LEFTDOWN: (1, True),
    MOUSEEVENTF_LEFTUP: (1, False),
    MOUSEEVENTF_RIGHTDOWN: (2, True),
    MOUSEEVENTF_RIGHTUP: (2, False),
    MOUSEEVENTF_MIDDLEDOWN: (4, True),
    MOUSEEVENTF_MIDDLEUP: (4, False),
}


def close_maestro_output():
    """Release all held HID input when a profile stops."""
    with _maestro_output.lock:
        _maestro_output.close()
        _maestro_output.native_held.clear()


def send_maestro_controller_packet(packet):
    return _maestro_output.controller(packet)


def _send_desktop_input(*inputs):
    """routes keyboard and mouse events to the virtual HID keyboard/mouse device if available - new m77T128"""
    from gremlin.maestro_hid import keyboard_usage

    sent = 0
    pending = []

    def dispatch(callback):
        nonlocal sent
        if pending:
            sent += _send_native_input(*pending)
            pending.clear()
        return callback()

    with _maestro_output.lock:
        for value in inputs:
            if _submit_desktop_event(value, keyboard_usage, dispatch):
                sent += 1
            else:
                pending.append(value)
        return sent + _send_native_input(*pending)


def _submit_desktop_event(value, keyboard_usage, dispatch):

    if value.type == INPUT_KEYBOARD:
        key = value.union.ki
        usage = keyboard_usage(key.wVk, key.wScan, key.dwFlags)
        pressed = not (key.dwFlags & KEYEVENTF_KEYUP)
        handled = _maestro_output.submit(
            lambda: dispatch(lambda: _maestro_output.keyboard(usage, pressed)),
            ("key", key.wVk, key.wScan, key.dwFlags & ~KEYEVENTF_KEYUP),
            pressed,
        )
    else:
        mouse = value.union.mi
        button = _hid_mouse_buttons.get(mouse.dwFlags)
        if mouse.dwFlags in (MOUSEEVENTF_XDOWN, MOUSEEVENTF_XUP):
            button = (8 if mouse.mouseData == XBUTTON1 else 16, mouse.dwFlags == MOUSEEVENTF_XDOWN)
        handled = _maestro_output.submit(
            lambda: dispatch(lambda: _maestro_output.mouse(mouse, button)), ("mouse", button[0]) if button else None, button[1] if button else None
        )
    return handled
