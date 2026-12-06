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


"""Publish local hardware readings through the GEX telemetry hub."""

import ctypes
import json
import logging
import math
import re
import struct
import sys
from collections import defaultdict
from contextlib import closing
from ctypes import wintypes
from dataclasses import dataclass
from http.client import HTTPConnection, HTTPException
from threading import Event, Thread
from time import monotonic

import psutil

from gremlin.telemetry import TelemetryArgument, TelemetryCommand, TelemetryHub, TelemetrySource
from gremlin.telemetry.presentmon import PresentMonSampler

syslog = logging.getLogger("system")
_MODULE = "hardware"
_MODULE_NAME = "Hardware monitoring"
_DEFAULT_SAMPLE_INTERVAL = 0.5 # in seconds
_sample_interval = _DEFAULT_SAMPLE_INTERVAL
_GIB = 1024**3
_LHM_PORT = 8085
_LHM_RESPONSE_LIMIT = 4 * 1024 * 1024


def set_overlay_poll_interval(interval_ms: int):
    """Speed up the shared hardware sampler when an active overlay requests it."""
    global _sample_interval
    _sample_interval = min(_DEFAULT_SAMPLE_INTERVAL, max(0.1, interval_ms / 1000))

_COMMON = {
    "cpu/utilization": ("CPU utilization", "%", "Total CPU utilization."),
    "cpu/temperature": ("CPU temperature", "°C", "Hottest reported CPU package or core."),
    "cpu/power": ("CPU package power", "W", "Highest reported CPU package power. Requires a hardware sensor provider."),
    "cpu/clock": ("CPU clock", "MHz", "Processor frequency reported by the host."),
    "memory/utilization": ("System memory utilization", "%", "Percent of physical memory in use."),
    "memory/available": ("Available system memory", "GiB", "Physical memory available to applications."),
    "memory/total": ("Total system memory", "GiB", "Total physical memory."),
    "gpu/temperature": ("Highest GPU temperature", "°C", "Highest reported GPU temperature across adapters."),
    "gpu/utilization": ("Highest GPU utilization", "%", "Highest reported usage across adapters."),
    "gpu/power": ("Highest GPU power", "W", "Highest reported power draw from any one adapter."),
    "gpu/frame-rate": ("Application frame rate", "FPS", "Foreground application FPS from PresentMon or RTSS, or fullscreen FPS from a supported GPU monitor sensor."),
}

_SENSOR_UNITS = {
    "Temperature": "°C",
    "Load": "%",
    "Power": "W",
    "Clock": "MHz",
    "Fan": "RPM",
    "Voltage": "V",
    "Current": "A",
    "Control": "%",
    "Level": "%",
    "Frequency": "Hz",
    "Energy": "mWh",
    "Flow": "L/h",
    "Noise": "dBA",
    "Humidity": "%",
    "Throughput": "B/s",
    "FPS": "FPS",
    "Data": "GB",
    "SmallData": "MB",
}
_GPU_NAME = re.compile(r"(luid_0x[0-9a-f]+_0x[0-9a-f]+_phys_\d+)_eng_(\d+)_engtype_", re.IGNORECASE)


def _command(path, label, unit, description=""):
    return TelemetryCommand(path, label, (TelemetryArgument(label, "number", unit),), description=description)


@dataclass(frozen=True)
class _Reading:
    value: float
    label: str
    unit: str


@dataclass(frozen=True)
class _MonitorSensor:
    identifier: str
    adapter: str
    name: str
    kind: str
    value: float


def _number(raw):
    try:
        value = float(raw)  # @IgnoreException
    except TypeError, ValueError, OverflowError:
        return None
    return value if math.isfinite(value) else None


def _segment(value):
    return re.sub(r"[^a-z0-9_-]+", "-", value.casefold()).strip("-")


