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

import logging
import threading
import time
from typing import ClassVar

from lxml import etree as ElementTree
from PySide6 import QtWidgets
from shiboken6 import Shiboken

import gremlin
import gremlin.config
import gremlin.ui.ui_common
from gremlin.input_item import (
    AbstractContainer,
    AbstractContainerWidget,
    ActionSelector,
    ActionSet,
    ActionSets,
    Interactions,
)
from gremlin.input_types import InputType
from gremlin.runtime_timers import RuntimeTimers
from gremlin.types import ContainerViewTypes
from gremlin.ui.ui_common import (
    QDataCheckbox,
    QDelayWidget,
    QHorizontalLine,
    QIntLineEdit,
    getGridContainer,
    getHContainer,
    synchronize_grids,
)
from gremlin.util import safe_format, safe_read, write_guid

syslog = logging.getLogger("system")


class RepeatContainerWidget(AbstractContainerWidget):
    """Repeat container optionally repeats the actions provided"""

    def __init__(self, input_item : gremlin.input_item.AbstractInputItem, container : RepeatContainer, parent=None):
        """Creates a new instance.

        :param input_item the input item represented by this widget
        :param container the container represented by this widget
        :param parent the parent of this widget
        """
        super().__init__(input_item, container, parent)
        self.container = container
        self.input_item = input_item

    def _create(self, container):
        """called before create action ui - initialize here"""
        self.action_data: RepeatContainer = container

    def _create_action_ui(self):
        """Creates the UI components."""
        if not Shiboken.isValid(self):
            return
        self.container.create_or_delete_virtual_button()

        self.action_layout.addWidget(QtWidgets.QLabel("Repeat Options:"))

        widget = QDataCheckbox(
            "Trigger on initial press",
            value=self.action_data.trigger_on_start,
            tooltip="If set, the repeated action will trigger immediately, wait for the initial delay, and start repeating the actions if the input is pressed.\nIf not set, there is no intitial trigger, and repeated action will only trigger if the input is still held after the initial delay has lapsed.\nHas no effect if the initial delay is disabled (0).",
            callback=self._handle_start_trigger_changed,
        )

        self.action_layout.addWidget(widget)

        widgets = []

        widget = QIntLineEdit(
            value=self.action_data.repeat_count,
            callback=self._handle_repeat_count_changed,
            tooltip="Number of times to repeat the actions.  Set to 0 to disable (unlimited).",
        )

        widget = getHContainer([widget, "(0 for unlimited)"], widget_only=True)

        widgets.append(("Repeat Count:", widget))

        # activation delay
        widget = QDelayWidget(
            value=int(self.action_data.initial_pulse_delay * 1000),
            callback=self._handle_delay_changed,
            tooltip="Initial delay in milliseconds before actions are repeated.  Set to 0 to start repeating immediately.",
        )

        widgets.append(("Initial delay (ms):", widget))

        self.action_layout.addWidget(widget)

        # repeat delay
        widget = QDelayWidget(
            value=int(self.action_data.hold_delay * 1000),
            callback=self._handle_interval_changed,
            tooltip="How long in milliseconds the action is held pressed.",
        )

        widgets.append(("Repeat hold time (ms):", widget))

        # pulse delay
        widget = QDelayWidget(
            value=int(self.action_data.pulse_interval_delay * 1000), callback=self._handle_pulse_changed, tooltip="Delay in milliseconds between repeats."
        )

        widgets.append(("Repeat Interval (ms):", widget))

        # build the table
        row_widgets = []
        for label, widget in widgets:
            row_widget = getGridContainer(widget, label, widget_only=True)
            self.action_layout.addWidget(row_widget)
            row_widgets.append(row_widget)

        # sync the table column widths
        synchronize_grids(row_widgets)

        self.action_layout.addWidget(QHorizontalLine())

        if len(self.container.action_sets) > 0:
            assert len(self.container.action_sets) == 1,"Repeat container should have exactly one action set"

            widget = self._create_action_set_widget(self.container.action_sets[0], "Repeat", ContainerViewTypes.Action)
            self.action_layout.addWidget(widget)
            widget.redraw()
            widget.model.data_changed.connect(self.container_modified.emit)
        else:
            action_selector = ActionSelector(
                self.container.get_input_type(),
                self.container,
            )
            action_selector.inputItem = self.container
            action_selector.action_added.connect(self._add_action)
            action_selector.action_paste.connect(self._paste_action)
            self.action_layout.addWidget(action_selector)

    def _handle_start_trigger_changed(self, checked: bool):
        self.action_data.trigger_on_start = checked

    def _handle_repeat_count_changed(self, value: int):
        self.action_data.repeat_count = value

    def _handle_delay_changed(self, value: int):
        self.action_data.initial_pulse_delay = value / 1000

    def _handle_pulse_changed(self, value: int):
        self.action_data.pulse_interval_delay = value / 1000

    def _handle_interval_changed(self, value: int):
        self.action_data.hold_delay = value / 1000

    def _create_condition_ui(self):
        if self.container.action_sets:
            widget = self._create_action_set_widget(self.container.action_sets[0], "Repeat", ContainerViewTypes.Conditions)
            self.activation_condition_layout.addWidget(widget)
            widget.redraw()
            widget.model.data_changed.connect(self.container_modified.emit)

    def _add_action(self, action_name):
        """Adds a new action to the container.

        :param action_name the name of the action to add
        """

        plugin_manager = gremlin.plugin_manager.ActionPlugins()
        action_item = plugin_manager.get_class(action_name)(self.container)
        if self.container.action_sets[0] is None:
            self.container.action_sets[0] = []
        self.container.action_sets[0].append(action_item)
        self.container.create_or_delete_virtual_button()
        if Shiboken.isValid(self):
            self.container_modified.emit()

    def _paste_action(self, action, container):
        """Adds a new action to the container.

        :param action_name the name of the action to add
        """

        plugin_manager = gremlin.plugin_manager.ActionPlugins()
        action_item = plugin_manager.duplicate_for_paste(action, self.container)
        if action_item is None:
            return
        if self.container.action_sets[0] is None:
            self.container.action_sets[0] = []
        self.container.action_sets[0].append(action_item)
        self.container.create_or_delete_virtual_button()
        if Shiboken.isValid(self):
            self.container_modified.emit()

    def _delay_changed_cb(self, value):
        self.container.delay = value / 1000  # in seconds

    def _activation_changed_cb(self, value):
        """Updates the activation condition state.

        :param value whether or not the selection was toggled - ignored
        """
        if self.activate_press.isChecked():
            self.container.activate_on = "press"
        else:
            self.container.activate_on = "release"

    def _handle_interaction(self, widget, action):
        """Handles interaction icons being pressed on the individual actions.

        :param widget the action widget on which an action was invoked
        :param action the type of action being invoked
        """

    def _get_window_title(self):
        """Returns the title to use for this container.

        :return title to use for the container
        """
        title = "Repeat: "
        if len(self.container.action_sets) > 0:
            title += ", ".join(a.name for a in self.container.action_sets[0])
        return title


