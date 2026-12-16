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

'''
Handles raw mouse input at a very low level.
This API allows a client to register a callback for mouse movement.
If a callback is defined, the API hooks a custom message loop to trap low level WM_INPUT messages related to the mouse.
The messageloop only runs when a callback exists.

'''




import ctypes as ct
import ctypes.wintypes as w
import enum
import logging
import threading

import win32api
import win32con
import win32gui
from winerror import ERROR_INSUFFICIENT_BUFFER

from functools import lru_cache

import gremlin.types

syslog = logging.getLogger("system")


class RawInputCon:
    RIM_TYPEMOUSE = 0
    RIM_TYPEKEYBOARD  = 1
    RIM_TYPEHID = 2
    MOUSE_MOVE_RELATIVE = 0x0
    MOUSE_MOVE_ABSOLUTE = 0x1
    RI_MOUSE_BUTTON_1_DOWN = 0x0001 # left
    RI_MOUSE_BUTTON_1_UP = 0x0002
    RI_MOUSE_BUTTON_2_DOWN = 0x0004 # right
    RI_MOUSE_BUTTON_2_UP = 0x0008
    RI_MOUSE_BUTTON_3_DOWN = 0x0010 # middle
    RI_MOUSE_BUTTON_3_UP = 0x0020
    RI_MOUSE_BUTTON_4_DOWN = 0x0040
    RI_MOUSE_BUTTON_4_UP = 0x0080
    RI_MOUSE_BUTTON_5_DOWN = 0x0100
    RI_MOUSE_BUTTON_5_UP = 0x0200
    RI_MOUSE_WHEEL = 0x400 # up/down wheel
    RI_MOUSE_HWHEEL = 0x0800 # left/right wheel

    # Constants derived from WinSDK headers.
    RIDEV_INPUTSINK = 0x00000100
    RID_HEADER = 0x10000005
    RID_INPUT = 0x10000003
    RIDI_DEVICEINFO = 0x2000000B
    WM_INPUT = 0x00FF
    HID_USAGE_PAGE_GENERIC = 0x01
    HID_USAGE_GENERIC_MOUSE = 0x02

# Types not available in ctypes.wintypes
LRESULT = ct.c_ssize_t
HCURSOR = ct.c_void_p
HRAWINPUT = ct.c_void_p

# callback prototype
WNDPROC = ct.WINFUNCTYPE(LRESULT, w.HWND, w.UINT, w.WPARAM, w.LPARAM)

# Use wintypes that exactly match MSDN documentation when possible.
class RAWINPUTDEVICE(ct.Structure):
    _fields_ = (('usUsagePage', w.USHORT),
                ('usUsage', w.USHORT),
                ('dwFlags', w.DWORD),
                ('hwndTarget', w.HWND))

class RAWINPUTDEVICELIST(ct.Structure):
    _fields_ = (('hDevice', w.HANDLE), ('dwType', w.DWORD))

class RID_DEVICE_INFO_HID(ct.Structure):
    _fields_ = (('dwVendorId', w.DWORD), ('dwProductId', w.DWORD), ('dwVersionNumber', w.DWORD),
                ('usUsagePage', w.USHORT), ('usUsage', w.USHORT))

class RID_DEVICE_INFO_DATA(ct.Union):
    _fields_ = (('hid', RID_DEVICE_INFO_HID), ('keyboard', w.DWORD * 6))

class RID_DEVICE_INFO(ct.Structure):
    _fields_ = (('cbSize', w.DWORD), ('dwType', w.DWORD), ('data', RID_DEVICE_INFO_DATA))

class RAWINPUTHEADER(ct.Structure):
    _fields_ = (('dwType', w.DWORD),
                ('dwSize', w.DWORD),
                ('hDevice', w.HANDLE),
                ('wParam', w.WPARAM))

class DUMMYSTRUCTNAME(ct.Structure):
    _fields_ = (('usButtonFlags', w.USHORT),
                ('usButtonData', w.USHORT))

class DUMMYUNIONNAME(ct.Union):
    _anonymous_ = 's',
    _fields_ = (('ulButtons', w.ULONG),
                ('s', DUMMYSTRUCTNAME))
class RAWMOUSE(ct.Structure):
    _anonymous_ = 'u',
    _fields_ = (('usFlags', w.USHORT),
                ('u', DUMMYUNIONNAME),
                ('ulRawButtons', w.ULONG),
                ('lLastX', w.LONG),
                ('lLastY', w.LONG),
                ('ulExtraInformation', w.ULONG))

