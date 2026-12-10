# Overlay/Web Backing Module API

A backing module is a Python file assigned to one Overlay/Web page. Use it to react to clicks, controller and keyboard inputs, or telemetry. A module can change the live display, feed values to widgets, and set a Web button’s destination.

## Run the two-page demo

[See Run the two-page demo in Use Cases and Solutions](use_cases_and_solutions.md#run-the-two-page-demo).

## Assign a module to your own page

1. Stop the profile and select any Windowed, On-screen, or Web page. Click empty canvas space to show page settings.
2. In **Canvas → Python module**, choose a trusted `.py` file and save the profile. Like a GEX custom plugin, this file runs as Python with GEX’s access to the computer. Choosing the file approves its local path on this PC.
3. Activate the profile to load the file. After editing the file, stop and reactivate the profile to run the updated module. Use **Clear** to remove the page’s assignment.

![Canvas inspector showing the Python module field and its Choose and Clear buttons.](assets/overlay-python-module.png)

Each page’s assigned file runs in a separate module instance when the profile starts. The module observes only the events for which it registers callbacks. Widget changes and published values apply to the running profile and clear when it stops. The saved designer layout stays available as the starting point.

Overlay/Web packages and layout JSON exports omit local Python assignments. Share the Python file separately and have the recipient choose it on the appropriate page.

## Change a live label from a Web button

[See Change a live label from a Web button in Use Cases and Solutions](use_cases_and_solutions.md#change-a-live-label-from-a-web-button).

## Feed a History widget from telemetry { #example-feed-a-history-widget-from-telemetry }

[See Feed a History widget from telemetry in Use Cases and Solutions](use_cases_and_solutions.md#example-feed-a-history-widget-from-telemetry).

## Link two Web pages { #example-link-two-web-pages }

[See Link two Web pages in Use Cases and Solutions](use_cases_and_solutions.md#example-link-two-web-pages).

## Build a thermometer with a fader and two rockers

[See Build a thermometer with a fader and two rockers in Use Cases and Solutions](use_cases_and_solutions.md#build-a-thermometer-with-a-fader-and-two-rockers).

## API reference

Import the decorators you need from `gremlin.overlay_api`.

| Decorator | Handler signature | When it runs |
| --- | --- | --- |
| `@on_start` | `handler(ctx)` | Once when the page’s module loads at profile start. |
| `@on_widget_click(name)` | `handler(ctx)` | A completed click or tap on the named button or button ID on the assigned Interactive page. The module handles the button’s click. |
| `@on_widget_change(name)` | `handler(ctx, value)` | A change from a named **Fader** or **2-position Rocker** on the assigned Interactive page. A fader reports −1 to +1. A rocker reports `"off"` for Position 1 or `"on"` for Position 2. Use published values as bindings to drive the controls’ visual feedback. |
| `@on_telemetry(address)` | `handler(ctx, *args)` | When an exact GEX telemetry address has a new value. If a reading is already available at startup, the handler receives it after the startup callbacks. Arguments come in the source’s order. |
| `@on_input(device_guid=None, input_type=None, identifier=None)` | `handler(ctx, event)` | When GEX receives a matching joystick or keyboard event. Omitted filters match any value. `input_type` accepts a GEX `InputType` member or its name, such as `JoystickButton`. Check `event.is_pressed` for press-only actions, or read `event.value` for an axis. |

### Trigger a local OSC mapping

A page backing module can call `send_osc_trigger` from `gremlin.user_plugin`.
Name a button **Announce** under **Geometry → Name** on an Interactive page,
then add the following handler to the page's Python module.

```python
from gremlin.overlay_api import on_widget_click
from gremlin.user_plugin import send_osc_trigger

@on_widget_click("Announce")
def announce(ctx):
    send_osc_trigger("/panel/announce")
```

With OSC enabled, map `/panel/announce` in the **OSC** device using argument 1.
The click sends integer `1`, then `0` after 125 ms. Assign the voice prompt
to the press. See the [OSC trigger API](use_cases_and_solutions.md#send-an-osc-trigger)
for timing and validation. Profile plugins that serve their own HTML use
the [HTTP mount API](user_plugin_api.md#mount-an-html-page-from-a-plugin).

### Find pages and widgets

| Call or property | Result |
| --- | --- |
| `ctx.page` | The page that owns this module. |
| `ctx.find_page(name_or_id)` | A page in the current overlay layout. |
| `page.widget(name_or_id)` | A widget on that page. |
| `page.name`, `page.id`, `widget.id` | The page name and stable identifiers. |
| `ctx.publish(name, value)` | Sets a named value for **Custom module** bindings on the assigned page. Values can be numbers, strings, booleans, or `None`. A widget may use a fallback or show `n/a` when the value is unavailable. |

Name lookup is case-insensitive. Use unique names within the relevant page list or widget list, or pass an exact ID. A missing or ambiguous name raises `LookupError`.

### Change a live widget

| Call | Effect |
| --- | --- |
| `widget.show()` / `widget.hide()` | Force the live widget visible or hidden. |
| `widget.update(label="Ready", visible=True)` | Change label or visibility. `x`, `y`, `w`, `h`, and `rotation` update geometry in canvas pixels or degrees. |
| `widget.update(style={"font_color": "#64e0cb"})` | Update supported style keys. For a custom gauge, pass dial settings under `style={"gauge": {...}}`. |
| `widget.enabled`, `widget.visible` | Read the effective enabled and visibility states. |
| `widget.enabled_binding`, `widget.visibility_binding` | Read copies of the widget's live input bindings. |
| `widget.update(enabled_binding=..., visibility_binding=...)` | Replace either live binding with a binding dictionary. Pass `None` for a binding to clear it. |
| `widget.set_range(minimum, maximum, needle=0)` | Set a fixed scale for a graph or tape. On a custom gauge this changes the dial scale and the input range of the selected needle. Needle indexes start at 0. |
| `widget.link_to(page_name_or_id)` | Set a button’s browser destination to another Web page. |

For example, assign two **Custom module** inputs and publish their initial values. The corresponding tabs in the designer are **Enabled input** and **Visibility input** under **Input Bindings…**.

```python
from gremlin.overlay_api import on_start

@on_start
def setup(ctx):
    widget = ctx.page.widget("Action")
    widget.update(
        enabled_binding={"source": "custom", "custom_name": "ready"},
        visibility_binding={"source": "custom", "custom_name": "show_action"},
    )
    ctx.publish("ready", False)
    ctx.publish("show_action", True)
```

The button appears disabled until `ready` becomes true. Publishing `False` for `show_action` hides it. The visibility input also gates `widget.show()`. These binding updates apply to the live session.


## Troubleshooting

| Symptom | What to check |
| --- | --- |
| The module does not load | Check that the file is still at the selected path. Choose it again under **Canvas → Python module** if it was moved or needs approval on this PC. |
| A callback or import fails | Check **Module status** in the Canvas inspector and the GEX log for the error. Other widgets remain available. |
| A button does not call its handler | Activate the profile, enable **Interactive** on that page, check the button’s **Geometry → Name**, and test on the live output. |
| A module-fed widget still shows `n/a` | Check that **Published value** matches the name passed to `ctx.publish()`, and that the widget and publisher are on the same page. If the callback uses telemetry, verify the provider and the exact address. |
| A page link does not open | Confirm the destination exists under the **Web** tab and the source is Interactive. |
