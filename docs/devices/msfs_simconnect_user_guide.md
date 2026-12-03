# Microsoft Flight Simulator SimConnect User Guide

Use GremlinEx (GEX) with Microsoft Flight Simulator 2020 or 2024 to send cockpit commands and display simulator readings. This walkthrough connects both apps on the same Windows PC, maps a hardware button to the landing lights, and adds an airspeed readout.

## Connect GEX to MSFS

1. Open **Options → Modules** in GEX, enable **SimConnect (MSFS)**, and restart GEX if you changed the setting.
2. Start MSFS and load into a parked aircraft. Choose an aircraft whose landing lights you can operate and check from the cockpit.
3. Open or create a GEX profile, then save it. Select your controller and the button you want to map while the profile is stopped.
4. Add a **Basic** container and a **Map to SimConnect** action. Click **Connect to MSFS** and wait for **MSFS Connected**. Confirm the aircraft name shown in the action. [SimConnect action guide](../actions/map_to_simconnect_user_guide.md#enable-simconnect-and-connect-to-msfs)

![Options dialog with Modules selected and SimConnect (MSFS) enabled.](../assets/gex-options-modules.png)

## Map your first cockpit command

1. In **Map to SimConnect**, select **SimVar → Block**. In **Selected command**, choose `LANDING_LIGHTS_TOGGLE`, the standard landing-light toggle event. [Microsoft SimConnect key event index](https://docs.flightsimulator.com/msfs2024/flighting/programming-apis/key-events/key-events-index/)
2. Set **Output mode** to **Trigger** and **Trigger Mode** to **Trigger Only**. Enable **Trigger on press** and clear **Trigger on release** so one press sends one toggle.
3. With MSFS connected and the GEX profile still stopped, click **Test Command** once. Check the switch or lights in the simulator.
4. Save and activate the profile. Press and release the hardware button. If the switch moves twice, check the command’s press and release settings and remove any duplicate landing-light assignment for that button in MSFS.

![Landing lights example in the Map to SimConnect action, showing a SimVar Block trigger on press and the Connect to MSFS and Test Command buttons.](../assets/simconnect-button-action.png)

For a lever or axis, use **Ranged** and check the command’s minimum, maximum, and direction. [Throttle axis walkthrough](../actions/map_to_simconnect_user_guide.md#map-a-throttle-axis)

## Add an airspeed readout

1. Enable **Overlay** under **Options → Modules**. For a browser display, enable Web services under **Options → Overlay/Web**.
2. Stop the profile and open **Overlay/Web**. Under **Web**, add a page and place a **Custom Gauge** from **Meters**. Load the **Piston aircraft airspeed** example.
3. In **Needles**, choose **Telemetry** as the input source and select **MSFS → Indicated airspeed** at `/msfs/airspeed/indicated-kt`. Keep **Argument** set to `1`. Match the needle’s input endpoints to the dial’s scale, then click **Add gauge** or **Apply**.
4. Save and activate the profile. Click **Open in browser** on the Web page and check that the needle follows the indicated airspeed in MSFS as it changes.

![Piston aircraft airspeed gauge on the Needles tab, with Telemetry, MSFS, Indicated airspeed, and argument 1 selected.](../assets/msfs-airspeed-gauge.png)

For other readouts, use the same telemetry picker with a compatible widget such as a **Counter** or **History** graph. For a cue or another mapping driven by flight data, use [OSC → Add Telemetry](osc_device_user_guide.md#map-game-telemetry) and configure the input or a [Telemetry Condition](../usage.md#telemetry-and-osc-conditions). [Gauge Designer User Guide](../gauge_designer_user_guide.md) · [Web Overlay User Guide](../web_overlay_user_guide.md)

## Configure an add-on aircraft

Open **Command Catalog** in **Map to SimConnect** and filter by the exact aircraft and control. An add-on may use its own command or calculator expression for a switch. Check the aircraft documentation for the expected input value or range. [Command catalog guide](../actions/map_to_simconnect_user_guide.md#browse-and-edit-the-command-catalog)

Standard SDK events and simulator variables use the SimConnect connection you set up above. For calculator expressions and the associated custom variables, install the optional **GremlinEx WASM** module into the simulator’s **Community** folder, then restart MSFS. If you have both editions installed, use the Community folder for the edition you intend to fly. [GEX WASM installation](../actions/map_to_simconnect_user_guide.md#install-the-wasm-bridge-for-calculator-code) · [Find Community in MSFS 2020](https://flightsimulator.zendesk.com/hc/en-us/articles/7058492594588-How-to-install-mods-in-Microsoft-Flight-Simulator-2020) · [Find Community in MSFS 2024](https://flightsimulator.zendesk.com/hc/en-us/articles/17046732768796-3rd-party-add-ons-and-Community-folder)

To reuse a profile across aircraft, put common bindings in a parent mode and aircraft-specific bindings in child modes. In **Simconnect Options**, assign the exact title shown under **Current Aircraft** to its mode. [Aircraft-to-mode setup](../actions/simconnect_configuration_user_guide.md#find-and-assign-aircraft) · [Fenix A320 FCU demo](../actions/map_to_simconnect_user_guide.md#fenix-a320-series-fcu-demo)

## Troubleshooting

| Symptom | What to check |
| --- | --- |
| **Map to SimConnect** is missing | Enable **SimConnect (MSFS)** under **Options → Modules** and restart GEX. |
| GEX cannot connect or the aircraft name is blank | Finish loading into the cockpit, then retry **Connect to MSFS**. If the profile was started before MSFS was ready, stop and reactivate it. |
| The test works but the hardware button does nothing | Activate the profile and check that the active mode contains the mapping. Use GEX’s Input Viewer to confirm the button press. |
| One press produces two cockpit actions | Check **Trigger on press**, **Trigger on release**, and the controller’s MSFS bindings. |
| MSFS receives the command but the cockpit control does not move | Verify the command and its value against the loaded aircraft. Try the aircraft-specific command from the catalog or its documentation. |
| Calculator mode reports that the bridge is unavailable | Check that `gremlinex-module/manifest.json` is directly inside the appropriate Community folder and restart MSFS. |
| The gauge stays on its fallback reading | Check the MSFS connection, the selected telemetry command and argument, and **Simconnect Options → Telemetry…**. |

For more detail, see the [SimConnect action guide](../actions/map_to_simconnect_user_guide.md) and the [configuration and logging guide](../actions/simconnect_configuration_user_guide.md#troubleshooting).
