"""Editable game actions for Star Citizen cockpit buttons."""

from lxml import etree
from PySide6 import QtWidgets

from gremlin import base_profile, shared_state
from gremlin.input_item import AbstractAction, AbstractActionWidget
from gremlin.input_types import InputType


def _game():
    profile = shared_state.current_profile
    if profile is not None:
        return next((module for module in profile.plugin_input_modules()
                     if module.name == "Star Citizen" and hasattr(module, "send_game_command")), None)


class CommandWidget(AbstractActionWidget):
    def _create_ui(self):
        self.commands = QtWidgets.QComboBox()
        self.commands.setEditable(True)
        self.commands.setToolTip("Select a game action or enter its Star Citizen action name.")
        self.main_layout.addWidget(self.commands)

    def _populate_ui(self):
        game = _game()
        if game:
            names = set(game.mapping_actions())
            if game.service:
                names.update(game.service.action_names())
            self.commands.addItems(sorted(names))
        self.commands.setCurrentText(self.action_data.command)
        self.commands.currentTextChanged.connect(self._changed)

    def _changed(self, text):
        self.action_data.command = text.strip()
        self.action_modified.emit()


class CommandFunctor(base_profile.AbstractFunctor):
    def process_event(self, event, value, extra_data=None):
        if event.is_pressed and (game := _game()):
            game.send_game_command(self.action_data.command)
        return True


class StarCitizenCommand(AbstractAction):
    name = "Star Citizen Command"
    tag = "map-to-star-citizen"
    hint = "Run an action advertised by the active Star Citizen telemetry service."
    input_types = [InputType.JoystickButton, InputType.Keyboard]
    default_button_activation = (True, False)
    widget = CommandWidget
    functor = CommandFunctor

    def __init__(self, parent, extra_data=None):
        super().__init__(parent, extra_data=extra_data)
        self.command = ""

    def icon(self):
        return "mdi.rocket-launch"

    def requires_virtual_button(self):
        return False

    def _parse_xml(self, node, data=None, extra_data=None):
        self.command = node.get("command", "").strip()

    def _generate_xml(self):
        return etree.Element(self.tag, command=self.command)

    def _is_valid(self):
        return bool(self.command)


version = 1
name = StarCitizenCommand.tag
create = StarCitizenCommand
