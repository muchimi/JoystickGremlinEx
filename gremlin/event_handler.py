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

import collections
import functools
import inspect
import json
import logging
import threading
import time
import traceback
from collections.abc import Callable
from threading import Timer

from psygnal import Signal
from PySide6 import QtCore
from shiboken6 import Shiboken

import dinput
import gremlin.base_classes
import gremlin.config
import gremlin.keyboard
import gremlin.shared_state
import gremlin.singleton_decorator
import gremlin.threading
import gremlin.ui
import gremlin.util
from dinput import DeviceSummary
from gremlin import execution_guard
from gremlin.fastqueue import FastQueue
from gremlin.filter import EMAFilter
from gremlin.input_types import InputType
from gremlin.osc_triggers import OSC_TRIGGER_PULSE_MS
from gremlin.profiler import ignore_function
from gremlin.runtime_timers import RuntimeTimers
from gremlin.types import CallbackMode, DeviceType, EventSourceType

syslog = logging.getLogger("system")


class Event:
    """Represents a single event captured by the system.

    An event can originate from the keyboard or joystick which is
    indicated by the EventType value. The value of the event has to
    be interpreted based on the type of the event.

    Keyboard and JoystickButton events have a simple True / False
    value stored in is_pressed indicating whether or not the key has
    been pressed. For JoystickAxis the value indicates the axis value
    in the range [-1, 1] stored in the value field. JoystickHat events
    represent the hat position as a unit tuple (x, y) representing
    deflection in cartesian coordinates in the value field.

    The extended field is used for Keyboard events only to indicate
    whether or not the key's scan code is extended one.
    """

    # m76T128 - performance pass - use slots
    __slots__ = [
        "_curve_value",
        "_id",
        "_identifier",
        "action_id",
        "client_list",
        "data",
        "device_guid",
        "event_type",
        "extra_data",
        "force_remote",
        "is_axis",
        "is_custom",
        "is_pressed",
        "is_remote",
        "is_repeater",
        "is_virtual",
        "is_virtual_button",
        "mode",
        "override_input_type",
        "raw_value",
        "source",
        "timestamp",
        "value",
        "virtual_code",
    ]

    def __init__(
        self,
        event_type,
        identifier,
        device_guid,
        value=None,  # normal calibrated value that comes in
        virtual_code=0,
        is_pressed=False,
        raw_value=None,  # raw value that comes in from dinput
        curved_value=None,  # value if curved
        force_remote=False,
        action_id=None,
        data=None,
        is_axis=False,  # true if the input should be considered an axis (variable) input
        is_virtual=False,  # true if the input is a virtual input (vjoy),
        mode=None,  # mode to fire the event on - leave null for current mode,
        override_input_type=None,
        extra_data: dict | None = None,  # extra data to pass on (dict)
        is_remote: bool = False,  # true if remote
        client_list=None,  # list of remote clients if remote
        source: EventSourceType = EventSourceType.Any,  # source of the event
    ):
        """Creates a new Event object.

        :param event_type the type of the event, one of the EventType
                values
        :param identifier the identifier of the event source
        :param device_guid Device GUID identifying the device causing this event
        :param value the value of a joystick axis or hat
        :param is_pressed boolean flag indicating if a button or key
        :param raw_value the raw SDL value of the axis
        :param force_remote flag that indicates if the action should be executed on the remote only
        :param action_id the ID of the action to execute or that generated the event
                is pressed
        """
        self._id = gremlin.util.get_guid()  # unique ID for this event
        self.event_type = event_type
        self._identifier = identifier
        self.device_guid = device_guid
        self.is_pressed = is_pressed
        self.value = value
        self.raw_value = raw_value
        self._curve_value = curved_value
        self.force_remote = force_remote
        self.action_id = action_id  # the current action id to load
        self.data = data  # extra data passed along with the event
        self.is_axis = is_axis
        if __debug__ and event_type in (InputType.Keyboard, InputType.KeyboardLatched) and virtual_code == 0:
            if isinstance(identifier, gremlin.keyboard.Key):
                virtual_code = identifier.virtual_code
            elif hasattr(identifier, "key"):
                virtual_code = identifier.key.virtual_code
            # assert virtual_code > 0, "Virtual code must be greater than 0 for keyboard events"
        self.virtual_code = virtual_code  # vk if a keyboard event (the identifier will be the key_id (scancode, extended))
        self.is_virtual = is_virtual  # true if the item is a vjoy device input
        self.is_virtual_button = False  # true if a virtual button
        self.is_custom = False  # true if a custom event (should be processed)
        self.mode = mode  # mode to act on, should be null for default
        self.is_repeater = False  # True if the event is a repeater generated event
        self.override_input_type = override_input_type  # override input type - used as the input type for actions
        self.extra_data = extra_data
        self.timestamp = time.time()
        self.is_remote = is_remote
        self.client_list = client_list
        self.source = source  # source of the event (dinput, vjoy, midi, osc)

    @property
    def curve_value(self) -> float:
        """curve value is the modified event value passed to actions as filtered or curved"""
        return self._curve_value

    @curve_value.setter
    def curve_value(self, value: float):
        self._curve_value = value

    @property
    def id(self) -> str:
        """event ID"""
        return self._id

    def clone(self):
        """Returns a clone of the event.

        :return cloned copy of this event
        """
        import copy

        if not isinstance(self.identifier, int):
            self.identifier = gremlin.base_classes.PickleTarget(self.identifier)
        dup = copy.deepcopy(self)
        dup._id = gremlin.util.get_guid()  # unique ID for this event
        return dup

    def release_event(self):
        """gets a cloned event that is released"""
        new_event = self.clone()
        new_event.is_pressed = False
        return new_event

    def press_event(self):
        """gets a cloned event that is released"""
        new_event = self.clone()
        new_event.is_pressed = True
        return new_event

    @property
    def event_pressed(self):
        """gets the pressed value for a button or hat"""
        if self.event_type == InputType.JoystickHat:
            return self.value != (0, 0)
        return self.is_pressed

    def set_extra_data(self, key: str, value: any):
        if not self.extra_data:
            self.extra_data = {}
        self.extra_data[key] = value

    def __deepcopy__(self, memo):
        import copy
        from itertools import chain

        cls = self.__class__
        result = cls.__new__(cls)
        memo[id(self)] = result
        slots = chain.from_iterable(getattr(s, "__slots__", []) for s in self.__class__.__mro__)
        for var in slots:
            if var == "device_guid":
                setattr(result, var, getattr(self, var))
            elif var in ("data", "extra_data"):
                # shallow copy
                setattr(result, var, copy.copy(getattr(self, var)))
            else:
                # deep copy
                setattr(result, var, copy.deepcopy(getattr(self, var), memo))
        return result

    @property
    def device_id(self) -> str:
        """id as a string"""
        return str(self.device_guid)

    @property
    def identifier(self):
        if isinstance(self._identifier, gremlin.base_classes.PickleTarget):
            self._identifier = self._identifier.item
        return self._identifier

    @identifier.setter
    def identifier(self, value):
        self._identifier = value

    def getInputType(self):
        if self.override_input_type:
            return self.override_input_type
        if self.extra_data and "override_input_type" in self.extra_data:
            return self.extra_data["override_input_type"]
        return self.event_type

    @property
    def source_input_type(self):
        """Return the backend input type, when it differs from the mapping type."""
        return (self.extra_data or {}).get("source_input_type", self.event_type)

    def fake_button(self, is_pressed=True, clone=False):
        """converts the event to a fake button"""
        e = self.clone() if clone else self
        if e.event_type in (InputType.JoystickAxis, InputType.JoystickHat):
            # convert axis/hat events to fake button events
            e.event_type = InputType.JoystickButton
        e.identifier = 1
        e.is_axis = False  # range exit is a button type event
        e.is_pressed = is_pressed
        return e

    def invert(self):
        """flips pressed flag"""
        e = self.clone()
        e.is_pressed = not self.is_pressed
        return e

    def __eq__(self, other):
        return self.__hash__() == other.__hash__()

    def __ne__(self, other):
        return not (self == other)

    @property
    def callbackKey(self):
        """unique key to use to identify the specific callback"""
        device_guid = self.device_guid
        if not isinstance(device_guid, str):
            device_guid = gremlin.util.normalize_guid(device_guid)
        if self.event_type in (InputType.Keyboard, InputType.KeyboardLatched, InputType.Mouse):
            identifier = self.identifier
            input_type = InputType.KeyboardLatched
            if isinstance(identifier, gremlin.ui.keyboard_device.KeyboardInputItem):
                key = identifier.key
                data = (key.scan_code, key.is_extended)
                input_type = InputType.KeyboardLatched
            elif isinstance(identifier, gremlin.keyboard.Key):
                input_type = InputType.KeyboardLatched
                data = (identifier.scan_code, identifier.is_extended)
            elif isinstance(identifier, gremlin.types.MouseButton):
                identifier = gremlin.keyboard.key_from_mousebutton(identifier)
                data = (identifier.scan_code, identifier.is_extended)
            else:
                data = (identifier.scan_code, identifier.is_extended) if isinstance(identifier, gremlin.keyboard.Key) else identifier
            return (self.device_guid, input_type, data, 1 if data[1] else 0)
        else:
            return (device_guid, self.event_type, self.identifier, 0)

    def __hash__(self):
        """Computes the hash value of this event.
        new in m58: use the unique ID of this event to uniquely identify it

        :return integer hash value of this event
        """

        return hash(self._id)

    @property
    def hardwareKey(self):
        """unique key for the input"""
        return (self.device_guid, self.event_type, self.identifier)

    @staticmethod
    def from_key(key):
        """Creates an event object corresponding to the provided key.

        :param key the Key object from which to create the Event
        :return Event object corresponding to the provided key
        """
        if hasattr(key, "scan_code") and hasattr(key, "is_extended"):
            return Event(
                event_type=InputType.Keyboard,
                identifier=(key.scan_code, key.is_extended),
                virtual_code=key.virtual_code,
                device_guid=dinput.GUID_Keyboard,
            )

        raise ValueError(f"Unable to handle parameter - not a valid key: {key}")

    @staticmethod
    def from_vjoyEvent(ve: VjoyEvent):
        import gremlin.joystick_handling

        device_guid = gremlin.joystick_handling.vjoy_guid_from_id(ve.vjoy_id)
        input_type = ve.input_type
        is_pressed = False
        is_axis = False
        value = ve.value
        match input_type:
            case InputType.JoystickButton:
                is_pressed = value
            case InputType.JoystickAxis:
                is_axis = True
            case InputType.JoystickHat:
                is_pressed = value != (0, 0)

        return Event(
            event_type=ve.input_type,
            identifier=ve.input_id,
            device_guid=device_guid,
            is_pressed=is_pressed,
            is_axis=is_axis,
            value=value,
            curved_value=value,
            raw_value=value,
            extra_data={
                "loopback": True,
                "vjoy": ve.key,
            },  # store vjoy info for quick comparison
        )

    def __str__(self):
        import gremlin.joystick_handling
        import gremlin.keyboard

        if self.device_guid:
            device = gremlin.joystick_handling.getDevice(self.device_guid)
            device_stub = device.name if device else f" unknown {self.device_guid!s}"
        else:
            device_stub = "n/a"

        if self.event_type == InputType.Mouse:
            stub = f"Mouse - button {self.identifier} pressed: {self.is_pressed}"
        elif self.event_type in (InputType.Keyboard, InputType.KeyboardLatched):
            scan_code, is_extended = self.identifier
            key = gremlin.keyboard.Key(scan_code=scan_code, is_extended=is_extended)
            stub = f"Keyboard - scan code, extended :  [{key.name}]  vk: {key.virtual_code} (0x{key.virtual_code:X}) pressed: {self.is_pressed}"
        elif self.event_type == InputType.JoystickAxis or self.is_axis:
            stub = f"Axis : {self.identifier} raw value: {self.raw_value} value: {self.value}"
        elif self.event_type in (InputType.JoystickButton, InputType.StarCitizen):
            stub = f"Button : {self.identifier} pressed: {self.is_pressed} value: {self.value}"
        elif self.event_type == InputType.ModeControl:
            stub = f"Mode Control : {self.identifier} pressed: {self.is_pressed} value: {self.value} mode: {self.mode}"
        elif self.event_type == InputType.JoystickHat:
            stub = f"Hat : {self.identifier} pressed: {self.is_pressed} value: {self.value}"
        elif self.event_type == InputType.Midi:
            stub = f"Midi : {self.identifier} value: {self.value}"
        elif self.event_type == InputType.OpenSoundControl:
            stub = f"OSC : {self.identifier} value: {self.value}"
        elif self.event_type == InputType.State:
            stub = f"STATE : {self.identifier!s} value: {self.value}"
        else:
            stub = f"{self.event_type} : {self.identifier!s} value: {self.value}"

        return (
            f"Event: [{self._id}] device: [{device_stub}] event type: [{self.event_type.name} ({self.event_type})] - {stub}  callback key: [{self.callbackKey}]"
        )

    # serialize
    def __getstate__(self):
        state = {}
        state["id"] = self._id
        state["event_type"] = self.event_type
        state["identifier"] = self.identifier
        state["device_guid"] = self.device_guid
        state["value"] = self.value
        state["virtual_code"] = self.virtual_code
        state["curved_value"] = self.curve_value
        state["raw_value"] = self.raw_value
        state["mode"] = self.mode
        state["is_axis"] = self.is_axis
        state["is_virtual"] = self.is_virtual
        state["is_pressed"] = self.is_pressed
        state["action_id"] = self.action_id
        state["force_remote"] = self.force_remote
        return state

    # deserialize
    def __setstate__(self, state):
        self._id = state["id"]
        self.event_type = state["event_type"]
        self.identifier = state["identifier"]
        self.device_guid = state["device_guid"]
        self.value = state["value"]
        self.virtual_code = state["virtual_code"]
        self.curve_value = state["curved_value"]
        self.raw_value = state["raw_value"]
        self.mode = state["mode"]
        self.is_axis = state["is_axis"]
        self.is_virtual = state["is_virtual"]
        self.is_pressed = state["is_pressed"]
        self.action_id = state["action_id"]
        self.force_remote = state["force_remote"]


class DeviceChangeEvent:
    """sent when a new device is selected"""

    __slots__ = [
        "device_guid",
        "device_input_id",
        "device_input_type",
        "device_name",
        "input_type",
        "source",
        "vjoy_id",
        "vjoy_input_id",
    ]

    def __init__(self):
        self.device_guid = None
        self.device_name = None
        self.device_input_id = 0
        self.device_input_type = 0
        self.input_type = 0
        self.vjoy_id = 0
        self.vjoy_input_id = 0
        self.source = None  # object source responsible for the change, for example, the action


class StateChangeEvent:
    """sent when the state changes"""

    __slots__ = ["is_broadcast_enabled", "is_local", "is_remote"]

    def __init__(self, is_local=False, is_remote=False, is_broadcast_enabled=False):
        self.is_local = is_local
        self.is_remote = is_remote
        self.is_broadcast_enabled = is_broadcast_enabled


class VjoyEvent:
    __slots__ = ["input_id", "input_type", "value", "vjoy_id"]

    def __init__(self, vjoy_id, input_type: InputType, input_id: int, value):
        self.vjoy_id = vjoy_id
        self.input_type = input_type
        self.input_id = input_id
        self.value = value

    @property
    def key(self) -> tuple:
        """unique key for this event"""
        return (self.vjoy_id, self.input_type.value, self.input_id, self.value)

    @property
    def device_guid(self):
        return gremlin.joystick_handling.vjoy_guid_from_id(self.vjoy_id)

    def __str__(self):
        if self.input_type == InputType.JoystickAxis:
            value_stub = f"{self.value:0.3f}"
        else:
            value_stub = f"{self.value}"
        return f"VjoyEvent: vjoy [{self.vjoy_id}] type: [{self.input_type.name}] input: [{self.input_id}] value: [{value_stub}]"


def _axis_event_key(event) -> tuple | None:
    """Identity for coalescing pending axis samples. Buttons/hats stay queued in order."""
    if event is None or not getattr(event, "is_axis", False):
        return None
    return (str(getattr(event, "device_guid", "")), getattr(event, "identifier", None))


def _coalesce_axis_batch(event_list: list) -> list:
    """Keep the latest sample per axis, preserve first-seen order among other events."""
    if not event_list:
        return event_list
    latest = {}
    slots = []
    for event in event_list:
        key = _axis_event_key(event)
        if key is None:
            slots.append(("keep", event))
            continue
        if key not in latest:
            slots.append(("axis", key))
        latest[key] = event
    return [latest[item] if kind == "axis" else item for kind, item in slots]


