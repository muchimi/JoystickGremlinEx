---
title: "How to connect to Star Citizen and use the demo panel"
description: "Setup GEX to connect to Star Citizen's telemetry service panel and view the demo panel in a browser."
---

# Star Citizen Setup

## Assumptions

You have Star Citizen installed on the same machine you have GEX installed.  You can login Star Citizen and run it.

This guide is valid for Star Citizen 4.10.3 and CIG may change the options for release 5.x and later.  The documentation will be updated as needed.

This example does not require any connected hardware to the GEX machine.  It sends default keyboard and mouse commands to Star Citizen, and reads data from the Star Citizen telemetry server, and does not include any joystick bindings.

## Environment Variables

Star Citizen requires a pair of environment variables to be setup before you run its launcher.

1. **GRPC_CLIENT_SERVER_ENABLED=true**   This variable enables the telemetry service in the game.
2. (optional) **GRPC_CLIENT_SERVER_ADDRESS=127.0.0.1** or **GRPC_CLIENT_SERVER_ADDRESS=127.0.0.1:2942** This variable defines the telemetry server's IP address and optionally its port number.  The default address is localhost (127.0.0.1) and the default port is **2942**.  This does not need to be set unless you are running the server on a different address or port.  If just changing the port number, use the next environment variable instead.
3. (optional) **GRPC_CLIENT_SERVER_PORT=2942**  This specifies the port number if different from the default **2942**.   This does not need to be set unless your changed the port number.

Here's the [Microsoft guide on how to set environment variables in Windows](https://learn.microsoft.com/en-us/powershell/module/microsoft.powershell.core/about/about_environment_variables?view=powershell-7.6#set-environment-variables-in-the-system-control-panel)

**Important**  The Star Citizen launcher and game must be restarted after you've changed any of these variables.  Note that closing the launcher does not exit the launcher by default as it only gets minimized to the system tray.  It has to be closed and restarted.   You can sign out and sign back into Windows to make sure the changes are active.

## GEX setup

### Ensure the overlay services are enabled

1. check that the overlay module is available in global options (click the cog button in the toolbar).

![options](assets/global_options.png)

2. Check the module is enabled.

![options](assets/modules_setup.png)

3. Restart GEX if you changed options.

### Configure the web server options for the overlay module

1. Select the **modules** page of the global options.
2. Open the GEX options panel and select the **Overlay/Web** tab
3. Ensure **Enable Overlay** is checked.
4. Ensure **Enable Web Services**  is checked
5. (recommended) Check the server running in design mode so you can see your changes "live" from a client browser.

![options](assets/web%20server%20options.png)

**Important** Changes made on this page require a GEX restart.

### Ensure the Overlay/Web device is visible in the device list

Depending on your setup, GEX may not display the Overlay/Web device by default in its device list.  If the tab is not visible, and you have enabled the overlay options in the prior step, and restarted GEX, check the filter settings for the tab.

![check filter](assets/missing_overlay_tab.png)

1. If you do not see the **Overlay/Web** device in the tab list, it may be filtered (hidden).
2. If filtered, open the **Filter** menu and check that the **Overlay/Web** device is checked.


![enable filter](assets/enable_overlay_filter.png)

**Important** The Overlay/Web device is not visible when the **Overlay** module is disabled.

## Locate the example folder

When GEX is installed, examples are placed in the default profile folder.  You can navigate to this folder via the Actions menu, "Open Example Folder...".

![example](assets/open_example_folder.png)

## Load the demo Star Citizen panel profile in GEX

Locate the **Star Citizen Panel** folder in the examples.  From the GEX file menu, open the `star_citizen_panel.xml` profile.

**Important** This profile has a sidecar (companion) file called **star_citizen_panel.json** that must be co-located with the .XML file.  This file contains necessary profile configuration information used by the profile file.  If you copy the example profile to another folder, please make sure you also copy the sidecar files for this profile along with it.

## Note the URL of the GEX web panel server

The URL is displayed on top of the panel page.  You can copy this URL to the clipboard, or you can click the **View in browser** button to open the panel in the local browser.

You can open the panel in multiple clients at once.  The recommended setup is to view the panel from a different computer or phone or tablet so that the panel does not interfere with the game's focus or cause flashing issues.  The local web browser is however recommended when you are designing panels so you can see the changes live as they would appear in a browser.

## Run Star Citizen

