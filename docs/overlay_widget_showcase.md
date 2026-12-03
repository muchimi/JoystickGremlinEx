# Overlay Widget Showcase

Open **Overlay → Designer** and browse the **Widgets** palette. The galleries below use the same previews as GEX. Use the examples under each gallery to choose what to add to your own panel.

To try a widget, add it to a page, select it, and open **Bindings** in the inspector. Choose an axis, button, state, or telemetry source where supported. For a control that should send input from the browser or touchscreen, enable **Interactive** on the canvas and choose a writable binding such as a Loopback button or virtual axis. [Overlay Designer guide](obs_overlay.md) · [Web Overlay User Guide](web_overlay_user_guide.md)

## Buttons and encoders

![GEX palette previews of buttons, switches, rotary knobs, and thumbwheels](assets/overlay-widgets-controls.png)

### Buttons

| Widget | Example |
| --- | --- |
| Button | Toggle lights from a web panel. |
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

![GEX palette previews of a status light, segment display, HUD tapes, counter, and stopwatch](assets/overlay-widgets-meters.png)

| Widget | Example |
| --- | --- |
| LED Status Light | Show gear, power, or other states with one, two, or three lenses. |
| Segment Display | Show a heading such as **007** or a pressure value such as **29.92**. Set **Minimum integer digits** to **3** for a zero-padded heading. Bind a separate power input when the readout should blank with the panel. |
| Speed Tape | Scroll airspeed from an axis or numeric telemetry. |
| Altitude Tape | Scroll altitude on a vertical HUD scale. |
| Heading Tape | Show a compass scale that wraps through north. |
| Counter | Group frame rate, system stats, time, or a key tally. |
| Stopwatch | Time a lap or flight leg with a digital or analog face. |

## Cockpit controls

These widgets appear under **Special** in the palette. Bind their actions to your own simulator commands. On an interactive web panel, scroll over a rotary knob or thumbwheel to adjust it. Right-click an Airbus push/pull knob to pull it, or hold its **PULL** area on a touchscreen.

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
| Cockpit Back Panel | Group cockpit controls on a raised panel with optional corner screws. |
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

### Fenix A320 FCU

Segment Displays show the selected speed, heading, altitude, vertical speed, and pressure. Airbus knobs and GPS Push Buttons handle the controls, and Backlit Labels show managed modes. The demo uses SimConnect telemetry and named Loopback controls. [Fenix A320 FCU demo and setup](actions/map_to_simconnect_user_guide.md#fenix-a320-series-fcu-demo)

![Fenix A320 demo with cockpit readouts, Airbus knobs, and an autopilot button row](assets/fenix_a320_fcu_overlay.png)

### Star Citizen Flight Operations

GPS Push Buttons and status lights put common flight functions on a tablet. The other pages show flight control, power allocation, targeting, scanning, and mining. [Star Citizen Flight Operations demo and setup](web_overlay_user_guide.md#star-citizen-flight-operations-demo)

![Star Citizen Flight Operations demo with backlit keys, a dual-shaft knob, and page navigation](assets/sc_flight_operations.png)
