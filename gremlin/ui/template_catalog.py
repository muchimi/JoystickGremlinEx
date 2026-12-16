"""Dialogs for shared mapping templates and their XML interchange."""

from dataclasses import replace
from pathlib import Path
import sqlite3

from lxml import etree
from PySide6 import QtCore, QtWidgets

from container_plugins.template_reference import check_compatible, dispose_mappings, materialize
from gremlin import shared_state
from gremlin.input_item import InputItem, InputItemMappingWidget
from gremlin.input_types import InputType
from gremlin.joystick_handling import active_loopback
from gremlin.plugin_manager import ContainerPlugins, clone_xml_for_paste
from gremlin.template_catalog import (
    MappingTemplate, mapping_tree, mapping_xml, normalized_kind, parse_xml, read_export, user_catalog, write_export, write_xml,
)
from gremlin.template_inputs import annotate_template_inputs
from gremlin.ui.ui_common import Buttons, ConfirmBox, MessageBox, QDataLineEdit, QDataPushButton, QPaginator, QRememberDialog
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


class TemplateEditor(QRememberDialog):
    def __init__(self, parent, anchor, template, *, section=None):
        details_only = section == "details"
        dialog_name = "TemplateDetails" if details_only else self.__class__.__name__
        super().__init__(dialog_name, width=560 if details_only else 960, height=340 if details_only else 700, parent=parent)
        title = {"details": "Edit template details", "mapping": f"Edit mapping for {template.name}"}.get(section)
        self.setWindowTitle(title or ("Edit mapping template" if template.revision else "New mapping template"))
        self.template = template
        self.saved = None
        self.input_item = None
        self.mapping = None
        self.name_edit = None
        self._draft_ids = {}
        layout = QtWidgets.QVBoxLayout(self)
        if section != "mapping":
            layout.addLayout(self._create_details())
        if not details_only:
            layout.addWidget(self._create_mapping(anchor), 1)
        else:
            layout.addStretch()

        controls = QtWidgets.QHBoxLayout()
        if self.mapping is not None:
            controls.addWidget(QDataPushButton("Save legacy XML…", parent=self, clicked=self._save_xml))
        controls.addStretch()
        controls.addWidget(QDataPushButton("Cancel", parent=self, clicked=self.reject))
        save = QDataPushButton("Save to catalog", parent=self, clicked=self._save)
        save.setDefault(True)
        controls.addWidget(save)
        layout.addLayout(controls)
        self.apply_window_settings()

    def _create_mapping(self, anchor):
        root = mapping_tree(self.template.xml)
        editor_type = InputType.JoystickAxis if self.template.input_kind == "linear" else InputType.JoystickButton
        if editor_type == InputType.JoystickButton and root.get("editor-input") == "hat":
            editor_type = InputType.JoystickHat
        self.input_item = InputItem(
            _editor_mode(anchor), editor_type, input_id=1,
            device_guid=anchor.device_guid if anchor is not None else None,
            override_input_type=InputType.JoystickAxis if self.template.input_kind == "linear" else InputType.JoystickButton,
            editor_only=True,
        )
        self.input_item._update_input()
        try:
            containers = materialize(self.template, self.input_item, remapped_ids=self._draft_ids)
        except Exception:
            self.input_item.deleteLater()
            raise
        for container in containers:
            ContainerPlugins().set_container_data(self.input_item, container)
            self.input_item.containerModel.addContainer(container)

        if self.name_edit is not None and not self.template.revision:
            self.name_edit.setPlaceholderText(_action_summary_name(containers) or "Derived from actions")
        scroll = QtWidgets.QScrollArea()
        scroll.setWidgetResizable(True)
        self.mapping = InputItemMappingWidget(self.input_item, input_type=editor_type, parent=scroll)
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
        form.addRow("Name", self.name_edit)
        form.addRow("Description", self.description_edit)
        form.addRow("Keywords", self.keyword_edit)
        form.addRow("Input type", QtWidgets.QLabel(self.template.input_kind.capitalize()))
        return form

    def _payload(self):
        payload = editor_xml(self.input_item.containers, self.input_item.input_type, self.template.input_kind)
        return etree.tostring(clone_xml_for_paste(payload, restore_ids={draft: saved for saved, draft in self._draft_ids.items()}))

    def _save(self):
        try:
            entry = self.template
            if self.name_edit is not None:
                name = self.name_edit.text().strip()
                if not name and self.input_item is not None and not entry.revision:
                    name = _action_summary_name(self.input_item.containers)
                entry = replace(entry, name=name, description=self.description_edit.toPlainText(), keywords=self.keyword_edit.text())
            if self.mapping is not None:
                entry = replace(entry, xml=self._payload())
            self.saved = user_catalog().save(entry)
        except TEMPLATE_ERRORS as error:
            show_error("Save mapping template", error)
            return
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
    mapping_requested = QtCore.Signal(object)
    delete_requested = QtCore.Signal(object)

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
        self.search.setPlaceholderText("Filter by name, description, or keyword")
        self.search.textChanged.connect(self._filter)
        layout.addWidget(self.search)
        headings = ("Mark", "Name", "Input type", "Description", "Keywords")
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
        self.filtered = [
            entry for entry in self.entries
            if all(term in " ".join((entry.name, entry.description, entry.keywords)).casefold() for term in terms)
        ]
        self.paginator.setPageNumber(1, emit=False)
        self.paginator.setItemCount(len(self.filtered), emit=False)
        self._show_page(1, 0, self.paginator.endIndex)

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
                for column, value in enumerate((name, entry.input_kind.capitalize(), entry.description, entry.keywords), 1):
                    item = QtWidgets.QTableWidgetItem(value)
                    item.setToolTip(value)
                    self.table.setItem(row, column, item)
                if self.manage:
                    self.table.setCellWidget(row, 5, self._row_actions(entry))
            if self.page:
                self.table.setCurrentCell(0, 1)

    def _row_actions(self, entry):
        controls = QtWidgets.QWidget(self.table)
        layout = QtWidgets.QHBoxLayout(controls)
        layout.setContentsMargins(4, 0, 4, 0)
        edit = QDataPushButton("Edit template…", parent=controls, clicked=lambda: self.edit_requested.emit(entry),
                               tooltip=f"Edit details for {entry.name}")
        mapping = QDataPushButton("Edit mapping…", parent=controls, clicked=lambda: self.mapping_requested.emit(entry),
                                  tooltip=f"Edit containers and actions for {entry.name}")
        delete = Buttons.getDeleteWidget(tooltip=f"Delete {entry.name}")
        delete.clicked.connect(lambda: self.delete_requested.emit(entry))
        delete.setAccessibleName(f"Delete {entry.name}")
        delete.setEnabled(not entry.archived)
        for button in (edit, mapping, delete):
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
        self.templates.edit_requested.connect(self._edit_details)
        self.templates.mapping_requested.connect(self._edit_mapping)
        self.templates.delete_requested.connect(self._delete)
        activate = self._add if anchor is not None else self._edit
        self.templates.table.cellDoubleClicked.connect(lambda *_: activate())
        layout.addWidget(self.templates, 1)
        controls = QtWidgets.QHBoxLayout()
        for title, callback in (
            ("New…", self._new), ("Duplicate…", self._duplicate), ("Import XML…", self._import), ("Export XML…", self._export),
        ):
            controls.addWidget(QDataPushButton(title, parent=self, clicked=callback))
        controls.addStretch()
        layout.addLayout(controls)
        footer = QtWidgets.QHBoxLayout()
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
        try:
            kind = self.input_kind if self.compatible is not None and self.compatible.isChecked() else None
            self.templates.set_entries(user_catalog().entries(kind, include_removed=self.include_removed.isChecked()))
        except TEMPLATE_ERRORS as error:
            show_error("Open mapping template catalog", error)

    def _add(self):
        entry = self.templates.selected()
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
        entry = self.templates.selected()
        if entry:
            edit_template(self, self.anchor, entry)

    def _edit_details(self, entry):
        edit_template(self, self.anchor, entry, section="details")

    def _edit_mapping(self, entry):
        edit_template(self, self.anchor, entry, section="mapping")

    def _duplicate(self):
        entry = self.templates.selected()
        if entry:
            edit_template(self, self.anchor, replace(entry.duplicate(), name=f"{entry.name} copy"))

    def _delete(self, entry):
        if entry.archived or not ConfirmBox(
            f"Remove “{entry.name}” from the catalog? Existing linked mappings can still use it.", parent=self,
        ):
            return
        try:
            user_catalog().delete(entry)
            catalog_events.changed.emit()
        except TEMPLATE_ERRORS as error:
            show_error("Delete mapping template", error)

    def _export(self):
        entries = self.templates.marked()
        if not entries:
            return
        path, _ = QtWidgets.QFileDialog.getSaveFileName(self, "Export selected templates", userprofile_path(), "XML files (*.xml)")
        if path:
            try:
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


def edit_template(parent, anchor, entry, *, section=None):
    try:
        dialog = TemplateEditor(parent, anchor, entry, section=section)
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
