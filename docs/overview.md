---
title: "Joystick Remapping, Cockpit Panels, and Telemetry Overview"
description: "See how GremlinEx maps HOTAS buttons, merges joystick axes, serves browser-based cockpit panels, and uses live simulator telemetry."
---

# GremlinEx overview

GremlinEx (GEX) handles Windows joystick and HOTAS remapping for games and simulators. It turns physical controls and software inputs into virtual joystick, gamepad, keyboard, and mouse outputs. Start with one mapping, such as a joystick button that sends a keyboard shortcut. The same profile can later combine a stick, throttle, and pedals into one virtual joystick or use an interactive Web panel to control a game.

Use the [supported inputs](#supported-inputs) list to find a setup guide or [choose an editor](#choose-an-editor) to design a panel, instrument or axis response.

See the [GremlinEx m77 architecture diagram](index.md#general-architecture) for the input, mapping and output paths.

## Common use cases

[See Common GremlinEx use cases in Use Cases and Solutions](use_cases_and_solutions.md#common-use-cases).

## What you can build in one GEX profile

- **Everyday controller mappings.** Remap buttons and axes, tune curves and deadzones, combine axes across devices, and switch mappings with modes or conditions. Send the result to a virtual joystick, XInput gamepad, keyboard, or mouse.
- **A cockpit that responds to the game.** A physical switch and a browser button can both trigger the same named Loopback input. Map that input to a game command once. Use returning telemetry to update a Web indicator, drive a hardware key's appearance, or play a spoken cue.
- **A cockpit spread across devices.** Design desktop and browser panels in GEX, share their layouts and media as overlay packages, and exchange commands and feedback with OSC devices. Send mapped outputs to another PC and bring its screen or application view back into an overlay.

<span id="key-features-what-can-gremlinex-do"></span>

## Key features { #key-features-what-is-gremlinex }

### Supported outputs

| Output | What GremlinEx can send |
| --- | --- |
| Virtual joystick | Axes, buttons, and hats through GEX Maestro Bridge (HIDMaestro) or vJoy. Use **Virtual Remap** to select the controller and control you want the game to see.  Games will recognize the output as one or more joysticks. |
| Virtual gamepad | Xbox 360-style XInput controls through GEX Maestro Bridge, including sticks, triggers, buttons, and the D-pad.  Output to gamepads is unified in GEX via the virtual mapper that works with joysticks or gamepads and has the same features.  Games will recognize the output as up to four gamepads. |
| Keyboard and mouse | Send keys, shortcuts, clicks, and wheel events with [Map to Keyboard/Mouse Ex](actions/keyboard_ex_user_guide.md). Use [Map to Mouse Ex](actions.md#map-to-mouse-ex) for pointer movement. To adjust a virtual axis with rotary encoder pulses, use [Virtual Remap’s Encoder mode](actions/map_to_virtual_user_guide.md#encoder-adjust-with-pulses). Keyboard and mouse output can target a named application. |
| Direct simulator commands | Send Microsoft Flight Simulator events and writable values through SimConnect, or commands exposed by Star Citizen's experimental integration. |
| Game displays and cockpit panels | Show game data and control status in a desktop HUD, an OBS capture layout, or a Web overlay on a tablet. Drive Stream Deck key feedback or play audio and spoken cues from the same profile. |
| OSC messages | Send values and feedback to external control surfaces with **Map to OSC Ex**. |
| Outputs on another PC | Route supported controller, keyboard, or mouse outputs to a GremlinEx client on the local network. |
| Graphical overlays | Use the [Overlay Designer](obs_overlay.md) for game overlays or chroma key capture in OBS. |
| Custom web based control panels | Build [interactive Web panels](web_overlay_user_guide.md) with buttons, knobs, sliders and [custom gauges](gauge_designer_user_guide.md) that display live game data. |
| Telemetry support | GEX supports game telemetry to read data from games like Microsoft Flight Simulator 2024 and Star Citizen, as well as hardware sensors like GPU usage and CPU temperature. |

For a new virtual controller setup, use [GEX Maestro Bridge](https://github.com/muchimi/GEXMaestroBridgeService). Existing vJoy profiles can continue using vJoy or migrate their outputs to Maestro. Run one virtual controller stack at a time because Maestro and vJoy/ViGEm can conflict at the driver level. See the [Virtual Remap guide](actions/map_to_virtual_user_guide.md) and the [Keyboard/Mouse Ex guide](actions/keyboard_ex_user_guide.md).

### Supported inputs

| Input | What GremlinEx can receive |
| --- | --- |
| [Joysticks and gamepads](devices/joystick_gamepad_user_guide.md) | Map DirectInput and XInput axes, buttons and hats on sticks, throttles, pedals, wheels and gamepads. |
| [Hat position buttons](devices/joystick_gamepad_user_guide.md#map-individual-hat-positions) | Map the eight directions and center as separate buttons. The original hat input remains available for mappings that use the whole hat. |
| [Keyboard and mouse](devices/keyboard_mouse_user_guide.md) | Trigger an action with a key, shortcut or mouse button. |
| [Stream Deck](streamdeck.md#how-stream-deck-works-with-gex) | Choose Bitfocus Companion (recommended) or the direct GEX Stream Deck bridge. |
| [Bitfocus Companion devices](devices/bitfocus_companion_setup_guide.md) | Receive key presses and dial turns from Companion surfaces such as Stream Deck and Loupedeck Live. |
| [MIDI](devices/midi_device_user_guide.md) | Use notes, knobs and faders as buttons, change triggers or axes. |
| [OSC messages](devices/osc_device_user_guide.md) | Map an incoming network address and its arguments to a control. |
| [Voice commands](devices/voice_commands_user_guide.md) | Run a mapping when local recognition matches a spoken phrase. |
| [Interactive graphical panels](web_overlay_user_guide.md#add-and-test-a-touch-control) | Operate buttons, switches and knobs from a browser. [Try a sample panel](#interactive-graphical-panels). |
| [Networked GEX instances](remote_control.md) | Receive controller, keyboard and mouse outputs sent by a master instance. |
| [Game telemetry](telemetry_user_guide.md) | Use values and events from [Star Citizen](devices/star_citizen_inputs.md) or [Microsoft Flight Simulator](devices/msfs_simconnect_user_guide.md). |
| [Octavi IFR1](devices/octavi_ifr1_user_guide.md) | Assign panel keys, knob presses and encoder turns. |
| [SpaceMouse](devices/spacemouse_user_guide.md) | Map translation, rotation and buttons on supported 3Dconnexion devices. |
| [OpenTrack](devices/opentrack_user_guide.md) | Use head movement as profile input. |
| [Loopback](devices/loopback_device_user_guide.md) | Share a named axis or button between mappings and panels. |
| [State](devices/state_device_user_guide.md) | React to changes in a named flag or value. |
| [Mode and profile events](profile_startup_user_guide.md) | Run actions at profile startup or when entering or leaving a mode. |
| [Plugin inputs](user_plugin_api.md#mappable-telemetry-inputs) | Map telemetry published by a user plugin. |

Open the [input panel guide](input_panel_user_guide.md) to find, hide or mute controls. If a stick jitters at rest or a throttle sends frequent updates, see [how axis filtering works](input_panel_user_guide.md#axis-filtering).

### Choose an editor

| Editor | What to build |
| --- | --- |
| [Bitfocus Companion page designer](devices/bitfocus_companion_setup_guide.md#design-companion-pages-from-gex) | Lay out keys, assign commands, preview feedback and publish a page to Companion. |
| [Direct Stream Deck designer](streamdeck.md#design-a-flight-page) | Arrange pages, keys and feedback for the Elgato plugin bridge. |
| [Overlay Designer](obs_overlay.md) | Place a HUD over a game window or design a windowed display for OBS. |
| [Web panel editor](web_overlay_user_guide.md) | Use the Web section of Overlay/Web to build interactive surfaces for browser-enabled devices. [Browse the controls](overlay_widget_showcase.md). |
| [Button Designer](button_designer_user_guide.md) | Customize a button or switch with artwork for its different positions. |
| [Gauge Designer](gauge_designer_user_guide.md) | Build a dial or linear gauge and bind its needles to live values. |
| [Curve Editor](curve_editor_user_guide.md) | Tune how a physical axis responds at the center and ends of its travel. |
| [AFCS axis flow designer](usage.md#afcs-axis-flow-designer) | Combine several axes and connect processing steps in a graph. |

### Interactive graphical panels

Build a touchscreen cockpit panel or flight sim button box in the [Overlay/Web designer](obs_overlay.md) and serve it from GEX’s built-in Web server. Drag in switches, knobs, faders, gauges, and displays, or create your own controls with the [Button Designer](button_designer_user_guide.md) and [Gauge Designer](gauge_designer_user_guide.md). A tablet button can run the same mapping as a physical switch. Returning telemetry can move a needle or light an indicator, and the same profile can play a click or speak a warning. [Add a touch control](web_overlay_user_guide.md#add-and-test-a-touch-control)

The bundled **Overlay Demo** profile is ready to use. Try a Stream Deck–style **Button Panel**, turn an encoder in the **Knob Gallery**, or run the A320 landing gear lamp test. The demos use the built-in Loopback device, so you can try the controls with just GEX and a browser. [Load the demo and wire a panel key to a game input](use_cases_and_solutions.md#loopback-demo-profile)

![The Overlay Demo Button Panel with a grid of touch-operated cockpit keys](assets/loopback-demo-button-panel.png)

### Transform inputs before they reach the game

| What you want to do | How GremlinEx handles it |
| --- | --- |
| Get finer aim or smoother steering | Calibrate the axis, add a deadzone, adjust the response curve, and filter noisy input. [Axis calibration](usage.md#axis-calibration) · [Curve Editor User Guide](curve_editor_user_guide.md) |
| Combine controls from different devices | Merge two toe brakes into one axis, or scale a steering axis with another control. Use [Virtual Remap](actions/map_to_virtual_user_guide.md#merge-axes) to merge axes and [AFCS](usage.md#afcs-axis-flow-designer) for graphs with several processing steps. |
| Give a throttle detents | Use **Gated Axis** to split or rescale sections of travel and trigger an output when the throttle crosses a threshold. [Throttle detent example](use_cases_and_solutions.md#hold-a-virtual-button-above-a-throttle-detent) |
| Use buttons or a dial as an axis | Step through flap positions with buttons or adjust a trim axis with an encoder. **Virtual Remap** can also use PID control to move smoothly to a target. |
| Change what a control does in flight | Use a mode or condition to select the mapping. Use hold, toggle, or timed pulses for individual outputs and a sequence when several actions need to run in order. |
| Apply mathematical transforms |  Define custom curves, use built-in s-curves, logarithmic or cubic, to manipulate inputs and outputs.  Scale one input from another input.  Merge inputs together using computations in real time.  Apply a PID controller to an output.  |

Use [Loopback](devices/loopback_device_user_guide.md) to pass a named axis or button between mappings. Use the [State device](devices/state_device_user_guide.md) to track flags such as whether a warning is acknowledged or a control layer is active. See the [Usage guide](usage.md#build-and-test-mappings) for setup and testing.

### Two-way game integration and telemetry

A cockpit control sends a command to the game. Telemetry brings the result back. The same setup works when the command comes from a physical switch, a tablet, or another mapped input.

1. **Send a command.** Map a tablet's landing gear button to Star Citizen's gear shortcut, or configure a game-command trigger in the Star Citizen plugin if the game exposes the command.
2. **Read what the game reports.** Bind an overlay indicator to the gear telemetry. With Star Citizen, three lamps can show gear up, in transit, and down. The indicator follows the ship even if you move the gear from the game's own cockpit controls.
3. **Use the reading elsewhere.** Play a cue when the gear is down, show the state on a Stream Deck key, or send a change to an OSC panel. Numeric readings such as MSFS airspeed or altitude can drive a HUD tape or trigger a mapping when a value crosses a threshold.

Microsoft Flight Simulator 2020 and 2024 use SimConnect for the same pattern. A button can send the gear toggle event, and a panel can display simulator readings such as airspeed, altitude, or heading. The optional GEX WASM module adds access to calculator expressions and custom simulator variables. Star Citizen support is experimental. Its vehicle telemetry and available commands depend on the game build, vehicle, and what the local game service exposes. [SimConnect User Guide](actions/map_to_simconnect_user_guide.md) · [Star Citizen Device User Guide](devices/star_citizen_user_guide.md)

OSC also works in both directions. Receive a panel's button or fader as a mappable input, then send back a value or indicator update through **Map to OSC Ex**. [OSC Device User Guide](devices/osc_device_user_guide.md)

### Overlays and Web panels

The [Overlay Designer](obs_overlay.md) supports desktop and browser layouts. Use single, dual, or triple **LED Status Lights** to show items such as landing gear position and transition. Use horizontal or vertical HUD tapes for speed, altitude, and heading. Bind widgets to a compatible source, including physical controls, Maestro, vJoy, Loopback, states, telemetry, and OSC.

[See how an on-screen overlay works](obs_overlay.md#how-an-overlay-appears-over-a-game) and [set up a HUD over your game](obs_overlay.md#on-screen-hud).

[View the Web panel architecture](web_overlay_user_guide.md#how-web-panels-connect) and [example page index](web_overlay_user_guide.md#open-the-panel-index). Compare [design and runtime modes](web_overlay_user_guide.md#design-mode-and-runtime-mode) and [trace a landing gear command and its feedback](web_overlay_user_guide.md#two-way-communication).

A browser can open the Web page chooser or go straight to an overlay with its copied URL. Enable **Interactive** to operate writable controls. Use design mode to keep pages available while the profile is stopped, and export a `.gexoverlay` package to share the layout and its local assets. See the [Web Overlay User Guide](web_overlay_user_guide.md).

![Main cockpit with power switches, ship status, flight controls, shield arcs and speed and acceleration limits](assets/sc_panel_main_page.png)

### Gauge Designer

Build round dials or rectangular gauges for windowed overlays, on-screen HUDs, and Web panels. Layer PNG or SVG artwork for the face, tick plate, bezel, and covers. Generate tick marks or supply custom labels, then bind each needle independently to a controller axis, telemetry, OSC, or a value published by a Python backing module. Round dials support off-center pivots, and rectangular gauges use horizontal or vertical sliding bars.

Start with a built-in instrument such as a dual-tank fuel gauge, altimeter, airspeed indicator, tachometer, or analog clock. Share the finished design and its artwork as a `.gexgauge` package. [Gauge Designer User Guide](gauge_designer_user_guide.md) · [Overlay Widget Showcase](overlay_widget_showcase.md#meters) · [Overlay/Web Backing Module API](overlay_module_api.md) · [Standalone Loopback demo](use_cases_and_solutions.md#loopback-demo-profile)

### Build a networked simpit

- **One PC.** Plug your controls into the game PC and map them to a virtual joystick, gamepad, or keyboard. Add a desktop HUD if you want live data on the same display.
- **One PC and a tablet.** Serve a Web overlay from the game PC. Open its URL in the tablet browser on the same network and use the panel to send commands and display live readings.
- **Separate control and game PCs.** Run GremlinEx on both computers and send mapped controller, keyboard, or mouse outputs from the controls PC to the game PC over the local network. For a return picture, enable video on the client and show its screen or application in a **Remote View** widget. Run the game integration where the game is running, and open its telemetry panel from a browser elsewhere in the cockpit. [Remote Control Guide](remote_control.md) · [Web Overlay User Guide](web_overlay_user_guide.md)

### Additional controls and feedback

- **Stream Deck** adds profile-controlled pages and visual feedback to the Elgato hardware. See the [Stream Deck guide](streamdeck.md).
- **Voice** turns locally recognized phrases into profile inputs. [Set up and test a voice command](devices/voice_commands_user_guide.md)
- **Play Sound/TTS** provides audio feedback, from a short confirmation to generated speech. See the [Play Sound User Guide](actions/play_sound_user_guide.md).

## Install and start

On 64-bit Windows, use GremlinEx Setup or the portable release. Both include the application runtime. The bundled and online installers let you configure these components during setup.

- **GEX Maestro Bridge** provides virtual joysticks and gamepads. Setup can download and install it or offer an upgrade when a newer version is available.
- **HidHide** lets you control which applications can see your physical controllers. Setup can download and install it when needed.
- **GremlinEx WASM for Microsoft Flight Simulator** supports calculator expressions and custom simulator variables. Setup offers it when it finds an MSFS 2020 or 2024 Community folder.
- **Overlay and Web services** are enabled by default in Setup. It checks the configured HTTP port and adds a firewall rule for the local subnet on Private networks if needed.

The online installer can also download additional dependencies if not located on your device. In GremlinEx, enable any additional integrations you need under **Options → Modules** and restart if prompted. Keyboard, mouse, OSC, and direct simulator outputs can run without a virtual controller provider.

The installer is version aware and can check for updates, and will download and install GEX components or optional modules as needed based on your selection.

Of importance, VJOY and VIGEM are no longer required components and new installs should instead use the new bridge module that implements new virtual devices.  Support for old profiles is automatic so no change from vJoy to the new bridge module is needed, although the profiles can be converted automatically if needed.

Follow [Set up an m77 profile](usage.md#set-up-an-m77-profile) for your first mapping. Use the [Actions](actions.md) and [Containers](containers.md) references when configuring a specific tool.
