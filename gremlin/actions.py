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

import logging
import time
from abc import ABCMeta, abstractmethod

import dinput
import gremlin.base_profile
import gremlin.config
import gremlin.fsm
import gremlin.input_types
import gremlin.joystick_handling
import gremlin.shared_state
import gremlin.util
from gremlin.input_item import AbstractAction, AbstractCondition, AbstractContainer
from gremlin.input_types import InputType
from gremlin.module_conditions import evaluate_module_condition, get_module_condition
from gremlin.types import AxisButtonDirection

syslog = logging.getLogger("system")


class Value:
    """Represents an input value, keeping track of raw and "seen" value."""

    def __init__(self, value: float = 0.0, raw: float | None = None, is_pressed: bool | None = None):
        """Creates a new value and initializes it.

        :param raw the initial raw data
        """
        self._raw = raw if raw is not None else value
        self._current = value
        self._is_pressed = is_pressed

    @property
    def raw(self):
        """Returns the raw unmodified value.

        :return raw unmodified value
        """
        return self._raw

    @raw.setter
    def raw(self, value: float):
        self._raw = value

    @property
    def current(self) -> float:
        """Returns the current, potentially, modified value.

        :return current and potentially modified value
        """
        return self._current

    @current.setter
    def current(self, current: float):
        """Sets the current value which may differ from the raw one.

        :param current the new current value
        """
        self._current = current

    @property
    def is_pressed(self) -> bool:
        if self._is_pressed is not None:
            return self._is_pressed
        return isinstance(self._current, bool) and self.current

    @is_pressed.setter
    def is_pressed(self, value: bool):
        self._is_pressed = value

    def clone(self):
        """clones this value"""
        import copy

        if (type(self) is Value and len(self.__dict__) == 3
                and type(self._raw) in (float, int, bool, type(None))
                and type(self._current) in (float, int, bool, type(None))
                and type(self._is_pressed) in (bool, type(None))):
            clone = Value.__new__(Value)
            clone._raw = self._raw
            clone._current = self._current
            clone._is_pressed = self._is_pressed
            return clone
        # Preserve deepcopy behavior for mutable payloads, subclasses, and
        # plugin-added attributes.
        return copy.deepcopy(self)

    def invert(self):
        """inverts itself for pressed state"""
        e = self.clone()
        e.is_pressed = not self.is_pressed
        if isinstance(self._current, bool):
            e._current = not e._current
        return e


class KeyboardCondition(AbstractCondition):
    """Condition verifying the state of keyboard keys.

    The conditions that can be checked on a keyboard is whether or not a
    particular key is pressed or released.
    """

    def __init__(self, scan_code, is_extended, comparison, input_item=None, container_condition=False, target=None):
        """Creates a new instance.

        :param scan_code the scan code of the key to evaluate
        :param is_extended whether or not the key code is extended
        :param comparison the comparison operation to perform when evaluated
        """
        assert isinstance(input_item, gremlin.keyboard.Key), "invalid input_item for keyboard condition"
        super().__init__(comparison, container_condition, target=target)
        self.input_item = input_item

    def __call__(self, event, value, extra_data=None):
        # default call
        return self.process_event(event, value, extra_data)

    def process_event(self, event, value, extra_data=None):
        """Evaluates the condition using the condition and provided data.

        :param event raw event that caused the condition to be evaluated
        :param value the possibly modified value
        :return True if the condition is satisfied, False otherwise
        """
        # key_pressed = gremlin.input_devices.Keyboard().is_pressed(self.key)
        config = gremlin.config.Configuration()
        verbose = config.verbose_mode_condition or config.verbose_mode_execution
        syslog = logging.getLogger("system")
        # verbose = True

        if verbose:
            logtabs = gremlin.shared_state.logTabs(True)

        key = self.input_item
        if not key:
            return True  # no key = pass

        key_pressed = key.latched
        if self.comparison == "pressed":
            state = key_pressed
        else:
            state = not key_pressed

        if verbose:
            syslog.info(
                f"{logtabs}KeyboardCondition: key: {self.input_item.display_name} pressed {key_pressed} - condition return state: {gremlin.util.ansiResult(state)}"
            )
        return state

    def condition_name(self) -> str:
        return f"KeyboardCondition {self.input_item.display_name}"

    def __str__(self):
        return self.condition_name()


