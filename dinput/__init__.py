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


import atexit
import copy
import ctypes
import ctypes.wintypes as ctwt
import logging
import threading
import traceback
import uuid
from enum import Enum
from typing import ClassVar

from gremlin.device_profiles import input_label, input_name
from gremlin.input_types import InputType as GremlinInputType
from gremlin.types import DeviceCategory, DeviceType

MAESTRO_VID = 0x1209  # vendor ID for GEX managed devices
GEX_VID = MAESTRO_VID  # vendor ID for GEX managed devices
MAESTRO_PID_BASE = 0x1000  # base product ID for Maestro devices

GEX_ID_STRING = "GEX"
GEX_VENDOR_STRING = "GEX"  # vendor string for GEX managed devices
GEX_PRODUCT_STRING = "GEX Custom Device"
GEX_MAX_DEVICES = 256  # bridge device/target capacity; native vJoy remains limited to 16
GEX_PID_BASE = MAESTRO_PID_BASE  # base product id (sequential) for GEX managed devices
GEX_PID_MAX = GEX_PID_BASE + 16 - 1  # maximum product id for GEX managed devices
VJOY_VID = 0x1234  # vendor ID for vJoy devices
VJOY_PID = 0xBEAD  # product ID used by the vJoy driver
_XINPUT_SLOT_GUID_PREFIX = "6456d62099d947b0ad7621ffedf4ae"  # DILL's GUID namespace for XInput slots

syslog = logging.getLogger("system")


class DILLError(Exception):
    """Exception raised when an error occurs within the DILL module."""

    def __init__(self, value):
        super().__init__(value)


class _GUID(ctypes.Structure):
    _fields_ = [
        ("Data1", ctypes.c_ulong),
        ("Data2", ctypes.c_ushort),
        ("Data3", ctypes.c_ushort),
        ("Data4", ctypes.c_uint8 * 8),
    ]

    def toId(self) -> str:
        return f"{self.Data1:08x}{self.Data2:04x}{self.Data3:04x}{bytes(self.Data4).hex()}"

    def toInt(self) -> int:
        return (self.Data1 << 96) | (self.Data2 << 80) | (self.Data3 << 64) | int.from_bytes(self.Data4, "big")

    @classmethod
    def from_uuid(cls, value: str) -> _GUID:
        """Create a _GUID from a UUID string."""
        u = uuid.UUID(value)

        g = cls()
        g.Data1 = (u.int >> 96) & 0xFFFFFFFF
        g.Data2 = (u.int >> 80) & 0xFFFF
        g.Data3 = (u.int >> 64) & 0xFFFF

        data4 = (u.int & ((1 << 64) - 1)).to_bytes(8, "big")
        g.Data4[:] = data4

        return g

    @classmethod
    def fromInt(cls, value: int) -> _GUID:
        """Create a _GUID from its 128-bit integer representation."""

        if not 0 <= value < (1 << 128):
            raise ValueError("GUID integer must be a 128-bit unsigned integer")

        g = cls()
        g.Data1 = (value >> 96) & 0xFFFFFFFF
        g.Data2 = (value >> 80) & 0xFFFF
        g.Data3 = (value >> 64) & 0xFFFF
        g.Data4[:] = (value & 0xFFFFFFFFFFFFFFFF).to_bytes(8, "big")

        return g

    @classmethod
    def fromUUID(cls, u: uuid.UUID) -> _GUID:
        """Create a _GUID from a uuid.UUID object."""
        value = u.int

        g = cls()
        g.Data1 = (value >> 96) & 0xFFFFFFFF
        g.Data2 = (value >> 80) & 0xFFFF
        g.Data3 = (value >> 64) & 0xFFFF
        g.Data4[:] = (value & 0xFFFFFFFFFFFFFFFF).to_bytes(8, "big")

        return g

    def __str__(self) -> str:
        data4 = bytes(self.Data4).hex()
        return f"{self.Data1:08x}-{self.Data2:04x}-{self.Data3:04x}-{data4[:4]}-{data4[4:]}"


_GUID_SysKeyboard = _GUID()
_GUID_SysKeyboard.Data1 = 0x6F1D2B61
_GUID_SysKeyboard.Data2 = 0xD5A0
_GUID_SysKeyboard.Data3 = 0x11CF
_GUID_SysKeyboard.Data4[0] = 0xBF
_GUID_SysKeyboard.Data4[1] = 0xC7
_GUID_SysKeyboard.Data4[2] = 0x44
_GUID_SysKeyboard.Data4[3] = 0x45
_GUID_SysKeyboard.Data4[4] = 0x53
_GUID_SysKeyboard.Data4[5] = 0x54
_GUID_SysKeyboard.Data4[6] = 0x00
_GUID_SysKeyboard.Data4[7] = 0x00

_GUID_Virtual = _GUID()
_GUID_Virtual.Data1 = 0x89D5E905
_GUID_Virtual.Data2 = 0x1E26
_GUID_Virtual.Data3 = 0x4C52
_GUID_Virtual.Data4[0] = 0xAD
_GUID_Virtual.Data4[1] = 0x46
_GUID_Virtual.Data4[2] = 0x7B
_GUID_Virtual.Data4[3] = 0xCC
_GUID_Virtual.Data4[4] = 0x06
_GUID_Virtual.Data4[5] = 0xDF
_GUID_Virtual.Data4[6] = 0x4C
_GUID_Virtual.Data4[7] = 0x20

_GUID_Invalid = _GUID()
_GUID_Invalid.Data1 = 0x00000000
_GUID_Invalid.Data2 = 0x0000
_GUID_Invalid.Data3 = 0x0000
_GUID_Invalid.Data4[0] = 0x00
_GUID_Invalid.Data4[1] = 0x00
_GUID_Invalid.Data4[2] = 0x00
_GUID_Invalid.Data4[3] = 0x00
_GUID_Invalid.Data4[4] = 0x00
_GUID_Invalid.Data4[5] = 0x00
_GUID_Invalid.Data4[6] = 0x00
_GUID_Invalid.Data4[7] = 0x00


class _JoystickInputData(ctypes.Structure):
    """Mapping for the JoystickInputData C structure."""

    _fields_ = [
        ("device_guid", _GUID),
        ("input_type", ctypes.c_uint8),
        ("input_index", ctypes.c_uint8),
        ("ema_stage", ctypes.c_uint8),  # padding on DILL versions before 1.7
        ("value", ctwt.LONG),
    ]


class _AxisMap(ctypes.Structure):
    """Mapping for the AxisMap C structure."""

    _fields_ = [("linear_index", ctwt.DWORD), ("axis_index", ctwt.DWORD)]


class _DeviceSummary(ctypes.Structure):
    """Mapping for the DeviceSummary C structure."""

    _fields_ = [
        ("device_guid", _GUID),
        ("vendor_id", ctwt.DWORD),
        ("product_id", ctwt.DWORD),
        ("joystick_id", ctwt.DWORD),
        ("name", ctypes.c_char * ctwt.MAX_PATH),
        ("axis_count", ctwt.DWORD),
        ("button_count", ctwt.DWORD),
        ("hat_count", ctwt.DWORD),
        ("axis_map", _AxisMap * 8),
        ("usage_page", ctwt.WORD),
        ("usage", ctwt.WORD),
    ]


