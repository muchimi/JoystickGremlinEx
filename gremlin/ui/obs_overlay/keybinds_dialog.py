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

"""Runtime overlay control keybinds dialog (physical / virtual / keyboard-mouse)."""

from __future__ import annotations

import logging

from PySide6 import QtCore, QtWidgets
from shiboken6 import Shiboken

import gremlin.joystick_handling
import gremlin.ui.ui_common
import gremlin.util
from gremlin.input_types import InputType
from gremlin.ui.ui_common import (
    Buttons,
    InputListenerWidget,
    QDataComboBox,
    QDataPushButton,
    getHContainer,
)

from .bindings import (
    overlay_button_choices,
    overlay_device_label,
    overlay_physical_devices,
    overlay_virtual_device,
    overlay_virtual_devices,
    overlay_virtual_key,
)
from .inspector import OverlayKeyCombinationWidget, _enum_radios, add_message_binding_fields, loopback_output_selector
from .model import (
    MESSAGE_INPUT_SOURCES,
    RUNTIME_BINDING_GROUPS,
    RUNTIME_BINDING_LABELS,
    RUNTIME_HOLD_ACTIONS,
    OverlayScene,
    normalize_overlay_keys,
    normalize_runtime_bindings,
    normalize_toggle_binding,
)

syslog = logging.getLogger("system")


def _alive(widget) -> bool:
    try:
        return widget is not None and Shiboken.isValid(widget)
    except Exception:
        return False


