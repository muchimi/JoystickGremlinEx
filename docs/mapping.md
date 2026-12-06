# Mapping Guide

This section contains some general tips and solutions to typical mapping and setup scenarios.

## General approach to mapping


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
| Mapping a thumbstick on a joystick | Use **Virtual Remap** in Absolute mode. Apply an output curve if the thumbstick feels too sensitive. [Axis mapping](actions/map_to_vjoy_user_guide.md#absolute-axis-mapping) · [Output curves](actions/map_to_vjoy_user_guide.md#apply-an-output-curve) |
| For axis splitting or setting up trigger points on an axis | Use **Gated Axis** to trigger commands at gate crossings, run actions when entering or leaving a range, or rescale an axis while it stays in a range. [Gated Axis User Guide](actions/gated_axis_user_guide.md) · [Create your first mapping](actions/gated_axis_user_guide.md#create-your-first-mapping)  |
| For mapping a gated input throttle | Use **Gated Axis** to match the lever’s physical detents and assign an action to each gate or range. [Hold a virtual button above a throttle detent](actions/gated_axis_user_guide.md#hold-a-virtual-button-above-a-throttle-detent) |
| Merging multiple input axes, such as rudder toe brakes | Use **Virtual Remap** in Merge Axis mode to combine the inputs and choose how each merge step is calculated. [Merge axes](actions/map_to_vjoy_user_guide.md#merge-axes) |
| For older potentiometer based inputs that are noisy or fluctuating limits | Setup a calibration on that input to stabilize the input for all profiles.  This is much easier than dealing with the noise/calibration limit issues in the output of a profile. [Axis calibration](usage.md#axis-calibration) · [Curve Editor filtering](curve_editor_user_guide.md#adjust-deadzones-and-noise-filtering) |
| To map physical switches | See [two-way switches](#two-way-hardware-switch) and [three-way switches](#three-way-hardware-switch-that-maps-to-three-vjoy-buttons). |
| Mapping rotary encoders | Map encoder pulses as button inputs. To use the pulses to adjust a virtual axis, use **Virtual Remap** in Encoder mode. [Encoder mode](actions/map_to_vjoy_user_guide.md#encoder-adjust-with-pulses) |
| To output random actions | Look at the sequence container and its wiggle feature.  You can randomize the number of steps, their duration, the timing between each step, and also randomize which step is executed.  This works either one time or can auto-repeat randomly as well. [Sequence Wiggle mode](containers/sequence_user_guide.md#wiggle-vary-the-steps-and-timing) |
| To map turboprop beta range and various turboprop throttles / levers in a flight sim | Use **Gated Axis** on the input axis to mark the simulator’s beta or reverse boundaries, then assign the commands for each direction or range. [Configure gate-crossing actions](actions/gated_axis_user_guide.md#configure-gate-crossing-actions) · [Configure range actions](actions/gated_axis_user_guide.md#configure-range-actions) |
| To map Airbus style airliner throttles with gates | Use **Gated Axis** to map detents to commands and scale the continuous travel between them. You can also define software deadzones around detents. [Convert a gate to a deadzone](actions/gated_axis_user_guide.md#convert-a-gate-to-a-deadzone) · [Ranged scaling](actions/gated_axis_user_guide.md#ranged-scaling) |
| To accept inputs from an Elgato Streamdeck | Prefer the built-in [Stream Deck plugin bridge](streamdeck.md) (JG Ex Button in Stream Deck software → GEX). Alternatively use Bitfocus Companion + OSC for the same hardware. |
| To accept inputs from general AV hardware such as LoupeDeck or StreamDeck | Use Bitfocus Companion to enable OSC messages on the audio-visual hardware, or the [Stream Deck plugin bridge](streamdeck.md) for Elgato decks. [Bitfocus Companion setup](devices/bitfocus_companion_setup_guide.md#connect-companion-to-the-gex-osc-listener) |
| Using a touchscreen or glass surface | Build an **Interactive** page in the Overlay Designer and open it in a phone or tablet browser. Bind touch controls to Loopback inputs to run profile actions. For an external surface such as Open Stage Control, use OSC for two-way communication. [Create a Web page](web_overlay_user_guide.md#create-and-open-a-web-page) · [Add a touch control](web_overlay_user_guide.md#add-and-test-a-touch-control) · [OSC setup](usage.md#osc-device-open-sound-control) |
| To remote control a game or application on another network machine | Run the GremlinEx client on the target machine and allow it to be remote controlled by another GremlinEx instance (the master) on the network.  This allows you to send keystrokes, mouse and joystick data to one or more clients on the local network.  GEX also has control functions to enable/disable the feature on the fly. [Remote control setup](remote_control.md) |
| To map to Microsoft Flight Simulator | Use the map to simconnect action and the simconnect configurations.  This provides full access to not only the MSFS SDK but also access to internal variables defined by add-ons using calculator expressions using the GEX WASM module for MSFS.  This lets you bypass all mappings from the MSFS mapper and you control the entire simulation on an aicraft by aircraft basis completely via the SDK and internal variables.  This does require knowlege of these programming points in the simulator, usually described either in the MSFS SDK or in the add-on documentation, or add-on forums.  This provides the same functionality as Spad.Next or Axis-and-Ohs or similar. [SimConnect User Guide](actions/map_to_simconnect_user_guide.md) · [SimConnect Configuration Guide](actions/simconnect_configuration_user_guide.md) |
| Annotations | All actions and containers and custom inputs in GEX have comment fields.  Use them to describe what the mapping does as a helpful reference point.  These comments also show up in the debug data and the XML profiles. |

## Known state on start

When a profile starts, the output should be a known quantity to ensure a consistent experience.

There are three features in GremlinEx to make this happen:

- you can trigger actions when a profile starts, stops, or when a mode is entered via the profile/mode special device.  This has two mappings, one for enter/start, the other for stop/exit.
- You can trigger actions when a state changes.  You can keep track of various modes and start/stop using states, and then use these states either as expressions to change the output behavior of the profile.
- Many actions have a synchronize option on profile start, where GEX will read the axis or button state of each input and trigger, on profile start, the action.  This lets your output profile match the state of the input hardware on profile start.   Note that this can be dangerous, for example, if you sync your throttle to a physical lever and that lever is not in the idle position on profile start.

The above features can be used to setup the output on profile start to a known, repeatable output state.


## Two-Way hardware switch

2-way switches have an on position, and an off position.  Typically, only the on position fires an input button.  That input will be on/triggered when the switch is in the on position, and will be off/untriggered when in the off position.

GremlinEx offers several options for this scenario.

| Scenario | Description |
| --- | --- |
| vjoy button on/off | For simple joystick button output, use a single **Virtual Remap** on the input that triggers (on position), and set the button mode to HOLD.  When the switch is on, the vjoy button will be on, when the switch is off, the vjoy button will be off. [Virtual Remap button modes](actions/map_to_vjoy_user_guide.md#map-buttons) |
| state on/off | To toggle a state on when the switch is in the on position, use a **map to state action** in HOLD mode. [Follow a switch with Map to State](actions/map_to_state_user_guide.md#follow-a-switch-or-held-button) |
| hold a key while the switch is on | Use a **map to keyboard/mouse ex action** in HOLD mode. [Keyboard Hold mode](actions/keyboard_ex_user_guide.md#hold) |
| single or multiple actions to execute when the switch is on, or off, or both | Use a **press/release container**.  This container contains two sets of actions, one for when the switch is in the ON state, the other for when it's released.  If you only need mappings when the switch is ON, leave the release actions blank. This container lets you map several actions. |

## Three-Way hardware switch that maps to three vjoy buttons

Three way switches have three positions.  A position 1, a middle position (usually off), and a position 2.  The switch triggers two inputs, when in position 1 and 2.
Let's call the vjoy buttons A, B and C.

The best way to handle this is to use a  **switch container** to the inputs for position 1.  Add two positions to the container (it defaults with two). 

Steps:

- Map the first position (input press) to **Virtual Remap** in button HOLD mode. The output should be button A.
- Map the second position (input release) to **Virtual Remap** in button HOLD mode. The output should be button B.  Ensure the container mode is set to release, and auto-release off.
- Map the third position (input 2 press) to **Virtual Remap** in button HOLD mode. The output should be button C.  Select the button input via the drop downs, or use the listen button and throw the switch in that position.
- Map the fourth position (input 2 release) to **Virtual Remap** in button HOLD mode. The output should be button B.  Ensure the container mode is set to release, and auto-release off.  Select the button input via the drop downs, or use the listen button and throw the switch in that position.  The input button should match the input specified in the previous step.

This leverages a behavior of the **switch container** that only one output can be on at a time.  This will map vjoy buttons A, B and C to each of the three switch positions, with B being the middle.


## Using states

For setup steps and examples, see [Create an expression state](devices/state_device_user_guide.md#create-an-expression-state) and [Combine two controls into one output](devices/state_device_user_guide.md#combine-two-controls-into-one-output).

States are very helpful in GremlinEx to associate and trigger actions based on multiple conditions.  This is because a state can be defined using other states, allowing you to setup a state machine inside your profile.  In many cases, using states is far easier to setup and undertand than using conditions and/or modes.

| Scenario | Description |
| --- | --- |
| Trigger an output when two input buttons on two different devices are pressed | In this setup, you'd define three states, let's call them A, B and C.  The first two, A and B, track the button on each input device.  Use the map to state action to trigger the A and B state when their respective input is pressed.  Use the HOLD mode if the input is momentary, use the TOGGLE mode if the input should be a toggle for each input press.  Define the third state C as a function of states A and B.  In the State device tab, map the C state to the action you want triggered whenever both A and B are pressed. |
| Using states as conditions | This leverages two important features of GEX: A state can be defined as a boolean expression of other states, and a state can trigger actions when the value of the state changes, including setting another state.  These features work together to usually replace very complex conditions.  Use **Map to State** inside a [Gated Axis range](actions/gated_axis_user_guide.md#configure-range-actions) or [gate crossing](actions/gated_axis_user_guide.md#configure-gate-crossing-actions) to set a state when a lever reaches a position.  Or a state can be set as in the first example using a combination of inputs on different devices.  GremlinEx states can then trigger a set of actions by mapping actions to a state whenever that state changes. |



