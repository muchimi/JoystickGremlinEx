# User Plugin API

GEX provides an API to facilitate the creation of custom plugins.  The API described in this document assist with the writing of the plugin to add custom functionality while making it easier to integrate with the GEX UI, the binding system, and the ability to execute GEX mappings.

There are two methods.  For compatibility purposes, the legacy mechanism is supported for compatibility with Joystick Gremlin R13 profiles.
The second method exposes the features of GEX and is more in line with the C++ concept of an interface, that Python unfortunately does not have, but the concept is similar, and the plugin in this case is derived by implementing objects derived from provided base classes.

A plugin is a single Python file that gets added to a profile at design time.  At runtime, the plugin code can accept any input from GEX, and trigger a mapping, or other custom internal functions as appropriate.

Add a Python file through the **Plugins** tab of a GEX profile. GEX imports the file to discover its configuration and loads configured instances when the profile starts. Choose module-level variables and decorators for a script, or use a class-based plugin to add a settings panel, user-defined bindings, and mappable outputs.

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

Register panels, triggers, and inputs in `__init__` so GEX can display them while the profile is stopped. Override `start()` and `stop()` if your plugin needs to start or release resources with the profile. A profile can use class-based and decorator-based plugins together.

| API | Purpose |
| --- | --- |
| `pluginPanelWidget` | A Qt widget with a `main_layout` and XML hooks. Override `to_xml()` and `from_xml(node, data=None, extra_data=None)` and call the base methods to preserve the panel's identity. |
| `registerPanelWidget(name, widget)` | Adds a Qt widget to the instance configuration pane. The name is shown above the widget. |
| `registerTrigger(trigger_name, description=None, tooltip=None, callback=...)` | Adds a binding under **Configure Triggers**. The callback receives the registered name and returns whether it handled the request. Users can bind a keyboard key, a joystick or gamepad button, or a configured OSC or MIDI trigger input. They can also scope the binding to a profile mode. |
| `registerInputItem(name, mode="master", description=None, tooltip=None, callback=None)` | Creates and returns a `pluginInputItem`, a button users can map to containers and actions. The instance's `pluginInputItemListModel` holds the inputs shown under **Map Plugin Inputs**. The default `"master"` makes an input available in all modes. A named mode applies in that mode and its descendants. |
| `triggerInputItem(name)` | Emits a press and release while the profile is running in an eligible mode. If the input has an optional callback, GEX passes it the input name and emits the pulse when it returns true. |
| `registerWebPanel(name, widget=None, *, prefix=None, handler, post_handler=None)` | Serves a page and its assets through GEX Web Services. Supply a `QWebEngineView` to open the page inside GEX. The request handlers follow the [HTTP handler contract](#mount-an-html-page-from-a-plugin). |

Keep registered names stable across plugin versions. GEX uses them to restore the trigger bindings, input mappings, and panel XML saved for each instance.

### Example using ScreenSnapShot

ScreenSnapShot captures the focused window's client area with visible overlays and saves a PNG. **Take screenshot** and **Reveal screenshot folder** are bindings that call into the plugin. **Screenshot saved** is a mappable input that the plugin pulses after a successful save. The examples below are excerpts from the bundled source. [ScreenSnapShot.py](https://github.com/muchimi/JoystickGremlinEx/blob/develop/plugins/screen%20snapshot/ScreenSnapShot.py)

#### Build a settings panel

`ScreenshotPanel` derives from `pluginPanelWidget` and adds a GEX `QPathLineItem` and a **Reveal** button to `main_layout`. Leave **Save folder** blank to use `screenshots` in the current GEX profile folder. The field shows that location as a hint. **Browse** opens a Qt directory picker for choosing a custom folder.

```python
import logging
from pathlib import Path

from PySide6 import QtWidgets

from gremlin.config import Configuration
from gremlin.ui.ui_common import QDataPushButton, QPathLineItem, getHContainer
from gremlin.ui.user_plugin_management import pluginPanelWidget

syslog = logging.getLogger("system")


class ScreenshotPanel(pluginPanelWidget):
    def __init__(self):
        super().__init__("Settings")
        folder = Path(Configuration().data_path()) / "screenshots"
        try:
            folder.mkdir(parents=True, exist_ok=True)
        except OSError:
            syslog.warning("Could not create the default screenshot folder %s", folder, exc_info=True)
        self.default_path = str(folder)
        self.path_widget = QPathLineItem(
            header="Save folder",
            text="",
            dir_mode=True,
            button_label="Browse",
            callback_open=self._browse,
            empty_path=self.default_path,
        )
        reveal_button = QDataPushButton(
            "Reveal",
            tooltip="Open the screenshot folder in File Explorer",
            clicked=self.reveal_folder,
        )
        self.main_layout.addWidget(
            getHContainer(
                [(self.path_widget, 1), reveal_button],
                right_stretch=False,
                widget_only=True,
            )
        )

    @property
    def save_path(self):
        return self.path_widget.text().strip() or self.default_path

    def _browse(self, widget):
        folder = Path(self.save_path).expanduser()
        while not folder.is_dir() and folder != folder.parent:
            folder = folder.parent
        selected = QtWidgets.QFileDialog.getExistingDirectory(self, "Screenshot save folder", str(folder))
        if selected:
            widget.setText(selected)
```

The panel stores a custom folder in the per-instance `save-path` XML attribute. A missing or blank attribute leaves the field blank and uses the current profile's default folder. These methods belong to `ScreenshotPanel`.

```python
def to_xml(self):
    node = super().to_xml()
    custom_path = self.path_widget.text().strip()
    if custom_path:
        node.set("save-path", custom_path)
    return node


def from_xml(self, node, data=None, extra_data=None):
    super().from_xml(node, data, extra_data)
    self.path_widget.setText(node.get("save-path", ""))
```

#### Register the bindings and the mappable input

Each call to `registerTrigger()` supplies a name that appears under **Configure Triggers** and the callback to run on press. `registerInputItem()` makes **Screenshot saved** available under **Map Plugin Inputs** in all modes.

```python
from collections import deque
from threading import Lock

from gremlin.ui.user_plugin_management import AbstractPluginModule
from gremlin.util import InvokeUiMethod


class ScreenSnapShot(AbstractPluginModule):
    name = "ScreenSnapShot"
    version = "1.0"
    SAVED_TRIGGER = "Screenshot saved"

    def __init__(self, profile=None, *, instance_id=None):
        super().__init__(profile, instance_id=instance_id)

        self._capture_lock = Lock()
        self._captures = deque()
        self._worker_running = False
        self._panel = self.registerPanelWidget("Settings", ScreenshotPanel())

        self.registerTrigger(
            "Take screenshot",
            description="Save the focused window's game area, including visible overlays, as a PNG.",
            callback=self._take_screenshot,
        )

        self.registerTrigger(
            "Reveal screenshot folder",
            description="Open the configured screenshot folder in File Explorer.",
            callback=self._reveal_screenshot_folder,
        )

        self.registerInputItem(self.SAVED_TRIGGER, description="Fires after a screenshot is saved.")

    def _reveal_screenshot_folder(self, _name):
        InvokeUiMethod(self._panel.reveal_folder)
        return True
```

The full module exports `plugin_class = ScreenSnapShot` so GEX can load it. The folder binding uses `InvokeUiMethod()` to run the same panel callback as the **Reveal** button on the UI thread.

#### Queue the capture and emit the output after saving

`_take_screenshot()` records the foreground window, save folder, and profile session when the binding fires. A `True` return means the worker accepted the request. The worker skips queued requests from earlier profile runs.

```python
def _take_screenshot(self, name):
    hwnd = foreground_window()
    if not hwnd:
        return False
    session = EventHandler().plugin_session
    with self._capture_lock:
        self._captures.append((hwnd, self._panel.save_path, session))
        if not self._worker_running:
            self._worker_running = True
            try:
                Thread(target=self._capture_pending, name="GEX screenshot", daemon=True).start()
            except Exception:
                self._worker_running = False
                self._captures.pop()
                raise
    return True
```

The worker writes the PNG through `QtCore.QSaveFile`. After `commit()` succeeds, it schedules `InvokeUiMethod(self._screenshot_saved, session)`. The completion method checks the session again because the profile can stop or restart during the save.

```python
def _screenshot_saved(self, session):
    if session is EventHandler().plugin_session:
        self.triggerInputItem(self.SAVED_TRIGGER)
```

A capture or save failure is logged and leaves **Screenshot saved** inactive. This lets users map actions that should run only after a file is available.

#### Try it in GEX

Open `screenshot_demo_profile.xml` from the bundled `plugins\screen snapshot` folder. Activate the profile, focus a window, and press **Print Screen**. The plugin saves a PNG in the GEX profile's `screenshots` folder, then says “screenshot saved” through local text-to-speech.

To set up ScreenSnapShot in another profile, follow these steps.

1. In the profile's **Plugins** tab, click **Add Plugin** and select `screen snapshot\ScreenSnapShot.py`. GEX copies the bundled plugin into `%USERPROFILE%\Joystick Gremlin Ex\plugins\screen snapshot` on startup.
2. Set **Save folder**. Under **Configure Triggers**, select **Take screenshot**. Use **Select Keys** for a keyboard binding, or **Listen** to capture a joystick or gamepad button, a configured OSC trigger, or a configured MIDI input. To assign a device input manually, choose **Device** and **Input**, then click **Set Binding**. Optionally choose a mode. Click **OK** to apply the edits or **Cancel** to discard them.
3. Open **Map Plugin Inputs**, select **Screenshot saved**, and add a container and a **Play Sound/TTS** action. Enter a phrase such as “Screenshot saved” and set the action to run on the press so it plays once per saved image.
4. Activate the profile, focus the game, and use the binding. Keep the game focused until capture finishes. Check that the PNG appears in the save folder and that the mapped action runs.

For development, put private plugins in the checkout's `local_plugins` folder. Run `sync_plugins.cmd` to copy public and local plugins into the profile's `plugins` folder. The script accepts an optional profile folder for testing. Distribution builds package the public `plugins` folder.

With OSC enabled and the profile active, another GEX plugin can invoke the bundled screenshot trigger using its default address.

```python
from gremlin.user_plugin import send_osc_trigger

send_osc_trigger("/plugin/screensnapshot/take-screenshot")
```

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

`gremlin.user_plugin.send_osc_trigger(address, duration_ms=125)` sends integer `1` to the local GEX OSC device and integer `0` after the specified duration. You can call it from a plugin callback, worker thread, web handler, or [Overlay/Web backing module](overlay_module_api.md#trigger-a-local-osc-mapping).

Use a literal OSC address that starts with `/`. Matching is case-insensitive. Leave the address blank to disable the trigger. GEX also skips delivery when the OSC module is disabled. A non-string address raises `TypeError`. An invalid address or duration raises `ValueError`. The duration must be a positive integer in milliseconds.  For example, 250 for 1/4 of a second.

When OSC is enabled, GEX creates an internal OSC address for every plugin trigger, even if it has no device binding. The default is `/plugin/<plugin-name>/<binding-name>` with lowercase names and spaces replaced by hyphens. For example, ScreenSnapShot exposes `/plugin/screensnapshot/take-screenshot`. Edit the address under **OSC → Plugin Bindings** or **Plugins → Configure Triggers**. Clear the field to restore the default and click **OK** to apply the change. GEX warns and rejects an edited address that conflicts with another plugin address or OSC device input anywhere in the profile. The trigger runs on a press and follows its configured profile mode.

To trigger a plugin from voice recognition, add a **Map to OSC** action to the voice input. Send to the host IP and input port shown in GEX’s OSC settings. Use the plugin trigger’s address and send one argument, `1` on press and `0` on release. Plugins can send the same command using `send_osc_trigger`, which defaults to a 125 ms pulse.

The call does not wait for the release. Pulses to the same address queue in order, with a low interval between them. Different addresses pulse independently. For other OSC mappings, [add the address to the OSC device](devices/osc_device_user_guide.md), and map argument 1. Assign a voice prompt to the press if it should play once per pulse. For external OSC destinations, use a **Map to OSC** action.

```python
from gremlin.input_types import InputType
from gremlin.user_plugin import (
    ModeVariable, PhysicalInputVariable, StringVariable, send_osc_trigger,
)

mode = ModeVariable("Trigger mode", "Mode where the button is active.")
button = PhysicalInputVariable(
    "Trigger button", "Button that sends the OSC pulse.",
    valid_types=[InputType.JoystickButton], is_optional=True,
)
address = StringVariable(
    "OSC address", "Leave blank to disable the pulse.", "", is_optional=True,
)

if button.value is not None:
    @button.create_decorator(mode.value).button(button.input_id)
    def trigger_pressed(event):
        if event.is_pressed:
            send_osc_trigger(address.value)
```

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
