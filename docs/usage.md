# GremlinEx usage guide

Use this guide to build and test an m77 profile that drives a virtual joystick or gamepad, sends keyboard and mouse commands, or controls an OSC device or simulator directly. See the [Overview](overview.md) for the major features and the [Action Reference](actions.md) for individual mapping controls.

## Use Cases and Solutions

Browse [Use Cases and Solutions](use_cases_and_solutions.md) for step-by-step examples.

## Set up an m77 profile

1. Connect your controllers and open GremlinEx. Under **Options → Modules**, enable the optional integrations you plan to use. Restart if prompted.
2. Create or open a profile. Select the mode you want to edit and open the source device tab. For a configurable device such as Keyboard, OSC, Voice, or Loopback, add the input before mapping it.
3. Select an input, add a **Basic** container, then add an action for the destination. Use **Virtual Remap** for a virtual joystick or Maestro gamepad, **Map to Keyboard/Mouse Ex** for shortcuts, clicks, or wheel events, and **Map to Mouse Ex** for pointer movement.
4. Set the destination and save the profile. Activate the profile and try the input in **Tools → Input Viewer** and in the target application. For button mappings, test both the press and release.
5. Deactivate the profile to edit it. When moving the profile to another machine, copy the XML, the companion JSON, and any referenced files together.

![Annotated GEX mapping workspace showing the device input list, action selector, container selector, and their Add buttons.](assets/ui_overview_2.png)

