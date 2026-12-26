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


import importlib
import inspect
import logging
import os
import random
import string
import sys
from collections import deque
from hashlib import sha256
from pathlib import Path
from types import ModuleType

from psygnal import Signal
from PySide6 import QtCore, QtGui, QtWidgets

import dinput
import gremlin.config
import gremlin.event_handler
import gremlin.types
import gremlin.ui.ui_common
from gremlin import error, joystick_handling, profile, shared_state
from gremlin.input_types import InputType
from gremlin.osc_triggers import OSC_TRIGGER_PULSE_MS, normalize_trigger_address
from gremlin.ui.ui_common import (
    InputListenerWidget,
    ModeWidget,
    QDataCheckbox,
    QDataComboBox,
    QDataPushButton,
    QDoubleClickSpinBox,
    QFloatSpinBox,
    QLabel,
    QLineEdit,
    VJoySelector,
)
from gremlin.util import InvokeUiMethod, get_guid, resource_path

syslog = logging.getLogger("system")


_osc_triggers = {}


def plugin_instance_id(value, fallback=None):
    """Resolve the UUID namespace before a plugin derives device and input IDs."""
    from gremlin.device_remap import guid_key

    return guid_key(value) or fallback or get_guid()


def ensure_plugin_instance_id(node, fallback=None):
    """Keep the constructor, XML hydration and subsequent saves on the same ID."""
    saved = node.get("id")
    instance_id = plugin_instance_id(saved, fallback)
    if saved != instance_id:
        node.set("id", instance_id)
    return instance_id


def send_osc_trigger(address: str, duration_ms: int = OSC_TRIGGER_PULSE_MS) -> None:
    """Send integer 1 then 0 to a local GEX OSC input address.

    The pulse uses a Qt timer and can be requested from a worker thread.
    A blank address or disabled OSC suppresses the trigger. Invalid addresses
    and durations raise ValueError.
    """
    address = normalize_trigger_address(address)
    if not address:
        return
    if type(duration_ms) is not int or not 1 <= duration_ms <= 2**31 - 1:
        raise ValueError("OSC trigger duration must be a positive integer in milliseconds")

    if QtCore.QCoreApplication.instance() is None:
        return
    InvokeUiMethod(_queue_osc_trigger, address, duration_ms, shared_state.current_profile, shared_state.is_running)


def _osc_trigger_context_matches(profile, running):
    return profile is shared_state.current_profile and running == shared_state.is_running


def _queue_osc_trigger(address, duration_ms, profile, running):
    if not _osc_trigger_context_matches(profile, running) or not gremlin.config.Configuration().startup_osc_enabled:
        return
    trigger = _osc_triggers.get(address)
    if trigger is None:
        trigger = _osc_triggers[address] = _OscTriggerQueue(address)
    trigger.enqueue(duration_ms, profile, running)


class _OscTriggerQueue:
    def __init__(self, address):
        self._address = address
        self._pending = deque()
        self._pressed = False
        self._timer = QtCore.QTimer()
        self._timer.setSingleShot(True)
        self._timer.setTimerType(QtCore.Qt.TimerType.PreciseTimer)
        self._timer.timeout.connect(self._advance)

    def enqueue(self, duration_ms, profile, running):
        self._pending.append((duration_ms, profile, running))
        if not self._timer.isActive():
            self._advance()

    def _advance(self):
        if self._pressed:
            self._pressed = False
            # Leave a low interval so a queued pulse has a separate press edge.
            self._timer.start()
            self._emit(0)
            return

        while self._pending:
            duration_ms, profile, running = self._pending.popleft()
            if _osc_trigger_context_matches(profile, running) and gremlin.config.Configuration().startup_osc_enabled:
                from gremlin.ui.osc_device import OscInterface

                OscInterface()  # Connect the OSC receiver to GEX's loopback signal.
                self._pressed = True
                self._timer.start(duration_ms)
                self._emit(1)
                return

        del _osc_triggers[self._address]
        self._timer.deleteLater()

    def _emit(self, value):
        from gremlin.ui.osc_device import OscMessageBuilder

        message = OscMessageBuilder(self._address)
        message.add_arg(value)
        gremlin.event_handler.EventListener().osc_loopback.emit(message.build())