class GUID:
    """Python GUID class."""

    def __init__(self, guid):
        """Creates a new instance.

        Parameters
        ==========
        guid : _GUID
            Mapping of a C struct representing a device GUID
        """

        if isinstance(guid, str):
            # if "{" in guid:
            #     guid = guid.replace("{", "").replace("}", "")
            # if "-" in guid:
            #     guid = guid.replace("-", "")
            try:
                guid = _GUID.from_uuid(guid)
            except Exception:
                syslog.error(f"GUID: Unable to convert ID {guid} to UUID")
                return
        elif isinstance(guid, GUID):
            pass
        elif isinstance(guid, uuid.UUID):
            # convert to ctypes structure using the integer value if the class is given a regular python UUID
            guid = _GUID.fromUUID(guid)
        elif isinstance(guid, int):
            guid = _GUID.fromInt(guid)  # convert to internal _GUID
        else:
            assert isinstance(guid, _GUID)

        self._ctypes_guid = copy.deepcopy(guid)
        self.guid = (
            guid.Data1,
            guid.Data2,
            guid.Data3,
            (guid.Data4[0] << 8) + guid.Data4[1],
            (guid.Data4[2] << 40) + (guid.Data4[3] << 32) + (guid.Data4[4] << 24) + (guid.Data4[5] << 16) + (guid.Data4[6] << 8) + guid.Data4[7],
        )

        self._guid_int: int = guid.toInt()
        self._guid = guid

    @property
    def valid(self):
        """true if the GUID is valid"""
        return not (self._ctypes_guid.Data1 == 0 and self._ctypes_guid.Data2 == 0 and self._ctypes_guid.Data3 == 0 and self._ctypes_guid.Data4 == 0)

    @property
    def ctypes(self):
        """Returns the object mapping the C structure.

        Returns
        =======
        _GUID
            Mapping of a C GUID structure
        """
        return self._ctypes_guid

    def toId(self):
        return str(self)
        # return f"{self.guid[0]:08x}{self.guid[1]:04x}{self.guid[2]:04x}{self.guid[3]:04x}{self.guid[4]:012x}"

    def __str__(self):
        """Returns a string representation of the GUID. No dashes or brackets, lowercase"""
        return f"{self.guid[0]:08x}{self.guid[1]:04x}{self.guid[2]:04x}{self.guid[3]:04x}{self.guid[4]:012x}"

    def __eq__(self, other):
        if isinstance(other, uuid.UUID):
            return other.int == self._guid_int
        return hash(self) == hash(other)

    def __lt__(self, other):
        """Returns the result of the < operator.

        Parameters
        ==========
        other : GUID
            Instance with which to perform the equality comparison

        Returns
        =======
        bool
            True if this instance is < other, False otherwise
        """
        return str(self) < str(other)

    def __hash__(self):
        """hash value"""
        return self._guid_int
        # return hash((
        #     self._ctypes_guid.Data1,
        #     self._ctypes_guid.Data2,
        #     self._ctypes_guid.Data3,
        #     self._ctypes_guid.Data4[0],
        #     self._ctypes_guid.Data4[1],
        #     self._ctypes_guid.Data4[2],
        #     self._ctypes_guid.Data4[3],
        #     self._ctypes_guid.Data4[4],
        #     self._ctypes_guid.Data4[5],
        #     self._ctypes_guid.Data4[6],
        #     self._ctypes_guid.Data4[7]
        # ))

    def to_dict(self):
        return {"guid": str(self)}

    @classmethod
    def from_dict(cls, data):
        return cls(data.get("guid"))


GUID_Keyboard = GUID(_GUID_SysKeyboard)
GUID_Virtual = GUID(_GUID_Virtual)
GUID_Invalid = GUID(_GUID_Invalid)


class InputType(Enum):
    """Enumeration of valid input types that can be reported."""

    Axis = (1,)
    Button = (2,)
    Hat = 3

    @staticmethod
    def from_ctype(value):
        """Returns the enum type corresponding to the provided value.

        Parameters
        ==========
        value : int
            The integer value representing the input type according to DILL

        Returns
        =======
        InputType
            Enum value representing the correct InputType
        """

        from gremlin.util import log_sys_error

        if value == 1:
            return InputType.Axis
        elif value == 2:
            return InputType.Button
        elif value == 3:
            return InputType.Hat

        log_sys_error(f"Invalid DLL input type value received: {value:d}")
        return None


class DeviceActionType(Enum):
    """Represents the state change of a device."""

    Connected = 1
    Disconnected = 2

    @staticmethod
    def from_ctype(value):
        """Returns the enum type corresponding to the provided value.

        Parameters
        ==========
        value : int
            The integer value representing the action type according to DILL

        Returns
        =======
        DeviceActionType
            Enum value representing the correct DeviceAction
        """
        if value == 1:
            return DeviceActionType.Connected
        elif value == 2:
            return DeviceActionType.Disconnected
        else:
            raise DILLError(f"Invalid device action type {value:d}")


class InputEvent:
    """Holds information about a single event.

    An event is an axis, button, or hat changing its state. The type of
    input, the index, and the new value as well as device GUID are reported.
    """

    def __init__(self, data):
        """Creates a new instance.

        Parameters
        ==========
        data : _JoystickInputData
            The data received from DILL and to be held by this instance

        fix: if the type is not recognized, use a 0 Guid and handle nicely instead of throwing an error

        """

        input_type = InputType.from_ctype(data.input_type)
        self.native_digital = input_type in (InputType.Button, InputType.Hat)
        self.ema_stage = data.ema_stage if DILL.supports_axis_ema and input_type == InputType.Axis else 0
        if input_type:
            self.device_guid = GUID(data.device_guid)
            self.input_type = input_type
            self.input_index = int(data.input_index)
            self.value = int(data.value)
        else:
            self.device_guid = GUID.InvalidGuid()
            self.input_type = InputType.Button
            self.input_index = 0
            self.value = 0

    @classmethod
    def from_values(cls, device_guid, input_type, input_index, value):
        """Build an input sample from a joystick backend outside DirectInput."""
        event = cls.__new__(cls)
        event.native_digital = False
        event.device_guid = device_guid
        event.input_type = input_type
        event.input_index = input_index
        event.value = value
        return event

    def __str__(self) -> str:
        return f"InputEvent: GUID [{self.device_guid}] type: [{self.input_type}] index: [{self.input_index}] value: [{self.value}]"


class AxisMap:
    """Holds information about a single axis map entry.

    An AxisMap holds a mapping from an axis' sequential index to the actual
    descriptive DirectInput axis index.
    """

    def __init__(self, data=None):
        """Creates a new instance.

        Parameters
        ==========
        data : _AxisMap
            The data received from DILL and to be held by this instance
        """

        self.linear_index = 0
        self.axis_index = 0
        if data is not None:
            self.linear_index = data.linear_index
            self.axis_index = data.axis_index

    def getName(self) -> str:
        """gets the name of the axis based on its axis index"""
        axis_index = self.axis_index
        match axis_index:
            case 0:
                return ""
            case 1:
                return "(1) X"
            case 2:
                return "(2) Y"
            case 3:
                return "(3) Z"
            case 4:
                return "(4) RX"
            case 5:
                return "(5) RY"
            case 6:
                return "(6) RZ"
            case 7:
                return "(7) S1"
            case 8:
                return "(8) S2"

        return f"Invalid: {self.axis_index}"


