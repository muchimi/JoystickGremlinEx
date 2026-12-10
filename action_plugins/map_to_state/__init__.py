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

"""MaptoState - maps to a state"""

from __future__ import annotations  # deprecated with python 3.14+

import html
import logging
import random
import threading
import time
from enum import Enum
from typing import ClassVar

from lxml import etree as ElementTree
from PySide6 import QtCore, QtGui, QtWidgets
from shiboken6 import Shiboken

import gremlin.base_profile
import gremlin.config
import gremlin.execution_graph
import gremlin.input_item
import gremlin.ui.state_device
import gremlin.ui.ui_common
import gremlin.util
import vjoy.vjoy
from gremlin.input_types import InputType
from gremlin.types import ButtonOutputMode, SyncMode
from gremlin.ui.ui_common import (
    AutoSize,
    Buttons,
    Color,
    ConfirmBox,
    MessageBox,
    QDataCheckbox,
    QDataComboBox,
    QDataLineEdit,
    QDataPushButton,
    QDataRadioButton,
    QDataRadioButtonGroup,
    QDelayWidget,
    QExecuteWidget,
    QIconLabel,
    QInfoBox,
    QIntLineEdit,
    QRememberDialog,
    QSyncModeWidget,
    getGridContainer,
    getHContainer,
    getVContainer,
    synchronize_grids,
)
from gremlin.util import safe_format, safe_read

syslog = logging.getLogger("system")


class MapToStateActionMode(Enum):
    """Enumeration for other action modes"""

    NONE = 0  # do nothing
    TOGGLE = 1  # flip the other states
    SET_ON = 2  # set the other states on
    SET_OFF = 3  # set the other states off
    SET_XOR = 4  # set the other states to XOR (set if different)
    SET_AND = 5  # set the other states to AND (set other state is also )
    SET_OR = 6  # set the other states to OR (set if any are on)


class StateAddDialog(QRememberDialog):
    """add state dialog - allows state creation directly from the state mapper"""

    def __init__(self, parent=None):
        super().__init__(self.__class__.__name__, parent=parent)
        main_layout = QtWidgets.QVBoxLayout(self)
        self.setWindowTitle("Add State")
        self.setWindowModality(QtCore.Qt.ApplicationModal)

        self.default_value = False

        widgets = []

        self.state_widget = QDataLineEdit()
        widget, layout = getGridContainer(["State:", self.state_widget])
        widgets.append(widget)

        self._state = None

        main_layout.addWidget(widget)

        self.description_widget = QDataLineEdit()
        widget, layout = getGridContainer(["Description:", self.description_widget])
        widgets.append(widget)

        main_layout.addWidget(widget)

        synchronize_grids(widgets)

        self._default_on_widget = QDataRadioButton("On", True)
        self._default_off_widget = QDataRadioButton("Off", False)
        self._default_off_widget.setChecked(True)
        self._default_off_widget.clicked.connect(self._default_changed)
        self._default_on_widget.clicked.connect(self._default_changed)

        widget = getHContainer(["Default:", self._default_on_widget, self._default_off_widget], widget_only=True)
        main_layout.addWidget(widget)

        self.ok_widget = QDataPushButton("Ok")
        self.ok_widget.clicked.connect(self._ok_button_cb)

        self.cancel_widget = QDataPushButton("Cancel")
        self.cancel_widget.clicked.connect(self._cancel_button_cb)

        widget = getHContainer([self.ok_widget, self.cancel_widget], left_stretch=True, widget_only=True, auto_size=True)
        main_layout.addWidget(widget)

    @QtCore.Slot(bool)
    def _default_changed(self, checked: bool):
        widget = self.sender()
        self.default_value = widget.data

    @QtCore.Slot()
    def _ok_button_cb(self):
        """ok button pressed"""
        key = self.state_widget.text()
        if not key:
            MessageBox(title="Invalid State", prompt="State cannot be blank", parent=self)
            return
        sd = gremlin.ui.state_device.StateData()
        if sd.exists(key):
            MessageBox(title="Duplicate State", prompt=f"State {key} already exists", parent=self)
            self._state = sd.getState(key)
            return
        self._state = sd.register(key, self.default_value, self.description_widget.text())

        self.accept()

    def _cancel_button_cb(self):
        """cancel button pressed"""
        self.reject()

    @property
    def key(self) -> str:
        return self.state_widget.text()

    @property
    def state(self) -> gremlin.ui.state_device.StateInputItem:
        return self._state

    @property
    def description(self) -> str:
        return self.description_widget.text()


class StateSelectDialog(QRememberDialog):
    """Find a writable state by text, category, and attributes."""

    def __init__(self, states, current_key=None, parent=None):
        super().__init__("MapToStateSelect", width=780, height=480, parent=parent)
        self.setWindowTitle("Select State")
        self.state = None
        self._states = {state.key: state for state in states if not state.isExpression}
        self._config = gremlin.config.Configuration()

        self._filters = gremlin.input_item.FilterControlWidget(self._states.values(), show_presets=False)
        self._filters.search_input.setPlaceholderText("Search by state name or description…")
        self._match_any = QDataCheckbox("Match any selected attribute")
        self._match_any.setToolTip("By default, a state must have all selected attributes.")
        self._match_any.setVisible(bool(self._filters.attribute_actions))

        options = self._config.map_to_state_picker_filter
        try:
            self._filters.setFilterOptions(options)
        except ValueError:
            self._filters.clearFilters()
        self._match_any.setChecked(options.get("match_any") is True)

        self._results = QtWidgets.QTreeWidget()
        self._results.setRootIsDecorated(False)
        self._results.setUniformRowHeights(True)
        self._results.setHeaderLabels(["State", "Description", "Category", "Attributes"])
        header = self._results.header()
        header.setSectionResizeMode(0, QtWidgets.QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(1, QtWidgets.QHeaderView.ResizeMode.Stretch)
        self._count = QtWidgets.QLabel()
        self._select = Buttons.getOkWidget(label="Select", callback=self._accept_selection)
        clear = QDataPushButton("Clear Filters", clicked=self._clear_filters)
        cancel = Buttons.getCancelWidget(callback=self.reject)

        layout = QtWidgets.QVBoxLayout(self)
        layout.addWidget(self._filters)
        layout.addWidget(self._match_any)
        layout.addWidget(self._results, 1)
        buttons = getHContainer([self._select, cancel], right_stretch=False, widget_only=True, auto_size=True)
        layout.addWidget(getHContainer([self._count, clear, "||", buttons], widget_only=True))

        self._filters.searchChanged.connect(self._update_results)
        self._filters.categoryChanged.connect(self._update_results)
        self._filters.attributesChanged.connect(self._update_results)
        self._match_any.toggled.connect(self._update_results)
        self._results.itemSelectionChanged.connect(self._update_select_button)
        self._results.itemDoubleClicked.connect(self._accept_selection)
        self.finished.connect(self._save_filter)
        self._update_results(current_key=current_key)
        self._filters.search_input.setFocus()

    def _clear_filters(self):
        self._match_any.setChecked(False)
        self._filters.clearFilters()

    def _update_results(self, *_args, current_key=None):
        if current_key is None and (current := self._results.currentItem()) is not None:
            current_key = current.text(0)
        options = self._filters.getFilterOptions()
        search = options["search"].strip().casefold()
        category = options["category"]
        attributes = {attribute.casefold() for attribute in options["attributes"]}
        match_any = self._match_any.isChecked()

        selected = None
        rows = []
        for state in self._states.values():
            description = state.description or ""
            if search not in state.key.casefold() and search not in description.casefold():
                continue
            if category is not None and state.category_name != category:
                continue
            state_attributes = state.getAttributes()
            if attributes:
                keys = {attribute.casefold() for attribute in state_attributes}
                matches = bool(attributes & keys) if match_any else attributes <= keys
                if not matches:
                    continue
            row = QtWidgets.QTreeWidgetItem(
                [
                    state.key,
                    description,
                    state.category_name,
                    ", ".join(sorted(state_attributes, key=str.casefold)),
                ]
            )
            rows.append(row)
            if state.key == current_key:
                selected = row

        with QtCore.QSignalBlocker(self._results):
            self._results.clear()
            self._results.addTopLevelItems(rows)
            if selected is not None:
                self._results.setCurrentItem(selected)
        self._count.setText(f"{len(rows):,} of {len(self._states):,} states")
        self._update_select_button()

    def _update_select_button(self):
        self._select.setEnabled(bool(self._results.selectedItems()))

    def _accept_selection(self):
        selected = self._results.selectedItems()
        if selected:
            self.state = self._states[selected[0].text(0)]
            self.accept()

    def _save_filter(self):
        self._config.map_to_state_picker_filter = {
            **self._filters.getFilterOptions(),
            "match_any": self._match_any.isChecked(),
        }


class StringPickListWidget(QtWidgets.QWidget):
    """sorted list of strings the user fills by picking from the available names"""

    changed = QtCore.Signal(list)

    def __init__(self, items: list[str], names_callback, none_text: str, parent=None, jump_callback=None):
        super().__init__(parent)
        self._names_callback = names_callback
        self._none_text = none_text

        self._list = QtWidgets.QListWidget()
        self._list.setSelectionMode(QtWidgets.QAbstractItemView.SelectionMode.ExtendedSelection)
        self._list.setSortingEnabled(True)
        self._list.setMaximumHeight(90)
        self._list.addItems(items)
        self._list.itemSelectionChanged.connect(self._update_buttons)

        self._pick_button = QtWidgets.QPushButton("Pick...")
        self._pick_button.clicked.connect(self._pick_clicked)
        self._remove_button = QtWidgets.QPushButton("Remove")
        self._remove_button.clicked.connect(self._remove_clicked)

        buttons = QtWidgets.QVBoxLayout()
        buttons.addWidget(self._pick_button)
        buttons.addWidget(self._remove_button)
        self._jump_button = None
        if jump_callback is not None:
            self._jump_button = QDataPushButton(
                "Go to State", clicked=lambda: jump_callback(self._list.selectedItems()[0].text())
            )
            buttons.addWidget(self._jump_button)
        buttons.addStretch()

        layout = QtWidgets.QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self._list, 1)
        layout.addLayout(buttons)
        self._update_buttons()

    def items(self) -> list[str]:
        return [self._list.item(i).text() for i in range(self._list.count())]

    def _update_buttons(self):
        count = len(self._list.selectedItems())
        self._remove_button.setEnabled(count > 0)
        if self._jump_button is not None:
            self._jump_button.setEnabled(count == 1)

    def _pick_clicked(self):
        names = self._names_callback()
        selected = set(self.items())
        menu = QtWidgets.QMenu(self)
        if not names:
            menu.addAction(self._none_text).setEnabled(False)
        for name in names:
            action = menu.addAction(name)
            action.setCheckable(True)
            action.setChecked(name in selected)
            action.toggled.connect(lambda checked, n=name: self._toggle(n, checked))
        menu.exec(self._pick_button.mapToGlobal(QtCore.QPoint(0, self._pick_button.height())))

    def _toggle(self, name: str, checked: bool):
        matches = self._list.findItems(name, QtCore.Qt.MatchFlag.MatchExactly)
        if checked and not matches:
            self._list.addItem(name)
        elif not checked and matches:
            self._list.takeItem(self._list.row(matches[0]))
        self.changed.emit(self.items())

    def _remove_clicked(self):
        for item in self._list.selectedItems():
            self._list.takeItem(self._list.row(item))
        self.changed.emit(self.items())


