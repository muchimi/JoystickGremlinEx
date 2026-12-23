# SpaceMouse inputs

The experimental Space Mouse module presents supported 3Dconnexion controllers as six axes plus the buttons reported by the device. Translation uses X, Y and Z. Rotation uses roll, pitch and yaw.

## Set up a camera control

1. Connect the device and enable **Space Mouse** in **Options → Modules**. Restart if prompted and select the device tab.
2. In **Input Viewer**, push the cap sideways, lift it and twist it in turn. Identify the axes that move and check their direction when you release the cap.
3. Select the twist axis and add a **Basic** container with [Virtual Remap](../actions/map_to_virtual_user_guide.md). Send it to an unused virtual axis and bind that axis to camera yaw in the game.
4. Add pitch and translation one at a time. Map a spare button to the game’s camera reset shortcut.
5. Save and activate the profile. Check each direction separately, then combine rotation and translation.

If a slight touch moves the camera, adjust the [response curve](../curve_editor_user_guide.md) near neutral. If the device tab is missing, check **Order Devices** and the [input panel settings](../input_panel_user_guide.md). For camera movement driven by a head tracker, see [OpenTrack](opentrack_user_guide.md).
