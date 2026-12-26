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


"""Selective profile merge dialogs."""
import json
import logging
from pathlib import Path

from PySide6 import QtCore, QtGui
from PySide6 import QtWidgets as W

from gremlin import shared_state
from gremlin.config import Configuration
from gremlin.profile_merge import identity, label
from gremlin.ui import ui_common as ui

syslog = logging.getLogger("system")

Qt = QtCore.Qt
CHECKED = Qt.CheckState.Checked
UNCHECKED = Qt.CheckState.Unchecked


def group(layout, title, *widgets, stretch=0):
    box = ui.QRoundedGroupBox(title)
    for widget in widgets:
        box.layout().addWidget(widget)
    layout.addWidget(box, stretch)
    return box


def buttons(dialog, layout, text, callback=None):
    row = ui.QDataDialogButtonBox(parent=dialog)
    action = ui.QDataPushButton(text, parent=row)
    close = ui.QDataPushButton("Close", parent=row)
    row.addButton(action, W.QDialogButtonBox.ButtonRole.AcceptRole)
    row.addButton(close, W.QDialogButtonBox.ButtonRole.RejectRole)
    action.setDefault(True)
    close.setAutoDefault(False)
    row.accepted.connect(callback or dialog.accept)
    row.rejected.connect(dialog.reject)
    layout.addWidget(row)
    return action


class Choices(ui.QRememberDialog):
    def __init__(self, title, requests, stored, parent):
        super().__init__("profile_merge_" + title, 670, 430, parent)
        self.setWindowTitle(title)
        layout = W.QVBoxLayout(self)
        body = W.QWidget()
        form = W.QFormLayout(body)
        form.setRowWrapPolicy(W.QFormLayout.RowWrapPolicy.WrapLongRows)
        self.rows = {}
        for key, (caption, options, default) in requests.items():
            combo = ui.QDataComboBox(auto_adjust=False)
            for value, name in options.items():
                combo.addItem(name, value)
                combo.setItemData(combo.count() - 1, value, Qt.ItemDataRole.ToolTipRole)
            choice = stored.get(key, default)
            combo.setCurrentIndex(combo.findData(choice if choice in options else default))
            form.addRow(ui.QDataLabel(caption), combo)
            self.rows[key] = combo
        scroll = ui.QScrollableWidget(body)
        group(layout, title, scroll, stretch=1)
        buttons(self, layout, "Continue")

    def values(self):
        return {key: combo.currentData() for key, combo in self.rows.items()}


class Review(ui.QRememberDialog):
    def __init__(self, result, enable, parent):
        super().__init__("profile_merge_review", 620, 490, parent)
        self.setWindowTitle("Review profile merge")
        layout = W.QVBoxLayout(self)
        counts = "\n".join(f"{name}    {count}" for name, count in result.counts.items() if count)
        group(layout, "Merge statistics", ui.QDataLabel(counts or "No changes"))
        if enable:
            names = ", ".join(key.removesuffix("_enabled").replace("_", " ").upper() for key in sorted(enable))
            info = ui.QDataLabel(f"Enable {names} when merging. Some services may require a GEX restart.")
            info.setWordWrap(True)
            group(layout, "Required modules", info)
        notes = ui.QNoWheelPlainTextEdit()
        notes.setReadOnly(True)
        notes.setPlainText("\n".join(result.notes) or "No skipped mappings.")
        group(layout, "Details", notes, stretch=1)
        warning = ui.QDataLabel("Only merge trusted profiles. Plugins and panel scripts can run code when loaded.")
        warning.setWordWrap(True)
        layout.addWidget(warning)
        action = buttons(self, layout, "Merge and save copy…")
        action.setEnabled(any(result.counts[k] for k in ("Inputs", "Plugins", "Overlays", "Web panels", "Bitfocus panels", "Modes")))


class MergeTree(W.QTreeWidget):
    """Use the input list's colors even when Qt paints native tree decorations."""

    def __init__(self, parent):
        super().__init__(parent)
        colors = ui.Color()
        selected = colors.selectColor()
        hover = colors.getHoverColor(selected, 1.05).name()
        selected_text = "#ffffff" if colors.is_dark_theme else "#111111"
        palette = self.palette()
        palette.setColor(QtGui.QPalette.ColorRole.Highlight, QtGui.QColor(selected))
        palette.setColor(QtGui.QPalette.ColorRole.HighlightedText, QtGui.QColor(selected_text))
        palette.setColor(QtGui.QPalette.ColorRole.Accent, QtGui.QColor(selected))
        self.setPalette(palette)
        self.setMouseTracking(True)
        self.setStyleSheet(
            colors.cssCheckbox().replace("QCheckBox::indicator", "QTreeWidget::indicator")
            + f"""
            QTreeWidget {{
                show-decoration-selected: 1;
                outline: none;
                background-color: {colors.backgroundColor()};
                alternate-background-color: {colors.headerBackgroundColor()};
                color: {colors.normalColor()};
                selection-background-color: {selected};
                selection-color: {selected_text};
            }}
            QTreeWidget::item:hover:!selected {{ background: {hover}; color: {selected_text}; }}
            QTreeWidget::branch:selected, QTreeWidget::item:selected,
            QTreeWidget::item:selected:hover {{
                background: {selected};
                color: {selected_text};
                border: none;
            }}
            """
        )


