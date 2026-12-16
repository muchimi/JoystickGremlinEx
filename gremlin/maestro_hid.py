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


"""Client for the local Maestro HID pipe.

The bridge checks the local client's executable path and fingerprint. This client
checks that the Windows service owns the pipe before sending reports.


Use of this module requires elevated rights in debug mode, using the launcher option via ctrl-shift-D
"""

import ctypes
import logging
import struct
from ctypes import wintypes
from threading import Lock

import ntsecuritycon
import psutil
import pywintypes
import win32con
import win32file
import win32pipe

_wait_named_pipe = ctypes.WinDLL("kernel32").WaitNamedPipeW
_wait_named_pipe.argtypes = (wintypes.LPCWSTR, wintypes.DWORD)
_wait_named_pipe.restype = wintypes.BOOL


class MaestroHidClient:
    PIPE = r"\\.\pipe\GEXMaestroBridge.LocalHid.v2"
    SERVICE = "GEXMaestroBridgeService"
    _VERSION = b"\x02"
    _OK = b"\x00"
    _CONTROLLER_REQUEST = b"\x06"
    _CONTROLLER_FRAME_LIMIT = 4096

    def __init__(self):
        self._lock = Lock()
        self._pipe = None

    def __enter__(self):
        self.connect()
        return self

    def __exit__(self, *_):
        self.close()

    @classmethod
    def pipe_available(cls):
        """Check for a listening HID pipe with at most a one-millisecond wait."""
        return bool(_wait_named_pipe(cls.PIPE, 1))

    def connect(self):
        """Connect only to the local Windows bridge service."""
        self._connect_to_server(self.PIPE)

    def _connect_to_server(self, name, server_pid=None):
        with self._lock:
            if self._pipe is not None:
                return
            if server_pid is None:
                server_pid = psutil.win_service_get(self.SERVICE).pid()
            if not server_pid:
                raise ConnectionError("The local Maestro Bridge service is stopped")
            # Specific data rights avoid requesting FILE_CREATE_PIPE_INSTANCE.
            pipe = win32file.CreateFile(
                name,
                ntsecuritycon.FILE_READ_DATA | ntsecuritycon.FILE_WRITE_DATA | win32con.SYNCHRONIZE,
                0,
                None,
                win32con.OPEN_EXISTING,
                win32con.SECURITY_SQOS_PRESENT | win32file.SECURITY_IDENTIFICATION,
                None,
            )
            try:
                if win32pipe.GetNamedPipeServerProcessId(pipe) != server_pid:
                    raise PermissionError("The local HID pipe is not owned by the Maestro Bridge service")
                version = win32file.ReadFile(pipe, 1)[1]  # @IgnoreException
                if version != self._VERSION:
                    raise ConnectionError("The Maestro Bridge rejected the local HID session or uses an incompatible protocol")
            except BaseException:
                pipe.Close()
                raise  # @IgnoreException
            self._pipe = pipe
            logging.getLogger("system").info(
                "MAESTRO HID: keyboard/mouse pipe handshake accepted (protocol %d, Bridge PID %d)",
                version[0],
                server_pid,
            )

    def close(self):
        """Close the session. The bridge releases the keys and buttons it owns."""
        with self._lock:
            self._close_locked()

    def _close_locked(self):
        if self._pipe is not None:
            self._pipe.Close()
            self._pipe = None

    def _send(self, report: bytes):
        self._exchange(report, 1)

    def controller(self, packet: bytes) -> bytes:
        """Send an OSC control packet over the authorized local HID pipe."""
        if not 0 < len(packet) < self._CONTROLLER_FRAME_LIMIT:
            raise ValueError("Invalid Maestro controller packet length")
        return self._exchange(self._CONTROLLER_REQUEST + packet, self._CONTROLLER_FRAME_LIMIT)

    def _exchange(self, report: bytes, reply_size: int) -> bytes:
        with self._lock:
            if self._pipe is None:
                raise ConnectionError("The local Maestro HID connection is closed")
            try:
                _, count = win32file.WriteFile(self._pipe, report)
                if count != len(report):
                    raise ConnectionError("The Maestro HID report could not be written")
                reply = win32file.ReadFile(self._pipe, reply_size)[1]
                if reply[:1] != self._OK:
                    raise ConnectionError("The Maestro Bridge rejected the HID report")
                return reply[1:]
            except pywintypes.error, ConnectionError:
                self._close_locked()
                raise

    def keyboard(self, modifiers: int, keys):
        """Send the complete held state using USB HID key usages and modifier bits."""
        key_bytes = bytes(keys)
        if len(key_bytes) > 32 or len(set(key_bytes)) != len(key_bytes) or any(not 4 <= key <= 0xA4 for key in key_bytes):
            raise ValueError("Expected up to 32 distinct USB HID keyboard usages (0x04 to 0xA4)")
        self._send(bytes((1, modifiers)) + key_bytes)

    def mouse(self, buttons: int, x: int = 0, y: int = 0, wheel: int = 0, pan: int = 0):
        """Send the complete held button mask, relative motion and scroll deltas."""
        if not 0 <= buttons <= 0x1F:
            raise ValueError("Expected a five-button HID mouse mask")
        self._send(struct.pack("<BBhhbb", 2, buttons, x, y, wheel, pan))

    def position(self, x: int, y: int):
        """Move the primary desktop pointer to normalized coordinates (0 to 32767)."""
        self._send(struct.pack("<BHH", 4, x, y))

    def consumer(self, usages):
        """Send the complete held state for media and browser keys."""
        usages = tuple(usages)
        self._send(struct.pack(f"<B{len(usages)}H", 5, *usages))

    def release(self):
        """Release all keys and buttons while keeping the session open."""
        self._send(b"\x03")


