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

"""Edit and share a custom gauge before applying it to an overlay page."""

from __future__ import annotations

from copy import deepcopy
from pathlib import Path

from PySide6 import QtCore, QtGui, QtWidgets

import gremlin.joystick_handling as joystick
from gremlin.ui.ui_common import (
    Buttons,
    QDataCheckbox,
    QDataComboBox,
    QDataPushButton,
    QDataTab,
    QDoubleClickSpinBox,
    QInfoBox,
    QLineEdit,
    QWrapableLabel,
)

from .bindings import overlay_device_label, overlay_physical_devices, overlay_virtual_devices, read_gauge_input
from .gauges import (
    CLOCK_SOURCES,
    GAUGE_EXAMPLES,
    GAUGE_LAYERS,
    NEEDLE_LIMIT,
    NEEDLE_TYPES,
    default_needle,
    example_gauge,
    gauge_values,
    generated_major_ticks,
    normalize_gauge,
    paint_gauge,
    parse_tick_marks,
)
from .images import image_intrinsic_size, overlay_images_dir
from .inspector import ColorButton
from .model import default_page, new_widget
from .overlay_package import PackageImport, export_gauge_package, read_package, review_import
from .package_media import collect_media, install_media

GAUGE_PACKAGE_SUFFIX = ".gexgauge"
GAUGE_PACKAGE_FILTER = f"GEX gauge package (*{GAUGE_PACKAGE_SUFFIX})"
_IMAGE_FILTER = "Gauge artwork (*.png *.svg)"
_SOURCES = (
    ("Fixed value", "fixed"),
    ("Physical axis", "physical"),
    ("Virtual axis", "vjoy"),
    ("OSC", "osc"),
    ("Telemetry", "telemetry"),
    ("Custom module", "custom"),
    *((label, key) for key, label in CLOCK_SOURCES.items()),
)
_DIAL_FIELDS = (
    ("scale_min", "Scale start", -1e9, 1e9),
    ("scale_max", "Scale end", -1e9, 1e9),
    ("start", "First tick angle", -3600, 3600),
    ("end", "Last tick angle", -3600, 3600),
    ("travel_start", "Travel start", 0, 100),
    ("travel_end", "Travel end", 0, 100),
    ("divisions", "Major divisions", 1, 60),
    ("minor_ticks", "Minor ticks per division", 0, 12),
)
_DEFAULT_LAYOUT_SIZES = {"dial": (220, 220), "horizontal": (360, 140), "vertical": (140, 360)}
_NEEDLE_FIELDS = (
    ("anchor_x", "Anchor X", 0, 100, "%"),
    ("anchor_y", "Anchor Y", 0, 100, "%"),
    ("length", "Needle length", 0, 100, "%"),
    ("width", "Needle width", 1, 24, ""),
    ("input_min", "Input minimum", -1e9, 1e9, ""),
    ("input_max", "Input maximum", -1e9, 1e9, ""),
    ("angle_min", "Angle at minimum", -3600, 3600, "°"),
    ("angle_max", "Angle at maximum", -3600, 3600, "°"),
    ("preview", "Fixed or fallback value", -1e9, 1e9, ""),
)


class _GaugePreview(QtWidgets.QWidget):
    def __init__(self, designer):
        super().__init__(designer)
        self.designer = designer
        self.setMinimumSize(245, 245)
        self.setAccessibleName("Gauge preview")

    def paintEvent(self, event):
        gauge = self.designer.gauge
        width, height = self.designer.result_size
        scale = min((self.width() - 20) / width, (self.height() - 20) / height)
        width, height = width * scale, height * scale
        item = {
            "x": (self.width() - width) / 2,
            "y": (self.height() - height) / 2,
            "w": width,
            "h": height,
            "style": {"gauge": gauge},
        }
        values = gauge_values(gauge, read_gauge_input) if self.designer.live_preview.isChecked() else None
        painter = QtGui.QPainter(self)
        try:
            painter.fillRect(self.rect(), self.palette().brush(QtGui.QPalette.ColorRole.Base))
            paint_gauge(painter, item, values)
        finally:
            painter.end()


