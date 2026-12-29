"""Startup reminders must leave the user's virtual output configuration alone."""

import unittest
from unittest.mock import Mock, patch

import gremlin.base_profile
from gremlin import virtual_output_startup as startup
from gremlin.ui import ui_common


class BridgeMigrationTests(unittest.TestCase):
    def test_remind_only_when_vjoy_is_present_and_bridge_is_missing(self):
        parent = Mock()
        for vjoy in (False, True):
            for detected in (False, True):
                for installed in (False, True):
                    with (
                        self.subTest(vjoy=vjoy, detected=detected, installed=installed),
                        patch.object(startup, "bridge_installed", return_value=installed),
                        patch.object(ui_common, "MessageBoxInfo") as notice,
                        patch.object(startup, "install_bridge") as install,
                    ):
                        startup.suggest_bridge_migration(parent, vjoy, detected)
                        install.assert_not_called()
                        if vjoy and not (detected or installed):
                            notice.assert_called_once()
                            self.assertIs(notice.call_args.kwargs["parent"], parent)
                        else:
                            notice.assert_not_called()
