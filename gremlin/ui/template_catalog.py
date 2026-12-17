"""Dialogs for shared mapping templates and their XML interchange."""

from dataclasses import replace
from pathlib import Path
import re
import sqlite3

from lxml import etree
from PySide6 import QtCore, QtWidgets

from container_plugins.template_reference import (
    ProfileTemplateConversion, check_compatible, dispose_mappings, materialize, profile_template_references,
)
from gremlin import shared_state
from gremlin.config import Configuration
from gremlin.input_item import InputItem, InputItemMappingWidget
from gremlin.input_types import InputType
from gremlin.joystick_handling import active_loopback
from gremlin.mapping_search import Endpoint, MappingCollector
from gremlin.plugin_manager import ContainerPlugins, clone_xml_for_paste
from gremlin.profile_statistics import ProfileStatistics, SIMPLE_OUTPUTS
from gremlin.template_catalog import (
    MappingTemplate, mapping_tree, mapping_xml, normalized_kind, parse_xml, read_export, user_catalog, write_export, write_xml,
)
from gremlin.template_inputs import annotate_template_inputs
from gremlin.ui.ui_common import (
    Buttons, ConfirmBox, MessageBox, QComboBox, QDataLineEdit, QDataPushButton, QPaginator, QRememberDialog, QRoundedGroupBox,
)
from gremlin.ui.template_inputs import choose_template_inputs
from gremlin.util import userprofile_path


TEMPLATE_ERRORS = (ValueError, OSError, sqlite3.Error, etree.XMLSyntaxError, KeyError)


class CatalogEvents(QtCore.QObject):
    changed = QtCore.Signal()


catalog_events = CatalogEvents()


def show_error(title, error):
    MessageBox(title=title, prompt=str(error))


def editor_xml(containers, input_type, input_kind):
    root = mapping_tree(mapping_xml(containers))
    annotate_template_inputs(root, active_loopback())
    root.set("input-kind", input_kind)
    if input_type == InputType.JoystickHat:
        root.set("editor-input", "hat")
    return etree.tostring(root)


def _action_summary_name(containers):
    summaries = {}
    for container in containers:
        for action_set in container.action_sets:
            for action in action_set:
                if action is None:
                    continue
                try:
                    summary = " ".join((action.display_name() or "").split())
                except (AttributeError, KeyError, ValueError):
                    summary = ""
                summaries[summary if summary and summary != "Action" else action.name] = None
    return " + ".join(summaries)


def _editor_mode(anchor):
    if anchor is not None:
        return anchor.parent

    from gremlin.base_profile import ProfileDeviceNode, ProfileModeNode

    profile = shared_state.current_profile
    if profile is None:
        raise ValueError("Open a profile to edit a mapping template.")
    device = ProfileDeviceNode(profile)
    device.device = profile.loopback.device
    return ProfileModeNode(name=shared_state.edit_mode or profile.get_default_mode(), parent=device)


def _draft_input(anchor, template):
    override_type = InputType.JoystickAxis if template.input_kind == "linear" else InputType.JoystickButton
    input_type = override_type
    if input_type == InputType.JoystickButton and mapping_tree(template.xml).get("editor-input") == "hat":
        input_type = InputType.JoystickHat
    item = InputItem(_editor_mode(anchor), input_type, input_id=1,
                     device_guid=anchor.device_guid if anchor is not None else None,
                     override_input_type=override_type, editor_only=True)
    item._update_input()
    return item


