# Copyright (C) 2026 EMCS (Gremlin Ex (GEX) contributions)
#
# Written for Gremlin Ex by Muchimi
# Some portions are derived from the original 2019 Joystick Gremlin by Lionel Ott and other contributors.
#
# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU General Public License as published by
# the Free Software Foundation, either version 3 of the License, or
# (at your option) any later version.
#
# This program is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE. See the
# GNU General Public License for more details.
#
# You should have received a copy of the GNU General Public License
# along with this program. If not, see <https://www.gnu.org/licenses/>.



"""Resolve named momentary sources from the current profile."""

from lxml import etree

from gremlin import joystick_handling, shared_state, util
from gremlin.input_types import InputType
from gremlin.types import DeviceType

PROFILE_INPUT_TYPES = {
    InputType.OpenSoundControl: ("OSC", shared_state.osc_tab_guid),
    InputType.Midi: ("MIDI", shared_state.midi_tab_guid),
    InputType.State: ("States", shared_state.state_tab_guid),
    InputType.StreamDeck: ("Stream Deck", shared_state.streamdeck_tab_guid),
    InputType.OverlayButton: ("Overlay", shared_state.overlay_tab_guid),
}


def profile_inputs(kind):
    if kind == InputType.State:
        from gremlin.ui.state_device import StateData

        yield from StateData().getInputItems().values()
        return

    profile = shared_state.current_profile
    if profile is None:
        return
    _, guid = PROFILE_INPUT_TYPES[kind]
    seen = set()
    for device_guid, device in profile.devices.items():
        if kind != InputType.StreamDeck and not util.compare_guid(device_guid, guid):
            continue
        for mode in device.modes.values():
            for item in mode.config.get(kind, {}).values():
                if item is None or item.id in seen:
                    continue
                if kind in (InputType.OpenSoundControl, InputType.Midi):
                    if not item.is_valid or item.mode.name not in ("Button", "Trigger") or not item.message_key:
                        continue
                elif item.getOverrideInputType() != InputType.JoystickButton:
                    continue
                seen.add(item.id)
                yield item


class MomentaryBinding:
    """A saved input and its runtime identity, shared by momentary latch controls."""

    def __init__(self, device_guid=None, kind=InputType.JoystickButton, input_id=None):
        self.device_guid = device_guid
        self.kind = kind
        self.input_id = input_id
        self._profile_item = None

    @classmethod
    def from_event(cls, event):
        kind = event.event_type
        identifier = event.identifier.id if kind in PROFILE_INPUT_TYPES else event.identifier
        return cls(event.device_guid, kind, identifier)

    def _item(self):
        if self._profile_item is None and self.kind in PROFILE_INPUT_TYPES:
            self._profile_item = next(
                (item for item in profile_inputs(self.kind) if str(item.id) == str(self.input_id)), None
            )
        return self._profile_item

    @property
    def input(self):
        if not self.device_guid or not self.input_id:
            return None
        identifier = self.input_id
        if self.kind in PROFILE_INPUT_TYPES:
            item = self._item()
            if item is None:
                return None
            identifier = item.input_id
        return self.device_guid, self.kind, identifier

    def matches(self, event):
        if event.is_axis or not util.compare_guid(event.device_guid, self.device_guid):
            return False
        binding = self.input
        if binding is None:
            return False
        _, kind, identifier = binding
        if kind == InputType.KeyboardLatched:
            return (
                event.event_type in (InputType.Keyboard, InputType.KeyboardLatched, InputType.Mouse)
                and event.callbackKey[2] == identifier.key_tuple
            )
        return event.event_type == kind and event.identifier == identifier

    def is_pressed(self, event=None):
        if self.input is None:
            return False
        if event is not None and self.matches(event):
            return bool(event.is_pressed)
        if self.kind == InputType.KeyboardLatched:
            from gremlin.event_handler import EventListener

            return EventListener().get_key_state(self.input_id)
        if self.kind == InputType.State:
            return bool(self._item().value)
        if self.kind in (InputType.OpenSoundControl, InputType.StreamDeck, InputType.OverlayButton):
            return bool(self._item().button_value)
        if self.kind == InputType.Midi:
            return bool(self._item().getState())
        if self.kind == InputType.JoystickHat:
            return joystick_handling.get_hat_position(self.device_guid, self.input_id) not in (None, (0, 0))
        device = joystick_handling.getDevice(self.device_guid)
        if device and device.connected and not device.disabled and (
            device.device_type == DeviceType.Loopback or self.input_id in device.get_mappable_button_ids()
        ):
            return joystick_handling.get_button(self.device_guid, self.input_id)
        return False

    def label(self):
        if not self.input_id:
            return "Unassigned"
        if self.kind in (InputType.JoystickButton, InputType.JoystickHat):
            name = joystick_handling.getDeviceName(self.device_guid) or str(self.device_guid)
            control = "Hat" if self.kind == InputType.JoystickHat else "Button"
            return f"{name} · {control} {self.input_id}"
        if self.kind == InputType.KeyboardLatched:
            return self.input_id.name
        item = self._item()
        return item.display_name if item is not None else "Input unavailable"

    def to_xml(self, tag="momentary-input"):
        node = etree.Element(tag, **{"device-guid": util.write_guid(self.device_guid), "input-type": str(self.kind.value)})
        if self.kind == InputType.KeyboardLatched:
            node.set("scan-code", str(self.input_id.scan_code))
            node.set("extended", str(self.input_id.is_extended))
        else:
            node.set("input-id", str(self.input_id))
        return node

    @classmethod
    def from_xml(cls, node):
        if node is None or not (guid := util.parse_guid(node.get("device-guid"))):
            return None
        kind = InputType(util.safe_read(node, "input-type", int, InputType.JoystickButton.value))
        if kind == InputType.KeyboardLatched:
            from gremlin.keyboard import key_from_code

            identifier = key_from_code(
                util.safe_read(node, "scan-code", int, 0), util.safe_read(node, "extended", bool, False)
            )
        elif kind in (InputType.JoystickButton, InputType.JoystickHat):
            identifier = util.safe_read(node, "input-id", int, 0)
        else:
            identifier = node.get("input-id")
        return cls(guid, kind, identifier) if identifier else None