class NumericCondition(AbstractCondition):
    """Base for conditions comparing a finite reading against one or two thresholds."""

    def __init__(self, condition, target=None):
        super().__init__(condition.comparison, target=target)
        self.minimum = condition.minimum
        self.maximum = condition.maximum
        self.valid = condition.is_valid()

    def matches_number(self, reading):
        from math import isfinite

        if not self.valid or type(reading) not in (int, float) or not isfinite(reading):
            return False
        match self.comparison:
            case "equal":
                return reading == self.minimum
            case "not_equal":
                return reading != self.minimum
            case "inside":
                return self.minimum <= reading <= self.maximum
            case "outside":
                return reading < self.minimum or reading > self.maximum
            case "less":
                return reading < self.minimum
            case "greater":
                return reading > self.minimum
            case "less_equal":
                return reading <= self.minimum
            case "greater_equal":
                return reading >= self.minimum
        return False


class ModuleCondition(NumericCondition):
    """Evaluate a module predicate by GUID each time the mapping runs."""

    def __init__(self, condition, target=None):
        super().__init__(condition, target=target)
        self.module_condition_id = condition.module_condition_id
        self.input_key = condition.input_key

    def __call__(self, event, value, extra_data=None):
        return self.process_event(event, value, extra_data)

    def process_event(self, event, value, extra_data=None):
        if not self.valid:
            return False
        profile = gremlin.shared_state.current_profile
        if self.input_key:
            entry = get_module_condition(self.module_condition_id, profile)
            if entry is None or entry.inputs is None:
                return False
            try:
                item = entry.inputs().get(self.input_key)
                if item is None:
                    return False
                reading = item.read()
            except Exception:
                syslog.exception("Failed to read %s input %s", entry.name, self.input_key)
                return False
            if item.numeric:
                return self.matches_number(reading)
            return self.comparison in ("true", "false") and reading is (self.comparison == "true")
        result = evaluate_module_condition(self.module_condition_id, profile)
        return result is (self.comparison == "true")

    def condition_name(self):
        entry = get_module_condition(self.module_condition_id, gremlin.shared_state.current_profile)
        name = entry.name if entry else self.module_condition_id
        if self.input_key:
            name = f"{name} {self.input_key}"
        return f"Module condition {name} is {self.comparison}"


class TelemetryCondition(AbstractCondition):
    """Evaluate message edges on the triggering packet and levels on the latest reading."""

    def __init__(self, condition, target=None):
        super().__init__(condition.comparison, target=target)
        self.source = condition.source
        self.address = condition.address.casefold() if self.source == "osc" else condition.address
        self.parameter = condition.parameter
        self.minimum = condition.minimum
        self.maximum = condition.maximum
        self.valid = condition.is_valid()

    def __call__(self, event, value, extra_data=None):
        return self.process_event(event, value, extra_data)

    def process_event(self, event, value, extra_data=None):
        from gremlin.osc_triggers import MESSAGE_EVENT_CONDITIONS, message_condition_matches

        if not self.valid:
            return False
        sample = (getattr(event, "extra_data", None) or {}).get("message_condition_sample")
        previous = None
        if sample is not None and (sample.source, sample.address) == (self.source, self.address):
            args, previous = sample.args, sample.previous
        elif self.comparison in MESSAGE_EVENT_CONDITIONS:
            return False
        elif self.source == "telemetry":
            from gremlin.telemetry import TelemetryHub

            args = TelemetryHub().latest(self.address)
        else:
            from gremlin.ui.osc_device import OscInterface

            args = OscInterface().latest_message(self.address)
        return message_condition_matches(self.comparison, self.parameter, self.minimum, self.maximum, args, previous)

    def condition_name(self):
        return f"{self.source.upper()} {self.address} · {self.comparison}"


