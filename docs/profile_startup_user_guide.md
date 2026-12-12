# Profile Startup and States User Guide

Startup can set the profile’s active mode, initialize output values, and run actions once. States are named on/off values you can initialize at startup and use throughout the profile for conditions, indicators, and follow-on actions.

## Choose the startup mode and initial values

1. Open **Profile Settings** and set **Profile Start Mode** to the mode the profile should activate in. Save the profile. If **Restore last mode on start** is enabled in **Profile Options**, the previous runtime mode takes priority over the fixed startup mode.
2. For named flags, open the **State** tab and configure startup values. For example, initialize **aux_lights** off if the profile should start with that control layer inactive. Ordinary states can store an assigned value. Expression states calculate their value from their inputs.
3. For a named virtual **Loopback** input, use its startup values to initialize the button, axis, or hat. For a mapped output, check the action’s **Start Sync Mode** or startup setting and choose whether it should follow hardware, use a fixed default, or ignore the input until it changes.

![Profile Settings showing the Profile Start Mode selector and other profile-level settings](assets/gex-profile-settings.png)

[Set State startup values](devices/state_device_user_guide.md#set-the-startup-values) · [Set Loopback startup values](devices/loopback_device_user_guide.md#set-startup-values) · [Virtual Remap startup behavior](actions/map_to_virtual_user_guide.md#startup-state)

## Run a mapping when the profile starts

1. Stop the profile and open the **Mode/Profile** device tab. Select **Profile start**. This event applies to the profile, regardless of the startup mode.
2. Add a **Basic** container and an action. For a quick test, use **Play Sound/TTS** with a short WAV or a generated phrase such as “Profile ready.” Enable **Execute on press** and clear **Execute on release** so the event fires it once.
3. Save and activate the profile. Confirm that the sound plays once. Stop and activate again to repeat the test.
4. Use **Profile stop** for a mapping that belongs at deactivation. To act when entering or leaving a particular mode, select that edit mode and use **Mode Activate** or **Mode Deactivate** on the same tab.

![Dark-mode Mode/Profile input panel with Profile start, Profile stop, and the current mode’s activation and deactivation rows](assets/profile-mode-events-dark.png)

Start and stop actions are useful for audible cues, selecting default layers, and clearing flags. Use an action’s startup synchronization when its output should reflect a held switch or a live physical axis. [Sound cues](actions/play_sound_user_guide.md#create-your-first-sound-mapping) · [Profile modes](usage.md#profile-modes)

## Use a state to control a mapping or panel

1. On the **State** tab, create an ordinary state named **aux_lights**. Set its startup value to Off.
2. On the hardware switch or panel input that should control it, add **Map to State** and select **aux_lights**. Choose the behavior in the [switch mapping example](actions/map_to_state_user_guide.md#follow-a-switch-or-held-button) for the kind of input you have.
3. Use the state in a **State condition** to enable an action, or bind an overlay indicator to it. To run another action when the state changes, map that action directly on the **State** tab.
4. For rules that combine several flags, create an **expression state**. For example, combine “system ready” and “lights selected” before showing an active indicator or allowing a command.

![State editor showing the settings for an ordinary named state](assets/state_device_editor_normal.png)

[Create and combine states](devices/state_device_user_guide.md#create-an-expression-state) · [Run actions on state changes](devices/state_device_user_guide.md#run-actions-when-a-state-changes) · [Bind an overlay widget](obs_overlay.md#bindings)

## Check startup behavior

![Dark-mode Profile Options showing Restore last mode on start and the Start Mode selector](assets/profile-options-startup-dark.png)

Watch the active mode and inspect your state or virtual output immediately after activation, before touching the hardware. If an output changes again when you move the control, check the relevant mapping’s synchronization settings. If a startup cue runs twice, review the action’s press and release settings and check whether the same cue is also attached to **Mode Activate**.
