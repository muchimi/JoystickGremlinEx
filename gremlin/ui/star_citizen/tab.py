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

"""UI for the star citizen device"""

import logging
from pathlib import Path
from threading import Thread

from PySide6 import QtCore, QtWidgets

from gremlin import shared_state
from gremlin.base_classes import AbstractCallbackModel
from gremlin.config import Configuration
from gremlin.input_item import AdvancedInputItemListModel, BaseDeviceTabWidget, InputItem, InputItemWidget
from gremlin.input_types import InputType
from gremlin.ui.ui_common import (
    Buttons,
    Icons,
    QDataLineEdit,
    QDataPushButton,
    QIconPushButton,
    QRememberDialog,
    QWarningWidget,
    QWrapableLabel,
    getHContainer,
)

from . import DEVICE_NAME, available_buttons, built_in_buttons, get_device, telemetry_backend, update_button_summary
from .installation import choose_build_file

syslog = logging.getLogger("system")
_TELEMETRY_EXECUTABLE = Path("Bin64", "StarCitizen.exe")


def _input_name(item):
    definition = available_buttons().get(item.input_id) or built_in_buttons().get(item.input_id)
    return definition.label if definition else f"Telemetry input {item.input_id}"


def prepare_inputs(device, profile, mode):
    """Populate profile modes with the telemetry inputs, reusing saved items."""
    device_profile = profile.get_device_modes(device.device_guid, device.device_type, device.name)
    buttons = available_buttons()
    for mode_name in dict.fromkeys([*profile.get_modes(), mode]):
        mode_node = device_profile.ensure_mode_exists(mode_name)
        for button_id in buttons:
            item = mode_node.getInputItem(InputType.StarCitizen, button_id)
            if item is None:
                item = InputItem(mode_node, input_type=InputType.StarCitizen, input_id=button_id)
                mode_node.addInputItem(item)
            item.setInputNameHandler(_input_name)
    profile.setFilterDefaults(device.device_guid)
    settings = profile.settings
    defaults = settings.getDefaultFilterMap().get(device.device_id, {}).get(InputType.StarCitizen, {})
    visible = settings.getFilterMap().get(device.device_id, {}).get(InputType.StarCitizen, {})
    for button_id in buttons.keys() - defaults.keys():
        settings.setDefaultInputVisible(device.device_guid, InputType.StarCitizen, button_id, True)
        if button_id not in visible:
            settings.setInputVisible(device.device_guid, InputType.StarCitizen, button_id, True)


class _SchemaRefresh(QtCore.QObject):
    finished = QtCore.Signal(str, object, object, str)

    def run(self, path):
        try:
            backend = telemetry_backend()
            if backend is None:
                raise ValueError("The delivered Star Citizen plugin is unavailable.")
            schema, catalog = backend.read_telemetry_schema(path)
        except Exception as error:
            syslog.warning("Could not refresh Star Citizen telemetry from %s: %s", path, error)
            self.finished.emit(path, None, None, str(error))
        else:
            self.finished.emit(path, schema, catalog, "")


