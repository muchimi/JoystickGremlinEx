---
title: "Flight Sim Cockpit Panels and Web Overlays"
description: "Build touchscreen cockpit panels for a flight simulator or Star Citizen. Open a Web overlay on a phone or tablet and try the bundled button panel."
---

# Web Overlay User Guide for Cockpit Panels { #web-overlay-user-guide }

Turn a phone, tablet, or another computer into an interactive cockpit panel, a flight sim button box, or a live telemetry dashboard. Build the panel in the **Overlay/Web** tab on the Windows computer running GremlinEx, then open the page's **LAN URL** on a device connected to the same local network.

## How Web panels connect

GremlinEx runs the Web server on your Windows PC. A phone, iPad, Android tablet or touchscreen PC or laptop needs only a browser on the same local network. For example, you can keep the instruments open on an iPad and use a phone for switches while the simulator fills the PC display.

![GremlinEx m77 Web panel architecture. Browser devices send touch input to GEX over the LAN. GEX runs mappings and returns simulator feedback to the displays.](assets/gremlinex-web-panels.png)

[Open the full-size diagram](assets/gremlinex-web-panels.png)

### Open the panel index

1. On the GEX computer, open a profile with Web pages, such as the [Overlay Demo](#loopback-demo-profile). In **Options → Overlay/Web**, select **Enable web services**. Activate the profile or enable **Keep web server running in design mode**.
2. Connect the other devices to the same trusted network over Wi-Fi or Ethernet. In **Overlay/Web**, find **LAN URL**. If GEX lists several addresses, choose the one on the network your devices share.
3. In each browser, enter the address through the port number, for example `http://192.168.1.95:9100/`. Substitute your GEX computer’s address and configured port. On a phone or tablet, `localhost` points to that device itself.
4. Choose a page under **Overlays**. If a panel opens directly, tap **Pages** in the browser toolbar to see the index. Bookmark the index to choose each time, or save a [direct page link](#link-directly-to-a-page) for a dedicated display.

The example below uses the 26 Web pages in the bundled **Overlay Demo** profile. **Visible** marks a page already being shown. Try **Switch Gallery** on a phone or **Cessna 172 Instruments** on a larger screen. **Demo Home** is a panel with its own navigation, separate from this automatically generated index.

![Example Overlays index in design mode with Demo Home marked Visible and buttons for the 26 demo pages](assets/web-panel-index.png)

The server uses plain HTTP without a sign-in. Keep it on a trusted LAN and avoid forwarding its ports to the internet.

### Design mode and runtime mode

| | Design mode | Runtime mode |
| --- | --- | --- |
| Profile | Stopped. The browser shows **Design mode**. | Active. GEX runs the profile’s mappings. |
| What to test | Check layout, orientation, legibility and touch targets on the actual device. | Check commands, conditions, press and release behavior, and live feedback. |
| What a tap does | On an **Interactive** page, you can test **Map to Overlay → Switch Page** in a **Basic** container. Other mapped actions wait for activation. | On an **Interactive** page, a mapped control can operate a virtual device, send a shortcut or issue a supported simulator command. |

Use **Open in browser** for a quick preview. With **Keep web server running in design mode** enabled, stopping the profile returns browsers to the index at the same address. To open specific panels automatically at runtime, see [Start the panel with your profile](#start-the-panel-with-your-profile).

### Two-way communication

A panel can send a command and display the result independently. For example, a landing gear switch requests movement, while a green lamp confirms that the gear has locked down.

1. **Browser to game.** Enable **Interactive** on the page. Select the gear control and use **Output mappings…** to assign the simulator’s gear command or a virtual button bound to that command. Activate the profile and tap the control.
2. **Game to browser.** Add an **LED Status Light**. In **Input Bindings…**, select the simulator’s gear-down-and-locked indication if the integration provides it. Bind a separate transit indication if available. The green lamp should stay off while the gear is moving.
3. **Check both directions.** Operate the gear from a physical switch or inside the simulator. The panel should follow the reported position even when nobody touches the screen. If the game provides no position feedback, label a local indicator as a command or request.

For a display-only instrument panel, leave **Interactive** off. Gauges, labels and lamps can still follow their inputs. To practice without a simulator, try the [A320 gear and lamp test](overlay_widget_showcase.md#a320-gear-and-exterior-lights).

## Load and try the Overlay Demo profile { #loopback-demo-profile }

To edit the 26 demo pages in an existing profile, use **Import Overlay/Web** and select `examples/Overlay Demo.gexoverlay`. Append the pages to keep your existing layout. The package includes the artwork. For the original Loopback devices, startup values and profile actions, open `examples/Overlay Demo Profile/Overlay Demo.xml`. An import into a different profile may require you to match or reassign missing inputs.

[See Load and try the Overlay Demo profile in Use Cases and Solutions](use_cases_and_solutions.md#loopback-demo-profile).

Activate the Loopback profile to hear the button and switch sounds. Open **SVG Flight Controls**, **SVG Lamps and Autopilot**, **SVG Annunciators**, **SVG Aircraft Knob Gallery** or **SVG Ship Systems Gallery** from Demo Home. Hold **RADAR TEST** over the moving sweep to light a contact. On **Star Citizen Telemetry**, tap a shield arc to reinforce it or tap the ship to balance all faces. Select **Power up** to see each face charge from zero. The simulator redistributes charge locally.

![Loopback controls above a moving radar sweep](assets/svg-ship-systems.png)

## Live Star Citizen cockpit

[Connect the Star Citizen plugin](devices/star_citizen_user_guide.md#enable-telemetry-in-star-citizen-50), enable Web Services and open **Star Citizen Cockpit**. The live cockpit uses a top navigation row. The standalone demo profile has its own bottom navigation.

![Main cockpit with power switches, ship status, flight controls, shield arcs and speed and acceleration limits](assets/sc_panel_main_page.png)

Open **Data** (formerly Debug) for flight instruments, quantum travel, network readings and frame rate charts. Existing links to `#debug` still open Data.

On **Main**, drag the blue **Speed** or green **Accel** fader beside the shield display. Drag up to raise the limit and down to lower it. The percentages show the selected limits. A dash indicates that the game is disconnected or the corresponding Flight Operations axis is unmapped in the active profile mode.

The Main panel’s **Ship status** section shows Landed, Breathable Air, Sensors and Life Support. On the shield display, the top circles show hydrogen fuel on the left and quantum fuel on the right. The lower circles show hull health on the left and remaining boost on the right. A dash means no reading is available. Teal indicates above 30%, amber indicates 16–30% and red indicates 15% or below. Tap a shield face to reinforce it or the ship to balance mapped directional shields. Single bubble shields have no directional controls.

Each arc shows the health of one shield face. The **Combat** panel also lists these percentages under **Defense**. A bubble has one reading. Two faces show front and aft. Four faces add port (left) and starboard (right). A depleted face shows **0%**. A disabled or invalid reading shows a dash.

### Scan

Use **Scan mode** to change the in-game mode, then **Ping** to look for contacts. Step between contacts with **Contact −** and **Contact +**. Choose **Narrow**, **Medium** or **Wide** focus. The example shows **No contact data**. The shield and resource gauges remain visible while you scan.

![Scan page showing no contact data, Ping and Scan buttons, three focus settings and directional shields](assets/sc_panel_scanning.png)

### IFCS

Check **Coupled**, **G-Safe**, **Speed Limiter** and **ESP** before takeoff. **Proximity** and **Landing Prox** are independent assists. For a custom indicator, use the IFCS **enabled** reading to check whether the feature is available and **active** to see whether it is engaged.

![IFCS switches for coupled flight, G-Safe, speed limiter, ESP, proximity, stability and environmental assists](assets/sc_panel_ifcs.png)

### Emotes

Tap a named button such as **Wave** or **Salute**. Which emotes work depends on the active profile, character state and actions available in the current game build.

![Emotes grid with labeled buttons including Agree, Laugh, Salute, Wave and Whistle](assets/sc_panel_emotes.png)

### Environment

Compare **Body Temp** with the outside **Temperature**. Check **Breathable Air** alongside pressure and atmospheric density. **Helmet** and **Wipe Visor** are controls. The SDK does not provide a helmet-worn reading.

![Environment gauges for health, oxygen, hunger, thirst, body temperature, outside temperature, radiation and intoxication](assets/sc_panel_environment.png)

## Add the Star Citizen button panel demo { #try-the-star-citizen-example }

[See Import the Star Citizen button panel into a profile in Use Cases and Solutions](use_cases_and_solutions.md#try-the-star-citizen-example).

## Star Citizen Flight Operations demo

[See Star Citizen Flight Operations demo in Use Cases and Solutions](use_cases_and_solutions.md#star-citizen-flight-operations-demo).

## A320 Gear and Exterior Lights demo

[See A320 Gear and Exterior Lights demo in Use Cases and Solutions](use_cases_and_solutions.md#a320-gear-and-exterior-lights-demo).

## Create and open a web page

For the server, URL, and mobile browser steps in one place, see [Open a Web panel on a phone or tablet](use_cases_and_solutions.md#open-a-web-panel-on-a-phone-or-tablet).

For an end-to-end example, follow the [Web panel walkthrough](use_cases_and_solutions.md#send-a-keyboard-command-from-a-web-panel) to send a keyboard command through Loopback and add optional spoken feedback.

1. Open the profile you want to use. If the **Overlay/Web** tab is missing, enable **Overlay** under **Options → Modules**. In **Options → Overlay/Web**, check **Enable web services**.
2. In **Overlay/Web**, select the vertical **Web** tab in the page list and click **New Page**. Double-click the page in the list to name it.
3. Click empty canvas space to show the **Canvas** inspector. New Web pages start with a solid dark background. Use **Background color** to change it.
4. Choose a **Device preset** that matches how you’ll hold the phone or tablet, or use **Custom (canvas size)** and set the width and height yourself. Add controls and indicators from the palette. Leave a patch of empty canvas so you can reach the mobile toolbar.
5. For a port other than `9100`, set **Web server port** in **Options → Overlay/Web** or in the Web editor’s **Configure…** dialog. The saved HTTP port serves all Web pages. **Find available port** helps if the chosen port is in use. Turn on **Interactive** if the page should accept input.
6. Click **Open in browser** next to **LAN URL** to open the selected overlay in the default browser on the GremlinEx computer. The button starts a preview if the server is stopped.
7. For another device, copy the **LAN URL** from the designer or **Options → Overlay/Web**. If several host IP addresses are listed, select one on the network both devices share. Use **Pages** in the browser toolbar to choose another overlay.
8. Save the profile. The layout and page settings are stored in its companion JSON file.

On the GremlinEx computer, the **Connection** field shows whether the page chooser is ready or how many streaming clients are connected. **Hide Overlay/Web** closes the panel and returns its browser to the chooser while the profile runs. The server uses plain HTTP without a sign-in or PIN. Use a trusted local network and keep the ports off the public internet.

![Annotated Overlay/Web editor showing the page list, canvas, widget tools, and selected widget inspector.](assets/overlay-editor-workspace.png)

## Smooth numeric readouts

On a Web page, select a **Segment Display** or **Counter** and open **Geometry** in the widget inspector. The two options work independently.

- **Smooth changes** moves the display toward each new reading in the browser. Large changes catch up faster. A new sample redirects the movement from the current displayed position.
- **Whole numbers** rounds the visible value to the nearest integer. For example, a speed of `127.8` appears as `128`. Turn this off to use the display's usual decimal formatting.

The first sample appears immediately. Text such as `001.20` keeps its original formatting, and missing data stops the animation. For a counter with several telemetry arguments, select one numeric argument per row to animate it. Raw segment bitmasks keep their exact patterns.

These options leave the source reading, conditions and output mappings unchanged. **Polling → Interval** still controls how often GEX samples the widget. The browser draws the intermediate frames and respects the device's reduced-motion preference.

## Animate and stack SVG widgets

1. Add **Other > SVG Widget** to a Web page. In the SVG section, choose a self-contained SVG file up to 4 MiB. Try `examples/Radar Sweep.svg` from the source tree.
2. Open the page in a browser. The radar sweep and pulse run in the browser using SVG animation. The designer and desktop overlay use Qt for the preview, so animation and effects can differ.
3. Add another SVG Widget and select its own file. Right-click a widget and use **Bring forward** or **Send backward** to change the stacking order. Transparent areas reveal the artwork underneath.
4. Place a button over the artwork and enable interaction for the page. SVG images pass touches through to controls. Press the button to see its state change while the artwork keeps moving.

Each file loads as an isolated SVG image. Use a `viewBox`, embed resources, and use declarative SVG or CSS animations. Scripts inside the file cannot run. Page JavaScript can animate the widget container through `gexOverlay.components`. It cannot directly edit individual paths inside the image. Saving a changed SVG file refreshes the panel automatically.

The browser combines the base JPEG, SVG images and transparent layers for controls above the artwork. A client displaying only `/frame.jpg` sees just the base. For a static graphic that needs to appear in that stream, use **Image**.

## SVG flight controls

Import **examples/SVG Flight Controls.gexoverlay** to try two pages with no hardware outputs. On **SVG Flight Controls**, drag the inner and outer rings of the dual-shaft knob independently. Try the switches, selector and paddle. **SVG Lamps and Autopilot** shows square warning buttons, status lights, AP buttons and illuminated rings.

![Animated control presets on a web panel](assets/svg-flight-controls.png)

Drag a preset from the toolbox onto the Web canvas, or click it to add it. Enable **Interactive** on the page to use its touch controls. Each preset includes its artwork and motion. You can also select **Animated SVG on web panels** on an existing control to keep its current bindings and appearance.

| Toolbox group | Presets |
| --- | --- |
| SVG controls | Touch, display and GPS buttons, rockers, metal and capped switches, toggle, paddle, encoder, thumbwheel, rotary, dual-shaft and selector knobs |
| SVG aircraft knobs | Airbus speed, altitude, heading, barometric pressure and range controls, plus Boeing course, speed, heading, altitude and vertical speed |
| SVG annunciators | Master Warning, Master Caution, Boeing MCP, Airbus AP, Garmin GPS, round button, fixed round lamp, LED, edge light and power ring |

![AP buttons, square warning buttons, power rings and status lights](assets/svg-autopilot.png)

### Wire an AP button

1. Drop **SVG Boeing MCP** for two vertical dots, **SVG Airbus AP** for a rectangular window, or **SVG Garmin GPS** for a wide bottom bar. The three presets use momentary button travel.
2. Open **Output mappings** to assign the button action. The control sends the press and release edges to GEX. For a latching control, select **Toggle** under **Button mode**. **Indicator only** disables touch.
3. Under **Input Bindings > Status light**, select the simulator feedback that indicates engagement. This lets the light stay on after you release the button. Without separate feedback, the light follows the button.
4. Set the light and transition colors in **Appearance**. To override them in a backing module, use the optional lamp callback below with the widget's unique name or ID.

### Choose the face and icon

Set equal width and height for a square, or enable **Round face** for a centered circle. The circle uses the smaller dimension. Choose **Lens effect** for twin bulbs, diffuse lighting, an LED, an illuminated edge or the AP light arrangements. **SVG Power Button** includes a power icon and a green ring. **SVG Edge Button** lights a rectangular border. Both toggle by default.

Browse for an SVG or bitmap under **Icon**. Clear **Show label** for an icon by itself, or enable it to put the label below the icon. Clear the image for text alone. The browser uses the supplied artwork and animates feedback locally. Raster source images retain their original resolution.

## SVG annunciators

![Annunciators with red, green, amber and blue indicators and an empty socket at the bottom right](assets/svg-annunciator-demo.png)

Import **examples/SVG Annunciators.gexoverlay** to try the three modes. The top row includes a flashing red **OVER TEMP**, green **GEAR DOWN** and blue **NAV LIGHTS**. Hold a middle-row button to light it. The bottom row toggles on each press. Try the violet **BEACON** and flashing **OVER TORQUE**. The bottom-right socket is an empty, noninteractive SVG. The demo has no hardware outputs.

Open **Blinking** in the annunciator inspector or **Input Bindings** and turn blinking on. Select **While pressed**, **While released**, **During transition**, or any combination. Transition values take precedence over the button position. Indicator-only lamps use lit and unlit for pressed and released. The separate lamp and GEX state triggers can also start flashing.

To control flashing from a GEX state, turn on **Blinking**, open **Input Bindings > Flash enabled input**, and select **State** and the desired state. Leave all triggers unchecked to flash whenever the state is active. Select **During transition** to flash only when the state is active and the lamp is in transition. Clearing the binding restores the ordinary trigger behavior. The separate **Enabled input** still controls the button itself.

Leave **Flash color** at **Current color** to follow the lamp, including telemetry colors, transition colors and the released lens. Choose a preset or custom color to override it during flashes. Set **Frequency (Hz)** in flashes per second. For a short burst, choose **Off → On** or **On → Off**, select **Temporary** and enter the duration in seconds. Only the light flashes. The button, legend and click sounds keep their normal behavior.

Add **Cockpit > SVG Annunciator**, or enable **Animated SVG on web panels** on an existing rectangular annunciator. Select **Indicator only**, **Spring-loaded (momentary)** or **Toggle**. Enable interaction on the Web page for the two button modes. An independent status binding can light the lamp even when the plastic cover is up.

Set **Off lens color**, **Light color** and **Transition color** in the inspector. A value binding can specify which values count as transitions. The browser animates the lens using the live state from GEX. The designer and desktop overlay use the regular Qt annunciator.

While the profile runs, GEX plays **switch6.wav** for press or toggle on and **click5.wav** for release or toggle off. **Button sounds** lets you replace or silence either sound. Indicator-only lamps and changes from a status binding are silent.

### Optional backing module

Choose **examples/annunciator_colors.py** as the demo page's Python module in the Canvas inspector and start the profile. Press **PITOT HEAT** to see the custom green light. The decorator matches the widget name or ID. Its callback receives the page context, the state (`off`, `on` or `transition`), and a Boolean for cover depression. Return a color such as `#36de92` to illuminate the lamp, or `None` to use the inspector settings. GEX evaluates the callback while polling inputs, so keep it quick and free of side effects.

## Customize a Web page with JavaScript and CSS

For a ready-made component, select a Web page and drag a preset from [Widgets → Web components](overlay_widget_showcase.md#custom-web-components). **Local Clock** and **Shield Simulator** run on their own. The **SC** presets use the Star Citizen plugin. Choose **Open in browser** to preview the result.

Stop the profile, select a **Web** page in Overlay/Web, then click empty canvas space. Under **Canvas**, choose **JavaScript** or **CSS**. Use **Load file…** to copy a UTF-8 file into the page, or edit the source there. **Save file…** writes a separate copy. Changes to an external file require loading it again.

Review the source before choosing **Trust and apply**. Browser scripts can access GEX web services. Each file can contain up to 256 KiB. Package exports include the source. GEX enables the original bundled code and code already approved on that PC. Review other imported code in the inspector before enabling it.

To make a custom display, add a label and set its **Web component** field to `clock`. The label sets the size and position. Try this page JavaScript.

```js
const {components, signal} = window.gexOverlay;
const clock = components.find(item => item.component === "clock");
if (clock) {
    const update = () => { clock.element.textContent = new Date().toLocaleTimeString(); };
    update();
    const timer = setInterval(update, 1000);
    signal.addEventListener("abort", () => clearInterval(timer), {once: true});
}
```

Add this page CSS to style the display.

```css
[data-component="clock"] {
    display: grid;
    place-items: center;
    background: #101e29;
    color: #80e1d6;
    font: 24px Consolas, monospace;
}
```

GEX places components over the native panel image. CSS affects browser elements. Use the inspector to style the underlying native widgets. Components pass touch input through to the widget by default. Set `pointer-events: auto` on a custom component that handles its own input. Use the supplied abort signal to clean up listeners, timers and requests when the browser replaces the page.

## Link directly to a page

Copied links use `?page=<page-id>`, so they keep working if you rename the page. You can also enter a unique page name, for example `http://192.168.1.95:9100/?page=Star%20Citizen%20Telemetry`. All pages share the same Web server port. If GremlinEx cannot find a unique match, the browser shows the page chooser.

To open another panel from an Interactive Web page, select a button, open **Output mappings…**, and add **Map to Overlay** with the **Switch Page** command. Choose a destination. You can test page switches in **Basic** containers in the Web preview while the profile is stopped. A Python module can also set the destination. The [Backing Module API demo](use_cases_and_solutions.md#run-the-two-page-demo) shows working links in both directions.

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

1. Add a **Button**, select it, and open **Output mappings…**. Add **Virtual Remap**, then select a device and button. Set the widget's label to the function you plan to assign.
2. With **Interactive** enabled, press and hold the button in the browser. Check the virtual device in GremlinEx's Input Viewer. The button should press while held and release when you lift your finger.
3. Assign a Maestro or vJoy button in the game or simulator. For Loopback, map the button to a GremlinEx action and activate the profile.

To use Loopback for output, create a named button or axis on the **Loopback**
tab. Add **Virtual Remap** under the widget’s **Output mappings…**, then
select **Loopback** and the control by name. A button writes its press and release to
Loopback. A fader writes its position and keeps that value when released.

To toggle a GEX state from a button, add **Map to State** in **Output mappings…** and choose **Toggle**. Sticks and hats return to center when released, while faders keep their last value. Widgets bound to physical controls display live input from the hardware. For more about widget types, bindings, and layout tools, see the [Overlay guide](obs_overlay.md).

To display game data or incoming OSC on a Web overlay, choose **Game telemetry**
or **OSC** on the relevant **Input Bindings…** tab. Configure the command or address and argument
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
