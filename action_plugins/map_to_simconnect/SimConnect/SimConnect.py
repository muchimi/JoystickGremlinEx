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

# Adapted from: https://github.com/odwdinc/Python-SimConnect  Credit for original code goes to the authors of the Python-SimConnect project

from __future__ import annotations  # deprecated with python 3.14+

# ruff: disable[F405]
import ctypes
from ctypes import *  # noqa: F403
from ctypes.wintypes import *  # noqa: F403
import logging
import time


import gremlin.config
import gremlin.shared_state
from .Enum import *  # noqa: F403
from .Constants import *  # noqa: F403
from .Attributes import *  # noqa: F403
import os
import threading
from PySide6 import QtCore
import gremlin.event_handler
from gremlin.singleton_decorator import SingletonDecorator
from psygnal import Signal
from enum import Enum

# _library_path = os.path.splitext(os.path.abspath(__file__))[0] + ".dll"

syslog = logging.getLogger("system")


def millis():
    return int(round(time.time() * 1000))


class Request(object):
    """simconnect request object"""

    def __init__(
        self,
        definitions,
        sm,
        time=10,
        dec=None,
        settable=False,
        attempts=10,
        callback=None,
        is_client_data=False,
        *,
        additional_definitions=(),
    ):
        """request

        :param definitions: a tuple of a SimVar name and unit, both in bytes
        :param additional_definitions: additional numeric SimVars for a read-only batch
        :callback : callback to call when the value of this request is set by the simulator

        """
        self.is_client_data = is_client_data
        self.DATA_DEFINITION_ID = None
        self.CLIENT_DATA_ID = None
        self.definitions = []
        self.description = dec
        self._name = None
        if definitions:
            self.definitions.append(definitions)
        self.definitions.extend(additional_definitions)
        self.buffer = None
        self.attempts = attempts
        self._sm: SimConnect = sm
        self.time = time
        self.defined = False
        self.settable = settable
        self.LastData = 0
        self.LastID = 0
        self._callback = callback  # callback to call when data changes
        if ":index" in str(self.definitions[0][0]):
            self.lastIndex = b":index"

    @property
    def addCommand(self, command, datatype):
        self.definitions.append((command, datatype))

    @property
    def callback(self):
        return self._callback

    @callback.setter
    def callback(self, value):
        self._callback = value

    def trigger(self):
        """triggers a read"""
        return self.value

    def get(self):
        return self.value

    def set(self, _value):
        self.value = _value

    @property
    def value(self):
        if self._ensure_def():
            if (self.LastData + self.time) < millis():
                if self._sm.get_data(self):
                    self.LastData = millis()
                else:
                    return None
            return self.buffer
        else:
            return None

    @value.setter
    def value(self, val):
        if self._ensure_def():
            if not self.settable:
                syslog.warning(f"Value is not settable: {self.definitions} {self.description}")
                return
            self.buffer = val

    def transmit(self):
        """sends the data to simconnect"""
        if self.settable and self._ensure_def():
            return self._sm.set_data(self)
        return False

    def setIndex(self, index):
        if not hasattr(self, "lastIndex"):
            return False
        (dec, stype) = self.definitions[0]
        newindex = str(":" + str(index)).encode()
        if newindex == self.lastIndex:
            return
        dec = dec.replace(self.lastIndex, newindex)
        self.lastIndex = newindex
        self.definitions[0] = (dec, stype)
        self.redefine()
        return True

    def redefine(self):
        if self.DATA_DEFINITION_ID is not None:
            self._sm._dll.ClearDataDefinition(
                self._sm._hSimConnect,
                self.DATA_DEFINITION_ID.value,
            )
            self.defined = False
            # self.sm.run()
        if self._ensure_def():
            # self.sm.run()
            self._sm.get_data(self)

    def Register(self):
        """ensures the request is registered with SimConnect"""
        self._ensure_def()

    def _ensure_def(self):
        if not self._sm.ok:
            # auto connect
            self._sm.connect()
        if not self._sm.ok:
            return False

        if self.defined is True:
            return True

        # syslog = logging.getLogger("system")
        verbose = gremlin.config.Configuration().verbose_mode_simconnect

        if ":index" in str(self.definitions[0][0]):
            self.lastIndex = b":index"
            return False

        command = self.definitions[0][0]

        if self.is_client_data and self.CLIENT_DATA_ID is None:
            self.CLIENT_DATA_ID = self._sm.new_client_data_id()

        if self.DATA_DEFINITION_ID is None:
            self.DATA_DEFINITION_ID = self._sm.new_def_id()
            self.DATA_REQUEST_ID = self._sm.new_request_id()
            self.buffer = None
            self._sm.Requests[self.DATA_REQUEST_ID.value] = self

        if self.is_client_data:
            # string definition
            err = self._sm._dll.AddToClientDataDefinition(
                self._sm._hSimConnect,
                self.DATA_DEFINITION_ID.value,
                0,  # offset
                4096,  # buffer size
                0,  # epsilon
                SIMCONNECT_UNUSED,  # datum  # noqa: F405
            )

        else:
            for command, unit in self.definitions:
                data_type = SIMCONNECT_DATATYPE.SIMCONNECT_DATATYPE_FLOAT64  # noqa: F405
                if unit.lower() == b"string":
                    unit = None
                    data_type = SIMCONNECT_DATATYPE.SIMCONNECT_DATATYPE_STRINGV  # noqa: F405
                err = self._sm._dll.AddToDataDefinition(
                    self._sm._hSimConnect,
                    self.DATA_DEFINITION_ID.value,
                    command,
                    unit,
                    data_type,
                    0,
                    SIMCONNECT_UNUSED,  # noqa: F405
                )
                if not self._sm.IsHR(err, 0):
                    if len(self.definitions) > 1:
                        self._sm._dll.ClearDataDefinition(self._sm._hSimConnect, self.DATA_DEFINITION_ID.value)
                    break
        if self._sm.IsHR(err, 0):
            self.defined = True
            temp = DWORD(0)  # noqa: F405
            self._sm._dll.GetLastSentPacketID(self._sm._hSimConnect, temp)
            self.LastID = temp.value
            if verbose:
                syslog.info(f"SIMCONNECT: created request defintion OK: {command}  definition ID: {self.DATA_DEFINITION_ID.value}")
            return True
        else:
            syslog.error(f"SIMCONNECT:request defintion error: {command} ")
            return False


class RequestHelper:
    def __init__(self, sm, time=10, attempts=10, on_change=False):
        self.sm = sm
        self.dic = []
        self.time = time
        self.attempts = attempts
        self.on_change = on_change  # if set, ask to trigger whenever the data changes

    def __getattr__(self, _name):
        if _name in self.list:
            key = self.list.get(_name)
            setable = False
            if key[3] == "Y":
                setable = True
            ne = Request(
                (key[1], key[2]),
                self.sm,
                dec=key[0],
                settable=setable,
                time=self.time,
                attempts=self.attempts,
            )
            setattr(self, _name, ne)
            return ne
        return None

    def get(self, _name):
        if getattr(self, _name) is None:
            return None
        return getattr(self, _name).value

    def set(self, _name, _value=0):
        temp = getattr(self, _name)
        if temp is None:
            return False
        if not getattr(temp, "settable"):
            return False

        setattr(temp, "value", _value)
        return True

    def json(self):
        map = {}
        for att in self.list:
            val = self.get(att)
            if val is not None:
                try:
                    map[att] = val.value
                except AttributeError:
                    map[att] = val
        return map