class RepeatContainerFunctor(gremlin.base_profile.AbstractSelfTriggerFunctor):
    """Executes the contents of the associated Repeat container."""

    def __init__(self, action_data: RepeatContainer, parent=None):
        super().__init__(action_data, parent)
        self._timers = RuntimeTimers()
        self.pulse_worker_map = {}  # map of (device_id, input_id) to pulse worker object
        self.action_data: RepeatContainer = action_data
        self.verbose = gremlin.config.Configuration().verbose_mode_container
        self._timer = None
        self._lock = threading.Lock()
        self._is_running = False
        self._thread = None
        self._repeat_count = None  # number of times to repeat, None = disabled

    def profile_start(self):
        self._timers.start()
        self.verbose = gremlin.config.Configuration().verbose_mode_container

    def profile_stop(self):
        self._timers.stop()
        self._valid = False
        self._stop(wait=False)

    profile_stopping = profile_stop

    def _pulse_on(self):
        """called when pulse is on"""
        if not self._timers.active:
            return
        self._execute(self._press_event, self._value, self._extra_data)

    def _pulse_off(self):
        """called when pulse is off"""
        if not self._timers.active:
            return
        self._execute(self._release_event, self._value, self._extra_data)

    def pulse_start(self, args, duration: float, interval: float):
        """pulse setup"""
        if self.verbose:
            syslog.info(f"Pulse START repeat container [{self.id}] duration: {duration:0.3f} interval: {interval:0.3f}")
        key = self.id
        worker: gremlin.repeater.PulseWorker
        if key in self.pulse_worker_map:
            worker = self.pulse_worker_map[key]
            if worker.is_running:
                # worker already running - ignore pulse request
                if self.verbose:
                    syslog.info("\talready pulsing - ignored")
                return
        else:
            count = self._repeat_count
            activation = self._timers.activation
            worker = gremlin.repeater.PulseWorker(
                duration, interval,
                lambda: self._pulse_on() if self._timers.activation is activation else None,
                lambda: self._pulse_off() if self._timers.activation is activation else None,
                data=args, count=count,
            )
            self.pulse_worker_map[key] = worker

        if self.verbose:
            syslog.info("\tactivate")
        worker.start()

    def pulse_stop(self):
        """request a pulse abort"""
        if self.verbose:
            syslog.info(f"Pulse STOP repeat container [{self.id}]")
        key = self.id
        if key in self.pulse_worker_map:
            worker: gremlin.repeater.PulseWorker = self.pulse_worker_map[key]
            worker.stop()
            del self.pulse_worker_map[key]

    def _stop(self, *, wait=True):
        """stops timer and pulsing"""
        if self._timer:
            # stop the timer
            self._timers.cancel(self._timer)
            self._timer = None

        # stop pulsing if we were pulsing
        self.pulse_stop()

        # stop the repeat if in the middle of a pulse cycle
        with self._lock:
            self._is_running = False
            thread = self._thread
        if wait and thread is not threading.current_thread():
            gremlin.util.safeJoin(thread)

    def _initial_pulse(self):
        """pulses a single time"""
        with self._lock:
            activation = self._timers.activation
            if activation is None or (self._thread and self._thread.is_alive()):
                return
            self._is_running = True
            self._thread = threading.Thread(target=self._pulse_runner, args=(activation,), name="repeater container runner")
            self._thread.start()

    def _pulse_runner(self, activation):
        """runs a single abortable press/release pulse that is abortable if the input is released"""
        try:
            if self._timers.activation is not activation:
                return
            pulse_end = time.monotonic() + self.action_data.hold_delay
            self._execute(self._press_event, self._value, self._extra_data)
            while self._is_running and time.monotonic() < pulse_end:
                time.sleep(0.001)
            if self._timers.activation is not activation:
                return
            self._execute(self._release_event, self._value, self._extra_data)
            with self._lock:
                if self._is_running and self._timers.activation is activation:
                    self._timer = self._timers.schedule(self.action_data.initial_pulse_delay, self._handle_repeat_start)
        finally:
            with self._lock:
                self._is_running = False
                self._thread = None

    def process_event(self, event, value, extra_data=None):
        """handles functor event"""

        if not self._timers.active:
            return False

        verbose = gremlin.config.Configuration().verbose_mode_outputs
        # verbose = True

        if extra_data is None:
            extra_data = {}
        extra_data["autorelease"] = False  # disable autorelease on actions regardless of settings

        if event.is_pressed:
            # input is pressed

            delay = self.action_data.initial_pulse_delay

            if verbose:
                syslog.info("Repeat: initial press")

            # create a fake button press from the source input
            self._press_event = event.fake_button()
            self._release_event = self._press_event.invert()
            self._value = value
            self._extra_data = extra_data
            self._repeat_count = self.action_data.repeat_count if self.action_data.repeat_count > 0 else None

            if delay == 0:
                # go straight to pulsing if we're not delaying the pulse start
                self._handle_repeat_start()

            else:
                if self.action_data.trigger_on_start:
                    self._initial_pulse()  # run a separate initial abortable pulse
                else:
                    # start after the timer has lapsed
                    wait_time = self.action_data.initial_pulse_delay  # wait interval before pulsing the next one
                    self._timer = self._timers.schedule(wait_time, self._handle_repeat_start)
        else:
            # input is released
            self._stop()

        return True

    def _handle_repeat_start(self):
        """timer lapsed - stat the repeat pulse"""
        if not self._timers.active:
            return
        self.pulse_start(None, duration=self.action_data.hold_delay, interval=self.action_data.pulse_interval_delay)
        self._timer = None


