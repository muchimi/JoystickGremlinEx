# Star Citizen Plugin User Guide

Use the **Star Citizen** device tab to turn in-game telemetry into GremlinEx (GEX) button inputs. For example, play a sound when your landing gear finishes deploying or mirror the ship lights on a control panel. If the game advertises triggerable actions, the plugin can also bind your controls to those commands.

The integration is experimental. The available telemetry fields and commands depend on the game build and the vehicle. The delivered plugin runs the telemetry client and publishes its readings through GEX’s telemetry framework. By default, the plugin connects to Star Citizen’s local gRPC server at `127.0.0.1:2942`.

## Enable telemetry in Star Citizen 5.0

1. In Star Citizen, open **Options → Comms, FOIP, VR & Head Tracking** and scroll to the telemetry options. Enable **Game Telemetry**, then select **Game Telemetry Passphrase** to copy it.
2. In the GremlinEx profile’s **Plugins** tab, open **Star Citizen → Settings → Telemetry Configuration...**. Choose the passphrase scope and click **Paste**, or type the passphrase and press **Tab**. GremlinEx tests the connection, saves a working passphrase in Windows Credential Manager and reconnects. A failed test leaves the saved passphrase unchanged. Use **Test Connection** to retry.
3. To supply the passphrase through the environment instead, set `STAR_CITIZEN_TELEMETRY_PASSPHRASE` for GremlinEx. Clear the dialog field and click **Apply Passphrase** to use the environment value. Restart GremlinEx if you changed the variable outside the running process. If you regenerate the passphrase in the game, update the same setting in GremlinEx.

## Enable telemetry in Star Citizen 4.10.3 Live

4.10.3 Live provides a subset of the telemetry available in newer game versions. It uses no telemetry passphrase and exposes no game actions.

