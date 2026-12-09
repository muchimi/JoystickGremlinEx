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

import importlib
import logging
import os
import random
import string
import sys
import traceback
from time import perf_counter

import dinput
import gremlin.base_profile
import gremlin.config
import gremlin.event_handler
import gremlin.execution_graph
import gremlin.input_devices
import gremlin.joystick_handling
import gremlin.keyboard
import gremlin.macro
import gremlin.plugin_manager
import gremlin.remote
import gremlin.shared_state
import gremlin.types
import gremlin.ui
import gremlin.ui.state_device
import gremlin.user_plugin
import gremlin.util
import gremlin.windows_event_hook
import vjoy as vjoy_module
from gremlin import sendinput
from gremlin.input_types import InputType
from gremlin.types import DeviceType
from gremlin.ui.ui_common import MessageBox, MessageBoxWarning
from vjoy import vjoy

syslog = logging.getLogger("system")


class CodeRunner:
    """Runs the actual profile code."""

    def __init__(self):
        """Creates a new code runner instance."""
        self.event_handler: gremlin.event_handler.EventHandler = gremlin.event_handler.EventHandler()
        self.event_handler.add_plugin(gremlin.input_devices.JoystickPlugin())
        self.event_handler.add_plugin(gremlin.input_devices.VJoyPlugin())
        self.event_handler.add_plugin(gremlin.input_devices.KeyboardPlugin())

        # self._sentry_timer = None
        # self._sentry_tick = 10 # tick timer in seconds

        eh = gremlin.event_handler.EventListener()
        eh.action_created.connect(self._action_created_cb)

        self._inheritance_tree = None
        # self._vjoy_curves = VJoyCurves()
        self._merge_axes = []
        self._startup_profile = None
        self._startup_mode = None
        self._actions = []  # tracks functors in this profile

    def _action_created_cb(self, action):
        if action not in self._actions:
            self._actions.append(action)

    def is_running(self):
        """Returns whether or not the code runner is executing code.

        :return True if code is being executed, False otherwise
        """
        return gremlin.shared_state.is_running

    def disableUi(self):
        """disables UI"""
        if not gremlin.config.Configuration().runtime_ui_active:
            self.setUIState(False)

    def enableUI(self):
        """enables UI"""
        self.setUIState(True)

    def _warn_missing_virtual_outputs(self, profile, remap_devices=None):
        """Offer startup remaps and report unresolved outputs. Return True after applying a remap."""
        keys = set()

        def collect_outputs(action, extra_data):
            if action.tag in ("remap", "vjoyremap"):
                if action.tag == "vjoyremap" and gremlin.types.VjoyAction.is_command(getattr(action, "action_mode", None)):
                    return True
                if action.vjoy_input_id:
                    device = action.virtual_device
                    keys.add(
                        action.vjoy_id if action.tag == "remap" or device is None
                        else gremlin.joystick_handling.virtual_device_key(device)
                    )
            elif action.tag == "split-axis":
                for key, axis in ((action.device_low_vjoy_id, action.device_low_axis),
                                  (action.device_high_vjoy_id, action.device_high_axis)):
                    if axis:
                        keys.add(key)
            elif action.tag == "macro":
                for entry in action.sequence:
                    if isinstance(entry, gremlin.macro.VJoyMacroAction):
                        keys.add(entry.device_guid if entry.device_guid is not None else entry.vjoy_id)
            return True

        profile.filter_actions(["remap", "vjoyremap", "split-axis", "macro"], collect_outputs)
        for entry in profile.merge_axes:
            output = entry.get("vjoy")
            if output and output.get("vjoy_id") is not None:
                keys.add(output["vjoy_id"])
        keys.update(key for key, _, _ in profile.settings.get_initial_vjoy_axis_value_list())
        for key, state in profile._start_state.items():
            if state.get("buttons") or any(state.get("enabled", {}).values()):
                keys.add(key)

        missing = {}
        for key in keys:
            key = gremlin.joystick_handling.parse_virtual_device_key(key)
            if key is None or (isinstance(key, int) and not 1 <= key <= 16):
                continue
            if gremlin.joystick_handling.get_output_target(key) is not None:
                continue
            device = gremlin.joystick_handling.get_virtual_device(key)
            name = device.name if device is not None else (f"vJoy {key}" if isinstance(key, int) else f"Virtual device {key}")
            missing[key] = name

        if missing:
            devices = "\n".join(f"- {name}" for name in sorted(set(missing.values()), key=str.casefold))
            syslog.warning(f"PROFILE START: Virtual output devices unavailable:\n{devices}")

        if remap_devices is not None:
            applied = remap_devices(profile, missing.keys())
            if applied is not None:
                return applied

        if missing:
            MessageBoxWarning(
                title="Virtual Output Devices Unavailable",
                prompt=f"This profile uses virtual output devices with no corresponding device available:\n\n{devices}",
                informative_text=(
                    "The profile will continue running, but local output to these devices will be skipped. "
                    "Connect or configure the devices, or enable an available failover target."
                ),
            )
        return False

    def start(self, inheritance_tree, settings, start_mode, profile, *, remap_devices=None) -> bool:
        """Starts listening to events and loads all existing callbacks.

        :param inheritance_tree tree encoding inheritance between the
            different modes
        :param settings profile settings to apply at launch
        :param start_mode the mode in which to start Gremlin
        :param profile the profile to use when generating all the callbacks
        :param remap_devices optional UI callback for offering startup device remaps
        :returns: True on success, False if the profile did not start (various reasons)
        """

        el = gremlin.event_handler.EventListener()
        gremlin.shared_state.profile_message_issued = False

        # Load persisted class-based mappings before building the execution tree.
        for plugin in profile.plugins:
            for instance in plugin.instances:
                if instance.plugin_module is None:
                    try:
                        instance.load_plugin_module(gremlin.user_plugin.get_plugin_class(plugin.file_name))
                    except Exception:
                        syslog.exception("Could not load plugin %s, instance %s", plugin.file_name, instance.name)

        missing_modes = profile.get_missing_mode_references(start_mode)
        if missing_modes:
            from gremlin.ui.missing_profile_modes import show_missing_profile_modes

            for mode, locations in missing_modes.items():
                syslog.error("Profile start aborted: mode %r is missing. Referenced by: %s", mode, "; ".join(locations))
            gremlin.shared_state.profile_message_issued = True
            gremlin.shared_state.profile_state = False
            el.profile_deactivated.emit()
            show_missing_profile_modes(missing_modes, parent=gremlin.shared_state.ui)
            return False

        # automatic failover for virtual output devices
        # build a cache of resolved failovers based on current configuration
        # this enables missing vjoy devices to output to maestro devices if they exist
        # mapping is done by the name of the output device to vjoy id
        gremlin.joystick_handling.resolve_output_targets()
        if self._warn_missing_virtual_outputs(profile, remap_devices):
            gremlin.shared_state.profile_message_issued = True
            el.profile_deactivated.emit()
            return False

        eh = gremlin.event_handler.EventHandler()
        eh.reset()  # reset processing data before any new run
        vs = gremlin.joystick_handling.VjoyStart()
        vs.reset()  # reset the vjoy start data

        remote_control = gremlin.remote.remote_control
        remote_control.applyClientOperation(settings.startup_remote_operation, settings.startup_remote_clients)
        remote_control.applyOutputMode(settings.startup_remote_output_mode)
        el.profile_before_start.emit()  # tell components the profile is about to start

        ec = gremlin.execution_graph.ExecutionContext()
        ec.reset(force_rebuild=True)  # rebuild the execution tree

        build_error = ec.getLastBuildError()
        if build_error:
            syslog.error("Error building execution tree - aborting start.")
            self.stop()
            return False

        from gremlin.trigger_loops import find_trigger_loops

        loops = find_trigger_loops(ec.graph, profile, gremlin.shared_state.master_mode)
        if loops:
            from gremlin.ui.trigger_loops import confirm_trigger_loops

            if not confirm_trigger_loops(loops, parent=gremlin.shared_state.ui):
                gremlin.shared_state.profile_message_issued = True
                el.profile_deactivated.emit()
                return False

        config = gremlin.config.Configuration()
        verbose = config.verbose_mode_exec

        gremlin.shared_state.profile_state = True  # assume profile start ok

        # self.disableUi()

        # gc.collect()

        # update hardware list for any missing devices
        gremlin.joystick_handling.scanDinput()

        # indicate we're in run mode
        gremlin.shared_state.is_running = True
        from gremlin.maestro import Maestro

        Maestro().resetOutputUsage()
        gremlin.windows_event_hook.setRunning(True)

        # Reset states to their default values
        self._inheritance_tree = inheritance_tree
        self._reset_state()

        # clear any startup routines
        gremlin.input_devices.start_registry.clear()
        gremlin.input_devices.stop_registry.clear()
        gremlin.input_devices.mode_registry.clear()

        config = gremlin.config.Configuration()
        verbose_detailed = config.verbose_mode_details
        verbose = config.verbose_mode_details

        # store the startup mode in the UI so it can be restored later
        self._startup_profile = gremlin.shared_state.current_profile
        self._startup_mode = gremlin.shared_state.current_mode

        # Check if we want to override the start mode as determined by the
        # heuristic

        if not start_mode:
            start_mode = gremlin.shared_state.current_profile.get_start_mode()

        syslog.info(f"Startup mode: {start_mode}")
        syslog.info(f"Verbosity options: {gremlin.util.ansiText('on', 'green') if config.verbose else gremlin.util.ansiText('off', 'red')}")
        config.dumpVerboseModes()

        # Set default macro action delay
        gremlin.macro.MacroManager().default_delay = settings.default_delay

        # Retrieve list of current paths searched by Python
        system_paths = [os.path.normcase(os.path.abspath(p)) for p in sys.path]

        # Load the generated code
        try:
            # Populate custom module variable registry
            var_reg = gremlin.user_plugin.variable_registry
            for plugin in profile.plugins:
                # Perform system path mangling for import statements
                path, _ = os.path.split(os.path.normcase(os.path.abspath(plugin.file_name)))
                if path not in system_paths:
                    system_paths.append(path)

                # Load module specification so we can later create multiple
                # instances if desired
                spec = importlib.util.spec_from_file_location("".join(random.choices(string.ascii_lowercase, k=16)), plugin.file_name)

                _, plugin_basename = os.path.split(plugin.file_name)

                # Process each instance in turn
                for instance in plugin.instances:
                    # Skip all instances that are not fully configured
                    if not instance.is_configured():
                        syslog.warn(
                            f"Warning: User plugin '{plugin_basename}': instance '{instance.name}' reports not configured - skipping runtime activation"
                        )
                        continue

                    # Store variable values in the registry
                    for var in instance.variables.values():
                        var_reg.set(plugin.file_name, instance.name, var.name, var.value)

                    # Load the modules
                    if os.path.isfile(plugin.file_name):
                        tmp = importlib.util.module_from_spec(spec)
                        tmp.__gremlin_identifier = (plugin.file_name, instance.name)
                        spec.loader.exec_module(tmp)
                        if instance.plugin_module is not None:
                            instance.plugin_module.register_runtime(self.event_handler)
                            gremlin.input_devices.start_registry.add(instance.plugin_module._start_runtime)
                            gremlin.input_devices.stop_registry.add(instance.plugin_module._stop_runtime)
                    else:
                        basename = os.path.basename(plugin.file_name)
                        MessageBox(prompt=f"Plugin {basename} was not found and will not be loaded.")

            # Update system path list searched by Python
            sys.path = system_paths

            # master mode name
            master_mode = gremlin.shared_state.master_mode

            # Create callbacks fom the user code
            callback_count = 0
            for dev_id, modes in gremlin.input_devices.callback_registry.registry.items():
                for mode, events in modes.items():
                    for event, callback_list in events.items():
                        for callback in callback_list.values():
                            self.event_handler.addCallback(dev_id, mode, event, callback[0], callback[1])
                            callback_count += 1

            # Add a fake keyboard action which does nothing to the callbacks
            # in every mode in order to have empty modes be "present"
            for mode_name in gremlin.profile.mode_list():
                self.event_handler.addCallback(gremlin.joystick_handling.invalidDeviceGuid(), mode_name, None, lambda x: x, False)

            # reset functor latching
            container_plugins = gremlin.plugin_manager.ContainerPlugins()
            container_plugins.reset_functors()

            mode_source = gremlin.shared_state.current_profile.traverse_mode()
            mode_source.sort(key=lambda x: x[0])  # sort parent to child
            mode_list = [mode for (_, mode) in mode_source]  # parent mode first

            assert master_mode in mode_list, "master mode missing"

            # XXX todo: check that callbacks are setup for master mode on profile start as they are missing from the callback stack

            # ensure all profile modes are in the execution graph if they are defined - this is so we can search them
            graph_mode_nodes = {}
            for mode in mode_list:
                graph_mode_node = gremlin.execution_graph.ExecutionGraphModeNode(mode)
                graph_mode_node.parent = ec.graph
                graph_mode_nodes[mode] = graph_mode_node

            device_node: gremlin.base_profile.ProfileDeviceNode
            for device_node in profile.devices.values():
                device_guid = device_node.device_guid
                device = gremlin.joystick_handling.getDevice(device_guid)
                if not device or device.disabled:
                    if verbose:
                        syslog.info("CALLBACK: skipping a device (this is normal if the device is disabled):")
                        syslog.info(f"\t{device_node!s}")
                    continue

                if device.device_type == DeviceType.StarCitizen and device.connected:
                    from gremlin.ui.star_citizen import get_device

                    get_device()
                if device.device_type == DeviceType.Loopback and not config.startup_loopback_enabled:
                    continue

                device_name = device.name
                if verbose:
                    syslog.info(f"CALLBACK: device: {device_node!s}")

                profile_mode_node: gremlin.base_profile.ProfileModeNode
                for mode_name, profile_mode_node in device_node.modes.items():
                    if mode_name not in graph_mode_nodes:
                        # special mode or mode not present in profile
                        continue

                    graph_mode_node = graph_mode_nodes[mode_name]

                    for input_type, input_map in profile_mode_node.config.items():
                        for input_item in input_map.values():
                            # Only add callbacks for input items that actually
                            # contain actions
                            if not input_item:
                                continue

                            if len(input_item.containers) == 0:
                                # no containers = no actions = skip
                                # if verbose: syslog.info(f"\t\tno containers")
                                continue

                            if verbose:
                                syslog.info(f"\t{input_item.display_name}")

                            self.event_handler.registerInputItem(mode_name, input_item)

                            event = gremlin.event_handler.Event(
                                event_type=input_type,
                                device_guid=device_guid,
                                mode=mode_name,
                                identifier=input_item.input_id,
                                override_input_type=input_item.getOverrideInputType(),
                                extra_data={"input_item": input_item},
                            )

                            # Create possibly several callbacks depending
                            # on the input item's content
                            callbacks = []
                            for container in input_item.containers:
                                if not container.hasOutput():
                                    if verbose:
                                        syslog.warning(
                                            f"CALLBACK: device: {device_name}: input: {input_item.display_name}: warning: zero output container ignored"
                                        )
                                    continue
                                if not container.is_valid():
                                    continue

                                callbacks.extend(container.generate_callbacks(graph_mode_node))

                            for cb_data in callbacks:
                                if cb_data.event is None:
                                    if verbose:
                                        syslog.info("\t\tcallback: ")
                                        if not hasattr(cb_data.callback, "execution_graph"):
                                            continue
                                        for functor in cb_data.callback.execution_graph.functors:
                                            if hasattr(functor, "action_set"):
                                                for action in functor.action_set.functors:
                                                    if isinstance(action, gremlin.input_item.BaseActivationCondition):
                                                        syslog.info(f"\t\t\tActivation Condition: target :{action.target.name}")
                                                    else:
                                                        import action_plugins.map_to_simconnect

                                                        syslog.info(f"\t\t\tAction: {action._name}")
                                                        if isinstance(action, action_plugins.map_to_simconnect.MapToSimConnectFunctor):
                                                            syslog.info(f"\t\t\t\tCommand:: {action.command}")
                                            elif hasattr(functor, "action_sets"):
                                                for action_set in functor.action_sets:
                                                    if not isinstance(action_set, list):
                                                        action_set = [action_set]
                                                    for action_item in action_set:
                                                        for action in action_item.functors:
                                                            if isinstance(action, gremlin.input_item.BaseActivationCondition):
                                                                syslog.info(f"\t\t\tActivation Condition: target :{action.target.name}")
                                                            else:
                                                                import action_plugins.map_to_simconnect

                                                                syslog.info(f"\t\t\tAction: {action._name}")
                                                                if isinstance(action, action_plugins.map_to_simconnect.MapToSimConnectFunctor):
                                                                    syslog.info(f"\t\t\t\tCommand:: {action.command}")
                                            else:
                                                syslog.info(f"\t\t\tFunctor: {functor}")

                                    self.event_handler.addCallback(
                                        device_node.device_guid,
                                        mode_name,
                                        event,
                                        cb_data.callback,
                                        input_item.always_execute,
                                        extra_data={"input_item": input_item},
                                    )
                                else:
                                    self.event_handler.addCallback(
                                        dinput.GUID_Virtual,
                                        mode_name,
                                        cb_data.event,
                                        cb_data.callback,
                                        input_item.always_execute,
                                        extra_data={"input_item": input_item},
                                    )

            # handle multimode actions - ensure they are hooked - these actions are actions that can process data for multiple modes such as gated axis
            nodes = ec.findActions("gated-axis")
            multimode_functors = []
            for node in nodes:
                if hasattr(node.functors, "__iter__"):
                    multimode_functors.extend(node.functors)
                else:
                    multimode_functors.append(node.functors.functor)

            self._multimode_functors = multimode_functors

            for functor in self._multimode_functors:
                functor.profile_start()

            # Create merge axis callbacks
            try:
                self._register_merge_axes(profile, master_mode)

            except Exception as err:
                syslog.error("Error occured in CodeRunner MergeAxis - legacy merge axis disabled")
                syslog.error(f"{err}\n{traceback.format_exc()}")

            # setup callbacks for state data changes
            sd = gremlin.ui.state_device.StateData()
            state_device_guid = gremlin.shared_state.state_tab_guid

            for key, input_item in sd.getStates().items():
                callbacks = []
                for container in input_item.containers:
                    if not container.is_valid():
                        # test = container.is_valid()
                        syslog.warning(
                            f"CALLBACK: device: State: input: {input_item.display_name}: "
                            f"warning: Incomplete container ignored "
                            f"(id={getattr(container, 'id', '?')})"
                        )
                        continue
                    callbacks.extend(container.generate_callbacks())
                if verbose and callbacks:
                    syslog.info(f"CALLBACK: State [{key}]: registered {len(callbacks)} container callback(s)")
                for cb_data in callbacks:
                    event = gremlin.event_handler.Event(
                        event_type=InputType.State, device_guid=state_device_guid, identifier=input_item.input_id, extra_data={"input_item": input_item}
                    )
                    magic = eh.getMagic(event)
                    self.event_handler.registerMappedInput(state_device_guid, master_mode, InputType.State, magic, input_item)
                    self.event_handler.addCallback(state_device_guid, master_mode, event, cb_data.callback, input_item.always_execute)

            # voice recognition callback setup
            if config.startup_voice_enabled:
                vd = gremlin.ui.voice_device.VoiceData()
                input_item = vd.getVoiceInputItem()  # latch input
                vd.ptt_input_item = input_item
                if input_item:
                    # voice device is latched to an input to manage recognition on/off and toggle
                    if verbose:
                        syslog.info(f"Voice latch input found for input item: {input_item.display_name}")
                    valid = True
                    match input_item.input_type:
                        case InputType.JoystickButton | InputType.JoystickHat:
                            # latch is a joystick button or hat
                            identifier = input_item.input_id

                        case InputType.KeyboardLatched:
                            # latch is a latched keyboard key
                            key: gremlin.keyboard.Key = input_item.key
                            if key is None:
                                valid = False
                            else:
                                identifier = key.key_tuple

                        case InputType.State:
                            # latch is a state mode
                            identifier = input_item.key
                            if identifier is None:
                                valid = False
                    if valid:
                        # event to respond to
                        device_guid = input_item.device_guid
                        input_type = input_item.input_type

                        event = gremlin.event_handler.Event(
                            event_type=input_type, device_guid=device_guid, identifier=identifier, extra_data={"input_item": input_item}
                        )
                        # callback to execute when that input event occurs
                        callback = vd.execute_callback  # what to call on the hook
                        magic = eh.getMagic(event)
                        self.event_handler.registerMappedInput(
                            device_guid=device_guid, mode=master_mode, input_type=input_type, magic=magic, input_item=input_item
                        )

                        self.event_handler.addCallback(
                            device_guid=device_guid,
                            mode=master_mode,
                            event=event,
                            callback=callback,
                            permanent=input_item.always_execute,
                            extra_data=event.extra_data,
                        )

                # mappings for voice inputs
                vd.clearCallbacks()
                for key, input_item in vd.items():
                    input_node = ec.getInputItemNode(input_item)
                    assert input_node is not None, f"Input node not found for input item: {input_item}"
                    vd.registerGraphNode(input_item, input_node)

                    # mapping callbacks for voice inputs
                    callbacks = []
                    for container in input_item.containers:
                        if not container.is_valid():
                            # test = container.is_valid()
                            syslog.warning(
                                f"CALLBACK: device: Voice: input: {input_item.display_name}: "
                                f"warning: Incomplete container ignored "
                                f"(id={getattr(container, 'id', '?')})"
                            )
                            continue
                        callbacks.extend(container.generate_callbacks())
                    if verbose and callbacks:
                        syslog.info(f"CALLBACK: Voice [{key}]: registered {len(callbacks)} container callback(s)")
                    for cb_data in callbacks:
                        vd.addCallback(input_item, cb_data.callback)

            # Use inheritance to build input action lookup table
            self.event_handler.build_event_lookup(inheritance_tree)

            # vJoy indices selected through virtual input settings
            input_vids = gremlin.shared_state.current_profile.settings.getVirtualAsInputList()

            # list of vjoy device ID to force a release on
            for vid in input_vids:
                if vjoy.device_exists(vid):
                    vjoy_proxy = gremlin.joystick_handling.VJoyProxy()[vid]
                    vjoy_proxy.ensure_released()

            # set vjoy from profile defaults
            vjoy_devices = gremlin.joystick_handling.virtual_devices()
            for device_node in vjoy_devices:
                if not device_node.enabled or not device_node.connected:
                    continue
                # Skip unmatched / stub virtual devices (vjoy_id defaults to -1).
                if device_node.device_type == DeviceType.VJoy and not (isinstance(device_node.vjoy_id, int) and 1 <= device_node.vjoy_id <= 16):
                    continue

                device_id = device_node.device_id

                # set axes
                for id in (device_node.axis_sequence_to_input_id(i) for i in range(device_node.axis_count)):
                    enabled = profile.getStartAxisEnabled(device_id, id)
                    if enabled:
                        value = profile.getStartAxisValue(device_id, id)
                        if value is not None:
                            gremlin.joystick_handling.set_axis(device_id, id, value)

                # set buttons
                for id in range(1, device_node.button_count + 1):
                    value = profile.getStartButtonState(device_id, id)
                    if value is not None:
                        gremlin.joystick_handling.set_button(device_id, id, value)

            if verbose_detailed:
                self.event_handler.dump_callbacks()

            # hook vjoy debug data based on state
            vjoy_debug = vjoy.VjoyDebug()
            vjoy_debug.Hook()

            # Connect signals
            evt_listener = gremlin.event_handler.EventListener()

            # hook mouse events
            evt_listener.mouse_event.connect(self.event_handler.execute_event)

            # hook keyboard events
            evt_listener.keyboard_event.connect(self.event_handler.execute_event)

            # hook joystick input events
            evt_listener.joystick_event.connect(self.event_handler.execute_event)

            # hook virtual events
            evt_listener.virtual_event.connect(self.event_handler.execute_event)

            # hook midi events
            if config.startup_midi_enabled:
                evt_listener.midi_event.connect(self.event_handler.execute_event)

            # hook osc events
            if config.startup_osc_enabled:
                evt_listener.osc_event.connect(self.event_handler.execute_event)

            # hook stream deck plugin bridge events
            if config.startup_streamdeck_enabled:
                evt_listener.streamdeck_event.connect(self.event_handler.execute_event)

            # overlay HUD / OCR rule-as-button events (always available with overlay)
            evt_listener.overlay_event.connect(self.event_handler.execute_event)

            # # hook state events
            # evt_listener.state_event.connect(self.event_handler.execute_event)

            # set keyboard startup state for numlock - use global numlock or profile numlock
            # determine numlock state
            global_numlock_off = config.numlock_off

            profile_numlock_off = profile.get_force_numlock()
            profile_numlock_on = profile.get_force_numlock_on()
            if verbose:
                syslog.info(f"NumLock off state: global: {global_numlock_off}  profile off: {profile_numlock_off} profile on: {profile_numlock_on}")

            numlock_off = global_numlock_off or profile_numlock_off
            numlock_on = not global_numlock_off and not profile_numlock_off and profile_numlock_on

            if numlock_on:
                state = gremlin.keyboard.KeyMap.numlock_state()
                if verbose:
                    syslog.info(f"Numlock state: {state}")
                if not state:
                    # toggle numlock on
                    if verbose:
                        syslog.info("Numlock state: Forcing On")
                    gremlin.keyboard.KeyMap.toggle_numlock()

            elif numlock_off:
                state = gremlin.keyboard.KeyMap.numlock_state()
                if verbose:
                    syslog.info(f"Numlock state: {state}")
                if state:
                    # toggle numlock off
                    if verbose:
                        syslog.info("Numlock state: Forcing Off")
                    gremlin.keyboard.KeyMap.toggle_numlock()

            # monitor keyboard input state
            kb = gremlin.input_devices.Keyboard()
            evt_listener.keyboard_event.connect(kb.keyboard_event)

            # mark active
            evt_listener.gremlin_active = True

            # ensure remote gremlin client connected
            gremlin.remote.remote_server.start()
            gremlin.remote.remote_client.start()
            try:
                from gremlin.remote_video import sync_publisher_with_runtime

                sync_publisher_with_runtime()
            except Exception:
                pass

            # listen to MIDI
            if config.startup_midi_enabled:
                evt_listener.request_midi.emit(True)

            # listen to OSC
            if config.startup_osc_enabled:
                evt_listener.request_osc.emit(True)

            # Stream Deck plugin bridge
            if config.startup_streamdeck_enabled:
                from gremlin.ui import streamdeck_device as streamdeck_ui

                streamdeck_ui.ensure_bridge_started()

            # hook mode change callbacks
            evt_listener.runtime_mode_changed.connect(gremlin.input_devices.mode_registry.runtime_mode_changed, unique=True)

            # call start functions
            gremlin.input_devices.start_registry.start()
            gremlin.input_devices.periodic_registry.start()

            gremlin.macro.MacroManager().start()
            verbose = gremlin.config.Configuration().verbose

            # determine the profile start mode

            mode = start_mode
            if config.restore_profile_mode_on_start or profile.get_restore_mode():
                # restore the profile mode
                mode = profile.get_last_runtime_mode()
                syslog.info(
                    f"PROFILE START: Restoring the last active profile mode for this profile: '{mode}' - overriding profile start mode '{start_mode}' at user request"
                )

                if mode and mode not in mode_list:
                    syslog.error(f"Unable to restore profile mode: '{mode}' no longer exists - using '{start_mode}' instead.")
                    mode = start_mode
            else:
                syslog.info(f"PROFILE START: Restoring the last active profile mode for this profile: '{mode}'")

            sendinput.MouseController().start()

            if mode not in mode_list:
                syslog.error(f"Unable to select startup mode: '{mode}' no longer exists")
                mode = profile.get_default_mode()  # start the default mode instead

            # tell listener profiles are starting
            evt_listener.start()

            self.event_handler.resume()

            ec.registerCallbacks(eh.callbacks)

            self._configure_startup_outputs(profile)
            if config.startup_loopback_enabled:
                profile.loopback.start(emit=False)

            # hook profiles - this tells all functors to hook runtime events
            el.profile_hook.emit()

            # tell GremlinEx the profile started
            # this will also apply default start data and override prior data
            el.profile_start.emit()
            load_state = gremlin.shared_state.profile_state
            if load_state:
                # profile state ok = profile started correctly
                el.profile_started.emit()  # started event

                # multimode functor started call
                for functor in self._multimode_functors:
                    functor.profile_started()

                el.profile_after_start.emit()  # after start event

            # change to the start mode
            syslog.info(f"PROFILE START: Using profile start mode: '{mode}'")
            self.event_handler.change_mode(mode, force_update=True, startup=True)
            if load_state and config.startup_loopback_enabled:
                profile.loopback.start()

            return load_state

        except Exception:
            tb_msg = traceback.format_exc()
            # re-enable tabs
            el.profile_stopped.emit()
            # self.enableUI()
            syslog.error("Unable to launch profile:")

            syslog.error(f"Traceback: {tb_msg}")

            gremlin.util.display_error(f"Unable to launch profile due to an error: {tb_msg}")
            return False

    def _configure_startup_outputs(self, profile):
        """Queue startup state using saved provider identities, including failover.

        Legacy global axis defaults are applied first; explicit profile state
        overrides them. The startup writer resolves each output at apply time.
        """
        handling = gremlin.joystick_handling
        startup = handling.VjoyStart()
        # Preserve the existing button reset for connected vJoy requests,
        # including requests currently served by a failover output.
        for key, output in handling.vjoy_device_map(connected_only=True).items():
            for button_id in range(1, output.button_count + 1):
                startup.setStartState(key, button_id, False)

        for key, axis_id, value in profile.settings.get_initial_vjoy_axis_value_list():
            startup.setStartValue(key, axis_id, value)

        for device_id, state in profile._start_state.items():
            device = handling.get_virtual_device(device_id)
            key = handling.virtual_device_key(device) if device is not None else handling.parse_virtual_device_key(device_id)
            for axis_id, value in state.get("axis", {}).items():
                if state.get("enabled", {}).get(axis_id, False):
                    startup.setStartValue(key, axis_id, value)
            for button_id, pressed in state.get("buttons", {}).items():
                startup.setStartState(key, button_id, pressed)

    def _register_merge_axes(self, profile, master_mode):
        """Register each merge through normal mode-aware event dispatch."""
        self._merge_axes.clear()
        for entry in profile.merge_axes:
            if "vjoy" not in entry:
                continue  # skip entries that do not have a vjoy configuration
            try:

                merger = MergeAxis(entry["vjoy"]["vjoy_id"], entry["vjoy"]["axis_id"], entry["operation"])
                callbacks = []
                for name, callback in (("lower", merger.update_axis1), ("upper", merger.update_axis2)):
                    source = entry[name]
                    event = gremlin.event_handler.Event(event_type=InputType.JoystickAxis,
                        device_guid=source["device_guid"], identifier=source["axis_id"], is_axis=True)
                    callbacks.append((source["device_guid"], event, callback))
                for guid, event, callback in callbacks:
                    self.event_handler.addCallback(guid, entry.get("mode") or master_mode, event, callback, False)
                self._merge_axes.append(merger)
            except (KeyError, TypeError, ValueError):
                syslog.exception("Unable to register an incomplete merged-axis mapping")

    def stop(self):
        """Stops listening to events and unloads all callbacks."""

        # if self._sentry_timer is not None:
        #     self._sentry_timer.cancel()
        #     self._sentry_timer = None

        if not gremlin.shared_state.is_running:
            return  # not running - nothing to do

        started = last_checkpoint = perf_counter()
        timings = []

        def checkpoint(phase):
            nonlocal last_checkpoint
            now = perf_counter()
            timings.append((phase, now - last_checkpoint))
            last_checkpoint = now

        el = gremlin.event_handler.EventListener()
        eh = gremlin.event_handler.EventHandler()

        eh.stop_mode_queue()
        gremlin.macro.MacroManager().stop()
        checkpoint("mode queue and macros")

        # tell components we're stopping
        el.profile_stopping.emit()  # about to stop
        checkpoint("profile stop mappings")
        el.profile_stop.emit()  # stop

        # multimode functor stop
        for functor in self._multimode_functors:
            functor.profile_stop()
        checkpoint("component stop callbacks")

        # unhook vjoy debug data
        vjoy_debug = vjoy.VjoyDebug()
        vjoy_debug.UnHook()

        # stop remote client
        # gremlin.remote.remote_client.stop()
        # gremlin.remote.remote_server.stop()

        # call stop function in plugins
        gremlin.input_devices.stop_registry.start()
        gremlin.input_devices.stop_registry.stop()
        gremlin.input_devices.stop_registry.clear()
        el.runtime_mode_changed.disconnect(gremlin.input_devices.mode_registry.runtime_mode_changed)
        gremlin.input_devices.mode_registry.clear()

        # reset functor latching
        container_plugins = gremlin.plugin_manager.ContainerPlugins()
        container_plugins.reset_functors()

        # Disconnect all signals

        kb = gremlin.input_devices.Keyboard()
        el.mouse_event.disconnect(self.event_handler.execute_event)
        el.keyboard_event.disconnect(self.event_handler.execute_event)
        el.joystick_event.disconnect(self.event_handler.execute_event)
        el.virtual_event.disconnect(self.event_handler.execute_event)
        el.midi_event.disconnect(self.event_handler.execute_event)
        el.osc_event.disconnect(self.event_handler.execute_event)
        try:
            el.streamdeck_event.disconnect(self.event_handler.execute_event)
        except Exception:
            pass
        try:
            el.overlay_event.disconnect(self.event_handler.execute_event)
        except Exception:
            pass
        # el.state_event.disconnect(self.event_handler.execute_event)

        el.keyboard_event.disconnect(kb.keyboard_event)
        el.gremlin_active = False

        # Empty callback registry
        gremlin.input_devices.callback_registry.clear()
        self.event_handler.clear()

        # Stop periodic events and clear registry
        gremlin.input_devices.periodic_registry.stop()
        gremlin.input_devices.periodic_registry.clear()

        # stop
        gremlin.input_devices.start_registry.stop()
        gremlin.input_devices.start_registry.clear()

        sendinput.MouseController().stop()

        # Remove all claims on VJoy devices
        gremlin.joystick_handling.VJoyProxy.reset()
        checkpoint("runtime cleanup")

        # restore the startup mode and profile
        gremlin.shared_state.is_running = False
        gremlin.windows_event_hook.setRunning(False)
        try:
            from gremlin.remote_video import sync_publisher_with_runtime

            sync_publisher_with_runtime()
        except Exception:
            pass

        if self._startup_profile and gremlin.shared_state.current_profile != self._startup_profile:
            eh.change_profile(self._startup_profile)
        # change back to edit mode
        edit_mode = gremlin.shared_state.edit_mode
        eh.change_mode(edit_mode, emit=True, force_update=False)
        checkpoint("restore edit mode and profile")

        # hook profiles - this tells all functors to unhook runtime events
        el.profile_unhook.emit()

        # update mode
        el.edit_mode_ui_update.emit(edit_mode)

        # clear execution context
        ec = gremlin.execution_graph.ExecutionContext()
        ec.clear()
        checkpoint("unhook and clear execution graph")

        # Notify the UI after runtime state and callbacks have been restored.
        # Stopping does not require rebuilding every device tab.
        el.profile_stopped.emit()
        checkpoint("completion callbacks")
        elapsed = last_checkpoint - started
        if elapsed >= 1.0:
            details = ", ".join(f"{phase} {duration:.3f}s" for phase, duration in timings)
            syslog.warning("PROFILE: Slow runtime teardown (%.3fs): %s", elapsed, details)

    def _reset_state(self):
        """Resets all states to their default values."""
        first_node = self._inheritance_tree.children[0].name
        self.event_handler.active_mode = first_node
        self.event_handler.previous_mode = first_node
        gremlin.input_devices.callback_registry.clear()


