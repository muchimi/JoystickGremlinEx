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

"""legacy gamepad mapping plugin for VIGEM

This is deprecated due to the addition of the bridge service that lets GEX
use virtual remap to output directly to an XINPUT gamepad.

"""

import logging

from lxml import etree as ElementTree
from PySide6 import QtCore, QtWidgets
from shiboken6 import Shiboken

import gremlin.base_profile
import gremlin.config
import gremlin.event_handler
import gremlin.gamepad_handling
import gremlin.input_item
import gremlin.remote
import gremlin.ui.ui_common
import gremlin.util

# import vigem.vigem_gamepad as vg
import vigem.vigem_commons as vc
from gremlin.input_devices import CallbackActions
from gremlin.input_types import InputType
from gremlin.types import GamePadOutput
from gremlin.ui.ui_common import (
    QDataComboBox,
)
from gremlin.util import safe_read

syslog = logging.getLogger("system")


class MapToGamepadWidget(gremlin.input_item.AbstractActionWidget):
    """Select the Xbox controller and target control for an input."""

    def __init__(self, action_data, parent=None):
        """Creates a new instance.

        :param action_data the data managed by this widget
        :param parent the parent of this widget
        """
        super().__init__(action_data, QtWidgets.QVBoxLayout, parent=parent)
        self.action_data = action_data

    def _create_ui(self):
        """Creates the UI components."""

        if not Shiboken.isValid(self):
            return
        el = gremlin.event_handler.EventListener()
        el.gamepad_change_event.connect(self._gamepad_count_changed)

        self.output_widget = QtWidgets.QWidget()
        self.output_layout = QtWidgets.QHBoxLayout(self.output_widget)

        self.device_selector = QDataComboBox()
        self.output_selector = QDataComboBox()

        self.output_layout.addWidget(QtWidgets.QLabel("Device:"))
        self.output_layout.addWidget(self.device_selector)
        self.output_layout.addWidget(QtWidgets.QLabel("Output:"))
        self.output_layout.addWidget(self.output_selector)
        self.output_layout.addStretch()

        self.output_selector.currentIndexChanged.connect(self._output_mode_changed)
        self.device_selector.currentIndexChanged.connect(self._device_changed)
        # self.output_widget.setContentsMargins(0,0,0,0)
        self.output_layout.setContentsMargins(0, 0, 0, 0)

        self.main_layout.addWidget(self.output_widget)

    def _populate_ui(self):
        """Populates the UI components."""
        gremlin.util.assert_ui_thread()
        if not Shiboken.isValid(self.output_widget):
            return
        devices = gremlin.gamepad_handling.gamepadDevices()
        is_enabled = len(devices) > 0
        self.setEnabled(is_enabled)
        with QtCore.QSignalBlocker(self.device_selector):
            self.device_selector.clear()
            # Match the registry key even when controller slots are sparse.
            for device in devices:
                index = device.get_index() - 1
                self.device_selector.addItem(f"Controller (XBOX 360 For Windows) [{index + 1}]", index)

        with QtCore.QSignalBlocker(self.output_selector):
            self.output_selector.clear()
            if self.action_data.get_input_type() == InputType.JoystickAxis:
                # axis or trigger
                self.output_selector.addItem("Left Stick X Axis", GamePadOutput.LeftStickX)
                self.output_selector.addItem("Left Stick Y Axis", GamePadOutput.LeftStickY)
                self.output_selector.addItem("Right Stick X Axis", GamePadOutput.RightStickX)
                self.output_selector.addItem("Right Stick Y Axis", GamePadOutput.RightStickY)
            else:
                # button
                self.output_selector.addItem("Button A", GamePadOutput.ButtonA)
                self.output_selector.addItem("Button B", GamePadOutput.ButtonB)
                self.output_selector.addItem("Button X", GamePadOutput.ButtonX)
                self.output_selector.addItem("Button Y", GamePadOutput.ButtonY)
                self.output_selector.addItem("Button Start", GamePadOutput.ButtonStart)
                self.output_selector.addItem("Button Back", GamePadOutput.ButtonBack)
                self.output_selector.addItem("Button Guide", GamePadOutput.ButtonGuide)
                self.output_selector.addItem("Button Left Thumb", GamePadOutput.ButtonThumbLeft)
                self.output_selector.addItem("Button Right Thumb", GamePadOutput.ButtonThumbRight)
                self.output_selector.addItem("Button Shoulder Left", GamePadOutput.ButtonShoulderLeft)
                self.output_selector.addItem("Button Shoulder Right", GamePadOutput.ButtonShoulderRight)
                self.output_selector.addItem("Button DPad Left", GamePadOutput.ButtonDpadLeft)
                self.output_selector.addItem("Button DPad Right", GamePadOutput.ButtonDpadRight)
                self.output_selector.addItem("Button DPad Up", GamePadOutput.ButtonDpadUp)
                self.output_selector.addItem("Button DPad Down", GamePadOutput.ButtonDpadDown)

            self.output_selector.addItem("Left Trigger", GamePadOutput.LeftTrigger)
            self.output_selector.addItem("Right Trigger", GamePadOutput.RightTrigger)

            index = self.device_selector.findData(self.action_data.device_index)
            if index == -1 and is_enabled and self.action_data.output_mode == GamePadOutput.NotSet:
                index = 0
                self.action_data.device_index = self.device_selector.itemData(index)
            self.device_selector.setCurrentIndex(index)

            output_id = self.action_data.output_mode
            output_index = self.output_selector.findData(output_id)
            syslog.info(f"Mode: {output_id.name} Index: {output_index}")
            self.output_selector.setCurrentIndex(output_index)
            self.output_selector.setToolTip(
                "Triggers follow axis travel." if self.action_data.get_input_type() == InputType.JoystickAxis
                else "For either trigger, press for full travel and release to return to zero."
            )

    @QtCore.Slot()
    def _gamepad_count_changed(self):
        """number of devices changed"""
        gremlin.util.InvokeUiMethod(self._populate_ui)

    @QtCore.Slot()
    def _output_mode_changed(self):
        self.action_data.output_mode = self.output_selector.currentData()
        self.action_data.notifyContentChanged()
        verbose = gremlin.config.Configuration().verbose
        if verbose:
            syslog.info(f"OUTPUT MODE: changed to {self.action_data.output_mode}")

    @QtCore.Slot()
    def _device_changed(self):
        self.action_data.device_index = self.device_selector.currentData()
        self.action_data.notifyContentChanged()


