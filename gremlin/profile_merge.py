"""Stage profile imports without loading plugins or mutating the active profile."""
import json
import os
import re
from collections import Counter
from copy import deepcopy
from pathlib import Path
from uuid import uuid4

from lxml import etree

from gremlin import device_remap as devices
from gremlin.template_catalog import iter_live_xml

PORTS = ("axis", "button", "hat")
SERVICES = {
    "osc": "osc_enabled", "midi": "midi_enabled", "overlay": "overlay_enabled",
    "streamdeck": "streamdeck_enabled", "maestro": "maestro_enabled",
    "voice": "voice_enabled", "loopback": "loopback_enabled",
    "space-mouse": "space_mouse_enabled", "afcs": "afcs_enabled",
    "simconnect": "simconnect_enabled",
}


def guid(value):
    return devices.guid_key(value) or value


def section(root, name):
    found = root.find(name)
    return found if found is not None else etree.SubElement(root, name)


def identity(node):
    """Use the physical/message identity, independent of the editor-generated GUID."""
    if node.tag == "mode-control":
        return (node.tag, node.get("type"))
    keys = node.findall("input/key")
    if keys:
        return ("key", tuple((k.get("scan-code"), k.get("extended"), k.get("mouse", "False")) for k in keys))
    for fields in (("widget-id",), ("cmd", "cmd_mode", "source_index", "data"),
                   ("port", "data"), ("device-id", "button-id", "page", "kind"),
                   ("key",), ("id",), ("guid",)):
        if fields[0] in node.attrib:
            return (node.tag, *(node.get(k, "") for k in fields))
    return (node.tag, node.get("name"))


def label(node):
    keys = node.findall("input/key")
    name = " + ".join(k.get("description") or k.get("scan-code", "") for k in keys)
    name = name or node.get("title") or " ".join(str(v) for v in identity(node) if v)
    return "  ·  ".join(filter(None, (name, node.get("mapping-description") or node.get("description"))))


def controls(device, kind):
    if kind == "axis":
        return [str(i) for i in device.axis_index_list()]
    return [str(i) for i in range(1, getattr(device, kind + "_count") + 1)]


def plugin_key(path):
    """Use GEX's delivered aliases and the plugin manager's real-path identity."""
    from gremlin.delivered_plugins import application_root, reference_for

    if path and (reference := reference_for(path)):
        path = application_root() / reference
    return os.path.normcase(os.path.realpath(path))


def plugin_name(plugin):
    module = plugin.find("instance/PLUGIN")
    return module.get("name", "").strip().casefold() if module is not None else ""


def upgrade_settings(current, incoming):
    """Keep local values and bindings, fill missing named settings from the source."""
    for attr, value in incoming.attrib.items():
        if attr not in current.attrib:
            current.set(attr, value)
    for child in list(incoming):
        if not isinstance(child.tag, str):
            continue
        match = next((n for n in current.findall(child.tag) if n.get("name") == child.get("name")), None)
        if match is None:
            current.append(child)
        elif child.tag == "trigger" and not match.get("type") and child.get("type"):
            current.replace(match, child)
        elif child.tag in ("PLUGIN", "triggers", "panels", "game-commands"):
            upgrade_settings(match, child)


def read_source(filename):
    from gremlin.profile import ProfileConverter, parse_profile_xml

    tree = parse_profile_xml(str(filename), etree.XMLParser(resolve_entities=False, no_network=True))
    converter = ProfileConverter()
    root = tree.getroot()
    if not 1 <= converter._determine_version(root) <= converter.current_version:
        raise ValueError("Choose a supported Gremlin profile.")
    root = converter.convert_profile(str(filename), tree=tree, persist=False).getroot()
    legacy = root.find("plugins/plugin/instance/PLUGIN[@name='Star Citizen']/bitfocus")
    if legacy is not None:
        legacy.getparent().remove(legacy)
        if root.find("bitfocus") is None:
            root.append(legacy)
    return root


