# The sample code below is for illustrative purposes only on how to write a plugin for GEX.
# Please be sure to follow any licensing requirements when running code derived from this example.

""" Map TrackIR pose data through the GEX class-based user plugin API."""

import ctypes
import logging
import os
import winreg
from ctypes import wintypes
from hashlib import sha256
from math import isfinite
from pathlib import Path
from time import monotonic

import win32api
from PySide6 import QtCore, QtWidgets

from gremlin import shared_state
from gremlin.input_types import InputType
from gremlin.ui.user_plugin_management import AbstractPluginModule, pluginPanelWidget

syslog = logging.getLogger("system")
AXES = ("X", "Y", "Z", "Yaw", "Pitch", "Roll")
NEUTRAL = (0.0,) * len(AXES)
STALE_AFTER = 0.75
DLL_NAME = "NPClient64.dll"
REGISTRY_PATH = r"Software\NaturalPoint\NATURALPOINT\NPClient Location"
# Digests of the two protocol identifiers published in NaturalPoint's implementation guide.
DLL_SIGNATURE = "6c38bbcd0261d306a2cc7dd5d9eff3c85730f279a6913807367ddab642d8f09a"
APP_SIGNATURE = "b2408dd94dd0552eb83b1f594b2f2c20a409f566cfd801accc73947f7e6f3c5f"


class _Signature(ctypes.Structure):
    _fields_ = [("client", ctypes.c_char * 200), ("host", ctypes.c_char * 200)]


class _PoseFrame(ctypes.Structure):
    _pack_ = 1
    _fields_ = [
        ("status", ctypes.c_uint16),
        ("frame_id", ctypes.c_uint16),
        ("checksum", ctypes.c_uint32),
        ("angles", ctypes.c_float * 3),  # Roll, pitch, yaw in the vendor ABI.
        ("position", ctypes.c_float * 3),
        ("unused", ctypes.c_float * 9),
    ]


def _installation_folders():
    # Check both registry views so the plugin can find a 32-bit TrackIR installation.
    for view in (winreg.KEY_WOW64_64KEY, winreg.KEY_WOW64_32KEY):
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, REGISTRY_PATH, access=winreg.KEY_READ | view) as key:
                folder, kind = winreg.QueryValueEx(key, "Path")
        except OSError:
            continue
        if kind in (winreg.REG_SZ, winreg.REG_EXPAND_SZ) and folder:
            yield Path(os.path.expandvars(folder))
    for key in ("ProgramFiles(x86)", "ProgramFiles"):
        if root := os.environ.get(key):
            yield Path(root) / "TrackIR5"
            yield Path(root) / "NaturalPoint" / "TrackIR5"


def find_client_dll():
    """Find the vendor client without searching the working directory or PATH."""
    for folder in _installation_folders():
        path = folder / DLL_NAME
        if not path.is_absolute() or not path.is_file():
            continue
        try:
            translations = win32api.GetFileVersionInfo(str(path), r"\VarFileInfo\Translation")
            for language, codepage in translations:
                key = rf"\StringFileInfo\{language:04x}{codepage:04x}\CompanyName"
                company = win32api.GetFileVersionInfo(str(path), key)
                if company.casefold().startswith("naturalpoint"):
                    return path
        except win32api.error:
            continue
    raise FileNotFoundError("NaturalPoint's NPClient64.dll was not found. Install and start TrackIR 5.")


class _TrackIRClient:
    """Independent binding of the documented NPClient calls."""

    def __init__(self, path):
        self._dll = ctypes.WinDLL(str(path))
        self._frame = _PoseFrame()
        self._last_frame_id = None
        self._registered = False
        self._transmitting = False
        self._get_signature = self._bind("NP_GetSignature", ctypes.POINTER(_Signature))
        self._register_window = self._bind("NP_RegisterWindowHandle", wintypes.HWND)
        self._unregister_window = self._bind("NP_UnregisterWindowHandle")
        self._register_profile = self._bind("NP_RegisterProgramProfileID", ctypes.c_uint16)
        self._request_data = self._bind("NP_RequestData", ctypes.c_uint16)
        self._start_data = self._bind("NP_StartDataTransmission")
        self._stop_data = self._bind("NP_StopDataTransmission")
        self._get_data = self._bind("NP_GetData", ctypes.POINTER(_PoseFrame))

    def _bind(self, name, *argtypes):
        function = getattr(self._dll, name)
        function.argtypes = argtypes
        function.restype = ctypes.c_int
        return function

    @staticmethod
    def _check(result, operation):
        if result:
            raise RuntimeError(f"{operation} failed (TrackIR error {result}).")

    def connect(self, hwnd, profile_id):
        signature = _Signature()
        self._check(self._get_signature(ctypes.byref(signature)), "Verify TrackIR client")
        if (
            sha256(signature.client).hexdigest() != DLL_SIGNATURE
            or sha256(signature.host).hexdigest() != APP_SIGNATURE
        ):
            raise RuntimeError("Could not verify the TrackIR client and host. Start NaturalPoint TrackIR 5 first.")

        self._check(self._register_window(hwnd), "Register GEX window")
        self._registered = True
        self._check(self._register_profile(profile_id), "Register developer profile ID")
        self._check(self._request_data(0x77), "Request six pose axes")
        self._check(self._start_data(), "Start TrackIR data")
        self._transmitting = True

    def read_axes(self):
        frame = self._frame
        if self._get_data(ctypes.byref(frame)) or frame.status != 0 or frame.frame_id == self._last_frame_id:
            return None

        self._last_frame_id = frame.frame_id
        roll, pitch, yaw = frame.angles
        values = (*frame.position, yaw, pitch, roll)
        if not all(isfinite(value) for value in values):
            return None
        return tuple(max(-1.0, min(1.0, value / 16383.0)) for value in values)

    def close(self):
        try:
            if self._transmitting:
                self._transmitting = False
                self._check(self._stop_data(), "Stop TrackIR data")
        finally:
            if self._registered:
                self._registered = False
                self._check(self._unregister_window(), "Unregister GEX window")


