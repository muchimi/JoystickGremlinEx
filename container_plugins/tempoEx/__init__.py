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

from __future__ import annotations  # deprecated with python 3.14+

import copy
import logging
import time
from typing import ClassVar

from lxml import etree as ElementTree
from PySide6 import QtCore, QtWidgets
from shiboken6 import Shiboken

import gremlin as gremlin
import gremlin.base_profile
import gremlin.config
import gremlin.event_handler
import gremlin.execution_graph
import gremlin.input_item
import gremlin.plugin_manager
import gremlin.ui.ui_common
import gremlin.util
from gremlin.input_item import AbstractContainer, AbstractContainerWidget, ActionSelector
from gremlin.input_types import InputType
from gremlin.runtime_timers import RuntimeTimers
from gremlin.types import ContainerViewTypes, Interactions
from gremlin.ui.ui_common import (
    DynamicDoubleSpinBox,
    Icons,
    QDelayWidget,
    QHeaderLabel,
    QWarningWidget,
    getHContainer,
    getVContainer,
)
from gremlin.util import safe_format, safe_read, write_guid

syslog = logging.getLogger("system")


class TempoExContainerWidget(AbstractContainerWidget):
    """Container with two actions, triggered based on activation duration."""

    def __init__(self, input_item: gremlin.input_item.AbstractInputItem, container: TempoExContainer, parent=None):
        """Creates a new instance.

        :param container: the container represented by this widget
        :param parent: the parent of this widget
        """
        super().__init__(input_item, container)

    def _create(self, container):
        assert isinstance(container, TempoExContainer), "invalid container"
        assert len(container.action_sets) > 0, "container missing action sets"
        self.container: TempoExContainer = container
        self.input_item = self.container.input_item
        self._actionset_widget_map = {}

    def _create_action_ui(self):
        """Creates the UI components."""
        if not Shiboken.isValid(self):
            return
        self._redraw_lock = False
        self.container.create_or_delete_virtual_button()
        self.short_widget, self.short_layout = getVContainer()
        self.short_widget.setContentsMargins(8, 0, 0, 0)

        self.long_widget, self.long_layout = getVContainer()
        self.long_widget.setContentsMargins(8, 0, 0, 0)

        self.double_widget, self.double_layout = getVContainer()
        self.double_widget.setContentsMargins(8, 0, 0, 0)

        self.options_widget, self.options_layout = getVContainer()

        self.longpress_delay_widget = QDelayWidget(label="Long Press Delay (ms):")
        self.longpress_delay_widget.setToolTip(
            "Delay to detect long press, should be greater than double tap delay.\nIf the input is released before this value, a short press is executed.\nIf the input is released on or after this value, a long press is executed."
        )
        self.longpress_delay_widget.setValue(self.container.delay * 1000)
        self.longpress_delay_widget.valueChanged.connect(self._delay_changed_cb)

        self.dtap_delay_widget = QDelayWidget(label="Double-Tap Delay (ms):")
        self.dtap_delay_widget.setToolTip("Delay to detect double tap.  If the input is pressed twice within this timeframe, a double-tap will be executed.")
        self.dtap_delay_widget.setValue(self.container.doubletap_delay * 1000)
        self.dtap_delay_widget.valueChanged.connect(self._dtap_delay_changed_cb)

        self.autorelease_delay_widget = QDelayWidget(
            label="Autorelease Delay (ms):", tooltip="Time between a press and release trigger.  Set to 0 to disable autoreleases."
        )
        self.autorelease_delay_widget.setValue(self.container.autorelease_delay * 1000)
        self.autorelease_delay_widget.valueChanged.connect(self._autorelease_delay_changed_cb)

        self.warning_widget = QWarningWidget(text="", autohide=True)

        widgets = [
            self.longpress_delay_widget,
            self.dtap_delay_widget,
            self.autorelease_delay_widget,
            self.warning_widget,
            # self.info_widget,
        ]

        widget = getVContainer(widgets, widget_only=True)
        self.options_layout.addWidget(widget)

        # Activation moment
        self.activate_press = QtWidgets.QRadioButton("on press")
        self.activate_release = QtWidgets.QRadioButton("on release")

        widgets = ["<b>Activate On:</b", self.activate_press, self.activate_release]

        widget = getHContainer(widgets, widget_only=True)

        self.options_layout.addWidget(widget)

        if self.container.activate_on == "press":
            self.activate_press.setChecked(True)
        else:
            self.activate_release.setChecked(True)

        self.activate_press.toggled.connect(self._activation_changed_cb)
        self.activate_release.toggled.connect(self._activation_changed_cb)

        # chain options
        self.chain_short_widget = QtWidgets.QCheckBox("short actions")
        self.chain_short_widget.setChecked(self.container.chain_short)
        self.chain_short_widget.clicked.connect(self._chain_short_changed_cb)

        self.chain_long_widget = QtWidgets.QCheckBox("long actions")
        self.chain_long_widget.setChecked(self.container.chain_long)
        self.chain_long_widget.clicked.connect(self._chain_long_changed_cb)

        self.chain_double_widget = QtWidgets.QCheckBox("double tap actions")
        self.chain_double_widget.setChecked(self.container.chain_double)
        self.chain_double_widget.clicked.connect(self._chain_double_changed_cb)

        widgets = [
            self.chain_short_widget,
            self.chain_long_widget,
            self.chain_double_widget,
        ]

        # chain timeout

        self.timeout_input = DynamicDoubleSpinBox()
        self.timeout_input.setRange(0.0, 3600.0)
        self.timeout_input.setSingleStep(0.5)
        self.timeout_input.setValue(0)
        self.timeout_input.setValue(self.container.timeout)
        self.timeout_input.valueChanged.connect(self._timeout_changed_cb)

        widgets.extend([
            "<b>Chain Timeout:</b>",
            self.timeout_input,
        ])

        widget = getHContainer(widgets, widget_only=True)
        self.options_layout.addWidget(widget)

        icon = Icons.chevronIcon()
        widgets = [
            self.options_widget,
            QHeaderLabel("<b>Short Press Action Sets</b>", icon=icon),
            self.short_widget,
            QHeaderLabel("<b>Long Press Action Sets</b>", icon=icon),
            self.long_widget,
            QHeaderLabel("<b>Double Tap Press Action Sets</b>", icon=icon),
            self.double_widget,
        ]

        self.content_widget, self.content_layout = getVContainer(widgets)

        self.short_action_selector = ActionSelector(
            self.container.get_input_type(),
            self.container.input_item,
        )
        self.short_action_selector.action_label.setText("Short Press Action(s)")

        self.long_action_selector = ActionSelector(
            self.container.get_input_type(),
            self.container.input_item,
        )
        self.long_action_selector.action_label.setText("Long Press Action(s)")

        self.double_action_selector = ActionSelector(
            self.container.get_input_type(),
            self.container.input_item,
        )
        self.double_action_selector.action_label.setText("Double Tap Action(s)")

        self.short_layout.addWidget(self.short_action_selector)
        self.long_layout.addWidget(self.long_action_selector)
        self.double_layout.addWidget(self.double_action_selector)

        self.short_action_selector.action_added.connect(self._add_short_action)
        self.short_action_selector.action_paste.connect(self._paste_short_action)
        self.long_action_selector.action_added.connect(self._add_long_action)
        self.long_action_selector.action_paste.connect(self._paste_long_action)
        self.double_action_selector.action_added.connect(self._add_double_action)
        self.double_action_selector.action_paste.connect(self._paste_double_action)

        # remember what widget belongs to what list so we can find things by widget
        self.short_layout_widget_list = []
        self.long_layout_widget_list = []
        self.double_layout_widget_list = []

        # create short press container actions

        action_set = self.container.short_action_set
        syslog.info(f"short actions: {len(action_set) if action_set is not None else 0}")
        widget = self._create_action_set_widget(
            action_set=action_set if action_set is not None else [],
            label="Short Action(s)",
            view_type=ContainerViewTypes.Action,
        )
        self.short_layout.addWidget(widget)
        self.short_layout_widget_list.append(widget)
        widget.redraw()
        widget.model.data_changed.connect(self.container_modified.emit)

        # create long press container actions
        action_set = self.container.long_action_set
        syslog.info(f"long actions: {len(action_set) if action_set is not None else 0}")
        widget = self._create_action_set_widget(
            action_set=action_set if action_set is not None else [],
            label="Long Action(s)",
            view_type=ContainerViewTypes.Action,
        )
        self.long_layout.addWidget(widget)
        self.long_layout_widget_list.append(widget)
        widget.redraw()
        widget.model.data_changed.connect(self.container_modified.emit)

        # create double tap  container actions
        action_set = self.container.double_action_set
        syslog.info(f"double actions: {len(action_set) if action_set is not None else 0}")
        widget = self._create_action_set_widget(
            action_set=action_set if action_set is not None else [],
            label="Double Tap Action(s)",
            view_type=ContainerViewTypes.Action,
        )
        self.double_layout.addWidget(widget)
        self.double_layout_widget_list.append(widget)
        widget.redraw()
        widget.model.data_changed.connect(self.container_modified.emit)

        self.action_layout.addWidget(self.content_widget)

        self._update_warnings()

    def _create_condition_ui(self):
        """creates the condition UI for action sets - called whenever the conditions are refreshed or actions change in the container
        the layout has alredy been cleared by the time this is called so we recreate the widgets for each action and don't need to worry
        about the ones removed.

        """
        gremlin.util.clear_layout(self.activation_condition_layout)
        short_action_set = self.container.short_action_set
        long_action_set = self.container.long_action_set
        double_action_set = self.container.double_action_set
        self._actionset_widget_map["short"] = self._create_action_widget(
            short_action_set, "Short Press", self.activation_condition_layout, ContainerViewTypes.Conditions
        )
        self._actionset_widget_map["long"] = self._create_action_widget(
            long_action_set, "Long Press", self.activation_condition_layout, ContainerViewTypes.Conditions
        )
        self._actionset_widget_map["double"] = self._create_action_widget(
            double_action_set, "Double Tap", self.activation_condition_layout, ContainerViewTypes.Conditions
        )

    def _create_action_widget(self, action_set, label, layout, view_type):
        """Creates a new action widget.

        :param action_set the action set to create the widget for
        :param label the name of the action to create
        :param layout the layout to add the widget to
        :param view_type the type of view for the widget
        :returns the created widget
        """
        widget = self._create_action_set_widget(action_set, label, view_type)
        layout.addWidget(widget)
        widget.redraw()
        widget.model.data_changed.connect(self.container_modified.emit)
        return widget

    def _delete_action(self, input_item, container, action):
        """removes an action"""
        if self.container != container:
            # not ours
            return
        gremlin.util.InvokeUiMethod(self._update_condition_ui)

    def _create_widgets(self, action_sets, label, layout, widget_list):
        for i, action_set in enumerate(action_sets):
            widget = self._create_action_set_widget(action_set if action_set is not None else [], f"{label} {i + 1:d}", ContainerViewTypes.Action)
            layout.addWidget(widget)
            widget_list.append(widget)
            widget.redraw()
            widget.model.data_changed.connect(self.container_modified.emit)

    def _add_short_action(self, action_name):
        """Adds a new action to the short action list

        :param action_name the name of the action to add
        """

        plugin_manager = gremlin.plugin_manager.ActionPlugins()
        action = plugin_manager.get_class(action_name)(self.container)
        action.data = "short"
        self.container.short_action_set.append([action])
        self.container.create_or_delete_virtual_button()
        if Shiboken.isValid(self):
            self.container_modified.emit()

    def _paste_short_action(self, action, container):
        """called when a paste occurs"""
        syslog.info("Paste short action")
        plugin_manager = gremlin.plugin_manager.ActionPlugins()
        action_item = plugin_manager.duplicate_for_paste(action, self.container)
        if action_item is None:
            return
        action_item.data = "short"
        self.container.short_action_set.append([action_item])
        self.container.create_or_delete_virtual_button()
        if Shiboken.isValid(self):
            self.container_modified.emit()

    def _add_long_action(self, action_name):
        """Adds a new action to the long action list

        :param action_name the name of the action to add
        """
        plugin_manager = gremlin.plugin_manager.ActionPlugins()
        action_item = plugin_manager.get_class(action_name)(self.container)
        action_item.data = "long"
        self.container.long_action_set.append([action_item])
        self.container.create_or_delete_virtual_button()
        if Shiboken.isValid(self):
            self.container_modified.emit()

        # action_sets = [action_set for action_set in self.container.long_action_set if action_set]
        # self._create_widgets(action_sets, "Long Action(s)", self.long_layout, self.long_layout_widget_list)

    def _paste_long_action(self, action, container):
        """called when a paste occurs"""
        syslog.info("Paste long action")
        plugin_manager = gremlin.plugin_manager.ActionPlugins()
        action_item = plugin_manager.duplicate_for_paste(action, self.container)
        if action_item is None:
            return
        action_item.data = "long"
        self.container.long_action_set.append([action_item])
        self.container.create_or_delete_virtual_button()
        if Shiboken.isValid(self):
            self.container_modified.emit()

        # action_sets = [action_set for action_set in self.container.long_action_set if action_set]
        # self._create_widgets(action_sets, "Long Action(s)", self.long_layout, self.long_layout_widget_list)

    def _add_double_action(self, action_name):
        """Adds a new action to the double action list

        :param action_name the name of the action to add
        """
        plugin_manager = gremlin.plugin_manager.ActionPlugins()
        action_item = plugin_manager.get_class(action_name)(self.container)
        action_item.data = "double"
        self.container.double_action_set.append([action_item])
        self.container.create_or_delete_virtual_button()
        if Shiboken.isValid(self):
            self.container_modified.emit()

        # action_sets = [action_set for action_set in self.container.double_action_set if action_set]
        # self._create_widgets(action_sets, "Double Action(s)", self.double_layout, self.double_layout_widget_list)

    def _paste_double_action(self, action, container):
        """called when a paste occurs"""
        syslog.info("Paste double action")
        plugin_manager = gremlin.plugin_manager.ActionPlugins()
        action_item = plugin_manager.duplicate_for_paste(action, self.container)
        if action_item is None:
            return
        action_item.data = "double"
        self.container.double_action_set.append([action_item])
        self.container.create_or_delete_virtual_button()
        if Shiboken.isValid(self):
            self.container_modified.emit()
        for widget in self.double_layout_widget_list:
            widget.redraw()

    @QtCore.Slot(int)
    def _delay_changed_cb(self, value: int):
        """Updates the activation delay value.

        :param value the value after which the long press action activates
        """
        # value = value/1000
        # dtap_value = self.container.doubletap_delay
        # if value <= dtap_value:
        self.container.delay = value / 1000  # to seconds
        self._update_warnings()

    def _dtap_delay_changed_cb(self, value):
        """double tap value change
        :param value the value after which the long press action activates
        """
        self.container.doubletap_delay = value / 1000  # to seconds
        self._update_warnings()

    @QtCore.Slot(int)
    def _autorelease_delay_changed_cb(self, value: int):
        """Updates the activation delay value.

        :param value the value after which the long press action activates
        """
        self.container.autorelease_delay = value / 1000
        self._update_warnings()

    def _update_warnings(self):
        """updates warnings based on configuration"""
        warnings = []
        value = self.container.autorelease_delay
        if value == 0:
            warnings.append("Autorelease when set to zero (0) turns off any release trigger sent to containers or actions.")

        if self.container.delay < self.container.doubletap_delay:
            warnings.append("Long press delay should be greater than the double tap delay.")

        if len(self.container.double_action_set) > 0 and self.container.activate_on != "release":
            warnings.append("DoubleTap does not trigger when the container is in <u>activate on press mode</u>.")

        if warnings:
            msg = ""
            for warning in warnings:
                msg += warning + "\n"
            self.warning_widget.setText(msg)
        else:
            self.warning_widget.setText("")

    def _activation_changed_cb(self, value):
        """Updates the activation condition state.

        :param value whether or not the selection was toggled - ignored
        """
        if self.activate_press.isChecked():
            self.container.activate_on = "press"
        else:
            self.container.activate_on = "release"

        self._update_warnings()

    @QtCore.Slot(bool)
    def _chain_short_changed_cb(self, checked: bool):
        """occurs when short chain checkbox is changed"""
        self.container.chain_short = checked

    @QtCore.Slot(bool)
    def _chain_long_changed_cb(self, checked: bool):
        """occurs when short chain checkbox is changed"""
        self.container.chain_long = checked

    @QtCore.Slot(bool)
    def _chain_double_changed_cb(self, checked: bool):
        """occurs when double chain checkbox is changed"""
        self.container.chain_double = checked

    def _timeout_changed_cb(self, value):
        """Stores changes to the timeout element.

        :param value the new value of the timeout field
        """
        self.container.timeout = value

    def _find_widget(self, widget):
        """Returns the short or long action set and its index of the provided widget as a pair (action_set, index)  or (None, -1) if not found

        :param widget the widget for which to return the index
        :return the index of the provided widget, -1 if not present
        """

        if widget in self.short_layout_widget_list:
            data = self.short_layout_widget_list
            action_sets = self.container.short_action_set
        elif widget in self.long_layout_widget_list:
            data = self.long_layout_widget_list
            action_sets = self.container.long_action_set
        elif widget in self.double_layout_widget_list:
            data = self.double_layout_widget_list
            action_sets = self.container.double_action_set
        else:
            return (None, -1)

        for i, entry in enumerate(data):
            if entry == widget:
                return (action_sets, i)

        return (None, -1)

    def _handle_interaction(self, widget, action):
        """Handles interaction icons being pressed on the individual actions.

        :param widget the action widget on which an action was invoked
        :param action the type of action being invoked
        """

        # determine which widget this is
        action_sets, index = self._find_widget(widget)
        if index != -1:
            if action == Interactions.Edit:
                action_sets[index] = []
            elif action == Interactions.Up:
                if index > 0:
                    action_sets[index], action_sets[index - 1] = action_sets[index - 1], action_sets[index]
            elif action == Interactions.Down and index < len(action_sets) - 1:
                action_sets[index], action_sets[index + 1] = action_sets[index + 1], action_sets[index]
            if Shiboken.isValid(self):
                self.container_modified.emit()

    def _get_window_title(self):
        """Returns the title to use for this container.

        :return title to use for the container
        """
        title = "TempoEx: "
        if self.container.is_valid() and len(self.container.action_sets) == 2 and None not in self.container.action_sets:
            title += f"({', '.join([a.name for a in self.container.action_sets[0]])}) / ({', '.join([a.name for a in self.container.action_sets[1]])})"
        return title


