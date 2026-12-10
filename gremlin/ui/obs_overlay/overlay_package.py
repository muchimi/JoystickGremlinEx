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


"""Portable overlay layouts, media, and import-time binding resolution."""

from __future__ import annotations

import json
import os
import tempfile
import zipfile
from pathlib import Path

from PySide6 import QtCore, QtWidgets

import gremlin.joystick_handling as joystick
import gremlin.shared_state
from gremlin.input_types import InputType

from .bindings import (
    find_overlay_state,
    iter_overlay_references,
    overlay_device_label,
    overlay_physical_devices,
    overlay_virtual_devices,
)
from .images import overlay_images_dir
from .model import OverlayScene, strip_custom_module_paths
from .package_media import collect_media, install_media, read_media
from gremlin.ui.ui_common import QDataDialogButtonBox

PACKAGE_SUFFIX = ".gexoverlay"
PACKAGE_FILTER = f"Overlay/Web package (*{PACKAGE_SUFFIX})"
_FORMAT = "gremlinex.overlay"
_MANIFEST = "overlay.json"
_MANIFEST_LIMIT = 16 * 1024 * 1024
_INPUT_TYPES = {
    "axis": InputType.JoystickAxis,
    "button": InputType.JoystickButton,
    "hat": InputType.JoystickHat,
}


def _guid(value):
    return str(value or "").strip().strip("{}").casefold()


def _loopback_guid():
    return _guid(gremlin.shared_state.loopback_tab_guid)


def _input_index(binding):
    try:
        return max(0, int(binding.get("input_id") or 0))
    except (TypeError, ValueError):
        return 0


def _device_reference(binding):
    source = binding.get("kind") or binding.get("source") or "physical"
    if source == "virtual":
        source = "vjoy"
    guid = _guid(binding.get("device_guid"))
    if source not in ("physical", "vjoy") or not _input_index(binding):
        return None
    if guid and guid == _loopback_guid():
        return "loopback", guid
    key = guid or (str(binding.get("vjoy_id") or "") if source == "vjoy" else "")
    return (source, key) if key and key != "0" else None


def _input_kind(binding):
    return binding.get("input_type") or "button"


def export_package(scene, path):
    from .overlay_input import sync_overlay_mappings_to_widgets

    sync_overlay_mappings_to_widgets(scene)
    _export_layout(scene, strip_custom_module_paths(scene.to_dict()), path)


def export_gauge_package(scene, item, path):
    import copy

    from .model import default_page, new_widget

    gauge = new_widget("custom_gauge", 0, 0)
    gauge.update(name=item.get("name", ""), w=item["w"], h=item["h"])
    gauge["style"]["gauge"] = copy.deepcopy(item["style"]["gauge"])
    page = default_page(gauge["name"] or "Custom Gauge")
    page["widgets"] = [gauge]
    _export_layout(scene, {"pages": [page], "active_page_id": page["id"]}, path)


def _export_layout(scene, layout, path):
    loopback = joystick.active_loopback()
    if loopback is not None:
        for binding in iter_overlay_references(layout["pages"]):
            ref = _device_reference(binding)
            if ref and ref[0] == "loopback":
                controls = loopback.controls.get(_INPUT_TYPES.get(_input_kind(binding)), {})
                control = controls.get(_input_index(binding))
                if control is not None:
                    binding["package_loopback_name"] = control.name

    destination = Path(path)
    base = Path(scene._path or scene._profile_key).parent if scene._path or scene._profile_key else Path.cwd()
    assets, groups = collect_media(layout, base)
    manifest = json.dumps(
        {"format": _FORMAT, "version": 2, "layout": layout, "media_groups": groups}, ensure_ascii=False
    ).encode("utf-8")
    if len(manifest) > _MANIFEST_LIMIT:
        raise ValueError("The overlay layout exceeds the package size limit.")
    fd, name = tempfile.mkstemp(dir=destination.parent, suffix=".tmp")
    os.close(fd)
    pending = Path(name)
    try:
        with zipfile.ZipFile(pending, "w", compression=zipfile.ZIP_DEFLATED) as archive:
            archive.writestr(_MANIFEST, manifest)
            for member, content in assets.items():
                archive.writestr(member, content)
        pending.replace(destination)
    finally:
        pending.unlink(missing_ok=True)


