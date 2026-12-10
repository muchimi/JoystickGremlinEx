# Resources

GremlinEx includes all dependencies in the release.  There are however some companion applications that are highly recommended for full functionality:

## Drivers and companion modules { #required-modules }

### GEX Bridge module (m77+)

The GEX bridge module replaces the vJoy and VIGEM virtual drivers for joysticks and gamepads.

The bridge module runs as a service and is optionally installed when you install GEX.

The module lets you directly manage virtual devices from within the GEX application.  There is a migration path provided for older vJoy devices, including an automatic failover mode, or a migration of device outputs that the GEX device remapper.

It is recommended that new profiles use the bridge module as it avoids using deprecated driver libraries, simplifies the installation and unlike the older virtual drivers, support the full capabilities of DINPUT and XINPUT for game and application support.

The bridge module is written in C# and is available from [https://github.com/muchimi/GEXMaestroBridgeService](https://github.com/muchimi/GEXMaestroBridgeService).

Installation of the bridge is compatible with vJoy however vJoy devices should be disabled to avoid conflicts.

### VJOY (legacy)

VJOY is no longer a requirement and is only for compatiblity with older profiles not converted to the virtual devices included with the GEG Bridge as of m77.

VJOY is an open source virtual joystick driver used by GremlinEx as output.  VJOY can be installed from: [https://github.com/jshafer817/vJoy/releases](https://github.com/jshafer817/vJoy/releases)

Version recommended: 2.1.9.1 for Windows 10/11 x64.

Other versions may work, however the DLLs must match as the DLL included in GremlinEx is only for 2.1.9.1.

### HIDHide

HidHide controls which applications can see your physical controllers. Use it if a game detects both the physical device and a Maestro or vJoy virtual controller. Allow GremlinEx to see the physical device, then bind the game to the virtual controller. Setup offers HidHide as an optional download. [Virtual controller troubleshooting](usage.md#troubleshooting)

HIDHide and documentation is available here: [https://github.com/nefarius/HidHide](https://github.com/nefarius/HidHide)

Version recommended: 1.5.230.0 or later.

### GremlinEX WASM (MSFS) module

This module is included in the GremlinEx release.

This C++ module is part of GremlinEx and is necessary for GremlinEx to be able to access internal simulator variables and run SimConnect "expressions" not otherwise exposed via the SimConnect SDK.   This module is written in C++ and included with GremlinEx relases as a zip file.

GremlinEx Setup looks for Microsoft Store and Steam Community folders for Microsoft Flight Simulator 2020 and 2024 and offers to install the WASM package when it finds one. [SimConnect setup and troubleshooting](actions/simconnect_configuration_user_guide.md) · [Install WASM and use calculator expressions](actions/map_to_simconnect_user_guide.md#install-the-wasm-bridge-for-calculator-code)

The project source code can be found here:

[https://github.com/muchimi/JoystickGremlinBridge](https://github.com/muchimi/JoystickGremlinBridge)

The release is also included in the GremlinEx repository:

[https://github.com/muchimi/JoystickGremlinEx/releases/tag/msfs_wasm](https://github.com/muchimi/JoystickGremlinEx/releases/tag/msfs_wasm)

### GremlinEx DINPUT/XINPUT module

This module is a depency of GremlinEx and included in the GremlinEx releases and interfaces GEX with the Microsoft DINPUT and XINPUT joystick and gamepad interfaces.

The project source code is located here:

[https://github.com/muchimi/dinput](https://github.com/muchimi/dinput)




## Recommended Tools

These companion tools are recommended to work alongside GremlinEx.

### BitFocus Companion

Bitfocus Companion is a panel integrator able to manage from a single environment a number of hardware control panels such as Elgato, LoupeDeck, Razer and other hardware control surfaces.  A key feature of Companion is that it works with the OSC protocol, thus enables two-way communications between hardware panels and GremlinEx.

With BitFocus Companion it becomes easy to press a button on a Streamdeck, rotate a knob on a LoupeDeck and have GremlinEx translate these inputs to games.

While the setup and usage of Companion is beyond the scope of this document, there are some simple setup steps outlined with screenshots in the [GremlinEx discord channel](https://discord.com/channels/1279461873317707827/1292975259003256935) on how to set it up to work with GremlinEx.

[Bitfocus Companion](https://bitfocus.io/companion)

### Glass Surface control tools

GremlinEx includes an interactive Web panel designer for browser-based touchscreens. External tools such as Open Stage Control and TouchOSC can also exchange data with GremlinEx over OSC. [Create a Web panel](web_overlay_user_guide.md#create-and-open-a-web-page) · [Try the bundled panel demo](use_cases_and_solutions.md#loopback-demo-profile) · [OSC setup](usage.md#osc-device-open-sound-control)

#### Open Stage Control

Open Stage Control is an open source glass surface programming tool that lets you place graphics and widgets on a screen that will send OSC messages to GremlinEx, for a "GameGlass" type experience.

[https://openstagecontrol.ammd.net/](https://openstagecontrol.ammd.net/)

#### Touch/OSC

Touch/OSC is an OSC/MIDI glass surface controller application (payware).  While Touch/OSC as of this writing does not support images, Touch/OSC supports sophisticated internal scripting for OSC and MIDI message handling which can be helpful in certain situations.  Touch/OSC is similar to OSC/Pilot.

[https://hexler.net/touchosc](https://hexler.net/touchosc)

#### OSC/Pilot

OSC/Pilot is an OSC/MIDI glass surface controller application (payware).  This application supports graphics and images but does not currently support internal scripting.   OSC/Pilot is similar to Touch/OSC.

[https://oscpilot.com/](https://oscpilot.com/)

#### MIDI over the network

RTP-MIDI is a MIDI virtual driver (freeware) that lets you network MIDI data over the network.  Useful to accept input from a MIDI device hooked up to a machine on the network back into GremlinEx.

[rtpMidi](https://www.tobias-erichsen.de/software/rtpmidi.html).

#### MIDI loop

 Another utility that is useful lets you define a loopback port on the local machine.  The MIDI device connected locally can send to that MIDI device, and GremlinEx can get MIDI input from it without connecting directly to each MIDI device.

 [loopMidi](https://www.tobias-erichsen.de/software/loopmidi.html).

#### PDF Visualization

To view PDF graph output, the recommended application is the open source Sumatra PDF viewer here: https://www.sumatrapdfreader.org/free-pdf-reader.

 This viewer will easily handle potentially large PDF files generated by the GremlinEx profile visualizer.

#### VJOY Monitor

While GremlinEx includes a built-in input viewer, VJOY device buttons, axes and hats can also be seen real-time by the VJOY Monitor tool.  VJOY Monitor is one of the tools included with the VJOY software.

#### Thrustmaster Event Viewer

One of the tools included with the Thrustmaster TARGET software is an mouse/keyboard event viewer.  You do not need a TM product to download and use TARGET.  It comes as part of the tools for TM programming - it is very lightweight and helpful to visualize mouse clicks and keystroke make (press) and breaks (releases) and timeing between them.  The TARGET software can be downloaded https://www.thrustmaster.com/en-us/news/t-a-r-g-e-t-advanced-programming-software/.

