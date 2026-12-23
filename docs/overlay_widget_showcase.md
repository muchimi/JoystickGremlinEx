# Overlay Widget Showcase

Open the **Overlay/Web** tab, select a page under **Windowed**, **On-screen**, or **Web**, and browse the **Widgets** palette. The 13 shared palette groups contain 122 entries, including presets. On a Web page, a fourteenth group adds 16 browser components. Each caption matches the name in GEX.

[Panel types](#panel-types) · [Web components](#custom-web-components) · [SC speed slider](#star-citizen-flight-limits) · [Buttons and encoders](#buttons-and-encoders) · [Axes](#axis-displays) · [Faders](#horizontal-and-vertical-faders) · [Circular readouts](#circular-value-readouts) · [Backplates](#cockpit-backplates) · [Meters](#meters) · [Cockpit and aircraft](#cockpit-controls) · [SVG presets](#svg-presets) · [Other widgets](#panels-graphs-text-and-media) · [Demo panels](#see-the-widgets-together)

Select a widget to see its input options. Open **Input Bindings…** to configure feedback, datasets, or gauge needles. Enable **Interactive** on the page to use browser or touchscreen controls. Use **Output mappings…** to add actions that write to Loopback or a virtual device, or open another Web page. A page’s backing module can also handle widget events. [Overlay Designer guide](obs_overlay.md) · [Web Overlay User Guide](web_overlay_user_guide.md)

## Panel types

Choose a page type in **Overlay/Web** to decide where your controls appear. For the surface behind the controls, choose a [cockpit backplate](#cockpit-backplates).

| Page type | Where it appears | Example |
| --- | --- | --- |
| **Windowed** | A separate desktop window that OBS can capture. | Show stick movement and throttle position beside a video feed. |
| **On-screen** | A transparent overlay on the selected monitor, over the game window. | Keep a brake pressure arc and trim indicator in view while flying. |
| **Web** | A browser on the GEX PC, a phone, an iPad, an Android tablet or another computer. | Drag a throttle fader on a touchscreen and watch a gauge follow the reported value. |

[Choose an overlay output](obs_overlay.md) · [Connect a Web panel and test two-way feedback](web_overlay_user_guide.md#how-web-panels-connect)

## Buttons and encoders

![GEX palette previews of buttons, switches, rotary knobs, and thumbwheels](assets/overlay-widgets-controls.png)

### Buttons

| Widget | Example |
| --- | --- |
| Custom Button | Open the [Button Designer](button_designer_user_guide.md) to choose artwork, switch positions and an optional guard. |
| Button | Toggle lights, open another Web page, or call a page module when clicked. |
| Push Button | Use a square key for an autopilot command and its status light. |
| GPS Push Button | Put a backlit **LOC** key on a flight panel. |
| Display Button | Show a navigation icon or label on a square backlit key. |
| 2-position switch | Set a two-position system to **Off** or **On**. |
| 2-position Rocker | Make a latching gear or power switch. |
| 3-position Rocker | Select **Off**, **Standby**, or **On**. |
| Metal Rocker | Add a two-position metal lever for ignition or pumps. |
| Selector Knob | Choose a mode from custom labeled detents. |
| Hat | Show the direction of a four- or eight-way POV hat. |
| 4-way switch | Bind north, east, south, west, and optional center to separate buttons. |
| 2-way toggle | Send either of two commands from a switch with a center rest. |
| 3-way switch | Send **Up**, **Center**, or **Down** with a spring-loaded center. |

### Encoders

| Widget | Example |
| --- | --- |
| Encoder | Show an axis around a full dial, such as antenna bearing. |
| Endless Knob | Tune a radio with separate clockwise, counterclockwise, and push bindings. |
| Dual-shaft Knob | Adjust radio frequency with independent coarse and fine rings. |
| Thumbwheel | Step a setting up or down with an optional center press and return-to-center behavior. |

## Axis displays

![GEX palette previews of single-axis gauges, two-axis indicators, and three-axis plots](assets/overlay-widgets-axes.png)

### Single axis

| Widget | Example |
| --- | --- |
| Bar | Show rudder travel on a horizontal track. |
| Radio | Show the active step on a row of cells. |
| Fader | Adjust a virtual throttle with a sliding thumb. |
| Radial | Show brake pressure on a marked arc. |
| Paddle | Draw throttle position as a paddle moving along an arc. |

### Horizontal and vertical faders

For the blue Speed slider and green Accel slider on the Star Citizen Main panel, use [Web components → SC Flight Limits](#star-citizen-flight-limits). The standard **Fader** below is available on all three page types. Leave its feedback binding empty to follow a single mapped virtual output axis automatically while the profile runs. An explicit feedback binding takes priority.

Choose **Single axis → Fader**. In **Appearance**, set **Orientation** to **Vertical** or **Horizontal**, then resize the widget. The fill grows from the bottom or left by default. Use **Invert** to reverse the displayed direction.

![Three vertical faders and three matching horizontal faders with slim teal, standard orange and wide blue tracks](assets/overlay-examples-faders.png)

The matching colors show the same position in both orientations. These are examples you can build from one Fader widget. The vertical tracks are 222 pixels tall and the horizontal tracks are 352 pixels long.

| Example | Track thickness | Rungs | Thumb size | Use |
| --- | --- | --- | --- | --- |
| Slim teal | 22 px | 12 | 10 px | Fit several engine levels side by side. |
| Standard orange | 40 px | 8 | **One rung** | Follow a throttle with a thumb that scales with the track. |
| Wide blue | 64 px | 5 | 38 px | Give a touchscreen speed limiter a larger target. |

Set **Track** for the unfilled area, **Fill** for the current level, **Thumb** for the handle and **Rungs** for the dividing lines. The rung count changes the markings while the fader moves continuously. Set **Thumb size** to **0** for **One rung**.

To display a physical throttle, select its axis in **Input Bindings…**. To operate a virtual throttle, enable **Interactive** and assign a writable axis in **Output mappings…**. Drag the thumb and release it. The fader keeps its position. Try the **Display Gallery** in the [Loopback demo](#standalone-loopback-demo-profile) to see one fader drive several instruments.

### Circular value readouts

![Two Radial widgets showing 25 and 75 percent of travel, followed by an Encoder with one of 16 sectors highlighted](assets/overlay-examples-readouts.png)

- **Single axis → Radial** fills a 270° arc from minimum to maximum. The teal example uses **Arc width** 9 and **Ticks** 5. The orange example uses **Arc width** 20 and **Ticks** 13. Choose separate **Track**, **Arc** and **Ticks** colors. The percentages in the captions describe the sample positions.
- **Encoders → Encoder** highlights one sector around a full circle. The blue example uses **Ticks** 16 and **Ring thickness** 34. Adjust **Off fill** and **On fill** to make the selected position stand out.
- **Double axis → Circular** plots two coordinates inside a round pad. Use it for a thumbstick when you need direction and displacement together.

For a dial with a needle and a labeled scale, choose [Meters → Custom Gauge](#meters).

### Double axis

| Widget | Example |
| --- | --- |
| X/Y | Plot stick movement in a square frame. |
| Radar | Show a two-axis position with range rings and a line from the center. |
| Circular | Plot a thumbstick in a round frame. |
| Mouse | Show mouse displacement or a top-down mouse that recenters after idle. |

### 3 Axis

| Widget | Example |
| --- | --- |
| 3D axes | Plot translation or thrust across X, Y, and Z. |
| 3D polar | Plot a sensor pointing direction using azimuth, elevation, and range. |
| Triangle | Show how power is divided among three systems. |
| Radar FoV | Show radar slew, coverage, and range as a wedge. |

## Meters

![GEX palette previews of the Custom Gauge, History sparkline, LED Status Light, Segment Display, three HUD tapes, Counter, and Stopwatch](assets/overlay-widgets-meters.png)

| Widget | Example |
| --- | --- |
| Custom Gauge | Build an analog cockpit instrument with PNG or SVG artwork, generated tick marks, and one or more independently bound needles. Start with a clock, airspeed indicator, engine RPM gauge, altimeter, or car instrument. [Gauge Designer User Guide](gauge_designer_user_guide.md) |
| LED Status Light | Show gear, power, or other states with one, two, or three lenses. |
| Segment Display | Show a heading such as **007** or a pressure value such as **29.92**. Set **Minimum integer digits** to **3** for a zero-padded heading. Bind a separate power input when the readout should blank with the panel. |
| Speed Tape | Scroll airspeed from an axis or numeric telemetry. |
| Altitude Tape | Scroll altitude on a vertical HUD scale. |
| Heading Tape | Show a compass scale that wraps through north. |
| History | Show the current value and a sparkline for a single input, such as CPU usage, GPU usage, or FPS. Set **Data points** from 2 to 600 and optionally enable **Show trend line**. Each polling interval adds one point. |
| Counter | Group numeric or text readouts for frame rate, hardware sensors, telemetry, time, key tallies, or values published by a Python module. |
| Stopwatch | Time a lap or flight leg with a digital or analog face. |

Use **Polling → Interval** on gauges, History, counters, segment displays, tapes, and graphs to change how often they read their inputs. The default is **500 ms**. For an extended comparison of several inputs, use a **Temporal graph** with multiple datasets.

## Cockpit controls

![Cockpit palette with annunciators, panels, metal toggles and capped switches](assets/overlay-widgets-hardware.png)

| Widget | Example |
| --- | --- |
| Annunciator Grid | Build a bank of individually bound warning lights. |
| Annunciator Button | Press a lit warning tile to acknowledge a fault. |
| SVG Annunciator | Show a warning lens with animated artwork on a Web page. |
| Brushed Metal Panel | Place a metal surface behind a row of switches. |
| Metal Toggle · 2 Position | Latch battery power on or off. |
| Metal Toggle · 3 Position | Choose left, off or right. |
| Metal Toggle · One-Side Return | Latch one position and hold the other for a momentary command. |
| Metal Toggle · Center Return | Hold either direction for trim and release to center. |
| Capped Toggle · 2 Position | Use a colored cap to distinguish a fuel pump switch. |
| Capped Toggle · 3 Position | Choose low, off or high fan speed. |
| Capped Toggle · Spring Return | Hold a command briefly and release to return the switch. |
| Cockpit Back Panel | Group instruments on a panel with raised, recessed or flush fasteners. |

### Annunciators and backplates

Open **Overlay/Web → Widgets → Cockpit** and choose **Annunciator Grid**. The default is five columns by three rows. Choose your own rows and columns, add the matching brushed metal backplate, or place a single **Annunciator Button**. Each cell is a separate widget you can move, resize, relabel, or layer. Use the existing grouping command to move a whole assembly together.

Select a cell and set **Not-lit lens color**, **Light color**, and **Transition color** in **Appearance**. Choose lit green, amber, red, blue, or a custom tint. The standard button uses SVG lens and cover artwork on desktop and web panels. Clear **Animated SVG on web panels** to include the lamp in the web panel’s raster image.

**Indicator only** is the default. Select **Spring-loaded (momentary)** for press and release travel or **Toggle** for a latching button. Without a separate status binding, the light follows the button. A status binding can hold the lamp on independently of the button position.

Use **Input Bindings → Status light** to choose what illuminates the cell. For example, bind landing gear telemetry and enter `deploying, retracting` in **Transition values** for amber while the gear is moving. Set its action separately in **Output mappings** and enable **Interactive** on the page to use it as a touch button.

### Cockpit backplates

![Cockpit Back Panel with raised screws, A320 Recessed Panel with recessed screws and Brushed Metal Panel with flush screws, mounting holes and rivets](assets/overlay-examples-backplates.png)

| Palette entry | Starting appearance |
| --- | --- |
| **Cockpit → Cockpit Back Panel** | A dark plate with raised corner screws for a switch bank. |
| **Aircraft → A320 Recessed Panel** | A blue-gray plate with recessed fasteners for Airbus gear and lighting controls. |
| **Cockpit → Brushed Metal Panel** | A brushed surface with flush screws, mounting holes and metal rivets for an annunciator bank. |

Select the backplate and open **Appearance**. Choose **Retro** or **Modern** under **Style**, set **Panel color**, then choose **Raised screws**, **A320 recessed screws** or **Flush screws** under **Corner style**. Use **Corner screws** to hide or show the fasteners. The flush style also offers **Mounting holes** and **Metal rivets**. Group the finished plate with its controls to move them together.

### Metal and capped toggles

The **Cockpit** palette also includes two- and three-position **Metal Toggle** and **Capped Toggle** presets. Select a switch and open **Edit Button…** to choose a slim or wide metal handle, a colored plastic cap, and a plain or colored base ring. The switch can be vertical or horizontal.

On the **Button** tab, choose the **Default position**. On the **Positions** tab, enable **Return to default when released** for each momentary detent. For example, on a three-position switch, set Center as the default and enable return for Last only. First then stays latched and Last returns to Center when released. Set the individual output mappings and feedback bindings as you would for a custom button.

### Aircraft

The **Aircraft** palette group has presets for common cockpit controls. Click a preset to add it to the page, then assign the simulator commands in the inspector. The preset detents are editable so you can match the aircraft you fly.

![GEX palette thumbnails for the Landing Gear Lever, Flap Selector, Magneto Selector, Fuel Tank Selector, Battery Master Switch, Elevator Trim Switch, Autopilot Mode Selector, Radio Tuning Knob, A320 panel, gear indicator and light switches](assets/overlay-widgets-aircraft.png)

| Control | What to bind |
| --- | --- |
| Landing Gear Lever | Bind **Gear Up** and **Gear Down** separately. Click or tap the upper or lower half to latch the wheel-shaped lever in that position. The lever indicates the selected command position. Use a separately bound status light to show actual gear position. |
| Flap Selector | Bind the **UP**, **10°**, **20°**, and **FULL** detents to your aircraft's flap positions. |
| Magneto Selector | Bind **OFF**, **R**, **L**, and **BOTH** for a piston engine. |
| Fuel Tank Selector | Bind **OFF**, **LEFT**, **BOTH**, and **RIGHT** or edit the detents to match the fuel system. |
| Battery Master Switch | Bind the top and bottom positions to the master switch commands. |
| Elevator Trim Switch | Bind the upper and lower positions to the trim commands. The switch returns to center on release. |
| Autopilot Mode Selector | Bind **OFF**, **HDG**, **NAV**, and **APR** as separate mode commands. |
| Radio Tuning Knob | Bind the outer and inner rings for coarse and fine tuning. The center press has its own binding. |
| A320 Recessed Panel | Add a backplate with four corner cutouts, recessed flat-head screws, and cylindrical collars. The panel appears behind existing controls. |
| A320 Gear Indicator | Bind the red **UNLK** lamp and green downlock triangle separately for one gear leg. |
| A320 Two-position Light Switch | Bind two latching positions, such as **OFF** and **ON**. |
| A320 Three-position Light Switch | Bind three latching detents, such as **ON**, **AUTO**, and **OFF**. |

![A320-style cockpit backplate showing the four recessed corner fasteners](assets/a320-recessed-panel.png)

On an existing **Cockpit Back Panel**, choose **Appearance → Corner style → A320 recessed screws**. Turn off **Corner screws** to leave the cutouts open. The default blue-gray finish follows the Airbus cockpit color reference. [Airbus A320 cockpit](https://www.airbus.com/en/products-services/commercial-aircraft/cockpits)

### Airbus and Boeing

The Airbus and Boeing controls appear under **Special**. On an interactive web panel, scroll over a rotary knob or thumbwheel to adjust it. Right-click an Airbus push/pull knob to pull it, or hold its **PULL** area on a touchscreen.

![GEX palette previews of the Airbus FCU and EFIS controls and Boeing 737-style knobs and thumbwheel](assets/overlay-widgets-cockpit.png)

| Widget | Example |
| --- | --- |
| Airbus Speed Knob | Adjust selected speed with push and pull bindings. |
| Airbus Heading Knob | Adjust heading or track with push and pull bindings. |
| Airbus Altitude Knob | Set altitude and choose **100** or **1000 ft** increments on the outer ring. |
| Airbus Baro Knob | Set barometric pressure, select **inHg** or **hPa**, and bind push and pull separately. |
| Airbus Range Knob | Select an EFIS range from **10** to **320 NM**. |
| Boeing Course Knob | Set the selected course. |
| Boeing IAS/Mach Knob | Change the selected speed. |
| Boeing Heading Knob | Set heading and select a bank limit on the outer ring. |
| Boeing Altitude Knob | Change the selected altitude. |
| Boeing Vertical Speed Thumbwheel | Increase or decrease selected vertical speed. |

## SVG presets

On a **Web** page, enable **Interactive** to try these controls in a browser. Use **Output mappings…** for the command and **Input Bindings…** for feedback. For example, send an autopilot command on press and light the button when the simulator reports that autopilot is engaged. [Set up an AP button](web_overlay_user_guide.md#wire-an-ap-button)

### SVG controls

![SVG buttons, rockers, switches, paddle, thumbwheel and rotary controls](assets/overlay-widgets-svg-controls.png)

| Widget | Example |
| --- | --- |
| SVG Touch Button | Send a push-to-talk command while pressed. |
| SVG Display Button | Place a navigation key beside a display. |
| SVG GPS Button | Light the GPS key when its mode is active. |
| SVG Three-position Rocker | Drive trim up or down from a center position. |
| SVG Toggle | Turn cabin lighting on or off. |
| SVG Capped Switch | Identify a pump switch by its cap color. |
| SVG Thumbwheel | Scroll a radio frequency in small steps. |
| SVG Encoder | Send a step for each turn of the encoder. |
| SVG Rocker | Switch between two lighting modes. |
| SVG Flip Switch | Operate a metal battery switch. |
| SVG Paddle | Show the position of a throttle axis. |
| SVG Rotary Knob | Adjust instrument brightness. |
| SVG Dual-shaft Knob | Tune whole and fractional radio frequencies on separate rings. |
| SVG Selector | Choose a mode from fixed detents. |

### SVG annunciators

![Autopilot keys, warning lenses, round lamps, illuminated edges and a power ring](assets/overlay-widgets-svg-annunciators.png)

| Widget | Example |
| --- | --- |
| SVG Boeing MCP | Show autopilot engagement with two dots. |
| SVG Airbus AP | Light the rectangular window when AP 1 engages. |
| SVG Garmin GPS | Illuminate the bar below the GPS key. |
| SVG Master Caution | Acknowledge an amber caution. |
| SVG Master Warning | Acknowledge a red warning. |
| SVG Round Lamp | Show system status with a round lens. |
| SVG Round Button | Run a lamp test while the button is held. |
| SVG LED Lamp | Indicate power with a small status light. |
| SVG Edge Button | Light the border of the selected key. |
| SVG Power Button | Toggle power and show its state on the ring. |

### SVG aircraft knobs

![Airbus and Boeing SVG knobs and vertical speed wheel](assets/overlay-widgets-svg-knobs.png)

| Widget | Example |
| --- | --- |
| SVG Airbus Speed | Dial the target speed. |
| SVG Airbus Altitude | Set a selected altitude. |
| SVG Airbus Heading | Turn to the desired heading or track. |
| SVG Airbus Baro | Adjust the altimeter pressure setting. |
| SVG Airbus Range | Select the navigation display range. |
| SVG Boeing Course | Adjust the course for a navigation receiver. |
| SVG Boeing IAS/Mach | Set the airspeed or Mach target. |
| SVG Boeing Heading | Change the heading bug. |
| SVG Boeing Altitude | Set the altitude target for the autopilot. |
| SVG Boeing V/S Wheel | Roll the wheel to adjust climb or descent rate. |

## Panels, graphs, text, and media

These widgets appear under **Other**. Live-source widgets use icons in the gallery.

![GEX palette previews of graphs, labels, input display, shapes, and media widgets](assets/overlay-widgets-other.png)

| Widget | Example |
| --- | --- |
| Temporal graph | Compare several stick or pedal axes over time. |
| Bar graph | Compare paired throttle positions in one widget. |
| Label | Add a section heading or display the current GEX profile mode. |
| Backlit Label | Illuminate **MANAGED** or another annunciator from a bound input. |
| Keyboard / Mouse | Highlight controls during a stream or show a virtual keyboard on an interactive panel. |
| Shape | Add a divider, colored panel, or custom outline. |
| Image | Add a logo, illustration, or pasted reference image. |
| SVG Widget | Load a self-contained SVG on a Web page. Try the animated radar sweep in **examples/Radar Sweep.svg**. |
| Application | Show a live view of a local application window. |
| Remote View | Show a video feed from another GEX instance. |
| Stream Deck | Mirror a connected Stream Deck’s keys and supported controls. |
| Web browser | Display a web page in the overlay. |
| SC EFB | Browse local Star Citizen JPG plates from a Delta Consulting EFB installation. |
| OCR | Read text in a region of the screen and trigger a binding when a rule matches. |

## Custom Web components

Select a **Web** page in **Overlay/Web** to see **Widgets → Web components**. Drag a preset onto the canvas or click to add it. Move and resize the labeled rectangle, then choose **Open in browser** to see the working component. The group is hidden on **Windowed** and **On-screen** pages.

![Web components palette with the local clock, shield simulator and fourteen Star Citizen instruments and controls](assets/overlay-widgets-web.png)

### Star Citizen Flight Limits

Choose **SC Flight Limits** to add the pair of sliders from [Star Citizen Main](#star-citizen-cockpit). The blue **Speed** slider sets the speed limit. The green **Accel** slider sets the acceleration limit. Drag a grip up to raise its limit or down to lower it. Each percentage follows its [mapped virtual output axis](devices/star_citizen_user_guide.md#keep-speed-and-accel-synchronized-with-physical-controls), including changes from physical buttons. The ship’s actual speed appears separately in metres per second.

![Star Citizen Flight Limits with the blue Speed grip at 75% and the green Accel grip at 50%](assets/sc-flight-limits.png){ width="260" }

The example uses sample axis positions. For live control, [enable the Star Citizen integration](devices/star_citizen_user_guide.md#open-the-cockpit-panels), connect the game and map the corresponding Flight Operations axes in the active mode. A dash means the axis is unavailable. Both sliders come from one component, `sc:main:limiters`.

### Standalone components

These two presets work without a game connection or a page script.

| Widget | What to try |
| --- | --- |
| Local Clock | Show the local time on the device displaying the panel. It updates once a second. |
| Shield Simulator | Switch between bubble, two-, four- and six-face shields. Tap a face to reinforce it or tap the ship to balance the charge. |

![Local Clock showing the browser’s local time](assets/web-component-clock.png)

![Standalone Shield Simulator with six faces, hull health, Reset and Power up](assets/sc-shields-demo.png){ width="320" }

### Star Citizen instruments and controls

Presets beginning with **SC** use the [Star Citizen cockpit plugin](devices/star_citizen_user_guide.md#edit-the-live-cockpit). If the browser shows **Star Citizen cockpit unavailable**, check that the plugin has loaded and its cockpit is listed under **Pages**. The game build, vehicle, current station and profile mappings determine which readings and commands are available.

| Widget | What it adds |
| --- | --- |
| SC Flight Limits | Speed and acceleration sliders with separate percentage readouts. |
| SC Shields | Shield faces, hull health and resource indicators with supported reinforcement controls. |
| SC Scanner | Scan progress, contact selection, ping and a vertical focus slider. |
| SC Vitals | Circular health, oxygen, hunger, thirst and environmental readouts. |
| SC Emotes | A grid of available character gestures. |
| SC Flight Assist | IFCS mode switches and status indicators. |
| SC Target | Information about the selected combat target. |
| SC Countermeasures | Remaining countermeasure counts. |
| SC Turret Speed | A single vertical turret speed limiter. |
| SC Laser Power | A single vertical mining laser power slider. |
| SC Mining Gauges | Mining station readings and target information. |
| SC Salvage Gauges | Salvage station readings. |
| SC Frame Rate | Frame rate history from the Data panel. |
| SC Combat Modes | A compact row of flight assist controls for a combat layout. |

**Scan and shields.** Place **SC Scanner** on the left and **SC Shields** on the right. The scan focus slider changes the scan width while the shield display stays in view.

![Scan controls, focus slider and shield component side by side](assets/sc_panel_scanning.png)

**Circular readouts.** The left side of Environment is one **SC Vitals** component. It combines eight labeled values and their units with colored arcs.

![Environment panel with eight circular readouts for character and environmental data](assets/sc_panel_environment.png)

**Action grids.** **SC Emotes** fills the available area with named actions. Resize the component as a group instead of positioning each button separately.

![SC Emotes panel with round buttons for gestures](assets/sc_panel_emotes.png)

### Build your own Web component

Each preset uses a **Label** to store its position, size and **Web component** identifier. To make your own, add **Other → Label** on a Web page, set **Web component** to a unique name and use the page’s JavaScript and CSS to fill that rectangle. The [custom clock example](web_overlay_user_guide.md#customize-a-web-page-with-javascript-and-css) shows how to update the display and stop its timer when the page closes.

## See the widgets together

### Standalone Loopback demo profile

Open **Overlay Demo.xml** to explore the bundled demo pages and control galleries from one home page. The galleries run on Loopback with no panel import or Python module setup. [Open the profile](use_cases_and_solutions.md#loopback-demo-profile)

On **Demo Home**, choose **Cockpit Hardware Gallery**. Hold **Lamp Test** to light all 15 annunciators on the brushed metal panel. Release it, then move **Gear** and **ATC** to compare a latched switch with a spring-return switch. The bottom row of lenses follows the switches.

![Cockpit Hardware Gallery with all 15 annunciators lit and seven metal and capped toggles on brushed metal backplates](assets/loopback-demo-cockpit-hardware-gallery.png)

If the gallery is missing, [check the Bundled examples folder](use_cases_and_solutions.md#find-the-examples-folder) for a newer copy of **Overlay Demo.xml**.

![Switch Gallery showing push buttons, rockers, momentary switches, and a landing gear lever](assets/loopback-demo-switch-gallery.png)

![Knob Gallery showing latching selectors, endless encoders, dual-shaft knobs, and Airbus and Boeing controls](assets/loopback-demo-knob-gallery.png)

![Display Gallery showing a fader driving analog and linear gauges, a sparkline, a heading tape, and separate digital and status readouts](assets/loopback-demo-display-gallery.png)

### SVG demo panels

On **SVG Flight Controls**, drag the two rings of the dual-shaft knob separately. Open **SVG Lamps and Autopilot** to compare the indicator styles. The [Web Overlay User Guide](web_overlay_user_guide.md#svg-flight-controls) also explains how to import these two pages on their own.

![SVG Flight Controls with switches and rotary controls](assets/svg-flight-controls.png)

![SVG Lamps and Autopilot with warning buttons, lit rings and status lamps](assets/svg-autopilot.png)

### A320 Gear and Exterior Lights

This Web demo uses two A320 recessed backplates. The gear panel has an **UP/DOWN** lever and independent red **UNLK** and green downlock lamps for the nose, left, and right gear. The exterior lights panel has switches for strobe, beacon, wing, nav and logo, runway turn-off, left and right landing, and nose lights. [Airbus landing gear indications](https://safetyfirst.airbus.com/app/themes/mh_newsdesk/documents/archives/a320-landing-gear-downlock.pdf#page=2) · [Airbus exterior lights](https://www.airbus.com/en/newsroom/news/2017-05-red-green-and-white-shedding-light-on-aircraft-illumination)

![A320 gear and exterior lights demo with all six gear lamps illuminated during lamp test](assets/a320-gear-and-exterior-lights.png)

1. Import [A320 Gear and Exterior Lights.gexoverlay](https://raw.githubusercontent.com/muchimi/JoystickGremlinEx/develop/examples/A320%20Gear%20and%20Exterior%20Lights.gexoverlay) from **Overlay/Web** with the profile stopped. Leave **Replace existing pages** unchecked to add it to your layout.
2. For the local demonstration, download [a320_gear_lights_demo.py](https://raw.githubusercontent.com/muchimi/JoystickGremlinEx/develop/examples/a320_gear_lights_demo.py) and assign it under **Canvas → Python module** on the imported page.
3. Start the profile and click **Open in browser**. Select **DOWN** to light the green triangles. Click **Lamp Test** to light all six lamps, then **End Test** to return to the selected gear state. The exterior light switches latch locally.

To connect a simulator, clear the backing module assignment, replace the gear lever's demo bindings with your **Gear Up** and **Gear Down** outputs, and bind the exterior light switch positions. The lamps also listen for numeric OSC values on `/a320/gear/{nose,left,right}/unlk` and `/a320/gear/{nose,left,right}/down`. Use `1` for lit and `0` for dark. Each brace entry is a separate gear position, for six addresses in total.

### Cessna 172 Cockpit

The demo has two linked Web pages. **Cessna 172 Instruments** shows airspeed, a bank reference, altitude, turn rate, heading, vertical speed, RPM, and left and right fuel quantities. The bank reference shows roll against a fixed horizon. **Cessna 172 Switches** groups the engine, flight, electrical, and lighting controls.

Import the package from **Overlay/Web** with the profile stopped. Leave **Replace existing pages** unchecked to add both pages to your current layout. Select **Cessna 172 Instruments** in the **Web** output, click **Open in browser**, and use **Switches** or **Instruments** to move between pages. [Download Cessna 172 Cockpit](https://raw.githubusercontent.com/muchimi/JoystickGremlinEx/develop/examples/Cessna%20172%20Cockpit.gexoverlay)

![Cessna 172 instrument panel with six flight instruments, an RPM dial, and a dual-tank fuel gauge](assets/cessna-172-instruments.png)

The instruments show sample readings until they receive the first numeric OSC argument at these addresses.

| Instrument | OSC address | Units |
| --- | --- | --- |
| Airspeed | `/c172/airspeed` | Knots |
| Bank reference | `/c172/bank` | Degrees, positive to the right |
| Altimeter | `/c172/altitude` | Feet |
| Turn rate | `/c172/turn-rate` | Degrees per second, positive to the right |
| Heading | `/c172/heading` | Degrees |
| Vertical speed | `/c172/vertical-speed` | Feet per minute |
| Engine RPM | `/c172/rpm` | Revolutions per minute |
| Fuel quantity | `/c172/fuel/left` and `/c172/fuel/right` | Percent for each tank |

![Cessna 172 switches page with magneto, fuel and flap selectors, elevator trim, radio tuning, starter, electrical and lighting switches](assets/cessna-172-switches.png)

The selectors and latching switches can be tried locally. To control your simulator, assign writable bindings in the inspector and map them to the commands for your aircraft. Bind the trim switch to test its spring return and send trim commands.

### Hardware Monitor

Four Custom Gauges show CPU and GPU utilization and temperature. History charts add recent CPU usage, GPU usage, and FPS, alongside the numeric FPS counter. The FPS widgets show `n/a` when their provider has no reading. [Download Hardware Monitor](https://raw.githubusercontent.com/muchimi/JoystickGremlinEx/develop/examples/Hardware%20Monitor.gexoverlay)

### Overlay Module Demo

Web buttons call Python to change the dial’s range, feed the History widget and Counter, and control an LED and alert label. **Open details** and **Back to demo** link the two pages. Try this when you want to see how **Custom module** inputs and browser clicks work together. [Download and run the two-page demo](use_cases_and_solutions.md#run-the-two-page-demo)

### Fenix A320 FCU

Segment Displays show the selected speed, heading, altitude, vertical speed, and pressure. Airbus knobs and GPS Push Buttons handle the controls, and Backlit Labels show managed modes. The demo uses SimConnect telemetry and named Loopback controls. [Fenix A320 FCU demo and setup](use_cases_and_solutions.md#fenix-a320-series-fcu-demo)

![Fenix A320 demo with cockpit readouts, Airbus knobs, and an autopilot button row](assets/fenix_a320_fcu_overlay.png)

### Star Citizen Cockpit

The **Main** panel combines illuminated flight controls, directional shields, instrument readouts and two [Flight Limits sliders](#star-citizen-flight-limits). [Tour the live cockpit panels](devices/star_citizen_user_guide.md#open-the-cockpit-panels).

![Main cockpit with power switches, ship status, flight controls, shield arcs and speed and acceleration limits](assets/sc_panel_main_page.png)

### Star Citizen Flight Operations

Annunciators and brushed backplates put common flight functions on a tablet. The Flight Control page includes IFCS annunciators and a switch bank for master mode, doors, locks, and ATC. The other pages cover power allocation, targeting, scanning, and mining. [Star Citizen Flight Operations demo and setup](use_cases_and_solutions.md#star-citizen-flight-operations-demo)

![Star Citizen Flight Operations demo with backlit keys, a dual-shaft knob, and page navigation](assets/sc_flight_operations.png)

![Flight Control with illuminated flight assist annunciators and four metal toggles for master mode, doors, locks, and ATC](assets/sc_flight_control.png)
