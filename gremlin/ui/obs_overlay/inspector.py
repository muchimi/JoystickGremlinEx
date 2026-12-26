# Copyright (C) 2026 EMCS (Gremlin Ex (GEX) contributions)
# Module created by Lolo350 for GremlinEx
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

from __future__ import annotations

import logging
import sys
import weakref
from typing import Any

from PySide6 import QtCore, QtGui, QtWidgets
from shiboken6 import Shiboken

import gremlin.event_handler
import gremlin.joystick_handling
import gremlin.keyboard
import gremlin.shared_state
import gremlin.types
import gremlin.ui.ui_common
import gremlin.ui.virtual_keyboard
import gremlin.util
from gremlin.input_types import InputType
from gremlin.ui.key_combination import KeyCombinationWidget
from gremlin.ui.ui_common import (
    QDataDialogButtonBox,
    Buttons,
    Color,
    QDataComboBox,
    QDataLineEdit,
    QDataPushButton,
    QDataRadioButtonGroup,
    QDelayWidget,
    QDoubleClickSpinBox,
    QFloatLineEdit,
    QWrapableLabel,
)


def button_callback(func, *args, **kwargs):
    """No-argument click, same shape as a joystick-condition Listen method.

    Values are stored when the button is created. The callback itself has no
    parameters, so the shared button handler calls it with none.
    """

    def _call():
        return func(*args, **kwargs)

    return _call


def loopback_output_selector(selector, device, input_type: InputType | None):
    """Attach navigation to a selector for profile-defined Loopback controls."""
    device_guid = gremlin.shared_state.loopback_tab_guid
    if device is None or device.device_guid != device_guid:
        return selector
    if input_type not in (InputType.JoystickAxis, InputType.JoystickButton, InputType.JoystickHat):
        return selector

    def selected_output():
        loopback = gremlin.joystick_handling.active_loopback()
        input_id = selector.currentData()
        if loopback is not None and input_id in loopback.controls.get(input_type, {}):
            return input_id
        return None

    def jump():
        input_id = selected_output()
        ui = gremlin.shared_state.ui
        if input_id is None or ui is None or gremlin.shared_state.is_running or ui.getTabIndexForDevice(device_guid) < 0:
            return
        gremlin.event_handler.EventListener().select_input.emit(
            device_guid, input_type, input_id, True, True, False, {"reveal_input": True}
        )
        if selector.window() is not ui:
            ui.raise_()
            ui.activateWindow()

    button = QDataPushButton(
        "Go to Output",
        tooltip="Open this control on the Loopback tab while the profile is inactive",
        clicked=jump,
        enabled=selected_output() is not None,
    )
    selector.currentIndexChanged.connect(lambda: button.setEnabled(selected_output() is not None))
    return getHContainer([selector, button], widget_only=True)


from gremlin.ui.ui_common import (
    InputListenerWidget,
    QDataCheckbox,
    QIconPushButton,
    getHContainer,
)

from .bindings import (
    find_overlay_state,
    overlay_button_choices,
    overlay_device_label,
    overlay_mode_combo_fields,
    overlay_physical_devices,
    overlay_state_combo_fields,
    overlay_virtual_device,
    overlay_virtual_devices,
    overlay_virtual_key,
    populate_overlay_mode_combo,
    populate_overlay_state_combo,
    resolve_overlay_mode,
    widget_has_input_bindings,
    widget_needs_xy,
    widget_needs_xyz,
)
from .model import (
    DEFAULT_ANNUNCIATOR_LENS,
    ANNUNCIATOR_BUTTON_MODES,
    ANNUNCIATOR_COLORS,
    ANNUNCIATOR_LENSES,
    AXIS_CONDITION_KINDS,
    AXIS_CONDITION_OPERATORS,
    BUTTON_WIDGET_TYPES,
    DEFAULT_GUIDE_COLOR,
    DEFAULT_SIZES,
    GPS_BUTTON_COLOR_PRESETS,
    GRAPH_SERIES_COLORS,
    KNOB_RING_COLOR_PRESETS,
    LED_COLOR_PRESETS,
    LED_VARIANTS,
    MESSAGE_INPUT_SOURCES,
    NO_CORNER_RADIUS_TYPES,
    NO_DEADZONE_WIDGET_TYPES,
    OUTER_ROTARY_SELECTORS,
    PUSH_BUTTON_COLOR_PRESETS,
    PUSH_BUTTON_INDICATOR_STYLES,
    ROCKER_WIDGET_TYPES,
    ROTARY_WIDGET_TYPES,
    RUNTIME_BINDING_ACTIONS,
    RUNTIME_BINDING_LABELS,
    SELECTOR_KNOB_TYPES,
    STATUS_PUSH_BUTTON_TYPES,
    SWITCH_POSITION_TITLES,
    TAPE_WIDGET_TYPES,
    VALUE_INPUT_SOURCES,
    WIDGET_STATE_BINDINGS,
    WS_DEVICE_PRESETS,
    OverlayScene,
    SVG_CONTROL_TYPES,
    annunciator_button_mode,
    canonical_widget_type,
    default_graph_series,
    default_ocr_rule,
    default_stat_entry,
    default_style,
    default_toggle_binding,
    default_visibility,
    default_visibility_condition,
    deserialize_overlay_key,
    is_onscreen_mode,
    is_websocket_mode,
    led_input_slots,
    led_is_vertical,
    led_lamp_slots,
    normalize_axis_threshold,
    normalize_graph_series,
    normalize_ocr_arm_mode,
    normalize_ocr_arm_pulse_spacing_ms,
    normalize_ocr_arm_pulses,
    normalize_ocr_base,
    normalize_ocr_border_style,
    normalize_ocr_capture,
    normalize_ocr_confidence,
    normalize_ocr_engine,
    normalize_ocr_match,
    normalize_ocr_miss_tolerance,
    normalize_ocr_region,
    normalize_ocr_rules,
    normalize_overlay_keys,
    normalize_paddle_direction,
    normalize_runtime_bindings,
    normalize_series_range_mode,
    normalize_stat_series,
    normalize_switch_appearance,
    normalize_toggle_binding,
    normalize_visibility,
    normalize_visibility_variable_test,
    normalize_ws_device_preset,
    normalize_ws_fit_mode,
    ocr_border_is_enabled,
    ocr_rule_input_id,
    overlay_variable_name,
    overlay_variable_token,
    push_button_indicator,
    selector_labels,
    serialize_overlay_key,
    split_ocr_texts,
    switch_channel,
    switch_positions,
    widget_display_name,
    widget_is_switch,
    ws_preset_size,
)
from .mouse_track import normalize_mouse_mode
from .overlay_window import apply_onscreen_geometry, list_overlay_screens, resolve_overlay_screen
from .palettes import (
    BUILTIN_IDS,
    COLOR_KEYS,
    add_palette,
    delete_palette,
    extract_colors,
    list_builtin_palettes,
    list_user_palettes,
    palette_type,
    update_palette,
)
from .qt_guard import alive, later, on_ui
from .segments import MAX_CELLS, MIN_CELLS, segment_count, segment_decimals, segment_min_digits
from .shapes import (
    button_uses_shape_path,
    custom_shape,
    default_shape_points,
    is_custom_kind,
    normalize_shape_kind,
    shape_kind_choices,
    shape_kind_tooltip,
)
from .visibility_logic import assign_condition_letters, effective_visibility_expression
from .visibility_preview import BooleanOperatorsDialog, VisibilityPreviewDialog
from .widgets import (
    _shadow_offset_xy,
    apply_group_rotation_delta,
    border_is_enabled,
    canvas_fill_color,
    effective_font_size,
    qcolor,
    resolve_font_shadow,
    resolve_widget_shadow,
    widget_rotated_bounds,
    widget_rotation_deg,
)

CANVAS_TOGGLE_ID = "__canvas_toggle__"
CANVAS_RUNTIME_PREFIX = "__canvas_runtime__:"
syslog = logging.getLogger("system")


def _set_form_rows_visible(form, fields, visible: bool):
    """Show or hide QFormLayout rows for the given field widgets (and their labels)."""
    visible = bool(visible)
    for field in fields or ():
        if field is None:
            continue
        if isinstance(form, QtWidgets.QFormLayout):
            try:
                form.setRowVisible(field, visible)
            except (AttributeError, TypeError, RuntimeError):
                pass
            label = form.labelForField(field)
            if label is not None:
                label.setVisible(visible)
        field.setVisible(visible)


class MultilineTextField(QtWidgets.QPlainTextEdit):
    """Compact multiline editor: Shift+Enter inserts a line, Enter commits."""

    editingFinished = QtCore.Signal()

    def __init__(self, text: str = "", parent=None, lines: int = 2, placeholder: str = ""):
        super().__init__(parent)
        self.setPlainText(str(text or ""))
        if placeholder:
            self.setPlaceholderText(placeholder)
        self.setTabChangesFocus(True)
        self.setLineWrapMode(QtWidgets.QPlainTextEdit.WidgetWidth)
        self.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(QtCore.Qt.ScrollBarAsNeeded)
        self.setSizePolicy(QtWidgets.QSizePolicy.Expanding, QtWidgets.QSizePolicy.Fixed)
        self.setToolTip("Shift+Enter adds a new line. Enter or leaving the field saves.")
        self._set_visible_lines(max(1, int(lines)))
        self._emit_guard = False

    def _set_visible_lines(self, lines: int):
        fm = self.fontMetrics()
        frame = self.frameWidth() * 2
        # Enough room for *lines* plus a little padding so the caret is not clipped.
        self.setFixedHeight(fm.lineSpacing() * lines + fm.leading() + frame + 10)

    def text(self) -> str:
        return self.toPlainText()

    def setText(self, value: str):
        self.setPlainText(str(value or ""))

    def keyPressEvent(self, event: QtGui.QKeyEvent):
        if event.key() in (QtCore.Qt.Key_Return, QtCore.Qt.Key_Enter):
            if event.modifiers() & QtCore.Qt.ShiftModifier:
                self.insertPlainText("\n")
                return
            # Plain Enter commits like a single-line field.
            self.clearFocus()
            return
        super().keyPressEvent(event)

    def focusOutEvent(self, event: QtGui.QFocusEvent):
        super().focusOutEvent(event)
        if self._emit_guard:
            return
        self._emit_guard = True
        try:
            self.editingFinished.emit()
        finally:
            self._emit_guard = False


def _multiline_text_field(text: str = "", parent=None, lines: int = 2, placeholder: str = "") -> MultilineTextField:
    return MultilineTextField(text, parent=parent, lines=lines, placeholder=placeholder)


