# Overlay Widget Showcase

Open the **Overlay/Web** tab, select a page under **Windowed**, **On-screen**, or **Web**, and browse the **Widgets** palette. The galleries use the same previews as GEX.

Select a widget to see its input options. Open **Input Bindings…** to configure feedback, datasets, or gauge needles. Enable **Interactive** on the page to use browser or touchscreen controls. Use **Output mappings…** to add actions that write to Loopback or a virtual device, or open another Web page. A page’s backing module can also handle widget events. [Overlay Designer guide](obs_overlay.md) · [Web Overlay User Guide](web_overlay_user_guide.md)

## Buttons and encoders

![GEX palette previews of buttons, switches, rotary knobs, and thumbwheels](assets/overlay-widgets-controls.png)

### Buttons

| Widget | Example |
| --- | --- |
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

### Annunciators and backplates

Open **Overlay/Web → Widgets → Cockpit** and choose **Annunciator Grid**. The default is five columns by three rows. Choose your own rows and columns, add the matching brushed metal backplate, or place a single **Annunciator Button**. Each cell is a separate widget you can move, resize, relabel, or layer. Use the existing grouping command to move a whole assembly together.

Select a cell and set **Not-lit lens color**, **Light color**, and **Transition color** in **Appearance**. Choose lit green, amber, red, blue, or a custom tint. The standard button uses SVG lens and cover artwork on desktop and web panels. Clear **Animated SVG on web panels** to include the lamp in the web panel’s raster image.

**Indicator only** is the default. Select **Spring-loaded (momentary)** for press and release travel or **Toggle** for a latching button. Without a separate status binding, the light follows the button. A status binding can hold the lamp on independently of the button position.

Use **Input Bindings → Status light** to choose what illuminates the cell. For example, bind landing gear telemetry and enter `deploying, retracting` in **Transition values** for amber while the gear is moving. Set its action separately in **Output mappings** and enable **Interactive** on the page to use it as a touch button.

Add a **Brushed Metal Panel** as a standalone background for annunciators, switches, gauges, and other widgets. Adjust the panel color and toggle flush screws, mounting holes, and metal rivets in **Appearance**. Both widgets work on desktop overlays and Web pages.

### Metal and capped toggles

The **Cockpit** palette also includes two- and three-position **Metal Toggle** and **Capped Toggle** presets. Select a switch and open **Edit Button…** to choose a slim or wide metal handle, a colored plastic cap, and a plain or colored base ring. The switch can be vertical or horizontal.

On the **Button** tab, choose the **Default position**. On the **Positions** tab, enable **Return to default when released** for each momentary detent. For example, on a three-position switch, set Center as the default and enable return for Last only. First then stays latched and Last returns to Center when released. Set the individual output mappings and feedback bindings as you would for a custom button.

### Aircraft

The **Aircraft** palette group has presets for common cockpit controls. Click a preset to add it to the page, then assign the simulator commands in the inspector. The preset detents are editable so you can match the aircraft you fly.

![GEX palette thumbnails for the Landing Gear Lever, Flap Selector, Magneto Selector, Fuel Tank Selector, Battery Master Switch, Elevator Trim Switch, Autopilot Mode Selector, and Radio Tuning Knob](assets/overlay-widgets-aircraft.png)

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

## Panels, graphs, text, and media

These widgets appear under **Other**. Live-source widgets use icons in the gallery.

![GEX palette previews of back panels, graphs, labels, input display, shapes, and media widgets](assets/overlay-widgets-other.png)

| Widget | Example |
| --- | --- |
| Cockpit Back Panel | Group cockpit controls on a backplate with raised or A320-style recessed corner screws. |
| Temporal graph | Compare several stick or pedal axes over time. |
| Bar graph | Compare paired throttle positions in one widget. |
| Label | Add a section heading or display the current GEX profile mode. |
| Backlit Label | Illuminate **MANAGED** or another annunciator from a bound input. |
| Keyboard / Mouse | Highlight controls during a stream or show a virtual keyboard on an interactive panel. |
| Shape | Add a divider, colored panel, or custom outline. |
| Image | Add a logo, illustration, or pasted reference image. |
| Application | Show a live view of a local application window. |
| Remote View | Show a video feed from another GEX instance. |
| Stream Deck | Mirror a connected Stream Deck’s keys and supported controls. |
| Web browser | Display a web page in the overlay. |
| SC EFB | Browse local Star Citizen JPG plates from a Delta Consulting EFB installation. |
| OCR | Read text in a region of the screen and trigger a binding when a rule matches. |

## See the widgets together

### Standalone Loopback demo profile

Open **Overlay Demo.xml** to explore all the bundled demo pages and four dedicated galleries from one home page. The galleries run on Loopback with no panel import or Python module setup. [Open the profile](use_cases_and_solutions.md#loopback-demo-profile)

On **Demo Home**, choose **Cockpit Hardware Gallery**. Hold **Lamp Test** to light all 15 annunciators on the brushed metal panel. Release it, then move **Gear** and **ATC** to compare a latched switch with a spring-return switch. The bottom row of lenses follows the switches.

![Cockpit Hardware Gallery with all 15 annunciators lit and seven metal and capped toggles on brushed metal backplates](assets/loopback-demo-cockpit-hardware-gallery.png)

If the gallery is missing, [check the Bundled examples folder](use_cases_and_solutions.md#find-the-examples-folder) for a newer copy of **Overlay Demo.xml**.

![Switch Gallery showing push buttons, rockers, momentary switches, and a landing gear lever](assets/loopback-demo-switch-gallery.png)

![Knob Gallery showing latching selectors, endless encoders, dual-shaft knobs, and Airbus and Boeing controls](assets/loopback-demo-knob-gallery.png)

![Display Gallery showing a fader driving analog and linear gauges, a sparkline, a heading tape, and separate digital and status readouts](assets/loopback-demo-display-gallery.png)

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

The **Flight** panel combines landing gear and VTOL buttons with digital instruments and power controls. This example uses sample telemetry. [View Main, Flight, Combat, and Ship in the cockpit gallery](use_cases_and_solutions.md#star-citizen-cockpit-examples)

![Star Citizen Flight panel with illuminated power buttons and speed, altitude, and heading displays](assets/sc_cockpit_flight.png)

### Star Citizen Flight Operations

Annunciators and brushed backplates put common flight functions on a tablet. The Flight Control page includes IFCS annunciators and a switch bank for master mode, doors, locks, and ATC. The other pages cover power allocation, targeting, scanning, and mining. [Star Citizen Flight Operations demo and setup](use_cases_and_solutions.md#star-citizen-flight-operations-demo)

![Star Citizen Flight Operations demo with backlit keys, a dual-shaft knob, and page navigation](assets/sc_flight_operations.png)

![Flight Control with illuminated flight assist annunciators and four metal toggles for master mode, doors, locks, and ATC](assets/sc_flight_control.png)