class RepeatContainer(AbstractContainer):
    """
    smart toggle container - short press = toggle output, long press is press while held and release
    """

    name = "Repeater"
    tag = "repeat"
    hint = """This container repeats the given actions after an initial delay if the input is still triggered."""

    input_types: ClassVar[list[InputType]] = [
        InputType.JoystickButton,
        InputType.JoystickHat,
    ]

    interaction_types: ClassVar[list[Interactions]] = []

    functor = RepeatContainerFunctor
    widget = RepeatContainerWidget

    def __init__(self, parent=None, node=None, extra_data: dict | None = None):
        """Creates a new instance.

        :param parent the InputItem this container is linked to
        """
        super().__init__(parent, node, extra_data=extra_data)
        self.initial_pulse_delay = 0.75  # in seconds # initial repeat
        self.hold_delay = 0.25  # in seconds, repeat hold duration
        self.pulse_interval_delay = 0.25  # in seconds, interval between repeats

        # self.actionsetCustomParseCallback = self._parse_action_set
        self.trigger_on_start = True  # true if the the repeat action is triggered on start.  If false, the trigger will only occur after the input has been held for the initial repeat delay.
        self.repeat_count = 0  # number of times to repeat, 0 to disable (unlimited)

    def _parse_xml(self, node, data=None, extra_data=None):
        """Populates the container with the XML node's contents.

        :param node the XML node with which to populate the container
        """
        super()._parse_xml(node, data)
        self.initial_pulse_delay = safe_read(node, "delay", float, 0.75)
        self.hold_delay = safe_read(node, "interval", float, 0.25)
        self.pulse_interval_delay = safe_read(node, "pulse", float, 0.25)
        self.trigger_on_start = safe_read(node, "trigger-start", bool, True)
        self.repeat_count = safe_read(node, "repeat-count", int, 0)


    def _parse_action_set(elf, node, data=None, extra_data=None):
        pass  # do nothing

    def _generate_xml(self):
        """Returns an XML node representing this container's data.

        :return XML node representing the data of this container
        """
        node = ElementTree.Element("container")
        node.set("type", RepeatContainer.tag)
        node.set("delay", safe_format(self.initial_pulse_delay, float))
        node.set("interval", safe_format(self.hold_delay, float))
        node.set("pulse", safe_format(self.pulse_interval_delay, float))
        node.set("trigger-start", safe_format(self.trigger_on_start, bool))
        node.set("repeat-count", safe_format(self.repeat_count, int))

        return node

    def _is_container_valid(self):
        """Returns whether or not this container is configured properly.

        :return True if the container is configured properly, False otherwise
        """
        return len(self.action_sets) == 1

    def to_html(self) -> str:
        """returns reporting graphviz data for this action"""
        from gremlin.reporting import ReportTable

        table = ReportTable(cellpadding=4)

        count = sum(len(actions) for actions in self.action_sets)
        table.addField("Count", f"{count}")
        table.addField("Delay", f"{self.initial_pulse_delay * 1000:,} ms")
        table.addField("Pulse", f"{self.pulse_interval_delay * 1000:,} ms")
        table.addField("Interval", f"{self.hold_delay * 1000:,} ms")

        return table.to_html()


# Plugin definitions
version = 1
name = "repeat"
create = RepeatContainer