class TemplateEditor(QRememberDialog):
    def __init__(self, parent, anchor, template):
        super().__init__(self.__class__.__name__, width=960, height=700, parent=parent)
        self.setWindowTitle("Edit mapping template" if template.revision else "New mapping template")
        self.template = template
        self.saved = None
        self.input_item = None
        self.mapping = None
        self._draft_ids = {}
        layout = QtWidgets.QVBoxLayout(self)
        layout.addWidget(QRoundedGroupBox("Template details", layout=self._create_details()))
        mappings = QRoundedGroupBox("Mapping setup")
        mappings.addWidget(self._create_mapping(anchor))
        layout.addWidget(mappings, 1)
        self._initial_mapping_xml = self._payload()

        controls = QtWidgets.QHBoxLayout()
        controls.addWidget(QDataPushButton("Save legacy XML…", parent=self, clicked=self._save_xml))
        controls.addStretch()
        controls.addWidget(QDataPushButton("Cancel", parent=self, clicked=self.reject))
        save = QDataPushButton("Save to catalog", parent=self, clicked=self._save)
        save.setDefault(True)
        controls.addWidget(save)
        layout.addLayout(controls)
        self.apply_window_settings()

    def _create_mapping(self, anchor):
        self.input_item = _draft_input(anchor, self.template)
        try:
            containers = materialize(self.template, self.input_item, remapped_ids=self._draft_ids)
        except Exception:
            self.input_item.deleteLater()
            raise
        for container in containers:
            ContainerPlugins().set_container_data(self.input_item, container)
            self.input_item.containerModel.addContainer(container)

        if not self.template.revision:
            self.name_edit.setPlaceholderText(_action_summary_name(containers) or "Derived from actions")
        scroll = QtWidgets.QScrollArea()
        scroll.setFrameShape(QtWidgets.QFrame.Shape.NoFrame)
        scroll.setWidgetResizable(True)
        self.mapping = InputItemMappingWidget(self.input_item, input_type=self.input_item.input_type, parent=scroll)
        scroll.setWidget(self.mapping)
        self.mapping.redraw(force=True)
        return scroll

    def _create_details(self):
        form = QtWidgets.QFormLayout()
        self.name_edit = QDataLineEdit()
        self.name_edit.setText(self.template.name)
        self.description_edit = QtWidgets.QPlainTextEdit(self.template.description)
        self.description_edit.setMaximumHeight(82)
        self.keyword_edit = QDataLineEdit()
        self.keyword_edit.setText(self.template.keywords)
        self.application_edit = QComboBox()
        self.application_edit.setEditable(True)
        self.application_edit.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        self.application_edit.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.application_edit.setMinimumContentsLength(16)
        self.application_edit.addItems(user_catalog().target_applications())
        completer = self.application_edit.completer()
        completer.setCompletionMode(QtWidgets.QCompleter.CompletionMode.PopupCompletion)
        completer.setFilterMode(QtCore.Qt.MatchFlag.MatchContains)
        completer.setCaseSensitivity(QtCore.Qt.CaseSensitivity.CaseInsensitive)
        self.application_edit.setCurrentIndex(-1)
        self.application_edit.setEditText(self.template.target_application)
        self.application_edit.lineEdit().setPlaceholderText("Select or type an application")

        application_row = QtWidgets.QHBoxLayout()
        application_row.addWidget(self.application_edit, 1)
        clear = Buttons.getRemoveWidget(label=None, tooltip="Clear target application", no_keyboard=False)
        clear.setAccessibleName("Clear target application")
        clear.clicked.connect(self._clear_application)
        application_row.addWidget(clear)
        last_application = Configuration().last_template_target_application
        recall = QDataPushButton("Recall last", parent=self, tooltip="Recall the last used target application",
                                 clicked=lambda: self.application_edit.setEditText(last_application))
        recall.setEnabled(bool(last_application))
        application_row.addWidget(recall)

        form.addRow("Name", self.name_edit)
        form.addRow("Description", self.description_edit)
        form.addRow("Keywords", self.keyword_edit)
        form.addRow("Target application", application_row)
        form.addRow("Input type", QtWidgets.QLabel(self.template.input_kind.capitalize()))
        return form

    def _clear_application(self):
        self.application_edit.setCurrentIndex(-1)
        self.application_edit.clearEditText()

    def _payload(self):
        payload = editor_xml(self.input_item.containers, self.input_item.input_type, self.template.input_kind)
        return etree.tostring(clone_xml_for_paste(payload, restore_ids={draft: saved for saved, draft in self._draft_ids.items()}))

    def _save(self):
        try:
            name = self.name_edit.text().strip()
            if not name and not self.template.revision:
                name = _action_summary_name(self.input_item.containers)
            payload = self._payload()
            if self.template.revision and payload == self._initial_mapping_xml:
                payload = self.template.xml
            entry = replace(self.template, name=name, description=self.description_edit.toPlainText(), keywords=self.keyword_edit.text(),
                            target_application=self.application_edit.currentText(), xml=payload)
            self.saved = user_catalog().save(entry)
        except TEMPLATE_ERRORS as error:
            show_error("Save mapping template", error)
            return
        if self.saved.target_application:
            config = Configuration()
            if config.last_template_target_application != self.saved.target_application:
                config.last_template_target_application = self.saved.target_application
        catalog_events.changed.emit()
        self.accept()

    def _save_xml(self):
        try:
            root = mapping_tree(self._payload())
            path, _ = QtWidgets.QFileDialog.getSaveFileName(self, "Save legacy mapping XML", userprofile_path(), "XML files (*.xml)")
            if path:
                write_xml(path, root)
        except TEMPLATE_ERRORS as error:
            show_error("Export mapping template", error)

    def done(self, result):
        if self.input_item is not None:
            if self.mapping is not None:
                self.mapping._cleanup_ui()
                self.mapping = None
            ContainerPlugins().forget_editor_input(self.input_item)
            dispose_mappings(list(self.input_item.containers))
            self.input_item.deleteLater()
            self.input_item = None
        super().done(result)


