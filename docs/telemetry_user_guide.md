---
title: "MSFS SimConnect and Star Citizen Telemetry"
description: "Build an MSFS or Star Citizen telemetry dashboard in GremlinEx. Use live data in cockpit gauges and Web panels, trigger sounds, and configure mapping conditions."
---

# MSFS SimConnect and Star Citizen Telemetry { #game-telemetry-user-guide }

GremlinEx reads Microsoft Flight Simulator (MSFS) telemetry through SimConnect and Star Citizen telemetry through the game’s local integration. Use a value to drive a Web instrument, trigger a profile action when it changes, or allow an action only while a condition is true.

## Connect a supported game

| Integration | Start here | Example data |
| --- | --- | --- |
| **Microsoft Flight Simulator 2020 or 2024** | Enable **SimConnect (MSFS)** in **Options → Modules**. Start the simulator and load an aircraft. Verify the SimConnect connection from **SimConnect Options** or **Map to SimConnect**. Use the optional WASM module for calculator expressions and supported LVar access. | Indicated airspeed, altitude, gear extension, and on-ground state. |
| **Star Citizen** | Follow the Star Citizen guide to enable its local gRPC server. In GEX, enable **Star Citizen** and check the **Star Citizen** tab for a connected status and a vehicle snapshot. Enter the pilot seat and use **Configure… → Refresh Telemetry Inputs** when the profile needs the active build’s schema. | Landing gear, lights, power, and other fields the current game build and vehicle expose. |

[SimConnect setup](actions/simconnect_configuration_user_guide.md#enable-simconnect-and-save-your-profile) · [Star Citizen telemetry setup](devices/star_citizen_user_guide.md#enable-telemetry-on-windows)

![Star Citizen telemetry tab showing the status area, search, Configure, and Filter Inputs](assets/star-citizen-device-controls.png)

Current hardware readings and frame rate use their own Counter dataset choices. Use **FPS** for PresentMon frame rates and choose CPU or GPU datasets for available hardware metrics. [Counter and frame-rate setup](obs_overlay.md#counter)

## Show a live reading on an overlay

1. Make a Web or desktop overlay page and add a **Counter**. Under **Datasets**, add a row and select **Telemetry (OSC)**.
2. Choose **MSFS** as the module and **Indicated airspeed** as the command. Choose **Argument 1**, which carries the reading in knots. For Star Citizen, choose a command exposed by the current vehicle, such as landing gear state.
3. Save and activate the profile, open the overlay, and move or fly the aircraft. A Counter shows **n/a** when the feed is unavailable or stale. For a needle gauge, map the same numeric data and set the gauge’s input range in the units published by the command.

![Dark-mode telemetry command picker showing the MSFS indicated airspeed address and its knots argument](assets/telemetry-command-picker-dark.png)

[Counter datasets and binding options](obs_overlay.md#counter) · [Gauge bindings](gauge_designer_user_guide.md)

## Trigger an action or check a value

- **For an event**, enable the **OSC** module, open **OSC → Add Telemetry**, and choose the module and command. Use **Trigger** as the action mode. Set a rule such as **Gate crossed (high to low)** on a numeric argument, then attach a **Play Sound/TTS** or other action to the resulting input. Activate the profile and move through the threshold in both directions to verify when it fires.
- **For a condition on another input**, add **Telemetry Condition** to that mapping, choose **GEX telemetry**, and select the command and argument. For example, allow a joystick button’s action only when the simulator reports the aircraft on the ground.
- **For Star Citizen’s built-in vehicle buttons**, use the **Star Citizen** tab directly. For example, map **Landing gear — deploying** to a short cue, or use a held state when the mapping needs both press and release behavior.

The catalogue supplies the address and describes each argument. Game integrations publish internally, so **OSC → Add Telemetry** needs no external OSC sender. [OSC trigger setup](devices/osc_device_user_guide.md#configure-triggers) · [Telemetry conditions](usage.md#telemetry-and-osc-conditions) · [Star Citizen input choices](devices/star_citizen_user_guide.md#choose-the-right-input)

![Telemetry Condition editor showing a telemetry source, command picker, and comparison settings](assets/telemetry-condition-editor.png)

## Manage the profile’s data points

Open **Profile Options → Telemetry…** or use **Profile telemetry settings** on the OSC tab. Confirm the changes and save the profile. A point used by an OSC mapping or overlay stays enabled. To trim a profile’s subscriptions, check every mode and overlay page for references. MSFS skips disabled points in requests. Star Citizen filters decoded states within GEX.

If no value arrives, check the game connection first. Then check the module, command, argument number, and current vehicle or aircraft. For a mapping that previews the reading but never runs its action, check the profile’s activation and the trigger or condition.
