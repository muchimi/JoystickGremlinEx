# SimConnect User Guide

GremlinEx (GEX) uses SimConnect to send commands to Microsoft Flight Simulator 2020 and 2024 and read flight data. Use **Map to SimConnect** to bind a button or axis directly to a cockpit control. Use **Simconnect Options** to switch GEX profile modes when you change aircraft. To use simulator readings as inputs, see [Use MSFS telemetry](#use-msfs-telemetry).

For a first-time walkthrough from connecting to MSFS through adding a live gauge, see the [Microsoft Flight Simulator SimConnect User Guide](../devices/msfs_simconnect_user_guide.md).

## Enable SimConnect and connect to MSFS

1. In GEX, open **Options → Modules**, enable **SimConnect (MSFS)**, and restart GEX if you changed the setting.
2. Start MSFS on the same PC and load into the aircraft you want to test.
3. Open your GEX profile and select the edit mode, device, and input you want to map. Add **Map to SimConnect** in a **Basic** container.
4. With the profile stopped, click **Connect to MSFS** in the action. Wait for **MSFS Connected** and check the aircraft name shown beneath the connection controls. You can also open the connection from **Tools → Simconnect...**.

![Map to SimConnect showing the Connect to MSFS, Test Command, Command Catalog, and Simconnect Options buttons, with a landing-light trigger example.](../assets/simconnect-button-action.png)

Standard SimConnect events and writable simulator variables work with this setup. Install the [GremlinEx WASM bridge](#install-the-wasm-bridge-for-calculator-code) to run calculator expressions.

## Browse and edit the command catalog

In **Map to SimConnect**, open **Command Catalog**. Search by command name, expression text, or aircraft. Narrow the results by aircraft, system, direction, or command type. **Input to MSFS** includes SDK events and calculator commands that control the simulator. **Output from MSFS** includes telemetry, and **Both** shows entries that support reads and writes.

- Select **Use command** to fill the action with a writable SimVar, an SDK event, or a calculator expression. For an indexed SimVar, enter the index or component name first. Use **Browse Release Commands** to select a separate calculator expression for release.
- Choose **Refresh HubHop** to download or update community presets for MSFS. GEX saves them for offline use in the plugin catalog when running from source and in the user catalog in a packaged build. HubHop potentiometer presets use the 0–1023 input range. [HubHop](https://hubhop.mobiflight.com/)
- With MSFS connected, select **Read from MSFS** to preview a SimVar or a calculator preset that reads a single A: or L: variable. Compound output expressions and SDK events that require multiple parameters are available to browse and copy. Use **Open reference** to view the source and any parameter details.
- Open **Edit Catalog** and select a built-in or HubHop entry. **Create override** fills in its settings and saves your version in the local catalog. Removing an override of a bundled entry brings the original back. **Duplicate selected** creates a separate entry from the same settings. Use **Export mine** to share your entries and **Import** to add a shared catalog. Imports update matching entries by ID.

![SimConnect Command Catalog showing the search field, four filter dropdowns, results and command details, and Use command at the bottom.](../assets/simconnect-command-catalog.png)

### Maintain the GEX distribution catalog

When running GEX from source, **Rebuild SDK catalog** scans the official MSFS 2024 SimVar and key event tables and updates the plugin catalog. **Refresh HubHop** updates the HubHop entries in the same file. Include the resulting `simconnect_catalog.jsonl.gz` with the release source. [SimVars](https://docs.flightsimulator.com/msfs2024/retail/programming-apis/simvars/simulation-variables/) [Key events](https://docs.flightsimulator.com/msfs2024/retail/programming-apis/key-events/key-events-index/)

GEX loads the plugin catalog and overlays matching entries from the user catalog. Both files use gzip-compressed, versioned JSON Lines. Shared catalogs can also use plain UTF-8 JSON Lines.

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

![Map to SimConnect axis example showing Selected command, Ranged output, inversion, and input and output ranges.](../assets/action_map_to_simconnect.png)

If the lever needs separate commands at detents, see [Gated Axis gate-crossing actions](gated_axis_user_guide.md#configure-gate-crossing-actions) and [ranged scaling](gated_axis_user_guide.md#ranged-scaling).

Aircraft can respond to different events for the same control. If the standard event has no effect, use the event or calculator expression documented for that aircraft.

## Fenix A320 series FCU demo

The **Fenix A320 FCU** Web overlay in the local **msfs** profile uses named Loopback buttons and Map to SimConnect calculator actions in the **FENIX A320** mode. Load the Fenix aircraft, activate that profile and mode, then select **Fenix A320 FCU** under **Overlay** and choose **Open in browser**. The profile publishes the Fenix display values and annunciators under `/msfs/custom/fenix-fcu/`.

![Fenix FCU and captain barometric controls with sample telemetry](../assets/fenix_a320_fcu_overlay.png)

Drag a knob’s rim or scroll over it to change its setting. Right-click a knob to pull it. On a touchscreen, hold **PUSH** or **PULL** on the cap. The altitude outer selector sets **100** or **1000** ft steps. Select **inHg** or **hPa** using the labeled buttons above the captain’s barometric knob or the outer ring. Push the barometric knob for the local reference and pull for **STD**. The button lights and display windows reflect simulator data. [Fenix autopilot presets](https://hubhop.mobiflight.com/aircraft/msfs/fenixsim/a320/autopilot/) · [Fenix EFIS presets](https://hubhop.mobiflight.com/aircraft/msfs/fenixsim/a320/efis/)

The [Fenix A320 FCU overlay package](https://raw.githubusercontent.com/muchimi/JoystickGremlinEx/develop/examples/Fenix%20A320%20FCU.gexoverlay) contains the layout. Its controls and readouts use the matching Loopback mappings and custom telemetry points in the MSFS profile. The commands require the GremlinEx WASM bridge.

## Install the WASM bridge for calculator code

1. Close MSFS and extract the GremlinEx WASM release archive. Copy the whole `gremlinex-module` folder into your simulator’s **Community** folder so the package manifest is at `Community/gremlinex-module/manifest.json`. See the [WASM module download and compatibility notes](../resources.md#gremlinex-wasm-msfs-module).
2. Restart MSFS and load an aircraft. In the action, connect and select **Calculator**. Enter `(>K:AP_MASTER)` in **RPN Expression** to send the autopilot master toggle on an aircraft that supports it.
3. Use **Test Command** with the profile stopped and check the cockpit response. To send a different expression when a switch is released, enable **Separate Release Expression** and fill in **RPN Expression on release**. **Test Command** sends the main expression. Test a separate release with the profile active.
4. Use **Calculator (value)** for an expression that takes the mapped input value. Put `{#}` where GEX should insert the number, as in `{#} (>K:AXIS_THROTTLE1_SET)`. Set the output range to match the command’s expected values.

For add-on aircraft, use the event or variable name, units, and value documented for the specific cockpit control.

![Map to SimConnect in calculator mode, with the expression editor visible.](../assets/action_map_to_simconnect_calculator.png)

## Switch profile modes by aircraft

Use **Simconnect Options** to assign a profile mode to each aircraft. The configuration guide walks through finding variants, assigning modes, and verifying automatic switching. [SimConnect Configuration User Guide](simconnect_configuration_user_guide.md#find-and-assign-aircraft)

## Use MSFS telemetry

For flight data such as airspeed, position, heading, autopilot modes, lights, brakes, or steering angle, enable the **OSC** module and open **OSC → Add Telemetry**. Choose **MSFS**, pick a command, and configure the input as an axis, button, or trigger as appropriate. Telemetry uses the SimConnect session inside GEX. Connect from **Map to SimConnect** or **Simconnect Options** to check that MSFS is reachable.

You can also display telemetry in an overlay **Counter** with a **Game telemetry (OSC)** dataset. Use **Simconnect Options → Telemetry…** to choose which MSFS data points the current profile processes. See the [OSC telemetry setup and low-altitude warning example](../devices/osc_device_user_guide.md#map-game-telemetry) and the [overlay telemetry settings](../obs_overlay.md#bindings).

To add a reading to the current profile, select **Add custom point…** in **Simconnect Options → Telemetry…**. Enter a display name, an OSC path, and an SDK SimVar with its unit. For example, use `engine/rpm` as the path, `GENERAL ENG RPM:1` as the SimVar, and `RPM` as the unit. Select **Boolean** for an on/off reading. Click **OK** to apply your changes, then save the profile. The point appears in the MSFS telemetry picker at `/msfs/custom/engine/rpm`.

## Capture and recall a situation

Connect to MSFS and start a flight. Open **Simconnect Options → Situations…**, enter a name, and click **Capture Current Flight**. GEX stores the simulator's native flight file under `simconnect/situations` in the GEX user data folder. It contains the aircraft and livery, location, heading, and the equipment state recorded by MSFS.

Choose a saved situation and click **Recall Situation**, or add **Map to SimConnect** to a button, switch its mode to **Situation**, and select the saved flight. The action defaults to recall on press. GEX tries to connect automatically when you recall a situation. Recall asks MSFS to load the saved flight and replaces the current flight. The saved aircraft and livery must be available in the simulator.

To add existing MSFS flight files, click **Open Folder** in **Situations…**, copy the `.FLT` files into that folder, and click **Rescan**. **Situation** mode in **Map to SimConnect** also has a **Rescan** button. GEX still reads captures in the older `simconnect-situations` folder.

## Troubleshooting

| Symptom | What to check |
| --- | --- |
| **Map to SimConnect** is missing or the action shows **SimConnect Disabled** | Check **Options → Modules → SimConnect (MSFS)** and restart GEX after enabling it. |
| GEX could not connect | Wait for MSFS to finish loading, then click **Connect to MSFS** again. If you started the profile before MSFS was ready, stop and reactivate it. |
| **Test Command** is unavailable | Stop the profile and check for **MSFS Connected**. |
| GEX says the command was sent but the cockpit does not respond | Check the loaded aircraft, the exact event, and the expected value or range. Try the aircraft-specific control documented by the add-on. |
| Calculator commands report that the bridge is required | Check that `gremlinex-module` is installed directly in **Community** and restart MSFS. A base SimConnect connection can succeed while the bridge is unavailable. |
| The aircraft uses the wrong GEX mode | Check **Current Aircraft**, the assignment for that variant, and the automatic mode switching setting. Make sure the assigned mode exists in the active profile and save any changes. |
