"""Offscreen tests for the shared widgets' callback contracts."""

import sys
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from PySide6 import QtWidgets

from gremlin import base_profile  # noqa: F401 -- initialize GEX before importing widgets
from gremlin.input_types import InputType
from gremlin.ui.ui_common import (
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
        first = SimpleNamespace(name="First", button_count=2)
        second = SimpleNamespace(name="Second", button_count=3)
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

    def test_reorder_toolbar_updates_buttons_when_index_changes(self):
        toolbar = QReorderToolbar(index=0, count=3)
        self.assertFalse(toolbar.up_widget.isEnabled())
        self.assertTrue(toolbar.down_widget.isEnabled())

        toolbar.setIndex(2)

        self.assertTrue(toolbar.up_widget.isEnabled())
        self.assertFalse(toolbar.down_widget.isEnabled())