class StateCondition(AbstractCondition):
    """Condition verifying a state"""

    def __init__(self, condition, container_condition=False, target: AbstractContainer | AbstractAction = None):
        """Creates a new instance.

        :param key: name of the state
        :param is_extended whether or not the key code is extended
        :param comparison the comparison operation to perform when evaluated
        """
        super().__init__(condition.comparison, container_condition, target=target)

        self.key = condition.key
        self.ignore_release = condition.ignore_release

    def __call__(self, event, value, extra_data=None):
        # default call
        return self.process_event(event, value, extra_data)

    def process_event(self, event, value, extra_data=None):
        """Evaluates the condition using the condition and provided data.
        :param event raw event that caused the condition to be evaluated
        :param value the possibly modified value
        :return True if the condition is satisfied, False otherwise
        """
        import gremlin.ui.state_device

        verbose = gremlin.config.Configuration().verbose_mode_condition
        syslog = logging.getLogger("system")

        sd = gremlin.ui.state_device.StateData()
        value = sd.value(self.key)

        if verbose:
            logtabs = gremlin.shared_state.logTabs(True)
            state_stub = (
                f"StateCondition: key: [{self.key}] comparison: [{self.comparison}] current state value: [{value}] ignore release: [{self.ignore_release}]"
            )

        if value is None:
            # success if the state is not found
            if verbose:
                syslog.info(f"{logtabs}{state_stub} - condition return state: {gremlin.util.ansiPass()}")
            return True

        state = False

        if not event.is_pressed and not value and self.ignore_release or self.comparison == "pressed" and value or self.comparison == "released" and not value:
            state = True

        if verbose:
            syslog.info(f"{logtabs}{state_stub} - condition return state: {gremlin.util.ansiResult(state)}")
        return state

    def condition_name(self) -> str:
        return f"StateCondition: [{self.key}] "

    def __str__(self):
        return self.condition_name()


class ModeCondition(AbstractCondition):
    """Condition verifying a runtime mode"""

    def __init__(self, condition, container_condition=False, target: AbstractContainer | AbstractAction = None):
        """Creates a new instance.

        :param key: name of the state
        :param is_extended whether or not the key code is extended
        :param comparison the comparison operation to perform when evaluated
        """
        super().__init__(condition.comparison, container_condition, target=target)
        self.mode = condition.mode
        self.ignore_release = condition.ignore_release

    def __call__(self, event, value, extra_data=None):
        # default call
        return self.process_event(event, value, extra_data)

    def process_event(self, event, value, extra_data=None):
        """Evaluates the condition using the condition and provided data.
        :param event raw event that caused the condition to be evaluated
        :param value the possibly modified value
        :return True if the condition is satisfied, False otherwise
        """
        import gremlin.shared_state

        verbose = gremlin.config.Configuration().verbose_mode_condition

        if verbose:
            logtabs = gremlin.shared_state.logTabs(True)

        current_mode = gremlin.shared_state.current_mode

        if current_mode is None:
            # success if the mode is not found
            if verbose:
                syslog.info(f"{logtabs}ModeCondition: key: [N/A] condition return state: {gremlin.util.ansiPass()}")
            return True

        state = False

        if not event.is_pressed and not current_mode and self.ignore_release:
            state = True
        elif self.comparison == "equal":
            state = self.mode == current_mode
        elif self.comparison == "not_equal":
            state = self.mode != current_mode

        if verbose:
            syslog.info(
                f"{logtabs}ModeCondition: pressed {value} current mode [{current_mode}] test mode: [{self.mode}] - condition return state: {gremlin.util.ansiResult(state)}"
            )
        return state

    def condition_name(self) -> str:
        return f"ModeCondition: [{self.mode}] "

    def __str__(self):
        return self.condition_name()