For the panel to be interactive and receive telemetry, Star Citizen must be running.  Most of the telemetry data is only active when you are in a ship, ensure you are seated in the pilot ship in the game.

Note that the panels send keyboard commands to the game, those do not use telemetry.  However status lights and readouts (meters) on the panels get their data from the telemetry server in Star Citizen.

## Navigating the demo

The demo includes several panels that you can switch to via the menu at the bottom of each panel.  Not all buttons have default bindings in Star Citizen so it's possible that if you changed default bindings, or if the binding is not mapped, pressing a button will not do anything if the game does not recognize the command.

### Demo panels

- **Star Citizen Telemetry** shows ship status lights and provides quick controls for gear, wings, engines, power, lights, and shields.

    ![Star Citizen Telemetry panel with ship status lights and cockpit buttons](../assets/sc_web_overlay_example.png)

- **Star Citizen Flight Operations** brings flight systems, ATC, and a power allocation knob together on one page.

    ![Star Citizen Flight Operations panel with engine and landing controls and a power allocation knob](../assets/sc_flight_operations.png)

- **Flight Control** includes speed and acceleration limit faders, quantum controls, space brake, and flight assists.

    ![Flight Control panel with speed and acceleration limit faders and quantum controls](../assets/sc_flight_control.png)

- **Power Allocation** provides controls to adjust or reset power allocation and status lamps for ship systems.

    ![Power Allocation panel with engine, weapon, and shield controls](../assets/sc_power_allocation.png)

- **Targeting** groups weapon presets, missile controls, target cycling and pins, and remote turret controls.

    ![Targeting panel with weapons, target selection, and remote turret controls](../assets/sc_targeting.png)

- **Scanning** includes ping, active scan, focus, and navigation through scan contacts and pages.

    ![Scanning panel with ping, scan focus, and contact navigation controls](../assets/sc_scanning.png)

- **Mining** includes fracture and extraction modes, laser controls, consumables, and survey ping.

    ![Mining panel with laser controls, consumables, and survey ping](../assets/sc_mining.png)

### Bindings sent by the demo panels

These are the keyboard and mouse inputs sent by the bundled profile. Keep Star Citizen in the foreground for mouse controls. Page navigation stays within the Web panel, and unassigned controls send no game input.

