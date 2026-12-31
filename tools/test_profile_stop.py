"""Headless regressions for deferred actions across profile restart."""

import os
import sys
import threading
import time
import unittest
from itertools import product
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication, QTextEdit

import gremlin.base_classes
import gremlin.base_profile
from action_plugins.map_to_state import MapToStateFunctor
from action_plugins.macro import MacroSettingsWidget
from container_plugins.double_tap import DoubleTapContainerFunctor
from container_plugins.tempo import TempoContainerFunctor
from container_plugins.tempoEx import TempoExContainerFunctor
from gremlin import joystick_handling, shared_state
from gremlin.event_handler import EventHandler, EventListener
from gremlin.execution_graph import (
    AbstractExecutionGraph,
    ExecutionContext,
    ExecutionGraphContainerNode,
    ExecutionGraphNodeType,
    ExecutionGraphRootNode,
)
from gremlin.input_types import InputType
from gremlin.macro import Macro, MacroExecutionMode, MacroManager, MacroState, PauseAction
from gremlin.runtime_timers import RuntimeTimers
from gremlin.types import SyncMode
from gremlin.ui.ui_common import QDataRadioButton, QInfoBox


class PendingTimer:
    def __init__(self, delay, callback):
        self.callback = callback
        self.cancelled = False

    def start(self):
        pass

    def cancel(self):
        self.cancelled = True


class ProfileStopTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        joystick_handling.registerSpecialDevices()
        joystick_handling._joystick_initialized = True
        shared_state.current_profile = gremlin.base_profile.Profile()

    def pump_until(self, predicate):
        deadline = time.monotonic() + 2
        while not predicate():
            self.app.processEvents()
            self.assertLess(time.monotonic(), deadline, "timed out waiting for profile work")
            time.sleep(0.002)

    def test_map_to_state_listener_follows_activation_and_remembers_its_key(self):
        action = SimpleNamespace(
            name="Map to State",
            id="listener-action",
            key="observed-state",
            description="",
            hardware_device_guid=None,
            hardware_input_id=None,
            input_item=SimpleNamespace(display_name="Test input"),
            get_input_type=lambda: InputType.State,
            mode="pulse",
            sync_mode=SyncMode.Ignore,
            target_states=lambda: [],
            reset_default_on_stop=False,
        )
        registry = shared_state.current_profile.state
        self.addCleanup(registry.remove, action.key)
        functor = MapToStateFunctor(action)
        self.addCleanup(functor.unhook)
        self.assertNotIn(action.key, registry._state_change_callbacks)
        functor.profile_start()
        functor.profile_start()
        self.assertEqual(registry._state_change_callbacks[action.key], [functor._handle_state_changed])
        original_key = action.key
        action.key = "renamed-state"
        functor.profile_stop()
        self.assertNotIn(original_key, registry._state_change_callbacks)
        functor.profile_start()
        functor.unhook()
        self.assertNotIn(action.key, registry._state_change_callbacks)

    def test_registered_container_lookup_uses_profile_id_index(self):
        context = ExecutionContext()
        self.addCleanup(context.clear)
        context.clear()
        context.graph = ExecutionGraphRootNode()
        container = SimpleNamespace(id="saved-container-id")
        node = ExecutionGraphContainerNode(container)
        node.ref = container.id
        node.parent = context.graph
        callbacks = {0: {0: {0: [(SimpleNamespace(id=container.id), None)]}}}
        context.registerCallbacks(callbacks)

        with patch.object(context, "_safe_preorder_iter", side_effect=AssertionError("unexpected graph scan")):
            self.assertIs(context.find(container, ExecutionGraphNodeType.Container), node)

        context.clear()
        self.assertIsNone(context.find(container, ExecutionGraphNodeType.Container))

    def test_graph_retirement_removes_runtime_callbacks_even_if_objects_survive(self):
        context = ExecutionContext()
        context.clear()
        self.addCleanup(context.clear)
        listener = EventListener()
        baseline = tuple(len(signal) for signal in (
            listener.profile_hook, listener.profile_unhook, listener.profile_start,
            listener.profile_stop, listener.profile_started, listener.abort,
        ))
        starts = []

        class Functor(gremlin.base_profile.AbstractFunctor):
            def profile_start(self):
                starts.append(self.id)

        retired = []
        for index in range(3):
            context.graph = ExecutionGraphRootNode()
            functor = Functor(SimpleNamespace(name="test", id=index), context.graph)
            graph = AbstractExecutionGraph(None, context.graph)
            listener.profile_hook.emit()
            self.assertIn(functor.profile_start, listener.profile_start)
            self.assertNotIn(functor.profile_stop, listener.profile_stop)
            self.assertNotIn(functor.profile_started, listener.profile_started)
            self.assertNotIn(functor.profile_stop, listener.abort)
            self.assertIn(graph._profile_stop, listener.profile_stop)
            functor.profile_start()

            if index % 2:
                listener.profile_unhook.emit()
            context.clear()
            retired.append((functor, graph))
            self.assertEqual(tuple(len(signal) for signal in (
                listener.profile_hook, listener.profile_unhook, listener.profile_start,
                listener.profile_stop, listener.profile_started, listener.abort,
            )), baseline)
            self.assertTrue(all(not old_functor._hooked for old_functor, _ in retired))

        self.assertEqual(starts, [0, 1, 2])

    def test_mouse_axis_moves_and_stops_without_a_virtual_button(self):
        from action_plugins.map_to_mouse_ex import MapToMouseEx, MapToMouseExFunctor, MouseAction
        from gremlin import sendinput

        action = SimpleNamespace(
            get_input_type=lambda: InputType.JoystickAxis, action_mode=MouseAction.MouseMotion,
            motion_input=False, direction=90, deadzone=0.01, invert=False, min_speed=5,
            max_speed=15, exec_on_press=True, exec_on_release=False,
        )
        self.assertFalse(MapToMouseEx.requires_virtual_button(action))
        functor = SimpleNamespace(action_data=action, getCurveData=lambda *_: [])
        functor._perform_axis_motion = MapToMouseExFunctor._perform_axis_motion.__get__(functor)
        event = SimpleNamespace(event_type=InputType.JoystickAxis, value=-1.0, is_pressed=False)
        with patch.object(sendinput, "MouseController") as controller:
            MapToMouseExFunctor.process_event(functor, event, None)
            controller.return_value.set_absolute_motion.assert_called_with(-15, None)
            event.value = 0.0
            MapToMouseExFunctor.process_event(functor, event, None)
            controller.return_value.set_absolute_motion.assert_called_with(0, None)

    def test_previous_mode_tracks_distinct_switches_within_one_run(self):
        from gremlin.control_action import switch_to_previous_mode

        handler = EventHandler()
        with (
            patch.object(shared_state, "runtime_mode", "Old"),
            patch.object(shared_state, "previous_runtime_mode", "Older"),
            patch.object(handler, "change_mode", side_effect=handler._commit_runtime_mode) as change,
        ):
            handler._commit_runtime_mode("Default", startup=True)
            switch_to_previous_mode()
            change.assert_not_called()
            handler.change_mode("Combat")
            handler.change_mode("Landing")
            handler._commit_runtime_mode("Landing")
            switch_to_previous_mode()
            self.assertEqual(handler.runtime_mode, "Combat")
            switch_to_previous_mode()
            self.assertEqual(handler.runtime_mode, "Landing")

    def test_stop_discards_blocked_mode_change_before_restart(self):
        handler = EventHandler()
        self.addCleanup(handler.stop_mode_queue)
        allowed = threading.Event()
        calls = []
        args = (True, False, True, True)
        with (
            patch.object(handler, "ModeChangeAllowed", side_effect=allowed.is_set),
            patch.object(handler, "_change_mode", side_effect=lambda mode, _: calls.append((mode, threading.get_ident()))),
        ):
            handler._profile_start()
            handler.queueModeChange("old", args)
            self.pump_until(handler._mode_queue_timer.isActive)
            handler._profile_stop()
            handler.queueModeChange("while stopped", args)
            handler._profile_start()
            self.app.processEvents()
            self.assertEqual(calls, [])

            allowed.set()
            sender = threading.Thread(target=handler.queueModeChange, args=("fresh", args))
            sender.start()
            sender.join(timeout=2)
            self.pump_until(lambda: bool(calls))
            self.assertEqual(calls, [("fresh", threading.get_ident())])
            handler._profile_stop()

    def test_tap_container_drops_timer_already_delivered_after_restart(self):
        with patch("gremlin.runtime_timers.threading.Timer", PendingTimer):
            for functor in (DoubleTapContainerFunctor, TempoContainerFunctor, TempoExContainerFunctor):
                with self.subTest(functor=functor.__name__):
                    instance = SimpleNamespace(_timers=RuntimeTimers())
                    calls = []
                    instance._timers.start()
                    old = instance._timers.schedule(1, lambda: calls.append("old"))
                    functor.profile_stopping(instance)
                    self.assertTrue(old.cancelled)
                    instance._timers.start()
                    old.callback()
                    instance._timers.schedule(1, lambda: calls.append("new")).callback()
                    self.assertEqual(calls, ["new"])

    def test_macro_stop_interrupts_pause_and_drops_old_work(self):
        manager = MacroManager()
        listener = EventListener()
        self.assertIn(manager._profile_stop, listener.profile_stop)
        self.assertIn(manager._profile_stop, listener.shutdown)
        for use_v2, mode in product((False, True), MacroExecutionMode):
            with self.subTest(use_v2=use_v2, mode=mode), patch.object(manager, "_use_v2_mode", use_v2):
                entered = threading.Event()
                calls = []

                class MarkedPause(PauseAction):
                    def __call__(self, *args, **kwargs):
                        entered.set()
                        super().__call__(*args, **kwargs)

                macro = Macro()
                macro.execution_mode = mode
                macro.add_action(MarkedPause(60))
                macro.add_action(lambda *args, **kwargs: calls.append("action"))
                macro.completed_callback = lambda: calls.append("completion")
                pending = Macro()
                pending.execution_mode = MacroExecutionMode.Sequential
                pending.add_action(lambda *args, **kwargs: calls.append("queued action"))
                manager.start()
                try:
                    self.assertEqual(manager.queue_macro(macro, is_local=True), macro.id)
                    self.assertTrue(entered.wait(timeout=2))
                    self.assertEqual(manager.queue_macro(pending), pending.id)
                    self.assertIs(pending.state, MacroState.Scheduled)
                    manager._profile_stop()
                    self.assertIsNone(manager.queue_macro(macro, is_local=True))
                    manager.start()
                    self.pump_until(lambda: macro.id not in manager._active and macro.id not in manager._macro_flags)
                    self.assertIs(macro.state, MacroState.Idle)
                    self.assertIs(pending.state, MacroState.Idle)
                    self.assertEqual(calls, [])
                finally:
                    manager.stop()

    def test_macro_modes_preserve_submission_order_during_preemption(self):
        manager = MacroManager()
        for use_v2 in (False, True):
            with self.subTest(use_v2=use_v2), patch.object(manager, "_use_v2_mode", use_v2):
                calls = []

                def make_macro(name, mode, *, pause=False):
                    macro = Macro()
                    macro.execution_mode = mode
                    entered = threading.Event()

                    def start(*args, **kwargs):
                        calls.append(name)
                        entered.set()

                    macro.add_action(start)
                    if pause:
                        macro.add_action(PauseAction(60))
                        macro.add_action(lambda *args, **kwargs: calls.append(f"{name} finished"))
                    return macro, entered

                running, running_started = make_macro("running", MacroExecutionMode.Concurrent, pause=True)
                overlap, overlap_started = make_macro("overlap", MacroExecutionMode.Concurrent)
                sequential, sequential_started = make_macro("sequential", MacroExecutionMode.Sequential)
                first, first_started = make_macro("first preemption", MacroExecutionMode.Preemptive, pause=True)
                last, last_started = make_macro("last preemption", MacroExecutionMode.Preemptive)
                manager.start()
                try:
                    manager.queue_macro(running)
                    self.assertTrue(running_started.wait(2))
                    manager.queue_macro(overlap)
                    self.assertTrue(overlap_started.wait(2))
                    manager.queue_macro(sequential)
                    self.assertFalse(sequential_started.is_set())
                    manager.queue_macro(first)
                    self.assertTrue(first_started.wait(2))
                    self.assertFalse(sequential_started.is_set())
                    manager.queue_macro(last)
                    self.assertTrue(last_started.wait(2))
                    self.assertTrue(sequential_started.wait(2))
                    self.pump_until(lambda: all(macro.state is MacroState.Idle for macro in (running, overlap, sequential, first, last)))
                    self.assertEqual(calls, ["running", "overlap", "first preemption", "last preemption", "sequential"])
                finally:
                    manager.stop()

    def test_macro_settings_uses_the_mode_widget_and_updates_help(self):
        changed = threading.Event()
        action = SimpleNamespace(
            execution_mode=MacroExecutionMode.Concurrent, force_remote=False, repeat=None,
            notifyContentChanged=changed.set,
        )
        widget = MacroSettingsWidget(action)
        self.addCleanup(widget.deleteLater)
        selector = widget.execution_mode_widget
        radios = selector.findChildren(QDataRadioButton)
        self.assertEqual([button.text() for button in radios], ["Sequential", "Concurrent", "Preemptive"])
        self.assertTrue(all(button.toolTip() for button in radios))
        self.assertTrue(radios[1].isChecked())
        radios[2].click()
        self.assertIs(action.execution_mode, MacroExecutionMode.Preemptive)
        self.assertTrue(changed.is_set())
        self.assertIn("submission order", selector.findChild(QInfoBox).findChild(QTextEdit).toPlainText())


if __name__ == "__main__":
    unittest.main()