class JoystickCondition(AbstractCondition):
    """Condition verifying the state of a joystick input.

    Joysticks have three possible input types: axis, button, or hat and each
    have their corresponding possibly sates. An axis can be inside or outside
    a specific range. Buttons can be pressed or released and hats can be in
    one of eight possible directions.
    """

    def __init__(self, condition, container_condition=False, target: AbstractContainer | AbstractAction = None):
        """Creates a new instance.

        :param condition the condition to check against
        """
        super().__init__(condition.comparison, container_condition, target=target)
        self.device_guid = condition.device_guid
        self.input_type = condition.input_type
        self.input_id = condition.input_id
        # hat number or 0 for axis and buttons
        self.input_index = condition.input_index if hasattr(condition, "input_index") else 0
        self.condition = condition
        self.ignore_release = condition.ignore_release
        self.delay = condition.delay  # delay in seconds

    def __call__(self, event, value, extra_data=None):
        # default call
        return self.process_event(event, value, extra_data)

    def process_event(self, event, value, extra_data=None):
        """Evaluates the condition using the condition and provided data.

        :param event raw event that caused the condition to be evaluated
        :param value the possibly modified value
        :return True if the condition is satisfied, False otherwise
        """
        import gremlin.event_handler

        verbose = gremlin.config.Configuration().verbose_mode_condition

        if verbose:
            logtabs = gremlin.shared_state.logTabs(True)
            info = gremlin.joystick_handling.getDevice(self.device_guid)

        joy = gremlin.input_devices.JoystickProxy()[self.device_guid]
        if joy is None:
            # device not found - ignore
            return False

        if self.device_guid == getattr(gremlin.shared_state, "loopback_tab_guid", None):
            if self.input_type == InputType.JoystickAxis and not joy.is_axis_valid(self.input_id):
                return False
            if self.input_type == InputType.JoystickButton and not joy.is_button_valid(self.input_id):
                return False

        if self.input_type == InputType.JoystickAxis:
            retval = False

            if self.condition.use_calibrated_data:
                # calibrated value
                value = gremlin.joystick_handling.get_curved_axis(self.device_guid, self.input_id)
                if verbose:
                    raw = gremlin.joystick_handling.get_axis(self.device_guid, self.input_id)
                    syslog.info(f"{logtabs}condition input value (filtered): raw: {raw:0.3f} included: {value:0.3f}")
            else:
                # raw value
                value = gremlin.joystick_handling.get_axis(self.device_guid, self.input_id)
                if verbose:
                    syslog.info(f"{logtabs}condition input value (raw): {value:0.3f}")
                # value = joy.axis(self.input_id).value
            r1 = self.condition.range[0]
            r2 = self.condition.range[1]
            if value is None:
                return False
            in_range = gremlin.util.valueInRange(value, r1, r2)

            if self.condition.comparison in ("inside", "outside"):
                retval = in_range if self.comparison == "inside" else not in_range
            if verbose:
                syslog.info(
                    f"{logtabs}JoystickCondition: Axis range comparison: [{self.comparison}]: device {info.name} input: {self.input_id} range: {self.condition.range[0]:0.3f} to {self.condition.range[1]:0.3f} read value: {joy.axis(self.input_id).value:0.3f} return: {gremlin.util.ansiResult(retval)}"
                )
            return retval

        elif self.input_type == InputType.JoystickButton:
            is_pressed = gremlin.joystick_handling.get_button(self.device_guid, self.input_id)
            if not event.is_pressed and not is_pressed and self.ignore_release:
                # succeed on release
                if verbose:
                    syslog.info(
                        f"{logtabs}JoystickCondition: Button {self.comparison}: device {info.name} input: {self.input_id} pressed: {is_pressed} return: PASS (ignore release mode enabled)"
                    )
                return True

            retval = False

            match self.comparison:
                case "pressed":
                    retval = is_pressed
                case "released":
                    retval = not is_pressed
                case "notchangedin":
                    reg = gremlin.event_handler.EventRegistry()
                    last_timestamp = reg.getLastEvent(self.device_guid, self.input_type, self.input_id)
                    if last_timestamp:
                        now = time.time()
                        retval = now - last_timestamp > self.delay
                    else:
                        retval = True  # pass
                case "changedin":
                    reg = gremlin.event_handler.EventRegistry()
                    last_timestamp = reg.getLastEvent(self.device_guid, self.input_type, self.input_id)
                    if last_timestamp:
                        now = time.time()
                        retval = now - last_timestamp <= self.delay
                    else:
                        retval = False  # fail

                case _:
                    syslog.error(f"Don't know how to handle joystick condition: {self.comparison}")
                    return False
            if verbose:
                syslog.info(
                    f"{logtabs}JoystickCondition: Button {self.comparison}: device {info.name} input: {self.input_id} pressed: {is_pressed} return: {gremlin.util.ansiResult(retval)}"
                )
            return retval

        elif self.input_type == InputType.JoystickHat:
            direction = gremlin.joystick_handling.get_hat_position(self.device_guid, self.input_id)  # tuple
            if not event.is_pressed and direction == (0, 0) and self.ignore_release:
                # succeed on release
                if verbose:
                    syslog.info(
                        f"{logtabs}JoystickCondition: Hat {self.comparison}: device {info.name} input: {self.input_id} direction: {direction} return: {gremlin.util.ansiPass()} (ignore release mode enabled)"
                    )
                return True

            retval = direction == gremlin.util.hat_direction_to_tuple(self.comparison)
            if verbose:
                syslog.info(
                    f"{logtabs}JoystickCondition: Hat Device {info.name} input: {self.input_id} comparison: {self.comparison} direction: {direction} return: {gremlin.util.ansiResult(retval)}"
                )
            return retval
        else:
            syslog.warning(f"JoystickCondition: Invalid input_type {self.input_type} received")
            return False

    def condition_name(self) -> str:
        info = gremlin.joystick_handling.getDevice(self.device_guid)
        match self.input_type:
            case InputType.JoystickButton:
                state = gremlin.joystick_handling.get_button(self.device_guid, self.input_id)
            case InputType.JoystickHat:
                state = gremlin.joystick_handling.get_hat(self.device_guid, self.input_id)
            case InputType.JoystickAxis:
                state = f"{gremlin.joystick_handling.get_axis(self.device_guid, self.input_id):0.3f}"
            case _:
                state = "N/A"
        logtabs = gremlin.shared_state.logTabs()
        return f"{logtabs}\tJoystickCondition: mode: {self.comparison} type: {gremlin.input_types.InputType.to_display_name(self.input_type)} input: {self.input_id} device: [{info.name if info else 'ID not found:' + str(self.device_guid)}] state: {state} "

    def __str__(self):
        return self.condition_name()


