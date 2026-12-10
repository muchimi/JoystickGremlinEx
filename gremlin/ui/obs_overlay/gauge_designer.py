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
from time import monotonic

from PySide6 import QtCore, QtGui, QtWidgets

from gremlin.ui.ui_common import (
    QDataDialogButtonBox,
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

from .bindings import read_gauge_input
from .gauges import (
    GAUGE_EXAMPLES,
    GAUGE_LAYERS,
    NEEDLE_DETAIL_RANGES,
    NEEDLE_FRAME_MS,
    NEEDLE_LIMIT,
    NEEDLE_SPEED_RANGE,
    NEEDLE_TYPES,
    GaugeNeedleMotion,
    GaugeReading,
    default_needle,
    example_gauge,
    gauge_values,
    generated_major_ticks,
    iter_gauge_artwork,
    normalize_gauge,
    paint_gauge,
    parse_tick_marks,
)
from .images import image_intrinsic_size, overlay_images_dir
from .inspector import ColorButton
from .model import default_page, new_widget
from .overlay_package import PACKAGE_SUFFIX, PackageImport, export_gauge_package, read_package, review_import
from .package_media import collect_media, install_media

GAUGE_PACKAGE_SUFFIX = ".gexgauge"
GAUGE_PACKAGE_FILTER = f"GEX gauge package (*{GAUGE_PACKAGE_SUFFIX})"
GAUGE_IMPORT_FILTER = f"Gauge and Overlay/Web packages (*{GAUGE_PACKAGE_SUFFIX} *{PACKAGE_SUFFIX})"
_IMAGE_FILTER = "Gauge artwork (*.png *.svg)"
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
_NEEDLE_APPEARANCE_FIELDS = (
    ("anchor_x", "Anchor X", 0, 100, "%"),
    ("anchor_y", "Anchor Y", 0, 100, "%"),
    ("length", "Needle length", 0, 100, "%"),
    ("width", "Needle width", 1, 24, ""),
)
_NEEDLE_INPUT_FIELDS = (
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
        self.motion = GaugeNeedleMotion()
        self._live_values = None
        self._next_sample = 0.0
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
        values = None
        if self.designer.live_preview.isChecked():
            now = monotonic()
            first_sample = self.motion.layout is None
            if first_sample or now >= self._next_sample:
                self._live_values = gauge_values(gauge, read_gauge_input)
                self._next_sample = now + 0.033 if first_sample else max(now, self._next_sample + 0.033)
            self.motion.step(now)
            self.motion.set_target(gauge, self._live_values, now)
            values = GaugeReading(self._live_values, self.motion.positions)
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
            label="Import package…", tooltip="Load a custom gauge from a gauge or Overlay/Web package.",
            no_keyboard=False, width=None, height=None,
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

        buttons = QDataDialogButtonBox(
            QtWidgets.QDialogButtonBox.StandardButton.Ok | QtWidgets.QDialogButtonBox.StandardButton.Cancel
        )
        buttons.button(QtWidgets.QDialogButtonBox.StandardButton.Ok).setText("Add gauge" if item is None else "Apply")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        root.addWidget(buttons)
        self._preview_timer = QtCore.QTimer(self)
        self._preview_timer.setTimerType(QtCore.Qt.TimerType.PreciseTimer)
        self._preview_timer.setInterval(NEEDLE_FRAME_MS)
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
            row, self._artwork[key] = self._artwork_picker(
                label, "Built-in artwork", lambda field=key: self.gauge[field],
                lambda value, field=key: self._set_dial(field, value),
            )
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
        self._motion_form = QtWidgets.QFormLayout()
        self._smooth_motion = QDataCheckbox(
            "Smooth needle movement",
            tooltip="Animate all needles between readings. Clear to move instantly.",
        )
        self._smooth_motion.toggled.connect(self._change_motion)
        self._motion_form.addRow(self._smooth_motion)
        for key, label, suffix in (
            ("needle_rotation_speed", "Rotation speed", " °/s"),
            ("needle_travel_speed", "Travel speed", " %/s"),
        ):
            speed = QtWidgets.QDoubleSpinBox()
            speed.setRange(*NEEDLE_SPEED_RANGE)
            speed.setSuffix(suffix)
            speed.setKeyboardTracking(False)
            speed.valueChanged.connect(lambda value, field=key: self._set_dial(field, value))
            self._dial_controls[key] = speed
            self._motion_form.addRow(label, speed)
        layout.addLayout(self._motion_form)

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
        tabs = QDataTab()
        self._needle_appearance = self._scroll(QtWidgets.QWidget())
        self._needle_input = self._scroll(QtWidgets.QWidget())
        tabs.addTab(self._needle_appearance, "Appearance")
        tabs.addTab(self._needle_input, "Input and calibration")
        layout.addWidget(tabs)
        return tab

    def _load_fields(self, name):
        self._name.setText(name)
        with QtCore.QSignalBlocker(self._layout_picker):
            self._layout_picker.setCurrentIndex(self._layout_picker.findData(self.gauge["layout"]))
        with QtCore.QSignalBlocker(self._smooth_motion):
            self._smooth_motion.setChecked(self.gauge["needle_motion"] == "smooth")
        self._update_motion_fields()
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
        field.setToolTip(path or field.placeholderText())

    def _artwork_picker(self, label, placeholder, current_path, set_path):
        row = QtWidgets.QWidget()
        buttons = QtWidgets.QHBoxLayout(row)
        buttons.setContentsMargins(0, 0, 0, 0)
        field = QLineEdit(readonly=True)
        field.setAccessibleName(label + " image")
        field.setPlaceholderText(placeholder)
        self._display_artwork(field, current_path())
        buttons.addWidget(field, 1)

        def update(path):
            self._display_artwork(field, path)
            set_path(path)

        def browse_image():
            path, _ = QtWidgets.QFileDialog.getOpenFileName(self, "Select gauge artwork", current_path(), _IMAGE_FILTER)
            if not path:
                return
            if Path(path).suffix.lower() not in (".png", ".svg") or not image_intrinsic_size(path):
                QtWidgets.QMessageBox.warning(self, "Gauge artwork", "Choose a readable PNG or SVG image.")
                return
            update(path)

        browse = Buttons.getFolderWidget(
            label="Browse…", tooltip=f"Choose the {label.lower()} image", no_keyboard=False,
            width=None, height=None,
        )
        browse.clicked.connect(browse_image)
        buttons.addWidget(browse)
        buttons.addWidget(QDataPushButton(
            "Clear", tooltip=f"Clear the {label.lower()} image", clicked=lambda: update(""),
        ))
        return row, field

    def _set_dial(self, key, value):
        self.gauge[key] = value
        if key in ("scale_min", "scale_max"):
            self._update_tick_marks()
        self._preview.update()

    def _change_layout(self):
        layout = self._layout_picker.currentData()
        self._resize_for_layout(layout)
        self.gauge["layout"] = layout
        self._update_motion_fields()
        self._update_tick_layout()
        self._show_needle(self._needle_list.currentRow())
        self._preview.update()

    def _change_motion(self, enabled):
        self._set_dial("needle_motion", "smooth" if enabled else "instant")
        self._update_motion_fields()

    def _update_motion_fields(self):
        dial = self.gauge["layout"] == "dial"
        smooth = self.gauge["needle_motion"] == "smooth"
        for key, visible in (("needle_rotation_speed", dial), ("needle_travel_speed", not dial)):
            speed = self._dial_controls[key]
            self._motion_form.setRowVisible(speed, visible)
            speed.setEnabled(smooth)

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
        self._preview.motion = GaugeNeedleMotion()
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
        needle = self.gauge["needles"][row]
        layout = self.gauge["layout"]
        linear = layout != "dial"
        appearance_panel = QtWidgets.QWidget()
        appearance = QtWidgets.QFormLayout(appearance_panel)
        input_panel = QtWidgets.QWidget()
        form = QtWidgets.QFormLayout(input_panel)
        name = QLineEdit(needle["name"])

        def rename(text):
            needle["name"] = text
            self._needle_list.item(row).setText(text)
            self._preview.update()

        name.textEdited.connect(rename)
        appearance.addRow("Name", name)
        shapes = QDataComboBox(auto_adjust=False)
        shapes.addItems(("Bar", "Artwork") if linear else NEEDLE_TYPES)
        if shapes.findText(needle["shape"]) >= 0:
            shapes.setCurrentText(needle["shape"])
        appearance.addRow("Needle type", shapes)
        color = ColorButton(needle["color"], preserve_transparent=False, allow_gradient=False)
        color.color_changed.connect(lambda value: self._set_needle(needle, "color", value))
        appearance.addRow("Color", color)

        spins = {}

        def add_spin(fields, key, label, low, high, suffix="", color_key=None):
            spin = QtWidgets.QDoubleSpinBox()
            spin.setDecimals(4 if key in ("input_min", "input_max", "preview") else 1)
            spin.setRange(low, high)
            spin.setSuffix(suffix)
            spin.setKeyboardTracking(False)
            spin.setValue(needle[key])
            spin.valueChanged.connect(lambda value: self._set_needle(needle, key, value))
            spins[key] = spin
            if color_key is None:
                fields.addRow(label, spin)
                return spin
            color = ColorButton(needle[color_key], preserve_transparent=False, allow_gradient=False)
            color.setAccessibleName("Edge color" if key == "edge_width" else "Center line color")
            color.color_changed.connect(lambda value: self._set_needle(needle, color_key, value))
            spin.setAccessibleName(label)
            row = QtWidgets.QWidget()
            controls = QtWidgets.QHBoxLayout(row)
            controls.setContentsMargins(0, 0, 0, 0)
            controls.addWidget(spin, 1)
            controls.addWidget(color)
            fields.addRow(label, row)
            return row

        for key, label, low, high, suffix in _NEEDLE_APPEARANCE_FIELDS:
            if linear:
                if key == ("anchor_x" if layout == "horizontal" else "anchor_y"):
                    continue
                label = {
                    "anchor_x": "Bar center X", "anchor_y": "Bar center Y",
                    "length": "Bar length", "width": "Bar thickness",
                }[key]
            add_spin(appearance, key, label, low, high, suffix)
        artwork, _ = self._artwork_picker(
            "Needle artwork", "Choose a PNG or SVG",
            lambda: needle["image_path"], lambda path: self._set_needle(needle, "image_path", path),
        )
        appearance.addRow("Needle artwork", artwork)
        add_spin(appearance, "image_pivot_x", "Image pivot X", 0, 100, "%")
        add_spin(appearance, "image_pivot_y", "Image pivot Y", 0, 100, "%")
        spins["image_pivot_x"].setToolTip("Pivot position measured from the left edge of the image.")
        spins["image_pivot_y"].setToolTip("Pivot position measured from the top edge of the image.")

        detail_fields = []
        if not linear:
            for key, label, color_key in (
                ("edge_width", "Edge thickness", "edge_color"),
                ("center_line_width", "Center line thickness", "center_line_color"),
                ("hub_diameter", "Hub diameter", None),
            ):
                detail_fields.append(add_spin(appearance, key, label, *NEEDLE_DETAIL_RANGES[key], color_key=color_key))

        def update_appearance(shape):
            uses_image = shape == "Artwork"
            for field in (artwork, spins["image_pivot_x"], spins["image_pivot_y"]):
                appearance.setRowVisible(field, uses_image)
            for field in (color, spins["width"], *detail_fields):
                appearance.setRowVisible(field, not uses_image)
            length_label = appearance.labelForField(spins["length"])
            length_label.setText("Artwork size" if uses_image else ("Bar length" if linear else "Needle length"))

        def change_shape(shape):
            previous_defaults = default_needle(shape=needle["shape"])
            new_defaults = default_needle(shape=shape)
            self._set_needle(needle, "shape", shape)
            if not linear:
                for key in ("width", "hub_diameter"):
                    if needle[key] == previous_defaults[key]:
                        spins[key].setValue(new_defaults[key])
            update_appearance(shape)

        shapes.currentTextChanged.connect(change_shape)
        update_appearance(shapes.currentText())

        movement = (
            "Bar needles travel along the chosen axis."
            if linear else "Angles start at 12 o’clock and increase clockwise."
        )
        help_text = QWrapableLabel(f"{movement} Joystick axes range from −1 to 1. OSC and telemetry use the received value.")
        help_text.setWordWrap(True)
        form.addRow(help_text)
        for key, label, low, high, suffix in _NEEDLE_INPUT_FIELDS:
            if linear and key in ("angle_min", "angle_max"):
                continue
            add_spin(form, key, label, low, high, suffix)

        wrap = QDataCheckbox(
            "Repeat along the track" if linear else "Repeat around the dial", value=needle["wrap"],
            tooltip="Wrap values outside the input range.",
        )
        wrap.toggled.connect(lambda value: self._set_needle(needle, "wrap", value))
        form.addRow(wrap)

        self._needle_appearance.setWidget(appearance_panel)
        self._needle_input.setWidget(input_panel)

    def _set_needle(self, needle, key, value):
        needle[key] = value
        self._preview.update()

    def _toggle_preview(self, enabled):
        self._preview.motion = GaugeNeedleMotion()
        if enabled:
            self._preview_timer.start()
        else:
            self._preview_timer.stop()
        self._preview.update()

    def _load_example(self):
        name = self._examples.currentText()
        gauge = normalize_gauge(example_gauge(name))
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
        path, _ = QtWidgets.QFileDialog.getOpenFileName(self, "Import gauge from package", "", GAUGE_IMPORT_FILTER)
        if not path:
            return
        try:
            layout, assets = read_package(path)
            item = self._choose_package_gauge(layout)
            if item is None:
                return
            style = item.get("style")
            gauge = style.get("gauge") if isinstance(style, dict) else None
            if not isinstance(gauge, dict):
                gauge = {}
            # Import the gauge's artwork and needle bindings without bringing in the rest of the page.
            page = default_page()
            page["widgets"] = [{"type": "custom_gauge", "style": {"gauge": gauge}}]
            selection = {"pages": [page]}
            artwork = {member: assets[member] for owner, key in iter_gauge_artwork(gauge) if (member := owner[key]) in assets}
            plan = PackageImport(selection, artwork)
            if plan.devices:
                reviewed = review_import(self, plan, gauge=True)
                if reviewed is None:
                    return
                choices, _, _ = reviewed
            else:
                choices = {}
            plan.resolve_devices(choices)
            if artwork:
                install_media(selection, artwork, Path(overlay_images_dir(self._scene)))
            size = (
                max(8, min(4000, int(item.get("w") or 220))),
                max(8, min(4000, int(item.get("h") or 220))),
            )
            self.gauge = normalize_gauge(gauge)
            self.result_size = size
            self._load_fields(str(item.get("name") or "Custom Gauge"))
        except Exception as err:
            QtWidgets.QMessageBox.warning(self, "Gauge package", f"Could not import the gauge package.\n{err}")

    def _choose_package_gauge(self, layout):
        gauges = [
            (page.get("name") or "Page", item)
            for page in layout["pages"]
            for item in page.get("widgets") or ()
            if isinstance(item, dict) and item.get("type") == "custom_gauge"
        ]
        if not gauges:
            raise ValueError("Choose a package containing a Custom Gauge widget.")
        if len(gauges) == 1:
            return gauges[0][1]
        choices = [f"{page_name} / {item.get('name') or 'Custom Gauge'}" for page_name, item in gauges]
        if len(set(choices)) != len(choices):
            choices = [f"{number}. {label}" for number, label in enumerate(choices, 1)]
        choice, accepted = QtWidgets.QInputDialog.getItem(self, "Choose gauge", "Custom gauge", choices, 0, False)
        return gauges[choices.index(choice)][1] if accepted else None

    def accept(self):
        if not self._update_tick_marks():
            self._tabs.setCurrentWidget(self._ticks_tab)
            return
        if any(iter_gauge_artwork(self.gauge)):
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