class ProfileMerge:
    """One source snapshot, reusable across selection and review passes."""

    def __init__(self, profile, source, *, inventory=None, layout=None, bridge_enabled=None):
        if bridge_enabled is None:
            from gremlin.config import Configuration

            bridge_enabled = Configuration().maestro_enabled
        self.bridge_enabled = bridge_enabled
        self.bridge_names = {}
        self.profile = profile
        self.target = etree.fromstring(profile.to_xml())
        self.source = source if isinstance(source, etree._Element) else read_source(source)
        if inventory is None:
            from gremlin import joystick_handling as joysticks

            inventory = [*joysticks.all_joystick_devices(), *joysticks.virtual_devices()]
        self.local = {guid(d.device_guid): d for d in inventory if d.connected and not d.disabled}
        if layout is None and not isinstance(source, etree._Element):
            path = Path(source).with_suffix(".json")
            if path.exists():
                layout = json.loads(path.read_text(encoding="utf-8-sig")).get("obs_overlay")
            legacy = path.with_suffix(".overlay.json")
            if legacy.exists():
                exported = json.loads(legacy.read_text(encoding="utf-8-sig"))
                if not layout or float(exported.get("saved_at") or 0) > float(layout.get("saved_at") or 0):
                    layout = exported
        self.layout = deepcopy(layout or {})
        if self.layout and not isinstance(source, etree._Element):
            from gremlin.ui.obs_overlay.package_media import resolve_profile_images

            resolve_profile_images(self.layout.get("pages", []), source)
        if "pages" not in self.layout and ("canvas" in self.layout or "widgets" in self.layout):
            from gremlin.ui.obs_overlay.model import OverlayScene

            self.layout["pages"] = OverlayScene(bind_events=False)._layout_pages(self.layout)
        self.inputs = self.source.xpath("./devices/*/mode/*[container or curve-data or response-curve or response-curve-ex] | ./vjoy-devices/*/mode/*[container]")
        for node in self.source.xpath("./devices/device | ./settings/input-filter/device"):
            name = node.get("name", "").casefold()
            if name.startswith("gex-"):
                for value in (node.get("device-guid"), node.get("device"), node.get("virtual-id")):
                    if value:
                        self.bridge_names[guid(value)] = name
        self.plugins = self.source.findall("plugins/plugin")
        self.singleton = {}
        for plugin in getattr(profile, "plugins", ()):
            for instance in plugin.instances:
                module = instance.plugin_module
                if module is not None:
                    key = plugin_key(plugin.file_name)
                    self.singleton[key] = self.singleton.get(key, False) or module.singleton
        self.pages = self.layout.get("pages", [])
        self.panels = json.loads(self.source.findtext("bitfocus") or "[]")
        self.modes = {m.get("name"): m.get("inherit") for m in self.source.findall("modes/mode")}
        for m in self.source.xpath("./devices/*/mode | ./vjoy-devices/*/mode | ./plugins/plugin/instance/PLUGIN/inputs/mode"):
            self.modes.setdefault(m.get("name"), m.get("inherit"))
        self.mode_names = list(filter(None, self.modes))
        self.vjoy_ids = {guid(g): str(i) for i, g in devices.vjoy_references(self.source, include_filter_guids=True).items() if g}
        self.entries = {"inputs": self.inputs, "modes": self.mode_names, "plugins": self.plugins, "pages": self.pages, "panels": self.panels}

    def preview(self, selected, *, policy="skip", legacy=True, speech=False, choices=None):
        if policy not in ("skip", "append", "replace"):
            raise ValueError("Unknown mapping conflict policy.")
        return MergeResult(self, selected, policy, legacy, speech, choices or {})


