# TempoEx User Guide

TempoEx assigns separate actions to a quick tap, a hold, and a double tap of the same button or hat switch. Each gesture can run a group of GremlinEx actions.

## Set up a button or hat

1. Select a joystick button or hat in the GEX profile editor.
2. Choose **TempoEx** in the **Container** dropdown and click the adjacent **Add** button.

    ![GEX container selector with TempoEx selected and the blue plus Add button outlined.](../assets/tempoex-container-selector.png)

3. Under **Short Press Action Sets**, **Long Press Action Sets**, or **Double Tap Press Action Sets**, choose an action in the dropdown next to the gesture name and click **Add** on that row. Each group runs when TempoEx recognizes its gesture.
4. Set **Activate On** and the timing fields. Choose **on release** for double taps or **on press** for a short/long mapping that should start the long action while you hold the button.

    ![TempoEx editor with the timing fields at the top, on release selected, and the Add button outlined for each of the three gesture groups below.](../assets/tempoex-editor-setup.png)

5. Activate the profile and test each assigned gesture on the button.

## Timing and activation

| Setting | Default for a new container | What it controls |
| --- | --- | --- |
| **Long Press Delay (ms)** | 500 ms | How long you hold the button before it qualifies as a long press. |
| **Double-Tap Delay (ms)** | 250 ms | How much time you have from releasing the first tap to pressing the button again. |
| **Autorelease Delay (ms)** | 250 ms | How long TempoEx waits before sending a release event to actions it triggered with a timed press. |
| **Activate On** | **on release** | When the long action starts and whether double taps are available. |

| Gesture | **on press** | **on release**, with double tap configured |
| --- | --- | --- |
| Short press | Runs when you let go before the long-press threshold. | Runs after you let go and the double-tap window expires. |
| Long press | Starts when you reach the threshold while holding the button. Letting go sends the action release. | Runs when you let go after holding past the threshold. |
| Double tap | Unavailable. | Press again within the window and release the second tap to run the double-tap group. The pending short action is canceled. |

To enable double taps, select **on release**, add a Double Tap action, and set **Double-Tap Delay** shorter than **Long Press Delay**. A longer double-tap window makes double taps easier and adds the same amount of wait time to each single tap.

TempoEx sends a press event to the chosen action group even when it recognizes the gesture after you release the physical button. **Autorelease Delay** schedules the matching release for short presses, double taps, and long presses in **on release** mode. Keep this delay above zero for actions that need a press and a release. A long press in **on press** mode uses the physical button release instead.

## Try all three gestures

This example types a different letter for each gesture so you can verify the mapping in a blank text editor.

1. Select **on release** and use **500 ms** for Long Press, **250 ms** for Double-Tap, and **250 ms** for Autorelease.
2. Add a **Map to Keyboard/Mouse Ex** action to each group. In each action, click **Select…** to choose its key. Assign `A` to Short Press, `B` to Long Press, and `C` to Double Tap.
3. Set **Output Mode** to **Pulse Single** and **Duration (ms)** to `100` on each action. Enable **Execute on press** and clear **Execute on release** so each gesture types one letter. [Map to Keyboard/Mouse Ex setup](../actions/keyboard_ex_user_guide.md#create-your-first-mapping)

    ![Short Press action with A selected, Pulse Single enabled, the duration set to 100 ms, Execute on press checked, and Execute on release cleared.](../assets/tempoex-keyboard-example.png)

4. Activate the profile and focus a blank text editor. Pause briefly between tests so the previous action can finish.

| Try this | Expected result |
| --- | --- |
| Tap once and wait. | `a` appears after about 250 ms. |
| Hold for about 700 ms, then release. | `b` appears when you release. |
| Tap twice, starting the second tap within 250 ms of the first release. | `c` appears when you release the second tap. |

## Send taps and holds to different vJoy hats

Select the whole-hat row and add **TempoEx**. Add **Virtual Remap** to **Short Press** and choose a virtual hat. Add another **Virtual Remap** to **Long Press** and choose a different virtual hat. Select **on press** and keep **Autorelease Delay** above zero.

A quick tap sends the direction to the short-press output, which centers after the autorelease delay. A hold moves the long-press output when the threshold is reached. That output follows direction changes until you center the physical hat. Choose **on release** to send a pulse when you let go instead.

To time a single direction, add **TempoEx** to its [hat position button](../devices/joystick_gamepad_user_guide.md#map-individual-hat-positions). Moving to another direction ends the hold immediately, even if the hat never passes through center.

## Troubleshooting

| Symptom | What to check |
| --- | --- |
| Double tap runs the short action. | Confirm **on release** is selected, the Double Tap group has an action, and the second press begins within the configured window. Keep that window shorter than the long-press delay. |
| An output stays pressed after a tap. | Check that **Autorelease Delay** is above zero and the action handles the release event. |
| A one-shot command runs twice. | Check whether the action responds to both the press and release events. For a single keyboard pulse, use **Execute on press** only. |

TempoEx displays chain controls, but the current execution graph puts each gesture’s actions in one action set. For a mapping that advances through separate steps on successive triggers, use [Sequence in Step mode](sequence_user_guide.md#step-advance-once-per-trigger).
