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

# THIRD PARTY LICENSE NOTICE
# This module uses third-party software features data subject to the publisher's own licensing terms.
# Please refer to the respective licensing documentation for details on their licenses.
# https://github.com/cig-oss/starcitizen-sdk/blob/main/LICENSE


"""Map Star Citizen telemetry events and held states in a GEX profile."""

import logging
from array import array
from functools import partial
from threading import Thread
from time import perf_counter
from uuid import UUID, uuid4, uuid5

from lxml import etree
from PySide6 import QtCore, QtWidgets

from gremlin import shared_state
from gremlin.config import Configuration
from gremlin.event_handler import EventHandler, EventListener
from gremlin.module_conditions import ModuleConditionInput
from gremlin.telemetry import TelemetryHub
from gremlin.ui.ui_common import AutoSize, QDataComboBox, QDataPushButton, QLineEdit, QUsedPushButton
from gremlin.ui.user_plugin_management import AbstractPluginModule, pluginPanelWidget
from gremlin.util import read_bool, safe_read

from . import starcitizen_telemetry
from .cockpit import MIME, StarCitizenCockpit
from .configuration import ConnectionStatus, SchemaRefresh, StarCitizenConfigurationDialog
from .mapping import choose_default_mapping
from .starcitizen_commands import CommandDialog, add_default_mapping
from .starcitizen_panels import ASSET_DIR, COCKPIT_LAYOUT_VERSION, LEGACY_LINKS, PAGES, install_panels, open_page
from .starcitizen_telemetry import (
    acquire_client,
    release_client,
)


