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


"""Control labels for the gex-rail bridge profile, in GEX's one-based order."""

PROFILE_ID = "gex-rail"
VENDOR_ID = 0x05F3
PRODUCT_ID = 0x00D2

AXIS_SELECTORS = ("X", "Y", "Z", "Rx", "Ry", "Rz", "Slider")
AXIS_LABELS = (
    "Reverser", "Throttle / Dynamic Brake", "Automatic Brake", "Independent Brake",
    "Bail-Off", "Wipers", "Headlights",
)

# The two programmable rows use the example simulator legend. The remaining
# controls are the physical rocker directions and fixed cab controls.
BUTTON_LABELS = (
    "Pause Menu", "Save", "Control Gauges", "Track Monitor", "Station / Siding Names",
    "Car Numbers", "Switching Window", "Train Car Operations", "Next Station",
    "Operations Notebook", "Hide Driving Aids", "Compass", "Switch Ahead", "Switch Behind",
    "Enable / Disable Cab", "Toggle Cab Panel", "Cab View", "Front Exterior View",
    "Rear Exterior View", "Previous Car", "Next Car", "Trackside View", "Passenger View",
    "Coupler View", "Free Camera", "Request Signal Pass", "Load / Unload", "Confirm",
    "Zoom In", "Zoom Out", "Pan Up", "Pan Right", "Pan Down", "Pan Left", "Gear Up",
    "Gear Down", "Emergency Brake Push", "Emergency Brake Pull", "Alerter", "Sander",
    "Pantograph", "Bell", "Horn Forward", "Horn Back",
)
