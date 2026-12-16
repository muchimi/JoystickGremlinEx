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


"""Choose a build's default control and create the corresponding GEX action."""

import os
import re
from pathlib import Path
from threading import Thread

from PySide6 import QtCore, QtWidgets

from gremlin import joystick_handling, keyboard, shared_state
from gremlin.input_types import InputType
from gremlin.types import AxisNames, MouseButton, MouseClickMode, VjoyAction
from gremlin.util import userprofile_path

from .bindings import load_mapping_schema, read_default_bindings, save_mapping_schema
from .installation import choose_build_file
from gremlin.ui.ui_common import QDataDialogButtonBox

_KEY_NAMES = {
    "lalt": "leftalt", "ralt": "rightalt",
    "lctrl": "leftcontrol", "rctrl": "rightcontrol",
    "lshift": "leftshift", "rshift": "rightshift",
    "lwin": "leftwin", "rwin": "rightwin",
    "escape": "esc", "pgup": "pageup", "pgdn": "pagedown",
    "np_add": "npplus", "np_subtract": "npminus", "np_period": "npdelete",
    "lbracket": "[", "rbracket": "]", "semicolon": ";", "apostrophe": "'",
    "comma": ",", "period": ".", "slash": "/", "backslash": "\\",
    "minus": "-", "equals": "=", "grave": "\x60",
    "mwheel_up": "wheel_up", "mwheel_down": "wheel_down",
}
_AXES = {
    "x": AxisNames.X, "y": AxisNames.Y, "z": AxisNames.Z,
    "rotx": AxisNames.RX, "roty": AxisNames.RY, "rotz": AxisNames.RZ,
    "slider1": AxisNames.SLIDER, "slider2": AxisNames.DIAL,
}
_HAT_DIRECTIONS = {
    "up": (0, 1), "down": (0, -1), "left": (-1, 0), "right": (1, 0),
    "up_left": (-1, 1), "up_right": (1, 1), "down_left": (-1, -1), "down_right": (1, -1),
}
_SCHEMA_FILTER = "Star Citizen mapping schema (*.json)"


def _keyboard_keys(control):
    keys = []
    for token in control.removeprefix("kb1_").split("+"):
        token = token.strip()
        if found := re.fullmatch(r"mouse_?([1-5])", token):
            name = f"mouse_{found[1]}"
        else:
            name = _KEY_NAMES.get(token, token.replace("_", "") if token.startswith("np_") else token)
        key = keyboard.key_from_name(name, validate=True)
        if key is None:
            return ()
        keys.append(key)
    return sorted(keys, key=lambda key: not key.is_modifier)


def _joystick_control(control):
    prefix = re.match(r"js(\d+)_", control)
    slot = int(prefix[1]) if prefix else None
    if prefix:
        control = control[prefix.end():]
    if control in _AXES:
        return slot, "axis", _AXES[control].value, None
    if found := re.fullmatch(r"button([1-9]\d*)", control):
        return slot, "button", int(found[1]), None
    if found := re.fullmatch(r"hat([1-9]\d*)_([a-z_]+)", control):
        direction = _HAT_DIRECTIONS.get(found[2])
        if direction is not None:
            return slot, "hat", int(found[1]), direction
    raise ValueError(f'GEX does not support the joystick default "{control}".')


def _matching_virtual_devices(kind, index):
    profile = shared_state.current_profile
    return [
        device for device in joystick_handling.virtual_devices()
        if not device.disabled and (profile is None or not profile.settings.getVirtualAsInput(device)) and (
            (kind == "axis" and index in device.getAxisInputIdList())
            or (kind == "button" and index in device.get_button_input_ids())
            or (kind == "hat" and index <= device.hat_count)
        )
    ]


def _binding_output(binding, source_type):
    control = binding.control
    is_axis = source_type == InputType.JoystickAxis
    if binding.kind == "joystick":
        slot, kind, index, direction = _joystick_control(control)
        if (kind == "axis") != is_axis:
            raise ValueError("This game default requires an axis input." if kind == "axis"
                             else "This game default requires a button or hat input.")
        if kind == "hat" and source_type == InputType.JoystickHat:
            raise ValueError("Select a button or a virtual button for a specific hat direction.")
        return "joystick", (slot, kind, index, direction)
    if binding.kind == "mouse" and control in ("maxis_x", "maxis_y"):
        if not is_axis:
            raise ValueError("This mouse motion default requires an axis input.")
        return "motion", 90 if control == "maxis_x" else 0
    if binding.kind == "unbound":
        raise ValueError("This game function has no keyboard, mouse or joystick default.")
    if is_axis:
        raise ValueError("This game default requires a button or hat input.")
    if binding.kind == "mouse" and (click := re.fullmatch(r"mouse([1-3])_2", control)):
        return "double-click", MouseButton(int(click[1]))
    keys = _keyboard_keys(control)
    if not keys:
        raise ValueError(f'GEX does not support the keyboard or mouse default "{control}".')
    return "keys", keys