class MergeDialog(ui.QRememberDialog):
    def __init__(self, job, filename, parent=None):
        super().__init__("profile_merge", 740, 625, parent)
        self.job = job
        self.destination = None
        self.settings = QtCore.QSettings("GremlinEx", "ProfileMerge")
        self.prefs = json.loads(self.settings.value("preferences", "{}"))
        self.choices = self.prefs.get("choices", {})
        self.setWindowTitle("Merge Profile")
        layout = W.QVBoxLayout(self)
        self.tree = MergeTree(self)
        self.tree.setHeaderLabels(["Source", "Mode / type"])
        self.tree.header().setSectionResizeMode(0, W.QHeaderView.ResizeMode.Stretch)
        self.tree.setAlternatingRowColors(True)
        self.tree.setUniformRowHeights(True)
        self.selection_keys = {}
        self.leaves = {}
        self.branches = {}
        self.populate()
        group(layout, Path(filename).name, self.tree, stretch=1)
        layout.addWidget(ui.QDataLabel("Required modes and their parents are included automatically. Select additional modes to import them empty."))
        self.legacy = ui.QDataCheckbox("Convert legacy keyboard and vJoy actions")
        self.legacy.setChecked(self.prefs.get("legacy", True))
        self.speech = ui.QDataCheckbox("Convert legacy speech to Edge AI TTS")
        self.speech.setChecked(self.prefs.get("speech", True))
        group(layout, "Conversion", self.legacy, self.speech)
        buttons(self, layout, "Review merge…", self.review)

    def branch(self, key, title, parent=None):
        if key not in self.branches:
            node = W.QTreeWidgetItem(parent if parent is not None else self.tree, [title])
            node.setFlags(node.flags() | Qt.ItemFlag.ItemIsAutoTristate | Qt.ItemFlag.ItemIsUserCheckable)
            node.setCheckState(0, CHECKED)
            node.setExpanded(parent is None)
            self.branches[key] = node
        return self.branches[key]

    def populate(self):
        from gremlin.ui.obs_overlay.model import is_websocket_mode

        headings = {"inputs": "Devices", "modes": "Additional modes", "plugins": "Plugins", "pages": "Overlays and web panels", "panels": "Bitfocus panels"}
        for category, values in self.job.entries.items():
            if not values:
                continue
            root = self.branch(category, headings[category])
            for index, value in enumerate(values):
                parent = root
                if category == "modes":
                    title = shared_state.translateMode(value)
                    inherits = self.job.modes[value]
                    detail = "Inherits " + shared_state.translateMode(inherits) if inherits else "Root"
                elif category == "inputs":
                    mode = value.getparent()
                    device = mode.getparent()
                    parent = self.branch(device.get("device-guid"), device.get("name", device.get("type")), root)
                    title, detail = label(value), shared_state.translateMode(mode.get("name"))
                elif category == "plugins":
                    title = value.findtext("display-name") or Path(value.get("file-name", "")).name
                    names = [p.get("name", "") for p in value.iter("PLUGIN")]
                    detail = ", ".join(dict.fromkeys(names))
                elif category == "pages":
                    title = value.get("name", "Overlay")
                    detail = "Web" if is_websocket_mode(value.get("canvas")) else "Overlay"
                else:
                    title, detail = value.get("name", "Panel"), value.get("group", "")
                leaf = W.QTreeWidgetItem(parent, [title, detail])
                leaf.setToolTip(0, title)
                if category == "inputs":
                    ident = (device.get("device-guid"), mode.get("name"), identity(value))
                elif category == "plugins":
                    ident = value.get("file-name")
                elif category == "modes":
                    ident = value
                else:
                    ident = value.get("id") or value.get("identity") or title
                key = json.dumps([category, ident])
                self.selection_keys[category, index] = key
                default = self.prefs.get(category, category != "modes")
                checked = self.prefs.get("selections", {}).get(key, default)
                leaf.setCheckState(0, CHECKED if checked else UNCHECKED)
                self.leaves[category, index] = leaf

    def review(self):
        try:
            self._review()
        except Exception as exc:
            syslog.exception("Profile merge failed")
            ui.MessageBoxWarning("Merge Profile", str(exc), parent=self)

    def _review(self):
        selected = {key: set() for key in self.job.entries}
        for (key, index), leaf in self.leaves.items():
            if leaf.checkState(0) == CHECKED:
                selected[key].add(index)
        if not any(selected.values()):
            ui.MessageBoxInfo("Merge Profile", "Select at least one item to merge.", parent=self)
            return
        options = {"legacy": self.legacy.isChecked(), "speech": self.speech.isChecked(), "choices": self.choices}
        targets = {m.get("name"): shared_state.translateMode(m.get("name")) for m in self.job.target.findall("modes/mode")}
        modes = {}
        for name, parent in self.job.modes.items():
            if not name:
                continue
            caption = shared_state.translateMode(name)
            if parent:
                caption += f"  (inherits {shared_state.translateMode(parent)})"
            values = {name: ("Use " if name in targets else "Create ") + shared_state.translateMode(name)}
            values.update({k: "Map to " + v for k, v in targets.items() if k != name})
            values[""] = "Skip mode and dependent mappings"
            modes["mode/" + name] = (caption, values, name)
        if modes:
            dialog = Choices("Map modes", modes, self.choices, self)
            if not dialog.exec():
                return
            self.choices.update(dialog.values())
        # Resolve devices first. Port conflicts depend on the selected hardware.
        seen = set()
        provisioned = set()
        result = self.job.preview(selected, **options)
        while True:
            pending = result.requests.keys() - seen
            if pending:
                device_rows = {k for k in pending if k.startswith(("device/", "output-device/"))}
                plugins = {k for k in pending if k.startswith("singleton/")}
                conditions = {k for k in pending if k.startswith("condition/")}
                if plugins:
                    title, keys = "Singleton plugins", plugins
                elif device_rows:
                    title, keys = "Map devices", device_rows
                elif conditions:
                    title, keys = "Unresolved plugin conditions", conditions
                else:
                    title, keys = "Map missing controls", pending
                dialog = Choices(title, {k: result.requests[k] for k in sorted(keys)}, self.choices, self)
                if not dialog.exec():
                    return
                self.choices.update(dialog.values())
                seen.update(keys)
            elif result.create:
                from gremlin.maestro import Maestro
                from gremlin.profile_merge import guid

                attached = Maestro().offerMergeOutputs(result.create.values(), parent=self)
                for key, name in result.create.items():
                    device = attached.get(name)
                    if device is None:
                        self.choices[key] = "skip"
                    else:
                        target = guid(device.device_guid)
                        provisioned.add(name)
                        self.job.local[target] = device
                        self.choices[key] = target
            elif result.counts["Conflicts"] and "policy" not in options:
                count = result.counts["Conflicts"]
                choices = {"skip": "Skip existing mappings", "append": "Append to existing mappings", "replace": "Replace existing mappings"}
                dialog = Choices("Resolve conflicts", {"policy": (f"{count} already mapped", choices, "skip")}, self.prefs, self)
                if not dialog.exec():
                    return
                self.prefs.update(dialog.values())
                options["policy"] = self.prefs["policy"]
            else:
                break
            result = self.job.preview(selected, **options)
        if provisioned:
            result.counts["Bridge devices attached"] = len(provisioned)
            result.notes.append("Attached to bridge — " + ", ".join(sorted(provisioned)))
        config = Configuration()
        enable = {name for name in result.services
                  if not getattr(config, name) or not getattr(config, "startup_" + name, True)}
        if not Review(result, enable, self).exec():
            return
        current = self.job.profile.profile_file
        suggested = Path(current).with_stem(Path(current).stem + " merged") if current else Path(shared_state.data_path) / "Merged.xml"
        path, _ = W.QFileDialog.getSaveFileName(self, "Save merged profile as a new file", str(suggested), "XML profiles (*.xml)")
        if not path:
            return
        if not Path(path).suffix:
            path += ".xml"
        result.save_copy(path)
        for key in sorted(enable):
            setattr(config, key, True)
            startup = "startup_" + key
            prop = getattr(type(config), startup, None)
            if isinstance(prop, property) and prop.fset:
                setattr(config, startup, True)
        if enable & {"osc_enabled", "midi_enabled", "overlay_enabled", "voice_enabled", "afcs_enabled", "streamdeck_enabled"}:
            from gremlin.joystick_handling import registerSpecialDevices

            registerSpecialDevices()
        for key, entries in self.job.entries.items():
            if entries:
                self.prefs[key] = bool(selected[key])
        saved = self.prefs.setdefault("selections", {})
        for (category, index), key in self.selection_keys.items():
            saved[key] = index in selected[category]
        self.prefs.update(legacy=options["legacy"], speech=options["speech"], choices=self.choices)
        self.settings.setValue("preferences", json.dumps(self.prefs))
        self.destination = path
        self.accept()


def merge_profile(profile, parent):
    config = Configuration()
    last_path = config.last_merge_path or shared_state.data_path
    path, _ = W.QFileDialog.getOpenFileName(parent, "Merge Profile", last_path, "XML profiles (*.xml)")
    if not path:
        return None
    try:
        save_path = Path(path).parent if path else last_path
        if save_path:
            config.last_merge_path = str(save_path)
        dialog = MergeDialog(profile.merge_profile(path), path, parent)
        if dialog.exec():
            return dialog.destination
    except Exception as exc:
        logging.getLogger("system").exception("Cannot open merge source")
        ui.MessageBoxWarning("Merge Profile", str(exc), parent=parent)
    return None

