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

import gremlin
import gremlin.base_profile
import gremlin.config
import gremlin.execution_graph
import gremlin.ui.ui_common
from gremlin.input_item import AbstractContainer, AbstractContainerWidget, ActionSelector, ActionSet, InputItem
from gremlin.input_types import InputType
from gremlin.runtime_timers import RuntimeTimers
from gremlin.types import ContainerViewTypes, Interactions
from gremlin.ui.ui_common import (
    Icons,
    QDelayWidget,
    QHeaderLabel,
)
from gremlin.util import safe_format, write_guid

syslog = logging.getLogger("system")


class TempoContainerWidget(AbstractContainerWidget):
    """Container with two actions, triggered based on activation duration."""

    def __init__(self, input_item : InputItem, container: TempoContainer, parent=None):
        """Creates a new instance.

        :param input_item the input item represented by this widget
        :param container the container represented by this widget
        :param parent the parent of this widget
        """
        super().__init__(input_item, container, parent)

    def _create_action_ui(self):
        """Creates the UI components."""
        if not Shiboken.isValid(self):
            return
        self.container.create_or_delete_virtual_button()

        self.options_layout = QtWidgets.QHBoxLayout()
        self.options2_layout = QtWidgets.QHBoxLayout()

        self.longpress_delay_widget = QDelayWidget(label="Long Press Delay (ms):")
        self.longpress_delay_widget.setValue(self.container.delay * 1000)
        self.longpress_delay_widget.valueChanged.connect(self._delay_changed_cb)
        self.options_layout.addWidget(self.longpress_delay_widget)
        self.options_layout.addStretch()

        self.autorelease_delay_widget = QDelayWidget(label="Autorelease Delay (ms):")
        self.autorelease_delay_widget.setValue(self.container.autorelease_delay * 1000)
        self.autorelease_delay_widget.valueChanged.connect(self._autorelease_delay_changed_cb)
        self.options2_layout.addWidget(self.autorelease_delay_widget)
        self.options2_layout.addStretch()

        # Activation moment
        self.options_layout.addWidget(QtWidgets.QLabel("<b>Activate on: </b>"))
        self.activate_press = QtWidgets.QRadioButton("on press")
        self.activate_release = QtWidgets.QRadioButton("on release")
        if self.container.activate_on == "press":
            self.activate_press.setChecked(True)
        else:
            self.activate_release.setChecked(True)
        self.activate_press.toggled.connect(self._activation_changed_cb)
        self.activate_release.toggled.connect(self._activation_changed_cb)
        self.options_layout.addWidget(self.activate_press)
        self.options_layout.addWidget(self.activate_release)

        self.action_layout.addLayout(self.options_layout)
        self.action_layout.addLayout(self.options2_layout)

        icon = Icons.chevronIcon()

        self.action_layout.addWidget(QHeaderLabel("<b>Short Press Action Sets</b>", icon=icon))

        if self.container.action_sets[0] is None:
            self._add_action_selector(
                lambda x: self._add_action(0, x),
                None,
                lambda x: self._paste_action(0, x),
            )
        else:
            self._create_action_widget(0, None, self.action_layout, ContainerViewTypes.Action)

        self.action_layout.addWidget(QHeaderLabel("<b>Long Press Action Sets</b>", icon=icon))

        if self.container.action_sets[1] is None:
            self._add_action_selector(
                lambda x: self._add_action(1, x),
                None,
                lambda x: self._paste_action(1, x),
            )
        else:
            self._create_action_widget(1, None, self.action_layout, ContainerViewTypes.Action)

    def _create_condition_ui(self):
        if self.container.action_sets:
            if self.container.action_sets[0] is not None:
                self._create_action_widget(0, "Short Press", self.activation_condition_layout, ContainerViewTypes.Conditions)

            if self.container.action_sets[1] is not None:
                self._create_action_widget(1, "Long Press", self.activation_condition_layout, ContainerViewTypes.Conditions)

    def _add_action_selector(self, add_action_cb, label, paste_action_cb):
        """Adds an action selection UI widget.

        :param add_action_cb function to call when an action is added
        :param label the description of the action selector
        """
        input_item = self.container.input_item
        action_selector = ActionSelector(
            self.container.get_input_type(),
            input_item,
        )
        action_selector.inputItem = self.container
        action_selector.action_added.connect(add_action_cb)
        action_selector.action_paste.connect(paste_action_cb)

        group_layout = QtWidgets.QVBoxLayout()
        group_layout.addWidget(action_selector)
        group_layout.addStretch(1)
        group_box = QtWidgets.QGroupBox(label or "")
        group_box.setLayout(group_layout)

        self.action_layout.addWidget(group_box)

    def _create_action_widget(self, index, label, layout, view_type):
        """Creates a new action widget.

        :param index the index at which to store the created action
        :param label the name of the action to create
        """
        widget = self._create_action_set_widget(self.container.action_sets[index], label, view_type)
        layout.addWidget(widget)
        widget.redraw()
        widget.model.data_changed.connect(self.container_modified.emit)
        # self.redrawActionSets()

    def _add_action(self, index, action_name):
        """Adds a new action to the container.

        :param action_name the name of the action to add
        """

        plugin_manager = gremlin.plugin_manager.ActionPlugins()
        action_item = plugin_manager.get_class(action_name)(self.container)
        if self.container.action_sets[index] is None:
            self.container.action_sets[index] = []
        self.container.action_sets[index].append(action_item)
        self.container.create_or_delete_virtual_button()
        if Shiboken.isValid(self):
            self.container_modified.emit()

    def _paste_action(self, index, action):
        """paste action into the container"""

        plugin_manager = gremlin.plugin_manager.ActionPlugins()
        action_item = plugin_manager.duplicate_for_paste(action, self.container)
        if action_item is None:
            return
        if self.container.action_sets[index] is None:
            self.container.action_sets[index] = []
        self.container.action_sets[index].append(action_item)
        self.container.create_or_delete_virtual_button()
        if Shiboken.isValid(self):
            self.container_modified.emit()

    @QtCore.Slot(int)
    def _delay_changed_cb(self, value: int):
        """Updates the activation delay value.

        :param value the value after which the long press action activates
        """
        self.container.delay = value / 1000

    @QtCore.Slot(int)
    def _autorelease_delay_changed_cb(self, value):
        """Updates the activation delay value.

        :param value the value after which the long press action activates
        """
        self.container.autorelease_delay = value / 1000

    @QtCore.Slot(bool)
    def _activation_changed_cb(self, value):
        """Updates the activation condition state.

        :param value whether or not the selection was toggled - ignored
        """
        if self.activate_press.isChecked():
            self.container.activate_on = "press"
        else:
            self.container.activate_on = "release"

    def _handle_interaction(self, widget, action: Interactions):
        """Handles interaction icons being pressed on the individual actions.

        :param widget the action widget on which an action was invoked
        :param action the type of action being invoked
        """
        if action == Interactions.Delete:
            index = self._get_widget_index(widget)
            if index != -1:
                if index == 0 and self.container.action_sets[0] is None:
                    index = 1
                self.container.action_sets[index] = None
                if Shiboken.isValid(self):
                    self.container_modified.emit()

    def _get_window_title(self):
        """Returns the title to use for this container.

        :return title to use for the container
        """
        title = "Tempo (legacy):"
        if self.container.is_valid() and len(self.container.action_sets) == 2 and None not in self.container.action_sets:
            title += f"({', '.join([a.name for a in self.container.action_sets[0]])}) / ({', '.join([a.name for a in self.container.action_sets[1]])})"
        return title


