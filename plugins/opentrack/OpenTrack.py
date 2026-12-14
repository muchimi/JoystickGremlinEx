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


"""Map the six pose axes sent by OpenTrack's local UDP output."""

import logging
import math
import os
import socket
import struct
from pathlib import Path
from time import monotonic

import psutil
import win32con

from PySide6 import QtCore, QtWidgets

from gremlin import keyboard, sendinput, shared_state
from gremlin.config import Configuration
from gremlin.event_handler import EventHandler
from gremlin.input_types import InputType
from gremlin.ui.user_plugin_management import AbstractPluginModule, pluginPanelWidget

syslog = logging.getLogger("system")
AXES = ("X", "Y", "Z", "Yaw", "Pitch", "Roll")


POSE_PACKET = struct.Struct("<6d")
AXIS_LIMITS = (50.0, 50.0, 50.0, 180.0, 180.0, 180.0)
NEUTRAL = (0,) * len(AXES)
STREAM_TIMEOUT = 0.75
EXECUTABLE_NAME = "opentrack.exe"
ENABLE_TRACKING = "/opentrack/enable"
DISABLE_TRACKING = "/opentrack/disable"
SHORTCUT_MODIFIERS = {"ctrl": "leftcontrol", "alt": "leftalt", "shift": "leftshift"}
PRESENCE_CONDITION_ID = "2224bd98-cf82-4beb-9710-000000000007"


def decode_pose(packet):
    """Convert one little-endian six-axis pose to signed joystick axis values."""
    if len(packet) != POSE_PACKET.size:
        return None
    pose = POSE_PACKET.unpack(packet)
    if not all(math.isfinite(value) for value in pose):
        return None
    return tuple(round(max(-1.0, min(1.0, value / limit)) * 32767) for value, limit in zip(pose, AXIS_LIMITS))


def open_pose_socket(port):
    receiver = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            receiver.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        receiver.bind(("127.0.0.1", port))
        receiver.setblocking(False)  # @IgnoreException
    except OSError:
        receiver.close()
        raise
    return receiver


def read_latest_pose(receiver):
    latest = None
    for _ in range(32):
        try:
            packet = receiver.recv(65535)  # @IgnoreException
        except BlockingIOError:
            break
        if (pose := decode_pose(packet)) is not None:
            latest = pose
    return latest


def is_running():
    return any(
        (process.info["name"] or "").casefold() == EXECUTABLE_NAME
        for process in psutil.process_iter(("name",))
    )


def find_executable(configured_path):
    if configured_path:
        path = Path(configured_path)
        if path.is_absolute() and path.name.casefold() == EXECUTABLE_NAME and path.is_file():
            return path
    for name in ("ProgramFiles(x86)", "ProgramFiles"):
        if folder := os.environ.get(name):
            path = Path(folder) / "opentrack" / EXECUTABLE_NAME
            if path.is_absolute() and path.is_file():
                return path
    return None


def check_at_profile_start(parent, settings):
    """Offer to launch OpenTrack when the user activates a profile."""
    if is_running():
        return

    choice = QtWidgets.QMessageBox.warning(
        parent, "OpenTrack",
        "OpenTrack is not running. Start it before activating this profile?",
        QtWidgets.QMessageBox.StandardButton.Yes | QtWidgets.QMessageBox.StandardButton.No,
        QtWidgets.QMessageBox.StandardButton.No,
    )
    if choice != QtWidgets.QMessageBox.StandardButton.Yes:
        return

    executable = find_executable(settings.executable)
    if executable is None:
        filename, _ = QtWidgets.QFileDialog.getOpenFileName(
            parent, "Select the OpenTrack executable", "", "OpenTrack (opentrack.exe)"
        )
        if not filename:
            return
        executable = Path(filename)
        if executable.name.casefold() != EXECUTABLE_NAME:
            QtWidgets.QMessageBox.warning(parent, "OpenTrack", "Select opentrack.exe to launch OpenTrack.")
            return
    if is_running():
        return
    started, _ = QtCore.QProcess.startDetached(str(executable), [], str(executable.parent))
    if started:
        settings.executable = str(executable)
    else:
        QtWidgets.QMessageBox.warning(parent, "OpenTrack", f"Could not launch {executable}.")


