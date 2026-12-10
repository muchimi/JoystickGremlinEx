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
from gremlin.telemetry import MsfsTelemetryPoint, TelemetryHub
from gremlin.ui.obs_overlay import mapped_telemetry_addresses
from gremlin.ui.ui_common import (
    Buttons,
    QDataCheckbox,
    QDataComboBox,
    QDataLineEdit,
    QInfoBox,
    QRememberDialog,
    QScrollableWidget,
    clear_layout,
    getHContainer,
)


class MsfsTelemetryPointDialog(QRememberDialog):
    def __init__(self, names, point=None, parent=None):
        super().__init__("MsfsTelemetryPoint", width=480, height=260, parent=parent)
        self.setWindowTitle("Edit MSFS Telemetry Point" if point else "Add MSFS Telemetry Point")
        self._names = names
        self._original = point
        self.point = None

        self._label = QDataLineEdit()
        self._name = QDataLineEdit()
        self._name.setPlaceholderText("engine/rpm")
        self._name.setReadOnly(point is not None)
        self._simvar = QDataLineEdit()
        self._simvar.setPlaceholderText("GENERAL ENG RPM:1")
        self._kind = QDataComboBox()
        self._kind.addItem("Number", "number")
        self._kind.addItem("Boolean", "boolean")
        self._unit = QDataLineEdit()
        self._unit.setPlaceholderText("RPM")
        if point:
            self._label.setText(point.label)
            self._name.setText(point.name)
            self._simvar.setText(point.simvar)
            self._kind.setCurrentIndex(self._kind.findData(point.kind))
            if point.kind == "number":
                self._unit.setText(point.unit)
        self._kind.currentIndexChanged.connect(self._update_unit)
        self._update_unit()

        layout = QtWidgets.QVBoxLayout(self)
        form = QtWidgets.QFormLayout()
        form.addRow("Display name", self._label)
        form.addRow("OSC path", getHContainer([QtWidgets.QLabel("/msfs/custom/"), self._name], widget_only=True))
        form.addRow("SimVar", self._simvar)
        form.addRow("Value type", self._kind)
        form.addRow("SimVar unit", self._unit)
        layout.addLayout(form)
        self._error = QtWidgets.QLabel()
        self._error.setWordWrap(True)
        self._error.hide()
        layout.addWidget(self._error)
        ok = Buttons.getOkWidget(label="OK", callback=self._apply)
        cancel = Buttons.getCancelWidget(callback=self.reject)
        layout.addWidget(getHContainer(["||", ok, cancel], widget_only=True, auto_size=True))

    def _update_unit(self):
        self._unit.setEnabled(self._kind.currentData() == "number")

    def _apply(self):
        kind = self._kind.currentData()
        try:
            point = MsfsTelemetryPoint(
                self._name.text().strip(), self._label.text().strip(), self._simvar.text().strip(),
                "Bool" if kind == "boolean" else self._unit.text().strip(), kind,
            )
            if self._original is None and point.name in self._names:
                raise ValueError("A custom telemetry point already uses this OSC path.")
        except ValueError as error:
            self._error.setText(str(error))
            self._error.show()
            return
        self.point = point
        self.accept()