class TempoContainerFunctor(gremlin.base_profile.AbstractTriggerFunctor):
    def __init__(self, container: TempoContainer, parent=None):
        self.container: TempoContainer = container
        super().__init__(container, parent)
        self._timers = RuntimeTimers()

        self.delay = container.delay
        self.activate_on = container.activate_on

        self.start_time = 0
        self.timer = None
        self.value_press = None
        self.event_press = None
        self.delay = container.delay
        self.autorelease_delay = container.autorelease_delay
        self.long_nodes = []
        self.short_nodes = []
        self.trigger_mode = None
        self._thread = None
        self.verbose = gremlin.config.Configuration().verbose_mode_container

    def profile_stop(self):
        self._timers.stop()

    profile_stopping = profile_stop

    def profile_started(self):
        self._timers.start()

        # reset any prior values before start
        self.start_time = 0
        self.timer = None
        self.value_press = None
        self.event_press = None
        self.verbose = gremlin.config.Configuration().verbose_mode_container


        ec = gremlin.execution_graph.ExecutionContext()
        container_node = ec.find(self.action_data, gremlin.execution_graph.ExecutionGraphNodeType.Container)

        if not container_node:
            # if we get here it usually means an instance of the functor is still in memory and hooked to the execution graph which should not happen
            syslog.error(f"Unable to find this action in the execution tree: {self.action_data!s}")
            self.valid = False
            return

        group_node = container_node.children[0]  # group node is the only child of the container node
        self.action_set_nodes = [
            node
            for node in group_node.children
            if node.nodeType == gremlin.execution_graph.ExecutionGraphNodeType.ActionSet
        ]

        action_set_node_count = len(self.action_set_nodes)
        assert action_set_node_count == 2,  f"TEMPO: Logic error: Expected 2 action set nodes in the group node - found [{action_set_node_count}]"

        self.short_nodes = []
        self.long_nodes = []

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


        active_nodes = self.short_nodes + self.long_nodes
        self.has_actions = bool(active_nodes)

        self.trigger_mode = None

        if self.verbose:
            syslog.info("TEMPO: profile start node counts:")
            syslog.info(f"\tShort nodes: {len(self.short_nodes)}")
            syslog.info(f"\tLong nodes: {len(self.long_nodes)}")

    def profile_mode_changed(self, mode: str):
        """called when the runtime mode changes"""

        # kill any executing timers on mode change
        if self.timer:
            self._timers.cancel(self.timer)
            self.timer = None
        self.trigger_mode = None

    def _trigger_short_press(self, event, value, extra_data: dict | None = None):
        """triggers a short press"""

        if not self._timers.active or event is None:
            # can happen if a queued timer/thread callback fires after a mode
            # change already cleared the pending event reference
            return

        # syslog.info(f"execute short press {self.short_index}")
        ec = gremlin.execution_graph.ExecutionContext()
        if self.short_enabled:
            for node in self.short_nodes:
                if not self._timers.active:
                    return
                ec.execute_node(node, event, value, extra_data)
        else:
            syslog.warning("TEMPO: no short action to trigger")

    def _trigger_long_press(self, event, value, extra_data: dict | None = None):
        """triggers a long press"""

        if not self._timers.active or event is None:
            # can happen if a queued timer/thread callback fires after a mode
            # change already cleared the pending event reference
            return

        # syslog.info(f"execute long press {self.long_index}")
        ec = gremlin.execution_graph.ExecutionContext()
        if self.long_enabled:
            for node in self.long_nodes:
                if not self._timers.active:
                    return
                ec.execute_node(node, event, value, extra_data)
        else:
            syslog.warning("TEMPO: no long action to trigger")

    def process_event(self, event, value, extra_data=None):
        if not self._timers.active:
            return False
        if event.event_type == InputType.JoystickHat:
            # Each move releases the old position, then presses the new
            # position (including center). Only the latter describes the hat.
            if not event.is_pressed:
                return False
            is_pressed = value.current != (0, 0)
            if self.timer is None and not is_pressed:
                return False
        else:
            is_pressed = event.is_pressed  # use new API for GremlinEx

        # Copy state when input is pressed
        if is_pressed:
            self.value_press = copy.deepcopy(value)
            self.event_press = event.clone()

            # A direction change without centering continues the hold.
            if event.event_type == InputType.JoystickHat and self.timer is not None:
                if self.trigger_mode == "long":
                    self._trigger_long_press(event, value, extra_data)
                return False

            # input press event
            self.start_time = time.time()
            self.timer = self._timers.schedule(self.delay, self._long_press)

        else:
            # input release event

            if self.trigger_mode == "long":
                # trigger long press release
                self.timer = None
                self._trigger_long_press(event, value, extra_data)
            else:
                if self.timer:
                    self._timers.cancel(self.timer)
                    self.timer = None
                # Only fire the short press if we actually recorded the matching
                # press on this functor instance. After a mode switch a new tempo
                # instance can receive a release whose press was handled by the
                # previous mode's instance, leaving event_press as None; firing
                # then sends None events downstream (crashes in execute_node /
                # play_sound with 'NoneType' has no attribute ...).
                if self.event_press is not None:
                    event_press, value_press = self.event_press, self.value_press
                    self._timers.schedule(0, lambda: self._short_press(event_press, value_press, event, value))

            self.trigger_mode = None

        return False  # stop execution as the logic is internal to trigger the other nodes

    def _short_press(self, event_p, value_p, event_r, value_r):
        """Callback executed for a short press action.

        :param event_p event to press the action
        :param value_p value to press the action
        :param event_r event to release the action
        :param value_r value to release the action
        """
        self._trigger_short_press(event_p, value_p)
        self._timers.schedule(self.autorelease_delay, lambda: self._trigger_short_press(event_r, value_r))

    def _long_press(self):
        self.trigger_mode = "long"  # indicate long press triggered
        self._trigger_long_press(self.event_press, self.value_press)


