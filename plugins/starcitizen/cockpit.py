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

"""Star Citizen cockpit served by the profile's Overlay Web Services."""

import json
import logging
import math
from dataclasses import dataclass

from PySide6 import QtCore

from gremlin import shared_state
from gremlin.config import Configuration
from gremlin.input_types import InputType
from gremlin.telemetry import TelemetryHub
from gremlin.ui.obs_overlay import OverlayManager
from gremlin.ui.obs_overlay.bindings import read_axis, virtual_binding_writable, widget_is_enabled, write_axis
from gremlin.ui.obs_overlay.widget_outputs import PRIMARY, mapped_axis_output, owns_widget_output
from gremlin.ui.obs_overlay.overlay_input import (
    emit_overlay_button_event,
    emit_overlay_event,
    find_overlay_input_in_mode,
    overlay_input_has_mappings,
)
from gremlin.version import APPLICATION_VERSION

from . import starcitizen_telemetry as telemetry
from .starcitizen_telemetry.schema import SHIELD_PREFIX, shield_health
from .cockpit_graphics import ART, CockpitGraphics
from .ship_names import ship_name
from .cockpit_layout import (
    ANNUNCIATOR_ICONS,
    CHARTS,
    COLLECTIONS,
    COUPLED_MODE,
    IFCS_PANELS,
    LIMITERS,
    PAGES,
    RELAY_AUDIO_ACTIONS,
    SHIELD_CONTROLS,
    SHIELD_DIRECTIONS,
    SWITCH_GROUPS,
    Control,
)
from .starcitizen_panels import ASSET_DIR, COCKPIT_IDS

syslog = logging.getLogger("system")
COCKPIT_VERSION = "1.12"

MIME = {
    **{f"icons/{name}.svg": (f"icons/{name}.svg", "image/svg+xml") for name in ANNUNCIATOR_ICONS.values()},
    "": ("cockpit.html", "text/html; charset=utf-8"),
    "cockpit-background.jpg": ("cockpit-background.jpg", "image/jpeg"),
    "cockpit.css": ("cockpit.css", "text/css; charset=utf-8"),
    "cockpit.js": ("cockpit.js", "text/javascript; charset=utf-8"),
    "star-citizen.svg": ("star-citizen.svg", "image/svg+xml"),
    "emote-key.svg": ("emote-key.svg", "image/svg+xml"),
}
LEGACY_PATHS = frozenset(command.path for command in telemetry.TELEMETRY_COMMANDS)
EXTRA_CATEGORIES = {"spaceship_power", "spaceship_mining", "spaceship_scanning", "spaceship_radar", "spaceship_salvage"}
PAGE_LINKS = [{"id": page, "label": PAGES[page][0]} for page in COCKPIT_IDS]
INSTRUMENT_PATHS = {
    "vehicle/flight/instruments/" + path for path in ("speed", "altitude", "heading")
} | {
    "game/debug/network/ping-ms", "actor/environment/external-temperature",
    "actor/environment/ambient-radiation-rate", "actor/vitals/pressure",
}
READING_ICONS = {
    "flight-ready": "flight", "gear": "gear", "landed": "down", "vtol": "vertical", "wings": "transform",
    "lights": "light", "main-power": "power", "engines": "engine", "weapons-power": "weapons", "coolers": "coolers",
    "shield-status": "shield", "shields": "shield", "shield-emitters": "shield", "shield-generators": "shield",
    "life-support": "oxygen", "gravity-generators": "down", "quantum-drive": "quantum", "quantum-spool": "quantum",
    "sensors": "radar", "vehicle/doors/open-state": "doors", "vehicle/doors/lock-state": "locks",
    "vehicle/health": "health", "vehicle/shields/level": "shield", "vehicle/flight/instruments/speed": "speed",
    "vehicle/flight/instruments/altitude": "altitude", "vehicle/flight/instruments/heading": "flight",
    "vehicle/flight/instruments/hydrogen-fuel": "fuel", "vehicle/flight/instruments/quantum-fuel": "quantum",
    "vehicle/flight/instruments/boost/engaged": "engine", "vehicle/quantum-travel/state": "quantum",
    "vehicle/flight/instruments/boost/reserves": "speed", "vehicle/flight/instruments/boost/output": "speed",
    "actor/environment/external-temperature": "temperature", "actor/environment/ambient-radiation-rate": "radiation",
    "actor/environment/breathable-atmosphere": "oxygen", "actor/state/helmet-equipped": "helmet",
    "game/debug/network/ping-ms": "network", "game/debug/network/packet-loss-percent": "network",
}
VITAL_ICONS = {"health": "health", "hunger": "food", "oxygen": "oxygen", "thirst": "water", "body-temperature": "temperature"}
STATUS_PATHS = {
    "flight-ready", "gear", "landed", "vtol", "wings", "lights", "main-power", "engines", "weapons-power", "coolers",
    "shield-status", "shields", "shield-emitters", "shield-generators", "life-support", "gravity-generators",
    "sensors", "quantum-drive", "quantum-spool", "vehicle/doors/open-state", "vehicle/doors/lock-state",
    "vehicle/flight/instruments/boost/engaged", "vehicle/quantum-travel/state",
    "actor/environment/breathable-atmosphere", "actor/state/helmet-equipped", "actor/state/helmet-status",
    "vehicle/targeting/target/locked", "turret/light-amplification",
}
RESOURCE_PATHS = {
    "vehicle/health", "vehicle/shields/level", "vehicle/flight/instruments/hydrogen-fuel",
    "vehicle/flight/instruments/quantum-fuel", "vehicle/flight/instruments/boost/reserves",
}
RATIO_PATHS = RESOURCE_PATHS | {
    "vehicle/quantum-travel/spool-ratio", "vehicle/quantum-travel/calibration-ratio",
    "vehicle/flight/instruments/boost/output", "vehicle/scanning/progress", "vehicle/salvage/progress",
}
ACTION_ICONS = {
    "v_flightready": "flight",
    "v_toggle_landing_system": "gear",
    "v_lights": "light",
    "v_light_amplification_toggle": "light",
    "v_power_toggle": "power",
    "v_power_toggle_thrusters": "engine",
    "v_power_toggle_weapons": "weapons",
    "v_toggle_all_doors": "doors",
    "v_toggle_all_doorlocks": "locks",
    "v_power_toggle_shields": "shield",
    "v_atc_request": "atc",
    "v_atc_loading_area_request": "atc",
    "v_toggle_docking_request": "atc",
    "v_toggle_qdrive_engagement": "quantum",
    "v_set_quantum_mode": "quantum",
    "v_open_all_doors": "doors",
    "v_close_all_doors": "doors",
    "v_lock_all_doors": "doors",
    "v_unlock_all_doors": "doors",
    "v_target_hail": "combat",
    "visor_wipe": "visor",
    "toggleEquipHelmet": "helmet",
    "v_vtol_toggle": "vertical",
    "v_transform_cycle": "transform",
    "v_flight_advanced_hud_toggle": "hud",
    "v_invoke_ping": "radar",
    "v_scanning_trigger_scan": "radar",
    "v_master_mode_set_nav": "flight",
    "v_master_mode_set_scm": "combat",
    "v_weapon_gimbals_state_toggle": "gimbal",
    "v_weapon_staggered_fire_toggle": "weapons",
}
GROUP_ICONS = {
    "Flight controls": "flight", "Power": "power", "Power distribution": "power", "Weapons": "weapons",
    "Target selection": "combat", "Turrets": "gimbal",
    "Mining controls": "mining", "Scanning controls": "radar", "Salvage controls": "salvage",
    "Suit controls": "helmet", "Emotes": "emote",
}
STATION_ICONS = {"mining": "mining", "scanning": "radar", "salvage": "salvage", "ifcs": "ifcs"}
SHIELD_ICONS = {"Top": "vertical", "Front": "up", "Bottom": "down", "Port": "left",
                "Balance": "reset", "Starboard": "right", "Aft": "down"}