class TelemetrySettingsDialog(QRememberDialog):
    """ dialog for telemetry settings """
    def __init__(self, profile, parent=None, *, module=None):
        dialog_key = f"TelemetrySettings/{module}" if module else "TelemetrySettings"
        super().__init__(dialog_key, width=600, height=420, parent=parent)
        hub = TelemetryHub()
        modules = hub.modules()
        title = f"{modules.get(module, module)} Telemetry Settings" if module else "Profile Telemetry Settings"
        self.setWindowTitle(title)
        self._profile = profile
        self._checkboxes = {}
        self._disabled = profile.settings.disabled_telemetry
        self._custom = {point.name: point for point in profile.settings.msfs_telemetry_points}
        self._existing_custom = {point.address for point in self._custom.values()}
        self._osc_addresses = profile.mapped_osc_telemetry_addresses()
        self._overlay_addresses = mapped_telemetry_addresses(profile)

        layout = QtWidgets.QVBoxLayout(self)
        layout.addWidget(QInfoBox("Choose the data points GEX should process for this profile. Save the profile to keep these settings."))
        layout.addWidget(QInfoBox("Data points used by an OSC mapping or an overlay widget stay enabled."))
        if module:
            commands = hub.commands(module)
            if commands:
                layout.addWidget(self._module_page(module, commands), 1)
            else:
                layout.addWidget(QInfoBox("No telemetry data points are registered for this module."))
        elif modules:
            tabs = QtWidgets.QTabWidget(self)
            for module_id, name in modules.items():
                tabs.addTab(self._module_page(module_id, hub.commands(module_id)), name)
            layout.addWidget(tabs, 1)
        else:
            layout.addWidget(QInfoBox("No telemetry modules are registered."))

        ok = Buttons.getOkWidget(label="OK", callback=self._apply)
        cancel = Buttons.getCancelWidget(callback=self.reject)
        layout.addWidget(getHContainer(["||", ok, cancel], widget_only=True, auto_size=True))

    def _point_checkbox(self, address, definition, parent, checked):
        used_by = []
        if address in self._osc_addresses:
            used_by.append("OSC mapping")
        if address in self._overlay_addresses:
            used_by.append("overlay widget")
        label = f"{definition.label} ({address})"
        if used_by:
            label += f" · Used by {' and '.join(used_by)}"
        checkbox = QDataCheckbox(label, checked=bool(used_by) or checked, parent=parent)
        checkbox.setEnabled(not used_by)
        self._checkboxes[address] = checkbox
        return checkbox

    def _module_page(self, module, commands):
        page = QtWidgets.QWidget()
        layout = QtWidgets.QVBoxLayout(page)
        items = QtWidgets.QWidget()
        rows = QtWidgets.QVBoxLayout(items)
        checkboxes = {}

        def set_all(enabled):
            for checkbox in checkboxes.values():
                if checkbox.isEnabled():
                    checkbox.setChecked(enabled)

        enable = Buttons.getAddWidget(label="Enable all", callback=lambda: set_all(True))
        disable = Buttons.getRemoveWidget(label="Disable all", callback=lambda: set_all(False))
        toolbar = [enable, disable]
        if module == "hardware":
            layout.addWidget(QInfoBox(
                "In the current LibreHardwareMonitor release, turn on Options → Remote Web Server → Run "
                "and keep the default port 8085. GEX reads the sensor feed over localhost. "
                "Windows and NVIDIA counters provide fallback readings. "
                "Frame rate is available from RTSS or a supported fullscreen FPS sensor."
            ))

        def update_toggle_buttons():
            can_toggle = any(checkbox.isEnabled() for checkbox in checkboxes.values())
            enable.setEnabled(can_toggle)
            disable.setEnabled(can_toggle)

        if module == "msfs":
            custom_rows = QtWidgets.QVBoxLayout()
            rows.addLayout(custom_rows)

            def refresh_custom():
                selection = {
                    address: checkbox.isChecked() for address, checkbox in checkboxes.items()
                    if address.startswith("/msfs/custom/")
                }
                for address in selection:
                    del checkboxes[address]
                    del self._checkboxes[address]
                clear_layout(custom_rows)
                for point in sorted(self._custom.values(), key=lambda item: item.name):
                    checkbox = self._point_checkbox(
                        point.address, point.command, items,
                        selection.get(point.address, point.address not in self._disabled),
                    )
                    checkboxes[point.address] = checkbox
                    edit = Buttons.getEditWidget(
                        tooltip="Edit custom telemetry point",
                        callback=lambda _button, point: edit_point(point), data=point,
                    )
                    remove = Buttons.getRemoveWidget(
                        label="", tooltip="Remove custom telemetry point",
                        callback=lambda _button, point: remove_point(point), data=point,
                    )
                    if not checkbox.isEnabled():
                        remove.setEnabled(False)
                        remove.setToolTip("Remove the OSC mapping or overlay binding before deleting this point.")
                    custom_rows.addWidget(getHContainer([checkbox, "||", edit, remove], widget_only=True))
                update_toggle_buttons()

            def edit_point(point=None):
                editor = MsfsTelemetryPointDialog(self._custom.keys(), point, self)
                if editor.exec() == QtWidgets.QDialog.DialogCode.Accepted:
                    point = editor.point
                    self._custom[point.name] = point
                    refresh_custom()

            def remove_point(point):
                del self._custom[point.name]
                refresh_custom()

            new = Buttons.getAddWidget(label="Add custom point…", callback=lambda: edit_point())
            toolbar.append(new)
            refresh_custom()

        for address, definition in commands.items():
            if address.startswith("/msfs/custom/"):
                continue
            checkbox = self._point_checkbox(address, definition, items, address not in self._disabled)
            checkboxes[address] = checkbox
            rows.addWidget(checkbox)
        rows.addStretch()
        update_toggle_buttons()
        layout.addWidget(getHContainer([*toolbar, "||"], widget_only=True))
        layout.addWidget(QScrollableWidget(items), 1)
        return page

    def _apply(self):
        disabled = self._profile.settings.disabled_telemetry.difference(self._checkboxes, self._existing_custom)
        disabled |= {address for address, checkbox in self._checkboxes.items() if not checkbox.isChecked()}
        if self._profile is gremlin.shared_state.current_profile:
            overlay_addresses = mapped_telemetry_addresses(self._profile)
            self._profile.settings.msfs_telemetry_points = tuple(self._custom.values())
            self._profile.settings.disabled_telemetry = disabled
            TelemetryHub.apply_profile(self._profile, overlay_addresses=overlay_addresses)
        self.accept()


def show_telemetry_settings(parent, *, module=None):
    profile = gremlin.shared_state.current_profile
    if profile is not None:
        TelemetrySettingsDialog(profile, parent=parent, module=module).exec()
