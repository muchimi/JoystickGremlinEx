"""Shared mute controls for the joystick filter and device dialogs."""
import qtawesome as qta
from PySide6 import QtGui, QtWidgets

import dinput
import gremlin.config
import gremlin.shared_state
from gremlin.input_mutes import apply_input_mutes, validated_mutes
from gremlin.types import DeviceType
from gremlin.input_types import InputType
from gremlin.ui.ui_common import Color, QFlowLayout, QUsedPushButton


def can_mute(device):
    return (dinput.DILL.supports_input_mutes and device.device_type == DeviceType.Joystick
            and not device.data.get("streamed_receiver"))


def _controls(device):
    return (
        ("axis", "Axes", [device.axis_sequence_to_input_id(i) for i in range(device.axis_count)]),
        ("button", "Buttons", device.get_button_input_ids()),
        ("hat", "Hats", range(1, device.hat_count + 1)),
    )


def _mute_icon(muted):
    if not muted:
        return QtGui.QIcon()
    return qta.icon("mdi.volume-off", color=Color().blueColor())


def _device_name(name, muted):
    return f"{name} (muted)" if muted else name


class MuteSettings:
    """Stage edits until the parent dialog is accepted."""

    def __init__(self):
        self.profile_settings = getattr(gremlin.shared_state.current_profile, "settings", None)
        self.global_map = validated_mutes(gremlin.config.Configuration().input_mutes)
        self.overrides = dict(self.profile_settings.input_mutes) if self.profile_settings is not None else {}

    def effective(self, device, profile=True):
        key = device.device_id
        if profile and key in self.overrides:
            return self.overrides[key]
        return self.global_map.get(key, ["device"] if device.data.get("default_mute") else [])

    def fully_muted(self, device):
        inputs = self.effective(device)
        if "device" in inputs:
            return True
        if not inputs:
            return False
        controls = {f"{kind}:{index}" for kind, _, ids in _controls(device) for index in ids}
        return bool(controls) and controls.issubset(inputs)

    def save(self):
        config = gremlin.config.Configuration()
        if config.input_mutes != self.global_map:
            config.input_mutes = dict(self.global_map)
        if self.profile_settings is not None:
            self.profile_settings.input_mutes = dict(self.overrides)
        apply_input_mutes()