@gremlin.singleton_decorator.SingletonDecorator
class EventListener(QtCore.QObject):
    """Listens for keyboard and joystick events and publishes them
    via QT's signal/slot interface.
    """

    ui_ready = Signal()  # tell the UI all is ready

    ui_initialized = Signal()  # signal to tell the UI to refresh
    device_initialized = Signal()  # emitted when joystick initialization is complete
    maestro_devices_changed = Signal()  # Maestro inventory changed independently of DirectInput

    # Signal emitted when joystick events are received
    joystick_event = Signal(Event)  # Signal(Event)

    # ui joystick event = event fired at edit time to edit UI based on the joystick event - use QT for this to the event is on the UI thread

    # custom joystick event - this is a code based joystick event that mapping items can listen to when inside other containers
    custom_joystick_event = Signal(Event)

    hardware_input_event = Signal(object, object, object)  # called for any input event (device_guid, input_type, input_id)

    vjoy_event = Signal(VjoyEvent)  # Signal(VjoyEvent)
    vjoy_output_event = Signal(VjoyEvent)  # sent on button output

    joystick_event_ui = QtCore.Signal(Event)  # ui thread joystick input event
    vjoy_output_event_ui = QtCore.Signal(VjoyEvent)  # ui thread vjoy output event

    # Signal emitted when keyboard events are received
    keyboard_event = Signal(Event)
    # Signal emitted when mouse events are received
    mouse_event = Signal(Event)
    # Signal emitted when virtual button events are received
    virtual_event = Signal(Event)

    # signal emmitted when a MIDI input is received
    midi_event = Signal(Event)

    # signal emitted when an OSC input is received
    osc_event = Signal(Event)

    # signal emitted when a Stream Deck plugin bridge input is received
    streamdeck_event = Signal(Event)

    # signal emitted when an overlay HUD button (or OCR rule-as-button) is pressed/released
    overlay_event = Signal(Event)

    # state event
    state_event = Signal(Event)

    state_name_change = Signal(str, str, object)  # fires when a state changes names (old_name, new_name, StateInputItem)
    state_category_add = Signal(object)  # fires when a state category is added (StateCategory)
    state_category_delete = Signal(object)  # fires when a state category is removed (StateCategory)
    state_category_name_change = Signal(object)  # fires when a state category name is changed (StateCategory)
    state_model_change = Signal(object)  # fires when the state model changes (StateInputItemModel)

    # Signal emitted when a joystick is attached or removed
    device_change_event = Signal()

    # Fires when either provider's virtual input selections change.
    virtual_as_input_changed = Signal()  # vJoy or Maestro profile input selections changed

    # fires when the number of gamepad devices changes
    gamepad_change_event = Signal()

    # Signal emitted when the icon needs to be refreshed
    icon_changed = Signal(DeviceChangeEvent)

    feature_changed = Signal(object)  # fires when a feature changes (Feature)

    # Signal emitted when a profile is changed (to refresh UI)
    profile_changed = Signal()

    # signal emitted when the selected hardware device changes
    profile_device_changed = Signal(DeviceChangeEvent)

    # signal emitted when the selected hardware device changes
    profile_device_mapping_changed = Signal(DeviceChangeEvent)
    profile_devices_remapped = Signal(object)  # saved source GUIDs or vJoy IDs mapped to replacement devices

    # signal emitted when the UI tabs are loaded and profiles are loaded - some widgets use this for post-UI initialization update that needs to occur after the UI data is completely loaded
    tabs_loaded = Signal()
    tab_filtered_changed = Signal(object, bool)  # fires when tab filtering changes
    input_filtered_change = Signal(object)  # fires when input filter for joystick devices is changed (device_guid)

    refresh_devices = Signal()  # used to refresh the device list going into GremlinEx
    plugin_viewers_changed = QtCore.Signal()  # refresh the input viewer after plugin registration or removal

    profile_reset = Signal()  # profile reset signal (when runtime for a profile needs to reset)
    profile_hook = Signal()  # hook functors - before profile start is emitted
    profile_unhook = Signal()  # unhook functors - when profiles stop

    profile_activating = Signal()  # profile is being activated
    profile_deactivated = Signal()  # profile is being deactivated

    profile_before_start = Signal()  # occurs before the profile start signal
    profile_start = Signal()  # profile start signal (when a profile starts)
    profile_started = Signal()  # profile started signal (after a profile starts and all process start functions are completed)
    profile_after_start = Signal()  # occurs after the profile started signal
    profile_stop = Signal()  # profile stop signal (when a profile stops)
    profile_stopping = Signal()  # profile is about to stop (before a profile stops)
    profile_stopped = Signal()  # profile stopped (after a profile stopped)

    profile_stop_toolbar = Signal()  # profile stop signal (when a profile stops because the toolbar is pressed)
    profile_unload = Signal()  # profile unload signal (when a profile is unloaded and a new profile loaded)
    profile_loading = Signal()  # fires when a profile is being loaded
    profile_loading_completed = Signal()  # fires when profile loading is completed (with or without errors)
    profile_loaded = Signal()  # fires after a profile was loaded (no errors)

    # profile unloaded - trigger when a profile is being unloaded
    profile_unloaded = Signal()

    request_profile_stop = Signal(str)  # request the profile to stop (message to display: str)
    request_profile_reload = Signal(str, bool)  # request a profile to load (str = profile file, bool = as new profile flag)
    request_reload = Signal()  # request a reload of the profile
    request_ui_refresh = Signal()  # request a UI refresh

    update_sidecar = Signal()  # signal to notify modules to update and save their sidecar files

    process_monitor_changed = Signal()  # process monitor options changed

    host_ip_changed = Signal(str)  # indicates the local machines' host IP changed

    config_changed = Signal()  # occurs on broadcast configuration change
    device_names_changed = Signal(str)  # vendor/product key
    config_option_changed = Signal()  # occurs on broadcast configuration change

    options_changed = Signal()  # occurs when the options dialog closes to have components check for any changes

    # occurs on broadcast mode change
    broadcast_changed = Signal(StateChangeEvent)

    # occurs on mode edit/update/delete of modes (edit time only)
    edit_mode_changed = Signal(str)  # param: the mode that was changed to
    edit_mode_ui_update = Signal(str)  # param: the mode to update the UI to (note: this only updates the UI visually to ensure inputs are in sync)

    mode_name_changed = Signal(str, str)  # runs when a mode name change occurs for the UI to update - param (old name, new name)
    mode_list_update = Signal()  # runs when mode lists changes
    profile_modes_changed = Signal()  # occurs when the hierarchy, or list of modes changed for a given profile (mode added, removed, changed or renamed)
    execution_context_changed = Signal()  # occurs when execution context changes
    runtime_mode_changed = Signal(
        str
    )  # runs when the runtime profile mode changes (runtime mode only, when a profile has been started) - param - the mode changed to
    update_mode_status_bar = Signal(str)  # request to update the mode status bar (mode)

    # functor enable flag changed
    action_created = Signal(object)  # runs when an action is created - object = the object that triggered the event

    # remove action
    action_delete = Signal(object, object, object)  # fires when an action is about to be deleted, passes the (input_item, container, action) as a parameters
    action_deleted = Signal(object)  # fires when an action is deleted, passes the action as a parameter
    action_crud = Signal(object, object)  # fires when an action is created, updated or deleted, passes the (action_set, action) as a parameter

    virtual_button_changed = Signal(object, object, object)  # runs when the action has modified its input mode (input_item, container, action) as parameters

    # called when vjoy button usage has changed in the profile so displays can update themselves
    button_usage_changed = Signal(DeviceType, int)  # (device_type : DeviceType, virtual_id : int) fires when a vjoy device button has changed
    vjoy_button_usage = Signal(int, int, bool)  # called when an action uses a vjoy button (vjoy_id, button_id, state)
    set_virtual_button_usage = Signal(
        dinput.DeviceSummary, int, bool, object
    )  # called when a button state should be set (device_guid, virtual_id : int, state : bool, key) - the key is the action key

    # selection event - tells the UI to show a different input
    select_input = Signal(
        object, object, object, bool, bool, bool, Callable
    )  # selects a particular input (device_guid, input_type, input_id,  force_update, force_switch, tab_changed)
    select_input_completed = Signal(object, object, object)  # indicates input selection is completed (device_guid, input_type, input_id)

    input_selected = Signal(object)  # widget item was selected, parameter = InputItemWidget
    input_item_selected = Signal(object, int)  # widget item was selected, parameter = InputItem, index of input item in the listview
    input_unselected = Signal(object)  # widget item was unselected selected, parameter = InputItemWidget
    input_deleted = Signal(object)  # called when an input item is deleted, parameter = InputItem
    all_inputs_deleted = Signal(object)  # called when all inputs are deleted, passes the device_id as the parameter of the impacted device

    tab_selected = Signal(
        str
    )  # tab selected, the device_guid (str) is passed as the parameter - this is triggered when a device tab is selected and made visible
    tab_unselected = Signal(
        str
    )  # tab unselected, the device_guid (str) is passed as the parameter - this is triggered when a device tab is selected and made visible

    # mapping changed - either container or action added -
    mapping_changed = Signal(object)  # fires when a container or action changes on an InputItem - passes the InputItem as the parameter
    profile_mappings_changed = Signal()  # a saved input, condition, or output binding was edited

    # suspend keyboard input
    suspend_keyboard_input = Signal(bool)  # arg = state, true = suspend, false = resume

    # called when a condition state changes - used to update the UI
    condition_redraw = Signal(object)  # fires when a condition is redrawing
    condition_state_changed = Signal(object)  # indicates the container state change  (container : AbstractContainer)
    condition_changed = Signal(object)  # indicates the container's conditions changed (container : AbstractContainer | AbstractAction)

    condition_added = Signal(object, str, object)  # fires when a condition is added - params (input_item, mode, condition)
    condition_removed = Signal(object, str, object)  # fires when a condition is removed - params (input_item, mode, condition)

    # container deleted
    container_delete = Signal(object, object)  # fires when a container is about to be deleted, passes the input item, container as parameters

    # update input curve icons
    update_input_icons = Signal()  # fires when the UI needs to refresh input calibration and curve icons
    update_action_icons = Signal()  # fires when the UI needs to update the action icons

    # occurs when input enabled state changes
    input_enabled_changed = Signal(object)  # param - InputItem
    input_used_changed = Signal(object, object, object, bool)  # when input usage is changed, fires this (device_guid, input_type, input_id, used : bool)

    # occurs when a macro step completes
    macro_step_completed = Signal(int)  # param - macro ID returned by the queue_macro function

    # request profile activate/deactivate
    request_activate = Signal(bool)  # param - flag - true to activate, false to deactivate

    # abort load
    abort = Signal()  # tells loops/thread at active time to stop - called when a profile needs to stop due to a start error

    # request OSC start/stop
    request_osc = Signal(bool)  # param - flag - true to start, false to stop
    osc_input_port_changed = Signal()  # occurs when OSC input port is changed
    osc_output_port_changed = Signal()  # occurs when OSC output port is changed
    osc_output_server_changed = Signal()  # occurs when OSC server output IP is changed
    osc_loopback = Signal(object)  # occurs when a loopback message is sent [osc_message]

    # request MIDI start/stop
    request_midi = Signal(bool)  # param - flag - true to start, false to stop

    # # signals the need to register an OSC input item
    # register_osc_input = Signal(object) # param input_item being registered

    # gremlin ex shutdown in progress
    shutdown = Signal()

    # toggle highlighting mode state
    toggle_highlight = Signal(object, object, object)  # param (axis,button)
    enable_highlight_changed = Signal(bool)  # fires when highlight enable is turned on param(enabled)

    button_state_change = Signal(Event)  # indicates a change in button state params: (event)
    axis_state_change = Signal(Event)  # indicates a change in axis state params: (event)

    update_input_state = Signal(object)  # request to update all axis and button input states in the UI for a given device: (device_guid)

    # heartbeat
    heartbeat = Signal()  # ticks every 30 seconds

    # autorepeat abort flag
    autorepeat_clear = Signal()  # fire this to abort any keyboard autorepeat actions

    # module status state notices
    module_state_change = Signal(str, object)  # send a module state update, (key, state)
    module_state_register = Signal(
        str, str, object, object
    )  # registers a module state (key, label, state, callback) - if callback is not None, sets up a button when clicked will execute the callback.  State = None, true/false, "on", "off", ""

    # notify when an input is selected (keep this a QT event for thread safety)
    input_selection_changed = Signal(object, object, object)  # (device_guid, input_type, input_id)

    # request to paste a condition
    paste_condition = Signal(object, object)  # (container, object_encoder)

    # request to copy a condition or activation condition
    copy_condition = Signal(object)  # (condition or activation condition)

    show_container_id_changed = Signal()  # fires when condition ID show on/off changed in configuration - this is to update affected widgets

    tts_change = Signal(bool)  # fires when TTS enable/disabled changes

    device_mapping_changed = Signal(str)  # fires when device mapping has changed (updates headers) - param = device_id as a string

    simconnect_show_options = Signal()  # fires when the simconnect options dialog should be displayed

    toolbar_changed = Signal()  # fires when the toolbar configuration has changed

    lock_inputs = Signal(object)  # fires when all inputs should be locked, object = device_guid of the device to lock
    unlock_inputs = Signal(object)  # fires when all inputs should be unlocked, object = device_guid of the device to unlock
    jump_to_mapped_input = Signal()  # fires when the input list should select the first mapped input

    collapse_all_containers = Signal()  # collapse all containers
    expand_all_containers = Signal()  # expand all containers
    curve_added = Signal(object)  # fires when a curve is added from an input item (InputItem)
    curve_deleted = Signal(object)  # fires when a curve is deleted from an input item (InputItem)
    curve_edit = Signal(int, object)  # fires when a curve is edited from an input item (model index, InputItem)
    curve_delete = Signal(int, object)  # fires when a curve is deleted from an input item (model index, InputItem)

    # occurs when calibration data changes
    calibration_added = Signal(object)  # fires when a calibration is added from an input item (InputItem)
    calibration_deleted = Signal(object)  # fires when a calibration is deleted from an input item (InputItem)
    calibration_changed = Signal(object)  # param - CalibrationData object (InputItem)
    calibration_options_changed = Signal(object)  # fires when calibration options are changed for the UI to update (InputItem)
    sync_input = Signal(object)  # request to sync the input (InputItem)

    remote_control_enable = Signal()  # request to enable remote control
    remote_control_disable = Signal()  # request to disable remote control
    remote_control_changed = Signal(bool)  # tell the UI the remote control is ON (bool), True = enabled

    request_vjoy_axis_change = Signal(object, int, float)  # request to change axis for VJOY (device, axis_id, value)

    process_manual_event = Signal(object, object, object)  # fires when a manual event should be processed (event, value, extra_data)

    reload_axis_state = Signal()  # sent when input items should re-register their axes with AxisState

    request_action_list_refresh = Signal()  # ask action drop downs to refresh their lists

    remote_control_client_change = Signal()  # emits when the list of network clients changes via network activity (clients reporting in)
    remote_config_client_change = Signal()  # emits when list of configured clients changes
    remote_control_state_change = Signal()  # called when the remote control server status changes
    remote_control_identify = Signal()  # emits when a client needs to get a current list of clients on the network (this will update all clients)
    remote_control_socket_timeout = Signal()  # emits when the socket times out
    remote_control_socket_error = Signal()  # emits when the socket has an error

    control_event = Signal("gremlin.types.ControlAction")  # fires a control action -

    find_next = Signal()  # find next event

    state_added = Signal(object)  # emitted when a new state is added, passes the new state added

    def postInit(self):
        """Post-initialization hook for the event handler"""
        import gremlin.threading
        import gremlin.windows_event_hook

        config = gremlin.config.Configuration()
        self._mouse_hook_stack = 0
        self.mouse_hook = None
        self.enable_mouse_hook = not config.startup_mouse_hook_disabled
        self.enableMouse()

        self.keyboard_hook = gremlin.windows_event_hook.KeyboardHook()
        self.keyboard_hook.register(self._keyboard_handler)
        self._keyboard_thread_event = threading.Event()

        # Calibration function for each axis of all devices
        self._calibrations = {}

        # Joystick device change update timeout timer
        self._device_update_timer = None
        self._device_change_suppressed = 0  # suppression counter for device change events
        self._device_change_pending = False  # true if a device change occured while suppressed
        self._device_change_state_lock = threading.Lock()
        self._device_change_generation = 0

        self._running = True
        self._run_thread = None
        self._keep_alive_thread = None
        self._event_thread = None

        self._process_device_change_lock = threading.Lock()

        # keyboard input handling buffer
        self._keyboard_state = {}
        self._keyboard_queue = None
        self._key_listener_started = False  # true if the key listener is started
        self.gremlin_active = False
        self._keyboard_thread = None
        self.keyboard_hook.start()

        self.device_change_event.connect(self._device_changed_cb)
        self.refresh_devices.connect(self._device_changed_cb)

        # calibration data access
        self._calibrationManager = None
        self._profile_started = False

        self.profile_start.connect(self._handle_profile_start)
        self.profile_stopping.connect(self._handle_profile_stopping)

        self.profile_after_start.connect(self._handle_profile_started)
        self.config_option_changed.connect(self._handle_options_changed)

        self._run_event = threading.Event()  # thread abort flag for run thread
        self._keep_alive_event = threading.Event()  # thread abort flag for keep alive thread
        self._event_event = threading.Event()  # thread abort flag for event runner thread

        self._vjoy_callbacks = []
        self._debounce_map = {}
        self._dill_ema_settings = None
        self._python_axis_filters = {}
        self._button_debounce_seconds = 0.01
        # One deadline per axis, serviced by one worker instead of one Timer
        # thread per DirectInput sample. The worker sleeps when no axis is pending.
        self._axis_settle_timers = {}
        self._axis_settle_lock = threading.RLock()
        self._axis_settle_condition = threading.Condition(self._axis_settle_lock)
        self._axis_settle_worker = None
        self._axis_settle_stopping = False
        self._axis_settle_next_deadline = None
        self._axis_settle_generation = 0

        self._hat_state = {}  # list of map positions (device_id, input_id), position_tuple, if blank - not set

        self.js = JoystickState()

        self.shutdown.connect(self._shutdown_handler)

        # TEST / POSSIBLE FUTURE WORK internal vjoy event handling for vjoy loopback cases
        self._vjoy_events = {}  # map of processed events
        # self._vjoy_events_times = {} # map of processed events times
        self._vjoy_events_delay = 0.250  # quarter second delay for event loopback checking
        self._vjoy_events_use_time = False  # config.vjoy_loopback_use_time
        self.vjoy_event.connect(self._handle_vjoy_event)  # hook internal vjoy events generated whenever something is output to vjoy

        self._ui_joystick_event_callbacks = []  # callbacks for joystick event runner
        self._mode_lookup_cache = {}
        self._mode_lookup_cache_lock = threading.RLock()

        # setup the event queue for joystick events
        self._event_queue: FastQueue[Event] = FastQueue[Event](name="event listener queue")  # queue.Queue() # holds the queue of events waiting to be processed
        self._valid_device_map = gremlin.joystick_handling.getValidJoystickDevicesMap()

        self.joystick_event_ui.connect(self._fireUIJoystickEventCallbacks_ui, QtCore.Qt.ConnectionType.QueuedConnection)  # no wait signal for speed

        from gremlin.input_mutes import apply_input_mutes

        self.profile_loaded.connect(apply_input_mutes)
        self.profile_unloaded.connect(apply_input_mutes)
        self.profile_start.connect(apply_input_mutes)
        self.profile_unload.connect(self.reset)  # reset data on profile unload before a new profile is loaded

        self._handle_options_changed()  # load verbose modes

        self.startRunThread()
        self.startKeepAlive()
        self.startEventThread()

    def pushDeviceChangeSuppression(self):
        """Defer native changes, including an update already waiting on its timer."""
        with self._device_change_state_lock:
            self._device_change_suppressed += 1
            self._device_change_generation += 1
            if self._device_update_timer is not None:
                self._device_update_timer.cancel()
                self._device_update_timer = None
                self._device_change_pending = True

    def popDeviceChangeSuppression(self, force=False):
        """Resume with one debounced inventory rebuild after the outer request."""
        with self._device_change_state_lock:
            if force:
                self._device_change_suppressed = 0
            elif self._device_change_suppressed > 0:
                self._device_change_suppressed -= 1
            if self._device_change_suppressed == 0 and self._device_change_pending:
                self._queue_device_change_locked()

    def deferDeviceChanges(self):
        """Mark an explicit refresh pending when a device request is in progress."""
        with self._device_change_state_lock:
            if self._device_change_suppressed:
                self._device_change_pending = True
                return True
        return False

    def _queue_device_change_locked(self):
        """Schedule while holding only the change-state lock, never the registry."""
        self._device_change_pending = True
        if self._device_change_suppressed:
            return
        if self._device_update_timer is not None:
            self._device_update_timer.cancel()
        self._device_change_generation += 1
        generation = self._device_change_generation
        self._device_update_timer = Timer(0.5, self._run_device_list_update, args=(generation,))
        self._device_update_timer.daemon = True
        self._device_update_timer.start()

    def addUIJoystickEventCallback(self, callback):
        """adds a callback to update UI when a joystick event arrives"""
        if callback not in self._ui_joystick_event_callbacks:
            self._ui_joystick_event_callbacks.append(callback)

    def removeUIJoystickEventCallback(self, callback):
        """removes a callback to update UI when a joystick event arrives"""
        if callback in self._ui_joystick_event_callbacks:
            self._ui_joystick_event_callbacks.remove(callback)

    def registerVjoyCallback(self, callback):
        if callback not in self._vjoy_callbacks:
            self._vjoy_callbacks.append(callback)

    def unregisterVjoyCallback(self, callback):
        if callback in self._vjoy_callbacks:
            self._vjoy_callbacks.remove(callback)

    def vjoy_callback(self, event: VjoyEvent):
        for callback in self._vjoy_callbacks:
            callback(event)

    def queueJoystickEvent(self, event):
        """queues a single joystick event"""
        if event.device_guid in self._valid_device_map:
            if self._verbose_queue:
                syslog.info(f"EVENTLISTEN: QUEUE event {event.id}")
            self._enqueue_joystick_event(event)

    def queueJoystickEventList(self, event_list):
        """queues a list of joystick events"""
        for event in event_list:
            self._enqueue_joystick_event(event)

    def _enqueue_joystick_event(self, event):
        """Keep one pending sample per axis so mapping is not a delayed replay."""
        if getattr(event, "is_axis", False):
            self._event_queue.put_coalesce(event, _axis_event_key)
        elif event.event_type == InputType.JoystickHat:
            # Mirror both position edges, including center. The original hat
            # still drives its mappings and indicator, but only one row navigates.
            button_id = gremlin.util.hat_button_id(event.identifier, event.value)
            if event.source_input_type == InputType.Loopback:
                device = gremlin.joystick_handling.getDevice(event.device_guid)
                if not device or device.hat_button_position(button_id) is None:
                    self._event_queue.put(event)
                    return
            metadata = event.extra_data or {}
            event.extra_data = {**metadata, "hat_position_button": button_id}
            button = Event(
                InputType.JoystickButton, button_id, event.device_guid,
                value=event.is_pressed, raw_value=event.is_pressed, is_pressed=event.is_pressed,
                is_virtual=event.is_virtual, source=event.source,
                extra_data={**metadata, "position_of_hat": event.identifier},
            )
            self._event_queue.put(event)
            self._event_queue.put(button)
        else:
            self._event_queue.put(event)

    # def _event_runner_v0(self) -> None:
    #     """Process inbound joystick event thread worker"""

    #     event_queue = self._event_queue

    #     joystick_event_emit = self.joystick_event.emit
    #     joystick_event_ui_emit = self.joystick_event_ui.emit
    #     axis_state_change_emit = self.axis_state_change.emit
    #     button_state_change_emit = self.button_state_change.emit

    #     while not self._event_event.is_set():
    #         try:
    #             event_list = event_queue.get(timeout=0.01)
    #             if not isinstance(event_list, list):
    #                 event_list = [event_list]
    #         except FastQueue.Empty:
    #             continue
    #         except Exception:
    #             continue

    #         if not event_list:
    #             continue

    #         event_list = _coalesce_axis_batch(event_list)
    #         for event in event_list:
    #             joystick_event_emit(event)
    #             joystick_event_ui_emit(event)

    #             if not gremlin.shared_state.is_running:
    #                 if event.is_axis:
    #                     axis_state_change_emit(event)
    #                 else:
    #                     button_state_change_emit(event)

    def _event_runner(self) -> None:
        """Process inbound joystick event thread worker (lower CPU usage)."""
        event_queue = self._event_queue
        is_set = self._event_event.is_set

        joystick_event_emit = self.joystick_event.emit
        joystick_event_ui_emit = self.joystick_event_ui.emit
        axis_state_change_emit = self.axis_state_change.emit
        button_state_change_emit = self.button_state_change.emit

        while not is_set():
            try:
                # 1. Block indefinitely with zero CPU until data arrives or stop event fires
                item = event_queue.get(block=True, timeout=0.1)
            except FastQueue.Empty:
                continue
            except Exception:
                continue

            # Fast single item or list normalization
            event_list = item if isinstance(item, list) else [item]

            # 2. Drain any additional queued items immediately without waiting
            while True:
                try:
                    next_item = event_queue.get_nowait()
                    if isinstance(next_item, list):
                        event_list.extend(next_item)
                    else:
                        event_list.append(next_item)
                except FastQueue.Empty:
                    break

            if not event_list:
                continue

            # 3. Coalesce high-frequency axis motion into single updates
            # coalesced_list = _coalesce_axis_batch(event_list)
            coalesced_list = event_list  # EMA filter will handle smoothing of axis events

            # Localize state access outside the inner loop
            is_running = gremlin.shared_state.is_running

            for event in coalesced_list:
                joystick_event_emit(event)
                joystick_event_ui_emit(event)

                if not is_running:
                    if event.is_axis:
                        axis_state_change_emit(event)
                    else:
                        button_state_change_emit(event)

    def _fireUIJoystickEventCallbacks(self, event):
        # run the UI callbacks on the UI thread
        if self._ui_joystick_event_callbacks:
            gremlin.util.InvokeUiMethod(self._fireUIJoystickEventCallbacks_ui, event)

    def _fireUIJoystickEventCallbacks_ui(self, event):
        """runs the UI update oriented joystick event callbacks on the UI thread to avoid constant switching"""
        for callback in self._ui_joystick_event_callbacks:
            callback(event)

    def reset(self):
        self._cancel_axis_settle_timers()
        if dinput.DILL.initialized:
            dinput.DILL.reset_axis_ema()
        self._vjoy_events.clear()
        self._vjoy_callbacks.clear()
        self._mode_lookup_cache.clear()

        # clear the event queue
        self._event_queue.clear()

    def _cancel_axis_settle_timers(self):
        """Invalidate pending checks without creating or destroying worker threads."""
        with self._axis_settle_condition:
            self._axis_settle_generation += 1
            self._axis_settle_timers.clear()
            self._axis_settle_condition.notify()

    def _stop_axis_settle_worker(self):
        with self._axis_settle_condition:
            self._axis_settle_stopping = True
            self._axis_settle_generation += 1
            self._axis_settle_timers.clear()
            self._axis_settle_condition.notify_all()
            worker = self._axis_settle_worker
        if worker is not None and worker is not threading.current_thread():
            worker.join()

    def _schedule_axis_settle_check(self, key, data: EMAFilter, device_guid, input_id, is_virtual: bool):
        """Move this axis's deadline; continuous movement creates no timer threads."""
        settle_delay = data.settle_interval_ns / 1_000_000_000.0
        deadline = time.perf_counter() + settle_delay
        with self._axis_settle_condition:
            if not self._running or self._axis_settle_stopping:
                return
            self._axis_settle_timers[key] = (deadline, data, device_guid, input_id, is_virtual)
            if self._axis_settle_worker is None:
                worker = threading.Thread(target=self._axis_settle_loop, name="axis settle", daemon=True)
                self._axis_settle_worker = worker
                try:
                    worker.start()
                except Exception:
                    self._axis_settle_worker = None
                    self._axis_settle_timers.pop(key, None)
                    raise
            # Extending an existing deadline need not wake the worker. It will
            # recheck at its previous deadline; only earlier work needs a wakeup.
            if self._axis_settle_next_deadline is None or deadline < self._axis_settle_next_deadline:
                self._axis_settle_condition.notify()

    def _axis_settle_loop(self):
        while True:
            with self._axis_settle_condition:
                while not self._axis_settle_stopping:
                    if not self._axis_settle_timers:
                        self._axis_settle_next_deadline = None
                        self._axis_settle_condition.wait()
                        continue
                    key = min(self._axis_settle_timers, key=lambda key: self._axis_settle_timers[key][0])
                    pending = self._axis_settle_timers[key]
                    self._axis_settle_next_deadline = pending[0]
                    remaining = pending[0] - time.perf_counter()
                    if remaining > 0:
                        self._axis_settle_condition.wait(remaining)
                        continue
                    self._axis_settle_timers.pop(key)
                    generation = self._axis_settle_generation
                    break
                else:
                    self._axis_settle_next_deadline = None
                    return
            try:
                # Do not hold the scheduler lock while emitting Qt/UI signals.
                self._axis_settle_timer_cb(key, *pending[1:], generation=generation)
            except Exception:
                syslog.exception("Error processing axis settling check")

    def _axis_settle_timer_cb(self, key, data: EMAFilter, device_guid, input_id, is_virtual: bool, generation=None):
        with self._axis_settle_condition:
            if not self._running or self._python_axis_filters.get(key) is not data:
                return
            # Reset or a newer input may have arrived after the worker took
            # this entry. Never let that stale check consume the new deadline.
            if generation is not None and (generation != self._axis_settle_generation or key in self._axis_settle_timers):
                return
            try:
                settled_raw = data.check_settling()
            except Exception:
                return
        if settled_raw is not None and not dinput.DILL.is_input_muted(device_guid, 1, input_id):
            self._queue_settled_axis_event(device_guid, input_id, settled_raw, is_virtual)

    def _queue_settled_axis_event(self, device_guid, input_id: int, raw_axis_value: float, is_virtual: bool):
        """Queues a synthesized final axis sample when an axis has settled."""
        if is_virtual and self.js.inputIgnored(device_guid):
            return
        raw_value = gremlin.util.scale_to_range(raw_axis_value, source_min=-32768, source_max=32767, target_min=-1.0, target_max=1.0)
        value = raw_value
        extra_data = {"settled": True}
        device = self._valid_device_map.get(device_guid)
        if device is not None and device.device_type == DeviceType.SpaceMouse:
            extra_data["source_input_type"] = InputType.SpaceMouse

        if self._has_calibration(device_guid, input_id):
            value = self._apply_calibration_ex(device_guid, input_id, raw_axis_value)
            extra_data["calibrated"] = True
            extra_data["calibrated_value"] = value

        curved_value, has_curve = self._apply_curve_ex(device_guid, input_id, value)
        if has_curve:
            extra_data["curved"] = True

        event = Event(
            event_type=InputType.JoystickAxis,
            device_guid=device_guid,
            identifier=input_id,
            value=value,
            curved_value=curved_value,
            raw_value=raw_value,
            is_axis=True,
            is_virtual=is_virtual,
            extra_data=extra_data,
        )

        self.queueJoystickEvent(event)
        if not gremlin.shared_state.is_running:
            self.axis_state_change.emit(event)

    def disconnect(self, signal: Signal | QtCore.Signal, slot: Callable):
        """attempts to disconnect a slot from a signal safely"""
        try:
            if isinstance(signal, Signal) and slot in signal or isinstance(signal, QtCore.Signal):
                signal.disconnect(slot)
        except Exception:
            pass

    def startKeepAlive(self):
        """Starts the keep alive thread if it is not already running"""
        if self._keep_alive_thread is None:
            self._keep_alive_event.clear()
            self._keep_alive_thread = threading.Thread(target=self._keep_alive, daemon=False)
            self._keep_alive_thread.name = "EVENT heartbeat"
            self._keep_alive_thread.start()

    def stopKeepAlive(self):
        """Stops the keep alive thread if is running"""
        if self._keep_alive_thread is not None:
            self._keep_alive_event.set()
            gremlin.util.safeJoin(self._keep_alive_thread)
            self._keep_alive_thread = None

    def startRunThread(self):
        """Starts the run thread if it is not already running"""
        if self._run_thread is None:
            self._run_event.clear()
            self._run_thread = threading.Thread(target=self._run, daemon=False)
            self._run_thread.name = "EVENT run"
            self._run_thread.start()

    def stopRunThread(self):
        """Stops the run thread if it is running"""
        if self._run_thread is not None:
            self._run_event.set()
            gremlin.util.safeJoin(self._run_thread)
            self._run_thread = None

    def startEventThread(self):
        """Starts the event thread if it is not already running"""
        if self._event_thread is None:
            self._event_event.clear()
            self._event_thread = threading.Thread(target=self._event_runner, daemon=False)
            self._event_thread.name = "EVENT listener"
            self._event_thread.start()

    def stopEventThread(self):
        """Stops the event thread if it is running"""
        if self._event_thread is not None:
            self._event_event.set()
            gremlin.util.safeJoin(self._event_thread)
            self._event_thread = None

    @QtCore.Slot()
    def _shutdown_handler(self):
        """terminate threads"""
        import gremlin.windows_event_hook

        # config = gremlin.config.Configuration()

        # verbose = config.verbose_mode_inputs

        self.stopKeepAlive()
        self.stopRunThread()
        self.stopEventThread()
        self._stop_axis_settle_worker()

        # mark all events processed
        self._event_queue.clear()

        # shutdown keyboard hook if enabled
        kh = gremlin.windows_event_hook.KeyboardHook()
        kh.shutdown()

        # shutdown mouse hook if enabled
        mh = gremlin.windows_event_hook.MouseHook()
        mh.shutdown()

        # terminate vjoy
        from vjoy.vjoy_interface import VJoyInterface

        VJoyInterface.shutdown()

        # manual atexit
        # atexit._run_exitfuncs()

    @property
    def calibrationManager(self):
        from gremlin.ui.axis_calibration import CalibrationManager

        if not self._calibrationManager:
            self._calibrationManager = CalibrationManager()

        return self._calibrationManager

    def _fire_event_list(self, event_list):
        """fires a series of events"""
        self.queueJoystickEventList(event_list)

    def _load_hat_states(self):
        """loads current hats"""
        import gremlin.joystick_handling
        from gremlin.util import dill_hat_lookup

        self._hat_state = {}

        device_list = [dev for dev in gremlin.joystick_handling.joystick_devices() if dev.hat_count > 0]
        event_list = []
        for device in device_list:
            for input_id in range(1, device.hat_count + 1):
                if dinput.DILL.is_input_muted(device.device_guid, 3, input_id):
                    continue
                key = (device.device_id, input_id)
                value = gremlin.joystick_handling.get_hat(device.device_guid, input_id)
                if value in dill_hat_lookup:
                    value = dill_hat_lookup[value]
                else:
                    # invalid value received for the hat position
                    syslog.warning(
                        f"HAT STATE: received an invalid hat value: device: {device.name} id [{device.device_id}] - got hat position: [{value}] for hat [{input_id}] - forcing (0,0)"
                    )
                    value = (0, 0)

                self._hat_state[key] = value

                event = Event(
                    event_type=InputType.JoystickHat,
                    device_guid=device.device_guid,
                    identifier=input_id,
                    is_pressed=True,
                    is_virtual=device.is_virtual,
                    value=value,
                    raw_value=value,
                    extra_data={"initial_hat_state": True},
                )
                event_list.append(event)

        if event_list:
            self.queueJoystickEventList(event_list)

    def _configure_dill_ema(self, config):
        if not dinput.DILL.initialized or not dinput.DILL.supports_axis_ema:
            return
        settings = (config.use_dill_ema, config.axis_spam_delay * 1000, config.axis_spam_delta)
        if settings == self._dill_ema_settings:
            return
        enabled, delay, delta = settings
        try:
            if enabled:
                dinput.DILL.set_axis_ema_parameters(output_delay_ms=delay, output_delta=delta)
            dinput.DILL.set_axis_ema_enabled(enabled)
        except dinput.DILLError:
            syslog.exception("DILL: could not configure native EMA, using Python filtering")
            dinput.DILL.set_axis_ema_enabled(False)
            self._dill_ema_settings = None
            return
        self._dill_ema_settings = settings

    def _handle_options_changed(self):
        """options were changed"""
        import gremlin.config

        config = gremlin.config.Configuration()
        self._configure_dill_ema(config)
        self._verbose_dinput = config.verbose_mode_dinput
        self._verbose_perf = config.verbose_mode_perf
        self._verbose_dinput_extra = self._verbose_dinput and config.verbose_mode_extra
        self._verbose_vjoy = config.verbose_mode_vjoy
        self._verbose_vjoy_extra = self._verbose_vjoy and config.verbose_mode_extra
        self._verbose_queue = self._verbose_dinput
        self._verbose_inputs = config.verbose_mode_inputs
        self._verbose_extra = config.verbose_mode_extra

        self._vjoy_events_delay = config.vjoy_loopback_delay / 1000  # quarter second delay for event loopback checking
        self._vjoy_events_use_time = config.vjoy_loopback_use_time

        import gremlin.windows_event_hook

        hook = gremlin.windows_event_hook.KeyboardHook()
        hook.updateVerbose()

    def _handle_profile_start(self):
        """occurs on profile start EVENT LISTENER"""
        import gremlin.windows_event_hook

        self._profile_started = False
        self._handle_options_changed()

        # loopback configuration for vjoy events
        self._vjoy_events.clear()  # map of processed events
        # self._vjoy_events_times.clear()# map of processed events times

        # update valid device map on profile start
        self._valid_device_map = gremlin.joystick_handling.getValidJoystickDevicesMap()

        # enable mouse hooks
        self.enableMouse(True)

        # reset keyboard suppression
        gremlin.windows_event_hook.MouseHook().popSuppress(True)
        gremlin.windows_event_hook.KeyboardHook().popSuppress(True)

    def _handle_profile_stopping(self):
        """called when profile is stopping"""
        import gremlin.windows_event_hook

        # clear the current event queue
        syslog.info(f"EXEC: clear event queue: size: {len(self._event_queue)}")
        self._event_queue.clear()
        self._cancel_axis_settle_timers()

        self._profile_started = False
        device_guid = gremlin.shared_state.mode_tab_guid
        master_mode = gremlin.shared_state.master_mode
        extra_data = {"mode": master_mode}  # override execution mode

        event_stop_pressed = Event(
            InputType.ModeControl,
            identifier=gremlin.ui.mode_device.ModeInputModeType.ModeProfileStop,
            mode=gremlin.shared_state.master_mode,  # runs on master mode
            device_guid=device_guid,
            is_pressed=True,
            extra_data=extra_data,
            override_input_type=InputType.JoystickButton,
        )

        event_stop_released = Event(
            InputType.ModeControl,
            identifier=gremlin.ui.mode_device.ModeInputModeType.ModeProfileStop,
            mode=gremlin.shared_state.master_mode,  # runs on master mode
            device_guid=device_guid,
            is_pressed=False,
            extra_data=extra_data,
            override_input_type=InputType.JoystickButton,
        )

        eh = EventHandler()
        m2_list, f2_list = eh.execute_event(event_stop_pressed)
        # Complete the explicit Profile Stop mapping before retiring its execution graph.
        eh._execute_callbacks(event_stop_released, m2_list, f2_list)

        if not self.enable_mouse_hook:
            self.disableMouse()

        # reset keyboard suppression
        gremlin.windows_event_hook.MouseHook().popSuppress(True)
        gremlin.windows_event_hook.KeyboardHook().popSuppress(True)

    def _handle_profile_started(self):
        """occurs on profile start - sets profile defaults and executes start mappings"""
        device_guid = gremlin.shared_state.mode_tab_guid
        mode_enter = gremlin.ui.mode_device.ModeInputModeType.ModeEnter
        delay = 0.250  # delay in seconds between press/release events for mode control change
        _new_mode = gremlin.shared_state.runtime_mode
        master_mode = gremlin.shared_state.master_mode
        extra_data = {"mode": master_mode, "target_mode": _new_mode}  # override execution mode

        # profile start event
        event_start_pressed = Event(
            InputType.ModeControl,
            identifier=gremlin.ui.mode_device.ModeInputModeType.ModeProfileStart,
            mode=gremlin.shared_state.master_mode,  # runs on master mode
            device_guid=device_guid,
            is_pressed=True,
            extra_data=extra_data,
            override_input_type=InputType.JoystickButton,
        )

        event_start_released = Event(
            InputType.ModeControl,
            identifier=gremlin.ui.mode_device.ModeInputModeType.ModeProfileStart,
            mode=gremlin.shared_state.master_mode,  # runs on master mode
            device_guid=device_guid,
            is_pressed=False,
            extra_data=extra_data,
            override_input_type=InputType.JoystickButton,
        )

        # mode enter events
        event_enter_pressed = Event(
            InputType.ModeControl,
            identifier=mode_enter,
            device_guid=device_guid,
            is_pressed=True,
            extra_data=extra_data,
            override_input_type=InputType.JoystickButton,
        )
        event_enter_released = Event(
            InputType.ModeControl,
            identifier=mode_enter,
            device_guid=device_guid,
            is_pressed=False,
            extra_data=extra_data,
            override_input_type=InputType.JoystickButton,
        )

        # read the starting hat states
        self._load_hat_states()

        self._profile_started = True

        # executes profile start events - fire mode change for mode enter (press + release)
        eh = EventHandler()

        m2_list, f2_list = eh.execute_event(event_start_pressed)
        eh._mode_timers.schedule(delay, lambda: eh._execute_callbacks(event_start_released, m2_list, f2_list))

        m2_list, f2_list = eh.execute_event(event_enter_pressed)
        eh._mode_timers.schedule(delay, lambda: eh._execute_callbacks(event_enter_released, m2_list, f2_list))

    def _device_changed_cb(self):
        self._valid_device_map = gremlin.joystick_handling.getValidJoystickDevicesMap()
        self._init_joysticks()

    def mouseEnabled(self):
        """returns mouse hook status"""
        return self.mouse_hook is not None

    def enableMouse(self, force=False):
        """pushes the mouse hook stack - mouse hook is enabled the first time this is called (if options for that allow it)"""
        import gremlin.config

        # A startup disable also applies to forced requests from profile activation.
        if gremlin.config.Configuration().startup_mouse_hook_disabled:
            return
        if self.enable_mouse_hook or force:
            if not self._mouse_hook_stack:
                import gremlin.windows_event_hook

                syslog.info("MOUSE HOOK: enabled")
                if self.mouse_hook is None:
                    self.mouse_hook = gremlin.windows_event_hook.MouseHook()
                    self.mouse_hook.register(self._mouse_handler)
                    self.mouse_hook.start()
            self._mouse_hook_stack += 1
        else:
            syslog.warning("MOUSE HOOK: disabled")

    def disableMouse(self, reset=False):
        """pops the mouse hook stack"""
        if reset:
            # force a stack reset
            self._mouse_hook_stack = 0
        else:
            if self._mouse_hook_stack > 1:
                self._mouse_hook_stack -= 1
                return
        if self._mouse_hook_stack == 0 and self.mouse_hook is not None:
            self.mouse_hook.shutdown()
            self.mouse_hook.unregister(self._mouse_handler)
            self.mouse_hook = None

    def push_joystick(self):
        gremlin.shared_state.push_joystick()

    def pop_joystick(self, reset=False):
        gremlin.shared_state.pop_joystick(reset)

    def push_input_selection(self):
        gremlin.shared_state.push_input_selection()

    def pop_input_selection(self, reset=False):
        gremlin.shared_state.pop_input_selection(reset)

    @property
    def joystick_input_suspended(self) -> bool:
        """true if joystick input suspended"""
        return gremlin.shared_state.is_joystick_input_suspended

    @property
    def input_selection_suspended(self) -> bool:
        """true if input selection is suspended"""
        return gremlin.shared_state.is_input_selection_suspended

    def _process_queue(self, items: list):
        """processes an item the keyboard buffer queue"""
        for item, is_pressed in items:
            if not self._keyboard_thread_running:
                break
            # verbose = gremlin.config.Configuration().verbose_mode_detailed
            # verbose = True

            is_error = False
            # if verbose:
            #     syslog.info(f"process_queue: found item: {item} is pressed: {is_pressed}")

            if isinstance(item, int):
                virtual_code = item
                key = gremlin.keyboard.KeyMap.find_virtual(virtual_code)
                self._keyboard_buffer[virtual_code] = is_pressed
                key_id = key.index_tuple()
            else:
                key_id = item
                scan_code, is_extended = item
                key = gremlin.keyboard.KeyMap.find(scan_code, is_extended)

                if key is None:
                    syslog.error(f"DEQUEUE KEY: don't know how to handle scancode: {scan_code:x} extended: {is_extended}")
                    is_error = True
                else:
                    virtual_code = key.virtual_code
                    self._keyboard_buffer[key_id] = is_pressed

            if not is_error:
                event = Event(
                    event_type=InputType.Keyboard,
                    device_guid=dinput.GUID_Keyboard,
                    identifier=key_id,
                    virtual_code=virtual_code,
                    is_pressed=is_pressed,
                    data=self._keyboard_buffer.copy(),  # snapshot - the event is handled asynchronously
                )
                # if verbose:
                #     syslog.info(
                #         f"DEQUEUE KEY {gremlin.keyboard.KeyMap.keyid_tostring(key_id)} id: {key_id} vk: {virtual_code} (0x{virtual_code:X}) name: {key.name} pressed: {is_pressed} event: {str(event)}"
                #     )

                # if verbose and is_pressed:
                #     syslog.info(f"fire keyboard event on key press - key.name: [{key.name}]")
                self.keyboard_event.emit(event)
            # else:
            #     if verbose:
            #         syslog.info(f"DEQUEUE KEY: error processing item: {item}")

            # process the events
            # time.sleep(0)  # yield to other threads

    def _keyboard_runner(self, abort_event: threading.Event):
        """runs as a thread to process inbound keyboard events using a queue"""

        syslog.info("KBD: processing start")
        self._keyboard_buffer = {}
        self._key_listener_started = True
        while not abort_event.is_set():
            try:
                items = self._keyboard_queue.getall(timeout=0.5)  # @IgnoreException
                if items:
                    self._process_queue(items)
            except FastQueue.Empty:
                continue
            except Exception as e:
                syslog.error(f"Error processing keyboard queue: {e}")

        syslog.info("KBD: stopped")

    def start_key_listener(self):
        """starts the key listener"""
        if not self._key_listener_started:
            self._key_listener_started = True
            self._keyboard_thread_running = True
            self._keyboard_thread_event.clear()

            self._keyboard_queue: FastQueue[Event] = FastQueue(name="keyboard_queue")  # queue.Queue()
            self._keyboard_thread = threading.Thread(target=self._keyboard_runner, args=(self._keyboard_thread_event,), daemon=True)
            self._keyboard_thread.start()

    def stop_key_listener(self):
        """stops the key listener"""
        if self._key_listener_started:
            syslog.info("KEY THREAD: stopping...")
            self._keyboard_thread_event.set()
            self._keyboard_thread_running = False
            gremlin.util.safeJoin(self._keyboard_thread)
            self._keyboard_thread = None
            syslog.info(f"KEY THREAD: clearing remaining items in queue: size: {len(self._keyboard_queue)}")
            self._keyboard_queue.clear()

            syslog.info("KEY THREAD: stopped")
            self._key_listener_started = False

    def start(self):
        """starts the non regular listener"""
        self.enableMouse()
        self._key_listener_stop_requested = False
        self.start_key_listener()

    def stop(self):
        self.disableMouse()
        self.stop_key_listener()

    def terminate(self):
        """Stops the loop from running."""

        # syslog = logging.getLogger("system")
        syslog.info("EVENT: shutdown requested")
        gremlin.shared_state.terminating = True  # tell UI we're terminating to avoid uncessary updates if we're shutting down
        self._running = False
        self.disableMouse()

        # send the shutdown trigger to all code parts
        self.stopEventThread()

        # stop heart beat
        self.stopKeepAlive()

        # stop run thread
        self.stopRunThread()

        self.request_activate.emit(False)
        try:
            self.shutdown.emit()
        except Exception as e:
            syslog.error(f"EVENT: error during shutdown: {e}")

    def reload_calibrations(self):
        """Reloads the calibration data from the configuration file."""
        from gremlin.util import create_calibration_function

        cfg = gremlin.config.Configuration()
        for key in self._calibrations:
            limits = cfg.get_calibration(key[0], key[1])
            self._calibrations[key] = create_calibration_function(limits[0], limits[1], limits[2])

    def _run(self):
        """Starts the event loop."""

        if not dinput.DILL.initialized:
            dinput.DILL.init()
        syslog.info("DILL: start listen")
        try:
            self._dill_ema_settings = None
            self._configure_dill_ema(gremlin.config.Configuration())
            dinput.DILL.set_device_change_callback(self._dinput_device_change_handler)
            dinput.DILL.set_input_event_callback(self._dinput_event_handler)
            self._run_event.wait()
        finally:
            syslog.info("DILL: shutdown")
            dinput.DILL.shutdown()  # joins native workers before releasing callback references

    @ignore_function
    def _keep_alive(self):
        """Zero-CPU background heartbeat thread."""
        interval = 120.0  # 2 minutes in seconds

        # Send initial heartbeat immediately
        self.heartbeat.emit()

        # kernel sleep: OS consumes zero CPU cycles while waiting
        while not self._keep_alive_event.wait(timeout=interval):
            self.heartbeat.emit()

    def _handle_vjoy_event(self, vjoyevent: VjoyEvent):
        """handles internal loopback events

        this is called whenever GremlinEx sends data to VJOY.
        If the vjoy device is also an input device, VJOY output may or may not trigger a DINPUT event
        and it's not reliable as it looks to be based on timing, thus not predictable.
        If VJOY doesn't trigger DINPUT, it will fail to trigger an input event from VJOY into GremlinEx.

        The workaround implemented here is to compare the last DINPUT event for VJOY changes to the expected
        state of the output, and manually trigger an input if different (this essentially fakes a DINPUT event).


        """
        vjoy_id = vjoyevent.vjoy_id
        verbose = self._verbose_vjoy
        # verbose = True # debug mode - force output for diagnostics regardless of user settings
        if self._profile_started and self.js.getVirtualAsInput(vjoy_id):
            # profile is running and started, and the vjoy device is a loopback device (used as input)
            input_type = vjoyevent.input_type
            input_id = vjoyevent.input_id
            value = vjoyevent.value
            if verbose:
                syslog.info(f"VJOY EVENT:  [{vjoy_id}] [{input_type.name}] [{input_id}]  value: [{value}]")

            # if self.shouldProcessVjoy(vjoy_id, input_type, input_id, value):
            if AxisState().shouldProcess(vjoyevent):
                # issue a loop back internal event
                if verbose:
                    syslog.info(f"VJOY EVENT: loopback trigger (exec) {vjoyevent}")
                event = Event.from_vjoyEvent(vjoyevent)
                if input_type == InputType.JoystickHat:
                    if event.device_guid in self._valid_device_map:
                        self.queueJoystickEventList(self._hat_transition(
                            event.device_guid, input_id, value, True, event.extra_data
                        ))
                else:
                    self.queueJoystickEvent(event)

                # thread = threading.Thread(target = self._execute_loopback_callback, args = (event,))
                # thread.name = "vjoy loopback"
                # thread.start()
            else:
                if verbose:
                    syslog.info(f"VJOY EVENT: looback filtered (skip) {vjoyevent}")

    def shouldProcessVjoy(self, vjoy_id: int, input_type: InputType, input_id: int, value) -> bool:
        """tracks vjoy events from directinput or internally triggered"""
        import gremlin.joystick_handling
        import gremlin.util
        # get current vjoy state

        verbose = self._verbose_vjoy_extra
        # verbose = True

        if verbose:
            match input_type:
                case InputType.JoystickAxis:
                    syslog.info(f"VJOY LOOPBACK: got axis event [{vjoy_id}] [{input_type.name}] axis [{input_id}]  value: [{value:0.3f}]")
                case InputType.JoystickButton:
                    syslog.info(f"VJOY LOOPBACK: got button event [{vjoy_id}] [{input_type.name}] btn [{input_id}] value: [{value != 0}]")
                case InputType.JoystickHat:
                    syslog.info(f"VJOY LOOPBACK: got hat event [{vjoy_id}] [{input_type.name}] hat [{input_id}]  value: [{value}]")

        # now = time.time()
        # setup the tracking data structure to look for changes
        if vjoy_id not in self._vjoy_events:
            self._vjoy_events[vjoy_id] = {}
            # self._vjoy_events_times[vjoy_id] = {}
        if input_type not in self._vjoy_events[vjoy_id]:
            self._vjoy_events[vjoy_id][input_type] = {}
            # self._vjoy_events_times[vjoy_id][input_type] = {}

        # read current value
        if value is None:
            output = gremlin.joystick_handling.get_output_device(vjoy_id)
            if output is None:
                return False
            match input_type:
                case InputType.JoystickAxis:
                    current_value = output.axis(input_id).value
                case InputType.JoystickButton:
                    current_value = output.button(input_id).is_pressed
                case InputType.JoystickHat:
                    current_value = output.hat(input_id).direction
                case _:
                    syslog.error(f"VJOY LOOPBACK: don't know how to handle input type: {input_type}")
                    return False
        else:
            current_value = value

        if input_id in self._vjoy_events[vjoy_id][input_type]:
            if verbose:
                syslog.info("\tprior event found")
            # t = self._vjoy_events_times[vjoy_id][input_type][input_id] + self._vjoy_events_delay
            last_value = self._vjoy_events[vjoy_id][input_type][input_id]
            if input_type == InputType.JoystickAxis:
                # account for floating point accuracy issues
                if verbose:
                    syslog.info(
                        f"VJOY LOOPBACK: compare vjoy [{vjoy_id}] [{input_type.name}] [{input_id}]  new value: [{current_value:0.3f}] old value [{last_value:0.3f}]"
                    )
                is_close = gremlin.util.is_close(last_value, current_value)
                # duplicated = is_close and t < now if self._vjoy_events_use_time else is_close
                duplicated = is_close
                if duplicated:
                    if verbose:
                        syslog.info("\tFAIL (skip event) (axis)")
                    return False
                else:
                    if verbose:
                        syslog.info("\tSUCCEED (axis)")
            else:
                # button/hat
                current_value = value != 0
                if verbose:
                    syslog.info(
                        f"VJOY LOOPBACK: compare vjoy [{vjoy_id}] [{input_type.name}] [{input_id}]  new value: [{current_value}]  old value: [{last_value}]"
                    )

                # duplicated = last_value == current_value and t < now if self._vjoy_events_use_time else last_value == current_value
                duplicated = last_value == current_value
                if duplicated:
                    if verbose:
                        syslog.info("\tFAIL (skip event) (button)")
                    return False  # same state, nothing to do
                else:
                    if verbose:
                        syslog.info("\tSUCCEED (button)")
        else:
            if verbose:
                syslog.info("\tnew event registered")

        # update the data
        self._vjoy_events[vjoy_id][input_type][input_id] = value
        # self._vjoy_events_times[vjoy_id][input_type][input_id] = now
        # if verbose: syslog.info(f"VJOY LOOPBACK: record vjoy state: [{vjoy_id}] [{input_type.name}] [{input_id}]  value: [{value}]")

        return True  # process

    def _dinput_event_filter(
        self,
        device: dinput.DeviceSummary,
        event: dinput.InputEvent,
    ) -> bool:
        """Filter DirectInput axis, button, and hat events.

        Only raw axes reach this Python EMA fallback.
        DILL already reports individual button and hat transitions. Timing
        between Python callbacks cannot distinguish a short tap from bounce.

        :param device: The DirectInput device generating the event.
        :param event: The DirectInput event to be filtered.

        :returns:
            True when the event should be discarded.
            False when the event should be processed.
        """

        if device.disabled:
            return True

        event_type = event.input_type
        input_id = event.input_index
        value = event.value

        if getattr(event, "native_digital", False):
            return False

        # Buffered SpaceMouse reports and virtual Rail writes already carry
        # button edges. Their dispatch times cannot be used to debounce them.
        if event_type == dinput.InputType.Button and (
            device.device_type == DeviceType.SpaceMouse or device.data.get("maestro_input_from_output")
        ):
            return False

        # A GUID prevents two controllers with the same vendor and product
        # IDs from sharing filter/debounce state.
        device_id = getattr(device, "device_guid", None)

        if device_id is None:
            device_id = getattr(device, "guid", None)

        if device_id is None:
            # Fallback for DeviceSummary implementations without a GUID.
            device_id = (
                device.vendor_id,
                device.product_id,
            )

        key = (
            device_id,
            event_type,
            input_id,
        )

        if event_type == dinput.InputType.Axis:
            # Serialize filter updates with the quiet-axis settling check.
            with self._axis_settle_condition:
                data = self._python_axis_filters.get(key)
                if data is None:
                    data = EMAFilter(
                        read_value_callback=functools.partial(
                            gremlin.joystick_handling.get_axis, event.device_guid, input_id, normalized=False
                        )
                    )
                    self._python_axis_filters[key] = data
                filtered = data.process_input(value) is None
                self._schedule_axis_settle_check(
                    key=key,
                    data=data,
                    device_guid=event.device_guid,
                    input_id=input_id,
                    is_virtual=bool(getattr(device, "is_virtual", False)),
                )
            return filtered

        data = self._debounce_map.get(key)
        if data is None:
            data = self._debounce_map[key] = DInputData()

        if event_type in (
            dinput.InputType.Button,
            dinput.InputType.Hat,
        ):
            # discard repeated reports of the currently accepted state
            if data.value is not None and value == data.value:
                return True

            now = time.perf_counter()

            # When debounce is disabled, accept the event while keeping the
            # stored state current.
            if not data.debounce:
                data.value = value
                data.last_time = now
                return False

            # Always accept the first state received for this input.
            if data.value is None:
                data.value = value
                data.last_time = now
                return False

            # Suppress a state transition that occurs too soon after the last
            # accepted transition.
            if now - data.last_time <= self._button_debounce_seconds:
                return True

            data.value = value
            data.last_time = now
            return False

        # Pass through input types that do not require filtering.
        return False

    # def _dinput_event_filter_v0(self, device: dinput.DeviceSummary, event: dinput.InputEvent) -> bool:
    #     """filters dinput events
    #     :return: True if the event should be filtered out, False otherwise
    #     """

    #     if device.disabled:
    #         # filter disabled inputs
    #         return True

    #     vendor_id = device.vendor_id
    #     product_id = device.product_id
    #     input_type = event.input_type.value
    #     # if isinstance(input_type, Enum):
    #     #     input_type = input_type.value[0]
    #     # try:
    #     #     input_type = event.input_type.value[0]
    #     # except Exception:
    #     #     input_type = event.input_type
    #     input_id = event.input_index
    #     if vendor_id not in self._debounce_map:
    #         self._debounce_map[vendor_id] = {}
    #         self._debounce_map[vendor_id][product_id] = {}
    #         self._debounce_map[vendor_id][product_id][input_type] = {}
    #         self._debounce_map[vendor_id][product_id][input_type][input_id] = DInputData()

    #     elif product_id not in self._debounce_map[vendor_id]:
    #         self._debounce_map[vendor_id][product_id] = {}
    #         self._debounce_map[vendor_id][product_id][input_type] = {}
    #         self._debounce_map[vendor_id][product_id][input_type][input_id] = DInputData()

    #     elif input_type not in self._debounce_map[vendor_id][product_id]:
    #         self._debounce_map[vendor_id][product_id][input_type] = {}
    #         self._debounce_map[vendor_id][product_id][input_type][input_id] = DInputData()

    #     elif input_id not in self._debounce_map[vendor_id][product_id][input_type]:
    #         self._debounce_map[vendor_id][product_id][input_type][input_id] = DInputData()

    #     data: DInputData = self._debounce_map[vendor_id][product_id][input_type][input_id]

    #     if event.input_type == dinput.InputType.Axis and not data.process_input(event.value):
    #         # not not process input
    #         return True

    #     if not data.debounce:
    #         # do not filter
    #         return False

    #     now = time.perf_counter()

    #     # filter axis on deviation and buttons on time
    #     if data.value is None:
    #         # initial button/hat event - do not filter
    #         data.last_time = now
    #         data.value = event.value
    #         return False

    #     # if event.input_type != dinput.InputType.Axis:
    #     #     syslog.info(f"Event: [{device.name}]: {event}")

    #     value = event.value
    #     match event.input_type:
    #         case dinput.InputType.Axis:  # joystick
    #             value_threshold = 0.01
    #             if abs(value - data.value) >= value_threshold:
    #                 # axis deviation sufficient to trigger
    #                 data.time = now
    #                 data.value = value
    #                 return False

    #         case dinput.InputType.Button | dinput.InputType.Hat:
    #             # button or hat

    #             lapsed = now - data.last_time
    #             time_threshold = 0.01
    #             # syslog.info(f"event: {event} lapsed time: {lapsed} threshold: {time_threshold} value changed: {value != data.value} lapsed: {lapsed > time_threshold}")
    #             if value != data.value and lapsed > time_threshold:
    #                 # button changed and sufficient time passed
    #                 data.time = now
    #                 data.value = value
    #                 # syslog.info("\tnot filtered")
    #                 return False

    #     # filter

    #     return True

    def _dinput_event_handler(self, data):
        """Convert a native DirectInput callback into a joystick input sample."""
        self.process_joystick_input(dinput.InputEvent(data))

    def process_joystick_input(self, dinput_event: dinput.InputEvent, *, final=False):
        """Apply the joystick filters, calibration and curves and queue the event."""
        import vjoy.vjoy

        if not gremlin.joystick_handling.joystick_initialized():
            # not initialized yet
            return

        if gremlin.shared_state.is_joystick_suspended:
            # ignore if joystick input is suspended
            return

        from gremlin.util import dill_hat_lookup

        verbose = self._verbose_dinput  # or (self._verbose_perf and self._verbose_extra)
        verbose_extra = self._verbose_dinput_extra

        device: dinput.DeviceSummary = gremlin.joystick_handling.getDevice(dinput_event.device_guid)

        if device is None:
            if verbose:
                syslog.info(f"DINPUT EVENT: device not found: {dinput_event}")
            return

        # Filter virtual output-only devices before scheduling axis settling.
        if device.is_virtual and self.js.inputIgnored(device.device_guid):
            return

        # Native callbacks identify their own filtering stage, including events
        # already queued when the user switches modes. Other backends stay raw.
        ema_stage = getattr(dinput_event, "ema_stage", 0)
        native_ema = dinput_event.input_type == dinput.InputType.Axis and ema_stage in (1, 2)
        if native_ema or final:
            # bypass python filtering if the filtering already occurs at the C++ layer
            if device.disabled:
                return
            if final and dinput_event.input_type != dinput.InputType.Axis:
                self._debounce_map.pop((device.device_guid, dinput_event.input_type, dinput_event.input_index), None)
            elif self._python_axis_filters:
                key = (device.device_guid, dinput_event.input_type, dinput_event.input_index)
                if key in self._python_axis_filters:
                    with self._axis_settle_condition:
                        self._axis_settle_timers.pop(key, None)
                        self._python_axis_filters.pop(key, None)
        elif self._dinput_event_filter(device, dinput_event):
            # filtered by the Python layer
            if verbose:
                syslog.info(f"DINPUT EVENT: event filtered: [{device.name}]: {dinput_event}")
            return

        # if device.vendor_id == 0x31e3 and event.input_type.value[0] == 2 and event.input_index > 16:
        #     # wooting keyboard button spam filter
        #     return

        if verbose:
            syslog.info(f"DINPUT EVENT: device [{device.name}] data: {dinput_event}")

        event_list = []
        is_virtual = device.is_virtual if device is not None else False
        if is_virtual and device.device_type == DeviceType.VJoy:
            input_type = None
            vjoy_id = device.vjoy_id
            if self.js.inputIgnored(dinput_event.device_guid):
                # ignore if the device is set to input ignore
                if verbose:
                    syslog.info(f"Ignore input: {device.name} input: {dinput_event.input_index} type: {dinput_event.input_type}")
                return

            if gremlin.shared_state.current_profile.settings.getVirtualAsInput(vjoy_id):
                # update the event tracker for loop back devices
                # we need to record the event because vjoy can sometimes trigger, or not trigger a DINPUT event when it's receiving commands.
                verbose_vjoy = self._verbose_vjoy
                input_id = dinput_event.input_index
                value = dinput_event.value
                if dinput_event.input_type == dinput.InputType.Axis:
                    input_type = InputType.JoystickAxis
                elif dinput_event.input_type == dinput.InputType.Button:
                    input_type = InputType.JoystickButton
                    value = value != 0  # convert to boolean - true if pressed, false if not
                elif dinput_event.input_type == dinput.InputType.Hat:
                    input_type = InputType.JoystickHat
                    # convert value to tuple for hat value comparisons
                    value = vjoy.vjoy.Hat.getDirection(value)
                else:
                    if verbose_vjoy:
                        syslog.error(f"DINPUT VJOY LOOPBACK: don't know how to handle input type: {dinput_event.input_type}")
                    input_type = None

            if input_type:
                # track the input event
                if verbose_vjoy:
                    syslog.info(f"DINPUT VJOY LOOPBACK: register vjoy [{vjoy_id}] [{input_type.name}] [{input_id}]  value: [{value}]")

                # if not astate.shouldProcess(event):
                if not self.shouldProcessVjoy(vjoy_id, input_type, input_id, value):
                    return  # skip DINPUT event

        if dinput_event.input_type == dinput.InputType.Axis:
            if verbose and verbose_extra:
                syslog.info(f"DINPUT AXIS: {dinput_event}")

            # normalize dinput to GEX range -1.0 to 1.0
            raw_value = gremlin.util.scale_to_range(dinput_event.value, source_min=-32768, source_max=32767, target_min=-1.0, target_max=1.0)
            value = raw_value

            # DILL has already applied the output delay and movement threshold.
            if not native_ema and not AxisState().shouldProcess(dinput_event) and not final:
                # filtered out
                return

            extra_data = {"settled": True} if ema_stage == 2 else {}
            if device.device_type == DeviceType.SpaceMouse:
                extra_data["source_input_type"] = InputType.SpaceMouse

            if self._has_calibration(dinput_event.device_guid, dinput_event.input_index):
                # apply input calibration
                value, _ = self._apply_calibration(dinput_event, True)
                extra_data["calibrated"] = True
                extra_data["calibrated_value"] = value

            # apply input curve on calibrated data if any
            curved_value, has_curve = self._apply_curve_ex(dinput_event.device_guid, dinput_event.input_index, value)
            if has_curve:
                extra_data["curved"] = True

            dinput_event = Event(
                event_type=InputType.JoystickAxis,
                device_guid=dinput_event.device_guid,
                identifier=dinput_event.input_index,
                value=value,
                curved_value=curved_value,
                raw_value=raw_value,
                is_axis=True,
                is_virtual=is_virtual,
                extra_data=extra_data,
            )

            event_list.append(dinput_event)

            # notify axis change for tab switches
            if not gremlin.shared_state.is_running:
                # if AxisState().shouldProcess(event,"state_change"):
                self.axis_state_change.emit(dinput_event)

        elif dinput_event.input_type == dinput.InputType.Button:
            if verbose:
                syslog.info(f"DINPUT BUTTON: {dinput_event}")

            # apply spam filter
            if not DInputState().shouldProcess(dinput_event) and not final:
                # filtered out
                return
            is_pressed = dinput_event.value == 1
            dinput_event = Event(
                event_type=InputType.JoystickButton,
                device_guid=dinput_event.device_guid,
                identifier=dinput_event.input_index,
                is_pressed=is_pressed,
                is_virtual=is_virtual,
                value=is_pressed,
                extra_data={"source_input_type": InputType.SpaceMouse} if device.device_type == DeviceType.SpaceMouse else None,
            )

            event_list.append(dinput_event)

        elif dinput_event.input_type == dinput.InputType.Hat:
            event_list.extend(self._hat_transition(
                dinput_event.device_guid, dinput_event.input_index, dill_hat_lookup[dinput_event.value], is_virtual
            ))

        if event_list:
            self.queueJoystickEventList(event_list)

    def _hat_transition(self, device_guid, hat_id, position, is_virtual, extra_data=None):
        """Share position state between DirectInput and internal vJoy reports."""
        key = (str(device_guid), hat_id)
        previous = self._hat_state.get(key, (0, 0))
        if previous == position:
            return ()
        self._hat_state[key] = position
        metadata = extra_data or {}
        return (
            Event(
                InputType.JoystickHat, hat_id, device_guid, is_pressed=False, is_virtual=is_virtual,
                value=previous, raw_value=previous,
                extra_data={**metadata, "comments": f"Hat release event for position: {previous}"},
            ),
            Event(
                InputType.JoystickHat, hat_id, device_guid, is_pressed=True, is_virtual=is_virtual,
                value=position, raw_value=position,
                extra_data={**metadata, "old_position": previous, "comments": f"Hat press event - prior hat position: {previous}  new position: {position}"},
            ),
        )

    def _dinput_device_change_handler(self, data, action):
        """Callback for device change events.

        This is called when a device is added or removed from the system. This
        uses a timer to call the actual device update function to prevent
        the addition or removal of a multiple devices at the same time to
        cause repeat updates.

        :param data information about the device changing state
        :param action whether the device was added or removed
        """

        # ignore if a VIGEM device - these are handled, for the moment, directly by the action
        if data.vendor_id == 0x045E and data.product_id == 0x28E and data.button_count == 10 and data.name == b"Controller (XBOX 360 For Windows)":
            return

        # Never invoke registry/UI consumers from DILL's native callback. They
        # can wait for a rebuild that is itself waiting on DirectInput.
        with self._device_change_state_lock:
            self._queue_device_change_locked()

    def _run_device_list_update(self, generation=None):
        """Performs the update of the devices connected."""
        with self._device_change_state_lock:
            if generation is not None and generation != self._device_change_generation:
                return
            self._device_update_timer = None
            if self._device_change_suppressed:
                self._device_change_pending = True
                return
            self._device_change_pending = False
        # Joystick initialization can call vJoy, which must run on the UI thread.
        gremlin.util.InvokeUiMethod(self._process_device_change_cb)

    def _process_device_change_cb(self):
        if self.deferDeviceChanges():
            return
        if not self._process_device_change_lock.acquire(blocking=False):
            with self._device_change_state_lock:
                self._queue_device_change_locked()
            return
        # syslog = logging.getLogger("system")

        try:
            # A timer/signal may already have been queued when suppression began.
            if self.deferDeviceChanges():
                return
            is_running = gremlin.shared_state.is_running
            gremlin.shared_state.has_device_changes = True
            if is_running:
                if gremlin.config.Configuration().runtime_ignore_device_change:
                    syslog.warning("\tRuntime device change detected - ignoring due to options")
                    return
                else:
                    syslog.warning("\tChange detected at runtime - stopping profile")
                    gremlin.shared_state.ui.activate(False)

            # reset devices and fire off the device change event
            gremlin.joystick_handling.reset_devices(force=False)

        finally:
            self._process_device_change_lock.release()

    def _keyboard_handler(self, event):
        """low level handler for callback for keyboard events.

        The handler converts the event data into a signal which is then
        emitted.

        :param event the keyboard event
        """
        config = gremlin.config.Configuration()
        verbose = config.verbose_mode_keyboard and config.verbose_mode_detailed

        # verbose = True
        virtual_code = event.virtual_code
        key_id = (event.scan_code, event.is_extended)
        is_pressed = event.is_pressed
        if verbose:
            syslog.info(
                f"Recorded key: {key_id:} sc: {event.scan_code:X} ex: {event.is_extended} vk: {virtual_code} (0x{virtual_code:X}) pressed: {is_pressed}"
            )

        # deal with any code translations needed
        key_id = gremlin.keyboard.KeyMap.translate_lookup(key_id)  # modify scan codes if needed
        virtual_code = gremlin.keyboard.KeyMap.vk_lookup(key_id)  # get virtual code
        if verbose:
            syslog.info(
                f"Translated key: {key_id:} sc: {event.scan_code:X} ex: {event.is_extended} vk: {virtual_code} (0x{virtual_code:X}) pressed: {is_pressed}"
            )

        is_repeat = self._keyboard_state.get(key_id) and is_pressed

        if is_repeat:
            # ignore repeats
            return True

        self._keyboard_state[key_id] = is_pressed

        if gremlin.shared_state.is_running:
            # RUN mode - queue input events
            if not self._key_listener_started:
                return True

            self._keyboard_queue.put((key_id, is_pressed))

            # add to the processing queue
            if verbose:
                syslog.info(f"QUEUE KEY {gremlin.keyboard.KeyMap.keyid_tostring(key_id)} vk 0x{virtual_code:X} pressed {is_pressed}")

        else:
            # DESIGN mode - straight
            # print (f"FIRE KEY {key_id} pressed {is_pressed}")
            event = Event(
                event_type=InputType.Keyboard,
                device_guid=dinput.GUID_Keyboard,
                identifier=key_id,
                virtual_code=virtual_code,
                is_pressed=is_pressed,
                data=self._keyboard_state.copy(),  # use a copy of the keyboard state at the time the key is sent
            )

            self.keyboard_event.emit(event)

        # Allow the windows event to propagate further
        return True

    def get_key_state(self, key: gremlin.keyboard.Key):
        """returns the state of the given key"""
        return self._keyboard_state.get(key.index_tuple(), False)

    def get_shifted_state(self):
        """returns true if either of the shift keys are down"""
        lshift_key = gremlin.keyboard.Key(scan_code=gremlin.keyboard.scan_codes.sc_shiftLeft)
        if self.get_key_state(lshift_key):
            return True
        rshift_key = gremlin.keyboard.Key(scan_code=gremlin.keyboard.scan_codes.sc_shiftRight)
        return bool(self.get_key_state(rshift_key))

    def get_control_state(self):
        """returns true if either of the control keys are down"""
        lctrl_key = gremlin.keyboard.Key(scan_code=gremlin.keyboard.scan_codes.sc_controlLeft)
        if self.get_key_state(lctrl_key):
            return True
        rctrl_key = gremlin.keyboard.Key(scan_code=gremlin.keyboard.scan_codes.sc_controlRight)
        return bool(self.get_key_state(rctrl_key))

    def get_control_shift_state(self):
        """true if control + shift states active"""
        return self.get_control_state() and self.get_shifted_state()

    def get_alt_state(self):
        """returns true if either of the alt keys are down"""
        lalt_key = gremlin.keyboard.Key(scan_code=gremlin.keyboard.scan_codes.sc_altLeft)
        if self.get_key_state(lalt_key):
            return True
        ralt_key = gremlin.keyboard.Key(scan_code=gremlin.keyboard.scan_codes.sc_altRight)
        return bool(self.get_key_state(ralt_key))

    def _mouse_handler(self, event):
        """Callback for mouse events.

        The handler converts the event data into a signal which is then
        emitted.

        :param event the mouse event
        """

        # Ignore events we created via the macro system
        if not event.is_injected:
            if not self._running:
                return

            mouse_event = Event(
                event_type=InputType.Mouse,
                device_guid=dinput.GUID_Keyboard,
                identifier=event.button_id,  # mouse handler is expecting a mouse ID, not a keyboard ID
                is_pressed=event.is_pressed,
                data={**self._keyboard_state, (event.button_id + 0x1000, False): event.is_pressed},
            )

            # record the mouse state as a key
            key_id = (event.button_id + 0x1000, False)
            self._keyboard_state[key_id] = event.is_pressed

            self.mouse_event.emit(mouse_event)

        # Allow the windows event to propagate further
        return True

    def _apply_calibration(self, event: dinput.InputEvent, return_process: bool = False, return_calibrated: bool = False) -> tuple:
        """applies calibration data to the vent
        :param event: the event data
        :param return_process: if set, returns an additional process flag if the axis should be processed
        :param return_calibrated, if set, returns an additional flag if the axis was calibrated
        :returns: (value, should_process)

        """
        return self._apply_calibration_ex(event.device_guid, event.input_index, event.value, return_process, return_calibrated)

    def _apply_curve(self, event: Event) -> tuple:
        """applies input curves to the input
        :param event:
        :returns (value:float, has_curve:bool): computed curve data"""
        return self._apply_curve_ex(event.device_guid, event.input_index, event.value)

    def _apply_calibration_ex(self, device_guid, input_id, value, return_process: bool = False, return_calibrated: bool = False) -> tuple:
        """applies calibration and deadzone data to the raw input - value -32768 to 32767, returns -1, +1 and optionally inverts the input, and sets the process flag"""
        calibration = self.calibrationManager.getCalibration(device_guid, input_id)
        verbose = gremlin.config.Configuration().verbose_mode_joystick
        new_value = calibration.getValue(value, filter=return_process)
        if verbose:
            device = gremlin.joystick_handling.getDevice(device_guid)
            nv = new_value[0] if hasattr(new_value, "__iter__") else new_value
            syslog.info(f"CALIBRATION: filter: device: [{device.name}] id: [{device_guid}] filter: [{return_process}] in: {value:0.3f} out: {nv:0.3f}")

        return new_value

    def getAxisValues(self, device_guid: dinput.GUID, input_id: int) -> AxisData:
        """gets axis data values for the given axis"""
        return AxisState().getAxisValues(device_guid, input_id)

    def _apply_curve_ex(self, device_guid, input_id, value: float) -> tuple:
        """applies a curve to the input axis
        :param device_guid: device ID (dinput.GUID)
        :param input_id: axis ID (int)
        :returns tuple(value:float, has_curve:bool)

        """
        curved_value = AxisState().applyCurve(device_guid, input_id, value)
        if curved_value is not None:
            verbose = gremlin.config.Configuration().verbose_mode_curve
            if verbose:
                device = gremlin.joystick_handling.getDevice(device_guid)
                syslog.info(f"APPLY CURVE: device: [{device.name}] id: [{device_guid}] in: {value:0.4f} out: {curved_value:0.4f}")
            return curved_value, True  # applied
        # no curve applied
        return value, False  # not applied

    def apply_transforms(self, device_guid: dinput.GUID, input_id: int, raw_value: float) -> float:
        """applies raw transforms to the data - input is expected in dinput range (-32K to +32k)"""
        calib_value = self._apply_calibration_ex(device_guid, input_id, raw_value)
        curved_value, _has_curve = self._apply_curve_ex(device_guid, input_id, calib_value)
        # print(f"Raw value: {raw_value:0.4f} included: {calib_value:0.4f} Curved value: {curved_value:0.4f}")
        return curved_value

    def _init_joysticks(self):
        """Initializes joystick devices."""
        for dev_info in gremlin.joystick_handling.joystick_devices():
            self._load_calibrations(dev_info)

    def _load_calibrations(self, device: DeviceSummary):
        """Loads the calibration data for the given joystick.
        :param device: DeviceSummary object representing the joystick device.
        """

        from gremlin.util import create_calibration_function

        cfg = gremlin.config.Configuration()
        for axis_index in device.axis_id_map:
            limits = cfg.get_calibration(device.device_guid, axis_index)
            self._calibrations[(device.device_guid, axis_index)] = create_calibration_function(limits[0], limits[1], limits[2])

    def _get_calibration_key(self, event: Event) -> tuple:
        """gets the calibration key for an event"""
        return (event.device_guid, event.identifier)

    def _has_calibration(self, device_guid: dinput.GUID, input_id: int) -> bool:
        """true if an input has calibration data"""
        key = (device_guid, input_id)
        return key in self._calibrations


