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

"""Editor for an Overlay/Web custom button or switch."""

import json
from copy import deepcopy
from pathlib import Path
from zipfile import BadZipFile

from PySide6 import QtCore, QtGui, QtWidgets

from .custom_button import (
    BUTTON_LAYERS,
    DEMO_BUTTONS,
    POSITION_KEYS,
    POSITION_LABELS,
    button_example,
    eject_button_design,
    iter_button_artwork,
    normalize_custom_button,
    paint_custom_button,
)
from .images import image_intrinsic_size, overlay_images_dir
from .model import COCKPIT_PRESETS, default_page, new_widget
from .overlay_package import PackageImport, read_package, review_import
from .package_media import collect_media, install_media
from gremlin.ui.ui_common import QDataDialogButtonBox


def _combo(entries, value):
    box = QtWidgets.QComboBox()
    for label, data in entries:
        box.addItem(label, data)
    box.setCurrentIndex(max(0, box.findData(value)))
    return box


class _ButtonPreview(QtWidgets.QWidget):
    def __init__(self, editor):
        super().__init__(editor)
        self.editor = editor
        self.setMinimumSize(230, 230)
        self.setAccessibleName("Button preview")

    def paintEvent(self, event):
        item = self.editor.result_widget()
        scale = min((self.width() - 24) / item["w"], (self.height() - 24) / item["h"])
        w, h = item["w"] * scale, item["h"] * scale
        item.update(x=(self.width() - w) / 2, y=(self.height() - h) / 2, w=w, h=h)
        painter = QtGui.QPainter(self)
        try:
            painter.fillRect(self.rect(), self.palette().brush(QtGui.QPalette.ColorRole.Base))
            paint_custom_button(painter, item, (self.editor.position, self.editor.preview_open.isChecked()))
        finally:
            painter.end()