# Avoid re-executing user plugins on every Plugins-tab rebuild (profile load).
# Keyed by absolute path; invalidated when mtime/size change.
_plugin_definition_cache: dict[
    str, tuple[int, int, str | None, tuple, type | None, str | None, str | None]
] = {}


def load_module(module_name, file_path, *, identifier=None):
    spec = importlib.util.spec_from_file_location(module_name, file_path)
    module = importlib.util.module_from_spec(spec)
    if identifier is not None:
        module.__gremlin_identifier = identifier
    sys.modules[module_name] = module
    try:
        spec.loader.exec_module(module)
    except BaseException:
        sys.modules.pop(module_name, None)
        raise
    if identifier is not None:
        sys.modules.pop(module_name, None)
    return module


def load_plugin_module(filename, *, instance_name=None):
    """Execute a plugin entry point with a package for its sibling modules."""
    folder = os.path.dirname(os.path.abspath(filename))
    folder_digest = sha256(os.fsencode(os.path.normcase(folder))).hexdigest()
    package_name = f"user_plugins_{folder_digest}"
    if package_name not in sys.modules:
        init_path = os.path.join(folder, "__init__.py")
        if os.path.isfile(init_path):
            load_module(package_name, init_path)
        else:
            package = ModuleType(package_name)
            package.__package__ = package_name
            package.__path__ = [folder]
            sys.modules[package_name] = package

    entry_name = "".join(random.choices(string.ascii_lowercase, k=16))
    identifier = (filename, instance_name) if instance_name is not None else None
    return load_module(f"{package_name}.{entry_name}", filename, identifier=identifier)


def resolve_plugin_path(filename):
    """Find the new location of plugins moved out of the old checkout folders."""
    if not filename:
        return filename
    from gremlin import delivered_plugins

    if reference := delivered_plugins.reference_for(filename):
        return str(delivered_plugins.application_root() / reference)

    path = Path(filename)
    suffix = tuple(part.casefold() for part in path.parts[-3:])
    old_synced_hauling = suffix == ("sc", "hauling", "plugin.py")
    if path.is_file() and not old_synced_hauling:
        return filename
    if suffix in (("tools", "star_citizen_hauling", "plugin.py"), ("sc", "hauling", "plugin.py")):
        relative = Path("star_citizen_hauling", "plugin.py")
        source_folder = "local_plugins"
    else:
        return filename

    try:
        plugins = Path(gremlin.config.Configuration().plugins_path())
        installed = plugins / relative
        if old_synced_hauling and path.is_file():
            previous_default = plugins.parent / "sc" / "hauling" / "plugin.py"
            if path.resolve() != previous_default.resolve():
                return filename
        if installed.is_file():
            return str(installed)
        if old_synced_hauling and path.is_file():
            return filename
    except OSError:
        syslog.warning("Could not access the profile plugins folder", exc_info=True)
        if path.is_file():
            return filename
    source = Path(resource_path(source_folder)) / relative
    return str(source) if source.is_file() else filename


def get_variable_definitions(fname):
    """Return the configurable variables declared by the plugin at fname."""
    return _plugin_definition(fname)[1]


def get_plugin_name(fname):
    """Return the display name from the plugin's optional name() method."""
    return _plugin_definition(fname)[0] or os.fspath(fname)


def get_plugin_version(fname):
    """Return the version from version() or the plugin class's version attribute."""
    return _plugin_definition(fname)[3] or "0.0.0"


def get_plugin_class(fname):
    """Return the optional AbstractPluginModule subclass exported by the file."""
    return _plugin_definition(fname)[2]


