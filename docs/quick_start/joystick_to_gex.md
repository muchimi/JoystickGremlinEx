---
title: "Map a Windows Joystick or HOTAS to a Virtual Joystick"
description: "Set up a Maestro virtual joystick, map a physical joystick or HOTAS to it in GremlinEx, and test the output before binding it in a game."
---

# Map a Windows Joystick or HOTAS to a Virtual Joystick { #quick-start-map-a-joystick-to-a-gex-device }

Use GremlinEx to map a physical stick’s X axis to the X axis of a GEX Maestro virtual joystick. The same setup works for HOTAS button mapping. Test the virtual output before binding it in the game. To map a joystick button to a keyboard shortcut, use [Map to Keyboard/Mouse Ex](../actions/keyboard_ex_user_guide.md#create-your-first-mapping).

## Make the virtual joystick available

1. Start the **GEX Maestro Bridge** service on the computer where the game runs. In GEX, enable **Maestro** under **Options → Modules**.
2. Open **Tools → Maestro Devices…** and use **Refresh Devices** to connect to the configured bridge. Select a virtual joystick such as **gex-1**. If the list is empty, check the service host and port or create a joystick with **New Device** or **Presets…**.
3. Confirm the joystick is **Active on host**, check **Include in Gremlin**, and click **Apply to Gremlin**. For the first test, use a joystick with an X axis. [Maestro connection and device setup](../actions/map_to_vjoy_user_guide.md#choose-a-virtual-output-device)

## Map and test one axis

1. Open a profile and keep it stopped while you edit. Select the tab for the **physical** joystick, move its X axis to identify the input, and select that input.
2. Add a **Basic** container and a **Virtual Remap** action. Set **Mode** to **Axis**, choose **Absolute**, select **gex-1** under **Device**, and choose **X** under **Output**.
3. Save and activate the profile. Move the stick and watch the virtual joystick in **Input Viewer**. Test center and both ends of travel. If the virtual axis moves in the opposite direction, return to the action and check **Reverse Axis**.
4. In the game’s controls, bind the virtual joystick’s X axis. If the game also binds the physical axis, remove the duplicate binding or use HidHide to control which device the game sees. [Virtual controller troubleshooting](../usage.md#troubleshooting)

![Virtual Remap’s Axis mode with an Absolute mapping to the X axis of gex-1](../assets/virtual-remap-absolute.png)

The same workflow works for a trigger button. Select the physical trigger, add **Virtual Remap**, choose **Button (Hold)**, and pick a virtual button. [Map buttons and shape axes](../actions/map_to_vjoy_user_guide.md#map-buttons) · [Apply an output curve](../actions/map_to_vjoy_user_guide.md#apply-an-output-curve)
