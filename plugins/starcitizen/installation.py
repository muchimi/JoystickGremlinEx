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


"""Select a Star Citizen build folder for a game data refresh."""

import os
from dataclasses import dataclass
from pathlib import Path

import psutil
import win32api
from PySide6 import QtWidgets
from pywintypes import error as WindowsError


@dataclass(frozen=True)
class GameBuild:
    executable: Path
    channel: str
    version: str
    size: int
    modified_ns: int

    @property
    def revision(self):
        return ".".join(self.version.split(".")[:2]) if self.version else "unknown"

    @property
    def label(self):
        channel = "Tech Preview" if self.channel == "TECH_PREVIEW" else self.channel
        return f"{channel} {self.version}".strip()

    @property
    def fingerprint(self):
        return [self.version, self.size, self.modified_ns]


def read_build(path):
    executable = Path(path).resolve()
    details = executable.stat()
    channel = executable.parent.parent.name.upper().replace("-", "_").replace(" ", "_")
    if channel == "TECHPREVIEW":
        channel = "TECH_PREVIEW"
    try:
        info = win32api.GetFileVersionInfo(str(executable), "\\")
        high, low = info["FileVersionMS"], info["FileVersionLS"]
        version = ".".join(str(part) for part in (high >> 16, high & 0xffff, low >> 16, low & 0xffff))
    except (WindowsError, KeyError):
        version = ""
    return GameBuild(executable, channel, version, details.st_size, details.st_mtime_ns)


def running_build(address):
    """Identify the Star Citizen process listening on the selected loopback endpoint."""
    host, _, port = address.rpartition(":")
    hosts = {host.strip("[]")}
    if host == "localhost":
        hosts = {"127.0.0.1", "::1"}
    if "127.0.0.1" in hosts:
        hosts.add("0.0.0.0")
    if "::1" in hosts:
        hosts.add("::")
    try:
        owners = {
            connection.pid for connection in psutil.net_connections(kind="tcp")
            if connection.pid and connection.status == psutil.CONN_LISTEN
            and connection.laddr.port == int(port) and connection.laddr.ip in hosts
        }
        if len(owners) != 1:
            return None
        executable = Path(psutil.Process(owners.pop()).exe())
        if executable.name.casefold() == "starcitizen.exe":
            return read_build(executable)
    except (OSError, psutil.Error):
        return None
    return None


def choose_build_file(parent, relative_path, previous_file=None):
    """Resolve a file inside a selected build, asking which build when needed."""
    relative_path = Path(relative_path)
    previous_build = Path(previous_file).absolute().parents[len(relative_path.parts) - 1] if previous_file else None
    cache = Path(r"C:\RSI cache\StarCitizen")
    program_files = Path(os.environ.get("ProgramFiles", r"C:\Program Files"))
    standard = program_files / "Roberts Space Industries" / "StarCitizen"
    initial = next((folder for folder in (previous_build, cache, standard) if folder is not None and folder.is_dir()), None)
    selected = QtWidgets.QFileDialog.getExistingDirectory(
        parent, "Select Star Citizen Installation Folder", str(initial) if initial else "",
    )
    if not selected:
        return None

    folder = Path(selected)
    if (folder / relative_path).is_file():
        return folder / relative_path

    library = folder / "StarCitizen"
    if (library / relative_path).is_file():
        return library / relative_path
    root = library if library.is_dir() else folder
    try:
        builds = {
            str(build.relative_to(folder)): build
            for build in sorted(root.iterdir())
            if build.is_dir() and (build / relative_path).is_file()
        }
    except OSError:
        builds = {}
    if len(builds) == 1:
        return next(iter(builds.values())) / relative_path
    if builds:
        default = next((index for index, build in enumerate(builds.values()) if build == previous_build), 0)
        selection, accepted = QtWidgets.QInputDialog.getItem(
            parent, "Select Star Citizen Build", "Game build", list(builds), default, False,
        )
        return builds[selection] / relative_path if accepted else None

    QtWidgets.QMessageBox.warning(
        parent, "Star Citizen Build Not Found",
        f"Select a game build folder such as LIVE or PTU that contains {relative_path}.",
    )
    return None
