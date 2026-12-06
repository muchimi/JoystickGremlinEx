# Quick start: Record and edit a macro

A **Macro** action records or replays individual events such as key presses, mouse clicks, pauses, and controller output. Start with a macro that types **ab** in a blank text editor.

## Build a macro by hand

1. Stop the profile and choose an unused trigger on a joystick, keyboard, or Loopback device. Add a **Basic** container and a **Macro** action.
2. Leave **Execute macro on → Press** enabled, clear **Release**, and set **Repeat Mode** to **None**. Leave **Stop on release** off so a quick tap gives the macro time to finish.
3. Click **Add a new action** on the macro toolbar. GEX inserts a Pause you can change with the selected entry’s action type. Choose **Keyboard** under **Step Action**, click the key field, and select **A**. Set the entry to **Press**, then use **Add Release** to insert the matching release.
4. Add a **Pause** of **0.25 seconds**, then add separate **B** press and release entries. Select any entry to edit it, or drag entries into order.
5. Save and activate the profile, focus a blank text editor, and press the trigger once. It should type **ab**. Keep a release entry for each key you press, including modifiers.

![Dark-mode Macro editor showing A press and release, a 0.25-second pause, and B press and release](../assets/macro-keyboard-steps-dark.png)

![Dark-mode Macro editor with the pause selected and the timing fields visible](../assets/macro-pause-dark.png)

## Record instead of entering each event

1. In the macro toolbar, enable **Record keyboard events** and turn off the device types you don’t need. Enable **Record pauses between actions** only if the time between your inputs matters.
2. Click **Start/Stop recording**, press and release the keys, then click the same control again. Review the entries and remove incidental inputs or long pauses before saving.
3. Use **Count** under **Repeat Mode** for a set number of repetitions, **Hold** to repeat while the trigger stays down, or **Toggle** to start and stop repeating with successive presses. Test with **None** first.

The toolbar buttons are icon-only. Hover over them for the tooltips. **Auto-restart** starts over on a new trigger while the macro is already running. **Stop on release** interrupts playback when the trigger is released.

## Choose between Macro and Sequence

| Use | Macro action | Sequence container |
| --- | --- | --- |
| A recorded keyboard or mouse routine | Records and edits the individual events and their pauses. | Can run a recorded Macro inside a step. |
| A shortcut, spoken message, and state update in order | Uses the event types built into the Macro editor. | Each step can run regular GEX actions, including **Map to Keyboard/Mouse Ex**, **Play Sound/TTS**, and **Map to State**. |
| Repeat or advance a command routine | Repeats the event list with Count, Toggle, or Hold. | Adds per-step timing, Step mode for one step per trigger, loops, and randomized Wiggle behavior. |
| Timing and conditions on individual parts | Edit the raw press, release, and pause entries. | Configure a step’s timing and apply ordinary GEX conditions to the actions inside it. |

Sequence is usually easier to maintain when you can describe the workflow as named steps. For example, send a simulator shortcut, wait for a delay, speak a confirmation, then set a state. Use **Map to Keyboard/Mouse Ex** for a single shortcut and reserve **Macro** for parts that benefit from recording or precise event-level editing. [Sequence User Guide](../containers/sequence_user_guide.md#create-your-first-sequence) · [Send one shortcut](../actions/keyboard_ex_user_guide.md#send-one-shortcut)

![Sequence editor with a list of steps and editable actions in the selected step](../assets/sequence-editor-setup.png)