def read_package(path):
    with zipfile.ZipFile(path) as archive:
        members = archive.infolist()
        if len(members) > 4096 or len({member.filename for member in members}) != len(members):
            raise ValueError("Invalid overlay package contents.")
        manifest_info = archive.getinfo(_MANIFEST)
        if manifest_info.file_size > _MANIFEST_LIMIT:
            raise ValueError("The overlay layout exceeds the package size limit.")
        manifest = json.loads(archive.read(manifest_info))
        if not isinstance(manifest, dict) or manifest.get("format") != _FORMAT or manifest.get("version") not in (1, 2):
            raise ValueError("Unsupported overlay package format.")

        layout = manifest.get("layout")
        if not isinstance(layout, dict) or not isinstance(layout.get("pages"), list) or not layout["pages"]:
            raise ValueError("The package has no overlay pages.")
        assets = read_media(archive, layout, manifest.get("media_groups", {}), extended=manifest["version"] == 2)

    # Validate using the same loader used for profile layouts before offering to install it.
    OverlayScene().from_dict(layout)
    return layout, assets


def _state_references(binding):
    fields = [("appearance_state_id", "appearance_state")]
    if (binding.get("kind") or binding.get("source")) in (None, "state"):
        fields.append(("state_id", "state_name"))
    for id_key, name_key in fields:
        ident = binding.get(id_key)
        name = str(binding.get(name_key) or "").strip()
        if ident or name:
            yield id_key, name_key, ident, name


class PackageImport:
    def __init__(self, layout, assets):
        self.layout = layout
        self.assets = assets
        self.devices = {}
        self.loopback = []
        self.states = {}
        for binding in iter_overlay_references(layout["pages"]):
            ref = _device_reference(binding)
            if ref and ref[0] == "loopback":
                self.loopback.append(binding)
            elif ref:
                self.devices.setdefault(ref, []).append(binding)
            for id_key, name_key, ident, name in _state_references(binding):
                state = find_overlay_state(ident, name)
                if state is not None:
                    binding.update({id_key: str(state.id), name_key: state.key})
                elif name:
                    self.states.setdefault(name.casefold(), []).append((binding, id_key, name_key))

    def _match_loopback(self):
        loopback = joystick.active_loopback()
        missing = 0
        for binding in self.loopback:
            name = binding.pop("package_loopback_name", "")
            controls = loopback.controls.get(_INPUT_TYPES.get(_input_kind(binding)), {}) if loopback else {}
            if name:
                matched = [index for index, control in controls.items() if control.name.casefold() == name.casefold()]
                index = matched[0] if len(matched) == 1 else 0
            else:
                index = _input_index(binding)
            if index and index in controls:
                binding.update(device_guid=str(loopback.device.device_guid), device_name=overlay_device_label(loopback.device), input_id=index)
            else:
                binding["input_id"] = 0
                missing += 1
        return missing

    def resolve_devices(self, choices):
        unbound = self._match_loopback()
        for ref, rows in self.devices.items():
            device = choices.get(ref)
            for binding in rows:
                kind = _input_kind(binding)
                index = _input_index(binding)
                if device is not None and _supports_input(device, kind, index):
                    virtual = joystick.virtual_device_key(device) if ref[0] == "vjoy" else 0
                    binding.update(
                        device_guid=str(device.device_guid),
                        device_name=overlay_device_label(device),
                        vjoy_id=virtual if isinstance(virtual, int) else 0,
                    )
                else:
                    binding.update(device_guid="", device_name="", vjoy_id=0)
                    unbound += 1
        return unbound

    def install(self, scene, choices, create_states, *, replace=False):
        from gremlin.event_handler import EventListener
        from gremlin.ui.state_device import StateData

        if self.assets:
            install_media(self.layout, self.assets, Path(overlay_images_dir(scene)))
        unbound = self.resolve_devices(choices)
        created = []
        for name in create_states:
            state = StateData().register(name, False)
            created.append(state)
            for binding, id_key, name_key in self.states[name]:
                binding.update({id_key: str(state.id), name_key: state.key})
        scene.import_layout(self.layout, replace=replace)
        for state in created:
            EventListener().state_added.emit(state)
        return unbound