class RAWKEYBOARD(ct.Structure):
    _fields_ = (('MakeCode', w.USHORT),
                ('Flags', w.USHORT),
                ('Reserved', w.USHORT),
                ('vKey', w.USHORT),
                ('Message', w.UINT),
                ('ExtraInformation', w.ULONG))

class RAWHID(ct.Structure):
    _fields_ = (('dwSizeHid', w.DWORD),
                ('dwCount', w.DWORD),
                ('bRawData', w.BYTE * 1))

class DUMMYUNIONNAME(ct.Union):
    _fields_ = (('mouse', RAWMOUSE),
                ('keyboard', RAWKEYBOARD),
                ('hid', RAWHID))
class RAWINPUT(ct.Structure):
    _fields_ = (('header', RAWINPUTHEADER),
                ('data', DUMMYUNIONNAME))

class WNDCLASSW(ct.Structure):
    _fields_ = (('style', w.UINT),
                ('lpfnWndProc', WNDPROC),
                ('cbClsExtra', ct.c_int),
                ('cbWndExtra', ct.c_int),
                ('hInstance', w.HINSTANCE),
                ('hIcon', w.HICON),
                ('hCursor', HCURSOR),
                ('hbrBackground', w.HBRUSH),
                ('lpszMenuName', w.LPCWSTR),
                ('lpszClassName', w.LPCWSTR))

# Error checking handlers post-process function results
# and raise exceptions if the API fails.
def rawinputcheck(result, func, args):
    if result == w.UINT(-1).value:
        raise ct.OSError('GetRawInputData failed')
    return result

def zerocheck(result, func, args):
    if result == 0:
        raise ct.WinError(ct.get_last_error())
    return result

def nullcheck(result, func, args):
    if result is None:
        raise ct.WinError(ct.get_last_error())
    return result

def boolcheck(result, func, args):
    if result != 0:
        last_error = ct.get_last_error()
        syslog.info(last_error)
        #raise ct.WinError(ct.get_last_error())
    return None

user32 = ct.WinDLL('user32', use_last_error=True)
GetRawInputDeviceList = user32.GetRawInputDeviceList
GetRawInputDeviceList.argtypes = ct.POINTER(RAWINPUTDEVICELIST), w.PUINT, w.UINT
GetRawInputDeviceList.restype = w.UINT
GetRawInputDeviceInfoW = user32.GetRawInputDeviceInfoW
GetRawInputDeviceInfoW.argtypes = w.HANDLE, w.UINT, ct.POINTER(RID_DEVICE_INFO), w.PUINT
GetRawInputDeviceInfoW.restype = w.UINT
GetRawInputData = user32.GetRawInputData
GetRawInputData.argtypes = HRAWINPUT, w.UINT, w.LPVOID, w.PUINT, w.UINT
GetRawInputData.restype = w.UINT
GetRawInputData.errcheck = rawinputcheck
DefWindowProcW = user32.DefWindowProcW
DefWindowProcW.argtypes = w.HWND, w.UINT, w.WPARAM, w.LPARAM
DefWindowProcW.restype = LRESULT
RegisterClassW = user32.RegisterClassW
RegisterClassW.argtypes = ct.POINTER(WNDCLASSW),
RegisterClassW.restype = w.ATOM
# RegisterClassW.errcheck = zerocheck
CreateWindowExW = user32.CreateWindowExW
CreateWindowExW.argtypes = w.DWORD, w.LPCWSTR, w.LPCWSTR, w.DWORD, ct.c_int, ct.c_int, ct.c_int, ct.c_int, w.HWND, w.HMENU, w.HINSTANCE, w.LPVOID
CreateWindowExW.restype = w.HWND
CreateWindowExW.errcheck = nullcheck
RegisterRawInputDevices = user32.RegisterRawInputDevices
RegisterRawInputDevices.argtypes = ct.POINTER(RAWINPUTDEVICE), w.UINT, w.UINT
RegisterRawInputDevices.restype = w.BOOL
RegisterRawInputDevices.errcheck = boolcheck
GetMessageW = user32.GetMessageW
GetMessageW.argtypes = ct.POINTER(w.MSG), w.HWND, w.UINT, w.UINT
GetMessageW.restype = w.BOOL
GetMessageW.errcheck = boolcheck
TranslateMessage = user32.TranslateMessage
TranslateMessage.argtypes = ct.POINTER(w.MSG),
TranslateMessage.restype = w.BOOL
DispatchMessageW = user32.DispatchMessageW
DispatchMessageW.argtypes = ct.POINTER(w.MSG),
DispatchMessageW.restype = LRESULT