class DeviceSummary:
    """Holds information about a single device.

    This summary holds static information about a single device's layout.
    """

    def __init__(self, data=None):
        """Creates a new instance.

        Parameters
        ==========
        data : _DeviceSummary
            The data received from DILL and to be held by this instance




        """
        import gremlin.types

        self._connected = False  # true if device is connected
        self._disabled = False  # true if the device is disabled in GremlinEx
        self._hard_disabled = False  # true if the device is out of spec or otherwise excluded by GEX
        self.axis_count = 0
        self.button_count = 0
        self.hat_count = 0
        self._is_virtual = None
        self.linear_id_map = {}  # map of linear ID to axis ID
        self.usage_page = 0  # HID usage page
        self.usage = 0  # HID usage
        self.axis_names = {}  # map of axis ID to axis name
        self.axismap_list = []
        self.axis_id_map = {}  # map of axis ID to linear ID
        self.input_enabled = False
        self.vjoy_id = -1  # native vJoy ID or the matching Maestro failover ID
        self.virtual_id = -1
        self.vendor_id = 0  # vendor ID
        self.product_id = 0  # product ID
        self.name = None
        self._device_type = gremlin.types.DeviceType.NotSet
        self._device_category = gremlin.types.DeviceCategory.NotSet
        self._is_gamepad = False  # true if the device is recognized as a gamepad
        self.data = {}  # tracked data for this device, example, stepped index data for an axis
        self._get_button_callback = None  # custom callback to read a button value from this device if a special device
        self._get_axis_callback = None  # custom callback to read an axis value from this device if a special device
        self._get_hat_callback = None  # custom callback to read a hat value if this device is a special device
        self.visible = True  # device is visible by default in the UI
        self._device_guid = None
        self._device_id = None
        if data is not None:
            self.device_guid = GUID(data.device_guid)

            self.vendor_id = data.vendor_id
            self.product_id = data.product_id
            self.joystick_id = data.joystick_id

            # map device subtypes
            if data.vendor_id == VJOY_VID and data.product_id == VJOY_PID:
                self._device_type = gremlin.types.DeviceType.VJoy
            elif self.vendor_id == 0x0001 and (
                0x4701 <= self.product_id <= 0x4800 or 0x4801 <= self.product_id <= 0x4804 or 0x4901 <= self.product_id <= 0x49FF
            ):
                # Current GEX joystick/gamepad/named-custom hardware families.
                # PID identifies a service device, not its assigned output slot.
                self._device_type = gremlin.types.DeviceType.Maestro
                self._is_virtual = True
                self.data["maestro_native_input"] = True
            elif data.vendor_id == MAESTRO_VID and self.product_id >= GEX_PID_BASE and self.product_id <= GEX_PID_MAX:
                self._device_type = gremlin.types.DeviceType.Maestro
                self.virtual_id = self.product_id - GEX_PID_BASE  # index of maestro is kept in the product ID
                self.data["maestro_native_input"] = True
            else:
                self._device_type = gremlin.types.DeviceType.Joystick

            # try various encodings of the byte string as it can be finicky
            encodings = ["utf-8", "unicode_escape", "latin-1"]
            self.name = ""
            for encoding in encodings:
                try:
                    name = data.name.decode(encoding, errors="replace")
                    self.name = name.replace("\ufffd", "")  # remove junk characters
                    break
                except Exception:
                    pass
            if not self.name:
                syslog.error(f"Unable to decode device name: {data.name} - contains invalid characters.  Defaulting.")
                self.name = f"Unable to decode {self.device_id} "

            if self.is_xinput:
                # DILL sends the tab label on the first line, followed by any alternate names.
                self.name, _, other_names = self.name.partition("\n")
                if other_names:
                    self.data["xinput_other_names"] = other_names

            # Older/custom Maestro drivers may expose cached product names and
            # placeholder VID/PID values. Only recognized legacy GEX descriptors
            # get this fallback; the name alone cannot classify other hardware.
            suffix = self.name.removeprefix(GEX_PRODUCT_STRING).strip()
            if (
                self._device_type == DeviceType.Joystick
                and (self.vendor_id, self.product_id) in ((0x0001, 0x0001), (0xFEED, 0x8010))
                and (self.name == GEX_PRODUCT_STRING or (self.name.startswith(GEX_PRODUCT_STRING + " ") and suffix.isdecimal()))
            ):
                self._device_type = DeviceType.Maestro
                self._is_virtual = True
                self.data["maestro_native_input"] = True

            self.axis_count = data.axis_count
            self.button_count = data.button_count
            self.hat_count = data.hat_count
            self.usage_page = data.usage_page
            self.usage = data.usage
            # Generic Desktop / Game Pad covers hardware and emulated pads,
            # including ViGEm devices enumerated through DirectInput.
            self.setGamepad(self.usage_page == 0x01 and self.usage == 0x05)

            logical_count = 0
            self.input_enabled = True  # allow usage as an input device by default for special and physical devices
            index = 0
            for am in data.axis_map:
                index += 1
                if am.axis_index == 0:
                    # no axis
                    continue

                axis_map = AxisMap(am)
                self.axismap_list.append(axis_map)
                axis_name = self.get_axis_name(am.axis_index)
                self.axis_id_map[am.axis_index] = am.linear_index
                self.linear_id_map[am.linear_index] = am.axis_index

                if not axis_name:
                    # axis name is not reporting in via directinput
                    axis_name = f"{index}"
                else:
                    logical_count += 1

                # syslog.info(f"\tAxis [{am.linear_index}] -> {axis_name}")
                self.axis_names[am.axis_index] = axis_name

            # auto disable invalid joystick devices that are not in spec
            self._hard_disabled = self.axis_count > 8 or self.button_count > 128 or self.hat_count > 4

            if self._hard_disabled:
                config = gremlin.config.Configuration()
                verbose = config.verbose_mode_inputs
                if verbose:
                    syslog.info(f"JOY: auto disabling device [{self.name}] id [{self.device_id}]: out of spec")

            # Fresh native summaries also feed the device tabs directly,
            # before joystick registry initialization assigns categories.
            self.device_category = DeviceCategory.Virtual if self.is_virtual else DeviceCategory.Physical

            self._connected = True  # if dinput data is provided, the device is marked as connected

    @property
    def key(self):
        """gets a unique key for this device"""
        if self.device_type == DeviceType.VJoy:
            return (self.vjoy_id, self.axis_count, self.button_count, self.hat_count)  # vjoy differentiates by input config
        return self.device_id

    @property
    def device_guid(self):
        return self._device_guid

    @device_guid.setter
    def device_guid(self, value):
        if isinstance(value, GUID):
            self._device_guid = value
        else:
            self._device_guid = GUID(value)
        self._device_id = str(self._device_guid)
        assert self._device_guid is not None, "device_guid must be set"
        if self._device_id == "53540000000000000000000000000000":
            pass

    @property
    def device_id(self):
        return self._device_id

    @device_id.setter
    def device_id(self, value):
        self.device_guid = value

    @property
    def enabled(self) -> bool:
        """true if the device is enabled (not manually disabled or out of spec)"""
        return not self.disabled

    def setAxisCallback(self, callback):
        """sets a custom axis callback to get an axis value (parameter is the axis number)"""
        self._get_axis_callback = callback

    def setButtonCallback(self, callback):
        """sets a custom button callback to get a button value (parameter is the button number)"""
        self._get_button_callback = callback

    def setHatCallback(self, callback):
        """sets a custom hat callback to get a hat value (parameter is the hat number)"""
        self._get_hat_callback = callback

    def set_space_mouse_layout(self, button_count):
        """Define the six SpaceMouse axes for live and offline summaries."""
        self._set_streamed_joystick_layout(DeviceType.SpaceMouse, ("X", "Y", "Z", "Roll", "Pitch", "Yaw"), button_count)

    def _set_streamed_joystick_layout(self, device_type, axis_names, button_count):
        self.device_type = device_type
        self.device_category = DeviceCategory.Physical
        self.axis_names = dict(enumerate(axis_names, 1))
        self.axis_count = len(self.axis_names)
        self.button_count = button_count
        self.hat_count = 0
        self.axis_id_map = {index: index for index in self.axis_names}
        self.linear_id_map = dict(self.axis_id_map)
        self.axismap_list = []
        for index in self.axis_names:
            axis_map = AxisMap()
            axis_map.axis_index = axis_map.linear_index = index
            self.axismap_list.append(axis_map)

    def get_button(self, button):
        """gets a button for this device"""
        position = self.hat_button_position(button)
        if position is not None:
            from gremlin.util import dill_hat_lookup, hat_index_to_tuple

            hat_id, offset = position
            return dill_hat_lookup.get(self.get_hat(hat_id)) == hat_index_to_tuple(offset)
        if self._get_button_callback:
            return self._get_button_callback(button)
        if self.is_special or self.device_type == DeviceType.SpaceMouse:
            return False
        return DILL.get_button(self.device_guid, button)

    def get_axis(self, axis):
        """gets an axis for this device"""
        if self._get_axis_callback:
            return self._get_axis_callback(axis)
        if self.device_type == DeviceType.SpaceMouse:
            return 0
        return DILL.get_axis(self.device_guid, axis)

    def get_axis_list(self) -> list:
        """gets the list of axis input ids for this device (1 based, skips unmapped axes)"""
        return list(self.axis_id_map.keys())

    def get_hat(self, hat):
        """gets a hat position for this device"""
        if self._get_hat_callback:
            return self._get_hat_callback(hat)
        return DILL.get_hat(self.device_guid, hat)

    def linear_index_from_assigned(self, index: int):
        """converts an assigned (display) axis index to the linear DINPUT axis"""
        assert index in self.axis_id_map, "invalid axis index"
        return self.axis_id_map[index]  # to linear

    def assigned_index_from_linear_(self, index: int):
        """converts from a linear DiNPUT axis to the display axis index"""
        assert index in self.linear_id_map, "invalid index"
        return self.linear_id_map[index]  # to axis

    def axis_sequence_to_input_id(self, zerobased_index: int):
        """zero based index to input ID for axes
        :param zerobased_index: zero based index to convert to an input ID
        """
        linear_id = zerobased_index + 1  # linear is 1 based
        if self.is_virtual and self.device_type != DeviceType.Loopback:
            # vjoy devices
            return linear_id
        if linear_id in self.linear_id_map:
            # mapped devices
            return self.linear_id_map[linear_id]

    @property
    def device_type(self):
        """device type"""
        return self._device_type

    @property
    def device_name(self) -> str:
        return self.name

    def setDeviceName(self, name: str):
        self.name = name

    @device_type.setter
    def device_type(self, value):
        if self._device_type != value:
            self._device_type = value
            self._is_virtual = None
            if self._device_category == DeviceCategory.Virtual and not self.is_virtual:
                self._device_category = DeviceCategory.Physical

    @property
    def device_category(self):
        """device category"""
        if self._device_category == DeviceCategory.Virtual and not self.is_virtual:
            return DeviceCategory.Physical
        return self._device_category

    @device_category.setter
    def device_category(self, value):
        if value == DeviceCategory.Virtual and not self.is_virtual:
            value = DeviceCategory.Physical
        self._device_category = value

    @property
    def is_special(self) -> bool:
        """true if the device is a special device"""
        return self._device_category in (DeviceCategory.Special, DeviceCategory.Config)

    @property
    def is_xinput(self):
        return (self.device_id or "").startswith(_XINPUT_SLOT_GUID_PREFIX)

    @property
    def is_gamepad(self) -> bool:
        """True if this hardware or virtual device is recognized as a gamepad."""
        return self._is_gamepad

    def setGamepad(self, is_gamepad: bool):
        self._is_gamepad = is_gamepad

    @property
    def is_config(self) -> bool:
        """true if the device is a configuration device"""
        return self._device_category == DeviceCategory.Config

    @property
    def disabled(self) -> bool:
        """true if the device is disabled manually or excluded by GEX logic"""
        return self._hard_disabled or self._disabled

    @disabled.setter
    def disabled(self, value: bool):
        self._disabled = value

    @property
    def connected(self) -> bool:
        """true if the device is connected"""
        if self.is_special and self.device_type != DeviceType.StarCitizen:
            # special devices are always connected
            return True
        return self._connected

    def setConnected(self, value: bool):
        self._connected = value

    @property
    def is_virtual(self):
        """Only vJoy and GEX-owned Maestro devices can be virtual."""
        return self._supports_virtual() and self._is_virtual is not False

    def _supports_virtual(self):
        """Require GEX native recognition or bridge ownership for Maestro."""
        return self.device_type in (DeviceType.VJoy, DeviceType.Loopback) or (
            self.device_type == DeviceType.Maestro and bool(self.data.get("maestro_native_input") or self.data.get("maestro_key"))
        )

    def setVirtual(self, is_virtual: bool):
        """Only supported GEX output providers can enable the virtual flag."""
        self._is_virtual = bool(is_virtual) and self._supports_virtual()
        if not self._is_virtual and self._device_category == DeviceCategory.Virtual:
            self._device_category = DeviceCategory.Physical

    def set_vjoy_id(self, vjoy_id: int):
        """Sets the vJoy id for this device summary.

        Settings the vJoy device id is necessary, as DILL cannot know these
        ids, and as such this has to be entered when DirectInput devices and
        vJoy devices are linked.

        A value of -1 indicates that the vJoy device id is not used for this device.
        For native vJoy devices, also sets virtual_id and the display name.
        Maestro devices retain their own slot and name; only the failover ID changes.

        Parameters
        ==========
        vjoy_id : int
            Index of the vJoy device corresponding to this DirectInput device, -1 if not used
        """
        assert self.is_virtual is True
        self.vjoy_id = vjoy_id
        if self.device_type != DeviceType.Maestro:
            self.virtual_id = vjoy_id
            self.name = f"VJoy {self.axis_count}/{self.button_count}/{self.hat_count} ({vjoy_id:d})"

    def get_axis_name(self, index: int, is_linear=False, short_name=False):
        """gets the axis name based on the input #"""
        if index is None:
            return "N/A"

        assert isinstance(index, int) and index > 0, f"invalid index: {index} - should be a 1 based integer"
        axis_id = self.linear_id_map.get(index) if is_linear else index
        label = self.data.get("axis_names", {}).get(axis_id)
        if label:
            return label if short_name else input_label(self, "axes", axis_id, label)

        if is_linear:
            input_id = self.getAxisLinearId(index)
        else:
            input_id = index
        if not short_name:
            return input_label(self, "axes", axis_id, f"Axis {self.getAxisName(input_id)}")

        match input_id:
            case 1:
                axis_name = "X"
            case 2:
                axis_name = "Y"
            case 3:
                axis_name = "Z"
            case 4:
                axis_name = "RX"
            case 5:
                axis_name = "RY"
            case 6:
                axis_name = "RZ"
            case 7:
                axis_name = "S1"
            case 8:
                axis_name = "S2"
            case _:
                axis_name = f"(unknown [{input_id}])"

        return axis_name

    @property
    def button_input_type(self) -> GremlinInputType:
        """Return the Gremlin input type for this device's numbered buttons."""
        if self.device_type == DeviceType.StarCitizen:
            return GremlinInputType.StarCitizen
        return GremlinInputType.JoystickButton

    def hat_button_position(self, input_id):
        """Decode a position button only if the corresponding hat exists."""
        if not isinstance(input_id, int) or input_id < 1000 or not self.hat_count:
            return None
        hat_id, offset = divmod(input_id, 1000)
        if offset <= 8 and hat_id in self.get_hat_input_ids() and input_id not in self.get_button_input_ids():
            return hat_id, offset
        return None

    def hat_button_ids(self, hat_id):
        """Keep existing user-defined Loopback buttons if their IDs overlap."""
        buttons = self.get_button_input_ids()
        base = hat_id * 1000
        return [index for index in range(base, base + 9) if index not in buttons]

    def get_mappable_button_ids(self):
        """Input mappings include hat positions. Hardware and output counts do not."""
        buttons = self.get_button_input_ids()
        if not self.hat_count:
            return buttons
        return [*buttons, *(index for hat in self.get_hat_input_ids() for index in self.hat_button_ids(hat))]

    def get_button_name(self, input_id):
        position = self.hat_button_position(input_id)
        if position is not None:
            hat_id, offset = position
            name = self.get_hat_input_name(hat_id)
            return f"{name} {self.get_hat_name(offset).title()}"
        label = self.data.get("button_names", {}).get(input_id, f"Button {input_id}")
        return input_label(self, "buttons", input_id, label)

    def get_button_input_ids(self):
        """Return defined button IDs, including sparse internal controls."""
        if self.device_type in (DeviceType.Loopback, DeviceType.StarCitizen):
            return self.data["button_names"].keys()
        return range(1, self.button_count + 1)

    def get_hat_input_ids(self):
        """Return defined hat IDs, including sparse Loopback controls."""
        if self.device_type == DeviceType.Loopback:
            return self.data.get("hat_names", {}).keys()
        return range(1, self.hat_count + 1)

    def get_hat_input_name(self, input_id):
        """Return the name of a hat control by ID."""
        name = input_name(self, "hats", input_id) or self.data.get("hat_names", {}).get(input_id, "")
        return (name or "").strip() or f"Hat {input_id}"

    def get_hat_name(self, input_id):
        import gremlin.util

        if isinstance(input_id, int):
            data = gremlin.util.hat_index_to_tuple(input_id)
        else:
            data = input_id  # tuple
        return gremlin.util.hat_tuple_to_direction(data)

    def axis_index_list(self) -> list:
        """returns the list of valid axis indices"""
        if self.device_type == DeviceType.Loopback:
            return list(self.axis_id_map)
        index_list = [data.axis_index for data in self.axismap_list if data.axis_index > 0]
        return index_list

    def getValidLinearIndices(self):
        """gets a list of valid linear axis indices for this device"""
        if self.axismap_list:
            return list(range(len(self.axismap_list)))
        return []

    def getAxisInputIdList(self):
        """gets the list of valid axis inputs"""
        return [input_id for input_id in self.axis_id_map]

    def getAxisInputId(self, linear_id: int, throw_on_missing=True):
        """Gets the input for the linear index
        :param index: 1 based linear index to get the mapped input ID for
        """
        assert linear_id > 0, "invalid linear id - must be 1 based"
        if linear_id in self.linear_id_map:
            return self.linear_id_map[linear_id]
        if throw_on_missing:
            raise ValueError(f"invalid linear axis id: {linear_id} for device {self.name}")
        return None

    def getAxisLinearId(self, axis_id: int):
        """gets the linear index for a given non linear axis id
        :param axis_id: axis id to get the linear index for"""
        assert axis_id > 0, "invalid axis id - must be 1 based"
        if axis_id in self.axis_id_map:
            return self.axis_id_map[axis_id]
        return None

    def update(self):
        """updates device connectivity"""
        if self.is_special:
            # nothing to update on special devices
            return

        # connection state
        if self.device_guid is not None:
            self._connected = DILL.device_exists(self.device_guid)
        else:
            self._connected = False

    def getAxisName(self, index: int, is_linear=False):
        """gets the name of the axis for a given axis index

        :param index: index
        :param is_linear: true if the index is the linear axis index (range 0 to axis_count), false if the axis identifier

        """
        assert isinstance(index, int) and index > 0, f"invalid index: {index} - should be a 1 based integer"
        axis_id = self.linear_id_map.get(index) if is_linear else index
        label = self.data.get("axis_names", {}).get(axis_id)
        if label:
            return label
        if self.device_type in (DeviceType.SpaceMouse, DeviceType.Loopback) and index in self.axis_names:
            return self.axis_names[index]
        try:
            am: AxisMap
            stub = ""
            if is_linear:
                if index in self.linear_id_map:
                    stub = f" L{index}"
                for am in self.axismap_list:
                    if am.linear_index == index:
                        return am.getName() + stub
            else:
                if self.connected:
                    if not self.axis_id_map or index not in self.axis_id_map:
                        return f"Axis[{index}]"
                    try:
                        if index in self.axis_id_map:
                            linear_id = self.axis_id_map[index]
                            stub = f" L{linear_id}"
                    except Exception:
                        return f"Axis [{index}]"

                    for am in self.axismap_list:
                        if not hasattr(am, "axis_index"):
                            syslog.error(f"Invalid data found for device : {self.name}")
                            syslog.error(f"axis map contains: {self.axismap_list}")
                            return None
                        if am.axis_index == index:
                            return am.getName() + stub
                    if not self.axismap_list and index in self.axis_names:
                        # special devices (ex: Maestro) have no DirectInput axis map: use the names they supply
                        return f"{self.axis_names[index]} ({index})"
                else:
                    return f"(disc. device) axis {index}"
        except Exception as e:
            syslog.error(f"GET AXIS NAME: unable to get axis name for device : {self.name}")
            syslog.error(f"{e!s}")
            syslog.error(f"{traceback.format_exc()}")

        return None

    def getAxisData(self):
        """gets the axis name pairs (input_id, axis_name, linear_index) for this device"""
        if labels := self.data.get("axis_names"):
            return [(axis, labels[axis], linear) for linear, axis in sorted(self.linear_id_map.items()) if axis in labels]
        am: AxisMap
        pairs = []
        for am in self.axismap_list:
            pairs.append((am.axis_index, am.getName(), am.linear_index))
            pairs.sort(key=lambda x: x[2])  # sort by linear index
        return pairs

    def getValidAxisInputIds(self):
        """gets the list of valid axis input IDs for the given device"""
        if self.data.get("axis_names"):
            return [axis for _, axis in sorted(self.linear_id_map.items()) if axis > 0]
        return [am.axis_index for am in self.axismap_list if am.axis_index > 0]

    def __hash__(self):
        return hash((self.device_guid, self.axis_count, self.button_count, self.hat_count))

    def __eq__(self, other):
        if self is other:
            return True
        if not isinstance(other, DeviceSummary):
            return NotImplemented
        return (self.device_guid, self.vendor_id, self.product_id, self.axis_count, self.button_count, self.hat_count) == (
            other.device_guid,
            other.vendor_id,
            other.product_id,
            other.axis_count,
            other.button_count,
            other.hat_count,
        )

    @property
    def hashkey(self):
        """gets the hash key for virtual devices"""
        return (self.axis_count, self.button_count, self.hat_count)

    def to_html(self) -> str:
        """html representation of the device"""
        from gremlin.reporting import ReportTable

        table = ReportTable(cellpadding=4)
        table.addField("Name", self.name)
        table.addField("Type", DeviceType.to_display_name(self.device_type))
        table.addField("Device ID", self.device_id)
        table.addField("Vendor ID", f"0x{self.vendor_id:x}" if self.vendor_id else "N/A")
        table.addField("Product ID", f"0x{self.product_id:x}" if self.product_id else "N/A")
        if self.axis_count:
            table.addField("Axis Count", self.axis_count)
        if self.button_count:
            table.addField("Button Count", self.button_count)
        if self.hat_count:
            table.addField("Hat Count", self.hat_count)

        return table.to_html()

    def __str__(self):
        vjoy_stub = f"VjoyID: {self.vjoy_id}" if self.vjoy_id != -1 else ""
        vendor_string = f"0x{self.vendor_id:x}" if self.vendor_id else "N/A"
        product_string = f"0x{self.product_id:x}" if self.product_id else "N/A"
        return f"Device: {self.name} {self.device_id} Type: [{self.device_type.name}]  Connected: {self.connected} Axis: {self.axis_count} Buttons: {self.button_count} Hats: {self.hat_count} Vendor: {vendor_string} Product: {product_string} Virtual: {self.is_virtual} {vjoy_stub}"


