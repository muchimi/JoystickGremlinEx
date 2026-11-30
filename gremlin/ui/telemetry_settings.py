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

"""Edit the active profile's game telemetry selection and which data points are enabled."""

from PySide6 import QtWidgets

import gremlin.shared_state
from gremlin.telemetry import TelemetryHub
from gremlin.ui.obs_overlay import mapped_telemetry_addresses
from gremlin.ui.ui_common import Buttons, QDataCheckbox, QInfoBox, QRememberDialog, QScrollableWidget, getHContainer


class TelemetrySettingsDialog(QRememberDialog):
    def __init__(self, profile, parent=None):
        super().__init__("TelemetrySettings", width=600, height=420, parent=parent)
        self.setWindowTitle("Profile Telemetry Settings")
        self._profile = profile
        self._checkboxes = {}
        self._disabled = profile.settings.disabled_telemetry
        self._osc_addresses = profile.mapped_osc_telemetry_addresses()
        self._overlay_addresses = mapped_telemetry_addresses(profile)
        hub = TelemetryHub()

        layout = QtWidgets.QVBoxLayout(self)
        layout.addWidget(QInfoBox("Choose the data points GEX should process for this profile. Save the profile to keep these settings."))
        layout.addWidget(QInfoBox("Data points used by an OSC mapping or an overlay counter stay enabled."))
        tabs = QtWidgets.QTabWidget(self)
        for module, name in hub.modules().items():
            tabs.addTab(self._module_page(hub.commands(module)), name)
        if tabs.count():
            layout.addWidget(tabs, 1)
        else:
            layout.addWidget(QInfoBox("No game telemetry modules are registered."))

        ok = Buttons.getOkWidget(label="OK", callback=self._apply)
        cancel = Buttons.getCancelWidget(callback=self.reject)
        layout.addWidget(getHContainer(["||", ok, cancel], widget_only=True))

    def _module_page(self, commands):
        page = QtWidgets.QWidget()
        layout = QtWidgets.QVBoxLayout(page)
        items = QtWidgets.QWidget()
        rows = QtWidgets.QVBoxLayout(items)
        checkboxes = []
        for address, definition in commands.items():
            used_by = []
            if address in self._osc_addresses:
                used_by.append("OSC mapping")
            if address in self._overlay_addresses:
                used_by.append("overlay counter")
            label = f"{definition.label} ({address})"
            if used_by:
                label += f" · Used by {' and '.join(used_by)}"
            checkbox = QDataCheckbox(
                label, checked=bool(used_by) or address not in self._disabled, parent=items,
            )
            checkbox.setEnabled(not used_by)
            self._checkboxes[address] = checkbox
            if not used_by:
                checkboxes.append(checkbox)
            rows.addWidget(checkbox)
        rows.addStretch()

        def set_all(enabled):
            for checkbox in checkboxes:
                checkbox.setChecked(enabled)

        enable = Buttons.getAddWidget(label="Enable all", callback=lambda: set_all(True))
        disable = Buttons.getRemoveWidget(label="Disable all", callback=lambda: set_all(False))
        enable.setEnabled(bool(checkboxes))
        disable.setEnabled(bool(checkboxes))
        layout.addWidget(getHContainer([enable, disable, "||"], widget_only=True))
        layout.addWidget(QScrollableWidget(items), 1)
        return page

    def _apply(self):
        disabled = self._profile.settings.disabled_telemetry.difference(self._checkboxes)
        disabled |= {address for address, checkbox in self._checkboxes.items() if not checkbox.isChecked()}
        if self._profile is gremlin.shared_state.current_profile:
            overlay_addresses = mapped_telemetry_addresses(self._profile)
            self._profile.settings.disabled_telemetry = disabled
            TelemetryHub.apply_profile(self._profile, overlay_addresses=overlay_addresses)
        self.accept()


def show_telemetry_settings(parent):
    profile = gremlin.shared_state.current_profile
    if profile is not None:
        TelemetrySettingsDialog(profile, parent=parent).exec()
