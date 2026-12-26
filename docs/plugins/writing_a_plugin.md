# Write a custom GEX plugin

See the [user plugin architecture diagram](architecture.md) to follow a keypress through Step Dial, the profile's mappings and a virtual gamepad.

Build **Step Dial**, a plugin that turns two keys or joystick buttons into a stepped axis. A settings panel controls how far the dial moves on each press. When the dial returns to center, the plugin pulses a button you can map to a sound or another GEX action.

[Download the complete step_dial.py example](../examples/step_dial.py){ .md-button download="step_dial.py" }

The dial works without a game or tracking hardware. The optional **Dial monitor** page uses GEX Web Services. The snippets below are excerpts from the download. For the full list of methods and the older decorator-based scripting interface, see the [User Plugin API](../user_plugin_api.md).

## Try the plugin in a profile

1. Save `step_dial.py` in a folder you control. Keep it there so GEX can find it when you reopen the profile. GEX imports Python files during configuration, so only load code you trust.
2. Stop the profile. If you just created it, save it first. Open **Plugins → Add Plugin**, select the file and choose the **Default** instance of **Step Dial**.
3. In **Settings**, set **Steps from center to end** to **2**. Under **Configure Triggers**, bind **Increase** and **Decrease** to two unused keys or joystick buttons.
4. Open the **Step Dial** device tab or click **Map Plugin Inputs**. On **Reached center**, add a **Play Sound** action and choose a short sound. If you have a virtual controller, you can also map **Dial position** to an unused axis with [Virtual Remap](../actions/map_to_virtual_user_guide.md).
5. Save and activate the profile. Press and release each trigger in the order below.

| Press | Dial position | Expected result |
| --- | ---: | --- |
| Increase | +0.5 | Halfway to the positive end |
| Increase | +1.0 | At the end |
| Increase | +1.0 | No new axis event |
| Decrease | +0.5 | Halfway back |
| Decrease | 0.0 | One button press and release. The sound plays once. |

Stop and reopen the profile. The step count, trigger bindings and mappings should still be there. The dial starts at center each time you activate the profile.

## Decide what enters and leaves the plugin

A **trigger** calls your Python code. A **plugin input** lets your code run a mapping that the profile author chooses. For Step Dial, the user binds a physical button to **Increase**. The plugin calculates a position and publishes it on **Dial position**. The profile decides where that axis goes.

| What you need | What to register | Where the user configures it |
| --- | --- | --- |
| Run a function when a key or button is pressed | `registerTrigger()` | **Configure Triggers** |
| Expose a button or axis to GEX actions | `registerInputItem()` | Device tab or **Map Plugin Inputs** |
| Edit options specific to one instance | `registerPanelWidget()` | The named panel under **Plugins** |

A plugin can also publish inputs from an external source. OpenTrack, for example, receives pose data without requiring a key binding for each axis.

## Define the plugin and its device

Import `AbstractPluginModule` from `gremlin.ui.user_plugin_management`. Give the class a unique display name and export it as `plugin_class` at file scope. GEX constructs the class when it loads the instance. Forward both constructor arguments to the base class.

```python
class StepDial(AbstractPluginModule):
    name = "Step Dial"
    description = "Move an axis one step at a time and pulse a button at center."

    def __init__(self, profile=None, *, instance_id=None):
        super().__init__(profile, instance_id=instance_id)
        self.settings = self.registerPanelWidget("Settings", DialSettings())
        self.registerTrigger("Increase", callback=self._step)
        self.registerTrigger("Decrease", callback=self._step)
        self.registerTrigger("Maximize", callback=self._maximize)
        self.registerTrigger("Minimize", callback=self._minimize)
        self.registerInputItem("Dial position", input_type=InputType.JoystickAxis,
                               input_key="position")
        self.registerInputItem("Reached center", input_key="center")
        self.position = 0
        self.limit = 4

    # The runtime methods are shown below.

plugin_class = StepDial
```

The base class creates a software device for the instance. Registering the first input makes that device available to GEX. Further inputs appear on the same device. GEX supplies the editor and routes events to the mapped containers. A plugin that only registers settings and triggers stays in **Plugins**.