class TTSNotifyData:
    """holds TTS data notification"""

    def __init__(self):
        self.profile = None
        self.mode = None


class LatchedCallbackData:
    """holds callback data for latched data"""

    def __init__(self, input_item, event_type, callback, action_data=None, permanent=False, key=None):
        self.permanent = permanent
        self.event_type = event_type
        self.callback = callback
        self.input_item = input_item
        self.action_data = action_data
        self.key = key


@gremlin.singleton_decorator.SingletonDecorator
class EventHandler(QtCore.QObject):
    """Listens to the inputs from multiple different input devices."""

    _mode_change_queued = QtCore.Signal()
    mode_status_update = Signal()  # tell the UI to update the mode status bar

    # signal emitted when the profile is changed
    profile_changed = Signal(str)

    # Signal emitted when the application is pause / resumed
    is_active = Signal(bool)

    last_action_changed = Signal(object, str)  # fires when the action changes in the selector (drop_down, name)
    last_container_changed = Signal(object, str)  # fires when the action changes in the selector (drop_down, name)

    def __init__(self):
        """Initializes the EventHandler instance."""
        QtCore.QObject.__init__(self)
        self.plugins = {}
        self._mode_validator_callbacks = {}  # list of validators (callbacks) that return a boolean True if the mode change can occur - signature must be callable(str)->bool
        self._last_tts_data = TTSNotifyData()  # last mode that triggered a TTS verbal notice
        self._change_mode_callback = None  # change mode handler
        el = EventListener()
        el.runtime_mode_changed.connect(self._update_mode_change)
        el.profile_start.connect(self._profile_start)
        el.profile_stopping.connect(self.stop_mode_queue)
        el.profile_stop.connect(self._profile_stop)
        el.profile_started.connect(self._profile_started)

        self.registry = EventRegistry()

        self._lock = threading.RLock()
        self._started = False
        self._mode_timers = RuntimeTimers()
        self._mode_queue_timer = QtCore.QTimer(self)
        self._mode_queue_timer.setSingleShot(True)
        self._mode_queue_timer.timeout.connect(self._drain_mode_queue)
        self._mode_change_queued.connect(self._drain_mode_queue, QtCore.Qt.ConnectionType.QueuedConnection)
        self._mode_queue_dispatching = False
        self._mode_lookup_cache = {}
        self._mode_lookup_cache_lock = threading.RLock()

        # map of callbacks evaluated to see if a mode change can occur keyed by a unique key
        # actions that need to approve a mode change register a callback hook and unique ID that succeeds (bool = True) if the mode change is allowed
        self._mode_change_hooks = {}

        # holds the mode change requests that are queued up
        # a queue is used to delay a mode change if a sequence/macro is running and needs to finish before the mode change
        self._change_mode_queue = collections.deque()
        self._mode_queue_enabled = not gremlin.config.Configuration().mode_change_aborts_sequence

        self._mode_change_callbacks = []  # holds callbacks to validate if mode changes should occur
        self._keyboard_callback_map = {}  # holds callbacks for keyboard event by latched key

        self._plugin_osc_lock = threading.Lock()
        self.reset()

    def _profile_start(self):
        """' profile start event - EVENT HANDLER"""
        if not self._started:
            self._started = True
            self._last_vjoy_event = None  # reset vjoy loopback
            # self._queue_start()
            self._update_mode_change(gremlin.shared_state.runtime_mode)
            self._mode_queue_enabled = not gremlin.config.Configuration().mode_change_aborts_sequence
            self._mode_timers.start()
            syslog.info("EXEC: start")

    def _profile_started(self):
        """occurs when profile has started - hook functors"""

    def _profile_stop(self):
        self.stop_mode_queue()
        if self._started:
            # self._queue_stop() # finish up and stop the current execution queue
            self._started = False
            self._last_tts_notify = None
            self._last_tts_notify_time = None

            # save the last profile mode
            current_profile = gremlin.shared_state.current_profile
            last_mode = gremlin.shared_state.runtime_mode
            current_profile.set_last_runtime_mode(last_mode)

    def stop_mode_queue(self):
        with self._lock:
            self._mode_timers.stop()
            self._change_mode_queue.clear()
        self._mode_queue_timer.stop()

    def registerModeValidator(self, callback: Callable):
        assert callback is not None and callable(callback), "Callback must provided and be a callable "
        self._mode_validator_callbacks[callback] = callback

    def unregisterModeValidator(self, callback):
        if callback in self._mode_validator_callbacks:
            del self._mode_validator_callbacks[callback]

    def clearModeValidator(self):
        self._mode_validator_callbacks.clear()

    def runModeValidator(self, mode):
        """runs through all current validators to see if a mode change can occur"""
        result = True  # assume we can
        for callback in self._mode_validator_callbacks:
            result = result and callback(mode)
            if not result:
                break

        return result

    def reset(self):
        """reset even handling for runtime"""
        config = gremlin.config.Configuration()
        verbose = config.verbose
        if verbose:
            syslog.info("EventHandler: reset()")

        self.process_callbacks = True
        self.plugin_session = object()
        self._plugin_triggers = {}
        with self._plugin_osc_lock:
            self._plugin_osc_triggers = {}
            self._plugin_osc_pressed_until = {}
        self._mode_lookup_cache.clear()
        self.callbacks = {}
        self.callback_key_map = {}  # map of event callbackKey to event
        self.input_item_map = {}  # map of input items keyed by device_guid, mode, input_type, input_id
        self.latched_events = {}
        self.latched_callbacks = {}
        self.latched_keyboard_key_map = {}
        self.latched_keys = {}  # map of latched keys to the callables
        self.midi_callbacks = {}
        self.osc_callbacks = {}
        self.streamdeck_callbacks = {}
        self.overlay_callbacks = {}
        self.state_callbacks = {}
        self._event_lookup = {}
        self.latched_functors = {}
        self.latched_input_map = {}  # map of latched events to the input item
        self.experimental = config.experimental
        self._last_vjoy_event = None  # tracks the last VJOY event for loopback detection

    @property
    def runtime_mode(self):
        """Returns the currently active mode.

        :return name of the currently active mode
        """
        return gremlin.shared_state.runtime_mode

    @runtime_mode.setter
    def runtime_mode(self, value):
        gremlin.shared_state.runtime_mode = value

    @property
    def edit_mode(self):
        return gremlin.shared_state.edit_mode

    @edit_mode.setter
    def edit_mode(self, value):
        gremlin.shared_state.edit_mode = value

    @property
    def current_mode(self):
        """gets the current mode based on state"""
        return gremlin.shared_state.current_mode

    @property
    def previous_runtime_mode(self):
        """returns the previous mode"""
        return gremlin.shared_state.previous_runtime_mode

    @previous_runtime_mode.setter
    def previous_runtime_mode(self, value):
        """sets the active mode"""
        gremlin.shared_state.previous_runtime_mode = value

    def add_plugin(self, plugin):
        """Adds a new plugin to be attached to event callbacks.

        :param plugin the plugin to add
        """
        # Do not add the same type of plugin multiple times
        if plugin.keyword not in self.plugins:
            self.plugins[plugin.keyword] = plugin

    def dump_exectree(self, device_guid, mode, event):
        """outputs the execution tree to the log"""
        from types import FunctionType, MethodType

        verbose = gremlin.config.Configuration().verbose
        if not verbose:
            return

        _get_device_name = gremlin.shared_state.get_device_name
        device_name = gremlin.shared_state.get_device_name(device_guid)

        for callbacks in self.callbacks[device_guid][mode][event.callbackKey]:
            for callback in callbacks:
                if not hasattr(callback, "execution_graph"):
                    syslog.info(
                        f"\tDevice ID: {device_name}  mode: {mode} event: {event} - skip callback - missing execution graph - don't know how to handle {type(callback)} *********"
                    )
                    continue

                for callback_functor in callback.execution_graph.functors:
                    if hasattr(callback_functor, "action_set"):
                        for functor in callback_functor.action_set.functors:
                            action_data = functor.action_data if hasattr(functor, "action_data") else None
                            syslog.info(f"\tDevice ID: {device_name} mode: {mode} event: {event} hash: {hash(event):X} type: {type(functor)}")
                            if action_data:
                                # dump member variables only
                                syslog.info("\t\tData block:")
                                for attr in dir(action_data):
                                    if not attr.startswith("_"):
                                        item = getattr(action_data, attr)

                                        if not (isinstance(item, (FunctionType, MethodType)) or inspect.isabstract(item) or inspect.isclass(item)):
                                            syslog.info(f"\t\t\t{attr}: {item}")
                    else:
                        syslog.info(f"\tFunctor '{type(callback_functor).__name__} does not define an action set")

    def dump_callbacks(self):
        # dump latched events
        import gremlin.shared_state
        import gremlin.ui.keyboard_device

        _get_device_name = gremlin.shared_state.get_device_name

        syslog.info("------------ Latched Events ----------------")
        for device_guid in self.latched_events:
            device_name = gremlin.shared_state.get_device_name(device_guid)
            for mode in self.latched_events[device_guid]:
                for key_pair in self.latched_events[device_guid][mode]:
                    identifier = self.latched_events[device_guid][mode][key_pair]
                    if isinstance(identifier, gremlin.ui.keyboard_device.KeyboardInputItem):
                        if isinstance(key_pair, tuple):
                            scan_code, is_extended = key_pair
                            key_data = f"scan code: 0x{scan_code:X}  extended: {is_extended}"
                        else:
                            key_data = str(key_pair)
                        syslog.info(f"\tDevice ID: {device_name} mode: {mode} pair: {key_data} data: {identifier.to_string()}")

        syslog.info("------------ Execution callbacks ----------------")
        for device_guid in self.callbacks:
            for mode in self.callbacks[device_guid]:
                for key in self.callbacks[device_guid][mode]:
                    event = self.callback_key_map[key]
                    self.dump_exectree(device_guid, mode, event)

    def add_latched_functor(self, device_guid, mode, event, functor):
        """registers an extra latched functor on inputs if a functor uses multiple inputs"""
        # regular event
        import gremlin.input_item
        import gremlin.util

        if isinstance(device_guid, str):
            # convert to GUID
            device_guid = gremlin.util.parse_guid(device_guid)

        input_type = event.event_type

        # derive the input item from the functor
        input_item = functor.input_item

        magic_list = []
        is_keyboard = False

        if input_type == InputType.Keyboard:
            input_type = InputType.KeyboardLatched
        if input_type == InputType.KeyboardLatched and not getattr(functor, "direct_momentary_latch", False):
            is_keyboard = True
            key: gremlin.keyboard.Key = event.identifier
            assert isinstance(key, gremlin.keyboard.Key), "invalid identifier for keyboard event"
            magic_list = [json.dumps(pairs) for pairs in key.sequence]

            if "latched_keys" not in input_item.extra_data:
                input_item.extra_data["latched_keys"] = {}
            input_item.extra_data["latched_keys"][key] = key

        else:
            magic = event.identifier
            magic_list.append(magic)

        if device_guid not in self.latched_functors:
            self.latched_functors[device_guid] = {}
        if mode not in self.latched_functors[device_guid]:
            self.latched_functors[device_guid][mode] = {}

        verbose = gremlin.config.Configuration().verbose_mode_exec

        # Keyboard latching still needs input_item_map entries for key resolution.
        # Joystick merge latches must NOT overwrite the secondary device's map with the
        # primary input_item (m76T185): that broke matching and forced the T33+
        # latched_input_map / unique-owner assert path.
        if is_keyboard:
            if device_guid not in self.input_item_map:
                self.input_item_map[device_guid] = {}
            if mode not in self.input_item_map[device_guid]:
                self.input_item_map[device_guid][mode] = {}
            if input_type not in self.input_item_map[device_guid][mode]:
                self.input_item_map[device_guid][mode][input_type] = {}
            for magic in magic_list:
                self.input_item_map[device_guid][mode][input_type][magic] = input_item

        key = event.callbackKey
        if key not in self.latched_functors[device_guid][mode]:
            self.latched_functors[device_guid][mode][key] = []

        existing_ids = [f.id for f in self.latched_functors[device_guid][mode][key]]
        if functor.id not in existing_ids:
            assert not isinstance(functor, gremlin.input_item.InputItem), "invalid functor type"
            self.latched_functors[device_guid][mode][key].append(functor)
            if verbose:
                device_name = gremlin.joystick_handling.getDeviceName(device_guid)
                syslog.info(f"Added latched functor: {device_name} mode: {mode} key: [{key}] input: [{input_item.display_name}] event: [{event!s}]")

        # m76T185-style joystick merge latch: functors list only. Do not call
        # addCallback(latched=True) — that path owns latched_input_map and asserts
        # when multiple merges share one secondary axis (unplayable / no activate).
        if is_keyboard:
            container = functor.action_data.container
            self.addCallback(
                device_guid,
                mode,
                event,
                lambda e: self.triggerContainerCallback(container, e),
                extra_data={
                    "container": container,
                    "input_item": input_item,
                    "latched": True,
                    "action_data": functor.action_data,
                },
            )

    def registerMappedInput(self, device_guid, mode, input_type, magic, input_item):
        """Registers a mapped input item for the given device, mode, input type, and magic value"""
        with self._lock:
            if device_guid not in self.input_item_map:
                self.input_item_map[device_guid] = {}
            if mode not in self.input_item_map[device_guid]:
                self.input_item_map[device_guid][mode] = {}
            if input_type not in self.input_item_map[device_guid][mode]:
                self.input_item_map[device_guid][mode][input_type] = {}

            self.input_item_map[device_guid][mode][input_type][magic] = input_item

    def triggerContainerCallback(self, container, event):
        """Creates a callback for the given container - this allows latched inputs to issue a trigger at the container node level so conditions are handled"""
        callback = container.extra_data.get("callback", None)
        if callback:
            callback(event)

    def _dump_latched_input_map(self):
        """dumps the latched input map for debugging purposes"""

        syslog.info("Latched Input Map Dump - START ----------------------")
        for device_guid, modes in self.latched_input_map.items():
            for mode, keys in modes.items():
                data: LatchedCallbackData
                for key, data in keys.items():
                    device = gremlin.joystick_handling.getDevice(device_guid)
                    key_stub = self._callback_key_stub(key)
                    syslog.info(
                        f"\tDevice: [{device.name}] device id:[{device.device_id}] Mode: [{mode}] Input Item: [{data.input_item.display_name}]  has callback: [{data.callback is not None}] Event input type: [{data.event_type.name}] Key: {key_stub}"
                    )
        syslog.info("Latched Input Map Dump - END DUMP ----------------------")

    def _callback_key_stub(self, key):
        key_device_guid, key_event_type, key_data, latched = key
        key_device = gremlin.joystick_handling.getDevice(key_device_guid)
        if key_event_type in (InputType.KeyboardLatched, InputType.Keyboard):
            scan_code, is_extended = key_data
            k = gremlin.keyboard.Key(scan_code=scan_code, is_extended=is_extended)
            stub = k.debug_name
        else:
            stub = ""
        return f"key device: [{key_device.name}][{key_device.device_id}] type: {InputType(key_event_type).name} data: [{key_data}] latched: [{latched}] {stub}"

    def getMagic(self, event):
        """gets the magic entry for an event or input item"""
        input_type = event.event_type
        match input_type:
            case InputType.Mouse:
                key = gremlin.keyboard.Key()
                key.mouse_button = event.identifier
                return json.dumps(key.index_tuple())
            case InputType.KeyboardLatched | InputType.Keyboard:
                if hasattr(event.identifier, "key"):
                    return json.dumps(event.identifier.key.message_key)
                return event.identifier
            case InputType.State:
                return event.identifier
            case _:
                return event.identifier

    def _matching_input_item(self, mode, event):
        """gets the matching input item from the event"""

        verbose = gremlin.config.Configuration().verbose_mode_exec
        # verbose = True

        device_guid = event.device_guid
        input_type = event.event_type
        magic = self.getMagic(event)

        key = event.callbackKey
        latched = key[1] in (InputType.Keyboard, InputType.KeyboardLatched)
        # verbose = True

        if verbose:
            self._dump_latched_input_map()

        # match on master modes and the mode
        master_mode = gremlin.shared_state.master_mode
        modes = [master_mode, mode]
        profile = gremlin.shared_state.current_profile
        visited = set()

        # check latched inputs (these are not real inputs but registered) - check before normal inputs to give latched inputs priority
        if device_guid in self.latched_input_map:
            for lookup_mode in modes:
                while lookup_mode and lookup_mode not in visited:
                    visited.add(lookup_mode)
                    if lookup_mode in self.latched_input_map[device_guid]:
                        if latched:
                            for ck in self.latched_input_map[device_guid][lookup_mode]:
                                if ck[1] in (InputType.Keyboard, InputType.KeyboardLatched) and key[:3] == ck[:3]:
                                    if verbose:
                                        key_stub = self._callback_key_stub(key)
                                        syslog.info(f"**** LATCH MATCH INPUT ITEM: magic: [{magic}] key: {key_stub} ")
                                    return self.latched_input_map[device_guid][lookup_mode][ck]

                        if key in self.latched_input_map[device_guid][lookup_mode]:
                            if verbose:
                                key_stub = self._callback_key_stub(key)
                                syslog.info(f"**** LATCH MATCH INPUT ITEM: magic: [{magic}] key: {key_stub} ")
                            return self.latched_input_map[device_guid][lookup_mode][key]
                    # ascend to the parent mode, if any
                    lookup_mode = profile.get_parent_mode(lookup_mode) if profile is not None and lookup_mode != master_mode else None

        if verbose:
            key_stub = self._callback_key_stub(key)
            syslog.info(f"**** NO LATCH MATCH: magic: [{magic}] key: {key_stub}")

        with self._lock:
            if device_guid in self.input_item_map:
                # walk the mode inheritance chain: a child mode inherits its
                # parent's input items unless it defines its own. input_item_map is
                # only populated for the mode where an input is declared, so we must
                # fall back to parent modes here (mirrors build_event_lookup, which
                # only propagates inheritance into the callbacks maps, not this one).

                for lookup_mode in modes:
                    visited.clear()
                    while lookup_mode and lookup_mode not in visited:
                        visited.add(lookup_mode)
                        mode_map = self.input_item_map[device_guid].get(lookup_mode)
                        if mode_map and input_type in mode_map:
                            if magic in mode_map[input_type]:
                                if verbose:
                                    syslog.info(f"Match Input: input item : magic: {magic} (mode: {lookup_mode})")
                                return mode_map[input_type][magic]
                            # State events: fall back to message_key match (object identity
                            # can miss after profile reload / clone).
                            if input_type == InputType.State:
                                want = getattr(magic, "message_key", None) or getattr(magic, "key", None)
                                if want:
                                    for mapped_magic, mapped_item in mode_map[input_type].items():
                                        mapped_key = (
                                            getattr(mapped_magic, "message_key", None)
                                            or getattr(mapped_item, "message_key", None)
                                            or getattr(mapped_item, "key", None)
                                        )
                                        if mapped_key == want:
                                            if verbose:
                                                syslog.info(f"Match Input: state by key [{want}] (mode: {lookup_mode})")
                                            return mapped_item
                            elif verbose:
                                syslog.info("available magic values for this input are: ")
                                for m in mode_map[input_type]:
                                    syslog.info(f"\t{m}")
                        # ascend to the parent mode, if any
                        lookup_mode = profile.get_parent_mode(lookup_mode) if profile is not None and lookup_mode != master_mode else None

        if verbose:
            syslog.info(f"Match input: **no match**: {input_type} {magic}")
        return None

    def registerInputItem(self, mode: str, input_item):
        """registers an input item with the event handler"""
        item: gremlin.input_item.InputItem = input_item
        device_guid = item.device_guid
        input_type = item.input_type
        if input_type == InputType.Keyboard:
            input_type = InputType.KeyboardLatched

        if input_type == InputType.KeyboardLatched:
            # use the key sequence as the magic key
            magic = json.dumps(input_item.key_tuple)
        else:
            magic = item.input_id

        if device_guid not in self.input_item_map:
            self.input_item_map[device_guid] = {}
        if mode not in self.input_item_map[device_guid]:
            self.input_item_map[device_guid][mode] = {}
        if input_type not in self.input_item_map[device_guid][mode]:
            self.input_item_map[device_guid][mode][input_type] = {}
        self.input_item_map[device_guid][mode][input_type][magic] = input_item

        verbose = gremlin.config.Configuration().verbose_mode_inputs
        if verbose:
            syslog.info(f"Register InputItem: {input_item.display_name} mode {mode} {input_type} magic: {magic}")

    def addCallback(self, device_guid: dinput.GUID, mode: str, event: Event, callback: Callable, permanent=False, node=None, extra_data: dict | None = None):
        """Installs the provided callback for the given event.

        :param device_guid the GUID of the device the callback is
                associated with
        :param mode the name of the mode the callback belongs to
        :param event the event for which to install the callback
        :param callback the callback function to link to the provided
                event
        :param permanent if True the callback is always active even
                if the system is paused
        :node: the execution tree node
        """
        import gremlin.config
        import gremlin.keyboard
        import gremlin.ui.keyboard_device

        assert isinstance(device_guid, dinput.GUID), "invalid device GUID"
        assert isinstance(callback, Callable), "Callback must be provided and be a callable"
        # verify the callback is a container callback

        assert mode is not None and mode != "", "invalid mode"
        assert isinstance(event, Event) if event is not None else True, "invalid event"

        verbose = gremlin.config.Configuration().verbose_mode_exec

        valid_devices_map = gremlin.joystick_handling.getValidJoystickDevicesMap()  # list of valid joystick devices
        input_item = None
        latched = event is not None and event.event_type in (InputType.KeyboardLatched, InputType.Keyboard, InputType.Mouse)
        action_data = None
        # CodeRunner attaches the KeyboardInputItem to the event and/or the
        # explicit registration metadata. Explicit arguments take precedence.
        metadata = dict(event.extra_data or {}) if event is not None else {}
        metadata.update(extra_data or {})
        extra_data = metadata
        if extra_data:
            if "input_item" in extra_data:
                input_item = extra_data["input_item"]
            if "latched" in extra_data:
                latched = latched or extra_data["latched"]
            if "action_data" in extra_data:
                action_data = extra_data["action_data"]

        if latched:
            if input_item is None and event is not None and isinstance(event.identifier, gremlin.ui.keyboard_device.KeyboardInputItem):
                input_item = event.identifier
            if not isinstance(getattr(input_item, "key", None), gremlin.keyboard.Key):
                raise ValueError("Keyboard/chord callback registration requires an input_item with a configured Key")

            installed_callback = self._install_plugins(callback)
            # A functor's reverse shortcut belongs to the same input item but
            # has its own chord. Register that chord instead of the primary one.
            chord_key = event.identifier if isinstance(event.identifier, gremlin.keyboard.Key) else input_item.key
            seen_keys = set()
            for latched_key in chord_key.getKeys():
                key_id = latched_key.index_tuple()
                if key_id in seen_keys:
                    continue
                seen_keys.add(key_id)
                if event.event_type in (InputType.Keyboard, InputType.KeyboardLatched, InputType.Mouse):
                    # Use precisely the same key shape as incoming events. A Key's
                    # callbackKey has different latch flags from Event.callbackKey.
                    key = Event(
                        event_type=InputType.KeyboardLatched,
                        device_guid=device_guid,
                        identifier=key_id,
                        mode=mode,
                    ).callbackKey
                else:
                    key = latched_key.callbackKey

                mode_callbacks = self.latched_callbacks.setdefault(device_guid, {}).setdefault(mode, {})
                item_callbacks = mode_callbacks.setdefault(key, {}).setdefault(input_item, [])
                item_callbacks.append((installed_callback, permanent))

                mode_inputs = self.latched_input_map.setdefault(device_guid, {}).setdefault(mode, {})
                mode_inputs.setdefault(key, []).append(
                    LatchedCallbackData(
                        input_item,
                        event.event_type,
                        installed_callback,
                        action_data=action_data,
                        permanent=permanent,
                        key=chord_key,
                    )
                )
                if verbose:
                    syslog.info(f"CALLBACK: registered chord member {key_id} for {input_item.display_name} in mode {mode}")
            return

        if event:
            if event.event_type == InputType.Midi:
                # MIDI event
                verbose = gremlin.config.Configuration().verbose_mode_midi
                midi_input = event.identifier
                key = midi_input.message_key
                if device_guid not in self.midi_callbacks:
                    self.midi_callbacks[device_guid] = {}
                if mode not in self.midi_callbacks[device_guid]:
                    self.midi_callbacks[device_guid][mode] = {}
                if key not in self.midi_callbacks[device_guid][mode]:
                    self.midi_callbacks[device_guid][mode][key] = []
                data = self.midi_callbacks[device_guid][mode][key]
                data.append((self._install_plugins(callback), permanent))
                if verbose:
                    syslog.info(f"MIDI: register callback {mode} {key}")

            elif event.event_type == InputType.OpenSoundControl:
                # OSC event
                verbose = gremlin.config.Configuration().verbose
                osc_input = event.identifier
                key = osc_input.message_key
                if device_guid not in self.osc_callbacks:
                    self.osc_callbacks[device_guid] = {}
                if mode not in self.osc_callbacks[device_guid]:
                    self.osc_callbacks[device_guid][mode] = {}
                if key not in self.osc_callbacks[device_guid][mode]:
                    self.osc_callbacks[device_guid][mode][key] = []
                data = self.osc_callbacks[device_guid][mode][key]
                data.append((self._install_plugins(callback), permanent))

            elif event.event_type == InputType.StreamDeck:
                # Stream Deck plugin bridge — keyed by message_key like OSC/MIDI
                # (not in getValidJoystickDevicesMap, so must not use the joystick path)
                verbose = gremlin.config.Configuration().verbose_mode_streamdeck
                sd_input = event.identifier
                key = sd_input.message_key if hasattr(sd_input, "message_key") else str(sd_input)
                if device_guid not in self.streamdeck_callbacks:
                    self.streamdeck_callbacks[device_guid] = {}
                if mode not in self.streamdeck_callbacks[device_guid]:
                    self.streamdeck_callbacks[device_guid][mode] = {}
                if key not in self.streamdeck_callbacks[device_guid][mode]:
                    self.streamdeck_callbacks[device_guid][mode][key] = []
                self.streamdeck_callbacks[device_guid][mode][key].append((self._install_plugins(callback), permanent))
                if verbose:
                    syslog.info(f"STREAMDECK: register callback mode={mode} key={key}")

            elif event.event_type == InputType.OverlayButton:
                # Overlay HUD / OCR rule-as-button — keyed by message_key (widget_id or widget_id:rule_id)
                ov_input = event.identifier
                key = ov_input.message_key if hasattr(ov_input, "message_key") else str(ov_input)
                if device_guid not in self.overlay_callbacks:
                    self.overlay_callbacks[device_guid] = {}
                if mode not in self.overlay_callbacks[device_guid]:
                    self.overlay_callbacks[device_guid][mode] = {}
                if key not in self.overlay_callbacks[device_guid][mode]:
                    self.overlay_callbacks[device_guid][mode][key] = []
                self.overlay_callbacks[device_guid][mode][key].append((self._install_plugins(callback), permanent))

            elif event.event_type == InputType.State:
                verbose = gremlin.config.Configuration().verbose
                state_input = event.identifier
                if isinstance(state_input, str):
                    key = state_input
                else:
                    key = state_input.key
                if device_guid not in self.state_callbacks:
                    self.state_callbacks[device_guid] = {}
                # these callbacks work in multi modes
                modes = gremlin.shared_state.current_profile.get_modes()
                for state_mode in modes:
                    if state_mode not in self.state_callbacks[device_guid]:
                        self.state_callbacks[device_guid][state_mode] = {}
                    if key not in self.state_callbacks[device_guid][state_mode]:
                        self.state_callbacks[device_guid][state_mode][key] = []
                    data = self.state_callbacks[device_guid][state_mode][key]
                    data.append((self._install_plugins(callback), permanent))

            else:
                # regular event - events are stored by the event key
                verbose = gremlin.config.Configuration().verbose
                if event.event_type != InputType.ModeControl and device_guid not in valid_devices_map:
                    device = gremlin.joystick_handling.getDevice(device_guid)
                    special_input = (
                        device is not None
                        and device.connected
                        and not device.disabled
                        and (
                            (device.device_type == DeviceType.StarCitizen and event.event_type == InputType.StarCitizen)
                            or (device.device_type == DeviceType.Plugins and event.event_type in (InputType.JoystickButton, InputType.JoystickAxis))
                        )
                    )
                    if not special_input:
                        if verbose:
                            syslog.info(f"CALLBACK: device [{device_guid}] is unavailable for callbacks")
                        return

                if device_guid not in self.callbacks:
                    self.callbacks[device_guid] = {}
                if mode not in self.callbacks[device_guid]:
                    self.callbacks[device_guid][mode] = {}

                key = event.callbackKey
                if key not in self.callbacks[device_guid][mode]:
                    self.callbacks[device_guid][mode][key] = []
                    self.callback_key_map[key] = event
                self.callbacks[device_guid][mode][key].append((self._install_plugins(callback), permanent))

    def _matching_event_keys(self, event: Event):
        """gets the list of latched keys for this event"""
        if event.event_type not in (
            InputType.Keyboard,
            InputType.KeyboardLatched,
            InputType.Mouse,
        ):
            # not a keyboard event
            return []
        import gremlin.config
        import gremlin.keyboard

        config = gremlin.config.Configuration()

        # convert mouse events to keyboard event
        if event.event_type == InputType.Mouse:
            from gremlin.ui.keyboard_device import KeyboardDeviceTabWidget

            device_guid = KeyboardDeviceTabWidget.device_guid

            mouse_button = event.identifier
            # convert the mouse button to the virtual scan code we use for mouse events
            keyid = ((mouse_button.value + 0x1000, False), 0)
            verbose = config.verbose_mode_mouse_input and config.verbose_mode_inputs
            if verbose:
                syslog.info(f"matching mouse event {event.identifier} to {gremlin.keyboard.KeyMap.keyid_tostring(keyid)}")
        else:
            # keyboard event
            verbose = config.verbose_mode_keyboard and config.verbose_mode_inputs
            device_guid = event.device_guid
            # index = event.virtual_code if event.virtual_code > 0 else event.identifier  # this is (scan_code, is_extended)
            keyid = gremlin.keyboard.KeyMap.translate(event.identifier)
            if verbose:
                syslog.info(f"matching key event {event.identifier} to {gremlin.keyboard.KeyMap.keyid_tostring(keyid)}")

        # event_key = Key(scan_code = identifier[0], is_extended = identifier[1], is_mouse = is_mouse, virtual_code= virtual_code)
        input_items = []

        if device_guid in self.latched_events and self.runtime_mode in self.latched_events[event.device_guid]:
            # print (f"found guid: {device_guid}")
            data = self.latched_events[event.device_guid][self.runtime_mode]
            matching_keys = []
            # ensure index is the correct format
            # (a, b), c = keyid
            # # if a == 0x1000 + 2:
            # #     pass
            if keyid in data:
                # print ("found identifier")
                matching_keys = data[keyid]

            if not matching_keys:
                index_ex = (keyid[0], not keyid[1])
                if index_ex in data:
                    matching_keys = data[index_ex]

            input_items = list(matching_keys)

            if verbose:
                syslog.info(f"KEY: found {len(input_items)} matching items")
            return input_items

        return []

    def build_event_lookup(self, inheritance_tree):
        """Builds the lookup table linking event to callback.

        This takes mode inheritance into account.

        :param inheritance_tree the tree of parent and children in the
                inheritance structure
        """
        # Propagate events from parent to children if the children lack
        # handlers for the available events
        with self._lock:
            callbacks_list = [self.callbacks, self.latched_callbacks, self.latched_events]

            # build the inheritance modes
            node = inheritance_tree
            if node.name:
                parent = node.name
                children = [n.name for n in node.children]

                # Each device is treated separately
                for callback_items in callbacks_list:
                    for device_guid in callback_items:
                        # Only attempt to copy handlers if we have any available in
                        # the parent mode
                        if parent in callback_items[device_guid]:
                            device_cb = callback_items[device_guid]
                            parent_cb = device_cb[parent]
                            # Copy the handlers into each child mode, unless they
                            # have their own handlers already defined
                            for child in children:
                                if child not in device_cb:
                                    device_cb[child] = {}
                                for event, callbacks in parent_cb.items():
                                    if isinstance(event, gremlin.event_handler.Event):
                                        key = event.callbackKey
                                    else:
                                        key = event
                                    if key not in device_cb[child]:
                                        device_cb[child][key] = callbacks

            # Recurse until we've dealt with all modes
            for child in node.children:
                self.build_event_lookup(child)

    def change_profile(self, new_profile):
        """requests a profile load"""
        if new_profile != gremlin.shared_state.current_profile:
            self.profile_change.emit(new_profile)

    def set_mode(self, new_mode):
        """sets the edit or runtime mode based on the state"""
        assert new_mode, "Mode cannot be blank"
        if gremlin.shared_state.is_running:
            gremlin.shared_state.runtime_mode = new_mode
        else:
            gremlin.shared_state.edit_mode = new_mode

    def set_runtime_mode(self, new_mode):
        """sets the active runtime mode"""
        assert new_mode, "Mode cannot be blank"
        gremlin.shared_state.runtime_mode = new_mode
        el = EventListener()
        el.update_mode_status_bar.emit(new_mode)

    def set_edit_mode(self, new_mode):
        """sets the active edit mode"""
        assert new_mode, "Mode cannot be blank"
        gremlin.shared_state.edit_mode = new_mode
        el = EventListener()
        el.update_mode_status_bar.emit(new_mode)

    @QtCore.Slot(str)
    def _update_mode_change(self, mode):
        config = gremlin.config.Configuration()
        if config.tts_mode_switch_enabled:
            # output verbal notification if requested
            data = self._last_tts_data
            profile = gremlin.shared_state.current_profile
            if data.mode is None or data.profile is None or data.mode != mode or data.profile != profile:
                self._last_tts_data.mode = mode
                self._last_tts_data.profile = profile
                tts = gremlin.tts.TextToSpeech()
                rate = gremlin.config.Configuration().initial_load_rate_tts
                tts.speak(f"New mode {mode}", rate)  # default rate is 100

    def TTSNotify(self, text):
        """outputs a notification only if TTS notifications are enabled and the profile/mode is different from the last message issued"""
        config = gremlin.config.Configuration()
        if config.tts_mode_switch_enabled:
            data = self._last_tts_data
            profile = gremlin.shared_state.current_profile
            mode = gremlin.shared_state.current_mode
            if data.mode is None or data.profile is None or data.mode != mode or data.profile != profile:
                self._last_tts_data.mode = mode
                self._last_tts_data.profile = profile
                rate = config.initial_load_rate_tts
                tts = gremlin.tts.TextToSpeech()
                tts.speak(text, rate)  # default rate is 100

    def registerModeChangeHook(self, id: str, callback):
        """adds a callback hook for mode changes"""
        self._mode_change_hooks[id] = callback

    def unregisterModeChangeHook(self, id: str):
        """removes a change mode callback hook"""
        if id in self._mode_change_hooks:
            del self._mode_change_hooks[id]

    def ModeChangeAllowed(self) -> bool:
        """true if a mode change is not suspended"""
        return self._mode_change_allowed()

    def ModeChangeSuspended(self) -> bool:
        """true if a mode change is suspended"""
        return not self._mode_change_allowed()

    def _mode_change_allowed(self) -> bool:
        """checks if a mode change is allowed right now"""
        if self._mode_change_hooks:
            for id, callback in self._mode_change_hooks.copy().items():
                result = callback(id)
                if not result:
                    return False
            return True
        return True

    def queueModeChange(self, new_mode: str, args: tuple):
        """Queue a mode change while the current profile accepts requests."""
        with self._lock:
            if not self._mode_timers.active:
                return
            wake = not self._change_mode_queue
            self._change_mode_queue.append((new_mode, args))
        if wake:
            self._mode_change_queued.emit()

    @QtCore.Slot()
    def _drain_mode_queue(self):
        """Dispatch deferred mode changes on the same event loop as Stop."""
        with self._lock:
            activation = self._mode_timers.activation
            if self._mode_queue_dispatching or activation is None or not self._change_mode_queue:
                return
        self._mode_queue_dispatching = True
        try:
            if not self.ModeChangeAllowed():
                return
            with self._lock:
                if self._mode_timers.activation is not activation or not self._change_mode_queue:
                    return
                new_mode, args = self._change_mode_queue.popleft()
                self._change_mode_queue.clear()
            if new_mode != self.current_mode:
                self._change_mode(new_mode, args)
        finally:
            self._mode_queue_dispatching = False
            with self._lock:
                pending = self._mode_timers.active and bool(self._change_mode_queue)
            if pending:
                self._mode_queue_timer.start(10)

    def change_mode(self, new_mode, emit=True, force_update=False, tts=True, validate=True, *, startup=False):
        args = (emit, force_update, tts, validate)
        if startup:
            # Complete the initial mode setup before the profile start returns.
            self._change_mode(new_mode, args, startup=True)
        elif gremlin.shared_state.is_running and self._mode_queue_enabled:
            # runtime - queue the request based on options
            self.queueModeChange(new_mode, args)
        else:
            # do not queue the request
            self._change_mode(new_mode, args)

    def registerModeChangeCallback(self, callback: Callable[[str, str], bool]):
        """registers a mode change callback"""
        if callback not in self._mode_change_callbacks:
            self._mode_change_callbacks.append(callback)

    def unregisterModeChangeCallback(self, callback: Callable[[str, str], bool]):
        """removes a registered mode change callback"""
        if callback in self._mode_change_callbacks:
            self._mode_change_callbacks.remove(callback)

    def clearModeChangeCallbacks(self):
        """clears all mode change callbacks"""
        self._mode_change_callbacks.clear()

    def _update_mode_selectors(self, mode: str):
        """updates UI drop downs"""

        # if not is_running:
        # check the UI is updated to the correct mode
        el = EventListener()
        verbose = gremlin.config.Configuration().verbose_mode_ui
        if verbose:
            syslog.info(f"Mode: update selector to: [{mode}]")
        el.edit_mode_ui_update.emit(mode)

    def _change_mode(self, new_mode: str, args: tuple | None = None, *, startup=False):
        """Changes the GremlinEx currently active mode.

        :param new_mode: the new mode to use
        :param emit: enables signal
        :param force_update: forces a mode change even if already in the mode
        :param validate: validates change mode, set to false to remove validation
        """

        import gremlin.ui.mode_device

        emit, force_update, _tts, validate = args

        is_running = gremlin.shared_state.is_running
        activation = self._mode_timers.activation if is_running else None
        if is_running and activation is None:
            return

        config = gremlin.config.Configuration()
        verbose = config.verbose_mode_ui or config.verbose_mode_mode
        verbose_detail = verbose and config.verbose_mode_detailed
        current_profile = gremlin.shared_state.current_profile

        if verbose_detail:
            if is_running:
                syslog.info(
                    f"CHANGE MODE: (runtime) change mode to [{new_mode}] requested - active mode: [{gremlin.shared_state.runtime_mode}]  current mode: [{gremlin.shared_state.current_mode}] profile '{current_profile.name}'"
                )
            else:
                syslog.info(
                    f"CHANGE MODE: (edit time) change mode to [{new_mode}] requested - active mode: [{gremlin.shared_state.runtime_mode}]  current mode: [{gremlin.shared_state.current_mode}] profile '{current_profile.name}'"
                )

        try:
            if new_mode == self.current_mode and not force_update:
                # already in this mode
                return

            # run through mode change callbacks
            if is_running and self._mode_change_callbacks:
                for callback in self._mode_change_callbacks:
                    if not callback(new_mode, self.current_mode):
                        if verbose:
                            syslog.info(f"CHANGE MODE: (runtime): ignore request to change to mode [{new_mode}]: validation callback failed")
                        return

            try:
                el = EventListener()
                el.push_input_selection()

                # find the mode in the profile
                mode_exists = current_profile.modeExists(new_mode)

                if not mode_exists:
                    for device in self.callbacks.values():
                        if new_mode in device:
                            mode_exists = True

                if not mode_exists:
                    for device in self.osc_callbacks.values():
                        if new_mode in device:
                            mode_exists = True

                if not mode_exists:
                    for device in self.streamdeck_callbacks.values():
                        if new_mode in device:
                            mode_exists = True

                if not mode_exists:
                    for device in self.overlay_callbacks.values():
                        if new_mode in device:
                            mode_exists = True

                if not mode_exists:
                    for device in self.midi_callbacks.values():
                        if new_mode in device:
                            mode_exists = True

                if not mode_exists:
                    for device in self.latched_callbacks.values():
                        if new_mode in device:
                            mode_exists = True

                if not mode_exists:
                    # import gremlin.config
                    # verbose = gremlin.config.Configuration().verbose
                    # if verbose:
                    syslog.warning(
                        f"CHANGE MODE: Mode Change Error: The mode \"{new_mode}\" does not exist or has no associated callbacks - profile '{current_profile.name}'"
                    )
                    syslog.warning("\tValid profile modes:")
                    current_profile.dumpModeTree("\t\t")
                    return

                if is_running:
                    # runtime event (prevents UI from reloading)
                    # if verbose:
                    # 	syslog.info(f"EVENT: (runtime) change mode to [{new_mode}] requested - active mode: [{gremlin.shared_state.runtime_mode}]  current mode: [{gremlin.shared_state.current_mode}] profile '{current_profile.name}'")

                    if self.runtime_mode != new_mode or force_update:
                        import gremlin.shared_state

                        device_guid = gremlin.shared_state.mode_tab_guid
                        mode_enter = gremlin.ui.mode_device.ModeInputModeType.ModeEnter
                        mode_exit = gremlin.ui.mode_device.ModeInputModeType.ModeExit
                        delay = 0.250  # delay in seconds between press/release events for mode control change

                        # fire off any mode changes
                        event_old_mode_exit_pressed = Event(
                            InputType.ModeControl,
                            identifier=mode_exit,
                            device_guid=device_guid,
                            is_pressed=True,
                            mode=self.runtime_mode,
                            override_input_type=InputType.JoystickButton,
                        )
                        event_old_mode_exit_released = Event(
                            InputType.ModeControl,
                            identifier=mode_exit,
                            device_guid=device_guid,
                            is_pressed=False,
                            mode=self.runtime_mode,
                            override_input_type=InputType.JoystickButton,
                        )

                        event_new_mode_enter_pressed = Event(
                            InputType.ModeControl,
                            identifier=mode_enter,
                            device_guid=device_guid,
                            is_pressed=True,
                            mode=new_mode,
                            override_input_type=InputType.JoystickButton,
                        )
                        event_new_mode_enter_released = Event(
                            InputType.ModeControl,
                            identifier=mode_enter,
                            device_guid=device_guid,
                            is_pressed=False,
                            mode=new_mode,
                            override_input_type=InputType.JoystickButton,
                        )

                        # fire mode change control for mode exit (press + release)
                        m1_list, f1_list = self.execute_event(event_old_mode_exit_pressed)
                        if self._mode_timers.activation is not activation:
                            return
                        if m1_list or f1_list:
                            # callback = self._create_change_mode_callback(event_old_mode_exit_pressed, m1_list, f1_list)
                            # mode_exit_press = Timer(delay, callback)
                            # mode_exit_press.start()

                            callback = self._create_change_mode_callback(event_old_mode_exit_released, m1_list, f1_list)
                            self._mode_timers.schedule(delay, callback)

                        # CHANGE THE MODE

                        if validate:
                            result = self.runModeValidator(new_mode)
                            if not result:
                                syslog.warning(
                                    f"CHANGE MODE: {current_profile.name} - mode change request to {new_mode} not authorized by a module - request ignored"
                                )
                                return

                        if self._mode_timers.activation is not activation:
                            return
                        self.previous_runtime_mode = self.runtime_mode
                        gremlin.shared_state.runtime_mode = new_mode
                        # remember the last mode for this profile

                        self.previous_runtime_mode = self.runtime_mode
                        self.runtime_mode = new_mode
                        if verbose:
                            syslog.info(f"CHANGE MODE: [{current_profile.name}] - Runtime Mode switch to: {new_mode}")
                        if emit:
                            if startup:
                                import gremlin.remote

                                with gremlin.remote.remote_control.collect_startup_commands():
                                    el.runtime_mode_changed.emit(new_mode)
                            else:
                                el.runtime_mode_changed.emit(new_mode)
                            el.update_mode_status_bar.emit(new_mode)

                        if self._mode_timers.activation is not activation:
                            return

                        # fire mode change for mode enter (press + release)
                        m2_list, f2_list = self.execute_event(event_new_mode_enter_pressed)
                        if self._mode_timers.activation is activation and (m2_list or f2_list):
                            # callback = self._create_change_mode_callback(event_new_mode_enter_pressed, m2_list, f2_list)
                            # mode_enter_press = Timer(delay, callback)
                            # mode_enter_press.start()

                            callback = self._create_change_mode_callback(event_new_mode_enter_released, m2_list, f2_list)
                            self._mode_timers.schedule(delay, callback)

                else:
                    # non-runtime
                    assert new_mode, "new mode cannot be blank"
                    if self.edit_mode != new_mode or force_update:
                        gremlin.config.Configuration().set_profile_last_edit_mode(new_mode)
                        gremlin.shared_state.edit_mode = new_mode
                        self.edit_mode = new_mode
                        if verbose:
                            syslog.info(f"Profile: {current_profile.name} - Design time Mode switch to: {new_mode}")
                        if emit:
                            el.edit_mode_changed.emit(self.edit_mode)

                # update the status bar
                self.mode_status_update.emit()

                # update the selection
                device_guid, input_type, input_id = gremlin.config.Configuration().get_last_input()
                if input_type and input_id:
                    el.select_input.emit(device_guid, input_type, input_id, False, True, False, None)

                # fire the UI update on change mode
                el.update_input_state.emit(device_guid)  # force a UI widget status update
            finally:
                el.pop_input_selection()

        finally:
            # sync visual selectors
            self._update_mode_selectors(self.current_mode)

    def _create_change_mode_callback(self, event, m_list, f_list):
        """gets a return callback for mode changes"""

        def execute():
            if self._mode_timers.active:
                self._execute_callbacks(event, m_list, f_list)

        return execute

    def resume(self):
        """Resumes the processing of callbacks."""
        self.process_callbacks = True
        self.is_active.emit(self.process_callbacks)

    def pause(self):
        """Stops the processing of callbacks."""
        self.process_callbacks = False
        self.is_active.emit(self.process_callbacks)

    def toggle_active(self):
        """Toggles the processing of callbacks on or off."""
        self.process_callbacks = not self.process_callbacks
        self.is_active.emit(self.process_callbacks)

    @staticmethod
    def _plugin_trigger_key(event):
        if event.event_type in (InputType.OpenSoundControl, InputType.Midi):
            identifier = getattr(event.identifier, "message_key", event.identifier)
            return (event.device_guid, event.event_type, identifier)
        return event.callbackKey

    def add_plugin_trigger(self, event, callback, mode=None):
        """Register a press callback alongside the normal mode-specific mappings."""
        trigger_key = self._plugin_trigger_key(event)
        extra_keys = (event.extra_data or {}).get("plugin_chord_keys", ())
        if not extra_keys:
            self._plugin_triggers.setdefault(trigger_key, []).append((mode, callback, ()))
            return

        device_guid, input_type, primary_key, _ = trigger_key
        chord = (primary_key, *extra_keys)
        for scan_code, extended in chord:
            key_id = (scan_code, extended)
            required = tuple(member for member in chord if member != key_id)
            self._plugin_triggers.setdefault((device_guid, input_type, key_id, int(extended)), []).append(
                (mode, callback, required)
            )

    def add_plugin_osc_trigger(self, address, callback, mode=None):
        """Register an internal input on the same OSC stream as device mappings."""
        with self._plugin_osc_lock:
            self._plugin_osc_triggers.setdefault(address, []).append((mode, callback, ()))

    @execution_guard.boundary
    def dispatch_plugin_osc(self, address, args):
        """Handle a plugin's OSC press and release packets."""
        if not self._plugin_osc_triggers or len(args) != 1 or type(args[0]) not in (int, float) or args[0] not in (0, 1):
            return
        with self._plugin_osc_lock:
            triggers = tuple(self._plugin_osc_triggers.get(address, ()))
            if not triggers:
                return
            if args[0] == 0:
                self._plugin_osc_pressed_until.pop(address, None)
                return
            now = time.monotonic()
            if now < self._plugin_osc_pressed_until.get(address, 0):
                return
            # Re-arm after a standard pulse even if the release packet was lost.
            self._plugin_osc_pressed_until[address] = now + OSC_TRIGGER_PULSE_MS / 1000
        if self.process_callbacks:
            event = Event(
                event_type=InputType.OpenSoundControl, device_guid=gremlin.shared_state.osc_tab_guid,
                identifier=address, is_pressed=True, value=1, source=EventSourceType.OSC,
            )
            execution_guard.checkpoint(event=event)
            self._execute_plugin_triggers(event, triggers)

    def _execute_plugin_triggers(self, event, triggers):
        for mode, callback, required in triggers:
            if required and not all((event.data or {}).get(key_id) for key_id in required):
                continue
            if mode:
                candidates = self._mode_lookup_chain(event)
                profile = gremlin.shared_state.current_profile
                if mode not in candidates and (
                    profile is None or not any(mode in profile.get_mode_ancestors(candidate) for candidate in candidates)
                ):
                    continue
            try:
                callback()
            except execution_guard.ExecutionAborted:
                raise
            except Exception:
                syslog.exception("User plugin trigger failed")

    def clear(self):
        """Removes all attached callbacks."""
        self.plugin_session = object()
        self._plugin_triggers.clear()
        with self._plugin_osc_lock:
            self._plugin_osc_triggers.clear()
            self._plugin_osc_pressed_until.clear()
        self.callbacks = {}
        self.callback_key_map.clear()
        self.latched_callbacks = {}
        self.latched_keyboard_key_map = {}
        self.midi_callbacks = {}
        self.osc_callbacks = {}
        self.streamdeck_callbacks = {}
        self.overlay_callbacks = {}
        self.state_callbacks = {}

    @execution_guard.boundary(aborted_result=(None, None))
    def execute_event(self, event: Event, skip_execute=False):
        """main execution (runtime) event handler - queues trigger callbacks on event input

        :param event: the event to run callbacks for
        :param skip_execute: optional, prevents callback execution if they are executed another way
        :returns: tuple list of callbacks

        """

        import gremlin.config
        import gremlin.execution_graph
        import gremlin.keyboard

        config = gremlin.config.Configuration()
        verbose = config.verbose_mode_inputs or config.verbose_mode_exec
        # verbose_detailed = verbose and config.verbose_mode_extra
        # verbose = True

        execution_guard.checkpoint(event=event)
        self.registry.update(event)  # record the event
        if self._plugin_triggers and self.process_callbacks and not skip_execute and event.is_pressed:
            self._execute_plugin_triggers(event, self._plugin_triggers.get(self._plugin_trigger_key(event), ()))

        direct = []
        if self.process_callbacks and event.event_type in (
            InputType.Keyboard, InputType.KeyboardLatched, InputType.Mouse,
            InputType.OpenSoundControl, InputType.Midi,
            InputType.StreamDeck, InputType.OverlayButton,
        ) and not (event.event_type == InputType.Midi and getattr(event, "override_input_type", None) is not None):
            direct = self.execute_direct_momentary_event(event, skip_execute)

        input_item: gremlin.input_item.InputItem = None
        callback: Callable = None

        # if event.event_type in (InputType.Keyboard, InputType.KeyboardLatched, InputType.Mouse):
        #     pass

        mode = event.mode if event.mode else self.runtime_mode
        items = self._matching_input_item(mode, event)
        if not isinstance(items, list):
            items = [items] if items else []

        if items:
            matching_callbacks = []
            matching_functors = direct
            for data in items:
                callback = None
                latched_key = None
                if isinstance(data, LatchedCallbackData):
                    if not self.process_callbacks and not data.permanent:
                        continue
                    if verbose:
                        syslog.info(f"Latched callback data found: {data}")
                    input_item, callback = data.input_item, data.callback
                    latched_key = data.key
                    action_data = data.action_data
                    if action_data:
                        if event.extra_data is None:
                            event.extra_data = {}
                        event.extra_data["action_data"] = action_data

                else:
                    input_item = data

                m_list, f_list = self._execute_event(event, input_item, skip_execute=skip_execute, callback=callback, latched_key=latched_key)
                matching_callbacks.extend(m_list or [])
                matching_functors.extend(f_list or [])

            return matching_callbacks, matching_functors
        else:
            if not direct:
                return self._execute_event(event, None, skip_execute=skip_execute)
            callbacks, functors = self._execute_event(event, None, skip_execute=skip_execute)
            return callbacks or [], direct + (functors or [])

    @execution_guard.boundary(aborted_result=())
    def execute_direct_momentary_event(self, event, skip_execute=False):
        """Dispatch a held-input latch without routing it through the primary axis container."""
        if not self.process_callbacks or event.is_axis:
            return []
        functors = [
            functor for functor in self._matching_functors(event)
            if getattr(functor, "direct_momentary_latch", False)
        ]
        if functors and not skip_execute:
            self._execute_callbacks(event, [], functors)
        return functors

    def _execute_event(self, event: Event, input_item=None, skip_execute=False, callback: Callable | None = None, latched_key=None):
        """main execution (runtime) event handler - queues trigger callbacks on event input

        :param event: the event to run callbacks for
        :param skip_execute: optional, prevents callback execution if they are executed another way
        :returns: tuple list of callbacks

        """

        import gremlin.config
        import gremlin.execution_graph
        import gremlin.keyboard

        config = gremlin.config.Configuration()
        verbose = config.verbose_mode_inputs or config.verbose_mode_exec
        verbose_detailed = verbose and config.verbose_mode_extra
        # verbose = True

        self.registry.update(event)  # record the event

        try:
            # mode to act on
            mode = event.mode if event.mode else self.runtime_mode

            if verbose and event.event_type != InputType.JoystickAxis:
                syslog.info(f"EVENT EXECUTE: process event - mode [{mode}] event: {event!s}")

            # list of callbacks
            m_list = []
            f_list = []
            v_list = []

            if verbose:
                syslog.info(
                    f"EVENT: Matching input items: {input_item.display_name if input_item else 'None'}  callback found: [{'Yes' if callback else 'No'}]  event: {event!s}"
                )

            if input_item is None:
                # m76T185: secondary axes used only as merge latches often have no
                # native mapping. Still run latched functors for joystick events.
                if event.event_type in (
                    InputType.JoystickAxis,
                    InputType.JoystickButton,
                    InputType.JoystickHat,
                    InputType.StarCitizen,
                ):
                    f_list = self._matching_functors(event)
                    if f_list:
                        if not skip_execute:
                            self._execute_callbacks(event, [], f_list)
                        return [], f_list
                # States are registered in state_callbacks (by message_key), not only
                # input_item_map. Do not drop the event when the map lookup misses —
                # that silently blocked Map to Stream Deck / other state mappings.
                if event.event_type == InputType.State:
                    m_list = self._matching_state_callbacks(event)
                    if m_list:
                        if verbose:
                            syslog.info(
                                f"EVENT: [STATE] input_item_map miss; running "
                                f"{len(m_list)} state callback(s) for "
                                f"{getattr(event.identifier, 'message_key', event.identifier)}"
                            )
                        if not skip_execute:
                            self._execute_callbacks(event, m_list, [])
                        return m_list, []
                if verbose:
                    syslog.info(f"Event: input not registered {event!s}")
                return None, None

            if not input_item.enabled:
                # input item registered but not enabled - ignore inputs that aren't registered or could not be found (latched keys for example)
                if verbose:
                    syslog.info(f"Event: input disabled {event!s}")
                return None, None

            # filter latched keyboard or mouse events - this section looks for concurrent key/mouse inputs and triggers the registered callbacks
            # if a match is found - the key order does not matter
            if event.event_type in (
                InputType.Keyboard,
                InputType.KeyboardLatched,
                InputType.Mouse,
            ):
                el = EventListener()

                def key_id(key):
                    """Normalize event, chord and state identities to physical pairs."""
                    if isinstance(key, gremlin.keyboard.Key):
                        return key.index_tuple()
                    if isinstance(key, gremlin.types.MouseButton):
                        mouse_key = gremlin.keyboard.Key()
                        mouse_key.mouse_button = key
                        return mouse_key.index_tuple()
                    scan_code, extended = key
                    return scan_code, extended

                # event.data is authoritative for keyboard state. Also accept an
                # iterable containing only the currently held physical key pairs.
                state_data = event.data if event.data is not None else {}
                if isinstance(state_data, dict):
                    data = {key_id(key): bool(pressed) for key, pressed in state_data.items()}
                else:
                    data = {key_id(key): True for key in state_data}
                pressed_keys = {key for key, pressed in data.items() if pressed}

                def key_matches(left, right):
                    """Preserve reverse-translated keyboard identities when matching."""
                    if left == right:
                        return True
                    return gremlin.keyboard.KeyMap.reverse_translate(left) == right or gremlin.keyboard.KeyMap.reverse_translate(right) == left

                def keyPressed(key: gremlin.keyboard.Key):
                    """Check this chord member against the event's held-key snapshot."""
                    index = key_id(key)
                    # Explicit False states must not be replaced by live listener
                    # state. Mouse state falls back only if absent from the event.
                    if index in data:
                        return index in pressed_keys
                    reverse_index = gremlin.keyboard.KeyMap.reverse_translate(index)
                    if reverse_index in data:
                        return reverse_index in pressed_keys
                    if key.is_mouse:
                        return el.get_key_state(key)
                    return False

                config = gremlin.config.Configuration()

                latched_inputs = [latched_key] if latched_key is not None else input_item.getLatchedInputIds()
                if verbose:
                    syslog.info(f"Found {len(latched_inputs)} latched inputs for input item: {input_item.display_name}")
                    for index, latched_input in enumerate(latched_inputs):
                        syslog.info(f"\t[{index}]: {latched_input}")

                if not event.extra_data:
                    # ensure additional data passed on in the event exists
                    event.extra_data = {}

                if verbose:
                    syslog.info(f"process keyboard event: {event}")
                    syslog.info("\tKeyboard state data:")
                    keys = list(data.keys())
                    for key in keys:
                        syslog.info(f"\t\t{gremlin.keyboard.KeyMap.keyid_tostring(key)} {data[key]}")

                # match keys
                event_key = key_id(event.identifier)  # physical key that changed

                latched_map = {}

                # see if matching the input item
                for input_id in latched_inputs:
                    if not isinstance(input_id, gremlin.keyboard.Key):
                        continue

                    latch_found = False
                    latched_keys = input_id.getKeys()
                    # Any member can complete the chord, regardless of press order.
                    # An unrelated event must not trigger or release a held chord.
                    if not any(key_matches(event_key, key_id(key)) for key in latched_keys):
                        continue
                    m_list = []
                    f_list = []

                    if event.extra_data is None:
                        event.extra_data = {}
                    event.extra_data["input_item"] = input_item
                    event.extra_data["latched_key"] = input_id  # key sequence that triggered the callback
                    event.extra_data["override_input_type"] = InputType.JoystickButton

                    if latched_keys:
                        # match on input key sequence first
                        if verbose:
                            syslog.info(f"Input item has latched keys: {latched_keys}")
                            for index, key in enumerate(latched_keys):
                                syslog.info(f"\t[{index}]: {key.name} pressed: {keyPressed(key)}")

                        # process release events if any
                        if not event.is_pressed:
                            # Releasing any member ends this registered chord.
                            latch_key = input_id
                            r_list = self._keyboard_callback_map.pop(latch_key, [])
                            if r_list:
                                if not skip_execute:
                                    self._trigger_callbacks(r_list, event)
                                return r_list, f_list
                            continue

                        is_latched = all(keyPressed(key) for key in latched_keys)
                        if is_latched:
                            latch_found = True
                            latch_key = input_id
                            if callback:
                                # already have a callback
                                m_list = [callback]
                            else:
                                # get callbacks for that input item
                                m_list = self._matching_latched_callbacks(event, latch_key, input_item=input_item)

                            # check voice latching if latching on keyboard
                            if config.startup_voice_enabled:
                                v_list = self._matching_voice_callbacks(event, latch_key, input_item)
                                if v_list:
                                    m_list.extend(v_list)

                            if m_list:
                                # Multiple containers on one chord register separate
                                # callbacks. Retain all of them for the first release.
                                release_callbacks = self._keyboard_callback_map.setdefault(latch_key, [])
                                for registered_callback in m_list:
                                    if not any(saved is registered_callback for saved in release_callbacks):
                                        release_callbacks.append(registered_callback)

                                if verbose:
                                    trigger_line = "***** TRIGGER KEY INPUT PRESS " + "*" * 30
                                    syslog.info(trigger_line)
                                    syslog.info(f"\tmode: [{mode}] Found latched key: Check key {latch_key.name} callbacks: {len(m_list)} event: {event} ")
                                    syslog.info(trigger_line)
                                if not skip_execute:
                                    self._trigger_callbacks(m_list, event)
                                if verbose:
                                    syslog.info(f"\tSaving matching callbacks for latched key: {latch_key.name}")
                                return m_list, f_list

                    if not latch_found:
                        if verbose:
                            syslog.info("No latched keys found for this event")
                        continue

                    if latch_found and latched_map:
                        for latch_key, callbacks in latched_map.items():
                            if verbose:
                                trigger_line = "***** TRIGGER KEY INPUT PRESS " + "*" * 30
                                syslog.info(trigger_line)
                                syslog.info(f"\tmode: [{mode}] Found latched key: Check key {latch_key.name} callbacks: {len(callbacks)} event: {event}")
                                syslog.info(trigger_line)

                            self._trigger_callbacks(callbacks, event)
                            if verbose:
                                syslog.info(f"\tSaving matching callbacks for latched key: {latch_key.name}")
                            self._keyboard_callback_map[latch_key] = callbacks  # save the matching callbacks for the latched key for release

                        return

                    else:
                        if verbose:
                            syslog.info("No matching events")
                    return None, None

            elif event.event_type == InputType.Midi:
                m_list = self._matching_midi_callbacks(event)
                if verbose_detailed and not (m_list or f_list):
                    syslog.info(f"EVENT: [MIDI] no matching inputs for {event.identifier.message_key!s} mode: {self.runtime_mode}")

            elif event.event_type == InputType.OpenSoundControl:
                m_list = self._matching_osc_callbacks(event)
                if verbose_detailed and not (m_list or f_list):
                    syslog.info(f"EVENT: [OSC] no matching inputs for {event.identifier.message_key} mode: {self.runtime_mode}")
            elif event.event_type == InputType.StreamDeck:
                m_list = self._matching_streamdeck_callbacks(event)
                f_list = [functor for functor in self._matching_functors(event) if not getattr(functor, "direct_momentary_latch", False)]
                if verbose_detailed and not (m_list or f_list):
                    key = event.identifier.message_key if hasattr(event.identifier, "message_key") else str(event.identifier)
                    syslog.info(f"EVENT: [StreamDeck] no matching inputs for {key} mode: {self.runtime_mode}")
                elif verbose and (m_list or f_list):
                    key = event.identifier.message_key if hasattr(event.identifier, "message_key") else str(event.identifier)
                    syslog.info(f"EVENT: [StreamDeck] found callbacks for {key} mode: {self.runtime_mode} m: {len(m_list)} f: {len(f_list)}")
            elif event.event_type == InputType.OverlayButton:
                m_list = self._matching_overlay_callbacks(event)
                f_list = [functor for functor in self._matching_functors(event) if not getattr(functor, "direct_momentary_latch", False)]
                if verbose_detailed and not (m_list or f_list):
                    key = event.identifier.message_key if hasattr(event.identifier, "message_key") else str(event.identifier)
                    syslog.info(f"EVENT: [Overlay] no matching inputs for {key} mode: {self.runtime_mode}")
            elif event.event_type == InputType.State:
                m_list = self._matching_state_callbacks(event)
                if verbose_detailed and not (m_list or f_list):
                    syslog.info(f"EVENT: [STATE] no matching inputs for {event.identifier.message_key} mode: {self.runtime_mode}")
            elif event.event_type == InputType.JoystickAxis:
                m_list = self._matching_callbacks(event, input_item)
                f_list = self._matching_functors(event)
                if verbose_detailed and not (m_list or f_list):
                    syslog.info(f"EVENT: [Joystick] no matching inputs for {event.identifier!s} mode: {self.runtime_mode}")
            elif event.event_type in (
                InputType.JoystickButton,
                InputType.JoystickHat,
                InputType.OctaviIfr1,
                InputType.ModeControl,
                InputType.StarCitizen,
            ):
                if verbose:
                    syslog.info(f"EVENT: [Joystick] processing input item: {input_item.display_name}")

                if callback:
                    # already have a callback
                    m_list = [callback]
                else:
                    m_list = self._matching_callbacks(event, input_item)
                # A mapped button can also be a reverse input for another action.
                f_list = self._matching_functors(event)

                if not (m_list or f_list):
                    if verbose_detailed:
                        syslog.info(f"EVENT: [Joystick] no matching inputs for {event.identifier!s} mode: {self.runtime_mode}")
                else:
                    if verbose:
                        syslog.info(f"EVENT: [Joystick] found callbacks for {event.identifier!s} mode: {self.runtime_mode}  m: {len(m_list)} f: {len(f_list)}")
                # if verbose_detailed and not (m_list or f_list): syslog.info(f"EVENT: [Joystick] no matching inputs for {str(event.identifier)} mode: {self.runtime_mode}")
            else:
                # other inputs including control inputs
                if callback:
                    # already have a callback
                    m_list = [callback]
                else:
                    m_list = self._matching_callbacks(event, input_item)

                if not m_list:
                    f_list = self._matching_functors(event)

                if verbose_detailed and not (m_list or f_list):
                    syslog.info(f"EVENT: [Generic] no matching inputs for {event.identifier!s} mode: {self.runtime_mode}")

            # check for matching voice recognition trigger
            if config.startup_voice_enabled and not v_list:
                v_list = self._matching_voice_callbacks(event, None, input_item)
                if v_list:
                    m_list.extend(v_list)

            if not skip_execute and (m_list or f_list):
                # self._queue_add(event, m_list, f_list)
                self._execute_callbacks(event, m_list, f_list)

            return m_list, f_list
        except execution_guard.ExecutionAborted:
            raise
        except Exception as err:
            execution_guard.checkpoint()
            syslog.error(f"EVENT EXECUTE: error: {err}\n{traceback.format_exc()}")
        finally:
            pass

    def _trigger_callbacks(self, callbacks, event):
        """trigger regular callbacks"""
        # verbose = gremlin.config.Configuration().verbose'
        # if event.event_type == InputType.State and event.is_pressed == False:
        # 	pass
        for cb in callbacks:
            execution_guard.checkpoint(event=event)
            try:
                # if verbose:
                # 	syslog.info(f"CALLBACK: execute start")
                cb(event)
                # if verbose:
                # 	syslog.info(f"CALLBACK: execute done")
            except execution_guard.ExecutionAborted:
                raise
            except Exception as ex:
                execution_guard.checkpoint()
                syslog.error(f"CALLBACK: error {ex}")
                tb_msg = traceback.format_exc()
                syslog.error(tb_msg)
            execution_guard.checkpoint()

    def _trigger_functor_callbacks(self, functors, event: Event):
        """trigger functor callbacks"""
        # verbose = gremlin.config.Configuration().verbose'
        import gremlin.actions

        for functor in functors:
            execution_guard.checkpoint(event=event, functor=functor)
            try:
                value = gremlin.actions.Value(event.value, is_pressed=getattr(event, "is_pressed", None))
                if all(node.execute(event, value) for node in getattr(functor, "latched_condition_nodes", ())):
                    functor.process_event(event, value)
            except execution_guard.ExecutionAborted:
                raise
            except Exception as ex:
                execution_guard.checkpoint()
                syslog.error(f"FUNCTOR CALLBACK: error {ex}")
                tb_msg = traceback.format_exc()
                syslog.error(tb_msg)
            execution_guard.checkpoint()

    @execution_guard.boundary
    def _execute_callbacks(self, event, m_list, f_list):
        """triggers callbacks"""
        if getattr(event, "source_input_type", None) == InputType.Loopback:
            from gremlin.ui.loopback import dispatch_context

            with dispatch_context(event):
                if m_list:
                    self._trigger_callbacks(m_list, event)
                if f_list:
                    self._trigger_functor_callbacks(f_list, event)
            return
        if m_list:
            self._trigger_callbacks(m_list, event)

        if f_list:
            # latched
            self._trigger_functor_callbacks(f_list, event)

    def _matching_midi_callbacks(self, event):
        """returns list of callbacks matching the event"""
        callback_list = []
        if event.event_type == InputType.Midi:
            key = event.identifier.message_key
            # if event.identifier.command == gremlin.ui.midi_device.MidiCommandType.SysEx:
            # 		pass
            if event.device_guid in self.midi_callbacks:
                import gremlin.execution_graph

                ec = gremlin.execution_graph.ExecutionContext()  # current execution context
                # search callbacks for mode hierarchy
                callback_list = ec.getCallbacks(self.midi_callbacks[event.device_guid], key, self.runtime_mode)
                # callback_list = self.midi_callbacks[event.device_guid].get(
                # 	self.runtime_mode, {}
                # ).get(key, [])

        # Filter events when the system is paused
        if not self.process_callbacks:
            return [c[0] for c in callback_list if c[1]]
        else:
            return [c[0] for c in callback_list]

    def _matching_osc_callbacks(self, event):
        """returns list of callbacks matching the event"""
        callback_list = []
        if event.event_type == InputType.OpenSoundControl:
            key = event.identifier.message_key
            if event.device_guid in self.osc_callbacks:
                import gremlin.execution_graph

                ec = gremlin.execution_graph.ExecutionContext()  # current execution context
                # search callbacks for mode hierarchy
                callback_list = ec.getCallbacks(self.osc_callbacks[event.device_guid], key, self.runtime_mode)

            config = gremlin.config.Configuration()
            verbose = config.verbose_mode_osc and config.verbose_mode_extra
            if verbose and not callback_list:
                # syslog = logging.getLogger("system")
                syslog.info(f"EVENT: OSC: no callbacks found for key: [{key}] mode: [{self.runtime_mode}]. This is normal if OSC input has no mappings.")

        # Filter events when the system is paused
        if not self.process_callbacks:
            return [c[0] for c in callback_list if c[1]]
        else:
            return [c[0] for c in callback_list]

    def _matching_streamdeck_callbacks(self, event):
        """Returns callbacks for Stream Deck plugin-bridge events (message_key lookup)."""
        callback_list = []
        if event.event_type == InputType.StreamDeck:
            identifier = event.identifier
            key = identifier.message_key if hasattr(identifier, "message_key") else str(identifier)
            if event.device_guid in self.streamdeck_callbacks:
                import gremlin.execution_graph

                ec = gremlin.execution_graph.ExecutionContext()
                callback_list = ec.getCallbacks(self.streamdeck_callbacks[event.device_guid], key, self.runtime_mode)

            config = gremlin.config.Configuration()
            verbose = config.verbose_mode_streamdeck and config.verbose_mode_extra
            if verbose and not callback_list:
                syslog.info(f"EVENT: STREAMDECK: no callbacks for key: [{key}] mode: [{self.runtime_mode}]. Normal if this button has no mappings.")

        if not self.process_callbacks:
            return [c[0] for c in callback_list if c[1]]
        return [c[0] for c in callback_list]

    def _matching_overlay_callbacks(self, event):
        """Returns callbacks for overlay HUD / OCR rule-as-button events (message_key lookup)."""
        callback_list = []
        if event.event_type == InputType.OverlayButton:
            identifier = event.identifier
            key = identifier.message_key if hasattr(identifier, "message_key") else str(identifier)
            if event.device_guid in self.overlay_callbacks:
                import gremlin.execution_graph

                ec = gremlin.execution_graph.ExecutionContext()
                callback_list = ec.getCallbacks(self.overlay_callbacks[event.device_guid], key, event.mode or self.runtime_mode)

        if not self.process_callbacks:
            return [c[0] for c in callback_list if c[1]]
        return [c[0] for c in callback_list]

    def _matching_state_callbacks(self, event):
        """returns list of callbacks matching the event"""
        import gremlin.execution_graph

        callback_list = []
        if event.event_type == InputType.State:
            key = event.identifier.message_key
            if event.device_guid in self.state_callbacks:
                device_cbs = self.state_callbacks[event.device_guid]
                ec = gremlin.execution_graph.ExecutionContext()  # current execution context
                # search callbacks for mode hierarchy
                callback_list = ec.getCallbacks(device_cbs, key, self.runtime_mode)
                # Fallback: states are registered for every profile mode; if the
                # mode tree walk misses (master/runtime mismatch), scan directly.
                if not callback_list:
                    for mode_map in device_cbs.values():
                        if mode_map.get(key):
                            callback_list = mode_map[key]
                            break

            verbose = gremlin.config.Configuration().verbose_mode_state
            if verbose and not callback_list:
                syslog.info(f"STATE: state: [{key}] mode: [{self.runtime_mode}] has no callbacks. This is normal if state has no mappings.")

        # Filter events when the system is paused
        if not self.process_callbacks:
            return [c[0] for c in callback_list if c[1]]
        else:
            return [c[0] for c in callback_list]

    def _mode_lookup_chain(self, event: Event):
        """Return ordered mode candidates including inherited parents for the event."""
        extra = event.extra_data or {}
        mode_key = (
            id(gremlin.shared_state.current_profile),
            event.mode if event.mode else self.runtime_mode,
            extra.get("mode"),
            extra.get("target_mode"),
        )

        with self._mode_lookup_cache_lock:
            cached = self._mode_lookup_cache.get(mode_key)
            if cached is not None:
                return cached

        mode_list = []
        seen = set()

        def add_mode(mode):
            if mode and mode not in seen:
                mode_list.append(mode)
                seen.add(mode)

        add_mode(extra.get("mode"))
        add_mode(extra.get("target_mode"))
        add_mode(event.mode if event.mode else self.runtime_mode)

        profile = gremlin.shared_state.current_profile
        for mode in mode_list:
            parent_mode = profile.get_parent_mode(mode) if profile is not None else None
            while parent_mode and parent_mode not in seen:
                add_mode(parent_mode)
                parent_mode = profile.get_parent_mode(parent_mode) if profile is not None else None

        mode_chain = tuple(mode_list)
        with self._mode_lookup_cache_lock:
            self._mode_lookup_cache[mode_key] = mode_chain

        return mode_chain

    def _matching_functors(self, event) -> list:
        """gets the list of matching functors to call when an event occurs"""
        device_modes = self.latched_functors.get(event.device_guid)
        if not device_modes:
            return []
        key = event.callbackKey
        for mode in self._mode_lookup_chain(event):
            mode_functors = device_modes.get(mode)
            if mode_functors is not None:
                functors = mode_functors.get(key)
                if functors:
                    return functors
        return []

    def _dump_matching_callbacks(self, event: Event, input_item):
        """Dumps the matching callbacks for the given event and input item."""
        callback_list = self._matching_callbacks(event, input_item)
        syslog.info(f"Dumping matching callbacks for event: {event} and input item: {input_item}")
        for callback in callback_list:
            syslog.info(f"\tCallback: {callback}")
        syslog.info("Finished dumping matching callbacks.")

    def _matching_callbacks(self, event: Event, input_item):
        """Returns the list of callbacks to execute in response to
        the provided event.

        :param event the event for which to search the matching
                callbacks
        :return a list of all callbacks registered and valid for the
                given event
        """

        config = gremlin.config.Configuration()
        verbose = config.verbose_mode_details  # or config.verbose_mode_condition
        key = event.callbackKey
        device_guid = event.device_guid
        mode_list = self._mode_lookup_chain(event)

        callback_list = []
        callback_found = False

        latched = self.latched_callbacks.get(device_guid)
        if latched is not None:
            for mode in mode_list:
                device_modes = latched.get(mode)
                if device_modes is None:
                    continue
                mode_callbacks = device_modes.get(key)
                if mode_callbacks is None:
                    continue
                if input_item in mode_callbacks:
                    callback_list = mode_callbacks[input_item]
                    callback_found = True
                    if verbose:
                        event_info = self.callback_key_map[key]
                        self.dump_exectree(device_guid, mode, event_info)
                    break
                if verbose:
                    event_info = self.callback_key_map[key]
                    self.dump_exectree(device_guid, mode, event_info)

        if not callback_found:
            device_modes_map = self.callbacks.get(device_guid)
            if device_modes_map is not None:
                for mode in mode_list:
                    mode_callbacks = device_modes_map.get(mode)
                    if mode_callbacks is None:
                        continue
                    callback_list = mode_callbacks.get(key, [])
                    if callback_list:
                        if verbose:
                            event_info = self.callback_key_map[key]
                            self.dump_exectree(device_guid, mode, event_info)
                        break

        if verbose:
            syslog.info(f"CALLBACK: device: {gremlin.shared_state.get_device_name(event.device_guid)} mode: {self.runtime_mode} found: {len(callback_list)}")

        if not callback_list:
            return []

        if not self.process_callbacks:
            return [c[0] for c in callback_list if c[1]]
        return [c[0] for c in callback_list]

    def _matching_voice_callbacks(self, event, latch_key, input_item):
        # matches input to voice callbacks
        import gremlin.ui.voice_device

        vd = gremlin.ui.voice_device.VoiceData()
        if vd.ptt_input_item == input_item:
            return [vd.execute_callback]
        return []

    def _matching_latched_callbacks(self, event, key, input_item=None):
        """Read the same per-member, per-input callback map addCallback writes."""
        if event.event_type not in (InputType.KeyboardLatched, InputType.Keyboard, InputType.Mouse):
            return []
        device_modes = self.latched_callbacks.get(event.device_guid, {})
        wanted_chord = frozenset(member.index_tuple() for member in key.getKeys())
        for mode in self._mode_lookup_chain(event):
            registered_items = device_modes.get(mode, {}).get(event.callbackKey, {})
            callback_list = []
            for registered_item, callbacks in registered_items.items():
                if input_item is not None:
                    if registered_item is not input_item:
                        continue
                else:
                    registered_chord = frozenset(member.index_tuple() for member in registered_item.key.getKeys())
                    if registered_chord != wanted_chord:
                        continue
                callback_list.extend(callbacks)
            if callback_list:
                return [callback for callback, permanent in callback_list if self.process_callbacks or permanent]
        return []

    def _install_plugins(self, callback):
        """Installs the current plugins into the given callback.

        :param callback the callback function to install the plugins into
        :return new callback with plugins installed
        """
        signature = inspect.signature(callback).parameters
        for keyword, plugin in self.plugins.items():
            if keyword in signature:
                callback = plugin.install(callback, functools.partial)
        return callback