CONTROL_FEEDBACK = {
    "toggleEquipHelmet": ("actor/state/helmet-equipped", "actor/state/helmet-status"),
    COUPLED_MODE.toggle: ("vehicle/flight/settings/ifcs-coupled/enabled", "vehicle/flight/settings/ifcs-coupled/active"),
    "v_flightready": ("flight-ready",),
    "v_toggle_landing_system": ("gear",),
    "v_vtol_toggle": ("vtol",),
    "v_transform_cycle": ("wings",),
    "v_lights": ("lights",),
    "v_light_amplification_toggle": ("vehicle/flight/settings/flight-light-amplification",),
    "v_power_toggle": ("main-power",),
    "v_power_toggle_thrusters": ("engines",),
    "v_power_toggle_weapons": ("weapons-power",),
    "v_power_toggle_shields": ("shields", "shield-status"),
    "v_toggle_all_doors": ("vehicle/doors/open-state",),
    "v_toggle_all_doorlocks": ("vehicle/doors/lock-state",),
    "v_toggle_qdrive_engagement": ("vehicle/quantum-travel/state",),
    "v_open_all_doors": ("vehicle/doors/open-state",),
    "v_lock_all_doors": ("vehicle/doors/lock-state",),
    "v_weapon_gimbals_state_toggle": ("weapons/settings/gimbals-locked",),
    "v_weapon_staggered_fire_toggle": ("weapons/settings/staggered-fire",),
    "v_weapon_pip_toggle_lead_lag": ("weapons/settings/use-lag-pips",),
}
DEPLOYMENT_CONTROLS = {"v_transform_cycle"}
LAMP_ON = {"on", "active", "powered", "deployed", "landed", "open", "opened", "locked", "engaged", "nominal", "traveling"}
LAMP_OFF = {"off", "inactive", "retracted", "not-landed", "closed", "unlocked", "disengaged", "idle"}
LAMP_TRANSIT = {"deploying", "retracting", "transition", "opening", "closing", "aligning", "cooldown", "spooling"}


def _json(code, data):
    return code, json.dumps(data, allow_nan=False).encode("utf-8"), "application/json; charset=utf-8"


