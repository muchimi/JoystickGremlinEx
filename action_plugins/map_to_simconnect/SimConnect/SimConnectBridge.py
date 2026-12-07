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

import logging
import re
import struct
import threading
import traceback
from collections import deque
from ctypes import *
from itertools import count
from secrets import randbits

from psygnal import Signal
from PySide6 import QtCore

import gremlin.config
import gremlin.event_handler

from .Enum import *
from .SimConnect import SimConnect, SimConnectEventHandler

kPacketDefinition = 6124
kPublicDownlinkArea = 6125
kPublicUplinkArea = 6126
kUplinkRequest = 6125
kDownlinkRequest = 6126
kPacketDataSize = 1024
_LVAR_BATCH_CAPABILITY = b"lvar-batch-v1"
_LVAR_BATCH_HEADER = struct.Struct("<HH")
_MAX_LVAR_LIST_BYTES = 1000 * kPacketDataSize

syslog = logging.getLogger("system")


class BridgeCommands(IntEnum):
    ExecuteCalculatorCode = 0
    GetNamedVariable = 1
    GetVariableList = 2
    Ping = 3
    GetAircraftList = 4
    SimConnectError = 5  # occurs when a simconnect error occurs inside the WASM module
    GetVariableListBatch = 6


kPublicDownlinkChannel = b"muchimi.gremlinex.downlink"
kPublicUplinkChannel = b"muchimi.gremlinex.uplink"


class BRIDGE_PACKET(Structure):
    _fields_ = [
        ("id", c_int32),  # id - integer
        ("code", c_int32),  # command code
        ("data", c_char * kPacketDataSize),  # string max KPacketSize
    ]


kPacketSize = sizeof(BRIDGE_PACKET)
_CLIENT_DATA_OFFSET = SIMCONNECT_RECV_CLIENT_BYTE_DATA.dwData.offset


