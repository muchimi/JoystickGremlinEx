"""Qt lifetime checks for local remote client catalog notifications."""

import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from psygnal import Signal
from PySide6 import QtCore, QtWidgets
from shiboken6 import Shiboken

from gremlin import event_handler, remote
from gremlin.ui.dialogs import RemoteClientsDialog


class CatalogEvents:
    remote_control_client_change = Signal()


class RemoteClientUiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication(
            ["remote-client-ui-test", "-platform", "offscreen"],
        )

    def test_discovery_refresh_skips_destroyed_layouts_and_updates_live_widgets(self):
        events = CatalogEvents()
        changed = events.remote_control_client_change
        clients = {"cockpit-pc": ""}
        lookup = Mock(side_effect=lambda: clients.copy())
        with (
            patch.object(event_handler, "EventListener", return_value=events),
            patch.object(remote, "remote_control", SimpleNamespace(getKnownClients=lookup, remoteEnabled=lambda: True)),
        ):
            picker = remote.RemoteClientSelectionWidget()
            closed_picker = remote.RemoteClientSelectionWidget()
            catalog = RemoteClientsDialog()
            try:
                refreshes = (closed_picker._refresh, catalog._refresh_catalog)
                Shiboken.delete(closed_picker._clients.getLayout())
                Shiboken.delete(catalog._catalog.getLayout())
                for refresh in refreshes:
                    self.assertNotIn(refresh, changed)
                    refresh()  # Also cover a callback captured before unsubscription.

                clients["newly-discovered-pc"] = ""
                lookup.reset_mock()
                changed.emit()
                lookup.assert_called_once_with()
                self.assertIn("newly-discovered-pc", picker._checks)
            finally:
                for widget in (picker, closed_picker, catalog):
                    widget.deleteLater()
                QtCore.QCoreApplication.sendPostedEvents(None, QtCore.QEvent.Type.DeferredDelete)
            self.assertEqual(len(changed), 0)


if __name__ == "__main__":
    unittest.main()
