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

"""mapping search dialog"""

import logging
import re
from collections import Counter
from time import perf_counter

import qtawesome
from PySide6 import QtCore, QtGui, QtWidgets

from gremlin import event_handler, joystick_handling, shared_state, util
from gremlin.config import Configuration
from gremlin.input_types import InputType
from gremlin.mapping_search import CONTROLS, MappingCollector, MappingQuery, key_ids, midi_identity
from gremlin.ui.keyboard_input import KeyboardInputWidget
from gremlin.ui.ui_common import (
    Buttons,
    Color,
    InputListenerWidget,
    QDataCheckbox,
    QDataComboBox,
    QDataDialogButtonBox,
    QDataLabel,
    QDataPushButton,
    QDoubleClickSpinBox,
    QLineEdit,
    QRememberDialog,
    QRoundedGroupBox,
    getHContainer,
)

log = logging.getLogger("system")
_HEADERS = ("Open", "Device", "Binding", "Mode", "Mapped at")
_NUMBERS = re.compile(r"([0-9]+)")


def _natural_key(text):
    return tuple(int(part) if index % 2 else part.casefold() for index, part in enumerate(_NUMBERS.split(text)))


class _Results(QtCore.QAbstractTableModel):
    def __init__(self, parent):
        super().__init__(parent)
        self.rows = []
        self._sort_column = 0
        self._sort_order = QtCore.Qt.SortOrder.AscendingOrder
        self._eye = qtawesome.icon("mdi.eye-outline")

    def set_rows(self, rows):
        if self._sort_column:
            rows = sorted(
                rows,
                key=lambda row: _natural_key(self._cell_text(row, self._sort_column)),
                reverse=self._sort_order == QtCore.Qt.SortOrder.DescendingOrder,
            )
        self.beginResetModel()
        self.rows = rows
        self.endResetModel()

    def sort(self, column, order=QtCore.Qt.SortOrder.AscendingOrder):
        self._sort_column = column
        self._sort_order = order
        self.set_rows(self.rows)

    @staticmethod
    def _cell_text(row, column):
        if column == 1:
            return row.endpoint.device
        if column == 2:
            return row.endpoint.label
        location = row.location
        if column == 3:
            return "Profile-wide" if location.mode in (None, shared_state.master_mode) else location.mode
        if row.path:
            return f"{location.label} › {row.path}"
        return "" if row.mapped else "Unmapped"

    def rowCount(self, parent=None):
        return 0 if parent is not None and parent.isValid() else len(self.rows)

    def columnCount(self, parent=None):
        return 0 if parent is not None and parent.isValid() else len(_HEADERS)

    def headerData(self, section, orientation, role=QtCore.Qt.ItemDataRole.DisplayRole):
        if orientation == QtCore.Qt.Orientation.Horizontal and role == QtCore.Qt.ItemDataRole.DisplayRole:
            return _HEADERS[section]
        return None

    def data(self, index, role=QtCore.Qt.ItemDataRole.DisplayRole):
        if not index.isValid():
            return None
        row = self.rows[index.row()]
        column = index.column()
        if role == QtCore.Qt.ItemDataRole.ForegroundRole and index.row() % 2:
            return QtGui.QBrush(QtGui.QColorConstants.Black)
        if column == 0:
            if role == QtCore.Qt.ItemDataRole.DecorationRole:
                return self._eye
            if role in (QtCore.Qt.ItemDataRole.ToolTipRole, QtCore.Qt.ItemDataRole.AccessibleTextRole):
                return "Go to mapping"
            return None
        if role in (QtCore.Qt.ItemDataRole.DisplayRole, QtCore.Qt.ItemDataRole.ToolTipRole):
            return self._cell_text(row, column)
        return None