def _field_path(descriptor, path):
    fields = []
    for name in path.split("."):
        if descriptor is None or (field := descriptor.fields_by_name.get(name)) is None:
            return ()
        fields.append(field)
        descriptor = field.message_type if not field.is_repeated else None
    return tuple(fields)


def _scalar_path(descriptor, *paths):
    for path in paths:
        fields = _field_path(descriptor, path)
        if fields and not fields[-1].is_repeated and fields[-1].message_type is None:
            return fields
    return ()


def _read_fields(message, fields):
    for field in fields:
        if field.has_presence and not message.HasField(field.name):
            return None
        message = getattr(message, field.name)
    return message


def _scalar(value, field):
    if value is None or isinstance(value, float) and not math.isfinite(value):
        return None
    if isinstance(value, bytes):
        return None
    if field.enum_type is not None:
        enum = field.enum_type.values_by_number.get(value)
        if enum is not None:
            return enum.name.lower().replace("_", " ")
    return value


def _collection_fields(descriptor, paths, columns):
    for path in paths:
        fields = _field_path(descriptor, path)
        if fields and fields[-1].is_repeated:
            item = fields[-1].message_type
            if item is None:
                return fields, ()
            if item.GetOptions().map_entry:
                continue
            supported = tuple(
                (label, member) for label, *names in columns if (member := _scalar_path(item, *names))
            )
            if supported:
                return fields, supported
    return (), ()


def _collection(title, selected_descriptor, frame, disabled):
    paths, columns = COLLECTIONS[title]
    selected, selected_columns = _collection_fields(selected_descriptor, paths, columns)
    heading = [label for label, _ in selected_columns] or ["Index", "Value"]
    data = {"title": title, "columns": heading, "rows": [], "state": "not-in-schema"}
    if not selected:
        return data
    data["state"] = "not-reported"
    if frame is None:
        return data
    fields, frame_columns = _collection_fields(frame.DESCRIPTOR, paths, columns)
    if not fields:
        data["state"] = "not-in-build"
        return data
    address = "/star-citizen/" + "/".join(field.name.replace("_", "-") for field in fields)
    if address in disabled:
        data["state"] = "disabled"
        return data
    items = _read_fields(frame, fields)
    if items is None or not items:
        return data
    if fields[-1].message_type is None and not selected_columns:
        data["rows"] = [[index, _scalar(value, fields[-1])] for index, value in enumerate(items, 1)]
    elif frame_columns and selected_columns:
        lookup = dict(frame_columns)
        projected = [lookup.get(label) for label in heading]
        data["rows"] = [
            [_scalar(_read_fields(item, member), member[-1]) if member else None for member in projected]
            for item in items
        ]
    if data["rows"]:
        data["state"] = "live"
    return data


def _supports(catalog, revision, path):
    return catalog.supports_reading(path) if catalog is not None else revision == telemetry.BUILTIN_REVISION and path in LEGACY_PATHS


def _reading(row, selection, live, disabled):
    label, *paths = row
    selected = [path for path in paths if _supports(selection.catalog, selection.revision, path)]
    result = {"label": label, "state": "not-in-schema", "value": None, "path": paths[0]}
    if not selected:
        return result
    enabled = [path for path in selected if "/star-citizen/" + path not in disabled]
    if not enabled:
        result["state"] = "disabled"
        return result
    result["state"] = "not-reported"
    if live is None:
        return result
    run_revision = live.revision or telemetry.BUILTIN_REVISION
    compatible = [path for path in enabled if _supports(live.catalog, run_revision, path)]
    if not compatible:
        result["state"] = "not-in-build"
        return result
    for path in compatible:
        args = live.values.get(path)
        if args and args[0] is not None and args[0] != "":
            return {**result, "state": "live", "value": args[0], "path": path}
    return result


def _action_label(action):
    name = action.removeprefix("emote_").removeprefix("v_")
    return name.replace("_", " ").capitalize()


def _action_groups(page, advertised):
    groups = PAGES[page][2]
    if page == "emotes":
        return (("Emotes", tuple(
            Control(_action_label(name), name) for name, details in sorted(advertised.items())
            if details.category == "player_emotes" or name.startswith("emote_")
        )),)
    if page != "ship":
        return groups
    included = {control.action for _, _, panels, _ in PAGES.values() for _, group in panels for control in group}
    for mode in IFCS_PANELS["ifcs"]:
        included.add(mode.toggle)
        if mode.setter:
            included.update((f"{mode.setter}_on", f"{mode.setter}_off"))
    discovered = tuple(
        Control(_action_label(name), name, audio="momentary" if name.startswith("v_ifcs_") else "")
        for name, details in sorted(advertised.items())
        if name not in included and (
            details.category in EXTRA_CATEGORIES
            or (details.category == "spaceship_movement" and name.startswith("v_ifcs_"))
            or (details.category == "spaceship_weapons" and name.startswith("v_weapon_") and "convergence" in name)
        )
    )
    return (*groups, ("Other game actions", discovered)) if discovered else groups


def _control_id(control):
    return control.action or control.widget or control.label


