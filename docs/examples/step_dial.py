"""GEX example. Bind two triggers to move a dial and map its axis and button."""

import json
from threading import Lock
from uuid import UUID, uuid5

from PySide6 import QtWidgets

from gremlin.event_handler import EventListener
from gremlin.input_types import InputType
from gremlin.telemetry import TelemetryArgument, TelemetryCommand
from gremlin.ui.user_plugin_management import AbstractPluginModule, pluginPanelWidget


class DialSettings(pluginPanelWidget):
    def __init__(self):
        super().__init__("Settings")
        form = QtWidgets.QFormLayout()
        self.main_layout.addLayout(form)
        self.steps = QtWidgets.QSpinBox()
        self.steps.setRange(1, 20)
        self.steps.setValue(4)
        form.addRow("Steps from center to end", self.steps)
        edit = QtWidgets.QPushButton("Edit steps…")
        edit.clicked.connect(self._edit_steps)
        form.addRow(edit)

    def _edit_steps(self):
        dialog = QtWidgets.QDialog(self)
        dialog.setWindowTitle("Dial setup")
        layout = QtWidgets.QFormLayout(dialog)
        draft = QtWidgets.QSpinBox()
        draft.setRange(self.steps.minimum(), self.steps.maximum())
        draft.setValue(self.steps.value())
        layout.addRow("Steps from center to end", draft)
        button = QtWidgets.QDialogButtonBox.StandardButton
        buttons = QtWidgets.QDialogButtonBox(button.Ok | button.Cancel)
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        layout.addRow(buttons)
        if dialog.exec() == QtWidgets.QDialog.DialogCode.Accepted:
            self.steps.setValue(draft.value())
        dialog.deleteLater()

    def to_xml(self):
        node = super().to_xml()
        node.set("steps", str(self.steps.value()))
        return node

    def from_xml(self, node, data=None, extra_data=None):
        super().from_xml(node, data, extra_data)
        try:
            steps = int(node.get("steps", "4"))
        except ValueError:
            steps = 4
        self.steps.setValue(max(1, min(20, steps)))


class StepDial(AbstractPluginModule):
    name = "Step Dial"
    description = "Move an axis one step at a time and pulse a button at center."

    def __init__(self, profile=None, *, instance_id=None):
        super().__init__(profile, instance_id=instance_id)
        self.settings = self.registerPanelWidget("Settings", DialSettings())
        choose = QtWidgets.QPushButton("Choose telemetry module…")
        choose.clicked.connect(self._choose_module)
        self.settings.main_layout.addWidget(choose)
        clear = QtWidgets.QPushButton("Clear telemetry module")
        clear.clicked.connect(lambda: self._select_module(None))
        self.settings.main_layout.addWidget(clear)
        self.registerTrigger("Increase", callback=self._step)
        self.registerTrigger("Decrease", callback=self._step)
        self.registerTrigger("Maximize", callback=self._maximize)
        self.registerTrigger("Minimize", callback=self._minimize)
        self.registerInputItem("Dial position", input_type=InputType.JoystickAxis,
                               input_key="position")
        self.registerInputItem("Reached center", input_key="center")
        self.position = 0
        self.limit = 4
        self._lock = Lock()
        self._centers = 0
        self._listener = None
        self.registerInputHandler(self._on_center, input_key="center")
        self.registerWebPanel("Dial monitor", handler=self._get_page)

    def _choose_module(self):
        path, _ = QtWidgets.QFileDialog.getOpenFileName(
            self.settings, "Choose a trusted telemetry module",
            self.telemetry_module_path or "", "Python files (*.py)")
        if path:
            self._select_module(path)

    def _select_module(self, path):
        try:
            self.registerTelemetryModule(path)
        except Exception as error:
            QtWidgets.QMessageBox.warning(self.settings, "Telemetry module", str(error))

    def register_telemetry(self):
        self.readings = self.registerTelemetrySource(
            "step-dial", module_name=self.name, max_age=2.0,
            commands=(TelemetryCommand("position", "Recent dial position",
                                       (TelemetryArgument("Position", "number"),)),))

    def _at_center(self):
        return self.position == 0

    def register_conditions(self):
        condition_id = str(uuid5(UUID(self.id), "dial.at-center"))
        self.registerCondition(condition_id, "Dial at center",
                               callback=self._at_center,
                               description="True when the dial position is zero.")

    def start(self):
        self.limit = self.settings.steps.value()
        self.position = 0
        self._reset_count()
        if self._listener is None:
            self._listener = EventListener()
            self._listener.runtime_mode_changed.connect(self._reset_count)

    def stop(self):
        if self._listener is not None:
            self._listener.runtime_mode_changed.disconnect(self._reset_count)
            self._listener = None
        self.readings.clear()

    def _reset_count(self, mode=None):
        with self._lock:
            self._centers = 0

    def _on_center(self, item, event):
        if event.is_pressed:
            with self._lock:
                self._centers += 1

    def _get_page(self, path):
        if path == "":
            return 200, PAGE, "text/html; charset=utf-8"
        if path == "state":
            with self._lock:
                data = {"centers": self._centers}
            return 200, json.dumps(data).encode(), "application/json"
        return 404, b"Unknown path", "text/plain"

    def _step(self, name):
        delta = 1 if name == "Increase" else -1
        return self._set_position(self.position + delta)

    def _maximize(self, name):
        return self._set_position(self.limit)

    def _minimize(self, name):
        return self._set_position(-self.limit)

    def _set_position(self, requested):
        new = max(-self.limit, min(self.limit, requested))
        if new != self.position:
            self.position = new
            self.setAxisInputValue("position", new / self.limit)
            self.readings.publish_frame({"position": (new / self.limit,)})
            if self._at_center():
                self.triggerInputItem("center")
        return True


PAGE = b"""<!doctype html>
<title>Dial monitor</title>
<h1>Returns to center in this mode</h1>
<output id="count">Waiting...</output>
<script>
async function refresh() {
    const count = document.getElementById("count");
    try {
        const response = await fetch("./state", {cache: "no-store"});
        if (!response.ok) throw Error(response.status);
        count.textContent = (await response.json()).centers;
    } catch {
        count.textContent = "Disconnected";
    }
    setTimeout(refresh, 500);
}
refresh();
</script>"""

plugin_class = StepDial