@gremlin.singleton_decorator.SingletonDecorator
class VjoyRemapEventHandler(QtCore.QObject):
    grid_visible_changed = Signal(bool)  # occurs when a grid was updated

    def __init__(self):
        super().__init__()
        self.grid_visible_changed.connect(self._visible_changed)

    @QtCore.Slot(bool)
    def _visible_changed(self, visible: bool):
        """store setting for next time"""
        config = gremlin.config.Configuration()
        config.button_grid_visible = visible


_vjoy_remap_handler = VjoyRemapEventHandler()


@gremlin.singleton_decorator.SingletonDecorator
class JoystickState:
    """holds joystick input/output state flags"""

    def __init__(self):
        self._input_ignored_device_list = {}  # list of ignored devices (device_guid)
        self._output_ignored_device_list = {}  # list of ignored devices (device_guid)

    def hook(self):
        el = EventListener()
        el.virtual_as_input_changed.connect(self._virtual_as_input_changed)
        el.profile_loaded.connect(self.reset)  # reset data on profile unload before a new profile is loaded
        el.device_change_event.connect(self.reset)

    def reset(self):
        """resets the ignored device list"""
        import gremlin.config
        import gremlin.joystick_handling
        import gremlin.shared_state

        self._input_ignored_device_list.clear()
        self._output_ignored_device_list.clear()

        """ reload on new profile """
        current_profile = gremlin.shared_state.current_profile
        verbose = gremlin.config.Configuration().verbose_mode_vjoy
        for dev in gremlin.joystick_handling.all_joystick_devices():
            device_guid = gremlin.util.normalize_guid(dev.device_guid)
            # Octavi IFR1 exception - this is ignored because the device also reports in as a game controller - however we read data from it using HID directly, not dinput
            # Vendor: 0x1240 Product: 0x59094
            if dev.product_id == 59094 and dev.vendor_id == 1240 and dev.name == "IFR1":
                self.setInputEnabled(dev.device_guid, False)
                self.setOutputEnabled(device_guid, True)
            elif dev.is_virtual:
                is_input_enabled = bool(current_profile and current_profile.settings.getVirtualAsInput(dev))
                is_input_enabled = is_input_enabled and dev.connected and not dev.disabled and dev.input_enabled and not dev.data.get("failover", False)
                self.setInputEnabled(device_guid, is_input_enabled)
                self.setOutputEnabled(device_guid, True)

                if verbose:
                    syslog.info(f"VIRTUAL INPUT: {dev.name} enabled: {is_input_enabled}")
            else:
                self.setInputEnabled(device_guid, True)
                self.setOutputEnabled(device_guid, True)

    def getVirtualAsInput(self, device, device_type=DeviceType.VJoy) -> bool:
        """Return whether a virtual joystick is selected as input."""
        profile = gremlin.shared_state.current_profile
        if profile:
            return profile.settings.getVirtualAsInput(device, device_type)
        return False

    def setVirtualAsInput(self, device, enabled: bool, device_type=DeviceType.VJoy):
        profile = gremlin.shared_state.current_profile
        if profile:
            profile.settings.setVirtualAsInput(device, enabled, device_type)

    def inputEnabled(self, device_guid) -> bool:
        """true if device input is enabled"""
        return not self.inputIgnored(device_guid)

    def inputIgnored(self, device_guid) -> bool:
        """true if the device input should be ignored"""
        id = gremlin.util.normalize_guid(device_guid) if not isinstance(device_guid, str) else device_guid
        if id in self._input_ignored_device_list:
            return self._input_ignored_device_list[id]
        return True  # ignore input by default

    def outputIgnored(self, device_guid) -> bool:
        """true if the device output should be ignored"""
        if not isinstance(device_guid, str):
            device_guid = gremlin.util.normalize_guid(device_guid)
        if device_guid in self._output_ignored_device_list:
            return self._output_ignored_device_list[device_guid]
        return False

    def setInputEnabled(self, device_guid, enabled: bool):
        """marks a device as input ingnored"""
        import gremlin.config
        import gremlin.joystick_handling

        verbose = gremlin.config.Configuration().verbose_mode_vjoy
        if not isinstance(device_guid, str):
            device_guid = gremlin.util.normalize_guid(device_guid)
        if verbose:
            # getDevice() returns None when the guid is not in the device
            # registry; getDeviceName() handles that and reports the guid
            # instead, so verbose logging can never crash profile load.
            device_name = gremlin.joystick_handling.getDeviceName(device_guid)
            syslog.info(f"JOYSTICK: {device_name} input: {'on' if enabled else 'off'}")
        self._input_ignored_device_list[device_guid] = not enabled

    def setOutputEnabled(self, device_guid, enabled: bool):
        """marks a device as output ignored"""
        import gremlin.config
        import gremlin.joystick_handling

        verbose = gremlin.config.Configuration().verbose_mode_vjoy
        if not isinstance(device_guid, str):
            device_guid = gremlin.util.normalize_guid(device_guid)
        self._output_ignored_device_list[device_guid] = not enabled
        if verbose:
            # getDevice() can return None for an unknown guid - use the
            # name helper which reports the guid instead of raising.
            device_name = gremlin.joystick_handling.getDeviceName(device_guid)
            syslog.info(f"JOYSTICK: {device_name} output: {'on' if enabled else 'off'}")

    def _virtual_as_input_changed(self):
        """Apply profile input selections for both virtual joystick providers."""
        profile = gremlin.shared_state.current_profile
        for dev in gremlin.joystick_handling.virtual_devices(connected_only=False):
            input_enabled = bool(profile and profile.settings.getVirtualAsInput(dev))
            input_enabled = input_enabled and dev.connected and not dev.disabled and dev.input_enabled and not dev.data.get("failover", False)
            self.setInputEnabled(dev.device_guid, input_enabled)


