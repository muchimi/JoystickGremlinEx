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

"""telemetry data from MSFS via a SimConnect session.

the data is piped through the telemetry OSC messages

"""

from dataclasses import dataclass
from math import isfinite
from typing import Callable  # noqa: UP035

from PySide6 import QtCore

from gremlin.telemetry import TelemetryArgument, TelemetryCommand, TelemetryHub, TelemetrySource


@dataclass(frozen=True, slots=True)
class _Metric:
    path: str
    label: str
    unit: str
    simvar: bytes
    description: str = ""
    sim_unit: str | None = None
    convert: Callable[[float], float | bool] = float

    @property
    def definition(self):
        return self.simvar, (self.sim_unit or self.unit).encode("ascii")

    @property
    def command(self):
        kind = "boolean" if self.convert is bool else "number"
        return TelemetryCommand(
            self.path,
            self.label,
            (TelemetryArgument(self.label, kind, self.unit),),
            description=self.description,
        )


def _switch(path, label, simvar, description=""):
    return _Metric(path, label, "", simvar, description, sim_unit="Bool", convert=bool)


def _bearing(value):
    return value % 360


_METRICS = (
    _Metric("airspeed/indicated-kt", "Indicated airspeed", "Knots", b"AIRSPEED INDICATED", "The airspeed indicated by the aircraft's instrument."),
    _Metric("airspeed/true-kt", "True airspeed", "Knots", b"AIRSPEED TRUE"),
    _Metric("speed/ground-kt", "Ground speed", "Knots", b"GROUND VELOCITY"),
    _Metric("speed/vertical-ft-min", "Vertical speed", "Feet per minute", b"VERTICAL SPEED", "Positive when climbing, negative when descending."),
    _Metric(
        "altitude/indicated-ft",
        "Indicated altitude",
        "Feet",
        b"INDICATED ALTITUDE",
        "The altitude indicated by the aircraft's altimeter with its current pressure setting.",
    ),
    _Metric("altitude/msl-ft", "Altitude MSL", "Feet", b"PLANE ALTITUDE", "The aircraft's altitude relative to mean sea level. Values can be below zero."),
    _Metric(
        "altitude/agl-ft",
        "Altitude above ground",
        "Feet",
        b"PLANE ALT ABOVE GROUND",
        "The aircraft's height above the ground beneath it. Use this for a low-altitude warning.",
    ),
    _Metric("position/latitude-deg", "Latitude", "Degrees", b"PLANE LATITUDE", "Decimal degrees. Positive is north, negative is south."),
    _Metric("position/longitude-deg", "Longitude", "Degrees", b"PLANE LONGITUDE", "Decimal degrees. Positive is east, negative is west."),
    _Metric("heading/magnetic-deg", "Magnetic heading", "Degrees", b"PLANE HEADING DEGREES MAGNETIC", convert=_bearing),
    _Metric("heading/true-deg", "True heading", "Degrees", b"PLANE HEADING DEGREES TRUE", convert=_bearing),
    _Metric(
        "heading/ground-track-true-deg",
        "Ground track (true)",
        "Degrees",
        b"GPS GROUND TRUE TRACK",
        "Direction of travel over the ground, relative to true north.",
        convert=_bearing,
    ),
    _Metric("attitude/pitch-deg", "Pitch angle", "Degrees", b"PLANE PITCH DEGREES"),
    _Metric("attitude/bank-deg", "Bank angle", "Degrees", b"PLANE BANK DEGREES"),
    _Metric(
        "wind/direction-deg-true",
        "Wind direction (true)",
        "Degrees",
        b"AMBIENT WIND DIRECTION",
        "Wind direction relative to true north, from 0 up to but excluding 360. North is 0 and east is 90.",
        convert=_bearing,
    ),
    _Metric("wind/speed-kt", "Wind speed", "Knots", b"AMBIENT WIND VELOCITY", "Wind speed at the aircraft. Zero indicates calm air."),
    _Metric(
        "temperature/oat-c",
        "Outside air temperature",
        "Celsius",
        b"AMBIENT TEMPERATURE",
        "The outside air temperature at the aircraft. Values can be below zero.",
    ),
    _Metric("pressure/ambient-inhg", "Ambient pressure", "inHg", b"AMBIENT PRESSURE", "The local atmospheric pressure at the aircraft."),
    _Metric(
        "pressure/altimeter-inhg",
        "Altimeter setting",
        "inHg",
        b"KOHLSMAN SETTING HG:1",
        "The pressure reference set on the first altimeter, including standard pressure when STD is selected.",
    ),
    _switch("autopilot/engaged", "Autopilot engaged", b"AUTOPILOT MASTER"),
    _switch("autopilot/flight-director", "Flight director active", b"AUTOPILOT FLIGHT DIRECTOR ACTIVE"),
    _switch("autopilot/heading-hold", "Heading hold active", b"AUTOPILOT HEADING LOCK"),
    _switch("autopilot/altitude-hold", "Altitude hold active", b"AUTOPILOT ALTITUDE LOCK"),
    _switch("autopilot/airspeed-hold", "Airspeed hold active", b"AUTOPILOT AIRSPEED HOLD"),
    _switch("autopilot/vertical-speed-hold", "Vertical speed hold active", b"AUTOPILOT VERTICAL HOLD"),
    _switch("autopilot/nav-hold", "Navigation hold active", b"AUTOPILOT NAV1 LOCK"),
    _switch("autopilot/approach-hold", "Approach hold active", b"AUTOPILOT APPROACH HOLD"),
    _Metric("autopilot/selected-heading-deg", "Selected heading", "Degrees", b"AUTOPILOT HEADING LOCK DIR", convert=_bearing),
    _Metric("autopilot/selected-altitude-ft", "Selected altitude", "Feet", b"AUTOPILOT ALTITUDE LOCK VAR"),
    _Metric("autopilot/selected-airspeed-kt", "Selected airspeed", "Knots", b"AUTOPILOT AIRSPEED HOLD VAR"),
    _Metric("autopilot/selected-vertical-speed-ft-min", "Selected vertical speed", "Feet per minute", b"AUTOPILOT VERTICAL HOLD VAR"),
    _switch("lights/navigation", "Navigation lights on", b"LIGHT NAV:0"),
    _switch("lights/beacon", "Beacon lights on", b"LIGHT BEACON:0"),
    _switch("lights/landing", "Landing lights on", b"LIGHT LANDING:0"),
    _switch("lights/taxi", "Taxi lights on", b"LIGHT TAXI:0"),
    _switch("lights/strobe", "Strobe lights on", b"LIGHT STROBE:0"),
    _switch("lights/panel", "Panel lights on", b"LIGHT PANEL:0"),
    _switch("lights/cabin", "Cabin lights on", b"LIGHT CABIN:0"),
    _Metric("brake/left-pct", "Left brake position", "Percent", b"BRAKE LEFT POSITION", "0% is released and 100% is fully applied."),
    _Metric("brake/right-pct", "Right brake position", "Percent", b"BRAKE RIGHT POSITION", "0% is released and 100% is fully applied."),
    _switch("brake/parking", "Parking brake applied", b"BRAKE PARKING POSITION"),
    _Metric("steering/center-wheel-deg", "Center wheel steering angle", "Degrees", b"GEAR CENTER STEER ANGLE", "Negative is left and positive is right."),
    _switch("gear/on-ground", "Aircraft on ground", b"SIM ON GROUND"),
    _Metric("gear/center-extension-pct", "Center gear extension", "Percent", b"GEAR CENTER POSITION", "0% is retracted and 100% is fully extended."),
    _Metric("gear/left-extension-pct", "Left gear extension", "Percent", b"GEAR LEFT POSITION", "0% is retracted and 100% is fully extended."),
    _Metric("gear/right-extension-pct", "Right gear extension", "Percent", b"GEAR RIGHT POSITION", "0% is retracted and 100% is fully extended."),
    _Metric("flaps/handle-pct", "Flap handle position", "Percent", b"FLAPS HANDLE PERCENT"),
    _Metric("fuel/total-gal", "Total fuel", "Gallons", b"FUEL TOTAL QUANTITY"),
    _switch("electrical/master-battery", "Master battery on", b"ELECTRICAL MASTER BATTERY"),
    _switch("anti-ice/pitot-heat", "Pitot heat on", b"PITOT HEAT"),
)
_COMMANDS = tuple(metric.command for metric in _METRICS) + (
    TelemetryCommand(
        "engine/running",
        "Engine running",
        (TelemetryArgument("Engine", "boolean"),),
        repeated_argument=True,
        description="One argument per engine, in engine order (up to four). True means combustion is active. False means it is inactive.",
    ),
)
_ENGINE_DEFINITIONS = (
    (b"NUMBER OF ENGINES", b"Number"),
    (b"GENERAL ENG COMBUSTION:1", b"Bool"),
    (b"GENERAL ENG COMBUSTION:2", b"Bool"),
    (b"GENERAL ENG COMBUSTION:3", b"Bool"),
    (b"GENERAL ENG COMBUSTION:4", b"Bool"),
)