def _supports_input(device, kind, index):
    if kind == "axis":
        return index in device.axis_index_list()
    return 0 < index <= getattr(device, f"{kind}_count", 0)


def _suggest_device(ref, rows, devices):
    source, key = ref
    exact = [dev for dev in devices if _guid(dev.device_guid) == key]
    if exact:
        return exact[0]
    if source == "vjoy" and key.isdecimal():
        indexed = [dev for dev in devices if joystick.virtual_device_key(dev) == int(key)]
        if indexed:
            return indexed[0]
    names = {str(row.get("device_name") or "").strip().casefold() for row in rows} - {""}
    named = [dev for dev in devices if overlay_device_label(dev).casefold() in names]
    return named[0] if len(named) == 1 else None


def review_import(parent, plan=None, *, gauge=False):
    dialog = QtWidgets.QDialog(parent)
    dialog.setWindowTitle("Import gauge package" if gauge else "Import Overlay/Web")
    layout = QtWidgets.QVBoxLayout(dialog)
    note = QtWidgets.QLabel(
        "Choose devices for the imported gauge’s needles."
        if gauge else "Import adds pages to this profile by default. Save the profile to keep the imported layout."
    )
    note.setWordWrap(True)
    layout.addWidget(note)
    scroll = QtWidgets.QScrollArea()
    scroll.setWidgetResizable(True)
    fields = QtWidgets.QWidget()
    form = QtWidgets.QFormLayout(fields)
    scroll.setWidget(fields)
    if plan is not None:
        layout.addWidget(scroll)
    replace = None
    if not gauge:
        if plan is not None:
            form.addRow("Pages", QtWidgets.QLabel(str(len(plan.layout["pages"]))))
        replace = QtWidgets.QCheckBox("Replace existing pages")
        replace.setToolTip("Replace the current Overlay/Web layout with the imported layout.")
        layout.addWidget(replace)

    device_bindings = plan.devices if plan is not None else {}
    devices = {"physical": overlay_physical_devices(), "vjoy": overlay_virtual_devices(include_loopback=False)} if device_bindings else {}
    pickers = {}
    for ref, rows in device_bindings.items():
        source, key = ref
        name = next((row["device_name"] for row in rows if row.get("device_name")), key)
        candidates = devices[source]
        suggested = _suggest_device(ref, rows, candidates)
        picker = QtWidgets.QComboBox(fields)
        picker.addItem("Leave unbound", None)
        labels = [overlay_device_label(device) for device in candidates]
        for device, label in zip(candidates, labels):
            if labels.count(label) > 1:
                label = f"{label} ({_guid(device.device_guid)[-8:]})"
            picker.addItem(label, device)
            if device is suggested:
                picker.setCurrentIndex(picker.count() - 1)
        label = QtWidgets.QLabel(f"{name} ({'virtual' if source == 'vjoy' else 'physical'})")
        label.setTextFormat(QtCore.Qt.TextFormat.PlainText)
        form.addRow(label, picker)
        pickers[ref] = picker

    states = {}
    if plan is not None and plan.states:
        form.addRow(QtWidgets.QLabel("Create missing states (initially off)"))
        for name in sorted(plan.states):
            checkbox = QtWidgets.QCheckBox(name, fields)
            checkbox.setEnabled(gremlin.shared_state.current_profile is not None)
            states[name] = checkbox
            form.addRow(checkbox)

    buttons = QDataDialogButtonBox(QtWidgets.QDialogButtonBox.StandardButton.Ok | QtWidgets.QDialogButtonBox.StandardButton.Cancel)
    buttons.button(QtWidgets.QDialogButtonBox.StandardButton.Ok).setText("Import")
    buttons.accepted.connect(dialog.accept)
    buttons.rejected.connect(dialog.reject)
    layout.addWidget(buttons)
    dialog.resize(560, 330 if plan is not None else dialog.sizeHint().height())
    if dialog.exec() != QtWidgets.QDialog.DialogCode.Accepted:
        return None
    return (
        {key: picker.currentData() for key, picker in pickers.items()},
        [name for name, checkbox in states.items() if checkbox.isChecked()],
        replace is not None and replace.isChecked(),
    )
