# MIDI inputs

Use a MIDI pad as a button, a fader as a continuous axis or a changing message as a trigger. The available choices depend on the MIDI command.

## Capture a message

1. Connect the controller. Enable **MIDI** under **Options → Modules** and restart if prompted. Under **Options → OSC/MIDI**, check **Enable MIDI**.
2. On the **MIDI** tab, click **Add MIDI Input**. Select the input port and use **Listen** while operating just one control. Use **Refresh Ports** if you connected the device after opening the dialog.
3. Check the detected port, channel and command. Two knobs may send the same controller number on different channels.
4. Choose a mode, confirm the input and add a container and action to its row. Save and activate the profile.

| Mode | When to use it |
| --- | --- |
| **Axis** | Follow the position of an absolute fader or knob, such as a Control Change fader driving a [virtual throttle](../actions/map_to_virtual_user_guide.md). |
| **Button** | Use a pad or key with distinct pressed and released states. Test both edges. |
| **Change** | Trigger an action when the incoming value changes, for example when selecting a new program. |

For a fader, check both endpoints and the midpoint in **Input Viewer**. If movement jumps between two values, capture the message again and check whether the hardware sends relative steps instead of an absolute position.