class RuntimeActionBindingEditor(QtWidgets.QWidget):
    """One action row: Physical / virtual / Keyboard-mouse + device/button dropdowns."""

    changed = QtCore.Signal()

    def __init__(self, scene: OverlayScene, page_id: str | None, action: str, parent=None):
        super().__init__(parent)
        self.scene = scene
        self.page_id = page_id
        self.action = action
        self._building = False
        self._listen_dialog = None

        root = QtWidgets.QVBoxLayout(self)
        root.setContentsMargins(0, 4, 0, 8)
        root.setSpacing(4)

        title = RUNTIME_BINDING_LABELS.get(action, action)
        if action in RUNTIME_HOLD_ACTIONS:
            title = f"{title} (hold)"
        heading = QtWidgets.QLabel(f"<b>{title}</b>", self)
        root.addWidget(heading)

        self._form = QtWidgets.QFormLayout()
        self._form.setContentsMargins(0, 0, 0, 0)
        self._form.setSpacing(4)
        root.addLayout(self._form)

        self._rebuild()

    def set_page_id(self, page_id: str | None):
        self.page_id = page_id
        self._rebuild()

    def _canvas(self) -> dict:
        return self.scene.canvas_for(self.page_id)

    def _binding(self) -> dict:
        bindings = normalize_runtime_bindings(self._canvas().get("runtime_bindings"))
        return normalize_toggle_binding(bindings.get(self.action))

    def _save(self, rebuild: bool = False, **fields):
        if self._building:
            return
        canvas = self._canvas()
        bindings = normalize_runtime_bindings(canvas.get("runtime_bindings"))
        binding = normalize_toggle_binding(bindings.get(self.action))
        binding.update(fields)
        binding = normalize_toggle_binding(binding)
        binding["input_type"] = "keyboard" if binding.get("source") == "keyboard" else "button"
        bindings[self.action] = binding
        canvas["runtime_bindings"] = bindings
        self.scene._dirty = True
        self.scene.changed.emit()
        self.changed.emit()
        if rebuild:
            self._rebuild()

    def _clear(self):
        self._save(
            rebuild=True,
            source="physical",
            device_guid="",
            device_name="",
            vjoy_id=0,
            input_id=0,
            telemetry_address="",
            osc_address="",
            keys=[],
            input_type="button",
        )

    def _listen(self, virtual_only=False):
        def _captured(event):
            if not _alive(self):
                return
            device = gremlin.joystick_handling.getDevice(event.device_guid, show_error=False)
            if device is not None and getattr(device, "disabled", False):
                return
            if bool(getattr(device, "is_virtual", False)) != virtual_only:
                return
            payload = {
                "source": "vjoy" if virtual_only else "physical",
                "device_guid": str(event.device_guid),
                "device_name": overlay_device_label(device) if device else str(event.device_guid),
                "vjoy_id": int(getattr(device, "vjoy_id", 0) or 0) if virtual_only else 0,
                "input_type": "button",
                "input_id": int(event.identifier),
                "keys": [],
            }
            self._save(rebuild=True, **payload)

        previous = self._listen_dialog
        if previous is not None:
            try:
                if Shiboken.isValid(previous):
                    previous.close()
            except Exception:
                pass
            self._listen_dialog = None
        listener = InputListenerWidget(
            [InputType.JoystickButton],
            callback=_captured,
            virtual_only=virtual_only,
            parent=self,
        )
        self._listen_dialog = listener
        listener.show()

    def _rebuild(self):
        self._building = True
        while self._form.rowCount():
            self._form.removeRow(0)

        binding = self._binding()
        source = (binding.get("source") or "physical").casefold()
        if source in ("keyboard/mouse", "mouse"):
            source = "keyboard"
        if source not in ("physical", "vjoy", "keyboard", *MESSAGE_INPUT_SOURCES):
            source = "physical"

        source_group = _enum_radios(
            [
                ("Physical", "physical"),
                ("Virtual", "vjoy"),
                ("Keyboard/mouse", "keyboard"),
                ("Game telemetry", "telemetry"),
                ("OSC", "osc"),
            ],
            source,
            lambda v: self._save(
                rebuild=True,
                source=str(v or "physical"),
                input_type="keyboard" if v == "keyboard" else "button",
            ),
            parent=self,
        )
        self._form.addRow("Source", source_group)

        if source == "keyboard":
            picker = OverlayKeyCombinationWidget(binding.get("keys") or [], parent=self)
            picker.keys_changed.connect(
                lambda keys: self._save(
                    rebuild=False,
                    keys=normalize_overlay_keys(keys),
                    input_type="keyboard",
                    source="keyboard",
                    input_id=0,
                )
            )
            self._form.addRow(picker)
        elif source in MESSAGE_INPUT_SOURCES:
            add_message_binding_fields(self._form, self, binding, source, self._save)
        else:
            device_box = QDataComboBox(self)
            device_box.addItem("(none)", 0 if source == "vjoy" else "")
            if source == "vjoy":
                for dev in overlay_virtual_devices("button"):
                    device_box.addItem(overlay_device_label(dev), gremlin.joystick_handling.virtual_device_key(dev))
                current = overlay_virtual_key(binding)
                selected = 0
                for i in range(device_box.count()):
                    if overlay_virtual_key(device_box.itemData(i) or 0) == current and bool(current):
                        selected = i
                        break
                if selected == 0 and bool(current):
                    missing = binding.get("device_name") or f"Virtual device {current}"
                    device_box.addItem(f"{missing} (missing)", current)
                    selected = device_box.count() - 1
                device_box.setCurrentIndex(selected)
            else:
                for dev in overlay_physical_devices("button"):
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
                if self._building or not _alive(self):
                    return
                if source == "vjoy":
                    try:
                        vjoy_id = overlay_virtual_key(device_box.currentData() or 0)
                    except (TypeError, ValueError):
                        vjoy_id = 0
                    if not vjoy_id:
                        self._save(
                            rebuild=True,
                            device_guid="",
                            device_name="",
                            vjoy_id=0,
                            input_id=0,
                            source=source,
                            input_type="button",
                            keys=[],
                        )
                        return
                    dev = overlay_virtual_device(vjoy_id)
                else:
                    guid = str(device_box.currentData() or "").strip()
                    if not guid:
                        self._save(
                            rebuild=True,
                            device_guid="",
                            device_name="",
                            vjoy_id=0,
                            input_id=0,
                            source=source,
                            input_type="button",
                            keys=[],
                        )
                        return
                    dev = gremlin.joystick_handling.getDevice(guid, show_error=False)
                if not dev:
                    return
                self._save(
                    rebuild=True,
                    device_name=overlay_device_label(dev),
                    device_guid=str(dev.device_guid),
                    vjoy_id=int(getattr(dev, "vjoy_id", 0) or 0) if source == "vjoy" else 0,
                    source=source,
                    input_type="button",
                )

            device_box.currentIndexChanged.connect(_device_changed)
            self._form.addRow("Device", device_box)

            listen = Buttons.getListenWidget(
                label="Listen...",
                tooltip="Assign from the next matching button",
                callback=lambda: self._listen(virtual_only=source == "vjoy"),
            )

            device = None
            if source == "vjoy":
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

            id_box = QDataComboBox(self)
            id_box.addItem("(none)", 0)
            try:
                current_id = int(binding.get("input_id") or 0)
            except (TypeError, ValueError):
                current_id = 0
            if device is None:
                current_id = 0
            found = False
            for bid, label in overlay_button_choices(device):
                id_box.addItem(label, bid)
                if int(bid) == current_id and current_id > 0:
                    id_box.setCurrentIndex(id_box.count() - 1)
                    found = True
            if not found and current_id > 0:
                id_box.addItem(f"Button {current_id}", current_id)
                id_box.setCurrentIndex(id_box.count() - 1)
            elif current_id <= 0:
                id_box.setCurrentIndex(0)

            id_box.currentIndexChanged.connect(
                lambda _i, box=id_box: self._save(
                    input_type="button",
                    input_id=int(box.currentData() if box.currentData() is not None else 0),
                    keys=[],
                )
            )
            self._form.addRow("Button", loopback_output_selector(id_box, device, InputType.JoystickButton))

            actions = QtWidgets.QHBoxLayout()
            actions.setContentsMargins(0, 0, 0, 0)
            if listen is not None:
                actions.addWidget(listen)
            clear = Buttons.getClearWidget(callback=self._clear)
            actions.addWidget(clear)
            actions.addStretch(1)
            self._form.addRow("", actions)

        self._building = False


