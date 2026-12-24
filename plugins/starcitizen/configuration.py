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
from threading import Thread

import qtawesome
from PySide6 import QtCore, QtGui, QtWidgets
from pywintypes import error as WindowsError

from gremlin.config import Configuration
from gremlin.ui.ui_common import Buttons, Color, Icons, QDataLineEdit, QDataPushButton, QShowAtCursorDialog, QWrapableLabel, getHContainer

from .installation import choose_build_file
from .ship_names import read_ship_names
from .starcitizen_telemetry import (
    DISPLAY_UNITS,
    display_units,
    PASSPHRASE_CHANNELS,
    PASSPHRASE_ENVIRONMENT,
    read_telemetry_schema,
    save_telemetry_passphrase,
    saved_telemetry_passphrase,
    test_telemetry_connection,
)

syslog = logging.getLogger("system")
_TELEMETRY_EXECUTABLE = Path("Bin64", "StarCitizen.exe")


class SchemaRefresh(QtCore.QObject):
    finished = QtCore.Signal(str, object, object, str)
    names_ready = QtCore.Signal(object, str)

    def refresh_names(self, path):
        try:
            names = read_ship_names(path)
        except Exception as error:
            self.names_ready.emit(None, str(error))
        else:
            self.names_ready.emit(names, "")

    def run(self, path):
        try:
            schema, catalog = read_telemetry_schema(path)
        except Exception as error:
            syslog.warning("Could not refresh Star Citizen telemetry from %s: %s", path, error)
            self.finished.emit(path, None, None, str(error))
        else:
            self.finished.emit(path, schema, catalog, "")


class ConnectionTest(QtCore.QObject):
    finished = QtCore.Signal(int, bool, str)

    def run(self, request, value, scope):
        try:
            usable, message = test_telemetry_connection(value, scope)
        except ValueError:
            usable, message = False, "Use only printable ASCII characters in the passphrase."
        except Exception as error:
            # Never include the request metadata or passphrase in the error.
            usable, message = False, f"Could not test telemetry ({type(error).__name__})."
        self.finished.emit(request, usable, message)


class ConnectionStatus(QtWidgets.QHBoxLayout):
    """Display the live receiver state independently of passphrase probe results."""

    def __init__(self, service):
        super().__init__()
        self._service = service
        self.icon = QtWidgets.QLabel()
        self.label = QtWidgets.QLabel()
        self.label.setWordWrap(True)
        self.label.setTextFormat(QtCore.Qt.TextFormat.PlainText)
        self.addWidget(self.icon, alignment=QtCore.Qt.AlignmentFlag.AlignTop)
        self.addWidget(self.label, 1)
        if service is not None:
            service.status_changed.connect(self.update_status)
        self.update_status(service.status if service is not None else "Waiting for Star Citizen telemetry.")

    @QtCore.Slot(str)
    def update_status(self, text):
        connected = getattr(self._service, "connected", False)
        icon = Icons.validIcon() if connected else Icons.warningIcon("#ed902b")
        self.icon.setPixmap(icon.pixmap(20, 20))
        self.icon.setToolTip("Connected" if connected else "Disconnected")
        self.label.setText(text)


