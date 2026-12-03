"""SimConnect OPEN handshake tests that do not require Flight Simulator."""

import ctypes
import threading
import unittest
from unittest.mock import Mock, patch

import gremlin.base_classes  # noqa: F401  # Match the application's import order.
import gremlin.base_profile  # noqa: F401
from action_plugins.map_to_simconnect.SimConnect.Enum import SIMCONNECT_RECV, SIMCONNECT_RECV_ID
from action_plugins.map_to_simconnect.SimConnect.SimConnect import SimConnect


class SimConnectOpenTests(unittest.TestCase):
    def setUp(self):
        self.client = SimConnect(Mock(), auto_connect=False)
        self.client._dll = Mock()
        self.client._subscribe_system_events = Mock()
        self.packet = SIMCONNECT_RECV()
        self.packet.dwID = SIMCONNECT_RECV_ID.SIMCONNECT_RECV_ID_OPEN.value

    def dispatch_open(self):
        self.client.simconnect_dispatch_proc(ctypes.pointer(self.packet), ctypes.sizeof(self.packet), None)

    def test_open_confirms_while_subscriptions_are_still_pending(self):
        self.client._running = True
        release_subscriptions = threading.Event()
        self.client._subscribe_system_events.side_effect = release_subscriptions.wait
        thread = threading.Thread(target=self.dispatch_open)
        with patch("gremlin.config.Configuration", side_effect=AssertionError("OPEN does not need configuration")):
            thread.start()
            try:
                self.assertTrue(self.client._connection_ready.wait(1))
                self.assertTrue(self.client.ok)
                self.assertTrue(thread.is_alive())
            finally:
                release_subscriptions.set()
                thread.join(1)
        self.client._subscribe_system_events.assert_called_once()

    def test_open_after_shutdown_does_not_confirm_connection(self):
        self.dispatch_open()
        self.assertFalse(self.client._connection_ready.is_set())
        self.assertFalse(self.client.ok)
        self.client._subscribe_system_events.assert_not_called()


if __name__ == "__main__":
    unittest.main()
