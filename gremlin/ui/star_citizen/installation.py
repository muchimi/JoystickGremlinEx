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
from pathlib import Path

from PySide6 import QtWidgets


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
