"""Select this file under Star Citizen > Settings > Telemetry module.

The plugin supplies both the live readings and the button events. No separate
game connection, OSC client or input mappings are needed.
"""

import logging
from concurrent.futures import ThreadPoolExecutor

from action_plugins.play_sound import PlaySound
from container_plugins.basic import BasicContainer
from gremlin.telemetry import TelemetryHub, TelemetryModule
from gremlin.types import PlayMode


# Set this to True for a local WAV instead of the spoken seat announcement.
# EdgeAI sends uncached phrases to the online Edge-TTS service.
USE_SEAT_WAV = False
SEAT_WAV = "sounds/click1.wav"  # Or an absolute path to your own WAV file.


class CockpitVoice(TelemetryModule):
    # GEX registers this input before profile_start. It provides the parent
    # for two temporary actions. You do not need to map the input manually.
    AUDIO = "module:cockpit-audio"
    button_inputs = {AUDIO: "Cockpit audio"}

    # Reading paths are relative to the Star Citizen telemetry source.
    ROLE = "actor/state/crew-role"
    RIGHT = "vehicle/shields/faces/starboard"
    OVERALL = "vehicle/shields/level"
    # A button event carries the full address, including the source prefix.
    START = "/star-citizen/telemetry_start"
    ENTER = "/star-citizen/events/actor-enter-seat"

    def profile_start(self):
        self.pilot = False
        self.low = False
        self.service = None
        self.worker = None
        item = self.plugin._inputs[self.AUDIO][0]
        self.voice = PlaySound(BasicContainer(item))
        self.voice.mode = PlayMode.EdgeAI  # Use the default GEX Edge voice.
        self.wav = PlaySound(BasicContainer(item))
        self.wav.mode = PlayMode.AudioFile
        self.wav.sound_file = SEAT_WAV
        # First-time speech generation can take time. Serialize requests so
        # the next cue cannot overwrite the current phrase during generation.
        self.worker = ThreadPoolExecutor(max_workers=1, thread_name_prefix="SC audio")
        self.service = self.plugin.service
        if self.service is not None:
            self.service.input_event.connect(self.on_input)

    @staticmethod
    def play_cue(action, text=None):
        try:
            if text is not None:
                action.text = text
            action.play(blocking=False)
        except Exception:
            logging.getLogger("system").exception("Star Citizen audio cue failed")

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
                self.worker.submit(self.play_cue, self.voice, cue)
            self.low = below

    def on_input(self, event):
        # Entering a gunner or crew seat sends the same event. Check the role
        # and use only the press edge of the press/release pair.
        address = (event.extra_data or {}).get("osc_address")
        if not event.is_pressed:
            return
        if address == self.START:
            # Seed the current role on either startup order and every reconnect.
            # Being seated already does not mean a new seat entry occurred.
            role = TelemetryHub().latest("/star-citizen/" + self.ROLE)
            self.pilot = bool(role and role[0] == "pilot")
        elif address == self.ENTER and self.pilot:
            if USE_SEAT_WAV:
                self.worker.submit(self.play_cue, self.wav)
            else:
                self.worker.submit(self.play_cue, self.voice, "pilot entered the seat")

    def profile_stop(self):
        # The host removes telemetry_changed automatically. We own this extra
        # signal connection and must remove it before the next profile start.
        if self.service is not None:
            self.service.input_event.disconnect(self.on_input)
        self.service = None
        if self.worker is not None:
            self.worker.shutdown(wait=False, cancel_futures=True)
            self.worker = None
        self.pilot = self.low = False
