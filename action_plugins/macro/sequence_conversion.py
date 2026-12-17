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

"""converts a macro action to a sequence container"""

from copy import deepcopy
from html import escape

from lxml import etree

from gremlin import joystick_handling, keyboard, macro
from gremlin.input_types import InputType
from gremlin.types import MouseAction, MouseButton
from gremlin.util import write_guid
from vjoy.vjoy import Hat


def _output(tag, **attributes):
    return etree.Element(tag, exec_on_press="True", exec_on_release="False", **attributes)


def _key_step(key, pressed):
    if key is None:
        raise ValueError("The key or mouse button is unavailable.")
    action = _output("map-to-keyboard-ex", mode="press" if pressed else "release")
    etree.SubElement(
        action,
        "key",
        **{
            "scan-code": str(key.scan_code),
            "extended": str(key.is_extended),
        },
    )
    return action


def _virtual_output(entry):
    key = entry.device_guid if entry.device_guid is not None else entry.vjoy_id
    device = joystick_handling.get_virtual_device(key)
    if device is None:
        raise ValueError(f"Virtual output {key} is unavailable.")

    index = str(entry.input_id)
    action = _output(
        "vjoyremap",
        **{
            "device-type": device.device_type.name,
            "virtual-id": str(device.virtual_id),
            "input": index,
        },
    )
    if entry.input_type == InputType.JoystickButton:
        action.set("mode", {"press": "VJoyButtonPress", "release": "VJoyButtonRelease", "toggle": "VJoyToggle"}[entry.value])
        action.set("button", index)
    elif entry.input_type == InputType.JoystickAxis:
        action.set("mode", "VJoySetAxis")
        action.set("axis", index)
        action.set("target_value", str(entry.value))
        action.set("use_relative_value", str(entry.axis_type == "relative"))
    elif entry.input_type == InputType.JoystickHat:
        action.set("mode", "VJoyHatPress")
        action.set("hat", index)
        action.set("position", Hat.getName(entry.value))
    else:
        raise ValueError("This virtual output type has no Sequence action.")
    return action


def _step(entry):
    """Return the native action and an optional interruptible wait in seconds."""
    if isinstance(entry, macro.KeyAction):
        return _key_step(entry.key, entry.is_pressed), None
    if isinstance(entry, macro.MouseButtonAction):
        if entry.button in (MouseButton.WheelLeft, MouseButton.WheelRight):
            raise ValueError("This horizontal wheel step has no equivalent Sequence action.")
        scroll = entry.button in (MouseButton.WheelUp, MouseButton.WheelDown)
        return _key_step(keyboard.key_from_mousebutton(entry.button), scroll or entry.is_pressed), None
    if isinstance(entry, macro.MouseMotionAction):
        return etree.Element(
            "map_to_mouse_ex",
            mode=MouseAction.MouseRelativeMotion.name,
            **{
                "dx": str(entry.dx),
                "dy": str(entry.dy),
                "execute-on-press": "True",
                "execute-on-release": "False",
            },
        ), None
    if isinstance(entry, macro.PauseAction):
        end = entry.duration_max if entry.is_random else entry.duration
        return etree.Element("description", description="Pause"), (entry.duration, end)
    if isinstance(entry, macro.VJoyMacroAction):
        return _virtual_output(entry), None
    if isinstance(entry, macro.JoystickAction):
        if not entry.device_guid or (entry.input_type == InputType.JoystickButton and entry.value not in ("press", "release")):
            raise ValueError("This joystick trigger has no equivalent Sequence action.")
        node = etree.Element(
            "trigger",
            device=write_guid(entry.device_guid),
            input=str(entry.input_id),
            **{
                "input-type": InputType.to_string(entry.input_type),
                "actual": "False",
                "exec-on-press": "True",
                "exec-on-release": "False",
            },
        )
        if entry.input_type == InputType.JoystickAxis:
            node.set("value", str(entry.value))
        elif entry.input_type == InputType.JoystickHat:
            node.set("direction", Hat.getName(entry.value))
        else:
            node.set("mode", entry.value)
        return node, None
    if isinstance(entry, macro.RemoteControlAction):
        return _output("vjoyremap", mode=entry.command.name), None
    if isinstance(entry, macro.StateAction):
        if entry.state is None:
            raise ValueError("The target state is unavailable.")
        return _output(
            "map_to_state",
            mode=entry.action,
            key=entry.key,
            **{
                "state-id": write_guid(entry.state.id),
                "default-reset": "False",
            },
        ), None
    if isinstance(entry, macro.MacroDescriptionAction):
        if entry.log:
            raise ValueError("A Description with logging enabled has no equivalent Sequence action.")
        return etree.Element("description", description=escape(entry.description or "")), None
    if isinstance(entry, macro.StreamDeckAction):
        from action_plugins.map_to_streamdeck import DEFAULT_AUTO_RETURN_SECONDS

        return etree.Element(
            "map-to-streamdeck",
            command=entry.command or "changePage",
            page=str(entry.page or 0),
            **{
                "device-id": entry.device_id or "",
                "auto-return": str(bool(entry.auto_return)),
                "auto-return-seconds": str(entry.auto_return_seconds or DEFAULT_AUTO_RETURN_SECONDS),
                "on-press": "True",
                "on-release": "False",
            },
        ), None
    raise ValueError(f"{type(entry).__name__} has no equivalent Sequence action.")


