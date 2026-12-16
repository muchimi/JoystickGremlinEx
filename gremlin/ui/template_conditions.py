"""Show shared conditions and edit replacements on a single template link."""

from copy import deepcopy
from dataclasses import replace

from lxml import etree
from PySide6 import QtCore, QtWidgets

from gremlin.input_item import BaseActivationCondition, ConditionModel, ConditionView
from gremlin.plugin_manager import clone_xml_for_paste
from gremlin.types import ActivationRule
from gremlin.ui.ui_common import Color, QDataPushButton, QStepTile
from gremlin.util import delete_widget


def _label(text):
    label = QtWidgets.QLabel(text)
    label.setTextFormat(QtCore.Qt.TextFormat.PlainText)
    label.setWordWrap(True)
    return label


def _condition_signature(activation):
    node = deepcopy(activation)
    node.tag = "activation-condition"
    for condition in node.iter("activation-condition", "condition"):
        condition.attrib.pop("condition_id", None)
    # The keyboard serializer assigns a new compatibility GUID on every write.
    for inputs in node.xpath("./condition[@condition-type='keyboard']/input"):
        inputs.attrib.pop("guid", None)
    return etree.tostring(node, method="c14n", with_comments=False)


class TemplateConditionSection(QtWidgets.QWidget):
    """An editable condition group whose draft is applied only to this link."""

    changed = QtCore.Signal()

    def __init__(self, reference, group, parent=None):
        super().__init__(parent)
        self.reference = reference
        self.view = None
        self.main_layout = QtWidgets.QVBoxLayout(self)
        self.main_layout.setContentsMargins(0, 0, 0, 0)
        controls = QtWidgets.QHBoxLayout()
        self.source = _label("")
        self.status = _label("")
        self.status.hide()
        self.apply_button = QDataPushButton("Apply to this link", parent=self, clicked=self._apply)
        self.reset_button = QDataPushButton("Use shared conditions", parent=self, clicked=self._reset)
        controls.addWidget(self.source)
        controls.addStretch(1)
        controls.addWidget(self.apply_button)
        controls.addWidget(self.reset_button)
        self.main_layout.addLayout(controls)
        self.main_layout.addWidget(self.status)
        self._load(group)

    def _load(self, group):
        if self.view is not None:
            self.main_layout.removeWidget(self.view)
            delete_widget(self.view)
        self.group = group
        self._source_signature = _condition_signature(group.activation)
        model = ConditionModel(self.reference, draft=True)
        self.activation = BaseActivationCondition(self.reference, ActivationRule.All, conditions=model)
        xml = clone_xml_for_paste(group.activation)
        self.activation.from_xml(xml, (None, self.reference), self.reference.input_item.toExtraData())
        self.view = ConditionView(self.reference, group.label, activation=self.activation, parent=self)
        self.main_layout.insertWidget(0, self.view)
        self.view.redraw()
        self._initial = None if self._has_incomplete_conditions() else _condition_signature(self.activation.to_xml())
        self.source.setText("This link" if group.overridden else "Shared template")
        self.status.hide()

    def refresh(self, group):
        if _condition_signature(group.activation) == self._source_signature and group.overridden == self.group.overridden:
            self.group = group
            self.view.setTitle(group.label)
        elif not self._has_incomplete_conditions() and _condition_signature(self.activation.to_xml()) == self._initial:
            self._load(group)
        else:
            self.status.setText("The saved conditions changed. Apply to keep your edits or use shared conditions.")
            self.status.show()

    def _has_incomplete_conditions(self):
        return any(not condition.is_valid() for condition in self.activation.conditions)

    def _apply(self):
        if self.reference.input_item.locked:
            return
        if self._has_incomplete_conditions():
            self.status.setText("Complete or remove the unassigned conditions before applying.")
            self.status.show()
            return
        activation = self.activation.to_xml()
        signature = _condition_signature(activation)
        if signature == self._initial:
            return
        self._initial = signature
        self._source_signature = signature
        self.group = replace(self.group, activation=activation, overridden=True)
        self.source.setText("This link")
        self.status.hide()
        self.reference.set_condition_override(self.group.key, activation)
        self.changed.emit()

    def _reset(self):
        if self.reference.input_item.locked:
            return
        key = self.group.key
        self.reference.set_condition_override(key)
        group = next((group for group in self.reference.condition_groups() if group.key == key), None)
        if group is not None:
            self._load(group)
        self.changed.emit()

    def _cleanup_ui(self):
        self.view._cleanup_ui()


class TemplateConditionList(QtWidgets.QWidget):
    changed = QtCore.Signal()

    def __init__(self, reference, parent=None):
        super().__init__(parent)
        self.reference = reference
        self.main_layout = QtWidgets.QVBoxLayout(self)
        colors = Color()
        self.main_layout.addWidget(QStepTile("Template container and action conditions",
                                             background_color=colors.templateHeaderBackgroundColor(),
                                             foreground_color=colors.templateHeaderTextColor()))
        self.group_layout = QtWidgets.QVBoxLayout()
        self.main_layout.addLayout(self.group_layout)
        self.sections = {}
        self.refresh()

    def refresh(self):
        groups = self.reference.condition_groups()
        current = {group.key for group in groups}
        for key in self.sections.keys() - current:
            section = self.sections.pop(key)
            self.group_layout.removeWidget(section)
            delete_widget(section)
        for index, group in enumerate(groups):
            if group.key not in self.sections:
                section = TemplateConditionSection(self.reference, group, parent=self)
                section.changed.connect(self._section_changed)
                self.sections[group.key] = section
            else:
                section = self.sections[group.key]
                section.refresh(group)
            if self.group_layout.indexOf(section) != index:
                self.group_layout.insertWidget(index, section)
        self.setVisible(bool(groups))

    def _section_changed(self):
        self.refresh()
        self.changed.emit()
