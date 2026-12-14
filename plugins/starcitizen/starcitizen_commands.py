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


"""Configure game commands exposed as Star Citizen plugin triggers."""

from PySide6 import QtCore, QtWidgets

from gremlin import shared_state
from gremlin.event_handler import EventListener
from gremlin.input_types import InputType
from gremlin.ui.star_citizen.mapping import DefaultMappingDialog, default_mapping_container
from gremlin.ui.ui_common import QDataDialogButtonBox, QDataPushButton, getHContainer


class CommandDialog(QtWidgets.QDialog):
    def __init__(self, plugin, parent=None):
        super().__init__(parent)
        self._plugin = plugin
        self.setWindowTitle("Star Citizen game commands")
        self.resize(500, 230)

        layout = QtWidgets.QVBoxLayout(self)
        form = QtWidgets.QFormLayout()
        self.saved = QtWidgets.QComboBox()
        self.action = QtWidgets.QComboBox()
        self.action.setEditable(True)
        self.action.setInsertPolicy(QtWidgets.QComboBox.InsertPolicy.NoInsert)
        self.hold = QtWidgets.QSpinBox()
        self.hold.setRange(0, 60_000)
        self.hold.setSuffix(" ms")
        form.addRow("Trigger", self.saved)
        form.addRow("Game action", self.action)
        form.addRow("Hold duration", self.hold)
        layout.addLayout(form)

        refresh = QDataPushButton("Refresh Game Actions", enabled=plugin.service is not None, clicked=self._refresh_actions)
        self.save = QDataPushButton("Save Command", clicked=self._save_command)
        self.remove = QDataPushButton("Remove Command", clicked=self._remove_command)
        layout.addWidget(getHContainer([refresh, self.save, self.remove], auto_size=True, widget_only=True))

        close = QDataDialogButtonBox(QtWidgets.QDialogButtonBox.StandardButton.Close)
        close.rejected.connect(self.reject)
        layout.addWidget(close)
        self.saved.currentIndexChanged.connect(self._select_command)
        self.action.editTextChanged.connect(self._update_controls)
        if plugin.service is not None:
            plugin.service.actions_changed.connect(self._update_actions)
        self._update_actions()
        self._reload_commands()

    def _reload_commands(self, selected=None):
        with QtCore.QSignalBlocker(self.saved):
            self.saved.clear()
            self.saved.addItem("New command", None)
            self.saved.addItems(list(self._plugin.game_commands))
            index = self.saved.findText(selected) if selected else 0
            self.saved.setCurrentIndex(max(0, index))
        self._select_command()

    def _select_command(self):
        name = self.saved.currentText() if self.saved.currentIndex() > 0 else None
        action, hold = self._plugin.game_commands.get(name, ("", 0))
        self.action.setEditText(action)
        self.hold.setValue(hold)
        self._update_controls()

    def _update_actions(self):
        action = self.action.currentText()
        with QtCore.QSignalBlocker(self.action):
            self.action.clear()
            if self._plugin.service is not None:
                self.action.addItems(self._plugin.service.action_names())
            self.action.setEditText(action)
        self._update_controls()

    def _refresh_actions(self):
        if self._plugin.service is not None:
            self._plugin.service.refresh_actions()

    def _update_controls(self):
        self.save.setEnabled(bool(self.action.currentText().strip()))
        self.remove.setEnabled(self.saved.currentIndex() > 0)

    def _save_command(self):
        action = self.action.currentText().strip()
        if self.saved.currentIndex() > 0:
            name = self.saved.currentText()
        else:
            base_name = f"Game command: {action}"
            name = base_name
            suffix = 2
            while name in self._plugin.triggers:
                name = f"{base_name} ({suffix})"
                suffix += 1
        try:
            self._plugin.set_game_command(name, action, self.hold.value())
        except ValueError as error:
            QtWidgets.QMessageBox.warning(self, self.windowTitle(), str(error))
            return
        self._reload_commands(name)

    def _remove_command(self):
        name = self.saved.currentText()
        if not self._plugin.game_commands.get(name):
            return
        self._plugin.remove_game_command(name)
        self._reload_commands()


def add_default_mapping(profile, parent):
    """Add a game-default mapping to a source input already in the profile."""
    if shared_state.is_running:
        return
    picker = QtWidgets.QDialog(parent)
    picker.setWindowTitle("Select a source input")
    layout = QtWidgets.QFormLayout(picker)
    inputs = QtWidgets.QComboBox()
    allowed = {
        InputType.JoystickAxis, InputType.JoystickButton, InputType.JoystickHat,
        InputType.Keyboard, InputType.KeyboardLatched,
    }
    seen = set()
    for device in profile.devices.values():
        for mode in device.modes.values():
            for kind, items in mode.config.items():
                if kind not in allowed:
                    continue
                for item in items.values():
                    if item is not None and id(item) not in seen:
                        seen.add(id(item))
                        inputs.addItem(f"{item.display_name} [{item.profile_mode}]", item)
    if not inputs.count():
        picker.deleteLater()
        QtWidgets.QMessageBox.information(parent, "Star Citizen default mapping", "Add a source input to the profile first.")
        return
    layout.addRow("Profile input", inputs)
    buttons = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.StandardButton.Ok | QtWidgets.QDialogButtonBox.StandardButton.Cancel)
    buttons.accepted.connect(picker.accept)
    buttons.rejected.connect(picker.reject)
    layout.addRow(buttons)
    try:
        if picker.exec() != QtWidgets.QDialog.DialogCode.Accepted:
            return
        item = inputs.currentData()
    finally:
        picker.deleteLater()

    dialog = DefaultMappingDialog(profile, item, parent)
    try:
        if dialog.exec() != QtWidgets.QDialog.DialogCode.Accepted or shared_state.is_running:
            return
        container = default_mapping_container(item, dialog.selected_binding, dialog.selected_device)
        item.containerModel.addContainer(container)
        EventListener().mapping_changed.emit(item)
    except ValueError as error:
        QtWidgets.QMessageBox.warning(parent, "Star Citizen default mapping", str(error))
    finally:
        dialog.deleteLater()