class MappingSearchDialog(QRememberDialog):
    """Index current bindings without blocking the event loop on a large profile."""

    visibility_changed = QtCore.Signal(bool)

    def __init__(self, navigate, parent=None):
        super().__init__("MappingSearchDialog", width=1080, height=640, parent=parent)
        self.setWindowTitle("Search Mappings")
        self._navigate = navigate
        self._profile = None
        self._index = []
        self._pending_rows = []
        self._batches = None
        self._keys = []
        self._device_key = ""
        self._message_id = ""
        self._listener = None
        self._refresh_timer = self._timer(120, self._begin_refresh)
        self._build_timer = self._timer(1, self._build_slice)
        self._filter_timer = self._timer(55, self._show_matches)

        layout = QtWidgets.QVBoxLayout(self)
        filters = QtWidgets.QGridLayout()
        layout.addLayout(filters)
        self._device = QDataComboBox(parent=self, auto_adjust=False)
        self._device.setEditable(True)
        self._device.setInsertPolicy(QtWidgets.QComboBox.InsertPolicy.NoInsert)
        self._device.lineEdit().setPlaceholderText("Any device or partial name")
        self._kind = QDataComboBox(parent=self)
        self._kind.addItem("Any", None)
        kinds = {**CONTROLS, InputType.OpenSoundControl: "OSC", InputType.Midi: "MIDI", InputType.Keyboard: "Keyboard"}
        for kind, label in kinds.items():
            self._kind.addItem(label, kind)
        self._control = QDoubleClickSpinBox()
        self._control.doubleClick.connect(lambda: self._control.setValue(0))
        self._control.setRange(0, 65535)
        self._control.setSpecialValueText("Any")
        self._text = QLineEdit(parent=self)
        self._text.setPlaceholderText("Partial OSC address, MIDI entry, or binding text")
        self._key_label = QDataLabel(parent=self)
        self._key_label.setTextFormat(QtCore.Qt.TextFormat.PlainText)
        clear_keys = self._clear_button("Keyboard keys", self._clear_keys)
        self._key_selection = getHContainer([self._key_label, clear_keys], right_stretch=False, widget_only=True)
        self._key_selection.hide()
        keyboard_picker = KeyboardInputWidget(lambda: self._keys, allow_mouse=False, parent=self)
        keyboard_picker.listen_button.hide()
        keyboard_picker.keys_selected.connect(self._set_keys)
        listen = Buttons.getListenWidget(label="Listen")
        listen.setToolTip("Capture a control or key. Choose OSC or MIDI in Type to listen for that protocol.")
        listen.clicked.connect(self._listen)
        clear = QDataPushButton("Clear Filters", parent=self, clicked=self._clear)
        fields = (
            ("Device", self._device, self._clear_device),
            ("Type", self._kind, lambda: self._kind.setCurrentIndex(0)),
            ("Control number", self._control, lambda: self._control.setValue(0)),
            ("Binding", self._text, self._clear_binding),
        )
        for column, (label, widget, clear_field) in enumerate(fields):
            title = QDataLabel(label, parent=self)
            title.setBuddy(widget)
            filters.addWidget(title, 0, column)
            field = getHContainer([(widget, 1), self._clear_button(label, clear_field)], right_stretch=False, widget_only=True)
            filters.addWidget(field, 1, column)
        filters.setColumnStretch(0, 2)
        filters.setColumnStretch(3, 3)
        capture = QtWidgets.QHBoxLayout()
        capture.addWidget(listen)
        capture.addWidget(keyboard_picker)
        capture.addWidget(self._key_selection)
        capture.addStretch()
        self._include_mapped = QDataCheckbox("Include mapped", value=True, parent=self)
        self._include_unmapped = QDataCheckbox(
            "Include unmapped",
            tooltip="Show inputs unused in every profile mode",
            parent=self,
        )
        for checkbox in (self._include_mapped, self._include_unmapped):
            checkbox.toggled.connect(self._schedule_filter)
            capture.addWidget(checkbox)
        capture.addWidget(clear)
        layout.addLayout(capture)

        colors = Color()
        self._inputs, input_section = self._section("Input bindings", colors.groupBoxGreenColor(), colors)
        self._outputs, output_section = self._section("Output bindings", colors.groupBoxGrayColor(), colors)
        splitter = QtWidgets.QSplitter(QtCore.Qt.Orientation.Vertical)
        splitter.addWidget(input_section)
        splitter.addWidget(output_section)
        splitter.setChildrenCollapsible(False)
        splitter.setSizes([240, 240])
        layout.addWidget(splitter, 1)
        footer = QtWidgets.QHBoxLayout()
        self._status = QDataLabel(parent=self)
        footer.addWidget(self._status, 1)
        close = QDataPushButton("Close", parent=self, clicked=self.close)
        footer.addWidget(close)
        layout.addLayout(footer)

        self._kind.currentIndexChanged.connect(self._kind_changed)
        self._control.valueChanged.connect(self._schedule_filter)
        self._text.textEdited.connect(self._text_edited)
        self._text.textChanged.connect(self._schedule_filter)
        self._device.lineEdit().textEdited.connect(self._device_edited)
        self._device.activated.connect(self._device_selected)

        events = event_handler.EventListener()
        for signal in (
            events.profile_loading_completed,
            events.profile_loaded,
            events.profile_unloaded,
            events.profile_changed,
            events.profile_modes_changed,
            events.device_initialized,
            events.maestro_devices_changed,
            events.profile_device_changed,
            events.profile_device_mapping_changed,
            events.device_mapping_changed,
            events.virtual_as_input_changed,
            events.input_deleted,
            events.all_inputs_deleted,
            events.container_delete,
            events.profile_mappings_changed,
            events.condition_changed,
            events.condition_added,
            events.condition_removed,
        ):
            signal.connect(self.request_refresh)
        events.profile_devices_remapped.connect(self._devices_remapped)
        self._kind_changed()

    def _clear_button(self, label, callback):
        button = QDataPushButton(
            parent=self,
            icon=qtawesome.icon("mdi.close", color=Color().normalColor()),
            tooltip=f"Clear {label.lower()}",
            width=24,
            height=24,
            icon_size=14,
            clicked=callback,
        )
        button.setAccessibleName(button.toolTip())
        button.setAutoDefault(False)
        return button

    def _section(self, title, accent, colors):
        section = QRoundedGroupBox(title, color=accent)
        table = QtWidgets.QTableView(section)
        table.setStyleSheet(
            "QTableView {"
            "border: none;"
            f"alternate-background-color: {colors.selectedBackgroundColor()};"
            f"selection-background-color: {colors.activeColor()};"
            "selection-color: black;"
            "}"
        )
        table.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectionBehavior.SelectRows)
        table.setAlternatingRowColors(True)
        table.setWordWrap(False)
        table.verticalHeader().hide()
        model = _Results(table)
        table.setModel(model)
        header = table.horizontalHeader()
        header.resizeSection(0, 52)
        header.resizeSection(1, 180)
        header.resizeSection(2, 210)
        header.resizeSection(3, 115)
        header.setStretchLastSection(True)
        header.setSectionsClickable(True)
        header.setSortIndicator(-1, QtCore.Qt.SortOrder.AscendingOrder)
        header.setSortIndicatorShown(True)

        def sort_column(column, order):
            if column > 0:
                model.sort(column, order)
            else:
                with QtCore.QSignalBlocker(header):
                    header.setSortIndicator(model._sort_column or -1, model._sort_order)

        header.sortIndicatorChanged.connect(sort_column)
        table.clicked.connect(lambda index: self._open_row(model, index) if index.column() == 0 else None)
        table.doubleClicked.connect(lambda index: self._open_row(model, index) if index.column() != 0 else None)
        open_selected = QtGui.QShortcut(QtGui.QKeySequence(QtCore.Qt.Key.Key_Return), table)
        open_selected.setKeys([QtGui.QKeySequence(key) for key in (QtCore.Qt.Key.Key_Return, QtCore.Qt.Key.Key_Enter)])
        open_selected.setContext(QtCore.Qt.ShortcutContext.WidgetWithChildrenShortcut)
        open_selected.activated.connect(lambda: self._open_row(model, table.currentIndex()))
        section.addWidget(table)
        return model, section

    def _timer(self, interval, callback):
        timer = QtCore.QTimer(self)
        timer.setSingleShot(True)
        timer.setInterval(interval)
        timer.timeout.connect(callback)
        return timer

    def showEvent(self, event):
        super().showEvent(event)
        self.request_refresh()
        self.visibility_changed.emit(True)

    def hideEvent(self, event):
        for timer in (self._refresh_timer, self._build_timer, self._filter_timer):
            timer.stop()
        self._batches = None
        self._pending_rows.clear()
        if self._listener is not None:
            self._listener.close()
        super().hideEvent(event)
        self.visibility_changed.emit(False)

    @QtCore.Slot()
    def request_refresh(self):
        if not util.is_ui_thread():
            util.InvokeUiMethod(self.request_refresh)
            return
        if self._profile is not shared_state.current_profile:
            self._profile = shared_state.current_profile
            self._index = []
            self._inputs.set_rows([])
            self._outputs.set_rows([])
        if self.isVisible():
            self._build_timer.stop()
            self._batches = None
            self._pending_rows.clear()
            self._refresh_timer.start()

    @QtCore.Slot(object)
    def _devices_remapped(self, replacements):
        target = replacements.get(self._device_key)
        if target is not None:
            self._device_key = util.normalize_guid(target.device_guid)
            self._device.setEditText(target.name)
        self._index = []
        self._inputs.set_rows([])
        self._outputs.set_rows([])
        self._update_devices()
        self.request_refresh()

    def _begin_refresh(self):
        profile = shared_state.current_profile
        self._profile = profile
        if profile is None or shared_state.profile_loading:
            self._index.clear()
            self._show_matches()
            return
        self._status.setText("Refreshing mappings…")
        collector = MappingCollector(profile, shared_state.master_mode)
        self._batches = iter(collector.batches())
        self._build_timer.start()

    def _build_slice(self):
        if self._batches is None or self._profile is not shared_state.current_profile or shared_state.profile_loading:
            return
        deadline = perf_counter() + 0.006
        try:
            while perf_counter() < deadline:
                self._pending_rows.extend(next(self._batches))
        except StopIteration:
            self._batches = None
            self._index, self._pending_rows = self._pending_rows, []
            self._update_devices()
            self._show_matches()
        except Exception:
            self._batches = None
            self._pending_rows.clear()
            self._status.setText("Could not refresh the profile mappings.")
            log.exception("Mapping search could not refresh the profile")
        else:
            self._build_timer.start()

    def _update_devices(self):
        text = self._device.currentText()
        devices = sorted(
            {(row.endpoint.device, row.endpoint.device_key) for row in self._index},
            key=lambda pair: (pair[0].casefold(), pair[1]),
        )
        counts = Counter(name for name, _ in devices)
        with QtCore.QSignalBlocker(self._device):
            self._device.clear()
            self._device.addItem("")
            for name, key in devices:
                self._device.addItem(f"{name} ({key})" if counts[name] > 1 and key else name, key)
            self._device.setEditText(text)

    def _schedule_filter(self):
        self._filter_timer.start()

    def _device_edited(self):
        self._device_key = ""
        self._schedule_filter()

    def _device_selected(self, index):
        self._device_key = self._device.itemData(index) or ""
        self._schedule_filter()

    def _text_edited(self):
        self._message_id = ""

    def _kind_changed(self):
        kind = self._kind.currentData()
        self._control.setEnabled(kind is None or kind in CONTROLS)
        self._schedule_filter()

    def _set_keys(self, keys):
        self._prepare_capture(InputType.Keyboard)
        self._keys = [key for key in keys if key is not None]
        self._key_label.setText(" + ".join(key.name for key in self._keys))
        self._key_selection.setVisible(bool(self._keys))
        self._schedule_filter()

    def _query(self):
        kind = self._kind.currentData()
        return MappingQuery(
            device=self._device.currentText().strip().casefold() if not self._device_key else "",
            device_key=self._device_key,
            kind=kind,
            control=self._control.value() if kind is None or kind in CONTROLS else 0,
            words=tuple(self._text.text().casefold().split()) if not self._message_id else (),
            keys=key_ids(self._keys),
            message_id=self._message_id,
        )

    def _show_matches(self):
        query = self._query()
        inputs, outputs = [], []
        include_mapped = self._include_mapped.isChecked()
        include_unmapped = self._include_unmapped.isChecked()
        for row in self._index:
            if row.output:
                if query.matches(row.endpoint):
                    outputs.append(row)
            elif (include_mapped if row.mapped else include_unmapped) and query.matches(row.endpoint):
                inputs.append(row)
        self._inputs.set_rows(inputs)
        self._outputs.set_rows(outputs)
        if self._batches is None:
            self._status.setText(f"{len(inputs)} input matches  •  {len(outputs)} output matches" if self._profile else "No profile loaded.")

    def _clear_device(self):
        self._device_key = ""
        self._device.setCurrentIndex(0)
        self._device.setEditText("")
        self._schedule_filter()

    def _clear_binding(self):
        self._message_id = ""
        self._text.clear()
        self._schedule_filter()

    def _clear_keys(self):
        self._keys.clear()
        self._key_label.clear()
        self._key_selection.hide()
        self._schedule_filter()

    def _clear(self):
        self._include_mapped.setChecked(True)
        self._include_unmapped.setChecked(False)
        self._clear_binding_filters()

    def _clear_binding_filters(self):
        self._clear_device()
        self._kind.setCurrentIndex(0)
        self._control.setValue(0)
        self._clear_binding()
        self._clear_keys()

    def _prepare_capture(self, kind):
        self._clear_binding_filters()
        self._kind.setCurrentIndex(self._kind.findData(kind))

    def _open_row(self, model, index):
        if not index.isValid() or index.row() >= model.rowCount() or self._profile is not shared_state.current_profile:
            return
        if shared_state.is_running:
            self._status.setText("Deactivate the profile to open a mapping.")
            return
        if not self._navigate(model.rows[index.row()]):
            self._status.setText("This mapping's device or mode is unavailable in the editor.")

    def _listen(self):
        if self._listener is not None:
            return
        kind = self._kind.currentData()
        if kind in (InputType.OpenSoundControl, InputType.Midi):
            config = Configuration()
            enabled = config.startup_osc_enabled if kind == InputType.OpenSoundControl else config.startup_midi_enabled
            if not enabled:
                self._status.setText("Enable OSC or MIDI in Options to listen for this input.")
                return
            listener = _MessageListener(kind, self)
            listener.captured.connect(self._message_captured)
            listener.finished.connect(self._listener_closed)
            self._listener = listener
            listener.setAttribute(QtCore.Qt.WidgetAttribute.WA_DeleteOnClose)
            listener.open()
        else:
            types = [kind] if kind in (*CONTROLS, InputType.Keyboard) else [*CONTROLS, InputType.Keyboard]
            listener = InputListenerWidget(types, parent=self)
            listener.setAttribute(QtCore.Qt.WidgetAttribute.WA_DeleteOnClose)
            listener.item_selected.connect(self._control_captured)
            listener.closed.connect(self._listener_closed)
            self._listener = listener
            util.centerDialog(listener, 380, 150, parent=self)
            listener.show()

    def _listener_closed(self):
        self._listener = None

    def _control_captured(self, selection):
        if isinstance(selection, list):
            self._set_keys(selection)
            return
        self._prepare_capture(selection.event_type)
        self._device_key = util.normalize_guid(selection.device_guid)
        summary = joystick_handling.getDevice(selection.device_guid)
        self._device.setEditText(summary.name if summary else str(selection.device_guid))
        self._control.setValue(selection.identifier)
        self._schedule_filter()

    def _message_captured(self, kind, label, message_id):
        self._prepare_capture(kind)
        self._text.setText(label)
        self._message_id = message_id
        self._schedule_filter()


