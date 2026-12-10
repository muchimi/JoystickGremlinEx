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


"""Catalog browser and editor shared by Map to SimConnect command fields."""

from dataclasses import replace
from pathlib import Path
from uuid import uuid4

from PySide6 import QtCore, QtGui, QtWidgets

from gremlin.ui.ui_common import (
    Buttons,
    QDataCheckbox,
    QDataComboBox,
    QDataLineEdit,
    QDataPushButton,
    QOperationDialog,
    QRememberDialog,
    getHContainer,
)

from .catalog import (
    DIRECTIONS,
    KINDS,
    CatalogEntry,
    _get_distribution_catalog,
    _get_user_catalog,
    can_publish,
    load_catalog,
    load_user_catalog,
    rebuild_distribution,
    refresh_hubhop,
    save_catalog,
)

DISPLAY = QtCore.Qt.ItemDataRole.DisplayRole
COLUMNS = ("Command", "Aircraft", "System", "Direction", "Type", "Source")
FILES = "GEX SimConnect catalog (*.jsonl *.jsonl.gz)"


class CatalogModel(QtCore.QAbstractTableModel):
    def __init__(self, parent):
        super().__init__(parent)
        self.rows = []
        self.entries = []

    def set_entries(self, entries):
        self.entries = []
        for entry in sorted(entries, key=lambda item: (item.label.casefold(), item.aircraft_label.casefold())):
            display = (entry.label, entry.aircraft_label, entry.system, DIRECTIONS[entry.direction], KINDS[entry.kind], entry.source)
            search = " ".join((*display, entry.command, entry.description, entry.author)).casefold()
            self.entries.append((entry, display, search))

    def filter(self, search, aircraft, system, direction, kind):
        words = search.casefold().split()
        self.beginResetModel()
        self.rows = [
            row
            for row in self.entries
            if (not aircraft or row[1][1] == aircraft)
            and (not system or row[0].system == system)
            and (not direction or row[0].direction == direction or row[0].direction == "both" and direction in {"input", "output"})
            and (not kind or row[0].kind == kind)
            and all(word in row[2] for word in words)
        ]
        self.endResetModel()

    def rowCount(self, parent=QtCore.QModelIndex()):
        return 0 if parent.isValid() else len(self.rows)

    def columnCount(self, parent=QtCore.QModelIndex()):
        return 0 if parent.isValid() else len(COLUMNS)

    def headerData(self, section, orientation, role=DISPLAY):
        if role == DISPLAY and orientation == QtCore.Qt.Orientation.Horizontal:
            return COLUMNS[section]

    def data(self, index, role=DISPLAY):
        if index.isValid() and role == DISPLAY:
            return self.rows[index.row()][1][index.column()]