class ColorButton(QtWidgets.QPushButton):
    """Solid color or gradient value swatch. Emits str hex or gradient dict."""

    color_changed = QtCore.Signal(object)

    def __init__(
        self, value="#ffffff", parent=None, preserve_transparent: bool = False,
        allow_gradient: bool = True, *, allow_alpha: bool = True,
    ):
        if parent is None:
            parent = Buttons._default_parent
        super().__init__(parent)
        self.setObjectName("overlayColorSwatch")
        self._value = value if value is not None else "#ffffff"
        self._preserve_transparent = bool(preserve_transparent)
        self._allow_gradient = bool(allow_gradient)
        self._allow_alpha = allow_alpha
        self.setFixedHeight(24)
        self.setCursor(QtCore.Qt.PointingHandCursor)
        self.setStyleSheet("#overlayColorSwatch { border: none; background: transparent; }")
        self.clicked.connect(self._pick)
        self._refresh()

    def set_value(self, value):
        self._value = value if value is not None else "#ffffff"
        self._refresh()

    def value(self):
        return self._value

    def _refresh(self):
        from .gradient import gradient_preview_color, is_gradient

        if is_gradient(self._value):
            tip = "Gradient"
        else:
            tip = str(self._value)
        self.setToolTip(tip)
        self.update()

    def paintEvent(self, event):
        from .gradient import is_gradient, paint_gradient_spectrum

        painter = QtGui.QPainter(self)
        painter.setRenderHint(QtGui.QPainter.Antialiasing, True)
        rect = QtCore.QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        path = QtGui.QPainterPath()
        path.addRoundedRect(rect, 3, 3)
        painter.setClipPath(path)
        if is_gradient(self._value):
            paint_gradient_spectrum(painter, rect, self._value)
        else:
            color = qcolor(self._value)
            if color.alpha() < 255:
                # Checkerboard under translucent solids
                painter.fillRect(rect, QtGui.QColor(Color().backgroundColor()))
                tile = 5
                light = QtGui.QColor("#3a3a3a")
                for y in range(int(rect.top()), int(rect.bottom()), tile):
                    for x in range(int(rect.left()), int(rect.right()), tile):
                        if ((x // tile) + (y // tile)) % 2 == 0:
                            painter.fillRect(x, y, tile, tile, light)
            painter.fillRect(rect, color)
        painter.setClipping(False)
        painter.setPen(QtGui.QPen(QtGui.QColor("#444444"), 1))
        painter.setBrush(QtCore.Qt.NoBrush)
        painter.drawRoundedRect(rect, 3, 3)
        painter.end()

    def _pick(self):
        import copy

        from .gradient import (
            GradientEditorDialog,
            default_gradient,
            gradient_preview_color,
            is_gradient,
            normalize_gradient,
        )

        parent = self.window() or self.parentWidget() or self
        if is_gradient(self._value):
            initial = qcolor(gradient_preview_color(self._value))
        else:
            initial = qcolor(self._value)
        dialog = QtWidgets.QColorDialog(initial, parent)
        dialog.setWindowTitle("Select color")
        dialog.setOption(QtWidgets.QColorDialog.DontUseNativeDialog, True)
        dialog.setOption(QtWidgets.QColorDialog.ShowAlphaChannel, self._allow_alpha)

        last_gradient = copy.deepcopy(self._value) if is_gradient(self._value) else None

        gradient_enable = QtWidgets.QCheckBox("Gradient", dialog)
        gradient_enable.setChecked(is_gradient(self._value))
        gradient_enable.setToolTip("Use a gradient fill instead of a solid color. Uncheck to return to a solid color.")
        if not self._allow_gradient:
            gradient_enable.hide()

        gradient_btn = QDataPushButton(
            "Edit gradient…",
            parent=dialog,
            tooltip="Open the gradient editor (linear / radial, stops, angle, scale).",
        )
        gradient_btn.setEnabled(gradient_enable.isChecked())
        if not self._allow_gradient:
            gradient_btn.hide()

        def _apply_value(value):
            self._value = value
            self._refresh()
            self.color_changed.emit(self._value)

        def _solid_from_dialog():
            chosen = dialog.currentColor()
            if not chosen.isValid():
                if last_gradient is not None:
                    chosen = qcolor(gradient_preview_color(last_gradient))
                else:
                    chosen = qcolor("#ffffffff")
            previous = qcolor(self._value if not is_gradient(self._value) else "#00000000")
            if not self._preserve_transparent and previous.alpha() == 0 and chosen.alpha() == 0:
                chosen.setAlpha(255)
            return chosen.name(QtGui.QColor().NameFormat.HexArgb)

        def _on_gradient_toggled(on):
            nonlocal last_gradient
            if on:
                seed = dialog.currentColor().name(QtGui.QColor().NameFormat.HexArgb)
                if last_gradient is None:
                    last_gradient = default_gradient(seed)
                _apply_value(normalize_gradient(last_gradient, seed_color=seed))
                gradient_btn.setEnabled(True)
            else:
                if is_gradient(self._value):
                    last_gradient = copy.deepcopy(self._value)
                _apply_value(_solid_from_dialog())
                gradient_btn.setEnabled(False)

        def _open_gradient():
            nonlocal last_gradient
            seed = dialog.currentColor().name(QtGui.QColor().NameFormat.HexArgb)
            original = copy.deepcopy(self._value)
            current = self._value if is_gradient(self._value) else (last_gradient or default_gradient(seed))
            editor = GradientEditorDialog(current, seed_color=seed, parent=dialog)

            def _preview(grad):
                _apply_value(normalize_gradient(grad, seed_color=seed))

            editor.preview_changed.connect(_preview)
            _preview(editor.result_gradient())
            accepted = editor.exec() == QtWidgets.QDialog.Accepted
            if accepted:
                grad = normalize_gradient(editor.result_gradient(), seed_color=seed)
                last_gradient = copy.deepcopy(grad)
                gradient_enable.blockSignals(True)
                gradient_enable.setChecked(True)
                gradient_enable.blockSignals(False)
                gradient_btn.setEnabled(True)
                _apply_value(grad)
                dialog.reject()
            else:
                _apply_value(original)

        gradient_enable.toggled.connect(_on_gradient_toggled)
        gradient_btn.clicked.connect(_open_gradient)

        host = QtWidgets.QWidget(dialog)
        host_layout = QtWidgets.QVBoxLayout(host)
        host_layout.setContentsMargins(0, 6, 0, 0)
        host_layout.setSpacing(4)
        host_layout.addWidget(gradient_enable)
        host_layout.addWidget(gradient_btn)

        layout = dialog.layout()
        if isinstance(layout, QtWidgets.QGridLayout):
            layout.addWidget(host, layout.rowCount(), 0, 1, layout.columnCount())
        elif layout is not None:
            layout.addWidget(host)

        if dialog.exec() != QtWidgets.QDialog.Accepted:
            return
        # Keep an active gradient; OK on the solid picker must not wipe it.
        if gradient_enable.isChecked() and is_gradient(self._value):
            _apply_value(normalize_gradient(self._value))
            return
        _apply_value(_solid_from_dialog())


class PaletteSwatch(QtWidgets.QPushButton):
    """One saved color set, shown as a fill square (cross if the fill is transparent)."""

    apply_requested = QtCore.Signal()
    update_requested = QtCore.Signal()
    delete_requested = QtCore.Signal()

    def __init__(self, colors: dict, label: str, editable: bool = False, parent=None):
        super().__init__(parent)
        self._colors = colors or {}
        self._editable = editable
        self.setFixedSize(28, 28)
        self.setCursor(QtCore.Qt.PointingHandCursor)
        self.setFocusPolicy(QtCore.Qt.NoFocus)
        self.setFlat(True)
        self.setStyleSheet("QPushButton { border: none; background: transparent; padding: 0; }")
        if editable:
            self.setToolTip(f"{label}. Click to apply. Right-click to update with the current colors or delete.")
            self.setContextMenuPolicy(QtCore.Qt.DefaultContextMenu)
        else:
            self.setToolTip(f"{label}. Click to apply.")
            self.setContextMenuPolicy(QtCore.Qt.NoContextMenu)
        self.clicked.connect(button_callback(self.apply_requested.emit))

    def paintEvent(self, event):
        from .gradient import is_gradient, paint_gradient_spectrum

        painter = QtGui.QPainter(self)
        painter.setRenderHint(QtGui.QPainter.Antialiasing, False)
        rect = self.rect().adjusted(2, 2, -3, -3)
        fill_value = self._colors.get("fill")
        fill = qcolor(fill_value if not is_gradient(fill_value) else "#121826", "#121826")
        accent_raw = self._colors.get("fill_on") or self._colors.get("indicator") or self._colors.get("fill_bar") or self._colors.get("border")
        accent = qcolor(accent_raw if not is_gradient(accent_raw) else "#888888", "#888888")
        outline_raw = self._colors.get("border") or self._colors.get("indicator")
        outline = qcolor(outline_raw if not is_gradient(outline_raw) else "#555555", "#555555")
        if is_gradient(fill_value):
            paint_gradient_spectrum(painter, QtCore.QRectF(rect), fill_value)
        elif fill.alpha() <= 0:
            painter.fillRect(rect, QtGui.QColor(Color().backgroundColor()))
            painter.setPen(QtGui.QPen(accent if accent.alpha() > 0 else QtGui.QColor("#888888"), 2))
            painter.drawLine(rect.topLeft() + QtCore.QPoint(1, 1), rect.bottomRight() - QtCore.QPoint(1, 1))
            painter.drawLine(rect.topRight() + QtCore.QPoint(-1, 1), rect.bottomLeft() + QtCore.QPoint(1, -1))
        else:
            painter.fillRect(rect, fill)
            if accent.alpha() > 0 and accent != fill:
                corner = QtCore.QRect(rect.right() - 8, rect.bottom() - 8, 8, 8)
                painter.fillRect(corner, accent)
        painter.setPen(QtGui.QPen(outline if outline.alpha() > 0 else QtGui.QColor("#555555"), 1))
        painter.setBrush(QtCore.Qt.NoBrush)
        painter.drawRect(rect)
        painter.end()

    def contextMenuEvent(self, event: QtGui.QContextMenuEvent):
        if not self._editable:
            return
        menu = QtWidgets.QMenu(self)
        update_action = menu.addAction("Update with current colors")
        update_action.triggered.connect(button_callback(self.update_requested.emit))
        delete_action = menu.addAction("Delete palette")
        delete_action.triggered.connect(button_callback(self.delete_requested.emit))
        menu.exec(event.globalPos())


class OverlayKeyCombinationWidget(KeyCombinationWidget):
    """Use the common picker with the keys stored in an overlay layout."""

    overlay_keys_changed = QtCore.Signal(object)

    def __init__(self, keys=None, parent=None):
        super().__init__([deserialize_overlay_key(item) for item in keys or ()], parent)
        self.keys_changed.connect(self._serialize_keys)

    def _serialize_keys(self, keys):
        self.overlay_keys_changed.emit([serialize_overlay_key(key) for key in keys])


def make_section_toolbar(parent, expand, collapse) -> QtWidgets.QWidget:
    """Pinned Expand all / Collapse all row used by the overlay and AFCS inspectors."""
    bar = QtWidgets.QWidget(parent)
    layout = QtWidgets.QHBoxLayout(bar)
    layout.setContentsMargins(0, 0, 0, 4)
    layout.setSpacing(4)
    expand_btn = Buttons.getExpandAllWidget(
        tooltip="Expand every collapsible section in this panel.",
        callback=expand,
    )
    expand_btn.setParent(bar)
    expand_lbl = QtWidgets.QLabel("Expand all", bar)
    expand_lbl.setBuddy(expand_btn)
    collapse_btn = Buttons.getCollapseAllWidget(
        tooltip="Collapse every collapsible section in this panel.",
        callback=collapse,
    )
    collapse_btn.setParent(bar)
    collapse_lbl = QtWidgets.QLabel("Collapse all", bar)
    collapse_lbl.setBuddy(collapse_btn)
    layout.addWidget(expand_btn)
    layout.addWidget(expand_lbl)
    layout.addSpacing(10)
    layout.addWidget(collapse_btn)
    layout.addWidget(collapse_lbl)
    layout.addStretch()
    return bar


class CollapsibleSection(QtWidgets.QWidget):
    """Inspector group with a title header and up/down arrow to show or hide the body."""

    toggled = QtCore.Signal(bool)  # True when expanded

    def __init__(self, title: str, expanded: bool = True, parent=None):
        super().__init__(parent)
        self._title = title
        root = QtWidgets.QVBoxLayout(self)
        root.setContentsMargins(0, 2, 0, 6)
        root.setSpacing(0)

        self._toggle = QtWidgets.QToolButton(self)
        self._toggle.setObjectName("overlaySectionToggle")
        self._toggle.setCheckable(True)
        self._toggle.setChecked(bool(expanded))
        self._toggle.setToolButtonStyle(QtCore.Qt.ToolButtonTextBesideIcon)
        self._toggle.setAutoRaise(True)
        self._toggle.setSizePolicy(QtWidgets.QSizePolicy.Expanding, QtWidgets.QSizePolicy.Preferred)
        hdr = Color().headerBarBackgroundColor()
        hover = Color().backgroundLighterColor()
        fg = Color().normalColor()
        self._toggle.setStyleSheet(
            "#overlaySectionToggle {"
            "  font-weight: bold;"
            "  text-align: left;"
            "  padding: 6px 8px;"
            "  border: none;"
            "  border-radius: 0;"
            f"  background-color: {hdr};"
            f"  color: {fg};"
            "}"
            "#overlaySectionToggle:hover {"
            "  border-radius: 0;"
            f"  background-color: {hover};"
            "}"
            "#overlaySectionToggle:checked,"
            "#overlaySectionToggle:pressed {"
            "  border-radius: 0;"
            f"  background-color: {hdr};"
            "}"
        )
        self._toggle.setText(title)
        self._apply_arrow(bool(expanded))
        self._toggle.setToolTip("Collapse or expand this section.")
        self._toggle.toggled.connect(self._on_toggled)

        self._body = QtWidgets.QWidget(self)
        self._form = QtWidgets.QFormLayout(self._body)
        self._form.setLabelAlignment(QtCore.Qt.AlignRight)
        # Gap between the header fill and the first row of controls.
        self._form.setContentsMargins(12, 10, 0, 0)
        self._form.setVerticalSpacing(6)
        self._body.setVisible(bool(expanded))

        root.addWidget(self._toggle)
        root.addWidget(self._body)

    def form(self) -> QtWidgets.QFormLayout:
        return self._form

    def title(self) -> str:
        return self._title

    def set_title(self, title: str):
        self._title = title
        self._toggle.setText(title)

    def is_expanded(self) -> bool:
        return bool(self._toggle.isChecked())

    def set_expanded(self, expanded: bool):
        expanded = bool(expanded)
        if self._toggle.isChecked() == expanded:
            self._body.setVisible(expanded)
            self._apply_arrow(expanded)
            return
        self._toggle.setChecked(expanded)

    def _apply_arrow(self, expanded: bool):
        self._toggle.setArrowType(QtCore.Qt.DownArrow if expanded else QtCore.Qt.RightArrow)

    def _on_toggled(self, expanded: bool):
        self._body.setVisible(bool(expanded))
        self._apply_arrow(bool(expanded))
        self.toggled.emit(bool(expanded))


def add_message_binding_fields(form, parent, binding, source, save, *, axis=False, native=False):
    """Build the address and argument editor shared by overlay input pickers."""
    prefix = f"{source}_"
    address = str(binding.get(prefix + "address") or "")
    if source == "custom":
        field = QDataLineEdit(str(binding.get("custom_name") or ""), parent=parent)
        field.setToolTip("Name passed to context.publish() in this page's Python module.")
        field.editingFinished.connect(lambda: save(custom_name=field.text().strip()))
        form.addRow("Published value", field)
    elif source == "telemetry":
        from gremlin.telemetry.picker import TelemetryCommandPicker

        picker = TelemetryCommandPicker(address, parent)
        picker.selection_changed.connect(lambda value: save(**{prefix + "address": value}))
        form.addRow(picker)
    else:
        field = QDataLineEdit(address, parent=parent)
        field.setPlaceholderText("/panel/control")
        field.setToolTip("Address received on the GremlinEx OSC input port.")
        field.editingFinished.connect(lambda: save(osc_address=field.text().strip()))
        form.addRow("OSC address", field)

    if source != "custom":
        argument = QDoubleClickSpinBox()
        argument.setRange(1, 256)
        try:
            argument.setValue(int(binding.get(prefix + "argument") or 1))
        except (TypeError, ValueError, OverflowError):
            argument.setValue(1)
        argument.valueChanged.connect(lambda value: save(**{prefix + "argument": value}))
        form.addRow("Argument", argument)
    if axis and not native:
        for field, label, default in (("signal_min", "Input minimum", 0), ("signal_max", "Input maximum", 1)):
            try:
                value = float(binding.get(field, default))
            except (TypeError, ValueError, OverflowError):
                value = default
            spin = QFloatLineEdit(min_range=-1e9, max_range=1e9, decimals=4, value=value, chars=17, parent=parent)
            spin.valueChanged.connect(lambda value, key=field: save(**{key: value}))
            form.addRow(label, spin)
    elif not axis:
        match = QDataLineEdit(str(binding.get(prefix + "match") or ""), parent=parent)
        match.setPlaceholderText("On / true / nonzero")
        match.setToolTip("Enter an exact value, or leave blank to use the received on/off value.")
        match.editingFinished.connect(lambda: save(**{prefix + "match": match.text().strip()}))
        form.addRow("Match value", match)


def _enum_radios(options, value, callback, tooltip: str | None = None, parent=None) -> QDataRadioButtonGroup:
    """Horizontal radio group for short fixed enums (HF: prefer over <=4-item combos)."""
    if parent is None:
        parent = Buttons._default_parent
    group = QDataRadioButtonGroup(options, value=value, callback=callback, parent=parent)
    group.setSizePolicy(QtWidgets.QSizePolicy.Maximum, QtWidgets.QSizePolicy.Preferred)
    layout = group.layout()
    if layout is not None:
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)
        layout.setAlignment(QtCore.Qt.AlignLeft | QtCore.Qt.AlignVCenter)
    if tooltip:
        group.setToolTip(tooltip)
    return group


class OverlayInspector(QtWidgets.QWidget):
    """Property panel for canvas + selected widget."""

    def __init__(self, scene: OverlayScene, parent=None, *, show_section_toolbar=True):
        super().__init__(parent)
        self.scene = scene
        self._building = False
        self._edit_ids: list[str] = []
        self._multi = False
        self._live_fields: list = []
        self._rebuild_pending = False
        self._rebuild_armed = False
        self._last_rebuild_ids: list[str] = []
        self._pending_scroll = (0, 0)
        self._scroll_restore_tries = 0
        self._section_collapsed: dict[str, bool] = {}
        self._collapsible_sections: list[CollapsibleSection] = []
        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(8, 8, 8, 8)
        layout.setSpacing(4)
        if show_section_toolbar:
            layout.addWidget(self._make_section_toolbar())
        scroll = QtWidgets.QScrollArea(self)
        scroll.setWidgetResizable(True)
        self._host = QtWidgets.QWidget(self)
        self._form = QtWidgets.QVBoxLayout(self._host)
        self._form.setContentsMargins(0, 0, 0, 0)
        scroll.setWidget(self._host)
        layout.addWidget(scroll)
        self._scroll = scroll
        self.scene.selection_changed.connect(self._on_selection_changed)
        self.scene.changed.connect(self._maybe_rebuild)
        try:
            self.scene.geometry_changed.connect(self._on_geometry_changed)
        except Exception:
            pass
        self.destroyed.connect(self._detach_scene)
        self._canvas_sig = None
        self._identity_hooks = False
        self._loopback = None
        self._bind_identity_hooks()
        try:
            from . import OverlayManager

            OverlayManager().websocket_status_changed.connect(self._on_ws_status_changed)
        except Exception:
            pass
        try:
            from gremlin.ui.streamdeck_device import StreamDeckBridge

            StreamDeckBridge().devices_changed.connect(self._on_streamdeck_devices_changed)
        except Exception:
            pass
        self.rebuild()

    def _bind_identity_hooks(self):
        if self._identity_hooks:
            return
        try:
            from gremlin.ui import state_device

            sd = state_device.StateData()
            sd.key_changed.connect(self._on_identity_changed)
            sd.crud.connect(self._on_identity_changed)
        except Exception:
            pass
        try:
            el = gremlin.event_handler.EventListener()
            el.mode_name_changed.connect(self._on_identity_changed)
            el.profile_loaded.connect(self._refresh_loopback)
            el.profile_unloaded.connect(self._refresh_loopback)
        except Exception:
            pass
        self._refresh_loopback()
        self._identity_hooks = True

    def _refresh_loopback(self):
        if not self._is_alive():
            return
        loopback = gremlin.joystick_handling.active_loopback()
        if loopback is self._loopback:
            return
        if self._loopback is not None:
            self._loopback.definitions_changed.disconnect(self._schedule_rebuild)
        self._loopback = loopback
        if loopback is not None:
            loopback.definitions_changed.connect(self._schedule_rebuild)
        self._schedule_rebuild()

    def _on_identity_changed(self, *args):
        if not self._is_alive():
            return
        if getattr(gremlin.shared_state, "profile_loading", False):
            return
        on_ui(self, self.rebuild)

    def _detach_scene(self, *_args):
        listener = getattr(self, "_listen_dialog", None)
        if listener is not None:
            try:
                if Shiboken.isValid(listener):
                    listener.close()
            except Exception:
                pass
            self._listen_dialog = None
        try:
            self.scene.selection_changed.disconnect(self._on_selection_changed)
        except Exception:
            pass
        try:
            self.scene.changed.disconnect(self._maybe_rebuild)
        except Exception:
            pass
        try:
            self.scene.geometry_changed.disconnect(self._on_geometry_changed)
        except Exception:
            pass
        try:
            from gremlin.ui.streamdeck_device import StreamDeckBridge

            StreamDeckBridge().devices_changed.disconnect(self._on_streamdeck_devices_changed)
        except Exception:
            pass
        try:
            from . import OverlayManager

            OverlayManager().websocket_status_changed.disconnect(self._on_ws_status_changed)
        except Exception:
            pass
        try:
            from gremlin.ui import state_device

            sd = state_device.StateData()
            sd.key_changed.disconnect(self._on_identity_changed)
            sd.crud.disconnect(self._on_identity_changed)
        except Exception:
            pass
        try:
            el = gremlin.event_handler.EventListener()
            el.mode_name_changed.disconnect(self._on_identity_changed)
            el.profile_loaded.disconnect(self._refresh_loopback)
            el.profile_unloaded.disconnect(self._refresh_loopback)
        except Exception:
            pass
        if self._loopback is not None:
            self._loopback.definitions_changed.disconnect(self._schedule_rebuild)
            self._loopback = None
        self._identity_hooks = False
        self._scroll = None
        self._form = None
        self._host = None

    def _is_alive(self) -> bool:
        try:
            if not alive(self):
                return False
        except Exception:
            return False
        # Detached designers clear _form; ignore late rebuilds from scene signals.
        return getattr(self, "_form", None) is not None

    def _scroll_area(self):
        if not self._is_alive():
            return None
        scroll = getattr(self, "_scroll", None)
        try:
            if scroll is None or not alive(scroll):
                return None
        except Exception:
            return None
        return scroll

    def _on_streamdeck_devices_changed(self):
        if not self._is_alive():
            return
        items = self.scene.selected_widgets()
        if any(canonical_widget_type(item.get("type")) == "streamdeck" for item in items):
            self._schedule_rebuild()

    def _canvas_signature(self):
        canvas = self.scene.canvas
        page = self.scene.active_page() or {}
        modules = self.scene.custom_modules
        return (
            self.scene.active_page_id,
            page.get("name"),
            canvas.get("custom_module_path"),
            canvas.get("web_js"), canvas.get("web_css"),
            modules.status.get(page.get("id")) if modules is not None else None,
            page.get("visible"),
            page.get("window_x"),
            page.get("window_y"),
            canvas.get("width"),
            canvas.get("height"),
            canvas.get("background_mode"),
            canvas.get("web_keyboard_window_title"),
            canvas.get("web_keyboard_window_exe"),
            canvas.get("monitor_index"),
            canvas.get("monitor_name"),
            canvas.get("interactive"),
            canvas.get("attach_to_window"),
            canvas.get("attach_window_title"),
            canvas.get("attach_window_exe"),
        )

    def _on_selection_changed(self):
        """Defer rebuild so selection + scene signals coalesce (avoids flash storms)."""
        self._schedule_rebuild()

    def _detach_sink(self) -> QtWidgets.QWidget:
        """Hidden child used to hold widgets being torn down (never top-level)."""
        sink = getattr(self, "_detach_sink_widget", None)
        if sink is None or not alive(sink):
            # Must be a child of the inspector — a parentless QWidget is itself a
            # top-level window and reparenting into it flashes on the canvas.
            sink = QtWidgets.QWidget(self)
            sink.setObjectName("overlayInspectorDetachSink")
            sink.setAttribute(QtCore.Qt.WA_DontShowOnScreen, True)
            sink.hide()
            sink.setFixedSize(0, 0)
            self._detach_sink_widget = sink
        return sink

    def _discard_widget(self, widget: QtWidgets.QWidget | None):
        if widget is None:
            return
        try:
            widget.blockSignals(True)
            for child in widget.findChildren(QtWidgets.QWidget):
                try:
                    child.blockSignals(True)
                    child.hide()
                except RuntimeError:
                    pass
        except RuntimeError:
            pass
        try:
            widget.hide()
            widget.setAttribute(QtCore.Qt.WA_DontShowOnScreen, True)
            widget.setParent(self._detach_sink())
            gremlin.util.delete_widget(widget)
        except RuntimeError:
            return

    def _own(self, widget: QtWidgets.QWidget | None) -> QtWidgets.QWidget | None:
        """Adopt a freshly created control under the host before it can become a window."""
        if widget is None:
            return None
        host = self._host
        if host is not None and alive(host):
            try:
                if widget.parent() is not host:
                    widget.setParent(host)
            except RuntimeError:
                pass
        return widget

    def _on_geometry_changed(self):
        """Move/resize: update spin boxes only — never rebuild the inspector UI."""
        if not self._is_alive():
            return
        if not gremlin.util.is_ui_thread():
            on_ui(self, self._on_geometry_changed)
            return
        if self._building:
            return
        # Skip live churn during canvas drag — final flush on mouse release catches up.
        if getattr(self.scene, "geometry_gesture", False):
            return
        self._refresh_live_fields()

    def _maybe_rebuild(self):
        if not self._is_alive():
            return
        if not gremlin.util.is_ui_thread():
            on_ui(self, self._maybe_rebuild)
            return
        if self._building:
            # Mark dirty only — the active builder must call _schedule_rebuild()
            # when it clears _building. Setting pending without arming a timer
            # used to make the next _schedule_rebuild() a no-op.
            self._rebuild_pending = True
            return
        if self._rebuild_pending and self._rebuild_armed:
            return
        sig = self._canvas_signature()
        if sig != self._canvas_sig:
            self._schedule_rebuild()
            return
        self._refresh_live_fields()

    def _schedule_rebuild(self):
        """Coalesce inspector rebuilds onto the next event-loop tick."""
        self._rebuild_pending = True
        if self._rebuild_armed:
            return
        self._rebuild_armed = True
        later(self, self._run_scheduled_rebuild)

    def _run_scheduled_rebuild(self):
        self._rebuild_armed = False
        if not self._is_alive():
            self._rebuild_pending = False
            return
        if self._building:
            # Still inside a mode/canvas mutation — retry next tick.
            self._schedule_rebuild()
            return
        self._rebuild_pending = False
        try:
            self.rebuild()
        except RuntimeError:
            return

    def _refresh_live_fields(self):
        for fn in list(self._live_fields):
            try:
                fn()
            except RuntimeError:
                continue

    def _bind_live(self, widget, getter):
        def _sync(w=widget, get=getter):
            if not alive(w):
                return
            try:
                value = get()
            except RuntimeError:
                return
            w.blockSignals(True)
            w.setValue(value)
            w.blockSignals(False)

        self._live_fields.append(_sync)

    def _clear(self):
        layout = self._form
        self._collapsible_sections = []
        if layout is None:
            return
        try:
            while layout.count():
                item = layout.takeAt(0)
                widget = item.widget()
                if widget is not None:
                    # Hide + reparent into a hidden sink before deleteLater.
                    # Leaving orphans briefly parentless (or setParent(None)) makes
                    # visible top-level windows flash over the designer canvas.
                    self._discard_widget(widget)
                else:
                    child = item.layout()
                    if child is not None:
                        while child.count():
                            nested = child.takeAt(0)
                            self._discard_widget(nested.widget())
        except RuntimeError:
            return

    def _make_section_toolbar(self) -> QtWidgets.QWidget:
        """Pinned Expand all / Collapse all row above the scrolling inspector."""
        return make_section_toolbar(self, self._expand_all_sections, self._collapse_all_sections)

    def _expand_all_sections(self):
        for section in list(self._collapsible_sections):
            try:
                section.set_expanded(True)
                self._section_collapsed[section.title()] = False
            except RuntimeError:
                continue

    def _collapse_all_sections(self):
        for section in list(self._collapsible_sections):
            try:
                section.set_expanded(False)
                self._section_collapsed[section.title()] = True
            except RuntimeError:
                continue

    def _section(self, title: str, collapsible: bool | None = None) -> QtWidgets.QFormLayout:
        """Add a titled section. Geometry stays fixed; all other sections fold."""
        if collapsible is None:
            collapsible = title != "Geometry"
        host = self._host
        if not collapsible:
            box = QtWidgets.QGroupBox(title, host)
            form = QtWidgets.QFormLayout(box)
            form.setLabelAlignment(QtCore.Qt.AlignRight)
            if self._form is not None:
                self._form.addWidget(box)
            return form
        expanded = not bool(self._section_collapsed.get(title, False))
        section = CollapsibleSection(title, expanded=expanded, parent=host)
        section.toggled.connect(lambda on, t=title: self._section_collapsed.__setitem__(t, not bool(on)))
        self._collapsible_sections.append(section)
        if self._form is not None:
            self._form.addWidget(section)
        return section.form()

    def _inspected_widgets(self):
        return self.scene.selected_widgets()

    def rebuild(self):
        if not self._is_alive():
            return
        if not gremlin.util.is_ui_thread():
            # Scene signals are psygnal (same-thread); bounce off worker threads.
            on_ui(self, self.rebuild)
            return
        if self._building:
            self._rebuild_pending = True
            return
        self._building = True
        self._rebuild_pending = False
        self._live_fields = []
        built_ids = None
        saved_v = 0
        saved_h = 0
        scroll = self._scroll_area()
        if scroll is not None:
            try:
                saved_v = scroll.verticalScrollBar().value()
                saved_h = scroll.horizontalScrollBar().value()
            except RuntimeError:
                saved_v = 0
                saved_h = 0
        host = self._host
        updates_off = False
        prior_button_parent = Buttons._default_parent
        try:
            if self._form is None:
                return
            if host is not None and alive(host):
                host.setUpdatesEnabled(False)
                updates_off = True
            # Parentless Buttons / radios / color chips become top-level HWNDs.
            Buttons._default_parent = host if host is not None and alive(host) else None
            self._canvas_sig = self._canvas_signature()
            self._clear()
            if self._form is None:
                return
            items = self._inspected_widgets()
            self._edit_ids = [item["id"] for item in items]
            self._multi = len(items) > 1
            if not items:
                # Canvas / toggle overlay only when nothing is selected.
                self._build_canvas()
                if self._form is None:
                    return
                hint = QtWidgets.QLabel("Select a widget on the canvas, or add one from the palette.", host)
                hint.setWordWrap(True)
                self._form.addWidget(hint)
                self._form.addStretch()
            else:
                if self._form is None:
                    return
                types = {canonical_widget_type(item.get("type")) for item in items}
                if self._multi and len(types) > 1:
                    self._build_mixed(items)
                else:
                    self._build_widget(items[0])
                self._form.addStretch()
            built_ids = list(self._edit_ids)
            self._last_rebuild_ids = built_ids
            # Keep the same vertical position when switching widgets so Appearance /
            # Border / etc. stay in view. Clamped after layout if content is shorter.
            self._pending_scroll = (saved_h, saved_v)
            self._scroll_restore_tries = 0
            later(self, self._restore_inspector_scroll)
        except RuntimeError:
            return
        except Exception:
            syslog.exception("OBS OVERLAY: inspector rebuild failed")
        finally:
            Buttons._default_parent = prior_button_parent
            if updates_off and host is not None and alive(host):
                try:
                    host.setUpdatesEnabled(True)
                except RuntimeError:
                    pass
            self._building = False
        if not self._is_alive():
            return
        current_ids = [item["id"] for item in self._inspected_widgets()]
        if self._rebuild_pending or (built_ids is not None and current_ids != built_ids):
            self._rebuild_pending = False
            later(self, self.rebuild)

    def _restore_inspector_scroll(self):
        scroll = self._scroll_area()
        if scroll is None:
            return
        try:
            hx, vy = self._pending_scroll
            hbar = scroll.horizontalScrollBar()
            vbar = scroll.verticalScrollBar()
            if ((vy > vbar.maximum()) or (hx > hbar.maximum())) and self._scroll_restore_tries < 3:
                self._scroll_restore_tries += 1
                later(self, self._restore_inspector_scroll)
                return
            hbar.setValue(min(max(0, int(hx)), hbar.maximum()))
            vbar.setValue(min(max(0, int(vy)), vbar.maximum()))
        except RuntimeError:
            return

    def _build_canvas(self):
        form = self._section("Canvas")
        canvas = self.scene.canvas
        page = self.scene.active_page() or {}
        onscreen = is_onscreen_mode(canvas)

        name = QtWidgets.QLineEdit(str(page.get("name") or ""), self._host)
        name.setToolTip("Name of this overlay page. Shown on the designer tab and in the live window title.")
        # Capture page id so a deferred editingFinished from a destroyed field
        # cannot rename the wrong page after an activate/deactivate rebuild.
        page_id = page.get("id")
        name.editingFinished.connect(lambda edit=name, pid=page_id: self._on_page_name(edit.text(), page_id=pid))
        form.addRow("Name", name)

        module_path = str(canvas.get("custom_module_path") or "")
        module_field = QtWidgets.QLineEdit(module_path, self._host)
        module_field.setReadOnly(True)
        module_field.setPlaceholderText("No Python module assigned")
        module_field.setToolTip("The selected Python file runs when this profile starts.")
        browse = QDataPushButton(
            "Choose…", clicked=button_callback(self._choose_custom_module, page_id, module_path)
        )
        clear = QDataPushButton("Clear", clicked=button_callback(self._set_custom_module, page_id, ""))
        clear.setEnabled(bool(module_path))
        form.addRow("Python module", getHContainer([module_field, browse, clear], widget_only=True))
        modules = self.scene.custom_modules
        status = modules.status.get(page_id) if modules is not None else ""
        if module_path and status:
            note = QtWidgets.QLabel(status, self._host)
            note.setTextFormat(QtCore.Qt.PlainText)
            note.setWordWrap(True)
            form.addRow("Module status", note)

        visible = QtWidgets.QCheckBox(self._host)
        visible.setChecked(bool(page.get("visible", True)))
        visible.setToolTip("When off, this page’s live window is closed. Show Overlay/Web still only opens the selected page.")
        visible.toggled.connect(lambda v: self.scene.set_page_visible(bool(v)))
        form.addRow("Visible", visible)

        start = QtWidgets.QCheckBox(self._host)
        start.setChecked(bool(canvas.get("show_on_profile_start")))
        start.toggled.connect(lambda v: self._set_canvas("show_on_profile_start", bool(v)))
        form.addRow("Show at profile start", start)

        interactive = QtWidgets.QCheckBox(self._host)
        interactive.setChecked(bool(canvas.get("interactive")))
        interactive.setToolTip(
            "On this page’s live overlay, touch or click widgets bound to a virtual device or GEX state. "
            "Empty space stays click-through. Physical bindings stay display-only."
        )
        interactive.toggled.connect(lambda v: self._set_canvas("interactive", bool(v)))
        form.addRow("Interactive", interactive)
        touch_hint = QtWidgets.QLabel(
            "Virtual buttons are held while pressed. A state button tap inverts the state. Sticks and hats return to center on lift; faders keep their value.",
            self._host,
        )
        touch_hint.setWordWrap(True)
        form.addRow(touch_hint)

        websocket = is_websocket_mode(canvas)
        if websocket:
            from .web_extensions import approved

            for kind, title in (("js", "JavaScript"), ("css", "CSS")):
                source = canvas.get("web_" + kind, "")
                caption = "Load or edit…" if not source else ("Edit…" if approved(kind, source) else "Review disabled code…")
                edit = QDataPushButton(caption, clicked=button_callback(self._edit_web_source, page_id, kind))
                edit.setEnabled(not gremlin.shared_state.is_running)
                form.addRow(title, edit)
            self._build_websocket_canvas_rows(form, canvas)
        elif onscreen:
            screens = list_overlay_screens()
            monitor = QDataComboBox(parent=self._host)
            selected = resolve_overlay_screen(canvas)
            selected_index = selected["index"] if selected else 0
            for screen in screens:
                monitor.addItem(screen["label"], screen["index"])
            if screens:
                pos = monitor.findData(selected_index)
                if pos >= 0:
                    monitor.setCurrentIndex(pos)
            monitor.currentIndexChanged.connect(lambda _i, box=monitor: self._on_monitor(box.currentData()))
            form.addRow("Monitor", monitor)
            if bool(canvas.get("interactive")):
                hint = QtWidgets.QLabel(
                    "Canvas size follows this monitor. Interactive is on: widgets capture touch; empty space passes through to the screen behind.", self._host
                )
            else:
                hint = QtWidgets.QLabel("Canvas size follows this monitor. The overlay is a transparent, click-through HUD.", self._host)
            hint.setWordWrap(True)
            form.addRow(hint)
        else:
            color_btn = ColorButton(
                canvas.get("chroma_color") or "#00FF00",
                parent=self._host,
                preserve_transparent=True,
                allow_gradient=False,
            )
            color_btn.setFixedWidth(36)
            color_btn.setToolTip("Background fill for the windowed overlay. Click for a full color picker.")
            color_btn.color_changed.connect(lambda v: self._set_canvas("chroma_color", v))
            form.addRow("Background color", color_btn)
            form.addRow("Presets", self._windowed_color_presets_row(color_btn))
            color_hint = QtWidgets.QLabel(
                "Use a solid chromakey color for OBS, or Transparent (alpha 0) for a see-through desktop window (frameless). Width and height set the capture window size.",
                self._host,
            )
            color_hint.setWordWrap(True)
            form.addRow(color_hint)

        width = QtWidgets.QSpinBox(self._host)
        width.setRange(160, 7680)
        width.setValue(int(canvas.get("width") or 1280))
        height = QtWidgets.QSpinBox(self._host)
        height.setRange(120, 4320)
        height.setValue(int(canvas.get("height") or 720))
        size_locked = onscreen and not websocket
        width.setEnabled(not size_locked)
        height.setEnabled(not size_locked)
        if not size_locked:
            width.valueChanged.connect(lambda v: self._set_canvas("width", int(v)))
            height.valueChanged.connect(lambda v: self._set_canvas("height", int(v)))
        form.addRow("Width", width)
        form.addRow("Height", height)

        grid = QtWidgets.QSpinBox(self._host)
        grid.setRange(1, 64)
        grid.setValue(int(canvas.get("grid_size") or 8))
        grid.valueChanged.connect(lambda v: self._set_canvas("grid_size", int(v)))
        form.addRow("Grid size", grid)

        snap = QtWidgets.QCheckBox(self._host)
        snap.setChecked(bool(canvas.get("snap_to_grid", True)))
        snap.setToolTip("Snap move/resize to the canvas grid.")
        snap.toggled.connect(lambda v: self._set_canvas("snap_to_grid", v))
        form.addRow("Snap to grid", snap)
        snap_widgets = QtWidgets.QCheckBox(self._host)
        snap_widgets.setChecked(bool(canvas.get("snap_to_widgets", True)))
        snap_widgets.setToolTip(
            "Snap move/resize to other widgets' left/center/right and top/middle/bottom. A dashed white line shows the match while dragging."
        )
        snap_widgets.toggled.connect(lambda v: self._set_canvas("snap_to_widgets", v))
        form.addRow("Snap to widget", snap_widgets)
        self._build_guides(form, canvas)

        if not onscreen and not websocket:
            top = QtWidgets.QCheckBox(self._host)
            top.setChecked(bool(canvas.get("always_on_top")))
            top.toggled.connect(lambda v: self._set_canvas("always_on_top", v))
            form.addRow("Always on top", top)

            frameless = QtWidgets.QCheckBox(self._host)
            frameless.setChecked(bool(canvas.get("frameless")))
            frameless.toggled.connect(lambda v: self._set_canvas("frameless", v))
            form.addRow("Frameless", frameless)

            drag = QtWidgets.QCheckBox(self._host)
            drag.setChecked(bool(canvas.get("show_drag_bar", True)))
            drag.toggled.connect(lambda v: self._set_canvas("show_drag_bar", v))
            form.addRow("Window drag bar", drag)

        if onscreen and not websocket:
            attach = QtWidgets.QCheckBox(self._host)
            attach.setChecked(bool(canvas.get("attach_to_window")))
            attach.setToolTip(
                "Parents the live overlay to the chosen window so Discord application share "
                "(and similar window capture) can include it. Screen share already shows a separate overlay. "
                "Use windowed or borderless; exclusive full-screen and some game captures still omit it."
            )
            attach.toggled.connect(lambda v: self._set_canvas("attach_to_window", bool(v)))
            form.addRow("Include in app share", attach)
            if sys.platform == "win32":
                from .app_view import list_application_windows, window_choice_label

                current_title = str(canvas.get("attach_window_title") or "").strip()
                current_exe = str(canvas.get("attach_window_exe") or "").strip()
                box = QDataComboBox(parent=self._host)
                box.setEnabled(bool(canvas.get("attach_to_window")))
                box.setSizeAdjustPolicy(QtWidgets.QComboBox.AdjustToMinimumContentsLengthWithIcon)
                box.setMinimumContentsLength(24)
                box.addItem("(none)", ("", ""))
                selected = 0
                from .model import OVERLAY_WINDOW_TITLE

                for window in list_application_windows():
                    title = str(window.get("title") or "")
                    exe = str(window.get("exe") or "")
                    if title.startswith(OVERLAY_WINDOW_TITLE):
                        continue
                    box.addItem(window_choice_label(title, exe), (title, exe))
                    if title == current_title and (not current_exe or exe.casefold() == current_exe.casefold()):
                        selected = box.count() - 1
                if current_title and selected == 0:
                    box.addItem(f"{current_title}  (not running)", (current_title, current_exe))
                    selected = box.count() - 1
                box.setCurrentIndex(selected)

                def _on_attach_window(_index, combo=box):
                    data = combo.currentData() or ("", "")
                    title, exe = data if isinstance(data, tuple) else ("", "")
                    self._set_canvas("attach_window_title", str(title or ""))
                    self._set_canvas("attach_window_exe", str(exe or ""))

                box.currentIndexChanged.connect(_on_attach_window)
                attach.toggled.connect(box.setEnabled)
                form.addRow("Application window", box)
                refresh = Buttons.getRefreshWidget(
                    label="Refresh windows",
                    tooltip="Re-scan visible top-level windows.",
                    callback=button_callback(QtCore.QTimer.singleShot, 0, self.rebuild),
                )
                form.addRow(refresh)
                hint = QtWidgets.QLabel(
                    "Discord application share captures that program only. Pin the overlay inside the game window, then share that game. If the game is not running, the overlay stays a normal window (screen share still works).",
                    self._host,
                )
                hint.setWordWrap(True)
                form.addRow(hint)
            else:
                hint = QtWidgets.QLabel("Pinning the overlay into another application is available on Windows.", self._host)
                hint.setWordWrap(True)
                form.addRow(hint)

        reset = QDataPushButton(
            "Reset position",
            tooltip="Clear the saved window position and center this overlay. Also used if the saved monitor is gone.",
            clicked=self._reset_page_position,
        )
        if onscreen:
            reset.setToolTip("Use the primary monitor if the saved display is gone.")
        form.addRow(reset)
        self._build_toggle_binding()
        self._build_runtime_bindings()

    def _build_websocket_canvas_rows(self, form, canvas: dict):
        """Fit, device preset, and connection status for Web mode."""
        status = QtWidgets.QLabel(self._ws_status_text(), self._host)
        status.setObjectName("overlayWsStatus")
        status.setWordWrap(True)
        if self._ws_client_count() > 0:
            status.setStyleSheet("color: #2e7d32; font-weight: 600;")
        else:
            status.setStyleSheet("color: #666;")
        form.addRow("Connection", status)

        if sys.platform == "win32":
            from .app_view import list_application_windows, window_choice_label

            target = (canvas["web_keyboard_window_title"], canvas["web_keyboard_window_exe"])
            keyboard_window = QDataComboBox(parent=self._host)
            keyboard_window.setSizeAdjustPolicy(QtWidgets.QComboBox.AdjustToMinimumContentsLengthWithIcon)
            keyboard_window.setMinimumContentsLength(24)
            keyboard_window.setToolTip(
                "Send Web keyboard bindings to this application, including when the browser has focus."
            )
            keyboard_window.addItem("Profile default", ("", ""))
            for window in list_application_windows():
                title, exe = window["title"], window["exe"]
                keyboard_window.addItem(window_choice_label(title, exe), (title, exe))
            index = keyboard_window.findData(target)
            if index < 0:
                keyboard_window.addItem(window_choice_label(*target) + " (saved)", target)
                index = keyboard_window.count() - 1
            keyboard_window.setCurrentIndex(index)

            def select_keyboard_window(_index):
                title, exe = keyboard_window.currentData()
                canvas.update(web_keyboard_window_title=title, web_keyboard_window_exe=exe)
                self.scene._dirty = True
                self.scene.changed.emit()

            keyboard_window.currentIndexChanged.connect(select_keyboard_window)
            refresh = Buttons.getRefreshWidget(
                tooltip="Refresh application windows",
                callback=button_callback(QtCore.QTimer.singleShot, 0, self.rebuild),
            )
            form.addRow("Keyboard target", getHContainer([keyboard_window, refresh], widget_only=True))

        fit = QDataComboBox(parent=self._host)
        for key, label in (
            ("contain", "Contain (letterbox)"),
            ("cover", "Cover"),
            ("stretch", "Stretch"),
        ):
            fit.addItem(label, key)
        fit_mode = normalize_ws_fit_mode(canvas.get("ws_fit_mode"))
        idx = fit.findData(fit_mode)
        if idx >= 0:
            fit.setCurrentIndex(idx)
        fit.currentIndexChanged.connect(lambda _i, box=fit: self._set_canvas("ws_fit_mode", normalize_ws_fit_mode(box.currentData())))
        form.addRow("Fit mode", fit)

        preset = QDataComboBox(parent=self._host)
        preset.setToolTip(
            "Sets this page’s canvas width/height in GEX to a common tablet/phone size. "
            "The browser always shows that canvas; it does not pick a device on its own."
        )
        for ident, label, _w, _h in WS_DEVICE_PRESETS:
            preset.addItem(label, ident)
        cur_preset = normalize_ws_device_preset(canvas.get("ws_device_preset"))
        pidx = preset.findData(cur_preset)
        if pidx >= 0:
            preset.setCurrentIndex(pidx)

        def _on_preset(_i, box=preset):
            pid = normalize_ws_device_preset(box.currentData())
            self._set_canvas("ws_device_preset", pid)
            size = ws_preset_size(pid)
            if size:
                self._set_canvas("width", size[0])
                self._set_canvas("height", size[1])
                self._schedule_rebuild()

        preset.currentIndexChanged.connect(_on_preset)
        form.addRow("Device preset", preset)

        color_btn = ColorButton(
            canvas_fill_color(canvas).name(),
            parent=self._host,
            allow_gradient=False,
            allow_alpha=False,
        )
        color_btn.setFixedWidth(36)
        color_btn.setToolTip("Solid background color for this Web panel.")
        color_btn.color_changed.connect(lambda v: self._set_canvas("web_background_color", v))
        form.addRow("Background color", color_btn)

        hint = QtWidgets.QLabel(
            "No local overlay window. Show this page to start the LAN server; open the URL on a "
            "tablet/phone. Interactive must be on for remote touch writes. Open LAN — anyone on "
            "the network can connect.",
            self._host,
        )
        hint.setWordWrap(True)
        form.addRow(hint)

    def _ws_client_count(self) -> int:
        try:
            from . import OverlayManager

            return int(OverlayManager().websocket_client_count(self.scene.active_page_id))
        except Exception:
            return 0

    def _ws_status_text(self) -> str:
        try:
            from . import OverlayManager

            return OverlayManager().websocket_status_text(self.scene.active_page_id)
        except Exception:
            return "Web: stopped"

    def _on_ws_status_changed(self, *_args):
        if not self._is_alive():
            return
        label = self._host.findChild(QtWidgets.QLabel, "overlayWsStatus") if self._host else None
        if label is None or not Shiboken.isValid(label):
            return
        label.setText(self._ws_status_text())
        if self._ws_client_count() > 0:
            label.setStyleSheet("color: #2e7d32; font-weight: 600;")
        else:
            label.setStyleSheet("color: #666;")

    # Standard OBS / capture chromakey colors for Windowed mode quick picks.
    _WINDOWED_COLOR_PRESETS = (
        ("Green", "#00FF00"),
        ("Blue", "#0000FF"),
        ("Magenta", "#FF00FF"),
        ("Cyan", "#00FFFF"),
        ("Red", "#FF0000"),
        ("Black", "#000000"),
        ("White", "#FFFFFF"),
        ("Transparent", "#00000000"),
    )

    def _windowed_color_presets_row(self, color_btn: ColorButton) -> QtWidgets.QWidget:
        row = QtWidgets.QWidget(self._host)
        layout = QtWidgets.QHBoxLayout(row)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)

        def _apply_preset(hex_color: str, button=color_btn):
            button.set_value(hex_color)
            self._set_canvas("chroma_color", hex_color)

        for name, hex_color in self._WINDOWED_COLOR_PRESETS:
            chip = QtWidgets.QToolButton(row)
            chip.setFixedSize(22, 22)
            chip.setAutoRaise(True)
            chip.setCursor(QtCore.Qt.PointingHandCursor)
            chip.setToolTip(f"{name} ({hex_color})")
            fill = qcolor(hex_color)
            if fill.alpha() < 255:
                chip.setStyleSheet(
                    "QToolButton { border: 1px solid #666; border-radius: 3px; "
                    "background: qlineargradient(x1:0,y1:0,x2:1,y2:1, stop:0 #3a3a3a, stop:0.49 #3a3a3a, "
                    "stop:0.51 #777, stop:1 #777); }"
                )
            else:
                chip.setStyleSheet(f"QToolButton {{ border: 1px solid #666; border-radius: 3px; background: {fill.name()}; }}")
            chip.clicked.connect(button_callback(_apply_preset, hex_color))
            layout.addWidget(chip)
        layout.addStretch(1)
        return row

    def _on_monitor(self, index):
        if self._building or index is None:
            return
        self._building = True
        try:
            screens = list_overlay_screens()
            chosen = next((screen for screen in screens if screen["index"] == int(index)), None)
            self.scene.canvas["monitor_index"] = int(index)
            if chosen:
                self.scene.canvas["monitor_name"] = chosen["name"]
            apply_onscreen_geometry(self.scene, monitor_index=int(index))
        finally:
            self._building = False
        self._schedule_rebuild()

    def _set_canvas(self, key, value):
        if self.scene.canvas.get(key) == value:
            return
        self.scene.canvas[key] = value
        self.scene._dirty = True
        self.scene.changed.emit()

    def _edit_web_source(self, page_id, kind):
        from .web_extensions import edit_source

        page = self.scene.page_by_id(page_id)
        if gremlin.shared_state.is_running or not page:
            return
        key = "web_" + kind
        source = edit_source(self, kind, page["canvas"].get(key, ""))
        if source is not None:
            self.scene.push_undo()
            page["canvas"][key] = source
            self.scene._dirty = True
            self.scene.changed.emit()
            self.rebuild()

    def _choose_custom_module(self, page_id, current):
        from .custom_modules import approve_module

        if gremlin.shared_state.is_running:
            return
        path, _ = QtWidgets.QFileDialog.getOpenFileName(
            self, "Choose a trusted Overlay/Web Python module", current, "Python files (*.py)"
        )
        if path:
            try:
                self._set_custom_module(page_id, approve_module(path))
            except (OSError, ValueError) as error:
                QtWidgets.QMessageBox.warning(self, "Overlay/Web Python module", str(error))

    def _set_custom_module(self, page_id, path):
        page = self.scene.page_by_id(page_id)
        if gremlin.shared_state.is_running or page is None or page["canvas"].get("custom_module_path") == path:
            return
        self.scene.push_undo()
        page["canvas"]["custom_module_path"] = path
        if self.scene.custom_modules is not None:
            self.scene.custom_modules.status.pop(page_id, None)
        self.scene._dirty = True
        self.scene.changed.emit()
        self.rebuild()

    def _on_page_name(self, name: str, page_id: str | None = None):
        if self._building:
            return
        label = str(name).strip()
        if not label:
            return
        self.scene.rename_page(label, page_id)

    def _reset_page_position(self):
        if self._building:
            return
        self.scene.reset_page_position()
        if is_onscreen_mode(self.scene.canvas):
            apply_onscreen_geometry(self.scene)

    def _build_guides(self, form, canvas: dict):
        buttons = QtWidgets.QWidget(self._host)
        row = QtWidgets.QHBoxLayout(buttons)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(6)
        add_v = Buttons.getAddWidget(
            label="Add vertical",
            tooltip="Add a vertical guide. Widgets snap left, center, or right to it.",
            callback=button_callback(self._add_guide, "v"),
        )
        add_h = Buttons.getAddWidget(
            label="Add horizontal",
            tooltip="Add a horizontal guide. Widgets snap top, center, or bottom to it.",
            callback=button_callback(self._add_guide, "h"),
        )
        row.addWidget(add_v)
        row.addWidget(add_h)
        row.addStretch()
        form.addRow("Guides", buttons)
        hint = QtWidgets.QLabel("Drag a guide on the canvas, or enter a percent of width (vertical) or height (horizontal).", self._host)
        hint.setWordWrap(True)
        form.addRow(hint)
        for guide in canvas.get("guides") or []:
            form.addRow("", self._guide_row(guide))

    def _guide_row(self, guide: dict) -> QtWidgets.QWidget:
        axis = "H" if guide.get("axis") == "h" else "V"
        gid = guide.get("id")
        percent = max(0.0, min(100.0, float(guide.get("position") or 0) * 100.0))
        row = QtWidgets.QWidget(self._host)
        layout = QtWidgets.QHBoxLayout(row)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)
        axis_label = QtWidgets.QLabel(axis, self._host)
        axis_label.setFixedWidth(14)
        slider = QtWidgets.QSlider(QtCore.Qt.Horizontal, self._host)
        slider.setRange(0, 1000)
        slider.setValue(int(round(percent * 10)))
        spin = QtWidgets.QDoubleSpinBox(self._host)
        spin.setRange(0.0, 100.0)
        spin.setDecimals(1)
        spin.setSuffix(" %")
        spin.setValue(percent)
        spin.setMaximumWidth(84)
        color = ColorButton(guide.get("color") or DEFAULT_GUIDE_COLOR)
        color.setFixedWidth(36)
        delete = Buttons.getDeleteWidget(tooltip="Remove this guide")
        delete.setFixedWidth(24)

        def _from_slider(v, box=spin, ident=gid):
            pct = v / 10.0
            box.blockSignals(True)
            box.setValue(pct)
            box.blockSignals(False)
            self.scene.update_guide(ident, position=pct / 100.0)

        def _from_spin(v, bar=slider, ident=gid):
            bar.blockSignals(True)
            bar.setValue(int(round(float(v) * 10)))
            bar.blockSignals(False)
            self.scene.update_guide(ident, position=float(v) / 100.0)

        slider.valueChanged.connect(_from_slider)
        spin.valueChanged.connect(_from_spin)
        color.color_changed.connect(lambda v, ident=gid: self.scene.update_guide(ident, color=v))
        delete.clicked.connect(button_callback(self._remove_guide, gid))
        self._bind_live(spin, lambda ident=gid: self._guide_percent(ident))
        self._bind_live(slider, lambda ident=gid: int(round(self._guide_percent(ident) * 10)))
        layout.addWidget(axis_label)
        layout.addWidget(slider, 1)
        layout.addWidget(spin)
        layout.addWidget(color)
        layout.addWidget(delete)
        return row

    def _guide_percent(self, guide_id: str) -> float:
        guide = self.scene.guide_by_id(guide_id)
        if not guide:
            return 0.0
        return max(0.0, min(100.0, float(guide.get("position") or 0) * 100.0))

    def _add_guide(self, axis: str):
        if self._building:
            return
        self.scene.add_guide(axis)
        self.rebuild()

    def _remove_guide(self, guide_id: str):
        if self._building:
            return
        self.scene.remove_guide(guide_id)
        self.rebuild()

    def _crop_controls(self, form, item: dict):
        from .widgets import crop_edit_uses_handles, crop_insets, set_crop_edit_mode

        def _on_mode(mode):
            if self._building:
                return
            set_crop_edit_mode(str(mode or "sliders"))
            self.scene.geometry_changed.emit()

        form.addRow(
            "Crop",
            _enum_radios(
                [("Sliders", "sliders"), ("Handles", "handles")],
                "handles" if crop_edit_uses_handles() else "sliders",
                _on_mode,
                tooltip="Sliders set the crop numerically. Handles drag amber edges on the canvas. One widget only.",
                parent=self._host,
            ),
        )
        width = max(8, int(item.get("w") or 8))
        height = max(8, int(item.get("h") or 8))
        left, top, right, bottom = crop_insets(item)
        wid = item["id"]

        def _set_edge(value, key, ident=wid):
            current = self.scene.widget_by_id(ident)
            if not current:
                return
            edges = dict(zip(("l", "t", "r", "b"), crop_insets(current)))
            edges[key] = int(value)
            self._update(ident, crop=edges)

        def _live(index, ident=wid):
            current = self.scene.widget_by_id(ident)
            if not current:
                return 0
            return crop_insets(current)[index]

        for index, key, title, value, limit in (
            (0, "l", "Crop left", left, max(0, width - 8)),
            (1, "t", "Crop top", top, max(0, height - 8)),
            (2, "r", "Crop right", right, max(0, width - 8)),
            (3, "b", "Crop bottom", bottom, max(0, height - 8)),
        ):
            self._slider_int(
                form,
                title,
                value,
                0,
                limit,
                lambda v, k=key, ident=wid: _set_edge(v, k, ident),
                tooltip="Pixels hidden from this edge. The border and shadow follow the visible part.",
                live_getter=lambda i=index, ident=wid: _live(i, ident),
            )
        reset = QDataPushButton("Reset", parent=self._host)
        reset.setToolTip("Show the whole widget again.")
        reset.clicked.connect(button_callback(lambda ident: self._update(ident, crop={"l": 0, "t": 0, "r": 0, "b": 0}), wid))
        form.addRow(reset)

    def _build_widget(self, item: dict):
        form = self._section("Geometry")
        if self._multi:
            types = sorted({(w.get("type") or "").replace("_", " ") for w in self.scene.selected_widgets()})
            form.addRow("Selection", QtWidgets.QLabel(f"{len(self._edit_ids)} grouped widgets", self._host))
            form.addRow("Types", QtWidgets.QLabel(", ".join(types), self._host))
            group_ids = {str(w.get("group") or "").strip() for w in self.scene.selected_widgets() if str(w.get("group") or "").strip()}
            if len(group_ids) == 1:
                gid = next(iter(group_ids))
                name_edit = QtWidgets.QLineEdit(self.scene.group_display_name(gid), self._host)
                name_edit.setToolTip("Name for this widget group (shown in the runtime control panel).")
                name_edit.editingFinished.connect(lambda box=name_edit, group=gid: self.scene.set_group_name(group, box.text().strip()))
                form.addRow("Group name", name_edit)
        else:
            type_label = QtWidgets.QLabel(item.get("type", "").replace("_", " "), self._host)
            form.addRow("Type", type_label)
            name = QtWidgets.QLineEdit(str(item.get("name") or ""), self._host)
            name.setPlaceholderText(widget_display_name({**item, "name": ""}))
            name.setToolTip("Name in the selection pane. The on-screen caption stays under Label.")
            name.editingFinished.connect(lambda wid=item["id"], box=name: self._update(wid, name=box.text().strip()))
            form.addRow("Name", name)
            if is_websocket_mode(self.scene.canvas):
                component = QtWidgets.QLineEdit(str(item["style"].get("web_component") or ""), self._host)
                component.setPlaceholderText("Optional component name")
                component.setToolTip("Use this widget's bounds for a component in the page JavaScript and CSS.")
                component.editingFinished.connect(
                    lambda wid=item["id"], box=component: self._style(wid, web_component=box.text().strip())
                )
                form.addRow("Web component", component)
                is_segment = item["type"] == "segment_display" and not item["style"].get("segment_bitmask")
                is_shield = component.text().endswith(":shields") or component.text() == "sc-shields-demo"
                if is_segment or item["type"] == "sys_stats" or is_shield or component.text().endswith(":readings"):
                    self._style_bool(form, item, "web_smooth", "Smooth changes",
                                     "Animate numeric changes in the browser. Larger changes catch up faster.",
                                     default=is_shield)
                    self._style_bool(form, item, "web_whole", "Whole numbers",
                                     "Round the displayed number only. Incoming text is unchanged.",
                                     default=is_shield)
            canvas_w = max(1, int(self.scene.canvas.get("width") or 1280))
            canvas_h = max(1, int(self.scene.canvas.get("height") or 720))
            self._slider_int(
                form,
                "X",
                int(item.get("x") or 0),
                0,
                canvas_w,
                lambda v, wid=item["id"]: self._update(wid, x=int(v)),
            )
            self._slider_int(
                form,
                "Y",
                int(item.get("y") or 0),
                0,
                canvas_h,
                lambda v, wid=item["id"]: self._update(wid, y=int(v)),
            )
        for key, lo, hi in (("w", 8, 4000), ("h", 8, 4000), ("z", -100, 100)):
            spin = QtWidgets.QSpinBox(self._host)
            spin.setRange(lo, hi)
            spin.setValue(int(self._common_field(lambda w: int(w.get(key) or 0), int(item.get(key) or 0))))
            spin.valueChanged.connect(lambda v, k=key, wid=item["id"]: self._update(wid, **{k: int(v)}))
            form.addRow(key.upper(), spin)

        self._rotation_slider(form, item)
        if not self._multi:
            self._crop_controls(form, item)
        self._lock_position_row(form, item)
        widget_type = canonical_widget_type(item.get("type"))
        if widget_type not in ("ocr", "segment_display"):
            self._style_bool(
                form,
                item,
                "auto_scale_font",
                "Scale font with size",
                tooltip="Keep every font on this widget (label, caption, timer, axis labels, …) at the same relative size when the widget is resized.",
            )

        if widget_type in SVG_CONTROL_TYPES and not annunciator_button_mode(item):
            self._style_bool(form, item, "web_svg", "Animated SVG on web panels",
                             tooltip="Animate the existing control artwork in the browser. GEX still handles input.")
        self._build_widget_core(item, widget_type)
        if not self._multi:
            from .widget_outputs import widget_output_is_mapped, widget_triggers

            bindings_button = QDataPushButton(
                "Input Bindings…", parent=self._host,
                clicked=button_callback(self._edit_widget_bindings, item["id"]),
            )
            mapped_icon = gremlin.util.load_icon("mdi.checkbox-blank-circle", qta_color=Color().activeColor())

            def update_bindings_icon():
                current = self.scene.widget_by_id(item["id"])
                if alive(bindings_button):
                    mapped = current is not None and widget_has_input_bindings(current)
                    bindings_button.setIcon(mapped_icon if mapped else QtGui.QIcon())

            update_bindings_icon()
            self._live_fields.append(update_bindings_icon)
            form.addRow(bindings_button)
            if widget_type in BUTTON_WIDGET_TYPES or widget_type == "custom_button":
                if annunciator_button_mode(item) != "indicator":
                    form.addRow(QDataPushButton("Button sounds…", parent=self._host,
                                clicked=button_callback(self._edit_button_sounds, item["id"])))
            triggers = tuple(widget_triggers(item))
            if triggers:
                button = QDataPushButton(
                    "Output mappings…", parent=self._host,
                    clicked=button_callback(self._edit_widget_outputs, item["id"]),
                )
                if any(widget_output_is_mapped(item, trigger) for trigger in triggers):
                    button.setIcon(mapped_icon)
                form.addRow(button)
        self._build_visibility(item, conditions=self._multi)
        if widget_type == "ocr":
            self._ocr_appearance(self._section("Appearance"), item)
            return

        if widget_type == "segment_display":
            self._build_segment_appearance(item)
            return

        label_form = self._section("Label")
        show_mode = widget_type == "label" and bool((item.get("style") or {}).get("show_current_mode"))
        if not self._multi:
            if show_mode:
                from .bindings import current_profile_mode

                label = _multiline_text_field(current_profile_mode(), self._host, lines=2)
                label.setReadOnly(True)
                label.setToolTip("This label follows the active profile mode. Uncheck Show current mode to type your own text.")
            else:
                label = _multiline_text_field(item.get("label") or "", self._host, lines=3)
                label.editingFinished.connect(lambda wid=item["id"], w=label: self._update(wid, label=w.text()))
            text_title = "Label" if widget_type in ("stopwatch", "sys_stats") else "Text"
            if widget_type == "stopwatch":
                label.setToolTip("Title shown at the top of the stopwatch when Show label is on. Shift+Enter for a new line.")
            label_form.addRow(text_title, label)
        if not show_mode:
            self._style_bool(label_form, item, "show_label", "Show label")
        if widget_type == "label":
            mode_box = QtWidgets.QCheckBox(self._host)
            mode_box.setChecked(show_mode)
            mode_box.setToolTip(
                "Replace this label’s text with the profile mode that is currently active. "
                "It updates live when you change edit mode, or when the runtime mode changes while the profile is running."
            )
            mode_box.toggled.connect(lambda v, wid=item["id"]: self._set_show_current_mode(wid, bool(v)))
            label_form.addRow("Show current mode", mode_box)
            if show_mode:
                hint = QtWidgets.QLabel("Updates live: edit mode now, runtime mode while the profile is running.", self._host)
                hint.setWordWrap(True)
                label_form.addRow(hint)
        if widget_type == "stopwatch":
            # Keep every label control together, then a separate Timer block.
            self._style_font(label_form, item, prefix="caption_", title="Label font")
            self._style_color(label_form, item, "caption_font_color", "Label color")
            self._slider_int(
                label_form,
                "Label offset X",
                int(item["style"].get("label_offset_x") or 0),
                -400,
                400,
                lambda v, wid=item["id"]: self._style(wid, label_offset_x=int(v)),
            )
            self._slider_int(
                label_form,
                "Label offset Y",
                int(item["style"].get("label_offset_y") or 0),
                -400,
                400,
                lambda v, wid=item["id"]: self._style(wid, label_offset_y=int(v)),
            )
            timer_form = self._section("Timer")
            self._style_font(timer_form, item, title="Timer font")
            self._style_color(timer_form, item, "font_color", "Timer color")
        else:
            self._style_label_fonts(label_form, item, widget_type)
            self._slider_int(
                label_form,
                "Label offset X",
                int(item["style"].get("label_offset_x") or 0),
                -400,
                400,
                lambda v, wid=item["id"]: self._style(wid, label_offset_x=int(v)),
            )
            self._slider_int(
                label_form,
                "Label offset Y",
                int(item["style"].get("label_offset_y") or 0),
                -400,
                400,
                lambda v, wid=item["id"]: self._style(wid, label_offset_y=int(v)),
            )
        if widget_type == "label":
            self._style_color(label_form, item, "fill", "Fill")
            self._border_appearance(label_form, item)

        look = self._section("Appearance")
        self._build_palettes(look, item)
        self._opacity_slider(look, item)
        if widget_type == "button":
            if button_uses_shape_path(item):
                self._shape_appearance(look, item, for_button=True)
            else:
                shape = _enum_radios(
                    [("Rounded", "rounded"), ("Rect", "rect"), ("Circle", "circle"), ("Pill", "pill")],
                    item["style"].get("shape") or "rounded",
                    lambda v, wid=item["id"]: self._style(wid, shape=v),
                )
                look.addRow("Shape", shape)
                self._style_color(look, item, "fill", "Off fill")
                self._style_color(look, item, "fill_on", "On fill")
            self._style_image_file(look, item, "image_path", "Off image")
            self._style_image_file(look, item, "image_path_on", "On image")
            self._style_bool(
                look,
                item,
                "image_keep_aspect",
                "Keep image aspect",
                tooltip="Fit the off/on image inside the button. Off stretches it to the button size.",
            )
        elif widget_type in STATUS_PUSH_BUTTON_TYPES:
            gps = widget_type == "gps_button"
            if not gps:
                self._hardware_style(look, item)
            self._preset_color_field(
                look, item, "fill", "Cap color", GPS_BUTTON_COLOR_PRESETS if gps else PUSH_BUTTON_COLOR_PRESETS,
            )
            indicator = push_button_indicator(item)
            combo = QDataComboBox(parent=self._host)
            for value, title in PUSH_BUTTON_INDICATOR_STYLES.items():
                combo.addItem(title, value)
            combo.setCurrentIndex(combo.findData(indicator or "none"))
            combo.currentIndexChanged.connect(
                lambda _index, wid=item["id"]: self._style(wid, gps_indicator=combo.currentData(), rebuild=True)
            )
            look.addRow("Status light", combo)
            if indicator:
                if indicator == "annunciator":
                    mode = QDataComboBox(parent=self._host)
                    for value, title in ANNUNCIATOR_BUTTON_MODES.items():
                        mode.addItem(title, value)
                    mode.setCurrentIndex(mode.findData(annunciator_button_mode(item) or "momentary"))
                    mode.currentIndexChanged.connect(
                        lambda _index, wid=item["id"]: self._style(wid, annunciator_button_mode=mode.currentData(), rebuild=True)
                    )
                    look.addRow("Button mode", mode)
                    if widget_type == "gps_button":
                        self._style_bool(look, item, "svg_annunciator", "Animated SVG on web panels", default=True)
                    self._style_bool(look, item, "annunciator_round", "Round face",
                                     tooltip="Center a circular face inside the widget. Clear for a square or rectangle.")
                    effect = QDataComboBox(parent=self._host)
                    for key, title in ANNUNCIATOR_LENSES.items():
                        effect.addItem(title, key)
                    effect.setCurrentIndex(max(0, effect.findData(item["style"].get("annunciator_effect", "classic"))))
                    effect.currentIndexChanged.connect(
                        lambda _index, wid=item["id"]: self._style(wid, annunciator_effect=effect.currentData())
                    )
                    look.addRow("Lens effect", effect)
                    self._opacity_slider(look, item, icon=True)
                    if item["style"].get("blink_transition_only"):
                        self._style_bool(look, item, "blink_transition_only", "Blink on transition only",
                                         tooltip="Legacy setting. Treat only transition values as on for lamp triggers.")
                    self._style_image_file(look, item, "image_path", "Icon")
                    hint = QtWidgets.QLabel("Clear Show label for an icon alone. With text, the icon sits above it.", self._host)
                    hint.setWordWrap(True)
                    look.addRow(hint)
                    self._preset_color_field(look, item, "annunciator_lens", "Not-lit lens color", {
                        "Frosted gray": DEFAULT_ANNUNCIATOR_LENS, "Warm ivory": "#d4ccaf", "Smoke": "#7c858b",
                    })
                lamp_colors = {"Gray": PUSH_BUTTON_COLOR_PRESETS["Gray plastic"], **LED_COLOR_PRESETS}
                if indicator == "annunciator":
                    lamp_colors = {f"Lit {name}": color for name, color in ANNUNCIATOR_COLORS.items()}
                    lamp_colors.update(Orange=LED_COLOR_PRESETS["Orange"], Gray=PUSH_BUTTON_COLOR_PRESETS["Gray plastic"])
                self._preset_color_field(look, item, "gps_indicator_color", "Light color", lamp_colors)
                status = item.get("binding_y") or {}
                if indicator == "annunciator" or status.get("source") in MESSAGE_INPUT_SOURCES:
                    self._preset_color_field(look, item, "gps_transition_color", "Transition color", LED_COLOR_PRESETS)
                if indicator == "annunciator":
                    self._build_blink(item)
            return
        elif widget_type == "display_button":
            self._style_image_file(look, item, "image_path", "Icon")
            self._style_image_file(look, item, "image_path_on", "Pressed icon")
            self._style_color(look, item, "fill", "Screen color")
            self._style_color(look, item, "fill_on", "Pressed screen color")
            return
        elif widget_type == "backlit_label":
            finish = item["style"].get("backlight_style", "face")
            look.addRow("Style", _enum_radios(
                [("Lit face", "face"), ("Laser-cut text", "laser")],
                finish,
                lambda value, wid=item["id"]: self._style(wid, backlight_style=value, rebuild=True),
            ))
            self._preset_color_field(look, item, "fill_on", "Backlight color", LED_COLOR_PRESETS)
            if finish == "laser":
                self._style_color(look, item, "fill", "Metal color")
            self._style_bool(look, item, "backlight_default", "Light when unbound")
            return
        elif widget_type in ROCKER_WIDGET_TYPES:
            self._hardware_style(look, item)
            gear = widget_type == "rocker_2way" and item["style"].get("aircraft_landing_gear")
            if not gear:
                self._orientation_combo(look, item)
            self._style_color(look, item, "fill", "Handle color" if gear else "Rocker color")
            self._style_color(look, item, "border", "Recess color")
            return
        elif widget_type == "thumbwheel":
            self._orientation_combo(look, item)
            self._style_bool(look, item, "thumbwheel_self_center", "Return to center",
                             tooltip="Recenter the wheel on release without sending additional encoder detents.")
            self._style_bool(look, item, "thumbwheel_press", "Press mode",
                             tooltip="Enable a separate momentary push button in the center of the wheel.")
            self._style_bool(look, item, "knob_ridges", "Ridges")
            return
        elif widget_type in (*ROTARY_WIDGET_TYPES, *SELECTOR_KNOB_TYPES):
            self._hardware_style(look, item)
            self._preset_color_field(look, item, "fill", "Knob color", {"Aircraft gray": "#666a70", "Black": "#24272b"})
            if widget_type == "dual_shaft_knob":
                self._preset_color_field(
                    look, item, "outer_ring_color", "Outer ring color", KNOB_RING_COLOR_PRESETS, fallback_key="fill",
                )
                self._preset_color_field(
                    look, item, "inner_ring_color", "Inner ring color", KNOB_RING_COLOR_PRESETS, fallback_key="fill",
                )
            if widget_type in ROTARY_WIDGET_TYPES:
                self._style_bool(look, item, "knob_ridges", "Ridges")
            elif widget_type == "selector_knob":
                positions = QtWidgets.QLineEdit(", ".join(selector_labels(item["style"])), self._host)
                positions.setToolTip("Enter 2–12 position labels, separated by commas, in counterclockwise-to-clockwise order.")
                positions.editingFinished.connect(lambda wid=item["id"]: self._set_selector_labels(wid, positions))
                look.addRow("Position labels", positions)
            return
        elif widget_type == "cockpit_panel":
            self._hardware_style(look, item)
            self._style_color(look, item, "fill", "Panel color")
            fasteners = QDataComboBox(
                parent=self._host,
                source=[("Raised screws", "raised"), ("A320 recessed screws", "recessed"), ("Flush screws", "flush")],
                value=item["style"].get("panel_screw_style"),
                callback=lambda value, wid=item["id"]: self._style(wid, panel_screw_style=value, rebuild=True),
            )
            look.addRow("Corner style", fasteners)
            self._style_bool(look, item, "panel_screws", "Corner screws")
            if item["style"].get("panel_screw_style") == "flush":
                self._style_bool(look, item, "panel_mount_holes", "Mounting holes")
                self._style_bool(look, item, "panel_mount_caps", "Metal rivets")
            return
        elif widget_type == "led":
            self._build_led_appearance(look, item)
            return
        elif widget_type in TAPE_WIDGET_TYPES:
            self._tape_appearance(look, item)
            return
        elif widget_type == "toggle":
            self._orientation_combo(look, item, default="horizontal")
            self._style_color(look, item, "fill", "Off fill")
            self._style_color(look, item, "fill_on", "On fill")
            self._style_color(look, item, "indicator", "Knob")
            self._indicator_shape(look, item)
        elif widget_type == "axis_bar":
            self._orientation_combo(look, item)
            self._style_color(look, item, "fill", "Fill")
            self._style_color(look, item, "indicator", "Dot")
            self._style_float(look, item, "indicator_size", "Dot size", 2, 80)
            self._indicator_shape(look, item)
            self._style_bool(look, item, "show_dot_shadow", "Dot shadow")
            self._style_bool(look, item, "show_dot_crosshair", "Lines through dot")
            self._grid_appearance(look, item)
            self._crosshair_appearance(look, item)
        elif widget_type == "axis_radio":
            self._orientation_combo(look, item, default="horizontal")
            steps = QtWidgets.QSpinBox(self._host)
            steps.setRange(2, 32)
            steps.setValue(int(item["style"].get("radio_steps") or 5))
            steps.valueChanged.connect(lambda v, wid=item["id"]: self._style(wid, radio_steps=int(v)))
            look.addRow("Steps", steps)
            self._style_color(look, item, "fill", "Off fill")
            self._style_color(look, item, "fill_on", "On fill")
            self._style_bool(look, item, "invert_display", "Invert")
        elif widget_type == "axis_fader":
            self._orientation_combo(look, item)
            self._style_color(look, item, "fill", "Track")
            self._style_color(look, item, "fill_bar", "Fill")
            self._style_color(look, item, "fill_on", "Thumb")
            self._style_color(look, item, "grid", "Rungs")
            steps = QtWidgets.QSpinBox(self._host)
            steps.setRange(3, 32)
            steps.setValue(int(item["style"].get("radio_steps") or 8))
            steps.valueChanged.connect(lambda v, wid=item["id"]: self._style(wid, radio_steps=int(v)))
            look.addRow("Rungs", steps)
            thumb = QtWidgets.QDoubleSpinBox(self._host)
            thumb.setRange(0, 80)
            thumb.setSingleStep(1)
            thumb.setSpecialValueText("One rung")
            thumb.setValue(float(item["style"].get("indicator_size") or 0))
            thumb.valueChanged.connect(lambda v, wid=item["id"]: self._style(wid, indicator_size=float(v)))
            look.addRow("Thumb size", thumb)
            self._style_bool(look, item, "invert_display", "Invert")
        elif widget_type in ("axis_radial", "axis_dial"):
            self._style_color(look, item, "track", "Track")
            self._style_color(look, item, "fill_bar", "Arc")
            self._style_color(look, item, "grid", "Ticks")
            self._style_float(look, item, "needle_width", "Arc width", 4, 40)
            ticks = QtWidgets.QSpinBox(self._host)
            ticks.setRange(2, 48)
            ticks.setValue(int(item["style"].get("radio_steps") or 11))
            ticks.valueChanged.connect(lambda v, wid=item["id"]: self._style(wid, radio_steps=int(v)))
            look.addRow("Ticks", ticks)
            self._style_bool(look, item, "invert_display", "Invert")
        elif widget_type == "axis_encoder":
            self._style_color(look, item, "fill", "Off fill")
            self._style_color(look, item, "fill_on", "On fill")
            self._style_color(look, item, "grid", "Ticks")
            ring = QtWidgets.QDoubleSpinBox(self._host)
            ring.setRange(0, 80)
            ring.setSingleStep(1)
            ring.setSpecialValueText("Auto")
            ring.setValue(float(item["style"].get("needle_width") or 0))
            ring.valueChanged.connect(lambda v, wid=item["id"]: self._style(wid, needle_width=float(v)))
            look.addRow("Ring thickness", ring)
            ticks = QtWidgets.QSpinBox(self._host)
            ticks.setRange(4, 48)
            ticks.setValue(int(item["style"].get("radio_steps") or 16))
            ticks.valueChanged.connect(lambda v, wid=item["id"]: self._style(wid, radio_steps=int(v)))
            look.addRow("Steps", ticks)
            self._style_bool(look, item, "invert_display", "Invert")
        elif widget_type == "axis_paddle":
            self._style_color(look, item, "fill", "Off fill")
            self._style_color(look, item, "fill_on", "On fill")
            self._style_color(look, item, "indicator", "Pivot")
            self._style_float(look, item, "indicator_size", "Pivot size", 4, 80)
            self._style_bool(look, item, "invert_display", "Invert")
        elif widget_type in ("axis_stick_square", "axis_stick_circle", "axis_crosshair", "hat"):
            self._style_color(look, item, "fill", "Fill")
            self._style_color(look, item, "indicator", "Dot")
            self._style_float(look, item, "indicator_size", "Dot size", 2, 80)
            if widget_type == "hat":
                self._crosshair_appearance(look, item, show_toggle=False)
            else:
                self._indicator_shape(look, item)
                self._style_bool(look, item, "show_dot_shadow", "Dot shadow")
                self._style_bool(look, item, "show_dot_crosshair", "Lines through dot")
                if widget_type in ("axis_stick_circle", "axis_crosshair"):
                    self._angle_step_combo(look, item)
                    rings = QtWidgets.QSpinBox(self._host)
                    rings.setRange(1, 8)
                    rings.setValue(int(item["style"].get("ring_count") or 3))
                    rings.valueChanged.connect(lambda v, wid=item["id"]: self._style(wid, ring_count=int(v)))
                    look.addRow("Rings", rings)
                self._grid_appearance(look, item)
                self._crosshair_appearance(look, item)
        elif widget_type == "axis_xyz":
            self._style_color(look, item, "fill", "Fill")
            self._xyz_look(look, item)
        elif widget_type == "axis_polar":
            self._style_color(look, item, "fill", "Fill")
            self._polar_look(look, item)
        elif widget_type == "axis_ternary":
            self._style_color(look, item, "fill", "Fill")
            self._ternary_look(look, item)
        elif widget_type == "axis_radar":
            self._style_color(look, item, "fill", "Fill")
            self._radar_look(look, item)
        elif widget_type == "switch_4way":
            self._switch_cardinal_appearance(look, item, include_orientation=False)
        elif widget_type == "switch_2way":
            self._switch_cardinal_appearance(look, item, include_orientation=True)
        elif widget_type == "switch_3way":
            self._orientation_combo(look, item)
            self._style_color(look, item, "fill", "Housing")
            self._style_color(look, item, "fill_on", "Active fill")
        elif widget_type in ("shape", "panel"):
            self._shape_appearance(look, item)
        elif widget_type in ("image", "svg"):
            self._image_look(look, item)
        elif widget_type == "application":
            self._application_look(look, item)
        elif widget_type == "remote_view":
            self._remote_view_look(look, item)
        elif widget_type == "streamdeck":
            self._streamdeck_look(look, item)
        elif widget_type == "axis_mouse":
            self._mouse_look(look, item)
        elif widget_type == "axis_graph":
            self._graph_look(look, item)
        elif widget_type == "history":
            self._style_color(look, item, "fill", "Fill")
            self._style_color(look, item, "indicator", "Sparkline")
        elif widget_type == "axis_bars":
            self._bars_look(look, item)
        elif widget_type == "sys_stats":
            self._stats_look(look, item)
        elif widget_type == "stopwatch":
            self._stopwatch_look(look, item)
        elif widget_type == "input_display":
            self._input_display_look(look, item)
        elif widget_type != "label":
            self._style_color(look, item, "fill", "Fill")

        self._append_shared_appearance(look, item, widget_type)

    def _build_widget_core(self, item: dict, widget_type: str):
        """Identity / source / behavior controls sit under Geometry, not Appearance."""
        from .model import METER_POLL_WIDGET_TYPES, meter_poll_interval_ms

        if widget_type in METER_POLL_WIDGET_TYPES and not self._multi:
            button = QDataPushButton(
                f"{meter_poll_interval_ms(item):,} ms…",
                tooltip="Configure how often this widget reads its inputs.",
                clicked=button_callback(self._configure_meter_polling, item["id"]),
            )
            self._section("Polling").addRow("Interval", button)
        if widget_type == "application":
            self._application_source(self._section("Application"), item)
        elif widget_type == "remote_view":
            self._remote_view_source(self._section("Remote"), item)
        elif widget_type == "streamdeck":
            self._streamdeck_source(self._section("Stream Deck"), item)
        elif widget_type == "browser":
            self._browser_source(self._section("Browser"), item)
        elif widget_type == "efb":
            self._efb_source(self._section("EFB Pack"), item)
        elif widget_type in ("image", "svg"):
            self._image_source(self._section("SVG" if widget_type == "svg" else "Image"), item)
        elif widget_type == "custom_gauge" and not self._multi:
            gauge = self._section("Gauge")

            def gauge_settings():
                return (self.scene.widget_by_id(item["id"]) or item)["style"]["gauge"]

            smooth = QDataCheckbox(
                "Smooth needle movement",
                value=gauge_settings()["needle_motion"] == "smooth",
                tooltip="Animate all needles between readings. Clear to move instantly.",
                parent=self._host,
            )
            smooth.toggled.connect(lambda checked: self._style(
                item["id"], gauge={**gauge_settings(), "needle_motion": "smooth" if checked else "instant"},
            ))
            self._bind_live(smooth, lambda: gauge_settings()["needle_motion"] == "smooth")
            gauge.addRow(smooth)
            edit = QDataPushButton(
                "Edit Gauge…", parent=self._host, clicked=button_callback(self._edit_gauge, item["id"])
            )
            gauge.addRow(edit)
        elif widget_type == "custom_button" and not self._multi:
            edit = QDataPushButton(
                "Edit Button…", parent=self._host, clicked=button_callback(self._edit_custom_button, item["id"])
            )
            self._section("Button").addRow(edit)
        elif widget_type == "axis_mouse":
            self._mouse_source(self._section("Mouse"), item)
        elif widget_type == "axis_graph":
            self._graph_source(self._section("Graph"), item)
        elif widget_type == "history":
            self._history_source(self._section("History"), item)
        elif widget_type == "axis_bars":
            self._bars_source(self._section("Bars"), item)
        elif widget_type == "led" and not self._multi:
            self._build_led_settings(item)
        elif widget_type == "sys_stats":
            self._stats_source(self._section("Stats"), item)
        elif widget_type == "input_display":
            self._input_display_source(self._section("Input display"), item)
        elif widget_type == "axis_paddle":
            self._paddle_source(self._section("Paddle"), item)
        elif widget_type == "stopwatch":
            self._stopwatch_source(self._section("Stopwatch"), item)
        elif widget_type == "ocr":
            self._ocr_source(self._section("OCR"), item)
        elif widget_type == "hat":
            self._hat_source(self._section("Hat"), item)

    def _edit_widget_bindings(self, widget_id):
        from .binding_dialog import WidgetBindingsDialog

        item = self.scene.widget_by_id(widget_id)
        if item is None or gremlin.shared_state.is_running:
            return
        dialog = WidgetBindingsDialog(self.scene, item, self.window())
        dialog.exec()
        dialog.deleteLater()
        self.rebuild()

    def _edit_widget_outputs(self, widget_id):
        from .mapping_dialog import OverlayMappingDialog
        from .widget_outputs import widget_triggers

        item = self.scene.widget_by_id(widget_id)
        if item is None or not gremlin.shared_state.current_profile or gremlin.shared_state.is_running:
            return
        triggers = tuple(widget_triggers(item))
        if not triggers:
            return
        dialog = OverlayMappingDialog(item, parent=self.window(), triggers=triggers)
        dialog.exec()
        self.scene.apply_widget_update(widget_id, containers=dict(item.get("containers") or {}))
        dialog.deleteLater()
        self.rebuild()

    def _configure_meter_polling(self, widget_id):
        from .model import METER_POLL_MAX_MS, METER_POLL_MIN_MS, meter_poll_interval_ms

        if gremlin.shared_state.is_running:
            return
        item = self.scene.widget_by_id(widget_id)
        if item is None:
            return
        dialog = QtWidgets.QDialog(self.window())
        dialog.setWindowTitle("Widget polling interval")
        layout = QtWidgets.QVBoxLayout(dialog)
        delay = QDelayWidget(
            value=meter_poll_interval_ms(item),
            min_value_seconds=METER_POLL_MIN_MS / 1000,
            max_value_seconds=METER_POLL_MAX_MS / 1000,
            label="Interval (ms)",
        )
        layout.addWidget(delay)
        buttons = QDataDialogButtonBox(
            QtWidgets.QDialogButtonBox.StandardButton.Ok | QtWidgets.QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(lambda: delay.isValid() and dialog.accept())
        buttons.rejected.connect(dialog.reject)
        layout.addWidget(buttons)
        if dialog.exec() != QtWidgets.QDialog.DialogCode.Accepted or gremlin.shared_state.is_running:
            return
        if self.scene.widget_by_id(widget_id) is item and delay.value() != meter_poll_interval_ms(item):
            self.scene.push_undo()
            self.scene.apply_widget_update(widget_id, style={"poll_interval_ms": int(delay.value())})
            self.rebuild()

    def _edit_gauge(self, widget_id):
        from .gauge_designer import GaugeDesigner

        self._edit_designed_widget(widget_id, GaugeDesigner, "gauge")

    def _edit_button_sounds(self, widget_id):
        from .button_sounds import button_states, choose_sounds, default_sample

        item = self.scene.widget_by_id(widget_id)
        if not item:
            return
        states = button_states(item)
        current = {key: item["style"].get("sound_" + key) for key in states}
        defaults = {key: default_sample(item, key) for key in states}
        sounds = choose_sounds(self, states, current, defaults)
        if sounds is not None:
            self._style(widget_id, **{"sound_" + key: value for key, value in sounds.items()})

    def _edit_custom_button(self, widget_id):
        from .button_designer import ButtonDesigner

        self._edit_designed_widget(widget_id, ButtonDesigner, "button_design")

    def _edit_designed_widget(self, widget_id, designer, style_key):
        if gremlin.shared_state.is_running:
            return
        item = self.scene.widget_by_id(widget_id)
        if item is None:
            return
        dialog = designer(self.scene, item, parent=self.window())
        if dialog.exec() != QtWidgets.QDialog.DialogCode.Accepted:
            return
        if gremlin.shared_state.is_running or self.scene.widget_by_id(widget_id) is not item:
            return
        updated = dialog.result_widget()
        if updated == item:
            return
        self.scene.push_undo()
        self.scene.apply_widget_update(
            widget_id, name=updated["name"], w=updated["w"], h=updated["h"],
            style={style_key: updated["style"][style_key]},
        )

    def _build_mixed(self, items: list[dict]):
        types = {item.get("type") for item in items}
        item = items[0]
        form = self._section("Geometry")
        form.addRow("Selection", QtWidgets.QLabel(f"{len(items)} grouped widgets", self._host))
        form.addRow("Types", QtWidgets.QLabel(", ".join(sorted(((t or "").replace("_", " ") for t in types))), self._host))
        for key, lo, hi in (("w", 8, 4000), ("h", 8, 4000), ("z", -100, 100)):
            spin = QtWidgets.QSpinBox(self._host)
            spin.setRange(lo, hi)
            spin.setValue(int(self._common_field(lambda w, k=key: int(w.get(k) or 0), int(item.get(key) or 0))))
            spin.valueChanged.connect(lambda v, k=key, wid=item["id"]: self._update(wid, **{k: int(v)}))
            form.addRow(key.upper(), spin)
        self._rotation_slider(form, item)
        self._lock_position_row(form, item)
        self._style_bool(
            form,
            item,
            "auto_scale_font",
            "Scale font with size",
            tooltip="Keep every font on this widget (label, caption, timer, axis labels, …) at the same relative size when the widget is resized.",
        )
        if len(types) == 1:
            self._build_widget_core(item, canonical_widget_type(next(iter(types))))
        self._build_visibility(item)

        label_form = self._section("Label")
        self._style_bool(label_form, item, "show_label", "Show label")
        meter_types = {canonical_widget_type(t) for t in types}
        if meter_types == {"stopwatch"}:
            self._style_font(label_form, item, prefix="caption_", title="Label font")
            self._style_color(label_form, item, "caption_font_color", "Label color")
            self._slider_int(
                label_form,
                "Label offset X",
                int(item["style"].get("label_offset_x") or 0),
                -400,
                400,
                lambda v, wid=item["id"]: self._style(wid, label_offset_x=int(v)),
            )
            self._slider_int(
                label_form,
                "Label offset Y",
                int(item["style"].get("label_offset_y") or 0),
                -400,
                400,
                lambda v, wid=item["id"]: self._style(wid, label_offset_y=int(v)),
            )
            timer_form = self._section("Timer")
            self._style_font(timer_form, item, title="Timer font")
            self._style_color(timer_form, item, "font_color", "Timer color")
        else:
            if meter_types <= {"sys_stats", "stopwatch"} and len(meter_types) == 1:
                self._style_label_fonts(label_form, item, next(iter(meter_types)))
            else:
                self._style_font(label_form, item)
                self._style_color(label_form, item, "font_color", "Font color")
            self._slider_int(
                label_form,
                "Label offset X",
                int(item["style"].get("label_offset_x") or 0),
                -400,
                400,
                lambda v, wid=item["id"]: self._style(wid, label_offset_x=int(v)),
            )
            self._slider_int(
                label_form,
                "Label offset Y",
                int(item["style"].get("label_offset_y") or 0),
                -400,
                400,
                lambda v, wid=item["id"]: self._style(wid, label_offset_y=int(v)),
            )

        look = self._section("Appearance")
        if len(types) == 1:
            self._build_palettes(look, item)
        self._opacity_slider(look, item)
        self._style_color(look, item, "fill", "Fill")
        if types <= {"button"}:
            self._style_color(look, item, "fill_on", "On fill")
        if types <= {"toggle"}:
            self._orientation_combo(look, item, default="horizontal")
            self._style_color(look, item, "fill_on", "On fill")
            self._style_color(look, item, "indicator", "Knob")
            self._indicator_shape(look, item)
        if types <= {"switch_4way", "switch_2way", "switch_3way"}:
            self._style_color(look, item, "fill_on", "Active fill")
        if types <= {"switch_4way", "switch_2way"}:
            self._switch_cardinal_appearance(look, item, include_orientation=("switch_2way" in types))
        elif types <= {"switch_3way"}:
            self._orientation_combo(look, item)
        if types <= {"axis_bar", "axis_radio", "axis_fader"}:
            self._orientation_combo(look, item)
        if types <= {"axis_stick_circle", "axis_crosshair"}:
            self._angle_step_combo(look, item)
        if types <= {"axis_bar", "axis_stick_square", "axis_stick_circle", "axis_crosshair"}:
            self._style_color(look, item, "indicator", "Dot")
            self._indicator_shape(look, item)
            self._style_bool(look, item, "show_dot_shadow", "Dot shadow")
            self._style_bool(look, item, "show_dot_crosshair", "Lines through dot")
            self._grid_appearance(look, item)
            self._crosshair_appearance(look, item)
        if types <= {"axis_xyz"}:
            self._xyz_look(look, item)
        if types <= {"axis_polar"}:
            self._polar_look(look, item)
        if types <= {"axis_ternary"}:
            self._ternary_look(look, item)
        if types <= {"axis_radar"}:
            self._radar_look(look, item)
        invert_types = {
            "axis_bar",
            "axis_radio",
            "axis_fader",
            "axis_radial",
            "axis_encoder",
            "axis_paddle",
            "axis_dial",
        }
        if types <= invert_types:
            self._style_bool(look, item, "invert_display", "Invert")
        if types <= {"axis_bar"}:
            self._axis_appearance(look, item, self._bar_label_ends(item), invert=False)
        elif types <= {"axis_stick_square", "axis_stick_circle", "axis_crosshair", "hat", "switch_4way"}:
            self._axis_appearance(look, item)
        elif types <= {"switch_2way", "switch_3way"}:
            self._axis_appearance(look, item, "ns")
        if not types.intersection(set(NO_DEADZONE_WIDGET_TYPES)):
            self._deadzone_field(look, item)
        if types <= {"button"}:
            self._border_appearance(look, item, colors=(("border", "Off border"), ("border_on", "On border")))
        elif types <= {"toggle"}:
            self._border_appearance(
                look,
                item,
                colors=(("border", "Off border"), ("border_on", "On border")),
                include_radius=True,
            )
        elif types <= {"input_display"}:
            self._border_appearance(look, item, colors=(("border", "Off border"), ("border_on", "On border")))
        elif types <= {"axis_radio"}:
            self._border_appearance(look, item, colors=(("border", "Off border"), ("border_on", "Active border")), include_radius=False)
        elif types <= {"switch_2way", "switch_3way", "switch_4way"}:
            self._border_appearance(
                look,
                item,
                colors=(("border", "Off border"), ("border_on", "Active border")),
                include_radius=not types <= {"switch_4way"},
            )
        else:
            include_radius = not types <= set(NO_CORNER_RADIUS_TYPES) and not types <= {"switch_4way"}
            self._border_appearance(look, item, include_radius=include_radius)
        self._style_widget_shadow(look, item)
        self._build_blink(item)

    def _visibility_for(self, item: dict) -> dict:
        return normalize_visibility(item.get("visibility") if isinstance(item.get("visibility"), dict) else default_visibility())

    def _visibility_summary(self, vis: dict) -> str:
        phrases = [self._visibility_condition_phrase(cond) for cond in vis.get("conditions") or []]
        if not phrases:
            return "Always shown on the live overlay (no conditions)."
        expression = str(vis.get("expression") or "").strip()
        if expression:
            return f"Shown when {expression}."
        operation = vis.get("join") or "all"
        if operation not in ("all", "any"):
            return f"Shown when {effective_visibility_expression(vis)}."
        join = " and " if operation == "all" else " or "
        return f"If {join.join(phrases)} then display."

    def _visibility_condition_phrase(self, cond: dict) -> str:
        kind = str(cond.get("kind") or "mode").casefold()
        on = str(cond.get("when") or "on").casefold() != "off"
        if kind == "variable":
            name = overlay_variable_name(cond.get("variable_name")) or "(pick a variable)"
            token = overlay_variable_token(name) if overlay_variable_name(cond.get("variable_name")) else name
            test = normalize_visibility_variable_test(cond.get("variable_test"))
            if test == "not_empty":
                return f"variable {token} is not empty"
            needle = str(cond.get("variable_value") if cond.get("variable_value") is not None else "")
            if test == "contain":
                return f"variable {token} contains {needle!r}"
            return f"variable {token} equals {needle!r}"
        if kind == "mode":
            _mid, name = resolve_overlay_mode(cond.get("mode_id"), cond.get("mode_name"))
            name = name or str(cond.get("mode_name") or "").strip() or "(pick a mode)"
            return f"mode {name} is {'current' if on else 'not current'}"
        if kind == "state":
            state = find_overlay_state(cond.get("state_id"), cond.get("state_name"))
            name = (state.key if state is not None else str(cond.get("state_name") or "").strip()) or "(pick a state)"
            return f"state {name} is {'on' if on else 'off'}"
        if kind == "keyboard":
            names = []
            for raw in cond.get("keys") or []:
                key = deserialize_overlay_key(raw)
                if key is None:
                    continue
                names.append(gremlin.keyboard.KeyMap.get_name(key) or str(key.name or ""))
            combo = " + ".join(n for n in names if n) or "(pick a key)"
            return f"{combo} is {'pressed' if on else 'released'}"
        if kind in MESSAGE_INPUT_SOURCES:
            label = "Telemetry" if kind == "telemetry" else "OSC"
            address = cond.get(f"{kind}_address") or "(pick an address)"
            return f"{label} {address} is {'on' if on else 'off'}"
        try:
            input_id = int(cond.get("input_id") or 0)
        except (TypeError, ValueError):
            input_id = 0
        device = str(cond.get("device_name") or "").strip()
        if kind in ("vjoy", "vjoy_axis"):
            try:
                vjoy_id = overlay_virtual_key(cond)
            except (TypeError, ValueError):
                vjoy_id = 0
            source = device or (f"Virtual device {vjoy_id}" if isinstance(vjoy_id, int) and vjoy_id else "Virtual")
        else:
            source = device or "physical"
        if kind in AXIS_CONDITION_KINDS:
            axis = f"axis {input_id}" if input_id else "axis (not set)"
            threshold = normalize_axis_threshold(cond.get("axis_threshold"))
            return f"{source} {axis} {cond.get('axis_operator', '>')} {threshold:g}"
        button = f"button {input_id}" if input_id else "button (not set)"
        return f"{source} {button} is {'pressed' if on else 'released'}"

    _condition_preview_title = "Visibility preview"
    _condition_rule_hint = (
        "Each condition gets a letter (A, B, C…). The live overlay hides the widget when the "
        "expression is false. The designer keeps a faded copy so you can still edit it."
    )

    def _build_visibility(self, item: dict, *, master=True, conditions=True):
        form = self._input_configuration_section("Visibility conditions") if not master else self._section("Visibility")
        if master:
            vis_box = QDataCheckbox(parent=self._host)
            self._set_bool_widget(
                vis_box,
                [bool(w.get("visible", True)) for w in self.scene.selected_widgets()] or [bool(item.get("visible", True))],
            )
            vis_box.setToolTip("Master switch. Off hides this widget in the designer and on the live overlay.")
            vis_box.stateChanged.connect(lambda _s, wid=item["id"], box=vis_box: self._on_bool(box, wid, field="visible"))
            form.addRow("Visible", vis_box)
        if not conditions:
            return

        vis = self._visibility_for(item)
        expr = QDataLineEdit(parent=self._host)
        expr.setText(str(vis.get("expression") or ""))
        expr.setPlaceholderText("A AND (B OR C)")
        expr.setToolTip(
            "Use letters A, B, C… for the conditions below. Operators: AND, OR, XOR, NAND, NOR, XNOR, NOT, and parentheses. "
            "Leave empty to use the configured visibility operation."
        )
        expr.editingFinished.connect(lambda wid=item["id"], box=expr: self._set_visibility(wid, expression=box.text()))
        preview = QDataPushButton(
            "Preview",
            tooltip="Show a Venn diagram, boolean algebra, and truth table for this expression.",
            clicked=button_callback(lambda it, box: self._preview_visibility(it, box.text()), item, expr),
        )
        expr_row = QtWidgets.QWidget(self._host)
        expr_layout = QtWidgets.QHBoxLayout(expr_row)
        expr_layout.setContentsMargins(0, 0, 0, 0)
        expr_layout.addWidget(expr, 1)
        expr_layout.addWidget(preview)
        self._build_visibility_operation(form, item, vis, expr)
        form.addRow("Expression", expr_row)

        ops = QDataPushButton(
            "Boolean operators",
            tooltip="Show AND, OR, XOR, NAND, NOR, XNOR, and NOT with gate symbols, Venn diagrams, and truth tables.",
            clicked=self._show_boolean_operators,
        )
        form.addRow("", ops)

        hint = QtWidgets.QLabel(self._visibility_summary(vis), self._host)
        hint.setWordWrap(True)
        form.addRow(hint)
        note = QtWidgets.QLabel(
            self._condition_rule_hint,
            self._host,
        )
        note.setWordWrap(True)
        form.addRow(note)

        for cond in vis.get("conditions") or []:
            box = self._visibility_condition_box(item, cond, configuration=form)
            if box is not None:
                form.addRow(box)

        add_kind = QDataComboBox()
        add_kind.addItem("Mode", "mode")
        add_kind.addItem("State", "state")
        add_kind.addItem("Variable", "variable")
        add_kind.addItem("Physical button", "physical")
        add_kind.addItem("Virtual button", "vjoy")
        add_kind.addItem("Keyboard/mouse", "keyboard")
        add_kind.addItem("Game telemetry", "telemetry")
        add_kind.addItem("OSC", "osc")
        add_btn = Buttons.getAddWidget(
            label="Add condition",
            tooltip="Add a mode, state, variable, or input. It is assigned the next letter (A, B, C…).",
            callback=button_callback(
                lambda wid, box: self._add_visibility_condition(wid, str(box.currentData() or "mode")),
                item["id"],
                add_kind,
            ),
        )
        add_row = QtWidgets.QWidget(self._host)
        add_layout = QtWidgets.QHBoxLayout(add_row)
        add_layout.setContentsMargins(0, 0, 0, 0)
        add_layout.addWidget(add_kind, 1)
        add_layout.addWidget(add_btn)
        form.addRow("Add", add_row)

    def _build_visibility_operation(self, form, item, visibility, expression):
        pass

    def _visibility_condition_box(self, item: dict, cond: dict, *, configuration=None) -> QtWidgets.QGroupBox:
        letter = str(cond.get("letter") or "").strip().upper()
        phrase = self._visibility_condition_phrase(cond)
        box = QtWidgets.QGroupBox(f"{letter} — {phrase}" if letter else phrase, self._host)
        form = QtWidgets.QFormLayout(box)
        form.setLabelAlignment(QtCore.Qt.AlignRight)
        cond_id = str(cond.get("id") or "")
        kind = str(cond.get("kind") or "mode").casefold()

        kind_box = QDataComboBox()
        kinds = (
            ("mode", "Mode"),
            ("state", "State"),
            ("variable", "Variable"),
            ("physical", "Physical button"),
            ("vjoy", "Virtual button"),
            ("keyboard", "Keyboard/mouse"),
            ("telemetry", "Game telemetry"),
            ("osc", "OSC"),
        )
        if kind in AXIS_CONDITION_KINDS:
            # Keep older overlay-only conditions editable in existing layouts.
            kinds += ((kind, "Virtual axis" if kind == "vjoy_axis" else "Physical axis"),)
        for value, label in kinds:
            kind_box.addItem(label, value)
        index = kind_box.findData(kind)
        kind_box.setCurrentIndex(index if index >= 0 else 0)
        kind_box.currentIndexChanged.connect(
            lambda _i, combo=kind_box, wid=item["id"], cid=cond_id: self._set_visibility_condition(
                wid, cid, rebuild=True, kind=str(combo.currentData() or "mode")
            )
        )
        form.addRow("If", kind_box)

        if kind == "variable":
            self._fill_visibility_variable(form, item, cond)
            remove = Buttons.getRemoveWidget(
                label="Remove",
                callback=button_callback(self._remove_visibility_condition, item["id"], cond_id),
            )
            self._place_input_remove(configuration, form, f"Condition {letter}", remove)
            return box

        if kind not in AXIS_CONDITION_KINDS:
            when_opts = [("is current", "on"), ("is not current", "off")] if kind == "mode" else [("is on", "on"), ("is off", "off")]
            when_cur = "off" if str(cond.get("when") or "on").casefold() == "off" else "on"
            when = _enum_radios(
                when_opts,
                when_cur,
                lambda v, wid=item["id"], cid=cond_id: self._set_visibility_condition(wid, cid, when=str(v or "on")),
            )
            form.addRow("When", when)

        if kind == "mode":
            combo = QDataComboBox()
            populate_overlay_mode_combo(combo, cond.get("mode_id"), cond.get("mode_name"))
            combo.currentIndexChanged.connect(
                lambda _i, combo=combo, wid=item["id"], cid=cond_id: self._set_visibility_condition(
                    wid, cid, **{k: v for k, v in overlay_mode_combo_fields(combo).items() if k != "input_type"}
                )
            )
            form.addRow("Mode", combo)
        elif kind == "state":
            combo = QDataComboBox()
            populate_overlay_state_combo(combo, cond.get("state_id"), cond.get("state_name"))
            combo.currentIndexChanged.connect(
                lambda _i, combo=combo, wid=item["id"], cid=cond_id: self._set_visibility_condition(
                    wid, cid, **{k: v for k, v in overlay_state_combo_fields(combo).items() if k != "input_type"}
                )
            )
            form.addRow("State", combo)
        elif kind == "keyboard":
            picker = OverlayKeyCombinationWidget(cond.get("keys") or [])
            picker.overlay_keys_changed.connect(lambda keys, wid=item["id"], cid=cond_id: self._set_visibility_condition(wid, cid, keys=normalize_overlay_keys(keys)))
            form.addRow(picker)
        elif kind in MESSAGE_INPUT_SOURCES:
            add_message_binding_fields(
                form, self._host, cond, kind,
                lambda **fields: self._set_visibility_condition(item["id"], cond_id, **fields),
            )
        else:
            self._fill_visibility_input(form, item, cond)

        if kind in AXIS_CONDITION_KINDS:
            comparison = QDataComboBox()
            comparison.addItems(AXIS_CONDITION_OPERATORS)
            comparison.setCurrentText(cond["axis_operator"])
            threshold = QFloatLineEdit(
                min_range=-1.0, max_range=1.0, step=0.01, decimals=3,
                value=cond["axis_threshold"], parent=self._host,
            )
            threshold.setToolTip("Compare against the normalized axis value from −1 to +1.")
            comparison.currentTextChanged.connect(
                lambda value: self._set_visibility_condition(item["id"], cond_id, axis_operator=value)
            )
            threshold.valueChanged.connect(
                lambda value: self._set_visibility_condition(item["id"], cond_id, axis_threshold=value)
            )
            form.addRow("Comparison", getHContainer([comparison, threshold], widget_only=True))

        remove = Buttons.getRemoveWidget(
            label="Remove",
            callback=button_callback(self._remove_visibility_condition, item["id"], cond_id),
        )
        self._place_input_remove(configuration, form, f"Condition {letter}", remove)
        return box

    def _fill_visibility_variable(self, form: QtWidgets.QFormLayout, item: dict, cond: dict):
        """Variable visibility: not empty, or value exact/contains."""
        cond_id = str(cond.get("id") or "")
        test = normalize_visibility_variable_test(cond.get("variable_test"))
        value_mode = test in ("exact", "contain")

        var_box = QDataComboBox(parent=self._host)
        var_box.addItem("(none)", "")
        current_name = overlay_variable_name(cond.get("variable_name"))
        current_id = str(cond.get("variable_id") or "")
        selected = 0
        for row in self.scene.variables or []:
            name = overlay_variable_name(row.get("name"))
            if not name:
                continue
            var_box.addItem(overlay_variable_token(name), name)
            idx = var_box.count() - 1
            var_box.setItemData(idx, str(row.get("id") or ""), QtCore.Qt.UserRole + 1)
            if (current_name and name.casefold() == current_name.casefold()) or (current_id and str(row.get("id") or "") == current_id):
                selected = idx
        if selected == 0 and current_name:
            var_box.addItem(f"{overlay_variable_token(current_name)} (missing)", current_name)
            selected = var_box.count() - 1
            if current_id:
                var_box.setItemData(selected, current_id, QtCore.Qt.UserRole + 1)
        var_box.setCurrentIndex(selected)
        var_box.setToolTip("Overlay/Web variable from Variables…")

        def _on_var(_i=None, combo=var_box, wid=item["id"], cid=cond_id):
            name = overlay_variable_name(combo.currentData())
            vid = str(combo.itemData(combo.currentIndex(), QtCore.Qt.UserRole + 1) or "")
            self._set_visibility_condition(wid, cid, variable_name=name, variable_id=vid)

        var_box.currentIndexChanged.connect(_on_var)
        form.addRow("Variable", var_box)

        value_fields: list[QtWidgets.QWidget] = []

        def _on_test(v, wid=item["id"], cid=cond_id):
            mode = str(v or "not_empty").casefold()
            if mode == "value":
                keep = normalize_visibility_variable_test(cond.get("variable_test"))
                if keep == "not_empty":
                    keep = "exact"
                self._set_visibility_condition(wid, cid, rebuild=True, variable_test=keep)
            else:
                self._set_visibility_condition(wid, cid, rebuild=True, variable_test="not_empty")

        test_radios = _enum_radios(
            [("Not empty", "not_empty"), ("Value", "value")],
            "value" if value_mode else "not_empty",
            _on_test,
            tooltip="Not empty shows the widget when the variable has any text. Value compares against Exact or Contains.",
        )
        form.addRow("Test", test_radios)

        match_radios = _enum_radios(
            [("Exact", "exact"), ("Contains", "contain")],
            "contain" if test == "contain" else "exact",
            lambda v, wid=item["id"], cid=cond_id: self._set_visibility_condition(wid, cid, rebuild=True, variable_test=normalize_visibility_variable_test(v)),
            tooltip="Exact requires the full variable value. Contains matches a substring (case-insensitive).",
        )
        form.addRow("Match", match_radios)
        value_fields.append(match_radios)

        value_edit = QDataLineEdit(parent=self._host)
        value_edit.setText(str(cond.get("variable_value") if cond.get("variable_value") is not None else ""))
        value_edit.setPlaceholderText("Comparison text")
        value_edit.setToolTip("Text to compare against the variable value.")
        value_edit.editingFinished.connect(
            lambda wid=item["id"], cid=cond_id, box=value_edit: self._set_visibility_condition(wid, cid, variable_value=box.text())
        )
        form.addRow("Value", value_edit)
        value_fields.append(value_edit)
        _set_form_rows_visible(form, value_fields, value_mode)

    def _fill_visibility_input(self, form: QtWidgets.QFormLayout, item: dict, cond: dict):
        kind = str(cond.get("kind") or "physical").casefold()
        cond_id = str(cond.get("id") or "")
        src = "vjoy" if kind in ("vjoy", "vjoy_axis") else "physical"
        input_kind = "axis" if kind in AXIS_CONDITION_KINDS else "button"
        input_type = InputType.JoystickAxis if input_kind == "axis" else InputType.JoystickButton

        device_box = QDataComboBox()
        device_box.addItem("(none)", 0 if src == "vjoy" else "")
        if src == "vjoy":
            for dev in overlay_virtual_devices(input_kind):
                device_box.addItem(overlay_device_label(dev), gremlin.joystick_handling.virtual_device_key(dev))
            current = overlay_virtual_key(cond)
            selected = 0
            for i in range(device_box.count()):
                if overlay_virtual_key(device_box.itemData(i) or 0) == current and bool(current):
                    selected = i
                    break
            if selected == 0 and bool(current):
                missing = cond.get("device_name") or f"Virtual device {current}"
                device_box.addItem(f"{missing} (missing)", current)
                selected = device_box.count() - 1
            device_box.setCurrentIndex(selected)
        else:
            for dev in overlay_physical_devices(input_kind):
                device_box.addItem(overlay_device_label(dev), str(dev.device_guid))
            current = str(cond.get("device_guid") or "")
            selected = 0
            for i in range(device_box.count()):
                guid = str(device_box.itemData(i) or "")
                if guid and current and guid.casefold() == current.casefold():
                    selected = i
                    break
            if selected == 0 and current:
                missing = cond.get("device_name") or current
                device_box.addItem(f"{missing} (missing)", current)
                selected = device_box.count() - 1
            device_box.setCurrentIndex(selected)

        def _device_changed():
            if not self._is_alive():
                return
            if src == "vjoy":
                try:
                    vjoy_id = overlay_virtual_key(device_box.currentData() or 0)
                except (TypeError, ValueError):
                    vjoy_id = 0
                if not vjoy_id:
                    self._set_visibility_condition(item["id"], cond_id, rebuild=True, device_guid="", device_name="", vjoy_id=0, input_id=0)
                    return
                dev = overlay_virtual_device(vjoy_id)
            else:
                guid = str(device_box.currentData() or "").strip()
                if not guid:
                    self._set_visibility_condition(item["id"], cond_id, rebuild=True, device_guid="", device_name="", vjoy_id=0, input_id=0)
                    return
                dev = gremlin.joystick_handling.getDevice(guid, show_error=False)
            if not dev:
                return
            self._set_visibility_condition(
                item["id"],
                cond_id,
                rebuild=True,
                device_name=overlay_device_label(dev),
                device_guid=str(dev.device_guid),
                vjoy_id=int(getattr(dev, "vjoy_id", 0) or 0) if src == "vjoy" else 0,
                input_id=0 if input_kind == "axis" else cond["input_id"],
            )

        device_box.currentIndexChanged.connect(_device_changed)
        form.addRow("Device", device_box)

        listen = Buttons.getListenWidget(
            label="Listen...",
            tooltip=f"Assign from the next {input_kind} event",
            callback=button_callback(self._listen_visibility, item, cond_id, virtual_only=src == "vjoy", input_type=input_type),
        )

        device = None
        if src == "vjoy":
            try:
                vjoy_id = overlay_virtual_key(device_box.currentData() or 0)
            except (TypeError, ValueError):
                vjoy_id = 0
            if bool(vjoy_id):
                device = overlay_virtual_device(vjoy_id)
        else:
            guid = str(device_box.currentData() or "").strip()
            if guid:
                device = gremlin.joystick_handling.getDevice(guid, show_error=False)

        id_box = QDataComboBox()
        id_box.addItem("(none)", 0)
        choices = self._input_choices(device, input_kind) if device is not None else []
        try:
            current_id = int(cond.get("input_id") or 0)
        except (TypeError, ValueError):
            current_id = 0
        if device is None:
            current_id = 0
        found = current_id <= 0
        if found:
            id_box.setCurrentIndex(0)
        for input_id, label in choices:
            id_box.addItem(label, input_id)
            if int(input_id) == current_id and current_id > 0:
                id_box.setCurrentIndex(id_box.count() - 1)
                found = True
        if not found and current_id > 0:
            id_box.addItem(f"{input_kind.title()} {current_id}", current_id)
            id_box.setCurrentIndex(id_box.count() - 1)
        id_box.currentIndexChanged.connect(
            lambda _i, wid=item["id"], cid=cond_id, combo=id_box: self._set_visibility_condition(
                wid, cid, input_id=int(combo.currentData() if combo.currentData() is not None else 0)
            )
        )
        form.addRow(input_kind.title(), loopback_output_selector(id_box, device, input_type))

        actions = QtWidgets.QHBoxLayout()
        actions.setContentsMargins(0, 0, 0, 0)
        if listen is not None:
            actions.addWidget(listen)
        clear = Buttons.getClearWidget(
            callback=button_callback(
                self._set_visibility_condition,
                item["id"],
                cond_id,
                rebuild=True,
                device_guid="",
                device_name="",
                vjoy_id=0,
                input_id=0,
            )
        )
        actions.addWidget(clear)
        actions.addStretch(1)
        form.addRow("", actions)

    def _set_visibility(self, widget_id: str, rebuild: bool = False, **fields):
        if self._building:
            return
        item = self.scene.widget_by_id(widget_id)
        if not item:
            return
        vis = self._visibility_for(item)
        vis.update(fields)
        self._update(widget_id, visibility=vis)
        if rebuild:
            self.rebuild()

    def _preview_visibility(self, item: dict, expression_text: str | None = None):
        vis = self._visibility_for(item)
        if expression_text is not None:
            vis["expression"] = str(expression_text)
            self._set_visibility(item["id"], expression=str(expression_text))
        legend = []
        for cond in vis.get("conditions") or []:
            letter = str(cond.get("letter") or "").strip().upper() or "?"
            legend.append((letter, self._visibility_condition_phrase(cond)))
        expression = effective_visibility_expression(vis)
        dialog = VisibilityPreviewDialog(expression, legend, parent=self)
        dialog.setWindowTitle(self._condition_preview_title)
        dialog.exec()

    def _show_boolean_operators(self):
        dialog = BooleanOperatorsDialog(parent=self)
        dialog.exec()

    def _set_visibility_condition(self, widget_id: str, cond_id: str, rebuild: bool = False, **fields):
        if self._building:
            return
        item = self.scene.widget_by_id(widget_id)
        if not item:
            return
        vis = self._visibility_for(item)
        updated = False
        for cond in vis.get("conditions") or []:
            if str(cond.get("id") or "") != str(cond_id):
                continue
            new_kind = fields.get("kind", cond["kind"])
            if new_kind != cond["kind"] and (new_kind in AXIS_CONDITION_KINDS or cond["kind"] in AXIS_CONDITION_KINDS):
                cond.update(device_guid="", device_name="", vjoy_id=0, input_id=0)
            cond.update(fields)
            updated = True
            break
        if not updated:
            return
        self._update(widget_id, visibility=vis)
        if rebuild:
            self.rebuild()

    def _add_visibility_condition(self, widget_id: str, kind: str = "mode"):
        if self._building:
            return
        item = self.scene.widget_by_id(widget_id)
        if not item:
            return
        self.scene.push_undo()
        vis = self._visibility_for(item)
        vis.setdefault("conditions", []).append(default_visibility_condition(kind))
        vis["conditions"] = assign_condition_letters(vis["conditions"])
        self._update(widget_id, visibility=vis)
        self.rebuild()

    def _remove_visibility_condition(self, widget_id: str, cond_id: str):
        if self._building:
            return
        item = self.scene.widget_by_id(widget_id)
        if not item:
            return
        vis = self._visibility_for(item)
        next_conditions = [c for c in (vis.get("conditions") or []) if str(c.get("id") or "") != str(cond_id)]
        if len(next_conditions) == len(vis.get("conditions") or []):
            return
        self.scene.push_undo()
        vis["conditions"] = next_conditions
        self._update(widget_id, visibility=vis)
        self.rebuild()

    def _listen_visibility(self, item: dict, cond_id: str, virtual_only: bool = False, input_type=InputType.JoystickButton):
        def _captured(event):
            if not self._is_alive():
                return
            if event.event_type != input_type:
                return
            device = gremlin.joystick_handling.getDevice(event.device_guid, show_error=False)
            if device is not None and getattr(device, "disabled", False):
                return
            virtual = bool(getattr(device, "is_virtual", False))
            if virtual_only and not virtual:
                return
            if not virtual_only and virtual:
                return
            kind = "vjoy" if virtual else "physical"
            if input_type == InputType.JoystickAxis:
                kind += "_axis"
            payload = {
                "kind": kind,
                "device_guid": str(event.device_guid),
                "device_name": overlay_device_label(device) if device else str(event.device_guid),
                "vjoy_id": int(getattr(device, "vjoy_id", 0) or 0) if virtual else 0,
                "input_id": int(event.identifier),
            }
            self._set_visibility_condition(item["id"], cond_id, rebuild=True, **payload)

        previous = getattr(self, "_listen_dialog", None)
        if previous is not None:
            try:
                if Shiboken.isValid(previous):
                    previous.close()
            except Exception:
                pass
            self._listen_dialog = None
        listener = InputListenerWidget(
            [input_type],
            callback=_captured,
            virtual_only=bool(virtual_only),
            parent=self,
        )
        self._listen_dialog = listener
        listener.show()

    def _common_field(self, getter, fallback=None):
        items = self.scene.selected_widgets()
        if not items:
            return fallback
        values = [getter(w) for w in items]
        if all(v == values[0] for v in values):
            return values[0]
        return fallback

    def _set_bool_widget(self, box: QtWidgets.QCheckBox, values: list[bool]):
        if len(values) > 1 and not all(v == values[0] for v in values):
            box.setTristate(True)
            box.setCheckState(QtCore.Qt.PartiallyChecked)
        else:
            box.setChecked(bool(values[0]) if values else False)

    def _on_bool(self, box: QtWidgets.QCheckBox, widget_id: str, field: str | None = None, style_key: str | None = None):
        if self._building:
            return
        if box.isTristate() and box.checkState() == QtCore.Qt.PartiallyChecked:
            return
        box.setTristate(False)
        value = box.isChecked()
        if field:
            self._update(widget_id, **{field: value})
        elif style_key:
            self._style(widget_id, **{style_key: value})

    def _bar_label_ends(self, item: dict) -> str | None:
        items = self.scene.selected_widgets() if self._multi else [item]
        vertical = []
        for widget in items:
            orient = ((widget.get("style") or {}).get("orientation") or "vertical").casefold()
            vertical.append(orient != "horizontal")
        if vertical and all(vertical):
            return "ns"
        if vertical and not any(vertical):
            return "ew"
        return "all"

    def _axis_label_fields(self, form, item, ends: str | None = "all"):
        self._style_bool(form, item, "show_axis_labels", "Axis labels")
        pairs = (
            ("axis_label_n", "North"),
            ("axis_label_s", "South"),
            ("axis_label_e", "East"),
            ("axis_label_w", "West"),
        )
        if ends == "ns":
            pairs = pairs[:2]
        elif ends == "ew":
            pairs = pairs[2:]
        for key, title in pairs:
            edit = _multiline_text_field(item["style"].get(key) or "", self._host, lines=2)
            edit.editingFinished.connect(lambda wid=item["id"], k=key, w=edit: self._style(wid, **{k: w.text()}))
            form.addRow(title, edit)
        spread = item["style"].get("axis_label_spread")
        self._slider_int(
            form,
            "Distance from center",
            100 if spread is None else int(spread),
            0,
            100,
            lambda v, wid=item["id"]: self._style(wid, axis_label_spread=int(v)),
            tooltip="How far N/S/E/W labels sit from the center. 100 places them near the border with even padding.",
        )
        self._style_font(form, item, prefix="axis_label_")
        self._style_color(form, item, "axis_label_font_color", "Axis label color")

    def _orientation_combo(self, form, item, default="vertical"):
        current = item["style"].get("orientation") or default
        orient = _enum_radios(
            [("Vertical", "vertical"), ("Horizontal", "horizontal")],
            current,
            lambda v, wid=item["id"]: self._set_orientation(wid, v),
        )
        form.addRow("Orientation", orient)

    def _switch_cardinal_appearance(self, form, item, include_orientation: bool = False):
        opts = [("Arrows", "arrows"), ("Arcs", "arcs")]
        if item.get("type") == "switch_2way" or include_orientation:
            opts.append(("Bars", "bars"))
        current = normalize_switch_appearance(item["style"].get("switch_appearance"))
        if current not in {o[1] for o in opts}:
            current = "arrows"
        appearance = _enum_radios(
            opts,
            current,
            lambda v, wid=item["id"]: self._style(wid, switch_appearance=str(v or "arrows"), rebuild=True),
        )
        form.addRow("Style", appearance)
        if include_orientation:
            self._orientation_combo(form, item)
        self._style_color(form, item, "fill", "Inactive")
        self._style_color(form, item, "fill_on", "Active")
        self._style_color(form, item, "indicator", "Center")
        self._style_float(form, item, "indicator_size", "Center size", 10, 100)

    def _set_orientation(self, widget_id: str, orientation: str):
        if self._building:
            return
        ids = list(self._edit_ids or [widget_id])
        self.scene._suspend += 1
        try:
            for wid in ids:
                item = self.scene.widget_by_id(wid)
                if not item:
                    continue
                previous = item["style"].get("orientation") or "vertical"
                fields = {"style": {"orientation": orientation}}
                if previous != orientation:
                    width, height = int(item["w"]), int(item["h"])
                    vertical = orientation != "horizontal"
                    if vertical and width > height:
                        fields["w"], fields["h"] = height, width
                    elif not vertical and height > width:
                        fields["w"], fields["h"] = height, width
                self.scene.apply_widget_update(wid, **fields)
        finally:
            self.scene._suspend = max(0, self.scene._suspend - 1)
            self.scene._dirty = True
            self.scene._emit()
        self.rebuild()

    def _indicator_shape(self, form, item):
        shape = _enum_radios(
            [("Circle", "circle"), ("Square", "square")],
            item["style"].get("indicator_shape") or "circle",
            lambda v, wid=item["id"]: self._style(wid, indicator_shape=v),
        )
        form.addRow("Dot shape", shape)

    def _angle_step_combo(self, form, item):
        current = int(item["style"].get("angle_step") or 0)
        if current not in (0, 15, 30, 45):
            current = 0
        combo = _enum_radios(
            [("Off", 0), ("15°", 15), ("30°", 30), ("45°", 45)],
            current,
            lambda v, wid=item["id"]: self._style(wid, angle_step=int(v)),
        )
        form.addRow("Angle lines", combo)

    def _rotation_slider(self, form, item: dict):
        # Primary widget is the displayed angle so mixed member angles still edit coherently.
        rotation = int(round(widget_rotation_deg(item)))
        if self._multi:
            common = self._common_field(lambda w: widget_rotation_deg(w), None)
            if common is not None:
                rotation = int(round(common))
        last = {"value": rotation}
        primary_id = item.get("id")
        # Fixed pivot + start geoms for the gesture — incremental AABB pivots spiral groups.
        gesture: dict[str, Any] = {"geoms": None, "pivot": None, "base": float(rotation)}

        def _capture_gesture():
            ids = [wid for wid in (self._edit_ids or [primary_id]) if wid]
            geoms: dict[str, dict[str, float]] = {}
            bounds = None
            for wid in ids:
                live = self.scene.widget_by_id(wid)
                if not live:
                    continue
                geoms[str(wid)] = {
                    "x": float(live.get("x") or 0),
                    "y": float(live.get("y") or 0),
                    "w": float(live.get("w") or 1),
                    "h": float(live.get("h") or 1),
                    "rotation": widget_rotation_deg(live),
                }
                rect = widget_rotated_bounds(live)
                bounds = rect if bounds is None else bounds.united(rect)
            if not geoms or bounds is None:
                gesture["geoms"] = None
                gesture["pivot"] = None
                return
            gesture["geoms"] = geoms
            gesture["pivot"] = bounds.center()
            gesture["base"] = float(last["value"])

        def _end_gesture():
            gesture["geoms"] = None
            gesture["pivot"] = None
            self.scene.end_geometry_gesture()

        def _on_rotation(value):
            if self._building:
                return
            value = int(value)
            ids = [wid for wid in (self._edit_ids or [primary_id]) if wid]
            if len(ids) <= 1:
                last["value"] = value
                if ids:
                    self._update(ids[0], rotation=value)
                return
            if gesture["geoms"] is None or gesture["pivot"] is None:
                _capture_gesture()
            geoms = gesture.get("geoms")
            pivot = gesture.get("pivot")
            if not geoms or pivot is None:
                return
            last["value"] = value
            delta = float(value) - float(gesture["base"])
            items = [self.scene.widget_by_id(wid) for wid in geoms]
            items = [it for it in items if it]
            self.scene.begin_geometry_gesture()
            apply_group_rotation_delta(items, geoms, pivot.x(), pivot.y(), delta)
            self.scene._dirty = True
            self.scene._emit_geometry()

        def _live():
            # External canvas edits invalidate an in-progress inspector gesture snapshot.
            if gesture["geoms"] is not None and getattr(self.scene, "geometry_gesture", False):
                pass
            elif gesture["geoms"] is not None:
                gesture["geoms"] = None
                gesture["pivot"] = None
            live = self.scene.widget_by_id(primary_id) if primary_id else None
            if live is None:
                live = self.scene.primary_selection()
            if self._multi:
                common = self._common_field(lambda w: widget_rotation_deg(w), None)
                current = int(round(common if common is not None else widget_rotation_deg(live)))
            else:
                current = int(round(widget_rotation_deg(live)))
            last["value"] = current
            return current

        slider, spin = self._slider_int(
            form,
            "Rotation",
            rotation,
            -180,
            180,
            _on_rotation,
            tooltip=(
                "Degrees clockwise. 0 is upright. "
                "With a group selected, the whole group turns around its center "
                "(same as dragging the round handle on the canvas; hold Shift to snap to 15°)."
            ),
            suffix="°",
            live_getter=_live,
            return_widgets=True,
        )
        if slider is not None:
            slider.sliderPressed.connect(_capture_gesture)
            slider.sliderReleased.connect(_end_gesture)
        if spin is not None:
            spin.editingFinished.connect(_end_gesture)

    def _slider_int(
        self,
        form,
        title: str,
        value: int,
        lo: int,
        hi: int,
        on_change,
        tooltip=None,
        suffix=None,
        live_getter=None,
        return_widgets: bool = False,
    ):
        value = int(value)
        lo, hi = int(lo), int(hi)
        if hi < lo:
            lo, hi = hi, lo
        if value < lo:
            lo = value
        if value > hi:
            hi = value
        row = QtWidgets.QWidget(self._host)
        layout = QtWidgets.QHBoxLayout(row)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)
        slider = QtWidgets.QSlider(QtCore.Qt.Horizontal, self._host)
        slider.setRange(lo, hi)
        slider.setValue(value)
        spin = QtWidgets.QSpinBox(self._host)
        spin.setRange(lo, hi)
        spin.setValue(value)
        spin.setMaximumWidth(88)
        if suffix:
            spin.setSuffix(suffix)
        if tooltip:
            row.setToolTip(tooltip)
            slider.setToolTip(tooltip)
            spin.setToolTip(tooltip)

        def _from_slider(v, box=spin, cb=on_change):
            if not alive(box):
                return
            box.blockSignals(True)
            box.setValue(v)
            box.blockSignals(False)
            cb(v)

        def _from_spin(v, bar=slider, cb=on_change):
            if not alive(bar):
                return
            bar.blockSignals(True)
            bar.setValue(v)
            bar.blockSignals(False)
            cb(v)

        slider.valueChanged.connect(_from_slider)
        spin.valueChanged.connect(_from_spin)
        layout.addWidget(slider, 1)
        layout.addWidget(spin, 0)
        form.addRow(title, row)
        if live_getter is not None:

            def _sync(bar=slider, box=spin, get=live_getter):
                if not alive(bar) or not alive(box):
                    return
                try:
                    current = int(get())
                except (TypeError, ValueError, RuntimeError):
                    return
                bar.blockSignals(True)
                box.blockSignals(True)
                bar.setValue(current)
                box.setValue(current)
                bar.blockSignals(False)
                box.blockSignals(False)

            self._live_fields.append(_sync)
        if return_widgets:
            return slider, spin
        return None, None

    def _build_palettes(self, form, item: dict):
        widget_type = palette_type(item.get("type"))
        form.addRow("Default palettes", self._palette_swatch_row(widget_type, list_builtin_palettes(widget_type), editable=False))
        form.addRow("User palettes", self._palette_swatch_row(widget_type, list_user_palettes(widget_type), editable=True, add_new=True))

    def _palette_swatch_row(self, widget_type: str, palettes: list, editable: bool, add_new: bool = False) -> QtWidgets.QWidget:
        host = QtWidgets.QWidget(self._host)
        layout = QtWidgets.QHBoxLayout(host)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)
        for pal in palettes:
            swatch = PaletteSwatch(pal.get("colors") or {}, pal.get("label") or "Saved palette", editable=editable)
            swatch.apply_requested.connect(button_callback(self._apply_palette, pal))
            if editable:
                swatch.update_requested.connect(button_callback(self._update_saved_palette, widget_type, pal.get("id")))
                swatch.delete_requested.connect(button_callback(self._delete_saved_palette, widget_type, pal.get("id")))
            layout.addWidget(swatch)
        if add_new:
            add_btn = Buttons.getAddWidget(
                label="+",
                tooltip="Save the current colors as a new user palette for this widget type.",
                callback=button_callback(self._add_saved_palette, widget_type),
            )
            add_btn.setFixedSize(28, 28)
            layout.addWidget(add_btn)
        layout.addStretch()
        return host

    def _current_palette_colors(self) -> dict:
        items = self.scene.selected_widgets()
        if not items:
            return extract_colors({}, "button")
        item = items[0]
        return extract_colors(item.get("style") or {}, item.get("type"))

    def _apply_palette(self, palette: dict):
        colors = palette.get("colors") or {}
        payload = {key: colors[key] for key in COLOR_KEYS if key in colors}
        if not payload or not self._edit_ids:
            return
        self._style(self._edit_ids[0], **payload)
        self.rebuild()

    def _add_saved_palette(self, widget_type: str):
        add_palette(widget_type, self._current_palette_colors())
        self.rebuild()

    def _update_saved_palette(self, widget_type: str, palette_id: str):
        if not palette_id or palette_id in BUILTIN_IDS:
            return
        update_palette(widget_type, palette_id, self._current_palette_colors())
        self.rebuild()

    def _delete_saved_palette(self, widget_type: str, palette_id: str):
        if not palette_id or palette_id in BUILTIN_IDS:
            return
        delete_palette(widget_type, palette_id)
        self.rebuild()

    def _look_heading(self, form: QtWidgets.QFormLayout, title: str):
        label = QtWidgets.QLabel(title, self._host)
        label.setStyleSheet("font-weight: bold; padding-top: 8px;")
        form.addRow(label)

    def _opacity_slider(self, form, item: dict, *, icon=False):
        key = "annunciator_icon_opacity" if icon else "opacity"
        raw = (item.get("style") or {}).get(key)
        try:
            value = 100 if raw is None else int(round(float(raw) * 100.0))
        except (TypeError, ValueError):
            value = 100
        value = max(0, min(100, value))
        self._slider_int(
            form,
            "Icon opacity" if icon else "Opacity",
            value,
            0,
            100,
            lambda v, wid=item["id"]: self._style(wid, **{key: max(0.0, min(1.0, float(v) / 100.0))}),
            tooltip="Icon opacity (percent). Leaves the label and lens unchanged." if icon else "Widget opacity (percent).",
        )

    def _deadzone_field(self, form, item: dict):
        dead = QtWidgets.QDoubleSpinBox(self._host)
        dead.setRange(0.0, 0.9)
        dead.setSingleStep(0.01)
        dead.setValue(float(item["style"].get("deadzone") or 0))
        dead.setToolTip("Overlay/Web only: axis values inside this range around center are drawn as zero. Does not change GEX mappings.")
        dead.valueChanged.connect(lambda v, wid=item["id"]: self._style(wid, deadzone=float(v)))
        form.addRow("Deadzone display", dead)

    def _axis_appearance(self, form, item: dict, ends: str | None = "all", invert: bool = False):
        self._look_heading(form, "Axis")
        if invert:
            self._style_bool(form, item, "invert_display", "Invert display")
        self._axis_label_fields(form, item, ends)

    def _border_appearance(self, form, item: dict, colors=None, include_radius: bool = True):
        self._look_heading(form, "Border")
        style = item.get("style") or {}
        enabled = border_is_enabled(style)
        dependents: list[QtWidgets.QWidget] = []

        toggle = _enum_radios(
            [("On", "on"), ("Off", "off")],
            "on" if enabled else "off",
            None,
        )
        form.addRow("Border", toggle)

        color_keys = list(colors) if colors else [("border", "Color")]
        for key, title in color_keys:
            values = [(w.get("style") or {}).get(key) for w in self.scene.selected_widgets()] or [style.get(key)]
            same = all(v == values[0] for v in values)
            btn = ColorButton(values[0] or "#ffffff")
            if not same:
                btn.setToolTip("Multiple values — pick a color to apply to all")
            btn.color_changed.connect(lambda v, wid=item["id"], k=key: self._style(wid, **{k: v}))
            form.addRow(title, btn)
            dependents.append(btn)

        width = QtWidgets.QDoubleSpinBox(self._host)
        width.setRange(0, 20)
        width.setSingleStep(0.5)
        try:
            width.setValue(float(style.get("border_width") if style.get("border_width") is not None else 2.0))
        except (TypeError, ValueError):
            width.setValue(2.0)
        width.valueChanged.connect(lambda v, wid=item["id"]: self._style(wid, border_width=float(v)))
        form.addRow("Border width", width)
        dependents.append(width)

        if include_radius:
            # Corner radius shapes the fill as well — leave it usable when the stroke is off.
            self._style_float(form, item, "corner_radius", "Corner radius", 0, 200)

        def _sync(on: bool):
            _set_form_rows_visible(form, dependents, on)

        def _on_toggle(value, wid=item["id"]):
            on = str(value or "on") == "on"
            fields: dict = {"border_enabled": on}
            if on:
                try:
                    current = float((self.scene.widget_by_id(wid) or item).get("style", {}).get("border_width") or 0)
                except (TypeError, ValueError, AttributeError):
                    current = 0.0
                if current <= 0:
                    fields["border_width"] = 2.0
                    width.blockSignals(True)
                    width.setValue(2.0)
                    width.blockSignals(False)
            self._style(wid, **fields)
            _sync(on)

        toggle._callback = _on_toggle
        _sync(enabled)

    def _append_shared_appearance(self, look, item: dict, widget_type: str):
        axis_label_types = {"axis_bar", "axis_stick_square", "axis_stick_circle", "axis_crosshair", "hat", "switch_4way"}
        if widget_type in axis_label_types:
            ends = self._bar_label_ends(item) if widget_type == "axis_bar" else "all"
            self._axis_appearance(look, item, ends, invert=widget_type == "axis_bar")
        elif widget_type in ("switch_2way", "switch_3way"):
            ends = "ew" if (item.get("style") or {}).get("orientation") == "horizontal" else "ns"
            self._axis_appearance(look, item, ends, invert=False)
        if widget_type not in NO_DEADZONE_WIDGET_TYPES:
            self._deadzone_field(look, item)
        if widget_type == "button":
            self._border_appearance(look, item, colors=(("border", "Off border"), ("border_on", "On border")))
        elif widget_type == "toggle":
            self._border_appearance(
                look,
                item,
                colors=(("border", "Off border"), ("border_on", "On border")),
                include_radius=True,
            )
        elif widget_type == "input_display":
            self._border_appearance(look, item, colors=(("border", "Off border"), ("border_on", "On border")))
        elif widget_type == "axis_radio":
            self._border_appearance(
                look,
                item,
                colors=(("border", "Off border"), ("border_on", "Active border")),
                include_radius=False,
            )
        elif widget_type in ("switch_2way", "switch_3way", "switch_4way"):
            self._border_appearance(
                look,
                item,
                colors=(("border", "Off border"), ("border_on", "Active border")),
                include_radius=widget_type != "switch_4way",
            )
        elif widget_type == "remote_view":
            self._border_appearance(look, item)
        elif widget_type not in ("label", "shape", "panel", "image", "svg", "application", "streamdeck"):
            include_radius = widget_type not in NO_CORNER_RADIUS_TYPES
            self._border_appearance(look, item, include_radius=include_radius)
        self._style_widget_shadow(look, item)
        if self._multi:
            self._build_blink(item)

    def _lock_position_row(self, form, item: dict):
        lock_box = QtWidgets.QCheckBox(self._host)
        self._set_bool_widget(
            lock_box,
            [bool(w.get("locked")) for w in self.scene.selected_widgets()] or [bool(item.get("locked"))],
        )
        lock_box.setToolTip("Lock position and size. The widget can still be selected and restyled.")
        lock_box.stateChanged.connect(lambda _s, wid=item["id"], box=lock_box: self._on_bool(box, wid, field="locked"))
        form.addRow("Lock position", lock_box)

    def _blink_for(self, item: dict) -> dict:
        from .blink import normalize_blink

        return normalize_blink(item.get("blink"))

    def _set_blink(self, widget_id: str, rebuild: bool = False, **fields):
        if self._building:
            return
        from .blink import normalize_blink

        ids = list(self._edit_ids or [widget_id])
        self.scene._suspend += 1
        try:
            for wid in ids:
                item = self.scene.widget_by_id(wid)
                if not item:
                    continue
                blink = normalize_blink(item.get("blink"))
                blink.update(fields)
                self.scene.apply_widget_update(wid, blink=normalize_blink(blink))
        finally:
            self.scene._suspend = max(0, self.scene._suspend - 1)
            self.scene._dirty = True
            self.scene._emit()
        if rebuild:
            self.rebuild()

    def _build_blink(self, item: dict):
        from .blink import blink_is_armed

        blink = self._blink_for(item)
        form = self._section("Blinking")
        enabled = bool(blink.get("enabled"))
        dependents: list[QtWidgets.QWidget] = []

        toggle = _enum_radios(
            [("On", "on"), ("Off", "off")],
            "on" if enabled else "off",
            None,
        )
        form.addRow("Blinking", toggle)
        lamp = push_button_indicator(item) == "annunciator"
        if lamp:
            self._preset_color_field(form, item, "annunciator_flash_color", "Flash color", LED_COLOR_PRESETS,
                                     fallback_key="gps_indicator_color", follow_current=True)

        hint = QtWidgets.QLabel(
            ("Input Bindings → Flash enabled input can control flashing alone or limit the triggers below. "
             "Transition takes precedence over pressed and released. "
             "Indicator-only lamps use lit and unlit for pressed and released. Current color follows the lamp. "
             if lamp else "Blinking swaps the off and on appearance. ")
            + "Each checked trigger can start flashing. Temporary limits bursts after Off → On or On → Off.",
            self._host,
        )
        hint.setWordWrap(True)
        form.addRow(hint)
        dependents.append(hint)

        def _box(key, title, tooltip):
            box = QDataCheckbox(parent=self._host)
            values = [bool((w.get("blink") or {}).get(key)) for w in self.scene.selected_widgets()] or [bool(blink.get(key))]
            self._set_bool_widget(box, values)
            box.setToolTip(tooltip)
            box.stateChanged.connect(lambda _s, wid=item["id"], k=key, b=box: self._on_blink_flag(b, wid, k))
            form.addRow(title, box)
            dependents.append(box)

        if lamp:
            _box("while_pressed", "While pressed", "Flash while the button is down or latched, outside transitions.")
            _box("while_released", "While released", "Flash while the button is up, outside transitions.")
            _box("while_transition", "During transition", "Flash while the status matches a configured transition value.")
        _box("off_to_on", "Off → On", "Blink when the widget turns on.")
        _box("on_to_off", "On → Off", "Blink when the widget turns off.")
        _box("while_on", "While lamp is on" if lamp else "While on", "Blink for as long as the widget is on.")
        _box("while_off", "While lamp is off" if lamp else "While off", "Blink for as long as the widget is off.")
        _box("state", "GEX state", "Blink while a Joystick Gremlin Ex state is on or off.")

        state_row = QtWidgets.QWidget(self._host)
        state_layout = QtWidgets.QHBoxLayout(state_row)
        state_layout.setContentsMargins(0, 0, 0, 0)
        state_combo = QDataComboBox()
        populate_overlay_state_combo(state_combo, blink.get("state_id"), blink.get("state_name"))
        state_combo.setEnabled(bool(blink.get("state")))
        state_combo.currentIndexChanged.connect(
            lambda _i, box=state_combo, wid=item["id"]: self._set_blink(
                wid, **{k: v for k, v in overlay_state_combo_fields(box).items() if k in ("state_id", "state_name")}
            )
        )
        when_cur = "off" if str(blink.get("state_when") or "on") == "off" else "on"
        when = _enum_radios(
            [("is on", "on"), ("is off", "off")],
            when_cur,
            lambda v, wid=item["id"]: self._set_blink(wid, state_when=str(v or "on")),
        )
        when.setEnabled(bool(blink.get("state")))
        state_layout.addWidget(state_combo, 1)
        state_layout.addWidget(when)
        form.addRow("State", state_row)
        dependents.append(state_row)

        mode = _enum_radios(
            [
                ("Permanent", "permanent", "Blink for as long as the condition holds."),
                ("Temporary", "temporary", "Blink for a fixed time after the trigger."),
            ],
            "temporary" if blink.get("mode") == "temporary" else "permanent",
            None,
        )
        form.addRow("Duration mode", mode)
        dependents.append(mode)
        dur = QFloatLineEdit(
            min_range=0.1, max_range=30.0, step=0.1, decimals=1,
            value=float(blink.get("duration_s") or 1.0), parent=self._host,
        )
        dur.setToolTip("How long a temporary blink lasts after Off→On, On→Off, or a matching state change.")
        dur.valueChanged.connect(lambda v, wid=item["id"]: self._set_blink(wid, duration_s=float(v)))
        form.addRow("Temporary for (s)", dur)
        dependents.append(dur)

        def _sync_temporary_enabled(value=None, spin=dur):
            if value is None:
                value = "temporary" if blink.get("mode") == "temporary" else "permanent"
            spin.setEnabled(str(value or "permanent") == "temporary")

        def _on_duration_mode(value, wid=item["id"]):
            self._set_blink(wid, mode=str(value or "permanent"))
            _sync_temporary_enabled(value)

        mode._callback = _on_duration_mode
        _sync_temporary_enabled()

        hz = QFloatLineEdit(
            min_range=0.2, max_range=12.0, step=0.1, decimals=1,
            value=float(blink.get("hz") or 2.0), parent=self._host,
        )
        hz.setToolTip("How many times per second the off/on appearance swaps.")
        hz.valueChanged.connect(lambda v, wid=item["id"]: self._set_blink(wid, hz=float(v)))
        form.addRow("Frequency (Hz)", hz)
        dependents.append(hz)

        note = None
        if enabled and not lamp and not blink_is_armed(blink):
            note = QtWidgets.QLabel("No blink triggers are on.", self._host)
            note.setWordWrap(True)
            form.addRow(note)
            dependents.append(note)

        def _sync(on: bool):
            _set_form_rows_visible(form, dependents, on)

        def _on_toggle(value, wid=item["id"]):
            on = str(value or "off") == "on"
            self._set_blink(wid, rebuild=True, enabled=on)

        toggle._callback = _on_toggle
        _sync(enabled)

    def _on_blink_flag(self, box: QtWidgets.QCheckBox, widget_id: str, key: str):
        if self._building:
            return
        if box.isTristate() and box.checkState() == QtCore.Qt.PartiallyChecked:
            return
        box.setTristate(False)
        self._set_blink(widget_id, rebuild=key == "state", **{key: box.isChecked()})

    def _grid_appearance(self, form, item: dict):
        self._look_heading(form, "Grid")
        self._style_bool(form, item, "show_grid", "Show grid")
        self._style_color(form, item, "grid", "Grid")
        self._style_float(form, item, "grid_width", "Line width", 0.5, 12)
        self._style_bool(
            form,
            item,
            "grid_fade",
            "Fade at border",
            tooltip="Keep the grid full strength in the center and fade it toward the widget border.",
        )

    def _axis_arrow_look(self, form, item: dict):
        """Shared axis stroke + end-arrow controls for 3 Axis widgets."""
        self._look_heading(form, "Axes")
        self._style_color(form, item, "axis", "Axis")
        self._style_float(form, item, "axis_width", "Axis width", 0.5, 12, step=0.5)
        self._style_bool(form, item, "show_axis_arrows", "End arrows")
        self._style_float(form, item, "arrow_size", "Arrow size", 0, 40, step=1.0)

    def _ternary_look(self, form, item: dict):
        """Appearance for the power triangle: fill/border apply to the triangle; shared dot options."""
        self._look_heading(form, "Dot")
        self._style_color(form, item, "indicator", "Dot")
        self._style_float(form, item, "indicator_size", "Dot size", 2, 80)
        self._indicator_shape(form, item)
        self._style_bool(form, item, "show_dot_shadow", "Dot shadow")
        self._style_bool(form, item, "show_dot_crosshair", "Lines through dot")
        self._axis_arrow_look(form, item)

    def _xyz_frame_look(self, form, item: dict, *, polar: bool):
        """Shared 3D frame Look (dot, path, axes, grid, optional vector/sphere, box)."""
        self._look_heading(form, "Dot")
        self._style_color(form, item, "indicator", "Dot")
        self._style_float(form, item, "indicator_size", "Dot size", 2, 80)
        self._indicator_shape(form, item)
        self._style_bool(form, item, "show_dot_shadow", "Dot shadow")
        self._style_bool(form, item, "show_dot_crosshair", "Lines through dot")

        self._look_heading(form, "Projection")
        self._style_bool(form, item, "show_projection", "Show path")
        self._style_color(form, item, "projection", "Path")
        self._style_float(form, item, "projection_width", "Path width", 0.5, 12, step=0.5)

        if polar:
            self._look_heading(form, "Vector")
            self._style_bool(
                form,
                item,
                "show_vector",
                "Show vector",
                tooltip="Ray from the origin to the tip.",
            )
            self._style_color(form, item, "vector", "Vector")
            self._style_float(form, item, "vector_width", "Vector width", 0.5, 12, step=0.5)
            self._style_bool(form, item, "show_vector_arrow", "Vector arrow")

        self._axis_arrow_look(form, item)
        self._style_float(
            form,
            item,
            "axis_length",
            "Axis length",
            0.12,
            0.48,
            step=0.01,
        )
        self._style_bool(form, item, "invert_x", "Invert azimuth" if polar else "Invert X")
        self._style_bool(form, item, "invert_y", "Invert elevation" if polar else "Invert Y")
        self._style_bool(form, item, "invert_z", "Invert range" if polar else "Invert Z")

        self._look_heading(form, "Horizontal grid")
        self._style_bool(
            form,
            item,
            "show_grid",
            "Show grid",
            tooltip="Grid on the horizontal plane (Y = 0), from −1 to 1 in X and Z.",
        )
        self._style_color(form, item, "grid", "Grid")
        self._style_float(form, item, "grid_width", "Line width", 0.5, 12)
        divisions = QtWidgets.QSpinBox(self._host)
        divisions.setRange(2, 12)
        divisions.setValue(int(item["style"].get("grid_divisions") or 4))
        divisions.setToolTip("Number of cells from −1 to 1 on the horizontal plane.")
        divisions.valueChanged.connect(lambda v, wid=item["id"]: self._style(wid, grid_divisions=int(v)))
        form.addRow("Divisions", divisions)

        if polar:
            self._look_heading(form, "Sphere")
            self._style_bool(
                form,
                item,
                "show_sphere",
                "Show sphere",
                tooltip="Solid ball through the tip; radius follows tip distance. Color accepts a solid or gradient.",
            )
            self._style_color(form, item, "sphere", "Sphere")
            self._style_color(form, item, "sphere_border", "Rim / equator")
            self._style_float(form, item, "sphere_width", "Rim width", 0.5, 12, step=0.5)
            self._style_bool(form, item, "show_sphere_equator", "Equator")

        self._look_heading(form, "Bounds box")
        self._style_bool(
            form,
            item,
            "show_bounds_box",
            "Show box",
            tooltip="Cube covering −1…1 on X, Y, and Z.",
        )
        self._style_color(form, item, "box", "Box edge")
        self._style_color(form, item, "box_fill", "Box fill")
        self._style_float(form, item, "box_width", "Edge width", 0.5, 12, step=0.5)

    def _xyz_look(self, form, item: dict):
        """Appearance for the 3D axes widget."""
        self._xyz_frame_look(form, item, polar=False)

    def _polar_look(self, form, item: dict):
        """Appearance for the 3D polar widget (vector, sphere, angle arcs)."""
        self._xyz_frame_look(form, item, polar=True)

    def _radar_look(self, form, item: dict):
        """Look + geometry for the plan-position radar FoV widget."""
        self._look_heading(form, "Range")
        self._style_float(form, item, "range_min", "Range min", -1e6, 1e6, step=1.0)
        self._style_float(form, item, "range_max", "Range max", -1e6, 1e6, step=1.0)
        rings = QtWidgets.QSpinBox(self._host)
        rings.setRange(1, 12)
        rings.setValue(int(item["style"].get("ring_count") or 5))
        rings.setToolTip("Concentric range circles between min and max.")
        rings.valueChanged.connect(lambda v, wid=item["id"]: self._style(wid, ring_count=int(v)))
        form.addRow("Range rings", rings)
        self._style_bool(form, item, "show_grid", "Show rings")
        self._style_color(form, item, "grid", "Ring")
        self._style_float(form, item, "grid_width", "Ring width", 0.5, 12, step=0.5)

        self._look_heading(form, "Slew limits")
        self._style_float(form, item, "slew_left_deg", "Left limit (°)", -180, 180, step=1.0)
        self._style_float(form, item, "slew_right_deg", "Right limit (°)", -180, 180, step=1.0)
        self._style_bool(
            form,
            item,
            "show_slew_limits",
            "Show limit rays",
            tooltip="0° = nose up; negative = left, positive = right.",
        )

        self._look_heading(form, "Field of regard")
        self._style_float(form, item, "for_min_deg", "FoR min (±°)", 10, 180, step=1.0)
        self._style_float(form, item, "for_max_deg", "FoR max (±°)", 10, 180, step=1.0)

        self._look_heading(form, "FoV wedge")
        self._style_color(form, item, "fov", "Wedge")
        self._style_color(form, item, "fov_fill", "Wedge fill")
        self._style_float(form, item, "fov_width", "Wedge width", 0.5, 12, step=0.5)
        self._style_bool(form, item, "show_fov_scan", "Scan lines")

        self._look_heading(form, "Crosshair")
        self._style_bool(form, item, "show_center_line", "Show crosshair")
        self._style_color(form, item, "crosshair", "Crosshair")
        self._axis_arrow_look(form, item)
        self._style_bool(form, item, "invert_x", "Invert angle off")
        self._style_bool(form, item, "invert_y", "Invert FoR")
        self._style_bool(form, item, "invert_z", "Invert range")
        self._style_color(form, item, "projection", "Limit rays")
        self._style_float(form, item, "projection_width", "Limit width", 0.5, 12, step=0.5)

    def _crosshair_appearance(self, form, item: dict, show_toggle: bool = True):
        self._look_heading(form, "Crosshairs")
        if show_toggle:
            self._style_bool(form, item, "show_center_line", "Show crosshairs")
        self._style_color(form, item, "crosshair", "Crosshair")

    def _shape_appearance(self, form, item: dict, for_button: bool = False):
        kind = QDataComboBox()
        current = normalize_shape_kind(item["style"].get("shape_kind"))
        for stored, label in shape_kind_choices():
            kind.addItem(label, stored)
            tip = shape_kind_tooltip(stored)
            if tip:
                kind.setItemData(kind.count() - 1, tip, QtCore.Qt.ToolTipRole)
        index = kind.findData(current)
        if index < 0 and current:
            kind.addItem(current, current)
            index = kind.count() - 1
        if index >= 0:
            kind.setCurrentIndex(index)
        kind.setToolTip(shape_kind_tooltip(current))
        kind.currentIndexChanged.connect(lambda _i, box=kind, wid=item["id"]: self._set_shape_kind(wid, box.currentData()))
        form.addRow("Shape", kind)
        self._style_bool(
            form,
            item,
            "shape_closed",
            "Closed",
            tooltip="Connect the last point back to the first. Off for an open line or path.",
        )
        if current == "freeform" or is_custom_kind(current):
            hint = QtWidgets.QLabel(
                shape_kind_tooltip(current) + " Dragging a handle past the widget edge grows the shape. Delete removes the selected point.", self._host
            )
            hint.setWordWrap(True)
            hint.setToolTip(hint.text())
            form.addRow(hint)
        if for_button:
            self._style_color(form, item, "fill", "Off fill")
            self._style_color(form, item, "fill_on", "On fill")
            return
        self._style_color(form, item, "fill", "Fill")
        self._border_appearance(form, item, include_radius=(current == "rectangle"))

    def _image_source(self, form, item: dict):
        path_row = QtWidgets.QWidget(self._host)
        path_layout = QtWidgets.QHBoxLayout(path_row)
        path_layout.setContentsMargins(0, 0, 0, 0)
        path_edit = QtWidgets.QLineEdit(item["style"].get("image_path") or "", self._host)
        browse = Buttons.getFolderWidget(tooltip="Browse")
        browse.setFixedWidth(28)
        svg = item["type"] == "svg"
        browse.setToolTip("Choose an SVG file." if svg else "Choose an image or SVG file.")
        browse.clicked.connect(button_callback(self._browse_image, item["id"]))
        path_edit.editingFinished.connect(lambda wid=item["id"], w=path_edit: self._style(wid, image_path=w.text()))
        path_layout.addWidget(path_edit)
        path_layout.addWidget(browse)
        if not svg:
            path_layout.addWidget(Buttons.getPasteWidget(
                tooltip="Paste a screenshot from the clipboard (Windows Snipping Tool / Win+Shift+S).",
                callback=button_callback(self._paste_image, item["id"]),
            ))
        form.addRow("SVG" if svg else "Image", path_row)
        hint = QtWidgets.QLabel(
            "Use a self-contained SVG up to 4 MiB. Web panels animate it in designer stacking order. "
            "Scripts are disabled. The desktop preview may differ."
            if svg else "PNG, WebP, GIF, and SVG keep transparency. SVG is vector (Illustrator-friendly) and stays sharp at any size. Fill is only a backdrop behind those pixels. JPEG has no alpha.",
            self._host,
        )
        hint.setWordWrap(True)
        form.addRow(hint)

    def _image_look(self, form, item: dict):
        self._style_bool(
            form,
            item,
            "image_keep_aspect",
            "Keep aspect ratio",
            tooltip="Fit the picture inside the widget. Off stretches it to the widget size.",
        )
        if item["type"] != "svg":
            self._style_color(form, item, "fill", "Fill")
            self._border_appearance(form, item, include_radius=False)

    def _paddle_source(self, form, item: dict):
        start = QtWidgets.QDoubleSpinBox(self._host)
        start.setRange(-360.0, 360.0)
        start.setDecimals(1)
        start.setSuffix("°")
        start.setValue(float(item["style"].get("paddle_start_deg") or 0.0))
        start.valueChanged.connect(lambda v, wid=item["id"]: self._style(wid, paddle_start_deg=float(v)))
        form.addRow("Start angle", start)
        end = QtWidgets.QDoubleSpinBox(self._host)
        end.setRange(-360.0, 360.0)
        end.setDecimals(1)
        end.setSuffix("°")
        end.setValue(float(item["style"].get("paddle_end_deg") or 70.0))
        end.valueChanged.connect(lambda v, wid=item["id"]: self._style(wid, paddle_end_deg=float(v)))
        form.addRow("End angle", end)
        cur_dir = normalize_paddle_direction(item["style"].get("paddle_direction"))
        direction = _enum_radios(
            [("Clockwise", "cw"), ("Counter-clockwise", "ccw")],
            cur_dir,
            lambda v, wid=item["id"]: self._style(wid, paddle_direction=v),
        )
        form.addRow("Rotation", direction)
        path_row = QtWidgets.QWidget(self._host)
        path_layout = QtWidgets.QHBoxLayout(path_row)
        path_layout.setContentsMargins(0, 0, 0, 0)
        path_edit = QtWidgets.QLineEdit(item["style"].get("paddle_image") or "", self._host)
        path_edit.setPlaceholderText("Optional — replaces built-in art (pivot = image center)")
        browse = Buttons.getFolderWidget(tooltip="Browse")
        browse.setFixedWidth(28)
        browse.setToolTip(
            "Choose a custom paddle image. PNG with transparency works best. "
            "Pivot is the center of the image. Clear uses the built-in silhouette from your reference."
        )
        browse.clicked.connect(button_callback(self._browse_paddle_image, item["id"]))
        clear = Buttons.getClearWidget(
            label="Clear",
            tooltip="Use the built-in vector paddle.",
            callback=button_callback(self._style, item["id"], paddle_image="", rebuild=True),
        )
        path_edit.editingFinished.connect(lambda wid=item["id"], w=path_edit: self._style(wid, paddle_image=w.text().strip()))
        path_layout.addWidget(path_edit)
        path_layout.addWidget(browse)
        path_layout.addWidget(clear)
        form.addRow("Custom image", path_row)

    def _hat_source(self, form, item: dict):
        current = 8 if int(item["style"].get("hat_positions") or 4) >= 8 else 4
        positions = _enum_radios(
            [("4-position", 4), ("8-position", 8)],
            current,
            lambda v, wid=item["id"]: self._style(wid, hat_positions=int(v or 4)),
        )
        form.addRow("Positions", positions)

    def _application_source(self, form, item: dict):
        from .app_view import list_application_windows, window_choice_label

        style = item.get("style") or {}
        current_title = str(style.get("window_title") or "").strip()
        current_exe = str(style.get("window_exe") or "").strip()
        windows = list_application_windows()
        box = QDataComboBox()
        box.setSizeAdjustPolicy(QtWidgets.QComboBox.AdjustToMinimumContentsLengthWithIcon)
        box.setMinimumContentsLength(24)
        box.addItem("(none)", ("", "", ""))
        selected = 0
        for window in windows:
            title = str(window.get("title") or "")
            exe = str(window.get("exe") or "")
            path = str(window.get("path") or "")
            box.addItem(window_choice_label(title, exe), (title, exe, path))
            if title == current_title and (not current_exe or exe.casefold() == current_exe.casefold()):
                selected = box.count() - 1
        if current_title and selected == 0:
            box.addItem(f"{current_title}  (not running)", (current_title, current_exe, str(style.get("launch_path") or "")))
            selected = box.count() - 1
        box.setCurrentIndex(selected)

        def _on_window_chosen(_index, combo=box, wid=item["id"]):
            data = combo.currentData() or ("", "", "")
            if not isinstance(data, tuple):
                data = ("", "", "")
            title = str(data[0] if len(data) > 0 else "")
            exe = str(data[1] if len(data) > 1 else "")
            path = str(data[2] if len(data) > 2 else "")
            fields = {"window_title": title, "window_exe": exe}
            if path:
                fields["launch_path"] = path
            self._style(wid, **fields)
            from .app_view import ApplicationViewTracker

            updated = self.scene.widget_by_id(wid)
            if updated is not None:
                ApplicationViewTracker().sample(updated)

        box.currentIndexChanged.connect(_on_window_chosen)
        form.addRow("Application", box)

        def _on_refresh_windows(wid=item["id"]):
            from .app_view import ApplicationViewTracker

            ApplicationViewTracker().invalidate(wid)
            QtCore.QTimer.singleShot(0, self.rebuild)

        refresh = Buttons.getRefreshWidget(
            label="Refresh windows",
            tooltip="Re-scan visible top-level windows and capture the selected one again.",
            callback=_on_refresh_windows,
        )
        form.addRow(refresh)

        path_row = QtWidgets.QWidget(self._host)
        path_layout = QtWidgets.QHBoxLayout(path_row)
        path_layout.setContentsMargins(0, 0, 0, 0)
        path_edit = QtWidgets.QLineEdit(str(style.get("launch_path") or ""), self._host)
        path_edit.setPlaceholderText("Optional — exe to start if the window is not running")
        browse = Buttons.getFolderWidget(tooltip="Browse")
        browse.setFixedWidth(28)
        browse.setToolTip("Choose the executable to launch.")
        browse.clicked.connect(button_callback(self._browse_launch_path, item["id"]))
        clear = Buttons.getClearWidget(
            label="Clear",
            callback=button_callback(self._style, item["id"], launch_path=""),
        )
        path_edit.editingFinished.connect(lambda wid=item["id"], w=path_edit: self._style(wid, launch_path=w.text().strip()))
        path_layout.addWidget(path_edit)
        path_layout.addWidget(browse)
        path_layout.addWidget(clear)
        form.addRow("Launch path", path_row)

        args_edit = QtWidgets.QLineEdit(str(style.get("launch_args") or ""), self._host)
        args_edit.setPlaceholderText('Command-line arguments, e.g. --profile "My Pit"')
        args_edit.setToolTip("Arguments passed to the executable when it is launched. Quoted tokens stay together.")
        args_edit.editingFinished.connect(lambda wid=item["id"], w=args_edit: self._style(wid, launch_args=w.text()))
        form.addRow("Arguments", args_edit)

        launch_now = QDataPushButton("Launch now")
        launch_now.setToolTip("Start this executable with the arguments above.")
        launch_now.clicked.connect(button_callback(self._launch_application_now, item["id"]))
        form.addRow(launch_now)

        hint = QtWidgets.QLabel(
            "Shows a live picture of the selected window. Match is stored by window title "
            "(and process name when available). If the window is missing and Launch path is set, "
            "the overlay starts that program with the arguments. Some exclusive full-screen games cannot be captured.",
            self._host,
        )
        hint.setWordWrap(True)
        form.addRow(hint)

    def _application_look(self, form, item: dict):
        self._style_bool(
            form,
            item,
            "image_keep_aspect",
            "Keep aspect ratio",
            tooltip="Fit the captured window inside the widget. Off stretches it to the widget size.",
        )
        self._style_color(form, item, "fill", "Fill")
        self._border_appearance(form, item)

    def _remote_view_source(self, form, item: dict):
        from gremlin.remote_video import RemoteVideoHub

        style = item.get("style") or {}
        try:
            current_id = int(style.get("remote_client_id") or 0)
        except (TypeError, ValueError):
            current_id = 0
        client_box = QDataComboBox()
        client_box.addItem("(none)", 0)
        for cid, label, video in RemoteVideoHub().feed_clients():
            mark = " ●" if video else ""
            client_box.addItem(f"{label}{mark}", cid)
        idx = client_box.findData(current_id)
        client_box.setCurrentIndex(idx if idx >= 0 else 0)
        client_box.currentIndexChanged.connect(lambda _i, box=client_box, wid=item["id"]: self._style(wid, remote_client_id=int(box.currentData() or 0)))
        form.addRow("Remote client", client_box)

        def _on_refresh_clients():
            try:
                import gremlin.remote

                gremlin.remote.remote_client.requestIdentify()
            except Exception:
                pass
            # Defer rebuild — destroying this button mid-click hard-crashes Qt.
            QtCore.QTimer.singleShot(0, self.rebuild)

        refresh = Buttons.getRefreshWidget(
            label="Refresh clients",
            tooltip="Re-scan identified remote peers (run Identify from Remote Control if the list is empty).",
            callback=_on_refresh_clients,
        )
        form.addRow(refresh)
        hint = QtWidgets.QLabel(
            "Clients must enable Remote Control → Video return. Dot (●) means the peer advertised a video port. Master connects to that peer over TCP (default 6013).",
            self._host,
        )
        hint.setWordWrap(True)
        form.addRow(hint)

    def _remote_view_look(self, form, item: dict):
        self._style_bool(
            form,
            item,
            "image_keep_aspect",
            "Keep aspect ratio",
            tooltip="Fit the remote picture inside the widget. Off stretches to the widget size.",
        )
        self._style_color(form, item, "fill", "Fill")
        # Border controls come from _append_shared_appearance.

    def _mouse_source(self, form, item: dict):
        style = item.get("style") or {}
        current = normalize_mouse_mode(style.get("mouse_mode"))
        mode = _enum_radios(
            [("Displacement", "vjoy"), ("Standard", "standard")],
            current,
            lambda v, wid=item["id"]: self._on_mouse_mode(wid, str(v or "vjoy")),
        )
        form.addRow("Mode", mode)
        try:
            max_px = int(float(style.get("mouse_max") or 250))
        except (TypeError, ValueError):
            max_px = 250
        self._slider_int(
            form,
            "Max displacement",
            max_px,
            20,
            2000,
            lambda v, wid=item["id"]: self._style(wid, mouse_max=int(v)),
            tooltip="Screen pixels that map to a full-length arrow (Displacement) or the pad edge (Standard).",
        )
        if current == "standard":
            idle = QtWidgets.QDoubleSpinBox(self._host)
            idle.setRange(0.0, 10.0)
            idle.setSingleStep(0.1)
            idle.setDecimals(1)
            idle.setSuffix(" s")
            idle.setSpecialValueText("Off")
            try:
                idle.setValue(float(style.get("mouse_idle_s") if style.get("mouse_idle_s") is not None else 1.0))
            except (TypeError, ValueError):
                idle.setValue(1.0)
            idle.setToolTip("Return the mouse to the center after this much time with no movement. Off keeps the last position.")
            idle.valueChanged.connect(lambda v, wid=item["id"]: self._style(wid, mouse_idle_s=float(v)))
            form.addRow("Recenter after", idle)

    def _mouse_look(self, form, item: dict):
        style = item.get("style") or {}
        current = normalize_mouse_mode(style.get("mouse_mode"))
        self._style_color(form, item, "fill", "Fill")
        self._style_color(form, item, "indicator", "Arrow / mouse")
        if current == "vjoy":
            self._style_float(form, item, "needle_width", "Arrow width", 1, 16, step=0.5)
        else:
            self._style_float(form, item, "indicator_size", "Mouse size", 10, 80)
            self._style_bool(form, item, "show_dot_shadow", "Shadow")
        self._grid_appearance(form, item)
        self._crosshair_appearance(form, item)

    def _graph_source(self, form, item: dict):
        style = item.get("style") or {}
        period = QtWidgets.QDoubleSpinBox(self._host)
        period.setRange(0.5, 120.0)
        period.setSingleStep(0.5)
        period.setDecimals(1)
        period.setSuffix(" s")
        try:
            period.setValue(float(style.get("period_s") or 8.0))
        except (TypeError, ValueError):
            period.setValue(8.0)
        period.setToolTip("How much history the graph keeps on screen.")
        period.valueChanged.connect(lambda v, wid=item["id"]: self._style(wid, period_s=float(v)))
        form.addRow("Period", period)
        vmin = QtWidgets.QDoubleSpinBox(self._host)
        vmin.setRange(-10000.0, 10000.0)
        vmin.setDecimals(3)
        vmin.setSingleStep(0.1)
        try:
            vmin.setValue(float(style.get("value_min") if style.get("value_min") is not None else -1.0))
        except (TypeError, ValueError):
            vmin.setValue(-1.0)
        vmin.valueChanged.connect(lambda v, wid=item["id"]: self._style(wid, value_min=float(v)))
        form.addRow("Min", vmin)
        vmax = QtWidgets.QDoubleSpinBox(self._host)
        vmax.setRange(-10000.0, 10000.0)
        vmax.setDecimals(3)
        vmax.setSingleStep(0.1)
        try:
            vmax.setValue(float(style.get("value_max") if style.get("value_max") is not None else 1.0))
        except (TypeError, ValueError):
            vmax.setValue(1.0)
        vmax.valueChanged.connect(lambda v, wid=item["id"]: self._style(wid, value_max=float(v)))
        form.addRow("Max", vmax)
        unit = QtWidgets.QLineEdit(str(style.get("unit") or ""), self._host)
        unit.setPlaceholderText("%  °  or leave blank")
        unit.setToolTip("Shown next to the min / mid / max labels on the left.")
        unit.editingFinished.connect(lambda wid=item["id"], w=unit: self._style(wid, unit=w.text()))
        form.addRow("Unit", unit)

    def _graph_look(self, form, item: dict):
        self._style_color(form, item, "fill", "Fill")
        self._style_bool(form, item, "show_legend", "Show legend")
        self._grid_appearance(form, item)

    def _history_source(self, form, item: dict):
        from .graph_track import MAX_HISTORY_POINTS, MIN_HISTORY_POINTS, history_points

        points = QtWidgets.QSpinBox(self._host)
        points.setRange(MIN_HISTORY_POINTS, MAX_HISTORY_POINTS)
        points.setValue(history_points(item["style"]))
        points.setToolTip("Maximum number of samples shown. History records one data point per polling interval.")
        points.valueChanged.connect(lambda value: self._style(item["id"], history_points=value))
        form.addRow("Data points", points)
        self._style_bool(form, item, "history_trend", "Show trend line", "Draw a dashed linear fit over the visible samples.")

        unit = QtWidgets.QLineEdit(str(item["style"].get("unit") or ""), self._host)
        unit.setPlaceholderText("%, °C, or leave blank")
        unit.editingFinished.connect(lambda: self._style(item["id"], unit=unit.text()))
        form.addRow("Unit", unit)

    def _bars_source(self, form, item: dict):
        from .model import bars_value_range

        style = item.get("style") or {}
        self._orientation_combo(form, item)
        auto = QtWidgets.QCheckBox(self._host)
        auto.setChecked(bool(style.get("range_auto", True)))
        auto.setToolTip("Use −100…+100 when any selected axis is centered; 0…100 when every axis is 0–100%.")
        auto.toggled.connect(lambda v, wid=item["id"]: self._style(wid, rebuild=True, range_auto=bool(v)))
        form.addRow("Auto range", auto)
        vmin, vmax = bars_value_range(item)
        lo = QtWidgets.QDoubleSpinBox(self._host)
        lo.setRange(-10000.0, 10000.0)
        lo.setDecimals(1)
        lo.setSuffix(" %")
        lo.setValue(float(style.get("value_min") if style.get("value_min") is not None else vmin))
        lo.setEnabled(not bool(style.get("range_auto", True)))
        lo.valueChanged.connect(lambda v, wid=item["id"]: self._style(wid, value_min=float(v)))
        form.addRow("Min", lo)
        hi = QtWidgets.QDoubleSpinBox(self._host)
        hi.setRange(-10000.0, 10000.0)
        hi.setDecimals(1)
        hi.setSuffix(" %")
        hi.setValue(float(style.get("value_max") if style.get("value_max") is not None else vmax))
        hi.setEnabled(not bool(style.get("range_auto", True)))
        hi.valueChanged.connect(lambda v, wid=item["id"]: self._style(wid, value_max=float(v)))
        form.addRow("Max", hi)
        if bool(style.get("range_auto", True)):
            note = QtWidgets.QLabel(f"Current scale: {vmin:g} to {vmax:g} %", self._host)
            note.setWordWrap(True)
            form.addRow(note)

    def _bars_look(self, form, item: dict):
        self._style_color(form, item, "fill", "Fill")
        self._style_bool(form, item, "show_legend", "Show legend")
        self._grid_appearance(form, item)

    def _build_segment_appearance(self, item):
        form = self._section("Appearance")
        style = item["style"]
        self._build_palettes(form, item)
        self._opacity_slider(form, item)
        form.addRow("Segments", _enum_radios(
            [("7", "7"), ("14", "14")],
            "7" if style.get("segment_layout") == "7" else "14",
            lambda value: self._style(item["id"], segment_layout=value),
            tooltip="7 segments suit numbers. 14 segments also draw all letters A–Z.",
        ))
        cells = QtWidgets.QSpinBox(self._host)
        cells.setRange(MIN_CELLS, MAX_CELLS)
        cells.setValue(segment_count(style))
        cells.valueChanged.connect(lambda value: self._style(item["id"], segment_count=value))
        form.addRow("Characters", cells)
        decimals = QtWidgets.QSpinBox(self._host)
        decimals.setRange(-1, 6)
        decimals.setSpecialValueText("Auto")
        decimals.setValue(segment_decimals(style))
        decimals.valueChanged.connect(lambda value: self._style(item["id"], segment_decimals=value))
        decimals.setToolTip("Applies to numeric data. Incoming text keeps its original formatting.")
        form.addRow("Decimal places", decimals)
        digits = QtWidgets.QSpinBox(self._host)
        digits.setRange(1, MAX_CELLS)
        digits.setValue(segment_min_digits(style))
        digits.valueChanged.connect(lambda value: self._style(item["id"], segment_min_digits=value))
        digits.setToolTip("Adds leading zeros to numeric data before the decimal point.")
        form.addRow("Minimum integer digits", digits)
        self._preset_color_field(form, item, "fill_on", "Segment color", LED_COLOR_PRESETS)
        self._style_bool(form, item, "segment_power_default", "Power on when unbound")

    def _build_led_appearance(self, form, item: dict):
        if not item["style"].get("airbus_gear_indicator"):
            self._hardware_style(form, item)
            self._style_bool(form, item, "led_bezel", "Round bezel")
        slots = led_lamp_slots(item["style"])
        for slot in slots:
            key = f"led_{slot}_color"
            title = "Lens color" if len(slots) == 1 else f"{self._led_slot_label(item, slot)} lens"
            self._preset_color_field(form, item, key, title, LED_COLOR_PRESETS)

    def _hardware_style(self, form, item):
        control = _enum_radios(
            [("Retro", "retro"), ("Modern", "modern")],
            item["style"].get("hardware_style") or "retro",
            lambda value, wid=item["id"]: self._style(wid, hardware_style=value),
        )
        form.addRow("Style", control)

    def _set_selector_labels(self, widget_id, edit):
        labels = [label.strip() for label in edit.text().split(",") if label.strip()]
        item = self.scene.widget_by_id(widget_id)
        if item is None:
            return
        previous = selector_labels(item["style"])
        if not 2 <= len(labels) <= 12:
            edit.setText(", ".join(previous))
        elif tuple(labels) != previous:
            self._style(widget_id, selector_labels=labels)
            self._schedule_rebuild()

    def _preset_color_field(self, form, item, key, title, colors, *, fallback_key=None, follow_current=False):
        style = item["style"]
        color = style[key] if fallback_key is None else style.get(key) or style[fallback_key]
        swatch = ColorButton(color, allow_gradient=False)
        preset = QDataComboBox()
        preset.addItem("Custom color", None)
        if follow_current:
            preset.addItem("Current color", "")
        for name, color in colors.items():
            preset.addItem(name, color)
        preset.setCurrentIndex(1 if follow_current and not style.get(key) else max(0, preset.findData(swatch.value())))

        def choose_preset(_index):
            color = preset.currentData()
            if color or (follow_current and color == ""):
                swatch.set_value(color or item["style"][fallback_key])
                self._style(item["id"], **{key: color})

        def choose_color(color):
            with QtCore.QSignalBlocker(preset):
                preset.setCurrentIndex(max(0, preset.findData(color)))
            self._style(item["id"], **{key: color})

        preset.currentIndexChanged.connect(choose_preset)
        swatch.color_changed.connect(choose_color)
        row = QtWidgets.QHBoxLayout()
        row.addWidget(swatch)
        row.addWidget(preset, 1)
        form.addRow(title, row)

    def _tape_appearance(self, form, item: dict):
        style = item["style"]
        self._orientation_combo(form, item, style["orientation"])
        self._look_heading(form, "Scale")
        heading = item["type"] == "heading_tape"
        self._style_float(form, item, "tape_min", "Axis minimum" if heading else "Minimum", -10000000, 10000000)
        self._style_float(form, item, "tape_max", "Axis maximum" if heading else "Maximum", -10000000, 10000000)
        self._style_float(form, item, "tape_span", "Visible span", 0.01, 360 if heading else 10000000)
        units = QtWidgets.QLineEdit(str(style["tape_units"]), self._host)
        units.setMaxLength(16)
        units.editingFinished.connect(lambda: self._style(item["id"], tape_units=units.text().strip()))
        form.addRow("Units", units)
        self._look_heading(form, "Tick marks")
        self._style_bool(form, item, "tape_show_ticks", "Show tick marks")
        self._style_bool(form, item, "tape_show_labels", "Show tick labels")
        self._style_float(form, item, "tape_step", "Tick interval", 0.01, 10000000)
        cadence = QtWidgets.QSpinBox(self._host)
        cadence.setRange(1, 100)
        cadence.setValue(int(style["tape_major_every"]))
        cadence.valueChanged.connect(lambda value: self._style(item["id"], tape_major_every=value))
        form.addRow("Major tick every", cadence)
        self._style_float(form, item, "tape_tick_length", "Major tick length", 1, 150, 1)
        self._style_float(form, item, "tape_tick_width", "Tick width", 0.25, 12, 0.25)
        self._style_float(form, item, "tape_font_size", "Text size", 4, 120, 1)
        self._look_heading(form, "Colors")
        self._style_color(form, item, "fill", "Background")
        self._style_bool(form, item, "border_enabled", "Show border")
        self._style_color(form, item, "border", "Border")
        self._style_color(form, item, "tape_tick_color", "Tick marks")
        self._style_color(form, item, "font_color", "Tick labels")
        self._style_color(form, item, "tape_marker_color", "Current value and index")

    @staticmethod
    def _led_slot_label(item: dict, slot: str) -> str:
        if item["style"].get("airbus_gear_indicator"):
            return {"left": "UNLK", "right": "Downlocked"}[slot]
        if led_is_vertical(item["style"]):
            return {"left": "Top", "middle": "Middle", "right": "Bottom"}[slot]
        return slot.title()

    def _build_led_settings(self, item: dict):
        form = self._section("LED Status Light")
        slots = led_lamp_slots(item["style"])
        if not item["style"].get("airbus_gear_indicator"):
            variant = QDataComboBox()
            for key in LED_VARIANTS:
                variant.addItem(key.title(), key)
            variant.setCurrentIndex(len(slots) - 1)
            variant.currentIndexChanged.connect(lambda _i: self._set_led_variant(item, variant.currentData()))
            form.addRow("Variant", variant)
            orientation = QDataComboBox()
            orientation.addItem("Horizontal", "horizontal")
            orientation.addItem("Vertical", "vertical")
            orientation.setCurrentIndex(int(led_is_vertical(item["style"])))
            orientation.currentIndexChanged.connect(lambda _i: self._set_led_orientation(item, orientation.currentData()))
            form.addRow("Orientation", orientation)
    def _build_led_inputs(self, item: dict):
        slots = led_lamp_slots(item["style"])
        if len(slots) == 2:
            form = self._input_configuration_section("Shared input settings")
            self._style_bool(form, item, "led_reverse", "Reverse shared input")
            note = QtWidgets.QLabel(
                "The shared input selects one lamp. Individual lamp inputs override it for that lamp.", self._host
            )
            note.setWordWrap(True)
            form.addRow(note)

        for slot in led_input_slots(item["style"]):
            title = "Shared input" if slot == "shared" else (
                "Lamp" if len(slots) == 1 else f"{self._led_slot_label(item, slot)} lamp"
            )
            group = self._input_configuration_section(title)
            self._build_led_input_operation(group, item, slot)
            for index in range(len(item["led_inputs"].get(slot, []))):
                channel = f"led_inputs.{slot}.{index}"
                rows = self._build_channel(item, channel, f"{title} {index + 1}", force_type="button", show_clear=False)
                delete = Buttons.getDeleteWidget(callback=button_callback(self._remove_led_input, item, slot, index))
                self._place_input_remove(group, rows, f"{title} {index + 1}", delete)
            group.addRow(
                Buttons.getAddWidget(label="Add input", callback=button_callback(self._add_led_input, item, slot))
            )

    def _place_binding_action(self, form, button):
        form.addRow(button)

    def _input_configuration_section(self, title):
        return self._section(title)

    def _build_led_input_operation(self, form, item, slot):
        pass

    def _place_input_remove(self, configuration, form, label, button):
        form.addRow("", button)

    def _set_led_variant(self, item: dict, variant: str):
        old_count = len(led_lamp_slots(item["style"]))
        new_count = len(LED_VARIANTS[variant])
        width, height = DEFAULT_SIZES["led"]
        vertical = led_is_vertical(item["style"])
        old_size = (width, height * old_count) if vertical else (width * old_count, height)
        fields = {"style": {"led_variant": variant}}
        if (item["w"], item["h"]) == old_size:
            fields["h" if vertical else "w"] = (height if vertical else width) * new_count
        self.scene.push_undo()
        self.scene.apply_widget_update(item["id"], **fields)
        self._schedule_rebuild()

    def _set_led_orientation(self, item: dict, orientation: str):
        fields = {"style": {"led_orientation": orientation}}
        if len(led_lamp_slots(item["style"])) > 1:
            fields.update(w=item["h"], h=item["w"])
        self.scene.push_undo()
        self.scene.apply_widget_update(item["id"], **fields)
        self._schedule_rebuild()

    def _add_led_input(self, item: dict, slot: str):
        inputs = dict(item["led_inputs"])
        inputs[slot] = [*inputs.get(slot, []), default_toggle_binding()]
        self.scene.push_undo()
        self.scene.apply_widget_update(item["id"], led_inputs=inputs)
        self._schedule_rebuild()

    def _remove_led_input(self, item: dict, slot: str, index: int):
        inputs = dict(item["led_inputs"])
        rows = list(inputs.get(slot, []))
        if index >= len(rows):
            return
        rows.pop(index)
        inputs[slot] = rows
        self.scene.push_undo()
        self.scene.apply_widget_update(item["id"], led_inputs=inputs)
        self._schedule_rebuild()

    def _stats_source(self, form, item: dict):
        style = item.get("style") or {}
        self._orientation_combo(form, item)
        clock_cur = "12h" if str(style.get("time_format") or "24h").casefold() in ("12h", "12", "ampm") else "24h"
        clock = _enum_radios(
            [("24-hour", "24h"), ("12-hour", "12h")],
            clock_cur,
            lambda v, wid=item["id"]: self._style(wid, time_format=str(v or "24h")),
        )
        form.addRow("Time format", clock)
        unit_cur = "F" if str(style.get("temp_unit") or "C").casefold() == "f" else "C"
        unit = _enum_radios(
            [("Celsius", "C"), ("Fahrenheit", "F")],
            unit_cur,
            lambda v, wid=item["id"]: self._style(wid, temp_unit=str(v or "C")),
        )
        form.addRow("Temperature", unit)
        hint = QtWidgets.QLabel(
            "Add one or more stats in Datasets, each with its own color. FPS is in-game (MSI Afterburner / RTSS). A Manual counter increments and decrements from keybinds.",
            self._host,
        )
        hint.setWordWrap(True)
        form.addRow(hint)

    def _stats_look(self, form, item: dict):
        self._style_color(form, item, "fill", "Fill")
        self._style_bool(form, item, "show_caption", "Show stat names")

    def _stats_for(self, item: dict) -> list[dict]:
        return normalize_stat_series(item.get("stats"), (item.get("style") or {}).get("stat") or "time")

    def _build_stat_datasets(self, item: dict):
        form = self._input_configuration_section("Datasets")
        hint = QtWidgets.QLabel(
            "Each dataset is one value on this counter. Pick a color per row. Remove all but one if you only need a single reading.", self._host
        )
        hint.setWordWrap(True)
        form.addRow(hint)
        stats = self._stats_for(item)
        for index, entry in enumerate(stats):
            box = self._stat_entry_box(item, entry, index, configuration=form)
            if box is not None:
                form.addRow(box)
        add = Buttons.getAddWidget(
            label="Add stat",
            callback=button_callback(self._add_stat_entry, item["id"]),
        )
        form.addRow(add)

    def _stat_entry_box(self, item: dict, entry: dict, index: int, *, configuration=None) -> QtWidgets.QGroupBox:
        from .sys_stats import STAT_CHOICES, normalize_stat, stat_caption

        kind = normalize_stat(entry.get("stat"))
        title = str(entry.get("label") or "").strip() or stat_caption(kind)
        box = QtWidgets.QGroupBox(f"{index + 1}. {title}", self._host)
        form = QtWidgets.QFormLayout(box)
        form.setLabelAlignment(QtCore.Qt.AlignRight)
        sid = str(entry.get("id") or "")
        combo = QDataComboBox()
        for key, label in STAT_CHOICES:
            combo.addItem(label, key)
        found = combo.findData(kind)
        combo.setCurrentIndex(found if found >= 0 else 0)
        combo.currentIndexChanged.connect(
            lambda _i, c=combo, wid=item["id"], ident=sid: self._set_stat_entry(wid, ident, rebuild=True, stat=str(c.currentData() or "time"))
        )
        form.addRow("Stat", combo)
        color = ColorButton(entry.get("color") or GRAPH_SERIES_COLORS[index % len(GRAPH_SERIES_COLORS)])
        color.color_changed.connect(lambda v, wid=item["id"], ident=sid: self._set_stat_entry(wid, ident, color=v))
        form.addRow("Color", color)
        label = _multiline_text_field(
            str(entry.get("label") or ""),
            self._host,
            lines=2,
            placeholder=stat_caption(kind),
        )
        label.editingFinished.connect(lambda wid=item["id"], ident=sid, w=label: self._set_stat_entry(wid, ident, label=w.text()))
        form.addRow("Caption", label)
        if kind == "custom":
            add_message_binding_fields(
                form, box, entry, "custom",
                lambda **fields: self._set_stat_entry(item["id"], sid, **fields),
                axis=True, native=True,
            )
        if kind == "telemetry":
            from gremlin.telemetry.picker import TelemetryCommandPicker

            picker = TelemetryCommandPicker(str(entry.get("telemetry_address") or ""), box)

            def select_command(address):
                if address:
                    self._set_stat_entry(item["id"], sid, telemetry_address=address)

            picker.selection_changed.connect(select_command)
            form.addRow(picker)
            argument = self._own(QDoubleClickSpinBox())
            argument.setRange(0, 256)
            argument.setSpecialValueText("All")
            argument.setValue(entry.get("telemetry_argument") or 0)
            argument.valueChanged.connect(
                lambda value, wid=item["id"], ident=sid: self._set_stat_entry(wid, ident, telemetry_argument=value)
            )
            form.addRow("Argument", argument)
        if kind == "manual":
            from .sys_stats import ManualCounterTracker

            try:
                persisted = int(entry.get("value") or 0)
            except (TypeError, ValueError):
                persisted = 0
            current = ManualCounterTracker().peek_value(str(item.get("id") or ""), sid, persisted)
            value = self._own(QDoubleClickSpinBox())
            value.setRange(0, 999999)
            value.setValue(max(0, current))
            value.setToolTip("Current counter value. Edits apply immediately and are saved with the profile.")
            value.valueChanged.connect(lambda v, wid=item["id"], ident=sid: self._set_manual_stat_value(wid, ident, int(v)))
            form.addRow("Value", value)
            step = self._own(QDoubleClickSpinBox())
            step.setRange(1, 100)
            step.setValue(int(entry.get("step") or 1))
            step.valueChanged.connect(lambda v, wid=item["id"], ident=sid: self._set_stat_entry(wid, ident, step=int(v)))
            form.addRow("Step", step)
            fake = {
                "id": f"stat:{item['id']}:{sid}",
                "type": "button",
                "binding": entry.get("binding"),
                "binding_y": entry.get("binding_y"),
                "binding_z": entry.get("binding_z"),
            }
            self._build_channel(
                fake,
                "binding",
                "Increment",
                force_type="button",
                extra_hint="Press adds Step to the counter. Keyboard/mouse, physical, virtual, state, or mode.",
                form=form,
            )
            self._build_channel(
                fake,
                "binding_y",
                "Decrement",
                force_type="button",
                extra_hint="Optional. Press subtracts Step (not below zero).",
                form=form,
            )
            self._build_channel(
                fake,
                "binding_z",
                "Reset",
                force_type="button",
                extra_hint="Optional. Press sets the counter to 0.",
                form=form,
            )
        if len(self._stats_for(item)) > 1:
            remove = Buttons.getRemoveWidget(
                label="Remove",
                callback=button_callback(self._remove_stat_entry, item["id"], sid),
            )
            self._place_input_remove(configuration, form, f"Stat {index + 1}", remove)
        return box

    def _set_manual_stat_value(self, widget_id: str, stat_id: str, value: int):
        """Update a manual counter's persisted and live tally from the designer."""
        if self._building:
            return
        from .sys_stats import ManualCounterTracker

        clamped = ManualCounterTracker().set_value(widget_id, stat_id, value)
        self._set_stat_entry(widget_id, stat_id, value=clamped)

    def _set_stat_entry(self, widget_id: str, stat_id: str, rebuild: bool = False, **fields):
        if self._building:
            return
        item = self.scene.widget_by_id(widget_id)
        if not item:
            return
        stats = self._stats_for(item)
        updated = False
        for entry in stats:
            if str(entry.get("id") or "") != str(stat_id):
                continue
            entry.update(fields)
            updated = True
            break
        if not updated:
            return
        self._update(widget_id, stats=stats)
        if rebuild:
            self.rebuild()

    def _add_stat_entry(self, widget_id: str):
        if self._building:
            return
        item = self.scene.widget_by_id(widget_id)
        if not item:
            return
        self.scene.push_undo()
        stats = self._stats_for(item)
        stats.append(default_stat_entry(len(stats), "cpu"))
        self._update(widget_id, stats=stats)
        self.rebuild()

    def _remove_stat_entry(self, widget_id: str, stat_id: str):
        if self._building:
            return
        item = self.scene.widget_by_id(widget_id)
        if not item:
            return
        stats = [entry for entry in self._stats_for(item) if str(entry.get("id") or "") != str(stat_id)]
        if not stats:
            return
        self.scene.push_undo()
        self._update(widget_id, stats=stats)
        self.rebuild()

    def _bind_stat(self, widget_id: str, stat_id: str, channel: str, rebuild: bool = False, **fields):
        if self._building:
            return
        item = self.scene.widget_by_id(widget_id)
        if not item:
            return
        stats = self._stats_for(item)
        updated = False
        for entry in stats:
            if str(entry.get("id") or "") != str(stat_id):
                continue
            binding = normalize_toggle_binding(entry.get(channel))
            binding.update(fields)
            entry[channel] = normalize_toggle_binding(binding)
            updated = True
            break
        if not updated:
            return
        self._update(widget_id, stats=stats)
        if rebuild:
            self.rebuild()

    def _stopwatch_source(self, form, item: dict):
        from .stopwatch_track import normalize_stopwatch_face, normalize_stopwatch_format

        style = item.get("style") or {}
        face = _enum_radios(
            [("Digital", "digital"), ("Analog", "analog")],
            normalize_stopwatch_face(style.get("stopwatch_face")),
            lambda v, wid=item["id"]: self._style(wid, rebuild=True, stopwatch_face=str(v or "digital")),
        )
        form.addRow("Display", face)
        fmt = _enum_radios(
            [("mm:ss", "mmss"), ("hh:mm:ss", "hhmmss")],
            normalize_stopwatch_format(style.get("stopwatch_format")),
            lambda v, wid=item["id"]: self._style(wid, stopwatch_format=str(v or "mmss")),
        )
        form.addRow("Format", fmt)

    def _stopwatch_look(self, form, item: dict):
        from .stopwatch_track import normalize_stopwatch_face

        style = item.get("style") or {}
        self._style_color(form, item, "fill", "Fill")
        if normalize_stopwatch_face(style.get("stopwatch_face")) == "analog":
            self._look_heading(form, "Hour needle")
            self._style_color(form, item, "needle_hour_color", "Color")
            self._style_float(form, item, "needle_hour_width", "Width", 0.5, 16, step=0.5)
            self._style_bool(form, item, "needle_hour_arrow", "Arrow at tip")
            self._look_heading(form, "Minute needle")
            self._style_color(form, item, "needle_minute_color", "Color")
            self._style_float(form, item, "needle_minute_width", "Width", 0.5, 16, step=0.5)
            self._style_bool(form, item, "needle_minute_arrow", "Arrow at tip")
            self._look_heading(form, "Second needle")
            self._style_color(form, item, "needle_second_color", "Color")
            self._style_float(form, item, "needle_second_width", "Width", 0.5, 16, step=0.5)
            self._style_bool(form, item, "needle_second_arrow", "Arrow at tip")

    def _ocr_appearance(self, form, item: dict):
        """Border-only appearance for unarmed / armed OCR capture frames."""
        hint = QtWidgets.QLabel(
            "OCR frames use a border only (no fill, image, or shadow). "
            "Unarmed and Armed each have their own on/off border. "
            "The live overlay draws the frame; status text stays in the designer.",
            self._host,
        )
        hint.setWordWrap(True)
        form.addRow(hint)
        self._style_float(form, item, "corner_radius", "Corner radius", 0, 200)
        self._ocr_border_state(form, item, armed=False)
        self._ocr_border_state(form, item, armed=True)

    def _ocr_border_state(self, form, item: dict, *, armed: bool):
        style = item.get("style") or {}
        heading = "Armed border" if armed else "Unarmed border"
        self._look_heading(form, heading)

        enabled_key = "border_enabled_on" if armed else "border_enabled"
        enabled = ocr_border_is_enabled(style, armed=armed)
        dependents: list[QtWidgets.QWidget] = []

        toggle = _enum_radios(
            [("On", "on"), ("Off", "off")],
            "on" if enabled else "off",
            None,
        )
        form.addRow("Border", toggle)

        color_key = "border_on" if armed else "border"
        fallback = "#6ecf8e" if armed else "#3a6ea5"
        values = [(w.get("style") or {}).get(color_key) for w in self.scene.selected_widgets()] or [style.get(color_key)]
        same = all(v == values[0] for v in values)
        color_btn = ColorButton(values[0] or fallback)
        if not same:
            color_btn.setToolTip("Multiple values — pick a color to apply to all")
        color_btn.color_changed.connect(lambda v, wid=item["id"], k=color_key: self._style(wid, **{k: v}))
        form.addRow("Color", color_btn)
        dependents.append(color_btn)

        width_key = "border_width_on" if armed else "border_width"
        width = QtWidgets.QDoubleSpinBox(self._host)
        width.setRange(0.5, 20)
        width.setSingleStep(0.5)
        try:
            width.setValue(float(style.get(width_key) if style.get(width_key) is not None else style.get("border_width") or 2.0))
        except (TypeError, ValueError):
            width.setValue(2.0)
        width.valueChanged.connect(lambda v, wid=item["id"], k=width_key: self._style(wid, **{k: float(v)}))
        form.addRow("Width", width)
        dependents.append(width)

        style_key = "border_style_on" if armed else "border_style"
        current_style = normalize_ocr_border_style(style.get(style_key) or style.get("border_style"))
        style_radios = _enum_radios(
            [("Solid", "solid"), ("Dashed", "dashed"), ("Dotted", "dotted")],
            current_style,
            lambda v, wid=item["id"], k=style_key: self._style(wid, **{k: normalize_ocr_border_style(v)}, rebuild=True),
        )
        form.addRow("Style", style_radios)
        dependents.append(style_radios)

        dash_keys = {
            "size": "border_dash_size_on" if armed else "border_dash_size",
            "amount": "border_dash_amount_on" if armed else "border_dash_amount",
            "spacing": "border_dash_spacing_on" if armed else "border_dash_spacing",
        }
        dash_widgets: list[QtWidgets.QWidget] = []

        size = QtWidgets.QDoubleSpinBox(self._host)
        size.setRange(1.0, 200.0)
        size.setSingleStep(1.0)
        size.setToolTip("Length of each dash (or dot diameter when dotted), in pixels.")
        try:
            size.setValue(float(style.get(dash_keys["size"]) or 8.0))
        except (TypeError, ValueError):
            size.setValue(8.0)
        size.valueChanged.connect(lambda v, wid=item["id"], k=dash_keys["size"]: self._style(wid, **{k: float(v)}))
        form.addRow("Dash size", size)
        dash_widgets.append(size)
        dependents.append(size)

        amount = QtWidgets.QSpinBox(self._host)
        amount.setRange(0, 64)
        amount.setSpecialValueText("Auto")
        amount.setToolTip("Preferred number of dashes along the longer edge (0 = use Dash size as given). Spacing is still applied between dashes.")
        try:
            amount.setValue(int(style.get(dash_keys["amount"]) or 0))
        except (TypeError, ValueError):
            amount.setValue(0)
        amount.valueChanged.connect(lambda v, wid=item["id"], k=dash_keys["amount"]: self._style(wid, **{k: int(v)}))
        form.addRow("Dash amount", amount)
        dash_widgets.append(amount)
        dependents.append(amount)

        spacing = QtWidgets.QDoubleSpinBox(self._host)
        spacing.setRange(0.0, 200.0)
        spacing.setSingleStep(1.0)
        spacing.setToolTip("Gap between dashes or dots, in pixels.")
        try:
            spacing.setValue(float(style.get(dash_keys["spacing"]) or 4.0))
        except (TypeError, ValueError):
            spacing.setValue(4.0)
        spacing.valueChanged.connect(lambda v, wid=item["id"], k=dash_keys["spacing"]: self._style(wid, **{k: float(v)}))
        form.addRow("Dash spacing", spacing)
        dash_widgets.append(spacing)
        dependents.append(spacing)

        patterned = current_style in ("dashed", "dotted")

        def _sync_dash(on: bool):
            _set_form_rows_visible(form, dash_widgets, on and patterned)

        def _sync(on: bool):
            _set_form_rows_visible(form, dependents, on)
            if on:
                _sync_dash(True)
            else:
                _set_form_rows_visible(form, dash_widgets, False)

        def _on_toggle(value, wid=item["id"], key=enabled_key, width_box=width, wkey=width_key):
            on = str(value or "on") == "on"
            fields: dict = {key: on}
            if on:
                try:
                    current = float(
                        (self.scene.widget_by_id(wid) or item).get("style", {}).get(wkey)
                        or (self.scene.widget_by_id(wid) or item).get("style", {}).get("border_width")
                        or 0
                    )
                except (TypeError, ValueError, AttributeError):
                    current = 0.0
                if current <= 0:
                    fields[wkey] = 2.0
                    width_box.blockSignals(True)
                    width_box.setValue(2.0)
                    width_box.blockSignals(False)
            self._style(wid, **fields)
            _sync(on)

        toggle._callback = _on_toggle
        _sync(enabled)

    def _ocr_source(self, form, item: dict):
        from .ocr_engine import engine_status
        from .ocr_track import OcrOverlayTracker

        style = item.get("style") or {}
        region = _enum_radios(
            [("Widget region", "widget"), ("Full screen", "fullscreen")],
            normalize_ocr_region(style.get("ocr_region")),
            lambda v, wid=item["id"]: self._style(wid, ocr_region=normalize_ocr_region(v)),
            tooltip="Widget region captures the desktop under this widget. Full screen uses the overlay monitor.",
        )
        form.addRow("Region", region)

        conf = normalize_ocr_confidence(style.get("ocr_confidence"))
        conf_spin = QtWidgets.QDoubleSpinBox(self._host)
        conf_spin.setRange(0.10, 1.00)
        conf_spin.setSingleStep(0.01)
        conf_spin.setDecimals(2)
        conf_spin.setValue(conf)
        conf_spin.setToolTip(
            "Minimum OCR confidence (default 0.70). Lines scoring below this are ignored "
            "when the engine reports confidence (RapidOCR). Windows OCR does not expose "
            "per-line scores, so this filter has no effect there."
        )
        conf_spin.valueChanged.connect(lambda v, wid=item["id"]: self._style(wid, ocr_confidence=normalize_ocr_confidence(v)))
        form.addRow("Min confidence", conf_spin)

        engine = _enum_radios(
            [("Auto", "auto"), ("RapidOCR", "rapid"), ("Windows OCR", "windows")],
            normalize_ocr_engine(style.get("ocr_engine")),
            lambda v, wid=item["id"]: self._style(wid, ocr_engine=normalize_ocr_engine(v)),
        )
        form.addRow("Engine", engine)
        status = engine_status()
        status_lbl = QtWidgets.QLabel(str(status.get("summary") or ""), self._host)
        status_lbl.setWordWrap(True)
        form.addRow("Status", status_lbl)

        interval = QtWidgets.QSpinBox(self._host)
        interval.setRange(100, 5000)
        interval.setSingleStep(50)
        interval.setSuffix(" ms")
        try:
            interval.setValue(int(style.get("ocr_interval_ms") or 400))
        except (TypeError, ValueError):
            interval.setValue(400)
        interval.setToolTip("How often to scan while armed.")
        interval.valueChanged.connect(lambda v, wid=item["id"]: self._style(wid, ocr_interval_ms=int(v)))
        form.addRow("Scan interval", interval)

        miss = QtWidgets.QSpinBox(self._host)
        miss.setRange(1, 20)
        miss.setValue(normalize_ocr_miss_tolerance(style.get("ocr_miss_tolerance")))
        miss.setToolTip(
            "Consecutive non-matching scans before a held rule releases (default 3). Raise this if hold-mode labels flash while the text is still on screen."
        )
        miss.valueChanged.connect(lambda v, wid=item["id"]: self._style(wid, ocr_miss_tolerance=normalize_ocr_miss_tolerance(v)))
        form.addRow("Miss tolerance", miss)

        tracker = OcrOverlayTracker()
        last_text = tracker.last_text(item)
        scan_status = tracker.status(item)
        last = QtWidgets.QLabel("\n".join(text for text in (scan_status, last_text) if text) or "—", self._host)
        last.setWordWrap(True)
        last.setTextInteractionFlags(QtCore.Qt.TextSelectableByMouse)
        form.addRow("Last text", last)

        btn_row = QtWidgets.QWidget(self._host)
        btn_layout = QtWidgets.QHBoxLayout(btn_row)
        btn_layout.setContentsMargins(0, 0, 0, 0)
        test = QDataPushButton("Test once")
        test.setToolTip("Highlights the OCR region on screen, counts down 5 seconds so you can place text, then captures that region and runs OCR.")
        test.clicked.connect(button_callback(self._ocr_test_once, item["id"]))
        stop = QDataPushButton("Stop OCR")
        stop.setToolTip("Cancel this widget's scan or test and discard pending detections. Release and re-arm to scan again.")
        stop.clicked.connect(button_callback(self._ocr_stop, item["id"]))
        clear = QDataPushButton("Clear results")
        clear.setToolTip("Clear last OCR text, status, and rule match state for this widget.")
        clear.clicked.connect(button_callback(self._ocr_clear_results, item["id"]))
        btn_layout.addWidget(test)
        btn_layout.addWidget(stop)
        btn_layout.addWidget(clear)
        btn_layout.addStretch(1)
        form.addRow(btn_row)
        hint = QtWidgets.QLabel(
            "Arm scanning in Arming (Continuous Toggle/Hold, or Single/Multiple pulses). Each rule below fires its own output binding when text matches. "
            "Test once outlines the capture region on the chosen monitor for 5 seconds before OCR. "
            "The live overlay draws the Appearance border for unarmed/armed. "
            "Designer status text (OCR · region, hits) is editor-only.",
            self._host,
        )
        hint.setWordWrap(True)
        form.addRow(hint)

    def _ocr_test_once(self, widget_id: str):
        if self._building:
            return
        item = self.scene.widget_by_id(widget_id)
        if not item:
            return
        from .ocr_track import OcrOverlayTracker

        OcrOverlayTracker().test_once(item, on_done=self._ocr_test_done)
        self.rebuild()

    def _ocr_test_done(self, _text):
        if self._is_alive():
            self.rebuild()

    def _ocr_stop(self, widget_id: str):
        from .ocr_track import OcrOverlayTracker

        OcrOverlayTracker().cancel(widget_id)
        self.rebuild()

    def _ocr_clear_results(self, widget_id: str):
        if self._building:
            return
        item = self.scene.widget_by_id(widget_id)
        if not item:
            return
        from .ocr_track import OcrOverlayTracker

        OcrOverlayTracker().clear_results(item)
        self.rebuild()

    def _build_ocr_rules(self, item: dict):
        form = self._section("Rules")
        hint = QtWidgets.QLabel(
            "Contain / Exact match against Texts (semicolon-separated). "
            "Any text (region) ignores Texts and uses whatever OCR reads in the widget. "
            "While matched the rule acts as a pressed overlay button; when not matched it is released. "
            "Use Map… for containers and actions.",
            self._host,
        )
        hint.setWordWrap(True)
        form.addRow(hint)

        pack_row = QtWidgets.QWidget(self._host)
        pack_layout = QtWidgets.QHBoxLayout(pack_row)
        pack_layout.setContentsMargins(0, 0, 0, 0)
        load_pack = QDataPushButton("Load pack…")
        load_pack.setToolTip("Load a built-in OCR rule pack (e.g. SC mineables).")
        load_pack.clicked.connect(button_callback(self._ocr_load_pack, item["id"]))
        import_btn = QDataPushButton("Import…")
        import_btn.setToolTip("Import OCR rules from a .json pack file.")
        import_btn.clicked.connect(button_callback(self._ocr_import_pack, item["id"]))
        export_btn = QDataPushButton("Export…")
        export_btn.setToolTip("Export these OCR rules as a shareable .json pack.")
        export_btn.clicked.connect(button_callback(self._ocr_export_pack, item["id"]))
        pack_layout.addWidget(load_pack)
        pack_layout.addWidget(import_btn)
        pack_layout.addWidget(export_btn)
        pack_layout.addStretch(1)
        form.addRow(pack_row)

        rules = normalize_ocr_rules(item.get("ocr_rules"))
        for index, rule in enumerate(rules):
            form.addRow(self._ocr_rule_box(item, rule, index))
        add = Buttons.getAddWidget(
            label="Add rule",
            callback=button_callback(self._add_ocr_rule, item["id"]),
        )
        form.addRow(add)

    def _ocr_rule_box(self, item: dict, rule: dict, index: int) -> QtWidgets.QGroupBox:
        from .overlay_input import find_overlay_input, overlay_input_has_mappings, overlay_mapping_summary_lines

        title = str(rule.get("name") or rule.get("display_name") or f"Rule {index + 1}")
        box = QtWidgets.QGroupBox(title, self._host)
        form = QtWidgets.QFormLayout(box)
        form.setLabelAlignment(QtCore.Qt.AlignRight)
        rule_id = str(rule.get("id") or "")
        match_mode = normalize_ocr_match(rule.get("match"))
        if normalize_ocr_capture(rule.get("capture")) in ("region", "handle", "any", "text"):
            match_mode = "any"
        region_mode = match_mode == "any"

        texts = QDataLineEdit(
            "; ".join(split_ocr_texts(rule.get("texts") if rule.get("texts") is not None else rule.get("text"))),
            parent=self._host,
        )
        texts.setPlaceholderText("(not used — OCR region is the handle)" if region_mode else "3,200; 6,400")
        texts.setToolTip(
            "Ignored in Any text (region) mode — whatever OCR reads becomes the detection label. "
            "For Contain/Exact: semicolon or newline separated, so a thousands comma stays in the value. "
            "The rule matches if any value is found."
        )
        texts.setEnabled(not region_mode)
        texts.editingFinished.connect(lambda wid=item["id"], rid=rule_id, w=texts: self._update_ocr_rule(wid, rid, texts=w.text()))
        form.addRow("Texts", texts)

        name = QDataLineEdit(str(rule.get("name") or rule.get("display_name") or ""), parent=self._host)
        name.setPlaceholderText("e.g. Quantainium")
        name.setToolTip("Rule title. For Contain/Exact with Base, also drives the detection label (×count).")
        name.editingFinished.connect(lambda wid=item["id"], rid=rule_id, w=name: self._update_ocr_rule(wid, rid, name=w.text()))
        form.addRow("Name", name)

        match = _enum_radios(
            [("Contain", "contain"), ("Exact", "exact"), ("Any text (region)", "any")],
            match_mode,
            lambda v, wid=item["id"], rid=rule_id: self._update_ocr_rule(wid, rid, match=normalize_ocr_match(v), rebuild=True),
            tooltip=("Contain / Exact: match Texts. Any text (region): fire whenever OCR reads something."),
        )
        form.addRow("Match", match)

        base_spin = self._own(QDoubleClickSpinBox())
        base_spin.setRange(0, 100000)
        base_spin.setSpecialValueText("—")
        base_val = normalize_ocr_base(rule.get("base"))
        base_spin.setValue(int(base_val or 0))
        base_spin.setToolTip("Signature base for rock count (count = signature ÷ base). 0 = unused. Ignored for region capture.")
        base_spin.setEnabled(not region_mode)
        base_spin.valueChanged.connect(lambda v, wid=item["id"], rid=rule_id: self._update_ocr_rule(wid, rid, base=v or None))
        form.addRow("Base", base_spin)

        input_id = ocr_rule_input_id(str(item.get("id") or ""), rule_id)
        mapped = find_overlay_input(input_id)
        # Live OverlayInput can be empty after profile load even when rule.mapping_xml
        # still has the Map… dump — rehydrate so the summary matches the Map dialog.
        if not overlay_input_has_mappings(mapped):
            xml = str(rule.get("mapping_xml") or "").strip()
            if xml:
                from .overlay_input import apply_overlay_mapping_xml

                mapped = apply_overlay_mapping_xml(input_id, f"OCR · {title}", xml) or find_overlay_input(input_id)
        for line in overlay_mapping_summary_lines(mapped):
            summary = QtWidgets.QLabel(line, self._host)
            summary.setWordWrap(True)
            form.addRow(summary)
        caption = "Edit mappings..." if overlay_input_has_mappings(mapped) else "Map..."
        map_btn = QDataPushButton(caption)
        map_btn.setToolTip("Open the standard button mapping dialog for this OCR rule.")
        map_btn.clicked.connect(button_callback(self._open_ocr_rule_mappings, item["id"], rule_id))
        form.addRow(map_btn)

        remove = Buttons.getDeleteWidget(
            tooltip="Remove this rule",
            callback=button_callback(self._remove_ocr_rule, item["id"], rule_id),
        )
        form.addRow(remove)
        return box

    def _open_ocr_rule_mappings(self, widget_id: str, rule_id: str):
        item = self.scene.widget_by_id(widget_id)
        if not item:
            return
        rules = normalize_ocr_rules(item.get("ocr_rules"))
        rule = next((r for r in rules if str(r.get("id") or "") == str(rule_id)), None)
        if not rule:
            return
        from .mapping_dialog import OverlayMappingDialog

        try:
            dialog = OverlayMappingDialog(item, parent=self.window(), rule=rule)
        except Exception as err:
            QtWidgets.QMessageBox.warning(self.window(), "OCR rule mappings", str(err))
            return
        dialog.exec()
        for r in rules:
            if str(r.get("id") or "") == str(rule_id):
                r["mapping_xml"] = str(rule.get("mapping_xml") or "")
                break
        self.scene.apply_widget_update(widget_id, ocr_rules=normalize_ocr_rules(rules))
        self.rebuild()

    def _ocr_rules_list(self, widget_id: str) -> list[dict]:
        item = self.scene.widget_by_id(widget_id)
        if not item:
            return []
        return normalize_ocr_rules(item.get("ocr_rules"))

    def _set_ocr_rules(self, widget_id: str, rules: list[dict]):
        if self._building:
            return
        self.scene.apply_widget_update(widget_id, ocr_rules=normalize_ocr_rules(rules))
        self.rebuild()

    def _add_ocr_rule(self, widget_id: str):
        rules = self._ocr_rules_list(widget_id)
        rules.append(default_ocr_rule(len(rules)))
        self._set_ocr_rules(widget_id, rules)

    def _remove_ocr_rule(self, widget_id: str, rule_id: str):
        from .overlay_input import remove_overlay_input

        remove_overlay_input(ocr_rule_input_id(widget_id, rule_id))
        rules = [r for r in self._ocr_rules_list(widget_id) if str(r.get("id") or "") != str(rule_id)]
        if not rules:
            rules = [default_ocr_rule(0)]
        self._set_ocr_rules(widget_id, rules)

    def _update_ocr_rule(self, widget_id: str, rule_id: str, defer_rebuild: bool = False, **fields):
        if self._building:
            return
        rules = self._ocr_rules_list(widget_id)
        changed = False
        for rule in rules:
            if str(rule.get("id") or "") != str(rule_id):
                continue
            if "texts" in fields:
                rule["texts"] = split_ocr_texts(fields.get("texts"))
                rule["text"] = "; ".join(rule["texts"])
            if "name" in fields:
                cleaned = str(fields.get("name") or "").strip() or rule.get("name") or "Rule"
                rule["name"] = cleaned
                rule["display_name"] = cleaned
            if "match" in fields:
                rule["match"] = normalize_ocr_match(fields.get("match"))
                if rule["match"] == "any":
                    rule["capture"] = "region"
                    rule["texts"] = []
                    rule["text"] = ""
                    rule["base"] = None
                else:
                    rule["capture"] = ""
            if "capture" in fields:
                rule["capture"] = normalize_ocr_capture(fields.get("capture"))
                if rule["capture"] in ("region", "handle", "any", "text"):
                    rule["match"] = "any"
            if "base" in fields:
                rule["base"] = normalize_ocr_base(fields.get("base"))
            if "mapping_xml" in fields:
                rule["mapping_xml"] = str(fields.get("mapping_xml") or "")
            changed = True
            break
        if changed:
            rebuild = bool(fields.get("rebuild"))
            if defer_rebuild:
                self.scene.apply_widget_update(widget_id, ocr_rules=normalize_ocr_rules(rules))
            else:
                self._set_ocr_rules(widget_id, rules)
            if rebuild:
                self.rebuild()

    def _ocr_pack_merge_choice(self, title: str, *, default_replace: bool = True) -> bool | None:
        """Ask Replace / Add / Cancel. Returns True=replace, False=add, None=cancel."""
        box = QtWidgets.QMessageBox(self.window())
        box.setWindowTitle(title)
        box.setIcon(QtWidgets.QMessageBox.Question)
        box.setText("How should this pack be applied?")
        box.setInformativeText("Replace removes existing OCR rules on this widget, then loads the pack.\nAdd keeps existing rules and appends the pack.")
        replace_btn = box.addButton("Replace", QtWidgets.QMessageBox.AcceptRole)
        add_btn = box.addButton("Add", QtWidgets.QMessageBox.ActionRole)
        box.addButton("Cancel", QtWidgets.QMessageBox.RejectRole)
        box.setDefaultButton(replace_btn if default_replace else add_btn)
        box.exec()
        clicked = box.clickedButton()
        if clicked is replace_btn:
            return True
        if clicked is add_btn:
            return False
        return None

    def _ocr_load_pack(self, widget_id: str):
        from .ocr_packs import apply_pack_to_widget, list_builtin_packs

        packs = list_builtin_packs()
        if not packs:
            QtWidgets.QMessageBox.information(self.window(), "OCR packs", "No built-in packs found.")
            return
        names = [f"{p.get('name') or p.get('id')}" for p in packs]
        choice, ok = QtWidgets.QInputDialog.getItem(self.window(), "Load OCR pack", "Pack:", names, 0, False)
        if not ok or not choice:
            return
        pack = next((p for p, n in zip(packs, names) if n == choice), None)
        if not pack:
            return
        replace = self._ocr_pack_merge_choice("Load OCR pack", default_replace=True)
        if replace is None:
            return
        err = apply_pack_to_widget(self.scene, widget_id, pack, replace=replace)
        if err:
            QtWidgets.QMessageBox.warning(self.window(), "OCR packs", err)
        self.rebuild()

    def _ocr_import_pack(self, widget_id: str):
        from .ocr_packs import apply_pack_to_widget, load_pack_file

        path, _ = QtWidgets.QFileDialog.getOpenFileName(
            self.window(),
            "Import OCR rule pack",
            "",
            "OCR pack (*.json);;All files (*.*)",
        )
        if not path:
            return
        pack, err = load_pack_file(path)
        if err or not pack:
            QtWidgets.QMessageBox.warning(self.window(), "Import OCR pack", err or "Invalid pack.")
            return
        replace = self._ocr_pack_merge_choice("Import OCR pack", default_replace=False)
        if replace is None:
            return
        err = apply_pack_to_widget(self.scene, widget_id, pack, replace=replace)
        if err:
            QtWidgets.QMessageBox.warning(self.window(), "Import OCR pack", err)
        self.rebuild()

    def _ocr_export_pack(self, widget_id: str):
        from .ocr_packs import export_widget_pack, save_pack_file

        item = self.scene.widget_by_id(widget_id)
        if not item:
            return
        path, _ = QtWidgets.QFileDialog.getSaveFileName(
            self.window(),
            "Export OCR rule pack",
            "ocr_rules.json",
            "OCR pack (*.json);;All files (*.*)",
        )
        if not path:
            return
        pack = export_widget_pack(self.scene, item)
        err = save_pack_file(path, pack)
        if err:
            QtWidgets.QMessageBox.warning(self.window(), "Export OCR pack", err)
        else:
            QtWidgets.QMessageBox.information(self.window(), "Export OCR pack", f"Saved:\n{path}")

    def _input_display_source(self, form, item: dict):
        from .input_display import MOUSE_GRAPHIC_CHOICES, normalize_mouse_graphic

        style = item.get("style") or {}
        self._style_bool(form, item, "show_keyboard", "Show keyboard")
        self._style_bool(form, item, "show_mouse", "Show mouse")
        current = normalize_mouse_graphic(style.get("mouse_graphic"))
        graphic = _enum_radios(
            [(label, key) for key, label in MOUSE_GRAPHIC_CHOICES],
            current,
            lambda v, wid=item["id"]: self._style(wid, mouse_graphic=str(v or "silhouette")),
            tooltip="Silhouette is a top-down mouse. Button map labels every mouse button (M1–M5, wheel, tilt).",
        )
        form.addRow("Mouse graphic", graphic)

    def _input_display_look(self, form, item: dict):
        self._style_color(form, item, "fill", "Off fill")
        self._style_color(form, item, "fill_on", "On fill")

    def _build_input_display_keys(self, item: dict, form=None):
        from .input_display import PRESET_CHOICES, matching_preset

        if form is None:
            form = self._section("Keys")
        hint = QtWidgets.QLabel(
            "Presets match common streaming layouts. Select keys… opens the same virtual keyboard as Map to Keyboard/Mouse Ex. Only selected keys and mouse buttons are drawn.",
            self._host,
        )
        hint.setWordWrap(True)
        form.addRow(hint)
        preset = QDataComboBox()
        current = matching_preset(item)
        for key, label in PRESET_CHOICES:
            preset.addItem(label, key)
        index = preset.findData(current)
        preset.setCurrentIndex(index if index >= 0 else preset.findData("custom"))
        preset.currentIndexChanged.connect(lambda _i, box=preset, wid=item["id"]: self._apply_input_display_preset(wid, str(box.currentData() or "custom")))
        form.addRow("Preset", preset)
        count = QtWidgets.QLabel(f"{len(item.get('keys') or [])} selected", self._host)
        form.addRow("Selection", count)
        select = QIconPushButton("Select keys...")
        select.setIcon(gremlin.util.load_icon("mdi.keyboard-settings-outline", qta_color=Color().listenColor()))
        select.setToolTip("Choose keys and mouse buttons on the virtual keyboard.")
        select.setFixedHeight(24)
        select.clicked.connect(button_callback(self._open_input_display_picker, item["id"]))
        form.addRow(select)
        all_btn = QDataPushButton("Select all", clicked=button_callback(self._select_all_input_display_keys, item["id"]))
        none_btn = QDataPushButton("Deselect all", clicked=button_callback(self._clear_input_display_keys, item["id"]))
        row = getHContainer([all_btn, none_btn], widget_only=True)
        form.addRow(row)

    def _apply_input_display_preset(self, widget_id: str, preset: str):
        from .input_display import normalize_input_preset, preset_keys, preset_mouse_graphic

        if self._building:
            return
        preset = normalize_input_preset(preset)
        if preset == "custom":
            self._style(widget_id, input_preset="custom")
            return
        self.scene.apply_widget_update(
            widget_id,
            keys=preset_keys(preset),
            style={"input_preset": preset, "mouse_graphic": preset_mouse_graphic(preset)},
        )
        self.rebuild()

    def _select_all_input_display_keys(self, widget_id: str):
        from .input_display import all_picker_key_names, keys_from_names

        if self._building:
            return
        self.scene.apply_widget_update(widget_id, keys=keys_from_names(all_picker_key_names()), style={"input_preset": "all"})
        self.rebuild()

    def _clear_input_display_keys(self, widget_id: str):
        if self._building:
            return
        self.scene.apply_widget_update(widget_id, keys=[], style={"input_preset": "custom"})
        self.rebuild()

    def _open_input_display_picker(self, widget_id: str):
        from .input_display import OverlayInputDisplayPicker, overlay_keys_from_item

        item = self.scene.widget_by_id(widget_id)
        if not item:
            return
        gremlin.shared_state.push_suspend_ui_keyinput()
        dialog = OverlayInputDisplayPicker(sequence=list(overlay_keys_from_item(item)), parent=self.window())
        dialog_ref = weakref.ref(dialog)  # avoid dialog -> lambda -> dialog cycle
        dialog.accepted.connect(lambda: self._apply_input_display_picker_keys(widget_id, dialog_ref().keys) if dialog_ref() else None)
        dialog.closed.connect(self._input_display_picker_closed)
        dialog.setModal(True)
        self._input_display_dialog = dialog
        dialog.showNormal()

    def _apply_input_display_picker_keys(self, widget_id: str, keys):
        from .input_display import matching_preset
        from .model import normalize_overlay_keys, serialize_overlay_key

        serialized = []
        for key in keys or []:
            if isinstance(key, dict):
                serialized.append(key)
            else:
                serialized.append(serialize_overlay_key(key))
        serialized = normalize_overlay_keys(serialized)
        self.scene.apply_widget_update(
            widget_id,
            keys=serialized,
            style={"input_preset": matching_preset({"keys": serialized})},
        )
        self.rebuild()

    def _input_display_picker_closed(self):
        self._input_display_dialog = None
        try:
            gremlin.shared_state.pop_suspend_ui_keyinput()
        except Exception:
            pass

    def _series_for(self, item: dict) -> list[dict]:
        return normalize_graph_series(item.get("series"))

    def _build_graph_datasets(self, item: dict):
        form = self._input_configuration_section("Datasets")
        if item.get("type") == "axis_bars":
            hint = QtWidgets.QLabel(
                "Each dataset is one physical or virtual axis. Pick Centered (−100 to +100) or 0 to 100% per axis. Bar colors match the graph. Auto range uses negatives only when a centered axis is selected.",
                self._host,
            )
        else:
            hint = QtWidgets.QLabel("Each dataset is one physical or virtual axis. Colors match the plot and legend.", self._host)
        hint.setWordWrap(True)
        form.addRow(hint)
        series = self._series_for(item)
        for index, entry in enumerate(series):
            box = self._graph_series_box(item, entry, index, configuration=form)
            if box is not None:
                form.addRow(box)
        add = Buttons.getAddWidget(
            label="Add dataset",
            callback=button_callback(self._add_graph_series, item["id"]),
        )
        form.addRow(add)

    def _graph_series_box(self, item: dict, series: dict, index: int, *, binding_actions=None, configuration=None) -> QtWidgets.QGroupBox | None:
        from .graph_track import graph_series_label

        box = QtWidgets.QGroupBox(graph_series_label(series), self._host)
        form = QtWidgets.QFormLayout(box)
        form.setLabelAlignment(QtCore.Qt.AlignRight)
        series_id = str(series.get("id") or "")
        src = str(series.get("source") or "physical").casefold()
        if src not in ("physical", "vjoy", *VALUE_INPUT_SOURCES):
            src = "physical"
        source = _enum_radios(
            [("Physical", "physical"), ("Virtual", "vjoy"), ("Game telemetry", "telemetry"),
             ("OSC", "osc"), ("Custom module", "custom")],
            src,
            lambda v, wid=item["id"], sid=series_id: self._set_graph_series(wid, sid, rebuild=True, source=str(v or "physical")),
        )
        form.addRow("Source", source)

        listen = None
        if src in VALUE_INPUT_SOURCES:
            add_message_binding_fields(
                form, self._host, series, src,
                lambda **fields: self._set_graph_series(item["id"], series_id, **fields), axis=True,
            )
        else:
            device_box = QDataComboBox()
            device_box.addItem("(none)", 0 if src == "vjoy" else "")
            if src == "vjoy":
                for dev in overlay_virtual_devices("axis"):
                    device_box.addItem(overlay_device_label(dev), gremlin.joystick_handling.virtual_device_key(dev))
                current = overlay_virtual_key(series)
                selected = 0
                for i in range(device_box.count()):
                    if overlay_virtual_key(device_box.itemData(i) or 0) == current and bool(current):
                        selected = i
                        break
                if selected == 0 and bool(current):
                    missing = series.get("device_name") or f"Virtual device {current}"
                    device_box.addItem(f"{missing} (missing)", current)
                    selected = device_box.count() - 1
                device_box.setCurrentIndex(selected)
            else:
                for dev in overlay_physical_devices("axis"):
                    device_box.addItem(overlay_device_label(dev), str(dev.device_guid))
                current_guid = str(series.get("device_guid") or "")
                selected = 0
                for i in range(device_box.count()):
                    guid = str(device_box.itemData(i) or "")
                    if guid and current_guid and guid.casefold() == current_guid.casefold():
                        selected = i
                        break
                if selected == 0 and current_guid:
                    missing = series.get("device_name") or current_guid
                    device_box.addItem(f"{missing} (missing)", current_guid)
                    selected = device_box.count() - 1
                device_box.setCurrentIndex(selected)

            def _device_changed():
                if not self._is_alive():
                    return
                if src == "vjoy":
                    try:
                        vjoy_id = overlay_virtual_key(device_box.currentData() or 0)
                    except (TypeError, ValueError):
                        vjoy_id = 0
                    if not vjoy_id:
                        self._set_graph_series(item["id"], series_id, rebuild=True, device_guid="", device_name="", vjoy_id=0, input_id=0)
                        return
                    dev = overlay_virtual_device(vjoy_id)
                else:
                    guid = str(device_box.currentData() or "").strip()
                    if not guid:
                        self._set_graph_series(item["id"], series_id, rebuild=True, device_guid="", device_name="", vjoy_id=0, input_id=0)
                        return
                    dev = gremlin.joystick_handling.getDevice(guid, show_error=False)
                if not dev:
                    return
                self._set_graph_series(
                    item["id"],
                    series_id,
                    rebuild=True,
                    device_name=overlay_device_label(dev),
                    device_guid=str(dev.device_guid),
                    vjoy_id=int(getattr(dev, "vjoy_id", 0) or 0) if src == "vjoy" else 0,
                )

            device_box.currentIndexChanged.connect(_device_changed)
            form.addRow("Device", device_box)

            listen = Buttons.getListenWidget(
                label="Listen...",
                tooltip="Assign from the next matching axis",
                callback=button_callback(self._listen_graph_series, item, series_id, virtual_only=src == "vjoy"),
            )

            device = None
            if src == "vjoy":
                try:
                    vjoy_id = overlay_virtual_key(device_box.currentData() or 0)
                except (TypeError, ValueError):
                    vjoy_id = 0
                if bool(vjoy_id):
                    device = overlay_virtual_device(vjoy_id)
            else:
                guid = str(device_box.currentData() or "").strip()
                if guid:
                    device = gremlin.joystick_handling.getDevice(guid, show_error=False)

            id_box = QDataComboBox()
            id_box.addItem("(none)", 0)
            choices = self._input_choices(device, "axis") if device is not None else []
            try:
                current_id = int(series.get("input_id") or 0)
            except (TypeError, ValueError):
                current_id = 0
            if device is None:
                current_id = 0
            found = current_id <= 0
            if found:
                id_box.setCurrentIndex(0)
            for axis_id, label in choices:
                id_box.addItem(label, axis_id)
                if int(axis_id) == current_id and current_id > 0:
                    id_box.setCurrentIndex(id_box.count() - 1)
                    found = True
            if not found and current_id > 0:
                id_box.addItem(f"Axis {current_id}", current_id)
                id_box.setCurrentIndex(id_box.count() - 1)
            id_box.currentIndexChanged.connect(
                lambda _i, wid=item["id"], sid=series_id, combo=id_box: self._set_graph_series(
                    wid, sid, rebuild=True, input_id=int(combo.currentData() if combo.currentData() is not None else 0)
                )
            )
            form.addRow("Axis", loopback_output_selector(id_box, device, InputType.JoystickAxis))

        color = ColorButton(series.get("color") or GRAPH_SERIES_COLORS[index % len(GRAPH_SERIES_COLORS)])
        color.color_changed.connect(lambda v, wid=item["id"], sid=series_id: self._set_graph_series(wid, sid, color=v))
        form.addRow("Color", color)

        label = _multiline_text_field(
            str(series.get("label") or ""),
            self._host,
            lines=2,
            placeholder="Legend name (optional)",
        )
        label.editingFinished.connect(lambda wid=item["id"], sid=series_id, w=label: self._set_graph_series(wid, sid, rebuild=True, label=w.text()))
        form.addRow("Name", label)

        inv = QDataCheckbox(value=bool(series.get("invert")), parent=self._host)
        inv.toggled.connect(lambda v, wid=item["id"], sid=series_id: self._set_graph_series(wid, sid, invert=bool(v)))
        form.addRow("Invert", inv)

        if item.get("type") == "axis_bars":
            current_mode = normalize_series_range_mode(series.get("range_mode") or series.get("centered"))
            range_box = _enum_radios(
                [
                    ("Auto", "auto"),
                    ("Centered", "centered", "−100 to +100"),
                    ("0–100%", "unipolar"),
                ],
                current_mode,
                lambda v, wid=item["id"], sid=series_id: self._set_graph_series(wid, sid, rebuild=True, range_mode=str(v or "auto")),
                tooltip=(
                    "Centered stick axes plot from −100 to +100. Throttles and sliders are typically 0 to 100%. "
                    "Auto guesses from the axis name (S1/S2 and throttle-like names are 0–100)."
                ),
            )
            form.addRow("Range", range_box)

        remove = Buttons.getRemoveWidget(
            label="Remove",
            callback=button_callback(self._remove_graph_series, item["id"], series_id),
        )
        clear = Buttons.getClearWidget(
            callback=button_callback(
                self._set_graph_series,
                item["id"],
                series_id,
                rebuild=True,
                device_guid="",
                device_name="",
                vjoy_id=0,
                input_id=0,
                telemetry_address="",
                osc_address="",
                custom_name="",
                disabled_binding=None,
            )
        )
        actions = QtWidgets.QHBoxLayout()
        actions.setContentsMargins(0, 0, 0, 0)
        if listen is not None:
            actions.addWidget(listen)
        if binding_actions is None:
            actions.addWidget(clear)
            actions.addWidget(remove)
        else:
            self._place_binding_action(binding_actions, clear)
            self._place_input_remove(configuration, form, f"Dataset {index + 1}", remove)
        if actions.count():
            actions.addStretch(1)
            form.addRow("", actions)
        return box

    def _set_graph_series(self, widget_id: str, series_id: str, rebuild: bool = False, **fields):
        if self._building:
            return
        item = self.scene.widget_by_id(widget_id)
        if not item:
            return
        series = self._series_for(item)
        updated = False
        for entry in series:
            if str(entry.get("id") or "") != str(series_id):
                continue
            entry.update(fields)
            updated = True
            break
        if not updated:
            return
        self._update(widget_id, series=series)
        if rebuild:
            self.rebuild()

    def _add_graph_series(self, widget_id: str):
        if self._building:
            return
        item = self.scene.widget_by_id(widget_id)
        if not item:
            return
        self.scene.push_undo()
        series = self._series_for(item)
        series.append(default_graph_series(len(series)))
        self._update(widget_id, series=series)
        self.rebuild()

    def _remove_graph_series(self, widget_id: str, series_id: str):
        if self._building:
            return
        item = self.scene.widget_by_id(widget_id)
        if not item:
            return
        series = self._series_for(item)
        next_series = [entry for entry in series if str(entry.get("id") or "") != str(series_id)]
        if len(next_series) == len(series):
            return
        self.scene.push_undo()
        self._update(widget_id, series=next_series)
        self.rebuild()

    def _listen_graph_series(self, item: dict, series_id: str, virtual_only: bool = False):
        def _captured(event):
            if not self._is_alive():
                return
            if event.event_type != InputType.JoystickAxis:
                return
            device = gremlin.joystick_handling.getDevice(event.device_guid, show_error=False)
            if device is not None and getattr(device, "disabled", False):
                return
            virtual = bool(getattr(device, "is_virtual", False))
            if virtual_only and not virtual:
                return
            if not virtual_only and virtual:
                return
            payload = {
                "source": "vjoy" if virtual else "physical",
                "device_guid": str(event.device_guid),
                "device_name": overlay_device_label(device) if device else str(event.device_guid),
                "vjoy_id": int(getattr(device, "vjoy_id", 0) or 0) if virtual else 0,
                "input_id": int(event.identifier),
            }
            self._set_graph_series(item["id"], series_id, rebuild=True, **payload)

        previous = getattr(self, "_listen_dialog", None)
        if previous is not None:
            try:
                if Shiboken.isValid(previous):
                    previous.close()
            except Exception:
                pass
            self._listen_dialog = None
        listener = InputListenerWidget(
            [InputType.JoystickAxis],
            callback=_captured,
            virtual_only=bool(virtual_only),
            parent=self,
        )
        self._listen_dialog = listener
        listener.show()

    def _on_mouse_mode(self, widget_id: str, mode: str):
        self._style(widget_id, mouse_mode=normalize_mouse_mode(mode))
        self.rebuild()

    def _browser_source(self, form, item: dict):
        from .browser_host import installed_browsers

        style = item.get("style") or {}
        url = QtWidgets.QLineEdit(self._host)
        url.setPlaceholderText("https://")
        url.setText(str(style.get("url") or ""))
        url.setToolTip("Shown in this widget. It does not switch to a browser you already have open.")
        url.editingFinished.connect(lambda wid=item["id"], box=url: self._style(wid, url=box.text().strip()))
        form.addRow("URL", url)

        current = str(style.get("browser") or "default")
        combo = QDataComboBox(parent=self._host)
        choices = installed_browsers()
        if current not in {browser_id for browser_id, _label in choices}:
            choices.append((current, current))
        selected = 0
        for index, (browser_id, label) in enumerate(choices):
            combo.addItem(label, browser_id)
            if browser_id == current:
                selected = index
        combo.setCurrentIndex(selected)
        combo.setToolTip(
            "Windows default is the browser Windows opens for web links. The page stays in this widget. The choice is which browser the site sees."
        )
        combo.currentIndexChanged.connect(lambda _index, box=combo, wid=item["id"]: self._style(wid, browser=str(box.currentData() or "default")))
        form.addRow("Browser", combo)
        self._style_bool(
            form,
            item,
            "show_url_bar",
            "Show URL field",
            tooltip="When off, only the page is shown (edit the URL here in the inspector).",
        )
        self._style_bool(
            form,
            item,
            "show_scrollbars",
            "Show scrollbars",
            tooltip="When off, page scrollbars are hidden so the widget shows only the page content.",
        )

    def _efb_source(self, form, item: dict):
        from .efb_host import _DEFAULT_DISCORD, default_section_buttons, open_discord, open_download_page

        style = item.get("style") or {}
        path_row = QtWidgets.QWidget(self._host)
        path_layout = QtWidgets.QHBoxLayout(path_row)
        path_layout.setContentsMargins(0, 0, 0, 0)
        path_edit = QtWidgets.QLineEdit(str(style.get("efb_root") or ""), self._host)
        path_edit.setPlaceholderText(r"C:\Users\...\Desktop\SC EFB")
        path_edit.setToolTip("Local Delta Consulting EFB install folder (JPG plates).")
        path_edit.editingFinished.connect(lambda wid=item["id"], box=path_edit: self._style(wid, efb_root=box.text().strip()))
        browse = Buttons.getFolderWidget(tooltip="Choose install folder")
        browse.setFixedWidth(28)
        browse.clicked.connect(button_callback(self._browse_efb_root, item["id"], path_edit))
        path_layout.addWidget(path_edit, 1)
        path_layout.addWidget(browse)
        form.addRow("Install folder", path_row)

        download = QDataPushButton(
            "Download latest EFB",
            parent=self._host,
            tooltip="Opens the Delta Consulting download page.",
            clicked=button_callback(open_download_page),
        )
        form.addRow(download)

        discord = QtWidgets.QLineEdit(str(style.get("discord_url") or _DEFAULT_DISCORD), self._host)
        discord.setPlaceholderText(_DEFAULT_DISCORD)
        discord.setToolTip("Delta Consulting Discord invite.")
        discord.editingFinished.connect(lambda wid=item["id"], box=discord: self._style(wid, discord_url=box.text().strip() or _DEFAULT_DISCORD))
        form.addRow("Discord invite", discord)
        join = QDataPushButton("Join Discord", parent=self._host)
        join.setToolTip("Opens the Discord invite above.")
        join.clicked.connect(lambda: open_discord(discord.text().strip()))
        form.addRow(join)

        hint = QtWidgets.QLabel(
            "No OCR and no web lookup. The live widget browses JPG plates under this folder. "
            "Section buttons below are quick links (relative paths). SFD with an empty path follows the selected star system.",
            self._host,
        )
        hint.setWordWrap(True)
        form.addRow(hint)

        buttons = style.get("section_buttons") or default_section_buttons()
        if not isinstance(buttons, list):
            buttons = default_section_buttons()
        # Keep a working copy for edits in this rebuild.
        working = [dict(b) for b in buttons if isinstance(b, dict)]
        if not working:
            working = default_section_buttons()

        def _save_buttons():
            self._style(item["id"], section_buttons=[dict(b) for b in working])

        for index, row in enumerate(working):
            row_w = QtWidgets.QWidget(self._host)
            row_l = QtWidgets.QHBoxLayout(row_w)
            row_l.setContentsMargins(0, 0, 0, 0)
            label = QtWidgets.QLineEdit(str(row.get("label") or ""), self._host)
            label.setFixedWidth(56)
            label.setPlaceholderText("Label")
            path = QtWidgets.QLineEdit(str(row.get("path") or ""), self._host)
            path.setPlaceholderText("Relative folder (empty SFD = per system)")

            def _on_label(text, i=index, box_path=path):
                working[i]["label"] = text.strip()
                if not str(working[i].get("id") or "").strip():
                    working[i]["id"] = text.strip().casefold() or f"btn{i}"
                _save_buttons()

            def _on_path(text, i=index):
                working[i]["path"] = text.strip()
                _save_buttons()

            label.editingFinished.connect(lambda i=index, box=label: _on_label(box.text(), i))
            path.editingFinished.connect(lambda i=index, box=path: _on_path(box.text(), i))
            row_l.addWidget(label)
            row_l.addWidget(path, 1)
            form.addRow(f"Button {index + 1}", row_w)

        add = QDataPushButton(
            "Add section button",
            parent=self._host,
            tooltip="Add another right-rail shortcut.",
            clicked=button_callback(self._efb_add_section_button, item["id"], working),
        )
        form.addRow(add)

    def _browse_efb_root(self, widget_id: str, path_edit: QtWidgets.QLineEdit):
        start = path_edit.text().strip() or QtCore.QDir.homePath()
        chosen = QtWidgets.QFileDialog.getExistingDirectory(
            self._host,
            "SC EFB install folder",
            start,
        )
        if not chosen:
            return
        path_edit.setText(chosen)
        self._style(widget_id, efb_root=chosen)

    def _efb_add_section_button(self, widget_id: str, working: list):
        working.append({"id": f"custom{len(working) + 1}", "label": "NEW", "path": ""})
        self._style(widget_id, section_buttons=[dict(b) for b in working])
        self.rebuild()

    def _streamdeck_source(self, form, item: dict):
        try:
            from gremlin.ui.streamdeck_device import (
                StreamDeckBridge,
                friendly_streamdeck_name,
            )

            bridge = StreamDeckBridge()
        except Exception:
            form.addRow(QtWidgets.QLabel("Stream Deck bridge is unavailable.", self._host))
            return

        style = item.get("style") or {}
        wanted = str(style.get("streamdeck_device_id") or "")
        combo = QDataComboBox()
        combo.addItem("First connected", "")
        seen = set()
        for device_id, info in (bridge.devices or {}).items():
            info = info or {}
            label = friendly_streamdeck_name(info.get("name"), info.get("type"), device_id)
            combo.addItem(label, device_id)
            seen.add(device_id)
        if wanted and wanted not in seen:
            combo.addItem(f"Disconnected ({wanted[:8]})", wanted)
        idx = combo.findData(wanted)
        combo.setCurrentIndex(idx if idx >= 0 else 0)
        combo.currentIndexChanged.connect(lambda _i, w=combo, wid=item["id"]: self._on_streamdeck_device(wid, w.currentData() or ""))
        form.addRow("Device", combo)

        follow = bool(style.get("streamdeck_follow_page", True))
        page_combo = QDataComboBox()
        device_id = bridge.resolve_overlay_device_id(wanted)
        pages = bridge.list_pages(device_id) if device_id else [1]
        current_page = int(style.get("streamdeck_page") or 1)
        for page in pages:
            name = bridge.page_name(device_id, page) if device_id else f"Page {page}"
            if name and name != f"Page {page}" and not str(name).startswith(f"{page}."):
                label = f"{page}. {name}"
            else:
                label = name or f"Page {page}"
            page_combo.addItem(label, page)
        pidx = page_combo.findData(current_page)
        if pidx < 0:
            page_combo.addItem(f"Page {current_page}", current_page)
            pidx = page_combo.findData(current_page)
        page_combo.setCurrentIndex(pidx if pidx >= 0 else 0)
        page_combo.setEnabled(not follow)
        page_combo.currentIndexChanged.connect(lambda _i, w=page_combo, wid=item["id"]: self._style(wid, streamdeck_page=int(w.currentData() or 1)))

        follow_box = QtWidgets.QCheckBox(self._host)
        follow_box.setChecked(follow)
        follow_box.setToolTip("Show the GEX virtual page currently painted on the hardware.")
        follow_box.stateChanged.connect(lambda _s, wid=item["id"], box=follow_box, combo=page_combo: self._on_streamdeck_follow(wid, box, combo))
        form.addRow("Follow hardware page", follow_box)
        form.addRow("Page", page_combo)
        fit = QDataPushButton(
            "Fit to device",
            tooltip="Resize this widget to the key layout of the selected Stream Deck.",
            clicked=button_callback(self._fit_streamdeck_item, item["id"], force=True),
        )
        form.addRow(fit)
        hint = QtWidgets.QLabel(
            "Mirrors the selected deck’s keys (and Stream Deck + dials) using the current GEX page art.",
            self._host,
        )
        hint.setWordWrap(True)
        form.addRow(hint)

    def _streamdeck_look(self, form, item: dict):
        self._style_bool(
            form,
            item,
            "show_bezel",
            "Show bezel",
            tooltip="Draw the Stream Deck body around the keys.",
        )
        self._style_color(form, item, "fill", "Bezel")
        self._border_appearance(form, item)

    def _on_streamdeck_follow(self, widget_id: str, box: QtWidgets.QCheckBox, page_combo: QtWidgets.QComboBox):
        if self._building:
            return
        follow = box.isChecked()
        self._style(widget_id, streamdeck_follow_page=bool(follow))
        page_combo.setEnabled(not follow)

    def _on_streamdeck_device(self, widget_id: str, device_id: str):
        if self._building:
            return
        item = self.scene.widget_by_id(widget_id)
        if not item:
            return
        self.scene.push_undo()
        item["style"]["streamdeck_device_id"] = device_id or ""
        self._fit_streamdeck_geometry(item)
        self.scene._dirty = True
        self.scene._emit()
        self.rebuild()

    def _fit_streamdeck_item(self, widget_id: str, force: bool = False):
        if self._building:
            return
        item = self.scene.widget_by_id(widget_id)
        if not item:
            return
        self.scene.push_undo()
        self._fit_streamdeck_geometry(item, force=force)
        self.scene._dirty = True
        self.scene._emit()
        self.rebuild()

    def _fit_streamdeck_geometry(self, item: dict, force: bool = True):
        from .model import DEFAULT_SIZES
        from .widgets import streamdeck_preferred_size

        try:
            from gremlin.ui.streamdeck_device import StreamDeckBridge

            bridge = StreamDeckBridge()
            device_id = bridge.resolve_overlay_device_id(str((item.get("style") or {}).get("streamdeck_device_id") or ""))
            info = bridge.devices.get(device_id, {}) if device_id else {}
            width, height = streamdeck_preferred_size((info or {}).get("type"))
        except Exception:
            width, height = DEFAULT_SIZES.get("streamdeck", (320, 208))
        current = (int(item.get("w") or 0), int(item.get("h") or 0))
        default = tuple(int(v) for v in DEFAULT_SIZES.get("streamdeck", (320, 208)))
        if not force and current not in (default, (0, 0)):
            return
        canvas_w = max(32, int(self.scene.canvas.get("width") or 1280))
        canvas_h = max(32, int(self.scene.canvas.get("height") or 720))
        scale = min(1.0, canvas_w / max(1, width), canvas_h / max(1, height))
        width = max(48, int(round(width * scale)))
        height = max(48, int(round(height * scale)))
        cx = int(item.get("x") or 0) + int(item.get("w") or 0) / 2.0
        cy = int(item.get("y") or 0) + int(item.get("h") or 0) / 2.0
        item["w"] = width
        item["h"] = height
        item["x"] = max(0, min(canvas_w - width, int(round(cx - width / 2.0))))
        item["y"] = max(0, min(canvas_h - height, int(round(cy - height / 2.0))))

    def _style_image_file(self, form, item: dict, key: str, label: str):
        path_row = QtWidgets.QWidget(self._host)
        path_layout = QtWidgets.QHBoxLayout(path_row)
        path_layout.setContentsMargins(0, 0, 0, 0)
        path_edit = QtWidgets.QLineEdit(item["style"].get(key) or "", self._host)
        path_edit.setPlaceholderText("Optional")
        browse = Buttons.getFolderWidget(tooltip="Browse")
        browse.setFixedWidth(28)
        browse.setToolTip("Choose an image or SVG file.")
        browse.clicked.connect(button_callback(self._browse_style_image, item["id"], key))
        clear = Buttons.getClearWidget(
            label="Clear",
            callback=button_callback(lambda wid, k: self._style(wid, **{k: ""}), item["id"], key),
        )
        path_edit.editingFinished.connect(lambda wid=item["id"], w=path_edit, k=key: self._style(wid, **{k: w.text().strip()}))
        path_layout.addWidget(path_edit)
        path_layout.addWidget(browse)
        path_layout.addWidget(clear)
        form.addRow(label, path_row)

    def _browse_style_image(self, widget_id: str, key: str):
        if self._building:
            return
        item = self.scene.widget_by_id(widget_id)
        if not item:
            return
        from .images import IMAGE_FILE_FILTER

        start = (item.get("style") or {}).get(key) or ""
        fname, _ = QtWidgets.QFileDialog.getOpenFileName(
            self,
            "Button image",
            start,
            IMAGE_FILE_FILTER,
        )
        if not fname:
            return
        self._style(widget_id, **{key: fname})

    def _browse_image(self, widget_id: str):
        if self._building:
            return
        item = self.scene.widget_by_id(widget_id)
        if not item:
            return
        from .images import IMAGE_FILE_FILTER

        start = (item.get("style") or {}).get("image_path") or ""
        fname, _ = QtWidgets.QFileDialog.getOpenFileName(
            self,
            "Overlay/Web image",
            start,
            "SVG vector (*.svg)" if item["type"] == "svg" else IMAGE_FILE_FILTER,
        )
        if not fname:
            return
        self.scene.push_undo()
        item["style"]["image_path"] = fname
        self._fit_item_to_image(item, fname)
        self.scene._dirty = True
        self.scene._emit()

    def _browse_launch_path(self, widget_id: str):
        if self._building:
            return
        item = self.scene.widget_by_id(widget_id)
        if not item:
            return
        start = (item.get("style") or {}).get("launch_path") or ""
        fname, _ = QtWidgets.QFileDialog.getOpenFileName(
            self,
            "Application to launch",
            start,
            "Programs (*.exe);;All files (*.*)",
        )
        if not fname:
            return
        import os

        fields = {"launch_path": fname}
        if not str((item.get("style") or {}).get("window_exe") or "").strip():
            fields["window_exe"] = os.path.basename(fname)
        self._style(widget_id, **fields)

    def _launch_application_now(self, widget_id: str):
        if self._building:
            return
        item = self.scene.widget_by_id(widget_id)
        if not item:
            return
        from .app_view import launch_application

        style = item.get("style") or {}
        ok, err = launch_application(style.get("launch_path"), style.get("launch_args"))
        if not ok:
            QtWidgets.QMessageBox.warning(self, "Overlay/Web", err or "Could not launch the application.")
            return
        QtCore.QTimer.singleShot(800, self.rebuild)

    def _browse_paddle_image(self, widget_id: str):
        if self._building:
            return
        item = self.scene.widget_by_id(widget_id)
        if not item:
            return
        from .images import IMAGE_FILE_FILTER

        start = (item.get("style") or {}).get("paddle_image") or ""
        fname, _ = QtWidgets.QFileDialog.getOpenFileName(
            self,
            "Paddle silhouette",
            start,
            IMAGE_FILE_FILTER,
        )
        if not fname:
            return
        self._style(widget_id, paddle_image=fname, rebuild=True)
        self.rebuild()

    def _paste_image(self, widget_id: str):
        if self._building:
            return
        item = self.scene.widget_by_id(widget_id)
        if not item:
            return
        from .images import apply_image_to_item, qimage_from_clipboard, save_qimage

        image = qimage_from_clipboard()
        if image is None:
            QtWidgets.QToolTip.showText(
                QtGui.QCursor.pos(),
                "Clipboard has no image. Capture with Win+Shift+S, then Paste.",
                self,
            )
            return
        path = save_qimage(self.scene, image)
        if not path:
            return
        self.scene.push_undo()
        apply_image_to_item(self.scene, item, path, image)
        self.rebuild()

    def _fit_item_to_image(self, item: dict, path: str):
        from .images import fit_item_to_image_size, image_intrinsic_size

        size = image_intrinsic_size(path)
        if size is None:
            return
        fit_item_to_image_size(item, size[0], size[1], self.scene.canvas)

    def _set_shape_kind(self, widget_id: str, kind):
        if self._building:
            return
        if kind is None:
            return
        kind = normalize_shape_kind(kind)
        item = self.scene.widget_by_id(widget_id)
        if not item:
            return
        self.scene.push_undo()
        item["style"]["shape_kind"] = kind
        entry = custom_shape(kind)
        item["style"]["shape_closed"] = bool(entry.get("closed", True)) if entry else kind != "line"
        item["points"] = default_shape_points(kind)
        self.scene._dirty = True
        self.scene._emit()
        self.rebuild()

    def _style_color(self, form, item, key, title):
        values = [(w.get("style") or {}).get(key) for w in self.scene.selected_widgets()] or [item["style"].get(key)]
        same = all(v == values[0] for v in values)
        btn = ColorButton(values[0] or "#ffffff")
        if not same:
            btn.setToolTip("Multiple values — pick a color to apply to all")
        btn.color_changed.connect(lambda v, wid=item["id"], k=key: self._style(wid, **{k: v}))
        form.addRow(title, btn)

    def _style_float(self, form, item, key, title, lo, hi, step=0.5):
        spin = QtWidgets.QDoubleSpinBox(self._host)
        spin.setRange(lo, hi)
        spin.setSingleStep(step)
        spin.setValue(float(item["style"][key]) if item["style"].get(key) is not None else float(lo))
        spin.valueChanged.connect(lambda v, wid=item["id"], k=key: self._style(wid, **{k: float(v)}))
        form.addRow(title, spin)

    def _set_show_current_mode(self, widget_id: str, enabled: bool):
        if self._building:
            return
        fields = {"show_current_mode": bool(enabled)}
        if enabled:
            fields["show_label"] = True
        self._style(widget_id, rebuild=True, **fields)

    def _style_bool(self, form, item, key, title, tooltip=None, *, default=False):
        fallback = bool(default_style(item.get("type") or "button").get(key, default))
        values = [bool((w.get("style") or {}).get(key, fallback)) for w in self.scene.selected_widgets()]
        if not values:
            values = [bool(item["style"].get(key, fallback))]
        box = QtWidgets.QCheckBox(self._host)
        self._set_bool_widget(box, values)
        if tooltip:
            box.setToolTip(tooltip)
        box.stateChanged.connect(lambda _s, wid=item["id"], k=key, b=box: self._on_bool(b, wid, style_key=k))
        form.addRow(title, box)

    def _style_label_fonts(self, form, item, widget_type: str | None = None):
        """Font controls for the Label section; counters get separate caption fonts."""
        widget_type = canonical_widget_type(widget_type or item.get("type"))
        if widget_type == "sys_stats":
            self._style_font(form, item, title="Counter font")
            self._style_color(form, item, "font_color", "Counter color")
            self._style_font(form, item, prefix="caption_", title="Caption font")
            self._style_color(form, item, "caption_font_color", "Caption color")
            return
        if widget_type == "stopwatch":
            # Prefer the dedicated Label / Timer sections; keep this as fallback only.
            self._style_font(form, item, prefix="caption_", title="Label font")
            self._style_color(form, item, "caption_font_color", "Label color")
            self._style_font(form, item, title="Timer font")
            self._style_color(form, item, "font_color", "Timer color")
            return
        self._style_font(form, item)
        self._style_color(form, item, "font_color", "Font color")

    def _style_font(self, form, item, prefix="", title: str | None = None):
        family_key = f"{prefix}font_family"
        size_key = f"{prefix}font_size"
        bold_key = f"{prefix}font_bold"
        italic_key = f"{prefix}font_italic"
        underline_key = f"{prefix}font_underline"
        strike_key = f"{prefix}font_strike"
        combo = QtWidgets.QFontComboBox()
        family = item["style"].get(family_key) or item["style"].get("font_family") or "Segoe UI"
        combo.setCurrentFont(QtGui.QFont(family))
        idx = combo.findText(family)
        if idx >= 0:
            combo.setCurrentIndex(idx)
        combo.currentTextChanged.connect(lambda v, wid=item["id"], k=family_key: self._style(wid, **{k: v}))
        size = QtWidgets.QSpinBox(self._host)
        size.setRange(6, 192)
        size.setValue(effective_font_size(item, size_key))
        size.setToolTip("Drawn font size. Updates while the widget is resized when Scale font with size is on.")
        size.valueChanged.connect(lambda v, wid=item["id"], k=size_key: self._style(wid, **{k: int(v)}))
        self._bind_live(size, lambda it=item, k=size_key: effective_font_size(it, k))
        style_row = QtWidgets.QWidget(self._host)
        style_layout = QtWidgets.QHBoxLayout(style_row)
        style_layout.setContentsMargins(0, 0, 0, 0)
        style_layout.setSpacing(4)
        style_layout.addWidget(size)
        for key, letter, tooltip, default in (
            (bold_key, "B", "Bold", True),
            (italic_key, "I", "Italic", False),
            (underline_key, "U", "Underline", False),
            (strike_key, "S", "Strikethrough", False),
        ):
            btn = QtWidgets.QToolButton(self._host)
            btn.setText(letter)
            btn.setCheckable(True)
            btn.setToolTip(tooltip)
            btn.setFixedWidth(26)
            if letter == "B":
                font = btn.font()
                font.setBold(True)
                btn.setFont(font)
            elif letter == "I":
                font = btn.font()
                font.setItalic(True)
                btn.setFont(font)
            elif letter == "U":
                btn.setStyleSheet("text-decoration: underline;")
            elif letter == "S":
                btn.setStyleSheet("text-decoration: line-through;")
            fallback = bool(item["style"].get(key, item["style"].get(key.replace(prefix, "", 1) if prefix else key, default)))
            if prefix and key not in item["style"] and key.replace(prefix, "") in ("font_bold",):
                fallback = bool(item["style"].get("font_bold", True))
            btn.setChecked(bool(item["style"].get(key, fallback if key == bold_key else item["style"].get(key, default))))
            if key == bold_key:
                btn.setChecked(bool(item["style"].get(bold_key, item["style"].get("font_bold", True))))
            else:
                btn.setChecked(bool(item["style"].get(key, False)))
            btn.toggled.connect(lambda v, wid=item["id"], k=key: self._style(wid, **{k: v}))
            style_layout.addWidget(btn)
        style_layout.addStretch()
        if title is None:
            if prefix == "axis_label_":
                title = "Axis font"
            elif prefix == "caption_":
                title = "Caption font"
            else:
                title = "Font"
        label = title
        form.addRow(label, combo)
        form.addRow(f"{label} size", style_row)

        self._style_drop_shadow(
            form,
            item,
            enabled_key=f"{prefix}font_shadow",
            color_key=f"{prefix}font_shadow_color",
            angle_key=f"{prefix}font_shadow_angle",
            distance_key=f"{prefix}font_shadow_distance",
            spread_key=f"{prefix}font_shadow_spread",
            size_key=f"{prefix}font_shadow_size",
            dx_key=f"{prefix}font_shadow_dx",
            dy_key=f"{prefix}font_shadow_dy",
            row_label=f"{label} shadow",
            resolve=lambda style, pfx=prefix: resolve_font_shadow(style, pfx),
            tip="Draw a drop shadow behind the text.",
        )

        stroke_w = float(item["style"].get(f"{prefix}font_stroke_width") or 0)
        stroke_row = QtWidgets.QWidget(self._host)
        stroke_layout = QtWidgets.QHBoxLayout(stroke_row)
        stroke_layout.setContentsMargins(0, 0, 0, 0)
        stroke_layout.setSpacing(6)
        stroke_box = QtWidgets.QCheckBox(self._host)
        stroke_box.setChecked(stroke_w > 0)
        stroke_box.setToolTip("Outline the letters. Width is in pixels.")
        stroke_color = ColorButton(item["style"].get(f"{prefix}font_stroke_color") or "#000000")
        stroke_color.color_changed.connect(lambda v, wid=item["id"], k=f"{prefix}font_stroke_color": self._style(wid, **{k: v}))
        stroke_slider = QtWidgets.QSlider(QtCore.Qt.Horizontal, self._host)
        stroke_slider.setRange(1, 12)
        stroke_slider.setValue(max(1, int(round(stroke_w)) or 2))
        stroke_spin = QtWidgets.QSpinBox(self._host)
        stroke_spin.setRange(1, 12)
        stroke_spin.setSuffix(" px")
        stroke_spin.setValue(max(1, int(round(stroke_w)) or 2))

        def _set_stroke(width, wid=item["id"], enabled=True):
            self._style(wid, **{f"{prefix}font_stroke_width": float(width) if enabled else 0.0})

        def _stroke_toggled(on, slider=stroke_slider, spin=stroke_spin, color=stroke_color):
            on = bool(on)
            color.setVisible(on)
            slider.setVisible(on)
            spin.setVisible(on)
            _set_stroke(spin.value(), enabled=on)

        stroke_box.toggled.connect(_stroke_toggled)
        stroke_slider.valueChanged.connect(
            lambda v, box=stroke_spin: (box.blockSignals(True), box.setValue(v), box.blockSignals(False), _set_stroke(v, enabled=True))
        )
        stroke_spin.valueChanged.connect(
            lambda v, bar=stroke_slider: (bar.blockSignals(True), bar.setValue(v), bar.blockSignals(False), _set_stroke(v, enabled=True))
        )
        stroke_color.setVisible(stroke_w > 0)
        stroke_slider.setVisible(stroke_w > 0)
        stroke_spin.setVisible(stroke_w > 0)
        stroke_layout.addWidget(stroke_box)
        stroke_layout.addWidget(stroke_color)
        stroke_layout.addWidget(stroke_slider, 1)
        stroke_layout.addWidget(stroke_spin)
        form.addRow(f"{label} stroke", stroke_row)

    def _style_widget_shadow(self, form, item: dict):
        """Appearance drop shadow for the widget body (same controls as font shadow)."""
        self._look_heading(form, "Shadow")
        self._style_drop_shadow(
            form,
            item,
            enabled_key="shadow",
            color_key="shadow_color",
            angle_key="shadow_angle",
            distance_key="shadow_distance",
            spread_key="shadow_spread",
            size_key="shadow_size",
            dx_key="shadow_dx",
            dy_key="shadow_dy",
            row_label="Shadow",
            resolve=lambda style: resolve_widget_shadow(style),
            tip="Draw a drop shadow behind the widget body.",
            distance_default=6,
            size_default=8,
            distance_max=80,
            size_max=80,
        )

    def _style_drop_shadow(
        self,
        form,
        item: dict,
        *,
        enabled_key: str,
        color_key: str,
        angle_key: str,
        distance_key: str,
        spread_key: str,
        size_key: str,
        dx_key: str,
        dy_key: str,
        row_label: str,
        resolve,
        tip: str,
        distance_default: float = 3,
        size_default: float = 0,
        distance_max: int = 40,
        size_max: int = 40,
    ):
        style = item.get("style") or {}
        shadow = resolve(style)
        shadow_on = bool(shadow.get("on"))
        shadow_head = QtWidgets.QWidget(self._host)
        shadow_head_layout = QtWidgets.QHBoxLayout(shadow_head)
        shadow_head_layout.setContentsMargins(0, 0, 0, 0)
        shadow_head_layout.setSpacing(6)
        shadow_box = QtWidgets.QCheckBox(self._host)
        shadow_box.setChecked(shadow_on)
        shadow_box.setToolTip(tip)
        shadow_color = ColorButton(style.get(color_key) or "#80000000")
        shadow_color.color_changed.connect(lambda v, wid=item["id"], k=color_key: self._style(wid, **{k: v}))
        shadow_head_layout.addWidget(shadow_box)
        shadow_head_layout.addWidget(shadow_color)
        shadow_head_layout.addStretch()
        form.addRow(row_label, shadow_head)

        angle_row = QtWidgets.QWidget(self._host)
        angle_layout = QtWidgets.QHBoxLayout(angle_row)
        angle_layout.setContentsMargins(0, 0, 0, 0)
        angle_layout.setSpacing(6)
        dial = QtWidgets.QDial()
        dial.setRange(0, 359)
        dial.setWrapping(True)
        dial.setNotchesVisible(True)
        dial.setFixedSize(48, 48)
        dial.setToolTip("Shadow direction. 0° = right, 90° = up.")
        dial.setValue(int(round(float(shadow.get("angle") or 135.0))) % 360)
        angle_spin = QtWidgets.QSpinBox(self._host)
        angle_spin.setRange(0, 359)
        angle_spin.setSuffix("°")
        angle_spin.setValue(int(round(float(shadow.get("angle") or 135.0))) % 360)
        angle_spin.setMaximumWidth(72)
        angle_layout.addWidget(dial)
        angle_layout.addWidget(angle_spin)
        angle_layout.addStretch()
        form.addRow("Angle", angle_row)

        def _apply_shadow_geometry(
            angle=None,
            distance=None,
            spread=None,
            size=None,
            wid=item["id"],
        ):
            cur_style = dict((self.scene.widget_by_id(wid) or item).get("style") or {})
            cur = resolve(cur_style)
            ang = float(cur["angle"] if angle is None else angle) % 360.0
            dist = max(0.0, float(cur["distance"] if distance is None else distance))
            spr = max(0.0, min(100.0, float(cur["spread"] if spread is None else spread)))
            sz = max(0.0, float(cur["size"] if size is None else size))
            dx, dy = _shadow_offset_xy(ang, dist)
            self._style(
                wid,
                **{
                    angle_key: ang,
                    distance_key: dist,
                    spread_key: spr,
                    size_key: sz,
                    dx_key: int(round(dx)),
                    dy_key: int(round(dy)),
                },
            )

        def _sync_angle(v, dial_w=dial, spin_w=angle_spin):
            value = int(v) % 360
            for w in (dial_w, spin_w):
                w.blockSignals(True)
                w.setValue(value)
                w.blockSignals(False)
            _apply_shadow_geometry(angle=value)

        dial.valueChanged.connect(_sync_angle)
        angle_spin.valueChanged.connect(_sync_angle)

        def _shadow_slider(title, value, lo, hi, suffix, tooltip, apply_key):
            row = QtWidgets.QWidget(self._host)
            layout = QtWidgets.QHBoxLayout(row)
            layout.setContentsMargins(0, 0, 0, 0)
            layout.setSpacing(6)
            slider = QtWidgets.QSlider(QtCore.Qt.Horizontal, self._host)
            slider.setRange(lo, hi)
            slider.setValue(int(value))
            spin = QtWidgets.QSpinBox(self._host)
            spin.setRange(lo, hi)
            spin.setValue(int(value))
            spin.setMaximumWidth(88)
            if suffix:
                spin.setSuffix(suffix)
            row.setToolTip(tooltip)
            slider.setToolTip(tooltip)
            spin.setToolTip(tooltip)

            def _from_slider(v, box=spin, key=apply_key):
                box.blockSignals(True)
                box.setValue(v)
                box.blockSignals(False)
                _apply_shadow_geometry(**{key: float(v)})

            def _from_spin(v, bar=slider, key=apply_key):
                bar.blockSignals(True)
                bar.setValue(v)
                bar.blockSignals(False)
                _apply_shadow_geometry(**{key: float(v)})

            slider.valueChanged.connect(_from_slider)
            spin.valueChanged.connect(_from_spin)
            layout.addWidget(slider, 1)
            layout.addWidget(spin)
            form.addRow(title, row)
            return row, slider, spin

        dist_row, dist_slider, dist_spin = _shadow_slider(
            "Distance",
            int(round(float(shadow.get("distance") if shadow.get("distance") is not None else distance_default))),
            0,
            int(distance_max),
            " px",
            "How far the shadow is offset.",
            "distance",
        )
        spread_row, spread_slider, spread_spin = _shadow_slider(
            "Spread",
            int(round(float(shadow.get("spread") or 0))),
            0,
            100,
            " %",
            "How far the shadow grows outward before the blur (0–100% of Size).",
            "spread",
        )
        size_row, size_slider, size_spin = _shadow_slider(
            "Size",
            int(round(float(shadow.get("size") if shadow.get("size") is not None else size_default))),
            0,
            int(size_max),
            " px",
            "Soft blur radius of the shadow.",
            "size",
        )

        def _set_shadow_enabled(on):
            on = bool(on)
            shadow_color.setVisible(on)
            _set_form_rows_visible(form, [angle_row, dist_row, spread_row, size_row], on)

        shadow_box.toggled.connect(
            lambda on, wid=item["id"], key=enabled_key: (
                self._style(wid, **{key: bool(on)}),
                _set_shadow_enabled(on),
            )
        )
        _set_shadow_enabled(shadow_on)

    def _build_toggle_binding(self):
        binding = normalize_toggle_binding(self.scene.canvas.get("toggle_binding"))
        # Canvas show/hide is a button (or state) assignment — not a free-form
        # axis/hat binding editor. Force button so Input type / Invert stay hidden.
        binding["input_type"] = "button"
        self.scene.canvas["toggle_binding"] = binding
        item = {"id": CANVAS_TOGGLE_ID, "type": "button", "binding": binding}
        self._build_channel(
            item,
            "binding",
            "Toggle overlay",
            force_type="button",
            show_invert=False,
            extra_hint=(
                "While the profile is running, this page’s overlay is shown while the state is pressed and hidden while it is released."
                if (binding.get("source") or "").casefold() == "state"
                else (
                    "While the profile is running, this page’s overlay is shown while this mode is active and hidden when another mode is selected."
                    if (binding.get("source") or "").casefold() == "mode"
                    else (
                        "While the profile is running, press the key combination to show or hide this page’s overlay window."
                        if (binding.get("source") or "").casefold() == "keyboard"
                        else "While the profile is running, press this button to show or hide this page’s overlay window."
                    )
                )
            ),
        )

    def _build_runtime_bindings(self):
        """Hotkeys for anchors and opening the runtime control panel."""
        bindings = normalize_runtime_bindings(self.scene.canvas.get("runtime_bindings"))
        self.scene.canvas["runtime_bindings"] = bindings
        form = self._section("Runtime control")
        hint = QtWidgets.QLabel(
            "While the profile is running, these inputs move the current control target "
            "(page / group / widget) to an anchor, nudge it, toggle visibility, save, "
            "cycle anchors, or open the control panel. "
            "Use rising-edge button or key bindings (nudge binds repeat while held). "
            "The Overlay/Web control panel Keybinds… button edits the same list.",
            self._host,
        )
        hint.setWordWrap(True)
        form.addRow(hint)
        open_panel = QDataPushButton(
            "Open control panel…",
            tooltip="Open the runtime overlay control panel now.",
            clicked=self._open_runtime_control_panel,
        )
        form.addRow(open_panel)
        for action in RUNTIME_BINDING_ACTIONS:
            binding = normalize_toggle_binding(bindings.get(action))
            binding["input_type"] = "button"
            bindings[action] = binding
            item = {"id": f"{CANVAS_RUNTIME_PREFIX}{action}", "type": "button", "binding": binding}
            self._build_channel(
                item,
                "binding",
                RUNTIME_BINDING_LABELS.get(action, action),
                force_type="button",
                show_invert=False,
                form=form,
            )

    def _open_runtime_control_panel(self):
        try:
            from gremlin.ui.obs_overlay import OverlayManager

            OverlayManager().open_control_panel(parent=self.window())
        except Exception:
            from .control_panel import open_overlay_control_panel

            open_overlay_control_panel(self.scene, parent=self.window())

    def _build_binding(self, item: dict):
        widget_type = item.get("type")
        form = self._section("Arming" if widget_type == "ocr" else "Bindings")
        if widget_type == "segment_display":
            self._build_channel(item, "binding", "Data", force_type="axis", form=form)
            self._build_channel(item, "binding_y", "Power", force_type="button", form=form)
            return
        if push_button_indicator(item):
            self._build_channel(item, "binding", "Push button", force_type="button", form=form)
            self._build_channel(
                item, "binding_y", "Status light", force_type="button", form=form,
                extra_hint="Bind an enabled state or input to control the light. When unbound, the light follows the push button.",
            )
            return
        if widget_needs_xyz(widget_type):
            if widget_type == "axis_polar":
                self._build_channel(item, "binding", "Azimuth", force_type="axis", form=form)
                self._build_channel(item, "binding_y", "Elevation", force_type="axis", form=form)
                self._build_channel(item, "binding_z", "Range", force_type="axis", form=form)
            elif widget_type == "axis_radar":
                self._build_channel(item, "binding", "Angle off", force_type="axis", form=form)
                self._build_channel(item, "binding_y", "FoR", force_type="axis", form=form)
                self._build_channel(item, "binding_z", "Range", force_type="axis", form=form)
            else:
                self._build_channel(item, "binding", "Axis X", force_type="axis", form=form)
                self._build_channel(item, "binding_y", "Axis Y", force_type="axis", form=form)
                self._build_channel(item, "binding_z", "Axis Z", force_type="axis", form=form)
            return
        if widget_needs_xy(widget_type):
            self._build_channel(item, "binding", "Axis X", force_type="axis", form=form)
            self._build_channel(item, "binding_y", "Axis Y", force_type="axis", form=form)
            return
        if widget_type == "stopwatch":
            self._build_channel(
                item,
                "binding",
                "Start / stop",
                force_type="button",
                extra_hint="Press toggles the clock. A GEX state or mode follows the value (running while on).",
                form=form,
            )
            self._build_channel(
                item,
                "binding_y",
                "Reset",
                force_type="button",
                extra_hint="Optional. A press sets the counter back to zero.",
                form=form,
            )
            return
        if widget_type == "ocr":
            style = item.get("style") or {}
            arm_mode = normalize_ocr_arm_mode(style.get("ocr_arm_mode"))
            pulse_fields: list[QtWidgets.QWidget] = []

            arm = QDataComboBox(parent=self._host)
            for label, value in (
                ("Continuous (Toggle)", "toggle"),
                ("Continuous (Hold)", "hold"),
                ("Single (pulse)", "pulse"),
                ("Multiple (pulses)", "multi_pulse"),
            ):
                arm.addItem(label, value)
            idx = arm.findData(arm_mode)
            if idx >= 0:
                arm.setCurrentIndex(idx)
            arm.setToolTip(
                "Continuous (Toggle) latches armed on each press. "
                "Continuous (Hold) scans only while the input is held. "
                "Single (pulse) runs one detection on press. "
                "Multiple (pulses) runs N detections spaced apart, then disarms."
            )

            def _on_arm_mode(_i=None, box=arm, wid=item["id"]):
                mode = normalize_ocr_arm_mode(box.currentData())
                self._style(wid, ocr_arm_mode=mode)
                _set_form_rows_visible(form, pulse_fields, mode == "multi_pulse")

            arm.currentIndexChanged.connect(_on_arm_mode)
            form.addRow("Arm mode", arm)

            pulses = self._own(QDoubleClickSpinBox())
            pulses.setRange(1, 100)
            pulses.setValue(normalize_ocr_arm_pulses(style.get("ocr_arm_pulses")))
            pulses.setToolTip("How many detections to run when Multiple (pulses) is selected.")
            pulses.valueChanged.connect(lambda v, wid=item["id"]: self._style(wid, ocr_arm_pulses=normalize_ocr_arm_pulses(v)))
            form.addRow("# of pulses", pulses)
            pulse_fields.append(pulses)

            spacing = self._own(QDoubleClickSpinBox())
            spacing.setRange(50, 10000)
            spacing.setSingleStep(50)
            spacing.setSuffix(" ms")
            spacing.setValue(normalize_ocr_arm_pulse_spacing_ms(style.get("ocr_arm_pulse_spacing_ms")))
            spacing.setToolTip("Delay between Multiple (pulses) detections (e.g. 5 × 500 ms).")
            spacing.valueChanged.connect(lambda v, wid=item["id"]: self._style(wid, ocr_arm_pulse_spacing_ms=normalize_ocr_arm_pulse_spacing_ms(v)))
            form.addRow("Spacing", spacing)
            pulse_fields.append(spacing)
            _set_form_rows_visible(form, pulse_fields, arm_mode == "multi_pulse")

            self._build_channel(
                item,
                "binding",
                "Arm detection",
                force_type="button",
                extra_hint="Physical, virtual, state, mode, or keyboard. Continuous modes scan while armed; pulse modes fire on press.",
                form=form,
            )
            return
        if widget_is_switch(widget_type):
            hints = {
                "switch_4way": "Each direction is a separate button. Center is optional (some hats press it at rest).",
                "switch_2way": "Position 1, Center, and Position 2. Center is optional. Interactive overlay latches the last press.",
                "switch_3way": "Spring-loaded center: an Interactive overlay returns to center when you lift.",
                "rocker_2way": "The rocker keeps the last position selected on the overlay or by a bound input.",
                "rocker_3way": "The rocker keeps the last position selected on the overlay or by a bound input.",
                "rotary_knob": "Drag the outer ring to turn. Press the center to use the push binding.",
                "dual_shaft_knob": "Drag the outer or inner ring to turn that shaft. Press the center to push.",
                "fcu_speed_knob": "Drag the rim to turn. Hold PUSH or PULL on the cap for the corresponding input.",
                "fcu_altitude_knob": "Drag the inner rim to turn. Hold PUSH or PULL on the cap. Tap the outer ring to select 100 or 1,000 ft.",
                "fcu_heading_knob": "Drag the rim to turn. Hold PUSH or PULL on the cap for the corresponding input.",
                "boeing_heading_knob": "Drag the inner knob to adjust heading. Tap a bank limit on the outer ring.",
                "boeing_vs_wheel": "Drag the thumbwheel up or down to send increase or decrease detents.",
                "thumbwheel": "Drag along the wheel to turn it. Enable Press mode in Appearance to use Center press.",
                "efis_baro_knob": "Drag the inner rim to turn. Hold PUSH or PULL on the cap. Tap the outer ring to select inHg or hPa.",
                "efis_range_knob": "Tap a range on the dial or drag to a different detent. Each range has a separate binding.",
                "selector_knob": "Each detent can be bound separately. The knob keeps the last selected position.",
                "toggle": (
                    "Bind Off and On as separate buttons or keys. "
                    "A press of On latches On until Off is pressed (and the reverse). "
                    "Interactive: press the left/right (or top/bottom) half to latch that side."
                ),
            }
            rows = list(SWITCH_POSITION_TITLES.get(widget_type) or ())
            hint = hints.get(widget_type)
            if widget_type == "rocker_2way" and item["style"].get("aircraft_landing_gear"):
                rows = [("off", "Gear Up"), ("on", "Gear Down")]
                hint = "Bind separate Gear Up and Gear Down commands. The lever shows the selected position."
            if widget_type in SELECTOR_KNOB_TYPES:
                labels = selector_labels(item["style"], widget_type)
                if widget_type == "efis_range_knob":
                    labels = tuple(f"{label} NM" for label in labels)
                rows = list(zip(switch_positions(item), labels))
            for index, (position, title) in enumerate(rows):
                self._build_channel(
                    item,
                    switch_channel(position),
                    title,
                    force_type="button",
                    extra_hint=hint if index == 0 else None,
                    form=form,
                )
            if widget_type in OUTER_ROTARY_SELECTORS:
                last_detent = len(OUTER_ROTARY_SELECTORS[widget_type]) - 1
                self._build_channel(
                    item, "binding_y", "Outer selector feedback", force_type="axis", form=form,
                    extra_hint=f"Use a telemetry or OSC value from 0 to {last_detent}, in counterclockwise-to-clockwise order.",
                    show_invert=False,
                )
            return
        force = None
        if widget_type == "backlit_label":
            self._build_channel(item, "binding", "Backlight", force_type="button", form=form)
            return
        if widget_type in BUTTON_WIDGET_TYPES:
            force = "button"
        elif widget_type == "hat":
            force = "hat"
        elif widget_type in (*TAPE_WIDGET_TYPES, "history") or (widget_type and str(widget_type).startswith("axis")):
            force = "axis"
        self._build_channel(item, "binding", "Button feedback" if widget_type in BUTTON_WIDGET_TYPES else "Input", force_type=force, form=form)

    def _channel_binding(self, item: dict, channel: str) -> dict:
        if channel.startswith("led_inputs."):
            _, slot, index = channel.split(".")
            return item["led_inputs"][slot][int(index)]
        if channel.startswith("bindings."):
            position = channel.split(".", 1)[1]
            bindings = item.get("bindings")
            if not isinstance(bindings, dict):
                bindings = {}
                item["bindings"] = bindings
            binding = bindings.get(position)
            if not isinstance(binding, dict):
                binding = default_toggle_binding()
                bindings[position] = binding
            return binding
        binding = item.get(channel)
        if not isinstance(binding, dict):
            binding = {}
            item[channel] = binding
        return binding

    def _build_channel(
        self,
        item: dict,
        channel: str,
        title: str,
        force_type: str | None = None,
        allow_none: bool = True,
        extra_hint: str | None = None,
        show_clear: bool = True,
        show_invert: bool = True,
        form=None,
        source_options=None,
        native=False,
        binding_override=None,
    ):
        if form is None:
            form = self._section(title)
        elif title:
            self._look_heading(form, title)
        binding = dict(self._channel_binding(item, channel) if binding_override is None else binding_override)
        sources = ["physical", "vjoy"]
        input_kind = force_type or binding.get("input_type") or "axis"
        is_tape = item.get("type") in TAPE_WIDGET_TYPES and channel == "binding"
        is_segment_data = item.get("type") == "segment_display" and channel == "binding"
        is_selector_feedback = item.get("type") in OUTER_ROTARY_SELECTORS and channel == "binding_y"
        item_id = str(item.get("id") or "")
        page_control = item_id == CANVAS_TOGGLE_ID or item_id.startswith(CANVAS_RUNTIME_PREFIX)
        if not is_tape and (force_type != "axis" or not (widget_needs_xy(item.get("type")) or widget_needs_xyz(item.get("type")))):
            sources.append("state")
        is_led = channel.startswith("led_inputs.")
        state_binding = channel in WIDGET_STATE_BINDINGS
        if not is_led and not is_tape and (
            state_binding or force_type == "button" or item.get("type") in ("button", "stopwatch") or widget_is_switch(item.get("type"))
        ):
            sources.append("mode")
            sources.append("keyboard")
        if state_binding or (input_kind in ("axis", "button", "keyboard") and force_type != "hat"):
            sources.extend(MESSAGE_INPUT_SOURCES if page_control else VALUE_INPUT_SOURCES)
        if state_binding or input_kind in ("button", "keyboard"):
            sources.append("condition")
        if is_segment_data:
            sources.remove("vjoy")
        if is_selector_feedback:
            sources = list(VALUE_INPUT_SOURCES)
        if source_options is not None:
            sources = [value for _, value in source_options]
        current_source = binding.get("source") or "physical"
        if current_source in ("keyboard/mouse", "mouse"):
            current_source = "keyboard"
        if current_source not in sources:
            current_source = sources[0]
        labels = {
            "keyboard": "Keyboard/mouse", "vjoy": "Virtual", "telemetry": "Game telemetry",
            "osc": "OSC", "custom": "Custom module", "condition": "Condition",
        }
        if is_segment_data:
            labels["physical"] = "Display text"
        source_opts = source_options or [(labels.get(value, value.capitalize()), value) for value in sources]

        def _on_source(v, wid=item["id"], ch=channel, ft=force_type, bind=binding):
            src = str(v or "physical")
            if state_binding:
                self.scene.apply_widget_update(wid, **{ch: {
                    "source": src,
                    "input_type": "keyboard" if src == "keyboard" else "button",
                    "invert": bool(bind.get("invert")),
                }})
                self.rebuild()
                return
            self._bind(
                wid,
                ch,
                rebuild=True,
                source=src,
                input_type="keyboard" if src == "keyboard" else (
                    ft or ("axis" if bind.get("input_type") == "axis" else "button")
                ),
            )

        if len(source_opts) <= 4 and not is_led:
            source = _enum_radios(source_opts, current_source, _on_source)
        else:
            source = QDataComboBox()
            for label, value in source_opts:
                source.addItem(label, value)
            index = source.findData(current_source)
            source.setCurrentIndex(index if index >= 0 else 0)
            source.currentIndexChanged.connect(lambda _i, box=source: _on_source(box.currentData()))
        form.addRow("Source", source)
        if state_binding or is_led:
            invert = QDataCheckbox(value=bool(binding.get("invert")), parent=self._host)
            invert.toggled.connect(lambda value: self._bind(item["id"], channel, invert=value))
            form.addRow("Invert", invert)

        # Use the binding's current source for the rest of this build (radio/combo agree via currentData).
        active_source = current_source
        if hasattr(source, "currentData"):
            try:
                active_source = source.currentData() or current_source
            except Exception:
                active_source = current_source

        if is_segment_data and active_source == "physical":
            text = QDataLineEdit(item.get("label") or "", parent=self._host)
            text.setPlaceholderText("Text, number, or %variable%")
            text.editingFinished.connect(lambda: self._update(item["id"], label=text.text()))
            form.addRow("Text", text)
            return

        if active_source == "condition":
            from .binding_dialog import add_condition_input_fields

            if show_invert and not (state_binding or is_led):
                invert = QDataCheckbox(value=bool(binding.get("invert")), parent=self._host)
                invert.toggled.connect(lambda value: self._bind(item["id"], channel, invert=value))
                form.addRow("Invert", invert)
            add_condition_input_fields(
                form, self, binding, self.scene,
                lambda **fields: self._bind(item["id"], channel, rebuild=True, **fields),
            )
            self._finish_channel(form, item, channel, extra_hint, show_clear)
            return

        if active_source in VALUE_INPUT_SOURCES:
            axis = input_kind == "axis"
            add_message_binding_fields(
                form, self._host, binding, active_source,
                lambda **fields: self._bind(item["id"], channel, source=active_source, **fields),
                axis=axis, native=native or is_tape or is_segment_data or is_selector_feedback or item.get("type") == "history",
            )
            if channel == "binding_y" and item.get("type") in STATUS_PUSH_BUTTON_TYPES:
                transitions = QDataLineEdit(str(binding.get("transition_values") or ""), parent=self._host)
                transitions.setPlaceholderText("e.g. deploying, retracting")
                transitions.editingFinished.connect(
                    lambda: self._bind(item["id"], channel, transition_values=transitions.text().strip())
                )
                form.addRow("Transition values", transitions)
            if axis and show_invert and not (state_binding or is_tape or is_segment_data):
                invert = QDataCheckbox(value=bool(binding.get("invert")), parent=self._host)
                invert.toggled.connect(lambda value: self._bind(item["id"], channel, invert=value))
                form.addRow("Invert", invert)
            self._finish_channel(form, item, channel, extra_hint, show_clear)
            return

        if source_options is not None and active_source not in ("physical", "vjoy"):
            self._finish_channel(form, item, channel, extra_hint, show_clear)
            return

        if active_source == "state":
            combo = QDataComboBox()
            populate_overlay_state_combo(combo, binding.get("state_id"), binding.get("state_name"))
            combo.currentIndexChanged.connect(lambda _i, combo=combo, wid=item["id"], ch=channel: self._bind(wid, ch, **overlay_state_combo_fields(combo)))
            form.addRow("State", combo)
            self._finish_channel(form, item, channel, extra_hint, show_clear)
            return

        if active_source == "mode":
            combo = QDataComboBox()
            populate_overlay_mode_combo(combo, binding.get("mode_id"), binding.get("mode_name"))
            combo.currentIndexChanged.connect(lambda _i, box=combo, wid=item["id"], ch=channel: self._bind(wid, ch, **overlay_mode_combo_fields(box)))
            form.addRow("Mode", combo)
            self._finish_channel(form, item, channel, extra_hint, show_clear)
            return

        if active_source == "keyboard":
            picker = OverlayKeyCombinationWidget(binding.get("keys") or [])
            picker.overlay_keys_changed.connect(
                lambda keys, wid=item["id"], ch=channel: self._bind(wid, ch, keys=normalize_overlay_keys(keys), input_type="keyboard", source="keyboard")
            )
            form.addRow(picker)
            self._finish_channel(form, item, channel, extra_hint, show_clear)
            return

        input_kind = force_type or binding.get("input_type") or "axis"
        if not force_type:
            types = ["axis", "button", "hat"]
            if input_kind not in types:
                input_kind = "axis"
            input_type = _enum_radios(
                [("Axis", "axis"), ("Button", "button"), ("Hat", "hat")],
                input_kind,
                lambda v, wid=item["id"], ch=channel: self._bind(wid, ch, rebuild=True, input_type=v),
            )
            form.addRow("Input type", input_type)
        else:
            if binding.get("input_type") != force_type:
                binding["input_type"] = force_type
            input_kind = force_type

        device_box = QDataComboBox()
        device_box.addItem("(none)", 0 if active_source == "vjoy" else "")
        if active_source == "vjoy":
            for dev in overlay_virtual_devices(input_kind):
                device_box.addItem(overlay_device_label(dev), gremlin.joystick_handling.virtual_device_key(dev))
            current = overlay_virtual_key(binding)
            selected = 0
            for i in range(device_box.count()):
                if overlay_virtual_key(device_box.itemData(i) or 0) == current and bool(current):
                    selected = i
                    break
            if selected == 0 and bool(current):
                # Bound device not currently connected — keep it visible.
                missing = binding.get("device_name") or f"Virtual device {current}"
                device_box.addItem(f"{missing} (missing)", current)
                selected = device_box.count() - 1
            device_box.setCurrentIndex(selected)
        else:
            devices = overlay_physical_devices(input_kind)
            if is_led:
                loopback = gremlin.joystick_handling.active_loopback()
                if loopback is not None and loopback.device.button_count:
                    devices.append(loopback.device)
            for dev in devices:
                device_box.addItem(overlay_device_label(dev), str(dev.device_guid))
            current = str(binding.get("device_guid") or "")
            selected = 0
            for i in range(device_box.count()):
                guid = str(device_box.itemData(i) or "")
                if guid and current and guid.casefold() == current.casefold():
                    selected = i
                    break
            if selected == 0 and current:
                missing = binding.get("device_name") or current
                device_box.addItem(f"{missing} (missing)", current)
                selected = device_box.count() - 1
            device_box.setCurrentIndex(selected)

        def _device_changed():
            if not self._is_alive():
                return
            src = str(source.currentData() or "physical")
            if src == "vjoy":
                try:
                    vjoy_id = overlay_virtual_key(device_box.currentData() or 0)
                except (TypeError, ValueError):
                    vjoy_id = 0
                if not vjoy_id:
                    self._bind(
                        item["id"],
                        channel,
                        rebuild=True,
                        device_guid="",
                        device_name="",
                        vjoy_id=0,
                        input_id=0,
                    )
                    return
                dev = overlay_virtual_device(vjoy_id)
            else:
                guid = str(device_box.currentData() or "").strip()
                if not guid:
                    self._bind(
                        item["id"],
                        channel,
                        rebuild=True,
                        device_guid="",
                        device_name="",
                        vjoy_id=0,
                        input_id=0,
                    )
                    return
                dev = gremlin.joystick_handling.getDevice(guid, show_error=False)
            if not dev:
                return
            payload = {
                "device_name": overlay_device_label(dev),
                "device_guid": str(dev.device_guid),
                "vjoy_id": int(getattr(dev, "vjoy_id", 0) or 0) if src == "vjoy" else 0,
            }
            self._bind(item["id"], channel, rebuild=True, **payload)

        device_box.currentIndexChanged.connect(_device_changed)
        form.addRow("Device", device_box)

        listen = Buttons.getListenWidget(
            label="Listen...",
            tooltip="Assign from the next matching input",
            callback=button_callback(self._listen, item, channel, input_kind, virtual_only=active_source == "vjoy"),
        )

        device = None
        if active_source == "vjoy":
            try:
                vjoy_id = overlay_virtual_key(device_box.currentData() or 0)
            except (TypeError, ValueError):
                vjoy_id = 0
            if bool(vjoy_id):
                device = overlay_virtual_device(vjoy_id)
        else:
            guid = str(device_box.currentData() or "").strip()
            if guid:
                device = gremlin.joystick_handling.getDevice(guid, show_error=False)

        id_box = QDataComboBox()
        if allow_none:
            id_box.addItem("(none)", 0)
        choices = self._input_choices(device, input_kind) if device is not None else []
        if device is not None and device.device_guid == gremlin.shared_state.loopback_tab_guid and not choices:
            hint = QtWidgets.QLabel(f"Use Add {input_kind.capitalize()} in the Loopback tab to create a control.", self._host)
            hint.setWordWrap(True)
            form.addRow(hint)
        try:
            current_id = int(binding.get("input_id") or 0)
        except (TypeError, ValueError):
            current_id = 0
        if device is None:
            current_id = 0
        found = False
        for axis_id, label in choices:
            id_box.addItem(label, axis_id)
            if int(axis_id) == current_id and current_id > 0:
                id_box.setCurrentIndex(id_box.count() - 1)
                found = True
        if not found:
            if allow_none and current_id <= 0:
                id_box.setCurrentIndex(0)
            elif current_id > 0:
                id_box.addItem(f"{input_kind.capitalize()} {current_id}", current_id)
                id_box.setCurrentIndex(id_box.count() - 1)
            elif id_box.count() > 0:
                id_box.setCurrentIndex(0)
        id_box.currentIndexChanged.connect(
            lambda _i, wid=item["id"], ch=channel, box=id_box, kind=input_kind: self._bind(
                wid, ch, input_type=kind, input_id=int(box.currentData() if box.currentData() is not None else 0)
            )
        )
        output_type = {"axis": InputType.JoystickAxis, "button": InputType.JoystickButton, "hat": InputType.JoystickHat}.get(input_kind)
        form.addRow("Output" if active_source == "vjoy" else input_kind.capitalize(), loopback_output_selector(id_box, device, output_type))

        if show_invert and input_kind == "axis" and not state_binding:
            inv = QDataCheckbox(value=bool(binding.get("invert")), parent=self._host)
            inv.toggled.connect(lambda v, wid=item["id"], ch=channel: self._bind(wid, ch, invert=v))
            form.addRow("Invert", inv)

        self._finish_channel(form, item, channel, extra_hint, show_clear, listen_widget=listen)

    def _finish_channel(
        self,
        form,
        item: dict,
        channel: str,
        extra_hint: str | None,
        show_clear: bool,
        listen_widget=None,
    ):
        if extra_hint:
            note = QWrapableLabel(extra_hint, self._host)
            note.setWordWrap(True)
            form.addRow(note)
        if listen_widget is None and not show_clear:
            return
        actions = QtWidgets.QHBoxLayout()
        actions.setContentsMargins(0, 0, 0, 0)
        if listen_widget is not None:
            actions.addWidget(listen_widget)
        if show_clear:
            actions.addWidget(Buttons.getClearWidget(
                callback=button_callback(self._clear_channel, item["id"], channel),
            ))
        actions.addStretch(1)
        form.addRow("", actions)

    def _clear_channel(self, widget_id, channel):
        if channel in WIDGET_STATE_BINDINGS:
            self.scene.apply_widget_update(widget_id, **{channel: None})
            self.rebuild()
            return
        self._bind(
            widget_id, channel, rebuild=True, device_guid="", device_name="", vjoy_id=0, input_id=0,
            state_name="", state_id="", mode_name="", mode_id="", keys=[],
            condition_rule=None, condition_xml=None, telemetry_address="", osc_address="", custom_name="", disabled_binding=None,
        )

    def _input_choices(self, device, input_kind: str) -> list[tuple[int, str]]:
        if input_kind == "button":
            return overlay_button_choices(device)
        if device and device.device_guid == gremlin.shared_state.loopback_tab_guid and input_kind == "axis":
            loopback = gremlin.joystick_handling.active_loopback()
            if loopback is None:
                return []
            return [(index, axis.name) for index, axis in sorted(loopback.controls[InputType.JoystickAxis].items())]
        if input_kind == "axis":
            choices = []
            maps = getattr(device, "axismap_list", None) or [] if device else []
            for am in maps:
                axis_id = getattr(am, "axis_index", 0)
                if not axis_id:
                    continue
                try:
                    axis_name = gremlin.joystick_handling.get_axis_name(axis_id)
                except Exception:
                    axis_name = str(axis_id)
                try:
                    device_name = device.get_axis_name(axis_id) if device else None
                except Exception:
                    device_name = None
                label = f"Axis {axis_id} ({axis_name})"
                if device_name and str(device_name) not in label:
                    label = f"{label} — {device_name}"
                choices.append((int(axis_id), label))
            if choices:
                return choices
            count = int(getattr(device, "axis_count", 0) or 0) if device else 0
            return [(i, f"Axis {i}") for i in range(1, count + 1)]
        return [(index, device.get_hat_input_name(index)) for index in device.get_hat_input_ids()] if device else []

    def _listen(self, item: dict, channel: str = "binding", force_type: str | None = None, virtual_only: bool = False):
        types = [InputType.JoystickAxis, InputType.JoystickButton, InputType.JoystickHat]
        widget_type = item.get("type")
        if force_type == "axis" or (widget_type and str(widget_type).startswith("axis")):
            types = [InputType.JoystickAxis]
        elif force_type == "button" or widget_type in (*BUTTON_WIDGET_TYPES, "backlit_label"):
            types = [InputType.JoystickButton]
        elif force_type == "hat" or widget_type == "hat":
            types = [InputType.JoystickHat]

        def _captured(event):
            if not self._is_alive():
                return
            input_type = "axis"
            if event.event_type == InputType.JoystickButton:
                input_type = "button"
            elif event.event_type == InputType.JoystickHat:
                input_type = "hat"
            device = gremlin.joystick_handling.getDevice(event.device_guid, show_error=False)
            if device is not None and getattr(device, "disabled", False):
                return
            is_virtual = bool(getattr(device, "is_virtual", False))
            if virtual_only and not is_virtual:
                return
            if not virtual_only and is_virtual:
                return
            payload = {
                "source": "vjoy" if is_virtual else "physical",
                "device_guid": str(event.device_guid),
                "device_name": overlay_device_label(device) if device else str(event.device_guid),
                "vjoy_id": int(getattr(device, "vjoy_id", 0) or 0) if is_virtual else 0,
                "input_type": input_type,
                "input_id": int(event.identifier),
            }
            self._bind(item["id"], channel, rebuild=True, **payload)

        previous = getattr(self, "_listen_dialog", None)
        if previous is not None:
            try:
                if Shiboken.isValid(previous):
                    previous.close()
            except Exception:
                pass
            self._listen_dialog = None
        listener = InputListenerWidget(
            types,
            callback=_captured,
            virtual_only=bool(virtual_only),
            parent=self,
        )
        self._listen_dialog = listener
        listener.show()

    def _update(self, widget_id: str, **fields):
        if self._building:
            return
        ids = list(self._edit_ids or [widget_id])
        self.scene.apply_widget_updates(ids, **fields)

    def _style(self, widget_id: str, **fields):
        if self._building:
            return
        rebuild = bool(fields.pop("rebuild", False))
        ids = list(self._edit_ids or [widget_id])
        self.scene.apply_widget_updates(ids, style=fields)
        if rebuild:
            self.rebuild()

    def _bind(self, widget_id: str, channel: str = "binding", rebuild: bool = False, **fields):
        if self._building:
            return
        if channel.startswith("led_inputs."):
            item = self.scene.widget_by_id(widget_id)
            _, slot, index = channel.split(".")
            index = int(index)
            rows = (item or {}).get("led_inputs", {}).get(slot, [])
            if index >= len(rows):
                return
            updated = list(rows)
            updated[index] = {**rows[index], **fields}
            self.scene.apply_widget_update(widget_id, led_inputs={**item["led_inputs"], slot: updated})
            if rebuild:
                self._schedule_rebuild()
            return
        if str(widget_id).startswith("stat:"):
            parts = str(widget_id).split(":", 2)
            if len(parts) == 3:
                self._bind_stat(parts[1], parts[2], channel, rebuild=rebuild, **fields)
                return
        if widget_id == CANVAS_TOGGLE_ID:
            binding = normalize_toggle_binding(self.scene.canvas.get("toggle_binding"))
            binding.update(fields)
            self.scene.canvas["toggle_binding"] = normalize_toggle_binding(binding)
            self.scene._dirty = True
            self.scene.changed.emit()
            if rebuild:
                self.rebuild()
            return
        if str(widget_id).startswith(CANVAS_RUNTIME_PREFIX):
            action = str(widget_id)[len(CANVAS_RUNTIME_PREFIX) :]
            bindings = normalize_runtime_bindings(self.scene.canvas.get("runtime_bindings"))
            binding = normalize_toggle_binding(bindings.get(action))
            binding.update(fields)
            bindings[action] = normalize_toggle_binding(binding)
            self.scene.canvas["runtime_bindings"] = bindings
            self.scene._dirty = True
            self.scene.changed.emit()
            if rebuild:
                self.rebuild()
            return
        if channel.startswith("bindings."):
            position = channel.split(".", 1)[1]
            self.scene.apply_widget_update(widget_id, bindings={position: fields})
            if rebuild:
                self.rebuild()
            return
        if channel in WIDGET_STATE_BINDINGS:
            item = self.scene.widget_by_id(widget_id)
            if item is None:
                return
            fields = {**(item.get(channel) or {}), **fields}
        self.scene.apply_widget_update(widget_id, **{channel: fields})
        if rebuild:
            self.rebuild()
