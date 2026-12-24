"""Joystick hats retain their native events and expose one button per position."""

import unittest
from queue import SimpleQueue
from types import SimpleNamespace
from unittest.mock import Mock, patch

import gremlin.base_profile as profile
import dinput
from gremlin import joystick_handling, shared_state
from gremlin.event_handler import EventListener
from gremlin.input_types import InputType
from gremlin.types import DeviceType

BUTTON = InputType.JoystickButton
HAT = InputType.JoystickHat


class HatButtonTests(unittest.TestCase):
    def setUp(self):
        device = self.device = dinput.DeviceSummary()
        device.device_guid = "11111111-2222-3333-4444-555555555555"
        device.device_type = DeviceType.Joystick
        device.hat_count = 2
        self.enterContext(patch.object(joystick_handling, "getDevice", return_value=device))
        self.enterContext(patch.object(joystick_handling, "get_device", return_value=device))

    def test_ids_names_and_polling(self):
        device = self.device
        device.button_count = 2
        self.assertEqual(list(device.get_button_input_ids()), [1, 2])
        self.assertEqual(device.get_mappable_button_ids(), [1, 2, *range(1000, 1009), *range(2000, 2009)])
        self.assertEqual(device.get_button_name(1002), "Hat 1 North-East")
        self.assertIsNone(device.hat_button_position(1009))
        self.assertIsNone(device.hat_button_position(3000))
        device.setButtonCallback(Mock(side_effect=AssertionError("physical button read")))
        for offset, raw in enumerate([-1, *range(0, 36000, 4500)]):
            device.setHatCallback(lambda index: raw if index == 2 else -1)
            self.assertTrue(joystick_handling.get_button(device, 2000 + offset))
            self.assertFalse(device.get_button(2000 + (offset + 1) % 9))
            self.assertTrue(device.get_button(1000))

    def test_native_events_and_button_edges(self):
        self.enterContext(patch.object(joystick_handling, "joystick_initialized", return_value=True))
        self.enterContext(patch.object(shared_state, "is_joystick_suspended", False))
        listener = EventListener.klass.__new__(EventListener.klass)
        listener._verbose_dinput = listener._verbose_dinput_extra = False
        listener._event_queue = SimpleQueue()
        listener._hat_state = {}
        listener._dinput_event_filter = lambda *_: False
        for raw in [0, 0, 13500, -1, -1]:
            listener.process_joystick_input(SimpleNamespace(
                device_guid=self.device.device_guid, input_type=dinput.InputType.Hat, input_index=2, value=raw,
            ))
        events = []
        while not listener._event_queue.empty():
            events.append(listener._event_queue.get())
        self.assertEqual([(e.value, e.is_pressed) for e in events if e.event_type == HAT], [
            ((0, 0), False), ((0, 1), True), ((0, 1), False),
            ((1, -1), True), ((1, -1), False), ((0, 0), True),
        ])
        buttons = [e for e in events if e.event_type == BUTTON]
        self.assertEqual([(e.identifier, e.is_pressed) for e in buttons], [
            (2000, False), (2001, True), (2001, False), (2004, True), (2004, False), (2000, True),
        ])
        for event in buttons:
            self.assertIs(event.value, event.is_pressed)
            self.assertEqual(event.getInputType(), BUTTON)
            self.assertEqual(event.device_guid, self.device.device_guid)

    def test_virtual_and_directinput_reports_share_position_state(self):
        listener = EventListener.klass.__new__(EventListener.klass)
        listener._hat_state = {}
        guid = self.device.device_guid
        self.assertEqual(len(listener._hat_transition(guid, 1, (0, -1), True)), 2)
        self.assertFalse(listener._hat_transition(guid, 1, (0, -1), True))
        release, press = listener._hat_transition(guid, 1, (0, 0), True)
        self.assertEqual((release.value, release.is_pressed), ((0, -1), False))
        self.assertEqual((press.value, press.is_pressed), ((0, 0), True))

    def test_sparse_loopback_positions_follow_the_hat_guid(self):
        from lxml import etree
        from gremlin.ui.loopback import Loopback

        loopback = Loopback()
        loopback.add(HAT, "First")
        loopback.add(HAT, "View")
        loopback.remove([(HAT, 1)])
        self.assertEqual(loopback.device.get_mappable_button_ids(), list(range(2000, 2009)))
        root = etree.fromstring(f"""<profile><devices><device device-guid="{loopback.device.device_guid}">
            <mode><button id="2007"/></mode></device></devices></profile>""")
        loopback.annotate_references(root)
        definitions = loopback.to_xml()
        definitions.find("hat").set("id", "31")
        restored = Loopback()
        restored.from_xml(definitions)
        restored.resolve_references(root)
        self.assertEqual(root.find(".//button").get("id"), "31007")

    def test_profile_preserves_existing_mappings(self):
        guid = self.device.device_guid
        existing = object()
        mode = SimpleNamespace(config={HAT: {1: existing}, BUTTON: {1003: existing}})
        owner = SimpleNamespace(devices={guid: SimpleNamespace(modes={"Default": mode})},
                                _joystick_inputs_loaded={}, get_modes=lambda: ["Default"])
        profile.Profile.ensureInputItems(owner, guid)
        self.assertIs(mode.config[HAT][1], existing)
        self.assertIs(mode.config[BUTTON][1003], existing)
        self.assertEqual(set(mode.config[BUTTON]), set(self.device.get_mappable_button_ids()))
        self.assertEqual(set(mode.config[HAT]), {1, 2})

    def test_navigation_selects_only_the_new_button_and_respects_filters(self):
        import gremlin.ui.input_viewer  # initialize the viewer before importing the main window
        from gremlinEx import GremlinUi

        self.enterContext(patch.object(shared_state, "is_highlighting_suspended", return_value=False))
        bus = self.enterContext(patch("gremlin.event_handler.EventListener")).return_value
        bus.get_shifted_state.return_value = False
        owner = Mock()
        self.enterContext(patch.object(shared_state, "current_profile", owner))
        owner.settings.getInputVisible.return_value = True
        ui = Mock(is_button_highlighting=True)
        ui.config.highlight_hat_center = True
        ui._tabswitch_needed.return_value = False
        ui._find_tab_index.return_value = 0
        ui.config.filter_auto_unhide = False
        listener = EventListener.klass.__new__(EventListener.klass)
        listener._hat_state = {}
        listener._event_queue = SimpleQueue()
        guid = self.device.device_guid

        def move(position):
            ui._select_input_handler.reset_mock()
            listener.queueJoystickEventList(listener._hat_transition(guid, 1, position, False))
            while not listener._event_queue.empty():
                GremlinUi._button_state_change(ui, listener._event_queue.get())

        for position, button in [((0, 1), 1001), ((-1, 1), 1008), ((0, 0), 1000)]:
            move(position)
            ui._select_input_handler.assert_called_once_with(guid, BUTTON, button, force_update=True, force_switch=True)
        ui.config.highlight_hat_center = False
        move((1, 1))
        ui._select_input_handler.assert_called_once_with(guid, BUTTON, 1002, force_update=True, force_switch=True)
        owner.settings.getInputVisible.reset_mock()
        move((0, 0))
        ui._select_input_handler.assert_not_called()
        owner.settings.getInputVisible.assert_not_called()
        owner.settings.setInputVisible.assert_not_called()
        ui.config.highlight_hat_center = True
        owner.settings.getInputVisible.side_effect = lambda device, kind, index: kind == HAT
        move((1, 0))
        ui._select_input_handler.assert_called_once_with(guid, HAT, 1, force_update=True, force_switch=True)
        ui.config.filter_auto_unhide = True
        move((0, -1))
        owner.settings.setInputVisible.assert_called_once_with(guid, BUTTON, 1005, True, emit=True)
        ui._select_input_handler.assert_called_once_with(guid, BUTTON, 1005, force_update=True, force_switch=True)
        ui.is_button_highlighting = False
        move((0, 0))
        ui._select_input_handler.assert_not_called()
        ui.is_button_highlighting = True
        ui.config.highlight_autoswitch = False
        ui._tabswitch_needed.return_value = True
        move((0, 1))
        ui._select_input_handler.assert_not_called()

    def test_filter_dialog_toggles_individual_positions(self):
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest
        from PySide6.QtWidgets import QApplication
        from gremlin import config, util
        from gremlin.ui.joystick_device import JoystickFilterDialog
        from gremlin.ui.loopback import Loopback

        app = QApplication.instance() or QApplication(["hat-filter-test", "-platform", "offscreen"])
        self.enterContext(patch.object(config.Configuration(), "save"))
        self.enterContext(patch.object(util, "is_ui_thread", return_value=True))
        owner = Mock(devices={})
        owner.isInputMapped.return_value = False
        self.enterContext(patch.object(shared_state, "current_profile", owner))
        with patch.object(profile.Settings, "reset"):
            owner.settings = profile.Settings(owner)
        loopback = Loopback()
        loopback.add(HAT, "View")
        device = loopback.device
        with patch.object(joystick_handling, "getDevice", return_value=device):
            dialog = JoystickFilterDialog(device.device_guid)
            try:
                buttons = dialog._input_widgets[BUTTON]
                self.assertEqual(set(buttons), set(range(1000, 1009)))
                self.assertEqual(buttons[1000].text(), "View Center")
                self.assertEqual(buttons[1000].toolTip(), "View Center")
                self.assertTrue(buttons[1000].isChecked())
                layout = dialog._flow_layouts[BUTTON]
                normal = [layout.itemAt(i).widget() for i in range(layout.count())]
                dialog.sort_mode.setCurrentIndex(1)
                self.assertTrue(dialog.friendly_sort)
                self.assertEqual([layout.itemAt(i).widget() for i in range(layout.count())],
                                 sorted(normal, key=lambda button: button.text().casefold()))
                dialog.sort_mode.setCurrentIndex(0)
                self.assertEqual([layout.itemAt(i).widget() for i in range(layout.count())], normal)
                QTest.mouseClick(buttons[1000], Qt.MouseButton.LeftButton)
                app.processEvents()
                self.assertFalse(owner.settings.getInputVisible(device.device_guid, BUTTON, 1000))
                self.assertTrue(owner.settings.getInputVisible(device.device_guid, BUTTON, 1001))
                self.assertTrue(owner.settings.getInputVisible(device.device_guid, HAT, 1))
            finally:
                dialog.close()

    def test_filter_hat_only_device(self):
        device = self.device
        config = self.enterContext(patch("gremlin.config.Configuration")).return_value
        config.device_filter_max_axis = config.device_filter_max_button = 0
        config.device_filter_max_hat = 2
        config.verbose_mode_filter = config.verbose_mode_ui = False
        owner = Mock()
        owner.isInputMapped.return_value = False
        with patch.object(profile.Settings, "reset"):
            settings = profile.Settings(owner)
        guid = device.device_guid
        settings.setFilterDefaults(guid)
        self.assertEqual(settings.getVisibleInputCounts(guid, BUTTON), 18)
        owner.isInputMapped.return_value = True
        settings.setInputVisible(guid, BUTTON, 1000, False)
        visible = settings.getInputFilter(guid)[device.device_id]
        self.assertNotIn(1000, visible[BUTTON])
        self.assertIn(1001, visible[BUTTON])
        self.assertIn(1, visible[HAT])
        settings.setInputTypeVisibleDevice(device, BUTTON, False)
        self.assertEqual(settings.getVisibleInputCounts(guid, BUTTON), 0)
        settings.setAllVisibleDevice(device)
        self.assertEqual(settings.getVisibleInputCounts(guid, BUTTON), 18)

