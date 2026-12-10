# Map to State — User Guide

**Map to State** changes the profile's ordinary on/off states from an input. Use it to follow a physical switch, toggle a flag, send a pulse, select a control bank, or update a set of related states.

Create and organize states in the [State Device](../devices/state_device_user_guide.md). Map inputs to ordinary states, then use those states or derived expression states in conditions, State containers, and output mappings.

## Contents

- [Create your first mapping](#create-your-first-mapping)
- [Choose the target states](#choose-the-target-states)
  - [One state](#one-state)
  - [An explicit list](#an-explicit-list)
  - [Categories](#categories)
  - [Attributes](#attributes)
- [Follow a switch or held button](#follow-a-switch-or-held-button)
- [Set or clear a state](#set-or-clear-a-state)
- [Toggle a state](#toggle-a-state)
- [Pulse a state](#pulse-a-state)
- [Latch a state for a fixed interval](#latch-a-state-for-a-fixed-interval)
- [Choose the triggering event](#choose-the-triggering-event)
- [Apply an operation to other states](#apply-an-operation-to-other-states)
- [Map a hat to states](#map-a-hat-to-states)
- [Use randomized state changes](#use-randomized-state-changes)
- [Startup and stop settings](#startup-and-stop-settings)
- [Worked examples](../use_cases_and_solutions.md#map-to-state-examples)
  - [Track a panel switch](../use_cases_and_solutions.md#track-a-panel-switch)
  - [Trigger one state from another](../use_cases_and_solutions.md#trigger-one-state-from-another)
  - [Use a state as a condition](../use_cases_and_solutions.md#use-a-state-as-a-condition)
  - [Toggle an alternate command layer](../use_cases_and_solutions.md#toggle-an-alternate-command-layer)
  - [Clear a group of flags](../use_cases_and_solutions.md#clear-a-group-of-flags)
  - [Select one state in a category](../use_cases_and_solutions.md#select-one-state-in-a-category)
- [Test the mapping](#test-the-mapping)

## Create your first mapping

1. Create an ordinary state named `shift_held` in the State Device, with Default State set to Off.
2. Select a physical button and add **Map to State** to its action container.
3. Under **Apply to**, choose **State (single)**.
4. Select `shift_held` in **State**.
5. Select **Hold** under Mode.
6. Leave **Other State Mode** on NoOp and Randomize disabled.
7. Save and start the profile.
8. Watch `shift_held` in the input viewer while pressing and releasing the source.

![Map to State editor with State (single), shift_held, and Hold selected, and the press and release controls below.](../assets/map-to-state-editor.png)

Hold sends the source's pressed/released value to the state. The state should be On while the button is held and Off after release.

The action offers button, hat, and keyboard input types according to the surrounding input configuration. Start with a joystick button when testing a new state setup. A raw hat uses the direction table described below.

![Add State dialog showing the name, description, and default value fields.](../assets/action_state_add.png)

## Choose the target states

**Apply to** selects the states changed by the action's main Mode. Use ordinary states for these targets. Expression states should get their values from their source states.

### One state

Choose **State (single)**, then select a state by name or click **Select…** to search by name or description and narrow the results by category and attributes. By default, a state must have all selected attributes. Turn on **Match any selected attribute** to see states with at least one of them. GEX remembers the last search and filters the next time you open the picker.

The adjacent add control creates a state without leaving the action. In **Add State**, enter a unique name, optional description, and an On or Off default. Confirm, then check the action's selected state. Use the full State Editor for expressions, categories, attributes, autorelease, or exclusive groups.

### An explicit list

Choose **States (multi)**. Click **Pick…** in the States list and select the names to include. Select list entries and click **Remove** to remove them from this action's target list.

The main operation applies to every listed target. For example, Release (off) can clear a fixed list of flags with one input.

### Categories

Choose **Category**, click Pick… beside Categories, and select one or more categories. The action matches states in any of the selected categories.

Review **Impacted states** before testing. Assigning another state to a selected category adds it to that selection without adding its name to an explicit list.

### Attributes

Choose **Attributes**, then use Pick… to choose labels defined on states. A state matches if it has **any** of the selected attributes; it does not need all of them.

Use exact attribute spelling and case. Check Impacted states after changing the selection or editing state labels. For example, attach `reset_on_command` to flags in several categories, then target that attribute from one reset action.

For Category and Attributes, keep expression states out of the writable selection by choosing suitable categories or labels. Use an expression when the requirement is a logical combination of state values.

## Follow a switch or held button

Select **Hold** when the state should follow the physical input. Hold handles the source's On and Off values, so it is appropriate for a maintained switch or a temporary shift button.

Select **Invert** when a pressed source should set the state Off and a released source should set it On. Start with Execute on press enabled and verify both edges in the viewer.

Ensure the surrounding container and conditions let release events reach the mapping. For a maintained switch, also set startup synchronization to Input so an already-on switch is read when the profile starts.

## Set or clear a state

Use **Press (on)** to set the targets On when the selected event triggers. Use **Release (off)** to set them Off. These names describe the requested state value; Execute on press/release selects the physical event that performs the operation.

For separate On and Off controls:

1. Add Map to State to the On input, select the target, and choose Press (on).
2. Add another to the Off input, select the same target, and choose Release (off).
3. Use execution on press only for both actions.
4. Test the two controls in either order.

Setting an ordinary state to its existing value normally does not create a new state transition. Use Pulse for a momentary event or change the state deliberately when its attached actions need another press/release cycle.

## Toggle a state

Select **Toggle** to change Off to On or On to Off on each qualifying event. New actions use Toggle with execution on press only.

For a one-button switch, keep Execute on press enabled and Execute on release disabled. Test two complete press/release cycles: the first press should set the state and the second should clear it.

Use one ordinary state per independently held source when inputs can overlap. Combine those source states with an expression instead of writing several Hold mappings to the same destination.

## Pulse a state

1. Select **Pulse**.
2. Under **Pulse Options**, set the pulse duration in milliseconds.
3. Choose whether **Pulse inverts state** is enabled.
4. Leave **Pulse repeat** off for the first test.
5. Start the profile and observe the state through one complete pulse.

With Pulse inverts state enabled, the pulse toggles the state at its start and again at its end. This is useful when a pulse should temporarily invert an existing value. With it disabled, the pulse sets On and then Off. Avoid another mapping writing that state during the pulse when the original value matters.

New actions use a pulse duration of `250 ms`, Pulse inverts state enabled, and repetition disabled. **Pulse repeat** adds repeated cycles with a separate repeat-delay field, also initially `250 ms`. Test the full source press/release cycle and any profile mode change before using repeated pulses in a larger mapping.

Pulse duration and repeat delay are separate from the state's own Autorelease settings. Keep state-level Autorelease disabled for a simple action-controlled pulse.

## Latch a state for a fixed interval

Select **Latch** to turn an Off state On for **Latch delay (ms)**. Repeated On requests during the active latch interval are ignored; they do not keep extending that interval. The state returns Off when the timer expires, and clearing it earlier ends the active latch.

1. Select an ordinary Off state.
2. Choose Latch and enter a positive delay, such as `1000 ms`.
3. Use press-only execution.
4. Trigger it repeatedly during the first second, then wait for Off.

Use the [State Editor's Autorelease controls](../devices/state_device_user_guide.md#configure-automatic-state-changes) when the timer rule should belong to the state itself. Use Latch when this mapping should initiate the timed On interval.

## Choose the triggering event

Use **Execute on press** for operations such as Press (on), Release (off), Toggle, or Latch when the command should run as a button is pressed. Use **Execute on release** when it should run as the source is released.

Enabling both can apply a one-shot operation twice during one physical press/release cycle. In particular, Toggle can turn On at the press and Off at the release.

Hold follows both values of the source. Pulse has its own cycle, so test it as a complete operation rather than using the trigger checkboxes as a pulse-duration control. **Other State Mode** uses the selected trigger events separately from the main operation.

## Apply an operation to other states

**Other State Mode** performs an additional operation on states outside the main target selection. Leave it on **NoOp** when only the selected targets should change.

To clear peers after selecting a state:

1. Put the related ordinary states in one category.
2. Choose the selected state's main operation, such as Press (on).
3. Set Other State Mode to Release (off).
4. Enable **Category Only**.
5. Test each selection while watching all states in that category.

Category Only limits the additional operation to categories represented by the main targets. With it disabled, the additional operation reaches the profile's other states across categories. For a multi-target selection, the main targets are excluded from the additional operation.

Other State Mode also offers Press (on), Toggle, XOR, AND, and OR. For the Boolean operations, each target's value after the main operation is combined with each other state's current value:

- **XOR** sets the other state On when its value differs from the target's value.
- **AND** keeps the other state On only when both values are On.
- **OR** sets the other state On when either value is On.

With several main targets, these combinations are applied successively for each target. Begin with a single target and a small category when configuring them.

Select main Mode **NoOp** when only the Other State Mode operation is needed. The main targets are still used to identify the excluded states, categories, and Boolean values.

For a group-wide selection rule that should apply whenever any mapping sets a member On, configure [Mutually exclusive](../devices/state_device_user_guide.md#make-states-mutually-exclusive) in the State Editor. Other State Mode is an operation attached to this particular action.

## Map a hat to states

On a raw hat input, assign states in the direction table rather than using the single button-mode selector:

1. Add Map to State to the hat input.
2. Select a state for each direction you need, including diagonals where appropriate.
3. Choose **Hold**, **Pulse**, **Press**, **Release**, or **NoOp** for each position.
4. Leave center unmapped or use NoOp unless centering should issue a command.
5. Test each direction, adjacent transitions, diagonals, and return to center.

Use **All Hold**, **All Pulse**, **All Press**, **All Release**, or **All NoOp** to set the table's operation across positions. **Clear Buttons** clears its assignments; assign the required state names manually afterward.

When Apply to selects more than a single state, a position can also affect the additional selected targets. Test with State (single) and one mapped direction before adding a broader target selection.

## Use randomized state changes

Enable **Randomize** when an input should produce probabilistic state changes, such as a varied sequence or wiggle setup. The panel exposes **Skip Chance %** for adjusting the gate, and Pulse uses its own timing controls instead.

Keep Randomize off for switch tracking, bank selection, and command-enable states that must respond to every input. For a randomized setup, use a dedicated test state and watch many triggers in the viewer while adjusting the percentage. Add the randomized state to the final mapping after the observed result matches the intended use.

## Startup and stop settings

Use **State on profile start** to select initialization for the targets:

- **Ignore** leaves this action out of startup synchronization. The State Device still applies the state's default initialization.
- **Default** applies each target's Default State.
- **Input** reads the source position. Use it with Hold for a maintained joystick switch; Invert reverses the sampled input.
- **LastOrInput** requests the retained last value, using the source when no last value is available.
- **LastOrDefault** requests the retained last value, using the configured default when none is available.

For a predictable switch setup, begin with Hold and Input. Test startup with the switch both On and Off, particularly when other actions also target the same state. Check the hat directions as well when synchronizing a raw hat mapping.

**Reset to Default on stop** returns the action's targets to their configured defaults when the profile stops. It is enabled for new actions. Save the profile after changing these choices; runtime On/Off values are separate from the saved state definitions.

## Worked examples

[See Map to State examples in Use Cases and Solutions](../use_cases_and_solutions.md#map-to-state-examples).

## Test the mapping

Use the input viewer to inspect the target values before binding their outputs in a game:

1. Check the source event and the main target selection.
2. Test press and release separately.
3. For Category or Attributes, inspect every matched state.
4. Check any additional Other State Mode targets.
5. Observe dependent expression states and their output mappings.
6. Repeat from a fresh profile start with the hardware in different positions.

If the result is unclear, reduce the setup to one ordinary state, one physical button, Hold or Toggle, Other State Mode NoOp, and Randomize off. Add expressions, group operations, and timers after that mapping works.
