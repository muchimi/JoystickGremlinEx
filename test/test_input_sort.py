"""Check the joystick filter order and the paginator together."""

import unittest
from unittest.mock import Mock, patch

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

import dinput
import gremlin.base_profile
from gremlin import config, device_profiles, joystick_handling, util
from gremlin.input_item import AbstractPaginatedView, InputItem, PaginationWidget
from gremlin.input_types import InputType
from gremlin.types import DeviceType
from gremlin.ui.joystick_device import JoystickInputItemModel
from gremlin.ui.ui_common import Color


class InputSortTests(unittest.TestCase):
    def test_sort_across_pages_and_restore_filtered_order(self):
        app = QApplication.instance() or QApplication(["sort-test", "-platform", "offscreen"])
        self.enterContext(patch.object(config.Configuration(), "save"))
        self.enterContext(patch.object(util, "is_ui_thread", return_value=True))
        device = dinput.DeviceSummary()
        device.device_guid = "11111111-2222-3333-4444-555555555555"
        device.device_type = DeviceType.Joystick
        device.button_count = 5
        device.hat_count = 1
        self.enterContext(patch.object(joystick_handling, "getDevice", return_value=device))
        names = {1: "zulu", 2: "Alpha", 3: "ALPHA", 4: "hidden", 5: "bravo"}
        self.enterContext(patch.object(device_profiles, "input_name",
                                       side_effect=lambda d, section, key: names.get(key, "")))
        items = [Mock(spec=InputItem, input_id=i, input_type=InputType.JoystickButton)
                 for i in (1, 2, 3, 4, 5, 1001)]
        model = JoystickInputItemModel(
            Mock(spec=gremlin.base_profile.Profile), device.device_guid, "Default", custom_load_handler=lambda m: m.setItems(items, emit=False),
            custom_filter_handler=lambda item, f: item.input_id != 4, show_filtered_only=True,
        )

        class View(AbstractPaginatedView):
            filter = model.DEFAULT_FILTER

            def redraw(self, force=False):
                pass

            def getSelectedItem(self):
                return items[0]

            def setRedrawSelectedIndex(self, index):
                self.setPage(self.pageOfIndex(index))

        view = View(model=model, page_size=2)
        page = PaginationWidget(view)
        self.addCleanup(view.deleteLater)
        self.addCleanup(page.deleteLater)
        button = page._sort_button
        order = lambda: [item.input_id for _, item in model.getFilteredMap()]
        self.assertEqual(order(), [1, 2, 3, 5, 1001])
        normal = button.toolTip()
        QTest.mouseClick(button, Qt.MouseButton.LeftButton)
        app.processEvents()
        self.assertTrue(button.getUsed())
        self.assertEqual(button.grab().toImage().pixelColor(9, 9), QColor(Color().blueColor()))
        self.assertIn("Sorted by friendly name", button.toolTip())
        self.assertEqual(order(), [2, 3, 5, 1001, 1])
        self.assertEqual(model.indexOf(items[0]), 4)
        self.assertEqual(view.page_index, 2)
        model.applyFilter()
        self.assertEqual(order(), [2, 3, 5, 1001, 1])
        QTest.mouseClick(button, Qt.MouseButton.LeftButton)
        self.assertEqual(order(), [1, 2, 3, 5, 1001])
        self.assertEqual(view.page_index, 0)
        self.assertFalse(button.getUsed())
        self.assertEqual(button.toolTip(), normal)
