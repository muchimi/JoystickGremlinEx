"""Load existing Star Citizen output mappings saved before plugin command bindings."""

import logging
from typing import ClassVar

from lxml import etree
from PySide6 import QtCore, QtWidgets
from shiboken6 import Shiboken

from gremlin import shared_state
from gremlin.base_profile import AbstractFunctor
from gremlin.input_item import AbstractAction, AbstractActionWidget, InputItemMappingWidget
from gremlin.input_types import InputType
from gremlin.util import safe_read

syslog = logging.getLogger("system")


def _get_enabled_device():
    from gremlin.delivered_plugins import STAR_CITIZEN, reference_for

    profile = shared_state.current_profile
    for entry in (profile.plugins if profile is not None else ()):
        if entry.file_name and reference_for(entry.file_name) == STAR_CITIZEN:
            for instance in entry.instances:
                if instance.plugin_module is not None:
                    return instance.plugin_module.service
    return None


class MapToStarCitizenWidget(AbstractActionWidget):
    def _create_ui(self):
        self._device = _get_enabled_device()
        self.action_name = QtWidgets.QComboBox()
        self.action_name.setEditable(True)
        self.action_name.setInsertPolicy(QtWidgets.QComboBox.InsertPolicy.NoInsert)
        self.action_name.setToolTip("Game action name advertised by the local server")
        self.hold = QtWidgets.QSpinBox()
        self.hold.setRange(0, 60_000)
        self.hold.setSuffix(" ms")
        self.hold.setToolTip("Optional hold duration. Zero uses a normal press.")
        self.status = QtWidgets.QLabel()
        self.status.setTextFormat(QtCore.Qt.TextFormat.PlainText)
        self.status.setWordWrap(True)
        form = QtWidgets.QFormLayout()
        form.addRow("Game action", self.action_name)
        form.addRow("Hold duration", self.hold)
        controls = QtWidgets.QHBoxLayout()
        refresh = QtWidgets.QPushButton("Refresh Game Actions")
        refresh.setEnabled(self._device is not None)
        if self._device is not None:
            refresh.clicked.connect(self._device.refresh_actions)
        controls.addWidget(refresh)
        defaults = QtWidgets.QPushButton("Add Default Mapping…")
        defaults.clicked.connect(self._add_default_mapping)
        controls.addWidget(defaults)
        controls.addStretch()
        form.addRow(controls)
        form.addRow(self.status)
        self.main_layout.addLayout(form)
        self.action_name.lineEdit().editingFinished.connect(self._save_name)
        self.action_name.activated.connect(self._save_name)
        self.hold.valueChanged.connect(self._save_hold)
        if self._device is not None:
            self._device.status_changed.connect(self._update_status)
            self._device.actions_changed.connect(self._update_actions)
        if self._get_input_type() == InputType.JoystickAxis:
            self.action_name.setEnabled(False)
            self.hold.setEnabled(False)
            refresh.setEnabled(False)

    def _populate_ui(self):
        self.action_name.setEditText(self.action_data.action_name)
        self.hold.setValue(self.action_data.hold_ms)
        if self._device is not None:
            self._update_status(self._device.status)
            self._update_actions()
        else:
            self.status.setText("Add the Star Citizen plugin to this profile to use game commands.")

    @QtCore.Slot(str)
    def _update_status(self, status):
        self.status.setText(status)

    @QtCore.Slot()
    def _update_actions(self):
        name = self.action_name.currentText()
        with QtCore.QSignalBlocker(self.action_name), QtCore.QSignalBlocker(self.action_name.lineEdit()):
            self.action_name.clear()
            self.action_name.addItems(self._device.action_names())
            self.action_name.setEditText(name)

    @QtCore.Slot()
    def _add_default_mapping(self):
        from gremlin import delivered_plugins, user_plugin

        if shared_state.is_running:
            self.status.setText("Stop the profile before adding a default mapping.")
            return
        input_item = self.action_data.get_input_item()
        mapping = self.parentWidget()
        while mapping is not None and not isinstance(mapping, InputItemMappingWidget):
            mapping = mapping.parentWidget()
        profile = shared_state.current_profile
        if input_item is None or mapping is None or profile is None:
            return
        path = user_plugin.resolve_plugin_path(delivered_plugins.STAR_CITIZEN)
        plugin_class = user_plugin.get_plugin_class(path)
        if plugin_class is None:
            self.status.setText("Star Citizen plugin files are unavailable.")
            return
        try:
            container = plugin_class.choose_default_mapping(profile, input_item, self)
        except ValueError as error:
            self.status.setText(str(error))
            return
        if container is None:
            return

        def insert():
            if Shiboken.isValid(mapping) and shared_state.current_profile is profile and not shared_state.is_running:
                mapping.add_configured_container(container)

        QtCore.QTimer.singleShot(0, mapping, insert)

    def _save_name(self):
        self.action_data.action_name = self.action_name.currentText().strip()
        self.action_modified.emit()

    def _save_hold(self, value):
        self.action_data.hold_ms = value
        self.action_modified.emit()


class MapToStarCitizenFunctor(AbstractFunctor):
    def profile_start(self):
        device = _get_enabled_device()
        self._reported_unavailable = False
        self._sender = device.trigger if device is not None else None

    def process_event(self, event, value, extra_data=None):
        sender = getattr(self, "_sender", None)
        if (
            event.is_pressed and sender is not None and self.action_data.action_name
            and not sender(self.action_data.action_name, self.action_data.hold_ms)
        ) and not self._reported_unavailable:
            syslog.warning("Star Citizen action unavailable: %s", self.action_data.action_name)
            self._reported_unavailable = True
        return True


class MapToStarCitizen(AbstractAction):
    name = "Map to Star Citizen"
    tag = "map-to-star-citizen"
    legacy_only = True
    hint = "Trigger a game action supported by the local Star Citizen server"
    default_button_activation = (True, False)
    input_types: ClassVar[list[InputType]]  = [
        InputType.JoystickAxis, InputType.JoystickButton, InputType.JoystickHat, InputType.Keyboard, InputType.KeyboardLatched,
        InputType.OpenSoundControl, InputType.Midi, InputType.State, InputType.StreamDeck, InputType.ModeControl,
    ]
    functor = MapToStarCitizenFunctor
    widget = MapToStarCitizenWidget

    def __init__(self, parent, extra_data=None):
        super().__init__(parent, extra_data=extra_data)
        self.action_name = ""
        self.hold_ms = 0

    def icon(self):
        return "mdi.rocket-launch"

    def requires_virtual_button(self):
        return False

    def _is_valid(self):
        return bool(self.action_name)

    def _parse_xml(self, node, data=None, extra_data=None):
        self.action_name = node.get("action-name", "").strip()
        self.hold_ms = max(0, min(60_000, safe_read(node, "hold-ms", int, 0)))

    def _generate_xml(self):
        return etree.Element(self.tag, {"action-name": self.action_name, "hold-ms": str(self.hold_ms)})


version = 1
name = "map-to-star-citizen"
create = MapToStarCitizen