class CatalogEntryDialog(QRememberDialog):
    def __init__(self, entry, parent, title):
        super().__init__("SimConnectCatalogEntry", width=580, height=570, parent=parent)
        self.setWindowTitle(title)
        self.entry = entry
        self.result_entry = None
        layout = QtWidgets.QVBoxLayout(self)
        form = QtWidgets.QFormLayout()
        layout.addLayout(form)
        self.kind = QDataComboBox()
        self.direction = QDataComboBox()
        for key, label in KINDS.items():
            self.kind.addItem(label, key)
        for key, label in DIRECTIONS.items():
            self.direction.addItem(label, key)
        form.addRow("Type", self.kind)
        form.addRow("Direction", self.direction)

        self.fields = {}
        for key, label in (
            ("label", "Name"),
            ("aircraft", "Aircraft"),
            ("vendor", "Vendor"),
            ("system", "System"),
            ("units", "SimVar unit"),
            ("url", "Reference URL"),
            ("author", "Author"),
        ):
            field = QDataLineEdit()
            field.setText(getattr(entry, key) if entry else ("Generic" if key == "aircraft" else ""))
            form.addRow(label, field)
            self.fields[key] = field
        self.command = QtWidgets.QPlainTextEdit(entry.command if entry else "")
        self.description = QtWidgets.QPlainTextEdit(entry.description if entry else "")
        form.addRow("Command or expression", self.command)
        form.addRow("Description", self.description)
        self.indexed = QDataCheckbox("SimVar requires an index", checked=bool(entry and entry.indexed))
        self.parameterized = QDataCheckbox("Takes a value", checked=bool(entry and entry.parameterized))
        self.multiple = QDataCheckbox("Event takes multiple values", checked=bool(entry and entry.multiple_parameters))
        form.addRow(self.indexed)
        form.addRow(self.parameterized)
        form.addRow(self.multiple)
        self.error = QtWidgets.QLabel()
        self.error.setWordWrap(True)
        self.error.setTextFormat(QtCore.Qt.TextFormat.PlainText)
        layout.addWidget(self.error)
        layout.addWidget(
            getHContainer(
                [
                    "||",
                    Buttons.getOkWidget(label="Save", callback=self._save),
                    Buttons.getCancelWidget(callback=self.reject),
                ],
                auto_size=True,
                widget_only=True,
            )
        )
        if entry:
            self.kind.setCurrentIndex(self.kind.findData(entry.kind))
            self.direction.setCurrentIndex(self.direction.findData(entry.direction))
        self.kind.currentIndexChanged.connect(self._kind_changed)
        self._kind_changed()

    def _kind_changed(self):
        kind = self.kind.currentData()
        if kind == "event":
            self.direction.setCurrentIndex(0)
        self.direction.setEnabled(kind != "event")
        self.fields["units"].setEnabled(kind == "simvar")
        self.indexed.setEnabled(kind == "simvar")
        self.multiple.setEnabled(kind == "event")
        self.parameterized.setEnabled(kind != "simvar")

    def _save(self):
        kind = self.kind.currentData()
        values = {key: field.text().strip() for key, field in self.fields.items()}
        values["aircraft"] = values["aircraft"] or "Generic"
        command = self.command.toPlainText().strip()
        try:
            self.result_entry = CatalogEntry(
                self.entry.id if self.entry else f"custom:{uuid4()}",
                kind,
                self.direction.currentData(),
                command=command,
                description=self.description.toPlainText().strip(),
                indexed=kind == "simvar" and self.indexed.isChecked(),
                parameterized=kind != "simvar" and self.parameterized.isChecked(),
                multiple_parameters=kind == "event" and self.multiple.isChecked(),
                **values,
            )
        except ValueError as error:
            self.error.setText(str(error))
        else:
            self.accept()