def build_sequence(source, action):
    """Return a replacement container node and any changes requiring confirmation."""
    actions = source.getActions()
    if source.tag != "basic" or len(actions) != 1 or actions[0] is not action:
        raise ValueError("Conversion requires a Basic container with only this Macro action.")
    if not action.sequence:
        raise ValueError("Add at least one Macro step before converting.")

    mode, count = "normal", 1
    repeat = action.repeat
    if isinstance(repeat, macro.CountRepeat):
        count = repeat.count
        if count < 1:
            raise ValueError("The Macro needs at least one repeat to convert.")
    elif isinstance(repeat, macro.ToggleRepeat):
        if action.auto_stop and action.execute_on_press != action.execute_on_release:
            raise ValueError("Sequence Toggle mode cannot also stop when the trigger changes state.")
        mode = "toggle"
    elif isinstance(repeat, macro.HoldRepeat):
        if not action.execute_on_press or action.execute_on_release or not action.auto_stop:
            raise ValueError("A Hold repeat requires press-only triggering and Auto Stop to convert to Sequence Loop mode.")
        mode = "loop"
    elif repeat is not None:
        raise ValueError("The Macro repeat mode has no Sequence equivalent.")

    document = source.to_xml()
    macro_node = document.find("action-set/macro")
    for action_set in document.findall("action-set"):
        document.remove(action_set)
    document.attrib.update(
        {
            "type": "sequence",
            "mode": mode,
            "execution-mode": action.execution_mode.value,
            "trigger-on-press": str(action.execute_on_press),
            "trigger-on-release": str(action.execute_on_release),
            "ignore-release": str(not action.auto_stop),
            "auto-restart": str(action.auto_restart and mode != "toggle"),
            "autorelease-exec": "0",
            "normal-exec": "0",
        }
    )
    conditions = macro_node.find("activation-condition")
    if conditions is not None:
        conditions.tag = "mapping-condition"
        document.append(conditions)
    if action.comment:
        comment = "\n".join(part for part in (source.comment, action.comment) if part)
        document.set("comment", comment)

    steps = []
    for index, entry in enumerate(action.sequence, 1):
        try:
            steps.append(_step(entry))
        except (KeyError, ValueError) as error:
            raise ValueError(f"Step {index} ({type(entry).__name__}). {error}") from error
    if repeat is not None and repeat.delay > 0:
        steps.append((etree.Element("description", description="Repeat delay"), (repeat.delay, repeat.delay)))

    remote_config = macro_node.find("remote-config")
    if remote_config is not None and action.force_remote:
        remote_config.attrib.update({"custom": "True", "local": "False", "remote": "True"})
    for index, (node, wait) in enumerate(steps * count):
        step_action = deepcopy(node)
        if remote_config is not None and node.tag in ("map-to-keyboard-ex", "map_to_mouse_ex", "vjoyremap"):
            step_action.append(deepcopy(remote_config))
        etree.SubElement(document, "action-set").append(step_action)
        if wait is not None:
            start, end = sorted(round(seconds * 1000) for seconds in wait)
            etree.SubElement(
                document,
                "step-option",
                **{
                    "index": str(index),
                    "mode": "loop",
                    "repeat-count": "1",
                    "autorelease-min": str(start),
                    "autorelease-max": str(end),
                    "randomize-autorelease": str(start != end),
                },
            )

    warnings = []
    if action.execution_mode is not macro.MacroExecutionMode.Concurrent:
        warnings.append(f"{action.execution_mode.name} scheduling will apply to other Sequences. Macros use a separate scheduler.")
    if action.auto_restart and mode == "toggle":
        warnings.append("Toggle mode uses the next trigger to stop the Sequence. Auto-restart will be turned off.")
    return document, warnings