class _MessageListener(QtWidgets.QDialog):
    """Use the existing OSC and MIDI receivers to capture an unbound message."""

    captured = QtCore.Signal(object, str, object)

    def __init__(self, kind, parent):
        super().__init__(parent)
        self._kind = kind
        self.setWindowTitle("Listen for Input")
        layout = QtWidgets.QVBoxLayout(self)
        label = "OSC" if kind == InputType.OpenSoundControl else "MIDI"
        layout.addWidget(QDataLabel(f"Waiting for a {label} message…", parent=self))
        buttons = QDataDialogButtonBox(QtWidgets.QDialogButtonBox.StandardButton.Cancel, parent=self)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self.finished.connect(self._unhook)

        if kind == InputType.OpenSoundControl:
            from gremlin.ui.osc_device import OscInterface

            self._interface = OscInterface()
            self._signal = self._interface.osc_message
            self._slot = self._osc
            self._started_here = not self._interface.started
        else:
            from gremlin.ui.midi_device import MidiInterface

            self._interface = MidiInterface()
            self._signal = self._interface.midi_message
            self._slot = self._midi
            self._started_here = not self._interface.started
        self._signal.connect(self._slot, QtCore.Qt.ConnectionType.QueuedConnection)
        if self._started_here:
            self._interface.start()

    @QtCore.Slot(str, object)
    def _osc(self, address, _args):
        if address and address != "/noop" and self.isVisible():
            self.captured.emit(self._kind, address, address.casefold())
            self.accept()

    @QtCore.Slot(str, int, object, object)
    def _midi(self, port, _index, _key, message):
        if self.isVisible():
            self.captured.emit(self._kind, f"{port} / {message}", midi_identity(port, message))
            self.accept()

    def _unhook(self):
        self._signal.disconnect(self._slot)
        if self._started_here and not shared_state.is_running:
            self._interface.stop()
