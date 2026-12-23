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

## Check axis travel

[Calibrate](../usage.md#axis-calibration) the endpoints first. Return a self-centering stick to neutral and check for drift. A throttle can rest anywhere along its travel, so avoid adding a center deadzone unless you need a detent there.

For jitter across the range, follow [Axis filtering](../input_panel_user_guide.md#axis-filtering). For finer control near center, adjust the [response curve](../curve_editor_user_guide.md). If the game responds twice, check whether both the physical and virtual controls are bound to the same command.