def get_plugin_description(fname):
    """Return the description from the plugin's optional description() method."""
    return _plugin_definition(fname)[4] or ""


def _plugin_definition(fname):
    if not os.path.isfile(fname):
        return None, (), None, None, None

    cache_key = os.path.normcase(os.path.abspath(fname))
    try:
        stat = os.stat(fname)
        cached = _plugin_definition_cache.get(cache_key)
        if cached and cached[0] == stat.st_mtime_ns and cached[1] == stat.st_size:
            return cached[2:]
    except OSError:
        stat = None

    module = load_plugin_module(fname)

    variables = {}
    for value in module.__dict__.values():
        if isinstance(value, AbstractVariable):
            if value.label in variables:
                syslog.error(f"Plugin: Duplicate label {value.label} present in {fname}")
            variables[value.label] = value
    from gremlin.ui.user_plugin_management import AbstractPluginModule

    plugin_class = getattr(module, "plugin_class", None)
    if plugin_class is None:
        classes = {
            value for value in vars(module).values()
            if isinstance(value, type) and issubclass(value, AbstractPluginModule)
            and value.__module__ == module.__name__
        }
        if len(classes) == 1:
            plugin_class = classes.pop()
        elif classes:
            syslog.error("Export plugin_class to select a plugin from %s", fname)
    elif not isinstance(plugin_class, type) or not issubclass(plugin_class, AbstractPluginModule) or plugin_class is AbstractPluginModule:
        syslog.error("Invalid plugin_class export in %s", fname)
        plugin_class = None

    plugin_name = plugin_class.name if plugin_class else None
    name_method = getattr(module, "name", None)
    if callable(name_method):
        try:
            name = name_method()
            if isinstance(name, str):
                plugin_name = name.strip() or None
        except Exception:
            syslog.exception("Plugin display name could not be read from %s", fname)

    plugin_version = plugin_class.version if plugin_class else None
    if plugin_version == AbstractPluginModule.version:
        plugin_version = None
    plugin_description = plugin_class.description if plugin_class else None
    plugin_version = _plugin_metadata(module, "version", plugin_version, fname)
    plugin_description = _plugin_metadata(module, "description", plugin_description, fname)

    result = plugin_name, tuple(variables.values()), plugin_class, plugin_version, plugin_description
    if stat is not None:
        _plugin_definition_cache[cache_key] = (stat.st_mtime_ns, stat.st_size, *result)
    return result


def _plugin_metadata(module, attribute, fallback, fname):
    method = getattr(module, attribute, None)
    if callable(method):
        try:
            value = method()
            if isinstance(value, str) and value.strip():
                return value.strip()
        except Exception:
            syslog.exception("Plugin %s could not be read from %s", attribute, fname)
    return fallback.strip() if isinstance(fallback, str) else None


def clamp_value(value, min_val, max_val):
    """Returns the value clamped to the provided range.

    Parameters
    ----------
    value : Number
        the input value
    min_val : Number
        minimum value
    max_val : Number
        maximum value

    Returns
    -------
    Number
        The input value clamped to the provided range
    """
    if min_val > max_val:
        min_val, max_val = max_val, min_val
    return min(max_val, max(min_val, value))


class VariableRegistry:
    """Stores variables of plugin instances."""

    def __init__(self):
        """Creates a new registry instance."""
        self._registry = {}

    def clear(self):
        """Removes all entries in the registry."""
        self._registry = {}

    def set(self, module, name, key, value):
        """Sets the value of a plugin instance variable.

        Parameters
        ----------
        module : str
            Name of the plugin
        name : str
            Name associated with the plugin instance
        key : str
            Variable name
        value : any
            Value of the associated key
        """
        self._get_instance(module, name)[key] = value

    def get(self, module, name, key):
        """Returns the value of a plugin instance variable.

        Parameters
        ----------
        module : str
            Name of the plugin
        name : str
            Name associated with the plugin instance
        key : str
            Variable name

        Returns
        -------
        any
            Value of the associated variable
        """
        return self._get_instance(module, name).get(key, None)

    def _get_instance(self, module, name):
        """Returns all values associated with a particular plugin instance.

        Parameters
        ----------
        module : str
            Name of the plugin
        name : str
            Name associated with the plugin instance

        Returns
        -------
        dict
            List of variable and values associated with the plugin instance
        """
        if module not in self._registry:
            self._registry[module] = {}
        if name not in self._registry[module]:
            self._registry[module][name] = {}

        return self._registry[module][name]