class VJoyCurves:
    """Handles setting response curves on vJoy devices."""

    def __init__(self):
        """Creates a new instance"""
        self.profile_data = None

    def mode_changed(self, mode_name):
        """Called when the mode changes and updates vJoy response curves.

        :param mode_name the name of the new mode
        """
        if not self.profile_data:
            return

        vjoy = gremlin.joystick_handling.VJoyProxy()
        for guid, device in self.profile_data.items():
            if mode_name in device.modes:
                for aid, data in device.modes[mode_name].config[InputType.JoystickAxis].items():
                    # Get integer axis id in case an axis enum was used
                    axis_id = vjoy_module.vjoy.VJoy.axis_equivalence.get(aid, aid)
                    vjoy_id = gremlin.joystick_handling.vjoy_id_from_guid(guid)

                    if len(data.containers) > 0 and vjoy_id in vjoy and vjoy[vjoy_id].is_axis_valid(axis_id):
                        action = data.containers[0].action_sets[0][0]
                        if hasattr(action, "deadzone"):
                            vjoy[vjoy_id].axis(aid).set_deadzone(*action.deadzone)
                        vjoy[vjoy_id].axis(aid).set_response_curve(action.mapping_type, action.control_points)


class MergeAxis:
    """Merges inputs from two distinct axes into a single one."""

    def __init__(self, vjoy_id: int, input_id: int, operation: gremlin.types.MergeAxisOperation):
        self.axis_values = [0.0, 0.0]
        self.vjoy_id = vjoy_id
        self.input_id = input_id
        self.operation = operation

    def _update(self):
        """Updates the merged axis value."""
        value = 0.0
        if self.operation == gremlin.types.MergeAxisOperation.Average:
            value = (self.axis_values[0] - self.axis_values[1]) / 2.0
        elif self.operation == gremlin.types.MergeAxisOperation.Minimum:
            value = min(self.axis_values[0], self.axis_values[1])
        elif self.operation == gremlin.types.MergeAxisOperation.Maximum:
            value = max(self.axis_values[0], self.axis_values[1])
        elif self.operation == gremlin.types.MergeAxisOperation.Sum:
            value = gremlin.util.clamp(self.axis_values[0] + self.axis_values[1], -1.0, 1.0)
        else:
            raise gremlin.error.GremlinError(f'Invalid merge axis operation detected, "{self.operation!s}"')

        gremlin.joystick_handling.set_axis(self.vjoy_id, self.input_id, value)

    def update_axis1(self, event: gremlin.event_handler.Event):
        """Updates information for the first axis.

        :param event data event for the first axis
        """
        self.axis_values[0] = event.value
        self._update()

    def update_axis2(self, event: gremlin.event_handler.Event):
        """Updates information for the second axis.

        :param event data event for the second axis
        """
        self.axis_values[1] = event.value
        self._update()
