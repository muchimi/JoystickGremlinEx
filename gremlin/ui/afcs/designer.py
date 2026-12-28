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
"""AFCS designer: flight-mode tabs, OdenGraphQt canvas, inspector, live meters."""

from __future__ import annotations

import copy
import logging
import uuid

from PySide6 import QtCore, QtGui, QtWidgets
from shiboken6 import Shiboken

import gremlin.config
import gremlin.curve_handler
import gremlin.event_handler
import gremlin.joystick_handling
import gremlin.keyboard
import gremlin.shared_state
import gremlin.ui.ui_common
import gremlin.util
from gremlin.input_types import InputType
from gremlin.types import DeviceType
from gremlin.ui.obs_overlay.bindings import (
    find_overlay_state,
    overlay_mode_combo_fields,
    overlay_state_combo_fields,
    overlay_virtual_key,
    populate_overlay_mode_combo,
    populate_overlay_state_combo,
    resolve_overlay_mode,
)
from gremlin.ui.obs_overlay.designer import ActionBanner, _palette_view_mode, _set_palette_view_mode
from gremlin.ui.obs_overlay.inspector import CollapsibleSection, OverlayKeyCombinationWidget, make_section_toolbar
from gremlin.ui.obs_overlay.model import (
    default_toggle_binding,
    default_visibility_condition,
    deserialize_overlay_key,
    normalize_overlay_keys,
    normalize_toggle_binding,
)
from gremlin.ui.obs_overlay.visibility_logic import (
    assign_condition_letters,
    default_join_expression,
    effective_visibility_expression,
)
from gremlin.ui.obs_overlay.visibility_preview import BooleanOperatorsDialog, VisibilityPreviewDialog
from gremlin.ui.ui_common import (
    Buttons,
    Color,
    InputListenerWidget,
    QDataComboBox,
    QDataPushButton,
    QDataRadioButtonGroup,
    QHorizontalLine,
    QTabHeader,
    getFlowContainer,
    getHContainer,
)

from .model import AfcsDocument, decode_when, default_node, encode_when
from .nodes import (
    AFCS_NODE_CLASSES,
    KIND_TO_TYPE,
    kind_for_node,
    operation_from_label,
    operation_label,
)
from .ops import (
    INPUT_DISPLAY_LABELS,
    INPUT_DISPLAY_RANGES,
    LIMITER_RANGE_LABELS,
    LIMITER_RANGES,
    LIMITER_SHAPE_LABELS,
    LIMITER_SHAPES,
    MERGE_OP_LABELS,
    MERGE_OPS,
    inspector_help,
    meter_is_centered,
    normalize_input_display_range,
    normalize_limiter_range,
    normalize_limiter_shape,
    sample_limiter_curve,
)
from .runtime import curve_from_xml, curve_to_xml

syslog = logging.getLogger("system")

_NODE_CLIPBOARD: dict | None = None
_AFCS_UI_SETTINGS = ("Gremlin Ex", "AFCS")
_AFCS_HINTS_KEY = "show_action_banner"
_AFCS_PANE_KEY = "show_selection_pane"
_AFCS_INTRO_KEY = "afcs_intro"


def _afcs_hints_visible() -> bool:
    return bool(QtCore.QSettings(*_AFCS_UI_SETTINGS).value(_AFCS_HINTS_KEY, True, type=bool))


def _set_afcs_hints_visible(visible: bool) -> None:
    QtCore.QSettings(*_AFCS_UI_SETTINGS).setValue(_AFCS_HINTS_KEY, bool(visible))


def _afcs_pane_visible() -> bool:
    return bool(QtCore.QSettings(*_AFCS_UI_SETTINGS).value(_AFCS_PANE_KEY, True, type=bool))


def _set_afcs_pane_visible(visible: bool) -> None:
    QtCore.QSettings(*_AFCS_UI_SETTINGS).setValue(_AFCS_PANE_KEY, bool(visible))


# Match OdenGraphQt ViewerEnum.GRID_SIZE so snap lines up with the drawn grid.
_AFCS_GRID_SIZE = 50


def _snap_coord(value: float, size: float = _AFCS_GRID_SIZE) -> float:
    step = float(size) if size else 1.0
    return round(float(value) / step) * step


def _snap_xy(x: float, y: float) -> tuple[float, float]:
    return _snap_coord(x), _snap_coord(y)


def _input_port(node, name: str | None):
    """Resolve a saved input port. Override used to call the ports in and override."""
    requested = str(name or "in")
    port = node.get_input(requested)
    if port is not None:
        return port
    alias = {"in": "A", "override": "B", "a": "A", "b": "B"}.get(requested.casefold())
    if alias:
        return node.get_input(alias)
    return None


try:
    from OdenGraphQt import NodeGraph as _OdenNodeGraph
    from OdenGraphQt.base.commands import NodeAddedCmd, NodesRemovedCmd, PropertyChangedCmd
    from OdenGraphQt.nodes.base_node import BaseNode
except Exception as err:
    _OdenNodeGraph = None
    NodeGraph = None
    BaseNode = None
    syslog.error(f"AFCS: OdenGraphQt import failed: {err}")
else:

    class _AfcsHook:
        """Python stand-in for OdenGraphQt signals that pass NodeObject/Port.

        Those types are plain Python objects, not QObjects. Emitting them through
        a typed Qt signal native-crashes in Shiboken.
        """

        def __init__(self, graph=None, hook_attr: str | None = None, *, quiet: bool = True):
            self._graph = graph
            self._hook_attr = hook_attr
            self._quiet = quiet
            self._slots = []

        def _call(self, func, args) -> None:
            if self._quiet:
                try:
                    func(*args)
                except Exception:
                    pass
            else:
                func(*args)

        def emit(self, *args):
            hook = getattr(self._graph, self._hook_attr, None) if self._hook_attr else None
            if callable(hook):
                self._call(hook, args)
            for slot in list(self._slots):
                self._call(slot, args)

        def connect(self, slot):
            if callable(slot) and slot not in self._slots:
                self._slots.append(slot)

        def disconnect(self, slot=None):
            if slot is None:
                self._slots.clear()
            elif slot in self._slots:
                self._slots.remove(slot)

    def _afcs_node_added_redo(self) -> None:
        """Add the node without a Qt emit. OdenGraphQt's NodeObject is not a QObject."""
        self.graph.model.nodes[self.node.id] = self.node
        self.graph.viewer().add_node(self.node.view, self.pos)
        self.node.model.width = self.node.view.width
        self.node.model.height = self.node.view.height
        if self.emit_signal:
            hook = getattr(self.graph, "_afcs_node_created", None)
            if callable(hook):
                hook(self.node)

    def _afcs_nodes_removed_undo(self) -> None:
        for node in self.nodes:
            self.graph.model.nodes[node.id] = node
            self.graph.scene().addItem(node.view)
            if self.emit_signal:
                hook = getattr(self.graph, "_afcs_node_created", None)
                if callable(hook):
                    hook(node)

    def _afcs_set_node_property(self, name, value) -> None:
        model = self.node.model
        # Built-in fields live on the model. AFCS fields (source_name, device_guid,
        # axis_id, curve, …) are custom properties. Unknown names still no-op so a
        # missing live field cannot raise NodePropertyError.
        if name not in model.properties and name not in model.custom_properties:
            return
        model.set_property(name, value)
        view = self.node.view
        if hasattr(view, "widgets") and name in view.widgets.keys():
            if view.widgets[name].get_value() != value:
                view.widgets[name].set_value(value)
        if name in view.properties.keys():
            setattr(view, "xy_pos" if name == "pos" else name, value)
        graph = self.node.graph
        hook = getattr(graph, "_afcs_property_changed", None)
        if callable(hook):
            hook(self.node, self.name, value)

    if not getattr(NodeAddedCmd, "_afcs_create_signal_fixed", False):
        NodeAddedCmd.redo = _afcs_node_added_redo
        NodeAddedCmd._afcs_create_signal_fixed = True
    if not getattr(NodesRemovedCmd, "_afcs_create_signal_fixed", False):
        NodesRemovedCmd.undo = _afcs_nodes_removed_undo
        NodesRemovedCmd._afcs_create_signal_fixed = True
    if not getattr(PropertyChangedCmd, "_afcs_create_signal_fixed", False):
        PropertyChangedCmd.set_node_property = _afcs_set_node_property
        PropertyChangedCmd._afcs_create_signal_fixed = True

    class NodeGraph(_OdenNodeGraph):
        """PySide6 cannot copy-convert OdenGraphQt's Python NodeObject/Port types."""

        def __init__(self, *args, **kwargs):
            self._afcs_node_created = None
            self._afcs_property_changed = None
            self._afcs_snap_enabled = None
            self._afcs_nodes_moved = None
            super().__init__(*args, **kwargs)
            self.node_created = _AfcsHook(self, "_afcs_node_created")
            self.property_changed = _AfcsHook(self, "_afcs_property_changed")
            self.port_connected = _AfcsHook(self)
            self.port_disconnected = _AfcsHook(self)
            self.node_selected = _AfcsHook(self)
            self.node_double_clicked = _AfcsHook(self)
            self.node_selection_changed = _AfcsHook(self)
            self._afcs_install_drag_snap()
            self._afcs_install_pan_cursor()
            self._afcs_bypass_dict_signals()

        def _afcs_bypass_dict_signals(self) -> None:
            """Deliver node moves without Qt's Signal(dict) copy.

            OdenGraphQt keys moved_nodes by the node item. PySide6 cannot copy
            that dict into C++, prints the warning, and the slot receives {}.
            The move then never reaches the undo stack.
            """
            viewer = self.viewer()
            if viewer is None or getattr(viewer, "_afcs_dict_signals_bypassed", False):
                return
            moved = _AfcsHook(quiet=False)
            moved.connect(self._on_nodes_moved)
            viewer.moved_nodes = moved
            inserted = _AfcsHook(quiet=False)
            inserted.connect(self._on_insert_node)
            viewer.insert_node = inserted
            viewer._afcs_dict_signals_bypassed = True

        def _afcs_install_drag_snap(self) -> None:
            """Snap selected nodes to the grid while the left mouse button drags them."""
            viewer = self.viewer()
            if viewer is None or getattr(viewer, "_afcs_drag_snap_installed", False):
                return
            original = viewer.mouseMoveEvent

            def _mouse_move(event, _original=original, _viewer=viewer, _graph=self):
                _original(event)
                _graph._afcs_snap_drag_selection(_viewer)

            viewer.mouseMoveEvent = _mouse_move
            viewer._afcs_drag_snap_installed = True

        def _afcs_install_pan_cursor(self) -> None:
            """Closed hand while the middle button pans, same as the overlay canvas."""
            viewer = self.viewer()
            if viewer is None or getattr(viewer, "_afcs_pan_cursor", False):
                return
            original_press = viewer.mousePressEvent
            original_release = viewer.mouseReleaseEvent
            original_move = viewer.mouseMoveEvent

            def _show_hand(_viewer=viewer):
                _viewer.setCursor(QtCore.Qt.ClosedHandCursor)
                _viewer._afcs_pan_hand = True

            def _hide_hand(_viewer=viewer):
                if not getattr(_viewer, "_afcs_pan_hand", False):
                    return
                _viewer.unsetCursor()
                _viewer._afcs_pan_hand = False

            def _press(event, _original=original_press, _viewer=viewer):
                _original(event)
                if event.button() == QtCore.Qt.MouseButton.MiddleButton and not _viewer.ALT_state:
                    _show_hand()

            def _release(event, _original=original_release):
                middle = event.button() == QtCore.Qt.MouseButton.MiddleButton
                _original(event)
                if middle:
                    _hide_hand()

            def _move(event, _original=original_move, _viewer=viewer, _graph=self):
                _original(event)
                if _viewer.MMB_state and not _viewer.ALT_state:
                    _show_hand()
                else:
                    _hide_hand()
                if _viewer.ALT_state and (_viewer.MMB_state or _viewer.LMB_state):
                    hook = getattr(_graph, "_afcs_zoom_changed", None)
                    if callable(hook):
                        hook()

            def _wheel(event, _original=viewer.wheelEvent, _graph=self):
                _original(event)
                hook = getattr(_graph, "_afcs_zoom_changed", None)
                if callable(hook):
                    hook()

            viewer.mousePressEvent = _press
            viewer.mouseReleaseEvent = _release
            viewer.mouseMoveEvent = _move
            viewer.wheelEvent = _wheel
            viewer._afcs_pan_cursor = True

        def _afcs_snap_enabled_now(self) -> bool:
            enabled = self._afcs_snap_enabled
            return bool(callable(enabled) and enabled())

        def _afcs_snap_drag_selection(self, viewer=None) -> None:
            if not self._afcs_snap_enabled_now():
                return
            viewer = viewer or self.viewer()
            if viewer is None or not getattr(viewer, "LMB_state", False):
                return
            rubber = getattr(viewer, "_rubber_band", None)
            if rubber is not None and getattr(rubber, "isActive", False):
                return
            if getattr(viewer, "ALT_state", False) or getattr(viewer, "MMB_state", False):
                return
            try:
                nodes = viewer.selected_nodes() or []
            except Exception:
                return
            for node_view in nodes:
                try:
                    x, y = node_view.xy_pos
                    sx, sy = _snap_xy(float(x), float(y))
                    if abs(sx - float(x)) > 1e-6 or abs(sy - float(y)) > 1e-6:
                        node_view.xy_pos = [sx, sy]
                except Exception:
                    continue

        def _on_nodes_moved(self, node_data):
            """Snap top-left corners before OdenGraphQt commits the move into the undo stack."""
            if self._afcs_snap_enabled_now() and node_data:
                for node_view in list(node_data.keys()):
                    try:
                        x, y = node_view.xy_pos
                        sx, sy = _snap_xy(float(x), float(y))
                        if abs(sx - float(x)) > 1e-6 or abs(sy - float(y)) > 1e-6:
                            node_view.xy_pos = [sx, sy]
                            node = self.model.nodes.get(node_view.id)
                            if node is not None:
                                node.model.pos = [sx, sy]
                    except Exception:
                        pass
            super()._on_nodes_moved(node_data)
            hook = getattr(self, "_afcs_nodes_moved", None)
            if callable(hook):
                try:
                    hook()
                except Exception:
                    pass


