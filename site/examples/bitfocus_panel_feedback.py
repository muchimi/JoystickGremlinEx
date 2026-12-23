"""Select this Python file in Tools > Bitfocus manager > Devices & settings > Profile backing module.

Each key supplies the argument selected under Feedback. The return value
changes the display only. Press and dial mappings remain independent.
"""


def gear_image(value):
    """Map /star-citizen/gear to image names assigned in the preview field."""
    return {
        "deployed": "down",
        "deploying": "moving",
        "retracting": "moving",
        "retracted": "up",
    }.get(value, "unknown")  # Includes loss of telemetry (None).


def speed_kmh(value):
    """Use /star-citizen/vehicle/flight/instruments/speed, argument zero."""
    if value is None:
        return None  # Clear stale speed. GEX displays a dash.
    return value * 3.6  # m/s to km/h. Choose Decimal places in the editor.


def speed_image_and_value(value):
    """Use a Button with a {value} label and normal/warning/unknown images."""
    speed = speed_kmh(value)
    if speed is None:
        return "unknown", None
    # Example threshold in km/h. Adjust for your own panel.
    return ("warning" if speed >= 360 else "normal"), speed
