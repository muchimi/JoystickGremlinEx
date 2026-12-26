"""Select this file in Step Dial settings while the profile is stopped."""

from gremlin.telemetry import TelemetryModule


class DialLimit(TelemetryModule):
    button_inputs = {"module:limit": "Reached either end"}

    def telemetry_changed(self, command, args):
        if command.path == "position" and args and abs(args[0]) >= 1:
            self.trigger_input("module:limit")