class ActivationBindingWidget(QtWidgets.QWidget):
    """State / mode / button / keyboard activation for a flight mode."""

    changed = QtCore.Signal(dict)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._binding = default_toggle_binding()
        self._layout = QtWidgets.QFormLayout(self)
        self._layout.setContentsMargins(0, 0, 0, 0)
        self._layout.setLabelAlignment(QtCore.Qt.AlignLeft | QtCore.Qt.AlignVCenter)
        self._layout.setFormAlignment(QtCore.Qt.AlignLeft | QtCore.Qt.AlignTop)
        self._source = QDataComboBox()
        for value, label in (
            ("none", "Always (fallback)"),
            ("state", "State"),
            ("mode", "GEX mode"),
            ("physical", "Button"),
            ("keyboard", "Keyboard"),
        ):
            self._source.addItem(label, value)
        self._source.currentIndexChanged.connect(self._on_source)
        self._layout.addRow("Activate by", self._source)
        self._body = QtWidgets.QWidget()
        self._body_layout = QtWidgets.QVBoxLayout(self._body)
        self._body_layout.setContentsMargins(0, 0, 0, 0)
        self._layout.addRow(self._body)

    def set_binding(self, binding: dict) -> None:
        self._binding = normalize_toggle_binding(binding)
        source = (self._binding.get("source") or "physical").casefold()
        kind = (self._binding.get("input_type") or "button").casefold()
        if not self._binding.get("input_id") and source == "physical" and kind == "button":
            combo_source = "none"
        elif source in ("state", "mode", "keyboard"):
            combo_source = source
        else:
            combo_source = "physical"
        index = self._source.findData(combo_source)
        with QtCore.QSignalBlocker(self._source):
            self._source.setCurrentIndex(index if index >= 0 else 0)
        self._rebuild_body()

    def _on_source(self) -> None:
        source = str(self._source.currentData() or "none")
        binding = default_toggle_binding()
        if source == "none":
            binding["input_id"] = 0
        elif source == "state":
            binding["source"] = "state"
            binding["input_type"] = "state"
        elif source == "mode":
            binding["source"] = "mode"
            binding["input_type"] = "mode"
        elif source == "keyboard":
            binding["source"] = "keyboard"
            binding["input_type"] = "keyboard"
        else:
            binding["source"] = "physical"
            binding["input_type"] = "button"
        self._binding = binding
        self._rebuild_body()
        self.changed.emit(dict(self._binding))

    def _rebuild_body(self) -> None:
        gremlin.util.clear_layout(self._body_layout)
        source = str(self._source.currentData() or "none")
        if source == "state":
            combo = QDataComboBox()
            populate_overlay_state_combo(combo, self._binding.get("state_id"), self._binding.get("state_name"))
            combo.currentIndexChanged.connect(self._on_state)
            self._body_layout.addWidget(combo)
        elif source == "mode":
            combo = QDataComboBox()
            populate_overlay_mode_combo(combo, self._binding.get("mode_id"), self._binding.get("mode_name"))
            combo.currentIndexChanged.connect(self._on_mode)
            self._body_layout.addWidget(combo)
        elif source == "keyboard":
            picker = OverlayKeyCombinationWidget(self._binding.get("keys") or [])
            picker.keys_changed.connect(self._on_keys)
            self._body_layout.addWidget(picker)
        elif source == "physical":
            row = QtWidgets.QHBoxLayout()
            label = QtWidgets.QLabel(self._device_label())
            listen = Buttons.getListenWidget(
                label="Listen...",
                callback=self._listen,
            )
            row.addWidget(label, 1)
            row.addWidget(listen)
            wrap = QtWidgets.QWidget()
            wrap.setLayout(row)
            self._body_layout.addWidget(wrap)
            self._device_label_widget = label

    def _device_label(self) -> str:
        name = str(self._binding.get("device_name") or "").strip()
        input_id = int(self._binding.get("input_id") or 0)
        if name and input_id:
            return f"{name} button {input_id}"
        return "No button assigned"

    def _on_state(self) -> None:
        combo = self.sender()
        if not isinstance(combo, QtWidgets.QComboBox):
            return
        self._binding.update(overlay_state_combo_fields(combo))
        self._binding["source"] = "state"
        self.changed.emit(dict(self._binding))

    def _on_mode(self) -> None:
        combo = self.sender()
        if not isinstance(combo, QtWidgets.QComboBox):
            return
        self._binding.update(overlay_mode_combo_fields(combo))
        self._binding["source"] = "mode"
        self.changed.emit(dict(self._binding))

    def _on_keys(self, keys) -> None:
        self._binding["keys"] = normalize_overlay_keys(keys)
        self._binding["source"] = "keyboard"
        self._binding["input_type"] = "keyboard"
        self.changed.emit(dict(self._binding))

    def _listen(self) -> None:
        dialog = InputListenerWidget(
            [InputType.JoystickButton],
            callback=self._listen_done,
        )
        dialog.show()

    def _listen_done(self, event) -> None:
        gremlin.util.InvokeUiMethod(self._listen_done_ui, event)

    def _listen_done_ui(self, event) -> None:
        device = gremlin.joystick_handling.getDevice(event.device_guid)
        self._binding["source"] = "physical"
        self._binding["input_type"] = "button"
        self._binding["device_guid"] = str(event.device_guid)
        self._binding["device_name"] = device.name if device else ""
        self._binding["input_id"] = int(event.identifier)
        if hasattr(self, "_device_label_widget") and Shiboken.isValid(self._device_label_widget):
            self._device_label_widget.setText(self._device_label())
        self.changed.emit(dict(self._binding))


_CONDITION_KINDS = (
    ("mode", "Mode"),
    ("state", "State"),
    ("physical", "Physical button"),
    ("vjoy", "vJoy button"),
    ("keyboard", "Keyboard/mouse"),
)


def _condition_phrase(cond: dict) -> str:
    kind = str(cond.get("kind") or "mode").casefold()
    on = str(cond.get("when") or "on").casefold() != "off"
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
    try:
        input_id = int(cond.get("input_id") or 0)
    except TypeError, ValueError:
        input_id = 0
    device = str(cond.get("device_name") or "").strip()
    if kind == "vjoy":
        try:
            vjoy_id = overlay_virtual_key(cond)
        except TypeError, ValueError:
            vjoy_id = 0
        source = device or (f"vJoy {vjoy_id}" if isinstance(vjoy_id, int) and vjoy_id else "Virtual Device")
    else:
        source = device or "physical"
    button = f"button {input_id}" if input_id else "button (not set)"
    return f"{source} {button} is {'pressed' if on else 'released'}"


def _condition_summary(vis: dict) -> str:
    phrases = [_condition_phrase(cond) for cond in vis.get("conditions") or []]
    if not phrases:
        return "Always applied (no conditions)."
    expression = str(vis.get("expression") or "").strip()
    if expression:
        return f"Runs when {expression}."
    join = " and " if (vis.get("join") or "all") == "all" else " or "
    return f"If {join.join(phrases)} then this node runs."


def _physical_joystick_devices():
    devices = gremlin.joystick_handling.getPhysicalDevices() or []
    return sorted(devices, key=lambda d: (d.name or "").casefold())


def _device_from_combo(device_box: QtWidgets.QComboBox, kind: str):
    data = device_box.currentData()
    if kind == "vjoy":
        return gremlin.joystick_handling.get_virtual_device(data)
    guid = str(data or "").strip()
    return gremlin.joystick_handling.getDevice(guid, show_error=False) if guid else None


def _button_choices(device) -> list[tuple[int, str]]:
    if device is not None and device.device_type == DeviceType.Loopback:
        return [(index, device.get_button_name(index)) for index in device.get_button_input_ids()]
    count = int(getattr(device, "button_count", 0) or 0) if device else 16
    return [(i, f"Button {i}") for i in range(1, max(1, count) + 1)]


class NodeConditionWidget(QtWidgets.QWidget):
    """Same boolean expression conditions as Overlay visibility."""

    changed = QtCore.Signal(object)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._vis = decode_when(None)
        self._building = False
        self._listen_dialog = None
        self._expression_edit: QtWidgets.QLineEdit | None = None
        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        box = QtWidgets.QGroupBox("Conditions")
        self._form = QtWidgets.QFormLayout(box)
        self._form.setLabelAlignment(QtCore.Qt.AlignLeft | QtCore.Qt.AlignVCenter)
        self._form.setFormAlignment(QtCore.Qt.AlignLeft | QtCore.Qt.AlignTop)
        layout.addWidget(box)

    def set_value(self, raw) -> None:
        self._vis = decode_when(raw)
        self._vis["conditions"] = assign_condition_letters(list(self._vis.get("conditions") or []))
        self._rebuild()

    def _is_alive(self) -> bool:
        try:
            return Shiboken.isValid(self)
        except Exception:
            return False

    def _emit(self, rebuild: bool = False) -> None:
        if self._building:
            return
        self._vis = decode_when(self._vis)
        self._vis["conditions"] = assign_condition_letters(list(self._vis.get("conditions") or []))
        self.changed.emit(dict(self._vis))
        if rebuild:
            self._rebuild()

    def _rebuild(self) -> None:
        self._building = True
        try:
            gremlin.util.clear_layout(self._form)
            vis = self._vis
            vis["conditions"] = assign_condition_letters(list(vis.get("conditions") or []))

            expr = QtWidgets.QLineEdit()
            expr.setText(str(vis.get("expression") or ""))
            expr.setPlaceholderText("A AND (B OR C)")
            expr.setToolTip(
                "Use letters A, B, C... for the conditions below. Operators: AND, OR, XOR, NAND, NOR, XNOR, NOT, and parentheses. "
                "Leave empty to require every condition (AND)."
            )
            expr.editingFinished.connect(self._on_expression_finished)
            self._expression_edit = expr
            preview = QDataPushButton(
                "Preview",
                tooltip="Show a Venn diagram, boolean algebra, and truth table for this expression.",
                clicked=self._preview_expression,
            )
            expr_row = QtWidgets.QWidget()
            expr_layout = QtWidgets.QHBoxLayout(expr_row)
            expr_layout.setContentsMargins(0, 0, 0, 0)
            expr_layout.addWidget(expr, 1)
            expr_layout.addWidget(preview)
            self._form.addRow("Expression", expr_row)

            ops = QDataPushButton(
                "Boolean operators",
                tooltip="Show AND, OR, XOR, NAND, NOR, XNOR, and NOT with gate symbols, Venn diagrams, and truth tables.",
                clicked=self._show_boolean_operators,
            )
            self._form.addRow("", ops)

            hint = QtWidgets.QLabel(_condition_summary(vis))
            hint.setWordWrap(True)
            self._form.addRow(hint)
            note = QtWidgets.QLabel(
                "Each condition gets a letter (A, B, C...). The node is skipped when the expression is false "
                "(in / in_a passthrough; outputs do not write). Empty conditions always apply."
            )
            note.setWordWrap(True)
            self._form.addRow(note)

            for cond in vis.get("conditions") or []:
                self._form.addRow(self._condition_box(cond))

            add_kind = QDataComboBox()
            for value, label in _CONDITION_KINDS:
                add_kind.addItem(label, value)
            add_btn = Buttons.getAddWidget(
                label="Add condition",
                tooltip="Add a mode, state, or input. It is assigned the next letter (A, B, C...).",
                callback=lambda box=add_kind: self._add_condition(str(box.currentData() or "mode")),
            )
            add_row = QtWidgets.QWidget()
            add_layout = QtWidgets.QHBoxLayout(add_row)
            add_layout.setContentsMargins(0, 0, 0, 0)
            add_layout.addWidget(add_kind, 1)
            add_layout.addWidget(add_btn)
            self._form.addRow("Add", add_row)
        finally:
            self._building = False

    def _on_expression_finished(self) -> None:
        box = self._expression_edit
        if box is None:
            return
        self._vis["expression"] = str(box.text() or "")
        self._emit(rebuild=True)

    def _preview_expression(self) -> None:
        if self._expression_edit is not None:
            self._vis["expression"] = str(self._expression_edit.text() or "")
        vis = decode_when(self._vis)
        legend = []
        for cond in vis.get("conditions") or []:
            letter = str(cond.get("letter") or "").strip().upper()
            if letter:
                legend.append((letter, _condition_phrase(cond)))
        expression = effective_visibility_expression(vis)
        dialog = VisibilityPreviewDialog(expression, legend, parent=self)
        dialog.exec()

    def _show_boolean_operators(self) -> None:
        dialog = BooleanOperatorsDialog(parent=self)
        dialog.exec()

    def _add_condition(self, kind: str) -> None:
        self._vis.setdefault("conditions", []).append(default_visibility_condition(kind))
        self._vis["conditions"] = assign_condition_letters(list(self._vis.get("conditions") or []))
        if not str(self._vis.get("expression") or "").strip():
            letters = [str(c.get("letter") or "") for c in self._vis["conditions"]]
            self._vis["expression"] = default_join_expression(letters, "all")
        self._emit(rebuild=True)

    def _remove_condition(self, cond_id: str) -> None:
        self._vis["conditions"] = [
            c for c in (self._vis.get("conditions") or []) if str(c.get("id") or "") != str(cond_id)
        ]
        self._vis["conditions"] = assign_condition_letters(list(self._vis.get("conditions") or []))
        self._emit(rebuild=True)

    def _set_condition(self, cond_id: str, rebuild: bool = False, **fields) -> None:
        for cond in self._vis.get("conditions") or []:
            if str(cond.get("id") or "") != str(cond_id):
                continue
            cond.update(fields)
            self._emit(rebuild=rebuild)
            return

    def _condition_box(self, cond: dict) -> QtWidgets.QGroupBox:
        letter = str(cond.get("letter") or "").strip().upper()
        phrase = _condition_phrase(cond)
        box = QtWidgets.QGroupBox(f"{letter} — {phrase}" if letter else phrase)
        form = QtWidgets.QFormLayout(box)
        form.setLabelAlignment(QtCore.Qt.AlignLeft | QtCore.Qt.AlignVCenter)
        form.setFormAlignment(QtCore.Qt.AlignLeft | QtCore.Qt.AlignTop)
        cond_id = str(cond.get("id") or "")
        kind = str(cond.get("kind") or "mode").casefold()
        kind_box = QDataComboBox()
        for value, label in _CONDITION_KINDS:
            kind_box.addItem(label, value)
        index = kind_box.findData(kind)
        kind_box.setCurrentIndex(index if index >= 0 else 0)
        kind_box.currentIndexChanged.connect(
            lambda _i, combo=kind_box, cid=cond_id: self._set_condition(
                cid, rebuild=True, kind=str(combo.currentData() or "mode")
            )
        )
        form.addRow("If", kind_box)
        when_opts = (
            [("is current", "on"), ("is not current", "off")]
            if kind == "mode"
            else [("is on", "on"), ("is off", "off")]
        )
        when_cur = "off" if str(cond.get("when") or "on").casefold() == "off" else "on"
        when = QDataRadioButtonGroup(
            when_opts,
            value=when_cur,
            callback=lambda v, cid=cond_id: self._set_condition(cid, when=str(v or "on")),
        )
        if when.layout() is not None:
            when.layout().setContentsMargins(0, 0, 0, 0)
        form.addRow("When", when)
        if kind == "mode":
            combo = QDataComboBox()
            populate_overlay_mode_combo(combo, cond.get("mode_id"), cond.get("mode_name"))
            combo.currentIndexChanged.connect(
                lambda _i, combo=combo, cid=cond_id: self._set_condition(
                    cid, **{k: v for k, v in overlay_mode_combo_fields(combo).items() if k != "input_type"}
                )
            )
            form.addRow("Mode", combo)
        elif kind == "state":
            combo = QDataComboBox()
            populate_overlay_state_combo(combo, cond.get("state_id"), cond.get("state_name"))
            combo.currentIndexChanged.connect(
                lambda _i, combo=combo, cid=cond_id: self._set_condition(
                    cid, **{k: v for k, v in overlay_state_combo_fields(combo).items() if k != "input_type"}
                )
            )
            form.addRow("State", combo)
        elif kind == "keyboard":
            picker = OverlayKeyCombinationWidget(cond.get("keys") or [])
            picker.keys_changed.connect(
                lambda keys, cid=cond_id: self._set_condition(cid, keys=normalize_overlay_keys(keys))
            )
            form.addRow(picker)
        else:
            self._fill_button(form, cond)
        remove = Buttons.getRemoveWidget(
            label="Remove",
            callback=lambda cid=cond_id: self._remove_condition(cid),
        )
        form.addRow("", remove)
        return box

    def _fill_button(self, form: QtWidgets.QFormLayout, cond: dict) -> None:
        kind = str(cond.get("kind") or "physical").casefold()
        cond_id = str(cond.get("id") or "")
        device_box = QDataComboBox()
        device_box.addItem("(none)", 0 if kind == "vjoy" else "")
        if kind == "vjoy":
            for dev in gremlin.joystick_handling.virtual_output_devices(connected_only=False):
                if dev.disabled or not dev.button_count:
                    continue
                device_box.addItem(dev.name, gremlin.joystick_handling.virtual_device_key(dev))
            current = overlay_virtual_key(cond)
            for i in range(device_box.count()):
                if overlay_virtual_key(device_box.itemData(i) or 0) == current:
                    device_box.setCurrentIndex(i)
                    break
            else:
                if current:
                    device_box.addItem(f"{cond.get('device_name') or current} (missing)", current)
                    device_box.setCurrentIndex(device_box.count() - 1)
        else:
            for dev in _physical_joystick_devices():
                device_box.addItem(dev.name, str(dev.device_guid))
            current = str(cond.get("device_guid") or "")
            for i in range(device_box.count()):
                guid = str(device_box.itemData(i) or "")
                if guid and guid.casefold() == current.casefold():
                    device_box.setCurrentIndex(i)
                    break

        def _device_changed():
            if not self._is_alive():
                return
            if not device_box.currentData():
                self._set_condition(cond_id, rebuild=True, device_guid="", device_name="", vjoy_id=0, input_id=0)
                return
            dev = _device_from_combo(device_box, kind)
            if not dev:
                return
            payload = {"device_name": dev.name, "device_guid": str(dev.device_guid)}
            if kind == "vjoy":
                payload["vjoy_id"] = gremlin.joystick_handling.virtual_device_key(dev)
            self._set_condition(cond_id, rebuild=True, **payload)

        device_box.currentIndexChanged.connect(_device_changed)
        form.addRow("Device", device_box)
        listen = Buttons.getListenWidget(
            label="Listen...",
            tooltip="Assign from the next physical or virtual button press",
            callback=lambda cid=cond_id: self._listen(cid),
        )
        form.addRow("", listen)
        device = _device_from_combo(device_box, kind)
        id_box = QDataComboBox()
        id_box.addItem("(none)", 0)
        try:
            current_id = int(cond.get("input_id") or 0)
        except TypeError, ValueError:
            current_id = 0
        found = current_id <= 0
        if found:
            id_box.setCurrentIndex(0)
        for button_id, label in _button_choices(device):
            id_box.addItem(label, button_id)
            if int(button_id) == current_id:
                id_box.setCurrentIndex(id_box.count() - 1)
                found = True
        if not found:
            id_box.addItem(f"Button {current_id}", current_id)
            id_box.setCurrentIndex(id_box.count() - 1)
        id_box.currentIndexChanged.connect(
            lambda _i, cid=cond_id, combo=id_box: self._set_condition(
                cid, input_id=int(combo.currentData() if combo.currentData() is not None else 0)
            )
        )
        form.addRow("Button", id_box)

    def _listen(self, cond_id: str) -> None:
        def _captured(event):
            if not self._is_alive():
                return
            gremlin.util.InvokeUiMethod(self._listen_done, cond_id, event)

        previous = self._listen_dialog
        if previous is not None:
            try:
                if Shiboken.isValid(previous):
                    previous.close()
            except Exception:
                pass
            self._listen_dialog = None
        listener = InputListenerWidget([InputType.JoystickButton], callback=_captured, parent=self)
        self._listen_dialog = listener
        listener.show()

    def _listen_done(self, cond_id: str, event) -> None:
        if not self._is_alive():
            return
        if getattr(event, "event_type", None) != InputType.JoystickButton:
            return
        device = gremlin.joystick_handling.getDevice(event.device_guid, show_error=False)
        virtual = bool(getattr(device, "is_virtual", False))
        self._set_condition(
            cond_id,
            rebuild=True,
            kind="vjoy" if virtual else "physical",
            device_guid=str(event.device_guid),
            device_name=device.name if device else str(event.device_guid),
            vjoy_id=int(getattr(device, "vjoy_id", 0) or 0),
            input_id=int(event.identifier),
        )