class VJoyCondition(AbstractCondition):
    """Condition verifying the state of a vJoy input.

    vJoy devices have three possible input types: axis, button, or hat and each
    have their corresponding possibly sates. An axis can be inside or outside
    a specific range. Buttons can be pressed or released and hats can be in
    one of eight possible directions.
    """

    def __init__(self, condition, container_condition=False, target: AbstractContainer | AbstractAction = None):
        """Creates a new instance.

        :param condition the condition to check against
        """
        super().__init__(condition.comparison, container_condition, target=target)

        self.vjoy_id = condition.vjoy_id
        device = gremlin.joystick_handling.get_virtual_device(self.vjoy_id)
        self.device_guid = device.device_guid if device is not None else None
        self._maestro_output = device is not None and device.device_type == gremlin.types.DeviceType.Maestro
        self.input_type = condition.input_type
        self.input_id = condition.input_id
        self.input_index = condition.input_index if hasattr(condition, "input_index") else 0
        self.condition = condition
        self.ignore_release = condition.ignore_release

    def __call__(self, event, value, extra_data=None):
        # default call
        return self.process_event(event, value, extra_data)

    def process_event(self, event, value, extra_data=None):
        """Evaluates the condition using the condition and provided data.

        :param event raw event that caused the condition to be evaluated
        :param value the possibly modified value
        :return True if the condition is satisfied, False otherwise
        """

        config = gremlin.config.Configuration()
        verbose = config.verbose_mode_condition or config.verbose_mode_vjoy
        syslog = logging.getLogger("system")

        if verbose:
            logtabs = gremlin.shared_state.logTabs(True)

        target = gremlin.joystick_handling.get_output_target(self.vjoy_id)
        maestro_target = target is not None and target.kind == "maestro"
        loopback_target = gremlin.joystick_handling.is_loopback_output(self.vjoy_id)
        read_output = maestro_target or self._maestro_output or loopback_target
        if loopback_target:
            if target is None:
                return False
            joy = gremlin.joystick_handling.get_output_device(self.vjoy_id, target=target)
            if joy is None or not (
                self.input_type == InputType.JoystickAxis and joy.is_axis_valid(self.input_id)
                or self.input_type == InputType.JoystickButton and joy.is_button_valid(self.input_id)
            ):
                return False
        elif maestro_target:
            joy = target.maestro
        elif self._maestro_output:
            joy = gremlin.joystick_handling.get_output_device(self.vjoy_id)
        elif self.device_guid is not None:
            joy = gremlin.input_devices.JoystickProxy()[self.device_guid]
        else:
            syslog.warning(f"VJoyCondition: GUID for vJoy {self.vjoy_id} not found")
            return False
        if joy is None:
            # device not found - ignore
            if verbose:
                syslog.warning(
                    f"{logtabs}VjoyCondition: device not found: {self.device_guid} {gremlin.joystick_handling.device_name_from_guid(self.device_guid)}"
                )
            return False

        if verbose:
            info = target.device if read_output and target is not None else gremlin.joystick_handling.getDevice(self.device_guid)

        if self.input_type == InputType.JoystickAxis:
            retval = False
            current_value = joy.axis(self.input_id).value + 0.0
            r1 = self.condition.range[0]
            r2 = self.condition.range[1]
            in_range = gremlin.util.valueInRange(current_value, r1, r2)

            if self.comparison in ("inside", "outside"):
                retval = in_range if self.comparison == "inside" else not in_range
            if verbose:
                syslog.info(
                    f"{logtabs}VjoyCondition: Axis {self.comparison}: device {info.name} input: {self.input_id} range: {self.condition.range[0]:0.3f} to {self.condition.range[1]:0.3f} read value: {joy.axis(self.input_id).value:0.3f} return: {gremlin.util.ansiResult(retval)}"
                )
            return retval

        elif self.input_type == InputType.JoystickButton:
            is_pressed = joy.button(self.input_id).is_pressed if read_output else gremlin.joystick_handling.get_button(self.device_guid, self.input_id)
            if not event.is_pressed and not is_pressed and self.ignore_release:
                # succeed on release
                if verbose:
                    syslog.info(
                        f"{logtabs}VjoyCondition: Button {self.comparison}: device {info.name} input: {self.input_id} pressed: {is_pressed} return: {gremlin.util.ansiPass()} (ignore release mode enabled)"
                    )
                return True

            retval = False

            if self.comparison == "pressed":
                retval = is_pressed  # true if the vjoy button is pressed
            elif self.comparison == "released":
                retval = not is_pressed  # true if the vjoy button is not pressed
            else:
                syslog.error(f"VjoyCondition: Button {self.comparison} is not a valid condition for a button")

            if verbose:
                syslog.info(
                    f"{logtabs}VjoyCondition: Button {self.comparison}: device {info.name} input: {self.input_id} return: {gremlin.util.ansiResult(retval)}"
                )

            return retval

        elif self.input_type == InputType.JoystickHat:
            direction = joy.hat(self.input_id).direction if read_output else gremlin.joystick_handling.get_hat_position(self.device_guid, self.input_id)
            if not event.is_pressed and direction == (0, 0) and self.ignore_release:
                # succeed on release
                if verbose:
                    syslog.info(
                        f"{logtabs}VjoyCondition: Hat {self.comparison}: device {info.name} input: {self.input_id} direction: {direction} return: {gremlin.util.ansiPass()} (ignore release mode enabled)"
                    )
                return True

            retval = direction == gremlin.util.hat_direction_to_tuple(self.comparison)
            if verbose:
                syslog.info(
                    f"{logtabs}VjoyCondition: Hat Device {info.name} input: {self.input_id} comparison: {self.comparison} direction: {direction} return: {gremlin.util.ansiResult(retval)}"
                )
            return retval
        else:
            syslog.warning(f"VjoyCondition: Invalid input_type {self.input_type} received")
            return False

    def condition_name(self) -> str:
        return f"Virtual Condition: mode: {self.comparison} type: {gremlin.input_types.InputType.to_display_name(self.input_type)} input: {self.input_id} device: {self.condition.device_name} "

    def __str__(self):
        return self.condition_name()


