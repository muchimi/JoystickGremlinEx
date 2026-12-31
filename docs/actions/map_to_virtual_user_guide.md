---
title: "Virtual Remap for Joystick and Gamepad Mapping"
description: "Use GremlinEx Virtual Remap to drive a Maestro or vJoy virtual joystick, map HOTAS buttons, merge rudder toe brakes, and apply joystick response curves."
---

# Virtual Remap User Guide

**Virtual Remap** drives axes, buttons, and hats on a virtual joystick or virtual gamepad.  The virtual devices are either **vJoy** (legacy) devices,  **GEX Bridge Maestro** devices (recommended), or the **GEX Loopback** device.

## How Virtual Remap routes an input

Start on the left with the signal your control supplies. A **linear input** reports a position, such as how far a pedal is pressed. A **momentary input** reports events, such as a key press and release. The available **Mode** choices depend on that source. Follow the arrow for the output you want.

![Virtual Remap routes a linear input to an axis or a button range. A momentary input can hold or pulse a button, or set, move or step an axis.](../assets/gremlinex-virtual-remap.png)

[Open the full-size diagram](../assets/gremlinex-virtual-remap.png)

| Source and destination | Which option to choose |
| --- | --- |
| Linear → axis | Use [Absolute](#absolute-axis-mapping) to follow position. Use [Relative](#relative-axis-mapping) to adjust the current output while the source is deflected. |
| Linear → button | Set an [axis range](#turn-an-axis-range-into-a-button) around a detent. Choose **Hold** for the time spent in the range or **Pulse** for a timed press. |
| Two linear axes → hat | Choose [Axis to Hat](#axis-to-hat) to turn a thumbstick into a four-way or eight-way hat. |
| Momentary → button | Choose [Hold](#map-buttons) to follow the physical press, **Pulse** for a fixed duration or **Toggle** to alternate on and off. |
| Momentary → axis | [Set a fixed value](#set-an-axis-with-a-button), or use [Velocity, Stepped or Encoder](#control-an-axis-with-two-inputs) for movement while held, preset positions or individual pulses. |

For a two-button trim control, add the action to the **primary** button for one direction. Assign the **secondary** or **latched** input for the opposite direction. Press each separately and check the axis in **Input Viewer**.

Older versions of this action were called this action **Map to vJoy** or **Vjoy Remap** as GEX evolved, and older profiles using these names will automatically convert to the new version.

This guide applies to GEX m77 and later. See the walkthroughs for single-axis mapping and existing profiles. [Map a joystick to a GEX device](../use_cases_and_solutions.md#map-a-joystick-or-hotas-axis) · [Convert a vJoy profile to GEX devices](../use_cases_and_solutions.md#migrate-vjoy-to-maestro)

## Contents

- [Virtual Remap User Guide](#virtual-remap-user-guide)
  - [Contents](#contents)
  - [Before you start](#before-you-start)
    - [Choose a virtual output device](#choose-a-virtual-output-device)
    - [Axis values](#axis-values)
  - [Create your first mapping](#create-your-first-mapping)
  - [Choose a mapping mode](#choose-a-mapping-mode)
  - [Map and shape an axis](#map-and-shape-an-axis)
    - [Absolute axis mapping](#absolute-axis-mapping)
    - [Limit the output range](#limit-the-output-range)
    - [Apply an output curve](#apply-an-output-curve)
    - [Relative axis mapping](#relative-axis-mapping)
  - [Map buttons](#map-buttons)
    - [Trigger on press or release](#trigger-on-press-or-release)
    - [Pulse timing](#pulse-timing)
  - [Turn an axis range into a button](#turn-an-axis-range-into-a-button)
  - [Map hats](#map-hats)
    - [Axis to Hat](#axis-to-hat)
    - [Hat to virtual hat](#hat-to-virtual-hat)
    - [Button to hat](#button-to-hat)
    - [Hat to buttons](#hat-to-buttons)
  - [Set an axis with a button](#set-an-axis-with-a-button)
    - [Enable PID for a fixed value](#enable-pid-for-a-fixed-value)
    - [PID gain presets](#pid-gain-presets)
  - [Bump an axis](#bump-an-axis)
  - [Control an axis with two inputs](#control-an-axis-with-two-inputs)
    - [Set the reverse input](#set-the-reverse-input)
    - [Set the startup position](#set-the-startup-position)
    - [Velocity: move while held](#velocity-move-while-held)
    - [Stepped: move between presets](#stepped-move-between-presets)
    - [Stepped+PID: move smoothly between presets](#steppedpid-move-smoothly-between-presets)
    - [Encoder: adjust with pulses](#encoder-adjust-with-pulses)
    - [PID: move a target and follow it smoothly](#pid-move-a-target-and-follow-it-smoothly)
  - [Merge axes](#merge-axes)
    - [Set a blend weight or override input](#set-a-blend-weight-or-override-input)
  - [Startup and output options](#startup-and-output-options)
    - [Startup state](#startup-state)
    - [Local and remote output](#local-and-remote-output)
    - [Release and display options](#release-and-display-options)
  - [Worked examples](#worked-examples)
  - [Troubleshooting](#troubleshooting)

## Before you start

Have the following ready:

- A GremlinEx profile containing the source input you want to use.
- A connected virtual output device with the axis, button, or hat you need.
- A way to observe the virtual output while testing, such as the application's output display or a joystick monitor.

Configure the target game or application to use the virtual output you select. A physical input and its virtual output are separate controls; verify which one the target application has bound.

For the first test, use one source input and one virtual output. Add curves, merging, or remote output after the basic mapping works.

You can test output values in the GEX **input viewer**. For vJoy devices, you can also use the **vJoy Monitor** utility included with your vJoy installation. For HIDMaestro, use a joystick monitor on the computer hosting the controller. This is often faster and easier than testing in the game directly.

### Choose a virtual output device

The **Device** list includes available vJoy joysticks and HIDMaestro joysticks and gamepads configured in GremlinEx. Select the device by name, then choose the output to control. The choices depend on the selected controller.

For **vJoy**, configure and enable the virtual controller with your vJoy installation before selecting it in the action.

For **HIDMaestro**:

1. Run the Maestro Bridge service on the computer that will host the virtual controller.
2. Enable the **Maestro** module in GremlinEx's module configuration if needed.
3. Open **Tools → Maestro Devices...** and enter the service **Host** and **Port**, plus the local reply address and **Reply port**. The reply port must match the service's **SendPort**.
4. Use **Refresh Devices** to load the host's devices. Select an existing device, or create one with **New Device** or **Presets...**.
5. Ensure the device is **Active on host**, check **Include in Gremlin**, and select **Apply to Gremlin**.
6. Select that controller in the action's **Device** list, choose the output, and test it.

Maestro output uses the configured bridge connection, including when the bridge runs on another computer. The virtual controller is available to games on the host computer. Set the bridge host in **Tools → Maestro Devices…**. The mapping's GEX client routing is covered under [Local and remote output](#local-and-remote-output).

### Axis values

Axis settings generally use a normalized range:

| Value | Meaning |
| --- | --- |
| `-1.0` | Low end |
| `0.0` | Center |
| `+1.0` | High end |

The full span is **2.0 units**. A change of `0.05` is 2.5% of the full span. Center does not necessarily mean “off” in a game; that depends on the control you bind.

## Create your first mapping

1. Select the profile mode and source input you want to map.
2. Add **Virtual Remap** to the input's action container.
3. In **Mode**, select the required mapping behavior. For a simple test, use direct axis, button, or hat mapping to match the source control.
4. In **Device**, select the destination virtual joystick or Maestro gamepad.
5. In **Output**, select the control you want to drive.
6. Save the profile and start it.
7. Operate the source control and observe the virtual output.
8. Bind that virtual output in the target game or application.

![Virtual Remap with Button (Hold) selected under Mode, Loopback under Device, and gear-command under Output.](../assets/virtual-remap-editor.png)

The example shows a Loopback button. Choose your own virtual controller and output in the same two fields.

**Next Unused** selects an available output according to the profile's usage information. It does not guarantee that the output is unused by other applications.

**Show disconnected** includes unavailable virtual devices in the selector. Selecting one does not connect it. Resolve the device warning before relying on the mapping.

## Choose a mapping mode

The Mode list changes with the input type. Select the source input first, then choose the behavior.

| Source | Available behavior families |
| --- | --- |
| Axis | Direct axis output, axis-to-button, axis merging, or Axis to Hat with a second axis |
| Button or input treated as a button | Button hold, invert, press, release, pulse, or toggle. Hat output, axis inversion, fixed or stepped axis values, axis bump, axis range, axis merging, and local or remote control commands. |
| Hat | Direct hat output or hat-to-button mapping |

Keyboard and other supported event inputs may be treated as buttons by the surrounding input/container configuration. Use **Override input type** only when the action needs to interpret an input as an axis, button, or hat differently from its current configuration. An override changes the interpretation; it does not create missing input data.

## Map and shape an axis

### Absolute axis mapping

Use **Absolute** when the virtual axis should follow the source axis position.

1. Choose the axis mapping mode.
2. Select the destination device and axis.
3. Select **Absolute**.
4. Move the source through its full travel.
5. Enable **Reverse Axis** if the direction is opposite to the one you need.

![Virtual Remap in Axis mode with gex-1 as the destination, its X axis selected, and Absolute enabled](../assets/virtual-remap-absolute.png)

For example, a throttle can drive a virtual throttle axis directly, while a stick axis can drive virtual pitch or roll.

### Limit the output range

To change an axis’s active output range with a button, add a second **Virtual Remap** action to that button. Select **Set Axis Range** and target the same virtual axis. Set **Range Min** and **Max** in the row beside the **Half** and other range shortcuts. The button applies that range to subsequent output on the selected axis.

![Set Axis Range on a button targeting the gex-1 X axis, with the active range set to −0.5 through +0.5](../assets/virtual-remap-output-scale.png)

| Range Min | Range Max | Resulting span |
| --- | --- | --- |
| `-1.0` | `+1.0` | Full travel |
| `-0.5` | `+0.5` | Middle half of full travel |
| `0.0` | `+1.0` | Upper half of the normalized range |

Use **Reset** beside the range shortcuts to restore full travel in the editor. To switch back to full travel while the profile runs, map a separate **Set Axis Range** action with limits of −1.0 and +1.0. Test both endpoints after changing the range.

### Apply an output curve

Select **Output Curve** to edit the action's curve. A curve changes how input movement translates into output movement—for example, to make movement near the center less sensitive.

![Virtual Remap with an output curve configured and the adjacent clear control enabled](../assets/virtual-remap-output-curve.png)

For a gentler stick center, select **S-curve → Center → Moderate** under **Bézier presets**, enable **Lock center at zero**, and click **Apply**. Move the source axis to compare **Input** and **Curved**, then close the editor and save the profile.

![Curve Editor with a moderate center S-curve showing input 0.36 and curved output about 0.20](../assets/curve-editor-bezier.png)

Use the adjacent remove control to clear the action’s output curve. Other curves applied elsewhere in the input configuration can still affect the result. Compare the input and output values as you test. [Curve Editor User Guide](../curve_editor_user_guide.md)

### Relative axis mapping

Use **Relative** when the source should increase or decrease the current output instead of commanding an absolute position.

1. Select **Relative**.
2. Set **Relative Value**, the amount applied per update.
3. Set the pulse/update delay in milliseconds.
4. For a centered analog input, enable **Use relative value** so the amount is scaled by input deflection and updates stop near the center.
5. Test movement in both directions and return the source to center.

Smaller increments or longer delays produce slower movement. Reversing the axis reverses the direction of relative adjustment.

Unlike Absolute mode, returning the source to center normally leaves the virtual axis at its accumulated position. Verify the stop behavior before using a large increment.

## Map buttons

Choose the behavior that matches the desired output state.

| Behavior | What it does | Typical use |
| --- | --- | --- |
| Hold / normal button | Output follows the input's pressed/released state. | Momentary commands |
| Inverted button | Output uses the opposite input state. | Reversing switch logic |
| Press | Sets the output button on without automatically pairing it with a release. | One input turns a function on |
| Release | Sets the output button off. | A second input turns that function off |
| Pulse | Sends a timed press followed by a release. | A brief command from a switch or button |
| Toggle | Alternates the output state on successive qualifying triggers. | Latching a function with one button |

For a normal momentary mapping, start with Hold and leave **Ignore release** off. For Press mappings, provide a deliberate way to release the same output, such as a separate Release action.

### Trigger on press or release

The execution controls select whether supported actions run on the source press, release, or both. They are especially useful for pulse, set-axis, and command actions.

Select only the event you need for a one-shot action. Enabling both can cause one physical press-and-release cycle to trigger the action twice. Hold-style mappings still need the appropriate release behavior to avoid leaving the output on.

### Pulse timing

- **Pulse Delay** is the duration of the output press, in milliseconds.
- **Repeat delay** controls the spacing of repeated pulses.
- Enable pulse repetition to keep pulsing while the triggering condition remains active.

The supplied default duration is **125 ms**; the default repeat delay is also **125 ms**. If the target application misses brief pulses, increase the duration and test again.

## Turn an axis range into a button

Use axis-to-button mapping for a detent, end-stop, or position zone.

1. Select the source axis and add the action.
2. Choose the axis-to-button mode.
3. Select a destination device and button.
4. Set **Axis to Button Range Min** and **Range Max**.
5. Choose **Hold** or **Pulse**.
6. Move into, within, and out of the range while observing the output.

Use the grab controls to capture the current axis value as either boundary.

| Quick setting | Range |
| --- | --- |
| Reset | `-1.0` to `+1.0` |
| Half | `-0.5` to `+0.5` |
| L-Half | `-1.0` to `0.0` |
| U-Half | `0.0` to `+1.0` |
| Bot | `-1.0` to `-0.75` |
| Top | `+0.75` to `+1.0` |

**Hold** keeps the output on while the axis is in range and releases it when the axis leaves. **Pulse** starts when the axis enters the range; repetition, if enabled, continues until it leaves.

For a throttle detent near the high end, try `0.90` to `1.00`. These are example values; use the displayed axis value to find the correct range for your device. Curves and other axis processing can affect the value being tested.

Use Hold or Pulse when the output needs to respond to the axis entering or leaving the range.

## Map hats

Select the whole-hat row to send every direction to a virtual hat or assign several directions in **Hat to buttons**. To map just one direction or the return to center, select its [hat position button](../devices/joystick_gamepad_user_guide.md#map-individual-hat-positions) on the device tab. Virtual Remap then offers the same output choices as for a joystick button.

### Axis to Hat

Use **Axis to Hat** to turn a thumbstick into a four-way or eight-way virtual hat. Add the action once, on the horizontal axis. Moving either axis updates the hat.

1. On the stick's **X axis**, add **Virtual Remap** and select **Axis to Hat**.
2. Choose a virtual device and the output hat.
3. Under **Secondary axis (Y)**, use **Listen** and move the stick vertically, or select the device and axis manually. This uses the same picker as Merge Axis and can read another device.
4. Choose **4-way** for the cardinal directions or **8-way** to include diagonals. Each direction covers 90 or 45 degrees respectively.
5. Set **Inner radius** and **Outer radius**. The defaults of **95%** and **100%** activate the hat only near the rim. For a stick that falls short of full travel, try **90%** and **100%**.
6. To use the hat only while holding a pinky button, bind it under **Hold to enable (optional)**. Pressing or releasing the button updates the hat even when the stick is stationary. If you also map the stick to analog outputs, configure those actions separately to run while the button is released.

The radius measures distance from the center, capped at 100% so full diagonals stay active. Both limits are inclusive. The center always returns the hat to neutral, as does moving outside the selected range or releasing the modifier.

Check the output in the Input Viewer. With the defaults, moving halfway right should leave the hat centered. Moving fully right should send East. In eight-way mode, rolling the stick along the rim toward the top should send North-East and then North.

### Hat to virtual hat

Select the hat mapping mode, destination device, and output hat. Test all eight directions and the centered position.

### Button to hat

For button-based hat output, select the output hat and configure:

- **Press Position**: the direction to send when activated.
- **Release position**: the position to send when released or when a pulse completes.

Choose centered as the release position when the hat should return to neutral. Use a hat press action to retain a position, or a hat pulse action for a timed direction command.

### Hat to buttons

Use hat-to-button mapping when the target application needs separate buttons for hat positions.

1. Choose the hat-to-button mode and destination device.
2. Assign a button to each direction you want to use.
3. Choose a behavior for each position.
4. Configure the center position deliberately; select **Not mapped** or **NoOp** if it should not issue a command.
5. Test transitions between adjacent directions, diagonals, and center.

| Per-position behavior | Result |
| --- | --- |
| Hold | Tracks the active position and releases previously held positions as the hat changes. |
| Pulse | Sends a timed output for that position. |
| Press | Turns the selected button on. |
| Release | Turns the selected button off. |
| NoOp | Sends no output for that position. |

**Map Buttons** assigns sequential button numbers, using the first position's selection as a starting reference when set. **Clear Buttons** removes the assignments. The **All Hold**, **All Pulse**, **All Press**, **All Release**, and **All NoOp** controls set the behavior across the table.

After automatic assignment, check every row, including center. Stay within the destination device's available button count. NoOp means “do nothing”; it should not be used as an implicit release command for an output you intentionally left on.

## Set an axis with a button

Choose **Set Fixed Axis Value** when a button should command a particular virtual axis position.

1. Select a button-like input.
2. Choose **Set Fixed Axis Value** and select the destination device and axis.
3. Enter **Set Value** within `-1.0` to `+1.0`.
4. Select the triggering event, usually press only.
5. Start the profile and test the button.

Examples include setting a throttle to an idle position or centering a virtual control at `0.0`.

**Is Relative** is presented as the option for adding the entered value to the current output. In the supplied implementation, that checkbox does not control the setting read by the set-axis output routine, so do not rely on it alone for incremental movement. For repeatable increments, use the stepped-axis modes below. Axis output is limited to the normalized bounds.

**Use last** briefly moves the axis and returns it to the value remembered by this action. For an adjustable pulse based on the selected axis's output history, use [Bump Axis](#bump-an-axis).

Two related modes are available for button-like inputs:

- **Invert Axis** toggles the selected axis's reversal state when triggered.
- **Set Axis Range** changes the range used for subsequent writes to the selected axis.

### Enable PID for a fixed value

Check **Enable PID** to move from the current virtual axis position to **Set Value**. The **PID settings** panel appears when **Use last** is clear.

1. Leave **PID transition time (s, 0 = auto)** at **auto** for the quickest response the current gains allow. This is the default.
2. For a timed move, choose **1s**, **2s**, **3s**, **5s**, or **10s**, or enter a duration from 0.05 to 120 seconds. The axis reaches the target at the end of the configured transition.
3. Pick a gain preset, or adjust **P gain**, **I gain**, and **D gain**. Test from several starting positions.

A fixed-value command with PID disabled writes its value immediately and cancels a fixed-value PID transition already running on the same output axis.

### PID gain presets

**Set Fixed Axis Value**, **Stepped+PID**, and **PID** share the gain controls. The **auto** button under **Gain presets** restores the normal gains and keeps your transition duration.

| Preset | P | I | D | When to use it |
| --- | ---: | ---: | ---: | --- |
| **auto** | 4.60 | 0.00 | 0.00 | Start with the normal response or restore the defaults. |
| **Slow start** | 0.30 | 2.40 | 0.15 | Ease away from the starting point and pick up speed through the middle. |
| **Fast start** | 7.00 | 0.00 | 0.00 | Cover most of the distance early and ease into the target. |
| **Smooth** | 2.50 | 0.00 | 0.15 | Spread the movement over more of the transition. |

## Bump an axis

Use **Bump Axis** when a game needs to refresh an axis value and synchronize with the value in GEX.  For example, map a button to bump the virtual throttle after loading into a game that initializes the throttle to the current hardware position instead of the game's default position.

1. Add **Virtual Remap** to a button-like input and choose **Bump Axis**.
2. Select the vJoy or Maestro device and the same output axis your regular mapping uses. A vJoy mapping can also use its configured Maestro failover.
3. Set **Bump offset** and **Bump delay (ms)**. The defaults are 0.1 axis units and 125 ms. An offset of 0.1 is 5% of the full axis span.
4. Start the profile and trigger the action. If the game misses the pulse, try a longer delay or a larger offset and test again.

The pulse briefly offsets the axis and then restores the last value GremlinEx sent to that output. If there is no recorded value, it uses the configured profile-start value when available, or the current virtual axis position. The pulse stays within the axis range. A newer output write takes precedence over the pending restore.

The offset must be large enough for the game to detect it.  The pulse duration must be long enough for the game to detect the two values (1/8s or 125ms is usually sufficient, some games may need more, some less, depending on their polling rates).

## Control an axis with two inputs

Choose the stepped-axis action mode, then select a behavior under **Button to Axis (step) Mode**:

| Mode | How the axis moves | Typical use |
| --- | --- | --- |
| Velocity | Moves continuously while the input is held. | Hold a button to adjust trim. |
| Stepped | Jumps directly to the next configured preset. | Discrete flap positions. |
| Stepped+PID | Moves smoothly toward the next configured preset. | Flaps that travel gradually between detents. |
| Encoder | Accumulates pulses, with optional speed-based acceleration or return to center. | Rotary encoder adjustment. |
| PID | Changes a target by a configured amount and follows it smoothly. | Fine trim adjustment with momentary inputs. |

All five modes share **Initial axis value** and the secondary reverse-input configuration. See [Set the startup position](#set-the-startup-position) for fixed and automatic initialization.

### Set the reverse input

The source input is the primary control. To add a control for the opposite direction:

1. Enable **Latch secondary input for reverse action**.
2. Under **Latched Input Type**, choose **Keyboard** or **Joystick**.
3. For Keyboard, use **Select Keys** to define the secondary key sequence.
4. For Joystick, select the device and input, or use the listen control. Select the direction when using a hat input.
5. Test each input separately.

Here, “secondary” or “latched” input is a reverse-direction trigger. It is not an instruction to hold the primary and secondary controls together. A keyboard sequence assigned to the secondary trigger can itself require multiple simultaneous keys.

Use a distinct control or key combination for each direction. Begin with execution on press only and test both controls, including their releases.

### Set the startup position

For a fixed startup position, choose a numbered step preset so **Initial axis value** is editable, then enter a value or move its slider. The configured value is sent immediately when the profile starts; the mode's movement state starts from the same position. Even Stepped+PID and PID initialize immediately rather than easing from the previous output.

In **Stepped** and **Stepped+PID**, **Use step preset: Start Index** and the selection beside an individual step copy that preset into **Initial axis value**. The start index is numbered from **1**. The slider shows the configured step positions as tick marks, and **Preset value** shows the selected preset.

**Auto** initializes from the current virtual output axis position and disables the fixed startup controls. This setting controls the starting position when the profile loads. The **auto** transition time in Set Fixed Axis Value controls how quickly a triggered move settles.

### Velocity: move while held

Use Velocity for continuous adjustment while a button is held.

| Setting | Effect |
| --- | --- |
| Update Interval (ms) | Time between output updates. |
| Rate of change | Axis movement per second. |
| Acceleration | How quickly the movement rate changes; `0` gives a constant rate. |

Choose a modest rate, test a short press, and then test a longer hold. The secondary input moves in the opposite direction.

### Stepped: move between presets

Use Stepped for a fixed set of positions, such as flap or mixture presets.

1. Define the step values, keeping them in ascending order within `-1.0` to `+1.0`.
2. Adjust **Steps**, use **Add Step**, edit the comma-separated list or individual values, or choose a list from **Presets...**. Use the delete control beside a value to remove it.
3. Check **Step direction** and test which input increases or decreases the output.
4. Choose **Use step preset: Start Index** or select an individual step to set the startup value. Verify **Preset value** and **Initial axis value**.
5. Start the profile and test each direction from the configured startup position.

**Presets...** replaces the step list with a supplied distribution, including evenly spaced lists, **Ends + Quarters + Center (9)**, and geometric low/high lists. Review the resulting values and count before running the profile.

Distribution controls help generate values:

| Control | Purpose |
| --- | --- |
| Normalize | Even spacing |
| Low / High | More positions toward the low or high portion of the range |
| Geometric Low / Geometric High | Nonlinear spacing toward an end |
| Cubic Center | Cubic progression around the center |

The step sequence stops at its endpoints rather than wrapping. Keep the list nonempty and verify the first trigger in each direction, especially if **Initial axis value** lies between presets.

### Stepped+PID: move smoothly between presets

Use **Stepped+PID** when you want the same discrete target positions as Stepped, with gradual movement between them.

1. Select **Stepped+PID** under **Button to Axis (step) Mode**.
2. Define the step values with the same preset, list-editing, and distribution controls used by Stepped.
3. Select a startup preset and check **Initial axis value**.
4. Configure the secondary reverse input and use execution on press only for the first test.
5. Start the profile and observe the output during single presses, rapid presses, and a direction change.

Each trigger requests the next preset. The axis moves faster at first and eases into that target, continuing after the button is released. Further triggers choose presets from the commanded target while the output is still moving. For example, with presets `-1.0`, `-0.5`, `0.0`, `0.5`, and `1.0`, two increase triggers from `0.0` request `0.5` and then `1.0` without waiting for the first transition to finish. The sequence stops at its endpoints.

Stepped+PID uses the configured presets as its targets. Adjust **PID response time (s)** and the [gain presets](#pid-gain-presets) to change how it moves between them. The response time and gains are saved with the mapping.

### Encoder: adjust with pulses

Use Encoder when a rotary control generates momentary events in each direction.

Bind one direction as the primary input and the other as the secondary reverse input. Then choose:

| Setting | Effect |
| --- | --- |
| Relative | Keeps the accumulated axis position after rotation stops. |
| Spring | Returns the axis to center after pulses stop. |
| Spring delay (ms) | Idle time before the return to center. |
| Min Step / Max Step | Smallest and largest movement per pulse. |
| Start Frequency (Hz) | Pulse frequency where acceleration begins. |
| Full Frequency (Hz) | Pulse frequency that reaches the maximum step. |
| Curve Power | Shapes how the step grows with input speed. |
| Timeout (ms) | Idle time before acceleration resets. |

Keep Full Frequency above Start Frequency. Use small steps for fine adjustment and larger accelerated steps for rapid travel. In Spring mode, use a positive spring delay if automatic return is required.

### PID: move a target and follow it smoothly

Use PID when each momentary press should change a target position and the axis should move smoothly toward it. The axis moves quickly at first and eases into the target.

1. Select **PID**.
2. Set **Initial axis value**.
3. Set **Setpoint change per press**.
4. Set **PID response time (s)** and choose a gain preset.
5. Assign the increase control as primary and the decrease control as secondary. Test the direction of both inputs.
6. Configure the secondary reverse input if needed.
7. Test single presses before enabling acceleration.

| Setting | Supplied default | Meaning |
| --- | --- | --- |
| Setpoint change per press | `0.05` | Change in the target per incoming press event. |
| PID response time (s) | `1.0` | Approximate time to close 99% of the gap with the normal gains. Lower values make the response faster. |

With execution on press only, PID changes the target on incoming press events; it continues following the target after release. If the input source produces repeated press events while held, those events can produce additional target changes. Use Velocity for continuous movement while held. Additional qualifying triggers adjust the commanded target while the axis is still moving, and an opposite trigger can redirect it before it settles.

For **PID** and **Stepped+PID**, **PID response time (s)** accepts 0.05 to 120 seconds and offers shortcuts for **1s**, **2s**, **3s**, **5s**, and **10s**. This setting scales the response as the axis approaches the target. Use **Stepped+PID** when targets must come from a fixed list of presets.

Enable **Accelerate setpoint steps with faster input** to make rapid presses change the target by larger amounts.

| Acceleration setting | Supplied default | Meaning |
| --- | --- | --- |
| Maximum step multiplier | `4.0` | Largest step relative to the base step. |
| Acceleration starts (triggers/s) | `2.0` | At or below this rate, use the base step. |
| Full acceleration (triggers/s) | `12.0` | Rate that reaches the maximum step. |
| Acceleration curve | `2.0` | Higher values delay the increase toward the maximum step. |
| Idle reset (s) | `0.75` | A pause this long resets acceleration; direction changes reset it too. |

Keep Full acceleration above Acceleration starts. Output remains within `-1.0` to `+1.0`.

## Merge axes

Use axis merging to combine a primary axis with one or more additional axes. For example, merge rudder toe brakes into one virtual axis or combine a stick axis with a separate trim input.

1. Select the primary axis and choose the merge-axis mode.
2. Choose the destination device and axis.
3. In **Merge Information**, select a **Merge Device** and **Merge Axis**. You can also click **Listen** and move the axis, or click **Choose input…** in the listener to pick it from a list.
4. Choose the merge operation.
5. Configure a curve for the additional axis if needed.
6. Test each source separately, then move them together.
7. Add further merge entries only after the first combination behaves correctly.

![Merge Axis mode targeting the gex-1 X axis and averaging the primary axis with an additional pedal axis](../assets/virtual-remap-merge-axes.png)

Each merge entry uses the running result as **A** and its selected axis as **B**. On the first step, A is the primary axis. Each step's result becomes A for the next step. The examples below use normalized values, the default output range, and no curves or inversion.

| Merge mode | How it works | Example |
| --- | --- | --- |
| **Add** | Adds A and B. | A = `+0.60`, B = `−0.20` → `+0.40`. |
| **Average** | Gives both axes equal weight. | A = `+0.60`, B = `−0.20` → `+0.20`. |
| **Center** | Subtracts B from A and halves the difference. | A = `+0.60`, B = `−0.20` → `+0.40`. Useful for opposing pedals. |
| **Minimum** | Uses the numerically lower value. | A = `−0.80`, B = `+0.30` → `−0.80`. |
| **Maximum** | Uses the numerically higher value. | A = `−0.80`, B = `+0.30` → `+0.30`. |
| **Maximum Deflection** | Uses A or B farthest from center (0) and keeps its sign. | A = `−0.80`, B = `+0.30` → `−0.80`. |
| **Closest to Center** | Uses A or B closest to center (0). | A = `−0.80`, B = `+0.30` → `+0.30`. |
| **Weighted Blend** | Uses the selected percentage from B and the remaining percentage from A. | A = `+0.60`, B = `−0.40`, B weight = `20%` → `+0.40`. |
| **Switch Override** | Uses B while the override input is active. It uses A when the input is inactive. | A = `+0.60`, B = `−0.40` → `−0.40` while held and `+0.60` after release. |
| **Scale** | Multiplies A by the signed value of B. | A = `+0.60`, B = `−0.50` → `−0.30`. |
| **Scale half** | Uses B's distance from center as the multiplier and reverses the result when B is negative. | A = `+0.60`, B = `−0.50` → `−0.30`. |
| **Scale (centered)** | Maps B's full travel to a 0–100% multiplier. | A = `+0.60`, B = `0` → `+0.30`. |
| **Scale half (centered)** | Uses B's distance from center as a positive multiplier. | A = `+0.60`, B = `−0.50` → `+0.30`. |
| **Trim** | Uses B's full travel to offset A. | A = `0`, B = `−0.50` → `+0.25`. |
| **Trim (centered)** | Uses B as a centered trim control for A. | A = `0`, B = `−0.50` → `−0.50`. |

**Maximum Deflection** and **Closest to Center** both select **B** on a tie. With A = `−0.50` and B = `+0.50`, both return `+0.50`.

### Set a blend weight or override input

- For **Weighted Blend**, set **Axis B weight**. At `0%` the step uses only A, at `50%` it averages the axes, and at `100%` it uses only B.
- For **Switch Override**, use **Listen** beside **Override input** and press a joystick button, or click **Choose input…** in the listener. The picker also supports Loopback, keyboard and mouse buttons via the virtual keyboard, configured OSC and MIDI button inputs, States, Stream Deck, and Overlay buttons. Pressing or releasing the input updates the output even when both axes are stationary. A State selects B while it is on.

Output range and inversion can affect the final value. For opposing axes such as toe brakes, start with **Center** and move each pedal separately. Use **Reverse Axis** to reverse the primary input or **Invert Merged Output** to reverse the final result.

![Merge Axis with Center selected and the per-input Output Curve and Clear Curve controls under Merge Curve](../assets/virtual-remap-merge-step-curve.png)

Use the row’s **Merge Curve → Output Curve** to shape the added input before that step. The main **Output Curve** shapes the primary input before the first merge step. [Choose which axis to curve](../curve_editor_user_guide.md#choose-which-axis-to-curve)

When axis repeaters are enabled, each merge entry shows a **Step Output** value for its selected source axis. The main **Output** preview reflects the combined result and updates when either the primary axis or an additional merge axis moves. Use both displays to check which input changes the result before testing in the target application.

## Startup and output options

### Startup state

Where displayed, the startup synchronization controls let you initialize an output from a configured default or the source input. Test startup with the source in more than one position to confirm that the initial output is appropriate.

The five button-to-axis modes initialize separately from the general synchronization controls: they apply **Initial axis value**, or reuse the virtual output position when Auto is active. See [Set the startup position](#set-the-startup-position).

### Local and remote output

Enable **Custom output configuration** to open the **Output Configuration** panel for this mapping.

| Option | Output destination |
| --- | --- |
| **Local** | Sends output to the local GremlinEx instance. |
| **Remote** | Sends remote output to all clients allowed by the active remote client filter. |
| **Selected clients** | Limits this mapping's remote output to checked clients. You can also enable **Local**. |

To choose clients for one mapping:

1. Enable **Selected clients** and click **Select…**.
2. Check the clients you want by name or IP address. Inside the picker, use **Refresh** to request discovery of running clients. Use **Edit Clients…** to manage the known-client list.
3. Click **OK**. The checklist stays visible in the action editor so you can enable or disable individual clients. The selection is saved with the mapping.

If the checklist has no checked clients, remote output goes to all clients allowed by the active remote client filter. If you check clients, the mapping sends only to the checked clients that are available and allowed by that filter. A checked client that is offline does not cause the mapping to broadcast. For connection setup and profile-wide filtering, see the [Remote Control guide](../remote_control.md).

Leave **Only send to remote when profile is in remote mode** checked to follow the profile's remote routing. A button-like input can switch that routing with commands such as **Enable Remote Control (exclusive)** or **Enable Concurrent Local and Remote control**. Leave **Paired Group Member** unchanged unless the mapping is part of a paired setup.

Maestro bridge connections and GEX client routing are configured separately. Local Maestro output uses the bridge in **Tools → Maestro Devices…**. When GEX remote broadcast is enabled, Virtual Remap can also send Maestro mappings to remote GEX clients. Each client resolves the virtual output on its side.

### Release and display options

| Option | Use |
| --- | --- |
| Ignore release | Suppresses release handling where supported. Normally leave it off for a momentary mapping. |
| Auto Release | Requests release handling for inputs/containers that need it. Test the entire press/release cycle. |
| Show button grid | Shows the output assignment grid. |
| Override input type | Changes how the action interprets the source input. |

## Worked examples

[See Virtual Remap examples in Use Cases and Solutions](../use_cases_and_solutions.md#virtual-remap-examples).

## Troubleshooting

| Symptom | Check |
| --- | --- |
| No virtual output | Profile running; correct profile mode; action/container enabled; destination connected; valid output selected; local/remote routing. |
| Virtual output works, but the game does not respond | The game is bound to the selected virtual device and output rather than the physical control or another virtual device. |
| Desired axis, button, or hat is missing | The selected destination actually exposes that output type and number. |
| Output moves backward | Reverse Axis, final merge inversion, and other curves or reversal settings. |
| Axis does not reach the expected endpoints | Output Scale, output curves, merge operations, and any range-changing action on that output. |
| Relative axis keeps moving at center | Enable Use relative value for deflection-scaled updates; verify the source returns near zero. |
| Button remains on | Press/toggle behavior, Ignore release, missing Release action, or a container that does not deliver release events. |
| One press causes two adjustments | Both press and release selected, duplicate actions targeting the output, or repeated input events. |
| Pulses are missed | Increase pulse duration; verify the destination button and trigger condition. |
| Axis-range button activates at the wrong position | Observe the processed axis value and review the configured range. |
| Secondary input does nothing | Enable reverse-input latching; verify Keyboard/Joystick selection, device, input, hat direction, and relevant conditions. |
| Stepped axis starts at an unexpected value | Check Initial axis value, the selected Start Index, and whether Auto is active. Preset selection now copies the preset into Initial axis value. |
| Stepped axis stops changing | It may have reached the first or last preset. |
| Stepped+PID jumps immediately on profile start | Expected for a fixed startup value. Smoothing applies to subsequent target changes. |
| Game misses an axis bump | Check the game's bound axis. Increase **Bump delay (ms)** or **Bump offset**, then trigger the bump again. |
| PID output continues after release | The axis is finishing its move to the target. Adjust **PID response time (s)** to change how quickly it approaches the target. |
| PID moves in the wrong direction | Verify which control is primary and which is latched. If the PID direction selector has no effect, swap those assignments. |
| Encoder feels too fast or too slow | Min Step, Max Step, acceleration frequencies, Curve Power, and Timeout. |
| Merged axis jumps or disagrees with expectations | Source rest positions, curves, operation order, conflicting writers to the same output, and final inversion. |
| Maestro device is missing from Device | Maestro module enabled; bridge running; correct host, service port, and reply settings; device active on host and included in Gremlin; Apply to Gremlin completed. |
| A remote client does not receive output | Check the mapping's client checkmarks, the active remote client filter, and whether the client is connected. Use **Refresh** inside **Select…** to update the list. |
| Maestro output goes to the wrong computer | Check the Maestro Bridge host for the instance that is running the output. |

When diagnosing a problem, temporarily reduce the mapping to one action with no extra curve or merge. Verify the input event, the virtual output, and then the target application's binding in that order.