def _monitor_readings(sensors, names):
    results = {}
    selected = {}
    for sensor in sensors:
        hardware = sensor.adapter.strip("/").split("/")
        if not hardware or not hardware[0]:
            continue
        label = names.get(sensor.adapter) or " ".join(hardware)
        unit = _SENSOR_UNITS[sensor.kind]
        ident = "/".join(filter(None, (_segment(part) for part in sensor.identifier.split("/"))))
        if not ident:
            continue
        results[f"sensors/{ident}"] = _Reading(sensor.value, f"{label} · {sensor.name}", unit)

        name = sensor.name.casefold()
        if hardware[0] in ("intelcpu", "amdcpu", "cpu"):
            if sensor.kind == "Temperature":
                metric = "cpu/temperature"
                priority = 2 if any(word in name for word in ("package", "tctl", "tdie", "core max")) else 1
            elif sensor.kind == "Power" and any(word in name for word in ("package", "ppt")):
                metric, priority = "cpu/power", 2 if "package" in name else 1
            else:
                continue
        elif hardware[0].startswith("gpu-") and len(hardware) >= 2:
            adapter = f"gpu/monitor/{_segment(hardware[0])}/{_segment(hardware[1])}"
            if sensor.kind == "Temperature" and name in ("gpu", "gpu core", "gpu temperature", "gpu hot spot"):
                metric, priority = f"{adapter}/temperature", 1 if name == "gpu hot spot" else 2
            elif sensor.kind == "Load" and name in ("gpu core", "gpu total", "gpu 3d"):
                metric, priority = f"{adapter}/utilization", 1
            elif sensor.kind == "Power" and (any(word in name for word in ("board", "total", "package", "ppt")) or name == "gpu power"):
                metric = f"{adapter}/power"
                priority = 3 if "board" in name or "total" in name else 2 if "package" in name else 1
            elif sensor.kind == "FPS":
                metric, priority = f"{adapter}/frame-rate", 1
            else:
                continue
        else:
            continue
        score = (priority, sensor.value)
        if metric not in selected or score > selected[metric]:
            selected[metric] = score
            measure = metric.rsplit("/", 1)[-1]
            results[metric] = _Reading(sensor.value, f"{label} · {measure}", unit)
    return results


def _lhm_value(raw):
    # 0.9.6 formats RawValue with the host's decimal separator and a unit.
    # Use RawValue so Celsius and throughput retain their original units.
    if isinstance(raw, str):
        fields = raw.strip().split(maxsplit=1)
        raw = fields[0].replace(",", ".").replace("−", "-") if fields else None
    return None if isinstance(raw, bool) else _number(raw)


def _lhm_readings(tree):
    sensors = []
    names = {}
    pending = [(tree, "")]
    while pending:
        node, adapter = pending.pop()
        if not isinstance(node, dict):
            continue
        name = str(node.get("Text") or "")
        if hardware := node.get("HardwareId"):
            adapter = str(hardware)
            names[adapter] = name
        identifier = node.get("SensorId")
        if isinstance(identifier, str) and identifier and adapter:
            kind = str(node.get("Type") or "")
            if kind == "Factor" and "fps" in name.casefold():
                kind = "FPS"
            value = _lhm_value(node.get("RawValue"))
            if kind in _SENSOR_UNITS and value is not None and (kind != "FPS" or value >= 0):
                sensors.append(_MonitorSensor(identifier, adapter, name, kind, value))
        children = node.get("Children")
        if isinstance(children, list):
            pending.extend((child, adapter) for child in reversed(children))
    return _monitor_readings(sensors, names)


class _LibreHardwareMonitor:
    """Read the current LibreHardwareMonitor desktop app's local JSON feed."""

    def __init__(self, port=_LHM_PORT):
        self._port = port
        self._retry_at = 0.0

    def sample(self):
        if monotonic() < self._retry_at:
            return {}
        try:
            with closing(HTTPConnection("127.0.0.1", self._port, timeout=0.5)) as connection:
                connection.request("GET", "/data.json") # @IgnoreException
                response = connection.getresponse() # @IgnoreException
                if response.status == 200:
                    body = response.read(_LHM_RESPONSE_LIMIT + 1)
                    if len(body) <= _LHM_RESPONSE_LIMIT:
                        return _lhm_readings(json.loads(body))
        except OSError, HTTPException, ValueError, RecursionError:
            pass
        self._retry_at = monotonic() + 10.0
        return {}


