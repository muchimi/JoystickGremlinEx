# GremlinEx (GEX) Concepts and Glossary of Terms

GEX is a hardware and software integration tool that specializes in mapping one input, transforming it, and creating an output sent to a target application (or a remote network client).

## Inputs

### Physical inputs

Physical inputs come from controllers attached to your computer like a mouse, keyboard, joystick, or gamepad.  It can come from devices recognized by Windows as XINPUT or DINPUT.  GEX also has specialized support for some hardware devices like a Streamdeck or an Octavi IFR1 device or MIDI.

### Software inputs

Software inputs come from the network and software drivers.  Examples include input from OSC (Open Sound Control), the GEX loopback device (a virtual input), other virtual inputs including GEX Bridge (Maestro) devices, GEX States or Voice devices.

As of GEX m77, inputs also come from touch screens on web pages (custom designed graphical web panel overlays).  GEX lets you design web pages that you can interact with from any device with a web browser such as a phone, iPad or tablet or other computer, and supports touch-screen or mouse interactions with these glass surfaces.

## Outputs

GEX programs virtual joysticks and gamepads through the GEX Bridge (Maestro) service that implements both joysticks (up to 256) and gamepads (up to 4).  The limits are specification and API imposed.  GEX can also write to legacy devices such as vJoy joysticks and VIGEM gamepads.  These are called legacy because both vJoy and VIGEM are no longer in active development nor active support, which has caused problems with operating system support, security updates and patches.

An output can be:

1. One or more keystrokes
2. A joystick or gamepad axis, button or hat output (change)
3. Setting a GEX state
4. Sending a control command, such as, route the output to this network client or all network clients, or just the local machine, or both.
5. Sending an OSC command to the network that OSC devices on the network can respond to.
6. Playing an audio file (fixed or random)
7. A sequence of outputs (using a macro or sequence container)
8. Selecting a new web panel

### Output sub-categories

#### Pulse

An output can be pulsed, meaning it will be pressed, wait for a fixed (or random) delay in milliseconds, and released.

#### Repeat

The output will be repeated at a specific or random interval.

#### Hold

The output will be held pressed while the input is pressed.  This synchronizes the input state with the output state.

## Mappings

GEX uses a mapping to map an input to an output.  Examples of mappings:

Map an axis from a physical joystick to a virtual one.

Map an axis from a physical joystick to a virtual button or buttons.

Map a button to a sequence of keystrokes and mouse clicks or mouse wheel motion (single or macro/sequence).

Map a gamepad button to an axis or another button.

Convert a joystick to a gamepad.

Convert a gamepad to a joystick.

Map a keyboard key sequence to a button.

Map a voice command to a button.

Map an OSC message to a button or an axis.

Drag your finger on a slider on a web page and map it to an axis or a button.

## Modes

GEX has the concept of profile modes.  A mode exists inside a profile, and each mode has its own set of mappings.  Modes can have parents, and in this case, any mapping of the parent not changed by a child will use the parent's mapping.  All profiles have a **default** mode, and a special mode called the **master** mode.  The default mode is where all mappings are when you create a new profile with no modes.  The master mode is a special mode that is always active, and it is used for certain features like **states**.

## Containers

Containers group one or more mapping actions.  Containers change how actions are executed.  For example, the sequence container executes mappings like a macro.  The tempo containers use time to distinguish between single, double click and a short click vs a long click.  There are different container types in GEX, the simplest container is the **basic container**.

## Actions

Actions are responsible for the actual conversion of an input and generate the output.  The most common actions in GEX will be **Virtual Remap** which lets you take an input and generate a virtual axis, button or hat click, **Map to Keyboard/Ex** which lets you output keystrokes and mouse button/wheel actions, and **Play Sound**, which plays audio or converts text to speech using AI.

GEX has many different actions for different use-cases.

Some actions can contain containers themselves, such as **Gated Axis**, which lets you split up an axis and trigger outputs when the axis passes along specific points, enters or exits a range, and can also issue different outputs based on the direction of travel.

## Run mode

GEX can be in design mode or runtime (execution) mode.  Mappings are created and edited in design mode, which is the default startup mode.  When you run a profile, GEX compiles your profile and enters the execution mode where it starts listening for inputs and routing them to the logic defined by the profile.  To generate output, the profile must be in run mode.