class TemplateList(QtWidgets.QWidget):
    """Search and paginate a collection while retaining marked rows across pages."""

    edit_requested = QtCore.Signal(object)
    delete_requested = QtCore.Signal(object)
    filtered_changed = QtCore.Signal()

    def __init__(self, parent=None, *, manage=False):
        super().__init__(parent)
        self.manage = manage
        self.entries = []
        self.filtered = []
        self.checked = set()
        self.page = []
        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.search = QDataLineEdit()
        self.search.setPlaceholderText("Filter by name, description, keyword, or application")
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self._filter)
        self.filters = {"search": self.search}
        self.filter_widget = QtWidgets.QWidget()
        filter_layout = QtWidgets.QVBoxLayout(self.filter_widget)
        filter_layout.setContentsMargins(0, 0, 0, 0)
        if manage:
            filter_row = QtWidgets.QHBoxLayout()
            for key, label, placeholder in (
                ("keywords", "Keywords", "Separate keywords with commas or spaces"),
                ("name", "Name", "Part of the template name"),
                ("application", "Target application", "Part of the application name"),
            ):
                field = QDataLineEdit()
                field.setPlaceholderText(placeholder)
                field.setClearButtonEnabled(True)
                field.textChanged.connect(self._filter)
                self.filters[key] = field
                column = QtWidgets.QFormLayout()
                column.addRow(label, field)
                filter_row.addLayout(column, 1)
            filter_layout.addLayout(filter_row)
        filter_layout.addWidget(self.search)
        layout.addWidget(self.filter_widget)
        headings = ("Mark", "Name", "Input type", "Description", "Keywords", "Target application")
        if manage:
            headings += ("Actions",)
        self.table = QtWidgets.QTableWidget(0, len(headings))
        self.table.setHorizontalHeaderLabels(headings)
        vertical_header = self.table.verticalHeader()
        if manage:
            vertical_header.setDefaultSectionSize(max(vertical_header.defaultSectionSize(), Buttons.maxHeight + 4))
        vertical_header.hide()
        self.table.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QtWidgets.QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QtWidgets.QAbstractItemView.EditTrigger.NoEditTriggers)
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(QtWidgets.QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(3, QtWidgets.QHeaderView.ResizeMode.Stretch)
        self.table.itemChanged.connect(self._mark)
        layout.addWidget(self.table, 1)
        self.paginator = QPaginator(page_size=10)
        self.paginator.pageChanged.connect(self._show_page)
        layout.addWidget(self.paginator)

    def set_entries(self, entries):
        self.entries = entries
        self.checked.intersection_update(entry.id for entry in entries)
        self._filter()

    def _filter(self):
        terms = self.search.text().casefold().split()
        values = {key: field.text().strip().casefold() for key, field in self.filters.items()}
        keywords = set(re.split(r"[\s,;]+", values.get("keywords", ""))) - {""}
        name = values.get("name", "")
        application = values.get("application", "")
        self.filtered = [
            entry for entry in self.entries
            if name in entry.name.casefold()
            and application in entry.target_application.casefold()
            and (not keywords or keywords.issubset(re.split(r"[\s,;]+", entry.keywords.casefold())))
            and all(term in " ".join((entry.name, entry.description, entry.keywords, entry.target_application)).casefold() for term in terms)
        ]
        self.paginator.setPageNumber(1, emit=False)
        self.paginator.setItemCount(len(self.filtered), emit=False)
        self._show_page(1, 0, self.paginator.endIndex)
        self.filtered_changed.emit()

    def _show_page(self, page, start, end):
        self.page = self.filtered[start:end]
        with QtCore.QSignalBlocker(self.table):
            self.table.setRowCount(len(self.page))
            for row, entry in enumerate(self.page):
                mark = QtWidgets.QTableWidgetItem()
                mark.setFlags(QtCore.Qt.ItemFlag.ItemIsEnabled | QtCore.Qt.ItemFlag.ItemIsUserCheckable)
                mark.setCheckState(QtCore.Qt.CheckState.Checked if entry.id in self.checked else QtCore.Qt.CheckState.Unchecked)
                self.table.setItem(row, 0, mark)
                name = f"{entry.name} (removed)" if entry.archived else entry.name
                for column, value in enumerate((name, entry.input_kind.capitalize(), entry.description, entry.keywords, entry.target_application), 1):
                    item = QtWidgets.QTableWidgetItem(value)
                    item.setToolTip(value)
                    self.table.setItem(row, column, item)
                if self.manage:
                    self.table.setCellWidget(row, self.table.columnCount() - 1, self._row_actions(entry))
            if self.page:
                self.table.setCurrentCell(0, 1)

    def _row_actions(self, entry):
        controls = QtWidgets.QWidget(self.table)
        layout = QtWidgets.QHBoxLayout(controls)
        layout.setContentsMargins(4, 0, 4, 0)
        edit = QDataPushButton("Edit template…", parent=controls, clicked=lambda: self.edit_requested.emit(entry),
                               tooltip=f"Edit template details and mappings for {entry.name}")
        delete = Buttons.getDeleteWidget(tooltip=f"Delete {entry.name}")
        delete.clicked.connect(lambda: self.delete_requested.emit(entry))
        delete.setAccessibleName(f"Delete {entry.name}")
        delete.setEnabled(not entry.archived)
        for button in (edit, delete):
            layout.addWidget(button)
        return controls

    def _mark(self, item):
        if item.column() == 0:
            entry = self.page[item.row()]
            if item.checkState() == QtCore.Qt.CheckState.Checked:
                self.checked.add(entry.id)
            else:
                self.checked.discard(entry.id)

    def selected(self):
        row = self.table.currentRow()
        return self.page[row] if 0 <= row < len(self.page) else None

    def marked(self):
        return [entry for entry in self.entries if entry.id in self.checked] or ([self.selected()] if self.selected() else [])


class TemplateOutputList(QtWidgets.QWidget):
    edit_requested = QtCore.Signal(object)
    delete_requested = QtCore.Signal(object)

    def __init__(self, parent):
        super().__init__(parent)
        self._outputs = {}
        layout = QtWidgets.QVBoxLayout(self)
        self.table = QtWidgets.QTableWidget(0, 5)
        self.table.setHorizontalHeaderLabels(("Template", "Output device type", "Output device", "Output binding", "Mapping"))
        self.table.setEditTriggers(QtWidgets.QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionMode(QtWidgets.QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.verticalHeader().hide()
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(QtWidgets.QHeaderView.ResizeMode.Interactive)
        header.setStretchLastSection(True)
        self.table.setColumnWidth(0, 155)
        self.table.setColumnWidth(2, 150)
        self.table.setColumnWidth(3, 160)
        self.table.sortItems(3, QtCore.Qt.SortOrder.AscendingOrder)
        self.table.setSortingEnabled(True)
        self.table.itemSelectionChanged.connect(self._selection_changed)
        self.table.cellDoubleClicked.connect(lambda *_: self._edit())
        layout.addWidget(self.table, 1)
        controls = QtWidgets.QHBoxLayout()
        self.edit_button = QDataPushButton("Edit selected template…", parent=self, clicked=self._edit)
        self.delete_button = Buttons.getDeleteWidget(label="Delete selected template…", no_keyboard=False)
        self.delete_button.clicked.connect(self._delete)
        controls.addWidget(self.edit_button)
        controls.addWidget(self.delete_button)
        controls.addStretch()
        layout.addLayout(controls)
        self._selection_changed()

    def invalidate(self):
        self._outputs.clear()

    def set_entries(self, entries):
        with QtCore.QSignalBlocker(self.table):
            self.table.setSortingEnabled(False)
            self.table.setRowCount(0)
            if entries and shared_state.current_profile is not None:
                collector = MappingCollector(shared_state.current_profile, shared_state.master_mode)
                for entry in entries:
                    key = (entry.id, entry.revision)
                    if key not in self._outputs:
                        self._outputs[key] = self._read_outputs(entry, collector)
                    name = f"{entry.name} (removed)" if entry.archived else entry.name
                    for values in self._outputs[key]:
                        row = self.table.rowCount()
                        self.table.insertRow(row)
                        for column, text in enumerate((name, *values)):
                            cell = QtWidgets.QTableWidgetItem(text)
                            cell.setToolTip(text)
                            cell.setData(QtCore.Qt.ItemDataRole.UserRole, entry)
                            self.table.setItem(row, column, cell)
            self.table.setSortingEnabled(True)
            if self.table.rowCount():
                self.table.setCurrentCell(0, 0)
        self._selection_changed()

    @staticmethod
    def _read_outputs(entry, collector):
        item = None
        containers = []
        try:
            item = _draft_input(None, entry)
            containers = materialize(entry, item)
            statistics = ProfileStatistics(entry.name)

            def other_outputs(action):
                device, kind = SIMPLE_OUTPUTS.get(action.tag, ("", action.name))
                if action.tag == "map_to_state":
                    device, kind = "State", "State"
                elif action.tag == "map-to-streamdeck":
                    device, kind = action.device_id, "Stream Deck"
                elif action.tag == "play-sound":
                    device, kind = action.audio_device or "Default audio device", "Audio"
                elif action.tag == "virpil-led":
                    device, kind = action.device.name if action.device else "", "Controller"
                for label in statistics._action_outputs(action):
                    if label:
                        yield Endpoint(device or label, InputType.NotSet, label, device_type=kind)

            outputs = [
                (match.endpoint.device_type or "Joystick", match.endpoint.device, match.endpoint.label, match.path)
                for match in collector.output_bindings(item, containers, other_outputs)
            ]
            return list(dict.fromkeys(outputs)) or [("", "", "No output binding", "")]
        except TEMPLATE_ERRORS:
            return [("", "", "Mapping unavailable", "")]
        finally:
            dispose_mappings(containers)
            if item is not None:
                item.deleteLater()

    def selected(self):
        item = self.table.currentItem()
        return item.data(QtCore.Qt.ItemDataRole.UserRole) if item is not None else None

    def _selection_changed(self):
        entry = self.selected()
        self.edit_button.setEnabled(entry is not None)
        self.delete_button.setEnabled(entry is not None)
        self.delete_button.setText("Delete permanently…" if entry is not None and entry.archived else "Delete selected template…")

    def _edit(self):
        if entry := self.selected():
            self.edit_requested.emit(entry)

    def _delete(self):
        if entry := self.selected():
            self.delete_requested.emit(entry)


class TemplateCatalogDialog(QRememberDialog):
    def __init__(self, parent, anchor=None):
        super().__init__(self.__class__.__name__, width=900, height=545, parent=parent)
        self.setWindowTitle("Mapping template catalog")
        self.anchor = anchor
        self.input_kind = normalized_kind(anchor) if anchor is not None else None
        layout = QtWidgets.QVBoxLayout(self)
        filters = QtWidgets.QHBoxLayout()
        self.compatible = None
        if anchor is not None:
            self.compatible = QtWidgets.QCheckBox(f"Show only {self.input_kind} templates for this input")
            self.compatible.setChecked(True)
            self.compatible.toggled.connect(self._refresh)
            filters.addWidget(self.compatible)
        self.include_removed = QtWidgets.QCheckBox("Include removed templates")
        self.include_removed.toggled.connect(self._refresh)
        filters.addWidget(self.include_removed)
        filters.addStretch()
        layout.addLayout(filters)
        self.templates = TemplateList(self, manage=True)
        self.templates.edit_requested.connect(self._edit_full)
        self.templates.delete_requested.connect(self._delete)
        activate = self._add if anchor is not None else self._edit
        self.templates.table.cellDoubleClicked.connect(lambda *_: activate())
        self.tabs = QtWidgets.QTabWidget()
        self.tabs.addTab(self.templates, "Templates")
        self.outputs = TemplateOutputList(self)
        self.outputs.edit_requested.connect(self._edit_full)
        self.outputs.delete_requested.connect(self._delete)
        self.tabs.addTab(self.outputs, "Mappings by output")
        self.tabs.currentChanged.connect(self._refresh_outputs)
        self.templates.filtered_changed.connect(self._refresh_outputs)
        config = Configuration()
        for key, field in self.templates.filters.items():
            field.setText(config.template_catalog_filters.get(key, ""))
        self.templates.layout().removeWidget(self.templates.filter_widget)
        layout.addWidget(self.templates.filter_widget)
        layout.addWidget(self.tabs, 1)
        controls = QtWidgets.QHBoxLayout()
        for title, callback in (
            ("New…", self._new), ("Duplicate…", self._duplicate), ("Import XML…", self._import), ("Export XML…", self._export),
        ):
            controls.addWidget(QDataPushButton(title, parent=self, clicked=callback))
        controls.addStretch()
        layout.addLayout(controls)
        footer = QtWidgets.QHBoxLayout()
        self.convert_button = QDataPushButton("Convert profile templates to regular mappings", parent=self, clicked=self._convert_profile)
        footer.addWidget(self.convert_button)
        footer.addStretch()
        footer.addWidget(QDataPushButton("Close", parent=self, clicked=self.reject))
        if anchor is not None:
            add = QDataPushButton("Add linked template", parent=self, clicked=self._add)
            add.setEnabled(not anchor.locked)
            add.setDefault(True)
            footer.addWidget(add)
        layout.addLayout(footer)
        catalog_events.changed.connect(self._refresh)
        self._refresh()
        self.apply_window_settings()

    def _refresh(self):
        self.convert_button.setEnabled(any(profile_template_references(shared_state.current_profile)))
        try:
            kind = self.input_kind if self.compatible is not None and self.compatible.isChecked() else None
            self.outputs.invalidate()
            self.templates.set_entries(user_catalog().entries(kind, include_removed=self.include_removed.isChecked()))
        except TEMPLATE_ERRORS as error:
            show_error("Open mapping template catalog", error)

    def _refresh_outputs(self):
        if self.tabs.currentWidget() is self.outputs:
            self.outputs.set_entries(self.templates.filtered)

    def done(self, result):
        Configuration().template_catalog_filters = {key: field.text() for key, field in self.templates.filters.items() if field.text()}
        super().done(result)

    def _convert_profile(self):
        try:
            with ProfileTemplateConversion(profile_template_references(shared_state.current_profile)) as conversion:
                conversion.apply()
        except TEMPLATE_ERRORS as error:
            show_error("Convert profile templates", error)
            return
        self.convert_button.setEnabled(False)

    def _selected_entry(self):
        return self.tabs.currentWidget().selected()

    def _add(self):
        entry = self._selected_entry()
        if entry is None or self.anchor is None or self.anchor.locked:
            return
        if entry.archived:
            show_error("Add linked template", "Edit and save the removed template to restore it before adding a new link.")
            return
        try:
            check_compatible(entry, self.anchor)
            bindings = choose_template_inputs(self, entry)
            if bindings is None:
                return
            self.anchor.templateModel.add(entry, bindings=bindings)
        except TEMPLATE_ERRORS as error:
            show_error("Add linked template", error)
            return
        self.accept()

    def _new(self):
        kind = self.input_kind
        if self.compatible is None or not self.compatible.isChecked():
            kind, accepted = QtWidgets.QInputDialog.getItem(self, "New mapping template", "Input type",
                                                              ["linear", "momentary"], 0 if kind == "linear" else 1, False)
            if not accepted:
                return
        edit_template(self, self.anchor, MappingTemplate.new(kind))

    def _edit(self):
        entry = self._selected_entry()
        if entry:
            self._edit_full(entry)

    def _edit_full(self, entry):
        edit_template(self, self.anchor, entry)

    def _duplicate(self):
        entry = self._selected_entry()
        if entry:
            edit_template(self, self.anchor, replace(entry.duplicate(), name=f"{entry.name} copy"))

    def _delete(self, entry):
        if entry.archived:
            prompt = f"Permanently delete “{entry.name}”? Profiles that use it will need a saved copy of the mapping."
        else:
            prompt = f"Remove “{entry.name}” from the catalog? Existing linked mappings can still use it."
        if not ConfirmBox(prompt, parent=self):
            return
        try:
            catalog = user_catalog()
            if entry.archived:
                catalog.delete_permanently(entry)
            else:
                catalog.delete(entry)
            catalog_events.changed.emit()
        except TEMPLATE_ERRORS as error:
            show_error("Delete mapping template", error)

    def _export(self):
        scopes = ["Filtered entries", "All entries"]
        if self.templates.checked:
            scopes.append("Marked entries")
        selected = self._selected_entry()
        if selected is not None:
            scopes.append("Selected template")
        scope, accepted = QtWidgets.QInputDialog.getItem(self, "Export mapping templates", "Entries to export", scopes, 0, False)
        if not accepted:
            return
        try:
            if scope == "All entries":
                entries = user_catalog().entries(include_removed=self.include_removed.isChecked())
            elif scope == "Marked entries":
                entries = self.templates.marked()
            elif scope == "Selected template":
                entries = [selected]
            else:
                entries = self.templates.filtered
            if not entries:
                show_error("Export mapping templates", "There are no templates in the selected export scope.")
                return
            path, _ = QtWidgets.QFileDialog.getSaveFileName(self, "Export mapping templates", userprofile_path(), "XML files (*.xml)")
            if path:
                write_export(path, entries)
        except TEMPLATE_ERRORS as error:
            show_error("Export mapping templates", error)

    def _import(self):
        path, _ = QtWidgets.QFileDialog.getOpenFileName(self, "Import mapping templates", userprofile_path(), "XML files (*.xml)")
        if not path:
            return
        try:
            root = parse_xml(Path(path).read_bytes())
            kind = self.input_kind
            if root.tag == "container_template" and root.get("input-kind") not in ("linear", "momentary"):
                kind, accepted = QtWidgets.QInputDialog.getItem(self, "Legacy template input type", "Input type",
                                                                  ["linear", "momentary"], 0 if kind == "linear" else 1, False)
                if not accepted:
                    return
            entries = read_export(path, kind)
            dialog = QRememberDialog("ImportMappingTemplates", width=850, height=475, parent=self)
            dialog.setWindowTitle("Select templates to import")
            layout = QtWidgets.QVBoxLayout(dialog)
            layout.addWidget(QtWidgets.QLabel("Mark multiple templates to import them together."))
            listing = TemplateList(dialog)
            listing.set_entries(entries)
            layout.addWidget(listing)
            buttons = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.StandardButton.Ok | QtWidgets.QDialogButtonBox.StandardButton.Cancel)
            buttons.accepted.connect(dialog.accept)
            buttons.rejected.connect(dialog.reject)
            layout.addWidget(buttons)
            dialog.apply_window_settings()
            if dialog.exec():
                catalog = user_catalog()
                pending = []
                for entry in listing.marked():
                    existing = catalog.get(entry.id)
                    if existing is None:
                        pending.append(entry)
                    elif replace(existing, revision=0, archived=False) != entry:
                        if ConfirmBox(f"“{entry.name}” shares an ID with an existing template. Import it as a separate copy?", parent=self):
                            pending.append(entry.duplicate())
                    elif existing.archived:
                        pending.append(existing)
                catalog.save_many(pending)
                catalog_events.changed.emit()
        except TEMPLATE_ERRORS as error:
            show_error("Import mapping templates", error)


def edit_template(parent, anchor, entry):
    try:
        dialog = TemplateEditor(parent, anchor, entry)
    except TEMPLATE_ERRORS as error:
        show_error("Edit mapping template", error)
        return None
    try:
        return dialog.saved if dialog.exec() else None
    finally:
        dialog.deleteLater()


def open_catalog(parent, input_item=None):
    dialog = TemplateCatalogDialog(parent, input_item)
    try:
        dialog.exec()
    finally:
        dialog.deleteLater()


def save_input_mapping(parent, input_item):
    containers = list(input_item.containers)
    if not containers:
        return
    kind = normalized_kind(input_item)
    try:
        seed = MappingTemplate.new(kind, editor_xml(containers, input_item.input_type, kind))
        name = (input_item.mapping_description or "").strip() or _action_summary_name(containers)
        saved = edit_template(parent, input_item, replace(seed, name=name))
        if saved and not input_item.locked and ConfirmBox(
            "Replace this input’s regular containers with a link to the saved template?", parent=parent,
        ):
            bindings = choose_template_inputs(parent, saved)
            if bindings is not None:
                input_item.templateModel.add(saved, replace_mappings=True, bindings=bindings)
    except TEMPLATE_ERRORS as error:
        show_error("Save mapping template", error)
