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

import enum
import os
import shutil
import threading
import time
import traceback

from lxml import etree
from psygnal import Signal
from PySide6 import QtCore

from gremlin.module_conditions import module_conditions
from gremlin.singleton_decorator import SingletonDecorator
from gremlin.telemetry.simconnect import SimConnectTelemetry
from gremlin.util import ansiFail, ansiOk

from .SimConnect import *
from .SimConnect.Enum import *
from .SimConnect.SimConnect import *

# from .SimConnect.MobiFlight import *
from .SimConnect.SimConnectBridge import *

syslog = logging.getLogger("system")


class DataThreadingEvent(threading.Event):
    """a threading event that can support a data value"""

    def __init__(self):
        super().__init__()
        self.data = None


class SimconnectCommand(enum.IntEnum):
    """internal commands"""

    SyncAircraftMode = auto()  # synchronizes the profile mode with the current aircraft

    @staticmethod
    def to_enum(value):
        return _simconnect_command_to_enum[value]

    @staticmethod
    def to_string(value):
        return _simconnect_command_to_string[value]

    @staticmethod
    def to_display_name(value):
        return _simconnect_command_description[value]


_simconnect_command_to_enum = {
    "sync_aicraft": SimconnectCommand.SyncAircraftMode,
}

_simconnect_command_description = {SimconnectCommand.SyncAircraftMode: "Synchronize profile mode with aircraft"}

_simconnect_command_to_string = {
    SimconnectCommand.SyncAircraftMode: "sync_aircraft",
}


""" full axis range commands -16883 to + 16383 """
_simconnect_full_range = [
    "AXIS_THROTTLE_SET",
    "AXIS_THROTTLE1_SET",
    "AXIS_THROTTLE2_SET",
    "AXIS_THROTTLE3_SET",
    "AXIS_THROTTLE4_SET",
    "AXIS_LEFT_BRAKE_SET",
    "AXIS_RIGHT_BRAKE_SET",
    "AXIS_MIXTURE_SET",
    "AXIS_MIXTURE1_SET",
    "AXIS_MIXTURE2_SET",
    "AXIS_MIXTURE3_SET",
    "AXIS_MIXTURE4_SET",
    "AXIS_PROPELLER_SET",
    "AXIS_PROPELLER1_SET",
    "AXIS_PROPELLER2_SET",
    "AXIS_PROPELLER3_SET",
    "AXIS_PROPELLER4_SET",
    "AXIS_ELEVATOR_SET",
    "AXIS_AILERONS_SET",
    "AXIS_RUDDER_SET",
    "AXIS_ELEV_TRIM_SET",
    "AXIS_SPOILER_SET",
    "AXIS_FLAPS_SET",
    "AXIS_SLEW_AHEAD_SET",
    "AXIS_SLEW_SIDEWAYS_SET",
    "AXIS_SLEW_HEADING_SET",
    "AXIS_SLEW_ALT_SET",
    "AXIS_SLEW_BANK_SET",
    "AXIS_SLEW_PITCH_SET",
    "AXIS_PAN_PITCH",
    "AXIS_PAN_HEADING",
    "AXIS_PAN_TILT",
]

""" half axis range commands 0..16384"""
_simconnect_half_range = [
    "THROTTLE1_SET",
    "THROTTLE2_SET",
    "THROTTLE3_SET",
    "THROTTLE4_SET",
    "AXIS_THROTTLE_SET",
    "THROTTLE_SET",
    "MIXTURE1_SET",
    "MIXTURE2_SET",
    "MIXTURE3_SET",
    "MIXTURE4_SET",
    "PROP_PITCH1_SET",
    "PROP_PITCH2_SET",
    "PROP_PITCH3_SET",
    "PROP_PITCH4_SET",
    "SPOILERS_SET",
    "FLAPS_SET",
    "ELEVATOR_TRIM_SET",
]

""" angle range commands 0..360"""
_simconnect_angle_range = [
    "VOR1_SET",
    "VOR2_SET",
    "ADF_CARD_SET",
    "KEY_TUG_HEADING",
]

""" EGT range comamnds 0..32767 """
_simconnect_egt_range = ["EGT1_SET", "EGT2_SET", "EGT3_SET", "EGT4_SET", "EGT_SET"]


class SimConnectActionMode(enum.Enum):
    """simconnect action output mode"""

    NotSet = (0,)
    Ranged = (1,)  # output varies with input axis
    Trigger = (2,)  # output is a trigger (no value sent)
    SetValue = (3,)  # output sets a number value
    Gated = (4,)  # output of axis is gated - the position of the axis is not linear
    GetValue = (4,)  # gets a value from simconnect

    @staticmethod
    def to_string(value):
        if value in _simconnect_action_mode_to_string_lookup.keys():
            return _simconnect_action_mode_to_string_lookup[value]
        return "none"

    @staticmethod
    def to_enum(value, validate=True):
        if value is None or value.casefold() == "none":
            return SimConnectActionMode.NotSet
        if value in _simconnect_action_mode_to_enum_lookup.keys():
            return _simconnect_action_mode_to_enum_lookup[value]
        if validate:
            raise gremlin.error.GremlinError(f"Invalid type in action mode lookup: {value}")
        return SimConnectActionMode.NotSet

    @staticmethod
    def to_display(value):
        return _simconnect_action_mode_to_display_lookup[value]


_simconnect_action_mode_to_display_lookup = {
    SimConnectActionMode.NotSet: "N/A",
    SimConnectActionMode.Gated: "Gated",
    SimConnectActionMode.Ranged: "Ranged",
    SimConnectActionMode.Trigger: "Trigger",
    SimConnectActionMode.SetValue: "SetValue",
    SimConnectActionMode.GetValue: "GetValue",
}


class SimConnectTriggerMode(enum.Enum):
    """trigger modes for boolean actions"""

    NotSet = 0  # not set
    TurnOn = 1  # enable or turn on
    TurnOff = 2  # disable or turn off
    Toggle = 3  # toggle
    NoOp = 4  # send nothing (trigger command only)
    InputValue = 5  # send value as the parameter (used for buttons)
    Pulse = 6  # pulse the command

    @staticmethod
    def to_string(value):
        if value in _trigger_mode_to_string.keys():
            return _trigger_mode_to_string[value]
        return "none"

    @staticmethod
    def to_enum(value, validate=True):
        if value in _trigger_mode_to_enum.keys():
            return _trigger_mode_to_enum[value]
        if validate:
            raise gremlin.error.GremlinError(f"Invalid type in trigger lookup: {value}")
        return SimConnectTriggerMode.NotSet

    @staticmethod
    def to_display(value):
        return _trigger_mode_to_display[value]


_trigger_mode_to_string = {
    SimConnectTriggerMode.NotSet: "none",
    SimConnectTriggerMode.Toggle: "toggle",
    SimConnectTriggerMode.TurnOff: "off",
    SimConnectTriggerMode.TurnOn: "on",
    SimConnectTriggerMode.NoOp: "noop",
    SimConnectTriggerMode.InputValue: "input_value",
}


_trigger_mode_to_display = {
    SimConnectTriggerMode.NotSet: "N/A",
    SimConnectTriggerMode.Toggle: "Toggle",
    SimConnectTriggerMode.TurnOff: "Off",
    SimConnectTriggerMode.TurnOn: "On",
    SimConnectTriggerMode.NoOp: "NoOp",
    SimConnectTriggerMode.InputValue: "Input Value",
}

_trigger_mode_to_enum = {
    "none": SimConnectTriggerMode.NotSet,
    "toggle": SimConnectTriggerMode.Toggle,
    "off": SimConnectTriggerMode.TurnOff,
    "on": SimConnectTriggerMode.TurnOn,
    "noop": SimConnectTriggerMode.NoOp,
    "input_value": SimConnectTriggerMode.InputValue,
}


class SimConnectCommandType(enum.Enum):
    NotSet = 0
    Event = 1  # request event
    Request = 2  # request data
    SimVar = 3  # set simvar
    Calculator = 4  # RPN expression via the bridge
    LVar = 5  # LVAR command via simconnect (floating point data only)

    @staticmethod
    def to_string(value: SimConnectCommandType) -> str:
        if value in _command_type_to_string_map.keys():
            return _command_type_to_string_map[value]
        return None

    @staticmethod
    def to_enum(value: str) -> SimConnectCommandType:
        if value in _command_type_to_enum_map:
            return _command_type_to_enum_map[value]
        return None


_command_type_to_string_map = {
    SimConnectCommandType.NotSet: "notset",
    SimConnectCommandType.Event: "event",
    SimConnectCommandType.Request: "request",
    SimConnectCommandType.SimVar: "simvar",
    SimConnectCommandType.Calculator: "rpn",
    SimConnectCommandType.LVar: "lvar",
}

_command_type_to_enum_map = {
    "notset": SimConnectCommandType.NotSet,
    "event": SimConnectCommandType.Event,
    "request": SimConnectCommandType.Request,
    "lvar": SimConnectCommandType.Calculator,
    "rpn": SimConnectCommandType.Calculator,
    "avar": SimConnectCommandType.Calculator,
    "simvar": SimConnectCommandType.SimVar,
    "lvar": SimConnectCommandType.LVar,
}


_simconnect_action_mode_to_string_lookup = {
    SimConnectActionMode.NotSet: "none",
    SimConnectActionMode.Ranged: "ranged",
    SimConnectActionMode.Trigger: "trigger",
    SimConnectActionMode.SetValue: "value",
    SimConnectActionMode.Gated: "gated",
}

_simconnect_action_mode_to_enum_lookup = {
    "none": SimConnectActionMode.NotSet,
    "ranged": SimConnectActionMode.Ranged,
    "trigger": SimConnectActionMode.Trigger,
    "value": SimConnectActionMode.SetValue,
    "gated": SimConnectActionMode.Gated,
}


