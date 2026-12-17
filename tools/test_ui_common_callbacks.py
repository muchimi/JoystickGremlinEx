"""Offscreen tests for the shared widgets' callback contracts."""

import sys
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from PySide6 import QtWidgets

from gremlin import base_profile  # noqa: F401 -- initialize GEX before importing widgets
from gremlin.input_types import InputType
from gremlin.ui.ui_common import (
    InputListenerWidget,
    QDataCheckbox,
    QDataIPLineEdit,
    QDataPushButton,
    QJoystickSelectorWidget,
    QPathLineItem,
    QReorderToolbar,
)


class WidgetCallbackTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication(["ui-callback-test", "-platform", "offscreen"])

    def setUp(self):
        self.errors = []
        self.enterContext(patch.object(sys, "excepthook", side_effect=lambda _, error, traceback: self.errors.append(error)))

    def tearDown(self):
        self.assertEqual(self.errors, [])

    def test_optional_keyword_parameters_do_not_count_as_positional(self):
        recorded = []

        def on_click(widget, *, source="button"):
            recorded.append((widget.data, source))

        def on_check(checked, *, source="checkbox"):
            recorded.append((checked, source))

        button = QDataPushButton("Push", data="payload", callback=on_click)
        checkbox = QDataCheckbox("Toggle", callback=on_check)
        button._clicked.emit(button)
        checkbox.setChecked(True)
        self.assertEqual(recorded, [("payload", "button"), (True, "checkbox")])

    def test_ip_line_edit_calls_its_text_callback_once(self):
        values = []
        widget = QDataIPLineEdit(text="127.0.0.1", callback=values.append)
        widget.setText("127.0.0.2")
        self.assertEqual(values, ["127.0.0.2"])

    def test_path_callback_receives_the_widget_and_new_text(self):
        changes, opened = [], []
        widget = QPathLineItem(text="", dir_mode=True,
                               callback=lambda widget, text: changes.append((widget, text)),
                               callback_open=opened.append)
        changes.clear()
        widget.setText("test path")
        widget._open_button_cb()
        self.assertEqual(changes, [(widget, "test path")])
        self.assertEqual(opened, [widget])

    def test_joystick_selector_uses_three_arguments_for_every_valid_change(self):
        first = SimpleNamespace(name="First", button_count=2, get_button_input_ids=lambda: [1, 2], get_button_name=str)
        second = SimpleNamespace(name="Second", button_count=3, get_button_input_ids=lambda: [1, 2, 3], get_button_name=str)
        empty = SimpleNamespace(name="Third (empty)", button_count=0)
        button = InputType.JoystickButton
        changes, signals = [], []
        with patch("gremlin.joystick_handling.filtered_input_devices", return_value=[first, second, empty]):
            widget = QJoystickSelectorWidget(input_types=[button], callback=lambda *args: changes.append(args))
        widget.selectionChanged.connect(signals.append)
        self.assertEqual(widget.getSelectionData(), (first, button, 1))
        self.assertFalse(changes)

        widget.select(second, button, 3, emit=True)
        widget.input_selector_widget.setCurrentIndex(1)
        widget.device_selector_widget.setCurrentIndex(0)
        widget.device_selector_widget.setCurrentIndex(2)
        widget.select(second, button, 1)
        self.assertEqual(changes, [(second, button, 3), (second, button, 2), (first, button, 2)])
        self.assertEqual(signals, changes)
        self.assertEqual(widget.getSelectionData(), (second, button, 1))

    def test_manual_listener_uses_the_dropdown_and_preserves_input_filter(self):
        axis = InputType.JoystickAxis
        device = SimpleNamespace(
            name="Stick", axis_count=2, device_guid="stick", is_virtual=False,
            getValidAxisInputIds=lambda: [1, 4], get_axis_name=str,
        )
        selected, closed = [], []
        listener = InputListenerWidget(
            [axis], filter_func=lambda event: event.identifier != 1,
            callback=selected.append, manual_selection=True,
        )
        listener.closed.connect(closed.append)
        choose = next(button for button in listener.findChildren(QtWidgets.QPushButton) if button.text() == "Choose input…")

        def select_from_dialog(dialog):
            selector = dialog.findChild(QJoystickSelectorWidget)
            buttons = dialog.findChild(QtWidgets.QDialogButtonBox)
            ok = buttons.button(QtWidgets.QDialogButtonBox.Ok)
            self.assertFalse(ok.isEnabled())
            selector.input_selector_widget.setCurrentIndex(1)
            self.assertTrue(ok.isEnabled())
            ok.click()
            return dialog.result()

        with patch("gremlin.joystick_handling.filtered_input_devices", return_value=[device]):
            with patch.object(QtWidgets.QDialog, "exec", side_effect=lambda: QtWidgets.QDialog.Rejected):
                choose.click()
            self.assertEqual(selected, [])
            self.assertTrue(listener._hooked)
            with patch.object(QtWidgets.QDialog, "exec", new=select_from_dialog):
                choose.click()

        self.assertEqual([(event.event_type, event.device_guid, event.identifier) for event in selected], [(axis, "stick", 4)])
        self.assertEqual(closed, [True])
        self.assertFalse(listener._hooked)
        listener.deleteLater()

    def test_momentary_picker_offers_virtual_keyboard_and_profile_inputs(self):
        from gremlin import keyboard, shared_state
        from gremlin.types import MouseButton
        from gremlin.ui.momentary_input import MomentaryInputSelector

        device = SimpleNamespace(
            name="Loopback", device_guid="loopback", is_virtual=True, button_count=1,
            get_button_input_ids=lambda: [4], get_button_name=lambda index: f"Button {index}",
        )
        profile_items = {
            InputType.OpenSoundControl: SimpleNamespace(display_name="/override"),
            InputType.Midi: SimpleNamespace(display_name="Note on/off"),
            InputType.State: SimpleNamespace(display_name="Override enabled"),
            InputType.StreamDeck: SimpleNamespace(display_name="Deck button", device_guid="deck"),
            InputType.OverlayButton: SimpleNamespace(display_name="Overlay button"),
        }
        with (
            patch("gremlin.joystick_handling.filtered_input_devices", return_value=[device]),
            patch("gremlin.ui.momentary_input.profile_inputs", side_effect=lambda kind: [profile_items[kind]]),
        ):
            widget = MomentaryInputSelector()
            self.assertEqual(widget.selected_input(), ("loopback", InputType.JoystickButton, 4, True))
            widget.source.setCurrentIndex(widget.source.findData(InputType.KeyboardLatched))
            mouse = keyboard.key_from_mousebutton(MouseButton.Left)
            widget.keyboard.keys_selected.emit([mouse])
            self.assertEqual(widget.selected_input(), (shared_state.keyboard_tab_guid, InputType.KeyboardLatched, mouse, False))
            for kind, guid in (
                (InputType.OpenSoundControl, shared_state.osc_tab_guid),
                (InputType.Midi, shared_state.midi_tab_guid),
                (InputType.State, shared_state.state_tab_guid),
                (InputType.StreamDeck, "deck"),
                (InputType.OverlayButton, shared_state.overlay_tab_guid),
            ):
                widget.source.setCurrentIndex(widget.source.findData(kind))
                self.assertEqual(widget.selected_input(), (guid, kind, profile_items[kind], True))
            widget.deleteLater()

    def test_reorder_toolbar_updates_buttons_when_index_changes(self):
        toolbar = QReorderToolbar(index=0, count=3)
        self.assertFalse(toolbar.up_widget.isEnabled())
        self.assertTrue(toolbar.down_widget.isEnabled())

        toolbar.setIndex(2)

        self.assertTrue(toolbar.up_widget.isEnabled())
        self.assertFalse(toolbar.down_widget.isEnabled())