class AxisValues:
    """holds axis values"""

    __slots__ = ["actual", "calibrated", "curved", "merged", "raw"]

    def __init__(
        self,
        actual: float,
        raw: float | None = None,
        calibrated: float | None = None,
        curved: float | None = None,
        merged: float | None = None,
    ):

        self.actual = actual
        self.raw = raw
        self.calibrated = calibrated
        self.curved = curved
        self.merged = merged

    @staticmethod
    def fromEvent(event: Event):
        """gets a new AxisValue object populated with event data"""
        data = AxisValues(event.value)
        extra_data = event.extra_data
        if extra_data is not None:
            if extra_data.get("calibrated"):
                # has calibration data
                data.calibrated = extra_data["calibrated_value"]

            if extra_data.get("curved"):
                # has a curve applied
                data.curved = event.curve_value

        return data

    def toList(self, strip=True) -> list:
        """converts to a value list - if strip is enabled - returns the sparse value without NULL entries"""
        if strip:
            has_calibration = self.calibrated is not None
            has_curve = self.curved is not None
            if has_calibration and has_curve:
                return [
                    self.raw,
                    self.actual,
                    self.calibrated,
                    self.curved,
                ]  # 4 bars = raw, computed, calibrated only, curve only, raw is top channel
            if has_calibration or has_curve:
                return [
                    self.raw,
                    self.actual,
                ]  # 2 bars (actual is calibrated or curved, second bar is raw input) - raw is top channel

            if self.merged:
                return [self.actual, self.merged]  # merged data

            return [self.actual]  # 1 bar no transforms

        return [
            self.raw,
            self.actual,
            self.calibrated,
            self.curved,
            self.merged,
        ]  # all channels

    def __getitem__(self, key):
        return self.toList()[key]

    def __str__(self):
        actual_stub = f"{self.actual:0.3f}" if self.actual is not None else "None"
        raw_stub = f"{self.raw:0.3f}" if self.raw is not None else "None"
        calibrated_stub = f"{self.calibrated:0.3f}" if self.calibrated is not None else "None"
        curved_stub = f"{self.curved:0.3f}" if self.curved is not None else "None"
        merged_stub = f"{self.merged:0.3f}" if self.merged is not None else "None"
        return f"AxisValues: actual: {actual_stub} raw: {raw_stub} calibrated: {calibrated_stub} curved: {curved_stub} merged: {merged_stub}"