class GaugeDesigner(QtWidgets.QDialog):
    def __init__(self, scene, item=None, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Custom Gauge Designer")
        self.resize(800, 660)
        self._scene = scene
        self._item = deepcopy(item) if item is not None else new_widget("custom_gauge")
        self.result_size = (max(1, self._item["w"]), max(1, self._item["h"]))
        self.gauge = normalize_gauge(self._item["style"]["gauge"])
        self._layout_sizes = {self.gauge["layout"]: self.result_size}
        self._artwork = {}
        self._dial_controls = {}

        root = QtWidgets.QVBoxLayout(self)
        tools = QtWidgets.QHBoxLayout()
        self._examples = QDataComboBox(auto_adjust=False)
        self._examples.setAccessibleName("Gauge examples")
        self._examples.addItems(GAUGE_EXAMPLES)
        tools.addWidget(self._examples, 1)
        tools.addWidget(QDataPushButton("Load example", clicked=self._load_example))
        import_button = Buttons.getFolderWidget(
            label="Import package…", no_keyboard=False, width=None, height=None,
        )
        import_button.clicked.connect(self._import_package)
        tools.addWidget(import_button)
        save_button = Buttons.getSaveWidget(
            label="Save package…", no_keyboard=False, width=None, height=None,
        )
        save_button.clicked.connect(self._save_package)
        tools.addWidget(save_button)
        root.addLayout(tools)

        body = QtWidgets.QHBoxLayout()
        self._tabs = QDataTab()
        self._tabs.addTab(self._face_tab(), "Face and artwork")
        self._ticks_tab = self._tick_tab()
        self._tabs.addTab(self._ticks_tab, "Tick marks")
        self._tabs.addTab(self._needles_tab(), "Needles")
        body.addWidget(self._tabs, 3)
        preview_column = QtWidgets.QVBoxLayout()
        self._preview = _GaugePreview(self)
        self.live_preview = QDataCheckbox(
            "Preview live inputs",
            tooltip="Use the current input values. Unbound needles use their fallback value.",
        )
        self.live_preview.toggled.connect(self._toggle_preview)
        preview_column.addWidget(self._preview, 1)
        preview_column.addWidget(self.live_preview)
        body.addLayout(preview_column, 2)
        root.addLayout(body, 1)

        buttons = QtWidgets.QDialogButtonBox(
            QtWidgets.QDialogButtonBox.StandardButton.Ok | QtWidgets.QDialogButtonBox.StandardButton.Cancel
        )
        buttons.button(QtWidgets.QDialogButtonBox.StandardButton.Ok).setText("Add gauge" if item is None else "Apply")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        root.addWidget(buttons)
        self._preview_timer = QtCore.QTimer(self)
        self._preview_timer.setInterval(100)
        self._preview_timer.timeout.connect(self._preview.update)
        self.finished.connect(self._preview_timer.stop)
        self._load_fields(self._item["name"])

    @staticmethod
    def _scroll(widget):
        scroll = QtWidgets.QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(widget)
        return scroll

    def _face_tab(self):
        fields = QtWidgets.QWidget()
        form = QtWidgets.QFormLayout(fields)
        self._name = QLineEdit()
        form.addRow("Widget name", self._name)
        self._layout_picker = QDataComboBox(source=[
            ("Round dial", "dial"),
            ("Rectangular — horizontal", "horizontal"),
            ("Rectangular — vertical", "vertical"),
        ], auto_adjust=False)
        self._layout_picker.currentIndexChanged.connect(self._change_layout)
        form.addRow("Gauge layout", self._layout_picker)
        note = QInfoBox(
            "Use matching dimensions for all artwork. Keep the bezel opening transparent, "
            "and use the cover panels to mask selected areas above the needles."
        )
        form.addRow(note)
        for key, label in GAUGE_LAYERS:
            row = QtWidgets.QWidget()
            buttons = QtWidgets.QHBoxLayout(row)
            buttons.setContentsMargins(0, 0, 0, 0)
            path = QLineEdit(readonly=True)
            path.setAccessibleName(label + " image")
            self._artwork[key] = path
            buttons.addWidget(path, 1)
            browse = Buttons.getFolderWidget(
                label="Browse…", tooltip=f"Choose the {label.lower()} image", no_keyboard=False,
                width=None, height=None,
            )
            browse.clicked.connect(lambda _checked=False, field=key: self._browse_artwork(field))
            buttons.addWidget(browse)
            buttons.addWidget(QDataPushButton(
                "Clear", tooltip=f"Clear the {label.lower()} image",
                clicked=lambda _checked=False, field=key: self._set_artwork(field, ""),
            ))
            form.addRow(label, row)
        for key, label in (("caption", "Dial caption"), ("units", "Units")):
            text = QLineEdit()
            self._dial_controls[key] = text
            text.textChanged.connect(lambda value, field=key: self._set_dial(field, value))
            form.addRow(label, text)
        legend = QDataCheckbox("Show needle names (first four)")
        legend.toggled.connect(lambda value: self._set_dial("legend", value))
        self._dial_controls["legend"] = legend
        form.addRow(legend)
        return self._scroll(fields)

    def _tick_tab(self):
        fields = QtWidgets.QWidget()
        form = QtWidgets.QFormLayout(fields)
        self._tick_form = form
        note = QInfoBox("Generated marks appear when there is no tick plate image.")
        form.addRow(note)
        for key, label, low, high in _DIAL_FIELDS:
            integer_field = key in ("divisions", "minor_ticks")
            spin = QDoubleClickSpinBox() if integer_field else QtWidgets.QDoubleSpinBox()
            spin.setRange(low, high)
            spin.setKeyboardTracking(False)
            if not integer_field:
                spin.setDecimals(4)
            if key in ("start", "end"):
                spin.setSuffix("°")
            elif key in ("travel_start", "travel_end"):
                spin.setSuffix("%")
                spin.setToolTip("Position along the gauge, measured from the left or bottom edge.")
            self._dial_controls[key] = spin
            spin.valueChanged.connect(lambda value, field=key: self._set_dial(field, value))
            form.addRow(label, spin)

        labels = QDataCheckbox("Show major tick labels")
        labels.toggled.connect(lambda value: self._set_dial("show_tick_labels", value))
        self._dial_controls["show_tick_labels"] = labels
        form.addRow(labels)

        self._custom_ticks = QDataCheckbox("Use custom major ticks")
        self._custom_ticks.toggled.connect(self._on_tick_mode_changed)
        form.addRow(self._custom_ticks)

        self._custom_tick_fields = QtWidgets.QWidget()
        layout = QtWidgets.QVBoxLayout(self._custom_tick_fields)
        layout.setContentsMargins(0, 0, 0, 0)
        instructions = QWrapableLabel(
            "Enter one value per line, with an optional label after |. "
            "Leave the text after | empty to hide that tick’s label."
        )
        instructions.setWordWrap(True)
        layout.addWidget(instructions)
        self._tick_text = QtWidgets.QPlainTextEdit()
        self._tick_text.setAccessibleName("Custom major ticks")
        self._tick_text.setPlaceholderText("0 | OFF\n25 | LOW\n75 | HIGH")
        self._tick_text.setMinimumHeight(105)
        self._tick_text.textChanged.connect(self._update_tick_marks)
        layout.addWidget(self._tick_text)
        layout.addWidget(QDataPushButton("Fill from range", clicked=self._seed_tick_marks))
        self._tick_error = QWrapableLabel()
        self._tick_error.setWordWrap(True)
        layout.addWidget(self._tick_error)
        form.addRow(self._custom_tick_fields)
        return self._scroll(fields)

    def _seed_tick_marks(self):
        self._tick_text.setPlainText(self._format_tick_marks(generated_major_ticks(self.gauge)))

    @staticmethod
    def _format_tick_marks(marks):
        return "\n".join(f"{mark['value']!r} | {mark['label']}" for mark in marks)

    def _on_tick_mode_changed(self, enabled):
        self._custom_tick_fields.setVisible(enabled)
        self._dial_controls["divisions"].setEnabled(not enabled)
        if enabled and not self._tick_text.toPlainText().strip():
            self._seed_tick_marks()
        self._update_tick_marks()

    def _update_tick_marks(self):
        if not self._custom_ticks.isChecked():
            self.gauge["tick_marks"] = None
        else:
            try:
                marks = parse_tick_marks(self._tick_text.toPlainText())
                low, high = sorted((self.gauge["scale_min"], self.gauge["scale_max"]))
                if low == high or any(not low <= mark["value"] <= high for mark in marks):
                    raise ValueError("Use distinct scale endpoints and keep each tick within the scale range.")
            except ValueError as err:
                self._tick_error.setText(str(err))
                self._tick_error.show()
                return False
            self.gauge["tick_marks"] = marks
        self._tick_error.hide()
        self._preview.update()
        return True

    def _needles_tab(self):
        tab = QtWidgets.QWidget()
        layout = QtWidgets.QVBoxLayout(tab)
        self._needle_list = QtWidgets.QListWidget()
        self._needle_list.setAccessibleName("Gauge needles")
        self._needle_list.setFixedHeight(100)
        self._needle_list.currentRowChanged.connect(self._show_needle)
        layout.addWidget(self._needle_list)

        actions = QtWidgets.QHBoxLayout()
        self._add_button = Buttons.getAddWidget(
            label="Add needle", tooltip="Add a needle", no_keyboard=False,
        )
        self._remove_button = Buttons.getDeleteWidget(
            label="Remove needle", tooltip="Remove the selected needle", no_keyboard=False,
        )
        self._add_button.clicked.connect(self._add_needle)
        self._remove_button.clicked.connect(self._remove_needle)
        actions.addWidget(self._add_button)
        actions.addWidget(self._remove_button)
        actions.addStretch()
        layout.addLayout(actions)
        self._needle_scroll = QtWidgets.QScrollArea()
        self._needle_scroll.setWidgetResizable(True)
        layout.addWidget(self._needle_scroll)
        return tab

    def _load_fields(self, name):
        self._name.setText(name)
        with QtCore.QSignalBlocker(self._layout_picker):
            self._layout_picker.setCurrentIndex(self._layout_picker.findData(self.gauge["layout"]))
        self._update_tick_layout()
        for key, path in self._artwork.items():
            self._display_artwork(path, self.gauge[key])
        for key, field in self._dial_controls.items():
            with QtCore.QSignalBlocker(field):
                if isinstance(field, QtWidgets.QLineEdit):
                    field.setText(self.gauge[key])
                elif isinstance(field, QtWidgets.QCheckBox):
                    field.setChecked(self.gauge[key])
                else:
                    field.setValue(self.gauge[key])
        marks = self.gauge["tick_marks"]
        with QtCore.QSignalBlocker(self._custom_ticks), QtCore.QSignalBlocker(self._tick_text):
            self._custom_ticks.setChecked(marks is not None)
            self._tick_text.setPlainText(self._format_tick_marks(marks or []))
        self._custom_tick_fields.setVisible(marks is not None)
        self._dial_controls["divisions"].setEnabled(marks is None)
        self._tick_error.hide()
        self._refresh_needles()
        self._preview.update()

    @staticmethod
    def _display_artwork(field, path):
        field.setText(Path(path).name if path else "")
        field.setPlaceholderText("Built-in artwork")
        field.setToolTip(path or "Using the built-in artwork")

    def _set_artwork(self, key, path):
        self._display_artwork(self._artwork[key], path)
        self._set_dial(key, path)

    def _browse_artwork(self, key):
        path, _ = QtWidgets.QFileDialog.getOpenFileName(self, "Select gauge artwork", self.gauge[key], _IMAGE_FILTER)
        if not path:
            return
        if Path(path).suffix.lower() not in (".png", ".svg") or not image_intrinsic_size(path):
            QtWidgets.QMessageBox.warning(self, "Gauge artwork", "Choose a readable PNG or SVG image.")
            return
        self._set_artwork(key, path)

    def _set_dial(self, key, value):
        self.gauge[key] = value
        if key in ("scale_min", "scale_max"):
            self._update_tick_marks()
        self._preview.update()

    def _change_layout(self):
        layout = self._layout_picker.currentData()
        self._resize_for_layout(layout)
        self.gauge["layout"] = layout
        self._update_tick_layout()
        self._show_needle(self._needle_list.currentRow())
        self._preview.update()

    def _resize_for_layout(self, layout):
        current = self.gauge["layout"]
        if current != layout:
            self._layout_sizes[current] = self.result_size
            self.result_size = self._layout_sizes.get(layout, _DEFAULT_LAYOUT_SIZES[layout])

    def _update_tick_layout(self):
        dial = self.gauge["layout"] == "dial"
        for key in ("start", "end"):
            self._tick_form.setRowVisible(self._dial_controls[key], dial)
        for key in ("travel_start", "travel_end"):
            self._tick_form.setRowVisible(self._dial_controls[key], not dial)

    def _refresh_needles(self, row=0):
        with QtCore.QSignalBlocker(self._needle_list):
            self._needle_list.clear()
            self._needle_list.addItems([needle["name"] for needle in self.gauge["needles"]])
            self._needle_list.setCurrentRow(row)
        count = len(self.gauge["needles"])
        self._add_button.setEnabled(count < NEEDLE_LIMIT)
        self._remove_button.setEnabled(count > 1)
        self._show_needle(row)

    def _add_needle(self):
        index = len(self.gauge["needles"])
        if index < NEEDLE_LIMIT:
            self.gauge["needles"].append(default_needle(index))
            self._refresh_needles(index)
            self._preview.update()

    def _remove_needle(self):
        index = self._needle_list.currentRow()
        if index >= 0 and len(self.gauge["needles"]) > 1:
            self.gauge["needles"].pop(index)
            self._refresh_needles(min(index, len(self.gauge["needles"]) - 1))
            self._preview.update()

    def _show_needle(self, row):
        if row < 0:
            return
        previous = self._needle_scroll.takeWidget()
        if previous is not None:
            previous.deleteLater()
        needle = self.gauge["needles"][row]
        layout = self.gauge["layout"]
        linear = layout != "dial"
        panel = QtWidgets.QWidget()
        form = QtWidgets.QFormLayout(panel)
        name = QLineEdit(needle["name"])

        def rename(text):
            needle["name"] = text
            self._needle_list.item(row).setText(text)
            self._preview.update()

        name.textEdited.connect(rename)
        form.addRow("Name", name)
        shapes = QDataComboBox(auto_adjust=False)
        shapes.addItems(("Bar",) if linear else NEEDLE_TYPES)
        if not linear:
            shapes.setCurrentText(needle["shape"] if needle["shape"] in NEEDLE_TYPES else "Pointer")
        shapes.setEnabled(not linear)
        shapes.currentTextChanged.connect(lambda value: self._set_needle(needle, "shape", value))
        form.addRow("Needle type", shapes)
        color = ColorButton(needle["color"], preserve_transparent=False, allow_gradient=False)
        color.color_changed.connect(lambda value: self._set_needle(needle, "color", value))
        form.addRow("Color", color)

        source = QDataComboBox(auto_adjust=False)
        for label, key in _SOURCES:
            source.addItem(label, key)
        source.setCurrentIndex(source.findData(needle["binding"]["source"]))
        form.addRow("Input source", source)
        input_box = QtWidgets.QWidget()
        input_form = QtWidgets.QFormLayout(input_box)
        input_form.setContentsMargins(0, 0, 0, 0)
        form.addRow(input_box)
        self._input_fields(input_form, needle["binding"])

        movement = (
            "Bar needles travel along the chosen axis."
            if linear else "Angles start at 12 o’clock and increase clockwise."
        )
        help_text = QWrapableLabel(f"{movement} Joystick axes range from −1 to 1. OSC and telemetry use the received value.")
        help_text.setWordWrap(True)
        form.addRow(help_text)
        spins = {}
        for key, label, low, high, suffix in _NEEDLE_FIELDS:
            if linear:
                if key in ("angle_min", "angle_max", "anchor_x" if layout == "horizontal" else "anchor_y"):
                    continue
                label = {
                    "anchor_x": "Bar center X", "anchor_y": "Bar center Y",
                    "length": "Bar length", "width": "Bar thickness",
                }.get(key, label)
            spin = QtWidgets.QDoubleSpinBox()
            spin.setDecimals(4 if key in ("input_min", "input_max", "preview") else 1)
            spin.setRange(low, high)
            spin.setSuffix(suffix)
            spin.setKeyboardTracking(False)
            spin.setValue(needle[key])
            spin.valueChanged.connect(lambda value, field=key: self._set_needle(needle, field, value))
            spins[key] = spin
            form.addRow(label, spin)

        wrap = QDataCheckbox(
            "Repeat along the track" if linear else "Repeat around the dial", value=needle["wrap"],
            tooltip="Wrap values outside the input range.",
        )
        wrap.toggled.connect(lambda value: self._set_needle(needle, "wrap", value))
        form.addRow(wrap)

        def change_source(_):
            old = needle["binding"]["source"]
            current = source.currentData()
            needle["binding"]["source"] = current
            if current in CLOCK_SOURCES:
                spins["input_min"].setValue(0)
                spins["input_max"].setValue(12 if current == "clock_hour" else 60)
                if not linear:
                    spins["angle_min"].setValue(0)
                    spins["angle_max"].setValue(360)
            elif current in ("physical", "vjoy") and old not in ("physical", "vjoy"):
                spins["input_min"].setValue(-1)
                spins["input_max"].setValue(1)
            if {current, old} == {"physical", "vjoy"}:
                needle["binding"].update(device_guid="", device_name="", vjoy_id=0, input_id=0)
            while input_form.rowCount():
                input_form.removeRow(0)
            self._input_fields(input_form, needle["binding"])
            self._preview.update()

        source.currentIndexChanged.connect(change_source)
        self._needle_scroll.setWidget(panel)

    def _input_fields(self, form, binding):
        source = binding["source"]
        if source in ("osc", "telemetry", "custom"):
            from .inspector import add_message_binding_fields

            add_message_binding_fields(form, self, binding, source, binding.update, axis=True, native=True)
            return
        if source not in ("physical", "vjoy"):
            return
        devices = overlay_physical_devices("axis") if source == "physical" else overlay_virtual_devices("axis")
        device_box = QDataComboBox(auto_adjust=False)
        axis_box = QDataComboBox(auto_adjust=False)
        device_box.addItem("Unbound", None)
        saved_device = binding.get("device_guid", "")
        index = 0
        for device in devices:
            device_box.addItem(overlay_device_label(device), device)
            if str(device.device_guid).casefold() == saved_device.casefold():
                index = device_box.count() - 1
        if saved_device and not index:
            device_box.addItem(binding.get("device_name") or saved_device, None)
            index = device_box.count() - 1
        device_box.setCurrentIndex(index)
        form.addRow("Device", device_box)
        form.addRow("Axis", axis_box)

        def list_axes():
            device = device_box.currentData()
            axis_id = binding.get("input_id", 0)
            with QtCore.QSignalBlocker(axis_box):
                axis_box.clear()
                axis_box.addItem("Unbound", 0)
                if device is not None:
                    for axis in device.axis_index_list():
                        if axis > 0:
                            axis_box.addItem(device.get_axis_name(axis), axis)
                if axis_id and axis_box.findData(axis_id) < 0:
                    axis_box.addItem(f"Axis {axis_id} (unavailable)", axis_id)
                axis_box.setCurrentIndex(max(0, axis_box.findData(axis_id)))
                axis_box.setEnabled(device is not None)

        def change_device():
            device = device_box.currentData()
            key = joystick.virtual_device_key(device) if device is not None and source == "vjoy" else 0
            binding.update(
                device_guid=str(device.device_guid) if device is not None else "",
                device_name=overlay_device_label(device) if device is not None else "",
                vjoy_id=key if isinstance(key, int) else 0,
                input_id=0,
            )
            list_axes()

        list_axes()
        device_box.currentIndexChanged.connect(change_device)
        axis_box.currentIndexChanged.connect(lambda: binding.update(input_id=axis_box.currentData()))

    def _set_needle(self, needle, key, value):
        needle[key] = value
        self._preview.update()

    def _toggle_preview(self, enabled):
        if enabled:
            self._preview_timer.start()
        else:
            self._preview_timer.stop()
        self._preview.update()

    def _load_example(self):
        name = self._examples.currentText()
        gauge = example_gauge(name)
        self._resize_for_layout(gauge["layout"])
        self.gauge = gauge
        self._load_fields(name)

    def result_widget(self):
        item = deepcopy(self._item)
        item["name"] = self._name.text().strip() or "Custom Gauge"
        item["w"], item["h"] = self.result_size
        item["style"]["gauge"] = normalize_gauge(self.gauge)
        return item

    def _save_package(self):
        if not self._update_tick_marks():
            self._tabs.setCurrentWidget(self._ticks_tab)
            return
        item = self.result_widget()
        path, _ = QtWidgets.QFileDialog.getSaveFileName(self, "Save gauge package", "", GAUGE_PACKAGE_FILTER)
        if not path:
            return
        if not path.lower().endswith(GAUGE_PACKAGE_SUFFIX):
            path += GAUGE_PACKAGE_SUFFIX
        try:
            export_gauge_package(self._scene, item, path)
        except Exception as err:
            QtWidgets.QMessageBox.warning(self, "Gauge package", f"Could not save the gauge package.\n{err}")

    def _import_package(self):
        path, _ = QtWidgets.QFileDialog.getOpenFileName(self, "Import gauge package", "", GAUGE_PACKAGE_FILTER)
        if not path:
            return
        try:
            layout, assets = read_package(path)
            pages = layout["pages"]
            widgets = pages[0].get("widgets") if len(pages) == 1 else None
            if not isinstance(widgets, list) or len(widgets) != 1 or widgets[0].get("type") != "custom_gauge":
                raise ValueError("Choose a package containing one custom gauge.")
            plan = PackageImport(layout, assets)
            if plan.devices:
                reviewed = review_import(self, plan, gauge=True)
                if reviewed is None:
                    return
                choices, _, _ = reviewed
            else:
                choices = {}
            plan.resolve_devices(choices)
            if assets:
                install_media(layout, assets, Path(overlay_images_dir(self._scene)))
            item = widgets[0]
            size = (
                max(8, min(4000, int(item.get("w") or 220))),
                max(8, min(4000, int(item.get("h") or 220))),
            )
            self.gauge = normalize_gauge((item.get("style") or {}).get("gauge"))
            self.result_size = size
            self._load_fields(str(item.get("name") or "Custom Gauge"))
        except Exception as err:
            QtWidgets.QMessageBox.warning(self, "Gauge package", f"Could not import the gauge package.\n{err}")

    def accept(self):
        if not self._update_tick_marks():
            self._tabs.setCurrentWidget(self._ticks_tab)
            return
        if any(self.gauge[key] for key, _ in GAUGE_LAYERS):
            # Use the overlay package pipeline to retain linked SVG artwork when moving files into the profile.
            page = default_page()
            item = self.result_widget()
            page["widgets"] = [item]
            layout = {"pages": [page]}
            try:
                assets, _ = collect_media(layout, Path.cwd())
                if assets:
                    install_media(layout, assets, Path(overlay_images_dir(self._scene)))
            except Exception as err:
                QtWidgets.QMessageBox.warning(self, "Gauge artwork", f"Could not copy the artwork into the profile.\n{err}")
                return
            self.gauge = item["style"]["gauge"]
        super().accept()