class TempoExContainerFunctor(gremlin.base_profile.AbstractTriggerFunctor):
    def __init__(self, container: TempoExContainer, parent=None):
        super().__init__(container, parent)
        self._timers = RuntimeTimers()

        self.container = container
        self.delay = container.delay  # in seconds
        self.autorelease_delay = container.autorelease_delay  # in seconds
        self.activate_on = container.activate_on

        assert len(container.action_sets) == 3, "TempoEx container must have exactly 3 action sets: short, long, and double."

        self.start_time = 0
        self.long_press_timer = None
        self.short_press_timer = None
        self.last_time = None  # last event time

        self.value_press = None
        self.event_press = None
        self.chain_short = False
        self.chain_long = False
        self.short_index = 0
        self.long_index = 0
        self.double_index = 0

        self.last_short_execution = 0.0
        self.last_long_execution = 0.0
        self.last_short_value = None
        self.short_timeout = container.timeout * 1000  # to milliseconds
        self.long_timeout = container.timeout * 1000  # to milliseconds
        self.dtap_delay = self.container.doubletap_delay
        self.dtap_time = None
        self.waiting_second_tap = False
        self.first_tap_release_time = 0.0
        self.second_tap_press_time = 0.0

        self.short_nodes = []  # list of short action set nodes
        self.long_nodes = []  # list of long action set nodes
        self.double_nodes = []  # list of double tap actions
        self.event_release = None

        # Determine if we need to switch the action index after a press or
        # release event. Only for container conditions this is necessary to
        # ensure proper cycling.
        self.switch_on_press = False
        if container.has_conditions:
            for cond in container.activation_condition.conditions:
                if isinstance(cond, gremlin.input_item.BaseInputActionCondition) and cond.comparison == "press":
                    self.switch_on_press = True

        self.dtap_enabled = False

        self.last_trigger = None
        self.valid = False  # validated during profile start

    def profile_stop(self):
        self._timers.stop()

    profile_stopping = profile_stop

    def profile_started(self):
        self._timers.start()

        super().profile_started()
        # reset any prior values before start
        self.start_time = time.time()
        self.last_time = None
        self.long_press_timer = None
        self.short_press_timer = None
        self.value_press = None
        self.event_press = None
        self.chain_short = True  # chain by default
        self.chain_long = True  # chain by default
        self.chain_double = True  # chain by default
        self.short_index = 0
        self.long_index = 0
        self.dtap_index = 0
        self.last_short_execution = 0.0
        self.last_long_execution = 0.0
        self.last_short_value = None
        self.waiting_second_tap = False
        self.first_tap_release_time = 0.0
        self.second_tap_press_time = 0.0

        self.verbose = gremlin.config.Configuration().verbose_mode_container
        # self.verbose = True

        #        self.container.ensureActionSets()  # ensure sets are assembled
        assert len(self.container.action_sets) == 3, "TempoEx container must have exactly 3 action sets: short, long, and double."
        short_count = len(self.container.short_action_set)
        long_count = len(self.container.long_action_set)
        double_count = len(self.container.double_action_set)
        if short_count + long_count + double_count == 0:
            input_item = self.action_data._input_item
            syslog.warning(f"TEMPOEX: Disabled: No actions found for short, long or double - disabling the container. Input item: [{input_item.display_name}]")
            self.valid = False
            return

        self.last_trigger = None
        self.hat_active = False
        self.trigger_mode = None  # what to trigger (short or long press)

        self.valid = True

        ec = gremlin.execution_graph.ExecutionContext()
        container_node = ec.find(self.container, gremlin.execution_graph.ExecutionGraphNodeType.Container)
        if not container_node:
            # if we get here it usually means an instance of the functor is still in memory and hooked to the execution graph which should not happen
            syslog.error(
                f"TEMPOEX: Disabled: Unable to find the container in the execution tree: [{self.container!s}] - missing container ID: [{self.container.id}]"
            )
            self.valid = False

        if self.verbose or not self.valid:
            syslog.info("TEMPOEX: Profile start Configuration:")
            syslog.info(f"\tContainer ID: {self.container.id}")
            syslog.info(f"\tProfile mode: {gremlin.shared_state.current_mode}")
            input_item: gremlin.input_item.InputItem = self.action_data._input_item
            syslog.info(f"\tAttached to input: {input_item.display_name}")
            syslog.info(f"\tExecution mode: activate on {self.container.activate_on}")
            syslog.info(f"\tShort action sets: {len(self.container.short_action_set)}")
            syslog.info(f"\tLong action sets: {len(self.container.long_action_set)}")
            syslog.info(f"\tDouble tap action sets: {len(self.container.double_action_set)}")
            syslog.info(f"\tChain enabled: short: [{self.container.chain_short}] long: [{self.container.chain_long}] dtap: [{self.container.chain_double}]")

            syslog.info(
                f"\tTimers: double tap delay (s): [{self.container.doubletap_delay:0.3f}  long delay: [{self.container.delay:0.3f}] autorelease delay: [{self.container.autorelease_delay:0.3f}]"
            )

        if not self.valid:
            return

        if not container_node.children:
            # this indicates a build or configuration error
            syslog.warning(f"TEMPOEX: Disabled: The container node has no children: [{self.container!s}] ")
            self.valid = False
            return

        assert container_node.nodeType == gremlin.execution_graph.ExecutionGraphNodeType.Container, "Logic error: Node is not a container node"


        group_node = container_node.children[0]  # group node is the only child of the container node
        self.action_set_nodes = [node for node in group_node.children if node.nodeType == gremlin.execution_graph.ExecutionGraphNodeType.ActionSet]

        action_set_node_count = len(self.action_set_nodes)
        assert action_set_node_count == 3, f"TEMPOEX: Logic error: Expected 3 action set nodes in the group node - found [{action_set_node_count}]"

        self.short_nodes = []
        self.long_nodes = []
        self.dtap_nodes = []
        self.short_enabled = False
        self.long_enabled = False
        self.dtap_enabled = False

        node = self.action_set_nodes[0]
        if node.has_actions:
            self.short_enabled = True
            self.short_nodes.append(node)

        node = self.action_set_nodes[1]
        if node.has_actions:
            self.long_enabled = True
            self.long_nodes.append(node)

        node = self.action_set_nodes[2]
        if node.has_actions:
            self.dtap_nodes.append(node)
            self.dtap_enabled = True

        active_nodes = self.short_nodes + self.long_nodes + self.dtap_nodes

        self.has_actions = bool(active_nodes)

        if self.verbose:
            syslog.info("TEMPOEX: profile start node counts:")
            syslog.info(f"\tShort nodes: {len(self.short_nodes)}")
            syslog.info(f"\tLong nodes: {len(self.long_nodes)}")
            syslog.info(f"\tDouble tap nodes: {len(self.dtap_nodes)}")
            syslog.info(f"\tTotal nodes: {len(active_nodes)}")

        if not active_nodes:
            syslog.warning(f"TEMPOEX: warning: no action nodes found to execute for container [{self.container.id}].")
            self.valid = False
            return

        if self.dtap_enabled and self.container.activate_on != "release":
            syslog.warning("TEMPOEX: warning: double tap requires 'release' mode for TempoEx. DoubleTap function disabled.")
            self.dtap_enabled = False

        self.trigger_release = False  # press mode

        if self.dtap_enabled and self.container.doubletap_delay >= self.container.delay:
            syslog.warning("TEMPOEX: warning: double tap delay exceeds long delay.  DoubleTap function disabled.")
            self.dtap_enabled = False

    # def profile_mode_changed(self, mode: str):
    #     """called when the runtime mode changes"""

    #     # kill any executing timers on mode change
    #     self._reset_timers()

    def _trigger_double_press(self, event, value, extra_data: dict | None = None):
        """called on double tap trigger"""

        if not self._timers.active or event is None:
            # can happen if a queued timer/thread callback fires after a mode
            # change already cleared the pending event reference
            return

        is_pressed = event.is_pressed

        # double tap processing
        if self.verbose:
            if is_pressed:
                syslog.info(f"\tTrigger: {gremlin.util.ansiText('double press (press)', 'red', True)} {self._debug_stub()}")
            else:
                syslog.info(f"\tTrigger: {gremlin.util.ansiText('double press (release)', 'red', True)} {self._debug_stub()}")

        if is_pressed:
            if self.last_trigger:
                return  # wrong mode
            self.last_trigger = "double"
        else:
            if not self.last_trigger or self.last_trigger != "double":
                # wrong mode
                return
            self.last_trigger = None  # reset

        node_count = len(self.dtap_nodes)
        if node_count:
            if self.dtap_index < node_count:
                ec = gremlin.execution_graph.ExecutionContext()
                node = self.dtap_nodes[self.dtap_index]
                if not self._timers.active:
                    return
                ec.execute_node(node, event, value, extra_data)
            # index
            if self.chain_double and (self.switch_on_press and is_pressed) or not is_pressed:
                self.dtap_index = (self.dtap_index + 1) % node_count

    def _debug_stub(self) -> str:
        input_item: gremlin.input_item.InputItem = self.action_data._input_item
        return f"Input: {input_item.display_name} Profile mode: {gremlin.shared_state.current_mode}"

    def _trigger_short_press(self, event, value, extra_data: dict | None = None):
        """triggers a short press"""

        if not self._timers.active or event is None:
            # can happen if a queued timer/thread callback fires after a mode
            # change already cleared the pending event reference
            return

        is_pressed = event.is_pressed
        if is_pressed:
            if self.last_trigger:
                return  # wrong mode
            self.last_trigger = "short"
        else:
            if not self.last_trigger or self.last_trigger != "short":
                # wrong mode
                return
            self.last_trigger = None  # reset

        if self.verbose:
            if is_pressed:
                syslog.info(f"\tTrigger: {gremlin.util.ansiText('short press (press)', 'yellow', True)} {self._debug_stub()}")
            else:
                syslog.info(f"\tTrigger: {gremlin.util.ansiText('short press (release)', 'yellow', True)} {self._debug_stub()}")

        node_count = len(self.short_nodes)
        if node_count:
            if self.short_index < len(self.short_nodes):
                # syslog.info(f"execute short press {self.short_index}")
                ec = gremlin.execution_graph.ExecutionContext()
                node = self.short_nodes[self.short_index]
                if not self._timers.active:
                    return
                ec.execute_node(node, event, value, extra_data)

            if self.chain_short and (self.switch_on_press and is_pressed) or not is_pressed:
                # bump short index if chaining
                self.short_index = (self.short_index + 1) % node_count
                # syslog.info(f"bump short index {self.short_index}")

    def _trigger_long_press(self, event, value, extra_data: dict | None = None, *, update=False):
        """triggers a long press"""

        if not self._timers.active or event is None:
            # can happen if a queued timer/thread callback fires after a mode
            # change already cleared the pending event reference
            return

        is_pressed = event.is_pressed

        if self.verbose:
            if is_pressed:
                syslog.info(f"\tTrigger: {gremlin.util.ansiText('long press (press)', 'green', True)} {self._debug_stub()}")
            else:
                syslog.info(f"\tTrigger: {gremlin.util.ansiText('long press (release)', 'green', True)} {self._debug_stub()}")

        if update:
            if self.last_trigger != "long":
                return
        elif is_pressed:
            if self.last_trigger:
                return  # wrong mode
            self.last_trigger = "long"
        else:
            if not self.last_trigger or self.last_trigger != "long":
                # wrong mode
                return
            self.last_trigger = None  # reset

        if not update and self.long_timeout > 0.0:
            if self.last_long_execution + self.long_timeout < time.time():
                # syslog.info(f"reset long index")
                self.long_index = 0
            self.last_long_execution = time.time()

        if self.long_index < len(self.long_nodes):
            # syslog.info(f"execute long press {self.long_index}")
            ec = gremlin.execution_graph.ExecutionContext()
            node = self.long_nodes[self.long_index]
            if not self._timers.active:
                return
            ec.execute_node(node, event, value, extra_data)
            # self.long_set[self.long_index].process_event(event, value)

        node_count = len(self.long_nodes)
        if node_count > 0 and not update and self.chain_long and (self.switch_on_press == is_pressed):
            # bump long index if chaining
            self.long_index = (self.long_index + 1) % node_count
                # syslog.info(f"bump long index {self.long_index}")

    def _reset_short_timer(self):
        if self.short_press_timer:
            if self.verbose:
                syslog.info("\tstop short press timer")
            self._timers.cancel(self.short_press_timer)
            self.short_press_timer = None

    def _reset_long_timer(self):
        if self.long_press_timer:
            if self.verbose:
                syslog.info("\tstop long press timer")
            self._timers.cancel(self.long_press_timer)
            self.long_press_timer = None

    def _reset_timers(self):
        self._reset_short_timer()
        self._reset_long_timer()
        self.waiting_second_tap = False
        self.first_tap_release_time = 0.0
        self.second_tap_press_time = 0.0

    def process_event(self, event, value, extra_data=None) -> bool:
        """handle input events

        trigger_mode values:
        None - not set / default
        "short" - short press mode
        "single" - single (short press mode) - short timer not ellapsed
        "double" - double press detected
        "long" = long press detect - long timer ellapsed



        """

        if not self._timers.active or not self.valid:
            return False

        input_type = event.getInputType()

        is_hat = input_type == InputType.JoystickHat
        if is_hat:
            # Ignore the release of the previous position. Center arrives
            # as a pressed position and ends the current gesture.
            if not event.is_pressed:
                return False
            is_pressed = value.current != (0, 0)
            if not is_pressed and not self.hat_active:
                return False
            direction_changed = self.hat_active and is_pressed
            self.hat_active = is_pressed
        else:
            is_pressed = event.is_pressed  # use new API for GremlinEx

        verbose = self.verbose

        # Release-activated actions replay both edges. Keep the original event
        # and Value together, including button state and hat direction.
        if is_pressed:
            self.value_press = copy.deepcopy(value)
            self.event_press = event.clone()
            self.event_press.is_axis = False
            self.event_press.is_pressed = True

        if is_hat and direction_changed:
            if self.activate_on == "press" and self.trigger_mode == "long":
                self._trigger_long_press(self.event_press, self.value_press, extra_data, update=True)
            return False

        if not is_pressed and self.event_press is None:
            return False  # No matching press since startup or a mode change.

        self.value_release = copy.deepcopy(value)
        self.event_release = event.clone()
        self.event_release.is_axis = False
        self.event_release.is_pressed = False

        if verbose:
            syslog.info(f"TEMPOEX: input press processing - trigger mode: [{self.trigger_mode}] - pressed [{is_pressed}]")

        if is_pressed:
            time_now = time.time()  # current time
            self.trigger_release = False  # press mode

            if self.activate_on == "press":
                # double tap not active in this mode
                if verbose:
                    syslog.info("\tcontainer is in press mode")
                # trigger long press (timers are reset if a release comes)
                if verbose:
                    syslog.info("\tstart long press timer")
                self.long_press_timer = self._timers.schedule(self.delay, lambda: self._timer_long_press_mode_press(self.event_press, self.value_press, extra_data))
            else:
                # container is in release mode

                if verbose:
                    syslog.info(f"\tcontainer is in release mode - trigger mode: [{self.trigger_mode}]")
                if self.dtap_enabled:
                    # double tap enabled

                    if verbose:
                        syslog.info("\tdtap enabled processing")
                    if self.waiting_second_tap and self.trigger_mode == "single":
                        # second press while waiting for a potential double tap
                        elapsed = time_now - self.first_tap_release_time
                        if elapsed <= self.dtap_delay:
                            if verbose:
                                syslog.info("\tdouble tap detect")
                            self.waiting_second_tap = False
                            self.second_tap_press_time = time_now
                            if self.short_press_timer:
                                self._timers.cancel(self.short_press_timer)
                                self.short_press_timer = None
                            if self.long_press_timer:
                                self._timers.cancel(self.long_press_timer)
                                self.long_press_timer = None
                            self.trigger_mode = "double"
                        else:
                            # old tap window expired, restart as first tap
                            self.waiting_second_tap = False
                            if self.short_press_timer:
                                self._timers.cancel(self.short_press_timer)
                                self.short_press_timer = None
                            self.trigger_mode = "single"
                            self.long_press_timer = self._timers.schedule(self.delay, lambda: self._timer_long_press(self.event_press, self.value_press, extra_data))
                            if verbose:
                                syslog.info("\tstart long press timer")

                    elif self.trigger_mode is None:
                        # first press: short is decided on release or by short timer if no second tap
                        self.trigger_mode = "single"
                        if self.long_press_timer:
                            self._timers.cancel(self.long_press_timer)
                            self.long_press_timer = None
                        self.long_press_timer = self._timers.schedule(self.delay, lambda: self._timer_long_press(self.event_press, self.value_press, extra_data))
                        if verbose:
                            syslog.info("\tstart long press timer")

                else:
                    # not in double tap mode
                    if verbose:
                        syslog.info("\tdtap disabled processing")
                    self.trigger_mode = "short"  # assume a short tap, if the timer lapses, will be set to long tap
                    if self.short_press_timer:
                        if verbose:
                            syslog.info("\tstop short press timer")
                        self._timers.cancel(self.short_press_timer)
                        self.short_press_timer = None

                    # start long press timer
                    if verbose:
                        syslog.info("\tstart long press timer")
                    self.long_press_timer = self._timers.schedule(self.delay, lambda: self._timer_long_press(self.event_press, self.value_press, extra_data))

            self.start_time = time_now  # reset start

        else:
            # input is released
            if verbose:
                syslog.info(f"TEMPOEX: input release processing - trigger mode: [{self.trigger_mode}]")
            if self.activate_on == "press":
                if self.long_press_timer:
                    # release occured before long press timer finished
                    if verbose:
                        syslog.info("\tstop long press timer")
                    self._timers.cancel(self.long_press_timer)
                    self.long_press_timer = None

                if not self.trigger_mode:
                    # long press didn't execute, trigger short press release cycle
                    if verbose:
                        syslog.info(f"\ttrigger {gremlin.util.ansiText('short press', 'yellow', True)}")
                    self._short_press(self.event_press, self.value_press, self.event_release, self.value_release, extra_data)

                elif self.trigger_mode == "long":
                    # long press was already triggered, release it on release
                    if verbose:
                        syslog.info(f"\ttrigger {gremlin.util.ansiText('long press', 'green', True)}")
                    self._trigger_long_press(self.event_release, self.value_release, extra_data)

                self.trigger_mode = None  # reset

            else:
                # release mode

                self.trigger_release = True  # indicate a release trigger occured

                if self.long_press_timer:
                    # if self.verbose: syslog.info("stop long press timer")
                    self._timers.cancel(self.long_press_timer)
                    self.long_press_timer = None

                if self.trigger_mode:
                    # release the corresponding press

                    match self.trigger_mode:
                        case "single":
                            # first release starts double-tap wait; short executes if no second tap appears
                            if verbose:
                                syslog.info("\twaiting for second tap")
                            self.waiting_second_tap = True
                            self.first_tap_release_time = time.time()
                            if self.short_press_timer:
                                self._timers.cancel(self.short_press_timer)
                                self.short_press_timer = None
                            self.short_press_timer = self._timers.schedule(
                                self.dtap_delay, lambda: self._timer_short_press(self.event_press, self.value_press, extra_data)
                            )

                        case "short":
                            # short release
                            if verbose:
                                syslog.info(f"\ttrigger {gremlin.util.ansiText('short press', 'yellow', True)}")
                            self._short_press(self.event_press, self.value_press, self.event_release, self.value_release, extra_data)
                            self.trigger_mode = None
                            self._reset_timers()
                        case "double":
                            # double tap
                            if verbose:
                                syslog.info(f"\ttrigger {gremlin.util.ansiText('double tap', 'red', True)}")
                            self._double_press(self.event_press, self.value_press, self.event_release, self.value_release, extra_data)
                            self.trigger_mode = None
                            self._reset_timers()
                        case "long":
                            # long release
                            if verbose:
                                syslog.info(f"\ttrigger {gremlin.util.ansiText('long press', 'green', True)}")
                            self._long_press(self.event_press, self.value_press, self.event_release, self.value_release, extra_data)
                            self.trigger_mode = None
                            self._reset_timers()

        return False  # stop execution because it's handled internally

    def _timer_short_press(self, event, value, extra_data):
        """short press timer callback"""
        # trigger the short press
        if self.verbose:
            syslog.info(f"TEMPOEX: short press timer lapsed - mode [{self.trigger_mode}]")
        self.short_press_timer = None
        if self.short_enabled and self.waiting_second_tap and self.trigger_mode == "single":
            self.waiting_second_tap = False
            self.trigger_mode = "short"
            self._short_press(self.event_press, self.value_press, self.event_release, self.value_release, extra_data)

        self.trigger_mode = None  # reset mode

    def _timer_long_press(self, event, value, extra_data):
        """long press timer callback"""
        # trigger the long press
        if self.verbose:
            syslog.info(f"TEMPOEX: long press timer lapsed - mode [{self.trigger_mode}]")
        self.long_press_timer = None
        if self.long_enabled and self.trigger_mode in ("short", "single"):
            self.trigger_mode = "long"
            # retrigger
            if self.trigger_release:
                self._long_press(self.event_press, self.value_press, self.event_release, self.value_release, extra_data)

    def _timer_long_press_mode_press(self, event, value, extra_data):
        """long press timer callback in pressed mode"""

        if self.long_enabled:
            # trigger the long press
            self.long_press_timer = None
            self.trigger_mode = "long"
            if self.verbose:
                syslog.info("\ttrigger long (in execute on pressed container mode)")
            self._trigger_long_press(event, value, extra_data)

    def _short_press(self, event_p, value_p, event_r, value_r, extra_data):
        """Callback executed for a short press action.

        :param event_p event to press the action
        :param value_p value to press the action
        :param event_r event to release the action
        :param value_r value to release the action
        """

        if self.verbose:
            syslog.info("TEMPOEX: handle short press")

        if self.short_enabled:
            self._reset_timers()
            self._trigger_short_press(event_p, value_p, extra_data)
            if self.autorelease_delay:
                callback = self._create_callback(self._trigger_short_press, event_r, value_r, extra_data)
                self._timers.schedule(self.autorelease_delay, callback)
                if self.verbose:
                    syslog.info("\tstart short press release timer")


        self.trigger_mode = None  # reset mode

    def _handle_short_press_release(self, event, value, extra_data):
        if self.short_enabled:
            if self.verbose:
                syslog.info("\tshort press release timer lapsed")
            self._trigger_short_press(event, value, extra_data)

    def _create_callback(self, functor, event, value, extra_data):
        return lambda: functor(event, value, extra_data)

    def _double_press(self, event_p, value_p, event_r, value_r, extra_data):
        """Callback executed for a short press action.

        :param event_p event to press the action
        :param value_p value to press the action
        :param event_r event to release the action
        :param value_r value to release the action
        """

        if self.verbose:
            syslog.info("TEMPOEX: handle dtap press")

        if self.dtap_enabled:
            self._trigger_double_press(event_p, value_p, extra_data)
            if self.autorelease_delay:
                callback = self._create_callback(self._handle_double_tap_release, event_r, value_r, extra_data)
                self._timers.schedule(self.autorelease_delay, callback)
                if self.verbose:
                    syslog.info("\tstart double tap release timer")


        self.trigger_mode = None  # reset mode

    def _handle_double_tap_release(self, event, value, extra_data):
        if self.dtap_enabled:
            if self.verbose:
                syslog.info("\tdouble tap release timer lapsed")
            self._trigger_double_press(event, value, extra_data)

    def _long_press(self, event_p, value_p, event_r, value_r, extra_data):
        """Callback executed, when the delay expires."""

        if self.long_enabled:
            if self.verbose:
                syslog.info("TEMPOEX: handle long press")
            self._trigger_long_press(event_p, value_p, extra_data)
            if self.autorelease_delay and self.container.activate_on == "release":
                callback = self._create_callback(self._trigger_long_press, event_r, value_r, extra_data)
                self._timers.schedule(self.autorelease_delay, callback)
                if self.verbose:
                    syslog.info("\tstart long press release timer")


    def _handle_long_press_release(self, event, value, extra_data):
        if self.long_enabled:
            if self.verbose:
                syslog.info("\tlong press release timer lapsed")
            self._trigger_long_press(event, value, extra_data)


