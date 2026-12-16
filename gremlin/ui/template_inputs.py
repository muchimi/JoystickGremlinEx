"""Choose secondary controls for one linked mapping template."""

from functools import partial

from PySide6 import QtCore, QtWidgets

from gremlin import joystick_handling, keyboard, util
from gremlin.device_remap import guid_key
from gremlin.input_types import InputType
from gremlin.template_catalog import mapping_tree
from gremlin.template_inputs import InputBinding, template_inputs
from gremlin.ui.keyboard_input import KeyboardInputWidget
from gremlin.ui.ui_common import Buttons, Color, InputListenerWidget, QDataComboBox, QDataPushButton, QRememberDialog, QStepTile, clear_layout


KEYBOARD_CHOICE = "keyboard"


def _input_ids(device, kind):
    if kind == "axis":
        return device.axis_index_list()
    if kind == "button":
        return device.get_button_input_ids()
    return device.get_hat_input_ids()


def _input_label(device, kind, input_id):
    default = f"{kind.capitalize()} {input_id}"
    if device is None:
        return default
    names = {"axis": device.get_axis_name, "button": device.get_button_name, "hat": device.get_hat_input_name}
    name = names[kind](input_id)
    return f"{default} · {name}" if name and name != default else default


def _label(text):
    label = QtWidgets.QLabel(text)
    label.setTextFormat(QtCore.Qt.TextFormat.PlainText)
    label.setWordWrap(True)
    return label


def _keyboard_keys(binding):
    keys = []
    for _, scan, extended in binding.keys:
        key = keyboard.key_from_code(scan, extended)
        if key is not None:
            keys.append(key)
    return keys


def _key_label(binding):
    labels = []
    for virtual, scan, extended in binding.keys:
        key = keyboard.key_from_code(scan, extended)
        labels.append(key.name if key is not None else f"Key {virtual or scan}")
    return " + ".join(labels)


def _key_binding(keys):
    return InputBinding(keys=tuple((key.virtual_code, key.scan_code, key.is_extended) for key in keys))


def _binding_slot(entry, binding):
    loopback = joystick_handling.active_loopback()
    if loopback is not None and binding.input_guid and guid_key(loopback.device.device_guid) == binding.device:
        controls = loopback.controls[InputType.to_enum(entry.kind)]
        return next((slot for slot, control in controls.items()
                     if guid_key(control.guid) == guid_key(binding.input_guid)), None)
    return binding.input_id


def _binding_label(entry, binding, devices, *, compact=False):
    if entry.kind == "keyboard" or binding.keys:
        label = _key_label(binding)
        return f"Keyboard · {label}" if compact else label
    if not binding.device or not binding.input_id:
        return "Unassigned template input"
    device = devices.get(binding.device)
    if device is not None:
        name = device.name
    else:
        name = "Unavailable device" if compact else f"Unavailable device ({binding.device})"
    slot = _binding_slot(entry, binding)
    if slot is None:
        return f"{name} · Unavailable {entry.kind} {binding.input_id}"
    separator = " · " if compact else "\n"
    return f"{name}{separator}{_input_label(device, entry.kind, slot)}"


def _connected_devices():
    return {guid_key(key): device for key, device in joystick_handling.getValidJoystickDevicesMap().items()
            if device.connected}


def _is_action_latch(entry, input_kind):
    if entry.node.tag == "condition" or (entry.node.tag == "osc-arg" and input_kind != "linear"):
        return False
    if entry.node.tag == "switch":
        index = int(entry.node.get("index"))
        action_sets = entry.node.getparent().findall("action-set")
        return index < len(action_sets) and any(action.get("action_id") for action in action_sets[index])
    return True