def default_mapping_container(input_item, binding, device=None):
    """Build a configured Basic container for one game default."""
    from container_plugins.basic import BasicContainer

    mode, data = _binding_output(binding, input_item.getInputType())
    if mode == "joystick":
        _, kind, index, direction = data
        if device not in _matching_virtual_devices(kind, index):
            raise ValueError("Select a connected virtual device with the required control.")
    container = BasicContainer(input_item)
    if mode == "keys":
        from action_plugins.map_to_keyboard_ex import MapToKeyboardEx

        action = MapToKeyboardEx(container)
        action.setKeys(data)
    elif mode in ("motion", "double-click"):
        from action_plugins.map_to_mouse_ex import MapToMouseEx

        action = MapToMouseEx(container)
        if mode == "motion":
            action.motion_input = True
            action.direction = data
        else:
            action.button_id = data
            action.click_mode = MouseClickMode.DoubleClick
    else:
        from action_plugins.map_to_vjoy import VjoyRemap

        action = VjoyRemap(container)
        action.virtual_device = device
        action.action_mode = {"axis": VjoyAction.VJoyAxis, "button": VjoyAction.VJoyButton, "hat": VjoyAction.VJoyHat}[kind]
        action.set_input_id(index)
        if kind == "button":
            action.update_button_used()
        if direction is not None:
            action.vjoy_hat_position = direction
    container.add_action(action)
    return container


def _profile_folder(profile):
    return Path(profile.profile_file).parent if profile.profile_file else Path(userprofile_path())


class _ArchiveReader(QtCore.QObject):
    finished = QtCore.Signal(str, str, object, str)

    def read(self, archive, destination):
        try:
            bindings = read_default_bindings(archive)
            save_mapping_schema(destination, Path(archive).resolve(), bindings)
        except Exception as error:
            self.finished.emit(archive, destination, None, str(error))
        else:
            self.finished.emit(archive, destination, bindings, "")


