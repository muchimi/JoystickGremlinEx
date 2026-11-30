# SimConnect User Guide

GremlinEx (GEX) uses SimConnect to send commands to Microsoft Flight Simulator 2020 and 2024 and read flight data. Use **Map to SimConnect** to bind a button or axis directly to a cockpit control. Use **Simconnect Options** to switch GEX profile modes when you change aircraft. To use simulator readings as inputs, see [Use MSFS telemetry](#use-msfs-telemetry).

## Enable SimConnect and connect to MSFS

1. In GEX, open **Options → Modules**, enable **SimConnect (MSFS)**, and restart GEX if you changed the setting.
2. Start MSFS on the same PC and load into the aircraft you want to test.
3. Open your GEX profile and select the edit mode, device, and input you want to map. Add **Map to SimConnect** in a **Basic** container.
4. With the profile stopped, click **Connect to MSFS** in the action. Wait for **MSFS Connected** and check the aircraft name shown beneath the connection controls. You can also open the connection from **Tools → Simconnect...**.

Standard SimConnect events and writable simulator variables work with this setup. Install the [GremlinEx WASM bridge](#install-the-wasm-bridge-for-calculator-code) to run calculator expressions.

## Map a button to the landing gear

1. Select a button and add **Map to SimConnect**. Select **SimVar**, then **Block**.
2. In **Selected command**, type and select `GEAR_TOGGLE`.
3. Set **Output mode** to **Trigger** and **Trigger Mode** to **Trigger Only**. Enable **Trigger on press** and clear **Trigger on release** so each press sends one toggle.
4. Connect to MSFS with the profile stopped, then click **Test Command** once. This sends a live command to the selected aircraft. Check the gear handle or indicator in a situation where the aircraft allows gear movement.
5. Save and activate the profile. Press the physical button and confirm that each press toggles the gear once. Clear any duplicate MSFS binding for that button if both GEX and the simulator are handling it.

Use **Value** for a command that expects a specific number, such as a set event that accepts `0` for off and `1` for on. Check the selected command’s description and the aircraft documentation for the supported values.

## Map a throttle axis

1. Select the physical throttle axis and add **Map to SimConnect**. Choose **SimVar → Block** and select `AXIS_THROTTLE1_SET` for engine 1 on an aircraft that responds to the standard event.
2. Choose **Ranged**. GEX maps the normalized input range of `−1…+1` to the command’s output range. The catalogue lists `−16383…+16383` for this event. Check the displayed output range and use the inversion control if the throttle moves backward.
3. With the profile stopped and MSFS connected, move the lever to a safe position and click **Test Command** to send the current axis value once. Save and activate the profile, then check both ends of the lever’s travel. Clear any overlapping throttle assignment in MSFS if the cockpit lever jumps or fights the GEX mapping.

Aircraft can respond to different events for the same control. If the standard event has no effect, use the event or calculator expression documented for that aircraft.

## Install the WASM bridge for calculator code

1. Close MSFS and extract the GremlinEx WASM release archive. Copy the whole `gremlinex-module` folder into your simulator’s **Community** folder so the package manifest is at `Community/gremlinex-module/manifest.json`. See the [WASM module download and compatibility notes](../resources.md#gremlinex-wasm-msfs-module).
2. Restart MSFS and load an aircraft. In the action, connect and select **Calculator**. Enter `(>K:AP_MASTER)` in **RPN Expression** to send the autopilot master toggle on an aircraft that supports it.
3. Use **Test Command** with the profile stopped and check the cockpit response. To send a different expression when a switch is released, enable **Separate Release Expression** and fill in **RPN Expression on release**. **Test Command** sends the main expression. Test a separate release with the profile active.
4. Use **Calculator (value)** for an expression that takes the mapped input value. Put `{#}` where GEX should insert the number, as in `{#} (>K:AXIS_THROTTLE1_SET)`. Set the output range to match the command’s expected values.

For add-on aircraft, use the event or variable name, units, and value documented for the specific cockpit control.

## Switch profile modes by aircraft

Use **Simconnect Options** to assign a profile mode to each aircraft. The configuration guide walks through finding variants, assigning modes, and verifying automatic switching. [SimConnect Configuration User Guide](simconnect_configuration_user_guide.md#find-and-assign-aircraft)

## Use MSFS telemetry

For flight data such as indicated airspeed, altitude above ground, or engine running state, enable the **OSC** module and open **OSC → Add Telemetry**. Choose **MSFS**, pick a command, and configure the input as an axis, button, or trigger as appropriate. Telemetry uses the SimConnect session inside GEX. Connect from **Map to SimConnect** or **Simconnect Options** to check that MSFS is reachable.

You can also display telemetry in an overlay **Counter** with a **Game telemetry (OSC)** dataset. Use **Profile Options → Telemetry…** to choose which data points the profile processes. See the [OSC telemetry setup and low-altitude warning example](../devices/osc_device_user_guide.md#map-game-telemetry) and the [overlay telemetry settings](../obs_overlay.md#bindings).

## Troubleshooting

| Symptom | What to check |
| --- | --- |
| **Map to SimConnect** is missing or the action shows **SimConnect Disabled** | Check **Options → Modules → SimConnect (MSFS)** and restart GEX after enabling it. |
| GEX could not connect | Wait for MSFS to finish loading, then click **Connect to MSFS** again. If you started the profile before MSFS was ready, stop and reactivate it. |
| **Test Command** is unavailable | Stop the profile and check for **MSFS Connected**. |
| GEX says the command was sent but the cockpit does not respond | Check the loaded aircraft, the exact event, and the expected value or range. Try the aircraft-specific control documented by the add-on. |
| Calculator commands report that the bridge is required | Check that `gremlinex-module` is installed directly in **Community** and restart MSFS. A base SimConnect connection can succeed while the bridge is unavailable. |
| The aircraft uses the wrong GEX mode | Check **Current Aircraft**, the assignment for that variant, and the automatic mode switching setting. Make sure the assigned mode exists in the active profile and save any changes. |