# Global registry for custom module variable values
variable_registry = VariableRegistry()


# Lookup for variable value casting
_cast_variable = {
    gremlin.types.PluginVariableType.Int: int,
    gremlin.types.PluginVariableType.Float: float,
    gremlin.types.PluginVariableType.String: str,
}


def _init_numerical(var, default_value, min_value, max_value):
    """Initialize a numerical variable with the given parameters.

    Parameters
    ----------
    var : AbstractVariable
        Instance that is to be initialized
    default_value : numerical
        Default value for the variable
    min_value : numerical
        Minimum value the variable can take on
    max_value : numerical
        Maximum value the variable can take on
    """
    if not isinstance(var.value, type(default_value)):
        var.value = default_value
    if not isinstance(var.min_value, type(max_value)):
        var.min_value = min_value
    if not isinstance(var.max_value, type(max_value)):
        var.max_value = max_value


def _field_layout(label, description, editor, *, align_left=False):
    layout = QtWidgets.QGridLayout()
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setHorizontalSpacing(0)
    layout.setVerticalSpacing(3)
    title = QLabel(label)
    title.setTextFormat(QtCore.Qt.TextFormat.PlainText)
    title.setWordWrap(True)
    title.setSizePolicy(QtWidgets.QSizePolicy.Policy.Ignored, QtWidgets.QSizePolicy.Policy.Preferred)
    title.setToolTip(description)
    layout.addWidget(title, 0, 0, 1, 2)
    if editor is not None:
        title.setBuddy(editor)
        if align_left:
            layout.addWidget(editor, 1, 0, alignment=QtCore.Qt.AlignmentFlag.AlignLeft)
        else:
            layout.addWidget(editor, 1, 0)
            layout.setColumnStretch(0, 1)
            layout.addItem(QtWidgets.QSpacerItem(0, 0, QtWidgets.QSizePolicy.Policy.Expanding), 1, 1)
    return layout


