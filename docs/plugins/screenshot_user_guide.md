# ScreenSnapShot User Guide

ScreenSnapShot is an optional GEX plugin module that saves the visible client area of the focused window (such as a game and its overlays) as a PNG image when a GEX input trigger occurs.  This adds the abilty for a profile to take screenshots of the process in focus, usually the game or simulator, including any overlays.  The plugin exposes two mappable inputs, **Screenshot started** and **Screenshot saved**. Both are available from the **ScreenSnapShot** device tab and from **Map Plugin Inputs** in the plugin settings.

## Install the plugin in a profile

1. Find the delivered plugin in `plugins/screenshot` beside `gremlinEx.exe`.
2. Open the profile you want to use or create a new profile and keep GEX in design mode. If using a new profile, save it before looking for the **Plugins** tab as this creates the necessary data files used by the plugins to store its configuration.
3. Open the **Plugins** tab in the device bar, and click **Add Plugin**. The file picker opens in the GEX plugins folder. Open `screenshot`, select `ScreenSnapShot.py`, and click **Open**.
4. Select the plugin's **Default** instance to see **Settings**, **Configure Triggers**, and **Map Plugin Inputs**.

An alternative is to open the distribution demo profile `screenshot_demo_profile.xml` from the same `plugins/screenshot` folder.  This will include the screenshot plugin pre-configured with the binding key **Print Screen (PrtScr)** as the trigger. It saves a PNG to the default screenshot folder and says “screenshot saved” through local text-to-speech.

## Choose where screenshots go

Under **Settings**, click **Browse** beside **Save folder** to select a folder, or type its full path. Leave **Save folder** blank to use the `screenshots` subfolder of the GEX data directory (normally `%USERPROFILE%\Joystick Gremlin Ex\screenshots`). Click **Reveal** to open the destination in File Explorer. GEX creates the folder if needed.

## Bind the capture trigger

1. Click **Configure Triggers** and select **Take screenshot**.
2. Assign the input you want to use.

   | Input | How to bind it |
   | --- | --- |
   | Keyboard | Click **Select Keys** and choose a key or key combination. |
   | Joystick or gamepad | Click **Listen** and press the button. To assign it manually, choose the **Device** and **Input**, then click **Set Binding**. |
   | OSC or MIDI | With the input already configured in GEX, click **Listen** and send the message or operate the MIDI control. You can also pick the configured input with **Device** and **Input**, then click **Set Binding**. |

3. Leave **Mode** set to **All modes** or select the profile mode where the binding should work. Click **OK** to apply the changes.
4. Save the profile. To open the destination from another control while the profile is active, bind **Reveal screenshot folder** in the same dialog and save again.

## Add a start confirmation

1. Click **Map Plugin Inputs** and select **Screenshot started**. This input pulses when a queued capture starts.
2. Add a **Basic** container and a **Play Sound/TTS** action.
3. Choose **AI (Edge-TTS)** as the mode, and enter `Screenshot in progress` in **Text**. Enable **Execute on press** and disable **Execute on release** to hear it once per capture attempt.
4. Close the mapping dialog and save the profile. For voice and playback settings, see the [Play Sound/TTS User Guide](../actions/play_sound_user_guide.md#tts-local).

## Add a spoken confirmation

1. Click **Map Plugin Inputs** and select **Screenshot saved**. This input pulses after GEX successfully writes the PNG.
2. Add a **Basic** container and a **Play Sound/TTS** action.
3. Choose **AI (Edge-TTS)** as the mode, and enter `Screenshot saved` in **Text**. Enable **Execute on press** and disable **Execute on release** to hear it once per saved image.
4. Close the mapping dialog and save the profile. For voice and playback settings, see the [Play Sound/TTS User Guide](../actions/play_sound_user_guide.md#tts-local).

## Test the setup

1. Activate the profile and switch to the mode you selected if the trigger is mode-specific.
2. Focus the game or application you want to capture, use the binding, and keep the window focused until the capture finishes.
3. Open the destination folder and check for a new `gex_*.png` file. If you mapped a confirmation, check that it runs once.

| Symptom | What to check |
| --- | --- |
| The **Plugins** tab is missing | Save the profile and check the device tabs again. |
| `ScreenSnapShot.py` is missing | Start a GEX build that bundles ScreenSnapShot, then open **Add Plugin** and look inside `screenshot`. |
| No PNG appears | Check **Current binding**, the active profile mode, and the destination folder. Retry with the target window focused and a writable folder. Search the GEX system log for `ScreenSnapShot` if the capture still fails. |
| A PNG appears with no spoken confirmation | Check the **Screenshot saved** mapping, verify that **Execute on press** is enabled, and preview the phrase in **Play Sound/TTS**. |
