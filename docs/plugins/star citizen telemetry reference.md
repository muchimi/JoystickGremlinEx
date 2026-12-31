# Star Citizen 5.0 telemetry reference

**IMPORTANT** This feature utilizes a game feature subject to a third party license governing its use.  Please review the [Cloud Imperium Games Star Citizen Telemetry feature license](# https://github.com/cig-oss/starcitizen-sdk/blob/main/LICENSE).  You are responsible for ensuring that your usage of GEX features and usage of Star Citizen Telemetry data is compliant with these terms.


Use this reference to find a GremlinEx reading, check its units and trace it to the field sent by Star Citizen. The **183 reading addresses** below include 169 scalar game fields, six readings from collections and eight values calculated by GremlinEx. The six game events are separate button pulses.

[Connection setup](../devices/star_citizen_user_guide.md#enable-telemetry-in-star-citizen-50) · [Inputs and triggers](../devices/star_citizen_inputs.md) · [Backing module examples](../devices/star_citizen_module_api.md) · [Game actions](#game-actions)

The `starcitizen-sdk-sc-5.0.4` package identifies its schema as Star Citizen Alpha 5.0.0 in `SDK_VERSION.md`. This reference uses `sc.game.telemetry.v1` from `api.proto` (change 13359035 with the 13422319 comment correction) and `types.proto` (change 13267051). GremlinEx uses the running build’s schema for live telemetry. Availability can change between builds.

## Inbound telemetry

`GameTelemetryService.TelemetryStream` returns a stream of `TelemetryStreamResponse` messages, normally about 20 per second. The header and game state accompany every frame. Vehicle, actor, weapon and turret readings depend on what the local player controls.

* **Address** is the full GremlinEx address. For `command.path` in a backing module, remove `/star-citizen/`. For `TelemetryHub().latest()`, keep the full address.
* **SDK field** starts at the response root. GremlinEx preserves short names such as `gear` for existing mappings.
* **Type** describes the protobuf field. GremlinEx sends one argument per reading. Boolean states become `on` or `off`, enums become the listed text, and numeric readings keep their original units unless marked as calculated.
* **Missing data** clears a reading. A zero, an empty string or an `off` value can be valid. Unspecified enum values do not produce a state. For ratios, 0.25 means 25%.

### Frame and session

A repeated sequence number identifies the same frame. Use game time for server-synchronized timestamps and universe time for the in-game clock.

| GremlinEx address | SDK field | SDK type | Units or values | Notes |
| --- | --- | --- | --- | --- |
| `/star-citizen/game/game-mode` | `game.game_mode` | string |  | May be empty when unknown. |
| `/star-citizen/game/menu-open` | `game.menu_open` | bool | on, off |  |
| `/star-citizen/game/state` | `game.state` | GameState | front-end, loading, in-game |  |
| `/star-citizen/header/game-time-unix-ms` | `header.game_time_unix_ms` | int64 | ms | Server UTC time since the Unix epoch. |
| `/star-citizen/header/sequence` | `header.sequence` | uint64 |  | Increments once per newly built frame. |

### Vehicle identity and doors

| GremlinEx address | SDK field | SDK type | Units or values | Notes |
| --- | --- | --- | --- | --- |
| `/star-citizen/lights` | `vehicle.state.lights_enabled` | bool | on, off | Exterior lights. |
| `/star-citizen/vehicle/class` | `vehicle.state.class_name` | string |  | Internal class identifier. |
| `/star-citizen/vehicle/doors/lock-state` | `vehicle.state.doors.lock_state` | DoorLockState | unlocked, locked |  |
| `/star-citizen/vehicle/doors/open-state` | `vehicle.state.doors.open_state` | DoorOpenState | opened, closed |  |
| `/star-citizen/vehicle/manufacturer` | `vehicle.state.manufacturer` | string |  | May be empty. |
| `/star-citizen/vehicle/name` | `vehicle.state.name` | string |  | Localized name or class fallback. |
| `/star-citizen/vehicle/type` | `vehicle.state.type` | VehicleType | spaceship, ground, gravlev, boat |  |

### Flight and master mode

Deployment states distinguish travel in each direction. The legacy `quantum-spool` address reports whether the master mode has finished spooling. For the drive’s progress use `vehicle/quantum-travel/spool-ratio`.

| GremlinEx address | SDK field | SDK type | Units or values | Notes |
| --- | --- | --- | --- | --- |
| `/star-citizen/gear` | `vehicle.state.flight.state.gear` | VehicleComponentDeploymentState | retracted, deploying, deployed, retracting | Landing gear. |
| `/star-citizen/landed` | `vehicle.state.flight.state.is_landed` | bool | on, off | Resting on a surface. |
| `/star-citizen/master-mode` | `vehicle.state.master_mode.mode` | VehicleMasterMode | navigation, scm, stealth |  |
| `/star-citizen/quantum-spool` | `vehicle.state.master_mode.spooled` | bool | on, off | Master mode ready. |
| `/star-citizen/vtol` | `vehicle.state.flight.state.vtol` | VehicleComponentDeploymentState | retracted, deploying, deployed, retracting | VTOL thruster rotation. |
| `/star-citizen/wings` | `vehicle.state.flight.state.transformation` | VehicleComponentDeploymentState | retracted, deploying, deployed, retracting | Ship configuration change. |

### Flight instruments

Sea-level altitude is available near a planet. Radar altitude measures terrain clearance. The G meter tracks a peak that can be reset with `v_ifcs_reset_gmeter_max`. Fuel and boost levels are fractions.

| GremlinEx address | SDK field | SDK type | Units or values | Notes |
| --- | --- | --- | --- | --- |
| `/star-citizen/vehicle/flight/instruments/altitude` | `vehicle.state.flight.instruments.altitude` | float | m | Above sea level. |
| `/star-citizen/vehicle/flight/instruments/atmospheric-density` | `vehicle.state.flight.instruments.atmospheric_density` | float | kg/m³ |  |
| `/star-citizen/vehicle/flight/instruments/boost/critical` | `vehicle.state.flight.instruments.boost.critical` | bool | on, off | Boost cannot resume until reserves recover. |
| `/star-citizen/vehicle/flight/instruments/boost/engaged` | `vehicle.state.flight.instruments.boost.engaged` | bool | on, off |  |
| `/star-citizen/vehicle/flight/instruments/boost/output` | `vehicle.state.flight.instruments.boost.output` | float | 0–1 |  |
| `/star-citizen/vehicle/flight/instruments/boost/reserves` | `vehicle.state.flight.instruments.boost.reserves` | float | 0–1 |  |
| `/star-citizen/vehicle/flight/instruments/g-meter/current` | `vehicle.state.flight.instruments.g_meter.current` | float | G |  |
| `/star-citizen/vehicle/flight/instruments/g-meter/max` | `vehicle.state.flight.instruments.g_meter.max` | float | G |  |
| `/star-citizen/vehicle/flight/instruments/heading` | `vehicle.state.flight.instruments.heading` | float | 0–360° | Compass heading. |
| `/star-citizen/vehicle/flight/instruments/hydrogen-fuel` | `vehicle.state.flight.instruments.hydrogen_fuel` | float | 0–1 |  |
| `/star-citizen/vehicle/flight/instruments/quantum-fuel` | `vehicle.state.flight.instruments.quantum_fuel` | float | 0–1 | Absent without quantum storage. |
| `/star-citizen/vehicle/flight/instruments/radar-altitude` | `vehicle.state.flight.instruments.radar_altitude` | float | m | Above terrain. |
| `/star-citizen/vehicle/flight/instruments/speed` | `vehicle.state.flight.instruments.speed` | float | m/s |  |
| `/star-citizen/vehicle/flight/instruments/vertical-speed-indicator` | `vehicle.state.flight.instruments.vertical_speed_indicator` | float | m/s | Rate of climb or descent. |

### Flight settings and IFCS

For each assist, `enabled` means the system is installed and can be switched. `active` reports whether it is engaged. A system can be available and inactive at the same time. The spelling `spacebreak` follows the SDK.

| GremlinEx address | SDK field | SDK type | Units or values | Notes |
| --- | --- | --- | --- | --- |
| `/star-citizen/vehicle/flight/settings/advanced-hud-enabled-nav` | `vehicle.state.flight.settings.advanced_hud_enabled_nav` | bool | on, off | Advanced HUD in navigation mode. |
| `/star-citizen/vehicle/flight/settings/advanced-hud-enabled-scm` | `vehicle.state.flight.settings.advanced_hud_enabled_scm` | bool | on, off | Advanced HUD in combat mode. |
| `/star-citizen/vehicle/flight/settings/advanced-hud-labels` | `vehicle.state.flight.settings.advanced_hud_labels` | bool | on, off |  |
| `/star-citizen/vehicle/flight/settings/course-prediction` | `vehicle.state.flight.settings.course_prediction` | bool | on, off | Predicted path on supported ships. |
| `/star-citizen/vehicle/flight/settings/flight-light-amplification` | `vehicle.state.flight.settings.flight_light_amplification` | bool | on, off | Cockpit night vision. |
| `/star-citizen/vehicle/flight/settings/ifcs-command-behaviour/active` | `vehicle.state.flight.settings.ifcs_command_behaviour.active` | bool | on, off | Currently engaged. |
| `/star-citizen/vehicle/flight/settings/ifcs-command-behaviour/enabled` | `vehicle.state.flight.settings.ifcs_command_behaviour.enabled` | bool | on, off | Available to toggle. |
| `/star-citizen/vehicle/flight/settings/ifcs-core/active` | `vehicle.state.flight.settings.ifcs_core.active` | bool | on, off | Currently engaged. |
| `/star-citizen/vehicle/flight/settings/ifcs-core/enabled` | `vehicle.state.flight.settings.ifcs_core.enabled` | bool | on, off | Available to toggle. |
| `/star-citizen/vehicle/flight/settings/ifcs-coupled/active` | `vehicle.state.flight.settings.ifcs_coupled.active` | bool | on, off | Currently engaged. |
| `/star-citizen/vehicle/flight/settings/ifcs-coupled/enabled` | `vehicle.state.flight.settings.ifcs_coupled.enabled` | bool | on, off | Available to toggle. |
| `/star-citizen/vehicle/flight/settings/ifcs-cruise-mode/active` | `vehicle.state.flight.settings.ifcs_cruise_mode.active` | bool | on, off | Currently engaged. |
| `/star-citizen/vehicle/flight/settings/ifcs-cruise-mode/enabled` | `vehicle.state.flight.settings.ifcs_cruise_mode.enabled` | bool | on, off | Available to toggle. |
| `/star-citizen/vehicle/flight/settings/ifcs-esp/active` | `vehicle.state.flight.settings.ifcs_esp.active` | bool | on, off | Currently engaged. |
| `/star-citizen/vehicle/flight/settings/ifcs-esp/enabled` | `vehicle.state.flight.settings.ifcs_esp.enabled` | bool | on, off | Available to toggle. |
| `/star-citizen/vehicle/flight/settings/ifcs-g-safe-disabled-by-boost` | `vehicle.state.flight.settings.ifcs_g_safe_disabled_by_boost` | bool | on, off | Boost overrides G-Safe. |
| `/star-citizen/vehicle/flight/settings/ifcs-g-safe/active` | `vehicle.state.flight.settings.ifcs_g_safe.active` | bool | on, off | Currently engaged. |
| `/star-citizen/vehicle/flight/settings/ifcs-g-safe/enabled` | `vehicle.state.flight.settings.ifcs_g_safe.enabled` | bool | on, off | Available to toggle. |
| `/star-citizen/vehicle/flight/settings/ifcs-gravity-compensation/active` | `vehicle.state.flight.settings.ifcs_gravity_compensation.active` | bool | on, off | Currently engaged. |
| `/star-citizen/vehicle/flight/settings/ifcs-gravity-compensation/enabled` | `vehicle.state.flight.settings.ifcs_gravity_compensation.enabled` | bool | on, off | Available to toggle. |
| `/star-citizen/vehicle/flight/settings/ifcs-proximity-assist-landing/active` | `vehicle.state.flight.settings.ifcs_proximity_assist_landing.active` | bool | on, off | Currently engaged. |
| `/star-citizen/vehicle/flight/settings/ifcs-proximity-assist-landing/enabled` | `vehicle.state.flight.settings.ifcs_proximity_assist_landing.enabled` | bool | on, off | Available to toggle. |
| `/star-citizen/vehicle/flight/settings/ifcs-proximity-assist/active` | `vehicle.state.flight.settings.ifcs_proximity_assist.active` | bool | on, off | Currently engaged. |
| `/star-citizen/vehicle/flight/settings/ifcs-proximity-assist/enabled` | `vehicle.state.flight.settings.ifcs_proximity_assist.enabled` | bool | on, off | Available to toggle. |
| `/star-citizen/vehicle/flight/settings/ifcs-spacebreak-enables-boost` | `vehicle.state.flight.settings.ifcs_spacebreak_enables_boost` | bool | on, off | Space brake also engages boost. |
| `/star-citizen/vehicle/flight/settings/ifcs-speed-limiter/active` | `vehicle.state.flight.settings.ifcs_speed_limiter.active` | bool | on, off | Currently engaged. |
| `/star-citizen/vehicle/flight/settings/ifcs-speed-limiter/enabled` | `vehicle.state.flight.settings.ifcs_speed_limiter.enabled` | bool | on, off | Available to toggle. |
| `/star-citizen/vehicle/flight/settings/ifcs-stability/active` | `vehicle.state.flight.settings.ifcs_stability.active` | bool | on, off | Currently engaged. |
| `/star-citizen/vehicle/flight/settings/ifcs-stability/enabled` | `vehicle.state.flight.settings.ifcs_stability.enabled` | bool | on, off | Available to toggle. |
| `/star-citizen/vehicle/flight/settings/ifcs-wind-compensation/active` | `vehicle.state.flight.settings.ifcs_wind_compensation.active` | bool | on, off | Currently engaged. |
| `/star-citizen/vehicle/flight/settings/ifcs-wind-compensation/enabled` | `vehicle.state.flight.settings.ifcs_wind_compensation.enabled` | bool | on, off | Available to toggle. |

### Power and annunciators

Power switches and warning lamps answer different questions. A lamp can report a minor or major fault while its system is powered. For the legacy shield and quantum lamp addresses, steady indications are shortened to `minor` and `major`.

| GremlinEx address | SDK field | SDK type | Units or values | Notes |
| --- | --- | --- | --- | --- |
| `/star-citizen/coolers` | `vehicle.state.power.coolers` | bool | on, off |  |
| `/star-citizen/engines` | `vehicle.state.power.engines` | bool | on, off |  |
| `/star-citizen/gravity-generators` | `vehicle.state.power.gravity_generators` | bool | on, off |  |
| `/star-citizen/life-support` | `vehicle.state.power.life_support` | bool | on, off |  |
| `/star-citizen/main-power` | `vehicle.state.power.powerplants` | bool | on, off |  |
| `/star-citizen/quantum-drive` | `vehicle.state.annunciators.qdrv` | AnnunciatorState | nominal, off, minor-flashing, minor, major-flashing, major | Quantum drive. |
| `/star-citizen/sensors` | `vehicle.state.power.sensors` | bool | on, off |  |
| `/star-citizen/shield-emitters` | `vehicle.state.power.shield_emitters` | bool | on, off |  |
| `/star-citizen/shield-generators` | `vehicle.state.power.shield_generators` | bool | on, off |  |
| `/star-citizen/shield-status` | `vehicle.state.annunciators.shld` | AnnunciatorState | nominal, off, minor-flashing, minor, major-flashing, major | Shields. |
| `/star-citizen/vehicle/annunciators/cool` | `vehicle.state.annunciators.cool` | AnnunciatorState | nominal, off, minor-flashing, minor-on, major-flashing, major-on | Cooling. |
| `/star-citizen/vehicle/annunciators/hit` | `vehicle.state.annunciators.hit` | AnnunciatorState | nominal, off, minor-flashing, minor-on, major-flashing, major-on | Projectile hit. |
| `/star-citizen/vehicle/annunciators/misl` | `vehicle.state.annunciators.misl` | AnnunciatorState | nominal, off, minor-flashing, minor-on, major-flashing, major-on | Incoming missile. |
| `/star-citizen/vehicle/annunciators/prox` | `vehicle.state.annunciators.prox` | AnnunciatorState | nominal, off, minor-flashing, minor-on, major-flashing, major-on | Proximity. |
| `/star-citizen/vehicle/annunciators/pwr` | `vehicle.state.annunciators.pwr` | AnnunciatorState | nominal, off, minor-flashing, minor-on, major-flashing, major-on | Power. |
| `/star-citizen/vehicle/annunciators/radr` | `vehicle.state.annunciators.radr` | AnnunciatorState | nominal, off, minor-flashing, minor-on, major-flashing, major-on | Radar and sensors. |
| `/star-citizen/vehicle/annunciators/thr` | `vehicle.state.annunciators.thr` | AnnunciatorState | nominal, off, minor-flashing, minor-on, major-flashing, major-on | Thrusters. |
| `/star-citizen/vehicle/annunciators/wpn` | `vehicle.state.annunciators.wpn` | AnnunciatorState | nominal, off, minor-flashing, minor-on, major-flashing, major-on | Weapons. |
| `/star-citizen/weapons-power` | `vehicle.state.power.weapons` | bool | on, off |  |

### Shields and hull

The [RSI VehicleShields API](https://developers.robertsspaceindustries.com/sc/sdk/5.0.0/api/sc-game-telemetry-v1/messages/vehicleshields/) reports one bubble, two faces (front and back), or four faces (front, back, left, right). Each fraction measures health relative to maximum capacity with all generators active. Reinforcement allocation is a separate control. [Voice warning example](../devices/star_citizen_module_api.md#2-read-telemetry-and-choose-the-right-measurement)

| GremlinEx address | SDK field | SDK type | Units or values | Notes |
| --- | --- | --- | --- | --- |
| `/star-citizen/vehicle/health` | `vehicle.state.health` | float | 0–1 | Overall vehicle health when a damage source exists. |
| `/star-citizen/vehicle/shields/faces/aft` | `vehicle.state.shields.faces[1]` | float | 0–1 | Two or four faces. |
| `/star-citizen/vehicle/shields/faces/bubble` | `vehicle.state.shields.faces[0]` | float | 0–1 | Single bubble only. |
| `/star-citizen/vehicle/shields/faces/front` | `vehicle.state.shields.faces[0]` | float | 0–1 | Two or four faces. |
| `/star-citizen/vehicle/shields/faces/port` | `vehicle.state.shields.faces[2]` | float | 0–1 | Four faces. |
| `/star-citizen/vehicle/shields/faces/starboard` | `vehicle.state.shields.faces[3]` | float | 0–1 | Four faces. |
| `/star-citizen/vehicle/shields/level` | `vehicle.state.shields.level` | float | 0–1 | Overall shield strength. |

### Quantum travel

The destination can appear while aligning or traveling to a named location. ETA and distance are available during travel and clear if the journey ends early.

| GremlinEx address | SDK field | SDK type | Units or values | Notes |
| --- | --- | --- | --- | --- |
| `/star-citizen/vehicle/quantum-travel/calibration-ratio` | `vehicle.state.quantum_travel.calibration_ratio` | float | 0–1 |  |
| `/star-citizen/vehicle/quantum-travel/destination/display-name` | `vehicle.state.quantum_travel.destination.display_name` | string |  | Localized name. |
| `/star-citizen/vehicle/quantum-travel/destination/id` | `vehicle.state.quantum_travel.destination.id` | string |  | Stable location record ID. |
| `/star-citizen/vehicle/quantum-travel/eta-seconds` | `vehicle.state.quantum_travel.eta_seconds` | float | s | Time to planned arrival. |
| `/star-citizen/vehicle/quantum-travel/remaining-distance-m` | `vehicle.state.quantum_travel.remaining_distance_m` | double | m | Distance along the planned path. |
| `/star-citizen/vehicle/quantum-travel/spool-ratio` | `vehicle.state.quantum_travel.spool_ratio` | float | 0–1 |  |
| `/star-citizen/vehicle/quantum-travel/state` | `vehicle.state.quantum_travel.state` | QuantumTravelState | off, idle, aligning, traveling, cooldown |  |

### Weapons and turret

Weapon controls depend on the current station. The turret field applies to a manned turret. Per-weapon and countermeasure lists are described under [Collections](#collections).

| GremlinEx address | SDK field | SDK type | Units or values | Notes |
| --- | --- | --- | --- | --- |
| `/star-citizen/turret/light-amplification` | `turret.light_amplification` | bool | on, off | Turret canopy night vision. |
| `/star-citizen/weapons/preset-index` | `weapons.preset_index` | uint32 |  | First preset is 0. |
| `/star-citizen/weapons/preset-name` | `weapons.preset_name` | string |  | Active weapon group. |
| `/star-citizen/weapons/settings/fallback-convergence-distance` | `weapons.settings.fallback_convergence_distance` | bool | on, off | Use fallback convergence without a locked target. |
| `/star-citizen/weapons/settings/gimbals-locked` | `weapons.settings.gimbals_locked` | bool | on, off | Weapons point forward. |
| `/star-citizen/weapons/settings/magnified-ui` | `weapons.settings.magnified_ui` | bool | on, off |  |
| `/star-citizen/weapons/settings/precision-lines` | `weapons.settings.precision_lines` | bool | on, off |  |
| `/star-citizen/weapons/settings/staggered-fire` | `weapons.settings.staggered_fire` | bool | on, off | Weapons fire in sequence. |
| `/star-citizen/weapons/settings/use-fading-pips` | `weapons.settings.use_fading_pips` | bool | on, off | Pip visibility reflects hit probability. |
| `/star-citizen/weapons/settings/use-lag-pips` | `weapons.settings.use_lag_pips` | bool | on, off | Lead indicators compensate for velocity. |
| `/star-citizen/weapons/settings/use-single-pips` | `weapons.settings.use_single_pips` | bool | on, off | One shared aiming indicator. |

### Player and location

Crew role is available when seated. Pilot includes drivers and helmsmen. The hierarchy runs from the outermost known system to the local location and can omit levels. The jurisdiction is independent of that list.

| GremlinEx address | SDK field | SDK type | Units or values | Notes |
| --- | --- | --- | --- | --- |
| `/star-citizen/actor/state/crew-role` | `actor.state.crew_role` | ActorCrewRole | pilot, gunner, crew |  |
| `/star-citizen/actor/state/crime-stat` | `actor.state.crime_stat` | uint32 |  | Rating for the current jurisdiction. |
| `/star-citizen/actor/state/location/armistice-zone` | `actor.state.location.armistice_zone` | bool | on, off | Player is in an armistice zone. |
| `/star-citizen/actor/state/location/hierarchy/display-name` | `actor.state.location.hierarchy[].display_name` | string |  | Localized names joined with ` / `. |
| `/star-citizen/actor/state/location/hierarchy/id` | `actor.state.location.hierarchy[].id` | string |  | Record IDs joined with ` / `. |
| `/star-citizen/actor/state/location/jurisdiction/display-name` | `actor.state.location.jurisdiction.display_name` | string |  | Localized name. |
| `/star-citizen/actor/state/location/jurisdiction/id` | `actor.state.location.jurisdiction.id` | string |  | Stable location record ID. |
| `/star-citizen/actor/state/locomotion` | `actor.state.locomotion` | ActorLocomotionState | on-foot, eva, seated |  |
| `/star-citizen/actor/state/operator-mode` | `actor.state.operator_mode` | ActorOperatorMode | inactive, flight, combat, turret, missile, scanning, mining, quantum-navigation, refuel, salvage | Current seat’s operating mode. |
| `/star-citizen/actor/state/player-name` | `actor.state.player_name` | string |  | Empty until the server supplies a handle. |
| `/star-citizen/actor/state/seat-name` | `actor.state.seat_name` | string |  | Seat occupied by the local player. |
| `/star-citizen/actor/state/uec-balance` | `actor.state.uec_balance` | int64 | UEC | Player balance. |

### Vitals and environment

A gauge supplies a current value and a maximum. For a percentage, divide current by a positive maximum and multiply by 100. Body temperature is measured in degrees Celsius. The SDK does not specify a unit for ambient radiation rate.

| GremlinEx address | SDK field | SDK type | Units or values | Notes |
| --- | --- | --- | --- | --- |
| `/star-citizen/actor/environment/ambient-radiation-rate` | `actor.environment.ambient_radiation_rate` | float |  |  |
| `/star-citizen/actor/environment/breathable-atmosphere` | `actor.environment.breathable_atmosphere` | bool | on, off | Air is safe without a helmet. |
| `/star-citizen/actor/environment/external-temperature` | `actor.environment.external_temperature` | float | °C | Air outside the suit. |
| `/star-citizen/actor/vitals/body-temperature/current` | `actor.vitals.body_temperature.current` | float | °C |  |
| `/star-citizen/actor/vitals/body-temperature/max` | `actor.vitals.body_temperature.max` | float | °C |  |
| `/star-citizen/actor/vitals/gravity` | `actor.vitals.gravity` | float | G |  |
| `/star-citizen/actor/vitals/health/current` | `actor.vitals.health.current` | float |  |  |
| `/star-citizen/actor/vitals/health/max` | `actor.vitals.health.max` | float |  |  |
| `/star-citizen/actor/vitals/heart-rate` | `actor.vitals.heart_rate` | float | beats/min |  |
| `/star-citizen/actor/vitals/hunger/current` | `actor.vitals.hunger.current` | float |  |  |
| `/star-citizen/actor/vitals/hunger/max` | `actor.vitals.hunger.max` | float |  |  |
| `/star-citizen/actor/vitals/intoxication-level` | `actor.vitals.intoxication_level` | int32 | 0 sober, 1 mild, 2 intoxicated, 3 overdose |  |
| `/star-citizen/actor/vitals/oxygen/current` | `actor.vitals.oxygen.current` | float |  |  |
| `/star-citizen/actor/vitals/oxygen/max` | `actor.vitals.oxygen.max` | float |  |  |
| `/star-citizen/actor/vitals/pressure` | `actor.vitals.pressure` | float | atm |  |
| `/star-citizen/actor/vitals/thirst/current` | `actor.vitals.thirst.current` | float |  |  |
| `/star-citizen/actor/vitals/thirst/max` | `actor.vitals.thirst.max` | float |  |  |

### Tracked contract

Only a tracked contract has a revision. The game sends details once per revision, sometimes a few frames later. GremlinEx retains them for that revision and clears them on a revision change, loss of tracking or a new session. The SDK exposes one current HUD objective and counts, not an objective list.

| GremlinEx address | SDK field | SDK type | Units or values | Notes |
| --- | --- | --- | --- | --- |
| `/star-citizen/actor/state/tracked-contract/details/contract-id` | `actor.state.tracked_contract.details.contract_id` | string |  | Definition ID can recur across separate accepts. |
| `/star-citizen/actor/state/tracked-contract/details/current-objective/text` | `actor.state.tracked_contract.details.current_objective.text` | string |  | Highest-priority visible objective. |
| `/star-citizen/actor/state/tracked-contract/details/ends-at-unix-ms` | `actor.state.tracked_contract.details.ends_at_unix_ms` | int64 | ms | UTC expiry, absent without a deadline. |
| `/star-citizen/actor/state/tracked-contract/details/giver-name` | `actor.state.tracked_contract.details.giver_name` | string |  |  |
| `/star-citizen/actor/state/tracked-contract/details/objectives-completed` | `actor.state.tracked_contract.details.objectives_completed` | uint32 |  | Completed visible objectives. |
| `/star-citizen/actor/state/tracked-contract/details/objectives-total` | `actor.state.tracked_contract.details.objectives_total` | uint32 |  | Visible active and completed objectives. |
| `/star-citizen/actor/state/tracked-contract/details/title` | `actor.state.tracked_contract.details.title` | string |  |  |
| `/star-citizen/actor/state/tracked-contract/revision` | `actor.state.tracked_contract.revision` | uint32 |  |  |

### Force feedback

Angular axes X, Y and Z correspond to pitch, roll and yaw. Linear axes correspond to lateral, longitudinal and vertical movement. Resistance opposes motion. Damping increases with movement speed.

| GremlinEx address | SDK field | SDK type | Units or values | Notes |
| --- | --- | --- | --- | --- |
| `/star-citizen/force-feedback/angular/x/damping` | `force_feedback.angular.x.damping` | float | 0–1 |  |
| `/star-citizen/force-feedback/angular/x/resistance` | `force_feedback.angular.x.resistance` | float | 0–1 |  |
| `/star-citizen/force-feedback/angular/y/damping` | `force_feedback.angular.y.damping` | float | 0–1 |  |
| `/star-citizen/force-feedback/angular/y/resistance` | `force_feedback.angular.y.resistance` | float | 0–1 |  |
| `/star-citizen/force-feedback/angular/z/damping` | `force_feedback.angular.z.damping` | float | 0–1 |  |
| `/star-citizen/force-feedback/angular/z/resistance` | `force_feedback.angular.z.resistance` | float | 0–1 |  |
| `/star-citizen/force-feedback/gunfire` | `force_feedback.gunfire` | float | 0–1 | Recoil intensity. |
| `/star-citizen/force-feedback/linear/x/damping` | `force_feedback.linear.x.damping` | float | 0–1 |  |
| `/star-citizen/force-feedback/linear/x/resistance` | `force_feedback.linear.x.resistance` | float | 0–1 |  |
| `/star-citizen/force-feedback/linear/y/damping` | `force_feedback.linear.y.damping` | float | 0–1 |  |
| `/star-citizen/force-feedback/linear/y/resistance` | `force_feedback.linear.y.resistance` | float | 0–1 |  |
| `/star-citizen/force-feedback/linear/z/damping` | `force_feedback.linear.z.damping` | float | 0–1 |  |
| `/star-citizen/force-feedback/linear/z/resistance` | `force_feedback.linear.z.resistance` | float | 0–1 |  |
| `/star-citizen/force-feedback/stick-shaker` | `force_feedback.stick_shaker` | float | 0–1 | Stall or flight hazard warning. |

### Performance and network

These fields require `server.game.telemetry.debug.displayinfo`. The game refreshes them about once per second. Network statistics require a server connection. Server measurements appear after the first report. GPU, memory and shard details may be absent.

| GremlinEx address | SDK field | SDK type | Units or values | Notes |
| --- | --- | --- | --- | --- |
| `/star-citizen/game/debug/fps` | `game.debug.fps` | float | frames/s |  |
| `/star-citizen/game/debug/frame-time-ms` | `game.debug.frame_time_ms` | float | ms |  |
| `/star-citizen/game/debug/gpu-ms` | `game.debug.gpu_ms` | float | ms |  |
| `/star-citizen/game/debug/main-thread-ms` | `game.debug.main_thread_ms` | float | ms |  |
| `/star-citizen/game/debug/network/bits-per-second-in` | `game.debug.network.bits_per_second_in` | uint32 | bit/s |  |
| `/star-citizen/game/debug/network/bits-per-second-out` | `game.debug.network.bits_per_second_out` | uint32 | bit/s |  |
| `/star-citizen/game/debug/network/packet-loss-percent` | `game.debug.network.packet_loss_percent` | float | % |  |
| `/star-citizen/game/debug/network/ping-ms` | `game.debug.network.ping_ms` | float | ms |  |
| `/star-citizen/game/debug/render-thread-ms` | `game.debug.render_thread_ms` | float | ms |  |
| `/star-citizen/game/debug/server/fps` | `game.debug.server.fps` | float | frames/s |  |
| `/star-citizen/game/debug/server/hitch-count` | `game.debug.server.hitch_count` | uint32 |  | Server frame hitches since the previous report. |
| `/star-citizen/game/debug/server/max-frame-time-ms` | `game.debug.server.max_frame_time_ms` | float | ms |  |
| `/star-citizen/game/debug/server/min-frame-time-ms` | `game.debug.server.min_frame_time_ms` | float | ms |  |
| `/star-citizen/game/debug/shard-id` | `game.debug.shard_id` | string |  |  |
| `/star-citizen/game/debug/shard-name` | `game.debug.shard_name` | string |  |  |
| `/star-citizen/game/debug/universe-time-unix-ms` | `game.debug.universe_time_unix_ms` | int64 | ms | Universe clock since the Unix epoch. |
| `/star-citizen/game/debug/vram/budget-mb` | `game.debug.vram.budget_mb` | uint32 | MiB | Driver-reported budget. |
| `/star-citizen/game/debug/vram/used-mb` | `game.debug.vram.used_mb` | uint32 | MiB | Includes dedicated memory displaced to system RAM. |

### Calculated readings

GremlinEx derives these values locally. Changing display units leaves the raw SDK values unchanged. At an absolute speed of 100,000 m/s or more, the readout switches to a percentage of light speed. Pair the display value with `speed_display_units`.

| GremlinEx address | Source | Value | Units or values | Notes |
| --- | --- | --- | --- | --- |
| `/star-citizen/altitude_display` | `vehicle/flight/instruments/altitude` | number | m, ft | Converted altitude. |
| `/star-citizen/altitude_units` | `Display settings` | text | m, ft | Selected altitude unit. |
| `/star-citizen/flight-ready` | `main-power, engines` | text | on, off | Both power and engines on. |
| `/star-citizen/shields` | `shield-generators, shield-emitters` | text | on, off | Both power groups on. |
| `/star-citizen/speed_display` | `vehicle/flight/instruments/speed` | number | m/s, kph, mph, % c | Converted speed. |
| `/star-citizen/speed_display_units` | `vehicle/flight/instruments/speed` and display settings | text | m/s, kph, mph, % c | Unit currently shown. |
| `/star-citizen/speed_units` | `Display settings` | text | m/s, kph, mph | Selected speed unit. |
| `/star-citizen/vehicle/display-name` | `vehicle/name, vehicle/class` | text | text | Ship catalog and configured aliases. |

## Collections

The SDK returns lists whose lengths depend on the vehicle and session. Shield faces and the location hierarchy have the reading addresses above. The cockpit also displays weapon and countermeasure rows. A list index is local to that frame.

| SDK collection | Contents | How to use it |
| --- | --- | --- |
| `vehicle.state.shields.faces[]` | Health fractions in layout order | Index 0 is the whole bubble for a one-face layout. For four faces the order is front, aft, port, starboard. |
| `actor.state.location.hierarchy[]` | Each entry has `id` and `display_name` | Empty when unknown. Do not assign a fixed index to a planet or moon. |
| `weapons.weapons[]` | `name`, `is_powered`, `ready_to_fire`, `contained_in_preset` | A powered weapon can still be unavailable. No per-weapon ammo count is defined here. |
| `weapons.countermeasures[]` | `type` (1 decoy, 2 noise) and `amount` (uint32) | Remaining charges per pod. Zero means empty. |
| `events.events[]` | One `GameEvent.type` per occurrence | Process each entry once per frame sequence. |

## Game events

The plugin emits a press and release for each recognized occurrence. Use the press edge for a single cue. A refresh replays state readings without repeating past events. Unknown and unspecified event codes are ignored.

| SDK code | Button address | Meaning |
| --- | --- | --- |
| 1 | `/star-citizen/events/actor-spawn` | Player spawned |
| 2 | `/star-citizen/events/actor-dead` | Player died |
| 3 | `/star-citizen/events/actor-enter-seat` | Entered any seat, including a turret |
| 4 | `/star-citizen/events/actor-leave-seat` | Left a seat |
| 5 | `/star-citizen/events/actor-respawn` | Player respawned |
| 6 | `/star-citizen/events/actor-downed` | Player was incapacitated |

## Game actions

The SDK defines the service interface. The running game supplies the list of action IDs. Use **Configure game commands → Refresh Game Actions** to retrieve the current list before mapping a control.

### Requests and responses

All three calls use `sc.game.telemetry.v1.GameTelemetryService`. Each request needs `authorization: Bearer <passphrase>` metadata. The prefix is case-sensitive. Generating a new passphrase disconnects existing streams. An incorrect token returns `UNAUTHENTICATED`, repeated failures can produce `RESOURCE_EXHAUSTED` for up to one second, and a client without a passphrase returns `UNAVAILABLE`.

| Method | Request | Result |
| --- | --- | --- |
| `TelemetryStream` | Empty request | Stream of frames described above. |
| `ListTriggerableActions` | Empty request | Repeated entries containing `action_name`, `category` and `holdable`. |
| `TriggerGameAction` | Exact `action_name` string and optional `hold_ms` (uint32) | `status` and a possibly empty `message`. |

For a tap, omit `hold_ms` or send zero. For a holdable action, a positive duration presses now and schedules release in real time. The SDK caps the hold at **10,000 ms** even if the editor accepts a larger number. Leaving a seat can cancel a hold without a release.

| Status | Meaning |
| --- | --- |
| 0 · UNSPECIFIED | No outcome supplied. |
| 1 · OK | The game accepted the request. |
| 2 · UNKNOWN_ACTION | The game does not recognize the ID. Refresh the action list. |
| 3 · MAP_INACTIVE | The relevant action map is inactive in this context. |
| 4 · RATE_LIMITED | The action fired recently or a hold is pending. |
| 5 · FAILED | Execution failed. Check the returned message. |
| 6 · HOLD_NOT_ALLOWED | Send a tap for this action. |
| 7 · FILTERED | The current game state blocks the action, for example during a cutscene. |

### PTU build 13461600 action snapshot

This earlier game capture contains 191 actions, five of which support holds. The SDK does not guarantee that any particular ID will be available in your build or seat.

| Action ID | Game category | Hold supported | Description |
| --- | --- | --- | --- |
| `v_lights` | `lights_controller` | No | Toggle vehicle lights. |
| `v_lights_off` | `lights_controller` | No | Switch vehicle lights off. |
| `v_lights_on` | `lights_controller` | No | Switch vehicle lights on. |
| `mobiglas` | `player` | No | Open or close mobiGlas. |
| `toggle_flashlight` | `player` | No | Toggle the character flashlight. |
| `toggleEquipHelmet` | `player` | No | Toggle helmet equip state. |
| `v_starmap` | `player` | No | Open the star map. |
| `visor_wipe` | `player` | No | Wipe the visor. |
| `pc_pit_inventory` | `player_choice` | No | Pc pit inventory |
| `emote_agree` | `player_emotes` | No | Emote agree |
| `emote_angry` | `player_emotes` | No | Emote angry |
| `emote_atease` | `player_emotes` | No | Emote atease |
| `emote_attention` | `player_emotes` | No | Emote attention |
| `emote_blah` | `player_emotes` | No | Emote blah |
| `emote_bored` | `player_emotes` | No | Emote bored |
| `emote_bow` | `player_emotes` | No | Emote bow |
| `emote_burp` | `player_emotes` | No | Emote burp |
| `emote_cheer` | `player_emotes` | No | Emote cheer |
| `emote_chicken` | `player_emotes` | No | Emote chicken |
| `emote_clap` | `player_emotes` | No | Emote clap |
| `emote_come` | `player_emotes` | No | Emote come |
| `emote_cry` | `player_emotes` | No | Emote cry |
| `emote_dance` | `player_emotes` | No | Emote dance |
| `emote_disagree` | `player_emotes` | No | Emote disagree |
| `emote_failure` | `player_emotes` | No | Emote failure |
| `emote_flex` | `player_emotes` | No | Emote flex |
| `emote_flirt` | `player_emotes` | No | Emote flirt |
| `emote_gasp` | `player_emotes` | No | Emote gasp |
| `emote_gloat` | `player_emotes` | No | Emote gloat |
| `emote_greet` | `player_emotes` | No | Emote greet |
| `emote_laugh` | `player_emotes` | No | Emote laugh |
| `emote_launch` | `player_emotes` | No | Emote launch |
| `emote_point` | `player_emotes` | No | Emote point |
| `emote_rude` | `player_emotes` | No | Emote rude |
| `emote_salute` | `player_emotes` | No | Emote salute |
| `emote_sit` | `player_emotes` | No | Emote sit |
| `emote_sleep` | `player_emotes` | No | Emote sleep |
| `emote_smell` | `player_emotes` | No | Emote smell |
| `emote_taunt` | `player_emotes` | No | Emote taunt |
| `emote_threaten` | `player_emotes` | No | Emote threaten |
| `emote_wait` | `player_emotes` | No | Emote wait |
| `emote_wave` | `player_emotes` | No | Emote wave |
| `emote_whistle` | `player_emotes` | No | Emote whistle |
| `foip_cyclechannel` | `player_input_optical_tracking` | No | Foip cyclechannel |
| `foip_viewownplayer` | `player_input_optical_tracking` | Yes | Foip viewownplayer |
| `headtrack_enabled` | `player_input_optical_tracking` | No | Headtrack enabled |
| `headtrack_recenter_device` | `player_input_optical_tracking` | No | Headtrack recenter device |
| `hmd_recenter` | `player_input_optical_tracking` | No | Hmd recenter |
| `hmd_theater_mode_toggle` | `player_input_optical_tracking` | No | Hmd theater mode toggle |
| `hmd_toggle` | `player_input_optical_tracking` | No | Hmd toggle |
| `v_close_all_doors` | `seat_general` | No | Close all doors |
| `v_eject` | `seat_general` | No | Eject |
| `v_emergency_exit` | `seat_general` | No | Emergency exit |
| `v_enter_remote_turret_1` | `seat_general` | No | Enter remote turret 1 |
| `v_enter_remote_turret_2` | `seat_general` | No | Enter remote turret 2 |
| `v_enter_remote_turret_3` | `seat_general` | No | Enter remote turret 3 |
| `v_light_amplification_off` | `seat_general` | No | Light amplification off |
| `v_light_amplification_on` | `seat_general` | No | Light amplification on |
| `v_light_amplification_toggle` | `seat_general` | No | Light amplification toggle |
| `v_lock_all_doors` | `seat_general` | No | Lock all doors |
| `v_lock_all_ports` | `seat_general` | No | Lock all ports |
| `v_open_all_doors` | `seat_general` | No | Open all doors |
| `v_operator_mode_cycle_back` | `seat_general` | No | Operator mode cycle back |
| `v_operator_mode_cycle_forward` | `seat_general` | No | Operator mode cycle forward |
| `v_set_flight_mode` | `seat_general` | No | Set flight mode |
| `v_set_guns_mode` | `seat_general` | No | Set guns mode |
| `v_set_mining_mode` | `seat_general` | No | Set mining mode |
| `v_set_quantum_mode` | `seat_general` | No | Set quantum mode |
| `v_set_refuel_mode` | `seat_general` | No | Set refuel mode |
| `v_set_salvage_mode` | `seat_general` | No | Set salvage mode |
| `v_set_scan_mode` | `seat_general` | No | Set scan mode |
| `v_toggle_all_doorlocks` | `seat_general` | No | Toggle all doorlocks |
| `v_toggle_all_doors` | `seat_general` | No | Toggle all doors |
| `v_toggle_all_portlocks` | `seat_general` | No | Toggle all portlocks |
| `v_unlock_all_doors` | `seat_general` | No | Unlock all doors |
| `v_unlock_all_ports` | `seat_general` | No | Unlock all ports |
| `v_toggle_docking_request` | `spaceship_docking` | No | Toggle docking request |
| `v_flightready` | `spaceship_general` | No | Flightready |
| `v_self_destruct` | `spaceship_general` | No | Self destruct |
| `v_jettison_volatile_cargo` | `spaceship_mining` | No | Jettison volatile cargo |
| `v_mining_use_consumable1` | `spaceship_mining` | No | Mining use consumable1 |
| `v_mining_use_consumable2` | `spaceship_mining` | No | Mining use consumable2 |
| `v_mining_use_consumable3` | `spaceship_mining` | No | Mining use consumable3 |
| `v_mining_use_permanent_modifier` | `spaceship_mining` | No | Mining use permanent modifier |
| `v_toggle_mining_laser_type` | `spaceship_mining` | No | Toggle mining laser type |
| `v_atc_loading_area_request` | `spaceship_movement` | No | Atc loading area request |
| `v_atc_request` | `spaceship_movement` | No | Atc request |
| `v_deploy_landing_system` | `spaceship_movement` | No | Deploy landing system |
| `v_flight_advanced_hud_off` | `spaceship_movement` | No | Flight advanced hud off |
| `v_flight_advanced_hud_on` | `spaceship_movement` | No | Flight advanced hud on |
| `v_flight_advanced_hud_toggle` | `spaceship_movement` | No | Flight advanced hud toggle |
| `v_ifcs_command_off` | `spaceship_movement` | No | Ifcs command off |
| `v_ifcs_command_on` | `spaceship_movement` | No | Ifcs command on |
| `v_ifcs_command_toggle` | `spaceship_movement` | No | Ifcs command toggle |
| `v_ifcs_core_off` | `spaceship_movement` | No | Ifcs core off |
| `v_ifcs_core_on` | `spaceship_movement` | No | Ifcs core on |
| `v_ifcs_core_toggle` | `spaceship_movement` | No | Ifcs core toggle |
| `v_ifcs_gravity_compensation_off` | `spaceship_movement` | No | Ifcs gravity compensation off |
| `v_ifcs_gravity_compensation_on` | `spaceship_movement` | No | Ifcs gravity compensation on |
| `v_ifcs_gravity_compensation_toggle` | `spaceship_movement` | No | Ifcs gravity compensation toggle |
| `v_ifcs_gsafe_off` | `spaceship_movement` | No | Ifcs gsafe off |
| `v_ifcs_gsafe_on` | `spaceship_movement` | No | Ifcs gsafe on |
| `v_ifcs_proximity_assist_off` | `spaceship_movement` | No | Ifcs proximity assist off |
| `v_ifcs_proximity_assist_on` | `spaceship_movement` | No | Ifcs proximity assist on |
| `v_ifcs_proximity_assist_toggle` | `spaceship_movement` | No | Ifcs proximity assist toggle |
| `v_ifcs_reset_gmeter_max` | `spaceship_movement` | No | Ifcs reset gmeter max |
| `v_ifcs_speed_limiter_down` | `spaceship_movement` | Yes | Ifcs speed limiter down |
| `v_ifcs_speed_limiter_off` | `spaceship_movement` | No | Ifcs speed limiter off |
| `v_ifcs_speed_limiter_on` | `spaceship_movement` | No | Ifcs speed limiter on |
| `v_ifcs_speed_limiter_toggle` | `spaceship_movement` | No | Ifcs speed limiter toggle |
| `v_ifcs_speed_limiter_up` | `spaceship_movement` | Yes | Ifcs speed limiter up |
| `v_ifcs_stability_off` | `spaceship_movement` | No | Ifcs stability off |
| `v_ifcs_stability_on` | `spaceship_movement` | No | Ifcs stability on |
| `v_ifcs_stability_toggle` | `spaceship_movement` | No | Ifcs stability toggle |
| `v_ifcs_throttle_set_normal` | `spaceship_movement` | No | Ifcs throttle set normal |
| `v_ifcs_throttle_set_sticky` | `spaceship_movement` | No | Ifcs throttle set sticky |
| `v_ifcs_throttle_swap_mode` | `spaceship_movement` | No | Ifcs throttle swap mode |
| `v_ifcs_toggle_esp` | `spaceship_movement` | No | Ifcs toggle esp |
| `v_ifcs_toggle_gforce_safety` | `spaceship_movement` | No | Ifcs toggle gforce safety |
| `v_ifcs_vector_decoupling_off` | `spaceship_movement` | No | Ifcs vector decoupling off |
| `v_ifcs_vector_decoupling_on` | `spaceship_movement` | No | Ifcs vector decoupling on |
| `v_ifcs_vector_decoupling_toggle` | `spaceship_movement` | No | Ifcs vector decoupling toggle |
| `v_ifcs_wind_compensation_off` | `spaceship_movement` | No | Ifcs wind compensation off |
| `v_ifcs_wind_compensation_on` | `spaceship_movement` | No | Ifcs wind compensation on |
| `v_ifcs_wind_compensation_toggle` | `spaceship_movement` | No | Ifcs wind compensation toggle |
| `v_master_mode_cycle` | `spaceship_movement` | No | Master mode cycle |
| `v_master_mode_set_nav` | `spaceship_movement` | No | Master mode set nav |
| `v_master_mode_set_scm` | `spaceship_movement` | No | Master mode set scm |
| `v_retract_landing_system` | `spaceship_movement` | No | Retract landing system |
| `v_toggle_landing_system` | `spaceship_movement` | No | Toggle landing system |
| `v_transform_cycle` | `spaceship_movement` | No | Transform cycle |
| `v_transform_deploy` | `spaceship_movement` | No | Transform deploy |
| `v_transform_retract` | `spaceship_movement` | No | Transform retract |
| `v_vtol_off` | `spaceship_movement` | No | Vtol off |
| `v_vtol_on` | `spaceship_movement` | No | Vtol on |
| `v_vtol_toggle` | `spaceship_movement` | No | Vtol toggle |
| `v_power_set_off` | `spaceship_power` | No | Power set off |
| `v_power_set_on` | `spaceship_power` | No | Power set on |
| `v_power_set_shields_off` | `spaceship_power` | No | Power set shields off |
| `v_power_set_shields_on` | `spaceship_power` | No | Power set shields on |
| `v_power_set_thrusters_off` | `spaceship_power` | No | Power set thrusters off |
| `v_power_set_thrusters_on` | `spaceship_power` | No | Power set thrusters on |
| `v_power_set_weapons_off` | `spaceship_power` | No | Power set weapons off |
| `v_power_set_weapons_on` | `spaceship_power` | No | Power set weapons on |
| `v_power_toggle` | `spaceship_power` | No | Power toggle |
| `v_power_toggle_shields` | `spaceship_power` | No | Power toggle shields |
| `v_power_toggle_thrusters` | `spaceship_power` | No | Power toggle thrusters |
| `v_power_toggle_weapons` | `spaceship_power` | No | Power toggle weapons |
| `v_toggle_qdrive_engagement` | `spaceship_quantum` | No | Toggle qdrive engagement |
| `v_invoke_ping` | `spaceship_radar` | Yes | Activate the vehicle radar ping. |
| `tractor_beam_vehicle_decrease_distance` | `spaceship_salvage` | No | Tractor beam vehicle decrease distance |
| `tractor_beam_vehicle_increase_distance` | `spaceship_salvage` | No | Tractor beam vehicle increase distance |
| `v_salvage_cycle_modifiers_focused` | `spaceship_salvage` | No | Salvage cycle modifiers focused |
| `v_salvage_cycle_modifiers_left` | `spaceship_salvage` | No | Salvage cycle modifiers left |
| `v_salvage_cycle_modifiers_right` | `spaceship_salvage` | No | Salvage cycle modifiers right |
| `v_salvage_cycle_modifiers_structural` | `spaceship_salvage` | No | Salvage cycle modifiers structural |
| `v_salvage_decrease_beam_spacing` | `spaceship_salvage` | No | Salvage decrease beam spacing |
| `v_salvage_focus_all_heads` | `spaceship_salvage` | No | Salvage focus all heads |
| `v_salvage_focus_disintegrate` | `spaceship_salvage` | No | Salvage focus disintegrate |
| `v_salvage_focus_fracture` | `spaceship_salvage` | No | Salvage focus fracture |
| `v_salvage_focus_left` | `spaceship_salvage` | No | Salvage focus left |
| `v_salvage_focus_right` | `spaceship_salvage` | No | Salvage focus right |
| `v_salvage_increase_beam_spacing` | `spaceship_salvage` | No | Salvage increase beam spacing |
| `v_salvage_reset_gimbal` | `spaceship_salvage` | No | Salvage reset gimbal |
| `v_salvage_toggle_beam_spacing_axis` | `spaceship_salvage` | No | Salvage toggle beam spacing axis |
| `v_salvage_toggle_gimbal_mode` | `spaceship_salvage` | No | Salvage toggle gimbal mode |
| `v_dec_scan_focus_level` | `spaceship_scanning` | No | Dec scan focus level |
| `v_inc_scan_focus_level` | `spaceship_scanning` | No | Inc scan focus level |
| `v_scanning_trigger_scan` | `spaceship_scanning` | Yes | Scanning trigger scan |
| `v_target_hail` | `spaceship_target_hailing` | No | Target hail |
| `v_weapon_gimbals_state_set_locked` | `spaceship_weapons` | No | Weapon gimbals state set locked |
| `v_weapon_gimbals_state_set_unlocked` | `spaceship_weapons` | No | Weapon gimbals state set unlocked |
| `v_weapon_gimbals_state_toggle` | `spaceship_weapons` | No | Weapon gimbals state toggle |
| `v_weapon_pip_combination_type_set_combined_weapon_group` | `spaceship_weapons` | No | Weapon pip combination type set combined weapon group |
| `v_weapon_pip_combination_type_set_single` | `spaceship_weapons` | No | Weapon pip combination type set single |
| `v_weapon_pip_combination_type_toggle` | `spaceship_weapons` | No | Weapon pip combination type toggle |
| `v_weapon_pip_fade_off` | `spaceship_weapons` | No | Weapon pip fade off |
| `v_weapon_pip_fade_on` | `spaceship_weapons` | No | Weapon pip fade on |
| `v_weapon_pip_fade_toggle` | `spaceship_weapons` | No | Weapon pip fade toggle |
| `v_weapon_pip_prec_line_off` | `spaceship_weapons` | No | Weapon pip prec line off |
| `v_weapon_pip_prec_line_on` | `spaceship_weapons` | No | Weapon pip prec line on |
| `v_weapon_pip_prec_line_toggle` | `spaceship_weapons` | No | Weapon pip prec line toggle |
| `v_weapon_pip_set_lag` | `spaceship_weapons` | No | Weapon pip set lag |
| `v_weapon_pip_set_lead` | `spaceship_weapons` | No | Weapon pip set lead |
| `v_weapon_pip_toggle_lead_lag` | `spaceship_weapons` | No | Weapon pip toggle lead lag |
| `v_weapon_staggered_fire_off` | `spaceship_weapons` | No | Weapon staggered fire off |
| `v_weapon_staggered_fire_on` | `spaceship_weapons` | No | Weapon staggered fire on |
| `v_weapon_staggered_fire_toggle` | `spaceship_weapons` | No | Weapon staggered fire toggle |
| `v_weapon_ui_scale_off` | `spaceship_weapons` | No | Weapon ui scale off |
| `v_weapon_ui_scale_on` | `spaceship_weapons` | No | Weapon ui scale on |
| `v_weapon_ui_scale_toggle` | `spaceship_weapons` | No | Weapon ui scale toggle |
