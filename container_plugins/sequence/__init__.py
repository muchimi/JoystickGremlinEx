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
import random
import threading
import time
from enum import IntEnum
from typing import ClassVar

from lxml import etree as ElementTree
from PySide6 import QtCore, QtWidgets
from shiboken6 import Shiboken

import gremlin
import gremlin.actions
import gremlin.config
import gremlin.event_handler
import gremlin.input_item
import gremlin.joystick_handling
import gremlin.shared_state
import gremlin.ui.ui_common
from gremlin.clipboard import EncoderType, ObjectEncoder
from gremlin.input_item import (
    AbstractAction,
    AbstractContainer,
    AbstractContainerWidget,
    ActionSelector,
    ActionSet,
    ActionSetView,
)
from gremlin.input_types import InputType
from gremlin.macro import MacroExecutionMode
from gremlin.singleton_decorator import SingletonDecorator
from gremlin.types import ContainerViewTypes, Interactions, SyncMode
from gremlin.ui.macro_execution import MacroExecutionModeWidget
from gremlin.ui.ui_common import (
    QDataCheckbox,
    QDataRadioButton,
    QDelayWidget,
    QExecuteWidget,
    QInfoBox,
    QIntLineEdit,
    QSyncModeWidget,
    QWarningWidget,
    getGridContainer,
    getHContainer,
    getVContainer,
    synchronize_grids,
)
from gremlin.util import safe_format, safe_read

syslog = logging.getLogger("system")


class SequenceMode(IntEnum):
    """sequence run mode"""

    Normal = 1
    Toggle = 2
    Step = 4
    Loop = 5
    Wiggle = 6

    @staticmethod
    def toString(mode: SequenceMode) -> str:
        return mode.name.casefold()

    @staticmethod
    def fromString(mode_str: str) -> SequenceMode:
        key = mode_str.casefold()
        try:
            return _SEQUENCE_MODE_LOOKUP[key]
        except KeyError as err:
            raise ValueError(f"Invalid sequence mode string: {mode_str}") from err


class SequenceRepeatMode(IntEnum):
    """sequence repeat mode"""

    Normal = 1
    Random = 2
    Loop = 3

    @staticmethod
    def toString(mode: SequenceRepeatMode) -> str:
        return mode.name.casefold()

    @staticmethod
    def fromString(mode_str: str) -> SequenceRepeatMode:
        key = mode_str.casefold()
        if key == "repeat":
            key = "loop"
        try:
            return _SEQUENCE_REPEAT_MODE_LOOKUP[key]
        except KeyError as err:
            raise ValueError(f"Invalid sequence repeat mode string: {mode_str}") from err


_SEQUENCE_MODE_LOOKUP = {mode.name.casefold(): mode for mode in SequenceMode}
_SEQUENCE_REPEAT_MODE_LOOKUP = {mode.name.casefold(): mode for mode in SequenceRepeatMode}


@SingletonDecorator
class GlobalSequence:
    """Schedule Sequence runners without calling a functor under the scheduler lock."""

    class Request:
        def __init__(self, owner, mode, runner, thread_name, restart):
            self.owner = owner
            self.mode = mode
            self.runner = runner
            self.thread_name = thread_name
            self.restart = restart
            self.preempted = False

    def __init__(self):
        self._lock = threading.Lock()
        self._sequence_count = 0  # number of active sequences
        self._generation = object()
        self._active = {}
        self._pending = []
        self._dispatching = False
        self.stopping = threading.Event()
        el = gremlin.event_handler.EventListener()
        el.profile_start.connect(self.profile_start)
        el.profile_stopping.connect(self.profile_stopping)
        el.shutdown.connect(self.profile_stopping)

    def profile_start(self):
        self.profile_stopping()
        self.resetSequenceCount()

    def profile_stopping(self):
        with self._lock:
            self.stopping.set()
            requests = (*self._active.values(), *self._pending)
            self._pending.clear()
        for request in requests:
            request.owner._abort_registered_runner(request)

    @property
    def sequence_count(self):
        with self._lock:
            return self._sequence_count

    def resetSequenceCount(self):
        with self._lock:
            self._active.clear()
            self._pending.clear()
            self._sequence_count = 0
            self._generation = object()
            self.stopping.clear()

    def canExecute(self):
        max_concurrent = gremlin.config.Configuration().max_concurrent_sequence
        if max_concurrent:
            # concurrency is enabled if > 0
            with self._lock:
                return self._sequence_count < max_concurrent
        # concurrency disabled - always succeeed
        return True

    def tryPushSequence(self):
        return self.reserveSequence() is not None

    def reserveSequence(self):
        """Atomically reserve an unmanaged slot."""
        max_concurrent = gremlin.config.Configuration().max_concurrent_sequence
        with self._lock:
            if self.stopping.is_set() or (max_concurrent and self._sequence_count >= max_concurrent):
                return None
            self._sequence_count += 1
            return self._generation

    def pushSequence(self):
        with self._lock:
            self._sequence_count += 1

    def popSequence(self, generation=None):
        with self._lock:
            if self._sequence_count and (generation is None or generation is self._generation):
                self._sequence_count -= 1

    def submit(self, owner, mode, runner, thread_name, restart):
        limit = gremlin.config.Configuration().max_concurrent_sequence
        with self._lock:
            if self.stopping.is_set():
                return None
            if mode is MacroExecutionMode.Concurrent and not restart and not self._pending and (
                limit and self._sequence_count >= limit
                and all(active.mode is MacroExecutionMode.Concurrent for active in self._active.values())
            ):
                return None
            request = self.Request(owner, mode, runner, thread_name, restart)
            self._pending.append(request)
            return request

    def cancel(self, request):
        with self._lock:
            if request in self._pending:
                self._pending.remove(request)

    def complete(self, request):
        with self._lock:
            if self._active.get(request.owner) is request:
                del self._active[request.owner]
                self._sequence_count -= 1

    def can_start(self, request):
        with self._lock:
            return not self.stopping.is_set() and self._active.get(request.owner) is request

    def _next_locked(self, limit):
        if self.stopping.is_set() or not self._pending:
            return None, ()

        first = self._pending[0]
        request = next((item for item in self._pending if item.mode is MacroExecutionMode.Preemptive), first)
        if request.mode is MacroExecutionMode.Preemptive and self._sequence_count:
            abort = tuple(active for active in self._active.values() if not active.preempted)
            for active in abort:
                active.preempted = True
            return None, abort

        if request.owner in self._active:
            return None, ()
        if request.mode is MacroExecutionMode.Sequential and self._sequence_count:
            return None, ()
        if request.mode is MacroExecutionMode.Concurrent and (
            (limit and self._sequence_count >= limit)
            or any(active.mode is not MacroExecutionMode.Concurrent for active in self._active.values())
        ):
            return None, ()

        self._pending.remove(request)
        self._active[request.owner] = request
        self._sequence_count += 1
        return request, ()

    def dispatch(self, submitted=None):
        """Start eligible requests or interrupt active runners and wait for their cleanup."""
        with self._lock:
            if self._dispatching:
                return
            self._dispatching = True
        error = None
        while True:
            limit = gremlin.config.Configuration().max_concurrent_sequence
            with self._lock:
                request, abort = self._next_locked(limit)
                if request is None and not abort:
                    self._dispatching = False
                    break
            for active in abort:
                active.owner._abort_registered_runner(active)
            if request is not None:
                try:
                    request.owner._launch_runner(request)
                except Exception as exc:
                    syslog.exception("SEQUENCE: unable to start a runner")
                    if request is submitted:
                        error = exc
        if error is not None:
            raise error


# instance
_global_sequence = GlobalSequence()


class StepOptions:
    """step options for each step"""

    def __init__(self):
        self.index = -1  # step index
        self.repeat_count = 2  # number of times the step should repeat
        self.mode = SequenceRepeatMode.Normal  # repeate mode
        self.repeat_min_delay = 250  # delay between repeat steps in ms
        self.repeat_max_delay = 250  # delay between repeat steps in ms
        self.autorelease_max_delay = 250  # delay for autorelease of each pulse in ms
        self.autorelease_min_delay = 250
        self.randomize_delay = False  # true if the interval between repeats is randomized
        self.randomize_autorelease_delay = False  # true if the autorelease delay is randomized

    def getCount(self) -> int:
        """gets the repeat count"""
        if self.mode == SequenceRepeatMode.Random:
            return random.randint(0, self.repeat_count)
        elif self.mode == SequenceRepeatMode.Normal:
            return 1
        return self.repeat_count

    def getDelay(self, default_delay_ms: int = 0) -> float:
        """gets the autorelease delay in seconds"""
        if self.mode == SequenceRepeatMode.Normal:
            return default_delay_ms / 1000

        if self.randomize_delay:
            return random.randint(self.repeat_min_delay, self.repeat_max_delay) / 1000
        return self.repeat_min_delay / 1000

    def getAutoreleaseDelay(self, default_delay_ms: int = 0) -> float:
        """gets the autorelease delay in seconds"""
        if self.mode == SequenceRepeatMode.Normal:
            return default_delay_ms / 1000

        if self.randomize_autorelease_delay:
            return random.randint(self.autorelease_min_delay, self.autorelease_max_delay) / 1000
        return self.autorelease_min_delay / 1000

    def to_xml(self):
        """saves to xml"""
        node = ElementTree.Element("step-option")
        node.set("index", safe_format(self.index, int))
        node.set("repeat-count", safe_format(self.repeat_count, int))
        node.set("mode", SequenceRepeatMode.toString(self.mode))
        node.set("repeat-min", safe_format(self.repeat_min_delay, int))
        node.set("repeat-max", safe_format(self.repeat_max_delay, int))
        node.set("autorelease-min", safe_format(self.autorelease_min_delay, int))
        node.set("autorelease-max", safe_format(self.autorelease_max_delay, int))
        node.set("randomize-delay", safe_format(self.randomize_delay, bool))
        node.set("randomize-autorelease", safe_format(self.randomize_autorelease_delay, bool))

        return node

    def from_xml(self, node):
        """reads xml"""
        if node.tag == "step-option":
            self.index = safe_read(node, "index", int, -1)
            self.repeat_count = safe_read(node, "repeat-count", int, 1)
            self.mode = SequenceRepeatMode.fromString(safe_read(node, "mode", str, "normal"))
            self.repeat_min_delay = safe_read(node, "repeat-min", int, 250)
            self.repeat_max_delay = safe_read(node, "repeat-max", int, 250)
            self.autorelease_min_delay = safe_read(node, "autorelease-min", int, 250)
            self.autorelease_max_delay = safe_read(node, "autorelease-max", int, 250)
            self.randomize_delay = safe_read(node, "randomize-delay", bool, False)
            self.randomize_autorelease_delay = safe_read(node, "randomize-autorelease", bool, False)