class _WindowsSensors:
    """Read Windows' native GPU engine counters."""

    def __init__(self):
        self._com = None
        self._get_object = None
        self._adapter_slots = {}
        if sys.platform == "win32":
            try:
                import pythoncom
                from win32com.client import GetObject

                pythoncom.CoInitialize()
                self._com, self._get_object = pythoncom, GetObject
            except ImportError:
                pass

    def close(self):
        if self._com is not None:
            self._com.CoUninitialize()

    def _gpu_engines(self):
        try:
            wmi = self._get_object(r"winmgmts:\\.\root\cimv2")
            rows = [
                (str(row.Name), row.UtilizationPercentage)
                for row in wmi.ExecQuery("SELECT Name, UtilizationPercentage FROM Win32_PerfFormattedData_GPUPerformanceCounters_GPUEngine")
            ]
        except Exception:  # noqa: BLE001
            return {}
        return _windows_gpu_readings(rows, self._adapter_slots)

    def sample(self):
        if self._get_object is None:
            return {}
        return self._gpu_engines()


def _windows_gpu_readings(rows, slots):
    # Each process can report part of an engine's time. Sum those parts, then
    # use the busiest engine to represent the adapter.
    engines = defaultdict(float)
    for name, raw_value in rows:
        match = _GPU_NAME.search(name.casefold())
        value = _number(raw_value)
        if match and value is not None and value >= 0:
            engines[match.groups()] += value
    busiest = defaultdict(float)
    for (adapter, _), utilization in engines.items():
        busiest[adapter] = max(busiest[adapter], utilization)
    for adapter in sorted(busiest):
        slots.setdefault(adapter, len(slots) + 1)
    return {
        f"gpu/windows/{slot}/utilization": _Reading(
            min(100.0, busiest[adapter]),
            f"Windows GPU adapter {slot} · utilization",
            "%",
        )
        for adapter, slot in slots.items()
    }


class _Utilization(ctypes.Structure):
    _fields_ = [("gpu", ctypes.c_uint), ("memory", ctypes.c_uint)]


class _NvmlSensors:
    def __init__(self):
        self._lib = None
        self._devices = []
        if sys.platform != "win32":
            return
        try:
            lib = ctypes.CDLL("nvml.dll", winmode=0x00000800)  # System32 driver, never the current directory.
            if lib.nvmlInit_v2() != 0:
                return
        except AttributeError, OSError:
            return
        self._lib = lib
        count = ctypes.c_uint()
        if not self._query("nvmlDeviceGetCount_v2", ctypes.byref(count)):
            return
        for index in range(count.value):
            device = ctypes.c_void_p()
            if not self._query("nvmlDeviceGetHandleByIndex_v2", ctypes.c_uint(index), ctypes.byref(device)):
                continue
            name = ctypes.create_string_buffer(128)
            if self._query("nvmlDeviceGetName", device, name, ctypes.c_uint(len(name))):
                label = name.value.decode(errors="replace")
            else:
                label = "NVIDIA GPU"
            uuid = ctypes.create_string_buffer(96)
            key = str(index + 1)
            if self._query("nvmlDeviceGetUUID", device, uuid, ctypes.c_uint(len(uuid))):
                key = _segment(uuid.value.decode(errors="replace")) or key
            self._devices.append((key, device, f"{label} (NVIDIA {index + 1})"))

    def close(self):
        self._query("nvmlShutdown")

    def _query(self, function, *args):
        method = getattr(self._lib, function, None)
        return method is not None and method(*args) == 0

    def sample(self):
        readings = {}
        for key, device, label in self._devices:
            prefix = f"gpu/nvidia/{key}/"
            for metric, unit, scale, function, args in (
                ("temperature", "°C", 1, "nvmlDeviceGetTemperature", (0,)),
                ("power", "W", 1000, "nvmlDeviceGetPowerUsage", ()),
                ("clock", "MHz", 1, "nvmlDeviceGetClockInfo", (0,)),
                ("fan-speed", "%", 1, "nvmlDeviceGetFanSpeed", ()),
            ):
                output = ctypes.c_uint()
                if self._query(function, device, *args, ctypes.byref(output)):
                    readings[prefix + metric] = _Reading(output.value / scale, f"{label} · {metric}", unit)
            usage = _Utilization()
            if self._query("nvmlDeviceGetUtilizationRates", device, ctypes.byref(usage)):
                readings[prefix + "utilization"] = _Reading(usage.gpu, f"{label} · utilization", "%")
        return readings