def _lamp(value, status=False):
    if isinstance(value, bool):
        return "on" if value else "off"
    if isinstance(value, str):
        if value in LAMP_ON:
            return "on"
        if value in LAMP_OFF:
            return "off"
        if value in LAMP_TRANSIT:
            return "transit"
        if value in ("minor", "minor-flashing"):
            return "warning"
        if value in ("major", "major-flashing"):
            return "fault"
    return "unknown" if status else None


def _reading_graphics(reading, values):
    path, value = reading["path"], reading["value"]
    flight_setting = path.startswith("vehicle/flight/settings/")
    weapon_setting = path.startswith("weapons/settings/") and not path.endswith("/convergence-distance")
    status = path in STATUS_PATHS or flight_setting or weapon_setting
    reading["lamp"] = _lamp(value, status)
    icon = READING_ICONS.get(path) or ("ifcs" if flight_setting else None)
    if path.startswith("actor/vitals/") and path.endswith("/current"):
        icon = VITAL_ICONS.get(path.split("/")[2])
        maximum = values.get(path.removesuffix("/current") + "/max")
        if type(value) in (int, float) and type(maximum) in (int, float) and maximum > 0:
            reading["fraction"] = max(0, min(1, value / maximum))
            if path != "actor/vitals/body-temperature/current":
                reading["meter"] = "resource"
    if path.startswith(SHIELD_PREFIX) and shield_health(value) is not None:
        reading.update(fraction=value, meter="resource")
        icon = "shield"
    if path in RATIO_PATHS and type(value) in (int, float) and 0 <= value <= 1:
        reading["fraction"] = value
        reading["meter"] = "resource" if path in RESOURCE_PATHS else "progress"
    if path == "game/debug/network/packet-loss-percent" and type(value) in (int, float) and 0 <= value <= 100:
        reading["fraction"] = value / 100
        reading["meter"] = "loss"
    reading["icon"] = icon
    reading["instrument"] = path in INSTRUMENT_PATHS


def _control_icon(page, group, control):
    if group == "Shield allocation":
        return SHIELD_ICONS.get(control.label)
    if control.label.endswith((" +", " −")):
        return "plus" if control.label.endswith(" +") else "minus"
    return ACTION_ICONS.get(control.action) or GROUP_ICONS.get(group) or STATION_ICONS.get(page)


@dataclass(frozen=True)
class Selection:
    revisions: list[str]
    revision: str
    catalog: object
    actions: dict