class MergeResult:
    """The review dialog and commit use the same staged XML and layout."""

    def __init__(self, job, selected, policy, legacy, speech, choices):
        self.job = job
        self.root = deepcopy(job.target)
        self.counts = Counter()
        self.notes = []
        self.requests = {}
        self.create = {}
        self.conflicts = []
        self.create_names = {}
        self.services = set()
        self.layout = None
        self.choices = choices
        self.policy = policy
        self.legacy = legacy
        self.portable = []
        self.imported_singletons = set()
        self.remaps = {}
        self.added = []
        self.modes = {n.get("name"): n for n in self.root.findall("modes/mode")}
        self.mode_map = {name: choices.get("mode/" + name, name) for name in job.modes if name}
        for i in sorted(selected.get("modes", ())):
            name = job.mode_names[i]
            if not self._mode(name):
                self._skip(f"{name} — excluded mode or invalid inheritance")
        self._pages([job.pages[i] for i in sorted(selected.get("pages", ()))])
        self._panels([job.panels[i] for i in sorted(selected.get("panels", ()))])
        for index in sorted(selected.get("plugins", ())):
            self._plugin(deepcopy(job.plugins[index]))
        for index in sorted(selected.get("inputs", ())):
            self._input(job.inputs[index])
        self._finish(speech)
        if self.conflicts and policy != "skip":
            self.notes.extend(f"{policy.title()} — {title}" for title in self.conflicts)
        for name, n in self.modes.items():
            if not any(m.get("name") == name for m in job.target.findall("modes/mode")):
                parent = n.get("inherit")
                self.notes.append(f"New mode — {name}" + (f" (inherits {parent})" if parent else ""))

    def _choice(self, key, title, options, default):
        _, _, default = self.requests.setdefault(key, (title, options, default))
        value = self.choices.get(key, default)
        return value if value in options else default

    def _skip(self, reason):
        self.counts["Skipped"] += 1
        self.notes.append(reason)

    def _device(self, key, name):
        if key in self.job.local:
            return self.job.local[key]
        options = {"skip": "Skip", "keep": "Add as disconnected"}
        options.update({k: d.name for k, d in self.job.local.items()})
        match = [k for k, d in self.job.local.items() if d.name.casefold() == name.casefold()]
        choice = self._choice(f"device/{key}", f"Missing input device  ·  {name}", options,
                              match[0] if len(match) == 1 else "skip")
        return self.job.local.get(choice, choice)

    def _port(self, device, kind, number, source, direction):
        if kind not in PORTS or device == "keep":
            return number
        valid = controls(device, kind)
        if number in valid:
            return number
        key = f"{direction}/{source}/{guid(device.device_guid)}/{kind}/{number}"
        options = {"skip": "Skip", **{v: f"{kind.title()} {v}" for v in valid}}
        result = self._choice(key, f"{device.name}  ·  Missing {direction} {kind} {number}", options, "skip")
        return None if result == "skip" else result

    def _mode(self, name, visiting=()):
        """Resolve source names once, keeping the destination hierarchy authoritative."""
        destination = self.mode_map.get(name, name)
        if not destination or name in visiting:
            return None
        if destination in self.modes:
            return destination
        if name not in self.job.modes:
            return None
        parent = self.job.modes[name]
        if parent in ("True", "False"):
            parent = None
        if parent:
            parent = self._mode(parent, (*visiting, name))
            if not parent:
                return None
        if destination not in self.modes:
            node = etree.SubElement(section(self.root, "modes"), "mode", name=destination)
            if parent:
                node.set("inherit", parent)
            self.modes[destination] = node
            self.counts["Modes"] += 1
        return destination

    def _reference(self, node, field):
        mapped = self._mode(node.get(field))
        if not mapped:
            return False
        node.set(field, mapped)
        return True

    def _page_modes(self, value):
        if isinstance(value, list):
            return all(self._page_modes(child) for child in value)
        if isinstance(value, dict):
            if name := value.get("mode_name"):
                if not (mapped := self._mode(name)):
                    return False
                value.update(mode_name=mapped, mode_id="")
            return all(self._page_modes(child) for child in value.values())
        return True

    def _state(self, key):
        for root in (self.root, self.job.source):
            for state in root.findall("states/state"):
                if state.get("key") == key:
                    if root is not self.root:
                        section(self.root, "states").append(deepcopy(state))
                        self.counts["States"] += 1
                    return True
        return False

    def _condition(self, node):
        kind = node.get("condition-type")
        if kind == "mode":
            return self._reference(node, "mode")
        if kind == "state":
            return self._state(node.get("key"))
        if kind == "module":
            from gremlin.module_conditions import get_module_condition

            key = node.get("module-condition-id")
            if key and key.startswith("2224bd98-cf82-4beb-9710-"):
                builtin = {"1": "midi_enabled", "2": "osc_enabled", "3": "streamdeck_enabled", "5": "afcs_enabled"}
                if key.endswith("4"):
                    self._web()
                elif key[-1] in builtin:
                    self.services.add(builtin[key[-1]])
            if not key:
                return False
            registration = get_module_condition(key, self.job.profile)
            input_key = node.get("module-input")
            if registration is None:
                self.notes.append(f"Unregistered module condition — {key}")
                if not self.job.plugins and not self.root.findall("plugins/plugin"):
                    return False
                policy = self._choice("condition/" + key, key,
                                      {"skip": "Skip dependent mappings",
                                       "keep": "Keep for registration when plugins load"}, "skip")
                return policy == "keep"
            if input_key and (registration.inputs is None or input_key not in registration.inputs()):
                self.notes.append(f"Missing module input — {registration.name} / {input_key}")
                return False
        if kind == "joystick":
            return self._binding(node, "input", "id")
        return True

    def _binding(self, node, kind_attr, number_attr):
        key = guid(node.get("device-guid"))
        target = self._device(key, node.get("device-name", key or "?"))
        if target in ("skip", "keep"):
            return False
        value = self._port(target, node.get(kind_attr), node.get(number_attr), key, "input")
        if not value:
            return False
        node.set("device-guid", str(target.device_guid))
        if "device-name" in node.attrib:
            node.set("device-name", target.name)
        node.set(number_attr, value)
        return True

    def _output(self, node, attr, kind, number_attr):
        raw = node.get(attr, "1")
        if raw == "-1":
            raw = node.get("vjoy", "1")
        maestro = node.get("device-type", "").casefold() == "maestro"
        local = self.job.local
        targets = {k: d for k, d in local.items() if devices.is_maestro_output(d)}
        match = guid(raw)
        if match in self.job.vjoy_ids:
            raw = self.job.vjoy_ids[match]
        elif match in local and (native_id := devices.native_vjoy_output_id(local[match])):
            raw = str(native_id)
        if not maestro and raw.isdecimal():
            index = int(raw)
            native = {k: d for k, d in local.items() if devices.native_vjoy_output_id(d) == index}
            matches = [k for k, d in targets.items() if devices.maestro_output_id(d) == index]
            match = matches[0] if len(matches) == 1 else next(iter(native), None)

        elif maestro and raw.isdecimal():
            match = next((k for k, d in targets.items() if str(d.virtual_id) == raw), None)
        targets.update({k: d for k, d in local.items() if devices.native_vjoy_output_id(d) is not None})
        key = f"output-device/{'GEX' if maestro else 'vJoy'}/{raw}"
        options = {"skip": "Skip output", **{k: d.name for k, d in targets.items()}}
        from gremlin.maestro import GEX_MAX_DEVICES, is_valid_gex_id

        service_name = self.job.bridge_names.get(guid(raw)) if maestro or not raw.isdecimal() else None
        if service_name:
            match = next((k for k, d in targets.items() if d.name.casefold() == service_name
                          or str(d.data.get("maestro_key", "")).split("/")[-1].casefold() == service_name), None)
        elif raw.isdecimal():
            service_name = f"gex-{int(raw) + int(maestro)}"
        if self.job.bridge_enabled and (match not in targets or devices.native_vjoy_output_id(targets[match]) is not None):
            if not service_name or not re.fullmatch(r"gex-(?:gp-)?[1-9][0-9]*", service_name) or not is_valid_gex_id(service_name):
                taken = {d.name.casefold() for d in targets.values()} | set(self.create_names.values())
                service_name = self.create.get(key) or next((f"gex-{i}" for i in range(1, GEX_MAX_DEVICES + 1)
                                                             if f"gex-{i}" not in taken), None)
            if service_name:
                self.create_names.setdefault(key, service_name)
                options["create"] = f"Create or activate {self.create_names[key]}"
        chosen = self._choice(key, f"{'GEX' if maestro else 'vJoy'} output  ·  {raw}", options,
                              match if match in targets else "skip")
        if chosen == "create":
            self.create[key] = self.create_names[key]
            return False
        if chosen == "skip":
            return False
        device = targets[chosen]
        if number_attr and number_attr in node.attrib:
            value = self._port(device, kind, node.get(number_attr), key, "output")
            if not value:
                return False
            if node.get("input") == node.get(number_attr) and node.tag == "vjoyremap":
                node.set("input", value)
            node.set(number_attr, value)
        if devices.is_maestro_output(device):
            if node.tag == "vjoyremap":
                node.set("device-type", "Maestro")
                node.set("virtual-id", str(device.virtual_id))
                node.attrib.pop("vjoy", None)
            else:
                node.set(attr, str(device.device_guid))
                if node.tag == "vjoy":
                    node.set("device-guid", str(device.device_guid))
                    node.set("vjoy-id", str(device.virtual_id))
            self.services.add("maestro_enabled")
        else:
            number = str(devices.native_vjoy_output_id(device))
            if node.tag == "vjoyremap":
                node.set("device-type", "VJoy")
                node.set("virtual-id", number)
                node.attrib.pop("vjoy", None)
            elif node.tag == "vjoy":
                node.set("vjoy-id", number)
                node.set("device-guid", str(device.device_guid))
            else:
                node.set(attr, number)
        return True

    def _valid(self, node):
        if node.tag in ("switch-mode", "temporary-mode-switch"):
            if not self._reference(node, "name"):
                return False
            if node.get("return-mode") and node.get("return-mode-enabled", "").lower() == "true":
                return self._reference(node, "return-mode")
        if node.tag == "mode" and node.getparent().tag == "cycle-modes":
            return self._reference(node, "name")
        if node.tag == "map_to_state" and node.get("key"):
            if self._state(node.get("key")):
                state = next(s for s in self.root.findall("states/state") if s.get("key") == node.get("key"))
                if state.get("id"):
                    node.set("state-id", state.get("id"))
        if node.tag == "joystick" and node.get("input-type") in PORTS:
            return self._binding(node, "input-type", "input-id")
        if node.tag == "condition":
            if node.get("condition-type") == "vjoy":
                return self._output(node, "vjoy-id", node.get("input"), "id")
            return self._condition(node)
        if node.tag in ("vjoyremap", "remap"):
            kind = next((k for k in PORTS if k in node.attrib), None)
            return self._output(node, "virtual-id" if "virtual-id" in node.attrib else "vjoy", kind, kind)
        if node.tag == "split-axis":
            return all(self._output(node, f"device-{side}-vjoy-id", "axis", f"device-{side}-axis")
                       for side in ("low", "high"))
        if node.tag == "vjoy":
            return self._output(node, "device-guid" if node.get("device-guid") else "vjoy-id",
                                node.get("input-type"), "input-id")
        return True

    def _validate(self, item, title):
        if self.legacy:
            from gremlin.profile import ProfileConverter

            self.counts["Converted actions"] += sum(ProfileConverter.convert_action_nodes(item))
        # Walk once. Conditions guard the entire container, while an unavailable
        # output can be dropped independently from a multi-action set.
        for node in list(iter_live_xml(item)):
            if self._valid(node):
                continue
            ancestor = next(node.iterancestors("container"), None)
            if ancestor is None:
                continue
            parent = node.getparent()
            if node.tag in ("vjoyremap", "remap", "split-axis") and parent.tag == "action-set":
                if len(parent.xpath("./*")) > 1:
                    parent.remove(node)
                    self._skip(f"{title} — unavailable output")
                    continue
            if ancestor.getparent() is not None:
                self._skip(f"{title} — unavailable condition, mode or output")
                ancestor.getparent().remove(ancestor)

    def _input(self, original):
        mode = original.getparent()
        device = mode.getparent()
        kind = device.get("type", "joystick")
        key = guid(device.get("device-guid"))
        item = deepcopy(original)
        title = f"{device.get('name')} / {mode.get('name')} / {label(item)}"
        attrs = dict(device.attrib)
        if kind in ("joystick", "vjoy", "maestro"):
            target = self._device(key, device.get("name", key))
            if target == "skip":
                return self._skip(title)
            if target != "keep":
                value = self._port(target, item.tag, item.get("id"), key, "input")
                if not value:
                    return self._skip(title)
                item.set("id", value)
                key = guid(target.device_guid)
                kind = target.device_type.name.casefold()
                attrs.update({"device-guid": str(target.device_guid), "name": target.name, "type": kind,
                              "virtual": str(target.is_virtual)})
                attrs.pop("vjoy-id", None)
                attrs.pop("virtual-id", None)
                if kind == "maestro":
                    attrs["virtual-id"] = str(target.virtual_id)
        if kind == "overlay":
            old = item.get("widget-id", "")
            for before, after in self.remaps.get("widget", {}).items():
                if old.startswith(before):
                    item.set("widget-id", after + old[len(before):])
                    break
            if not hasattr(self, "widget_ids"):
                from gremlin.ui.obs_overlay import current_scene

                self.widget_ids = {w["id"] for p in current_scene().pages for w in p["widgets"]}
            if not any(item.get("widget-id", "").startswith(w) for w in self.widget_ids):
                return self._skip(title + " — overlay widget not selected")
        dest = next((d for d in self.root.findall("devices/*") if guid(d.get("device-guid")) == key), None)
        source_name = mode.get("name")
        name = self.mode_map.get(source_name, source_name)
        if not name:
            return self._skip(title + " — excluded mode")
        dest_mode = next((m for m in dest.findall("mode") if m.get("name") == name), None) if dest is not None else None
        existing = next((n for n in dest_mode if identity(n) == identity(item)), None) if dest_mode is not None else None
        conflict = existing is not None and bool(existing.xpath("./container | ./curve-data | ./response-curve | ./response-curve-ex"))
        if conflict:
            self.counts["Conflicts"] += 1
            self.conflicts.append(f"{title} → {name} / {label(item)}")
            if self.policy == "skip":
                return self._skip(title + " — already mapped")
        self._validate(item, title)
        if original.find("container") is not None and item.find("container") is None:
            return
        if kind == "state" and item.get("key"):
            self._state(item.get("key"))
        if kind == "voice":
            for voice in self.job.source.findall("voices/voice-input"):
                if voice.get("key") == item.get("key") and not any(
                    v.get("key") == item.get("key") for v in self.root.findall("voices/voice-input")
                ):
                    section(self.root, "voices").append(deepcopy(voice))
        if kind == "loopback":
            for control in self.job.source.findall(f"loopback/{item.tag}"):
                if control.get("id") != item.get("id"):
                    continue
                loop = section(self.root, "loopback")
                if not any(c.get("id") == item.get("id") for c in loop.findall(item.tag)):
                    loop.append(deepcopy(control))
                    attr = f"next-{item.tag}-id"
                    loop.set(attr, str(max(int(loop.get(attr, "1")), int(item.get("id")) + 1)))
        if not self._mode(source_name):
            return self._skip(title + " — invalid mode inheritance")
        if dest is None:
            attrs["guid"] = uuid4().hex
            dest = etree.SubElement(section(self.root, "devices"), "device", attrs)
            self.counts["New devices"] += 1
        if dest_mode is None:
            dest_mode = etree.SubElement(dest, "mode", name=name, guid=uuid4().hex)
            if parent := self.modes[name].get("inherit"):
                dest_mode.set("inherit", parent)
            if mode.get("system"):
                dest_mode.set("system", mode.get("system"))
        if conflict and self.policy == "append":
            for child in list(item.findall("container")):
                existing.append(child)
                self.added.append(child)
            self.counts["Appended"] += 1
        else:
            if existing is not None:
                dest_mode.remove(existing)
                if conflict:
                    self.counts["Replaced"] += 1
            dest_mode.append(item)
            self.added.append(item)
        self.counts["Inputs"] += 1
        if kind in SERVICES:
            self.services.add(SERVICES[kind])
        if kind == "star-citizen":
            self._web()

    def _web(self):
        self.services.update(("overlay_enabled", "overlay_web_services_enabled", "osc_enabled"))

    def _pages(self, pages):
        if not pages:
            return
        from gremlin.ui.obs_overlay import current_scene
        from gremlin.ui.obs_overlay.model import OverlayScene, is_websocket_mode, strip_custom_module_paths

        scene = OverlayScene(bind_events=False)
        current = current_scene()
        scene.from_dict(current.to_dict() if current.belongs_to_profile(self.job.profile)
                        else current.read_profile_layout(self.job.profile))
        data = strip_custom_module_paths(deepcopy(dict(self.job.layout, pages=pages)))
        # Native mappings are selected separately. A portable fallback must
        # never resurrect an excluded or invalid native mapping on reload.
        from gremlin.ui.obs_overlay.widget_outputs import trigger_id

        native = {item.get("widget-id") for item in self.job.inputs if item.tag == "overlay"}
        for page in list(data["pages"]):
            if not self._page_modes(page):
                self._skip(f"{page.get('name')} — unavailable overlay mode")
                data["pages"].remove(page)
                continue
            for widget in page.get("widgets", []):
                if widget.get("id") in native:
                    widget.pop("mapping_xml", None)
                for key in list(widget.get("containers") or {}):
                    if trigger_id(widget, key) in native:
                        del widget["containers"][key]
                for rule in widget.get("ocr_rules", []):
                    if f"{widget['id']}:{rule['id']}" in native:
                        rule.pop("mapping_xml", None)
        if not data["pages"]:
            return
        self.remaps = scene._append_layout(data, restore_mappings=False)
        self.layout = scene.to_dict()
        for page in self.layout["pages"][-len(data["pages"]):]:
            for widget in page["widgets"]:
                for record in [widget, *widget.get("ocr_rules", [])]:
                    self._portable_mapping(record, "mapping_xml", page["name"])
                mappings = widget.get("containers") or {}
                for key in mappings:
                    self._portable_mapping(mappings, key, page["name"])
        self.widget_ids = {w["id"] for p in self.layout["pages"] for w in p["widgets"]}
        self.services.add("overlay_enabled")
        for page in data["pages"]:
            if is_websocket_mode(page.get("canvas")):
                self._web()
                self.counts["Web panels"] += 1
            else:
                self.counts["Overlays"] += 1

    def _portable_mapping(self, record, key, title):
        xml = record.get(key)
        if not xml:
            return
        parser = etree.XMLParser(resolve_entities=False, no_network=True)
        node = etree.fromstring(xml.encode(), parser)
        self._validate(node, title)
        self.added.append(node)
        self.portable.append((record, key, node))

    def _panels(self, panels):
        if not panels:
            return
        from gremlin.bitfocus import manager_available, Page

        if not manager_available():
            self.counts["Skipped"] += len(panels)
            self.notes.append("Bitfocus Companion is unavailable. Install Companion to import its panels.")
            return
        source = self.job.source.find("bitfocus")
        target = section(self.root, "bitfocus")
        current = json.loads(target.text or "[]")
        startup = json.loads(target.get("startup-pages", "{}"))
        saved = json.loads(source.get("startup-pages", "{}"))
        for panel in panels:
            page = Page.read(deepcopy(panel))
            page.validate()
            if any(p.get("identity") == page.identity if page.identity else p.get("name") == page.name for p in current):
                self._skip(f"Bitfocus panel already exists — {page.name}")
                continue
            current.append(panel)
            if any(button.feedback for button in page.buttons.values()):
                self.services.add("osc_enabled")
            if page.group and saved.get(page.group) == page.identity:
                startup.setdefault(page.group, page.identity)
            self.counts["Bitfocus panels"] += 1
        target.text = json.dumps(current)
        target.set("startup-pages", json.dumps(startup))
        if source.get("module") and self.counts["Bitfocus panels"]:
            if not target.get("module"):
                target.set("module", source.get("module"))
            elif source.get("module") != target.get("module"):
                self.notes.append("Kept the current Bitfocus backing module. Check imported callbacks.")

    def _upgrade(self, existing, plugin):
        """Preserve instance identity and apply input conflict rules per mode."""
        current = existing.find("instance")
        incoming = plugin.find("instance")
        target = current.find("PLUGIN")
        source = incoming.find("PLUGIN")
        if target is None or source is None:
            raise ValueError("This plugin has no class configuration to upgrade. Choose Replace or Skip.")
        inputs = section(target, "inputs")
        for mode in source.findall("inputs/mode"):
            name = mode.get("name")
            for entry in list(mode):
                match = next((n for m in inputs.findall("mode") if m.get("name") == name
                              for n in m if n.tag == entry.tag and n.get("name") == entry.get("name")), None)
                if match is not None and match.find("container") is not None:
                    if entry.find("container") is None:
                        continue
                    self.counts["Conflicts"] += 1
                    self.conflicts.append(f"{target.get('name')} / {name} / {entry.get('name')}")
                    if self.policy == "skip":
                        self._skip(f"{target.get('name')} / {name} / {entry.get('name')} — already mapped")
                        continue
                    if self.policy == "append":
                        for container in entry.findall("container"):
                            match.append(container)
                            self.added.append(container)
                        self.counts["Appended"] += 1
                        continue
                    self.counts["Replaced"] += 1
                if match is None:
                    etree.SubElement(inputs, "mode", name=name).append(entry)
                else:
                    match.getparent().replace(match, entry)
                self.added.append(entry)
        source_inputs = source.find("inputs")
        if source_inputs is not None:
            source.remove(source_inputs)
        incoming.set("name", current.get("name", "Default"))
        upgrade_settings(current, incoming)

    def _plugin(self, plugin):
        path = plugin.get("file-name", "")
        if not path or plugin.find("instance") is None:
            return self._skip(f"Empty plugin — {path}")
        parent = section(self.root, "plugins")
        key = plugin_key(path)
        name = plugin_name(plugin)
        matches = [p for p in parent.findall("plugin") if plugin_key(p.get("file-name", "")) == key
                   or (name and plugin_name(p) == name)]
        existing = next((p for p in matches if p.find("instance") is not None), None)
        # Never import Python just to inspect a profile. The live module is
        # authoritative. Older class-plugin XML defaults to GEX's singleton rule.
        declared = [m for p in [plugin, *matches] for m in p.findall("instance/PLUGIN")]
        live = [self.job.singleton[k] for p in [plugin, *matches]
                if (k := plugin_key(p.get("file-name", ""))) in self.job.singleton]
        singleton = any(live) if live else any(m.get("singleton", "True").casefold() != "false" for m in declared)
        operation = "add"
        if singleton:
            identity_key = name or key
            if {key, identity_key} & self.imported_singletons:
                return self._skip(f"Repeated singleton in source — {path}")
            self.imported_singletons.update((key, identity_key))
            for extra in plugin.findall("instance")[1:]:
                self._skip(f"Extra singleton instance — {path} / {extra.get('name')}")
                plugin.remove(extra)
            if existing is not None:
                choices = {"skip": "Skip — keep current instance", "replace": "Replace with imported configuration"}
                if existing.find("instance/PLUGIN") is not None and plugin.find("instance/PLUGIN") is not None:
                    choices["upgrade"] = "Upgrade — keep settings and merge new bindings"
                operation = self._choice("singleton/" + identity_key, name or Path(path).name, choices, "skip")
                if operation == "skip":
                    return self._skip(f"Singleton already present — {path}")
        elif existing is not None:
            names = {n.get("name") for n in existing.findall("instance")}
            for instance in plugin.findall("instance"):
                if instance.get("name") in names:
                    plugin.remove(instance)
                names.add(instance.get("name"))
            if not plugin.findall("instance"):
                return self._skip(f"Plugin already present — {path}")
        if any(p.get("name") == "Star Citizen" for p in plugin.iter("PLUGIN")):
            self._web()
        for mode in plugin.findall(".//inputs/mode"):
            old_name = mode.get("name")
            if not self._reference(mode, "name"):
                self._skip(f"{path} — excluded plugin mode {mode.get('name')}")
                mode.getparent().remove(mode)
                continue
            if old_name != mode.get("name"):
                from gremlin import shared_state

                for button in mode.findall("button"):
                    key = button.get("name", "")
                    if key.startswith("telemetry:") and key.split(":")[1].isdigit():
                        key = ":".join(key.split(":")[:2])
                        button.set("name", key if mode.get("name") == shared_state.master_mode else key + ":" + mode.get("name"))
        for trigger in plugin.findall(".//triggers/trigger"):
            if trigger.get("osc-address"):
                self.services.add("osc_enabled")
            if ((trigger.get("mode") and not self._reference(trigger, "mode"))
                    or (trigger.get("type") in PORTS and not self._binding(trigger, "type", "code"))):
                self._skip(f"{path} — unavailable trigger binding")
                for attr in ("mode", "label", "device-guid", "type", "code", "extended"):
                    trigger.attrib.pop(attr, None)
        for variable in plugin.findall(".//variable"):
            if variable.get("type") == "VirtualInput" and not self._output(
                variable, "vjoy-id", variable.get("input-type"), "input-id"
            ):
                return self._skip(f"{path} — unavailable virtual input")
            if variable.get("type") == "PhysicalInput" and variable.get("input-type") in PORTS:
                if not self._binding(variable, "input-type", "input-id"):
                    return self._skip(f"{path} — unavailable physical input")
        for variable in plugin.findall(".//variable[@type='Mode']"):
            if variable.get("value") not in (None, "", "none") and not self._reference(variable, "value"):
                return self._skip(f"{path} — unavailable plugin mode")
        self._validate(plugin, path)
        if singleton and existing is None:
            for empty in matches:
                parent.remove(empty)
        if operation in ("replace", "upgrade"):
            for other in matches:
                if other is not existing:
                    parent.remove(other)
            if operation == "upgrade":
                for extra in existing.findall("instance")[1:]:
                    existing.remove(extra)
                self._upgrade(existing, plugin)
                self.counts["Upgraded singletons"] += 1
            else:
                old_module = existing.find("instance/PLUGIN")
                new_module = plugin.find("instance/PLUGIN")
                if old_module is not None and new_module is not None and old_module.get("id"):
                    new_module.set("id", old_module.get("id"))
                parent.replace(existing, plugin)
                self.added.append(plugin)
                self.counts["Replaced singletons"] += 1
        elif existing is None:
            parent.append(plugin)
            self.added.append(plugin)
        else:
            for instance in list(plugin.findall("instance")):
                existing.append(instance)
                self.added.append(instance)
        self.counts["Plugins"] += 1
        self.notes.append(f"Load plugin — {path}")

    def _finish(self, speech):
        from gremlin.profile import ProfileConverter
        from gremlin.config import Configuration
        from gremlin.user_plugin import ensure_plugin_instance_id

        for module in self.root.findall("plugins/plugin/instance/PLUGIN"):
            if not devices.guid_key(module.get("id")):
                ensure_plugin_instance_id(module)
                self.notes.append(f"Repaired missing or invalid plugin ID — {module.get('name', 'Unnamed plugin')}")

        # Only regenerate mapping identities, never device or plugin identities.
        ids = {}
        for item in self.added:
            for node in iter_live_xml(item):
                for field in ("action_id", "container_id", "condition_id", "set-guid", "guid"):
                    if field == "guid" and node.tag != "action-set":
                        continue
                    if value := node.get(field):
                        ids.setdefault(value, uuid4().hex)
        for item in self.added:
            for node in iter_live_xml(item):
                for field, value in list(node.attrib.items()):
                    if node.tag == "PLUGIN" and field == "id":
                        continue
                    if value in ids:
                        node.set(field, ids[value])
                if node.tag == "map_to_overlay":
                    self.services.add("overlay_enabled")
                    change = self.remaps.get(node.get("target-kind", "page"), {})
                    for target in node.findall("target"):
                        if target.get("id") in change:
                            target.set("id", change[target.get("id")])
                for service in ("osc", "midi", "simconnect"):
                    if service in str(node.tag).casefold():
                        self.services.add(SERVICES[service])
            if speech:
                nodes = item.xpath(".//*[self::text-to-speech or self::play-sound[@mode='pytts']][not(ancestor::template-snapshot)]")
                if nodes:
                    ProfileConverter.convert_speech_nodes(nodes, Configuration())
                    self.counts["Edge AI voices"] += len(nodes)

        for record, key, node in self.portable:
            record[key] = etree.tostring(node, encoding="unicode") if node.find(".//container") is not None else ""

    def save_copy(self, filename):
        """Publish XML last. Never overwrite either half of an existing profile."""
        if self.create:
            raise ValueError("Resolve pending bridge devices before saving.")
        path = Path(filename)
        sidecar = path.with_suffix(".json")
        if path.suffix.lower() != ".xml" or path.exists() or sidecar.exists():
            raise ValueError("Choose a new .xml filename with no existing XML or JSON file.")
        data = deepcopy(self.job.profile._readConfig(force=True) or {})
        if self.layout is not None:
            data["obs_overlay"] = self.layout
        else:
            from gremlin.ui.obs_overlay import current_scene

            current = current_scene()
            if current.belongs_to_profile(self.job.profile):
                data["obs_overlay"] = current.to_dict()
        from gremlin.ui.obs_overlay.package_media import relativize_profile_images

        relativize_profile_images((data.get("obs_overlay") or {}).get("pages", []), path)
        payload = json.dumps(data, ensure_ascii=False, indent=2).encode()
        xml = etree.tostring(self.root, encoding="utf-8", xml_declaration=True, pretty_print=True)
        created = []
        try:
            for dest, content in ((sidecar, payload), (path, xml)):
                with dest.open("xb") as stream:
                    created.append(dest)
                    stream.write(content)
        except Exception:
            for dest in created:
                dest.unlink(missing_ok=True)
            raise


