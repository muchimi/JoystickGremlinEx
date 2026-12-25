import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from PySide6.QtCore import QObject
from shiboken6 import Shiboken

import gremlin.base_profile
from gremlin.input_item import InputItemListView
from gremlin.input_types import InputType


class InputScrollTests(unittest.TestCase):
    def setUp(self):
        self.row = QObject()
        self.row.index = 0
        self.view = SimpleNamespace(_pending_scroll_widget=self.row, widget=Mock(return_value=self.row))

    def test_missing_layout_clears_pending_scroll(self):
        self.view._scroll_layout = None
        InputItemListView._prepare_scroll_to_item_ui(self.view)
        self.assertIsNone(self.view._pending_scroll_widget)

    def test_missing_scroll_area(self):
        self.view._scroll_area = None
        InputItemListView._flush_scroll_to_item_ui(self.view)
        self.assertIsNone(self.view._pending_scroll_widget)

    def test_deleted_scroll_area(self):
        area = self.view._scroll_area = QObject()
        area.ensureWidgetVisible = Mock()
        Shiboken.delete(area)
        InputItemListView._flush_scroll_to_item_ui(self.view)
        area.ensureWidgetVisible.assert_not_called()

    def test_scroll_to_current_row(self):
        self.view._scroll_area = Mock()
        InputItemListView._flush_scroll_to_item_ui(self.view)
        self.view._scroll_area.ensureWidgetVisible.assert_called_once_with(self.row, 0, 0)


class InputCloseTests(unittest.TestCase):
    def setUp(self):
        self.item = SimpleNamespace(containers=[], input_type=InputType.KeyboardLatched)
        self.view = QObject()
        self.view.filter = "keyboard"
        self.view.model = Mock()
        self.view.model.indexOf.return_value = 0
        self.view.itemAt = Mock(return_value=self.item)
        self.view._confirmed_close = Mock()
        self.confirm = self.enterContext(patch("gremlin.input_item.ConfirmBox", return_value=True))

    def test_close_with_deleted_cached_widget(self):
        widget = QObject()
        widget.closed = Mock()
        self.view.widget = Mock(return_value=widget)
        Shiboken.delete(widget)
        InputItemListView._close_item_cb(self.view, self.item)
        self.confirm.assert_called_once()
        self.view._confirmed_close.assert_called_once_with(0)

    def test_row_moves_during_confirmation(self):
        self.view.model.indexOf.side_effect = [0, 2]
        InputItemListView._close_item_cb(self.view, self.item)
        self.view._confirmed_close.assert_called_once_with(2)

    def test_row_replaced_during_confirmation(self):
        self.view.itemAt.side_effect = [self.item, object()]
        InputItemListView._close_item_cb(self.view, self.item)
        self.view._confirmed_close.assert_not_called()

    def test_cancel_close(self):
        self.confirm.return_value = False
        InputItemListView._close_item_cb(self.view, self.item)
        self.view._confirmed_close.assert_not_called()
