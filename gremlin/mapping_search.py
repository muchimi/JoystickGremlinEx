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



"""Collect searchable input and output bindings from the loaded profile."""

from dataclasses import dataclass, field

from gremlin import joystick_handling, macro, util
from gremlin.base_profile import AbstractContainerAction
from gremlin.input_item import BaseTelemetryCondition, BaseVJoyCondition, getInputIdKey
from gremlin.input_types import InputType
from gremlin.profile_statistics import _keyboard_output_keys
from gremlin.types import ButtonOutputMode, DeviceType, GamePadOutput, VjoyAction
from gremlin.ui.joystick_device import BaseJoystickCondition
from gremlin.ui.keyboard_device import BaseKeyboardCondition

CONTROLS = {
    InputType.JoystickAxis: "Axis",
    InputType.JoystickButton: "Button",
    InputType.JoystickHat: "Hat",
}
KEYBOARD_TYPES = (InputType.Keyboard, InputType.KeyboardLatched)


def key_ids(keys):
    return frozenset((key.scan_code, key.is_extended) for key in keys if key is not None)


def midi_identity(port, message):
    """Match a MIDI control independently of its current value."""
    return (
        (port or "").casefold(),
        message.type,
        getattr(message, "channel", None),
        getattr(message, "note", getattr(message, "control", getattr(message, "program", None))),
        tuple(message.data) if message.type == "sysex" else (),
    )


@dataclass(frozen=True, slots=True)
class Endpoint:
    device: str
    kind: InputType
    label: str
    device_key: str = ""
    control: int = 0
    keys: frozenset = frozenset()
    message_id: str | tuple = ""
    device_type: str = ""
    search_text: str = field(init=False, repr=False)

    def __post_init__(self):
        object.__setattr__(self, "search_text", f"{self.device} {self.label} {self.message_id}".casefold())


@dataclass(frozen=True, slots=True)
class BindingLocation:
    item: object
    device_guid: object
    input_type: InputType
    input_id: object
    mode: str | None
    label: str


@dataclass(frozen=True, slots=True)
class MappingMatch:
    endpoint: Endpoint
    location: BindingLocation
    path: str = ""
    action: object = None
    output: bool = False
    mapped: bool = True


@dataclass(frozen=True, slots=True)
class MappingQuery:
    device: str = ""
    device_key: str = ""
    kind: InputType | None = None
    control: int = 0
    words: tuple[str, ...] = ()
    keys: frozenset = frozenset()
    message_id: str | tuple = ""

    def matches(self, endpoint):
        return (
            (self.kind is None or self.kind == endpoint.kind)
            and (not self.device_key or self.device_key == endpoint.device_key)
            and (not self.device or self.device in endpoint.device.casefold())
            and (not self.control or self.control == endpoint.control)
            and self.keys <= endpoint.keys
            and (not self.message_id or self.message_id == endpoint.message_id)
            and all(word in endpoint.search_text for word in self.words)
        )


def _keyboard_endpoint(keys):
    keys = tuple(key for key in keys if key is not None)
    if keys:
        return Endpoint("Keyboard", InputType.Keyboard, " + ".join(key.name for key in keys), keys=key_ids(keys), device_type="Keyboard")
    return None