def _vjoy_output_devices() -> list:
    devices = [
        device
        for device in gremlin.joystick_handling.virtual_output_devices(connected_only=False)
        if device is not None and not device.disabled and device.axis_count > 0
    ]
    return sorted(devices, key=lambda device: (device.name, str(device.device_guid)))


def _vjoy_device_label(device) -> str:
    name = device.name or "Virtual output"
    return name if device.connected else f"{name} (disconnected)"


def _vjoy_axis_ids(device) -> list[int]:
    ids = []
    count = int(getattr(device, "axis_count", 0) or 0)
    for index in range(count):
        try:
            axis_id = int(device.axis_sequence_to_input_id(index))
        except Exception:
            axis_id = index + 1
        if axis_id > 0 and axis_id not in ids:
            ids.append(axis_id)
    return ids or list(range(1, count + 1))


def _vjoy_axis_label(device, axis_id: int) -> str:
    try:
        if device is not None:
            return device.get_axis_name(int(axis_id))
    except Exception:
        pass
    return f"Axis {gremlin.joystick_handling.get_axis_name(int(axis_id))}"


def _output_target_label(vjoy_id, axis_id: int) -> str:
    device = gremlin.joystick_handling.get_virtual_device(vjoy_id)
    axis = _vjoy_axis_label(device, axis_id)
    if device is not None:
        return f"{_vjoy_device_label(device)} {axis}"
    return f"Virtual output {vjoy_id} {axis}"


_NODE_SECTION = {
    "input": "Input",
    "merge": "Merge",
    "curve": "Curve",
    "limiter": "Limiter",
    "deadzone": "Deadzone",
    "override": "Override",
    "laglead": "Lag-lead",
    "output": "Output",
}


class AfcsSelectionPane(QtWidgets.QWidget):
    """Name and type list for the nodes on the current flight mode, same layout as the overlay pane."""

    def __init__(self, designer, parent=None):
        super().__init__(parent)
        self._designer = designer
        self._syncing = False
        self._sort = "name"
        self.setMinimumWidth(200)
        self.setMaximumWidth(280)

        root = QtWidgets.QVBoxLayout(self)
        root.setContentsMargins(4, 4, 4, 4)
        root.setSpacing(6)
        title = QtWidgets.QLabel("Selection pane")
        title.setStyleSheet("font-weight: bold;")
        root.addWidget(title)

        sort_row = QtWidgets.QHBoxLayout()
        sort_row.addWidget(QtWidgets.QLabel("Sort"))
        self._sort_box = QDataRadioButtonGroup(
            [("Name", "name"), ("Type", "type")],
            value="name",
            callback=self._on_sort,
        )
        if self._sort_box.layout() is not None:
            self._sort_box.layout().setContentsMargins(0, 0, 0, 0)
        sort_row.addWidget(self._sort_box, 1)
        root.addLayout(sort_row)

        self._tree = QtWidgets.QTreeWidget()
        self._tree.setHeaderLabels(["Name", "Type"])
        self._tree.setRootIsDecorated(False)
        self._tree.setUniformRowHeights(True)
        self._tree.setSelectionMode(QtWidgets.QAbstractItemView.ExtendedSelection)
        self._tree.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectRows)
        header = self._tree.header()
        header.setStretchLastSection(True)
        header.setSectionResizeMode(0, QtWidgets.QHeaderView.Stretch)
        header.setSectionResizeMode(1, QtWidgets.QHeaderView.ResizeToContents)
        self._tree.itemSelectionChanged.connect(self._on_tree_selection)
        self._tree.setContextMenuPolicy(QtCore.Qt.CustomContextMenu)
        self._tree.customContextMenuRequested.connect(self._on_context_menu)
        self._tree.setToolTip("Click a node to select it on the canvas. Shift or Ctrl click to select several.")
        root.addWidget(self._tree, 1)

    def refresh(self) -> None:
        designer = self._designer
        if designer is None or self._syncing:
            return
        nodes = designer._graph_nodes()

        def sort_key(node):
            name = str(node.name() or "").casefold()
            kind = _NODE_SECTION.get(kind_for_node(node), kind_for_node(node)).casefold()
            if self._sort == "type":
                return (kind, name)
            return (name, kind)

        ordered = sorted(nodes, key=sort_key)
        selected_ids = {node.id for node in designer._canvas_selected_nodes()}
        self._syncing = True
        try:
            self._tree.clear()
            for node in ordered:
                kind = kind_for_node(node)
                row = QtWidgets.QTreeWidgetItem([node.name(), _NODE_SECTION.get(kind, kind)])
                row.setData(0, QtCore.Qt.ItemDataRole.UserRole, node.id)
                self._tree.addTopLevelItem(row)
                if node.id in selected_ids:
                    row.setSelected(True)
        finally:
            self._syncing = False

    def _on_sort(self, value=None) -> None:
        if value is None:
            value = getattr(self._sort_box, "_value", None) or "name"
        self._sort = str(value or "name")
        self.refresh()

    def _on_tree_selection(self) -> None:
        if self._syncing:
            return
        designer = self._designer
        if designer is None or designer._graph is None:
            return
        ids = []
        for row in self._tree.selectedItems():
            node_id = row.data(0, QtCore.Qt.ItemDataRole.UserRole)
            if node_id:
                ids.append(node_id)
        nodes = []
        for node_id in ids:
            node = designer._graph.get_node_by_id(node_id)
            if node is not None and hasattr(node, "AFCS_KIND"):
                nodes.append(node)
        designer._apply_pane_selection(nodes)

    def _on_context_menu(self, pos: QtCore.QPoint) -> None:
        designer = self._designer
        if designer is None:
            return
        menu = QtWidgets.QMenu(self)
        menu.addAction("Copy", designer._copy_selected_nodes)
        menu.addAction("Delete", designer._delete_selected_nodes)
        menu.exec(self._tree.viewport().mapToGlobal(pos))