class DefaultMappingDialog(QtWidgets.QDialog):
    def __init__(self, profile, input_item, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Add Star Citizen Default Mapping")
        self.resize(780, 510)
        self._profile = profile
        self._input_item = input_item
        self._bindings = ()
        self._schema_path = None
        self._archive = ""
        self._archive_reader = _ArchiveReader()
        self._archive_reader.finished.connect(self._archive_loaded, QtCore.Qt.ConnectionType.QueuedConnection)
        self.selected_binding = None
        self.selected_device = None

        root = QtWidgets.QVBoxLayout(self)
        actions = QtWidgets.QHBoxLayout()
        self._choose_button = QtWidgets.QPushButton("Choose Schema…")
        self._choose_button.clicked.connect(self._choose_schema)
        self._refresh_button = QtWidgets.QPushButton("Refresh from Game Folder…")
        self._refresh_button.clicked.connect(self._refresh_schema)
        actions.addWidget(self._choose_button)
        actions.addWidget(self._refresh_button)
        actions.addStretch()
        root.addLayout(actions)

        self._schema_status = QtWidgets.QLabel("Choose a mapping schema or refresh from a game installation.")
        self._schema_status.setTextFormat(QtCore.Qt.TextFormat.PlainText)
        self._schema_status.setWordWrap(True)
        root.addWidget(self._schema_status)
        search = QtWidgets.QLineEdit()
        search.setPlaceholderText("Search game functions, controls or action maps")
        search.setClearButtonEnabled(True)
        search.textChanged.connect(self._filter)
        root.addWidget(search)
        self._search = search

        self._list = QtWidgets.QTreeWidget()
        self._list.setRootIsDecorated(False)
        self._list.setUniformRowHeights(True)
        self._list.setHeaderLabels(["Game function", "Action map", "Device", "Default control"])
        self._list.currentItemChanged.connect(self._select)
        self._list.itemDoubleClicked.connect(lambda *_: self._add())
        root.addWidget(self._list)

        self._devices = QtWidgets.QComboBox()
        self._devices.currentIndexChanged.connect(self._update_add_button)
        form = QtWidgets.QFormLayout()
        self._device_label = QtWidgets.QLabel()
        form.addRow(self._device_label, self._devices)
        root.addLayout(form)
        self._selection_status = QtWidgets.QLabel()
        self._selection_status.setTextFormat(QtCore.Qt.TextFormat.PlainText)
        self._selection_status.setWordWrap(True)
        root.addWidget(self._selection_status)
        buttons = QDataDialogButtonBox(QtWidgets.QDialogButtonBox.StandardButton.Cancel)
        self._add_button = buttons.addButton("Add Mapping", QtWidgets.QDialogButtonBox.ButtonRole.AcceptRole)
        buttons.accepted.connect(self._add)
        buttons.rejected.connect(self.reject)
        root.addWidget(buttons)
        self._select()

        reference = profile.settings.star_citizen_mapping_schema
        if reference:
            self._open_schema(_profile_folder(profile) / reference)

    def _open_schema(self, path):
        try:
            archive, bindings = load_mapping_schema(path)
        except (OSError, ValueError) as error:
            self._schema_status.setText(f"Could not open the mapping schema. {error}")
        else:
            self._set_schema(path, archive, bindings)

    def _set_schema(self, path, archive, bindings):
        self._schema_path = Path(path)
        self._archive = archive
        self._bindings = bindings
        try:
            reference = os.path.relpath(path, _profile_folder(self._profile))
        except ValueError:
            reference = str(path)
        self._profile.settings.star_citizen_mapping_schema = reference
        self._schema_status.setText(f"{self._schema_path.name}  •  {archive}")
        self._filter(self._search.text())

    def _choose_schema(self):
        initial = self._schema_path or _profile_folder(self._profile)
        path, _ = QtWidgets.QFileDialog.getOpenFileName(self, "Choose Star Citizen Mapping Schema", str(initial), _SCHEMA_FILTER)
        if path:
            self._open_schema(path)

    def _refresh_schema(self):
        archive_path = choose_build_file(self, "Data.p4k", self._archive)
        if archive_path is None:
            return
        initial = _profile_folder(self._profile) / f"Star Citizen {archive_path.parent.name}.bindings.json"
        if self._schema_path is not None and Path(self._archive) == archive_path:
            initial = self._schema_path
        destination, _ = QtWidgets.QFileDialog.getSaveFileName(
            self, "Save Star Citizen Mapping Schema", str(initial), _SCHEMA_FILTER,
        )
        if not destination:
            return
        if Path(destination).suffix.casefold() != ".json":
            destination += ".json"
        self._set_refreshing(True)
        self._schema_status.setText("Reading default controls from the selected Data.p4k…")
        Thread(
            target=self._archive_reader.read, args=(str(archive_path), destination), name="Star Citizen bindings", daemon=True,
        ).start()

    def _set_refreshing(self, refreshing):
        self._choose_button.setEnabled(not refreshing)
        self._refresh_button.setEnabled(not refreshing)
        self._update_add_button()

    @QtCore.Slot(str, str, object, str)
    def _archive_loaded(self, archive, destination, bindings, error):
        self._set_refreshing(False)
        if bindings is None:
            self._schema_status.setText(f"Could not refresh default controls. {error}")
        else:
            self._set_schema(destination, str(Path(archive).resolve()), bindings)

    def _filter(self, text):
        self._list.clear()
        words = text.casefold().split()
        entries = []
        for binding in self._bindings:
            label = binding.action.removeprefix("v_").replace("_", " ")
            columns = (label, binding.group, binding.kind.title(), binding.control or "—")
            haystack = " ".join((*columns, binding.action)).casefold()
            if all(word in haystack for word in words):
                item = QtWidgets.QTreeWidgetItem(columns)
                item.setData(0, QtCore.Qt.ItemDataRole.UserRole, binding)
                item.setToolTip(0, f"{binding.action}  {binding.activation}".rstrip())
                entries.append(item)
        self._list.addTopLevelItems(entries)
        if entries:
            self._list.setCurrentItem(entries[0])
        else:
            self._select()
        for column in range(4):
            self._list.resizeColumnToContents(column)

    def _select(self, item=None, _previous=None):
        self.selected_binding = None
        self._devices.clear()
        self._devices.hide()
        self._device_label.hide()
        self._selection_status.clear()
        if item is not None:
            binding = item.data(0, QtCore.Qt.ItemDataRole.UserRole)
            try:
                mode, data = _binding_output(binding, self._input_item.getInputType())
                if mode == "joystick":
                    slot, kind, index, _ = data
                    devices = _matching_virtual_devices(kind, index)
                    if not devices:
                        raise ValueError("No connected virtual device has this control.")
                    self._device_label.setText(f"Virtual output for joystick {slot}" if slot else "Virtual output")
                    for device in devices:
                        self._devices.addItem(f"{device.name} (output {device.virtual_id})", device)
                    if len(devices) > 1:
                        self._devices.setCurrentIndex(-1)
                        self._devices.setPlaceholderText("Choose the device Star Citizen uses for this binding")
                    self._device_label.show()
                    self._devices.show()
                self.selected_binding = binding
            except ValueError as error:
                self._selection_status.setText(str(error))
        self._update_add_button()

    def _update_add_button(self):
        self._add_button.setEnabled(
            self._refresh_button.isEnabled() and self.selected_binding is not None
            and (self._devices.isHidden() or self._devices.currentIndex() >= 0)
        )

    def _add(self):
        if self._add_button.isEnabled() and not shared_state.is_running:
            self.selected_device = self._devices.currentData()
            self.accept()


def choose_default_mapping(profile, item, parent):
    """Return a configured container for the selected game binding."""
    dialog = DefaultMappingDialog(profile, item, parent)
    try:
        if dialog.exec() == QtWidgets.QDialog.DialogCode.Accepted and not shared_state.is_running:
            return default_mapping_container(item, dialog.selected_binding, dialog.selected_device)
    finally:
        dialog.deleteLater()