## Triggers

A trigger is an input change, or something that happens when a logic gate is triggered.   Example of triggers are when you press a button on the joystick, or release that button.  A trigger occurs when you press a key, or release it, or move an axis.  A trigger also happens in **gated axis** for example when you pass a specific axis value, and it can be directional.  A trigger also happens when a commmand is received via OSC, MIDI, or from a recognized voice input.

Triggers are thus not necessarily just inputs, they are also used to characterize a change in output.

## Conditions

Containers and actions can have conditions. Conditions define the logical tests at runtime that determine if the container or action should be executed.  There are multiple condition types, and these are evaluated at runtime to see if an input mapping should be processed or not.  For example, you may want to map button 1 on your joystick to the virtual button 1 joystick, but only if you also hold the spacebar, or if button 2 is released but button 3 is pressed, and if a particular module is activated.

## States

GEX implements a full state machine.  You define the states and what they do.  A state can be seen as a logical gate which is either true/on or false/off.  A state machine can be designed because one state can also be defined as a calculated boolean expression of other states, and conditions can check if a state is on or off.  Actions can change the value of a state so you can set a state, or clear a state, toggle it or even pulse it.  States can trigger containers/actions when they change values.  These features allow you to implement a full state machine in GEX to drive profile execution.

## Loopback

GEX implements a special virtual joystick device that only exists within GEX called the loopback device.  You can use the Loopback device for output and input, and the reason it's called loopback is each output can re-trigger an input in the profile causing a loop.  This can of course be dangerous as you would not want to create a logic loop wherein you press a button on the loopback device, and have a mapping that sets the same button as that button input.  Loopback provides a way to have axis, button and hat information changed by actions in the profile, and then use that change to trigger other mappings.

## Latched sequences

GEX tracks keyboard and mouse buttons as either pressed or released.  GEX can group these inputs together called a latched sequence.   This enables GEX to trigger a mapping when disparate keys are pressed together in unuusal patterns beyond the normal shift, control and alt keys.  You can trigger a mapping if all the keys in the latch are pressed together, for example "A" and "K", or "F1" and "Spacebar", or "Left Control" and "Right Control".

## Latched inputs

Some actions use the term latched input, for example, **virtual remap** in encoder mode.  An encoder is a physical or virtual input with two input triggers.  One is usually clockwise or up, the other is counterclockwise or down.  To make things simpler, GEX lets you attach a secondary input to the primary (mapped) input as the second input.  You'll find this in a number of different actions that are directional.

Just because the secondary input is referenced in a mapping that uses latched inputs does not prevent you from mapping that secondary input.  This can be used for interesting logic patterns.

## Plugins and API

GEX lets you write custom modules that "plug in" the GEX ecosystem.  GEX supports both the legacy decorator method from Joystick Gremlin V13, adds new decorators, but more importantly defines an API and base classes that can be directly used by a plugin to write custom behaviors very easily in Python.   The internals of how to wire things up do not need to be known or understood, the API is meant to be used like implementing an interface in C++ (Python does not have interfaces).  GEX includes a demo plugin that does screen captures as an example of how to write a custom plugin.

Custom plugins let you define inputs and outputs and GEX will call the relevant methods in your plugin, and the plugin device in GEX lets you add these custom modules to a profile, and attach inputs and containers and actions to your custom plugin that way.

GEX also lets you write custom containers and actions, or devices, although those are a bit more complicated because these do require a good understanding of GEX internals and the "wiring".  As such, it is more of an advanced topic.

## Axis Curves

GEX lets you apply curves to axes.  This can be an input curve (applied to the input) or an output curve (applied to an axis output).  GEX supports different types of curves, and you can edit curves and save them as presets.

## Axis calibration

Input axes can be calibrated and deadzones specified.  Calibration changes the input data by shifting the endpoints and optionally the center point of an axis.  Deadzones identify an area in the center where the input does not change.

## Device Filter and reordering

GEX can filter the visible device list to decluter the user interface.  The device filter lets you optionally hide devices you are not using for a specific profile, and the re-order lets you display orders based on your preference. Note that ordering devices does not change the order set by the operating system.  This said, GEX automatically manages the device order in Windows and displays the devices you have in the order you want.

## Input filter and input pagination

