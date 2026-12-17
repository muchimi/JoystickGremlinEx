"""Reusable selector for macro and sequence execution modes."""

from PySide6 import QtCore, QtWidgets

from gremlin.macro import MacroExecutionMode
from gremlin.ui.ui_common import QDataRadioButton, QDataRadioButtonGroup, QInfoBox


class MacroExecutionModeWidget(QtWidgets.QWidget):
    mode_changed = QtCore.Signal(object)

    _options = (
        ("Sequential", MacroExecutionMode.Sequential, "Wait for running {kind}s to finish, then run alone."),
        ("Concurrent", MacroExecutionMode.Concurrent, "Run alongside other concurrent {kind}s."),
        ("Preemptive", MacroExecutionMode.Preemptive,
         "Stop running {kind}s before starting. Preemptive requests are handled in submission order, so a later one can interrupt this {kind}."),
    )

    def __init__(self, mode=MacroExecutionMode.Concurrent, parent=None, *, kind="macro", available_modes=None):
        super().__init__(parent)
        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        options = [(label, value, description.format(kind=kind)) for label, value, description in self._options]
        self._descriptions = {value: f"<b>{label}</b><br>{description}" for label, value, description in options}
        self._selector = QDataRadioButtonGroup(options, value=mode, label="Execution mode", callback=self._mode_changed)
        if available_modes is not None:
            for button in self._selector.findChildren(QDataRadioButton):
                if button.data not in available_modes:
                    button.setEnabled(False)
                    button.setToolTip(f"{button.toolTip()} Unavailable for this container.")
        description = self._descriptions[mode]
        if available_modes is not None and mode not in available_modes:
            description += "<br>This saved mode is unavailable for this container."
        self._info = QInfoBox(description)
        layout.addWidget(self._selector)
        layout.addWidget(self._info)

    def _mode_changed(self, mode):
        self._info.setText(self._descriptions[mode])
        self.mode_changed.emit(mode)
