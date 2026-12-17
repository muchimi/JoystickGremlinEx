"""Manual selection of hardware buttons and named momentary inputs."""

from PySide6 import QtCore, QtWidgets

from gremlin import shared_state, util
from gremlin.input_types import InputType
from gremlin.momentary_input import MomentaryBinding, PROFILE_INPUT_TYPES, profile_inputs
from gremlin.types import MouseButton
from gremlin.ui.keyboard_input import KeyboardInputWidget
from gremlin.ui.ui_common import Buttons, InputListenerWidget, QDataComboBox, QJoystickSelectorWidget


class MomentaryInputSelector(QtWidgets.QWidget):
    selectionChanged = QtCore.Signal()

    def __init__(self, parent=None, *, allow_hat=False):
        super().__init__(parent)
        self._key = None
        self.source = QDataComboBox()
        self.source.addItem("Joystick / Loopback", InputType.JoystickButton)
        self.source.addItem("Keyboard / Mouse", InputType.KeyboardLatched)
        for kind, (label, _) in PROFILE_INPUT_TYPES.items():
            self.source.addItem(label, kind)

        layout = QtWidgets.QVBoxLayout(self)
        row = QtWidgets.QHBoxLayout()
        row.addWidget(QtWidgets.QLabel("Source"))
        row.addWidget(self.source)
        layout.addLayout(row)

        kinds = [InputType.JoystickButton, InputType.JoystickHat] if allow_hat else [InputType.JoystickButton]
        self.joystick = QJoystickSelectorWidget(input_types=kinds)
        self.joystick.selectionChanged.connect(self.selectionChanged)
        self.joystick.device_selector_widget.currentIndexChanged.connect(self.selectionChanged)
        layout.addWidget(self.joystick)

        self.keyboard = KeyboardInputWidget(get_keys=lambda: [self._key], single=True, show_listen=False)
        self.keyboard.keys_selected.connect(self._select_key)
        self.key_label = QtWidgets.QLabel("No key or mouse button selected")
        self.keyboard.layout().addWidget(self.key_label)
        layout.addWidget(self.keyboard)

        self.items = QDataComboBox()
        self.items.currentIndexChanged.connect(self.selectionChanged)
        layout.addWidget(self.items)
        self.source.currentIndexChanged.connect(self._source_changed)
        self._source_changed()

    def _source_changed(self):
        kind = self.source.currentData()
        self.joystick.setVisible(kind == InputType.JoystickButton)
        self.keyboard.setVisible(kind == InputType.KeyboardLatched)
        self.items.setVisible(kind in PROFILE_INPUT_TYPES)
        with QtCore.QSignalBlocker(self.items):
            self.items.clear()
            if kind in PROFILE_INPUT_TYPES:
                for item in sorted(profile_inputs(kind), key=lambda item: item.display_name.casefold()):
                    self.items.addItem(item.display_name, item)
        self.selectionChanged.emit()

    def _select_key(self, keys):
        self._key = keys[0] if keys else None
        if self._key is None:
            self.key_label.setText("No key or mouse button selected")
        elif self._key.is_mouse and self._key.mouse_button not in (
            MouseButton.Left, MouseButton.Right, MouseButton.Middle, MouseButton.Back, MouseButton.Forward,
        ):
            self._key = None
            self.key_label.setText("Choose a mouse button that can be held.")
        else:
            self.key_label.setText(self._key.name)
        self.selectionChanged.emit()

    def selected_input(self):
        kind = self.source.currentData()
        if kind == InputType.JoystickButton:
            device, input_type, index = self.joystick.getSelectionData()
            if device is not None and index is not None:
                return device.device_guid, input_type, index, device.is_virtual
        elif kind == InputType.KeyboardLatched:
            if self._key is not None:
                return shared_state.keyboard_tab_guid, kind, self._key, False
        elif (item := self.items.currentData()) is not None:
            return getattr(item, "device_guid", None) or PROFILE_INPUT_TYPES[kind][1], kind, item, True
        return None


class MomentaryBindingWidget(QtWidgets.QWidget):
    """The common Listen and Choose input control for a momentary latch."""

    bindingChanged = QtCore.Signal(object)

    def __init__(self, binding=None, *, allow_hat=False, filter_func=None, parent=None):
        super().__init__(parent)
        self.allow_hat = allow_hat
        self.filter_func = filter_func
        self._listener = None
        layout = QtWidgets.QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.label = QtWidgets.QLabel()
        layout.addWidget(self.label)
        self.listen_button = Buttons.getListenWidget(callback=self._listen, tooltip="Listen or choose a momentary input.")
        self.clear_button = Buttons.getClearWidget(callback=self._clear, tooltip="Clear the input binding.")
        layout.addWidget(self.listen_button)
        layout.addWidget(self.clear_button)
        layout.addStretch()
        self.set_binding(binding)

    def set_binding(self, binding, *, fallback="Unassigned"):
        self.label.setText(binding.label() if binding is not None else fallback)
        self.clear_button.setEnabled(binding is not None or fallback != "Unassigned")

    def _listen(self, _widget=None):
        if self._listener is not None:
            return
        kinds = [InputType.JoystickButton, InputType.JoystickHat] if self.allow_hat else [InputType.JoystickButton]
        listener = InputListenerWidget(
            kinds, filter_func=self.filter_func, callback=self._selected,
            manual_selection=True, momentary_selection=True, parent=self,
        )
        self._listener = listener
        listener.setAttribute(QtCore.Qt.WidgetAttribute.WA_DeleteOnClose)
        listener.closed.connect(self._listen_closed)
        util.centerDialog(listener, parent=self.window())
        listener.show()

    def _listen_closed(self, _accepted):
        self._listener = None

    def _selected(self, event):
        binding = MomentaryBinding.from_event(event)
        self.set_binding(binding)
        self.bindingChanged.emit(binding)

    def _clear(self, _widget=None):
        self.set_binding(None)
        self.bindingChanged.emit(None)

    def hideEvent(self, event):
        if self._listener is not None:
            self._listener.close()
        super().hideEvent(event)