def attached_hid_products(usage_page, usage):
    """Get VID/PID pairs for attached HID collections without opening them."""
    failed = w.UINT(-1).value
    device_size = ct.sizeof(RAWINPUTDEVICELIST)
    count = w.UINT()
    for _ in range(3):
        if GetRawInputDeviceList(None, ct.byref(count), device_size) == failed:
            raise ct.WinError(ct.get_last_error())
        if not count.value:
            return set()
        devices = (RAWINPUTDEVICELIST * count.value)()
        found = GetRawInputDeviceList(devices, ct.byref(count), device_size)
        if found != failed:
            break
        if ct.get_last_error() != ERROR_INSUFFICIENT_BUFFER:
            raise ct.WinError(ct.get_last_error())
    else:
        raise ct.WinError(ERROR_INSUFFICIENT_BUFFER)

    products = set()
    info_size = ct.sizeof(RID_DEVICE_INFO)
    for device in devices[:found]:
        if device.dwType != RawInputCon.RIM_TYPEHID:
            continue
        info = RID_DEVICE_INFO(cbSize=info_size)
        size = w.UINT(info_size)
        if GetRawInputDeviceInfoW(device.hDevice, RawInputCon.RIDI_DEVICEINFO, ct.byref(info), ct.byref(size)) == failed:
            continue  # The device may have been unplugged since enumeration.
        hid = info.data.hid
        if (hid.usUsagePage, hid.usUsage) == (usage_page, usage):
            products.add((hid.dwVendorId, hid.dwProductId))
    return products


# globals
_raw_input_hooked = False
_raw_input_hwnd = None
_raw_input_thread = None
_raw_input_thread_id = None
_raw_input_running = False
_raw_input_callbacks = [] # callback to call when hooking the raw input (x,y)
_raw_input_lock = threading.RLock()
_raw_input_ready = threading.Event()
_raw_input_started = False
_maestro_capture_requested = False


def maestro_capture_active():
    return _maestro_capture_requested and _raw_input_started


def enable_maestro_capture():
    """Use device-aware capture before GEX emits its first virtual HID report."""
    global _maestro_capture_requested
    _maestro_capture_requested = True
    registerHook(None)
    return _raw_input_ready.wait(1) and _raw_input_started


_GetRawInputDeviceName = user32["GetRawInputDeviceInfoW"]
_GetRawInputDeviceName.argtypes = (w.HANDLE, w.UINT, w.LPVOID, w.PUINT)
_GetRawInputDeviceName.restype = w.UINT


@lru_cache(maxsize=256)
def _is_maestro_output(device):
    if not device:
        return False
    size = w.UINT()
    name_code = 0x20000007  # RIDI_DEVICENAME
    failed = w.UINT(-1).value
    if _GetRawInputDeviceName(device, name_code, None, ct.byref(size)) == failed or not size.value:
        return False
    name = ct.create_unicode_buffer(size.value)
    if _GetRawInputDeviceName(device, name_code, name, ct.byref(size)) == failed:
        return False
    path = name.value.upper()
    return "VID_0001&PID_4901" in path or "VID_0001&PID_4902" in path



class RawInputDataType(enum.Enum):
    Motion = 0 # data holds motion
    Button = 1 # data holds button info


class RawInputData():
    ''' holds raw input data passed to a callback '''
    def __init__(self):
        self.contentType : RawInputDataType = None # "motion", "button"
        self.dx = None
        self.dy = None
        #self.direction : int = None
        self.button : gremlin.types.MouseButton = None
        self.is_pressed : bool = None

    @staticmethod
    def Button(button : gremlin.types.MouseButton, is_pressed : bool):
        data = RawInputData()
        data.contentType = RawInputDataType.Button
        data.button = button
        data.is_pressed = is_pressed
        return data

    @property
    def button_id(self) -> int:
        return int(self.button)

    # @staticmethod
    # def Wheel(button : gremlin.types.MouseButton, direction : int):
    #     data = RawInputData()
    #     data.contentType = RawInputDataType.Button
    #     data.button = button
    #     data.direction = direction
    #     return data

    @staticmethod
    def Motion(dx : int, dy : int):
        data = RawInputData()
        data.contentType = RawInputDataType.Motion
        data.dx = dx
        data.dy = dy
        return data



