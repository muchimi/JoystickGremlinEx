---
title: "Migrate a vJoy Profile to a Maestro Virtual Joystick"
description: "Use GremlinEx Remap Profile Device to move an existing vJoy profile to a Maestro virtual joystick and test the converted mappings."
---

# Migrate a vJoy Profile to a Maestro Virtual Joystick { #quick-start-convert-a-vjoy-profile-to-gex-devices }

GEX Maestro Bridge is a vJoy alternative for virtual joysticks. Use **Remap Profile Device…** to migrate a saved vJoy profile to a Maestro virtual joystick. The mapper preserves control numbers and migrates saved virtual output startup values.

## Prepare a matching output

1. Stop the profile. Copy its XML and any same-named companion JSON before beginning. Work from a copy if you want to keep the original profile ready to use.
2. In **Tools → Maestro Devices…**, make a virtual joystick available in GEX. Use a Maestro joystick with axes, buttons, and hats arranged like the vJoy output. For **vJoy 1**, a compatible **gex-1** joystick is the usual starting point. Match the axes, buttons, and hats used by the profile. For example, a profile that sends **Button 40** needs a target with at least 40 buttons. Prepare a separate target for each vJoy output you want to migrate. [Set up a GEX virtual joystick](joystick_to_gex.md#make-the-virtual-joystick-available)

## Apply the conversion

1. Open the profile you want to convert. Choose **Tools → Remap Profile Device…**.
2. In **Output devices**, find **vJoy 1** under **Output device / saved identity**. Choose **gex-1** under **Target output device**, then check **Apply** on that row. Repeat for any other vJoy outputs.
3. Review **Input devices** before applying. Clear the selection on any input row you intend to keep. Use the input rows only if you also need to replace a controller that appears as a profile input.
4. Read the preview at the bottom. Confirm the target has all the controls used by the profile. If you selected the same target for multiple outputs, give each output its own device.
5. For an output-only conversion, use the output preview and the enabled **Apply and Reload** button to verify the selection. Click **Apply and Reload**, then confirm. GEX saves the current edits, backs up the profile, and reloads the replacement mappings.

![Remap Profile Devices with the vJoy 1 output selected for replacement by gex-1 and the change shown in the preview](../assets/quick-start-remap-profile-devices.png)

## Verify in GEX and in the game

Open a converted **Virtual Remap** action and verify the **Device** and **Output**. Activate the profile and test at least one mapped control per converted device. Check any startup values, modes, or conditions that matter to your setup.

Games can store bindings against the old vJoy device identity. Reassign those controls in the game to the new virtual joystick if necessary. If a profile mapping still points to vJoy, check the mapper’s preview and inspect the remaining action or binding. [Virtual controllers and troubleshooting](../usage.md#virtual-controllers)
