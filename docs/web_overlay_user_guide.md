# Web Overlay User Guide

Use a phone, tablet, or another computer as a live display or touch panel for GremlinEx. Build the panel in the **Overlay/Web** tab on the Windows computer running GremlinEx, then open the page's **LAN URL** on a device connected to the same local network.

## Open the standalone Loopback demo { #loopback-demo-profile }

The standalone profile contains **Demo Home**, three widget galleries, and the pages from all eight bundled overlay demos. It uses the built-in **Loopback** device and sample readings. [Overlay Demo Profile folder](https://github.com/muchimi/JoystickGremlinEx/tree/develop/examples/Overlay%20Demo%20Profile)

1. Find **Overlay Demo Profile** in your GremlinEx profile folder’s `examples` subfolder if you selected **Install examples** in Setup. You can also find it under `_internal\examples` in the installed or portable GEX distribution. Keep **Overlay Demo.xml**, **Overlay Demo.json**, and the **artwork** folder together.
2. In GEX, choose **File → Open Profile** and open **Overlay Demo.xml**. If you disabled **Overlay**, **Loopback**, or **Enable web services**, enable them in Options.
3. Activate the profile. On **Overlay/Web → Web**, select **Demo Home** and click **Open in browser**. Choose any panel from the home page and use **Demo home** at the bottom to return.

![Demo Home with links to the widget galleries and the bundled cockpit, telemetry, and monitor panels](assets/loopback-demo-demo-home.png)

Open **Switch Gallery** to see latching and spring-return controls, **Knob Gallery** to turn encoders and select detents, or **Display Gallery** to drive a gauge, heading tape, and history plot with a shared fader. On the A320 gear page, select **DOWN** to light the three green triangles or hold **Lamp Test** to light all six lamps. The stand-alone adaptations use local inputs, so simulator and hardware readouts show sample values. [Widget gallery previews](overlay_widget_showcase.md#standalone-loopback-demo-profile)

## Add the Star Citizen demo to your profile { #try-the-star-citizen-example }

The **Star Citizen Telemetry** page shows landing gear, wings, engines, flight readiness, main power, lights, and shields. The lights follow what the game reports. The buttons send commands through GremlinEx. In this walkthrough, the **master PC** runs both Star Citizen and GremlinEx and serves the page to your phone or tablet.

### 1. Enable the modules on the master PC

1. In **Options → Modules**, enable **Overlay** and **Star Citizen**. In **Options → Overlay/Web**, turn on **Enable web services**.
2. Close GremlinEx, Star Citizen, and the RSI Launcher, including its system tray icon. In Windows, search for **Edit environment variables for your account** and add the user variable `GRPC_CLIENT_SERVER_ENABLED` with the value `true`.
3. Reopen the launcher, start the game, and enter a ship's pilot seat. Open GremlinEx and check the **Star Citizen** tab. A connected status and a vehicle name confirm that telemetry is arriving. A read-only telemetry connection is enough for the demo's lights and keyboard shortcuts. The demo uses the built-in game telemetry and requires no OSC setup. [Star Citizen telemetry setup](devices/star_citizen_user_guide.md#enable-telemetry-on-windows)

![Options dialog on Overlay/Web showing Enable web services, the web server port, Host IP, LAN URL, and the design-mode setting.](assets/gex-options-overlay.png)

### 2. Import the demo into your existing profile

1. Open your Star Citizen profile and deactivate it. Import adds pages to the existing layout by default. To swap out the entire layout, select **Replace existing pages** in the import dialog.
2. Open **Overlay/Web** and click the yellow **Import Overlay/Web** folder icon next to **New Page**. Select **SC Ex Example.gexoverlay**. If you selected **Install examples** in Setup, look in your GremlinEx profile folder’s `examples` subfolder. In the portable ZIP, look in `_internal\examples`.
3. Review and confirm the import. The demo's indicators use game telemetry and its buttons use keyboard shortcuts, so the supplied package has no physical devices or named states to match. Select the **Star Citizen Telemetry** page and save the profile.

![Overlay/Web page list with Web selected. Callouts mark New Page, Import, Export, and Delete.](assets/overlay-editor-page-controls.png)

### 3. Check the buttons against your mappings

Click empty space to open **Canvas** settings. Confirm the page uses **Web** mode and **Interactive** is enabled. The demo targets `StarCitizen.exe` for keyboard output. Check **Keyboard target** if the browser and game are on the same PC or if you use a different executable.

The following keys are stored in the package. Compare them with your Star Citizen keyboard bindings. Select a button in the designer and edit **Bindings → Keyboard/mouse** if your game uses a different shortcut. The indicators keep their telemetry bindings when you change a button.

| Demo button | Packaged shortcut |
| --- | --- |
| Toggle gear | `N` |
| Toggle wings | `Left Alt+K` |
| Toggle engines | `I` |
| Set flight ready | `Right Alt+R` |
| Toggle power | `U` |
| Toggle lights | `L` |
| Toggle shields | `O` |

If you already have a working game binding on a Maestro or vJoy button, choose **Bindings → Virtual** and select that button. To reuse a GremlinEx action, create a named **Loopback** button and bind the overlay to it. Copy the existing container and action to that Loopback input in the same profile mode. For example, both a hardware switch and the tablet's **Toggle gear** button can trigger a shared Loopback mapping. If the game advertises the gear command, the Loopback mapping can also use **Map to Star Citizen**. Save after making changes. [Loopback guide](devices/loopback_device_user_guide.md#write-to-a-loopback-input) · [Send a command to Star Citizen](devices/star_citizen_user_guide.md#send-a-command-to-the-game)

### 4. Allow the Web port through the master PC's firewall

Open **Options → Overlay/Web** on the master PC and click **Firewall Setup…** next to **Web server port**. A fresh installation uses TCP `9100`. Approve Windows elevation if prompted and wait for GremlinEx to confirm an inbound rule. The rule applies to the GremlinEx executable on the Windows **Private** network profile and allows connections from the local subnet. The default Setup option checks this rule at installation.

If the **LAN URL** later shows another port because the page has an override or the server used a fallback, allow that actual TCP port as well. For a manual rule or when the page loads in HTTP fallback mode, see [Allow HTTP through Windows Firewall](#allow-http-through-windows-firewall).

### 5. Open the panel on a phone or tablet

1. In the designer, click **Open in browser** beside **LAN URL** to preview the page on the master PC. For normal use, activate your Star Citizen profile. The Web server offers its page chooser even when no overlay is visible. To keep the server available with the profile stopped, enable **Keep web server running in design mode** under **Options → Overlay/Web**.
2. On **Star Citizen Telemetry**, use the copy button beside **LAN URL**. **Options → Overlay/Web** also shows **Host IP** and a copyable URL. If the master PC has several addresses, choose the one on the same LAN as your mobile device.
3. Connect the phone or tablet to that LAN and open the copied `http://` address in its browser. The `?page=` portion opens the demo directly. If you see the chooser, select **Star Citizen Telemetry**.
4. With the profile running and your character seated in a ship, try a control such as **Toggle lights**. Check the game response and the corresponding LED. If the LEDs update but the button does nothing, check **Interactive**, the keyboard target, and that button's shortcut or virtual mapping. If the page opens on the master but the phone cannot reach it, check the Private firewall rule and that the Wi-Fi allows devices to reach each other.

## Star Citizen Flight Operations demo

[Download SC Flight Operations.gexoverlay](https://raw.githubusercontent.com/muchimi/JoystickGremlinEx/develop/examples/SC%20Flight%20Operations.gexoverlay), find it in your GremlinEx profile folder’s `examples` subfolder if you selected **Install examples** in Setup, or look in `_internal\examples` in the portable ZIP. Import it from the **Overlay/Web** tab with the profile stopped. Leave **Replace existing pages** unchecked to add it to your current layout. Open **Star Citizen Flight Operations** with **Open in browser** or use its **LAN URL** on a tablet. The panel is already interactive and targets `StarCitizen.exe`.

![Flight Operations panel showing example Star Citizen telemetry](assets/sc_flight_operations.png)

The vehicle and master-mode displays and the VTOL, gear, lights, power, flight-ready, engines, wings, and shield indicators follow Star Citizen telemetry. The gear and wing backlights are amber while deploying or retracting, green when deployed, and off when retracted. The ATC, night-vision, and door lights show a button press. Enable the game's telemetry using the [Star Citizen setup guide](devices/star_citizen_user_guide.md#enable-telemetry-on-windows).

| Panel control | Keyboard output from the scanned LIVE defaults |
| --- | --- |
| Call ATC / Cargo ATC | `Left Alt+N` / `Right Alt+N` |
| VTOL / Landing gear | `K` / `N` |
| Lights / Night vision (LAMP) | `L` / `Right Alt+L` |
| Main power / Flight ready | `U` / `Right Alt+R` |
| Engines / Wings / Shields | `I` / `Left Alt+K` / `O` |
| Power knob, outer ring | Clockwise `F7`, counterclockwise `Left Alt+F7` |
| Power knob, inner ring | Clockwise `F6`, counterclockwise `Left Alt+F6` |
| Power knob, center push | `F8` resets power allocation |

The LIVE build leaves the **shield-face** and **door** actions unbound. In Star Citizen’s **Options → Keybindings → Advanced Controls Customization**, assign the following shortcuts, or edit the corresponding button in GremlinEx to match your existing game binding. The demo uses **Right Shift** for all of these shortcuts. [RSI keybinding setup](https://support.robertsspaceindustries.com/hc/en-us/articles/360000134267-Set-up-keybindings-for-your-peripherals)

| Keys with Right Shift | Game action |
| --- | --- |
| `1`, `2`, `3`, `4` | Raise forward shield, raise left shield, reset shield levels, raise right shield |
| `5`, `6`, `7` | Raise upper shield, raise rear shield, raise lower shield |
| `O`, `C`, `K`, `U` | Open all doors, close all doors, lock all doors, unlock all doors |

Night vision uses the cockpit's LAMP light amplification on supported ships. [RSI LAMP release notes](https://robertsspaceindustries.com/comm-link/Patch-Notes/20969-Star-Citizen-Alpha-46)

### Power Allocation page

Tap **Power Allocation** in the tabs along the bottom of the panel. Tap **Flight Operations** to return. The page has separate increase and decrease buttons for each system and a **Reset allocation** button.

![Power Allocation page showing example system telemetry](assets/sc_power_allocation.png)

| System | Decrease | Increase |
| --- | --- | --- |
| Engines | `Left Alt+F6` | `F6` |
| Weapons | `Left Alt+F5` | `F5` |
| Shields | `Left Alt+F7` | `F7` |

**Reset allocation** sends `F8`. For coolers, life support, and quantum drive, use the ship’s Power MFD. The scanned LIVE build has no direct allocation bindings for those three systems, so their button pairs are left unbound. The status lamps show system state from telemetry. The ship MFD shows the allocation amounts. [RSI ship MFD guide](https://support.robertsspaceindustries.com/hc/en-us/articles/360020925254-How-to-Land-Your-Ship)

### Flight Control, Targeting, Scanning, and Mining

Use the bottom tabs to switch directly between all six pages.

- **Flight Control** has speed and acceleration limit faders, NAV and SCM selection, quantum mode and engagement, space brake, and flight assists. [Preview](assets/sc_flight_control.png)
- **Targeting** has weapon presets, aim and gimbal modes, missile selection and salvo size, target cycling, subtargets, numbered pins, and remote turret controls with a speed limiter fader. [Preview](assets/sc_targeting.png)
- **Scanning** has scan mode, ping, active scan, focus, and navigation through contacts, pages, and tabs. [Preview](assets/sc_scanning.png)
- **Mining** has mining mode, fracture/extraction selection, laser on/off and power, consumables, and survey ping. [Preview](assets/sc_mining.png)

The demo faders default to the Maestro output **gex-2**. In the overlay package’s import review, confirm **gex-2** or select your own virtual output. Drag up to increase the axis value and down to decrease it.

| Page | Fader | Default on gex-2 | Game action ID |
| --- | --- | --- | --- |
| Flight Control | Speed limit | X | `v_ifcs_speed_limiter_abs` |
| Flight Control | Acceleration limit | Y | `v_accel_range_abs` |
| Targeting | Turret speed limit | Z | `turret_limiter_abs` |
| Mining | Laser power | Rx | `v_mining_throttle` |

**Use your existing Star Citizen axis mappings**

1. In Star Citizen, open **Options → Keybindings → Advanced Controls Customization** and select **Joystick/HOTAS**. Note the joystick and axis already assigned to each action you want to control. Use GremlinEx’s **Input Viewer** to identify the matching virtual device and axis if the joystick is listed by number. [RSI keybinding setup](https://support.robertsspaceindustries.com/hc/en-us/articles/360000134267-Set-up-keybindings-for-your-peripherals)
2. In GremlinEx, open the **Overlay/Web** designer, select the page, and click the fader itself. In **Bindings**, set **Source** to **Virtual**. Choose the matching output under **Device**, then choose the action’s existing axis under **Axis**. Repeat for each fader and save the profile. Use **Invert** if the axis moves in the opposite direction.
3. Open the interactive web panel and drag each fader to test it. For an action you haven’t mapped yet, select it in Star Citizen’s **Joystick/HOTAS** binding editor and move the web fader while the game is listening for an axis.

Buttons with amber dots use the custom shortcuts below. Assign the listed shortcut to the corresponding in-game action, or edit the demo button to send your existing shortcut. Hold buttons marked **HOLD** for the game’s hold action. The table shows the key to press with **Right Ctrl**.

| Page | Button | Key with Right Ctrl | Game action ID |
| --- | --- | --- | --- |
| Flight Control | Speed limiter | F1 | `v_ifcs_speed_limiter_toggle` |
| Flight Control | NAV mode | F2 | `v_master_mode_set_nav` |
| Flight Control | SCM mode | F3 | `v_master_mode_set_scm` |
| Flight Control | Quantum mode | F4 | `v_toggle_quantum_mode` |
| Flight Control | Engage quantum | F5 | `v_toggle_qdrive_engagement` |
| Flight Control | G-Safe | F6 | `v_ifcs_toggle_gforce_safety` |
| Flight Control | Proximity | F7 | `v_ifcs_proximity_assist_toggle` |
| Flight Control | ESP | F8 | `v_ifcs_toggle_esp` |
| Flight Control | Gravity comp | F9 | `v_ifcs_gravity_compensation_toggle` |
| Flight Control | Wind comp | F10 | `v_ifcs_wind_compensation_toggle` |
| Flight Control | Stability | F11 | `v_ifcs_stability_toggle` |
| Targeting | Previous preset | F12 | `v_weapon_preset_prev` |
| Targeting | Next preset | C | `v_weapon_preset_next` |
| Targeting | Missile mode | D | `v_toggle_missile_mode` |
| Targeting | Next missile | E | `v_weapon_cycle_missile_fwd` |
| Targeting | Salvo minus | F | `v_weapon_decrease_max_missiles` |
| Targeting | Previous subtarget | G | `v_target_cycle_subitem_back` |
| Targeting | Next pin | H | `v_target_cycle_pinned_fwd` |
| Targeting | Enter remote turret | I | `v_enter_remote_turret_1` |
| Targeting | Turret speed limiter | J | `turret_limiter_toggle` |
| Scanning | Open scanning MFD | L | `v_mfd_select_view_scanning_short` |
| Scanning | Scan | M | `v_scanning_trigger_scan` |
| Scanning | Focus minus | N | `v_dec_scan_focus_level` |
| Scanning | Focus plus | Q | `v_inc_scan_focus_level` |
| Mining | Mining mode | R | `v_toggle_mining_mode` |
| Mining | Fracture / extract | S | `v_toggle_mining_laser_type` |
| Mining | Laser on / off | V | `v_toggle_mining_laser_fire` |

## A320 Gear and Exterior Lights demo

The A320 demo pairs a landing gear lever and three gear indicators with eight exterior light switches on recessed cockpit backplates. This screenshot shows **Lamp Test** active, with all three red **UNLK** lamps and all three green downlock triangles illuminated.

![A320 Web panel showing all six gear lamps lit during Lamp Test, with the exterior light switches on the right](assets/a320-gear-and-exterior-lights.png)

The local lamp test uses the demo’s Python backing module. [Download the demo and follow the setup steps](overlay_widget_showcase.md#a320-gear-and-exterior-lights)

## Create and open a web page

1. Open the profile you want to use. If the **Overlay/Web** tab is missing, enable **Overlay** under **Options → Modules**. In **Options → Overlay/Web**, check **Enable web services**.
2. In **Overlay/Web**, select the vertical **Web** tab in the page list and click **New Page**. Double-click the page in the list to name it.
3. Click empty canvas space to show the **Canvas** inspector.
4. Choose a **Device preset** that matches how you’ll hold the phone or tablet, or use **Custom (canvas size)** and set the width and height yourself. Add controls and indicators from the palette. Leave a patch of empty canvas so you can reach the mobile toolbar.
5. For a port other than `9100`, set **Web server port** in **Options → Overlay/Web** or in the Web editor’s **Configure…** dialog. The saved HTTP port serves all Web pages. **Find available port** helps if the chosen port is in use. Turn on **Interactive** if the page should accept input.
6. Click **Open in browser** next to **LAN URL** to open the selected overlay in the default browser on the GremlinEx computer. The button starts a preview if the server is stopped.
7. For another device, copy the **LAN URL** from the designer or **Options → Overlay/Web**. If several host IP addresses are listed, select one on the network both devices share. Use **Pages** in the browser toolbar to choose another overlay.
8. Save the profile. The layout and page settings are stored in its companion JSON file.

On the GremlinEx computer, the **Connection** field shows whether the page chooser is ready or how many streaming clients are connected. **Hide Overlay/Web** closes the panel and returns its browser to the chooser while the profile runs. The server uses plain HTTP without a sign-in or PIN. Use a trusted local network and keep the ports off the public internet.

![Annotated Overlay/Web editor showing the page list, canvas, widget tools, and selected widget inspector.](assets/overlay-editor-workspace.png)

## Link directly to a page

Copied links use `?page=<page-id>`, so they keep working if you rename the page. You can also enter a unique page name, for example `http://192.168.1.95:9100/?page=Star%20Citizen%20Telemetry`. All pages share the same Web server port. If GremlinEx cannot find a unique match, the browser shows the page chooser.

To open another panel from an Interactive Web page, select a button and choose **Bindings → Open web page**. A Python module can also set the destination. The [Backing Module API demo](overlay_module_api.md#run-the-two-page-demo) shows working links in both directions.

**Options → Overlay/Web** shows the host IP and the selected Web page's URL. If the selected overlay is a different type, it shows the first Web page's URL, or the default server address if there are no Web pages.

## Allow HTTP through Windows Firewall

With **Enable web services** checked, click **Firewall Setup…** beside **Web server port**. GremlinEx checks for an existing rule. If a rule is needed, Windows may ask for administrator approval. The new rule allows inbound TCP on that port for GremlinEx from the local subnet on Private networks.

GremlinEx Setup offers **Enable Overlay and Web services** and checks it by default. Setup verifies the firewall rule for the saved default HTTP port, or port `9100` on a fresh configuration.

To allow the configured Web server port manually on the master PC, open
`wf.msc` and choose **Inbound Rules → New Rule → Custom**. Select the
installed GremlinEx executable, set the protocol to **TCP**, and enter the
port from the **LAN URL** as the local port. In **Scope**, limit remote
addresses to the local subnet or the phone or tablet's IP. Choose **Allow
the connection**, apply the rule to **Private**, and give it a name.

If the browser reports **Live (HTTP)**, it can still use HTTP fallback.
For WebSocket streaming, also allow the streaming port if the server has
opened it. It is normally the next TCP port above the active HTTP port, such
as `9101` with HTTP on `9100`. Apply the same app and subnet scope to that
rule. Use these rules on the trusted LAN.

## Add and test a touch control

1. Add a **Button**, select it, and open **Bindings** in the inspector. Choose **Virtual**, then select a device and button. Set the widget's label to the function you plan to assign.
2. With **Interactive** enabled, press and hold the button in the browser. Check the virtual device in GremlinEx's Input Viewer. The button should press while held and release when you lift your finger.
3. Assign a Maestro or vJoy button in the game or simulator. For Loopback, map the button to a GremlinEx action and activate the profile.

To use Loopback for output, create a named button or axis on the **Loopback**
tab. In an overlay button or fader, choose **Bindings → Virtual → Loopback**
and select the control by name. A button writes its press and release to
Loopback. A fader writes its position and keeps that value when released.

A button bound to an ordinary GEX state toggles that state on each tap. Sticks and hats return to center when released, while faders keep their last value. Widgets bound to physical controls display live input from the hardware. For more about widget types, bindings, and layout tools, see the [Overlay guide](obs_overlay.md).

To display game data or incoming OSC on a Web overlay, choose **Game telemetry**
or **OSC** under **Bindings**. Configure the command or address and argument
in GremlinEx. The browser displays the resulting axis or button state.

If the browser and game are on the same PC, select the game under **Canvas → Keyboard target** on the Web page, or set a target in **Profile Options** and leave the page on **Profile default**. GremlinEx briefly focuses the game to send keyboard input, then returns focus to the previous window. A press is skipped if the saved game window is unavailable.

## Fit the panel to your screen

An **LED Status Light** on a Web page shows live telemetry, states, or device buttons without requiring **Interactive**. Choose **Contain (letterbox)** to keep the lenses round when the browser and canvas have different proportions. The Overlay Designer guide includes a [three-light landing gear example](obs_overlay.md#led-status-lights).

The page's **Fit mode** sets the initial view. In the browser, use **Fit** to cycle through the three modes. On a phone or tablet, press and hold an empty part of the panel for about one second to reveal the toolbar. Use **Fullscreen** to expand the panel where the browser supports it.

| Fit mode | What you see |
| --- | --- |
| **Contain (letterbox)** | The whole panel at its original proportions. The visible toolbar has its own space below the panel. |
| **Cover** | A screen-filling panel at its original proportions. Controls near the edges may be cropped. |
| **Stretch** | The whole panel fills the screen. Its proportions may change. |

## Start the panel with your profile

To display a particular page immediately, enable **Visible** and **Show at profile start** in **Canvas** and save. Starting the profile makes every Web page available in the chooser, including pages that start hidden. An open browser tab retries the same address if the server goes offline.

To keep the chooser and pages available while you edit, enable **Options → Overlay/Web → Keep web server running in design mode**. The browser shows **Design mode** while the profile is stopped. When you stop a running profile, its panels close and the browser returns to the chooser at the same address.

Clear **Enable web services** to stop serving Web pages, including previews. Changing the default port can change the LAN URLs of pages that use it. Copy the current URL after changing the setting.

## Troubleshooting

| What you see | What to check |
| --- | --- |
| The browser cannot open the URL | Start the profile or click **Show Overlay/Web** for a preview, then copy the current URL. Test it in a browser on the GremlinEx computer first. If it works there, verify that both devices are on the same LAN, that the Wi-Fi allows devices to reach each other, and that Windows Firewall allows inbound traffic for GremlinEx on the private network. |
| **Web: disabled in Options** | Check **Enable web services** under **Options → Overlay/Web**. |
| **Web: stopped** after clicking **Show Overlay/Web** | Check **Web server port** in **Configure…**. If another app is using it, click **Find available port**, apply the new port, and copy the updated URL. |
| **Live (HTTP)** or the client count stays at zero | The browser can fall back to HTTP. If you expect **Live (WS+HTTP)**, check that the streaming port, usually the next port above the HTTP port, is also reachable. |
| The panel updates, but tapping a widget has no effect | Enable **Interactive** for that page and check that the widget has a writable binding, such as a virtual button. If the button responds in Input Viewer, check the assignment in the game or simulator. |
| The view shows **Offline** | Start the profile again and verify the current **LAN URL** if the browser keeps retrying. |