Three identifiers matter when you update a plugin.

- **Instance ID.** GEX saves this UUID and uses it to derive the device and input IDs. Forward it unchanged on reload. The default is one instance per profile. Pass `singleton=False` to the base constructor if independent copies make sense for your plugin.
- **Input key.** `"position"` identifies the mapping even if you later rename **Dial position**. Publish events using the key. If you omit `input_key`, the display name becomes the key. Keys must be unique within the instance.
- **Trigger and panel names.** GEX uses these names to reconnect saved bindings and panel data. Keep them stable when you release an update.

Inputs default to `mode="master"` and work across profile modes. To restrict an input to an existing mode and its descendants, pass a mode name such as `mode="Flight"`. Trigger bindings can have their own mode restrictions. Both must allow the event for the mapping to run.

## Choose a singleton or multiple instances

By default, GEX allows one instance of a plugin file **per profile**. This is a **singleton**. A second profile can still have its own instance. Use this default for a single service, such as a receiver that owns one fixed UDP port. GEX checks the plugin file path when you add or copy an instance. Renaming an instance does not bypass that check.

For two independently configured dials, replace the base constructor call in `StepDial.__init__` with this one.

```python
        super().__init__(profile, instance_id=instance_id, singleton=False)
```

Add a second instance in **Plugins**. Name the instances **Trim** and **Zoom**, assign different triggers and set different step counts. Each instance gets its own saved ID, settings, device, input mappings and counters. You can reuse `"position"` as an input key because GEX derives its ID from the instance ID.

External resources need separate planning. Keep mutable state on `self`, give each receiver a distinct port and assign different Companion keys. Telemetry namespaces are shared across instances. For independent dials, replace `"step-dial"` in the telemetry example with `f"step-dial-{UUID(self.id).hex}"` and select the corresponding address in each consumer. Give the sources distinct display labels to help users pick the right one.

## Create a settings panel

Subclass `pluginPanelWidget` and add Qt controls to its `main_layout`. Step Dial uses a spin box so the user can only enter a positive number of steps. Define the panel before the plugin class in your file.

```python
from PySide6 import QtWidgets
from gremlin.input_types import InputType
from gremlin.ui.user_plugin_management import AbstractPluginModule, pluginPanelWidget


class DialSettings(pluginPanelWidget):
    def __init__(self):
        super().__init__("Settings")
        form = QtWidgets.QFormLayout()
        self.main_layout.addLayout(form)
        self.steps = QtWidgets.QSpinBox()
        self.steps.setRange(1, 20)
        self.steps.setValue(4)
        form.addRow("Steps from center to end", self.steps)

    def to_xml(self):
        node = super().to_xml()
        node.set("steps", str(self.steps.value()))
        return node

    def from_xml(self, node, data=None, extra_data=None):
        super().from_xml(node, data, extra_data)
        try:
            steps = int(node.get("steps", "4"))
        except ValueError:
            steps = 4
        self.steps.setValue(max(1, min(20, steps)))
```

`registerPanelWidget` returns the widget, so the plugin can read `self.settings.steps.value()`. GEX calls the XML hooks when it saves and restores the profile. Calling the base methods preserves the panel identity. The default of four lets older profiles load without a `steps` attribute. Clamping the restored value also protects the division in the next step.

Keep configuration in the panel and temporary state on the plugin. Two users can share the same Python file and save different step counts in their profiles.

## Open a dialog from Settings

Use a dialog for options that need more room or should change together. Step Dial keeps the current value visible in the pane. **Edit steps…** opens a working copy. Add the button at the end of `DialSettings.__init__` and define the slot on the same class.

```python
        edit = QtWidgets.QPushButton("Edit steps…")
        edit.clicked.connect(self._edit_steps)
        form.addRow(edit)

    def _edit_steps(self):
        dialog = QtWidgets.QDialog(self)
        dialog.setWindowTitle("Dial setup")
        layout = QtWidgets.QFormLayout(dialog)
        draft = QtWidgets.QSpinBox()
        draft.setRange(self.steps.minimum(), self.steps.maximum())
        draft.setValue(self.steps.value())
        layout.addRow("Steps from center to end", draft)
        button = QtWidgets.QDialogButtonBox.StandardButton
        buttons = QtWidgets.QDialogButtonBox(button.Ok | button.Cancel)
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        layout.addRow(buttons)
        if dialog.exec() == QtWidgets.QDialog.DialogCode.Accepted:
            self.steps.setValue(draft.value())
        dialog.deleteLater()
```