class MappingCollector:
    """Read the live model in small UI-thread batches without serializing it."""

    def __init__(self, profile, master_mode):
        self.profile = profile
        self.master_mode = master_mode
        self._devices = joystick_handling.all_joystick_devices()
        self.devices = {util.normalize_guid(device.device_guid): device.name for device in self._devices}
        self.devices.update(
            (util.normalize_guid(node.device_guid), node.name) for node in profile.devices.values() if node.name
        )
        self._virtual_devices = {}

    def batches(self):
        used, unmapped = set(), {}
        for matches in self._configured_batches():
            visible = []
            for row in matches:
                if row.output:
                    visible.append(row)
                    continue
                key = self._input_key(row)
                if row.mapped:
                    used.add(key)
                    unmapped.pop(key, None)
                    visible.append(row)
                elif key not in used:
                    unmapped.setdefault(key, row)
            yield visible
        for row in unmapped.values():
            yield (row,)
        used.update(unmapped)
        for row in self._fixed_inputs():
            key = self._input_key(row)
            if key in used:
                yield ()
            else:
                used.add(key)
                yield (row,)

    @staticmethod
    def _input_key(row):
        endpoint = row.endpoint
        if endpoint.control:
            return endpoint.kind, endpoint.device_key, endpoint.control
        if endpoint.keys or endpoint.message_id:
            return endpoint.kind, endpoint.keys or endpoint.message_id
        return endpoint.kind, row.location.device_guid, str(row.location.input_id)

    def _configured_batches(self):
        for node in tuple(self.profile.devices.values()):
            if node.device_type in (DeviceType.State, DeviceType.Voice):
                continue
            for mode, data in tuple(node.modes.items()):
                for item in tuple(data.all_input_items()):
                    yield self._item(item, mode, node.name)
        for item in (*self.profile.state.getStates().values(), *self.profile.voice.getVoices()):
            yield self._item(item, None, item.device_name)

    def _fixed_inputs(self):
        """Read hardware controls without materializing lazy profile input items."""
        devices = self._devices
        if loopback := getattr(self.profile, "loopback", None):
            devices = [*devices, loopback.device]
        settings = getattr(self.profile, "settings", None)
        for device in devices:
            kind = device.device_type
            if not device.connected or device.disabled:
                continue
            if kind in (DeviceType.Maestro, DeviceType.VJoy):
                if not device.input_enabled or settings is None or not settings.getVirtualAsInput(device):
                    continue
            elif kind not in (DeviceType.Joystick, DeviceType.SpaceMouse, DeviceType.Loopback):
                continue
            for input_type, numbers in (
                (InputType.JoystickAxis, device.getAxisInputIdList()),
                (InputType.JoystickButton, device.get_mappable_button_ids()),
                (InputType.JoystickHat, device.get_hat_input_ids()),
            ):
                for number in numbers:
                    endpoint = self._control(device.device_guid, input_type, number, device.name)
                    if endpoint is not None:
                        location = BindingLocation(None, device.device_guid, input_type, number, None, "")
                        yield MappingMatch(endpoint, location, mapped=False)

    def _control(self, guid, kind, number, name=None, device_type=""):
        if kind in CONTROLS and isinstance(number, int) and number > 0 and guid:
            key = util.normalize_guid(guid)
            return Endpoint(name or self.devices.get(key) or str(guid), kind, f"{CONTROLS[kind]} {number}", key, number, device_type=device_type)
        return None

    def _virtual(self, key, kind, number, device=None):
        if device is None and key not in (None, "", 0, -1):
            if key not in self._virtual_devices:
                target = joystick_handling.get_output_target(key)
                self._virtual_devices[key] = target.device if target else None
            device = self._virtual_devices[key]
        if device is not None:
            return self._control(device.device_guid, kind, number, device.name, DeviceType.to_display_name(device.device_type))
        if key in (None, "", 0, -1):
            return None
        name = f"vJoy {key}" if isinstance(key, int) else None
        return self._control(key, kind, number, name, "VJoy" if name else "Virtual device")

    def _input_endpoint(self, item, name):
        kind = item.input_type
        name = name or item.device_name or str(item.device_guid)
        if kind in CONTROLS:
            return self._control(item.device_guid, kind, item.input_id, name)
        if kind in KEYBOARD_TYPES:
            return _keyboard_endpoint(item.getKeyList())
        if kind == InputType.OpenSoundControl:
            return Endpoint("OSC", kind, item.message, message_id=item.message.casefold()) if item.message else None
        if kind == InputType.Midi:
            if item.message:
                port = item.port_name or ""
                return Endpoint(port or "MIDI", kind, item.display_name, message_id=midi_identity(port, item.message))
            return None
        return Endpoint(name, kind, item.display_name or str(item.input_id))

    def _condition_endpoint(self, condition):
        if isinstance(condition, BaseJoystickCondition):
            return self._control(condition.device_guid, condition.input_type, condition.input_id, condition.device_name)
        if isinstance(condition, BaseVJoyCondition):
            return self._virtual(condition.vjoy_id, condition.input_type, condition.input_id)
        if isinstance(condition, BaseKeyboardCondition) and condition.key:
            return _keyboard_endpoint(condition.key.getKeys())
        if isinstance(condition, BaseTelemetryCondition) and condition.source == "osc" and condition.address:
            return Endpoint(
                "OSC", InputType.OpenSoundControl, condition.address, message_id=condition.address.casefold()
            )
        return None

    def _action_outputs(self, action):
        match action.tag:
            case "vjoyremap":
                mode = action.action_mode
                device = action.virtual_device
                key = action.vjoy_id
                if mode is None or VjoyAction.is_command(mode):
                    return
                if mode == VjoyAction.VJoyHatToButton:
                    for button in dict.fromkeys(
                        button
                        for direction, button in action.hat_map.items()
                        if action.hat_mode_map.get(direction) != ButtonOutputMode.NoOp
                    ):
                        yield self._virtual(key, InputType.JoystickButton, button, device)
                elif VjoyAction.is_axis_action(mode) or mode == VjoyAction.VJoySetAxisStepped:
                    yield self._virtual(key, InputType.JoystickAxis, action.vjoy_axis_id, device)
                elif VjoyAction.is_hat_action(mode):
                    yield self._virtual(key, InputType.JoystickHat, action.vjoy_hat_id, device)
                else:
                    yield self._virtual(key, InputType.JoystickButton, action.vjoy_button_id, device)
            case "remap":
                yield self._virtual(action.vjoy_id, action.input_type, action.vjoy_input_id)
            case "split-axis":
                yield self._virtual(action.device_low_vjoy_id, InputType.JoystickAxis, action.device_low_axis)
                yield self._virtual(action.device_high_vjoy_id, InputType.JoystickAxis, action.device_high_axis)
            case "map-to-osc" | "map-to-osc-ex":
                if action.command:
                    device = f"OSC {action.server_ip}:{action.server_port}" if action.server_ip else "OSC"
                    yield Endpoint(
                        device, InputType.OpenSoundControl, action.command, message_id=action.command.casefold(), device_type="OSC"
                    )
            case "map-to-keyboard" | "map-to-keyboard-ex":
                yield _keyboard_endpoint(_keyboard_output_keys(action))
            case "macro":
                keys = {}
                for step in action.sequence:
                    if isinstance(step, macro.VJoyMacroAction):
                        yield self._virtual(step.device_guid or step.vjoy_id, step.input_type, step.input_id)
                    elif isinstance(step, macro.JoystickAction):
                        yield self._control(step.device_guid, step.input_type, step.input_id)
                    elif isinstance(step, macro.KeyAction) and step.key is not None:
                        keys[step.key.key_id] = step.key
                yield _keyboard_endpoint(keys.values())
            case "map-to-gamepad":
                mode = action.output_mode
                if mode != GamePadOutput.NotSet:
                    kind = InputType.JoystickButton if mode.name.startswith("Button") else InputType.JoystickAxis
                    yield Endpoint(f"Gamepad {action.device_index + 1}", kind, GamePadOutput.to_display_name(mode), device_type="Gamepad")

    def output_bindings(self, item, containers, fallback):
        """List outputs from detached mappings using their normal nested action traversal."""
        location = BindingLocation(item, item.device_guid, item.input_type, getInputIdKey(item.input_id), item.profile_mode, "")

        def outputs(action):
            known = tuple(filter(None, self._action_outputs(action)))
            return known or fallback(action)

        return (match for match in self._walk(item, location, containers=containers, output_reader=outputs) if match.output)

    def _item(self, item, mode, name):
        if item is None:
            return ()
        mapped = bool(item.containers)
        endpoint = self._input_endpoint(item, name)
        if endpoint is None and not mapped:
            return ()
        label = f"{endpoint.device} / {endpoint.label}" if endpoint else f"{name} / {item.display_name}"
        location = BindingLocation(item, item.device_guid, item.input_type, getInputIdKey(item.input_id), mode, label)
        matches = []
        if endpoint:
            matches.append(MappingMatch(endpoint, location, mapped=mapped))
        if mapped:
            matches.extend(self._walk(item, location))
        return matches

    def _walk(self, item, location, path=(), visible_action=None, ancestors=frozenset(), *, containers=None, output_reader=None):
        if item is None or id(item) in ancestors:
            return
        ancestors = ancestors | {id(item)}
        output_reader = output_reader or self._action_outputs
        for index, container in enumerate(item.containers if containers is None else containers, 1):
            container_path = (*path, f"{container.name} {index}")
            container_label = " › ".join(container_path)
            for condition in container.conditions:
                if endpoint := self._condition_endpoint(condition):
                    yield MappingMatch(endpoint, location, f"{container_label} condition", visible_action)
            for set_index, actions in enumerate(container.get_action_sets(), 1):
                set_path = (*container_path, f"Set {set_index}") if set_index > 1 else container_path
                for action_index, action in enumerate(actions or (), 1):
                    if action is None:
                        continue
                    action_path = (*set_path, f"{action.name} {action_index}" if len(actions) > 1 else action.name)
                    action_label = " › ".join(action_path)
                    reveal_action = visible_action if visible_action is not None else action
                    for endpoint in dict.fromkeys(filter(None, output_reader(action))):
                        yield MappingMatch(endpoint, location, action_label, reveal_action, output=True)
                    for condition in action.conditions:
                        if endpoint := self._condition_endpoint(condition):
                            yield MappingMatch(endpoint, location, f"{action_label} condition", reveal_action)
                    if action.tag == "vjoyremap" and action.action_mode == VjoyAction.VJoyAxisToHat:
                        radial = action.radial_hat
                        if endpoint := self._control(radial.secondary.device_guid, InputType.JoystickAxis, radial.secondary.input_id):
                            yield MappingMatch(endpoint, location, f"{action_label} Y axis", reveal_action)
                        if radial.modifier and radial.modifier.input:
                            if endpoint := self._control(*radial.modifier.input):
                                yield MappingMatch(endpoint, location, f"{action_label} modifier", reveal_action)
                    if action.tag == "vjoyremap" and action.action_mode == VjoyAction.VJoyMergeAxis:
                        for source in action.merge_data:
                            if endpoint := self._control(source.device_guid, InputType.JoystickAxis, source.input_id):
                                yield MappingMatch(endpoint, location, f"{action_label} merge source", reveal_action)
                    if isinstance(action, AbstractContainerAction):
                        for branch, child in action._item_data_map.items():
                            yield from self._walk(
                                child, location, (*action_path, str(branch)), reveal_action, ancestors, output_reader=output_reader
                            )
                    if action.tag == "gated-axis":
                        for data in action.gates:
                            for gate in data.getGates():
                                for trigger, child in gate.item_data_map.items():
                                    yield from self._walk(
                                        child,
                                        location,
                                        (*action_path, f"{trigger.name} at {gate.value:g}"),
                                        reveal_action,
                                        ancestors,
                                        output_reader=output_reader,
                                    )
                            for axis_range in data.getRanges():
                                for trigger, child in axis_range.item_data_map.items():
                                    branch = f"{trigger.name} [{axis_range.range_min:g}, {axis_range.range_max:g}]"
                                    yield from self._walk(
                                        child, location, (*action_path, branch), reveal_action, ancestors, output_reader=output_reader
                                    )