1. Exit Star Citizen, close the RSI Launcher completely, including its system tray icon, and exit GEX.
2. Search Windows for **Edit environment variables for your account**. Under **User variables**, click **New** and set the variable name to `GRPC_CLIENT_SERVER_ENABLED` and the value to `true`. If the variable already exists, edit it. [Windows environment variables](https://learn.microsoft.com/en-us/windows/win32/procthread/environment-variables)
3. If you configured Star Citizen to listen on a custom port, set `GRPC_CLIENT_SERVER_PORT` to that number in GEX’s environment. GEX connects to `127.0.0.1` on that port. If the port variable is missing or invalid, GEX checks `GRPC_CLIENT_SERVER_ADDRESS` for a loopback address. Use a host alone, such as `localhost`, to use port `2942`, or include a port, such as `127.0.0.1:12942`. If neither setting is usable, GEX uses `127.0.0.1:2942`.
4. Quit and restart the RSI Launcher, start Star Citizen, and enter the pilot seat of a ship. Open GEX and load the profile. The launcher and the game client both need the new environment variables.
5. In the profile’s **Plugins** tab, click **Add Plugin** and select `starcitizen/StarCitizen.py` from the delivered plugins folder. GEX adds the plugin automatically when upgrading a version 18 profile with legacy Star Citizen device mappings. The upgrade keeps the existing mapping modes and saves a `.v18` backup.
6. Open the plugin’s **Settings** for connection status and vehicle name. A telemetry connection enables the readings and mapped events. Newer clients may also supply game actions. The **Star Citizen installed** module condition reports whether the current profile contains the plugin. The game’s telemetry environment flag is still required for a connection.

If Windows reserves port 2942 and the game’s log reports a gRPC startup failure, configure the game to use a free loopback port and set the matching port in GEX. Fully exit the RSI Launcher, Star Citizen, and GEX before restarting them so they pick up your changes.

## Open the cockpit panels

[View screenshots of Main, Flight, Combat, and Ship](../use_cases_and_solutions.md#star-citizen-cockpit-examples)

Enable **Web Services** under **Options → Overlay/Web**, then open **Star Citizen Cockpit** from the plugin’s web panels or the Web Services index. On **Main**, the **Components** panel has push buttons for main power, engines, shields, and weapons. Each light follows game telemetry. Other components have read-only indicators below the buttons. Every page links back to Main and the web index. The Debug page plots the last 60 seconds of game and server FPS while it is open.

The touchscreen cockpit uses GEX’s Overlay/Web widget library for status lamps, instrument readouts, and history charts. Green LEDs indicate an active system, dark LEDs indicate off, and pulsing amber indicates a reported transition such as landing gear deploying. A pale lamp indicates that the game has supplied no usable state. The game’s telemetry drives the LEDs, so they can update after a tap or after a change made in the game.

Tap the illuminated buttons for power, engines, shields, weapons, landing gear, and VTOL to toggle each system. The gear button shows **Down** in green, **Transit** in flashing amber, and **Up** in blue. Gray indicates missing gear telemetry. On **Main**, speed, altitude and heading appear above the shield display. The **Flight Ready** lamp follows ship power and engines. **Doors** and **Door Locks** toggle the ship doors and locks. Green means closed or locked, amber means open or unlocked, and gray means no usable telemetry. **LAMP** controls night vision. Use **ATC Landing** and **ATC Loading** for the two clearance requests. The green bar under a navigation button identifies the current station.

The **Ship power** bank shows main power, engines, shields and weapons separately. Look at **Ship** for shield health and auxiliary power. **Flight configuration** groups gear, VTOL and wings. The SVG lenses show green when deployed, blue when stowed and flashing amber during deployment or retraction. Gray means the state is unavailable.

On **Main**, the **Ship status** and **Ship mode** lamps show Landed, Breathable Air, Lights, NAV and SCM. They are read-only. The **Operator stations** buttons light up according to the current operator mode. **Guns** and **Missile** open Combat. **Scan**, **Mining**, **Salvage** and **Emotes** open their respective pages without changing the in-game mode. Every station includes a shield display and a navigation row with a **Main** button.

**IFCS** groups flight control, limits and stability, and environmental assists. The active-state lamps are separate from the game controls.

Tap a shield arc or its percentage to reinforce that face. Tap the ship to balance directional shields. The inner ring tracks hull health. Each outer arc animates as its strength changes. A white pulse indicates a gain and red indicates a loss. Available actions depend on the current shield layout and profile mappings. You can try these gestures without the game on **Star Citizen Telemetry** in the Loopback demo.

All 12 stations use a 1920 × 1080 landscape canvas. **Fit to screen** is on by default on landscape displays at 4∶3 or wider. Flight has speed and acceleration limiters. Combat has turret speed, gimbal controls, shield allocation and countermeasure counts. Ship shows weapon and countermeasure details and the remaining game actions. Slider percentages represent the mapped axis position. The sliders require matching Overlay/Web axis mappings in the active profile.

The unofficial cockpit uses the Star Citizen logo from [Cloud Imperium Games’ Fan Kit page](https://robertsspaceindustries.com/en/fankit) as a local SVG watermark.

Button clicks and relay sounds play on the PC running GremlinEx. In **Telemetry Configuration → Button sounds**, choose and preview the default push, relay, momentary, page navigation and release sounds. Clear **Play cockpit switch sounds on this PC** to mute cockpit sounds. To override an individual control, select it in Overlay/Web and choose **Button sounds** in the inspector. Use **Silent** to mute a state or **Default** to restore the shared setting.

Hull, shields, fuel, boost reserves, and suit resources show a percentage and a horizontal bar. The bar turns amber at 30% and red at 15%. Empty resources retain a red track and a visible **0%**. Missing readings show a dash. Progress bars stay teal, and packet loss changes color as loss increases.

Choose **Automatic** in the cockpit’s **Telemetry schema** selector to follow the detected game build. Before a build is detected, the cockpit uses the profile’s mapping schema. You can select any imported major/minor revision to view its capabilities. If the running version differs, common readings and advertised actions remain available. Fields can also show **No current data** when the game has yet to send them in the current vehicle, seat, or environment. The page selection is independent of the profile mapping schema.

![Six directional shield faces with a hull meter and balance control](../assets/sc-shields-demo.png)

Activate the profile to use controls. The cockpit uses the game’s advertised action where available and can use the current profile’s matching Overlay/Web mapping for controls such as power distribution, shield allocation, and target selection. This also makes mapped controls usable with 4.10.3 Live. The original Overlay/Web layouts remain editable and include keyboard and mouse mappings. Check those mappings against your in-game bindings in the Overlay/Web designer.

The current 5.0 telemetry reports the tracked contract and its current objective plus completion counts, weapon readiness, and countermeasure counts. The cockpit indicates when the selected schema has no data for the full objective list, helmet state, gun ammo, or numeric convergence distance.

## Edit the live cockpit

Open **Overlay/Web** and select **SC · Main**, **SC · Flight**, or another **SC ·** page. These 12 pages drive the live cockpit. The plugin adds them to older profiles once. Save your profile to keep your edits. Open **GremlinEx Examples** and browse to `plugins/starcitizen` for **SC Cockpit.gexoverlay**, **SC Flight Operations.gexoverlay**, **SC Ex Example.gexoverlay** and the standalone `star_citizen_panel.xml` profile. Keep the matching JSON beside the XML. The live plugin loads its own copy from `plugins/starcitizen/panels/SC Cockpit.gexoverlay`. Importing it again with **Append** creates additional copies.

* Move and resize individual controls and change their mappings in the inspector. Buttons marked **Assign** need a local mapping. **Star Citizen Command** sends a command supported by the running game. Check keyboard mappings against your own game bindings.
* The ship display uses `/star-citizen/vehicle/display-name`. **Telemetry Configuration… → Refresh Ship Names** updates the catalog independently of schema import.
* Shields, charts, limiters, equipment lists and discovered game controls are Web components. Move a component by selecting its label in the editor. Copy the label to reuse the component on another Web page. The live shield component for Main is `sc:main:shields`. Use `sc-shields-demo` for a standalone simulator.
* To customize feedback lamps and resource bars, open the page's [JavaScript and CSS editors](../web_overlay_user_guide.md#customize-a-web-page-with-javascript-and-css). If you change a telemetry binding, update its **Web component** name to match, for example `reading:vehicle/health`.

## Filter the telemetry viewer

In **Input Viewer → Star Citizen Telemetry**, enter comma-separated terms in **Include**
to show readings that match any term. For example, enter `shield, fuel` and put
`target` in **Exclude** to hide target readings. Matches ignore case and search the
label, address, parameter names and values. Exclusions take precedence.

**Clear filters** resets both fields and the time and sequence checkboxes. The viewer
remembers these settings. Filtering affects only the viewer. Hidden incoming events
do not consume the line cache or interrupt mappings, custom handlers or web panels.

## Run a custom telemetry handler

With the profile stopped, open **Plugins → Star Citizen → Settings → Telemetry module → Browse**. Select a trusted Python file defining a `TelemetryModule` subclass and save the profile. **Clear** removes the handler from this plugin instance. Other mappings continue to work without a handler.

Try the [gear monitor example](../../examples/star_citizen_telemetry_handler.py) with OSC output enabled. It sends the current gear state to `/cockpit/gear` at startup if available, then sends each change. See the [telemetry module API](../user_plugin_api.md#optional-telemetry-modules) for events, output helpers and saved settings.

## Choose the right input

For OSC triggers, conditions, and Counter bindings, see [Use game telemetry](../telemetry_user_guide.md).

Open the **Star Citizen** device tab or **Map Plugin Inputs** in the plugin settings. The standard inputs apply in every mode. To map a particular mode, select the telemetry input and mode under **Settings**, click **Add input for this mode**, and map the resulting mode-labeled row.

In the plugin’s **Settings**, choose a **Mapping schema** before authoring mappings. The schema determines which telemetry readings and game actions the editors offer. A telemetry reading can drive a condition or an overlay, and a discrete state change from that same feed can trigger a mapping. Game actions send commands back to the game.

At runtime, GremlinEx identifies the client that owns the telemetry connection and selects a compatible schema for its major and minor version. It prompts to import the running game’s schema if it has never seen that revision. You can also import or update a schema under **Telemetry Configuration... → Import / Update Schema**. Importing preserves matching mapping IDs and addresses. Saved mappings for unavailable entries stay in the profile and are flagged.

Use **Passphrase scope** if newer channels use different passphrases. Channel-specific environment variables append `_LIVE`, `_PTU`, `_EPTU`, or `_TECH_PREVIEW` to `STAR_CITIZEN_TELEMETRY_PASSPHRASE`.

| Input | What triggers it | Example use |
| --- | --- | --- |
| **Landing gear (held while deployed)** | Presses when gear is deployed and releases when gear is retracted. It keeps the previous button state while the gear is moving. | Keep a gear indicator in sync with the ship. |
| **Landing gear — deploying** | Sends one press and release when the gear starts deploying. | Play a cue when deployment begins. |
| **Landing gear — deployed** | Sends one press and release when the gear finishes deploying. | Announce that the gear is down. |
| **Landing gear — changed** | Sends one press and release at each reported change, including the start and end of movement. | Refresh a display whenever gear state changes. |

The same patterns apply to inputs such as **Lights**, **VTOL**, and **Wing transformation** where the corresponding rows are available. Other rows cover power systems, shields, quantum spool and drive status, and master mode. The first telemetry snapshot establishes the starting state without sending change pulses. Held inputs can synchronize to that state while a profile is active. A single transition can fire both the **changed** row and a specific state row, so use one of them for a cue you want to hear once.

## Play a cue when the landing gear is down

1. With the profile stopped, open the **Star Citizen** device tab or **Map Plugin Inputs**.
2. Select **Landing gear — deployed**.
3. Add a **Basic** container and a **Play Sound/TTS** action. Choose a short audio file or set up a spoken phrase. Enable **Execute on press** and disable **Execute on release**. [Play Sound/TTS User Guide](../actions/play_sound_user_guide.md)
4. Save and activate the profile. In Star Citizen, start with gear retracted, then lower it on a ship that reports gear telemetry. The cue should play once when the gear finishes deploying.

## Send a command to the game

1. With the profile stopped, select the Star Citizen plugin instance and click **Configure game commands…**.
2. Pick an advertised game action or enter its name. Use **Refresh Game Actions** to retrieve the list from the running game.
3. Set an optional hold duration for a command the server supports holding, then click **Save Command**.
4. Open **Configure Triggers**, select the new game-command trigger, assign a control and optional mode, and save the profile.

The game can reject actions that are unavailable in the current seat or game state.

## Add a game-default binding

1. With the profile stopped, open the Star Citizen plugin’s settings and click **Add Default Mapping…**. Select the source button, hat, axis, or key from the profile.
2. Click **Refresh from Game Folder…** and select the installation folder for the build you want to map. GEX reads that build’s `Data.p4k`. Save the mapping schema in your profile folder. Use a different schema filename for each build you want to keep.
3. Use **Choose Schema…** to switch between saved schemas. GEX remembers the selected schema when you save the profile.
4. Search for the game function and select its default control. For a joystick control, select the virtual output that Star Citizen uses for that joystick. Click **Add Mapping**. GEX creates a **Basic** container with **Map to Keyboard Ex** for keys and mouse buttons, **Map to Mouse Ex** for pointer motion and double-clicks, or **Virtual Remap** for joystick controls.

The schema reflects the selected build’s factory defaults. Refresh it after updating the game to use the new defaults for future mappings. Existing GEX actions keep their configured outputs. The picker shows functions with no keyboard, mouse or joystick default and explains when a control cannot be generated from the selected input.

## Troubleshooting

| What you see | What to check |
| --- | --- |
| **Set GRPC_CLIENT_SERVER_ENABLED=true to enable telemetry** | Check the Windows variable name and value, then fully restart the launcher, game, and GEX. |
| **Waiting for Star Citizen** or a gRPC error | Check that the game is running on the same PC and was started after the variable was set. GEX retries the local connection automatically. |
| **Star Citizen requires or rejected the telemetry passphrase** | Copy the current passphrase from Star Citizen and apply it in **Telemetry Configuration**, or update the environment variable if you use it. |
| **Waiting for vehicle telemetry** | Enter a pilot seat. Some fields are available only on certain ships or in certain flight states. |
| An input lights up but its action does not run | Activate the profile in the mode containing the mapping and check its conditions and press/release settings. |
| **Game action** has no options | Check whether the running build advertises game actions. Telemetry readings and mapped events can still be available. |

For more detail, open **Options → Verbosity**, turn on **Enable Verbose Log Mode**, and select **StarCitizen**. Restart GEX to capture telemetry changes in `system.log`. [Log file location](../usage.md#log-file)