class HardwareTelemetry:
    """Sample on a worker thread, with the same readings available to every GEX consumer."""

    def __init__(self):
        commands = [_command(path, *definition) for path, definition in _COMMON.items()]
        self._source = TelemetrySource(_MODULE, commands=commands, module_name=_MODULE_NAME, max_age=6.0)
        TelemetryHub.events()
        self._commands = {}
        self._stop = Event()
        self._thread = None

    def start(self):
        if self._thread is not None and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = Thread(target=self._run, name="GEX hardware telemetry", daemon=True)
        self._thread.start()

    def stop(self):
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=1.0)
        self._source.clear()

    def _publish(self, readings):
        hub = TelemetryHub()
        commands = {}
        frame = {}
        gpu = defaultdict(list)
        for path, reading in readings.items():
            frame[path] = (round(reading.value, 2),)
            if path not in _COMMON:
                command = _command(path, reading.label, reading.unit)
                if self._commands.get(path) != command:
                    commands[path] = command
                if path.startswith("gpu/"):
                    gpu[path.rsplit("/", 1)[-1]].append(reading.value)
        for metric in ("temperature", "utilization", "power", "frame-rate"):
            if gpu[metric]:
                frame.setdefault(f"gpu/{metric}", (round(max(gpu[metric]), 2),))
        if commands:
            self._commands.update(commands)
            hub.replace_commands(_MODULE, commands.values())
        self._source.publish_frame(frame)

    @staticmethod
    def _sample_system(readings, cpu_ready):
        usage = psutil.cpu_percent(interval=None)
        if cpu_ready:
            readings["cpu/utilization"] = _Reading(usage, "CPU utilization", "%")
        memory = psutil.virtual_memory()
        readings.update(
            {
                "memory/utilization": _Reading(memory.percent, "System memory utilization", "%"),
                "memory/available": _Reading(memory.available / _GIB, "Available system memory", "GiB"),
                "memory/total": _Reading(memory.total / _GIB, "Total system memory", "GiB"),
            }
        )
        frequency = psutil.cpu_freq()
        if frequency is not None and frequency.current > 0:
            readings["cpu/clock"] = _Reading(frequency.current, "CPU clock", "MHz")

    def _run(self):
        windows, nvidia = _WindowsSensors(), _NvmlSensors()
        monitor = _LibreHardwareMonitor()
        presentmon = PresentMonSampler()
        cpu_ready = False
        windows_readings = {}
        windows_at = 0.0
        try:
            while not self._stop.is_set():
                started_at = monotonic()
                readings = {}
                try:
                    self._sample_system(readings, cpu_ready)
                except OSError, psutil.Error:
                    syslog.debug("Could not sample CPU or memory metrics", exc_info=True)
                cpu_ready = True
                now = monotonic()
                if now >= windows_at:
                    windows_readings = windows.sample()
                    windows_at = now + _DEFAULT_SAMPLE_INTERVAL
                readings.update(windows_readings)
                readings.update(monitor.sample())
                readings.update(nvidia.sample())
                fps = presentmon.sample(_foreground_pid())
                if fps is None:
                    fps = _rtss_fps()
                if fps is not None:
                    readings["gpu/frame-rate"] = _Reading(fps, "Application frame rate", "FPS")
                if self._stop.is_set():
                    break
                self._publish(readings)
                self._stop.wait(max(0.0, started_at + _sample_interval - monotonic()))
        finally:
            presentmon.close()
            windows.close()
            nvidia.close()


