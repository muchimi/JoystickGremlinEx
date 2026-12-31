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
#
# THIRD PARTY LICENSE NOTICE
# This module uses third-party software features data subject to the publisher's own licensing terms.
# Please refer to the respective licensing documentation for details on their licenses.
# https://github.com/cig-oss/starcitizen-sdk/blob/main/LICENSE

"""Configure game commands exposed as Star Citizen plugin triggers."""

from PySide6 import QtCore, QtWidgets

from gremlin import shared_state
from gremlin.event_handler import EventListener
from gremlin.input_types import InputType
from gremlin.ui.ui_common import QDataDialogButtonBox, QDataPushButton, getHContainer

from .mapping import choose_default_mapping


class CommandDialog(QtWidgets.QDialog):
    def __init__(self, plugin, parent=None):
        super().__init__(parent)
        self._plugin = plugin
        self.setWindowTitle(f"Star Citizen game commands ({plugin.mapping_schema})")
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

        self.refresh = QDataPushButton(
            "Refresh Game Actions", enabled=self._can_refresh_actions(), clicked=self._refresh_actions,
        )
        self.save = QDataPushButton("Save Command", clicked=self._save_command)
        self.remove = QDataPushButton("Remove Command", clicked=self._remove_command)
        layout.addWidget(getHContainer([self.refresh, self.save, self.remove], auto_size=True, widget_only=True))
        self.status = QtWidgets.QLabel()
        self.status.setWordWrap(True)
        layout.addWidget(self.status)

        close = QDataDialogButtonBox(QtWidgets.QDialogButtonBox.StandardButton.Close)
        close.rejected.connect(self.reject)
        layout.addWidget(close)
        self.saved.currentIndexChanged.connect(self._select_command)
        self.action.editTextChanged.connect(self._update_controls)
        if plugin.service is not None:
            plugin.service.actions_changed.connect(self._update_actions)
            plugin.service.catalog_changed.connect(self._update_actions)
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
            for name, details in sorted(self._plugin.mapping_actions().items()):
                self.action.addItem(name)
                tooltip = details.category.replace("_", " ").capitalize()
                if details.holdable:
                    tooltip = f"{tooltip}. Supports hold." if tooltip else "Supports hold."
                self.action.setItemData(self.action.count() - 1, tooltip, QtCore.Qt.ItemDataRole.ToolTipRole)
            self.action.setEditText(action)
        self._update_controls()

    def _can_refresh_actions(self):
        service = self._plugin.service
        return bool(
            service is not None and service.build is not None
            and service.build.revision == self._plugin.mapping_schema
            and self._plugin.mapping_supports_actions()
        )

    def _refresh_actions(self):
        if self._can_refresh_actions():
            self._plugin.service.refresh_actions()

    def _update_controls(self):
        supported = self._plugin.mapping_supports_actions()
        current = self.action.currentText().strip()
        known = self._plugin.mapping_actions()
        self.refresh.setEnabled(self._can_refresh_actions())
        if not supported:
            self.status.setText("The selected schema provides no game actions.")
        elif not known:
            self.status.setText("Connect to this game revision and refresh to retrieve its action list.")
        elif current and current not in known:
            self.status.setText("This saved action is unavailable in the selected schema.")
        else:
            self.status.clear()
        self.action.setEnabled(supported)
        self.hold.setEnabled(supported)
        self.save.setEnabled(supported and bool(current))
        self.remove.setEnabled(self.saved.currentIndex() > 0)
        if not supported:
            self.action.setToolTip("The selected schema has no game actions.")
        elif current and known and current not in known:
            self.action.setToolTip("This saved action is unavailable in the selected schema.")
        else:
            self.action.setToolTip("Game action ID for the selected schema.")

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

    try:
        container = choose_default_mapping(profile, item, parent)
        if container is not None:
            item.containerModel.addContainer(container)
            EventListener().mapping_changed.emit(item)
    except ValueError as error:
        QtWidgets.QMessageBox.warning(parent, "Star Citizen default mapping", str(error))