class VirtualButtonCondition(AbstractCondition):
    """condition testing container virtual buttons"""

    def __init__(self, data):
        import gremlin.base_buttons

        super().__init__()
        if isinstance(data, gremlin.base_buttons.VirtualAxisButton):
            # convert to the processing button
            self.virtual_button = AxisButton(data.lower_limit, data.upper_limit, data.direction)
        elif isinstance(data, gremlin.base_buttons.VirtualHatButton):
            self.virtual_button = HatButton(data.directions)
        else:
            self.virtual_button = data

    def __call__(self, event, value, extra_data: dict | None = None):
        # default call
        return self.process_event(event, value, extra_data)

    def process_event(self, event, value, extra_data: dict | None = None):
        if extra_data is None:
            extra_data = {}
        extra_data["virtual_button"] = self.virtual_button
        result = self.virtual_button.process_event(event)
        if result:
            # convert the vent to a fake event button from a joystick axis event
            is_pressed = self.virtual_button.is_pressed
            value.current = is_pressed
            event.fake_button(is_pressed)  # issue press or release depending
        return result

    def condition_name(self) -> str:
        return f"VirtualButtonCondition: {self.virtual_button!s}]"

    def __str__(self):
        return self.condition_name()


# class ModeCondition(AbstractCondition):
#     ''' condition verifying the runtime mode '''
#     def __init__(self, mode):
#         """Creates a new instance.

#         :param comparison the comparison operation to perform when evaluated
#         """
#         super().__init__(mode)

#     def __call__(self, event, value, extra_data = None):
#         # default call
#         return self.process_event(event, value, extra_data)

#     def process_event(self, event, value, extra_data = None):
#         return self.comparison == gremlin.shared_state.runtime_mode

#     def condition_name(self)->str:
#         return f"ModeCondition: mode: [{self.comparison}]"