class SimConnectCatalogDialog(QOperationDialog):
    def __init__(self, manager, parent, *, manage=False, release=False):
        super().__init__("SimConnectCatalog", width=1040, height=640, parent=parent)
        self.setWindowTitle("SimConnect Command Catalog")
        self.manager = manager
        self.release = release
        self.manage = manage
        self.selected_entry = None
        self.entry = None
        self.distribution_file = _get_distribution_catalog()
        self.user_file = _get_user_catalog()
        self.user_entries = {}

        self.search = QDataLineEdit()
        self.search.setPlaceholderText("Search names, commands, descriptions and aircraft")
        self.search.setClearButtonEnabled(True)
        self.aircraft = QDataComboBox(auto_adjust=False)
        self.system = QDataComboBox(auto_adjust=False)
        self.aircraft.setFixedWidth(225)
        self.system.setFixedWidth(250)
        self.direction = QDataComboBox()
        self.kind = QDataComboBox()
        self._fill(self.direction, "Any direction", DIRECTIONS)
        self._fill(self.kind, "Any command type", {"calculator": KINDS["calculator"]} if release else KINDS)
        if release:
            self.kind.setCurrentIndex(1)
            self.kind.setEnabled(False)
        self.content_layout.addWidget(self.search)
        self.content_layout.addWidget(
            getHContainer(
                [self.aircraft, self.system, self.direction, self.kind, "||"],
                widget_only=True,
            )
        )

        self.model = CatalogModel(self)
        self.table = QtWidgets.QTableView(self)
        self.table.setModel(self.model)
        self.table.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QtWidgets.QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setAlternatingRowColors(True)
        self.table.verticalHeader().hide()
        self.table.horizontalHeader().setSectionResizeMode(0, QtWidgets.QHeaderView.ResizeMode.Stretch)
        for column, width in enumerate((170, 185, 135, 95, 100), 1):
            self.table.setColumnWidth(column, width)
        self.content_layout.addWidget(self.table, 1)
        self.count = QtWidgets.QLabel()
        self.content_layout.addWidget(self.count)

        self.details = QtWidgets.QPlainTextEdit()
        self.details.setReadOnly(True)
        self.details.setMaximumHeight(115)
        self.content_layout.addWidget(self.details)
        self.index = QDataLineEdit()
        self.index.setPlaceholderText("Enter the SDK index or component name")
        self.index_widget = getHContainer([QtWidgets.QLabel("SimVar index"), self.index], widget_only=True)
        self.content_layout.addWidget(self.index_widget)

        self.edit = QDataPushButton("Edit selected", clicked=self._edit)
        self.duplicate = QDataPushButton("Duplicate selected", clicked=self._duplicate)
        self.duplicate.setToolTip("Create a separate user entry with the selected entry’s settings.")
        self.remove = QDataPushButton("Remove selected", clicked=self._remove)
        self.add = QDataPushButton("Add entry", clicked=self._add)
        self.refresh = QDataPushButton("Refresh HubHop", clicked=self._refresh)
        self.rebuild = QDataPushButton("Rebuild SDK catalog", clicked=self._rebuild)
        self.import_button = QDataPushButton("Import", clicked=self._import)
        self.export_button = QDataPushButton("Export mine", clicked=self._export)
        self.content_layout.addWidget(
            getHContainer(
                [
                    self.add,
                    self.edit,
                    self.duplicate,
                    self.remove,
                    self.import_button,
                    self.export_button,
                    "||",
                    self.refresh,
                    self.rebuild,
                ],
                widget_only=True,
            )
        )
        self.rebuild.setVisible(can_publish())
        for button in (self.add, self.edit, self.duplicate, self.remove, self.import_button, self.export_button):
            button.setVisible(manage)
        self.copy = QDataPushButton("Copy command", clicked=self._copy)
        self.read = QDataPushButton("Read from MSFS", clicked=self._read)
        self.reference = QDataPushButton("Open reference", clicked=self._open_reference)
        self.use = Buttons.getOkWidget(label="Use command", callback=self._use)
        if manage:
            self.use.setParent(self)
            self.use.hide()
        self.button_layout.addWidget(self.copy)
        self.button_layout.addWidget(self.read)
        self.button_layout.addWidget(self.reference)
        self.button_layout.addStretch()
        close = Buttons.getCancelWidget(label="Close", callback=self.reject)
        buttons = [close] if manage else [self.use, close]
        self.button_layout.addWidget(getHContainer(buttons, widget_only=True, auto_size=True))

        self.timer = QtCore.QTimer(self, singleShot=True, interval=120)
        self.timer.timeout.connect(self._filter)
        self.search.textChanged.connect(lambda: self.timer.start())
        for combo in (self.aircraft, self.system, self.direction, self.kind):
            combo.currentIndexChanged.connect(self._filter)
        self.index.textChanged.connect(self._update_ui)
        self.table.selectionModel().selectionChanged.connect(self._selection_changed)
        self.table.doubleClicked.connect(self._double_clicked)
        self._load()

    @staticmethod
    def _fill(combo, placeholder, values):
        current = combo.currentData()
        with QtCore.QSignalBlocker(combo):
            combo.clear()
            combo.addItem(placeholder, "")
            for key, label in values.items():
                combo.addItem(label, key)
            combo.setCurrentIndex(max(0, combo.findData(current)))

    def _load(self, message=""):
        errors = []
        entries = {}
        try:
            entries = load_catalog(self.distribution_file)
        except FileNotFoundError:
            pass
        except (OSError, EOFError, ValueError) as error:
            errors.append(str(error))

        try:
            self.user_entries = load_user_catalog()
        except (OSError, EOFError, ValueError) as error:
            self.user_entries = {}
            errors.append(str(error))
        existing = {(item.kind, item.command.upper().replace(" ", "_")) for item in entries.values() if not item.multiple_parameters}
        entries.update(self.user_entries)
        for entry in self.manager.legacy_catalog_entries():
            if entry.id not in entries and (entry.kind, entry.command.upper()) not in existing:
                entries[entry.id] = entry

        visible = [entry for entry in entries.values() if not self.release or entry.kind == "calculator"]
        aircraft = {item.aircraft_label for item in visible if item.aircraft_label}
        systems = {item.system for item in visible if item.system}
        for combo, label, values in ((self.aircraft, "Any aircraft", aircraft), (self.system, "Any system", systems)):
            self._fill(combo, label, {name: name for name in sorted(values, key=str.casefold)})
        self.model.set_entries(visible)
        self._filter()
        if not message and not any(entry.id.startswith("hubhop:") for entry in entries.values()):
            message = "Refresh HubHop to download aircraft-specific calculator presets."
        self.status_widget.setText("\n".join(filter(None, (*errors, message))))

    def _filter(self):
        self.model.filter(self.search.text(), self.aircraft.currentData(), self.system.currentData(), self.direction.currentData(), self.kind.currentData())
        self.count.setText(f"{self.model.rowCount():,} commands")
        self._selection_changed()

    def _selection_changed(self):
        selected = self.table.selectionModel().selectedRows()
        self.entry = self.model.rows[selected[0].row()][0] if selected else None
        self.index.clear()
        if self.entry:
            entry = self.entry
            details = [
                entry.command,
                f"Unit: {entry.units}" if entry.units else "",
                "Requires multiple event parameters." if entry.multiple_parameters else "",
                "This expression exceeds the bridge packet size or contains non-ASCII characters."
                if entry.kind == "calculator" and entry.direction != "output" and not entry.can_send
                else "",
                "Copy this expression for use in a calculator that returns its result."
                if entry.kind == "calculator" and entry.direction != "input" and not entry.read_definition
                else "",
                entry.description,
                f"Author: {entry.author}" if entry.author else "",
                entry.url,
            ]
            self.details.setPlainText("\n".join(filter(None, details)))
        else:
            self.details.clear()
        self._update_ui()

    def _resolved(self):
        if self.entry and self.entry.indexed:
            index = self.index.text().strip()
            if not index:
                return None
            try:
                return self.entry.with_index(index)
            except ValueError:
                return None
        return self.entry

    def _update_ui(self):
        entry = self._resolved()
        self.index_widget.setVisible(bool(self.entry and self.entry.indexed))
        self.copy.setEnabled(bool(self.entry))
        self.reference.setEnabled(bool(self._reference_url()))
        self.read.setEnabled(not self._busy and bool(entry and entry.read_definition))
        self.use.setEnabled(not self._busy and bool(entry and entry.can_send and (not self.release or entry.kind == "calculator")))
        self.edit.setText("Create override" if self.entry and not self._is_user_entry() else "Edit selected")
        self.edit.setEnabled(not self._busy and bool(self.entry))
        self.duplicate.setEnabled(not self._busy and bool(self.entry))
        self.remove.setEnabled(not self._busy and self._is_user_entry())
        for button in (self.import_button, self.export_button, self.add, self.refresh, self.rebuild):
            button.setEnabled(not self._busy)

    def _double_clicked(self):
        if self.manage and self.edit.isEnabled():
            self._edit()
        elif self.use.isEnabled():
            self._use()

    def _use(self):
        self.selected_entry = self._resolved()
        self.accept()

    def _copy(self):
        entry = self._resolved() or self.entry
        if entry:
            QtWidgets.QApplication.clipboard().setText(entry.command)

    def _reference_url(self):
        url = QtCore.QUrl(self.entry.url) if self.entry else QtCore.QUrl()
        return url if url.isValid() and url.scheme() in {"http", "https"} and url.host() else None

    def _open_reference(self):
        url = self._reference_url()
        if url:
            QtGui.QDesktopServices.openUrl(url)

    def _read(self):
        if not self.manager.connected:
            self.status_widget.setText("Connect to MSFS from the action editor before reading.")
            return
        entry = self._resolved()
        self._submit(
            lambda: self.manager.read_catalog_entry(entry),
            lambda value: self.status_widget.setText(f"{entry.label} = {value}" if value is not None else "MSFS did not return a value."),
            "Reading from MSFS…",
        )

    def _is_user_entry(self):
        return bool(self.entry and self.entry.id in self.user_entries and self.entry.source != "HubHop")

    def _add(self):
        self._open_editor(None, "Add SimConnect Catalog Entry")

    def _edit(self):
        title = "Edit SimConnect Catalog Entry" if self._is_user_entry() else "Create SimConnect Catalog Override"
        self._open_editor(self.entry, title)

    def _duplicate(self):
        entry = self.entry
        # Keep HubHop provenance so copied potentiometer presets use the same input range.
        prefix = "hubhop:custom" if entry.id.startswith("hubhop:") else "custom"
        self._open_editor(replace(entry, id=f"{prefix}:{uuid4()}"), "Duplicate SimConnect Catalog Entry")

    def _open_editor(self, entry, title):
        if entry and entry.kind == "simvar" and entry.source == "GEX legacy":
            entry = replace(entry, command=entry.command.replace("_", " "))
        dialog = CatalogEntryDialog(entry, self, title)
        if dialog.exec():
            entry = dialog.result_entry
            self._save_changes({entry.id: entry})

    def _remove(self):
        answer = QtWidgets.QMessageBox.question(self, "Remove catalog entry", f"Remove {self.entry.label} from your catalog?")
        if answer == QtWidgets.QMessageBox.StandardButton.Yes:
            self._save_changes({}, remove=self.entry.id)

    def _save_changes(self, changes, *, remove=None):
        try:
            entries = load_user_catalog()
            if remove:
                entries.pop(remove, None)
            entries.update(changes)
            save_catalog(self.user_file, entries.values())
        except (OSError, ValueError, EOFError) as error:
            self.status_widget.setText(str(error))
        else:
            self._load("Catalog saved.")

    def _import(self):
        name, _ = QtWidgets.QFileDialog.getOpenFileName(self, "Import SimConnect Catalog", str(self.user_file.parent), FILES)
        if name:
            try:
                entries = load_catalog(Path(name))
            except (OSError, ValueError, EOFError) as error:
                self.status_widget.setText(str(error))
            else:
                self._save_changes({key: replace(item, source="GEX") for key, item in entries.items()})

    def _export(self):
        name, _ = QtWidgets.QFileDialog.getSaveFileName(self, "Export My SimConnect Catalog", str(self.user_file), FILES)
        if name:
            path = Path(name)
            if not path.suffix:
                path = path.with_suffix(".jsonl")
            if path.resolve() in {item.resolve() for item in (self.distribution_file, self.user_file, self.user_file.with_suffix(""))}:
                self.status_widget.setText("Choose a separate file to share.")
                return
            try:
                entries = load_user_catalog()
                save_catalog(path, (entry for entry in entries.values() if entry.source != "HubHop"))
            except OSError as error:
                self.status_widget.setText(str(error))
            else:
                self.status_widget.setText(f"Catalog exported to {path}.")

    def _refresh(self):
        self._submit(refresh_hubhop, lambda count: self._load(f"Downloaded {count:,} HubHop presets."), "Downloading HubHop presets…")

    def _rebuild(self):
        self._submit(
            rebuild_distribution, lambda count: self._load(f"Scanned {count:,} SDK entries."), "Scanning Microsoft Flight Simulator SDK documentation…"
        )

    def reject(self):
        if not self._busy:
            super().reject()

    def closeEvent(self, event):
        if self._busy:
            event.ignore()
        else:
            super().closeEvent(event)
