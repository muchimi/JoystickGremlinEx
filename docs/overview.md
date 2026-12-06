---
title: "Joystick Remapping, Cockpit Panels, and Telemetry Overview"
description: "See how GremlinEx maps HOTAS buttons, merges joystick axes, serves browser-based cockpit panels, and uses live simulator telemetry."
---

# GremlinEx overview

GremlinEx (GEX) handles Windows joystick and HOTAS remapping for games and simulators. It turns physical controls and software inputs into virtual joystick, gamepad, keyboard, and mouse outputs. Start with one mapping, such as a joystick button that sends a keyboard shortcut. The same profile can later combine a stick, throttle, and pedals into one virtual joystick or use an interactive Web panel to control a game.

Inputs can come from joysticks, gamepads, throttles, pedals, keyboards, mice, Stream Deck keys and dials, or controls on an interactive Web page. A profile can also react to voice commands, named states, game telemetry, and incoming Open Sound Control (OSC) messages.

This overview covers the m77 series.

## Common use cases

For your first mapping, pick one input and one result. For example, assign a joystick button to the key your game uses for push-to-talk. Start the profile and test that the key presses and releases with the button. A **Basic** container holds the action that sends the key. Follow the [first-profile walkthrough](usage.md#set-up-an-m77-profile).

1. **Combine multiple devices into consolidated virtual device output.** Map the new stick's pitch axis and trigger to the same virtual axis and button your game already uses. The game can keep its existing virtual controller bindings. If it was bound directly to the old hardware, bind it to the virtual joystick once. [Create a virtual mapping](actions/map_to_vjoy_user_guide.md#create-your-first-mapping)
2. **Keep a game from seeing real hardware and only see virtual devices.** If the game detects your physical stick as well as its virtual output, use HidHide to hide the physical stick from the game while still allowing GremlinEx to read it. Then bind the game to the virtual joystick. [Virtual controller troubleshooting](usage.md#troubleshooting)
3. **Use a gamepad in a game that expects a joystick** Map the gamepad's left stick to pitch and roll on a virtual joystick, and map a face button to a joystick button.  GEX can take XINPUT devices and convert it to DINPUT.
4. **Use a joystick in a game that expects a gamepad.** Map the joystick's X and Y axes to the left stick of a Maestro XInput gamepad and its trigger to a gamepad button. [Choose a virtual controller](usage.md#virtual-controllers).  GEX can take DINPUT devices and map it to XINPUT.
5. **Control a game from a glass surface, like a touch screen, a phone or tablet, and have the panel update in real-time.** Put a landing gear button and a three-light indicator on a Web page. The button sends the game's gear command through a GremlinEx mapping. The lights use Star Citizen telemetry to show gear up, in transit, or down, including when you operate the gear from another control. [Web Overlay User Guide](web_overlay_user_guide.md)
6. **Send axis, button, hat, keyboard and mouse ouput to other GEX clients on the network.** Run GremlinEx on several computers on the same local network. Start by routing a single button from the PC with your controls to the PC running the game. Add axes or keyboard and mouse routing as needed. [Remote Control Guide](remote_control.md)
7. **Connect to an OSC control surface.** Use a button on an OSC control surface to trigger a GremlinEx mapping, or send a physical throttle's position to an OSC dashboard. Test one message address in either direction before adding more controls or feedback. [OSC Device User Guide](devices/osc_device_user_guide.md)
8. **Perform sophisticated filtering on axis data**.  GEX will curve, handle deadzones and run computations on axis data including stepped merging.  Handle noisy or chatty devices with ease, and merge, for example, toe-brakes on a rudder into a single axis.
9. **Change mappings at runtime**.  Invert or re-curve axis data via a button.
10. **Control games using your voice**.  Run an AI model locally to recognize your voice and use these commmands as triggers.
11. **Augment the gaming experience with audio cues using AI generated voice**. Trigger concurrent sounds, generate high quality speech from text.
12. **Display a graphical overlay on top of your game**.  Display and select from multiple graphic overlays to display additional information on top of the game screen in real time.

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
| Keyboard and mouse | Send keys, shortcuts, clicks, and wheel events with [Map to Keyboard/Mouse Ex](actions/keyboard_ex_user_guide.md). Use [Map to Mouse Ex](actions.md#map-to-mouse-ex) for pointer movement. To adjust a virtual axis with rotary encoder pulses, use [Virtual Remap’s Encoder mode](actions/map_to_vjoy_user_guide.md#encoder-adjust-with-pulses). Keyboard and mouse output can target a named application. |
| Direct simulator commands | Send Microsoft Flight Simulator events and writable values through SimConnect, or commands exposed by Star Citizen's experimental integration. |
| Game displays and cockpit panels | Show game data and control status in a desktop HUD, an OBS capture layout, or a Web overlay on a tablet. Drive Stream Deck key feedback or play audio and spoken cues from the same profile. |
| OSC messages | Send values and feedback to external control surfaces with **Map to OSC Ex**. |
| Outputs on another PC | Route supported controller, keyboard, or mouse outputs to a GremlinEx client on the local network. |
| Graphical overlays | GEX includes a full editor to let you design custom interactive overlays that support chroma key for streaming or just regular game window overlays. |
| Custom web based control panels | GEX includes a full editor to design web pages with buttons, knobs, sliders, custom gauges including a gauge editor, that send inputs to a game, and provide real time data back via telemetry from a game. |
| Telemetry support | GEX supports game telemetry to read data from games like Microsoft Flight Simulator 2024 and Star Citizen, as well as hardware sensors like GPU usage and CPU temperature. |

For a new virtual controller setup, use [GEX Maestro Bridge](https://github.com/muchimi/GEXMaestroBridgeService). Existing vJoy profiles can continue using vJoy or migrate their outputs to Maestro. Run one virtual controller stack at a time because Maestro and vJoy/ViGEm can conflict at the driver level. See the [Virtual Remap guide](actions/map_to_vjoy_user_guide.md) and the [Keyboard/Mouse Ex guide](actions/keyboard_ex_user_guide.md).

### Supported inputs

| Input | What GremlinEx can receive |
| --- | --- |
| physical Joystick and gamepads | GEX supports all game controllers compatible with the Microsoft DINPUT (joystick) or XINPUT (gamepad) standard regardless of manufacturer. |
| OSC messages | GEX can recognize OSC network traffic and trigger on received OSC commands.  For example, this enables GEX and BitFocus Companion to work together and lets GEX use input from any supported BitFocus Companion device. |
| Voice commands | Use spoken phrases to trigger profile actions through local voice recognition. [Voice Commands User Guide](devices/voice_commands_user_guide.md) |
| **[Interactive graphical panels](#interactive-graphical-panels)** | Turn a browser on your PC, phone, or tablet into a GEX control surface. Touch or click a control to run a profile mapping, and display live feedback from the game on the same panel. [Try the bundled demo](web_overlay_user_guide.md#loopback-demo-profile) |
| Input from a master GEX instance on the network | Clients can receive joystick, button, hat, keyboard and mouse output from a master instance on the network. |
| Input from telemetry modules | These modules are game specific and interface with the game's API or SDK to publish telemetry data to be used as inputs.  Currently supported modules are Star Citizen and Microsoft Flight Simulator. [Game Telemetry User Guide](telemetry_user_guide.md) |
| Specialty devices | GremlinEx supports the Octavi IFR1, SpaceMouse, Tobii Head Tracking, and Tobii Eye Gaze. [SpaceMouse and Tobii setup](usage.md#spacemouse-and-tobii-inputs) · [Octavi IFR1 output](actions.md#map-to-octavi-ifr1) |

GEX also has advanced filtering of input for devices that are "chatty" or "noisy" with full deadzone and curve support.

#### Interactive graphical panels

Build a touchscreen cockpit panel or flight sim button box in the **Overlay/Web** designer and serve it from GEX’s built-in Web server. Drag in switches, knobs, faders, gauges, and displays, or create your own controls with the **Button Designer** and **Gauge Designer**. A tablet button can run the same mapping as a physical switch. Returning telemetry can move a needle or light an indicator, and the same profile can play a click or speak a warning. [Button Designer User Guide](button_designer_user_guide.md) · [Gauge Designer User Guide](gauge_designer_user_guide.md) · [Add a touch control](web_overlay_user_guide.md#add-and-test-a-touch-control)

The bundled **Overlay Demo** profile is ready to use. Try a Stream Deck–style **Button Panel**, turn an encoder in the **Knob Gallery**, or run the A320 landing gear lamp test. The demos use the built-in Loopback device, so you can try the controls with just GEX and a browser. [Load the demo and wire a panel key to a game input](web_overlay_user_guide.md#loopback-demo-profile)

![The Overlay Demo Button Panel with a grid of touch-operated cockpit keys](assets/loopback-demo-button-panel.png)

### Transform inputs before they reach the game

| What you want to do | How GremlinEx handles it |
| --- | --- |
| Get finer aim or smoother steering | Calibrate the axis, add a deadzone, adjust the response curve, and filter noisy input. [Axis calibration](usage.md#axis-calibration) · [Curve Editor User Guide](curve_editor_user_guide.md) |
| Combine controls from different devices | Merge two toe brakes into one axis, or scale a steering axis with another control. Use [Virtual Remap](actions/map_to_vjoy_user_guide.md#merge-axes) to merge axes and [AFCS](usage.md#afcs-axis-flow-designer) for graphs with several processing steps. |
| Give a throttle detents | Use **Gated Axis** to split or rescale sections of travel and trigger an output when the throttle crosses a threshold. [Throttle detent example](actions/gated_axis_user_guide.md#hold-a-virtual-button-above-a-throttle-detent) |
| Use buttons or a dial as an axis | Step through flap positions with buttons or adjust a trim axis with an encoder. **Virtual Remap** can also use PID control to move smoothly to a target. |
| Change what a control does in flight | Use a mode or condition to select the mapping. Use hold, toggle, or timed pulses for individual outputs and a sequence when several actions need to run in order. |
| Apply mathematical transforms |  Define custom curves, use built-in s-curves, logarithmic or cubic, to manipulate inputs and outputs.  Scale one input from another input.  Merge inputs together using computations in real time.  Apply a PID controller to an output.  |

Use [Loopback](devices/loopback_device_user_guide.md) to pass a named axis or button between mappings. Use the [State device](devices/state_device_user_guide.md) to track flags such as whether a warning is acknowledged or a control layer is active. See the [Usage guide](usage.md#build-and-test-mappings) for setup and testing.

### Two-way game integration and telemetry

A cockpit control sends a command to the game. Telemetry brings the result back. The same setup works when the command comes from a physical switch, a tablet, or another mapped input.

1. **Send a command.** Map a tablet's landing gear button to Star Citizen's gear shortcut, or use **Map to Star Citizen** if the game exposes the command.
2. **Read what the game reports.** Bind an overlay indicator to the gear telemetry. With Star Citizen, three lamps can show gear up, in transit, and down. The indicator follows the ship even if you move the gear from the game's own cockpit controls.
3. **Use the reading elsewhere.** Play a cue when the gear is down, show the state on a Stream Deck key, or send a change to an OSC panel. Numeric readings such as MSFS airspeed or altitude can drive a HUD tape or trigger a mapping when a value crosses a threshold.

Microsoft Flight Simulator 2020 and 2024 use SimConnect for the same pattern. A button can send the gear toggle event, and a panel can display simulator readings such as airspeed, altitude, or heading. The optional GEX WASM module adds access to calculator expressions and custom simulator variables. Star Citizen support is experimental. Its vehicle telemetry and available commands depend on the game build, vehicle, and what the local game service exposes. [SimConnect User Guide](actions/map_to_simconnect_user_guide.md) · [Star Citizen Device User Guide](devices/star_citizen_user_guide.md)

OSC also works in both directions. Receive a panel's button or fader as a mappable input, then send back a value or indicator update through **Map to OSC Ex**. [OSC Device User Guide](devices/osc_device_user_guide.md)

### Overlays and Web panels

The [Overlay Designer](obs_overlay.md) supports desktop and browser layouts. Use single, dual, or triple **LED Status Lights** to show items such as landing gear position and transition. Use horizontal or vertical HUD tapes for speed, altitude, and heading. Bind widgets to a compatible source, including physical controls, Maestro, vJoy, Loopback, states, telemetry, and OSC.

A browser can open the Web page chooser or go straight to an overlay with its copied URL. Enable **Interactive** to operate writable controls. Use design mode to keep pages available while the profile is stopped, and export a `.gexoverlay` package to share the layout and its local assets. See the [Web Overlay User Guide](web_overlay_user_guide.md).

![Star Citizen Web overlay with cockpit controls and status lights](assets/sc_web_overlay_example.png)

### Gauge Designer

Build round dials or rectangular gauges for windowed overlays, on-screen HUDs, and Web panels. Layer PNG or SVG artwork for the face, tick plate, bezel, and covers. Generate tick marks or supply custom labels, then bind each needle independently to a controller axis, telemetry, OSC, or a value published by a Python backing module. Round dials support off-center pivots, and rectangular gauges use horizontal or vertical sliding bars.

Start with a built-in instrument such as a dual-tank fuel gauge, altimeter, airspeed indicator, tachometer, or analog clock. Share the finished design and its artwork as a `.gexgauge` package. [Gauge Designer User Guide](gauge_designer_user_guide.md) · [Overlay Widget Showcase](overlay_widget_showcase.md#meters) · [Overlay/Web Backing Module API](overlay_module_api.md) · [Standalone Loopback demo](web_overlay_user_guide.md#loopback-demo-profile)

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