class SimConnectTelemetry(QtCore.QObject):
    """Handles the registration and setup of telemetry data from the SimConnect interface via the GED telemetry hub."""

    _sample_received = QtCore.Signal(object, object)
    _custom_sample_received = QtCore.Signal(object, object, float)

    def __init__(self, manager):
        super().__init__(manager)
        self._source = TelemetrySource("msfs", commands=_COMMANDS, module_name="MSFS")
        self._manager = manager
        self._client = manager.simconnect
        self._request = None
        self._custom_points = ()
        self._custom_requests = {}
        self._enabled_paths = frozenset()
        self._timer = QtCore.QTimer(self)  # polling timer
        self._timer.setInterval(100)
        self._timer.timeout.connect(self._poll)
        self._sample_received.connect(self._publish_sample, QtCore.Qt.ConnectionType.QueuedConnection)
        self._custom_sample_received.connect(self._publish_custom_sample, QtCore.Qt.ConnectionType.QueuedConnection)
        manager.connection_changed.connect(self._update_connection)
        TelemetryHub.events().settings_changed.connect(self._update_connection)
        self._source.channel.requested.connect(self._start_for_mapping)
        self._update_custom_points()

    @QtCore.Slot()
    def _start_for_mapping(self):
        if self._manager.simconnect_enabled and not self._manager.connected:
            from gremlin.worker import WorkManager

            WorkManager().submit(self._connect)

    def _connect(self, _args):
        self._manager.activate(force_retry=True, stop_profile_on_failure=False)

    @QtCore.Slot()
    def _update_connection(self):
        self._update_custom_points()
        connected = self._manager.connected
        enabled = self._source.enabled_paths() if connected else frozenset()
        if enabled == self._enabled_paths and (self._request is None or self._request.defined):
            return
        self._enabled_paths = enabled
        self._timer.stop()
        request, self._request = self._request, None
        if request is not None:
            self._client.discard_data_request(request)
        if not connected:
            self._source.clear()
        if not enabled:
            return

        from action_plugins.map_to_simconnect.SimConnect.SimConnect import Request

        metrics = tuple(metric for metric in _METRICS if metric.path in enabled)
        read_engines = "engine/running" in enabled
        definitions = tuple(metric.definition for metric in metrics)
        if read_engines:
            definitions += _ENGINE_DEFINITIONS
        self._request = Request(
            definitions[0],
            self._client,
            callback=lambda request: self._receive(request, metrics, read_engines),
            additional_definitions=definitions[1:],
        )
        if self._request._ensure_def():
            self._timer.start()
            self._poll()

    @QtCore.Slot()
    def _poll(self):
        if self._manager.connected and self._request is not None and self._request.defined:
            self._client._request_data(self._request)
        else:
            self._update_connection()

    def _receive(self, request, metrics, read_engines):
        values = request.buffer
        if values is None:
            return
        if not isinstance(values, tuple):
            values = (values,)
        sample = {metric.path: (metric.convert(value),) for metric, value in zip(metrics, values) if isfinite(value)}
        if read_engines:
            engine_count, *engines = values[len(metrics) :]
            if isfinite(engine_count):
                count = max(0, min(len(engines), int(engine_count)))
                if all(isfinite(running) for running in engines[:count]):
                    sample["engine/running"] = tuple(bool(running) for running in engines[:count])
        self._sample_received.emit(request, sample)

    @QtCore.Slot(object, object)
    def _publish_sample(self, request, sample):
        """publish the received data"""
        if request is self._request and request.defined and self._manager.connected:
            self._source.publish_frame(sample, complete=False)

    def _update_custom_points(self):
        hub = TelemetryHub()
        points = hub.msfs_points()
        if points != self._custom_points:
            hub.replace_commands("msfs", (point.command for point in points), remove=(point.path for point in self._custom_points))
            self._custom_points = points

        enabled = {point for point in points if hub.is_enabled(point.address)} if self._manager.connected else set()
        for point, request in tuple(self._custom_requests.items()):
            if point not in enabled or not request.defined:
                del self._custom_requests[point]
                self._client.stop_periodic_data(request)
                self._client.discard_data_request(request)
        if not self._manager.connected:
            self._source.clear()
        for point in points:
            if point in enabled and point not in self._custom_requests:
                from action_plugins.map_to_simconnect.SimConnect.Enum import SIMCONNECT_PERIOD
                from action_plugins.map_to_simconnect.SimConnect.SimConnect import Request

                # Each custom SimVar has its own definition. An invalid name or unit
                # can fail asynchronously in MSFS without affecting other readings.
                request = Request(
                    (point.simvar.encode("ascii"), point.unit.encode("ascii")),
                    self._client,
                    callback=lambda request, point=point: self._receive_custom(request, point),
                )
                if request._ensure_def():
                    self._custom_requests[point] = request
                    self._client._request_periodic_data(
                        request,
                        period=SIMCONNECT_PERIOD.SIMCONNECT_PERIOD_SECOND,
                        changed=False,
                    )

    def _receive_custom(self, request, point):
        value = request.buffer
        if value is not None and isfinite(value):
            self._custom_sample_received.emit(request, point, value)

    @QtCore.Slot(object, object, float)
    def _publish_custom_sample(self, request, point, value):
        if self._custom_requests.get(point) is request and request.defined and self._manager.connected:
            self._source.send_message(point.address, bool(value) if point.kind == "boolean" else value)
