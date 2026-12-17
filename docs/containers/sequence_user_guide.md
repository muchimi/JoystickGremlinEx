# Sequence Container — User Guide

The **Sequence** container runs groups of GremlinEx actions as a series of steps. Use it for a command sequence, a loop, one step per trigger, or a random choice of commands. Each step can contain one or more actions, including a [Macro](../use_cases_and_solutions.md#choose-between-macro-and-sequence).

The container controls when steps receive press and release events. The actions inside each step determine the actual output, such as a keyboard shortcut, a virtual joystick button, an OSC message, or a sound.

## Contents

- [Before you start](#before-you-start)
- [Create your first sequence](#create-your-first-sequence)
- [Add and arrange steps](#add-and-arrange-steps)
- [Import and export sequence text](#import-and-export-sequence-text)
- [Choose an execution mode](#choose-an-execution-mode)
- [Restart on a new trigger](#restart-on-a-new-trigger)
- [Choose a run pattern](#choose-a-run-pattern)
  - [Normal: run once](#normal-run-once)
  - [Toggle: start and stop a loop](#toggle-start-and-stop-a-loop)
  - [Loop: run while pressed](#loop-run-while-pressed)
  - [Wiggle: vary the steps and timing](#wiggle-vary-the-steps-and-timing)
  - [Step: advance once per trigger](#step-advance-once-per-trigger)
- [Choose the triggering event](#choose-the-triggering-event)
- [Set step timing and repetition](#set-step-timing-and-repetition)
  - [Sequence timing](#sequence-timing)
  - [Per-step repeat options](#per-step-repeat-options)
- [Set startup and resume behavior](#set-startup-and-resume-behavior)
- [Conditions and action behavior](#conditions-and-action-behavior)
- [Runtime settings](#runtime-settings)
- [Worked examples](../use_cases_and_solutions.md#sequence-examples)
  - [Send two virtual button commands in order](../use_cases_and_solutions.md#send-two-virtual-button-commands-in-order)
  - [Toggle a repeating sequence](../use_cases_and_solutions.md#toggle-a-repeating-sequence)
  - [Choose one random command](../use_cases_and_solutions.md#choose-one-random-command)
  - [Cycle commands one press at a time](../use_cases_and_solutions.md#cycle-commands-one-press-at-a-time)
- [Troubleshooting](#troubleshooting)

## Before you start

Have a profile containing the source input and a way to observe the output. For virtual joystick output, use the input viewer or a joystick monitor before testing in a game.

The container declares support for **joystick buttons and hats**. Configure a hat's virtual-button activation directions so it supplies a pressed/released state. Other input types depend on how the surrounding input configuration presents them; do not assume Sequence can be added directly to a raw axis.

For the first test, use a button, two simple actions, execution on press only, and **Normal (run once)** mode. Keep mode-changing actions outside the sequence: runtime settings can delay a mode change or terminate the running sequence.

## Create your first sequence

1. Select the profile mode and source input.
2. Choose **Sequence** in the **Container** selector and add it.
3. Select an action in the container's action selector and click **Add Step**. Configure its output.
4. Add a second step with another easy-to-observe output.
5. Select **Normal (run once)** under **Run pattern** and **Concurrent** under **Execution mode**.
6. Enable **Execute on press**, disable **Execute on release**, and leave **Continue on trigger reset** enabled.
7. Set **Step Autorelease delay (ms)** to `125` and **Step Interval Delay (ms)** to `300` for the initial test.
8. Save and start the profile. Press the source once and observe the two outputs in order.

![Sequence editor with Normal selected, a 300 ms interval, a 125 ms autorelease, and the Add Step button highlighted above the Step 1 controls.](../assets/sequence-editor-setup.png)

These timing values are examples. They give the target application time to detect each command and make the step order easy to see.

## Add and arrange steps

A step is an action set, displayed as **Step 1**, **Step 2**, and so on.

- **Add Step** creates a new step containing the selected action.
- Use a step's own action controls to add more actions to that step.
- Use the up, down, top, and bottom controls to change the step order.
- Use the step's delete control to remove it.
- Configure each step's **Repeat Mode** and timing options separately.

Put commands in separate steps when their order or spacing matters. Actions grouped in one step receive the same synthetic press/release cycle; the normal action execution rules still apply within that group.

Recheck repeat counts and timing after reordering or deleting steps. The current implementation stores these options by step position. Empty action sets are omitted from the runnable step list, so give every intended step an action and remove unused empty steps.

## Import and export sequence text

Set `GEX_SEQUENCE_TEXT_ENABLED=1` before starting GEX to show the text controls.

### Import a definition

1. Select the source button or hat, add a **Sequence** container, and click **Import Text…** in that container.
2. Paste the definition below. Replace `gex-1` with the ID of an available virtual joystick if needed.
3. Click **Check Text** to review the steps and resolved outputs. If a command is invalid, the dialog reports the line to fix.
4. Click **Import Text** to fill the empty Sequence. If you open the dialog from a Sequence that already contains actions, click **Create Sequence** to add a separate container on the same input.

```text
sequence once
press gex-1 b1
pause 125ms
release gex-1 b1
set gex-1 a1 0.25
```

### Choose a run pattern in text

The first command sets the container's run pattern. Each definition contains one sequence. Blank lines and `#` comments are allowed, and `#` inside a quoted string is part of the text.

| Header | Run pattern |
| --- | --- |
| `sequence once` | Normal. Run through the steps once. |
| `sequence repeat while pressed` | Loop. Repeat until the source is released. |
| `sequence toggle` | Toggle. Start on one trigger and stop on the next. |
| `sequence step` | Step. Advance one step per trigger. |
| `sequence wiggle` | Wiggle. Use the container's Wiggle settings to vary timing or step selection. |

Use the header's optional settings to choose an execution mode or enable Auto-restart. This example waits for other Sequences and restarts if triggered again while running.

```text
sequence once with {"attrs": {"execution-mode": "sequential", "auto-restart": "True"}}
pulse gex-1 b1 125ms
pause 250ms
pulse gex-1 b2 125ms
```

### Action commands

A command on its own creates one step with one native action. Use `b1` for button 1 and `a1` for axis 1.

| Command | Action |
| --- | --- |
| `press gex-1 b1` | Press a virtual button. Pair it with a `release` command. |
| `release gex-1 b1` | Release a virtual button. |
| `hold gex-1 b1` | Hold a virtual button until the step sends its release event. |
| `pulse gex-1 b1 125ms` | Pulse a virtual button for the specified duration. |
| `set gex-1 a1 0.25` | Set a virtual axis to a value between `-1` and `1`, with `0` at center. |
| `pause 125ms` | Delay the sequence before the next command. |
| `key tap "Left Ctrl+F13" 50ms` | Send a timed Keyboard Ex pulse for a key or combination. |
| `key hold "F13"` | Hold a key or combination until the step sends its release event. |
| `key press "F13"` | Send key-down for a key or combination. Pair it with `key release`. |
| `key release "F13"` | Send key-up for a key or combination. |
| `sound "sounds/gear-lock.wav"` | Start Play Sound/TTS in Audio file mode. Relative paths use the saved profile's folder. |
| `say "Gear locked"` | Start Play Sound/TTS with the default local voice. |
| `say "Gear locked" engine=edge` | Start Play Sound/TTS with Edge-TTS. |

Use a Maestro service ID such as `gex-1`, a vJoy slot such as `vjoy-1`, or `loopback` for an axis or button defined in the current profile. If multiple bridges use the same Maestro ID, supply the full service address shown by export. Quote key combinations, paths, and speech text with double quotes. In a Windows path, use forward slashes or write each backslash twice. Use duration units such as `125ms` or `0.5s`.

### Group actions and set step options

```text
sequence once
step repeat=3 repeat-delay=100ms autorelease=50ms
    hold gex-1 b1
    key hold "F13"
end step
pause 250ms
set gex-1 a1 0.25
```

Commands between `step` and `end step` share the step's press and release events. The example holds both outputs for 50 ms, releases them, and waits 100 ms before the next repetition. After three repetitions, it pauses and sets the axis. Use a block around a single action to give that step its own options.

| Step option | Behavior |
| --- | --- |
| `repeat=none` or omitted | Run the step once using the container's timing. |
| `repeat=3` | Run the whole step three times, including the first execution. |
| `repeat=random:4` | Choose zero to four repetitions per visit. |
| `repeat-delay=100ms` | Wait between repetitions. Use `100ms..250ms` for an inclusive random range. |
| `autorelease=50ms` | Wait before sending the step's release event. Use `40ms..80ms` for an inclusive random range. |

Fixed repeat counts and random repeat limits start at 2. Set `repeat-delay` and `autorelease` on steps with fixed or random repetition. Each defaults to 250 ms when omitted.

New text definitions in Normal, Loop, Toggle, and Step modes start with zero container interval and autorelease delays. Use `pause` for spacing and `pulse` or `key tap` for a timed output. Sound and speech start asynchronously. Add a long enough `pause` after a final audio command if it needs time to finish before the sequence ends. For loops that can be interrupted, use a timed pulse or a grouped `hold` when the output should release automatically.

### Export an existing sequence

Open the Sequence editor and click **Export Text…**, then **Copy Text**. The export uses the same commands and step options as the examples above. Paste the text into **Import Text…** in a Sequence container to create an editable sequence.

The export dialog lists skipped actions and flags settings that use import defaults. Review custom timing, conditions, and action settings in the editor after importing.

## Choose an execution mode

**Execution mode** controls how this Sequence runs alongside other Sequences. **Run pattern** controls what the Sequence does after it starts.

| Execution mode | What happens | Example |
| --- | --- | --- |
| **Concurrent** (default) | Runs alongside other Concurrent Sequences, subject to the concurrent sequence limit. | A status-light sequence can run while another sequence sends commands. |
| **Sequential** | Waits for active Sequences to finish, then runs alone. | A second command sequence waits until the first finishes sending its commands. |
| **Preemptive** | Interrupts active Sequences and waits for them to stop before starting. Preemptive requests are handled in submission order, so a later Preemptive trigger can interrupt an earlier one. | A reset sequence interrupts a loop. A second Preemptive reset can then interrupt the first reset. |

Macro actions use their own scheduler. A Sequence can dispatch a Macro action as a step, and the Macro's execution mode governs playback. [Schedule macros](../use_cases_and_solutions.md#schedule-macros)

Stopping the profile or shutting down GEX aborts active Sequences and clears queued runs. Profile mode changes can also affect execution. [Runtime settings](#runtime-settings)

## Restart on a new trigger

Enable **Auto-restart on retrigger** to interrupt the current run and start again after it stops. Normal, Loop, and Wiggle start a fresh run, and Step restarts the step that was interrupted. For example, if a Normal Sequence is waiting between Steps 1 and 2, press its trigger again to start at Step 1.

Toggle uses the next trigger to stop the loop, so Auto-restart is unavailable for Toggle. With Auto-restart off, a running Sequence generally ignores additional start triggers.

## Choose a run pattern

| Run pattern | What starts it | What it runs | What stops it |
| --- | --- | --- | --- |
| Normal (run once) | A selected press or release event. | All steps once, in order. | End of the sequence, or trigger reset if continuation is disabled. |
| Toggle | A selected trigger event. | All steps repeatedly, in order. | The next selected trigger event. |
| Loop (while pressed) | The selected trigger becomes active. | All steps repeatedly, in order. | The trigger resets. With press-only execution, this is the source release. |
| Wiggle (random) | A selected trigger event. | Ordered or randomly selected steps, with optional random timing and a step-count limit. | The count limit, or trigger reset if continuation is disabled. |
| Step | Each selected trigger event. | One step, including that step's repeats. | Completion of that step, or trigger reset. The next trigger advances to the following step. |

### Normal: run once

Normal starts at Step 1 and runs through the list once. Enable **Auto-restart on retrigger** if another qualifying trigger should send Step 1 again.

**Continue on trigger reset** is enabled for new containers. With press-only execution, this allows a quick tap to start the sequence and releasing the source does not interrupt it. Disable continuation when releasing the source should cancel the remaining steps.

### Toggle: start and stop a loop

The first qualifying trigger starts the loop. The next qualifying trigger stops it. With execution on press only, press once to start and press again to stop; releases do not toggle the loop.

Enable **Resume at last step** to resume from the stored step position on the next activation. Leave it off to restart at Step 1.

### Loop: run while pressed

With **Execute on press** enabled and **Execute on release** disabled, the sequence loops while the source is held and stops on release. Enable **Resume at last step** if the next hold should continue from the stored position.

Use this mode for an ordered repeating sequence controlled by a held button or maintained switch. The container does not expose **Continue on trigger reset** in this mode.

### Wiggle: vary the steps and timing

Wiggle can vary the order, interval, and number of selected steps independently.

| Setting | Effect |
| --- | --- |
| Randomize Steps | Picks a step independently for each selection. A step can be selected again immediately; this is not a shuffle that uses every step once. |
| Random Delay | Chooses the interval between step selections using Min Delay and Max Delay when the bounds differ. |
| Min Delay (ms) / Max Delay (ms) | Bounds for the random interval. |
| Step Interval Delay (ms) | Fixed interval when random delay is off or its bounds are equal. |
| Step Autorelease Delay (ms) | Default time between a step's press and release. |
| Random Step Count | Limits one run to a selected number of step visits. |
| Wiggle Step Count Min / Max | Bounds for the number of step visits in a limited run. |
| Continue on trigger reset | Allows the current run to continue after the source changes state. |
| Resume at last step | Reuses the stored step position when restarting an ordered run. Randomize Steps picks a new random starting step. |

To run only while held, disable **Continue on trigger reset** and use press-only execution. With continuation enabled and no step-count limit, releasing the source does not stop Wiggle; stop the profile to end it.

With **Randomize Steps** off, steps run in their displayed order and wrap to Step 1. With **Random Step Count** off, there is no count-based stop.

For a fixed number of selections, enable Random Step Count and set Min and Max to the same positive value. For example, `3` and `3` select three steps before stopping. Each selected step still applies its own repeat options: one step visit can produce several output pulses, or none when its random repeat count is zero.

In this implementation, unequal Wiggle delay and step-count bounds use an **exclusive maximum**. A count range of `2` to `5` selects 2, 3, or 4 visits. Equal count bounds select that exact count. Equal delay bounds use **Step Interval Delay**, so set that field explicitly when you want a fixed interval.

### Step: advance once per trigger

Step mode runs one step on each qualifying trigger. After the final step, the next trigger wraps to Step 1. Any repeats configured on that step run before it finishes.

**Reset step execution on profile start** resets the current position to Step 1. It is enabled for new containers. When disabled, the current runtime position can be retained across profile stop/start; it is not a saved progress marker for reopening the profile or application.

With **Auto-restart on retrigger** enabled, another qualifying trigger restarts the active step. With press-only execution, releasing the source can interrupt the active step's remaining repeats. Test complete press/release cycles at the speed you intend to use.

## Choose the triggering event

**Execute on press** and **Execute on release** choose which source events count as active triggers. New containers use press only.

| Selection | Consequence |
| --- | --- |
| Press only | Normal choice for a button: press starts or advances; release resets the trigger. |
| Release only | Source release starts or advances. The next source press is a trigger reset. |
| Both | Both edges qualify. Step can advance twice per physical cycle; Toggle can start on press and stop on release. Loop does not get its usual release reset. |
| Neither | Source events do not start the sequence. |

**Continue on trigger reset** is shown in Normal and Wiggle. It lets the current run continue when the source changes to an edge that does not qualify as a trigger.

The trigger settings on an action inside a step are separate from the container's trigger settings. The container can start on source release while still sending a synthetic press followed by a release to each step.

## Set step timing and repetition

All delay fields use **milliseconds**: `1000 ms` is one second.

### Sequence timing

The standard step cycle is:

1. Send a press to the step's actions.
2. Wait for the autorelease delay.
3. Send a release to the step's actions.
4. Repeat the same step if configured, waiting its repeat delay between repetitions.
5. Wait the sequence's interval before the next step.

In Normal mode, the container does not add a trailing interval after the final step. Toggle and Loop apply the interval when wrapping to Step 1. Wiggle applies its interval after each selected step, including the final selection of a count-limited run.

| Setting | New-container default | Use |
| --- | --- | --- |
| Normal Step Interval Delay | `0 ms` | Gap after one step's release and before the next step's press. |
| Normal Step Autorelease delay | `250 ms` | Time between a step's press and release when its Repeat Mode is No Repeat. |
| Wiggle Step Interval Delay | `250 ms` | Fixed gap between selected steps. |
| Wiggle Step Autorelease Delay | `250 ms` | Default press duration for a selected step. |
| Wiggle Random Delay | Enabled; `250` to `5000 ms` | Random gap instead of the fixed Wiggle interval when the bounds differ. |

The standard timing controls are displayed in **Normal** mode. **Toggle**, **Loop**, and **Step** reuse those stored values even though the controls are hidden. Select Normal to adjust them, then switch back to the intended mode. Step uses the autorelease duration and repeat settings; it does not wait an additional interval for another source trigger.

For example, an autorelease delay of `125 ms` and interval of `300 ms` place the second step's press about `425 ms` after the first step's press, plus action execution time. These are scheduled delays, not a guarantee of exact timing in the target application.

### Per-step repeat options

Each step has its own **Repeat Mode**:

| Repeat Mode | Number of press/release cycles per visit |
| --- | --- |
| No Repeat | One. Uses the sequence mode's default timing. |
| Repeat (roundrobin) | Exactly Count cycles of this same step. Count includes the first execution. |
| Repeat (random) | A random number from zero through Count, inclusive. Zero skips the step's normal press/release cycles. |

The repeat modes expose these additional controls:

- **Count**: total fixed count or maximum random count. The editor starts at `2`.
- **Repeat delay (ms)**: gap between one repetition's release and the next repetition's press.
- **Autorelease delay (ms)**: time between each repetition's press and release.
- **Randomize** beside either delay: uses that delay's Min and Max fields. These per-step random bounds include both endpoints.

New per-step repeat and autorelease delays are `250 ms`. Enabling a repeat mode uses those per-step values instead of the sequence's default duration. Keep each Min less than or equal to its Max.

Repeating a step repeats all actions in that step. **Repeat (roundrobin)** does not alternate between different steps. Use separate steps and Toggle or Loop for that behavior.

## Set startup and resume behavior

**State on profile start** offers two choices:

| Choice | Behavior |
| --- | --- |
| Ignore | Waits for a new source event. This is the default. |
| Input | For a joystick button, reads its current state when the profile starts and processes it using the container's trigger settings. |

With Input and press-only execution, a switch already on can start the sequence immediately. With release-only execution, a button already released can trigger startup execution. Hat startup synchronization is not implemented in this container; do not rely on Input to start from a held hat direction.

**Resume at last step** is available in Toggle, Loop, and Wiggle. It resumes from a stored step position, rather than from the middle of a press or repeat delay. It is not progress saved into the profile file, and a profile mode change clears the stored resume position. Random step selection can choose a different step regardless of that position.

In Step mode, use **Reset step execution on profile start** to control the step cursor. After changing the run pattern or the step list, restart and test the first step to confirm the desired startup behavior.

## Conditions and action behavior

Container conditions determine whether a source event reaches the Sequence container. Step/action conditions and each action's own execution settings also affect the output when a step is visited. A step that produces no output can still consume timing and a step-count visit.

Keep trigger-reset events able to reach a running Loop or cancellable sequence. A condition that allows the initiating press but blocks its release can prevent the expected stop event from reaching the container.

The events sent to steps are synthetic **button press and release** events. Actions should be configured for that behavior. For example, a normal Hold mapping can use the synthetic release, while an explicit Press, Toggle, or timed Pulse action manages its output differently. See the [Virtual Remap button modes](../actions/map_to_virtual_user_guide.md#map-buttons) and [Keyboard Ex guide](../actions/keyboard_ex_user_guide.md) for their output modes.

Sequence controls step dispatch and timing. An action that starts its own background work, such as a macro or sound, may continue after its step has been dispatched. Allow enough time for the intended output and check that action's stop behavior; step order alone does not guarantee that every background effect has finished before the next step begins.

When a trigger reset or preemption interrupts an autorelease wait, the active step can still receive its release event. Normal, Toggle, and Loop also send end-of-sequence release notifications during ordinary operation. Outputs deliberately latched by Press or Toggle actions need a matching action to clear them.

## Runtime settings

The application's **Runtime Options** affect all Sequence containers:

| Setting | Effect |
| --- | --- |
| Concurrent sequence limit | Maximum number of Sequence runners active at once. `0` means no global limit. If all slots are occupied by Concurrent Sequences and there is no queue, another Concurrent trigger is dropped. |
| Mode change aborts running macros/sequences | Allows a mode change immediately rather than waiting for active sequences to finish. |
| Sequence/Macro mode affinity | Stops a running sequence when the runtime profile mode changes. |

Each individual Sequence container can have only one active runner regardless of the global limit. If mode changes wait for sequences to finish, an indefinite Toggle, Loop, or Wiggle run must stop before a waiting mode change can proceed. Keep mode changes outside the sequence and test the chosen runtime settings together.

## Worked examples

[See Sequence examples in Use Cases and Solutions](../use_cases_and_solutions.md#sequence-examples).

## Troubleshooting

| Symptom | Check |
| --- | --- |
| Sequence is unavailable for the selected input | Use a supported button or hat input and check its input-type configuration. |
| Nothing happens | Profile running; correct profile mode; enabled container/actions; trigger selection; conditions; nonempty steps; valid output target. |
| Only the first command runs after a quick tap | Enable Continue on trigger reset in Normal or Wiggle if release should not cancel the run. |
| Wiggle continues after release | Disable Continue on trigger reset for held operation, or use Random Step Count for a bounded run. |
| Toggle starts and stops during one press/release cycle | Select only one trigger edge. |
| Step advances twice | Both Execute on press and Execute on release may be enabled. |
| Rapid triggers are missed | Check whether the same container is still running. Enable Auto-restart on retrigger if a new trigger should restart that run. |
| Repeated step is skipped occasionally | Repeat (random) can choose zero. Use No Repeat or Repeat (roundrobin) when it must execute. |
| A random command occurs twice in succession | Expected: Randomize Steps selects independently each time. |
| Wiggle never uses the displayed maximum count | Unequal Wiggle count bounds exclude Max. Use equal bounds for an exact count. |
| Equal Wiggle delay bounds do not give the desired delay | Set Step Interval Delay; equal bounds use that fixed interval. |
| Timing controls disappear | Normal timing controls are hidden in Toggle, Loop, and Step. Switch to Normal to edit the stored values. |
| A command activates unexpectedly at startup | Set State on profile start to Ignore, or review Input synchronization and the trigger edge. |
| A mode change waits indefinitely | Stop the active loop and review Mode change aborts running macros/sequences and mode affinity. |
| A sequence does not start while others run | Check its Execution mode and the concurrent sequence limit. Sequential waits for active Sequences to finish. |
| Output stays pressed or background work overlaps | Review the action's Hold/Press/Toggle/Pulse behavior, its release handling, and any independent macro or sound timing. |
| Timing changes after rearranging steps | Review repeat and delay options at each step position and remove empty action sets. |

For diagnosis, start with Normal mode, two simple steps, No Repeat, and visible delays. Verify the source event, then the step output, and then the target application's binding. Add repetition, conditions, and randomization after that test works.