class SimConnectEventCategory(enum.Enum):
    """command categories for events"""

    NotSet = (0,)
    Engine = (1,)
    FlightControls = (2,)
    AutoPilot = (3,)
    FuelSystem = (4,)
    FuelSelection = (5,)
    Instruments = (6,)
    Lights = (7,)
    Failures = (8,)
    MiscellaneousSystems = (9,)
    NoseWheelSteering = (10,)
    CabinPressure = (11,)
    Catapult = (12,)
    Helicopter = (13,)
    SlingsAndHoists = (14,)
    SlewSystem = (15,)
    ViewSystem = (16,)
    FreezingPosition = (17,)
    MissionKeys = (18,)
    ATC = (19,)
    Multiplayer = 20

    @staticmethod
    def to_string(value):
        try:
            return _simconnect_event_category_to_string_lookup[value]
        except KeyError:
            raise gremlin.error.GremlinError(f"Invalid type in lookup: {value}")

    @staticmethod
    def to_enum(value, validate=True):
        if value in _simconnect_event_category_to_enum_lookup.keys():
            return _simconnect_event_category_to_enum_lookup[value]
        if validate:
            raise gremlin.error.GremlinError(f"Invalid type in lookup: {value}")
        return SimConnectEventCategory.NotSet

    @staticmethod
    def to_list():
        """generates all categories as a list"""
        return [item for item in SimConnectEventCategory]

    @staticmethod
    def to_list_tuple():
        return [(SimConnectEventCategory.to_string(item), item) for item in SimConnectEventCategory]


_simconnect_event_category_to_string_lookup = {
    SimConnectEventCategory.NotSet: "None",
    SimConnectEventCategory.Engine: "Engine",
    SimConnectEventCategory.FlightControls: "Flight Controls",
    SimConnectEventCategory.AutoPilot: "Autopilot",
    SimConnectEventCategory.FuelSystem: "Fuel System",
    SimConnectEventCategory.FuelSelection: "Fuel Selection",
    SimConnectEventCategory.Instruments: "Instruments",
    SimConnectEventCategory.Lights: "Lights",
    SimConnectEventCategory.Failures: "Failures",
    SimConnectEventCategory.MiscellaneousSystems: "Miscellaneous Systems",
    SimConnectEventCategory.NoseWheelSteering: "Nosewheel Steering",
    SimConnectEventCategory.CabinPressure: "Cabin Pressure",
    SimConnectEventCategory.Catapult: "Catapult",
    SimConnectEventCategory.Helicopter: "Helicopter",
    SimConnectEventCategory.SlingsAndHoists: "Slings and Hoists",
    SimConnectEventCategory.SlewSystem: "Slew System",
    SimConnectEventCategory.ViewSystem: "View System",
    SimConnectEventCategory.FreezingPosition: "Freezing Position",
    SimConnectEventCategory.MissionKeys: "Mission Keys",
    SimConnectEventCategory.ATC: "ATC",
    SimConnectEventCategory.Multiplayer: "Multiplayer",
}

_simconnect_event_category_to_enum_lookup = {
    "None": SimConnectEventCategory.NotSet,
    "Engine": SimConnectEventCategory.Engine,
    "Flight Controls": SimConnectEventCategory.FlightControls,
    "Autopilot": SimConnectEventCategory.AutoPilot,
    "Fuel System": SimConnectEventCategory.FuelSystem,
    "Fuel Selection": SimConnectEventCategory.FuelSelection,
    "Instruments": SimConnectEventCategory.Instruments,
    "Lights": SimConnectEventCategory.Lights,
    "Failures": SimConnectEventCategory.Failures,
    "Miscellaneous Systems": SimConnectEventCategory.MiscellaneousSystems,
    "Nosewheel Steering": SimConnectEventCategory.NoseWheelSteering,
    "Cabin Pressure": SimConnectEventCategory.CabinPressure,
    "Catapult": SimConnectEventCategory.Catapult,
    "Helicopter": SimConnectEventCategory.Helicopter,
    "Slings and Hoists": SimConnectEventCategory.SlingsAndHoists,
    "Slew System": SimConnectEventCategory.SlewSystem,
    "View System": SimConnectEventCategory.ViewSystem,
    "Freezing Position": SimConnectEventCategory.FreezingPosition,
    "Mission Keys": SimConnectEventCategory.MissionKeys,
    "ATC": SimConnectEventCategory.ATC,
    "Multiplayer": SimConnectEventCategory.Multiplayer,
}


# https://docs.flightsimulator.com/html/Programming_Tools/SimVars/Simulation_Variable_Units.htm
# class SimConnectUnitType(Enum):
#     ''' simconnect units '''

#     # select length
#     meter = auto()
#     meter_scaled_256 = auto()
#     millimeter = auto()
#     centimeter = auto()
#     kilometer = auto()
#     nautical_mile = auto()
#     inches = auto()
#     feet = auto()
#     yard = auto()
#     miles = auto()
#     # select temperature
#     celcius = auto()
#     fahrenheit = auto()
#     # selected angle
#     radians = auto()
#     degrees = auto()
#     # selected speed
#     meter_per_second = auto()
#     mile_per_hour = auto()
#     knots = auto()
#     mach = auto()