class TemplateLatchList(QtWidgets.QWidget):
    """Compact list of the controls used by the linked template's latched actions."""

    def __init__(self, set_binding, parent=None):
        super().__init__(parent)
        self._set_binding = set_binding
        self.rows = {}
        self.main_layout = QtWidgets.QVBoxLayout(self)
        self.main_layout.setContentsMargins(0, 0, 0, 0)

    def refresh(self, template, bindings):
        clear_layout(self.main_layout)
        self.rows.clear()
        entries, other_inputs = [], []
        if template:
            for entry in template_inputs(mapping_tree(template.xml)):
                if _is_action_latch(entry, template.input_kind):
                    entries.append(entry)
                else:
                    other_inputs.append(entry)
        self.setVisible(bool(entries))
        if not entries:
            return other_inputs

        palette = Color()
        self.main_layout.addWidget(QStepTile("Latched inputs", font_size=12,
                                             background_color=palette.templateHeaderBackgroundColor(),
                                             foreground_color=palette.templateHeaderTextColor()))
        devices = _connected_devices()
        grid = QtWidgets.QGridLayout()
        grid.setColumnStretch(0, 1)
        grid.setColumnStretch(1, 2)
        for row, entry in enumerate(entries):
            editor = _binding_editor(entry, bindings.get(entry.key), devices, compact=True)
            self.rows[entry.key] = editor
            editor.changed.connect(partial(self._row_changed, entry.key))
            grid.addWidget(_label(entry.location), row, 0)
            grid.addWidget(editor, row, 1)
        self.main_layout.addLayout(grid)
        return other_inputs

    def _row_changed(self, key):
        editor = self.rows[key]
        if editor.valid:
            self._set_binding(key, editor.value())


