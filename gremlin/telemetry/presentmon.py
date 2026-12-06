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

"""Read recent application frame times from an optional PresentMon console."""

import csv
import logging
import math
import os
import subprocess
import sys
from collections import deque
from pathlib import Path
from threading import Lock, Thread
from time import monotonic
from uuid import uuid4

syslog = logging.getLogger("system")
_EXECUTABLES = ("PresentMon.exe", "PresentMon-x64.exe")
_RETRY_SECONDS = 15.0
_WINDOW_SECONDS = 1.0


def _find_executable():
    override = os.environ.get("GEX_PRESENTMON_PATH")
    if override:
        path = Path(os.path.expandvars(override)).expanduser()
        return path.resolve() if path.is_file() else None

    folders = [Path(folder.strip('"')) for folder in os.get_exec_path()]
    program_files = os.environ.get("ProgramFiles")
    if program_files:
        folders.append(Path(program_files) / "AMD" / "CNext" / "CNext")
    for folder in folders:
        if folder.is_absolute():
            for name in _EXECUTABLES:
                path = folder / name
                if path.is_file():
                    return path
    return None


class PresentMonSampler:
    """Run a private trace and calculate FPS from a recent application swap chain."""

    def __init__(self):
        self._process = None
        self._reader = None
        self._executable = None
        self._session = f"GEX-PresentMon-{uuid4().hex}"
        self._retry_at = 0.0
        self._host_pid = os.getpid()
        self._last_foreground_pid = None
        self._frames = {}
        self._lock = Lock()

    def sample(self, foreground_pid):
        if sys.platform != "win32":
            return None
        now = monotonic()
        if self._process is not None and (exit_code := self._process.poll()) is not None:
            syslog.debug("PresentMon capture exited with status %s", exit_code)
            self.close()
            self._retry_at = now + _RETRY_SECONDS
        if self._process is None and now >= self._retry_at:
            self._start(now)

        foreground = ()
        last_foreground = ()
        busiest = ()
        with self._lock:
            for key, frames in list(self._frames.items()):
                while frames and frames[0][0] <= now - _WINDOW_SECONDS:
                    frames.popleft()
                if not frames:
                    del self._frames[key]
                    continue
                pid, _ = key
                if len(frames) < 2:
                    continue
                if pid == foreground_pid and len(frames) > len(foreground):
                    foreground = frames
                if pid == self._last_foreground_pid and len(frames) > len(last_foreground):
                    last_foreground = frames
                if len(frames) > len(busiest):
                    busiest = frames
            if foreground:
                self._last_foreground_pid = foreground_pid
            main = foreground or last_foreground or busiest
            if main:
                return 1000.0 * len(main) / sum(interval for _, interval in main)
        return None

    def _start(self, now):
        self._retry_at = now + _RETRY_SECONDS
        try:
            executable = _find_executable()
            if executable is None:
                return
            process = subprocess.Popen(
                [str(executable), "-session_name", self._session, "-output_stdout", "-no_console_stats"],
                stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                text=True, encoding="utf-8-sig", errors="replace", creationflags=subprocess.CREATE_NO_WINDOW,
            )
        except OSError:
            syslog.debug("Could not start PresentMon for hardware telemetry", exc_info=True)
            return
        self._executable = executable
        self._process = process
        self._reader = Thread(target=self._read_csv, args=(process.stdout,), name="GEX PresentMon", daemon=True)
        self._reader.start()

    def _read_csv(self, stream):
        with stream:
            reader = csv.DictReader(stream)
            columns = {name.casefold(): name for name in reader.fieldnames or ()}
            interval_column = columns.get("msbetweenpresents") or columns.get("frametime")
            if not interval_column:
                return
            for row in reader:
                try:
                    pid = int(row["ProcessID"])
                    interval = float(row[interval_column])
                    swap_chain = row["SwapChainAddress"]
                except (KeyError, TypeError, ValueError):
                    continue
                if pid <= 0 or pid == self._host_pid or not swap_chain or not math.isfinite(interval) or not 0 < interval <= 1000:
                    continue
                app = (row.get("Application") or "").casefold().rsplit("\\", 1)[-1]
                if app == "dwm.exe":
                    continue
                now = monotonic()
                with self._lock:
                    key = (pid, swap_chain)
                    if key not in self._frames:
                        self._frames[key] = deque(maxlen=1024)
                    self._frames[key].append((now, interval))

    def close(self):
        process = self._process
        if process is None:
            return
        if process.poll() is None:
            try:
                subprocess.run(
                    [str(self._executable), "-session_name", self._session, "-terminate_existing_session"],
                    stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                    creationflags=subprocess.CREATE_NO_WINDOW, timeout=0.5,
                )
                process.wait(timeout=0.2)
            except (OSError, subprocess.TimeoutExpired):
                try:
                    process.terminate()
                    process.wait(timeout=0.2)
                except (OSError, subprocess.TimeoutExpired):
                    syslog.debug("PresentMon did not exit after termination")
        self._reader.join(timeout=0.2)
        self._process = None
        self._reader = None
        with self._lock:
            self._frames.clear()
            self._last_foreground_pid = None