class TempoExContainer(AbstractContainer):
    """A container with two actions which are triggered based on the duration
    of the activation.

    A short press will run the fist action while a longer press will run the
    second action.
    """

    name = "TempoEx"
    tag = "tempoEx"
    hint = """Use this container to trigger actions based on short press or long press.
The delay between short and long press is customizable.
More than one action per short press or long press can be added."""

    functor = TempoExContainerFunctor
    widget = TempoExContainerWidget

    input_types: ClassVar[list[InputType]] = [
        InputType.JoystickButton,
        InputType.JoystickHat,
    ]

    interaction_types: ClassVar[list[Interactions]] = [
        #     Interactions.Up,
        #     Interactions.Down,
        #     Interactions.Delete,
    ]

    def __init__(self, parent=None, node=None, extra_data: dict | None = None):
        """Creates a new instance.

        :param parent the InputItem this container is linked to
        """
        super().__init__(parent, node, extra_data=extra_data, custom_action_sets=True, custom_generate_callback=self._generate_action_set_xml)

        self.short_action_set = gremlin.input_item.ActionSet(model_description="short press actions")
        self.long_action_set = gremlin.input_item.ActionSet(model_description="long press actions")
        self.double_action_set = gremlin.input_item.ActionSet(model_description="double press actions")

        self.delay = 0.5  # default long press delay in seconds
        self.doubletap_delay = 0.25  # default double tap delay in seconds
        self.autorelease_delay = 0.25  # autorelease in seconds
        self.activate_on = "release"
        self.timeout = 0.0
        # chaining:
        # if set, short, long, and double tap actions are chained.
        # When chained, each action in the group executes, the index is bumped in roundrobin fashion.  Only one action executes per trigger.
        # When not chained, all actions in the group are executed in sequence at every trigger based on their priority.

        self.chain_short = True
        self.chain_long = True
        self.chain_double = True
        self.verbose = gremlin.config.Configuration().verbose_mode_container

        self.ensureActionSets()

        if self.verbose:
            self.action_sets.addOnItemChangedCallback(self._action_set_changed)
            self.long_action_set.addOnItemChangedCallback(self._long_action_set_changed)
            self.double_action_set.addOnItemChangedCallback(self._double_action_set_changed)
            self.short_action_set.addOnItemChangedCallback(self._short_action_set_changed)

        assert len(self.action_sets) == 3, f"TempoEx container must have exactly 3 action sets: short, long, and double. got {len(self.action_sets)}"
        verbose = gremlin.config.Configuration().verbose_mode_container
        if verbose:
            syslog.info(f"TempoEx: action set count: {len(self.action_sets)}")

    def _action_set_changed(self, source, index, old_value, new_value, operation):
        """Callback for when any action set changes."""
        syslog.info(f"Action set changed: source={source}, index={index}, old_value={old_value}, new_value={new_value}, operation={operation}")

    def _long_action_set_changed(self, source, index, old_value, new_value, operation):
        """Callback for when the long action set changes."""
        syslog.info(f"Long action set changed: source={source}, index={index}, old_value={old_value}, new_value={new_value}, operation={operation}")

    def _double_action_set_changed(self, source, index, old_value, new_value, operation):
        """Callback for when the double action set changes."""
        syslog.info(f"Double action set changed: source={source}, index={index}, old_value={old_value}, new_value={new_value}, operation={operation}")

    def _short_action_set_changed(self, source, index, old_value, new_value, operation):
        """Callback for when the short action set changes."""
        syslog.info(f"Short action set changed: source={source}, index={index}, old_value={old_value}, new_value={new_value}, operation={operation}")

    def resetActionSets(self):
        """Resets all action sets in the container."""
        self.short_action_set.clear()
        self.long_action_set.clear()
        self.double_action_set.clear()

    def ensureActionSets(self):
        """Ensures that the container has exactly 3 action sets: short, long, and double."""
        self.action_sets.clear(False)
        self.action_sets.add(self.short_action_set, 0)  # 0
        self.action_sets.add(self.long_action_set, 1)  # 1
        self.action_sets.add(self.double_action_set, 2)  # 2


    def get_input_type(self):
        """override input type when actions check what input type they are hooked to"""
        if self.input_item and self.input_item.input_type == InputType.JoystickHat:
            return InputType.JoystickHat
        return InputType.JoystickButton

    def _parse_xml(self, node, input_item: gremlin.input_item.InputItem = None, extra_data=None):
        """Populates the container with the XML node's contents.

        :param node the XML node with which to populate the container
        """
        # setup a noop action set as the only action set as we have a custom set we use

        self.short_action_set.clear()
        self.long_action_set.clear()
        self.double_action_set.clear()
        super()._parse_xml(node, input_item)
        self.delay = safe_read(node, "delay", float, 0.5)
        self.doubletap_delay = safe_read(node, "tap-delay", float, 0.25)
        self.autorelease_delay = float(node.get("autorelease-delay", 0.25))
        self.activate_on = node.get("activate-on", "release")
        self.chain_long = safe_read(node, "chain_long", bool, False)
        self.chain_short = safe_read(node, "chain_short", bool, False)
        self.chain_double = safe_read(node, "chain_double", bool, False)
        self.timeout = float(node.get("timeout", 0.0))

        self.ensureActionSets()
        self.resetActionSets()

        for as_node in node:
            match as_node.tag:
                case "short-action-set":
                    self._parse_action_xml(as_node, self.short_action_set, input_item, extra_data, "short")
                case "long-action-set":
                    self._parse_action_xml(as_node, self.long_action_set, input_item, extra_data, "long")
                case "double-action-set":
                    self._parse_action_xml(as_node, self.double_action_set, input_item, extra_data, "double")

    def _generate_xml(self):
        """Returns an XML node representing this container's data.

        :return XML node representing the data of this container
        """
        node = ElementTree.Element("container")
        node.set("type", TempoExContainer.tag)
        node.set("delay", safe_format(self.delay, float))
        node.set("tap-delay", safe_format(self.doubletap_delay, float))
        node.set("autorelease-delay", safe_format(self.autorelease_delay, float))
        node.set("activate-on", self.activate_on)
        node.set("chain_short", safe_format(self.chain_short, bool))
        node.set("chain_long", safe_format(self.chain_long, bool))
        node.set("chain_double", safe_format(self.chain_double, bool))
        node.set("timeout", str(self.timeout))

        return node

    def _generate_action_set_xml(self, node: ElementTree.Element):
        """custom action set generation"""
        action_set = self.short_action_set
        as_node = ElementTree.Element("short-action-set")
        as_node.set("id", write_guid(action_set.id))
        for action in action_set:
            as_node.append(action.to_xml())
        node.append(as_node)

        action_set = self.long_action_set
        as_node = ElementTree.Element("long-action-set")
        as_node.set("id", write_guid(action_set.id))
        for action in action_set:
            as_node.append(action.to_xml())
        node.append(as_node)

        action_set = self.double_action_set
        as_node = ElementTree.Element("double-action-set")
        as_node.set("id", write_guid(action_set.id))
        for action in action_set:
            as_node.append(action.to_xml())
        node.append(as_node)

    def is_valid_for_save(self):
        # indicate always valid for saving
        return True

    def is_valid(self):
        """Returns whether or not this container is valid for use."""
        return self._has_action_sets()

    def _has_action_sets(self):
        return len(self.short_action_set) > 0 or len(self.long_action_set) > 0 or len(self.double_action_set) > 0

    def _is_container_valid(self):
        """Returns whether or not this container is configured properly.

        :return True if the container is configured properly, False otherwise
        """
        return self._has_action_sets()

    def get_action_set(self):
        """override method: returns action sets - override because we have custom sets"""
        return self.action_sets

    def to_html(self) -> str:
        """returns reporting graphviz data for this action"""
        from gremlin.reporting import ReportTable

        table = ReportTable(cellpadding=4)

        count = len(self.short_action_set)
        table.addField("Short Steps", f"{count}")
        count = len(self.long_action_set)
        table.addField("Long Steps", f"{count}")
        count = len(self.double_action_set)
        table.addField("Double Steps", f"{count}")

        table.addField("Exec on", self.activate_on)
        table.addField("Long delay", f"{self.delay * 1000:,} ms")
        table.addField("Double tap delay", f"{self.doubletap_delay * 1000:,} ms")

        return table.to_html()


# Plugin definitions
version = 1
name = "tempoEx"
create = TempoExContainer