class TempoContainer(AbstractContainer):
    """A container with two actions which are triggered based on the duration
    of the activation.

    A short press will run the fist action while a longer press will run the
    second action.
    """

    name = "Tempo"
    tag = "tempo"
    hint = """Use this container to trigger actions based on short press or long press.
The delay between short and long press is customizable.
This container only supports single actions.
Look at Tempo Ex for a container that allows more than one action per short or long press."""
    functor = TempoContainerFunctor
    widget = TempoContainerWidget

    # override default allowed inputs here
    input_types: ClassVar[list[InputType]] = [
        InputType.JoystickButton,
        InputType.JoystickHat,
    ]

    interaction_types: ClassVar[list[Interactions]] = [
        Interactions.Delete,
    ]

    def __init__(self, parent=None, node=None, extra_data: dict | None = None):
        """Creates a new instance.

        :param parent the InputItem this container is linked to
        """
        super().__init__(parent, node, extra_data=extra_data, custom_action_sets=True, custom_generate_callback = self._generate_action_set_xml)

        self.delay = 0.5  # delay for long press
        self.autorelease_delay = 0.250  # delay between press and autorelease
        self.activate_on = "release"
        self.short_action_set = ActionSet(model_description="short actions")
        self.long_action_set = ActionSet(model_description="long actions")
        self.action_sets.add(self.short_action_set, 0) # index 0
        self.action_sets.add(self.long_action_set, 1) # index 1

    def _parse_xml(self, node, input_item : InputItem =None, extra_data=None):
        """Populates the container with the XML node's contents.

        :param node the XML node with which to populate the container
        """

        super()._parse_xml(node, input_item)
        self.delay = float(node.get("delay", 0.5))
        self.autorelease_delay = float(node.get("autorelease-delay", 0.25))
        self.activate_on = node.get("activate-on", "release")

        self.short_action_set.clear()
        self.long_action_set.clear()

        index = 0
        for as_node in node:
            match as_node.tag:
                case "action-set":
                    match index:
                        case 0:
                            self._parse_action_xml(as_node, self.short_action_set, input_item, extra_data, "short")
                        case 1:
                            self._parse_action_xml(as_node, self.long_action_set, input_item, extra_data, "long")
                    index += 1

                case "short-action-set":
                    self._parse_action_xml(as_node, self.short_action_set, input_item, extra_data, "short")
                case "long-action-set":
                    self._parse_action_xml(as_node, self.long_action_set, input_item, extra_data, "long")

    def _generate_xml(self):
        """Returns an XML node representing this container's data.

        :return XML node representing the data of this container
        """
        node = ElementTree.Element("container")
        node.set("type", TempoContainer.tag)
        node.set("delay", safe_format(self.delay, float))
        node.set("autorelease-delay", safe_format(self.autorelease_delay, float))

        node.set("activate-on", self.activate_on)
        return node

    def _generate_action_set_xml(self, node: ElementTree.Element):
        """custom action set generation"""

        # first action set is the short press
        action_set = self.short_action_set
        as_node = ElementTree.Element("action-set")
        as_node.set("id", write_guid(action_set.id))
        for action in action_set:
            as_node.append(action.to_xml())
        node.append(as_node)

        # second action set is the long press
        action_set = self.long_action_set
        as_node = ElementTree.Element("action-set")
        as_node.set("id", write_guid(action_set.id))
        for action in action_set:
            as_node.append(action.to_xml())
        node.append(as_node)

    def _is_container_valid(self):
        """Returns whether or not this container is configured properly.

        :return True if the container is configured properly, False otherwise
        """
        return True  # len(self.action_sets) == 2 and None not in self.action_sets


# Plugin definitions
version = 1
name = "tempo"
create = TempoContainer