GEX can filter inputs on a specific device to reduce the number of entries that need to be displayed at a time.  This is because some devices, like Loopback, can have hundreds of inputs which, outside of making the user interface very slow, make it impractical to navigate.  Use the input filter to show or hide inputs.

The pagination feature also helps manage the user interface's performance by only displaying a fixed number of filtered inputs at a time.

## Input Highlighting

GEX has the abilty to jump to an input automatically when it's pressed.  This is controlled in options and also via the quick access bar at the bottom right of the user interface.  This feature is helpful if you do not know what button is which on your controller, and want GEX to "jump" to it automatically so it's recommended you leave the buttons on.  Axis can be enabled as well, which will highlight the last detected axis movement.  You can also hold **Ctrl+Shft** if highlighting is enabled but axis highlighting is disabled to temporarily activate axis highlighting mode.   This may be the preferred way because some axes can be noisy and cause an inadvertent focus change when axis highlighting is turned on.

When you release a hat switch, the editor keeps the last direction selected by default. To jump to the [center button](../devices/joystick_gamepad_user_guide.md#map-individual-hat-positions), open **Global Options → User Interface → Highlight Options** and enable **Highlight currently triggered button** and **Highlight hat center on return**.

If automatic unhiding is enabled, highlighting a filtered input makes it visible.

## Input repeaters

GEX can display real-time axis, button, hat and OSC / MIDI data at design time.  A status repeater will be displayed when the input is pressed or the axis is moved if the feature is enabled (default).  These repeaters are disabled when the profile is running.

## Output repeaters

GEX can display projected output values in real-time for buttons or axes, states and keys.  The input viewer dialog is best suited for this at runtime.  Some actions like the **Virtual remap** action will display the axis data on the user interface so you can see the impact of a curve or merging computations for example.  Output repeaters outside of the input viewer window are disabled at runtime as well.  Those in the input viewer are always enabled if the repeater is selected.  Note that having too many of these visible can impact latency as cycles are used to update graphical elements in GEX.

## Threading

GEX is a heavy user of threads, or independent execution path on your computer.  Threads help reduce latency and leverage multiple cores on your system.  Threads are also used by the various GEX services, for the web service to OSC to MIDI and remote control, and the GEX Bridge module.

## Ports

GEX uses these default network ports when the corresponding features are enabled.

| Port | Protocol | Use | Needs firewall rule |
| --- | --- | --- | --- |
| 4242 | UDP | Default port for receiving head-tracking data from OpenTrack. | No |
| 6012 | UDP | Exchanges GEX Remote Control messages between PCs. | **Yes** - local network only. |
| 6013 | TCP | Serves Remote Control video from the client PC to the master. | No |
| 8000 | UDP | Receives OSC messages. | **Yes** - local network only. |
| 8001 | UDP | Sends OSC messages to this port on the receiving app by default. | No |
| 8010 | UDP | Sends commands to the Maestro OSC service. | No |
| 8011 | UDP | Receives replies from the Maestro OSC service. | No |
| 9100 | TCP | Serves Overlay/Web panels over HTTP. | **Yes** - local network only. |
| 9101 | TCP | Serves Overlay/Web updates over WebSocket when available. This port is one above the configured HTTP port. | No |

GEX also connects to these services on their default ports.

| Port | Protocol | Service |
| --- | --- | --- |
| 2942 | TCP | Star Citizen gRPC telemetry. |
| 8085 | TCP | Hardware monitor (LibreHardwareMonitor) sensor feed. |
| 9020 | TCP | Stream Deck bridge WebSocket. |

### Firewall rules

Your computer uses a software firewall for security that governs what is allowed to connect to your computer.  To this end, because GEX uses networking to communicate not only to other GEX instances but also all the services listed in the ports section, some inbound firewall rules must be setup to allow GEX to receive information.  GEX includes ways to configure these automatically either in the installer or in the options, and it depends on which services you would like to use.

If the firewall does not allow the inbound traffic to the **local network**, GEX will be unable to communicate with other instances, or serve the web panels to network devices.

### Security implications

You should never open firewall ports to clients outside of your network for GEX, such as, computers outside of your local home network.  GEX is meant to be used on the local network only, and will only communicate to local machines.
You do not need to configure outbound rules as by default, the computer is normally allowed to send data over these ports.  This said, this completely depends on the policies and rules defined on your particular system.  These fall outside the scope of GEX.