class _JoystickBinding(QtWidgets.QWidget):
    changed = QtCore.Signal()

    def __init__(self, entry, binding, devices, *, compact=False):
        super().__init__()
        self.entry = entry
        self.compact = compact
        self.saved = binding if binding is not None and not binding.keys else None
        self._keyboard = binding if binding is not None and binding.keys and entry.accepts_keyboard else None
        self._listener = None
        self.devices = {key: device for key, device in devices.items() if _input_ids(device, entry.kind)}
        layout = QtWidgets.QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.device = QDataComboBox(parent=self, wheel_enabled=False, auto_adjust=False)
        self.control = QDataComboBox(parent=self, wheel_enabled=False, auto_adjust=False)
        self.device.setAccessibleName(f"Device for {entry.location}")
        self.control.setAccessibleName(f"Input for {entry.location}")
        if compact:
            for selector in (self.device, self.control):
                selector.setSizeAdjustPolicy(QtWidgets.QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
                selector.setMinimumContentsLength(12)
        layout.addWidget(self.device, 1)
        layout.addWidget(self.control, 1)
        self.listen_button = Buttons.getListenWidget(tooltip=f"Listen for {entry.kind} input")
        self.listen_button.clicked.connect(self._listen)
        self.listen_button.setEnabled(bool(self.devices))
        layout.addWidget(self.listen_button)
        self.device.addItem("Use template input", None)
        for key, device in sorted(self.devices.items(), key=lambda item: (item[1].name.casefold(), item[0])):
            self.device.addItem(device.name, key)
            self.device.setItemData(self.device.count() - 1, key, QtCore.Qt.ItemDataRole.ToolTipRole)
        if entry.accepts_keyboard:
            self.device.addItem("Keyboard", KEYBOARD_CHOICE)
            self.keyboard_picker = KeyboardInputWidget(self._current_keys, show_listen=False, parent=self)
            self.keyboard_picker.keys_selected.connect(self._set_keys)
            layout.addWidget(self.keyboard_picker)
        if self.saved is not None:
            if self.saved.device not in self.devices:
                self.device.addItem(f"Unavailable device ({self.saved.device})", self.saved.device)
            self.device.setCurrentIndex(self.device.findData(self.saved.device))
        elif self._keyboard is not None:
            self.device.setCurrentIndex(self.device.findData(KEYBOARD_CHOICE))
        self._populate_controls()
        self.device.currentIndexChanged.connect(self._device_changed)
        self.control.currentIndexChanged.connect(lambda _: self.changed.emit())
        if compact:
            self._update_tooltips()
            self.changed.connect(self._remember_selection)

    def _update_tooltips(self):
        self.device.setToolTip(self.device.currentText())
        self.control.setToolTip(self.control.currentText())

    def _remember_selection(self):
        self._update_tooltips()
        if self.valid:
            binding = self.value()
            self.saved = binding if binding is not None and not binding.keys else None
            if binding is None:
                self._keyboard = None

    def _device_changed(self):
        self._populate_controls()
        self.changed.emit()

    def _populate_controls(self):
        with QtCore.QSignalBlocker(self.control):
            self._set_controls()

    def _set_controls(self):
        key = self.device.currentData()
        device = self.devices.get(key)
        self.control.clear()
        if key == KEYBOARD_CHOICE:
            label = _key_label(self._keyboard) if self._keyboard else "Select keys…"
            self.control.addItem(label, self._keyboard)
            self.control.setEnabled(False)
            return
        if key:
            self.control.addItem("Select input…", None)
        elif self.compact:
            source = _binding_label(self.entry, self.entry.original, self.devices, compact=True)
            self.control.addItem(source, None)
        else:
            self.control.addItem("", None)
        self.control.setEnabled(bool(key))
        ids = sorted(_input_ids(device, self.entry.kind)) if device is not None else []
        for input_id in ids:
            self.control.addItem(_input_label(device, self.entry.kind, input_id), input_id)
        if key and self.saved is not None and key == self.saved.device:
            input_id = _binding_slot(self.entry, self.saved)
            if input_id not in ids:
                input_id = self.saved.input_id
                self.control.addItem(f"Unavailable {self.entry.kind} {input_id}", self.saved)
                self.control.setCurrentIndex(self.control.count() - 1)
            else:
                self.control.setCurrentIndex(self.control.findData(input_id))

    def _listen(self):
        if self._listener is not None:
            return
        listener = InputListenerWidget([InputType.to_enum(self.entry.kind)], filter_func=self._can_capture, parent=self)
        listener.setAttribute(QtCore.Qt.WidgetAttribute.WA_DeleteOnClose)
        listener.item_selected.connect(self._capture)
        listener.closed.connect(self._listen_closed)
        self._listener = listener
        util.centerDialog(listener, 300, 150, parent=self.window())
        listener.show()

    def _can_capture(self, event):
        device = self.devices.get(guid_key(event.device_guid))
        return (event.event_type == InputType.to_enum(self.entry.kind) and device is not None
                and event.identifier in _input_ids(device, self.entry.kind))

    def _capture(self, event):
        if not self._can_capture(event):
            return
        with QtCore.QSignalBlocker(self.device), QtCore.QSignalBlocker(self.control):
            self.device.setCurrentIndex(self.device.findData(guid_key(event.device_guid)))
            self._set_controls()
            self.control.setCurrentIndex(self.control.findData(event.identifier))
        self.changed.emit()

    def _listen_closed(self, accepted):
        self._listener = None

    def hideEvent(self, event):
        if self._listener is not None:
            self._listener.close()
        super().hideEvent(event)

    def _current_keys(self):
        return _keyboard_keys(self._keyboard) if self._keyboard is not None else []

    def _set_keys(self, keys):
        if keys:
            self._keyboard = _key_binding(keys)
            with QtCore.QSignalBlocker(self.device):
                self.device.setCurrentIndex(self.device.findData(KEYBOARD_CHOICE))
            self._device_changed()

    @property
    def valid(self):
        return not self.device.currentData() or self.control.currentData() is not None

    def value(self):
        device = self.device.currentData()
        input_id = self.control.currentData()
        if not device or input_id is None:
            return None
        if isinstance(input_id, InputBinding):
            return input_id
        input_guid = ""
        loopback = joystick_handling.active_loopback()
        if loopback is not None and guid_key(loopback.device.device_guid) == device:
            control = loopback.controls[InputType.to_enum(self.entry.kind)].get(input_id)
            if control is not None:
                input_guid = str(control.guid)
        return InputBinding(device, input_id, input_guid)


class _KeyboardBinding(QtWidgets.QWidget):
    changed = QtCore.Signal()
    valid = True

    def __init__(self, entry, binding, *, compact=False):
        super().__init__()
        self.entry = entry
        self.compact = compact
        self._binding = binding
        self.summary = _label("")
        self.keyboard_picker = KeyboardInputWidget(self._current_keys, parent=self)
        self.keyboard_picker.keys_selected.connect(self._set_keys)
        self.reset = QDataPushButton("Use template input", parent=self, clicked=partial(self._set_binding, None))
        layout = QtWidgets.QHBoxLayout(self) if compact else QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.summary)
        controls = QtWidgets.QHBoxLayout()
        controls.addWidget(self.keyboard_picker)
        controls.addWidget(self.reset)
        layout.addLayout(controls)
        self._set_binding(binding)

    def _current_keys(self):
        return _keyboard_keys(self._binding or self.entry.original)

    def _set_keys(self, keys):
        if keys:
            self._set_binding(_key_binding(keys))

    def _set_binding(self, binding):
        self._binding = binding
        if self.compact:
            self.summary.setText(_key_label(binding or self.entry.original))
            self.reset.setEnabled(binding is not None)
        else:
            self.summary.setText(_key_label(binding) if binding else "Using template input")
        self.changed.emit()

    def value(self):
        return self._binding