class StepOptionsWidget(QtWidgets.QWidget):
    """widget to manage step options"""

    def __init__(self, action_data: SequenceContainer, options: StepOptions, index: int, parent=None):
        super().__init__(parent)

        self.main_layout = QtWidgets.QVBoxLayout(self)

        self.options = options  # data block for the execution options
        self.action_data = action_data
        self.index = index

        modes = [
            ("No Repeat", SequenceRepeatMode.Normal),  # no repeat (default)
            ("Repeat (roundrobin)", SequenceRepeatMode.Loop),  # repeat fixed count
            ("Repeat (random)", SequenceRepeatMode.Random),  # random repeat
        ]

        margin = 0

        widgets = []
        for label, mode in modes:
            widget = QDataRadioButton(label=label, data=mode, value=mode == options.mode, callbackEx=self._handle_mode_changed)
            widgets.append(widget)

        self.repeat_mode_widget = getHContainer(widgets, "Repeat Mode:", widget_only=True)

        self.repeat_count_widget = QIntLineEdit(
            value=options.repeat_count,
            min_range=2,
            callback=self._handle_repeat_count_changed,
        )

        self.container_repeat_widget = getHContainer(self.repeat_count_widget, "Count:", widget_only=True)

        self.repeat_delay_min_widget = QDelayWidget(
            value=options.repeat_min_delay,
            callback=self._handle_repeat_delay_min_changed,
            show_shortcuts=False,
            label="Repeat delay (ms) Min:",
            tooltip="Minimum time between repetitions in milliseconds",
        )
        self.repeat_delay_max_widget = QDelayWidget(
            value=options.repeat_max_delay,
            callback=self._handle_repeat_delay_max_changed,
            show_shortcuts=False,
            label="Max:",
            tooltip="Maximum time between repetitions in milliseconds",
        )

        self.autorelease_delay_min_widget = QDelayWidget(
            value=options.autorelease_min_delay,
            callback=self._handle_autorelease_delay_min_changed,
            show_shortcuts=False,
            label="Autorelease delay (ms) Min:",
            tooltip="Minimum time betweeen a press and release for each repeat in milliseconds",
        )
        self.autorelease_delay_max_widget = QDelayWidget(
            value=options.autorelease_max_delay,
            callback=self._handle_autorelease_delay_max_changed,
            show_shortcuts=False,
            label="Max:",
            tooltip="Maximum time betweeen a press and release for each repeat in milliseconds",
        )

        self.randomize_delay_widget = QDataCheckbox(
            value=self.options.randomize_delay, label="Randomize", callback=self._handle_randomize_delay_changed
        )

        self.randomize_autorelease_delay_widget = QDataCheckbox(
            value=self.options.randomize_autorelease_delay, label="Randomize", callback=self._handle_randomize_autorelease_delay_changed
        )

        self.container_delay_widget = getHContainer(
            [
                self.randomize_delay_widget,
                "|",
                self.repeat_delay_min_widget,
                self.repeat_delay_max_widget,
            ],
            widget_only=True,
            left_margin=margin,
        )

        self.container_autorelease_delay_widget = getHContainer(
            [
                self.randomize_autorelease_delay_widget,
                "|",
                self.autorelease_delay_min_widget,
                self.autorelease_delay_max_widget,
            ],
            widget_only=True,
            left_margin=margin,
        )

        widgets = [
            self.repeat_mode_widget,
            self.container_repeat_widget,
        ]

        widget = getHContainer(widgets, widget_only=True)
        self.main_layout.addWidget(widget)

        self.main_layout.addWidget(self.container_delay_widget)
        self.main_layout.addWidget(self.container_autorelease_delay_widget)

        self._update_widgets()

    def _update_widgets(self):
        """updates widget setup based on options selected"""
        repeat_visible = False
        delay_visible = False
        repeat_max_visible = False
        auto_max_visible = False

        match self.options.mode:
            case SequenceRepeatMode.Normal:
                pass
            case SequenceRepeatMode.Loop:
                repeat_visible = True
                delay_visible = True
            case SequenceRepeatMode.Random:
                repeat_visible = True
                delay_visible = True

        self.container_repeat_widget.setVisible(repeat_visible)

        if self.options.randomize_delay:
            self.repeat_delay_min_widget.setLabel("Repeat delay (ms) Min:")
            repeat_max_visible = True
        else:
            self.repeat_delay_min_widget.setLabel("Repeat delay (ms):")

        if self.options.randomize_autorelease_delay:
            self.autorelease_delay_min_widget.setLabel("Autorelease delay (ms) Min:")
            auto_max_visible = True
        else:
            self.autorelease_delay_min_widget.setLabel("Autorelease delay (ms):")

        self.container_delay_widget.setVisible(delay_visible)
        self.container_autorelease_delay_widget.setVisible(delay_visible)
        self.repeat_delay_max_widget.setVisible(repeat_max_visible)
        self.autorelease_delay_max_widget.setVisible(auto_max_visible)

    @QtCore.Slot(int)
    def _handle_repeat_count_changed(self, value: int):
        self.options.repeat_count = value

    @QtCore.Slot()
    def _handle_mode_changed(self, widget, checked):
        if checked:
            self.options.mode = widget.data
            self._update_widgets()

    @QtCore.Slot(int)
    def _handle_repeat_delay_min_changed(self, value: int):
        self.options.repeat_min_delay = value

    @QtCore.Slot(int)
    def _handle_repeat_delay_max_changed(self, value: int):
        self.options.repeat_max_delay = value

    @QtCore.Slot(int)
    def _handle_autorelease_delay_min_changed(self, value: int):
        self.options.autorelease_min_delay = value

    @QtCore.Slot(int)
    def _handle_autorelease_delay_max_changed(self, value: int):
        self.options.autorelease_max_delay = value

    @QtCore.Slot(bool)
    def _handle_randomize_delay_changed(self, checked: bool):
        self.options.randomize_delay = checked
        self._update_widgets()

    @QtCore.Slot(bool)
    def _handle_randomize_autorelease_delay_changed(self, checked: bool):
        self.options.randomize_autorelease_delay = checked
        self._update_widgets()