class ButtonDesigner(QtWidgets.QDialog):
    def __init__(self, scene, item=None, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Button Designer")
        self.resize(850, 620)
        self.scene = scene
        self.item = deepcopy(item) if item is not None else new_widget("custom_button")
        self.design = normalize_custom_button(self.item["style"]["button_design"])

        root = QtWidgets.QVBoxLayout(self)
        tools = QtWidgets.QHBoxLayout()
        cockpit_examples = tuple(
            (title, key) for key, (title, kind, _, _) in COCKPIT_PRESETS.items() if kind == "custom_button"
        )
        self.examples = _combo((*DEMO_BUTTONS, *cockpit_examples), DEMO_BUTTONS[0][1])
        self.examples.setAccessibleName("Demo buttons")
        load = QtWidgets.QPushButton("Load example")
        load.clicked.connect(self._load_example)
        demo_file = QtWidgets.QPushButton("Load from overlay…")
        demo_file.clicked.connect(self._load_overlay)
        tools.addWidget(self.examples, 1)
        tools.addWidget(load)
        tools.addWidget(demo_file)
        root.addLayout(tools)

        body = QtWidgets.QHBoxLayout()
        self.tabs = QtWidgets.QTabWidget()
        self.general = QtWidgets.QFormLayout()
        self.appearance = QtWidgets.QFormLayout()
        self.positions = QtWidgets.QFormLayout()
        for title, form in (("Button", self.general), ("Shared artwork", self.appearance), ("Positions", self.positions)):
            panel = QtWidgets.QWidget()
            panel.setLayout(form)
            scroll = QtWidgets.QScrollArea()
            scroll.setWidgetResizable(True)
            scroll.setWidget(panel)
            self.tabs.addTab(scroll, title)
        body.addWidget(self.tabs, 3)
        preview_column = QtWidgets.QVBoxLayout()
        self.preview = _ButtonPreview(self)
        self.preview_open = QtWidgets.QCheckBox("Preview cover open")
        self.preview_open.toggled.connect(self.preview.update)
        preview_column.addWidget(self.preview, 1)
        preview_column.addWidget(self.preview_open)
        body.addLayout(preview_column, 2)
        root.addLayout(body, 1)

        buttons = QDataDialogButtonBox(QtWidgets.QDialogButtonBox.StandardButton.Ok |
                                             QtWidgets.QDialogButtonBox.StandardButton.Cancel)
        buttons.button(QtWidgets.QDialogButtonBox.StandardButton.Ok).setText("Apply" if item else "Add button")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        root.addWidget(buttons)
        self._load_fields()

    @staticmethod
    def _clear(form):
        while form.rowCount():
            form.removeRow(0)

    def _load_fields(self):
        self._clear(self.general)
        self._clear(self.appearance)
        self._clear(self.positions)
        self.position = self.design["default"]
        self.name = QtWidgets.QLineEdit(self.item["name"] or "Custom Button")
        self.name.textChanged.connect(lambda value: self.item.update(name=value))
        self.general.addRow("Name", self.name)
        count = _combo((("1 — Push button", 1), ("2 positions", 2), ("3 positions", 3)), self.design["count"])
        count.currentIndexChanged.connect(lambda: self._change_count(count.currentData()))
        self.general.addRow("Positions", count)
        orientation = _combo((("Vertical", "vertical"), ("Horizontal", "horizontal")), self.design["orientation"])
        orientation.currentIndexChanged.connect(lambda: self._change_orientation(orientation.currentData()))
        self.general.addRow("Layout", orientation)
        self._default_picker = _combo(self._position_entries(), self.design["default"])
        self._default_picker.setEnabled(self.design["count"] > 1)
        self._default_picker.currentIndexChanged.connect(self._change_default)
        self.general.addRow("Default position", self._default_picker)
        if self.design["template_style"].get("cockpit_toggle"):
            self._cockpit_finish_fields()
        guard = QtWidgets.QCheckBox("Enable protective cover")
        guard.setChecked(self.design["guard"])
        guard.toggled.connect(lambda value: self._set_guard("guard", value))
        self.start_open = QtWidgets.QCheckBox("Start with cover open")
        self.start_open.setChecked(self.design["start_open"])
        self.start_open.setEnabled(self.design["guard"])
        self.start_open.toggled.connect(lambda value: self._set_guard("start_open", value))
        self.general.addRow(guard)
        self.general.addRow(self.start_open)
        self._set_guard("guard", self.design["guard"])
        self.preview_open.setChecked(self.design["start_open"])
        for key, label in BUTTON_LAYERS:
            self._artwork_row(self.appearance, self.design, key, label, "No shared image")
        self.position_picker = _combo(self._position_entries(), self.position)
        self.position_picker.currentIndexChanged.connect(lambda: self._select_position(self.position_picker.currentData()))
        self.positions.addRow("Position", self.position_picker)
        self.position_fields = QtWidgets.QFormLayout()
        self.positions.addRow(self.position_fields)
        self._select_position(self.position)

    def _position_entries(self):
        return [(POSITION_LABELS[key], key) for key in POSITION_KEYS[self.design["count"]]]

    def _change_count(self, count):
        style = self.design["template_style"]
        options = {"template_style": {}}
        if style.get("cockpit_toggle") and count in (2, 3):
            options = {"template_style": style, "template": f"rocker_{count}way"}
        self.design = normalize_custom_button({**self.design, "count": count, "default": None, **options})
        self._load_fields()

    def _cockpit_finish_fields(self):
        style = self.design["template_style"]
        finish = _combo(
            (("Slim metal", "slim"), ("Wide metal", "wide"), ("Plastic cap", "plastic")),
            style["cockpit_toggle"],
        )
        ring = QtWidgets.QWidget(self)
        ring_layout = QtWidgets.QHBoxLayout(ring)
        ring_layout.setContentsMargins(0, 0, 0, 0)
        ring_color = self._cockpit_color_button("toggle_ring_color", "#bd352d", "Metal")
        plain_ring = QtWidgets.QPushButton("Plain metal")
        plain_ring.clicked.connect(lambda: self._set_cockpit_color("toggle_ring_color", "", ring_color, "Metal"))
        ring_layout.addWidget(ring_color)
        ring_layout.addWidget(plain_ring)
        cap_color = self._cockpit_color_button("toggle_cap_color", "#e8e1cb")

        def change_finish():
            style["cockpit_toggle"] = finish.currentData()
            cap_color.setEnabled(finish.currentData() == "plastic")
            self.preview.update()

        cap_color.setEnabled(finish.currentData() == "plastic")
        finish.currentIndexChanged.connect(change_finish)
        self.general.addRow("Handle finish", finish)
        self.general.addRow("Base ring color", ring)
        self.general.addRow("Plastic cap color", cap_color)

    def _cockpit_color_button(self, key, default, empty_label=None):
        button = QtWidgets.QPushButton(self)
        color = self.design["template_style"].get(key) or ("" if empty_label else default)
        self._set_cockpit_color(key, color, button, empty_label)

        def choose():
            current = self.design["template_style"].get(key) or default
            color = QtWidgets.QColorDialog.getColor(QtGui.QColor(current), self, "Select switch color")
            if color.isValid():
                self._set_cockpit_color(key, color.name(), button, empty_label)

        button.clicked.connect(choose)
        return button

    def _set_cockpit_color(self, key, color, button, empty_label):
        parsed = QtGui.QColor(color)
        self.design["template_style"][key] = parsed.name() if parsed.isValid() else ""
        button.setText(parsed.name().upper() if parsed.isValid() else empty_label or "Choose color")
        if parsed.isValid():
            swatch = QtGui.QPixmap(15, 15)
            swatch.fill(parsed)
            button.setIcon(QtGui.QIcon(swatch))
        else:
            button.setIcon(QtGui.QIcon())
        self.preview.update()

    def _change_orientation(self, orientation):
        if self.design["orientation"] != orientation and self.design["count"] > 1:
            self.item["w"], self.item["h"] = self.item["h"], self.item["w"]
        self.design["orientation"] = orientation
        self.preview.update()

    def _change_default(self):
        position = self._default_picker.currentData()
        self.design["default"] = position
        self.design["positions"][position]["spring"] = False
        self._select_position(self.position)

    def _set_guard(self, field, value):
        self.design[field] = value
        self.start_open.setEnabled(self.design["guard"])
        self.preview_open.setVisible(self.design["guard"])
        if field == "start_open":
            self.preview_open.setChecked(value)
        self.preview.update()

    def _select_position(self, key):
        self.position = key
        self._clear(self.position_fields)
        row = self.design["positions"][key]
        spring = QtWidgets.QCheckBox("Return to default when released")
        spring.setChecked(row["spring"])
        spring.setEnabled(key != self.design["default"])
        spring.toggled.connect(lambda value: row.update(spring=value))
        self.position_fields.addRow(spring)
        for field, label in BUTTON_LAYERS:
            self._artwork_row(self.position_fields, row, field, label, "Use shared image")
        self.preview.update()

    def _artwork_row(self, form, owner, key, label, placeholder):
        row = QtWidgets.QHBoxLayout()
        field = QtWidgets.QLineEdit(Path(owner[key]).name if owner[key] else "")
        field.setReadOnly(True)
        field.setPlaceholderText(placeholder)
        field.setAccessibleName(label + " image")
        field.setToolTip(owner[key])

        def set_image(path):
            owner[key] = path
            field.setText(Path(path).name if path else "")
            field.setToolTip(path)
            self.preview.update()

        def browse():
            path, _ = QtWidgets.QFileDialog.getOpenFileName(self, "Select button artwork", owner[key], "PNG or SVG (*.png *.svg)")
            if path and (Path(path).suffix.lower() not in (".png", ".svg") or not image_intrinsic_size(path)):
                QtWidgets.QMessageBox.warning(self, "Button artwork", "Choose a readable PNG or SVG image.")
            elif path:
                set_image(path)

        browse_button = QtWidgets.QPushButton("Browse…")
        browse_button.clicked.connect(browse)
        clear = QtWidgets.QPushButton("Clear")
        clear.clicked.connect(lambda: set_image(""))
        row.addWidget(field, 1)
        row.addWidget(browse_button)
        row.addWidget(clear)
        form.addRow(label, row)

    def _load_example(self):
        kind = self.examples.currentData()
        if kind == "eject":
            example = new_widget("custom_button")
            example.update(name=self.examples.currentText(), w=100, h=84)
            self._load_design(example, eject_button_design())
            return
        example = new_widget("rocker_2way" if kind == "guarded" else kind)
        example["name"] = self.examples.currentText()
        design = button_example(example)
        design["guard"] = kind == "guarded"
        self._load_design(example, design)

    def _load_design(self, example, design):
        self.item.update(name=example["name"], w=example["w"], h=example["h"])
        self.design = design
        self._load_fields()

    def _load_overlay(self):
        path, _ = QtWidgets.QFileDialog.getOpenFileName(self, "Load button from overlay", "", "Overlay files (*.gexoverlay *.json)")
        if not path:
            return
        try:
            if Path(path).suffix.casefold() == ".gexoverlay":
                layout, assets = read_package(path)
            else:
                data = json.loads(Path(path).read_text(encoding="utf-8-sig"))
                layout, assets = data.get("obs_overlay", data), {}
            options = []
            for page in layout.get("pages") or [layout]:
                for item in page.get("widgets", []):
                    design = button_example(item)
                    if design is not None:
                        options.append((page.get("name", "Overlay"), item, design))
            if not options:
                raise ValueError("This overlay has no push buttons or two- or three-position switches.")
            labels = [f"{page} / {item['name']}" for page, item, _ in options]
            if len(set(labels)) != len(labels):
                labels = [f"{index}. {label}" for index, label in enumerate(labels, 1)]
            answer, chosen = QtWidgets.QInputDialog.getItem(self, "Load button", "Button or switch", labels, 0, False)
            if not chosen:
                return
            _, item, design = options[labels.index(answer)]
            if Path(path).suffix.casefold() == ".gexoverlay":
                page = default_page()
                page["widgets"] = [{"type": "custom_button", "style": {"button_design": design}}]
                selected = {"pages": [page]}
                plan = PackageImport(selected, {})
                choices = {}
                if plan.devices:
                    review = review_import(self, plan, gauge=True)
                    if review is None:
                        return
                    choices = review[0]
                plan.resolve_devices(choices)
                artwork = {member: assets[member] for row, key in iter_button_artwork(design)
                           if (member := row[key]) in assets}
                if artwork:
                    install_media(selected, artwork, Path(overlay_images_dir(self.scene)))
            else:
                for row, key in iter_button_artwork(design):
                    if row[key].startswith("./"):
                        row[key] = (Path(path).parent / row[key][2:]).resolve().as_posix()
            self._load_design(item, design)
        except (BadZipFile, TypeError, KeyError, ValueError, OSError) as err:
            QtWidgets.QMessageBox.warning(self, "Load button", f"Could not load the demo button.\n{err}")

    def result_widget(self):
        item = deepcopy(self.item)
        item["name"] = item["name"].strip() or "Custom Button"
        item["style"]["button_design"] = normalize_custom_button(self.design)
        return item

    def accept(self):
        if any(iter_button_artwork(self.design)):
            page = default_page()
            item = self.result_widget()
            page["widgets"] = [item]
            layout = {"pages": [page]}
            try:
                assets, _ = collect_media(layout, Path.cwd())
                if assets:
                    install_media(layout, assets, Path(overlay_images_dir(self.scene)))
            except (ValueError, OSError) as err:
                QtWidgets.QMessageBox.warning(self, "Button artwork", f"Could not copy the artwork into the profile.\n{err}")
                return
            self.design = item["style"]["button_design"]
        super().accept()