The pane owns the dialog. Only **OK** copies the draft back to the control that `to_xml()` reads. Try entering 10 and clicking **Cancel**, then repeat with **OK**. Save and reload the profile to verify the accepted value. For a larger editor, validate all draft fields before accepting.

## Publish the axis and button events

Add these methods inside `StepDial`. GEX passes the registered trigger name to each callback. **Increase** and **Decrease** share `_step`. **Maximize** and **Minimize** jump to the endpoints. All four use `_set_position` to publish changes.

```python
    def start(self):
        self.limit = self.settings.steps.value()
        self.position = 0

    def _step(self, name):
        delta = 1 if name == "Increase" else -1
        return self._set_position(self.position + delta)

    def _maximize(self, name):
        return self._set_position(self.limit)

    def _minimize(self, name):
        return self._set_position(-self.limit)

    def _set_position(self, requested):
        new = max(-self.limit, min(self.limit, requested))
        if new != self.position:
            self.position = new
            self.setAxisInputValue("position", new / self.limit)
            if self._at_center():
                self.triggerInputItem("center")
        return True
```

The integer counter makes zero an exact comparison. The [custom condition below](#make-a-custom-condition-available-to-other-mappings) defines `_at_center()`. Dividing by the configured limit gives GEX a finite axis value between −1 and +1. The callback returns `True` to report that it handled the trigger, even at an end stop.

Choose an event method based on how long the input should stay active.

| Source behavior | Call |
| --- | --- |
| A one-time event, such as a completed screenshot | `self.triggerInputItem("center")` emits a press followed by a release. |
| A switch that remains on | Call `self.setButtonInputState("center", True)` on the rising edge and `self.setButtonInputState("center", False)` on the falling edge. |
| A continuous reading | Call `self.setAxisInputValue("position", value)` with a normalized sample. |

For a plugin that polls hardware or a socket, open the connection and start the timer in `start()`. Stop the timer, disconnect signals and close the connection in `stop()`. Make cleanup safe if startup only partially succeeded. Keep long-running work off the Qt UI thread and return widget updates to that thread.

## Run a plugin handler and a user mapping on the same input

Suppose the user wants a sound at center and you want a count for a dashboard. Register the button first, then subscribe to its key in `StepDial.__init__`. The counter is shared with the web server, so import `Lock` from `threading`.

```python
        self.registerInputItem("Reached center", input_key="center")
        self._lock = Lock()
        self._centers = 0
        self.registerInputHandler(self._on_center, input_key="center")
```

When `_set_position` calls `self.triggerInputItem("center")`, GEX calls this method once for the press and once for the release. Count only the press.

```python
    def _on_center(self, item, event):
        if event.is_pressed:
            with self._lock:
                self._centers += 1
```

GEX runs observers before forwarding each event to the profile. The user can change or remove **Play Sound** without changing the count. The count records the button press even if a condition blocks the sound. Avoid emitting the same input inside its handler, which would call the handler again.

For an axis, subscribe with `input_key="position"` and read `event.value`. Omit the filter to observe all active inputs from this instance. Preview samples do not call the handler. Register once in the constructor, or save the unsubscribe function returned by `registerInputHandler()` and call it in `stop()` if you subscribe in `start()`.

## Make a custom condition available to other mappings

A condition answers a question when GEX evaluates a mapping. **Dial at center** can gate an unrelated button even when the dial has been stationary for several minutes. Import `UUID` and `uuid5` from `uuid` and override this hook on `StepDial`.

```python
    def _at_center(self):
        return self.position == 0

    def register_conditions(self):
        condition_id = str(uuid5(UUID(self.id), "dial.at-center"))
        self.registerCondition(condition_id, "Dial at center",
                               callback=self._at_center,
                               description="True when the dial position is zero.")
```

Step Dial uses the same test in two places. In `registerCondition`, pass `self._at_center` without parentheses so GEX can evaluate it whenever another mapping runs. In `_set_position`, call `self._at_center()` after updating the position. That call pulses **Reached center** only when the dial moves back to zero. The condition stays true while the dial rests there. Starting at zero makes the condition true without playing the sound.

GEX calls the registration hook after restoring settings. Keep the string `"dial.at-center"` stable because the profile stores the resulting GUID. The callback runs on the thread evaluating the mapping, so avoid reading Qt controls or waiting for network data.

1. Select the plugin and check **Module Conditions** for **Dial at center**.
2. On a separate physical button, add an action. In its **Conditions** editor add **Module Condition → Dial at center → Is true**.
3. Activate the profile. Try the button at startup, after **Increase**, and after **Decrease**. The action should run on the first and third attempts.

## Send a keyboard input to the plugin

For a simple shortcut, open **Plugins → Step Dial → Configure Triggers**. Select **Decrease**, choose **Keyboard**, assign **F9** and click **OK**. Each press calls `_step("Decrease")`. This works with OSC disabled.

For a shortcut that uses GEX conditions, create a second mapping on the [Keyboard device](../devices/keyboard_mouse_user_guide.md). In this example **F10** can move the dial one step away from center, and **F9** brings it back.

1. Enable OSC in GEX. Under **Configure Triggers**, check the OSC address for **Increase**. The default is `/plugin/step-dial/increase`. Leave F10 unassigned in this dialog so it only takes the path through the condition.
2. Stop the profile, open the **Keyboard** tab and select the intended mode. Under **Keyboard/Mouse Inputs**, click **Listen**, press F10 and release it.
3. Add **Map to OSC**. Target the GEX OSC listener's host address and **input port**. Enter the address from step 1 and send one argument with value `1` on press and `0` on release.
4. In the mapping's **Conditions** editor, add **Module Condition → Dial at center → Is true**. Set the dial to two steps per side, save and activate.

| Key press | Condition before the press | Result |
| --- | --- | --- |
| F10 | True | **Increase** moves the axis to +0.5. |
| F10 again | False | GEX blocks the action. The axis stays at +0.5. |
| F9 | Direct binding, always allowed in its assigned mode | **Decrease** returns to zero and pulses **Reached center**. |
| F10 | True | **Increase** works again. |

The OSC trigger uses the callback already registered by `self.registerTrigger("Increase", callback=self._step)`. GEX supplies the trigger name to the callback. You can use the same address from another device mapping. Check the trigger's mode as well as the Keyboard mapping's mode.

### Jump to either end with Left Ctrl and the arrow keys

The [Step Dial download](../examples/step_dial.py) includes two custom calls for jumping straight to an endpoint. Use the **Keyboard/Mouse Inputs** list to give each shortcut its own mapping and conditions. These mappings work independently of **Increase** and **Decrease**.

| Shortcut | Map to OSC address | Plugin callback | Dial position |
| --- | --- | --- | ---: |
| **Left Ctrl + ↑** | `/plugin/step-dial/maximize` | `_maximize("Maximize")` | +1.0 |
| **Left Ctrl + ↓** | `/plugin/step-dial/minimize` | `_minimize("Minimize")` | −1.0 |

1. Stop the profile and enable OSC. In **Plugins → Step Dial → Configure Triggers**, verify the two addresses above. If you customized either address, use the one shown in GEX.
2. Open the **Keyboard** device in the desired mode. Under **Keyboard/Mouse Inputs**, click **Listen**. Hold **Left Ctrl**, tap **Up Arrow**, then release **Left Ctrl**. Check that the row shows both keys together. Repeat with **Down Arrow** to create the second row.
3. On each row add a **Basic** container with **Map to OSC**. Use the GEX listener's host and input port, enter the matching address from the table and send one numeric argument, `1` on press and `0` on release. Leave **Dial at center** off both rows so you can jump directly from one end to the other.
4. Save and activate. Press **Left Ctrl + ↑** and release both keys. **Dial position** should stay at +1.0. Press **Left Ctrl + ↓** to jump to −1.0. The arrow keys alone should leave the dial unchanged.

For example, with four steps per side, `_minimize` passes −4 to `_set_position`, which divides by 4 and publishes −1.0. Jumping across zero never lands on it, so **Reached center** stays silent. Repeating a shortcut at the same endpoint produces no extra axis event.

**Without OSC**, open **Plugins → Step Dial → Configure Triggers**, select **Maximize**, choose **Keyboard** and select **Left Control** and **Up** together. Repeat for **Minimize** with **Left Control** and **Down**, then click **OK**. Use one binding method per shortcut to avoid calling the handler twice.

## Send the dial to a GEX Bridge joystick or gamepad

### Let the profile choose the output

1. Run the Maestro Bridge service and enable the Maestro module in GEX. Under **Tools → Maestro Devices…**, refresh the devices. Choose a joystick or gamepad, enable **Active on host** and **Include in Gremlin**, then click **Apply to Gremlin**.
2. Open **Step Dial → Dial position** and add [Virtual Remap](../actions/map_to_virtual_user_guide.md). Select the bridge device and choose a centered axis such as joystick **X** or gamepad **Left Stick X**. Use the full axis range with no inversion.
3. Activate the profile and open a controller monitor on the bridge host. With the keyboard example above, F10 should move the axis halfway right. F9 should center it. To test the negative side, press F9 again.

The line `self.setAxisInputValue("position", new / self.limit)` supplies the normalized value to Virtual Remap. The profile author can switch controllers without editing Python.

### Write to a bridge axis directly from Python

If your plugin owns an output, you can send the value directly. Use this alternative on an axis with no other mapping writing to it. Import `joystick_handling` from `gremlin` and add the following method to `StepDial`. Replace the example name and axis ID with the ones for your device.

```python
    def _write_bridge(self, value):
        name, axis_id = "GEX-Trim", 1
        matches = [device for device in joystick_handling.maestro_devices()
                   if device.name == name and device.connected and not device.disabled]
        if len(matches) != 1:
            return
        guid = matches[0].device_guid
        target = joystick_handling.get_output_target(guid)
        if target is None or target.kind != "maestro":
            return
        joystick_handling.set_axis(guid, axis_id, max(-1.0, min(1.0, value)))
```

In `_set_position`, call `self._write_bridge(new / self.limit)` immediately after updating `self.position`. Call `self._write_bridge(0.0)` in `start()` and `stop()` to center the output you own. Keep `setAxisInputValue` if other mappings also use the plugin axis.

The example skips missing or ambiguous device names. GEX checks the axis ID against the target's available axes. For a reusable plugin, let the user select the device and axis in Settings and save the device GUID and axis ID. The download leaves bridge routing to Virtual Remap so it can run without a particular controller.

## Respond to GEX events

Step Dial counts returns to center since the last mode change. Import `EventListener` from `gremlin.event_handler` and initialize `self._listener = None` in the constructor. Connect at profile start and disconnect at stop so reactivation does not accumulate callbacks.

```python
    def start(self):
        self.limit = self.settings.steps.value()
        self.position = 0
        self._reset_count()
        if self._listener is None:
            self._listener = EventListener()
            self._listener.runtime_mode_changed.connect(self._reset_count)

    def stop(self):
        if self._listener is not None:
            self._listener.runtime_mode_changed.disconnect(self._reset_count)
            self._listener = None

    def _reset_count(self, mode=None):
        with self._lock:
            self._centers = 0
```

`runtime_mode_changed` passes the new mode name. The optional argument also lets startup call the same reset method directly. To keep separate totals per mode, use the supplied name as a dictionary key. The editor has a separate `edit_mode_changed` signal. Use the runtime signal for logic that should only run during play.

## Send live data to a custom web panel

Step Dial serves an HTML page and a JSON endpoint through GEX Web Services. The page requests the latest count twice a second. This works well for a status display because a newly opened page gets the current total without replaying old events.

Import `json` and add `self.registerWebPanel("Dial monitor", handler=self._get_page)` to the constructor. GEX assigns a URL prefix and adds **Web Panels → Open Dial monitor** to the plugin pane. The GET handler receives the path relative to that prefix and returns an HTTP status, bytes and a MIME type.

```python
    def _get_page(self, path):
        if path == "":
            return 200, PAGE, "text/html; charset=utf-8"
        if path == "state":
            with self._lock:
                data = {"centers": self._centers}
            return 200, json.dumps(data).encode(), "application/json"
        return 404, b"Unknown path", "text/plain"
```

Define `PAGE` at module scope before exporting `plugin_class`. The relative URL keeps requests under the correct plugin mount. The next poll starts after the previous request completes.

```python
PAGE = b"""<!doctype html>
<title>Dial monitor</title>
<h1>Returns to center in this mode</h1>
<output id="count">Waiting...</output>
<script>
async function refresh() {
    const count = document.getElementById("count");
    try {
        const response = await fetch("./state", {cache: "no-store"});
        if (!response.ok) throw Error(response.status);
        count.textContent = (await response.json()).centers;
    } catch {
        count.textContent = "Disconnected";
    }
    setTimeout(refresh, 500);
}
refresh();
</script>"""
```

Enable Web Services and the overlay module in GEX, activate the profile and open **Dial monitor**. Press **Increase** and **Decrease** to see the count advance from 0 to 1. Switch runtime modes and the display should return to 0. If the page loads but the count stalls, inspect the browser’s network requests for `state`. A successful response looks like `{"centers": 1}`.

The HTTP handler runs on a worker thread. Copy shared values under the lock and release it before encoding the response. Keep Qt widgets out of the handler. Serve only data you intend to expose to clients that can reach the listener. For an embedded view, pass a `QWebEngineView` as the second argument to `registerWebPanel`. For browser-to-plugin commands, see the [POST handler contract](../user_plugin_api.md#mount-an-html-page-from-a-plugin).

## Check a GEX state in Python

Suppose **Increase** and **Decrease** should work only when the profile author has armed the dial. Create a Boolean state named `DialEnabled` on the [State device](../devices/state_device_user_guide.md) and map a switch to change it. Import `StateData` from `gremlin.ui.state_device`. Add this optional guard at the beginning of `_step` to restrict stepping, or put it in `_set_position` to restrict all four triggers.

```python
        enabled = StateData().getValue("DialEnabled")
        if enabled is not True:
            return True  # The trigger was handled. Leave the dial where it is.
```

`getValue()` returns `True` or `False` for a defined state and `None` for an unknown name. This example requires explicit permission to move. To let profiles without the state keep working, use `if enabled is False:` instead. Read the value at the point of use so changes take effect on the next press. Expression states evaluate when read.

## Publish and read telemetry

The downloaded plugin publishes the most recent movement as **Recent dial position**. A mapping, a panel and another plugin can all consume that reading. The dial also keeps its own position so it continues to work when the reading expires.

### Declare a source and publish a sample

Import `TelemetryArgument` and `TelemetryCommand` from `gremlin.telemetry`. GEX calls `register_telemetry()` after restoring the instance settings. Declare the point here so the picker can show it before the first sample arrives.

```python
    def register_telemetry(self):
        self.readings = self.registerTelemetrySource(
            "step-dial", module_name=self.name, max_age=2.0,
            commands=(TelemetryCommand("position", "Recent dial position",
                                       (TelemetryArgument("Position", "number"),)),))
```

In `_set_position`, immediately after publishing the axis, send the normalized sample. The trailing comma makes a one-argument tuple.

```python
            self.readings.publish_frame({"position": (new / self.limit,)})
```

GEX combines the namespace and path into `/step-dial/position`. The sample expires after two seconds without movement. Call `self.readings.clear()` in `stop()` so consumers see a clear immediately. For a continuous sensor, publish fresh samples while it is connected. A complete frame clears omitted points. Use `complete=False` for partial updates.

### Read data from another plugin or simulator

Use the telemetry picker to find the address and argument order. Another plugin can check the dial whenever its own trigger runs.

```python
from gremlin.telemetry import TelemetryHub

def recently_at_limit():
    args = TelemetryHub().latest("/step-dial/position")
    return args is not None and abs(args[0]) >= 1
```

A zero reading is valid. Missing, disabled or expired readings return `None`. To react to changes, subscribe in the consuming plugin's `start()` and remove the subscription in `stop()`. Initialize `self._unsubscribe = None` in its constructor.

```python
    def start(self):
        self._unsubscribe = TelemetryHub().register_change_handler(
            "step-dial", self._changed)

    def _changed(self, command, old_args, new_args):
        if command.path == "position":
            self.last_position = None if new_args is None else new_args[0]

    def stop(self):
        if self._unsubscribe is not None:
            self._unsubscribe()
            self._unsubscribe = None
```

The callback runs on the publisher's thread. Queue UI work onto the Qt thread. An explicit clear calls the handler with `new_args=None`. Expiration alone sends no event, so use `latest()` when freshness matters. See the [telemetry API](../user_plugin_api.md#telemetry) for additional options.

## Write a backing module

A backing module is a separate Python file that adds behavior to a host. Choose the host according to what should drive your code.

| Host | Where to select the file | Entry point |
| --- | --- | --- |
| Step Dial | **Settings → Choose telemetry module…** | A `TelemetryModule` subclass |
| A GEX Web Panel built in the designer | **Canvas → Python module** | Decorated page functions |
| Bitfocus Companion pages | **Bitfocus manager → Devices & settings → Profile backing module** | A public function selected on each key |

### Turn a telemetry reading into a mappable button

[Download dial_limit.py](../examples/dial_limit.py){ .md-button download="dial_limit.py" }

Save this file separately from `step_dial.py`. GEX creates the handler and calls it with the owning plugin's telemetry. The `module:` prefix identifies inputs contributed by the backing module.

```python
from gremlin.telemetry import TelemetryModule


class DialLimit(TelemetryModule):
    button_inputs = {"module:limit": "Reached either end"}

    def telemetry_changed(self, command, args):
        if command.path == "position" and args and abs(args[0]) >= 1:
            self.trigger_input("module:limit")
```

1. Stop the profile. Select **Step Dial → Settings → Choose telemetry module…** and choose the trusted `dial_limit.py` file. Python runs when the file is loaded.
2. Map **Reached either end** on the Step Dial device to a different sound from **Reached center**. Save and activate the profile.
3. With two steps per side, press **Increase** twice. The second press produces the limit sound. A third press leaves the axis unchanged and produces no new sample.

To support this in your own plugin, wire a file picker to `self.registerTelemetryModule(path)` while the profile is stopped. Pass `None` to clear the selection. See `_choose_module` and `_select_module` in the download. GEX saves the assignment and manages subscriptions. A moved profile may require local file selection again. Use `profile_start()` and `profile_stop()` for resources owned by the handler. See the [module hooks](../user_plugin_api.md#optional-telemetry-modules).

### Feed a designer page from the same reading

For a page created in the GEX designer, save the following as a separate page module. Select it on the canvas and bind a display's **Custom module** value to `dial_percent`. Each movement publishes a signed percentage. The page keeps the last displayed sample between movements.

```python
from gremlin.overlay_api import on_telemetry

@on_telemetry("/step-dial/position")
def show_position(ctx, position):
    ctx.publish("dial_percent", round(position * 100))
```

The designer supplies `ctx`. The earlier **Dial monitor** example serves its own HTML and JSON. See the [page backing module API](../overlay_module_api.md) for button clicks, navigation and widget updates.

## Send output to Bitfocus Companion

If Companion is installed, [connect it and publish a page](../devices/bitfocus_companion_setup_guide.md) using **Tools → Bitfocus manager…**. Keep Companion running and activate the profile. Choose one of the following ways to drive each key.

### Bind a display to telemetry

Select a display, click **Telemetry…** beside **Feedback**, choose `/step-dial/position`, and set **Argument index** to **0**. Use **Direct feedback** for the normalized number. To display a percentage, save this function in the profile's Bitfocus backing module and select **dial_percent** under **Update callback**.

```python
def dial_percent(value):
    return None if value is None else round(value * 100)
```

Use a label such as `{value}%`. With two steps per side, the first **Increase** displays 50%. The reading becomes unavailable after two seconds. A profile shares one Bitfocus module across its pages, so add the function to any existing module. See the [Bitfocus callback API](../devices/bitfocus_companion_setup_guide.md#bitfocus-callback-api).

### Write a persistent indicator directly

To keep a display at the last position until the dial moves again, reserve an indicator and a numeric display for Python. Choose **Direct feedback** and leave **Feedback** and **Press / release** empty so automatic updates do not overwrite them. Add this method to `StepDial` and call `self._update_panel()` after assigning `self.position = new` in `_set_position`. Enable the call only for profiles that use Companion.

```python
    def _update_panel(self):
        panel = self.profile.bitfocus
        panel.set_button(8, 0, 0, self.position == 0)
        panel.set_value(8, 0, 1, round(100 * self.position / self.limit))
```

Replace **8** with the published page number. Pages start at 1. Rows and columns start at 0. The first call lights the top-left key at center. The second writes the percentage one key to its right. For a multi-key display, address the leftmost key. A telemetry backing module accesses the same controller as `self.plugin.profile.bitfocus`.

These calls queue visual updates without running key actions or sending OSC commands. The controller exists even if Companion is offline, so its presence cannot confirm delivery. Check the published page and key coordinates if nothing changes. The downloadable dial works without Companion.

## Learn from the delivered plugins

Find these files under `plugins/` beside `gremlinEx.exe` or at the repository root. Each demonstrates a different part of the same API.

### ScreenSnapShot — separate a request from its result

Open `screenshot/ScreenSnapShot.py`. Follow **Take screenshot** from `registerTrigger` to `_take_screenshot`. The capture runs asynchronously. The plugin exposes **Screenshot started** and **Screenshot saved** as separate mappable buttons. The completion callback checks that the original profile session is still active before it pulses **Screenshot saved**. This keeps a late completion from firing a mapping in a newly started profile.

For a file or folder setting, look at `ScreenshotPanel`. It combines a GEX path control with a **Reveal** button and writes `save-path` only when the user supplies a custom folder. [Try the screenshot demo profile](screenshot_user_guide.md).

### OpenTrack — turn a stream into axes

Open `opentrack/OpenTrack.py`. `OpenTrackSettings` stores the UDP port and shortcuts. `OpenTrackPlugin` loops over `AXES` to register X, Y, Z, Yaw, Pitch and Roll. `decode_pose` scales and limits each reading. `_publish_pose` divides the signed sample by 32767 and sends only changed values. If packets stop, `_poll` publishes a neutral pose so a lost connection does not leave an axis deflected.

Use this pattern for a sensor whose channels are known in advance. [Configure OpenTrack](../devices/opentrack_user_guide.md).

### Star Citizen — keep mappings when labels change

Open `starcitizen/StarCitizen.py`. `register_telemetry_inputs` iterates available definitions. `_register_telemetry_input` supplies a readable label, a tooltip and a stable `input_key` such as `telemetry:42`. A label can change without breaking the saved mapping. `_mapped_key` shows how this plugin chooses among mappings in the active mode, its ancestors and Master.

For game setup and the plugin’s own extension points, see the separate [Star Citizen plugin guide](../devices/star_citizen_user_guide.md), [inputs and triggers](../devices/star_citizen_inputs.md) and [backing module API](../devices/star_citizen_module_api.md).

## Troubleshoot a new plugin

| Symptom | What to check |
| --- | --- |
| The plugin will not load | Check the GEX log for import errors. Verify that `plugin_class` points to the class itself and that the file is still at the saved path. |
| Settings appear but the device tab is missing | Check that the constructor registered an input. Enable **Options → Modules → Show plugin inputs as device tabs** or use **Map Plugin Inputs**. |
| The callback runs but no action fires | Activate the correct profile, check both mode restrictions and confirm that the input has a mapped action. Pass the registered key to the event method. |
| A setting resets after reload | Save the profile, check the panel name and verify that both XML hooks use the same attribute name. |

Continue with the [User Plugin API](../user_plugin_api.md) for input observers, module conditions, telemetry and embedded web panels.