| Page | Control | Input sent to Star Citizen |
| --- | --- | --- |
| Star Citizen Telemetry | TOGGLE GEAR | `N` |
| Star Citizen Telemetry | TOGGLE WINGS | `Left Alt+K` |
| Star Citizen Telemetry | TOGGLE ENGINES | `I` |
| Star Citizen Telemetry | SET FLIGHT READY | `Right Alt+R` |
| Star Citizen Telemetry | TOGGLE POWER | `U` |
| Star Citizen Telemetry | TOGGLE LIGHTS | `L` |
| Star Citizen Telemetry | TOGGLE SHIELDS | `O` |
| Star Citizen Telemetry | Eject (guard open) | `Right Alt+Y` |
| Star Citizen Flight Operations | Power allocation knob (inner ring counterclockwise) | `Left Alt+F6` |
| Star Citizen Flight Operations | Power allocation knob (inner ring clockwise) | `F6` |
| Star Citizen Flight Operations | Power allocation knob (outer ring counterclockwise) | `Left Alt+F7` |
| Star Citizen Flight Operations | Power allocation knob (outer ring clockwise) | `F7` |
| Star Citizen Flight Operations | Power allocation knob (center press) | `F8` |
| Star Citizen Flight Operations | VTOL | `K` |
| Star Citizen Flight Operations | LANDING GEAR | `N` |
| Star Citizen Flight Operations | LIGHTS | `L` |
| Star Citizen Flight Operations | NIGHT VISION | `Right Alt+L` |
| Star Citizen Flight Operations | MAIN POWER | `U` |
| Star Citizen Flight Operations | FLIGHT READY | `Right Alt+R` |
| Star Citizen Flight Operations | ENGINES | `I` |
| Star Citizen Flight Operations | WINGS | `Left Alt+K` |
| Star Citizen Flight Operations | CALL ATC | `Left Alt+N` |
| Star Citizen Flight Operations | CARGO ATC | `Right Alt+N` |
| Star Citizen Flight Operations | SHIELDS | `O` |
| Star Citizen Flight Operations | Eject (guard open) | `Right Alt+Y` |
| Flight Control | CYCLE MODE HOLD | `B` |
| Flight Control | ENGAGE QUANTUM HOLD | `Left mouse button` |
| Flight Control | SPACE BRAKE | `X` |
| Flight Control | COUPLED | `C` |
| Power Allocation | RESET ALLOCATION | `F8` |
| Power Allocation | Engines allocation decrease | `Left Alt+F6` |
| Power Allocation | Engines allocation increase | `F6` |
| Power Allocation | Weapons allocation decrease | `Left Alt+F5` |
| Power Allocation | Weapons allocation increase | `F5` |
| Power Allocation | Shields allocation decrease | `Left Alt+F7` |
| Power Allocation | Shields allocation increase | `F7` |
| Targeting | AIM TYPE | `Right Alt+G` |
| Targeting | GIMBALS | `G` |
| Targeting | PREV PRESET | `Mouse wheel up` |
| Targeting | NEXT PRESET | `Mouse wheel down` |
| Targeting | NEXT MISSILE | `Mouse wheel down` |
| Targeting | SALVO + | `G` |
| Targeting | RESET SALVO | `Left Alt+G` |
| Targeting | IN VIEW | `T` |
| Targeting | ATTACKER | `4` |
| Targeting | HOSTILE | `5` |
| Targeting | FRIENDLY | `6` |
| Targeting | ALL TARGETS | `7` |
| Targeting | UNLOCK | `Left Alt+T` |
| Targeting | NEXT SUB | `R` |
| Targeting | RESET SUB | `Left Alt+R` |
| Targeting | PIN 1 | `Left Alt+1` |
| Targeting | PIN 2 | `Left Alt+2` |
| Targeting | PIN 3 | `Left Alt+3` |
| Targeting | LOCK PIN 1 | `1` |
| Targeting | LOCK PIN 2 | `2` |
| Targeting | LOCK PIN 3 | `3` |
| Targeting | CLEAR PINS | `0` |
| Targeting | PING (HOLD) | `Tab` |
| Targeting | EXIT REMOTE | `Y` |
| Targeting | PREV TURRET | `A` |
| Targeting | NEXT TURRET | `D` |
| Targeting | RECENTER (HOLD) | `C` |
| Targeting | GYRO | `E` |
| Targeting | MOUSE MODE | `Q` |
| Scanning | SCAN MODE | `V` |
| Scanning | PING HOLD | `Tab` |
| Scanning | SCAN HOLD | `Left mouse button` |
| Scanning | FOCUS - | `Mouse wheel down` |
| Scanning | FOCUS + | `Mouse wheel up` |
| Scanning | PREV CONTACT | `Right Ctrl+Up Arrow` |
| Scanning | NEXT CONTACT | `Right Ctrl+Down Arrow` |
| Scanning | PREV CONTACT PAGE | `Right Ctrl+Left Arrow` |
| Scanning | NEXT CONTACT PAGE | `Right Ctrl+Right Arrow` |
| Scanning | PREV SCAN PAGE | `Up Arrow` |
| Scanning | NEXT SCAN PAGE | `Down Arrow` |
| Scanning | PREV TAB | `Left Arrow` |
| Scanning | NEXT TAB | `Right Arrow` |
| Mining | INDUSTRIAL MODE | `M` |
| Mining | FRACTURE / EXTRACT | `Left Alt+Left mouse button` |
| Mining | LASER ON / OFF | `Left mouse button` |
| Mining | CONSUMABLE 1 | `Left Alt+1` |
| Mining | CONSUMABLE 2 | `Left Alt+2` |
| Mining | CONSUMABLE 3 | `Left Alt+3` |
| Mining | PERMANENT MOD | `Left Alt+4` |
| Mining | PING HOLD | `Tab` |

| Symptom | Check |
| --- | --- |
| The PC browser cannot open the panel | Check **Enable web services**, the server status, and the configured port. If a different application uses that port, use **Find available port** and copy the new URL. |
| It works on the PC only | Check the LAN address, the Private-network firewall rule, and whether guest Wi-Fi isolates devices. |
| The panel displays but buttons do nothing | Check **Interactive**, activate the profile, and verify the button’s binding and mapped action. |

Keep the server on a trusted LAN. GEX serves the panels over HTTP without a sign-in or PIN. [Firewall setup and manual rule](../web_overlay_user_guide.md#allow-http-through-windows-firewall) · [Web overlay troubleshooting](../web_overlay_user_guide.md#troubleshooting)