class StarCitizenConfigurationDialog(QShowAtCursorDialog):
    def __init__(self, panel):
        super().__init__(parent=panel)
        self.resize(560, 340)
        self.setWindowTitle("Star Citizen Telemetry Configuration")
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
        self._passphrase_scope.setToolTip("Save different passphrases for each channel.")
        self._passphrase = QtWidgets.QLineEdit()
        self._show_passphrase = QtGui.QAction(self._passphrase)
        self._show_passphrase.setCheckable(True)
        self._show_passphrase.toggled.connect(self._set_passphrase_visible)
        self._set_passphrase_visible(False)
        self._passphrase.addAction(self._show_passphrase, QtWidgets.QLineEdit.ActionPosition.TrailingPosition)
        self._passphrase_scope.currentIndexChanged.connect(self._load_passphrase)
        self._passphrase.installEventFilter(self)
        self._passphrase.setToolTip("Paste or tab out to test. A successful test saves the passphrase automatically.")
        self._paste_passphrase = QDataPushButton("Paste", clicked=self._paste_from_clipboard)
        self._paste_passphrase.setToolTip("Replace the passphrase with clipboard text")
        self._test_button = QDataPushButton("Test Connection", clicked=self._test_connection)
        self._test_button.setToolTip("Test the connection and save a valid passphrase")
        self._test_request = 0
        self._tested_request = None
        self._probe = ConnectionTest()
        self._probe.finished.connect(self._test_finished, QtCore.Qt.ConnectionType.QueuedConnection)
        apply_passphrase = QDataPushButton("Apply Passphrase")
        apply_passphrase.clicked.connect(self._apply_passphrase)
        self._passphrase.returnPressed.connect(self._test_connection)
        passphrase_row = getHContainer(
            [self._passphrase, self._paste_passphrase], label="Telemetry passphrase", widget_only=True,
        )
        self._passphrase_status = QWrapableLabel()
        self._passphrase_status.setTextFormat(QtCore.Qt.TextFormat.PlainText)
        self._passphrase_status.setWordWrap(True)
        self._passphrase_status.hide()
        self._passphrase.textChanged.connect(self._passphrase_changed)
        self._load_passphrase()
        self.finished.connect(self._dialog_finished)

        cockpit_sounds = QtWidgets.QCheckBox("Play cockpit switch sounds on this PC")
        cockpit_sounds.setChecked(self._config.star_citizen_cockpit_sounds)
        cockpit_sounds.setToolTip("Play button clicks and switch sounds on the PC running GremlinEx.")
        cockpit_sounds.toggled.connect(self._set_cockpit_sounds)

        self._refresh_button = QDataPushButton(
            "Import / Update Schema", tooltip="Import telemetry definitions from the selected game build",
        )
        self._refresh_button.clicked.connect(self._refresh)
        self._names_button = QDataPushButton(
            "Refresh Ship Names", clicked=self._refresh_names,
            tooltip="Read English ship names from the selected installation's Data.p4k",
        )
        close_button = QDataPushButton("Close")
        close_button.clicked.connect(self.reject)
        button_row = getHContainer(
            [self._refresh_button, self._names_button, "||", getHContainer([close_button], auto_size=True, widget_only=True)],
            widget_only=True,
        )

        self._status = QWrapableLabel()
        self._status.setTextFormat(QtCore.Qt.TextFormat.PlainText)
        self._status.setWordWrap(True)
        outer = QtWidgets.QVBoxLayout(self)
        self._scroll = QtWidgets.QScrollArea()
        self._scroll.setFrameShape(QtWidgets.QFrame.Shape.NoFrame)
        self._scroll.setWidgetResizable(True)
        form = QtWidgets.QWidget()
        layout = QtWidgets.QVBoxLayout(form)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(folder_row)
        layout.addWidget(getHContainer([self._passphrase_scope], label="Passphrase scope", widget_only=True))
        layout.addWidget(passphrase_row)
        layout.addWidget(getHContainer([self._test_button, apply_passphrase], widget_only=True))
        layout.addWidget(self._passphrase_status)
        service = getattr(getattr(panel, "_plugin", None), "service", None)
        self._unit_boxes = {}
        if hasattr(service, "units_changed"):
            units = display_units()
            for key, choices in DISPLAY_UNITS.items():
                box = QtWidgets.QComboBox()
                box.addItems(choices)
                box.setCurrentText(units[key])
                box.textActivated.connect(lambda value, key=key: service.set_display_unit(key, value))
                self._unit_boxes[key] = box
                layout.addWidget(getHContainer([box], label=f"{key.title()} units", widget_only=True))
            service.units_changed.connect(self._show_unit)
        self._connection_row = ConnectionStatus(service)
        self._connection_status = self._connection_row.label
        layout.addLayout(self._connection_row)
        self.log_telemetry = QtWidgets.QCheckBox("Log telemetry")
        self.log_telemetry.setChecked(self._config.star_citizen_log_telemetry)
        self.log_telemetry.setToolTip(
            "Record Star Citizen telemetry changes in star_citizen_telemetry.log even with Input Viewer closed. "
            "Each file is capped at 10 MB. The previous two runs are kept."
        )
        self.log_telemetry.toggled.connect(self._set_log_telemetry)
        layout.addWidget(self.log_telemetry)
        sound_options = QDataPushButton("Button sounds…", clicked=self._choose_button_sounds)
        layout.addWidget(getHContainer([cockpit_sounds, sound_options], widget_only=True))
        layout.addWidget(self._status)
        layout.addStretch()
        self._scroll.setWidget(form)
        outer.addWidget(self._scroll)
        outer.addWidget(button_row)
        form.installEventFilter(self)
        self.set_refresh_state(panel._schema_status_message, panel._schema_refresh_pending)

    def eventFilter(self, watched, event):
        if watched is self._passphrase:
            if event.type() == QtCore.QEvent.Type.KeyPress and event.matches(QtGui.QKeySequence.StandardKey.Paste):
                self._paste_from_clipboard()
                return True
            if event.type() == QtCore.QEvent.Type.ContextMenu:
                menu = self._passphrase.createStandardContextMenu()
                for action in menu.actions():
                    if action.objectName() == "edit-paste":
                        action.triggered.disconnect()
                        action.triggered.connect(self._paste_from_clipboard)
                menu.exec(event.globalPos())
                menu.deleteLater()
                return True
            if event.type() == QtCore.QEvent.Type.FocusOut and event.reason() in (
                QtCore.Qt.FocusReason.TabFocusReason, QtCore.Qt.FocusReason.BacktabFocusReason,
            ):
                value = self._passphrase.text().strip()
                if value and value != self._saved_value and self._tested_request != self._test_request:
                    self._test_connection()
        if event.type() == QtCore.QEvent.Type.LayoutRequest and watched is self._scroll.widget() and self.isVisible():
            # Reflow after status changes and keep the expanded dialog on screen.
            viewport = self._scroll.viewport()
            needed = watched.layout().totalHeightForWidth(viewport.width())
            extra = needed - viewport.height()
            if extra > 0:
                room = self.screen().availableGeometry().height() - self.frameGeometry().height()
                if room > 0:
                    self.resize(self.width(), self.height() + min(extra, room))
                    overflow = self.frameGeometry().bottom() - self.screen().availableGeometry().bottom()
                    if overflow > 0:
                        self.move(self.x(), self.y() - overflow)
        return super().eventFilter(watched, event)

    @QtCore.Slot(str, str)
    def _show_unit(self, key: str, unit: str):
        self._unit_boxes[key].setCurrentText(unit)

    @QtCore.Slot(bool)
    def _set_log_telemetry(self, enabled):
        service = getattr(self._panel._plugin, "service", None)
        if service is not None and not service.set_log_telemetry(enabled):
            self._status.setText("Cannot open star_citizen_telemetry.log. See the system log.")
            with QtCore.QSignalBlocker(self.log_telemetry):
                self.log_telemetry.setChecked(False)
            enabled = False
        self._config.star_citizen_log_telemetry = enabled

    @QtCore.Slot(bool)
    def _set_cockpit_sounds(self, enabled):
        self._config.star_citizen_cockpit_sounds = enabled

    @QtCore.Slot()
    def _choose_button_sounds(self):
        from gremlin.ui.obs_overlay.button_sounds import COCKPIT_DEFAULTS, choose_sounds

        labels = {"push": "Push button", "relay": "Power relay", "momentary": "Momentary switch",
                  "navigation": "Page button", "release": "Button release"}
        selected = choose_sounds(self, labels, self._config.star_citizen_click_sounds, COCKPIT_DEFAULTS)
        if selected is not None:
            self._config.star_citizen_click_sounds = {k: v for k, v in selected.items() if v is not None}

    @QtCore.Slot(bool)
    def _set_passphrase_visible(self, visible):
        echo = QtWidgets.QLineEdit.EchoMode
        self._passphrase.setEchoMode(echo.Normal if visible else echo.Password)
        icon = "mdi.eye-off-outline" if visible else "mdi.eye-outline"
        self._show_passphrase.setIcon(qtawesome.icon(icon, color=Color().normalColor()))
        self._show_passphrase.setText("Hide passphrase" if visible else "Show passphrase")

    @QtCore.Slot()
    def _load_passphrase(self):
        self._show_passphrase.setChecked(False)
        channel = self._passphrase_scope.currentData()
        value = saved_telemetry_passphrase(channel) if channel else saved_telemetry_passphrase()
        self._saved_value = value
        with QtCore.QSignalBlocker(self._passphrase):
            self._passphrase.setText(value)
        self._test_request += 1
        self._test_button.setEnabled(True)
        self._show_result("")
        name = f"{PASSPHRASE_ENVIRONMENT}_{channel}" if channel else PASSPHRASE_ENVIRONMENT
        self._passphrase.setPlaceholderText(f"Blank uses {name}")

    def _show_result(self, message):
        self._passphrase_status.setText(message)
        self._passphrase_status.setVisible(bool(message))
        if hasattr(self._panel, "set_connection_result"):
            self._panel.set_connection_result(message)

    @QtCore.Slot()
    def _dialog_finished(self):
        self._test_request += 1
        if not self._test_button.isEnabled() or self._passphrase.text().strip() != self._saved_value:
            self._show_result("")

    @QtCore.Slot()
    def _paste_from_clipboard(self):
        value = QtWidgets.QApplication.clipboard().text().strip()
        if value:
            self._passphrase.setText(value)
            self._test_connection()
        else:
            self._show_result("The clipboard contains no text.")

    @QtCore.Slot()
    def _passphrase_changed(self):
        self._test_request += 1
        self._test_button.setEnabled(True)
        value = self._passphrase.text().strip()
        if value == self._saved_value:
            self._show_result("")
        elif value:
            self._show_result("Passphrase changed. Tab out to test and save automatically.")
        else:
            self._show_result("Click Apply Passphrase to clear the saved passphrase.")

    @QtCore.Slot()
    def _test_connection(self):
        if not self._test_button.isEnabled():
            return
        self._test_request += 1
        self._tested_request = self._test_request
        self._test_button.setEnabled(False)
        self._show_result("Testing the telemetry connection…")
        args = (self._test_request, self._passphrase.text().strip(), self._passphrase_scope.currentData())
        Thread(target=self._probe.run, args=args, name="Star Citizen connection test", daemon=True).start()

    @QtCore.Slot(int, bool, str)
    def _test_finished(self, request, usable, message):
        if request != self._test_request:
            return
        self._test_button.setEnabled(True)
        if usable:
            value = self._passphrase.text().strip()
            if value and value != self._saved_value:
                self._save_passphrase(message)
                return
            if value == self._saved_value:
                self._panel._reconnect_telemetry()
            else:
                message += " Click Apply Passphrase to clear the saved passphrase."
        self._show_result(message)

    @QtCore.Slot()
    def _apply_passphrase(self):
        self._save_passphrase()

    def _save_passphrase(self, result=""):
        self._test_request += 1
        self._test_button.setEnabled(True)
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
            self._show_passphrase.setChecked(False)
            self._saved_value = value
            self._passphrase.setText(value)
            self._panel._reconnect_telemetry()
            message = "Telemetry passphrase saved." if value else "Saved passphrase cleared. Using the configured fallback if available."
            if result:
                message = f"{result} {message}"
        self._show_result(message)

    def set_refresh_state(self, message, pending):
        self._browse_button.setEnabled(not pending)
        self._refresh_button.setEnabled(not pending and bool(self._folder.text()))
        self._names_button.setEnabled(not pending and bool(self._folder.text()))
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
    def _refresh_names(self):
        if self._folder.text():
            self._panel._refresh_ship_names(Path(self._folder.text()) / "Data.p4k")

    @QtCore.Slot()
    def _refresh(self):
        if self._folder.text():
            self._panel._refresh_telemetry(Path(self._folder.text()) / _TELEMETRY_EXECUTABLE)
