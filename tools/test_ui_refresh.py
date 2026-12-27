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
"""UI refresh/lifetime checks with real Qt and fake device/profile services.

Run: python tools/test_ui_refresh.py
Production methods are loaded without starting Gremlin or accessing hardware.
"""

import ast
import logging
import os
import sys
import tempfile
import threading
import time
import traceback
import unittest
from enum import IntEnum
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import Mock, patch

from psygnal import Signal
from PySide6 import QtCore, QtWidgets
from shiboken6 import Shiboken
from test_qt_marshalling import APP, UTIL, flush_deletes, invoke, pump_until

ROOT = Path(__file__).resolve().parents[1]
CONFIG = NS(verbose_mode_ui_level=lambda level: False)
CLIPBOARD = NS(disable=Mock(), enable=Mock())


def vertical_container(widgets=None, widget_only=False):
    widget = QtWidgets.QWidget()
    layout = QtWidgets.QVBoxLayout(widget)
    if widgets is not None:
        for child in widgets if isinstance(widgets, list) else [widgets]:
            if child != "||":
                layout.addWidget(QtWidgets.QLabel(child) if isinstance(child, str) else child)
    return widget if widget_only else (widget, layout)


def delete_widget(widget):
    if Shiboken.isValid(widget):
        widget.hide()
        widget.deleteLater()


def clear_layout(layout):
    while layout.count():
        item = layout.takeAt(0)
        if item.widget() is not None:
            delete_widget(item.widget())


class LoadingHolder(QtWidgets.QWidget):
    def __init__(self, mode="empty"):
        super().__init__()
        self.mode = mode
        self.paints = 0
        layout = QtWidgets.QVBoxLayout(self)
        layout.addWidget(QtWidgets.QLabel("Loading..." if mode == "wait" else "Empty"))

    def paintEvent(self, event):
        self.paints += 1
        super().paintEvent(event)


SERVICES = NS(
    util=NS(InvokeUiMethod=invoke, is_ui_thread=UTIL["is_ui_thread"],
            assert_ui_thread=lambda: None, hold_cyclic_gc=lambda method: method,
            delete_widget=delete_widget, clear_layout=clear_layout,
            compare_guid=lambda a, b: a == b, singleShot=lambda callback: QtCore.QTimer.singleShot(0, callback),
            get_ext=lambda path: Path(path).suffix, swap_ext=lambda path, ext: f"{path}.{ext}"),
    config=NS(Configuration=lambda: CONFIG), clipboard=NS(Clipboard=lambda: CLIPBOARD),
    maestro=NS(Maestro=lambda: NS(offerProfileDevices=Mock(return_value=()), waitForProfileInputDiscovery=Mock())),
    shared_state=NS(profile_loading=False, current_profile=object(), current_mode="Default", is_running=False),
    ui=NS(ui_common=NS(getVContainer=vertical_container, QEmptyWidget=LoadingHolder,
                       QHorizontalLine=QtWidgets.QFrame)),
)


class ImportsFromServices(ast.NodeTransformer):
    def visit_Import(self, node):
        return None if all(alias.name.startswith("gremlin") for alias in node.names) else node

    def visit_ImportFrom(self, node):
        return None if node.module and node.module.startswith("gremlin") else node


def load_methods(path, class_name, names, **extra):
    source = next(node for node in ast.parse((ROOT / path).read_bytes()).body
                  if isinstance(node, ast.ClassDef) and node.name == class_name)
    methods = [node for node in source.body if isinstance(node, ast.FunctionDef) and node.name in names]
    missing = names - {node.name for node in methods}
    assert not missing, missing
    source.bases = [ast.Attribute(value=ast.Name(id="QtWidgets", ctx=ast.Load()), attr="QWidget", ctx=ast.Load())]
    source.decorator_list = []
    source.body = methods
    module = ast.Module(body=[ast.ImportFrom(module="__future__", names=[ast.alias(name="annotations")], level=0), source], type_ignores=[])
    module = ImportsFromServices().visit(module)
    namespace = dict(gremlin=SERVICES, QtWidgets=QtWidgets, QtCore=QtCore, Shiboken=Shiboken,
                     QTimer=QtCore.QTimer, syslog=logging.getLogger("ui-refresh-checks"),
                     with_wait_cursor=lambda method: method,
                     os=os, traceback=traceback, _trace=lambda message: None, **extra)
    for name, value in vars(SERVICES.ui.ui_common).items():
        namespace.setdefault(name, value)
    exec(compile(ast.fix_missing_locations(module), str(ROOT / path), "exec"), namespace)
    return namespace[class_name]


WORK = NS(submit=Mock(), pushCursor=Mock(), popCursor=Mock())


