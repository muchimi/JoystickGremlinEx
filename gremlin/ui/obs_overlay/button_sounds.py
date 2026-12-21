"""Per-state click sounds for overlay buttons and cockpit controls."""

import logging
from pathlib import Path

from PySide6 import QtWidgets

from gremlin import shared_state
from gremlin.config import Configuration

COCKPIT_DEFAULTS = {
    "push": "switch20.wav", "momentary": "switch6.wav", "relay": "switch22.wav",
    "navigation": "click2.wav", "release": "click5.wav",
}


def play_sample(sample, key):
    if not isinstance(sample, str) or not sample or Path(sample).name != sample or not sample.lower().endswith(".wav"):
        return
    try:
        from gremlin.sound import Sound, SoundEvent
        from gremlin.util import find_sound

        if filename := find_sound(sample):
            Sound().queueAction(SoundEvent.PlayAction(key=key, sound_file=filename, device="", volume=60))
    except Exception:
        logging.getLogger("system").exception("Could not play overlay sound %s", sample)


def cockpit_sample(config, kind):
    return getattr(config, "star_citizen_click_sounds", {}).get(kind, COCKPIT_DEFAULTS.get(kind, ""))


def default_sample(item, state):
    style = item["style"]
    release = state in ("released", "off")
    if kind := style.get("cockpit_sound"):
        return cockpit_sample(Configuration(), "release" if release else kind)
    if style.get("svg_annunciator") and style.get("gps_indicator") == "annunciator":
        return COCKPIT_DEFAULTS["release" if release else "momentary"]
    return ""


def play_state(item, state):
    style = item["style"]
    if style.get("cockpit_sound") and not Configuration().star_citizen_cockpit_sounds:
        return
    if style.get("svg_annunciator") and style.get("gps_indicator") == "annunciator" and not shared_state.is_running:
        return
    sample = style.get("sound_" + state)
    if sample is None:
        sample = default_sample(item, state)
    if sample:
        play_sample(sample, f"overlay-{item['id']}-{state}")


def button_states(item):
    from .model import annunciator_button_mode

    if item["type"] == "custom_button":
        design = item["style"]["button_design"]
        states = {key: key.title() for key in design["positions"]}
        if design.get("guard"):
            states.update(guard_open="Guard opens", guard_close="Guard closes")
        return states
    if annunciator_button_mode(item) == "toggle":
        return {"on": "Toggle on", "off": "Toggle off"}
    return {"pressed": "Press", "released": "Release"}


def choose_sounds(parent, states, current, defaults):
    dialog = QtWidgets.QDialog(parent)
    dialog.setWindowTitle("Button sounds")
    form = QtWidgets.QFormLayout(dialog)
    form.addRow(QtWidgets.QLabel("Choose a WAV file from the GEX sounds folder for each state."))
    root = Path(shared_state.root_path or Path(__file__).resolve().parents[3])
    samples = sorted((path.name for path in (root / "sounds").glob("*.wav")), key=str.casefold)
    fields = {}
    for state, label in states.items():
        row = QtWidgets.QHBoxLayout()
        combo = fields[state] = QtWidgets.QComboBox()
        combo.addItem(f"Default ({defaults.get(state) or 'Silent'})", None)
        combo.addItem("Silent", "")
        for sample in samples:
            combo.addItem(sample, sample)
        selected = current.get(state)
        if selected is not None:
            if combo.findData(selected) < 0:
                combo.addItem(f"{selected} (missing)", selected)
            combo.setCurrentIndex(combo.findData(selected))
        preview = QtWidgets.QPushButton("Preview")
        preview.clicked.connect(lambda checked=False, box=combo, key=state: play_sample(
            defaults.get(key) if box.currentIndex() == 0 else box.currentData(), "overlay-preview"))
        row.addWidget(combo, 1)
        row.addWidget(preview)
        form.addRow(label, row)
    button = QtWidgets.QDialogButtonBox.StandardButton
    buttons = QtWidgets.QDialogButtonBox(button.Ok | button.Cancel)
    buttons.accepted.connect(dialog.accept)
    buttons.rejected.connect(dialog.reject)
    form.addRow(buttons)
    if dialog.exec():
        return {state: box.currentData() if box.currentIndex() else None for state, box in fields.items()}