class StarCitizenTelemetryViewer(QtWidgets.QWidget):
    """Display current readings and subsequent changes without blocking the game receiver."""

    LIMITS = (10, 30, 50, 100)
    TIME_PATHS = frozenset(("header/game-time-unix-ms", "game/debug/universe-time-unix-ms"))
    SEQUENCE_PATHS = frozenset(("header/sequence",))

    def __init__(self, plugin=None):
        super().__init__()
        self._plugin = plugin
        service = plugin.service if plugin is not None else None
        limit = Configuration().star_citizen_viewer_lines
        if limit not in self.LIMITS:
            limit = 30
        self._service = service
        self._temporary = None
        self._source = None
        self._data = None
        self._offsets = array("Q")
        self._position = 0
        self._end = 0
        self._limit = limit
        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        header = QtWidgets.QHBoxLayout()
        header.addWidget(QtWidgets.QLabel("<b>Star Citizen telemetry</b>"))
        header.addStretch()
        header.addWidget(QtWidgets.QLabel("Lines"))
        self.buttons = {}
        for count in self.LIMITS:
            button = QUsedPushButton(str(count), data=count, used=count == limit, interactive=False,
                                     size=32, font_size=8, tooltip=f"Show and step through {count} matching lines")
            button.clicked.connect(lambda checked=False, n=count: self._set_limit(n))
            self.buttons[count] = button
            header.addWidget(button)
        layout.addLayout(header)
        navigation = QtWidgets.QHBoxLayout()
        self.pause = QtWidgets.QPushButton("Pause")
        self.pause.setCheckable(True)
        self.previous = QtWidgets.QPushButton("Previous")
        self.next_page = QtWidgets.QPushButton("Next")
        self.last = QtWidgets.QPushButton("Last")
        self.range_label = QtWidgets.QLabel()
        for widget in (self.pause, self.previous, self.next_page, self.last, self.range_label):
            navigation.addWidget(widget)
        navigation.addStretch()
        layout.addLayout(navigation)
        self.pause.toggled.connect(self._pause)
        self.previous.clicked.connect(lambda: self._step(-1))
        self.next_page.clicked.connect(lambda: self._step(1))
        self.last.clicked.connect(self._last)
        search = QtWidgets.QHBoxLayout()
        saved = Configuration().star_citizen_viewer_filters
        self.include = QLineEdit(text=saved.get("include", ""))
        self.exclude = QLineEdit(text=saved.get("exclude", ""))
        for field, title, example in ((self.include, "Include", "shield, fuel"), (self.exclude, "Exclude", "debug, target")):
            field.setPlaceholderText(example)
            field.setAccessibleName(title + " telemetry")
            field.setClearButtonEnabled(True)
            field.setToolTip("Match any comma-separated term in a label, address, parameter or value. "
                             "Matches ignore case. Exclude takes precedence.")
            search.addWidget(QtWidgets.QLabel(title))
            search.addWidget(field, 1)
        layout.addLayout(search)
        self._save_timer = QtCore.QTimer(self, interval=350, singleShot=True)
        self._save_timer.timeout.connect(self._save_filters)
        filters = QtWidgets.QHBoxLayout()
        self.hide_time = QtWidgets.QCheckBox("Hide time updates")
        self.hide_time.setToolTip("Hide game and universe clock events. Keep timestamps on other readings.")
        self.hide_sequence = QtWidgets.QCheckBox("Hide sequence headers")
        self.hide_sequence.setToolTip("Hide the sequence number reported with each telemetry frame.")
        self.hide_time.setChecked(Configuration().star_citizen_viewer_hide_time)
        self.hide_sequence.setChecked(Configuration().star_citizen_viewer_hide_sequence)
        filters.addWidget(self.hide_time)
        filters.addWidget(self.hide_sequence)
        filters.addStretch()
        self.clear_filters = QDataPushButton("Clear filters", clicked=self._clear_filters)
        filters.addWidget(self.clear_filters)
        layout.addLayout(filters)
        self.schema_label = QtWidgets.QLabel()
        self.schema_label.setTextFormat(QtCore.Qt.TextFormat.PlainText)
        self.schema_label.setWordWrap(True)
        layout.addWidget(self.schema_label)
        self.connection = ConnectionStatus(service)
        layout.addLayout(self.connection)
        if service is not None:
            service.catalog_changed.connect(self._update_schema)
            service.build_status_changed.connect(self._update_schema)
        if plugin is not None:
            plugin._settings_panel.mapping_schema_changed.connect(self._update_schema)
        self._update_schema()

        self.log = QtWidgets.QPlainTextEdit()
        self.log.setReadOnly(True)
        self.log.setPlaceholderText("Waiting for Star Citizen telemetry…")
        self.log.setLineWrapMode(QtWidgets.QPlainTextEdit.LineWrapMode.NoWrap)
        self.log.setMaximumBlockCount(limit)
        self.log.setFixedHeight(self.log.fontMetrics().lineSpacing() * 10 + 28)
        layout.addWidget(self.log)
        self._timer = QtCore.QTimer(self, interval=100)
        self._timer.timeout.connect(self._flush)
        self._apply_filters()
        for field in (self.include, self.exclude):
            field.textChanged.connect(self._text_changed)
        for checkbox in (self.hide_time, self.hide_sequence):
            checkbox.toggled.connect(self._filters_changed)

        self._timer.start()

    @QtCore.Slot()
    def _update_schema(self):
        plugin = self._plugin
        service = plugin.service if plugin is not None else None
        if service is not None and service.build is not None:
            revision = service.build.revision or "Unknown"
            if service.schema_import_needed:
                revision += " (import required)"
            elif service.input_catalog is None:
                revision += " (unavailable)"
        elif plugin is not None:
            revision = f"{plugin.mapping_schema} (profile)"
        else:
            revision = "Waiting for game build"
        self.schema_label.setText(f"Telemetry schema: {revision}")
        self.schema_label.setToolTip(service.build_status if service is not None else "")

    def _set_limit(self, count):
        self._limit = count
        self.log.setMaximumBlockCount(count)
        self._display()
        for size, button in self.buttons.items():
            button.setUsed(size == count)
        Configuration().star_citizen_viewer_lines = count

    def _save_filters(self):
        self._save_timer.stop()
        config = Configuration()
        config.star_citizen_viewer_filters = {"include": self.include.text(), "exclude": self.exclude.text()}
        config.star_citizen_viewer_hide_time = self.hide_time.isChecked()
        config.star_citizen_viewer_hide_sequence = self.hide_sequence.isChecked()

    def _text_changed(self):
        self._apply_filters()
        self._save_timer.start()

    def _filters_changed(self):
        self._apply_filters()
        self._save_filters()

    def _clear_filters(self):
        for field in (self.include, self.exclude, self.hide_time, self.hide_sequence):
            with QtCore.QSignalBlocker(field):
                if isinstance(field, QtWidgets.QCheckBox):
                    field.setChecked(False)
                else:
                    field.clear()
        self._filters_changed()

    def _apply_filters(self):
        def terms(field):
            return tuple(term.strip() for term in field.text().casefold().split(",") if term.strip())

        include, exclude = terms(self.include), terms(self.exclude)
        hidden = set()
        if self.hide_time.isChecked():
            hidden.update(self.TIME_PATHS)
        if self.hide_sequence.isChecked():
            hidden.update(self.SEQUENCE_PATHS)
        self._include, self._exclude, self._hidden_paths = include, exclude, hidden
        active = bool(include or exclude or hidden)
        self.clear_filters.setEnabled(active)
        self.log.setPlaceholderText("Waiting for matching telemetry…" if active else "Waiting for Star Citizen telemetry…")
        self._reset_index()
        self._flush()

    def _reset_index(self):
        self._position = self._end = 0
        self._follow_until = self._source.snapshot[1] if self._source else 0
        self._offsets = array("Q")
        self._display()

    def _matches(self, line):
        if self._hidden_paths and line.rpartition("/star-citizen/")[2] in self._hidden_paths:
            return False
        text = line.partition("  ")[2].casefold()
        return (not self._include or any(term in text for term in self._include)) and not any(
            term in text for term in self._exclude)

    def _pause(self, paused):
        self._follow_until = 0
        self.pause.setText("Resume" if paused else "Pause")
        if not paused:
            self._last()

    def _step(self, direction):
        self.pause.setChecked(True)
        self._follow_until = 0
        self._end = min(len(self._offsets), max(self._limit, self._end + direction * self._limit))
        self._display()

    def _last(self):
        if self._source.snapshot[0] is not self._data:
            self._data = None
            self._flush()
        self._follow_until = self._source.snapshot[1]
        self._end = len(self._offsets)
        self._display()
        bar = self.log.verticalScrollBar()
        bar.setValue(bar.maximum())

    def _cleanup(self):
        if self._temporary is not None:
            self._temporary.close()
            self._temporary = None

    def _flush(self):
        source = getattr(self._service, "telemetry_log", None)
        if source is None or source.file.closed:
            if self._temporary is None:
                self._temporary = starcitizen_telemetry.TelemetryLog()
                self.destroyed.connect(self._temporary.close)
            source = self._temporary
        else:
            self._cleanup()
        if self._source is not source:
            self._source = source
            self._data = None
            self.log.setToolTip(str(source.path) if source.path else "Temporary log for this viewer")
        if source.error:
            self.range_label.setText(source.error)
            return
        data, size = source.snapshot
        if self._data is not data:
            if self._data is not None and self.pause.isChecked():
                # Keep the paused page readable across compaction until Last or Resume.
                self.last.setEnabled(True)
                if self._timer.interval() != 100:
                    self._timer.setInterval(100)
                return
            self._data = data
            self._reset_index()
        if self._position >= size:
            return
        # Bound work per tick. Unfiltered views need only locate line endings.
        previous = len(self._offsets)
        deadline = perf_counter() + 0.002
        follow = not self.pause.isChecked() or self._position < self._follow_until
        stop = min(size, self._position + 256 * 1024)
        if self.pause.isChecked() and follow:
            stop = min(stop, self._follow_until)
        filtered = self._hidden_paths or self._include or self._exclude
        while self._position < stop and perf_counter() < deadline:
            end = data.index(b"\n", self._position, size)
            if not filtered or self._matches(data[self._position:end].decode("utf-8")):
                self._offsets.append(self._position)
            self._position = end + 1
        # Catch up in short slices without spending a full UI frame indexing.
        interval = 10 if self._position < size else 100
        if self._timer.interval() != interval:
            self._timer.setInterval(interval)
        if previous != len(self._offsets):
            if follow:
                self._end = len(self._offsets)
                self._display(self._end - previous)
            else:
                self._update_navigation()

    def _update_navigation(self):
        total = len(self._offsets)
        self.previous.setEnabled(self._end > self._limit)
        self.next_page.setEnabled(self._end < total)
        self.last.setEnabled(self._end < total or (self._source is not None and self._source.snapshot[0] is not self._data))
        start = max(0, self._end - self._limit) + 1 if self._end else 0
        self.range_label.setText(f"{start}-{self._end} / {total}")

    def _display(self, added=0):
        if self._source is not None and self._source.file.closed:
            self._flush()
            return
        self._update_navigation()
        lines = []
        for offset in self._offsets[max(0, self._end - self._limit):self._end]:
            end = self._data.index(b"\n", offset)
            lines.append(self._data[offset:end].decode("utf-8"))
        bar = self.log.verticalScrollBar()
        position = bar.value()
        follow = position == bar.maximum()
        removed = max(0, self.log.blockCount() + added - self._limit)
        self.log.setPlainText("\n".join(lines))
        bar.setValue(bar.maximum() if follow else max(0, position - removed))

    def unhook(self):
        self._timer.stop()
        if self._save_timer.isActive():
            self._save_filters()
        self._cleanup()


