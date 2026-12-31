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

# Based on original concept / code by Lionel Ott - Copyright (C) 2015 - 2019 Lionel Ott
#
# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU General Public License as published by
# the Free Software Foundation, either version 3 of the License, or
# (at your option) any later version.
#
# This program is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
# GNU General Public License for more details.
#
# You should have received a copy of the GNU General Public License
# along with this program.  If not, see <http://www.gnu.org/licenses/>.

from __future__ import annotations  # deprecated with python 3.14+

import enum
import logging
import math
import os
import threading
import time
import traceback
from collections.abc import Callable
from typing import ClassVar

import numpy as np
from lxml import etree as ElementTree
from psygnal import Signal
from PySide6 import QtCore, QtGui, QtWidgets
from shiboken6 import Shiboken

import dinput
import gremlin.actions
import gremlin.base_profile
import gremlin.config
import gremlin.curve_handler
import gremlin.event_handler
import gremlin.execution_graph
import gremlin.input_item
import gremlin.input_types
import gremlin.joystick_handling
import gremlin.keyboard
import gremlin.pid
import gremlin.remote
import gremlin.shared_state
import gremlin.singleton_decorator
import gremlin.ui.midi_device
import gremlin.ui.osc_device
import gremlin.util
import vjoy.vjoy
from gremlin import input_devices, joystick_handling, util
from gremlin.axis_bump import AxisBump, output_lock
from gremlin.error import ProfileError
from gremlin.input_types import InputType
from gremlin.momentary_input import MomentaryBinding
from gremlin.remote import RemoteClientWidget, remote_control
from gremlin.repeater import AcceleratedEncoder, PulseWorker
from gremlin.types import ActivationRule, ButtonOutputMode, DeviceType, SendType, SyncMode, VjoyAction
from gremlin.ui.keyboard_input import KeyboardInputWidget
from gremlin.ui.qsliderwidget import QSliderWidget
from gremlin.ui.ui_common import (
    Buttons,
    Color,
    ConfirmBox,
    Icons,
    InputListenerWidget,
    QArrowPairWidget,
    QAutoResizeStackedWidget,
    QAxisRepeaterProgressbar,
    QCurveWidget,
    QDataCheckbox,
    QDataComboBox,
    QDataLabel,
    QDataLineEdit,
    QDataPushButton,
    QDataRadioButton,
    QDataRadioButtonGroup,
    QDataWidget,
    QDelayWidget,
    QExecuteWidget,
    QFailoverWidget,
    QFloatLineEdit,
    QFrameBox,
    QHatSelectorComboBox,
    QHorizontalLine,
    QHorizontalSeparator,
    QIconLabel,
    QIntLineEdit,
    QProgressBar,
    QRoundedGroupBox,
    QShowAtCursorDialog,
    QSideBarContainer,
    QSyncModeWidget,
    QUsedPushButton,
    QWarningWidget,
    clear_layout,
    get_text_width,
    getGridContainer,
    getHContainer,
    getLayoutWidgetHeight,
    getVContainer,
    synchronize_grids,
)
from gremlin.util import load_icon, load_pixmap, safe_format, safe_read, scale_to_range

IdMapToButton = -2  # map to button special ID
# os.environ['LINE_PROFILE'] = "1"

syslog = logging.getLogger("system")

_PID_MIN_DURATION = 0.05
_PID_MAX_DURATION = 120.0
_PID_GAIN_SETTINGS = (
    ("kp", "P gain", 0.01, 100.0, "Correction proportional to the remaining distance."),
    ("ki", "I gain", 0.0, 100.0, "Correction based on accumulated error."),
    ("kd", "D gain", 0.0, 0.99, "Damping based on the rate of axis movement."),
)


class EncoderMode(enum.Enum):
    Relative = 0  # relative mode - increments based on encoder input
    Spring = 1  # spring mode - returns the axis to the target position after the encoder stops moving

    @staticmethod
    def from_string(mode_str: str) -> EncoderMode:
        try:
            match mode_str.casefold():
                case "relative":
                    return EncoderMode.Relative
                case "spring":
                    return EncoderMode.Spring
            return EncoderMode[mode_str]
        except KeyError:
            return EncoderMode.Relative

    @staticmethod
    def to_string(mode: EncoderMode) -> str:
        return mode.name.casefold()

    @staticmethod
    def tooltip(mode: EncoderMode) -> str:
        match mode:
            case EncoderMode.Relative:
                return "Relative mode - increments based on encoder input"
            case EncoderMode.Spring:
                return "Spring mode - returns the axis to the target position after the encoder stops moving"
        return ""


class StepMode(enum.Enum):
    NotSet = 0
    Velocity = 1  # while input is pressed, accelerates at the specified velocity
    Stepped = 2  # stepped mode - increments in discrete steps
    Encoder = 3  # encoder mode - increments based on encoder input - this counts encoder steps and keeps on going until input stops - uses a delay to determine when to stop after the last encoder trigger
    PID = 4  # momentary inputs change a smoothly followed target
    SteppedPID = 5  # stepped mode with PID control (smooth transition to next value using PID controller)

    @staticmethod
    def from_string(mode_str: str) -> StepMode:
        try:
            match mode_str.casefold():
                case "velocity":
                    return StepMode.Velocity
                case "stepped":
                    return StepMode.Stepped
                case "encoder":
                    return StepMode.Encoder
                case "pid":
                    return StepMode.PID
                case "steppedpid":
                    return StepMode.SteppedPID
            return StepMode[mode_str]
        except KeyError:
            return StepMode.NotSet

    @staticmethod
    def to_string(mode: StepMode) -> str:
        return mode.name.casefold()

    @staticmethod
    def display_name(mode: StepMode) -> str:
        match mode:
            case StepMode.NotSet:
                return "Not Set"
            case StepMode.Velocity:
                return "Velocity"
            case StepMode.Stepped:
                return "Stepped"
            case StepMode.Encoder:
                return "Encoder"
            case StepMode.PID:
                return "PID"
            case StepMode.SteppedPID:
                return "Stepped+PID"
        return ""

    @staticmethod
    def tooltip(mode: StepMode) -> str:
        match mode:
            case StepMode.NotSet:
                return "Step mode not set"
            case StepMode.Velocity:
                return "While input is pressed, accelerates at the specified velocity"
            case StepMode.Stepped:
                return "Stepped mode - increments in discrete steps"
            case StepMode.Encoder:
                return "Encoder mode - increments based on encoder input"
            case StepMode.PID:
                return "Two momentary inputs change a target; the axis follows a curved PID response"
            case StepMode.SteppedPID:
                return "Stepped mode with PID control (smooth transition to next value using PID controller)"
        return ""


@gremlin.singleton_decorator.SingletonDecorator
class StepWidgetGroup:
    def __init__(self):
        self.group = QtWidgets.QButtonGroup()

    def clear(self):
        self.group = QtWidgets.QButtonGroup()

    def addButton(self, button):
        self.group.addButton(button)

    def removeButton(self, button):
        self.group.removeButton(button)


class MergeWidget(QDataWidget):
    """single merge step widget  - lets the user pick a device and axis"""

    delete_requested = QtCore.Signal(object)  # requesdt to delete (passes the data block)
    changed = QtCore.Signal(object)  # request to update visualization (passes the data block)

    def __init__(self, data, label: str | None = None, filter_input=None, action_data=None, parent=None, *, selector_only=False):
        """creates a merge axis selector

        :param data : the merge block that sets or stores the return data
        :param label: label to display as a title
        :param filter_input : callback function - returns true if the entry is ok, false if not, the data passed is the device_id, input_id of the selection
        """

        super().__init__(parent=parent)

        self.id = gremlin.util.get_guid()  # unique ID of this widget, also the group ID of this widget for callback tracking
        self.main_layout = QtWidgets.QVBoxLayout(self)
        self.data: MergeData = data
        self._filter_input = filter_input
        self.action_data = action_data
        self._hook_requested = False

        config = gremlin.config.Configuration()

        self.main_layout.addWidget(QHorizontalLine())

        step_widget = QFrameBox(f"<b>{label if label else 'Merge Axis'}</b>")
        self.main_layout.addWidget(getHContainer(step_widget, widget_only=True))

        # merge operations
        self.container_merge_widget = QtWidgets.QWidget()
        self.container_merge_layout = QtWidgets.QVBoxLayout(self.container_merge_widget)

        self.merge_selector_device_widget = QDataComboBox()
        self.merge_selector_input_widget = QDataComboBox()

        device_widget = QtWidgets.QWidget()
        device_layout = QtWidgets.QGridLayout(device_widget)
        device_layout.addWidget(QtWidgets.QLabel("Device:" if selector_only else "Merge Device:"), 0, 0)
        device_layout.addWidget(self.merge_selector_device_widget, 0, 1)
        device_layout.addWidget(QtWidgets.QLabel(" "), 0, 2)
        device_layout.addWidget(QtWidgets.QLabel("Y axis:" if selector_only else "Merge Axis:"), 1, 0)
        device_layout.addWidget(self.merge_selector_input_widget, 1, 1)

        self.merge_device_listen_widget = Buttons.getListenWidget(callback=self._listen_cb, tooltip="Listen for the secondary axis")
        device_layout.addWidget(self.merge_device_listen_widget, 0, 2)
        if not selector_only:
            device_layout.addWidget(Buttons.getRemoveWidget(callback=self._remove_cb), 0, 3)
        device_layout.setColumnStretch(4, 2)

        self._repeater_widget = None
        self._repeater_label_widget = None

        self.container_merge_layout.addWidget(device_widget)

        self.merge_selector_device_widget.currentIndexChanged.connect(self._merged_device_changed_cb)
        self.merge_selector_input_widget.currentIndexChanged.connect(self._merged_input_changed_cb)

        # populate the selector with hardware inputs
        self.merge_device_map = {}  # holds the device information keyed by device_id (str)
        self.merge_input_map = {}  # holds the list of axes for the given device by device_id(str)
        self._merge_enabled = False

        if selector_only:
            self.main_layout.addWidget(self.container_merge_widget)
            self.updateDevices()
            return

        self.merge_curve_widget = QCurveWidget()
        self.merge_curve_widget.curveChanged.connect(self._handle_curve_changed)
        # merge operation mode
        self._merge_widgets_map = {}

        row_widgets = []
        self.option_widget = QtWidgets.QButtonGroup()

        self.merge_description_widget = QtWidgets.QLabel()
        merge_options = [
            [
                MergeOperationType.Add,
                MergeOperationType.Average,
                MergeOperationType.Center,
                MergeOperationType.Min,
                MergeOperationType.Max,
            ],
            [MergeOperationType.MaximumDeflection, MergeOperationType.ClosestToCenter],
            [MergeOperationType.WeightedBlend, MergeOperationType.SwitchOverride],
            [
                MergeOperationType.ScaleFull,
                MergeOperationType.ScaleFullCentered,
                MergeOperationType.ScaleHalf,
                MergeOperationType.ScaleHalfCentered,
            ],
            [MergeOperationType.Trim, MergeOperationType.TrimCentered],
        ]
        id = 0
        for merge_group in merge_options:
            widgets = []
            for merge_type in merge_group:
                description = MergeOperationType.to_description(merge_type)
                rb = QDataRadioButton(
                    label=MergeOperationType.to_display_name(merge_type),
                    data=merge_type,
                    tooltip=f"{description}\nA is the running result. B is the axis selected for this step.",
                )
                widgets.append(rb)
                self._merge_widgets_map[merge_type] = rb
                if merge_type == self.data.operation:
                    rb.setChecked(True)
                    self.merge_description_widget.setText(description)
                rb.clicked.connect(self._merge_mode_changed_cb)
                self.option_widget.addButton(rb, id=id)
                id += 1

            widget = getHContainer(widgets, widget_only=True)
            row_widgets.append(widget)

        self.merge_invert_widget = QtWidgets.QCheckBox("Invert")
        self.merge_invert_widget.setChecked(self.data.invert)
        self.merge_invert_widget.clicked.connect(self._merge_invert_changed_cb)
        row_widgets.append(self.merge_invert_widget)

        self.container_merge_options_widget = getVContainer(row_widgets, widget_only=True)

        widget = getHContainer(self.merge_description_widget, "Merge Operation:", widget_only=True)

        self.container_merge_layout.addWidget(widget)
        self.container_merge_layout.addWidget(self.container_merge_options_widget)

        self.blend_weight_widget = QtWidgets.QSpinBox()
        self.blend_weight_widget.setRange(0, 100)
        self.blend_weight_widget.setSuffix("%")
        self.blend_weight_widget.setValue(self.data.blend_weight)
        self.blend_weight_widget.setToolTip("Percentage from the added axis B. The remaining percentage comes from A.")
        self.blend_weight_widget.valueChanged.connect(self._blend_weight_changed)
        self.blend_options = getHContainer(["Axis B weight", self.blend_weight_widget], widget_only=True)
        self.container_merge_layout.addWidget(self.blend_options)

        from gremlin.ui.momentary_input import MomentaryBindingWidget

        self.override_widget = MomentaryBindingWidget(self.data.override_binding)
        self.override_widget.bindingChanged.connect(self._set_override_binding)
        self.override_options = getHContainer(["Override input", self.override_widget], widget_only=True)
        self.container_merge_layout.addWidget(self.override_options)
        self._update_operation_options()

        widgets = [self.merge_curve_widget]
        if config.show_input_axis:
            self._repeater_widget = QAxisRepeaterProgressbar()
            self._repeater_label_widget = QtWidgets.QLabel()
            widgets.extend(["|", "Step Output:", self._repeater_widget, self._repeater_label_widget])

            jep = gremlin.event_handler.JoystickEventProcessor()
            jep.registerListenerUICallback(
                device_guid=self.data.device_guid, input_type=InputType.JoystickAxis, input_id=self.data.input_id, callback=self._handle_input_axis_changed
            )

        widgets.append("||")
        widget = getHContainer(widgets, "Merge curve:", widget_only=True)
        self.container_merge_layout.addWidget(widget)

        self.main_layout.addWidget(self.container_merge_widget)

        self.updateDevices()

    def _handle_input_axis_changed(self, event):
        """handles individual input axis change for this step"""
        if self._repeater_widget is None or not Shiboken.isValid(self._repeater_widget) or not Shiboken.isValid(self._repeater_label_widget):
            return
        value = event.value
        self._repeater_widget.setValue(value)
        self._repeater_label_widget.setText(f"{value:0.4f}")

    def _cleanup_ui(self):
        if self._repeater_widget is not None:
            # visible and configured - remove the hook
            jep = gremlin.event_handler.JoystickEventProcessor()
            jep.unregisterListenerUICallback(
                device_guid=self.data.device_guid, input_type=InputType.JoystickAxis, input_id=self.data.input_id, callback=self._handle_input_axis_changed
            )

    def updateDevices(self):
        """updates the merge device list with the current device selection"""
        gremlin.util.assert_ui_thread()
        if not Shiboken.isValid(self) or not Shiboken.isValid(self.merge_selector_device_widget):
            return
        if gremlin.shared_state.current_profile is None:
            return

        devices = sorted(joystick_handling.axis_input_devices(), key=lambda x: x.name.casefold())
        devices = [dev for dev in devices if dev.device_guid != self.action_data.hardware_device_guid or dev.axis_count > 1]
        self._merge_enabled = bool(devices)

        if not devices:
            self.merge_selector_device_widget.setPlaceholderText("No other axis available")
            return
        default_device = next((dev for dev in devices if dev.device_id == self.data.device_id), None)
        missing_device = self.data.device_id and default_device is None
        selected_input_id = self.data.input_id
        if default_device is None:
            default_device = next((dev for dev in devices if dev.device_guid == self.action_data.hardware_device_guid), devices[0])
            selected_input_id = self.action_data.hardware_input_id + 1 if default_device.device_guid == self.action_data.hardware_device_guid else None

        selected_device_index = devices.index(default_device)
        with QtCore.QSignalBlocker(self.merge_selector_device_widget):
            self.merge_selector_device_widget.clear()
            for dev in devices:
                self.merge_device_map[dev.device_id] = dev
                axis_list = {}
                for index in range(dev.axis_count):
                    input_id = dev.axis_sequence_to_input_id(index)
                    if dev.device_guid == self.action_data.hardware_device_guid and input_id == self.action_data.hardware_input_id:
                        # skip self as a possible input
                        continue
                    axis_list[input_id] = dev.get_axis_name(input_id)
                if axis_list:
                    self.merge_input_map[dev.device_id] = axis_list
                    self.merge_selector_device_widget.addItem(dev.name, dev.device_id)

        self.last_merge_device_id = None

        if missing_device:
            # Keep the saved binding intact until the user chooses a replacement.
            with QtCore.QSignalBlocker(self.merge_selector_device_widget):
                self.merge_selector_device_widget.setPlaceholderText("Saved device unavailable")
                self.merge_selector_device_widget.setCurrentIndex(-1)
            return
        self._update_axis_list(default_device.device_id, selected_input_id)

        # select the default device
        with QtCore.QSignalBlocker(self.merge_selector_device_widget):
            self.merge_selector_device_widget.setCurrentIndex(selected_device_index)

    def event(self, event):
        if event.type() == QtCore.QEvent.Show:
            if self._hook_requested:
                self._do_hook()
        elif event.type() == QtCore.QEvent.Hide:
            self.unhook()
        return super().event(event)

    def _do_hook(self):
        if not self._hook_requested:
            self._hook_requested = True

    def unhook(self):
        if self._hook_requested:
            self._hook_requested = False

    def _handle_curve_changed(self, curve_data):
        """update made to the merged axis curve"""
        self.data.curve_data = curve_data
        if self.data.callback:
            # update the repeater data on curve change
            sd = gremlin.event_handler.AxisState()
            values = sd.getAxisValues(self.data.device_guid, self.data.input_id)
            if values:
                self.data.callback(values.actual)

    def setValue(self, value: float):
        """called when the axis value is updated"""
        gremlin.util.InvokeUiMethod(self._set_value_ui, value)

    def _set_value_ui(self, value: float):
        gremlin.util.assert_ui_thread()
        if not Shiboken.isValid(self):
            return

        syslog.info(f"set merged value: {value:0.4f}")

        if self._repeater_widget:
            self.merge_curve_widget.setValue(value)
            self._repeater_label_widget.setText(f"{value:0.04f}")
            self._repeater_widget.setValue(value)

    def _update_axis_list(self, device_id, select_input_id=None):
        """updates the axis list for a merge input"""

        if self.last_merge_device_id and gremlin.util.compare_guid(self.last_merge_device_id, device_id):
            return

        device = self.merge_device_map.get(device_id)

        with QtCore.QSignalBlocker(self.merge_selector_input_widget):
            self.merge_selector_input_widget.clear()
            if not device:
                return
            for input_id, axis_name in self.merge_input_map.get(device.device_id, {}).items():
                self.merge_selector_input_widget.addItem(axis_name, input_id)

            index = self.merge_selector_input_widget.findData(select_input_id)
            self.merge_selector_input_widget.setCurrentIndex(max(0, index))

            self.last_merge_device_id = device.device_id

        # update merge data block
        self.data.device_guid = device.device_guid
        self.data.device_id = device.device_id
        self.data.input_id = self.merge_selector_input_widget.currentData()

    @QtCore.Slot()
    def _merged_device_changed_cb(self):
        """merge device changed"""
        index = self.merge_selector_device_widget.currentIndex()
        device_id = self.merge_selector_device_widget.itemData(index)
        input_id = self.data.input_id

        self._update_axis_list(device_id, input_id)
        self.changed.emit(self.data)

    @QtCore.Slot()
    def _merged_input_changed_cb(self):
        """merge input changed"""
        index = self.merge_selector_input_widget.currentIndex()
        input_id = self.merge_selector_input_widget.itemData(index)
        self.data.input_id = input_id
        self.changed.emit(self.data)

    @QtCore.Slot(bool)
    def _merge_invert_changed_cb(self, checked: bool):
        self.data.invert = checked
        self.changed.emit(self.data)

    @QtCore.Slot(bool)
    def _merge_mode_changed_cb(self, checked: bool):
        """merge mode selection change"""
        widget = self.sender()
        op = widget.data
        self.data.operation = op
        description = _merge_operation_to_description_lookup[op]
        self.merge_description_widget.setText(description)
        self._update_operation_options()
        self.changed.emit(self.data)

    def _update_operation_options(self):
        self.blend_options.setVisible(self.data.operation == MergeOperationType.WeightedBlend)
        self.override_options.setVisible(self.data.operation == MergeOperationType.SwitchOverride)

    def _blend_weight_changed(self, weight):
        self.data.blend_weight = weight
        self.changed.emit(self.data)

    def _set_override_binding(self, binding):
        self.data.override_binding = binding
        self.changed.emit(self.data)

    def _remove_cb(self):
        message_box = QtWidgets.QMessageBox()
        message_box.setText("Delete confirmation")
        message_box.setInformativeText("This will delete this merge data.\nAre you sure?")
        pixmap = Icons.to_pixmap(Icons.warningIcon())
        message_box.setIconPixmap(pixmap)
        message_box.setStandardButtons(QtWidgets.QMessageBox.StandardButton.Ok | QtWidgets.QMessageBox.StandardButton.Cancel)
        message_box.setDefaultButton(QtWidgets.QMessageBox.StandardButton.Ok)
        gremlin.util.centerDialog(message_box)
        result = message_box.exec()
        if result == QtWidgets.QMessageBox.StandardButton.Ok:
            self._delete_confirmed_cb()

    def _delete_confirmed_cb(self):
        self.delete_requested.emit(self.data)

    def _listen_cb(self):
        gremlin.util.InvokeUiMethod(self._listen_ui)

    def _listen_ui(self):
        """listen to an input for an axis - runs on UI thread"""
        self.axis_listen_dialog = InputListenerWidget(
            [InputType.JoystickAxis],
            return_kb_event=False,
            filter_func=self._filter_input,
            callback=self._update_merged_axis,
            manual_selection=True,
        )

        # Display the dialog centered in the middle of the UI
        root = self
        while root.parent():
            root = root.parent()
        geom = root.geometry()

        self.axis_listen_dialog.setGeometry(
            int(geom.x() + geom.width() / 2 - 150),
            int(geom.y() + geom.height() / 2 - 75),
            300,
            150,
        )
        self.axis_listen_dialog.show()

    def _update_merged_axis(self, event: gremlin.event_handler.Event):
        """merged axis selected via the listen button - runs on UI thread"""
        device_id = event.device_id
        input_id = event.identifier
        self.data.device_id = device_id
        self.data.input_id = input_id
        self._select_merge_target(device_id, input_id)
        self.changed.emit(self.data)

    def _select_merge_target(self, device_id, input_id):
        gremlin.util.InvokeUiMethod(self._select_merge_target_ui, device_id, input_id)

    def _select_merge_target_ui(self, device_id, input_id):
        """selects a given merge axis"""
        if Shiboken.isValid(self):
            index = self.merge_selector_device_widget.findData(device_id)
            if index != -1:
                if index != self.merge_selector_device_widget.currentIndex():
                    with QtCore.QSignalBlocker(self.merge_selector_device_widget):
                        self.merge_selector_device_widget.setCurrentIndex(index)  # this also updates the axis list if needed
                        self._update_axis_list(device_id, input_id)
                        self.data.device_id = device_id
                        self.data.device_guid = gremlin.util.parse_guid(device_id)

                index = self.merge_selector_input_widget.findData(input_id)
                if index != -1 and index != self.merge_selector_input_widget.currentIndex():
                    with QtCore.QSignalBlocker(self.merge_selector_input_widget):
                        self.merge_selector_input_widget.setCurrentIndex(index)
                        self.data.input_id = input_id


class StepWidget(QDataWidget):
    selectionChanged = Signal(int, bool)  # fires when default flag changes (index, flag)
    valueChanged = Signal(int, float)  # fires when value changes (index, value)
    deleteRequested = Signal(int)  # fires when delete is requested

    def __init__(self, index, value):
        super().__init__()
        self.index = index
        layout = QtWidgets.QHBoxLayout(self)

        self.default_cb = QDataRadioButton("", tooltip="Set as axis start value", callback=self._step_selection_changed, data=index)

        # bg = StepWidgetGroup()
        # bg.group.addButton(self.default_cb)

        if index == -1:
            # default
            layout.addWidget(QtWidgets.QLabel("Auto"))
        else:
            w = get_text_width("-0.000")

            self.value_widget = QFloatLineEdit()
            self.value_widget.setMinimumWidth(w)
            self.value_widget.setValue(value)
            self.value_widget.valueChanged.connect(self._step_value_changed)

            self.delete_widget = QtWidgets.QPushButton()
            self.delete_widget.setToolTip("Delete step")
            self.delete_widget.setIcon(load_icon("mdi.delete"))
            self.delete_widget.setMaximumWidth(20)
            self.delete_widget.clicked.connect(self._delete)
            layout.addWidget(self.value_widget)
            layout.addWidget(self.delete_widget)

        layout.addWidget(self.default_cb)
        layout.addStretch()

    @QtCore.Slot(bool)
    def _step_selection_changed(self, checked: bool):
        if checked:
            self.selectionChanged.emit(self.index, checked)

    @QtCore.Slot()
    def _step_value_changed(self):
        self.valueChanged.emit(self.index, self.value_widget.value())

    @QtCore.Slot()
    def _delete(self):
        self.deleteRequested.emit(self.index)

    def value(self) -> float:
        return self.value_widget.value()

    def setValue(self, value: float):
        with QtCore.QSignalBlocker(self.value_widget):
            self.value_widget.setValue(value)

    def setChecked(self, checked: bool):
        """checks the widget"""
        with QtCore.QSignalBlocker(self.default_cb):
            self.default_cb.setChecked(checked)

    def isChecked(self) -> bool:
        """true if the widget is checked"""
        return self.default_cb.isChecked()

    def setSelectionEnabled(self, enabled: bool):
        """enable or disable selection"""
        with QtCore.QSignalBlocker(self.default_cb):
            self.default_cb.setEnabled(enabled)


class MergeOperationType(enum.IntEnum):
    """merge operation method"""

    NotSet = 0
    Add = 1  # the two inputs are added
    Average = 2  # the two inputs are averaged
    Center = 3  # centered (left - right)/2
    Min = 4  # min of two axes
    Max = 5  # max of two axes
    ScaleFull = (6,)  # scale -1 to +1
    ScaleHalf = (7,)  # scale 0 to + 1
    Multiply = (8,)  # multiplies one axis with the value of another
    Trim = (9,)  # trim
    TrimCentered = 10  # centered trim
    ScaleFullCentered = 11  # scale centered
    ScaleHalfCentered = 12
    MaximumDeflection = 13
    ClosestToCenter = 14
    WeightedBlend = 15
    SwitchOverride = 16

    @staticmethod
    def to_display_name(value: MergeOperationType):
        return _merge_operation_display_lookup[value]

    @staticmethod
    def to_enum(value: str):
        return _merge_operation_to_enum_lookup[value]

    @staticmethod
    def to_string(value: MergeOperationType):
        return _merge_operation_to_string_lookup[value]

    @staticmethod
    def to_description(value: MergeOperationType):
        return _merge_operation_to_description_lookup[value]


_merge_operation_to_enum_lookup = {
    "none": MergeOperationType.NotSet,
    "add": MergeOperationType.Add,
    "average": MergeOperationType.Average,
    "center": MergeOperationType.Center,
    "min": MergeOperationType.Min,
    "max": MergeOperationType.Max,
    "scalefull": MergeOperationType.ScaleFull,
    "scalehalf": MergeOperationType.ScaleHalf,
    "multiply": MergeOperationType.Multiply,
    "trim": MergeOperationType.Trim,
    "trimcentered": MergeOperationType.TrimCentered,
    "scalefullc": MergeOperationType.ScaleFullCentered,
    "scalehalfc": MergeOperationType.ScaleHalfCentered,
    "maximum-deflection": MergeOperationType.MaximumDeflection,
    "closest-to-center": MergeOperationType.ClosestToCenter,
    "weighted-blend": MergeOperationType.WeightedBlend,
    "switch-override": MergeOperationType.SwitchOverride,
}

_merge_operation_to_string_lookup = {
    MergeOperationType.NotSet: "none",
    MergeOperationType.Add: "add",
    MergeOperationType.Average: "average",
    MergeOperationType.Center: "center",
    MergeOperationType.Min: "min",
    MergeOperationType.Max: "max",
    MergeOperationType.ScaleFull: "scalefull",
    MergeOperationType.ScaleHalf: "scalehalf",
    MergeOperationType.Multiply: "multiply",
    MergeOperationType.Trim: "trim",
    MergeOperationType.TrimCentered: "trimcentered",
    MergeOperationType.ScaleFullCentered: "scalefullc",
    MergeOperationType.ScaleHalfCentered: "scalehalfc",
    MergeOperationType.MaximumDeflection: "maximum-deflection",
    MergeOperationType.ClosestToCenter: "closest-to-center",
    MergeOperationType.WeightedBlend: "weighted-blend",
    MergeOperationType.SwitchOverride: "switch-override",
}


_merge_operation_display_lookup = {
    MergeOperationType.NotSet: "N/A",
    MergeOperationType.Add: "Add",
    MergeOperationType.Average: "Average",
    MergeOperationType.Center: "Center",
    MergeOperationType.Min: "Minimum",
    MergeOperationType.Max: "Maximum",
    MergeOperationType.ScaleFull: "Scale ",
    MergeOperationType.ScaleHalf: "Scale half",
    MergeOperationType.Multiply: "Multiply",
    MergeOperationType.Trim: "Trim",
    MergeOperationType.TrimCentered: "Trim (centered)",
    MergeOperationType.ScaleFullCentered: "Scale (centered)",
    MergeOperationType.ScaleHalfCentered: "Scale half (centered)",
    MergeOperationType.MaximumDeflection: "Maximum Deflection",
    MergeOperationType.ClosestToCenter: "Closest to Center",
    MergeOperationType.WeightedBlend: "Weighted Blend",
    MergeOperationType.SwitchOverride: "Switch Override",
}

_merge_operation_to_description_lookup = {
    MergeOperationType.NotSet: "Not set",
    MergeOperationType.Add: "Add A and B.",
    MergeOperationType.Average: "Give A and B equal weight by taking their average.",
    MergeOperationType.Center: "Subtract B from A and halve the result. Useful for opposing controls such as pedals.",
    MergeOperationType.Min: "Use the numerically lower value of A and B.",
    MergeOperationType.Max: "Use the numerically higher value of A and B.",
    MergeOperationType.ScaleFull: "Scale A by the signed value of B. Negative B reverses A.",
    MergeOperationType.ScaleHalf: "Scale A by B’s distance from center and reverse A when B is negative.",
    MergeOperationType.Multiply: "Multiply A by B.",
    MergeOperationType.Trim: "Use B’s full travel to offset A.",
    MergeOperationType.TrimCentered: "Use B as a centered trim control for A.",
    MergeOperationType.ScaleFullCentered: "Scale A from 0% to 100% as B moves from one end of its travel to the other.",
    MergeOperationType.ScaleHalfCentered: "Scale A by B’s distance from center. Either direction increases the scale.",
    MergeOperationType.MaximumDeflection: "Use the signed value farthest from zero. Equal distances select B.",
    MergeOperationType.ClosestToCenter: "Use the signed value nearest zero. Equal distances select B.",
    MergeOperationType.WeightedBlend: "Mix A and B using the selected percentage for B.",
    MergeOperationType.SwitchOverride: "Use B while the override input is active. Use A when it is inactive.",
}


class GridPopupWindow(QShowAtCursorDialog):
    def __init__(self, device_guid, input_type, vjoy_input_id, parent=None):
        super().__init__(self.__class__.__name__, parent=parent)

        self.device_guid = device_guid
        self.input_type = input_type
        self.vjoy_input_id = vjoy_input_id

        self.setWindowTitle("Mapping Details")
        self.setModal(True)
        # self.setMinimumHeight(200)
        # self.setMinimumWidth(400)

        usage_data = gremlin.joystick_handling.VirtualDeviceUsageState()
        action_map = usage_data.get_action_map(device_guid, input_type, vjoy_input_id)
        if not action_map:
            self.close()

        self.main_layout = QtWidgets.QVBoxLayout(self)

        source_widget = getHContainer(
            QtWidgets.QLabel(f"Vjoy {device_guid} Button {vjoy_input_id} mapped by:"),
            widget_only=True,
        )

        widgets = [source_widget]

        has_action = False
        for action in action_map:
            if action:
                if action.device_input_type == InputType.JoystickAxis:
                    name = f"Axis {action.device_input_id}"
                elif action.device_input_type in VJoyRemapWidget.input_type_buttons:
                    name = f"Button {action.device_input_id}"
                elif action.device_input_type == InputType.JoystickHat:
                    name = f"Hat {action.device_input_id}"

                widget = getHContainer([action.device_name, name], widget_only=True, left_margin=12)
                widgets.append(widget)
                has_action = True

        if has_action:
            # place actions in a vertical scroll box
            self.scroll_area = QtWidgets.QScrollArea()
            self.scroll_widget = QtWidgets.QWidget()
            self.scroll_layout = QtWidgets.QVBoxLayout()
            self.scroll_widget.setLayout(self.scroll_layout)
            self.scroll_widget.setSizePolicy(QtWidgets.QSizePolicy.Expanding, QtWidgets.QSizePolicy.Expanding)
            self.scroll_area.setVerticalScrollBarPolicy(QtCore.Qt.ScrollBarAsNeeded)
            self.scroll_area.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarAsNeeded)
            self.scroll_area.setWidgetResizable(True)
            self.scroll_area.setWidget(self.scroll_widget)

            widget = getVContainer(widgets, widget_only=True)

            self.scroll_layout.addWidget(widget)
            self.scroll_layout.setContentsMargins(6, 0, 6, 0)
            self.scroll_layout.addStretch()

            widget = self.scroll_widget
        else:
            widget = QtWidgets.QLabel("No usage data found.")

        self.main_layout.addWidget(widget)

        close_widget = QDataPushButton("Close", callback=self._handle_close)
        widget = getHContainer(close_widget, widget_only=True, left_stretch=True, auto_size=True)
        self.main_layout.addWidget(widget)

    def _handle_close(self, widget):
        self.close()


class PIDSettingsWidget(QRoundedGroupBox):
    """Edit the PID settings for a fixed value or a stepped axis."""

    def __init__(self, action_data, parent=None):
        super().__init__("PID settings", parent)
        self.setObjectName("pidSettings")
        self.action_data = action_data
        self._duration_setting = "pid_response_time"
        self._duration_widget = QDelayWidget(
            value=action_data.pid_response_time,
            min_value_seconds=_PID_MIN_DURATION,
            max_value_seconds=_PID_MAX_DURATION,
            is_seconds=True,
            display_in_seconds=True,
            shortcut_map={"auto": 0, **{f"{seconds}s": seconds for seconds in (1, 2, 3, 5, 10)}},
            label="Transition time (s):",
            callback=self._set_duration,
            validation_callback=self._valid_duration,
        )
        self._duration_widget.setShortcutVisible("auto", False)
        self.addWidget(getHContainer([self._duration_widget, "||"], widget_only=True))

        row = []
        self._gain_controls = {}
        for name, label, low, high, tooltip in _PID_GAIN_SETTINGS:
            setting = f"pid_{name}"
            control = QFloatLineEdit(
                min_range=low,
                max_range=high,
                value=getattr(action_data, setting),
                callback=lambda value, setting=setting, low=low, high=high: self._set_gain(setting, value, low, high),
                tooltip=tooltip,
            )
            self._gain_controls[setting] = control
            row.extend((f"{label}:", control))
        self.addWidget(getHContainer(row, widget_only=True))

        presets = (
            ("auto", gremlin.pid.PIDAxisTransition.DEFAULT_GAINS, "Restore the normal PID gains."),
            ("Slow start", (0.30, 2.40, 0.15), "Start gently and pick up speed through the middle."),
            ("Fast start", (7.00, 0.0, 0.0), "Cover most of the distance early, then ease into the target."),
            ("Smooth", (2.50, 0.0, 0.15), "Spread the motion across more of the transition."),
        )
        buttons = [QDataPushButton(label, data=gains, tooltip=tooltip, callback=self._apply_gain_preset) for label, gains, tooltip in presets]
        self.addWidget(getHContainer(["Gain presets:", *buttons, "||"], widget_only=True))

        self._step_settings, step_layout = getVContainer()
        self.addWidget(self._step_settings)
        self._create_step_settings(step_layout)

    def set_mode(self, *, fixed, incremental):
        self._duration_setting = "fixed_pid_duration" if fixed else "pid_response_time"
        self._duration_widget.setShortcutVisible("auto", fixed)
        self._duration_widget.setLabel("PID transition time (s, 0 = auto):" if fixed else "PID response time (s):")
        self._duration_widget.setToolTip(
            "Time to reach the fixed value. Use auto to settle as quickly as the configured gains allow."
            if fixed
            else "Time scale of the response. With the default gains, about 99% of the gap closes in this time."
        )
        self._duration_widget.setValue(getattr(self.action_data, self._duration_setting), emit=False)
        self._step_direction.setValue(self.action_data.target_step_direction, emit=False)
        self._step_settings.setVisible(incremental)

    def _valid_duration(self, seconds):
        return _PID_MIN_DURATION <= seconds <= _PID_MAX_DURATION or (seconds == 0 and self._duration_setting == "fixed_pid_duration")

    def _set_duration(self, value):
        setattr(self.action_data, self._duration_setting, value)

    def _set_gain(self, setting, value, low, high):
        if low <= value <= high:
            setattr(self.action_data, setting, value)
        else:
            self._gain_controls[setting].setValue(getattr(self.action_data, setting), emit=False)

    def _apply_gain_preset(self, button):
        for (setting, control), value in zip(self._gain_controls.items(), button.data, strict=True):
            setattr(self.action_data, setting, value)
            control.setValue(value, emit=False)

    def _create_step_settings(self, layout):
        self.pid_step_widget = QFloatLineEdit(
            min_range=0.001,
            max_range=2.0,
            value=self.action_data.pid_step,
            callback=lambda value: setattr(self.action_data, "pid_step", value),
            tooltip="Target change per press, in axis units (-1 to +1).",
        )
        layout.addWidget(getHContainer(["Setpoint change per press:", self.pid_step_widget], widget_only=True))
        self.pid_acceleration_widget = QDataCheckbox(
            "Accelerate setpoint steps with faster input",
            tooltip="Increase the setpoint step when inputs arrive more quickly.",
            value=self.action_data.pid_acceleration,
            callback=self._handle_pid_acceleration_mode_changed,
        )

        layout.addWidget(self.pid_acceleration_widget)

        widgets = []
        self.pid_acceleration_controls = {}
        settings = (
            (
                "pid_accel_multiplier",
                "Maximum step multiplier:",
                1.0,
                100.0,
                4.0,
                "Maximum accelerated step relative to the base step. Output remains within -1 to +1.",
            ),
            ("pid_accel_start_hz", "Acceleration starts (triggers/s):", 0.0, 100.0, 2.0, "At or below this trigger frequency, use the base step."),
            (
                "pid_accel_full_hz",
                "Full acceleration (triggers/s):",
                0.01,
                1000.0,
                12.0,
                "At or above this frequency, use the maximum step. Must exceed the start frequency.",
            ),
            ("pid_accel_curve", "Acceleration curve:", 0.1, 10.0, 2.0, "Higher values delay the increase toward the maximum step."),
            ("pid_accel_timeout", "Idle reset (s):", 0.05, 10.0, 0.75, "A pause this long resets acceleration. Direction changes also reset it."),
        )
        for name, title, low, high, default, tooltip in settings:
            control = QFloatLineEdit(
                min_range=low,
                max_range=high,
                value=getattr(self.action_data, name, default),
                callback=lambda value, name=name: self._pid_accel_setting_changed(name, value),
                tooltip=tooltip,
            )
            self.pid_acceleration_controls[name] = control
            control.setEnabled(self.pid_acceleration_widget.isChecked())
            self.pid_acceleration_widget.toggled.connect(control.setEnabled)
            widget = getHContainer([title, control], widget_only=True)
            widgets.append(widget)

        self.pid_acceleration_controls_container = getVContainer(widgets, widget_only=True, left_margin=8)
        layout.addWidget(self.pid_acceleration_controls_container)

        directions = [("Primary increases", 1, "Latched input decreases"), ("Primary decreases", -1, "Latched input increases")]
        self._step_direction = QDataRadioButtonGroup(
            directions,
            value=self.action_data.target_step_direction,
            callbackEx=self._handle_pid_direction_changed,
        )
        layout.addWidget(self._step_direction)

        self.pid_acceleration_controls_container.setVisible(self.action_data.pid_acceleration)

    def _handle_pid_acceleration_mode_changed(self, enabled):
        self.pid_acceleration_controls_container.setVisible(enabled)

    def _pid_accel_setting_changed(self, name, value):
        setattr(self.action_data, name, value)
        start = self.action_data.pid_accel_start_hz
        full = self.action_data.pid_accel_full_hz
        if full <= start:
            other = "pid_accel_full_hz" if name == "pid_accel_start_hz" else "pid_accel_start_hz"
            adjusted = start + 0.01 if other == "pid_accel_full_hz" else max(0.0, full - 0.01)
            setattr(self.action_data, other, adjusted)
            control = self.pid_acceleration_controls.get(other)
            if control is not None:
                control.setValue(adjusted, emit=False)

    def _handle_pid_direction_changed(self, widget, checked):
        if checked:
            self.action_data.target_step_direction = widget.data


class VJoyRemapWidget(gremlin.input_item.AbstractActionWidget):
    """Dialog which allows the selection of a vJoy output to use as
    as the remapping for the currently selected input.
    """

    locked = False

    # all button type inputs (hat is handled separately as is axis)
    input_type_buttons: ClassVar[list[InputType]] = [
        InputType.JoystickButton,
        InputType.Keyboard,
        InputType.KeyboardLatched,
        InputType.OpenSoundControl,
        InputType.Midi,
        InputType.ModeControl,
    ]

    def __init__(self, action_data, parent=None):
        """Creates a new VjoyRemapWidget.

        :param action_data profile data managed by this widget
        :param parent the parent of this widget
        """
        self._hook_requested = False
        self._loopback = None

        # delay load flags
        self._step_ui_loaded = False  # true if stepped UI is loaded
        self._grid_ui_loaded = False  # true if button grid UI is loaded
        self._merged_ui_loaded = False  # true if the merged UI is loaded
        self._hat_mapping_ui_loaded = False  # true if the hat mapping UI is loaded
        self._repeater_created = False
        self._use_radio = False  # use radio buttons or used buttons

        super().__init__(action_data, parent=parent)
        assert isinstance(action_data, VjoyRemap)

    def _create(self, action_data):
        self._update_merge_data()
        self.action_data: VjoyRemap = action_data

    def _create_ui(self):
        """Creates the UI components."""
        if not Shiboken.isValid(self):
            return
        config = gremlin.config.Configuration()
        self.verbose_inputs = config.verbose_mode_inputs
        self.verbose = config.verbose
        self.verbose_details = config.verbose_mode_inputs_extra
        self.last_merge_device_id = None  # id of the last populated merge axis target
        self._as = gremlin.event_handler.AxisState()
        self.container_height = 42
        self.merge_clear_widget = None
        self._repeater_merged_axis_widget = None  # holds the repeater for merged axis output
        self._repeater_merged_label_widget = None  # holds the label for merged axis output
        self._hooked_inputs = []  # holds the list of hooked merge data objects

        self.container_repeater_widget = None
        self.container_repeater_layout = None

        self._info_widget = None

        self._grid_widgets = {}  # holds button grid widgets keyed by button id 1..128

        self.cb_hat_list = []
        self.rb_hat_list = {}

        self.key_map = {}
        self.keys = []
        self._stepped_mode_map = {}  # stepped mode page map
        self._stepped_last_hash = None  # last hash value for steps

        if VJoyRemapWidget.locked:
            return

        self._ui_loaded = False

        # if not gremlin.shared_state.vjoy_enabled:
        #     self.main_layout.addWidget(QtWidgets.QLabel("VJOY is not available.  Ensure VJOY is installed and configured."))
        #     return

        self.button_group = None  # holds the button grid

        veh = gremlin.event_handler.VjoyRemapEventHandler()
        veh.grid_visible_changed.connect(self.refresh_grid)

        try:
            VJoyRemapWidget.locked = True

            self.valid_types = [
                InputType.JoystickAxis,
                InputType.JoystickButton,
                InputType.JoystickHat,
                InputType.Midi,
                InputType.OpenSoundControl,
            ]

            self._axis_tracking_enabled = False
            self.grid_visible_widget = None
            self.is_button_mode = False  # true if the action is mapping to a button
            self._grid_widgets = {}  # list of checkboxes in the button grid indexed by button id (1...max_button)
            self.slider_widget = None  # slider for stepped setup

            self.usage_state = gremlin.joystick_handling.VirtualDeviceUsageState()

            self.main_layout.setSpacing(0)

            self._merge_enabled = False  # disable merging by default

            # Create UI widgets for absolute / relative axis modes if the remap

            self.input_type = self.action_data.get_input_type()

            # init default widget tracking
            self.button_grid_widget = None
            self.button_grid_stack_widget = None  # container for the grid widget
            self.container_axis_widget = None

            # handler to update curve widget if displayed
            self.curve_update_handler = None

            self._is_axis = self.action_data.input_is_axis()

            # if the input is chained
            self.chained_input = self.action_data.input_item.is_action

            # create UI components
            self._repeater_value_widget = None
            self._repeater_axis_widget = None
            self._repeater_label_widget = None
            self._relative_pulse_widget = None

            steps = [
                self._create_override_input_type,
                self._create_selector,
                self._create_repeater,
                self._create_input_axis,
                self._create_range_widgets,
                self._create_sync_widget,
                self._create_button_modes,
                self._create_hat_mapping,
                self._create_output_range,
                self._create_merge_ui,
                self._create_step_ui,
                self._create_info,
                self._create_input_grid,
                self._update_axis_widget,
            ]

            verbose_perf = gremlin.config.Configuration().verbose_mode_perf
            if verbose_perf:
                syslog.info(f"VJOYREMAP: create UI: [{self.action_data.debug_name}]")
                for callback in steps:
                    gremlin.util.timeit(callback)
            else:
                for callback in steps:
                    callback()

            self.main_layout.setContentsMargins(0, 0, 0, 0)

            # listen to vjoy button map events to update the button grid
            el = gremlin.event_handler.EventListener()
            el.button_usage_changed.connect(self._handle_virtual_button_usage_changed)
            self._loopback = joystick_handling.active_loopback()
            if self._loopback is not None:
                self._loopback.definitions_changed.connect(self._refresh_loopback_outputs)

            # set the action type from the input type
            self.load_actions_from_input_type()
            self._update_pid_settings_ui()

            # hook repeater
            self._update_merge_data()

            # update the remote data
            self.remote_widget.refreshClients()

            self._update_ui()

        finally:
            VJoyRemapWidget.locked = False
            self._ui_loaded = True

    def _handle_virtual_button_usage_changed(self, device_type: DeviceType, virtual_id: int):
        """called when a virtual button assignment changes in the profile"""
        device = self.action_data.virtual_device
        if device is None:
            return
        if device_type != device.device_type:
            return  # not ours
        if virtual_id != device.virtual_id:
            return  # not ours
        gremlin.util.InvokeUiMethod(self._populate_grid)

    def _add_merge_data(self, device_guid, input_id):
        """adds a mapping to the tracking data"""
        device_id = gremlin.util.normalize_guid(device_guid)
        if device_id not in self._merge_device_input_map:
            self._merge_device_input_map[device_id] = []
        if input_id not in self._merge_device_input_map[device_id]:
            self._merge_device_input_map[device_id].append(input_id)

    def _update_merge_data(self):
        """build map of ID to axis ID for merge operations"""
        if not self._merged_ui_loaded:
            # nothing to update
            return
        self._merge_device_input_map = {}
        if self.action_data.get_input_type() == InputType.JoystickAxis:
            for data in self.action_data._merge_data:
                self._add_merge_data(data.device_guid, data.input_id)

            self._add_merge_data(
                self.action_data.hardware_device_guid,
                self.action_data.hardware_input_id,
            )

            verbose = gremlin.config.Configuration().verbose_mode_outputs
            if verbose:
                syslog.info("Merge data update: ")
                for device_guid, input_id in self._merge_device_input_map.items():
                    device: dinput.DeviceSummary = gremlin.joystick_handling.getDevice(device_guid)
                    syslog.info(f"\t{device.name} [{device.device_id}] -> axis {input_id} ({device.get_axis_name(input_id)})")

        self._hook_merged_input()  # hook any missing merged inputs

    def getCurveData(self, event, value):
        """returns active curve data that applies to the container through included response curve actions"""
        curves = []

        actions = self.action_data.get_sibblings()
        for action in actions:
            if hasattr(action, "getCurveData"):
                curve_data = action.getCurveData()
                if curve_data:
                    curves.append(curve_data)

        # add self
        if self.action_data.curve_data is not None:
            curves.append(self.action_data.curve_data)

        return curves

    def _get_selector_input_type(self):
        """gets a modified input type based on the current mode"""
        input_type = self.action_data.get_input_type()

        if input_type in VJoyRemapWidget.input_type_buttons and self.action_data.action_mode in (
            VjoyAction.VJoySetAxis,
            VjoyAction.VJoyBumpAxis,
            VjoyAction.VJoyInvertAxis,
            VjoyAction.VJoyRangeAxis,
            VjoyAction.VJoySetAxisStepped,
        ):
            return InputType.JoystickAxis
        return input_type

    def _update_range_text(self):
        v1 = self.action_data.button_range_min
        v2 = self.action_data.button_range_max
        self._range_text = f"[{v1:0.3f},{v2:0.3f}]"

    def _create_repeater(self):
        """creates an input repeater"""
        input_type = self.action_data.get_input_type()
        if input_type == InputType.JoystickAxis:
            self._repeater_axis_widget = QAxisRepeaterProgressbar()
            self._repeater_value_widget = QtWidgets.QLabel()
            self._hook_input(self.action_data.hardware_device_guid, self.action_data.hardware_input_id)

            # get the current value
            if self.action_data.action_mode == VjoyAction.VJoyMergeAxis:
                value = self.action_data.get_merged_axis_value()
            else:
                value = self.action_data.get_filtered_axis_value()

            if value is not None:
                self._repeater_axis_widget.setValue(value)
                self._repeater_value_widget.setText(f"{value:0.4f}")

            widgets = ["Output:", self._repeater_axis_widget, self._repeater_value_widget]

            # wrap horizontal setup in vertical containers for independent height
            self.container_repeater_widget, self.container_repeater_layout = getHContainer(widgets, use_vcontainers=True, left_margin=12)
            self.main_layout.addWidget(self.container_repeater_widget)

        self._repeater_created = True

    def _get_repeater_value(self, event: gremlin.event_handler.Event):
        """called by the merge repeater to update values when the input changes"""
        return self._update_repeater(event.value, event=event)

    def _update_repeater(self, value=None, event=None):
        """updates the input repeater section and the merge repeater if needed"""

        if not self._ui_loaded:
            return
        if not Shiboken.isValid(self):
            return
        if not self._repeater_axis_widget:
            # not an axis
            return

        # syslog.info(f"update vjoy remap repeater: {value:0.3f}")

        range_widget_visible = False
        axis_widget_visible = False
        values = None
        if self.action_data.input_is_axis():
            if value is None:
                raw_value = self.action_data.get_raw_axis_value()
                value = raw_value

            # get curves applied to the current container
            curves = self.action_data.getCurves()
            if self.action_data.curve_data:
                curves.append(self.action_data.curve_data)  # current applied curve

            if value is None:
                return  # nothing to update
            match self.action_data.action_mode:
                case VjoyAction.VJoyAxisToButton:
                    if not Shiboken.isValid(self._repeater_range_widget):
                        return
                    range_widget_visible = True
                    v1 = self.action_data.button_range_min
                    v2 = self.action_data.button_range_max
                    in_range = gremlin.util.valueInRange(value, v1, v2)
                    if in_range:
                        self._repeater_range_widget.setText(f"In range ({value:0.3f} in {self._range_text})")
                        self._repeater_range_widget.setIcon(Icons.validIcon())
                        # self._repeater_button_widget.setValue(True)
                    else:
                        self._repeater_range_widget.setText(f"Out of range ({value:0.3f} not in {self._range_text})")
                        self._repeater_range_widget.setIcon(Icons.invalidIcon())
                        # self._repeater_button_widget.setValue(False)
                case VjoyAction.VJoyAxis:
                    # plain axis output
                    # if not Shiboken.isValid(self._repeater_axis_widget):
                    #     return

                    values = self.action_data.get_filtered_axis_value(value, curves=curves, channels=True)
                    # syslog.info(f"got data: {data}")
                    if values is not None:
                        axis_widget_visible = True
                        self._repeater_axis_widget.setValue(values)
                        if self._repeater_value_widget:
                            self._repeater_value_widget.setText(f"{values.actual:+0.4f}")
                    else:
                        syslog.error(f"VJOY: repeater: got invalid value for axis - received value {value}")
                case VjoyAction.VJoyMergeAxis:
                    # axis merging
                    # if not Shiboken.isValid(self._repeater_axis_widget):
                    #     return
                    # Compute the final output from every axis, using the changed input's event value.
                    values = self.action_data.get_merged_axis_value(event, curves=curves, channels=True)
                    if values is not None:
                        axis_widget_visible = True
                        self._repeater_axis_widget.setValue(values)
                        if self._repeater_value_widget:
                            self._repeater_value_widget.setText(f"{values.actual:+0.4f}")
                        self._repeater_axis_widget.setValue(values.actual)

                    else:
                        syslog.error(f"VJOY: repeater: got invalid value for axis - received value {value}")

        self._repeater_range_widget.setVisible(range_widget_visible)
        if self._repeater_axis_widget.isVisible() != axis_widget_visible:
            self._repeater_axis_widget.setVisible(axis_widget_visible)

        # grow based on channel count
        count = self._repeater_axis_widget.channels
        ch = self._repeater_axis_widget.channelHeight

        h = max(
            getLayoutWidgetHeight(self.container_repeater_layout, 32),
            32 + ch * (count - 1),
        )
        self.container_repeater_widget.setMaximumHeight(h)
        self.container_repeater_widget.setMinimumHeight(h)

        return values

    def _create_range_widgets(self):

        self.button_range_min_widget = QFloatLineEdit()
        self.button_range_min_widget.setValue(self.action_data.button_range_min)
        self.button_range_min_widget.valueChanged.connect(self._button_range_min_changed_cb)

        self.button_range_max_widget = QFloatLineEdit()
        self.button_range_max_widget.setValue(self.action_data.button_range_max)
        self.button_range_max_widget.valueChanged.connect(self._button_range_max_changed_cb)

        self.button_grab_min_widget = Buttons.getGrabWidget(tooltip="Grab minimum value", callback=self._grab_min)
        self.button_grab_max_widget = Buttons.getGrabWidget(tooltip="Grab maximum value", callback=self._grab_max)

        self._update_range_text()
        self._repeater_range_widget = QIconLabel()

        # quick buttons
        quick_list = [
            ("Reset", "reset", "Reset -1.0 1.0"),
            ("Half", "half", "Half range -0.5 +0.5"),
            ("L-Half", "lhalf", "Lower half -1.0 0.0"),
            ("U-Half", "uhalf", "Upper Half 0.0 +1.0"),
            ("Bot", "bot", "Bottom range -1.0 -0.75"),
            ("Top", "top", "Top range +0.75 +1.00"),
        ]

        widgets = [
            QtWidgets.QLabel("Axis to Button Range Min:"),
            self.button_range_min_widget,
            self.button_grab_min_widget,
            QtWidgets.QLabel("Range Max:"),
            self.button_range_max_widget,
            self.button_grab_max_widget,
        ]

        for label, data, tooltip in quick_list:
            widget = QDataPushButton(
                label,
                data=data,
                tooltip=tooltip,
                callback=self._handle_button_range_quick_set,
            )
            widgets.append(widget)

        widgets.append(self._repeater_range_widget)

        self.container_axis_to_button_range_widget, _ = getHContainer(widgets, min_height=self.container_height)
        self.container_axis_to_button_range_widget.setToolTip("Button to axis range parameters. The button will be output if the input axis in this range.")
        self.main_layout.addWidget(self.container_axis_to_button_range_widget)

    @QtCore.Slot()
    def _handle_button_range_quick_set(self, widget):
        """handle quick set range buttons"""
        data = widget.data
        match data:
            case "reset":
                v1 = -1.0
                v2 = 1.0
            case "half":
                v1 = -0.5
                v2 = 0.5
            case "lhalf":
                v1 = -1.0
                v2 = 0.0
            case "uhalf":
                v1 = 0.0
                v2 = 1.0
            case "bot":
                v1 = -1.0
                v2 = -0.75
            case "top":
                v1 = 0.75
                v2 = 1.0
            case _:
                return
        self.button_range_min_widget.setValue(v1)
        self.button_range_max_widget.setValue(v2)

    @QtCore.Slot()
    def _grab_min(self):
        """grabs min range value"""
        value = self.get_axis_value()
        self.button_range_min_widget.setValue(value)

    @QtCore.Slot()
    def _grab_max(self):
        """grabs max range value"""
        value = self.get_axis_value()
        self.button_range_max_widget.setValue(value)

    def _create_hat_mapping(self):
        """delay load the hat mapping widgets"""
        self.container_hat_mapping_stack_widget = QtWidgets.QStackedWidget()
        self.main_layout.addWidget(self.container_hat_mapping_stack_widget)

    def ensureHatMappingLoaded(self):
        """ensures the hat mapping UI is loaded"""
        if not self._hat_mapping_ui_loaded:
            self._create_hat_mapping_ui()

    def _create_hat_mapping_ui(self):
        """creates the 8 way hat inputs based on the hat input value"""

        # self.rb_hat_pulse_list = []

        self.hat_pulse_widget = QDataPushButton("All Pulse", tooltip="Sets all mappings to pulse mode", callback=self._set_all_pulse)
        self.hat_hold_widget = QDataPushButton("All Hold", tooltip="Sets all mappings to hold mode", callback=self._set_all_hold)
        self.hat_press_widget = QDataPushButton("All Press", tooltip="Sets all mappings to press mode", callback=self._set_all_press)
        self.hat_release_widget = QDataPushButton("All Release", tooltip="Sets all mappings to release mode", callback=self._set_all_release)
        self.hat_noop_widget = QDataPushButton("All NoOp", tooltip="Sets all mappings to NoOp (do nothing) mode", callback=self._set_all_noop)
        self.hat_unmap_widget = QDataPushButton("Clear Buttons", tooltip="Clears all mappings", callback=self._clear_map)
        self.hat_map_widget = QDataPushButton(
            "Map Buttons", tooltip="Maps all positions sequentially using the first button as the reference if set.", callback=self._auto_map
        )

        widgets = [
            self.hat_hold_widget,
            self.hat_pulse_widget,
            self.hat_press_widget,
            self.hat_release_widget,
            self.hat_noop_widget,
            self.hat_unmap_widget,
            self.hat_map_widget,
        ]

        self.container_hat_options_widget = getHContainer(widgets, widget_only=True)

        positions = self.action_data.hat_positions

        # create the table for each hat position
        hat_grid_widget = QtWidgets.QWidget()
        hat_grid_layout = QtWidgets.QGridLayout(hat_grid_widget)

        self._hat_jump_buttons = {}
        for row, position in enumerate(positions):  # 9 positions - 8 cardinal and center push
            cb = QDataComboBox()
            cb.data = position
            name = vjoy.vjoy.Hat.direction_to_name[position]
            icon = vjoy.vjoy.Hat.direction_to_icon[position]
            lbl = QIconLabel(
                icon_path=icon,
                text=f"{name}:",
                use_wrap=False,
                icon_color=QtGui.QColor(Color().activeColor()),
                icon_size=32,
                use_qta=True,
            )

            lbl.setIcon(icon)
            hat_grid_layout.addWidget(lbl, row, 0)
            hat_grid_layout.addWidget(cb, row, 1)
            self.cb_hat_list.append(cb)
            cb.currentIndexChanged.connect(self._hat_mapping_changed)

            rb_hold = QDataRadioButton("Hold", tooltip="Output will match the current state of the input.", callbackEx=self._hat_hold_changed, data=position)
            rb_pulse = QDataRadioButton(
                "Pulse",
                tooltip="Output will pulse on (pressed), wait a delay, and turn off (released) when triggered.",
                callbackEx=self._hat_pulse_changed,
                data=position,
            )
            rb_press = QDataRadioButton(
                "Press", tooltip="Output will be turned on (pressed) when triggered.", callbackEx=self._hat_press_changed, data=position
            )
            rb_release = QDataRadioButton(
                "Release", tooltip="Output will be turned off (released) when triggered.", callbackEx=self._hat_release_changed, data=position
            )
            rb_noop = QDataRadioButton("NoOp", tooltip="No output.", callbackEx=self._hat_noop_changed, data=position)

            mode_container_widget = getHContainer([rb_hold, rb_pulse, rb_press, rb_release, rb_noop], widget_only=True)

            hat_grid_layout.addWidget(mode_container_widget, row, 2)
            jump_button = QDataPushButton(
                "Go to Output",
                clicked=lambda _checked=False, selector=cb: self._jump_to_output(InputType.JoystickButton, selector.currentData()),
                enabled=False,
                tooltip="For supported outputs, open the selected output on its device tab",
            )
            hat_grid_layout.addWidget(jump_button, row, 3)
            self._hat_jump_buttons[position] = jump_button

            # must match enum sequence
            self.rb_hat_list[position] = [
                rb_hold,
                rb_pulse,
                rb_press,
                rb_release,
                rb_noop,
            ]

        widget = getVContainer([self.container_hat_options_widget, hat_grid_widget], widget_only=True)

        hat_grid_layout.addWidget(QtWidgets.QLabel(), 0, 4)
        hat_grid_layout.setColumnStretch(4, 3)
        self._update_hat_mapping()

        self.container_hat_widget = widget
        self.container_hat_mapping_stack_widget.addWidget(widget)

        self._hat_mapping_ui_loaded = True  # indicate loaded

    def _cleanup_ui(self):
        """called when widget is destroyed"""
        self._unhook_merged_input()
        if self._loopback is not None:
            self._loopback.definitions_changed.disconnect(self._refresh_loopback_outputs)
            self._loopback = None
        el = gremlin.event_handler.EventListener()
        el.button_usage_changed.disconnect(self._handle_virtual_button_usage_changed)
        failover_widget = getattr(self, "failover_widget", None)
        if failover_widget is not None:
            failover_widget._cleanup_ui()
        gremlin.util.clear_widget_references(self)
        super()._cleanup_ui()

    @QtCore.Slot(bool)
    def _hat_sticky_changed(self, checked: bool):
        self.action_data.hat_sticky = checked

    @QtCore.Slot(bool)
    def _pulse_repeat_mode_changed(self, checked: bool):
        self.action_data.pulse_repeat = checked
        self._update_ui()

    def _set_all_mode(self, mode: ButtonOutputMode):
        positions = self.action_data.hat_positions
        for position in positions:
            self.action_data.hat_mode_map[position] = mode
        self._update_hat_mapping()

    @QtCore.Slot()
    def _set_all_hold(self):
        """sets all mappings to hold mode"""
        self._set_all_mode(ButtonOutputMode.Hold)

    @QtCore.Slot()
    def _set_all_pulse(self):
        """sets all mappings to pulse mode"""
        self._set_all_mode(ButtonOutputMode.Pulse)

    @QtCore.Slot()
    def _set_all_press(self):
        """sets all mappings to pulse mode"""
        self._set_all_mode(ButtonOutputMode.Press)

    @QtCore.Slot()
    def _set_all_release(self):
        """sets all mappings to pulse mode"""
        self._set_all_mode(ButtonOutputMode.Release)

    @QtCore.Slot()
    def _set_all_noop(self):
        """sets all mappings to pulse mode"""
        self._set_all_mode(ButtonOutputMode.NoOp)

    @QtCore.Slot()
    def _clear_map(self):
        """sets all mappings to pulse mode"""
        result = ConfirmBox(prompt="Clear all hat button mappings?")
        if result:
            positions = self.action_data.hat_positions
            for position in positions:
                self.action_data.hat_map[position] = 0
            self._update_hat_mapping()

    @QtCore.Slot()
    def _auto_map(self):
        """sets all mappings to pulse mode"""
        result = ConfirmBox(prompt="Remap all hat button mappings?")
        if result:
            positions = self.action_data.hat_positions
            device = self.action_data.virtual_device
            button_ids = list(device.get_button_input_ids()) if device else []
            if not button_ids:
                return
            first_id = self.action_data.hat_map[positions[0]]
            start = button_ids.index(first_id) if first_id in button_ids else 0
            for index, position in enumerate(positions):
                self.action_data.hat_map[position] = button_ids[(start + index) % len(button_ids)]
            self._update_hat_mapping()

    @QtCore.Slot()
    def _hat_mapping_changed(self):
        """updates a hat button mapping selection"""
        cb = self.sender()
        position = cb.data
        button_id = cb.currentData()
        self.action_data.hat_map[position] = button_id
        self._hat_jump_buttons[position].setEnabled(self._can_jump_to_output(InputType.JoystickButton, button_id))

    def _hat_mode_changed(self, widget, mode: ButtonOutputMode):
        if widget.isChecked():
            position = widget.data
            self.action_data.hat_mode_map[position] = mode

    def _hat_hold_changed(self, widget, checked: bool):
        """Updates a hat button mapping selection."""
        self._hat_mode_changed(widget, ButtonOutputMode.Hold)

    def _hat_pulse_changed(self, widget, checked: bool):
        """Updates a hat button mapping selection."""
        self._hat_mode_changed(widget, ButtonOutputMode.Pulse)

    def _hat_press_changed(self, widget, checked: bool):
        """Updates a hat button mapping selection."""
        self._hat_mode_changed(widget, ButtonOutputMode.Press)

    def _hat_release_changed(self, widget, checked: bool):
        """Updates a hat button mapping selection."""
        self._hat_mode_changed(widget, ButtonOutputMode.Release)

    def _hat_noop_changed(self, widget, checked: bool):
        """Updates a hat button mapping selection."""
        self._hat_mode_changed(widget, ButtonOutputMode.NoOp)

    def _update_hat_mapping(self):
        """updates the hat button options for hat to button mapping"""

        if not self.cb_hat_list:
            return
        vjoy_id = self.action_data.virtual_id
        dev: dinput.DeviceSummary = self.action_data.virtual_device
        if not dev:
            dev = gremlin.joystick_handling.getDeviceFromVjoyId(vjoy_id)
        if not dev:
            syslog.warning(f"VJOY: hat mapping: target vjoy [{vjoy_id}] not found.")
            for button in self._hat_jump_buttons.values():
                button.setEnabled(False)
            return
        button_ids = dev.get_button_input_ids()
        positions = self.action_data.hat_positions
        for index, position in enumerate(positions):  # 9 positions - 8 cardinal and center push
            cb = self.cb_hat_list[index]
            with QtCore.QSignalBlocker(cb):
                cb.clear()
                cb.addItem("Not mapped", 0)
                for button_id in button_ids:
                    cb.addItem(dev.get_button_name(button_id), button_id)

            mode = self.action_data.hat_mode_map[position]
            rb = self.rb_hat_list[position][int(mode)]
            with QtCore.QSignalBlocker(rb):
                rb.setChecked(True)

        self._load_hat_mapping()

    def _load_hat_mapping(self):
        """loads the hat data into the UI"""
        positions = self.action_data.hat_positions
        for index, position in enumerate(positions):  # 9 positions - 8 cardinal and center push
            button_id = self.action_data.hat_map[position]  # 0 means disabled
            cb = self.cb_hat_list[index]
            button_index = cb.findData(button_id)
            with QtCore.QSignalBlocker(cb):
                cb.setCurrentIndex(max(0, button_index))
            self._hat_jump_buttons[position].setEnabled(self._can_jump_to_output(InputType.JoystickButton, cb.currentData()))

    def _create_sync_widget(self):
        """creates the sync widget"""
        input_type = self.action_data.get_input_type()
        default_value = self.action_data.axis_start_value if input_type == InputType.JoystickAxis else self.action_data.button_start_value

        modes = [SyncMode.Default, SyncMode.Input]

        self._sync_widget = QSyncModeWidget(
            mode=self.action_data.sync_mode,
            callback=self._sync_on_start_changed,
            input_type=input_type,
            default_value=default_value,
            sync_modes=modes,
        )
        self._sync_widget.valueChanged.connect(self._default_value_changed)
        widgets = [self._sync_widget]
        self.sync_on_start_widget = getHContainer(widgets, widget_only=True)
        self.sync_on_start_widget.setContentsMargins(12, 8, 0, 8)
        self.main_layout.addWidget(self.sync_on_start_widget)

    def _default_value_changed(self, value):
        if value is None or isinstance(value, bool):
            # update button value
            self.action_data.button_start_value = value
        else:
            # update axis value
            self.action_data.axis_start_value = value

    def _create_input_axis(self):
        """creates the axis input widget"""

        self.absolute_checkbox = QtWidgets.QRadioButton("Absolute")
        self.absolute_checkbox.setChecked(self.action_data.axis_mode == "absolute")
        self.relative_checkbox = QtWidgets.QRadioButton("Relative")
        self.relative_checkbox.setChecked(self.action_data.axis_mode == "relative")

        self.reverse_checkbox = QtWidgets.QCheckBox("Reverse Axis")
        self.reverse_checkbox.setToolTip("When enabled, inverts the input")
        self.reverse_checkbox.setChecked(self.action_data.reverse)
        self.reverse_checkbox.clicked.connect(self._axis_reverse_changed)

        self.b_min_value = QtWidgets.QPushButton("-1")
        w = 32
        self.set_width(self.b_min_value, w)
        self.b_center_value = QtWidgets.QPushButton("0")

        self.set_width(self.b_center_value, w)
        self.b_max_value = QtWidgets.QPushButton("+1")
        self.set_width(self.b_max_value, w)

        self._relative_value_widget = QFloatLineEdit(min_range=0, max_range=1)
        self._relative_value_widget.setToolTip(
            "Relative value to add or remove from the axis.  This value is scaled with the deviation of the input if the input is an axis."
        )
        self._relative_value_widget.setValue(self.action_data.relative_value)
        self._relative_value_widget.valueChanged.connect(self._relative_value_changed)

        self._use_relative_value_widget = QtWidgets.QCheckBox("Use relative value:")
        self._use_relative_value_widget.setChecked(self.action_data.use_relative_value)
        self._use_relative_value_widget.clicked.connect(self._use_relative_value_changed)

        self._relative_pulse_widget = QDelayWidget(min_value_seconds=0.001)
        self._relative_pulse_widget.setToolTip("Pulse Delay in milliseconds while the input is deviated or pressed")
        self._relative_pulse_widget.setValue(self.action_data.relative_pulse_delay)
        self._relative_pulse_widget.valueChanged.connect(self._relative_pulse_value_changed)

        self.relative_scaling_widget = QFloatLineEdit()
        self.relative_scaling_widget.setMinimum(0)
        self.relative_scaling_widget.setMaximum(1000.0)
        self.relative_scaling_widget.setDecimals(3)

        self.container_reverse_widget = getHContainer(
            self.reverse_checkbox,
            min_height=self.container_height,
            widget_only=True,
            left_margin=12,
        )
        self.main_layout.addWidget(self.container_reverse_widget)

        widgets = [
            self.absolute_checkbox,
            self.relative_checkbox,
            self._use_relative_value_widget,
        ]
        self.container_output_mode_widget = getHContainer(
            widgets,
            "Output mode:",
            min_height=self.container_height,
            widget_only=True,
            left_margin=12,
        )
        self.main_layout.addWidget(self.container_output_mode_widget)

        # relative mode options
        widgets = [
            "Min:",
            self.b_min_value,
            "Center:",
            self.b_center_value,
            "Max:",
            self.b_max_value,
            "Relative scale:",
            self.relative_scaling_widget,
        ]

        self.container_relative_widget = getHContainer(
            widgets,
            "Relative mode options:",
            min_height=self.container_height,
            widget_only=True,
            left_margin=12,
        )

        widgets = [
            "Relative Value:",
            self._relative_value_widget,
            self._relative_pulse_widget,
        ]

        self.container_target_widget = getHContainer(widgets, min_height=self.container_height, widget_only=True, left_margin=12)

        self.main_layout.addWidget(self.container_relative_widget)
        self.main_layout.addWidget(self.container_target_widget)

        self.absolute_checkbox.clicked.connect(self._axis_mode_changed)
        self.relative_checkbox.clicked.connect(self._axis_mode_changed)
        self.relative_scaling_widget.valueChanged.connect(self._axis_scaling_changed)

        self.b_min_value.clicked.connect(self._b_min_start_value_clicked)
        self.b_center_value.clicked.connect(self._b_center_start_value_clicked)
        self.b_max_value.clicked.connect(self._b_max_start_value_clicked)

        # hook the inputs and profile
        self._enable_axis_tracking()

    @QtCore.Slot(float)
    def _relative_value_changed(self, value):
        self.action_data.relative_value = value

    @QtCore.Slot(bool)
    def _use_relative_value_changed(self, checked: bool):
        self.action_data.use_relative_value = checked
        self._update_ui()

    @QtCore.Slot(int)
    def _relative_pulse_value_changed(self, value):
        """called when the pulse value changes"""
        if value >= 0:
            self.action_data.relative_pulse_delay = max(1, value)

    def _create_output_range(self):
        """creates the output range widget"""

        self._output_curve_controls = []
        active_color = Color().activeColor()
        normal_color = Color().normalColor()
        self.curve_icon_inactive = util.load_icon("mdi.chart-bell-curve", qta_color=normal_color)
        self.curve_icon_active = util.load_icon("mdi.chart-bell-curve", qta_color=active_color)
        curve_controls = self._create_output_curve_controls()

        self.output_range_min_widget = QFloatLineEdit()
        self.output_range_min_widget.setValue(self.action_data.output_range_min)
        self.output_range_min_widget.valueChanged.connect(self._output_range_min_changed_cb)

        self.output_range_max_widget = QFloatLineEdit()
        self.output_range_max_widget.setValue(self.action_data.output_range_max)

        self.output_range_max_widget.valueChanged.connect(self._output_range_max_changed_cb)

        reset_widget = QtWidgets.QPushButton("Reset")
        reset_widget.setToolTip("Resets the output range to default")
        reset_widget.clicked.connect(self._reset_output_range)

        self.container_output_curve_widget = getHContainer(
            curve_controls,
            "Output Curve Options",
            min_height=self.container_height,
            widget_only=True,
            left_margin=12,
        )
        self.main_layout.addWidget(self.container_output_curve_widget)

        widgets = [
            QtWidgets.QLabel("Range Min:"),
            self.output_range_min_widget,
            QtWidgets.QLabel("Range Max:"),
            self.output_range_max_widget,
            reset_widget,
        ]

        self.container_output_range_widget, self.container_output_range_layout = getHContainer(widgets, "Output Scale:", min_height=self.container_height)
        self.container_output_range_widget.setToolTip(
            "Allows you to set limits to the output range of an axis to constrain the output to a particular reduced range from normal."
        )

        self.main_layout.addWidget(self.container_output_range_widget)

    def event(self, event):
        if event.type() == QtCore.QEvent.Show:
            if self._hook_requested:
                self._do_hook()
        elif event.type() == QtCore.QEvent.Hide:
            self.unhook()
        return super().event(event)

    def _enable_axis_tracking(self):
        self._hook_requested = True
        self._do_hook()

    def _do_hook(self):
        if self._hook_requested and not self._axis_tracking_enabled:
            self._axis_tracking_enabled = True
            el = gremlin.event_handler.EventListener()
            el.profile_start.connect(self._profile_start)
            el.profile_stop.connect(self._profile_stop)

    def unhook(self):
        if self._hook_requested:
            self._disable_axis_tracking()

    def _disable_axis_tracking(self):
        """disables tracking"""
        if self._axis_tracking_enabled:
            self._axis_tracking_enabled = False

    def _create_merge_ui(self):
        """creates the axis merging UI components"""
        self.container_merge_stack_widget = QtWidgets.QStackedWidget()
        self.main_layout.addWidget(self.container_merge_stack_widget)
        self.radial_widget = None

    def _create_radial_widget(self):
        from gremlin.ui.momentary_input import MomentaryBindingWidget

        radial = self.action_data.radial_hat
        self.radial_widget = MergeWidget(
            radial.secondary, "Secondary axis (Y)", filter_input=self._filter_input,
            action_data=self.action_data, selector_only=True,
        )
        self.main_layout.addWidget(self.radial_widget)
        layout = self.radial_widget.main_layout
        ways = QtWidgets.QComboBox()
        for count in (4, 8):
            ways.addItem(f"{count}-way", count)
        ways.setCurrentIndex(ways.findData(radial.ways))
        ways.currentIndexChanged.connect(lambda index: setattr(radial, "ways", ways.itemData(index)))

        inner, outer = QtWidgets.QDoubleSpinBox(), QtWidgets.QDoubleSpinBox()
        for box, value in ((inner, radial.inner), (outer, radial.outer)):
            box.setRange(0, 100)
            box.setSuffix("%")
            box.setValue(value * 100)

        def update_radius():
            inner.setMaximum(outer.value())
            outer.setMinimum(inner.value())
            radial.inner, radial.outer = inner.value() / 100, outer.value() / 100

        update_radius()
        inner.valueChanged.connect(update_radius)
        outer.valueChanged.connect(update_radius)
        layout.addWidget(getHContainer(["Directions", ways, "Inner radius", inner, "Outer radius", outer], widget_only=True))
        modifier = MomentaryBindingWidget(radial.modifier)
        modifier.bindingChanged.connect(lambda binding: setattr(radial, "modifier", binding))
        layout.addWidget(getHContainer(["Hold to enable (optional)", modifier], widget_only=True))

    def ensureMergeMappingLoaded(self):
        if not self._merged_ui_loaded:
            self._merged_ui_loaded = True
            self._create_merge_mapping_ui()

    def _create_merge_mapping_ui(self):
        """populates the merge mapping UI"""
        self.container_merge_widget, self.container_merge_layout = getVContainer(label="Merge Information")
        self._update_merge_widgets()
        self.container_merge_stack_widget.addWidget(self.container_merge_widget)
        self.container_merge_layout.addWidget(
            getHContainer(["Computed Merged Output:", self._repeater_merged_axis_widget, self._repeater_merged_label_widget], widget_only=True)
        )

    def _update_merge_widgets(self):
        """populates the list of merge axes"""
        gremlin.util.assert_ui_thread()
        if not self._merged_ui_loaded:
            # nothing to update
            return
        count = 1
        gremlin.util.clear_layout(self.container_merge_layout)
        invert_merged_output_widget = QDataCheckbox(
            "Invert Merged Output",
            value=self.action_data.invert_merged_output,
            callback=self._handle_invert_merged_output_changed,
            tooltip="Invert merged output result",
        )

        self.action_data.ensureMergeData()  # ensure the merged data includes at least one entry

        self.container_merge_layout.addWidget(invert_merged_output_widget)

        for data in self.action_data.merge_data:
            widget = MergeWidget(
                data,
                f"Merge Axis {count}:",
                filter_input=self._filter_input,
                action_data=self.action_data,
            )
            widget.delete_requested.connect(self._delete_merge_widget)
            widget.changed.connect(self._changed_merge_widget)
            data.callback = widget.setValue  # callback for axis input dynamic updates
            count += 1
            self.container_merge_layout.addWidget(widget)

        merge_add_widget = Buttons.getAddWidget(callback=self._add_merge_axis)
        self.merge_clear_widget = Buttons.getClearWidget(callback=self._clear_merge_axis)
        widgets = [merge_add_widget, self.merge_clear_widget]
        widget = getHContainer(widgets, widget_only=True)
        self.container_merge_layout.addWidget(widget)

        self._merged_ui_loaded = True

        self.action_data.queueAxisEvent()  # fire a joystick update to update the ui

    def _hook_merged_input(self):
        """hooks merged data inputs"""
        overrides = {
            binding for data in self.action_data.merge_data
            if (binding := data.override_input) and binding[1] == InputType.JoystickButton
        }
        jep = gremlin.event_handler.JoystickEventProcessor()
        for binding in tuple(self._hooked_inputs):
            device_guid, input_type, input_id = binding
            if input_type == InputType.JoystickButton and binding not in overrides:
                jep.unregisterListenerUICallback(
                    device_guid=device_guid, input_type=input_type, input_id=input_id, callback=self._handle_axis_input_event
                )
                self._hooked_inputs.remove(binding)
        for data in self.action_data.merge_data:
            if data.device_guid is None:
                continue
            self._hook_input(data.device_guid, data.input_id)
        for device_guid, input_type, input_id in overrides:
            self._hook_input(device_guid, input_id, input_type)

    def _hook_input(self, device_guid, input_id, input_type=InputType.JoystickAxis):
        jep = gremlin.event_handler.JoystickEventProcessor()
        data_key = (device_guid, input_type, input_id)
        if data_key not in self._hooked_inputs:
            self._hooked_inputs.append(data_key)
            jep.registerListenerUICallback(
                device_guid=device_guid,
                input_type=input_type,
                input_id=input_id,
                callback=self._handle_axis_input_event,  # this is called on the UI thread
            )

    def _unhook_merged_input(self):
        """unhooks merged data inputs"""

        jep = gremlin.event_handler.JoystickEventProcessor()
        for device_guid, input_type, input_id in self._hooked_inputs:
            jep.unregisterListenerUICallback(
                device_guid=device_guid, input_type=input_type, input_id=input_id, callback=self._handle_axis_input_event
            )
        self._hooked_inputs.clear()

    def _handle_axis_input_event(self, event):
        """Refresh the preview when a merged input changes."""
        if event.event_type == InputType.JoystickButton:
            self._joystick_event_handler(event)
            return
        if self._repeater_axis_widget is not None and Shiboken.isValid(self._repeater_axis_widget) and Shiboken.isValid(self._repeater_value_widget):
            if self.action_data.action_mode == VjoyAction.VJoyMergeAxis:
                value = self.action_data.getMergedValue()
            else:
                value = event.value

            if value is not None:
                self._repeater_axis_widget.setValue(value)
                self._repeater_value_widget.setText(f"{value:0.4f}")

    @QtCore.Slot(object)
    def _delete_merge_widget(self, data: MergeData):
        """called when a merge axis should be deleted"""
        if data in self.action_data._merge_data and len(self.action_data._merge_data) > 1:
            # can only delete if there is more than one entry

            self.action_data.removeMergeData(data)
            self._update_merge_widgets()
            self._update_merge_data()

    @QtCore.Slot(object)
    def _changed_merge_widget(self, data: MergeData):
        """called when merge axis data changes"""
        self._update_axis_widget()
        self._update_merge_data()

        self.updateDeviceHooks()

    @QtCore.Slot(bool)
    def _handle_invert_merged_output_changed(self, checked: bool):
        self.action_data.invert_merged_output = checked
        self._update_repeater()

    def _add_merge_axis(self):
        self.action_data._merge_data.append(MergeData())
        self._update_merge_widgets()
        self._update_merge_data()

    def _clear_merge_axis(self):

        if len(self.action_data._merge_data) > 1:
            # can only clear if more than one merge axis as there must be always at least 1
            message_box = QtWidgets.QMessageBox()
            message_box.setText("Delete confirmation")
            message_box.setInformativeText("This will delete all merge data.\nAre you sure?")
            pixmap = Icons.to_pixmap(Icons.warningIcon())
            message_box.setIconPixmap(pixmap)
            message_box.setStandardButtons(QtWidgets.QMessageBox.StandardButton.Ok | QtWidgets.QMessageBox.StandardButton.Cancel)
            message_box.setDefaultButton(QtWidgets.QMessageBox.StandardButton.Ok)
            gremlin.util.centerDialog(message_box)
            result = message_box.exec()
            if result == QtWidgets.QMessageBox.StandardButton.Ok:
                self._delete_confirmed_cb()

    def _delete_confirmed_cb(self):
        self.action_data._merge_data.clear()
        self._update_merge_widgets()
        self._update_merge_data()

    def _filter_input(self, event: gremlin.event_handler.Event) -> bool:
        # only accept axes different from the current input axis
        if gremlin.util.compare_guid(event.device_id, self.action_data.hardware_device_id) and event.identifier == self.action_data.hardware_input_id:
            # don't listen to the same input as the current input for merged axis
            return False
        return True

    def _update_merged_axis(self, event: gremlin.event_handler.Event):
        """merged axis selected via the listen button"""
        self.axis_listen_dialog.item_selected.disconnect(self._update_merged_axis)  # stop listening
        device_id = event.device_id
        input_id = event.identifier
        self._select_merge_target(device_id, input_id)

    def _select_merge_target(self, device_id, input_id):
        """selects a given merge axis"""
        index = self.merge_selector_device_widget.findData(device_id)
        if index != -1:
            if index != self.merge_selector_device_widget.currentIndex():
                with QtCore.QSignalBlocker(self.merge_selector_device_widget):
                    self.merge_selector_device_widget.setCurrentIndex(index)  # this also updates the axis list if needed
                    self._update_axis_list(device_id, input_id)
                    self.action_data.merge_device_id = device_id

            index = self.merge_selector_input_widget.findData(input_id)
            if index != -1:
                if index != self.merge_selector_input_widget.currentIndex():
                    with QtCore.QSignalBlocker(self.merge_selector_input_widget):
                        self.merge_selector_input_widget.setCurrentIndex(index)
                        self.action_data.merge_input_id = input_id

    def _create_output_curve_controls(self):
        edit_button = QtWidgets.QPushButton("Output Curve")
        edit_button.setToolTip("Curve output")
        edit_button.clicked.connect(self._curve_button_cb)
        clear_button = Buttons.getDeleteWidget(tooltip="Removes the curve output", callback=self._curve_delete_button_cb)
        self._output_curve_controls.append((edit_button, clear_button))
        self._update_curve_icon()
        return [edit_button, clear_button]

    def _update_curve_icon(self):
        has_curve = self.action_data.curve_data is not None
        icon = self.curve_icon_active if has_curve else self.curve_icon_inactive
        for edit_button, clear_button in self._output_curve_controls:
            edit_button.setIcon(icon)
            clear_button.setEnabled(has_curve)
        if hasattr(self, "distribute_curve_steps_widget"):
            self.distribute_curve_steps_widget.setVisible(has_curve)

    QtCore.Slot()

    def _curve_button_cb(self):
        curve_data = self.action_data.curve_data
        if not curve_data:
            curve_data = gremlin.curve_handler.AxisCurveData()
            if self.action_data.input_is_axis():
                curve_data.calibration = gremlin.ui.axis_calibration.CalibrationManager().getCalibration(
                    self.action_data.hardware_device_guid,
                    self.action_data.hardware_input_id,
                )
            curve_data.curve_update()

        syslog.info(f"Before curve update: {curve_data}")

        dialog = gremlin.curve_handler.AxisCurveDialog(curve_data)
        util.centerDialog(dialog, dialog.width(), dialog.height())
        # setup the update handler for value inputs into the curve
        self.curve_update_handler = dialog.curve_update_handler
        self._update_axis_widget()

        device_guid = self.action_data.hardware_device_guid
        input_id = self.action_data.hardware_input_id
        joystick_events = gremlin.event_handler.JoystickEventProcessor()
        is_axis = self.action_data.input_is_axis()

        try:
            if is_axis:
                joystick_events.registerListenerUICallback(
                    device_guid=device_guid,
                    input_type=InputType.JoystickAxis,
                    input_id=input_id,
                    callback=self._curve_input_event_handler,
                )

            # disable highlighting
            gremlin.shared_state.push_suspend_highlighting()
            try:
                if not dialog.exec():
                    return
            finally:
                gremlin.shared_state.pop_suspend_highlighting()
            self.action_data.curve_data = dialog.getCurveData()
        finally:
            if is_axis:
                joystick_events.unregisterListenerUICallback(
                    device_guid=device_guid,
                    input_type=InputType.JoystickAxis,
                    input_id=input_id,
                    callback=self._curve_input_event_handler,
                )
            self.curve_update_handler = None

        syslog.info(f"After curve update: {self.action_data.curve_data}")

        self._update_curve_icon()

    def _curve_input_event_handler(self, event: gremlin.event_handler.Event):
        """Updates the curve preview when its input axis moves."""
        if event.event_type == InputType.JoystickAxis and self.curve_update_handler is not None:
            self.curve_update_handler(event.value)

    QtCore.Slot()

    def _curve_delete_button_cb(self):
        """removes the curve data"""
        message_box = QtWidgets.QMessageBox()
        message_box.setText("Confirmation")
        message_box.setInformativeText("Delete curve data for this output?")
        message_box.setStandardButtons(QtWidgets.QMessageBox.StandardButton.Ok | QtWidgets.QMessageBox.StandardButton.Cancel)
        message_box.setDefaultButton(QtWidgets.QMessageBox.StandardButton.Ok)
        gremlin.util.centerDialog(message_box)

        response = message_box.exec()

        if response == QtWidgets.QMessageBox.StandardButton.Ok:
            self.action_data.curve_data = None
            self._update_curve_icon()

    QtCore.Slot()

    def _reset_output_range(self):
        """resets the output range"""
        self.output_range_min_widget.setValue(-1.0)
        self.output_range_max_widget.setValue(1.0)

    QtCore.Slot()

    def _output_range_min_changed_cb(self):
        value = self.output_range_min_widget.value()
        self.action_data.output_range_min = value
        self._update_axis_widget()

    QtCore.Slot()

    def _output_range_max_changed_cb(self):
        self.action_data.output_range_max = self.output_range_max_widget.value()
        self._update_axis_widget()

    QtCore.Slot()

    def _button_range_min_changed_cb(self):
        """button min range value changed"""
        self.action_data.button_range_min = self.button_range_min_widget.value()
        self._update_range_text()
        self._update_axis_widget()

    QtCore.Slot()

    def _button_range_max_changed_cb(self):
        """button max range value changed"""
        self.action_data.button_range_max = self.button_range_max_widget.value()
        self._update_range_text()
        self._update_axis_widget()

    def _profile_start(self):
        """called when the profile starts"""
        self._disable_axis_tracking()

    def _profile_stop(self):
        """called when the profile stops"""
        gremlin.util.InvokeUiMethod(self._profile_stop_ui)

    def _profile_stop_ui(self):
        gremlin.util.assert_ui_thread()
        if not Shiboken.isValid(self):
            return
        self._update_axis_widget()
        self._enable_axis_tracking()

    def updateDeviceHooks(self):
        """hooks merged axis events to update the UI and value"""

        js = gremlin.event_handler.JoystickEventProcessor()
        for data in self.action_data._merge_data:
            # blitz current callbacks, if any
            js.unregisterGroup(data.id)
            js.registerListenerUICallback(
                device_guid=data.device_guid, input_type=InputType.JoystickAxis, input_id=data.input_id, callback=self._joystick_event_handler, group=data.id
            )

    @QtCore.Slot(gremlin.event_handler.Event)
    def _joystick_event_handler(self, event: gremlin.event_handler.Event):
        """handles joystick events in the UI (functor handles the output when profile is running) so we see the output at design time"""
        if gremlin.shared_state.is_running:
            return

        assert gremlin.util.is_ui_thread()  # new handler for joystick should be on the ui thread

        if self.action_data.action_mode == VjoyAction.VJoyMergeAxis:
            # allow event processing for any device part of the merge operation
            if not self.action_data.isMergeEvent(event):
                return

            device_guid = gremlin.util.normalize_guid(event.device_guid)
            input_id = event.identifier
            event_key = (device_guid, input_id)

            if event.is_axis:
                for data in self.action_data._merge_data:
                    if data.key == event_key and data.callback is not None:
                        data.callback(event.value)

            # Compute and display the complete merge once for any participating input.
            values = self._update_repeater(event=event)
            if self.curve_update_handler and values is not None:
                self.curve_update_handler(values.actual)
            return

        else:
            if event.device_guid != self.action_data.device_guid:
                return
            if event.event_type != self.action_data.input_type:
                return
            if event.identifier != self.action_data.input_id:
                return

            value = event.value

        if self.curve_update_handler:
            # update the dynamic curve widget if active
            self.curve_update_handler(value)

        self._update_repeater(value)

    def _current_input_axis(self):
        """gets the current input axis value"""
        return gremlin.joystick_handling.get_curved_axis(self.action_data.hardware_device_guid, self.action_data.hardware_input_id)

    def _update_axis_widget(self):
        """updates the axis output repeater with the value

        :param value: the floating point input value, if None uses the cached value

        """
        if not self._ui_loaded:
            return
        if self.action_data.action_mode == VjoyAction.VJoyMergeAxis:
            values = self._update_repeater()
            if self.curve_update_handler is not None and values is not None:
                self.curve_update_handler(values.actual)
            return
        # always read the current input as the value could be from another device for merged inputs
        if self.action_data.input_is_axis():  # == InputType.JoystickAxis:
            curves = [self.action_data.curve_data] if self.action_data.curve_data else None
            value = self.action_data.get_filtered_axis_value(curves=curves)

            # update the curved window if displayed
            if self.curve_update_handler is not None:
                self.curve_update_handler(value)  # use the current axis input value, not the curved value

            self._update_repeater()

    @QtCore.Slot(bool)
    def _merge_mode_changed_cb(self, checked: bool):
        """merge mode selection change"""
        widget = self.sender()
        self.merge_type = widget.data

    def _update_info(self):
        """updates the output display info widget"""
        input_type = self.action_data._get_input_type()
        input_id = self.action_data.hardware_input_id

        vjoy_id = self.action_data.virtual_id
        vjoy_input_id = self.action_data.vjoy_input_id

        # command modes
        match self.action_data.action_mode:
            case VjoyAction.VJoyAxisToHat:
                action_name = f"Virtual device {vjoy_id} hat {self.action_data.vjoy_hat_id}"
            case VjoyAction.VJoyAxisToButton:
                action_name = f"Vjoy device {vjoy_id} button {vjoy_input_id}"
            case VjoyAction.VJoySetAxisStepped | VjoyAction.VJoySetAxis:
                action_name = f"Vjoy device {vjoy_id} axis {vjoy_input_id}"

            case (
                VjoyAction.VJoyDisableLocal
                | VjoyAction.VJoyDisableRemote
                | VjoyAction.VJoyEnableLocalOnly
                | VjoyAction.VJoyEnableRemoteOnly
                | VjoyAction.VJoyEnableLocalAndRemote
                | VjoyAction.VJoyEnableLocal
                | VjoyAction.VJoyEnableRemote
                | VjoyAction.VJoyToggleRemote
            ):
                action_name = "GremlinEx Command"
            case _:
                action_name = f"Vjoy [{self.action_data.action_mode.name}]"

        is_axis = self.action_data.input_is_axis()

        prefix = ""
        if is_axis:
            if not action_name:
                action_name = f"Vjoy device {vjoy_id} axis {vjoy_input_id} ({joystick_handling.get_axis_name(vjoy_input_id)})"
            if input_type != InputType.JoystickAxis:
                prefix = "Input axis"

            else:
                axis_name = joystick_handling.get_axis_name(input_id)
                prefix = f"Axis {input_id} ({axis_name})"

        elif input_type in VJoyRemapWidget.input_type_buttons:
            if not action_name:
                action_name = f"Vjoy device {vjoy_id} button {vjoy_input_id}"
            prefix = f"Button {input_id}"

        elif input_type == InputType.JoystickHat:
            if not action_name:
                action_name = f"Vjoy device {vjoy_id} hat {self.action_data.vjoy_hat_id}"
            prefix = f"Hat {input_id}"

        else:
            if not action_name:
                action_name = f"Vjoy device {vjoy_id} button {vjoy_input_id}"
            if hasattr(input_id, "display_name"):
                prefix = f"Input trigger {input_id.display_name}"
            else:
                prefix = f"Input trigger {input_id}"

        if self._info_widget:
            suffix = f"{action_name}"
            self._info_widget.setText(prefix, suffix)

    def _create_info(self):
        """shows what device is currently selected"""
        self._info_widget = QArrowPairWidget()
        box = getHContainer(self._info_widget, widget_only=True)
        self.main_layout.addWidget(QHorizontalLine())
        self.main_layout.addWidget(box)
        self._update_info()

    def set_width(self, widget, width, height=22):
        widget.setFixedSize(width, height)

    def _create_override_input_type(self):
        """creates a manual input type override"""

        current_input_type = self.action_data.get_input_type()
        self._override_enabled_widget = QtWidgets.QCheckBox(f"Override input type ({InputType.to_display_name(current_input_type)})")
        input_type = self.action_data.override_input_type
        self._override_enabled_widget.setChecked(input_type is not None)
        self._override_enabled_widget.clicked.connect(self._update_override)
        self._override_axis_widget = QDataRadioButton("Axis", InputType.JoystickAxis)
        self._override_axis_widget.clicked.connect(self._update_override_changed)
        self._override_button_widget = QDataRadioButton("Button", InputType.JoystickButton)
        self._override_button_widget.clicked.connect(self._update_override_changed)
        self._override_hat_widget = QDataRadioButton("Hat", InputType.JoystickHat)
        self._override_hat_widget.clicked.connect(self._update_override_changed)

        widgets = [
            self._override_enabled_widget,
            self._override_axis_widget,
            self._override_button_widget,
            self._override_hat_widget,
        ]

        self.container_override_widget, _ = getHContainer(widgets, min_height=self.container_height)
        self._update_override()
        self.main_layout.addWidget(self.container_override_widget)

    @QtCore.Slot()
    def _update_override(self):
        """updates the override widget"""
        enabled = self._override_enabled_widget.isChecked()
        self._override_axis_widget.setEnabled(enabled)
        self._override_button_widget.setEnabled(enabled)
        self._override_hat_widget.setEnabled(enabled)
        input_type = self.action_data.override_input_type
        with QtCore.QSignalBlocker(self._override_axis_widget):
            self._override_axis_widget.setChecked(input_type == InputType.JoystickAxis)
        with QtCore.QSignalBlocker(self._override_button_widget):
            self._override_button_widget.setChecked(input_type == InputType.JoystickButton)
        with QtCore.QSignalBlocker(self._override_hat_widget):
            self._override_hat_widget.setChecked(input_type == InputType.JoystickHat)

    @QtCore.Slot(bool)
    def _update_override_changed(self, checked: bool):
        widget = self.sender()
        input_type = widget.data
        if self.action_data.override_input_type != input_type:
            self.action_data.override_input_type = input_type
            self._update_override()

    def _create_button_modes(self):
        """button output options"""
        self.button_rb_hold = QDataRadioButton("Hold")
        self.button_rb_hold.setToolTip("Output will be pressed (on) while the input is in range.")
        self.button_rb_hold.data = ButtonOutputMode.Hold
        self.button_rb_hold.setChecked(self.action_data.button_mode == ButtonOutputMode.Hold)

        self.button_rb_pulse = QDataRadioButton("Pulse")
        self.button_rb_pulse.setToolTip("Output will pulse on (pressed), wait a delay, and turn off (released) when the range is entered")
        self.button_rb_pulse.data = ButtonOutputMode.Pulse
        self.button_rb_pulse.setChecked(self.action_data.button_mode == ButtonOutputMode.Pulse)

        self.button_rb_press = QDataRadioButton("Press")
        self.button_rb_press.setToolTip("Output will be turned on (pressed) and stay on if the range is entered.")
        self.button_rb_press.data = ButtonOutputMode.Press
        self.button_rb_press.setChecked(self.action_data.button_mode == ButtonOutputMode.Press)

        self.button_rb_release = QDataRadioButton("Release")
        self.button_rb_release.setToolTip("Output will be turned off (released) and stay off is the range is entered.")
        self.button_rb_release.data = ButtonOutputMode.Release
        self.button_rb_release.setChecked(self.action_data.button_mode == ButtonOutputMode.Release)

        self.button_rb_noop = QDataRadioButton("NoOp")
        self.button_rb_noop.setToolTip("No output.")
        self.button_rb_noop.data = ButtonOutputMode.NoOp
        self.button_rb_noop.setChecked(self.action_data.button_mode == ButtonOutputMode.NoOp)

        self.pulse_duration_widget = QDelayWidget(
            value=self.action_data.pulse_delay,
            callback=self._pulse_value_changed,
            tooltip="Pulse Delay in milliseconds",
        )

        self.pulse_interval_widget = QDelayWidget(
            value=self.action_data.pulse_repeat_delay,
            tooltip="Repeat delay in milliseconds",
            callback=self._pulse_repeat_value_changed,
        )

        self.button_repeat_widget = QDataCheckbox(
            value=self.action_data.pulse_repeat,
            callback=self._pulse_repeat_mode_changed,
            tooltip="When enabled, pulses are repeated while the input is triggered.",
        )

        widgets = [
            self.button_rb_hold,
            self.button_rb_pulse,
            self.button_rb_press,
            self.button_rb_release,
            self.button_rb_noop,
        ]

        self.container_button_mode_widget = getHContainer(widgets, "Output Mode:", min_height=self.container_height, widget_only=True)

        self.container_pulse_widget = getGridContainer(self.pulse_duration_widget, "Duration (ms):", widget_only=True)
        self.container_repeat_widget = getGridContainer(self.button_repeat_widget, "Pulse Repeat:", widget_only=True)
        self.container_interval_widget = getGridContainer(self.pulse_interval_widget, "Interval (ms):", widget_only=True)

        widgets = [
            self.container_pulse_widget,
            self.container_repeat_widget,
            self.container_interval_widget,
        ]

        widget = getVContainer(widgets, widget_only=True, left_margin=12)
        synchronize_grids(widgets)

        widgets = [
            widget,
        ]

        self.container_pulse_widget = getVContainer(widgets, widget_only=True)

        self.button_rb_hold.clicked.connect(self._button_mode_changed)
        self.button_rb_pulse.clicked.connect(self._button_mode_changed)
        self.button_rb_press.clicked.connect(self._button_mode_changed)
        self.button_rb_release.clicked.connect(self._button_mode_changed)
        self.button_rb_noop.clicked.connect(self._button_mode_changed)

        self.main_layout.addWidget(self.container_button_mode_widget)
        self.main_layout.addWidget(self.container_pulse_widget)

    @QtCore.Slot()
    def _button_mode_changed(self):
        widget = self.sender()
        mode = widget.data
        self.action_data.button_mode = mode
        self._update_ui()

    def _create(self, action_data):
        self.action_data: VjoyRemap = action_data

    def _create_selector(self):
        """creates the button option panel"""

        config = gremlin.config.Configuration()

        self.selector_widget = QtWidgets.QWidget()

        grids = []
        width = 200

        # behavior combo box  - lets the user select the output behavior
        self.cb_action_list = QDataComboBox(callback_index=self._handle_action_mode_changed)
        self.cb_action_list.setFixedWidth(width)

        # self.cb_action_list.currentIndexChanged.connect(self._handle_action_mode_changed)
        self.action_label = QtWidgets.QLabel()

        self.container_mode_selector_widget = getGridContainer(
            ["Mode:", self.cb_action_list, self.action_label],
            widget_only=True,
            bottom_margin=4,
        )
        grids.append(self.container_mode_selector_widget)

        self.virtual_device_label_widget = QtWidgets.QLabel("Device:")
        self.virtual_device_selector_widget = QDataComboBox(callback_index=self._handle_virtual_device_input_changed)
        self.virtual_device_selector_widget.setFixedWidth(width)

        self.failover_widget = QFailoverWidget(
            tooltip="The selected output is routed through a failover device.",
            visibility_provider=self._selected_output_uses_failover,
        )

        self.container_device_selector_widget = getGridContainer(
            [self.virtual_device_label_widget, self.virtual_device_selector_widget, self.failover_widget],
            widget_only=True,
            bottom_margin=4,
        )
        grids.append(self.container_device_selector_widget)

        self.virtual_output_label_widget = QtWidgets.QLabel("Output:")
        self.virtual_output_selector_widget = QDataComboBox(callback_index=self._handle_virtual_output_changed)
        self.virtual_output_selector_widget.setFixedWidth(width)

        self._next_unused_widget = QDataPushButton(
            "Next Unused",
            callback=self._handle_next_unused,
            tooltip="Selects the next unused input in the profile if one is available",
        )
        self._jump_output_button = QDataPushButton(
            "Go to Output",
            clicked=self._jump_to_selected_output,
            tooltip="For supported outputs, open the selected output on its device tab",
            enabled=False,
        )

        self.lbl_hat_selector = QtWidgets.QLabel("Press Position:")

        self.cb_hat_selector = QDataComboBox(callback_index=self._handle_hat_selector_changed)
        self.cb_hat_selector.setFixedWidth(width)

        self.lbl_hat_return_selector = QtWidgets.QLabel("Release position:")

        self.cb_hat_return_selector = QDataComboBox(callback_index=self._handle_hat_return_selector_changed)
        self.cb_hat_return_selector.setFixedWidth(width)

        self.container_output_selector_widget = getGridContainer(
            [
                self.virtual_output_label_widget,
                self.virtual_output_selector_widget,
                self._next_unused_widget,
                self._jump_output_button,
            ],
            widget_only=True,
            bottom_margin=4,
        )
        grids.append(self.container_output_selector_widget)

        self.container_hat_selector_widget = getGridContainer(
            [self.lbl_hat_selector, self.cb_hat_selector, " "],
            widget_only=True,
            bottom_margin=4,
        )
        grids.append(self.container_hat_selector_widget)

        self.container_hat_return_selector_widget = getGridContainer(
            [self.lbl_hat_return_selector, self.cb_hat_return_selector, " "],
            widget_only=True,
            bottom_margin=4,
        )
        grids.append(self.container_hat_return_selector_widget)

        for widget in grids:
            self.main_layout.addWidget(widget)

        self.show_disconnected_widget = QDataCheckbox(
            "Show disconnected",
            value=config.vjoy_show_disconnected,
            tooltip="Hide or display disconnected VJOY devices",
            callback=self._handle_show_vjoy_disconnect_changed,
        )

        widget = getHContainer(self.show_disconnected_widget, widget_only=True, bottom_margin=6)

        self.main_layout.addWidget(widget)
        self.main_layout.addWidget(QHorizontalLine())

        warning_color = Color().warningColor()
        self.warning_widget = QIconLabel(
            "ph.shield-warning-fill",
            use_qta=True,
            icon_color=QtGui.QColor(warning_color),
            text="",
            use_wrap=False,
        )
        self.container_warning_widget = getHContainer(self.warning_widget, min_height=self.container_height, widget_only=True)

        self._execute_widget = QExecuteWidget(self.action_data.exec_on_press, self.action_data.exec_on_release)
        self._execute_widget.pressChanged.connect(self._execute_on_press_changed)
        self._execute_widget.releaseChanged.connect(self._execute_on_release_changed)

        self.remote_widget = RemoteClientWidget(self.action_data.remote_config, client_picker=True)

        self.chkb_ignore_release = QDataCheckbox(
            "Ignore release", tooltip="If enabled, the action will ignore release triggers (this is input and container dependent) - normal is OFF"
        )
        self.chkb_paired = QDataCheckbox(
            "Paired Group Member", tooltip="Paired groups with a remote client - when enabled - sends a remote signal and a local signal (this is seldom used)."
        )
        self.chkb_auto_release_widget = QDataCheckbox(
            "Auto Release",
            tooltip="Autorelease will trigger a release action when the input is released if the input does not issue one and that is the desired behavior.",
            value=self.action_data.auto_release,
        )
        self.grid_visible_widget = QDataCheckbox(
            "Show button grid",
            tooltip="Sets the button grid visibility, use ctrl+ to enable/disable globally",
            value=self.action_data.grid_visible,
            callback=self._grid_visible_cb,
        )

        widgets = [
            self._execute_widget,
            QHorizontalSeparator(),
            self.chkb_ignore_release,
            self.chkb_paired,
            self.chkb_auto_release_widget,
            QHorizontalSeparator(),
            self.grid_visible_widget,
            "||",
        ]

        self.container_options_widget = getHContainer(widgets, min_height=self.container_height, widget_only=True)

        # selector hooks
        self.virtual_device_selector_widget.currentIndexChanged.connect(self._handle_virtual_device_input_changed)
        # self.virtual_output_selector_widget.currentIndexChanged.connect(self._handle_virtual_output_changed)

        # set axis range widget
        self.axis_range_container_widget = QtWidgets.QWidget()
        box = QtWidgets.QHBoxLayout(self.axis_range_container_widget)
        self.sb_button_range_low = QFloatLineEdit()
        self.sb_button_range_low.setMinimum(-1.0)
        self.sb_button_range_low.setMaximum(1.0)
        self.sb_button_range_low.setDecimals(3)
        self.sb_button_range_high = QFloatLineEdit()
        self.sb_button_range_high.setMinimum(-1.0)
        self.sb_button_range_high.setMaximum(1.0)
        self.sb_button_range_high.setDecimals(3)
        self.b_range_reset = QtWidgets.QPushButton("Reset")
        self.b_range_half = QtWidgets.QPushButton("Half")
        self.b_range_lhalf = QtWidgets.QPushButton("L-Half")
        self.b_range_hhalf = QtWidgets.QPushButton("H-Half")
        self.b_range_top = QtWidgets.QPushButton("Top")
        self.b_range_bottom = QtWidgets.QPushButton("Bot")

        box.addWidget(QtWidgets.QLabel("Range Min:"))
        box.addWidget(self.sb_button_range_low)
        box.addWidget(QtWidgets.QLabel("Max:"))
        box.addWidget(self.sb_button_range_high)
        box.addWidget(self.b_range_reset)
        box.addWidget(self.b_range_half)
        box.addWidget(self.b_range_lhalf)
        box.addWidget(self.b_range_hhalf)
        box.addWidget(self.b_range_bottom)
        box.addWidget(self.b_range_top)
        box.addStretch()

        # button to axis value widget

        self.button_to_axis_value_widget = QFloatLineEdit(
            value=self.action_data.target_value,
            callback=self._button_to_axis_value_changed,
        )

        self.target_is_relative = QDataCheckbox(
            "Is Relative",
            value=self.action_data.target_is_relative,
            tooltip="When enabled, the value is added to the current axis (relative value)",
            callback=self._target_relative_changed,
        )

        self.target_use_last = QDataCheckbox(
            "Use last",
            value=self.action_data.target_use_last,
            callback=self._handle_target_use_last_changed,
            tooltip="When enabled, sends a wiggle axis to force the target application to re-read the input axis to the last axis value.",
        )

        self.fixed_pid_checkbox = QDataCheckbox(
            "Enable PID",
            value=self.action_data.fixed_pid_enabled,
            callback=self._handle_fixed_pid_changed,
            tooltip="Move from the current axis output to the target over the transition time.",
        )
        widgets = [
            "Set Value:",
            self.button_to_axis_value_widget,
            self.target_use_last,
            self.target_is_relative,
            self.fixed_pid_checkbox,
        ]

        self.target_value_container_widget = getHContainer(widgets, widget_only=True)

        self.main_layout.addWidget(self.selector_widget)
        self.main_layout.addWidget(self.container_warning_widget)
        self.main_layout.addWidget(self.remote_widget)
        self.main_layout.addWidget(self.container_options_widget)
        self.main_layout.addWidget(self.axis_range_container_widget)
        self.main_layout.addWidget(self.target_value_container_widget)
        bump_offset = QFloatLineEdit(
            value=self.action_data.bump_offset,
            min_range=0.001,
            max_range=1.0,
            callback=self._bump_offset_changed,
            tooltip="Magnitude of the change on the normalized axis.",
        )
        bump_delay = QDelayWidget(
            value=self.action_data.bump_delay_ms,
            min_value_seconds=0.001,
            label="Bump delay (ms):",
            tooltip="How long to hold the bumped value before restoring the axis.",
            show_shortcuts=False,
            callback=self._bump_delay_changed,
        )
        self.bump_axis_container = getHContainer(["Bump offset:", bump_offset, bump_delay, "||"], widget_only=True)
        self.main_layout.addWidget(self.bump_axis_container)

        # hook events

        self.chkb_ignore_release.clicked.connect(self._ignore_release_changed)
        self.chkb_paired.clicked.connect(self._paired_changed)
        self.chkb_auto_release_widget.clicked.connect(self._autorelease_changed)

        # self.start_button_group.buttonClicked.connect(self._start_changed)
        self.sb_button_range_low.valueChanged.connect(self._button_range_low_changed)
        self.sb_button_range_high.valueChanged.connect(self._button_range_high_changed)
        self.button_to_axis_value_widget.valueChanged.connect(self._button_to_axis_value_changed)

        self.b_range_reset.clicked.connect(self._b_range_reset_clicked)
        self.b_range_half.clicked.connect(self._b_range_half_clicked)
        self.b_range_lhalf.clicked.connect(self._b_range_lhalf_clicked)
        self.b_range_hhalf.clicked.connect(self._b_range_hhalf_clicked)
        self.b_range_bottom.clicked.connect(self._b_range_bot_clicked)
        self.b_range_top.clicked.connect(self._b_range_top_clicked)
        self.main_layout.addStretch()

        # populate data
        self._update_device_selector()

        # sync grids
        synchronize_grids(grids)

    def _selected_output_uses_failover(self):
        """Check whether the selected output is routed through another provider."""
        selector = getattr(self, "virtual_device_selector_widget", None)
        if selector is None or not Shiboken.isValid(selector):
            return False
        device = selector.currentData()
        if device is None:
            return False
        key = gremlin.joystick_handling.virtual_device_key(device)
        target = gremlin.joystick_handling.get_output_target(key)
        return target is not None and target.device.device_type != device.device_type

    def _update_device_selector(self):
        """loads or reloads the output device list"""
        with QtCore.QSignalBlocker(self.virtual_device_selector_widget):
            self.virtual_device_selector_widget.clear()
            config = gremlin.config.Configuration()
            connected_only = not config.vjoy_show_disconnected
            device_list = gremlin.joystick_handling.virtual_output_devices(connected_only)
            for dev in device_list:
                self.virtual_device_selector_widget.addItem(dev.name, dev)

            if not device_list:
                # Keep the saved target while outputs are unavailable or filtered out.
                self._update_device_input_list()
                self.failover_widget.refresh()
                return

            virtual_device = self.action_data.virtual_device

            # DeviceSummary has no __eq__ and is recreated on every device init, so match by GUID rather than findData(object)
            index = -1
            if virtual_device is not None:
                for i in range(self.virtual_device_selector_widget.count()):
                    item = self.virtual_device_selector_widget.itemData(i)
                    if item is not None and item.device_guid == virtual_device.device_guid:
                        index = i
                        self.action_data.virtual_device = item  # rebind to the current instance
                        break
            if index != -1:
                self.virtual_device_selector_widget.setCurrentIndex(index)
            elif virtual_device is not None and virtual_device.device_type == DeviceType.Loopback:
                self.virtual_device_selector_widget.setCurrentIndex(-1)
                self.virtual_output_selector_widget.clear()
                self.setWarning("Loopback is disabled.")
                return
            else:
                # change the action ID
                syslog.warning(
                    f"VJOY REMAP: output device [{virtual_device.name if virtual_device else 'None'}] not found in the available vjoy device list - resetting to [{self.virtual_device_selector_widget.currentData().name}]"
                )
                self.action_data.virtual_device = self.virtual_device_selector_widget.currentData()

            # update warning if needed
            self._handle_virtual_device_input_changed(self.virtual_device_selector_widget.currentIndex())

    def _handle_sendmode_changed(self, mode: SendType):
        """sets the send mode"""
        self.action_data.sendMode = mode

    @QtCore.Slot(bool)
    def _handle_show_vjoy_disconnect_changed(self, checked: bool):
        config = gremlin.config.Configuration()
        config.vjoy_show_disconnected = checked
        self._update_device_selector()

    @QtCore.Slot(bool)
    def _execute_on_press_changed(self, checked: bool):
        self.action_data.exec_on_press = checked

    @QtCore.Slot(bool)
    def _execute_on_release_changed(self, checked: bool):
        self.action_data.exec_on_release = checked

    def setWarning(self, text):
        """updates warning"""
        self.warning_widget.setText(text)
        visible = bool(text)
        self.container_warning_widget.setVisible(visible)

    def update_steps(self):
        gremlin.util.InvokeUiMethod(self._update_steps_ui)

    def _update_steps_ui(self):
        """updates the stepped list widgets"""

        if not self._step_ui_loaded:
            return

        # disable/enable relevant interactions when in auto mode
        auto = self.action_data.target_step_auto
        step_count = len(self.action_data.target_step_list)
        enabled = not auto and step_count > 0
        self.distribute_curve_steps_widget.setEnabled(step_count > 2)
        self.step_start_index_widget.setEnabled(enabled)
        self.stepped_axis_start_widget.setEnabled(enabled)
        self.stepped_axis_start_slider.setEnabled(enabled)

        for index, widget in self.target_step_widget_map.items():
            if index != -1:
                widget.setSelectionEnabled(enabled)

        self.step_container.setVisible(self.action_data.action_mode == VjoyAction.VJoySetAxisStepped)

        # latch configuration for stepping mode (hide if not enabled)
        self.latch_configuration_container.setVisible(self.action_data._stepped_latched)

        # select the visual for the current mode
        show_step_page = self.action_data.step_mode != StepMode.PID
        self.stepped_page_visualizer_container.setVisible(show_step_page)
        if show_step_page:
            self.stepped_page_visualizer_container.setCurrentIndex(self._stepped_mode_map.get(self.action_data.step_mode, 0))

        self.slider_widget.setTickMarks(self.action_data.target_step_list)

        self.latched_device_widget.setEnabled(self.action_data._stepped_latched)

        index = self.step_start_index_widget.value()
        if step_count > 0:
            index = gremlin.util.clamp(index, 1, step_count)

            with QtCore.QSignalBlocker(self.step_start_index_widget):
                self.step_start_index_widget.setValue(index)
                self.step_start_index_widget.setRange(1, step_count + 1)
            self.action_data.target_step_list.sort()

            with QtCore.QSignalBlocker(self.step_list_widget):
                csv = gremlin.util.floatlist_to_csv(self.action_data.target_step_list, decimals=3)
                self.step_list_widget.setText(csv)

            # updates individual step widgets and layout
            self._ensure_step_widgets()

            self.step_count_widget.setValue(step_count, False)

            self.action_data: VjoyRemap
            start_index = self.action_data.target_step_start_index
            if auto:
                start_index = 0
            elif not 0 <= start_index < step_count:
                # reset the default if no longer in the list
                self.action_data.target_step_start_index = start_index = 0

            self.step_start_value_widget.setValue(
                self.action_data.target_step_list[start_index],
                emit=False,
            )

            # show tickmarks on the slider
            if self.action_data.target_step_list and self.action_data.step_mode in (StepMode.Stepped, StepMode.SteppedPID):
                self.stepped_axis_start_slider.showTickMarks(True)
                self.stepped_axis_start_slider.setTickMarks(self.action_data.target_step_list)
            else:
                self.stepped_axis_start_slider.showTickMarks(False)

            self._update_start_value()

    def _create_step_widget(self, id, value):
        """creates a step widget for the step value"""
        widget = StepWidget(id, value)
        widget.valueChanged.connect(self._step_value_changed)
        widget.selectionChanged.connect(self._step_selection_changed)
        widget.deleteRequested.connect(self._step_delete)
        return widget

    def _ensure_step_widgets(self):
        """ensures we have a widget for each defined step value"""

        hash_key = hash(tuple(self.action_data.target_step_list))
        if self._stepped_last_hash == hash_key:
            return
        self._stepped_last_hash = hash_key

        self.target_step_widget_map.clear()
        bg = StepWidgetGroup()
        bg.clear()

        index_list = sorted(self.action_data.target_step_index_map.keys())

        for index in index_list:
            value = self.action_data.target_step_index_map[index]
            widget = self._create_step_widget(index, value)
            self.target_step_widget_map[index] = widget

        # redo the layout in sorted order if needed
        self._update_step_widget_layout()

    def _update_step_widget_layout(self):
        """ensures the step widgets appear in the step sort order"""
        bg = StepWidgetGroup()
        bg.clear()
        clear_layout(self.step_widget_layout)  # delete existing widgets
        row = 0
        col = 0
        max_col = 5

        step_list = sorted(self.action_data.target_step_index_map.keys())
        checked_index = self.action_data.target_step_start_index
        for index in step_list:
            widget = self.target_step_widget_map[index]
            self.step_widget_layout.addWidget(widget, row, col)
            with QtCore.QSignalBlocker(widget):
                widget.setChecked(False)
            col += 1
            if col > max_col:
                row += 1
                col = 0

        if checked_index in self.target_step_widget_map:
            widget = self.target_step_widget_map[checked_index]
            with QtCore.QSignalBlocker(widget):
                widget.setChecked(True)

    @QtCore.Slot()
    def _add_step(self):
        """adds new step"""
        data = self.action_data.target_step_list
        count = len(data)
        if count >= 20:
            # syslog = logging.getLogger("system")
            syslog.error("VJOY: unable to add more than 20 steps.")
            return
        if count > 1:
            v1 = data[0]
            v2 = data[1]
        elif count == 0:
            v1 = -1
            v2 = 1
        elif count == 1:
            v1 = data[0]
            if v1 > -1:
                v2 = -1
            elif v1 < 1:
                v2 = 1

        value = (v1 + v2) / 2

        self.action_data.target_step_list.append(value)
        self.action_data.rebuildStepIndexMap()
        self._update_steps_ui()

    def _pick_preset_clicked(self):
        """builds the preset menu for steps"""
        menu = QtWidgets.QMenu(self)
        presets = {
            "2 steps": "norm_2",
            "3 steps": "norm_3",
            "5 steps": "norm_5",
            "8 steps": "norm_8",
            "12 steps": "norm_12",
            "17 steps": "norm_17",
            "Ends + Quarters + Center (9)": "quarters_9",
            "Geometric Low (8)": "geom_low_8",
            "Geometric High (8)": "geom_high_8",
        }
        for name, steps in presets.items():
            action = menu.addAction(name)
            action.triggered.connect(lambda checked, s=steps: self._apply_preset(s))
        menu.exec_(QtGui.QCursor.pos())

    def _get_preset(self, name):
        match name:
            case "norm_2":
                return [-1, 1]
            case "norm_8":
                return [-1, -0.75, -0.5, -0.25, 0, 0.25, 0.5, 0.75, 1]
            case "norm_12":
                return [-1, -0.818, -0.636, -0.455, -0.273, -0.091, 0.091, 0.273, 0.455, 0.636, 0.818, 1]
            case "norm_17":
                return [-1, -0.875, -0.75, -0.625, -0.5, -0.375, -0.25, -0.125, 0, 0.125, 0.25, 0.375, 0.5, 0.625, 0.75, 0.875, 1]
            case "norm_5":
                return [-1, -0.5, 0, 0.5, 1]
            case "norm_3":
                return [-1, 0, 1]
            case "quarters_9":
                return [-1, -0.75, -0.5, -0.25, 0, 0.25, 0.5, 0.75, 1]
            case "geom_low_8":
                return self._generate_geometric_progression(count=8)
            case "geom_high_8":
                return self._generate_geometric_progression(inverted=True, count=8)

        return []

    def _apply_preset(self, steps):
        """applies the selected step preset"""
        data = self._get_preset(steps)
        if data:
            self.action_data.target_step_list = data

            self._update_steps_ui()

    @QtCore.Slot()
    def _step_count_changed(self):
        """called when the count of steps changes"""
        import random

        target_count = self.step_count_widget.value()
        current_count = len(self.action_data.target_step_list)
        if target_count < current_count:
            # need fewer points
            while len(self.action_data.target_step_list) > target_count:
                self.action_data.target_step_list.pop()
        else:
            count = len(self.action_data.target_step_list)
            while count < target_count:
                value = random.randrange(-100, 100) / 100
                while value in self.action_data.target_step_list:
                    value = random.randrange(-100, 100) / 100

                self.action_data.target_step_list.append(value)
                count = len(self.action_data.target_step_list)

        self._update_steps_ui()

    @QtCore.Slot(bool)
    def _step_direction_changed(self, checked: bool):
        self.action_data.target_step_direction = -1 if checked else 1

    @QtCore.Slot(bool)
    def _step_latched_changed(self, checked: bool):
        self.action_data._stepped_latched = checked
        self._update_steps_ui()

    @QtCore.Slot()
    def _step_start_index_changed(self):
        index = self.step_start_index_widget.value()
        count = len(self.action_data.target_step_list)
        new_index = gremlin.util.clamp(index, 1, count)
        if new_index != index:
            with QtCore.QSignalBlocker(self.step_start_index_widget):
                self.step_start_index_widget.setValue(new_index)
            index = new_index

        self.action_data.target_step_start_index = index - 1

        value = self.action_data.target_step_list[self.action_data.target_step_start_index]
        self.step_start_value_widget.setValue(value)
        self._stepped_axis_start_changed(value)
        self._update_steps_ui()

    @QtCore.Slot()
    def _step_list_changed(self):
        steps = gremlin.util.csv_to_floatlist(self.step_list_widget.text())
        if steps is None:
            steps = []
        self.action_data.target_step_list = steps
        self._update_steps_ui()

    @QtCore.Slot(int, float)
    def _step_value_changed(self, index: int, value: float):
        # reorder the widgets if the value changed

        self.action_data.target_step_list[index] = value
        self.action_data.target_step_list.sort()

        # re-order the widgets based on the sorted steps
        self._update_steps_ui()

    @QtCore.Slot(int, bool)
    def _step_selection_changed(self, index: int, checked: bool):
        """called when the checkbox on a step is set to select it"""
        gremlin.util.assert_ui_thread()
        if checked:
            for i, widget in self.target_step_widget_map.items():
                with QtCore.QSignalBlocker(widget):
                    widget.setChecked(i == index)

            self.action_data.target_step_start_index = index  # -1 for auto
            if index == -1:
                # auto mode
                device = self.action_data.virtual_device
                value = joystick_handling.get_virtual_output_axis(device, self.action_data.vjoy_input_id) if device is not None else 0.0
                self.action_data.target_step_list[index] = value

            self._stepped_axis_start_changed(self.action_data.target_step_list[index])
            self._update_start_value()
            self._update_ui()

    @QtCore.Slot(int)
    def _step_delete(self, index: int):
        """delete requested"""
        result = ConfirmBox(f"Delete step {index}?")
        if result:
            del self.action_data.target_step_list[index]
            self._ensure_step_widgets()  # redo the layout
            self.slider_widget.setTickMarks(self.action_data.target_step_list)

    def _create_step_ui(self):
        """creates the axis step mode UI components"""

        container = QtWidgets.QWidget()
        container_layout = QtWidgets.QVBoxLayout(container)
        self.step_container = QSideBarContainer(widget=container)
        self._step_content_layout = container_layout

        self.main_layout.addWidget(self.step_container)
        self.pid_settings_widget = None
        self.pid_settings_container = None
        container_layout.addWidget(QHorizontalLine())

        # step mode header
        widgets = ["Button to Axis (step) Mode: "]
        # display order is not the enum order
        modes = [StepMode.Velocity, StepMode.Stepped, StepMode.SteppedPID, StepMode.Encoder, StepMode.PID]
        for mode in modes:
            if mode == StepMode.NotSet:
                continue
            widget = QDataRadioButton(
                label=StepMode.display_name(mode),
                value=self.action_data.step_mode == mode,
                callbackEx=self._handle_step_mode_changed,
                tooltip=StepMode.tooltip(mode),
                data=mode,
            )
            widgets.append(widget)

        widgets.append("||")
        self.step_mode_widget = getHContainer(widgets, widget_only=True)
        container_layout.addWidget(self.step_mode_widget)

        self.stepped_axis_start_widget = QFloatLineEdit(
            min_range=-1.0,
            max_range=1.0,
            value=self.action_data.axis_start_value,
            callback=self._stepped_axis_start_changed,
            tooltip="Set this output axis value immediately when the profile starts, for every stepped mode.",
        )
        self.stepped_axis_start_widget.enabledChanged.connect(self._handle_axis_start_enabled_changed)
        self.stepped_axis_start_slider = QSliderWidget(
            object_name="Stepped axis profile start value",
        )
        self.stepped_axis_start_slider.tickColor = Color().blueColor()
        self.stepped_axis_start_slider.setRange(-1.0, 1.0)
        self.stepped_axis_start_slider.setValue(self.action_data.axis_start_value)
        self.stepped_axis_start_slider.setMarkerVisible(False)
        self.stepped_axis_start_slider.setMinimumWidth(200)
        self.stepped_axis_start_slider.setMaximumHeight(38)
        self.stepped_axis_start_slider.setToolTip(self.stepped_axis_start_widget.toolTip())
        self.stepped_axis_start_slider.valueChanged.connect(lambda index, value: self._stepped_axis_start_changed(value))
        self.stepped_axis_start_slider.rangeClicked.connect(lambda value, left, right: self._stepped_axis_start_changed(value))

        self.stepped_axis_start_container = getHContainer(
            ["Initial axis value:", self.stepped_axis_start_widget, self.stepped_axis_start_slider],
            widget_only=True,
        )
        container_layout.addWidget(self.stepped_axis_start_container)

        # stepped mode options
        self.stepped_page_visualizer_container = QAutoResizeStackedWidget()
        container_layout.addWidget(self.stepped_page_visualizer_container)

        container = self._create_latched_selector()
        container_layout.addWidget(container)  # latched visualizer

        if self.action_data.action_mode == VjoyAction.VJoySetAxisStepped:
            self._create_axis_stepping_ui()

        self._update_steps_ui()

    def _handle_axis_start_enabled_changed(self, enabled: bool):
        pass

    def _stepped_axis_start_changed(self, value):
        if not math.isfinite(value):
            return
        value = max(-1.0, min(1.0, value))
        self.action_data.axis_start_value = value
        widget = getattr(self, "stepped_axis_start_widget", None)
        if widget is not None:
            widget.setValue(value, emit=False)
        slider = getattr(self, "stepped_axis_start_slider", None)
        if slider is not None:
            slider.setValue(value)

    def ensureStepUi(self):
        pass

    def _handle_step_mode_changed(self, widget, checked: bool):
        if checked:
            self.action_data.step_mode = widget.data
            self._update_ui()

    def _handle_step_linear_changed(self, checked: bool):

        self.action_data._target_step_linear_mode = checked
        self._update_ui()

    def _create_axis_stepping_ui(self):
        """creates the stepped UI widget - this is delay loaded because it can take time to load and should only be done if used"""

        if self._step_ui_loaded:
            return

        # velocity mode page
        container = self._create_velocity_visualizer()
        self.stepped_page_visualizer_container.addWidget(container)  # index 0 - velocity mode

        # tick mode page
        container = self._create_tick_visualizer()
        self.stepped_page_visualizer_container.addWidget(container)  # index 1 - stepped mode

        # encoder mode page
        container = self._create_encoder_visualizer()
        self.stepped_page_visualizer_container.addWidget(container)  # index 2 - encoder mode

        self._stepped_mode_map = {
            StepMode.Velocity: 0,
            StepMode.Stepped: 1,
            StepMode.SteppedPID: 1,
            StepMode.Encoder: 2,
        }

        self._step_ui_loaded = True

        self._enable_axis_tracking()
        self._update_steps_ui()

        self._update_latched_vizualiser()  # select the proper page

    def _create_latched_selector(self):
        """creates the selector that allows the user to enable or disable latched input for the secondary action"""
        from gremlin.ui.momentary_input import MomentaryBindingWidget

        container = QRoundedGroupBox("Latched Input")

        self.step_latched_enabled_widget = QtWidgets.QCheckBox("Latch secondary input for reverse action")
        self.step_latched_enabled_widget.setToolTip("If enabled, allows binding of another input to trigger a down step")
        self.step_latched_enabled_widget.setChecked(self.action_data._stepped_latched)
        self.step_latched_enabled_widget.clicked.connect(self._step_latched_changed)

        container.addWidget(self.step_latched_enabled_widget)

        self.latch_configuration_container = QtWidgets.QWidget()
        sub_container_layout = QtWidgets.QVBoxLayout(self.latch_configuration_container)
        sub_container_layout.setContentsMargins(4, 0, 0, 0)
        container.addWidget(self.latch_configuration_container)
        self.step_binding_widget = MomentaryBindingWidget(
            self.action_data.stepped_momentary, filter_func=self._is_new_step_binding, parent=self,
        )
        self.step_binding_widget.bindingChanged.connect(self._set_step_binding)
        sub_container_layout.addWidget(self.step_binding_widget)

        advanced = QDataCheckbox("Keyboard chord or hat direction", callback=self._show_advanced_step_binding)
        sub_container_layout.addWidget(advanced)
        self.step_advanced_widget = QtWidgets.QWidget()
        sub_container_layout.addWidget(self.step_advanced_widget)
        sub_container_layout = QtWidgets.QVBoxLayout(self.step_advanced_widget)
        sub_container_layout.setContentsMargins(0, 0, 0, 0)

        # latch mode selector
        latched_inputs = [
            ("Keyboard", InputType.KeyboardLatched, "Latched input is a keyboard sequence"),
            ("Joystick", InputType.JoystickButton, "Latched input is a joystick button"),
        ]
        widgets = ["Latched Input Type:"]
        for label, input_type, tooltip in latched_inputs:
            widget = QDataRadioButton(
                label=label,
                data=input_type,
                value=self.action_data.latched_input_type == input_type,
                callbackEx=self._latched_input_type_changed,
                tooltip=tooltip,
            )
            widgets.append(widget)

        widgets.append("||")
        widget = getHContainer(widgets, widget_only=True)
        sub_container_layout.addWidget(widget)

        # latch mode visualizers
        self.latched_visualizer_container = QAutoResizeStackedWidget()
        sub_container_layout.addWidget(self.latched_visualizer_container)

        # latch mode selector (keyboard or joystick)
        listen_widget = Buttons.getListenWidget(callback=self._stepped_listen)
        listen_keyboard_widget = KeyboardInputWidget(self._current_latched_keys, parent=self)
        listen_keyboard_widget.keys_selected.connect(self._set_latched_keys)

        self.latched_device_widget = QtWidgets.QWidget()
        self.latched_device_layout = QtWidgets.QVBoxLayout(self.latched_device_widget)

        # keyboard mode latch
        keyboard_container, keyboard_container_layout = getVContainer()
        self.latched_visualizer_container.addWidget(keyboard_container)  # index 0

        # keyboard latch mode --------------------------
        keyboard_container_layout.addWidget(getHContainer(["Latched Keys:", listen_keyboard_widget], widget_only=True))
        self.key_combination_widget, self.key_combination_layout = getHContainer()
        keyboard_container_layout.addWidget(self.key_combination_widget)
        self._update_latched_keys()  # populate current latched keys

        # joystick latch mode ----------------------------

        device_items = []
        input_types = (InputType.JoystickButton, InputType.JoystickHat)
        devices = sorted(joystick_handling.filtered_input_devices(input_types), key=lambda device: device.name)
        self.stepped_input_map = {}
        for device in devices:
            buttons = [
                input_id
                for input_id in device.get_button_input_ids()
                if not (
                    self.action_data.hardware_raw_input_type == InputType.JoystickButton
                    and device.device_guid == self.action_data.hardware_device_guid
                    and input_id == self.action_data.hardware_input_id
                )
            ]
            hats = list(device.get_hat_input_ids())
            if buttons or hats:
                self.stepped_input_map[device.device_id] = {InputType.JoystickButton: buttons, InputType.JoystickHat: hats}
                device_items.append((device.name, device.device_id))

        self.stepped_selector_device_widget = QDataComboBox(source=device_items, callback=self._stepped_device_changed_cb)
        self.stepped_selector_input_type_widget = QDataComboBox(callback=self._stepped_input_type_changed_cb)
        self.stepped_selector_input_widget = QDataComboBox(callback=self._stepped_input_changed_cb)
        self.stepped_direction_widget = QHatSelectorComboBox(value=self.action_data.stepped_hat_direction, callback=self._handle_direction_changed)

        w1 = ["Reverse Device:", self.stepped_selector_device_widget, listen_widget]

        w2 = ["Type", self.stepped_selector_input_type_widget]

        w3 = ["Reverse Input:", self.stepped_selector_input_widget]

        w4 = ["Reverse Direction:", self.stepped_direction_widget]  # hat line

        device_selector_widget = QtWidgets.QWidget()
        device_selector_layout = QtWidgets.QVBoxLayout(device_selector_widget)

        widgets = [w1, w2, w3, w4]
        grids = []
        for w in widgets:
            grid = getGridContainer(w, widget_only=True)
            device_selector_layout.addWidget(grid)
            grids.append(grid)
        synchronize_grids(grids)

        self.latched_visualizer_container.addWidget(device_selector_widget)  # index 1
        self.stepped_hat_container = grids[-1]
        self._refresh_step_binding()
        self.step_advanced_widget.hide()

        return container

    def _show_advanced_step_binding(self, checked):
        self.step_advanced_widget.setVisible(checked)

    def _is_new_step_binding(self, event):
        if not util.compare_guid(event.device_guid, self.action_data.hardware_device_guid):
            return True
        if event.event_type == InputType.KeyboardLatched:
            key = getattr(self.action_data.hardware_input_id, "key", self.action_data.hardware_input_id)
            return getattr(key, "key_tuple", key) != event.identifier.key_tuple
        return getattr(event.identifier, "input_id", event.identifier) != self.action_data.hardware_input_id

    def _set_step_binding(self, binding):
        self.action_data.stepped_momentary = binding
        self.action_data.setKeys([])
        self.action_data.stepped_device_guid = None
        self.action_data.stepped_input_id = None
        self.action_data.stepped_input_type = None
        self._refresh_step_binding()
        self.action_modified.emit()

    def _refresh_step_binding(self):
        binding = self.action_data.stepped_momentary
        fallback = "Unassigned"
        if binding is None:
            if self.action_data.latched_keys:
                fallback = self.action_data.latched_keys[0].display_name
            elif self.action_data.stepped_device_guid and self.action_data.stepped_input_id:
                fallback = MomentaryBinding(
                    self.action_data.stepped_device_guid, self.action_data.stepped_input_type,
                    self.action_data.stepped_input_id,
                ).label()
        self.step_binding_widget.set_binding(binding, fallback=fallback)

    def _handle_direction_changed(self, direction):
        self.action_data.stepped_hat_direction = direction.value

    def _create_encoder_visualizer(self):
        container = QtWidgets.QWidget()
        container_layout = QtWidgets.QVBoxLayout(container)
        container_layout.addWidget(QtWidgets.QLabel("Encoder Mode Configuration:"))

        # step
        widgets = []
        directions = [("Up", 1, "Increase"), ("Down", -1, "Decrease")]
        self.encoder_direction_widget = QDataRadioButtonGroup(
            directions, value=self.action_data.encoder_direction, callbackEx=self._handle_encoder_direction_changed
        )

        modes = [
            ("Relative", EncoderMode.Relative, "In this mode, the encoder moves the axis value as a setpoint."),
            ("Spring", EncoderMode.Spring, "In this mode, the encoder returns to the center position when pulses stop after the timeout."),
        ]
        self.encoder_mode_widget = QDataRadioButtonGroup(
            modes,
            value=self.action_data.encoder_mode,
            callbackEx=self._handle_encoder_mode_changed,
        )

        self.encoder_spring_timer_widget = QDelayWidget(
            value=self.action_data.encoder_spring_timeout,
            show_zero=True,
            callback=self._handle_spring_timeout_changed,
            tooltip="Time (ms) after last pulse to spring the axis back to center",
        )

        self.encoder_spring_container = getHContainer(["Spring delay (ms):", self.encoder_spring_timer_widget], widget_only=True)
        container_layout.addWidget(getHContainer([self.encoder_direction_widget, self.encoder_mode_widget, self.encoder_spring_container], widget_only=True))

        w1 = []
        w2 = []
        widgets = [w1, w2]

        # min step
        self.min_step_widget = QFloatLineEdit(
            min_range=0,
            max_range=100,
            value=self.action_data.encoder_min_step,
            callback=self._handle_min_step_changed,
            tooltip="Minimum step size for the encoder at minimum acceleration",
        )
        w1.extend(["Min Step:", self.min_step_widget])

        # start frequency
        self.start_frequency_widget = QFloatLineEdit(
            min_range=0,
            max_range=100,
            value=self.action_data.encoder_accel_start_hz,
            callback=self._handle_start_frequency_changed,
            tooltip="Pulse rate at which acceleration starts (pulses per second)",
        )

        w1.extend(["Start Frequency (Hz):", self.start_frequency_widget])

        # max step
        self.max_step_widget = QFloatLineEdit(
            min_range=0,
            max_range=100,
            value=self.action_data.encoder_max_step,
            callback=self._handle_max_step_changed,
            tooltip="Maximum step size for the encoder at full acceleration",
        )
        w2.extend(["Max Step:", self.max_step_widget])

        # full frequency
        self.full_frequency_widget = QFloatLineEdit(
            min_range=0,
            max_range=100,
            value=self.action_data.encoder_accel_full_hz,
            callback=self._handle_full_frequency_changed,
            tooltip="Pulse rate for full acceleration (pulses per second)",
        )
        w2.extend(["Full Frequency (Hz):", self.full_frequency_widget])

        # curve power
        self.curve_power_widget = QFloatLineEdit(
            min_range=0,
            max_range=10,
            value=self.action_data.encoder_accel_curve,
            callback=self._handle_curve_power_changed,
            tooltip="Curve exponent power for the acceleration curve, 3 meaans cubic, the higher the number, the faster the acceleration takes effect",
        )
        w1.extend(["Curve Power:", self.curve_power_widget])

        # timeout
        self.timeout_widget = QDelayWidget(
            value=self.action_data.encoder_frequency_timeout,
            show_zero=True,
            callback=self._handle_timeout_changed,
            tooltip="Time after last pulse to reset acceleration",
        )
        w2.extend(["Timeout (ms):", self.timeout_widget])

        grids = []
        for w in widgets:
            grid = getGridContainer(w, widget_only=True)
            container_layout.addWidget(grid)
            grids.append(grid)
        synchronize_grids(grids)

        return container

    def _handle_encoder_direction_changed(self, widget, checked):
        if checked:
            self.action_data.encoder_direction = widget.data

    def _handle_encoder_mode_changed(self, widget, checked):
        if checked:
            self.action_data.encoder_mode = widget.data
            self._update_ui()

    def _handle_spring_timeout_changed(self, value):
        self.action_data.encoder_spring_timeout = value

    def _handle_start_frequency_changed(self, value):
        self.action_data.encoder_accel_start_hz = value

    def _handle_full_frequency_changed(self, value):
        self.action_data.encoder_accel_full_hz = value

    def _handle_curve_power_changed(self, value):
        self.action_data.encoder_accel_curve = value

    def _handle_min_step_changed(self, value):
        self.action_data.encoder_min_step = value

    def _handle_max_step_changed(self, value):
        self.action_data.encoder_max_step = value

    def _handle_timeout_changed(self, value):
        self.action_data.encoder_frequency_timeout = value

    def _create_tick_visualizer(self):
        container = QtWidgets.QWidget()
        container_layout = QtWidgets.QVBoxLayout(container)
        container_layout.addWidget(QtWidgets.QLabel("Stepped (tick) Mode Configuration:"))

        self.target_step_widget_map = {}  # map of step index to step widget ID keyed by index in the step list

        self.step_value_container_widget = QtWidgets.QWidget()
        self.step_value_container_layout = QtWidgets.QHBoxLayout(self.step_value_container_widget)

        self.step_start_index_widget = QIntLineEdit(tooltip="Choose a step preset for the initial axis value")

        start_index_container = getHContainer(
            ["Start Index:", self.step_start_index_widget, "||"],
            widget_only=True,
        )

        self.step_count_widget = QIntLineEdit()
        self.step_count_widget.setRange(0, 100)
        self.step_count_widget.valueChanged.connect(self._step_count_changed)
        self.step_start_value_widget = QFloatLineEdit()
        self.step_start_value_widget.setReadOnly(True)
        value = self.action_data.target_step_list[self.action_data.target_step_start_index]
        self.step_start_value_widget.setValue(value)

        direction = self.action_data.target_step_direction
        self.step_direction_up_widget = QDataRadioButton("Up", data=1)
        self.step_direction_up_widget.setChecked(direction == 1)
        self.step_direction_up_widget.clicked.connect(self._step_direction_changed)

        self.step_direction_down_widget = QDataRadioButton("Down", data=-1)
        self.step_direction_down_widget.setChecked(direction == -1)
        self.step_direction_down_widget.clicked.connect(self._step_direction_changed)

        self.step_direction_widget = getHContainer(
            [self.step_direction_up_widget, self.step_direction_down_widget],
            "Step direction:",
            min_height=self.container_height,
            widget_only=True,
        )

        self.step_start_index_widget.setRange(1, 100)
        self.step_start_index_widget.valueChanged.connect(self._step_start_index_changed)

        self.step_list_widget = QDataLineEdit()
        self.step_list_widget.lostFocus.connect(self._step_list_changed)

        self.add_step_widget = QDataPushButton("Add Step", callback=self._add_step, tooltip="Adds a new step")
        self.add_multiple_steps_widget = QDataPushButton("Presets...", callback=self._pick_preset_clicked, tooltip="Set steps from a preset")

        self.slider_widget = QSliderWidget(object_name=f"Slider for VjoyWidget: {self.action_data.input_display_name}")
        self.slider_widget.setRange(-1, 1)
        self.slider_widget.setReadOnly(True)
        self.slider_widget.setDrawHandles(False)
        self.slider_widget.setMinimumWidth(200)
        self.slider_widget.setMarkerVisible(False)

        self.normalize_widget = QDataPushButton("Normalize", callback=self._normalize_steps, tooltip="Normalizes steps to be evenly spaced")

        self.low_progression_widget = QDataPushButton(
            "Low", callback=self._low_progression_steps, tooltip="Steps follow a linear progression from the low range.  Most steps are in the lower half."
        )

        self.high_progression_widget = QDataPushButton(
            "High", callback=self._high_progression_steps, tooltip="Steps follow a linear progression from the high range.  Most steps are in the higher half."
        )

        self.cubic_progression_low_widget = QDataPushButton(
            "Geometric Low", callback=self._geometric_progression_steps_low, tooltip="Steps follow a geometric (log) progression."
        )

        self.cubic_progression_high_widget = QDataPushButton(
            "Geometric High", callback=self._geometric_progression_steps_high, tooltip="Steps follow a geometric (log) progression."
        )

        self.cubic_progression_center_widget = QDataPushButton("Cubic Center", callback=self._cubic_steps_center, tooltip="Steps follow a cubic progression.")

        # self.step_value_container_layout.addWidget(self.grab_widget)
        self.step_value_container_layout.addWidget(self.add_step_widget)
        self.step_value_container_layout.addWidget(self.add_multiple_steps_widget)
        self.step_value_container_layout.addWidget(QDataLabel("Use step preset:", tooltip="Choose a step preset for the initial axis value"))
        self.step_value_container_layout.addWidget(start_index_container)

        self.step_value_container_layout.addWidget(QtWidgets.QLabel("Preset value:"))
        self.step_value_container_layout.addWidget(self.step_start_value_widget)
        self.step_value_container_layout.addWidget(QtWidgets.QLabel("Steps:"))
        self.step_value_container_layout.addWidget(self.step_count_widget)
        self.step_value_container_layout.addWidget(self.step_direction_widget)

        self.step_value_container_layout.addStretch()

        self.distribute_curve_steps_widget = QDataPushButton(
            "Distribute by Curve",
            callback=self._distribute_curve_steps,
            tooltip="Keep the step count and range, with closer spacing where the output curve is flatter",
        )
        widgets = [
            "Distribution:",
            self.normalize_widget,
            self.high_progression_widget,
            self.low_progression_widget,
            self.cubic_progression_low_widget,
            self.cubic_progression_high_widget,
            self.cubic_progression_center_widget,
            *self._create_output_curve_controls(),
            self.distribute_curve_steps_widget,
        ]

        self.progression_container_widget = getHContainer(widgets, widget_only=True)

        # ticks for stepped mode
        self.step_widget_container = QtWidgets.QWidget()
        self.step_widget_layout = QtWidgets.QGridLayout(self.step_widget_container)
        self.step_widget_layout.addWidget(QtWidgets.QWidget(), 0, 6)
        self.step_widget_layout.setColumnStretch(6, 2)

        widgets = [
            self.slider_widget,
            self.step_value_container_widget,
            self.step_widget_container,
            self.progression_container_widget,
        ]

        self.container_ticks_widget = getVContainer(widgets, widget_only=True)
        container_layout.addWidget(self.container_ticks_widget)
        container_layout.addStretch()

        return container

    def _create_velocity_visualizer(self):
        # velocity visualizer

        container = QtWidgets.QWidget()
        container_layout = QtWidgets.QVBoxLayout(container)
        container_layout.addWidget(QHorizontalLine())
        container_layout.addWidget(QtWidgets.QLabel("Velocity Mode Configuration:"))

        widgets = []

        widget = QDelayWidget(
            value=self.action_data.pulse_delay,
            label="Update Interval (ms):",
            tooltip="Pulse interval in milliseconds",
            callback=self._pulse_value_changed,
        )

        widgets.append(widget)

        widget = QFloatLineEdit(
            value=self.action_data._target_step_velocity,
            callback=self._handle_step_velocity_changed,
        )

        widget = getHContainer(
            widget,
            "Rate of change:",
            widget_only=True,
            tooltip="Rate of change (velocity) per second, determines the rate of change while the input is pressed",
        )

        widgets.append(widget)

        widget = QFloatLineEdit(
            value=self.action_data._target_step_acceleration,
            callback=self._handle_step_acceleration_changed,
        )

        widget = getHContainer(
            widget,
            "Acceleration:",
            widget_only=True,
            tooltip="Velocity rate of change (acceleration) per second, set to 0 for linear",
        )

        widgets.append(widget)

        self.container_linear_timings = getVContainer(widgets, widget_only=True)

        container_layout.addWidget(self.container_linear_timings)

        container_layout.addStretch()

        return container

    def _latched_input_type_changed(self, widget, checked):
        if checked:
            self.action_data.stepped_momentary = None
            self.action_data.latched_input_type = widget.data
            self._update_latched_vizualiser()
            self._refresh_step_binding()

    def _update_latched_vizualiser(self):
        match self.action_data.latched_input_type:
            case InputType.KeyboardLatched:
                self.latched_visualizer_container.setCurrentIndex(0)
            case InputType.JoystickButton:
                self.latched_visualizer_container.setCurrentIndex(1)
                self._update_stepped_selectors()

    def _update_latched_keys(self):
        """displays latched keys for the latched input"""

        gremlin.util.clear_layout(self.key_combination_layout)

        keys = self.action_data.latched_keys
        self.key_map.clear()
        self.keys.clear()
        if keys:
            key: gremlin.keyboard.Key
            for latched_key in keys:
                for key in latched_key.getKeys():
                    assert key.name, "Invalid key provided"
                    if key not in self.keys:
                        self._add_key(key)

        else:
            self.key_combination_layout.addWidget(QWarningWidget("No input selected. Please select at least one input."))
            self.key_combination_layout.addStretch()

    def _add_key(self, key):
        """adds a key (must run on UI thread)"""
        gremlin.util.assert_ui_thread()

        widget = gremlin.ui.virtual_keyboard.QKeyWidget()
        widget.key = key
        icon = gremlin.keyboard.KeyMap.icon(key)
        name = gremlin.keyboard.KeyMap.get_name(key)
        tooltip = gremlin.keyboard.KeyMap.get_description(key)
        if icon:
            widget.setIcon(icon)
        if name:
            widget.setText(name)
        if tooltip:
            widget.setToolTip(tooltip)
        widget.keySize = 2
        widget.autoSize = True

        index = len(self.keys)
        self.key_combination_layout.insertWidget(index, widget)
        if not self.keys:
            self.key_combination_layout.addStretch()

        self.key_map[key] = widget  # remember keys created
        self.keys.append(key)

    def _handle_step_velocity_changed(self, value: float):
        self.action_data._target_step_velocity = value

    def _handle_step_acceleration_changed(self, value: float):
        self.action_data._target_step_acceleration = value

    def _handle_start_index_auto_changed(self, value: bool):
        """auto step index on start changed"""
        self.action_data.target_step_start_index = -1 if value else self.action_data.last_step_start_index
        self._update_ui()

    def get_axis_value(self, channels=False):
        """gets the current axis value - if channels enabled, returns a list of the transforms"""
        value = self.action_data.get_filtered_axis_value(channels=channels)
        return value

    def _update_start_value(self):
        """updates the start value widget repeater"""
        index = self.action_data.target_step_start_index
        value = self.action_data.target_step_list[index]
        self.step_start_value_widget.setValue(value)

    @QtCore.Slot()
    def _distribute_curve_steps(self):
        """Redistribute input positions using the slope of the output curve."""
        curve = self.action_data.curve_data
        steps = self.action_data.target_step_list
        if curve is None or len(steps) < 3:
            return

        low, high = min(steps), max(steps)
        if low >= high:
            return

        samples = np.linspace(low, high, 1025)
        outputs = np.array([curve.curve_value(float(position), apply_filter=False) for position in samples])
        if not np.isfinite(outputs).all():
            syslog.warning("VJOY REMAP: Cannot distribute steps because the output curve returned a non-finite value.")
            return

        # Samples are evenly spaced, so the change in output is proportional to the
        # local slope. Use its magnitude so falling sections work like rising ones.
        changes = np.abs(np.diff(np.clip(outputs, -1.0, 1.0)))
        average_change = changes.mean()
        if average_change > np.finfo(float).eps:
            density = 1.0 / (1.0 + changes / average_change)
            cumulative = np.concatenate(([0.0], np.cumsum(density)))
            positions = np.interp(np.linspace(0.0, cumulative[-1], len(steps)), cumulative, samples)
        else:
            positions = np.linspace(low, high, len(steps))

        self.action_data.target_step_list = positions.tolist()
        self._update_steps_ui()

    @QtCore.Slot()
    def _normalize_steps(self):
        """normalizes the steps"""
        count = len(self.action_data.target_step_list)
        if count == 0:
            return
        elif count == 2:
            data = [-1, 1]
        elif count == 1:
            data = [0]
        else:
            data = []
            interval = 2 / (count - 1)
            x = -1
            for _ in range(count):
                data.append(x)
                x += interval

        self.action_data.target_step_list = data
        self._update_steps_ui()

    @QtCore.Slot()
    def _low_progression_steps(self):
        count = len(self.action_data.target_step_list)
        if count == 0:
            return
        elif count == 2:
            data = [-1, 1]
        elif count == 1:
            data = [0]
        else:
            data = []
            interval = 1
            x = 1
            for _ in range(count):
                data.append(x)
                x -= interval
                interval /= 2
        self.action_data.target_step_list = data
        self._update_steps_ui()

    @QtCore.Slot()
    def _high_progression_steps(self):
        count = len(self.action_data.target_step_list)
        if count == 0:
            return
        elif count == 2:
            data = [-1, 1]
        elif count == 1:
            data = [0]
        else:
            data = []
            interval = 1
            x = -1
            for _ in range(count):
                data.append(x)
                x += interval
                interval /= 2
        self.action_data.target_step_list = data
        self._update_steps_ui()

    @QtCore.Slot()
    def _geometric_progression_steps_low(self):
        self._geometric_progression(False)

    @QtCore.Slot()
    def _geometric_progression_steps_high(self):
        self._geometric_progression(True)

    @QtCore.Slot()
    def _cubic_steps_center(self):
        count = len(self.action_data.target_step_list)
        x = np.linspace(-1, 1, count)
        y = x**3
        positions = y.tolist()
        self.action_data.target_step_list = positions
        self._update_steps_ui()

    def _geometric_progression(self, inverted=False):
        self._geometric_progression(inverted=inverted, target_steps=len(self.action_data.target_step_list))

    def _geometric_progression(self, inverted=False, target_steps: int | None = None):
        import numpy as np

        count = len(self.action_data.target_step_list) if target_steps is None else target_steps

        if count < 0:
            raise ValueError("target_steps must be nonnegative")
        if count == 0:
            return
        elif count == 1:
            data = [0]
        elif count == 2:
            data = [-1, 1]
        else:
            data = self._generate_geometric_progression(inverted=inverted, count=count)

        self.action_data.target_step_list = data
        self._update_steps_ui()

    def _generate_geometric_progression(self, inverted=False, count: int = 0):
        """generates a log geometric progression based on the given parameters"""
        if count > 1:
            progression = np.geomspace(1, 10, count)
            data = [
                gremlin.util.scale_to_range(
                    float(n),
                    source_min=1,
                    source_max=10,
                    invert=inverted,
                )
                for n in progression
            ]
            data.sort()
            return data
        return []

    @QtCore.Slot()
    def _grab_handler(self):
        """grab the min value from the axis position"""
        value = gremlin.joystick_handling.get_curved_axis(self.action_data.hardware_device_guid, self.action_data.hardware_input_id)
        if value not in self.action_data.target_step_list:
            self.action_data.target_step_list.append(value)
            self.action_data.target_step_list.sort()
            self._ensure_step_widgets()

    def _stepped_listen(self):
        gremlin.util.InvokeUiMethod(self._stepped_listen_ui)

    def _stepped_listen_ui(self):
        """listens for the button to use as the down step - runs on UI thread"""

        gremlin.shared_state.push_suspend_highlighting()
        button_press_dialog = InputListenerWidget(
            event_types=[InputType.JoystickButton, InputType.JoystickHat],
            filter_func=self._is_stepped_latch_input,
        )
        self._stepped_listen_dialog = button_press_dialog

        button_press_dialog.item_selected.connect(self._update_button)
        button_press_dialog.closed.connect(self._stepped_listen_closed_cb)

        # Display the dialog centered in the middle of the UI
        root = self
        while root.parent():
            root = root.parent()
        geom = root.geometry()

        button_press_dialog.setGeometry(
            int(geom.x() + geom.width() / 2 - 150),
            int(geom.y() + geom.height() / 2 - 75),
            300,
            150,
        )
        button_press_dialog.show()

    def _stepped_listen_closed_cb(self, accepted: bool):
        """called when the button listen dialog is closed"""
        self._stepped_listen_dialog = None
        gremlin.shared_state.pop_suspend_highlighting()

    def _current_latched_keys(self):
        latched_keys = self.action_data.latched_keys
        return latched_keys[0].getKeys() if latched_keys else []

    def _set_latched_keys(self, keys):
        self.action_data.stepped_momentary = None
        self.action_data.setKeys(keys)
        self._update_latched_keys()
        self._refresh_step_binding()

    def _update_button(self, event: gremlin.event_handler.Event):
        gremlin.util.InvokeUiMethod(self._update_button_ui, event)

    def _is_stepped_latch_input(self, event: gremlin.event_handler.Event) -> bool:
        inputs = self.stepped_input_map.get(event.device_id, {})
        return event.identifier in inputs.get(event.event_type, ())

    def _update_button_ui(self, event: gremlin.event_handler.Event):
        """Store the captured reverse input before refreshing the selectors."""
        if not self._is_stepped_latch_input(event):
            return
        self.action_data.stepped_momentary = None

        self.action_data.stepped_device_id = event.device_id
        self.action_data.stepped_input_type = event.event_type
        self.action_data.stepped_input_id = event.identifier
        self._refresh_step_binding()
        if event.event_type == InputType.JoystickHat:
            self.action_data.stepped_hat_direction = event.value
        self._update_stepped_selectors()

    @QtCore.Slot()
    def _stepped_device_changed_cb(self, device_id):
        self.action_data.stepped_momentary = None
        self.action_data.stepped_device_id = device_id
        self._update_stepped_selectors()
        self._refresh_step_binding()

    def _update_stepped_selectors(self):
        device_id = self.action_data.stepped_device_id
        device_widget = self.stepped_selector_device_widget
        type_widget = self.stepped_selector_input_type_widget
        input_widget = self.stepped_selector_input_widget
        choices = self.stepped_input_map.get(device_id, {})
        input_types = [(label, kind) for label, kind in (("Button", InputType.JoystickButton), ("Hat", InputType.JoystickHat)) if choices.get(kind)]

        with QtCore.QSignalBlocker(device_widget), QtCore.QSignalBlocker(type_widget), QtCore.QSignalBlocker(input_widget):
            device_widget.setCurrentIndex(device_widget.findData(device_id))
            type_widget.clear()
            input_widget.clear()
            for label, input_type in input_types:
                type_widget.addItem(label, input_type)
            if input_types:
                type_index = max(0, type_widget.findData(self.action_data.stepped_input_type))
                type_widget.setCurrentIndex(type_index)
                label, input_type = input_types[type_index]
                self.action_data.stepped_input_type = input_type
                for input_id in choices[input_type]:
                    input_widget.addItem(f"{label} {input_id}", input_id)
                input_widget.setCurrentIndex(max(0, input_widget.findData(self.action_data.stepped_input_id)))
                self.action_data.stepped_input_id = input_widget.currentData()

        hat_selected = type_widget.currentData() == InputType.JoystickHat
        self.stepped_hat_container.setVisible(hat_selected)
        if hat_selected:
            self.stepped_direction_widget.setValue(self.action_data.stepped_hat_direction)

    @QtCore.Slot()
    def _stepped_input_changed_cb(self, input_id):
        self.action_data.stepped_momentary = None
        self.action_data.stepped_input_id = input_id
        self._refresh_step_binding()

    def _stepped_input_type_changed_cb(self, input_type):
        self.action_data.stepped_momentary = None
        self.action_data.stepped_input_type = input_type
        self._update_stepped_selectors()
        self._refresh_step_binding()

    def load_actions_from_input_type(self):
        """occurs when the type of input is changed"""
        with QtCore.QSignalBlocker(self.cb_action_list):
            self.cb_action_list.clear()
            input_type = self.action_data.get_input_type()

            actions = ()
            if input_type == InputType.JoystickAxis:
                actions = (
                    VjoyAction.VJoyAxis,
                    VjoyAction.VJoyAxisToButton,
                    VjoyAction.VJoyAxisToHat,
                    VjoyAction.VJoyMergeAxis,
                )

            elif self.action_data.input_is_button() or input_type == InputType.JoystickButton:
                # various button modes
                actions = (
                    VjoyAction.VJoyButton,  # hold button
                    VjoyAction.VJoyButtonInverted,  # invert button
                    VjoyAction.VJoyButtonPress,  # press button
                    VjoyAction.VJoyButtonRelease,  # release button
                    VjoyAction.VJoyPulse,  # pulse button
                    VjoyAction.VJoyToggle,  # toggle button
                    VjoyAction.VJoyHat,  # hold hat
                    VjoyAction.VJoyHatPress,  # press hat
                    VjoyAction.VJoyHatPulse,  # pulse hat
                    VjoyAction.VJoyInvertAxis,  # invert axis
                    VjoyAction.VJoySetAxis,  # set axis
                    VjoyAction.VJoyBumpAxis,
                    VjoyAction.VJoySetAxisStepped,  # stepped axis
                    VjoyAction.VJoyRangeAxis,  # range axis
                    VjoyAction.VJoyMergeAxis,  # merge axis
                    VjoyAction.VJoyEnableLocalOnly,
                    VjoyAction.VJoyEnableRemoteOnly,
                    VjoyAction.VJoyEnableLocal,
                    VjoyAction.VJoyEnableRemote,
                    VjoyAction.VJoyEnableLocalAndRemote,
                    VjoyAction.VJoyDisableLocal,
                    VjoyAction.VJoyDisableRemote,
                    VjoyAction.VJoyToggleRemote,
                    VjoyAction.VJoyEnablePairedRemote,
                    VjoyAction.VJoyDisablePairedRemote,
                )

            elif self.action_data.input_type == InputType.JoystickHat:
                # hat actions
                actions = [VjoyAction.VJoyHat, VjoyAction.VJoyHatToButton]

            else:
                syslog.warning(f"VJOYREMAP: don't know what actions to load for input type: {input_type} {input_type.name}")

            for action in actions:
                self.cb_action_list.addItem(VjoyAction.to_name(action), action)

    def _handle_virtual_device_input_changed(self, index: int):
        """occurs when the vjoy output device is changed"""
        with QtCore.QSignalBlocker(self.virtual_device_selector_widget):
            device = self.virtual_device_selector_widget.itemData(index)
            self.failover_widget.refresh()
            self.action_data.virtual_device = device
            self._update_device_input_list()
            self._update_hat_mapping()
            self.notify_device_changed()

            # update warning if the device is disconnected

            connected = device.connected if device else False
            if connected:
                self.setWarning(None)
            else:
                if device:
                    self.setWarning(f"Warning: Device VJOY [{device.virtual_id}] is not currently connected.")
                else:
                    self.setWarning("Warning: Device is not currently connected.")

            self._update_ui()

    def _handle_virtual_output_changed(self, index: int):
        """occurs when the vjoy output input ID is changed"""
        self._update_jump_output_button()
        if index == -1:
            return
        if self.virtual_output_selector_widget.count():
            # ignore if there are no outputs
            with QtCore.QSignalBlocker(self.virtual_output_selector_widget):
                if (
                    self.action_data.action_mode
                    in (
                        VjoyAction.VJoyHat,
                        VjoyAction.VJoyHatPress,
                        VjoyAction.VJoyHatPulse,
                    )
                    and self.action_data.get_input_type() != InputType.JoystickHat
                ):
                    # hat output - grab the hat positions
                    input_id = self.virtual_output_selector_widget.itemData(index)
                    self.action_data.set_input_id(input_id)
                    position = self.cb_hat_selector.currentData()
                    self.action_data.vjoy_hat_position = position
                    return_position = self.cb_hat_return_selector.currentData()
                    self.action_data.vjoy_hat_return_position = return_position
                else:
                    # mark the old button as unused
                    if VjoyAction.is_button_action(self.action_data.action_mode):
                        self._update_button_state(self.action_data.vjoy_input_id, False)
                        input_id = self.virtual_output_selector_widget.itemData(index)
                        self.action_data.set_input_id(input_id)
                        self._update_button_state(input_id, True)
                    else:
                        input_id = self.virtual_output_selector_widget.itemData(index)
                        self.action_data.set_input_id(input_id)

                if self.is_button_mode:
                    self.select_button(self.action_data.virtual_id, input_id)

                # self._populate_grid(self.action_data.vjoy_id, input_id)
                self.notify_device_changed()

    def _can_jump_to_output(self, input_type, input_id):
        ui = gremlin.shared_state.ui
        device = self.action_data.virtual_device
        if not input_id or ui is None or device is None or ui.getTabIndexForDevice(device.device_guid) < 0:
            return False
        if device.device_type == DeviceType.Loopback:
            loopback = joystick_handling.active_loopback()
            return loopback is not None and input_id in loopback.controls.get(input_type, {})
        return True

    def _update_jump_output_button(self):
        input_id = self.virtual_output_selector_widget.currentData()
        self._jump_output_button.setEnabled(self._can_jump_to_output(self._output_input_type(), input_id))

    @QtCore.Slot()
    def _refresh_loopback_outputs(self):
        device = self.action_data.virtual_device
        if self._ui_loaded and device is not None and device.device_type == DeviceType.Loopback:
            self._update_device_input_list()
            self._update_hat_mapping()
            self._update_jump_output_button()

    def _output_input_type(self):
        action = self.action_data.action_mode
        if VjoyAction.is_axis_action(action) or action == VjoyAction.VJoySetAxisStepped:
            return InputType.JoystickAxis
        if VjoyAction.is_hat_action(action) and action != VjoyAction.VJoyHatToButton:
            return InputType.JoystickHat
        return InputType.JoystickButton

    def _jump_to_selected_output(self):
        self._jump_to_output(self._output_input_type(), self.virtual_output_selector_widget.currentData())

    def _jump_to_output(self, input_type, input_id):
        if self._can_jump_to_output(input_type, input_id):
            gremlin.event_handler.EventListener().select_input.emit(
                self.action_data.virtual_device_guid, input_type, input_id, True, True, False, {"reveal_input": True}
            )

    def _handle_hat_selector_changed(self, index: int):
        """occurs when hat is changed"""
        position = self.cb_hat_selector.itemData(index)
        self.action_data.vjoy_hat_position = position

    def _handle_hat_return_selector_changed(self, index: int):
        """occurs when hat is changed"""
        position = self.cb_hat_return_selector.itemData(index)
        self.action_data.vjoy_hat_return_position = position

    def _handle_tag_callback(self, action: VjoyRemap, extra_data: dict):
        if action.virtual_id == self.action_data.virtual_id:
            # same vjoy device
            input_type = (
                action._get_input_type() if hasattr(action, "_get_input_type") else action.input_type if hasattr(action, "input_type") else None
            )  # ignore
            if input_type == self._output_input_type():
                match input_type:
                    case InputType.JoystickAxis:
                        extra_data["axis"][action.vjoy_input_id] = True
                    case InputType.JoystickButton:
                        extra_data["buttons"][action.vjoy_input_id] = True
                    case InputType.JoystickHat:
                        extra_data["hats"][getattr(action, "vjoy_hat_id", action.vjoy_input_id)] = True

        return True

    def _handle_next_unused(self, widget):
        """picks the next available button in the profile"""
        profile = gremlin.shared_state.current_profile
        extra_data = {"buttons": {}, "axis": {}, "hats": {}}
        tag_list = ["vjoyremap", "remap"]  # grab new and legacy actions
        profile.filter_actions(tag_list, self._handle_tag_callback, extra_data)
        input_type = self._output_input_type()

        used_list = None
        device = self.action_data.virtual_device
        if device is None:
            syslog.error("VJOY REMAP: unable to locate VJOY device")
            return
        match input_type:
            case InputType.JoystickAxis:
                used_list = list(extra_data["axis"].keys())
                valid_list = list(device.axis_id_map.keys())
            case InputType.JoystickButton:
                used_list = list(extra_data["buttons"].keys())
                valid_list = list(device.get_button_input_ids())
            case InputType.JoystickHat:
                used_list = list(extra_data["hats"].keys())
                valid_list = list(device.get_hat_input_ids())
            case _:
                syslog.warning(f"VJOY REMAP: unsupported next unused selection for input type [{input_type}]")
                return

        if valid_list:
            # device has the required outputs
            next_unused = valid_list[0]
            if used_list:
                # remove the used items from the unused list
                unused_list = list(set(valid_list) - set(used_list))
                if unused_list:
                    next_unused = unused_list[0]

            # find the entry in the drop down and select
            index = self.virtual_output_selector_widget.findData(next_unused)
            if index != -1:
                self.virtual_output_selector_widget.setCurrentIndex(index)
                if VjoyAction.is_button_action(self.action_data.action_mode):
                    self._update_button_state(next_unused, True)

    def refresh_grid(self):
        """refreshes the grid"""
        if VjoyAction.is_button_action(self.action_data.action_mode):
            gremlin.util.InvokeUiMethod(self._refresh_grid_ui)  # ensure on UI thread

    def _refresh_grid_ui(self):
        if self.grid_visible_widget is None or not Shiboken.isValid(self.grid_visible_widget):
            return

        with QtCore.QSignalBlocker(self.grid_visible_widget):
            self.grid_visible_widget.setChecked(self.action_data.grid_visible)

        self._populate_grid()
        self._update_ui()

    def notify_device_changed(self):
        state = gremlin.joystick_handling.VirtualDeviceUsageState()
        el = gremlin.event_handler.EventListener()
        event = gremlin.event_handler.DeviceChangeEvent()
        event.device_guid = state._active_device_guid
        event.device_name = state._active_device_name
        event.device_input_type = self.action_data.input_type
        event.device_input_id = state._active_device_input_id
        event.vjoy_id = self.action_data.virtual_id
        event.vjoy_input_id = self.action_data.vjoy_input_id
        event.source = self.action_data
        el.profile_device_changed.emit(event)
        el.icon_changed.emit(event)

        self._update_info()

    def _update_button_state(self, input_id, state: bool):
        """send a state update to the button usage tracker"""
        self.action_data.set_button_used(input_id, state)

    def _update_device_input_list(self):
        """loads a list of valid outputs for the current vjoy device based on the mode"""
        with QtCore.QSignalBlocker(self.virtual_output_selector_widget):
            self.virtual_output_selector_widget.clear()
            if not self.virtual_device_selector_widget.count():
                self.setWarning("No virtual output devices are currently available.")
                return
            input_type = self._get_selector_input_type()
            action_mode = self.action_data.action_mode

            self.setWarning(None)  # clear any warnings

            if self.action_data.virtual_device is None:
                self.action_data.refresh_virtual_inputs()
                if self.action_data.virtual_device is None:
                    self.setWarning(f"Virtual configuration has changed and GremlinEx is unable to find requested Vjoy device [{self.action_data.virtual_id}]")
                    return

            if not self.action_data.virtual_device.connected:
                self.setWarning(f"Virtual device [{self.action_data.virtual_id}] is not currently connected or available.")

            device = self.action_data.virtual_device
            if action_mode in (
                VjoyAction.VJoySetAxis,
                VjoyAction.VJoyBumpAxis,
                VjoyAction.VJoySetAxisStepped,
                VjoyAction.VJoyRangeAxis,
                VjoyAction.VJoyAxis,
                VjoyAction.VJoyInvertAxis,
                VjoyAction.VJoyMergeAxis,
            ):
                axis_ids = range(1, device.axis_count + 1)
                if device.device_type == DeviceType.Loopback or (action_mode == VjoyAction.VJoyBumpAxis and device.axis_id_map):
                    axis_ids = device.axis_id_map
                for id in axis_ids:
                    axis_name = device.axis_names[id] if device.device_type == DeviceType.Loopback else device.get_axis_name(id)
                    if device.device_type != DeviceType.Loopback and not axis_name.lower().startswith("axis"):
                        axis_name = f"Axis {axis_name}"
                    self.virtual_output_selector_widget.addItem(f"{axis_name}", id)

                output_index = self.virtual_output_selector_widget.findData(self.action_data.vjoy_input_id)
                if output_index != -1 or device.device_type == DeviceType.Loopback:
                    self.virtual_output_selector_widget.setCurrentIndex(output_index)

            elif input_type in VJoyRemapWidget.input_type_buttons or action_mode in (VjoyAction.VJoyAxisToButton, VjoyAction.VJoyHatToButton):
                if action_mode in (
                    VjoyAction.VJoyButton,
                    VjoyAction.VJoyButtonInverted,
                    VjoyAction.VJoyButtonPress,
                    VjoyAction.VJoyButtonRelease,
                    VjoyAction.VJoyPulse,
                    VjoyAction.VJoyToggle,
                    VjoyAction.VJoyAxisToButton,
                    VjoyAction.VJoyHatToButton,
                ):
                    button_ids = device.get_button_input_ids()
                    for id in button_ids:
                        self.virtual_output_selector_widget.addItem(device.get_button_name(id), id)
                    input_id = self.action_data.vjoy_input_id

                    index = self._get_output_index()
                    if index != -1:
                        with QtCore.QSignalBlocker(self.virtual_output_selector_widget):
                            self.virtual_output_selector_widget.setCurrentIndex(index)
                            self._update_button_state(input_id, True)

                    if input_id not in button_ids:
                        if device.device_type == DeviceType.Loopback:
                            self.virtual_output_selector_widget.setCurrentIndex(-1)
                        self.setWarning(f"VJOY configuration has changed and GremlinEx is unable to find the requested Vjoy button # {input_id}")
                        return
                elif action_mode in (
                    VjoyAction.VJoyHat,
                    VjoyAction.VJoyHatPress,
                    VjoyAction.VJoyHatPulse,
                ):
                    # map to hat
                    hat_ids = device.get_hat_input_ids()
                    icon_map = vjoy.vjoy.Hat.getEightDirectionsIconMap()
                    name_map = vjoy.vjoy.Hat.getEightDirectionsNameMap()

                    with QtCore.QSignalBlocker(self.virtual_output_selector_widget):
                        for hat_id in hat_ids:
                            self.virtual_output_selector_widget.addItem(device.get_hat_input_name(hat_id), hat_id)

                        # hat key
                        index = self._get_output_index()
                        if index != -1 or device.device_type == DeviceType.Loopback:
                            with QtCore.QSignalBlocker(self.virtual_output_selector_widget):
                                self.virtual_output_selector_widget.setCurrentIndex(index)

                    # hat position selectors
                    with QtCore.QSignalBlocker(self.cb_hat_selector), QtCore.QSignalBlocker(self.cb_hat_return_selector):
                        self.cb_hat_selector.clear()
                        self.cb_hat_return_selector.clear()
                        hat_position_index = -1
                        hat_return_index = -1
                        for i, position in enumerate(name_map.keys()):
                            icon_name = icon_map[position]
                            icon = gremlin.util.load_icon(icon_name)
                            self.cb_hat_selector.addItem(icon, name_map[position], position)
                            self.cb_hat_return_selector.addItem(icon, name_map[position], position)
                            if position == self.action_data.vjoy_hat_position:
                                hat_position_index = i
                            if position == self.action_data.vjoy_hat_return_position:
                                hat_return_index = i

                            # hat position key
                            if hat_position_index != -1:
                                self.cb_hat_selector.setCurrentIndex(hat_position_index)

                            # hat return position key
                            if hat_return_index != -1:
                                self.cb_hat_return_selector.setCurrentIndex(hat_return_index)

                    input_id = self.action_data.vjoy_hat_id
                    if input_id not in hat_ids:
                        self.setWarning(f"VJOY configuration has changed and GremlinEx is unable to find the requested Vjoy hat # {input_id}")
                        return

            elif input_type == InputType.JoystickHat or action_mode == VjoyAction.VJoyAxisToHat:
                hat_ids = device.get_hat_input_ids()
                with QtCore.QSignalBlocker(self.virtual_output_selector_widget):
                    for hat_id in hat_ids:
                        self.virtual_output_selector_widget.addItem(device.get_hat_input_name(hat_id), hat_id)
                    hat_index = self.virtual_output_selector_widget.findData(self.action_data.vjoy_hat_id)
                    if hat_index != -1 or device.device_type == DeviceType.Loopback:
                        self.virtual_output_selector_widget.setCurrentIndex(hat_index)
                input_id = self.action_data.vjoy_hat_id
                if input_id not in hat_ids:
                    self.setWarning(f"VJOY configuration has changed and GremlinEx is unable to find the requested Vjoy hat # {input_id}")
                    return

    def _get_output_index(self):
        if self.action_data.action_mode in (
            VjoyAction.VJoyAxisToHat,
            VjoyAction.VJoyHat,
            VjoyAction.VJoyHatPress,
            VjoyAction.VJoyHatPulse,
        ):
            index = self.virtual_output_selector_widget.findData(self.action_data.vjoy_hat_id)
        else:
            index = self.virtual_output_selector_widget.findData(self.action_data.vjoy_input_id)
        return index

    @QtCore.Slot(float)
    def _target_value_changed(self, value):
        """called when the value box changes"""
        if value.isnumeric():
            value = float(value)
            self.action_data.target_value = value
            self.target_value_valid = True
        else:
            self.target_value_valid = False

    @QtCore.Slot(bool)
    def _target_relative_changed(self, checked: bool):
        self.action_data.target_is_relative = checked

    @QtCore.Slot(bool)
    def _handle_target_use_last_changed(self, checked: bool):
        self.action_data.target_use_last = checked
        self._update_ui()

    def _handle_fixed_pid_changed(self, checked: bool):
        self.action_data.fixed_pid_enabled = checked
        self._update_ui()

    def _update_pid_settings_ui(self):
        """updates the PID settings and if needed creates the PID parameters visualization widget"""
        action = self.action_data.action_mode
        step_mode = self.action_data.step_mode
        fixed = action == VjoyAction.VJoySetAxis and not self.action_data.target_use_last  # used in the set value mode
        self.fixed_pid_checkbox.setVisible(fixed)
        fixed_pid = fixed and self.action_data.fixed_pid_enabled
        stepped_pid = action == VjoyAction.VJoySetAxisStepped and step_mode in (StepMode.PID, StepMode.SteppedPID)  # used in the stepped axis mode
        visible = fixed_pid or stepped_pid
        if visible:
            if self.pid_settings_container is None:
                self.pid_settings_widget = PIDSettingsWidget(self.action_data)
                self.pid_settings_container = getHContainer([self.pid_settings_widget, "||"], widget_only=True)
            if stepped_pid:
                if self._step_content_layout.indexOf(self.pid_settings_container) == -1:
                    self._step_content_layout.addWidget(self.pid_settings_container)
            elif self.main_layout.indexOf(self.pid_settings_container) == -1:
                index = self.main_layout.indexOf(self.step_container)
                self.main_layout.insertWidget(index + 1, self.pid_settings_container)
            self.pid_settings_widget.set_mode(fixed=fixed_pid, incremental=stepped_pid and step_mode == StepMode.PID)
        if self.pid_settings_container is not None:
            self.pid_settings_container.setVisible(visible)

    def _update_ui(self):
        """updates ui based on the current action requested to show/hide needed components"""
        if not Shiboken.isValid(self):
            return

        if not self._ui_loaded:
            return

        action_data = self.action_data

        action = action_data.action_mode
        input_type = action_data.input_type

        axis_visible = False
        pulse_visible = False
        repeat_visible = self.action_data.pulse_repeat

        sync_on_start_visible = False
        grid_visible = False
        show_grid_visible = True
        output_range_visible = False
        button_range_visible = False
        output_mode_visible = False  # output mode for button output
        output_curve_visible = False
        options_visible = False

        override_visible = False
        relative_visible = False

        hat_visible = False
        hat_position_visible = False
        hat_return_position_visible = False
        input_selector_visible = True

        _exec_on_release_visible = False
        paired_visible = False
        merge_visible = False

        reverse_visible = False

        set_target_visible = False
        relative_target_visible = False
        default_target_visible = False
        repeater_visible = False

        self.chkb_auto_release_widget.setVisible(
            input_type
            in (
                InputType.KeyboardLatched,
                InputType.Keyboard,
                InputType.Midi,
                InputType.OpenSoundControl,
            )
        )

        is_axis = self.action_data.input_is_axis()  # input_type == InputType.JoystickAxis

        radial = action == VjoyAction.VJoyAxisToHat
        if radial and self.radial_widget is None:
            self._create_radial_widget()
        if self.radial_widget is not None:
            self.radial_widget.setVisible(radial)

        if radial:
            show_grid_visible = repeat_visible = False
        elif is_axis:
            grid_visible = action == VjoyAction.VJoyAxisToButton

            button_range_visible = action == VjoyAction.VJoyAxisToButton
            pulse_visible = self.action_data.button_mode == ButtonOutputMode.Pulse

            axis_visible = not (grid_visible or output_range_visible)  # or hardware_widget_visible)
            merge_visible = action == VjoyAction.VJoyMergeAxis and axis_visible
            reverse_visible = True
            relative_visible = self.action_data.axis_mode == "relative"
            if relative_visible:
                relative_target_visible = self.action_data.use_relative_value
                default_target_visible = not relative_target_visible

            output_curve_visible = action in (
                VjoyAction.VJoyAxis,
                VjoyAction.VJoyMergeAxis,
                VjoyAction.VJoyRangeAxis,
            )

            # start_value_enabled = not self.action_data.sync_on_start

            sync_on_start_visible = action == VjoyAction.VJoyAxis

            if action == VjoyAction.VJoyMergeAxis and self.merge_clear_widget is not None:
                # can clear if more than one merge axis defined
                self.merge_clear_widget.setEnabled(len(self.action_data._merge_data) > 1)

            repeater_visible = True

        elif input_type in VJoyRemapWidget.input_type_buttons:
            output_range_visible = action == VjoyAction.VJoyRangeAxis
            sync_on_start_visible = True
            pulse_visible = action in (VjoyAction.VJoyPulse, VjoyAction.VJoyHatPulse)

            if action in (
                VjoyAction.VJoyPulse,
                VjoyAction.VJoyButtonPress,
                VjoyAction.VJoyToggle,
                VjoyAction.VJoyButtonRelease,
                VjoyAction.VJoyButton,
            ):
                grid_visible = True
                # _start_visible = True
            paired_visible = action == VjoyAction.VJoyButtonPress
            # _exec_on_release_visible = action_data.input_type in VJoyRemapWidget.input_type_buttons
            options_visible = True

            hat_position_visible = action in (
                VjoyAction.VJoyHat,
                VjoyAction.VJoyHatPress,
                VjoyAction.VJoyHatPulse,
            )
            hat_return_position_visible = action in (
                VjoyAction.VJoyHat,
                VjoyAction.VJoyHatPulse,
            )

            # if action == VjoyAction.VJoyHat:
            #     # show hat options
            #     hat_visible = True

        elif input_type == InputType.JoystickHat:
            if action == VjoyAction.VJoyHatToButton:
                grid_visible = False
                hat_visible = True
                show_grid_visible = False
            _start_visible = True
            input_selector_visible = not hat_visible
            options_visible = True

        output_selector_visible = True

        self.step_container.setVisible(self.action_data.action_mode == VjoyAction.VJoySetAxisStepped)

        match action:
            case VjoyAction.VJoyAxis:
                output_mode_visible = True
            case VjoyAction.VJoyRangeAxis:
                grid_visible = False
            # case VjoyAction.VJoyMergeAxis:
            #     output_mode_visible = True
            case VjoyAction.VJoySetAxis:
                output_range_visible = False
                output_curve_visible = True
                relative_visible = True
                output_mode_visible = True
                set_target_visible = not self.action_data.target_use_last

            case VjoyAction.VJoySetAxisStepped:
                if not self._step_ui_loaded:
                    self._create_axis_stepping_ui()

                output_range_visible = False
                grid_visible = False

                spring_timer_visible = self.action_data.encoder_mode == EncoderMode.Spring
                self.encoder_spring_container.setVisible(spring_timer_visible)

                hat_visible = self.action_data.stepped_input_type == InputType.JoystickHat
                self.stepped_hat_container.setVisible(hat_visible)

                self._update_steps_ui()

            case VjoyAction.VJoyAxisToButton:
                output_range_visible = False

                grid_visible = True

            case VjoyAction.VJoyPulse:
                pulse_visible = True

        # control actions
        output_selector_visible = action not in (
            VjoyAction.VJoyToggleRemote,
            VjoyAction.VJoyEnableRemoteOnly,
            VjoyAction.VJoyEnableLocalOnly,
            VjoyAction.VJoyDisableRemote,
            VjoyAction.VJoyDisableLocal,
            VjoyAction.VJoyEnableRemote,
            VjoyAction.VJoyEnableLocal,
            VjoyAction.VJoyEnableLocalAndRemote,
            VjoyAction.VJoyEnablePairedRemote,
            VjoyAction.VJoyDisablePairedRemote,
        )

        # absolute_visible = not relative_visible

        is_command = VjoyAction.is_command(action)
        selector_visible = not is_command

        button_to_axis_visible = action == VjoyAction.VJoySetAxis

        grid_visible = grid_visible and self.action_data.grid_visible

        if grid_visible and not self.button_grid_widget:
            self._create_grid_widgets()

        self.grid_visible_widget.setVisible(show_grid_visible)

        if self.button_grid_widget:
            # hide/show the grid in the stack widget
            self.button_grid_stack_widget.setCurrentIndex(1 if grid_visible else 0)

        if self.container_axis_widget:
            self.container_axis_widget.setVisible(axis_visible)

        # merge axis options
        if self._merge_enabled:
            self.container_merge_widget.setVisible(merge_visible)

        # self.hardware_input_container_widget.setVisible(hardware_widget_visible)
        self.axis_range_container_widget.setVisible(output_range_visible)
        # self.chkb_exec_on_release.setVisible(exec_on_release_visible)
        # self._execute_widget.setVisible()
        self.chkb_paired.setVisible(paired_visible)
        self.target_value_container_widget.setVisible(button_to_axis_visible)
        self.bump_axis_container.setVisible(action == VjoyAction.VJoyBumpAxis)

        self.virtual_device_label_widget.setVisible(selector_visible)
        self.virtual_device_selector_widget.setVisible(selector_visible)
        self.virtual_output_selector_widget.setVisible(selector_visible)
        self.virtual_output_label_widget.setVisible(selector_visible)

        self.is_button_mode = grid_visible

        self.action_label.setText(VjoyAction.to_description(action))

        # self.button_grid_widget.setVisible(self.action_data.grid_visible)

        if self._hat_mapping_ui_loaded:
            self.container_hat_widget.setVisible(hat_visible)

        self.virtual_output_selector_widget.setVisible(input_selector_visible)
        self.virtual_output_label_widget.setVisible(input_selector_visible)
        self._jump_output_button.setVisible(input_selector_visible and selector_visible)
        self._update_jump_output_button()

        self.button_to_axis_value_widget.setEnabled(set_target_visible)
        self._update_pid_settings_ui()

        self.container_axis_to_button_range_widget.setVisible(button_range_visible)
        self.container_button_mode_widget.setVisible(button_range_visible)
        self.container_relative_widget.setVisible(relative_visible)
        self.container_output_range_widget.setVisible(output_range_visible)
        self.container_output_curve_widget.setVisible(output_curve_visible)
        self.container_output_mode_widget.setVisible(output_mode_visible)
        self.container_reverse_widget.setVisible(reverse_visible)
        self.container_override_widget.setVisible(override_visible)
        self.container_merge_stack_widget.setVisible(merge_visible)

        self.container_pulse_widget.setVisible(pulse_visible)
        self.pulse_duration_widget.setVisible(pulse_visible)
        self.container_interval_widget.setVisible(repeat_visible)
        self.container_options_widget.setVisible(options_visible)
        if self.container_repeater_widget:
            self.container_repeater_widget.setVisible(repeater_visible)

        self.container_target_widget.setVisible(relative_target_visible)
        self.container_relative_widget.setVisible(default_target_visible)

        self.sync_on_start_widget.setVisible(sync_on_start_visible)

        self.container_output_selector_widget.setVisible(output_selector_visible)
        self.container_device_selector_widget.setVisible(output_selector_visible)
        self.show_disconnected_widget.setVisible(output_selector_visible)

        self.container_hat_selector_widget.setVisible(hat_position_visible)
        self.container_hat_return_selector_widget.setVisible(hat_return_position_visible)

        self._update_info()

    def _handle_action_mode_changed(self, index: int):
        """called when the drop down value changes"""
        with QtCore.QSignalBlocker(self.cb_action_list):
            action: VjoyAction = self.cb_action_list.itemData(index)
            match action:
                case VjoyAction.VJoySetAxisStepped:
                    # delay load axis step UI
                    self.ensureStepUi()
                case VjoyAction.VJoyHatToButton:
                    # delay load hat mapping UI
                    self.ensureHatMappingLoaded()
                case VjoyAction.VJoyMergeAxis:
                    # delay load merge mapping UI
                    self.ensureMergeMappingLoaded()

            self.action_data.action_mode = action
            self.action_data.input_id = self.action_data.get_input_id()
            self.virtual_output_selector_widget.clear()  # ensure output is refreshed
            self._update_ui()
            self._update_device_input_list()
            self._update_jump_output_button()
            self._update_merge_data()
            self._update_repeater()
            self.notify_device_changed()

    def _get_action_mode(self):
        """returns the action mode"""
        index = self.cb_action_list.currentIndex()
        action = self.cb_action_list.itemData(index)
        return action

    @QtCore.Slot(int)
    def _bump_offset_changed(self, value):
        self.action_data.bump_offset = value

    def _bump_delay_changed(self, value):
        self.action_data.bump_delay_ms = value

    def _pulse_value_changed(self, value):
        """called when the pulse value changes"""
        self.action_data.pulse_delay = value

    @QtCore.Slot(int)
    def _pulse_repeat_value_changed(self, value):
        """called when the pulse value changes"""
        if value >= 0:
            self.action_data.pulse_repeat_delay = value

    def _start_changed(self, rb):
        """called when the start mode is changed"""
        id = self.start_button_group.checkedId()
        self.action_data.button_start_value = id == 1

    def _create_pixmal(self, color):
        from PySide6.QtCore import Qt
        from PySide6.QtGui import QBrush, QColor, QPainter, QPen, QPixmap

        size = 24
        radius = 4
        pixmap = QPixmap(size, size)
        pixmap.fill(Qt.GlobalColor().transparent)
        painter = QPainter(pixmap)
        painter.setRenderHint(QPainter.Antialiasing)  # For smooth, anti-aliased edges
        pen = QPen(QColor(color))  # Blue outline, 4px thick
        brush = QBrush(QColor(color))  # Semi-transparent red fill
        painter.setPen(pen)
        painter.setBrush(brush)
        w2 = size // 2
        diameter = radius * 2
        painter.drawEllipse(w2 - radius, w2 - radius, diameter, diameter)
        painter.end()
        return pixmap

    def _create_input_grid(self):
        """create a grid of buttons for easy selection"""

        self.button_grid_stack_widget = QtWidgets.QStackedWidget()
        self.button_grid_stack_widget.addWidget(QtWidgets.QWidget())  # blank item at index 0
        self.main_layout.addWidget(self.button_grid_stack_widget)

        if self.action_data.virtual_device and self.action_data.grid_visible and not self.button_grid_widget:
            # create the widget if requested
            self._create_grid_widgets()

    def _create_grid_widgets(self):
        # creates (or recreates) the widgets for the button grid

        if not self.action_data.virtual_device:
            # no device = no buttons
            return

        button_count = self.action_data.virtual_device.button_count
        if not button_count:
            # no buttons = no grid
            return

        if not Shiboken.isValid(self.button_grid_stack_widget):
            return

        if self.button_grid_stack_widget.count() > 1:
            # delete
            self._grid_widgets.clear()
            widget = self.button_grid_stack_widget.widget(1)
            widget.hide()
            self.button_grid_stack_widget.removeWidget(widget)
            gremlin.util.delete_widget(widget)

        # add the legend
        label_used_here_widget = QtWidgets.QLabel("Used in this mapping")
        label_used_somewhere_widget = QtWidgets.QLabel("Used in the profile")
        label_unused_widget = QtWidgets.QLabel("Not used")

        used_pixmap = self._create_pixmal(Color().greenColor())
        used_elsewhere_pixmap = self._create_pixmal(Color().orangeColor())
        unused_pixmap = self._create_pixmal(Color().grayColor())  # assuming gray for not used
        icon_used_here_widget = QtWidgets.QLabel()
        icon_used_here_widget.setPixmap(used_pixmap)
        icon_used_somewhere_widget = QtWidgets.QLabel()
        icon_used_somewhere_widget.setPixmap(used_elsewhere_pixmap)
        icon_unused_widget = QtWidgets.QLabel()
        icon_unused_widget.setPixmap(unused_pixmap)
        used_here_widget = getHContainer([icon_used_here_widget, label_used_here_widget], widget_only=True)
        used_somewhere_widget = getHContainer([icon_used_somewhere_widget, label_used_somewhere_widget], widget_only=True)
        unused_widget = getHContainer([icon_unused_widget, label_unused_widget], widget_only=True)
        legend_widget = getHContainer(["Usage Map:", used_here_widget, used_somewhere_widget, unused_widget, "||"], widget_only=True)

        self.button_grid_widget = QtWidgets.QWidget()

        widgets = [legend_widget, self.button_grid_widget]
        grid_container_widget = getVContainer(widgets, widget_only=True)

        # link all radio buttons
        self.button_group = QtWidgets.QButtonGroup()
        self.button_group.buttonClicked.connect(self._select_changed)
        self.icon_map = {}

        self._last_button_id = -1

        grid = QtWidgets.QGridLayout(self.button_grid_widget)
        grid.setSpacing(2)
        self.remap_type_layout = grid

        max_col = 16
        col = 0
        row = 0

        # vjoy_id = dev.vjoy_id  # use joystick id as vjoy_id is -1 if disconnected
        # input_type = self.action_data.input_type
        css = Color().cssButtonState()

        state = gremlin.joystick_handling.VirtualDeviceUsageState()
        used_list = state.used_button_list(self.action_data.virtual_device_guid)

        for id in self.action_data.virtual_device.get_button_input_ids():
            # else:
            # use used push button
            marker = id in used_list
            used = id == self.action_data.input_id
            widget = QUsedPushButton(
                str(id), id, used=used, marker=marker, callback=self._button_clicked, checkable=True, checked=self.action_data.input_id == id
            )

            widget.setStyleSheet(css)  # apply the button state CSS
            container = getVContainer(widget, widget_only=True)
            container.setFixedSize(38, 38)
            grid.addWidget(container, row, col)
            self._grid_widgets[id] = widget
            self.button_group.addButton(widget)

            col += 1
            if col == max_col:
                row += 1
                col = 0

        # align grid left
        grid.addWidget(QtWidgets.QWidget(), 0, max_col)
        grid.setColumnStretch(max_col, 2)

        self.button_grid_stack_widget.addWidget(grid_container_widget)

    @QtCore.Slot()
    def _button_clicked(self, btn):
        """called when the button is clicked"""
        button_id = btn.data
        vjoy_id = self.action_data.virtual_id
        self.select_button(vjoy_id, button_id)

    @QtCore.Slot(bool)
    def _grid_visible_cb(self, visible):
        _el = gremlin.event_handler.EventListener()
        self.action_data.grid_visible = visible
        self._update_ui()

    def _grid_visible_changed(self, visible):
        gremlin.util.InvokeUiMethod(self._grid_visible_changed_ui, visible)  # ensure on UI thread

    def _grid_visible_changed_ui(self, visible):
        """global grid visible change event"""
        if not Shiboken.isValid(self):
            return

        with QtCore.QSignalBlocker(self.grid_visible_widget):
            self.grid_visible_widget.setChecked(visible)

        self._populate_grid()

    @QtCore.Slot()
    def _grid_button_clicked(self):
        sender = self.sender()
        vjoy_id = sender.vjoy_id
        input_type = sender.input_type
        vjoy_input_id = sender.vjoy_input_id

        popup = GridPopupWindow(vjoy_id, input_type, vjoy_input_id)
        popup.exec()

    def select_button(self, vjoy_id, button_id, emit=False):
        """selects a button"""

        if self._last_button_id == button_id:
            return  # already selected

        config = gremlin.config.Configuration()
        verbose = config.verbose_mode_vjoy and config.verbose_mode_extra

        # clear the last button
        self._update_button_state(self._last_button_id, False)

        # set the new
        self._last_button_id = button_id
        self.action_data.set_input_id(button_id)

        # update the selector
        with QtCore.QSignalBlocker(self.virtual_output_selector_widget):
            self.virtual_output_selector_widget.setCurrentIndex(self.virtual_output_selector_widget.findData(button_id))
        self._update_jump_output_button()

        self._update_button_state(button_id, True)

        # set the usage state for this button
        if verbose:
            syslog.info(f"VJOYREMAP: send button select {vjoy_id} {button_id} {self.action_data.key}")

        # update the UI when a state change occurs
        if emit:
            self.notify_device_changed()

    def _set_grid_state(self, button_id: int, state: bool):
        # update the grid
        if button_id in self._grid_widgets:
            used_pixmap = load_pixmap("used.png")
            unused_pixmap = load_pixmap("unused.png")
            cb = self._grid_widgets[button_id]
            with QtCore.QSignalBlocker(cb):
                cb.setChecked(state)
            lbl = self.icon_map[button_id]
            lbl.setPixmap(used_pixmap if state else unused_pixmap)

    def _select_changed(self, rb):
        # called when a button is toggled
        vjoy_id = self.action_data.virtual_id
        button_id = self.button_group.checkedId()
        self.select_button(vjoy_id, button_id)

    def _populate_ui(self):
        """Populates the UI components."""
        # Get the appropriate vjoy device identifier
        vjoy_dev_id = 0

        # log_sys(f"populate vjoy data for action id: {self.action_data.action_id}  action mode: {self.action_data.action_mode}  vjoy: {self.action_data.vjoy_id}")
        if self.action_data.virtual_id not in [0, None]:
            vjoy_dev_id = self.action_data.virtual_id

        # Get the input type which can change depending on the container used
        input_type = self.action_data.input_type

        if self.action_data.container.tag == "hat_buttons":
            input_type = InputType.JoystickButton

        # Handle obscure bug which causes the action_data to contain no
        # input_type information
        if input_type is None:
            input_type = InputType.JoystickButton
            syslog.warning("None as input type encountered")

        # If no valid input item is selected get the next unused one
        if self.action_data.vjoy_input_id in [0, None]:
            free_inputs = self._get_profile_root().list_unused_vjoy_inputs()

            input_name = self.type_to_name_map[input_type].lower()
            input_type = self.name_to_type_map[input_name.capitalize()]
            device = self.action_data.virtual_device
            output_key = gremlin.joystick_handling.virtual_device_key(device) if device is not None else vjoy_dev_id
            if output_key not in free_inputs:
                output_key = next(iter(free_inputs), None)
            input_list = free_inputs.get(output_key, {}).get(input_name, [])
            # If we have an unused item use it, otherwise use the first one
            if len(input_list) > 0:
                _vjoy_input_id = input_list[0]
            else:
                _vjoy_input_id = 1
        # If a valid input item is present use it
        else:
            _vjoy_input_id = self.action_data.vjoy_input_id

        is_button_mode = False

        try:
            index = self.cb_action_list.findData(self.action_data.action_mode)
            if index == -1:
                # log_sys_warn(f"Mode not found in drop down: {self.action_data.action_mode.name} - resetting to default mode")
                self.action_data.action_mode = self.cb_action_list.itemData(0)
                index = 0
            else:
                self.cb_action_list.setCurrentIndex(index)

            is_axis = self._is_axis
            if is_axis and self.action_data.action_mode == VjoyAction.VJoyAxis:
                with QtCore.QSignalBlocker(self.reverse_checkbox):
                    self.reverse_checkbox.setChecked(self.action_data.reverse)

                with QtCore.QSignalBlocker(self.absolute_checkbox):
                    with QtCore.QSignalBlocker(self.relative_checkbox):
                        if self.action_data.axis_mode == "absolute":
                            self.absolute_checkbox.setChecked(True)
                        else:
                            self.relative_checkbox.setChecked(True)

                with QtCore.QSignalBlocker(self.relative_scaling_widget):
                    self.relative_scaling_widget.setValue(self.action_data.axis_scaling)

            elif self.action_data.input_type in VJoyRemapWidget.input_type_buttons:
                is_button_mode = True

            if self.action_data.action_mode == VjoyAction.VJoyAxisToButton:
                is_button_mode = True
                with QtCore.QSignalBlocker(self.sb_button_range_low):
                    self.sb_button_range_low.setValue(self.action_data.button_range_min)
                with QtCore.QSignalBlocker(self.sb_button_range_high):
                    self.sb_button_range_high.setValue(self.action_data.button_range_max)

                with QtCore.QSignalBlocker(self.button_to_axis_value_widget):
                    self.button_to_axis_value_widget.setValue(self.action_data.target_value)

            if is_button_mode:
                # self.pulse_widget.setValue(self.action_data.pulse_delay)
                self.pulse_duration_widget.setValue(self.action_data.pulse_delay)

                with QtCore.QSignalBlocker(self.sb_button_range_low):
                    self.sb_button_range_low.setValue(self.action_data.button_range_min)

                with QtCore.QSignalBlocker(self.sb_button_range_high):
                    self.sb_button_range_high.setValue(self.action_data.button_range_max)

                # with QtCore.QSignalBlocker(self.chkb_exec_on_release):
                #     self.chkb_exec_on_release.setChecked(self.action_data.exec_on_release)

                with QtCore.QSignalBlocker(self.chkb_ignore_release):
                    self.chkb_ignore_release.setChecked(self.action_data.ignore_release)

                with QtCore.QSignalBlocker(self.chkb_paired):
                    self.chkb_paired.setChecked(self.action_data.paired)

            # update based on current mode
            if self.action_data.grid_visible:
                self._populate_grid()

            self._update_device_input_list()

            # if is_button_mode:
            #     self.select_button(vjoy_dev_id, vjoy_input_id, emit = False)

            self._update_ui()

        except gremlin.error.GremlinError as err:
            util.display_error(
                "A needed vJoy device is not accessible:\n" + "Default values have been set for the input, but they are not what has been specified."
            )
            syslog.error(f"{err}\n{traceback.format_exc()}")

        except Exception as err:
            syslog.error(f"{err}\n{traceback.format_exc()}")

    @QtCore.Slot(bool)
    def _axis_reverse_changed(self, checked: bool):
        self.action_data.reverse = checked

    @QtCore.Slot()
    def _axis_mode_changed(self):
        self.action_data.axis_mode = "absolute" if self.absolute_checkbox.isChecked() else "relative"
        self._update_ui()

    @QtCore.Slot()
    def _axis_scaling_changed(self):
        self.action_data.axis_scaling = self.relative_scaling_widget.value()

    @QtCore.Slot()
    def _axis_range_low_changed(self):
        self.action_data.output_range_min = self.sb_axis_range_low_widget.value()
        self._update_range_text()

    @QtCore.Slot(bool)
    def _axis_start_value_enabled(self, checked: bool):
        self.action_data.axis_start_value_enabled = checked
        self._update_ui()

    def _sync_on_start_changed(self, mode):
        self.action_data.sync_mode = mode

    @QtCore.Slot()
    def _axis_range_high_changed(self):
        self.action_data.output_range_max = self.sb_axis_range_high_widget.value()
        self._update_range_text()

    @QtCore.Slot()
    def _button_range_low_changed(self):
        self.action_data.button_range_min = self.sb_button_range_low.value()

    @QtCore.Slot()
    def _button_range_high_changed(self):
        self.action_data.button_range_max = self.sb_button_range_high.value()

    @QtCore.Slot()
    def _button_to_axis_value_changed(self):
        self.action_data.target_value = self.button_to_axis_value_widget.value()

    @QtCore.Slot()
    def _b_range_reset_clicked(self):
        self.sb_button_range_low.setValue(-1.0)
        self.sb_button_range_high.setValue(1.0)

    @QtCore.Slot()
    def _b_range_half_clicked(self):
        self.sb_button_range_low.setValue(-0.5)
        self.sb_button_range_high.setValue(0.5)

    @QtCore.Slot()
    def _b_range_lhalf_clicked(self):
        self.sb_button_range_low.setValue(-1.0)
        self.sb_button_range_high.setValue(0.0)

    @QtCore.Slot()
    def _b_range_hhalf_clicked(self):
        self.sb_button_range_low.setValue(0.0)
        self.sb_button_range_high.setValue(1.0)

    @QtCore.Slot()
    def _b_range_bot_clicked(self):
        self.sb_button_range_low.setValue(-1.0)
        self.sb_button_range_high.setValue(-0.75)

    @QtCore.Slot()
    def _b_range_top_clicked(self):
        self.sb_button_range_low.setValue(0.75)
        self.sb_button_range_high.setValue(1.0)

    @QtCore.Slot()
    def _b_min_start_value_clicked(self):
        self._sync_widget.setValue(-1.0)

    @QtCore.Slot()
    def _b_center_start_value_clicked(self):
        self._sync_widget.setValue(0.0)

    @QtCore.Slot()
    def _b_max_start_value_clicked(self):
        self._sync_widget.setValue(1.0)

    @QtCore.Slot(bool)
    def _ignore_release_changed(self, checked: bool):
        self.action_data.ignore_release = checked

    @QtCore.Slot(bool)
    def _paired_changed(self, checked: bool):
        self.action_data.paired = checked  # self.chkb_paired.isChecked()

    @QtCore.Slot(bool)
    def _autorelease_changed(self, checked: bool):
        self.action_data.auto_release = checked

    def _populate_grid(self):

        if not self.action_data.grid_visible:
            # nothing to do
            return
        gremlin.util.InvokeUiMethod(self._populate_grid_ui)

    def _populate_grid_ui(self):
        """updates the usage grid based on current VJOY mappings"""

        if not Shiboken.isValid(self):
            return

        if not self.action_data.grid_visible or self.action_data.virtual_device is None:
            # nothing to do
            return

        count = len(self._grid_widgets)  # number of button grid widgets
        if count != self.action_data.virtual_device.button_count:
            self._create_grid_widgets()

        verbose = gremlin.config.Configuration().verbose_mode_vjoy
        if verbose:
            syslog.info(f"populate grid {self.action_data.id}")

        used_list = self.usage_state.used_button_list(self.action_data.virtual_device.device_guid)
        # syslog.info(f"populate grid button: [{self.action_data.virtual_device.virtual_id}]  used_list: {used_list}")
        for button_id, widget in self._grid_widgets.items():
            if not Shiboken.isValid(widget):
                continue
            used = button_id == self.action_data.vjoy_input_id
            widget.setUsed(used)  # local
            marker = not used and button_id in used_list
            widget.setMarker(marker)  # used somewhere
            widget.setChecked(used)  # update the checkbox state


class VJoyRemapFunctor(gremlin.base_profile.AbstractFunctor):
    """Executes a remap action when called."""

    @property
    def direct_momentary_latch(self):
        return self.action_mode in (VjoyAction.VJoyMergeAxis, VjoyAction.VJoyAxisToHat) or (
            self.action_mode == VjoyAction.VJoySetAxisStepped
            and getattr(self.action_data, "stepped_momentary", None) is not None
        )

    _fixed_pid_lock = threading.Lock()

    def _is_maestro_target(self):
        device = getattr(self.action_data, "virtual_device", None)
        return device is not None and device.device_type == DeviceType.Maestro

    def _is_loopback_target(self):
        device = self.action_data.virtual_device
        return device is not None and device.device_type == DeviceType.Loopback

    def _output_key(self, device_id):
        return self.action_data.virtual_device.device_guid if self._is_maestro_target() or self._is_loopback_target() else device_id

    def _target_device(self, device_id):
        target = joystick_handling.get_output_target(self._output_key(device_id))
        if target is not None:
            return target.device
        if self._is_loopback_target():
            return None
        # Keep configured metadata available for remote-only output.
        if self._is_maestro_target():
            device = self.action_data.virtual_device
            return joystick_handling.getDevice(device.device_guid)
        return joystick_handling.getDeviceFromVjoyId(device_id)

    def _is_output_connected(self, device_id):
        return joystick_handling.get_output_target(self._output_key(device_id)) is not None

    def _output_device(self, device_id):
        return joystick_handling.get_output_device(self._output_key(device_id))

    def _output_control(self, device_id, kind, input_id):
        """Resolve a local control without changing the independent remote route."""
        device = self._output_device(device_id)
        if device is None:
            return None
        # A connected device summary can outlive a change in driver capabilities.
        # Check first so vJoy does not log the same invalid index on every event.
        valid = getattr(device, f"is_{kind}_valid", None)
        index = input_id
        if kind == "axis" and valid is not None:
            index = getattr(type(device), "axis_equivalence", {}).get(input_id, input_id)
        control = getattr(device, kind)(input_id) if valid is None or valid(index) else None
        missing = getattr(self, "_missing_controls", None)
        if control is not None and not missing:
            return control
        key = (device_id, kind, input_id)
        if control is None:
            if missing is None:
                missing = self._missing_controls = set()
            if key not in missing:
                missing.add(key)
                syslog.warning("Virtual output %s has no %s %s. Skipping local output.", device_id, kind, input_id)
        else:
            missing.discard(key)
        return control

    def _can_broadcast(self):
        return not self._is_loopback_target() and (not self._is_maestro_target() or gremlin.config.Configuration().enable_remote_broadcast)

    def _send_flags(self):
        if not self._can_broadcast():
            return True, False
        return self.action_data.sendFlags()

    @property
    def client_list(self):
        return self.action_data.remote_config.getClientList()

    def _register_button_release(self, target, event, **options):
        device_id, button_id = target
        input_devices.CallbackActions().register_button_release(
            (self._output_key(device_id), button_id),
            event,
            client_list=self.client_list,
            **options,
        )

    def findMainWindow(self):
        # Global function to find the (open) QMainWindow in application
        app = QtWidgets.QApplication.instance()
        for widget in app.topLevelWidgets():
            if isinstance(widget, QtWidgets.QMainWindow):
                return widget
        return None

    def __init__(self, action_data: VjoyRemap, parent=None):
        super().__init__(action_data, parent)
        config = gremlin.config.Configuration()
        self.verbose = config.verbose_mode_vjoy or config.verbose_mode_joystick
        # self.verbose = True
        self.verbose_extra = self.verbose and config.verbose_mode_extra
        self.vjoy_id = action_data.virtual_id
        self.vjoy_input_id = action_data.vjoy_input_id

        self._valid = True  # assume configuration is valid. if not, events will be discarded
        self._startup_command_pending = False
        input_item = action_data.input_item

        # Routing commands can run without a local virtual output device.
        is_command = VjoyAction.is_command(action_data.action_mode)
        dev = None if is_command else self._target_device(self.vjoy_id)
        if not dev and not is_command:
            self._valid = False
            if self.verbose:
                syslog.warning(
                    f"VJOY: [{self.action_data.id}] failed to get device for vjoy [{self.vjoy_id}] - input: [{input_item.display_name if input_item else 'None'}]"
                )
        elif VjoyAction.is_hat_action(action_data.action_mode) and action_data.action_mode != VjoyAction.VJoyHatToButton:
            # For hat actions the output hat is stored in vjoy_hat_id.
            self.vjoy_input_id = action_data.vjoy_hat_id
            if self.vjoy_input_id not in dev.get_hat_input_ids():
                self._valid = False
                if self.verbose:
                    syslog.warning(
                        f"VJOY: [{self.action_data.id}] invalid hat id [{self.vjoy_input_id}] for vjoy [{self.vjoy_id}] - input: [{input_item.display_name if input_item else 'None'}]"
                    )

        elif VjoyAction.is_axis_action(action_data.action_mode):
            # check the axis is found
            axis_ids = getattr(dev, "axis_id_map", None)
            valid_axis = self.vjoy_input_id in axis_ids if axis_ids else 0 < self.vjoy_input_id <= dev.axis_count
            if not valid_axis:
                self._valid = False
                if self.verbose:
                    syslog.warning(
                        f"VJOY: [{self.action_data.id}] invalid axis id [{self.vjoy_input_id}] for vjoy [{self.vjoy_id}] - input: [{input_item.display_name if input_item else 'None'}]"
                    )

        # check the button is found
        elif VjoyAction.is_button_action(action_data.action_mode) and self.vjoy_input_id not in dev.get_button_input_ids():
            self._valid = False
            if self.verbose:
                syslog.warning(
                    f"VJOY: [{self.action_data.id}] invalid button id [{self.vjoy_input_id}] for vjoy [{self.vjoy_id}] - input: [{input_item.display_name if input_item else 'None'}]"
                )

        if self.verbose:
            syslog.info(f"Initializing VJoyRemapFunctor for action_data id: [{action_data.id}]")
            syslog.info(f"\tAction mode: {self.action_data.action_mode.name}")
            syslog.info(f"\tInput item: {self.action_data.input_item.display_name if self.action_data.input_item else 'None'}")

        self.action_data = action_data
        self.input_type = action_data.get_input_type()
        self.axis_scaling = action_data.axis_scaling
        self.action_mode = action_data.action_mode
        self._radial_routes = None
        self._radial_direction = (0, 0)
        self.step_mode = action_data.step_mode
        self.pulse_delay = action_data.pulse_delay
        self.start_pressed = action_data.button_start_value
        self.target_value = action_data.target_value
        self.last_value = 0  # axis value
        self.target_is_relative = action_data.target_is_relative
        self.target_value_valid = action_data.target_value_valid
        self.step_index = action_data.target_step_start_index
        self.step_direction = 1.0  # assume going up for linear step mode
        self.scale_factor = 1.0

        v1 = action_data.button_range_min
        v2 = action_data.button_range_max
        self._latched_container_condition_node = None
        self._latched_action_condition_node = None
        self._pid = None
        self._velocity = 0.01
        self._acceleration = 2.0
        self._start_time = None
        self._pulse_active = False  # true if we're actively pulsing
        self._pulse_input_type = None

        self.repeat_interval = 0  # computed repeat interval

        self.usage_data = gremlin.joystick_handling.VirtualDeviceUsageState()

        if v1 > v2:
            # swap range so v1 < v2
            v1, v2 = v2, v1
        self.range_low = v1
        self.range_high = v2

        self.exec_on_release = action_data.exec_on_release
        self.paired = action_data.paired

        self.needs_auto_release = self._check_for_auto_release(action_data)
        if self.action_data.get_input_type() in (
            InputType.Keyboard,
            InputType.KeyboardLatched,
            InputType.Midi,
            InputType.OpenSoundControl,
        ):
            self.action_data.auto_release = self.action_data.auto_release or self.action_data.auto_release
        self.thread_running = False
        self.should_stop_thread = False
        self.thread_last_update = time.time()
        self.thread = None
        self.axis_delta_value = 0.0
        self.axis_value = 0.0
        self.axis_start_value = action_data.axis_start_value
        self.curve_actions = None  # list of curve actions that apply to our input

        self.remote_client: gremlin.remote.RemoteClient = gremlin.remote.remote_client
        self.hat_position = (0, 0)
        self.pressed_hat_buttons = {}
        self.in_range = False  # true when in axis to button mode and the axis was in range
        self.lock = threading.Lock()

        self.pulse_worker_map = {}  # map of (device_id, input_id) to pulse worker object
        self._relative_pulse_worker = None  # pulse worker for relative mode

        self.encoder_timer = None  # encoder timeout
        self.encoder_target = 0.0  # encoder position target - if 0.0, springs back to center when the encoder stops rotations
        self.encoder_tick = 0.1  # encoder tick value
        self.encoder_direction = 1  # encoder direction, 1 for clockwise, -1 for counter-clockwise
        self.encoder_timer = None  # timer used to spring the axis back to center after a pulse timeout

        self.encoder: AcceleratedEncoder = None  # encoder object
        self._pid_axis_condition = threading.Condition()
        self._pid_axis = None
        self._pid_accelerator = None
        self._pid_axis_thread = None
        self._pid_axis_stopping = True
        self._pid_force_remote = False
        self._fixed_pid_deadline = None
        self._axis_bumps = {}

    def _step_runner(self, tick: float, start: float, target: float, offset: float):
        value = start
        wait_event = threading.Event()
        while self._step_is_running:
            value += offset
            if (offset < 0 and value <= target) or (offset > 0 and value >= target):
                break
            self._set_axis(self.vjoy_id, self.vjoy_input_id, value)
            time_stop = time.monotonic() + tick
            while self._step_is_running:
                remaining = time_stop - time.monotonic()
                if remaining <= 0:
                    break
                wait_event.wait(min(remaining, 0.001))

        self._step_is_running = False

    def getCurveActions(self):
        """finds curve action siblings to this remap action"""
        if gremlin.shared_state.is_running and self.curve_actions is not None:
            return self.curve_actions
        actions = []
        nodes = []
        for node in self.getSiblings():
            if gremlin.input_item._is_curve_tag(node.action.tag):
                nodes.append(node)

        # sort the list in reverse priority order (highest prority runs first)
        if nodes:
            nodes.sort(key=lambda x: x.priority)
            nodes.reverse()
            for node in nodes:
                action = node.action
                actions.append(action)
        if gremlin.shared_state.is_running:
            self.curve_actions = actions
        return actions

    def getCurveData(self, event, value):
        """returns active curve data that applies to the container through included response curve actions"""
        actions = self.getCurveActions()
        curves = []
        if actions:
            for action in actions:
                # see if the curve should apply
                if action.curve_data and (event is None or self.shouldExecute(event, value, action)):
                    curves.append(action.curve_data)

        # add self
        if self.action_data.curve_data is not None:
            curves.append(self.action_data.curve_data)

        return curves

    def _convert_condition(self, condition):
        """converts a base condition to an action condition"""
        return gremlin.actions.convert_condition(condition)

    def _create_activation_condition(self, activation_condition, target):
        """Creates activation condition objects base on the given data.

        :param activation_condition data about activation condition to be
            used in order to generate executable nodes
        """
        conditions = []
        for condition in activation_condition.conditions:
            if isinstance(condition, gremlin.input_item.BaseActivationCondition):
                for sub_condition in condition.conditions:
                    conditions.append(self._convert_condition(sub_condition))
            else:
                conditions.append(self._convert_condition(condition))

        return gremlin.input_item.BaseActivationCondition(conditions, activation_condition.rule)

    def shouldExecute(self, event, value, action) -> bool:
        """Evaluate live curve conditions without rebuilding activation models."""
        activation = action.activation_condition
        if activation is None or not activation.conditions:
            return True
        return self._evaluate_curve_conditions(activation, event, value)

    def _evaluate_curve_conditions(self, activation, event, value):
        any_rule = activation.rule == ActivationRule.Any
        for condition in activation.conditions:
            if isinstance(condition, gremlin.input_item.BaseActivationCondition):
                result = self._evaluate_curve_conditions(condition, event, value)
            else:
                result = self._convert_condition(condition)(event, value)
            if any_rule and result:
                return True
            if not any_rule and not result:
                return False
        return not any_rule

    def applyContainerCurves(self, value: float):
        """applies the container curve data to the curve"""
        for action in self.curve_actions:
            if action.curve_data:
                value = action.curve_data.curve_value(value)

        return value

    @property
    def reverse(self):
        # axis reversed state
        return self.usage_data.is_inverted(self._output_key(self.vjoy_id), self.vjoy_input_id)

    def toggle_reverse(self):
        # toggles reverse mode for the axis
        inverted = self.usage_data.is_inverted(self._output_key(self.vjoy_id), self.vjoy_input_id)
        self.usage_data.set_inverted(self._output_key(self.vjoy_id), self.vjoy_input_id, not inverted)
        verbose = gremlin.config.Configuration().verbose_mode_vjoy
        if verbose:
            syslog.info(f"toggle reverse: {self.vjoy_id} {self.vjoy_input_id} new state: {self.reverse}")

    def setReverse(self, value: bool):
        """sets the axis' reverse state"""
        self.usage_data.set_inverted(self._output_key(self.vjoy_id), self.vjoy_input_id, value)

    def latch_extra_inputs(self, container_condition_node=None, action_condition_node=None):
        """returns the list of extra devices to latch to this functor (device_guid, input_type, input_id, functor)

        :param container_condition_node: the execution graph condition node applied to the container, if any
        :param action_condition_node: the execution graph condition node applied to the action, if any

        """
        import gremlin.config

        config = gremlin.config.Configuration()

        self._latched_container_condition_node = container_condition_node
        self._latched_action_condition_node = action_condition_node
        if self.action_mode in (VjoyAction.VJoyMergeAxis, VjoyAction.VJoyAxisToHat):
            radial = self.action_data.radial_hat if self.action_mode == VjoyAction.VJoyAxisToHat else None
            sources = (radial.secondary,) if radial else self.action_data._merge_data
            latched = []
            for data in sources:
                if not data.device_guid or not data.input_id:
                    continue
                latched.append((data.device_guid, InputType.JoystickAxis, data.input_id, self))
                if override := data.override_input:
                    binding = (*override, self)
                    if binding not in latched:
                        latched.append(binding)
                if config.verbose_mode_merge:
                    syslog.info(f"{self.action_mode.name}: latched device {data.device_guid} axis {data.input_id}")
            if radial and radial.modifier and radial.modifier.input:
                latched.append((*radial.modifier.input, self))
            return latched

        if self.action_data.action_mode == VjoyAction.VJoySetAxisStepped:
            if self.action_data._stepped_latched:
                if binding := getattr(self.action_data, "stepped_momentary", None):
                    return [(*binding.input, self)] if binding.input is not None else []
                match self.action_data.latched_input_type:
                    case InputType.JoystickButton:
                        # latch is a button or hat
                        assert self.action_data.stepped_input_type is not None, "stepped_input_type is None"
                        return [
                            (
                                self.action_data.stepped_device_guid,
                                self.action_data.stepped_input_type,
                                self.action_data.stepped_input_id,
                                self,
                            )
                        ]
                    case InputType.Keyboard | InputType.KeyboardLatched:
                        import gremlin.keyboard
                        import gremlin.ui.keyboard_device

                        # verbose = True
                        primary_key: gremlin.keyboard.Key

                        keys = self.action_data.latched_keys

                        if keys:
                            # grab the primary key (last one as modifiers are first - doesn't matter as long as we pick one)
                            primary_key = keys[0]

                            # keys = gremlin.keyboard.sort_keys(keys)
                            # primary_key: gremlin.keyboard.Key = keys[-1]
                            # primary_key.latched_keys = [key for key in keys if key != primary_key]

                            syslog.info(f"VJOYRemap keyboard latch: {primary_key.display_name}")

                            if self.action_data.step_mode != StepMode.PID:
                                self.action_data.stepped_input_id = primary_key

                            return [
                                (
                                    gremlin.shared_state.keyboard_tab_guid,  # keyboard device GUID
                                    InputType.Keyboard,  # keyboard type
                                    primary_key,  # primary latch key for the key seequence
                                    self,  # functor
                                )
                            ]
                        else:
                            syslog.warning("VJOYRemap keyboard latch: latching mode is set but no latched keys were found")

        return []

    def getSteppedIndexDataKey(self):
        """gets the data key for the stepped axis entry"""
        return ("stepped-axis", self.action_data.vjoy_id, self.action_data.vjoy_input_id)

    def profile_start(self):
        """occurs on profile start"""
        if not self._valid:
            return

        if self.action_mode == VjoyAction.VJoyAxisToHat:
            self._radial_routes = None
            return

        # Rebuild topology-derived curve metadata for every profile run.
        self.curve_actions = None

        if self.action_mode == VjoyAction.VJoyBumpAxis:
            with output_lock:
                self._axis_bumps = {}
            return

        if VjoyAction.is_command(self.action_mode):
            # CodeRunner selects the actual startup mode after the start hooks.
            self._startup_command_pending = self.action_data.sync_mode != SyncMode.Ignore
            return

        # setup initial state

        is_local, is_remote = self._send_flags()
        is_paired = gremlin.remote.remote_control.paired and self._can_broadcast()
        config = gremlin.config.Configuration()
        verbose = self.verbose or config.verbose_mode_outputs or config.verbose_mode_vjoy
        device_guid = self.action_data.hardware_device_guid
        input_id = self.action_data.hardware_input_id
        raw_input_type = self.action_data.hardware_raw_input_type
        self.pressed_hat_buttons = {}
        self._last_time = time.time()
        self.encoder_timer = None
        self.device = self._target_device(self.action_data.vjoy_id)
        key = self.getSteppedIndexDataKey()
        if not self.device:
            self._valid = False  # mark the mapping as invalid
            syslog.error(
                f"VJOYRemap: profile start:  target device with vjoy id [{self.action_data.vjoy_id}] not found and unable to locate a failover device.  Mapping disabled."
            )
            return
        if key in self.device.data:
            # force a re-read of the data
            del self.device.data[key]

        if self.action_mode == VjoyAction.VJoySetAxisStepped:
            target = self._get_axis(self.vjoy_id, self.vjoy_input_id) if self.action_data.target_step_auto else None
            self._initialize_stepped_axis(target)
            return

        if self.action_mode == VjoyAction.VJoySetAxis and self.action_data.fixed_pid_enabled:
            with self._pid_axis_condition:
                self._pid_axis_stopping = False

        # get the current mode
        mode = gremlin.shared_state.runtime_mode
        # get the profile start mode
        profile = gremlin.shared_state.current_profile
        start_mode = profile.get_start_mode()

        # vjoy startup config
        vs = gremlin.joystick_handling.VjoyStart()
        remote_config = getattr(self.action_data, "remote_config", None)
        scoped_startup = getattr(remote_config, "mappingClientSelectionEnabled", False) and remote_config.isCustom
        startup_route = {"route": (is_local, is_remote or is_paired, self.client_list)} if scoped_startup else {}
        startup_device = self._output_key(self.vjoy_id)

        if self.input_type in VJoyRemapWidget.input_type_buttons:
            # sync the start button state
            if (is_local or not scoped_startup) and self.action_data.button_start_value is not None and self._is_output_connected(self.action_data.virtual_id):
                if verbose:
                    syslog.info(
                        f"VJOY REMAP: startup vjoy: [{self.action_data.virtual_id}] button [{self.action_data.vjoy_button_id}] set to {'pressed' if self.action_data.button_start_value else 'released'}"
                    )

                vjoy_id = self.action_data.virtual_id
                dev = self._target_device(vjoy_id)
                if dev:
                    # Keep hardware input_id intact for later get_button(device_guid, input_id).
                    vjoy_button_id = self.action_data.vjoy_button_id
                    if vjoy_button_id in dev.get_button_input_ids():
                        if (control := self._output_control(vjoy_id, "button", vjoy_button_id)) is not None:
                            control.is_pressed = self.action_data.button_start_value
                    else:
                        syslog.warning(f"VJOY: unable to set output button [{vjoy_button_id}] for vjoy [{vjoy_id}] (not found)")
                else:
                    syslog.warning(f"VJOY: failed to get proxy for vjoy [{vjoy_id}] (not found)")

        if self.input_type == InputType.JoystickAxis:
            # send initial axis values to the output

            self.usage_data.set_range(self.device.device_guid, self.vjoy_input_id, self.range_low, self.range_high)
            # print(f"Axis start value: vjoy: {self.vjoy_id} axis: {self.vjoy_input_id}  value: {self.axis_start_value}")

            match self.action_mode:
                case VjoyAction.VJoyAxis | VjoyAction.VJoyMergeAxis:
                    if self.action_mode == VjoyAction.VJoyMergeAxis:
                        if self.profile_mode not in profile.get_mode_ancestors(start_mode, include_self=True):
                            return
                        # The merge reads and transforms all its source axes.
                        actual_value = None
                    else:
                        values = gremlin.event_handler.AxisState().getAxisValues(device_guid, input_id)
                        actual_value = values.actual if values else self.action_data.get_raw_axis_value()

                    # apply any curves
                    curves = self.getCurveData(None, actual_value)
                    filtered_value = self.action_data.get_filtered_axis_value(actual_value, curves=curves)
                    ranged_value = self.action_data.get_ranged_axis_value(filtered_value)

                    # output value
                    value = ranged_value

                    trigger = False

                    if verbose:
                        assert self.device is not None, f"Unable to find device for {self.hardware_device_guid!s}"
                        vjoy_stub = f"sync mode: [{self.action_data.sync_mode.name}] set start value for vjoy axis: {self.vjoy_input_id}"
                        device_stub = f"{self.device.name} input: {self.action_data.input_type.name} input id: {input_id}"

                    match self.action_data.sync_mode:
                        case SyncMode.Default:
                            trigger = True
                            if verbose:
                                syslog.info(f"{vjoy_stub} default : {self.action_data.state.default_value}")
                            value = self.action_data.axis_start_value
                        case SyncMode.Input:
                            trigger = True
                            if verbose:
                                syslog.info(f"VJOY REMAP SYNC: {device_stub} {vjoy_stub} input : {value:0.3f}")
                        case SyncMode.LastOrInput:
                            trigger = True
                            last = self.action_data.axis_last_value
                            if last is None:
                                if verbose:
                                    syslog.info(f"VJOY REMAP SYNC: {vjoy_stub} last or input : use input value : {value:0.3f}")
                            else:
                                if verbose:
                                    syslog.info(f"VJOY REMAP SYNC: {vjoy_stub} last or input : use last value : {last:0.3f}")
                                value = last
                        case SyncMode.LastOrDefault:
                            pass  # do nothing

                        case SyncMode.Ignore:
                            pass  # do nothing

                    if trigger and start_mode == mode and value is not None:
                        vs.setStartValue(startup_device, self.vjoy_input_id, value, **startup_route)
                        self.action_data.axis_last_value = value

                    if raw_input_type == InputType.OpenSoundControl and self.action_data.axis_start_value_enabled:
                        # sync OSC with the start value
                        message = input_id.message
                        osc_value = gremlin.util.scale_to_range(value, target_min=0, target_max=1)
                        gremlin.ui.osc_device.osc_client.sendData(message, osc_value)

                case VjoyAction.VJoyAxisToButton:
                    value = joystick_handling.get_curved_axis(device_guid, input_id)
                    action_value = gremlin.actions.Value(value)
                    event = gremlin.event_handler.Event(
                        self.input_type,
                        device_guid=device_guid,
                        identifier=input_id,
                        is_axis=True,
                        value=value,
                        raw_value=value,
                        curved_value=value,
                    )
                    self.action_data.axis_last_value = value
                    self.process_event(event, action_value)

        elif self.input_type == InputType.JoystickHat and self.action_mode == VjoyAction.VJoyHatToButton:
            value = joystick_handling.get_hat(device_guid, input_id)
            if value in vjoy.vjoy.Hat.to_continuous_position:
                self.hat_position = vjoy.vjoy.Hat.to_continuous_position[value]
            else:
                self.hat_position = (0, 0)
            self.pressed_hat_buttons = {}
            event = gremlin.event_handler.Event(
                self.input_type,
                device_guid=device_guid,
                identifier=input_id,
                raw_value=self.hat_position,
                value=self.hat_position,
            )

            self.process_event(event, self.hat_position)

        elif self.input_type == InputType.JoystickButton:
            # button presses
            if verbose:
                vjoy_stub = f"VJOY REMAP: sync mode: [{self.action_data.sync_mode.name}] set button start value:"

            # assume we are setting the start state
            trigger = True
            trigger_reverse = False
            trigger_setValue = False

            # determine pressed start state
            is_pressed = False

            match raw_input_type:
                case InputType.JoystickButton:
                    # input is momentary
                    match self.action_mode:
                        case VjoyAction.VJoyButton:
                            is_pressed = joystick_handling.get_button(device_guid, input_id)
                        case VjoyAction.VJoyButtonInverted:
                            is_pressed = not joystick_handling.get_button(device_guid, input_id)

                        case VjoyAction.VJoyButtonPress:
                            is_pressed = True
                        case VjoyAction.VJoyButtonRelease:
                            is_pressed = False
                            trigger = False
                        case VjoyAction.VJoyInvertAxis:
                            is_pressed = joystick_handling.get_button(device_guid, input_id)
                            trigger_reverse = self.action_data.sync_mode in (
                                SyncMode.Input,
                                SyncMode.LastOrInput,
                                SyncMode.LastOrDefault,
                            )
                        case VjoyAction.VJoySetAxis:
                            is_pressed = joystick_handling.get_button(device_guid, input_id)
                            trigger_setValue = is_pressed and self.action_data.sync_mode in (
                                SyncMode.Input,
                                SyncMode.LastOrInput,
                                SyncMode.LastOrDefault,
                            )
                        case VjoyAction.VJoyHat | VjoyAction.VJoyHatPress | VjoyAction.VJoyHatPulse:
                            # hat
                            is_pressed = joystick_handling.get_button(device_guid, input_id)

                case InputType.OpenSoundControl:
                    message = self.action_data.input_item.message_key
                    match self.action_mode:
                        case VjoyAction.VJoyButton:
                            is_pressed = gremlin.ui.osc_device.osc_client.getData(message)
                        case VjoyAction.VJoyButtonPress:
                            is_pressed = True
                        case VjoyAction.VJoyButtonRelease:
                            trigger = True
                            is_pressed = False
                case InputType.Midi:
                    message = self.action_data.input_item.message_key
                    match self.action_mode:
                        case VjoyAction.VJoyButton:
                            midi_client = gremlin.ui.midi_device.MidiClient()
                            is_pressed = midi_client.getData(message)
                        case VjoyAction.VJoyButtonPress:
                            is_pressed = True
                        case VjoyAction.VJoyButtonRelease:
                            is_pressed = False

            match self.action_data.sync_mode:
                case SyncMode.Default:
                    value = self.action_data.button_start_value
                    if verbose:
                        syslog.info(f"{vjoy_stub} default : {value}")

                case SyncMode.Input:
                    if verbose:
                        syslog.info(f"{vjoy_stub} input : {is_pressed}")
                    value = is_pressed

                case SyncMode.LastOrInput:
                    last = self.action_data.button_last_value
                    if last is None:
                        if verbose:
                            syslog.info(f"{vjoy_stub} last or input : use input value : {is_pressed}")
                        value = is_pressed
                    else:
                        if verbose:
                            syslog.info(f"{vjoy_stub} last or input : use last value : {last:0.3f}")
                        value = last
                case SyncMode.LastOrDefault:
                    last = self.action_data.button_last_value
                    if last is None:
                        value = self.action_data.button_start_value
                        if verbose:
                            syslog.info(f"{vjoy_stub} last or input : use default value : {value}")

                    else:
                        if verbose:
                            syslog.info(f"{vjoy_stub} last or default: use last value : {last}")
                        value = last
                case SyncMode.Ignore:
                    trigger = False  # do nothing

            if trigger:
                # trigger the button output
                if value is None:
                    value = False  # for inputs like OSC

                if self.action_data.action_mode in (
                    VjoyAction.VJoyHat,
                    VjoyAction.VJoyHatPress,
                    VjoyAction.VJoyHatPulse,
                ):
                    # hat output
                    position = self.action_data.vjoy_hat_position if is_pressed else self.action_data.vjoy_hat_return_position
                    if is_local:
                        if self._is_output_connected(self.vjoy_id):
                            if (control := self._output_control(self.vjoy_id, "hat", self.vjoy_input_id)) is not None:
                                control.direction = position
                    if is_remote:
                        self.remote_client.send_hat(
                            self._output_key(self.vjoy_id),
                            self.vjoy_input_id,
                            position,
                            client_list=self.client_list,
                            force_remote=is_paired,
                        )

                else:
                    # button output

                    vs.setStartState(startup_device, self.vjoy_input_id, value, **startup_route)
                    self.action_data.button_last_value = value
                    if is_local:
                        if self._is_output_connected(self.vjoy_id):
                            if (control := self._output_control(self.vjoy_id, "button", self.vjoy_input_id)) is not None:
                                control.is_pressed = value
                    if is_remote or is_paired:
                        self.remote_client.send_button(
                            self._output_key(self.vjoy_id),
                            self.vjoy_input_id,
                            value,
                            client_list=self.client_list,
                            force_remote=is_paired,
                        )

            if trigger_reverse:
                # trigger the reverse axis action
                self.setReverse(value)

            if trigger_setValue:
                # trigger the set axis action
                self._set_axis_value()

    def profile_mode_changed(self, mode: str):
        """Sync a routing command once, when the startup mode becomes active."""
        if self.action_mode == VjoyAction.VJoyAxisToHat:
            self._release_radial_hat()
            return
        if not self._startup_command_pending:
            return
        self._startup_command_pending = False

        profile = gremlin.shared_state.current_profile
        if self.profile_mode not in profile.get_mode_ancestors(mode, include_self=True):
            return

        action = self.action_data
        sync_mode = action.sync_mode
        pressed = None
        if sync_mode in (SyncMode.LastOrDefault, SyncMode.LastOrInput):
            pressed = action.button_last_value
        if pressed is None:
            if sync_mode in (SyncMode.Default, SyncMode.LastOrDefault):
                pressed = action.button_start_value
            elif action.hardware_raw_input_type == InputType.JoystickButton:
                pressed = joystick_handling.get_button(action.hardware_device_guid, action.hardware_input_id)
        if pressed is None:
            return

        if (action.exec_on_press and pressed) or (action.exec_on_release and not pressed):
            gremlin.remote.remote_control.sync_startup_command(self.action_mode, pressed)

    def profile_stop(self):
        """called when profile stops"""

        self._startup_command_pending = False
        if self.action_mode == VjoyAction.VJoyAxisToHat:
            self._release_radial_hat()
            return
        if not self._valid:
            return

        if self.action_mode == VjoyAction.VJoyBumpAxis:
            with output_lock:
                bumps = self._axis_bumps or {}
                self._axis_bumps = None
                for bump in bumps.values():
                    bump.finish()
            return
        self._stop_pid_axis()  # stop any PID activity
        self.curve_actions = None
        # clear any pulse workers still active
        worker: PulseWorker
        for worker in self.pulse_worker_map.values():
            worker.stop()
        self.pulse_worker_map.clear()
        if self._relative_pulse_worker:
            self._relative_pulse_worker.stop()
        if self._pulse_active:
            self._pulse_active = False
            self.pulse_stop(self.vjoy_id, self._pulse_input_type, self.vjoy_input_id)
            self._pulse_input_type = None

        self.encoder_target = None
        self.encoder = None
        if self.encoder_timer:
            # terminate any encoder pulse
            self.encoder_timer.cancel()
            self.encoder_timer = None

        if self.input_type in VJoyRemapWidget.input_type_buttons:
            # issue vjoy button releases if needed
            is_local, is_remote = self._send_flags()
            is_paired = gremlin.remote.remote_control.paired and self._can_broadcast()
            action_mode = self.action_data.action_mode
            if action_mode in (
                VjoyAction.VJoyHat,
                VjoyAction.VJoyHatPress,
                VjoyAction.VJoyHatPulse,
            ):
                # hat modes
                position = (0, 0)  # return hat to center
                if is_local:
                    if self._is_output_connected(self.vjoy_id):
                        if (control := self._output_control(self.vjoy_id, "hat", self.vjoy_input_id)) is not None:
                            control.direction = position
                if is_remote:
                    self.remote_client.send_hat(
                        self._output_key(self.vjoy_id),
                        self.vjoy_input_id,
                        position,
                        client_list=self.client_list,
                        force_remote=is_paired,
                    )
            elif action_mode in (
                VjoyAction.VJoyButton,
                VjoyAction.VJoyButtonPress,
                VjoyAction.VJoyButtonRelease,
                VjoyAction.VJoyButtonInverted,
            ):
                # button modes
                is_pressed = False
                if is_local:
                    if self._is_output_connected(self.vjoy_id):
                        if (control := self._output_control(self.vjoy_id, "button", self.vjoy_input_id)) is not None:
                            control.is_pressed = is_pressed
                if is_remote or is_paired:
                    self.remote_client.send_button(
                        self._output_key(self.vjoy_id),
                        self.vjoy_input_id,
                        is_pressed,
                        client_list=self.client_list,
                        force_remote=is_paired,
                    )

    def _compute_value(self, value: float, direction: int) -> float:
        now = time.time()
        if self._start_time is None:
            t = 0
            self._start_time = now
            self._start_value = value
        else:
            t = now - self._start_time

        # equation of accelerated motion:
        # s = v*t + (a*t^2)/2
        v = self._velocity
        a = self._acceleration
        delta = (v * t) + (0.5 * a * (t**2))
        new_value = self._start_value + delta * direction
        return gremlin.util.clamp(new_value)

    def _pulse_on(self, data):
        """called when pulse is on"""
        device_id, input_type, input_id, position, is_local, is_remote, force_remote = data
        if self.verbose:
            syslog.info(f"Pulse ON {device_id} button {input_id}")

        if self.action_data.action_mode == VjoyAction.VJoySetAxisStepped:
            # compute the next value

            last_value = self._get_axis(device_id, input_id)

            if self.action_data._target_step_linear_mode:
                value = self._compute_value(last_value, self.step_direction)
                if self.verbose:
                    syslog.info(f"STEPPED AXIS: linear: direction: [{self.step_direction}] computednew value: [{value:0.3f}]")
            else:
                # normal pulsed stepping
                delta = self.action_data._target_step_delta
                value = max(-1.0, min(1.0, last_value + delta * self.step_direction))

                if self.verbose:
                    syslog.info(f"STEPPED AXIS: linear pulse: direction: [{self.step_direction}] delta: [{delta:0.3f}] new value: [{value:0.3f}]")
                self._set_axis(device_id, input_id, value)

        else:
            match input_type:
                case InputType.JoystickButton:
                    if self.verbose_extra:
                        syslog.info(f"pulse ON vjoy [{device_id}] button [{input_id}]")

                    if is_local:
                        if self._is_output_connected(device_id):
                            if (control := self._output_control(device_id, "button", input_id)) is not None:
                                control.is_pressed = True
                    if is_remote:
                        self.remote_client.send_button(
                            self._output_key(device_id),
                            input_id,
                            True,
                            client_list=self.client_list,
                            force_remote=force_remote,
                        )
                case InputType.JoystickHat:
                    if self.verbose_extra:
                        syslog.info(f"pulse ON vjoy [{device_id}] hat [{input_id}] position: [{position}]")
                    if is_local:
                        if self._is_output_connected(self.vjoy_id):
                            if (control := self._output_control(self.vjoy_id, "hat", self.vjoy_input_id)) is not None:
                                control.direction = position
                    if is_remote:
                        self.remote_client.send_hat(
                            self._output_key(self.vjoy_id),
                            self.vjoy_input_id,
                            position,
                            client_list=self.client_list,
                            force_remote=force_remote,
                        )

    def _pulse_off(self, data):
        """called when pulse is off"""
        # if self.action_data._target_step_linear_mode:
        #     return # nothing to do if in PID mode

        device_id, input_type, input_id, position, is_local, is_remote, force_remote = data

        match input_type:
            case InputType.JoystickButton:
                if self.verbose_extra:
                    syslog.info(f"Pulse OFF vjoy [{device_id}] button {input_id}")
                if is_local:
                    if self._is_output_connected(device_id):
                        if (control := self._output_control(device_id, "button", input_id)) is not None:
                            control.is_pressed = False
                if is_remote:
                    self.remote_client.send_button(
                        self._output_key(device_id),
                        input_id,
                        False,
                        client_list=self.client_list,
                        force_remote=force_remote,
                    )

            case InputType.JoystickHat:
                position = self.action_data.vjoy_hat_return_position

                if self.verbose_extra:
                    syslog.info(f"pulse OFF vjoy [{device_id}] hat [{input_id}] position: [{position}]")
                if is_local:
                    if self._is_output_connected(self.vjoy_id):
                        if (control := self._output_control(self.vjoy_id, "hat", self.vjoy_input_id)) is not None:
                            control.direction = position
                if is_remote:
                    self.remote_client.send_hat(
                        self._output_key(self.vjoy_id),
                        self.vjoy_input_id,
                        position,
                        client_list=self.client_list,
                        force_remote=force_remote,
                    )

    def pulse_start(
        self,
        device_id: int,
        input_type: InputType,
        input_id: int,
        position: tuple | None = None,
        duration: float = 0,
        interval: float = 0,
        is_local: bool = True,
        is_remote: bool = False,
        force_remote: bool = False,
        iteration_callback: Callable | None = None,
    ):
        """pulse setup"""
        verbose = self.verbose
        if verbose:
            syslog.info(
                f"Pulse START vjoy {device_id} input type: {input_type.name} input id {input_id} position: {position} duration: {duration:0.3f} interval: {interval:0.3f}"
            )
        key = (device_id, input_type, input_id, position)
        worker: PulseWorker
        if key in self.pulse_worker_map:
            worker = self.pulse_worker_map[key]
            if worker.is_running:
                # worker already running - ignore pulse request
                if verbose:
                    syslog.info("\talready pulsing - ignored")
                return
        else:
            args = (
                device_id,
                input_type,
                input_id,
                position,
                is_local,
                is_remote,
                force_remote,
            )
            worker = PulseWorker(duration, interval, self._pulse_on, self._pulse_off, iteration_callback=iteration_callback, data=args)
            self.pulse_worker_map[key] = worker

        if verbose:
            syslog.info("\activate")
        worker.start()

    def pulse_stop(
        self,
        device_id: int,
        input_type: InputType,
        input_id: int,
        position: tuple | None = None,
    ):
        """request a pulse abort"""
        if self.verbose:
            syslog.info(f"Pulse STOP {device_id} button {input_id}")
        key = (device_id, input_type, input_id, position)
        if key in self.pulse_worker_map:
            worker: PulseWorker = self.pulse_worker_map[key]
            del self.pulse_worker_map[key]
            worker.stop()

    def _relative_pulse_on(self, data):
        vjoy_id, vjoy_input_id, is_local, is_remote, force_remote = data
        is_local = is_local and self._is_output_connected(vjoy_id)
        if not (is_local or is_remote):
            return

        with self.lock:
            # value position is now between 0 and 1
            offset = self.direction * self.action_data.relative_value * self.scale_factor

            if self.verbose_extra:
                syslog.info(f"Tick: {offset:0.3f} scale: {self.scale_factor:0.3f}")

            if is_local:
                current = self._get_axis(vjoy_id, vjoy_input_id)
                value = gremlin.util.clamp(current + offset)
                if value != current:
                    self._set_axis(vjoy_id, vjoy_input_id, value, send_flags=(True, False))
                self.action_data.axis_last_value = value
            if is_remote:
                # The receiver adds this delta to its own current position.
                if self.usage_data.is_inverted(self._output_key(vjoy_id), vjoy_input_id):
                    offset = -offset
                self.remote_client.send_relative_axis(
                    self._output_key(vjoy_id),
                    vjoy_input_id,
                    offset,
                    client_list=self.client_list,
                    force_remote=force_remote,
                )

    def _bump_axis(self, is_local, is_remote, force_remote):
        """Pulse in output coordinates, so inversion and curves are applied only once.
        Forces a game re-read of the output by changing the value momentarily for a short duration.
        """
        key = self._output_key(self.vjoy_id)
        axis_id = self.vjoy_input_id
        target = joystick_handling.get_output_target(key)
        current_value = None
        if target is not None and target.kind == "vjoy" and axis_id in target.device.axis_id_map:
            # Opening a fresh vJoy backend resets it. Read the current position first.
            current_value = joystick_handling.get_axis(target.device, axis_id)
        device = joystick_handling.get_output_device(key, target=target) if target is not None else None
        axis = device.axis(axis_id) if device is not None else None
        offset = self.action_data.bump_offset
        delay_ms = self.action_data.bump_delay_ms

        def fallback(prefer_local_output=False):
            if prefer_local_output and axis is not None and axis.last_output is not None:
                return axis.last_output[0]
            startup = joystick_handling.VjoyStart().getStartValue(key, axis_id)
            if startup is not None:
                return startup
            if current_value is not None:
                return current_value
            return axis.value if axis is not None else None

        def start(pulse_key, read, write, find_fallback):
            bump = AxisBump.start(pulse_key, read, write, find_fallback, offset, delay_ms)
            if bump is not None:
                self._axis_bumps[pulse_key] = bump

        if is_remote:
            clients = self.client_list
            start(
                ("remote", key, axis_id),
                lambda: self.remote_client.last_axis_output(key, axis_id),
                lambda value: self.remote_client.send_axis(key, axis_id, value, client_list=clients, force_remote=force_remote),
                lambda: fallback(prefer_local_output=True),
            )

        if is_local and axis is not None:
            start(("local", target.kind, target.out_id, axis_id), lambda: axis.last_output, axis.set_absolute_value, fallback)

    def _set_axis_value(self, force_remote=False):
        """Set the requested axis value or start a fixed-value PID transition."""
        if self._is_output_connected(self.vjoy_id):
            verbose = self.verbose
            if self.action_data.target_use_last:
                # set the output to the current value, but wiggle it so the target app detects a change
                # this is to "reset" an axis to a known value if the target environment changed the input outside of the control data being setn
                # the wiggle value is a small offet to trigger the target game to cause it to retrigger - there has to be a change of the game would not pick it up
                offset = 0.01
                # read the current output value
                value = self.action_data.axis_last_value
                if value is None:
                    # read the last value
                    value = self._get_axis(self.vjoy_id, self.vjoy_input_id)
                    if verbose:
                        syslog.info(f"reading axis value: {value:0.3f}")
                else:
                    if verbose:
                        syslog.info(f"using last axis value: {value:0.3f}")

                wiggle_value = value - offset
                if wiggle_value < -1.0:
                    wiggle_value = value + offset

                self.target_value = value  # value to restore after wiggle

                if verbose:
                    syslog.info(f"VJOY: set last value [{self.vjoy_id}] axis  {self.vjoy_input_id} value: {value:0.3f} wiggle value: {wiggle_value:0.3f}")
                self._write_immediate_fixed_axis(wiggle_value)
                timer = threading.Timer(0.25, self._handle_set_axis_wiggle)
                timer.start()

                return True

            target_value_valid = self.target_value_valid or self.action_data.use_relative_value

            if target_value_valid:
                target_value = self.target_value

                if self.action_data.use_relative_value:
                    # read the current output axis value
                    axis = self._output_control(self.vjoy_id, "axis", self.vjoy_input_id)
                    value = axis.value if axis is not None else 0.0
                    # apply the offset
                    value += target_value
                else:
                    value = target_value

                value = gremlin.util.clamp(value)
                if self.action_data.curve_data is not None:
                    value = gremlin.util.clamp(self.action_data.curve_data.curve_value(value))
                if verbose:
                    syslog.info(f"VJOY: set device [{self.vjoy_id}] axis  {self.vjoy_input_id} value: {value:0.3f}")
                if self.action_data.fixed_pid_enabled:
                    self._set_fixed_pid_target(value, force_remote)
                    return True
                self._write_immediate_fixed_axis(value)

                # remember the last value
                self.action_data.axis_last_value = value
        return True

    # def smooth(self, value, reverse = False, power = 3):
    #     '''
    #         int smoothIt(int from, int to, int val, int power, int reverse) {
    #         float to2;
    #         to2 = to - from;
    #         int ret;
    #         if (reverse == 1) {
    #             ret = (pow((val - from) / to2 - 1, power) + 1) * to2 + from; //
    #             return ret;
    #         } else {
    #             ret = pow((val - from) / to2, power) * to2 + from; //
    #             return ret;
    #         }
    #         }

    #     '''
    #     v_end = 1.0
    #     v_start = 0.0
    #     power = 3
    #     if reverse:
    #         return (pow((value - v_start) / v_end - 1, power) + 1) * v_end + v_start
    #     return pow((value - v_start) / v_end, power) * v_end + v_start

    def _write_radial_hat(self, direction, local, remote, paired):
        if local:
            control = self._output_control(self.vjoy_id, "hat", self.vjoy_input_id)
            if control is not None:
                control.direction = direction
        if remote or paired:
            self.remote_client.send_hat(
                self._output_key(self.vjoy_id), self.vjoy_input_id, direction,
                client_list=self.client_list, force_remote=paired,
            )

    def _release_radial_hat(self):
        if self._radial_routes is not None:
            self._write_radial_hat((0, 0), *self._radial_routes)
            self._radial_routes = None

    def _process_radial_hat(self, event, value, extra_data):
        radial = self.action_data.radial_hat
        axis = radial.secondary
        primary = event.is_axis and event.device_guid == self.hardware_device_guid and event.identifier == self.hardware_input_id
        secondary = event.is_axis and event.device_guid == axis.device_guid and event.identifier == axis.input_id
        if not (primary or secondary or (radial.modifier and radial.modifier.matches(event))):
            return True
        if not axis.device_guid or not axis.input_id or (radial.modifier and not radial.modifier.is_pressed(event)):
            self._release_radial_hat()
            return True
        if not primary:
            for node in (self._latched_container_condition_node, self._latched_action_condition_node):
                if node is not None and not node.execute(event, value, extra_data):
                    self._release_radial_hat()
                    return True

        x = value.current if primary else joystick_handling.get_curved_axis(self.hardware_device_guid, self.hardware_input_id)
        y = value.current if secondary else joystick_handling.get_curved_axis(axis.device_guid, axis.input_id)
        direction = radial.direction(x, y)
        if direction == (0, 0):
            self._release_radial_hat()
            return True

        local, remote = self._send_flags()
        paired = gremlin.remote.remote_control.paired and self._can_broadcast()
        if event.force_remote and self._can_broadcast():
            local, remote = False, True
        routes = (local, remote, paired)
        if self._radial_routes == routes and self._radial_direction == direction:
            return True
        if self._radial_routes != routes:
            self._release_radial_hat()
        self._write_radial_hat(direction, *routes)
        self._radial_routes = routes
        self._radial_direction = direction
        return True

    def process_event(self, event: gremlin.event_handler.Event, action_value: gremlin.actions.Value = None, extra_data=None):
        """runs when a joystick event occurs like a button press or axis movement when a profile is running"""

        if not self._valid:
            if self.verbose:
                syslog.warning(f"VJOY: action [{self.action_data.id}] is disabled due to an invalid configuration state")
            return

        # check the event is ours for latching input scenarios
        if extra_data and "input_item" in extra_data:
            input_item = extra_data["input_item"]
            # ignore calls that are not for our input (latched input scenario with multiple matching triggers)
            if input_item != self.input_item:
                return

        if action_value is None:
            action_value = gremlin.actions.Value(event.value, event.raw_value, event.is_pressed)
        if self.action_mode == VjoyAction.VJoyAxisToHat:
            return self._process_radial_hat(event, action_value, extra_data)
        if self.action_mode == VjoyAction.VJoySetAxisStepped and (
            binding := getattr(self.action_data, "stepped_momentary", None)
        ) and self.action_data._stepped_latched and binding.matches(event):
            for node in (self._latched_container_condition_node, self._latched_action_condition_node):
                if node is not None and not node.execute(event, action_value, extra_data):
                    return True
        override_event = self.action_mode == VjoyAction.VJoyMergeAxis and self.action_data.isMergeOverrideEvent(event)
        if event.is_axis or override_event:
            # axis input
            verbose = self.verbose

            # make sure conditions are valid for latched input
            # the reason is conditions are only evaluated for the actual mapped input, not the latched inputs
            # therfore we need to evaluate the conditions for the latched input as well
            if self.action_data.action_mode == VjoyAction.VJoyMergeAxis and (
                override_event or event.device_guid != self.hardware_device_guid or event.identifier != self.hardware_input_id
            ):
                # event is for a latched input = run conditions if any are applied

                # check for condition applied to container
                if self._latched_container_condition_node:
                    node = self._latched_container_condition_node
                    result = node.execute(event, action_value, extra_data)
                    if not result:
                        return True  # condition failed but functor is ok

                # check for condition applied to this action
                if self._latched_action_condition_node:
                    node = self._latched_action_condition_node
                    result = node.execute(event, action_value, extra_data)
                    if not result:
                        return True  # condition failed but functor is ok

            if override_event:
                # Route the recalculated analog value through the standard axis output path.
                axis_event = gremlin.event_handler.Event(
                    InputType.JoystickAxis, self.hardware_input_id, self.hardware_device_guid,
                    is_axis=True, force_remote=event.force_remote, is_remote=event.is_remote, source=event.source,
                    client_list=event.client_list,
                )
                primary = joystick_handling.get_curved_axis(self.hardware_device_guid, self.hardware_input_id)
                if primary is None:
                    return True
                axis_event.value = axis_event.raw_value = primary
                curves = self.getCurveData(axis_event, gremlin.actions.Value(primary, primary))
                value = self.action_data.get_merged_axis_value(event=event, curves=curves)
                if value is None:
                    return True
                axis_event.value = axis_event.raw_value = axis_event.curve_value = value
                return self._process_event(axis_event, gremlin.actions.Value(value, value), extra_data)

            if event.is_repeater:
                # use the repeater value
                ranged_value = event.value
            else:
                curves = None
                if event.curve_value is not None:
                    # curve data already applied, only apply our own curve if present
                    if self.action_data.curve_data:
                        curves = [self.action_data.curve_data]
                    value = event.curve_value
                    if verbose:
                        source = "input curve value"
                else:
                    # not using curve data, apply all applicable curves
                    curves = self.getCurveData(event, action_value)
                    if verbose:
                        source = "action value"
                    value = action_value.current

                if verbose:
                    curve_count = len(curves) if curves else 0

                # this handles axis merging and applies any curves and axis inversion
                filtered_value = self.action_data.get_filtered_axis_value(value, curves=curves)
                if filtered_value is None:
                    filtered_value = value

                ranged_value = self.action_data.get_ranged_axis_value(filtered_value)

                if ranged_value is None:
                    ranged_value = filtered_value

                if verbose:
                    syslog.info(
                        f"VjoyRemap: using input value source {source}: [{value:0.3f}] -> filtered [{filtered_value:0.3f}] -> range [{ranged_value:0.3f}] applied curves: {curve_count}"
                    )

            action_value = gremlin.actions.Value(value=ranged_value, raw=event.raw_value, is_pressed=event.is_pressed)
            event.curve_value = ranged_value

        if self.action_mode == VjoyAction.VJoySetAxisStepped and self.action_data.step_mode == StepMode.PID:
            return self._process_pid_axis_event(event)
        # if self.action_mode == VjoyAction.VJoySetAxisStepped and self.action_data.step_mode == StepMode.SteppedPID:
        #     # Count every input against the latest target, even when inputs overlap.
        #     # The PID output worker runs independently of this event lock.
        #     with self.lock:
        #         return self._process_event(event, action_value, extra_data)
        return self._process_event(event, action_value, extra_data)

    def _process_event(
        self,
        event: gremlin.event_handler.Event,
        action_value: gremlin.actions.Value,
        extra_data,
    ):
        """runs when a joystick even occurs like a button press or axis movement when a profile is running"""
        is_local, is_remote = self._send_flags()

        verbose = self.verbose
        # verbose = True
        verbose_extra = self.verbose_extra

        # syslog = logging.getLogger("system")
        force_remote = event.force_remote and self._can_broadcast()
        if force_remote:
            # force remote mode on if specified in the event
            is_remote = True
            is_local = False

        auto_complete = True  # assume the functor completes this pass

        self.action_data: VjoyRemap

        input_type = event.getInputType()
        step_binding = getattr(self.action_data, "stepped_momentary", None)
        momentary_secondary = (
            self.action_mode == VjoyAction.VJoySetAxisStepped
            and step_binding is not None and self.action_data._stepped_latched and step_binding.matches(event)
        )
        if momentary_secondary:
            input_type = InputType.JoystickButton
        result = True  # assume functor executes

        if event.is_axis:  # self.input_type == InputType.JoystickAxis:
            # axis response mode

            if verbose:
                syslog.info(
                    f"Value raw: {action_value.raw:0.3f}  current {action_value.current:0.3f}  Event raw: {event.raw_value:0.3f} value: {event.value:0.3f} curve: {event.curve_value:0.3f}"
                )

            axis_mode = self.action_data.axis_mode

            # read the value from the extra data if set
            if extra_data is not None and "value" in extra_data:
                value = extra_data["value"]
            else:
                # use curve value if any
                value = event.curve_value
                if value is None:
                    # use regular value if any
                    value = event.value

                if value is None:
                    return True

            if axis_mode == "relative" and type(value) is int and -1 <= value <= 1:
                value = float(value)
            if not isinstance(value, float):
                if verbose:
                    syslog.error(f"VJOYREMAP: invalid value {value} for axis")
                return

            # axis mode
            match self.action_mode:
                case VjoyAction.VJoyAxisToButton:
                    v1 = self.range_low
                    v2 = self.range_high
                    in_range = gremlin.util.valueInRange(value, v1, v2)
                    # syslog.info(f"axis: {value:0.3f}")
                    is_pressed = None
                    match self.action_data.button_mode:
                        case ButtonOutputMode.Hold:
                            if in_range:
                                if not self.in_range:
                                    # toggle ON
                                    self.in_range = True
                                    is_pressed = True
                                    if verbose:
                                        syslog.info(f"AXIS TO BUTTON: ON in range vjoy {self.vjoy_id} button {self.vjoy_input_id}")

                            else:
                                # not in range
                                if self.in_range:
                                    # toggle OFF
                                    if verbose:
                                        syslog.info(f"AXIS TO BUTTON: OFF out of range vjoy {self.vjoy_id} button {self.vjoy_input_id}")
                                    self.in_range = False
                                    is_pressed = False

                        case ButtonOutputMode.Pulse:
                            input_id = self.vjoy_input_id
                            device_id = self.vjoy_id
                            input_type = InputType.JoystickButton
                            position = None
                            if in_range:
                                if not self.in_range:
                                    self.in_range = True
                                    if verbose:
                                        syslog.info(f"VJOY: trigger start range pulse vjoy {device_id} hat {input_id}")
                                    repeat_interval = self.action_data.pulse_repeat_delay / 1000 if self.action_data.pulse_repeat else -1
                                    self.pulse_start(
                                        device_id,
                                        input_type,
                                        input_id,
                                        position,
                                        self.pulse_delay / 1000,
                                        repeat_interval,
                                        is_local,
                                        is_remote,
                                        force_remote,
                                    )
                                    auto_complete = False
                            else:
                                if self.in_range:
                                    self.in_range = False
                                    if verbose:
                                        syslog.info(f"VJOY: trigger stop range pulse vjoy {device_id} hat {input_id}")
                                    self.pulse_stop(device_id, input_type, input_id, position)
                            return True

                        case ButtonOutputMode.Press:
                            is_pressed = True

                        case ButtonOutputMode.Release:
                            is_pressed = False

                        case _:
                            # do nothing
                            return True

                    if is_pressed is not None:
                        if verbose:
                            syslog.info(f"VJOY: set device [{self.vjoy_id}] button {self.vjoy_input_id} pressed: {is_pressed}")
                        self.action_data.button_last_value = is_pressed
                        if is_local and self._is_output_connected(self.vjoy_id):
                            if (control := self._output_control(self.vjoy_id, "button", self.vjoy_input_id)) is not None:
                                control.is_pressed = is_pressed
                        if is_remote:
                            self.remote_client.send_button(
                                self._output_key(self.vjoy_id),
                                self.vjoy_input_id,
                                is_pressed,
                                client_list=self.client_list,
                            )

                case _:
                    if axis_mode == "absolute":
                        # apply any range function to the raw position

                        if verbose:
                            syslog.info(
                                f"AXIS ABSOLUTE: send vjoy {self.vjoy_id} axis {self.vjoy_input_id} range: [{self.range_low:0.3f},{self.range_high:0.3f}] scale: {self.axis_scaling:0.3f} value: {value:0.3f}"
                            )

                        if verbose:
                            syslog.info(f"VJOY: set device [{self.vjoy_id}] axis  {self.vjoy_input_id} value: {value:0.3f}")

                        if self.action_data.invert_input:
                            value = -value
                        self.action_data.axis_last_value = value
                        self._set_axis(
                            self.vjoy_id,
                            self.vjoy_input_id,
                            value,
                            send_flags=(is_local, is_remote),
                            force_remote=force_remote,
                        )

                    elif axis_mode == "relative":
                        # relative mode

                        relative_input = event.value if event.value is not None else value
                        # A fixed step still needs the physical input's center deadzone.
                        if abs(relative_input) < 0.02:
                            worker = self._relative_pulse_worker
                            if worker is not None and worker.is_running:
                                worker.stop()
                            return True

                        direction = -1 if relative_input < 0 else 1
                        self.scale_factor = abs(relative_input) if self.action_data.use_relative_value else 1.0
                        worker_data = (self.vjoy_id, self.vjoy_input_id, is_local, is_remote, force_remote)
                        if self._relative_pulse_worker is None:
                            self._relative_pulse_worker = PulseWorker(
                                0,
                                max(1, self.action_data.relative_pulse_delay) / 1000,
                                on_callback=self._relative_pulse_on,
                                data=worker_data,
                            )
                        else:
                            self._relative_pulse_worker.data = worker_data

                        if self.action_data.reverse:
                            direction = -direction

                        self.direction = direction
                        if verbose_extra:
                            syslog.info(f"Tick value: {direction * self.scale_factor: 0.3f}")
                        if not self._relative_pulse_worker.is_running:
                            self._relative_pulse_worker.start()

                        return True  # done

        elif self.action_mode == VjoyAction.VJoyHatToButton:
            if isinstance(action_value, tuple):
                position = action_value
            else:
                position = action_value.current

            pressed_positions = list(self.pressed_hat_buttons.keys())
            is_pressed = event.is_pressed  # position != (0,0)
            mode = self.action_data.hat_mode_map[position]

            input_id = self.action_data.hat_map[position]
            device_id = self.vjoy_id
            # sticky = self.action_data.hat_sticky
            if input_id > 0:
                match mode:
                    case ButtonOutputMode.Pulse:
                        if is_pressed:
                            if verbose:
                                syslog.info(f"VJOY: trigger start pulse vjoy {device_id} hat {input_id}")
                            repeat_interval = self.action_data.pulse_repeat_delay / 1000 if self.action_data.pulse_repeat else -1
                            self.pulse_start(
                                device_id,
                                input_type,
                                input_id,
                                position,
                                self.pulse_delay / 1000,
                                repeat_interval,
                                is_local,
                                is_remote,
                                force_remote,
                            )
                            auto_complete = False
                        else:
                            if verbose:
                                syslog.info(f"VJOY: trigger stop pulse vjoy {device_id} hat {input_id}")
                            self.pulse_stop(device_id, input_type, input_id, position)

                            # threading.Timer(0.01, self._fire_pulse, [self.vjoy_id, input_id, self.pulse_delay/1000, self.action_data.pulse_repeat, self.action_data.pulse_repeat_delay/1000]).start()
                    case ButtonOutputMode.Hold:
                        if is_pressed:
                            # release the prior buttons
                            for pressed_position in pressed_positions:
                                if position == pressed_position:
                                    continue
                                release_input_id = self.pressed_hat_buttons[pressed_position]
                                if release_input_id > 0:
                                    if is_local and self._is_output_connected(device_id):
                                        if (control := self._output_control(device_id, "button", release_input_id)) is not None:
                                            control.is_pressed = False
                                    if is_remote:
                                        self.remote_client.send_button(
                                            self._output_key(device_id),
                                            release_input_id,
                                            False,
                                            client_list=self.client_list,
                                        )

                                del self.pressed_hat_buttons[pressed_position]
                    case ButtonOutputMode.Press:
                        is_pressed = True
                        if input_id in self.pressed_hat_buttons:
                            del self.pressed_hat_buttons[input_id]
                    case ButtonOutputMode.Release:
                        is_pressed = False
                        if input_id in self.pressed_hat_buttons:
                            del self.pressed_hat_buttons[input_id]
                    case ButtonOutputMode.NoOp:
                        # do nothing
                        return True

                # press the new button
                self.pressed_hat_buttons[position] = input_id
                self.action_data.button_last_value = is_pressed
                if is_local and self._is_output_connected(device_id):
                    if (control := self._output_control(device_id, "button", input_id)) is not None:
                        control.is_pressed = is_pressed
                if is_remote:
                    self.remote_client.send_button(self._output_key(device_id), input_id, is_pressed, client_list=self.client_list)

            else:
                # release
                match mode:
                    case ButtonOutputMode.NoOp:
                        # do nothing
                        return True
                    case ButtonOutputMode.Press:
                        return True
                    case ButtonOutputMode.Release:
                        return True

                for pressed_position in pressed_positions:
                    input_id = self.pressed_hat_buttons[pressed_position]
                    if input_id > 0:
                        if verbose:
                            syslog.info(f"VJOY: set device [{self.vjoy_id}] button {input_id} pressed: False")
                        if is_local and self._is_output_connected(self.vjoy_id):
                            if (control := self._output_control(self.vjoy_id, "button", input_id)) is not None:
                                control.is_pressed = False
                        if is_remote:
                            self.remote_client.send_button(
                                self._output_key(self.vjoy_id),
                                input_id,
                                False,
                                client_list=self.client_list,
                            )

                    del self.pressed_hat_buttons[pressed_position]

            self.hat_position = position

        elif input_type in VJoyRemapWidget.input_type_buttons:
            # process a button output
            is_paired = remote_control.paired and self._can_broadcast()
            force_remote = force_remote or is_paired

            # determine if event should be fired based on release mode
            is_pressed = event.is_pressed
            trigger = False
            fire_event = (self.action_data.exec_on_release and not is_pressed) or (self.action_data.exec_on_press and is_pressed)

            match self.action_mode:
                case VjoyAction.VJoyButton | VjoyAction.VJoyButtonInverted:
                    match self.action_mode:
                        case VjoyAction.VJoyButton:
                            pressed_value = is_pressed
                        case VjoyAction.VJoyButtonInverted:
                            pressed_value = not is_pressed

                    if not is_pressed and self.action_data.exec_on_release:
                        pressed_value = not pressed_value

                        if is_local and self._is_output_connected(self.vjoy_id):
                            if verbose:
                                syslog.info(f"VJOY: set device [{self.vjoy_id}] button [{self.vjoy_input_id}] pressed: [True]")
                            if (control := self._output_control(self.vjoy_id, "button", self.vjoy_input_id)) is not None:
                                control.is_pressed = pressed_value
                        if is_remote or is_paired:
                            self.remote_client.send_button(
                                self._output_key(self.vjoy_id),
                                self.vjoy_input_id,
                                pressed_value,
                                client_list=self.client_list,
                                force_remote=force_remote,
                            )

                    if self.action_data.exec_on_press and is_pressed:
                        auto_release = False
                        if is_pressed and not self.action_data.ignore_release:
                            if extra_data and "autorelease" in extra_data:
                                auto_release = extra_data["autorelease"]
                            else:
                                auto_release = (
                                    input_type
                                    in [
                                        InputType.Keyboard,
                                        InputType.KeyboardLatched,
                                        InputType.Midi,
                                        InputType.OpenSoundControl,
                                    ]
                                    and self.needs_auto_release
                                )
                            if auto_release:
                                if verbose:
                                    syslog.info(f"VjoyRemap: autorelease enabled for {event!s}")
                                self._register_button_release(
                                    (self.vjoy_id, self.vjoy_input_id),
                                    event,
                                    is_local=is_local,
                                    is_remote=is_remote,
                                    force_remote=force_remote,
                                    activate_on=False,  # released
                                )

                        if verbose:
                            syslog.info(f"\t{self.vjoy_input_id} pressed: {is_pressed}  ignore release: {self.action_data.ignore_release}")
                        trigger = is_pressed or (
                            not auto_release and not is_pressed
                        )  # trigger on press, or on release unless an auto-release was already registered for the release action to avoid double releases
                        if not is_pressed and self.action_data.ignore_release:
                            # ignore release action on press/release modes
                            if verbose:
                                syslog.info("\tignoring release")
                            trigger = False
                    elif not is_pressed:
                        # send a release trigger
                        trigger = True

                    if trigger:
                        if is_local and self._is_output_connected(self.vjoy_id):
                            if verbose:
                                syslog.info(f"\tTrigger vjoy [{self.vjoy_id}] button [{self.vjoy_input_id}] pressed: [{is_pressed}]")
                            if (control := self._output_control(self.vjoy_id, "button", self.vjoy_input_id)) is not None:
                                control.is_pressed = pressed_value
                        if is_remote or is_paired:
                            self.remote_client.send_button(
                                self._output_key(self.vjoy_id),
                                self.vjoy_input_id,
                                pressed_value,
                                client_list=self.client_list,
                                force_remote=is_paired,
                            )
                    else:
                        # indicate no execution
                        result = False
                case VjoyAction.VJoyHat:
                    # hat output when mapped to a button (hold mode)
                    if verbose:
                        syslog.info(f"VJOY: hold hat device [{self.vjoy_id}] hat {self.vjoy_input_id} position: {self.action_data.vjoy_hat_position}")
                    if is_pressed:
                        direction = self.action_data.vjoy_hat_position
                    else:
                        direction = self.action_data.vjoy_hat_return_position
                    if is_local:
                        if self._is_output_connected(self.vjoy_id):
                            if (control := self._output_control(self.vjoy_id, "hat", self.vjoy_input_id)) is not None:
                                control.direction = direction
                        if is_remote or is_paired:
                            self.remote_client.send_hat(
                                self._output_key(self.vjoy_id),
                                self.vjoy_input_id,
                                direction,
                                client_list=self.client_list,
                                force_remote=is_paired,
                            )

                case VjoyAction.VJoyHatPress:
                    # hat ouput when mapped to a button (press only)
                    if verbose:
                        syslog.info(f"VJOY: set hat device [{self.vjoy_id}] hat {self.vjoy_input_id} position: {self.action_data.vjoy_hat_position}")
                    direction = self.action_data.vjoy_hat_position
                    if is_local:
                        if self._is_output_connected(self.vjoy_id):
                            if (control := self._output_control(self.vjoy_id, "hat", self.vjoy_input_id)) is not None:
                                control.direction = direction
                        if is_remote or is_paired:
                            self.remote_client.send_hat(
                                self._output_key(self.vjoy_id),
                                self.vjoy_input_id,
                                direction,
                                client_list=self.client_list,
                                force_remote=is_paired,
                            )

                case VjoyAction.VJoyHatPulse:
                    # hat ouput when mapped to a button (press only)
                    if verbose:
                        syslog.info(f"VJOY: pulse hat device [{self.vjoy_id}] hat {self.vjoy_input_id} position: {self.action_data.vjoy_hat_position}")

                    input_id = self.vjoy_input_id
                    device_id = self.vjoy_id
                    input_type = InputType.JoystickHat
                    position = self.action_data.vjoy_hat_position
                    # pulse action
                    if fire_event:
                        auto_complete = False

                        repeat_interval = self.action_data.pulse_repeat_delay / 1000 if self.action_data.pulse_repeat else -1
                        self.pulse_start(
                            device_id,
                            input_type,
                            input_id,
                            position,
                            self.pulse_delay / 1000,
                            repeat_interval,
                            is_local,
                            is_remote,
                            force_remote,
                        )
                    else:
                        if verbose:
                            syslog.info(f"VJOY: trigger stop pulse vjoy {device_id} button {input_id}")
                        self.pulse_stop(self.vjoy_id, input_type, input_id, position)

                case VjoyAction.VJoyButtonPress:
                    # press button (no auto release)
                    if verbose:
                        syslog.info(f"VJOY: set device [{self.vjoy_id}] button {self.vjoy_input_id} pressed: True")

                    if fire_event:
                        self.action_data.button_last_value = True
                        if is_local and self._is_output_connected(self.vjoy_id):
                            if (control := self._output_control(self.vjoy_id, "button", self.vjoy_input_id)) is not None:
                                control.is_pressed = True
                        if is_remote or is_paired:
                            self.remote_client.send_button(
                                self._output_key(self.vjoy_id),
                                self.vjoy_input_id,
                                True,
                                client_list=self.client_list,
                                force_remote=is_paired,
                            )

                case VjoyAction.VJoyButtonRelease:
                    # release button (no auto release)
                    if verbose:
                        syslog.info(f"VJOY: set device [{self.vjoy_id}] button {self.vjoy_input_id} pressed: False")
                    if fire_event:
                        self.action_data.button_last_value = False
                        if is_local and self._is_output_connected(self.vjoy_id):
                            if (control := self._output_control(self.vjoy_id, "button", self.vjoy_input_id)) is not None:
                                control.is_pressed = False
                        if is_remote or is_paired:
                            self.remote_client.send_button(
                                self._output_key(self.vjoy_id),
                                self.vjoy_input_id,
                                False,
                                client_list=self.client_list,
                                force_remote=is_paired,
                            )

                case VjoyAction.VJoyToggle:
                    # toggle action

                    if fire_event and input_type in [InputType.JoystickButton, InputType.Keyboard] and event.is_pressed:
                        if is_local and self._is_output_connected(self.vjoy_id):
                            button = self._output_control(self.vjoy_id, "button", self.vjoy_input_id)
                            if button is not None:
                                button.is_pressed = not button.is_pressed
                                self.action_data.button_last_value = button.is_pressed
                                if verbose:
                                    syslog.info(f"VJOY: set device [{self.vjoy_id}] button {input_id} pressed: {button.is_pressed}")
                        if is_remote:
                            self.remote_client.toggle_button(
                                self._output_key(self.vjoy_id),
                                self.vjoy_input_id,
                                client_list=self.client_list,
                            )

                case VjoyAction.VJoyPulse:
                    input_id = self.vjoy_input_id
                    device_id = self.vjoy_id
                    input_type = InputType.JoystickButton
                    position = None
                    if verbose:
                        syslog.info(f"VJOY: trigger start pulse vjoy {device_id} button {input_id}")
                    # pulse action
                    if fire_event:
                        auto_complete = False
                        repeat_interval = self.action_data.pulse_repeat_delay / 1000 if self.action_data.pulse_repeat else -1
                        self.pulse_start(
                            device_id,
                            input_type,
                            input_id,
                            position,
                            self.pulse_delay / 1000,
                            repeat_interval,
                            is_local,
                            is_remote,
                            force_remote,
                        )
                    else:
                        if verbose:
                            syslog.info(f"VJOY: trigger stop pulse vjoy {device_id} button {input_id}")
                        self.pulse_stop(self.vjoy_id, input_type, input_id, position)
                case VjoyAction.VJoyInvertAxis:
                    # invert the specified axis
                    if fire_event:
                        self.toggle_reverse()

                case VjoyAction.VJoyBumpAxis:
                    # bump the axis to force a game re-read of the value
                    if fire_event:
                        with output_lock:
                            if self._axis_bumps is not None:
                                self._bump_axis(is_local and not force_remote, is_remote or force_remote, force_remote)

                case VjoyAction.VJoySetAxis:
                    # set the value on the specified axis
                    if fire_event:
                        return self._set_axis_value(event.force_remote)

                case VjoyAction.VJoyRangeAxis:
                    # changes the output range on the target device / axis
                    if fire_event:
                        self.usage_data.set_range(
                            self._output_key(self.vjoy_id),
                            self.vjoy_input_id,
                            self.range_low,
                            self.range_high,
                        )

                case VjoyAction.VJoySetAxisStepped:
                    # process stepped axis request
                    input_type = InputType.JoystickAxis
                    position = None
                    latched = momentary_secondary
                    # verbose = True

                    if self.action_data._stepped_latched and step_binding is None:
                        # latch mode
                        match self.action_data.latched_input_type:
                            case InputType.JoystickButton:
                                # button or hat latching mode (joystick device)
                                if not fire_event:
                                    latched = (
                                        self.action_data._stepped_latched
                                        and event.device_guid == self.action_data.stepped_device_guid
                                        and event.identifier == self.action_data.stepped_input_id
                                    )
                    match self.action_data.step_mode:
                        case StepMode.Velocity:
                            # velocity mode

                            if latched or fire_event or self._pulse_active:
                                identifier = self.action_data.input_item.identifier
                                primary = not momentary_secondary and event.device_guid == self.hardware_device_guid and event.identifier == identifier

                                if primary or latched:
                                    trigger = False
                                    trigger = (event.is_pressed and not self.action_data.exec_on_release) or (
                                        not event.is_pressed and self.action_data.exec_on_release
                                    )
                                    if trigger:
                                        # determine direction we're going
                                        direction = self.action_data.target_step_direction

                                        if self.action_data._target_step_linear_mode:
                                            # linear mode = start pulsing while pressed
                                            self.repeat_interval = self.action_data.pulse_delay / 1000
                                            self.step_direction = direction if primary else -direction
                                            self._start_time = None
                                            self._start_value = self._get_axis(self.vjoy_id, self.vjoy_input_id)
                                            self._pulse_active = True
                                            self._pulse_input_type = input_type
                                            if verbose:
                                                syslog.info(
                                                    f"STEPPED AXIS: start linear update - interval [{self.repeat_interval:0.3f}] Linear velocity mode: [{self.action_data._target_step_linear_mode}]  direction: [{self.step_direction}]"
                                                )

                                            self.pulse_start(
                                                self.vjoy_id,
                                                input_type,
                                                self.vjoy_input_id,
                                                position,
                                                0,
                                                self.repeat_interval,
                                                is_local,
                                                is_remote,
                                                force_remote,
                                            )

                                            if verbose:
                                                syslog.info("\tPulse iterated")
                            else:
                                # release velocity mode - stop pulsing
                                if self._pulse_active:
                                    # stop the updates
                                    if verbose:
                                        syslog.info("STEPPED AXIS: stop linear update")
                                    self.pulse_stop(self.vjoy_id, input_type, self.vjoy_input_id, position)
                                    self._pulse_active = False
                                    self._pulse_input_type = None

                        case StepMode.Stepped | StepMode.SteppedPID:
                            steps = self.action_data.target_step_list
                            if not fire_event or not steps:
                                return True

                            direction = self.action_data.target_step_direction
                            if self.action_data.isInputLatched(event):
                                direction = -direction
                            key = self.getSteppedIndexDataKey()

                            if self.action_data.step_mode == StepMode.SteppedPID:
                                if self._pid_axis is None:
                                    self._start_pid_axis()
                                with self._pid_axis_condition:
                                    if self._pid_axis_stopping or self._pid_axis is None:
                                        return True
                                    index = self._first_step_index(self._pid_axis.target, direction)
                                    position = steps[index]
                                    self._pid_set_target(position, force_remote=force_remote)
                                    self.device.data[key] = index
                            else:
                                current_index = self.device.data.get(key)
                                if current_index is None:
                                    # A curved output cannot be used as the current step position.
                                    position = self.action_data.axis_last_value
                                    if position is None:
                                        position = self._get_axis(self.vjoy_id, self.vjoy_input_id)
                                    index = self._first_step_index(position, direction)
                                else:
                                    index = max(0, min(current_index + direction, len(steps) - 1))
                                    if index == current_index:
                                        return True
                                position = steps[index]
                                self._set_stepped_axis(position, force_remote=force_remote)
                                self.device.data[key] = index
                                self.action_data.axis_last_value = position

                        case StepMode.Encoder:
                            # encoder mode - use a timer to determine the rate of change
                            verbose = self.verbose
                            # verbose = True

                            if event.is_pressed and (fire_event or latched):
                                identifier = self.action_data.input_item.identifier
                                primary = not momentary_secondary and event.device_guid == self.hardware_device_guid and event.identifier == identifier

                                # reverse the direction for the latch
                                direction = self.action_data.encoder_direction if primary else -self.action_data.encoder_direction

                                if self.encoder_timer:
                                    # terminate prior spring back timer if needed
                                    self.encoder_timer.cancel()
                                    self.encoder_timer = None

                                now = time.time()  # current time
                                value = self.encoder.pulse(direction, now)

                                # new position
                                if verbose:
                                    syslog.info(
                                        f"PULSE ENCODER: pressed: [{event.is_pressed}] latched: [{latched}] direction [{direction}]  new value: {value:0.4f}  delay: {now - self._last_time:0.4f}  vjoy_id: {self.vjoy_id} axis_id: {self.vjoy_input_id}"
                                    )
                                self._set_axis(self.vjoy_id, self.vjoy_input_id, value)
                                self._last_time = now
                                self.encoder_target = value

                                # spring action
                                if self.action_data.encoder_mode == EncoderMode.Spring:
                                    # kick off a timer to return to the center location after the timeout
                                    if self.action_data.encoder_spring_timeout > 0:
                                        self.encoder_timer = threading.Timer(
                                            interval=self.action_data.encoder_spring_timeout / 1000.0, function=self._return_encoder_to_center
                                        )
                                        self.encoder_timer.start()

                case (
                    VjoyAction.VJoyDisableLocal
                    | VjoyAction.VJoyDisableRemote
                    | VjoyAction.VJoyEnableLocalOnly
                    | VjoyAction.VJoyEnableRemoteOnly
                    | VjoyAction.VJoyEnableLocalAndRemote
                    | VjoyAction.VJoyEnableLocal
                    | VjoyAction.VJoyEnableRemote
                    | VjoyAction.VJoyToggleRemote
                    | VjoyAction.VJoyEnablePairedRemote
                    | VjoyAction.VJoyDisablePairedRemote
                ):
                    # update remote control mode
                    self.action_data.button_last_value = is_pressed
                    if fire_event:
                        remote_control.mode = self.action_mode

                        result = False
                case _:
                    # basic handling of the button

                    if fire_event:
                        self.action_data.button_last_value = is_pressed
                        if is_local and self._is_output_connected(self.vjoy_id):
                            if verbose:
                                syslog.info(f"VJOY: send local button [{self.vjoy_id}] button: {self.vjoy_input_id} pressed: {is_pressed}")
                            if (control := self._output_control(self.vjoy_id, "button", self.vjoy_input_id)) is not None:
                                control.is_pressed = is_pressed
                        if is_remote:
                            if verbose:
                                syslog.info(f"VJOY: send remote button [{self.vjoy_id}] button: {self.vjoy_input_id} pressed: {is_pressed}")
                            self.remote_client.send_button(
                                self._output_key(self.vjoy_id),
                                self.vjoy_input_id,
                                is_pressed,
                                client_list=self.client_list,
                            )

        elif input_type == InputType.JoystickHat:
            if verbose:
                syslog.info(f"VJOY: set device [{self.vjoy_id}] hat {self.vjoy_input_id} direction: {action_value.current}")
            if is_local and self._is_output_connected(self.vjoy_id):
                if self.verbose:
                    syslog.info(f"VJOY: send local hat: vjoy [{self.vjoy_id}] hat [{self.vjoy_input_id}] value: {action_value.current}")
                if (control := self._output_control(self.vjoy_id, "hat", self.vjoy_input_id)) is not None:
                    control.direction = action_value.current
            if is_remote:
                if self.verbose:
                    syslog.info(f"VJOY: send remote hat: vjoy [{self.vjoy_id}] hat [{self.vjoy_input_id}] value: {action_value.current}")
                self.remote_client.send_hat(
                    self._output_key(self.vjoy_id),
                    self.vjoy_input_id,
                    action_value.current,
                    client_list=self.client_list,
                )

        if auto_complete:
            self.functor_complete.emit()  # indicate completed
        return result

    def _initialize_stepped_axis(self, target: float | None = None):
        """Apply the configured start value and reset every mode's state."""
        self._stop_pid_axis()
        # start target specified or not
        value = self.action_data.axis_start_value if target is None else target
        if not math.isfinite(value):
            value = 0.0
        value = max(-1.0, min(1.0, value))
        self.axis_start_value = value
        self.last_value = value
        self._start_time = None
        self._start_value = value
        self.encoder_target = value
        self.step_index = self.action_data.target_step_start_index
        self.encoder = None
        if self.action_data.step_mode == StepMode.Encoder:
            self.encoder = AcceleratedEncoder(
                initial_value=value,
                min_step=self.action_data.encoder_min_step,
                max_step=self.action_data.encoder_max_step,
                accel_start_hz=self.action_data.encoder_accel_start_hz,
                accel_full_hz=self.action_data.encoder_accel_full_hz,
                curve=self.action_data.encoder_accel_curve,
                frequency_filter=self.action_data.encoder_frequency_filter,
                direction_change_speed_retention=self.action_data.encoder_direction_change_speed_retention,
                frequency_timeout=self.action_data.encoder_frequency_timeout,
            )
        elif self.action_data.step_mode in (StepMode.PID, StepMode.SteppedPID):
            self._start_pid_axis(value)
        if target is None:
            self._set_stepped_axis(value)
        else:
            # Auto starts from the axis's current output, which may already be curved.
            self._set_axis(self.vjoy_id, self.vjoy_input_id, value)
        self.action_data.axis_last_value = value

    def _first_step_index(self, value, direction):
        """Find the adjacent configured step from an arbitrary start value."""
        steps = self.action_data.target_step_list
        if not steps:
            return None
        if direction > 0:
            return next((index for index, step in enumerate(steps) if step > value), len(steps) - 1)
        return next((index for index in range(len(steps) - 1, -1, -1) if steps[index] < value), 0)

    def _start_pid_axis(self, value=None):
        self._stop_pid_axis()
        if value is None:
            value = self.action_data.axis_last_value
            use_step_value = self.action_data.step_mode == StepMode.SteppedPID and self.action_data.curve_data is not None
            if (value is None or not use_step_value) and self._is_output_connected(self.vjoy_id):
                axis = self._output_control(self.vjoy_id, "axis", self.vjoy_input_id)
                value = axis.value if axis is not None else None
        if value is None or not math.isfinite(value):
            value = 0.0
        with self._pid_axis_condition:
            self._pid_axis = gremlin.pid.PIDAxisTransition(
                value,
                response_time=self.action_data.pid_response_time,
                gains=self.action_data.pid_gains,
            )
            self._pid_accelerator = None
            if getattr(self.action_data, "pid_acceleration", False):
                base_step = self.action_data.pid_step
                self._pid_accelerator = AcceleratedEncoder(
                    initial_value=value,
                    min_step=base_step,
                    max_step=min(2.0, base_step * self.action_data.pid_accel_multiplier),
                    accel_start_hz=self.action_data.pid_accel_start_hz,
                    accel_full_hz=self.action_data.pid_accel_full_hz,
                    curve=self.action_data.pid_accel_curve,
                    frequency_timeout=self.action_data.pid_accel_timeout,
                )
            self._pid_axis_stopping = False
            self._pid_force_remote = False

    def _stop_pid_axis(self):
        with self._pid_axis_condition:
            self._pid_axis_stopping = True
            self._pid_axis_condition.notify_all()
            thread = self._pid_axis_thread
        if thread and thread is not threading.current_thread():
            # Axis writes finish before stop returns; no delayed output can
            # leak into the next profile run.
            thread.join()
        with self._pid_axis_condition:
            if self.action_mode == VjoyAction.VJoySetAxis and self._pid_axis is not None:
                with self._fixed_pid_lock:
                    key = self._fixed_pid_key()
                    if self.device.data.get(key) is self._pid_axis:
                        del self.device.data[key]
            self._pid_axis_thread = None
            self._pid_axis = None
            self._pid_accelerator = None
            self._fixed_pid_deadline = None

    @staticmethod
    def _pid_identifier_matches(actual, configured):
        def key_id(value):
            if hasattr(value, "key") and value.key is not None:
                value = value.key
            if hasattr(value, "scan_code") and hasattr(value, "is_extended"):
                return (value.scan_code, value.is_extended)
            return value

        return key_id(actual) == key_id(configured)

    def _process_pid_axis_event(self, event):
        direction = self._step_input_direction(event)
        if direction == 0:
            # No movement needed if direction is 0
            return True

        with self._pid_axis_condition:
            if self._pid_axis_stopping or self._pid_axis is None:
                return True
            if self._pid_accelerator is not None:
                target = self._pid_accelerator.pulse(direction, value=self._pid_axis.target)
            else:
                target = self._pid_axis.target + direction * self.action_data.pid_step
            self._pid_set_target(target, force_remote=event.force_remote)
        return True

    def _step_input_direction(self, event):
        # Implement the logic to determine the step input direction based on the event
        fire_event = (self.action_data.exec_on_press and event.is_pressed) or (self.action_data.exec_on_release and not event.is_pressed)
        secondary = self.action_data.isInputLatched(event)
        if secondary and getattr(self.action_data, "stepped_momentary", None) is not None and not fire_event:
            return 0
        primary = fire_event and not secondary
        if primary:
            return 1
        elif secondary:
            return -1
        return 0

    def get_closest_directed(numbers, target, direction):
        """
        direction =  1: next greatest (or equal) value
        direction = -1: next lowest (or equal) value
        """
        if direction == 1:
            # Keep only numbers greater than or equal to the target
            filtered = [x for x in numbers if x >= target]
            if not filtered:
                return None  # Or raise an error if no higher value exists
            return min(filtered, key=lambda x: abs(x - target))

        elif direction == -1:
            # Keep only numbers less than or equal to the target
            filtered = [x for x in numbers if x <= target]
            if not filtered:
                return None  # Or raise an error if no lower value exists
            return min(filtered, key=lambda x: abs(x - target))

    def _fixed_pid_key(self):
        return ("fixed-pid-transition", self.vjoy_input_id)

    def _write_immediate_fixed_axis(self, value: float):
        with self._fixed_pid_lock:
            self.device.data.pop(self._fixed_pid_key(), None)
            self._set_axis(self.vjoy_id, self.vjoy_input_id, value)

    def _set_fixed_pid_target(self, value: float, force_remote: bool):
        with self._pid_axis_condition:
            if self._pid_axis_stopping:
                return

            with self._fixed_pid_lock:
                # Read in output coordinates, including inversion, after any previous write.
                current = self._get_axis(self.vjoy_id, self.vjoy_input_id)
                duration = self.action_data.fixed_pid_duration
                transition = gremlin.pid.PIDAxisTransition(
                    current,
                    response_time=duration or _PID_MIN_DURATION,
                    tolerance=1e-12 if duration else 1e-5,
                    gains=self.action_data.pid_gains,
                )
                self._pid_axis = transition
                key = self._fixed_pid_key()
                if transition.value == value:
                    self._fixed_pid_deadline = None
                    self.device.data.pop(key, None)
                    self._set_axis(self.vjoy_id, self.vjoy_input_id, value, force_remote=force_remote)
                    self.action_data.axis_last_value = value
                else:
                    self.device.data[key] = transition
                    self._fixed_pid_deadline = time.monotonic() + duration if duration else None
                    self._pid_set_target(value, force_remote=force_remote)
                    return

            self.functor_complete.emit()

    def _write_fixed_pid_axis(self, transition, value, finished):
        with self._fixed_pid_lock:
            key = self._fixed_pid_key()
            if self.device.data.get(key) is not transition:
                return False

            self._set_axis(self.vjoy_id, self.vjoy_input_id, value, force_remote=self._pid_force_remote)
            if finished:
                del self.device.data[key]
            return True

    def _pid_set_target(self, value: float, force_remote: bool = False):
        """Set an absolute PID target and wake the output worker."""
        with self._pid_axis_condition:
            if self._pid_axis_stopping or self._pid_axis is None:
                return True
            self._pid_axis.set_target(value)
            self._pid_force_remote = force_remote
            if self._pid_axis_thread is None or not self._pid_axis_thread.is_alive():
                self._pid_axis_thread = threading.Thread(
                    target=self._pid_axis_loop,
                    name="VJoyPIDAxis",
                    daemon=False,
                )
                self._pid_axis_thread.start()
            self._pid_axis_condition.notify_all()

    def _pid_axis_loop(self):
        last_time = time.monotonic()
        fixed = self.action_mode == VjoyAction.VJoySetAxis
        try:
            with self._pid_axis_condition:
                while not self._pid_axis_stopping:
                    transition = self._pid_axis
                    deadline = self._fixed_pid_deadline
                    if transition.settled and deadline is None:
                        self._pid_axis_condition.wait()
                        last_time = time.monotonic()
                        continue
                    now = time.monotonic()
                    started = deadline - transition.response_time if deadline is not None else last_time
                    elapsed = now - max(last_time, started)
                    last_time = now
                    finished = deadline is not None and now >= deadline
                    if elapsed > 0 or finished:
                        before = transition.value
                        if finished:
                            # Timed transitions land exactly on the target at the deadline.
                            transition.value = transition.target
                        else:
                            transition.advance(elapsed if deadline is not None else min(elapsed, 0.1))

                        value = transition.value
                        if deadline is not None and not finished:
                            # Close any residual PID error gradually as the fixed deadline approaches.
                            blend = max(0.0, 1.0 - 2.0 * (deadline - now) / transition.response_time)
                            value += (transition.target - value) * blend**2 * (3.0 - 2.0 * blend)
                        finished = finished or (deadline is None and transition.settled)
                        if value != before or finished:
                            if not fixed:
                                self._set_stepped_axis(value, force_remote=self._pid_force_remote)
                            elif not self._write_fixed_pid_axis(transition, value, finished):
                                # Another fixed-value command has taken over this output.
                                self._fixed_pid_deadline = None
                                transition.value = transition.target
                                continue
                            self.action_data.axis_last_value = value
                        if finished:
                            self._fixed_pid_deadline = None
                            self.functor_complete.emit()
                    self._pid_axis_condition.wait(0.01)
        except Exception:
            syslog.exception("PID axis transition stopped after an output error")
            with self._pid_axis_condition:
                self._pid_axis_stopping = True

    def _set_stepped_axis(self, position: float, force_remote=False):
        """Convert a step position to an output value at the point of writing the axis."""
        output = position
        if self.action_data.step_mode in (StepMode.Stepped, StepMode.SteppedPID):
            curve_data = self.action_data.curve_data
            if curve_data is not None:
                output = gremlin.util.clamp(curve_data.curve_value(position))
        self._set_axis(self.vjoy_id, self.vjoy_input_id, output, force_remote=force_remote)

    def _return_encoder_to_center(self):
        """called when the timer for encoder pulses has lapsed"""
        self._set_axis(self.vjoy_id, self.vjoy_input_id, 0.0)
        # reset the encoder acceleration and position
        self.encoder.value = 0.0
        self.encoder.reset_acceleration()

    def _set_axis(self, vid: int, axis_id: int, value: float, send_flags=None, force_remote=False):
        """Write the selected axis using routing already resolved by the caller."""
        is_local, is_remote = self._send_flags() if send_flags is None else send_flags
        if force_remote and self._can_broadcast():
            is_local, is_remote = False, True
        if self.usage_data.is_inverted(self._output_key(vid), axis_id):
            value = -value
        if is_local:
            axis = self._output_control(vid, "axis", axis_id)
            if axis is not None:
                if self.verbose:
                    syslog.info(f"VJOY: send local axis: vjoy [{vid}] axis [{axis_id}] value: {value:0.03f}")
                axis.value = value
        if is_remote:
            if self.verbose:
                syslog.info(f"VJOY: send remote axis: vjoy [{vid}] axis [{axis_id}] value: {value:0.03f}")
            self.remote_client.send_axis(
                self._output_key(vid),
                axis_id,
                value,
                client_list=self.client_list,
                force_remote=force_remote,
            )

    def _get_axis(self, vid: int, axis_id: int) -> float:
        """gets the axis value using the inversion factor"""
        axis = self._output_control(vid, "axis", axis_id)
        value = axis.value if axis is not None else 0.0
        inverted = self.usage_data.is_inverted(self._output_key(vid), axis_id)
        if inverted:
            value = -value
        return value

    def _handle_set_axis_wiggle(self):
        """handles the axis set value after a wiggle value send"""
        value = self.target_value
        self._set_axis(self.vjoy_id, self.vjoy_input_id, value)

    def relative_axis_thread(self):
        if self._is_output_connected(self.vjoy_id):
            axis = self._output_control(self.vjoy_id, "axis", self.vjoy_input_id)
            if axis is None:
                return
            self.thread_running = True
            self.axis_value = axis.value
            is_local, is_remote = self._send_flags()
            wait_event = threading.Event()
            while self.thread_running:
                try:
                    # If the vjoy value has was changed from what we set it to
                    # in the last iteration, terminate the thread
                    change = axis.value - self.axis_value
                    if abs(change) > 0.0001:
                        self.thread_running = False
                        self.should_stop_thread = True
                        return

                    self.axis_value = max(-1.0, min(1.0, self.axis_value + self.axis_delta_value))

                    value = self.axis_value

                    if is_local:
                        if self.verbose:
                            syslog.info(f"VJOY: send local relative axis: vjoy [{self.vjoy_id}] axis [{self.vjoy_input_id}] value: {value:0.03f}")
                        axis.value = value
                    if is_remote:
                        if self.verbose:
                            syslog.info(f"VJOY: send remote relative axis: vjoy [{self.vjoy_id}] axis [{self.vjoy_input_id}] value: {value:0.03f}")
                        self.remote_client.send_axis(
                            self._output_key(self.vjoy_id),
                            self.vjoy_input_id,
                            value,
                            client_list=self.client_list,
                        )
                    # remember the last value
                    self.action_data.axis_last_value = value

                    if self.should_stop_thread and self.thread_last_update + 1.0 < time.time():
                        self.thread_running = False
                    if self.thread_running:
                        wait_event.wait(0.001)

                except gremlin.error.VJoyError:
                    self.thread_running = False
        else:
            self.thread_running = False

        self.functor_complete.emit()  # indicate completed


class MergeData:
    """defines a merge axis input"""

    def __init__(
        self,
        device_id=None,
        input_id=None,
        operation: MergeOperationType = MergeOperationType.Center,
        invert=False,
    ):

        device = gremlin.joystick_handling.getDevice(device_id) if device_id is not None else None
        if device:
            self._device_id = device.device_id
            self._device_guid = device.device_guid
        else:
            self._device_id = None
            self._device_guid = None

        self._input_id = input_id
        self.operation = operation
        self.invert = invert
        self.blend_weight = 50
        self.override_binding = None
        self.id = gremlin.util.get_guid()
        self.curve_data = None  # curve applied to the merged axis
        self.callback = None  # axis callback - holds the update callback when an axis input changes to update the curve

    @property
    def key(self) -> tuple:
        return (self._device_id, self._input_id)  # unique key

    @property
    def keyOp(self) -> tuple:
        """gets a key that includes the operation to conduct"""
        return (self._device_id, self._input_id, self.operation)  # unique key

    @property
    def override_input(self):
        if self.operation == MergeOperationType.SwitchOverride and self.override_binding is not None:
            return self.override_binding.input
        return None

    def matches_override_event(self, event):
        return self.operation == MergeOperationType.SwitchOverride and self.override_binding is not None and self.override_binding.matches(event)

    def override_is_pressed(self, event):
        return self.override_binding is not None and self.override_binding.is_pressed(event)

    @property
    def device_id(self):
        return self._device_id

    @property
    def device_guid(self):
        return self._device_guid

    @device_id.setter
    def device_id(self, value):
        self._device_id = gremlin.util.normalize_guid(value)
        self._device_guid = gremlin.util.parse_guid(value)

    @device_guid.setter
    def device_guid(self, value):
        self._device_id = gremlin.util.normalize_guid(value)
        self._device_guid = value

    @property
    def input_id(self):
        return self._input_id

    @input_id.setter
    def input_id(self, value):
        self._input_id = value

    def __hash__(self):
        return hash(self.id)

    def __eq__(self, other):
        if other is None:
            return False
        if self.device_id != other.device_id:
            return False
        return self.input_id == other.input_id

    def to_xml(self):
        """saves data to xml and return that xml node"""
        node = ElementTree.Element("merge-data")
        node.set("binding-id", self.id)
        node.set("device-id", self.device_id)
        node.set("input-id", safe_format(self.input_id, int))
        operation = MergeOperationType.to_string(self.operation)
        node.set("operation", safe_format(operation, str))
        node.set("invert", safe_format(self.invert, bool))
        if self.operation == MergeOperationType.WeightedBlend or self.blend_weight != 50:
            node.set("blend-weight", str(self.blend_weight))
        if self.override_binding is not None:
            node.append(self.override_binding.to_xml("override-input"))
        device = gremlin.joystick_handling.getDevice(self.device_id)
        if device is None:
            syslog.error(f"MERGE DATA: Unable to get device for id {self.device_id}")
            comment = f"Unknown device: {self.device_id} Operation: [{operation}]"
        else:
            comment = f"Merged Device: {device.name}/[{self.device_id}] Axis: [{self.input_id}]/{device.get_axis_name(self.input_id)} Operation: [{operation}]"
        node_comment = ElementTree.Comment(comment)
        node.append(node_comment)
        if self.curve_data:
            curve_node = self.curve_data._generate_xml()
            node.append(curve_node)
        return node

    def from_xml(self, node, extra_data=None):
        """read node data from xml"""
        if not node.tag == "merge-data":
            return
        device_id = safe_read(node, "device-id", str, "")
        if not device_id:
            return
        self.id = node.get("binding-id") or self.id
        device_id = gremlin.util.normalize_guid(device_id)
        device_guid = gremlin.util.parse_guid(device_id)
        self.device_id = device_id
        self.device_guid = device_guid
        self.input_id = safe_read(node, "input-id", int, 1)
        if "operation" in node.attrib:
            op_str = node.get("operation")
            if gremlin.util.isNumeric(op_str):
                # legacy
                self.operation = MergeOperationType(int(op_str))
            else:
                self.operation = MergeOperationType.to_enum(op_str)
        else:
            self.operation = MergeOperationType.Center  # default

        self.invert = safe_read(node, "invert", bool, False)
        self.blend_weight = max(0, min(100, safe_read(node, "blend-weight", int, 50)))
        self.override_binding = MomentaryBinding.from_xml(node.find("override-input"))

        for child in node:
            if child.tag == "curve-data":
                # curve data node
                curve_data = gremlin.curve_handler.AxisCurveData()
                curve_data._parse_xml(child)
                self.curve_data = curve_data


class RadialHat:
    """Map clockwise sectors, starting at east, from DirectInput coordinates."""

    directions = ((1, 0), (1, -1), (0, -1), (-1, -1), (-1, 0), (-1, 1), (0, 1), (1, 1))

    def __init__(self):
        self.secondary = MergeData()
        self.ways = 8
        self.inner = 0.95
        self.outer = 1.0
        self.modifier = None

    def direction(self, x, y):
        if x is None or y is None or not math.isfinite(x) or not math.isfinite(y):
            return (0, 0)
        radius = min(math.hypot(x, y), 1.0)
        if not radius or not self.inner <= radius <= self.outer:
            return (0, 0)
        sector = math.floor(math.atan2(y, x) * self.ways / math.tau + 0.5)
        return self.directions[(sector % self.ways) * (8 // self.ways)]

    def read_xml(self, node):
        self.ways = 4 if node.get("hat-ways") == "4" else 8
        inner = safe_read(node, "inner-radius", float, 0.95)
        outer = safe_read(node, "outer-radius", float, 1.0)
        if 0 <= inner <= outer <= 1:
            self.inner, self.outer = inner, outer
        if device_id := node.get("y-device"):
            self.secondary.device_id = device_id
            self.secondary.input_id = safe_read(node, "y-axis", int, 0)
        self.modifier = MomentaryBinding.from_xml(node.find("hat-modifier"))

    def write_xml(self, node):
        node.set("hat-ways", str(self.ways))
        node.set("inner-radius", str(self.inner))
        node.set("outer-radius", str(self.outer))
        if self.secondary.device_id and self.secondary.input_id:
            node.set("y-device", self.secondary.device_id)
            node.set("y-axis", str(self.secondary.input_id))
        if self.modifier is not None:
            node.append(self.modifier.to_xml("hat-modifier"))


class VjoyRemap(gremlin.input_item.AbstractAction):
    """Action remapping physical joystick inputs to vJoy inputs."""

    name = "Virtual Remap"
    aliases: list[str] = ["Vjoy Remap", "Map to Vjoy", "Map to Virtual"]
    tag = "vjoyremap"
    hint = """Advanced VJOY mapper.
This action maps an input to a VJOY device.
Supports axis merging, curved output, command, hat and button mappings.
"""

    # trigger condition (trigger_on_press, trigger_on_release)
    default_button_activation = (True, True)

    functor = VJoyRemapFunctor
    widget = VJoyRemapWidget

    def __init__(self, container, extra_data: dict | None = None):
        """vjoyremap action block"""
        super().__init__(container, extra_data=extra_data)
        self.parent = container
        self.setPriority(9)

        self.id_changed.connect(self._on_id_changed)

        state = gremlin.joystick_handling.VirtualDeviceUsageState()
        state.registerAction(self.id)

        # syslog.info(f"VJOY REMAP: create action [{self.id}]")

        self.virtual_device_map = (
            None  # list of all virtual devices that can be used as output   [device_type:DeviceType][index:int] -> device : dinput.DeviceSummary
        )
        self._virtual_device = None  # the actual virtual device object assigned to the action output
        self.refresh_virtual_inputs()  # this also picks a default device

        self._vjoy_id = gremlin.joystick_handling.getVjoyFirstIndex()  # default vjoy device
        self._vjoy_input_id: int = 1
        self._vjoy_axis_id = 1
        self._virtual_button_id = 1

        self.vjoy_hat_id = 1
        self.vjoy_hat_position = (0, 0)  # hat position as a tuple
        self.vjoy_hat_return_position = (
            0,
            0,
        )  # hat return position - center is the default

        if extra_data:
            # populate from data if provided
            if "vjoy_id" in extra_data:
                self._vjoy_id = extra_data["vjoy_id"]
                self._virtual_device = gremlin.joystick_handling.getDeviceFromVjoyId(self._vjoy_id)
            if "vjoy_input_id" in extra_data:
                self._vjoy_input_id = extra_data["vjoy_input_id"]
            if "vjoy_axis_id" in extra_data:
                self._vjoy_axis_id = extra_data["vjoy_axis_id"]
            if "vjoy_hat_id" in extra_data:
                self.vjoy_hat_id = extra_data["vjoy_hat_id"]
            if "vjoy_hat_position" in extra_data:
                self.vjoy_hat_position = extra_data["vjoy_hat_position"]
            if "vjoy_hat_return_position" in extra_data:
                self.vjoy_hat_return_position = extra_data["vjoy_hat_return_position"]

        self.usage_data = gremlin.joystick_handling.VirtualDeviceUsageState()
        input_type: InputType = self.get_input_type()
        if input_type in (InputType.ModeControl, InputType.VirtualButton):
            input_type = InputType.JoystickButton
        self._input_type = input_type
        self.device_guid = self.hardware_device_guid
        self.input_id = self.hardware_input_id

        # default hat map table setup and default mapping for new hats
        self.hat_map = {}  # map of button id keyed by hat position tuple
        self.hat_positions = list(vjoy.vjoy.Hat.to_continuous_direction.keys())
        # self.hat_positions.remove((0,0)) # remove center position
        self.hat_mode_map = {}  # bool table keyed by hat position
        self.hat_sticky = False  # determines if hats are sticky or not - sticky means all positions are active until all returns to the center position
        button_id = 1
        for position in self.hat_positions:
            self.hat_map[position] = button_id
            if position == (0, 0):
                self.hat_mode_map[position] = ButtonOutputMode.NoOp  # center do nothing
            else:
                self.hat_mode_map[position] = ButtonOutputMode.Hold  # hold by default
            button_id += 1

        self.sync_on_start = (
            True  # true if the value should sync on profile start to synchronize with input (on by default as it's generally a desired behavior)
        )
        self.sync_mode = SyncMode.Ignore  # ignore by default

        self._reverse: bool = False
        self.axis_mode = "absolute"
        self.invert_input = False
        self.axis_scaling: float = 1.0
        self.axis_start_value: float = 0.0  # start value if sync mode is set to default and the output is an axis
        self.axis_last_value = None  # last axis value

        self.curve_data = None  # present if curve data is needed

        self.button_start_value: bool = False  # start button value if output to button is selected (if sync mode is set to default) - default is TURN OFF
        self.button_last_value: bool = None  # last button sent

        _config = gremlin.config.Configuration()
        self._grid_visible = None

        self.exec_on_press = True  # true if trigger should execute on input press event
        self.exec_on_release = False  # true if trigger should execute on input release event

        self._paired: bool = False

        self.auto_release = False  # true if we should do an auto-release (only means anything on momentary inputs)
        self.ignore_release = False  # true if the button release should be ignored

        self.radial_hat = RadialHat()
        self._merge_data = []  # list of merged axes

        self.invert_merged_output = False  # true if merged axis output is inverted

        self.output_range_min: float = -1.0  # min for merged output
        self.output_range_max: float = 1.0  # max for merged output
        self.merge_invert: bool = False  # inversion flag for merged output
        self.merged = False

        # default mode
        self._action_mode = VjoyAction.VJoyButton
        self.pid_step = 0.05
        self.pid_response_time = 1.0
        self.pid_kp, self.pid_ki, self.pid_kd = gremlin.pid.PIDAxisTransition.DEFAULT_GAINS
        self.pid_acceleration = False
        self.pid_accel_multiplier = 4.0
        self.pid_accel_start_hz = 2.0
        self.pid_accel_full_hz = 12.0
        self.pid_accel_curve = 2.0
        self.pid_accel_timeout = 0.75
        self.step_mode = StepMode.Stepped  # default stepping mode when action mode is set to VjoyAction.VJoySetAxisStepped

        # encoder configuration
        self.encoder_mode = EncoderMode.Relative  # default encoder mode
        self.encoder_tick = 0.01  # default encoder tick value
        self.encoder_direction = 1  # default encoder direction (clockwise)
        self.encoder_accel_start_hz = 2.0  # default encoder acceleration start frequency (pulses per second)
        self.encoder_accel_full_hz = 30.0  # default encoder acceleration full frequency (pulses per second)
        self.encoder_frequency_filter = 0.0  # default encoder frequency filter
        self.encoder_direction_change_speed_retention = 0.0  # default encoder direction change speed retention
        self.encoder_frequency_timeout = 250  # default encoder frequency timeout (ms)
        self.encoder_spring_timeout = 1000.0  # default delay (ms) after last pulse to spring back to zero if the encoder is in spring mode
        self.encoder_min_step = 0.005  # minimum step for the encoder at min speed
        self.encoder_max_step = 0.1  # maximum step for the encoder at full speed
        self.encoder_accel_curve = 2.0

        self._latched_keys = []  # secondary input latched keys
        self.latched_input_type = InputType.KeyboardLatched

        self.button_range_min = -1.0  # axis to button range min
        self.button_range_max = 1.0  # axis to button range max
        self.button_mode = ButtonOutputMode.Hold

        is_axis = self.input_is_axis()

        # pick an appropriate default action set for the type of input this is
        if is_axis:
            # input is setup as an axis
            self._action_mode = VjoyAction.VJoyAxis
        elif self.input_type in VJoyRemapWidget.input_type_buttons:
            self._action_mode = VjoyAction.VJoyButton
        elif self.input_type == InputType.JoystickHat:
            self._action_mode = VjoyAction.VJoyHat

        self.current_state = 0  # toggle value for the input 1 means set, any other value means not set for buttons
        self.pulse_delay = 125  # pulse delay
        self.pulse_repeat_delay = 125  # pulse repeat delay (time between pulses)
        self.pulse_repeat = False  # true if pulses repeat

        self.target_value = 0.0
        self.target_step_index_map = {}  # map of step indices to values, -1 for auto mode

        self._target_step_list = [
            -1,
            -0.5,
            0,
            0.5,
            1,
        ]  # list of values to send - if empty - uses the fixed target_value
        self.rebuildStepIndexMap()

        self._current_step_index = 0  # index of last value sent
        self._target_step_start_index = -1  # start index when profile is loaded (initial step) = -1 means closest value to the current value
        self._last_step_start_index = -1  # last step start index used (not persisted)
        self._target_step_direction = 1  # direction of stepping, +1 or -1

        self._target_step_interval = 0.1  # interval for linear stepping
        self._target_step_delta = 0.01  # delta when in manual pulse mode
        self._target_step_linear_mode = True  # true if using velocity/acceleration mode controller for simple up/down
        self._target_step_velocity = 0.01  # rate of change per second for accelerated mode
        self._target_step_acceleration = 2.0  # acceleration for the rate of change
        self._stepped_latched = True  # true if the step down latching is enabled

        self.target_value_valid = True
        self.target_is_relative = False  # true if the set value axis is a relative value (+ or -)
        self.target_use_last = False  # true if the last sent axis value is sent again
        self.bump_offset = 0.1
        self.bump_delay_ms = 125
        self.fixed_pid_enabled = False
        self.fixed_pid_duration = 0.0
        self.relative_value = 0.2  # relative value to add or remove
        self.relative_pulse_delay = 100  # relative pulse delay in miliseconds
        self.use_relative_value = False  # true if set value should use relative value
        self._stepped_device_id: str = None  # device of the down step action to latch
        self._stepped_device_guid: dinput.GUID = None  # device GUID of the down step device
        self.stepped_input_type = None
        self.stepped_hat_direction: tuple = (0, 0)  # hat position of the down step action to latch when mapping to a hat input
        self.stepped_input_id: int = None  # input of the down step action to latch
        self.stepped_momentary = None

        self.override_input_type = None  # manual input type override

        # trim curves
        curve = gremlin.curve_handler.AxisCurveData()
        self.trim_curve = curve

    def isInputPrimary(self, event) -> bool:
        """true if the event received is the primary input trigger for the action"""
        if self.hardware_raw_input_type in (InputType.Keyboard, InputType.KeyboardLatched):
            return self.hardware_input_id.latched
        return event.device_guid == self.hardware_device_guid and event.identifier == self.hardware_input_id

    def isInputLatched(self, event) -> bool:
        """true if the event received is the latched input trigger for the action"""
        if self._stepped_latched:
            if binding := getattr(self, "stepped_momentary", None):
                return binding.matches(event)
            match self.stepped_input_type:
                case InputType.JoystickButton:
                    return event.device_guid == self._stepped_device_guid and event.identifier == self.stepped_input_id
                case InputType.JoystickHat:
                    return (
                        event.device_guid == self._stepped_device_guid
                        and event.identifier == self.stepped_input_id
                        and event.value == self.stepped_hat_direction
                    )
                case InputType.Keyboard | InputType.KeyboardLatched:
                    for key in self._latched_keys:
                        if key.latched:
                            return True

        return False

    @property
    def target_step_list(self) -> list[float]:
        return self._target_step_list

    @target_step_list.setter
    def target_step_list(self, value: list[float]):
        assert isinstance(value, list), "target_step_list must be a list of floats"
        if __debug__:
            for v in value:
                assert isinstance(v, (int, float)), "target_step_list must be a list of floats"
        self._target_step_list = value
        self.rebuildStepIndexMap()

    def hasOutput(self) -> bool:
        """returns whether this action has output"""
        return True

    def _on_id_changed(self, old_id: str, new_id: str):
        """called when the id changes"""
        # syslog.info(f"VJOY REMAP: action id changed from [{old_id}] to [{new_id}]")
        state = gremlin.joystick_handling.VirtualDeviceUsageState()
        state.unregisterAction(old_id)
        state.registerAction(new_id)
        self.update_button_used()

    @property
    def key(self):
        """unique key for this action"""
        return self.id

    @property
    def latched_keys(self):
        if self.latched_input_type in (InputType.Keyboard, InputType.KeyboardLatched):
            return self._latched_keys
        # no latched keys in button mode
        return []

    def setKeys(self, value):
        self._latched_keys.clear()
        latch_key = gremlin.keyboard.Key.fromKeys(value)
        self._latched_keys = [latch_key] if latch_key else []

    def addKey(self, key):
        if key not in self._latched_keys and key is not self:
            self._latched_keys.append(key)

    def removeKey(self, key):
        if key in self._latched_keys:
            self._latched_keys.remove(key)

    def actionDeleted(self):
        """called if the action is being deleted"""
        if VjoyAction.is_button_action(self.action_mode):
            state = gremlin.joystick_handling.VirtualDeviceUsageState()
            state.set_usage_state(self.virtual_device_guid, self._vjoy_input_id, self.key, False)
            state.unregisterAction(self.id)
        super().actionDeleted()

    @property
    def vjoy_id(self) -> int:
        """returns the VJOY device id"""
        return self._vjoy_id

    @property
    def virtual_id(self):
        """virtual device number"""
        return self.virtual_device.virtual_id if self.virtual_device else -1

    @property
    def virtual_device_guid(self) -> dinput.GUID:
        """virtual device GUID"""
        return self.virtual_device.device_guid if self.virtual_device else None

    @property
    def virtual_device(self) -> dinput.DeviceSummary:
        """gets the virtual device for this action"""
        return self._virtual_device

    @virtual_device.setter
    def virtual_device(self, device: dinput.DeviceSummary):
        """sets the virtual device for this action"""
        if device:
            self._virtual_device = device

    @property
    def input_type(self) -> InputType:
        return self._input_type

    @input_type.setter
    def input_type(self, value: InputType):
        if self._input_type != value:
            if self._input_type == InputType.JoystickButton:
                # notify of button usage change for the tracking
                el = gremlin.event_handler.EventListener()
                el.vjoy_button_usage.emit(self.virtual_id, self._vjoy_input_id, False, self.key)

            self._input_type = value

            if self._input_type == InputType.JoystickButton:
                el = gremlin.event_handler.EventListener()
                el.vjoy_button_usage.emit(self.virtual_id, self._vjoy_input_id, True, self.key)

    @property
    def vjoy_button_id(self) -> int:
        return self._vjoy_input_id

    @vjoy_button_id.setter
    def vjoy_button_id(self, value: int):
        self._vjoy_input_id = value

    @property
    def virtual_input_id(self) -> int:
        """returns the virtual input id for this action"""
        return self._virtual_button_id

    @virtual_input_id.setter
    def virtual_input_id(self, value: int):
        """sets the virtual input id for this action"""
        self._virtual_button_id = value

    @property
    def axis_start_value_enabled(self) -> bool:
        """true if the axis start value is enabled"""
        return self.sync_mode == SyncMode.Default and self.action_mode == VjoyAction.VJoyAxis

    def queueAxisEvent(self):
        """queues an axis event on demand to force updates"""
        input_type = self.get_input_type()
        if input_type == InputType.JoystickAxis:
            sd = gremlin.event_handler.AxisState()
            device_guid = self.hardware_device_id
            input_id = self.hardware_input_id
            sd.queueAxisEvent(device_guid, input_id)
            if self.action_mode == VjoyAction.VJoyMergeAxis:
                for data in self._merge_data:
                    if data.callback:
                        d_device_id, d_input_id = data.key
                        values = sd.getAxisValues(d_device_id, d_input_id)
                        if values:
                            data.callback(values.actual)

    def ensureMergeData(self):
        """ensures that the merge data list is initialized"""
        if not self._merge_data:
            # ensure the merge data has at least one entry
            self._merge_data = [MergeData()]

    def addMergeData(self, merge_data: MergeData):
        """adds merge data for handling merged axis events"""
        self._merge_data.append(merge_data)

    def removeMergeData(self, merge_data: MergeData):
        """removes merge data for handling merged axis events"""
        if merge_data in self._merge_data:
            self._merge_data.remove(merge_data)

    @property
    def merge_data(self):
        """returns the merge data list"""
        return self._merge_data

    @property
    def target_step_auto(self) -> bool:
        """returns true if the target step is set to auto"""
        return self._target_step_start_index == -1

    @property
    def target_step_direction(self) -> int:
        return self._target_step_direction

    @target_step_direction.setter
    def target_step_direction(self, value: int):
        self._target_step_direction = value

    @property
    def target_step_start_index(self) -> int:
        """initial step when profile starts"""
        return self._target_step_start_index

    @target_step_start_index.setter
    def target_step_start_index(self, value: int):
        self._target_step_start_index = value
        self._current_step_index = value

    @property
    def last_step_start_index(self) -> int:
        """returns the last step start index"""
        return self._last_step_start_index

    @last_step_start_index.setter
    def last_step_start_index(self, value: int):
        self._last_step_start_index = value

    def rebuildStepIndexMap(self):
        """rebuilds the target step index map from the target step list"""
        self.target_step_index_map = {}
        self.target_step_list.sort()  # sort the target step list before rebuilding the index map
        for index, value in enumerate(self.target_step_list):
            self.target_step_index_map[index] = value
        self.target_step_index_map[-1] = 0

    def is_scaled(self):
        """true if the axis output is scaled"""
        return abs(self.output_range_min - self.output_range_max) != 2.0

    def get_input_type(self, override=True):
        if override and self.override_input_type is not None:
            return self.override_input_type
        elif hasattr(self.parent, "get_input_type"):
            input_type = self.parent.get_input_type()
            if input_type is not None:
                return input_type
        return super().get_input_type()

    def refresh_virtual_inputs(self):
        """updates virtual input devices device map"""
        self.virtual_device_map = gremlin.joystick_handling.virtual_device_map()
        if self.virtual_device is None:
            # pick the first one if it exists
            for device_type in self.virtual_device_map:
                if self.virtual_device_map[device_type]:
                    for device in self.virtual_device_map[device_type].values():
                        self.virtual_device = device
                        return

    def get_raw_axis_value(self):
        input_id = self.hardware_input_id
        if self.input_is_hardware() or isinstance(input_id, int):
            # Plugin axes use numeric IDs and share the joystick axis lookup.
            return gremlin.joystick_handling.get_curved_axis(self.hardware_device_guid, input_id)
        read_axis = getattr(input_id, "getAxisValue", None)
        return read_axis() if callable(read_axis) else None

    def get_merged_axis_value(self, event=None, curves=None, channels=False):
        """Compute the final output from all merge inputs, including output scaling."""
        if self.action_mode != VjoyAction.VJoyMergeAxis:
            return event.value if event is not None else self.get_filtered_axis_value(curves=curves, channels=channels)
        values = self.get_filtered_axis_value(curves=curves, channels=True, event=event)
        if values is None:
            return None
        ranged_value = self.get_ranged_axis_value(values.actual)
        if ranged_value is not None:
            values.actual = ranged_value
        return values if channels else values.actual

    def getMergedValue(self) -> float:
        return self.get_filtered_axis_value()

    def get_filtered_axis_value(self, value: float | None = None, curves: list | None = None, channels=False, event=None) -> float:
        """computes the output value for the current configuration - applies curves if curves are provided
        if channels is enabled, returns the data as an AxisValue object with channels
        For a merge event, use its value for the matching input and read the remaining axes.
        """
        config = gremlin.config.Configuration()
        verbose = config.verbose_mode_merge or (config.verbose_mode_curve and gremlin.shared_state.is_running) or config.verbose_mode_vjoy
        curve_value = None
        merged_values = None

        if self.action_mode == VjoyAction.VJoyMergeAxis:
            # always start with the primary axis input regardless of the event / how it was triggered so all are updated
            value = gremlin.joystick_handling.get_curved_axis(self.hardware_device_guid, self.hardware_input_id)  # current value

        if verbose:
            device = gremlin.joystick_handling.getDevice(self.hardware_device_guid)
            if not device:
                syslog.warning(f"Unable to find device: [{gremlin.util.normalize_guid(self.hardware_device_guid)}]")
                return None
            input_id = self.hardware_input_id
            if not isinstance(input_id, int):
                input_id = 1  # compound input like OSC or MIDI or other non-integer input types

            device_stub = f"[{device.name}/{device.get_axis_name(input_id)}]"

        if value is not None:
            if verbose:
                source = f"{device_stub} from value"
            axis_value = value
        else:
            if verbose:
                source = f"{device_stub} get hardware value"
            # get the calibrated, curved input (if input is curved and calibrated)
            axis_value = gremlin.joystick_handling.get_curved_axis(self.hardware_device_guid, self.hardware_input_id)
            if axis_value is None:
                # not an axis type or device not found
                return None

        if isinstance(axis_value, list) and axis_value:
            axis_value = axis_value[0]

        value = axis_value
        raw_value = value

        if not curves:
            # process curves
            curves = [self.curve_data] if self.curve_data else []

        if self.action_mode == VjoyAction.VJoyAxis:
            # plain axis

            if curves:
                if verbose:
                    curve_msg = f"Applying {len(curves)} curves: "

                for curve_data in curves:
                    curve_value = curve_data.curve_value(value)  # remember to make sure curve_data had curve_update() called or the data will be incorrect

                    if verbose:
                        curve_msg += f"[{value:0.3f} -> [{curve_value:0.3f}] |"
                    value = curve_value

                if verbose:
                    syslog.info(f"VJOY AXIS Filter: applied curve: {curve_msg} final curve value: {curve_value:0.3f}  input: {raw_value:0.3f}")

            # apply scale or invert to input
            is_scaled = self.is_scaled()
            is_reverse = self.reverse
            if is_scaled or is_reverse:
                value = scale_to_range(
                    value,
                    target_min=self.output_range_min,
                    target_max=self.output_range_max,
                    invert=is_reverse,
                )
                if verbose:
                    syslog.info(
                        f"VJOY AXIS Filter: using source: [{source}] applied filter: [{axis_value:0.3f}]  scaled: {is_scaled} reversed: {is_reverse} -> included: [{value:0.3f}]"
                    )
            else:
                if verbose:
                    syslog.info(f"VJOY AXIS Filter: using source: [{source}] applied filter: [{axis_value:0.3f}] -> included: [{value:0.3f}]")

        elif self.action_mode == VjoyAction.VJoyMergeAxis:
            # compute the merged data for each step defined in the merge sequence
            v1 = axis_value

            if self.reverse:  # if the primary input should be reversed before merge
                v1 = -v1

            if curves:
                for curve_data in curves:
                    v1 = curve_data.curve_value(v1)

            # include in merged data the input axis
            merged_values = [v1] if channels else None
            value = v1
            sd = gremlin.event_handler.AxisState()
            if verbose:
                d1_name = gremlin.joystick_handling.getDeviceName(self.hardware_device_guid)
                syslog.info(f"MERGE: source: [{d1_name}] axis: [{self.hardware_input_id}] steps: {len(self._merge_data)}")
                step = 1

            # compute the merged value for all referenced axes
            for data in self._merge_data:
                if data.operation == MergeOperationType.SwitchOverride and not data.override_is_pressed(event):
                    continue
                merge_device_id = data.device_id
                merge_input_id = data.input_id
                merge_device_guid = data.device_guid
                merge_input_type = InputType.JoystickAxis

                if not merge_device_id or merge_input_id is None or merge_device_guid is None:
                    # no data for that block
                    continue

                # get the component value for the merged axis step
                v2 = gremlin.joystick_handling.get_curved_axis(merge_device_guid, merge_input_id)
                if v2 is None:
                    if event is not None and gremlin.util.compare_guid(event.device_guid, merge_device_guid) and event.identifier == merge_input_id:
                        v2 = event.curve_value if event.curve_value is not None else event.value
                    elif gremlin.joystick_handling.is_hardware_device(merge_device_guid):
                        values = sd.getAxisValues(merge_device_guid, merge_input_id)
                        if values:
                            v2 = values.actual
                        else:
                            sd.registerDeviceGuid(merge_device_guid)
                            values = sd.getAxisValues(merge_device_guid, merge_input_id)

                            if values:
                                v2 = values.actual
                            else:
                                device_name = gremlin.joystick_handling.device_name_from_guid(merge_device_guid)
                                v2 = gremlin.joystick_handling.get_curved_axis(merge_device_guid, merge_input_id)
                                syslog.warning(
                                    f"Unable to get value for hardware device: {device_name} [{merge_device_guid}] input: [{merge_input_id}] - using alternate method. value: {v2}"
                                )

                    elif gremlin.joystick_handling.is_vjoy_device(merge_device_guid):
                        values = sd.getAxisValues(merge_device_guid, merge_input_id)
                        if values:
                            v2 = values.actual
                        else:
                            sd.registerDeviceGuid(merge_device_guid)
                            values = sd.getAxisValues(merge_device_guid, merge_input_id)
                            if values:
                                v2 = values.actual
                            else:
                                device_name = gremlin.joystick_handling.device_name_from_guid(merge_device_guid)
                                v2 = gremlin.joystick_handling.get_curved_axis(merge_device_guid, merge_input_id)
                                syslog.warning(
                                    f"Unable to get value for vjoy device: {device_name} [{merge_device_guid}] input: [{merge_input_id}] - using alternate method. value: {v2}"
                                )

                    else:
                        # find the merged device
                        ec = gremlin.execution_graph.ExecutionContext()
                        input_item = ec.findInputItem(
                            merge_device_guid,
                            merge_input_type,
                            merge_input_id,
                            gremlin.shared_state.current_mode,
                        )
                        if input_item:
                            v2 = input_item.axis_value

                if v1 is None or v2 is None:
                    if data.operation == MergeOperationType.SwitchOverride:
                        continue
                    # something wasn't found
                    syslog.error(
                        f"VjoyRemap: merge: unable to get an axis value, one of the inputs was not found.: id: [{merge_device_guid!s}] axis: [{merge_input_id}] "
                    )
                    if channels:
                        return gremlin.event_handler.AxisValues(actual=0.0, raw=raw_value, merged=merged_values)
                    return 0.0

                # Match the primary axis order: invert this input before its curve.
                if data.invert:
                    v2 = -v2
                if data.curve_data:
                    v2 = data.curve_data.curve_value(v2)

                if channels:
                    merged_values.append(v2)  # channel diagnostics only

                match data.operation:
                    case MergeOperationType.Add:
                        value = scale_to_range(
                            v1 + v2,
                            target_min=self.output_range_min,
                            target_max=self.output_range_max,
                            invert=self.merge_invert,
                        )

                    case MergeOperationType.Average:
                        value = scale_to_range(
                            (v1 + v2) / 2,
                            target_min=self.output_range_min,
                            target_max=self.output_range_max,
                            invert=self.merge_invert,
                        )

                    case MergeOperationType.Center:
                        value = scale_to_range(
                            (v1 - v2) / 2,
                            target_min=self.output_range_min,
                            target_max=self.output_range_max,
                            invert=self.merge_invert,
                        )

                    case MergeOperationType.Min:
                        value = scale_to_range(
                            min(v1, v2),
                            target_min=self.output_range_min,
                            target_max=self.output_range_max,
                            invert=self.merge_invert,
                        )

                    case MergeOperationType.Max:
                        value = scale_to_range(
                            max(v1, v2),
                            target_min=self.output_range_min,
                            target_max=self.output_range_max,
                            invert=self.merge_invert,
                        )

                    case MergeOperationType.MaximumDeflection | MergeOperationType.ClosestToCenter:
                        if data.operation == MergeOperationType.MaximumDeflection:
                            selected = v1 if abs(v1) > abs(v2) else v2
                        else:
                            selected = v1 if abs(v1) < abs(v2) else v2
                        value = scale_to_range(
                            selected,
                            target_min=self.output_range_min,
                            target_max=self.output_range_max,
                            invert=self.merge_invert,
                        )

                    case MergeOperationType.WeightedBlend | MergeOperationType.SwitchOverride:
                        weight = data.blend_weight / 100 if data.operation == MergeOperationType.WeightedBlend else 1
                        value = scale_to_range(
                            (1 - weight) * v1 + weight * v2,
                            target_min=self.output_range_min,
                            target_max=self.output_range_max,
                            invert=self.merge_invert,
                        )

                    case MergeOperationType.ScaleFull:
                        scale = v2
                        value = scale_to_range(v1 * scale)

                    case MergeOperationType.ScaleHalf:
                        if v2 > 0:
                            scale = v2
                            value = scale_to_range(v1 * scale)
                        else:
                            scale = abs(v2)
                            value = scale_to_range(v1 * -scale)

                    case MergeOperationType.ScaleFullCentered:
                        scale = scale_to_range(v2, target_min=0, target_max=1)
                        value = scale_to_range(v1 * scale)

                    case MergeOperationType.ScaleHalfCentered:
                        scale = abs(v2)
                        value = scale_to_range(v1 * scale)

                    case MergeOperationType.Multiply:
                        value = scale_to_range(v1 * v2)

                    case MergeOperationType.Trim:
                        v2 = scale_to_range(v2, target_min=0, target_max=1)  # scale v2 0 to 1
                        if v1 > 0:
                            value = v2 + ((1 - v2) * v1)
                        else:
                            value = v2 + ((v2 + 1) * v1)

                    case MergeOperationType.TrimCentered:
                        # v2 = scale_to_range(v2, target_min=0, target_max = 1) # scale v2 0 to 1
                        # v2 is -1 to +1
                        a = scale_to_range(v2, target_min=0, target_max=1)  # scale v2 0 to 1
                        b = a - 0.5
                        # c = scale_to_range(b, source_min=0, source_max=0.5, target_min=0, target_max=1)
                        t = b
                        # if verbose:
                        #     syslog.info(f"Trim Centered: v2: {v2:0.03f} a: {a:0.03f} b: {b:0.03f} c: {c:0.03f} t: {t:0.03f}")
                        if v1 > 0:
                            value = v2 + ((1 - t) * v1)
                        else:
                            value = v2 + ((t + 1) * v1)

                if verbose:
                    d2_name = gremlin.joystick_handling.getDeviceName(merge_device_guid)

                    syslog.info(
                        f"Merge operation: step [{step}]: {data.operation.name}: v1 {v1:0.03f} - merge with [{d2_name}] axis [{merge_input_id}]  v2: [{v2:0.03f}] result: [{value:0.03f}]"
                    )
                    step += 1

                v1 = value

            if self.invert_merged_output:
                # invert the final output if needed
                value = -value

        if channels:
            data = gremlin.event_handler.AxisValues(actual=value, raw=raw_value, curved=curve_value, merged=merged_values)
            return data

        return value

    def get_ranged_axis_value(self, value: float) -> float:
        """get scaled and ranged  ** NO INVERSION **"""
        if value is None:
            return value
        v1 = self.output_range_min
        v2 = self.output_range_max
        if v1 > v2:
            v1, v2 = v2, v1
        s = self.axis_scaling
        if v1 != -1.0 or v2 != 1.0 or s != 1.0:
            value = gremlin.util.scale_to_range(value * s, target_min=v1, target_max=v2)
        return value

    def isMergeDeviceGuid(self, device_guid):
        for data in self._merge_data:
            if gremlin.util.compare_guid(device_guid, data.device_guid):
                return True
        return False

    def isMergeEvent(self, event) -> bool:
        """True if the event is part of a merge operation"""
        if event.is_axis:
            device_guid = gremlin.util.normalize_guid(event.device_guid)
            input_id = event.identifier
            if (event.device_guid == self.hardware_device_guid and event.identifier == self.hardware_input_id) or (
                event.device_guid == self.get_device_guid() and event.identifier == self.get_input_id()
            ):
                # process self
                return True

            key = (device_guid, input_id)
            return any(md.key == key for md in self._merge_data)
        return self.isMergeOverrideEvent(event)

    def isMergeOverrideEvent(self, event) -> bool:
        return any(data.matches_override_event(event) for data in self._merge_data)

    @property
    def stepped_device_id(self) -> str:
        return gremlin.shared_state.keyboard_tab_id if self.latched_input_type == InputType.KeyboardLatched else self._stepped_device_id

    @stepped_device_id.setter
    def stepped_device_id(self, value: str | dinput.GUID):
        if value is None:
            self._stepped_device_id = None
            self._stepped_device_guid = None
            return
        if not isinstance(value, str):
            value = str(value)
        self._stepped_device_id = value
        self._stepped_device_guid = util.parse_guid(value)

    @property
    def stepped_device_guid(self) -> dinput.GUID:
        return gremlin.shared_state.keyboard_tab_guid if self.latched_input_type == InputType.KeyboardLatched else self._stepped_device_guid

    @stepped_device_guid.setter
    def stepped_device_guid(self, value: dinput.GUID):
        if value is None:
            self._stepped_device_id = None
            self._stepped_device_guid = None
            return
        self._stepped_device_guid = value
        self._stepped_device_id = str(value)

    def display_name(self):
        """display name for this action"""
        if self.action_mode in (
            VjoyAction.VJoyAxis,
            VjoyAction.VJoySetAxis,
            VjoyAction.VJoyBumpAxis,
            VjoyAction.VJoyInvertAxis,
            VjoyAction.VJoyAxisToButton,
        ):
            return f"VJoy #{self.virtual_id} Mode: {self.action_mode.name} Axis: {self.vjoy_axis_id}"
        elif self.action_mode in (
            VjoyAction.VJoyButtonPress,
            VjoyAction.VJoyButton,
            VjoyAction.VJoyToggle,
            VjoyAction.VJoyButtonRelease,
        ):
            return f"VJoy #{self.virtual_id} Mode: {self.action_mode.name} Button: {self.vjoy_button_id}"
        elif self.action_mode in (VjoyAction.VJoyHat, VjoyAction.VJoyAxisToHat, VjoyAction.VJoyHatToButton):
            return f"VJoy #{self.virtual_id} Mode: {self.action_mode.name} Hat: {self.vjoy_hat_id}"
        elif self.action_mode == VjoyAction.VJoyMergeAxis:
            stub = ""
            for index, data in enumerate(self._merge_data):
                device: dinput.DeviceSummary = gremlin.joystick_handling.getDevice(data.device_id)
                stub += f", merge[{index}] = device: {device.name} axis: {data.input_id}/{device.get_axis_name(data.input_id)} invert: [{data.invert}] operation: [{data.operation.name}]"
            return f"VJoy #{self.virtual_id} Mode: {self.action_mode.name} Axis: {self.vjoy_axis_id} {stub} "
        else:
            return f"VJoy #{self.virtual_id} Mode: {self.action_mode.name}"

    @property
    def paired(self):
        return self._paired

    @paired.setter
    def paired(self, value):
        self._paired = value

    @property
    def vjoy_input_id(self):
        return self._vjoy_input_id

    @vjoy_input_id.setter
    def vjoy_input_id(self, value):
        if self._vjoy_input_id != value:
            self._vjoy_input_id = value

    @property
    def vjoy_axis_id(self):
        return self._vjoy_axis_id

    @vjoy_axis_id.setter
    def vjoy_axis_id(self, value: int):
        self._vjoy_axis_id = value

    def _get_input_type(self):
        """Return the virtual control type for the action icon."""
        if self.action_mode == VjoyAction.VJoyAxisToHat:
            return InputType.JoystickHat
        # input_type = self.get_input_type()
        input_type = None
        if self.action_mode in (
            VjoyAction.VJoySetAxis,
            VjoyAction.VJoyBumpAxis,
            VjoyAction.VJoyInvertAxis,
            VjoyAction.VJoyAxis,
            VjoyAction.VJoyMergeAxis,
            VjoyAction.VJoySetAxisStepped,
        ):
            input_type = InputType.JoystickAxis
        elif self.action_mode in (
            VjoyAction.VJoyHat,
            VjoyAction.VJoyHatPress,
            VjoyAction.VJoyHatPulse,
        ):
            input_type = self.input_type
        elif self.action_mode in (
            VjoyAction.VJoyToggle,
            VjoyAction.VJoyButtonPress,
            VjoyAction.VJoyButtonRelease,
            VjoyAction.VJoyButton,
            VjoyAction.VJoyPulse,
            VjoyAction.VJoyHatToButton,
            VjoyAction.VJoyAxisToButton,
        ):
            input_type = InputType.JoystickButton
        else:
            syslog.warning(f"VJOYREMAP ICON: don't know how to handle action mode: {self.action_mode}")
        return input_type

    @property
    def action_mode(self) -> VjoyAction:
        if not self._action_mode:
            input_type = self.get_input_type()
            if input_type in VJoyRemapWidget.input_type_buttons:
                default_action_mode = VjoyAction.VJoyButtonPress
            elif input_type == InputType.JoystickHat:
                default_action_mode = VjoyAction.VJoyHat
            elif input_type == InputType.JoystickAxis:
                default_action_mode = VjoyAction.VJoyAxis
            else:
                default_action_mode = VjoyAction.VJoyButtonPress
            self.action_mode = default_action_mode

        return self._action_mode

    @action_mode.setter
    def action_mode(self, value: VjoyAction):

        if self._action_mode != value:
            self._action_mode = value
            # print (f"action mode set to : {value}")

            # sync the button mode with drop down style mode
            match self.action_mode:
                case VjoyAction.VJoyPulse:
                    self.button_mode == ButtonOutputMode.Pulse
                case VjoyAction.VJoyButtonPress:
                    self.button_mode == ButtonOutputMode.Press
                case VjoyAction.VJoyButton:
                    self.button_mode == ButtonOutputMode.Hold
                case VjoyAction.VJoyButtonRelease:
                    self.button_mode == ButtonOutputMode.Release
            self.update_button_used()

    @property
    def reverse(self):
        # axis reversed state
        return self._reverse

    @reverse.setter
    def reverse(self, value):
        self._reverse = value
        device = self.virtual_device
        if device is None:
            return
        target = joystick_handling.get_output_target(joystick_handling.virtual_device_key(device))
        if target is not None:
            self.usage_data.set_inverted(target.device.device_guid, self.vjoy_axis_id, value)
        elif joystick_handling.getDevice(device.device_guid) is not None:
            self.usage_data.set_inverted(device.device_guid, self.vjoy_axis_id, value)

    def toggle_reverse(self):
        # toggles reverse mode for the axis
        self.reverse = not self.reverse

    @property
    def reverse_configured(self) -> bool:
        """returns the configured reverse value rather than the live mode"""
        return self._reverse

    @property
    def grid_visible(self) -> bool:
        if self._grid_visible is None:
            # not set
            config = gremlin.config.Configuration()
            return config.button_grid_visible
        return self._grid_visible

    @grid_visible.setter
    def grid_visible(self, value: bool):
        if value != self._grid_visible:
            self._grid_visible = value

            el = gremlin.event_handler.EventListener()
            if el.get_control_state():
                # also update global if button grid is set to control
                config = gremlin.config.Configuration()
                config.button_grid_visible = value

                # also reset ALL vjoy remaps
                extra_data = {"value": value}
                gremlin.shared_state.current_profile.filter_actions(self.tag, self._update_grid_callback, extra_data)

            # notify all visible controls to update
            veh = gremlin.event_handler.VjoyRemapEventHandler()
            veh.grid_visible_changed.emit(value)

    def setGridVisible(self, value):
        self._grid_visible = value

    def _update_grid_callback(self, action: VjoyRemap, extra_data: dict | None = None):
        value = extra_data["value"]
        action.setGridVisible(value)

    def icon(self):
        """Returns the icon corresponding to the remapped input.

        :return icon representing the remap action
        """
        import gremlin.shared_state

        if self.action_mode in (
            VjoyAction.VJoyToggleRemote,
            VjoyAction.VJoyEnableRemoteOnly,
            VjoyAction.VJoyEnableLocalOnly,
            VjoyAction.VJoyDisableRemote,
            VjoyAction.VJoyDisableLocal,
            VjoyAction.VJoyEnableRemote,
            VjoyAction.VJoyEnableLocal,
            VjoyAction.VJoyEnableLocalAndRemote,
            VjoyAction.VJoyEnablePairedRemote,
            VjoyAction.VJoyDisablePairedRemote,
        ):
            return "fa6s.gear"

        is_dark = gremlin.shared_state.is_dark_theme
        prefix = "dark_" if is_dark else ""
        input_type = self._get_input_type()
        fallback = f"{prefix}joystick.png"

        suffix = None
        match input_type:
            case InputType.JoystickAxis:
                if self._vjoy_input_id > 8:
                    input_string = "button"
                    suffix = f"{self.vjoy_input_id:03d}.png"
                else:
                    input_string = "axis"
                    match self._vjoy_input_id:
                        case 1:
                            suffix = "x"
                        case 2:
                            suffix = "y"
                        case 3:
                            suffix = "z"
                        case 4:
                            suffix = "rx"
                        case 5:
                            suffix = "ry"
                        case 6:
                            suffix = "rz"
                        case 7:
                            suffix = "s1"
                        case 8:
                            suffix = "s2"

            case InputType.JoystickButton:
                if self.action_mode in (
                    VjoyAction.VJoyHat,
                    VjoyAction.VJoyHatPress,
                    VjoyAction.VJoyHatPulse,
                ):
                    position = (0, 0)
                    return gremlin.util.load_icon(vjoy.vjoy.Hat.getEightDirectionsIconMap()[position])
                else:
                    input_string = "button"
                    suffix = f"{self.vjoy_input_id:03d}"
                    fallback = "mdi.gesture-tap-button"
            case InputType.JoystickHat:
                if self._vjoy_input_id > 4:
                    input_string = "button"
                else:
                    input_string = "mdi.axis-arrow"
                    fallback = "mdi.axis-arrow"
            case _:
                input_string = None

        if input_string:
            if suffix:
                icon_path = f"{prefix}icon_{input_string}_{suffix}.png" if suffix else fallback
                icon_file = gremlin.util.find_icon(icon_path)
                if icon_file and os.path.isfile(icon_file):
                    return icon_file
            else:
                return input_string

        return fallback

    def requires_virtual_button(self):
        """Returns whether or not the action requires an activation condition.

        :return True if an activation condition is required, False otherwise
        """
        input_type = self.input_type

        if input_type in VJoyRemapWidget.input_type_buttons:
            return False
        elif input_type == InputType.JoystickAxis:
            if self.input_type == InputType.JoystickAxis:
                return False
            else:
                return True
        elif input_type == InputType.JoystickHat:
            return False
        else:
            return True

    def set_input_id(self, index: int, action_mode: VjoyAction = None):

        if action_mode is None:
            action_mode = self.action_mode
            assert action_mode is not None, "action_mode must be provided if self.action_mode is None"

        if action_mode in (
            VjoyAction.VJoyAxis,
            VjoyAction.VJoyInvertAxis,
            VjoyAction.VJoySetAxis,
            VjoyAction.VJoyBumpAxis,
            VjoyAction.VJoyMergeAxis,
            VjoyAction.VJoySetAxisStepped,
        ):
            self.vjoy_axis_id = index
        elif action_mode in (
            VjoyAction.VJoyAxisToHat,
            VjoyAction.VJoyHat,
            VjoyAction.VJoyHatPress,
            VjoyAction.VJoyHatPulse,
        ):
            self.vjoy_hat_id = index
        elif action_mode in (
            VjoyAction.VJoyButtonPress,
            VjoyAction.VJoyButtonRelease,
            VjoyAction.VJoyButton,
            VjoyAction.VJoyButtonInverted,
            VjoyAction.VJoyPulse,
            VjoyAction.VJoyHatToButton,
            VjoyAction.VJoyAxisToButton,
        ):
            # button
            self.vjoy_button_id = index
            self.virtual_input_id = index

        self.vjoy_input_id = index
        self.virtual_input_id = index

    def get_input_id(self):
        """returns input id based on the action mode"""
        if self.action_mode in (
            VjoyAction.VJoyAxis,
            VjoyAction.VJoyInvertAxis,
            VjoyAction.VJoySetAxis,
            VjoyAction.VJoyBumpAxis,
        ):
            return self.vjoy_axis_id
        elif self.action_mode in (
            VjoyAction.VJoyAxisToHat,
            VjoyAction.VJoyHat,
            VjoyAction.VJoyHatPress,
            VjoyAction.VJoyHatPulse,
        ):
            return self.vjoy_hat_id
        else:
            return self.vjoy_button_id

    @property
    def pid_gains(self):
        return self.pid_kp, self.pid_ki, self.pid_kd

    def _read_pid_settings(self, node):
        for (name, _, low, high, _), default in zip(_PID_GAIN_SETTINGS, gremlin.pid.PIDAxisTransition.DEFAULT_GAINS):
            value = safe_read(node, f"pid-{name}", float, default)
            setattr(self, f"pid_{name}", value if value is not None and low <= value <= high else default)
        self.pid_step = safe_read(node, "pid-step", float, 0.05)
        self.pid_response_time = safe_read(node, "pid-response-time", float, 1.0)
        if self.pid_step is None or not 0.001 <= self.pid_step <= 2.0:
            self.pid_step = 0.05
        if self.pid_response_time is None or not _PID_MIN_DURATION <= self.pid_response_time <= _PID_MAX_DURATION:
            self.pid_response_time = 1.0

        self.pid_acceleration = safe_read(node, "pid-acceleration", bool, False)
        for name, xml_name, default, low, high in (
            ("pid_accel_multiplier", "pid-accel-multiplier", 4.0, 1.0, 100.0),
            ("pid_accel_start_hz", "pid-accel-start-hz", 2.0, 0.0, 100.0),
            ("pid_accel_full_hz", "pid-accel-full-hz", 12.0, 0.01, 1000.0),
            ("pid_accel_curve", "pid-accel-curve", 2.0, 0.1, 10.0),
            ("pid_accel_timeout", "pid-accel-timeout", 0.75, 0.05, 10.0),
        ):
            value = safe_read(node, xml_name, float, default)
            setattr(self, name, value if value is not None and low <= value <= high else default)
        if self.pid_accel_full_hz <= self.pid_accel_start_hz:
            self.pid_accel_start_hz, self.pid_accel_full_hz = 2.0, 12.0

    def _write_pid_settings(self, node):
        node.set("pid-step", safe_format(self.pid_step, float))
        node.set("pid-response-time", safe_format(self.pid_response_time, float))
        for (name, *_), gain in zip(_PID_GAIN_SETTINGS, self.pid_gains):
            node.set(f"pid-{name}", safe_format(gain, float))
        node.set("pid-acceleration", safe_format(getattr(self, "pid_acceleration", False), bool))
        for name, xml_name, default in (
            ("pid_accel_multiplier", "pid-accel-multiplier", 4.0),
            ("pid_accel_start_hz", "pid-accel-start-hz", 2.0),
            ("pid_accel_full_hz", "pid-accel-full-hz", 12.0),
            ("pid_accel_curve", "pid-accel-curve", 2.0),
            ("pid_accel_timeout", "pid-accel-timeout", 0.75),
        ):
            node.set(xml_name, safe_format(getattr(self, name, default), float))

    def _parse_xml(self, node, data=None, extra_data=None):
        """Populates the data storage with data from the XML node.

        :param node XML node with which to populate the storage
        """

        try:
            action_mode = VjoyAction.from_string(node.attrib["mode"]) if "mode" in node.attrib else None
            device_type = safe_read(node, "device-type", str, "").casefold()
            if not device_type:
                device_type = DeviceType.VJoy
            else:
                match device_type:
                    case "vjoy":
                        device_type = DeviceType.VJoy
                    case "maestro":
                        device_type = DeviceType.Maestro
                    case "loopback":
                        device_type = DeviceType.Loopback

            virtual_id = safe_read(node, "virtual-id", int, -1)
            if device_type == DeviceType.Loopback:
                self.virtual_device = gremlin.joystick_handling.getDevice(gremlin.shared_state.loopback_tab_guid)
            elif virtual_id != -1:
                device_map = gremlin.joystick_handling.virtual_device_map()
                if device_type in device_map:
                    if virtual_id in device_map[device_type]:
                        self.virtual_device = device_map[device_type][virtual_id]
                    else:
                        syslog.warning(f"Profile load: virtual device {virtual_id} of type {device_type} was not found in the list of valid virtual devices")
                        virtual_id = next((id for id in device_map[device_type]), 1)
                        if virtual_id not in device_map[device_type]:
                            syslog.warning(
                                f"Profile load: virtual device {virtual_id} of type {device_type} was not found in the list of valid virtual devices, selecting the first available device"
                            )
                        else:
                            self.virtual_device = device_map[device_type][virtual_id]
                            self.vjoy_axis_id = 1
                            self.vjoy_button_id = 1
                            self.vjoy_hat_id = 1

            else:
                output_key = gremlin.joystick_handling.parse_virtual_device_key(node.get("vjoy", "1"))
                device = gremlin.joystick_handling.get_virtual_device(output_key)
                if device is None:
                    self.refresh_virtual_inputs()
                    device = gremlin.joystick_handling.get_virtual_device(output_key)
                if device is None and not VjoyAction.is_command(action_mode):
                    syslog.error(f"Profile load: virtual device {output_key} was not found")
                    self.vjoy_axis_id = 1
                    self.vjoy_button_id = 1
                    self.vjoy_hat_id = 1
                    return

                self.virtual_device = device

            if "mode" in node.attrib:
                self.action_mode = action_mode
            else:
                if self.input_type in VJoyRemapWidget.input_type_buttons:
                    default_action_mode = VjoyAction.VJoyButtonPress
                elif self.input_type == InputType.JoystickHat:
                    default_action_mode = VjoyAction.VJoyHat
                elif self.input_type == InputType.JoystickAxis:
                    default_action_mode = VjoyAction.VJoyAxis
                self.action_mode = default_action_mode

            if self.action_mode == VjoyAction.VJoyAxisToHat:
                self.radial_hat.read_xml(node)

            self.fixed_pid_enabled = safe_read(node, "fixed-pid-enabled", bool, False)
            duration = safe_read(node, "fixed-pid-duration", float, 0.0)
            self.fixed_pid_duration = 0.0
            if duration is not None and _PID_MIN_DURATION <= duration <= _PID_MAX_DURATION:
                self.fixed_pid_duration = duration
            self._read_pid_settings(node)
            self.step_mode = StepMode.Stepped  # default
            if "step-mode" in node.attrib:
                value = node.attrib["step-mode"]
                step_mode = StepMode.from_string(value)
                if step_mode:
                    self.step_mode = step_mode

            if "encoder-mode" in node.attrib:
                value = node.attrib["encoder-mode"]
                self.encoder_mode = EncoderMode.from_string(value)
            else:
                self.encoder_mode = EncoderMode.Relative  # default
            if "encoder-tick" in node.attrib:
                self.encoder_tick = safe_read(node, "encoder-tick", float, 0.01)
            if "encoder-direction" in node.attrib:
                self.encoder_direction = safe_read(node, "encoder-direction", int, 1)
            if "encoder-accel-start-hz" in node.attrib:
                self.encoder_accel_start_hz = safe_read(node, "encoder-accel-start-hz", float, 2.0)
            if "encoder-accel-full-hz" in node.attrib:
                self.encoder_accel_full_hz = safe_read(node, "encoder-accel-full-hz", float, 30.0)
            if "encoder-accel-curve" in node.attrib:
                self.encoder_accel_curve = safe_read(node, "encoder-accel-curve", float, 2.0)
            if "encoder-frequency-filter" in node.attrib:
                self.encoder_frequency_filter = safe_read(node, "encoder-frequency-filter", float, 0.0)
            if "encoder-direction-change-speed-retention" in node.attrib:
                self.encoder_direction_change_speed_retention = safe_read(node, "encoder-direction-change-speed-retention", float, 0.0)
            if "encoder-frequency-timeout" in node.attrib:
                self.encoder_frequency_timeout = safe_read(node, "encoder-frequency-timeout", float, 0.0)
            if "encoder-spring-timeout" in node.attrib:
                self.encoder_spring_timeout = safe_read(node, "encoder-spring-timeout", float, 1000.0)
            if "encoder-min-step" in node.attrib:
                self.encoder_min_step = safe_read(node, "encoder-min-step", float, 0.005)
            if "encoder-max-step" in node.attrib:
                self.encoder_max_step = safe_read(node, "encoder-max-step", float, 0.1)

            # latched keys list each key separately
            self._latched_keys = []
            key_nodes = node.xpath(".//latched-key")
            if key_nodes:
                key = gremlin.keyboard.Key.from_xml_latched(key_nodes)
                if key:
                    self._latched_keys = [key]

            if "latched-input-type" in node.attrib:
                value = node.attrib["latched-input-type"]
                self.latched_input_type = InputType.from_string(value)
            else:
                # default latch mode
                self.latched_input_type = InputType.JoystickButton

            self._stepped_latched = safe_read(node, "latched", bool, True)
            self.stepped_momentary = MomentaryBinding.from_xml(node.find("momentary-input"))
            if "stepped-device-id" in node.attrib:
                self.stepped_device_id = node.get("stepped-device-id")
            if "stepped-input-id" in node.attrib:
                value = node.get("stepped-input-id")
                if value:
                    if value.isnumeric():
                        self.stepped_input_id = int(value)
                    else:
                        self.stepped_input_id = None

            match self.latched_input_type:
                case InputType.Keyboard | InputType.KeyboardLatched:
                    self.stepped_device_id = gremlin.shared_state.keyboard_tab_guid
                    self.stepped_input_type = InputType.KeyboardLatched
                case InputType.JoystickHat:
                    self.stepped_input_type = InputType.JoystickHat
                case InputType.JoystickButton:
                    if "stepped-device-id" in node.attrib:
                        self.stepped_device_id = safe_read(node, "stepped-device-id", str, "")
                    if "stepped-input-type" in node.attrib:
                        self.stepped_input_type = InputType.from_string(node.attrib["stepped-input-type"])
                    else:
                        self.stepped_input_type = InputType.JoystickButton  # default to joystick button

            if "stepped-hat-position" in node.attrib:
                self.stepped_hat_direction = vjoy.vjoy.Hat.getDirection(node.get("stepped-hat-position"))

            self.vjoy_hat_position = (0, 0)
            if self.action_mode in (
                VjoyAction.VJoyHat,
                VjoyAction.VJoyHatPress,
                VjoyAction.VJoyHatPulse,
            ):
                if "position" in node.attrib:
                    self.vjoy_hat_position = vjoy.vjoy.Hat.getDirection(node.get("position"))
                if "return-position" in node.attrib:
                    self.vjoy_hat_return_position = vjoy.vjoy.Hat.getDirection(node.get("return-position"))

            if "axis" in node.attrib:
                # legacy support for axis attribute
                index = safe_read(node, "axis", int, 1)
                self.set_input_id(index)
            elif "button" in node.attrib:
                # legacy support for button attribute
                index = safe_read(node, "button", int, 1)
                self.set_input_id(index)
            elif "hat" in node.attrib:
                # legacy support for hat attribute
                index = safe_read(node, "hat", int, 1)
                self.set_input_id(index)
            elif "input" in node.attrib:
                index = safe_read(node, "input", int, 1)
                self.set_input_id(index)

            for input_type in InputType.to_list():
                attrib_name = InputType.to_string(input_type)
                if attrib_name in node.attrib:
                    self.input_type = input_type
                    self.vjoy_input_id = safe_read(node, attrib_name, int, 1)
                    self.vjoy_axis_id = self.vjoy_input_id
                    self.vjoy_button_id = self.vjoy_input_id
                    break

            self.pulse_delay = 250
            self.merge_input_id = None
            self.merge_device_id = None

            if "grid-visible" in node.attrib:
                self._grid_visible = safe_read(node, "grid-visible", bool, False)

            # sync on start (axis input only)

            if "sync_on_start" in node.attrib:
                sync = safe_read(node, "sync_on_start", bool, False)
                if sync:
                    self.sync_mode = SyncMode.Input
            if "sync-mode" in node.attrib:
                self.sync_mode = SyncMode(safe_read(node, "sync-mode", int, 0))

            if "reverse" in node.attrib:
                self.reverse = safe_read(node, "reverse", bool, False)

            if "axis-type" in node.attrib:
                self.axis_mode = safe_read(node, "axis-type", str, "absolute")
            if "axis-scaling" in node.attrib:
                self.axis_scaling = safe_read(node, "axis-scaling", float, 1.0)
                self.invert_input = safe_read(node, "invert-input", bool, False)

            if "pulse_delay" in node.attrib:
                value = safe_read(node, "pulse_delay", int, 250)
                self.pulse_delay = value
            if "start_pressed" in node.attrib:
                value = node.get("start_pressed")
                if value == "none":
                    self.button_start_value = None
                else:
                    self.button_start_value = safe_read(node, "start_pressed", bool, False)

            if "target_value" in node.attrib:
                self.target_value = safe_read(node, "target_value", float, 0.0)
                self.target_value_valid = True

            if self.action_mode == VjoyAction.VJoyBumpAxis:
                self.bump_offset = min(1.0, max(0.001, safe_read(node, "bump-offset", float, 0.1)))
                self.bump_delay_ms = min(60000, max(1, safe_read(node, "bump-delay-ms", int, 125)))

            if "target-use-last" in node.attrib:
                self.target_use_last = safe_read(node, "target-use-last", bool, False)

            if "target_relative" in node.attrib:
                self.target_is_relative = safe_read(node, "target_relative", bool, False)

            if "relative_value" in node.attrib:
                relative_value = gremlin.util.clamp(safe_read(node, "relative_value", float, 0.1))
                if relative_value < 0:
                    relative_value = abs(relative_value)
                self.relative_value = relative_value

            if "use_relative_value" in node.attrib:
                self.use_relative_value = safe_read(node, "use_relative_value", bool, False)

            if "relative_pulse_delay" in node.attrib:
                self.relative_pulse_delay = max(1, safe_read(node, "relative_pulse_delay", int, 500))

            if "range_low" in node.attrib:
                self.button_range_min = safe_read(node, "range_low", float, -1.0)

            if "range_high" in node.attrib:
                self.button_range_max = safe_read(node, "range_high", float, 1.0)

            if "range_mode" in node.attrib:
                mode = safe_read(node, "range_mode", str, "")
                mode = mode.casefold()
                match mode:
                    case "noop":
                        mode = ButtonOutputMode.NoOp
                    case "hold":
                        mode = ButtonOutputMode.Hold
                    case "pulse":
                        mode = ButtonOutputMode.Pulse
                    case "press":
                        mode = ButtonOutputMode.Press
                    case "release":
                        mode = ButtonOutputMode.Release
                    case _:
                        # legacy mode
                        is_pulse = safe_read(node, "pulse", bool, False)
                        mode = ButtonOutputMode.Pulse if is_pulse else ButtonOutputMode.Hold
                self.button_mode = mode

            if "output_range_low" in node.attrib:
                self.output_range_min = safe_read(node, "output_range_low", float, -1.0)

            if "output_range_high" in node.attrib:
                self.output_range_max = safe_read(node, "output_range_high", float, 1.0)

            if "axis_start_value" in node.attrib:
                self.axis_start_value = safe_read(node, "axis_start_value", float, 0.0)
                if not math.isfinite(self.axis_start_value):
                    self.axis_start_value = 0.0
                self.axis_start_value = max(-1.0, min(1.0, self.axis_start_value))

            self.exec_on_press = safe_read(node, "exec_on_press", bool, True)
            self.exec_on_release = safe_read(node, "exec_on_release", bool, False)

            if "paired" in node.attrib:
                self.paired = safe_read(node, "paired", bool, False)

            self.invert_merged_output = safe_read(node, "invert-merged-output", bool, False)

            self._merge_data.clear()

            if self.action_mode == VjoyAction.VJoyMergeAxis:
                # legacy
                if "merge_device_id" in node.attrib and "merge_input_id" in node.attrib:
                    device_id = node.get("merge_device_id")
                    device_id = gremlin.util.normalize_guid(device_id)
                    input_id = safe_read(node, "merge_input_id", int, 0)
                    if "merge_input_type" in node.attrib:
                        merge_input_type = safe_read(node, "merge_input_type", str, "")
                        merge_input_type = gremlin.input_types.InputType.to_enum(merge_input_type)
                    merge_mode = MergeOperationType.Center
                    if "merge_mode" in node.attrib:
                        mode = node.get("merge_mode")
                        try:
                            merge_mode = MergeOperationType.to_enum(mode)
                        except Exception as err:
                            syslog.error(f"Invalid MergeOperation {mode}:")
                            syslog.error(f"{err}\n{traceback.format_exc()}")

                    invert = safe_read(node, "merge_invert", bool, False)
                    data = MergeData(device_id, input_id, operation=merge_mode, invert=invert)
                    self._merge_data.append(data)

                else:
                    # as of m76t22 - multi-merge support
                    for child in node:
                        if child.tag == "merge-axis":
                            for data_node in child:
                                data = MergeData()
                                data.from_xml(data_node)
                                self._merge_data.append(data)

                            break

            if "merge_min" in node.attrib:
                self.output_range_min = safe_read(node, "merge_min", float, -1.0)
            if "merge_max" in node.attrib:
                self.output_range_max = safe_read(node, "merge_max", float, 1.0)

            if "grid_visible" in node.attrib:
                self.grid_visible = safe_read(node, "grid_visible", bool, True)

            if "auto_release" in node.attrib:
                self.auto_release = safe_read(node, "auto_release", bool, False)

            if "ignore-release" in node.attrib:
                self.ignore_release = safe_read(node, "ignore-release", bool, False)

            if "step-dir" in node.attrib:
                self.target_step_direction = safe_read(node, "step-dir", int, 1)

            if "steps" in node.attrib:
                csv = node.get("steps")
                self.target_step_list = gremlin.util.csv_to_floatlist(csv)
                self.rebuildStepIndexMap()

            if "step-start-index" in node.attrib:
                index = safe_read(node, "step-start-index", int, 0)
                self.target_step_start_index = index
                self.last_step_start_index = index

            self._target_step_linear_mode = safe_read(node, "linear", bool, False)
            self._target_step_delta = safe_read(node, "delta", float, 0.01)
            self._target_step_velocity = safe_read(node, "velocity", float, 0.01)
            if self._target_step_velocity < 0:
                self._target_step_velocity = 0.0
            self._target_step_acceleration = safe_read(node, "acceleration", float, 2.0)
            if self._target_step_acceleration < 0:
                self._target_step_acceleration = 0.0

            if "override-input-type" in node.attrib:
                input_type = safe_read(node, "override-input-type", str, "")
                self.override_input_type = gremlin.input_types.InputType.to_enum(input_type)

            if "pulse-delay" in node.attrib:
                self.pulse_delay = safe_read(node, "pulse-delay", int, 250)
            if "repeat" in node.attrib:
                self.pulse_repeat = safe_read(node, "repeat", bool, False)
            if "repeat-delay" in node.attrib:
                self.pulse_repeat_delay = safe_read(node, "repeat-delay", int, 250)

            # curve data

            curve_node = util.get_xml_child(node, "curve-data")
            if curve_node is None:
                # older style
                curve_node = util.get_xml_child(node, "response-curve-ex")
                if curve_node is None:
                    curve_node = util.get_xml_child(node, "response-curve")

            if curve_node is not None:
                self.curve_data = gremlin.curve_handler.AxisCurveData()
                if self.input_is_axis():
                    self.curve_data.calibration = gremlin.ui.axis_calibration.CalibrationManager().getCalibration(
                        self.hardware_device_guid, self.hardware_input_id
                    )
                self.curve_data._parse_xml(curve_node)
                self.curve_data.curve_update()

            # hat buttons
            if self.action_mode == VjoyAction.VJoyHatToButton:
                hat_nodes = util.get_xml_child(node, "hat_to_button", multiple=True)
                for node_hat in hat_nodes:
                    name = safe_read(node_hat, "name", str, "")
                    position = vjoy.vjoy.Hat.name_to_direction[name]
                    button_id = safe_read(node_hat, "input", int, 1)
                    self.hat_map[position] = button_id
                    mode = safe_read(node_hat, "mode", str, "")
                    match mode.casefold():
                        case "hold":
                            mode = ButtonOutputMode.Hold
                        case "pulse":
                            mode = ButtonOutputMode.Pulse
                        case "press":
                            mode = ButtonOutputMode.Press
                        case "release":
                            mode = ButtonOutputMode.Release
                        case _:
                            # legacy mode
                            is_pulse = safe_read(node_hat, "pulse", bool, False)
                            mode = ButtonOutputMode.Pulse if is_pulse else ButtonOutputMode.Hold

                    self.hat_mode_map[position] = mode

                if "hat_sticky" in node.attrib:
                    self.hat_sticky = safe_read(node, "hat_sticky", bool, False)

            self.update_button_used()

        except ProfileError:
            self.vjoy_input_id = None
            self.virtual_id = None

    def update_button_used(self):
        """updates the vjoy input usage for the action"""
        if VjoyAction.is_button_action(self.action_mode):
            self.set_button_used(self.vjoy_input_id, True)  # mark used

    def set_button_used(self, input_id, used: bool):
        """send a state update to the button usage tracker"""
        if input_id >= 0:
            assert VjoyAction.is_button_action(self.action_mode), "should not be called if this mode"
            if self.virtual_device is None or self.virtual_device_guid is None:
                return
            state = gremlin.joystick_handling.VirtualDeviceUsageState()
            # Ensure registration before usage updates (paste / id regen races).
            state.registerAction(self.id)
            state.set_usage_state(device_guid=self.virtual_device_guid, button_id=input_id, used=used, key=self.id)

    def _generate_xml(self):
        """Returns an XML node encoding this action's data.

        :return XML node containing the action's data
        """
        node = ElementTree.Element(VjoyRemap.tag)

        if self.virtual_device:
            node.set("device-type", self.virtual_device.device_type.name)
            node.set("virtual-id", safe_format(self.virtual_device.virtual_id, int))

        save_exec_on_release = VjoyAction.is_command(self.action_mode) or self.action_mode in (
            VjoyAction.VJoyButtonPress,
            VjoyAction.VJoyInvertAxis,
            VjoyAction.VJoySetAxis,
            VjoyAction.VJoyBumpAxis,
            VjoyAction.VJoyPulse,
        )

        if self.action_mode == VjoyAction.VJoyAxisToHat:
            self.radial_hat.write_xml(node)
        elif self.action_mode in (
            VjoyAction.VJoyHat,
            VjoyAction.VJoyHatPress,
            VjoyAction.VJoyHatPulse,
        ):
            position_name = vjoy.vjoy.Hat.getName(self.vjoy_hat_position)
            if position_name:
                node.set("position", position_name)
            position_name = vjoy.vjoy.Hat.getName(self.vjoy_hat_return_position)
            if position_name:
                node.set("return-position", position_name)
        else:
            # For hat actions the selected output hat lives in vjoy_hat_id;
            # saving vjoy_input_id here discarded the UI selection.
            if self.action_mode in (
                VjoyAction.VJoyHat,
                VjoyAction.VJoyHatPress,
                VjoyAction.VJoyHatPulse,
            ):
                output_id = self.vjoy_hat_id
            else:
                output_id = self.vjoy_input_id
            node.set(InputType.to_string(self.input_type), safe_format(output_id, int))

        node.set("mode", safe_format(VjoyAction.to_string(self.action_mode), str))

        node.set("exec_on_press", safe_format(self.exec_on_press, bool))
        node.set("exec_on_release", safe_format(self.exec_on_release, bool))

        write_node_input = True

        if self.override_input_type is not None:
            node.set(
                "override-input-type",
                gremlin.input_types.InputType.to_string(self.override_input_type),
            )

        # node.set("sync_on_start", safe_format(self.sync_on_start, bool))
        node.set("sync-mode", safe_format(self.sync_mode, int))

        match self.action_mode:
            case VjoyAction.VJoyAxis:
                node.set("axis-type", safe_format(self.axis_mode, str))
                node.set("axis-scaling", safe_format(self.axis_scaling, float))
                if self.invert_input:
                    node.set("invert-input", "True")
                node.set("axis_start_value", safe_format(self.axis_start_value, float))
                # node.set("axis_start_value_enabled", safe_format(self.axis_start_value_enabled, bool))
                node.set("range_low", safe_format(self.button_range_min, float))
                node.set("range_high", safe_format(self.button_range_max, float))
                node.set("output_range_low", safe_format(self.output_range_min, float))
                node.set("output_range_high", safe_format(self.output_range_max, float))
                reverse = safe_format(self.reverse_configured, bool)
                node.set("reverse", reverse)

            case VjoyAction.VJoyButtonPress:
                # button, command or
                if self.button_start_value is None:
                    node.set("start_pressed", "none")
                else:
                    node.set("start_pressed", safe_format(self.button_start_value, bool))

                node.set("paired", safe_format(self.paired, bool))

            case VjoyAction.VJoyBumpAxis:
                node.set("bump-offset", safe_format(self.bump_offset, float))
                node.set("bump-delay-ms", safe_format(self.bump_delay_ms, int))

            case VjoyAction.VJoySetAxis:
                node.set("target-use-last", safe_format(self.target_use_last, bool))
                node.set("fixed-pid-enabled", safe_format(self.fixed_pid_enabled, bool))
                node.set("fixed-pid-duration", safe_format(self.fixed_pid_duration, float))
                self._write_pid_settings(node)

            case VjoyAction.VJoyMergeAxis:
                node.set("invert-merged-output", safe_format(self.invert_merged_output, bool))

                if self._merge_data:
                    child = ElementTree.SubElement(node, "merge-axis")
                    for data in self._merge_data:
                        node_data = data.to_xml()
                        child.append(node_data)

                node.set("merge_invert", safe_format(self.merge_invert, bool))
                node.set("merge_min", safe_format(self.output_range_min, float))
                node.set("merge_max", safe_format(self.output_range_max, float))
                reverse = safe_format(self.reverse_configured, bool)
                node.set("reverse", reverse)

                # node.set("merge_input_type", gremlin.input_types.InputType.to_string(self.merge_input_type))

            case VjoyAction.VJoyPulse:
                # uses button mode below
                node.set("pulse_delay", safe_format(self.pulse_delay, int))
                if self.pulse_repeat:
                    node.set("repeat", safe_format(self.pulse_repeat, bool))
                    node.set("repeat-delay", safe_format(self.pulse_repeat_delay, int))

            case VjoyAction.VJoyAxisToButton:
                node.set("range_low", safe_format(self.button_range_min, float))
                node.set("range_high", safe_format(self.button_range_max, float))
                node.set("range_mode", safe_format(self.button_mode.name, str))

            case VjoyAction.VJoyHatToButton:
                for position, button_id in self.hat_map.items():
                    node_hat = ElementTree.Element("hat_to_button")
                    name = vjoy.vjoy.Hat.direction_to_name[position]
                    node_hat.set("name", name)
                    node_hat.set("input", safe_format(button_id, int))
                    mode = self.hat_mode_map[position]
                    node_hat.set("mode", mode.name)
                    # node_hat.set("pulse", safe_format(is_pulse, bool)) # legacy
                    node.append(node_hat)
                    write_node_input = False

                node.set("hat_sticky", safe_format(self.hat_sticky, bool))

            case VjoyAction.VJoySetAxisStepped:
                node.set("axis_start_value", safe_format(self.axis_start_value, float))
                node.set("step-mode", safe_format(StepMode.to_string(self.step_mode), str))
                node.set("latched", safe_format(self._stepped_latched, bool))
                if self.step_mode in (StepMode.PID, StepMode.SteppedPID):
                    self._write_pid_settings(node)
                match self.step_mode:
                    case StepMode.PID:
                        node.set("step-dir", safe_format(self.target_step_direction, int))
                    case StepMode.Stepped | StepMode.SteppedPID:
                        node.set("step-mode", safe_format(StepMode.to_string(self.step_mode), str))
                        node.set("step-dir", safe_format(self.target_step_direction, int))
                        node.set("steps", gremlin.util.floatlist_to_csv(self.target_step_list))
                        node.set("step-start-index", safe_format(self.target_step_start_index, int))
                        node.set("latched", safe_format(self._stepped_latched, bool))

                    case StepMode.Velocity:
                        node.set("linear", safe_format(self._target_step_linear_mode, bool))
                        node.set("velocity", safe_format(self._target_step_velocity, float))
                        node.set("acceleration", safe_format(self._target_step_acceleration, float))
                        node.set("delta", safe_format(self._target_step_delta, float))
                        node.set("pulse_delay", safe_format(self.pulse_delay, int))
                    case StepMode.Encoder:
                        node.set("encoder-mode", safe_format(EncoderMode.to_string(self.encoder_mode), str))
                        node.set("encoder-tick", safe_format(self.encoder_tick, float))
                        node.set("encoder-direction", safe_format(self.encoder_direction, int))
                        node.set("encoder-accel-start-hz", safe_format(self.encoder_accel_start_hz, float))
                        node.set("encoder-accel-full-hz", safe_format(self.encoder_accel_full_hz, float))
                        node.set("encoder-accel-curve", safe_format(self.encoder_accel_curve, float))
                        node.set("encoder-frequency-filter", safe_format(self.encoder_frequency_filter, float))
                        node.set("encoder-direction-change-speed-retention", safe_format(self.encoder_direction_change_speed_retention, float))
                        node.set("encoder-frequency-timeout", safe_format(self.encoder_frequency_timeout, float))
                        node.set("encoder-min-step", safe_format(self.encoder_min_step, float))
                        node.set("encoder-max-step", safe_format(self.encoder_max_step, float))
                        node.set("encoder-spring-timeout", safe_format(self.encoder_spring_timeout, float))

        # latched input type
        node.set("latched-input-type", safe_format(InputType.to_string(self.latched_input_type), str))
        if self.action_mode == VjoyAction.VJoySetAxisStepped and self.stepped_momentary is not None:
            node.append(self.stepped_momentary.to_xml())

        if self.latched_input_type in (InputType.Keyboard, InputType.KeyboardLatched):
            if self._latched_keys:
                for latched_key in self._latched_keys:
                    for key in latched_key.getKeys():
                        comment = f"virtual: {key.name} 0x{key.virtual_code:x}/{key.virtual_code} scan code: 0x{key.scan_code:x}/{key.scan_code} extended: {key.is_extended}"
                        key_node = ElementTree.SubElement(node, "latched-key")
                        key_node.set("virtual-code", str(key.virtual_code))
                        key_node.set("scan-code", str(key.scan_code))
                        key_node.set("extended", str(key.is_extended))
                        # useful for xml readability purposes = what scan code is this
                        key_node.set("description", key.name)
                        node_comment = ElementTree.Comment(comment)
                        node.append(node_comment)
                        node.append(key_node)

        # joystick mode
        if self.stepped_device_id:
            node.set("stepped-device-id", self.stepped_device_id)
        if self.stepped_input_type:
            node.set("stepped-input-type", InputType.to_string(self.stepped_input_type))
        if self.stepped_input_id:
            node.set("stepped-input-id", safe_format(self.stepped_input_id, int))

        if self.stepped_input_type == InputType.JoystickHat and self.stepped_hat_direction:
            # hat position
            node.set("stepped-hat-position", vjoy.vjoy.Hat.getName(self.stepped_hat_direction))

        node.set("auto_release", safe_format(self.auto_release, bool))
        node.set("ignore-release", safe_format(self.ignore_release, bool))
        if self._grid_visible is not None:
            node.set("grid-visible", safe_format(self.grid_visible, bool))

        node.set("target_value", safe_format(self.target_value, float))
        node.set("target_relative", safe_format(self.target_is_relative, bool))
        node.set("relative_value", safe_format(self.relative_value, float))
        node.set("use_relative_value", safe_format(self.use_relative_value, bool))
        node.set("relative_pulse_delay", safe_format(self.relative_pulse_delay, int))

        if self.button_mode == ButtonOutputMode.Pulse:
            node.set("pulse-delay", safe_format(self.pulse_delay, int))
            if self.pulse_repeat:
                node.set("repeat", safe_format(self.pulse_repeat, bool))
                node.set("repeat-delay", safe_format(self.pulse_repeat_delay, int))

        if VjoyAction.is_button_action(self.action_mode):
            node.set("button", safe_format(self.vjoy_button_id, int))

        if self.curve_data is not None:
            curve_node = self.curve_data._generate_xml()
            node.append(curve_node)

        if VjoyAction.is_command(self.action_mode) or self.action_mode:
            node.set("start_pressed", safe_format(self.button_start_value, bool))
            node.set("paired", safe_format(self.paired, bool))

        if save_exec_on_release:
            node.set("exec_on_release", safe_format(self.exec_on_release, bool))

        node.set("grid_visible", safe_format(self.grid_visible, bool))

        if write_node_input:
            output_id = self.vjoy_hat_id if VjoyAction.is_hat_action(self.action_mode) else self.virtual_input_id
            node.set("input", safe_format(output_id, int))

        return node

    def _is_valid(self):
        """Returns whether or not the action is configured properly.

        :return True if the action is configured correctly, False otherwise
        """

        if self.action_mode == VjoyAction.VJoyAxisToHat:
            axis = self.radial_hat.secondary
            if not axis.device_guid or not axis.input_id:
                return False
            if axis.device_guid == self.hardware_device_guid and axis.input_id == self.hardware_input_id:
                return False
        if self.virtual_id is None or self.virtual_input_id is None:
            return False
        return True

    def _get_output_name(self) -> str:
        if self.action_mode in (VjoyAction.VJoyAxis, VjoyAction.VJoyBumpAxis):
            return "Axis"
        elif self.action_mode in (
            VjoyAction.VJoyAxisToHat,
            VjoyAction.VJoyHat,
            VjoyAction.VJoyHatPress,
            VjoyAction.VJoyHatPulse,
        ):
            return "Hat"
        elif self.action_mode in (
            VjoyAction.VJoyButton,
            VjoyAction.VJoyButtonPress,
            VjoyAction.VJoyAxisToButton,
            VjoyAction.VJoyButtonRelease,
            VjoyAction.VJoyHatToButton,
            VjoyAction.VJoyToggle,
        ):
            return "Button"
        else:
            return "Control"

    def to_html(self) -> str:
        """returns reporting graphviz data for this action"""
        from gremlin.reporting import ReportTable

        table = ReportTable(cellpadding=4)
        table.addField("Mode", self.action_mode.name)
        table.addField("Vjoy Device", self.virtual_id)
        table.addField("Output Type:", self._get_output_name())

        match self.action_mode:
            case VjoyAction.VJoyAxis:
                table.addField("Axis", f"{self.vjoy_axis_id}")

            case VjoyAction.VJoyMergeAxis:
                for data in self._merge_data:
                    device_id, input_id = data.key
                    device = gremlin.joystick_handling.getDevice(device_id)
                    assert device is not None, f"Unable to get device for id {device_id}"
                    table.addField(f"Merge: {device.name}", f"{input_id}")

            case VjoyAction.VJoyButton:
                table.addField("Button (hold)", f"{self.vjoy_button_id}")
            case VjoyAction.VJoyButtonPress:
                table.addField("Button (press)", f"{self.vjoy_button_id}")
            case VjoyAction.VJoyButtonRelease:
                table.addField("Button (release)", f"{self.vjoy_button_id}")
            case VjoyAction.VJoyToggle:
                table.addField("Button (toggle)", f"{self.vjoy_button_id}")
            case VjoyAction.VJoyAxisToButton:
                table.addField("Button (axis to button)", f"{self.vjoy_button_id}")
                table.addField(
                    "Range",
                    f"[{self.button_range_min:0.3f},{self.button_range_max:0.3f}]",
                )
                table.addField("Mode", f"{self.button_mode.name}")

            case VjoyAction.VJoyPulse:
                table.addField("Button (pulse)", f"{self.vjoy_button_id}")
                table.addField("Pulse Delay", f" {self.pulse_delay}ms")
                if self.pulse_repeat:
                    table.addField("Pulse Repeat", "yes")
                    table.addField("Repeat Delay", f"Repeat Delay: {self.pulse_repeat_delay}ms")

            case VjoyAction.VJoyInvertAxis:
                table.addField("Invert Axis", "yes")

            case VjoyAction.VJoyBumpAxis:
                table.addField("Bump Offset", f"{self.bump_offset:g}")
                table.addField("Bump Delay", f"{self.bump_delay_ms} ms")

            case VjoyAction.VJoySetAxis:
                if self.use_relative_value:
                    table.addField("Relative Axis", f"{self.target_value:0.3f}")
                else:
                    table.addField("Set Axis", f"{self.target_value:0.3f}")
                if self.fixed_pid_enabled and not self.target_use_last:
                    duration = f"{self.fixed_pid_duration:g} s" if self.fixed_pid_duration else "auto"
                    table.addField("PID Transition", duration)

            case VjoyAction.VJoyDisableLocal:
                table.addField("Control", "Disable local control")

            case VjoyAction.VJoyDisablePairedRemote:
                table.addField("Control", "Disable paired remote")

            case VjoyAction.VJoyEnableLocal:
                table.addField("Control", "Enable local control")

            case VjoyAction.VJoyEnableLocalAndRemote:
                table.addField("Control", "Enable local and remote control")

            case VjoyAction.VJoyEnableRemote:
                table.addField("Control", "Disable remote control")

            case VjoyAction.VJoyAxisToHat:
                radial = self.radial_hat
                table.addField("Hat", f"{self.vjoy_hat_id} ({radial.ways}-way)")
                table.addField("Y axis", f"{radial.secondary.device_id} / {radial.secondary.input_id}")
                table.addField("Active radius", f"{radial.inner:.2%} to {radial.outer:.2%}")
            case VjoyAction.VJoyHat:
                table.addField("Set Hat Position", "")

            case VjoyAction.VJoyHatToButton:
                for position in self.hat_map:
                    input_id = self.hat_map[position]
                    table.addField(f"{vjoy.vjoy.Hat.direction_to_name(position)}", f"{input_id}")

            case VjoyAction.VJoySetAxisStepped:
                pass

            case _:
                pass

        return table.to_html()

    def report_record(self) -> tuple:
        """returns reporting row record data for this action in graphvis format"""

        label = ""
        label += f"| Mode | {VjoyAction.to_description(self.action_mode)} "
        label += f"| VJoy ID | {self.virtual_id}"

        content = ""

        match self.action_mode:
            case VjoyAction.VJoyAxis:
                content += f"Axis | {self.vjoy_axis_id}"
            case VjoyAction.VJoyAxisToHat:
                content += f"Hat | {self.vjoy_hat_id} | {self.radial_hat.ways}-way"
            case VjoyAction.VJoyMergeAxis:
                content += "Merge"
                subcontent = ""
                for data in self._merge_data:
                    device_id, input_id = data.key
                    device = gremlin.joystick_handling.getDevice(device_id)
                    subcontent += f"{device.name} | Axis: {input_id}"
                content += f"| {{{subcontent}}}"
            case VjoyAction.VJoyButton:
                content += f"Button Hold | {self.vjoy_button_id}"
            case VjoyAction.VJoyButtonPress:
                content += f"Button Press | {self.vjoy_button_id}"
            case VjoyAction.VJoyButtonRelease:
                content += f"Button Release | {self.vjoy_button_id}"
            case VjoyAction.VJoyToggle:
                content += f"Button Toggle | {self.vjoy_button_id}"
            case _:
                content += f"{self.action_mode.name}"

        if content:
            label += f"| {{{content}}}"

        return label

    def __str__(self):
        if self.action_mode in (
            VjoyAction.VJoySetAxis,
            VjoyAction.VJoyBumpAxis,
            VjoyAction.VJoyInvertAxis,
            VjoyAction.VJoyAxis,
        ):
            input_string = "axis"
        elif self.action_mode in (
            VjoyAction.VJoyAxisToHat,
            VjoyAction.VJoyHat,
            VjoyAction.VJoyHatPress,
            VjoyAction.VJoyHatPulse,
        ):
            input_string = "hat"
        elif self.action_mode in (
            VjoyAction.VJoyButtonPress,
            VjoyAction.VJoyButtonRelease,
            VjoyAction.VJoyPulse,
            VjoyAction.VJoyHatToButton,
            VjoyAction.VJoyButton,
        ):
            input_string = "button"
        elif self.action_mode == VjoyAction.VJoyMergeAxis:
            input_string = "merge axis"
        elif self.action_mode == VjoyAction.VJoySetAxisStepped:
            input_string = "stepped axis"
        else:
            input_string = f"unhandled: [{self.action_mode.name}]"
        return f"VjoyRemap: VJOY device: {self.virtual_id} {input_string}: {self.vjoy_input_id}"


version = 1
name = "Virtual Remap"
create = VjoyRemap