class MapToStateWidget(gremlin.input_item.AbstractActionWidget):
    """UI widget for mapping inputs to modify a state"""

    def __init__(self, action_data, parent=None):
        """Creates a new instance.

        :param action_data the data managed by this widget
        :param parent the parent of this widget
        """
        super().__init__(action_data, QtWidgets.QVBoxLayout, parent=parent)

    def _create(self, action_data):
        self.action_data: MapToState = action_data

    def _create_ui(self):
        """Creates the UI components."""
        if not Shiboken.isValid(self):
            return

        self.state_selector = QDataComboBox()
        self.state_selector.currentIndexChanged.connect(self._state_changed)
        self.state_description_widget = QtWidgets.QLabel()

        self.add_widget = Buttons.getAddWidget(tooltip="Add a new state", callback=self._add_state)
        select_widget = Buttons.getSearchWidget(
            label="Select…",
            tooltip="Find a state by name, category, or attributes",
            callback=self._select_state,
        )

        target_options = [
            ("State (single)", "state", "Apply the action to the selected state"),
            ("States (multi)", "states", "Apply the action to every state in the list"),
            ("Category", "category", "Apply the action to every state in the selected category"),
            ("Attributes", "attributes", "Apply the action to every state that has any of the listed attributes"),
        ]
        self.target_widget = QDataRadioButtonGroup(
            options=target_options, callback=self._target_mode_changed, value=self.action_data.target_mode, label="Apply to:"
        )
        self.main_layout.addWidget(self.target_widget)

        # attribute selector
        self.attributes_list_widget = StringPickListWidget(
            self.action_data.attributes, lambda: gremlin.ui.state_device.StateData().getAttributes(), "No attributes defined"
        )
        self.attributes_list_widget.setToolTip("States having any of these attributes are targeted")
        self.attributes_list_widget.changed.connect(self._attributes_changed)
        w1 = QtWidgets.QLabel("Attributes")
        self.attributes_container_widget = getHContainer([w1, self.attributes_list_widget, "||"], widget_only=True, align_top=True)
        self.main_layout.addWidget(self.attributes_container_widget)

        # category selector
        self.categories_list_widget = StringPickListWidget(
            self.action_data.categories, lambda: gremlin.ui.state_device.StateData().getCategories(), "No categories defined"
        )
        self.categories_list_widget.setToolTip("States in any of these categories are targeted")
        self.categories_list_widget.changed.connect(self._categories_changed)
        w2 = QtWidgets.QLabel("Categories")
        self.categories_container_widget = getHContainer([w2, self.categories_list_widget, "||"], widget_only=True, align_top=True)

        self.main_layout.addWidget(self.categories_container_widget)

        # multiple state selector
        self.states_list_widget = StringPickListWidget(
            self.action_data.states,
            lambda: gremlin.ui.state_device.StateData().getStateNames(),
            "No states defined",
            jump_callback=self._jump_to_state,
        )
        self.states_list_widget.setToolTip("All of these states are targeted")
        self.states_list_widget.changed.connect(self._states_changed)
        self.states_container_widget = getHContainer(["States:", self.states_list_widget, "||"], widget_only=True, align_top=True)
        self.main_layout.addWidget(self.states_container_widget)

        # states impacted by the category / attributes selection
        self.impacted_list_widget = QtWidgets.QListWidget()
        self.impacted_list_widget.setMaximumHeight(90)
        self.impacted_list_widget.setSelectionMode(QtWidgets.QAbstractItemView.SelectionMode.NoSelection)
        w3 = QtWidgets.QLabel("Impacted states:")

        self.impacted_container_widget = getHContainer([w3, self.impacted_list_widget, "||"], widget_only=True, align_top=True)
        self.impacted_container_widget.setToolTip("States currently matched by the selection")
        self.main_layout.addWidget(self.impacted_container_widget)

        # make the labels the same width
        AutoSize([w1, w2, w3])

        # state selector
        self._jump_state_button = QDataPushButton(
            "Go to State",
            tooltip="Open the selected state on the State device tab",
            clicked=lambda: self._jump_to_state(self.state_selector.currentData()),
            enabled=False,
        )
        self.state_selector_widget = getHContainer(
            ["State:", self.state_selector, select_widget, self.add_widget, self._jump_state_button], widget_only=True
        )
        self.main_layout.addWidget(self.state_selector_widget)

        widget = getHContainer(["Description:", self.state_description_widget], widget_only=True)
        self.main_layout.addWidget(widget)

        self.button_pulse_widget = QDelayWidget()
        self.button_pulse_widget.setToolTip("Delay in milliseconds")
        self.button_pulse_widget.setValue(self.action_data.pulse_delay)
        self.button_pulse_widget.valueChanged.connect(self._handle_pulse_delay_changed)

        self.button_pulse_repeat_widget = QDelayWidget()
        self.button_pulse_repeat_widget.setToolTip("Repeat delay in milliseconds")
        self.button_pulse_repeat_widget.setValue(self.action_data.pulse_repeat_delay)
        self.button_pulse_repeat_widget.valueChanged.connect(self._handle_pulse_repeat_value_changed)

        self.button_repeat_widget = QDataCheckbox(
            "Pulse repeat",
            value=self.action_data.pulse_repeat,
            tooltip="When enabled, pulses are repeated while the input is triggered.",
            callback=self._handle_pulse_repeat_mode_changed,
        )

        self.button_pulse_toggles_widget = QDataCheckbox(
            "Pulse inverts state",
            tooltip="When enabled, pulses will toggle the state to its inverted value while pulsed.\nWhen disabled, the state will be on when pulsed, off when not.",
            value=self.action_data.pulse_toggles,
            callback=self._handle_pulse_toggles_changed,
        )

        widgets = [
            self.button_pulse_widget,
            self.button_repeat_widget,
            self.button_pulse_repeat_widget,
            self.button_pulse_toggles_widget,
            "||",
        ]

        self.container_pulse_widget = getHContainer(widgets, label="Pulse Options:", widget_only=True)

        # map to state modes
        mode_options = [
            ("NoOp", "none", "No state change will occur"),
            ("Hold", "actual", "The state is set based on the pressed/release input state"),
            ("Press (on)", "press", "Sets the state"),
            ("Release (off)", "release", "Releases the state"),
            ("Pulse", "pulse", "Pulses the state delay milliseconds (the state is set and released regardless of current state)"),
            ("Toggle", "toggle", "Toggles the state"),
            ("Invert", "invert", "Set the state to the reversed input (off if pressed, on if released)"),
            ("Latch", "latch", "When the state is set, it starts a timer that will ignore ON re-triggers until the state is set to OFF or the timer lapses."),
        ]

        widget = QDataRadioButtonGroup(options=mode_options, callback=self._mode_changed, value=self.action_data.mode, label="Mode:")

        self.main_layout.addWidget(widget)
        self.mode_widget = widget

        # action modes
        action_modes = [
            ("NoOp", MapToStateActionMode.NONE, "Do Nothing"),
            ("Toggle", MapToStateActionMode.TOGGLE, "Toggle the state"),
            ("Release (off)", MapToStateActionMode.SET_OFF, "Set the state to off"),
            ("Press (on)", MapToStateActionMode.SET_ON, "Set the state to on"),
            ("XOR", MapToStateActionMode.SET_XOR, "Set other states if different from this one"),
            ("AND", MapToStateActionMode.SET_AND, "Set other states only if this state is also set"),
            ("OR", MapToStateActionMode.SET_OR, "Set other states if this state is set"),
        ]

        widgets = []
        widget = QDataRadioButtonGroup(
            options=action_modes, callback=self._handle_action_mode_changed, value=self.action_data.action_mode, label="Other State Mode:"
        )
        widgets.append(widget)

        widget = QDataCheckbox(
            "Category Only",
            value=self.action_data.other_state_category_only,
            callback=self._handle_other_state_category_only_changed,
            tooltip="If enabled, the other state action will only apply to states within the same category as the other state.",
        )
        widgets.append(widget)
        widgets.append("||")
        widget = getHContainer(widgets, widget_only=True)

        self.main_layout.addWidget(widget)

        widgets = []
        widget = QDataCheckbox(
            "Randomize",
            value=self.action_data.randomize_mode,
            callback=self._handle_randomize_mode_changed,
            tooltip="Enables randomize mode for press, release, toggle, invert modes which is the chance of the action being performed when triggered.",
        )
        widgets.append(widget)

        self.randomize_weight_widget = QIntLineEdit(
            min_range=0, max_range=100, value=int(self.action_data.randomize_weight * 100), callback=self._handle_randomize_weight_changed
        )
        widgets.append("|")
        widgets.append("Skip Chance %:")
        widgets.append(self.randomize_weight_widget)

        self.container_randomize_widget = getHContainer(
            widgets,
            widget_only=True,
            left_margin=8,
            tooltip="If enabled, the state change is randomized.  The skip chance percentage of 0 means never skipped, 100 always skipped, 50 is a 50/50 chance of skipping.\nThis mode is meant to be used in a wiggle scenario when radomized state changes are required.",
        )

        widget = QDelayWidget(
            value=self.action_data.latch_delay,
            callback=self._handle_latch_delay_changed,
        )
        self.container_latch_widget = getHContainer(
            widget, "Latch delay (ms):", widget_only=True, left_margin=12, tooltip="Latch timeout delay in milliseconds"
        )

        self.main_layout.addWidget(self.container_pulse_widget)
        self.main_layout.addWidget(self.container_randomize_widget)
        self.main_layout.addWidget(self.container_latch_widget)

        self._execute_widget = QExecuteWidget(self.action_data.exec_on_press, self.action_data.exec_on_release)
        self._execute_widget.pressChanged.connect(self._execute_on_press_changed)
        self._execute_widget.releaseChanged.connect(self._execute_on_release_changed)

        self._sync_widget = QSyncModeWidget(mode=self.action_data.sync_mode, label="State on profile start:", callback=self._sync_changed)

        self._reset_default_widget = QDataCheckbox(
            label="Reset to Default on stop",
            tooltip="If enabled, state values will return to default values on profile stop",
            callback=self._handle_reset_default_changed,
            value=self.action_data.reset_default_on_stop,
        )

        widgets = [self._execute_widget, self._reset_default_widget, "||"]
        widget = getHContainer(widgets, widget_only=True)
        self.main_layout.addWidget(widget)

        widgets = [self._sync_widget]
        widget = getHContainer(widgets, left_margin=12, widget_only=True)

        self.main_layout.addWidget(widget)

        # info box
        msg = """Please select the <b>state</b> the action applies to.  The state change in the <b>mode</b> options will only apply to the selected state.
        Optionally, a state change can also be applied to the other states defined in the profile.
        You can choose to limit the <b>other state mode</b> to states within the same category as the selected state, or it can apply to all other states regardless of category.
        If there are no other states, the <b>other state mode</b> will have no effect.
        If both <b>mode</b> and <b>other state mode</b> are set to <b>NoOp</b>, the action will do nothing."""
        widget = QInfoBox(msg, hide_key="map_to_state_info")
        self.main_layout.addWidget(widget)

        self.populate_selector()

        self.container_hat_widget = None
        self._create_hat_mapping()

        # gremlin.util.singleShot(self._update_ui)
        self._update_ui()

    def _handle_action_mode_changed(self, value):
        self.action_data.action_mode = value

    def _target_mode_changed(self, value):
        self.action_data.target_mode = value
        self._update_ui()

    @QtCore.Slot(list)
    def _attributes_changed(self, items: list):
        self.action_data.attributes = list(items)
        self._update_impacted()

    @QtCore.Slot(list)
    def _categories_changed(self, items: list):
        self.action_data.categories = list(items)
        self._update_impacted()

    def _update_impacted(self):
        """refreshes the list of states matched by the category / attributes selection"""
        self.impacted_list_widget.clear()
        if self.action_data.target_mode in ("category", "attributes"):
            self.impacted_list_widget.addItems(sorted((s.key for s in self.action_data.target_states()), key=str.casefold))

    @QtCore.Slot(list)
    def _states_changed(self, items: list):
        self.action_data.states = list(items)

    def _handle_other_state_category_only_changed(self, checked: bool):
        self.action_data.other_state_category_only = checked

    def _sync_changed(self, mode):
        self.action_data.sync_mode = mode

    @QtCore.Slot(bool)
    def _handle_randomize_mode_changed(self, checked: bool):
        self.action_data.randomize_mode = checked
        self._update_ui()

    @QtCore.Slot(int)
    def _handle_randomize_weight_changed(self, value: int):
        self.action_data.randomize_weight = value / 100

    @QtCore.Slot(int)
    def _handle_latch_delay_changed(self, value: int):
        self.action_data.latch_delay = value

    @QtCore.Slot(bool)
    def _handle_reset_default_changed(self, checked: bool):
        self.action_data.reset_default_on_stop = checked

    @QtCore.Slot(bool)
    def _execute_on_press_changed(self, checked: bool):
        self.action_data.exec_on_press = checked

    @QtCore.Slot(bool)
    def _execute_on_release_changed(self, checked: bool):
        self.action_data.exec_on_release = checked

    @QtCore.Slot(bool)
    def _handle_pulse_repeat_mode_changed(self, checked: bool):
        self.action_data.pulse_repeat = checked
        self._update_ui()

    def _handle_pulse_repeat_value_changed(self, value: int):
        """called when the pulse value changes"""
        self.action_data.pulse_repeat_delay = value

    def _handle_pulse_toggles_changed(self, checked: bool):
        self.action_data.pulse_toggles = checked

    def _select_state(self):
        states = gremlin.ui.state_device.StateData().getStates().values()
        dialog = StateSelectDialog(states, self.action_data.key, self)
        if dialog.exec() == QtWidgets.QDialog.DialogCode.Accepted and dialog.state is not None:
            self.action_data.state = dialog.state
            self.populate_selector()
            self.action_modified.emit()

    @QtCore.Slot()
    def _add_state(self):
        """adds a new state"""
        self.button_press_dialog = StateAddDialog(self)
        self.button_press_dialog.accepted.connect(self._state_added)
        self.button_press_dialog.rejected.connect(self._handle_button_press_dialog_rejected)
        gremlin.util.centerDialog(self.button_press_dialog)
        self.button_press_dialog.show()

    @QtCore.Slot()
    def _state_added(self):
        state = self.button_press_dialog.state
        self.action_data.state = state
        self.populate_selector()
        gremlin.util.delete_widget(self.button_press_dialog)
        self.button_press_dialog = None
        # update the UI to reflect the newly added state
        el = gremlin.event_handler.EventListener()
        el.state_added.emit(state)

    def _handle_button_press_dialog_rejected(self):
        gremlin.util.delete_widget(self.button_press_dialog)
        self.button_press_dialog = None

    def _state_crud(self):
        # update the selector
        self.populate_selector()

    def populate_selector(self):
        gremlin.util.InvokeUiMethod(self._populate_selector_ui)  # ensure on UI thread

    def _populate_selector_ui(self):
        """updates the available states"""
        with QtCore.QSignalBlocker(self.state_selector):
            self.state_selector.clear()
            sd = gremlin.ui.state_device.StateData()
            for key, data in sd.getStates().items():
                # syslog.info(f"found state: {key}")
                self.state_selector.addItem(key, data)

            state = self.action_data.state
            if state:
                index = self.state_selector.findText(state.key)
                if index != -1:
                    self.state_selector.setCurrentIndex(index)
                else:
                    syslog.warning(
                        f"STATE: attempt to select state failed - [{state.key}] - state not found - defaulting to [{self.state_selector.currentText()}]."
                    )

            else:
                key = self.action_data.key
                if key:
                    index = self.state_selector.findText(key)
                    if index != -1:
                        self.state_selector.setCurrentIndex(index)
                    else:
                        syslog.warning(
                            f"STATE: attempt to select state failed - [{key}] - state not found - defaulting to [{self.state_selector.currentText()}]."
                        )
                else:
                    # pick the first as the default
                    self.action_data.state = self.state_selector.currentData()

            if self.state_selector.count():
                data = self.state_selector.currentData()
                self.setDescription(data.description)
            self._jump_state_button.setEnabled(self.state_selector.currentData() is not None)

    def setDescription(self, value):
        self.state_description_widget.setText(value if value else "n/a")

    @QtCore.Slot()
    def _state_changed(self):
        state = self.state_selector.currentData()
        self.setDescription(state.description if state else None)
        self.action_data.state = state
        self._jump_state_button.setEnabled(state is not None)

    @staticmethod
    def _jump_to_state(state):
        if isinstance(state, str):
            state = gremlin.ui.state_device.StateData().getState(state)
        if state is not None:
            gremlin.event_handler.EventListener().select_input.emit(
                gremlin.shared_state.state_tab_guid, InputType.State, state, True, True, False, {"reveal_input": True}
            )

    def unhook(self):
        gremlin.util.clear_layout(self.main_layout)

    def _populate_ui(self):
        """Populates the UI components."""

    @QtCore.Slot()
    def _mode_changed(self, mode):
        self.action_data.mode = mode
        self._update_ui()

    def _update_ui(self):
        if not Shiboken.isValid(self):
            return

        input_type = self._get_input_type()
        latch_delay_visible = self.action_data.mode == "latch"
        hat_visible = input_type == InputType.JoystickHat
        state_visible = not hat_visible
        repeat_visible = self.action_data.pulse_repeat
        pulse_visible = hat_visible or self.action_data.mode == "pulse"

        self.container_latch_widget.setVisible(latch_delay_visible)

        self.target_widget.setVisible(True)
        self.attributes_container_widget.setVisible(self.action_data.target_mode == "attributes")
        self.state_selector_widget.setVisible(state_visible and self.action_data.target_mode == "state")
        self.states_container_widget.setVisible(self.action_data.target_mode == "states")
        self.impacted_container_widget.setVisible(self.action_data.target_mode in ("category", "attributes"))
        self._update_impacted()
        self.categories_container_widget.setVisible(self.action_data.target_mode == "category")
        # self.button_pulse_widget.setVisible(state_visible and self.action_data.mode == "pulse")
        self.mode_widget.setVisible(state_visible)
        if self.container_hat_widget:
            self.container_hat_widget.setVisible(hat_visible)
            self.container_hat_options_widget.setVisible(hat_visible)
            self.container_hat_grid_widget.setVisible(hat_visible)

        self.container_pulse_widget.setVisible(pulse_visible)

        self.button_pulse_repeat_widget.setVisible(repeat_visible)

        randomize_enabled = self.action_data.mode != "pulse"  # in ("toggle","press","release","toggle","invert")
        self.container_randomize_widget.setEnabled(randomize_enabled)
        self.randomize_weight_widget.setEnabled(self.action_data.randomize_mode)

    @QtCore.Slot(int)
    def _handle_pulse_delay_changed(self, value: int):
        self.action_data.pulse_delay = value

    def _create_hat_mapping(self):

        if self._get_input_type() != InputType.JoystickHat:
            return

        """ creates the 8 way hat inputs based on the hat input value """
        self.container_hat_widget = QtWidgets.QWidget()
        self.container_hat_widget.setContentsMargins(0, 0, 0, 0)

        self.container_hat_layout = QtWidgets.QVBoxLayout(self.container_hat_widget)
        self.container_hat_layout.setContentsMargins(0, 0, 0, 0)

        self.container_hat_grid_widget = QtWidgets.QWidget()
        self.container_hat_grid_layout = QtWidgets.QGridLayout(self.container_hat_grid_widget)

        self.container_hat_options_widget = QtWidgets.QWidget()
        self.container_hat_options_widget.setContentsMargins(0, 0, 0, 0)
        self.container_hat_options_layout = QtWidgets.QHBoxLayout(self.container_hat_options_widget)

        self.main_layout.addWidget(self.container_hat_widget)

        self.cb_hat_list = []
        self.rb_hat_list = {}
        # self.rb_hat_pulse_list = []

        self.hat_pulse_widget = QtWidgets.QPushButton("All Pulse")
        self.hat_pulse_widget.setToolTip("Sets all mappings to pulse mode")
        self.hat_hold_widget = QtWidgets.QPushButton("All Hold")
        self.hat_hold_widget.setToolTip("Sets all mappings to hold mode")

        self.hat_press_widget = QtWidgets.QPushButton("All Press")
        self.hat_press_widget.setToolTip("Sets all mappings to press mode")

        self.hat_release_widget = QtWidgets.QPushButton("All Release")
        self.hat_release_widget.setToolTip("Sets all mappings to release mode")

        self.hat_noop_widget = QtWidgets.QPushButton("All NoOp")
        self.hat_noop_widget.setToolTip("Sets all mappings to NoOp (do nothing) mode")

        self.hat_latch_widget = QtWidgets.QPushButton("All Latch")
        self.hat_latch_widget.setToolTip("Sets all mappings to Latch mode")

        self.hat_unmap_widget = QtWidgets.QPushButton("Clear Buttons")
        self.hat_unmap_widget.setToolTip("Clears all mappings")
        self.hat_map_widget = QtWidgets.QPushButton("Map Buttons")
        self.hat_map_widget.setToolTip("Maps all positions sequentially using the first button as the reference if set.")

        self.hat_hold_widget.clicked.connect(self._set_all_hold)
        self.hat_pulse_widget.clicked.connect(self._set_all_pulse)
        self.hat_press_widget.clicked.connect(self._set_all_press)
        self.hat_release_widget.clicked.connect(self._set_all_release)
        self.hat_noop_widget.clicked.connect(self._set_all_noop)
        self.hat_latch_widget.clicked.connect(self._set_all_latch)

        self.hat_unmap_widget.clicked.connect(self._clear_map)
        self.hat_map_widget.clicked.connect(self._auto_map)

        self.container_hat_options_layout.addWidget(self.hat_hold_widget)
        self.container_hat_options_layout.addWidget(self.hat_pulse_widget)
        self.container_hat_options_layout.addWidget(self.hat_press_widget)
        self.container_hat_options_layout.addWidget(self.hat_release_widget)
        self.container_hat_options_layout.addWidget(self.hat_noop_widget)
        self.container_hat_options_layout.addWidget(self.hat_latch_widget)
        self.container_hat_options_layout.addWidget(self.hat_unmap_widget)
        self.container_hat_options_layout.addWidget(self.hat_map_widget)
        self.container_hat_options_layout.addStretch()

        positions = self.action_data.hat_positions

        self.container_hat_layout.addWidget(self.container_hat_options_widget)
        self.container_hat_layout.addWidget(self.container_hat_grid_widget)

        row = 0
        self._hat_jump_buttons = {}
        for position in positions:  # 9 positions - 8 cardinal and center push
            cb = QDataComboBox()
            cb.data = position

            name = vjoy.vjoy.Hat.direction_to_name[position]
            icon = vjoy.vjoy.Hat.direction_to_icon[position]
            lbl = QIconLabel(icon_path=icon, text=f"{name}:", use_wrap=False, icon_color=QtGui.QColor(Color().activeColor()), icon_size=32, use_qta=True)

            lbl.setIcon(icon)
            self.container_hat_grid_layout.addWidget(lbl, row, 0)
            self.container_hat_grid_layout.addWidget(cb, row, 1)
            self.cb_hat_list.append(cb)
            cb.currentIndexChanged.connect(self._hat_mapping_changed)

            mode_container_widget = QtWidgets.QWidget()
            mode_container_widget.setContentsMargins(0, 0, 0, 0)
            mode_container_layout = QtWidgets.QHBoxLayout(mode_container_widget)

            rb_hold = QDataRadioButton("Hold")
            rb_hold.setToolTip("Output will match the current state of the input.")
            rb_hold.data = position
            rb_pulse = QDataRadioButton("Pulse")
            rb_pulse.setToolTip("Output will pulse on (pressed), wait a delay, and turn off (released) when triggered.")
            rb_pulse.data = position
            rb_press = QDataRadioButton("Press")
            rb_press.setToolTip("Output will be turned on (pressed) when triggered.")
            rb_press.data = position
            rb_release = QDataRadioButton("Release")
            rb_release.setToolTip("Output will be turned off (released) when triggered.")
            rb_release.data = position
            rb_noop = QDataRadioButton("NoOp")
            rb_noop.setToolTip("No output.")
            rb_noop.data = position

            rb_hold.clicked.connect(self._hat_hold_changed)
            rb_pulse.clicked.connect(self._hat_pulse_changed)
            rb_press.clicked.connect(self._hat_press_changed)
            rb_release.clicked.connect(self._hat_release_changed)
            rb_noop.clicked.connect(self._hat_noop_changed)

            mode_container_layout.addWidget(rb_hold)
            mode_container_layout.addWidget(rb_pulse)
            mode_container_layout.addWidget(rb_press)
            mode_container_layout.addWidget(rb_release)
            mode_container_layout.addWidget(rb_noop)

            self.container_hat_grid_layout.addWidget(mode_container_widget, row, 2)
            jump_button = QDataPushButton(
                "Go to State",
                clicked=lambda _checked=False, selector=cb: self._jump_to_state(selector.currentData()),
                enabled=False,
            )
            self.container_hat_grid_layout.addWidget(jump_button, row, 3)
            self._hat_jump_buttons[position] = jump_button

            # must match enum sequence
            self.rb_hat_list[position] = [rb_hold, rb_pulse, rb_press, rb_release, rb_noop]

            row += 1

        self.container_hat_grid_layout.addWidget(QtWidgets.QLabel(), 0, 4)
        self.container_hat_grid_layout.setColumnStretch(4, 3)
        self._update_hat_mapping()

    @QtCore.Slot(bool)
    def _hat_sticky_changed(self, checked: bool):
        self.action_data.hat_sticky = checked

    @QtCore.Slot(bool)
    def _handle_pulse_repeat_mode_changed(self, checked: bool):
        self.action_data.pulse_repeat = checked
        self._update_ui()

    def _set_all_mode(self, mode: ButtonOutputMode):
        positions = self.action_data.hat_positions
        for position in positions:
            self.action_data.hat_mode_map[position] = mode
        self._update_hat_mapping()

    @QtCore.Slot()
    def _set_all_hold(self):
        """sets all mappings to hold mode"""
        self._set_all_mode(ButtonOutputMode.Hold)

    @QtCore.Slot()
    def _set_all_pulse(self):
        """sets all mappings to pulse mode"""
        self._set_all_mode(ButtonOutputMode.Pulse)

    @QtCore.Slot()
    def _set_all_press(self):
        """sets all mappings to pulse mode"""
        self._set_all_mode(ButtonOutputMode.Press)

    @QtCore.Slot()
    def _set_all_release(self):
        """sets all mappings to pulse mode"""
        self._set_all_mode(ButtonOutputMode.Release)

    @QtCore.Slot()
    def _set_all_noop(self):
        """sets all mappings to pulse mode"""
        self._set_all_mode(ButtonOutputMode.NoOp)

    @QtCore.Slot()
    def _set_all_latch(self):
        """sets all mappings to pulse mode"""
        self._set_all_mode(ButtonOutputMode.Latch)

    @QtCore.Slot()
    def _clear_map(self):
        """sets all mappings to pulse mode"""
        result = ConfirmBox(prompt="Clear all hat button mappings?")
        if result:
            positions = self.action_data.hat_positions
            for position in positions:
                self.action_data.hat_map[position] = 0
            self._update_hat_mapping()

    @QtCore.Slot()
    def _auto_map(self):
        """sets all mappings to pulse mode"""
        result = ConfirmBox(prompt="Remap all hat button mappings?")
        if result:
            positions = self.action_data.hat_positions
            vjoy_id = self.action_data.vjoy_id
            if vjoy_id in self.action_data:
                dev = self.action_data.vjoy_map[vjoy_id]
                button_count = dev.button_count
                for index, position in enumerate(positions):
                    if index == 0:
                        button_id = self.action_data.hat_map[position]
                        if button_id == 0:
                            # default if first button is not set
                            button_id = 1

                    self.action_data.hat_map[position] = button_id

                    button_id += 1
                    if button_id > button_count:
                        # wrap around
                        button_id = 1

            self._update_hat_mapping()

    @QtCore.Slot()
    def _hat_mapping_changed(self):
        """updates a hat button mapping selection"""
        cb = self.sender()
        position = cb.data
        state_name = cb.currentData()
        self.action_data.hat_map[position] = state_name
        self._hat_jump_buttons[position].setEnabled(bool(state_name))

    def _hat_mode_changed(self, widget, mode: ButtonOutputMode):
        if widget.isChecked():
            position = widget.data
            self.action_data.hat_mode_map[position] = mode

    @QtCore.Slot()
    def _hat_hold_changed(self):
        """updates a hat button mapping selection"""
        self._hat_mode_changed(self.sender(), ButtonOutputMode.Hold)

    @QtCore.Slot()
    def _hat_pulse_changed(self):
        """updates a hat button mapping selection"""
        self._hat_mode_changed(self.sender(), ButtonOutputMode.Pulse)

    @QtCore.Slot()
    def _hat_press_changed(self):
        """updates a hat button mapping selection"""
        self._hat_mode_changed(self.sender(), ButtonOutputMode.Press)

    @QtCore.Slot()
    def _hat_release_changed(self):
        """updates a hat button mapping selection"""
        self._hat_mode_changed(self.sender(), ButtonOutputMode.Release)

    @QtCore.Slot()
    def _hat_noop_changed(self):
        """updates a hat button mapping selection"""
        self._hat_mode_changed(self.sender(), ButtonOutputMode.NoOp)

    def _update_hat_mapping(self):
        """updates the hat button options for hat to button mapping"""

        sd = gremlin.ui.state_device.StateData()
        state_names = sd.getStateNames()
        positions = self.action_data.hat_positions
        for index, position in enumerate(positions):  # 9 positions - 8 cardinal and center push
            cb = self.cb_hat_list[index]
            with QtCore.QSignalBlocker(cb):
                cb.clear()
                cb.addItem("Not mapped", "")
                for state in state_names:
                    cb.addItem(state, state)

            mode = self.action_data.hat_mode_map[position]

            rb = self.rb_hat_list[position][int(mode)]
            with QtCore.QSignalBlocker(rb):
                rb.setChecked(True)

        self._load_hat_mapping()

    def _load_hat_mapping(self):
        """loads the hat data into the UI"""
        positions = self.action_data.hat_positions
        for index, position in enumerate(positions):  # 9 positions - 8 cardinal and center push
            state_name = self.action_data.hat_map[position]  # 0 means disabled
            cb = self.cb_hat_list[index]
            state_index = cb.findData(state_name)
            if state_index != -1:
                with QtCore.QSignalBlocker(cb):
                    cb.setCurrentIndex(state_index)
            self._hat_jump_buttons[position].setEnabled(bool(cb.currentData()))