class StarCitizenCockpit(QtCore.QObject):
    _mapped_press = QtCore.Signal(object, object, str)
    _mapped_axis = QtCore.Signal(str, object, object, float)
    _widget_audio = QtCore.Signal(str)

    def __init__(self, plugin):
        super().__init__()
        self.plugin = plugin
        self.graphics = CockpitGraphics(self)
        self._held = {}
        self._mapped_press.connect(self._dispatch_mapped, QtCore.Qt.ConnectionType.QueuedConnection)
        self._mapped_axis.connect(self._dispatch_axis, QtCore.Qt.ConnectionType.QueuedConnection)
        self._widget_audio.connect(self._play_widget_audio, QtCore.Qt.ConnectionType.QueuedConnection)

    def _selection(self, requested, client, live):
        revisions = telemetry.schema_revisions()
        auto = live.revision if live is not None else getattr(getattr(client, "build", None), "revision", None)
        revision = (auto or self.plugin.mapping_schema) if requested == "auto" else requested
        catalog = telemetry.mapping_catalog(revision) if revision in revisions else None
        actions = telemetry.mapping_actions(revision) if revision in revisions else {}
        if live is not None and live.revision == revision:
            # The detected build may have a different descriptor within this major/minor revision.
            catalog = live.catalog
            if telemetry.schema_supports_actions(revision, catalog) and client.actions_known:
                actions = {
                    name: details for name in client.action_names()
                    if (details := client.action_details(name)) is not None
                }
        return Selection(revisions, revision, catalog, actions)

    def _active(self):
        return (
            self.plugin.profile is not None and self.plugin.profile is shared_state.current_profile
            and shared_state.is_running
        )

    def _mapped_item(self, widget):
        if not widget or not self._active():
            return None
        profile = self.plugin.profile
        mode = shared_state.runtime_mode or shared_state.master_mode
        while mode:
            item = find_overlay_input_in_mode(widget, mode, profile=profile)
            if overlay_input_has_mappings(item):
                return item
            mode = profile.get_parent_mode(mode) if mode != shared_state.master_mode else None
        return None

    def _availability(self, control, selection, client, live):
        advertised = selection.actions.get(control.action)
        if advertised is None and not control.widget:
            return None, "This action is unavailable in the selected schema.", False
        if not self._active():
            return None, "Activate the GremlinEx profile to use this control.", False
        if live is None:
            return None, "Waiting for Star Citizen telemetry.", False
        running = client.action_details(control.action) if advertised else None
        if running is not None:
            return "game", "", advertised.holdable and running.holdable
        if self._mapped_item(control.widget) is not None:
            return "profile", "", False
        if control.widget:
            return None, "No profile mapping in the active mode.", False
        return None, "The running game does not advertise this action.", False

    def _ifcs_mode(self, mode, selection, client, live, disabled):
        path = f"vehicle/flight/settings/ifcs-{mode.path}"
        enabled = f"{path}/enabled"
        active = f"{path}/active"
        reading = _reading((mode.name, enabled, active), selection, live, disabled)
        lamp = _lamp(reading["value"], True)
        control = Control(f"Toggle {mode.name}", mode.toggle, mode.widget, audio="push")
        source, reason, holdable = self._availability(control, selection, client, live)
        if source != "game" and mode.setter and lamp in ("on", "off"):
            turn_on = lamp == "off"
            # The game's decoupling commands act on the inverse of the coupled flight indicator.
            suffix = "on" if turn_on != mode.decoupling else "off"
            setter = Control(f"{'Enable' if turn_on else 'Disable'} {mode.name}", f"{mode.setter}_{suffix}", audio="push")
            setter_source, _, setter_holdable = self._availability(setter, selection, client, live)
            if setter_source:
                control, source, reason, holdable = setter, setter_source, "", setter_holdable
        if source is None and mode.setter and lamp == "unknown" and any(
            f"{mode.setter}_{suffix}" in selection.actions for suffix in ("on", "off")
        ):
            reason = "Waiting for the game to report this IFCS mode."
        return control, {
            "symbol": ANNUNCIATOR_ICONS.get(mode.id),
            "id": mode.id, "label": mode.name, "source": source, "reason": reason,
            "holdable": holdable, "lamp": lamp, "annunciator": True,
            "statusAvailable": reading["state"] != "not-in-schema",
        }

    def _switch_panels(self, page, selection, client, live, disabled, buttons):
        panels = []
        replaced = set()
        for name, group in SWITCH_GROUPS.get(page, ()):
            switches = []
            for switch in group:
                if switch.annunciator or "v_toggle_all_doors" in switch.replaces or (
                    "v_lights" in switch.replaces and buttons["v_lights"]["source"]
                ):
                    button = buttons[switch.replaces[0]]
                    button["annunciator"] = switch.annunciator or bool(switch.feedback)
                    button["gear"] = button["id"] == "v_toggle_landing_system"
                    # Prefer the native toggle or profile mapping. On setter-only
                    # builds the displayed button sends the opposite known position.
                    if not button["source"] and button["lamp"] in ("on", "off"):
                        target = switch.positions[0 if button["lamp"] == "on" else 1]
                        source, reason, _ = self._availability(target, selection, client, live)
                        if source:
                            button.update(command=target.action, source=source, reason=reason)
                    if button["source"]:
                        replaced.update(position.action for position in switch.positions)
                    elif not switch.annunciator:
                        # Legacy profiles can have separate open/close mappings without door telemetry.
                        for target in switch.positions:
                            fallback = buttons.get(target.action)
                            if fallback and fallback["source"]:
                                replaced.add(button["id"])
                    continue
                if not all(control.widget or control.action in selection.actions for control in switch.positions):
                    continue
                positions = []
                for control in switch.positions:
                    source, reason, _ = self._availability(control, selection, client, live)
                    positions.append({"id": _control_id(control), "label": control.label, "source": source, "reason": reason})
                if not all(position["source"] for position in positions) and any(
                    buttons.get(action, {}).get("source") for action in switch.replaces
                ):
                    # Retain an available legacy control if the active schema cannot drive both detents.
                    continue
                lamp = "unknown"
                if switch.feedback:
                    feedback = _reading((switch.name, *switch.feedback), selection, live, disabled)
                    lamp = _lamp(feedback["value"], True)
                switches.append({
                    "name": switch.name, "preset": switch.preset,
                    "position": {"off": "first", "on": "last"}.get(lamp, "middle"),
                    "lamp": lamp,
                    "positions": positions,
                })
                replaced.update(switch.replaces)
                replaced.update(control.action for control in switch.positions)
            if switches:
                panels.append({"title": name, "switches": switches})
        return panels, replaced

    def _shield_display(self, selection, client, live, disabled):
        descriptor = selection.catalog.frame_class.DESCRIPTOR if selection.catalog is not None else None
        data = _collection("Shield faces", descriptor, live.frame if live else None, disabled)
        count = len(data["rows"])
        # 5.0 exposes just vehicle/health. Never use actor health for the second gauge.
        hull_paths = ("vehicle/hull/health", "vehicle/hull/integrity", "vehicle/hull-health", "vehicle/hull-state")
        separate = any(_supports(selection.catalog, selection.revision, path) for path in hull_paths)

        def fraction(*paths):
            value = _reading(("Level", *paths), selection, live, disabled)["value"]
            return value if type(value) in (float, int) and 0 <= value <= 1 else None

        vehicle = fraction("vehicle/health")
        data["hull"] = fraction(*hull_paths) if separate else vehicle
        data["hydrogen"] = fraction("vehicle/flight/instruments/hydrogen-fuel")
        data["quantum"] = fraction("vehicle/flight/instruments/quantum-fuel")
        data["boost"] = fraction("vehicle/flight/instruments/boost/reserves")
        if separate and _supports(selection.catalog, selection.revision, "vehicle/health"):
            data["vehicleHealth"] = vehicle
        data["faces"] = []
        for index, value in data["rows"]:
            label = SHIELD_DIRECTIONS[index - 1] if count in (2, 4, 6) else "Bubble" if count == 1 else f"Face {index}"
            hidden = "/star-citizen/" + SHIELD_PREFIX + label.lower() in disabled
            value = None if hidden else shield_health(value)
            data["rows"][index - 1][1] = value
            face = {"label": label, "value": value}
            if hidden:
                face["reason"] = "Shield reading disabled"
            elif control := SHIELD_CONTROLS.get(label):
                source, reason, _ = self._availability(control, selection, client, live)
                if source and value is not None:
                    face["command"] = f"reinforce:{label}"
                elif reason:
                    face["reason"] = reason
            data["faces"].append(face)
        if count in (2, 4, 6) and all(face["value"] is not None for face in data["faces"]):
            source, _, _ = self._availability(SHIELD_CONTROLS["Balance"], selection, client, live)
            if source:
                data["balance"] = "balance-shields"
        return data

    @staticmethod
    def _connection_status(client, live):
        if client is None:
            return "Game disconnected"
        if live is not None:
            return client.status
        if getattr(client, "connected", False):
            return "Telemetry delayed"
        return f"Game disconnected - {client.status}"

    def _state(self, page, selection, client, live):
        title, telemetry_groups, _, collections = PAGES[page]
        if page in ("mining", "scanning", "salvage") and selection.catalog is not None:
            included = {path for _, rows in telemetry_groups for _, *paths in rows for path in paths}
            extra = tuple(
                (command.label, command.path) for command in selection.catalog.commands
                if command.path not in included and any(
                    part == page or part.startswith(f"{page}-") for part in command.path.split("/")
                )
            )
            if extra:
                telemetry_groups = (*telemetry_groups, (f"{title} telemetry", extra))
        disabled = TelemetryHub().disabled_addresses()
        shields = self._shield_display(selection, client, live, disabled)
        groups = [
            {"title": name, "readings": [_reading(row, selection, live, disabled) for row in rows]}
            for name, rows in telemetry_groups
        ]
        for group in groups:
            if group["title"] == "Defense":
                for face in shields["faces"]:
                    path = SHIELD_PREFIX + face["label"].lower()
                    if path in selection.catalog.shield_paths:
                        group["readings"].append({
                            "label": face["label"] + " shield health", "path": path, "value": face["value"],
                            "state": "disabled" if "/star-citizen/" + path in disabled else
                            "live" if face["value"] is not None else "not-reported",
                        })
        rows = [reading for group in groups for reading in group["readings"]]
        units = telemetry.display_units()
        for key, unit in units.items():
            path = telemetry.INSTRUMENT_ROOT + key
            raw = live.values.get(path, (None,))[0] if live else None
            converted = telemetry.instrument_values(key, raw, unit)
            if key == "speed":
                units[key] = converted["speed_display_units"][0] if raw is not None else (
                    live.values.get("speed_display_units", (unit,))[0] if live else unit
                )
            for reading in rows:
                if reading["path"] == path:
                    reading["unitControl"] = key
                    reading["unit"] = units[key]
                    if reading["state"] == "live":
                        reading["value"] = converted[key + "_display"][0]
        values = {reading["path"]: reading["value"] for reading in rows}
        instruments = self.graphics.instruments(
            (reading["path"], reading["value"]) for reading in rows
            if reading["path"] in INSTRUMENT_PATHS and not reading.get("unitControl")
        )
        for reading in rows:
            _reading_graphics(reading, values)
            if image := instruments.get(reading["path"]):
                reading["image"] = image
        if page == "environment":
            # Gauge limits are used for scaling only. The helmet command carries its own lamp.
            for group in groups:
                group["readings"] = [r for r in group["readings"]
                                     if not r["path"].endswith(("/max", "/min")) and r["label"] != "Helmet equipped"]
        actions = []
        for name, group in _action_groups(page, selection.actions):
            buttons = []
            for control in group:
                source, reason, holdable = self._availability(control, selection, client, live)
                if page == "ifcs" and source is None:
                    continue
                feedback = CONTROL_FEEDBACK.get(control.action, ())
                lamp = _lamp(_reading((control.label, *feedback), selection, live, disabled)["value"], True) if feedback else None
                buttons.append({
                    "id": _control_id(control), "label": control.label, "source": source, "reason": reason,
                    "holdable": holdable, "lamp": lamp, "icon": _control_icon(page, name, control),
                    "annunciator": bool(feedback), "symbol": ANNUNCIATOR_ICONS.get(control.action),
                    "deployment": page == "flight" and control.action in DEPLOYMENT_CONTROLS,
                })
            if buttons or page != "ifcs":
                actions.append({"title": name, "controls": buttons})
        ifcs = [
            self._ifcs_mode(mode, selection, client, live, disabled)[1]
            for mode in IFCS_PANELS.get(page, ())
        ]
        if page == "main":
            next(group for group in actions if group["title"] == "Flight controls")["controls"].extend(ifcs)
        elif modes := [button for button in ifcs if button["statusAvailable"] or button["source"]]:
            actions.insert(1 if page == "combat" else 0, {"title": "IFCS modes", "controls": modes})
        switches, replaced = self._switch_panels(
            page, selection, client, live, disabled,
            {button["id"]: button for group in actions for button in group["controls"]},
        )
        if page == "flight":
            locks = next(button for group in actions for button in group["controls"] if button["id"] == "v_toggle_all_doorlocks")
            replaced.update(("v_lock_all_doors", "v_unlock_all_doors") if locks["source"] else ("v_toggle_all_doorlocks",))
        if replaced:
            actions = [
                {"title": group["title"], "controls": filtered} for group in actions
                if (filtered := [button for button in group["controls"] if button["id"] not in replaced])
            ]
        descriptor = selection.catalog.frame_class.DESCRIPTOR if selection.catalog is not None else None
        charts = [_reading(row, selection, live, disabled) for row in CHARTS] if page == "debug" else []
        if charts:
            images = self.graphics.charts(live, charts, disabled)
            for chart in charts:
                chart["image"] = images.get(chart["label"])
        axes = self._limiter_axes(page, live)
        vehicle = ship_name(
            _reading(("Vehicle class", "vehicle/class"), selection, live, disabled)["value"],
            _reading(("Vehicle", "vehicle/name"), selection, live, disabled)["value"],
            Configuration().star_citizen_ship_names,
        )
        return {
            "title": title, "navigation": PAGE_LINKS, "revisions": selection.revisions,
            "overlayPages": COCKPIT_IDS, "displayUnits": units,
            "vehicle": vehicle, "vehicleImage": self.graphics.ship_display(vehicle),
            "axes": axes,
            "countermeasures": _collection("Countermeasures", descriptor, live.frame if live else None, disabled)
            if page == "combat" else None,
            "gexVersion": APPLICATION_VERSION, "panelVersion": COCKPIT_VERSION,
            "revision": selection.revision, "runningRevision": getattr(live, "revision", None),
            "session": getattr(live, "session", None), "schemaKnown": selection.revision in selection.revisions,
            "status": self._connection_status(client, live),
            "build": client.build_status if client is not None else "",
            "groups": groups, "actions": actions, "switches": switches,
            "collections": [
                shields if name == "Shield faces"
                else _collection(name, descriptor, live.frame if live is not None else None, disabled)
                for name in dict.fromkeys(("Shield faces", *collections))
            ],
            "charts": charts,
        }

    def _limiter_axes(self, page, live):
        axes = []
        for key, (label, widget) in LIMITERS.get(page, {}).items():
            item = self._axis_item(widget) if live else None
            if isinstance(item, dict):
                value = read_axis(item, item["input_id"], bool(item.get("invert")))
            elif item is not None:
                value = mapped_axis_output(item)
                if value is None:
                    value = item.getAxisValue()
            else:
                value = None
            axes.append({"id": key, "label": label, "value": value})
        return axes

    def get(self, path):
        if path in MIME:
            filename, content_type = MIME[path]
            return 200, (ASSET_DIR / filename).read_bytes(), content_type
        if path.startswith("art/") and path.endswith(".png"):
            name = path[4:-4]
            if name in ART:
                if png := self.graphics.art(name):
                    return 200, png, "image/png"
                return _json(503, {"error": "Widget artwork is temporarily unavailable."})
        route = path.split("/")
        if len(route) == 2 and route[0] == "axes" and route[1] in LIMITERS:
            # Faders follow PID movement faster than the full cockpit snapshot.
            client = self.plugin.service
            live = client.cockpit_frame() if client is not None else None
            return _json(200, {"session": getattr(live, "session", None), "axes": self._limiter_axes(route[1], live)})
        if len(route) == 3 and route[0] == "state" and route[1] in PAGES:
            _, page, requested = route
            client = self.plugin.service
            live = client.cockpit_frame() if client is not None else None
            selection = self._selection(requested, client, live)
            if requested == "auto" or requested in selection.revisions:
                return _json(200, self._state(page, selection, client, live))
        return _json(404, {"error": "Cockpit page or schema is unavailable."})

    def _axis_item(self, widget):
        item = self._mapped_item(widget)
        if item is not None:
            return item if item.getOverrideInputType() == InputType.JoystickAxis else None
        # Legacy Flight Operations faders can write directly to a virtual axis.
        # A native output's input binding is feedback only.
        manager = OverlayManager.instance
        if not self._active() or manager is None:
            return None
        fader = manager.scene.widget_by_id(widget)
        if not fader or fader["type"] != "axis_fader" or owns_widget_output(fader, PRIMARY):
            return None
        binding = fader["binding"]
        if (binding.get("source") == "vjoy" and binding.get("input_type") == "axis"
                and widget_is_enabled(fader) and virtual_binding_writable(binding)):
            return binding
        return None

    @QtCore.Slot(str, object, object, float)
    def _dispatch_axis(self, widget, item, session, value):
        client = self.plugin.service
        live = client.cockpit_frame() if client is not None else None
        if live and live.session == session and self._axis_item(widget) is item:
            if isinstance(item, dict):
                write_axis(item, value)
            else:
                emit_overlay_event(item, value)

    def post(self, path, payload):
        if path == "units":
            key = payload.get("instrument")
            if not isinstance(key, str) or key not in telemetry.DISPLAY_UNITS:
                return _json(400, {"error": "Unknown instrument."})
            if self.plugin.service is None:
                return _json(409, {"error": "Telemetry service unavailable."})
            self.plugin.service.set_display_unit(key)
            return _json(200, {"unit": telemetry.display_units()[key]})
        if path not in ("action", "axis"):
            return _json(404, {"error": "Unknown cockpit route."})
        page, requested, action = (payload.get(key) for key in ("page", "schema", "action"))
        hold = payload.get("holdMs", 0)
        if (
            not all(isinstance(value, str) for value in (page, requested, action)) or page not in PAGES
            or type(hold) is not int or not 0 <= hold <= 60_000
        ):
            return _json(400, {"error": "Invalid control request."})
        client = self.plugin.service
        live = client.cockpit_frame() if client is not None else None
        selection = self._selection(requested, client, live)
        if selection.revision not in selection.revisions:
            return _json(409, {"error": "Import a compatible telemetry schema first."})
        if path == "axis":
            axis = LIMITERS.get(page, {}).get(action)
            if axis is None:
                return _json(404, {"error": "Unknown limiter for this page."})
            value = payload.get("value")
            if type(value) not in (int, float) or not -1 <= value <= 1 or hold:
                return _json(400, {"error": "Invalid limiter value."})
            if live is None or payload.get("session") != live.session:
                return _json(409, {"error": "The telemetry connection changed."})
            item = self._axis_item(axis[1])
            if item is None:
                return _json(409, {"error": "No limiter axis mapping in the active profile mode."})
            self._mapped_axis.emit(axis[1], item, live.session, float(value))
            return _json(202, {"value": value})
        controls = [control for _, group in _action_groups(page, selection.actions) for control in group]
        controls.extend(
            control for _, group in SWITCH_GROUPS.get(page, ()) for switch in group for control in switch.positions
        )
        mode = next((mode for mode in IFCS_PANELS.get(page, ()) if mode.id == action), None)
        control = next((control for control in controls if _control_id(control) == action), None)
        if action == "balance-shields":
            display = self._shield_display(selection, client, live, TelemetryHub().disabled_addresses())
            if display.get("balance") != action:
                return _json(409, {"error": "Shield balancing is no longer available."})
            control = SHIELD_CONTROLS["Balance"]
        elif action.startswith("reinforce:"):
            display = self._shield_display(selection, client, live, TelemetryHub().disabled_addresses())
            if not any(face.get("command") == action for face in display["faces"]):
                return _json(409, {"error": "That shield face is no longer available."})
            control = SHIELD_CONTROLS[action.removeprefix("reinforce:")]
        if mode is None and control is None:
            return _json(404, {"error": "The requested control is unavailable on this page."})
        if live is None or payload.get("session") != live.session:
            return _json(409, {"error": "The telemetry connection changed. Try again after the page refreshes."})
        if mode is not None:
            control, button = self._ifcs_mode(mode, selection, client, live, TelemetryHub().disabled_addresses())
            source, reason, holdable = button["source"], button["reason"], button["holdable"]
        else:
            source, reason, holdable = self._availability(control, selection, client, live)
        if source is None:
            return _json(409, {"error": reason})
        if hold and not holdable:
            return _json(400, {"error": "This control does not support a timed hold."})
        audio = "relay" if control.action in RELAY_AUDIO_ACTIONS else control.audio or "push"
        if source == "game":
            if not client.trigger(control.action, hold, expected_session=live.session):
                return _json(409, {"error": "The game action could not be queued."})
            self._widget_audio.emit(audio)
        else:
            self._mapped_press.emit(control.widget, live.session, audio)
        label = f"Reinforce {control.label.lower()} shield" if action.startswith("reinforce:") else control.label
        return _json(202, {"source": source, "message": f"{label} queued."})

    @QtCore.Slot(str)
    def _play_widget_audio(self, binding):
        from gremlin.ui.obs_overlay.button_sounds import cockpit_sample, play_sample

        config = Configuration()
        if config.star_citizen_cockpit_sounds:
            play_sample(cockpit_sample(config, binding), f"sc-cockpit-{binding}")

    @QtCore.Slot(object, object, str)
    def _dispatch_mapped(self, widget, session, audio):
        client = self.plugin.service
        live = client.cockpit_frame() if client is not None else None
        if live is None or live.session != session or widget in self._held:
            return
        item = self._mapped_item(widget)
        if item is None:
            return
        press = (item,)
        self._held[widget] = press
        emitted = emit_overlay_button_event(item, True)
        QtCore.QTimer.singleShot(120, self, lambda: self._release_mapped(widget, press))
        if emitted and audio:
            self._play_widget_audio(audio)

    def _release_mapped(self, widget, expected_press=None):
        press = self._held.get(widget)
        if press is not None and (expected_press is None or press is expected_press):
            del self._held[widget]
            emit_overlay_button_event(press[0], False)

    def release(self):
        for widget in tuple(self._held):
            self._release_mapped(widget)

