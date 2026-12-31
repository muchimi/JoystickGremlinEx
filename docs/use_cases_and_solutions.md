# Use Cases and Solutions

Find step-by-step walkthroughs and working examples for controller mappings, cockpit panels, audio feedback, and scripting.

See the [Quick Start index](quick_start/index.md) for introductory guides.

- [Getting started](#getting-started)
- [Virtual controls and axes](#virtual-controls-and-axes)
- [Keyboard, macros, and sequences](#keyboard-and-sequences)
- [States and Loopback](#states-and-loopback)
- [Sound and OSC](#sound-and-osc)
- [Web panels and simulator demos](#web-panels-and-demos)
- [Gauge designs](#gauges)
- [Scripting and plugins](#scripting-and-plugins)
- [Command line](#command-line)
- [Taking a screenshot](#taking-a-screenshot)

## Getting started { #getting-started }

### Map a Windows joystick or HOTAS to a virtual joystick { #map-a-joystick-or-hotas-axis }

Use GremlinEx to map a physical stick’s X axis to the X axis of a GEX Maestro virtual joystick. The same setup works for HOTAS button mapping. Test the virtual output before binding it in the game. To map a joystick button to a keyboard shortcut, use [Map to Keyboard/Mouse Ex](actions/keyboard_ex_user_guide.md#create-your-first-mapping).

![Map an input axis to a new virtual axis](assets/simple_axis_mapping_sequence.png)

1. Select the input device from the device bar
2. Select the axis input on the device (in this case, Axis (1) X L1)
3. Select the **Map to Virtual** action from the actions drop down, click **Add**.  This adds a virtual joystick output and places it in a basic (simple) container.
4. Select the **Axis** mode from the mapper.
5. Select the **target virtual device** from the device list in the mapper (in this case, gex-1)
6. Select the **target axis** on the **target virtual device** (in this case, Axis (1) X L1).


### Map a button to a virtual button { #map-a-joystick-or-hotas-button }

Use GremlinEx to map a physical stick’s X axis to the X axis of a GEX Maestro virtual joystick. The same setup works for HOTAS button mapping. Test the virtual output before binding it in the game. To map a joystick button to a keyboard shortcut, use [Map to Keyboard/Mouse Ex](actions/keyboard_ex_user_guide.md#create-your-first-mapping).

![Map an input axis to a new virtual axis](assets/simple_button_mapping_sequence.png)

1. Select the input device from the device bar
2. Select the axis input on the device (in this case, Button 3)
3. Select the **Map to Virtual** action from the actions drop down, click **Add**.  This adds a virtual joystick output and places it in a basic (simple) container.
4. Select the **Button (Hold)** mode from the mapper.
5. Select the **target virtual device** from the device list in the mapper (in this case, gex-1)
6. Select the **target button** on the **target virtual device** (in this case, Button 10).

The mapping mode determines how the virtual button responds. [Choose a mapping mode](actions/map_to_virtual_user_guide.md#choose-a-mapping-mode)

#### Make the virtual joystick available { #make-the-virtual-joystick-available }

1. Start the **GEX Maestro Bridge** service on the computer where the game runs. In GEX, enable **Maestro** under **Options → Modules**.
2. Open **Tools → Maestro Devices…** and use **Refresh Devices** to connect to the configured bridge. Select a virtual joystick such as **gex-1**. If the list is empty, check the service host and port or create a joystick with **New Device** or **Presets…**.
3. Confirm the joystick is **Active on host**, check **Include in Gremlin**, and click **Apply to Gremlin**. For the first test, use a joystick with an X axis. [Maestro connection and device setup](actions/map_to_virtual_user_guide.md#choose-a-virtual-output-device)

#### Map and test one axis { #map-and-test-one-axis }

1. Open a profile and keep it stopped while you edit. Select the tab for the **physical** joystick, move its X axis to identify the input, and select that input.
2. Add a **Basic** container and a **Virtual Remap** action. Set **Mode** to **Axis**, choose **Absolute**, select **gex-1** under **Device**, and choose **X** under **Output**.
3. Save and activate the profile. Move the stick and watch the virtual joystick in **Input Viewer**. Test center and both ends of travel. If the virtual axis moves in the opposite direction, return to the action and check **Reverse Axis**.
4. In the game’s controls, bind the virtual joystick’s X axis. If the game also binds the physical axis, remove the duplicate binding or use HidHide to control which device the game sees. [Virtual controller troubleshooting](usage.md#troubleshooting)

![Virtual Remap’s Axis mode with an Absolute mapping to the X axis of gex-1](assets/virtual-remap-absolute.png)

The same workflow works for a trigger button. Select the physical trigger, add **Virtual Remap**, choose **Button (Hold)**, and pick a virtual button. [Map buttons and shape axes](actions/map_to_virtual_user_guide.md#map-buttons) · [Apply an output curve](actions/map_to_virtual_user_guide.md#apply-an-output-curve)

### Migrate a vJoy profile to a Maestro virtual joystick { #migrate-vjoy-to-maestro }

GEX Maestro Bridge is a vJoy alternative for virtual joysticks based on **HID Maestro**.  The bridge creates both virtual joysticks **gex-NNN** and gamepads **gex-gp-NNN** devices.  The bridge software runs as a Windows service and implements virtual joysticks and gamepads, and it must be running for these devices to be available.   Once you install the bridge service via the GEX installer (or the standalone Bridge installer), and it's running, you configure the bridge service and what virtual devices exist within GEX via the **Tools  → Maestro Devices...** menu.  When these devices are created, you may have older profiles using vJoy that need to transition to the new bridge devices.

Use **Remap Profile Device…** to migrate a saved vJoy profile to a Maestro virtual joystick. The mapper preserves control numbers and migrates saved virtual output startup values.

#### Change an input or output device { #prepare-a-matching-output }

Profiles in GEX track devices by their unique hardwre IDs.  These IDs are determined by the device, the operating system, how they are connected, and drivers.  The ID is external to GEX, and it can change over time.  For example, changing computers, upgrading the operating system, updating firmware or drivers can all change device IDs.  To this end, GEX provides a mapping tool to convert an old ID to a new ID, and this is done via the **Tools  → Remap Profile Device..."** menu.

1. Stop the profile. Copy its XML and any same-named companion JSON before beginning. Work from a copy if you want to keep the original profile ready to use.
2. In **Tools → Maestro Devices…**, make a virtual joystick available in GEX. Use a Maestro joystick with axes, buttons, and hats arranged like the vJoy output. For **vJoy 1**, a compatible **gex-1** joystick is the usual starting point. Match the axes, buttons, and hats used by the profile. For example, a profile that sends **Button 40** needs a target with at least 40 buttons. Prepare a separate target for each vJoy output you want to migrate. [Set up a GEX virtual joystick](#make-the-virtual-joystick-available)

#### Apply the conversion { #apply-the-conversion }

1. Open the profile you want to convert. Choose **Tools → Remap Profile Device…**.
2. In **Output devices**, find **vJoy 1** under **Output device / saved identity**. Choose **gex-1** under **Target output device**, then check **Apply** on that row. Repeat for any other vJoy outputs.
3. Review **Input devices** before applying. Clear the selection on any input row you intend to keep. Use the input rows only if you also need to replace a controller that appears as a profile input.
4. Read the preview at the bottom. Confirm the target has all the controls used by the profile. If you selected the same target for multiple outputs, give each output its own device.
5. For an output-only conversion, use the output preview and the enabled **Apply and Reload** button to verify the selection. Click **Apply and Reload**, then confirm. GEX saves the current edits, backs up the profile, and reloads the replacement mappings.

![Remap Profile Devices with the vJoy 1 output selected for replacement by gex-1 and the change shown in the preview](assets/quick-start-remap-profile-devices.png)

1. Input devices (physical devices connected to your computer) show on the top **input devices** section.  You can change a disconnected or changed device (such as due to a firmware update or a new computer) to the new detected device.
2. Output devices (virtual joysticks and gamepads defined on your computer) show on the bottom **output devices** section.  This section is used to re-target an output device that no longer exists (example, a Vjoy device) to a new device.

The changes apply to the current profile only because each profile tracks its inputs and outputs, so updating the mappings in one profile does not update the mappings in other profiles as they are unrelated entities.

#### Verify in GEX and in the game { #verify-in-gex-and-in-the-game }

Open a converted **Virtual Remap** action and verify the **Device** and **Output**. Activate the profile and test at least one mapped control per converted device. Check any startup values, modes, or conditions that matter to your setup.

Games can store bindings against the old vJoy device identity. Reassign those controls in the game to the new virtual joystick if necessary. If a profile mapping still points to vJoy, check the mapper’s preview and inspect the remaining action or binding. [Virtual controllers and troubleshooting](usage.md#virtual-controllers)

### Capture and map a keyboard input { #capture-and-map-a-keyboard-input }

GEX lets you capture keyboard and mouse clicks/wheel inputs and trigger mappings based on what is detected.  GEX has the concept of latching, meaning that some input sequences may require a combination of keys being pressed at the same time, for example **A** and **K**, or **B** and **Mouse button 2 (middle mouse)**.  These entries are setup in the **Keyboard/Mouse** device in GEX.  Each input must be unique

Capture **F9** as a profile input and make it type a single test character. Test in a blank text editor before changing the output to a game shortcut.

1. Stop the profile and select its edit mode. Open the **Keyboard/Mouse** input tab and click **Add**.
2. Click **Listen (multi)**, then press and release **F9**. Finish the capture with **OK** and confirm the selected key in the keyboard dialog. The new **F9** row is the trigger for this mapping.

    ![Keyboard input dialog with F9 selected and the Listen (multi) control available](assets/quick-start-capture-keyboard.png)

3. Select the **F9** row, add a **Basic** container, and add **Map to Keyboard/Mouse Ex**. In the action’s own key picker, choose **A**. The key in the action is what GEX sends when the input fires.
4. Choose **Pulse Single**. Enable **Execute on press** and clear **Execute on release**. Leave the process target blank for the text-editor test.
5. Save and activate the profile, focus a blank text editor, and tap **F9** once. Check that a single **a** appears. If it fires twice, check both the action’s execution settings and other mappings on the same input.

![Map to Keyboard/Mouse Ex showing the Pulse Single mode and press and release settings](assets/keyboard_ex_pulse_single.png)

For the game setup, select the actual shortcut in the output action and use a different trigger key or chord. Use **Listen (multi)** to capture chords. A physical trigger may also reach an application that already uses that key, so choose a trigger that is unused there. [Record an output chord](actions/keyboard_ex_user_guide.md#record-a-shortcut) · [Target a process](actions/keyboard_ex_user_guide.md#target-a-process)

### Record and edit a macro { #record-and-edit-a-macro }

A **Macro** action records or replays individual events such as key presses, mouse clicks, pauses, and controller output. Start with a macro that types **ab** in a blank text editor.

#### Build a macro by hand { #build-a-macro-by-hand }

1. Stop the profile and choose an unused trigger on a joystick, keyboard, or Loopback device. Add a **Basic** container and a **Macro** action.
2. Leave **Execute macro on → Press** enabled, clear **Release**, and set **Repeat Mode** to **None**. Leave **Stop on release** off so a quick tap gives the macro time to finish.
3. Click **Add a new action** on the macro toolbar. GEX inserts a Pause you can change with the selected entry’s action type. Choose **Keyboard** under **Step Action**, click the key field, and select **A**. Set the entry to **Press**, then use **Add Release** to insert the matching release.
4. Add a **Pause** of **0.25 seconds**, then add separate **B** press and release entries. Select any entry to edit it, or drag entries into order.
5. Save and activate the profile, focus a blank text editor, and press the trigger once. It should type **ab**. Keep a release entry for each key you press, including modifiers.

![Dark-mode Macro editor showing A press and release, a 0.25-second pause, and B press and release](assets/macro-keyboard-steps-dark.png)

![Dark-mode Macro editor with the pause selected and the timing fields visible](assets/macro-pause-dark.png)

#### Record instead of entering each event { #record-instead-of-entering-each-event }

1. In the macro toolbar, enable **Record keyboard events** and turn off the device types you don’t need. Enable **Record pauses between actions** only if the time between your inputs matters.
2. Click **Start/Stop recording**, press and release the keys, then click the same control again. Review the entries and remove incidental inputs or long pauses before saving.
3. Use **Count** under **Repeat Mode** for a set number of repetitions, **Hold** with **Stop on release** to repeat while the trigger is held, or **Toggle** to start and stop repeating with successive presses. Test with **None** first.

Hover over a recording control for its tooltip. **Auto-restart** starts the macro again from its first event on a new trigger while it is running. **Stop on release** interrupts playback when the trigger is released in a press-triggered macro.

#### Schedule macros { #schedule-macros }

Select **Execution mode** in the Macro settings. This setting controls how a macro runs alongside other macros. **Repeat Mode** controls how often its own event list plays.

| Execution mode | What happens | Example |
| --- | --- | --- |
| **Concurrent** (default) | Runs alongside other Concurrent macros. | A status-light macro can play while a separate macro types a command. |
| **Sequential** | Waits for active macros to finish, then runs alone. | A second macro waits until the first has finished typing into the same application. |
| **Preemptive** | Interrupts active macros and starts after they stop. Preemptive requests are handled in submission order, so a later one can interrupt an earlier Preemptive run. | A reset macro interrupts a repeating keyboard routine. A second reset macro can then interrupt the first reset. |

Stopping the profile or shutting down GEX aborts active macros and clears queued work. Macro actions and Sequence containers use separate schedulers. [Sequence execution modes](containers/sequence_user_guide.md#choose-an-execution-mode)

#### Convert a Macro to a Sequence { #convert-a-macro-to-a-sequence }

When the Macro is the only action in a **Basic** container, click **Convert to Sequence…** and review the confirmation. GEX replaces the mapping in place with editable Sequence actions. Trigger settings, conditions, the selected execution mode, and supported repeat behavior carry over. Mouse movement becomes a **Map to Mouse Ex** step with the original X and Y offsets.

**Auto-restart** carries over where the Sequence run pattern supports it. Toggle uses the next trigger to stop. If a step or repeat setting cannot be converted, the dialog explains what to check and keeps the Macro in place. [Sequence run patterns](containers/sequence_user_guide.md#choose-a-run-pattern)

#### Choose between Macro and Sequence { #choose-between-macro-and-sequence }

| Use | Macro action | Sequence container |
| --- | --- | --- |
| A recorded keyboard or mouse routine | Records and edits the individual events and their pauses. | Can run a recorded Macro inside a step. |
| A shortcut, spoken message, and state update in order | Uses the event types built into the Macro editor. | Each step can run regular GEX actions, including **Map to Keyboard/Mouse Ex**, **Play Sound/TTS**, and **Map to State**. |
| Repeat or advance a command routine | Repeats the event list with Count, Toggle, or Hold. | Adds per-step timing, Step mode for one step per trigger, loops, and randomized Wiggle behavior. |
| Timing and conditions on individual parts | Edit the raw press, release, and pause entries. | Configure a step’s timing and apply ordinary GEX conditions to the actions inside it. |

Sequence is usually easier to maintain when you can describe the workflow as named steps. For example, send a simulator shortcut, wait for a delay, speak a confirmation, then set a state. Use **Map to Keyboard/Mouse Ex** for a single shortcut and reserve **Macro** for parts that benefit from recording or precise event-level editing. [Sequence User Guide](containers/sequence_user_guide.md#create-your-first-sequence) · [Send one shortcut](#send-one-shortcut)

![Sequence editor with a list of steps and editable actions in the selected step](assets/sequence-editor-setup.png)

### General approach to mapping


![Annotated GEX editor showing the input list on the left and the action and container controls on the right.](assets/ui_overview_2.png)

| Scenario | Description |
| --- | --- |
| Keep it simple! | Whether trying out GremlinEx for the first time, or later when you are a veteran, use the simplest mapping scenario even if more complex options exist. GEX can do extremely complicated mappings, however most scenarios usually require a simple setup to accomplish what you want. The more complex, the harder it is to maintain. |
| Avoid constantly connecting/disconnecting USB controllers | When you connect a device in Windows, it usually gets added as the last device, and the order will change next time you reboot which can be a problem.  The other issue is the ID of the device may change depending how it's connected to the machine, which can cause devices to no longer be found, and new devices to appear. |
| Applying new hardware firmware usually changes IDs | Device IDs can change when you apply a new firmware update or change device capabilities.  Be mindful of this as the ID of the device may need to be changed in the profile. |
| Choose a virtual controller if your game needs one | Use Maestro or an existing vJoy setup for virtual joystick output. Keyboard, mouse, and Loopback mappings can run without vJoy. [Virtual controller setup](usage.md#virtual-controllers) · [Loopback device](usage.md#loopback-device) |
| Each VJOY device must be different! | Each VJOY device must be different from the other either in axis, button or hat count. |
| Use sequential axes in VJOY! | Each VJOY device should be configured using the following order:  X, Y, Z, RX, RY, RZ, S1 an S2 for axes. Axes should not be skipped, so avoid going from X to RX without Y and Z defined. |
| There are usually multiple answers | Many containers and actions in GremlinEx can be used to produce the same output from a given input.  There is no right or wrong way, the approach should be the simplest possible because simple usually means less processing and easier profile maintenance / readability. |
| For mouse button and wheel output mapping | Use the map to keyboard/mouse EX action. This action lets you visually map not only all keyboard and media keys, but also lets you send all mouse buttons and mouse wheel actions. [Keyboard and mouse output](actions/keyboard_ex_user_guide.md#use-mouse-buttons-and-the-wheel) |
| For mouse axis output | Use the map to mouse/Ex action. [Map to Mouse Ex](actions.md#map-to-mouse-ex) |
| For mouse wheel output | Use the map to keyboard/mouse EX action. [Mouse wheel settings](actions/keyboard_ex_user_guide.md#mouse-wheel) |
| Using a thumbstick as a four-way or eight-way hat | Add [Axis to Hat](actions/map_to_virtual_user_guide.md#axis-to-hat) to X, select Y, and set the active radius. Optionally hold a pinky button to enable the hat. |
| Mapping a thumbstick on a joystick | Use **Virtual Remap** in Absolute mode. Apply an output curve if the thumbstick feels too sensitive. [Axis mapping](actions/map_to_virtual_user_guide.md#absolute-axis-mapping) · [Output curves](actions/map_to_virtual_user_guide.md#apply-an-output-curve) |
| For axis splitting or setting up trigger points on an axis | Use **Gated Axis** to trigger commands at gate crossings, run actions when entering or leaving a range, or rescale an axis while it stays in a range. [Gated Axis User Guide](actions/gated_axis_user_guide.md) · [Create your first mapping](actions/gated_axis_user_guide.md#create-your-first-mapping)  |
| For mapping a gated input throttle | Use **Gated Axis** to match the lever’s physical detents and assign an action to each gate or range. [Hold a virtual button above a throttle detent](#hold-a-virtual-button-above-a-throttle-detent) |
| Merging multiple input axes, such as rudder toe brakes | Use **Virtual Remap** in Merge Axis mode to combine the inputs and choose how each merge step is calculated. [Merge axes](actions/map_to_virtual_user_guide.md#merge-axes) |
| For older potentiometer based inputs that are noisy or fluctuating limits | Setup a calibration on that input to stabilize the input for all profiles.  This is much easier than dealing with the noise/calibration limit issues in the output of a profile. [Axis calibration](usage.md#axis-calibration) · [Curve Editor filtering](curve_editor_user_guide.md#adjust-deadzones-and-noise-filtering) |
| To map physical switches | See [two-way switches](#two-way-hardware-switch) and [three-way switches](#three-way-hardware-switch-that-maps-to-three-vjoy-buttons). |
| Mapping rotary encoders | Map encoder pulses as button inputs. To use the pulses to adjust a virtual axis, use **Virtual Remap** in Encoder mode. [Encoder mode](actions/map_to_virtual_user_guide.md#encoder-adjust-with-pulses) |
| To output random actions | Look at the sequence container and its wiggle feature.  You can randomize the number of steps, their duration, the timing between each step, and also randomize which step is executed.  This works either one time or can auto-repeat randomly as well. [Sequence Wiggle mode](containers/sequence_user_guide.md#wiggle-vary-the-steps-and-timing) |
| To map turboprop beta range and various turboprop throttles / levers in a flight sim | Use **Gated Axis** on the input axis to mark the simulator’s beta or reverse boundaries, then assign the commands for each direction or range. [Configure gate-crossing actions](actions/gated_axis_user_guide.md#configure-gate-crossing-actions) · [Configure range actions](actions/gated_axis_user_guide.md#configure-range-actions) |
| To map Airbus style airliner throttles with gates | Use **Gated Axis** to map detents to commands and scale the continuous travel between them. You can also define software deadzones around detents. [Convert a gate to a deadzone](actions/gated_axis_user_guide.md#convert-a-gate-to-a-deadzone) · [Ranged scaling](actions/gated_axis_user_guide.md#ranged-scaling) |
| To accept inputs from an Elgato Streamdeck | Prefer the built-in [Stream Deck plugin bridge](streamdeck.md) (JG Ex Button in Stream Deck software → GEX). Alternatively use Bitfocus Companion + OSC for the same hardware. |
| To accept inputs from general AV hardware such as LoupeDeck or StreamDeck | Use Bitfocus Companion to enable OSC messages on the audio-visual hardware, or the [Stream Deck plugin bridge](streamdeck.md) for Elgato decks. [Bitfocus Companion setup](devices/bitfocus_companion_setup_guide.md#connect-companion-to-the-gex-osc-listener) |
| Using a touchscreen or glass surface | Build an **Interactive** page in the Overlay Designer and open it in a phone or tablet browser. Bind touch controls to Loopback inputs to run profile actions. For an external surface such as Open Stage Control, use OSC for two-way communication. [Create a Web page](web_overlay_user_guide.md#create-and-open-a-web-page) · [Add a touch control](web_overlay_user_guide.md#add-and-test-a-touch-control) · [OSC setup](usage.md#osc-device-open-sound-control) |
| To remote control a game or application on another network machine | Run the GremlinEx client on the target machine and allow it to be remote controlled by another GremlinEx instance (the master) on the network.  This allows you to send keystrokes, mouse and joystick data to one or more clients on the local network.  GEX also has control functions to enable/disable the feature on the fly. [Remote control setup](remote_control.md) |
| To map to Microsoft Flight Simulator | Use the map to simconnect action and the simconnect configurations.  This provides full access to not only the MSFS SDK but also access to internal variables defined by add-ons using calculator expressions using the GEX WASM module for MSFS.  This lets you bypass all mappings from the MSFS mapper and you control the entire simulation on an aicraft by aircraft basis completely via the SDK and internal variables.  This does require knowlege of these programming points in the simulator, usually described either in the MSFS SDK or in the add-on documentation, or add-on forums.  This provides the same functionality as Spad.Next or Axis-and-Ohs or similar. [SimConnect User Guide](actions/map_to_simconnect_user_guide.md) · [SimConnect Configuration Guide](actions/simconnect_configuration_user_guide.md) |
| Annotations | All actions and containers and custom inputs in GEX have comment fields.  Use them to describe what the mapping does as a helpful reference point.  These comments also show up in the debug data and the XML profiles. |

### Common GremlinEx use cases { #common-use-cases }

For your first mapping, pick one input and one result. For example, assign a joystick button to the key your game uses for push-to-talk. Start the profile and test that the key presses and releases with the button. A **Basic** container holds the action that sends the key. Follow the [first-profile walkthrough](usage.md#set-up-an-m77-profile).

1. **Combine multiple devices into consolidated virtual device output.** Map the new stick's pitch axis and trigger to the same virtual axis and button your game already uses. The game can keep its existing virtual controller bindings. If it was bound directly to the old hardware, bind it to the virtual joystick once. [Create a virtual mapping](actions/map_to_virtual_user_guide.md#create-your-first-mapping)
2. **Keep a game from seeing real hardware and only see virtual devices.** If the game detects your physical stick as well as its virtual output, use HidHide to hide the physical stick from the game while still allowing GremlinEx to read it. Then bind the game to the virtual joystick. [Virtual controller troubleshooting](usage.md#troubleshooting)
3. **Use a gamepad in a game that expects a joystick** Map the gamepad's left stick to pitch and roll on a virtual joystick, and map a face button to a joystick button.  GEX can take XINPUT devices and convert it to DINPUT.
4. **Use a joystick in a game that expects a gamepad.** Map the joystick's X and Y axes to the left stick of a Maestro XInput gamepad and its trigger to a gamepad button. [Choose a virtual controller](usage.md#virtual-controllers).  GEX can take DINPUT devices and map it to XINPUT.
5. **Control a game from a glass surface, like a touch screen, a phone or tablet, and have the panel update in real-time.** Put a landing gear button and a three-light indicator on a Web page. The button sends the game's gear command through a GremlinEx mapping. The lights use Star Citizen telemetry to show gear up, in transit, or down, including when you operate the gear from another control. [Web Overlay User Guide](web_overlay_user_guide.md)
6. **Send axis, button, hat, keyboard and mouse ouput to other GEX clients on the network.** Run GremlinEx on several computers on the same local network. Start by routing a single button from the PC with your controls to the PC running the game. Add axes or keyboard and mouse routing as needed. [Remote Control Guide](remote_control.md)
7. **Connect to an OSC control surface.** Use a button on an OSC control surface to trigger a GremlinEx mapping, or send a physical throttle's position to an OSC dashboard. Test one message address in either direction before adding more controls or feedback. [OSC Device User Guide](devices/osc_device_user_guide.md)
8. **Perform sophisticated filtering on axis data**.  GEX will curve, handle deadzones and run computations on axis data including stepped merging.  Handle noisy or chatty devices with ease, and merge, for example, toe-brakes on a rudder into a single axis.
9. **Change mappings at runtime**.  Invert or re-curve axis data via a button.
10. **Control games using your voice**.  Run an AI model locally to recognize your voice and use these commmands as triggers.
11. **Augment the gaming experience with audio cues using AI generated voice**. Trigger concurrent sounds, generate high quality speech from text.
12. **Display a graphical overlay on top of your game**.  Display and select from multiple graphic overlays to display additional information on top of the game screen in real time.

## Virtual controls and axes { #virtual-controls-and-axes }

### Virtual Remap examples { #virtual-remap-examples }

- [A throttle with a high-end detent button](#a-throttle-with-a-high-end-detent-button)
- [Five discrete flap positions](#five-discrete-flap-positions)
- [Smooth flap transitions](#smooth-flap-transitions)
- [Smooth trim adjustment](#smooth-trim-adjustment)
- [One hat, separate command buttons](#one-hat-separate-command-buttons)

#### A throttle with a high-end detent button { #a-throttle-with-a-high-end-detent-button }

Create two actions on the throttle input:

1. A direct Absolute mapping to the virtual throttle axis.
2. An axis-to-button mapping to a separate virtual button, using a range of `0.90` to `1.00` and Hold behavior.

The virtual axis follows the throttle. The virtual button turns on near the high end and off when the throttle leaves the zone. Adjust the boundary using the live value on your hardware.

#### Five discrete flap positions { #five-discrete-flap-positions }

1. Add the stepped-axis action to the increase control.
2. Select **Stepped** and the virtual flap axis.
3. Choose **Presets... → 5 steps**, giving `-1.0`, `-0.5`, `0.0`, `0.5`, and `1.0`.
4. Set **Use step preset: Start Index** to **1** and verify that **Initial axis value** is `-1.0`.
5. Configure a secondary reverse control.
6. Start the profile and verify that each trigger moves to the adjacent preset and stops at the ends.

#### Smooth flap transitions { #smooth-flap-transitions }

1. Configure the five flap presets from the previous example.
2. Change the mode from **Stepped** to **Stepped+PID**.
3. Verify **Initial axis value** and the secondary reverse control.
4. Start the profile and press the increase control once. The output should travel smoothly toward `-0.5`.
5. Press again during that movement to request `0.0`, then test the reverse control while the axis is moving.

The target positions remain the configured detents, while the virtual axis travels through intermediate values. Bind this output to a game control that accepts an axis. Use **PID response time (s)** and the **Smooth** preset to tune the movement between detents.

#### Smooth trim adjustment { #smooth-trim-adjustment }

1. Add the stepped-axis action to the trim-increase control.
2. Select **PID** and the virtual trim axis.
3. Set **Initial axis value** to `0.0`, **Setpoint change per press** to `0.02`, and **PID response time (s)** to `0.5`.
4. Select **Primary increases** and assign trim-decrease as the secondary input.
5. Leave acceleration off for the initial test.

Each press moves the target by `0.02`; the virtual axis follows smoothly. These are example settings, not the supplied defaults.

#### One hat, separate command buttons { #one-hat-separate-command-buttons }

1. Select the physical hat and choose hat-to-button mapping.
2. Assign a different virtual button to each direction you need.
3. Use Hold for commands that should remain active while held, or Pulse for brief commands.
4. Leave unused directions unassigned and configure center deliberately.
5. Test transitions through diagonals before binding the buttons in the target application.

### Gated Axis examples { #gated-axis-examples }

- [Hold a virtual button above a throttle detent](#hold-a-virtual-button-above-a-throttle-detent)
- [Send different shortcuts across a detent](#send-different-shortcuts-across-a-detent)
- [Use the upper half of an axis for a full virtual-axis span](#use-the-upper-half-of-an-axis-for-a-full-virtual-axis-span)
- [Select discrete axis presets with lever zones](#select-discrete-axis-presets-with-lever-zones)

#### Hold a virtual button above a throttle detent { #hold-a-virtual-button-above-a-throttle-detent }

1. Add an interior gate at `0.80`.
2. Open the upper range, `0.80` to `1.00`.
3. Select **Condition: Range Hold**.
4. Add **Virtual Remap** with a normal button-hold mapping to the required destination button.
5. Save, start the profile, and move across the detent in both directions.

Expected result: the virtual button is on while the throttle is in the upper zone and off after it leaves. Verify the exact boundary and startup position on your device.

#### Send different shortcuts across a detent { #send-different-shortcuts-across-a-detent }

1. Add a gate at the desired threshold, such as `0.50`.
2. Open **Condition: Cross (inc)** and add Keyboard Ex Pulse with the command for increasing travel.
3. Open **Condition: Cross (dec)** and add a second Pulse action with the command for decreasing travel.
4. Leave Crossed empty unless a separate both-directions command is also required.
5. Test the actual command sent in each direction.

Use the condition-tab names and the direction of the live axis value when testing. The event history has a direction-label issue in the reviewed handler; see the version notes below.

#### Use the upper half of an axis for a full virtual-axis span { #use-the-upper-half-of-an-axis-for-a-full-virtual-axis-span }

1. Create gates at `-1.0`, `0.0`, and `1.0`.
2. Open the upper range's **In Range** tab.
3. Select **Rebased to [-1,1]**.
4. Add **Virtual Remap** in Absolute axis mode and choose the destination axis.
5. Move from just above `0.0` to `1.0` and verify full virtual travel.

Normal output on that interval would use only `0.0` to `1.0`; rebasing expands the interval to the full normalized span. Configure the lower range separately. If it is filtered, the destination may retain its last value while the source is there.

#### Select discrete axis presets with lever zones { #select-discrete-axis-presets-with-lever-zones }

1. Add gates to divide the travel into the desired zones.
2. On each range's **In Range** tab, select **Output Fixed Value**.
3. Enter a different output value for each zone, such as `-1.0`, `0.0`, and `+1.0` for three zones.
4. Add a **Virtual Remap** axis action in each zone, all targeting the intended axis.
5. Check each zone and start the profile with the lever in different positions.

Expected result: the virtual axis receives the configured preset for the occupied zone. Use descriptions to keep the zones recognizable after editing.

### Choose a Gated Axis mapping { #choose-a-gated-axis-mapping }

The gated axis plugin can be useful for a number of scenarios where more sophistication is needed on input axis data.

The plugin can be used for complex axis to button mapping, for establishing complex setups for latched output, for scaling purposes, to suppress output for some input values, allows for stepped throttle settings, and allow for different scale and sensitivity (curves) based on input positions.

Examples for ranges include mapping beta-range for turbo props simulations, trigger fuel cutoff at the bottom of a range, thrust reverser toggle, introduce dead zones along the axis, or split a single axis into multiple axes.

Examples for gates include triggering a mode or setting up a state based on how a gate is crossed (directional) as well as bi-directional.

### Two-Way hardware switch

2-way switches have an on position, and an off position.  Typically, only the on position fires an input button.  That input will be on/triggered when the switch is in the on position, and will be off/untriggered when in the off position.

GremlinEx offers several options for this scenario.

| Scenario | Description |
| --- | --- |
| vjoy button on/off | For simple joystick button output, use a single **Virtual Remap** on the input that triggers (on position), and set the button mode to HOLD.  When the switch is on, the vjoy button will be on, when the switch is off, the vjoy button will be off. [Virtual Remap button modes](actions/map_to_virtual_user_guide.md#map-buttons) |
| state on/off | To toggle a state on when the switch is in the on position, use a **map to state action** in HOLD mode. [Follow a switch with Map to State](actions/map_to_state_user_guide.md#follow-a-switch-or-held-button) |
| hold a key while the switch is on | Use a **map to keyboard/mouse ex action** in HOLD mode. [Keyboard Hold mode](actions/keyboard_ex_user_guide.md#hold) |
| single or multiple actions to execute when the switch is on, or off, or both | Use a **press/release container**.  This container contains two sets of actions, one for when the switch is in the ON state, the other for when it's released.  If you only need mappings when the switch is ON, leave the release actions blank. This container lets you map several actions. |

### Three-Way hardware switch that maps to three vjoy buttons

Three way switches have three positions.  A position 1, a middle position (usually off), and a position 2.  The switch triggers two inputs, when in position 1 and 2.
Let's call the vjoy buttons A, B and C.

The best way to handle this is to use a  **switch container** to the inputs for position 1.  Add two positions to the container (it defaults with two).

Steps:

- Map the first position (input press) to **Virtual Remap** in button HOLD mode. The output should be button A.
- Map the second position (input release) to **Virtual Remap** in button HOLD mode. The output should be button B.  Ensure the container mode is set to release, and auto-release off.
- Map the third position (input 2 press) to **Virtual Remap** in button HOLD mode. The output should be button C.  Select the button input via the drop downs, or use the listen button and throw the switch in that position.
- Map the fourth position (input 2 release) to **Virtual Remap** in button HOLD mode. The output should be button B.  Ensure the container mode is set to release, and auto-release off.  Select the button input via the drop downs, or use the listen button and throw the switch in that position.  The input button should match the input specified in the previous step.

This leverages a behavior of the **switch container** that only one output can be on at a time.  This will map vjoy buttons A, B and C to each of the three switch positions, with B being the middle.

## Keyboard, macros, and sequences { #keyboard-and-sequences }

### Keyboard and mouse output examples { #keyboard-and-mouse-output-examples }

- [Hold a push-to-talk key](#hold-a-push-to-talk-key)
- [Send one shortcut](#send-one-shortcut)
- [Repeat an adjustment while held](#repeat-an-adjustment-while-held)
- [Separate “on” and “off” controls](#separate-on-and-off-controls)
- [Send a command when a button is released](#send-a-command-when-a-button-is-released)

#### Hold a push-to-talk key { #hold-a-push-to-talk-key }

1. Add Keyboard Ex to the desired joystick button.
2. Select the target application's push-to-talk key, such as `F10`.
3. Choose **Hold**.
4. Leave startup state at Ignore for the first test.
5. Start the profile and test the source press and release.

Expected result: F10 is held while the source is held and released when the source is released.

#### Send one shortcut { #send-one-shortcut }

1. Select `Ctrl + Shift + A` using **Select...** or **Listen (multi)**.
2. Choose **Pulse Single**.
3. Set Duration to `120 ms`.
4. Enable execute on press only.
5. Test in an application where that shortcut has the intended effect.

Expected result: one activation presses the combination, waits for the duration, and releases it in reverse order.

#### Repeat an adjustment while held { #repeat-an-adjustment-while-held }

1. Select the adjustment key expected by the target application, such as **Up**.
2. Choose **Pulse Repeat**.
3. Begin with Duration `80 ms` and Interval `250 ms`.
4. Use execute on press, then verify that releasing the source stops the output.
5. Adjust the timings to suit the receiving application.

These timings are example starting values, not product defaults.

#### Separate “on” and “off” controls { #separate-on-and-off-controls }

1. On the first source, select the required output and choose **Press**.
2. On the second source, select the same output and choose **Release**.
3. Match their routing and process settings.
4. Activate the first source, then the second.

Expected result: the first source holds the output on; the second explicitly releases it.

#### Send a command when a button is released { #send-a-command-when-a-button-is-released }

1. Select the desired shortcut.
2. Choose **Pulse Single**.
3. Disable execute on press and enable execute on release.
4. Set the duration and test a full source press/release cycle.

Expected result: the shortcut is sent once when the source is released.

### Sequence examples { #sequence-examples }

- [Send two virtual button commands in order](#send-two-virtual-button-commands-in-order)
- [Toggle a repeating sequence](#toggle-a-repeating-sequence)
- [Choose one random command](#choose-one-random-command)
- [Cycle commands one press at a time](#cycle-commands-one-press-at-a-time)

#### Send two virtual button commands in order { #send-two-virtual-button-commands-in-order }

1. Add Sequence to a joystick button and select Normal.
2. Add a **Virtual Remap** action in Step 1, targeting virtual button 1 with normal Hold behavior.
3. Add another in Step 2, targeting virtual button 2 with Hold behavior.
4. Leave both steps on No Repeat. Set autorelease to `125 ms` and interval to `300 ms`.
5. Use press-only execution with Continue on trigger reset enabled.
6. Start the profile and tap the source once.

Button 1 turns on, releases, and then button 2 turns on and releases. Bind the two virtual buttons in the target application after verifying the order in a monitor.

#### Toggle a repeating sequence { #toggle-a-repeating-sequence }

1. Configure the two steps above.
2. In Normal mode, set autorelease to `125 ms` and interval to `500 ms`.
3. Switch to Toggle, use press-only execution, and leave Resume at last step off.
4. Start the profile. Press once to repeat the two commands and press again to stop.

The next activation starts at Step 1. Enable Resume at last step if continuing from the stored step position is preferable.

#### Choose one random command { #choose-one-random-command }

1. Create one step per possible command and leave each on No Repeat.
2. Select Wiggle and enable Randomize Steps.
3. Enable Random Step Count and set both Min and Max to `1`.
4. Disable Random Delay and set Step Interval Delay to `0 ms`.
5. Set Step Autorelease Delay to `125 ms`.
6. Use press-only execution and enable Continue on trigger reset so a quick tap can finish the selected command.

Each trigger runs one randomly chosen step and stops. Consecutive triggers may choose the same step.

#### Cycle commands one press at a time { #cycle-commands-one-press-at-a-time }

1. Add three steps with different outputs and leave each on No Repeat.
2. In Normal mode, set the desired autorelease duration, such as `125 ms`.
3. Select Step and enable Reset step execution on profile start.
4. Use press-only execution, start the profile, and test three presses followed by a fourth.

The first three triggers run Steps 1, 2, and 3. The fourth wraps to Step 1. Test the source's release timing as well, since releasing can shorten the active pulse.

## States and Loopback { #states-and-loopback }

### Known state on start

When a profile starts, the output should be a known quantity to ensure a consistent experience.

There are three features in GremlinEx to make this happen:

- you can trigger actions when a profile starts, stops, or when a mode is entered via the profile/mode special device.  This has two mappings, one for enter/start, the other for stop/exit.
- You can trigger actions when a state changes.  You can keep track of various modes and start/stop using states, and then use these states either as expressions to change the output behavior of the profile.
- Many actions have a synchronize option on profile start, where GEX will read the axis or button state of each input and trigger, on profile start, the action.  This lets your output profile match the state of the input hardware on profile start.   Note that this can be dangerous, for example, if you sync your throttle to a physical lever and that lever is not in the idle position on profile start.

The above features can be used to setup the output on profile start to a known, repeatable output state.

### Map to State examples { #map-to-state-examples }

- [Track a panel switch](#track-a-panel-switch)
- [Trigger one state from another](#trigger-one-state-from-another)
- [Use a state as a condition](#use-a-state-as-a-condition)
- [Toggle an alternate command layer](#toggle-an-alternate-command-layer)
- [Clear a group of flags](#clear-a-group-of-flags)
- [Select one state in a category](#select-one-state-in-a-category)

#### Track a panel switch { #track-a-panel-switch }

1. Create `panel_power` with Default State Off.
2. Add Map to State to the switch input.
3. Select panel_power, choose Hold, and set State on profile start to Input.
4. Leave Other State Mode on NoOp and Randomize off.
5. Start with the switch Off, then repeat the test with it already On.

Use panel_power in a condition or State container to enable the panel's commands.

#### Trigger one state from another { #trigger-one-state-from-another }

Use one state as the input that changes a second state. In this example, a physical button holds `light_request` On, and each transition of light_request to On toggles `aux_lights`.

1. In the State Device, create two ordinary states, `light_request` and `aux_lights`, both with Default State Off. Leave Autorelease and Mutually exclusive disabled.
2. On a physical button, add Map to State. Select State (single), target light_request, and choose Hold.
3. In the **State Device tab**, select **light_request** and add a **Basic** container to that state's mapping.
4. Inside that container, add a second Map to State action. Set its target to **aux_lights**, choose **Toggle**, enable Execute on press, and disable Execute on release.
5. Leave Other State Mode on NoOp and Randomize off on both actions. Use State on profile start: Ignore for this test.
6. Save and start the profile. Display both states in the input viewer.
7. Press the physical button. Light_request turns On, and its mapped action toggles aux_lights On.
8. Release the physical button. Light_request turns Off; aux_lights stays On because its Toggle action executes only on the source state's press.
9. Press again. Light_request turns On again and toggles aux_lights Off. Release to return light_request to Off.

The second Map to State action belongs to **light_request's State Device mapping**, with aux_lights selected as its target. This placement makes the state transition trigger the next action in the chain.

To observe a virtual output too, select aux_lights in the State Device and add a normal Hold-style [Virtual Remap button action](actions/map_to_virtual_user_guide.md#map-buttons). The virtual button follows aux_lights and stays pressed between the first and second requests.

For a second state that should follow light_request On and Off instead of toggling independently, change the second Map to State action to Hold. Keep the chain directed from light_request to aux_lights; do not add a return mapping that changes light_request from aux_lights.

#### Use a state as a condition { #use-a-state-as-a-condition }

Use an enabling state to decide whether another input may set a command state. Here, `commands_enabled` gates a second button that holds `command_active` On.

1. Create two ordinary states, commands_enabled and command_active, both with Default State Off.
2. Map an enable button to commands_enabled using Toggle and execution on press only.
3. On a separate command button, add a Basic container with Map to State targeting command_active. Choose Hold, Other State Mode NoOp, and Randomize off.
4. Open the **conditions for that Map to State action** and add a **State condition**.
5. Select **commands_enabled**, choose **Pressed** to require On, and enable **Apply condition on press only** so the command's release can still pass through.
6. Save and start the profile, then watch both states in the input viewer.
7. With commands_enabled Off, press and release the command button. Command_active remains Off.
8. Press the enable button to turn commands_enabled On. Hold the command button: command_active turns On. Release it: command_active turns Off.
9. Test release handling by holding the command button, turning commands_enabled Off with the enable button, and then releasing the command button. Command_active must return Off.

Changing commands_enabled alone does not press command_active. The condition is checked when the command button's event arrives. The state-triggered mapping in the previous example is the setup to use when a state transition should initiate another action directly.

You can place the same condition on another action, such as a virtual button or keyboard mapping, or select an expression state when several requirements must be met. See the [State Device condition example](#enable-a-command-only-when-ready) for a compound condition.

#### Toggle an alternate command layer { #toggle-an-alternate-command-layer }

1. Create `alternate_layer` with Default State Off.
2. Map the layer button to it using Toggle and execution on press only.
3. Put alternate commands in State containers requiring alternate_layer On/Pressed.
4. Put ordinary commands in containers requiring alternate_layer Off/Released.
5. Test switching layers with all command buttons released, then test the release handling needed by any held outputs.

#### Clear a group of flags { #clear-a-group-of-flags }

1. Add the attribute `reset_on_command` to the ordinary states that should be cleared together.
2. Add Map to State to the reset button and choose Apply to: Attributes.
3. Pick reset_on_command and inspect the matched names.
4. Choose Release (off), press-only execution, Other State Mode NoOp, and Randomize off.
5. Turn several flags On in the viewer and press reset.

Use Category instead when every ordinary state in one or more complete categories should be cleared.

#### Select one state in a category { #select-one-state-in-a-category }

1. Create `radio_1`, `radio_2`, and `radio_3` in a `radios` category.
2. Map each selection button to its own state using Press (on).
3. On each action, choose Other State Mode Release (off) and enable Category Only.
4. Use press-only execution.
5. Test that selecting one radio clears its peers while states in other categories remain as configured.

Use the State Editor's Mutually exclusive group instead when every writer of these states should apply the same peer-clearing rule.

### State Device examples { #state-device-examples }

- [Combine two controls into one output](#combine-two-controls-into-one-output)
- [Trigger one state from another](#state-device-examples-trigger-one-state-from-another)
- [Enable a command only when ready](#enable-a-command-only-when-ready)
- [Choose one control bank](#choose-one-control-bank)

#### Combine two controls into one output { #combine-two-controls-into-one-output }

1. Create `left_trigger` and `right_trigger`, both with an Off default.
2. Map each physical button to its own state using Map to State Hold.
3. Create an expression state named `either_trigger`:

   ```text
   left_trigger or right_trigger
   ```

4. Select `either_trigger` in the State Device and add a normal virtual button mapping.
5. Test each physical button, then hold both and release one at a time.

The virtual button stays pressed while either source is held. Separate source states let the expression track overlapping holds correctly.

#### Trigger one state from another { #state-device-examples-trigger-one-state-from-another }

Follow the [Map to State worked example](#trigger-one-state-from-another) to make a `light_request` state toggle an `aux_lights` state. The example shows where to attach the second action, how to select its target, and how to test both state transitions in the viewer.

#### Enable a command only when ready { #enable-a-command-only-when-ready }

1. Create `panel_power` and `safety_open`, and map their switches with Hold and startup Input synchronization.
2. Create `panel_ready` with `panel_power and safety_open`.
3. Add a Basic container to a separate command button, then add a normal Hold-style **Virtual Remap** action targeting an unused virtual button, such as button 5.
4. Open that action's condition controls and add a **State condition**.
5. Select **panel_ready**, choose **Pressed**, and enable **Apply condition on press only** to let the output's release pass through.
6. Save and start the profile. Test the command button with both switches Off, each switch On separately, and both switches On.
7. Confirm that the virtual button activates only when both switches are On.
8. Hold the command button while both switches are On, turn one switch Off, and release the command button. Verify that the virtual output releases.

Turning the switches On makes panel_ready true; pressing the command button then issues the command. To condition a whole group of actions, use a State container with panel_ready and On/Pressed, and test its press/release handling as well.

For a simpler example using one ordinary enabling state, follow [Use a state as a condition](#use-a-state-as-a-condition).

#### Choose one control bank { #choose-one-control-bank }

1. Create `bank_1`, `bank_2`, and `bank_3` in a `banks` category.
2. Set bank_1's default to On and the other defaults to Off.
3. Configure the three states as one mutually exclusive group.
4. Map three selection buttons to the corresponding states using Press (on).
5. Add State containers to the controls whose commands depend on the selected bank.
6. Select the required bank state in each container and choose On/Pressed.

Each selection button activates its bank and clears the other members. Check the selected bank in the viewer before testing its command mappings.

### Loopback examples { #loopback-examples }

- [Share one command between two buttons](#share-one-command-between-two-buttons)
- [Enable a mapping within a lever range](#enable-a-mapping-within-a-lever-range)

#### Share one command between two buttons { #share-one-command-between-two-buttons }

Create a Loopback button named `Radio Menu`. Add a held-button Virtual Remap on each physical button and point both to **Loopback → Radio Menu**. On the Loopback button, add the keyboard action for opening the radio menu. Test each physical button independently. Both use the same downstream action, so you only need to change the keyboard binding in one place.

#### Enable a mapping within a lever range { #enable-a-mapping-within-a-lever-range }

Create a Loopback axis named `Lever Position`. Map the physical lever to it using an absolute axis mapping. On a separate button's action, add a **Joystick Condition** for **Loopback → Lever Position** and set **Inside** to the range `0.5` through `1.0`. Start the profile and press the button with the lever inside and outside the range to check both outcomes.

### Using states

For setup steps and examples, see [Create an expression state](devices/state_device_user_guide.md#create-an-expression-state) and [Combine two controls into one output](#combine-two-controls-into-one-output).

States are very helpful in GremlinEx to associate and trigger actions based on multiple conditions.  This is because a state can be defined using other states, allowing you to setup a state machine inside your profile.  In many cases, using states is far easier to setup and undertand than using conditions and/or modes.

| Scenario | Description |
| --- | --- |
| Trigger an output when two input buttons on two different devices are pressed | In this setup, you'd define three states, let's call them A, B and C.  The first two, A and B, track the button on each input device.  Use the map to state action to trigger the A and B state when their respective input is pressed.  Use the HOLD mode if the input is momentary, use the TOGGLE mode if the input should be a toggle for each input press.  Define the third state C as a function of states A and B.  In the State device tab, map the C state to the action you want triggered whenever both A and B are pressed. |
| Using states as conditions | This leverages two important features of GEX: A state can be defined as a boolean expression of other states, and a state can trigger actions when the value of the state changes, including setting another state.  These features work together to usually replace very complex conditions.  Use **Map to State** inside a [Gated Axis range](actions/gated_axis_user_guide.md#configure-range-actions) or [gate crossing](actions/gated_axis_user_guide.md#configure-gate-crossing-actions) to set a state when a lever reaches a position.  Or a state can be set as in the first example using a combination of inputs on different devices.  GremlinEx states can then trigger a set of actions by mapping actions to a state whenever that state changes. |

### Send a button command to another GEX PC { #send-a-button-command-to-another-gex-pc }

Follow the [remote control setup guide](remote_control.md) to configure both PCs. Run a profile on the master and a profile on the receiving client.

1. Map a spare button to type a letter with **Map to Keyboard/Mouse Ex**. Open a text editor on the client, set the master profile to **Remote** with that client selected, then press the mapped button. Confirm the letter appears on the client. Trigger **Mute all**, then press the mapped button again to confirm that remote output stops.

![Remote Control](assets/remote_control_setup.png)

## Sound and OSC { #sound-and-osc }

### Play Sound and text-to-speech examples { #play-sound-and-tts-examples }

- [Play a confirmation sound](#play-a-confirmation-sound)
- [Speak one of several acknowledgements](#speak-one-of-several-acknowledgements)
- [Send announcements to a headset](#send-announcements-to-a-headset)
- [Play two announcements in order](#play-two-announcements-in-order)

#### Play a confirmation sound { #play-a-confirmation-sound }

1. Add Play Sound/TTS to the confirmation button and select Audio file.
2. Select a short WAV file, set Volume to `60`, and Loops to `1`.
3. Use system-default output and press-only execution.
4. Leave maximum playback and fades at `0`, and leave blocking and Stop previous audio off.
5. Preview, then start the profile and test one press followed by several rapid presses.

Each accepted press requests a sound. Enable Stop previous audio if a new confirmation should replace one still playing.

#### Speak one of several acknowledgements { #speak-one-of-several-acknowledgements }

1. Select TTS (local) or AI (Edge-TTS), then choose a voice.
2. Enter `Confirmed.|Acknowledged.|Done.` in Text.
3. Select Generate and verify that three phrases are generated.
4. Select Random under Multi mode and disable Suppress Duplicate Playback for the first test.
5. Use press-only execution and trigger several times.

One phrase plays per trigger. Choose Round Robin for an ordered cycle or Timed Random to prefer recently unused alternatives.

#### Send announcements to a headset { #send-announcements-to-a-headset }

1. Disable Use system default playback device.
2. Select the headset in Playback device.
3. Preview the sound, then change the Windows default device and preview again.
4. Keep ordinary feedback actions on the system default if they should use another output.

Check the headset connection before relying on the route: a missing fixed device can cause fallback to the default output.

#### Play two announcements in order { #play-two-announcements-in-order }

1. Create two Play Sound/TTS actions with short clips or generated phrases.
2. Enable Block playback on the first action and keep Stop previous audio off on the second.
3. Trigger the first action, then the second.

The second queued sound waits for the first blocking clip to finish. Other profile mappings continue running. If these actions are in a Sequence container, allow enough sequence time for the audio, since the sequence's end notification can stop shared playback. Blocking delay is not currently an added pause between them.

### Example low-altitude announcement in MSFS { #example-low-altitude-announcement-in-msfs }

1. On the **OSC** tab select **Add Telemetry**. Choose **MSFS**, **Altitude above ground** (`/msfs/altitude/agl-ft`), and **Trigger**.
2. Open **Triggers…**. Set **Argument** to `1`, **Condition** to **Less than**, **Target** to `500`, **Offset** to `25`, and **Output** to **Condition state**. The input presses below 500 ft AGL and rearms at 525 ft AGL.
3. Add **Play Sound/TTS** to a **Basic** container. Use **TTS (edgeAI) with the text “Warning, low altitude” and execute on press. [Play Sound/TTS User Guide](actions/play_sound_user_guide.md)

An active mapping can press as soon as MSFS reports a value below the threshold. Put the warning in an airborne profile mode if it should stay quiet on the ground.

![OSC Triggers dialog with argument 1, Less than, target 500, offset 25, and Condition state output.](assets/osc-trigger-controls.png)

### Bitfocus Companion example { #bitfocus-companion-example }

For Stream Deck setup and the full button walkthrough, see the [Bitfocus Companion Setup Guide](devices/bitfocus_companion_setup_guide.md).

In this setup, Companion and GEX run on the same Windows PC. Companion sends button events to GEX, and GEX uses the profile’s keyboard ex bindings to control Star Citizen.

| Connection | Settings from this setup |
| --- | --- |
| Companion **Generic → OSC** connection, named `osc` | **UDP**, target `192.168.1.95:8000`, feedback listener enabled on UDP `8001`. |
| GEX **Options → OSC/MIDI** | **GremlinEx IP** `192.168.1.95`, **Input port** `8000`. |
| Companion web admin | `http://127.0.0.1:8010` on this PC. Open it to edit the connection and buttons. |

Use your GEX computer’s selected listener address in Companion’s target settings. `192.168.1.95` is the address used in this example. [Bitfocus Generic OSC documentation](https://bitfocus.io/connections/generic-osc)

#### Toggle the landing gear { #toggle-the-landing-gear }

1. In Companion, edit the gear button. Under **Press actions**, add the `osc` connection’s **Send float** action with path `/gear_toggle` and value `1.0`. Under **Release actions**, use **Send float** with the same path and value `0.0`.
2. In GEX, open the SC Ex profile’s **Default** mode and select `/gear_toggle` in the **OSC** tab. To recreate the input in another profile, use **Message only**, **Button**, and the first argument. Leave **Trigger on message** off because Companion sends the release.
3. Add **Map to Keyboard/Mouse Ex** in a **Basic** container. Select **N**, choose **Pulse**, set the duration to **125 ms**, and configure the action to execute on press only. The saved SC Ex mapping also plays a sound on press to acknowledge the command. [Map to Keyboard/Mouse Ex User Guide](actions/keyboard_ex_user_guide.md)
4. Verify that `N` is bound to the landing gear in Star Citizen, activate the profile, and press the Companion button in the game. GEX sends one key pulse even if you hold the Companion button. Releasing the Companion button resets the OSC input for the next press.

#### More SC Ex button mappings { #more-sc-ex-button-mappings }

These Companion buttons also send a float `1.0` on press and `0.0` on release. In GEX they use **Message only**, **Button**, and **Map to Keyboard/Mouse Ex**. Use the keys assigned in your Star Citizen controls if they differ from the saved profile.

| Star Citizen control | OSC path | SC Ex keyboard output | **Trigger on message** |
| --- | --- | --- | --- |
| Toggle ship lights | `/lights_toggle` | **L**, Hold | Off |
| Toggle VTOL | `/vtol_toggle` | **K**, Hold | On, with a 250 ms autorelease delay |
| Flight ready | `/flight_ready` | **Right Alt + R**, Hold | Off |

These mappings send keyboard input. For commands advertised by the game’s local server or for feedback driven by actual ship state, see the [Star Citizen Device User Guide](devices/star_citizen_user_guide.md).

#### Send a profile-start message back to Companion { #send-a-profile-start-message-back-to-companion }

SC Ex includes a **Map to OSC Ex** action on **Profile Start**. It sends `/switch_sc` with no arguments to `192.168.1.95:8001`. The Companion `osc` connection listens for that path with **Listen for OSC messages (No Arguments)** feedback. To recreate the route, set the action target to your Companion computer’s address and its **Feedback Port**, then match the path in the Companion feedback. [Send feedback to a panel](devices/osc_device_user_guide.md#send-feedback-to-a-panel)

### Map a Stream Deck Gear button through Companion { #map-a-stream-deck-gear-button }

First [connect the Stream Deck to Companion](devices/bitfocus_companion_setup_guide.md#connect-the-stream-deck-to-companion) and [connect Companion to the GEX OSC listener](devices/bitfocus_companion_setup_guide.md#connect-companion-to-the-gex-osc-listener).

#### Set up the Gear button

1. In Companion, open **Buttons** and choose **SC_SD**. The saved gear button is at row `1`, column `3` in Companion’s zero-based grid. To make your own, select an empty position, create a **Regular button**, and label it **Gear**.
2. Under **Press actions**, add **Send float** from the `osc` connection. Set the OSC path to `/gear_toggle` and the value to `1.0`.
3. Under **Release actions**, add a second **Send float** action with the same path and value `0.0`. Each physical press and release now sends one message. [Companion button actions](https://companion.free/user-guide/v5.1/config/buttons/creating/actions/)

| Stream Deck event | OSC path | Float value |
| --- | --- | --- |
| Press | `/gear_toggle` | `1.0` |
| Release | `/gear_toggle` | `0.0` |

![Saved Gear button on Companion’s SC_SD page with the Send float action set to 1 on press and 0 on release](assets/bitfocus_companion_gear_actions.png)

#### Map the OSC input in GEX

1. With the profile stopped, select **Default** mode and open the **OSC** tab. Use the existing `/gear_toggle` input in SC Ex. To recreate it, click **Add** and enter `/gear_toggle` in **Cmd**. You can also click **Listen for input** and press the Stream Deck key to capture the message.
2. Choose **Message only** and **Button**, and use the first argument. Leave **Trigger on message** off so Companion’s `0.0` releases the input.
3. Add a **Basic** container and **Map to Keyboard/Mouse Ex**. Set the key to **N**, choose **Pulse** with a **125 ms** duration, and enable execution on press only. If you changed the Star Citizen landing gear binding, use your own key or chord. [Map to Keyboard/Mouse Ex User Guide](actions/keyboard_ex_user_guide.md)
4. Save and activate the profile. With Star Citizen focused, press and release the Stream Deck key. The press sends a single key pulse and the release resets the OSC input for the next press.

![GEX OSC Input Mapper showing the Cmd field, Button action mode, Message only, and the Listen button.](assets/osc-input-mapper.png)

## Web panels and simulator demos { #web-panels-and-demos }

### Open a flight sim button panel on a phone or tablet { #open-a-web-panel-on-a-phone-or-tablet }

Use your phone or tablet as a touchscreen button box for a flight simulator or Star Citizen. The Windows PC running GremlinEx serves the Web panel. Open its LAN URL in a browser on another device on the same local network.

#### Create or load a Web page { #create-or-load-a-web-page }

1. Start GEX and open a profile. Enable **Overlay** under **Options → Modules** if the **Overlay/Web** tab is missing.
2. To try an existing panel, [find the examples folder](#find-the-examples-folder) and [load the bundled Overlay Demo profile](#loopback-demo-profile). To create a page, open **Overlay/Web**, select the vertical **Web** tab, and click **New Page**. Name it and add at least one widget so you can identify it in the browser.
3. To send input from the page, enable **Interactive** and assign the control a writable binding. A display-only page can stay non-interactive. Save the profile. [Connect a Web button to a keyboard action](#send-a-keyboard-command-from-a-web-panel)

![Overlay/Web editor showing the Web tab, the selected page, the LAN URL, the copy button, and Open in browser](assets/quick-start-web-panel.png)

#### Enable the server and copy the LAN URL { #enable-the-server-and-copy-the-lan-url }

1. On the GEX PC, open **Options → Overlay/Web** or click **Configure…** next to the page’s **LAN URL**. Check **Enable web services** and apply the change.
2. Check **Web server port**. The default is TCP **9100** and all Web pages share it. Click **Firewall Setup…** to configure access on a Private Windows network if needed.
3. Back in **Overlay/Web**, select the page and click **Open in browser** to confirm it loads on the PC. Activate the profile to run mappings. To keep the pages served with the profile stopped, enable **Keep web server running in design mode**.
4. Next to **LAN URL**, choose the IP for the PC’s Ethernet or Wi-Fi connection that reaches the phone or tablet, then click the copy button. If several addresses are listed, avoid loopback addresses such as **127.0.0.1** and interfaces for unrelated VPNs or virtual networks.

![Dark-mode Web server settings showing Enable web services, Web server port, Host IP, LAN URL, and Firewall Setup](assets/web-services-settings-dark.png)

#### Open the page on the mobile device { #open-the-page-on-the-mobile-device }

Connect the phone or tablet to the same local network as the PC. Paste the copied address into the mobile browser’s **address bar**. You can send yourself the link or type it. Include **http://**, the displayed port, and the **?page=** part if you want that exact page. For example, **http://192.0.2.10:9100/** represents a server address without a specific page. Use the address shown in your own GEX editor.

If the browser opens the page chooser, use **Pages** to select a panel. Bookmark the page once it works. If the PC’s IP or port changes, copy the updated URL.

| Symptom | Check |
| --- | --- |
| The PC browser cannot open the panel | Check **Enable web services**, the server status, and the configured port. If a different application uses that port, use **Find available port** and copy the new URL. |
| It works on the PC only | Check the LAN address, the Private-network firewall rule, and whether guest Wi-Fi isolates devices. |
| The panel displays but buttons do nothing | Check **Interactive**, activate the profile, and verify the button’s binding and mapped action. |

Keep the server on a trusted LAN. GEX serves the panels over HTTP without a sign-in or PIN. [Firewall setup and manual rule](web_overlay_user_guide.md#allow-http-through-windows-firewall) · [Web overlay troubleshooting](web_overlay_user_guide.md#troubleshooting)

### Send a keyboard command from a Web panel { #send-a-keyboard-command-from-a-web-panel }

Build a one-button panel that sends a key to Windows. Add a spoken confirmation to the same button if you want audible feedback from the GEX computer.

#### Create the button and its Loopback input { #create-the-button-and-its-loopback-input }

1. Stop the profile. In **Options → Modules**, enable **Overlay** and **Loopback** if needed. In **Options → Overlay/Web**, check **Enable web services**.
2. On the **Loopback** tab, add a **Button** named **Panel Command**. This is the profile input that the panel will press. [Create and name Loopback inputs](devices/loopback_device_user_guide.md#create-and-name-inputs)
3. In **Overlay/Web**, select the vertical **Web** tab in the page list and click **New Page**. Select empty canvas space and turn on **Interactive** in the canvas settings.
4. Add a **Button** from the widget palette and give it a visible label, such as **Send A**. Open **Output mappings…**, add **Virtual Remap**, choose **Loopback**, and select **Panel Command** as a held button output. [Create and open a Web page](web_overlay_user_guide.md#create-and-open-a-web-page) · [Add a touch control](web_overlay_user_guide.md#add-and-test-a-touch-control)

![The Keyboard Test Web page in Overlay/Web with Interactive enabled and Send A selected](assets/quick-start-web-panel.png)

#### Send a key when the button is tapped { #send-a-key-when-the-button-is-tapped }

1. On the **Loopback** tab, select **Panel Command** and add a **Basic** container with **Map to Keyboard/Mouse Ex**. Select **A** as the output key for this test. Choose **Pulse Single**, enable **Execute on press**, and clear **Execute on release**.
2. Save and activate the profile. Open the panel using **Open in browser** on the GEX PC or its **LAN URL** on a phone or tablet on the same network. If opening on another device fails, check the [copy the LAN URL and open the page on a mobile device](#enable-the-server-and-copy-the-lan-url).
3. Focus a blank text editor on the GEX PC and tap **Send A** on the phone. The editor should receive one **a**. If the browser is also on the GEX PC, set the **Map to Keyboard/Mouse Ex** action’s process target to the test editor and restart the profile so the action can find the editor window.
4. Once the test works, select the game’s shortcut as the action output. Set the action’s process target or the profile’s **Keyboard and mouse target** as needed. [Profile keyboard target](usage.md#profile-settings) · [Keyboard output modes](actions/keyboard_ex_user_guide.md#choose-an-output-mode)

If the key does not arrive, watch **Panel Command** in Input Viewer while you tap. A Loopback press confirms the Web binding. Check profile activation, the output key, and Windows focus next. [Monitor Loopback](devices/loopback_device_user_guide.md#monitor-loopback-in-the-input-viewer)

#### Add an optional spoken confirmation { #add-an-optional-spoken-confirmation }

1. Stop the profile and add **Play Sound/TTS** as a second action in the **Panel Command** container.
2. Choose **AI (Edge-TTS)**, enter a short phrase such as “Command sent,” and select a voice. Click **Generate** and preview it. New Edge-TTS speech needs an internet connection. Choose **TTS (local)** and an installed Windows voice for local generation.
3. Enable **Execute on press**, clear **Execute on release**, then save and reactivate the profile. Tap the panel once. The test key should fire and the phrase should play through the selected audio device on the GEX computer.

![Play Sound/TTS showing the Edge-TTS text, voice, generation, and preview controls](assets/play-sound-edge-tts.png)

[Generate speech with Edge-TTS](actions/play_sound_user_guide.md#ai-edge-tts) · [Use local TTS](actions/play_sound_user_guide.md#tts-local) · [Choose the playback device](actions/play_sound_user_guide.md#choose-the-playback-device)

### Open and use the Star Citizen Cockpit { #star-citizen-cockpit-examples }

The **Star Citizen Cockpit** entry in the Web Services index opens all ten panels. Use the tabs along the top to move between them. You can add the cockpit to your existing profile without importing a demo layout.

**IMPORTANT** This feature utilizes a game feature subject to a third party license governing its use.  Please review the [Cloud Imperium Games Star Citizen Telemetry feature license](# https://github.com/cig-oss/starcitizen-sdk/blob/main/LICENSE).  You are responsible for ensuring that your usage of GEX features and usage of Star Citizen Telemetry data is compliant with these terms.


#### Connect the cockpit to your ship

1. Stop the profile in GEX. Under **Plugins**, select **Star Citizen**. If it is missing, choose **Add Plugin** and open `starcitizen/StarCitizen.py`.
2. Follow the telemetry steps for [Star Citizen 5.0](devices/star_citizen_user_guide.md#enable-telemetry-in-star-citizen-50). Sit in the pilot seat and check that the plugin’s **Settings** show a connection and your vehicle name.
3. Open **Options → Overlay/Web**, select **Enable web services**, and apply the change. Save and activate the profile.
4. Open **Star Citizen Cockpit** from the Web Services index. On a phone or tablet, use the [LAN URL for the GEX PC](#enable-the-server-and-copy-the-lan-url). Leave **Telemetry schema** on **Automatic**.
5. On **Main**, switch the exterior lights on and off in the game. The **Lights** indicator should follow. This checks that the cockpit is receiving updates before you try a command.

#### Tour the live cockpit

On **Main**, check the ship power, status and flight limits. Tap a shield face to reinforce it or the ship to balance directional shields.

![Main cockpit with power switches, ship status, flight controls, shield arcs and speed and acceleration limits](assets/sc_panel_main_page.png)

Open **Scan** to ping, select contacts and adjust focus while keeping the shield display visible.

![Scan page showing no contact data, Ping and Scan buttons, three focus settings and directional shields](assets/sc_panel_scanning.png)

[See IFCS, Emotes and Environment in the panel guide](devices/star_citizen_user_guide.md#ifcs).

#### Explore the other tabs

| Tab | What to try |
| --- | --- |
| **Combat** | Check the weapon preset and available countermeasures. |
| **Mining** | Select a rock and watch target charge as you change laser power. |
| **Scan** | Ping, adjust focus and check for contact data. |
| **Salvage** | Check beam power and progress at a salvage station. |
| **IFCS** | Check flight assist settings and try the modes available for your ship. |
| **Emotes** | Choose an emote from the actions the game makes available. |
| **Environment** | Check the atmosphere and suit readings or wipe the visor. |
| **Contract** | Track a contract in the game and follow its objectives here. |
| **Data** | Leave the tab open to compare the last minute of game and server frame rates. |

Select **Main** to return to vehicle status. If a reading is blank, check the selected vehicle and crew station. If a button is unavailable, check the active profile’s mappings and the [actions supported by your game build](devices/star_citizen_user_guide.md#open-the-cockpit-panels).

### Set up the Star Citizen demo panel { #set-up-the-star-citizen-demo-panel }

This walkthrough covers the standalone demo profile. For the plugin’s ten tabs, follow [Open and use the Star Citizen Cockpit](#star-citizen-cockpit-examples).

#### Assumptions { #assumptions }

You have Star Citizen installed on the same machine you have GEX installed.  You can login Star Citizen and run it.

The following legacy notes cover the retired 4.10.3 client. For current connections, follow the [5.0 setup guide](devices/star_citizen_user_guide.md#enable-telemetry-in-star-citizen-50).

This example does not require any connected hardware to the GEX machine.  It sends default keyboard and mouse commands to Star Citizen, and reads data from the Star Citizen telemetry server, and does not include any joystick bindings.

#### Environment Variables { #environment-variables }

Star Citizen requires a pair of environment variables to be setup before you run its launcher.

1. **GRPC_CLIENT_SERVER_ENABLED=true**   This variable enables the telemetry service in the game.
2. (optional) **GRPC_CLIENT_SERVER_ADDRESS=127.0.0.1** or **GRPC_CLIENT_SERVER_ADDRESS=127.0.0.1:2942** This variable defines the telemetry server's IP address and optionally its port number.  The default address is localhost (127.0.0.1) and the default port is **2942**.  This does not need to be set unless you are running the server on a different address or port.  If just changing the port number, use the next environment variable instead.
3. (optional) **GRPC_CLIENT_SERVER_PORT=2942**  This specifies the port number if different from the default **2942**.   This does not need to be set unless your changed the port number.

Here's the [Microsoft guide on how to set environment variables in Windows](https://learn.microsoft.com/en-us/powershell/module/microsoft.powershell.core/about/about_environment_variables?view=powershell-7.6#set-environment-variables-in-the-system-control-panel)

**Important**  The Star Citizen launcher and game must be restarted after you've changed any of these variables.  Note that closing the launcher does not exit the launcher by default as it only gets minimized to the system tray.  It has to be closed and restarted.   You can sign out and sign back into Windows to make sure the changes are active.

#### GEX setup { #gex-setup }

##### Ensure the overlay services are enabled { #ensure-the-overlay-services-are-enabled }

1. check that the overlay module is available in global options (click the cog button in the toolbar).

![options](quick_start/assets/global_options.png)

2. Check the module is enabled.

![options](quick_start/assets/modules_setup.png)

3. Restart GEX if you changed options.

##### Configure the web server options for the overlay module { #configure-the-web-server-options-for-the-overlay-module }

1. Select the **modules** page of the global options.
2. Open the GEX options panel and select the **Overlay/Web** tab
3. Ensure **Enable Overlay** is checked.
4. Ensure **Enable Web Services**  is checked
5. (recommended) Check the server running in design mode so you can see your changes "live" from a client browser.

![options](quick_start/assets/web%20server%20options.png)

**Important** Changes made on this page require a GEX restart.

##### Ensure the Overlay/Web device is visible in the device list { #ensure-the-overlayweb-device-is-visible-in-the-device-list }

Depending on your setup, GEX may not display the Overlay/Web device by default in its device list.  If the tab is not visible, and you have enabled the overlay options in the prior step, and restarted GEX, check the filter settings for the tab.

![check filter](quick_start/assets/missing_overlay_tab.png)

1. If you do not see the **Overlay/Web** device in the tab list, it may be filtered (hidden).
2. If filtered, open the **Filter** menu and check that the **Overlay/Web** device is checked.


![enable filter](quick_start/assets/enable_overlay_filter.png)

**Important** The Overlay/Web device is not visible when the **Overlay** module is disabled.

#### Locate the example folder { #locate-the-example-folder }

When GEX is installed, examples are placed in the default profile folder.  You can navigate to this folder via the Actions menu, "Open Example Folder...".

![example](quick_start/assets/open_example_folder.png)

#### Load the demo Star Citizen panel profile in GEX { #load-the-demo-star-citizen-panel-profile-in-gex }

Follow [Merge the Star Citizen demo profile](devices/star_citizen_user_guide.md#merge-the-star-citizen-demo-profile) to bring the demo pages and mappings into a copy of your profile. You can also [add the Python module manually](devices/star_citizen_user_guide.md#add-the-python-module-manually) for the plugin’s bundled cockpit.

**Important** This profile has a sidecar (companion) file called **star_citizen_panel.json** that must be co-located with the .XML file.  This file contains necessary profile configuration information used by the profile file.  If you copy the example profile to another folder, please make sure you also copy the sidecar files for this profile along with it.

#### Note the URL of the GEX web panel server { #note-the-url-of-the-gex-web-panel-server }

The URL is displayed on top of the panel page.  You can copy this URL to the clipboard, or you can click the **View in browser** button to open the panel in the local browser.

You can open the panel in multiple clients at once.  The recommended setup is to view the panel from a different computer or phone or tablet so that the panel does not interfere with the game's focus or cause flashing issues.  The local web browser is however recommended when you are designing panels so you can see the changes live as they would appear in a browser.

#### Run Star Citizen { #run-star-citizen }

For the panel to be interactive and receive telemetry, Star Citizen must be running.  Most of the telemetry data is only active when you are in a ship, ensure you are seated in the pilot ship in the game.

Note that the panels send keyboard commands to the game, those do not use telemetry.  However status lights and readouts (meters) on the panels get their data from the telemetry server in Star Citizen.

#### Navigating the demo { #navigating-the-demo }

Use the menu at the bottom of each demo panel to switch pages. To open the new cockpit tabs, return to the Web Services index and choose [Star Citizen Cockpit](#star-citizen-cockpit-examples). If a demo button has no effect, compare the [demo bindings](#bindings-sent-by-the-demo-panels) with your in-game controls.

##### Demo panels { #demo-panels }

- **Star Citizen Telemetry** shows ship status lights and provides quick controls for gear, wings, engines, power, lights, and shields.

    ![Star Citizen Telemetry panel with ship status lights and cockpit buttons](assets/sc_web_overlay_example.png)

- **Star Citizen Flight Operations** brings flight systems, ATC, and a power allocation knob together on one page.

    ![Star Citizen Flight Operations panel with engine and landing controls and a power allocation knob](assets/sc_flight_operations.png)

- **Flight Control** includes speed and acceleration limit faders, quantum controls, space brake, and flight assists.

    ![Flight Control panel with speed and acceleration limit faders and quantum controls](assets/sc_flight_control.png)

- **Power Allocation** provides controls to adjust or reset power allocation and status lamps for ship systems.

    ![Power Allocation panel with engine, weapon, and shield controls](assets/sc_power_allocation.png)

- **Targeting** groups weapon presets, missile controls, target cycling and pins, and remote turret controls.

    ![Targeting panel with weapons, target selection, and remote turret controls](assets/sc_targeting.png)

- **Scanning** includes ping, active scan, focus, and navigation through scan contacts and pages.

    The standalone demo uses contact and page controls. The [live Scan panel](devices/star_citizen_user_guide.md#scan) shown below adds scan progress and the shield display.

    ![Live Scan panel with contact controls, focus settings and directional shields](assets/sc_panel_scanning.png)

- **Mining** includes fracture and extraction modes, laser controls, consumables, and survey ping.

    ![Mining panel with laser controls, consumables, and survey ping](assets/sc_mining.png)

##### Bindings sent by the demo panels { #bindings-sent-by-the-demo-panels }

These are the keyboard and mouse inputs sent by the bundled profile. Keep Star Citizen in the foreground for mouse controls. Page navigation stays within the Web panel, and unassigned controls send no game input.

| Page | Control | Input sent to Star Citizen |
| --- | --- | --- |
| Star Citizen Telemetry | TOGGLE GEAR | `N` |
| Star Citizen Telemetry | TOGGLE WINGS | `Left Alt+K` |
| Star Citizen Telemetry | TOGGLE ENGINES | `I` |
| Star Citizen Telemetry | SET FLIGHT READY | `Right Alt+R` |
| Star Citizen Telemetry | TOGGLE POWER | `U` |
| Star Citizen Telemetry | TOGGLE LIGHTS | `L` |
| Star Citizen Telemetry | TOGGLE SHIELDS | `O` |
| Star Citizen Telemetry | Eject (guard open) | `Right Alt+Y` |
| Star Citizen Flight Operations | Power allocation knob (inner ring counterclockwise) | `Left Alt+F6` |
| Star Citizen Flight Operations | Power allocation knob (inner ring clockwise) | `F6` |
| Star Citizen Flight Operations | Power allocation knob (outer ring counterclockwise) | `Left Alt+F7` |
| Star Citizen Flight Operations | Power allocation knob (outer ring clockwise) | `F7` |
| Star Citizen Flight Operations | Power allocation knob (center press) | `F8` |
| Star Citizen Flight Operations | VTOL | `K` |
| Star Citizen Flight Operations | LANDING GEAR | `N` |
| Star Citizen Flight Operations | LIGHTS | `L` |
| Star Citizen Flight Operations | NIGHT VISION | `Right Alt+L` |
| Star Citizen Flight Operations | MAIN POWER | `U` |
| Star Citizen Flight Operations | FLIGHT READY | `Right Alt+R` |
| Star Citizen Flight Operations | ENGINES | `I` |
| Star Citizen Flight Operations | WINGS | `Left Alt+K` |
| Star Citizen Flight Operations | CALL ATC | `Left Alt+N` |
| Star Citizen Flight Operations | CARGO ATC | `Right Alt+N` |
| Star Citizen Flight Operations | SHIELDS | `O` |
| Star Citizen Flight Operations | Eject (guard open) | `Right Alt+Y` |
| Flight Control | CYCLE MODE HOLD | `B` |
| Flight Control | ENGAGE QUANTUM HOLD | `Left mouse button` |
| Flight Control | SPACE BRAKE | `X` |
| Flight Control | COUPLED | `C` |
| Power Allocation | RESET ALLOCATION | `F8` |
| Power Allocation | Engines allocation decrease | `Left Alt+F6` |
| Power Allocation | Engines allocation increase | `F6` |
| Power Allocation | Weapons allocation decrease | `Left Alt+F5` |
| Power Allocation | Weapons allocation increase | `F5` |
| Power Allocation | Shields allocation decrease | `Left Alt+F7` |
| Power Allocation | Shields allocation increase | `F7` |
| Targeting | AIM TYPE | `Right Alt+G` |
| Targeting | GIMBALS | `G` |
| Targeting | PREV PRESET | `Mouse wheel up` |
| Targeting | NEXT PRESET | `Mouse wheel down` |
| Targeting | NEXT MISSILE | `Mouse wheel down` |
| Targeting | SALVO + | `G` |
| Targeting | RESET SALVO | `Left Alt+G` |
| Targeting | IN VIEW | `T` |
| Targeting | ATTACKER | `4` |
| Targeting | HOSTILE | `5` |
| Targeting | FRIENDLY | `6` |
| Targeting | ALL TARGETS | `7` |
| Targeting | UNLOCK | `Left Alt+T` |
| Targeting | NEXT SUB | `R` |
| Targeting | RESET SUB | `Left Alt+R` |
| Targeting | PIN 1 | `Left Alt+1` |
| Targeting | PIN 2 | `Left Alt+2` |
| Targeting | PIN 3 | `Left Alt+3` |
| Targeting | LOCK PIN 1 | `1` |
| Targeting | LOCK PIN 2 | `2` |
| Targeting | LOCK PIN 3 | `3` |
| Targeting | CLEAR PINS | `0` |
| Targeting | PING (HOLD) | `Tab` |
| Targeting | EXIT REMOTE | `Y` |
| Targeting | PREV TURRET | `A` |
| Targeting | NEXT TURRET | `D` |
| Targeting | RECENTER (HOLD) | `C` |
| Targeting | GYRO | `E` |
| Targeting | MOUSE MODE | `Q` |
| Scanning | SCAN MODE | `V` |
| Scanning | PING HOLD | `Tab` |
| Scanning | SCAN HOLD | `Left mouse button` |
| Scanning | FOCUS - | `Mouse wheel down` |
| Scanning | FOCUS + | `Mouse wheel up` |
| Scanning | PREV CONTACT | `Right Ctrl+Up Arrow` |
| Scanning | NEXT CONTACT | `Right Ctrl+Down Arrow` |
| Scanning | PREV CONTACT PAGE | `Right Ctrl+Left Arrow` |
| Scanning | NEXT CONTACT PAGE | `Right Ctrl+Right Arrow` |
| Scanning | PREV SCAN PAGE | `Up Arrow` |
| Scanning | NEXT SCAN PAGE | `Down Arrow` |
| Scanning | PREV TAB | `Left Arrow` |
| Scanning | NEXT TAB | `Right Arrow` |
| Mining | INDUSTRIAL MODE | `M` |
| Mining | FRACTURE / EXTRACT | `Left Alt+Left mouse button` |
| Mining | LASER ON / OFF | `Left mouse button` |
| Mining | CONSUMABLE 1 | `Left Alt+1` |
| Mining | CONSUMABLE 2 | `Left Alt+2` |
| Mining | CONSUMABLE 3 | `Left Alt+3` |
| Mining | PERMANENT MOD | `Left Alt+4` |
| Mining | PING HOLD | `Tab` |

| Symptom | Check |
| --- | --- |
| The PC browser cannot open the panel | Check **Enable web services**, the server status, and the configured port. If a different application uses that port, use **Find available port** and copy the new URL. |
| It works on the PC only | Check the LAN address, the Private-network firewall rule, and whether guest Wi-Fi isolates devices. |
| The panel displays but buttons do nothing | Check **Interactive**, activate the profile, and verify the button’s binding and mapped action. |

Keep the server on a trusted LAN. GEX serves the panels over HTTP without a sign-in or PIN. [Firewall setup and manual rule](web_overlay_user_guide.md#allow-http-through-windows-firewall) · [Web overlay troubleshooting](web_overlay_user_guide.md#troubleshooting)

### Load and try the Overlay Demo profile { #loopback-demo-profile }

The standalone **Overlay Demo** profile brings together a button panel, control galleries, and sample cockpits. You can try it on the Windows PC running GEX or from a browser elsewhere on your local network. The controls use GEX’s built-in **Loopback** device, so the demo works without a game, physical controller, or virtual joystick driver.  The demo showcases how to wire audio cues to the interactions - all files are included.

#### Find the examples folder { #find-the-examples-folder }

Choose **Actions → Open Examples Folder…** in GEX. This opens the profile copy in File Explorer if it exists, or the bundled copy otherwise.

- **Profile copy.** Setup creates the profile folder if needed and copies the examples into it. In GEX, choose **Actions → Open GremlinEx Folder…** and open `examples`. The default path is `%USERPROFILE%\Joystick Gremlin Ex\examples`. If Setup found edited examples, check for **Bundled examples** or a numbered **Bundled examples** folder inside `examples`.
- **Installed copy.** Search Windows Start for **GremlinEx Examples**. If your installer predates that shortcut, open the folder containing `gremlinEx.exe` and browse to `_internal\examples`.
- **Portable ZIP.** Open `_internal\examples` in the extracted folder containing `gremlinEx.exe`. If your build has neither copy, get the files from the repository. [GremlinEx examples](https://github.com/muchimi/JoystickGremlinEx/tree/develop/examples)

#### Load the profile and open Demo Home { #load-the-profile-and-open-demo-home }

1. Open **Overlay Demo Profile** from the [examples folder](#find-the-examples-folder). If you plan to edit the bundled copy, first copy the entire folder to a writable location. Keep **Overlay Demo.xml**, **Overlay Demo.json**, and the **artwork** folder together.
2. In GEX, choose **File → Load Profile** and open **Overlay Demo.xml**. In **Options → Modules**, make sure **Overlay** and **Loopback** are enabled. In **Options → Overlay/Web**, turn on **Enable web services**.
3. Activate the profile. Open **Overlay/Web**, select **Demo Home** under **Web**, and click **Open in browser** beside **LAN URL**.

![Demo Home with links to Button Panel, the control galleries, and the bundled cockpit and telemetry panels](assets/loopback-demo-demo-home.png)

#### Try the controls { #try-the-controls }

If **Cockpit Hardware Gallery** is missing from **Demo Home**, open **Bundled examples → Overlay Demo Profile → Overlay Demo.xml** in the examples folder. Setup may have kept an older profile alongside the new copy.

| From Demo Home | What to try |
| --- | --- |
| **Button Panel** | Tap the **Lights** key and listen for its press and release sounds on the GEX PC. The key grid uses artwork from the Star Citizen `SC_SD` Companion page. |
| **Switch Gallery** and **Knob Gallery** | Try latching and spring-return switches. Drag or scroll an encoder and listen for the rollover tick at each detent. |
| **Cockpit Hardware Gallery** | Hold **Lamp Test** to light the 5 × 3 annunciator bank. Release it and try the metal and capped toggles. Watch **Gear** stay in position and **ATC** return to center. |
| **Display Gallery** | Move the shared fader to update the gauge, heading tape, and history. Open **Output mappings…** on **Count +** to see separate containers for the counter’s Loopback output and its click sound. |
| **A320 Gear and Exterior Lights** | Select **DOWN** to light the three green triangles, or hold **Lamp Test** to light all six lamps. |
| **Star Citizen Telemetry** or **Star Citizen Flight Operations** | Double-tap **2× Open** on the **Eject** guard. An Edge TTS action on the GEX PC announces “Warning, button guard is removed.” Tap **Close** once to lower the guard. |

Use **Demo home** at the bottom of each panel to return. The simulator panels use sample inputs in this profile. The **Hardware Monitor** FPS counter and history graph show live frame-rate data when available. [Widget gallery previews](overlay_widget_showcase.md#standalone-loopback-demo-profile)

#### Open the demo on a phone or tablet { #open-the-demo-on-a-phone-or-tablet }

1. On the GEX PC, select **Demo Home** in **Overlay/Web** and copy its **LAN URL**.
2. Connect the phone or tablet to the same local network. Open the full URL in its browser and tap **Button Panel** or another panel.
3. If the page opens on the GEX PC but the other device cannot reach it, check that both can communicate on the LAN and run **Firewall Setup…** in **Options → Overlay/Web**. If the page loads but touches do nothing, check that the profile is active and the page has **Interactive** enabled. [Windows Firewall setup](web_overlay_user_guide.md#allow-http-through-windows-firewall)

#### Wire a demo key to a game input { #wire-a-demo-key-to-a-game-input }

The **Lights** key already sends press and release events to a named **Loopback** button. That button runs the demo’s **Play Sound/TTS** actions. You can add a game output to the same input and keep the click feedback.

1. Stop the demo profile. In **Overlay/Web**, select **Button Panel** and click the **Lights** key in the designer. Open **Output mappings…**, expand its **Virtual Remap** action, and note the Loopback button name beginning with **Button Panel · Lights**.
2. In the **Loopback** tab, select that named button in **Default** mode. Add a **Basic** container with a **Virtual Remap** action. Choose your Maestro or vJoy output device and an unused virtual button. Use **Hold** to send the press and release through to the game. [Virtual Remap setup](actions/map_to_virtual_user_guide.md#create-your-first-mapping)
3. Save and activate the profile. Verify the virtual button presses and releases in GEX’s **Input Viewer**. Then assign it to the desired command in the game’s controls and test the **Lights** key in your browser. [Loopback mapping guide](devices/loopback_device_user_guide.md#write-to-a-loopback-input)

### Import the Star Citizen button panel into a profile { #try-the-star-citizen-example }

The **Star Citizen Telemetry** page shows landing gear, wings, engines, flight readiness, main power, lights, and shields. The lights follow what the game reports. The buttons send commands through GremlinEx. In this walkthrough, the **master PC** runs both Star Citizen and GremlinEx and serves the page to your phone or tablet.

Add `starcitizen/StarCitizen.py` to your profile. The plugin adds both cockpit layouts and their companion pages using the LIVE build’s stock keyboard and mouse bindings. Activate the profile, open **Star Citizen Flight Operations** on a phone or tablet, and keep the game in the foreground for mouse-based controls.

#### 1. Enable the modules on the master PC { #1-enable-the-modules-on-the-master-pc }

1. In **Options → Modules**, enable **Overlay** and **Star Citizen**. In **Options → Overlay/Web**, turn on **Enable web services**.
2. Enable **Game Telemetry** in Star Citizen and save the game passphrase in the plugin’s **Telemetry Configuration**.
3. Enter a ship’s pilot seat. Open GremlinEx and check the **Star Citizen** settings in the **Plugins** tab. A connected status and a vehicle name confirm that telemetry is arriving. A read-only telemetry connection is enough for the demo's lights and keyboard shortcuts. The demo uses the built-in game telemetry and requires no OSC setup. [Star Citizen telemetry setup](devices/star_citizen_user_guide.md#enable-telemetry-in-star-citizen-50)

![Options dialog on Overlay/Web showing Enable web services, the web server port, Host IP, LAN URL, and the design-mode setting.](assets/gex-options-overlay.png)

#### 2. Import the demo into your existing profile { #2-import-the-demo-into-your-existing-profile }

1. Open your Star Citizen profile and deactivate it. Import adds pages to the existing layout by default. To swap out the entire layout, select **Replace existing pages** in the import dialog.
2. Open **Overlay/Web** and click the yellow **Import Overlay/Web** folder icon next to **New Page**. Select **SC Ex Example.gexoverlay** from the [examples folder](#find-the-examples-folder).
3. Review and confirm the import. The demo's indicators use game telemetry and its buttons use keyboard shortcuts, so the supplied package has no physical devices or named states to match. Select the **Star Citizen Telemetry** page and save the profile.

![Overlay/Web page list with Web selected. Callouts mark New Page, Import, Export, and Delete.](assets/overlay-editor-page-controls.png)

#### 3. Check the buttons against your mappings { #3-check-the-buttons-against-your-mappings }

Click empty space to open **Canvas** settings. Confirm the page uses **Web** mode and **Interactive** is enabled. The demo targets `StarCitizen.exe` for keyboard output. Check **Keyboard target** if the browser and game are on the same PC or if you use a different executable.

The following keys are stored in the package. Compare them with your Star Citizen keyboard bindings. Select a button in the designer, open **Output mappings…**, and edit **Map to Keyboard/Mouse Ex** if your game uses a different shortcut. The indicators keep their telemetry bindings when you change a button.

| Demo button | Packaged shortcut |
| --- | --- |
| Toggle gear | `N` |
| Toggle wings | `Left Alt+K` |
| Toggle engines | `I` |
| Set flight ready | `Right Alt+R` |
| Toggle power | `U` |
| Toggle lights | `L` |
| Toggle shields | `O` |
| Eject | `Right Alt+Y` |

The red **Eject** button starts with its guard closed on both Star Citizen panels. Double-tap **2× Open** on the guard, then press **Eject** separately. Tap **Close** once to lower the guard. To change its shortcut, open **Output mappings…**, select the **Pressed** tab, and edit **Map to Keyboard/Mouse Ex**. The standalone Overlay Demo profile uses a local Loopback button for the same interaction.

If you already have a working game binding on a Maestro or vJoy button, add a **Virtual Remap** action under **Output mappings…** and select that button. To reuse a GremlinEx action, copy its container directly into **Output mappings…** or use a named **Loopback** button to share a single mapping with a hardware switch. If the game advertises the gear command, you can bind it through **Configure game commands…** on the Star Citizen plugin. Save after making changes. [Loopback guide](devices/loopback_device_user_guide.md#write-to-a-loopback-input) · [Send a command to Star Citizen](devices/star_citizen_user_guide.md#send-a-command-to-the-game)

#### 4. Allow the Web port through the master PC's firewall { #4-allow-the-web-port-through-the-master-pcs-firewall }

Open **Options → Overlay/Web** on the master PC and click **Firewall Setup…** next to **Web server port**. A fresh installation uses TCP `9100`. Approve Windows elevation if prompted and wait for GremlinEx to confirm an inbound rule. The rule applies to the GremlinEx executable on the Windows **Private** network profile and allows connections from the local subnet. The default Setup option checks this rule at installation.

All Web pages share the configured HTTP port. If you change **Web server port**, copy the updated **LAN URL** and check the firewall rule for the TCP port shown in that URL. For manual configuration or HTTP fallback mode, see [Allow HTTP through Windows Firewall](web_overlay_user_guide.md#allow-http-through-windows-firewall).

#### 5. Open the panel on a phone or tablet { #5-open-the-panel-on-a-phone-or-tablet }

1. In the designer, click **Open in browser** beside **LAN URL** to preview the page on the master PC. For normal use, activate your Star Citizen profile. The Web server offers its page chooser even when no overlay is visible. To keep the server available with the profile stopped, enable **Keep web server running in design mode** under **Options → Overlay/Web**.
2. On **Star Citizen Telemetry**, use the copy button beside **LAN URL**. **Options → Overlay/Web** also shows **Host IP** and a copyable URL. If the master PC has several addresses, choose the one on the same LAN as your mobile device.
3. Connect the phone or tablet to that LAN and open the copied `http://` address in its browser. The `?page=` portion opens the demo directly. If you see the chooser, select **Star Citizen Telemetry**.
4. With the profile running and your character seated in a ship, try a control such as **Toggle lights**. Check the game response and the corresponding LED. If the LEDs update but the button does nothing, check **Interactive**, the keyboard target, and that button's shortcut or virtual mapping. If the page opens on the master but the phone cannot reach it, check the Private firewall rule and that the Wi-Fi allows devices to reach each other.

### Star Citizen Flight Operations demo { #star-citizen-flight-operations-demo }

The Star Citizen plugin adds **Star Citizen Flight Operations** when you add it to the profile. Open the page from the plugin settings or the Web Services index. The bundled controls target `StarCitizen.exe`.

![Flight Operations panel showing example Star Citizen telemetry](assets/sc_flight_operations.png)

The vehicle and master-mode displays and the VTOL, gear, lights, power, flight-ready, engines, wings, and shield indicators follow Star Citizen telemetry. The gear and wing backlights are amber while deploying or retracting, green when deployed, and off when retracted. The ATC, night-vision, and door lights show a button press. Enable the game's telemetry using the [Star Citizen setup guide](devices/star_citizen_user_guide.md#enable-telemetry-in-star-citizen-50).

| Panel control | Keyboard output from the scanned LIVE defaults |
| --- | --- |
| Call ATC / Cargo ATC | `Left Alt+N` / `Right Alt+N` |
| VTOL / Landing gear | `K` / `N` |
| Lights / Night vision (LAMP) | `L` / `Right Alt+L` |
| Main power / Flight ready | `U` / `Right Alt+R` |
| Engines / Wings / Shields | `I` / `Left Alt+K` / `O` |
| Power knob, outer ring | Clockwise `F7`, counterclockwise `Left Alt+F7` |
| Power knob, inner ring | Clockwise `F6`, counterclockwise `Left Alt+F6` |
| Power knob, center push | `F8` resets power allocation |

The LIVE build leaves the **shield-face** and **door** actions unbound. In Star Citizen’s **Options → Keybindings → Advanced Controls Customization**, assign the following shortcuts, or edit the corresponding button in GremlinEx to match your existing game binding. The demo uses **Right Shift** for all of these shortcuts. [RSI keybinding setup](https://support.robertsspaceindustries.com/hc/en-us/articles/360000134267-Set-up-keybindings-for-your-peripherals)

| Keys with Right Shift | Game action |
| --- | --- |
| `1`, `2`, `3`, `4` | Raise forward shield, raise left shield, reset shield levels, raise right shield |
| `5`, `6`, `7` | Raise upper shield, raise rear shield, raise lower shield |
| `O`, `C`, `K`, `U` | Open all doors, close all doors, lock all doors, unlock all doors |

Night vision uses the cockpit's LAMP light amplification on supported ships. [RSI LAMP release notes](https://robertsspaceindustries.com/comm-link/Patch-Notes/20969-Star-Citizen-Alpha-46)

#### Power Allocation page { #power-allocation-page }

Tap **Power Allocation** in the tabs along the bottom of the panel. Tap **Flight Operations** to return. The page has separate increase and decrease buttons for each system and a **Reset allocation** button.

![Power Allocation page showing example system telemetry](assets/sc_power_allocation.png)

| System | Decrease | Increase |
| --- | --- | --- |
| Engines | `Left Alt+F6` | `F6` |
| Weapons | `Left Alt+F5` | `F5` |
| Shields | `Left Alt+F7` | `F7` |

**Reset allocation** sends `F8`. For coolers, life support, and quantum drive, use the ship’s Power MFD. The scanned LIVE build has no direct allocation bindings for those three systems, so their button pairs are left unbound. The status lamps show system state from telemetry. The ship MFD shows the allocation amounts. [RSI ship MFD guide](https://support.robertsspaceindustries.com/hc/en-us/articles/360020925254-How-to-Land-Your-Ship)

#### Flight Control, Targeting, Scanning, and Mining { #flight-control-targeting-scanning-and-mining }

Use the bottom tabs to switch directly between all six pages.

- **Flight Control** has speed and acceleration limit faders, NAV and SCM selection, quantum mode and engagement, space brake, and flight assists. [Preview](assets/sc_flight_control.png)
- **Targeting** has weapon presets, aim and gimbal modes, missile selection and salvo size, target cycling, subtargets, numbered pins, and remote turret controls with a speed limiter fader. [Preview](assets/sc_targeting.png)
- **Scanning** has scan mode, ping, active scan, focus, and navigation through contacts, pages, and tabs. [Compare the live Scan panel](assets/sc_panel_scanning.png)
- **Mining** has mining mode, fracture/extraction selection, laser on/off and power, consumables, and survey ping. [Preview](assets/sc_mining.png)

The demo faders default to the Maestro output **gex-2**. In the overlay package’s import review, confirm **gex-2** or select your own virtual output. Drag up to increase the axis value and down to decrease it.

| Page | Fader | Default on gex-2 | Game action ID |
| --- | --- | --- | --- |
| Flight Control | Speed limit | X | `v_ifcs_speed_limiter_abs` |
| Flight Control | Acceleration limit | Y | `v_accel_range_abs` |
| Targeting | Turret speed limit | Z | `turret_limiter_abs` |
| Mining | Laser power | Rx | `v_mining_throttle` |

**Use your existing Star Citizen axis mappings**

1. In Star Citizen, open **Options → Keybindings → Advanced Controls Customization** and select **Joystick/HOTAS**. Note the joystick and axis already assigned to each action you want to control. Use GremlinEx’s **Input Viewer** to identify the matching virtual device and axis if the joystick is listed by number. [RSI keybinding setup](https://support.robertsspaceindustries.com/hc/en-us/articles/360000134267-Set-up-keybindings-for-your-peripherals)
2. In GremlinEx, open the **Overlay/Web** designer, select the page, and click the fader itself. Open **Output mappings…** and add or edit **Virtual Remap**. Choose the device and the axis assigned in the game. Use **Reverse Axis** if the axis moves in the opposite direction. Repeat for each fader and save the profile.
3. Open the interactive web panel and drag each fader to test it. For an action you haven’t mapped yet, select it in Star Citizen’s **Joystick/HOTAS** binding editor and move the web fader while the game is listening for an axis.

Buttons with amber dots use the custom shortcuts below. Assign the listed shortcut to the corresponding in-game action, or edit the demo button to send your existing shortcut. Hold buttons marked **HOLD** for the game’s hold action. The table shows the key to press with **Right Ctrl**.

| Page | Button | Key with Right Ctrl | Game action ID |
| --- | --- | --- | --- |
| Flight Control | Speed limiter | F1 | `v_ifcs_speed_limiter_toggle` |
| Flight Control | NAV mode | F2 | `v_master_mode_set_nav` |
| Flight Control | SCM mode | F3 | `v_master_mode_set_scm` |
| Flight Control | Quantum mode | F4 | `v_toggle_quantum_mode` |
| Flight Control | Engage quantum | F5 | `v_toggle_qdrive_engagement` |
| Flight Control | G-Safe | F6 | `v_ifcs_toggle_gforce_safety` |
| Flight Control | Proximity | F7 | `v_ifcs_proximity_assist_toggle` |
| Flight Control | ESP | F8 | `v_ifcs_toggle_esp` |
| Flight Control | Gravity comp | F9 | `v_ifcs_gravity_compensation_toggle` |
| Flight Control | Wind comp | F10 | `v_ifcs_wind_compensation_toggle` |
| Flight Control | Stability | F11 | `v_ifcs_stability_toggle` |
| Targeting | Previous preset | F12 | `v_weapon_preset_prev` |
| Targeting | Next preset | C | `v_weapon_preset_next` |
| Targeting | Missile mode | D | `v_toggle_missile_mode` |
| Targeting | Next missile | E | `v_weapon_cycle_missile_fwd` |
| Targeting | Salvo minus | F | `v_weapon_decrease_max_missiles` |
| Targeting | Previous subtarget | G | `v_target_cycle_subitem_back` |
| Targeting | Next pin | H | `v_target_cycle_pinned_fwd` |
| Targeting | Enter remote turret | I | `v_enter_remote_turret_1` |
| Targeting | Turret speed limiter | J | `turret_limiter_toggle` |
| Scanning | Open scanning MFD | L | `v_mfd_select_view_scanning_short` |
| Scanning | Scan | M | `v_scanning_trigger_scan` |
| Scanning | Focus minus | N | `v_dec_scan_focus_level` |
| Scanning | Focus plus | Q | `v_inc_scan_focus_level` |
| Mining | Mining mode | R | `v_toggle_mining_mode` |
| Mining | Fracture / extract | S | `v_toggle_mining_laser_type` |
| Mining | Laser on / off | V | `v_toggle_mining_laser_fire` |

### A320 Gear and Exterior Lights demo { #a320-gear-and-exterior-lights-demo }

The A320 demo pairs a landing gear lever and three gear indicators with eight exterior light switches on recessed cockpit backplates. This screenshot shows **Lamp Test** active, with all three red **UNLK** lamps and all three green downlock triangles illuminated.

![A320 Web panel showing all six gear lamps lit during Lamp Test, with the exterior light switches on the right](assets/a320-gear-and-exterior-lights.png)

The local lamp test uses the demo’s Python backing module. [Download the demo and follow the setup steps](overlay_widget_showcase.md#a320-gear-and-exterior-lights)

### Map a button to the landing gear { #map-a-button-to-the-landing-gear }

1. Select a button and add **Map to SimConnect**. Select **SimVar**, then **Block**.
2. In **Selected command**, type and select `GEAR_TOGGLE`.
3. Set **Output mode** to **Trigger** and **Trigger Mode** to **Trigger Only**. Enable **Trigger on press** and clear **Trigger on release** so each press sends one toggle.
4. Connect to MSFS with the profile stopped, then click **Test Command** once. This sends a live command to the selected aircraft. Check the gear handle or indicator in a situation where the aircraft allows gear movement.
5. Save and activate the profile. Press the physical button and confirm that each press toggles the gear once. Clear any duplicate MSFS binding for that button if both GEX and the simulator are handling it.

Use **Value** for a command that expects a specific number, such as a set event that accepts `0` for off and `1` for on. Check the selected command’s description and the aircraft documentation for the supported values.

### Map a throttle axis { #map-a-throttle-axis }

1. Select the physical throttle axis and add **Map to SimConnect**. Choose **SimVar → Block** and select `AXIS_THROTTLE1_SET` for engine 1 on an aircraft that responds to the standard event.
2. Choose **Ranged**. GEX maps the normalized input range of `−1…+1` to the command’s output range. The catalogue lists `−16383…+16383` for this event. Check the displayed output range and use the inversion control if the throttle moves backward.
3. With the profile stopped and MSFS connected, move the lever to a safe position and click **Test Command** to send the current axis value once. Save and activate the profile, then check both ends of the lever’s travel. Clear any overlapping throttle assignment in MSFS if the cockpit lever jumps or fights the GEX mapping.

![Map to SimConnect axis example showing Selected command, Ranged output, inversion, and input and output ranges.](assets/action_map_to_simconnect.png)

If the lever needs separate commands at detents, see [Gated Axis gate-crossing actions](actions/gated_axis_user_guide.md#configure-gate-crossing-actions) and [ranged scaling](actions/gated_axis_user_guide.md#ranged-scaling).

Aircraft can respond to different events for the same control. If the standard event has no effect, use the event or calculator expression documented for that aircraft.

### Fenix A320 series FCU demo { #fenix-a320-series-fcu-demo }

The **Fenix A320 FCU** Web overlay in the local **msfs** profile uses named Loopback buttons and Map to SimConnect calculator actions in the **FENIX A320** mode. Load the Fenix aircraft, activate that profile and mode, then select **Fenix A320 FCU** under **Overlay** and choose **Open in browser**. The profile publishes the Fenix display values and annunciators under `/msfs/custom/fenix-fcu/`.

![Fenix FCU and captain barometric controls with sample telemetry](assets/fenix_a320_fcu_overlay.png)

Drag a knob’s rim or scroll over it to change its setting. Right-click a knob to pull it. On a touchscreen, hold **PUSH** or **PULL** on the cap. The altitude outer selector sets **100** or **1000** ft steps. Select **inHg** or **hPa** using the labeled buttons above the captain’s barometric knob or the outer ring. Push the barometric knob for the local reference and pull for **STD**. The button lights and display windows reflect simulator data. [Fenix autopilot presets](https://hubhop.mobiflight.com/aircraft/msfs/fenixsim/a320/autopilot/) · [Fenix EFIS presets](https://hubhop.mobiflight.com/aircraft/msfs/fenixsim/a320/efis/)

The [Fenix A320 FCU overlay package](https://raw.githubusercontent.com/muchimi/JoystickGremlinEx/develop/examples/msfs/Fenix%20A320%20FCU.gexoverlay) contains the layout. Its controls and readouts use the matching Loopback mappings and custom telemetry points in the MSFS profile. The commands require the GremlinEx WASM bridge.

## Gauge designs { #gauges }

### Build a CPU usage gauge { #build-a-cpu-usage-gauge }

1. In **Face and artwork**, set **Widget name** to `CPU Gauge`, **Dial caption** to `CPU`, and **Units** to `%`. Leave the artwork rows empty for the built-in face and bezel.
2. In **Tick marks**, set **Scale start** to `0` and **Scale end** to `100`. Set **First tick angle** to `-135°`, **Last tick angle** to `135°`, **Major divisions** to `5`, and **Minor ticks per division** to `3`. The dial has major marks at 0, 20, 40, 60, 80, and 100.
3. On **Needles**, select the first needle and open **Input and calibration**.
4. Set the needle’s **Input minimum** and **Input maximum** to `0` and `100`. Set **Angle at minimum** and **Angle at maximum** to `-135°` and `135°`. Under **Appearance**, leave both anchor coordinates at `50%` for a centered pivot.
5. Set **Fixed or fallback value** to `35` to check the needle position. Enable **Preview live inputs** to switch the preview to live readings where available. Use a fallback such as `0` if you want a missing reading to park the needle at the low end. Add the gauge, select it on the canvas, and open **Input Bindings…**. Select the first needle, choose **Game telemetry**, select **CPU utilization** from **Hardware monitoring** at `/hardware/cpu/utilization`, and set **Argument** to `1`.

Choose **Polling → Interval** in the selected gauge’s inspector to change how often it reads its inputs. The default is **500 ms**. The telemetry source still determines when fresh data is available. For a complete panel using several of these instruments, try the [Hardware Monitor example](https://raw.githubusercontent.com/muchimi/JoystickGremlinEx/develop/examples/Hardware%20Monitor.gexoverlay).

### Build a rectangular gauge { #build-a-rectangular-gauge }

1. In **Face and artwork**, set **Gauge layout** to **Rectangular — horizontal** or **Rectangular — vertical**. The preview and widget dimensions switch to match.
2. In **Tick marks**, set **Scale start** and **Scale end** to `0` and `100`. Set **Travel start** and **Travel end** to `10%` and `90%`. The first and last ticks and the needle endpoints share these positions. Travel is measured from the left edge on a horizontal gauge and from the bottom edge on a vertical gauge. Swap the travel values to reverse the scale.
3. In **Needles → Input and calibration**, set **Input minimum** to `0`, and **Input maximum** to `100`. Try **Fixed or fallback value** at `0`, `50`, and `100` to see the bar move across the scale.
4. Under **Appearance**, set **Bar length** and **Bar thickness** to size the marker. **Bar center Y** shifts a horizontal gauge's marker up or down. **Bar center X** shifts a vertical gauge's marker left or right. These percentages are measured from the top and left edges, respectively. Use these controls to offset multiple needles or align them with custom artwork.
5. Add the gauge and choose the live input for each needle under **Input Bindings…**. You can use the built-in marks or supply a PNG or SVG **Tick mark plate** and use the travel endpoints to line the bars up with its scale.

### Fuel gauge with an off-center needle { #fuel-gauge-with-an-off-center-needle }

This fuel gauge puts the pivot near the bottom so the needle sweeps from **E** on the left to **F** on the right. Use a square gauge and a single needle. In **Needles → Appearance**, select **Pointer**. Enter the settings below in **Input and calibration**. Set the source to **Fixed value** in **Input Bindings…** after adding the gauge.

![Fuel gauge in the Needles tab, with callouts for the off-center anchor coordinates, sweep angles, and the resulting preview at half full](assets/gauge-editor-fuel.png)

1. **Anchor X** and **Anchor Y** place the pivot near the bottom of the gauge.
2. **Angle at minimum** and **Angle at maximum** set the sweep from empty to full.
3. The preview shows the needle at half full, pointing up from the lower pivot.

| Setting | Value |
| --- | --- |
| **Anchor X** and **Anchor Y** | `50%` and `80%` |
| **Needle length** and **Needle width** | `95%` and `5` |
| **Input minimum** and **Input maximum** | `0` and `100` |
| **Angle at minimum** and **Angle at maximum** | `-50°` and `50°` |
| **Fixed or fallback value** | `50` |
| **Repeat around the dial** | Off |

Generated ticks always use the center of the gauge. To align the marks with an off-center needle, save the following as `fuel-ticks.svg` and select it as the **Tick mark plate** in **Face and artwork**. The plate uses the same pivot as the needle at (100, 160) in a 200 × 200 image.

```svg
<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 200 200">
  <g transform="translate(100 160)" stroke="#e9eef2" stroke-width="2">
    <path d="M0 -88V-96" transform="rotate(-50)"/>
    <path d="M0 -91V-96" transform="rotate(-25)"/>
    <path d="M0 -88V-96"/>
    <path d="M0 -91V-96" transform="rotate(25)"/>
    <path d="M0 -88V-96" transform="rotate(50)"/>
  </g>
  <g fill="#e9eef2" font-family="sans-serif" font-size="12" text-anchor="middle">
    <text x="27" y="90">E</text>
    <text x="100" y="58">½</text>
    <text x="173" y="90">F</text>
  </g>
</svg>
```

Set **Fixed or fallback value** to `0`, `50`, and `100` in turn to check that the needle points to empty, half, and full. Then choose the live input source and match the needle’s input range to the units it supplies.

For a different mounting edge, use the corresponding anchors and angles below. Rotate the tick artwork by the listed amount around the **center of the plate** (100, 100), and keep the label text upright at its new positions. The anchors are inset to leave room for the pivot and needle tail.

| Pivot near | Anchor X | Anchor Y | Angle at minimum | Angle at maximum | Plate rotation |
| --- | ---: | ---: | ---: | ---: | ---: |
| Bottom | 50% | 80% | −50° | 50° | 0° |
| Left | 20% | 50% | 40° | 140° | 90° |
| Right | 80% | 50% | −140° | −40° | −90° |
| Top | 50% | 20% | 130° | 230° | 180° |

### Dual-tank aviation fuel gauge { #dual-tank-aviation-fuel-gauge }

Choose **Dual-tank aviation fuel gauge** and click **Load example**. Two needles sweep from **E** at the bottom to **F** at the top, each on its own side. The **Tick mark plate** holds the red, yellow, black, and green scales. The **Cover panels** image places the vertically lettered **LEFT** and **RIGHT** half-circle plates above the needle pivots.

![Dual-tank aviation fuel gauge with mirrored colored scales, two needles, and vertical LEFT and RIGHT cover panels](assets/gauge-dual-tank-fuel.png)

| Needle | OSC input | Pivot | Empty → full |
| --- | --- | --- | --- |
| Left tank | `/gauge/fuel/left` | X `42%`, Y `50%` | `-145°` to `-35°` |
| Right tank | `/gauge/fuel/right` | X `58%`, Y `50%` | `145°` to `35°` |

Both inputs use the first OSC argument and expect a percentage from 0 to 100. The example previews the left tank at 78% and the right tank at 24%. To test the wiring, enable **Preview live inputs** and change one address value at a time. Only its corresponding needle should move. The color bands illustrate the design and can be edited in the SVG tick plate to match your input ranges.

## Scripting and plugins { #scripting-and-plugins }

### Run the two-page demo { #run-the-two-page-demo }

1. Download the [Overlay Module Demo package](https://raw.githubusercontent.com/muchimi/JoystickGremlinEx/develop/examples/Overlay%20Module%20Demo.gexoverlay) and the [backing Python file](https://raw.githubusercontent.com/muchimi/JoystickGremlinEx/develop/examples/overlay_module_demo.py). Both are also in the repository’s `examples` directory.
2. With a demo profile stopped, use the yellow **Import Overlay/Web** folder button and select the package. Leave **Replace existing pages** unchecked to add the two Web pages.
3. Select **Module Demo**. Click empty space to open the **Canvas** inspector, then select `overlay_module_demo.py` under **Python module → Choose…**. Assign it to **Module Demo** only and save the profile.
4. Activate the profile. Open **Module Demo** with **Open in browser** or copy its **LAN URL** to another device. The demo pages are already configured as **Interactive**.
5. Click **Cycle preset** to change the gauge’s input range, dial markings, and history value. **Show alert** toggles the LED and message; **Reset demo** restores the starting preset and counter. **Open details** and **Back to demo** use links assigned by the module. The Details page also shows host CPU usage when that telemetry is available.

The dial, history, indicator, and counter use values generated by the demo itself. Controller button 3 provides an optional shortcut for cycling the preset.

### Change a live label from a Web button { #change-a-live-label-from-a-web-button }

Create an **Interactive** Web page with a **Button** named `Switch status` and a **Label** named `Status`. Set each widget’s **Geometry → Name** to those values. The button can keep its binding unassigned. Save the following file and assign it to the page.

```python
from gremlin.overlay_api import on_start, on_widget_click

enabled = False


def refresh(ctx):
    ctx.page.widget("Status").update(
        label="Enabled" if enabled else "Standby",
        style={"font_color": "#64e0cb" if enabled else "#a5b6c7"},
    )


@on_start
def start(ctx):
    refresh(ctx)


@on_widget_click("Switch status")
def switch_status(ctx):
    global enabled
    enabled = not enabled
    refresh(ctx)
```

Activate the profile, open the page in a browser, and click the button. The handler runs when the pointer is released over the same button. Cancelling the gesture or releasing outside it leaves the label alone.

### Feed a History widget from telemetry { #example-feed-a-history-widget-from-telemetry }

Add a **History** widget. Open **Input Bindings…**, select the widget’s data input, and choose **Custom module** and enter `cpu` as its **Published value**. Add a **Label** named `CPU Warning`. The telemetry callback below feeds the History widget and shows the warning label when CPU usage reaches 85%.

```python
from gremlin.overlay_api import on_input, on_start, on_telemetry


@on_start
def start(ctx):
    ctx.page.widget("CPU Warning").hide()


@on_telemetry("/hardware/cpu/utilization")
def cpu_changed(ctx, utilization):
    ctx.publish("cpu", utilization)
    ctx.page.widget("CPU Warning").update(
        label="High CPU usage",
        visible=utilization >= 85,
        style={"font_color": "#ffc37b"},
    )


@on_input(input_type="JoystickButton", identifier=3)
def acknowledge(ctx, event):
    if event.is_pressed:
        ctx.page.widget("CPU Warning").hide()
```

The next high reading can show the warning again. Add `device_guid="..."` to **on_input** to match one controller. The History widget uses its own **Polling → Interval** to sample the latest published value.

Other consumers include a **Custom Gauge** needle, a compatible widget binding, and a **Counter** row with **Stat → Custom module**. Several widgets on the same page can read the same published value. A module can update widgets on another page through its handles, while `ctx.publish()` feeds the page that owns the module.

### Link two Web pages { #example-link-two-web-pages }

Create **Overview** and **Details** as Web pages and enable **Interactive** on both. On **Overview**, create a button named `Open details`. On **Details**, create a button named `Back` and a label named `Heading`. Assign this module to **Overview**.

```python
from gremlin.overlay_api import on_start


@on_start
def set_up_links(ctx):
    ctx.page.widget("Open details").link_to("Details")
    details = ctx.find_page("Details")
    details.widget("Back").link_to("Overview")
    details.widget("Heading").update(label="Live details")
```

The script assigns the destinations at startup. Clicking either button opens its destination in the same browser. Only **Overview** needs a module assignment for this example.

### Build a thermometer with a fader and two rockers { #build-a-thermometer-with-a-fader-and-two-rockers }

Download the [Thermometer API Demo package](https://raw.githubusercontent.com/muchimi/JoystickGremlinEx/develop/examples/Thermometer%20API%20Demo.gexoverlay) and [thermometer_panel.py](https://raw.githubusercontent.com/muchimi/JoystickGremlinEx/develop/examples/thermometer_panel.py). Import the package, select **Thermometer**, and choose the Python file under **Canvas → Python module**. Activate the profile and use **Open in browser**. The example uses a simulated temperature and works without a sensor or virtual device.

![Thermometer Web panel showing the °C gauge and its fader, units rocker, display rocker, and reset button](assets/thermometer-demo-gauge.png)

#### Wire the controls { #wire-the-controls }

The decorators look up the control by its **Geometry → Name**. The input bindings in the table carry feedback from Python to the controls so their positions match the module’s state, including after **Reset**.

| Widget name | Control and callback | Feedback binding |
| --- | --- | --- |
| **Temperature Fader** | A horizontal **Fader** with `@on_widget_change("Temperature Fader")`. Dragging gives the handler a value from −1 at the left to +1 at the right. | In **Input Bindings…**, select the axis input and choose **Custom module** with published value `fader_position`. Set **Input minimum** to `-1` and **Input maximum** to `1`. |
| **Unit Rocker** | A horizontal **2-position Rocker** with `@on_widget_change("Unit Rocker")`. The left half sends `"off"` for Celsius and the right half sends `"on"` for Fahrenheit. | Set **Position 1** to **Custom module** value `use_celsius` and **Position 2** to `use_fahrenheit`. |
| **Display Rocker** | A horizontal **2-position Rocker** with `@on_widget_change("Display Rocker")`. The left half shows the gauge and the right half shows the number. | Set **Position 1** to **Custom module** value `show_gauge` and **Position 2** to `show_numeric`. |
| **Reset** | A **Button** with `@on_widget_click("Reset")`. It restores 25 °C and selects the gauge. | Leave the button’s normal binding unassigned. |

#### Update the readouts { #update-the-readouts }

In the **Custom Gauge** named **Temperature Gauge**, bind its needle to **Custom module** value `temperature`. In the **Counter** named **Numeric Temperature**, add a row with **Stat → Custom module** and published value `temperature_text`. Put both widgets in the same area on the canvas so the display rocker can switch between them.

Each callback updates one setting and calls `refresh(ctx)`. This excerpt shows the fader mapping and how the two readouts get their values. The full [sample module](https://github.com/muchimi/JoystickGremlinEx/blob/develop/examples/thermometer_panel.py) also publishes position feedback for the controls and updates the fader’s endpoint labels.

```python
from gremlin.overlay_api import on_start, on_widget_change

celsius = 25.0
fahrenheit = numeric_view = False


def refresh(ctx):
    value = celsius * 9 / 5 + 32 if fahrenheit else celsius
    unit = "°F" if fahrenheit else "°C"
    low, high = (32, 212) if fahrenheit else (0, 100)
    ctx.publish("temperature", value)
    ctx.publish("temperature_text", f"{value:.1f} {unit}")

    gauge = ctx.page.widget("Temperature Gauge")
    gauge.set_range(low, high)
    gauge.update(visible=not numeric_view, style={"gauge": {"units": unit}})
    ctx.page.widget("Numeric Temperature").update(visible=numeric_view)


@on_start
def start(ctx):
    refresh(ctx)


@on_widget_change("Temperature Fader")
def set_temperature(ctx, position):
    global celsius
    celsius = (position + 1) * 50
    refresh(ctx)


@on_widget_change("Unit Rocker")
def select_unit(ctx, position):
    global fahrenheit
    fahrenheit = position == "on"
    refresh(ctx)


@on_widget_change("Display Rocker")
def select_display(ctx, position):
    global numeric_view
    numeric_view = position == "on"
    refresh(ctx)
```

The module stores one temperature in Celsius. Switching units converts the displayed value and changes the gauge scale from 0–100 °C to 32–212 °F. Switching displays changes which readout is visible, so the reading follows the fader in either mode.

![Thermometer Web panel after dragging the fader and selecting °F and Numeric on the rockers](assets/thermometer-demo-numeric.png)

### Build a screenshot plugin { #screenshot-plugin }

ScreenSnapShot captures the focused window's client area with visible overlays and saves a PNG. **Take screenshot** and **Reveal screenshot folder** are bindings that call into the plugin. The plugin exposes **Screenshot started** when a capture begins and **Screenshot saved** after a successful write. The examples below are excerpts from the bundled source. [ScreenSnapShot.py](https://github.com/muchimi/JoystickGremlinEx/blob/develop/plugins/screenshot/ScreenSnapShot.py)

#### Build a settings panel { #build-a-settings-panel }

`ScreenshotPanel` derives from `pluginPanelWidget` and adds a GEX `QPathLineItem` and a **Reveal** button to `main_layout`. Leave **Save folder** blank to use `screenshots` in the current GEX profile folder. The field shows that location as a hint. **Browse** opens a Qt directory picker for choosing a custom folder.

```python
import logging
from pathlib import Path

from PySide6 import QtWidgets

from gremlin.config import Configuration
from gremlin.ui.ui_common import QDataPushButton, QPathLineItem, getHContainer
from gremlin.ui.user_plugin_management import pluginPanelWidget

syslog = logging.getLogger("system")


class ScreenshotPanel(pluginPanelWidget):
    def __init__(self):
        super().__init__("Settings")
        folder = Path(Configuration().data_path()) / "screenshots"
        try:
            folder.mkdir(parents=True, exist_ok=True)
        except OSError:
            syslog.warning("Could not create the default screenshot folder %s", folder, exc_info=True)
        self.default_path = str(folder)
        self.path_widget = QPathLineItem(
            header="Save folder",
            text="",
            dir_mode=True,
            button_label="Browse",
            callback_open=self._browse,
            empty_path=self.default_path,
        )
        reveal_button = QDataPushButton(
            "Reveal",
            tooltip="Open the screenshot folder in File Explorer",
            clicked=self.reveal_folder,
        )
        self.main_layout.addWidget(
            getHContainer(
                [(self.path_widget, 1), reveal_button],
                right_stretch=False,
                widget_only=True,
            )
        )

    @property
    def save_path(self):
        return self.path_widget.text().strip() or self.default_path

    def _browse(self, widget):
        folder = Path(self.save_path).expanduser()
        while not folder.is_dir() and folder != folder.parent:
            folder = folder.parent
        selected = QtWidgets.QFileDialog.getExistingDirectory(self, "Screenshot save folder", str(folder))
        if selected:
            widget.setText(selected)
```

The panel stores a custom folder in the per-instance `save-path` XML attribute. A missing or blank attribute leaves the field blank and uses the current profile's default folder. These methods belong to `ScreenshotPanel`.

```python
def to_xml(self):
    node = super().to_xml()
    custom_path = self.path_widget.text().strip()
    if custom_path:
        node.set("save-path", custom_path)
    return node


def from_xml(self, node, data=None, extra_data=None):
    super().from_xml(node, data, extra_data)
    self.path_widget.setText(node.get("save-path", ""))
```

#### Register the bindings and the mappable input { #register-the-bindings-and-the-mappable-input }

Each call to `registerTrigger()` supplies a name that appears under **Configure Triggers** and the callback to run on press. `registerInputItem()` makes **Screenshot started** and **Screenshot saved** available under **Map Plugin Inputs** in all modes.

```python
from collections import deque
from threading import Lock

from gremlin.ui.user_plugin_management import AbstractPluginModule
from gremlin.util import InvokeUiMethod


class ScreenSnapShot(AbstractPluginModule):
    name = "ScreenSnapShot"
    version = "1.1"
    START_TRIGGER = "Screenshot started"
    SAVED_TRIGGER = "Screenshot saved"

    def __init__(self, profile=None, *, instance_id=None):
        super().__init__(profile, instance_id=instance_id)

        self._capture_lock = Lock()
        self._captures = deque()
        self._worker_running = False
        self._panel = self.registerPanelWidget("Settings", ScreenshotPanel())

        self.registerTrigger(
            "Take screenshot",
            description="Save the focused window's game area, including visible overlays, as a PNG.",
            callback=self._take_screenshot,
        )

        self.registerTrigger(
            "Reveal screenshot folder",
            description="Open the configured screenshot folder in File Explorer.",
            callback=self._reveal_screenshot_folder,
        )

        self.registerInputItem(self.START_TRIGGER, description="Fires when a screenshot capture starts.")
        self.registerInputItem(self.SAVED_TRIGGER, description="Fires after a screenshot is saved.")

    def _reveal_screenshot_folder(self, _name):
        InvokeUiMethod(self._panel.reveal_folder)
        return True
```

The full module exports `plugin_class = ScreenSnapShot` so GEX can load it. The folder binding uses `InvokeUiMethod()` to run the same panel callback as the **Reveal** button on the UI thread.

#### Queue the capture and emit the output after saving { #queue-the-capture-and-emit-the-output-after-saving }

`_take_screenshot()` records the foreground window, save folder, and profile session when the binding fires. A `True` return means the worker accepted the request. The worker skips queued requests from earlier profile runs.

```python
def _take_screenshot(self, name):
    hwnd = foreground_window()
    if not hwnd:
        return False
    session = EventHandler().plugin_session
    with self._capture_lock:
        self._captures.append((hwnd, self._panel.save_path, session))
        if not self._worker_running:
            self._worker_running = True
            try:
                Thread(target=self._capture_pending, name="GEX screenshot", daemon=True).start()
            except Exception:
                self._worker_running = False
                self._captures.pop()
                raise
    return True
```

The worker schedules the start input before grabbing the window. It writes the PNG through `QtCore.QSaveFile`. After `commit()` succeeds, it schedules `InvokeUiMethod(self._screenshot_saved, session)`. The completion method checks the session again because the profile can stop or restart during the save.

```python
def _screenshot_saved(self, session):
    if session is EventHandler().plugin_session:
        self.triggerInputItem(self.SAVED_TRIGGER)
```

A capture or save failure is logged and leaves **Screenshot saved** inactive. This lets users map actions that should run only after a file is available.

#### Try it in GEX { #try-it-in-gex }

Open `screenshot_demo_profile.xml` from the bundled `plugins/screenshot` folder. Activate the profile, focus a window, and press **Print Screen**. The plugin saves a PNG in the GEX profile's `screenshots` folder, then says “screenshot saved” through local text-to-speech.

To set up ScreenSnapShot in another profile, follow these steps.

1. In the profile's **Plugins** tab, click **Add Plugin** and select `screenshot/ScreenSnapShot.py`. The installer puts the bundled plugin in `plugins/screenshot` beside the executable.
2. Set **Save folder**. Under **Configure Triggers**, select **Take screenshot**. Use **Select Keys** for a keyboard binding, or **Listen** to capture a joystick or gamepad button, a configured OSC trigger, or a configured MIDI input. To assign a device input manually, choose **Device** and **Input**, then click **Set Binding**. Optionally choose a mode. Click **OK** to apply the edits or **Cancel** to discard them.
3. Open **Map Plugin Inputs**, select **Screenshot saved**, and add a container and a **Play Sound/TTS** action. Enter a phrase such as “Screenshot saved” and set the action to run on the press so it plays once per saved image.
4. Activate the profile, focus the game, and use the binding. Keep the game focused until capture finishes. Check that the PNG appears in the save folder and that the mapped action runs.

For development, keep delivered plugins in the checkout's `plugins` folder. The portable build and installer put these plugins beside the executable. Put private plugins in `local_plugins` and use `sync_plugins.cmd` to copy them into the GEX profile folder. The script accepts an optional destination profile folder.

With OSC enabled and the profile active, another GEX plugin can invoke the bundled screenshot trigger using its default address.

```python
from gremlin.user_plugin import send_osc_trigger

send_osc_trigger("/plugin/screensnapshot/take-screenshot")
```

### Send an OSC trigger { #send-an-osc-trigger }

`gremlin.user_plugin.send_osc_trigger(address, duration_ms=125)` sends integer `1` to the local GEX OSC device and integer `0` after the specified duration. You can call it from a plugin callback, worker thread, web handler, or [Overlay/Web backing module](overlay_module_api.md#trigger-a-local-osc-mapping).

Use a literal OSC address that starts with `/`. Matching is case-insensitive. Leave the address blank to disable the trigger. GEX also skips delivery when the OSC module is disabled. A non-string address raises `TypeError`. An invalid address or duration raises `ValueError`. The duration must be a positive integer in milliseconds.  For example, 250 for 1/4 of a second.

When OSC is enabled, GEX creates an internal OSC address for every plugin trigger, even if it has no device binding. The default is `/plugin/<plugin-name>/<binding-name>` with lowercase names and spaces replaced by hyphens. For example, ScreenSnapShot exposes `/plugin/screensnapshot/take-screenshot`. Edit the address under **OSC → Plugin Bindings** or **Plugins → Configure Triggers**. Clear the field to restore the default and click **OK** to apply the change. GEX warns and rejects an edited address that conflicts with another plugin address or OSC device input anywhere in the profile. The trigger runs on a press and follows its configured profile mode.

To trigger a plugin from voice recognition, add a **Map to OSC** action to the voice input. Send to the host IP and input port shown in GEX’s OSC settings. Use the plugin trigger’s address and send one argument, `1` on press and `0` on release. Plugins can send the same command using `send_osc_trigger`, which defaults to a 125 ms pulse.

The call does not wait for the release. Pulses to the same address queue in order, with a low interval between them. Different addresses pulse independently. For other OSC mappings, [add the address to the OSC device](devices/osc_device_user_guide.md), and map argument 1. Assign a voice prompt to the press if it should play once per pulse. For external OSC destinations, use a **Map to OSC** action.

```python
from gremlin.input_types import InputType
from gremlin.user_plugin import (
    ModeVariable, PhysicalInputVariable, StringVariable, send_osc_trigger,
)

mode = ModeVariable("Trigger mode", "Mode where the button is active.")
button = PhysicalInputVariable(
    "Trigger button", "Button that sends the OSC pulse.",
    valid_types=[InputType.JoystickButton], is_optional=True,
)
address = StringVariable(
    "OSC address", "Leave blank to disable the pulse.", "", is_optional=True,
)

if button.value is not None:
    @button.create_decorator(mode.value).button(button.input_id)
    def trigger_pressed(event):
        if event.is_pressed:
            send_osc_trigger(address.value)
```

### Drive a gauge with a Web fader { #drive-a-gauge-with-a-web-fader }

1. Create an **Interactive** Web page with a **Fader**, a **Label**, and a **Custom Gauge**. Under **Geometry → Name**, name the fader `Level Fader` and the label `Level Status`.
2. Bind the fader to the **Custom module** value `fader_position`. In the gauge’s **Needles** tab, bind one needle to the **Custom module** value `level` and set its input minimum and maximum to `0` and `100`.
3. With the profile stopped, save this code as a `.py` file and choose it under **Canvas → Python module**. Start the profile, open the page in a browser, and drag the fader. The needle and label follow the same value.

```python
from gremlin.overlay_api import on_start, on_widget_change


def set_level(ctx, position):
    # The fader reports -1 to +1. The gauge expects 0 to 100.
    level = (position + 1) * 50
    ctx.publish("fader_position", position)
    ctx.publish("level", level)
    ctx.page.widget("Level Status").update(label=f"Level {level:.0f} / 100")


@on_start
def initialize(ctx):
    set_level(ctx, 0)


@on_widget_change("Level Fader")
def move_fader(ctx, position):
    set_level(ctx, position)
```

### Map a mode-aware joystick with a Python plugin { #mode-aware-joystick-plugin }

The top of the file should reference GEX components that will be used by the plugin.  The usual suspects includes macros.

```python
from __future__ import annotations
from gremlin.macro import Macro, MacroManager # import macro functionality for key output

```




GEX user plugins use decorators to "hool" GEX inputs easily.  A python decorator starts with the @ sign and adds the required behind the scenes functionality to register a particular method to a GEX input.  When GEX triggers the input, the method in the plugin will be executed.

To facilitate this, GEX has a decorator factory that easily lets you create the required decorators for your input devices.

The recommended method is to define constants corresponding to your hardware name and globally unique identifier (GUID) as text strings:

```python

VPC_LEFT_NAME = "LEFT VPC Stick WarBRD"
VPC_LEFT_GUID = "{DD8C51A0-6B27-11EC-800B-444553540000}"
VPC_RIGHT_NAME = "RIGHT VPC Stick WarBRD"
VPC_RIGHT_GUID = "{6AD0CFE0-6B2E-11EC-800D-444553540000}"
```

These define two joysticks.  The names and GUIDs will be different for your system (more on this in a bit):

It is also helpful to define the modes in your profile as constants, so that it becomes easy to create the necessary decorators for each mode.

```python
MODE_DEFAULT = "Default"

MODE_FLIGHT = "Flight"
```

You can then create decorators for these two devices.  A decorator should be created for each device, and each mode (if the mode is used).

```python
right_vpc = gremlin.input_devices.JoystickDecorator( VPC_RIGHT_NAME, VPC_RIGHT_GUID, MODE_DEFAULT ) # decorator for the right stick, default mode
left_vpc = gremlin.input_devices.JoystickDecorator( VPC_LEFT_NAME, VPC_LEFT_GUID, MODE_DEFAULT ) # decorator for the left stick, default mode
right_vpc_flight = gremlin.input_devices.JoystickDecorator( VPC_RIGHT_NAME, VPC_RIGHT_GUID, MODE_FLIGHT ) # decorateor for the right stick, flight mode
left_vpc_flight = gremlin.input_devices.JoystickDecorator( VPC_LEFT_NAME, VPC_LEFT_GUID, MODE_FLIGHT ) # decorator for the left stick, flight mode

```

The plugin should include any code necessary to define specific uses.  For example, a macro can be defined as follows:

```python

''' macro member functions "add" a macro step - multiple calls add a step to the macro
    press(key) # issue a key make (press) - presses a key down until it's released
    release(key) # issue a key break (release) - releases a key if it was pressed
    tap(key) # press/release a key with the default delay (250ms)
    pause(seconds) # pause between steps

    For keys, they can be a text string by name, or they can be a gremlin.keyboard.Key object.  Supported keys are all listed in gremlin.keymap.  Special keys are listed in _g_name_map.
    Normal keys are the normal keys like "A" to "Z" and "0" to "9".
    Note that keys are mapped as scan codes, and are mapped currently to US QUERTY layouts.  Internally named keys get mapped to the corresponding scan code and extended flag.

    Keys can also be defined as my_key = gremlin.keyboard.Key(scancode = , is_extended = ) to use scan codes and flags directly.

'''

cruise_toggle_macro = Macro() # define a macro that taps the "C" key on the keyboard whenever triggered
cruise_toggle_macro.tap("C")

```

You can then attach methods to each device as follows:

```python
@left_vpc.axis(3) # hook left stick axis 3 (axes are base 1, so are 1 to 8 - not that some devices don't have 8 axes and may skip them, so it could be 1,2,3,5,8 - they are not necessarily in sequence as defined by the device )
def positive_only(event, vjoy):
    """
    :param event: the event data for the trigger - see gremlin.event_handler.Event() for the definition of that object
    :param vjoy: the vjoy proxy object - provides access to output vjoy axis, buttons and hats
    """
    vjoy[1].axis(1).value = abs(event.value) # assign vjoy device 1, axis 1 the absolute value of the input device - in this case - the left stick in default mode


@right_vpc_flight.axis(2)
def negative_only(event, vjoy):
    """
    :param event: the event data for the trigger - see gremlin.event_handler.Event() for the definition of that object
    :param vjoy: the vjoy proxy object - provides access to output vjoy axis, buttons and hats
    """
    vjoy[1].axis(1).value = -abs(event.value) # assign vjoy device 1, axis 1 the negative absolute value of the input device - in this case - the left stick in flight mode



@left_vpc.button(1) # hook left stick button 1 (1 based to 128 if supported)
def cruise_toggle(event, vjoy):
    """
    :param event: the event data for the trigger - see gremlin.event_handler.Event() for the definition of that object
    :param vjoy: the vjoy proxy object - provides access to output vjoy axis, buttons and hats
    """
    MacroManager().queue_macro(cruise_toggle_macro) # run the cruise toggle macro define dabove


```

### Handle any input event in a Python plugin { #advanced-sample-plugin-hook-any-input-event-no-decorators }

This [referenced GIST code](https://gist.github.com/muchimi/f5f0197eb96b755a9e5548c5db232eb7) contains a full working sample using the GremlinEx API that lets you hook keyboard, mouse, joystick, OSC, MIDI and state changes from within a profile.

The sample plugin should be placed in the same folder as your profile as a .py file and referenced in the profile in the plugin device page.

When the profile runs, the plugin will load and automatically start running.  Monitored inputs will cause a log entry to be created for what was detected.

Note that for OSC, MIDI and STATE inputs, an input entry must be created in the profile for GEX to make them available to you in the plugin.

The instance class should be unique to each profile, so be sure to change the name of the class if you re-use this sample and you use multiple scripts in the same profile.

The sample also demonstrates how to hook/unhook the GEX event model, and what data is passed to each event handler based on what the input is.

[Example .PY code](https://gist.github.com/muchimi/f5f0197eb96b755a9e5548c5db232eb7)

## Command line { #command-line }

### Launch GremlinEx from the command line { #command-line-examples }

Start with voice recognition disabled for this session:

```text
gremlinex.exe /no-voice
```

Load a profile and automatically start it for this session:

```text
gremlinex.exe /profile "C:\Profiles\Example.xml" /run
```

Save the selected theme and module settings for future launches:

```text
gremlinex.exe /theme dark /voice /persist
```

## Taking a screenshot

GEX includes a demo module using the GEX plugin API that implements screen capture.  The module is included with the distribution as both a feature and an example custom module to showcase the GEX API.  The module is available under **plugins** in your default user profile folder `%%USERPROFILE%%\joystick gremlin ex`.  An example profile using the module is also located in that folder.

The module lets you bind one of the GEX momentary inputs and capture the active window's content (game window for example), including any overlays, and save it to a `.PNG` image file in a folder of your choosing.
The module automatically names the files so they are unique.

Instructions on how to add the plugin to your profile, or use an existing demo profile that showcases this module, is available in the [Screenshot module user's guide](plugins/screenshot_user_guide.md)
