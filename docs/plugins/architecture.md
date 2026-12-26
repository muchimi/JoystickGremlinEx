# User plugin architecture

A user plugin runs inside GremlinEx. It can turn a shortcut, a sensor reading or a change of mode into an input that the profile author can map. For example, **Step Dial** turns **Left Ctrl + Up** into a full-scale axis value. The profile decides which virtual controller moves.

![GremlinEx m77 user plugin architecture. Bound controls and live data enter a Python instance. Its device sends inputs to profile mappings, while telemetry and Web services update displays. The profile saves settings and bindings.](../assets/gremlinex-user-plugins.png)

[Open the full-size diagram](../assets/gremlinex-user-plugins.png)

## Follow a shortcut to a gamepad

Read the upper arrows from left to right. A **trigger** calls Python. A **plugin input** carries the result back to GEX, where the user can assign actions.

1. **Keyboard.** The user binds **Left Ctrl + Up** to **Maximize** in **Configure Triggers**. When the chord is pressed in an allowed mode, GEX calls the registered handler. A [Keyboard/Mouse mapping](writing_a_plugin.md#jump-to-either-end-with-left-ctrl-and-the-arrow-keys) can also send the trigger over OSC.
2. **Plugin instance.** Step Dial calls `_maximize()`. With four steps on each side of center, it sets its counter to 4 and divides by 4 to obtain **+1.0**.
3. **Plugin device.** The call `setAxisInputValue("position", 1.0)` updates **Dial position**. GEX checks the input's mode, calls any registered input observers and forwards the active event to the mapping system.
4. **Profile mapping.** GEX evaluates the mapping's conditions. If they pass, [Virtual Remap](../actions/map_to_virtual_user_guide.md) sends the value to the selected Maestro gamepad's left stick X axis.
5. **Game.** The game reads the virtual controller on the bridge host. With a full, uninverted range, the stick moves all the way right. Releasing the shortcut leaves the dial there.

**Dial position** is a software input inside GEX. The Maestro gamepad is the output that the game sees. You can change the destination to a joystick axis by editing the mapping without changing the plugin.

## Follow the same value to a display

The lower arrows show how data reaches displays. A plugin can also receive data without a shortcut. For example, [OpenTrack](../devices/opentrack_user_guide.md) receives UDP packets and converts pose readings into six axes.

Step Dial publishes its latest movement at `/step-dial/position`. Several consumers can use that one reading.

| Consumer | What happens when the dial reaches +1.0 |
| --- | --- |
| [Telemetry backing module](writing_a_plugin.md#turn-a-telemetry-reading-into-a-mappable-button) | The optional Dial Limit module pulses **Reached either end**. The profile can map that button to a sound. |
| [GEX Web Panel](writing_a_plugin.md#feed-a-designer-page-from-the-same-reading) | A page module converts the reading to 100 and publishes it to a display widget. |
| [Bitfocus Companion](writing_a_plugin.md#send-output-to-bitfocus-companion) | A display bound to the telemetry address can show **100%** using a feedback callback. |

These displays report the plugin's requested position. They cannot tell whether the game accepted it. To show the actual position of a control in a simulator, bind the display to telemetry reported by the simulator. Step Dial's own reading expires after two seconds without a change, even while the virtual stick stays at its last position.

## What the profile owns

The **Plugins** tab manages instances of a Python file. GEX imports the file to find `plugin_class`, so only select code you trust. By default a profile can contain one instance of that plugin. A [multi-instance plugin](writing_a_plugin.md#choose-a-singleton-or-multiple-instances) can expose separate devices for controls such as trim and zoom.

| Stage | What GEX does | What the plugin does |
| --- | --- | --- |
| Load or add | Creates the instance, restores saved settings and reconnects mappings using stable IDs. | Registers settings panels, triggers and inputs. Declares conditions and telemetry after settings load. |
| Edit and save | Stores the plugin reference, instance ID, settings, bindings and mappings in the profile. | Writes configuration through its XML hooks. Keeps temporary values such as counters in memory. |
| Activate | Registers trigger bindings and calls `start()`. Starts the optional telemetry backing module after the plugin starts. | Reads settings, initializes runtime state and connects timers, event listeners or data sources. |
| Stop | Stops the backing module and calls `stop()`. Keeps the instance available for editing. | Disconnects runtime listeners, stops timers and releases connections it opened. |
| Remove | Detaches the instance and removes its inputs, conditions, telemetry registrations and Web mounts. | Releases any remaining resources it owns. |

## Where modes and conditions apply

The trigger binding and the plugin input each have a mode scope. A trigger can run Python while the resulting input is outside its active mode. Even when both are active, a condition on a container or action can still prevent output.

For example, **Dial at center** answers whether the current position is zero. **Reached center** sends a single press and release when the dial moves to zero. Use the condition to allow another control only while centered. Map the button to play a sound once on arrival.

If the dial moves but the gamepad does not, check **Dial position** first, then the mapping's mode and conditions, then the virtual controller on the bridge host. A working display confirms the telemetry path only.

## Related guides

- [Write a custom GEX plugin](writing_a_plugin.md) and [download Step Dial](../examples/step_dial.py).
- [User Plugin API](../user_plugin_api.md) covers registration methods, callbacks and scripting decorators.
- [General architecture](../index.md#general-architecture) shows how GEX connects physical devices, drivers, games and displays.