class AxisData:
    """holds axis data"""

    def __init__(self, device_guid: str | dinput.GUID, input_id: int, device: dinput.DeviceSummary = None):
        """
        param: device_guid: the device guid for this axis
        param: input_id: the non linear input id for this axis (axis index)"""
        import gremlin.joystick_handling

        self.device_id = None
        self.device_guid = None
        self._device = None
        self.device_type = None

        # Registration may already have resolved a device during a registry
        # rebuild. Use that snapshot rather than performing a second lookup.
        if device is None:
            device = gremlin.joystick_handling.getDevice(device_guid)
        assert device is not None, f"invalid device [{device_guid}] for axis [{input_id}]"
        assert input_id in device.axis_id_map, f"invalid axis input id [{input_id}] for device {device.name}"
        self.device_id = device.device_id
        self.device_guid = device.device_guid
        self._device = device
        self.device_type = device.device_type

        self.linear_id = device.getAxisLinearId(input_id)
        assert self.linear_id in device.linear_id_map, f"invalid axis linear id [{self.linear_id}] for input id [{input_id}] for device {device.name}"
        self.input_id = input_id
        self.actual_value = None  # computed value from last query
        self.raw_value = None
        self.calibrated_value = None
        self.curve_value = None

    @property
    def device(self) -> dinput.DeviceSummary:
        return self._device

    @property
    def hasCurve(self) -> bool:
        return self.curve_value is not None

    @property
    def hasCalibrated(self) -> bool:
        return self.calibrated_value is not None

    @property
    def hasValue(self) -> bool:
        return self.raw_value is not None

    @property
    def calibration(self):
        """returns the calibration data for this axis if it has any"""
        import gremlin.ui.axis_calibration

        calibration = gremlin.ui.axis_calibration.CalibrationManager().getCalibration(self.device_guid, self.linear_id)
        if calibration and calibration.hasData:
            return calibration
        return None

    def getAxisValues(self, value: float | None = None) -> AxisValues:
        """gets the axis value as an AxisValues named tuple

        :param value: optional - input value if known
        :param action: optiona - action requesting the value in case multiple curves are to be applied

        """
        import gremlin.joystick_handling
        import gremlin.ui.axis_calibration

        device_guid = self.device_guid
        input_id = self.input_id

        if not device_guid:
            return None

        # OSC input data

        # input value (raw value from stick)
        raw_value = value if value is not None else gremlin.joystick_handling.get_axis(device_guid, input_id)
        actual_value = raw_value
        self.raw_value = raw_value

        calibrated_value = None
        curve_value = None
        has_calibration = False
        has_curve = False

        calibration = gremlin.ui.axis_calibration.CalibrationManager().getCalibration(device_guid, input_id)
        if calibration and calibration.hasData:
            calibrated_value = calibration.getValue(raw_value, False)  # do not normalize, input is already -1 to +1
            actual_value = calibrated_value
            has_calibration = True

        astate = AxisState()
        curve_data = astate.getAxisCurve(device_guid, input_id)
        if curve_data:
            curve_value = curve_data.curve_value(actual_value)
            actual_value = curve_value
            has_curve = True

        self.actual_value = actual_value
        self.curve_value = curve_value
        self.calibrated_value = calibrated_value
        if not curve_data and not has_calibration:
            self.raw_value = None  # remove the raw value unless we also have a calibrated or curve value - the repeater only displays one value that way

        if has_curve and has_calibration:
            data = AxisValues(
                actual=self.actual_value,
                raw=raw_value,
                calibrated=self.calibrated_value,
                curved=self.curve_value,
            )
            return data

        if has_calibration:
            data = AxisValues(
                actual=self.actual_value,
                raw=raw_value,
                calibrated=self.calibrated_value,
            )
            return data
        if has_curve:
            data = AxisValues(actual=self.actual_value, raw=raw_value, curved=self.curve_value)
            return data

        # no curve, no calibration
        data = AxisValues(actual=self.actual_value)
        return data

    def __str__(self):
        return f"AxisData: device: {self.device.name} input_id: {self.input_id} linear_id: {self.linear_id} actual: {self.actual_value} raw: {self.raw_value} calibrated: {self.calibrated_value} curve: {self.curve_value}"