@SingletonDecorator
class SimConnectManager(QtCore.QObject):
    """holds simconnect data and manages simconnect"""

    connection_changed = QtCore.Signal()
    aircraft_title_changed = QtCore.Signal()
    sim_start = Signal()  # fires when the sim starts
    sim_stop = Signal()  # fires when the sim stops
    sim_running = Signal(bool)  # fires when the sim is running
    sim_paused = Signal(bool)  # fires when sim is paused or unpaused (state = pause state)
    lvars_updated = QtCore.Signal(object)  # triggers when LVARs are updated (after the request to get LVARs)
    alive = Signal()  # fires when the bridge is connected and alive
    sim_state = QtCore.Signal(int, float, str)  # fires when sim state data changes (depends on the state )
    sim_aircraft_changed = Signal(str)  # fires when the aircraft title changes
    sim_aircraft_loaded = Signal(str, str, str)  # fires when aircraft title changes (folder, name, title)
    _aircraft_loaded_internal = Signal(str, str)  # fires when aircraft (folder, name)
    sim_aircraft_info_changed = Signal()  # fires when aircraft info changes

    situations_changed = QtCore.Signal()

    def __init__(self) -> None:
        """manages simconnect connections and interactions

        :param handler: handler that responds to simconnect events
        :param force_update: flag to update the default data if it has been modified

        """
        QtCore.QObject.__init__(self)

        el = gremlin.event_handler.EventListener()
        el.shutdown.connect(self._shutdown)  # trap application shutdown
        el.abort.connect(self._abort)  # trap abort
        el.profile_stop.connect(self._profile_stop)  # trap profile stop
        el.profile_before_start.connect(self._before_profile_start)
        el.profile_start.connect(self._profile_start)  # trap profile start
        el.request_profile_stop.connect(self._profile_stop)  # trap profile stop request

        self.verbose = gremlin.config.Configuration().verbose_mode_simconnect
        self._aircraft_change_callbacks = []

        self._connect_condition = threading.Condition()
        self._connect_in_progress = False
        self._sm = None

        handler = SimConnectEventHandler()

        self._connect_warning_issued = False
        sm = SimConnect(handler, auto_connect=False)
        self._sm: SimConnect = sm

        self._bridge_alive = False
        self.bridge = SimConnectBridge(sm)
        self.bridge.alive.connect(self._bridge_alive_cb)
        self.bridge.lvars_loaded.connect(self._lvars_updated_cb, QtCore.Qt.ConnectionType.QueuedConnection)

        self._lvars = []  # list of lvars
        self._ar_title = None

        handler.simconnect_aircraft_loaded.connect(self._aicraft_loaded_cb)
        handler.simconnect_connected.connect(self._connected_cb)
        handler.simconnect_disconnected.connect(self._disconnected_cb)
        handler.simconnect_sim_paused.connect(self._sim_paused_cb)
        # handler.simconnect_sim_paused.connect(self._paused)
        # handler.simconnect_sim_unpaused.connect(self._unpaused)
        handler.simconnect_sim_running.connect(self._running_cb)
        handler.simconnect_sim_start.connect(self._start_cb)
        handler.simconnect_sim_stop.connect(self._stop_cb)
        handler.status_callback_clicked.connect(self._status_callback_cb)  # called when status is clicked on the UI

        self._aircraft_events = AircraftEvents(self._sm)
        self._aircraft_requests = AircraftRequests(self._sm)
        self._aircraft_loaded_internal.connect(self._aircraft_loaded_internal_cb)

        self._aircraft_lvar_request = {}  # map of lvars to their requests

        self._aircraft_title = None  # current title from aircraft.cfg
        self._aircraft_name = None  # current name from aicraft cfg path
        self._aircraft_atc_id = None  # ATC registration for the aircraft
        self._aircraft_atc_model = None  # ATC model for the aircraft
        self._aircraft_atc_type = None  # ATC type for the aircraft

        self._simvars_xml = os.path.join(gremlin.shared_state.data_path, "simconnect_simvars.xml")
        self._ensure_simvar_xml()  # make srue the simvars file exists

        # https://docs.flightsimulator.com/html/Programming_Tools/SimConnect/API_Reference/Events_And_Data/SimConnect_AddToDataDefinition.htm
        self._lvars_xml = os.path.join(gremlin.shared_state.data_path, "simconnect_lvars.xml")

        self._connect_attempts = 3  # number of connection attempts before giving up

        self._is_started = False
        self._is_paused = False
        self._is_connected = False
        self._is_running = False
        self._aircraft_folder = None
        self._aircraft_title = None

        self._request_abort = False  # true if processing should stop

        self._registered_feed_blocks = {}
        self._registered_requests = {}
        self._registered_requests_lock = threading.Lock()

        self._reset_aircraft()

        self.sim_aircraft_info_changed.connect(self._dump_current_aircraft)

        # load simconnect data
        self.reload()

        # load internal commands
        self.load_internal()
        self.telemetry = SimConnectTelemetry(self)

    def _reset_aircraft(self):
        self._callback_on_title = None
        self._ar_aircraft_title = None
        self._ar_aircraft_atc_id = None
        self._ar_aircraft_atc_model = None
        self._ar_aircraft_atc_type = None

    @property
    def aircraft_title(self) -> str:
        return self._aircraft_title

    @property
    def aircraft_model(self) -> str:
        return self._aircraft_atc_model

    def registerAircraftChangeCallback(self, callback):
        if callback not in self._aircraft_change_callbacks:
            self._aircraft_change_callbacks.append(callback)

    def _ensure_simvar_xml(self):
        if not os.path.isfile(self._simvars_xml):
            # place a copy of the master lis into the user folder
            master_xml = gremlin.util.find_file("simconnect_simvars.xml")
            if master_xml is not None and os.path.isfile(master_xml):
                try:
                    shutil.copy(master_xml, self._simvars_xml)
                except Exception as err:
                    syslog.error("SIMMCONNECT: error placing master simvars to user profile")
                    syslog.error(f"{err}\n{traceback.format_exc()}")

    @QtCore.Slot()
    def _bridge_alive_cb(self):
        # indicates the simconnect bridge is connected and responding to commands
        # syslog = logging.getLogger("system")
        syslog.info("SIMCONNECT: WASM bridge connected (version %s)", self.bridge.version or "unknown")
        self._bridge_alive = True
        self.alive.emit()

    @property
    def is_bridge_alive(self) -> bool:
        return self._bridge_alive

    @QtCore.Slot()
    def _shutdown(self):
        if self.connected:
            self._stop()
            syslog.info("SIMCONNECT: shutdown")

    @QtCore.Slot()
    def _profile_stop(self):

        self._stop()

    @QtCore.Slot()
    def _before_profile_start(self):
        with self._connect_condition:
            self._connect_warning_issued = False

    @QtCore.Slot()
    def _profile_start(self):
        """occurs on profile start"""

        from gremlin.execution_graph import ExecutionContext

        from . import MapToSimConnect

        if not self.simconnect_enabled:
            return False
        actions = ExecutionContext().findActionPlugin(MapToSimConnect.name)
        if not actions:
            return False

        self._reset_aircraft()
        self._request_abort = False
        if any(not node.action.is_situation_mode for node in actions):
            self.activate(initial_open_timeout=10.0)

    @QtCore.Slot()
    def _abort(self):
        if self.connected:
            self._stop()
            syslog.info("SIMCONNECT: abort")

    def _stop(self):
        if self.connected:
            syslog.info("SIMCONNECT: stop")
            self.bridge.stop()
            self._bridge_alive = False
            self.sim_disconnect()
            self._request_abort = True

    def start_bridge(self):
        """starts the bridge"""
        if not self._bridge_alive:
            self.bridge.start()

    def load_internal(self):
        """loads GremlinEx simconnect internal commands"""
        self.reload()

    def reload(self, force_update=False):
        # if the data file doesn't exist, create it in the user's profile folder from the built-in data

        # list of all commands
        self._commands = []

        # list of command blocks
        self._block_map = {}

        self._ensure_simvar_xml()  # make sure the simvars file exists

        # if force_update and os.path.isfile(self._simvars_xml):
        #     os.unlink(self._simvars_xml)

        # if not os.path.isfile(self._simvars_xml):
        #     self._write_default_xml(self._simvars_xml)

        self._block_map = {}

        # load the data - including any user modifications/additions
        if os.path.isfile(self._simvars_xml):
            self._load_xml(self._simvars_xml)

        # load any LVAR definitions defined by the user
        if not os.path.isfile(self._lvars_xml):
            # create an lvar sample file
            xml = """<?xml version='1.0' encoding='UTF-8'?>
<commands>
	<command value="L:A32NX_FCU_EFIS_L_DISPLAY_BARO_MODE" type="lvar" datatype="int" units="Number" category="none" settable="true" axis="false" indexed="false">
		<description value="Flybywire A320 neo set left FCU baro position STD 0 QNH 1 QFE 2"/>
	</command>
	<command value="L:A32NX_FCU_EFIS_R_DISPLAY_BARO_MODE" type="lvar" datatype="int" units="Number" category="none" settable="true" axis="false" indexed="false">
		<description value="Flybywire A320 neo set right FCU baro position STD 0 QNH 1 QFE 2"/>
	</command>
</commands>"""
            try:
                with open(self._lvars_xml, "w") as f:
                    f.write(xml)
                    f.flush()
            except Exception as err:
                syslog.warning(f"Unable to write sample LVAR file to {self._lvars_xml}")
                syslog.error(f"{err}\n{traceback.format_exc()}")
        if os.path.isfile(self._lvars_xml):
            self._lvars.clear()
            parser = etree.XMLParser(remove_blank_text=True, remove_comments=True)
            tree = etree.parse(self._lvars_xml, parser)
            root = tree.getroot()
            for node in root.xpath("//command"):
                if "value" in node.attrib:
                    lvar = node.get("value")
                    self._lvars.append(lvar)

        if len(self._block_map) > 0:
            # process lists
            # b = SimConnectBlock
            self._commands = [b.command for b in self._block_map.values()]
            self._commands.sort()

    def _register_feed(self, command):
        if command not in self._registered_feed_blocks:
            block = SimConnectBlock()
            block.command = command
            block.command_type = SimConnectCommandType.Request
            block.is_periodic = True
            self._registered_feed_blocks[command] = block

    def _enable_feed(self):
        """enables the data feed"""
        block: SimConnectBlock
        for block in self._registered_feed_blocks.values():
            block.execute()

    def _disable_feed(self):
        """disable the data feed"""
        block: SimConnectBlock
        for block in self._registered_feed_blocks.values():
            block.stop()
        self._registered_feed_blocks = {}

    def RegisterFeed(self, command):
        """registers a data feed"""
        self._register_feed(command)

    def _init_feed(self):
        """setup the default data feed events, if any"""
        # self._register_feed("AIRSPEED_INDICATED")
        # self._register_feed("PLANE_ALT_ABOVE_GROUND")
        # self._register_feed("BRAKE_PARKING_INDICATOR")

    def setFeedEnabled(self, enabled):
        """enables or disables data feed"""
        if enabled:
            self._init_feed()
            self._enable_feed()
        else:
            self._disable_feed()

    def registerRequest(
        self,
        command: str,
        datatype: str,
        settable: bool = False,
        callback=None,
        key=None,
    ) -> Request:
        """registers a request
        :param command: the command (variable name or expression)
        :param datatype: the MSFS simconnect datatype such as "number" "percent"
        """

        # see if the request is already registered
        s_command, b_command = gremlin.util.to_byte_string(command)
        _, b_datatype = gremlin.util.to_byte_string(datatype)
        if not key:
            key = s_command.casefold()
        with self._registered_requests_lock:
            request = self._registered_requests.get(key)
            if request is None:
                request = Request(
                    definitions=(b_command, b_datatype),
                    sm=self.sm,
                    settable=settable,
                    callback=callback,
                )
                self._registered_requests[key] = request
        request._ensure_def()
        return request

    def setSimvar(self, command, datatype, value):
        """sets a simvar without using a data block"""
        self.activate()
        request = self.registerRequest(command, datatype, True)
        request.value = value
        request.transmit()

    def sendEvent(self, command):
        """sends an event to Simconnect"""
        if command in self._block_map:
            self.activate()
            block = self._block_map[command]
            syslog.info(f"SIMCONNECT: send Event {command}")
            return block.execute()
        syslog.error(f"SIMCONNECT: event not found: {command}")

    def calculate(self, command):
        if self.bridge.connected:
            return self.bridge.execute_calculator_code(command)
        return False

    def legacy_catalog_entries(self):
        """Expose the existing XML command list in the catalog browser."""
        from .catalog import CatalogEntry

        for block in self._block_map.values():
            if not block.command or not (block.is_event or block.command_type == SimConnectCommandType.SimVar or block.is_request):
                continue
            kind = "event" if block.is_event else "simvar"
            direction = "input" if block.is_event else "output" if block.is_readonly else "both"
            try:
                yield CatalogEntry(
                    f"legacy:{kind}:{block.command}", kind, direction, block.command, block.command,
                    system=block.category or "", units=block.units or "Number", description=block.description or "",
                    source="GEX legacy", indexed=block.is_indexed,
                    parameterized=block.is_event and not block.is_readonly,
                )
            except ValueError:
                continue

    def _catalog_request(self, command, units, settable):
        return self.registerRequest(command, units, settable, key=("catalog", command.casefold(), units.casefold(), settable))

    def read_catalog_entry(self, entry):
        if not self.connected or not entry.read_definition:
            return None
        command, units = entry.read_definition
        request = self._catalog_request(command, units, False)
        request.LastData = 0
        value = request.get()
        return value.decode(errors="replace") if isinstance(value, bytes) else value

    def send_catalog_entry(self, entry, value, *, toggle=False):
        """Send an SDK catalog command directly through SimConnect."""
        if not self.connected or not entry.can_send:
            return False
        if entry.kind == "event":
            event = self.sm.map_to_sim_event(entry.command.encode("ascii"))
            return event is not None and self.sm.send_event(event, DWORD(int(value) if entry.parameterized else 0))
        if entry.kind != "simvar":
            return False
        if toggle:
            current = self.read_catalog_entry(entry)
            if current is None:
                return False
            value = int(not current)
        request = self._catalog_request(entry.command, entry.units, True)
        request.value = value
        return request.transmit()

    def write_catalog_simvar(self, command, value, *, toggle=False):
        """Send a write using the simulator variable's catalog definition."""
        request = self._aircraft_requests.find(command)
        if request is None or not request.settable:
            return False
        if toggle:
            request.buffer = None
            request.LastData = 0
            current = request.get()
            if current is None:
                return False
            value = int(not current)
        request.value = value
        return request.transmit()

    def refreshLvars(self):
        """refreshes the list of lvars from the sim"""
        if self.bridge.connected:
            self.bridge.get_lvars()

    # @QtCore.Slot(str)
    # def _mobiflight_connected_cb(self):
    #     # indicate mobi is connected
    #     self._mobi_connected = True

    @QtCore.Slot(object)
    def _lvars_updated_cb(self, lvars):
        """gets the list of lvars when they are available"""
        self._lvars = lvars
        # syslog = logging.getLogger("system")
        # save the lvars
        xml_source = self._lvars_xml
        try:
            if os.path.isfile(xml_source):
                parser = etree.XMLParser(remove_blank_text=True)
                tree = etree.parse(xml_source, parser)
                root = tree.getroot()
            else:
                root = etree.Element("commands")

            # delete old block nodes if any
            for node in root.xpath("//block"):
                root.remove(node)

            for node in root.xpath("//command"):
                if "value" not in node.attrib:
                    root.remove(node)

            commands = {node.get("value"): node for node in root.iter("command")}
            for lvar in self._lvars:
                node = commands.get(lvar)
                if node is not None:
                    continue
                node = etree.SubElement(root, "command")
                commands[lvar] = node
                node.set("value", lvar)
                node.set(
                    "type",
                    SimConnectCommandType.to_string(SimConnectCommandType.Calculator),
                )
                node.set("datatype", "float")
                node.set("units", "Number")
                node.set("category", "none")
                node.set("settable", str(True))
                node.set("axis", str(False))
                node.set("indexed", str(False))

            tree = etree.ElementTree(root)
            tree.write(xml_source, pretty_print=True, xml_declaration=True, encoding="utf-8")

        except Exception as err:
            syslog.error(f"SimconnectData: XML simvars read error: {xml_source}:")
            syslog.error(f"{err}\n{traceback.format_exc()}")
            return False

        # indicate new data is available
        self.lvars_updated.emit(self._lvars)

    def get_lvar_name_list(self) -> list:
        """returns the list of known lvars"""
        return self._lvars

    @property
    def lvars(self):
        return self._lvars

    @QtCore.Slot()
    def _connected_cb(self):
        self._is_connected = True
        self.connection_changed.emit()
        if self.verbose:
            syslog.info("Simconnect Event: connected")

        self.setFeedEnabled(True)
        self.request_loaded_aircraft()

    @QtCore.Slot()
    def _disconnected_cb(self):
        self._is_connected = False
        self._callback_on_title = None
        self._aircraft_title = None
        self._bridge_alive = False
        self.bridge.stop()
        self.connection_changed.emit()
        if self.verbose:
            syslog.info("Simconnect Event: disconnected")

        self.setFeedEnabled(False)

    @QtCore.Slot(bool)
    def _paused_state_cb(self, state):
        self._is_paused = state
        self.sim_paused.emit(state)

    @QtCore.Slot()
    def _paused_cb(self):
        self._is_paused = True
        if self.verbose:
            syslog.info("Simconnect Event: paused")

    @QtCore.Slot()
    def _unpaused_cb(self):
        if self.verbose:
            self._is_paused = False
            syslog.info("Simconnect Event: unpaused")

    @QtCore.Slot()
    def _start_cb(self):
        if self.verbose:
            syslog.info("Simconnect Event: started")
            self._is_started = True
            self.sim_start.emit()
            # update the aircraft
            self.request_aircraft_list()
            self.request_loaded_aircraft()

    @QtCore.Slot()
    def _stop_cb(self):
        if self.verbose:
            syslog.info("Simconnect Event: stopped")
        self._is_started = False
        self.sim_stop.emit()

    @QtCore.Slot()
    def _status_callback_cb(self):
        name = self._aircraft_name
        if name:
            folder = self._aircraft_folder
            title = self._aircraft_title
            self._dump_current_aircraft()
            self.sim_aircraft_loaded.emit(folder, name, title)
            self._run_loaded_callbacks(folder, name, title)

    @QtCore.Slot(bool)
    def _running_cb(self, state: bool):
        if self.verbose:
            syslog.info(f"Simconnect Event: running: {state}")
            self._is_running = state
            self.sim_running.emit(state)
            if state:
                self.sim_start.emit()
            else:
                self.sim_stop.emit()

    @property
    def is_connected(self):
        return self._is_connected

    @property
    def is_mobi_connected(self):
        return self.mobi.connected

    @property
    def is_started(self):
        return self._is_started

    @property
    def is_paused(self):
        return self._is_paused

    @property
    def current_aircraft_title(self):
        """currently loaded aircraft - TITLE from the aircraft.cfg file"""
        return self._aircraft_title

    @property
    def current_aircraft_sim_name(self):
        """currently loaded aircraft - TITLE from the aircraft.cfg file"""
        return self._aircraft_name

    @property
    def current_aircraft_folder(self):
        """returns the path to the currently loaded folder"""
        return self._aircraft_folder

    @property
    def is_running(self):
        """true if the sim state is running"""
        return self._is_running

    def _sim_paused_cb(self, arg):
        self._is_paused = arg

    def _sim_running_cb(self, state):
        self._is_running = state

    def _aicraft_loaded_cb(self, folder, name):
        """called when a new aircraft is loaded"""
        self._aircraft_loaded_internal.emit(folder, name)  # fires self.sim_aircraft_loaded.emit(name)

    def _state_data_cb(self, int_data, float_data, str_data):
        """occurs when state data is requested"""
        if gremlin.util.is_binary_string(str_data):
            str_data = str_data.decode("utf-8")
        str_data = str_data.casefold()
        if "aircraft.cfg" in str_data:
            self._aircraft_folder = str_data
            # self.sim_aircraft_loaded.emit(str_data,None)

        self.sim_state.emit(int_data, float_data, str_data)

    def get_loaded_aircraft(self):
        """gets the loaded aircraft"""
        return self._aircraft_title  # use title as the name is meaningless in MSFS 2024 due to streaming AC

    def request_aircraft_title(self, callback=None):
        if not self._sm.ok:
            return
        if self.verbose:
            syslog.info("SIMCONNECT: request aircraft title")
        if callback is not None:
            self._callback_on_title = callback
        if not self._ar_aircraft_title:
            self._ar_aircraft_title = self._get_aicraft_title_request(self._aircraft_title_changed)
        if self._ar_aircraft_title._ensure_def():
            self._sm._request_data(self._ar_aircraft_title)

    def request_aircraft_atc_id(self):
        """get the ATC ID for the loaded aircraft"""
        if self.verbose:
            syslog.info("SIMCONNECT: request aircraft ATC ID")
        if not self._ar_aircraft_atc_id:
            self._ar_aircraft_atc_id = self._get_aicraft_atc_id_request(self._aircraft_atc_id_changed)
        self._ar_aircraft_atc_id.trigger()

    def request_aircraft_atc_model(self):
        """get the ATC model for the loaded aircraft"""
        if self.verbose:
            syslog.info("SIMCONNECT: request aircraft ATC ID")
        if not self._ar_aircraft_atc_model:
            self._ar_aircraft_atc_model = self._get_aicraft_atc_model_request(self._aircraft_atc_model_changed)
        self._ar_aircraft_atc_model.trigger()

    def request_aircraft_atc_type(self):
        """get the ATC model for the loaded aircraft"""
        if self.verbose:
            syslog.info("SIMCONNECT: request aircraft ATC ID")
        if not self._ar_aircraft_atc_type:
            self._ar_aircraft_atc_type = self._get_aicraft_atc_type_request(self._aircraft_atc_type_changed)
        self._ar_aircraft_atc_type.trigger()

    def _aircraft_title_changed(self, request: Request):
        title = request.buffer.decode(errors="replace").strip() if request.buffer else None
        if self.verbose:
            syslog.info(f"SIMCONNECT: received new aircraft title: {title or ansiFail()}")
        if self._aircraft_title != title:
            self._aircraft_title = title
            self.aircraft_title_changed.emit()
        if title:
            callback, self._callback_on_title = self._callback_on_title, None
            if callback:
                callback(title)
            else:
                # fire regular events
                self.sim_aircraft_changed.emit(title)
                self.sim_aircraft_info_changed.emit()

    def _aircraft_atc_id_changed(self, request: Request):
        data = request.buffer
        if self.verbose:
            syslog.info(f"SIMCONNECT: received new aircraft atc id: {data.decode() if data else ansiFail()}")
        if data:
            self._aircraft_atc_id = data.decode()
            self.sim_aircraft_info_changed.emit()

    def _aircraft_atc_model_changed(self, request: Request):
        data = request.buffer
        if self.verbose:
            syslog.info(f"SIMCONNECT: received new aircraft atc model: {data.decode() if data else ansiFail()}")
        if data:
            self._aircraft_atc_model = data.decode()
            self.sim_aircraft_info_changed.emit()

    def _aircraft_atc_type_changed(self, request: Request):
        data = request.buffer
        if self.verbose:
            syslog.info(f"SIMCONNECT: received new aircraft atc type: {data.decode() if data else ansiFail()}")
        if data:
            self._aircraft_atc_type = data.decode()
            self.sim_aircraft_info_changed.emit()

    def _aircraft_title_cb(self):
        """callback for the aircraft title"""

    def request_loaded_aircraft(self, callback=None):
        """gets the current player aircraft in the sim"""
        try:
            if self._sm.ok:
                # self._sm.requestAircraftLoaded()
                self.request_aircraft_title(callback)
                # self.request_aircraft_atc_id()
                # self.request_aircraft_atc_model()
                # self.request_aircraft_atc_type()
        except Exception:
            pass

    def request_aircraft_list(self):
        """requests user flyable aircraft data"""
        try:
            if self._sm.ok:
                self._sm.requestSimObjectsAndLiveries()
        except Exception:
            pass

    def get_aircraft_list(self) -> list[str]:
        """retrieves the list of user flyable objects from simconnect"""
        return self._sm.getSimObjects()

    def _aircraft_loaded_internal_cb(self, folder: str, name: str):
        # decode the data into useful bits
        # syslog = logging.getLogger("system")
        title = self.request_aircraft_title()
        # atc_id = self.request_aircraft_atc_id()
        # atc_model = self.request_aircraft_atc_model()
        # atc_type =  self.request_aircraft_atc_type()
        self._aircraft_folder = folder
        self._aircraft_name = name
        # self._aircraft_atc_id = atc_id
        # self._aircraft_atc_model = atc_model
        # self._aircraft_atc_type = atc_type
        self._dump_current_aircraft()
        self.sim_aircraft_loaded.emit(folder, name, title)
        self._run_loaded_callbacks(folder, name, title)

    def _run_loaded_callbacks(self, folder, name, title):
        for callback in self._aircraft_change_callbacks:
            try:
                callback(folder, name, title)
            except Exception:
                pass

    def _dump_current_aircraft(self):
        verbose = gremlin.config.Configuration().verbose_mode_simconnect
        if verbose:
            syslog.info(
                f"SIMCONNECT: aircraft info changed: folder: [{self._aircraft_folder}] name: [{self._aircraft_name}] title: [{self._aircraft_title}]"
            )  # atc id: [{self._aircraft_atc_id}] atc model: [{self._aircraft_atc_model}] type: [{self._aircraft_atc_type}]")

    def reset(self):
        """resets the connection"""
        self._sm.reset()
        self._connect_attempts = 5
        self._request_abort = False

    @property
    def connected(self) -> bool:
        """true if GremlinEx is connected to the simulator"""
        if not self.simconnect_enabled:
            return False
        return self._sm.ok

    @property
    def simconnect(self) -> SimConnect:
        """returns the simconnect interface instance"""
        return self._sm

    @property
    def simconnect_enabled(self) -> bool:
        """true if simconnect is enabled in GremlinEx"""
        return gremlin.config.Configuration().simconnect_enabled

    def activate(
        self, force_retry=False, *, stop_profile_on_failure=True, wait_for_existing=False,
        initial_open_timeout=DEFAULT_OPEN_TIMEOUT,
    ):
        """Connect to SimConnect, optionally waiting for an active attempt on a worker."""
        with self._connect_condition:
            if not self.simconnect_enabled:
                return False
            if self.connected:
                return True
            if stop_profile_on_failure and gremlin.shared_state.is_running and self._connect_warning_issued:
                return False
            if self._connect_in_progress:
                if wait_for_existing:
                    self._connect_condition.wait_for(lambda: not self._connect_in_progress)
                return self.connected
            if self._request_abort and not force_retry:
                return False
            self._connect_in_progress = True

        verbose = gremlin.config.Configuration().verbose_mode_simconnect

        if verbose:
            syslog.info("SIMCONNECT MGR: reconnect...")

        try:
            self._bridge_alive = False
            self._connect_attempts = 2
            self._request_abort = False

            if not self._sm.ok:
                open_timeout = initial_open_timeout
                while self._connect_attempts > 0 and not self._request_abort:
                    self._connect_attempts -= 1
                    try:
                        if self._sm.connect(open_timeout=open_timeout):
                            break
                    except Exception:
                        syslog.exception("SIMCONNECT: SDK connection attempt failed")
                    if self._connect_attempts > 0 and not self._request_abort:
                        open_timeout = DEFAULT_OPEN_TIMEOUT
                        time.sleep(0.5)

                if not self._sm.ok:
                    syslog.error(f"SIMCONNECT: connect {ansiFail()}")
                    if stop_profile_on_failure and gremlin.shared_state.is_running and not self._connect_warning_issued:
                        msg = "Simconnect: failed to connect to simulator - terminating profile"
                        syslog.error(msg)
                        self._connect_warning_issued = True
                        self._request_abort = True
                        gremlin.shared_state.profile_state = False
                        gremlin.shared_state.profile_message_issued = True
                        el = gremlin.event_handler.EventListener()
                        el.module_state_change.emit("simconnect", False)
                        el.request_profile_stop.emit(msg)
                    return False

                else:
                    syslog.info("Simconnect: connected to simulator")

            if not self._request_abort:
                self._is_running = True
                self.bridge.start()
                return True  # connected

            return False
        finally:
            with self._connect_condition:
                self._request_abort = False
                self._connect_in_progress = False
                self._connect_condition.notify_all()

    def clearRequests(self):
        """unregisters all requests"""
        with self._registered_requests_lock:
            requests = tuple(self._registered_requests.values())
            self._registered_requests.clear()
        for request in requests:
            self._sm.clear(request)

    def sim_connect(self):
        """connects to the sim (has to be different from connect() due to event processing )"""

        if self._sm.is_connected() and self._bridge_alive:
            return True
        self.reset()
        return self.activate()

    def disconnect(self):
        """called when sim is stopped"""
        self.sim_disconnect

    def sim_disconnect(self):
        """disconnect request"""
        self.bridge.stop()
        self.clearRequests()
        return self._sm.unload()

    @property
    def valid(self):
        """true if block maps are valid"""
        return len(self._block_map) > 0

    def block(self, command, clone=True) -> SimConnectBlock:
        """gets the command block for a given Simconnect command"""
        s_command, b_command = gremlin.util.to_byte_string(command)
        if s_command:
            key = s_command.casefold()
            if key:
                for cmd in self._commands:
                    if key in self._block_map:
                        block = self._block_map[key]
                        if clone:
                            return block.clone()
                        return block

        return None

    def get_aircraft_data(self):
        """returns the current aircraft information
        (aircraft, model, title)
        """
        ar = self._aircraft_requests
        trigger = ar.find("ATC_TYPE")
        aircraft_type = trigger.get()
        if aircraft_type:
            aircraft_type = aircraft_type.decode()  # binary string to regular string
        trigger = ar.find("ATC_MODEL")
        aircraft_model = trigger.get()
        if aircraft_model:
            aircraft_model = aircraft_model.decode()  # binary string to regular string
        trigger = ar.find("TITLE")
        title = trigger.get()
        if title:
            title = title.decode()
        return (aircraft_type, aircraft_model, title)

    def get_aircraft(self):
        """gets the aircraft title"""

        ar = self._aircraft_requests
        trigger = ar.find("TITLE")
        title = trigger.get()
        if title:
            title = title.decode()
        return title

    def get_aicraft_position(self):
        """gets the aircraft position data block"""

        definitions = [
            ("SIM ON GROUND", "Bool", SIMCONNECT_DATATYPE.SIMCONNECT_DATATYPE_INT32),
            (
                "PLANE LATITUDE",
                "Degrees",
                SIMCONNECT_DATATYPE.SIMCONNECT_DATATYPE_FLOAT64,
            ),
            (
                "PLANE LONGITUDE",
                "Degrees",
                SIMCONNECT_DATATYPE.SIMCONNECT_DATATYPE_FLOAT64,
            ),
            ("PLANE ALTITUDE", "Feet", SIMCONNECT_DATATYPE.SIMCONNECT_DATATYPE_FLOAT64),
            ("TITLE", "String", SIMCONNECT_DATATYPE.SIMCONNECT_DATATYPE_STRING128),
        ]

        request = Request(definitions, self._sm)

        return request

    def _get_aicraft_title_request(self, callback=None):
        """gets the aircraft aircraft title"""

        # definitions = [("TITLE", "String", SIMCONNECT_DATATYPE.SIMCONNECT_DATATYPE_STRING128)]
        request = self.registerRequest("title", "string", False, callback=callback, key=("aircraft_title", "string"))
        return request

    def _get_aicraft_atc_id_request(self, callback=None):
        """gets the aircraft ATC ID"""

        request = self.registerRequest("ATC ID", "string", False, callback=callback)
        return request

    def _get_aicraft_atc_model_request(self, callback=None):
        """gets the aircraft ATC model"""

        request = self.registerRequest("ATC MODEL", "string", False, callback=callback)
        return request

    def _get_aicraft_atc_type_request(self, callback=None):
        """gets the aircraft ATC type"""

        request = self.registerRequest("ATC TYPE", "string", False, callback=callback)
        return request

    def save_flight(self, the_path: str, title: str = "", description: str = ""):
        return self._sm.save_flight(the_path, title, description)

    def load_flight(self, the_path: str):
        return self._sm.load_flight(the_path)

    def _write_default_xml(self, xml_file):
        """writes a default XML file from the base data in the simconnect module"""

        # list of aircraft names
        aircraft_events_description_map = {}
        aircraft_events_scope_map = {}

        # map of categories to commands under this category as a tuple (binary command, command, description, scope)
        category_commands = {}

        # map of a command to its category
        command_category_map = {}
        command_map = {}

        for category in SimConnectEventCategory.to_list():
            if category == SimConnectEventCategory.Engine:
                source = self._aircraft_events.Engine.list
            elif category == SimConnectEventCategory.FlightControls:
                source = self._aircraft_events.Flight_Controls.list
            elif category == SimConnectEventCategory.AutoPilot:
                source = self._aircraft_events.Autopilot.list
            elif category == SimConnectEventCategory.FuelSystem:
                source = self._aircraft_events.Fuel_System.list
            elif category == SimConnectEventCategory.FuelSelection:
                source = self._aircraft_events.Fuel_Selection_Keys.list
            elif category == SimConnectEventCategory.Instruments:
                source = self._aircraft_events.Instruments.list
            elif category == SimConnectEventCategory.Lights:
                source = self._aircraft_events.Lights.list
            elif category == SimConnectEventCategory.Failures:
                source = self._aircraft_events.Failures.list
            elif category == SimConnectEventCategory.MiscellaneousSystems:
                source = self._aircraft_events.Miscellaneous_Systems.list
            elif category == SimConnectEventCategory.NoseWheelSteering:
                source = self._aircraft_events.Nose_wheel_steering.list
            elif category == SimConnectEventCategory.CabinPressure:
                source = self._aircraft_events.Cabin_pressurization.list
            elif category == SimConnectEventCategory.Catapult:
                source = self._aircraft_events.Catapult_Launches.list
            elif category == SimConnectEventCategory.Helicopter:
                source = self._aircraft_events.Helicopter_Specific_Systems.list
            elif category == SimConnectEventCategory.SlingsAndHoists:
                source = self._aircraft_events.Slings_and_Hoists.list
            elif category == SimConnectEventCategory.SlewSystem:
                source = self._aircraft_events.Slew_System.list
            elif category == SimConnectEventCategory.ViewSystem:
                source = self._aircraft_events.View_System.list
            elif category == SimConnectEventCategory.FreezingPosition:
                source = self._aircraft_events.Freezing_position.list
            elif category == SimConnectEventCategory.MissionKeys:
                source = self._aircraft_events.Mission_Keys.list
            elif category == SimConnectEventCategory.ATC:
                source = self._aircraft_events.ATC.list
            elif category == SimConnectEventCategory.Multiplayer:
                source = self._aircraft_events.Multiplayer.list
            else:
                continue

            category_commands[category] = []
            for b_command, description, scope in source:
                command = b_command.decode("ascii")
                aircraft_events_description_map[command] = description
                aircraft_events_scope_map[command] = scope
                data = (b_command, command, description, scope)
                category_commands[category].append(data)
                # commands.append(data)
                aircraft_events_description_map[command] = description
                command_category_map[command] = category
                command_map[command] = ("e", data)

            # build request commands
            for data in self._aircraft_requests.list:
                for command, data in data.list.items():
                    command_map[command] = ("r", data)

        commands = list(command_map.keys())
        commands.sort()
        root = etree.Element("commands")
        for command in commands:
            data = command_map[command]

            command_node = etree.SubElement(root, "command", value=command)

            value_types = ["(0", "16383"]
            units = ""
            is_range = False  # assume command has no range specified
            is_toggle = False  # true if range is a toggle range (either value of the range)
            min_range = 0
            max_range = 0
            if data[0] == "e":
                simvar_type = "event"
                description = data[1][2]
                units = ""
                for v in value_types:
                    if v in description:
                        units = "int"
                        # get min and max range
                        break

                if "(-16383" in description:
                    min_range = -16383
                    is_range = True
                if "16383)" in description:
                    max_range = 16383
                    is_range = True
                if "(1,0)" in description or "(0,1)" in description:
                    min_range = 0
                    max_range = 1
                    is_toggle = True
                    is_range = True
                if "(1 or 2)" in description:
                    min_range = 1
                    max_range = 2
                    is_toggle = True
                    is_range = True
                if "0 to 65535" in description:
                    min_range = 0
                    max_range = 65535
                    is_range = True
                if "0 to 4294967295" in description:
                    min_range = 0
                    max_range = 4294967295
                    is_range = True
                settable = True

            elif data[0] == "r":
                simvar_type = "simvar"
                description = data[1][0]
                units = data[1][2].decode("ascii")
                settable = data[1][3] == "Y"

            command_category = self.get_command_category(command)
            if command_category is None:
                command_category = SimConnectEventCategory.NotSet
            category = SimConnectEventCategory.to_string(command_category)
            is_axis = "AXIS_" in command
            if is_axis:
                min_range = -16383
                max_range = 16383
                is_range = True
            is_indexed = ":index" in command

            # simvar index : https://docs.flightsimulator.com/html/Programming_Tools/SimVars/Simulation_Variables.htm#h

            command_node.attrib["type"] = simvar_type
            command_node.attrib["datatype"] = "int"
            command_node.attrib["units"] = units
            command_node.attrib["category"] = category
            command_node.attrib["settable"] = str(settable)
            command_node.attrib["axis"] = str(is_axis)
            command_node.attrib["indexed"] = str(is_indexed)
            _description_node = etree.SubElement(command_node, "description", value=description)
            if is_range:
                range_node = etree.SubElement(command_node, "range")
                range_node.attrib["min"] = str(min_range)
                range_node.attrib["max"] = str(max_range)
                range_node.attrib["toggle"] = str(is_toggle)

        try:
            # save the file
            tree = etree.ElementTree(root)
            tree.write(xml_file, pretty_print=True, xml_declaration=True, encoding="utf-8")
        except Exception as err:
            syslog.error(f"SimconnectData: unable to create XML simvars: {xml_file}: {err}")

    def _load_xml(self, xml_source):
        """loads blocks from the XML file"""

        def get_attribute(node: etree._Element, attr, default="", throw_on_missing=False) -> bool:
            """gets a node attribute checking for validity"""
            if attr in node.attrib:
                return node.attrib[attr]
            elif throw_on_missing:
                raise ValueError(f"Bad or missing boolean XML attribute {attr} on node {node}")
            return str(default)

        def get_bool_attribute(node: etree._Element, attr, default=False, throw_on_missing=False) -> bool:
            """gets a node attribute checking for validity"""
            value = get_attribute(node, attr, throw_on_missing).lower()
            if value in ("t", "true", "1", "-1"):
                return True
            if value in ("f", "false", "0"):
                return False
            return default

        def get_int_attribute(node: etree._Element, attr, default=0, throw_on_missing=False) -> int:
            value = get_attribute(node, attr).lower()
            if value != "":
                try:
                    return int(value)
                except Exception:
                    if throw_on_missing:
                        raise ValueError(f"Bad or missing int XML attribute {attr} on node {node}")

            return default

        def get_float_attribute(node: etree._Element, attr, default=0.0, throw_on_missing=False) -> float:
            value = get_attribute(node, attr).lower()
            if value != "":
                try:
                    return float(value)
                except Exception:
                    if throw_on_missing:
                        raise ValueError(f"Bad or missing float XML attribute {attr} on node {node}")

            return default

        if not xml_source or not os.path.isfile(xml_source):
            syslog.error(f"SimconnectData: unable to load XML simvars: {xml_source}")
            return False

        try:
            parser = etree.XMLParser(remove_blank_text=True)
            root = etree.parse(xml_source, parser)

            nodes = root.xpath("//command")
            for node in nodes:
                max_range = 0
                min_range = 0
                is_toggle = False
                if "datatype" in node.attrib:
                    data_type = node.get("datatype")
                else:
                    data_type = "Number"
                is_lvar = False
                if "type" in node.attrib:
                    node_type = node.get("type")
                    is_lvar = node_type.casefold() == "lvar"

                simvar = get_attribute(node, "value")
                simvar_type = get_attribute(node, "type", throw_on_missing=True)
                units = get_attribute(node, "units", throw_on_missing=True)
                category = get_attribute(node, "category")
                settable = get_bool_attribute(node, "settable")
                axis = get_bool_attribute(node, "axis")
                indexed = get_bool_attribute(node, "indexed")
                invert = get_bool_attribute(node, "invert")

                description = ""
                for child in node.getchildren():
                    if child.tag == "description":
                        description = get_attribute(child, "value")
                    elif child.tag == "range":
                        is_toggle = get_bool_attribute(child, "toggle", throw_on_missing=True)
                        min_range = get_int_attribute(child, "min", throw_on_missing=True)
                        max_range = get_int_attribute(child, "max", throw_on_missing=True)

                block = SimConnectBlock()
                s_simvar, b_simvar = gremlin.util.to_byte_string(simvar)

                block.command = simvar
                block.command_type = simvar_type
                block.output_data_type = data_type
                block.category = category
                block.units = units
                block.is_readonly = not settable
                block.is_axis = axis
                block.is_indexed = indexed
                block._description = description
                block._invert = invert
                block.is_lvar = is_lvar

                block._min_range = min_range  # can be modified by the user
                block._max_range = max_range  # can be modified by the user
                block._command_min_range = min_range  # original range - cannot be modified
                block._command_max_range = max_range  # original range - cannot be modified
                block.is_toggle = is_toggle
                key = s_simvar.casefold()
                if key in self._block_map.keys():
                    syslog.error(f"SimconnectData: duplicate definition found: {s_simvar} in  {xml_source}")
                    self._block_map = {}
                    return False
                self._block_map[key] = block

                # # add as a requests
                # if is_lvar:
                #     # LVARS can only be floating point SIMCONNECT_DATATYPE.SIMCONNECT_DATATYPE_FLOAT64 and "number"
                #     #request = self.registerRequest(simvar, "number", settable)
                #     #self._aircraft_lvar_request[key] = request
                #     if self.verbose:
                #         syslog.info(f"SimconnectData: adding LVAR {simvar}")

            if self.verbose:
                syslog.info(f"SimconnectData: loaded {len(self._block_map):,} simvars")

        except Exception as err:
            syslog.error(f"SimconnectData: XML simvars read error: {xml_source}: {err}")
            return False

    def findRequest(self, command):
        """gets the request object"""
        request = self._aircraft_requests.find(command)
        if not request:
            command = command.casefold()
            if command in self._aircraft_lvar_request:
                return self._aircraft_lvar_request[command]
        return None

    def get_event_description(self, command):
        """maps the description to the given simconnect command name"""
        if command in self._aircraft_events_description_map.keys():
            return self._aircraft_events_description_map[command]
        return "Not found"

    def get_command_type(self, command) -> SimConnectCommandType:
        """maps to the type of command"""
        if self._aircraft_events.find(command):
            return SimConnectCommandType.Event
        if self._aircraft_requests.find(command):
            return SimConnectCommandType.SimVar
        return SimConnectCommandType.NotSet

    @property
    def AircraftEvents(self):
        """gets a list of aicraft events"""
        return self._aircraft_events

    @property
    def ok(self) -> bool:
        """true if simconnect is ok"""
        return self._sm.ok

    @property
    def running(self) -> bool:
        """true if sim is running"""
        return self._sm.running

    @property
    def paused(self) -> bool:
        """true if sim is paused"""
        return self._sm.paused

    @property
    def sm(self) -> SimConnect:
        """simconnect object"""
        return self._sm

    def ensure_running(self):
        """ensure simconnect is connected"""
        return self._sm.is_connected()

    def get_category_list(self):
        """returns the list of supported command categories"""
        categories = self._command_category_map.keys()
        categories.sort()
        return categories

    def get_command_name_list(self):
        """gets all possible command names"""
        return self._commands

    def get_default_command(self):
        """gets the default command"""
        if self.valid:
            return self._block_map[0].command
        return None

    def get_command_category(self, command):
        """for a given command, find the category of that command"""

        if self.valid and command in self._block_map.keys():
            block = self._block_map[command]
            return block.category
        return SimConnectEventCategory.NotSet

    def get_command_block(self, command):
        if self.valid:
            command = command.casefold()
            if command in self._block_map:
                return self._block_map[command]
        return None

    def sendReadbackEvent(self, command, value, readback_command, readback_value, timeout=4):
        """sends an event and waits for a return value to match the readback value, or timeout"""

        # simconnect events have to be in byte strings
        s_command, b_command = gremlin.util.to_byte_string(command)
        _, b_readback = gremlin.util.to_byte_string(readback_command)

        event_id = self._sm.map_to_sim_event(b_command)
        if event_id is None:
            syslog.error(f"Simconnect: unable to register event for {s_command}")
            return False

        # send event and wait for readback value or a timeout
        event = DataThreadingEvent()
        thread = threading.Thread(
            target=self._send_readback_event_worker(event, event_id, value, b_readback, readback_value, timeout),
            daemon=False,
        )
        thread.name = "SIMCONNECT readback"
        thread.start()
        event.wait()

        if event.data and self.verbose:
            syslog.info(f"SimConnect: event readback completed OK {command} value: {value}")
        return event.data  # data contains the return code

    def _send_readback_event_worker(self, event, event_id, value, readback, readback_value, timeout):
        """readback worker to send the event, then compare the expected value to the return value within the timeout period"""

        # send the event
        retval = self._sm.send_event(event_id, value)

        # read the data back to confirm it was processed
        retval = False

        block = self.block(readback)
        if block:
            value = block.read()
            if value == readback_value:
                retval = True
            else:
                max_time = time.time() + timeout
                # wait for the value to show up on readback or a timeout
                while time.time() < max_time:
                    if value == readback_value:
                        # found the data we're looking for
                        retval = True
                        break
                    time.sleep(0.250)
                    value = block.read()
        else:
            syslog.error(f"Simconnect: event readback FAILED: readback command {readback} not found")

        # done
        event.data = retval
        event.set()