class MuteEditor(QtWidgets.QWidget):
    def __init__(self, device, settings, update_header=None):
        super().__init__()
        self.update_header = update_header
        self.device = device
        self.settings = settings
        self.key = device.device_id
        layout = QtWidgets.QVBoxLayout(self)
        controls = QtWidgets.QHBoxLayout()
        layout.addLayout(controls)
        self.scope = QtWidgets.QComboBox()
        self.scope.addItem("All profiles")
        if settings.profile_settings is not None:
            self.scope.addItem("This profile")
            self.scope.setCurrentIndex(int(self.key in settings.overrides))
        controls.addWidget(self.scope)
        colors = Color()
        css = colors.cssButtonState() + f"""
            QPushButton:checked, QPushButton:pressed {{
                background-color: {colors.blueColor()};
                border-color: {colors.blueColor()};
                color: {colors.backgroundColor()};
            }}
        """
        self.whole = QtWidgets.QPushButton("Mute entire device")
        self.whole.setCheckable(True)
        self.whole.setAutoDefault(False)
        self.whole.setStyleSheet(css + "QPushButton { max-width: 16777215px; padding: 0 12px; }")
        controls.addWidget(self.whole)
        self.reset = QtWidgets.QPushButton()
        controls.addWidget(self.reset)
        controls.addStretch()
        self.status = QtWidgets.QLabel()
        self.status.setWordWrap(True)
        layout.addWidget(self.status)
        actions = QtWidgets.QHBoxLayout()
        layout.addLayout(actions)
        for text, checked in (("Mute all inputs", True), ("Unmute all inputs", False)):
            button = QtWidgets.QPushButton(text)
            button.setAutoDefault(False)
            button.clicked.connect(lambda _, value=checked: self._all(value))
            actions.addWidget(button)
        actions.addStretch()
        actions.addWidget(QtWidgets.QLabel("Blue = muted"))
        self.inputs = {}
        profile = gremlin.shared_state.current_profile
        input_types = {"axis": InputType.JoystickAxis, "button": InputType.JoystickButton, "hat": InputType.JoystickHat}
        area = QtWidgets.QScrollArea()
        area.setWidgetResizable(True)
        content = QtWidgets.QWidget()
        groups = QtWidgets.QVBoxLayout(content)
        for kind, title, ids in _controls(device):
            if not ids:
                continue
            group = QtWidgets.QGroupBox(title)
            flow = QFlowLayout(group)
            for index in ids:
                label = device.get_axis_name(index, short_name=True) if kind == "axis" else str(index)
                used = bool(profile and profile.isInputMapped(device.device_guid, input_types[kind], index))
                button = QUsedPushButton(label, used=used, checkable=True, size=32)
                button.setStyleSheet(css)
                button.setAutoDefault(False)
                button.setAccessibleName(f"Mute {kind} {index}")
                button.clicked.connect(self._individual)
                self.inputs[f"{kind}:{index}"] = button
                flow.addWidget(button)
            groups.addWidget(group)
        groups.addStretch()
        area.setWidget(content)
        layout.addWidget(area)
        self.scope.currentIndexChanged.connect(self.refresh)
        self.whole.clicked.connect(self._whole)
        self.reset.setAutoDefault(False)
        self.reset.clicked.connect(self._inherit)
        self.refresh()

    def _mapping(self):
        return self.settings.overrides if self.scope.currentIndex() else self.settings.global_map

    def _inherit(self):
        self._mapping().pop(self.key, None)
        self.refresh()

    def _whole(self, checked):
        self._mapping()[self.key] = ["device"] if checked else []
        self.refresh()

    def _all(self, checked):
        self._mapping()[self.key] = list(self.inputs) if checked else []
        self.refresh()

    def _individual(self):
        # Unmuting one control leaves the other controls muted.
        self._mapping()[self.key] = [key for key, button in self.inputs.items() if button.isChecked()]
        self.refresh()

    def refresh(self):
        profile = bool(self.scope.currentIndex())
        inputs = self.settings.effective(self.device, profile)
        whole = "device" in inputs
        self.whole.setChecked(whole)
        for key, button in self.inputs.items():
            button.setChecked(whole or key in inputs)
            action = "Unmute" if button.isChecked() else "Mute"
            button.setToolTip(f"{action} {key.replace(':', ' ')}")
        self.reset.setText("Use global settings" if profile else "Restore automatic")
        self.reset.setEnabled(self.key in self._mapping())
        if profile:
            message = "Profile override. Save the profile to keep it." if self.reset.isEnabled() else "Using global settings. Editing creates a profile override."
        elif self.key in self.settings.overrides:
            message = "This profile has an override. Global changes apply to other profiles."
        elif not self.reset.isEnabled() and self.device.data.get("default_mute"):
            message = "Muted automatically because this controller also reports on another interface."
        else:
            message = "Click an input to toggle muting. Tab visibility is independent."
        self.status.setText(message)
        if self.update_header:
            muted = self.settings.fully_muted(self.device)
            self.update_header(_device_name(self.device.name, muted), _mute_icon(muted))


class MuteButton(QtWidgets.QPushButton):
    def __init__(self, device, settings=None, name_widget=None):
        super().__init__()
        self.name_widget = name_widget
        self.base_name = name_widget.text() if name_widget is not None else device.name
        self.device = device
        self.settings = settings
        self.setAutoDefault(False)
        self.clicked.connect(self._edit)
        self._label(settings or MuteSettings())

    def _label(self, settings):
        inputs = settings.effective(self.device)
        muted = settings.fully_muted(self.device)
        self.setText("Muted…" if muted else f"{len(inputs)} muted…" if inputs else "Mute…")
        self.setIcon(_mute_icon(bool(inputs)))
        if self.name_widget is not None:
            self.name_widget.setText(_device_name(self.base_name, muted))
            if isinstance(self.name_widget, QtWidgets.QTableWidgetItem):
                self.name_widget.setForeground(QtGui.QColor(Color().blueColor()) if muted else QtGui.QBrush())
            else:
                # Clearing the local color restores the list's visibility/disconnection styling.
                self.name_widget.setStyleSheet(f"color: {Color().blueColor()};" if muted else "")
        self.setToolTip(f"Configure muted inputs for {self.device.name}")

    def _edit(self):
        settings = self.settings or MuteSettings()
        # The nested dialog also supports Cancel before the device list is saved.
        saved = dict(settings.global_map), dict(settings.overrides)
        dialog = QtWidgets.QDialog(self)

        def update_header(name, icon):
            dialog.setWindowTitle(f"Input muting - {name}")
            dialog.setWindowIcon(icon)

        dialog.resize(650, 460)
        layout = QtWidgets.QVBoxLayout(dialog)
        layout.addWidget(MuteEditor(self.device, settings, update_header))
        buttons = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.Ok | QtWidgets.QDialogButtonBox.Cancel)
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        layout.addWidget(buttons)
        if dialog.exec():
            if self.settings is None:
                settings.save()
            self._label(settings)
            if isinstance(self.name_widget, QtWidgets.QTableWidgetItem):
                table = self.name_widget.tableWidget()
                table.resizeColumnToContents(self.name_widget.column())
                table.resizeColumnToContents(10)
        else:
            settings.global_map, settings.overrides = saved
        dialog.deleteLater()