class MapToGamepadFunctor(gremlin.base_profile.AbstractFunctor):
    """Route analog axes and momentary inputs to local or remote Xbox controls."""

    def __init__(self, action_data, parent=None):
        """Creates a new functor with the provided data.

        :param action contains parameters to use with the functor
        """
        super().__init__(action_data, parent)
        self.action_data = action_data

    def process_event(self, event, value, extra_data=None):

        verbose = gremlin.config.Configuration().verbose_mode_outputs
        if verbose:
            syslog.error(f"VIGEM: event: {event!s}")

        (is_local, is_remote) = self.action_data.sendFlags()
        if event.force_remote:
            # force remote mode on if specified in the event
            is_remote = True
            is_local = False

        if is_local:
            vigem = gremlin.gamepad_handling.getGamepad(self.action_data.device_index)
            if vigem is None:
                if verbose:
                    syslog.error(f"VIGEM: no device found index: {self.action_data.device_index}")
                if not is_remote:
                    return False
                is_local = False

        output_mode = self.action_data.output_mode
        if output_mode == GamePadOutput.NotSet:
            return True  # nothing to do
        # vigem : vg.VX360Gamepad
        trigger = output_mode in (GamePadOutput.LeftTrigger, GamePadOutput.RightTrigger)
        if event.is_axis or trigger:
            if not event.is_axis:
                vscaled = 1.0 if event.is_pressed else 0.0
            elif trigger:
                vscaled = gremlin.util.scale_to_range(value.current, target_min=0.0, target_max=1.0)
            else:
                vscaled = value.current
            if is_local:
                if output_mode == GamePadOutput.LeftStickX:
                    if verbose:
                        syslog.error(f"VIGEM: left X: {vscaled}")
                    vigem.left_joystick_float_x(vscaled)
                elif output_mode == GamePadOutput.LeftStickY:
                    if verbose:
                        syslog.error(f"VIGEM: left Y: {vscaled}")
                    vigem.left_joystick_float_y(vscaled)
                if output_mode == GamePadOutput.RightStickX:
                    if verbose:
                        syslog.error(f"VIGEM: right X: {vscaled}")
                    vigem.right_joystick_float_x(vscaled)
                elif output_mode == GamePadOutput.RightStickY:
                    if verbose:
                        syslog.error(f"VIGEM: right Y: {vscaled}")
                    vigem.right_joystick_float_y(vscaled)
                if output_mode == GamePadOutput.LeftTrigger:
                    if verbose:
                        syslog.error(f"VIGEM: left trigger: {vscaled}")
                    vigem.left_trigger_float(vscaled)
                if output_mode == GamePadOutput.RightTrigger:
                    if verbose:
                        syslog.error(f"VIGEM: right trigger: {vscaled}")
                    vigem.right_trigger_float(vscaled)
            if is_remote:
                gremlin.remote.remote_client.send_gamepad_axis(self.action_data.device_index, output_mode, vscaled)
        else:  # momentary
            if output_mode == GamePadOutput.ButtonA:
                button = vc.XUSB_BUTTON.XUSB_GAMEPAD_A
            elif output_mode == GamePadOutput.ButtonB:
                button = vc.XUSB_BUTTON.XUSB_GAMEPAD_B
            elif output_mode == GamePadOutput.ButtonX:
                button = vc.XUSB_BUTTON.XUSB_GAMEPAD_X
            elif output_mode == GamePadOutput.ButtonY:
                button = vc.XUSB_BUTTON.XUSB_GAMEPAD_Y
            elif output_mode == GamePadOutput.ButtonStart:
                button = vc.XUSB_BUTTON.XUSB_GAMEPAD_START
            elif output_mode == GamePadOutput.ButtonBack:
                button = vc.XUSB_BUTTON.XUSB_GAMEPAD_BACK
            elif output_mode == GamePadOutput.ButtonGuide:
                button = vc.XUSB_BUTTON.XUSB_GAMEPAD_GUIDE
            elif output_mode == GamePadOutput.ButtonThumbRight:
                button = vc.XUSB_BUTTON.XUSB_GAMEPAD_RIGHT_THUMB
            elif output_mode == GamePadOutput.ButtonThumbLeft:
                button = vc.XUSB_BUTTON.XUSB_GAMEPAD_LEFT_THUMB
            elif output_mode == GamePadOutput.ButtonShoulderLeft:
                button = vc.XUSB_BUTTON.XUSB_GAMEPAD_LEFT_SHOULDER
            elif output_mode == GamePadOutput.ButtonShoulderRight:
                button = vc.XUSB_BUTTON.XUSB_GAMEPAD_RIGHT_SHOULDER
            elif output_mode == GamePadOutput.ButtonDpadDown:
                button = vc.XUSB_BUTTON.XUSB_GAMEPAD_DPAD_DOWN
            elif output_mode == GamePadOutput.ButtonDpadUp:
                button = vc.XUSB_BUTTON.XUSB_GAMEPAD_DPAD_UP
            elif output_mode == GamePadOutput.ButtonDpadLeft:
                button = vc.XUSB_BUTTON.XUSB_GAMEPAD_DPAD_LEFT
            elif output_mode == GamePadOutput.ButtonDpadRight:
                button = vc.XUSB_BUTTON.XUSB_GAMEPAD_DPAD_RIGHT
            else:
                button = None

            if button is not None:
                is_pressed = event.is_pressed
                if is_pressed:
                    auto_release = event.event_type in [InputType.Keyboard, InputType.KeyboardLatched, InputType.Midi, InputType.OpenSoundControl]
                    if auto_release:
                        if verbose:
                            syslog.info(f"VjoyRemap: autorelease enabled for {event!s}")
                        event_release = event.clone()
                        event_release.is_pressed = False

                        def callback():
                            self.process_event(event_release, value)

                        CallbackActions().register_callback(callback, event_release)

                if is_local:
                    if is_pressed:
                        if verbose:
                            syslog.error(f"VIGEM: button {button.name}: press")
                        vigem.press_button(button)
                    else:
                        if verbose:
                            syslog.error(f"VIGEM: button {button.name}: release")
                        vigem.release_button(button)
                if is_remote:
                    gremlin.remote.remote_client.send_gamepad_button(self.action_data.device_index, button, is_pressed)

        if is_local:
            vigem.update()  # sends the data to the controller

        return True