class HatHighlightTests(unittest.TestCase):
    def test_global_center_highlight_option(self):
        from PySide6.QtWidgets import QApplication, QDialog, QTabWidget
        from gremlin.config import Configuration
        from gremlin.ui.dialogs import OptionsDialog

        app = QApplication.instance() or QApplication(["hat-options-test", "-platform", "offscreen"])
        config = Configuration()
        self.enterContext(patch.object(config, "_data", {**config._data, "highlight_input_buttons": True}))
        config._data.pop("highlight_hat_center", None)
        save = self.enterContext(patch.object(config, "save"))
        config.highlight_enabled = True
        self.assertFalse(config.highlight_hat_center)
        dialog = OptionsDialog.__new__(OptionsDialog)
        QDialog.__init__(dialog)
        self.addCleanup(dialog.deleteLater)
        dialog.config = config
        dialog.tab_container = QTabWidget(dialog)
        dialog._create_ui_options_page()
        dialog._update_highlight_options()
        center = dialog.highlight_hat_center
        self.assertFalse(center.isChecked())
        self.assertTrue(center.isEnabled())
        save.reset_mock()
        center.click()
        self.assertTrue(config.highlight_hat_center)
        save.assert_called_once()
        dialog.highlight_input_buttons.click()
        self.assertFalse(center.isEnabled())
        dialog.highlight_input_buttons.click()
        self.assertTrue(center.isEnabled())
        self.assertTrue(center.isChecked())
        dialog.highlight_enabled.click()
        self.assertFalse(center.isEnabled())
        app.processEvents()

    def test_loopback_indicator_and_selection_follow_each_position(self):
        from PySide6.QtWidgets import QApplication
        from gremlin import config, util
        from gremlin.event_handler import JoystickEventProcessor
        from gremlin.ui import input_viewer, mode_device
        from gremlin.ui.loopback.tab import LoopbackTab
        from gremlinEx import GremlinUi

        app = QApplication.instance() or QApplication(["hat-highlight-test", "-platform", "offscreen"])
        self.enterContext(patch.object(profile.Profile, "initialize_regular_devices"))
        self.enterContext(patch.object(mode_device, "ensureMasterInputItems"))
        self.enterContext(patch.object(mode_device, "ensureModeInputItems"))
        self.enterContext(patch.object(config.Configuration(), "save"))
        self.enterContext(patch.object(util, "is_ui_thread", return_value=True))
        self.enterContext(patch.object(util, "InvokeUiMethod", side_effect=lambda callback, *args: callback(*args)))
        owner = profile.Profile()
        self.enterContext(patch.object(shared_state, "current_profile", owner))
        self.enterContext(patch.object(shared_state, "is_highlighting_suspended", return_value=False))
        loop = owner.loopback
        loop.add(HAT, "View")
        tab = LoopbackTab(loop.device, owner, "Default")
        self.addCleanup(tab.close)
        self.addCleanup(tab._cleanup_ui)
        tab.ensureLoaded()
        tab.show()
        app.processEvents()
        items = {(i.input_type, i.input_id): i for i in tab.model.unfilteredItemsList()}
        self.assertEqual(len(items), 10)
        self.assertEqual(items[BUTTON, 1001].input_name, "View North")

        from gremlin.ui.ui_common import QIconLabel
        from vjoy.vjoy import Hat

        expected = QIconLabel()
        self.addCleanup(expected.deleteLater)
        for offset, direction in enumerate(util.hat_tuples()):
            row = tab.getInputWidget(items[BUTTON, 1000 + offset])
            expected.setIcon(Hat.getEightDirectionsIconMap()[direction])
            actual = row._title_text_widget._icon_widget.pixmap()
            self.assertFalse(actual.isNull())
            self.assertEqual(actual.toImage(), expected._icon_widget.pixmap().toImage(), direction)

        ui = Mock(is_button_highlighting=True)
        ui.config.highlight_hat_center = True
        ui._tabswitch_needed.return_value = False
        ui._find_tab_index.return_value = 0

        def select(guid, kind, index, **kwargs):
            tab.selectInputItemIndex(tab.indexOf(items[kind, index]), force=True)

        self.enterContext(patch.object(shared_state, "ui", ui))
        ui._select_input_handler.side_effect = select
        events = []
        self.enterContext(patch.object(EventListener(), "get_shifted_state", return_value=False))
        with patch.object(EventListener(), "_event_queue", create=True) as queue:
            queue.put.side_effect = events.append
            for direction, button, selected, highlight_center in [
                ((0, 1), 1001, 1001, False),
                ((0, 0), 1000, 1001, False),
                ((1, 1), 1002, 1002, True),
                ((0, 0), 1000, 1000, True),
            ]:
                ui.config.highlight_hat_center = highlight_center
                loop.write(HAT, 1, direction)
                while events:
                    event = events.pop(0)
                    JoystickEventProcessor().process_event_ui(event)
                    GremlinUi._button_state_change(ui, event)
                app.processEvents()
                self.assertIs(tab.getSelectedInputItem(), items[BUTTON, selected])
                for index in range(1000, 1003):
                    indicator = tab.getInputWidget(items[BUTTON, index]).button_repeater_widget
                    self.assertEqual(indicator._last_state_value, index == button)
