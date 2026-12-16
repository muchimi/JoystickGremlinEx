"""Shared listen and virtual-keyboard controls for keyboard bindings."""

from PySide6 import QtCore, QtWidgets

from gremlin import keyboard, shared_state, util
from gremlin.input_types import InputType
from gremlin.ui.ui_common import Buttons, InputListenerWidget


class KeyboardInputWidget(QtWidgets.QWidget):
    """Emit raw Key objects from either physical capture or virtual selection."""

    keys_selected = QtCore.Signal(list)
    listen_started = QtCore.Signal()
    listen_preview = QtCore.Signal(list)
    listen_finished = QtCore.Signal(bool)
    selection_finished = QtCore.Signal()

    def __init__(self, get_keys=None, *, allow_mouse=True, single=False,
                 offer_both=False, show_select=True, show_listen=True, parent=None):
        super().__init__(parent)
        self._get_keys = get_keys
        self._allow_mouse = allow_mouse
        self._single = single
        self._listener = None
        self._picker = None
        self._listen_result = None
        layout = QtWidgets.QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        if show_listen:
            self.listen_button = Buttons.getListenWidget()
            self.listen_button.clicked.connect(lambda: self.listen(multi=not (single or offer_both)))
            layout.addWidget(self.listen_button)
            if offer_both:
                listen_multi = Buttons.getListenWidget(label="Listen (multi)")
                listen_multi.clicked.connect(lambda: self.listen())
                layout.addWidget(listen_multi)
        if show_select:
            self.select_button = Buttons.getKeyboardWidget(label="Select Keys")
            self.select_button.clicked.connect(lambda: self.select())
            layout.addWidget(self.select_button)

    def listen(self, *, multi=True):
        if self._listener is not None or self._picker is not None:
            return
        types = [InputType.Keyboard]
        if self._allow_mouse:
            types.append(InputType.Mouse)
        listener = InputListenerWidget(types, multi_keys=multi, parent=self)
        listener.setAttribute(QtCore.Qt.WidgetAttribute.WA_DeleteOnClose)
        self._listener = listener
        self._listen_result = None
        listener.item_selected.connect(self._remember_keys)
        listener.keyInput.connect(self.listen_preview)
        listener.closed.connect(self._finish_listen)
        self.listen_started.emit()
        util.centerDialog(listener, 300, 150, parent=self.window())
        listener.show()

    def _remember_keys(self, keys):
        self._listen_result = keyboard.sort_keys([key.duplicate() for key in keys if key is not None])

    def _finish_listen(self, accepted):
        self._listener = None
        keys, self._listen_result = self._listen_result, None
        if accepted and keys:
            self.keys_selected.emit(keys)
        self.listen_finished.emit(accepted)

    def select(self, keys=None):
        from gremlin.ui.virtual_keyboard import InputKeyboardDialog

        if self._listener is not None or self._picker is not None:
            return
        if keys is None and self._get_keys is not None:
            keys = self._get_keys()
        dialog = InputKeyboardDialog(
            sequence=[key for key in keys or () if key is not None], parent=self, select_single=self._single,
            allow_modifiers=not self._single, allow_mouse=self._allow_mouse,
        )
        self._picker = dialog
        dialog.setAttribute(QtCore.Qt.WidgetAttribute.WA_DeleteOnClose)
        dialog.finished.connect(self._finish_select)
        shared_state.push_suspend_ui_keyinput()
        dialog.open()

    def _finish_select(self, result):
        dialog, self._picker = self._picker, None
        shared_state.pop_suspend_ui_keyinput()
        if result == QtWidgets.QDialog.DialogCode.Accepted:
            self.keys_selected.emit(keyboard.sort_keys(dialog.keys or ()))
        self.selection_finished.emit()

    def hideEvent(self, event):
        if self._listener is not None:
            self._listener.close()
        if self._picker is not None:
            self._picker.reject()
        super().hideEvent(event)
