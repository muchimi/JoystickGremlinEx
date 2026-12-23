"""Select this file under Star Citizen > Settings > Telemetry module.

The plugin supplies both the live readings and the button events. No separate
game connection, OSC client or input mappings are needed.
"""

from gremlin.telemetry import TelemetryHub, TelemetryModule
from gremlin.tts import TextToSpeech


class CockpitVoice(TelemetryModule):
    # Reading paths are relative to the Star Citizen telemetry source.
    ROLE = "actor/state/crew-role"
    RIGHT = "vehicle/shields/faces/starboard"
    OVERALL = "vehicle/shields/level"
    # A button event carries the full address, including the source prefix.
    ENTER = "/star-citizen/events/actor-enter-seat"

    def profile_start(self):
        self.pilot = False
        self.low = False
        self.speaker = TextToSpeech()
        self.service = self.plugin.service
        if self.service is not None:
            self.service.input_event.connect(self.on_input)

    def telemetry_changed(self, command, args):
        # The host sends current readings at startup and None when a reading
        # clears. Zero shield strength is a valid sample, not a missing one.
        if command.path == self.ROLE:
            self.pilot = bool(args and args[0] == "pilot")
        elif command.path in (self.RIGHT, self.OVERALL):
            # Gremlin commits the entire frame before notifying us. Look up
            # both readings so callback order cannot cause a second warning.
            hub = TelemetryHub()
            right = hub.latest("/star-citizen/" + self.RIGHT)
            overall = hub.latest("/star-citizen/" + self.OVERALL)
            # Bubble and front/rear layouts have no separate right face.
            reading = right if right is not None else overall
            if reading is None:
                self.low = False
                return
            # A first low reading also counts. Rearm at exactly 25% or above.
            below = reading[0] < 0.25
            if below and not self.low:
                cue = "warning, right shield low" if right is not None else "warning, shield low"
                self.speaker.speak(cue)
            self.low = below

    def on_input(self, event):
        # Entering a gunner or crew seat sends the same event. Check the role
        # and use only the press edge of the press/release pair.
        address = (event.extra_data or {}).get("osc_address")
        if event.is_pressed and address == self.ENTER and self.pilot:
            self.speaker.speak("pilot entered the seat")

    def profile_stop(self):
        # The host removes telemetry_changed automatically. We own this extra
        # signal connection and must remove it before the next profile start.
        if self.service is not None:
            self.service.input_event.disconnect(self.on_input)
        self.service = None
        self.pilot = self.low = False
