# User Plugin API

GEX provides an API to facilitate the creation of custom plugins.  The API described in this document assist with the writing of the plugin to add custom functionality while making it easier to integrate with the GEX UI, the binding system, and the ability to execute GEX mappings.

There are two methods.  For compatibility purposes, the legacy mechanism is supported for compatibility with Joystick Gremlin R13 profiles.
The second method exposes the features of GEX and is more in line with the C++ concept of an interface, that Python unfortunately does not have, but the concept is similar, and the plugin in this case is derived by implementing objects derived from provided base classes.

A plugin is a single Python file that gets added to a profile at design time.  At runtime, the plugin code can accept any input from GEX, and trigger a mapping, or other custom internal functions as appropriate.

Add a Python file through the **Plugins** tab of a GEX profile. GEX imports the file to discover its configuration and loads configured instances when the profile starts. Delivered plugins live in `plugins/` beside the executable or at the repository root for debug runs. Profiles store portable paths to delivered plugins so they use the version from the current GEX installation. Examples such as TrackIR remain under `examples/` in the source tree. Choose module-level variables and decorators for a script, or use a class-based plugin to add a settings panel, user-defined bindings, and mappable outputs.

## Plugin configuration

Declare configuration variables at module scope and import them from `gremlin.user_plugin`. Each instance has its own saved values. Read a variable's `.value` in runtime callbacks. Give each variable a unique, stable label because GEX uses it to find the saved setting.

| API | Purpose |
| --- | --- |
| `name()` | Optional function in your plugin that returns its display name. GEX uses the file path when a name is unavailable. |
| `StringVariable`, `BoolVariable` | Text field and checkbox. |
| `IntegerVariable`, `FloatVariable` | Numeric fields with `initial_value`, `min_value`, and `max_value`. |
| `SelectionVariable`, `ModeVariable` | Choose from an `option_list` with an optional `default_index`, or select a profile mode. |
| `PhysicalInputVariable`, `VirtualInputVariable` | Pick a physical or vJoy input. Pass `valid_types` to limit selection to specific `InputType` values. Both expose `input_id`. The physical selection exposes `device_guid` and the vJoy selection exposes `vjoy_id`. |
| `ButtonVariable` | Invokes a no-argument `callback` when clicked. Pass an optional icon name such as `"mdi.web"` or a Qt `QIcon`. |

Use `is_optional=True` if an unset field should still allow activation. The value of an unset optional physical input is `None`.

## Class-based plugins

Derive from `AbstractPluginModule` in `gremlin.ui.user_plugin_management`. Accept `profile=None, *, instance_id=None` in the constructor and pass both arguments to the base class. Set the class's `name` and export the class as `plugin_class`.

Register panels, triggers, and inputs in `__init__` so GEX can display them while the profile is stopped. Override `start()` and `stop()` if your plugin needs to start or release resources with the profile. Override `on_added()` to initialize profile content when the user first adds the plugin. A profile can use class-based and decorator-based plugins together.