class SequenceContainerWidget(AbstractContainerWidget):
    """Container which holds a sequence of actions."""

    def __init__(self, input_item: gremlin.input_item.AbstractInputItem, container: SequenceContainer, parent=None):
        """Creates a new instance.

        :param input_item the input item represented by this widget
        :param container:  the container represented by this widget
        :param parent:   the parent of this widget
        """
        super().__init__(input_item, container, parent)
        self.container = container
        self.input_item = input_item

    def _create(self, container):
        self.container: SequenceContainer = container
        self.input_item = self.container.input_item

    def _create_action_ui(self):
        """Creates the UI components."""
        if not Shiboken.isValid(self):
            return

        self._lock = threading.Lock()

        # list of step widgets in the UI
        self._widget_map = {}

        self.widget_layout = QtWidgets.QHBoxLayout()

        self._warning_widget = QWarningWidget()

        self.container.create_or_delete_virtual_button()
        self.action_selector = ActionSelector(self.container.get_input_type(), self.container.input_item)
        self.action_selector.inputItem = self.container.input_item
        self.action_selector.action_added.connect(self._add_step)
        self.action_selector.add_button.setText("Add Step")
        self.action_selector.action_paste.connect(self._paste_action)

        self.widget_layout.addWidget(self.action_selector)
        if gremlin.config.SEQUENCE_TEXT_ENABLED:
            import_text = QtWidgets.QPushButton("Import Text…")
            import_text.setToolTip("Load a sequence definition from text")
            import_text.clicked.connect(self._import_text)
            self.widget_layout.addWidget(import_text)

            export_text = QtWidgets.QPushButton("Export Text…")
            export_text.setToolTip("Show this sequence as text")
            export_text.clicked.connect(self._export_text)
            self.widget_layout.addWidget(export_text)

        self._trigger_widget = QExecuteWidget(
            self.container.exec_on_press,
            self.container.exec_on_release,
            press_callback=self._execute_on_press_changed,
            release_callback=self._execute_on_release_changed,
        )

        self.ignore_release_widget = QDataCheckbox(
            "Continue on trigger reset",
            callback=self._handle_ignore_release_change,
            value=self.container.ignore_release,
            tooltip="If enabled, the sequence will continue running when the trigger state changes.  When off, the sequence will stop when the input trigger state changes.  (normal behavior)",
        )

        modes = [
            ("Normal (run once)", SequenceMode.Normal),  # normal execution
            ("Toggle", SequenceMode.Toggle),  # toggle execution
            ("Loop (while pressed)", SequenceMode.Loop),  # loop mode - runs while the input is triggered
            ("Wiggle (random)", SequenceMode.Wiggle),  # wiggle execution
            ("Step", SequenceMode.Step),  # execute one step at a time on each trigger
        ]

        widgets = []
        for mode, data in modes:
            rb = QDataRadioButton(label=mode, data=data, value=self.container.mode == data, callbackEx=self._handle_mode_changed)
            widgets.append(rb)

        self._wiggle_count_enabled_widget = QDataCheckbox(
            "Random Step Count",
            callback=self._handle_wiggle_count_enabled_change,
            value=self.container.wiggle_count_enabled,
            tooltip="Enable the wiggle count mode to randomize how many steps execute per sequence trigger.",
        )

        widget = getHContainer(widgets, "Run pattern", widget_only=True)
        self.action_layout.addWidget(widget)

        scheduling = MacroExecutionModeWidget(self.container.execution_mode, kind="sequence")
        scheduling.mode_changed.connect(self._handle_execution_mode_changed)
        self.action_layout.addWidget(scheduling)
        self.auto_restart_widget = QDataCheckbox(
            "Auto-restart on retrigger",
            callback=self._handle_auto_restart_changed,
            value=self.container.auto_restart,
            tooltip="Stop an active Sequence and start it again on a new trigger. In Toggle mode the next trigger stops the Sequence.",
        )
        self.action_layout.addWidget(self.auto_restart_widget)

        # normal mode delay options

        self._normal_step_delay_widget = QDelayWidget(
            value=self.container.normal_exec_delay, callback=self._handle_normal_step_delay_change
        )

        self._normal_step_autorelease_delay = QDelayWidget(
            value=self.container.normal_autorelease_delay, callback=self._handle_autorelease_delay_change
        )

        g1 = getGridContainer(
            self._normal_step_delay_widget,
            "Step Interval Delay (ms):",
            tooltip="Time (ms) between steps.",
            widget_only=True,
        )

        g2 = getGridContainer(
            self._normal_step_autorelease_delay,
            "Step Autorelease delay (ms):",
            tooltip="Time (ms) between a press and release event sent to individual steps",
            widget_only=True,
        )

        widgets = [g1, g2]

        self.container_normal_options = getVContainer(widgets, widget_only=True)
        synchronize_grids(widgets)

        self.action_layout.addWidget(self.container_normal_options)

        # stepped mode options
        widgets = []

        self._stepped_exec_reset_widget = QDataCheckbox(
            "Reset step execution on profile start",
            callback=self._handle_step_reset_change,
            value=self.container.stepped_exec_reset,
            tooltip="If enabled, stepped execution will reset to the first step when the profile starts. Otherwise, it will continue from the last step and loop around.",
        )

        widgets.append(self._stepped_exec_reset_widget)
        self.container_stepped_options = getVContainer(widgets, widget_only=True)
        self.action_layout.addWidget(self.container_stepped_options)

        # wiggle mode options

        grids = []

        self._wiggle_step_delay_widget = QDelayWidget(
            value=self.container.wiggle_step_delay, callback=self._handle_wiggle_step_delay_change
        )

        grids.append(
            getGridContainer(
                self._wiggle_step_delay_widget,
                label="Step Interval Delay (ms):",
                tooltip="Time (ms) between wiggle steps. Set to 0 to disable.\nIf randomize delay is enabled, the interval will use the delay min/max values instead.",
                widget_only=True,
            )
        )

        self._wiggle_exec_delay_widget = QDelayWidget(
            value=self.container.wiggle_exec_delay, callback=self._handle_wiggle_exec_delay_change
        )

        grids.append(
            getGridContainer(
                self._wiggle_exec_delay_widget,
                label="Step Autorelease Delay (ms):",
                tooltip="Time (ms) between a press and release event sent to individual wiggle steps",
                widget_only=True,
            )
        )

        self._wiggle_count_min_widget = QIntLineEdit(
            min_range=1,
            max_range=1000,
            tooltip="Minimum number of steps to execute in wiggle mode. 0 to disable.<br>If set to 5, up to 5 wiggle steps will run and wiggle will stop after 5.",
            callback=self._handle_wiggle_count_min_change,
            value=self.container.wiggle_count_min,
        )

        self._wiggle_count_max_widget = QIntLineEdit(
            min_range=1,
            max_range=1000,
            tooltip="Max number of steps to execute in wiggle mode. 0 to disable.<br>If set to 5, up to 5 wiggle steps will run and wiggle will stop after 5.",
            callback=self._handle_wiggle_count_max_change,
            value=self.container.wiggle_count_max,
        )

        self._wiggle_min_delay_widget = QDelayWidget(
            5000, callback=self._handle_min_delay_change, invalid_callback=self._handle_min_invalid_value, validation_callback=self._handle_min_validation
        )

        grids.append(
            getGridContainer(
                self._wiggle_min_delay_widget,
                label="Min Delay (ms):",
                tooltip="Time (ms) between steps, lower bound",
                widget_only=True,
            )
        )

        self._wiggle_max_delay_widget = QDelayWidget(
            5000, callback=self._handle_max_delay_change, invalid_callback=self._handle_max_invalid_value, validation_callback=self._handle_max_validation
        )

        grids.append(
            getGridContainer(
                self._wiggle_max_delay_widget,
                label="Max Delay (ms):",
                tooltip="Time (ms) between steps, upper bound",
                widget_only=True,
            )
        )

        # set value separately to avoid trigger of validation callback
        self._wiggle_min_delay_widget.setValue(self.container.wiggle_min_delay, False)
        self._wiggle_max_delay_widget.setValue(self.container.wiggle_max_delay, False)

        self._wiggle_random_widget = QtWidgets.QCheckBox("Random Delay")
        self._wiggle_random_widget.setToolTip("When enabled, the delay between steps will be randomized betweeen min and max delays")
        self._wiggle_random_widget.setChecked(self.container.wiggle_random)
        self._wiggle_random_widget.clicked.connect(self._handle_wiggle_random_change)

        self._wiggle_steps_widget = QtWidgets.QCheckBox("Randomize Steps")
        self._wiggle_steps_widget.setToolTip("When enabled, steps will execute randomly like a pick list when in wiggle mode")
        self._wiggle_steps_widget.setChecked(self.container.wiggle_randomize_steps)
        self._wiggle_steps_widget.clicked.connect(self._handle_wiggle_random_steps_changed)

        self.container_wiggle_count_max_widget = getHContainer(self._wiggle_count_max_widget, "Max", widget_only=True)

        self.container_wiggle_count_widget = getHContainer(
            [
                "Wiggle Step Count Min: ",
                self._wiggle_count_min_widget,
                self.container_wiggle_count_max_widget,
            ],
            widget_only=True,
        )

        widgets = [self._wiggle_random_widget, self._wiggle_steps_widget, self._wiggle_count_enabled_widget]

        self.container_wiggle_options_widget = getHContainer(widgets, "Wiggle mode:", widget_only=True)
        self.action_layout.addWidget(self.container_wiggle_options_widget)

        widgets = []
        widgets.extend(grids)

        widgets.append(self.container_wiggle_count_widget)

        self.container_wiggle_options = getVContainer(widgets, widget_only=True)

        synchronize_grids(grids)

        self.action_layout.addWidget(self.container_wiggle_options)

        self.resume_widget = QDataCheckbox(
            "Resume at last step",
            value=self.container.resume_mode,
            tooltip="If enabled, the sequence will resume at the last step it stopped at.",
            callback=self._handle_resume_mode_change,
        )

        self.info_widget = QInfoBox(hide_key="sequence_container")

        widget = getHContainer([self.resume_widget], widget_only=True)
        self.action_layout.addWidget(widget)

        # sync option
        sync_modes = [SyncMode.Ignore, SyncMode.Input]
        sync_widget = QSyncModeWidget(
            mode=self.container.sync_mode, label="State on profile start:", callback=self._handle_sync_changed, sync_modes=sync_modes
        )

        self.action_layout.addWidget(sync_widget)

        self.action_layout.addWidget(self.info_widget)

        self.action_layout.addWidget(self._warning_widget)

        self.action_layout.addWidget(getHContainer([self._trigger_widget, (self.ignore_release_widget, 100)], widget_only=True))

        self.action_layout.addLayout(self.widget_layout)

        # holds the steps in the sequence container - one step = one action set
        self.action_set_widget = QtWidgets.QWidget()
        self.action_set_layout = QtWidgets.QVBoxLayout(self.action_set_widget)
        self.action_layout.addWidget(self.action_set_widget)

        self._update_action_sets()
        self._update_widgets()

    def _import_text(self):
        from gremlin.ui.sequence_text import import_sequence

        container = self.container
        input_item = container.input_item
        mapping = self.parentWidget()
        while mapping is not None and not isinstance(mapping, gremlin.input_item.InputItemMappingWidget):
            mapping = mapping.parentWidget()
        if mapping is None or mapping.input_item is not input_item or input_item.locked:
            return

        into_empty = not any(container.action_sets)

        def install(document):
            if (
                not Shiboken.isValid(mapping)
                or mapping.input_item is not input_item
                or input_item.locked
                or container not in input_item.containers
            ):
                return False
            encoded = ObjectEncoder(input_item, ElementTree.tostring(document), container.name, EncoderType.Container)
            return bool(mapping._paste_container(encoded, input_item.toExtraData(), replace_empty=container if into_empty else None))

        import_sequence(mapping, install, into_empty=into_empty)

    def _export_text(self):
        from gremlin.ui.sequence_text import export_sequence

        export_sequence(self, self.container)

    def _update_action_sets(self):
        """redraws action steps in the sequence - each step is an action set"""
        if not Shiboken.isValid(self):
            return
        gremlin.util.assert_ui_thread()

        # cleanup current action sets
        for widget in list(self._widget_map.values()):
            if not Shiboken.isValid(widget):
                continue
            try:
                widget.model.data_changed.disconnect(self.container_modified.emit)
            except (RuntimeError, TypeError):
                pass
            gremlin.util.delete_widget(widget)
        self._widget_map.clear()

        gremlin.util.clear_layout(self.action_set_layout)

        syslog.info("Updating action sets in sequence container")

        # Insert action widgets
        for index, action_set in enumerate(self.container.action_sets):
            # options widget

            options: StepOptions = self.container.getOptions(index)
            options_widget = StepOptionsWidget(self.container, options, index)

            # action set actions
            widget: ActionSetView = self._create_action_set_widget(
                action_set,
                f"Step {index + 1:d}",
                ContainerViewTypes.Action,
                interact_callback=self._handle_interaction,
                allowed_interactions=self.container.interaction_types,
                index=index,
                title_widgets=[options_widget],
            )
            self._widget_map[action_set] = widget
            self.action_set_layout.addWidget(widget)
            widget.redraw()
            widget.model.data_changed.connect(self.container_modified.emit)

    def _handle_sync_changed(self, mode):
        self.container.sync_mode = mode

    def _handle_execution_mode_changed(self, mode):
        self.container.execution_mode = mode
        self.container_modified.emit()

    def _handle_auto_restart_changed(self, checked):
        self.container.auto_restart = checked
        self.container_modified.emit()

    @QtCore.Slot(bool)
    def _execute_on_press_changed(self, checked: bool):
        self.container.exec_on_press = checked

    @QtCore.Slot(bool)
    def _execute_on_release_changed(self, checked: bool):
        self.container.exec_on_release = checked

    @QtCore.Slot(bool)
    def _handle_ignore_release_change(self, checked: bool):
        self.container.ignore_release = checked

    @QtCore.Slot(bool)
    def _handle_wiggle_mode_change(self, checked: bool):
        self.container.wiggle_mode = checked
        self._update_widgets()

    @QtCore.Slot(bool)
    def _handle_wiggle_random_change(self, checked: bool):
        self.container.wiggle_random = checked
        self._update_widgets()

    @QtCore.Slot(bool)
    def _handle_wiggle_random_steps_changed(self, checked: bool):
        self.container.wiggle_randomize_steps = checked

    def _handle_min_validation(self, value) -> bool:
        if value < 0:
            self.setWarning("Delay must be positive")
            return False
        if self.container.wiggle_random and value > self.container.wiggle_max_delay:
            self.setWarning("Minimnum delay must be less or equal to the maximum delay.")
            return False

        return True  # valid

    def _handle_max_validation(self, value) -> bool:
        if value < 0:
            self.setWarning("Delay must be positive")
            return False
        if self.container.wiggle_random and value < self.container.wiggle_min_delay:
            self.setWarning("Maximum delay must be greater or equal to the minimum delay.")
            return False

        return True  # valid

    @QtCore.Slot(bool)
    def _handle_mode_changed(self, widget, checked):
        mode = widget.data
        self.container.mode = mode
        self._update_widgets()

    @QtCore.Slot(bool)
    def wiggle_count_enabled(self, checked: bool):
        self.container.wiggle_count_enabled = checked
        self._update_widgets()

    @QtCore.Slot(int)
    def _handle_min_delay_change(self, value):
        # avoid re-entrant callbacks
        self.container.wiggle_min_delay = value
        self.setWarning()

    @QtCore.Slot(int)
    def _handle_max_delay_change(self, value):
        self.container.wiggle_max_delay = value
        self.setWarning()

    @QtCore.Slot(bool)
    def _handle_resume_mode_change(self, value):
        self.container.resume_mode = value
        self.setWarning()

    @QtCore.Slot()
    def _handle_min_invalid_value(self):
        self.setWarning("Invalid min delay value")

    @QtCore.Slot()
    def _handle_max_invalid_value(self):
        self.setWarning("Invalid max delay value")

    @QtCore.Slot(bool)
    def _handle_wiggle_count_enabled_change(self, checked: bool):
        self.container.wiggle_count_enabled = checked
        self._update_widgets()

    @QtCore.Slot(int)
    def _handle_wiggle_exec_delay_change(self, value):
        self.container.wiggle_exec_delay = value

    @QtCore.Slot(int)
    def _handle_normal_step_delay_change(self, value):
        self.container.normal_exec_delay = value

    @QtCore.Slot(int)
    def _handle_wiggle_step_delay_change(self, value):
        self.container.wiggle_step_delay = value

    @QtCore.Slot(bool)
    def _handle_step_reset_change(self, checked: bool):
        self.container.stepped_exec_reset = checked

    @QtCore.Slot(int)
    def _handle_normal_exec_delay_change(self, value):
        self.container.normal_exec_delay = value

    @QtCore.Slot(int)
    def _handle_autorelease_delay_change(self, value):
        self.container.normal_autorelease_delay = value

    @QtCore.Slot(int)
    def _handle_wiggle_count_min_change(self, value):
        max_value = self.container.wiggle_count_max
        min_value = self._wiggle_count_max_widget.minimum()

        if value > max_value:
            # bump max
            self._update_count_widget(self._wiggle_count_max_widget, min_value=value, value=value)
            self.container.wiggle_count_max = value

        elif min_value > value:
            self._update_count_widget(self._wiggle_count_max_widget, min_value=value)

        self.container.wiggle_count_min = value
        self._update_widgets()

    @QtCore.Slot(int)
    def _handle_wiggle_count_max_change(self, value):
        min_value = self.container.wiggle_count_min
        if value < min_value:
            value = min_value
            self._update_count_widget(self._wiggle_count_max_widget, min_value=value, value=value)
        self.container.wiggle_count_max = value

    def _update_count_widget(self, widget, value=None, min_value=None, max_value=None):
        if Shiboken.is_valid(widget):
            with QtCore.QSignalBlocker(widget):
                if max_value is not None:
                    widget.setMaximum(max_value)
                if min_value is not None:
                    widget.setMinimum(min_value)
                if value is not None:
                    widget.setValue(value)

    def _update_widgets(self):
        mode = self.container.mode
        wiggle_enabled = mode == SequenceMode.Wiggle
        stepped_enabled = mode == SequenceMode.Step
        normal_enabled = mode == SequenceMode.Normal
        resume_enabled = mode != SequenceMode.Normal and mode != SequenceMode.Step

        ignore_enabled = mode in (SequenceMode.Normal, SequenceMode.Wiggle)
        self.ignore_release_widget.setVisible(ignore_enabled)
        self.auto_restart_widget.setEnabled(mode != SequenceMode.Toggle)

        self._wiggle_min_delay_widget.setVisible(wiggle_enabled)

        self.container_normal_options.setVisible(normal_enabled)

        self.container_wiggle_options.setVisible(wiggle_enabled)

        self.container_wiggle_options_widget.setVisible(wiggle_enabled)

        self.container_wiggle_options.setVisible(wiggle_enabled)

        max_enabled = wiggle_enabled and self.container.wiggle_random
        self._wiggle_max_delay_widget.setVisible(max_enabled)

        if wiggle_enabled:
            self._wiggle_random_widget.setVisible(wiggle_enabled)
            self._wiggle_steps_widget.setVisible(wiggle_enabled)
            self._wiggle_exec_delay_widget.setVisible(wiggle_enabled)
            count_enabled = self.container.wiggle_count_enabled
            self.container_wiggle_count_widget.setVisible(count_enabled)
            self.container_wiggle_count_max_widget.setVisible(count_enabled)

        self.resume_widget.setVisible(resume_enabled)  # resume can only be used in a loop mode - so wiggle or toggle
        self.container_stepped_options.setVisible(stepped_enabled)

        visible = bool(self._warning_widget.text())
        self._warning_widget.setVisible(visible)

        # info box based on modes
        match self.container.mode:
            case SequenceMode.Wiggle:
                msg = """The sequence will randomly loop while the input is triggered.
<br>In wiggle mode, the timing between steps, how long each step runs and the order of the steps can be randomly generated based on the options selected."""
            case SequenceMode.Toggle:
                msg = "The sequence will loop.  The first trigger with enable the sequence.  It will run continuously in a loop until the second trigger is received."
            case SequenceMode.Loop:
                msg = "The sequence will loop while the input is triggered."
            case SequenceMode.Normal:
                msg = (
                    "The sequence will run once when the input is triggered.<br>If the sequence is triggered while it's still running, the trigger is ignored."
                )
            case SequenceMode.Step:
                msg = "The sequence will execute one step at a time on each trigger."

        if resume_enabled and self.container.resume_mode:
            if msg:
                msg += "<br>"
            msg += "Resume mode is enabled: the next sequence activation will continue at the step where it last stopped."

        self.info_widget.setText(msg)

    def setWarning(self, text=None):
        """sets warning display - send None to clear / hide"""
        visible = bool(text)
        self._warning_widget.setText(text)
        self._warning_widget.setVisible(visible)

    def _create_condition_ui(self):
        if self.container.action_sets:
            for i, action in enumerate(self.container.action_sets):
                widget = self._create_action_set_widget(self.container.action_sets[i], f"Step {i:d}", ContainerViewTypes.Conditions)
                self.activation_condition_layout.addWidget(widget)
                widget.redraw()
                widget.model.data_changed.connect(self.container_modified.emit)

    def _add_step(self, action_name: str | None = None):
        """Adds a new step to the sequence container. A step is an action set.

        :param action_name: the name of the action to add to the new step, if any
        """
        assert isinstance(action_name, str), "Action name must be a string and provided"
        action_set = gremlin.input_item.ActionSet()
        self.container.action_sets.pushSuspend()
        self.container.add_action_set(action_set)
        if action_name:
            self._add_action(action_name, action_set)
        self.container.action_sets.popSuspend()
        self._update_action_sets()

    def _remove_step(self, index: int):
        """Removes a step from the sequence container.

        :param index: the index of the step to remove
        """
        assert isinstance(index, int) and index >= 0, "Index must be an integer greater than or equal to 0"
        if self.container.action_sets.itemAt(index) is None:
            raise IndexError(f"No action set found at index {index}")
        self.container.remove_action_set(index)
        self._update_action_sets()

    def _add_action(self, action_name: str, action_set: gremlin.input_item.ActionSet):
        """Adds a new action to the container.

        :param action_name: the name of the action to add
        :param action_set: the action set to which the action should be added
        """
        assert isinstance(action_name, str), "Action name must be a string"
        assert isinstance(action_set, gremlin.input_item.ActionSet), "Invalid action set"
        plugin_manager = gremlin.plugin_manager.ActionPlugins()
        action_item = plugin_manager.get_class(action_name)(self.container)
        action_set.add_action(action_item)

    def _remove_action(self, action: AbstractAction, delete=True):
        """Removes an action from the specified action set.

        :param action: the action to remove
        :param delete: if true, deletes the action from the profile
        """
        assert isinstance(action, AbstractAction), "Invalid action"
        action_set = action.parent
        if action_set is None:
            raise ValueError("Action item does not belong to any action set")
        action_set.remove_action(action, delete=delete)

    def _paste_action(self, action, container=None):
        """pastes an action"""

        plugin_manager = gremlin.plugin_manager.ActionPlugins()
        action_item = plugin_manager.duplicate_for_paste(action, self.container)
        if action_item is None:
            return
        self.container.add_action(action_item)
        self.container_modified.emit()

    def _handle_interaction(self, interaction: Interactions, index: int, widget: ActionSetView):
        """Handles interaction icons being pressed on the individual actions."""
        if index == -1:
            syslog.warning("Unable to find widget specified for interaction, not doing anything.")
            return

        action_sets = self.container.action_sets
        last_index = len(action_sets) - 1

        match interaction:
            case Interactions.Up:
                if index > 0:
                    action_sets.swap(index, index - 1)
            case Interactions.Down:
                if index < last_index:
                    action_sets.swap(index, index + 1)
            case Interactions.Top:
                if index > 0:
                    action_sets.swap(index, 0)
            case Interactions.Bottom:
                if index < last_index:
                    action_sets.swap(index, last_index)
            case Interactions.Delete:
                if 0 <= index <= last_index:
                    action_sets.removeAt(index)
            case _:
                return

        if Shiboken.isValid(self):
            self.container_modified.emit()
        self._update_action_sets()

    def _get_window_title(self):
        """Returns the title to use for this container.

        :return title to use for the container
        """
        return f"Sequence: {' -> '.join([', '.join([a.name for a in actions]) for actions in self.container.action_sets])}"


