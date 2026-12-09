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

from PySide6 import QtCore, QtGui, QtWidgets

import gremlin.keyboard
import gremlin.util
from gremlin.ui import virtual_keyboard
from gremlin.ui.keyboard_input import KeyboardInputWidget
from gremlin.ui.ui_common import (
    Buttons,
    QHorizontalLine,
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
        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(QtWidgets.QLabel("<b>Current key combination:</b>"))
        self._display, self._display_layout = getHContainer()
        sample = virtual_keyboard.QKeyWidget()
        self._display.setMinimumHeight(int(sample.desiredHeight) + 4)
        layout.addWidget(self._display)
        layout.addWidget(QHorizontalLine())
        picker = KeyboardInputWidget(lambda: self._keys, offer_both=True, parent=self)
        picker.listen_started.connect(self._listen_started)
        picker.listen_preview.connect(self._preview_keys)
        picker.listen_finished.connect(self._listen_closed)
        picker.keys_selected.connect(self._apply_keys)
        clear = Buttons.getClearWidget(callback=self._clear)
        actions = getHContainer([clear, picker], widget_only=True)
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

    def _listen_started(self):
        self._preview = []
        self._populate()

    def _preview_keys(self, keys):
        self._preview = self._unique_keys(keys)
        self._populate()

    def _listen_closed(self, accepted):
        self._preview = None
        self._populate()
