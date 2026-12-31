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
#
# THIRD PARTY LICENSE NOTICE
# This module uses third-party software features data subject to the publisher's own licensing terms.
# Please refer to the respective licensing documentation for details on their licenses.
# https://github.com/cig-oss/starcitizen-sdk/blob/main/LICENSE


"""File-backed Star Citizen telemetry changes and connection diagnostics."""

import logging
from collections import deque
from datetime import datetime
from pathlib import Path
from tempfile import TemporaryFile
from threading import Event, Lock, Thread

from gremlin.telemetry import TelemetryHub
from gremlin.util import userprofile_path

MAX_BYTES = 10_000_000
_started = set()


def _tail(data, limit):
    """Keep whole UTF-8 records, including the last one when it fits."""
    if len(data) <= limit:
        return data
    return data[data.index(b"\n", len(data) - limit - 1) + 1:]


def _trim_existing(path):
    # Also bound logs written by earlier releases before making them backups.
    if path.exists() and path.stat().st_size > MAX_BYTES:
        with path.open("r+b") as stream:
            stream.seek(-MAX_BYTES - 1, 2)
            data = stream.read()
            stream.seek(0)
            stream.write(data.partition(b"\n")[2])
            stream.truncate()



def session_file(path):
    """Rotate once per application run, including across profile reloads."""
    if path not in _started:
        for suffix in ("", ".1", ".2"):
            _trim_existing(path.with_name(path.name + suffix))
        if path.exists():
            previous = path.with_name(path.name + ".1")
            if previous.exists():
                previous.replace(path.with_name(path.name + ".2"))
            path.replace(previous)
        _started.add(path)
    return path.open("a+b")


class TelemetryLog:
    """The publisher only enqueues changes. One worker formats and writes batches."""

    def __init__(self, persistent=False):
        self.path = Path(userprofile_path()) / "star_citizen_telemetry.log" if persistent else None
        self.file = session_file(self.path) if persistent else TemporaryFile("w+b")
        self._lock = Lock()
        self._pending = deque(maxlen=8192)
        self._stop = Event()
        self._wake = Event()
        self._writing = Lock()
        # Publish a committed prefix to viewers. Appending never changes that
        # prefix. Compaction swaps the buffer instead of invalidating readers.
        self.snapshot = (bytearray(), 0)
        self._loaded = False
        self._dropped = 0
        self.error = ""
        hub = TelemetryHub()
        self._unsubscribe = hub.register_change_handler("star-citizen", self.receive)
        for address, command in hub.commands("star-citizen").items():
            args = hub.latest(address)
            if args is not None:
                self.receive(command, None, args)
        self._worker = Thread(target=self._run, name="Star Citizen log writer", daemon=True)
        self._worker.start()

    def _run(self):
        while not self._stop.is_set():
            self._wake.wait(0.08)
            self._wake.clear()
            self.flush()
        self.flush()

    def receive(self, command, old, args):
        with self._lock:
            if len(self._pending) == self._pending.maxlen:
                self._dropped += 1
            self._pending.append((datetime.now(), command, args))
            if len(self._pending) == 512:
                self._wake.set()

    def note(self, message):
        self.receive(None, None, message)

    @staticmethod
    def _details(command, args):
        fields = []
        for index, value in enumerate(args or ()):
            if index < len(command.arguments):
                arg = command.arguments[index]
                name = arg.name
            elif command.repeated_argument and command.arguments:
                arg = command.arguments[-1]
                name = f"{arg.name}[{index - len(command.arguments) + 2}]"
            else:
                arg = None
                name = f"arg{index + 1}"
            unit = f" {arg.unit}" if arg and arg.unit else ""
            fields.append(f"{name}={value}{unit}")
        data = ", ".join(fields) if args is not None else "unavailable"
        line = f"{command.label}  {data}  /star-citizen/{command.path}"
        return " ".join(line.splitlines())

    def flush(self):
        """Drain queued readings. Never called by a live viewer or publisher."""
        with self._writing:
            if self.file.closed or self.error:
                return
            try:
                if not self._loaded:
                    self.file.seek(0)
                    data = bytearray(self.file.read())
                    if data:
                        # Discard a partial final record after an interrupted write.
                        if not data.endswith(b"\n"):
                            del data[data.rfind(b"\n") + 1:]
                            self.file.truncate(len(data))
                        self.snapshot = data, len(data)
                    self._loaded = True
                with self._lock:
                    if not self._pending:
                        return
                    batch, self._pending = self._pending, deque(maxlen=self._pending.maxlen)
                    dropped, self._dropped = self._dropped, 0
                output = bytearray()
                if dropped:
                    output.extend(f"[Log backlog] {dropped} readings dropped\n".encode())
                for at, command, args in batch:
                    data = self._details(command, args) if command else " ".join(args.splitlines())
                    line = f"{at.isoformat(timespec='milliseconds')[11:]}  {data}\n".encode("utf-8", errors="replace")
                    if len(line) > MAX_BYTES:
                        line = b"[Oversized telemetry reading omitted]\n"
                    output.extend(line)
                    if len(output) >= 128 * 1024:
                        self._append(output)
                        output.clear()
                if output:
                    self._append(output)
            except OSError as exc:
                self.error = str(exc)
                self._unsubscribe()
                self._stop.set()
                logging.getLogger("system").exception("Cannot write Star Citizen telemetry log")

    def _append(self, output):
        data, size = self.snapshot
        if size + len(output) > MAX_BYTES:
            # Reclaim half at once so a full log doesn't require a rewrite
            # on every subsequent batch. Session backups rotate only at startup.
            output = _tail(output, MAX_BYTES)
            data = _tail(data, min(MAX_BYTES // 2, MAX_BYTES - len(output)))
            self.file.seek(0)
            self.file.truncate()
            self.file.write(data)
        self.file.write(output)
        self.file.flush()
        data.extend(output)
        self.snapshot = data, len(data)

    def close(self):
        if not self.file.closed:
            self._unsubscribe()
            self._stop.set()
            self._wake.set()
            self._worker.join()
            self.file.close()
