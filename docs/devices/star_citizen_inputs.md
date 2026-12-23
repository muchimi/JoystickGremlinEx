# Star Citizen 5.0 inputs and triggers

Use **Map Plugin Inputs** for events coming from the game. Use **Configure Triggers** to run a plugin command from a control. The [plugin guide](star_citizen_user_guide.md) covers setup and [the backing module API](star_citizen_module_api.md) shows how to combine readings in Python.

## Commands you can trigger

| Trigger key | What it does |
| --- | --- |
| `refresh_telemetry` | Replays the current state inputs for the active profile. Past game events are excluded. |
| `switch_altitude_units` | Cycles the altitude display between metres and feet. |
| `switch_speed_units` | Cycles the speed display through m/s, kph and mph. |
| Your saved command name | Executes the action and optional hold saved under **Configure game commands**. Availability depends on the connected game and current seat. |

## Connection and game events

Each event sends a press followed by a release. Choose **Execute on press** for a single cue. An entry event covers any seat. To identify the pilot, check the crew role as well.

| Input | Full button address |
| --- | --- |
| telemetry_start | `/star-citizen/telemetry_start` |
| telemetry_connected | `/star-citizen/telemetry_connected` |
| telemetry_disconnected | `/star-citizen/telemetry_disconnected` |
| Game event - actor spawn | `/star-citizen/events/actor-spawn` |
| Game event - actor dead | `/star-citizen/events/actor-dead` |
| Game event - actor enter seat | `/star-citizen/events/actor-enter-seat` |
| Game event - actor leave seat | `/star-citizen/events/actor-leave-seat` |
| Game event - actor respawn | `/star-citizen/events/actor-respawn` |
| Game event - actor downed | `/star-citizen/events/actor-downed` |

