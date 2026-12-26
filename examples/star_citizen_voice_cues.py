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
    FACES = "vehicle/shields/faces/"
    NAMES = {"front": "front", "aft": "rear", "port": "left", "starboard": "right", "bubble": "bubble"}
    OVERALL = "vehicle/shields/level"
    # A button event carries the full address, including the source prefix.
    START = "/star-citizen/telemetry_start"
    ENTER = "/star-citizen/events/actor-enter-seat"

    def profile_start(self):
        self.pilot = False
        self.low = set()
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
        elif command.path.startswith(self.FACES) or command.path == self.OVERALL:
            # The full frame is committed before the first callback. Group
            # simultaneous drops so multiple voices don't speak over each other.
            hub = TelemetryHub()
            readings = {}
            for face, name in self.NAMES.items():
                sample = hub.latest("/star-citizen/" + self.FACES + face)
                if sample is not None:
                    readings[name] = sample[0]
            if not readings:
                overall = hub.latest("/star-citizen/" + self.OVERALL)
                if overall is not None:
                    readings["overall"] = overall[0]

            below = {name for name, value in readings.items() if value < 0.25}
            new = [name for name in readings if name in below and name not in self.low]
            if new == ["overall"]:
                if not self.low:
                    self.worker.submit(self.play_cue, self.voice, "warning, shield low")
            elif new:
                names = ", ".join(new[:-1]) + " and " + new[-1] if len(new) > 1 else new[0]
                cue = f"warning, {names} shields low" if len(new) > 1 else f"warning, {names} shield low"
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
        self.pilot = False
        self.low.clear()