class MapToStateFunctor(gremlin.base_profile.AbstractFunctor):
    """Implements the functionality required to move a State cursor.

    This moves the State cursor by issuing relative motion commands. This is
    only implemented for axis and hat inputs as they can control a cursor
    properly with a single input, at least partially.
    """

    # shared wiggle thread

    _State_controller = None

    def __init__(self, action: MapToState, parent=None):
        """Creates a new functor with the provided data.

        :param action contains parameters to use with the functor
        """
        super().__init__(action, parent)

        self._started = False
        self.action_data: MapToState = action
        self._listener_key = None
        self.state_targets = []

        self.verbose = gremlin.config.Configuration().verbose_mode_state

        # create the state if it doesn't exist
        self.sd = gremlin.ui.state_device.StateData()
        key = self.action_data.key
        self._pulse_lock = threading.Lock()

        self.hat_state_map = {}  # holds the list of states to hat
        input_type = self.action_data.get_input_type()
        if input_type == InputType.JoystickHat:
            # load all the states we need to track
            positions = self.action_data.hat_positions
            for position in positions:  # 9 positions - 8 cardinal and center push
                state_name = self.action_data.hat_map[position]
                state: gremlin.ui.state_device.StateInputItem = self.sd.getState(state_name)
                self.hat_state_map[position] = state if state and not state.isExpression else None  # don't set expression states

        if key and not self.sd.exists(key):
            description = self.action_data.description
            self.sd.register(key, False, description if description else "auto-created state")

        # self.last_event = None
        self.pulse_worker_map = {}

    def hook(self):
        if self.node is not None:
            node = gremlin.execution_graph.ExecutionContext().node_map.get(self.action_data.id)
            if node is not self.node:
                return
        super().hook()

    def unhook(self):
        self._unregister_state_listener()
        super().unhook()

    def _unregister_state_listener(self):
        key = self._listener_key
        if key is not None:
            self._listener_key = None
            self.sd.unregisterStateChangeCallback(key, self._handle_state_changed)

    def _target_states(self) -> list[gremlin.ui.state_device.StateInputItem]:
        """states the action applies to"""
        return self.action_data.target_states()

    def _handle_state_changed(self, state: gremlin.ui.state_device.StateInputItem):
        """callback for when the state changes"""
        if self.verbose:
            syslog.info(f"STATE FUNCTOR: state changed: [{state.key}] = {state.value}")

    def profile_start(self):
        import gremlin.event_handler
        import gremlin.shared_state

        self.verbose = gremlin.config.Configuration().verbose_mode_state
        # self.verbose = True
        key = self.action_data.key
        if key != self._listener_key:
            self._unregister_state_listener()
            if key:
                self.sd.registerStateChangeCallback(key, self._handle_state_changed)
                self._listener_key = key

        device_guid = self.action_data.hardware_device_guid
        input_id = self.action_data.hardware_input_id
        input_type = self.action_data.get_input_type()
        self.pressed_hat_buttons = {}
        is_pressed = False
        self.debug_count = 0
        match input_type:
            case InputType.JoystickHat:
                value = gremlin.joystick_handling.get_hat(device_guid, input_id)
                if value in vjoy.vjoy.Hat.to_continuous_position:
                    self.hat_position = vjoy.vjoy.Hat.to_continuous_position[value]
                else:
                    self.hat_position = (0, 0)
                is_pressed = self.hat_position != (0, 0)

            case InputType.JoystickButton:
                is_pressed = gremlin.joystick_handling.get_button(device_guid, input_id)

            case InputType.JoystickAxis:
                pass

        self.pulse_worker_map = {}  # map of (state_name) to pulse worker object
        if self.verbose:
            input_item: gremlin.input_item.InputItem = self.action_data.input_item
            syslog.info(f"STATE FUNCTOR PROFILE START SYNC: (map to state) [{key}] : mapped to input: {input_item.display_name}")
            syslog.info(f"\tsync mode: [{self.action_data.sync_mode.name}]")

        # input inversion
        if self.action_data.mode == "invert":
            is_pressed = not is_pressed

        # determine the target states
        self.state_targets = self._target_states()

        match self.action_data.sync_mode:
            case SyncMode.Default:
                for state in self.state_targets:
                    if self.verbose:
                        syslog.info(f"\tset default : {state.default_value}")
                    state.value = state.default_value
            case SyncMode.Input:
                if self.verbose:
                    syslog.info(f"\t sync to input : {is_pressed}")

                if input_type == InputType.JoystickHat:
                    positions = self.action_data.hat_positions
                    for position in positions:  # 9 positions - 8 cardinal and center push
                        state = self.hat_state_map[position]
                        if state:  # mapped
                            state.value = position == self.hat_position

                else:
                    # regular mapping
                    for state in self.state_targets:
                        if not state.isExpression:
                            state.value = is_pressed
                for state in self.state_targets:
                    state.value = is_pressed

                if self.state_targets:
                    # construct the input event to sync
                    event = gremlin.event_handler.Event(
                        event_type=InputType.State,
                        identifier=self.state_targets[0].key,
                        value=is_pressed,
                        is_pressed=is_pressed,
                        device_guid=gremlin.shared_state.state_tab_guid,
                    )
                    self.process_event(event, is_pressed)

            case SyncMode.LastOrInput:
                for state in self.state_targets:
                    last = state.lastValue
                    if last is None:
                        if self.verbose:
                            syslog.info(f"\tset last: use input value : {is_pressed}")
                        state.value = is_pressed
                    else:
                        if self.verbose:
                            syslog.info(f"\tset last: use last value : {last}")
                        state.value = last
            case SyncMode.LastOrDefault:
                for state in self.state_targets:
                    last = state.lastValue
                    if last is None:
                        if self.verbose:
                            syslog.info(f"\tset last: use default value : {state.default_value}")
                        state.value = state.default_value
                    else:
                        if self.verbose:
                            syslog.info(f"\tset last: use last value : {last}")
                        state.value = last
            case SyncMode.Ignore:
                pass

    def profile_started(self):
        # occurs on profile start once profile start sequence is completed
        super().profile_started()
        self._started = True

    def profile_stop(self):
        # occurs on profile stop
        self._started = False
        self._unregister_state_listener()

        if self.action_data.reset_default_on_stop:
            if self.verbose:
                syslog.info("MAP TO STATE: reset state on profile stop enabled")
            # reset the state to the default position
            input_type = self.action_data.get_input_type()
            if input_type == InputType.JoystickHat:
                positions = self.action_data.hat_positions
                for position in positions:  # 9 positions - 8 cardinal and center push
                    state = self.hat_state_map[position]
                    if state:  # mapped
                        state.value = state.default_value
                        if self.verbose:
                            syslog.info(f"\t[{state.key}] -> {state.value}")
            else:
                # regular mapping
                for state in self.state_targets:
                    if not state.isExpression:
                        state.value = state.default_value
                        if self.verbose:
                            syslog.info(f"\t[{state.key}] -> {state.value}")

    def profile_mode_changed(self, mode: str):
        """called when the runtime mode changes"""

        # terminate any pulse
        keys = list(self.pulse_worker_map.keys())
        for key in keys:
            self.pulse_stop(key)

    def _pulse_on(self, data):
        """called when pulse is on"""
        state_name = data
        if self.action_data.pulse_toggles:
            state = self.sd.getValue(state_name)
            if self.verbose:
                syslog.info(f"Pulse toggle ON {state_name} (state: {gremlin.util.ansiBool(state)} -> {gremlin.util.ansiBool(not state)})")
            self.sd.setValue(state_name, not state, force=True)
            if self.verbose:
                syslog.info(f"State [{state_name}] changed successfully to {gremlin.util.ansiBool(self.sd.getValue(state_name))}")
        else:
            if self.verbose:
                syslog.info(f"Pulse ON [{state_name}]")
            self.sd.setValue(state_name, True)

    def _pulse_off(self, data):
        """called when pulse is off"""
        state_name = data

        if self.action_data.pulse_toggles:
            state = self.sd.getValue(state_name)
            if self.verbose:
                syslog.info(f"Pulse toggle OFF [{state_name}] (state: {gremlin.util.ansiBool(state)} -> {gremlin.util.ansiBool(not state)})")
            self.sd.setValue(state_name, not state, force=True)
            if self.verbose:
                syslog.info(f"State [{state_name}] changed successfully to {gremlin.util.ansiBool(self.sd.getValue(state_name))}")

        else:
            if self.verbose:
                syslog.info(f"Pulse OFF [{state_name}]")
            self.sd.setValue(state_name, False)

    def pulse_start(self, key: str, duration: float, interval: float):
        """pulse setup"""
        if self.verbose:
            syslog.info(f"Pulse START state [{key}] duration: {duration:0.3f} interval: {interval:0.3f}")
        worker: gremlin.repeater.PulseWorker
        if key in self.pulse_worker_map:
            worker = self.pulse_worker_map[key]
            if worker.is_running:
                # worker already running - ignore pulse request
                if self.verbose:
                    syslog.info("\talready pulsing - ignored")
                return
        else:
            args = key
            worker = gremlin.repeater.PulseWorker(duration, interval, self._pulse_on, self._pulse_off, data=args)
            self.pulse_worker_map[key] = worker

        if self.verbose:
            syslog.info("\tactivate")
        worker.start()

    def pulse_stop(self, key: str):
        """request a pulse abort"""
        if self.verbose:
            syslog.info(f"Pulse STOP {key}")
        if key in self.pulse_worker_map:
            worker: gremlin.repeater.PulseWorker = self.pulse_worker_map[key]
            worker.stop()
            del self.pulse_worker_map[key]

    def _apply_button_mode(self, key: str, mode: str, is_pressed: bool, verbose: bool):
        """applies the button mode to a single state"""
        match mode:
            case "actual":
                if verbose:
                    syslog.info(f"STATE FUNCTOR: set [{key}] ACTUAL {is_pressed}")
                self.sd.setValue(key, is_pressed)

            case "press":
                if verbose:
                    syslog.info(f"STATE FUNCTOR: set [{key}] ON")
                self.sd.setValue(key, True)

            case "release":
                if verbose:
                    syslog.info(f"STATE FUNCTOR: set [{key}] OFF")
                self.sd.setValue(key, False)

            case "toggle":
                # current state
                state = not self.sd.value(key)
                if verbose:
                    syslog.info(f"STATE FUNCTOR: set [{key}] TOGGLE -> {'ON' if state else 'OFF'}")
                self.sd.setValue(key, state)

            case "pulse":
                if is_pressed:
                    if verbose:
                        syslog.info(f"STATE: trigger start range pulse state {key}")
                    repeat_interval = self.action_data.pulse_repeat_delay / 1000 if self.action_data.pulse_repeat else -1
                    self.pulse_start(key, self.action_data.pulse_delay / 1000, repeat_interval)

            case "invert":
                state = not is_pressed
                if verbose:
                    syslog.info(f"STATE FUNCTOR: set [{key}] INVERT ->  {'ON' if state else 'OFF'}")
                self.sd.setValue(key, state)

            case "latch":
                # latch mode is like autorelease but ignores ON retriggers
                if verbose:
                    syslog.info(f"STATE FUNCTOR: set [{key}] LATCH")
                self.sd.latch(key, self.action_data.latch_delay / 1000)

    def process_event(self, event, value, extra_data=None):
        """processes an input event - must return True on success, False to abort the input sequence"""

        verbose = gremlin.config.Configuration().verbose_mode_state
        # verbose = True

        key = self.action_data.key
        mode = self.action_data.mode
        is_pressed = event.is_pressed
        input_type = event.getInputType()

        keys = [s.key for s in self._target_states()]
        if keys:
            key = keys[0]
        elif input_type != InputType.JoystickHat:
            return True  # no states to act on

        # trigger on press or release
        sub_trigger = (is_pressed and self.action_data.exec_on_press) or (not is_pressed and self.action_data.exec_on_release)

        trigger = sub_trigger or mode in ("actual", "pulse") or (not is_pressed and mode == "invert")

        if verbose:
            syslog.info(
                f"STATE FUNCTOR: got event: [{key}] pressed: [{is_pressed}] trigger: [{trigger}] input type: [{input_type.name}] mode: [{mode}] exec on press: [{self.action_data.exec_on_press}]  exec on release: [{self.action_data.exec_on_release}]"
            )

        if trigger and mode != "none":
            # trigger mode (act as press)

            # randomizer
            if self.action_data.randomize_mode and mode != "pulse" and input_type in (InputType.JoystickButton, InputType.JoystickHat):
                value = random.randrange(0, 100)
                threshhold = int(self.action_data.randomize_weight * 100)
                execute = value <= threshhold
                if verbose:
                    syslog.info(f"MAP TO STATE: random mode: [{value}] threshhold: [{threshhold}] execute: [{execute}]")
                if not execute:
                    # skip the action
                    return True

            match input_type:
                case InputType.JoystickButton:  # | InputType.Keyboard | InputType.KeyboardLatched:
                    # button
                    for target_key in keys:
                        self._apply_button_mode(target_key, mode, is_pressed, verbose)

                case InputType.JoystickHat:
                    # hat button handling

                    if verbose and "comments" in event.extra_data:
                        syslog.info(f"STATE FUNCTOR: event comment: {event.extra_data['comments']}")

                    if event.extra_data and "old_position" in event.extra_data:
                        # hat press event has extra data to release
                        old_position = event.extra_data["old_position"]
                    else:
                        old_position = None

                    # release the old position
                    if old_position and old_position in self.pressed_hat_buttons:
                        for name in self.pressed_hat_buttons.pop(old_position):
                            self.sd.setValue(name, False, force=True)

                    position = event.raw_value
                    is_pressed = event.is_pressed
                    mode = self.action_data.hat_mode_map[position]

                    # the position's mapped state plus every target state when targeting beyond a single state
                    mapped_name = self.action_data.hat_map[position]
                    state_names = [mapped_name] if mapped_name else []
                    if self.action_data.target_mode != "state":
                        state_names += [k for k in keys if k not in state_names]
                    self.hat_position = position

                    if verbose:
                        syslog.info(f"STATE FUNCTOR: received button hat event hat {position} pressed: {is_pressed}")

                    if state_names:
                        match mode:
                            case ButtonOutputMode.Pulse:
                                for name in state_names:
                                    if is_pressed:
                                        if verbose:
                                            syslog.info(f"STATE FUNCTOR: trigger start pulse state {name} hat {position}")
                                        repeat_interval = self.action_data.pulse_repeat_delay / 1000 if self.action_data.pulse_repeat else -1
                                        self.pulse_start(name, self.action_data.pulse_delay / 1000, repeat_interval)

                                    else:
                                        if verbose:
                                            syslog.info(f"STATE FUNCTOR: trigger stop pulse state {name} hat {position}")
                                        self.pulse_stop(name)

                            case ButtonOutputMode.Hold:
                                pass

                            case ButtonOutputMode.Press:
                                if verbose:
                                    syslog.info(f"STATE FUNCTOR: states {state_names} press/on")
                                is_pressed = True
                                if position in self.pressed_hat_buttons:
                                    del self.pressed_hat_buttons[position]
                            case ButtonOutputMode.Release:
                                if verbose:
                                    syslog.info(f"STATE FUNCTOR: states {state_names} release/off")
                                is_pressed = False  # force a release on trigger
                                if position in self.pressed_hat_buttons:
                                    del self.pressed_hat_buttons[position]

                            case ButtonOutputMode.Latch:
                                # latch mode is like autorelease but ignores ON retriggers
                                for name in state_names:
                                    if verbose:
                                        syslog.info(f"STATE FUNCTOR: set [{name}] LATCH")
                                    self.sd.latch(name, self.action_data.latch_delay / 1000)
                                return True

                            case ButtonOutputMode.NoOp:
                                # do nothing
                                return True

                        # set the new button
                        if verbose:
                            syslog.info(f"STATE FUNCTOR: states {state_names} set new state: {is_pressed}")
                        self.pressed_hat_buttons[position] = state_names
                        for name in state_names:
                            self.sd.setValue(name, is_pressed, force=True)

                    else:
                        # non trigger mode (release)
                        match mode:
                            case ButtonOutputMode.NoOp:
                                # do nothing
                                return True
                            case ButtonOutputMode.Press:
                                return True
                            case ButtonOutputMode.Release:
                                return True

        # handle other state action based on the action mode
        if sub_trigger:
            # get state list
            if self.action_data.other_state_category_only:
                # match on the category of any target state
                categories = {self.sd.getCategory(k) for k in keys}
                states = [k for k in self.sd.getStates() if k not in keys and self.sd.getCategory(k) in categories]
            else:
                states = [k for k in self.sd.getStates() if k not in keys]
            match self.action_data.action_mode:
                case MapToStateActionMode.NONE:
                    pass
                case MapToStateActionMode.TOGGLE:
                    for state_key in states:
                        self.sd.toggle(state_key)

                case MapToStateActionMode.SET_ON:
                    for state_key in states:
                        self.sd.setValue(state_key, True, force=True)

                case MapToStateActionMode.SET_OFF:
                    for state_key in states:
                        self.sd.setValue(state_key, False, force=True)

                case MapToStateActionMode.SET_XOR:
                    for target_key in keys:
                        value = self.sd.getValue(target_key)
                        for state_key in states:
                            self.sd.setValue(state_key, self.sd.getValue(state_key) != value, force=True)

                case MapToStateActionMode.SET_AND:
                    for target_key in keys:
                        value = self.sd.getValue(target_key)
                        for state_key in states:
                            self.sd.setValue(state_key, self.sd.getValue(state_key) and value, force=True)

                case MapToStateActionMode.SET_OR:
                    for target_key in keys:
                        value = self.sd.getValue(target_key)
                        for state_key in states:
                            self.sd.setValue(state_key, self.sd.getValue(state_key) or value, force=True)

        return True


