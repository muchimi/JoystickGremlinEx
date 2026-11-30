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

"""Store named snapshots in the simulator's native flight format."""

import json
import logging
import re
from codecs import BOM_UTF8, BOM_UTF16_BE, BOM_UTF16_LE
from configparser import ConfigParser
from configparser import Error as ConfigError
from dataclasses import dataclass
from datetime import datetime
from math import isfinite
from pathlib import Path
from threading import Event, Lock
from time import monotonic, sleep
from uuid import UUID, uuid4

import gremlin.util


@dataclass(frozen=True, slots=True)
class SavedSituation:
    id: str
    name: str
    aircraft: str
    path: Path
    latitude: str = ""
    longitude: str = ""
    altitude_ft: float | None = None

    @property
    def label(self):
        return f"{self.name} · {self.aircraft}"


syslog = logging.getLogger("system")

_capture_lock = Lock()
_recall_lock = Lock()
_SAVE_TIMEOUT = 30.0


def situations_directory():
    return Path(gremlin.util.userprofile_path()) / "simconnect" / "situations"


def _directories():
    return situations_directory(), Path(gremlin.util.userprofile_path()) / "simconnect-situations"


def _read_situation(flight):
    if not flight.is_file():
        return None

    captured = _is_situation_id(flight.stem)
    situation_id = flight.stem if captured else f"file:{flight.name}"
    name = aircraft = ""
    metadata = flight.with_suffix(".json")
    if metadata.is_file():
        try:
            data = json.loads(metadata.read_text(encoding="utf-8"))
            name = data.get("name", "")
            aircraft = data.get("aircraft", "")
        except (OSError, ValueError, AttributeError):
            pass
    has_metadata = captured and isinstance(name, str) and name.strip() and isinstance(aircraft, str) and aircraft.strip()
    try:
        data = _read_flight(flight)
    except (OSError, ConfigError):
        return SavedSituation(situation_id, name, aircraft, flight) if has_metadata else None

    saved_aircraft = data.get("Sim.0", "Sim", fallback="").strip()
    if not has_metadata and (not saved_aircraft or (captured and not _has_saved_position(data))):
        return None
    if not isinstance(name, str) or not name.strip():
        if captured:
            try:
                timestamp = datetime.fromtimestamp(flight.stat().st_mtime).strftime("%Y-%m-%d %H:%M")
            except OSError:
                return None
            name = f"Recovered flight {timestamp}"
        else:
            name = data.get("Main", "Title", fallback="").strip() or flight.stem

    latitude = " ".join(data.get("SimVars.0", "Latitude", fallback="").split())
    longitude = " ".join(data.get("SimVars.0", "Longitude", fallback="").split())
    altitude = data.get("SimVars.0", "Altitude", fallback="").strip()
    altitude_ft = None
    if re.fullmatch(r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?", altitude):
        value = float(altitude)
        if isfinite(value):
            altitude_ft = value
    return SavedSituation(situation_id, name, saved_aircraft or aircraft, flight, latitude, longitude, altitude_ft)


def list_situations():
    situations = {}
    for directory in _directories():
        for path in directory.glob("*.flt", case_sensitive=False):
            if situation := _read_situation(path):
                situations.setdefault(situation.id.casefold(), situation)
    return sorted(situations.values(), key=lambda situation: (situation.name.casefold(), situation.id))


def _read_flight(path):
    raw = path.read_bytes()
    if raw.startswith((BOM_UTF16_LE, BOM_UTF16_BE)):
        content = raw.decode("utf-16", errors="replace")
    else:
        # MSFS also writes Windows-1252 files, including the degree symbol in coordinates.
        content = raw.decode("utf-8-sig", errors="surrogateescape")
        if any("\udc80" <= char <= "\udcff" for char in content):
            content = raw.removeprefix(BOM_UTF8).decode("cp1252", errors="replace")
    flight = ConfigParser(strict=False, interpolation=None)
    flight.read_string(content)
    return flight


def _has_saved_position(flight):
    return all(flight.get("SimVars.0", key, fallback="").strip() for key in ("Latitude", "Longitude", "Heading"))


def _saved_aircraft(path):
    flight = _read_flight(path)
    if _has_saved_position(flight):
        return flight.get("Sim.0", "Sim", fallback="").strip()
    return ""


def _write_metadata(flight, name, aircraft=""):
    metadata = flight.with_suffix(".json")
    temporary = metadata.with_suffix(".tmp")
    temporary.write_text(json.dumps({"name": name, "aircraft": aircraft}), encoding="utf-8")
    temporary.replace(metadata)


def _wait_for_flight(flight, saved, timeout):
    deadline = monotonic() + timeout
    previous = None
    confirmed = False
    file_seen = False
    while True:
        remaining = deadline - monotonic()
        # A debugger pause can outlast the deadline while MSFS finishes writing.
        # Always check the file once more before reporting a timeout.
        if flight.is_file():
            file_seen = True
            try:
                stat = flight.stat()
                signature = (stat.st_size, stat.st_mtime_ns)
                if (confirmed or signature == previous or remaining <= 0) and (aircraft := _saved_aircraft(flight)):
                    return aircraft, None
                previous = signature
            except (OSError, ConfigError):
                previous = None
        if remaining <= 0:
            if file_seen:
                return None, "MSFS wrote a flight file, but it did not contain a saved aircraft and position."
            return None, "MSFS hasn't written the flight file yet. If it finishes later, the situation will appear when you reopen this dialog."
        if confirmed:
            # The notification can arrive just before the file becomes readable.
            sleep(min(0.1, remaining))
        else:
            confirmed = saved.wait(min(0.1, remaining))


def capture_situation(manager, name):
    """Return the captured situation or a message suitable for the dialog."""
    name = name.strip()
    if not 1 <= len(name) <= 96 or not name.isprintable():
        return None, "Enter a situation name of up to 96 characters."
    if not manager.connected:
        return None, "Connect to MSFS and start a flight before capturing a situation."

    with _capture_lock:
        if any(situation.name.casefold() == name.casefold() for situation in list_situations()):
            return None, "A saved situation already uses this name."
        folder = situations_directory()
        folder.mkdir(parents=True, exist_ok=True)
        flight = folder / f"{uuid4().hex}.FLT"
        # Keep the requested name if the simulator writes the file after we stop waiting.
        _write_metadata(flight, name)
        saved = Event()

        def on_saved(filename):
            if Path(filename).stem.casefold() == flight.stem:
                saved.set()

        signal = manager.simconnect.handler.simconnect_flight_saved
        signal.connect(on_saved)
        try:
            if not manager.save_flight(str(flight), name):
                flight.with_suffix(".json").unlink(missing_ok=True)
                return None, "MSFS rejected the flight save request. Try again from an active flight."
            aircraft, error = _wait_for_flight(flight, saved, _SAVE_TIMEOUT)
        finally:
            signal.disconnect(on_saved)

        if aircraft is None:
            return None, error
        _write_metadata(flight, name, aircraft)
        situation = _read_situation(flight)
        if situation is None:
            return None, "The saved flight file could not be found."
        return situation, None


def _is_situation_id(situation_id):
    if not isinstance(situation_id, str):
        return False
    try:
        return UUID(situation_id).hex == situation_id
    except ValueError:
        return False


def get_situation(situation_id):
    if _is_situation_id(situation_id):
        filename = f"{situation_id}.FLT"
    elif isinstance(situation_id, str) and situation_id.startswith("file:"):
        filename = situation_id.removeprefix("file:")
        if any(char in filename for char in "/\\:\x00") or Path(filename).suffix.casefold() != ".flt":
            return None
    else:
        return None
    for directory in _directories():
        if situation := _read_situation(directory / filename):
            return situation
    return None


def recall_situation(manager, situation_id, *, still_requested=None):
    """Connect if needed, then submit the saved flight to MSFS."""
    situation = get_situation(situation_id)
    if situation is None:
        raise RuntimeError("The saved situation or its flight file is missing.")
    if not manager.connected:
        if not manager.simconnect_enabled:
            raise RuntimeError("Enable SimConnect before recalling a situation.")
        manager.activate(force_retry=True, stop_profile_on_failure=False, wait_for_existing=True)
        if not manager.connected:
            raise RuntimeError("Could not connect to MSFS to recall the situation.")

    if still_requested is not None and not still_requested():
        return None
    if not manager.load_flight(str(situation.path)):
        raise RuntimeError(f"MSFS rejected the request to load {situation.name}.")
    return situation


def queue_situation_recall(manager, situation_id, *, complete=None, still_requested=None):
    """Recall on a worker so the UI and mapped input can continue during a connection attempt."""
    from gremlin.worker import WorkManager

    if not _recall_lock.acquire(blocking=False):
        return False

    def recall(_):
        try:
            situation = recall_situation(manager, situation_id, still_requested=still_requested)
            if situation is not None:
                syslog.info("SIMCONNECT: requested situation %s", situation.label)
                return f"Asked MSFS to load {situation.label}."
            return "Situation recall canceled."
        except (OSError, RuntimeError, ValueError) as error:
            syslog.warning("SIMCONNECT: %s", error)
            return str(error)
        finally:
            _recall_lock.release()

    def finished(message, _args):
        gremlin.util.InvokeUiMethod(complete, message)

    try:
        WorkManager().submit(recall, finished if complete is not None else None)
    except Exception:
        _recall_lock.release()
        raise
    return True