def _rtss_fps() -> float | None:
    mapping = None
    view = None
    try:
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.OpenFileMappingW.restype = wintypes.HANDLE
        kernel32.OpenFileMappingW.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.LPCWSTR]
        kernel32.MapViewOfFile.restype = wintypes.LPVOID
        kernel32.MapViewOfFile.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.DWORD, wintypes.DWORD, ctypes.c_size_t]
        kernel32.UnmapViewOfFile.argtypes = [wintypes.LPCVOID]
        kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
        FILE_MAP_READ = 0x0004
        mapping = kernel32.OpenFileMappingW(FILE_MAP_READ, False, "RTSSSharedMemoryV2")
        if not mapping:
            mapping = kernel32.OpenFileMappingW(FILE_MAP_READ, False, "Global\\RTSSSharedMemoryV2")
        if not mapping:
            return None
        view = kernel32.MapViewOfFile(mapping, FILE_MAP_READ, 0, 0, 20)
        if not view:
            return None
        header = ctypes.string_at(view, 20)
        signature, _, entry_size, arr_offset, arr_size = struct.unpack_from("<IIIII", header, 0)
        if signature not in (0x52545353, 0x53535452) or entry_size < 284 or arr_size > 256:
            return None
        length = arr_offset + arr_size * entry_size
        if arr_offset < 20 or not 20 <= length <= 16 * 1024 * 1024:
            return None
        kernel32.UnmapViewOfFile(view)
        view = kernel32.MapViewOfFile(mapping, FILE_MAP_READ, 0, 0, length)
        if not view:
            return None
        fg_pid = _foreground_pid()
        best = None
        fg = None
        for index in range(int(arr_size)):
            offset = int(arr_offset) + index * int(entry_size)
            entry = ctypes.string_at(view + offset, min(int(entry_size), 320))
            pid = struct.unpack_from("<I", entry, 0)[0]
            if not pid:
                continue
            fps = None
            if len(entry) >= 284:
                time0, time1, frames, frame_time = struct.unpack_from("<IIII", entry, 268)
                if frame_time and 0 < frame_time < 1_000_000_000:
                    candidate = 1_000_000.0 / float(frame_time)
                    if 1.0 <= candidate <= 1000.0:
                        fps = candidate
                if fps is None:
                    span = int(time1) - int(time0)
                    if span > 0 and frames:
                        candidate = float(frames) * 1000.0 / float(span)
                        if 1.0 <= candidate <= 1000.0:
                            fps = candidate
            if fps is None:
                continue
            if fg_pid and pid == fg_pid:
                fg = fps
            if best is None or fps > best:
                best = fps
        if fg is not None:
            return fg
        return best
    except Exception:  # noqa: BLE001
        return None
    finally:
        try:
            if view:
                kernel32.UnmapViewOfFile(view)
        except Exception:  # noqa: BLE001, S110
            pass
        try:
            if mapping:
                kernel32.CloseHandle(mapping)
        except Exception:  # noqa: BLE001, S110
            pass


def _foreground_pid() -> int:
    try:
        user32 = ctypes.WinDLL("user32", use_last_error=True)
        user32.GetForegroundWindow.restype = wintypes.HWND
        user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
        hwnd = user32.GetForegroundWindow()
        if not hwnd:
            return 0
        pid = wintypes.DWORD(0)
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        return int(pid.value)
    except Exception:  # noqa: BLE001
        return 0
