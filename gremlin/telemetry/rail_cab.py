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


"""Read-only telemetry from the virtual cab's HID output reports."""

from math import isfinite

from . import TelemetryArgument, TelemetryCommand, TelemetryHub, TelemetrySource

_GLYPHS = dict(
    zip(
        (0x3F, 0x06, 0x5B, 0x4F, 0x66, 0x6D, 0x7D, 0x07, 0x7F, 0x6F),
        "0123456789",
    )
)
_GLYPHS.update(
    {
        0x00: " ",
        0x40: "-",
        0x77: "A",
        0x7C: "b",
        0x39: "C",
        0x58: "c",
        0x79: "E",
        0x71: "F",
        0x76: "H",
        0x74: "h",
        0x38: "L",
        0x30: "l",
        0x54: "n",
        0x5C: "o",
        0x73: "P",
        0x50: "r",
        0x78: "t",
        0x3E: "U",
        0x1C: "u",
    }
)
_COMMANDS = (
    TelemetryCommand("display", "Cab LED display", (TelemetryArgument("Display", "text"),)),
    TelemetryCommand(
        "display/segments",
        "Cab LED segment masks",
        tuple(TelemetryArgument(position, "number") for position in ("Left", "Middle", "Right")),
    ),
    TelemetryCommand("display/value", "Cab LED display value", (TelemetryArgument("Value", "number or text"),)),
    TelemetryCommand("speaker-enabled", "Cab speaker enabled", (TelemetryArgument("Enabled", "boolean"),)),
)


class RailCabTelemetry(TelemetrySource):
    def __init__(self):
        super().__init__("gex-rail", commands=_COMMANDS, module_name="GEX Rail")
        TelemetryHub.events().commands_changed.emit()

    def update(self, left, middle, right, speaker):
        masks = (left, middle, right)
        frame = {}
        if all(type(mask) is int and 0 <= mask <= 255 for mask in masks):
            text = "".join(_GLYPHS.get(mask & 0x7F, "?") + ("." if mask & 0x80 else "") for mask in masks)
            frame["display"] = (text,)
            frame["display/segments"] = masks
            try:
                number = float(text)  # @IgnoreException
            except ValueError:
                value = text
            else:
                value = number if isfinite(number) else text
            frame["display/value"] = (value,)
        if type(speaker) is int and speaker in (0, 1):
            frame["speaker-enabled"] = (bool(speaker),)
        self.publish_frame(frame)