class InputActionCondition(AbstractCondition):
    """Condition verifying the state of the triggering input itself. (ActionActivationCondition)

    This checks the state of the input that triggered the event in the first
    place.
    """

    def __init__(self, comparison, container_condition=False, target: AbstractContainer | AbstractAction = None):
        """Creates a new instance.

        :param comparison the comparison operation to perform when evaluated
        """
        super().__init__(comparison, container_condition, target=target)

    def __call__(self, event, value, extra_data=None):
        # default call
        return self.process_event(event, value, extra_data)

    def process_event(self, event, value, extra_data=None):
        """Evaluates the condition using the condition and provided data.

        :param event raw event that caused the condition to be evaluated
        :param value the possibly modified value
        :return True if the condition is satisfied, False otherwise
        """

        verbose = gremlin.config.Configuration().verbose_mode_condition

        syslog = logging.getLogger("system")
        retval = False
        is_pressed = event.is_pressed
        if not is_pressed:
            # not a pressed type input
            is_pressed = False
        if self.comparison == "pressed":
            retval = is_pressed
        elif self.comparison == "released":
            retval = not is_pressed
            if retval:
                # flip the event to a press event so the item executes
                event.is_pressed = True
                if value is not None:
                    value.is_pressed = True

        elif self.comparison == "always":
            retval = True
            event.is_pressed = True
            if value is not None:
                value.is_pressed = True

        if verbose:
            logtabs = gremlin.shared_state.logTabs(True)
            syslog.info(f"{logtabs}InputActionCondition: comparison {self.comparison}: return: {gremlin.util.ansiResult(retval)}")
        return retval

    def condition_name(self) -> str:
        return f"InputActionCondition: condition: {self.comparison}"


class VirtualButton(metaclass=ABCMeta):
    """Implements a button like interface."""

    # Next identifier ID to use
    next_id = 1

    def __init__(self):
        """Creates a new instance."""
        self._fsm = self._initialize_fsm()
        self._is_pressed = False
        self._identifier = VirtualButton.next_id
        VirtualButton.next_id += 1

    @property
    def identifier(self):
        return self._identifier

    def _initialize_fsm(self):
        """Initializes the state of the button FSM."""
        states = ["up", "down"]
        actions = ["press", "release"]
        transitions = {
            ("up", "press"): gremlin.fsm.Transition(self._press, "down"),
            ("up", "release"): gremlin.fsm.Transition(self._noop, "up"),
            ("down", "release"): gremlin.fsm.Transition(self._release, "up"),
            ("down", "press"): gremlin.fsm.Transition(self._noop, "down"),
        }
        return gremlin.fsm.FiniteStateMachine("up", states, actions, transitions)

    def process_event(self, event):
        """Process the input event and updates the value as needed.

        :param event the input event that triggered this virtual button
        :return True if a state transition occurred, False otherwise
        """
        state_transition = self._do_process(event)
        return state_transition

    @abstractmethod
    def _do_process(self, event):
        """Implementation of the virtual button logic.

        This method has to be implemented in subclasses to provide the logic
        deciding when a state transition, i.e. button press or release
        occurs.

        :param event the input event that is used to decide on the state
        :return True if a state transition occurred, False otherwise
        """

    @property
    def is_pressed(self) -> bool:
        return self._is_pressed

    @is_pressed.setter
    def is_pressed(self, value: bool):
        self._is_pressed = value

    def _press(self):
        """Executes the "press" action."""
        self._is_pressed = True
        event = gremlin.event_handler.Event(
            InputType.VirtualButton,
            self._identifier,
            device_guid=dinput.GUID_Virtual,
            is_pressed=self._is_pressed,
            raw_value=self._is_pressed,
        )
        eh = gremlin.event_handler.EventListener()
        eh.virtual_event.emit(event)
        return True

    def _release(self):
        """Executes the "release" action."""
        self._is_pressed = False
        event = gremlin.event_handler.Event(
            InputType.VirtualButton,
            self._identifier,
            device_guid=dinput.GUID_Virtual,
            is_pressed=self._is_pressed,
            raw_value=self._is_pressed,
        )
        eh = gremlin.event_handler.EventListener()
        eh.virtual_event.emit(event)
        return True

    def _noop(self):
        """Performs no action."""
        return False


