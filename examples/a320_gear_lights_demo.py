"""Drive the A320 Gear and Exterior Lights panel locally in GEX.

Assign this file as the page's backing module and start the profile.
The lamps represent demo states and do not send commands to a simulator.
"""

from gremlin.overlay_api import on_start, on_widget_change, on_widget_click


gear_down = False
testing_lamps = False


def refresh(context):
    context.publish("lever_up", not gear_down)
    context.publish("lever_down", gear_down)
    for gear in ("nose", "left", "right"):
        context.publish(f"{gear}_unlocked", testing_lamps)
        context.publish(f"{gear}_downlocked", testing_lamps or gear_down)

    if testing_lamps:
        status = "LAMP TEST  ·  ALL SIX LAMPS ON"
    elif gear_down:
        status = "DEMO  ·  ALL THREE GEARS DOWNLOCKED"
    else:
        status = "DEMO  ·  GEAR UP"
    context.page.widget("Gear Status").update(label=status)
    context.page.widget("Lamp Test").update(label="END TEST" if testing_lamps else "LAMP TEST")


@on_start
def initialize(context):
    refresh(context)


@on_widget_change("Landing Gear Lever")
def select_gear(context, position):
    global gear_down
    gear_down = position == "on"
    refresh(context)


@on_widget_click("Lamp Test")
def test_lamps(context):
    global testing_lamps
    testing_lamps = not testing_lamps
    refresh(context)
