"""Qt checks for the Plugins tab's remembered splitter and scrollable form."""

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PySide6 import QtCore, QtWidgets

from gremlin import config
from gremlin.ui.user_plugin_management import ModuleManagementViewWidget


class PluginPaneTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication(
            ["plugin-pane-test", "-platform", "offscreen"],
        )

    @staticmethod
    def settle():
        loop = QtCore.QEventLoop()
        QtCore.QTimer.singleShot(20, loop.quit)
        loop.exec()

    def test_splitter_restores_and_form_scrolls_only_when_needed(self):
        config_type = config.Configuration.klass
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "config.json"

            def load_config():
                settings = config_type.__new__(config_type)
                QtCore.QObject.__init__(settings)
                settings._data = json.loads(path.read_text()) if path.exists() else {}
                settings.data_path = lambda: directory
                settings.save = lambda: path.write_text(json.dumps(settings._data))
                return settings

            with patch.object(config, "Configuration", return_value=load_config()):
                view = ModuleManagementViewWidget()
                try:
                    view.resize(980, 430)
                    view.show()
                    self.settle()
                    view.moveSplitter(345, 1)
                    expected = view.sizes()
                    self.assertEqual(expected[0], 345)
                    self.assertEqual(json.loads(path.read_text())["plugin_splitter_sizes"], expected)
                finally:
                    view.deleteLater()
                    self.settle()

            with patch.object(config, "Configuration", return_value=load_config()):
                view = ModuleManagementViewWidget()
                try:
                    field = QtWidgets.QLineEdit()
                    field.setMinimumWidth(700)
                    view.right_panel_widget.layout().addWidget(field)
                    view.resize(980, 430)
                    view.show()
                    self.settle()
                    self.assertEqual(view.sizes(), expected)
                    scrollbar = view.right_scroll.horizontalScrollBar()
                    self.assertTrue(scrollbar.isVisible())
                    self.assertGreater(scrollbar.maximum(), 0)
                    scrollbar.setValue(scrollbar.maximum())
                    self.assertLess(field.geometry().right() - scrollbar.value(),
                                    view.right_scroll.viewport().width())

                    view.resize(1530, 430)
                    self.settle()
                    self.assertEqual(scrollbar.maximum(), 0)
                    self.assertFalse(scrollbar.isVisible())
                    self.assertEqual(view.right_panel_widget.width(), view.right_scroll.viewport().width())
                    self.assertEqual(json.loads(path.read_text())["plugin_splitter_sizes"], expected)
                finally:
                    view.deleteLater()
                    self.settle()


if __name__ == "__main__":
    unittest.main()