class DInputData:
    """Button and hat debounce state. Axis filters are owned by their input backend."""

    __slots__ = ("debounce", "last_time", "value")

    def __init__(self):
        self.last_time = None
        self.value = None
        self.debounce = True


@gremlin.singleton_decorator.SingletonDecorator
class DInputState:
    """tracks button states for DINPUT"""

    def __init__(self):
        self._data = {}  # keypair of device_id/input_type/id
        el = EventListener()
        el.profile_unload.connect(self.reset)
        el.profile_start.connect(self.reset)
        el.profile_stop.connect(self.reset)

    def shouldProcess(self, event: dinput.InputEvent):
        key = self.getKey(event)
        # Track every button independently, including the first report after
        # another button populated the cache. Native event objects may be reused.
        previous = self._data.get(key)
        self._data[key] = event.value
        return previous != event.value

    def getKey(self, event: dinput.InputEvent):
        return (event.device_guid, event.input_type, event.input_index)

    def reset(self):
        self._data.clear()


@gremlin.singleton_decorator.SingletonDecorator
class AxisState:
    """traxks axis state for DINPUT"""

    def __init__(self):
        self._data = {}  # keypair of device_id [str]/linear axis id (int)

        # map of axis input items that could be curved
        self._joystick_input_item_map = {}
        self._last_axis_values = {}  # last value
        self._last_axis_time = {}  # time when last modified
        self._axis_filters = {}
        self._axis_filter_values = {}
        self._axis_filter_params = {}

        self._registered_devices = []  # guid of registered devices
        self.usage_data = gremlin.joystick_handling.VirtualDeviceUsageState()
        self.perf = gremlin.config.Configuration().verbose_mode_perf
        self._delay = 1 / 1000  # delay in seconds for filter - 0 = disabled
        self._delta = 0.001  # delta to trigger a difference
        self._skip_count = {}  # event skip count
        self._receive_count = {}  # event receive count

        el = EventListener()
        el.profile_unload.connect(self.reset)
        el.profile_loaded.connect(self._update_inputs)
        el.config_option_changed.connect(self._handle_config_changed)

        self._handle_config_changed()  # read config

    def _handle_config_changed(self):
        config = gremlin.config.Configuration()
        self.perf = config.verbose_mode_perf
        self._delay = config.axis_spam_delay
        self._delta = config.axis_spam_delta

    def reset(self):
        """resets the state data"""
        verbose = gremlin.config.Configuration().verbose_mode_joystick
        if verbose:
            syslog.info("AXIS STATE: reset...")
        self._data.clear()
        self._axis_filters.clear()
        self._axis_filter_values.clear()
        self._axis_filter_params.clear()
        self._registered_devices.clear()
        self._joystick_input_item_map.clear()
        profile = gremlin.shared_state.current_profile
        if profile:
            self._update_inputs()
        if verbose:
            syslog.info("\taxis data reset complete")

    def _update_inputs(self):
        """reload all axes on profile load"""

        import gremlin.joystick_handling

        for device in gremlin.joystick_handling.getDevices():
            if device.connected:
                self.registerDevice(device)

        config = gremlin.config.Configuration()
        verbose = config.verbose_mode_inputs or config.verbose_mode_joystick
        if verbose:
            syslog.info("Axis input list:")
            for device_guid, input_id in self._data:
                name = gremlin.joystick_handling.device_name_from_guid(device_guid)
                syslog.info(f"\t{name} axis [{input_id}]")

    def registerDevice(self, device: dinput.DeviceSummary):
        """registers axes for a given device"""
        if device.axis_count:
            device_id = device.device_id
            if device_id not in self._registered_devices:
                self._registered_devices.append(device_id)

            for axis_id in device.axis_id_map:
                key = self._get_key(device_id, axis_id)
                if key not in self._data:
                    self._data[key] = AxisData(device_id, axis_id, device=device)

    def registerDeviceGuid(self, device_guid):
        import gremlin.joystick_handling

        device = gremlin.joystick_handling.getDevice(device_guid)
        config = gremlin.config.Configuration()
        verbose = config.verbose_mode_inputs or config.verbose_mode_joystick
        if verbose:
            syslog.info(f"AXIS STATE: register device: {device.name}")
        if device:
            self.registerDevice(device)
        else:
            syslog.warning(f"AXIS STATE: registerDeviceGUID: failed to find device for ID: [{device_guid}]")

    def isRegistered(self, device_guid) -> bool:
        """true if the device is registered"""
        device_id = gremlin.util.normalize_guid(device_guid)
        return device_id in self._registered_devices

    def registerAxisInputItem(self, input_item):
        """registers an axis input item"""
        import gremlin.input_item

        assert isinstance(input_item, gremlin.input_item.InputItem), "input_item must be an instance of AxisInputItem"
        if input_item.get_input_type() == InputType.JoystickAxis:
            verbose = gremlin.config.Configuration().verbose_mode_joystick
            device_id: str = gremlin.util.normalize_guid(input_item.device_guid)
            input_id: int = input_item.input_id
            device = gremlin.joystick_handling.getDevice(device_id)
            if device is None or input_id not in device.axis_id_map:
                # Old profile items can still receive reload_axis_state while
                # conversion rebuilds the registry. Missing devices and axes
                # are not live axis state; keep their saved mappings intact.
                syslog.debug(f"AXIS STATE: skip unavailable device [{device_id}] axis [{input_id}]")
                return
            key = self._get_key(device_id, input_id)
            data = AxisData(device_id, input_id, device=device)
            self._joystick_input_item_map[key] = input_item
            self._data[key] = data
            verbose = gremlin.config.Configuration().verbose_mode_events

            if verbose:
                syslog.info(f"Register axis: {device.name} {device_id} axis: {input_id}  {device.getAxisName(input_id)}")

    def queueAxisEvent(self, device_guid, axis_id):
        """queues a joystick update event to trigger UI updates for example"""
        assert device_guid is not None, "invalid device id"
        values = self.getAxisValues(device_guid, axis_id)
        if values:
            if not isinstance(device_guid, dinput.GUID):
                device_guid = gremlin.util.parse_guid(device_guid)
            event = Event(
                InputType.JoystickAxis,
                axis_id,
                device_guid,
                is_axis=True,
                value=values.actual,
                extra_data={"queuedEvent": True},
            )
            el = EventListener()
            el.custom_joystick_event.emit(event)

    def _get_key(self, device_guid, axis_id):
        assert device_guid is not None, "invalid device id"
        if not isinstance(device_guid, str):
            device_guid = gremlin.util.normalize_guid(device_guid)  # ensure key is a string
        return (device_guid, axis_id)

    def getAxis(self, device_guid, axis_id):
        """gets the axis data block"""
        if device_guid:
            return self.register(device_guid, axis_id)
        return None

    def getItem(self, device_guid, axis_id):
        """gets registered axis input item"""
        if gremlin.shared_state.profile_loading:
            # Settling events can arrive between unloading the old profile and
            # completing the new registry. Do not broadcast a reload then.
            return None
        if not self._joystick_input_item_map:
            # data was reset, ask for a reload
            el = EventListener()
            el.reload_axis_state.emit()

        if device_guid:
            key = self._get_key(device_guid, axis_id)
            if key in self._joystick_input_item_map:
                item = self._joystick_input_item_map[key]
                return item
        return None

    def getAxisData(self, device_guid, axis_id) -> AxisData:
        """gets the cached axis data"""
        if device_guid:
            key = self._get_key(device_guid, axis_id)
            if key in self._data:
                return self._data[key]
        return None

    def setAxisData(self, device_guid: str | dinput.GUID, input_id: int, value: float) -> AxisData:
        """sets the axis data"""
        assert device_guid is not None, "invalid ID "
        import gremlin.joystick_handling

        device = gremlin.joystick_handling.getDevice(device_guid)
        assert device is not None, f"device not found for ID: {device_guid}"
        assert input_id in device.axis_id_map, f"invalid axis input id [{input_id}] for device {device.name}"

        key = self._get_key(device_guid, input_id)
        if key not in self._data:
            data = AxisData(device_guid, input_id)
            data.raw_value = value
            self._data[key] = data
        return self._data[key]

    def getAxisValues(self, device_guid, input_id: int, value: float | None = None) -> AxisValues | None:
        """gets an axis input values, including actual, raw, calibrated and curved as a list of floating point values
        a value of None indicates the item is not used.
        the fiest value is the computed value based on applied calibration
        if the value is not provided, the axis is queried for the current value

        :param device_guid: id of the device
        :param input_id: axis index, linear or axis id based on the flag
        :param value: default value if needed

        """
        import gremlin.joystick_handling
        import gremlin.types
        import gremlin.ui.osc_device

        assert device_guid is not None, "invalid device id"
        dev: dinput.DeviceSummary = gremlin.joystick_handling.getDevice(device_guid)
        if not dev:
            syslog.warning(f"device not found: [{device_guid!s}]")
            return AxisValues(0, 0)

        if dev.device_type == DeviceType.Overlay:
            # Overlay axes emit normalized values and have widget IDs rather than hardware axis numbers.
            if value is None:
                value = gremlin.joystick_handling.get_axis(dev, input_id)
            return AxisValues(value, value)

        if dev.device_type in (DeviceType.Plugins, DeviceType.PluginDevice):
            # Plugin axes have profile input IDs and publish normalized samples.
            item = gremlin.joystick_handling.get_plugin_axis_input(dev.device_guid, input_id)
            if value is None:
                value = item.getAxisValue() if item is not None else 0.0
            curve = item.curve_data if item is not None else None
            if curve is not None:
                curved = curve.curve_value(value)
                return AxisValues(curved, raw=value, curved=curved)
            return AxisValues(value, value)

        if dev.axis_count:
            assert input_id in dev.axis_id_map, "invalid input id"

        # special handling of OSC input devices
        if dev.device_type == DeviceType.Osc:
            osc = gremlin.ui.osc_device.InputOscClient()
            osc.start()  # ensure started
            data = osc.getData(input_id.message)  # gets data arguments or None if no data
            if data is None:
                value = 0
            else:
                value = data
            values = AxisValues(value, value)
            return values
        elif dev.device_type == DeviceType.Midi:
            # special handling of MIDI input devices
            midi = gremlin.ui.midi_device.InputMidiClient()
            midi.start()  # ensure started
            data = midi.getData(input_id.message)  # gets data arguments or None if no data
            if data is None:
                value = 0
            else:
                value = data
            values = AxisValues(value, value)
            return values

        verbose = gremlin.config.Configuration().verbose_mode_ui_level(1)

        data = self.getAxisData(device_guid, input_id)
        if data is None:
            # no data in the state yet, read it
            value = gremlin.joystick_handling.get_axis(device_guid, input_id)  # axis id is already linear
            data = self.setAxisData(device_guid, input_id, value)

        if data is not None:
            values = data.getAxisValues(value)
            if not values:
                syslog.error(f"AXIS STATE: no axis data found for device {dev.name} ID: {input_id}")
                return None
            return values
        else:
            if verbose:
                if hasattr(input_id, "display_name"):
                    input_stub = input_id.display_name
                else:
                    input_stub = f"{input_id}"
                syslog.error(f"AXIS STATE: no axis data found for device {dev.name} ID: {input_stub}")
                known_axes = [i for (d, i) in self._data if d == dev.device_id]
                syslog.info(f"\tknown list: {known_axes}")
        return None

    def getRawAxisValue(self, device_guid, input_id):
        """gets the raw axis input"""
        import gremlin.joystick_handling

        return gremlin.joystick_handling.get_axis(device_guid, input_id)

    def getAxisCurve(self, device_guid, input_id):
        """returns the curve data if the axis has a curve applied for the active mode"""
        if not device_guid:
            return None

        # Prefer the profile InputItem for the active mode. AxisState's
        # registration map is mode-agnostic (last writer wins), so edit-mode
        # browsing can otherwise hide the runtime mode's input curve.
        try:
            profile = gremlin.shared_state.current_profile
            mode = gremlin.shared_state.current_mode
            if profile is not None and mode is not None:
                input_item = profile.getInputItem(device_guid, mode, InputType.JoystickAxis, input_id)
                if input_item is not None:
                    return input_item.curve_data
        except Exception:
            pass

        # A Loopback control can have no saved input item in the active mode.
        if device_guid == getattr(gremlin.shared_state, "loopback_tab_guid", None):
            return None

        item = self.getItem(device_guid, input_id)
        if item:
            return item.curve_data
        return None

    def getAxisCalibration(self, device_guid, input_id):
        """gets the axis calibration data"""
        if device_guid:
            item = self.getItem(device_guid, input_id)
            if item:
                return item.calibration
        return None

    def applyCalibration(self, device_guid, input_id: int, value: float, return_null: bool = True):
        """applies an axis calibration to an input value"""
        if device_guid:
            item = self.getItem(device_guid, input_id)
            if item and item.calibration:
                calibrated_value = item.calibration.getValue(value)
                return calibrated_value
            if return_null:
                return None
        return value

    def applyCurve(self, device_guid, input_id, value: float, return_null: bool = True):
        if device_guid:
            curve_data = self.getAxisCurve(device_guid, input_id)
            if curve_data:
                return curve_data.curve_value(value)

            # no curve to apply
            if return_null:
                return None
            return value
        return None

    def shouldProcess(
        self,
        event: dinput.InputEvent | Event | VjoyEvent,
        process_key: str | None = None,
        delay: float | None = None,
        delta: float | None = None,
    ):
        """anti-spam filter for axis events to throttle event input for noisy inputs in particular.

        :param event: the axis event (dinput or GEX event)
        :param process_key: optional, additional key for data tracking to uniquely identify this filter
        :param delay: delay in seconds, if not provided uses the default delay
        :param delta: value delta, 0 or positive, event values values below this threshold are ignored

        """
        import gremlin.joystick_handling

        if isinstance(event, dinput.InputEvent):
            if event.input_type != dinput.InputType.Axis:
                # not an axis
                return True
            key = (event.device_guid, event.input_type, event.input_index)
            # convert to -1 to +1
            current_value = gremlin.util.scale_to_range(event.value, source_min=-32767, source_max=32767)
            input_id = event.input_index
        elif isinstance(event, Event):
            if not event.is_axis:
                # not an axis
                return True
            key = event.callbackKey
            current_value = event.value
            input_id = event.identifier
        elif isinstance(event, VjoyEvent):
            device_guid = gremlin.joystick_handling.getVjoyDeviceGuid(event.vjoy_id)
            key = (device_guid, event.input_type, event.input_id)
            current_value = event.value

        if process_key:
            key = (key, process_key)  # hook to that key only

        if self.perf:
            if key not in self._receive_count:
                self._receive_count[key] = 0
            self._receive_count[key] += 1
            reason = ""

        # VJOY events can contain button/hat updates; only filter axes.
        if isinstance(event, VjoyEvent):
            if event.input_type != InputType.JoystickAxis:
                return True
            input_id = event.input_id

        delay = delay or self._delay
        delta = delta or self._delta

        min_interval_ms = max(float(delay), 0.0) * 1000.0
        change_threshold = max(float(delta), 0.0)
        params = (min_interval_ms, change_threshold)

        self._axis_filter_values[key] = current_value

        filter_obj = self._axis_filters.get(key)
        if filter_obj is None or self._axis_filter_params.get(key) != params:
            filter_obj = EMAFilter(
                read_value_callback=lambda key=key, value=current_value: self._axis_filter_values.get(key, value),
                smoothing_factor=1.0,
                change_threshold=change_threshold,
                min_interval_ms=min_interval_ms,
                settle_interval_ms=0.0,
                settle_tolerance=0.0,
                input_min=0.0,
                input_max=1.0,
                large_jump_ratio=0.0,
                clamp_input=False,
            )
            self._axis_filters[key] = filter_obj
            self._axis_filter_params[key] = params

        result = filter_obj.process_input(current_value) is not None
        if not result and self.perf:
            reason = "ema filtered"

        if not result:
            if self.perf:
                if key not in self._skip_count:
                    self._skip_count[key] = 0
                self._skip_count[key] += 1
                config = gremlin.config.Configuration()
                verbose = config.verbose_mode_perf and config.verbose_mode_extra
                if verbose:
                    device = gremlin.joystick_handling.getDevice(event.device_guid)
                    device_stub = device.name if device else f"Unknown device: {event.device_guid!s}"
                    percent = 100 * self._skip_count[key] / self._receive_count[key]
                    stub = f"skip total: {self._skip_count[key]:,} evt received: {self._receive_count[key]:,} {percent:0.2f}% "
                    syslog.info(f"PERF: AXIS FILTER: {device_stub} input [{input_id}] {reason} value: {current_value:0.5f} {stub}")
            return False

        self._last_axis_values[key] = current_value
        self._last_axis_time[key] = time.time()
        return True