class StarCitizenPanel(pluginPanelWidget):
    """Configuration panel for the plugin."""

    _profile_stopped = QtCore.Signal()
    mapping_schema_changed = QtCore.Signal()

    def __init__(self, plugin):
        super().__init__("Star Citizen")
        self._plugin = plugin
        self._configuration_dialog = None
        self._prompted_revisions = set()
        self._schema_status_message = ""
        self._schema_refresh_pending = False
        self._schema_refresh = SchemaRefresh(self)
        self._schema_refresh.finished.connect(self._apply_schema, QtCore.Qt.ConnectionType.QueuedConnection)
        self._schema_refresh.names_ready.connect(self._apply_ship_names, QtCore.Qt.ConnectionType.QueuedConnection)
        self._connection_row = ConnectionStatus(plugin.service)
        self._status = self._connection_row.label
        self.main_layout.addLayout(self._connection_row)
        self._connection_result = QtWidgets.QLabel()
        self._connection_result.setTextFormat(QtCore.Qt.TextFormat.PlainText)
        self._connection_result.setWordWrap(True)
        self._connection_result.hide()
        self.main_layout.addWidget(self._connection_result)
        self._build_status = QtWidgets.QLabel()
        self._build_status.setWordWrap(True)
        self.main_layout.addWidget(self._build_status)
        settings_buttons = [
            QDataPushButton(
                "Telemetry Configuration...", clicked=self._open_configuration, tooltip="Configure telemetry, passphrase, schema imports and cockpit sounds"
            ),
            QDataPushButton("Validate GEX Configuration…", clicked=self._validate_configuration),
            QDataPushButton("Configure game commands…", clicked=self._open_commands),
            QDataPushButton("Add Default Mapping…", clicked=lambda: add_default_mapping(plugin.profile, self)),
        ]
        for button in settings_buttons:
            self.main_layout.addWidget(button, alignment=QtCore.Qt.AlignmentFlag.AlignLeft)
        if plugin.service is not None:
            self._update_build_status()
            plugin.service.build_status_changed.connect(self._update_build_status)
            plugin.service.actions_changed.connect(self._update_build_status)
            plugin.service.catalog_changed.connect(self._sync_catalog)
            self._vehicle = QtWidgets.QLabel()
            self.main_layout.addWidget(self._vehicle)
            plugin.service.snapshot_changed.connect(self._show_vehicle)
            self._show_vehicle(plugin.service.snapshot)

        form = QtWidgets.QFormLayout()
        form.setFieldGrowthPolicy(QtWidgets.QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
        self.main_layout.addLayout(form)
        self._module_file = QtWidgets.QLineEdit()
        self._module_file.setReadOnly(True)
        self._module_file.setPlaceholderText("Optional Python handler")
        self._browse_module = QtWidgets.QToolButton()
        self._browse_module.setText("Browse…")
        self._browse_module.clicked.connect(self._choose_module)
        self._clear_module = QtWidgets.QToolButton()
        self._clear_module.setText("Clear")
        self._clear_module.clicked.connect(self._remove_module)
        row = QtWidgets.QHBoxLayout()
        row.addWidget(self._module_file, 1)
        row.addWidget(self._browse_module)
        row.addWidget(self._clear_module)
        form.addRow(QtWidgets.QLabel("Telemetry module (optional)"))
        form.addRow(row)
        self._module_error = QtWidgets.QLabel()
        self._module_error.setTextFormat(QtCore.Qt.TextFormat.PlainText)
        self._module_error.setWordWrap(True)
        form.addRow(self._module_error)
        self._refresh_module()
        self._mapping_schema = QDataComboBox(auto_adjust=False)
        self._mapping_schema.setToolTip("Schema for editing this profile. Runtime uses the connected game revision.")
        self._mapping_schema.currentIndexChanged.connect(self._choose_mapping_schema)
        self._input = QDataComboBox(auto_adjust=False)
        self._mode = QDataComboBox(auto_adjust=False)
        for dropdown in (self._mapping_schema, self._input, self._mode):
            dropdown.setSizeAdjustPolicy(QtWidgets.QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
            dropdown.setMinimumContentsLength(12)
            dropdown.setSizePolicy(QtWidgets.QSizePolicy.Policy.Expanding, QtWidgets.QSizePolicy.Policy.Fixed)
            dropdown.currentTextChanged.connect(dropdown.setToolTip)
        self._add_mapping = QDataPushButton("Add input for this mode", clicked=self._add_mode_input)
        form.addRow("Mapping schema", self._mapping_schema)
        form.addRow("Telemetry event", self._input)
        form.addRow("Profile mode", self._mode)
        self.main_layout.addWidget(self._add_mapping, alignment=QtCore.Qt.AlignmentFlag.AlignLeft)
        AutoSize([*settings_buttons, self._add_mapping])
        self._update_mapping_choices()
        listener = EventListener()
        listener.profile_modes_changed.connect(self._update_mapping_choices)
        listener.profile_started.connect(self._refresh_module)
        listener.profile_stopped.connect(self._refresh_module)
        self._profile_stopped.connect(self._sync_catalog, QtCore.Qt.ConnectionType.QueuedConnection)
        listener.profile_stopped.connect(self._profile_stopped.emit)

    @QtCore.Slot()
    def _refresh_module(self):
        path = self._plugin.telemetry_module_path
        self._module_file.setText(path)
        self._module_file.setToolTip(path or "Choose a trusted .py file defining a TelemetryModule subclass.")
        self._browse_module.setEnabled(not shared_state.is_running)
        self._clear_module.setEnabled(bool(path) and not shared_state.is_running)
        self._module_error.setText(self._plugin.telemetry_module_error)
        self._module_error.setVisible(bool(self._plugin.telemetry_module_error))

    def _choose_module(self):
        path, _ = QtWidgets.QFileDialog.getOpenFileName(
            self, "Select a trusted telemetry module", self._plugin.telemetry_module_path, "Python modules (*.py)"
        )
        if path:
            try:
                self._plugin.registerTelemetryModule(path)
            except Exception as error:
                logging.getLogger("system").exception("Cannot load Star Citizen telemetry module %s", path)
                QtWidgets.QMessageBox.warning(self, "Cannot load telemetry module", str(error))
                return
            self._refresh_module()

    def _remove_module(self):
        self._plugin.registerTelemetryModule(None)
        self._refresh_module()

    def _update_build_status(self, *_):
        plugin = self._plugin
        service = plugin.service
        if service is None:
            return
        message = service.build_status
        if service.build is not None:
            missing_inputs = [
                str(button)
                for button, items in plugin._telemetry_inputs.items()
                if not service.supports_input(button) and any(item.hasContainers for item in items.values())
            ]
            missing_actions = []
            if service.actions_known:
                offered = set(service.action_names())
                missing_actions = sorted({name for name, _ in plugin.game_commands.values()} - offered)
            if missing_inputs:
                message += f" Ignoring {len(missing_inputs)} mapped telemetry inputs on this build."
            if missing_actions:
                message += f" Saved game actions unavailable: {', '.join(missing_actions)}."
        self._build_status.setText(message)

    @QtCore.Slot(object)
    def _show_vehicle(self, snapshot):
        label = next((value for value in snapshot[0] if value), None) if snapshot else None
        self._vehicle.setText(label or "Waiting for vehicle telemetry.")

    @QtCore.Slot()
    def _choose_mapping_schema(self):
        revision = self._mapping_schema.currentData()
        if revision and revision != self._plugin.mapping_schema:
            self._plugin.mapping_schema = revision
            self._update_mapping_choices()
            self.mapping_schema_changed.emit()
            TelemetryHub.events().commands_changed.emit()

    def _update_mapping_choices(self, *_):
        revision = self._plugin.mapping_schema
        with QtCore.QSignalBlocker(self._mapping_schema):
            self._mapping_schema.clear()
            for item in starcitizen_telemetry.schema_revisions():
                self._mapping_schema.addItem(item, item)
            index = self._mapping_schema.findData(revision)
            if index < 0:
                self._mapping_schema.addItem(f"{revision} (import required)", revision)
                index = self._mapping_schema.count() - 1
            self._mapping_schema.setCurrentIndex(index)

        previous = self._input.currentData()
        self._input.clear()
        supported = starcitizen_telemetry.mapping_buttons(revision)
        known = starcitizen_telemetry.known_buttons()
        for button, definition in supported.items():
            self._input.addItem(definition.label, button)
        for button in sorted(known.keys() - supported.keys(), key=lambda button: known[button].label.casefold()):
            self._input.addItem(f"{known[button].label} (unavailable in {revision})", button)
        index = self._input.findData(previous)
        if index >= 0:
            self._input.setCurrentIndex(index)
        self._mode.clear()
        self._mode.addItems([mode for mode in self._plugin.profile.get_modes() if mode != shared_state.master_mode])

    def _add_mode_input(self):
        if shared_state.is_running:
            return
        button = self._input.currentData()
        mode = self._mode.currentText()
        if button is not None and mode:
            self._plugin.add_mode_input(button, mode)

    def _validate_configuration(self):
        from gremlin.ui.obs_overlay import OverlayManager

        manager = OverlayManager()
        port = manager.running_web_port
        if port:
            web = f"Running on port {port}."
        elif manager.web_services_enabled:
            web = "Stopped. Open the Web Page Index from Tools to start the server."
        else:
            web = "Disabled. Enable Overlay and Web Services in Options → Overlay/Web."

        synced = starcitizen_telemetry.has_synchronized_schema()
        schema = "Synchronized." if synced else "Open Telemetry Configuration and select Import / Update Schema."

        missing = [name for page_id, (name, _) in PAGES.items() if manager.scene.page_by_id(page_id) is None]
        files = [filename for filename, _ in MIME.values() if not (ASSET_DIR / filename).is_file()]
        issues = []
        if files:
            issues.append(f"Missing cockpit files ({', '.join(files)}). Repair the GEX installation.")
        if missing:
            issues.append(f"Missing profile pages ({', '.join(missing)}). Reload the profile to restore them.")
        if not port:
            issues.append("Start Web Services to make the panels available.")
        elif not self._plugin.web_panels or any(not panel.mounted_prefix for panel in self._plugin.web_panels):
            issues.append("The cockpit links are not registered. Reopen the Star Citizen Cockpit.")

        checks = [
            ("Web services", bool(port), web),
            ("Telemetry schema", synced, schema),
            ("Web panels", not issues, " ".join(issues) or "The cockpit and all Star Citizen pages are available."),
        ]
        report = "\n\n".join(f"{name} — {'Pass' if passed else 'Check'}\n{detail}" for name, passed, detail in checks)
        show = QtWidgets.QMessageBox.information if all(passed for _, passed, _ in checks) else QtWidgets.QMessageBox.warning
        show(self, "Star Citizen — GEX Configuration", report)

    def _open_configuration(self):
        dialog = StarCitizenConfigurationDialog(self)
        self._configuration_dialog = dialog
        try:
            dialog.exec()
        finally:
            self._configuration_dialog = None
            dialog.deleteLater()

    def _maybe_prompt_for_schema(self):
        plugin = self._plugin
        service = plugin.service
        if service is None or not service.schema_import_needed or service.build is None:
            return
        if shared_state.profile_loading or shared_state.current_profile is not plugin.profile:
            return
        if next((module for module in plugin.profile.plugin_input_modules() if isinstance(module, StarCitizenPlugin)), None) is not plugin:
            return
        build = service.build
        if build.revision in self._prompted_revisions or build.revision in starcitizen_telemetry.schema_revisions(include_sdk=False):
            return
        self._prompted_revisions.add(build.revision)
        dialog = QtWidgets.QMessageBox(self.window())
        dialog.setWindowTitle("Import Star Citizen Telemetry Schema")
        dialog.setText(f"No telemetry schema is installed for {build.label}.")
        dialog.setInformativeText("Import the schema from the running game to use its telemetry. Saved mappings are kept.")
        dialog.setStandardButtons(QtWidgets.QMessageBox.StandardButton.Yes | QtWidgets.QMessageBox.StandardButton.No)
        dialog.button(QtWidgets.QMessageBox.StandardButton.Yes).setText("Import Schema")
        dialog.button(QtWidgets.QMessageBox.StandardButton.No).setText("Later")
        dialog.setDefaultButton(QtWidgets.QMessageBox.StandardButton.No)

        def finished(result):
            if dialog.clickedButton() is dialog.button(QtWidgets.QMessageBox.StandardButton.Yes) and plugin.service is not None:
                self._refresh_telemetry(build.executable, select_for_mapping=False)
            dialog.deleteLater()

        dialog.finished.connect(finished)
        dialog.open()

    def set_connection_result(self, message):
        self._connection_result.setText(message)
        self._connection_result.setVisible(bool(message))

    def _reconnect_telemetry(self):
        if self._plugin.service is not None:
            self._plugin.service.reconnect()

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

    def _refresh_ship_names(self, path):
        if self._schema_refresh_pending:
            return
        self._set_refresh_status("Reading ship names from Data.p4k…", pending=True)
        Thread(target=self._schema_refresh.refresh_names, args=(path,), name="Star Citizen ship names", daemon=True).start()

    @QtCore.Slot(object, str)
    def _apply_ship_names(self, names, error):
        if not names:
            self._set_refresh_status(f"Ship name refresh failed. {error}")
            return
        Configuration().star_citizen_ship_names = names
        self._set_refresh_status(f"Updated {len(names)} ship names.")

    def _refresh_telemetry(self, path, *, select_for_mapping=True):
        if self._schema_refresh_pending:
            return
        self._select_imported_schema = select_for_mapping
        self._set_refresh_status("Reading the game's telemetry schema…", pending=True)
        Thread(target=self._schema_refresh.run, args=(str(path),), name="Star Citizen schema", daemon=True).start()

    @QtCore.Slot(str, object, object, str)
    def _apply_schema(self, path, schema, catalog, error):
        if catalog is None:
            self._set_refresh_status(f"Telemetry refresh failed. {error}")
            return
        plugin = self._plugin
        try:
            revision = starcitizen_telemetry.save_telemetry_schema(path, schema, catalog)
        except (OSError, ValueError) as error:
            self._set_refresh_status(f"Schema import failed. {error}")
            return
        if isinstance(revision, str) and getattr(self, "_select_imported_schema", True):
            plugin.mapping_schema = revision
            self.mapping_schema_changed.emit()
            TelemetryHub.events().commands_changed.emit()
        if plugin.service is not None:
            plugin.service.set_input_catalog(catalog)
            active = plugin.service.build
            if active is not None and active.revision == revision and plugin.service.schema_import_needed:
                plugin.service.reconnect()
            else:
                plugin.service.refresh_actions()
        self._sync_catalog(catalog)
        self._set_refresh_status(f"Imported schema {revision}." if isinstance(revision, str) else "Imported the selected telemetry descriptor.")

    @QtCore.Slot()
    def _sync_catalog(self, catalog=None):
        plugin = self._plugin
        modules = [module for module in plugin.profile.plugin_input_modules() if isinstance(module, StarCitizenPlugin)]
        if plugin not in modules or (modules[0] is not plugin and catalog is None):
            return
        service = plugin.service
        if service is not None and (catalog is None or service.build is not None):
            catalog = service.input_catalog
        commands = starcitizen_telemetry.known_commands(catalog)
        definitions = {f"/star-citizen/{command.path}": command for command in commands}
        if TelemetryHub().commands("star-citizen") != definitions:
            # Release every owner before registering new definitions for the shared namespace.
            for module in modules:
                module._close_telemetry_sources()
            for module in modules:
                module.register_telemetry(catalog)
        changed = False
        buttons = starcitizen_telemetry.known_buttons(catalog)
        for module in modules:
            module._refresh_condition_inputs(buttons, commands)
            if not shared_state.is_running:
                before = len(module._inputs)
                module.register_telemetry_inputs(buttons)
                changed |= len(module._inputs) != before
            panel = module.panels["Settings"]
            panel._update_mapping_choices()
            panel._update_build_status()
        if changed:
            EventListener().refresh_devices.emit()
        self._maybe_prompt_for_schema()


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
        revisions = starcitizen_telemetry.schema_revisions()
        self.mapping_schema = revisions[-1] if revisions else "5.0"
        self.registerTrigger("refresh_telemetry", description="Replay current Star Citizen telemetry inputs",
                             callback=self._refresh_telemetry)
        for key in starcitizen_telemetry.DISPLAY_UNITS:
            self.registerTrigger(f"switch_{key}_units", description=f"Switch {key} display units",
                                 callback=partial(self._switch_units, key))
        self._listening = False
        self._panels_installed = False
        self._panel_upgrade_pending = False
        self._waiting_for_profile = False

        # register the telemetry inputs
        self.register_telemetry_inputs(starcitizen_telemetry.known_buttons())

        # registers the telemetry input viewer widget
        self.registerInputViewerWidget("Star Citizen Telemetry", partial(StarCitizenTelemetryViewer, self))

        # register the settings panel
        self._settings_panel = self.registerPanelWidget("Settings", StarCitizenPanel(self))

        self._cockpit = StarCitizenCockpit(self)
        # Keep the old web mount order so saved links open the matching cockpit page.
        for name, page in LEGACY_LINKS.values():
            handler = partial(open_page, lambda: self._cockpit_panel.mounted_prefix, page)
            self.registerWebPanel(name, handler=handler, list_in_index=False)
        self._cockpit_panel = self.registerWebPanel(
            "Star Citizen Cockpit",
            prefix="/star-citizen/",
            handler=self._cockpit.get,
            post_handler=self._cockpit.post,
        )

    def on_added(self):
        self._install_web_panels()

    def register_conditions(self):
        self.registerPresenceCondition(
            "2224bd98-cf82-4beb-9710-000000000006",
            "Star Citizen installed",
            "The Star Citizen plugin is present in this profile.",
        )
        self._refresh_condition_inputs(starcitizen_telemetry.known_buttons(), starcitizen_telemetry.known_commands())
        self.registerConditionInputs(
            str(uuid5(UUID(self.id), "gex.star-citizen.telemetry")),
            "Star Citizen telemetry",
            lambda: self._condition_inputs,
            "Test a momentary or held input, or compare a numeric telemetry reading.",
        )
        # Let profile loading restore the active Overlay/Web scene first.
        QtCore.QTimer.singleShot(0, self._settings_panel, self._install_web_panels)
        QtCore.QTimer.singleShot(0, self._settings_panel, self._settings_panel._maybe_prompt_for_schema)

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
            if self._panels_installed and self._panel_upgrade_pending:
                # Save after setting the version flag so the XML mappings and
                # Overlay/Web sidecar describe the same cockpit on the next load.
                if self.profile.profile_file and not self.profile.save():
                    self._panels_installed = False
                else:
                    self._panel_upgrade_pending = False
        self._mount_web_panels()

    def _on_tabs_loaded(self, *_):
        self._disconnect_tabs_loaded()
        QtCore.QTimer.singleShot(0, self._settings_panel, self._install_web_panels)
        QtCore.QTimer.singleShot(0, self._settings_panel, self._settings_panel._maybe_prompt_for_schema)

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

    def _refresh_telemetry(self, name: str) -> bool:
        return self.service is not None and self.service.refresh_telemetry()

    def _switch_units(self, key: str, name: str) -> bool:
        return self.service is not None and self.service.set_display_unit(key)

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

    def mapping_supports_actions(self):
        return starcitizen_telemetry.schema_supports_actions(
            self.mapping_schema,
            starcitizen_telemetry.mapping_catalog(self.mapping_schema),
        )

    def mapping_actions(self):
        return starcitizen_telemetry.mapping_actions(self.mapping_schema)

    def mapping_telemetry_commands(self):
        catalog = starcitizen_telemetry.mapping_catalog(self.mapping_schema)
        if catalog is None:
            commands = starcitizen_telemetry.TELEMETRY_COMMANDS if self.mapping_schema == starcitizen_telemetry.BUILTIN_REVISION else ()
        else:
            commands = (command for command in catalog.commands if catalog.supports_reading(command.path))
        return {f"/star-citizen/{command.path}": command for command in (*commands, *starcitizen_telemetry.DISPLAY_COMMANDS)}

    def send_game_command(self, action, hold_ms=0):
        return bool(self.service is not None and self.service.trigger(action, hold_ms))

    def _run_game_command(self, name):
        return self.send_game_command(*self.game_commands[name])

    def to_xml(self, parent_node=None):
        node = super().to_xml(parent_node)
        node.set("mapping-schema", self.mapping_schema)
        if self._panels_installed:
            node.set("panels-installed", "True")
            node.set("cockpit-layout-version", COCKPIT_LAYOUT_VERSION)
        if self.game_commands:
            commands = etree.SubElement(node, "game-commands")
            for name, (action, hold) in self.game_commands.items():
                etree.SubElement(commands, "command", name=name, action=action, hold=str(hold))
        return node

    def _refresh_condition_inputs(self, buttons, commands):
        inputs = {
            item.address: ModuleConditionInput(item.label, partial(self._button_state, button))
            for button, item in buttons.items()
        }
        for command in commands:
            if len(command.arguments) == 1 and command.arguments[0].kind == "number":
                address = f"/star-citizen/{command.path}"
                inputs[address] = ModuleConditionInput(command.label, partial(self._number, address), numeric=True)
        self._condition_inputs = inputs

    def _button_state(self, button):
        item = self.service.buttons.get(button) if self.service is not None else None
        if item is None or not TelemetryHub().is_enabled(f"/star-citizen/{item.field}"):
            return None
        return self.service.is_pressed(button)

    @staticmethod
    def _number(address):
        sample = TelemetryHub().latest(address)
        return sample[0] if sample else None

    def register_telemetry(self, catalog=None):
        registered = TelemetryHub().commands("star-citizen")
        commands = tuple(registered.values()) if registered else starcitizen_telemetry.known_commands(catalog)
        source = self.registerTelemetrySource("star-citizen", commands=commands, module_name=self.name)
        if self.service is not None:
            self.service.add_telemetry_source(source)

    def register_telemetry_inputs(self, definitions):
        for button, definition in definitions.items():
            key = f"telemetry:{button}"
            if key not in self._inputs:
                self._register_telemetry_input(button, key, shared_state.master_mode, definition)

    def _register_telemetry_input(self, button, key, mode, definition=None):
        if definition is None:
            definition = starcitizen_telemetry.known_buttons().get(button)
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
        revision = node.get("mapping-schema", "")
        if revision != starcitizen_telemetry.BUILTIN_REVISION and len(revision.split(".")) == 2 and all(part.isascii() and part.isdecimal() for part in revision.split(".")):
            self.mapping_schema = revision
        self._settings_panel._update_mapping_choices()
        # Update untouched first-generation stations once, retaining user-edited pages.
        installed = read_bool(node, "panels-installed")
        self._panels_installed = installed and node.get("cockpit-layout-version") == COCKPIT_LAYOUT_VERSION
        self._panel_upgrade_pending = installed and not self._panels_installed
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
        self._settings_panel._refresh_module()

    def start(self):
        if self.service is not None and not self._listening:
            self.service.input_event.connect(self._handle_input)
            self._listening = True
        QtCore.QTimer.singleShot(0, self._settings_panel, self._install_web_panels)

    def stop(self):
        self._cockpit.release()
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