| API | Purpose |
| --- | --- |
| `pluginPanelWidget` | A Qt widget with a `main_layout` and XML hooks. Override `to_xml()` and `from_xml(node, data=None, extra_data=None)` and call the base methods to preserve the panel's identity. |
| `registerPanelWidget(name, widget)` | Adds a Qt widget to the instance configuration pane. The name is shown above the widget. |
| `registerInputViewerWidget(name, factory)` | Lists a custom display under **Input Viewer > Plugin Inputs**. The zero-argument factory creates a new Qt widget when the user selects it. |
| `registerTrigger(trigger_name, description=None, tooltip=None, callback=...)` | Adds a binding under **Configure Triggers**. The callback receives the registered name and returns whether it handled the request. Users can bind a keyboard key, a joystick or gamepad button, or a configured OSC or MIDI trigger input. They can also scope the binding to a profile mode. |
| `registerInputItem(name, mode="master", description=None, tooltip=None, callback=None, *, input_type=InputType.JoystickButton, input_key=None)` | Creates a mappable button or axis under **Map Plugin Inputs**. Pass `InputType.JoystickAxis` for an axis. The default `"master"` makes an input available in all modes. A named mode applies in that mode and its descendants. Set an optional stable input key when a display name can change. |
| `registerInputHandler(callback, *, input_key=None)` | Calls `callback(item, event)` for each active button press, release, or axis sample from this instance. Pass a registered key to observe only that input. A pulse produces two calls. Canceled pulses and preview-only samples produce none. Call the returned function to unsubscribe. |
| `setButtonInputState(name, pressed)` | Emits a single button edge for inputs that remain pressed until the source reports a release. |
| `triggerInputItem(name)` | Emits a button press and release while the profile is running in an eligible mode. If the button has an optional callback, GEX passes it the input name and emits the pulse when it returns true. |
| `setAxisInputValue(name, value)` | Emits a normalized axis sample from −1 to +1 while the profile is running in an eligible mode. |
| `registerWebPanel(name, widget=None, *, prefix=None, handler, post_handler=None)` | Serves a page and its assets through GEX Web Services. Supply a `QWebEngineView` to open the page inside GEX. The request handlers follow the [HTTP handler contract](#mount-an-html-page-from-a-plugin). |

Each plugin instance with registered inputs gets its own device tab by default. Open that tab or click **Map Plugin Inputs** in the plugin settings to edit the same profile mappings. To hide plugin device tabs, clear **Show plugin inputs as device tabs** under **Options > Modules**. Instances that only register panels or triggers stay in **Plugins**.

Set the optional class attribute `description` to customize the device tab tooltip. GEX uses the plugin class docstring when this attribute is empty.

Keep registered names stable across plugin versions. GEX uses them to restore the trigger bindings, input mappings, and panel XML saved for each instance.

### Input viewer widgets

Call `self.registerInputViewerWidget("Telemetry", MyTelemetryWidget)` in the plugin constructor. If the widget needs the plugin instance, use `lambda: MyTelemetryWidget(self)`. The factory runs on the Qt UI thread. The viewer owns the returned widget and calls its optional `unhook()` method before removal. Use that method to stop timers and unsubscribe from any external data feeds.

GEX remembers the selection by instance ID and viewer name. If the plugin is unloaded or the viewer is no longer registered, GEX skips the missing display. A plugin can offer a viewer without registering any mappable inputs.

The **Star Citizen Telemetry** viewer starts with available readings and then lists changes to enabled telemetry points. Each line shows a timestamp, the reading, its parameter values and the telemetry address. Select **10**, **30**, **50** or **100** to set the history limit. The default is **30**.

### Input handlers

```python
from gremlin.event_handler import Event
from gremlin.ui.user_plugin_management import pluginInputItem


def on_input(item: pluginInputItem, event: Event) -> None:
    print(item.plugin_input_name, event.value)
```

Pass `on_input` to `self.registerInputHandler(on_input)`. The event value is a `bool` for a button edge or a normalized `float` for an axis sample.

### Telemetry

Override `register_telemetry()` to declare points after GEX restores the plugin instance’s settings. Call `registerTelemetrySource(module, commands=..., module_name=None, max_age=2.0, on_change=None)` with a single OSC namespace and one or more `TelemetryCommand` definitions. Each definition declares a relative path, display label, and ordered arguments with types such as `number`, `boolean`, or `text`.

The returned source publishes read-only telemetry to GEX. Registered points appear in the telemetry picker for mappings, conditions, and overlays while the plugin is loaded.

```python
from gremlin.telemetry import TelemetryArgs, TelemetryArgument, TelemetryCommand
from gremlin.ui.user_plugin_management import AbstractPluginModule


class FlightMonitor(AbstractPluginModule):
    name = "Flight Monitor"

    def register_telemetry(self):
        self.telemetry = self.registerTelemetrySource(
            "flight-monitor",
            module_name=self.name,
            on_change=self.telemetry_changed,
            commands=(
                TelemetryCommand(
                    "airspeed",
                    "Airspeed",
                    (TelemetryArgument("Speed", "number", "kt"),),
                ),
            ),
        )

    def telemetry_changed(
        self, command: TelemetryCommand, old_args: TelemetryArgs | None, new_args: TelemetryArgs | None
    ) -> None:
        if command.path == "airspeed":
            self.airspeed = new_args[0] if new_args is not None else None

    def report_airspeed(self, knots: float) -> None:
        self.telemetry.publish_frame({"airspeed": (knots,)})


plugin_class = FlightMonitor
```

Use `send_message("/flight-monitor/airspeed", knots)` for an individual update, or `publish_frame(..., complete=False)` to update several points while retaining earlier readings. A complete frame clears absent points. Call `clear()` when the data source goes offline. Readings expire after `max_age` seconds without an update. GEX removes the catalog and cached readings when the final instance using that namespace unloads.

`TelemetryArgs` is `tuple[bool | int | float | str, ...]`. The handler receives the registered `TelemetryCommand` and two ordered argument tuples, matching `TelemetryHub.latest()`. The first reading or a reading after expiration has `old_args=None`. Clearing a point, disabling it, or leaving it out of a complete frame gives `new_args=None`. Repeating an unexpired value produces no call. Expiration alone does not schedule a callback.

To subscribe after registering a source, use `self.registerTelemetryHandler(module, callback)`. Each subscribing instance sees updates from all publishers in that namespace. Closing the source removes its handlers. Code outside the plugin can use `TelemetryHub().register_change_handler(module, callback)`. Both registration methods return a function you can call to unsubscribe.

Input and telemetry handlers run synchronously on the thread that emits the event or updates the reading. Keep them short and use a queued Qt signal for UI updates. GEX logs handler exceptions and continues dispatching.

### Optional telemetry modules

A plugin can let the user select a Python file with `self.registerTelemetryModule(path)` while the profile is stopped. Pass `None` to clear the selection. The method returns the handler, also available as `self.telemetry_module`. The path and any load error are available as `self.telemetry_module_path` and `self.telemetry_module_error`. An unconfigured plugin has no handler or extra XML.

Select only trusted files. GEX imports the file to inspect its classes, so top-level Python executes at selection and profile load. GEX remembers locally selected paths separately from the profile. When moving the profile to another machine, select the file there before use.

Define one subclass of `gremlin.telemetry.TelemetryModule` in the file. If the file defines several, export the desired class as `telemetry_class`. See the [Star Citizen backing module walkthrough](devices/star_citizen_module_api.md) and [commented voice cue example](examples/star_citizen_voice_cues.py) for a runnable handler.

| Hook | When GEX calls it |
| --- | --- |
| `from_xml(self, node, data=None, extra_data=None)` | On restore, with the plugin’s `<telemetry-module>` element containing the saved attributes and children. |
| `to_xml(self, parent_node)` | On save, write attributes or children directly into the same kind of element. GEX owns `file-name`. A zero-argument hook can also return a child element. |
| `profile_start(self)` | Once per activation, before the initial readings. |
| `telemetry_changed(self, command, args)` | Once for each live reading already present at startup, then on new or changed readings and clears. Use `command.path` to identify the point. `args` is a `TelemetryArgs` tuple or `None` on clear. |
| `telemetry_changed(self, command, old_args, new_args)` | Alternative signature for comparing values. The first reading has `old_args=None`. |
| `profile_stop(self)` | Once after disconnecting the telemetry callbacks. |

The handler runs on the plugin’s Qt thread. Keep the hooks short. Use `self.plugin` to access the owner and its profile, and `self.sources` for current telemetry publishers. Call `self.trigger_input(key)` to pulse an existing mapped button, `self.trigger_output(name)` to execute a registered trigger, or `self.send_osc(address, value)` to send a value through the configured OSC client. The normal GEX imports, relative imports, and decorators from `gremlin.input_devices` work in the file. Use decorators on module functions or instance methods. GEX installs them when the profile runs.

#### Mappable telemetry inputs

Declare stable keys beginning with `module:` and a display label for each input.
GEX adds them to the owning plugin's input list on selection. Assign actions there
and save the profile. The keys and their action containers remain in the profile
if the script is missing or cleared, so selecting it again preserves the mappings.

```python
class Monitor(TelemetryModule):
    button_inputs = {"module:alarm": "Alarm", "module:hold": "Hold"}
    axis_inputs = {"module:level": "Level"}

    def telemetry_changed(self, command, args):
        if command.path == "level":
            level = args[0] if args else 0.0
            self.set_axis("module:level", max(-1.0, min(1.0, level)))
            self.set_button("module:hold", level > 0.5)
```

Use `trigger_input("module:alarm")` for a press and release. Use `set_button` for
individual edges and `set_axis` for finite values from −1 to 1. Release held outputs
when data clears and in `profile_stop`. The `has_mapping(key)` method checks for
configured containers. Individual actions can still have their own conditions.

### Module conditions

The plugin can define optional module conditions that allow a profile to test for a plugin specific feature.  The condition will show when the module is loaded in the list of available module conditions.  The callback has no parameters and returns True if the condition succeeds, or False if it fails (which will terminate the mapping).

Note that should the module not be loaded by the user, and the condition persist in the profile, that condition when evaluated by GEX will fail automatically.  GEX will always fail module conditions that cannot be located.

Override `register_conditions()` to expose one or more conditions to the profile. GEX calls this hook after it restores the plugin instance's settings. Use a presence condition to detect whether the profile contains the plugin. Select the plugin instance and click **Module Conditions** to see the names and descriptions it registered.

| API | Purpose |
| --- | --- |
| `registerCondition(condition_id, name, callback, description="")` | Registers a condition using a unique GUID string, a display name, a callback, and an optional description shown in the picker. |
| `registerPresenceCondition(condition_id, name, description="")` | Registers a condition that stays true while any instance of the plugin is present in the profile. Use a stable GUID shared by all instances. |
| `unregisterCondition(condition_id)` | Removes the instance's registration. Returns `True` if it removed a condition. |

This example exposes a condition that is true while the plugin is running.

```python
from uuid import UUID, uuid5

from gremlin.ui.user_plugin_management import AbstractPluginModule


class ExamplePlugin(AbstractPluginModule):
    name = "Example Plugin"
    version = "1.0"

    def __init__(self, profile=None, *, instance_id=None):
        super().__init__(profile, instance_id=instance_id)
        self.running = False

    def register_conditions(self):
        self.running_condition_id = str(uuid5(UUID(self.id), "example-plugin.running"))
        self.registerCondition(
            self.running_condition_id,
            "Example Plugin running",
            callback=self.is_running,
            description="True between this plugin instance's start and stop hooks.",
        )

    def start(self):
        self.running = True

    def stop(self):
        self.running = False

    def is_running(self):
        return self.running


plugin_class = ExamplePlugin
```

Add the file through the **Plugins** tab. In a container or action's **Conditions** editor, add **Module Condition**, select **Example Plugin running**, and choose **Is true** or **Is false**.

GEX saves the GUID in the mapping. Keep the GUID stable across profile reloads and plugin updates. The example derives it from the saved instance ID and a fixed string, so multiple instances can each register their own condition. GEX calls the callback without arguments on the thread evaluating the mapping. Return a boolean and keep the callback fast. If the registration is unavailable or the callback raises, GEX treats the predicate as false, which can satisfy an **Is false** comparison.

To remove the example condition at runtime, call `self.unregisterCondition(self.running_condition_id)`. Registration changes take effect the next time the mapping is evaluated. GEX removes a plugin instance's registrations when the instance is detached or its profile is unloaded.

Internal modules and module-level scripts can publish an application-wide condition with `gremlin.module_conditions.module_conditions.register(condition_id, name, callback, description="")` and remove it with `.unregister(condition_id)`.

### Example using ScreenSnapShot

[See Build a screenshot plugin in Use Cases and Solutions](use_cases_and_solutions.md#screenshot-plugin).

## Decorators

Import decorators and factories from `gremlin.input_devices`.

| Decorator | Handler | When it runs |
| --- | --- | --- |
| `@gremlin_start()` | `handler()` | Profile activation. |
| `@gremlin_stop()` | `handler()` | Profile deactivation. |
| `@gremlin_mode()` | `handler(mode)` | Runtime mode change. The argument is the new mode name. |
| `@gremlin_state()` | `handler(event)` | Local or remote output state change. The event provides `is_local`, `is_remote`, and `is_broadcast_enabled`. |
| `@periodic(interval)` | `handler()` | At the given interval in seconds on a worker thread while the profile is running. |
| `@keyboard(key_name, mode, always_execute=False)` | `handler(event)` | Key press or release in the named mode. |
| `@joystick.button(input_id)`, `@joystick.axis(input_id)`, `@joystick.hat(input_id)` | `handler(event)` | Input on a `JoystickDecorator(name, device_guid, mode)`. A configured `PhysicalInputVariable` can create the decorator with `create_decorator(mode)`. |
| `@osc.message(address, always_execute=False)` | `handler(event)` | OSC input for an `OscDecorator(mode)`. `event.value` carries the first OSC argument. |

Use `event.is_pressed` to handle a key or button press and `event.value` for an axis, hat, or OSC input. Input decorators accept `always_execute=True` to run when GEX pauses normal input processing. Supported callbacks can request `vjoy`, `joy`, or `keyboard` by naming the corresponding parameter. Use `gremlin.util.InvokeUiMethod(callback, *args)` to move Qt UI work onto the UI thread.

## Send an OSC trigger

[See Send an OSC trigger in Use Cases and Solutions](use_cases_and_solutions.md#send-an-osc-trigger).

## Mount an HTML page from a plugin

For a page you build with the Overlay/Web designer, attach a [page backing module](overlay_module_api.md) under **Canvas → Python module**. For custom HTML and JSON handlers, class-based plugins can use `registerWebPanel()`. Decorator-based plugins can register their handlers directly through `gremlin.ui.obs_overlay.websocket_server`. Both use the shared Overlay/Web listener.

Enable **Overlay** and **Web Services** in GEX. When using the direct HTTP API, a plugin can register its mount in `@gremlin_start()` and unregister it in `@gremlin_stop()`. For a page that opens while the profile is stopped, enable design-time Web Services and register the handlers before opening the page. Remove design-time mounts when the profile unloads.

| API | Contract |
| --- | --- |
| `register_http_get_mount(prefix, handler, *, page_name=None, post_handler=None)` | Register a prefix such as `/my-plugin/`. Include both slashes and use one segment containing letters, digits, hyphens, or underscores. Registering the same prefix replaces the previous registration. Set `page_name` to list the page in the web index and in `/api/session`. |
| `unregister_http_get_mount(prefix, handler)` | Remove the registration by passing the same prefix and GET handler object. |
| `overlay_web_url(host, port, page_id=None)` | Format a listener URL with an optional overlay page ID. |

The GET handler receives `relative_path`. It gets an empty string for the mount root and a value such as `app.js` for an asset. The query string is omitted. The optional POST handler receives `(relative_path, payload)`. Both handlers return `(status_code, body_bytes, content_type)`. POST requests require a same-origin `Origin` header, `Content-Type: application/json`, and a JSON object in a body of at most 65,536 bytes. Validate the object's fields in your handler.

Handlers run on HTTP worker threads. Synchronize shared state and use `InvokeUiMethod` for Qt UI updates. Map static assets to explicit files. Use a trusted network for mounts. Any client that can reach the listener can reach the mount, and same-origin checks do not authenticate clients.

Call `gremlin.ui.obs_overlay.OverlayManager().web_index_url()` on the UI thread to request the server and get the local index URL. It returns `None` if the listener is unavailable. Use `urllib.parse.urljoin(index_url, prefix)` to get the mount URL.

This minimal plugin uses a fixed OSC address on the server. The browser only requests the test pulse.

```python
from gremlin.input_devices import gremlin_start, gremlin_stop
from gremlin.ui.obs_overlay import OverlayManager
from gremlin.ui.obs_overlay.websocket_server import (
    register_http_get_mount, unregister_http_get_mount,
)
from gremlin.user_plugin import send_osc_trigger
from gremlin.util import InvokeUiMethod

PREFIX = "/plugin-osc-demo/"
PAGE = b"""<!doctype html>
<button id="test">Test OSC pulse</button>
<script>
  document.getElementById("test").onclick = () => fetch("test", {
    method: "POST",
    headers: {"Content-Type": "application/json"},
    body: JSON.stringify({pulse: true}),
  });
</script>"""


def serve(path):
    if path in ("", "index.html"):
        return 200, PAGE, "text/html; charset=utf-8"
    return 404, b"Not found", "text/plain; charset=utf-8"


def post(path, payload):
    if path != "test":
        return 404, b'{"error":"Unknown action"}', "application/json"
    if payload.get("pulse") is not True:
        return 400, b'{"error":"Expected pulse"}', "application/json"
    send_osc_trigger("/plugin/demo/pulse")
    return 202, b'{"accepted":true}', "application/json"


@gremlin_start()
def mount_page():
    register_http_get_mount(PREFIX, serve, page_name="OSC demo", post_handler=post)
    InvokeUiMethod(lambda: OverlayManager().web_index_url())


@gremlin_stop()
def unmount_page():
    unregister_http_get_mount(PREFIX, serve)
```