class RangeEvent:
    def __init__(self):

        self.min = 0
        self.min_custom = 0
        self.max = 0
        self.max_custom = 0


class SimConnectEvent:
    """holds event data for the simconnect_event signal"""

    def __init__(self, command: str = None, value=None):
        self.command = command
        self.value = value


@SingletonDecorator
class SimConnectEventHandler:
    """handles events related to simconnect"""

    range_changed = Signal(object, RangeEvent)  # fires when the block range values change (block, event)
    value_changed = Signal(object)  # fires when the block output value changes (block)
    request_connect = Signal()  # request simconnect to connect
    request_disconnect = Signal()  # request simconnect to disconnect
    simconnect_connected = Signal()  # sim connected
    simconnect_disconnected = Signal()  # sim disconnected
    simconnect_sim_start = Signal()  # sim started
    simconnect_sim_stop = Signal()  # sim stopped
    simconnect_sim_paused = Signal(bool)  # sim pause (state)
    simconnect_sim_running = Signal(bool)  # sim running (state)
    simconnect_aircraft_loaded = Signal(str, str)  # sim aircraft loaded (folder, name)
    simconnect_event = Signal(SimConnectEvent)  # fires when we get a Simconnect data value notice
    simconnect_state_changed = Signal(int, float, str)  # state change data (int, float, str)
    status_callback_clicked = Signal()  # fires when the status button is clicked
    simconnect_AircraftLiveriesReceived = Signal(object)  # fires when a list of user flyable aircraft is received (AicraftLiveries dict keyed by sim name)
    simconnect_FacilitiesReceived = Signal(list)  # fires when a list of facilities is received
    AircraftDefinitionsChanged = Signal()  # indicates the aircraft definitions have been updated in options


