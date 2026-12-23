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


"""Profile-local display callbacks for the Bitfocus manager."""

import ast
import hashlib
import math
from dataclasses import dataclass
from pathlib import Path

from gremlin.config import Configuration

_TRUSTED = "bitfocus_approved_modules"


@dataclass(frozen=True)
class KeyDisplay:
    state: str
    value: str | int | float | None


def _names(source, path):
    tree = ast.parse(source, filename=path)
    names = []
    for node in tree.body:
        if not isinstance(node, ast.FunctionDef) or node.name.startswith("_"):
            continue
        args = node.args
        if (len(args.posonlyargs) + len(args.args) == 1 and not args.vararg
                and not args.kwonlyargs and not args.kwarg):
            names.append(node.name)
    if not names:
        raise ValueError("Define a public Python function taking one feedback value.")
    return sorted(set(names))


def approve(path):
    """Called only after a local file selection and explicit confirmation."""
    file = Path(path).resolve(strict=True)
    if file.suffix.lower() != ".py":
        raise ValueError("Choose a Python file.")
    source = file.read_bytes()
    names = _names(source, str(file))
    config = Configuration()
    trusted = dict(config._get_data(_TRUSTED, {}))
    trusted[str(file)] = hashlib.sha256(source).hexdigest()
    config._set_data(_TRUSTED, trusted)
    return str(file), names


def approved_source(path):
    """Read only the exact bytes previously approved on this machine."""
    digest = Configuration()._get_data(_TRUSTED, {}).get(path)
    if not digest:
        raise ValueError("Select the Bitfocus module locally before using it.")
    source = Path(path).read_bytes()
    if hashlib.sha256(source).hexdigest() != digest:
        raise ValueError("Bitfocus module changed. Review and select the file again.")
    return source


def load(path, *, inspect_only=False):
    """Never execute code from profile XML or read an unapproved profile path."""
    if not path:
        return {}
    source = approved_source(path)
    names = _names(source, path)
    if inspect_only:
        return dict.fromkeys(names)
    namespace = {"__name__": "gex_bitfocus_module", "__file__": path}
    exec(compile(source, path, "exec", dont_inherit=True), namespace)
    return {name: namespace[name] for name in names}


def transform(callback, value, decimals):
    """A callback can return a scalar or a (preview state, display value) pair."""
    result = callback(value)
    state = None
    if isinstance(result, tuple):
        state, result = result
        if not isinstance(state, str) or not state.strip():
            raise ValueError("Use a nonempty image state name")
    if result is not None and type(result) not in (bool, str, int, float):
        raise TypeError("Expected a number, text, boolean or None")
    if isinstance(result, float):
        if not math.isfinite(result):
            raise ValueError("Expected a finite reading")
        if decimals >= 0:
            result = round(result, decimals)
    return KeyDisplay(state.strip().casefold(), result) if state else result