def send_tracking_shortcut(shortcut):
    """Send one configured global keyboard chord to OpenTrack."""
    parts = [part.strip().casefold() for part in shortcut.split("+")]
    modifiers, trigger = parts[:-1], parts[-1]
    if (
        not trigger or trigger in SHORTCUT_MODIFIERS
        or len(set(modifiers)) != len(modifiers)
        or any(part not in SHORTCUT_MODIFIERS for part in modifiers)
    ):
        return False
    names = [SHORTCUT_MODIFIERS[part] for part in modifiers]
    names.append(trigger)
    keys = [keyboard.key_from_name(name, validate=True) for name in names]
    if any(key is None or key.is_mouse or not key.scan_code for key in keys):
        return False

    pressed = []
    sent = True
    try:
        for key in keys:
            flags = win32con.KEYEVENTF_SCANCODE
            if key.is_extended:
                flags |= win32con.KEYEVENTF_EXTENDEDKEY
            if not sendinput.send_key(key.virtual_code, key.scan_code, flags, use_profile_target=False):
                sent = False
                break
            pressed.append((key, flags))
    finally:
        for key, flags in reversed(pressed):
            if not sendinput.send_key(
                key.virtual_code, key.scan_code, flags | win32con.KEYEVENTF_KEYUP, use_profile_target=False,
            ):
                sent = False
    return sent


class OpenTrackSettings(pluginPanelWidget):
    """Store the plugin instance's settings with the profile."""

    def __init__(self):
        super().__init__("OpenTrack")
        # Seed existing plugin instances from the former global preferences.
        legacy = Configuration()._get_data
        self.executable = legacy("opentrack_executable", "")
        self.status = QtWidgets.QLabel("Configure OpenTrack to send UDP poses to 127.0.0.1.")
        self.status.setWordWrap(True)
        self.main_layout.addWidget(self.status)
        form = QtWidgets.QFormLayout()
        self.main_layout.addLayout(form)
        self.port = QtWidgets.QSpinBox()
        self.port.setRange(1, 65535)
        self.port.setValue(legacy("opentrack_port", 4242))
        form.addRow("UDP port", self.port)
        self.start_chord = legacy("opentrack_start_shortcut", "")
        self.stop_chord = legacy("opentrack_stop_shortcut", "")
        self.start_shortcut = QtWidgets.QLineEdit(self.start_chord)
        self.stop_shortcut = QtWidgets.QLineEdit(self.stop_chord)
        self.start_shortcut.textChanged.connect(lambda value: setattr(self, "start_chord", value.strip()))
        self.stop_shortcut.textChanged.connect(lambda value: setattr(self, "stop_chord", value.strip()))
        for label, field in (("Start shortcut", self.start_shortcut), ("Stop shortcut", self.stop_shortcut)):
            field.setPlaceholderText("Match OpenTrack, e.g. Ctrl+Shift+F9")
            form.addRow(label, field)

    def to_xml(self):
        node = super().to_xml()
        node.set("port", str(self.port.value()))
        node.set("executable", self.executable)
        node.set("start-shortcut", self.start_chord)
        node.set("stop-shortcut", self.stop_chord)
        return node

    def from_xml(self, node, data=None, extra_data=None):
        super().from_xml(node, data, extra_data)
        if (port := node.get("port", "")).isdecimal():
            self.port.setValue(int(port))
        self.executable = node.get("executable", self.executable)
        self.start_shortcut.setText(node.get("start-shortcut", self.start_shortcut.text()))
        self.stop_shortcut.setText(node.get("stop-shortcut", self.stop_shortcut.text()))