class SimConnectBlock:
    """holds simconnect block information"""

    def __init__(self):
        """creates a simconnect block object

        the block auto-configures itself based on the command, and determines
        range, values and options, and what type of command it is.

        :param simconnect The simconnect object

        """

        self._command_type = SimConnectCommandType.NotSet
        self._description = None
        self._value_type = "Number"
        self._category = SimConnectEventCategory.NotSet
        self._output_data_type = "Number"
        self._output_mode = SimConnectActionMode.NotSet
        self._command = None  # the command text
        self._is_set_value = False  # true if the item can set a value
        self._readonly = False  # if readonly - the request cannot be triggered
        self._is_axis = False  # true if the output is an axis variable
        self._is_indexed = False  # true if the output is indexed using the :index
        self._min_range = -16383  # user modifieable range
        self._max_range = 16383
        self._command_min_range = -16383  # command range (cannot be modified)
        self._command_max_range = 16383
        self._trigger_mode = SimConnectTriggerMode.NoOp  # default for on/off type blocks
        self._invert = False  # true if the axis output should be inverted
        self._value = 0  # output value
        self._is_value = False  # true if the command supports an output value

        self._is_toggle = False  # true if the range valuers are either mix or max
        self._notify_enabled_count = 0  # true if notifications are enabled
        self._command = None
        self._units = ""
        self._is_axis = False  # true if the block is axis output enabled
        self._is_periodic = False  # true if we're requesting period data from the sim when the data changes
        self.is_lvar = False  # true if the entry is an lvar entry
        self._request: Request = None  # holds any current aircraft request (request commands only )
        self.catalog_entry = None
        config = gremlin.config.Configuration()
        self.verbose = config.verbose_mode_simconnect
        self.verbose_detailed = config.verbose_mode_detailed

    @property
    def sm(self) -> SimConnect:
        """simconnect object"""

        return SimConnectManager().sm

    @property
    def request(self):
        """gets any active aicraft request"""
        if not self._request:
            # create a request for this block
            self.register()

        return self._request

    def enable_notifications(self, force=False):
        """enables data notifications from this block"""
        if self._notify_enabled_count > 0:
            self._notify_enabled_count -= 1
        if force:
            self._notify_enabled_count = 0

    def disable_notifications(self):
        """disables data notifications from this block"""
        self._notify_enabled_count -= 1

    @property
    def notifications_enabled(self):
        """true if notifications are enabled"""
        return self._notify_enabled_count == 0

    @property
    def is_periodic(self) -> bool:
        """determines if the data should be sent when it changes (true) or just one time (false)"""
        return self._is_periodic

    @is_periodic.setter
    def is_periodic(self, value: bool):
        self._is_periodic = value

    @property
    def command(self):
        """the block command"""
        return self._command

    @command.setter
    def command(self, value):
        if value != self._command:
            self._command = value
            # update flags
            self.is_axis = value in _simconnect_full_range

    @property
    def is_request(self) -> bool:
        """true if the block is a request"""
        return self._command_type == SimConnectCommandType.Request

    @property
    def is_event(self) -> bool:
        """true if the block is an event"""
        return self._command_type == SimConnectCommandType.Event

    @property
    def is_value(self):
        """true if the command supports a value output to simconnect"""
        return self._is_value

    @property
    def command_type(self) -> SimConnectCommandType:
        """returns the command type"""
        return self._command_type

    @command_type.setter
    def command_type(self, value: SimConnectCommandType | str | int):
        if isinstance(value, str):
            value = SimConnectCommandType.to_enum(value)
        elif isinstance(value, int):
            value = SimConnectCommandType(value)
        self._command_type = value

    @property
    def display_block_type(self) -> str:
        """returns the display string for the block type"""

        if self._command_type == SimConnectCommandType.Request:
            return "Simconnect Request"
        elif self._command_type == SimConnectCommandType.Event:
            return "Simconnect Event"
        return f"Unknown command type: {self._command_type}"

    @property
    def output_mode(self) -> SimConnectActionMode:
        """output mode"""
        return self._output_mode

    @output_mode.setter
    def output_mode(self, value: SimConnectActionMode):
        self._output_mode = value

    @property
    def output_data_type(self) -> str:
        """block output data type"""
        return self._output_data_type

    @output_data_type.setter
    def output_data_type(self, value):
        self._output_data_type = value

    @property
    def category(self) -> str:
        """command category"""
        return self._category

    @category.setter
    def category(self, value):
        self._category = value

    @property
    def is_readonly(self) -> bool:
        """true if readonly - based on the command type"""
        return self._readonly

    @is_readonly.setter
    def is_readonly(self, value):
        self._readonly = value

    @property
    def is_axis(self) -> bool:
        """true if axis - based on the command type"""
        return self._axis

    @is_axis.setter
    def is_axis(self, value):
        self._axis = value

    @property
    def is_indexed(self) -> bool:
        """true if readonly - based on the command type"""
        return self._is_indexed

    @is_indexed.setter
    def is_indexed(self, value):
        self._is_indexed = value

    @property
    def units(self) -> str:
        """given units"""
        return self._units

    @units.setter
    def units(self, value):
        self._units = value

    @property
    def display_data_type(self) -> str:
        return self._value_type

    @property
    def invert_axis(self):
        """inverts output (axis input only)"""
        return self._invert

    @invert_axis.setter
    def invert_axis(self, value):
        self._invert = value

    @property
    def min_range(self):
        """current min range"""
        return self._min_range

    @min_range.setter
    def min_range(self, value):
        self._min_range = value

    @property
    def max_range(self):
        """current max range"""
        return self._max_range

    @max_range.setter
    def max_range(self, value):
        self._max_range = value

    @property
    def command_min_range(self):
        """current min range"""
        return self._command_min_range

    @property
    def command_max_range(self):
        """current max range"""
        return self._command_max_range

    @property
    def trigger_mode(self) -> SimConnectTriggerMode:
        """block trigger mode if the action mode is in trigger mode"""
        return self._trigger_mode

    @trigger_mode.setter
    def trigger_mode(self, value: SimConnectTriggerMode):
        self._trigger_mode = value

    @property
    def is_toggle(self):
        """true if the range output is only two values - min or max"""
        return self._is_toggle

    @is_toggle.setter
    def is_toggle(self, value):
        self._is_toggle = value

    def custom_range_sync(self):
        """makes custom range the same as the default range"""
        self._min_range_custom = self._min_range
        self._max_range_custom = self._max_range_custom
        self._notify_range_update()

    def _notify_range_update(self):
        """fires a range changed event"""

        if self.notifications_enabled:
            event = RangeEvent()
            event.max = self._max_range
            event.max_custom = self._max_range_custom
            event.min = self._min_range
            event.min_custom = self._min_range_custom

            eh = SimConnectEventHandler()
            eh.range_changed.emit(self, event)

    @property
    def value(self):
        return self._value

    @value.setter
    def value(self, number):
        """sets the output value"""
        if number != self._value:
            self._value = number
            if self.notifications_enabled:
                eh = SimConnectEventHandler()
                eh.value_changed.emit(self)

    @property
    def is_ranged(self):
        """true if the command is a ranged command (suitable for a range of values)"""
        return self._output_mode == SimConnectActionMode.Ranged

    @property
    def description(self) -> str:
        """returns the command description"""
        return self._description

    @description.setter
    def description(self, value):
        self._description = value

    @property
    def valid(self) -> bool:
        return self._command is not None and self._command_type is not None

    @property
    def display_name(self) -> str:
        """returns a readable form of the block"""
        stub = f"Command:{self.command} Mode: {SimConnectActionMode.to_display(self.output_mode)}"
        if self.output_mode == SimConnectActionMode.SetValue:
            stub += f" Value: {self.value}"
        elif self.output_mode == SimConnectActionMode.Ranged:
            stub += f" Output range: {self.min_range}, {self.max_range}"
        elif self.output_mode == SimConnectActionMode.Trigger:
            if self.trigger_mode != SimConnectTriggerMode.NotSet:
                stub += f" {SimConnectTriggerMode.to_display(self.trigger_mode)}"

        return stub

    def _set_range(self):
        """sets the data range from the current command"""

        if self._command in _simconnect_half_range:
            min_range = 0
            max_range = 16383

        elif self._command in _simconnect_angle_range:
            min_range = 0
            max_range = 360

        elif self._command in _simconnect_egt_range:
            min_range = 0
            max_range = 32767

        elif self.command in _simconnect_full_range:
            min_range = -16383
            max_range = 16383

        else:
            # default
            min_range = -16383
            max_range = 16383

        changed = False
        if self._min_range != min_range:
            self._min_range = min_range
            changed = True
        if self._max_range != max_range:
            self._max_range = max_range
            changed = True

        if changed:
            self._notify_range_update()

    def map_range(self, value: float) -> int:
        """maps the input float value -1 to +1 to the command's range"""
        if value < -1.0:
            value = -1.0
        if value > 1.0:
            value = 1.0
        r_min = self._min_range
        r_max = self._max_range
        return round(r_min + (value + 1.0) * ((r_max - r_min) / 2.0))

    @staticmethod
    def from_command(self, command):
        """ """
        block = SimConnectBlock(command)
        return block

    def register(self):
        """registers a block command"""
        if not self.sm.is_connected():
            # not connectedkl
            return False

        if self._command:
            if self._command_type == SimConnectCommandType.Event:
                ae = AircraftEvents(self.sm)
                trigger = ae.find(self._command)
                if trigger:
                    return True
                else:
                    syslog.error(f"Simconnect: event: '{self._command}' not found")
            elif self._command_type == SimConnectCommandType.SimVar:
                # set simvar
                ar = AircraftRequests(self.sm, time=2000)
                self._request = ar.request(self._command)
                if self.verbose:
                    syslog.info(f"Simconnect: register simvar: '{self._command}' mode: {self.output_mode}")
                return True

            elif self._command_type == SimConnectCommandType.Request and not self._readonly:
                ar = AircraftRequests(self.sm, time=2000)
                self._request = ar.request(self._command)
                if self._request:
                    self._request._ensure_def()
                    self._request.callback = self.request_changed_callback
                    if self.is_periodic:
                        self.sm._request_periodic_data(self._request)
                    else:
                        self.sm._request_data(self._request)
                    if self.verbose:
                        syslog.info(f"Simconnect: get request {self._command}")
                else:
                    syslog.error(f"Simmconnect: unknown command '{self._command}'")
                return True

        return False

    def read(self):
        """gets a value from simconnect"""
        if not self.sm.is_connected():
            # not connected
            return None
        if self.catalog_entry:
            return SimConnectManager().read_catalog_entry(self.catalog_entry)
        return self.execute(mode=SimConnectActionMode.GetValue)

    def execute(self, value=None, mode: SimConnectActionMode = None):
        """executes the command"""

        if not self.sm.is_connected():
            # not connected
            syslog.warning(f"SIMCONNECT: trigger failed - not connected ({self._command})")
            return False

        mgr = SimConnectManager()
        if self.catalog_entry:
            return mgr.send_catalog_entry(self.catalog_entry, value)

        verbose = gremlin.config.Configuration().verbose_mode_details

        if verbose:
            syslog.info(f"SIMCONNECT: block execute: ({self._command})  value: ({value})")

        if self._command:
            if self._command_type == SimConnectCommandType.Event:
                if verbose:
                    syslog.info("\tcommand type: event")
                ae = AircraftEvents(self.sm)
                trigger = ae.find(self._command)
                if trigger:
                    if self.is_readonly:
                        # no param to set
                        if verbose:
                            syslog.info("\ttrigger event (single) readonly")
                        return trigger()
                    else:
                        if verbose:
                            syslog.info("\ttrigger event value")
                        return trigger(value)
                else:
                    syslog.error(f"SIMCONNECT: event: '{self._command}' not found")
            elif self._command_type == SimConnectCommandType.SimVar:
                # set simvar
                if verbose:
                    syslog.info("\tcommand type: simvar")
                ae = AircraftEvents(self.sm)
                request = mgr.findRequest(self._command)
                if not request:
                    trigger = ae.find(self._command)
                    if trigger:
                        if self.is_readonly:
                            # no param to set
                            if verbose:
                                syslog.info(f"\ttrigger event (single): {self._command}")
                            return trigger()
                        else:
                            if verbose:
                                syslog.info(f"\ttrigger event value: {self._command} {value}")
                            return trigger(value)

                if not request:
                    # register it
                    if verbose:
                        syslog.info("\tregistering request...")
                    request = mgr.registerRequest(self._command, self._units, self._value)
                if not request:
                    syslog.error(f"\trequest: '{self._command}' not found or could not be registered.")
                    return False

                if verbose:
                    syslog.info(f"\tset simvar: '{self._command}' mode: {self.output_mode}")
                if mode is None:
                    mode = self.output_mode
                ar = AircraftRequests()
                if mode == SimConnectActionMode.Trigger:
                    trigger_mode = self.trigger_mode
                    if verbose:
                        syslog.info("\taircraft request trigger mode")
                    match trigger_mode:
                        case SimConnectTriggerMode.Toggle:
                            # get the current state and flip it
                            if request:
                                state = ar.get(self._command)
                                value = 1 if state == 0 else 0
                                if self.verbose:
                                    syslog.info(f"\t\tToggle state: {state} -> {value}")
                        case SimConnectTriggerMode.TurnOff:
                            value = 0
                            if verbose:
                                syslog.info(f"\t\tTrigger Turn off: {value}")
                        case SimConnectTriggerMode.TurnOn:
                            value = 1
                            if verbose:
                                syslog.info(f"\t\tTrigger Turn on: {value}")
                        case SimConnectTriggerMode.NoOp:
                            value = 1
                            if verbose:
                                syslog.info(f"\t\tTrigger No op: {value}")

                        case SimConnectTriggerMode.InputValue:
                            if isinstance(value, bool):
                                value = 1 if value else 0
                            if verbose:
                                syslog.info(f"\t\tTrigger InputValue: {value}")

                    # regular request
                    request.set(value)

                elif mode == SimConnectActionMode.SetValue:
                    if verbose:
                        syslog.info("\tset value mode:")
                    ar.set(self._command, value)
                    if verbose:
                        syslog.info(f"\t\tSet value: {value}")
                elif mode == SimConnectActionMode.GetValue:
                    value = ar.get(self._command)
                    if verbose:
                        syslog.info(f"\t\tGet value: {value}")
                    return value

                return True

            elif self._command_type == SimConnectCommandType.Request and not self._readonly:
                if verbose:
                    syslog.info("\tcommand type: request")
                ar = AircraftRequests(self.sm, time=2000)
                self._request = ar.request(self._command)
                if self._request:
                    self._request._ensure_def()
                    self._request.callback = self.request_changed_callback
                    if self.is_periodic:
                        self.sm._request_periodic_data(self._request)
                    else:
                        self.sm._request_data(self._request)
                    if verbose:
                        syslog.info(f"\tset request {self._command} {value}")
                else:
                    syslog.error(f"\tError: unknown command '{self._command}'")
                return True

        return False

    def request_changed_callback(self):
        """called when the request receives data"""
        sh = SimConnectEventHandler()
        if self.verbose_detailed:
            syslog.info(f"Simconnect block: {self._command}  Received data: {self._request.buffer}  data type: {type(self._request.buffer).__name__}")
        event = SimConnectEvent(self._command, self._request.buffer)
        sh.simconnect_event.emit(event)

    def stop(self):
        """stops a periodic request"""
        request = self._request
        if request is not None:  # request was made
            if self.is_periodic:  # request is periodic
                self.sm.stop_periodic_data(request)  # tell the sim to stop sending data
            self.sm.clear(request)  # remove the definition

    def to_xml(self):
        """writes to an xml node block"""

        if self.is_lvar:
            # LVAR format (anything that is handled internally by the sim via calculator code)

            node = etree.Element("command")  # rpn
            node.set("type", SimConnectCommandType.to_string(self.command_type))
            if self.output_data_type:
                node.set("datatype", self.output_data_type)
            node.set("units", self.units)
            node.set("category", "none")
            node.set("settable", str(not self._readonly))
            node.set("axis", str(self.is_axis))
            node.set("indexed", str(self.is_indexed))

        else:
            node = etree.Element("block")

            node.set("command", gremlin.util.safe_format(self.command, str))
            node.set("trigger", SimConnectTriggerMode.to_string(self.trigger_mode))
            node.set("mode", SimConnectActionMode.to_string(self.output_mode))
            node.set("invert", str(self.invert_axis))
            value = self.value if self.value else 0.0
            node.set("value", gremlin.util.safe_format(value, float))
            node.set("min_range", gremlin.util.safe_format(self.min_range, float))
            node.set("max_range", gremlin.util.safe_format(self.max_range, float))

        return node

    def from_xml(self, node, data=None, extra_data=None):
        """reads from an xml node block or command"""

        if node.tag == "command":
            # lvar type
            self.command = gremlin.util.safe_read(node, "command", str, "")
            self.type = SimConnectCommandType.to_enum(node.get("type"))
            if "datatype" in node.attrib:
                self.output_data_type = node.get("datatype")
            self.units = node.get("units")
            self.category = node.get("category")
            self.is_readonly = not gremlin.util.safe_read(node, "settable", bool, True)
            self.axis = gremlin.util.safe_read(node, "axis", bool, False)
            self.is_indexed = gremlin.util.safe_read(node, "indexed", bool, False)

        elif node.tag == "block":
            command = gremlin.util.safe_read(node, "command", str, "")
            if not command:
                command = SimConnectManager().get_default_command()
            self.command = command
            self.value = gremlin.util.safe_read(node, "value", float, 0)
            mode = gremlin.util.safe_read(node, "mode", str, "none")
            output_mode = SimConnectActionMode.to_enum(mode)
            if output_mode is None:
                output_mode = SimConnectActionMode.NotSet
            self.output_mode = output_mode

            # trigger mode for singleton vars
            trigger_mode = gremlin.util.safe_read(node, "trigger", str, "none")
            self.trigger_mode = SimConnectTriggerMode.to_enum(trigger_mode)

            # axis inversion
            self.invert_axis = gremlin.util.safe_read(node, "invert", bool, False)

            self.min_range = gremlin.util.safe_read(node, "min_range", float, -16383)
            self.max_range = gremlin.util.safe_read(node, "max_range", float, 16383)

        """ updates missing values """

    def update(self):
        if self._command_type == SimConnectCommandType.NotSet:
            sm = SimConnectManager()
            self._command_type = sm.get_command_type(self._command)
        # update command data

    def clone(self):
        import copy

        # return a clone
        return copy.deepcopy(self)


_manager = SimConnectManager()

module_conditions.register(
    "242cf62e-1c4f-4f43-8317-34185e01f98d", "SimConnect available", lambda: _manager.simconnect_enabled,
    "SimConnect support is enabled in GEX.",
)
module_conditions.register(
    "a8d2889b-7eeb-4caf-9c62-728f3a39f2ae", "SimConnect simulator connected", lambda: _manager.connected,
    "GEX currently has an open connection to the simulator.",
)
