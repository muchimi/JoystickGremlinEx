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

"""Select an OSC address from registered telemetry commands.

Each telemetry module specifies a set of commands that can be selected through this picker specific to the module

"""

from PySide6 import QtCore, QtWidgets

from gremlin import shared_state
from gremlin.config import Configuration
from gremlin.telemetry import TelemetryHub
from gremlin.ui.ui_common import QDataComboBox, QDataLabel


class TelemetryCommandPicker(QtWidgets.QWidget):
    selection_changed = QtCore.Signal(str)

    def __init__(self, address="", parent=None):
        super().__init__(parent)
        self.module_combo = QDataComboBox(parent=self, auto_adjust=False)
        self.command_combo = QDataComboBox(parent=self, auto_adjust=False)
        self.command_combo.setSizeAdjustPolicy(QtWidgets.QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.command_combo.setMinimumContentsLength(32)
        self._details = QDataLabel(parent=self)
        self._details.setTextFormat(QtCore.Qt.TextFormat.PlainText)
        self._details.setWordWrap(True)
        form = QtWidgets.QFormLayout(self)
        form.setContentsMargins(0, 0, 0, 0)
        form.addRow("Module", self.module_combo)
        form.addRow("Reading", self.command_combo)
        form.addRow(self._details)

        module = Configuration().telemetry_last_module
        if address and address.startswith("/"):
            module = address[1:].partition("/")[0]
        self._populate_modules(module)
        self._populate_commands(address)
        self._update_details()
        self.module_combo.currentIndexChanged.connect(self._module_changed)
        self.module_combo.activated.connect(self._remember_module)
        self.command_combo.currentIndexChanged.connect(self._command_changed)
        TelemetryHub.events().commands_changed.connect(self._refresh_catalog, QtCore.Qt.ConnectionType.QueuedConnection)

    def _populate_modules(self, module):
        with QtCore.QSignalBlocker(self.module_combo):
            self.module_combo.clear()
            self.module_combo.addItem("All modules", None)
            for prefix, name in TelemetryHub().modules().items():
                self.module_combo.addItem(f"{name} (/{prefix}/)", prefix)
            self.module_combo.setCurrentIndex(max(0, self.module_combo.findData(module)))

    @QtCore.Slot()
    def _refresh_catalog(self):
        address = self.address
        self._populate_modules(self.module_combo.currentData())
        self._populate_commands(address)
        self._update_details()

    @property
    def address(self):
        return self.command_combo.currentData() or ""

    def _populate_commands(self, address):
        with QtCore.QSignalBlocker(self.command_combo):
            self.command_combo.clear()
            self.command_combo.addItem("Select a telemetry reading…", None)
            hub = TelemetryHub()
            definitions = self._mapping_telemetry()
            for path, definition in hub.commands(self.module_combo.currentData()).items():
                definition = definitions.get(path, definition) if definitions is not None else definition
                suffix = " — disabled in this profile" if not hub.is_enabled(path) else ""
                if definitions is not None and path.startswith("/star-citizen/") and path not in definitions:
                    suffix += " (unavailable in mapping schema)"
                self.command_combo.addItem(f"{definition.label} ({path}){suffix}", path)
            index = self.command_combo.findData(address)
            if address and index < 0:
                self.command_combo.addItem(f"Unavailable ({address})", address)
                index = self.command_combo.count() - 1
            self.command_combo.setCurrentIndex(max(0, index))

    def _module_changed(self):
        previous = self.address
        module = self.module_combo.currentData()
        self._populate_commands(previous if not module or previous.startswith(f"/{module}/") else "")
        if self.address != previous:
            self._command_changed()

    def _remember_module(self):
        Configuration().telemetry_last_module = self.module_combo.currentData()

    def _command_changed(self):
        self._update_details()
        self.selection_changed.emit(self.address)

    @staticmethod
    def _mapping_telemetry():
        profile = shared_state.current_profile
        if profile is not None:
            for module in profile.plugin_input_modules():
                if (get_definitions := getattr(module, "mapping_telemetry_commands", None)) is not None:
                    return get_definitions()
        return None

    def _update_details(self):
        definitions = self._mapping_telemetry()
        command = definitions.get(self.address) if definitions is not None else None
        if command is None:
            command = TelemetryHub().command(self.address)
        lines = []
        if command is not None:
            if command.description:
                lines.append(command.description)
            for index, argument in enumerate(command.arguments, 1):
                position = "Each argument" if command.repeated_argument else f"Argument {index}"
                value_type = f"{argument.kind}, {argument.unit}" if argument.unit else argument.kind
                lines.append(f"{position} · {argument.name} ({value_type})")
        self._details.setText("\n".join(lines))
        self._details.setVisible(bool(lines))
