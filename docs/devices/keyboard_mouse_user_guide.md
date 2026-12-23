# Keyboard and mouse inputs

Use a key, key combination or mouse button to trigger a mapping in the active profile mode. For example, you can make a mouse side button operate the same virtual joystick button as a physical switch.

## Capture a shortcut

1. Stop the profile, select the keyboard tab and choose the edit mode.
2. Under **Keyboard/Mouse Inputs**, click **Listen**. Hold any modifiers, press the main key and release the combination. To choose keys on screen, use **Select Keys**.
3. Check the resulting row. For a shortcut such as **Ctrl+F9**, confirm that both keys appear together.
4. Add a **Basic** container and a [Virtual Remap](../actions/map_to_virtual_user_guide.md) action. Choose an unused virtual button. Activate the profile and verify that the button presses and releases in **Input Viewer**.

## Use a mouse button

Start **Listen** and press the mouse button you want to map. Check the captured button before adding the action. To share one command across a key and a mouse button, send both to the same [Loopback button](loopback_device_user_guide.md) and put the game action there.

To send a shortcut or click from another input, use [Map to Keyboard/Mouse Ex](../actions/keyboard_ex_user_guide.md). For pointer motion, use [Map to Mouse Ex](../actions.md#map-to-mouse-ex).