Use [telemetry_start](star_citizen_module_api.md#telemetry-start) to initialize a running profile with current readings. It fires once when the profile and stream are both ready, including after a reconnect. Use `telemetry_connected` for a new stream’s first frame and `telemetry_disconnected` when that stream ends. Starting a profile on an existing stream produces only `telemetry_start` among these three inputs. A manual refresh produces none of them.

## State inputs

The SDK 5.0 catalog contains **376 button inputs** including the eight events above. Each suffix in the table represents one button. Append it to `/star-citizen/<path>/`. For example, `/star-citizen/gear/deployed` pulses on deployment and `/star-citizen/gear/state` stays pressed while deployed.

* **changed** pulses when a known value changes. The matching value button also pulses.
* **state** is available where the last column gives a held value. Deployment buttons retain their previous state during travel.
* Starting the profile with live data, receiving the first frame of a connection with an active profile, or requesting a refresh can also pulse current values and **changed**. Use a game event for one-time occurrences.

| Input group | Path | Pulse suffixes | Held via `state` |
| --- | --- | --- | --- |
| Actor / Environment / Breathable atmosphere | `actor/environment/breathable-atmosphere` | changed, on, off | on |
| Actor / State / Crew role | `actor/state/crew-role` | changed, pilot, gunner, crew |  |
| Actor / State / Location / Armistice zone | `actor/state/location/armistice-zone` | changed, on, off | on |
| Actor / State / Locomotion | `actor/state/locomotion` | changed, on-foot, eva, seated |  |
| Actor / State / Operator mode | `actor/state/operator-mode` | changed, inactive, flight, combat, turret, missile, scanning, mining, quantum-navigation, refuel, salvage |  |
| Coolers | `coolers` | changed, on, off | on |
| Engines | `engines` | changed, on, off | on |
| Flight ready | `flight-ready` | changed, on, off | on |
| Game / Menu open | `game/menu-open` | changed, on, off | on |
| Game / State | `game/state` | changed, front-end, loading, in-game |  |
| Landing gear | `gear` | changed, retracted, deploying, deployed, retracting | deployed |
| Gravity generators | `gravity-generators` | changed, on, off | on |
| Landed | `landed` | changed, on, off | on |
| Life support | `life-support` | changed, on, off | on |
| Lights | `lights` | changed, on, off | on |
| Main power | `main-power` | changed, on, off | on |
| Master mode | `master-mode` | changed, navigation, scm, stealth |  |
| Quantum drive status | `quantum-drive` | changed, nominal, off, minor-flashing, minor, major-flashing, major |  |
| Quantum spool | `quantum-spool` | changed, on, off | on |
| Sensors | `sensors` | changed, on, off | on |
| Shield emitters | `shield-emitters` | changed, on, off | on |
| Shield generators | `shield-generators` | changed, on, off | on |
| Shield status | `shield-status` | changed, nominal, off, minor-flashing, minor, major-flashing, major |  |
| Shields | `shields` | changed, on, off | on |
| Turret / Light amplification | `turret/light-amplification` | changed, on, off | on |
| Vehicle / Annunciators / Cool | `vehicle/annunciators/cool` | changed, nominal, off, minor-flashing, minor-on, major-flashing, major-on |  |
| Vehicle / Annunciators / Hit | `vehicle/annunciators/hit` | changed, nominal, off, minor-flashing, minor-on, major-flashing, major-on |  |
| Vehicle / Annunciators / Misl | `vehicle/annunciators/misl` | changed, nominal, off, minor-flashing, minor-on, major-flashing, major-on |  |
| Vehicle / Annunciators / Prox | `vehicle/annunciators/prox` | changed, nominal, off, minor-flashing, minor-on, major-flashing, major-on |  |
| Vehicle / Annunciators / Pwr | `vehicle/annunciators/pwr` | changed, nominal, off, minor-flashing, minor-on, major-flashing, major-on |  |
| Vehicle / Annunciators / Radr | `vehicle/annunciators/radr` | changed, nominal, off, minor-flashing, minor-on, major-flashing, major-on |  |
| Vehicle / Annunciators / Thr | `vehicle/annunciators/thr` | changed, nominal, off, minor-flashing, minor-on, major-flashing, major-on |  |
| Vehicle / Annunciators / Wpn | `vehicle/annunciators/wpn` | changed, nominal, off, minor-flashing, minor-on, major-flashing, major-on |  |
| Vehicle / Doors / Lock state | `vehicle/doors/lock-state` | changed, unlocked, locked |  |
| Vehicle / Doors / Open state | `vehicle/doors/open-state` | changed, opened, closed |  |
| Vehicle / Flight / Instruments / Boost / Critical | `vehicle/flight/instruments/boost/critical` | changed, on, off | on |
| Vehicle / Flight / Instruments / Boost / Engaged | `vehicle/flight/instruments/boost/engaged` | changed, on, off | on |
| Vehicle / Flight / Settings / Advanced hud enabled nav | `vehicle/flight/settings/advanced-hud-enabled-nav` | changed, on, off | on |
| Vehicle / Flight / Settings / Advanced hud enabled scm | `vehicle/flight/settings/advanced-hud-enabled-scm` | changed, on, off | on |
| Vehicle / Flight / Settings / Advanced hud labels | `vehicle/flight/settings/advanced-hud-labels` | changed, on, off | on |
| Vehicle / Flight / Settings / Course prediction | `vehicle/flight/settings/course-prediction` | changed, on, off | on |
| Vehicle / Flight / Settings / Flight light amplification | `vehicle/flight/settings/flight-light-amplification` | changed, on, off | on |
| Vehicle / Flight / Settings / Ifcs command behaviour / Active | `vehicle/flight/settings/ifcs-command-behaviour/active` | changed, on, off | on |
| Vehicle / Flight / Settings / Ifcs command behaviour / Enabled | `vehicle/flight/settings/ifcs-command-behaviour/enabled` | changed, on, off | on |
| Vehicle / Flight / Settings / Ifcs core / Active | `vehicle/flight/settings/ifcs-core/active` | changed, on, off | on |
| Vehicle / Flight / Settings / Ifcs core / Enabled | `vehicle/flight/settings/ifcs-core/enabled` | changed, on, off | on |
| Vehicle / Flight / Settings / Ifcs coupled / Active | `vehicle/flight/settings/ifcs-coupled/active` | changed, on, off | on |
| Vehicle / Flight / Settings / Ifcs coupled / Enabled | `vehicle/flight/settings/ifcs-coupled/enabled` | changed, on, off | on |
| Vehicle / Flight / Settings / Ifcs cruise mode / Active | `vehicle/flight/settings/ifcs-cruise-mode/active` | changed, on, off | on |
| Vehicle / Flight / Settings / Ifcs cruise mode / Enabled | `vehicle/flight/settings/ifcs-cruise-mode/enabled` | changed, on, off | on |
| Vehicle / Flight / Settings / Ifcs esp / Active | `vehicle/flight/settings/ifcs-esp/active` | changed, on, off | on |
| Vehicle / Flight / Settings / Ifcs esp / Enabled | `vehicle/flight/settings/ifcs-esp/enabled` | changed, on, off | on |
| Vehicle / Flight / Settings / Ifcs g safe disabled by boost | `vehicle/flight/settings/ifcs-g-safe-disabled-by-boost` | changed, on, off | on |
| Vehicle / Flight / Settings / Ifcs g safe / Active | `vehicle/flight/settings/ifcs-g-safe/active` | changed, on, off | on |
| Vehicle / Flight / Settings / Ifcs g safe / Enabled | `vehicle/flight/settings/ifcs-g-safe/enabled` | changed, on, off | on |
| Vehicle / Flight / Settings / Ifcs gravity compensation / Active | `vehicle/flight/settings/ifcs-gravity-compensation/active` | changed, on, off | on |
| Vehicle / Flight / Settings / Ifcs gravity compensation / Enabled | `vehicle/flight/settings/ifcs-gravity-compensation/enabled` | changed, on, off | on |
| Vehicle / Flight / Settings / Ifcs proximity assist landing / Active | `vehicle/flight/settings/ifcs-proximity-assist-landing/active` | changed, on, off | on |
| Vehicle / Flight / Settings / Ifcs proximity assist landing / Enabled | `vehicle/flight/settings/ifcs-proximity-assist-landing/enabled` | changed, on, off | on |
| Vehicle / Flight / Settings / Ifcs proximity assist / Active | `vehicle/flight/settings/ifcs-proximity-assist/active` | changed, on, off | on |
| Vehicle / Flight / Settings / Ifcs proximity assist / Enabled | `vehicle/flight/settings/ifcs-proximity-assist/enabled` | changed, on, off | on |
| Vehicle / Flight / Settings / Ifcs spacebreak enables boost | `vehicle/flight/settings/ifcs-spacebreak-enables-boost` | changed, on, off | on |
| Vehicle / Flight / Settings / Ifcs speed limiter / Active | `vehicle/flight/settings/ifcs-speed-limiter/active` | changed, on, off | on |
| Vehicle / Flight / Settings / Ifcs speed limiter / Enabled | `vehicle/flight/settings/ifcs-speed-limiter/enabled` | changed, on, off | on |
| Vehicle / Flight / Settings / Ifcs stability / Active | `vehicle/flight/settings/ifcs-stability/active` | changed, on, off | on |
| Vehicle / Flight / Settings / Ifcs stability / Enabled | `vehicle/flight/settings/ifcs-stability/enabled` | changed, on, off | on |
| Vehicle / Flight / Settings / Ifcs wind compensation / Active | `vehicle/flight/settings/ifcs-wind-compensation/active` | changed, on, off | on |
| Vehicle / Flight / Settings / Ifcs wind compensation / Enabled | `vehicle/flight/settings/ifcs-wind-compensation/enabled` | changed, on, off | on |
| Vehicle / Quantum travel / State | `vehicle/quantum-travel/state` | changed, off, idle, aligning, traveling, cooldown |  |
| Vehicle / Type | `vehicle/type` | changed, spaceship, ground, gravlev, boat |  |
| VTOL | `vtol` | changed, retracted, deploying, deployed, retracting | deployed |
| Weapons power | `weapons-power` | changed, on, off | on |
| Weapons / Settings / Fallback convergence distance | `weapons/settings/fallback-convergence-distance` | changed, on, off | on |
| Weapons / Settings / Gimbals locked | `weapons/settings/gimbals-locked` | changed, on, off | on |
| Weapons / Settings / Magnified ui | `weapons/settings/magnified-ui` | changed, on, off | on |
| Weapons / Settings / Precision lines | `weapons/settings/precision-lines` | changed, on, off | on |
| Weapons / Settings / Staggered fire | `weapons/settings/staggered-fire` | changed, on, off | on |
| Weapons / Settings / Use fading pips | `weapons/settings/use-fading-pips` | changed, on, off | on |
| Weapons / Settings / Use lag pips | `weapons/settings/use-lag-pips` | changed, on, off | on |
| Weapons / Settings / Use single pips | `weapons/settings/use-single-pips` | changed, on, off | on |
| Wing transformation | `wings` | changed, retracted, deploying, deployed, retracting | deployed |

## Readings for custom logic

Numeric readings such as `vehicle/shields/faces/starboard` can drive thresholds in a backing module. Text readings such as `actor/state/location/hierarchy/display-name` carry an ordered location. See the [telemetry reference](../plugins/star%20citizen%20telemetry%20reference.md) for reading addresses and the build-specific game action list.