class OverlayRuntimeKeybindsDialog(QtWidgets.QDialog):
    """Edit per-page runtime control keybinds from the overlay control panel."""

    def __init__(self, scene: OverlayScene, page_id: str | None = None, parent=None):
        super().__init__(parent)
        self.scene = scene
        self._page_id = page_id or scene.active_page_id
        self.setWindowTitle("Overlay/Web control keybinds")
        self.setWindowFlags(self.windowFlags() | QtCore.Qt.WindowStaysOnTopHint)
        self.resize(460, 640)

        root = QtWidgets.QVBoxLayout(self)
        root.setContentsMargins(10, 10, 10, 10)
        root.setSpacing(8)

        hint = QtWidgets.QLabel(
            "Assign physical, virtual, or keyboard/mouse inputs to overlay control actions. "
            "Bindings are stored on the selected page and fire while the profile is running. "
            "Nudge binds repeat while held.",
            self,
        )
        hint.setWordWrap(True)
        root.addWidget(hint)

        page_row = QtWidgets.QHBoxLayout()
        page_row.addWidget(QtWidgets.QLabel("Page", self))
        self._page_box = QtWidgets.QComboBox(self)
        for page in self.scene.pages:
            self._page_box.addItem(str(page.get("name") or "Overlay"), page.get("id"))
        idx = self._page_box.findData(self._page_id)
        if idx >= 0:
            self._page_box.setCurrentIndex(idx)
        self._page_box.currentIndexChanged.connect(self._on_page_changed)
        page_row.addWidget(self._page_box, 1)
        root.addLayout(page_row)

        scroll = QtWidgets.QScrollArea(self)
        scroll.setWidgetResizable(True)
        host = QtWidgets.QWidget(scroll)
        self._host_layout = QtWidgets.QVBoxLayout(host)
        self._host_layout.setContentsMargins(0, 0, 0, 0)
        self._host_layout.setSpacing(6)
        scroll.setWidget(host)
        root.addWidget(scroll, 1)

        self._editors: list[RuntimeActionBindingEditor] = []
        self._rebuild_editors()

        close_btn = QDataPushButton("Close", parent=self, clicked=self.accept)
        root.addWidget(getHContainer(close_btn, left_stretch=True, auto_size=True, widget_only=True))

    def _on_page_changed(self, _index: int):
        data = self._page_box.currentData()
        self._page_id = str(data) if data else self.scene.active_page_id
        for editor in self._editors:
            editor.set_page_id(self._page_id)

    def _rebuild_editors(self):
        while self._host_layout.count():
            item = self._host_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                gremlin.util.delete_widget(widget)
        self._editors.clear()
        for group_title, actions in RUNTIME_BINDING_GROUPS:
            box = QtWidgets.QGroupBox(group_title, self)
            form = QtWidgets.QVBoxLayout(box)
            form.setContentsMargins(8, 8, 8, 8)
            form.setSpacing(2)
            for action in actions:
                editor = RuntimeActionBindingEditor(self.scene, self._page_id, action, parent=box)
                form.addWidget(editor)
                self._editors.append(editor)
            self._host_layout.addWidget(box)
        self._host_layout.addStretch(1)


def open_runtime_keybinds_dialog(
    scene: OverlayScene,
    page_id: str | None = None,
    parent=None,
) -> OverlayRuntimeKeybindsDialog:
    dialog = OverlayRuntimeKeybindsDialog(scene, page_id=page_id, parent=parent)
    dialog.show()
    dialog.raise_()
    dialog.activateWindow()
    return dialog
