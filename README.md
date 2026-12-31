
# GremlinEx


GremlinEx (GEX) is a Windows joystick and HOTAS remapper for flight simulators, Star Citizen, and other games. Map a joystick, throttle, pedals, or gamepad to a virtual controller, keyboard shortcuts, or mouse actions. Build an interactive cockpit panel for a phone or tablet and use live game telemetry to drive gauges, indicators, or audio cues.

GEX also combines inputs across devices and computers. It accepts OSC (Open Sound Control), MIDI, keyboard, and mouse input alongside hardware controllers and sends output to games or other applications.

See the [feature overview](https://muchimi.github.io/JoystickGremlinEx/overview/#key-features-what-is-gremlinex), or browse [Use Cases and Solutions](https://muchimi.github.io/JoystickGremlinEx/use_cases_and_solutions/).

- [Map a joystick or HOTAS to a virtual joystick](https://muchimi.github.io/JoystickGremlinEx/use_cases_and_solutions/#map-a-joystick-or-hotas)
- [Migrate a vJoy profile to a Maestro virtual joystick](https://muchimi.github.io/JoystickGremlinEx/use_cases_and_solutions/#migrate-vjoy-to-maestro)
- [Open a flight sim button panel on a phone or tablet](https://muchimi.github.io/JoystickGremlinEx/use_cases_and_solutions/#open-a-web-panel-on-a-phone-or-tablet)
- [Use MSFS SimConnect and Star Citizen telemetry](https://muchimi.github.io/JoystickGremlinEx/telemetry_user_guide/)

The **Gauge Designer** builds custom dials and sliding-bar gauges for desktop overlays and Web panels. Start with a built-in instrument, add your own artwork, and bind each needle independently. [Gauge Designer User Guide](docs/gauge_designer_user_guide.md) · [Overlay Designer](docs/obs_overlay.md) · [Overlay Widget Showcase](docs/overlay_widget_showcase.md) · [Overlay/Web Backing Module API](docs/overlay_module_api.md)

As of m77T90, for virtual programmable joysticks and gamepads, GEX supports both vJoy/VIGEM and the newer HID Maestro virtual devices.  The support for HID Maestro is built-in the GEX Maestro Bridge service.  Note that you cannot have both vJoy/VIGEM and the bridge service running concurrently due to driver level conflicts external to GEX.

With OSC support, GremlinEx can receive input from custom designed glass (touch screen) surfaces, and supports two way communication to any device supported by BitFocus Companion such as the Elgato Streamdeck.  This communication is two-way so GremlinEx can also send data to a glass surface or an external hardware panel.

GremlinEx can be expanded using custom plugins written in Python.

GEX handles support simple profiles with one or two input controllers all the way up to custom simpits with multiple input controllers and types, complex logic and conditions and even a state machine.  


![gremlinex](gremlinex.png)
![gremlinex viewer](gremlinex_viewer.png)

# Documentation

The documentation for GremlinEx has recently moved to GitHub Pages:  [Documentation](https://muchimi.github.io/JoystickGremlinEx)

For command-line switches, see [Command-line options](command_line.md).

# Discord

Please visit the [Discord](https://discord.gg/pNadcReth9) server for discussion, tips and development information.

# Support and donations

GremlinEx is a passion project dedicated to solving complex controller mapping challenges across a wide range of hardware from different manufacturers. It also introduces powerful features that are unavailable in many other applications, including commercial alternatives.

Developing and maintaining GremlinEx requires a significant investment of time, research, and ongoing development. As gaming platforms, hardware, and software continue to evolve, GremlinEx is continually updated, modernized, and improved based on both emerging technologies and the invaluable feedback and ideas shared by its community.

If GremlinEx has been helpful to you, please consider supporting its continued development with a donation.

Every contribution, regardless of size, is sincerely appreciated. Your support helps sustain the countless hours spent developing, maintaining, and improving the project.

There are two ways you can safely and securely contribute to the project:

- via GitHub's sponsorship program.
- via a Paypal direct donation

The links are the top of this project page, or on the right side under sponsorships.

Again, thank you for your shared passion and for your generosity and support. It means a lot, and sponsors make a huge difference.

# Test versions

The most current test releases will contain the latest bug fixes, features and optimizations.  Not all test releases are stable which is why they are not in the release channel.  However, many are.  Please make a backup of your profiles and enable the versioning option to keep files separate by version just in case, but there is about a year's worth of key updates since the last official release all in the test channel including several stable versions.

The test versions are available here: https://github.com/muchimi/JoystickGremlinEx/releases/tag/test



# Change log

### (m77T144):

- New: Virtual Remap: **Axis to Hat** mode.  Meant for thumbstick to hat mapping, lets you take one axis (such as X), latch it to another axis (such as Y - does not have to be the same device).  Based on the position of the two axes output to a 4 way or 8 way hat (request #334). 

- Updated third party licensing terms.

### (m77T143):

- Fix: API (mouse): mouse controller stops after first frame on profile start.

- Fix: API (previous mode): prior mode gets overwritten with new mode so previous mode calls do not change modes.

- Fix: UI (system): update notifications goes to the log file only and not the main UI.  If a new version is available, a message box will pop up offering to upgrade.

- Fix: API (star citizen telemetry): button hold virtual telemetry and transition (state change) telemetry run on the same UI thread that could cause, on the inputs that do both a virtual hold and a change trigger, a potential deadlock circular wait on the UI thread.  Moved the updates to a worker thread.



### (m77T142):

- Change: UI (Bitfocus Editor): Polish. Add move, swap, copy and paste of buttons/knobs (manual and via drag/drop).  Add save to device, editing of panels not defined in the profile, highlight selected entry.  Simplified the UI.  More work on this is still needed - not where I want it to be yet but a step in that direction.

- Change: UI: GEX is more assertive on startup if the bridge is not detected to encourage a migration to the new higher performance/higher featured system and away from the legacy vJOY framework that is no longer actively supported.

- Change: API (HidHide): Modified the startup logic to check for the most common reason access to HidHide is denied which is because the HidHide UI is running and thus has exclusive access to the HidHide drivers.  GEX will also try to determine the cause and display instructions to fix if possible, as well as a retry option.

- Fix: UI: filter dialog desync with QT and should check if pagination is available first rather than assuming it is loaded/cached already.

- Fix: UI: Improve handling of HID Hide access denied error that cascades into downstream errors. 

- Fix: Web Panels: rework of header/footer to remove another source of duplicates until hard page reload when server disconnects with active clients and reconnects later.

### (m77T141A):

- Fix: API (legacy TTS) - exception if a voice is not found.  Note: legacy TTS has been deprecated and replaced with the new Play Sound action using AI sound generation for high quality and variety of voice generation.

### (m77T141):

- Change: UI (curve dialog): added ability to apply or cancel a curve change.

- Fix: UI (axis curves): fixed a regression issue with the new move horizontal option (issue #540).

- Fix: API (conditions): fixed missing extra_data parameter in BaseInputActionCondition constructor.

### (m77T140):

- Change: UI (axis curves): allow curve endpoints to move horizontally (issue #333).

- Fix: (web panels): resolve two causes of duplicated header and footer when the page detects a server disconnect due to async behavior and page rebuild/update order (javascript). 

- Fix: API: resolve a scope issue when Gated Axis and another action are added to the same input to ensure the execution engine keeps the scope of Gated Axis actions only to itself (issue #538).

- Fix: API: individual merge-axis inversion now applies to individual steps (issue #535)

- Fix: UI: workaround for dynamic container layout issue with QT (issue #393)

- Fix: UI: calibration editor - update calibration dialog (issue #286).

- Fix: UI: QT exception when widget cache is disabled in settings (note, caching is recommended however it can increase memory usage in larger profiles, while also greatly increasing UI responsiveness).  If you see sluggish UI performance, consider reducing the number of inputs visible on a page using the newer pagination controls and input filters to reduce the number of widgets the UI has to update which can be thousands without these filters in place.

- Fix: UI: Pass against QT axis, button or hat widgets that do not exist yet and can interrupt routing to a valid output.

- Fix: API (Virtual Remap): In some situations, scale_factor is not initialized properly causing an exception.

- Fix: API: detection of axis center through calibration when using stepped increments could cause centering/detection issues when step value was too large for the calibration window.

- Fix: API (optimization): do not process redundant axis writes if already at output limits.

- Fix: API (modes): resolve a potential inheritance cache desync at runtime that could cause a child mode to forget about its parent and not process inheritance branching correctly. (issue #413).

- Fix: TempoEx Container: resolve an issue with handling legacy virtual input buttons in some instances of the Loopback device, vJoy as input or bridge button input. (issue #408)

- Fix: Macro state actions preserve settings for older profiles. (issue #398).



### (m77T139)

- New: Profile merging (experimental). New menu option: **File/Merge...**   
 
Allows merging of an external profile to the existing profile.  The merge operation works on a per device, optionally per input and handles plugins and profile modes, and checks GEX module configurations.
 
Supports remapping devices and inputs that are missing and modes.  Supported merged behaviors include replace, add or skip.   
 
The logic will also offer to convert legacy mappings to new mappings if available and handle modes.
 
I've wanted this feature for a while now to solve QOL use-cases and also as a means to merge delivered features/examples into existing profiles to remove some of the guesswork and manual steps, especially for the less experienced profile designer still learning GEX.  The code structure now makes this possible.   
 
Example use-cases: 

1. Re-use mappings from another profile (while GEX now has a template catalog, it may be often easier to pull mappings from another profile).
2. Add pre-wired features from an external profile (such as, a GEX example profile) into an existing profile to instantly add that feature. 
3. Advanced remapping features from an old mapping to a new mapping instead of directly loading an older profile with missing devices and then doing a merge.  The difference is you can select via the UI what to merge or remap at the input/module level very selectively.

The user interface (UI) for this may require some polish as the option set is quite rich and needs to cover multiple scenarios so this is V1 - and it will require more polish for sure.  
  
As an example merge, you can merge the demo star citizen profile in plugins directly into your existing profile to setup the plugin and its panels.


- Change: Also experimental, smoothing of numeric repeaters on a web panel to smooth the display between two values to make the visual smoother.  This is enabled via the smoothing option on the widget.

- Change: documentation updates.  

- Fix: image (svg) load order for web panel widget can cause a path error due to the update starting before the images are loaded or the path derived.

 
### Bridge 0.1.13

- Fix: Resolves an issue with the HID descriptor for virtual joysticks with multiple hats that only exposed one hat that would cause Windows to route all hats to the same hat.  Up to four (4) hats are supported.

### (m77T138)

- Fix: Resolved an issue with a state causing a recursive error with the mapping toolbar when querying if the input is an axis when the input is a state.


### (m77T137C)

- Fix: missing add button on keyboard/mouse.
- Fix: guard against potential missing UI elements on deferred UI updates.


### (m77T137B)

- Change: Star Citizen Panels: ensure shields get individual face value and issue verbal warning using backing module when face drop below 25%.


### (m77T137A)

- Fix: UI (Keyboard/Mouse device): Fix a possible QT desync when deleting a keyboard/mouse input.

### (m77T137)
 
- New: GEX will now automatically breakdown hat inputs into individual hat positions that will show as separate inputs. Hats will thus have up to ten (10) inputs in the selectable device input list: the default multi-directional hat (as it was), plus nine  (9) new virtual button positions for each of the eight cardinal positions plus the center position.  These buttons do not exist on the device but GEX creates virtual entries for them automatically.

These inputs will make it easier to map hat positions and make hat inputs behave like newer devices that already break down these positions in firmware. This enables hat inputs to use normal containers and actions that work with momentary type inputs.  

The feature does not change existing behaviors with the single multi-directional hat input.

- Change: (star citizen telemetry): add a log option to the plugin to track inbound data for diagnostics purposes.  This log is also enabled when the input viewer telemetry is visible and enables pagination.  The name of the log is star_citizen_telemetry.log and is in the user data folder.  The log keeps two prior runs as a backup.  Warning: the files can get quite large and increase I/O significantly because the telemetry data sends a lot of data.

- Change: UI: polish on input friendly names and ability to sort by friendly name which can assist with grouping inputs that should be together, such as, dual or triple trigger buttons.  Because GEX does not know how various manufacturers group or name these buttons and there is no standard to go against, it is left to the profile friendly name to do this in a way they are grouped together by their friendly name when sorted by friendly name.

- Fix: Tempo Container: corrected behavior with hat inputs. 

- Fix: TempoEx Container: corrected behavior with hat inputs. 

- Fix: Web Panels: javascript refresh on reconnect could still leave duplicate header/footer.  Add additional status report for disconnected server, stalled telemetry data, game disconnections to help diagnose what could cause a lack of updates.

- Fix: additional code PEP best practice conformance pass
 
 

### (m77T136)

- Change: Profile Statistics report: added an option to include defined inputs that are unmapped in any mode.  The report provides tabular statistics on the profile and includes a list of inputs mappings, and mappings to inputs.  

- Change: Star citizen documentation: updated the users guide on how to use the demo web panels, telemetry inputs and write a custom backing module with example code.  The GEX Star Citizen custom plugin extends the existing GEX module API specific to Star Citizen telemetry to make it easier to run custom logic/actions that cannot be done via a simple input mapping.  

- Change: Overlay: polish and widget layout.  

- Change: Documentation: updates for telemetry, star citizen, widget showcase, architecture diagram.  

- Change: Bitfocus Editor: polish, import/export of .gexbitfocus exchange/configuration files for configured panels.  Note this is still experimental and the user interface and features still in development.



### (m77T135)

- New: UI (plugin devices): ability to filter and sort inputs created by plugin devices to manage UI performance.

- New: UI (star citizen plugin):  the plugin registers an input viewer telemetry visualizer that will show filterable telemetry data exchanged between GEX and the game.  This is to help understand what the telemetry does, and when it does it.

- New: UI (joystick/gamepad devices): added a friendly name description and persisted to device profile configuration files. The cog icon on the input brings up a dialog box to configure the friendly name.  The profile can be delivered by GEX or customized by the end user and the system is meant to be extensible.  Send me profiles created so I can integrate them in the distribution after review.  Thank you.

- Change: UI (overlay): the annunciator widget has new bindings to manage the flashing behavior.  

- Change: UI (Input Viewer): QOL - added a button to scroll to the visualizer.

- Change: UI (star citizen panels): polish and design updates of web panels for star citizen (all are editable within the overlay editor).

- Change: API (bitfocus): polish of the panel editor and additional functions.  More work will go into the editor to simplify the setup of panels via Bitfocus further.

- Merge: API (AFCS): PR 537 merged.

- Fix: UI: (web pages): header/footer could be duplicated on refresh or panel change.



### (m77T134)

- New: API (Bitfocus): Direct support for editing Bitfocus panels for supported hardware.  This should greatly simplify programming of two way updates with telemetry.  Available via from the Tools menu.  Note: Bitfocus 5.2 or later needed as GEX uses the new API released this month which adds all the needed features.

- New: (Bitfocus): Added demo Streamdeck and LoupeDeck panels to mimic the new Stardeck.  Loupedeck encoders are supported.  A custom LoupeDeck device driver for Bitfocus is used here to make the side touch sliders function like buttons.  This continues to be a work in progress.

- New: API (Conditions):  Added a pair of new base conditions for numeric comparison adding equal, not equal, within range (2 values), outside of range (2 values), greater than, less than, greater or equal to, less or equal to.  

- The Star Citizen plugin exposes three connection inputs.

1. `telemetry_start` fires once when both the profile and a fresh telemetry stream are ready, in either order. It fires again on reconnect or profile restart.
2. `telemetry_connected` fires on the first frame of a new connection.
3. `telemetry_disconnected` fires when a stream that delivered data ends.

- New: API (Star citizen plugin): registers telemetry conditions for every reported telemetry data point.

- Change: Web panels: continued polish on demo Star Citizen panels for browser clients.

- Fix: Build: added dependency updates to requirements.txt and resolved a missing dll from the packaged version.


### (m77T133)

- Change: API (DINPUT/XINPUT): **0.1.18** The xinput/dinput C++ interface adds additional spam filters for buttons, axes and hats.  The interfasce layer will also push diagnostics messages to GEX so they are part of the GEX log.

- Change: API: GEX can now mute and un-mute specific devices, or at the input level.  This is done for a pair of reasons.  First, some devices report different capabilities based on what interface they use (XINPUT or DINPUT), and some report as multiple devices.  The default is no change, but GEX now lets you mute inputs you don't need and the C++ interface will mute at the C++ level.   Muting can be global or local to each profile and is managed via the Device Filter dialog (blue ellipsis button to the left of the device toolbar).
 
This addresses the following situations: 

1. Guards against devices that flood the XINPUT or DINPUT queues with unchanged information resulting in high CPU/memory usage.
2. GEX can use devices that report different features based on which API they report through even if they are the same device.
3. GEX controls which inputs or devices are ignored, which helps with performance.

**IMPORTANT** Unmuted devices will be processed and use CPU/memory cycles even if they are duplicated.  Because GEX can enable duplicated information on different reporting interfaces can impact performance and from a practical standpoint, you should configure the device to use one of the reporting inputs.  The default settings are to favor DINPUT over XINPUT, unless XINPUT has additional buttons/hats not reported via DINPUT.

- Change: UI (overlay widgets): added a few more realistic animated widgets to use on a web panel modeled after aircraft cockpit examples.  Work on this is not completed but focused on quality and interaction.  The widgets can be demoed live by loading the demo profile in examples, or adding the .gexoverlay to a new or existing profile.  The demo profile uses the loopback device so does not depend on any particular input or telemetry.

### (m77T132)

- Change: API (DINPUT/XINPUT): **0.1.17** The EMA filter for axis input is moved to the C++ layer for performance reasons.  Adds necessary calls to modify EMA parameters and enable/disable.  The EMA filter is responsible for handling very noisy/chatty inputs and will only fire an axis update on meaningful change.  This feature is squarely aimed at Azeron, Wooting and other custom devices that report the same values at high frequency, and older devices not using HAL sensors that tend to flutter if using pots. 

- Change: API (Bridge): **0.1.12** Adds error reporting if the operating system issues a veto plug-and-play event 225 where a process has a hard lock on a device, preventing the bridge from modifying, removing or adding a virtual device (example, Gigabyte RGBFusion software).  The added harness captures the error and will attempt to report back the name of the offending process so you know which process is causing the problem.  

- Change: UI (Playsound/TTS): QOL. The action will remember the last mode used across all profiles.

- Change: UI (legacy actions): QOL. Legacy actions will be color coded to mark them deprecated/legacy but still supported.  Profiles that use older actions should really migrate to the current actions, and GEX provides tools to do this in the Tools menu. 

- Change: UI (themes): QOL. When installing a new patch and the GEX theme does not match the windows theme and is not custom, GEX will prompt to switch the theme one time.

- Change: Web : QOL. When opening a browser panel, GEX will use the IP of the local machine rather than the loopback host so the URI is correct for external devices.  This will help visualize the URI to use from other clients.

- New: Star Citizen Panels: added interactive shield visualizer widget.  Game reports up to 4 shield faces.  Panels can be edited through the Overlay editor.  Web panels gain an optional custom backing .js file and custom .css.

- Fix: Star Citizen Plugin: game passphrase may reset or show not available.  Added retry options and additional message reporting on the plugin's page.


### (m77T131A)

- Fix: resolves an issue with the cockpit index not updating when the star citizen plugin is added to a profile.

IMPORTANT: discovered that RGBFusion locks joystick and gamepad devices in Windows. When editing Maestro devices, that service should not be running if installed.

### (m77T131)

- New: API (Star Citizen Plugin): Added telemetry support for SC 5.0 and multiple telemetry schemas. Add support for the security passkey new to the 5.x telemetry service.

- New: OS Action: Added a new option to start the process in the process' folder if the focus process is not running, and that is the default.

- New: UI (Overlay): Added additional widgets for overlay/web/panel design inspired by flight cockpits.  This includes some updated button styles and an annunciator panel that has functional push button and status inspired from some real aircraft panels in how they work.  These widgets can be re-used in a number of simpit oriented panels.

- New: UI (Demo Panels):  Added a full suite of new Star Citizen Cockpit panels for 5.0 based on the new read/write telemetry in 5.0 so capture some of the new data. This is a work in progress leveraging the GEX overlay design tools and there are missing components not yet in this release that will be added later when they are ready.  The current demo set showcases what is to come and they are very experimental, if functional, at this point.

- Change: dependencies added to use the Windows credential store for the passkey work, win32cred. winerror, win32timezone and pywintypes.

### (m77T130)

- New: API (Macro): Macro Actions gain three execution modes as to how they are scheduled.

1. **Sequential** - macro will execute after other macros (default)
2. **Concurrent** - macro will execute at the same time as other macros  
3. **Preemptive** - macro will stop any other macro execution, including a prior preemptive macro, and execute. Prior macros will resume execution once the preemptive macro completes. 

- New: API (Sequence Container): Sequence container which is the full features macro engine in GEX gains the same modes as the Macro Action.

- New: API (Macro Action):  Macro actions can now be converted a Sequence Container via the conversion button.  This will map the macro steps into the equivalent action steps.

- New: Virtual Remap Action: added new merge axis modes per step:

1. **Blended Weight**. Mixes A and B in an adjustable proportion. Example: Give a steering wheel 80% and a gamepad stick 20% for fine corrections.
2. **Switch Override**: Uses A normally and switches to B while a latched input button is held.  The input can be latched directly at the step level to enable or disable the merge step.
3. **Maximum Deviation**: Uses A or B farthest from center (0) and keeps its sign.
4. **Closest to Center**: Uses A or B closest to center (0) and keeps its sign.

Fix: Profile Open: filter by .XML files only (note that typing a file name will match on all files, not just the .XML files).
Fix: Input Viewer: Bridge devices do not appear in sequence on the left panel pick list.

### (m77T129)
 
- New: API (bridge): Bridge updated to version **0.1.10**. GEX now sends all controller output via the GEX secure pipe which yields a 28% (button) to 35% (axis) increase in performance based on benchmark data.  This drops latency further by about 5 microseconds (0.05 milliseconds) per packet - from 125 micro seconds to 81 micro seconds on a 3,000 packet sample.  
 
- New: API (**Template Mapping**): The existing GEX template feature is expanded to include a centralized persisted mapping catalog.  The UI may need some more polish as the feature is refined.

**Concept** The GEX template catalog lets you store mappings (a collection of containers and their actions) across multiple inputs or profiles in a centralized database. A template mapping includes one or more containers and actions, latches and conditions.  Profile inputs can then use a templated mapping in the central repository  using a **Template Container**.  Changes made to a template changed the mapping across all profiles and inputs using the template, enabling true sharing of mapping across inputs and profiles.
 
**Templates mappings** can be created from existing input mappings.  Templates are created when saving a template from the toolbar.

**Instantiations** are supported.  A template can be instantiated locally to an input and be disconnected from the repository.
 
**Sharing** The template catalog lets you export or import one or more selected template mappings as a group for sharing purposes.

To reference template mappings, you add the **template container** to your list of containers.  The template load button in the mapping toolbar lets you select a catalog entry, or a legacy template file.


**Latching** is supported.  When adding a template item that uses a latched input or condition, GEX lets you override each latch/condition on a per input basis.  The override stay local to the profile/input.  The template itself can have default latching and conditions defined.

**Nesting is not allowed** currently, meaning a template may not contain another template.  This may change in the future.

- Change: UI (Plugins): Added plugin version number and description (if one exists).  
 



### (m77T128)

- New: API (Bridge): Keyboard and Mouse output is now routed via the GEX Bridge, when installed.  Bridge 0.1.9 implements a new keyboard and mouse device GEX will route to directly.  Because this new route is at the driver level, applications that monitor keyboard/mouse via very low level APIs (RAWINPUT) will now work with GEX. Targeted processes continue using the existing Windows keyboard and mouse API route.  
For security reasons linked to writing keyboard and mouse at the driver level, a security handshake protocol is implemented that only authorizes specific registered instances of GEX to work with the new devices, and they are not available via bridge's network or OSC listeners. Along with the security model, the GEX client must be located in a protected Windows folder (eg, C:\Program Files\GremlinEx). If not available or security fails, GEX will continue using the existing Windows API.  
 
In summary: 

1. **must install GEX to C:\Program Files** or security will fail.
2. **Bridge version 0.1.9 or later**
3. **dill.dll version 1.6.3.0 or later**. GEX bundles 1.7.0.0 and defaults to filtering DirectInput and XInput axis events in DILL. Uncheck **Filter DirectInput and XInput axes in DILL** under **Joystick Axis Filter** to use Python filtering. GEX automatically uses Python with older compatible DLLs.
4. **GEX m77T128 or later is required**

Please note that the non packaged version of GEX is not secure and will not be able to use the new drivers by design, and will fallback to the windows API.

- New: API (Bridge): Train Cab controller (experimental).  Added train cab controller emulation for train simulators called **gex-rail**.  This can be installed as an option via the installer. The device emulates the hardware train cab controller as supported by some train simulators.  Note that this device does not report as a gamepad or a joystick as it does not support XINPUT or DINPUT.  It is a specific HID controller for train simulation. GEX however lets you map to that device as if it was a joystick via **map to virtual** to **gex-rail**, and games that support a train cab controller will see it as such.

- Change: API (Plugin): plugins are now singleton (single instance) by default.  There are some plugins that could support multiple instances within the same profile.

- Change: UI (Device information): When first displayed, the device information will list known devices.  To do a full rescan, the refresh button can ask GEX to rescan hardware and software devices.

- Change: UI (Plugins): Added a toolbar button when GEX web services are enabled to call up the available web panel index page in the default browser.  Open browser window for web panels stay enabled when a profile is running.  A new panel handshake will attempt to resynchronize browser pages with GEX web services across GEX stop/restart.

### (m77T127)
 
As more and more device support is added to GEX, it has become impractical to make the growing list internal devices to GEX from a code maintenance standpoint, and a performance/practicality standpoint:  Carrying modules that you are not using should not add to the code base forcing a recompile/version upate.  Many of these modules are optional - and can be updated standalone, nor should they be loaded all the time or a permanent fixture.  The API provided by GEX for plugins should support these optional modules and facilitate their integration.
 
To this end, starting with this patch, specific game modules and more unique hardware support modules are moved out of the core GEX framework and are now standalone plugins using the updated plugin architecture.  The function is the same.  As an example, The Star Citizen module moves to the plugin architecture.  The plugin API is augmented with telemetry support as well.

Because the MSFS SimConnect piece is a bit more involved, I've decided to keep that one in GEX for the moment as an internal module and not a plugin.  

Main changes to the plugin API:
1. Plugins that define their own inputs get their own device tab in the user interface.  This makes it easier to map to inputs defined by a plugin as if they were an internal device.
2. The plugin base classes add support for telemetry.
3. Plugins already support web panels and OSC for internal triggers.
 
 
With this in mind, added a few more optional modules using the updated API: 
 
- Changed: **Star Citizen** is not a plugin module, including its web panels.

- New: **OpenTrack** integration for head tracking via [OpenTrack](https://github.com/opentrack/opentrack).  OpenTrack reads head tracking position (6DOF) from various hardware and software providers including **Tobii**.  Separate example code is available for TrackIR to demonstrate one way to get information from a TrackIR device.  Due to NaturalPoint licensing and SDK usage requirements, the code is only provided as an example for illustration purposes of how to setup a custom plugin in this context. Please refer to the NaturalPoint EULA and terms and conditions of use for more information.

- New: API: added a restart ability to GEX.  If enabling a module that requires a restart, GEX will be able to restart automatically if you would like it to.

- New: UI (plugins): the plugin screen will remember the last plugin selected and select the first plugin automatically if one is available but nothing is selected yet.  This is  remembered in the profile data.

- Fix: Axis ID on plugin inputs was using the hardware ID instead of a linear index which crashed GEX.

- Fix: API: added verbosity gates for extra log message when moving device tabs with the mouse.


### (m77T126)
- New: UI: Dynamic search window.  This window is accessible from the **Actions/Search...** menu or the toolbar's new search button.  The window displays inputs and outputs you can filter/search with various partial matching options. There are several use-cases for this new feature:

1. Find what is in use for a given input or output type by partial matching across devices and outputs.
2. Find what is not in use across devices and outputs.
3. Quickly navigate to a particular entry - double click or click the view button on the row.
4. Identify multiple inputs for the same output.
5. Profile wide searches instead of per device searches.
6. Reverse lookups: find the input for a given output.

- New: API: Module Conditions. Internal modules and custom plugins can now register a module condition and callback that will be used to test the condition at runtime.  The internal conditions include tests for a particular module being enabled/available.  GEX internal modules define availability conditions by default. gd

- Change: Screenshot plugin: added a mappable action when screen capture starts.  

- Change: GEX will check for the bridge service state if installed and will prompt to start it if detected but not running, or will show an error if the service is detected, running, but GEX is unable to connect to it.

### (m77T125)
- Change UI: Polish. Update older widgets and more consistent look/feel.
- Change: Documentation.  Recipe guide updates.
- Change: Installer: handle situations where the automatic bridge update may fail and provide instructions on manual uninstall.
- Change: UI (Maestro): added the current bridge version number to the Maestro bridge configuration dialog (Tools/Maestro Devices...)
- Fix: UI: invalid message box call on an empty profile.
- Fix: API: when a hardware change occurs while GEX is starting, a deadlock may occur.
- Fix: Installer (Bridge): a timeout on a bridge service stop before files are replaced could cause the installer to fail the upgrade and not report it back.  New update 1.0.5 for the service.
- Fix: API (overlay): cleanup active HTTP requests on the local web server and wait for release.  
- Fix: API: Update GEX teardown flow to ensure served running services finish cleanly before completing the shutdown.


### (m77T124)
- Change: UI (plugins): Polish. Plugins distributed with GEX will be placed by the installer in the default profile folder on install.  The add plugin button will default to this folder.
- Change: API (plugins): Added a new API mechanism to write GEX Python plugins by providing a set of simpler to use base classes.  These make it easier to write a plugin, hook into GEX functions without using decorators, and build a configuration UI for the plugin.  Legacy plugin API still supported.  The new classes also facilitate persistence, configuration UI hookups, and provide support for binding inputs to named actions a plugin does, and for the plugin to define mappable inputs that can use the containers and actions in GEX when the plugin triggers them.  The API documentation is also updated. 
- New: Screen capture plugin.  This is a demo plugin that shows how to add screen capture capability to GEX. The plugin exposes a binding that can be mapped to any supported GEX inputs including joysticks, gamepads, virtual devices, OSC, keyboard and MIDI, and will take a screenshot of the focused process and any overlay.  The screenshots are .PNG files saved to a default folder that can be changed.  The plugin exposes one input bind to trigger the screenshot action, and the plugin also exposes a mappable input item when a screenshot was triggered, how configuration data is serialized. Demo profile **screenshot_demo_profile.xml** is included using the plugin and mapping **PrtScr** to trigger a capture, and playing an audio cue.   The installer places delivered plugins in **plugins** beside the GEX executable.
- Change: UI (Keyboard): Unified the UI around keyboard/mouse input selection so the look and feel is more consistent where such input is used in the UI.
- Change: documentation: updated plugin documentation with examples based on the demo plugin. https://muchimi.github.io/JoystickGremlinEx/user_plugin_api
- Fix: UI: Resolved a refactor issue with pulse delay triggers due to an API change in the SimConnect user interface and other modules.

### (m77T123)
- Change: UI (plugins): Polish.  Selecting a plugin that has a configuration option will display the panel automatically when selected if the panel is visible.
- Change: (docs): updated API documentation for plugins and backing modules for web panels. Shows decorators.
- New: API: added an API call for a plugin to easily trigger OSC messages. These messages can be mapped in the OSC Device to trigger certain mappings so lets a plugin act as an input point to the profile that can trigger programmatically based on the context.

### (m77T122)
- Change: code review pass for formatting, PEP and best practices, this is a work in progress.
- Change: overlay verbose mode added as a verbose option.
- Fix: UI: QT exception in remote client dialog refresh due to improper teardown.


### (m77T121)
- Updated documentation and new step by step [Star Citizen demo panel setup guide](https://muchimi.github.io/JoystickGremlinEx/use_cases_and_solutions/#set-up-the-star-citizen-demo-panel)
- New: Actions menu has a new entry to locate the examples folder.
- Fix: Possible exception when unloading a profile.



### (m77T120)
- New: API (gated axis, overlay): Gated axis and overlay can now use multiple containers and all container types.  For existing overlays, existing bindings will convert automatically to containers/actions based on what they were mapping to.  For example, a button mapping will use a virtual remap action, and a keyboard/mouse output will use the map to keyboard/ex action.  The API change carries to the execution engine build process to handle multiple containers, and has been a desired feature for some time (on my end).
- New: UI (Overlays): Further polish pass on the UI. For widgets, UI breaks out configuration dialogs for input bindings (if the widget supports it), or output mappings (if the widget supports it).  This declutters the UI and prevents a massive scrolling list on some widgets with complicated bindings/mappings.
- New: API (Overlays):  Widget input bindings now support a condition as one of the input bindings. Boolean operations as supported for multiple input types.  All GEX conditions are supported.
- Change: Profile bump to version 18 (for overlay data persistence conversions)
- Change: UI (gated axis, overlay): Output Mappings gain a similar look and feel.
- Change: Map to Overlay action: the map to overlay action gains the ability to switch pages, and control visibility and widget enabled state.  Note the enabled and visible state are visual states, not GEX states or values.  These properties determine if a widget can be interacted with in the overlay, or if is visible or not.
- Fix: UI (overlay): do not immediately start a drag (move) operation when initially selecting a widget as it was exceedingly easy to move a widget while selecting it.



### (m77T119)
- New: API (telemetry): added PresentMon as a source of FPS data - PresentMon is used by Intel, Nvidia and AMD to track GPU type data including FPS and is already installed on the system in most cases via the installation of drivers or tools by these vendors.    The sensor list works with Vulkan or DirectX which is helpful for the GEX hardware telemetry that pulls FPS data.
- New: Sounds. GEX now includes a default set of open source sounds for button clicks and audio effects.  These are [showcased in the standalone web panel demo](https://muchimi.github.io/JoystickGremlinEx/web_overlay_user_guide/) can be wired up to a panel button via the Map to Sound to "hear" a button click in different styles. [The sounds](https://opengameart.org/content/51-ui-sound-effects-buttons-switches-and-clicks) are courtesy of Kenney Vleugels (www.kenney.nl).

- Change: Demo: demo panel showcase polish and additional examples.
- Fix: API: handling of missing assets when painting overlay widgets.
- Fix: API: logic for smoothing gauges reworked to eliminate some jumping around when inbound data changes rapidly.

### (m77T118)
- New: UI (Overlay/Web): Polish pass on overlay/web UI rework, updated overlay/web widgets and updated documentation.
- New: API (telemetry): added a hardware telemetry module that can capture data from [LibreHardwareMonitor](https://github.com/LibreHardwaRemonitor/LibreHardwareMonitor).  This should be running in the background to make sensors available however fallbacks provided by the video card driver and other Windows APIs will be attempted as well, but these have typically reduced data sets.
- New: UI (Overlay): Added a basic gauge designer. Lets you design a traditional needle based gauge with various options.  Added demo gauges as examples.  This may be refined in the future with more options. Supports SVG (recommended for speed and scaling) and PNG for custom backgrounds.  See the widget showcase for examples.
- New: API (Conditions): (experimental) Add a new telemetry condition type.  This reads OSC data (telemetry or not) and apply conditions to inputs.  This in particular enables profiles to respond to telemetry data, and other conditions through the existing condition logic engine.  This does a couple of things for GEX: (1) as all telemetry data is piped through the OSC engine, allows testing against telemetry data. (2) allows, in general, received OSC information to act as conditions using the last provided value, which enables profiles to respond to external controls, not just those from telemetry.
- Change: UI (Overlay): tweaked the UI so the overlay mode (OBS window, game overlay, web panel) are clear, decluttered, and shows only the pages associated with that type.  Pages can still be moved from one type to the other using the context menu.  There is still some polish to come on the UI.
- Fix: API (web): web server no longer changes ports with each session. 
- Fix: Installer: create the default user profile folder if it does not exist and demo files were requested, and fix an error with the examples.
 

### (m77T117A)
- Fix: demo files not where expected

### (m77T117)
- New: Polish pass on overlay/web and new controls added to the designer.
- New: UI: added navigation hotkeys (shift left and right arrows) when highlight mode is enabled to navigate to the prior input or next input based on what had been selected.  
- New: UI: added a jump button when selecting an output of loopback or state to jump to that device/input in the UI.  The back hotkey can be used to navigate back (if highlighting is enabled).
- New: Overlay/web: added additional demo panels for Star Citizen showcasing new controls and telemetry wiring/output control.

Fix: UI (SimConnect): repeated messages on profile start if MSFS is not running/detected.
Fix: UI (web): enable mouse wheel on encoders and knobs. Enable right click to pull.
Fix: API (SimConnect): initial connection handshake could timeout on profile start before GEX did anything with a valid connect from the sim.

## Demo panels examples for Star Citizen and MSFS 2024

![MSFS 2024](https://muchimi.github.io/JoystickGremlinEx/assets/fenix_a320_fcu_overlay.png)  

![Star Citizen](https://muchimi.github.io/JoystickGremlinEx/assets/sc_flight_operations.png)

## Widget showcase

https://muchimi.github.io/JoystickGremlinEx/overlay_widget_showcase/

### (m77T116)
- New: Polish pass on overlay/web:

1. Added the ability to run the GEX web server at design time and ability to select a web overlay from the page to view it from a target device.
2. Added the ability to export/import an overlay package as a standalone binary package including all relevant data.  The import process will handle simple remapping of devices but may need to be wired in for a specific input unless using standard telemetry.  The purpose of the package is to dissociate the overlay from a specific profile or machine, and can be used for the purpose of data exchange and this complements the existing template functionality.
3. New LED overlay/web widgets.  Shows a single, dual or triple customizable LED panel 
4. New HUD tape overlay/web widgets.  Used for speed, altitude, heading and similar readouts.
5. Added support for new virtual inputs, including Loopback and Telemetry, and added OSC  inputs.
6. Added support for the Loopback device as output.

- New: UI: Profiles gains an optional target process to receive keyboard and mouse outputs.  This is usually not necessary, however in some environments, it is needed if the primary window focus changes for whatever reason.  This setting, if present, tells the keyboard and mouse output to pipe to a specific target process.  The process is selected by its exe.  Leave blank for the default foreground process.
- Fix: API: Process picker may be missing processes because the API did not return a full path. 

- More documentation cleanup/updates.
- Continued code review and markup.

### (m77T115)
- New: UI: Map to State action: add a select dialog to more easily search for defined states by multiple attributes, category, name and partial matches.
- New: UI: (SimConnect): polish pass, new command catalog and reworked command database and situation save/recall (experimental).  Note: in testing, rapid recall of a situation while a recall is still loading can lead to unpredictable behavior in MSFS.
- Fix: API (WASM): fixed a potential bug in the packet encoding on the C++ WASM side and added ability to batch LVARS.
- Fix: API (SimConnect): fixed a duplicate SDK request ID.

### (m77T114A)
- Fix: Simconnect API: exception in m77 when the aircraft catalog is empty.

### (m77T114)
- New: Telemetry API: this enables GEX to support game specific telemetry modules to read data from specific games.  Two modules are currently defined, one for MSFS and one for Star Citizen.  The purpose of the telemetry API is to be able to do something with the inbound telemetry data in a consistent manner outside of needing specific actions.
- New: API: OSC support for telemetry. This leverages the existing OSC device to trigger actions based on received telemetry data in GEX or general OSC input sent to it.  When game data telemetry data point changes, the telemetry module for that game can be setup as input in the OSC device and specific telemetry enabled.  The input can be configured to trigger on certain conditions based on the received telemetry data.  A similar set to the gated axis triggers is used. This also enable GEX to trigger mappings based on inputs expected by the mapping, so for a button mapping, resolving the telemetry data to a 0 or 1 and pressed/released state.  The OSC input editor adds the ability to add these.  This augments the current capability of GEX to process any OSC data, received over the network or from an internal telemetry data source.
- New: MSFS SimConnect documentation (how to guide).  
- Change: Map to Simconnect action: added a connect button and test button to send the output to MSFS (if it is running).

- Fix: API: Gated Axis: XML loader can change node tag type which can cause an exception with the load logic of subcomponents.
- Fix: UI: added missing Simconnect MSFS module from the new modules tab in global options.
- Fix: Simconnect: teardown of the C++ layer could run out of order causing some handles to not release.

### (m77T113)
- New: Installer: added WASM installer for MSFS if detected.
- Change: Added vscode support for Simconnect module.
- Change: WASM: udpated to 18.1.2 SDK for Microsoft Flight Simulator.
- Fix: API: optimization of tear down on profile stop.
- Fix: API: possible recursion error on OSC data load.




### (m77T112A)

- Fix: UI: options filter exception when setting default input filter options.

### (m77T112)
- New: **Loopback device**. (experimental) The loopback device is an internal virtual joystick device meant to replace the need to use an external virtual device like vJoy or a Maestro device as input to the profile.  Benefits:
	
	1. Not dependent on external device definitions that could be deleted nor not be present on machine.
	2. No limit on axes or buttons.
	3. Named inputs (case sensitive, names must be unique) so the inputs are more meaningful.
	4. Works like any other joystick device so has all the features and mapping and conditions as a hardware or virtual joystick.
	5. Complements the State device.
	
- New: **Space Mouse support.** (Experimental) This module exposes Space Mouse by 3DConnexion as a mappable device using axes and buttons.  As I do not have a device, this is based on API mockup/testing only.

- New: check for updates.  This option will check the repository on start for any updates and offer to download and run the installer.  This is also available via the help menu, and can be turned on or off in options.  This is on by default.

- Fix: OSC device: highlighting ignores other input pages.
- Fix: UI: workaround for a QT layout sequence when ensuring an input is visible.
- Fix: API: reworked startup sequence to reduce time to scan for devices.
- Fix: Bridge: installer upgrade process and handling of running service during an upgrade.  Simplified the installer further to have a default setup, and a custom setup to change ports/IP and firewall rules if needed.  Keep defined devices when upgrading. 
- Fix: Play Sound Action: AI voice generation could pop up a black window while generating the AI voice.
- Fix: API: stop creating virtual internal vJoy devices if no configured vJoy devices exist.

### (m77T111)
- New: Star Citizen device: (experimental) CIG has included in the latest releases of Star Citizen an undocumented gPRC server that sends (and for 5.0, receives) state data.  The data is incomplete, subject to change so not only is this experimental in GEX but it is also experimental in Star Citizen.  The module uses Google Protobuf for the decoding/encoding and defines a number of game related state changes.  For convenience, inputs may be duplicated to simplify mapping because some states are transition states (such as the landing gear and the wing deployment).  The server self-reports as to what data it provides, and the current implementation is based on what is in 4.10.3 live. More work on this will follow I'm sure as this is all fairly new, but usable right now. To enable this module, you must define an environment variable **GRPC_CLIENT_SERVER_ENABLED=true** before running the SC Launcher and GEX.  The GEX module supports 96 triggers, some of which are derived by GEX, based on the set available via the gPRC interface.   [List of supported input triggers](https://github.com/muchimi/JoystickGremlinEx/blob/develop/docs/devices/star_citizen_inputs.md)

- Change: API: optimization pass using profiler data on a very complex profile. The data yielded a pair of optimizations: the execution engine forward-lookup scan was simplified and cached, and the map to state action cleanup is cleaning up some references it should not keep.

- Fix: API (timers): containers or actions that use wait (timer) threads were not consistently canceled on profile which could not only cause dangling references/threads after stop that take a while to clear, and could potentially trigger after profile deactivation.  This impacts several containers and actions.
- Fix: Map to State Action: the action could be loaded and initialized before the profile states are completely loaded depending on where it appears in the profile.  This forces GEX to create a temporary state and temporary container ID subsequently replaced with a warning message to this effect. The action is modified to delay load after the rest of the profile states are loaded so the state engine is initialized before actions that use it are initialized.  This happens at profile load time.
- Fix: Mode queue may not stop on profile deactivation, resulting in possible duplication of the mode queue if a profile starts/stops multiple times.

### (m77T110A)
- Change: Setup: added check for a new version of GEX. 
- Fix: API: profile start behavior when not able to resolve device references.  


### (m77T110)
- New: Virtual Remap action: **set axis value mode** gains the stepped PID feature that allows you to use a PID controller to progressively change the value of the axis over time for a smooth transition.
- New: Virtual Remap action: **bump axis mode**.  This new mode is a convenience mode to resend (bump) an axis value so the game picks it up as a change.  This internally is a pulse operation that sets two different axis values, offset sufficiently for the game to detected an axis change, but sets the final value to the last sent value by GEX.  This is helpful for games that don't expose an API to read the current value, yet you want the game to sync up to your current controls regardless of how the game defaults were.  While this could be done with separate actions in GEX before, this new mode makes it a single step and clear as to what the action does. The action supports a pulse duration, and the offset value to send to the game which defaults to 0.1.
- Change: UI (PID): PID settings widget updated to set PID parameters more easily using presets for duration and for the PID acceleration behaviors.  The transition time is how long the PID is given to make the transition from the current axis value to the target value.  The gain presets determine the acceleration behavior, such as a gentle start and fast arrival, a fast start and slow arrival, or a smooth transition.  Note that if an axis is set with a fixed value while a PID is active, that PID will be stopped and the axis will immediately jump to the specified target value.
- New: Input Viewer: the state visualizer has a new rolling mode to display the last changed state.  This will only display up to the maximum number of states currently visible.  The limit of the state count is to ensure that the operating system does not run out of resources causing a crash due to too many active visual elements on screen at once.
- Change: API: Profile loading optimized to reduce parsing passes.
- Change: API: configuration data saves are batched to reduce frequent I/O.
- Fix: UI: some copy buttons would not result in enabling the paste button immediately.
- Fix: API (execution engine): added a guardrail in the profile build process when stale mode data is found: the stale mode data would result in an exception due to the bad data as bad mode data is not expected by the build engine. Downstream fixes include a new workflow for mode rename and mode delete that will check the profile (as best as it can because some modes may be referenced in TTS for example) for any mappings that use the mode.  For renames, the references will be automatically updated.  For deletes, the delete will fail if references to that mode are present, and the list of the mappings impacted will be presented and the build/profile start will abort.


### (m77T109)

- New: HID Hide integration: GEX can now manage HID Hide directly within GEX. Added support for the low level IOCTL API for HID Hide. GEX will also prompt on load if it is not white listed, and has a new dialog to HID Hide device visibility.  This requires HID Hide to be installed.  

- New: Profile statistics:  Tools > Profile Statistics brings up a dialog with data about about the currently loaded profile.  This includes various statistics and a list of all the mappings from an input perspective, but also a reverse mapping table that shows outputs and what their inputs are.  The data can be exported as a markdown (.md) or PDF file. The PDF will be called up in the default viewer when generated.


- Change: State Visualizer: Pagination controls are added to manage exceeding large numbers of states. When too many states (hundreds or even thousands as in one use-case), this could crash QT and exceed the widget limit. This also helps to keep the dialog responsive.
- Fix: Voice: verbose mode was ignored in log entries for the voice matching tree.
- Fix: Map to Application action: presets added by the user will be in a sidecar file in the profile folder where the profile is.  This reverts a prior change however the action will still come with default presets installed when the app is re-installed.  The sidecar file name is changed to **map_to_application.ini**.

### (m77T108A)

- Fix: Missing references in the package to moved files for map to application 
- Fix: XML handling of special characters due to change in encoding handling in the project.

### (m77T108)

- New: Map to Application action: added an application picker similar to Spy++'s picker.
- Change: Map to Application action: added presets folder in the plugin (courtesy @johnb_vhgjb)
- Change: Map to Application action: moved to updated standards (widgets, linter).
- Change: UI: vjoy conditions are renamed to virtual conditions to reflect that a virtual device can be a bridge device or a vJoy device.
- Fix: Virtual Remap action: in failover mode, initial profile start axis state did not use the failover device causing a device not found exception.
- Fix: Virtual Remap action: in failover mode, it was possible for a vjoy condition to not use the failover device.
- Fix: Overlay: in failover mode, the overlay module may still be looking for vjoy devices, not the failover device, causing an exception.
- Fix: API (Modes): resolved an issue where some mode parenting information is lost and persisted to the profile as a top level mode due to new API supporting multiple virtual devices causing it to think the modes are separate.

### (m77T107)
- New: API (DILL): DILL (the GEX C++ component) was updated to use XINPUT for gamepads XINPUT instead of DINPUT.  DINPUT is not well supported by current generation gamepads nor by Microsoft which has presented some odd issues. This will change the device GUID in an existing profile and it will need to be remapped via Tools > Device Remap...  There is no change in functionality as all of this is handled/translated at the C++ level.  New DILL version 1.6.2.0 bundled with GEX.  This will be installed with the\ GEX update and is not separately installed.  

**IMPORTANT**

1. This change will update gamepad device GUIDs and it will need to be changed in Tools > Device Remap... to the new device.  Both the name and the GUID will change so a default cannot be selected automatically for you by GEX.
2. XINPUT devices not previously showing may now appear since they are now detected. 
2. Gamepad controller axis reporting and API level mapping is different under DINPUT and XINPUT.  You may need to also remap axes in any older profiles.  To do this you can use the copy/paste but it may be a bit more involved.  You can run the old version of GEX and use the template save feature, and load that into the new version if you have a complex mapping for the axes.
3. Buttons and hats should be the same however should be verified just in case.
 
- New: Virtual Remap: new curved output option to **button to axis** modes.  An optional output curve can be applied to the previously computed axis output when using encoders or stepped axis.
- New: Curve Editor: Added ability to select segments, segment drag and ability to spit a segment.  Smooth and straighten options apply to selected segment.
- New: Curve Editor: Added mathematical curve computational presets for logarithmic and s-curve (cubic smoothstep) curves, and an option for low/center/high as to where the curve inflection. The presets have stength modes applied as well.  These can be manually edited once set as they all map to Bezier points.
- New: Curve Editor: added fit option from a list of points - either single values for evenly spaced data, or curve coordinates (x, y pair per line).  This is to facilitate the entry of curves that need to go through a very specific data point or if a external curve data needs to be imported into a GEX curve.
- New: Curve Editor: added mirror x/y buttons.
- New: Curve Editor: GEX can smooth or straighten curve segments via a button.  

- Fix: UI: exception on message box call when the profile is running and attempting to remap device GUIDs.
- Fix: API: Further polish on profile button state sync when they conflict.  The active button will take precedence over a sync over an inactive button on profile start, if sync is selected and the buttons are latched.
 

### (m77T106)

#### This patch includes major enhancements related to remote control.

- New: API (Remote): GEX now maintains an optional list of remote clients that persists across profiles. This allows the master GEX instance to define and keep a list of target clients on the local network for selective output purposes when the profile is in remote control mode. The list of clients is available through Tools > Remote Clients or the remote options tab in global options.  The clients that show in this list only need to be listed if the profile wants to target a specific client for output at runtime (both axis/button/hat, keyboard, mouse and KVM).  Leave blank for the current default behavior of prior versions.
- New: Remote Action: This new mapping action allows an input to manipulate the output routing for remote clients and change the profile remote control setting at runtime.  The action includes a hold state for temporary behavior while pressed, and a toggle option.
- New: UI (Profile Settings): The profile settings page gains a remote client panel that lets you determine the remote control behavior on profile start.
- New: API: Added built-in buttons in GEX's remote options dialog to configure the Windows firewall, if needed, to support GEX networking.  This will prompt for elevated admin rights if needed, and will create an inbound rule to allow UDP traffice for GEX on the specified port (default 6012).
- New: API: Added testing for connectivity from within GEX's remote options dialog box to test the configured parameters.
- New: API: Added for server selection on a remote client (not the master system), the ability to select the master GEX machine from the list of discovered Windows machines on the local network.  This is to more quickly find the IP address for that host.
- New: 1:1 mapper: added ability to do 1:1 mapping between gamepad device with the new Maestro virtual gamepads.
- New: Map to Application action:  Contribution to GEX by @Jopie - thank you!  The version incorporated here was updated slightly for hardening and to account for some behaviors that came up through regression and functionality testing.


- Change: UI: Added a new toolbar button to easily toggle server mode or client mode for GEX networking.  These two buttons are exclusive as master and client are exclusive, however each button can turn itself off as well.

- Fix: Input Viewer: layout issue with the button repeaters and possible clipping of some of the visuals depending on scale and aspect ratio.
- Fix: Input Viewer: input viewer does not update virtual devices when the data comes from the GEX master.
- Fix: API (Remote): resolved an issue when a remote client was not finding the Maestro device to map to causing no output for that device.
- Fix: UI (Input Viewer): state visualizer filter options can produce incorrect results.
- Fix: Vjoy Remap action: when sync on start selected, did not always trigger the correct action if not a button/axis/hat action.
- Fix: 1:1 mapping tool: resolved an issue with 1:1 mapping with the new virtual device API and added support for Maestro devices, both joystick and gamepad.

### (m77T105)
- Change: UI:  Device Remap dialog gains a status icon indicating if the device is matched, not matched but a suitable remap was automatically map, and undetermined (no device was automatically derived).  
- Change: UI:  Device Remap dialog: GEX will attempt to guess a device to remap for operating system GUID changes.
- Change: UI:  Device Remap dialog: GEX will auto select a device row for remap if the  current device is different from the target device.
- Change: API: general code housekeeping.
- Fix: UI: Device Filter dialog: exception when sorting devices that do not report a name.


### (m77T104)
- Fix: UI: resolve special character encoding resulting in some UI garbled text due to a code formatting change.  This impacts several UI elements across all modules but does not change functionality.
- Fix: UI: device order may change automatically and not respect set preferences in the device filter.  
- Fix: UI: default device order may not be respected and add discovered devices out of sequence in the device list.

### (m77T103)
- Change: API (Maestro): allow GEX to create up to 256 devices - up from 16.  The first 16 will be the failover devices for vJoy.  **Requires bridge version 0.1.3**.
- Fix: API (Maestro): changed usage of HID descriptors to account for some applications including joy.cpl requiring some metadata to be unique to distinguish between devices.
- Fix: API (Maestro): fixed several potential deadlocks when tearing down, adding or removing devices as a batch operation could cause a deadlock due to concurrent updates/sync with DINPUT.  This could cause the UI to become unresponsive.
- Fix: API (Maestro): fix an issue with potential aliasing of older GUIDs that would not make them visible in the profile device GUID remapper, prompting a runtime warning a virtual device could not be found.
- Fix: UI (Input Viewer): possible duplicated panels for some devices due to aliases making it look like a different device when it is the same.  If this occurs, the additional devices will be discarded.  The API now checkes for the product/vendor HID descriptor to determine which GUID to use, and ensure the GUID is the one reported through DINPUT.
- Fix: UI (Maestro): preset creation could create a refresh race condition.
- Fix: BRIDGE: allow installer to re-install same version of the service.


### (m77T102)
- Change: PLATFORM: Python 3.14.10 (3.15 not yet supported due to underlying dependencies not all yet supporting 3.15). Update to the GEX dill library 1.6.1 (adds new optimizations and additional functionality specific to GEX at the C++ level).
- Change: UI (Maestro): allow all joystick and gamepad Maestro devices on the display list and allow GEX to delete them if needed (this is to view and clear any stale entries or entries not created by GEX).
- Fix: Device Information: removed stale cached entries.
- Fix: API (Maestro): device lookup and failover mapping could in some cases use the incorrect slot index or use an inactive Maestro devices if it matched by name.
- Fix: API (Maestro): revised logic for duplicated devices and clarification of service id vs name (two or more devices with the identical name but different service IDs reported by Maestro).
- Fix: API (Maestro): DINPUT sync timeout on already synchronized devices
- Fix: UI: device tabs do not always update when (non failover) Maestro devices are discovered.
- Fix: API: filter call exception after device teardown for default input selection because the model was already cleared.
- Fix: API: potential race condition when rebuilding tabs during a reload operation while devices are changing that could lead to a crash.
- Fix: DILL: optimization when querying DINPUT data and fix for potential race condition when rapidly adding/removing devices when using Maestro. 

 

### (m77T101)
- New: new mechanism to update **both** profile input and output device references to new devices.  The updated device remaper is in the Tools > Remap Devices... menu.  The default selection attempts to match devices with changed IDs based on hardware attributes scanned by GEX.  The dialog is split in two groups - one for inputs, one for outputs.  The output section is specific to mapping vJoy entries to the new Maestro entries.  The input section is what to use when you have ID changes with your controllers.  The logic is updated to use new HIDAPI data to do device matching to provide suitable defaults, but it is not always going to work as expected and a manual selection may be needed. This action will change data in the profile automatically and alter IDs.  After confirming the changes via the apply button, a backup is made and the profile is reloaded with the changed data.  **MAKE PROFILE BACKUPS FIRST**
- Fix: very long load time when loading a profile referencing a disconnected device
- Fix: disconnected device tab could be missing the disconnect icon due to QT refactor
- Fix: failover mapping could miss some items.  There may still be some work to do on the device display to clear ghost devices.
- Fix: API: Axis state data could refer to a non existing device on profile reload if that device changed.

### (m77T100)


#### `**Important** This update requires a companion update to GEX bridge 0.1.2. if you are no longer using vJoy.`

 
- Change: UI (Device Information): add failover state on device information window if the vjoy device is a failover device (a failover device is a vjoy device that does not exist on the machine but is mapped to a corresponding Maestro joystick by GEX so profile references to vJoy still work without changing the profile). 
- Change: UI (Device Information): color code devices referenced in a profile but not currently detected.
- Change: API (Maestro): aligned device number with HID Maestro logic for enumerating HIDAPI devices so WIndows looks at them in sequence. This is an attempt at ensuring that the Maestro devices created by GEX are in the same sequence number as the device listing in Windows. **Requires Bridge 0.1.2 or higher** if you are running in Maestro mode.
- Fix: API (Maestro): resolve internal cache and DINPUT sync issue that could cause duplicate entries depending on the detection method, and when in time the detection occurs. 
- Fix: API (detection): correct virtual flag determination logic that could flag a device as virtual when it should be reported as physical.
- Fix: API (detection): check HIDAPI, XINPUT and DINPUT for cross-interface device duplication and check for stale entries.  This could cause duplicate devices, stale devices, device order enumeration issues.
- Fix: API (vJoy): reviewed older code sections that check for vJOY devices by index/ID to ensure the device is consistent across all calls and correctly pulls an automatic failover device if it exists.
- Fix: Pause Action: XML parsing of mode could result in an incorrect value.
- Fix: Chain Container: API compatibility for new m77 data structures, added QT memory management guardrail, step CRUD (create/remove/update/delete) and re-order behavior fixed for new API, timeout and restart handling and empty chain handling.
- Fix: Sequence Container: XML parsing bug fix that could result in a blank sequence and parameter issue.
- Fix: API (audio): pydub dependency not finding ffmpeg encoder due to a load order issue.


### (m77T99)
- Change: UI (Device Information): device information dialog adds a device type column.
- Change: Map to Vjoy action has been renamed to "Virtual Remap" as it supports mapping to virtual joysticks (and Maestro gamepads created by GEX).  This is a visual name only - profiles are unchanged.
- Fix: API: The vJoy detection for GEX and the installers now includes a driver level check for devices in addition to a registry check in case of stale installation entries.  The check looks for at least one configured device in vJoy. The lack of a configured vJoy device will be interpreted as vJoy being unavailable.
- Fix: API (Maestro): on startup, GEX will check all GEX devices (gex-n and gex-gp-n where n is the index number) to make sure they are unique.  The device order on the bridge will be used.  While the name doesn't matter (as in the vJoy device names), they matter to the profile designer to know which device is which.
- Fix: UI: old log dialog deprecated as it does not support large log files nor special ANSI encoding.  Logs can be viewed and will call up the log file in the system's default editor.

### (m77T98)
- Change: (setup): vJoy detection is now setup as a warning rather than a hard stop:  the detection of vJoy is registry scan based and these may still persist on a system after vJoy is uninstalled.  Setup will still allow the installation of the bridge after displaying a warning in case it's a false-positive.  This warning does not show if the system never had vJoy installed.
- Change: API: On profile start, GEX will check for a virtual output being available if used in the profile, and display a warning message to the effect if GEX did not find a suitable output path for those.  The profile will still run but notify that a virtual output device is not available.  This warning only displays if a mapping exists that results in a virtual axis, button or hat output, but no virtual output device (vjoy or Maestro) is found for it.
- Change: API: refactored a number of UI related widget references application wide and converted more older UI elements to the newer versions for style consistency.
- Fix: UI (Maestro): individual or all device delete does not refresh the device list properly.
- Fix: UI (Maestro): fix for exceptions due to a refactor still having references to a widget that no longer exists in the UI.


### (m77T97)
- Change: API: Startup sequence modified to probe virtual device options.  If VJOY is installed, Maestro will not be queried by default.  If VJOY is not installed, GEX will actively look for the bridge and issue a warning if the bridge is not located.  If located, it will test connectivity and automatically enable Maestro devices.
- Change: (setup): The installer will run a connectivity probe against the bridge service and also check for installed versions as part of the GEX installation.
- Change: API: additional pass on all vjoy output paths to ensure they support Maestro devices (this touches on Overlay, AFCS, Split Axis, Merge Axis, Remap, Macro, etc...)
- Fix: (setup): The installer will run GEX using a shell prompt to display any UAC warnings that come up if "run GremlinEx" is selected when installation completes.
- Fix: API (Maestro): default to localhost mode if Maestro is not found at first check.
- Fix: UI (Maestro): reply port not visible in localhost mode.
- Fix: API: various fixes to entity paste operations (container, action or condition) linked to new data models in m77
- Fix: UI (Input Viewer): does not update Maestro virtual device repeaters.
- Fix: UI: additional work on teardown of UI elements to prevent QT memory desync.


### (m77T96)
- Change: UI: add virtual failover indicator on the UI to indicate when failover mode is active on Vjoy Remap, legacy Remap and Profile Settings page.
- Change: API: added support for both VJOY and Maestro defined joysticks as input (virtual joysticks will not display as input device unless configured in profile settings).
- Change: UI (filter): show filtered devices color coded.
- Fix: UI: pressing "no" on save calibration prompt does not close the underlying calibration dialog box.
- Fix: UI: changing a mode can cause the status bar mode repeater to not update to the curren mode.
- Fix: UI: rebuilding the mode list selects the default mode, not the prior selected mode.
- Fix: UI: button widget should stop emitting events if it is being deleted.
- Fix: UI (Profile Settings): validate input devices can in fact be used as inputs.  There was only one type of virtual device before, now there are several so the UI was assuming there was only one type.
- Fix: UI: checkbox style not always resolving its state icons.
- Fix: UI: filtered device fallback tab selection (if device is invisible or not present) could fail.
- Fix: UI: adjust dialog restore position if no longer visible due to a resolution or monitor change.
- Fix: Vjoy Remap Action: update relative mode and set start value causing an exception (broken by recent API changes for startup sync).
- Fix: VJoy Remap Action: virtual output device identifiers could overlap for gamepad and joystick Maestro devices with the new unified virtual output API.

### (m77T95)
- Change: UI (Maestro): added host scan button to scan for the GEX bridge host.
- Change: UI (Maestro): added localhost mode to simplify the bridge configuration setup.
- Change: API (Maestro): attempt automatic host discovery on initial start starting with localhost.
- Fix: UI: Device visualizer widget exception on teardown.
- Change: Maestro: simplify localhost usage and detection on initial start.  Default in localhost mode to match service default configuration (assume the bridge is on the same machine as GEX).
- Fix: API: ffmeg default location scan.
- Fix: UI (Maestro): exception when changing host IP addresses in Maestro configuration window.
- Fix: API (Maestro): automatic bridge discovery only scans TCP, not UDP and does not start by scanning localhost.

### (m77T94)
- New: Bridge: (experimental) Maestro bridge support enabled by default. **potential for undiscovered dragons ahead as this is experimental.**.  See the [bridge testing manual](https://github.com/muchimi/JoystickGremlinEx/blob/develop/maestro%20testing.md) on what to do, how to test.
- New: UI: if the bridge is detected and no gex joystick devices are found, will offer to create standard output joystick devices defaulting to 4.
- Fix: UI: remote Maestro IP does not update the configuration when manually edited.
- Fix: UI: adding a Maestro device manually via the new device button clears the device list.
- Fix: API: Maestro ping command sends duplicate request.
- Fix: UI: mode delete does not update the list of modes after deletion.
- Fix: Gated Axis Action: gate widgets do not update correctly when a gate is deleted.
- Fix: BUILD: exception in bridge installer, remove device creation option (moved to GEX  app).
- DOC: more documentation updates.

### (m77T93)


- Change: API: Continued work on provisioning of temporary VJOY devices to allow profiles configured for VJOY to load when VJOY is not configured or installed. Undefined VJOY outputs will attempt to use Maestro defined devices instead if available.  The failover is determined at profile start.  The mechanism is meant to allow profiles designed for VJOY to run as-is with Maestro virtual devices (provided they exist).
- Fix: UI: changing a profile with the input viewer visible could cause a model exception if the state visualizer is active.
- Fix: API: capped the maximum number of gamepad devices GEX can create via Maestro to 4 as that is the maximum supported by the XINPUT API.
- Fix: DIST: build tools can push an old version of the setup program.
- Fix: API (sound): exception if the system has no defined audio output devices.
- Fix: API (voice): allow voice device to be enabled when no input audio device is found.
- Fix: UI: UI not visible if VJOY is not installed.

### (m77T92)

- New: DIST: (experimental) New installer option. This new deployment method is a traditional setup program to install GremlinEx and thus easier to use that the ZIP archive method.  The installer lets you install GremlinEx to a folder of your choosing, defaults to a different sub folders based on version, supports uninstall.
- New: DIST: packaged EXE is now versioned (for installer support).
- New: API: Virtual device fail-over mode.  Allows missing VJOY devices to use corresponding Maestro devices (if installed).  This enables joystick output to map to whichever virtual device exists on the target machine without a profile re-do for any new devices if Maestro is used (Maestro is exclusive and does not work along with VJOY/VIGEM). This option is enabled by default and can be changed from the runtime options.  Note: Maestro is currently disabled until testing finishes although it is completely functional in the test environments.
- Change: command line parameters are now temporary and do not change the main options unless the /persist flag is also set on the command line.  Persisting these options may cause issues when not using command lines without new parameters that disable these options.
- Change: BUILD: automate build process and versioning for packaging and installer creation.
- Fix: API: /r option can prevent the UI from re-enabling itself on profile stop.
- Fix: API: built-in argument parser does not handle negative parameters using Windows style command line parameters.



### (m77T91)
- Change: command line parameters were updated for new features, and our menu options may have changed to please read carefully.
- Change: archive change logs moved to separate file at the end of this readme.


Command line parameters use - or / as the prefix - example `/help` or `-help` for both Python style and Windows style parameters.

| Parameter | Description |
| --- | --- |
|/np /no-profile  | Do not load a profile on start (/r /p will be ignored if provided) |
|/p /profile | Optional profile XML to load. This parameter is optional and a file name can be provided directly without /p.  If provided, the file must exist or GEX will exit. |
|/mh /mousehook /no-mh /no-mousehook | Toggles the mouse hook.  If off, mouse inputs will be disabled in GEX.  This is used for diagnostics purposes. |
|/r /run | Automatically starts the profile on GEX if a profile is available. |
|/nr /no-r /no-run /no-start /no-autostart /no-as| Automatically disables profile auto start if a profile is available. |
|/as /autoswitch| Enables automatic profile switching for profiles associated with a process. This is also disabled if the profile cannot be found or if the /no-r |
|/no-as /no-autoswitch| Disables automatic profile switching for profiles associated with a process. |
|/voice | Enable the voice recognition module. |
|/no-voice | Disable the voice recognition module. |
|/overlay /ov| Enable the overlay module. |
|/no-overlay /no-ov| Disable the overlay module. |
|/sd /streamdeck | Enable the StreamDeck bridge module. |
|/no-sd /no-streamdeck | Disable the StreamDeck bridge module. |
|/osc | Enable the OSC (Open Sound Control) module. |
|/no-osc | Disable the OSC (Open Sound Control) module. |
|/midi | Enable the MIDI module. |
|/no-midi | Disable the MIDI module. |
|/theme light \| dark \| auto \| custom | Sets the application color theme.|
|/help /?| Shows a list of command line parameters|



### (m77T90A):
- Fix: API: axis inversion in map to vjoy


### (m77T90):
- Fix: UI: delete widget button auto size
- Fix: UI: exception if a profile is recalled and the last device was the voice recognition device
- WIP: Maestro: ongoing work on HID Maestro interface and bridge service.  Note features are currently disabled as development and testing continue.
- Legal: update third party licensing and project information
- DOC: additional updated documentation and usage guides for m77 (WIP)

### (m77T89):
- Fix: Overlay: exception on HexArgb constant
- WIP: Maestro: ongoing work on HID Maestro interface and bridge service.


### (m77T88):
- Change: Maestro: initial code check-in for the upcoming new bridge module and interface to HIDMaestro. Add GEX module/support for output to VJOY and Maestro devices using the same mapping actions.  Note: The module is currently disabled in this release and there will be more information on this later as this moves further along.
- Fix: Overlay: widgets may not become enabled on profile stop.
- Fix: States: a newly filtered input may not display the corresponding mapping information if it was in the same position before the filter was applied.


### (m77T87):
- New: KVM Action: (feature request): enable local and KVM output based on the current remoting mode (local or remote).  If local and remote are concurrently enabled, this will concurrently forward kbd and mouse to the client and local machine.
- New: Input Viewer: **Select Used** button added.  This will automatically select inputs and outputs in use in the current profile based on input configuration and mapping data.
- Change: API (State): added a re-entry guard for state changes to abort state changes resulting from a prior state change (causing a loop).
- Change: API (Overlay): a new OCR request will cancel the prior OCR in progress to avoid a potential loop and trigger based on OCR results.
- Change: Control Action: added a control command to stop an OCR action in progress.  This allows a mapping to stop a prior OCR if needed as part of a mapped input.
- Change: UI (options): refactor UI to use updated widgets for consistent look/feel
- Change: UI (inputs): add input filter for lower end systems for a page size of 8.
- Change: Input Viewer: polish to show VJOY devices sorted by the VJOY device number and display hourglass (wait cursor) while updating.
- Fix: API (input viewer): reload device list on device rescan.
- Fix: UI: Device headers could disappear on profile load and bug fix for device icons not showing (this was previously turned off due to a widget issue). Mapped icon is now visible again.
- Fix: API: bug fix in the profile API list_actions that could cause an exception.


### (m77T86):
- Fix: API: reworked the UI thread invoker to eliminate the need for a QT object (this should reduce overhead) and removed parameter limits.
- Fix: UI (overlay): added a missing context parameter to the OBS Overlay UI thread switcher that could cause a hard crash (was unable to reproduce a crash on demand but this is based on the QT documentation as a potential gotcha).
- Fix: UI (input viewer): reworked the axis timeline widget call path to minimize QT context switching.
- Fix: UI (input viewer): resolved an issue where the timeline widget did not close when the trash button is clicked.
- Fix: UI: rework of wait cursor (hourglass) logic to resolve the wait cursor not always indicating a busy status while the UI refreshes or a long running task is executed.
- Fix: API (OSC): resolved an exception in the new OscData model.
- Fix: UI (OSC): resolved an issue where, in highlight mode, an input was no longer selected when the corresponding OSC input is received at design time.
- Fix: UI (OSC): resolved an issue where input filtering by name did not sync with the new pagination feature. Resolved another issue with filtering not always refreshing the matching input list with the new filter API.

### (m77T85A):
- Change: API: general first pass optimizations on m77
- Change: API: refactor of mouse and keyboard output call paths for reduced overhead low level I/O and optimized call paths/waiting.
- Fix: KVM Action: correct hat handling and possible packet loss of keyboard data.
- Fix: API (remoting): resolve serialization of hat position data, keyboard and gamepad and possible out of order processing.
- Fix: UI: Flow layout: streamline and reduce overhead.
- Fix: API: mouse - wake on motion or stop only.


### (m77T85):
- New: Vjoy Remap Action: Stepped axis mode gains a **stepped+PID** mode. In **Stepped** mode, the axis value is immediately set to the step.  In the **Stepped+PID** mode, the axis value smoothly transitions over time to the new step value using a PID controller.  This can be useful in applications where a smooth transition is desired, such as a speed limiter, trim or continuous flap function.
- New: Vjoy Remap Action: stepped modes now show steps on the input slider.
- New: Vjoy Remap Action: stepped modes gain a preset button to select from various stepped presets.
- New: Vjoy Remap Action: stepped axis mode gains as a default **auto step**. Selecting this step will, on profile start, read the current output axis and pick the step closest to the starting position. This is helpful when stopping/starting a profile to keep a previous output position on the axis.
- Change: UI: slider now supports moving handles via the mouse wheel.
- Fix: UI: fixed an issue when a disabled float and integer widgets could be changed via the mouse wheel.
- Fix: UI: fixed an issue with input mapping descriptions not visible, and there is now a distinction made between input description which is dependent on the input, vs mapping description which is a manual entry so they don't conflict with each other.
- Fix: Vjoy Remap Action: fixed an issue with latched keys not aggregating to a single key when using keyboard latching.
- Fix: API (Keyboard): getKey() could return duplicated latched keys.

### (m77T84):
- Change: UI: GEX active profile icon now propagates to the main application in addition to the system tray icon.
- Change: Vjoy Remap Action: Refactor to use new axis input API for UI events.
- Fix: Vjoy Remap Action: Merged axis widget exception if not yet created when the action is in merge axis mode.
- Fix: Vjoy Remap Action: Merged axis repeater does not always update.
- Fix: API: some handlers for vjoy as input did not refactor correctly during last parameter change.
- Fix: UI: system tray icon no longer updates when the profile is active due to a recent activation chain change.
- Fix: UI: resolved a tear-down chain gap that prevented some UI components from being disposed.

### (m77T83):

- New: UI (experimental): custom color theme (this may not presently entirely work as intended as more testing is needed).  This is available under theme options in the UI configuration options and brings up a custom dialog.  Presently a number of color usage descriptions may not make a lot of sense at this point, nor indicate where they are used.  The custom theme can be saved.  A GEX restart is required after making changes.
- New: DOC: New user guide for [Map to Vjoy](https://muchimi.github.io/JoystickGremlinEx/actions/map_to_vjoy_user_guide/)
- New: DOC: New user guide for [Gated Axis Action](https://muchimi.github.io/JoystickGremlinEx/actions/gated_axis_user_guide/)
- New: DOC: New user guide for [Map to Keyboard/Mouse EX Action](https://muchimi.github.io/JoystickGremlinEx/actions/keyboard_ex_user_guide/)
- Change: DOC: started updating the documentation for m77.
- Change: UI: adjusted some light mode colors for improved contrast.
- Change: Input Viewer: Added tooltips to state visualizer buttons - expression states will include their definitions.
- Fix: UI: last input recall fails when no profile exists.
- Fix: API (Keyboard Device): key latching (pressing multiple keys in a shortcut defined as inputs in the keyboard device) may not always trigger depending on the order of the keys (or mouse inputs) pressed due to a change in the keyboard API, as well as changes in the execution engine recognition logic.  This is resolved.
- Fix: Map to Vjoy action: output curve dialog stopped dynamically updating with input changes.
- Fix: API (States): resolved a tear-down logic issue when a state is deleted and calls look for a non existent state while the UI is being updated.
- Fix: API (profile): stop attempting to update devices that are readonly (special devices).


### (m77T82):

- New: Map to VJoy action: stepped axis mode gains a PID mode. PID stands for Proportional-Integral-Derivative controller.  This mode uses an adaptive algorithm commonly found in cruise-control or setpoint applications: in this case, it allows a target value (setpoint) to be designated on an axis, and over time GEX will generate axis output values that drive toward that setpoint using a smooth curve.  The more the current axis value deviates from the target setpoint, the steeper the acceleration curve (the faster the rate of change). The target (setpoint) value is set by the increase/decrease inputs mapped to the action.  The curve is computed dynamically and will smooth out automatically as the output value nears the set point which prevents jerky movements.  The PID mode differs from the other modes in that it takes time and deviation from the new setpoint into consideration when setting the target value, resulting in a smooth output.  Example application: setting a target speed, or setting a trim value.  Default parameters can be changed to change how fast or slow PID algorithm responds.
- New: Map to Vjoy action: ability to set the initial axis value on profile start when using the stepped mode.
- Fix: API (State): ensure default value a state reports is off/released if the state value is not defined yet.
- Fix: API (State): add aliases for older API calls to avoid exception with older references in the UI.
- Fix: API (engine): Refactor execution engine data lookups and shortcut condition logic handling to improve runtime response.
- Fix: UI (Curve Editor): default dialog size should now fit its contents without having to resize.
- Fix: Input Viewer: clear button does not clear state visualizer.

### (m77T81):
- Fix: API: TriggerDict: fix for internal Python copy operation exception depending on  key/value data types and dundar updates for comparison calls.
- Fix: Repeater container: ported to new container API/data model.
- Fix: Config: add Octavi IFR1 to list of modules that can be disabled if not used, which avoids running a monitoring loop if the device is connected but not used.
- Fix: API: low level keyboard/mouse performance pass. Eliminated win32 library, use ctype calls directly.  Mouse wheel move from timers to single scheduler to reduce threads and overhead.
- Fix: API: event handling rework and performance pass to reduce timer usage and blocking loops, reduction in lookups.
- Fix: API: axis input filter rework and performance pass. Move from timers to a single scheduler. EMA code branching streamlining.
- Fix: API: legacy macro engine scheduler rework and performance pass.
- Fix: API (voice): if voice device is disabled, the voice module will not attempt to load voice related inputs from the profile.


### (m77T80):
- New: API: generic data model gains multiple concurrent filters.  Each registered filter type can have its own custom callback to determine if the data in the model is filtered or not.  If no filter is provided, the default filter is used.  This feature enables the data models to support multiple concurrent filters to have different views of the same data while using the same model.
- Change: Input Viewer: State repeater has filters re-enabled and uses the new state filter used in the state device.  The two share the same saved filter profiles for states can be called up in the input viewer. The filter options for states in Input Viewer is a separate set from the one used in the state device.  However they share the same saved filters (if any).
- Change: TempoEx Container: automatic disable log message now indicates which input contains the disabled TempoEx.
- Fix: UI: Device and mapping content disabled while the profile is running. This previously was only disabling some components while still allowing some UI interactions at profile runtime that could impact performance or introduce unexpected out of band changes.
- Fix: LOG: reduced density of forced verbosity some recently modified GEX components avoid spamming the log file with development related diagnostics information.
- Fix: States Device: Filter not always aware of profile states.



[Older change logs](archive_change_log.md)

<div align="right">
  <img src="docs/assets/made-with-gex.png" alt="Made with GEX" width="132">
</div>
