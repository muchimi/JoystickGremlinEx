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


"""Portable reference helper for the Python plugins shipped with GEX."""

import hashlib
import sys
from pathlib import Path

STAR_CITIZEN = "plugins/starcitizen/StarCitizen.py"
SCREENSHOT = "plugins/screenshot/ScreenSnapShot.py"
MANIFEST = "plugins/delivered.txt"

# Known stock copies from GEX releases that installed Screenshot in the user folder.
_SCREENSHOT_HASHES = frozenset({
    "79ee570bbad7ca56e07f434e7088ca568ff3a8ae8e2e20c83dcfc2531e13adf8",
    "6dbf4e79b4b2da21465690034f867a9f8340486ee1ca3a65ad77463c2a9192ed",
    "538f4178fc7dc111ba80d0e4267f1bb9d606aa6307ee948464e77af2e1aeee3f",
    "672ced69511888501a44f37aa2502157da29df08d9eb77f9f4137b1e80bf6dbf",
})


def application_root():
    if getattr(sys, "frozen", False) or "__compiled__" in globals():
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


def references():
    """List the plugin entry points shipped with this installation."""
    try:
        entries = (application_root() / MANIFEST).read_text(encoding="utf-8").splitlines()
    except OSError:
        return ()
    return tuple(
        entry for entry in entries
        if entry.startswith("plugins/") and entry.endswith(".py")
        and len(entry.split("/")) == 3 and not {"", ".", ".."}.intersection(entry.split("/"))
        and "\\" not in entry and ":" not in entry
    )


def reference_for(filename):
    """Identify a delivered plugin reference, including paths from earlier installs."""
    path = Path(filename)
    parts = tuple(part.casefold() for part in path.parts)
    for reference in references():
        expected = tuple(reference.casefold().split("/"))
        if parts[-3:] == expected:
            return reference
    if parts[-3:] == ("plugins", "screenshotplugin", "screensnapshot.py"):
        return SCREENSHOT
    if parts[-2:] in {
        ("plugins", "screensnapshot.py"),
        ("screen snapshot", "screensnapshot.py"),
        ("screenshotplugin", "screensnapshot.py"),
        ("user_plugins", "screensnapshot.py"),
    }:
        if not path.is_file():
            return SCREENSHOT
        try:
            digest = hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()
        except OSError:
            return None
        if digest in _SCREENSHOT_HASHES:
            return SCREENSHOT
    return None


def portable_path(filename):
    """Write shipped plugin references relative to the application root."""
    if filename and (reference := reference_for(filename)):
        return reference
    return filename
