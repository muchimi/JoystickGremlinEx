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

from __future__ import annotations  # deprecated with python 3.14+

import logging

from PySide6 import QtCore
from shiboken6 import Shiboken

import gremlin as gremlin
import gremlin.base_profile
import gremlin.config
import gremlin.curve_handler
import gremlin.event_handler
import gremlin.input_item
import gremlin.shared_state
import gremlin.ui.ui_common
import gremlin.util
from action_plugins.map_to_application import ClassVar
from gremlin.input_types import InputType
from gremlin.ui.ui_common import (
    QWarningWidget,
)

syslog = logging.getLogger("system")


class ResponseCurveExWidget(gremlin.input_item.AbstractActionWidget):
    """Widget that allows configuring the response of an axis to
    user inputs."""

    def __init__(self, action_data: ResponseCurveEx, parent=None):
        """Creates a new instance.

        :param action_data the data associated with this specific action.
        :param parent parent widget
        """
        super().__init__(action_data, parent=parent)

        self.is_inverted = False
        self.action_data = action_data

    def _create_ui(self):
        """Creates the required UI elements."""
        if not Shiboken.isValid(self):
            return

        msg = "Consider using <i><b>Vjoy Remap</b></i> to curve axis output to further reduce response latency.<br>Curve Ex should only be used in special situations that require chained or nested processing."
        warning_widget = QWarningWidget(msg)
        self.main_layout.addWidget(warning_widget)
        self.curve_widget = gremlin.curve_handler.AxisCurveWidget(self.action_data.curve_data, self)
        self.main_layout.addWidget(self.curve_widget)

        el = gremlin.event_handler.EventListener()
        el.joystick_event.connect(self._joystick_event_handler)
        el.profile_start.connect(self._profile_start)
        el.profile_stop.connect(self._profile_stop)

    def _populate_ui(self):

        # get the current value and update the curve on start
        astate = gremlin.event_handler.AxisState()
        values = astate.getAxisValues(self.action_data.hardware_device_guid, self.action_data.hardware_input_id)
        if values is not None:
            self.curve_widget.update_value(values[0])

    @QtCore.Slot()
    def _profile_start(self):
        # listen to hardware events
        if self.action_data.show_input_axis:
            el = gremlin.event_handler.EventListener()
            el.joystick_event.disconnect(self._joystick_event_handler)

    @QtCore.Slot()
    def _profile_stop(self):
        # listen to hardware events
        if self.action_data.show_input_axis:
            el = gremlin.event_handler.EventListener()
            el.joystick_event.connect(self._joystick_event_handler)

    def _joystick_event_handler(self, event):
        """handles joystick input"""

        if not event.is_axis:
            # ignore if not an axis event
            return

        if gremlin.shared_state.is_running:
            # ignore if profile is running
            return

        if self.action_data.hardware_device_guid != event.device_guid:
            # ignore if a different input device
            return

        if self.action_data.hardware_input_id != event.identifier:
            # ignore if a different input axis on the input device
            return

        gremlin.util.InvokeUiMethod(self._update_curve_value_ui, event.value)

    def _update_curve_value_ui(self, value: float):
        gremlin.util.assert_ui_thread()
        if Shiboken.isValid(self.curve_widget):
            self.curve_widget.update_value(value)


class ResponseCurveExFunctor(gremlin.base_profile.AbstractFunctor):
    def __init__(self, action_data: ResponseCurveEx, parent=None):
        super().__init__(action_data, parent)
        self.curve_data = action_data.curve_data
        self.curve_data.curve_update()

    def process_event(self, event, action_value, extra_data=None):
        if event.is_axis:
            verbose = gremlin.config.Configuration().verbose_mode_joystick
            if event.curve_value is not None:
                value = event.curve_value
                if verbose:
                    source = "curve value"

            else:
                value = action_value.current
                if verbose:
                    source = "action current"

            curved_value = self.curve_data.curve_value(value)

            if verbose:
                syslog.info(f"CURVE: using input from [{source}] value {value:0.3f} -> curved: {curved_value:0.3f}")

            event.curve_value = curved_value
            action_value.current = curved_value
        return True


class ResponseCurveEx(gremlin.input_item.AbstractAction):
    """Represents axis response curve mapping."""

    name = "Response Curve Ex"
    tag = "response-curve-ex"
    hint = """Applies a response curve to the input.
This effect is cummulative and is applied before any actions are executed,
even if this action appears after other actions.
If applying a curve to an output axis, use VJOY Remap instead for improved performance."""

    # trigger condition (trigger_on_press, trigger_on_release)
    default_button_activation = (True, True)

    # override allowed input if different from default
    input_types: ClassVar[list[InputType]] = [InputType.JoystickAxis]

    functor = ResponseCurveExFunctor
    widget = ResponseCurveExWidget

    def __init__(self, parent, extra_data: dict | None = None):
        """Creates a new ResponseCurve instance.

        :param parent the parent profile.InputItem of this instance
        """
        super().__init__(parent, extra_data=extra_data)
        self.parent = parent
        self.curve_data = gremlin.curve_handler.AxisCurveData()
        # uptate m76T62 - ignore any calibration data
        # self.curve_data.calibration = gremlin.ui.axis_calibration.CalibrationManager().getCalibration(self.hardware_device_guid, self.hardware_input_id)
        self.curve_data.curve_update()
        self.show_input_axis = gremlin.config.Configuration().show_input_axis
        self.setPriority(1)  # execute before other nodes (default priority is 5)

    def getCurveData(self):
        """returns the curve data"""
        return self.curve_data

    def display_name(self):
        return "ResponseCurveEx"

    def icon(self):
        """Returns the icon representing the action."""
        return "mdi.chart-bell-curve"
        # return f"{os.path.dirname(os.path.realpath(__file__))}/icon.png"

    def requires_virtual_button(self):
        """Returns whether or not an activation condition is needed.

        :return True if an activation condition is needed, False otherwise
        """
        return False

    def _parse_xml(self, node, data=None, extra_data=None):
        """Parses the XML corresponding to a response curve.

        :param node the XML node to parse
        """

        self.curve_data._parse_xml(node)

    def _generate_xml(self):
        """Generates a XML node corresponding to this object.

        :return XML node representing the object's data
        """

        node = self.curve_data._generate_xml()
        node.tag = "response-curve-ex"
        return node

    def _is_valid(self):
        """Returns whether or not the action is configured correctly.

        :return True if the action is configured correctly, False otherwise
        """
        return True

    def to_html(self) -> str:
        """returns reporting graphviz data for this action"""
        return self.curve_data.to_html()


version = 1
name = "response-curve-ex"
create = ResponseCurveEx