def handle_raw_input(lparam):
    ''' called when a raw mouse input is received '''
    # global _raw_input_callbacks
    if _raw_input_callbacks or maestro_capture_active():
        raw_input_data = RAWINPUT()
        raw_input_size = w.UINT(ct.sizeof(raw_input_data))

        # convert to the delta values
        GetRawInputData(HRAWINPUT(lparam), RawInputCon.RID_INPUT, ct.byref(raw_input_data), ct.byref(raw_input_size), ct.sizeof(RAWINPUTHEADER))
        if _is_maestro_output(raw_input_data.header.hDevice):
            return
        if maestro_capture_active():
            from gremlin import windows_event_hook
            if raw_input_data.header.dwType == RawInputCon.RIM_TYPEKEYBOARD:
                key = raw_input_data.data.keyboard
                if key.vKey != 255 and key.MakeCode and key.MakeCode != 541:
                    windows_event_hook.dispatch_raw_key(key.vKey, key.MakeCode & 0xff, bool(key.Flags & 2), not (key.Flags & 1))
                return
            if raw_input_data.header.dwType == RawInputCon.RIM_TYPEMOUSE:
                mouse = raw_input_data.data.mouse
                windows_event_hook.dispatch_raw_mouse(mouse.usButtonFlags, ct.c_short(mouse.usButtonData).value)
        if raw_input_data.header.dwType == RawInputCon.RIM_TYPEMOUSE and _raw_input_callbacks:
            # raw input is a mouse
            data : RAWMOUSE = raw_input_data.data.mouse
            packets = []
            if data.usFlags == RawInputCon.MOUSE_MOVE_RELATIVE:
                    dx = data.lLastX
                    dy = data.lLastY
                    # skip zero offsets
                    if dx or dy:
                        packets.append(RawInputData.Motion(dx, dy))

            # process buttons and wheel
            buttonflag = data.usButtonFlags
            if buttonflag & RawInputCon.RI_MOUSE_BUTTON_1_DOWN:
                    packets.append(RawInputData.Button(gremlin.types.MouseButton.Left, True))
            if buttonflag & RawInputCon.RI_MOUSE_BUTTON_1_UP:
                    packets.append(RawInputData.Button(gremlin.types.MouseButton.Left, False))
            if buttonflag & RawInputCon.RI_MOUSE_BUTTON_2_DOWN:
                    packets.append(RawInputData.Button(gremlin.types.MouseButton.Right, True))
            if buttonflag & RawInputCon.RI_MOUSE_BUTTON_2_UP:
                    packets.append(RawInputData.Button(gremlin.types.MouseButton.Right, False))
            if buttonflag & RawInputCon.RI_MOUSE_BUTTON_3_DOWN:
                    packets.append(RawInputData.Button(gremlin.types.MouseButton.Middle, True))
            if buttonflag & RawInputCon.RI_MOUSE_BUTTON_3_UP:
                    packets.append(RawInputData.Button(gremlin.types.MouseButton.Middle, False))
            if buttonflag & RawInputCon.RI_MOUSE_BUTTON_4_DOWN:
                    packets.append(RawInputData.Button(gremlin.types.MouseButton.Forward, True))
            if buttonflag & RawInputCon.RI_MOUSE_BUTTON_4_UP:
                    packets.append(RawInputData.Button(gremlin.types.MouseButton.Forward, False))
            if buttonflag & RawInputCon.RI_MOUSE_BUTTON_5_DOWN:
                    packets.append(RawInputData.Button(gremlin.types.MouseButton.Back, True))
            if buttonflag & RawInputCon.RI_MOUSE_BUTTON_5_UP:
                    packets.append(RawInputData.Button(gremlin.types.MouseButton.Back, False))
            if buttonflag & RawInputCon.RI_MOUSE_WHEEL:
                direction = data.usButtonData
                if direction == 120:
                    packets.append( RawInputData.Button(gremlin.types.MouseButton.WheelUp, True))
                else:
                    packets.append(RawInputData.Button(gremlin.types.MouseButton.WheelDown, True))
            if buttonflag & RawInputCon.RI_MOUSE_HWHEEL:
                direction = data.usButtonData
                if direction == 120:
                    packets.append(RawInputData.Button(gremlin.types.MouseButton.WheelLeft, True))
                else:
                    packets.append(RawInputData.Button(gremlin.types.MouseButton.WheelRight, True))

            # run the callbacks
            if packets:
                for callback in _raw_input_callbacks:
                    callback(packets)





