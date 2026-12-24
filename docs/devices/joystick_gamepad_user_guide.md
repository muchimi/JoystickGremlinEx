# Joysticks and gamepads

Use a device tab for a DirectInput joystick, throttle, pedal set or wheel, or an XInput gamepad. Each device lists the controls it reports. A HOTAS can appear on separate stick and throttle tabs.

## Map a control

1. Connect the controller, stop the profile and select the device and edit mode. Move one control at a time in **Input Viewer** to identify its number and type.
2. Select the matching row. If a row is hidden, use [Input Filter Options](../input_panel_user_guide.md#hide-or-restore-joystick-inputs) to show it.
3. Add a **Basic** container and choose an action. Save and activate the profile, then check the destination in **Input Viewer** before binding it in the game.

| Input | Example mapping |
| --- | --- |
| Axis | Map a throttle to a virtual joystick axis with [Virtual Remap](../actions/map_to_virtual_user_guide.md). Check idle and full power at both ends. |
| Button | Send the game’s landing gear shortcut with [Map to Keyboard/Mouse Ex](../actions/keyboard_ex_user_guide.md). |
| Hat | Map a camera hat to a virtual hat and check the cardinal and diagonal directions. |

## Map individual hat positions

GremlinEx keeps the original hat row and adds nine button rows for each hat switch. Existing profiles keep their whole-hat mappings. You can use both kinds of input at the same time.

| Choose this row | What the action receives | Example |
| --- | --- | --- |
| Whole hat | The current direction, including diagonals and center | Pass the hat through to a virtual joystick with [Virtual Remap](../actions/map_to_virtual_user_guide.md#hat-to-virtual-hat). |
| Any direction | A button press when the hat enters that position and a release when it leaves | Hold **North** to trim up and **South** to trim down. |
| **Center** | A press when the hat returns to center and a release when it moves away | Recenter the camera on press. |

Moving directly from **North** to **North-East** releases **North** and presses **North-East**. The center button stays released throughout that move.

### Assign a command to one direction

1. Stop the profile and open the controller tab. With button highlighting enabled, move the hat and hold it in the desired direction. The editor selects that position's button row. Returning to center keeps that direction selected by default. To select **Center** instead, enable **Highlight hat center on return** under **User Interface → Highlight Options** in Global Options.
2. Add a container and action just as you would for a joystick button. For example, use [TempoEx](../containers/tempoex_user_guide.md) to give a tap and a hold in the same direction different commands.
3. Save and activate the profile. Test the direction, a neighboring diagonal, and the return to center.

Use [Input Filter Options](../input_panel_user_guide.md#hide-or-restore-joystick-inputs) to show only the rows you need. Hiding a row leaves its mappings active.

## Check axis travel

[Calibrate](../usage.md#axis-calibration) the endpoints first. Return a self-centering stick to neutral and check for drift. A throttle can rest anywhere along its travel, so avoid adding a center deadzone unless you need a detent there.

For jitter across the range, follow [Axis filtering](../input_panel_user_guide.md#axis-filtering). For finer control near center, adjust the [response curve](../curve_editor_user_guide.md). If the game responds twice, check whether both the physical and virtual controls are bound to the same command.