class OpenTrackPlugin(AbstractPluginModule):
    name = "OpenTrack"
    description = "Map six head-tracking axes from OpenTrack's UDP output."
    version = "1.0"

    def __init__(self, profile=None, *, instance_id=None):
        super().__init__(profile, instance_id=instance_id)
        for axis in AXES:
            self.registerInputItem(axis, input_type=InputType.JoystickAxis)
        for name, address in (("Enable tracking", ENABLE_TRACKING), ("Disable tracking", DISABLE_TRACKING)):
            self.registerTrigger(name, callback=self._tracking_command).default_osc_address = address

        self._socket = None
        self._osc = None
        self._last_pose = None
        self._last_packet = None
        self._settings = self.registerPanelWidget("Settings", OpenTrackSettings())
        self._status = self._settings.status
        self._timer = QtCore.QTimer(self._settings, interval=8, timerType=QtCore.Qt.TimerType.PreciseTimer)
        self._timer.timeout.connect(self._poll)

    def register_conditions(self):
        self.registerPresenceCondition(
            PRESENCE_CONDITION_ID, "OpenTrack installed",
            "The OpenTrack plugin is present in this profile.",
        )

    def start(self):
        parent = shared_state.ui if isinstance(shared_state.ui, QtWidgets.QWidget) else None
        check_at_profile_start(parent, self._settings)
        port = self._settings.port.value()
        try:
            self._socket = open_pose_socket(port)
        except OSError:
            self._status.setText(f"Could not open UDP port {port}.")
            syslog.exception("OpenTrack could not open UDP port %s", port)
            return
        self._status.setText(f"Waiting for OpenTrack on UDP port {port}.")
        if Configuration().startup_osc_enabled:
            from gremlin.ui.osc_device import OscInterface

            self._osc = OscInterface()
            self._osc.osc_message.connect(self._handle_bare_osc)
            self._osc.ensureStarted()
        self._timer.start()

    def _handle_bare_osc(self, address, args):
        bare_press = not args or (len(args) == 1 and args[0] is True)
        if bare_press and any(trigger.osc_address == address for trigger in self.triggers.values()):
            EventHandler().dispatch_plugin_osc(address, (1,))

    def _tracking_command(self, name):
        if not is_running():
            return False
        shortcut = self._settings.start_chord if name == "Enable tracking" else self._settings.stop_chord
        if send_tracking_shortcut(shortcut):
            return True
        syslog.warning("OpenTrack could not send the shortcut for %s. Check the plugin settings.", name)
        return False

    def _poll(self):
        if self._socket is None or not shared_state.is_running:
            return
        try:
            pose = read_latest_pose(self._socket)
        except OSError:
            syslog.exception("OpenTrack UDP receiver stopped")
            self.stop()
            self._status.setText("OpenTrack UDP receiver stopped.")
            return
        now = monotonic()
        if pose is not None:
            self._last_packet = now
            self._status.setText("Receiving OpenTrack poses.")
            self._publish_pose(pose)
        elif self._last_packet is not None and now - self._last_packet >= STREAM_TIMEOUT:
            self._last_packet = None
            self._status.setText("OpenTrack timed out. Axes returned to center.")
            self._publish_pose(NEUTRAL)

    def _publish_pose(self, pose):
        previous, self._last_pose = self._last_pose, pose
        for index, (axis, value) in enumerate(zip(AXES, pose)):
            if previous is None or previous[index] != value:
                self.setAxisInputValue(axis, value / 32767)

    def stop(self):
        self._timer.stop()
        if self._osc is not None:
            self._osc.osc_message.disconnect(self._handle_bare_osc)
            self._osc = None
        if self._socket is not None:
            self._socket.close()
            self._socket = None
        if self._last_pose is not None:
            self._publish_pose(NEUTRAL)
        self._last_pose = self._last_packet = None


plugin_class = OpenTrackPlugin