class SimConnectBridge(QtCore.QObject):
    """Simconnect bridge for GremlinEx"""

    lvars_loaded = QtCore.Signal(object)  # sent when lvars are received
    named_variable_received = QtCore.Signal(int, float)
    aircraft_list_loaded = Signal(object)  # sends the aircraft list (map of [aircraft][list of liveries] )
    alive = Signal()  # sent when pong is received (alive signal)

    def __init__(self, sm: SimConnect):
        super().__init__()

        self.sm = sm
        # add our dispatch handler to simconnect
        handler = SimConnectEventHandler()
        handler.status_callback_clicked.connect(self._sync_bridge)
        self._lifecycle_lock = threading.Lock()
        self._registered_dll = None
        self._registration_count = 0
        self._started = False
        self._alive = False  # true if alive (pong command received)
        self._packet_ids = count(randbits(30))
        self._pending_pings = deque(maxlen=256)
        self._supports_lvar_batch = False
        self.version = None
        self._lvar_lock = threading.Lock()
        self._lvar_request = None
        self._lvar_names = None
        self._lvar_bytes = bytearray()
        self._lvar_sequence = 0
        self._aircraft_map = {}  # list of aicrafts keyed by aircraft name, holds liveries as a list
        self._aircraft_loading = False
        el = gremlin.event_handler.EventListener()
        self._ping_stop = None
        el.shutdown.connect(self._shutdown)

    def start(self):
        with self._lifecycle_lock:
            if self._started:
                self.ping()
                return
            if not self.sm.ok:
                return

            try:
                syslog.info("SIMCONNECT BRIDGE: starting...")
                dll = self.sm._dll
                handle = self.sm._hSimConnect
                self._register_packet_channels(dll, handle)
                result = dll.RequestClientData(
                    handle,
                    kPublicDownlinkArea,
                    kDownlinkRequest,
                    kPacketDefinition,
                    SIMCONNECT_CLIENT_DATA_PERIOD.SIMCONNECT_CLIENT_DATA_PERIOD_ON_SET,
                    SIMCONNECT_CLIENT_DATA_REQUEST_FLAG.SIMCONNECT_CLIENT_DATA_REQUEST_FLAG_CHANGED,
                    0, 0, 0,
                )
                if not self.sm.IsHR(result, 0):
                    raise RuntimeError(f"Could not subscribe to bridge downlink (HRESULT {result}).")
                self.sm.register_client_data_handler(self.client_data_callback_handler)
                self._alive = False
                self._started = True
                self.ping()
            except Exception:
                syslog.exception("SIMCONNECT BRIDGE: start error")

    def _register_packet_channels(self, dll, handle):
        # SimConnect keeps definitions and name mappings until the client closes.
        # The native client creates a new DLL wrapper for each connection.
        if self._registered_dll is not dll:
            self._registered_dll = dll
            self._registration_count = 0
        registrations = (
            (dll.AddToClientDataDefinition, (kPacketDefinition, 0, kPacketSize, 0.0, SIMCONNECT_UNUSED)),
            (dll.MapClientDataNameToID, (kPublicDownlinkChannel, kPublicDownlinkArea)),
            (dll.MapClientDataNameToID, (kPublicUplinkChannel, kPublicUplinkArea)),
        )
        for register, args in registrations[self._registration_count:]:
            result = register(handle, *args)
            if not self.sm.IsHR(result, 0):
                raise RuntimeError(f"Could not register bridge data {args} (HRESULT {result}).")
            self._registration_count += 1

    @property
    def is_alive(self) -> bool:
        """true if connnected"""
        return self._alive

    def stop(self):
        with self._lifecycle_lock:
            if not self._started:
                return
            self._started = False
            if self._ping_stop is not None:
                self._ping_stop.set()
            self._alive = False
            self._supports_lvar_batch = False
            self.version = None
            with self._lvar_lock:
                self._lvar_request = None
                self._lvar_names = None
                self._lvar_bytes.clear()
            self._aircraft_loading = False
            self.sm.unregister_client_data_handler(self.client_data_callback_handler)
            if self.sm.ok:
                # syslog = logging.getLogger("system")
                syslog.info("SIMCONNECT BRIDGE: stop")
                try:
                    if self.sm._dll:
                        self.sm._dll.RequestClientData(
                            self.sm._hSimConnect,
                            kPublicDownlinkArea,
                            kDownlinkRequest,
                            kPacketDefinition,
                            SIMCONNECT_CLIENT_DATA_PERIOD.SIMCONNECT_CLIENT_DATA_PERIOD_NEVER,
                            SIMCONNECT_CLIENT_DATA_REQUEST_FLAG.SIMCONNECT_CLIENT_DATA_REQUEST_FLAG_DEFAULT,
                            0,
                            0,
                            0,
                        )
                except Exception:
                    pass

    def _get_next_id(self):
        return next(self._packet_ids) & 0x7fffffff

    @QtCore.Slot()
    def _shutdown(self):
        """terminate issued"""

        self.stop()

    @QtCore.Slot()
    def _sync_bridge(self):
        """request to sync the bridge"""
        # syslog = logging.getLogger("system")
        syslog.info("SIMCONNECT BRIDGE: sync requested")
        if not self.connected:
            # not started or alive
            self.start()

    @property
    def connected(self):
        return self._started and self._alive

    def client_data_callback_handler(self, pData, cbData):
        """Decode one complete downlink packet while SimConnect owns its buffer."""
        if cbData < _CLIENT_DATA_OFFSET + kPacketSize:
            return
        client_data = cast(pData, POINTER(SIMCONNECT_RECV_CLIENT_BYTE_DATA)).contents
        if client_data.dwRequestID != kDownlinkRequest or client_data.dwDefineID != kPacketDefinition:
            return
        packet = cast(client_data.dwData, POINTER(BRIDGE_PACKET)).contents
        payload = string_at(addressof(packet) + BRIDGE_PACKET.data.offset, kPacketDataSize)
        text, _, extra = payload.partition(b"\0")

        match packet.code:
            case BridgeCommands.Ping:
                ping_stop = self._ping_stop
                if (text == b"#pong#" and self._started and ping_stop is not None
                        and not ping_stop.is_set() and packet.id in self._pending_pings):
                    capability, _, metadata = extra.partition(b"\0")
                    self._supports_lvar_batch = capability == _LVAR_BATCH_CAPABILITY
                    version = re.fullmatch(
                        rb"GremlinExModuleVersion=(\d{1,8}\.\d{1,8}\.\d{1,8})", metadata.partition(b"\0")[0]
                    )
                    self.version = version.group(1).decode("ascii") if version else None
                    self._alive = True
                    ping_stop.set()
                    self.alive.emit()
            case BridgeCommands.GetNamedVariable:
                self.named_variable_received.emit(packet.id, struct.unpack_from("<d", payload)[0])
            case BridgeCommands.GetVariableList | BridgeCommands.GetVariableListBatch:
                with self._lvar_lock:
                    if (packet.id, packet.code) != self._lvar_request:
                        return
                    if packet.code == BridgeCommands.GetVariableListBatch:
                        names = self._receive_lvar_batch(payload)
                    else:
                        names = self._receive_legacy_lvar(text)
                if names is not None:
                    self.lvars_loaded.emit(names)
            case BridgeCommands.GetAircraftList:
                self._receive_aircraft(text.decode("utf-8", errors="replace"))
            case BridgeCommands.SimConnectError:
                syslog.warning("SIMCONNECT BRIDGE: %s", text.decode("utf-8", errors="replace"))

    def _receive_lvar_batch(self, payload):
        sequence, length = _LVAR_BATCH_HEADER.unpack_from(payload)
        start = _LVAR_BATCH_HEADER.size
        if (sequence != self._lvar_sequence or length > len(payload) - start
                or len(self._lvar_bytes) + length > _MAX_LVAR_LIST_BYTES):
            self._lvar_request = None
            self._lvar_bytes.clear()
            syslog.warning("SIMCONNECT BRIDGE: incomplete or invalid LVar batch")
            return
        if length:
            self._lvar_bytes.extend(payload[start:start + length])
            self._lvar_sequence += 1
            return

        self._lvar_request = None
        stream = bytes(self._lvar_bytes)
        self._lvar_bytes.clear()
        if stream and not stream.endswith(b"\0"):
            syslog.warning("SIMCONNECT BRIDGE: unterminated LVar name in batch")
            return
        return [name.decode("utf-8", errors="replace") for name in stream.split(b"\0") if name]

    def _receive_legacy_lvar(self, text):
        if text == b"#lvar_begin#":
            self._lvar_names = []
        elif text == b"#lvar_end#" and self._lvar_names is not None:
            names, self._lvar_names = self._lvar_names, None
            self._lvar_request = None
            return names
        elif self._lvar_names is not None and text:
            self._lvar_names.append(text.decode("utf-8", errors="replace"))

    def _receive_aircraft(self, text):
        if text == "#ac_begin#":
            self._aircraft_map.clear()
            self._aircraft_loading = True
        elif text == "#ac_end#" and self._aircraft_loading:
            self._aircraft_loading = False
            aircraft, self._aircraft_map = self._aircraft_map, {}
            threading.Thread(
                target=self.aircraft_list_loaded.emit, args=(aircraft,), name="simconnect ac list"
            ).start()
        elif self._aircraft_loading:
            aircraft, separator, livery = text.partition("###")
            if separator and aircraft:
                self._aircraft_map.setdefault(aircraft, []).append(livery)

    def _send_packet(self, packet):
        result = self.sm._dll.SetClientData(
            self.sm._hSimConnect, kPublicUplinkArea, kPacketDefinition,
            SIMCONNECT_CLIENT_DATA_REQUEST_FLAG.SIMCONNECT_CLIENT_DATA_REQUEST_FLAG_DEFAULT,
            0, kPacketSize, cast(pointer(packet), c_void_p),
        )
        return self.sm.IsHR(result, 0)

    def _send_text_command(self, command, code, encoding):
        data = command.encode(encoding)
        if b"\0" in data or len(data) >= kPacketDataSize:
            raise ValueError("Bridge text must fit in 1023 bytes and contain no NUL characters.")
        packet_id = self._get_next_id()
        return packet_id if self._send_packet(BRIDGE_PACKET(packet_id, code, data)) else None

    def execute_calculator_code(self, command):
        try:
            return self._send_text_command(command, BridgeCommands.ExecuteCalculatorCode, "ascii") is not None
        except ValueError as error:
            syslog.warning("SIMCONNECT BRIDGE: calculator expression rejected: %s", error)
            return False
        except Exception:
            syslog.exception("SIMCONNECT BRIDGE: error executing calculator code")
            return False

    def get_variable(self, command):
        """Return the request ID used by named_variable_received."""
        try:
            return self._send_text_command(command, BridgeCommands.GetNamedVariable, "utf-8")
        except ValueError as error:
            syslog.warning("SIMCONNECT BRIDGE: variable name rejected: %s", error)
            return None
        except Exception:
            syslog.exception("SIMCONNECT BRIDGE: error requesting named variable")
            return None

    def ping(self):
        """Keep probing until the WASM module replies or the connection closes."""
        if self._alive or (self._ping_stop is not None and not self._ping_stop.is_set()):
            return
        self._pending_pings.clear()
        self._ping_stop = threading.Event()
        threading.Thread(
            target=self._ping_runner, args=(self._ping_stop,), name="SIMCONNECT wasm ping runner"
        ).start()

    def _ping_runner(self, stop):
        verbose = gremlin.config.Configuration().verbose_mode_simconnect
        try:
            while not stop.is_set():
                if verbose:
                    syslog.info("SIMCONNECT BRIDGE: sending ping")
                packet_id = self._get_next_id()
                self._pending_pings.append(packet_id)
                self._send_packet(BRIDGE_PACKET(packet_id, BridgeCommands.Ping))
                stop.wait(0.1)
        except Exception:
            if not stop.is_set():
                syslog.exception("SIMCONNECT BRIDGE: error sending ping")
        finally:
            stop.set()

    def get_lvars(self):
        """Request a fresh list using the format advertised by the module."""
        code = BridgeCommands.GetVariableListBatch if self._supports_lvar_batch else BridgeCommands.GetVariableList
        packet_id = self._get_next_id()
        request = (packet_id, code)
        with self._lvar_lock:
            self._lvar_request = request
            self._lvar_names = None
            self._lvar_bytes.clear()
            self._lvar_sequence = 0
        try:
            if self._send_packet(BRIDGE_PACKET(packet_id, code)):
                return True
        except Exception:
            syslog.exception("SIMCONNECT BRIDGE: error requesting LVar list")
        with self._lvar_lock:
            if self._lvar_request == request:
                self._lvar_request = None
        return False

    def getAircraftList(self):
        """Get the list of aircraft and liveries available to the user."""
        try:
            return self._send_packet(BRIDGE_PACKET(self._get_next_id(), BridgeCommands.GetAircraftList))
        except Exception:
            syslog.exception("SIMCONNECT BRIDGE: error requesting aircraft list")
            return False
