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

"""Windows desktop capture shared by GEX plugins, overlays and OCR."""

import ctypes
import logging
import subprocess
from ctypes import wintypes

import pywintypes
import win32api
import win32gui
from PySide6 import QtCore, QtGui

from gremlin.ffmpeg import find_ffmpeg

syslog = logging.getLogger("system")


def _qimage_from_dibits(gdi32, hdc_mem, hbmp, width: int, height: int) -> QtGui.QImage | None:
    """Convert a DIB (Device Independent Bitmap) in memory to a QT QImage."""

    class BITMAPINFOHEADER(ctypes.Structure):
        _fields_ = [
            ("biSize", wintypes.DWORD),
            ("biWidth", wintypes.LONG),
            ("biHeight", wintypes.LONG),
            ("biPlanes", wintypes.WORD),
            ("biBitCount", wintypes.WORD),
            ("biCompression", wintypes.DWORD),
            ("biSizeImage", wintypes.DWORD),
            ("biXPelsPerMeter", wintypes.LONG),
            ("biYPelsPerMeter", wintypes.LONG),
            ("biClrUsed", wintypes.DWORD),
            ("biClrImportant", wintypes.DWORD),
        ]

    class BITMAPINFO(ctypes.Structure):
        _fields_ = [("bmiHeader", BITMAPINFOHEADER), ("bmiColors", wintypes.DWORD * 3)]

    bmi = BITMAPINFO()
    bmi.bmiHeader.biSize = ctypes.sizeof(BITMAPINFOHEADER)
    bmi.bmiHeader.biWidth = width
    bmi.bmiHeader.biHeight = -height  # top-down
    bmi.bmiHeader.biPlanes = 1
    bmi.bmiHeader.biBitCount = 32
    bmi.bmiHeader.biCompression = 0
    buf = (ctypes.c_char * (width * height * 4))()
    got = gdi32.GetDIBits(hdc_mem, hbmp, 0, height, buf, ctypes.byref(bmi), 0)
    if got != height:
        return None
    image = QtGui.QImage(bytes(buf), width, height, width * 4, QtGui.QImage.Format_RGB32)
    return image.copy()


def grab_screen_image():
    """Capture the virtual desktop at its native size, including all monitors."""
    user32 = ctypes.windll.user32
    # Virtual desktop origin and extent can differ from those of the primary monitor.
    left, top, width, height = (user32.GetSystemMetrics(index) for index in (76, 77, 78, 79))
    return grab_screen_rect(left, top, width, height, max_width=None, include_layered=True)


def foreground_window():
    """Return the foreground window handle, or zero when no window has focus."""
    return win32gui.GetForegroundWindow()


def _client_rect(hwnd):
    """gets the client rectangle in screen coordinates for the given window handle"""
    left, top, right, bottom = win32gui.GetClientRect(hwnd)
    x, y = win32gui.ClientToScreen(hwnd, (left, top))
    return QtCore.QRect(x, y, right - left, bottom - top)


def grab_foreground_window(hwnd):
    """Capture the visible game client and any overlays displayed over it."""
    if not hwnd or foreground_window() != hwnd:
        return None

    # Win32 client and monitor coordinates must both be in physical pixels.
    user32 = ctypes.WinDLL("user32")
    set_dpi_context = user32.SetThreadDpiAwarenessContext
    set_dpi_context.argtypes = (wintypes.HANDLE,)
    set_dpi_context.restype = wintypes.HANDLE
    previous_context = set_dpi_context(-4)  # DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2

    try:
        bounds = _client_rect(hwnd)
        if bounds.isEmpty():
            return None
        image = _grab_display_region(bounds)
        if foreground_window() == hwnd and _client_rect(hwnd) == bounds:
            return image
    except OSError, pywintypes.error:
        syslog.debug("Foreground window became unavailable during capture", exc_info=True)
    finally:
        if previous_context:
            set_dpi_context(previous_context)
    return None


def _grab_display_region(bounds):
    """Assemble the visible portions of a client that can span multiple displays."""
    pieces = []
    for monitor, _, (left, top, right, bottom) in win32api.EnumDisplayMonitors():
        display = QtCore.QRect(left, top, right - left, bottom - top)
        region = bounds.intersected(display)
        if not region.isEmpty():
            pieces.append((int(monitor), display, region))
    if not pieces:
        return None

    ffmpeg = find_ffmpeg()
    canvas = QtGui.QImage(bounds.size(), QtGui.QImage.Format.Format_RGB32)
    if canvas.isNull():
        return None
    canvas.fill(QtCore.Qt.GlobalColor.black)
    painter = QtGui.QPainter(canvas)
    try:
        for monitor, display, region in pieces:
            image = _grab_graphics_region(ffmpeg, monitor, display, region) if ffmpeg else None
            if image is None:
                image = grab_screen_rect(
                    region.x(),
                    region.y(),
                    region.width(),
                    region.height(),
                    max_width=None,
                    include_layered=True,
                )
            if image is None:
                return None
            painter.drawImage(region.topLeft() - bounds.topLeft(), image)
    finally:
        painter.end()
    return canvas


