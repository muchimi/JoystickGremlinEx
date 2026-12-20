---
title: "Flight Sim Cockpit Panels and Web Overlays"
description: "Build touchscreen cockpit panels for a flight simulator or Star Citizen. Open a Web overlay on a phone or tablet and try the bundled button panel."
---

# Web Overlay User Guide for Cockpit Panels { #web-overlay-user-guide }

Turn a phone, tablet, or another computer into an interactive cockpit panel, a flight sim button box, or a live telemetry dashboard. Build the panel in the **Overlay/Web** tab on the Windows computer running GremlinEx, then open the page's **LAN URL** on a device connected to the same local network.

## Load and try the Overlay Demo profile { #loopback-demo-profile }

To edit the 21 demo pages in an existing profile, use **Import Overlay/Web** and select `examples/Overlay Demo.gexoverlay`. Append the pages to keep your existing layout. The package includes the artwork. For the original Loopback devices, startup values and profile actions, open `examples/Overlay Demo Profile/Overlay Demo.xml`. An import into a different profile may require you to match or reassign missing inputs.

[See Load and try the Overlay Demo profile in Use Cases and Solutions](use_cases_and_solutions.md#loopback-demo-profile).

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

## Customize a Web page with JavaScript and CSS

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