class StartupDeviceTab(QtWidgets.QWidget):
    """A real input list whose saved ids can exist before its rows do."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.inputs = QtWidgets.QListWidget(self)
        self.loaded = False

    def isLoaded(self):
        return self.loaded

    @property
    def inputWidgetCount(self):
        return self.inputs.count()

    @property
    def inputItemListView(self):
        return self.inputs

    def getSelectedInputItem(self):
        row = self.inputs.currentItem()
        return row.data(QtCore.Qt.ItemDataRole.UserRole) if row is not None else None

    def select_input(self, device_guid, input_type, input_id, **kwargs):
        self.loaded = True
        row = QtWidgets.QListWidgetItem(f"Input {input_id}")
        row.setData(QtCore.Qt.ItemDataRole.UserRole, NS(
            device_guid=device_guid, input_type=input_type, input_id=input_id,
        ))
        self.inputs.addItem(row)
        self.inputs.setCurrentItem(row)


MainWindow = load_methods("gremlinEx.py", "GremlinUi", {
    "refresh", "_create_tabs", "_request_tabs_rebuild_ui", "_arm_tabs_rebuild_timer", "_flush_tabs_rebuild",
    "_refresh_ui", "_enable_ui_after_refresh_ui", "isProfileLoading", "pushProfileLoading", "popProfileLoading",
    "_profile_load_completed", "_profile_load_completed_ui", "_do_load_profile", "_do_load_profile_ui",
    "_do_load_profile_internal_worker",
    "_profile_stop_ui", "_apply_startup_input_restore", "_startup_input_is_ready",
    "_schedule_startup_input_restore",
    "pushSuspendTabUpdate", "popSuspendTabUpdate",
    "_begin_ui_refresh_ui", "_finish_ui_refresh_ui",
    "_unregister_all_widgets_ui", "registerWidget", "_select_input", "_tab_selected_worker", "_tab_selection_complete",
    "_edit_mode_selector_changed", "_edit_mode_changed", "_edit_mode_changed_ui",
    "_edit_mode_update", "_edit_mode_update_ui", "_update_mode_status_bar", "_update_mode_status_bar_ui",
    "setTabsDirty", "_handle_maestro_show_config", "_handle_devices_changed", "_device_change_ui",
    "_resolve_tab_selection", "getActiveTabDeviceGuid", "getActiveTabType", "_reindex_tabs",
}, WorkManager=lambda: WORK, TelemetryHub=Mock(), sys=sys, QThread=QtCore.QThread, BaseDeviceTabWidget=StartupDeviceTab)


def main_window():
    ui = MainWindow()
    ui._creating_tabs = ui._tabs_rebuild_pending = ui._tabs_rebuild_refresh = False
    ui._maestro_dialog_open = False
    ui._device_change_deferred = False
    ui.device_change_locked = False
    ui._suspend_ui_update = 0
    ui._ui_update_pending = False
    ui._ui_enable_after_refresh = False
    ui._tabs_rebuild_timer = None
    ui._ui_refresh_cursor = False
    ui._startup_restore_target = None
    ui._profile_loading_stack = 0
    ui._pending_profile_load = None
    ui.mode_selector = NS(populate_selector=Mock())
    ui._create_tabs_ui = Mock()
    ui._select_input = Mock()
    ui.getRegisteredWidget = Mock(return_value=None)
    ui.getActiveTabDeviceGuid = Mock(return_value="device")
    ui._refresh_tab = Mock()
    ui.setUIState = Mock()
    ui.ui_enabled = True
    ui._update_device_page_access = Mock()
    ui._update_status_bar_active = Mock()
    ui._update_highlight_toolbar_enabled = Mock()
    ui.ui = NS(tab_content_widget=QtWidgets.QWidget(ui))
    ui.ui_statusbar_highlight_container_widget = QtWidgets.QWidget(ui)
    ui._activate_ui = Mock()
    ui._reset_tab_data = Mock()
    ui._unregister_all_widgets_ui = Mock()
    ui.clearWidgets = Mock()
    ui._do_load_profile_internal_worker = Mock()
    return ui


class MaestroManagerRefreshTests(unittest.TestCase):
    def setUp(self):
        self.ui = main_window()
        self.ui._tab_device_map = {"existing": object()}
        self.addCleanup(lambda: (self.ui.deleteLater(), flush_deletes()))
        self.config = patch.object(CONFIG, "maestro_enabled", True, create=True)
        self.config.start()
        self.addCleanup(self.config.stop)
        self.handling = NS(joystick_initialized=lambda: True, refresh_devices=Mock(return_value=False))
        self.patches = patch.object(SERVICES, "joystick_handling", self.handling, create=True)
        self.patches.start()
        self.addCleanup(self.patches.stop)
        native = patch.dict(self.ui._device_change_ui.__func__.__globals__, dinput=NS(DILL=NS(reset=Mock())))
        native.start()
        self.addCleanup(native.stop)

    def dialog(self, work):
        class Events(QtCore.QObject):
            devices_changed = QtCore.Signal()
        events = Events()
        return NS(devices_changed=events.devices_changed, exec=work, deleteLater=Mock(), events=events)

    def test_manager_batches_changes_and_defers_already_queued_refresh(self):
        self.ui._create_tabs()
        observations = []

        def work():
            for _ in range(3):
                dialog.devices_changed.emit()
                self.ui._handle_devices_changed()
                self.ui._create_tabs()
                APP.processEvents()
                self.ui._create_tabs_ui.assert_not_called()
                self.handling.refresh_devices.assert_not_called()
                self.assertIn("existing", self.ui._tab_device_map)
                observations.append(self.ui._maestro_dialog_open)

        dialog = self.dialog(work)
        with patch.object(SERVICES.maestro, "MaestroDialog", return_value=dialog, create=True):
            self.ui._handle_maestro_show_config()
        self.assertEqual(observations, [True, True, True])
        self.assertFalse(self.ui._maestro_dialog_open)
        self.assertEqual(self.ui._suspend_ui_update, 0)
        self.handling.refresh_devices.assert_called_once_with()
        pump_until(lambda: self.ui._create_tabs_ui.called)
        self.ui._create_tabs_ui.assert_called_once_with()
        self.assertEqual(self.ui._tab_device_map, {})
        dialog.deleteLater.assert_called_once_with()

    def test_unchanged_manager_does_not_rebuild_tabs(self):
        dialog = self.dialog(lambda: APP.processEvents())
        with patch.object(SERVICES.maestro, "MaestroDialog", return_value=dialog, create=True):
            self.ui._handle_maestro_show_config()
        APP.processEvents()
        self.ui._create_tabs_ui.assert_not_called()
        self.handling.refresh_devices.assert_not_called()
        self.assertIn("existing", self.ui._tab_device_map)
        self.assertEqual(self.ui._suspend_ui_update, 0)

    def test_manager_error_releases_suspension_and_replays_changes(self):
        def work():
            dialog.devices_changed.emit()
            raise RuntimeError("Dialog failed")
        dialog = self.dialog(work)
        with patch.object(SERVICES.maestro, "MaestroDialog", return_value=dialog, create=True):
            with self.assertRaisesRegex(RuntimeError, "Dialog failed"):
                self.ui._handle_maestro_show_config()
        self.assertFalse(self.ui._maestro_dialog_open)
        self.assertEqual(self.ui._suspend_ui_update, 0)
        pump_until(lambda: self.ui._create_tabs_ui.called)
        self.ui._create_tabs_ui.assert_called_once_with()
        dialog.deleteLater.assert_called_once_with()


class TabSelectionTests(unittest.TestCase):
    def setUp(self):
        self.ui = MainWindow()
        self.header = QtWidgets.QTabBar(self.ui)
        self.ui.ui = NS(devices_tab_header_widget=self.header)
        self.pages = {}
        self.ui.getRegisteredWidget = self.pages.get
        SERVICES.util.to_guid = lambda guid: guid

    def tearDown(self):
        self.ui.deleteLater()
        flush_deletes()

    def add_tab(self, guid, with_page=True):
        index = self.header.addTab(guid)
        self.header.setTabData(index, NS(device_guid=guid))
        if with_page:
            self.pages[guid] = QtWidgets.QWidget(self.ui)
        return index

    def test_fallback_skips_missing_data_pages_and_deleted_pages(self):
        self.header.addTab("Missing metadata")
        self.add_tab("Missing page", with_page=False)
        self.add_tab("Deleted page")
        self.pages["Deleted page"].deleteLater()
        flush_deletes()
        expected_index = self.add_tab("Available")
        self.assertEqual(self.ui._resolve_tab_selection("Saved device"),
                         ("Available", expected_index, self.pages["Available"]))

    def test_preferred_tab_is_preserved_and_hidden_preference_uses_current_order(self):
        self.add_tab("First")
        preferred = self.add_tab("Preferred")
        self.assertEqual(self.ui._resolve_tab_selection("Preferred")[0], "Preferred")
        self.header.setTabVisible(preferred, False)
        self.assertEqual(self.ui._resolve_tab_selection("Preferred")[0], "First")

    def test_empty_or_unpopulated_header_has_no_invalid_selection(self):
        self.assertEqual(self.ui._resolve_tab_selection("Saved device"), (None, -1, None))
        self.assertIsNone(self.ui.getActiveTabDeviceGuid())
        self.header.addTab("Missing metadata")
        self.assertEqual(self.ui._resolve_tab_selection(), (None, -1, None))
        self.assertIsNone(self.ui.getActiveTabDeviceGuid())
        self.assertIsNone(self.ui.getActiveTabType())

    def test_reindex_keeps_valid_tabs_after_a_missing_data_row(self):
        self.header.addTab("Missing metadata")
        self.add_tab("Available")
        self.ui._tab_index_map, self.ui._tab_device_map, self.ui._tab_name_map = {}, {}, {}
        self.ui._get_device_name = lambda guid: guid
        CONFIG.verbose_mode_device = False
        self.ui._reindex_tabs()
        self.assertEqual(self.ui._tab_index_map, {1: "Available"})
        self.assertEqual(self.ui._tab_device_map, {"Available": 1})


class MainRefreshTests(unittest.TestCase):
    def setUp(self):
        SERVICES.shared_state.profile_loading = SERVICES.shared_state.is_running = False
        WORK.submit.reset_mock()
        self.enterContext(patch.object(SERVICES, "profile", Mock(), create=True))
        self.ui = main_window()

    def tearDown(self):
        self.ui.deleteLater()
        flush_deletes()

    def test_refresh_burst_builds_once_without_second_selection(self):
        for _ in range(25):
            self.ui.refresh()
            self.ui._create_tabs()
        self.ui._create_tabs_ui.assert_not_called()
        pump_until(lambda: self.ui._create_tabs_ui.call_count == 1)
        self.ui.mode_selector.populate_selector.assert_called_once()
        self.ui._select_input.assert_not_called()
        APP.processEvents()
        self.ui._create_tabs_ui.assert_called_once()

    def test_loading_holder_survives_cleanup_and_reserves_index_zero(self):
        stack = QtWidgets.QStackedWidget(self.ui)
        stack.resize(300, 200)
        self.ui.ui.device_page_widget = stack
        holder = LoadingHolder(mode="wait")
        self.ui.ui.device_loading_widget = holder
        pages = [QtWidgets.QWidget(), QtWidgets.QWidget()]
        for page in [holder, *pages]:
            stack.addWidget(page)
        stack.setCurrentWidget(pages[-1])
        self.ui._widget_device_index_map = {"first": 1, "second": 2}
        self.ui._widget_index_device_map = {1: "first", 2: "second"}
        self.ui.show()
        stack.show()
        APP.processEvents()
        queued = []
        QtCore.QTimer.singleShot(0, lambda: queued.append("callback"))
        MainWindow._unregister_all_widgets_ui(self.ui)
        self.assertIs(stack.currentWidget(), holder)
        self.assertEqual(stack.count(), 1)
        self.assertGreater(holder.paints, 0)
        self.assertEqual(queued, [])  # repaint must not run queued work recursively
        flush_deletes()
        self.assertTrue(Shiboken.isValid(holder))
        self.assertTrue(all(not Shiboken.isValid(page) for page in pages))
        # Profile preparation and the subsequent tab build both perform cleanup.
        MainWindow._unregister_all_widgets_ui(self.ui)
        SERVICES.util.normalize_guid = lambda value: value
        self.ui._get_device_name = lambda value: value
        new_page = QtWidgets.QWidget()
        index = MainWindow.registerWidget(self.ui, "new-device", new_page)
        self.assertEqual(index, 1)
        self.assertIs(stack.widget(0), holder)

    def test_missing_loading_holder_is_recreated_before_device_pages(self):
        stack = QtWidgets.QStackedWidget(self.ui)
        self.ui.ui.device_page_widget = stack
        self.ui._widget_device_index_map = {}
        self.ui._widget_index_device_map = {}
        MainWindow._unregister_all_widgets_ui(self.ui)
        holder = self.ui.ui.device_loading_widget
        self.assertEqual(holder.mode, "wait")
        self.assertIs(stack.widget(0), holder)
        self.assertIs(stack.currentWidget(), holder)

    def test_worker_requests_are_coalesced_on_gui(self):
        threads = []
        self.ui._create_tabs_ui.side_effect = lambda: threads.append(QtCore.QThread.isMainThread())
        worker = threading.Thread(target=lambda: [self.ui.refresh() for _ in range(25)])
        worker.start()
        worker.join()
        pump_until(lambda: bool(threads))
        self.assertEqual(threads, [True])

    def test_suspended_refresh_waits_without_arming_timer(self):
        self.ui.pushSuspendTabUpdate()
        self.ui.refresh()
        self.assertIsNone(self.ui._tabs_rebuild_timer)
        self.ui.popSuspendTabUpdate()
        pump_until(lambda: self.ui._create_tabs_ui.called)
        self.ui._create_tabs_ui.assert_called_once()

    def test_request_during_build_is_not_lost(self):
        def build():
            if self.ui._create_tabs_ui.call_count == 1:
                self.ui._create_tabs()

        self.ui._create_tabs_ui.side_effect = build
        self.ui.refresh()
        pump_until(lambda: self.ui._create_tabs_ui.call_count == 2)
        APP.processEvents()
        self.assertEqual(self.ui._create_tabs_ui.call_count, 2)

    def test_load_defers_all_rebuilds_until_gui_completion(self):
        self.ui.pushProfileLoading()
        for _ in range(10):
            self.ui.refresh()
        APP.processEvents()
        self.ui._create_tabs_ui.assert_not_called()
        worker = threading.Thread(target=self.ui._profile_load_completed)
        worker.start()
        worker.join()
        self.assertTrue(self.ui.isProfileLoading())
        pump_until(lambda: self.ui._create_tabs_ui.call_count == 1)
        self.assertFalse(self.ui.isProfileLoading())
        self.ui.mode_selector.populate_selector.assert_called_once()

    def test_stop_updates_visible_tab_without_rebuilding(self):
        self.ui._ui_enable_after_refresh = True
        self.ui._profile_stop_ui()
        self.ui._refresh_tab.assert_called_once()
        self.ui._create_tabs_ui.assert_not_called()
        self.ui.setUIState.assert_called_once_with(True)

    def test_stop_during_load_preserves_disabled_ui(self):
        self.ui.pushProfileLoading()
        self.ui._ui_enable_after_refresh = True
        self.ui.ui.tab_content_widget.setEnabled(False)
        self.ui._profile_stop_ui()
        self.ui._refresh_tab.assert_not_called()
        self.ui.setUIState.assert_not_called()
        self.assertFalse(self.ui.ui.tab_content_widget.isEnabled())

    def test_satisfied_selection_restore_does_no_work(self):
        tab = StartupDeviceTab(self.ui)
        tab.select_input("device", "button", 3)
        self.ui.getRegisteredWidget.return_value = tab
        self.ui._startup_restore_target = ("device", "button", 3)
        self.ui._last_selected_device_guid, self.ui._last_selected_input_type, self.ui._last_selected_input_id = self.ui._startup_restore_target
        self.ui._apply_startup_input_restore(0)
        self.ui._select_input.assert_not_called()
        self.assertIsNone(self.ui._startup_restore_target)

    def test_initial_tab_with_saved_ids_but_empty_inputs_is_populated(self):
        tab = StartupDeviceTab(self.ui)
        self.ui.getRegisteredWidget.return_value = tab
        self.ui._startup_restore_target = ("device", "button", 3)
        self.ui._last_selected_device_guid, self.ui._last_selected_input_type, self.ui._last_selected_input_id = self.ui._startup_restore_target
        self.ui._select_input.side_effect = tab.select_input
        self.ui._apply_startup_input_restore(0)
        self.assertEqual(tab.inputWidgetCount, 1)
        self.assertEqual(tab.getSelectedInputItem().input_id, 3)
        self.ui._select_input.assert_called_once_with(
            device_guid="device", input_type="button", input_id=3,
            force_update=True, force_switch=True, tab_changed=True,
            extra_data={"source": "startup_restore_retry"},
        )
        self.assertIsNone(self.ui._startup_restore_target)

    def test_startup_restore_waits_for_input_rows_to_be_ready(self):
        tab = StartupDeviceTab(self.ui)
        self.ui.getRegisteredWidget.return_value = tab
        target = ("device", "button", 3)
        self.ui._startup_restore_target = target
        self.ui._last_selected_device_guid, self.ui._last_selected_input_type, self.ui._last_selected_input_id = target
        self.ui._apply_startup_input_restore(0)
        self.assertEqual(self.ui._startup_restore_target, target)
        self.ui._select_input.assert_called_once()
        # Qt finishes constructing the list before the scheduled retry runs.
        tab.select_input(*target)
        APP.processEvents()
        self.assertIsNone(self.ui._startup_restore_target)
        self.ui._select_input.assert_called_once()

    def test_load_prepares_qt_on_gui_before_worker_submission(self):
        SERVICES.shared_state.is_running = True
        steps = []
        for name in ("_activate_ui", "_reset_tab_data", "_unregister_all_widgets_ui", "clearWidgets"):
            getattr(self.ui, name).side_effect = lambda *args, name=name: steps.append((name, QtCore.QThread.isMainThread()))
        WORK.submit.side_effect = lambda **kwargs: steps.append(("submit", QtCore.QThread.isMainThread()))
        try:
            with tempfile.NamedTemporaryFile(suffix=".xml", dir=ROOT / "tools") as profile:
                worker = threading.Thread(target=lambda: self.ui._do_load_profile(profile.name))
                worker.start()
                worker.join()
                self.assertEqual(steps, [])
                pump_until(lambda: WORK.submit.called)
                self.assertEqual(steps, [(name, True) for name in (
                    "_activate_ui", "_reset_tab_data", "_unregister_all_widgets_ui", "clearWidgets", "submit",
                )])
                self.assertTrue(self.ui.isProfileLoading())
                self.assertTrue(SERVICES.shared_state.profile_loading)
        finally:
            WORK.submit.side_effect = None

    def test_overlapping_loads_keep_latest_pending_target(self):
        self.ui.pushProfileLoading()
        with tempfile.NamedTemporaryFile(suffix=".xml", dir=ROOT / "tools") as profile:
            self.ui._do_load_profile_ui(profile.name, False, False)
            self.ui._do_load_profile_ui(profile.name, True, True)
            self.assertEqual(self.ui._pending_profile_load, (profile.name, True, True))
            WORK.submit.assert_not_called()
            self.ui._profile_load_completed_ui()
            self.assertIsNone(self.ui._pending_profile_load)
            WORK.submit.assert_called_once()
            self.ui._create_tabs_ui.assert_not_called()

    def test_deleted_pending_profile_does_not_leave_ui_waiting(self):
        self.ui.pushProfileLoading()
        self.ui._pending_profile_load = ("missing-profile.xml", False, True)
        self.ui._profile_load_completed_ui()
        pump_until(lambda: self.ui._create_tabs_ui.called)
        self.assertFalse(self.ui.isProfileLoading())

    def test_profile_parse_and_completion_build_ui_once(self):
        listener, handler = Mock(), Mock()
        SERVICES.event_handler = NS(EventListener=lambda: listener, EventHandler=lambda: handler, JoystickState=Mock())
        SERVICES.execution_graph = Mock()
        SERVICES.joystick_handling = Mock()
        input_device, output_device = object(), object()
        SERVICES.joystick_handling.maestro_info_from_index.side_effect = {4: input_device, 7: output_device}.get
        bridge = NS(offerProfileDevices=Mock(return_value=(4, 7)), waitForProfileInputDiscovery=Mock())
        SERVICES.ui.axis_calibration = Mock()
        for name in ("push_redraw", "pop_redraw", "push_suspend_save_input", "pop_suspend_save_input"):
            setattr(SERVICES.shared_state, name, Mock())
        CONFIG.get_profile_last_edit_mode = lambda: "Default"
        CONFIG.vjoy_installed = False
        profile_data = NS(
            from_xml=Mock(return_value=False), to_xml=Mock(), get_modes=lambda: ["Default"],
            get_default_start_mode=lambda: "Default", getMappingHash=lambda: "profile-hash",
            setLoaded=Mock(), settings=NS(input_visible_map=True, setAllVisibleDevice=Mock(),
                getVirtualAsInput=lambda device: device is input_device), unload=Mock(), list_vjoy_mappings=lambda: {},
        )
        SERVICES.base_profile = NS(Profile=lambda: profile_data, ProfileImportData=lambda: NS(used_ids=set()))
        self.ui.profile = profile_data
        SERVICES.shared_state.current_profile = None
        self.ui._sanitize_profile = Mock()
        self.ui._update_window_title = Mock()
        self.ui._profile_load_temporary_files = []
        self.ui._device_change_deferred = False
        self.ui._base_path = list(sys.path)
        del self.ui._do_load_profile_internal_worker  # use the production parser method
        paths = list(sys.path)
        results = []
        try:
            with patch.object(SERVICES.maestro, "Maestro", return_value=bridge), \
                 tempfile.NamedTemporaryFile(suffix=".xml", dir=ROOT / "tools") as profile:
                profile.write(b"<profile/>")
                profile.flush()
                self.ui._comparative_file = profile.name + ".comparison"
                self.ui._do_load_profile_ui(profile.name)
                submission = WORK.submit.call_args.kwargs

                def parse():
                    results.append(submission["callback"](submission["args"]))
                    submission["complete_callback"](results[-1], submission["args"])

                worker = threading.Thread(target=parse)
                worker.start()
                worker.join()
                self.assertEqual(results, [None])  # successful worker has no explicit return
                bridge.waitForProfileInputDiscovery.assert_called_once_with()
                profile_data.settings.setAllVisibleDevice.assert_called_once_with(input_device, additive=True)
                self.ui.mode_selector.populate_selector.assert_not_called()
                pump_until(lambda: self.ui._create_tabs_ui.called)
                self.ui._create_tabs_ui.assert_called_once()
                self.ui.mode_selector.populate_selector.assert_called_once()
                self.ui._select_input.assert_not_called()
        finally:
            sys.path[:] = paths


ModeWidgetMethods = load_methods("gremlin/ui/ui_common.py", "ModeWidget", {
    "populate_selector", "select_mode", "_edit_mode_changed_cb", "currentMode",
}, get_mode_list=lambda profile: profile.get_mode_display_list())


class ModeSelector(ModeWidgetMethods):
    edit_mode_changed = QtCore.Signal(str)


class ModeEvents(QtCore.QObject):
    edit_mode_changed = QtCore.Signal(str)
    edit_mode_ui_update = QtCore.Signal(str)
    update_mode_status_bar = QtCore.Signal(str)


class ModeState(NS):
    @property
    def current_mode(self):
        return self.runtime_mode if self.is_running else self.edit_mode


ModeHandler = load_methods("gremlin/event_handler.py", "EventHandler", {
    "change_mode", "_change_mode", "set_edit_mode", "_update_mode_selectors", "current_mode", "edit_mode",
}, EventListener=lambda: SERVICES.event_handler.EventListener())


class EditModeTests(unittest.TestCase):
    def setUp(self):
        previous_state = SERVICES.shared_state
        self.addCleanup(setattr, SERVICES, "shared_state", previous_state)
        if hasattr(SERVICES, "event_handler"):
            self.addCleanup(setattr, SERVICES, "event_handler", SERVICES.event_handler)
        else:
            self.addCleanup(delattr, SERVICES, "event_handler")
        self.profile = NS(
            name="test profile", get_default_mode=lambda: "Default",
            get_modes=lambda: ["Default", "Combat", "Landing"],
            get_mode_display_list=lambda: [("Default", "Default"), ("  Combat", "Combat"), ("    Landing", "Landing")],
            modeExists=lambda mode: mode in ("Default", "Combat", "Landing"),
        )
        SERVICES.shared_state = ModeState(
            profile_loading=False, is_running=False, current_profile=self.profile,
            edit_mode="Default", runtime_mode="Combat", master_mode="Master",
        )
        CONFIG.hide_default_mode = CONFIG.verbose_mode_mode = CONFIG.verbose_mode_ui = False
        CONFIG.mode_change_message = False
        CONFIG.get_profile_last_edit_mode = Mock(return_value="Default")
        CONFIG.set_profile_last_edit_mode = Mock()
        CONFIG.get_last_input = lambda: ("device", None, None)
        self.listener = ModeEvents()
        for name in ("push_input_selection", "pop_input_selection", "select_input", "update_input_state"):
            setattr(self.listener, name, Mock())
        self.handler = ModeHandler()
        self.handler.mode_status_update = NS(emit=Mock())
        SERVICES.event_handler = NS(EventListener=lambda: self.listener, EventHandler=lambda: self.handler)
        self.ui = main_window()
        self.ui.config = CONFIG
        self.ui._tab_device_map = {}
        self.ui._status_bar_last_edit_mode = self.ui._status_bar_last_runtime_mode = None
        self.ui._last_toast_message = None
        self.ui.status_bar_mode_widget = QtWidgets.QLabel(self.ui)
        self.ui.ui.tray_icon = NS(showMessage=Mock())
        self.editor = QtWidgets.QLabel(self.ui)
        self.ui._create_tabs_ui.side_effect = lambda: self.editor.setText(SERVICES.shared_state.edit_mode)
        self.selector = ModeSelector(self.ui)
        self.selector._auto_size = True
        self.selector.edit_mode_selector = QtWidgets.QComboBox(self.selector)
        self.selector.edit_mode_selector.autoSize = Mock()
        self.selector.edit_mode_selector.currentIndexChanged.connect(self.selector._edit_mode_changed_cb)
        self.ui.mode_selector = self.selector
        self.selector.populate_selector(self.profile, "Default")
        self.selector.edit_mode_changed.connect(self.ui._edit_mode_selector_changed)
        self.listener.edit_mode_changed.connect(self.ui._edit_mode_changed)
        self.listener.edit_mode_ui_update.connect(self.ui._edit_mode_update)
        self.listener.update_mode_status_bar.connect(self.ui._update_mode_status_bar)
        self.addCleanup(self.cleanup_widgets)

    def cleanup_widgets(self):
        self.ui.deleteLater()
        self.handler.deleteLater()
        self.listener.deleteLater()
        flush_deletes()

    def test_dropdown_updates_edit_state_editor_and_status_and_survives_refresh(self):
        self.selector.edit_mode_selector.setCurrentIndex(self.selector.edit_mode_selector.findData("Landing"))
        pump_until(lambda: self.editor.text() == "Landing")
        self.assertEqual(SERVICES.shared_state.edit_mode, "Landing")
        self.assertIn("Edit Mode:</b> Landing", self.ui.status_bar_mode_widget.text())
        CONFIG.set_profile_last_edit_mode.assert_called_once_with("Landing")
        self.ui._create_tabs_ui.reset_mock()
        self.ui.refresh()
        pump_until(lambda: self.ui._create_tabs_ui.called)
        self.assertEqual(self.selector.currentMode(), "Landing")
        self.assertEqual(self.editor.text(), "Landing")
        self.assertIn("Edit Mode:</b> Landing", self.ui.status_bar_mode_widget.text())

    def test_repopulate_uses_requested_mode_then_saved_mode_then_default(self):
        CONFIG.get_profile_last_edit_mode.return_value = "Combat"
        for requested, expected in (("Landing", "Landing"), (None, "Combat"), ("deleted", "Combat")):
            with self.subTest(requested=requested):
                self.selector.populate_selector(self.profile, requested)
                self.assertEqual(self.selector.currentMode(), expected)
        CONFIG.get_profile_last_edit_mode.return_value = "deleted"
        self.selector.populate_selector(self.profile)
        self.assertEqual(self.selector.currentMode(), "Default")

    def test_hidden_default_falls_back_to_a_visible_mode_and_emits_once(self):
        CONFIG.hide_default_mode = True
        changed = Mock()
        self.selector.edit_mode_changed.disconnect(self.ui._edit_mode_selector_changed)
        self.selector.edit_mode_changed.connect(changed)
        self.selector.populate_selector(self.profile, "Default", emit=True)
        self.assertEqual(self.selector.currentMode(), "Combat")
        changed.assert_called_once_with("Combat")

    def test_empty_selection_does_not_request_an_invalid_mode(self):
        self.selector.edit_mode_changed.disconnect(self.ui._edit_mode_selector_changed)
        changed = Mock()
        self.selector.edit_mode_changed.connect(changed)
        self.selector.edit_mode_selector.setCurrentIndex(-1)
        changed.assert_not_called()

    def test_mode_status_and_notification_use_edit_or_runtime_mode(self):
        CONFIG.mode_change_message = True
        for running, expected in ((False, "Edit Mode:</b> Landing"), (True, "Runtime Mode:</b> Landing")):
            with self.subTest(running=running):
                SERVICES.shared_state.is_running = running
                self.ui.ui.tray_icon.showMessage.reset_mock()
                self.ui._update_mode_status_bar_ui("Landing")
                self.assertIn(expected, self.ui.status_bar_mode_widget.text())
                self.ui.ui.tray_icon.showMessage.assert_called_once()
                message = self.ui.ui.tray_icon.showMessage.call_args.args[0]
                self.assertIn("Runtime Mode: Landing" if running else "Edit mode: Landing", message)


class Model(QtCore.QObject):
    def __init__(self, items=()):
        super().__init__()
        self.items = list(items)
        self.debug_name = "test model"

    def __iter__(self):
        return iter(self.items)

    def count(self):
        return len(self.items)

    rows = count

    def hashKey(self):
        return hash(tuple(item.id for item in self.items))

    def itemAt(self, index):
        return self.items[index]

    def getFilteredMap(self):
        return enumerate(self.items)


class Editor(QtWidgets.QWidget):
    closed = QtCore.Signal()

    def __init__(self, data, action=False):
        super().__init__()
        self.container = self.action_data = data
        self.text = QtWidgets.QLineEdit(self)
        self.text.setText("unsaved text")
        self.redrawActionSets = Mock()


class Container:
    def __init__(self, identifier):
        self.id = self.name = identifier
        self.created = []

    def widget(self, input_item, container):
        editor = Editor(self)
        self.created.append(editor)
        return editor


ContainerView = load_methods("gremlin/input_item.py", "ContainerView", {
    "_create_ui", "create_ui", "_clear_widgets", "_is_alive", "_show_blank", "_show_content",
    "_redraw_ui", "redraw", "_create_closed_cb",
})
ContainerView.model = property(lambda self: self._model)
ContainerView.input_item = property(lambda self: self._input_item)


class ViewTypes(IntEnum):
    Action = 1
    Conditions = 2


ActionView = load_methods("gremlin/input_item.py", "ActionSetView", {
    "create_ui", "_redraw_ui", "redraw", "_show_blank", "_show_content",
}, ContainerViewTypes=ViewTypes, BasicActionWrapper=lambda widget: Editor(widget.action_data, True),
    ConditionActionWrapperWidget=lambda widget: Editor(widget.action_data, True))
ActionView.model = property(lambda self: self._model)
MappingView = load_methods("gremlin/input_item.py", "InputItemMappingWidget", {"_redraw_ui"})


class IncrementalEditorTests(unittest.TestCase):
    def setUp(self):
        self.container = Container("first")
        self.model = Model([self.container])
        self.view = ContainerView()
        self.view._main_layout = QtWidgets.QVBoxLayout(self.view)
        self.view._input_item = NS(display_name="Button 1")
        self.view._model = self.model
        self.view._redraw_lock = False
        self.view._last_hash = None
        self.view._create_ui()
        self.view._redraw_ui()

    def tearDown(self):
        self.view.deleteLater()
        flush_deletes()

    def test_add_remove_reorder_preserve_existing_container_editor(self):
        original = self.view._widget_map["first"]
        second = Container("second")
        self.model.items.append(second)
        self.view._redraw_ui()
        self.assertIs(self.view._widget_map["first"], original)
        self.assertEqual(len(self.container.created), 1)
        self.assertEqual(original.text.text(), "unsaved text")
        self.model.items.reverse()
        self.view._redraw_ui()
        self.assertIs(self.view._scroll_layout.itemAt(1).widget(), original)
        removed = self.view._widget_map["second"]
        self.model.items.remove(second)
        self.view._redraw_ui()
        flush_deletes(removed)
        self.assertFalse(Shiboken.isValid(removed))
        self.assertIs(self.view._widget_map["first"], original)
        self.assertEqual(self.view._scroll_layout.count(), 2)  # row + one stretch

    def test_replacement_with_same_id_recreates_only_replaced_row(self):
        old = self.view._widget_map["first"]
        replacement = Container("first")
        self.model.items[0] = replacement
        self.view._redraw_ui()
        self.assertIsNot(self.view._widget_map["first"], old)
        self.assertIs(self.view._widget_map["first"].container, replacement)

    def test_explicit_force_still_rebuilds_container_editors(self):
        original = self.view._widget_map["first"]
        self.view._redraw_ui(force=True)
        self.assertIsNot(self.view._widget_map["first"], original)
        self.assertEqual(len(self.container.created), 2)

    def test_mapping_add_retains_toolbar_and_container_view(self):
        mapping = MappingView()
        mapping._input_item = NS(containers=self.model)
        mapping._container_view = self.view
        mapping._drawn_once = True
        mapping._last_container_hash = self.model.hashKey()
        mapping.create_ui = Mock()
        mapping._update_page = Mock()
        self.model.items.append(Container("second"))
        mapping._redraw_ui()
        mapping.create_ui.assert_not_called()
        self.assertIs(mapping._container_view, self.view)
        self.assertEqual(len(self.view._widget_map), 2)
        mapping._redraw_ui(force=True)
        mapping.create_ui.assert_called_once()
        mapping.deleteLater()

    def test_action_add_reorder_remove_and_replacement_retain_others(self):
        view = ActionView()
        view._model = Model([NS(id="a"), NS(id="b")])
        view._stacked_widget = QtWidgets.QStackedWidget(view)
        view._stacked_widget.addWidget(QtWidgets.QWidget())
        view._widget_map = {}
        view._separator = True
        view._drawn_once = False
        view._last_action_hash = None
        view._model_callback_cleaned = False
        view.modelChanged = lambda: False
        view.view_type = ViewTypes.Action
        view._get_action_widget = lambda action: NS(action_data=action)
        view._create_closed_cb = lambda widget: lambda: None
        view._redraw_ui()
        original = dict(view._widget_map)
        separator = view._container_layout.itemAt(0).widget()
        view._model.items.append(NS(id="c"))
        view._redraw_ui()
        self.assertIs(view._widget_map["a"], original["a"])
        view._model.items.reverse()
        view._redraw_ui()
        view._redraw_ui()  # redundant notification must preserve separator order
        self.assertIs(view._container_layout.itemAt(0).widget(), separator)
        self.assertEqual([view._container_layout.itemAt(i).widget().action_data.id for i in range(1, 4)], ["c", "b", "a"])
        view._model.items[1] = NS(id="b")
        view._redraw_ui()
        self.assertIsNot(view._widget_map["b"], original["b"])
        self.assertIs(view._widget_map["a"], original["a"])
        view._model.items.pop()
        view._redraw_ui()
        self.assertNotIn("a", view._widget_map)
        self.assertEqual(view._container_layout.count(), 3)
        view.deleteLater()


class StateListItem:
    def __init__(self, key):
        self.key = self.id = self.display_name = self.input_name = key
        self.device_guid = self.device_name = "state-device"
        self.device_type = self.input_type = "state"
        self.input_id = self
        self.is_axis = False
        self.is_button = True
        self.description = ""

    def setInputWidget(self, widget):
        self.widget = widget


class StateListCard(QtWidgets.QWidget):
    edit = QtCore.Signal(object)
    edit_curve = QtCore.Signal()
    delete_curve = QtCore.Signal()
    closed = QtCore.Signal(object)

    def __init__(self, item, index, parent):
        super().__init__(parent)
        self.input_item, self.index = item, index
        self.selected = False
        self.callbacks = []

    def addSelectionChangeCallback(self, callback):
        self.callbacks.append(callback)

    def _set_selected_ui(self, selected, emit=True):
        self.selected = selected
        if emit:
            self.trigger()

    setSelected = _set_selected_ui

    def trigger(self):
        for callback in self.callbacks:
            callback(self)

    create_action_icons = setDescription = _update_container_id = lambda self, *args: None


FilteredInputView = load_methods("gremlin/input_item.py", "InputItemListView", {
    "create_ui", "itemAt", "indexOf", "getSelectedItem", "getSelectedWidget", "widget",
    "selectItemAt", "selectInputItemAt", "_select_item_ui", "_deselect_all_ui",
    "_fireSelectionChangeCallbacks", "_handle_widget_selection_changed", "_execute_widget_selection_changed",
}, InputItem=StateListItem, InputItemWidget=StateListCard,
    InputIdentifier=lambda *args, **kwargs: NS(**kwargs), time=time)
FilteredInputView.model = property(lambda self: self._model)
FilteredInputTab = load_methods("gremlin/input_item.py", "BaseDeviceTabWidget", {
    "_handle_input_item_selected", "_handle_input_item_selected_ui", "_select_input_item_index_ui",
})


InputScrollView = load_methods("gremlin/input_item.py", "InputItemListView", {
    "widget", "_scroll_to_item_ui", "_prepare_scroll_to_item_ui", "_flush_scroll_to_item_ui",
})


class InputScrollTests(unittest.TestCase):
    def setUp(self):
        self.view = InputScrollView()
        self.view._widget_map = {}
        self.view._pending_scroll_widget = None
        self.area = QtWidgets.QScrollArea(self.view)
        self.area.setWidgetResizable(True)
        content = QtWidgets.QWidget()
        self.view._scroll_layout = QtWidgets.QVBoxLayout(content)
        self.view._scroll_area = self.area
        self.area.setWidget(content)
        self.stack = QtWidgets.QStackedWidget(self.view)
        self.stack.addWidget(QtWidgets.QLabel("No matching inputs"))
        self.stack.addWidget(self.area)
        self.stack.setCurrentWidget(self.area)
        QtWidgets.QVBoxLayout(self.view).addWidget(self.stack)
        self.view.resize(240, 180)
        self.add_row()
        self.view.show()
        APP.processEvents()

    def tearDown(self):
        self.view.deleteLater()
        flush_deletes()

    def add_row(self):
        row = QtWidgets.QLabel("Input")
        row.setFixedHeight(36)
        row.index = len(self.view._widget_map)
        self.view._widget_map[row.index] = row
        self.view._scroll_layout.addWidget(row)
        return row

    def assert_row_in_viewport(self, row):
        viewport = self.area.viewport()
        top = row.mapTo(viewport, QtCore.QPoint()).y()
        self.assertGreaterEqual(top, 0)
        self.assertLessEqual(top + row.height(), viewport.height())

    def test_scroll_after_rebuild_waits_for_qt_geometry(self):
        self.assertEqual(self.area.verticalScrollBar().maximum(), 0)
        rows = [self.add_row() for _ in range(20)]
        target = rows[-1]
        self.view._scroll_to_item_ui(target)
        self.assertIs(self.view._pending_scroll_widget, target)

        pump_until(lambda: self.view._pending_scroll_widget is None)
        self.assertGreater(self.area.verticalScrollBar().value(), 0)
        self.assert_row_in_viewport(target)

    def test_scroll_after_view_switches_from_blank_to_filtered_rows(self):
        self.stack.setCurrentIndex(0)
        target = [self.add_row() for _ in range(20)][-1]
        self.view._scroll_to_item_ui(target)
        self.stack.setCurrentWidget(self.area)

        pump_until(lambda: self.view._pending_scroll_widget is None)
        self.assert_row_in_viewport(target)

    def test_latest_scroll_request_uses_viewport_coordinates(self):
        rows = [self.add_row() for _ in range(20)]
        APP.processEvents()
        bar = self.area.verticalScrollBar()
        bar.setValue(bar.maximum())
        self.view._scroll_to_item_ui(rows[0])
        self.view._scroll_to_item_ui(rows[8])

        pump_until(lambda: self.view._pending_scroll_widget is None)
        self.assert_row_in_viewport(rows[8])

    def test_pending_scroll_ignores_a_row_removed_during_refresh(self):
        rows = [self.add_row() for _ in range(20)]
        APP.processEvents()
        target = rows[-1]
        self.view._scroll_to_item_ui(target)
        del self.view._widget_map[target.index]

        pump_until(lambda: self.view._pending_scroll_widget is None)
        self.assertEqual(self.area.verticalScrollBar().value(), 0)


class FilteredStateSelectionTests(unittest.TestCase):
    def setUp(self):
        CONFIG.verbose_mode_inputs = CONFIG.debug_ui = False
        SERVICES.shared_state.is_running = False
        SERVICES.shared_state.edit_mode = "Default"
        SERVICES.event_handler = NS(Event=type("Event", (), {}), EventListener=Mock())
        SERVICES.joystick_handling = NS(getDevice=lambda guid: NS(name=guid))
        self.items = [StateListItem(key) for key in ("alpha", "bravo", "charlie")]
        self.visible = list(self.items)
        self.view = FilteredInputView()
        self.view._model = NS(
            # The model deliberately keeps its unfiltered accessor distinct.
            itemAt=lambda index: self.items[index] if 0 <= index < len(self.items) else None,
            filteredItemAt=lambda index, filter="default": self.visible[index] if 0 <= index < len(self.visible) else None,
            getFilteredMap=lambda filter="default": enumerate(self.visible),
            isIndexVisible=lambda index: 0 <= index < len(self.items),
            indexOf=lambda item, filter="default": self.visible.index(item) if item in self.visible else -1,
        )
        self.view._current_index = self.view._requested_selected_index = -1
        self.view._last_selected_widget = None
        self.view._widget_map, self.view._input_item_map = {}, {}
        self.view._cached_rows, self.view.row_cache_limit = {}, 0
        self.view._selection_change_callbacks = []
        self.view.item_selected = Mock()
        self.view._scroll_area = QtWidgets.QScrollArea(self.view)
        self.view._scroll_layout = QtWidgets.QVBoxLayout(self.view)
        self.view._scroll_spacer_widget = None
        self.view.filter, self.view.paginated = "default", False
        self.view.pageRange = lambda: (0, len(self.visible))
        self.view.custom_widget_handler = lambda view, index, identifier, item, parent: StateListCard(item, index, self.view)
        self.view.redraw = self.view.create_ui
        self.view.showBlank = self.view.showContent = self.view._ensure_visible_ui = Mock()
        self.view.ensureVisibleIndex = Mock()
        for name in ("_create_edit_callback", "_create_edit_curve_callback", "_create_delete_curve_callback", "_create_closed_callback"):
            setattr(self.view, name, lambda item: lambda *args: None)

        self.tab = FilteredInputTab()
        self.tab._input_item_list_view = self.view
        self.tab._last_selected_input_item = None
        self.tab.device_guid, self.tab._ui_loading = "state-device", True
        self.mapping = QtWidgets.QLabel(self.tab)
        self.tab._select_input_item_mapping_widget_ui = lambda item: self.mapping.setText(item.key)
        self.tab._update_container_view_blank_message_ui = Mock()
        self.view._selection_change_callbacks.append(self.tab._handle_input_item_selected)
        self.view.create_ui()
        self.assertEqual(self.mapping.text(), "alpha")

    def tearDown(self):
        self.view.deleteLater()
        self.tab.deleteLater()
        flush_deletes()

    def test_filter_replacing_selected_row_refreshes_mapping(self):
        self.visible[:] = self.items[1:]
        self.view.create_ui()
        self.assertEqual(self.mapping.text(), "bravo")
        self.assertIs(self.view._last_selected_widget, self.view.widget(0))
        self.assertIs(self.view.getSelectedItem(), self.items[1])

    def test_programmatic_selection_uses_filtered_row(self):
        self.visible[:] = self.items[1:]
        self.view.create_ui()
        self.tab._select_input_item_index_ui(1)
        self.assertEqual(self.mapping.text(), "charlie")
        self.assertIs(self.view.getSelectedItem(), self.items[2])

    def test_click_on_replacement_at_same_row_refreshes_mapping(self):
        old_widget = self.view.widget(0)
        replacement = StateListCard(self.items[1], 0, self.view)
        replacement.selected = True
        self.view._widget_map[0] = replacement
        self.view._handle_widget_selection_changed(replacement)
        self.assertEqual(self.mapping.text(), "bravo")
        self.assertFalse(old_widget.selected)
        self.assertIs(self.view._last_selected_widget, replacement)

    def test_clearing_filter_refreshes_mapping_at_same_row(self):
        self.visible[:] = self.items[2:]
        self.view.create_ui()
        self.assertEqual(self.mapping.text(), "charlie")
        self.visible[:] = self.items
        self.view.create_ui()
        self.assertEqual(self.mapping.text(), "alpha")
        self.assertIs(self.view._last_selected_widget, self.view.widget(0))

    def test_unchanged_redraw_preserves_selection_without_mapping_rebuild(self):
        original = self.view.widget(0)
        self.tab._select_input_item_mapping_widget_ui = Mock()
        self.view.create_ui()
        self.assertIs(self.view.widget(0), original)
        self.assertTrue(original.selected)
        self.tab._select_input_item_mapping_widget_ui.assert_not_called()

    def test_force_reselection_keeps_current_card_selected(self):
        self.view._select_item_ui(0, force=True)
        self.assertTrue(self.view.widget(0).selected)
        self.assertEqual(self.mapping.text(), "alpha")

    def test_filtered_out_row_cannot_be_selected_by_source_index(self):
        self.visible[:] = self.items[2:]
        self.view.create_ui()
        self.view._select_item_ui(1)
        self.assertEqual(self.mapping.text(), "charlie")
        self.assertIs(self.view.getSelectedItem(), self.items[2])


class OverlayLifecycleSignals:
    profile_loaded = Signal()
    profile_unloaded = Signal()
    profile_start = Signal()
    profile_stop = Signal()
    profile_stopped = Signal()


def load_overlay_lifecycle():
    guard_namespace = dict(QtCore=QtCore, Shiboken=Shiboken, gremlin=SERVICES)
    guard = ast.parse((ROOT / "gremlin/ui/obs_overlay/qt_guard.py").read_bytes())
    exec(compile(ast.Module(body=[node for node in guard.body if isinstance(node, ast.FunctionDef)],
                            type_ignores=[]), "qt_guard.py", "exec"), guard_namespace)
    designer_type = load_methods("gremlin/ui/obs_overlay/designer.py", "OverlayDesignerWidget", {
        "_on_profile_runtime_changed", "_apply_runtime_lock", "_cleanup_ui", "showEvent", "hideEvent",
    }, alive=guard_namespace["alive"], on_ui=guard_namespace["on_ui"])
    # Use the constructor's actual signal wiring without constructing device,
    # palette, inspector or profile services.
    source = ast.parse((ROOT / "gremlin/ui/obs_overlay/designer.py").read_bytes())
    designer = next(node for node in source.body if getattr(node, "name", None) == "OverlayDesignerWidget")
    constructor = next(node for node in designer.body if getattr(node, "name", None) == "__init__")
    hooks = next(node for node in constructor.body if isinstance(node, ast.Try) and any(
        isinstance(child, ast.Attribute) and child.attr == "profile_start" for child in ast.walk(node)
    ))
    binder = ast.parse("def bind_profile_hooks(self):\n    pass").body[0]
    binder.body = [hooks]
    namespace = dict(gremlin=SERVICES)
    exec(compile(ast.fix_missing_locations(ast.Module(body=[binder], type_ignores=[])),
                 "designer.py", "exec"), namespace)
    designer_type.bind_profile_hooks = namespace["bind_profile_hooks"]
    return designer_type


OverlayLifecycleDesigner = load_overlay_lifecycle()


class OverlayRuntimeLockTests(unittest.TestCase):
    def setUp(self):
        SERVICES.shared_state.is_running = False
        self.listener = OverlayLifecycleSignals()
        SERVICES.event_handler = NS(EventListener=lambda: self.listener)
        self.designer = OverlayLifecycleDesigner()
        self.designer._overlay_manager = None
        self.designer.scene = NS(dirty=False, changed=Mock(), selection_changed=Mock())
        self.designer.canvas = QtWidgets.QWidget(self.designer)
        self.designer.canvas.attach_bus = Mock()
        self.designer.canvas.detach_bus = Mock()
        self.designer.canvas.detach_from_scene = Mock()
        self.controls = []
        for attr in ("_palette_panel", "inspector", "_page_bar_widget", "_selection_pane",
                     "_interactive_box", "_vars_btn", "_undo_btn", "_redo_btn"):
            widget = QtWidgets.QPushButton("Edit", self.designer)
            setattr(self.designer, attr, widget)
            self.controls.append(widget)
        self.designer.inspector.rebuild = Mock()
        self.designer.inspector._detach_scene = Mock()
        self.designer._control_button = QtWidgets.QPushButton(self.designer)
        self.designer._action_banner = QtWidgets.QWidget(self.designer)
        self.designer._action_banner.set_content = Mock()
        self.designer._hints_box = QtWidgets.QCheckBox(self.designer)
        self.designer._hints_box.setChecked(True)
        self.designer.refresh_profile_title = Mock()
        self.designer._on_scene_ui = Mock()
        self.designer._refresh_action_banner = Mock()
        self.designer._refresh_overlay_button = Mock()
        self.designer._initial_layout_pass = Mock()
        self.designer.bind_profile_hooks()

    def tearDown(self):
        SERVICES.shared_state.is_running = False
        self.designer._cleanup_ui()
        self.designer.deleteLater()
        flush_deletes()

    def start_profile(self):
        SERVICES.shared_state.is_running = True
        self.listener.profile_start.emit()
        self.assertTrue(all(not widget.isEnabled() for widget in self.controls))

    def stop_profile(self, check_locked=True):
        # Match CodeRunner.stop: the initial stop signal still has runtime
        # callbacks active; completion follows the is_running reset.
        self.listener.profile_stop.emit()
        if check_locked:
            self.assertTrue(all(not widget.isEnabled() for widget in self.controls))
        SERVICES.shared_state.is_running = False
        self.listener.profile_stopped.emit()

    def test_visible_designer_unlocks_on_completed_stop_without_tab_switch(self):
        self.designer.show()
        self.start_profile()
        self.designer.canvas.attach_bus.reset_mock()
        self.stop_profile()
        self.assertTrue(all(widget.isEnabled() for widget in self.controls))
        self.designer.canvas.attach_bus.assert_called_once()
        self.designer._refresh_action_banner.assert_called()

    def test_hidden_designer_unlocks_and_resumes_preview_when_shown(self):
        self.start_profile()
        self.stop_profile()
        self.assertTrue(all(widget.isEnabled() for widget in self.controls))
        self.designer.canvas.attach_bus.assert_not_called()
        self.designer.show()
        self.assertTrue(self.designer.inspector.isEnabled())
        self.designer.canvas.attach_bus.assert_called()

    def test_worker_stop_delivers_unlock_on_gui_thread(self):
        self.designer.show()
        self.start_profile()
        self.designer.canvas.attach_bus.reset_mock()
        threads = []
        self.designer.canvas.attach_bus.side_effect = lambda: threads.append(QtCore.QThread.isMainThread())
        worker = threading.Thread(target=lambda: self.stop_profile(check_locked=False))
        worker.start()
        worker.join()
        pump_until(lambda: all(widget.isEnabled() for widget in self.controls))
        self.assertEqual(threads, [True])

    def test_repeated_start_stop_restores_same_controls(self):
        self.designer.show()
        for _ in range(3):
            self.start_profile()
            self.stop_profile()
            self.assertTrue(all(widget.isEnabled() for widget in self.controls))
        self.assertIs(self.designer.inspector, self.controls[1])

    def test_cleanup_disconnects_completion_hook(self):
        self.designer._cleanup_ui()
        self.designer._apply_runtime_lock = Mock()
        self.listener.profile_start.emit()
        self.listener.profile_stopped.emit()
        self.designer._apply_runtime_lock.assert_not_called()


class ActionProfileLifecycleTests(unittest.TestCase):
    def test_actions_disconnect_runtime_signals_and_reconnect_once(self):
        from psygnal import Signal as ProfileSignal

        class Listener:
            profile_start = ProfileSignal()
            profile_started = ProfileSignal()
            profile_stop = ProfileSignal()
            profile_after_start = ProfileSignal()

        action_type = load_methods("gremlin/input_item.py", "AbstractAction", {
            "hook", "unhook", "profile_start", "profile_started", "profile_stop", "profile_post_start",
        })
        listener = Listener()
        action = action_type()
        action._hooked = False
        signal_names = ("profile_start", "profile_started", "profile_stop", "profile_after_start")
        slot_names = (*signal_names[:3], "profile_post_start")
        for slot in slot_names:
            setattr(action, slot, Mock())

        with patch.object(SERVICES, "event_handler", NS(EventListener=lambda: listener), create=True):
            action.unhook()
            for expected_calls in (1, 2):
                action.hook()
                action.hook()
                for signal in signal_names:
                    getattr(listener, signal).emit()
                action.unhook()
                action.unhook()
                for signal in signal_names:
                    getattr(listener, signal).emit()
                self.assertEqual([getattr(action, name).call_count for name in slot_names], [expected_calls] * 4)
        action.deleteLater()
        flush_deletes()


class RunnerStopTests(unittest.TestCase):
    def test_completed_stop_notifies_after_runtime_cleanup_without_full_refresh(self):
        listener, handler, context = Mock(), Mock(), Mock()
        SERVICES.event_handler = NS(EventListener=lambda: listener, EventHandler=lambda: handler)
        SERVICES.input_devices = Mock()
        SERVICES.plugin_manager = Mock()
        SERVICES.joystick_handling = Mock()
        SERVICES.windows_event_hook = Mock()
        SERVICES.macro = Mock()
        SERVICES.execution_graph = NS(ExecutionContext=lambda: context)
        SERVICES.shared_state.is_running = True
        SERVICES.shared_state.edit_mode = "Default"
        observations = []
        listener.profile_stopped.emit.side_effect = lambda: observations.append((
            SERVICES.shared_state.is_running, context.clear.called,
        ))
        runner_type = load_methods("gremlin/code_runner.py", "CodeRunner", {"stop"},
                                   vjoy=Mock(), sendinput=Mock(), close_maestro_output=Mock(), sync_publisher_with_runtime=Mock(),
                                   perf_counter=Mock(side_effect=(0, 0.1, 0.2, 1.3, 1.4, 1.5, 1.6, 1.7)))
        runner = runner_type()
        runner._stop_bitfocus = Mock()
        runner._multimode_functors = []
        runner._startup_profile = None
        runner.event_handler = handler
        with self.assertLogs("ui-refresh-checks", level="WARNING") as logs:
            runner.stop()
        self.assertIn("component stop callbacks 1.100s", logs.output[0])
        self.assertEqual(observations, [(False, True)])
        listener.request_ui_refresh.emit.assert_not_called()
        listener.profile_unhook.emit.assert_called_once()
        listener.runtime_mode_changed.disconnect.assert_called_once_with(SERVICES.input_devices.mode_registry.runtime_mode_changed)
        runner.deleteLater()
        flush_deletes()


if __name__ == "__main__":
    unittest.main()
