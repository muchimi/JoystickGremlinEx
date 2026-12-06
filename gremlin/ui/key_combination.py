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

"""Shared keyboard and mouse combination picker for mappings and overlays."""

import weakref

from PySide6 import QtCore, QtGui, QtWidgets

import gremlin.keyboard
import gremlin.shared_state
import gremlin.util
from gremlin.input_types import InputType
from gremlin.ui import virtual_keyboard
from gremlin.ui.ui_common import (
    Buttons,
    Color,
    InputListenerWidget,
    QHorizontalLine,
    QIconPushButton,
    QWarningWidget,
    getHContainer,
)


class KeyCombinationWidget(QtWidgets.QWidget):
    """Edit a keyboard and mouse output combination."""

    keys_changed = QtCore.Signal(object)

    def __init__(self, keys=None, parent=None):
        super().__init__(parent)
        self._keys = []
        self._preview = None
        self._listen_dialog = None
        self._keyboard_dialog = None
        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(QtWidgets.QLabel("<b>Current key combination:</b>"))
        self._display, self._display_layout = getHContainer()
        sample = virtual_keyboard.QKeyWidget()
        self._display.setMinimumHeight(int(sample.desiredHeight) + 4)
        layout.addWidget(self._display)
        layout.addWidget(QHorizontalLine())
        listen = Buttons.getListenWidget(callback=lambda: self._listen(False))
        listen.setToolTip("Listen for a single keyboard or mouse input.")
        listen_multi = Buttons.getListenWidget(
            label="Listen (multi)",
            callback=lambda: self._listen(True),
        )
        listen_multi.setToolTip("Listen for multiple inputs. Click OK when done.")
        clear = Buttons.getClearWidget(callback=self._clear)
        select = QIconPushButton("Select...")
        select.setIcon(gremlin.util.load_icon("mdi.keyboard-settings-outline", qta_color=Color().listenColor()))
        select.setToolTip("Select keys using the virtual keyboard")
        select.setFixedHeight(24)
        select.clicked.connect(self._select)
        actions = getHContainer([clear, listen, listen_multi, select], widget_only=True)
        layout.addWidget(actions)
        self.set_keys(keys)

    @staticmethod
    def _unique_keys(keys):
        result = []
        for key in keys or ():
            if isinstance(key, gremlin.keyboard.Key) and key not in result:
                result.append(key)
        return result

    def set_keys(self, keys):
        self._keys = self._unique_keys(keys)
        self._populate()

    def _populate(self):
        gremlin.util.clear_layout(self._display_layout)
        keys = self._keys if self._preview is None else self._preview
        if not keys:
            self._display_layout.addWidget(QWarningWidget("No input selected. Please select at least one input."))
            self._display_layout.addStretch()
            return
        for key in keys:
            widget = virtual_keyboard.QKeyWidget()
            widget.key = key
            icon = gremlin.keyboard.KeyMap.icon(key)
            name = gremlin.keyboard.KeyMap.get_name(key)
            tooltip = gremlin.keyboard.KeyMap.get_description(key)
            if icon:
                widget.setIcon(icon)
            if name:
                widget.setText(name)
            if tooltip:
                widget.setToolTip(tooltip)
            widget.keySize = 2
            widget.autoSize = True
            if self._preview is None:
                widget.right_clicked.connect(self._key_menu)
            self._display_layout.addWidget(widget)
        self._display_layout.addStretch()

    def _emit(self):
        self.keys_changed.emit(list(self._keys))

    def _clear(self):
        self._keys = []
        self._populate()
        self._emit()

    def _apply_keys(self, keys):
        self._preview = None
        self.set_keys(gremlin.keyboard.sort_keys(self._unique_keys(keys)))
        self._emit()

    def _key_menu(self, widget):
        action = QtGui.QAction("Delete", self)
        action.triggered.connect(lambda: self._delete_key(widget))
        menu = QtWidgets.QMenu(self)
        menu.addAction(action)
        menu.exec(QtGui.QCursor.pos())

    def _delete_key(self, widget):
        key = getattr(widget, "key", None)
        if key in self._keys:
            self._keys.remove(key)
            self._populate()
            self._emit()

    def _listen(self, multi_keys: bool):
        if self._listen_dialog is not None:
            return
        listener = InputListenerWidget(
            [InputType.Keyboard, InputType.Mouse],
            return_kb_event=False,
            multi_keys=multi_keys,
            parent=self,
        )
        self._listen_dialog = listener
        self._preview = []
        self._populate()
        listener.keyInput.connect(self._preview_keys)
        listener.item_selected.connect(self._preview_keys)
        listener.closed.connect(self._listen_closed)
        listener.show()

    def _preview_keys(self, keys):
        if self._preview is None:
            return
        if isinstance(keys, gremlin.keyboard.Key):
            keys = [keys]
        for key in self._unique_keys(keys):
            if key not in self._preview:
                self._preview.append(key)
        self._populate()

    def _listen_closed(self, accepted):
        self._listen_dialog = None
        keys, self._preview = self._preview, None
        if accepted and keys:
            self._apply_keys(keys)
        else:
            self._populate()

    def hideEvent(self, event):
        for dialog in (self._listen_dialog, self._keyboard_dialog):
            if dialog is not None:
                dialog.close()
        super().hideEvent(event)

    def _select(self):
        from gremlin.ui.virtual_keyboard import InputKeyboardDialog

        if self._keyboard_dialog is not None:
            return
        dialog = InputKeyboardDialog(sequence=list(self._keys), parent=self)
        dialog_ref = weakref.ref(dialog)  # avoid dialog -> lambda -> dialog cycle
        dialog.accepted.connect(lambda: self._apply_keys(dialog_ref().keys) if dialog_ref() else None)
        dialog.closed.connect(self._select_closed)
        dialog.setModal(True)
        self._keyboard_dialog = dialog
        gremlin.shared_state.push_suspend_ui_keyinput()
        dialog.showNormal()

    def _select_closed(self):
        self._keyboard_dialog = None
        try:
            gremlin.shared_state.pop_suspend_ui_keyinput()
        except Exception:
            pass


