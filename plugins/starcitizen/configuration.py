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

"""Select a Star Citizen installation and refresh telemetry inputs."""

import logging
from pathlib import Path

from PySide6 import QtCore, QtWidgets
from pywintypes import error as WindowsError

from gremlin.config import Configuration
from gremlin.ui.ui_common import Buttons, QDataLineEdit, QDataPushButton, QRememberDialog, QWrapableLabel, getHContainer

from .installation import choose_build_file
from .starcitizen_telemetry import (
    PASSPHRASE_CHANNELS,
    PASSPHRASE_ENVIRONMENT,
    read_telemetry_schema,
    save_telemetry_passphrase,
    saved_telemetry_passphrase,
)

syslog = logging.getLogger("system")
_TELEMETRY_EXECUTABLE = Path("Bin64", "StarCitizen.exe")


class SchemaRefresh(QtCore.QObject):
    finished = QtCore.Signal(str, object, object, str)

    def run(self, path):
        try:
            schema, catalog = read_telemetry_schema(path)
        except Exception as error:
            syslog.warning("Could not refresh Star Citizen telemetry from %s: %s", path, error)
            self.finished.emit(path, None, None, str(error))
        else:
            self.finished.emit(path, schema, catalog, "")


class StarCitizenConfigurationDialog(QRememberDialog):
    def __init__(self, panel):
        super().__init__(self.__class__.__name__, width=560, height=160, parent=panel)
        self.setWindowTitle("Configure Star Citizen")
        self._panel = panel
        self._config = Configuration()

        options = self._config.star_citizen_telemetry_schema
        folder = options.get("installation_folder")
        if not folder and options.get("executable"):
            folder = str(Path(options["executable"]).absolute().parent.parent)
        self._folder = QDataLineEdit(folder or "")
        self._folder.setReadOnly(True)
        self._folder.setPlaceholderText("Select a Star Citizen build folder")
        self._browse_button = Buttons.getFolderWidget(tooltip="Choose the Star Citizen installation folder")
        self._browse_button.clicked.connect(self._browse)
        folder_row = getHContainer([self._folder, self._browse_button], label="Installation folder", widget_only=True)

        self._passphrase_scope = QtWidgets.QComboBox()
        self._passphrase_scope.addItem("All channels (default)", None)
        for channel in PASSPHRASE_CHANNELS:
            label = "Tech Preview" if channel == "TECH_PREVIEW" else channel
            self._passphrase_scope.addItem(label, channel)
        self._passphrase_scope.setToolTip("Save different passphrases for each channel. Star Citizen 4.10 does not use one.")
        self._passphrase = QtWidgets.QLineEdit()
        self._passphrase.setEchoMode(QtWidgets.QLineEdit.EchoMode.Password)
        self._passphrase_scope.currentIndexChanged.connect(self._load_passphrase)
        self._load_passphrase()
        self._passphrase.setToolTip("Copy Game Telemetry Passphrase from the options in Star Citizen.")
        apply_passphrase = QDataPushButton("Apply Passphrase")
        apply_passphrase.clicked.connect(self._apply_passphrase)
        self._passphrase.returnPressed.connect(self._apply_passphrase)
        passphrase_row = getHContainer(
            [self._passphrase, apply_passphrase], label="Telemetry passphrase", widget_only=True,
        )
        self._passphrase_status = QWrapableLabel()
        self._passphrase_status.setTextFormat(QtCore.Qt.TextFormat.PlainText)
        self._passphrase_status.hide()

        cockpit_sounds = QtWidgets.QCheckBox("Play cockpit switch sounds on this PC")
        cockpit_sounds.setChecked(self._config.star_citizen_cockpit_sounds)
        cockpit_sounds.setToolTip("Play button clicks and switch sounds on the PC running GremlinEx.")
        cockpit_sounds.toggled.connect(self._set_cockpit_sounds)

        self._refresh_button = QDataPushButton(
            "Import / Update Schema", tooltip="Import telemetry definitions from the selected game build",
        )
        self._refresh_button.clicked.connect(self._refresh)
        close_button = QDataPushButton("Close")
        close_button.clicked.connect(self.reject)
        button_row = getHContainer([self._refresh_button, "||", getHContainer([close_button], auto_size=True, widget_only=True)], widget_only=True)

        self._status = QWrapableLabel()
        self._status.setTextFormat(QtCore.Qt.TextFormat.PlainText)
        self._status.setWordWrap(True)
        layout = QtWidgets.QVBoxLayout(self)
        layout.addWidget(folder_row)
        layout.addWidget(getHContainer([self._passphrase_scope], label="Passphrase scope", widget_only=True))
        layout.addWidget(passphrase_row)
        layout.addWidget(self._passphrase_status)
        layout.addWidget(cockpit_sounds)
        layout.addWidget(self._status)
        layout.addStretch()
        layout.addWidget(button_row)
        self.set_refresh_state(panel._schema_status_message, panel._schema_refresh_pending)

    @QtCore.Slot(bool)
    def _set_cockpit_sounds(self, enabled):
        self._config.star_citizen_cockpit_sounds = enabled

    @QtCore.Slot()
    def _load_passphrase(self):
        channel = self._passphrase_scope.currentData()
        value = saved_telemetry_passphrase(channel) if channel else saved_telemetry_passphrase()
        self._passphrase.setText(value)
        name = f"{PASSPHRASE_ENVIRONMENT}_{channel}" if channel else PASSPHRASE_ENVIRONMENT
        self._passphrase.setPlaceholderText(f"Blank uses {name}")

    @QtCore.Slot()
    def _apply_passphrase(self):
        value = self._passphrase.text().strip()
        channel = self._passphrase_scope.currentData()
        try:
            if channel:
                save_telemetry_passphrase(value, channel)
            else:
                save_telemetry_passphrase(value)
        except ValueError as error:
            message = str(error)
        except WindowsError:
            message = "Could not save the telemetry passphrase in Windows Credential Manager."
        else:
            self._passphrase.setText(value)
            self._panel._reconnect_telemetry()
            message = "Telemetry passphrase saved." if value else "Saved passphrase cleared. Using the configured fallback if available."
        self._passphrase_status.setText(message)
        self._passphrase_status.show()

    def set_refresh_state(self, message, pending):
        self._browse_button.setEnabled(not pending)
        self._refresh_button.setEnabled(not pending and bool(self._folder.text()))
        self._status.setText(message)
        self._status.setVisible(bool(message))

    @QtCore.Slot()
    def _browse(self):
        previous = Path(self._folder.text()) / _TELEMETRY_EXECUTABLE if self._folder.text() else None
        path = choose_build_file(self, _TELEMETRY_EXECUTABLE, previous)
        if path is not None:
            folder = str(path.parent.parent)
            options = dict(self._config.star_citizen_telemetry_schema, installation_folder=folder)
            self._config.star_citizen_telemetry_schema = options
            self._folder.setText(folder)
            self._panel._set_refresh_status("Refresh telemetry inputs to use this build.")

    @QtCore.Slot()
    def _refresh(self):
        if self._folder.text():
            self._panel._refresh_telemetry(Path(self._folder.text()) / _TELEMETRY_EXECUTABLE)