class AfcsDesignerWidget(QtWidgets.QWidget):
    def __init__(self, manager, parent=None):
        super().__init__(parent)
        self.manager = manager
        self.document: AfcsDocument = manager.document
        self._loading = False
        self._graph = None
        self._cleaned = False
        self._snapping = False
        self._segment_focus = None
        self._segment_gen = 0
        self._segment_suspend = False

        root = QtWidgets.QVBoxLayout(self)
        root.setContentsMargins(8, 8, 8, 8)
        root.addWidget(self._toolbar())
        root.addWidget(self._mode_bar())

        top = QtWidgets.QSplitter(QtCore.Qt.Horizontal)
        root.addWidget(top, 1)
        top.addWidget(self._node_palette())

        center = QtWidgets.QWidget()
        center_layout = QtWidgets.QVBoxLayout(center)
        center_layout.setContentsMargins(0, 0, 0, 0)
        center_layout.setSpacing(6)
        self._action_banner = ActionBanner(center)
        self._action_banner.hide_requested.connect(lambda: self._set_hints_visible(False))
        center_layout.addWidget(self._action_banner)
        self._set_hints_visible(_afcs_hints_visible(), persist=False)
        if NodeGraph is None:
            missing = QtWidgets.QLabel("OdenGraphQt is not available. Install OdenGraphQt>=0.7.4 into the GEX venv.")
            missing.setWordWrap(True)
            center_layout.addWidget(missing, 1)
        else:
            self._graph = NodeGraph(parent=self)
            self._graph.register_nodes(list(AFCS_NODE_CLASSES))
            self._graph._afcs_node_created = self._on_graph_changed
            self._graph._afcs_property_changed = self._on_property_changed
            self._graph._afcs_snap_enabled = self._snap_enabled
            self._graph._afcs_nodes_moved = self._capture_graph
            self._graph._afcs_zoom_changed = self._sync_zoom_label
            self._graph.nodes_deleted.connect(self._on_graph_changed)
            self._graph.port_connected.connect(self._on_graph_changed)
            self._graph.port_disconnected.connect(self._on_graph_changed)
            self._graph.node_double_clicked.connect(self._on_double_click)
            self._graph.node_selected.connect(self._on_node_selected)
            self._graph.node_selection_changed.connect(self._on_selection_changed)
            self._bind_edit_actions()
            self._bind_undo_buttons()
            center_layout.addWidget(self._graph.widget, 1)
        top.addWidget(center)

        self._splitter = top
        self._selection_pane = AfcsSelectionPane(self)
        top.addWidget(self._selection_pane)
        top.addWidget(self._inspector_panel())
        top.setStretchFactor(0, 0)
        top.setStretchFactor(1, 1)
        top.setStretchFactor(2, 0)
        top.setStretchFactor(3, 0)
        top.setCollapsible(0, False)
        top.setCollapsible(1, False)
        top.setCollapsible(2, False)
        top.setCollapsible(3, False)
        self._set_pane_visible(_afcs_pane_visible(), persist=False)

        self._meter_timer = QtCore.QTimer(self)
        self._meter_timer.setInterval(50)
        self._meter_timer.timeout.connect(self._refresh_meters)

        self._reload_modes()
        self._load_graph()
        self._refresh_action_banner()

    def showEvent(self, event):
        super().showEvent(event)
        QtCore.QTimer.singleShot(0, self._maybe_show_intro)
        if gremlin.shared_state.is_running:
            self.resume_live()
            return
        self.manager.runtime.start_preview()
        self.resume_live()

    def hideEvent(self, event):
        self.pause_live()
        try:
            self.manager.runtime.pause_preview()
        except Exception:
            pass
        super().hideEvent(event)

    def pause_live(self) -> None:
        try:
            self._meter_timer.stop()
        except Exception:
            pass

    def resume_live(self) -> None:
        if getattr(self, "_cleaned", False) or not self.isVisible():
            return
        try:
            self._meter_timer.start()
            self._refresh_meters()
        except Exception:
            pass

    def _set_hints_visible(self, visible: bool, persist: bool = True) -> None:
        banner = getattr(self, "_action_banner", None)
        if banner is not None and Shiboken.isValid(banner):
            banner.setVisible(bool(visible))
        box = getattr(self, "_hints_box", None)
        if box is not None and Shiboken.isValid(box) and box.isChecked() != bool(visible):
            with QtCore.QSignalBlocker(box):
                box.setChecked(bool(visible))
        if persist:
            _set_afcs_hints_visible(bool(visible))

    def _canvas_selected_nodes(self) -> list:
        if self._graph is None:
            return []
        try:
            return [
                node for node in (self._graph.selected_nodes() or []) if node is not None and hasattr(node, "AFCS_KIND")
            ]
        except Exception:
            return []

    def _refresh_selection_pane(self) -> None:
        pane = getattr(self, "_selection_pane", None)
        if pane is None or not Shiboken.isValid(pane):
            return
        pane.refresh()

    def _set_pane_visible(self, visible: bool, persist: bool = True) -> None:
        pane = getattr(self, "_selection_pane", None)
        splitter = getattr(self, "_splitter", None)
        if pane is not None and Shiboken.isValid(pane):
            if visible:
                pane.setMinimumWidth(200)
                pane.setMaximumWidth(280)
                pane.setVisible(True)
            else:
                pane.setMinimumWidth(0)
                pane.setMaximumWidth(0)
                pane.setVisible(False)
        if splitter is not None and Shiboken.isValid(splitter) and splitter.count() >= 4:
            splitter.setCollapsible(2, not bool(visible))
            sizes = splitter.sizes()
            pane_w = 220 if visible else 0
            if len(sizes) < 4 or sum(sizes) < 400:
                splitter.setSizes([240, 700, pane_w, 320])
            else:
                canvas = max(200, sizes[1] + sizes[2] - pane_w)
                splitter.setSizes([sizes[0], canvas, pane_w, sizes[3]])
        box = getattr(self, "_pane_box", None)
        if box is not None and Shiboken.isValid(box) and box.isChecked() != bool(visible):
            with QtCore.QSignalBlocker(box):
                box.setChecked(bool(visible))
        if persist:
            _set_afcs_pane_visible(bool(visible))

    def _apply_pane_selection(self, nodes: list) -> None:
        if self._graph is None:
            return
        chosen = {node.id for node in nodes}
        self._pane_sync = True
        try:
            for node in self._graph_nodes():
                node.set_selected(node.id in chosen)
        finally:
            self._pane_sync = False
        focus = nodes[0] if nodes else None
        self._segment_focus = focus
        self._rebuild_inspector(focus)
        self._apply_segment_visibility()
        self._refresh_action_banner()

    def _refresh_action_banner(self) -> None:
        banner = getattr(self, "_action_banner", None)
        if banner is None or not Shiboken.isValid(banner):
            return
        banner.set_content(*self._banner_content())

    def _banner_content(self) -> tuple[str, str]:
        selected = self._selected_afcs_nodes()
        if not selected:
            return "Canvas", (
                "<b>Mouse</b> — Click empty space to deselect. Hold the middle mouse button to pan. "
                "Ctrl+wheel zooms at the cursor. Drag a node to move it. "
                "Right-click empty space for Center, or Center and fit. Right-click a node to copy, paste, or delete.<br>"
                "<b>Keys</b> — Delete removes the selected node. Ctrl+C / Ctrl+V copy and paste. "
                "Ctrl+Z / Ctrl+Y undo and redo. The toolbar Undo, Redo, Zoom, and Fit do the same.<br>"
                "<b>Modes</b> — Each tab is a flight mode. Double-click a tab to rename. "
                "Right-click to add, duplicate, or delete. Drag a tab to reorder.<br>"
                "<b>Nodes</b> — Click a type to add it at the center of the view. "
                "List shows one button per row. Wrap flows them across the panel."
            )
        node = selected[0]
        kind = kind_for_node(node)
        label = _NODE_SECTION.get(kind, kind)
        title = node.name() if len(selected) == 1 else f"{len(selected)} nodes selected"
        if len(selected) == 1:
            title = f"{title} — {label}"
        help_text = inspector_help(
            kind, operation_from_label(node.get_property("operation")) if kind == "merge" else None
        )
        help_text = help_text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
        return title, (
            f"<b>This module</b> — {help_text}<br>"
            "<b>Mouse</b> — Drag to move. Middle button pans. Ctrl+wheel zooms. "
            "Double-click a curve or limiter node to edit its response.<br>"
            "<b>Keys</b> — Delete removes it. Ctrl+C / Ctrl+V copy and paste. Ctrl+Z / Ctrl+Y undo and redo."
        )

    def _maybe_show_intro(self) -> None:
        if not self.isVisible() or getattr(self, "_intro_open", False):
            return
        if gremlin.config.Configuration().visualHidden(_AFCS_INTRO_KEY):
            return
        self._intro_open = True
        box = QtWidgets.QMessageBox(self)
        box.setWindowTitle("AFCS")
        box.setIcon(QtWidgets.QMessageBox.Icon.Information)
        box.setText("AFCS is experimental.")
        box.setInformativeText(
            "AFCS is a graphical way to map axes.\n\n"
            "Map each axis with Map to AFCS before it can be used on an Input node.\n\n"
            "This is for axes only. Button integration will follow later."
        )
        again = QtWidgets.QCheckBox("Don't show this again", box)
        box.setCheckBox(again)
        box.setStandardButtons(QtWidgets.QMessageBox.StandardButton.Ok)
        box.exec()
        if again.isChecked():
            gremlin.config.Configuration().setVisualHidden(_AFCS_INTRO_KEY, True)
        self._intro_open = False

    @property
    def inputCount(self) -> int:
        return 0

    @property
    def inputWidgetCount(self) -> int:
        return 0

    def isLoaded(self) -> bool:
        return True

    def ensureLoaded(self):
        return None

    def refresh(self, emit=True, force=False, **kwargs):
        return None

    def refresh_ui(self):
        return None

    def _cleanup_ui(self, *_args):
        if getattr(self, "_cleaned", False):
            return
        self._cleaned = True
        try:
            self._meter_timer.stop()
        except Exception:
            pass
        if not gremlin.shared_state.is_running:
            try:
                # Tab rebuild is not a profile stop. Zeroing vJoy here acquires
                # the AFCS output devices while the UI is still creating them.
                self.manager.runtime.halt()
            except Exception:
                pass
        if getattr(self.manager, "designer", None) is self:
            self.manager.designer = None
        self._graph = None

    def _toolbar(self) -> QtWidgets.QWidget:
        bar = QtWidgets.QWidget()
        layout = QtWidgets.QHBoxLayout(bar)
        layout.setContentsMargins(0, 0, 0, 0)
        self._show_live_box = QtWidgets.QCheckBox("Show live values while profile is active")
        self._show_live_box.setChecked(bool(gremlin.config.Configuration().afcs_show_live_while_running))
        self._show_live_box.setToolTip(
            "When a profile is running, live meters stay off unless this is checked. They always show while the profile is stopped."
        )
        self._show_live_box.toggled.connect(self._on_show_live_toggled)
        self._snap_box = QtWidgets.QCheckBox("Snap to grid")
        self._snap_box.setChecked(bool(gremlin.config.Configuration().afcs_snap_to_grid))
        self._snap_box.setToolTip(
            "When checked, dragging a node snaps its top-left corner to the nearest canvas grid point."
        )
        self._snap_box.toggled.connect(self._on_snap_toggled)
        self._segment_box = QtWidgets.QCheckBox("Show selected segment only")
        self._segment_box.setChecked(bool(gremlin.config.Configuration().afcs_show_selected_segment_only))
        self._segment_box.setToolTip(
            "When checked, selecting a node keeps its signal path visible "
            "(upstream feeders and downstream consumers). Shift-click other nodes to add their paths too."
        )
        self._segment_box.toggled.connect(self._on_segment_toggled)
        self._hints_box = QtWidgets.QCheckBox("Hints")
        self._hints_box.setToolTip("Show or hide the hint banner above the canvas.")
        self._hints_box.setChecked(_afcs_hints_visible())
        self._hints_box.toggled.connect(self._set_hints_visible)
        self._pane_box = QtWidgets.QCheckBox("Selection pane")
        self._pane_box.setToolTip(
            "Show a list of nodes on this flight mode: name and type. Click a row to select it on the canvas."
        )
        self._pane_box.setChecked(_afcs_pane_visible())
        self._pane_box.toggled.connect(self._set_pane_visible)
        for box in (self._show_live_box, self._snap_box, self._segment_box, self._pane_box):
            layout.addWidget(box)
        self._undo_btn = QDataPushButton("Undo", clicked=self._undo_graph)
        self._redo_btn = QDataPushButton("Redo", clicked=self._redo_graph)
        self._undo_btn.setEnabled(False)
        self._redo_btn.setEnabled(False)
        layout.addWidget(self._undo_btn)
        layout.addWidget(self._redo_btn)
        layout.addStretch()
        layout.addWidget(self._hints_box)
        layout.addWidget(QtWidgets.QLabel("Zoom"))
        self._zoom_slider = QtWidgets.QSlider(QtCore.Qt.Horizontal)
        self._zoom_slider.setRange(25, 300)
        self._zoom_slider.setValue(100)
        self._zoom_slider.setFixedWidth(140)
        self._zoom_slider.setToolTip("Scale the canvas. Ctrl+wheel zooms at the cursor. Fit frames every node.")
        self._zoom_slider.valueChanged.connect(self._on_zoom_slider)
        self._zoom_value = QtWidgets.QLabel("100%")
        self._zoom_value.setMinimumWidth(44)
        fit = QDataPushButton(
            "Fit",
            tooltip="Zoom and center so every node is in view",
            clicked=self._on_zoom_fit,
            width=48,
        )
        layout.addWidget(self._zoom_slider)
        layout.addWidget(self._zoom_value)
        layout.addWidget(fit)
        self._zoom_guard = False
        return bar

    def _mode_bar(self) -> QtWidgets.QWidget:
        self._mode_tabs = QTabHeader()
        self._mode_tabs.setContentsMargins(0, 0, 0, 0)
        self._mode_tabs.setMovable(True)
        self._mode_tabs.setUsesScrollButtons(True)
        self._mode_tabs.setObjectName("afcs_modes")
        self._mode_tabs.setStyleSheet(Color().cssTab())
        self._mode_tabs.setToolTip(
            "Each tab is a flight mode. Double-click to rename. Right-click to add, duplicate, or delete. Drag to reorder."
        )
        self._mode_tabs.currentChanged.connect(self._on_mode_tab)
        self._mode_tabs.tabBarDoubleClicked.connect(self._rename_mode_tab)
        self._mode_tabs.tabContextMenu.connect(self._mode_context_menu)
        self._mode_tabs.tabMoveCompleted.connect(self._on_mode_tab_moved)
        add = Buttons.getAddWidget(
            label=None,
            tooltip="Add flight mode",
            callback=lambda _data=None: self._add_mode(),
        )
        add.setFixedSize(24, 24)
        row = getHContainer([add, self._mode_tabs], widget_only=True)
        row.setContentsMargins(0, 0, 0, 0)
        row.setMaximumHeight(30)
        return row

    def _node_palette(self) -> QtWidgets.QWidget:
        panel = QtWidgets.QWidget()
        layout = QtWidgets.QVBoxLayout(panel)
        layout.setContentsMargins(6, 6, 6, 6)
        layout.setSpacing(6)
        view_row = QtWidgets.QWidget()
        view_layout = QtWidgets.QHBoxLayout(view_row)
        view_layout.setContentsMargins(0, 0, 0, 0)
        view_layout.setSpacing(8)
        view_layout.addWidget(QtWidgets.QLabel("Nodes"))
        self._node_palette_view = "list" if _palette_view_mode() == "list" else "wrap"
        view_toggle = QDataRadioButtonGroup(
            [
                ("List", "list", "One button per row."),
                ("Wrap", "wrap", "Wrap buttons to the panel width."),
            ],
            value=self._node_palette_view,
            callback=self._on_node_palette_view,
        )
        view_layout.addWidget(view_toggle)
        view_layout.addStretch(1)
        layout.addWidget(view_row)
        layout.addWidget(QHorizontalLine())
        self._node_palette_host = QtWidgets.QWidget()
        self._node_palette_layout = QtWidgets.QVBoxLayout(self._node_palette_host)
        self._node_palette_layout.setContentsMargins(0, 0, 0, 0)
        self._node_palette_layout.setSpacing(6)
        layout.addWidget(self._node_palette_host)
        self._rebuild_node_palette()
        layout.addStretch()
        panel.setStyleSheet(f"QWidget {{ background: {Color().actionBackgroundColor()}; }}")
        scroll = QtWidgets.QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarAlwaysOff)
        scroll.setWidget(panel)
        scroll.setMinimumWidth(220)
        scroll.setMaximumWidth(320)
        return scroll

    def _node_kind_button(self, kind: str, label: str) -> QDataPushButton:
        button = QDataPushButton(label, tooltip=f"Add a {label} node at the center of the view.")
        button.clicked.connect(lambda _=False, k=kind: self._add_node(k))
        return button

    def _on_node_palette_view(self, mode: str) -> None:
        self._node_palette_view = "list" if mode == "list" else "wrap"
        _set_palette_view_mode(self._node_palette_view)
        self._rebuild_node_palette()

    def _rebuild_node_palette(self) -> None:
        layout = getattr(self, "_node_palette_layout", None)
        if layout is None:
            return
        while layout.count():
            item = layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                gremlin.util.delete_widget(widget)
            child = item.layout()
            if child is not None:
                gremlin.util.clear_layout(child)
        kinds = (
            ("input", "Input"),
            ("merge", "Merge"),
            ("curve", "Curve"),
            ("limiter", "Limiter"),
            ("deadzone", "Deadzone"),
            ("override", "Override"),
            ("laglead", "Lag-lead"),
            ("output", "Output"),
        )
        wrap = getattr(self, "_node_palette_view", _palette_view_mode()) != "list"
        if wrap:
            host, flow = getFlowContainer()
            for kind, label in kinds:
                flow.addWidget(self._node_kind_button(kind, label))
            layout.addWidget(host)
        else:
            for kind, label in kinds:
                layout.addWidget(self._node_kind_button(kind, label))

    def _inspector_panel(self) -> QtWidgets.QWidget:
        panel = QtWidgets.QWidget()
        panel.setMinimumWidth(280)
        layout = QtWidgets.QVBoxLayout(panel)
        layout.setContentsMargins(8, 8, 8, 8)
        layout.setSpacing(4)
        self._collapsible_sections = []
        self._section_collapsed = {}
        layout.addWidget(make_section_toolbar(panel, self._expand_all_sections, self._collapse_all_sections))
        scroll = QtWidgets.QScrollArea()
        scroll.setWidgetResizable(True)
        host = QtWidgets.QWidget()
        host_layout = QtWidgets.QVBoxLayout(host)
        host_layout.setContentsMargins(0, 0, 0, 0)
        host_layout.setSpacing(0)
        self._activation = ActivationBindingWidget()
        self._activation.changed.connect(self._on_activation)
        activation = CollapsibleSection("Activation", expanded=True, parent=host)
        activation.form().setLabelAlignment(QtCore.Qt.AlignLeft | QtCore.Qt.AlignVCenter)
        activation.form().setFormAlignment(QtCore.Qt.AlignLeft | QtCore.Qt.AlignTop)
        activation.form().addRow(self._activation)
        activation.toggled.connect(lambda on: self._section_collapsed.__setitem__("Activation", not bool(on)))
        self._activation_section = activation
        self._collapsible_sections.append(activation)
        host_layout.addWidget(activation)
        self._inspector_sections_host = QtWidgets.QWidget(host)
        self._inspector_sections = QtWidgets.QVBoxLayout(self._inspector_sections_host)
        self._inspector_sections.setContentsMargins(0, 0, 0, 0)
        self._inspector_sections.setSpacing(0)
        host_layout.addWidget(self._inspector_sections_host)
        host_layout.addStretch()
        scroll.setWidget(host)
        layout.addWidget(scroll, 1)
        self._inspector_form = None
        return panel

    def _section(self, title: str) -> QtWidgets.QFormLayout:
        expanded = not bool(self._section_collapsed.get(title, False))
        section = CollapsibleSection(title, expanded=expanded, parent=self._inspector_sections_host)
        section.toggled.connect(lambda on, name=title: self._section_collapsed.__setitem__(name, not bool(on)))
        self._collapsible_sections.append(section)
        self._inspector_sections.addWidget(section)
        form = section.form()
        form.setLabelAlignment(QtCore.Qt.AlignLeft | QtCore.Qt.AlignVCenter)
        form.setFormAlignment(QtCore.Qt.AlignLeft | QtCore.Qt.AlignTop)
        return form

    def _expand_all_sections(self) -> None:
        for section in list(self._collapsible_sections):
            try:
                section.set_expanded(True)
                self._section_collapsed[section.title()] = False
            except RuntimeError:
                continue

    def _collapse_all_sections(self) -> None:
        for section in list(self._collapsible_sections):
            try:
                section.set_expanded(False)
                self._section_collapsed[section.title()] = True
            except RuntimeError:
                continue

    def _on_zoom_slider(self, value: int) -> None:
        if getattr(self, "_zoom_guard", False) or self._graph is None:
            return
        self._graph.set_zoom(value / 100.0 - 1.0)
        self._zoom_value.setText(f"{int(value)}%")

    def _on_zoom_fit(self) -> None:
        self._fit_view_to_nodes()
        self._sync_zoom_label()

    def _bind_undo_buttons(self) -> None:
        stack = self._graph.undo_stack()
        stack.canUndoChanged.connect(self._undo_btn.setEnabled)
        stack.canRedoChanged.connect(self._redo_btn.setEnabled)
        self._undo_btn.setEnabled(stack.canUndo())
        self._redo_btn.setEnabled(stack.canRedo())

    def _undo_graph(self) -> None:
        self._step_graph_history(undo=True)

    def _redo_graph(self) -> None:
        self._step_graph_history(undo=False)

    def _step_graph_history(self, undo: bool) -> None:
        if self._graph is None:
            return
        stack = self._graph.undo_stack()
        if undo:
            stack.undo()
        else:
            stack.redo()
        self._capture_graph()
        self.document.save_later()
        selected = self._selected_afcs_nodes()
        self._rebuild_inspector(selected[0] if selected else None)

    def _sync_zoom_label(self) -> None:
        slider = getattr(self, "_zoom_slider", None)
        label = getattr(self, "_zoom_value", None)
        if self._graph is None or slider is None or label is None:
            return
        viewer = self._graph.viewer()
        if viewer is None:
            return
        percent = int(round((float(viewer.get_zoom()) + 1.0) * 100))
        percent = max(slider.minimum(), min(slider.maximum(), percent))
        self._zoom_guard = True
        try:
            if slider.value() != percent:
                slider.setValue(percent)
            label.setText(f"{percent}%")
        finally:
            self._zoom_guard = False

    def reload(self) -> None:
        if gremlin.shared_state.is_running:
            return
        self._reload_modes()
        self._load_graph()

    def _current_mode_id(self) -> str | None:
        tabs = getattr(self, "_mode_tabs", None)
        if tabs is None:
            mode = self.document.active_mode()
            return mode["id"] if mode else None
        mode_id = tabs.tabData(tabs.currentIndex())
        if mode_id:
            return str(mode_id)
        mode = self.document.active_mode()
        return mode["id"] if mode else None

    def _reload_modes(self) -> None:
        tabs = self._mode_tabs
        if getattr(tabs, "moveInProgress", False):
            return
        active = self.document.data.get("active_mode_id")
        with QtCore.QSignalBlocker(tabs):
            while tabs.count():
                tabs.removeTab(0)
            selected = 0
            for index, mode in enumerate(self.document.modes()):
                tabs.addTab(str(mode["name"]))
                tabs.setTabData(index, mode["id"])
                if mode["id"] == active:
                    selected = index
            if tabs.count():
                tabs.setCurrentIndex(selected)
        mode = self.document.active_mode()
        if mode:
            self._activation.set_binding(mode.get("activation"))

    def _on_mode_tab(self, index: int) -> None:
        # moveInProgress is also true for a plain click, because the mouse is still down
        # when currentChanged fires. Only a real tab drag should skip the reload.
        if index < 0 or getattr(self._mode_tabs, "_move_in_progress", False):
            return
        mode_id = self._mode_tabs.tabData(index)
        if not mode_id:
            return
        mode_id = str(mode_id)
        previous = self.document.data.get("active_mode_id")
        self._segment_suspend = True
        self._segment_gen = getattr(self, "_segment_gen", 0) + 1
        self._segment_focus = None
        try:
            if self._graph is not None and previous and previous != mode_id:
                # Must fully unhide before clear_session or pipes/nodes can leak into the next mode.
                self._force_all_nodes_visible()
                self._capture_graph(previous)
            self.document.set_active_mode(mode_id)
            mode = self.document.mode_by_id(mode_id)
            if mode:
                self._activation.set_binding(mode.get("activation"))
            self._load_graph()
            self._rebuild_inspector(None)
        finally:
            self._segment_suspend = False
            self._segment_gen = getattr(self, "_segment_gen", 0) + 1
            self._segment_focus = None
            self._apply_segment_visibility()

    def _add_mode(self) -> None:
        if self._graph is not None:
            self._capture_graph()
        self.document.add_mode()
        self._reload_modes()
        self._load_graph()

    def _duplicate_mode(self) -> None:
        mode_id = self._current_mode_id()
        if not mode_id:
            return
        if self._graph is not None:
            self._capture_graph(mode_id)
        if self.document.duplicate_mode(mode_id) is None:
            return
        self._reload_modes()
        self._load_graph()
        self._rebuild_inspector(None)
        self.document.save_later()

    def _on_mode_tab_moved(self, _from_index: int, _to_index: int) -> None:
        order = []
        for index in range(self._mode_tabs.count()):
            mode_id = self._mode_tabs.tabData(index)
            if mode_id:
                order.append(str(mode_id))
        if order:
            self.document.reorder_modes(order)
            self.document.save_later()
        current = self._mode_tabs.tabData(self._mode_tabs.currentIndex())
        if current and str(current) != str(self.document.data.get("active_mode_id") or ""):
            self._on_mode_tab(self._mode_tabs.currentIndex())

    def _mode_context_menu(self, index: int) -> None:
        if index < 0:
            return
        self._mode_tabs.setCurrentIndex(index)
        menu = QtWidgets.QMenu(self)
        menu.addAction("Add flight mode", self._add_mode)
        menu.addAction("Rename", lambda i=index: self._rename_mode_tab(i))
        menu.addAction("Duplicate", self._duplicate_mode)
        delete_action = menu.addAction("Delete", self._delete_mode)
        delete_action.setEnabled(len(self.document.modes()) > 1)
        menu.exec(QtGui.QCursor.pos())

    def _rename_mode_tab(self, index: int) -> None:
        if index < 0:
            return
        self._mode_tabs.setCurrentIndex(index)
        self._rename_mode()

    def _rename_mode(self) -> None:
        mode_id = self._current_mode_id()
        mode = self.document.mode_by_id(mode_id) if mode_id else None
        if mode is None:
            return
        name, ok = QtWidgets.QInputDialog.getText(self, "Rename flight mode", "Name", text=mode["name"])
        if ok:
            self.document.rename_mode(mode_id, name)
            self._reload_modes()

    def _delete_mode(self) -> None:
        mode_id = self._current_mode_id()
        if not mode_id or len(self.document.modes()) <= 1:
            return
        self.document.remove_mode(mode_id)
        self._reload_modes()
        self._load_graph()

    def _on_activation(self, binding: dict) -> None:
        mode_id = self._current_mode_id()
        if mode_id:
            self.document.set_mode_activation(mode_id, binding)
            self.document.save_later()

    def _add_node(self, kind: str) -> None:
        if self._graph is None:
            return
        mode_id = self._current_mode_id()
        mode = self.document.mode_by_id(mode_id) if mode_id else None
        if mode is None:
            return
        x, y = self._view_center_xy()
        spec = default_node(kind, x=x, y=y)
        if kind == "output":
            vjoy_id, axis_id = self._next_output_target(mode)
            spec["props"]["vjoy_id"] = vjoy_id
            spec["props"]["axis_id"] = axis_id
            spec["name"] = _output_target_label(vjoy_id, axis_id)
        node_type = KIND_TO_TYPE[kind]
        graph_node = self._graph.create_node(node_type, name=spec["name"], pos=[spec["x"], spec["y"]], selected=True)
        self._apply_spec(graph_node, spec)
        self._move_node_to_view_center(graph_node)
        self._capture_graph()
        self.document.save_later()
        self._rebuild_inspector(graph_node)

    def _bind_edit_actions(self) -> None:
        if self._graph is None:
            return
        try:
            graph_menu = self._graph.get_context_menu("graph")
            if graph_menu is not None:
                graph_menu.add_command("Center", self._on_menu_center_view)
                graph_menu.add_command("Center and fit", self._on_menu_center_fit)
                graph_menu.add_separator()
                graph_menu.add_command("Copy", self._on_menu_copy)
                graph_menu.add_command("Paste", self._on_menu_paste)
                graph_menu.add_command("Delete selected", self._on_menu_delete)
            nodes_menu = self._graph.get_context_menu("nodes")
            if nodes_menu is not None:
                for cls in AFCS_NODE_CLASSES:
                    nodes_menu.add_command("Copy", self._on_menu_copy, node_class=cls)
                    nodes_menu.add_command("Paste", self._on_menu_paste, node_class=cls)
                    nodes_menu.add_command("Delete", self._on_menu_delete_node, node_class=cls)
        except Exception as err:
            syslog.warning(f"AFCS: node edit menu failed: {err}")
        shortcuts = (
            (QtGui.QKeySequence.Delete, self._delete_selected_nodes),
            (QtGui.QKeySequence(QtCore.Qt.Key_Backspace), self._delete_selected_nodes),
            (QtGui.QKeySequence.Copy, self._copy_selected_nodes),
            (QtGui.QKeySequence.Paste, self._paste_nodes),
            (QtGui.QKeySequence.Cut, self._cut_selected_nodes),
        )
        for key, callback in shortcuts:
            shortcut = QtGui.QShortcut(key, self._graph.widget)
            shortcut.setContext(QtCore.Qt.WidgetWithChildrenShortcut)
            shortcut.activated.connect(callback)

    def _view_center_xy(self) -> tuple[float, float]:
        viewer = self._graph.viewer() if self._graph is not None else None
        if viewer is None:
            return 80.0, 80.0
        center = viewer.scene_center()
        return float(center[0]), float(center[1])

    def _move_node_to_view_center(self, graph_node) -> None:
        """Put the node's body on the middle of the visible canvas."""
        cx, cy = self._view_center_xy()
        view = getattr(graph_node, "view", None)
        width = float(getattr(view, "width", 0) or 0)
        height = float(getattr(view, "height", 0) or 0)
        x = cx - width / 2.0
        y = cy - height / 2.0
        if self._snap_enabled():
            x, y = _snap_xy(x, y)
        graph_node.set_property("pos", [x, y], push_undo=False)
        self._stamp_added_node_pos(x, y)

    def _stamp_added_node_pos(self, x: float, y: float) -> None:
        """Keep undo/redo of the new node at the centered position."""
        stack = self._graph.undo_stack() if self._graph is not None else None
        if stack is None:
            return
        for command_index in range(stack.count() - 1, max(-1, stack.count() - 8), -1):
            if self._stamp_added_command(stack.command(command_index), x, y):
                return

    def _stamp_added_command(self, command, x: float, y: float) -> bool:
        if command is None:
            return False
        if command.__class__.__name__ == "NodeAddedCmd":
            command.pos = [x, y]
            return True
        for index in range(command.childCount()):
            if self._stamp_added_command(command.child(index), x, y):
                return True
        return False

    def _center_view_on_cursor(self) -> None:
        """Pan so the right-click point is the middle of the view. Zoom stays."""
        viewer = self._graph.viewer() if self._graph is not None else None
        if viewer is None:
            return
        point = viewer.scene_cursor_pos()
        rect = QtCore.QRectF(viewer._scene_range)
        rect.translate(point - rect.center())
        viewer._scene_range = rect
        viewer._update_scene()

    def _fit_view_to_nodes(self) -> None:
        """Zoom and pan so every node is inside the view."""
        viewer = self._graph.viewer() if self._graph is not None else None
        if viewer is None:
            return
        nodes = viewer.all_nodes() or []
        if not nodes:
            return
        rect = viewer._combined_rect(nodes)
        if rect.isNull():
            return
        pad_x = max(48.0, rect.width() * 0.08)
        pad_y = max(48.0, rect.height() * 0.08)
        rect = rect.adjusted(-pad_x, -pad_y, pad_x, pad_y)
        viewer._scene_range = rect
        viewer._update_scene()

    def _on_menu_center_view(self, _graph=None) -> None:
        self._center_view_on_cursor()

    def _on_menu_center_fit(self, _graph=None) -> None:
        self._fit_view_to_nodes()

    def _on_menu_delete(self, _graph=None) -> None:
        self._delete_selected_nodes()

    def _on_menu_delete_node(self, _graph=None, node=None) -> None:
        if node is not None:
            self._delete_nodes([node])
            return
        self._delete_selected_nodes()

    def _on_menu_copy(self, _graph=None, node=None) -> None:
        self._copy_selected_nodes(fallback=node)

    def _on_menu_paste(self, _graph=None, node=None) -> None:
        self._paste_nodes()

    def _selected_afcs_nodes(self, fallback=None) -> list:
        if self._graph is None:
            return []
        try:
            selected = [
                node for node in (self._graph.selected_nodes() or []) if node is not None and hasattr(node, "AFCS_KIND")
            ]
        except Exception:
            selected = []
        if selected:
            return selected
        focus = getattr(self, "_segment_focus", None)
        if focus is not None and hasattr(focus, "AFCS_KIND"):
            return [focus]
        if fallback is not None and hasattr(fallback, "AFCS_KIND"):
            return [fallback]
        return []

    def _copy_selected_nodes(self, *_args, fallback=None) -> None:
        global _NODE_CLIPBOARD
        nodes = self._selected_afcs_nodes(fallback)
        if not nodes:
            return
        specs, connections = self._serialize_graph_nodes(nodes)
        if not specs:
            return
        _NODE_CLIPBOARD = {"nodes": specs, "connections": connections}

    def _cut_selected_nodes(self, *_args) -> None:
        self._copy_selected_nodes()
        self._delete_selected_nodes()

    def _paste_nodes(self, *_args) -> None:
        clip = _NODE_CLIPBOARD
        if self._graph is None or not clip or not clip.get("nodes"):
            return
        mode_id = self._current_mode_id()
        mode = self.document.mode_by_id(mode_id) if mode_id else None
        if mode is None:
            return
        used = self._vjoy_output_used(mode)
        created = {}
        offset = 48.0
        self._loading = True
        try:
            for spec in clip["nodes"]:
                kind = spec.get("kind")
                node_type = KIND_TO_TYPE.get(kind)
                if not node_type:
                    continue
                new_spec = copy.deepcopy(spec)
                new_spec["id"] = str(uuid.uuid4())
                x = float(spec.get("x") or 0) + offset
                y = float(spec.get("y") or 0) + offset
                if self._snap_enabled():
                    x, y = _snap_xy(x, y)
                new_spec["x"] = x
                new_spec["y"] = y
                if kind == "output":
                    props = new_spec.setdefault("props", {})
                    try:
                        vid = gremlin.joystick_handling.parse_virtual_device_key(props.get("vjoy_id") or 1)
                        aid = int(props.get("axis_id") or 1)
                    except TypeError, ValueError:
                        vid, aid = 1, 1
                    original_label = _output_target_label(vid, aid)
                    if (vid, aid) in used:
                        vid, aid = self._next_free_output(used)
                        props["vjoy_id"] = vid
                        props["axis_id"] = aid
                        if not spec.get("name") or spec.get("name") in ("Output", original_label):
                            new_spec["name"] = _output_target_label(vid, aid)
                    used.add((vid, aid))
                graph_node = self._graph.create_node(
                    node_type,
                    name=new_spec.get("name") or kind,
                    pos=[new_spec["x"], new_spec["y"]],
                    selected=False,
                    push_undo=False,
                )
                self._apply_spec(graph_node, new_spec)
                created[spec["id"]] = graph_node
            for conn in clip.get("connections") or []:
                src = created.get(conn.get("from"))
                dst = created.get(conn.get("to"))
                if src is None or dst is None:
                    continue
                out_port = src.get_output(conn.get("from_port") or "out")
                in_port = _input_port(dst, conn.get("to_port") or "in")
                if out_port is None or in_port is None:
                    continue
                try:
                    in_port.connect_to(out_port, push_undo=False, emit_signal=False)
                except Exception:
                    pass
            self._graph.clear_selection()
            for graph_node in created.values():
                try:
                    graph_node.set_selected(True)
                except Exception:
                    pass
        finally:
            self._loading = False
        if not created:
            return
        self._capture_graph()
        self.document.save_later()
        self._rebuild_inspector(next(reversed(list(created.values()))))

    def _delete_selected_nodes(self, *_args) -> None:
        if self._graph is None:
            return
        self._delete_nodes(self._graph.selected_nodes())

    def _delete_nodes(self, nodes) -> None:
        if self._graph is None or not nodes:
            return
        to_remove = [node for node in nodes if node is not None and hasattr(node, "AFCS_KIND")]
        if not to_remove:
            return
        try:
            self._graph.delete_nodes(to_remove)
        except Exception as err:
            syslog.warning(f"AFCS: delete node failed: {err}")
            return
        self._capture_graph()
        self._rebuild_inspector(None)

    def _assign_spec_property(self, graph_node, name, value) -> None:
        """Write a loaded field onto the node model.

        Profile load must not go through the undo command. That command drops
        custom fields it does not recognise, and a later graph capture then
        saves the blanks back over the profile.
        """
        model = graph_node.model
        if name not in model.properties and name not in model.custom_properties:
            return
        if graph_node.get_property(name) != value:
            model.set_property(name, value)
        self._sync_node_widget(graph_node, name, value)

    def _sync_node_widget(self, graph_node, name, value) -> None:
        """Show a loaded value on the node itself.

        The merge Op menu is its own combo. Writing the model leaves that
        combo on its default, Add, while the inspector reads the real mode.
        """
        view = getattr(graph_node, "view", None)
        widgets = getattr(view, "widgets", None)
        if not widgets or name not in widgets.keys():
            return
        widget = widgets[name]
        try:
            if widget.get_value() == value:
                return
        except Exception:
            return
        custom = widget.get_custom_widget() if hasattr(widget, "get_custom_widget") else None
        try:
            if custom is not None:
                with QtCore.QSignalBlocker(custom):
                    widget.set_value(value)
            else:
                widget.set_value(value)
        except Exception:
            return

    def _apply_spec(self, graph_node, spec: dict) -> None:
        if graph_node is None:
            return
        props = spec.get("props") or {}
        self._assign_spec_property(graph_node, "afcs_id", spec["id"])
        graph_node.set_name(spec.get("name") or graph_node.name())
        kind = spec.get("kind")
        if kind == "input":
            self._assign_spec_property(graph_node, "source_name", props.get("source_name") or "")
            self._assign_spec_property(graph_node, "device_guid", props.get("device_guid") or "")
            self._assign_spec_property(graph_node, "device_name", props.get("device_name") or "")
            self._assign_spec_property(graph_node, "axis_id", int(props.get("axis_id") or 0))
            self._assign_spec_property(graph_node, "invert", bool(props.get("invert")))
            self._assign_spec_property(
                graph_node, "display_range", normalize_input_display_range(props.get("display_range"))
            )
        elif kind == "merge":
            self._assign_spec_property(graph_node, "operation", operation_label(props.get("operation")))
        elif kind == "curve":
            self._assign_spec_property(graph_node, "curve_xml", props.get("curve_xml") or "")
        elif kind == "limiter":
            self._assign_spec_property(graph_node, "curve_xml", props.get("curve_xml") or "")
            self._assign_spec_property(
                graph_node,
                "range_mode",
                normalize_limiter_range(
                    props.get("range_mode") if props.get("range_mode") is not None else props.get("centered")
                ),
            )
            self._assign_spec_property(graph_node, "shape", normalize_limiter_shape(props.get("shape")))
            self._update_limiter_preview(graph_node)
        elif kind == "deadzone":
            self._assign_spec_property(
                graph_node, "center", float(props.get("center") if props.get("center") is not None else 0.05)
            )
            self._assign_spec_property(graph_node, "outer", float(props.get("outer") or 0.0))
        elif kind == "override":
            self._assign_spec_property(
                graph_node, "threshold", float(props.get("threshold") if props.get("threshold") is not None else 0.01)
            )
            self._assign_spec_property(
                graph_node, "release", float(props.get("release") if props.get("release") is not None else 0.03)
            )
            self._assign_spec_property(graph_node, "release_ms", float(props.get("release_ms") or 0.0))
            self._assign_spec_property(graph_node, "hold_until_in", bool(props.get("hold_until_in")))
        elif kind == "laglead":
            self._assign_spec_property(
                graph_node, "lag_ms", float(props.get("lag_ms") if props.get("lag_ms") is not None else 80.0)
            )
            self._assign_spec_property(graph_node, "lead_ms", float(props.get("lead_ms") or 0.0))
        elif kind == "output":
            vjoy_id = gremlin.joystick_handling.parse_virtual_device_key(props.get("vjoy_id") or 1)
            axis_id = int(props.get("axis_id") or 1)
            self._assign_spec_property(graph_node, "vjoy_id", vjoy_id)
            self._assign_spec_property(graph_node, "axis_id", axis_id)
            if not spec.get("name") or spec.get("name") == "Output":
                graph_node.set_name(_output_target_label(vjoy_id, axis_id))
        self._assign_spec_property(graph_node, "when_json", encode_when(props.get("when")))

    def _load_graph(self) -> None:
        if self._graph is None:
            return
        was_suspended = bool(getattr(self, "_segment_suspend", False))
        self._segment_suspend = True
        self._segment_focus = None
        self._loading = True
        try:
            self._graph.clear_session()
            self._purge_orphan_pipes()
            mode = self.document.mode_by_id(self._current_mode_id())
            if mode is None:
                return
            created = {}
            for spec in mode.get("nodes") or []:
                node_type = KIND_TO_TYPE.get(spec.get("kind"))
                if not node_type:
                    continue
                graph_node = self._graph.create_node(
                    node_type,
                    name=spec.get("name") or spec.get("kind"),
                    pos=[spec.get("x") or 0, spec.get("y") or 0],
                    selected=False,
                    push_undo=False,
                )
                self._apply_spec(graph_node, spec)
                # New nodes must start visible even if a prior mode left the scene filtered.
                try:
                    graph_node.model.set_property("visible", True)
                    if graph_node.view is not None:
                        graph_node.view.visible = True
                except Exception:
                    pass
                created[spec["id"]] = graph_node
            for conn in mode.get("connections") or []:
                src = created.get(conn["from"])
                dst = created.get(conn["to"])
                if src is None or dst is None:
                    continue
                out_port = src.get_output(conn.get("from_port") or "out")
                in_port = _input_port(dst, conn.get("to_port") or "in")
                if out_port is None or in_port is None:
                    continue
                try:
                    in_port.connect_to(out_port, push_undo=False, emit_signal=False)
                except Exception:
                    pass
            self._graph.clear_selection()
            try:
                self._graph._undo_stack.clear()
            except Exception:
                pass
            self._purge_orphan_pipes()
        finally:
            self._loading = False
            # Invalidate selection timers queued during clear_session/clear_selection.
            self._segment_gen = getattr(self, "_segment_gen", 0) + 1
            self._segment_focus = None
            if not was_suspended:
                self._segment_suspend = False
                self._apply_segment_visibility()
            self._refresh_meters()
            self._refresh_selection_pane()

    def _graph_nodes(self) -> list:
        if self._graph is None:
            return []
        nodes = []
        for node in self._graph.all_nodes():
            if BaseNode is not None and not isinstance(node, BaseNode):
                continue
            if not hasattr(node, "AFCS_KIND"):
                continue
            nodes.append(node)
        return nodes

    def _spec_from_graph_node(self, graph_node) -> dict:
        kind = kind_for_node(graph_node)
        afcs_id = str(graph_node.get_property("afcs_id") or "")
        pos = graph_node.pos() or [0, 0]
        spec = default_node(kind, graph_node.name(), float(pos[0]), float(pos[1]))
        if afcs_id:
            spec["id"] = afcs_id
        else:
            graph_node.set_property("afcs_id", spec["id"], push_undo=False)
        props = spec["props"]
        if kind == "input":
            props["source_name"] = str(graph_node.get_property("source_name") or "")
            props["device_guid"] = str(graph_node.get_property("device_guid") or "")
            props["device_name"] = str(graph_node.get_property("device_name") or "")
            props["axis_id"] = int(graph_node.get_property("axis_id") or 0)
            props["invert"] = bool(graph_node.get_property("invert"))
            props["display_range"] = normalize_input_display_range(graph_node.get_property("display_range"))
        elif kind == "merge":
            props["operation"] = operation_from_label(graph_node.get_property("operation"))
        elif kind == "curve":
            props["curve_xml"] = str(graph_node.get_property("curve_xml") or "")
        elif kind == "limiter":
            props["curve_xml"] = str(graph_node.get_property("curve_xml") or "")
            props["range_mode"] = normalize_limiter_range(graph_node.get_property("range_mode"))
            props["shape"] = normalize_limiter_shape(graph_node.get_property("shape"))
        elif kind == "deadzone":
            props["center"] = float(graph_node.get_property("center") or 0.0)
            props["outer"] = float(graph_node.get_property("outer") or 0.0)
        elif kind == "override":
            props["threshold"] = float(graph_node.get_property("threshold") or 0.0)
            props["release"] = float(graph_node.get_property("release") or 0.0)
            props["release_ms"] = float(graph_node.get_property("release_ms") or 0.0)
            props["hold_until_in"] = bool(graph_node.get_property("hold_until_in"))
        elif kind == "laglead":
            props["lag_ms"] = float(graph_node.get_property("lag_ms") or 0.0)
            props["lead_ms"] = float(graph_node.get_property("lead_ms") or 0.0)
        elif kind == "output":
            props["vjoy_id"] = gremlin.joystick_handling.parse_virtual_device_key(
                graph_node.get_property("vjoy_id") or 1
            )
            props["axis_id"] = int(graph_node.get_property("axis_id") or 1)
        props["when"] = decode_when(graph_node.get_property("when_json"))
        return spec

    def _serialize_graph_nodes(self, graph_nodes) -> tuple[list[dict], list[dict]]:
        nodes = []
        id_map = {}
        wanted = set()
        for graph_node in graph_nodes:
            spec = self._spec_from_graph_node(graph_node)
            nodes.append(spec)
            id_map[graph_node.id] = spec["id"]
            wanted.add(graph_node.id)
        connections = []
        for graph_node in graph_nodes:
            src_id = id_map.get(graph_node.id)
            if not src_id:
                continue
            for port in graph_node.output_ports():
                for other in port.connected_ports():
                    dst_node = other.node()
                    if getattr(dst_node, "id", None) not in wanted:
                        continue
                    dst_id = id_map.get(getattr(dst_node, "id", None))
                    if not dst_id:
                        continue
                    connections.append(
                        {
                            "from": src_id,
                            "from_port": port.name(),
                            "to": dst_id,
                            "to_port": other.name(),
                        }
                    )
        return nodes, connections

    def _capture_graph(self, mode_id: str | None = None) -> None:
        if self._graph is None or self._loading:
            return
        mode_id = mode_id or self._current_mode_id()
        if not mode_id:
            return
        nodes, connections = self._serialize_graph_nodes(self._graph_nodes())
        self.document.replace_graph(mode_id, nodes, connections)
        self.document.save_later()

    def _on_graph_changed(self, *args) -> None:
        if self._loading or getattr(self, "_segment_suspend", False):
            return
        self._capture_graph()
        self._apply_segment_visibility()
        self._refresh_selection_pane()

    def _on_property_changed(self, node, name, value) -> None:
        if self._loading or name in ("live_meter", "live_curve", "visible"):
            return
        self._capture_graph()
        if name == "name":
            self._refresh_selection_pane()

    def _on_double_click(self, node) -> None:
        kind = kind_for_node(node)
        if kind not in ("curve", "limiter"):
            return
        data = curve_from_xml(str(node.get_property("curve_xml") or ""))
        dialog = gremlin.curve_handler.AxisCurveDialog(data, self)
        if not dialog.exec():
            return
        node.set_property("curve_xml", curve_to_xml(data))
        if kind == "limiter":
            self._update_limiter_preview(node)
        self._capture_graph()

    def _on_node_selected(self, node) -> None:
        if getattr(self, "_pane_sync", False):
            return
        if getattr(self, "_segment_suspend", False) or self._loading:
            self._rebuild_inspector(node)
            return
        self._segment_gen = getattr(self, "_segment_gen", 0) + 1
        if node is not None and hasattr(node, "AFCS_KIND"):
            self._segment_focus = node
            # Only force-select when the scene has no selection yet (embedded widget click).
            # Calling set_selected during Shift multi-select can wipe the other nodes.
            try:
                current = list(self._graph.selected_nodes() or []) if self._graph is not None else []
                if not current:
                    node.set_selected(True)
            except Exception:
                pass
        else:
            self._segment_focus = None
        self._rebuild_inspector(node)
        self._apply_segment_visibility()
        self._refresh_action_banner()
        self._refresh_selection_pane()

    def _on_selection_changed(self, selected=None, _deselected=None) -> None:
        if getattr(self, "_pane_sync", False):
            return
        if getattr(self, "_segment_suspend", False) or self._loading:
            return
        self._segment_gen = getattr(self, "_segment_gen", 0) + 1
        gen = self._segment_gen
        seeds = [n for n in (selected or []) if n is not None and hasattr(n, "AFCS_KIND")]
        if seeds:
            self._segment_focus = seeds[0]
        # Apply now (seeds/focus), then once more after Qt finishes selection updates.
        self._apply_segment_visibility()
        QtCore.QTimer.singleShot(0, lambda g=gen: self._after_selection_changed(g))

    def _after_selection_changed(self, gen=None) -> None:
        if getattr(self, "_cleaned", False) or self._graph is None:
            return
        if getattr(self, "_segment_suspend", False) or self._loading:
            return
        if gen is not None and gen != getattr(self, "_segment_gen", 0):
            return
        selected = self._selected_afcs_nodes()
        if selected:
            self._segment_focus = selected[0]
        else:
            self._rebuild_inspector(None)
            focus = getattr(self, "_segment_focus", None)
            alive = False
            if focus is not None:
                try:
                    alive = focus in self._graph_nodes()
                except Exception:
                    alive = False
            if not alive:
                self._segment_focus = None
        self._apply_segment_visibility()
        self._refresh_action_banner()
        self._refresh_selection_pane()

    def _silence_inspector_widgets(self) -> None:
        """Stop widgets that are about to be deleted from writing empty values back."""
        host = getattr(self, "_inspector_sections_host", None)
        if host is None:
            return
        for child in host.findChildren(QtCore.QObject):
            try:
                child.blockSignals(True)
            except Exception:
                continue

    def _rebuild_inspector(self, node) -> None:
        self._silence_inspector_widgets()
        gremlin.util.clear_layout(self._inspector_sections)
        showing_node = node is not None and hasattr(node, "AFCS_KIND")
        self._activation_section.setVisible(not showing_node)
        if not showing_node:
            self._collapsible_sections = [self._activation_section]
            return
        self._collapsible_sections = []
        kind = kind_for_node(node)
        self._inspector_form = self._section("Node")
        name = QtWidgets.QLineEdit(node.name())
        name.editingFinished.connect(lambda n=node, box=name: self._rename_node(n, box.text()))
        self._inspector_form.addRow("Name", name)
        self._help_label = QtWidgets.QLabel()
        self._help_label.setWordWrap(True)
        self._inspector_form.addRow(self._help_label)
        self._set_inspector_help(
            kind, operation_from_label(node.get_property("operation")) if kind == "merge" else None
        )
        self._inspector_form = self._section(_NODE_SECTION.get(kind, "Settings"))
        if kind == "input":
            source = QDataComboBox()
            source.setEditable(True)
            source.addItem("")
            for entry in self.document.enrollments():
                source.addItem(entry["name"])
            current = str(node.get_property("source_name") or "")
            index = source.findText(current)
            if index >= 0:
                source.setCurrentIndex(index)
            else:
                source.setEditText(current)
            source.currentTextChanged.connect(lambda text, n=node: self._set_node_prop(n, "source_name", text.strip()))
            self._inspector_form.addRow("Map to AFCS name", source)
            invert = QtWidgets.QCheckBox("Invert")
            invert.setChecked(bool(node.get_property("invert")))
            invert.toggled.connect(lambda checked, n=node: self._set_node_prop(n, "invert", checked))
            self._inspector_form.addRow(invert)
            display = QDataRadioButtonGroup(
                [(INPUT_DISPLAY_LABELS[mode], mode) for mode in INPUT_DISPLAY_RANGES],
                value=normalize_input_display_range(node.get_property("display_range")),
                callback=lambda v, n=node: self._set_node_prop(n, "display_range", v),
            )
            if display.layout() is not None:
                display.layout().setContentsMargins(0, 0, 0, 0)
            display.setToolTip(
                "Invert first, then this range is the node's output. Hardware is always −1..+1. "
                "0 to 100% remaps that to 0..1 (idle at 0). Centered keeps ±1. Auto uses throttle/slider names like GEX."
            )
            self._inspector_form.addRow("Display", display)
            listen = Buttons.getListenWidget(
                label="Listen for physical axis...",
                callback=lambda _=False, n=node: self._listen_axis(n),
            )
            self._inspector_form.addRow(listen)
            guid = str(node.get_property("device_guid") or "")
            axis_id = int(node.get_property("axis_id") or 0)
            device_name = str(node.get_property("device_name") or "")
            if guid and axis_id:
                self._inspector_form.addRow(QtWidgets.QLabel(f"{device_name or guid} axis {axis_id}"))
        elif kind == "merge":
            combo = QDataComboBox()
            for op in MERGE_OPS:
                combo.addItem(MERGE_OP_LABELS[op], op)
            current = operation_from_label(node.get_property("operation"))
            index = combo.findData(current)
            combo.setCurrentIndex(index if index >= 0 else 0)
            combo.currentIndexChanged.connect(lambda _i, n=node, box=combo: self._set_merge_op(n, box.currentData()))
            self._sync_node_widget(node, "operation", operation_label(current))
            self._inspector_form.addRow("Operation", combo)
        elif kind == "curve":
            edit = QDataPushButton("Edit curve...", clicked=lambda n=node: self._on_double_click(n))
            self._inspector_form.addRow(edit)
        elif kind == "limiter":
            shape = QDataRadioButtonGroup(
                [(LIMITER_SHAPE_LABELS[mode], mode) for mode in LIMITER_SHAPES],
                value=normalize_limiter_shape(node.get_property("shape")),
                callback=lambda v, n=node: self._set_limiter_shape(n, v),
            )
            if shape.layout() is not None:
                shape.layout().setContentsMargins(0, 0, 0, 0)
            shape.setToolTip(
                "Linear scales throw. Bezier morphs GEX-style handles toward a flat center. Min-max follows 1:1 then clips at the live limiter axis from 100% down to 0%."
            )
            self._inspector_form.addRow("Shape", shape)
            combo = QDataRadioButtonGroup(
                [(LIMITER_RANGE_LABELS[mode], mode) for mode in LIMITER_RANGES],
                value=normalize_limiter_range(node.get_property("range_mode")),
                callback=lambda v, n=node: self._set_node_prop(n, "range_mode", v),
            )
            if combo.layout() is not None:
                combo.layout().setContentsMargins(0, 0, 0, 0)
            combo.setToolTip(
                "0 to 100%: slider or throttle over full travel. Centered (−100 to +100): stick; negative inverts the output."
            )
            self._inspector_form.addRow("Limit axis", combo)
            edit = QDataPushButton("Edit full-throw curve...", clicked=lambda n=node: self._on_double_click(n))
            self._inspector_form.addRow(edit)
        elif kind == "deadzone":
            center = self._percent_spin(
                self._prop_float(node, "center", 0.05),
                lambda value, n=node: self._set_node_prop(n, "center", value / 100.0),
            )
            outer = self._percent_spin(
                self._prop_float(node, "outer", 0.0),
                lambda value, n=node: self._set_node_prop(n, "outer", value / 100.0),
            )
            self._inspector_form.addRow("Center deadzone", center)
            self._inspector_form.addRow("End deadzone", outer)
        elif kind == "override":
            grab = self._percent_spin(
                self._prop_float(node, "threshold", 0.01),
                lambda value, n=node: self._set_node_prop(n, "threshold", value / 100.0),
            )
            grab.setToolTip(
                "How far an axis must move to become the one sending. "
                "The other axis stays at its last value until you move it by this amount, even if it is sitting away from center."
            )
            self._inspector_form.addRow("Grab when moved", grab)
        elif kind == "laglead":
            lag = self._ms_spin(
                self._prop_float(node, "lag_ms", 80.0), lambda value, n=node: self._set_node_prop(n, "lag_ms", value)
            )
            lead = self._ms_spin(
                self._prop_float(node, "lead_ms", 0.0), lambda value, n=node: self._set_node_prop(n, "lead_ms", value)
            )
            self._inspector_form.addRow("Lag", lag)
            self._inspector_form.addRow("Lead", lead)
        elif kind == "output":
            self._build_output_pickers(node)
        self._inspector_form = self._section("When")
        when_widget = NodeConditionWidget()
        when_widget.set_value(node.get_property("when_json"))
        when_widget.changed.connect(lambda vis, n=node: self._set_node_prop(n, "when_json", encode_when(vis)))
        self._inspector_form.addRow(when_widget)

    def _set_inspector_help(self, kind: str, operation: str | None = None) -> None:
        label = getattr(self, "_help_label", None)
        if label is None or not Shiboken.isValid(label):
            return
        label.setText(inspector_help(kind, operation))

    def _prop_float(self, node, key: str, default: float) -> float:
        try:
            value = node.get_property(key)
            if value is None:
                return default
            return float(value)
        except Exception:
            return default

    def _percent_spin(self, fraction: float, callback) -> QtWidgets.QDoubleSpinBox:
        box = QtWidgets.QDoubleSpinBox()
        box.setRange(0.0, 95.0)
        box.setSingleStep(0.5)
        box.setDecimals(1)
        box.setSuffix(" %")
        box.setValue(max(0.0, min(95.0, float(fraction) * 100.0)))
        box.valueChanged.connect(callback)
        return box

    def _ms_spin(self, value: float, callback) -> QtWidgets.QDoubleSpinBox:
        box = QtWidgets.QDoubleSpinBox()
        box.setRange(0.0, 5000.0)
        box.setSingleStep(10.0)
        box.setDecimals(0)
        box.setSuffix(" ms")
        box.setValue(max(0.0, min(5000.0, float(value))))
        box.valueChanged.connect(callback)
        return box

    def _vjoy_output_used(self, mode: dict, skip_id: str | None = None) -> set:
        used = set()
        for spec in mode.get("nodes") or []:
            if spec.get("kind") != "output" or (skip_id and spec.get("id") == skip_id):
                continue
            props = spec.get("props") or {}
            try:
                used.add(
                    (
                        gremlin.joystick_handling.parse_virtual_device_key(props.get("vjoy_id") or 1),
                        int(props.get("axis_id") or 0),
                    )
                )
            except TypeError, ValueError:
                continue
        return used

    def _next_free_output(self, used: set) -> tuple:
        devices = _vjoy_output_devices()
        for device in devices:
            key = gremlin.joystick_handling.virtual_device_key(device)
            for axis_id in _vjoy_axis_ids(device):
                if (key, axis_id) not in used:
                    return key, axis_id
        if devices:
            return gremlin.joystick_handling.virtual_device_key(devices[0]), _vjoy_axis_ids(devices[0])[0]
        return 1, 1

    def _next_output_target(self, mode: dict) -> tuple[int, int]:
        return self._next_free_output(self._vjoy_output_used(mode))

    def _build_output_pickers(self, node) -> None:
        devices = _vjoy_output_devices()
        if not devices:
            self._inspector_form.addRow(QtWidgets.QLabel("No virtual output devices are configured."))
            return
        current_key = gremlin.joystick_handling.parse_virtual_device_key(node.get_property("vjoy_id") or 1)
        current_axis = int(node.get_property("axis_id") or 1)
        device_combo, axis_combo = QDataComboBox(), QDataComboBox()
        for device in devices:
            device_combo.addItem(_vjoy_device_label(device), gremlin.joystick_handling.virtual_device_key(device))
        index = device_combo.findData(current_key)
        if index < 0:
            device_combo.addItem(f"Virtual output {current_key} (missing)", current_key)
            index = device_combo.count() - 1
        device_combo.setCurrentIndex(index)

        def fill_axes(key, selected_axis, preserve_missing=False):
            device = gremlin.joystick_handling.get_virtual_device(key)
            with QtCore.QSignalBlocker(axis_combo):
                axis_combo.clear()
                for axis_id in _vjoy_axis_ids(device) if device is not None else [selected_axis]:
                    axis_combo.addItem(_vjoy_axis_label(device, axis_id), axis_id)
                index = axis_combo.findData(selected_axis)
                if index < 0 and preserve_missing:
                    axis_combo.addItem(f"Axis {selected_axis} (missing)", selected_axis)
                    index = axis_combo.count() - 1
                axis_combo.setCurrentIndex(index if index >= 0 else 0)

        fill_axes(current_key, current_axis, preserve_missing=True)

        def on_device():
            key = device_combo.currentData()
            if key is None:
                return
            fill_axes(key, int(axis_combo.currentData() or 1))
            self._set_output_target(node, key, int(axis_combo.currentData() or 1))

        device_combo.currentIndexChanged.connect(lambda _index: on_device())
        axis_combo.currentIndexChanged.connect(
            lambda _index: self._set_output_target(node, device_combo.currentData(), int(axis_combo.currentData() or 1))
        )
        self._inspector_form.addRow("Virtual Device", device_combo)
        self._inspector_form.addRow("Axis", axis_combo)

    def _set_output_target(self, node, vjoy_id, axis_id: int) -> None:
        key = gremlin.joystick_handling.parse_virtual_device_key(vjoy_id)
        if key is None:
            return
        previous = _output_target_label(node.get_property("vjoy_id") or 1, int(node.get_property("axis_id") or 1))
        node.set_property("vjoy_id", key)
        node.set_property("axis_id", int(axis_id))
        label = _output_target_label(key, axis_id)
        if str(node.name() or "") in ("", "Output", previous):
            node.set_name(label)
        self._capture_graph()

    def _rename_node(self, node, name: str) -> None:
        node.set_name(name.strip() or node.name())
        self._capture_graph()

    def _set_node_prop(self, node, key: str, value) -> None:
        node.set_property(key, value)
        self._capture_graph()

    def _set_limiter_shape(self, node, shape: str) -> None:
        node.set_property("shape", normalize_limiter_shape(shape))
        self._update_limiter_preview(node)
        self._capture_graph()

    def _set_merge_op(self, node, op: str) -> None:
        node.set_property("operation", operation_label(op))
        self._set_inspector_help("merge", op)
        self._refresh_action_banner()
        self._capture_graph()

    def _listen_axis(self, node) -> None:
        previous = getattr(self, "_axis_listen_dialog", None)
        if previous is not None:
            try:
                if Shiboken.isValid(previous):
                    previous.close()
            except Exception:
                pass
            self._axis_listen_dialog = None
        dialog = InputListenerWidget(
            [InputType.JoystickAxis],
            callback=lambda event, n=node: self._listen_axis_done(n, event),
            parent=self,
        )
        self._axis_listen_dialog = dialog
        dialog.show()

    def _listen_axis_done(self, node, event) -> None:
        gremlin.util.InvokeUiMethod(self._listen_axis_done_ui, node, event)

    def _listen_axis_done_ui(self, node, event) -> None:
        device = gremlin.joystick_handling.getDevice(event.device_guid)
        node.set_property("device_guid", str(event.device_guid))
        node.set_property("device_name", device.name if device else "")
        node.set_property("axis_id", int(event.identifier))
        self._capture_graph()
        self._rebuild_inspector(node)

    def _on_snap_toggled(self, checked: bool) -> None:
        gremlin.config.Configuration().afcs_snap_to_grid = bool(checked)
        if checked:
            self._snap_all_nodes()

    def _snap_enabled(self) -> bool:
        box = getattr(self, "_snap_box", None)
        if box is not None:
            return bool(box.isChecked())
        return bool(gremlin.config.Configuration().afcs_snap_to_grid)

    def _on_segment_toggled(self, checked: bool) -> None:
        gremlin.config.Configuration().afcs_show_selected_segment_only = bool(checked)
        self._apply_segment_visibility()

    def _segment_enabled(self) -> bool:
        box = getattr(self, "_segment_box", None)
        if box is not None:
            return bool(box.isChecked())
        return bool(gremlin.config.Configuration().afcs_show_selected_segment_only)

    def _port_peers(self, node, *, upstream: bool) -> list:
        """Nodes linked through input ports (upstream) or output ports (downstream)."""
        peers = []
        if node is None:
            return peers
        try:
            ports = (node.input_ports() if upstream else node.output_ports()) or []
        except Exception:
            ports = []
        for port in ports:
            try:
                connected = port.connected_ports() or []
            except Exception:
                connected = []
            for other in connected:
                try:
                    peer = other.node()
                except Exception:
                    peer = None
                if peer is not None and hasattr(peer, "AFCS_KIND"):
                    peers.append(peer)
        return peers

    def _chain_node_ids(self, seeds) -> set[str]:
        """Directed signal paths for every seed (Shift-multi-select unions them)."""
        wanted: set[str] = set()

        def _walk(start_nodes, *, upstream: bool) -> None:
            stack = [n for n in start_nodes if n is not None and hasattr(n, "AFCS_KIND")]
            seen: set[str] = set()
            while stack:
                node = stack.pop()
                node_id = str(getattr(node, "id", "") or "")
                if not node_id or node_id in seen:
                    continue
                seen.add(node_id)
                wanted.add(node_id)
                for peer in self._port_peers(node, upstream=upstream):
                    peer_id = str(getattr(peer, "id", "") or "")
                    if peer_id and peer_id not in seen:
                        stack.append(peer)

        for seed in seeds or []:
            if seed is None or not hasattr(seed, "AFCS_KIND"):
                continue
            seed_id = str(getattr(seed, "id", "") or "")
            if seed_id:
                wanted.add(seed_id)
            _walk([seed], upstream=True)
            _walk([seed], upstream=False)
        return wanted

    def _force_all_nodes_visible(self) -> None:
        """Bypass segment logic and force every AFCS node + pipe visible (mode switch)."""
        if self._graph is None:
            return
        for node in self._graph_nodes():
            try:
                node.model.set_property("visible", True)
            except Exception:
                pass
            view = getattr(node, "view", None)
            if view is None:
                continue
            try:
                view.visible = True
            except Exception:
                try:
                    view.setVisible(True)
                except Exception:
                    pass
            self._sync_pipe_visibility(node)
        self._sync_all_pipes()

    def _show_all_nodes(self) -> None:
        if self._graph is None:
            return
        for node in self._graph_nodes():
            self._set_node_visible(node, True)
        self._sync_all_pipes()

    def _purge_orphan_pipes(self) -> None:
        if self._graph is None:
            return
        try:
            from OdenGraphQt.qgraphics.pipe import PipeItem
        except Exception:
            return
        try:
            scene = self._graph.scene()
        except Exception:
            return
        if scene is None:
            return
        for item in list(scene.items()):
            if not isinstance(item, PipeItem):
                continue
            try:
                ip = getattr(item, "input_port", None)
                op = getattr(item, "output_port", None)
                ip_node = getattr(ip, "node", None) if ip is not None else None
                op_node = getattr(op, "node", None) if op is not None else None
                if ip is None and op is None:
                    continue
                if ip_node is None or op_node is None or not ip_node.scene() or not op_node.scene():
                    try:
                        item.delete()
                    except Exception:
                        try:
                            scene.removeItem(item)
                        except Exception:
                            pass
            except Exception:
                try:
                    scene.removeItem(item)
                except Exception:
                    pass

    def _sync_pipe_visibility(self, node) -> None:
        view = getattr(node, "view", None) if node is not None else None
        if view is None:
            return
        try:
            node_visible = bool(view.isVisible())
        except Exception:
            node_visible = True
        ports = list(getattr(view, "inputs", []) or []) + list(getattr(view, "outputs", []) or [])
        for port in ports:
            for pipe in list(getattr(port, "connected_pipes", []) or []):
                try:
                    if not node_visible:
                        pipe.setVisible(False)
                        continue
                    ip = pipe.input_port
                    op = pipe.output_port
                    if ip is not None and op is not None:
                        pipe.draw_path(ip, op)
                    else:
                        pipe.setVisible(False)
                except Exception:
                    try:
                        pipe.setVisible(False)
                    except Exception:
                        pass

    def _sync_all_pipes(self) -> None:
        if self._graph is None:
            return
        seen = set()
        for node in self._graph_nodes():
            view = getattr(node, "view", None)
            if view is None:
                continue
            ports = list(getattr(view, "inputs", []) or []) + list(getattr(view, "outputs", []) or [])
            for port in ports:
                for pipe in list(getattr(port, "connected_pipes", []) or []):
                    pid = id(pipe)
                    if pid in seen:
                        continue
                    seen.add(pid)
                    try:
                        ip = pipe.input_port
                        op = pipe.output_port
                        if ip is not None and op is not None:
                            pipe.draw_path(ip, op)
                    except Exception:
                        pass
        self._purge_orphan_pipes()

    def _set_node_visible(self, node, visible: bool) -> None:
        if node is None:
            return
        visible = bool(visible)
        view = getattr(node, "view", None)
        # Prefer direct model/view updates. NodeVisibleCmd + undo interactions are unreliable here.
        try:
            node.model.set_property("visible", visible)
        except Exception:
            pass
        if view is not None:
            try:
                props = getattr(view, "_properties", None)
                if isinstance(props, dict):
                    props["visible"] = visible
            except Exception:
                pass
            try:
                view.setVisible(visible)
            except Exception:
                try:
                    view.visible = visible
                except Exception:
                    pass
        self._sync_pipe_visibility(node)

    def _apply_segment_visibility(self) -> None:
        # Never leave filtering permanently disabled after a failed mode switch.
        if getattr(self, "_segment_suspend", False) and not self._loading:
            self._segment_suspend = False
        if self._graph is None or self._loading:
            return
        nodes = self._graph_nodes()
        if not nodes:
            self._purge_orphan_pipes()
            return
        if not self._segment_enabled():
            self._force_all_nodes_visible()
            return
        selected = self._selected_afcs_nodes()
        if not selected:
            self._force_all_nodes_visible()
            return
        wanted = self._chain_node_ids(selected)
        for node in nodes:
            node_id = str(getattr(node, "id", "") or "")
            self._set_node_visible(node, bool(node_id) and node_id in wanted)
        self._sync_all_pipes()
        try:
            scene = self._graph.scene()
            if scene is not None:
                scene.update()
        except Exception:
            pass

    def _snap_all_nodes(self) -> None:
        if self._graph is None:
            return
        views = []
        for node in self._graph_nodes():
            view = getattr(node, "view", None)
            if view is not None:
                views.append(view)
        self._snap_node_views(views)

    def _snap_node_views(self, node_views) -> None:
        if self._graph is None or self._snapping:
            return
        changed = False
        self._snapping = True
        try:
            for node_view in node_views or []:
                try:
                    x, y = node_view.xy_pos
                    sx, sy = _snap_xy(float(x), float(y))
                    if abs(sx - float(x)) <= 1e-6 and abs(sy - float(y)) <= 1e-6:
                        continue
                    node_view.xy_pos = [sx, sy]
                    node_id = getattr(node_view, "id", None)
                    node = self._graph.get_node_by_id(node_id) if node_id else None
                    if node is not None:
                        node.model.pos = [sx, sy]
                    changed = True
                except Exception:
                    continue
        finally:
            self._snapping = False
        if changed and not self._loading:
            self._capture_graph()

    def _on_show_live_toggled(self, checked: bool) -> None:
        gremlin.config.Configuration().afcs_show_live_while_running = bool(checked)
        self._refresh_meters()

    def _should_show_live(self) -> bool:
        if not gremlin.shared_state.is_running:
            return True
        return bool(self._show_live_box.isChecked())

    def _set_live_visible(self, widget, visible: bool) -> None:
        if widget is None:
            return
        try:
            widget.setVisible(visible)
        except Exception:
            pass
        inner = widget.get_custom_widget() if hasattr(widget, "get_custom_widget") else None
        if inner is not None:
            try:
                inner.setVisible(visible)
            except Exception:
                pass

    def _update_limiter_preview(self, node, gain: float | None = None) -> None:
        widget = node.get_widget("live_curve") if node is not None else None
        if widget is None or not hasattr(widget, "set_points"):
            return
        try:
            curve = curve_from_xml(str(node.get_property("curve_xml") or ""))
            shape = normalize_limiter_shape(node.get_property("shape"))
            current = 1.0 if gain is None else float(gain)
            widget.set_points(sample_limiter_curve(curve, current, shape))
            if hasattr(widget, "set_gain"):
                widget.set_gain(1.0 if shape in ("bezier", "minmax") else current)
        except Exception:
            pass

    def _meter_names_for_node(self, graph_node) -> tuple:
        names = [graph_node.name(), graph_node.get_property("source_name"), graph_node.get_property("device_name")]
        guid = str(graph_node.get_property("device_guid") or "")
        try:
            axis_id = int(graph_node.get_property("axis_id") or 0)
        except Exception:
            axis_id = 0
        if guid and axis_id:
            try:
                names.append(gremlin.joystick_handling.get_axis_name(axis_id))
            except Exception:
                pass
            try:
                device = gremlin.joystick_handling.getDevice(guid)
                getter = getattr(device, "get_axis_name", None) if device is not None else None
                if callable(getter):
                    names.append(getter(axis_id))
            except Exception:
                pass
        return tuple(names)

    def _refresh_meters(self) -> None:
        try:
            self._refresh_meters_ui()
        except Exception:
            return

    def _refresh_meters_ui(self) -> None:
        if self._graph is None or self._loading or getattr(self, "_cleaned", False):
            return
        live = self._should_show_live()
        if live:
            snapshot = getattr(self.manager.runtime, "snapshot_values", None)
            values = snapshot() if callable(snapshot) else dict(self.manager.runtime.last_values)
            gain_snapshot = getattr(self.manager.runtime, "snapshot_gains", None)
            gains = gain_snapshot() if callable(gain_snapshot) else (getattr(self.manager.runtime, "last_gains", {}) or {})
        else:
            values = {}
            gains = {}
        for graph_node in self._graph_nodes():
            afcs_id = str(graph_node.get_property("afcs_id") or "")
            meter = graph_node.get_widget("live_meter")
            self._set_live_visible(meter, live)
            if meter is not None:
                try:
                    kind = kind_for_node(graph_node)
                    props = {
                        "range_mode": graph_node.get_property("range_mode"),
                        "display_range": graph_node.get_property("display_range"),
                    }
                    names = self._meter_names_for_node(graph_node)
                    centered = meter_is_centered(kind, props, names)
                    if hasattr(meter, "set_centered"):
                        meter.set_centered(centered)
                    if hasattr(meter, "set_unit_unipolar"):
                        meter.set_unit_unipolar(kind == "input" and not centered)
                    meter.set_value(float(values.get(afcs_id, 0.0)) if live else 0.0)
                except Exception:
                    pass
            preview = graph_node.get_widget("live_curve")
            self._set_live_visible(preview, live)
            if preview is None:
                continue
            try:
                if kind_for_node(graph_node) == "limiter":
                    self._update_limiter_preview(graph_node, float(gains.get(afcs_id, 1.0)) if live else 1.0)
                elif hasattr(preview, "set_gain"):
                    preview.set_gain(float(gains.get(afcs_id, 1.0)) if live else 1.0)
            except Exception:
                pass