def _binding_editor(entry, binding, devices, *, compact=False):
    if entry.kind == "keyboard":
        return _KeyboardBinding(entry, binding, compact=compact)
    return _JoystickBinding(entry, binding, devices, compact=compact)


class TemplateInputDialog(QRememberDialog):
    def __init__(self, parent, template, entries, bindings):
        super().__init__("RemapTemplateInputs", width=1020, height=430, parent=parent)
        self.setWindowTitle("Edit latched template inputs")
        self.rows = {}
        layout = QtWidgets.QVBoxLayout(self)
        devices = _connected_devices()
        layout.addWidget(_label(f"Choose replacement controls for this link to “{template.name}”."))
        scroll = QtWidgets.QScrollArea(self)
        scroll.setWidgetResizable(True)
        content = QtWidgets.QWidget(scroll)
        grid = QtWidgets.QGridLayout(content)
        grid.setColumnStretch(0, 2)
        grid.setColumnStretch(1, 1)
        grid.setColumnStretch(2, 2)
        for column, heading in enumerate(("Action and input role", "Template input", "Replacement input")):
            label = _label(heading)
            font = label.font()
            font.setBold(True)
            label.setFont(font)
            grid.addWidget(label, 0, column)
        for index, entry in enumerate(entries, 1):
            row = _binding_editor(entry, bindings.get(entry.key), devices)
            row.changed.connect(self._update_ok)
            self.rows[entry.key] = row
            grid.addWidget(_label(entry.location), index, 0)
            grid.addWidget(_label(_binding_label(entry, entry.original, devices)), index, 1)
            grid.addWidget(row, index, 2)
        grid.setRowStretch(len(entries) + 1, 1)
        scroll.setWidget(content)
        layout.addWidget(scroll, 1)
        buttons = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.StandardButton.Ok |
                                             QtWidgets.QDialogButtonBox.StandardButton.Cancel)
        self.ok = buttons.button(QtWidgets.QDialogButtonBox.StandardButton.Ok)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self._update_ok()
        self.apply_window_settings()

    def _update_ok(self):
        self.ok.setEnabled(all(row.valid for row in self.rows.values()))

    def bindings(self):
        return {key: value for key, row in self.rows.items() if (value := row.value()) is not None}


def choose_template_inputs(parent, template, bindings=None, *, entries=None):
    if entries is None:
        entries = list(template_inputs(mapping_tree(template.xml)))
    if not entries:
        return {}
    bindings = bindings or {}
    dialog = TemplateInputDialog(parent, template, entries, bindings)
    try:
        if not dialog.exec():
            return None
        edited = {entry.key for entry in entries}
        return {key: binding for key, binding in bindings.items() if key not in edited} | dialog.bindings()
    finally:
        dialog.deleteLater()
