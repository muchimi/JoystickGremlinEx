"""Hardware-free mode inheritance checks for joystick inputs (issue #413)."""

import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch
from uuid import uuid4

from lxml import etree
from PySide6.QtWidgets import QApplication

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from gremlin import base_profile, event_handler, joystick_handling, keyboard, shared_state, util
from gremlin.input_types import InputType
from gremlin.types import DeviceType
from gremlin.ui import mode_device
from gremlin.ui.loopback import AXIS, BUTTON, HAT


class ModeInheritanceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication(["inheritance", "-platform", "offscreen"])

    def setUp(self):
        self.enterContext(patch.object(base_profile.Profile, "initialize_regular_devices"))
        self.enterContext(patch.object(mode_device, "ensureMasterInputItems"))
        self.enterContext(patch.object(mode_device, "ensureModeInputItems"))
        self.enterContext(patch.object(joystick_handling, "_joystick_initialized", True))
        self.enterContext(patch.object(joystick_handling, "all_joystick_devices", return_value=[]))
        self.profile = profile = base_profile.Profile()
        self.enterContext(patch.object(shared_state, "current_profile", profile))
        loopback = profile.loopback
        self.enterContext(patch.object(joystick_handling, "active_loopback", return_value=loopback))
        self.controls = {kind: loopback.add(kind, kind.name) for kind in (BUTTON, AXIS, HAT)}
        loopback.prepare_mode(profile, "Default")
        profile.graph.from_xml("", root=etree.fromstring(
            '<profile><modes><mode name="Parent"/><mode name="Child" inherit="Parent"/>'
            '<mode name="Grandchild" inherit="Child"/><mode name="Other"/></modes></profile>'
        ))
        profile.reload_modes(update_devices=True)

        native = {}
        for kind in (DeviceType.Joystick, DeviceType.VJoy, DeviceType.Maestro):
            guid = util.to_guid(str(uuid4()))
            device = SimpleNamespace(
                device_guid=guid, device_type=kind, name=kind.name, connected=True, disabled=False,
                is_virtual=kind != DeviceType.Joystick, vjoy_id=1, virtual_id=1, data={},
            )
            native[guid] = device
            if device.is_virtual:
                profile.settings.setVirtualAsInput(device, True)
        for name in ("_joystick_device_guid_map", "_all_devices_map"):
            self.enterContext(patch.object(joystick_handling, name, native))
        self.devices = [*native.values(), loopback.device]
        self.handler = handler = event_handler.EventHandler()
        self.enterContext(patch.object(handler, "registry", Mock()))
        self.enterContext(patch.object(handler, "process_callbacks", True))
        for name in ("callbacks", "callback_key_map", "latched_callbacks", "latched_events", "latched_input_map",
                     "latched_functors", "input_item_map", "_plugin_triggers", "_mode_lookup_cache"):
            self.enterContext(patch.object(handler, name, {}))
        self.enterContext(patch.object(handler, "_mode_lookup_parents", None))
        self.calls = []

    def event(self, device, kind, mode):
        index = self.controls[kind] if device is self.profile.loopback.device else (10 if kind == BUTTON else 1)
        return event_handler.Event(
            event_type=kind, device_guid=device.device_guid, mode=mode, identifier=index,
            is_pressed=True, value={HAT: (0, 1), AXIS: 0.6, BUTTON: True}[kind],
        )

    def bind(self, device, kind, mode):
        event = self.event(device, kind, mode)
        item = SimpleNamespace(device_guid=device.device_guid, input_type=kind, input_id=event.identifier,
                               enabled=True, display_name=device.name, mode=mode)
        self.handler.registerInputItem(mode, item)

        def callback(event):
            self.calls.append((device.device_guid, kind, mode))

        self.handler.addCallback(device.device_guid, mode, event, callback, extra_data={"input_item": item})

    def assert_dispatch(self, device, kind, mode, expected):
        with self.subTest(device=device.name, kind=kind.name, mode=mode, expected=expected):
            event = self.event(device, kind, mode)
            item = self.handler._matching_input_item(mode, event)
            self.assertEqual(item.mode if item else None, expected)
            self.calls.clear()
            self.handler.execute_event(event)
            self.assertEqual(self.calls, [] if expected is None else [(device.device_guid, kind, expected)])

    def test_loaded_and_new_modes_inherit_only_unbound_controls(self):
        for device in self.devices:
            for kind in self.controls:
                self.bind(device, kind, "Parent")
            self.bind(device, BUTTON, "Child")
        self.handler.build_event_lookup(self.profile.build_inheritance_tree())
        self.assertTrue(self.profile.add_mode("New", "Parent", emit=False))
        for device in self.devices:
            for kind in self.controls:
                self.assert_dispatch(device, kind, "New", "Parent")
                self.assert_dispatch(device, kind, "Other", None)
                for mode in ("Child", "Grandchild"):
                    self.assert_dispatch(device, kind, mode, "Child" if kind == BUTTON else "Parent")

    def test_latched_keys_follow_the_same_parent_chain(self):
        key = (30, False)
        guid = shared_state.keyboard_tab_guid
        event = event_handler.Event(event_type=InputType.Keyboard, device_guid=guid, mode="Grandchild", identifier=key)
        self.handler.latched_events[guid] = {"Parent": {key: ["first"]}, "Other": {key: ["second"]}}
        self.handler.build_event_lookup(self.profile.build_inheritance_tree())
        with patch.object(keyboard.KeyMap, "translate", return_value=key):
            self.assertEqual(self.handler._matching_event_keys(event), ["first"])
            self.profile.set_mode_parent("Child", "Other", emit=False)
            self.assertEqual(self.handler._matching_event_keys(event), ["second"])

    def test_reparenting_updates_warm_caches_and_preserves_local_overrides(self):
        for device in self.devices:
            self.bind(device, BUTTON, "Parent")
            self.bind(device, BUTTON, "Other")
            self.bind(device, HAT, "Parent")
            self.bind(device, AXIS, "Child")
        self.handler.build_event_lookup(self.profile.build_inheritance_tree())
        for parent in ("Parent", "Other", None):
            if parent != "Parent":
                self.assertTrue(self.profile.set_mode_parent("Child", parent, emit=False))
            for device in self.devices:
                for mode in ("Child", "Grandchild"):
                    self.assert_dispatch(device, BUTTON, mode, parent)
                    self.assert_dispatch(device, HAT, mode, "Parent" if parent == "Parent" else None)
                    self.assert_dispatch(device, AXIS, mode, "Child")


if __name__ == "__main__":
    unittest.main()
