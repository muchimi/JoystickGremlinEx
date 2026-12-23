# General User Interface (UI)

![General layout](../assets/general_ui_layout.png)

1. Title bar showing loaded profile
2. GEX version number
3. GEX toolbar
4. Devices (this list may be filtered and may show disconnected devices) - there is one tab per device
5. Selected device input list.  Some devices pre-define their inputs, like joysticks.  Others require a manual definition, like keyboard, state, voice and OSC.
6. Input pagination list.  Some devices have a large number of inputs, and the paginator lets you cycle through all available inputs based on the active input filters for that device.
7. Status bar.  Shows various connectivity and status related information.
8. Mapping panel.  For each input selected, the mapping panel shows what is mapped to that input.  It contains one or more containers, and each container contains one or more actions.
9. Action/Condition panel.  Each action in a container will show its user interface and configurations options here.  There is the action definition, and there is also on the second tab the condition definition for the container/action.
10. Automatic highlighting toolbar.  This lets you quickly enable or disable device and input highlighting behavior.

## GEX Menu

### File

The **File** menu lets you create a new profile, load an existing profile from a new file or a recently used list, save the current profile, restart GEX, and exit.

### Actions

**Create 1:1 mapping..** brings up a dialog that lets you automatically create a basic mapping for an entire device.  The purpose of this is to map all the axes, hats and buttons of a physical device to a virtual device.

**Search Mappings** brings up the window that lets you search inputs or outputs, and quickly navigate to them in the UI.

**Reveal Profile in Explorer...** opens Windows File Explorer to the folder that contains the loaded profile.

**Open profile XML in Editor** Asks the operating system to load the current profile's XML data file into your default associated editor (Recommend Notepad++ or Visual Studio Code).

**Open GremlinEx Folder** Opens Windows File Explorer to the default user profile folder.

**Open Examples Folder** Opens Windows File Explorer to the folder where GEX installed its example profiles and plugins.

**Config Backup** Makes a copy of the current GEX configuration file.

**Config Restore** Restores the GEX configuration from the last **Config Backup**

## Tools

**Manage Modes** Brings up the profile's mode manager dialog to create and edit profile modes and set their hierarchy.

**Input Repeater** This is a specific mode that lets you repeat a pressed input in GEX without running the profile for the purpose of mapping to a game mapper.

**Device Information** Brings up the list of known devices and their IDs.  This lists all known devices to GEX, including hidden devices.

**Reload Devices** Forces GEX to refresh its list of devices.

**Display Options** Brings up the display options.

**Input Viewer** Brings up the input viewer window.  This window lets you view inputs in real time, and when the profile is active, the outputs and state changes as well.

**Overlay/Web Control** Brings up overlay anchoring options to manage game and OBS overlay positioning and options.

**Open Web page Index...** Opens the browser to the currently served GEX web panel pages (GEX Web services must be enabled).

**Profile Statistics...** Opens the profile statistics window. Click **Export Report...** and select **Unused inputs** to list controls with no mapping in any mode, grouped by device. This includes devices with no mappings at all. An input referenced only by a condition still appears. Virtual devices must be enabled as inputs. You can preview this section alone or combine it with the other sections, then export Markdown or PDF.

**Profile Visualization** Opens up the GEX visual profile structure window, which is a graphical representation of the profile.

**Remap Profile Device** Opens a dialog that lets you swap devices.  Use this used to remap containers and actions attached to a device that is no longer available or had a hardware ID change to a new device.  It is also used to convert from legacy vJoy mappings to the new Bridge virtual devices.

**Copy to device** Lets you copy mappings from one device to another.

**Clear Mappings** Removes mappings from a device.

**Maestro Devices** Lets you manage Bridge virtual joysticks and gamepads.

**HIDHide..** Lets you manage HID Hide device visibility and whitelisting of applications within GEX instead of using the HIDHide application.

**Remote Clients..** Opens the remote client options.

**Clear Managed Sound Files** Clears the local cache of generated audio files from a GEX Text to Speech (TTS) action. GEX caches all generated audio for performance once generated.  Using this option will force the sound engine to recreate all TTs audio files.

**Convert Legacy Actions** This will automatically convert older actions like Remap and Keyboard from Joystick Gremlin V13 and before to the new GEX actions like Virtual Remap and Map to Keyboard/Ex.  The functionality of the old action is carried over to the new actions.

**Convert Legacy TTS to Play Sound...**  This will automatically convert the legacy TTS actions to the new Play Sound TTS AI action to improve voice quality and performance.

**Options** opens the GEX options window. If you enable a module that requires a restart, closing Options offers to restart GEX now.

**Log display** Calls up the GEX system log into the default operating system text editor.

**SimConnect..."** Calls up the configuration dialog for the GEX Microsoft Flight Simulator module.

## Help

**Check for Updates** Checks for online updates
**About** Brings up the GEX information box