class TrackIRSettings(pluginPanelWidget):
    """Settings shown and saved by the GEX Plugins tab."""

    def __init__(self):
        super().__init__("Settings")
        self.profile_id = QtWidgets.QSpinBox()
        self.profile_id.setRange(0, 65535)
        self.profile_id.setSpecialValueText("Not set")
        self.profile_id.setToolTip("Enter the NaturalPoint developer profile ID authorized for this example.")
        self.status = QtWidgets.QLabel("Profile stopped.")
        self.status.setWordWrap(True)
        form = QtWidgets.QFormLayout()
        form.addRow("TrackIR developer profile ID", self.profile_id)
        self.main_layout.addLayout(form)
        self.main_layout.addWidget(self.status)

    def to_xml(self):
        node = super().to_xml()
        node.set("developer-profile-id", str(self.profile_id.value()))
        return node

    def from_xml(self, node, data=None, extra_data=None):
        super().from_xml(node, data, extra_data)
        try:
            value = int(node.get("developer-profile-id", "0"))
        except ValueError:
            value = 0
        self.profile_id.setValue(value if 0 <= value <= 65535 else 0)


class TrackIRPlugin(AbstractPluginModule):
    """Expose the six mappable axes on the TrackIR device tab."""

    name = "TrackIR"
    description = "Map six TrackIR head-tracking axes: X, Y, Z, yaw, pitch, and roll."
    version = "1.0"
    _owner = None

    def __init__(self, profile=None, *, instance_id=None):
        super().__init__(profile, instance_id=instance_id)
        self._panel = self.registerPanelWidget("Settings", TrackIRSettings())
        for name in AXES:
            self.registerInputItem(name, input_type=InputType.JoystickAxis)

        self._client = None
        self._last_pose = None
        self._last_sample = None
        self._timer = QtCore.QTimer(self._panel, interval=8, timerType=QtCore.Qt.TimerType.PreciseTimer)
        self._timer.timeout.connect(self._poll)

    def start(self):
        profile_id = self._panel.profile_id.value()
        if not profile_id:
            self._panel.status.setText("Set an authorized TrackIR developer profile ID in Settings.")
            return
        if TrackIRPlugin._owner is not None:
            self._panel.status.setText("Another TrackIR plugin instance is already connected.")
            return
        try:
            path = find_client_dll()
            self._client = _TrackIRClient(path)
            self._client.connect(int(shared_state.ui.winId()), profile_id)
        except (OSError, AttributeError, RuntimeError) as error:
            self.stop()
            self._panel.status.setText(str(error))
            syslog.warning("TrackIR: %s", error)
            return

        TrackIRPlugin._owner = self
        self._panel.status.setText("Waiting for TrackIR tracking.")
        self._timer.start()

    def stop(self):
        self._timer.stop()
        client, self._client = self._client, None
        if TrackIRPlugin._owner is self:
            TrackIRPlugin._owner = None
        try:
            if client is not None:
                client.close()
        except (OSError, RuntimeError):
            syslog.exception("Could not close the TrackIR connection")
        self._last_sample = None
        self._last_pose = None
        self._panel.status.setText("Profile stopped.")

    def _poll(self):
        pose = self._client.read_axes()
        now = monotonic()
        if pose is not None:
            if self._last_sample is None:
                self._panel.status.setText("Receiving TrackIR tracking.")
            self._last_sample = now
            self._publish(pose)
        elif self._last_sample is not None and now - self._last_sample >= STALE_AFTER:
            self._last_sample = None
            self._publish(NEUTRAL)
            self._panel.status.setText("Waiting for TrackIR tracking.")

    def _publish(self, pose):
        previous = self._last_pose
        for index, (name, value) in enumerate(zip(AXES, pose)):
            if previous is None or value != previous[index]:
                self.setAxisInputValue(name, value)
        self._last_pose = pose


plugin_class = TrackIRPlugin
