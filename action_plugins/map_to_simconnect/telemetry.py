"""Sample flight data on the existing SimConnect session."""

from math import isfinite

from PySide6 import QtCore

from gremlin.telemetry import TelemetryArgument, TelemetryCommand, TelemetryHub, TelemetrySource

from .SimConnect.SimConnect import Request


_METRICS = (
    ("airspeed/indicated-kt", "Indicated airspeed", "Knots", b"AIRSPEED INDICATED",
     "The airspeed indicated by the aircraft's instrument."),
    ("altitude/indicated-ft", "Indicated altitude", "Feet", b"INDICATED ALTITUDE",
     "The altitude indicated by the aircraft's altimeter with its current pressure setting."),
    ("altitude/msl-ft", "Altitude MSL", "Feet", b"PLANE ALTITUDE",
     "The aircraft's altitude relative to mean sea level. Values can be below zero."),
    ("altitude/agl-ft", "Altitude above ground", "Feet", b"PLANE ALT ABOVE GROUND",
     "The aircraft's height above the ground beneath it. Use this for a low-altitude warning."),
    ("wind/direction-deg-true", "Wind direction (true)", "Degrees", b"AMBIENT WIND DIRECTION",
     "Wind direction relative to true north, from 0 up to but excluding 360. North is 0 and east is 90."),
    ("wind/speed-kt", "Wind speed", "Knots", b"AMBIENT WIND VELOCITY",
     "Wind speed at the aircraft. Zero indicates calm air."),
    ("temperature/oat-c", "Outside air temperature", "Celsius", b"AMBIENT TEMPERATURE",
     "The outside air temperature at the aircraft. Values can be below zero."),
    ("pressure/ambient-inhg", "Ambient pressure", "inHg", b"AMBIENT PRESSURE",
     "The local atmospheric pressure at the aircraft."),
    ("pressure/altimeter-inhg", "Altimeter setting", "inHg", b"KOHLSMAN SETTING HG:1",
     "The pressure reference set on the first altimeter, including standard pressure when STD is selected."),
)
_COMMANDS = tuple(TelemetryCommand(path, label, (TelemetryArgument(label, "number", unit),), description=description)
                  for path, label, unit, _, description in _METRICS) + (
    TelemetryCommand(
        "engine/running", "Engine running", (TelemetryArgument("Engine", "boolean"),), repeated_argument=True,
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
    _sample_received = QtCore.Signal(object, object)

    def __init__(self, manager):
        super().__init__(manager)
        self._source = TelemetrySource("msfs", commands=_COMMANDS, module_name="MSFS")
        self._manager = manager
        self._client = manager.simconnect
        self._request = None
        self._enabled_paths = frozenset()
        self._timer = QtCore.QTimer(self)
        self._timer.setInterval(100)
        self._timer.timeout.connect(self._poll)
        self._sample_received.connect(self._publish_sample, QtCore.Qt.ConnectionType.QueuedConnection)
        manager.connection_changed.connect(self._update_connection)
        TelemetryHub.events().settings_changed.connect(self._update_connection)
        self._source.channel.requested.connect(self._start_for_mapping)

    @QtCore.Slot()
    def _start_for_mapping(self):
        if self._manager.simconnect_enabled and not self._manager.connected:
            from gremlin.worker import WorkManager

            WorkManager().submit(self._connect)

    def _connect(self, _args):
        self._manager.activate(force_retry=True, stop_profile_on_failure=False)

    @QtCore.Slot()
    def _update_connection(self):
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

        metrics = tuple(metric for metric in _METRICS if metric[0] in enabled)
        read_engines = "engine/running" in enabled
        definitions = tuple((simvar, unit.encode("ascii")) for _, _, unit, simvar, _ in metrics)
        if read_engines:
            definitions += _ENGINE_DEFINITIONS
        self._request = Request(
            definitions[0], self._client, callback=lambda request: self._receive(request, metrics, read_engines),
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
        if not all(isfinite(value) for value in values):
            return
        sample = {metric[0]: (value,) for metric, value in zip(metrics, values)}
        wind_address = "wind/direction-deg-true"
        if wind_address in sample:
            sample[wind_address] = (sample[wind_address][0] % 360,)
        if read_engines:
            engine_count, *engines = values[len(metrics):]
            count = max(0, min(len(engines), int(engine_count)))
            sample["engine/running"] = tuple(bool(running) for running in engines[:count])
        self._sample_received.emit(request, sample)

    @QtCore.Slot(object, object)
    def _publish_sample(self, request, sample):
        if request is self._request and request.defined and self._manager.connected:
            self._source.publish_frame(sample)
