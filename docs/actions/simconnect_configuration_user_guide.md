# SimConnect Configuration User Guide

Configure how GremlinEx (GEX) connects to Microsoft Flight Simulator and which profile mode it uses for each aircraft. For button and axis mappings, calculator expressions, and telemetry, see the [SimConnect User Guide](map_to_simconnect_user_guide.md).

If you are setting up GEX for your first flight, start with the [MSFS connection and first mapping walkthrough](../devices/msfs_simconnect_user_guide.md).

## Enable SimConnect and save your profile

1. Open **Options → Modules**, enable **SimConnect (MSFS)**, and restart GEX if you changed the setting.
2. Open your MSFS profile and save it. **Tools → Simconnect...** requires a saved profile. You can open the same dialog with **Simconnect Options** in a **Map to SimConnect** action.
3. Start MSFS on the same PC and load a flight with the aircraft you want to configure. Open **Tools → Simconnect...**. When it connects, **Current Aircraft** shows the title MSFS reports.
4. Include a **Map to SimConnect** action in the profile if you want aircraft monitoring to start automatically when you activate it. [Add a SimConnect action](map_to_simconnect_user_guide.md#enable-simconnect-and-connect-to-msfs)

![Options dialog with Modules selected and the SimConnect (MSFS) checkbox near the bottom.](../assets/gex-options-modules.png)

## Choose the global options

Open **Options → MSFS SimConnect**. These options apply across profiles. Aircraft-to-mode assignments are saved in each profile.

![MSFS SimConnect tab in Options showing the toolbar, aircraft mode switching, mode lock, and profile stop checkboxes.](../assets/gex-options-simconnect.png)

| Option | Effect |
| --- | --- |
| **Enable SimConnect** | Enables the MSFS integration. This is the same switch as **SimConnect (MSFS)** under **Modules**. |
| **Show options button on toolbar** | Adds the aircraft icon to the toolbar for quick access to **Simconnect Options**. |
| **Change profile mode based on active aicraft** | Enables automatic selection of the mode assigned to the aircraft loaded in MSFS. Change this setting on the **MSFS SimConnect** tab if the checkbox in **Simconnect Options** fails to persist. |
| **Lock the mode to the active aicraft** | Use with automatic mode switching to keep the running profile in the aircraft’s assigned mode. Clear it if the profile needs manual mode changes during flight. |
| **Stop profile on sim exit** | Stops the active profile when GEX detects the end of the SimConnect session. |

## Find and assign aircraft

1. Create the modes you want under **Manage Modes**. For example, put shared controls in the default mode, then make **Single Engine** and **Twin Engine** child modes with different throttle bindings.
2. In **Simconnect Options**, load or verify the aircraft in MSFS. Use the refresh button beside **Current Aircraft** to ask MSFS for the loaded title again.
3. Choose a mode in the drop-down beside **Current Aircraft** to assign the loaded variant directly. This is useful when a variant is missing from the list.
4. To assign other variants, click **Refresh All** to request the aircraft and liveries MSFS reports. Use **Search Current** for the loaded aircraft or enter part of an aircraft title in **Filter** and click **Search**. Choose a **Mode** in the matching row. To assign several rows at once, select their checkboxes and change **Mode** on one of the selected rows.
5. Click **Close** to save the assignments with the current profile. Repeat for any variant that needs its own assignment. Several variants can share a mode.

![Simconnect Options with the Current Aircraft row, mode selector, Refresh All button, and per-aircraft mode selectors.](../assets/simconnect-aircraft-options.png)

If you need the simulator’s add-on folder for the WASM package, use **MSFS Community Folder** to select the existing **Community** directory. **Refresh All** gets its list from the running simulator. See the [WASM installation steps](map_to_simconnect_user_guide.md#install-the-wasm-bridge-for-calculator-code) for where to put the package.

## Verify automatic switching

1. With automatic mode switching enabled, load a mapped aircraft and activate the GEX profile.
2. Check the active mode in GEX against the mode you assigned. Load another mapped variant with a different assignment and verify that the active mode changes.
3. If **New Aircraft Mode Selector** opens for an unassigned title, choose a **Profile Mode** and click **Ok** to save the association.

## Troubleshooting

| Symptom | What to check |
| --- | --- |
| **Simconnect Options** asks you to save the profile | Save the profile to disk, then reopen the dialog. |
| **Current Aircraft** is blank or GEX cannot attach | Wait for the flight to finish loading. Reopen **Simconnect Options** or use **Connect to MSFS** in the action editor to retry. |
| The aircraft is missing after **Refresh All** | Load it in MSFS, refresh **Current Aircraft**, and assign its mode from the drop-down next to the reported title. |
| The profile stays in the same mode | Check automatic switching in **Options → MSFS SimConnect**, verify that the active profile includes a **Map to SimConnect** action, and check that the exact variant is assigned to an existing mode in that profile. |
| Manual mode changes are ignored | Check **Lock the mode to the active aicraft** in **Options → MSFS SimConnect**. |
| You need to see what GEX detected | In **Options → Verbosity**, turn on **Enable Verbose Log Mode** and select **SimConnect**. Reproduce the problem and use **Actions → Open Log file in Editor...** to inspect connection and aircraft detection messages in `system.log`. |