def _fit_dropdown(combo):
    combo.setMinimumContentsLength(10)
    combo.setSizeAdjustPolicy(QtWidgets.QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
    combo.setMaximumWidth(280)
    combo.setToolTip(combo.currentText())
    combo.currentTextChanged.connect(combo.setToolTip)


def _fit_button_text(button, text, description=""):
    button.setMaximumWidth(240)
    icon_width = button.iconSize().width() + 4 if not button.icon().isNull() else 0
    visible = button.fontMetrics().elidedText(
        text, QtCore.Qt.TextElideMode.ElideMiddle, button.maximumWidth() - 24 - icon_width,
    )
    button.setText(visible)
    button.setAccessibleName(text)
    button.setToolTip("\n".join(part for part in (text, description) if part))


class AbstractVariable(QtCore.QObject):
    """Represents the base class of all variables used in plugins."""

    # Signal emitted when the value of the variable changes
    value_changed = Signal(dict)

    def __init__(self, label, description, variable_type, is_optional=False):
        """Creates a new instance.

        Parameters
        ----------
        label : str
            the user facing label given to the variable
        description : str
            description of the variable's function and intent
        variable_type : gremlin.types.PluginVariableType
            data type represented by the variable
        is_optional : bool
            if True the variable is optional and will not impact saving
        """
        super().__init__(None)
        self.label = label
        self.description = description
        self.variable_type = variable_type
        self.variable_set = False
        self.is_optional = is_optional

    def create_ui_element(self):
        """Returns a UI element to configure this variable.

        Returns
        -------
        str
             UI element allowing the configuration of this variable
        """
        raise error.PluginError("create_ui_element method not implemented")

    def get_label(self):
        """Returns the text label to use for UI display purposes.

        Returns
        -------
        str
            text label representing the variable
        """
        label = self.label
        if self.is_optional:
            label += " (optional)"
        return label

    def _load_from_registry(self, identifier):
        """Loads the variable's state from the variable registry.

        Parameters
        ----------
        identifier : (str, str)
            Contains the module name and instance name to use when loading
            content from the variable registry
        """
        if identifier is not None:
            val = variable_registry.get(identifier[0], identifier[1], self.label)
            if val is not None:
                self.value = self._process_registry_value(val)
                self.variable_set = True

    def _process_registry_value(self, value):
        """Processes the value obtained from the registry.

        Parameters
        ----------
        value : object
            The registry value associated with this variable

        Returns
        -------
        object
            Processed value suitable for this variable
        """
        raise error.PluginError("_process_registry_value method not implemented")

    def _get_identifier(self):
        """Returns the identifier associated with the module of this variable.

        Attempts to find the identifier for the module. This returns the path
        to the module and the instance name if present, otherwise None is
        returned.

        Returns
        -------
        tuple / None
            Tuple of (file name, instance name) or None
        """
        for frame in inspect.stack():
            identifier = frame.frame.f_locals.get("__gremlin_identifier")
            if identifier is not None:
                return identifier
        return None


class NumericalVariable(AbstractVariable):
    """Base class for numerical variable types."""

    def __init__(self, label, description, variable_type, initial_value=None, min_value=None, max_value=None, is_optional=False):
        super().__init__(label, description, variable_type, is_optional)

        # Store properties before further constructor business happens which
        # relies on these properties existing
        self.value = initial_value
        self.min_value = min_value
        self.max_value = max_value

    def create_ui_element(self, value):
        value_widget = None
        if self.variable_type == gremlin.types.PluginVariableType.Int:
            value_widget = QDoubleClickSpinBox()
            value_widget.setRange(self.min_value, self.max_value)
            value_widget.setValue(clamp_value(int(value), self.min_value, self.max_value))
            value_widget.valueChanged.connect(lambda x: self.value_changed.emit({"value": x}))
        elif self.variable_type == gremlin.types.PluginVariableType.Float:
            value_widget = QFloatSpinBox()
            value_widget.setRange(self.min_value, self.max_value)
            value_widget.setValue(float(value))
            value_widget.valueChanged.connect(lambda x: self.value_changed.emit({"value": x}))

        return _field_layout(self.get_label(), self.description, value_widget, align_left=True)

    def _process_registry_value(self, value):
        return clamp_value(_cast_variable[self.variable_type](value), self.min_value, self.max_value)

    def __str__(self):
        return f"NumericalVariable: {self.description} min: {self.min_value} max: {self.max_value} value: {self.value}"


class IntegerVariable(NumericalVariable):
    """Variable representing an integer value."""

    def __init__(self, label, description, initial_value=None, min_value=None, max_value=None, is_optional=False):
        super().__init__(label, description, gremlin.types.PluginVariableType.Int, initial_value, min_value, max_value, is_optional)

        _init_numerical(self, 0, 0, 10)
        self._load_from_registry(self._get_identifier())


class FloatVariable(NumericalVariable):
    """Variable representing an float value."""

    def __init__(self, label, description, initial_value=None, min_value=None, max_value=None, is_optional=False):
        super().__init__(label, description, gremlin.types.PluginVariableType.Float, initial_value, min_value, max_value, is_optional)

        _init_numerical(self, 0.0, -1.0, 1.0)
        self._load_from_registry(self._get_identifier())


class BoolVariable(AbstractVariable):
    """Variable representing a boolean value."""

    def __init__(self, label, description, initial_value=False, is_optional=False):
        super().__init__(label, description, gremlin.types.PluginVariableType.Bool, is_optional)

        self.value = initial_value
        syslog.info(f"Plugin: BoolVariable {self.label} initial value: {self.value}")
        if not isinstance(self.value, bool):
            self.value = bool(self.value)



        self._load_from_registry(self._get_identifier())

    def create_ui_element(self, value):
        value_widget = QDataCheckbox(data=self, checked=bool(value), callback=self._handle_checkbox_clicked)
        return _field_layout(self.get_label(), self.description, value_widget, align_left=True)

    def _handle_checkbox_clicked(self, checked : bool):
        self.value = checked
        self.value_changed.emit({"value": checked})

    def _process_registry_value(self, value):
        return value

    def __str__(self):
        return f"BoolVariable: {self.description} value: {self.value}"


class StringVariable(AbstractVariable):
    """Variable representing a string value."""

    def __init__(self, label, description, initial_value=None, is_optional=False):
        super().__init__(label, description, gremlin.types.PluginVariableType.String, is_optional)

        self.value = initial_value
        if not isinstance(self.value, str):
            self.value = ""

        self._load_from_registry(self._get_identifier())

    def create_ui_element(self, value):
        value_widget = QLineEdit(text=str(value))
        value_widget.setMaximumWidth(280)
        value_widget.textChanged.connect(lambda x: self.value_changed.emit({"value": x}))
        return _field_layout(self.get_label(), self.description, value_widget)

    def _process_registry_value(self, value):
        return str(value)


class ModeVariable(AbstractVariable):
    """Variable representing a mode present in a profile."""

    def __init__(self, label, description, is_optional=False):
        super().__init__(label, description, gremlin.types.PluginVariableType.Mode, is_optional)

        self.value = profile.mode_list(shared_state.current_profile)[0]

        self._load_from_registry(self._get_identifier())

    def create_ui_element(self, value):
        value_widget = ModeWidget(auto_size=False)
        value_widget.main_layout.setContentsMargins(0, 0, 0, 0)
        value_widget.setMaximumWidth(280)
        value_widget.setShowModeEdit(False)
        value_widget.setShowProfileOptions(False)
        value_widget.setLabelText("")
        value_widget.populate_selector(shared_state.current_profile, value)
        _fit_dropdown(value_widget.edit_mode_selector)
        value_widget.edit_mode_changed.connect(lambda x: self.value_changed.emit({"value": x}))
        return _field_layout(self.get_label(), self.description, value_widget)

    def _process_registry_value(self, value):
        return value


class VirtualInputVariable(AbstractVariable):
    """Variable representing a vJoy input."""

    def __init__(self, label, description, valid_types=None, is_optional=False):
        super().__init__(label, description, gremlin.types.PluginVariableType.VirtualInput, is_optional)

        joystick_handling.virtual_devices()

        self.valid_types = valid_types
        if self.valid_types is None:
            self.valid_types = [InputType.JoystickAxis, InputType.JoystickButton, InputType.JoystickHat]
        self.value = joystick_handling.select_first_valid_vjoy_input(self.valid_types)

        self._load_from_registry(self._get_identifier())

    @property
    def input_id(self):
        if isinstance(self.value, dict):
            return self.value.get("input_id", 0)
        else:
            return 0

    @property
    def vjoy_id(self):
        if isinstance(self.value, dict):
            return self.value.get("device_id", 1)
        else:
            return 1

    def set(self, vjoy, event):
        if event.event_type != self.value["input_type"]:
            syslog.warning(
                f"Invalid types for vJoy set action for vjoy {(str(self.value['device_id']),)} {InputType.to_string(self.value['input_type'])} {self.value['input_id']:d}"
            )
            return

        device = vjoy[self.value["device_id"]]
        if self.value["input_type"] == InputType.JoystickAxis:
            device.axis(self.value["input_id"]).value = event.value
        elif self.value["input_type"] == InputType.JoystickButton:
            device.button(self.value["input_id"]).is_pressed = event.is_pressed
        elif self.value["input_type"] == InputType.JoystickHat:
            device.hat(self.value["input_id"]).direction = event.value

    def create_ui_element(self, value):
        value_widget = VJoySelector(lambda data: self.value_changed.emit(data), self.valid_types)
        if value is not None:
            value_widget.set_selection(value["input_type"], value["device_id"], value["input_id"])
        value_widget.setMaximumWidth(280)
        value_widget.main_layout.setContentsMargins(0, 0, 0, 0)
        value_widget.grid_layout.setColumnStretch(1, 1)
        value_widget.grid_layout.setColumnStretch(2, 0)
        for combo in (value_widget.device_dropdown, *value_widget.input_item_dropdowns):
            _fit_dropdown(combo)
        return _field_layout(self.get_label(), self.description, value_widget)

    def _process_registry_value(self, value):
        return value

    def __str__(self):
        return f"VirtualInputVariable: {self.value}  vjoy_id: {self.vjoy_id} input_id: {self.input_id} description: {self.description}"


class PhysicalInputVariable(AbstractVariable):
    """Variable representing a physical device input."""

    def __init__(self, label, description, valid_types=None, is_optional=False):
        super().__init__(label, description, gremlin.types.PluginVariableType.PhysicalInput, is_optional)

        self.value = None
        self.valid_types = valid_types
        if self.valid_types is None:
            self.valid_types = [InputType.JoystickAxis, InputType.JoystickButton, InputType.JoystickHat]

        self._load_from_registry(self._get_identifier())

    @property
    def input_id(self):
        if isinstance(self.value, dict):
            return self.value.get("input_id", 0)
        else:
            return 0

    @property
    def device_name(self):
        if isinstance(self.value, dict):
            return self.value.get("device_name", None)
        else:
            return None

    @property
    def device_guid(self):
        if isinstance(self.value, dict):
            return self.value.get("device_id", None)
        else:
            return None

    def create_decorator(self, mode_name):
        if self.value is None:
            return gremlin.input_devices.JoystickDecorator("", str(dinput.GUID_Invalid), "")
        else:
            return gremlin.input_devices.JoystickDecorator(self.value["device_name"], str(self.value["device_id"]), mode_name)

    def create_ui_element(self, value):
        from gremlin.ui.keyboard_input import KeyboardInputWidget

        keyboard_types = (InputType.Keyboard, InputType.KeyboardLatched)
        other_types = [kind for kind in self.valid_types if kind not in keyboard_types]
        value_widget = QDataPushButton()
        value_widget.setObjectName("physical-input-value")
        self.update_input_button(value_widget, value)
        if other_types:
            value_widget.clicked.connect(lambda: self._record_user_input(other_types))
        if not any(kind in self.valid_types for kind in keyboard_types):
            return _field_layout(self.get_label(), self.description, value_widget, align_left=True)

        editor = QtWidgets.QWidget()
        layout = QtWidgets.QHBoxLayout(editor)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(value_widget)
        if not other_types:
            value_widget.setEnabled(False)
            self.update_input_button(value_widget, value)
        picker = KeyboardInputWidget(
            lambda: self._current_keyboard_keys(value_widget.data),
            allow_mouse=False, single=True, parent=editor,
        )
        picker.keys_selected.connect(self._set_keyboard_key)
        layout.addWidget(picker)
        return _field_layout(self.get_label(), self.description, editor, align_left=True)

    @staticmethod
    def _current_keyboard_keys(value):
        if value and value.get("input_type") in (InputType.Keyboard, InputType.KeyboardLatched):
            return [gremlin.keyboard.key_from_code(*value["input_id"])]
        return []

    @staticmethod
    def update_input_button(button, value):
        button.data = value
        text = "Press" if button.isEnabled() else "Unbound"
        if value and value.get("device_id"):
            input_type = value["input_type"]
            if input_type in (InputType.Keyboard, InputType.KeyboardLatched):
                text = gremlin.keyboard.key_name_from_code(*value["input_id"])
            else:
                input_id = f"{value['input_id']:d}"
                if input_type == InputType.JoystickAxis:
                    input_id = gremlin.types.AxisNames.to_string(gremlin.types.AxisNames(value["input_id"]))
                text = f"{value['device_name']} {InputType.to_string(input_type).capitalize()} {input_id}"
        _fit_button_text(button, text)

    def _set_keyboard_key(self, keys):
        if keys:
            self.value_changed.emit({
                "device_id": dinput.GUID_Keyboard,
                "device_name": "Keyboard",
                "input_id": keys[0].index_tuple(),
                "input_type": InputType.Keyboard,
            })

    def _record_user_input(self, event_types):
        widget = InputListenerWidget(event_types, callback=self._update_user_input)

        root = QtWidgets.QApplication.activeWindow()
        assert root is not None, "unable to find parent window"
        geom = root.geometry()


        widget.setGeometry(
            int(geom.x() + geom.width() / 2 - 150),
            int(geom.y() + geom.height() / 2 - 75),
            300,
            150,
        )
        # Display the dialog centered in the middle of the UI
        widget.show()

    def _update_user_input(self, event : gremlin.event_handler.Event):
        self.value_changed.emit(
            {
                "device_id": event.device_guid,
                "device_name": dinput.DILL.get_device_name(event.device_guid),
                "input_id": event.identifier,
                "input_type": event.event_type,
            }
        )

    def _process_registry_value(self, value):
        return value

    def __str__(self):
        return f"PhysicalInputVariable: device_name: {self.device_name}  device_id: {self.device_guid!s}  input_id: {self.input_id}"


class SelectionVariable(AbstractVariable):
    """Permits selecting a value out of a list of possibilities."""

    def __init__(self, label, description, option_list, default_index=0, is_optional=False):
        super().__init__(label, description, gremlin.types.PluginVariableType.Selection, is_optional)

        assert isinstance(option_list, list)
        assert len(option_list) > 0

        self.options = list(sorted(set(option_list)))
        self.value = option_list[default_index]

        self._load_from_registry(self._get_identifier())

    def create_ui_element(self, value):
        # Populate drop down list
        value_widget = QDataComboBox(auto_adjust=False)
        for entry in self.options:
            value_widget.addItem(str(entry))

        # Select correct value if present
        if value in self.options:
            value_widget.setCurrentIndex(self.options.index(value))

        # Hookup selection change callback
        value_widget.currentTextChanged.connect(lambda x: self.value_changed.emit({"value": x}))
        _fit_dropdown(value_widget)
        return _field_layout(self.get_label(), self.description, value_widget)

    def __str__(self):
        return f"SelectionVariable: description: {self.description} values: {self.options}"


class ButtonVariable(AbstractVariable):
    """Optional action button shown in the plugin instance configuration panel."""

    def __init__(self, label, description, callback=None, is_optional=True, *, icon: str | QtGui.QIcon | None = None):
        super().__init__(label, description, gremlin.types.PluginVariableType.Action, is_optional=True)
        self.value = None
        self.callback = callback
        self.icon = icon

    def create_ui_element(self, value):
        layout = QtWidgets.QGridLayout()
        layout.setContentsMargins(0, 0, 0, 0)
        button = QDataPushButton(icon=self.icon, icon_size=16, clicked=self._clicked)
        _fit_button_text(button, self.label, self.description)
        layout.addWidget(button, 0, 0, alignment=QtCore.Qt.AlignmentFlag.AlignLeft)
        return layout

    def _clicked(self):
        if callable(self.callback):
            self.callback()

    def _process_registry_value(self, value):
        return None

    def __str__(self):
        return f"ButtonVariable: {self.label}"
