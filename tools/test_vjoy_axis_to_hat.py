"""Hardware-free radial mapping checks. Run with python tools/test_vjoy_axis_to_hat.py."""

import math
import unittest
from types import SimpleNamespace as NS
from unittest.mock import Mock, patch
from xml.etree import ElementTree as ET

from test_vjoy_failover_output import InputType, VjoyAction, load

PLUGIN = "action_plugins/map_to_vjoy/__init__.py"


class RadialHatTests(unittest.TestCase):
    def setUp(self):
        self.axes = {("stick", 1): 0, ("other", 3): 0}
        self.config = NS(Configuration=lambda: NS(verbose_mode_merge=False))
        self.binding = Mock()
        self.binding.input = ("stick", InputType.JoystickButton, 5)
        self.binding.matches.side_effect = lambda event: not event.is_axis and event.identifier == 5
        self.binding.is_pressed.side_effect = lambda event: self.held
        self.binding.to_xml.side_effect = lambda tag: ET.Element(tag, button="5")
        self.held = False
        util = NS(get_guid=lambda: "id", normalize_guid=str, parse_guid=str)
        joystick = NS(getDevice=lambda _: None, get_curved_axis=lambda guid, axis: self.axes.get((guid, axis)))
        services = NS(util=util, joystick_handling=joystick, remote=NS(remote_control=NS(paired=False)))
        env = dict(math=math, VjoyAction=VjoyAction, InputType=InputType, gremlin=services,
                   joystick_handling=joystick, MergeOperationType=NS(Center=0, SwitchOverride=1),
                   MomentaryBinding=NS(from_xml=lambda node: self.binding if node is not None else None),
                   safe_read=lambda node, key, kind, default: kind(node.get(key, default)))
        load(PLUGIN, {"MergeData", "RadialHat"}, env)
        load(PLUGIN, {"VJoyRemapFunctor"}, env, {
            "process_event", "_process_radial_hat", "_write_radial_hat", "_release_radial_hat",
            "profile_mode_changed", "profile_stop", "latch_extra_inputs", "direct_momentary_latch",
        })
        self.radial = env["RadialHat"]()
        self.radial.secondary.device_id = "other"
        self.radial.secondary.input_id = 3
        self.control = NS(direction=(0, 0))
        f = self.functor = env["VJoyRemapFunctor"]()
        f.action_data = NS(radial_hat=self.radial)
        f.action_mode = VjoyAction.VJoyAxisToHat
        f._valid = True
        f._radial_routes = f._latched_container_condition_node = f._latched_action_condition_node = None
        f.hardware_device_guid, f.hardware_input_id = "stick", 1
        f.vjoy_id, f.vjoy_input_id = 1, 2
        f._output_control = Mock(return_value=self.control)
        f._send_flags = lambda: (True, False)
        f._can_broadcast = lambda: True
        f.remote_client, f.client_list = Mock(), []
        f._output_key = lambda key: key

    def send(self, guid, axis, value):
        if axis != 5:
            self.axes[guid, axis] = value
        else:
            self.held = value
        event = NS(device_guid=guid, identifier=axis, is_axis=axis != 5, force_remote=False)
        self.functor.process_event(event, NS(current=value))
        return self.control.direction

    def test_directions_and_boundaries(self):
        for ways in (4, 8):
            self.radial.ways = ways
            for n in range(ways):
                angle = n * math.tau / ways
                expected = (round(math.cos(angle)), -round(math.sin(angle)))
                for offset in (-0.499, 0, 0.499):
                    a = angle + offset * math.tau / ways
                    self.assertEqual(self.radial.direction(math.cos(a), math.sin(a)), expected)
        self.assertEqual(self.radial.direction(1, -1), (1, 1))
        self.assertEqual(self.radial.direction(0.949, 0), (0, 0))
        self.assertEqual(self.radial.direction(0.95, 0), (1, 0))
        self.radial.inner, self.radial.outer = 0, 0.5
        self.assertEqual(self.radial.direction(0, 0), (0, 0))
        self.assertEqual(self.radial.direction(0.3, 0.4), (1, -1))
        self.assertEqual(self.radial.direction(0.51, 0), (0, 0))

    def test_both_inputs_and_release(self):
        self.assertEqual(self.send("stick", 1, 1), (1, 0))
        self.functor._output_control.assert_called_with(1, "hat", 2)
        self.assertEqual(self.send("other", 3, -1), (1, 1))
        self.assertEqual(self.send("stick", 1, 0), (0, 1))
        self.assertEqual(self.send("other", 3, 0), (0, 0))
        self.send("stick", 1, -1)
        self.functor.profile_mode_changed("Other")
        self.assertEqual(self.control.direction, (0, 0))

    def test_modifier_and_latches(self):
        self.radial.modifier = self.binding
        f = self.functor
        with patch.dict("sys.modules", {"gremlin.config": self.config}), patch("gremlin.config", self.config, create=True):
            self.assertEqual(f.latch_extra_inputs(), [
                ("other", InputType.JoystickAxis, 3, f), (*self.binding.input, f)])
        self.assertTrue(f.direct_momentary_latch)
        self.assertEqual(self.send("stick", 1, 1), (0, 0))
        self.assertEqual(self.send("stick", 5, True), (1, 0))
        self.assertEqual(self.send("stick", 5, False), (0, 0))

    def test_remote_stop(self):
        f = self.functor
        f._send_flags = lambda: (False, True)
        self.send("other", 3, 1)
        f.remote_client.send_hat.assert_called_with(1, 2, (0, -1), client_list=[], force_remote=False)
        f.profile_stop()
        f.remote_client.send_hat.assert_called_with(1, 2, (0, 0), client_list=[], force_remote=False)
        f._output_control.assert_not_called()

    def test_round_trip(self):
        mode = VjoyAction.VJoyAxisToHat
        self.assertEqual(VjoyAction.to_name(mode), "Axis to Hat")
        self.assertTrue(VjoyAction.is_hat_action(VjoyAction.from_string(VjoyAction.to_string(mode))))
        self.radial.ways, self.radial.inner, self.radial.outer = 4, 0.45, 0.85
        self.radial.modifier = self.binding
        node = ET.Element("vjoyremap")
        self.radial.write_xml(node)
        restored = type(self.radial)()
        restored.read_xml(ET.fromstring(ET.tostring(node)))
        self.assertEqual(restored.secondary.key, ("other", 3))
        self.assertEqual((restored.ways, restored.inner, restored.outer), (4, 0.45, 0.85))
        self.assertIs(restored.modifier, self.binding)


if __name__ == "__main__":
    unittest.main()
