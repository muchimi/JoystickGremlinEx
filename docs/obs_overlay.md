# Overlay/Web Designer

Build display-only instruments or interactive controls in the **Overlay/Web** tab. Each page has its own canvas, widgets, output type, and **Interactive** setting. Pages can show controller inputs, GEX states, telemetry, OSC, or values from a page’s Python module.

## How an overlay appears over a game

An **On-screen** page creates a transparent window that stays above the selected monitor’s desktop. The game shows through the spaces between widgets. GEX positions the HUD relative to the monitor, so moving the game to another monitor leaves the HUD on the original display.

![GremlinEx m77 overlay architecture showing controller and telemetry inputs flowing through the designer to airspeed, gear, throttle and lights widgets over a simulated runway approach](assets/gremlinex-overlays.png)

[Open the full-size diagram](assets/gremlinex-overlays.png) · [Set up an on-screen HUD](#on-screen-hud)

In the example, the throttle bar follows a physical axis. The green **GEAR DOWN** lamp follows the simulator’s reported gear position, so it can confirm that the gear has finished moving. The **LIGHTS** button sends a mapped command when **Interactive** is enabled and the profile is running.

## Open the designer

Open the profile you want to use and stop it before editing. If the **Overlay/Web** tab is missing, enable **Overlay** under **Options → Modules**. Each profile stores its layout under `obs_overlay` in its companion JSON file. Save the GEX profile to keep page and widget changes.

### Find your way around the editor

![Overlay/Web editor with numbered callouts for the Show button, output tabs, Custom Gauge palette entry, canvas, gauge inspector, and Web controls](assets/overlay-editor-workspace.png)

1. **Show Overlay/Web** opens the selected page’s live output. The **Interactive** checkbox on the same toolbar enables supported input for that page.
2. **Output tabs** run down the left edge. The list beside them shows the pages for the selected output.
3. **Widgets** is below the page list. Scroll to **Meters** for **Custom Gauge** and **History**.
4. **Canvas** is in the center. Click a widget to edit it, or click empty canvas space to open page settings.
5. **Inspector** is on the right. This screenshot shows a selected gauge with **Polling** and **Gauge → Edit Gauge…** in view.
6. **Web controls** appear above the canvas when **Web** is selected. Copy the **LAN URL**, click **Open in browser**, or use the gear icon labeled **Configure…**.

## Pages

Use the vertical output tabs on the left to choose what you’re building. The list shows the pages for that output, and the heading and instructions above the canvas explain how the selected output runs.

| Output tab | Where it appears | What to configure |
| --- | --- | --- |
| **Windowed** | A separate desktop window for OBS capture or desktop use | Canvas size and **Background color**. Use a solid key color for OBS. |
| **On-screen** | A transparent HUD covering the selected monitor | **Monitor** and **Interactive** when you want the HUD to accept supported input. |
| **Web** | A browser on the GEX computer or another device on the local network | **Enable web services**, canvas size or **Device preset**, and **Fit mode**. |

![Close-up of the controls above the page list, numbered from left to right](assets/overlay-editor-page-controls.png)

1. **New Page** uses the blue plus icon and adds a page to the current output.
2. The **yellow folder** imports an Overlay/Web package or JSON layout.
3. The **yellow disk** exports the profile’s Overlay/Web layout.
4. The **trash can** deletes the selected page after confirmation. GEX keeps at least one page in the profile.

### Create and organize pages

1. Choose an output and select **New Page**. This is also how you start when the output has no pages.
2. Double-click the page in the list to rename it, or deselect every widget and use **Canvas → Name**. Drag rows to reorder them within the output. Right-click a page for **Rename**, **Duplicate**, **Move to output**, or **Delete**.
3. Click a widget in the palette to add it. Select the widget to edit it in the inspector. Click empty canvas space to get back to the page settings.
4. Click **Show Overlay/Web** to open the selected page’s live output. For a Web page, use **Open in browser** to preview on the GEX computer or copy the **LAN URL** to another device. Use **Hide Overlay/Web** to close the selected output.
5. Save the profile.

**Interactive**, **Visible**, and **Show at profile start** apply to the selected page.

## Share an overlay package

1. Stop the profile. Click the yellow **Export Overlay/Web** save icon beside **New Page**. Choose **Overlay/Web package** to save all pages and supported local media in a `.gexoverlay` file.
2. In the receiving profile, stop the profile and click the yellow **Import Overlay/Web** folder icon. Select the package and review the page count, device assignments, and missing named states.
3. Leave **Replace existing pages** unchecked to add the imported pages. Check it to replace the current layout. Layout JSON imports offer the same choice.
4. Save the receiving profile and verify its bindings. Telemetry keeps its command and argument. Loopback matches named controls when the package contains those names. Choose **Leave unbound** when a device needs to be assigned later.

Packages can include canvas and widget artwork, local images linked inside SVGs, audio used by button or OCR mappings, and JPEG plates in a configured EFB folder. Choose **Overlay/Web JSON** for layout-only exchange. Share backing Python files separately and assign them on the receiving PC.

### Back a page with Python

With the profile stopped, click empty canvas space and select a trusted file under **Canvas → Python module**. The module loads when the profile starts. It can react to Web button clicks, controller input, or telemetry and update the live display. See the [Backing Module API guide](overlay_module_api.md) for setup, method and decorator references, and the two-page demo.

## Background modes

### Windowed for OBS

1. Select a **Windowed** page. With no widget selected, set **Width**, **Height**, and **Background color** in the Canvas inspector.
2. Click **Show Overlay/Web**. The separate window is titled `GEX Overlay — {page name}`, for example `GEX Overlay — HUD`. To open another window, select its page and click **Show Overlay/Web** again.
3. In OBS, add a **Window Capture** source for that title.
4. For chroma, add a **Chroma Key** filter. The default key color is `#00FF00`. Set the color’s **alpha to 0** if you want the overlay itself to be transparent so the desktop shows through. That live window is frameless (use the drag bar to move it). The designer canvas shows a checkerboard. OBS window capture still needs an opaque chroma color.
5. Hide the overlay drag bar (right-click the overlay, or uncheck **Overlay drag bar**) before going live.

For a static HUD plate, place an **Image** widget behind the controls.

Chroma/image windows remember their **screen position**. **Reset position** (Canvas) clears the saved coordinates and recenters the window. The same reset runs automatically if the saved monitor is gone. On-screen pages cover a chosen monitor instead; Reset position falls back to the primary display.

### On-screen HUD

1. Run the game in a window or in borderless mode. In **Overlay/Web**, choose **On-screen → New Page**.
2. Click empty canvas space and set **Monitor** to the display running the game. The canvas follows that monitor’s resolution. Place the widgets near the edges to keep the center clear.
3. To try the throttle example, add **Single axis → Bar** and select the throttle axis under **Input Bindings…**. Leave **Interactive** off so clicks pass through to the game.
4. Click **Show Overlay/Web**, return to the game and move the throttle. Check that the bar follows it. To show the HUD automatically, enable **Show at profile start** and save the profile.
5. To add a clickable control, enable **Interactive**, add a **Button** named **LIGHTS** and assign the game’s lighting command under **Output mappings…**. Activate the profile to test it. Empty space still passes clicks to the game. Physical input bindings remain display-only.

Use **Hide Overlay/Web** to close the selected HUD. If it appears on the desktop but disappears when the game takes focus, switch from exclusive full-screen to borderless mode and check the selected monitor. For a dedicated OBS capture source, use a [Windowed page](#windowed-for-obs).

### Web panel

Select or create a page under **Web**. Enable **Enable web services** in **Options → Overlay/Web**, or use **Configure…** near the Web page’s **LAN URL**. **Web server port** is a saved HTTP port shared by all Web pages, with a fresh-install default of `9100`. Use **Find available port** if you need to choose a different one. See the [Web Overlay User Guide](web_overlay_user_guide.md#create-and-open-a-web-page) for opening the panel, browser navigation, and firewall setup.

![Main cockpit with power switches, ship status, flight controls, shield arcs and speed and acceleration limits](assets/sc_panel_main_page.png)

### Discord / application share

A separate overlay window is composed into a **screen** share, but Discord **application** share only captures that one program. Enable **Include in app share** on Canvas and pick the game (or other) window, then share that same application in Discord. GEX parents the live overlay into that window so window capture can see it.

This is best-effort: use **windowed or borderless**. Exclusive full-screen and many DirectX/Vulkan game captures still omit a foreign overlay. If the game is not running, the overlay stays a normal window (screen share still works). OBS window capture of the GEX overlay is unchanged.

## Interactive controls

Check **Interactive** on the Overlay/Web toolbar or in the Canvas inspector. It applies to the selected page. Test clicks or taps in the live output window or browser. Physical device bindings stay display-only.

- **Virtual button** stays held until you lift.
- **State button:** tap inverts the state.
- **Mode button:** tap switches to that mode; tap again leaves it (previous / Default).
- **4-way switch:** press a direction; lift returns to center (and the Center button if bound).
- **2-way toggle:** tap a side; it stays until you tap the other side.
- **3-way switch:** press an end; lift returns to center.
- **Sticks / radar / circular / hat:** drag; lift returns to center.
- **Bar / fader / radio / radial / encoder:** drag; lift keeps the value.
- In **Output mappings…**, add **Map to Overlay**, choose **Switch Page**, and select the destination. With **Interactive** enabled, you can test a **Switch Page** action in a **Basic** container in the live overlay or Web preview while the profile is stopped. Other mapped actions run when the profile is active. You can also assign a Web destination with the [Backing Module API](use_cases_and_solutions.md#example-link-two-web-pages).
- **Module buttons** can run a Python handler on click or tap. The profile must be active.
- Multi-touch supports one finger per widget. Empty space on the desktop overlay is click-through.

Interactive output is sent to the virtual device. Hide the overlay to release held buttons. Loopback controls can drive GremlinEx mappings while the profile is active.

## Profile start

Check **Show at profile start** on a page (Canvas). Activating the profile opens that page automatically if **Visible** is also on, and hides live windows when the profile stops.

**Toggle overlay** (Canvas) is per page: assign a physical, virtual, GEX state, **mode**, or **keyboard/mouse** the same way widget bindings do. Keyboard/mouse uses the Map to Keyboard/Mouse Ex layout: the current combination is shown in the inspector; **Select...** opens the virtual keyboard popup, and **Listen** / **Listen (multi)** capture keys or mouse buttons. A physical, virtual, or keyboard/mouse **press** shows or hides **that page’s** window. A **state** or **mode** assignment follows the value instead: the window is shown while the state is pressed / that mode is active, and hidden when it is not. This works whether or not Show at profile start is on.

## Designer

- **Web components** appear only on Web pages. Drag a preset onto the canvas, resize its placeholder and choose **Open in browser**. [Browse the Web component showcase](overlay_widget_showcase.md#custom-web-components).
- **Palette:** click to add a widget at the center of the current canvas view. With a widget selected, most palette buttons convert it and keep compatible settings. **Custom Gauge** opens its own designer to create a gauge, and **Cockpit Panel** adds a new widget.
- Hover over a widget in the palette to see a preview. The **Widgets** palette defaults to **Icons**, which shows image tiles grouped by type. Use the **List** or **Wrap** radio buttons to see widget names.
- **Templates:** dual-stick HUD, Xbox-style gamepad, throttle pair. Saved templates live globally under the GEX data folder (`overlay_templates/`), not in the profile. Use **+** next to **Saved templates** to store the current widgets. An empty canvas is the default for a new profile. Built-in templates are click-to-apply only. Right-click a **saved** template to overwrite it with the current widgets and properties, or to delete it.
- Drag, resize, snap-to-grid, Shift+click multi-select. Hold the **middle mouse button** to pan the designer canvas. Hold **Shift** while resizing to keep the aspect ratio (widgets and groups). Right-click selected widgets to duplicate, **copy/paste properties** (position, size, visibility, label, appearance), delete, bring forward, send backward, group, or ungroup. A grouped (or multi-selected) set resizes together from the dashed bounding-box handles. Delete, Ctrl+D, Ctrl+G / Ctrl+Shift+G, Ctrl+Z, and arrow-key nudge still work. After a widget snaps to a guide, further arrow keys move it off the guide instead of sticking. Widgets that sit outside a smaller canvas (after a resize or leaving on-screen mode) stay visible in the dark overflow area and can be dragged back; the live overlay still only shows what is on the canvas. The **Hints** banner at the top of the canvas lists the mouse and key actions that apply to the current selection (or the canvas when nothing is selected). Uncheck **Hints** on the toolbar, or close the banner, to hide it. **Selection pane** (toolbar, off by default) lists widgets on this page: sort by **Name** or **Type**, click the eye to show/hide, the lock to freeze position, a row to select and center the canvas, and Group / Ungroup for a multi-selection.
- Inspector **Geometry** includes **Name** (selection pane), **Lock position**, and **Scale font with size**. **Visibility** in the inspector has the master **Visible** checkbox. **Input Bindings… → Configuration** holds controls to add, remove, and combine visibility conditions: mode, GEX state, physical button, virtual button, or **keyboard/mouse**. Each condition is assigned a letter (A, B, C…). Type a boolean **Expression** such as `A AND (B OR C)` or `A XOR B` (AND, OR, XOR, NAND, NOR, XNOR, NOT, and parentheses). Choose a boolean operation for the group or **Custom expression** to combine individual conditions. **Preview** opens a Venn diagram (up to three inputs), the boolean algebra, a truth table, and a legend of what A/B/C refer to. **Boolean operators** shows AND, OR, XOR, NAND, NOR, XNOR, and NOT with gate symbols, Venn diagrams, algebra, and truth tables. Keyboard/mouse rows use the same combination picker as Map to Keyboard/Mouse Ex (**Select...** opens the popup). Incomplete rows are ignored. The live overlay hides the widget; the designer keeps a faded copy so you can still edit it. Hidden widgets also appear as a dashed outline in the designer. Appearance puts **Opacity** (percent slider) above fill color, then widget-specific fill/dot controls. A fill with **alpha 0** draws outline only (the border stays visible). **Blinking** is off until you check a trigger (Off→On, On→Off, While on, While off, and/or a GEX state). Frequency is in Hz. Permanent keeps blinking while the condition holds; Temporary blinks for the chosen duration after a trigger. While blinking, the widget swaps Off and On appearance. **Grid**, **Crosshairs**, **Axis** (N/S/E/W labels, distance, font), and **Border** (color, width, corner radius) are separate groups. Grids reach the widget border; **Fade at border** tapers them toward the edge.
- **Shape** replaces Panel: rectangle, circle, triangle, diamond, line, freeform, or a **custom** shape you saved. Freeform points are added by double-clicking the outline; drag a point, then drag its yellow handles to Bézier-curve that corner. Hold **Ctrl** while dragging a handle to snap it to 15° steps. Dragging a handle (or point) past the widget edge grows the bounding box so the curve stays inside. Uncheck **Closed** for an open path. Right-click a shape to **Turn into button** (same outline, bind and press like a button) or **Save as custom shape** (adds it to the Shape list for this machine, stored as `overlay_custom_shapes.json` in the GEX data folder).
- **Image** is a separate palette widget. Browse to a PNG, WebP, GIF, JPEG, or BMP. Formats with an alpha channel keep their transparency; Fill is only a backdrop behind those pixels. **Keep aspect ratio** (on by default) fits the picture in the widget instead of stretching it. Right-click an image to **Turn into button** (no label, the picture is the released/off background) or **Turn into paddle** (the picture rotates around its center).
- **Application** shows a live picture of a running window. Pick it from the inspector list (Refresh windows if it was started later). The choice is stored by window title and process name so it can reconnect after a restart. This widget has no joystick binding.
- **Stream Deck** mirrors a connected Elgato deck: pick the device (or First connected), optionally follow the hardware GEX page, and the overlay draws that deck’s keys with the same art as the Stream Deck designer. Stream Deck + also shows the LCD row and dials. **Fit to device** sizes the widget to that layout. This widget has no joystick binding.
- Use [Input Bindings](#input-bindings) for feedback and optional enabled or visibility inputs.

- Inspector: size, **Rotation** (−180° to 180°, clockwise), visibility conditions, colors, fonts (family, size, bold/italic/underline/strikethrough, shadow offset and color, stroke width and color), line/dot sizes, labels (including fill and border), invert, deadzone, blinking, and binding. Drag the round handle above a selected widget to rotate it; hold Shift to snap to 15°. Selecting a **group** (or multiple widgets) shows only shared properties; edits apply to every selected widget. With **Scale font with size** on, Font size shows the size currently drawn and updates while you resize the widget.
- **Guides** (Canvas): add vertical and/or horizontal lines, set a color, drag them on the canvas, or type a percent of width/height. Moving or resizing a widget snaps its left/right/center (or top/bottom/center) to nearby guides. Nudging with the arrow keys can snap onto a guide, then a further nudge moves away instead of sticking.
- **Color palettes** sit at the top of Appearance as two rows: built-in defaults (click to apply) and user palettes. They are per widget type and stored globally (`overlay_color_palettes.json` in the GEX data folder), not in the profile. **+** saves the current colors as a user square. Right-click a user square to overwrite it or delete it. Default palettes cannot be changed. Transparent fills show as a square with a cross. Built-in squares: default, Touch OSC (red), transparent green.

Widget mapping (Touch OSC-style names in the palette):

| Palette | What it is |
|---|---|
| Button | Momentary, state, mode, or keyboard control. A Web button can also open a page or call a Python module handler. |
| LED Status Light | Single, dual, or triple round indicator for telemetry, states, or device buttons |
| Push Button | Resizable square button with an optional label, LED colors, and gray plastic |
| GPS Push Button | Rectangular plastic key with an optional label and a backlit bar or pair of dots |
| Display Button | Backlit square key with an icon, label, or both |
| Backlit Label | Text on a colored backlight that can follow an input |
| Segment Display | Cockpit readout for text or numbers with 7 or 14 segments and a separate power input |
| Custom Gauge | Analog dial with configurable artwork, tick marks, and one or more needles. See the [Gauge Designer User Guide](gauge_designer_user_guide.md). |
| 2-position Rocker | Latching rocker with two positions in either orientation |
| 3-position Rocker | Latching rocker with a selectable center position in either orientation |
| Speed Tape, Altitude Tape, Heading Tape | Scrolling HUD scales for an axis or numeric telemetry |
| Hat | POV hat (4- or 8-way) |
| 4-way switch | Hat that reports as five buttons: N, E, S, W, and optional center |
| 2-way toggle | Two-position switch; each end is a button |
| 3-way switch | Three-position switch with a spring-loaded center |
| Bar | 1D pad with a moving dot (horizontal or vertical), same language as the X/Y square; N/S labels when vertical, E/W when horizontal |
| Radio | Stepped cells along one axis |
| Fader | Ladder track, fill below the thumb, and a sliding thumb |
| Radial | 270° arc with ticks |
| Encoder | Full donut with ticks and one moving highlighted wedge |
| Temporal graph | One or more physical or virtual axes over time (Input Viewer–style). Add or remove datasets, set period, min/max, and unit |
| Bar graph | One or more physical or virtual axes as moving bars. Horizontal or vertical. Auto range is −100…+100 if any axis is centered, otherwise 0…100. Per-axis color and range |
| History | Current value and a sparkline for a single input, including a value published by a page module. Set the number of data points and optionally show a dashed trend line. |
| Counter | One or more live readouts with independent colors for time, FPS, hardware metrics, telemetry, module values, or a keybind tally. |
| Stopwatch | Digital mm:ss / hh:mm:ss or analog watch. Bind start/stop and optional reset. Analog hour/minute/second needles have color, width, and arrow |
| Keyboard / Mouse | Live key and mouse-button overlay. Presets (WASD + mouse, full keyboard, mouse only) or pick keys on the virtual keyboard. Separate mouse silhouette / button-map graphics |
| X/Y | 2D square pad; optional lines through the dot, circle/square dot, shadow |
| Radar | Concentric rings, a beam from the center, and a circle through the current position; optional 15/30/45° angle lines |
| Circular | Round 2D pad; optional angle lines |
| Mouse | Live mouse: **Displacement** draws an arrow from rest (length = displacement, **Max displacement** sets full scale); **Standard** shows a top-down mouse that recenters after idle |
| Shape | Rectangle, circle, triangle, diamond, line, freeform Bézier path, or a saved custom shape |
| Image | Custom picture; PNG/WebP/GIF keep transparency. Paste a Windows Snipping Tool screenshot with Ctrl+V, right-click **Paste image**, or inspector **Paste**. Right-click **Turn into button** / **Turn into paddle** |
| Application | Live capture of a running local window. Inspector lists visible applications |
| Stream Deck | Live preview of a connected Elgato Stream Deck |

## Push buttons and rockers

Add **Push Button** from **Buttons**. Drag a resize handle to change its size. The cap stays square. Use **Appearance → Cap color** to pick gray plastic, an LED preset, or a custom color. Edit the optional text under **Label**. The cap recesses while its bound button is pressed or while you hold it on an interactive overlay.

Add **GPS Push Button** from **Buttons** for a rectangular cap you can resize in either direction. The cap defaults to black plastic with white lettering. Enter optional text under **Label**, and choose gray plastic or another cap color under **Appearance**.

On either push button, use **Appearance → Status light** to select **Airbus rectangle**, **Boeing stacked dots**, **Bar**, **Two horizontal dots**, or **None**. The Airbus rectangle and Boeing dots are inset into the cap beneath the optional text. Set the light color separately and use **Input Bindings… → Status light** to light it from an enabled state or input. When left unbound, it lights while the button is pressed.

Add **Display Button** for a backlit key. Choose an image or SVG under **Appearance → Icon**, and optionally select a **Pressed icon**. Enter text under **Label** or turn **Show label** off for an icon-only key. A key with both an icon and a label shows the text below the icon. The key recesses while pressed.

Add **Backlit Label** from **Other** for panel text. Enter the text under **Label**, and choose an LED preset or custom **Backlight color** under **Appearance**. It stays lit by default. Assign a **Backlight** binding to let a device button, state, or telemetry value light it.
Choose **Appearance → Style → Laser-cut text** for an unlit brushed metal face with light coming through the letters. Set **Metal color** to match your panel. **Lit face** illuminates the whole label.

Use **2-position Rocker** or **3-position Rocker** for a switch that holds the last selected position. Set **Orientation** to **Vertical** or **Horizontal** in Appearance. Use **Input Bindings…** for position feedback and **Output mappings…** for actions on each position. The three-position rocker also has a center position.

### Design a custom button or guarded switch

Open **Buttons → Custom Button** to design a one-position push button or a two- or three-position switch. Set the layout and default position on **Button**, then open **Positions** to configure each position. Enable **Return to default when released** on a position to make it spring-loaded. On the live overlay, vertical positions run from top to bottom and horizontal positions run from left to right.

Use **Shared artwork** to assign the same PNG or SVG layers to every position. Set an image under **Positions** to override that shared layer for the selected position. The face sits behind the button graphic, with the bezel and cover on top. Enable **Protective cover** on **Button** and choose whether it starts open. On an Interactive overlay, double-tap **2× Open** to lift the cover and tap **Close** once to lower it. A closed cover blocks touches on the switch.

Use the position’s feedback tab in **Input Bindings…** to read a physical or virtual button, keyboard or mouse input, profile state, or message input. Use the position tab in **Output mappings…** for actions. A guarded button also has a **Guard opened** output tab. Enable **Interactive** on the page to operate the control.

Select a built-in demo and click **Load example**, or use **Load from overlay…** to select a button from a bundled `.gexoverlay` or the standalone **Overlay Demo.json**. Select a saved Custom Button and click **Edit Button…** to make further changes. Overlay packages include its artwork. [Button Designer User Guide](button_designer_user_guide.md)

## Cockpit controls and panels

The **Encoders** palette section includes the **Encoder**, **Endless Knob**, **Dual-shaft Knob**, and **Thumbwheel**.

- **Endless Knob** has separate clockwise, counterclockwise, and push output triggers. On an interactive overlay, drag around the rim to turn it through detents and hold the center to press it. Choose aircraft gray, black, or a custom color, and turn **Ridges** off for a smooth cap.
- **Dual-shaft Knob** has five output triggers for outer clockwise and counterclockwise, inner clockwise and counterclockwise, and center push. Each ring has its own color setting with gray, green, amber, red, and blue presets. With **Interactive** on, start a circular drag on either ring to turn that shaft, or hold the center to push. A drag stays on its starting shaft even if your pointer crosses into the other ring.
- **Thumbwheel** is a recessed black-plastic encoder. Choose **Vertical** or **Horizontal** in **Appearance** and drag along the wheel to send detents. **Return to center** restores its visual position on release. Enable **Press mode** to reveal a separate momentary **PUSH** area in the center.
- Find the **Airbus Speed**, **Heading**, **Altitude**, and **Baro** knobs under **Special**. They have separate clockwise, counterclockwise, push, and pull output triggers. Drag the ridged rim to turn it. Hold **PUSH** or **PULL** on the cap to activate that binding. Tap the altitude knob’s outer ring to select **100** or **1000** ft, or the barometric knob’s outer ring to select **inHg** or **hPa**.
- The **Airbus Range Knob** under **Special** has six individually bindable detents from **10** to **320 NM**. Tap a range marking or drag around the dial. The selected range stays highlighted after release.
- Under **Special**, the **Boeing Course**, **IAS/Mach**, and **Altitude** knobs send separate clockwise and counterclockwise inputs when you drag the rim. Add two Course knobs for independent captain and first-officer bindings.
- The **Boeing Heading Knob** has an inner heading encoder and an outer selector with individual bindings for **10°, 15°, 20°, 25°, and 30°** bank limits. Tap the desired marking to select it. The **Boeing Vertical Speed Thumbwheel** sends increase or decrease inputs when you drag it up or down.
- **Selector Knob** has 2–12 detents. Enter comma-separated position labels in **Appearance**, then open **Output mappings…** to assign an action to each detent. Click a position or drag around the knob to select it.
- **Metal Rocker** is a two-position lever switch with horizontal and vertical layouts.
- **Cockpit Back Panel** is in **Other**. It sits behind existing controls when added. Resize it to fit the panel and toggle **Corner screws** in Appearance.

Choose **Retro** or **Modern** under **Appearance** on these controls, the LED Status Light, the Push Button, and both paddle rockers. Modern uses recessed lamps, brushed-metal surrounds, and aluminum knob faces, while Retro uses darker bezels and molded surfaces.

## Segment display

On Web pages, [Smooth changes and Whole numbers](web_overlay_user_guide.md#smooth-numeric-readouts) let the browser animate and round numeric values.

Add **Segment Display** from **Meters**. Under **Appearance**, choose **7** segments for a numeric readout or **14** for letters and numbers. Set **Characters** to 1–24 and choose a **Segment color**. A decimal point belongs to the digit before it. Numeric values align right. A number too wide for the display appears as dashes.

Under **Input Bindings… → Data**, enter static text or a number, use a %variable%, or select a state, telemetry argument, or OSC argument. **Decimal places** formats native numbers. Text keeps its original formatting, including leading zeros.

Use **Input Bindings… → Power** to switch the display on and off. It is powered on by default when unbound. A powered display with no data shows dim segments. When power is off, all segments go dark.

## LED status lights

Add **LED Status Light** from the **Meters** palette. Pick **Single**, **Dual**, or **Triple** in the inspector. Set **Orientation** to **Horizontal** or **Vertical**. A vertical stack keeps the same lamp order from top to bottom, with the left lamp becoming the top lamp. Under **Appearance**, choose a lens color from red, amber, orange, green, and blue, or click the color swatch for a custom color. Toggle **Round bezel** to show or hide the housing. A dim lamp keeps its lens color. You can resize the widget and the lenses stay round.

- **Single** has one lamp. Add its bindings under **Lamp**.
- **Dual** starts with red on the left and green on the right. With a **Shared input**, red lights when the input is off and green lights when it is on. **Reverse shared input** swaps those roles. Add inputs to **Left lamp** or **Right lamp** to control that lamp independently of the shared input.
- **Triple** starts with red, amber, and green. Configure each lamp independently.

In **Input Bindings… → Configuration**, use **Add input** to add a device button, GEX state, or **Game telemetry** reading, and **Combine inputs** to choose the boolean operation for that lamp. Choose **Virtual** and then **Loopback** to read one of its named buttons. The default **OR** operation lights a lamp when any of its input rows is active. For telemetry, select the command and its argument, starting at **1**. Leave **Match value** blank for an on/off or numeric signal, or enter the exact value to match a named state. A missing telemetry reading leaves the lamp dim. With a missing shared telemetry reading, both dual lamps stay dim unless they have independent inputs.

For Star Citizen landing gear, select **Triple** and use **Landing gear** (`/star-citizen/gear`), argument **1**, for each row. Set the left lamp to `retracted`, add two rows to the middle lamp for `deploying` and `retracting`, and set the right lamp to `deployed`.

## HUD tapes

Add **Speed Tape**, **Altitude Tape**, or **Heading Tape** from **Meters**.
The scale scrolls past a fixed index and a live readout. Choose **Horizontal**
or **Vertical** under **Appearance** and resize the widget to set the tape's
length and thickness.

Choose a physical or virtual axis under **Input Bindings…** to map its full travel
to the configured minimum and maximum. For **Game telemetry**, pick a numeric
command and argument. The tape uses the number as received, so set **Units**
to match the source. Speed and altitude are limited to their configured
range. Heading telemetry is expressed in degrees and wraps through north.
The heading minimum and maximum apply to axis inputs.

Set **Visible span** to control how much of the scale appears at once. Adjust
the tick interval, major tick frequency, length and width, show or hide ticks
and labels, and choose colors for the background, border, scale, and readout.

## Bindings

### Output mappings

Select one interactive widget and click **Output mappings…** in the inspector. The button opens the mapping editor directly. A single-output widget opens its mapping immediately. Multi-output widgets have one tab per trigger, such as **X axis** and **Y axis** on a stick, **Cw** and **Ccw** on a knob, or **Pressed** and **Guard opened** on a guarded custom button. A green dot marks a mapped tab and appears on **Output mappings…** when the widget has a mapping.

1. Choose the trigger to map. GEX treats faders and stick components as axis inputs, buttons and switch positions as button inputs, and hats as hat inputs. The editor offers actions compatible with that trigger.
2. Choose an action in **Actions** and click **+** to create a **Basic** container. To choose a container type yourself, select it in the **Container** picker, click **+**, and add actions inside that container. Each trigger can have several containers.
3. To remove one container, click **Delete Mapping** on its header. To reuse one, click **Copy** on its header, then **Paste container(s)** in the destination’s **Container** row. The **Copy container(s)** and **Delete container(s)** buttons in that row apply to all containers on the current trigger. You can paste between compatible overlay triggers, device inputs, and [Gated Axis condition tabs](actions/gated_axis_user_guide.md#manage-containers-on-a-condition-tab).
4. Click **Close**, save the profile, and activate it to test the output with **Interactive** enabled on the page.

Use **Virtual Remap** for Maestro, vJoy, or Loopback. Select the device and its target axis, button, or hat. Loopback controls appear by name when the module is enabled. Use **Map to Keyboard/Mouse Ex** for a key or mouse command and **Map to State** to update a GEX state. In **Map to Overlay**, use **Switch Page** for navigation, **Show/Hide Page, Group, or Widget** for visibility, or **Enable/Disable Widget** for interaction. You can test **Switch Page** actions in a **Basic** container in the live overlay and Web preview while the profile is stopped.

For a worked example with two containers on one trigger, open **Display Gallery → Count +** in the bundled demo. One container sends a Loopback button event and the other plays the click sound. [Load the Overlay Demo profile](use_cases_and_solutions.md#loopback-demo-profile)

During an upgrade to V18, GEX backs up the old profile XML and converts supported keyboard/mouse, GEX state, virtual axis, button, and hat outputs, and Web page links to mappings under the Overlay/Web device. Existing input bindings still provide feedback. Direct profile-mode bindings keep their existing behavior. If a destination is unavailable, GEX can retry the conversion on a later profile load.

### Input bindings

Select one widget and click **Input Bindings…** in the inspector. The tabs depend on the widget and can include axis or button inputs, gauge needles, datasets, **Enabled input**, **Visibility input**, and **Blinking**. A green dot marks an active input tab. The inspector button also has a green dot when the widget has an active input binding.

1. Select an input tab, choose its source, and use the device and input pickers or **Listen…** where available. Assigning an input checks **Use this binding** automatically.
2. Clear **Use this binding** to pause a configured binding and keep its assignment. Check the box again to restore the assignment. Use **Clear** to remove the assignment, including a saved inactive one, while keeping the tab available.
3. Use **Configuration** to add or remove rows for widgets that support multiple inputs, such as LED lamps, graph datasets, and visibility conditions. Choose **Combine inputs** for an LED lamp or **Combine visibility inputs** for a visibility rule. Each row can be edited on its own tab. Removing a row in **Configuration** also removes its tab.

**Enabled input** controls whether the widget responds to interaction. **Visibility input** controls whether the widget can appear live, together with the master **Visible** setting and any visibility rules. These inputs follow their current value. Use **Invert** where available to reverse the result. A hidden widget stays available for editing in the designer. Backing modules can also read or update these bindings for the live session. [Backing Module API](overlay_module_api.md#change-a-live-widget)

- a **physical** device axis, button, or hat (use **Listen...** or pick from the lists)
- a **Virtual** axis, button, or hat
- a named GEX **state**
- a GEX **mode** (buttons and Stopwatch): the button uses Pressed fill while that mode is current (unless **Appearance from** is set to a GEX state); a Stopwatch runs while that mode is current
- a **keyboard/mouse** combination (buttons, Toggle overlay, Stopwatch, and Counter increment/decrement/reset): **Select...** opens the Keyboard & Mouse Input Mapper; the inspector shows the current key combination
- telemetry data (axis or button): inbound telemetry data from telemetry modules can be mapped here to adjust visuals on the canvas.
- OSC events: events received from other devices on the network including things like Bitfocus or other stage control equipment can be mapped here as well.
- **Custom module** reads a named value from the page’s [backing Python module](use_cases_and_solutions.md#example-feed-a-history-widget-from-telemetry).

Button widgets also have **Appearance from**: **Pressed / released** (default) uses the binding above for Released/Pressed fill and border, or **GEX state** to drive State OFF / State ON colors from a state you pick (independent of the binding used for touch/output).

A **4-way switch** binds five buttons (North, East, South, West, Center). Use this when a hat is exposed as discrete buttons instead of a POV hat. Center is optional. A **2-way toggle** binds Position 1 and Position 2. A **3-way switch** binds Up, Center, and Down; if the hardware has no center button, leave Center empty and the widget sits in the middle when neither end is pressed.

A **Label** can check **Show current mode** to display the active profile mode name. The text updates live when you change edit mode, or when the runtime mode changes while the profile is running. The Text field then shows the live mode name and is not edited by hand.

2D sticks and the radar widget have **two independent bindings** (Axis X and Axis Y). Each axis has its own device and axis picker (or Listen). You can mix devices — for example physical X on a stick and virtual Y on another device.

A **Temporal graph** has a **Datasets** list. A dataset can use a physical or virtual axis, telemetry, OSC, or a custom module value. **Period** sets the time window, **Min** and **Max** set the vertical scale, and **Unit** labels it. **Polling → Interval** controls how often the graph samples its inputs.

A **Bar graph** uses the same Datasets list. **Orientation** is vertical (bars grow up) or horizontal (bars grow right). Each dataset has a **Range**: Auto, Centered (−100 to +100), or 0 to 100%. Auto treats sliders/throttles as 0–100 and stick axes as centered. If any selected axis is centered, the scale includes negatives; if every axis is 0–100, there is no negative region. Uncheck **Auto range** to type Min / Max. Bar color is per dataset.

Find **History** under **Meters**. Bind a physical or virtual axis, state, or numeric telemetry or OSC value. In the **History** inspector, set **Data points** from 2 to 600 (default 60), enter an optional **Unit**, and check **Show trend line** to draw a dashed linear fit. The graph scales to the visible samples. Missing readings show as `n/a` and leave gaps in the trail.

For gauges, tapes, numeric displays, counters, and graphs, open **Polling → Interval** in the selected widget’s inspector. The default is **500 ms**. History records one point per interval and starts a new trail if the interval changes. Hardware data is shared, so a faster active meter can speed up GEX’s hardware sampler. The underlying sensor provider still determines how often a new reading is available.

### Condition inputs

Choose **Condition** as the source of a button-style input, then select **Edit conditions…**. Add one or more standard GEX conditions, select an **Operation** or enter a **Custom expression**, and click **Save**. A custom expression refers to conditions as `A`, `B`, and so on in the order shown. The result is a boolean input that can drive a lamp, button feedback, or an enabled or visibility input.

For example, add an LED lamp input from **Configuration**, open its input tab, and choose **Condition**. In **Edit conditions…**, add a **Joystick Condition** or **Virtual Condition**, select the axis, and test whether it is inside the range from **0.5** to **1.0**. With this as its only input, the LED lights when the condition is true. The comparison follows GEX’s standard range and boundary rules.

### Counters and telemetry { #counter }

A **Counter** shows one or more readings in **Datasets**. These include time, FPS, CPU and GPU metrics, telemetry, a custom module value, or a manual tally. Each row has its own color and optional caption. **Orientation** stacks rows or places them side by side. Hardware readings may come from Libre Hardware Monitor, NVIDIA NVML, or Windows counters depending on the metric. Try the [Hardware Monitor demo](https://raw.githubusercontent.com/muchimi/JoystickGremlinEx/develop/examples/Hardware%20Monitor.gexoverlay) for gauges, numeric readings, and History widgets.

For FPS, GremlinEx first uses PresentMon frame times from the foreground application, including Vulkan and DirectX applications. If that app has no recent frame data, the counter uses the last measured foreground app while it continues rendering. Otherwise it uses the application swap chain with the most frames in the last second. It also reads FPS from RTSS and supported GPU monitor sensors. GremlinEx looks for `PresentMon.exe` or `PresentMon-x64.exe` on `PATH` and checks the AMD Software installation folder. Set `GEX_PRESENTMON_PATH` to the full path of a console executable installed elsewhere, then restart GremlinEx. [PresentMon console documentation](https://github.com/GameTechDev/PresentMon/blob/main/README-ConsoleApplication.md)

For live game data, choose **Telemetry (OSC)** in a Counter dataset. Choose a **Module** and select one of its registered **Commands**. **Argument** selects which value to display, starting at 1. **All** displays every argument. A disconnected or stale feed shows **n/a**.

The game adapters define the available commands and their arguments. See [Connect a supported game](telemetry_user_guide.md#connect-a-supported-game) for provider setup. You can map those arguments to profile actions with **Add Telemetry** in the [OSC device](devices/osc_device_user_guide.md#map-game-telemetry).

MSFS telemetry uses the existing SimConnect session. Enable SimConnect in GremlinEx and connect to the running simulator from **Map to SimConnect** or **SimConnect Options**.

| OSC address | Reading |
|---|---|
| `/msfs/airspeed/indicated-kt` | Indicated airspeed in knots |
| `/msfs/altitude/indicated-ft` | Indicated altitude in feet |
| `/msfs/altitude/msl-ft` | Altitude above mean sea level in feet |
| `/msfs/altitude/agl-ft` | Altitude above the surface in feet |
| `/msfs/wind/direction-deg-true` | Wind direction in degrees true |
| `/msfs/wind/speed-kt` | Wind speed in knots |
| `/msfs/temperature/oat-c` | Outside air temperature in °C |
| `/msfs/pressure/ambient-inhg` | Ambient pressure in inches of mercury |
| `/msfs/pressure/altimeter-inhg` | Altimeter setting in inches of mercury |
| `/msfs/engine/running` | One On/Off argument per installed engine, in engine order |

Star Citizen uses its existing telemetry connection. Example addresses include `/star-citizen/vehicle/name`, `/star-citizen/engines`, `/star-citizen/gear`, `/star-citizen/master-mode`, and `/star-citizen/shield-status`.

Widgets and modules can use `TelemetryHub().channel("msfs").message_received.connect(callback)` with a callback that accepts `(address, args)`. Use `TelemetryHub().latest(address)` for the current argument tuple, and `address_cleared` for explicit removals. Game adapters publish through `TelemetrySource.send_message(address, *args)` or `publish_frame()`. The harness routes these OSC-style messages within GremlinEx.

A **Manual counter** (for deaths, kills, and similar tallies) lives in Datasets. Bind **Increment** and optional **Decrement** / **Reset** the same way as other overlay buttons (keyboard/mouse, physical, virtual, state, or mode). A press adds or subtracts **Step**; the value does not go below zero.

A **Stopwatch** binds **Start / stop** like a button (physical, virtual, state, mode, or keyboard/mouse). A press toggles run/pause; a GEX state or mode keeps the clock running while that input is on. **Reset** is an optional second binding. **Display** is a digital counter or analog watch. Analog hour, minute, and second needles each have color, width, and an optional arrow at the tip.

A **Keyboard / Mouse** widget has no joystick binding. Pick a **Preset** (WASD + mouse, WASD + extra mouse, full keyboard, full keyboard + mouse, mouse only, or all picker keys) or **Select keys…** to choose keys on the same virtual keyboard as Map to Keyboard/Mouse Ex. **Select all** / **Deselect all** apply to that picker. Off/On fill, border, and font follow the other overlay widgets. **Mouse graphic** is a top-down silhouette or a labeled button map (M1–M5, wheel up/down, tilt, double-click). Only selected keys and mouse buttons light when pressed.

## OCR widgets

An **OCR** widget marks a capture region on the chosen monitor. While **armed** (Arming binding), it scans and treats each **rule** as a virtual overlay button: pressed while the text matches, released when it does not.

- **Arm mode**: **Continuous (Toggle)** latches scanning on each press; **Continuous (Hold)** scans only while the input is held; **Single (pulse)** runs one detection on press then disarms; **Multiple (pulses)** runs **# of pulses** detections spaced by **Spacing** (ms), then disarms.
- Inspector **OCR**: **Region**, **Min confidence** (default **0.70**; RapidOCR only — Windows OCR has no per-line score), **Engine**, **Scan interval** (continuous modes), and **Miss tolerance** (default **3** consecutive non-matching scans before a held rule releases, so hold-mode labels do not flash on flaky frames).
- **Texts** may list several needles (comma-separated); the rule matches if any is found (Contain or Exact).
- Optional **Base** (signature packs): matching `6340` with base `3170` yields detection label `Quantainium ×2`.
- **Map…** opens the same mapping dialog as overlay buttons. Use **Map to Overlay → Set variable** with **Contribute** and **Use detection label** to write into a single variable such as `%rock%`.
- Labels substitute `%name%` from Overlay Variables (saved with the overlay in the profile JSON). Simultaneous contributions join as `Savrilium, Laranite, Agricium`.
- **Load pack… / Import… / Export…** share rule packs:
  - **SC mineables** — mining signatures → `%rock%` (contribute / detection label).
  - **SC Intelligence** — place the OCR region over a player nameplate. The pack rule uses **Match = Any text (region)** — leave **Texts** empty (OCR output *is* the handle). While armed, cleaned OCR text is polled at `robertsspaceindustries.com/en/citizens/{handle}` (cached ~10 minutes). Blank OCR or HUD chrome words (e.g. Idle/Armed) are ignored — no citizen fetch. Results fill `%SCintell_handle%`, `%SCintell_name%`, `%SCintell_org%`, `%SCintell_enlisted%`, `%SCintell_location%`, `%SCintell_fluency%`. Cleared when the match is released.
- **OCR Appearance** is border-only (no fill, image, or shadow) and is drawn on the live overlay. **Unarmed** and **Armed** each have a Border on/off toggle, color, width, and style (**Solid** / **Dashed** / **Dotted**).

## Notes

- For OBS, capture **GEX Overlay — {page name}**, not the Overlay tab. Each page is a separate window.
- Axis labels (N/S/E/W) have their own font, size, weight, color, and **Distance from center** slider in the inspector (100 = near the border with even padding; 0 = stacked at the center). 2D sticks and hats use all four; bars show North/South when vertical and East/West when horizontal.
- **Deadzone display** is overlay-only. Axis values inside that range around center are drawn as zero; it does not change GEX mappings.
- Photoreal HOTAS meshes, DJ decks, and an OBS Browser Source path are not in this version.
