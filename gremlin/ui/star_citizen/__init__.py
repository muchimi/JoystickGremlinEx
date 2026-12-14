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


"""Compatibility helpers for saved Star Citizen device and action mappings."""

import gremlin.shared_state
from dinput import DeviceSummary
from gremlin import delivered_plugins, user_plugin
from gremlin.types import DeviceCategory, DeviceType


def telemetry_backend():
    """Resolve the service from the installed delivered plugin."""
    path = user_plugin.resolve_plugin_path(delivered_plugins.STAR_CITIZEN)
    plugin_class = user_plugin.get_plugin_class(path)
    return plugin_class.telemetry_backend if plugin_class is not None else None


def get_device():
    backend = telemetry_backend()
    return backend.get_client() if backend is not None else None


def available_buttons():
    backend = telemetry_backend()
    return backend.available_buttons() if backend is not None else {}


def built_in_buttons():
    backend = telemetry_backend()
    return backend.BUTTONS if backend is not None else {}


DEVICE_NAME = "Star Citizen"


def make_summary():
    """Describe the special device for registration and input filtering."""

    device = DeviceSummary()
    device.name = DEVICE_NAME
    device.device_guid = gremlin.shared_state.star_citizen_tab_guid
    device.device_type = DeviceType.StarCitizen
    device.device_category = DeviceCategory.Special
    device.axis_count = 0
    update_button_summary(device, available_buttons())
    if (backend := telemetry_backend()) is not None:
        device.setButtonCallback(backend.is_button_pressed)
    device.setConnected(True)  # The mapping tab is usable when the game is closed.
    return device


def update_button_summary(device, buttons):
    device.button_count = len(buttons)
    device.data["button_names"] = {index: item.label for index, item in buttons.items()}


def create_tab(device, profile, mode):
    from .tab import StarCitizenDeviceTabWidget

    return StarCitizenDeviceTabWidget(device, profile, mode)
