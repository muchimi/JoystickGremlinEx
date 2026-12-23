# Star Citizen backing module API

A backing module is a Python file that runs with one Star Citizen plugin instance. It can combine a game event with a reading, remember a threshold, or drive mapped actions.

[Download the commented voice cue module](../examples/star_citizen_voice_cues.py)

| What the game reports | What you hear |
| --- | --- |
| Seat entry with a current crew role of `pilot` | “pilot entered the seat” |
| Starboard shield below 25% | “warning, right shield low” |
| No starboard reading and overall shield below 25% | “warning, shield low” |
| Neither shield reading is available | Silence |

## Install and try the sample

1. Follow the [connection and schema setup](star_citizen_user_guide.md#enable-telemetry-in-star-citizen-50). Keep the crew role, seat entry, starboard and overall shield readings enabled. The sample creates temporary **Play Sound** actions. No OSC output or separate audio mapping is needed.
2. Save the linked file as `star_citizen_voice_cues.py` in a permanent folder. If the browser displays Python, use **Save as**. Review the file before selecting it. To hear a click on seat entry, set `USE_SEAT_WAV = True` before loading it. Gremlin runs it as local Python code.
3. Stop the profile. Open **Plugins → Star Citizen → Settings → Telemetry module → Browse**. Select the file, save the profile and activate it. Selecting a file replaces that instance’s handler. **Clear** detaches it.
4. Enter a pilot seat. Try a gunner seat to check the role filter. Activating the profile while already seated should be silent for this cue.
5. Check the shield display in the cockpit. At 24% the warning sounds once. Further drops stay quiet. Recovery to 25% rearms the warning. Try a bubble shield to hear the general cue.

For new phrases, [AI (Edge-TTS)](../actions/play_sound_user_guide.md#ai-edge-tts) sends the text to an online speech service. GEX uses FFmpeg to convert the result and caches it for later playback. If speech is silent, generate and preview the same phrase in Play Sound with the same voice. The bundled WAV plays locally. Check the plugin connection and telemetry viewer, then the Gremlin log for module errors. Restart the profile after editing the file.

## Initialize when telemetry is ready { #telemetry-start }

GEX generates **`telemetry_start`** internally. It sends a press and release at `/star-citizen/telemetry_start` once per profile activation and stream session. You can map it in **Map Plugin Inputs** or listen through `service.input_event`. Use the press edge for one-time setup.

| What happens | What the running profile receives |
| --- | --- |
| The profile starts first | The first frame publishes its readings, then GEX sends `telemetry_connected` and `telemetry_start`. |
| The game is already streaming when the profile starts | GEX sends `telemetry_start` using the current frame. If the frame is three seconds old or older, GEX waits for a fresh one. |
| The game disconnects and reconnects | GEX sends `telemetry_disconnected`, then another connected and start pair when data resumes. |
| You trigger `refresh_telemetry` | GEX replays current state inputs without repeating startup or past game events. |

Use `profile_start` to subscribe even when the game is offline. The following standalone module reads the initial crew role, then tracks changes. The first frame may have no actor or vehicle data, so treat a missing reading as unknown.

```python
from gremlin.telemetry import TelemetryHub, TelemetryModule


class SeatMonitor(TelemetryModule):
    def profile_start(self):
        self.role = None
        self.service = self.plugin.service
        if self.service is not None:
            self.service.input_event.connect(self.on_input)

    def on_input(self, event):
        address = (event.extra_data or {}).get("osc_address")
        if event.is_pressed and address == "/star-citizen/telemetry_start":
            reading = TelemetryHub().latest("/star-citizen/actor/state/crew-role")
            self.role = reading[0] if reading else None

    def telemetry_changed(self, command, args):
        if command.path == "actor/state/crew-role":
            self.role = args[0] if args else None

    def profile_stop(self):
        if self.service is not None:
            self.service.input_event.disconnect(self.on_input)
```

If the pilot entered a seat before GEX subscribed, the SDK cannot replay that event. Use the current role to initialize the display. Reserve the spoken entry cue for a real `actor-enter-seat` event. The [voice cue sample](../examples/star_citizen_voice_cues.py) follows this pattern.

## Build your own module

### 1. Define a handler

Define one subclass of `TelemetryModule`. Gremlin creates it and supplies `self.plugin`. If your file defines several subclasses, assign the intended class to `telemetry_class`. Initialize per-run state in `profile_start`.

```python
from concurrent.futures import ThreadPoolExecutor
from action_plugins.play_sound import PlaySound
from container_plugins.basic import BasicContainer
from gremlin.telemetry import TelemetryHub, TelemetryModule
from gremlin.types import PlayMode


class Monitor(TelemetryModule):
    AUDIO = "module:cockpit-audio"
    button_inputs = {AUDIO: "Cockpit audio"}

    def profile_start(self):
        self.low = False
        item = self.plugin._inputs[self.AUDIO][0]
        self.voice = PlaySound(BasicContainer(item))
        self.voice.mode = PlayMode.EdgeAI
        self.worker = ThreadPoolExecutor(max_workers=1)

    def speak(self, text):
        self.voice.text = text
        self.voice.play(blocking=False)

    def profile_stop(self):
        self.worker.shutdown(wait=False, cancel_futures=True)
```

GEX registers **Cockpit audio** before startup. The module uses its input item to construct a temporary **Basic** container for the action. `PlayMode.EdgeAI` selects **AI (Edge-TTS)** and uses the default Edge voice. One worker processes phrases in order, keeping first-time generation off the telemetry thread. The [complete module](../examples/star_citizen_voice_cues.py) also logs playback exceptions and handles disconnection.

### 2. Read telemetry and choose the right measurement

Add this method to `Monitor`. Gremlin supplies current readings at startup, then calls the method on changes and clears. `command.path` is relative to the source. `args` is a tuple such as `(0.24,)` or `None` when cleared. To compare consecutive samples, use the alternative signature `telemetry_changed(self, command, old_args, new_args)`.

```python
    def telemetry_changed(self, command, args):
        if command.path not in ("vehicle/shields/faces/starboard", "vehicle/shields/level"):
            return
        hub = TelemetryHub()
        right = hub.latest("/star-citizen/vehicle/shields/faces/starboard")
        overall = hub.latest("/star-citizen/vehicle/shields/level")
        reading = right if right is not None else overall
        below = reading is not None and reading[0] < 0.25
        if below and not self.low:
            cue = "warning, right shield low" if right is not None else "warning, shield low"
            self.worker.submit(self.speak, cue)
        self.low = below
```

The hub commits the frame before delivering changes. Looking up both full addresses keeps callback order from choosing the wrong phrase. The first low sample counts, including zero. One shared flag prevents duplicate warnings if the source changes while low. Losing both readings resets the flag.

The plugin exposes `front`, `aft`, `port` and `starboard` under `vehicle/shields/faces/` when those directions exist. Fractions range from 0 to 1. Bubble and front/rear layouts lack a separate right face. If the right face is healthy, a low overall value alone stays silent.

### 3. Match a game event to a role

The [complete sample](../examples/star_citizen_voice_cues.py) also initializes `self.pilot = False` and connects `self.plugin.service.input_event.connect(self.on_input)` in `profile_start` when the service exists. In `telemetry_changed`, before filtering shield paths, it handles `actor/state/crew-role` with `self.pilot = bool(args and args[0] == "pilot")`.

```python
    def on_input(self, event):
        address = (event.extra_data or {}).get("osc_address")
        if (event.is_pressed and self.pilot
                and address == "/star-citizen/events/actor-enter-seat"):
            self.worker.submit(self.speak, "pilot entered the seat")
```

Every seat sends the same entry event. Use only the press edge and check the latest role. The SDK includes drivers and helmsmen under pilot. An unknown role skips the cue. A role update alone never triggers it. See [inputs and triggers](star_citizen_inputs.md) for other event addresses.

### 4. Play a WAV file on seat entry

To replace just the seat announcement, add these lines in `profile_start` after creating `item`. The [Audio file](../actions/play_sound_user_guide.md#audio-file) mode uses `PlayMode.AudioFile` for WAV files.

```python
        self.wav = PlaySound(BasicContainer(item))
        self.wav.mode = PlayMode.AudioFile
        self.wav.sound_file = "sounds/click1.wav"  # Bundled with GEX
        self.wav.playback_volume = 75
```

Inside the pilot-seat condition in `on_input`, replace the speech request with this call.

```python
            self.worker.submit(self.wav.play, blocking=False)
```

For your own recording, set `self.wav.sound_file = r"C:\Cockpit\seat.wav"` and keep the file accessible. In the download, set `USE_SEAT_WAV = True` and change `SEAT_WAV` if desired. Restart the profile after editing. Shield warnings still use EdgeAI.

### 5. Choose outputs and release resources

| API | Use |
| --- | --- |
| `PlayMode.EdgeAI` | Set the Play Sound action’s `text` and call `play(blocking=False)` on the worker. |
| `PlayMode.AudioFile` | Set `sound_file` to an existing WAV and call `play(blocking=False)`. |
| `self.trigger_input("module:alarm")` | Pulse a button declared with `button_inputs = {"module:alarm": "Alarm"}`. Assign its actions in Gremlin. |
| `self.set_button(key, pressed)` and `self.set_axis(key, value)` | Drive a declared button or an axis normalized from −1 to 1. |
| `self.trigger_output(name)` | Run a registered trigger, including a saved game command. |
| `self.send_osc(address, value)` | Send a value through the configured OSC output. |

Callbacks run on the plugin’s Qt thread. Keep them short and avoid sleeps. Gremlin unsubscribes the reading callback automatically. In `profile_stop`, release held buttons and disconnect signals you connected yourself. The sample calls `self.service.input_event.disconnect(self.on_input)` to prevent duplicate callbacks after a restart.

For visual feedback, see [change a Companion key image from a telemetry callback](bitfocus_companion_setup_guide.md#change-a-key-image-from-a-backing-module).

See the [general telemetry module API](../user_plugin_api.md#optional-telemetry-modules) for XML settings, custom inputs and decorators.
