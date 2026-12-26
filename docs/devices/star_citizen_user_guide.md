# Star Citizen Plugin User Guide

Use the **Star Citizen** device tab to turn in-game telemetry into GremlinEx (GEX) button inputs. For example, play a sound when your landing gear finishes deploying or mirror the ship lights on a control panel. If the game advertises triggerable actions, the plugin can also bind your controls to those commands.

The integration is experimental. The available telemetry fields and commands depend on the game build and the vehicle. The delivered plugin runs the telemetry client and publishes its readings through GEX’s telemetry framework. By default, the plugin connects to Star Citizen’s local gRPC server at `127.0.0.1:2942`.

## Add Star Citizen to your profile

Stop the profile and open the profile you want to extend, or create a blank one. Save it first. Choose **one** of the following routes. Both use the Python plugin delivered with GEX.

### Merge the Star Citizen demo profile

Use this route to bring the demo's saved pages and control mappings into a copy of your profile.

1. Choose **File → Merge Profile…**. From the GremlinEx installation folder, open `plugins/starcitizen/panels/star_citizen_panel.xml`. Keep `star_citizen_panel.json` beside it. The XML contains the plugin and mappings. The JSON contains the page layouts.
2. Expand **Plugins** and check **StarCitizen.py** with **Star Citizen** in the second column. For the complete demo, also select **Overlays and web panels** and **Devices → Overlay/Web**. The pages include **Star Citizen Telemetry** and **Star Citizen Flight Operations**. Selecting the pages alone can leave their controls without the corresponding mappings.
3. Click **Review merge…**. Match the demo modes to your profile. If **Singleton plugins** appears, you already have Star Citizen. Choose **Skip** to keep your instance or **Upgrade** to retain its settings and merge new bindings. **Replace** uses the imported configuration.
4. Review the counts and skipped items. Importing the plugin requests Overlay/Web, Web Services and OSC. GEX lists any that need enabling under **Required modules**. Click **Merge and save copy…** and choose an unused filename.
5. GEX opens the merged copy. Restart if needed, then check **Plugins → Star Citizen** and **Overlay/Web**. Continue with [telemetry setup](#enable-telemetry-in-star-citizen-50).

See [Merge a profile](../usage.md#merge-a-profile) for mode, device and mapping conflicts.

### Add the Python module manually

Use this route to configure Star Citizen directly in the current profile without importing the demo XML.

1. Open **Plugins**. If **Star Citizen** is already listed, select its instance and continue with telemetry setup. The plugin supports one instance per profile.
2. Click **Add Plugin**. Browse to `plugins/starcitizen/StarCitizen.py` under the GremlinEx installation folder and open it.
3. Select the **Default** instance and check that **Settings → Telemetry Configuration…** is available. The plugin installs missing bundled cockpit pages and their mappings when it loads.
4. For browser panels, enable **Web Services** under **Options → Overlay/Web**. Enable OSC if you use OSC bindings. Save the profile and restart GEX if prompted.

## Enable telemetry in Star Citizen 5.0

1. In Star Citizen, open **Options → Comms, FOIP, VR & Head Tracking** and scroll to the telemetry options. Enable **Game Telemetry**, then select **Game Telemetry Passphrase** to copy it.
2. In the GremlinEx profile’s **Plugins** tab, open **Star Citizen → Settings → Telemetry Configuration...**. Choose the passphrase scope and click **Paste**, or type the passphrase and press **Tab**. GremlinEx tests the connection, saves a working passphrase in Windows Credential Manager and reconnects. A failed test leaves the saved passphrase unchanged. Use **Test Connection** to retry.
3. To supply the passphrase through the environment instead, set `STAR_CITIZEN_TELEMETRY_PASSPHRASE` for GremlinEx. Clear the dialog field and click **Apply Passphrase** to use the environment value. Restart GremlinEx if you changed the variable outside the running process. If you regenerate the passphrase in the game, update the same setting in GremlinEx.
4. Under **Telemetry Configuration → Import / Update Schema**, select the running game executable if Gremlin requests it. Check the connection in **Settings** and activate your profile for mapped actions. Star Citizen 4.10 telemetry is retired. Use a 5.x build.

### Custom port

If you configured a custom port, set `GRPC_CLIENT_SERVER_PORT` in the Gremlin environment. If missing or invalid, Gremlin checks `GRPC_CLIENT_SERVER_ADDRESS` for a loopback address such as `127.0.0.1:12942`. The default is `127.0.0.1:2942`.

If Windows reserves port 2942 and the game’s log reports a gRPC startup failure, configure the game to use a free loopback port and set the matching port in GEX. Fully exit the RSI Launcher, Star Citizen, and GEX before restarting them so they pick up your changes.

## Open the cockpit panels

Enable **Web Services** under **Options → Overlay/Web** and open **Star Citizen Cockpit** from the Web Services index. Activate the profile to operate the controls. Use the top row to move between ten stations. Changing tabs alone leaves the in-game mode unchanged.

[Main](#main) · [Scan](#scan) · [IFCS](#ifcs) · [Emotes](#emotes) · [Environment](#environment)

### Main

Speed and altitude on **Main** and **Data** use smooth, whole-number readouts by default. Shield percentages move with the charge arcs. To change a readout, select its widget in **Overlay/Web** and adjust [Smooth changes and Whole numbers](../web_overlay_user_guide.md#smooth-numeric-readouts) under **Geometry**. The game telemetry keeps its original precision.

Use **Power**, **Engines**, **Shields** and **Weapons** to switch systems. Check **Landed**, **Breathable Air**, **Sensors** and **Life Support** below them. **Gear**, **VTOL**, **Doors**, **Door Locks** and the two ATC requests are in the flight controls. The green underline marks the selected tab.

![Main cockpit with power switches, ship status, flight controls, shield arcs and speed and acceleration limits](../assets/sc_panel_main_page.png)

### Scan

Use **Scan mode** to change the in-game mode, then **Ping** to look for contacts. Step between contacts with **Contact −** and **Contact +**. Choose **Narrow**, **Medium** or **Wide** focus. The example shows **No contact data**. The shield and resource gauges remain visible while you scan.

![Scan page showing no contact data, Ping and Scan buttons, three focus settings and directional shields](../assets/sc_panel_scanning.png)

### IFCS

Check **Coupled**, **G-Safe**, **Speed Limiter** and **ESP** before takeoff. **Proximity** and **Landing Prox** are independent assists. For a custom indicator, use the IFCS **enabled** reading to check whether the feature is available and **active** to see whether it is engaged.

![IFCS switches for coupled flight, G-Safe, speed limiter, ESP, proximity, stability and environmental assists](../assets/sc_panel_ifcs.png)

### Emotes

Tap a named button such as **Wave** or **Salute**. Which emotes work depends on the active profile, character state and actions available in the current game build.

![Emotes grid with labeled buttons including Agree, Laugh, Salute, Wave and Whistle](../assets/sc_panel_emotes.png)

### Environment

Compare **Body Temp** with the outside **Temperature**. Check **Breathable Air** alongside pressure and atmospheric density. **Helmet** and **Wipe Visor** are controls. The SDK does not provide a helmet-worn reading.

![Environment gauges for health, oxygen, hunger, thirst, body temperature, outside temperature, radiation and intoxication](../assets/sc_panel_environment.png)

### Other stations

Open **Combat** for weapons and countermeasures, **Mining** or **Salvage** for tool controls, and **Contract** for the current objective and completion counts. **Data** shows flight instruments, quantum travel, network readings and the last minute of game and server frame rates while open.

### Using the controls

On **Main**, drag the blue **Speed** or green **Accel** fader up to raise a limit. These percentages show mapped axis positions. The faders require matching Overlay/Web axis mappings in the active mode.

On **Main** or **Scan**, tap a shield arc to reinforce that face or tap the ship to balance directional shields. Single bubble shields have no directional controls. The four small gauges around the ship show hydrogen, quantum fuel, hull and boost. A dash indicates an unavailable reading. Try the [Loopback simulator](../use_cases_and_solutions.md#loopback-demo-profile) to practice without the game.

The stations use a 1920 × 1080 landscape canvas. **Fit to screen** is on by default on landscape displays at 4∶3 or wider.

The unofficial cockpit uses the Star Citizen logo from [Cloud Imperium Games’ Fan Kit page](https://robertsspaceindustries.com/en/fankit) as a local SVG watermark.

Button clicks and relay sounds play on the PC running GremlinEx. In **Telemetry Configuration → Button sounds**, choose and preview the default push, relay, momentary, page navigation and release sounds. Clear **Play cockpit switch sounds on this PC** to mute cockpit sounds. To override an individual control, select it in Overlay/Web and choose **Button sounds** in the inspector. Use **Silent** to mute a state or **Default** to restore the shared setting.

Hull, shields, fuel, boost reserves, and suit resources show a percentage and a horizontal bar. The bar turns amber at 30% and red at 15%. Empty resources retain a red track and a visible **0%**. Missing readings show a dash. Progress bars stay teal, and packet loss changes color as loss increases.

Choose **Automatic** in the cockpit’s **Telemetry schema** selector to follow the detected game build. Before a build is detected, the cockpit uses the profile’s mapping schema. You can select any imported major/minor revision to view its capabilities. If the running version differs, common readings and advertised actions remain available. Fields can also show **No current data** when the game has yet to send them in the current vehicle, seat, or environment. The page selection is independent of the profile mapping schema.

The cockpit uses the game’s advertised action where available and can use the current profile’s matching Overlay/Web mapping for controls such as power distribution, shield allocation, and target selection. The original Overlay/Web layouts remain editable and include keyboard and mouse mappings. Check those mappings against your in-game bindings in the Overlay/Web designer.

The current 5.0 telemetry reports the tracked contract and its current objective plus completion counts, weapon readiness, and countermeasure counts. The cockpit indicates when the selected schema has no data for the full objective list, helmet state, gun ammo, or numeric convergence distance.

## Edit the live cockpit

Open **Overlay/Web** and select **SC · Main**, **SC · Scan**, or another **SC ·** page. These ten pages drive the live cockpit. The plugin adds them to older profiles once. Save your profile to keep your edits. Open **GremlinEx Examples** and browse to `plugins/starcitizen` for **SC Cockpit.gexoverlay**, **SC Flight Operations.gexoverlay**, **SC Ex Example.gexoverlay** and the standalone `star_citizen_panel.xml` profile. Keep the matching JSON beside the XML. The live plugin loads its own copy from `plugins/starcitizen/panels/SC Cockpit.gexoverlay`. Importing it again with **Append** creates additional copies.

* Move and resize individual controls and change their mappings in the inspector. Buttons marked **Assign** need a local mapping. **Star Citizen Command** sends a command supported by the running game. Check keyboard mappings against your own game bindings.
* The ship display uses `/star-citizen/vehicle/display-name`. **Telemetry Configuration… → Refresh Ship Names** updates the catalog independently of schema import.
* Shields, charts, limiters, equipment lists and discovered game controls are Web components. On any Web page, drag a preset from [Widgets → Web components](../overlay_widget_showcase.md#custom-web-components). **SC Flight Limits** adds the Main panel’s Speed and Accel sliders together. Move a component by selecting its label in the editor. Copy the label to reuse the component on another Web page. The live shield component for Main is `sc:main:shields`. Use `sc-shields-demo` for a standalone simulator.
* To customize feedback lamps and resource bars, open the page's [JavaScript and CSS editors](../web_overlay_user_guide.md#customize-a-web-page-with-javascript-and-css). If you change a telemetry binding, update its **Web component** name to match, for example `reading:vehicle/health`.

### Keep Speed and Accel synchronized with physical controls

Map **SPEED LIMIT / Axis** and **ACCELERATION LIMIT / Axis** in Overlay/Web to the same virtual outputs used by your physical controls. Give each slider one **Virtual Remap** axis destination. The Main and Flight panels read the final output, including intermediate steps as a PID ramp moves. No OSC mapping is needed.

For example, in the SC Ex Flight Decks profile, left-stick button 24 increases the speed limit and its latched partner 23 decreases it. Both drive Maestro 1 axis 1. **Speed** follows that axis. **Accel** independently follows Maestro 1 axis 2. A value of −1 displays 0%, zero displays 50%, and +1 displays 100%. These percentages show the commanded limits, separate from the ship’s measured speed.

Keep the profile running and game telemetry connected. Dragging a slider still sends its mapped input. Reading the output never triggers another action. If a slider has no single virtual axis destination, it shows its last mapped input value.

## Review telemetry and diagnose interruptions

The cockpit footer shows **Telemetry delayed** when the game connection is open
but GEX has no fresh frame for three seconds. **Game disconnected** means the
game telemetry stream is unavailable. **GEX disconnected** means the browser
could not retrieve the cockpit state from GEX.

Enable **Log telemetry** in **Star Citizen Telemetry Configuration** to record
timestamped changes to enabled readings and connection messages even with
Input Viewer closed. GEX writes `star_citizen_telemetry.log` in its user profile
folder alongside `system.log`. The first recording of a new GEX run starts a
fresh file and keeps the previous two runs as `.1` and `.2`. The option defaults
to off. Without it, the viewer uses a temporary file discarded when it closes.
Each file is limited to **10 MB**. When the current file fills, GEX keeps the
newest complete readings and frees space for more. This leaves the previous
two runs intact. If the writer falls behind, a log entry reports skipped readings.

In **Input Viewer → Star Citizen Telemetry**, choose **10**, **30**, **50** or
**100** lines. **Pause** holds the display while new readings continue to be
recorded. **Previous** and **Next** move by the selected number of matching
lines. **Last** jumps to the latest readings without resuming. **Resume**
returns to live updates.

## Filter the telemetry viewer

Use the [SDK telemetry reference](../plugins/star%20citizen%20telemetry%20reference.md) to look up an address, its units and the source field.

In **Input Viewer → Star Citizen Telemetry**, enter comma-separated terms in **Include**
to show readings that match any term. For example, enter `shield, fuel` and put
`target` in **Exclude** to hide target readings. Matches ignore case and search the
label, address, parameter names and values. Exclusions take precedence.

**Clear filters** resets both fields and the time and sequence checkboxes. The viewer
remembers these settings. Filtering affects only the viewer. Hidden readings remain in the log and are available when you clear the filters.

## Run a custom telemetry handler

With the profile stopped, open **Plugins → Star Citizen → Settings → Telemetry module → Browse**. Select a trusted Python file defining a `TelemetryModule` subclass and save the profile. **Clear** removes the handler from this plugin instance. Other mappings continue to work without a handler.

[Download the voice cue sample](../examples/star_citizen_voice_cues.py) and follow the [backing module API walkthrough](star_citizen_module_api.md). It uses **Play Sound** in **AI (Edge-TTS)** mode to announce pilot seat entry and name each shield face below 25% health. Each face rearms at 25%. When no face readings are available, it checks overall shield health.

For an OSC example, select `examples/star_citizen_telemetry_handler.py` in the source tree with OSC output enabled. It sends the current gear state to `/cockpit/gear` at startup if available, then sends each change. See the [telemetry module API](../user_plugin_api.md#optional-telemetry-modules) for events, output helpers and saved settings.

## Choose the right input

To initialize a panel or mapping once telemetry is available, open **Map Plugin Inputs**, select **telemetry_start** and run the action on press. It works whether the game or the profile starts first. The [backing module example](star_citizen_module_api.md#telemetry-start) shows how to read the current crew role at that point.

See the [complete 5.0 input and trigger list](star_citizen_inputs.md) for connection events, the six game events, held inputs, state pulses and callable commands.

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

The same patterns apply to inputs such as **Lights**, **VTOL**, and **Wing transformation** where the corresponding rows are available. Other rows cover power systems, shields, quantum spool and drive status, and master mode. Starting a profile with live readings, connecting while active or requesting a refresh can pulse current values and their **changed** rows. Held inputs synchronize to the reported state. For a unique occurrence such as entering a seat, use the game event. A single transition can fire both the **changed** row and a specific state row, so use one of them for a cue you want to hear once.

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
| **Set a passphrase in Telemetry Configuration** | Enable Game Telemetry and save the current game passphrase for the correct channel. |
| **Waiting for Star Citizen** or a gRPC error | Check that the game is running on the same PC and that Game Telemetry is enabled. GEX retries the local connection automatically. |
| **Star Citizen requires or rejected the telemetry passphrase** | Copy the current passphrase from Star Citizen and apply it in **Telemetry Configuration**, or update the environment variable if you use it. |
| **Waiting for vehicle telemetry** | Enter a pilot seat. Some fields are available only on certain ships or in certain flight states. |
| An input lights up but its action does not run | Activate the profile in the mode containing the mapping and check its conditions and press/release settings. |
| **Game action** has no options | Check whether the running build advertises game actions. Telemetry readings and mapped events can still be available. |

For more detail, open **Options → Verbosity**, turn on **Enable Verbose Log Mode**, and select **StarCitizen**. Restart GEX to capture telemetry changes in `system.log`. [Log file location](../usage.md#log-file)


## Star Citizen 5.0 offline mapping

To configure mappings before installing the game, compile your local copy of the 5.0 SDK.
The import tool needs a Python environment with `grpcio-tools`. From the Gremlin source folder, run

```powershell
python tools/import_star_citizen_sdk.py "C:\Star Citizen Sdk\starcitizen-sdk-sc-5.0.4"
```

Restart Gremlin and select **5.0** for mapping. The compiler is only needed during import.
The descriptor stays under `%LOCALAPPDATA%\Joystick Gremlin Ex\starcitizen`.
An imported game schema takes precedence. Use **Import / Update Schema** for live telemetry.
Available game actions still come from the connected game.

Each occurrence of spawn, death, seat entry, seat exit, respawn or incapacitation produces a
button pulse under `/star-citizen/events/`. Repeated frames and manual refreshes do not replay events.

The outputs `/star-citizen/actor/state/location/hierarchy/display-name` and
`/star-citizen/actor/state/location/hierarchy/id` list locations from outermost to innermost,
separated by ` / `. The game may omit levels. Tracked mission details persist between frames
until the revision changes, tracking stops or the session ends.