For a game that expects a virtual controller, [configure the controller first](#virtual-controllers). Choose a joystick for games that accept axes, buttons, and hats. Choose an XInput gamepad for games that expect Xbox-style controls. Keyboard, mouse, OSC, and direct simulator mappings can work without a virtual controller.

## Merge a profile

Use **File → Merge Profile…** to bring selected mappings, modes, plugins and panels into a **new copy** of the open profile. Start with the profile whose settings you want to keep. The profile you select in the file picker supplies the additions.

1. Stop and save the current profile. Choose **File → Merge Profile…** and select a trusted source `.xml` file. Keep the matching `.json` in the same folder so GEX can find its page layouts. Plugins and panel scripts can execute Python.
2. Check the source items you want. GEX remembers previous selections and remapping choices, so review the checked rows on each import.
3. Under **Conversion**, choose whether to convert legacy keyboard and vJoy actions and legacy speech to Edge AI TTS. Both options start enabled.
4. Click **Review merge…**. GEX presents the choices that apply to your selection. Review them before saving.

### Choose what to bring across

| Branch | What to select |
| --- | --- |
| **Devices** | Check a whole device or expand it and select individual inputs. Use **Mode / type** to distinguish the same control in different modes. |
| **Additional modes** | Required modes and their parents come across automatically. Select extra modes to include them even without mappings. |
| **Plugins** | Check all plugins or individual modules. A plugin's Python file must be available when the merged profile loads. |
| **Overlays and web panels** | Select individual pages or the whole group. Include the corresponding **Devices → Overlay/Web** inputs for mapped controls. Reassign trusted local page modules after import. |
| **Bitfocus panels** | Select the pages you need. GEX skips them if Companion is unavailable. Check the publication and feedback settings before use. |

### Resolve modes, devices and conflicts

- **Map modes** lets you use or create a mode, map it to an existing mode, or skip it and its dependent mappings. Check the inheritance shown beside each source mode.
- **Singleton plugins** prevents a second copy of a single-instance plugin. **Skip** keeps the current instance. **Replace** uses the imported configuration. **Upgrade**, when available, keeps existing settings and merges new bindings.
- **Map devices** lets you redirect missing hardware to a local device, skip it or add an input device as disconnected. For missing outputs, choose a virtual controller or skip the output. With the bridge enabled, **Create or activate** can provision a GEX device during review, before you save the profile.
- **Map missing controls** lets you select a compatible control or skip it. For example, redirect an unavailable axis to a spare axis on the selected controller. Check both input and output assignments.
- **Unresolved plugin conditions** lets you skip dependent mappings or keep them if the required plugin will register the condition when it loads. Verify retained conditions before activating.

If two mappings target the same input in the same mode, **Resolve conflicts** applies one policy to the conflicts in this merge. **Skip existing mappings** is the initial default. **Append** keeps both sets of actions, which can cause a command to run twice. **Replace** substitutes the imported mappings for the existing ones.

### Review and save the copy

Check **Merge statistics**, **Required modules** and **Details** for skipped mappings or unavailable devices. Click **Merge and save copy…** and choose a new name with neither an existing XML nor a matching JSON file. GEX writes both files, enables the listed modules and opens the merged profile. Some services require a restart.

Check each affected mode in **Tools → Input Viewer** and test the outputs. Keep the original files until you have verified the copy. For a worked example, [merge the Star Citizen demo](devices/star_citizen_user_guide.md#merge-the-star-citizen-demo-profile).

## Build and test mappings

See [Input Panel, Filters, and Pagination](input_panel_user_guide.md) to find an input, limit the displayed rows, and jump between pages.

### Containers

A container controls when and how its actions run. Use **Basic** for a direct mapping, or [Sequence](containers/sequence_user_guide.md) when commands need ordered steps and timing. For example, a cockpit setup sequence can send a simulator command, wait, then play a confirmation. See the [Container Reference](containers.md).

### Conditions

Add conditions when a mapping should run only while a button is held, an axis is in range, or a state has a particular value. A container condition applies to all its actions. An action condition applies to that action. Test the mapping with the condition both satisfied and unsatisfied.

See the [Conditions User Guide](conditions_user_guide.md) for all available condition types and examples of combining **All** and **Any** rules.

For a throttle detent or a flap selector that crosses several positions, use [Gated Axis](actions/gated_axis_user_guide.md) to trigger actions at gates or ranges. Use [calibration](#axis-calibration) and [response curves](curve_editor_user_guide.md) to shape the axis value itself.

![Conditions tab on the right edge of a mapping container.](assets/condition_tab.png)

#### Telemetry and OSC conditions

For provider setup, telemetry triggers, and overlay readouts, see the [Game Telemetry User Guide](telemetry_user_guide.md).

Add a **Telemetry Condition** to an action or container. Select **GEX telemetry** and choose a command from the catalog, or select **Incoming OSC** and enter the exact address, such as `/panel/gear`. Enable the OSC module to receive messages. For tests that use a value, select its argument position starting at 1.

![Telemetry Condition configured for Incoming OSC with the address /panel/temperature, test Range entered, argument 1, and bounds 80 and 100.](assets/telemetry-condition-editor.png)

| Test | When it passes |
| --- | --- |
| **Message received** | The matching message caused the mapping event. An incoming OSC message can pass even if it has no arguments or repeats the previous values. |
| **Argument changed** | The selected argument differs from its value in the previous message at the same address. The first message establishes the comparison. |
| **Pressed (nonzero)** or **Unpressed (zero)** | The latest numeric or Boolean argument is nonzero or zero, respectively. |
| **Range entered** or **Range exited** | The matching message moves a numeric argument into or out of the range. The first valid value establishes its starting position. |
| **In range** | The latest numeric argument is between the minimum and maximum, including both endpoints. |

For a message event or range crossing, map the address on the **OSC** tab and add the condition to that mapping. Use **Trigger → Message received** to pass every incoming OSC packet to the mapping, or combine the condition with an existing input trigger. For example, use **Range entered** on `/panel/temperature`, argument 1, from `80` to `100`, to play a cue when consecutive readings move into that interval. GEX telemetry uses the updates emitted by its provider.

You can also gate an unrelated input with a level test. For example, add **Pressed (nonzero)** for `/panel/gear` to a joystick-button action to run it only when the last gear message carried a nonzero value. A missing argument or unavailable reading leaves the condition unsatisfied. [OSC input and trigger setup](devices/osc_device_user_guide.md#configure-triggers)

### Axis calibration

Open the axis calibration controls and move the physical axis through its full travel. Set the center for a self-centering axis and add a deadzone if it moves while idle. Use the input curve to shape response in the selected mode. Compare the live input with the processed output in **Input Viewer** before assigning that output in the game. For jitter or repeated axis events, see [Axis filtering](input_panel_user_guide.md#axis-filtering). For linked axis processing, see [AFCS](#afcs-axis-flow-designer).

![Calibration control in the input toolbar.](assets/calibration_button.png)

### Advanced input processing

- **Combine axes.** In **Virtual Remap**, use **Merge Axis** to average two toe brakes into one brake axis or use one axis to trim another. Use an [AFCS graph](#afcs-axis-flow-designer) when you need several processing stages. [Merge axes](actions/map_to_virtual_user_guide.md#merge-axes)
- **Use one axis for several commands.** Use **Gated Axis** to split or rescale travel. For example, crossing into a throttle detent can press a virtual button or send a keystroke. [Gated Axis User Guide](actions/gated_axis_user_guide.md)
- **Drive an axis from buttons or an encoder.** Use stepped values for discrete flap positions, encoder pulses for trim, or PID for a smooth move between target values. [Control an axis with two inputs](actions/map_to_virtual_user_guide.md#control-an-axis-with-two-inputs)

### Profile modes

Use **Manage Profile Modes** to create contexts such as flight, landing, or ground operation. Put shared mappings in a parent mode and add context-specific mappings to its child modes. Select the mode you want to edit before adding a mapping. To change the active mode at runtime, map a control to **Switch Mode** or **Temporary Mode Switch**. The **Mode/Profile** device can also run actions when a profile starts or stops, or when a mode changes.

### Profile settings

To select a startup mode, initialize states, or run startup actions, see [Profile Startup and States](profile_startup_user_guide.md).

Use the **Profile Settings** tab to select the startup mode and configure profile-specific device settings. Under **Virtual as Input → Configure…**, select a local Maestro or vJoy joystick if its controls should appear as an input tab. GEX Rail can also be selected here. Its controls update when GEX writes to the cab, and you can use them in joystick mappings and conditions.

Set **Keyboard and mouse target** in **Profile Settings** or **Profile Options** if keyboard and mouse outputs should reach a named process. Enter an executable name such as `StarCitizen.exe` or click **Select…** to pick a running process or browse to an `.exe`. Save the profile. Leave the field blank to send output to the foreground window. A keyboard action or Web page with its own keyboard target uses that selection for keystrokes.

With **Maestro** enabled, a GremlinEx installation registered by Setup can use the local Bridge's **gex-kbd** and **gex-mouse** for actions without a process target. Protected installations in Program Files can use the pipe without elevation. GEX falls back to Windows input when the pipe is unavailable or access is denied. Process-targeted mappings use Windows input. See the [Maestro Bridge local HID setup](https://github.com/muchimi/GEXMaestroBridgeService#local-keyboard-and-mouse).

The named process needs an available window. GremlinEx briefly focuses that window to send keystrokes. It sends targeted mouse actions using Windows messages, which games that require raw input may ignore.

Use **Profile Options** to choose the profile’s Num Lock behavior on activation. [Num Lock settings and precedence](actions.md#numlock-behavior)

![Profile Settings with Profile Start Mode, Keyboard and mouse target, and the Virtual as Input Configure button.](assets/gex-profile-settings.png)

### Profile mapping

Use process-based profile mapping if you want GremlinEx to load a profile when an associated application gains focus. Use **Keep profile active when focus is lost** if mappings should continue when you switch windows. Set **Keyboard and mouse target** separately when the active profile should send output to an application in the background.

### Templates

Use **Save template** on a mapped input to name a template, add a description and keywords, and save its containers and actions. After saving, you can replace the input’s regular mappings with a link to the catalog entry. The editor can also save a mapping as legacy XML.

Use **Load template** to open the catalog. Search by name, description, or keyword, and use the pager to browse the results. The catalog starts by showing templates compatible with the input’s linear or momentary behavior. You can add a link, create or duplicate a template, or mark multiple templates for XML export. When importing XML, select or mark the entries to import.

Each linked template appears as its own row in the mapping editor. Open **Edit shared template** to edit its contents, or use that row’s **Conditions** tab to gate the whole entry for this input. Conditions inside the shared template apply wherever the template is linked. **Convert to regular mapping** copies the current contents into the input and preserves both levels of conditions.

The catalog lives in `mapping_templates.sqlite3` in the GremlinEx user data directory. Profiles store template IDs and per-input conditions. Shared edits take effect the next time a profile is activated. Removing a template from the catalog hides it from the picker while preserving existing links. When moving templates to another machine, import their XML export to restore the template IDs. Review device, mode, and state references in the receiving profile. For a complete overlay layout with media, use an [overlay package](#share-an-overlay).

## Virtual controllers

[Compare linear and momentary inputs in the Virtual Remap diagram](actions/map_to_virtual_user_guide.md#how-virtual-remap-routes-an-input) to choose an axis or button output.

Choose GEX Maestro Bridge for a virtual joystick or Xbox 360-style XInput gamepad. Existing setups can use vJoy for virtual joysticks or ViGEm with **Map to Gamepad**. Create the virtual controller before assigning its controls in the game.

GEX and Maestro Bridge installers select **gex-rail** train cab support by default. GEX installs or upgrades Maestro Bridge as needed and includes the train cab demo panel. Clearing the installer option preserves existing cabs. To add one later, select the experimental **gex-rail** profile in GEX's Maestro device manager. Its seven axes and 44 buttons are available to GEX output mappings. The cab's display and speaker state are available through the **GEX Rail** telemetry module when the simulator sends those reports.


1. For Maestro, enable **Maestro** in Modules, then open **Tools → Maestro Devices…**. Connect to the bridge service, mark the device **Active on host**, check **Include in Gremlin**, and select **Apply to Gremlin**. For an existing vJoy setup, use its configured controller. Run one stack at a time because Maestro and vJoy/ViGEm can conflict.
2. On the source input, add **Virtual Remap** for Maestro or vJoy. For an existing ViGEm gamepad, use **Map to Gamepad**. Pick the device and the control to drive. For a joystick, that can be an axis, button, or hat. For a Maestro gamepad, it can be a stick axis, trigger, button, or D-pad direction.
3. Start the profile and check the destination in **Tools → Input Viewer**. Use **Select Used** to focus the viewer on controls the profile references. Assign the virtual output in the game once it responds in GremlinEx.

If a saved device changed or you are migrating from vJoy to Maestro, save a backup, stop the profile, and use **Tools → Remap Profile Device…**. Review the input and output replacements before applying them. Follow the [vJoy migration walkthrough](use_cases_and_solutions.md#migrate-vjoy-to-maestro) for a worked example. See the [Virtual Remap guide](actions/map_to_virtual_user_guide.md) for device setup and mapping modes.

### Loopback device

Use **Loopback** to pass an axis or button between mappings in the same profile. In the **Loopback** tab, create a named control, such as `brake-mix` or `panel-toggle`. Map a source to it with **Virtual Remap**, then add actions to that named input or read it with a joystick condition. Set its startup value under **Settings** if needed. A game can receive the result through a separate output action. See the [Loopback Device User Guide](devices/loopback_device_user_guide.md).

### State device

[Follow the state diagram](devices/state_device_user_guide.md#how-states-and-conditions-work-together) to see how two switches can enable a separate command and play a ready sound.

Use the **State** device for named flags, such as whether an annunciator is armed. Define the state, use [Map to State](actions/map_to_state_user_guide.md) to set, clear, toggle, or pulse it, and use a state condition to gate other actions. The state picker can search by partial name, category, and attribute. States can also drive an overlay LED or Stream Deck key appearance. See the [State Device User Guide](devices/state_device_user_guide.md).

## OSC device (Open Sound Control)

Use the **OSC** tab to map incoming messages or shared game telemetry. The same editor can turn a source value into a continuous axis or a button event.

1. Enable **OSC** in **Options → Modules**. To receive messages from another app, check the receive address and port under **Options → OSC**. The default receive port is UDP `8000`.
2. Add an OSC input. Select **OSC** for incoming messages, then specify the address and argument. Select **Game telemetry** for a supported game reading.
3. Configure the input as an axis or a button. For a button, set the threshold or transition rules that define its press and release. Add a container and action, start the profile, then send a message or change the reading in the simulator.
4. Use **Profile Options → Telemetry…** to select the readings the profile processes. Points used by existing mappings and supported overlay bindings stay enabled.

To send an OSC message from a mapping, use **Map to OSC Ex** and set the target IP, port, command address, and any arguments the receiver expects. See the [OSC Device User Guide](devices/osc_device_user_guide.md) for connection tests and examples. For an Elgato deck managed by Companion, see the [Bitfocus Companion Setup Guide](devices/bitfocus_companion_setup_guide.md).

### Microsoft Flight Simulator

Enable **SimConnect (MSFS)** in Modules and connect to the simulator. Use **Map to SimConnect** for commands and the telemetry picker for readings such as indicated speed or altitude. Install the optional GEX WASM module for simulator calculator expressions and the associated LVar access. The SimConnect tools also include experimental situation save and recall. See the [SimConnect Configuration Guide](actions/simconnect_configuration_user_guide.md) and the [SimConnect Action Guide](actions/map_to_simconnect_user_guide.md).

### User plugins

With the profile stopped, open **Plugins → Add Plugin** and choose a Python file. Select its instance to configure settings and bind triggers. If the plugin exposes buttons or axes, open its device tab or **Map Plugin Inputs** to assign actions.

Try [ScreenSnapShot](plugins/screenshot_user_guide.md) for button events or [OpenTrack](devices/opentrack_user_guide.md) for axes. To build your own device and configuration panel, follow [Write a custom GEX plugin](plugins/writing_a_plugin.md).

### Star Citizen

See the [Star Citizen Plugin User Guide](devices/star_citizen_user_guide.md) to set up telemetry and use game states in mappings and overlays.

## Overlay pages and Web panels

Enable **Overlay** under **Options → Modules**, open the **Overlay** tab, and add a page. Configure its canvas for a desktop HUD, OBS capture, or **Web**. Add a widget and select a compatible source under **Input Bindings…**. **Virtual** covers Maestro, vJoy, and Loopback. **Game telemetry** and **OSC** can display axis values or button states.

- Use an **LED Status Light** for a button or state. Choose one, two, or three lenses and a horizontal or vertical layout. A three-light landing gear display can bind gear up to red, either transition state to amber, and gear down to green.
- Use a **Speed Tape**, **Altitude Tape**, or **Heading Tape** for axis or telemetry readings. Set the orientation, range, and tick marks to suit the source and the canvas.
- Enable **Interactive** to operate buttons, sticks, or other controls with **Output mappings…**. Add actions directly to a widget trigger, or use **Virtual Remap** to drive a shared Loopback input. Use **Map to Overlay** to change pages or control widget visibility and enablement. [Overlay output mappings](obs_overlay.md#output-mappings)

The [Overlay Designer guide](obs_overlay.md) covers widget setup, OBS capture, OCR, and a Star Citizen example.

### Open a Web panel

1. Under **Options → Overlay/Web**, check **Enable web services** and review **Web server port** (TCP 9100 on a fresh install). All Web pages share this HTTP port. Use **Firewall Setup…** to allow the configured port on a Private Windows network. [Firewall setup](web_overlay_user_guide.md#allow-http-through-windows-firewall)
2. Select **Web** in the page’s canvas settings. Click **Open in browser** to preview locally. Copy the **LAN URL** from the designer or **Options → Overlay/Web** to open the panel from a device on the same network. The copied URL includes the page ID. [Open a specific page](web_overlay_user_guide.md#link-directly-to-a-page)
3. Start the profile. The server lists its Web pages even if none are visible. Enable **Visible** and **Show at profile start** to open a particular panel at startup. To keep the chooser and pages available with the profile stopped, enable **Keep web server running in design mode**.
4. If the browser and the game share a computer, use the profile's [keyboard and mouse target](#profile-settings) or set **Canvas → Keyboard target** for the page's keyboard output.

Use **Contain (letterbox)** when the whole panel should stay visible at its designed proportions. See the [Web Overlay User Guide](web_overlay_user_guide.md) for browser controls and connection checks.

### Share an overlay

Stop the profile and use the yellow **Export overlay…** button to save an **Overlay package** (`.gexoverlay`). The package includes the layout and supported local media. In the receiving profile, use **Import overlay…**. Review any device assignments and select which missing states to create. Save the profile and verify the imported bindings. See [Share an overlay package](obs_overlay.md#share-an-overlay-package).

## Stream Deck device

For Stream Deck, Loupedeck and other supported button panels, start with [Bitfocus Companion](devices/bitfocus_companion_setup_guide.md). [Compare both connection diagrams](streamdeck.md#how-stream-deck-works-with-gex).

For the direct Elgato connection, enable the **StreamDeck Bridge** module. In **Options → Stream Deck**, enable the bridge and use **Install Stream Deck plugin…**. Keep the Elgato app running and place **JG Ex Button** or **JG Ex Dial** on the physical deck's layout. Use the connected deck's tab in GremlinEx to add virtual pages, assign actions, and configure feedback. **Map to Stream Deck** can change pages at runtime. See the [Stream Deck guide](streamdeck.md).

## Voice recognition device

Enable **Voice** in **Options → Modules**, add a phrase in the **Voice** tab, and map it to an action. Use **Recognition Options** to check the microphone and choose when GEX listens. [Set up push-to-talk and test your first voice command](devices/voice_commands_user_guide.md)

## SpaceMouse and head tracking

Enable **Space Mouse** in **Options → Modules** to map axes and buttons from supported 3Dconnexion SpaceMouse hardware. This integration is experimental.

Use the **OpenTrack** plugin to map head tracking axes. For Tobii Game Hub, configure the UDP input in OpenTrack and use a separate UDP port for OpenTrack’s output to GEX. [OpenTrack plugin setup](devices/opentrack_user_guide.md) · [Tobii Game Hub setup](https://help.tobii.com/hc/en-us/articles/28217654574865-How-to-do-Opentrack-setup-for-Tobii-Game-Hub)

## AFCS axis flow designer

Enable **AFCS** and name the inputs in the graph. On each physical axis, add **Map to AFCS** and select the corresponding graph input. Connect the inputs through the processing nodes to an output, such as an axis on a configured virtual controller. Test each source separately and then together in Input Viewer. Check whether any other mapping writes to the same output.

## Play Sound

Use **Play Sound/TTS** to play an audio file or generate a spoken message. Choose **Audio file**, **TTS (local)**, or **AI (Edge-TTS)**, then select the output device and test the level. If you share the profile, include its source audio or export the generated speech as a WAV file for the receiving machine. See the [Play Sound User Guide](actions/play_sound_user_guide.md).

## Remote control

Use one GremlinEx master to send mappings to GremlinEx clients on the same trusted LAN. Run the same build on both ends, configure the same broadcast port (UDP `6012` by default), and check that the client has the necessary output devices. Use the connection tests in **Options → Remote Control** before testing actions. For a video feed, enable video return on the client and select it in a **Remote View** overlay widget. See the [Remote Control Guide](remote_control.md).

## Troubleshooting

| Symptom | What to check |
| --- | --- |
| A mapping fails to run | Activate the profile, confirm its runtime mode, and look for the source event in Input Viewer. Check any conditions and verify a button also releases. |
| The source works but the game misses the output | Check the destination in Input Viewer or test the keyboard target. Confirm the game is bound to the intended controller. If it detects the physical controller as well, check the HidHide configuration and allow GremlinEx to see the hardware it needs. |
| A saved device is missing | Wake or reconnect the hardware and check device visibility. For a changed device identity, use **Remap Profile Device…** and review the proposed replacement. |
| The browser cannot reach the panel | Copy the current LAN URL and test it on the GremlinEx computer. Check that Web services are enabled, that the profile or design-mode server is running, and that the other device can reach the configured port on the same LAN. See the [Web Overlay troubleshooting guide](web_overlay_user_guide.md#troubleshooting). |

### Log file

Open the GremlinEx data folder with **Actions → Open GremlinEx folder**. Its default location is `%USERPROFILE%\Joystick Gremlin Ex`. The main log, `system.log`, resets at startup. Capture it after reproducing an issue and before restarting. Enable targeted verbosity when needed and restore the default level after the test.

### Antivirus false positives

If a security tool flags GremlinEx or an optional component, check the exact filename and detection name and confirm that the package came from the project's release channel. Use the security vendor's submission process to report a suspected false positive.

## More references

- [Command-line options](command_line.md)
- [Container Reference](containers.md)
- [Action Reference](actions.md)
- [Map to Keyboard/Mouse Ex User Guide](actions/keyboard_ex_user_guide.md)
- [Python scripting](scripting.md)
