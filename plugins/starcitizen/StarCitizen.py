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


"""Map Star Citizen telemetry events and held states in a GEX profile."""

from functools import partial
from threading import Thread
from uuid import uuid4

from lxml import etree
from PySide6 import QtCore, QtWidgets

from gremlin import shared_state
from gremlin.config import Configuration
from gremlin.event_handler import EventHandler, EventListener
from gremlin.ui.ui_common import AutoSize, QDataComboBox, QDataPushButton
from gremlin.ui.user_plugin_management import AbstractPluginModule, pluginPanelWidget
from gremlin.util import read_bool, safe_read

from . import starcitizen_telemetry
from .configuration import SchemaRefresh, StarCitizenConfigurationDialog
from .mapping import choose_default_mapping
from .starcitizen_commands import CommandDialog, add_default_mapping
from .starcitizen_panels import PAGES, install_panels, open_page
from .starcitizen_telemetry import (
    BUTTONS,
    TELEMETRY_COMMANDS,
    acquire_client,
    available_buttons,
    release_client,
)


class StarCitizenPanel(pluginPanelWidget):
    """configuration panel for the plugin"""

    def __init__(self, plugin):
        super().__init__("Star Citizen")
        self._plugin = plugin
        self._configuration_dialog = None
        self._schema_status_message = ""
        self._schema_refresh_pending = False
        self._schema_refresh = SchemaRefresh(self)
        self._schema_refresh.finished.connect(self._apply_schema, QtCore.Qt.ConnectionType.QueuedConnection)
        self._status = QtWidgets.QLabel("Waiting for Star Citizen telemetry.")
        self._status.setWordWrap(True)
        self.main_layout.addWidget(self._status)
        settings_buttons = [
            QDataPushButton("Configure Star Citizen…", clicked=self._open_configuration),
            QDataPushButton("Configure game commands…", clicked=self._open_commands),
            QDataPushButton("Add Default Mapping…", clicked=lambda: add_default_mapping(plugin.profile, self)),
        ]
        for button in settings_buttons:
            self.main_layout.addWidget(button, alignment=QtCore.Qt.AlignmentFlag.AlignLeft)
        if plugin.service is not None:
            self._status.setText(plugin.service.status)
            plugin.service.status_changed.connect(self._status.setText)
            self._vehicle = QtWidgets.QLabel()
            self.main_layout.addWidget(self._vehicle)
            plugin.service.snapshot_changed.connect(self._show_vehicle)
            self._show_vehicle(plugin.service.snapshot)

        form = QtWidgets.QFormLayout()
        form.setFieldGrowthPolicy(QtWidgets.QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
        self.main_layout.addLayout(form)
        self._input = QDataComboBox(auto_adjust=False)
        self._mode = QDataComboBox(auto_adjust=False)
        for dropdown in (self._input, self._mode):
            dropdown.setSizeAdjustPolicy(QtWidgets.QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
            dropdown.setMinimumContentsLength(12)
            dropdown.setSizePolicy(QtWidgets.QSizePolicy.Policy.Expanding, QtWidgets.QSizePolicy.Policy.Fixed)
            dropdown.currentTextChanged.connect(dropdown.setToolTip)
        self._add_mapping = QDataPushButton("Add input for this mode", clicked=self._add_mode_input)
        form.addRow("Telemetry input", self._input)
        form.addRow("Profile mode", self._mode)
        self.main_layout.addWidget(self._add_mapping, alignment=QtCore.Qt.AlignmentFlag.AlignLeft)
        AutoSize([*settings_buttons, self._add_mapping])
        self._update_mapping_choices()
        EventListener().profile_modes_changed.connect(self._update_mapping_choices)

    @QtCore.Slot(object)
    def _show_vehicle(self, snapshot):
        label = next((value for value in snapshot[0] if value), None) if snapshot else None
        self._vehicle.setText(label or "Waiting for vehicle telemetry.")

    def _update_mapping_choices(self, *_):
        self._input.clear()
        for button, definition in available_buttons().items():
            self._input.addItem(definition.label, button)
        self._mode.clear()
        self._mode.addItems([mode for mode in self._plugin.profile.get_modes() if mode != shared_state.master_mode])

    def _add_mode_input(self):
        if shared_state.is_running:
            return
        button = self._input.currentData()
        mode = self._mode.currentText()
        if button is not None and mode:
            self._plugin.add_mode_input(button, mode)

    def _open_configuration(self):
        dialog = StarCitizenConfigurationDialog(self)
        self._configuration_dialog = dialog
        try:
            dialog.exec()
        finally:
            self._configuration_dialog = None
            dialog.deleteLater()

    def _open_commands(self):
        if not shared_state.is_running:
            dialog = CommandDialog(self._plugin, self)
            try:
                dialog.exec()
            finally:
                dialog.deleteLater()

    def _set_refresh_status(self, message, pending=False):
        self._schema_status_message = message
        self._schema_refresh_pending = pending
        if self._configuration_dialog is not None:
            self._configuration_dialog.set_refresh_state(message, pending)

    def _refresh_telemetry(self, path):
        if self._schema_refresh_pending:
            return
        if shared_state.is_running:
            self._set_refresh_status("Stop the profile before refreshing telemetry inputs.")
            return
        self._set_refresh_status("Reading the game's telemetry schema…", pending=True)
        Thread(target=self._schema_refresh.run, args=(str(path),), name="Star Citizen schema", daemon=True).start()

    @QtCore.Slot(str, object, object, str)
    def _apply_schema(self, path, schema, catalog, error):
        if catalog is None:
            self._set_refresh_status(f"Telemetry refresh failed. {error}")
            return
        if shared_state.is_running:
            self._set_refresh_status("Stop the profile before refreshing telemetry inputs.")
            return
        plugin = self._plugin
        config = Configuration()
        settings = config.star_citizen_telemetry_schema
        labels = dict(settings.get("retired_labels", {}))
        labels.update(
            (str(button), definition.label) for button, definition in available_buttons().items() if button not in catalog.buttons and button not in BUTTONS
        )
        config.star_citizen_telemetry_schema = {
            **settings,
            "executable": path,
            "descriptor": schema.hex(),
            "retired_labels": labels,
        }
        if plugin.service is not None:
            plugin.service.set_input_catalog(catalog)
            plugin.service.refresh_actions()
        for module in plugin.profile.plugin_input_modules():
            if isinstance(module, StarCitizenPlugin):
                module.register_telemetry_inputs(catalog.buttons)
                module.panels["Settings"]._update_mapping_choices()
        self._set_refresh_status(f"{len(catalog.buttons)} telemetry inputs available.")
        EventListener().refresh_devices.emit()


class StarCitizenPlugin(AbstractPluginModule):
    name = "Star Citizen"
    description = "Map spacecraft telemetry transitions and held states to GEX actions."
    version = "1.0"
    dynamic_triggers = True
    telemetry_backend = starcitizen_telemetry
    choose_default_mapping = staticmethod(choose_default_mapping)

    def __init__(self, profile=None, *, instance_id=None):
        super().__init__(profile, instance_id=instance_id)
        self.service = acquire_client()
        self._telemetry_inputs = {}
        self._pressed = {}
        self.game_commands = {}
        self._listening = False
        self._panels_installed = False
        self._waiting_for_profile = False

        # register the telemetry inputs
        self.register_telemetry_inputs(available_buttons())

        # register the settings panel
        self._settings_panel = self.registerPanelWidget("Settings", StarCitizenPanel(self))

        # register the web panels for telemetry
        for page_id, name in PAGES.items():
            self.registerWebPanel(name, handler=partial(open_page, page_id), list_in_index=False)

    def on_added(self):
        self._install_web_panels()

    def register_conditions(self):
        self.registerPresenceCondition(
            "2224bd98-cf82-4beb-9710-000000000006",
            "Star Citizen installed",
            "The Star Citizen plugin is present in this profile.",
        )
        # Let profile loading restore the active Overlay/Web scene first.
        QtCore.QTimer.singleShot(0, self._settings_panel, self._install_web_panels)

    def _install_web_panels(self):
        if self.profile is not shared_state.current_profile:
            return
        if shared_state.profile_loading:
            if not self._waiting_for_profile:
                self._waiting_for_profile = True
                EventListener().tabs_loaded.connect(self._on_tabs_loaded)
            return
        if not self._panels_installed:
            self._panels_installed = install_panels(self.profile)
        if self._panels_installed:
            self._mount_web_panels()

    def _on_tabs_loaded(self, *_):
        self._disconnect_tabs_loaded()
        QtCore.QTimer.singleShot(0, self._settings_panel, self._install_web_panels)

    def _disconnect_tabs_loaded(self):
        if self._waiting_for_profile:
            EventListener().tabs_loaded.disconnect(self._on_tabs_loaded)
            self._waiting_for_profile = False

    def detach(self):
        self._disconnect_tabs_loaded()
        self.stop()
        super().detach()
        if self.service is not None:
            release_client(self.service)
            self.service = None

    def set_game_command(self, name, action, hold_ms=0):
        action = action.strip()
        if not action:
            raise ValueError("Choose a game action.")
        if name not in self.game_commands:
            self.registerTrigger(name, callback=self._run_game_command)
        self.game_commands[name] = (action, max(0, min(60_000, hold_ms)))

    def remove_game_command(self, name):
        if name in self.game_commands:
            del self.game_commands[name]
            del self.triggers[name]

    def send_game_command(self, action, hold_ms=0):
        return bool(self.service is not None and self.service.trigger(action, hold_ms))

    def _run_game_command(self, name):
        return self.send_game_command(*self.game_commands[name])

    def to_xml(self, parent_node=None):
        node = super().to_xml(parent_node)
        if self._panels_installed:
            node.set("panels-installed", "True")
        if self.game_commands:
            commands = etree.SubElement(node, "game-commands")
            for name, (action, hold) in self.game_commands.items():
                etree.SubElement(commands, "command", name=name, action=action, hold=str(hold))
        return node

    def register_telemetry(self):
        source = self.registerTelemetrySource("star-citizen", commands=TELEMETRY_COMMANDS, module_name=self.name)
        if self.service is not None:
            self.service.add_telemetry_source(source)

    def register_telemetry_inputs(self, definitions):
        for button, definition in definitions.items():
            key = f"telemetry:{button}"
            if key not in self._inputs:
                self._register_telemetry_input(button, key, shared_state.master_mode, definition)

    def _register_telemetry_input(self, button, key, mode, definition=None):
        if definition is None:
            definition = available_buttons().get(button) or BUTTONS.get(button)
        if definition is None:
            retired = Configuration().star_citizen_telemetry_schema.get("retired_labels", {})
            label = retired.get(str(button)) or f"Telemetry input {button}"
        else:
            label = definition.label
        item = self.registerInputItem(
            label,
            mode=mode,
            tooltip=definition.address if definition else None,
            input_key=key,
        )
        if mode != shared_state.master_mode:
            item.setInputNameHandler(lambda _: f"{label} [{item.profile_mode}]")
        self._telemetry_inputs.setdefault(button, {})[key] = item

    def add_mode_input(self, button, mode):
        choices = self._telemetry_inputs.get(button, {})
        if any(item.profile_mode == mode for key, item in choices.items() if key in self._inputs):
            return
        key = f"telemetry:{button}:{uuid4().hex}"
        self._register_telemetry_input(button, key, mode)
        EventListener().mapping_changed.emit(self._inputs[key][0])
        EventListener().refresh_devices.emit()

    def from_xml(self, node, data=None, extra_data=None):
        self._panels_installed = read_bool(node, "panels-installed")
        for entry in node.findall("game-commands/command"):
            name, action = entry.get("name"), entry.get("action", "").strip()
            if name and action:
                self.set_game_command(name, action, safe_read(entry, "hold", int, 0))
        for entry in node.findall("inputs/mode/button"):
            key = entry.get("name", "")
            prefix, _, suffix = key.partition(":")
            button, _, _ = suffix.partition(":")
            if prefix == "telemetry" and button.isdecimal() and key not in self._inputs:
                mode = entry.getparent().get("name") or shared_state.master_mode
                if mode == shared_state.master_mode or self.profile.get_mode_object(mode) is not None:
                    self._register_telemetry_input(int(button), key, mode)
        super().from_xml(node, data, extra_data)

    def start(self):
        if self.service is not None and not self._listening:
            self.service.input_event.connect(self._handle_input)
            self._listening = True
        QtCore.QTimer.singleShot(0, self._settings_panel, self._install_web_panels)

    def stop(self):
        if self._listening:
            self.service.input_event.disconnect(self._handle_input)
            self._listening = False
        self._pressed.clear()

    def _handle_input(self, event):
        button = event.identifier
        if event.is_pressed:
            key = self._mapped_key(button)
            if key is not None:
                item, _ = self._inputs[key]
                if self._input_is_active(item):
                    self._pressed[button] = item
                    self._emit_button_state(item, True, event.extra_data)
        elif (item := self._pressed.pop(button, None)) is not None:
            # Release the mapping that received the press, even after a mode change.
            self._emit_button_state(item, False, event.extra_data)

    def _mapped_key(self, button):
        items = self._telemetry_inputs.get(button, {})
        if not items:
            return None
        runtime_mode = EventHandler().runtime_mode
        parents = self.profile.get_mode_ancestors(runtime_mode)
        for mode in (runtime_mode, *reversed(parents), shared_state.master_mode):
            for key, item in items.items():
                if item.profile_mode == mode and item.hasContainers:
                    return key
        key = f"telemetry:{button}"
        return key if key in items else None


plugin_class = StarCitizenPlugin
