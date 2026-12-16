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

from gremlin.config import Configuration
from gremlin.ui.ui_common import Buttons, QDataLineEdit, QDataPushButton, QRememberDialog, QWrapableLabel, getHContainer

from .installation import choose_build_file
from .starcitizen_telemetry import read_telemetry_schema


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

        self._refresh_button = QDataPushButton(
            "Refresh Telemetry Inputs", tooltip="Load telemetry inputs from the selected game build",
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
        layout.addWidget(self._status)
        layout.addStretch()
        layout.addWidget(button_row)
        self.set_refresh_state(panel._schema_status_message, panel._schema_refresh_pending)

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
