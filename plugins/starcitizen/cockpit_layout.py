# Copyright (C) 2026 EMCS (Gremlin Ex (GEX) contributions)
#
# Written for Gremlin Ex by Muchimi
# Some portions are derived from the original 2019 Joystick Gremlin by Lionel Ott and other contributors.
#
# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU General Public License as published by
# the Free Software Foundation, either version 3 of the License, or
# (at your option) any later version.
#
# This program is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE. See the
# GNU General Public License for more details.
#
# You should have received a copy of the GNU General Public License
# along with this program. If not, see <https://www.gnu.org/licenses/>.

"""Readings, collections, and controls shared by the Star Citizen cockpit pages."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Control:
    label: str
    action: str
    widget: str = ""
    audio: str = ""


def controls(*rows):
    return tuple(Control(*row) for row in rows)


@dataclass(frozen=True)
class SwitchControl:
    name: str
    preset: str
    positions: tuple[Control, Control]
    feedback: tuple[str, ...] = ()
    replaces: tuple[str, ...] = ()
    annunciator: bool = False


POWER_SWITCHES = (
    SwitchControl("Main power", "metal_toggle_3way", controls(
        ("Off", "v_power_set_off"), ("On", "v_power_set_on"),
    ), ("main-power",), ("v_power_toggle",), annunciator=True),
    SwitchControl("Engines", "metal_toggle_2way", controls(
        ("Off", "v_power_set_thrusters_off"), ("On", "v_power_set_thrusters_on"),
    ), ("engines",), ("v_power_toggle_thrusters",), annunciator=True),
    SwitchControl("Shields", "metal_toggle_one_side_return", controls(
        ("Off", "v_power_set_shields_off"), ("On", "v_power_set_shields_on"),
    ), ("shields", "shield-status"), ("v_power_toggle_shields",), annunciator=True),
    SwitchControl("Weapons", "capped_toggle_spring_return", controls(
        ("Off", "v_power_set_weapons_off"), ("On", "v_power_set_weapons_on"),
    ), ("weapons-power",), ("v_power_toggle_weapons",), annunciator=True),
)
FLIGHT_SWITCHES = (
    SwitchControl("Landing gear", "metal_toggle_2way", controls(
        ("Retract", "v_retract_landing_system"), ("Deploy", "v_deploy_landing_system"),
    ), ("gear",), ("v_toggle_landing_system",), annunciator=True),
    SwitchControl("VTOL", "metal_toggle_3way", controls(
        ("Retract", "v_vtol_off"), ("Deploy", "v_vtol_on"),
    ), ("vtol",), ("v_vtol_toggle",), annunciator=True),
    SwitchControl("Exterior lights", "capped_toggle_2way", controls(
        ("Off", "v_lights_off"), ("On", "v_lights_on"),
    ), ("lights",), ("v_lights",)),
    SwitchControl("Doors", "capped_toggle_3way", controls(
        ("Close", "v_close_all_doors", "6b0a9498-4f94-446c-96ca-e419ae04ccad"),
        ("Open", "v_open_all_doors", "68d568ca-a60d-4513-b270-ea5eb6ebd3f2"),
    ), ("vehicle/doors/open-state",), ("v_toggle_all_doors",)),
)
SWITCH_GROUPS = {
    "main": (("Ship power", POWER_SWITCHES), ("Flight controls", FLIGHT_SWITCHES[:3])),
    "flight": (("Flight switches", FLIGHT_SWITCHES), ("Power switches", POWER_SWITCHES)),
    "combat": (("Power switches", POWER_SWITCHES),),
    "ship": (("Power switches", POWER_SWITCHES),),
}


def readings(prefix, *rows):
    return tuple((label, prefix + path, *alternates) for label, path, *alternates in rows)


VEHICLE = readings("",
    ("Vehicle", "vehicle/name"), ("Breathable air", "actor/environment/breathable-atmosphere"),
    ("Flight ready", "flight-ready"), ("Landed", "landed"), ("Landing gear", "gear"),
    ("VTOL", "vtol"), ("Wings / transformation", "wings"), ("Exterior lights", "lights"),
    ("Doors", "vehicle/doors/open-state"), ("Door locks", "vehicle/doors/lock-state"),
    ("Master mode", "master-mode"), ("Operator mode", "actor/state/operator-mode"),
    ("Vehicle health", "vehicle/health"),
)
COMPONENTS = readings("",
    ("Main power", "main-power"), ("Engine power", "engines"), ("Coolers", "coolers"),
    ("Weapons power", "weapons-power"), ("Shield status", "shield-status", "shields"),
    ("Shield generators", "shield-generators"), ("Shield emitters", "shield-emitters"),
    ("Life support", "life-support"), ("Gravity generators", "gravity-generators"),
    ("Sensors", "sensors"), ("Quantum drive", "quantum-drive"),
)

@dataclass(frozen=True)
class IfcsMode:
    name: str
    path: str
    toggle: str = ""
    widget: str = ""
    setter: str = ""
    decoupling: bool = False

    @property
    def id(self):
        return self.toggle or f"ifcs-{self.path}"


IFCS_MODES = (
    IfcsMode("Coupled flight", "coupled", "v_ifcs_vector_decoupling_toggle",
             "3e602b45-2987-47de-8a1b-4e73e191be54", "v_ifcs_vector_decoupling", decoupling=True),
    IfcsMode("G-safe", "g-safe", "v_ifcs_toggle_gforce_safety",
             "0d917c1d-fea9-4359-b048-3e5b16e441fe", "v_ifcs_gsafe"),
    IfcsMode("Speed limiter", "speed-limiter", "v_ifcs_speed_limiter_toggle",
             "ec17b9ed-50b4-4743-90fd-1d0ee5d3608b", "v_ifcs_speed_limiter"),
    IfcsMode("ESP", "esp", "v_ifcs_toggle_esp", "1b394907-9a25-4211-a758-3520670161ac"),
    IfcsMode("Proximity assist", "proximity-assist", "v_ifcs_proximity_assist_toggle",
             "fa40c877-db82-4b38-afd7-9b9091314682", "v_ifcs_proximity_assist"),
    IfcsMode("Gravity compensation", "gravity-compensation", "v_ifcs_gravity_compensation_toggle",
             "1f4659ac-f9a9-4894-97e8-972d483adfa5", "v_ifcs_gravity_compensation"),
    IfcsMode("Wind compensation", "wind-compensation", "v_ifcs_wind_compensation_toggle",
             "fe345de3-4386-4c0e-99f8-ff7c9d7dfd54", "v_ifcs_wind_compensation"),
    IfcsMode("Stability assist", "stability", "v_ifcs_stability_toggle",
             "9dbe7b7b-6718-438d-afa0-e2ed9125fc06", "v_ifcs_stability"),
    IfcsMode("IFCS core", "core", "v_ifcs_core_toggle", setter="v_ifcs_core"),
    IfcsMode("Command behaviour", "command-behaviour", "v_ifcs_command_toggle", setter="v_ifcs_command"),
    IfcsMode("Cruise mode", "cruise-mode"),
    IfcsMode("Landing proximity assist", "proximity-assist-landing"),
)
COUPLED_MODE = next(mode for mode in IFCS_MODES if mode.path == "coupled")
IFCS_PANELS = {"main": (COUPLED_MODE,), "ifcs": IFCS_MODES, "flight": IFCS_MODES[:5], "combat": IFCS_MODES[:5]}
IFCS_DIAGNOSTICS = readings("vehicle/flight/settings/",
    ("G-safe disabled by boost", "ifcs-g-safe-disabled-by-boost"),
    ("Space brake enables boost", "ifcs-spacebreak-enables-boost"),
)
# Absolute axes from the bundled Flight Operations overlay.
LIMITERS = {
    "flight": {
        "acceleration": ("Acceleration limit", "105dac10-ab49-4dec-97b0-d7e7c40d4c9c"),
        "speed": ("Speed limit", "34daa96c-52b6-406b-aeea-60ed56452e84"),
    },
    "mining": {"laser": ("Laser power", "64e278e7-17f0-4a32-b40b-b6fb12a4c1ac")},
    "combat": {"turret": ("Turret speed", "9b6e9e5b-8ceb-4364-b216-5e9f22a6366e")},
}
LIMITERS["main"] = {key: LIMITERS["flight"][key] for key in ("speed", "acceleration")}
RELAY_AUDIO_ACTIONS = frozenset({
    "v_power_toggle", "v_power_set_off", "v_power_set_on",
    "v_power_toggle_thrusters", "v_power_set_thrusters_off", "v_power_set_thrusters_on",
})
POWER = controls(
    ("Toggle main power", "v_power_toggle", "daf7b887-43bf-43f7-953e-02409df29bf1"),
    ("Toggle engines", "v_power_toggle_thrusters", "a85e6e78-30fe-4219-b9d3-8476d5d72399"),
    ("Toggle shields", "v_power_toggle_shields", "72097f9e-522d-4cd5-955f-67bf2f1f82e0"),
    ("Toggle weapons", "v_power_toggle_weapons"),
)
POWER_ALLOCATION = controls(
    ("Reset allocation", "", "05389f47-cead-4976-ae04-27f14f056716"),
    ("Engines −", "", "4ef4a20e-0b55-4333-8f74-41f42c464097"),
    ("Engines +", "", "cc6c000c-16f2-4feb-94bb-92c5689b005c"),
    ("Weapons −", "", "ce6faaa7-0bbe-4583-883f-1ff873de7116"),
    ("Weapons +", "", "2b60cec4-7c3e-4acb-9e75-91057c3c938a"),
    ("Shields −", "", "3251c171-3934-4d3c-91d8-8ea14ae5dc58"),
    ("Shields +", "", "a81ba144-7efe-44b3-b590-003083caf3af"),
    ("Coolers −", "", "6a593a88-2e20-4278-ba6a-559523259bef"),
    ("Coolers +", "", "b170ed78-2c31-4605-9e44-161ad72f2a66"),
    ("Life support −", "", "21a0b313-a8f0-43b1-91fa-701aaf60a2b4"),
    ("Life support +", "", "810b4f11-0a56-4f93-9e95-f681dd475109"),
    ("Quantum drive −", "", "a067d5b1-081a-4f41-b337-75d617c3cb4c"),
    ("Quantum drive +", "", "2a2c6ee7-bed5-4e00-8388-d5ce4ad86ea3"),
)
FLIGHT_CONTROLS = controls(
    ("Toggle landing gear", "v_toggle_landing_system", "60df6ccf-a32f-4e6c-af87-5cb948cd6f4e"),
    ("Toggle VTOL", "v_vtol_toggle", "2e875b4b-a6a1-43a7-ba9e-f89f8ff23673"),
    ("Transform", "v_transform_cycle", "30460f92-2cbb-4311-8ff5-25d4b8e65170"),
    ("Toggle exterior lights", "v_lights", "3128527d-463e-4b62-a191-a595431faab3"),
    ("LAMP · Night vision", "v_light_amplification_toggle", "5cbbd157-66d2-4339-9803-18fa671331b4", "push"),
    ("Toggle advanced HUD", "v_flight_advanced_hud_toggle"), ("Recenter head tracking", "headtrack_recenter_device"),
    ("ATC landing", "v_atc_request", "c26b037b-b677-4b5a-8d77-e87f8c42c3db", "push"),
    ("ATC loading", "v_atc_loading_area_request", "de8f7360-faec-4046-8bbd-bfe8a1ef6856", "push"),
    ("Request docking", "v_toggle_docking_request"),
    ("Toggle doors", "v_toggle_all_doors", "", "push"),
    ("Open doors", "v_open_all_doors", "68d568ca-a60d-4513-b270-ea5eb6ebd3f2", "push"),
    ("Close doors", "v_close_all_doors", "6b0a9498-4f94-446c-96ca-e419ae04ccad", "push"),
    ("Toggle door locks", "v_toggle_all_doorlocks", "", "push"),
    ("Lock doors", "v_lock_all_doors", "a98e4c41-b523-4170-916a-c0612841db7d"),
    ("Unlock doors", "v_unlock_all_doors", "ec582749-029a-46b7-a7ee-08a3b2e24dfb"),
    ("Flight mode", "v_set_flight_mode"), ("Guns mode", "v_set_guns_mode"),
    ("NAV master mode", "v_master_mode_set_nav", "cbde1605-f52f-48f2-a9fc-57221418ba41"),
    ("SCM master mode", "v_master_mode_set_scm", "6926faed-00f5-4eee-afca-4fc69c995e2e"),
    ("Quantum mode", "v_set_quantum_mode", "e0a64cd7-7b96-4efe-8484-05138b8e8706"),
    ("Engage / disengage quantum", "v_toggle_qdrive_engagement", "233e747d-1cc7-4add-8a18-749662f44043"),
    ("Star map", "v_starmap"),
)
TARGETS = controls(
    ("Target under reticle", "", "f9de44e4-95c4-41dd-b75a-e1dfea5171ae"),
    ("Cycle attacker", "", "6e046944-16ff-4808-8abf-8c5415e93024"),
    ("Cycle hostile", "", "d50eb31e-68d2-4623-91f6-67233134d6df"),
    ("Cycle friendly", "", "ac6d0eaa-1916-4bc4-b261-74532c21fab8"),
    ("Cycle all targets", "", "d0c8d278-73d5-47c1-a5cf-e751d626192d"),
    ("Unlock target", "", "e6722aa5-81c3-445f-88bf-1b2e301076eb"),
    ("Next subsystem", "", "dc7d8554-9e02-4bd1-9c50-7346aef4564b"),
    ("Hail target", "v_target_hail"),
)
SHIELD_ALLOCATION = controls(
    ("Top", "", "a27178bc-cd31-4659-9abe-3369d54c9bfc"),
    ("Front", "", "6dc06508-620a-413a-87eb-098559fafd1f"),
    ("Bottom", "", "49b436bf-cf0d-4b6a-9d6f-f5a7fd414952"),
    ("Port", "", "0bc34dd6-2204-4cc3-95ce-7868c110d0d5"),
    ("Balance", "", "412e442a-72b2-484d-a53c-fd9c99c54370"),
    ("Starboard", "", "887229ca-d3ae-41f7-9f5b-749eacbdf438"),
    ("Aft", "", "f3045a47-7802-4f6b-b52c-616c8622969d"),
)
# RSI documents front, back, left, right. Six-face builds are assumed to
# append the dorsal and ventral faces, in that order.
SHIELD_DIRECTIONS = ("Front", "Aft", "Port", "Starboard", "Top", "Bottom")
SHIELD_CONTROLS = {control.label: control for control in SHIELD_ALLOCATION if control.label in (*SHIELD_DIRECTIONS, "Balance")}
WEAPON_CONTROLS = controls(
    ("Toggle gimbal lock", "v_weapon_gimbals_state_toggle", "5102ca73-51f8-48a7-b91d-43d4b9ce511f"),
    ("Toggle staggered fire", "v_weapon_staggered_fire_toggle"),
    ("Toggle lead / lag PIP", "v_weapon_pip_toggle_lead_lag"),
    ("Previous weapon preset", "", "922c67e7-52d9-4a60-8c4d-39a088ca967f"),
    ("Next weapon preset", "", "ce8cf6de-5516-448e-b2b4-48010c4adb72"),
    ("Increase convergence distance", "v_weapon_convergence_distance_rel_increase"),
    ("Decrease convergence distance", "v_weapon_convergence_distance_rel_decrease"),
)
TURRETS = controls(
    ("Enter remote turret 1", "v_enter_remote_turret_1", "718be643-e769-4ab6-b285-fadf5e22c758"),
    ("Enter remote turret 2", "v_enter_remote_turret_2"), ("Enter remote turret 3", "v_enter_remote_turret_3"),
    ("Exit remote turret", "", "dd57c40f-cd77-460d-9970-87f7257f8da1"),
    ("Next turret", "", "12936173-6138-44dc-9c2e-bc2104e1b753"),
    ("Recenter turret", "", "1daa7a67-c0f9-4633-a0ec-95a942eb9b40"),
)
ENVIRONMENT = readings("",
    ("Radiation rate", "actor/environment/ambient-radiation-rate"),
    ("External temperature", "actor/environment/external-temperature"),
    ("Breathable atmosphere", "actor/environment/breathable-atmosphere"),
    ("Atmospheric density", "vehicle/flight/instruments/atmospheric-density", "actor/environment/atmospheric-density"),
    ("Helmet equipped", "actor/state/helmet-equipped", "actor/state/helmet-status"),
    ("Intoxication level", "actor/vitals/intoxication-level"), ("Pressure", "actor/vitals/pressure"),
) + readings("actor/vitals/", *(
    (f"{label} ({state})", f"{path}/{state}") for label, path in (
        ("Health", "health"), ("Hunger", "hunger"), ("Oxygen", "oxygen"),
        ("Thirst", "thirst"), ("Body temperature", "body-temperature"),
    ) for state in ("current", "max")
))
CONTRACT = readings("actor/state/tracked-contract/details/",
    ("Mission", "title"), ("Giver", "giver-name"), ("Current objective", "current-objective/text"),
    ("Objectives completed", "objectives-completed"), ("Objectives total", "objectives-total"),
    ("Expires", "ends-at-unix-ms"),
)
NETWORK = readings("game/debug/",
    ("Shard", "shard-name", "game/debug/shard-id"), ("Ping (ms)", "network/ping-ms"),
    ("Packet loss (%)", "network/packet-loss-percent"), ("Receive (bits/s)", "network/bits-per-second-in"),
    ("Send (bits/s)", "network/bits-per-second-out"), ("Frame time (ms)", "frame-time-ms"),
)
CHARTS = (("Game FPS", "game/debug/fps"), ("Server FPS", "game/debug/server/fps"))
INSTRUMENTS = readings("vehicle/flight/instruments/",
    ("Speed", "speed"), ("Altitude", "altitude"), ("Heading", "heading"),
    ("Hydrogen fuel", "hydrogen-fuel"), ("Quantum fuel", "quantum-fuel"),
    ("Boost engaged", "boost/engaged"), ("Boost reserves", "boost/reserves"), ("Boost output", "boost/output"),
) + readings("vehicle/flight/settings/",
    ("Advanced HUD (SCM)", "advanced-hud-enabled-scm"), ("Advanced HUD (NAV)", "advanced-hud-enabled-nav"),
)
QUANTUM = readings("", ("Drive", "quantum-drive"), ("Spool state", "quantum-spool")) + readings("vehicle/quantum-travel/",
    ("Quantum state", "state"), ("Destination", "destination/display-name"),
    ("Spool ratio", "spool-ratio"), ("Calibration ratio", "calibration-ratio"),
    ("ETA (s)", "eta-seconds"), ("Distance remaining (m)", "remaining-distance-m"),
)
DEFENSE = readings("", ("Vehicle health", "vehicle/health"), ("Shield level", "vehicle/shields/level"),
    ("Shield status", "shield-status", "shields"), ("Weapons power", "weapons-power"),
)
WEAPONS = readings("weapons/",
    ("Weapon preset", "preset-name", "weapons/preset-index"), ("Gimbals locked", "settings/gimbals-locked"),
    ("Staggered fire", "settings/staggered-fire"), ("Fallback convergence enabled", "settings/fallback-convergence-distance"),
    ("Convergence distance", "settings/convergence-distance"),
    ("Selected weapon", "selected-weapon/name", "weapons/active-weapon/name"),
    ("Ammo count", "selected-weapon/ammo-remaining", "weapons/selected-weapon/ammo-count",
     "weapons/active-weapon/ammo-count", "weapons/ammo-count"),
    ("Shots remaining", "selected-weapon/shots-remaining", "weapons/shots-remaining"),
) + readings("turret/", ("Turret light amplification", "light-amplification"))
OPERATOR = readings("actor/state/", ("Operator mode", "operator-mode"), ("Seat", "seat-name"), ("Crew role", "crew-role"))
TARGET = readings("vehicle/targeting/",
    ("Selected target", "target/name", "vehicle/targeting/target/display-name", "target/name"),
    ("Range", "target/distance-m", "vehicle/targeting/target/range-m", "target/distance-m"),
    ("Locked", "target/locked", "vehicle/targeting/target/is-locked", "target/locked"),
    ("Target status", "target/status", "vehicle/targeting/target/state", "target/status"),
    ("Subsystem", "target/subsystem/name", "vehicle/targeting/subsystem/name", "target/subsystem/name"),
    ("Subsystem status", "target/subsystem/status", "vehicle/targeting/target/subsystem/state", "target/subsystem/status"),
    ("Subsystem health", "target/subsystem/health"), ("Target hull", "target/health"),
    ("Target shields", "target/shields/level"), ("Closing speed", "target/closing-speed-m-s"),
    ("Affiliation", "target/affiliation"), ("Target class", "target/class"),
)

MINING = controls(
    ("Mining mode", "v_set_mining_mode", "fcf85721-fd0b-4160-9913-96eb076ac40b"),
    ("Toggle mining laser", "", "4ff0b096-acfe-4fe7-b58d-85426c54b416"),
    ("Fracture / extraction", "v_toggle_mining_laser_type", "249cf0f3-ca31-4abd-ad43-dbef1a5c358a"),
    ("Consumable 1", "v_mining_use_consumable1", "dc5eb3c9-c6a2-49e5-a7d8-886a1fa9e3b5"),
    ("Consumable 2", "v_mining_use_consumable2", "1efee629-4858-4e4f-8087-85f50d08917a"),
    ("Consumable 3", "v_mining_use_consumable3", "8b5c7617-4753-44e4-847f-d70dee5aa643"),
    ("Use permanent modifier", "v_mining_use_permanent_modifier", "58d22f3f-0cd4-454b-be82-7975891464ff"),
)
SCANNING = controls(
    ("Scanning mode", "v_set_scan_mode", "1557cc38-ff22-4c23-93bb-3028b2f6db2b"),
    ("Ping", "v_invoke_ping", "be394ed4-d8a3-4787-bbf9-372172c51556"),
    ("Scan", "v_scanning_trigger_scan", "c3768323-3f38-48a7-9faf-0868aec24d80"),
    ("Decrease focus", "v_dec_scan_focus_level", "af5ab228-4bd8-4319-8871-544d2b1933d8"),
    ("Increase focus", "v_inc_scan_focus_level", "029b989c-0a32-4d97-a6f9-1e3ea460fa48"),
    ("Previous contact", "", "94e6507f-d2bd-4113-b7dc-b8bb525f31f7"),
    ("Next contact", "", "5c35f075-f317-4fa6-996d-568a15b46394"),
)

# Collections are addressed by protobuf field name. Display columns only when the descriptor has them.
COLLECTIONS = {
    "Shield faces": (("vehicle.state.shields.faces",), ()),
    "Weapons": (("weapons.weapons",), (
        ("Name", "name"), ("Powered", "is_powered"), ("Ready", "ready_to_fire"), ("In preset", "contained_in_preset"),
        ("Selected", "is_selected", "selected", "is_active"),
        ("Ammo", "ammo_remaining", "ammo_count", "ammo.current", "shots_remaining"),
    )),
    "Countermeasures": (("weapons.countermeasures",), (
        ("Type", "name", "type", "countermeasure_type"), ("Ammo", "amount", "count", "ammo_count", "remaining", "current_ammo"),
    )),
    "Objectives": (("actor.state.tracked_contract.details.objectives",), (
        ("Objective", "text", "description", "title"), ("Status", "state", "status", "completed"),
    )),
    "Components": (("vehicle.components", "vehicle.state.components"), (
        ("Name", "name", "display_name"), ("Power", "is_powered", "powered"), ("Health", "health"),
    )),
}

# A single page description drives navigation, telemetry and the action allowlist.
ANNUNCIATOR_ICONS = {
    "v_toggle_landing_system": "gear",
    "v_vtol_toggle": "vtol",
    "v_transform_cycle": "transform",
    "v_lights": "lights",
    "v_invoke_ping": "ping",
    "v_toggle_all_doors": "doors",
    "v_toggle_all_doorlocks": "lock",
    "v_power_toggle": "power",
    "v_power_toggle_thrusters": "engines",
    "v_power_toggle_shields": "shields",
    "v_power_toggle_weapons": "weapons",
    COUPLED_MODE.toggle: "coupled",
    "v_toggle_qdrive_engagement": "quantum",
    "v_atc_request": "landing",
    "v_atc_loading_area_request": "loading",
}
MAIN_CONTROLS = tuple(control for control in FLIGHT_CONTROLS if control.action in {
    "v_toggle_landing_system", "v_vtol_toggle", "v_transform_cycle", "v_toggle_all_doors",
    "v_toggle_all_doorlocks", "v_atc_request", "v_atc_loading_area_request",
}) + (Control("Toggle exterior lights", "v_lights"), Control("Quantum / Jump", "v_toggle_qdrive_engagement"))
MASTER_MODES = {"NAV": "navigation", "SCM": "scm"}
FLIGHT_READINGS = (
    ("Instruments", INSTRUMENTS + DEFENSE[:3] + (
        ("Landed", "landed"), ("Master mode", "master-mode"), ("Operator mode", "actor/state/operator-mode"),
    )),
    ("Quantum travel", QUANTUM),
)

PAGES = {
    "main": ("Main", (("Instruments", INSTRUMENTS[:3]),),
             (("Ship power", POWER), ("Flight controls", MAIN_CONTROLS)), ("Shield faces",)),
    "flight": ("Flight", (), (("Flight controls", FLIGHT_CONTROLS), ("Power", POWER), ("Power distribution", POWER_ALLOCATION)),
        ("Shield faces",)),
    "combat": ("Combat", (
        ("Target", TARGET), ("Defense", DEFENSE), ("Weapons and turrets", WEAPONS),
        ("Crew and mode", OPERATOR),
    ), (("Target selection", TARGETS), ("Weapons", WEAPON_CONTROLS),
        ("Turrets", TURRETS), ("Power", POWER), ("Power distribution", POWER_ALLOCATION)),
        ("Shield faces", "Weapons")),
    "ship": ("Ship", (("Component status", COMPONENTS + (VEHICLE[-1],)),), (
        ("Power", POWER), ("Power distribution", POWER_ALLOCATION),
    ), ("Shield faces", "Weapons", "Countermeasures", "Components")),
    "mining": ("Mining", (("Mining station", readings("vehicle/mining/",
        ("Laser power", "laser-power"), ("Target", "target/name"), ("Charge", "target/charge"),
    )),), (("Mining controls", MINING),), ()),
    "scanning": ("Scan", (("Scanner", readings("vehicle/scanning/",
        ("Focus", "focus-level"), ("Target", "target/name"), ("Progress", "progress"),
    )),), (("Scanning controls", SCANNING),), ()),
    "salvage": ("Salvage", (("Salvage station", readings("vehicle/salvage/",
        ("Target", "target/name"), ("Progress", "progress"), ("Beam power", "beam-power"),
    )),), (("Salvage controls", controls(
        ("Salvage mode", "v_set_salvage_mode"), ("Fracture", "v_salvage_focus_fracture"),
        ("Disintegrate", "v_salvage_focus_disintegrate"), ("Left head", "v_salvage_focus_left"),
        ("Both heads", "v_salvage_focus_all_heads"), ("Right head", "v_salvage_focus_right"),
        ("Narrow beams", "v_salvage_decrease_beam_spacing"), ("Spacing axis", "v_salvage_toggle_beam_spacing_axis"),
        ("Widen beams", "v_salvage_increase_beam_spacing"), ("Gimbal mode", "v_salvage_toggle_gimbal_mode"),
        ("Reset gimbal", "v_salvage_reset_gimbal"), ("Cycle modifier", "v_salvage_cycle_modifiers_focused"),
    )),), ()),
    "ifcs": ("IFCS", (("IFCS settings", IFCS_DIAGNOSTICS),), (), ()),
    "emotes": ("Emotes", (), (), ()),
    "environment": ("Environment", (("Atmosphere and suit", ENVIRONMENT),), (
        ("Suit controls", controls(("Wipe visor", "visor_wipe"), ("Toggle helmet", "toggleEquipHelmet"))),
    ), ()),
    "contract": ("Contract", (("Tracked contract", CONTRACT),), (), ("Objectives",)),
    "debug": ("Data", (*FLIGHT_READINGS, ("Network and shard", NETWORK)), (), ()),
}

