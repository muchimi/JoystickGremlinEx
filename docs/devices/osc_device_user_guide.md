# OSC Device User Guide

Use the **OSC** device tab to map controls from a touch panel, another app, script or GEX telemetry module. GremlinEx (GEX) receives Open Sound Control messages over UDP or from enabled telemetry modules specific to a particular game. A message has an address such as `/gex/test/button` and can carry arguments such as a button state or a fader position. [OSC 1.0 specification](https://opensoundcontrol.stanford.edu/spec-1_0.html)

## Connect the sender to GEX

1. Open **Options → Modules** and enable **OSC**. Restart GEX if you changed the setting.
2. Open **Options → OSC/MIDI** and check **Enable OSC**. Note the **GremlinEx IP** and **Input port**. The default UDP input port is `8000`.
3. Set your panel or app’s OSC destination to that IP and input port. For a panel on another device, use **Select** next to **GremlinEx IP** to choose the GEX computer’s LAN address. A sender on the same PC can send to the displayed address too. Use `127.0.0.1` if GEX is listening on loopback.
4. If Windows Firewall blocks a sender on your LAN, allow inbound UDP to the selected input port on the private network.

![Options dialog on the OSC/MIDI tab showing Enable OSC, GremlinEx IP, and Input port.](../assets/gex-options-osc.png)

To switch Bitfocus pages from a GEX action, see [Bitfocus internal OSC commands](bitfocus_companion_setup_guide.md#internal-osc-commands). Use **Map to OSC** with the GremlinEx IP and input port for local loopback.

**Output IP** and **Output port** are defaults for messages sent from GEX. The default output port is `8001`. Use the receiving app’s listen port when sending feedback.

## Telemetry support

When you enable a module for a game that supports telemetry, telemetry OSC inputs become available to the OSC device for mapping.  These data points come from internal telemetry modules that receive data from supported games.
These OSC entries are predefined.

## Add an OSC input

1. Open your profile, select the edit mode, and open the **OSC** tab.
2. Click **Add**. In **OSC Input Mapper**, enter the address in **Cmd**, including the leading slash. To learn an address and its arguments, click **Listen for input**, then operate the panel control once. The listener shows the IP and port it is using.
3. Select **Message only** so messages with the same address can carry different values. Select the **Action mode** for the control. For a captured message with several arguments, choose the one to use under **Source**. For example, you can add two axis inputs for an XY pad with the same address and select a different argument on each row.
4. Click **OK**. Select the input row, add a **Basic** container and an action, then save and activate the profile to test it.

![OSC Input Mapper showing the Cmd field, Button action mode, Message only, Trigger on message, and the Listen button.](../assets/osc-input-mapper.png)

| Sender | Input setup | Result |
| --- | --- | --- |
| Momentary button or switch that sends `1` and `0` | Select **Button** and leave **Trigger on message** off. | A nonzero value presses the button. Zero releases it. |
| Command with no arguments | Select **Button** and enable **Trigger on message**. Set the release delay. | GEX presses the button when the message arrives and releases it after the delay. **Autorelease on no arg messages** in **Options → OSC/MIDI** also enables this behavior for argument-free button messages. |
| Fader, slider, or numeric reading | Select **Axis**, choose the argument, and set **Min range** and **Max range** to match the sender. | GEX sends a value when the argument changes. The configured range maps to `−1.0…+1.0` and readings outside it clamp to the nearest end. |
| Numeric update you want to handle as a press | Select **Change**. | GEX emits a press for each matching numeric message, including zero. Use a press-triggered action. |
| Custom conditions on any argument | Select **Trigger** and open **Triggers…**. | Each rule chooses when the mapping fires and what value it receives. |

## Map game telemetry

See the [Game Telemetry User Guide](../telemetry_user_guide.md) for supported integrations, connecting the game, and displaying telemetry on a panel.

On the **OSC** tab, use **Add Telemetry** for game data and **Add** for user-defined OSC messages. Choose a **Module** to filter the catalogue, then select a **Command**. The game module supplies its registered OSC address, such as an address under `/msfs/` or `/star-citizen/`. The same addresses and arguments are available to [overlay axis and button bindings](../obs_overlay.md#bindings). Enable the OSC module and the game’s telemetry integration in GEX. Game telemetry runs inside GEX and needs no external OSC sender.

![OSC tab toolbar with Add for a custom address and Add Telemetry for a game data point.](../assets/osc-device-controls.png)

The selected command's description shows its argument types and units, along with any expected values supplied by the module. Use these details to choose the argument and condition for a trigger or the argument for an overlay counter.

Use **Profile Options → Telemetry…** or the **Profile telemetry settings** button on the OSC tab to choose which data points the profile processes. Settings apply when you confirm the dialog and are stored when you save the profile. Older profiles start with every point enabled. Points used by OSC mappings or overlay counters stay enabled, including mappings in other modes and on other overlay pages. Remove all mappings for a point before disabling it. MSFS omits disabled points from its SimConnect requests. Star Citizen uses its existing stream and filters decoded vehicle states in GEX.

### Configure triggers

Select **Trigger** under **Action mode**, then open **Triggers…** and configure at least one rule. Each row selects an argument by its 1-based position in the message. The same editor works for UDP messages and game telemetry.

| Condition | When it fires |
| --- | --- |
| **Message received** | Each incoming OSC packet at the mapped address, including identical or argument-free packets. With **Condition state**, each packet produces a press and release. |
| **Nonzero / zero** | A nonzero value activates the condition. Zero deactivates it. |
| **In range** or **Outside range** | A numeric argument enters the selected region. In range includes both endpoints. |
| **Range entered** or **Range exited** | A numeric argument moves into or out of the range. Both endpoints are inside, and the first reading establishes where the value starts. |
| **Greater than** or **Less than** | A numeric argument crosses the target. An optional offset adds a rearm margin. |
| **Gate crossed**, **Gate crossed (low to high)**, or **Gate crossed (high to low)** | A numeric argument moves from one side of the target to the other in the selected direction. Landing exactly on the target waits for the next reading off the target. A gate crossing sends a momentary press with the selected output. |
| **Numeric change** | The first reading, then when the difference from the last emitted reading reaches the offset. Zero sends every distinct reading. |
| **Text equals** or **Text differs** | A text argument meets the comparison. Text comparisons ignore case. |
| **Text changes** | A text argument changes after GEX receives its initial value. |

Check **Advanced output** in the OSC input editor to show the output and pulse timing controls under **Triggers…**. The checkbox is off by default. New rules default to **Condition state**, and previously configured outputs stay active when the controls are hidden.

Choose **Condition state**, **Raw argument**, **Scaled argument**, **True**, **False**, or **Fixed number** for each trigger’s output. Conditions using **Condition state** keep the button pressed while any of them match. Other outputs fire independently when their rule becomes true or detects a change. Scaled outputs use the input’s **Min range** and **Max range**. Use **Axis** for mappings that require a joystick axis input.

To gate a specific action or container using an OSC argument, add a [Telemetry Condition](../usage.md#telemetry-and-osc-conditions) to the mapping.

| Button output | What the mapping receives |
| --- | --- |
| **Pulse** | A press (`1`), followed by a release (`0`) after **Delay (ms)**. |
| **Hold** | A press while the condition stays active. For **Range entered**, that means while the reading stays inside. For **Range exited**, it means while the reading stays outside after an exit. A directional gate holds on the destination side. A bidirectional gate or a change rule sends a momentary press and release. |
| **Press** | A single event with value `1` and `is_pressed=True`. |
| **Release** | A single event with value `0` and `is_pressed=False`. |
| **Pulse repeat** | A series of pulses while the condition stays active. **Delay (ms)** is the press duration. **Interval (ms)** is the time from release to the next press. A bidirectional gate restarts the repeat on another crossing. A value or text change sends one pulse. |

### Example low-altitude announcement in MSFS

[See Example low-altitude announcement in MSFS in Use Cases and Solutions](../use_cases_and_solutions.md#example-low-altitude-announcement-in-msfs).

## Bitfocus Companion example

[See Bitfocus Companion example in Use Cases and Solutions](../use_cases_and_solutions.md#bitfocus-companion-example).

## Test a button from the same PC

Create a **Button** input with address `/gex/test/button`. Add **Play Sound/TTS** with a short sound and enable **Execute on press** only. Save and activate the profile. Send an OSC integer `1` and then `0` from your panel, or run this Python 3 example. Replace the IP and port with the values in **Options → OSC/MIDI**.

```python
import socket
import struct
import time


def osc_string(value):
    data = value.encode("ascii") + b"\0"
    return data + b"\0" * (-len(data) % 4)


destination = ("127.0.0.1", 8000)
header = osc_string("/gex/test/button") + osc_string(",i")
with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sender:
    sender.sendto(header + struct.pack(">i", 1), destination)
    time.sleep(0.2)
    sender.sendto(header + struct.pack(">i", 0), destination)
```

You should hear the sound once. The input should return to released when the second message arrives. [Play Sound/TTS User Guide](../actions/play_sound_user_guide.md)

## Import several inputs

Click **Import** on the **OSC** tab and paste one address per line. Use `B` for a button, `BNP` for an autorelease button, `A` for an axis, or `C` for Change. An address without a suffix defaults to a button.

```text
/panel/lights B
/panel/gear/pulse BNP
/panel/throttle A
/panel/selector C
```

Import adds input definitions to the selected mode. Add actions to the resulting rows and save the profile.

## Send feedback to a panel

To drive a panel indicator from a GEX mapping, add **Map to OSC Ex** to the source control. Set **Target IP** and **Target Port** to the panel’s OSC listener. Enter its address in **Command**, use **Add Argument** for the value it expects, then click **Test** and check the panel. Use a separate feedback address if the panel echoes updates back to GEX. [OSC actions](../actions.md#map-to-osc)

## Troubleshooting

| Symptom | Check |
| --- | --- |
| The OSC tab is missing | Check **Options → Modules → OSC** and restart GEX. Also check the device visibility filter. |
| The listener captures nothing | Check the sender’s destination against the IP and port shown by the listener. Use UDP, check the firewall for a LAN sender, and make sure another program has not taken that IP and port. |
| Capture works but the action does nothing | Activate the profile in the mode containing the mapping. Check the address, selected argument, action mode, and press/release settings. |
| A button stays pressed | Send a zero value to release it, or use autorelease for a sender that only sends pulses. |
| The fader never reaches center or the endpoints | Check the selected argument and set **Min range** and **Max range** to the sender’s actual range. |

To log incoming addresses and arguments, turn on **Enable Verbose Log Mode** and **OSC** under **Options → Verbosity**, then restart GEX and check `system.log`. [Log file location](../usage.md#log-file)
