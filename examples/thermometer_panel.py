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


"""Backing module for Thermometer API Demo.gexoverlay.

Assign this file to the Thermometer Web page and activate the profile.
The fader supplies a simulated temperature. No sensor or virtual device is needed.
"""

from gremlin.overlay_api import on_start, on_widget_change, on_widget_click


celsius = 25.0
fahrenheit = False
numeric_view = False


def to_display(value_c):
    return value_c * 9 / 5 + 32 if fahrenheit else value_c


def refresh(ctx):
    unit = "°F" if fahrenheit else "°C"
    reading = to_display(celsius)
    low, high = to_display(0), to_display(100)

    # These values feed the readouts and the controls' Custom module bindings.
    ctx.publish("temperature", reading)
    ctx.publish("temperature_text", f"{reading:.1f} {unit}")
    ctx.publish("fader_position", celsius / 50 - 1)
    ctx.publish("use_celsius", not fahrenheit)
    ctx.publish("use_fahrenheit", fahrenheit)
    ctx.publish("show_gauge", not numeric_view)
    ctx.publish("show_numeric", numeric_view)

    # The gauge and number share a space. The rocker chooses which is visible.
    page = ctx.page
    dial = page.widget("Temperature Gauge")
    dial.set_range(low, high)
    dial.update(visible=not numeric_view, style={"gauge": {"units": unit}})
    page.widget("Numeric Temperature").update(visible=numeric_view)
    page.widget("Fader Low").update(label=f"{low:g} {unit}")
    page.widget("Fader High").update(label=f"{high:g} {unit}")


@on_start
def start(ctx):
    ctx.page.widget("Setup hint").update(label="Both readouts use the same temperature stored in Celsius.")
    refresh(ctx)


@on_widget_change("Temperature Fader")
def set_temperature(ctx, position):
    # GEX reports a fader position of -1 to +1. Store temperature in Celsius.
    global celsius
    celsius = (position + 1) * 50
    refresh(ctx)


@on_widget_change("Unit Rocker")
def select_unit(ctx, position):
    # Position 1 ('off') is Celsius. Position 2 ('on') is Fahrenheit.
    global fahrenheit
    fahrenheit = position == "on"
    refresh(ctx)


@on_widget_change("Display Rocker")
def select_display(ctx, position):
    # Position 1 ('off') shows the gauge. Position 2 ('on') shows the number.
    global numeric_view
    numeric_view = position == "on"
    refresh(ctx)


@on_widget_click("Reset")
def reset(ctx):
    global celsius, fahrenheit, numeric_view
    celsius, fahrenheit, numeric_view = 25.0, False, False
    refresh(ctx)