# Windows Set 1 make codes in USB HID keyboard usage order (0x04â€“0x73).
# E0-prefixed codes distinguish the navigation and keypad keys.
_SCAN_TO_USAGE = {
    scan: usage
    for usage, scan in reversed(
        tuple(
            enumerate(
                (
                    0x1E,
                    0x30,
                    0x2E,
                    0x20,
                    0x12,
                    0x21,
                    0x22,
                    0x23,
                    0x17,
                    0x24,
                    0x25,
                    0x26,
                    0x32,
                    0x31,
                    0x18,
                    0x19,
                    0x10,
                    0x13,
                    0x1F,
                    0x14,
                    0x16,
                    0x2F,
                    0x11,
                    0x2D,
                    0x15,
                    0x2C,
                    0x02,
                    0x03,
                    0x04,
                    0x05,
                    0x06,
                    0x07,
                    0x08,
                    0x09,
                    0x0A,
                    0x0B,
                    0x1C,
                    0x01,
                    0x0E,
                    0x0F,
                    0x39,
                    0x0C,
                    0x0D,
                    0x1A,
                    0x1B,
                    0x2B,
                    0x2B,
                    0x27,
                    0x28,
                    0x29,
                    0x33,
                    0x34,
                    0x35,
                    0x3A,
                    0x3B,
                    0x3C,
                    0x3D,
                    0x3E,
                    0x3F,
                    0x40,
                    0x41,
                    0x42,
                    0x43,
                    0x44,
                    0x57,
                    0x58,
                    0xE037,
                    0x46,
                    0xE046,
                    0xE052,
                    0xE047,
                    0xE049,
                    0xE053,
                    0xE04F,
                    0xE051,
                    0xE04D,
                    0xE04B,
                    0xE050,
                    0xE048,
                    0x45,
                    0xE035,
                    0x37,
                    0x4A,
                    0x4E,
                    0xE01C,
                    0x4F,
                    0x50,
                    0x51,
                    0x4B,
                    0x4C,
                    0x4D,
                    0x47,
                    0x48,
                    0x49,
                    0x52,
                    0x53,
                    0x56,
                    0xE05D,
                    0xE05E,
                    0x59,
                    0x64,
                    0x65,
                    0x66,
                    0x67,
                    0x68,
                    0x69,
                    0x6A,
                    0x6B,
                    0x6C,
                    0x6D,
                    0x6E,
                    0x76,
                ),
                start=4,
            )
        )
    )
}
_SCAN_TO_USAGE.update(
    {
        0x7E: 0x85,
        0x73: 0x87,
        0x70: 0x88,
        0x7D: 0x89,
        0x79: 0x8A,
        0x7B: 0x8B,
        0x5C: 0x8C,
        0x72: 0x90,
        0x71: 0x91,
        0x78: 0x92,
        0x77: 0x93,
        0x1D: 0xE0,
        0x2A: 0xE1,
        0x38: 0xE2,
        0xE05B: 0xE3,
        0xE01D: 0xE4,
        0x36: 0xE5,
        0xE038: 0xE6,
        0xE05C: 0xE7,
    }
)
# Consumer controls use the virtual key, because some older profiles saved a
# synthetic scan code for media keys.
_CONSUMER_KEYS = dict(
    enumerate(
        (
            0x224,
            0x225,
            0x227,
            0x226,
            0x221,
            0x22A,
            0x223,
            0xE2,
            0xEA,
            0xE9,
            0xB5,
            0xB6,
            0xB7,
            0xCD,
            0x18A,
            0x183,
            0x192,
            0x194,
        ),
        start=0xA6,
    )
)


def keyboard_usage(virtual_key, scan, flags):
    """Translate a Windows input to its HID report kind and usage."""
    if flags & 4:  # KEYEVENTF_UNICODE represents text, not a physical key.
        return None
    if virtual_key in _CONSUMER_KEYS:
        return "consumer", _CONSUMER_KEYS[virtual_key]
    if virtual_key == win32con.VK_PAUSE:
        return "key", 0x48
    if virtual_key == win32con.VK_NUMLOCK:
        return "key", 0x53
    if virtual_key == win32con.VK_SNAPSHOT:
        return "key", 0x46
    if not scan:
        import win32api

        scan = win32api.MapVirtualKey(virtual_key, 4)  # MAPVK_VK_TO_VSC_EX
    if flags & 1 and scan <= 0xFF:
        scan |= 0xE000
    if usage := _SCAN_TO_USAGE.get(scan):
        return "key", usage
    return None
