# Conditions User Guide

Conditions control which mappings run when GremlinEx (GEX) receives an input event. For example, a joystick button can send a simulator command only while a modifier is held, or play a sound only when a named state is on.

The input you mapped supplies the event. Conditions such as a held key, a throttle range, or a named state are checked when that event reaches the mapping. To run an action when a control itself changes, map the action to that control.

## Add a condition

1. Select the input and find its mapping container. If you are starting from an empty mapping, add an action to a **Basic** container.
2. Open the container's **Conditions** tab. Use the **Container conditions** section at the top for a shared rule. Use the **Action conditions for** section under the relevant action for a rule that applies only to that action.
3. Select a condition type and click the **+** button. Choose what to check and set the comparison. Add more conditions in the same section if needed.
4. Set **Requires** to **All** or **Any**, save the profile, and activate it. Try the mapped input with the condition satisfied and again with it unsatisfied.

![Conditions tab on the right edge of a mapping container.](assets/condition_tab.png)

## Container and action scope

| Where you add the condition | What it controls |
| --- | --- |
| **Container conditions** | Whether the input event reaches that container. If the container's rule fails, its actions do not run for that event. Other containers on the same input are evaluated separately. |
| **Action conditions for** an individual action | Whether that action runs when the container reaches it. Other actions in the container keep their own conditions and execution settings. |

Both levels must pass when you configure conditions at both levels. An empty conditions list adds no requirement. The container's own behavior still determines when it reaches an action, such as when a Sequence visits a particular step.

For example, put a **State Condition** for `armed` on a container with a simulator command and a confirmation sound. Both are eligible only while `armed` is on. To make just the sound depend on a second state, `audio-enabled`, add that condition to the sound action. With `armed` on and `audio-enabled` off, the simulator command can run and the sound is skipped.

## Combine conditions

Each section has one **Requires** setting for its entire list.

| Setting | Meaning | Example |
| --- | --- | --- |
| **All** | Every condition must pass (AND). | A modifier button is held **and** the throttle is inside the selected range. |
| **Any** | At least one condition must pass (OR). | Either `Left Shift` or the joystick modifier button is held. |

To require `armed` **and** accept either modifier, put `armed` in the container's **All** list. On the action, add the keyboard and joystick modifier conditions to an **Any** list. The result is `armed AND (Left Shift OR joystick modifier)`. Putting all three conditions in a single **Any** list would allow the action with `armed` alone or either modifier alone.

Use opposing comparisons such as **Pressed** and **Released**, **Inside** and **Outside**, or **Equal** and **Not Equal** when you want the opposite result. If you build alternate branches with separate containers, more than one container can run when their conditions overlap. Use mutually exclusive comparisons if only one branch should run.

## Available conditions

| Condition in the picker | What it checks | Comparisons |
| --- | --- | --- |
| **Keyboard Condition** | A selected key or key combination. Use the keyboard selector to define it. | **Pressed** or **Released**. Use it for a keyboard modifier on another mapping. |
| **Joystick Condition** | A selected joystick or controller button, axis, or hat. Pick the device and input or use **Listen**. It can also read a configured Loopback input. | Buttons offer **Pressed**, **Released**, **Changed In**, and **Not Changed In**. Axes offer **Inside** or **Outside** a range. Hats offer **Center** and eight compass directions. |
| **Virtual Condition** | A selected virtual axis, button, or hat on an available virtual device, such as vJoy or Maestro. Use the device and input selector. | Axes offer **Inside** or **Outside** a range. Buttons offer **Pressed** or **Released**. Hats offer **Center** and eight compass directions. |
| **Action Condition** | The press or release of the input event reaching this mapping. The picker calls it **Action Condition** at both scopes. | **Pressed** or **Released**. Use it when the mapping should respond to a particular edge of a button-like input. |
| **State Condition** | A named GEX state. Select the state in the state picker. | **Pressed** means the state is on. **Released** means it is off. |
| **Mode Condition** | The current profile mode at runtime. Select the mode to compare against. | **Equal** or **Not Equal**. **Equal** matches the selected mode itself. |
| **Telemetry Condition** | A selected GEX telemetry command or an incoming OSC address. | **Message received**, **Argument changed**, **Pressed (nonzero)**, **Unpressed (zero)**, **Range entered**, **Range exited**, or **In range**. |
| **Module Condition** | A built-in GEX or user plugin predicate selected by name. | **Is true** or **Is false**. |

For joystick buttons, **Changed In** checks whether the last recorded button event was within the configured **Delay (s)**. **Not Changed In** passes after that interval has elapsed or if no event has been recorded. These tests are evaluated when the mapped input arrives. For joystick axes, use **Use calibrated input** when the comparison should use the shaped axis value. See the [Loopback Device User Guide](devices/loopback_device_user_guide.md#use-a-loopback-input-in-a-joystick-condition) and the [State Device User Guide](devices/state_device_user_guide.md) for setup.

### Telemetry and OSC comparisons

Choose **GEX telemetry** and select a command from the catalog, or choose **Incoming OSC** and enter the address, such as `/panel/gear`. Enable OSC reception for incoming OSC messages. For tests that read a value, set the argument number starting at `1`.

| Test | When it passes |
| --- | --- |
| **Message received** | The event came from the selected source and address. An OSC message can have no arguments or repeat the same values. |
| **Argument changed** | The matching event's selected argument differs from the previous value. The first message with that argument establishes a baseline. |
| **Pressed (nonzero)** | The argument's numeric or Boolean value is nonzero. |
| **Unpressed (zero)** | The argument's numeric or Boolean value is zero. |
| **Range entered** | The matching event moves the selected numeric argument from outside to inside the range. |
| **Range exited** | The matching event moves the selected numeric argument from inside to outside the range. |
| **In range** | The argument is between the minimum and maximum, including both endpoints. |

**Message received**, **Argument changed**, **Range entered**, and **Range exited** require an event from the selected source and address. For OSC, map that address on the **OSC** tab and use **Trigger → Message received** to let every packet reach the condition. Range transitions need a previous numeric value. **Pressed (nonzero)**, **Unpressed (zero)**, and **In range** can also check the latest value while an unrelated input triggers the mapping. These tests fail when the reading or selected argument is unavailable. See the [Game Telemetry User Guide](telemetry_user_guide.md) and [OSC trigger setup](devices/osc_device_user_guide.md#configure-triggers).

### Module conditions

A module condition tests feature availability and is a boolean (true/false) condition.  For example, it can test whether a vJoy or Bridge virtual devices is available, and see which GEX module is available (the list of modules can be found in the Modules tab of the global options window).  If a feature is not available, it will fail the condition.

The meaning of available may be different based on the module.  For example, you may have the GEX Bridge service installed and running, but if you have not defined virtual outputs in the bridge, the condition that tests if Bridge devices are available will fail.

Module conditions can also be created by custom plugins to provide condition testing for the profile for features specific to the plugin.

A profile retains the selected condition if its plugin is removed. The selector shows the saved GUID as unavailable, and the condition fails until its provider is registered again. See the [User Plugin API](user_plugin_api.md#module-conditions) for registering custom predicates.

## Test press and release behavior

For mappings that hold an output while a button is down, test the full sequence. Satisfy the condition, press the mapped button, change the condition while the button is still held, and release the button. Verify that the output releases. Some condition editors offer **Apply condition on press only**. If you use it, test release again with the other container and action conditions in place.
