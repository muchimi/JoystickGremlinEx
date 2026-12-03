"""Backing module for Overlay Module Demo.gexoverlay.

Assign this file to the Module Demo page only, then activate the profile.
The demo controls generate their own values. Hardware telemetry is optional.
"""

from gremlin.overlay_api import on_input, on_start, on_telemetry, on_widget_click


# Each time the profile starts, GEX loads a fresh module instance for this page.
PRESETS = (
    ("Cruise", 100, 34, "#64e0cb"),
    ("Sport", 150, 96, "#83c7ff"),
    ("Boost", 200, 172, "#ffc37b"),
)
preset_index = 0
alert_visible = False
changes = 0


def refresh(ctx):
    name, maximum, load, accent = PRESETS[preset_index]
    page = ctx.page
    details = ctx.find_page("Module Details")

    # A gauge needle, History widget, Counter, and LED consume these named values.
    ctx.publish("load", load)
    ctx.publish("changes", changes)
    ctx.publish("alert", alert_visible)

    dial = page.widget("Load Dial")
    dial.set_range(0, maximum)
    dial.update(style={"gauge": {"caption": name.upper()}})
    page.widget("Load History").update(style={"indicator": accent})
    page.widget("Preset").update(label=f"{name} preset", style={"font_color": accent})
    page.widget("Alert Message").update(visible=alert_visible)
    page.widget("Toggle Alert").update(label="Hide alert" if alert_visible else "Show alert")

    # The second page uses these live updates without loading its own script.
    details.widget("Detail Preset").update(label=name, style={"font_color": accent})
    details.widget("Detail Scale").update(label=f"0 to {maximum}")
    details.widget("Detail Alert").update(
        label="On" if alert_visible else "Off",
        style={"font_color": "#ffc37b" if alert_visible else "#a5b6c7"},
    )


@on_start
def start(ctx):
    # Each link opens its destination in the browser when clicked.
    ctx.page.widget("Open Details").link_to("Module Details")
    ctx.find_page("Module Details").widget("Back to Demo").link_to("Module Demo")
    ctx.page.widget("Setup hint").update(label="Controller button 3 also cycles presets.")
    refresh(ctx)


@on_widget_click("Cycle Preset")
def cycle_preset(ctx):
    global preset_index, changes
    preset_index = (preset_index + 1) % len(PRESETS)
    changes += 1
    refresh(ctx)


@on_widget_click("Toggle Alert")
def toggle_alert(ctx):
    global alert_visible, changes
    alert_visible = not alert_visible
    changes += 1
    refresh(ctx)


@on_widget_click("Reset Demo")
def reset(ctx):
    global preset_index, alert_visible, changes
    preset_index, alert_visible, changes = 0, False, 0
    refresh(ctx)


@on_input(input_type="JoystickButton", identifier=3)
def optional_controller_shortcut(ctx, event):
    # Add device_guid="..." to the decorator to limit it to one controller.
    if event.is_pressed:
        cycle_preset(ctx)


@on_telemetry("/hardware/cpu/utilization")
def cpu_updated(ctx, usage):
    # This label stays at its designer text if the telemetry source is unavailable.
    ctx.find_page("Module Details").widget("Optional CPU").update(label=f"Host CPU usage  {usage:.0f}%")
