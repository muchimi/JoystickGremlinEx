# OpenTrack

1. In the profile’s **Plugins** tab, choose **Add Plugin**, then select `opentrack/OpenTrack.py` from the delivered plugins folder. The **OpenTrack installed** module condition reports whether the current profile contains the plugin.
2. In OpenTrack, select **UDP over network** as the output and set the destination to `127.0.0.1:4242`. If that port is in use, set the matching **UDP port** in the plugin’s **Settings** before activating the profile.
3. Select the **OpenTrack** device tab or **Map Plugin Inputs** in the plugin settings. Choose an axis and add containers and actions. Activate the profile and start tracking in OpenTrack. The six axes are X, Y, Z, Yaw, Pitch, and Roll. GEX maps ±50 cm of translation and ±180° of rotation to the full axis range. The UDP pose protocol carries six axes and exposes zero buttons.

If OpenTrack is closed when you activate a profile, GEX offers to open it. For a portable or custom installation, select `opentrack.exe` when prompted. Save the profile to keep the executable location, UDP port, and shortcuts for future launches. [OpenTrack UDP protocol](https://github.com/opentrack/opentrack/wiki/UDP-Protocol)

## Enable or disable tracking from a profile

1. Enable the **OSC** module in GEX.
2. In OpenTrack, configure separate global keyboard shortcuts for **Start tracking** and **Stop tracking**, such as `Ctrl+Shift+F9` and `Ctrl+Shift+F10`. Enter the same shortcuts in the OpenTrack plugin’s **Settings**.
3. Add a **Map to OSC** or **Map to OSC Ex** action. Set **Target IP** and **Target Port** to the GEX OSC listener address and port. Send `/opentrack/enable` to start tracking or `/opentrack/disable` to stop it. Send either command with no arguments or a single press value of `1`. External OSC clients can send the same commands to that listener.

[OpenTrack shortcuts](https://github.com/opentrack/wiki/blob/master/opentrack-Shortcuts-descriptions.md) · [Map to OSC](../actions.md#map-to-osc)