class _DillAbiInfo(ctypes.Structure):
    """Fixed-width API 2 layout description, checked before passing structs."""

    _fields_ = [
        (name, ctwt.DWORD)
        for name in (
            "api_version",
            "struct_size",
            "guid_size",
            "device_summary_size",
            "input_data_size",
            "axis_map_size",
            "usage_page_offset",
            "usage_offset",
            "input_type_offset",
            "input_index_offset",
            "input_value_offset",
        )
    ]


C_EVENT_CALLBACK = ctypes.CFUNCTYPE(None, _JoystickInputData)
C_DEVICE_CHANGE_CALLBACK = ctypes.CFUNCTYPE(None, _DeviceSummary, ctypes.c_uint8)


class DILL:
    """Exposes functions of the DILL library in an easy to use manner."""

    # Attempt to find the correct location of the dll for development
    # and installed use cases.
    _dll = None
    version = None

    # true if initialized

    initialized = False
    API_VERSION = 0x00020000
    supports_axis_ema = False
    supports_input_mutes = False
    _LogCallback = ctypes.CFUNCTYPE(None, ctwt.DWORD, ctypes.c_void_p, ctypes.c_size_t)
    _log_callback = None

    class _InputMute(ctypes.Structure):
        _fields_ = [("device_guid", _GUID), ("type", ctwt.DWORD), ("index", ctwt.DWORD)]

    snapshot_generation = 0
    _lifecycle_lock = threading.RLock()
    _retired_callbacks: ClassVar[list] = []  # keep ctypes trampolines alive until native threads have joined

    # Storage for the callback functions
    device_change_callback_fn = None
    input_event_callback_fn = None

    # Declare argument and return types for all the functions
    # exposed by the dll
    api_functions = {  # noqa: RUF012
        "init": {"arguments": [], "returns": ctwt.BOOL},
        "shutdown": {"arguments": [], "returns": ctwt.BOOL},
        "is_initialized": {"arguments": [], "returns": ctwt.BOOL},
        "is_worker_thread": {"arguments": [], "returns": ctwt.BOOL},
        "get_api_version": {"arguments": [], "returns": ctwt.DWORD},
        "get_abi_info": {"arguments": [ctypes.POINTER(_DillAbiInfo), ctypes.c_size_t], "returns": ctwt.BOOL},
        "get_last_error_code": {"arguments": [], "returns": ctwt.LONG},
        "get_last_error_message": {"arguments": [ctypes.POINTER(ctypes.c_char), ctypes.c_size_t], "returns": ctypes.c_size_t},
        "get_device_snapshot": {
            "arguments": [ctypes.POINTER(_DeviceSummary), ctypes.c_size_t, ctypes.POINTER(ctypes.c_size_t), ctypes.POINTER(ctypes.c_uint64)],
            "returns": ctwt.BOOL,
        },
        "get_device_error": {"arguments": [_GUID], "returns": ctwt.LONG},
        "set_input_event_callback": {"arguments": [C_EVENT_CALLBACK], "returns": None},
        "set_device_change_callback": {
            "arguments": [C_DEVICE_CHANGE_CALLBACK],
            "returns": None,
        },
        "get_device_information_by_index": {
            "arguments": [ctypes.c_size_t],
            "returns": _DeviceSummary,
        },
        "get_device_information_by_guid": {
            "arguments": [_GUID],
            "returns": _DeviceSummary,
        },
        "get_device_count": {"arguments": [], "returns": ctypes.c_size_t},
        "device_exists": {"arguments": [_GUID], "returns": ctypes.c_bool},
        "get_axis": {"arguments": [_GUID, ctwt.DWORD], "returns": ctwt.LONG},
        "get_button": {"arguments": [_GUID, ctwt.DWORD], "returns": ctypes.c_bool},
        "get_hat": {"arguments": [_GUID, ctwt.DWORD], "returns": ctwt.LONG},
    }

    @staticmethod
    def _ensure_owner_thread():
        # Never wait on a Python lifecycle lock from a native callback while
        # the owner could be joining that same callback during shutdown.
        if DILL._dll is not None and DILL._dll.is_worker_thread():
            raise DILLError("DILL lifecycle and callback registration must run outside native callbacks")

    @staticmethod
    def _native_error(library=None):
        library = library if library is not None else DILL._dll
        code = library.get_last_error_code() & 0xFFFFFFFF
        message = ctypes.create_string_buffer(512)
        library.get_last_error_message(message, len(message))
        detail = message.value.decode("utf-8", errors="replace")
        return f"{detail or 'Native DILL operation failed'} (0x{code:08X})"

    @staticmethod
    def _validate_abi(library):
        try:
            library.get_api_version.argtypes = []
            library.get_api_version.restype = ctwt.DWORD
            version = library.get_api_version()
            if version != DILL.API_VERSION:
                raise DILLError(f"Incompatible DILL API: expected 0x{DILL.API_VERSION:08X}, received 0x{version:08X}")
            library.get_abi_info.argtypes = [ctypes.POINTER(_DillAbiInfo), ctypes.c_size_t]
            library.get_abi_info.restype = ctwt.BOOL
            info = _DillAbiInfo()
            if not library.get_abi_info(ctypes.byref(info), ctypes.sizeof(info)):
                raise DILLError("DILL rejected the ABI description size")
        except AttributeError as error:
            raise DILLError("DILL API 2 is required; rebuild dill.dll from the updated dinput repository") from error
        expected = {
            "api_version": DILL.API_VERSION,
            "struct_size": ctypes.sizeof(_DillAbiInfo),
            "guid_size": ctypes.sizeof(_GUID),
            "device_summary_size": ctypes.sizeof(_DeviceSummary),
            "input_data_size": ctypes.sizeof(_JoystickInputData),
            "axis_map_size": ctypes.sizeof(_AxisMap),
            "usage_page_offset": _DeviceSummary.usage_page.offset,
            "usage_offset": _DeviceSummary.usage.offset,
            "input_type_offset": _JoystickInputData.input_type.offset,
            "input_index_offset": _JoystickInputData.input_index.offset,
            "input_value_offset": _JoystickInputData.value.offset,
        }
        mismatches = [f"{name}: expected {value}, received {getattr(info, name)}" for name, value in expected.items() if getattr(info, name) != value]
        if mismatches:
            raise DILLError("Incompatible DILL structure layout: " + "; ".join(mismatches))

    @staticmethod
    def _log_diagnostic(level, address, length):
        """Receive an unformatted spdlog payload on DILL's diagnostic worker."""
        import logging

        levels = (logging.DEBUG, logging.DEBUG, logging.INFO, logging.WARNING, logging.ERROR, logging.CRITICAL)
        try:
            payload = ctypes.string_at(address, length)
            try:
                message = payload.decode("utf-8")
            except UnicodeDecodeError:
                # Some DirectInput device names still use the Windows ANSI code page.
                message = payload.decode("mbcs", errors="replace")
            syslog.log(levels[level] if level < len(levels) else logging.INFO, "DILL: %s", message)
        except Exception:
            # Logging failures must never escape a ctypes callback.
            return

    @staticmethod
    def _start_library(library):
        DILL._validate_abi(library)
        DILL.initialize_capi(library)
        DILL._dll = library  # Worker-thread guard must work during startup callbacks.
        # Install before init so errors during device discovery reach system.log.
        if hasattr(library, "set_log_callback"):
            callback = DILL._LogCallback(DILL._log_diagnostic)
            if library.set_log_callback(callback):
                DILL._log_callback = callback
            else:
                syslog.warning("DILL: log forwarding unavailable, using dill_debug.txt. %s", DILL._native_error(library))
        if not library.init():
            # Native rollback joins the diagnostic worker before returning.
            DILL._log_callback = None
            raise DILLError(DILL._native_error(library))

    @staticmethod
    def init():
        """Start DILL once; restart the retained library after a clean shutdown."""
        from pathlib import Path

        from gremlin.util import get_dll_version

        DILL._ensure_owner_thread()
        with DILL._lifecycle_lock:
            if DILL.initialized:
                if DILL._dll.is_initialized():
                    return
                # A worker requested a stop. Drain its pending diagnostics before restarting.
                DILL.shutdown()
            library = DILL._dll
            if library is None:
                dll_path = Path(__file__).parent / "dill.dll"
                if not dll_path.is_file():
                    dll_path = dll_path.parent.parent / "dill.dll"
                if not dll_path.is_file():
                    raise DILLError(f"Unable to continue: missing DLL {dll_path}")
                DILL.version = get_dll_version(str(dll_path))
                try:
                    library = ctypes.cdll.LoadLibrary(str(dll_path))
                except OSError as error:
                    raise DILLError(f"Unable to load DirectInput library {dll_path}: {error}") from error
            DILL._start_library(library)
            DILL.initialized = True

    @staticmethod
    def shutdown():
        """Join native threads before releasing Python callback trampolines."""
        DILL._ensure_owner_thread()
        with DILL._lifecycle_lock:
            if DILL._dll is not None and not DILL._dll.shutdown():
                raise DILLError(DILL._native_error())
            DILL.initialized = False
            DILL.snapshot_generation = 0
            DILL._log_callback = None
            DILL.input_event_callback_fn = None
            DILL.device_change_callback_fn = None
            DILL._retired_callbacks.clear()

    @staticmethod
    def reset():
        """force a DINPUT re-enumeration"""
        DILL.dumpDevices()

    @staticmethod
    def dumpDevices():
        """Log one consistent native device snapshot."""
        syslog.info("DILL: device detection summary")
        for index, device in enumerate(DILL.getDevices()):
            syslog.info(f"\tIndex: [{index}] {device!s}")
        syslog.info("DILL: end device detection summary")

    @staticmethod
    def set_input_mutes(rules):
        """Replace the complete list of (device ID, native type, physical index) rules."""
        if not DILL.initialized or not DILL.supports_input_mutes:
            return False
        rows = (DILL._InputMute * len(rules))(*(DILL._InputMute(_GUID.from_uuid(key), kind, index) for key, kind, index in rules))
        if not DILL._dll.set_input_mutes(rows, len(rows)):
            raise DILLError(DILL._native_error())
        return True

    @staticmethod
    def is_input_muted(guid, kind, index):
        """Check synthesized inputs which do not pass through the native callback."""
        return bool(DILL.initialized and DILL.supports_input_mutes and DILL._dll.is_input_muted(guid.ctypes, kind, index))

    @staticmethod
    def get_default_mute(guid):
        if DILL.initialized and DILL.supports_input_mutes:
            return DILL._dll.get_default_mute(guid.ctypes)
        return 0

    @staticmethod
    def get_device_identities(device_guids):
        """Read the Windows interface/container identities for native devices."""
        from .device_identity import get_device_identities

        return get_device_identities(device_guids)

    @staticmethod
    def getDevices() -> list[DeviceSummary]:
        """Copy the live inventory atomically; retry if its buffer needs to grow."""
        if not DILL.initialized:
            return []
        capacity = 32
        for _ in range(4):
            rows = (_DeviceSummary * capacity)()
            count, generation = ctypes.c_size_t(), ctypes.c_uint64()
            if DILL._dll.get_device_snapshot(rows, capacity, ctypes.byref(count), ctypes.byref(generation)):
                if count.value > capacity:
                    raise DILLError("DILL returned an invalid snapshot count")
                DILL.snapshot_generation = generation.value
                devices = [DeviceSummary(rows[index]) for index in range(count.value)]
                if DILL.supports_input_mutes:
                    for device in devices:
                        device.data["default_mute"] = DILL.get_default_mute(device.device_guid)
                return devices
            if DILL._dll.get_last_error_code() & 0xFFFFFFFF != 0x8007007A:
                raise DILLError(DILL._native_error())
            capacity = max(capacity * 2, count.value)
        raise DILLError("DILL device inventory kept growing while reading a snapshot; retry the refresh")

    @staticmethod
    def getMaestroDevices() -> list[DeviceSummary]:
        return [device for device in DILL.getDevices() if device.device_type == DeviceType.Maestro]

    @staticmethod
    def getVjoyDeviceMap() -> dict:
        return {device.vjoy_id: device for device in DILL.getDevices() if device.device_type == DeviceType.VJoy}

    @staticmethod
    def getVirtualDeviceMap() -> dict:
        return {device.virtual_id: device for device in DILL.getDevices() if device.is_virtual and device.device_type in (DeviceType.VJoy, DeviceType.Maestro)}

    @staticmethod
    def get_device_error(guid) -> int:
        """Return the last native HRESULT for a device, as an unsigned code."""
        return DILL._dll.get_device_error(guid.ctypes) & 0xFFFFFFFF

    @staticmethod
    def _set_callback(attribute, callback_type, native_setter, callback):
        DILL._ensure_owner_thread()
        with DILL._lifecycle_lock:
            previous = getattr(DILL, attribute)
            replacement = callback_type(callback) if callback is not None else None
            if previous is not None:
                DILL._retired_callbacks.append(previous)
            native_setter(replacement if replacement is not None else callback_type())
            setattr(DILL, attribute, replacement)

    @staticmethod
    def set_input_event_callback(callback):
        DILL._set_callback("input_event_callback_fn", C_EVENT_CALLBACK, DILL._dll.set_input_event_callback, callback)

    @staticmethod
    def set_device_change_callback(callback):
        DILL._set_callback("device_change_callback_fn", C_DEVICE_CHANGE_CALLBACK, DILL._dll.set_device_change_callback, callback)

    @staticmethod
    def get_device_count():
        """Returns the number of connected devices.

        Return
        ======
        int
            The number of devices connected.
        """
        return DILL._dll.get_device_count()

    @staticmethod
    def get_device_information_by_index(index):
        """Returns device information for the given index.

        Parameters
        ==========
        index : int
            The index of the device for which to return information.

        Return
        ======
        DeviceSummary
            Structure containing detailed information about the desired device.
        """
        return DeviceSummary(DILL._dll.get_device_information_by_index(index))

    @staticmethod
    def get_device_information_by_guid(guid):
        """Returns device information for the given GUID.

        Parameters
        ==========
        guid : GUID
            The GUID of the device for which to return information.

        Return
        ======
        DeviceSummary
            Structure containing detailed information about the desired device.
        """
        return DeviceSummary(DILL._dll.get_device_information_by_guid(guid.ctypes))

    @staticmethod
    def get_axis(guid, index):
        """Returns the state of the specified axis for a specific device.

        Parameters
        ==========
        guid : GUID
            GUID of the device of interest.
        index : int
            Index of the axis to return the value of.

        Return
        ======
        float
            Current value of the specific axis for the desired device.
        """

        return DILL._dll.get_axis(guid.ctypes, index)

    @staticmethod
    def get_button(guid, index):
        """Returns the state of the specified button for a specific device.

        Parameters
        ==========
        guid : GUID
            GUID of the device of interest.
        index : int
            Index of the button to return the value of.

        Return
        ======
        bool
            Current value of the specific button for the desired device.
        """
        return DILL._dll.get_button(guid.ctypes, index)

    @staticmethod
    def get_hat(guid, index):
        """Returns the state of the specified hat for a specific device.

        Parameters
        ==========
        guid : GUID
            GUID of the device of interest.
        index : int
            Index of the hat to return the value of.

        Return
        ======
        int
            Current value of the specific hat for the desired device.
        """
        return DILL._dll.get_hat(guid.ctypes, index)

    @staticmethod
    def get_device_name(guid):
        """Returns the name of the device specified by the provided GUID.

        Parameters
        ==========
        guid : GUID
            GUID of the device of which to return the name

        Return
        ======
        str
            Name of the specified device.
        """
        info = DeviceSummary(DILL._dll.get_device_information_by_guid(guid.ctypes))
        return info.name

    @staticmethod
    def device_exists(guid):
        """Returns whether or not a specific device is connected.

        Parameters
        ==========
        guid : GUID
            GUID of the device to check whether or not it is connected

        Return
        ======
        bool
            True if the device is connected, False otherwise.
        """
        return DILL._dll.device_exists(guid.ctypes)

    @staticmethod
    def set_axis_ema_parameters(
        smoothing_factor=0.25,
        change_threshold=0.01,
        min_interval_ms=10.0,
        settle_interval_ms=25.0,
        settle_tolerance=1.0,
        large_jump_ratio=0.015,
        output_delay_ms=1.0,
        output_delta=0.001,
    ):
        """Update all native axes without losing pending settling checks. False indicates an older DLL."""
        if not DILL.supports_axis_ema:
            return False
        if not DILL._dll.set_axis_ema_parameters(
            smoothing_factor, change_threshold, min_interval_ms, settle_interval_ms, settle_tolerance, large_jump_ratio, output_delay_ms, output_delta
        ):
            raise DILLError(DILL._native_error())
        return True

    @staticmethod
    def set_axis_ema_enabled(enabled):
        """Select filtered or raw native callbacks. Direct get_axis reads always remain raw."""
        if not DILL.supports_axis_ema:
            return False
        if not DILL._dll.set_axis_ema_enabled(bool(enabled)):
            raise DILLError(DILL._native_error())
        return True

    @staticmethod
    def reset_axis_ema():
        if DILL.supports_axis_ema:
            DILL._dll.reset_axis_ema()

    @staticmethod
    def initialize_capi(library=None):
        """Initializes the functions as class methods."""
        library = library if library is not None else DILL._dll
        if hasattr(library, "set_log_callback"):
            library.set_log_callback.argtypes = [DILL._LogCallback]
            library.set_log_callback.restype = ctwt.BOOL
        DILL.supports_input_mutes = all(hasattr(library, name) for name in ("set_input_mutes", "get_default_mute", "is_input_muted"))
        if DILL.supports_input_mutes:
            library.set_input_mutes.argtypes = [ctypes.POINTER(DILL._InputMute), ctypes.c_size_t]
            library.set_input_mutes.restype = ctwt.BOOL
            library.get_default_mute.argtypes = [_GUID]
            library.get_default_mute.restype = ctwt.DWORD
            library.is_input_muted.argtypes = [_GUID, ctwt.DWORD, ctwt.DWORD]
            library.is_input_muted.restype = ctwt.BOOL
        DILL.supports_axis_ema = all(hasattr(library, name) for name in ("set_axis_ema_parameters", "set_axis_ema_enabled", "reset_axis_ema"))
        if DILL.supports_axis_ema:
            library.set_axis_ema_parameters.argtypes = [ctypes.c_double] * 8
            library.set_axis_ema_parameters.restype = ctwt.BOOL
            library.set_axis_ema_enabled.argtypes = [ctwt.BOOL]
            library.set_axis_ema_enabled.restype = ctwt.BOOL
            library.reset_axis_ema.argtypes = []
            library.reset_axis_ema.restype = None
        for fn_name, params in DILL.api_functions.items():
            try:
                dll_fn = getattr(library, fn_name)
            except AttributeError as error:
                raise DILLError(f"DILL API 2 export is missing: {fn_name}") from error
            if "arguments" in params:
                dll_fn.argtypes = params["arguments"]
            if "returns" in params:
                dll_fn.restype = params["returns"]


@atexit.register
def _shutdown_dill():
    # Startup can end before EventListener takes ownership of the native threads.
    if DILL.initialized:
        DILL.shutdown()
