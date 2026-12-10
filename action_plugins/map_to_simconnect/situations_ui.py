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

"""Capture and recall saved MSFS flights from SimConnect Options."""

from PySide6 import QtCore, QtWidgets
from shiboken6 import Shiboken

from gremlin.ui.ui_common import (
    Buttons,
    QDataComboBox,
    QDataLineEdit,
    QDataPushButton,
    QInfoBox,
    QRememberDialog,
    getHContainer,
)
from gremlin.util import InvokeUiMethod, open_folder
from gremlin.worker import WorkManager

from .situations import capture_situation, list_situations, queue_situation_recall, situations_directory


class SituationPicker(QDataComboBox):
    """Group saved flights by the aircraft title recorded in their flight files."""

    def __init__(self):
        super().__init__(auto_adjust=False)
        self._situations = {}
        self.details_label = QtWidgets.QLabel()
        self.details_label.setTextFormat(QtCore.Qt.TextFormat.PlainText)
        self.details_label.setWordWrap(True)
        self.details_label.hide()
        self.currentIndexChanged.connect(self._update_details)

    def refresh(self, selected=None, *, keep_missing=False):
        situations = sorted(
            list_situations(), key=lambda item: (item.aircraft.casefold(), item.name.casefold(), item.id),
        )
        self._situations = {item.id: item for item in situations}
        with QtCore.QSignalBlocker(self):
            self.clear()
            self.addItem("Select a saved situation…", "")
            previous_aircraft = None
            for situation in situations:
                aircraft = situation.aircraft.casefold()
                if aircraft != previous_aircraft:
                    self.addItem(situation.aircraft)
                    heading = self.model().item(self.count() - 1)
                    heading.setEnabled(False)
                    heading.setSelectable(False)
                    font = heading.font()
                    font.setBold(True)
                    heading.setFont(font)
                    previous_aircraft = aircraft
                self.addItem(f"  {situation.name}", situation.id)
            index = self.findData(selected) if selected else 0
            if selected and index < 0 and keep_missing:
                self.addItem("Saved situation unavailable", selected)
                index = self.count() - 1
            self.setCurrentIndex(max(0, index))
        self._update_details()

    @QtCore.Slot()
    def _update_details(self):
        situation = self._situations.get(self.currentData())
        if situation is None:
            self.details_label.hide()
            return
        latitude = situation.latitude or "Unavailable"
        longitude = situation.longitude or "Unavailable"
        altitude = f"{situation.altitude_ft:,.2f} ft" if situation.altitude_ft is not None else "Unavailable"
        self.details_label.setText(
            f"Aircraft: {situation.aircraft}\nLatitude: {latitude}    Longitude: {longitude}    Altitude: {altitude}"
        )
        self.details_label.show()


class SimConnectSituationsDialog(QRememberDialog):
    def __init__(self, manager, parent=None):
        super().__init__("SimConnectSituations", width=540, height=190, parent=parent)
        self.setWindowTitle("MSFS Situations")
        self._manager = manager
        self._capturing = False
        self._recalling = False

        self._name = QDataLineEdit()
        self._name.setPlaceholderText("Situation name")
        self._capture = QDataPushButton("Capture Current Flight", clicked=self._capture_current)
        self._selection = SituationPicker()
        self._recall = QDataPushButton("Recall Situation", clicked=self._recall_current)
        self._status = QtWidgets.QLabel()
        self._status.setTextFormat(QtCore.Qt.TextFormat.PlainText)
        self._status.setWordWrap(True)

        layout = QtWidgets.QVBoxLayout(self)
        layout.addWidget(QInfoBox("Recall loads the saved flight in MSFS, including its aircraft and location."))
        layout.addWidget(getHContainer([self._name, self._capture], widget_only=True))
        rescan = Buttons.getRefreshWidget(
            label="Rescan", tooltip="Rescan saved MSFS flight files", callback=self._rescan,
        )
        layout.addWidget(getHContainer([self._selection, rescan, self._recall], widget_only=True))
        layout.addWidget(self._selection.details_label)
        layout.addWidget(self._status)
        folder = QDataPushButton("Open Folder", clicked=self._open_folder)
        layout.addWidget(getHContainer([folder, "||", getHContainer([QDataPushButton("Close", clicked=self.reject)], auto_size=True, widget_only=True)], widget_only=True))

        self._name.textChanged.connect(self._update_buttons)
        self._selection.currentIndexChanged.connect(self._update_buttons)
        manager.connection_changed.connect(self._update_buttons)
        manager.situations_changed.connect(self._refresh_from_disk)
        self._refresh()

    @QtCore.Slot()
    def _refresh_from_disk(self):
        self._refresh(self._selection.currentData())

    def _rescan(self):
        self._manager.situations_changed.emit()
        if not self._capturing and not self._recalling:
            self._status.setText("Situation list refreshed.")

    def _open_folder(self):
        folder = situations_directory()
        try:
            folder.mkdir(parents=True, exist_ok=True)
            open_folder(folder)
        except OSError as error:
            self._status.setText(f"Could not open the situations folder. {error}")

    def _refresh(self, selected=None):
        self._selection.refresh(selected)
        self._update_buttons()

    @QtCore.Slot()
    def _update_buttons(self):
        idle = not (self._capturing or self._recalling)
        self._capture.setEnabled(idle and self._manager.connected and bool(self._name.text().strip()))
        self._recall.setEnabled(idle and self._manager.simconnect_enabled and bool(self._selection.currentData()))

    @QtCore.Slot()
    def _capture_current(self):
        name = self._name.text()
        manager = self._manager
        self._capturing = True
        self._update_buttons()
        self._status.setText("Waiting for MSFS to save the flight…")

        def capture(_):
            try:
                return capture_situation(manager, name)
            except OSError as error:
                return None, str(error)

        def complete(result, _args):
            if result and result[0] is not None:
                manager.situations_changed.emit()
            InvokeUiMethod(self._capture_finished, result)

        WorkManager().submit(capture, complete)

    def _capture_finished(self, result):
        if not Shiboken.isValid(self):
            return
        self._capturing = False
        if result is None:
            self._status.setText("Unable to capture the flight.")
        else:
            situation, error = result
            if situation:
                self._name.clear()
                self._refresh(situation.id)
                self._status.setText(f"Saved {situation.label}.")
            else:
                self._status.setText(error)
        self._update_buttons()

    @QtCore.Slot()
    def _recall_current(self):
        if not self._recall.isEnabled():
            return
        self._recalling = queue_situation_recall(
            self._manager, self._selection.currentData(), complete=self._recall_finished,
        )
        if self._recalling:
            status = "Requesting situation…" if self._manager.connected else "Connecting to MSFS to recall the situation…"
        else:
            status = "A situation recall is already in progress."
        self._status.setText(status)
        self._update_buttons()

    def _recall_finished(self, message):
        if Shiboken.isValid(self):
            self._recalling = False
            self._status.setText(message)
            self._update_buttons()