class MapToState(gremlin.input_item.AbstractAction):
    """Action data for the map to State action.

    Map to State allows controlling of the State cursor using either a joystick
    or a hat.
    """

    name = "Map to State"
    tag = "map_to_state"
    hint = "Sets, clear or toggles a state."

    # trigger condition (trigger_on_press, trigger_on_release)
    default_button_activation = (True, True)

    functor = MapToStateFunctor
    widget = MapToStateWidget

    input_types: ClassVar[list[InputType]]  = [InputType.JoystickButton, InputType.JoystickHat, InputType.Keyboard, InputType.KeyboardLatched]

    def __init__(self, parent, extra_data: dict | None = None):
        """Creates a new instance.

        :param parent the container this action is part of
        """
        super().__init__(parent, extra_data=extra_data)
        self.parent = parent

        self.state: gremlin.ui.state_device.StateInputItem = None  # mapped state for non-hat mappings
        self.description = None  # state description (used to recreate the state if needed)
        self.mode = "toggle"  # valid modes are "none", "pressed", "released", "toggle", "pulse", "invert"
        self.pulse_delay = 250  # delay for pulse mode in milliseconds
        self.pulse_repeat = False  # true if the pulse repeats while down
        self.pulse_repeat_delay = 250  # repeat delay for pulse mode in milliseconds
        self.pulse_toggles = True  # true if the pulse toggles the state instead of just activating it
        self.exec_on_press = True  # true if trigger should execute on input press event
        self.exec_on_release = False  # true if trigger should execute on input release event
        self.action_mode: MapToStateActionMode = MapToStateActionMode.NONE  # additional action mode when triggered
        self.other_state_category_only = False  # true if the other state action should only apply to the same category as the other state
        self.sync_mode = SyncMode.Ignore  # ignore by default
        self.reset_default_on_stop = True  # if set, when a profile stops, the state is reset to the default state value
        self.hat_map = {}  # map of button id keyed by hat position tuple
        self.hat_positions = list(vjoy.vjoy.Hat.to_continuous_direction.keys())
        self.hat_mode_map = {}  # bool table keyed by hat position
        self.randomize_mode = False  # true if the action mode is randomized for toggle, press, release or invert.
        self.randomize_weight = (
            0.5  # chance of randomizing if in randomize mode.  The value 0 to 1 indicates the chance of randomization with 1 = 100%, 0 = no chance.
        )
        self.latch_delay = 1000  # default latch delay in milliseconds
        self.target_mode = "state"  # "state" applies to the selected state, "attributes" applies to every state having any of the attributes
        self.attributes: list[str] = []  # attribute names used when the target mode is "attributes"
        self.categories: list[str] = []  # category names used when the target mode is "categories"
        self.states: list[str] = []  # state keys used when the target mode is "states"

        for position in self.hat_positions:
            self.hat_map[position] = ""  # not mapped by default
            if position == (0, 0):
                self.hat_mode_map[position] = ButtonOutputMode.NoOp  # center do nothing
            else:
                self.hat_mode_map[position] = ButtonOutputMode.Hold  # hold by default

    @property
    def key(self) -> str:
        if self.state:
            return self.state.key
        return None

    def target_states(self) -> list[gremlin.ui.state_device.StateInputItem]:
        """states the action applies to based on the target mode"""
        sd = gremlin.ui.state_device.StateData()
        items = list(sd.getInputItems().values())
        match self.target_mode:
            case "attributes":
                return [s for s in items if any(s.hasAttribute(a) for a in self.attributes)]
            case "category":
                names = {c.casefold().strip() for c in self.categories}
                return [s for s in items if s.category and s.category.name in names]
            case "states":
                return [s for s in (sd.getState(k) for k in self.states) if s]
        return [self.state] if self.state else []

    def display_name(self):
        """returns a display string for the current configuration"""
        stub = ""
        if self.pulse_repeat:
            stub = f" (pulse) delay (ms): [{self.pulse_delay}] repeat (ms): [{self.pulse_repeat_delay}]"
        if self.target_mode == "attributes":
            target = f"attributes: {', '.join(self.attributes)}"
        elif self.target_mode == "states":
            target = f"states: {', '.join(self.states)}"
        else:
            target = self.key
        return f"State: ({self.mode}]) [{target}] EOR: [{self.exec_on_release}]{stub}"

    def icon(self):
        """Returns the icon to use for this action.

        :return icon representing this action
        """
        return "mdi.state-machine"

    def requires_virtual_button(self):
        """Returns whether or not an activation condition is needed.

        :return True if an activation condition is required for this particular
            action instance, False otherwise
        """
        # Need virtual buttons for button inputs on axes and hats
        return False

    def _parse_xml(self, node, data=None, extra_data=None):
        """Reads the contents of an XML node to populate this instance.

        :param node the node whose content should be used to populate this
            instance
        """
        sd = gremlin.ui.state_device.StateData()
        key = None
        state = None

        if "key" in node.attrib:
            key = node.get("key")
        if "state-id" in node.attrib:
            state = sd.getStateById(node.get("state-id"))

        if not state and key:
            # grab state ID for legacy profiles
            state = sd.getState(key)

        if state:
            self.state = state
        elif key:
            # state not found - see if we can find the missing datas
            # syslog.warning(f"STATE: (map to state): [{key}] does not exist - creating state")
            state = sd._register(key)
            self.state = state

        target_mode = "state"
        if "target" in node.attrib:
            target_mode = node.get("target")
            if target_mode not in ["state", "states", "attributes", "category"]:
                target_mode = "state"
        self.target_mode = target_mode
        self.attributes = [html.unescape(a.get("name")) for a in node.findall("attribute") if a.get("name")]
        self.categories = [html.unescape(c.get("name")) for c in node.findall("category") if c.get("name")]
        self.states = [html.unescape(s.get("name")) for s in node.findall("target-state") if s.get("name")]

        if "description" in node.attrib:
            self.description = html.unescape(node.get("description"))
        if "mode" in node.attrib:
            self.mode = node.get("mode")
        if "delay" in node.attrib:
            self.pulse_delay = safe_read(node, "delay", int, 250)
        if "exec_on_press" in node.attrib:
            self.exec_on_press = safe_read(node, "exec_on_press", bool, True)
        if "exec_on_release" in node.attrib:
            self.exec_on_release = safe_read(node, "exec_on_release", bool, False)
        if "repeat" in node.attrib:
            self.pulse_repeat = safe_read(node, "repeat", bool, False)
        if "repeat-delay" in node.attrib:
            self.pulse_repeat_delay = safe_read(node, "repeat-delay", int, 250)
        if "sync-mode" in node.attrib:
            self.sync_mode = SyncMode(safe_read(node, "sync-mode", int, 0))
        if "pulse-toggles" in node.attrib:
            self.pulse_toggles = safe_read(node, "pulse-toggles", bool, True)
        if "action-mode" in node.attrib:
            self.action_mode = MapToStateActionMode(safe_read(node, "action-mode", int, 0))
        if "other-state-category-only" in node.attrib:
            self.other_state_category_only = safe_read(node, "other-state-category-only", bool, False)

        self.latch_delay = safe_read(node, "latch-delay", int, 1000)

        self.reset_default_on_stop = safe_read(node, "default-reset", bool, True)
        self.randomize_mode = safe_read(node, "randomize-mode", bool, False)
        self.randomize_weight = safe_read(node, "randomize-weight", float, 0.5)

        input_type = self.get_input_type()
        if input_type == InputType.JoystickHat:
            hat_nodes = gremlin.util.get_xml_child(node, "hat_to_button", multiple=True)
            for node_hat in hat_nodes:
                name = safe_read(node_hat, "name", str, "")
                position = vjoy.vjoy.Hat.name_to_direction[name]
                state_name = safe_read(node_hat, "input", str, "")
                self.hat_map[position] = state_name
                mode = safe_read(node_hat, "mode", str, "")
                match mode.casefold():
                    case "noop":
                        mode = ButtonOutputMode.NoOp
                    case "hold":
                        mode = ButtonOutputMode.Hold
                    case "pulse":
                        mode = ButtonOutputMode.Pulse
                    case "press":
                        mode = ButtonOutputMode.Press
                    case "release":
                        mode = ButtonOutputMode.Release
                    case _:
                        # legacy mode
                        is_pulse = safe_read(node_hat, "pulse", bool, False)
                        mode = ButtonOutputMode.Pulse if is_pulse else ButtonOutputMode.Hold

                self.hat_mode_map[position] = mode

    def _generate_xml(self):
        """Returns an XML node containing this instance's information.

        :return XML node containing the information of this  instance
        """
        node = ElementTree.Element(MapToState.tag)
        if self.key or self.target_mode != "state":
            if self.key:
                node.set("key", html.escape(self.key))
                if self.state:
                    node.set("state-id", gremlin.util.normalize_guid(self.state.id))
            node.set("target", self.target_mode)
            for attribute in self.attributes:
                ElementTree.SubElement(node, "attribute", name=html.escape(attribute))
            for category in self.categories:
                ElementTree.SubElement(node, "category", name=html.escape(category))
            for state_key in self.states:
                ElementTree.SubElement(node, "target-state", name=html.escape(state_key))
            if self.description:
                node.set("description", html.escape(self.description))
            node.set("mode", self.mode)
            node.set("delay", safe_format(self.pulse_delay, int))
            node.set("exec_on_press", safe_format(self.exec_on_press, bool))
            node.set("exec_on_release", safe_format(self.exec_on_release, bool))
            node.set("latch-delay", safe_format(self.latch_delay, int))
            node.set("sync-mode", safe_format(self.sync_mode, int))
            node.set("pulse-toggles", safe_format(self.pulse_toggles, bool))
            if self.pulse_repeat:
                node.set("repeat", safe_format(self.pulse_repeat, bool))
                node.set("repeat-delay", safe_format(self.pulse_repeat_delay, int))

            node.set("default-reset", safe_format(self.reset_default_on_stop, bool))

            node.set("randomize-mode", safe_format(self.randomize_mode, bool))
            node.set("randomize-weight", safe_format(self.randomize_weight, float))
            node.set("action-mode", safe_format(self.action_mode.value, int))
            node.set("other-state-category-only", safe_format(self.other_state_category_only, bool))

            input_type = self.get_input_type()
            if input_type == InputType.JoystickHat:
                for position, state_name in self.hat_map.items():
                    node_hat = ElementTree.Element("hat_to_button")
                    name = vjoy.vjoy.Hat.direction_to_name[position]
                    node_hat.set("name", name)
                    if state_name:
                        node_hat.set("input", safe_format(state_name, str))
                    else:
                        node_hat.set("input", "")
                    mode = self.hat_mode_map[position]
                    node_hat.set("mode", mode.name)
                    # node_hat.set("pulse", safe_format(is_pulse, bool)) # legacy
                    node.append(node_hat)

        return node

    def _is_valid(self):
        """Returns whether or not this action is valid.

        :return True if the action is configured correctly, False otherwise
        """
        return True  # bool(self.key) # key has to be set for this to be valid

    def to_html(self) -> str:
        """returns reporting graphviz data for this action"""

        if self.target_mode == "attributes":
            return html.escape(", ".join(self.attributes)) if self.attributes else "N/A"
        if self.target_mode == "states":
            return html.escape(", ".join(self.states)) if self.states else "N/A"
        state = self.state
        if state:
            return state.to_html()
        return "N/A"


version = 1
name = "map_to_state"
create = MapToState
