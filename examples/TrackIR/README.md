# TrackIR example custom user plugin

This source-only example lives under `examples/TrackIR` and is separate from GEX’s delivered plugins.  The code provided here is for illustrative purposes only.  Usage of the NaturalPoint API is subject to the NaturalPoint EULA and terms and conditions.

 It reads the six head pose axes from a separately installed NaturalPoint TrackIR 5 client. It uses the same **Plugins** workflow as ScreenSnapShot. Adding the plugin creates a **TrackIR** device tab with all six inputs. **Map Plugin Inputs** in the plugin settings opens the same mappings.

## Prerequisites

- A GEX build that supports plugin device tabs and plugin axis inputs.
- [NaturalPoint TrackIR 5 software](https://www.trackir.com/downloads/) and supported TrackIR hardware on Windows.
- A TrackIR developer profile ID that NaturalPoint authorizes for this use. Ask NaturalPoint to confirm the terms for using. NaturalPoint documents ID 1000 as its SDK test title. Use it only for SDK testing covered by your terms.[Developer registration](https://www.trackir.com/developers/) · [TrackIR SDK EULA](https://www.trackir.com/sdkeula)

The example contains original Python code based on NaturalPoint's public API reference. The installed TrackIR client remains subject to NaturalPoint's terms. The example uses the standard pose API for authorized titles and ships no NaturalPoint DLLs, SDK source, or redistributables. [Implementation reference](https://docs.trackir.com/trackir-sdk/implementation) · [Pose data reference](https://docs.trackir.com/trackir-sdk/trackir-data)

## Install and map the axes

1. Install and open **TrackIR 5**. Confirm the TrackIR preview follows your head before starting a GEX profile.
2. Open your GEX profile and stop it for editing. Go to **Plugins**, click **Add Plugin**, and select [TrackIR.py](TrackIR.py). Keep the Python file at a stable path because the profile references it.
3. Select the **TrackIR** plugin instance. In **Settings**, enter your authorized **TrackIR developer profile ID**.
4. Open the **TrackIR** device tab. You can also reach it through **Map Plugin Inputs** in the plugin settings. Select **X**, **Y**, **Z**, **Yaw**, **Pitch**, or **Roll** and add containers and actions as you would for a joystick axis. Save the profile and activate it.
5. Check **Settings** for the connection status. GEX looks for the 64-bit client DLL using the TrackIR registry entry and standard TrackIR install folders.

The axes preserve the direction reported by TrackIR and are normalized to −1 through +1. If fresh tracking frames stop arriving, the plugin centers the axes after about three quarters of a second and resumes when valid frames return. Use one TrackIR instance per GEX process.

If the plugin cannot find or verify the client, start the official TrackIR 5 app and reactivate the GEX profile. If the application ID is rejected, confirm the title registration with NaturalPoint and run **Game Updates** in TrackIR. [NaturalPoint troubleshooting](https://docs.trackir.com/trackir-sdk/solutions-to-common-problems)