@SingletonDecorator
class SimConnect:
    """MSFS simconnect interface"""

    process_list = ["FlightSimulator2024.exe", "FlightSimulator.exe"]

    def __init__(self, handler: SimConnectEventHandler, auto_connect=True):
        """initializes sim connect

        :param handler: SimConnectEventHandler - the handler to signals

        """
        super().__init__()

        self.Requests = {}
        self.Facilities = []
        self.AicraftLiveries = {}  # data returned for user flyable aicraft livery pairs  [sim_name] = list[str] (liveries)
        self.verbose = gremlin.config.Configuration().verbose_mode_simconnect
        self.verbose_details = False
        self._connecting = False  # true if connecting
        self._unloading = False
        self._hSimConnect = HANDLE()  # noqa: F405
        self._running = False
        self._ok = False
        self._connection_ready = threading.Event()
        self._request_abort = False  # true if we're aborting and should stop running
        self.running = False
        self._is_loop_running = False  # true if the DLL event listen loop is running
        self._is_connected = False  # true if the DLL is hooked
        self._request_busy = False
        self.paused = False
        self.DEFINITION_POS = None
        self.DEFINITION_WAYPOINT = None
        self._my_dispatch_proc_rd = None
        self._aircraft_loaded_event = threading.Event()  # locks the aircraft process thread in case we get multiple concurrent calls
        self._last_loaded_aircraft = None
        self._last_loaded_aircraft_cfg = None

        self.handler: SimConnectEventHandler = handler  # used to trigger various events
        self.client_data_handlers = []  # client data handlers - for when client data is received

        self._win_dll = None  # reference to the loaded DLL
        self._dll = None  # simconnect class
        self._dll_path = None  # path to the dll located in the distribution
        self._thread_lock = threading.Lock()
        self._runThread = None
        self._library_path = None
        self._critical = False
        self._state_handled = {}  # tracks state change messages

    def _process_changed(self, running_process):
        """called when monitored processes change"""

    def reset(self):
        """resets abort flag set due to a load error - this is necessary upon reconnect"""
        self._request_abort = False
        self._state_handled = {}

    def unload(self):
        """Close the session and release the DLL after dispatch has stopped."""
        with self._thread_lock:
            if self._connecting or self._unloading:
                return False
            self._unloading = True
        try:
            if not self.disconnect():
                return False
            if self._dll is not None and self._hSimConnect:
                # A session can open before the dispatch thread is started.
                self._dll.Close(self._hSimConnect)
                self._hSimConnect = HANDLE()
            self._dll = None
            self._ok = False
            self._is_connected = False
            self._my_dispatch_proc_rd = None
            if self._win_dll:
                syslog.info("SIMCONNECT: unload")
                free_library = ctypes.windll.kernel32.FreeLibrary
                free_library.argtypes = [HMODULE]
                if not free_library(self._win_dll._handle):
                    syslog.warning("SIMCONNECT: unable to unload DLL")
                    return False
                self._win_dll = None
            return True
        finally:
            with self._thread_lock:
                self._unloading = False

    @QtCore.Slot()
    def _shutdown(self):
        """called when the app is shutting down"""
        syslog.info("SIMCONNECT: shutdown ")
        self.unload()

    @property
    def ok(self) -> bool:
        return self._ok and self._dll is not None

    @property
    def handle(self):
        return self._hSimConnect

    @property
    def last_loaded_aircraft(self) -> str:
        """gets the name of the last loaded aircraft, None if not set"""
        return self._last_loaded_aircraft

    @property
    def last_loaded_aircraft_cfg(self) -> str:
        """gets the folder of the last loaded aircraft, None if not set"""
        return self._last_loaded_aircraft_cfg

    def register_client_data_handler(self, handler):
        """registers a client data area handler"""
        if handler not in self.client_data_handlers:
            verbose = gremlin.config.Configuration().verbose_mode_simconnect
            if verbose:
                # syslog = logging.getLogger("system")
                syslog.info("SIMCONNECT: register new client data handler")
            self.client_data_handlers.append(handler)

    def unregister_client_data_handler(self, handler):
        """unregisters a client data area handler"""
        if handler in self.client_data_handlers:
            verbose = gremlin.config.Configuration().verbose_mode_simconnect
            if verbose:
                # syslog = logging.getLogger("system")
                syslog.info("SIMCONNECT: unregister new client data handler")
            self.client_data_handlers.remove(handler)

    @QtCore.Slot()
    def _connected(self):
        # mark completed
        self._request_busy = False
        # syslog = logging.getLogger("system")
        syslog.info("SIMCONNECT: connect request completed")

    @QtCore.Slot()
    def _disconnected(self):
        # marke completed
        self._request_busy = False
        # syslog = logging.getLogger("system")
        syslog.info("SIMCONNECT: disconnect request completed")

    @QtCore.Slot()
    def _connect_request(self):
        """connection request received"""
        if not self._request_busy:
            self._request_busy = True
            if not self._is_connected:
                try:
                    self.connect()
                except Exception:
                    # syslog = logging.getLogger("system")
                    syslog.warning("SIMCONNECT: simulator not running yet - unable to connect.")
                    return

                while not self._is_loop_running:
                    time.sleep(0.1)
            else:
                # already running
                self._request_busy = False

    @QtCore.Slot()
    def _disconnect_request(self):
        """connection disconnect received"""
        if not self._request_busy:
            self._request_busy = True
            if self._is_loop_running:
                self.exit()
            else:
                # not running
                self._request_busy = False

    # events fired by SimConnect

    def IsHR(self, hr, value):
        _hr = ctypes.HRESULT(hr)
        return ctypes.c_ulong(_hr.value).value == value

    def handle_id_event(self, event: SIMCONNECT_RECV_EVENT):
        # syslog = logging.getLogger("system")
        uEventID = event.uEventID
        if uEventID == self._dll.EventID.EVENT_SIM_START.value:
            self.running = True
            self.handler.simconnect_sim_start.emit()
            syslog.info("SIMCONNECT: event: SIM START")
        elif uEventID == self._dll.EventID.EVENT_SIM_REQUEST_AIRCRAFT.value:
            # aircraft request
            if self.verbose:
                syslog.info("SIMCONNECT: event: AIRCRAFT REQUEST")
            pass
        elif uEventID == self._dll.EventID.EVENT_SIM_STOP.value:
            if self.verbose:
                syslog.info("SIMCONNECT:event: SIM Stop")
            self.running = False
            self.handler.simconnect_sim_stop.emit()
        elif uEventID == self._dll.EventID.EVENT_SIM_PAUSE_STATE.value:
            paused = event.dwData == 1
            if self.verbose:
                syslog.info(f"SIMCONNECT: event: SIM Pause State {paused}")
            self.paused = paused
            self.handler.simconnect_sim_paused.emit(paused)
        # elif uEventID == self._dll.EventID.EVENT_SIM_PAUSED.value:
        # 	self.handler.simconnect_sim_paused.emit()
        # 	if self.verbose:
        # 		syslog.info("SIMCONNECT:event: SIM Paused")
        # 	self.paused = True
        # 	self.handler.simconnect_sim_paused.emit(self.paused)
        # elif uEventID == self._dll.EventID.EVENT_SIM_UNPAUSED.value:
        # 	self.handler.simconnect_sim_unpaused.emit()
        # 	if self.verbose:
        # 		syslog.info("SIMCONNECT:event: SIM Unpaused")
        # 	self.paused = False
        # 	self.handler.simconnect_sim_paused.emit(self.paused)
        elif uEventID == self._dll.EventID.EVENT_SIM_RUNNING.value:
            if self.verbose:
                syslog.info("SIMCONNECT: event: SIM Running")
            state = event.dwData != 0
            self.running = state
            self.handler.simconnect_sim_running.emit(state)

        elif uEventID == self._dll.EventID.EVENT_SIM_AIRCRAFT_LOADED.value:
            aircraft_cfg = event.dwData  # air file loaded
            if self.verbose:
                syslog.info(f"SIMCONNECT: event: AIRCRAFT LOADED: {aircraft_cfg}")
            self.handle_folder_event(aircraft_cfg.decode())

        # else:
        # 	syslog.error(f"SIMCONNECT:received event {uEventID} - don't know how to handle")

    def _process_aircraft_string(self, aircraft_cfg):
        """processes an aircraft string - could be a load event or a folder event"""
        # syslog = logging.getLogger("system")
        verbose = gremlin.config.Configuration().verbose_mode_simconnect
        name = self._read_aicraft_config(aircraft_cfg)
        if verbose:
            syslog.info(f"SIMCONNECT: aircraft string: {name}")
        if name:
            self.handler.simconnect_aircraft_loaded.emit(aircraft_cfg, name)
        self._last_loaded_aircraft = name
        self._last_loaded_aircraft_cfg = aircraft_cfg
        self._aircraft_loaded_event.clear()

    def _read_aicraft_config(self, aircraft_cfg):
        """reads a configuration folder and extracts a configuration object"""
        # syslog = logging.getLogger("system")
        verbose = gremlin.config.Configuration().verbose_mode_simconnect
        if verbose:
            syslog.info(f"SIMCONNECT:parsing: {aircraft_cfg}")

        if not aircraft_cfg:
            syslog.error(f"SIMCONNECT:error - invalid aircraft string: {aircraft_cfg}")
            return

        # Example 1: SimObjects\Airplanes\a400m\presets\inibuilds\a400m_cargo\config\aircraft.CFG
        # Example 2: c:\users\XXXX\appdata\local\packages\microsoft.limitless_8wekyb3d8bbwe\localstate\streamedpackages\asobo-aircraft-h125\content\simobjects\airplanes\asobo_h125\presets\asobo\h125_rescue\config
        # Example 3: c:\users\XXXX\appdata\local\packages\microsoft.limitless_8wekyb3d8bbwe\localcache\packages\community\bksq-aircraft-turbineduke\simobjects\airplanes\bksq-aircraft-turbineduke

        work_cfg = aircraft_cfg.replace("/", os.sep).casefold()
        splits = work_cfg.split(os.sep)
        max_index = len(splits)
        index = 0
        if "airplanes" in splits:
            index = splits.index("airplanes")
            index += 1

        # while splits[index] != "simobjects" and index < max_index:
        # 	index+=1
        # index+=1
        # if index < max_index:
        # 	while splits[index] != "airplanes" and index < max_index:
        # 		index+=1
        # index+=1
        if index >= 0 and index < max_index:
            aircraft_name = splits[index]
            if verbose:
                syslog.info(f"SIMCONNECT:found {aircraft_name}")
            return aircraft_name

        return None

    def handle_simobject_event(self, ObjData):

        dwRequestID = ObjData.dwRequestID
        _request = self.Requests.get(dwRequestID)
        if _request is not None:
            rtype = _request.definitions[0][1].decode()
            if "string" in rtype.lower():
                pS = cast(ObjData.dwData, c_char_p)
                _request.buffer = pS.value
            else:
                count = len(_request.definitions)
                if count > 1 and (
                    ObjData.dwDefineCount != count
                    or ObjData.dwSize < type(ObjData).dwData.offset + count * sizeof(c_double)
                ):
                    return False
                values = cast(ObjData.dwData, POINTER(c_double * count)).contents
                _request.buffer = values[0] if count == 1 else tuple(values)

            if _request.callback is not None:
                """ run the request callback """
                _request.callback(_request)

            return True

        # not one of ours
        return False
        # # syslog = logging.getLogger("system")
        # syslog.warning(f"SIMCONNECT:Event ID: {dwRequestID} is not handled")

    def handle_clientdata_event(self, pData):
        """handles client data receipt"""
        # pObjData = cast(pData, POINTER(SIMCONNECT_RECV_CLIENT_DATA)).contents
        # if not self.handle_simobject_event(pObjData):
        # 	# handle non requests
        for handle in self.client_data_handlers:
            handle(pData)

    def handle_exception_event(self, exc):
        _exception = SIMCONNECT_EXCEPTION(exc.dwException).name
        _unsendid = exc.UNKNOWN_SENDID
        # _sendid = exc.dwSendID
        # _unindex = exc.UNKNOWN_INDEX
        # _index = exc.dwIndex

        # request exceptions
        # syslog = logging.getLogger("system")
        for _request in list(self.Requests.values()):
            if _request.LastID == _unsendid:
                syslog.warning(f"SIMCONNECT:error: {_exception} {_request.definitions[0]}")
                return

        syslog.warning(_exception)

    def handle_state_event(self, pData: SIMCONNECT_RECV_SYSTEM_STATE):
        """handles simconnect state changes - this receives the aicraft data"""
        int_data = pData.dwInteger
        float_data = pData.fFloat
        str_data = pData.szString
        key = (int_data, float_data, str_data)
        if key not in self._state_handled:
            if self.verbose:
                # syslog = logging.getLogger("system")
                syslog.info(f"SIMCONNECT:state event: int: {pData.dwInteger} float: {pData.fFloat} str: {pData.szString}")

            if str_data:
                aircraft_cfg = str_data.decode()
                if not self._aircraft_loaded_event.is_set():
                    self._aircraft_loaded_event.set()
                    self._process_aircraft_string(aircraft_cfg)
            self.handler.simconnect_state_changed.emit(int_data, float_data, str_data)
            self._state_handled[key] = True

    def handle_folder_event(self, aircraft_cfg):
        """folder received"""
        if not self._aircraft_loaded_event.is_set():
            self._aircraft_loaded_event.set()
            thread = threading.Thread(target=self._process_aircraft_string, args=[aircraft_cfg], daemon=False)
            thread.name = "SIMCONNECT aircraft receive thread"
            thread.start()

    # TODO: update callbackfunction to expand functions.
    def simconnect_dispatch_proc(self, pData, cbData, pContext):
        # print("my_dispatch_proc")
        verbose = gremlin.config.Configuration().verbose_mode_simconnect
        dwID = pData.contents.dwID
        # syslog = logging.getLogger("system")
        # if dwID == 16:
        # 	syslog.info(f"dispatch: client data ")

        if dwID == SIMCONNECT_RECV_ID.SIMCONNECT_RECV_ID_EVENT:
            if verbose:
                syslog.info("dispatch: receive event")
            evt = cast(pData, POINTER(SIMCONNECT_RECV_EVENT)).contents
            self.handle_id_event(evt)

        elif dwID == SIMCONNECT_RECV_ID.SIMCONNECT_RECV_ID_SYSTEM_STATE:
            # if verbose: syslog.info("dispatch: receive state")
            data = cast(pData, POINTER(SIMCONNECT_RECV_SYSTEM_STATE)).contents
            self.handle_state_event(data)

        elif dwID == SIMCONNECT_RECV_ID.SIMCONNECT_RECV_ID_SIMOBJECT_DATA_BYTYPE:
            pObjData = cast(pData, POINTER(SIMCONNECT_RECV_SIMOBJECT_DATA_BYTYPE)).contents
            self.handle_simobject_event(pObjData)

        elif dwID == SIMCONNECT_RECV_ID.SIMCONNECT_RECV_ID_OPEN.value:
            if verbose:
                syslog.info("SIMCONNECT:SIM OPEN")
            self._ok = True
            self._connection_ready.set()

        elif dwID == SIMCONNECT_RECV_ID.SIMCONNECT_RECV_ID_EXCEPTION:
            exc = cast(pData, POINTER(SIMCONNECT_RECV_EXCEPTION)).contents
            self.handle_exception_event(exc)

        elif dwID == SIMCONNECT_RECV_ID.SIMCONNECT_RECV_ID_ASSIGNED_OBJECT_ID:
            pObjData = cast(pData, POINTER(SIMCONNECT_RECV_ASSIGNED_OBJECT_ID)).contents
            objectId = pObjData.dwObjectID
            os.environ["SIMCONNECT_OBJECT_ID"] = str(objectId)

        elif (
            (dwID == SIMCONNECT_RECV_ID.SIMCONNECT_RECV_ID_AIRPORT_LIST)
            or (dwID == SIMCONNECT_RECV_ID.SIMCONNECT_RECV_ID_WAYPOINT_LIST)
            or (dwID == SIMCONNECT_RECV_ID.SIMCONNECT_RECV_ID_NDB_LIST)
            or (dwID == SIMCONNECT_RECV_ID.SIMCONNECT_RECV_ID_VOR_LIST)
        ):
            pObjData = cast(pData, POINTER(SIMCONNECT_RECV_FACILITIES_LIST)).contents
            _dwRequestID = pObjData.dwRequestID
            dwEntryNumber = pObjData.dwEntryNumber
            dwOutof = pObjData.dwOutOf
            if verbose:
                syslog.info("dispatch: receive facility")
            # for _facility in self.Facilities:
            # 	if dwRequestID == _facility.REQUEST_ID.value:
            # 		_facility.parent.dump(pData)
            # 		_facility.dump(pData)

            # fire an update event new data was received
            if dwEntryNumber == dwOutof:
                self.handler.simconnect_FacilitiesReceived.emit(self.Facilities)

        elif dwID == SIMCONNECT_RECV_ID.SIMCONNECT_RECV_ID_ENUMERATE_SIMOBJECT_AND_LIVERY_LIST:
            pObjData = cast(pData, POINTER(SIMCONNECT_RECV_ENUMERATE_SIMOBJECT_AND_LIVERY_LIST)).contents
            _dwRequestID = pObjData.dwRequestID
            dwEntryNumber = pObjData.dwEntryNumber
            dwOutof = pObjData.dwOutOf
            count = pObjData.dwArraySize
            if verbose:
                syslog.info(f"dispatch: received {count} aicraft livery item(s)")
            items = SIMCONNECT_RECV_ENUMERATE_SIMOBJECT_AND_LIVERY_LIST_FACTORY(count)
            pObjData = cast(pData, POINTER(items)).contents
            for item in pObjData.rgData:
                aircraft = item.AircraftTitle.decode()
                livery = item.LiveryName.decode()
                if aircraft not in self.AicraftLiveries:
                    self.AicraftLiveries[aircraft] = []
                self.AicraftLiveries[aircraft].append(livery)
                if verbose:
                    syslog.info(f"\t{aircraft} / {livery}")

            # fire an update event new data was received
            if dwEntryNumber + 1 == dwOutof:
                # all items received - fire the update
                self.handler.simconnect_AircraftLiveriesReceived.emit(self.AicraftLiveries)

        elif dwID == SIMCONNECT_RECV_ID.SIMCONNECT_RECV_ID_QUIT:
            with self._thread_lock:
                self._running = False
        elif dwID == SIMCONNECT_RECV_ID.SIMCONNECT_RECV_ID_EVENT_FILENAME:
            # file name

            pObjData = cast(pData, POINTER(SIMCONNECT_RECV_EVENT_FILENAME)).contents
            file = pObjData.zFileName.decode()
            folder = os.path.dirname(file)
            if verbose:
                syslog.info(f"dispatch: receive filename: {folder}")
            # example: c:\users\XXX\appdata\local\packages\microsoft.limitless_8wekyb3d8bbwe\localstate\streamedpackages\asobo-aircraft-h125\content\simobjects\airplanes\asobo_h125\presets\asobo\h125_rescue\config
            self.handle_folder_event(folder)

        elif dwID == SIMCONNECT_RECV_ID.SIMCONNECT_RECV_ID_SIMOBJECT_DATA:
            # data
            if verbose:
                syslog.info("dispatch: receive simobject data")
            pObjData = cast(pData, POINTER(SIMCONNECT_RECV_SIMOBJECT_DATA)).contents
            self.handle_simobject_event(pObjData)
        elif dwID == SIMCONNECT_RECV_ID.SIMCONNECT_RECV_ID_CLIENT_DATA:
            # client data
            # syslog.info("dispatch: received client data")
            pObjData = cast(pData, POINTER(SIMCONNECT_RECV_CLIENT_DATA)).contents
            # syslog.info(f"received client data: request ID: {pObjData.dwRequestID} define ID: {pObjData.dwDefineID} ")
            self.handle_clientdata_event(pData)

        else:
            if verbose:
                # syslog = logging.getLogger("system")
                syslog.warning(f"SIMCONNECT:Received: id {dwID}")
        return

    def _find_dll(self):
        """finds the simconnect DLL"""
        dll_file = "SimConnect.dll"

        # executable path
        dll_folder = gremlin.shared_state.root_path
        dll_test = os.path.join(dll_folder, dll_file)
        if os.path.isfile(dll_test):
            return dll_test

        # current .py folder
        dll_folder = os.path.dirname(__file__)
        dll_test = os.path.join(dll_folder, dll_file)
        if os.path.isfile(dll_test):
            return dll_test

        # one level up
        dll_folder = os.path.dirname(dll_folder)
        dll_test = os.path.join(dll_folder, dll_file)
        if os.path.isfile(dll_test):
            return dll_test

        return None

    @QtCore.Slot()
    def _sync_callback(self):
        handler = SimConnectEventHandler()
        handler.status_callback_clicked.emit()

    def connect(self):
        from gremlin.util import display_error

        verbose = gremlin.config.Configuration().verbose_mode_simconnect
        with self._thread_lock:
            if self._unloading:
                return False
            if self._is_connected:
                return self._running
            if self._connecting:
                return True
            if self._runThread is not None and self._runThread.is_alive():
                return False
            self._connecting = True

        # syslog = logging.getLogger("system")
        if verbose:
            syslog.info("SIMCONNECT: connect...")

        self._request_abort = False

        try:
            # custom status on toolbar
            el = gremlin.event_handler.EventListener()
            el.module_state_register.emit("simconnect", "SimConnect", None, self._sync_callback)
            if not self._dll_path or not os.path.isfile(self._dll_path):
                if not self._library_path:
                    # locate the simconnect dll file based on the distro
                    self._dll_path = self._find_dll()
                    if not os.path.isfile(self._dll_path):
                        msg = f"Unable to continue - missing dll: {self._dll_path}"
                        display_error(msg)
                        syslog.critical(msg)  # issue a critical error because the DLL should be with the distribution
                        os._exit(1)

                if verbose:
                    syslog.info(f"\tUsing dll : {self._dll_path}")
                self._library_path = self._dll_path

                self._is_loop_running = False
                with self._thread_lock:
                    self._running = False

            if not self._win_dll:
                # dll is not loaded

                try:
                    self._win_dll = windll.LoadLibrary(self._dll_path)
                    syslog.error("\tDLL load: ok")
                except Exception as err:
                    self._request_abort = True
                    syslog.error(f"SIMCONNECT:DLL load error: {err}")
                    with self._thread_lock:
                        self._running = False

                    el.request_profile_stop.emit("Error loading DLL")
                    return False

            if self._win_dll:
                if verbose:
                    syslog.info(f"\tUsing win dll : {self._win_dll}")

                self._dll = SimConnectDll(self._win_dll)

                self._my_dispatch_proc_rd = self._dll.DispatchProc(self.simconnect_dispatch_proc)
                try:
                    if verbose:
                        syslog.info("\tloading dll...")
                    err = self._dll.Open(byref(self._hSimConnect), LPCSTR(b"GremlinEx"), None, 0, 0, 0)
                except Exception:
                    # likely not running
                    syslog.warning("SIMCONNECT: MSFS not running or missing DLL")
                    err = 1
                if self.IsHR(err, 0):
                    syslog.info("\tConnected to MSFS - hr code 0")
                    # Request an event when the simulation starts

                    self._is_connected = True

                    # The user is in control of the aircraft
                    self._dll.SubscribeToSystemEvent(
                        self._hSimConnect,
                        self._dll.EventID.EVENT_SIM_START.value,
                        b"SimStart",
                    )
                    self._dll.SetSystemEventState(
                        self._hSimConnect,
                        self._dll.EventID.EVENT_SIM_START,
                        SIMCONNECT_STATE.SIMCONNECT_STATE_ON,
                    )

                    # The user is navigating the UI.
                    self._dll.SubscribeToSystemEvent(
                        self._hSimConnect,
                        self._dll.EventID.EVENT_SIM_STOP.value,
                        b"SimStop",
                    )
                    self._dll.SetSystemEventState(
                        self._hSimConnect,
                        self._dll.EventID.EVENT_SIM_STOP.value,
                        SIMCONNECT_STATE.SIMCONNECT_STATE_ON,
                    )

                    # Request a notification when the flight is paused
                    self._dll.SubscribeToSystemEvent(
                        self._hSimConnect,
                        self._dll.EventID.EVENT_SIM_PAUSE_STATE.value,
                        b"Pause",
                    )
                    self._dll.SetSystemEventState(
                        self._hSimConnect,
                        self._dll.EventID.EVENT_SIM_PAUSE_STATE.value,
                        SIMCONNECT_STATE.SIMCONNECT_STATE_ON,
                    )

                    # Request a notification when the flight is un-paused.
                    self._dll.SubscribeToSystemEvent(
                        self._hSimConnect,
                        self._dll.EventID.EVENT_SIM_RUNNING.value,
                        b"Sim",
                    )
                    # aircraft loaded data
                    self._dll.SubscribeToSystemEvent(
                        self._hSimConnect,
                        self._dll.EventID.EVENT_SIM_REQUEST_AIRCRAFT.value,
                        b"AircraftLoaded",
                    )

                    syslog.info("\tinterface connected")
                    if not self.run():
                        return False
                    self.handler.simconnect_connected.emit()

                else:
                    # error
                    self._request_abort = True
                    return False

            el.module_state_change.emit("simconnect", True)
            return True
        finally:
            with self._thread_lock:
                self._connecting = False

    def run(self):
        with self._thread_lock:
            starting = self._runThread is None or not self._runThread.is_alive()
            if starting:
                self._connection_ready.clear()
                self._running = True
                self._runThread = threading.Thread(target=self._run, name="Simconnect Run", daemon=True)
                self._runThread.start()
        if starting:
            self._connection_ready.wait(3)
            if not self.ok:
                self.exit()
        return self.ok

    def _run(self):
        self._is_loop_running = True
        # syslog = logging.getLogger("system")
        verbose = gremlin.config.Configuration().verbose_mode_simconnect
        if verbose:
            syslog.info("SIMCONNECT: run loop start")
        error_count = 5
        while self._running:
            try:
                self._dll.CallDispatch(self._hSimConnect, self._my_dispatch_proc_rd, None)
                time.sleep(0.002)
            except Exception:
                error_count -= 1
                if error_count == 0:
                    with self._thread_lock:
                        self._running = False

        # close the connection
        try:
            if self._dll is not None and self._hSimConnect:
                self._dll.Close(self._hSimConnect)
        except Exception:
            pass
        self._hSimConnect = HANDLE()
        self._dll = None
        self._ok = False
        self._my_dispatch_proc_rd = None
        self._is_connected = False
        for request in list(self.Requests.values()):
            request.defined = False
            request.DATA_DEFINITION_ID = None
            request.CLIENT_DATA_ID = None
            request.buffer = None
            request.LastData = 0
        self.Requests.clear()
        self._connection_ready.set()
        try:
            self.handler.simconnect_disconnected.emit()
        except Exception:
            pass

        if verbose:
            syslog.info("SIMCONNECT: run loop end")
        self._is_loop_running = False

    def disconnect(self):
        """disconnects from the sim"""
        stopped = self.exit()
        self._last_loaded_aircraft = None
        self._last_loaded_aircraft_cfg = None
        return stopped

    def exit(self):
        """disconnects from the sim"""
        with self._thread_lock:
            self._running = False
            thread = self._runThread
        if thread is None:
            return True
        if thread is threading.current_thread():
            return False
        # The dispatch thread is a daemon, which safeJoin skips.
        thread.join(timeout=2.0)
        if thread.is_alive():
            syslog.warning("SIMCONNECT: dispatch thread has not stopped")
            return False
        with self._thread_lock:
            if self._runThread is not thread:
                return self._runThread is None
            self._runThread = None
        el = gremlin.event_handler.EventListener()
        el.module_state_change.emit("simconnect", None)
        return True

    def is_connected(self, auto_connect=True):
        """determines if connected and optionally starts the connection"""
        if self._request_abort:
            return False
        return self.ok

    def is_running(self, auto_connect=True):
        """determines if the event loop is running or not"""
        if self._request_abort:
            return False
        if not self._is_loop_running and auto_connect:
            self.connect()

        return self._is_loop_running

    def map_to_sim_event(self, name):
        # syslog = logging.getLogger("system")
        if self._dll is not None:
            for m in self._dll.EventID:
                if name.decode() == m.name:
                    if self.verbose_details:
                        syslog.info(f"SIMCONNECT: already have event: {name} {m}")
                    return m

            names = [m.name for m in self._dll.EventID] + [name.decode()]
            event_ids = Enum(self._dll.EventID.__name__, names)
            evnt = list(event_ids)[-1]
            try:
                err = self._dll.MapClientEventToSimEvent(self._hSimConnect, evnt.value, name)
                if self.IsHR(err, 0):
                    self._dll.EventID = event_ids
                    return evnt
            except Exception:
                syslog.error(f"SIMCONNECT:Error: MapToSimEvent error: event: {err}")
                pass

        syslog.error(f"SIMCONNECT:Error: MapToSimEvent: not connected event: {name}")
        return None

    def add_to_notification_group(self, group, event, maskable: bool = False):
        if self._dll is not None:
            self._dll.AddClientEventToNotificationGroup(self._hSimConnect, group, event, maskable)

    def _request_data(self, request: Request):
        if self._dll is not None:
            request.buffer = None
            if request.is_client_data:
                self._dll.RequestClientData(
                    self._hSimConnect,
                    request.CLIENT_DATA_ID.value,
                    request.DATA_REQUEST_ID.value,
                    request.DATA_DEFINITION_ID.value,
                    SIMCONNECT_PERIOD.SIMCONNECT_PERIOD_ONCE,
                    SIMCONNECT_CLIENT_DATA_REQUEST_FLAG.SIMCONNECT_CLIENT_DATA_REQUEST_FLAG_DEFAULT,
                )
            else:
                self._dll.RequestDataOnSimObjectType(
                    self._hSimConnect,
                    request.DATA_REQUEST_ID.value,
                    request.DATA_DEFINITION_ID.value,
                    0,
                    SIMCONNECT_SIMOBJECT_TYPE.SIMCONNECT_SIMOBJECT_TYPE_USER,
                )
            temp = DWORD(0)
            self._dll.GetLastSentPacketID(self._hSimConnect, temp)
            request.LastID = temp.value

    def _request_periodic_data(self, request: Request):
        if self._dll is not None:
            request.buffer = None
            if request.is_client_data:
                self._dll.RequestClientData(
                    self._hSimConnect,
                    request.CLIENT_DATA_ID.value,
                    request.DATA_REQUEST_ID.value,
                    request.DATA_DEFINITION_ID.value,
                    SIMCONNECT_PERIOD.SIMCONNECT_PERIOD_VISUAL_FRAME,
                    SIMCONNECT_DATA_REQUEST_FLAG.SIMCONNECT_DATA_REQUEST_FLAG_CHANGED,
                    0,  # origin The number of times the data should be transmitted before this communication is ended. The default is zero, which means the data should be transmitted endlessly.
                    0,  # interval The number of times the data should be transmitted before this communication is ended. The default is zero, which means the data should be transmitted endlessly.
                    0,  # limit The number of times the data should be transmitted before this communication is ended. The default is zero, which means the data should be transmitted endlessly.
                )
            else:
                self._dll.RequestDataOnSimObject(
                    self._hSimConnect,
                    request.DATA_REQUEST_ID.value,
                    request.DATA_DEFINITION_ID.value,
                    0,  # object ID 0 = aircraft
                    SIMCONNECT_PERIOD.SIMCONNECT_PERIOD_VISUAL_FRAME,  #  specifies how often the data is to be sent by the server and received by the client
                    SIMCONNECT_DATA_REQUEST_FLAG.SIMCONNECT_DATA_REQUEST_FLAG_CHANGED,  # 0 or changed or tagged
                    0,  # origin The number of times the data should be transmitted before this communication is ended. The default is zero, which means the data should be transmitted endlessly.
                    0,  # interval The number of times the data should be transmitted before this communication is ended. The default is zero, which means the data should be transmitted endlessly.
                    0,  # limit The number of times the data should be transmitted before this communication is ended. The default is zero, which means the data should be transmitted endlessly.
                )
            temp = DWORD(0)
            self._dll.GetLastSentPacketID(self._hSimConnect, temp)
            request.LastID = temp.value

    def stop_periodic_data(self, request):
        """stops a request for periodic data setup with request_periodic_data"""
        if self._dll is not None:
            request.buffer = None
            if request.is_client_data:
                self._dll.RequestClientData(
                    self._hSimConnect,
                    request.CLIENT_DATA_ID.value,
                    request.DATA_REQUEST_ID.value,
                    request.DATA_DEFINITION_ID.value,
                    SIMCONNECT_PERIOD.SIMCONNECT_PERIOD_NEVER,
                    SIMCONNECT_CLIENT_DATA_REQUEST_FLAG.SIMCONNECT_CLIENT_DATA_REQUEST_FLAG_DEFAULT,
                )

            else:
                self._dll.RequestDataOnSimObject(
                    self._hSimConnect,
                    request.DATA_REQUEST_ID.value,
                    request.DATA_DEFINITION_ID.value,
                    0,
                    SIMCONNECT_PERIOD.SIMCONNECT_PERIOD_NEVER,
                )

    def clear(self, request):
        """clears a request"""
        if self._dll is not None and request and request.DATA_DEFINITION_ID:
            self._dll.ClearClientDataDefinition(self._hSimConnect, request.DATA_DEFINITION_ID.value)

    def discard_data_request(self, request):
        """Retire a polled SimVar definition and ignore any late replies."""
        definition = request.DATA_DEFINITION_ID
        if definition is None:
            return
        self.Requests.pop(request.DATA_REQUEST_ID.value, None)
        request.defined = False
        dll = self._dll
        if dll is not None:
            dll.ClearDataDefinition(self._hSimConnect, definition.value)

    def set_data(self, request: Request):
        if self._dll is None:
            self.connect()
        if self._dll is None:
            syslog.warning(f"SIMCONNECT:Setdata: not connected - request : {request.definitions}")
            return False
        if request.buffer is None:
            return False
        rtype = request.definitions[0][1].decode()
        if "string" in rtype.lower():
            pyarr = bytearray(request.buffer)
            dataarray = (ctypes.c_char * len(pyarr))(*pyarr)
        else:
            pyarr = list([request.buffer])
            dataarray = (ctypes.c_double * len(pyarr))(*pyarr)

        pObjData = cast(dataarray, c_void_p)
        err = self._dll.SetDataOnSimObject(
            self._hSimConnect,
            request.DATA_DEFINITION_ID.value,
            SIMCONNECT_SIMOBJECT_TYPE.SIMCONNECT_SIMOBJECT_TYPE_USER,
            SIMCONNECT_DATA_SET_FLAG.SIMCONNECT_DATA_SET_FLAG_DEFAULT,
            1,  # one element
            sizeof(ctypes.c_double) * len(pyarr),  # size of the element in bytes
            pObjData,
        )
        if self.IsHR(err, 0):
            # LOGGER.debug("Request Sent")
            return True
        else:
            return False

    def get_data(self, request):
        self._request_data(request)
        retries = 0
        while request.buffer is None and retries < request.attempts:
            time.sleep(0.1)
            retries += 1
        if request.buffer is None:
            if self.verbose:
                syslog.warning(f"SIMCONNECT:warning: timeout in request {request}")
            return False
        return True

    def get_periodic_data(self, request):
        """requests periodic data (data will be sent on change via the event system)"""
        self._request_periodic_data(request)

    def send_event(self, evnt, data=DWORD(0)):
        if self._dll is None:
            return False
        try:
            err = self._dll.TransmitClientEvent(
                self._hSimConnect,
                SIMCONNECT_OBJECT_ID_USER,
                evnt.value,
                data,
                SIMCONNECT_GROUP_PRIORITY_HIGHEST,
                SIMCONNECT_EVENT_FLAG_GROUPID_IS_PRIORITY,  # DWORD(16),
            )

            if self.IsHR(err, 0):
                # LOGGER.debug("Event Sent")
                return True
            else:
                return False
        except Exception:
            pass
        return False

    def new_client_data_definition_id(self):
        if self._dll is None:
            return None

        _name = "ClientDataDef_" + str(len(list(self._dll.CLIENT_DATA_DEFINITION_ID)))
        names = [m.name for m in self._dll.CLIENT_DATA_DEFINITION_ID] + [_name]
        self._dll.CLIENT_DATA_DEFINITION_ID = Enum(self._dll.CLIENT_DATA_DEFINITION_ID.__name__, names)
        CLIENT_DATA_DEFINITION_ID = list(self._dll.CLIENT_DATA_DEFINITION_ID)[-1]
        return CLIENT_DATA_DEFINITION_ID

    def new_def_id(self):
        if self._dll is None:
            return None

        _name = "Definition_" + str(len(list(self._dll.DATA_DEFINITION_ID)))
        names = [m.name for m in self._dll.DATA_DEFINITION_ID] + [_name]

        self._dll.DATA_DEFINITION_ID = Enum(self._dll.DATA_DEFINITION_ID.__name__, names)
        DEFINITION_ID = list(self._dll.DATA_DEFINITION_ID)[-1]
        return DEFINITION_ID

    def new_client_data_id(self):
        if self._dll is None:
            return None

        _name = "ClientData_" + str(len(list(self._dll.CLIENT_DATA_ID)))
        names = [m.name for m in self._dll.CLIENT_DATA_ID] + [_name]

        self._dll.CLIENT_DATA_ID = Enum(self._dll.CLIENT_DATA_ID.__name__, names)
        CLIENT_ID = list(self._dll.CLIENT_DATA_ID)[-1]
        return CLIENT_ID

    def new_request_id(self):
        if self._dll is None:
            return None

        name = "Request_" + str(len(self._dll.DATA_REQUEST_ID))
        names = [m.name for m in self._dll.DATA_REQUEST_ID] + [name]
        self._dll.DATA_REQUEST_ID = Enum(self._dll.DATA_REQUEST_ID.__name__, names)
        REQUEST_ID = list(self._dll.DATA_REQUEST_ID)[-1]

        return REQUEST_ID

    def add_waypoints(self, _waypointlist):
        if self._dll is None:
            return
        if self.DEFINITION_WAYPOINT is None:
            self.DEFINITION_WAYPOINT = self.new_def_id()
            _err = self._dll.AddToDataDefinition(
                self._hSimConnect,
                self.DEFINITION_WAYPOINT.value,
                b"AI WAYPOINT LIST",
                b"number",
                SIMCONNECT_DATATYPE.SIMCONNECT_DATATYPE_WAYPOINT,
                0,
                SIMCONNECT_UNUSED,
            )
        pyarr = []
        for waypt in _waypointlist:
            for e in waypt._fields_:
                pyarr.append(getattr(waypt, e[0]))
        dataarray = (ctypes.c_double * len(pyarr))(*pyarr)
        _pObjData = cast(dataarray, c_void_p)
        _sx = int(sizeof(ctypes.c_double) * (len(pyarr) / len(_waypointlist)))
        return

    def set_pos(
        self,
        _Altitude,
        _Latitude,
        _Longitude,
        _Airspeed,
        _Pitch=0.0,
        _Bank=0.0,
        _Heading=0,
        _OnGround=0,
    ):

        if self._dll is None:
            return False

        Init = SIMCONNECT_DATA_INITPOSITION()
        Init.Altitude = _Altitude
        Init.Latitude = _Latitude
        Init.Longitude = _Longitude
        Init.Pitch = _Pitch
        Init.Bank = _Bank
        Init.Heading = _Heading
        Init.OnGround = _OnGround
        Init.Airspeed = _Airspeed

        if self.DEFINITION_POS is None:
            self.DEFINITION_POS = self.new_def_id()
            _err = self._dll.AddToDataDefinition(
                self._hSimConnect,
                self.DEFINITION_POS.value,
                b"Initial Position",
                b"",
                SIMCONNECT_DATATYPE.SIMCONNECT_DATATYPE_INITPOSITION,
                0,
                SIMCONNECT_UNUSED,
            )

        hr = self._dll.SetDataOnSimObject(
            self._hSimConnect,
            self.DEFINITION_POS.value,
            SIMCONNECT_OBJECT_ID_USER,
            0,
            0,
            sizeof(Init),
            pointer(Init),
        )
        if self.IsHR(hr, 0):
            return True
        else:
            return False

    def load_flight_plan(self, pln_path):
        if self._dll is None:
            return False
        hr = self._dll.FlightPlanLoad(self._hSimConnect, pln_path.encode())
        if self.IsHR(hr, 0):
            return True
        else:
            return False

    # def save_flight(
    # 	self,
    # 	flt_path,
    # 	flt_title,
    # 	flt_description,
    # 	flt_mission_type='FreeFlight',
    # 	flt_mission_location='Custom departure',
    # 	flt_original_flight='',
    # 	flt_flight_type='NORMAL'):

    # 	if self._dll is None:
    # 		return False
    # 	hr = self._dll.FlightSave(self._hSimConnect, flt_path.encode(), flt_title.encode(), flt_description.encode(), 0)
    # 	if not self.IsHR(hr, 0):
    # 		return False

    # 	dicp = self.flight_to_dic(flt_path)
    # 	if 'MissionType' not in dicp['Main']:
    # 		dicp['Main']['MissionType'] = flt_mission_type

    # 	if 'MissionLocation' not in dicp['Main']:
    # 		dicp['Main']['MissionLocation'] = flt_mission_location

    # 	if 'FlightType' not in dicp['Main']:
    # 		dicp['Main']['FlightType'] = flt_flight_type

    # 	if 'OriginalFlight' not in dicp['Main']:
    # 		dicp['Main']['OriginalFlight'] = flt_original_flight
    # 	self.dic_to_flight(dicp, flt_path)

    # 	return False

    def get_paused(self):
        if self._dll is None:
            return False
        _hr = self._dll.RequestSystemState(self._hSimConnect, self._dll.EventID.EVENT_SIM_PAUSED, b"Sim")

    def dic_to_flight(self, dic, fpath):
        with open(fpath, "w") as tempfile:
            for root in dic:
                tempfile.write(f"\n[{root}]\n")
                for member in dic[root]:
                    tempfile.write(f"{member}={dic[root][member]}\n")

    def flight_to_dic(self, fpath):
        while not os.path.isfile(fpath):
            time.sleep(0.5)
        dic = {}
        index = ""
        with open(fpath, "r") as tempfile:
            for line in tempfile.readlines():
                if line[0] == "[":
                    index = line[1:-2]
                    dic[index] = {}
                else:
                    if index != "" and line != "\n":
                        temp = line.split("=")
                        dic[index][temp[0]] = temp[1].strip()
        return dic

    def sendText(
        self,
        text,
        timeSeconds=5,
        TEXT_TYPE=SIMCONNECT_TEXT_TYPE.SIMCONNECT_TEXT_TYPE_PRINT_WHITE,
    ):
        if self._dll is None:
            return False
        pyarr = bytearray(text.encode())
        dataarray = (ctypes.c_char * len(pyarr))(*pyarr)
        pObjData = cast(dataarray, c_void_p)
        self._dll.Text(
            self._hSimConnect,
            TEXT_TYPE,
            timeSeconds,
            0,
            sizeof(ctypes.c_double) * len(pyarr),
            pObjData,
        )

    def createSimulatedObject(self, name, lat, lon, rqst, hdg=0, gnd=1, alt=0, pitch=0, bank=0, speed=0):
        if self._dll is None:
            return False
        simInitPos = SIMCONNECT_DATA_INITPOSITION()
        simInitPos.Altitude = alt
        simInitPos.Latitude = lat
        simInitPos.Longitude = lon
        simInitPos.Pitch = pitch
        simInitPos.Bank = bank
        simInitPos.Heading = hdg
        simInitPos.OnGround = gnd
        simInitPos.Airspeed = speed
        self._dll.AICreateSimulatedObject(self._hSimConnect, name.encode(), simInitPos, rqst.value)

    def createClientData(self, request_id, size=4096, flags=0):
        """creates a user data area
        https://docs.flightsimulator.com/html/Programming_Tools/SimConnect/API_Reference/Events_And_Data/SimConnect_CreateClientData.htm
        """
        if self._dll is None:
            return False
        hr = self._dll.CreateClientData(self._hSimConnect, request_id, size, flags)
        if not self.IsHR(hr, 0):
            return False
        return True

    def addToClientDataDefinition(self, definition_id, offset, size):
        """adds to the client data definition, returns true on success"""
        if self._dll is None:
            return False
        hr = self._dll.AddToClientDataDefinition(self._hSimConnect, definition_id, offset, size, 0, 0)
        if not self.IsHR(hr, 0):
            return False
        return True

    def requestAircraftLoaded(self):
        """makes a request for the current loaded aircraft"""
        if self._dll:
            hr = self._dll.RequestSystemState(
                self._hSimConnect,
                self._dll.EventID.EVENT_SIM_REQUEST_AIRCRAFT.value,
                b"AircraftLoaded",
            )
            if not self.IsHR(hr, 0):
                return False
            return True
        return False

    def requestSimObjectsAndLiveries(self):
        """makes a request for the user flyable aircraft list"""
        if self._dll:
            self.AicraftLiveries.clear()
            hr = self._dll.EnumerateSimObjectsAndLiveries(
                self._hSimConnect,
                self._dll.EventID.EVENT_SIM_REQUEST_ENUMERATE_SIM_OBJECTS_AND_LIVERIES.value,
                SIMCONNECT_SIMOBJECT_TYPE.SIMCONNECT_SIMOBJECT_TYPE_USER,
            )
            if not self.IsHR(hr, 0):
                return False
            return True
        return False

    def getSimObjects(self) -> list[str]:
        """gets the current list of aircraft - gets the results of  requestSimObjectsAndLiveries()"""
        return list(self.AicraftLiveries.keys())

    def save_flight(self, the_path: str, title: str = "", description: str = ""):
        """save the current flight"""
        if self._dll:
            b_the_path = the_path.encode()
            b_title = title.encode()
            b_description = description.encode()
            hr = self._dll.FlightSave(self._hSimConnect, b_title, b_the_path, b_description, 0)
            if not self.IsHR(hr, 0):
                return False
            return True
        return False

    def load_flight(self, the_path: str):
        """loads a saved flight"""
        if self._dll:
            b_the_path = the_path.encode()
            hr = self._dll.FlightLoad(self._hSimConnect, b_the_path)
            if not self.IsHR(hr, 0):
                return False
            return True
        return False