class SequenceContainerFunctor(gremlin.base_profile.AbstractSelfTriggerFunctor):
    def __init__(self, container: SequenceContainer, parent=None):
        super().__init__(container, parent)

        self.container = container

        # Determine if we need to switch the action index after a press or
        # release event. Only for container conditions this is necessary to
        # ensure proper cycling.
        self.switch_on_press = False
        for cond in container.activation_condition.conditions:
            if isinstance(cond, gremlin.input_item.BaseInputActionCondition):
                if cond.comparison == "press":
                    self.switch_on_press = True

        config = gremlin.config.Configuration()
        self._verbose = config.verbose_mode_container or config.verbose_mode_sequence
        self._verbose_extra = self._verbose and config.verbose_mode_extra
        # self._verbose = True

        self._hook_mode_change = False
        if not hasattr(self.action_data, "_thread"):
            self.action_data._thread = None
            self.action_data._is_running = False
        self._started = False
        self._profile_stopped = False
        self._activation = object()
        if self._verbose:
            syslog.info("SEQUENCE: initialized")

        self._current_step = None  # tracks the next step to execute
        self._runner_lock = threading.RLock()
        self._stop_event = threading.Event()
        self._runner_activation = self._activation
        self._runner_request = None
        self._pending_request = None
        self._runner_start_step = (None, None)

    def _can_dispatch_step(self):
        return not (_global_sequence.stopping.is_set() or self._profile_stopped) and self._runner_activation is self._activation

    def _start_runner(self, runner, thread_name: str):
        gs = _global_sequence
        with self._runner_lock:
            if self._profile_stopped or self._pending_request is not None:
                return
            restart = self._runner_request is not None
            if restart and not self.container.auto_restart:
                return
            request = gs.submit(self, self.container.execution_mode, runner, thread_name, restart)
            if request is None:
                return
            self._pending_request = request
            if restart:
                self.action_data._is_running = False
                self._stop_event.set()
        gs.dispatch(request)

    def _launch_runner(self, request):
        gs = _global_sequence
        with self._runner_lock:
            if self._pending_request is not request:
                gs.complete(request)
                return
            self._pending_request = None
            if self._profile_stopped or not gs.can_start(request):
                gs.complete(request)
                return
            if request.restart:
                if self.container.mode == SequenceMode.Step:
                    self._current_step, self.action_data.last_step = self._runner_start_step
                else:
                    self.action_data.last_step = None
            self._runner_start_step = self._current_step, self.action_data.last_step
            self._stop_event.clear()
            self._runner_activation = self._activation
            self._runner_request = request
            self.action_data._is_running = True
            try:
                thread = threading.Thread(target=self._run_runner, args=(request.runner, request), name=request.thread_name)
                self.action_data._thread = thread
                thread.start()
            except BaseException:
                self.action_data._thread = None
                self.action_data._is_running = False
                self._stop_event.set()
                self._runner_request = None
                gs.complete(request)
                raise

            if self._verbose:
                syslog.info(f"SEQUENCE: start sequence runner: concurrency: [{gs.sequence_count}]")

    def _run_runner(self, runner, request=None):
        try:
            if request is None or (
                self.action_data._is_running and self._can_dispatch_step() and _global_sequence.can_start(request)
            ):
                runner()
        finally:
            with self._runner_lock:
                if self.action_data._thread is threading.current_thread():
                    self.action_data._thread = None
                    self.action_data._is_running = False
                    self._runner_request = None
                    self._stop_event.set()
                if request is None:
                    _global_sequence.popSequence()
                else:
                    _global_sequence.complete(request)
            _global_sequence.dispatch()

    def _abort_registered_runner(self, request):
        with self._runner_lock:
            if self._pending_request is request:
                self._pending_request = None
            if self._runner_request is request:
                self.action_data._is_running = False
                self._stop_event.set()

    def _has_runner(self):
        with self._runner_lock:
            return self._pending_request is not None or self._runner_request is not None or self.action_data._is_running

    def _stop_runner(self, *, wait=True):
        with self._runner_lock:
            if self._pending_request is not None:
                _global_sequence.cancel(self._pending_request)
                self._pending_request = None
            thread = self.action_data._thread
            self.action_data._is_running = False
            self._stop_event.set()

        _global_sequence.dispatch()
        if not wait or thread is None or thread is threading.current_thread():
            return

        gremlin.util.safeJoin(thread)
        with self._runner_lock:
            if not thread.is_alive() and self.action_data._thread is thread:
                self.action_data._thread = None

    def profile_start(self):
        if self._verbose:
            syslog.info("SEQUENCE: profile start")
        self._stop_runner(wait=False)
        self._activation = object()
        self._profile_stopped = False

        config = gremlin.config.Configuration()
        self._verbose = config.verbose_mode_container or config.verbose_mode_sequence
        self._verbose_extra = self._verbose and config.verbose_mode_extra

        # stepped mode current step
        if self.container.stepped_exec_reset:
            self._current_step = None

        if not config.mode_change_aborts_sequence:
            # only hook if mode change while running a sequence is not allowed
            self._hook_mode_change = True
            eh = gremlin.event_handler.EventHandler()
            eh.registerModeChangeHook(self.id, self._mode_change_allowed_callback)

    def profile_started(self):
        # sync input
        if self._started:
            return
        self._started = True
        super().profile_started()
        device_guid = self.action_data.hardware_device_guid
        input_id = self.action_data.hardware_input_id
        input_type = self.action_data.get_input_type()
        match self.action_data.sync_mode:
            case SyncMode.Input:
                match input_type:
                    case InputType.JoystickHat:
                        pass
                    case InputType.JoystickAxis:
                        pass
                    case InputType.JoystickButton:
                        # sync and invert as needed
                        is_pressed = gremlin.joystick_handling.get_button(device_guid, input_id)

                        # construct the input event to sync
                        event = gremlin.event_handler.Event(
                            event_type=input_type,
                            identifier=input_id,
                            value=is_pressed,
                            is_pressed=is_pressed,
                            device_guid=device_guid,
                        )

                        if self._verbose:
                            syslog.info(f"SEQUENCE: auto trigger due to input sync: pressed: [{is_pressed}]")
                        self.process_event(event, is_pressed)

    def _mode_change_allowed_callback(self, id: str) -> bool:
        if id == self.id:
            # ours
            result = not self.action_data._is_running
            # syslog.info(f"MODE CHANGE CHECK: sequence: [{self.id}] mode change allowed: [{result}]")
            return result  # false if sequence is running
        return True  # allowed

    def profile_stopping(self):
        with self._runner_lock:
            self._profile_stopped = True
            self._valid = False
        self._stop_runner(wait=False)

    def profile_stop(self):
        self.profile_stopping()

        if self._hook_mode_change:
            eh = gremlin.event_handler.EventHandler()
            eh.unregisterModeChangeHook(self.id)
            self._hook_mode_change = False

        self._started = False

    def profile_mode_changed(self, mode: str):
        """called when the runtime mode changes"""

        # kill any executing timers on mode change
        if gremlin.config.Configuration().macro_mode_affinity:
            if self._has_runner():
                if self._verbose:
                    syslog.info("SEQUENCE: affinity: stop sequence runner due to mode change")
                self._stop_runner()

        # reset
        self.action_data.last_step = None

    def start_wiggle(self):
        """starts the wiggle process"""
        self._start_runner(self._wiggle_runner, "wiggle runner")

    def stop_wiggle(self):
        """stops the wiggle process"""
        if self.action_data._is_running and self._verbose:
            syslog.info("SEQUENCE: stop wiggle sequence runner")
        self._stop_runner()

    def start_normal(self):
        """starts the normal process"""
        self._start_runner(self._normal_runner, "sequence runner")

    def stop_normal(self):
        """stops the normal process"""
        if self.action_data._is_running and self._verbose:
            syslog.info("SEQUENCE: normal mode: stop sequence runner")
        self._stop_runner()

    def start_stepped(self):
        """starts the stepped process"""
        self._start_runner(self._stepped_runner, "sequence runner")

    def stop_stepped(self):
        """stops the stepped process"""
        if self.action_data._is_running and self._verbose:
            syslog.info("SEQUENCE: stepped mode: stop sequence runner")
        self._stop_runner()

    def process_event(self, event: gremlin.event_handler.Event, value: bool | gremlin.actions.Value, extra_data: dict | None = None) -> bool:
        if not self.valid:
            return False

        is_pressed = event.is_pressed
        mode = self.action_data.mode

        verbose = self._verbose

        if verbose:
            profile_mode = gremlin.shared_state.current_mode
            if self.action_data.comment:
                syslog.info(f"SEQUENCE EVENT: sequence {self.action_data.comment}")

        trigger = (is_pressed and self.container.exec_on_press) or (not is_pressed and self.container.exec_on_release)

        is_pressed = trigger
        is_running = self._has_runner()
        restart = is_pressed and self.container.auto_restart
        if is_running and not restart and self.action_data.ignore_release and mode in (SequenceMode.Normal, SequenceMode.Wiggle):
            if verbose:
                syslog.info("SEQUENCE EVENT: ignoring trigger state change while sequence is running")
            return True

        match mode:
            case SequenceMode.Wiggle:
                # wiggle mode runner
                if is_pressed and (not is_running or restart):
                    # run sequence in wiggle mode
                    if verbose:
                        syslog.info(f"SEQUENCE EVENT: wiggle mode: start - profile mode: {profile_mode}")
                    self.start_wiggle()

                elif not is_pressed and is_running:
                    # stop wiggle mode
                    if verbose:
                        syslog.info(f"SEQUENCE EVENT: wiggle mode: stop - profile mode: {profile_mode}")
                    self.stop_wiggle()
            case SequenceMode.Toggle:
                # toggle mode acts as a switch on the input trigger - first press = turn on, second press = turn off
                if is_pressed:
                    if is_running:
                        # stop loop
                        if verbose:
                            syslog.info(f"SEQUENCE EVENT: toggle mode: stop - profile mode: {profile_mode}")
                        self.stop_normal()
                    else:
                        # start loop
                        if verbose:
                            syslog.info(f"SEQUENCE EVENT: toggle mode: start - profile mode: {profile_mode}")
                        self.start_normal()
            case SequenceMode.Loop:
                # loop mode is on while the input is pressed, off when released
                if is_pressed and (not is_running or restart):
                    # run sequence in wiggle mode
                    if verbose:
                        syslog.info(f"SEQUENCE EVENT: loop mode: start - profile mode: {profile_mode}")
                    self.start_normal()

                elif not is_pressed and is_running:
                    # stop wiggle mode
                    if verbose:
                        syslog.info(f"SEQUENCE EVENT: loop mode: stop - profile mode: {profile_mode}")
                    self.stop_normal()

            case SequenceMode.Normal:
                # regular mode - run while pressed
                if is_pressed:
                    if not is_running or restart:
                        # start sequence
                        if verbose:
                            syslog.info(f"SEQUENCE EVENT: normal mode: start - profile mode: {profile_mode}")
                        self.start_normal()
                    else:
                        if verbose:
                            syslog.info(f"SEQUENCE EVENT: normal mode: start ignored because prior sequence is still running  - profile mode: {profile_mode}")
                else:
                    if verbose:
                        syslog.info(f"SEQUENCE EVENT: normal mode: stop - profile mode: {profile_mode}")
                    self.stop_normal()

            case SequenceMode.Step:
                # step mode executes one step per trigger
                if is_pressed:
                    if verbose:
                        syslog.info(f"SEQUENCE EVENT: step mode: next step - profile mode: {profile_mode}")
                    self.start_stepped()
                else:
                    self.stop_stepped()

        return True

    def _normal_runner(self):

        event_press = gremlin.event_handler.Event(InputType.JoystickButton, 1, device_guid=gremlin.shared_state.fake_tab_guid, is_pressed=True)

        event_release = event_press.fake_button(False, True)

        nodes = self.action_set_nodes
        execute_node = self._ec.execute_node
        verbose = self._verbose
        verbose_extra = self._verbose_extra

        # no resume mode if running once
        resume = self.action_data.mode != SequenceMode.Normal and self.action_data.resume_mode

        if verbose:
            syslog.info(f"SEQUENCE: normal mode: normal runner start [{self.id}] {self.action_data.mode} mode - runner start - resume mode: {resume}")

        if not nodes:
            # nothing to run
            self.action_data._is_running = False
            if verbose:
                syslog.info("SEQUENCE: normal mode: normal runner: no steps found to run")
            return
        index = None
        if resume:
            if verbose:
                syslog.info(f"Resume at step: {self.action_data.last_step}")
            index = self.action_data.last_step

        if index is None:
            # start at the top
            index = 0
        count = len(nodes)
        if not 0 <= index < count:
            index = 0

        exec_delay_ms = self.container.normal_exec_delay
        exec_delay_s = exec_delay_ms / 1000
        autorelease_delay_ms = self.container.normal_autorelease_delay

        while self.action_data._is_running:
            node = nodes[index]
            options: StepOptions = self.action_data.getOptions(index)  # execution options for the step

            repeat_count = options.getCount()  # number of times to repeate
            if verbose:
                syslog.info(f"\tstep [{index}] exec start - repeat count: {repeat_count}")

            for repeat_index in range(repeat_count):
                if not self.action_data._is_running:
                    break
                if verbose:
                    syslog.info(f"\t\tTrigger press {index}/{repeat_index}")
                if self._can_dispatch_step():
                    execute_node(node, event_press, gremlin.actions.Value(True), None)  # issue press
                # autorelease delay computation
                delay = options.getAutoreleaseDelay(autorelease_delay_ms)
                if delay > 0:
                    if verbose:
                        syslog.info(f"\t\tstep autorelease delay: {delay:03f}")
                    self._wait(delay)

                if verbose:
                    syslog.info(f"\t\tTrigger release {index}/{repeat_index}")
                if self._can_dispatch_step():
                    execute_node(node, event_release, gremlin.actions.Value(False), None)  # issue release

                if not self.action_data._is_running:
                    break
                if repeat_index < repeat_count - 1:
                    # interval between repeat delay computation
                    delay = options.getDelay(exec_delay_ms)
                    if delay > 0:
                        if verbose:
                            syslog.info(f"\t\tstep repeat interval delay: {delay:03f}")
                        self._wait(delay)
                        if not self.action_data._is_running:
                            break

            # next node to run
            index += 1
            if index == count:
                if self.action_data.mode == SequenceMode.Normal:
                    self.action_data._is_running = False
                    if verbose:
                        syslog.info("SEQUENCE: normal mode stop: reached end of sequence")
                    break  # only run once
                # loop
                index = 0
                if verbose_extra:
                    syslog.info("\tlooping sequence")

            # next step index
            self.action_data.last_step = index
            if exec_delay_ms > 0:
                if verbose:
                    syslog.info(f"\tstep interval delay: {exec_delay_s:03f}")
                self._wait(exec_delay_s)

            if verbose:
                syslog.info("\tloop sequence")

            time.sleep(0)  # free up resources for other things to run

            # ---------------------- end of runner loop

        # send special end of sequence event to steps so they can stop whatever they are doing
        extra_data = {"sequence_end": True}
        for node in nodes:
            if self._can_dispatch_step():
                execute_node(node, event_release, gremlin.actions.Value(False), extra_data)  # issue release for end of sequence

        if verbose:
            syslog.info(f"SEQUENCE: normal runner: exiting runner {self.id}")
        self.action_data._is_running = False

    def _stepped_runner(self):
        """step mode runner thread"""
        if not self.action_data._is_running:
            return
        event_press = gremlin.event_handler.Event(InputType.JoystickButton, 1, device_guid=gremlin.shared_state.fake_tab_guid, is_pressed=True)

        event_release = event_press.fake_button(False, True)

        nodes = self.action_set_nodes
        execute_node = self._ec.execute_node
        verbose = self._verbose

        # no resume mode if running once
        resume = self.action_data.resume_mode

        if verbose:
            syslog.info(f"SEQUENCE STEPPED: [{self.id}] {self.action_data.mode} mode - runner start - resume mode: {resume}")

        if not nodes:
            # nothing to run
            if verbose:
                syslog.info("SEQUENCE STEPPED: Trigger Functor: nothing to run")
            return

        index = self._current_step
        if resume:
            if verbose:
                syslog.info(f"Resume at step: {self.action_data.last_step}")
            index = self.action_data.last_step

        if index is None:
            # start at the top
            index = 0
        count = len(nodes)
        if not 0 <= index < count:
            index = 0

        exec_delay_ms = self.container.normal_exec_delay
        autorelease_delay_ms = self.container.normal_autorelease_delay

        node = nodes[index]
        options: StepOptions = self.action_data.getOptions(index)  # execution options for the step

        repeat_count = options.getCount()  # number of times to repeat
        if verbose:
            syslog.info(f"\tstep [{index}] exec start - repeat count: {repeat_count}")

        for repeat_index in range(repeat_count):
            if not self.action_data._is_running:
                break
            if verbose:
                syslog.info(f"\t\tTrigger press {index}/{repeat_index}")
            if self._can_dispatch_step():
                execute_node(node, event_press, gremlin.actions.Value(True), None)  # issue press
            # autorelease delay computation
            delay = options.getAutoreleaseDelay(autorelease_delay_ms)
            if delay > 0:
                if verbose:
                    syslog.info(f"\t\tstep autorelease delay: {delay:03f}")
                self._wait(delay)

            if verbose:
                syslog.info(f"\t\tTrigger release {index}/{repeat_index}")
            if self._can_dispatch_step():
                execute_node(node, event_release, gremlin.actions.Value(False), None)  # issue release

            if not self.action_data._is_running:
                break

            if repeat_index < repeat_count - 1:
                # interval between repeat delay computation
                delay = options.getDelay(exec_delay_ms)
                if delay > 0:
                    if verbose:
                        syslog.info(f"\t\tstep repeat interval delay: {delay:03f}")
                    self._wait(delay)
                    if not self.action_data._is_running:
                        break

            time.sleep(0)  # free up resources for other things to run

        # next node to run
        index += 1

        self.action_data.last_step = index
        self._current_step = index

        if verbose:
            syslog.info(f"SEQUENCE STEPPED STOP: {self.id}")

    def _wiggle_runner(self):
        """wiggle mode runner thread"""
        event_press = gremlin.event_handler.Event(InputType.JoystickButton, 1, device_guid=gremlin.shared_state.fake_tab_guid, is_pressed=True)

        event_release = event_press.fake_button(False, True)

        nodes = self.action_set_nodes
        execute_node = self._ec.execute_node
        verbose = self._verbose
        verbose_extra = self._verbose_extra
        count_enabled = self.action_data.wiggle_count_enabled

        min_step_count = self.action_data.wiggle_count_min
        max_step_count = self.action_data.wiggle_count_max

        if count_enabled:
            if min_step_count == max_step_count:
                max_count = min_step_count
            else:
                max_count = random.randrange(min_step_count, max_step_count) if count_enabled else 0
        else:
            max_count = 0

        step_count = 0

        if not nodes:
            # nothing to run
            self.action_data._is_running = False
            if verbose:
                syslog.info("SEQUENCE: wiggle runner: nothing to wiggle")
            return
        index = None
        if self.action_data.resume_mode:
            if verbose:
                syslog.info(f"Resume at step: {self.action_data.last_step}")
            index = self.action_data.last_step

        if index is None:
            # start at the top
            index = 0
        count = len(nodes)
        if not 0 <= index < count:
            index = 0

        min_delay = self.container.wiggle_min_delay
        max_delay = self.container.wiggle_max_delay

        wiggle_random = self.container.wiggle_random and min_delay != max_delay
        wiggle_steps = self.container.wiggle_randomize_steps
        exec_delay_ms = self.container.wiggle_exec_delay
        step_delay_ms = self.container.wiggle_step_delay
        step_delay_s = step_delay_ms / 1000
        if verbose:
            syslog.info(f"SEQUENCE RUNNER: (wiggle) starting wiggle with  min delay: [{min_delay}] max delay: [{max_delay}] random mode: [{wiggle_random}]")
            if max_count:
                if verbose:
                    syslog.info(f"SEQUENCE RUNNER: (wiggle) max step count [{max_count}]")

        if wiggle_steps:
            # pick a step at random
            index = random.randrange(0, count)
            if verbose:
                syslog.info(f"SEQUENCE RUNNER: (wiggle) randomize step: pick random next step: [{index}]")

        while self.action_data._is_running:
            if verbose:
                syslog.info(f"SEQUENCE RUNNER: (wiggle) - execute step index: [{index}]")
            node = nodes[index]
            options: StepOptions = self.action_data.getOptions(index)  # execution options for the step

            # handle single step repeats
            repeat_count = options.getCount()  # number of times to repeat
            for repeat_index in range(repeat_count):
                if not self.action_data._is_running:
                    break
                if verbose:
                    syslog.info(f"SEQUENCE RUNNER: (wiggle) Trigger Functor: loop [{repeat_index}] executes step [{index}] node: [{node.id}]")
                if self._can_dispatch_step():
                    execute_node(node, event_press, gremlin.actions.Value(True), None)  # issue press
                # autorelease delay
                delay = options.getAutoreleaseDelay(exec_delay_ms)
                if delay > 0:
                    self._wait(delay)
                if self._can_dispatch_step():
                    execute_node(node, event_release, gremlin.actions.Value(False), None)  # issue release

                # delay between steps
                if not self.action_data._is_running:
                    break
                if repeat_index < repeat_count - 1:
                    delay = options.getDelay(exec_delay_ms)
                    if verbose_extra:
                        syslog.info(f"step repeat interval delay [{delay}]")
                    if delay > 0:
                        self._wait(delay)
                        if not self.action_data._is_running:
                            break
                time.sleep(0)  # free up resources for other things to run

            if not self.action_data._is_running:
                break

            # handle delay between steps
            delay = random.randrange(min_delay, max_delay) / 1000 if wiggle_random else step_delay_s

            if delay > 0:
                if verbose:
                    syslog.info(f"SEQUENCE RUNNER: (wiggle) step interval delay (s) [{delay:0.3f}]")
                self._wait(delay)
                if not self.action_data._is_running:
                    break

            # next node to run
            if wiggle_steps:
                index = random.randrange(0, count)  # pick the next random step
                if verbose:
                    syslog.info(f"SEQUENCE RUNNER: (wiggle) randomize step: pick random next step: [{index}]")
            else:
                index += 1
                if index == count:
                    # loop
                    index = 0
                if verbose:
                    syslog.info(f"SEQUENCE RUNNER: (wiggle) - next step [{index}]")
            self.action_data.last_step = index

            if max_count:
                # abort after the step count reached if requested
                step_count += 1
                if step_count >= max_count:
                    if verbose:
                        syslog.info(f"SEQUENCE: wiggle runner: max step count reached ({step_count})")
                    self.action_data._is_running = False
                    break

            time.sleep(0)  # free up resources for other things to run

        if verbose:
            syslog.info(f"SEQUENCE: wiggle runner: exiting runner {self.id}")
        self.action_data._is_running = False

    def _wait(self, delay: float):
        """Interrupt long waits and finish short delays against a monotonic clock."""
        if delay <= 0 or not self.action_data._is_running:
            return
        deadline = time.monotonic() + delay
        # Windows event timeouts can round up by a scheduler tick. Leave a
        # short tail for Python's higher resolution sleep, with bounded stops.
        if delay > 0.02:
            self._stop_event.wait(delay - 0.02)
        while self.action_data._is_running:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                break
            time.sleep(min(remaining, 0.01))


