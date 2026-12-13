# Star Citizen Device User Guide

Use the **Star Citizen** device tab to turn in-game telemetry into GremlinEx (GEX) button inputs. For example, play a sound when your landing gear finishes deploying or mirror the ship lights on a control panel. If the game advertises triggerable actions, **Map to Star Citizen** sends commands back to the game.

The integration is experimental. The available telemetry fields and commands depend on the game build and the vehicle. By default, GEX connects to Star Citizen’s local gRPC server at `127.0.0.1:2942`.

## Enable telemetry on Windows

1. Exit Star Citizen, close the RSI Launcher completely, including its system tray icon, and exit GEX.
2. Search Windows for **Edit environment variables for your account**. Under **User variables**, click **New** and set the variable name to `GRPC_CLIENT_SERVER_ENABLED` and the value to `true`. If the variable already exists, edit it. [Windows environment variables](https://learn.microsoft.com/en-us/windows/win32/procthread/environment-variables)
3. If you configured Star Citizen to listen on a custom port, set `GRPC_CLIENT_SERVER_PORT` to that number in GEX’s environment. GEX connects to `127.0.0.1` on that port. If the port variable is missing or invalid, GEX checks `GRPC_CLIENT_SERVER_ADDRESS` for a loopback address. Use a host alone, such as `localhost`, to use port `2942`, or include a port, such as `127.0.0.1:12942`. If neither setting is usable, GEX uses `127.0.0.1:2942`.
4. Quit and restart the RSI Launcher, start Star Citizen, and enter the pilot seat of a ship. Open GEX and select the **Star Citizen** tab.  This is important as both the launcher and the game client must read the environment variables to enable telemetry.
5. If the tab is missing, check **Options → Modules → Star Citizen**, restart GEX if you changed it, and check the device visibility filter. The module is enabled by default. An explicit `GEX_STAR_CITIZEN_ENABLED=false` environment variable disables it. Remove that override or set it to `true` before starting GEX.
6. Check the status at the top of the tab. **Connected to Star Citizen (read-only telemetry)** is enough to use the inputs. **Connected to Star Citizen (telemetry and actions)** also means the server has supplied a list of commands. The vehicle label confirms GEX has received a vehicle snapshot.

![Star Citizen tab header with connection status, telemetry search, Configure, and Filter Inputs.](../assets/star-citizen-device-controls.png)

The tab previews telemetry while the profile is stopped. Start with a reading you can verify in game, such as landing gear or wing position. Check that it updates in the tab before attaching an action or display. Activate the profile to run attached mappings.

If Windows reserves port 2942 and the game’s log reports a gRPC startup failure, configure the game to use a free loopback port and set the matching port in GEX. Fully exit the RSI Launcher, Star Citizen, and GEX before restarting them so they pick up your changes.

To use the bundled cockpit panel with this profile, follow the [Star Citizen Web overlay walkthrough](../use_cases_and_solutions.md#try-the-star-citizen-example). It covers importing the package, checking buttons, and opening the panel on a phone or tablet.

## Choose the right input

For OSC triggers, conditions, and Counter bindings, see [Use game telemetry](../telemetry_user_guide.md).

Use **Search telemetry inputs** to search by label or telemetry address. Use **Filter Inputs…** to choose which rows the tab displays. Hiding a row keeps its mappings active.

After switching or updating game builds, stop the profile and open **Configure…** on the Star Citizen tab. Use the folder button to select a build folder such as LIVE or PTU, or select the parent folder and choose a build from the list. GEX remembers the selected folder. Click **Refresh Telemetry Inputs** to read the embedded schema from `Bin64\StarCitizen.exe` and update the button list. You can refresh with the game closed.

![Star Citizen Configure dialog showing the installation folder picker and Refresh Telemetry Inputs.](../assets/star-citizen-configuration.png)

If a mapped input is unavailable in the selected build, GEX offers to remove its mappings across the current profile’s modes. Choose **No** to keep them so they can be used again after refreshing against a build that supports them. Choose **Yes** and save the profile to remove them. If GEX cannot read a compatible schema, it shows the refresh error and keeps the previous list.

| Input | What triggers it | Example use |
| --- | --- | --- |
| **Landing gear (held while deployed)** | Presses when gear is deployed and releases when gear is retracted. It keeps the previous button state while the gear is moving. | Keep a gear indicator in sync with the ship. |
| **Landing gear — deploying** | Sends one press and release when the gear starts deploying. | Play a cue when deployment begins. |
| **Landing gear — deployed** | Sends one press and release when the gear finishes deploying. | Announce that the gear is down. |
| **Landing gear — changed** | Sends one press and release at each reported change, including the start and end of movement. | Refresh a display whenever gear state changes. |

The same patterns apply to inputs such as **Lights**, **VTOL**, and **Wing transformation** where the corresponding rows are available. Other rows cover power systems, shields, quantum spool and drive status, and master mode. The first telemetry snapshot establishes the starting state without sending change pulses. Held inputs can synchronize to that state while a profile is active. A single transition can fire both the **changed** row and a specific state row, so use one of them for a cue you want to hear once.

## Play a cue when the landing gear is down

1. With the profile stopped, select the profile mode you fly in and open the **Star Citizen** tab.
2. Search for `landing gear`, then select **Landing gear — deployed**.
3. Add a **Basic** container and a **Play Sound/TTS** action. Choose a short audio file or set up a spoken phrase. Enable **Execute on press** and disable **Execute on release**. [Play Sound/TTS User Guide](../actions/play_sound_user_guide.md)
4. Save and activate the profile. In Star Citizen, start with gear retracted, then lower it on a ship that reports gear telemetry. The cue should play once when the gear finishes deploying.

## Send a command to the game

1. Start the game and wait for **Connected to Star Citizen (telemetry and actions)**.
2. Select a source such as a joystick button or configured keyboard input. Add a **Basic** container and the **Map to Star Citizen** action.
3. Pick a command from **Game action**. The running game supplies the dropdown entries. Click **Refresh Game Actions** to request an updated list.
4. Leave **Hold duration** at `0 ms` for a normal press. Enter a duration only if the server supports holds for that command. The duration is fixed in the mapping.
5. Save and activate the profile. Press the source control in the game and verify the result.

![Map to Star Citizen action showing the Game action picker, Refresh Game Actions, and Hold duration.](../assets/star-citizen-action.png)

## Add a game-default binding

1. With the profile stopped, select the source button, hat or axis and add **Map to Star Citizen**. Click **Add Default Mapping…**.
2. Click **Refresh from Game Folder…** and select the installation folder for the build you want to map. GEX reads that build’s `Data.p4k`. Save the mapping schema in your profile folder. Use a different schema filename for each build you want to keep.
3. Use **Choose Schema…** to switch between saved schemas. GEX remembers the selected schema when you save the profile.
4. Search for the game function and select its default control. For a joystick control, select the virtual output that Star Citizen uses for that joystick. Click **Add Mapping**. GEX creates a **Basic** container with **Map to Keyboard Ex** for keys and mouse buttons, **Map to Mouse Ex** for pointer motion and double-clicks, or **Virtual Remap** for joystick controls.

The schema reflects the selected build’s factory defaults. Refresh it after updating the game to use the new defaults for future mappings. Existing GEX actions keep their configured outputs. The picker shows functions with no keyboard, mouse or joystick default and explains when a control cannot be generated from the selected input.

## Troubleshooting

| What you see | What to check |
| --- | --- |
| **Set GRPC_CLIENT_SERVER_ENABLED=true to enable telemetry** | Check the Windows variable name and value, then fully restart the launcher, game, and GEX. |
| **Waiting for Star Citizen** or a gRPC error | Check that the game is running on the same PC and was started after the variable was set. GEX retries the local connection automatically. |
| **Waiting for vehicle telemetry** | Enter a pilot seat. Some fields are available only on certain ships or in certain flight states. |
| An input lights up but its action does not run | Activate the profile in the mode containing the mapping and check its conditions and press/release settings. |
| **Game action** has no options | Check the connection status. With read-only telemetry, inputs work but the server has advertised no commands. |

For more detail, open **Options → Verbosity**, turn on **Enable Verbose Log Mode**, and select **StarCitizen**. Restart GEX to capture telemetry changes in `system.log`. The tab also shows current telemetry values in this mode. [Log file location](../usage.md#log-file)