class MapToGamepad(gremlin.input_item.AbstractAction):
    """Map a physical input to a virtual Xbox controller."""

    name = "(legacy) Map to GamePad"
    tag = "map-to-gamepad"
    hint = "Sends game controller data."

    # trigger condition (trigger_on_press, trigger_on_release)
    default_button_activation = (True, True)
    # override allowed input types if different from default

    functor = MapToGamepadFunctor
    widget = MapToGamepadWidget

    def __init__(self, parent, extra_data: dict | None = None):
        """Creates a new instance.

        :param parent the container this action is part of
        """
        super().__init__(parent, extra_data=extra_data)
        self.parent = parent

        self.device_index = 0
        self._output_mode = GamePadOutput.NotSet

    @property
    def output_mode(self) -> GamePadOutput:
        return self._output_mode

    @output_mode.setter
    def output_mode(self, value: GamePadOutput):
        self._output_mode = value

    def display_name(self):
        """returns a display string for the current configuration"""
        return f"Gamepad: [{GamePadOutput.to_display_name(self.output_mode)}]"

    def icon(self):
        """Returns the icon to use for this action.

        :return icon representing this action
        """
        return "fa6s.gamepad"

    def requires_virtual_button(self):
        """Returns whether or not an activation condition is needed.

        :return True if an activation condition is required for this particular
            action instance, False otherwise
        """
        # Need virtual buttons for button inputs on axes and hats
        # if self.get_input_type() in [InputType.JoystickAxis, InputType.JoystickHat]:
        #     return True
        return False

    def _parse_xml(self, node, data=None, extra_data=None):
        """Reads the contents of an XML node to populate this instance.

        :param node the node whose content should be used to populate this
            instance
        """

        if "mode" in node.attrib:
            mode = node.get("mode")
            self.output_mode = GamePadOutput.to_enum(mode)

        self.device_index = safe_read(node, "device_index", int, 0)

    def _generate_xml(self):
        """Returns an XML node containing this instance's information.

        :return XML node containing the information of this  instance
        """
        node = ElementTree.Element(self.tag)
        mode = GamePadOutput.to_string(self.output_mode)
        node.set("mode", mode)
        node.set("device_index", str(self.device_index))
        return node

    def _is_valid(self):
        """Returns whether or not this action is valid.

        :return True if the action is configured correctly, False otherwise
        """
        return gremlin.gamepad_handling.gamepadAvailable()

    def to_html(self) -> str:
        """returns reporting graphviz data for this action"""
        from gremlin.reporting import ReportTable

        table = ReportTable(cellpadding=4)
        table.addField("Function", f"{GamePadOutput.to_display_name(self.output_mode)}")
        return table.to_html()


version = 1
name = "map-to-gamepad"
create = MapToGamepad