@WNDPROC
def raw_input_wnd_proc(hwnd, msg, wparam, lparam):
    ''' custom message loop message processor '''
    if msg == RawInputCon.WM_INPUT:
        try:
            handle_raw_input(lparam)
        except OSError:
            syslog.debug("Raw input device disappeared while processing its event", exc_info=True)
    elif msg == 0x00FE:  # WM_INPUT_DEVICE_CHANGE
        _is_maestro_output.cache_clear()
    elif msg == win32con.WM_QUIT:
            syslog.info("quit")
            return 0
    return DefWindowProcW(hwnd, msg, wparam, lparam)

def registerHook(callback):
    ''' registers a raw mouse input callback hook '''
    global _raw_input_hooked, _raw_input_hwnd, _raw_input_thread, _raw_input_running, _raw_input_callbacks
    if callback and callback not in _raw_input_callbacks:
        _raw_input_callbacks.append(callback)

    with _raw_input_lock:
        if _raw_input_hooked or not (_raw_input_callbacks or _maestro_capture_requested):
            return
        _raw_input_ready.clear()
        _raw_input_hooked = True
        _raw_input_running = True
        _raw_input_thread = threading.Thread(target=_raw_input_runner, name="raw input runner", daemon=True)
        _raw_input_thread.start()


def _raw_input_runner():
    ''' raw input message loop - each thread gets its own message loop'''
    global _raw_input_hooked, _raw_input_hwnd, _raw_input_thread, _raw_input_running, _raw_input_callbacks, _raw_input_thread_id

    global _raw_input_started

    hwnd = None
    try:
        wndclass = WNDCLASSW()
        wndclass.lpfnWndProc = raw_input_wnd_proc
        wndclass.lpszClassName = 'RawInputClass'
        RegisterClassW(ct.byref(wndclass))
        hwnd = CreateWindowExW(0, 'RawInputClass', 'Raw Input Window', 0, 0, 0, 0, 0, None, None, None, None)
        flags = RawInputCon.RIDEV_INPUTSINK | 0x2000  # RIDEV_DEVNOTIFY
        devices = (RAWINPUTDEVICE * 2)(
            RAWINPUTDEVICE(1, 2, flags, hwnd),
            RAWINPUTDEVICE(1, 6, flags, hwnd),
        )
        RegisterRawInputDevices(devices, len(devices), ct.sizeof(RAWINPUTDEVICE))
        _raw_input_thread_id = win32api.GetCurrentThreadId()
        _raw_input_started = True
        _raw_input_ready.set()
        if _raw_input_running:
            win32gui.PumpMessages()
    except (OSError, win32gui.error):
        syslog.exception("Could not start raw keyboard and mouse capture")
    finally:
        _raw_input_started = False
        _raw_input_hooked = False
        _raw_input_ready.set()
        if hwnd:
            win32gui.DestroyWindow(hwnd)


def registerUnhook(callback):
    ''' remove a registered raw mouse input callback '''
    global _raw_input_hooked, _raw_input_hwnd, _raw_input_thread, _raw_input_running, _raw_input_callbacks,_raw_input_thread_id
    if callback and callback in _raw_input_callbacks:
        _raw_input_callbacks.remove(callback)

    # kill the message loop if there are no more callbacks
    if not _raw_input_callbacks and not _maestro_capture_requested and _raw_input_hooked:
        rawInputShutdown()


def rawInputShutdown():
    global _raw_input_hooked, _raw_input_hwnd, _raw_input_thread, _raw_input_running, _raw_input_callbacks,_raw_input_thread_id
    if _raw_input_running:
        _raw_input_running = False
        # kill the window
        if _raw_input_thread_id is not None and _raw_input_started:
            win32api.PostThreadMessage(_raw_input_thread_id, win32con.WM_QUIT, 0, 0)
        # # win32gui.DestroyWindow(_raw_input_hwnd)
        if _raw_input_thread is not None:
            _raw_input_thread.join(timeout=1)
   
        _raw_input_thread = None
        _raw_input_hwnd = None
        _raw_input_hooked = False



