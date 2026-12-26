---
title: "GremlinEx (GEX) - Windows Joystick and HOTAS-HOSAS Remapper"
description: "Remap a joystick, HOTAS, HOSAS or pedals on Windows. Build touchscreen cockpit panels and show live telemetry from Microsoft Flight Simulator and Star Citizen.  Use voice recognition to trigger commands.  Send joystick data to other instances on the network."
---

# GremlinEx (GEX): Windows Joystick and HOTAS Remapping { #introduction }

(this documentation is a work in progress as new features and updates are made for the m77 version currently in testing).

## What is GremlinEx (GEX)?

GremlinEx (GEX) is a Windows joystick, keyboard and mouse remapper for flight simulators, Star Citizen, and other games. Combine a stick, throttle, and pedals into a virtual joystick, or map a HOTAS button to a keyboard shortcut or a macro. Build touchscreen cockpit panels you design that run in a phone or tablet browser and show live game telemetry.  Use voice recognition to trigger commands.  Send joystick, gamepad output to other clients on the network.  Convert gamepads to joysticks and joysticks to gamepads.  Use conditions, state machines, modes.  Write your own custom modules.  Optimized for low latency and high performance.

See the [feature overview](overview.md#key-features-what-is-gremlinex) and the [architecture overview](#general-architecture).

### Where to get it

The project is on gitHub and the current stable test versions are located here [m77 release branch](https://github.com/muchimi/JoystickGremlinEx/releases/tag/m77_series).

### Audience

The audience for GremlinEx (GEX) is anyone looking to easily integrate and unify multiple hardware input devices from joysticks to control panels and map it to a game without having to use proprietary vendor software.

GremlinEx is simple to use for simple mapping scenarios, yet can also perform very complex mapping tasks with its more advanced options.

GEX includes a rich set of tools for the transformations, manipulation, processing and routing of inputs.  GEX supports anything from custom joystick curve editing to conditional output, execution.  It supports profile modes and a dynamic state machine to dynamically control the branching and execution of mappings at runtime.  GremlinEx can also remote control other GEX instances on the network, playback audio, supports dynamic text to speech, voice recognition, axis merging and axis splitting and scaling, curving and calibration.

GEX is based on years of experience with various game mapping software and specific challenges related to supporting multiple simulation games, each with their own approach, and wanting to provide a unified experience that does all the mapping in one unified application.

A more detailed look at features supported by GremlinEx can be found in the [overview section](overview.md) of the documentation.

### GEX performance

GEX is optimized for low latency at profile runtime.  The algorithms and data structures used are all designed to minimize the processing time between an input and the resulting output to be suitable for real-time processing of concurrent inputs.  GEX in most cases performs this mapping in under two (2) milliseconds in benchmarks although this can vary with hardware and type.  The design goal is under 10 milliseconds.

- targets high speed runtime processing in the sub millisecond range
- low CPU overhead for most modes (varies with profile complexity)
- built in Python but leverages native C++ for fast execution, and contains specialized modules in C# and JavaScript/HTML for browser agnostic web content.
- Note that complex profiles and displaying hundreds of inputs concurrently may increase CPU and memory usage by a significant amount.  To this end, GEX offers multiple UI filters to reduce the visible input count.   This usage is for design time only and does not typically carry over into the execution phase, although it is recommend once the profile is designed to limit the number of inputs displayed in the UI to reduce the overall footprint, and to disable modules that you do not use so they don't consume resources just by being loaded.

### What can you do with GEX?

To try GEX without a game or controller, [load the Overlay Demo profile](use_cases_and_solutions.md#loopback-demo-profile). Open [Demo Home](assets/loopback-demo-demo-home.png) to explore working buttons, switches, gauges and cockpit panels.

#### Map your controls

| What you can do | See an example | Learn how |
| --- | --- | --- |
| Combine a stick, throttle and pedals in one profile, even across different brands. | [Mapping workspace](assets/ui_overview_2.png) | [Set up a profile](usage.md#set-up-an-m77-profile) and [map a HOTAS axis](use_cases_and_solutions.md#map-a-joystick-or-hotas-axis) |
| Merge pedal axes or trigger a button when a throttle crosses a detent. | [Merged pedals](assets/virtual-remap-merge-axes.png) and [throttle gates](assets/gated_axis_guide_editor.png) | [Merge axes](actions/map_to_virtual_user_guide.md#merge-axes) or [set up a gated axis](use_cases_and_solutions.md#gated-axis-examples) |
| Give one button or hat separate actions for a tap, hold or double tap. | [TempoEx editor](assets/tempoex-editor-setup.png) | [Try all three gestures](containers/tempoex_user_guide.md#try-all-three-gestures) or browse [containers](containers.md) and [actions](actions.md) |
| Send joystick, keyboard or mouse input to games and other applications. | [Virtual button mapping](assets/simple_button_mapping_sequence.png) and [keyboard pulse](assets/keyboard_ex_pulse_single.png) | [Map a button](use_cases_and_solutions.md#map-a-joystick-or-hotas-button) or [send keyboard and mouse commands](use_cases_and_solutions.md#keyboard-and-mouse-output-examples) |
| Use HidHide to prevent a game from responding to both the physical and virtual controller. | [Physical and virtual input paths](assets/gremlinex-architecture.png) | [Configure HidHide](resources.md#hidhide) and [troubleshoot duplicate inputs](usage.md#troubleshooting) |
| Share axes, buttons and keys with another GEX PC on your network, with optional local output. | [Remote Control setup](assets/remote_control_setup.png) | [Send a remote button command](use_cases_and_solutions.md#send-a-button-command-to-another-gex-pc) or [choose where outputs go](remote_control.md) |

#### Automate actions and feedback

| What you can do | See an example | Learn how |
| --- | --- | --- |
| Trigger a command by speaking a phrase (experimental). | [Voice command editor](assets/voice-input-editor.png) | [Set up a microphone and push-to-talk](devices/voice_commands_user_guide.md#set-up-your-microphone-and-push-to-talk) |
| Play overlapping sound cues or speak a confirmation using text-to-speech. | [Sound editor](assets/play-sound-editor.png) and [speech controls](assets/play-sound-edge-tts.png) | [Try sound and speech examples](use_cases_and_solutions.md#play-sound-and-tts-examples) |
| Build a state machine that changes how controls behave as you switch tasks. | [State editor](assets/state_device_editor_normal.png) | [Run actions when a state changes](devices/state_device_user_guide.md#run-actions-when-a-state-changes) and [try the state examples](use_cases_and_solutions.md#state-device-examples) |
| Run an action only when a hardware input or saved state meets a condition. | [Conditions tab](assets/condition_tab.png) | [Combine conditions](conditions_user_guide.md#combine-conditions) or [test a state](devices/state_device_user_guide.md#use-a-state-as-a-condition) |
| Set initial axis and button values or send keystrokes when a profile starts, stops or changes mode. | [Profile and mode events](assets/profile-mode-events-dark.png) | [Set startup values and actions](profile_startup_user_guide.md) |

#### Build overlays and cockpit panels

[Import a panel package](obs_overlay.md#share-an-overlay-package) to explore its layout in GEX. The simulator demos below include setup steps for their controls and live readings.

| What you can do | Preview | Panel or guide |
| --- | --- | --- |
| Show live inputs over a game, in a training session or on an OBS stream. | [In-game overlay](assets/gremlinex-overlays.png) | [Open the overlay designer](obs_overlay.md#open-the-designer) and [browse the widget gallery](overlay_widget_showcase.md) |
| Design gauges with custom artwork, tick marks and needles driven by live inputs. | [Dual-tank fuel gauge](assets/gauge-dual-tank-fuel.png) | [Build the fuel gauge](use_cases_and_solutions.md#dual-tank-aviation-fuel-gauge) with [Gauge Designer](gauge_designer_user_guide.md) or [download the Hardware Monitor panel](https://raw.githubusercontent.com/muchimi/JoystickGremlinEx/develop/examples/hardware%20monitor/Hardware%20Monitor.gexoverlay) |
| Use a phone, tablet or touchscreen as a control panel over your local network. | [Touchscreen button panel](assets/loopback-demo-button-panel.png) | [Open a panel on your device](use_cases_and_solutions.md#open-a-web-panel-on-a-phone-or-tablet) or [download Button Panel](https://raw.githubusercontent.com/muchimi/JoystickGremlinEx/develop/examples/Button%20Panel.gexoverlay) |
| Connect a Stream Deck or other control surface through Bitfocus Companion and OSC. | [Landing gear button states](assets/bitfocus-gear-states.png) | [Connect Companion](devices/bitfocus_companion_setup_guide.md) and [map a landing gear button](use_cases_and_solutions.md#map-a-stream-deck-gear-button) |
| Send cockpit commands and display live telemetry through simulator APIs and plugins. | [A320 gear and lights](assets/a320-gear-and-exterior-lights.png) and [Star Citizen Flight Operations](assets/sc_flight_operations.png) | [Connect MSFS with SimConnect](devices/msfs_simconnect_user_guide.md), [try the A320 panel](use_cases_and_solutions.md#a320-gear-and-exterior-lights-demo) or [open the Star Citizen cockpit](use_cases_and_solutions.md#star-citizen-cockpit-examples) |

### Getting started

Browse [Use Cases and Solutions](use_cases_and_solutions.md) to map a controller or keyboard, record a macro, or set up a Web panel.


### Requirements

- Windows 11 x64
- GEX includes all necessary dependencies except for optional components like vJoy and VIGEM.
- Python 3.14 and any redistributable libraries are included in the base package and do not need to be installed. Some optional modules may download automatically if not installed from their respective open source projects.
- The unpacked application takes about 1.4 GB of disk space. Allow additional space for downloaded [voice recognition models](devices/voice_commands_user_guide.md#set-up-your-microphone-and-push-to-talk) and optional components. 16 GB of RAM.
- A multi-core processor is highly recommended with four or more cores as GEX is heavily threaded.

### Supported protocols

- OSC (Open Sound Control) protocol devices
- MIDI protocol for older MIDI controllers (local or networked via MIDI/OX)
- UDP (binary data exchange for local network communication)


### Recommended setup

- one or more USB connected hardware joystick / panel / throttle that looks to Windows as an HID game controller
- GEX Brige devices (as of m77)
- (prior to m77) - vJOY devices configured (two or three recommended as most titles recognize the first three joysticks - this gives you more axes, hats and buttons you can program).

### Example of hardware tested with GEX

- Raberry Pi custom HID controller
- Derek Spears Design hardware panels (racing)
- Wooting HE/HE2 keyboard (in joystick and regular modes)
- Steelseries, HyperX and Logitech keyboards
- Azeron
- Octavi IFR1
- Touch/OSC by Hexler (payware)
- OSC/Pilot (payware)
- Open Stage Control OSC surface (open source)
- Arturia and Korg-mini MIDI controllers
- Corsair Elgato StreamDeck and LoupeDeck (various models - button, encoder/touch fader modes, one and two way communication)
- Logitech and Razor gaming mouse
- Thrusmaster, Virpil, VPC, MFG, Logitech and Honeycomb controllers (throttles, pedals, panels, joysticks, yokes) - should work with Moza and WingWing as well
- Rotary USB encoders (keyboard output)
- OBS (Open Broadcaster Software) for streaming with the GEX overlay module
- Windows touch screen functionality via Open Stage Control (network device) for glass surface game control
- HID Maestro and vJoy/VIGEM virtual devices.

### Example of tested applications with GEX

- Cloud Imperium Games - Star Citizen
- Eagle Dynamics DCS - Digital Combat Simulator
- Microsoft Flight Simulator 2024 (direct via API)
- Egosoft X4 Foundations
- Blender 3D
- OBS (Open Broadcaster Software)


## What's new in m77?

GEX m77 is the current iteration of GremlinEx in testing/development and incorporates:

- Python 3.14.x support (without JIT compiler support as JIT is, for the moment, incompatible with QT)
- Bridge component that eliminates the need for vJoy (and VIGEM).  The bridge runs as a service and embeds all virtual device functionality for GEX, and is managed from within GEX.
- bug fixes from m76
- feature polish from m76 and a more consistent user interface
- new overlay module for dynamic graphical widgets used as an overlay to a game screen
- new Streamdeck bridge module (allows communication without Bitfocus or OSC)
- new web module (allows interaction with GEX from any networked web browser such as a phone or tablet)
- new audio engine with concurrent audio stream playback, fade in/out processing, pitch correct playback speed controls, volume controls
- new AI text to speech for high quality TTS audio cues (up to 300 voices) (runs once to generate, caches generated audio files locally)
- new voice recognition module (GEX will listen to voice commands and trigger actions) based on OpenAI's open source Whisper (runs local)
- new state behaviors, including exclusive mode, grouping and attribute based triggering in map to state action
- new PID (setpoint) controller mode for stepped axis (button to axis or encoder) - allows for dynamic time and deviation based response curve to smooth axis output to a specific value
- new rotary encoder input support with acceleration support (these devices pulse in one direction or the other for axis output)
- updated user interface and streamlined look and feel
- EMA (exponential moving average) filter for chatty or noisy axis input filtering (this is aimed at older potentiometer based controllers or very chatty devices like Wooting or Azeron that spam the axis input queues)
- more polished and responsive user interface with numerous improvements to memory management and workarounds for native issues between QT and Python
- new custom color theme in addition to the existing dark/light modes
- reworked sequence container for advanced macro-type functionality
- reworked legacy macro execution engine to reduce latency
- improved performance of input viewer repeaters
- optimized custom UI components
- reworked condition shortcut branching in the execution engine to increase performance and eliminate redundant evaluations
- optimized API flows to reduce overhead and further reduce TTO (time to output) on processed triggers
- reworked DINPUT input queues and event distribution, more use of direct callbacks and teardowns to optimize response time and reduce Python overhead/leverage caching (prior event handling model could choke on heavy inputs).
- focus on quality of life improvements with container/action and input manipulation in particular
- [remote control setup guide](remote_control.md).


## How can I support the project?

The project is a labor of love and started as "I really want to be able to do [missing feature here] and can't find a way to do this".  The project has evolved in the last few years to take significant time and resources to support and develop.

Please consider supporting the project by making a secure donation, either one time or recurring, via the sponsor link on [the home project on Github](https://github.com/muchimi/JoystickGremlinEx).

This project is open source.  It has as of this writing, more than 133,000 of lines of code (almost 200,000 if you include comments) - it is a large project.  Donations help with the purchase of hardware, maintaining computing resources for testing and development platform purposes.  Donations make more time available to research, develop features and support the project on an on-going basis.  Thanks to your help, the project has already seen hundreds of updates, many of them daily.  It has seen the implementation of nearly all requested features, many of which are not available in other similar tools.  It has a [rich set of features](overview.md#key-features-what-can-gremlinex-do), many of them not found in payware tools.   It is your support and shared passion for this hobby that makes GremlinEx, and its continuing support, possible.

Thank you for considering supporting the project if you have not already, and thank you to those of you who have already supported.

Every bit helps!

## Project Home on Github

The project's [home is on GitHub](https://github.com/muchimi/JoystickGremlinEx) from where you can download the latest releases and view patch notes.

## Support and chat

The project has a dedicated [Discord server](https://discord.com/channels/1279461873317707827) where you can lookup solutions to typical mapping questions, view how-to guides and setup screenshots, ask questions and report any issues.  You can also report issues on GitHub if you wish.  The preferred issue reporting should be placed in the [Discord Testing And bug Discussion channel](https://discord.com/channels/1279461873317707827/1341211588404842547).  General binding questions can be asked in the [Discord Binding Discussions Channel](https://discord.com/channels/1279461873317707827/1342271810338553896).  Please note the general channel is not frequently monitored due to bot traffic.

## General Architecture

Follow the arrows from left to right to see how GremlinEx m77 processes local and network inputs. The active profile uses modes, states and conditions to decide which actions run. One control can trigger several actions, several controls can share an output, and a condition can suppress an action entirely.

![GremlinEx m77 architecture showing input sources, profile processing, virtual drivers, target applications, overlays, interactive web panels and Bitfocus feedback](assets/gremlinex-architecture.png)

[Open the full-size image](assets/gremlinex-architecture.png)

[Follow a shortcut through a user plugin](plugins/architecture.md) to see how GEX routes one axis value to a virtual gamepad and live displays.

See how [states and conditions](devices/state_device_user_guide.md#how-states-and-conditions-work-together) control when an action runs, then compare [linear and momentary inputs in Virtual Remap](actions/map_to_virtual_user_guide.md#how-virtual-remap-routes-an-input).

GEX Bridge provides virtual controller, keyboard and mouse input to games and simulators. HidHide controls which applications can see the physical controllers. Overlays display information on top of the game window. Web panels show live data and send controls back to GremlinEx from any browser-enabled device. Bitfocus Companion sends feedback to Stream Deck and other supported devices.

[See how an on-screen overlay works](obs_overlay.md#how-an-overlay-appears-over-a-game) and [set up a HUD over your game](obs_overlay.md#on-screen-hud).

[See the Web panel architecture and example index](web_overlay_user_guide.md#how-web-panels-connect) to connect a phone, iPad, Android tablet or touchscreen computer and follow a command from the browser to the simulator and back.

Compare the [Bitfocus Companion diagram](streamdeck.md#bitfocus-companion-recommended) (recommended for Stream Deck, Loupedeck and other supported panels) with the [direct GEX Stream Deck bridge diagram](streamdeck.md#direct-gex-stream-deck-bridge).

## Differences with Joystick Gremlin

GremlinEx started as a fork of the excellent Joystick Gremlin by Lionel Ott years ago.  The initial goal of was to port that code to 64 bit and a more recent version of Python.  This quickly grew into updating underlying libraries including QT and others, and resolving incompatibilities.  Then came new actions and containers, a completely new execution engine and underlying data structures, etc...

Fast forward to today: GremlinEx (GEX) at this point is not Joystick Gremlin **nor a new version of Joystick Gremlin**.  Very little remains from the original fork except for the concept.  GEX has been re-architected, redesigned, and is well over 90% new / replacement code.  The code that remains is mostly for compatibility with older profiles.  GEX offers a new UI experience, while keeping with the spirit of the original.

Efforts were made to retain the ability to load older profiles, provided the containers and actions still exist and can be converted.  However in many cases, the new features suplant these older constructs and remapping needs to occur to leverage GEX's features.  For example, you would not use merge axis or separate curve actions anymore, you'd find all of this directly baked in the [Virtual Remap action](actions/map_to_virtual_user_guide.md).  You would not use axis to buttons, you'd use the new [gated axis action](actions/gated_axis_user_guide.md).

Available reworked and new [containers are listed here](containers.md#containers) and available mapping [actions are found here](actions.md#actions).

GremlinEx is squarely focused on runtime performance, and low latency.

GEX has a state machine that largely replaces modes and the need for conditions, using a state machine profile design instead.

GEX is heavily networked: it supports remote control of multiple clients and can listen to protocols like OSC.  It supports network protocols to accept inputs from other devices on the network, and send data to other devices on the network for two-way communication/updates.

GremlinEx even has a KVM (keyboard video mouse) mode to take over a remote GEX client for game control purposes as if the controls were connected locally to the remote machine.

While most Joystick Gremlin profiles should load as-is, some may not depending on the version of the profile and features used, especially if the features were deprecated in GremlinEx and replaced.  This said, simpler profiles `should` work `as-is`.  A lot of care was applied to ensuring older profiles can load "as is" with the necessary conversions happening automatically - however this only goes so far.

Also note that once a profile has been touched by GremlinEx, it may not work at all with any other prior version, including Joystick Gremlin because of changes to the profile file.

GremlinEx also has several UI (user interface) enhancements aimed at improving the understanding of "what is my hardware doing now", for example, visual repeaters on buttons and axes, and automatic input switching for that time when you don't remember what button is what and you need to go to that input fast.

GremlinEx lets you re-order your devices internally so the ones most often used can show up first in the user interface.

GremlinEx is Windows theme aware and supports a modern UI.

GEX has a new sound processing engine, and features to play back audio at different speeds while maintaining the pitch, and supports overlays and voice recognition to name a few.

[Write a custom GEX plugin](plugins/writing_a_plugin.md) to add a settings panel and a device tab with mappable buttons and axes. The downloadable Step Dial example works with two keyboard keys.

### Test versions

GremlinEx uses an open development philosphy.  As such, test releases are frequently available that introduce not only fixes but desired features as well.  Some of the versions are more robust than others, however test versions are more likely to have issues, especially with new features.

To this end, GremlinEx offers in the configuration an option to "Version" profile folders so that configurations and profiles are safe from mishaps, such as a new profile version making it incompatible with a prior version of GremlinEx.

It is a best practice regardless ot make a copy of the data folder (default is %USERPROFILE%\Joystick Gremlin Ex) to safeguard any files and configurations, just in case.

### Required additional tools

Please see the [resources section](resources.md) for a list of required and optional tools.

### Optional WASM module

Use the built-in SimConnect connection for standard MSFS events and simulator variables. Install the optional GremlinEx WASM module into the MSFS Community folder for calculator expressions and the associated custom simulator variables. [Microsoft Flight Simulator SimConnect User Guide](devices/msfs_simconnect_user_guide.md)

### Running from source

While GremlinEx releases are provided as self-contained Python packages, you can run GremlinEx directly from source code, especially if you would like to contribute or just see how GremlinEx does what it does.  The recommended environment is [Visual Studio Code](https://code.visualstudio.com/).  When running in this mode, it is up to you to setup the environment and pre-requisites manually.  The GremlinEx project on GitHub includes a Python requirements file listing dependencies.  This is an advanced topic and requires a strong familiarity with Python development, working with Python and Python libraries, installing and configuring these environments, interfacing with C++, using the QT graphical environment, and working with low level hardware and network protocols. Also of note is the dependencies will vary with new releases as the project matures.

### OSC configuration

OSC (Open Sound Control) is a very important feature support in GremlinEx that allows it to communicate hardware panels like Elgato Streamdeck via [Bitfocus Companion](https://bitfocus.io/companion).  The feature also provides support for glass surfaces (touch screens) via tools like [Open Stage Control](https://openstagecontrol.ammd.net/).  While supported in the box, it does require some ports to be specified.

For Elgato Stream Deck specifically, GremlinEx also supports a direct [Stream Deck plugin bridge](streamdeck.md#direct-gex-stream-deck-bridge) that keeps Stream Deck software running (no Companion required for those keys).

Joystick axes and buttons can be drawn on a chromakey window for OBS, or as an on-screen HUD, without Touch OSC. See the [overlay](obs_overlay.md) guide.

Please see the [OSC configuration section](usage.md#osc-device-open-sound-control) for OSC specific setup to enable this feature.

### Virus False positives

Unfortunately, some older anti-virus and anti-malware programs may flag GremlinEx (and any Python packaged applications) incorrectly, known as a false-positive.  See more on the topic and options in [this section of the documentation](usage.md#antivirus-false-positives).  It should be noted that most malware and anti-virus tools correctly handle the false-positive.

## Running GremlinEx for the first time

The first time you run GremlinEx, as it is written (mostly) in Python, the Python environment will most likely be running first a first run optimization and cache creation process.  This happens for every new version of GremlinEx, but only the first time a module is used/loaded.  This process is automatic and part of the normal Python environment.  You may thus experience an increase in load times and decrease in performance when first running a new version, especially at design time.  This however should not persist on a restart once the caches are created and the optimization done by the Python environment has completed.  This is less noticeable on systems with very fast storage solutions as Python creates a number of files during this process, however it can still be noticeable.

It is thus recommended to run the software once, and then restart.

## UAC (user access control)

Windows UAC may prevent GremlinEx from starting with Windows (if the option is selected) unless the process is given higher permissions.  Typically this will manifest itself as a load error, DLL not found error or some other I/O error, even if the program runs fine when started normally.  This is not a GremlinEx issue but a UAC security issue.

## Resources and help

![Discord Icon](assets/discord_small.png)&nbsp;Please join our  [GremlinEx Discord](https://discord.gg/pNadcReth9) server!

## History

GremlinEx is based on a fork from the 2019 [Joystick Gremlin by Whitemagic](https://whitemagic.github.io/JoystickGremlin/).  GremlinEx builds on that excellent software and its concepts, and incorporates notable modifications and enhancements:

- x64 bit support and current Python environments/libraries
- remote control of GremlinEx instances
- Built-in state machine with user defined states, including support for boolean state expressions and state triggered mappings
- Built-in support for the [OSC](https://en.wikipedia.org/wiki/Open_Sound_Control) protocol and [MIDI](https://en.wikipedia.org/wiki/MIDI) devices.
- Streamdeck, Loupedeck and other panel two way control.  To simplify and greatly enhance capabilities, highly recommended via [Bitfocus Companion](https://bitfocus.io/companion)) to simplify the setup with GremlinEx
- Support for custom glass surface controller support (touch screen use-case)
- Built in-support for Microsoft Flight Simulator 2020 and 2024 control via the SimConnect SDK including a custom WASM module for calculator expressions and access to custom sim variables
- Advanced containers and actions included.
- High performance runtime execution graph engine (starting with m73)
- Advanced latched keyboard and mouse inputs
- Support for extended keys including F13 to F24 and media keys
- Selectable voice and playback speed for text to speech prompts
- Modern user interface with dark UI theme support
- [Overlay designer](obs_overlay.md) for chromakey or on-screen joystick visualization without Touch OSC
- Elimination of vJoy/VIGEM requirement through the GEX Bridge module that duplicates the functionality and manages all virtual devices from within GEX.

GremlinEx is in active development and thus may include bugs and issues refered to as dragons.  Rather than releasing new features and fixes sporadically, I have adopted an open development model where pre-releases are posted to the dev branch for you to use as the features and fixes are implemented.  Some are more bleeding edge than others.

I am a firm believer that open development outweighs the drawbacks, it encourages feedback and input and participation from the community. I appreciate the patience as not everything will work in every pre-release patch as expected, that is part of the process.

Thank you for looking at GremlinEx.