class AxisButton(VirtualButton):
    """Virtual button based around an axis."""

    def __init__(self, v1, v2, direction):
        """Creates a new instance.

        :param v1 lower axis value where the button range starts
        :param v2 upper axis value where the button range stops
        """
        super().__init__()
        if v1 > v2:
            v1, v2 = v2, v1
        self._min_range = v1
        self._max_range = v2
        self._direction = direction
        self._last_value = None
        self._pressed_issued = False  # true if a press event was issued
        self.forced_activation = False

    def _do_process(self, event):
        """Implementation of the virtual button logic.

        :param event the input event that is used to decide on the state
        :return True if a state transition occurred, False otherwise
        """

        result = False  # assume failed

        crossed = False
        direction = AxisButtonDirection.Anywhere
        v1 = self._min_range
        v2 = self._max_range
        last_value = self._last_value
        v = event.value
        is_pressed = False

        if last_value is None:
            # first time
            last_value = event.value
            last_inside_range = False
        else:
            # Check if we moved over the activation region between two
            # consecutive measurements

            if last_value < v1 and v >= v2 or last_value > v2 and v < v1:
                crossed = True

            # Determine direction in which the axis is moving
            if last_value < v:
                direction = AxisButtonDirection.Below
            elif last_value > v:
                direction = AxisButtonDirection.Above

        inside_range = gremlin.util.valueInRange(v, v1, v2)

        last_inside_range = gremlin.util.valueInRange(last_value, v1, v2)

        if self._pressed_issued and last_inside_range != inside_range:
            # button should be released because it was pressed before
            syslog.info(f"issue release {v:0.3f}")
            is_pressed = False
            result = True
            self._pressed_issued = False  # reset press event

        if not result:
            self._last_value = v
            self.forced_activation = crossed

            if crossed or (inside_range and not last_inside_range):
                is_pressed = True
                result = True

            if direction != AxisButtonDirection.Anywhere and self._direction != AxisButtonDirection.Anywhere:
                # Ensure we can only press a button by moving in the desired
                # direction, however, allow releasing in any direction
                if inside_range and direction != self._direction or crossed and direction != self._direction:
                    pass
                else:
                    result = False
                    is_pressed = False

        if result and is_pressed:
            syslog.info(f"issue press: {v:0.3f}")
            self._pressed_issued = True

        self.is_pressed = is_pressed

        verbose = gremlin.config.Configuration().verbose_mode_condition
        if verbose:
            syslog.info(
                f"Virtual button: range: {v1:0.3f} {v2:0.3f} crossed: {crossed} in range: {inside_range} last value: {last_value:0.3f} current value: {v:0.3f} pressed: {is_pressed} direction: {direction} result: {gremlin.util.ansiResult(result)}"
            )
        return result

    def __str__(self):
        return f"AxisButton: range: {self._min_range:0.3f} {self._max_range:0.3f}"


class HatButton(VirtualButton):
    """Virtual button based around a hat."""

    def __init__(self, directions: list):
        """Creates a new instance.

        :param directions hat directions used with this button
        """
        super().__init__()
        self._directions = directions

    def _do_process(self, event):
        """Implementation of the virtual button logic.

        :param event the input event that is used to decide on the state
        :return True if a state transition occurred, False otherwise
        """

        self.is_pressed = gremlin.util.hat_tuple_to_direction(event.value) in self._directions
        return True

    def __str__(self):
        return f"AxisButton: directions: {self._directions}"


def convert_condition(condition):
    """converts a base condition to an action condition"""
    import gremlin.input_item
    import gremlin.ui.joystick_device
    import gremlin.ui.keyboard_device
    import gremlin.ui.state_device

    # Already a runtime condition (e.g. VirtualButtonCondition created during
    # tree build) — converting again would fail the type checks below.
    if isinstance(condition, AbstractCondition):
        return condition

    if isinstance(condition, gremlin.ui.keyboard_device.BaseKeyboardCondition):
        return KeyboardCondition(
            condition.scan_code, condition.is_extended, condition.comparison, input_item=condition.input_item, target=condition.target
        )

    elif isinstance(condition, gremlin.ui.joystick_device.BaseJoystickCondition):
        return JoystickCondition(condition, target=condition.target)

    elif isinstance(condition, gremlin.input_item.BaseVJoyCondition):
        return VJoyCondition(condition, target=condition.target)

    elif isinstance(condition, gremlin.input_item.BaseInputActionCondition):
        return InputActionCondition(condition.comparison, target=condition.target)
    elif isinstance(condition, gremlin.ui.state_device.BaseStateCondition):
        return StateCondition(condition, target=condition.target)
    elif isinstance(condition, gremlin.input_item.BaseModeCondition):
        return gremlin.actions.ModeCondition(condition, target=condition.target)
    elif isinstance(condition, gremlin.input_item.BaseModuleCondition):
        return ModuleCondition(condition, target=condition.target)
    elif isinstance(condition, gremlin.input_item.BaseTelemetryCondition):
        return TelemetryCondition(condition, target=condition.target)

    assert False, f"Invalid base condition to convert: {type(condition).__name__}"