class JoystickCallback:
    __slots__ = [
        "callback",
        "description",
        "device_guid",
        "hook_id",
        "id",
        "input_id",
        "input_type",
        "persist",
        "ui_only",
        "ui_thread",
    ]

    def __init__(
        self,
        hook_id,
        callback,
        device_guid=None,
        input_type=None,
        input_id=None,
        ui_only=False,
        persist=False,  # persist on reset
        description=None,
        ui_thread=False,  # true if the callback should run on the UI thread
    ):
        self.id = gremlin.util.get_guid()  # id of this callback block
        self.hook_id = hook_id
        self.device_guid = gremlin.util.parse_guid(device_guid)  # store as dinput.GUID as events use GUIDs
        self.input_type = input_type
        self.input_id = input_id
        self.callback = callback
        self.ui_only = ui_only
        self.persist = persist
        self.description = description
        self.ui_thread = ui_thread

    def __str__(self):
        import gremlin.joystick_handling

        if self.device_guid:
            device = gremlin.joystick_handling.getDevice(self.device_gudd)
            device_stub = device.name if device else f" unknown {self.device_guid!s}"
        else:
            device_stub = "n/a"
        return f"callback: id[{self.hook_id}] device: [{device_stub}] input type: [{self.input_type.name}] input id: {self.input_id} {self.description or ''}"


@gremlin.singleton_decorator.SingletonDecorator
class JoystickEventProcessor:
    """sets up a threaded queue for handling and distributing joystick events, optionally filtering them
    the callbacks are called on the UI thread
    """

    def __init__(self):
        self._callbacks = {
            False: {},
            True: {},
        }  # map of callbacks [ui_thread_flag][device_guid][input_type][input_id][callback] = callback data
        self._cb_list = {}  # list of all CBs in the registry keyed by hook_id
        self._generic_callbacks = {
            False: {},
            True: {},
        }  # holds callbacks without filters,
        self._event_queue = FastQueue[Event](name="event dispatcher queue")  # holds the queue of events waiting to be processed
        self._ui_event_queue = FastQueue[Event](name="ui event dispatcher queue")

        self._listener_callbacks = {}  # map of repeater callbacks [device_guid:dinput.GUID][input_type][input_id] -> callback(event)
        self._callback_map = {}  # map of callback to the registered device
        self._event_cache = {}  # cache of prior values

        self._count = 0  # number of items in the fire queue
        self._callback_count = 0  # number of registered callbacks
        self._event_thread = None
        self._started = False
        self._is_running = gremlin.shared_state.is_running
        el = EventListener()
        el.shutdown.connect(self.handle_shutdown)
        el.profile_unload.connect(self.profile_unload)
        el.profile_loading.connect(self.profile_loading)
        el.config_option_changed.connect(self.handle_config_changed)
        self._axis_state = AxisState()  # axis tracker
        self._dinput_state = DInputState()  # dinput state tracker
        self._lock = threading.RLock()
        self.handle_config_changed()  # setup verbose flags
        self._group_map = {}  # map of group to callbacks [group_key] -> [list of callbacks]

        # hook joystick events for the UI
        el.joystick_event_ui.connect(self.process_event_ui)  # ui thread joystick input event
        el.vjoy_output_event_ui.connect(self.process_vjoy_ui)  # ui thread vjoy output event

        # self.start()

    def getInputIdKey(self, input_id):
        """gets an input id key from a given input id"""
        import gremlin.input_item

        return gremlin.input_item.getInputIdKey(input_id)

    def registerListenerUICallback(
        self,
        device_guid: str | dinput.GUID,
        input_type: InputType,
        input_id: int,
        callback: Callable | None = None,
        mode=CallbackMode.Edit,
        source=EventSourceType.Any,
        group=None,
    ):
        """register a joystick listener

        :param device_guid: the id of the device
        :param input_type: the input type
        :param input_id: the input id, -1 for any of that type
        :param callback: the handler to call  callback(event)
        :param edit_mode_only: true if the callback is only called when in edit mode
        :param source: the source of the event to listen for (dinput, vjoy, midi, osc)

        """

        import gremlin.input_item

        assert gremlin.input_item is not None, "gremlin.input_item module not available"
        assert isinstance(device_guid, (str, dinput.GUID)), "invalid device_guid"

        assert isinstance(input_type, InputType), "invalid input_type"

        if not device_guid:
            # nothing to do
            return

        if not isinstance(device_guid, dinput.GUID):
            device_guid = gremlin.util.to_guid(device_guid)

        assert isinstance(callback, Callable), "invalid callback"

        input_id_key = gremlin.input_item.getInputIdKey(input_id)

        assert input_id_key is not None, "invalid input id"

        verbose = gremlin.config.Configuration().verbose_mode_ui_level(3)

        key = (source, mode, device_guid, input_type, input_id_key)

        mode_list = [CallbackMode.Edit, CallbackMode.Run] if mode == CallbackMode.All else [mode]

        if callback in self._callback_map:
            if key in self._callback_map[callback]:
                syslog.info("callback already registered for input, skipping")
                return
        else:
            owner = getattr(callback, "__self__", None)
            if isinstance(owner, QtCore.QObject):
                if not Shiboken.isValid(owner):
                    return
                # Qt can delete a parent and its children without calling our
                # Python teardown helpers. Do not retain their bound callbacks.
                owner.destroyed.connect(lambda *_args, cb=callback: self.unregisterListenerUICallback(callback=cb))
            self._callback_map[callback] = []
        self._callback_map[callback].append(key)
        if source not in self._listener_callbacks:
            self._listener_callbacks[source] = {}
        for callback_mode in mode_list:
            if callback_mode not in self._listener_callbacks[source]:
                self._listener_callbacks[source][callback_mode] = {}
            if device_guid not in self._listener_callbacks[source][callback_mode]:
                self._listener_callbacks[source][callback_mode][device_guid] = {}
            if input_type not in self._listener_callbacks[source][callback_mode][device_guid]:
                self._listener_callbacks[source][callback_mode][device_guid][input_type] = {}
            if input_id_key not in self._listener_callbacks[source][callback_mode][device_guid][input_type]:
                self._listener_callbacks[source][callback_mode][device_guid][input_type][input_id_key] = []
            if callback not in self._listener_callbacks[source][callback_mode][device_guid][input_type][input_id_key]:
                self._listener_callbacks[source][callback_mode][device_guid][input_type][input_id_key].append(callback)
            if group:
                if group not in self._group_map:
                    self._group_map[group] = []
                if callback not in self._group_map[group]:
                    self._group_map[group].append((callback, source, mode, device_guid, input_type, input_id))

        if verbose:
            device_name = gremlin.joystick_handling.getDeviceName(device_guid) if device_guid else "N/A"
            if hasattr(input_id, "message_key"):
                key = input_id.message_key
            else:
                key = input_id
            syslog.info(
                f"JEP: add listener: device: [{device_name}] input type: [{input_type}] mode: [{mode}] input_id: [{input_id}] key: [{key}] source: [{source.name}]"
            )

    def unregisterGroup(self, group):
        """removes all callbacks associated with a group"""
        if group in self._group_map:
            for callback, source, mode, device_guid, input_type, input_id in self._group_map[group]:
                self.unregisterListenerUICallback(
                    device_guid=device_guid,
                    input_type=input_type,
                    input_id=input_id,
                    callback=callback,
                    source=source,
                )
            del self._group_map[group]

    def unregisterListenerUICallback(
        self,
        device_guid: str | dinput.GUID = None,
        input_type: InputType = None,
        input_id: int | None = None,
        callback: Callable | None = None,
        source: EventSourceType = EventSourceType.Any,
    ):
        """Remove matching UI listeners; the default source removes all providers."""
        import gremlin.input_item

        assert isinstance(callback, Callable), "invalid callback"
        input_id_key = gremlin.input_item.getInputIdKey(input_id) if input_id is not None else None
        if device_guid is not None and not isinstance(device_guid, dinput.GUID):
            device_guid = gremlin.util.to_guid(device_guid)
        for key in tuple(self._callback_map.get(callback, ())):
            registered_source, mode, guid, kind, identifier = key
            if source != EventSourceType.Any and registered_source not in (source, EventSourceType.Any):
                continue
            if device_guid is not None and guid != device_guid:
                continue
            if input_type is not None and kind != input_type:
                continue
            if input_id_key is not None and identifier != input_id_key:
                continue
            modes = (CallbackMode.Edit, CallbackMode.Run) if mode == CallbackMode.All else (mode,)
            for registered_mode in modes:
                callbacks = self._listener_callbacks.get(registered_source, {}).get(registered_mode, {}).get(guid, {}).get(kind, {}).get(identifier, [])
                if callback in callbacks:
                    callbacks.remove(callback)
            self._callback_map[callback].remove(key)
        if callback in self._callback_map and not self._callback_map[callback]:
            del self._callback_map[callback]

    def _fireCallbacks(self, event: Event):
        """first all the callbacks on the UI thread"""
        gremlin.util.InvokeUiMethod(self._fireCallbacks_ui, event)

    def _fireCallbacks_ui(self, event: Event):
        """Dispatch matching sources and wildcard listeners once on the UI thread."""
        gremlin.util.assert_ui_thread()
        device_guid = event.device_guid
        input_types = (event.getInputType(),)
        if event.event_type == InputType.StarCitizen and event.event_type != input_types[0]:
            input_types += (event.event_type,)
        input_id_key = gremlin.input_item.getInputIdKey(event.identifier)
        mode = CallbackMode.Run if gremlin.shared_state.is_running else CallbackMode.Edit
        sources = (event.source,) if event.source == EventSourceType.Any else (event.source, EventSourceType.Any)
        callbacks = {}
        for source in sources:
            device_callbacks = self._listener_callbacks.get(source, {}).get(mode, {}).get(device_guid, {})
            for input_type in input_types:
                registered = device_callbacks.get(input_type, {})
                for identifier in (-1, input_id_key):
                    for callback in tuple(registered.get(identifier, ())):
                        callbacks[callback] = None
        for callback in callbacks:
            if callback in self._callback_map:
                owner = getattr(callback, "__self__", None)
                if isinstance(owner, QtCore.QObject) and not Shiboken.isValid(owner):
                    self.unregisterListenerUICallback(callback=callback)
                    continue
                callback(event)

    @QtCore.Slot(Event)
    def process_event_ui(self, event: Event):
        """process received joystick event - UI thread"""
        self._fireCallbacks_ui(event)

    @QtCore.Slot(Event)
    def process_vjoy_ui(self, event: Event):
        """process received joystick event - UI thread"""
        # if event.is_axis:
        #     input_id = event.identifier
        #     syslog.info(f"got vjoy axis event for input_id: {input_id} with value: {event.value:0.3f}")
        self._fireCallbacks_ui(event)

    def handle_config_changed(self):
        pass
        # config = gremlin.config.Configuration()
        # self.verbose = config.verbose_mode_perf and config.verbose_mode_events  # or config.verbose_mode_hooks

    def profile_unload(self):
        self.reset()

    def reset(self):
        with self._lock:
            self._callbacks[True].clear()  # these items run on the UI thread
            self._callbacks[False].clear()  # these items do not run on the UI thread
            self._cb_list.clear()
            self._generic_callbacks[True].clear()
            self._generic_callbacks[False].clear()
            self._listener_callbacks.clear()

    def handle_shutdown(self):
        self.reset()

    def profile_loading(self):
        # prevent processing while loading a profile
        self.reset()

    def getCallbackKey(self, device_guid, input_type, input_id):
        """gets a callback key for the joystick"""
        return (gremlin.util.normalize_guid(device_guid), input_type, input_id)

    def registerCallback(
        self,
        hook_id,
        callback,
        device_guid=None,
        input_type=None,
        input_id=None,
        ui_only=True,
        persist=False,
        description=None,
        ui_thread=False,
    ):
        """registers a callback, with optional filter
        :param hook_id: unique key for this registration
        :param callback: the callback the processor will call when joystick data changes - this can be (event) or (values)  if a value trigger [value triggers sends all axis information based on configuraiton options]
        :param device_guid: guid of the device in GUID form
        :param input_type: the input type [joystick, hat or button]
        :param input_id: the input id of the axis, button or hat
        :param ui_only: true if the trigger only happens at edit time
        :param persist: if set, the callback is persisted on reset
        :param description: optional description for the callback for diagnostics purposes

        """

        if self.verbose:
            syslog.info(f"JEP: register hook: [{hook_id}]")

        with self._lock:
            if device_guid is None:
                # not using a filter
                if hook_id not in self._generic_callbacks:
                    self._generic_callbacks[ui_thread][hook_id] = callback

            else:
                assert input_type is not None, "Input type must be provided if device GUID is given"
                assert input_id is not None, "Input id must be provided if device GUID is given"

            device_guid = gremlin.util.parse_guid(device_guid)  # ensure a GUID becaus event device guids are GUIDs
            # device_id = gremlin.util.normalize_guid(device_guid)

            callbacks = self._callbacks[ui_thread]  # select UI or nonUI thread callbacks

            key = self.getCallbackKey(device_guid, input_type, input_id)  # storage key

            if key not in callbacks:
                callbacks[key] = {}  # keyed by hook_id

            if hook_id not in callbacks[key]:
                cb = JoystickCallback(
                    hook_id,
                    callback,
                    device_guid,
                    input_type,
                    input_id,
                    ui_only,
                    description=description,
                    ui_thread=ui_thread,
                )
                callbacks[key][hook_id] = cb
                self._cb_list[hook_id] = cb
                self._callback_count += 1

            if self.verbose:
                device = gremlin.joystick_handling.getDevice(device_guid)
                syslog.info(
                    f"DISPATCH: register callback: [{self._callback_count}] id [{hook_id}] [{device.name if device else 'unknown:' + str(device_guid)}] [{input_type.name}] id: [{input_id}] "
                )

    def getCallbackList(self):
        # gets the list of callbacks by (non_ui_thread, ui_thread)
        return (self._callbacks[False], self._callbacks[True])

    def unregisterCallback(self, hook_id):
        """removes a callback"""

        if self.verbose:
            syslog.info(f"JEP: unregister hook: [{hook_id}]")

        with self._lock:
            if hook_id in self._generic_callbacks[False]:
                self._generic_callbacks[False].remove(hook_id)
            elif hook_id in self._generic_callbacks[True]:
                self._generic_callbacks[True].remove(hook_id)

            if hook_id in self._cb_list:
                cb = self._cb_list[hook_id]
                key = self.getCallbackKey(cb.device_guid, cb.input_type, cb.input_id)  # storage key
                for callbacks in self.getCallbackList():
                    if key in callbacks and cb.hook_id in callbacks[key]:
                        self._callback_count -= 1
                        if self.verbose:
                            device = gremlin.joystick_handling.getDevice(cb.device_guid)
                            syslog.info(
                                f"DISPATCH: unregister callback: [{self._callback_count}] hook id: [{cb.hook_id}] [{device.name if device else 'unknown:' + str(cb.device_guid)}] [{cb.input_type.name}] id: [{cb.input_id}]"
                            )
                        del callbacks[key][hook_id]
                del self._cb_list[hook_id]  # remove from the list of callbacks

    def _fire_callback_ex(self, cb_data):
        """fires events on the event thread"""
        for cb, event, values in cb_data:
            cb.callback(event, values)

    def _fire_callback(self, cb: JoystickCallback, event, values):

        if self.verbose:
            start_time = time.time()
            gremlin.util.InvokeUiMethod(cb.callback, event, values)
            lapsed = time.time() - start_time
            stub = f" callback: [{cb.description}]" if cb.description else "n/a"
            syslog.info(f"DISPATCH: {stub} event {event!s} queue depth: {self._count:,} runtime (ms): {lapsed * 1000:0.3f}")
            self._count -= 1
        else:
            gremlin.util.InvokeUiMethod(cb.callback, event, values)


@gremlin.singleton_decorator.SingletonDecorator
class EventRegistry:
    """tracks events"""

    def __init__(self):
        self._registry = {}  # holds [event_type][device_guid][input_id] = event
        el = EventListener()
        el.profile_start.connect(self._reset)
        el.profile_stop.connect(self._reset)
        self._lock = threading.Lock()

    def _reset(self):
        with self._lock:
            self._registry.clear()

    def getInputIdKey(self, input_id):
        return gremlin.input_item.getInputIdKey(input_id)

    def update(self, event: Event):
        input_type = event.event_type
        device_guid = event.device_guid
        input_id = event.identifier

        with self._lock:
            if input_type not in self._registry:
                self._registry[input_type] = {}
            if device_guid not in self._registry[input_type]:
                self._registry[input_type][device_guid] = {}
            input_item_key = self.getInputIdKey(input_id)

            self._registry[input_type][device_guid][input_item_key] = event.timestamp

    def lastEvent(self, event: Event) -> Event | None:
        """gets the last event"""
        input_type = event.event_type
        device_guid = event.device_guid
        input_id = event.identifier
        return self.getLastEvent(device_guid, input_type, input_id)

    def getLastEvent(self, device_guid, input_type, input_id) -> Event | None:
        with self._lock:
            if input_type not in self._registry:
                return None
            if device_guid not in self._registry[input_type]:
                return None
            input_item_key = self.getInputIdKey(input_id)
            if input_item_key not in self._registry[input_type][device_guid]:
                return None
            return self._registry[input_type][device_guid][input_item_key]