class SequenceContainer(AbstractContainer):
    """Represents a container which holds sequential actions.

    The actions will trigger one after the other with subsequent activations.

    """

    name = "Sequence"
    tag = "sequence"
    hint = """This container runs all actions sequentially like a macro.
Unlike a macro, any action suitable for the input can be used."""

    # override default allowed inputs here
    input_types: ClassVar[list[InputType]] = [
        InputType.JoystickButton,
        InputType.JoystickHat,
    ]

    interaction_types: ClassVar[list[Interactions]] = [Interactions.Up, Interactions.Down, Interactions.Delete, Interactions.Top, Interactions.Bottom]

    functor = SequenceContainerFunctor
    widget = SequenceContainerWidget

    def __init__(self, parent=None, node=None, extra_data: dict | None = None):
        """Creates a new instance.

        :param parent the InputItem this container is linked to
        """
        super().__init__(parent, node, extra_data=extra_data, custom_action_sets=True, custom_parse_callback=self._parse_steps_xml)
        self.exec_on_release = False  # true if the sequence triggers on input release
        self.exec_on_press = True  # true if the sequence triggers on input press

        self.wiggle_min_delay = 250  # minimum delay for wiggle mode, or default delay if not randomized
        self.wiggle_max_delay = 5000  # maximum delay for wiggle mode, if in random mode
        self.wiggle_random = True  # wiggle random mode
        self.wiggle_exec_delay = 250  # delay between a press trigger and a release trigger for each action executing in wiggle mode
        self.wiggle_step_delay = 250  # delay between steps
        self.wiggle_randomize_steps = False  # if set, randomizes the execution steps
        self.resume_mode = False  # if set, the sequence resumes where it was last stopped
        self.last_step = None  # stores the last step
        self.normal_exec_delay = 0  # wait time between steps when running normally
        self.normal_autorelease_delay = 250  # wait time between autoreleases of each step when running normally
        self.ignore_release = True  # if set, normal mode will ignore input release events and the sequence will continue running when the trigger changes while the sequence is running
        self.step_options = {}  # map of step options indexed by step number
        self.stepped_exec_reset = True  # true if the stepped execution should reset on profile start, or continue from the last step otherwise
        self.wiggle_count_min = 1  # min number of wiggle steps to take.
        self.wiggle_count_max = 1  # max number of wiggle steps to take.
        self.wiggle_count_enabled = False  # true if wiggle mode count is enabled
        self.sync_mode = SyncMode.Ignore  # default sync mode on profile start

        self.mode = SequenceMode.Normal  # run mode
        self.execution_mode = MacroExecutionMode.Concurrent
        self.auto_restart = False

    def getOptions(self, index):
        """Return the step's saved options or create defaults for a new step."""
        options = self.step_options.get(index)
        if options is None:
            options = StepOptions()
            options.index = index
            self.step_options[index] = options
        return options

    def _parse_xml(self, node, data=None, extra_data=None):
        """Populates the container with the XML node's contents.

        :param node the XML node with which to populate the container
        """

        if "trigger_on_press" in node.attrib:
            self.exec_on_press = safe_read(node, "trigger_on_press", bool, True)
        else:
            # new format
            self.exec_on_press = safe_read(node, "trigger-on-press", bool, True)

        self.exec_on_release = safe_read(node, "trigger-on-release", bool, False)
        self.ignore_release = safe_read(node, "ignore-release", bool, True)

        self.wiggle_min_delay = safe_read(node, "wiggle-min", int, 250)
        self.wiggle_max_delay = safe_read(node, "wiggle-max", int, 5000)
        self.wiggle_exec_delay = safe_read(node, "wiggle-exec", int, 5000)
        self.wiggle_step_delay = safe_read(node, "wiggle-step", int, 5000)
        self.wiggle_random = safe_read(node, "wiggle-random", bool, True)
        self.wiggle_randomize_steps = safe_read(node, "wiggle-random-steps", bool, False)
        value = safe_read(node, "wiggle-count-min", int, 1)
        if value > 0:
            self.wiggle_count_min = value

        value = safe_read(node, "wiggle-count-max", int, 1)
        if value > 0:
            self.wiggle_count_max = value
        self.wiggle_count_enabled = safe_read(node, "wiggle-count-enabled", bool, False)

        self.resume_mode = safe_read(node, "resume-mode", bool, False)
        self.normal_autorelease_delay = safe_read(node, "autorelease-exec", int, 250)
        self.normal_exec_delay = safe_read(node, "normal-exec", int, 0)
        if "mode" not in node.attrib:
            # legacy read
            if "wiggle-mode" in node.attrib:
                wiggle_mode = safe_read(node, "wiggle-mode", bool, False)
                if wiggle_mode:
                    self.mode = SequenceMode.Wiggle
            if "toggle-mode" in node.attrib:
                toggle_mode = safe_read(node, "toggle-mode", bool, False)
                if toggle_mode:
                    self.mode = SequenceMode.Toggle
        else:
            self.mode = SequenceMode.fromString(safe_read(node, "mode", str, "normal"))

        try:
            self.execution_mode = MacroExecutionMode(node.get("execution-mode", MacroExecutionMode.Concurrent.value))
        except ValueError:
            self.execution_mode = MacroExecutionMode.Concurrent
        self.auto_restart = safe_read(node, "auto-restart", bool, False)

        self.stepped_exec_reset = safe_read(node, "stepped-exec-reset", bool, False)

        # load step options
        self.step_options.clear()
        option_nodes = node.xpath("./step-option")
        for o_node in option_nodes:
            option = StepOptions()
            option.from_xml(o_node)
            self.step_options[option.index] = option

        if "sync-mode" in node.attrib:
            self.sync_mode = SyncMode(safe_read(node, "sync-mode", int, 0))

    def _parse_steps_xml(self, node, data=None, extra_data=None):
        verbose = False
        self.action_sets.pushSuspend()
        self.action_sets.clear()
        actionset_nodes = node.xpath("./action-set")

        for index, child in enumerate(actionset_nodes):
            action_set = ActionSet(self)
            action_set.index = index
            action_set.from_xml(child, self, input_item=self.input_item)
            self.action_sets.append(action_set)
            if verbose:
                syslog.info(f"SEQUENCE: read step [{index}] with {len(action_set)} actions")
                for action_index, action in enumerate(action_set):
                    syslog.info(f"SEQUENCE: action [{action_index}] - {action}")

        self.action_sets.popSuspend()

    def _generate_xml(self):
        """Returns an XML node representing this container's data.

        :return XML node representing the data of this container
        """
        node = ElementTree.Element("container")
        node.set("type", SequenceContainer.tag)
        node.set("trigger-on-press", safe_format(self.exec_on_press, bool))
        node.set("trigger-on-release", safe_format(self.exec_on_release, bool))

        node.set("wiggle-min", safe_format(self.wiggle_min_delay, int))
        node.set("wiggle-max", safe_format(self.wiggle_max_delay, int))
        node.set("wiggle-exec", safe_format(self.wiggle_exec_delay, int))
        node.set("wiggle-step", safe_format(self.wiggle_step_delay, int))
        node.set("wiggle-random", safe_format(self.wiggle_random, bool))
        node.set("wiggle-random-steps", safe_format(self.wiggle_randomize_steps, bool))
        node.set("wiggle-count-min", safe_format(self.wiggle_count_min, int))
        node.set("wiggle-count-max", safe_format(self.wiggle_count_max, int))
        node.set("wiggle-count-enabled", safe_format(self.wiggle_count_enabled, bool))
        node.set("resume-mode", safe_format(self.resume_mode, bool))
        node.set("normal-exec", safe_format(self.normal_exec_delay, int))
        node.set("autorelease-exec", safe_format(self.normal_autorelease_delay, int))
        node.set("sync-mode", safe_format(self.sync_mode, int))
        node.set("mode", SequenceMode.toString(self.mode))
        node.set("execution-mode", self.execution_mode.value)
        node.set("auto-restart", safe_format(self.auto_restart, bool))
        node.set("stepped-exec-reset", safe_format(self.stepped_exec_reset, bool))
        node.set("ignore-release", safe_format(self.ignore_release, bool))

        # save step options
        if self.step_options:
            for option in self.step_options.values():
                o_node = option.to_xml()
                node.append(o_node)

        return node

    def _is_container_valid(self):
        """Returns whether or not this container is configured properly.

        :return True if the container is configured properly, False otherwise
        """
        return True
        # return len(self.action_sets) > 0

    def to_html(self) -> str:
        """returns reporting graphviz data for this action"""
        from gremlin.reporting import ReportTable

        table = ReportTable(cellpadding=4)

        step_count = len(self.action_sets)
        table.addField("Steps", f"{step_count}")

        match self.mode:
            case SequenceMode.Normal:
                mode_name = "Run Once"
            case SequenceMode.Toggle:
                mode_name = "Toggle"
            case SequenceMode.Loop:
                mode_name = "Loop (while pressed)"
            case SequenceMode.Wiggle:
                mode_name = "Wiggle"
            case _:
                mode_name = f"unknown: {self.mode}"

        table.addField("Run pattern", mode_name)
        table.addField("Execution mode", self.execution_mode.name)
        if self.auto_restart:
            table.addField("Auto-restart on retrigger", "Yes")
        if self.mode == SequenceMode.Wiggle:
            table.addField("Wiggle Mode", "Enabled")
            if self.wiggle_random:
                table.addField("Wiggle Random", "Enabled")
                table.addField("Random Steps", "Yes" if self.wiggle_randomize_steps else "No")
                table.addField("Wiggle Min Delay", f"{self.wiggle_min_delay} ms")
                table.addField("Wiggle Max Delay", f"{self.wiggle_max_delay} ms")
                table.addField("Wiggle Exec Delay", f"{self.wiggle_exec_delay} ms")
                table.addField("Wiggle Count Min", f"{self.wiggle_count_min}")
                table.addField("Wiggle Count Max", f"{self.wiggle_count_max}")

        if self.exec_on_press:
            table.addField("Exec (press)", "Yes")
        if self.exec_on_release:
            table.addField("Exec (release)", "Yes")

        return table.to_html()


# Plugin definitions
version = 1
name = "sequence"
create = SequenceContainer