def _grab_graphics_region(ffmpeg, monitor, display, region):
    # Capture a display through Windows Graphics Capture so separate overlay
    # windows appear in the same frame. Crop within that display's coordinates.
    source = (
        f"gfxcapture=hmonitor={monitor}:capture_cursor=0"
        f":crop_left={region.left() - display.left()}:crop_top={region.top() - display.top()}"
        f":crop_right={display.right() - region.right()}:crop_bottom={display.bottom() - region.bottom()}"
        ",hwdownload,format=bgra,format=rgb24"
    )
    try:
        result = subprocess.run(
            [str(ffmpeg), "-nostdin", "-loglevel", "error", "-filter_complex", source, "-frames:v", "1", "-c:v", "png", "-f", "image2pipe", "pipe:1"],
            capture_output=True,
            timeout=5,
            creationflags=subprocess.CREATE_NO_WINDOW,
            check=False,
        )
    except OSError, subprocess.TimeoutExpired:
        syslog.debug("Windows Graphics Capture was unavailable", exc_info=True)
        return None
    if result.returncode:
        syslog.debug("Windows Graphics Capture failed: %s", result.stderr.decode(errors="replace").strip())
        return None
    image = QtGui.QImage.fromData(result.stdout, "PNG")
    return image if image.size() == region.size() else None


def grab_screen_rect(left, top, width, height, max_width=1920, *, include_layered=False):
    """Capture a desktop rectangle, optionally scaling it down to max_width."""
    left, top, width, height = map(int, (left, top, width, height))
    if width <= 0 or height <= 0:
        return None
    target_width = min(width, max(1, int(max_width))) if max_width is not None else width
    target_height = max(1, round(height * target_width / width))
    user32 = ctypes.WinDLL("user32")
    gdi32 = ctypes.WinDLL("gdi32")
    user32.GetDC.restype = wintypes.HDC
    user32.ReleaseDC.argtypes = (wintypes.HWND, wintypes.HDC)
    gdi32.CreateCompatibleDC.argtypes = (wintypes.HDC,)
    gdi32.CreateCompatibleDC.restype = wintypes.HDC
    gdi32.CreateCompatibleBitmap.argtypes = (wintypes.HDC, ctypes.c_int, ctypes.c_int)
    gdi32.CreateCompatibleBitmap.restype = wintypes.HBITMAP
    gdi32.SelectObject.argtypes = (wintypes.HDC, wintypes.HGDIOBJ)
    gdi32.SelectObject.restype = wintypes.HGDIOBJ
    gdi32.DeleteObject.argtypes = (wintypes.HGDIOBJ,)
    gdi32.DeleteDC.argtypes = (wintypes.HDC,)

    screen = user32.GetDC(None)
    if not screen:
        return None
    memory = bitmap = previous = None
    try:
        memory = gdi32.CreateCompatibleDC(screen)
        bitmap = gdi32.CreateCompatibleBitmap(screen, target_width, target_height)
        if not memory or not bitmap:
            return None
        previous = gdi32.SelectObject(memory, bitmap)
        if not previous:
            return None
        operation = 0x00CC0020  # SRCCOPY
        if include_layered:
            operation |= 0x40000000  # CAPTUREBLT
        source = wintypes.HDC(screen)
        destination = wintypes.HDC(memory)
        if (target_width, target_height) == (width, height):
            copied = gdi32.BitBlt(destination, 0, 0, width, height, source, left, top, operation)
        else:
            gdi32.SetStretchBltMode(destination, 3)  # COLORONCOLOR
            copied = gdi32.StretchBlt(
                destination,
                0,
                0,
                target_width,
                target_height,
                source,
                left,
                top,
                width,
                height,
                operation,
            )
        gdi32.SelectObject(memory, previous)
        previous = None
        if copied:
            return _qimage_from_dibits(gdi32, destination, wintypes.HBITMAP(bitmap), target_width, target_height)
        return None
    except OSError, ctypes.ArgumentError, OverflowError:
        syslog.exception("Desktop capture failed")
        return None
    finally:
        if previous:
            gdi32.SelectObject(memory, previous)
        if bitmap:
            gdi32.DeleteObject(bitmap)
        if memory:
            gdi32.DeleteDC(memory)
        user32.ReleaseDC(None, screen)