class StarCitizenConfigurationDialog(QRememberDialog):
    def __init__(self, tab):
        super().__init__(self.__class__.__name__, width=560, height=160, parent=tab)
        self.setWindowTitle("Configure Star Citizen")
        self._tab = tab
        self._config = Configuration()

        options = self._config.star_citizen_telemetry_schema
        folder = options.get("installation_folder")
        if not folder and options.get("executable"):
            folder = str(Path(options["executable"]).absolute().parent.parent)
        self._folder = QDataLineEdit(folder or "")
        self._folder.setReadOnly(True)
        self._folder.setPlaceholderText("Select a Star Citizen build folder")
        self._browse_button = Buttons.getFolderWidget(tooltip="Choose the Star Citizen installation folder")
        self._browse_button.clicked.connect(self._browse)
        folder_row = getHContainer([self._folder, self._browse_button], label="Installation folder", widget_only=True)

        self._refresh_button = QDataPushButton(
            "Refresh Telemetry Inputs", tooltip="Load telemetry inputs from the selected game build",
        )
        self._refresh_button.clicked.connect(self._refresh)
        close_button = QDataPushButton("Close")
        close_button.clicked.connect(self.reject)
        button_row = getHContainer([self._refresh_button, "||", getHContainer([close_button], auto_size=True, widget_only=True)], widget_only=True)

        self._status = QWrapableLabel()
        self._status.setTextFormat(QtCore.Qt.TextFormat.PlainText)
        self._status.setWordWrap(True)
        layout = QtWidgets.QVBoxLayout(self)
        layout.addWidget(folder_row)
        layout.addWidget(self._status)
        layout.addStretch()
        layout.addWidget(button_row)
        self.set_refresh_state(tab._schema_status_message, tab._schema_refresh_pending)

    def set_refresh_state(self, message, pending):
        self._browse_button.setEnabled(not pending)
        self._refresh_button.setEnabled(not pending and bool(self._folder.text()))
        self._status.setText(message)
        self._status.setVisible(bool(message))

    @QtCore.Slot()
    def _browse(self):
        previous = Path(self._folder.text()) / _TELEMETRY_EXECUTABLE if self._folder.text() else None
        path = choose_build_file(self, _TELEMETRY_EXECUTABLE, previous)
        if path is not None:
            folder = str(path.parent.parent)
            options = dict(self._config.star_citizen_telemetry_schema, installation_folder=folder)
            self._config.star_citizen_telemetry_schema = options
            self._folder.setText(folder)
            self._tab._set_refresh_status("Refresh telemetry inputs to use this build.")

    @QtCore.Slot()
    def _refresh(self):
        if self._folder.text():
            self._tab._refresh_telemetry(Path(self._folder.text()) / _TELEMETRY_EXECUTABLE)


class StarCitizenInputItemModel(AdvancedInputItemListModel):
    def __init__(self, profile, device_guid, mode):
        super().__init__(
            profile=profile,
            device_guid=device_guid,
            mode=mode,
            allowed_types=[InputType.StarCitizen],
            custom_load_handler=self._load_inputs,
        )

    def _load_inputs(self, model):
        inputs = self._profile.registry.getInputItems(self._device_guid, self.mode, InputType.StarCitizen)
        buttons = available_buttons()
        AbstractCallbackModel.clear(model, emit=False)
        model.setItems(
            sorted(
                (item for item in inputs if item.input_id in buttons),
                key=lambda item: (not buttons[item.input_id].address.endswith("/state"), item.input_id),
            ),
            emit=False,
        )
        model.trigger()

    def _handle_custom_filter(self, item, filter=AdvancedInputItemListModel.DEFAULT_FILTER):
        if not self._profile.settings.getInputVisible(item.device_guid, item.input_type, item.input_id):
            return False
        text = self._search_string_map[filter]
        definition = available_buttons().get(item.input_id)
        return definition is not None and (not text or text in definition.label.casefold() or text in definition.address)


class StarCitizenInputItemWidget(InputItemWidget):
    def __init__(self, input_item, index, service, parent=None):
        super().__init__(
            input_item=input_item,
            model_index=index,
            data=input_item,
            get_state_callback=lambda: input_item.input_id in service.preview_held_buttons,
            parent=parent,
        )
        self.definition = service.buttons[input_item.input_id]
        self.setIcon("mdi.rocket-launch")
        self.setToolTip(self.definition.address)
        self.disable_edit()
        self.disable_close()
        self.create_action_icons(input_item)
        self._service = service
        self._pulse_timer = QtCore.QTimer(self)
        self._pulse_timer.setSingleShot(True)
        self._pulse_timer.setInterval(250)
        self._pulse_timer.timeout.connect(self._clear_pulse)
        service.input_preview_changed.connect(self._update_indicator)

        self._current = QtWidgets.QLabel()
        self.addWidget(self._current)
        service.snapshot_changed.connect(self._update_snapshot)
        Configuration().changed.connect(self._config_changed)
        self._update_value_visibility()

    def _cleanup_ui(self):
        self._service.snapshot_changed.disconnect(self._update_snapshot)
        self._service.input_preview_changed.disconnect(self._update_indicator)
        Configuration().changed.disconnect(self._config_changed)
        self._pulse_timer.stop()
        super()._cleanup_ui()

    @QtCore.Slot(object, object)
    def _update_indicator(self, pulse_buttons, held_buttons):
        button = self.definition.button
        if button in pulse_buttons:
            self._pulse_timer.start()
        if self.button_repeater_widget is not None:
            self.button_repeater_widget.setState(button in held_buttons or self._pulse_timer.isActive())

    @QtCore.Slot()
    def _clear_pulse(self):
        if self.button_repeater_widget is not None:
            self.button_repeater_widget.setState(self.definition.button in self._service.preview_held_buttons)

    @QtCore.Slot(str, object)
    def _config_changed(self, field, _value):
        if field in ("verbose", "verbose_mode"):
            self._update_value_visibility()

    def _update_value_visibility(self):
        label = self._current
        if label is None:
            return
        show_value = Configuration().verbose_mode_star_citizen
        label.setVisible(show_value)
        if show_value:
            self._update_snapshot(self._service.snapshot)

    @QtCore.Slot(object)
    def _update_snapshot(self, snapshot):
        label = self._current
        if label is None or label.isHidden():
            return
        value = snapshot[1].get(self.definition.field) if snapshot else None
        label.setText(f"Current value  {value.replace('-', ' ')}" if value else "Current value unavailable")


class StarCitizenDeviceTabWidget(BaseDeviceTabWidget):
    def __init__(self, device, profile, mode, parent=None):
        self.device_guid = device.device_guid
        self._input_dirty = False
        prepare_inputs(device, profile, mode)
        super().__init__(
            device=device,
            profile=profile,
            mode=mode,
            object_name=DEVICE_NAME,
            enable_filter=True,
            custom_input_widget_callback=self._create_input_widget,
            blank_input_message="No matching telemetry inputs.",
            parent=parent,
        )
        self._service = get_device()
        self.model = StarCitizenInputItemModel(profile, device.device_guid, mode)
        self.setInputItemListModel(self.model)

        warning_widget = QWarningWidget("Experimental Star Citizen support")
        self.addLeftPanelHeaderWidget(warning_widget)

        status = QtWidgets.QLabel(self._service.status)
        status.setWordWrap(True)
        self._service.status_changed.connect(status.setText)
        self.addLeftPanelHeaderWidget(status)

        self._ship = QtWidgets.QLabel()
        self._ship.setTextFormat(QtCore.Qt.TextFormat.PlainText)
        self._service.snapshot_changed.connect(self._update_ship)
        self._update_ship(self._service.snapshot)
        self.addLeftPanelHeaderWidget(self._ship)

        search = QtWidgets.QLineEdit()
        search.setPlaceholderText("Search telemetry inputs")
        search.setClearButtonEnabled(True)
        search.textChanged.connect(self.model.setSearchString)
        self.addLeftPanelHeaderWidget(search)

        filter_button = QDataPushButton("Filter Inputs…")
        filter_button.clicked.connect(self._show_input_filter)
        configure_button = QIconPushButton(
            text="Configure…", icon=Icons.gearIcon(), icon_size=18,
            tooltip="Configure the Star Citizen installation and refresh telemetry inputs",
        )
        configure_button.clicked.connect(self._show_configuration)
        self.addLeftPanelHeaderWidget(getHContainer([configure_button, filter_button, "||"], widget_only=True))

        self._configuration_dialog = None
        self._schema_status_message = ""
        self._schema_refresh_pending = False
        self._schema_refresh = _SchemaRefresh()
        self._schema_refresh.finished.connect(self._apply_schema, QtCore.Qt.ConnectionType.QueuedConnection)
        self.model.refresh()

    @QtCore.Slot()
    def _show_configuration(self):
        dialog = StarCitizenConfigurationDialog(self)
        self._configuration_dialog = dialog
        try:
            dialog.exec()
        finally:
            self._configuration_dialog = None
            dialog.deleteLater()

    def _refresh_telemetry(self, path):
        if self._schema_refresh_pending:
            return
        self._service.refresh_actions()
        if shared_state.is_running:
            self._set_refresh_status("Stop the profile before refreshing telemetry inputs.")
            return

        self._set_refresh_status("Reading the game build’s telemetry schema…", pending=True)
        Thread(target=self._schema_refresh.run, args=(str(path),), name="Star Citizen schema", daemon=True).start()

    def _set_refresh_status(self, message, pending=False):
        self._schema_status_message = message
        self._schema_refresh_pending = pending
        if self._configuration_dialog is not None:
            self._configuration_dialog.set_refresh_state(message, pending)

    @QtCore.Slot(str, object, object, str)
    def _apply_schema(self, path, schema, catalog, error):
        if catalog is None:
            self._set_refresh_status(f"Telemetry refresh failed. {error}")
            return
        if shared_state.is_running:
            self._set_refresh_status("Stop the profile before refreshing telemetry inputs.")
            return

        previous = self._service.buttons
        config = Configuration()
        labels = dict(config.star_citizen_telemetry_schema.get("retired_labels", {}))
        builtin_buttons = built_in_buttons()
        labels.update(
            (str(button_id), item.label)
            for button_id, item in previous.items()
            if button_id not in catalog.buttons and button_id not in builtin_buttons
        )
        selected = self.getSelectedInputItem()
        device_node = self.profile.getDeviceNode(self.device_guid)
        unavailable = [
            item
            for mode in device_node.modes.values()
            for button_id, item in mode.config.get(InputType.StarCitizen, {}).items()
            if button_id not in catalog.buttons and item is not None
        ]
        config.star_citizen_telemetry_schema = {
            **config.star_citizen_telemetry_schema,
            "executable": path,
            "descriptor": schema.hex(),
            "retired_labels": labels,
        }
        self._service.set_input_catalog(catalog)
        update_button_summary(self.device, catalog.buttons)
        prepare_inputs(self.device, self.profile, self.model.mode)
        if selected is not None and selected.input_id not in catalog.buttons:
            self.setLastSelectedInputItem(None)
            self.setLastSelectedWidget(None)
            self.showBlank()
        for item in unavailable:
            self.clearInputItemMappingWidget(item)
        self.model.refresh()

        stale = [item for item in unavailable if item.hasContainers]
        kept = len(stale)
        if stale:
            dialog = QtWidgets.QMessageBox(self._configuration_dialog or self)
            dialog.setWindowTitle("Remove Unavailable Star Citizen Mappings")
            dialog.setText(f"{len(stale)} mapped inputs in this profile are unavailable in the selected game build.")
            dialog.setInformativeText("Remove their mappings from the profile?")
            dialog.setDetailedText("\n".join(
                f"{item.profile_mode} — {labels.get(str(item.input_id)) or _input_name(item)}"
                for item in stale
            ))
            dialog.setStandardButtons(QtWidgets.QMessageBox.StandardButton.Yes | QtWidgets.QMessageBox.StandardButton.No)
            dialog.setDefaultButton(QtWidgets.QMessageBox.StandardButton.No)
            if dialog.exec() == QtWidgets.QMessageBox.StandardButton.Yes and not shared_state.is_running:
                for item in stale:
                    self.profile.registry.removeInputItem(item)
                kept = 0
            dialog.deleteLater()

        message = f"{len(catalog.buttons)} telemetry inputs available."
        if kept:
            message += f" Kept {kept} unavailable mapped inputs in the profile."
        elif stale:
            message += f" Removed {len(stale)} unavailable mapped inputs. Save the profile to keep these changes."
        self._set_refresh_status(message)

    @QtCore.Slot()
    def _show_input_filter(self):
        from gremlin.ui.joystick_device import JoystickFilterDialog

        dialog = JoystickFilterDialog(self.device_guid, parent=self)
        try:
            if dialog.exec() == QtWidgets.QDialog.DialogCode.Accepted:
                self.model.refresh()
        finally:
            dialog.deleteLater()

    def _create_input_widget(self, list_view, index, identifier, data, parent=None):
        return StarCitizenInputItemWidget(identifier.input_item, index, self._service, parent)

    @QtCore.Slot(object)
    def _update_ship(self, snapshot):
        if snapshot:
            name, class_name = snapshot[0]
            self._ship.setText(class_name or name or "Vehicle telemetry available")
        else:
            self._ship.setText("Waiting for vehicle telemetry")

    def set_mode(self, mode):
        if mode != self.model.mode:
            prepare_inputs(self.device, self.profile, mode)
            self.model.mode = mode
