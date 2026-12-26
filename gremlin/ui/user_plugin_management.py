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

import logging
import os
import re
from collections.abc import Callable, Iterable
from copy import copy
from inspect import cleandoc
from math import isfinite
from uuid import UUID, uuid5

from lxml import etree
from psygnal import Signal
from PySide6 import QtCore, QtGui, QtWidgets
from shiboken6 import Shiboken

import dinput
import gremlin.base_profile
import gremlin.config
import gremlin.shared_state
import gremlin.ui.ui_common
import gremlin.user_plugin
from gremlin import event_handler, joystick_handling, keyboard, shared_state
from gremlin.config import Configuration
from gremlin.input_item import (
    BaseDeviceTabWidget,
    InputItem,
    InputItemListModel,
    InputItemListView,
    InputItemMappingWidget,
    PaginationWidget,
)
from gremlin.input_types import InputType
from gremlin.module_conditions import ModuleConditionRegistry
from gremlin.osc_triggers import normalize_trigger_address
from gremlin.plugin_manager import clone_xml_for_paste
from gremlin.telemetry import PluginTelemetrySource, TelemetryChangeHandler, TelemetryCommand, TelemetryModule
from gremlin.types import DeviceCategory, DeviceType, PluginVariableType
from gremlin.ui.keyboard_input import KeyboardInputWidget
from gremlin.ui.ui_common import (
    AutoSize,
    Buttons,
    Color,
    Icons,
    MessageBoxWarning,
    QDataCheckbox,
    QDataComboBox,
    QDataDialogButtonBox,
    QDataLineEdit,
    QDataPushButton,
    QEmptyWidget,
    QHLine,
    QHorizontalLine,
    QInfoBox,
    QKeyboardKeysWidget,
    QLabel,
    QLineEdit,
    QRoundedGroupBox,
    QSideBarContainer,
    TitleBarButton,
    clear_layout,
    getHContainer,
    getVContainer,
)
from gremlin.util import (
    get_guid,
    normalize_guid,
    parse_guid,
    read_bool,
)

syslog = logging.getLogger("system")

BINDING_TYPES = (InputType.Keyboard, InputType.JoystickButton, InputType.OpenSoundControl, InputType.Midi)


def load_plugin_instance(instance):
    """Load a profile's class-based plugin before displaying its inputs."""
    if instance.plugin_module is None:
        try:
            instance.load_plugin_module(gremlin.user_plugin.get_plugin_class(instance.parent.file_name))
        except Exception:
            syslog.exception("Could not load plugin %s, instance %s", instance.parent.file_name, instance.name)
    update_plugin_device_name(instance)


def update_plugin_device_name(instance):
    module = instance.plugin_module
    if module is not None and (device := module.input_device) is not None:
        name = instance.name.strip() or "Default"
        if name == "Default":
            device.name = module.name
        else:
            device.name = f"{module.name} ({name})"


class ModuleManagementController(QtCore.QObject):
    plugins_changed = QtCore.Signal()
    input_devices_changed = QtCore.Signal()
    input_device_renamed = QtCore.Signal(object)

    def __init__(self, profile_data, parent=None, *, open_input_device=None):
        super().__init__(parent)

        # This is essentially the model
        self.profile_data = profile_data
        self._open_input_device = open_input_device

        # The view managed by the controller
        self.view = ModuleManagementViewWidget()

        # stores a map of instance widgets by instance
        self.instance_widget_map = {}
        self._selected_module = None
        self._selected_instance = None
        # Instance currently shown in the right-hand configure pane (or None)
        self._configured_instance = None
        self._variable_callbacks = []
        self._panel_widgets = []

        self.view.add_module.connect(self.new_module)
        self.view.displayed.connect(self._restore_module_selection)
        self.view.configuration_visibility_changed.connect(self._update_configuration_pane)
        self.view.destroyed.connect(self._disconnect_variable_callbacks)
        self.view.destroyed.connect(self._detach_plugin_panels)
        self.refresh_module_list()

    @property
    def inputCount(self) -> int:
        """number of inputs in the device"""
        return 0

    @property
    def inputWidgetCount(self) -> int:
        """number of input widgets currently in the device"""
        return 0

    def module_list(self):
        return [module.file_name for module in self.profile_data.plugins]

    def _modules_for_path(self, fname):
        key = os.path.normcase(os.path.realpath(fname))
        return (module for module in self.profile_data.plugins if module.file_name and os.path.normcase(os.path.realpath(module.file_name)) == key)

    def _can_add_instance(self, module_data):
        instances = [instance for module in self._modules_for_path(module_data.file_name) for instance in module.instances]
        if not instances:
            return True
        loaded = [instance.plugin_module for instance in instances if instance.plugin_module is not None]
        if loaded:
            return not any(module.singleton for module in loaded)
        return gremlin.user_plugin.get_plugin_class(module_data.file_name) is None

    def new_module(self, fname):
        fname = gremlin.user_plugin.resolve_plugin_path(fname)
        # Only add a new entry if the module doesn't exist yet
        if fname and next(self._modules_for_path(fname), None) is None:
            # Update the model
            module = gremlin.base_profile.Plugin(self.profile_data)
            module.file_name = fname

            # Create new data instance
            instance = self._create_module_instance("Default", module)

            self.profile_data.plugins.append(module)
            if instance.plugin_module is not None:
                instance.plugin_module.on_added()

            # Update the view
            self.view.module_list.add_module(self._create_module_widget(module))
            if self._selected_module is None:
                self._restore_module_selection()
            self.plugins_changed.emit()
            self._notify_input_devices_changed(instance)

    def remove_module(self, file_name):
        # Remove the module from the model
        removed = None
        for i, module in enumerate(self.profile_data.plugins):
            if module.file_name == file_name:
                removed = module
                del self.profile_data.plugins[i]
                break

        # Drop instance-widget map entries for this module
        if removed is not None:
            for instance in list(removed.instances):
                self.instance_widget_map.pop(instance, None)
                instance.unload_plugin_module()

        # Remove corresponding UI element
        for module_widget in list(self.view.module_list.widget_list):
            if module_widget.get_module_name() == file_name:
                if module_widget is self._selected_module:
                    self._select(None, None)
                    self.profile_data.setLastPluginSelection(None)
                self.view.module_list.remove_module(module_widget)
        if removed is not None:
            self.plugins_changed.emit()
            self._notify_input_devices_changed(*removed.instances)

    def create_new_module_instance(self, module_widget, module_data):
        if not self._can_add_instance(module_data):
            return
        # Create new data instance
        instance = self._create_module_instance("New Instance", module_data)

        # Create the UI side of things
        instance_widget = InstanceWidget(instance.name, module_widget)
        self._connect_instance_signals(instance, instance_widget)
        module_widget.add_instance(instance_widget)
        self._update_instance_controls(module_data, module_widget)
        self._notify_input_devices_changed(instance)

    def refresh_module_list(self):
        # Empty module list and then add one module at a time
        self._select(None, None)
        self.instance_widget_map.clear()
        self.view.module_list.clear()
        for plugin in self.profile_data.plugins:
            self.view.module_list.add_module(self._create_module_widget(plugin))
        if self.view.isVisible():
            self._restore_module_selection()

    def _restore_module_selection(self):
        widgets = self.view.module_list.widget_list
        if not widgets:
            return
        if self._selected_module in widgets:
            self._select_module(self._selected_module.module_data, self._selected_module)
            return
        filename = self.profile_data.getLastPluginSelection()
        if filename is not None:
            path = os.path.normcase(os.path.abspath(filename))
            for widget in widgets:
                module = widget.module_data
                if os.path.normcase(os.path.abspath(module.file_name)) == path:
                    self._select(widget, next(iter(module.instances), None))
                    self.view.module_list.ensureWidgetVisible(widget)
                    return
        self._select_module(widgets[0].module_data, widgets[0])

    def remove_instance(self, instance, widget):
        # Remove model
        del instance.parent.instances[instance.parent.instances.index(instance)]
        instance.unload_plugin_module()
        self.instance_widget_map.pop(instance, None)
        widget.module_widget.remove_instance(widget)
        self._update_instance_controls(instance.parent, widget.module_widget)
        if self._selected_instance is instance:
            self._select_module(instance.parent, widget.module_widget)
        self._notify_input_devices_changed(instance)

    def _notify_input_devices_changed(self, *instances):
        if any(instance.plugin_module is not None and instance.plugin_module.input_device is not None for instance in instances):
            self.input_devices_changed.emit()

    def _detach_plugin_panels(self):
        for widget, owner in self._panel_widgets:
            # A replacement controller may already have adopted the same panel.
            if Shiboken.isValid(widget) and widget.parentWidget() is owner:
                widget.hide()
                widget.setParent(None)
        self._panel_widgets.clear()

    def _clear_instance_pane(self):
        """Clear the right-hand instance configure pane."""
        self._configured_instance = None
        self._detach_plugin_panels()
        self._disconnect_variable_callbacks()
        panel = getattr(self.view, "right_panel_widget", None)
        if panel is None or not Shiboken.isValid(panel):
            return
        layout = panel.layout()
        if layout is not None:
            clear_layout(layout)
        clear_layout(self.view.web_panel_layout)

    def _disconnect_variable_callbacks(self):
        # Plugin definitions are cached and reused across instances.
        for signal, callback in self._variable_callbacks:
            signal.disconnect(callback, missing_ok=True)
        self._variable_callbacks.clear()

    def rename_instance(self, instance, widget, name):
        instance.name = name
        widget.set_name(name)
        update_plugin_device_name(instance)
        module = instance.plugin_module
        if module is not None and (device := module.input_device) is not None:
            self.input_device_renamed.emit(device)

    def copy_instance(self, instance, widget):
        """copy to a new instance"""
        import re

        module_data = instance.parent
        if not self._can_add_instance(module_data):
            return
        new_instance = gremlin.base_profile.PluginInstance(module_data)

        not_unique = True

        if instance.name.endswith("copy"):
            name_stub = instance.name
            index = 1
            copy_name = name_stub + f" {index}"
        else:
            m = re.search(r"copy \d+$", instance.name)
            if m is None:
                # does not end in numerical sequence
                index = 0
                name_stub = instance.name + " copy"
                copy_name = name_stub
            else:
                # ends in sequence
                stub = m.group()
                seq = stub.split()[-1]
                index = int(seq) + 1
                name_stub = instance.name[: -len(seq)].strip()
                copy_name = name_stub + f" {index}"

        while not_unique:
            for item in instance.parent.instances:
                if item.name == copy_name:
                    index += 1
                    copy_name = name_stub + f" {index}"
                    break
                not_unique = False
        new_instance.name = copy_name
        for var in instance.variables.values():
            new_var = var.duplicate()
            new_instance.set_variable(new_var.name, new_var)

        payload = instance.plugin_module.to_xml() if instance.plugin_module is not None else instance.plugin_xml
        if payload is not None:
            new_instance.plugin_xml = clone_xml_for_paste(payload)
            new_instance.plugin_xml.attrib.pop("id", None)
            load_plugin_instance(new_instance)

        module_data.instances.append(new_instance)
        module_widget = widget.module_widget
        new_instance_widget = InstanceWidget(new_instance.name, module_widget)

        module_widget.add_instance(new_instance_widget)
        self._connect_instance_signals(new_instance, new_instance_widget)
        self._update_instance_controls(module_data, module_widget)
        self._notify_input_devices_changed(new_instance)

    def _select_module(self, module, widget):
        instance = self._selected_instance
        if instance not in module.instances:
            instance = next(iter(module.instances), None)
        self._choose_module(widget, instance)

    def _select_instance(self, instance, widget):
        self._choose_module(widget.module_widget, instance)

    def _choose_module(self, widget, instance):
        if widget is not self._selected_module:
            self.profile_data.setLastPluginSelection(widget.get_module_name())
        self._select(widget, instance)

    def _select(self, module_widget, instance):
        previous = self._selected_module
        self._selected_module = module_widget
        self._selected_instance = instance
        if previous is not None and previous is not module_widget:
            previous.set_selected(False, self.view.configuration_visible)
        self._update_configuration_pane()

    def _update_configuration_pane(self):
        module = self._selected_module
        visible = self.view.configuration_visible
        if module is not None:
            module.set_selected(True, visible)
        self.view.set_configuration_title(module.display_name if module is not None else None)
        instance = self._selected_instance if visible and module is not None and module.has_variables else None
        if instance is self._configured_instance and all(
            Shiboken.isValid(panel) and panel.parentWidget() is self.view.right_panel_widget for panel, _ in self._panel_widgets
        ):
            return
        self._clear_instance_pane()
        if instance is not None:
            self._configured_instance = instance
            self._populate_instance_form(
                instance,
                self.view.right_panel_widget.layout(),
                web_layout=self.view.web_panel_layout,
            )
            self.view.right_scroll.verticalScrollBar().setValue(0)
            self.view.right_scroll.horizontalScrollBar().setValue(0)

    def configure_instance(self, instance):
        widget = self.instance_widget_map[instance]
        self._select_instance(instance, widget)
        if self.view.configuration_visible:
            return

        dialog = QtWidgets.QDialog(self.view)
        dialog.setWindowTitle(widget.module_widget.display_name + " Configuration")
        layout = QtWidgets.QVBoxLayout(dialog)
        scroll, panel = _configuration_scroll_area()
        layout.addWidget(scroll)
        close = QDataPushButton("Close", clicked=dialog.reject)
        layout.addWidget(getHContainer(close, left_stretch=True, auto_size=True, widget_only=True))
        try:
            self._populate_instance_form(instance, panel.layout())
            dialog.resize(550, 480)
            dialog.move(self.view.mapToGlobal(self.view.rect().center()) - dialog.rect().center())
            dialog.exec()
        finally:
            self._detach_plugin_panels()
            self._disconnect_variable_callbacks()
            dialog.deleteLater()

    def _populate_instance_form(self, instance, layout, *, web_layout=None):
        variables = gremlin.user_plugin.get_variable_definitions(instance.parent.file_name)

        # add the name of the instance being configured
        header_container_widget = QtWidgets.QWidget()
        header_container_layout = QtWidgets.QHBoxLayout(header_container_widget)
        header_container_widget.setContentsMargins(0, 0, 0, 0)
        header_container_layout.setContentsMargins(0, 0, 0, 0)

        instance_name_widget = QDataLineEdit(text=instance.name, width=0)
        instance_name_widget.setStyleSheet("border-style: solid;border-width: 1px;")
        instance_name_widget.setMaximumWidth(220)
        instance_name_widget.data = instance
        instance_name_widget.textChanged.connect(self._update_instance_name_cb)
        header_container_layout.addWidget(QLabel("Instance:"))
        header_container_layout.addWidget(instance_name_widget)
        header_container_layout.addStretch()

        layout.addWidget(header_container_widget)
        layout.addWidget(QHLine())
        if instance.plugin_module is not None:
            self._populate_plugin_module(instance.plugin_module, layout, web_layout=web_layout)
        verbose = gremlin.config.Configuration().verbose

        if verbose:
            log = syslog
            log.info(f"Configure instance: {instance.name}")
        for var in variables:
            # if verbose:
            #     log.info(f"\t{str(var)}")
            if var.variable_type is not None:
                if var.variable_type == PluginVariableType.Action:
                    ui_element = var.create_ui_element(None)
                    layout.addLayout(ui_element)
                    continue
                # Create basic profile variable instance if it does not exist
                if not instance.has_variable(var.label):
                    profile_var = gremlin.base_profile.PluginVariable(instance)
                    profile_var.name = var.label
                    profile_var.type = var.variable_type
                    profile_var.value = var.value

                # Update profile variable properties if needed
                profile_var = instance.get_variable(var.label)
                # Always refresh optional flag from the Python definition so plugins
                # can mark new PhysicalInputs optional without forcing a re-add.
                profile_var.is_optional = bool(var.is_optional)
                if profile_var.type is None:
                    profile_var.type = var.variable_type
                    profile_var.value = var.value
                    instance.set_variable(var.label, profile_var)

                if verbose:
                    log.info(f"\t{profile_var!s}")

                ui_element = var.create_ui_element(profile_var.value)
                callback = self._create_value_changed_cb(profile_var, ui_element, self._update_value_variable)
                var.value_changed.connect(callback)
                self._variable_callbacks.append((var.value_changed, callback))
                layout.addLayout(ui_element)
            else:
                syslog.error(f"Invalid variable type encountered in user plugin {instance.parent.file_name} : {var.label}")
                layout.addWidget(QLabel(var.label))

    def _populate_plugin_module(self, plugin, layout, *, web_layout=None):
        for name, panel in plugin.panels.items():
            if name:
                layout.addWidget(QLabel(name))
            layout.addWidget(panel)
            panel.show()
            self._panel_widgets.append((panel, panel.parentWidget()))

        triggers = QDataPushButton(
            "Configure Triggers",
            enabled=bool(plugin.triggers) or getattr(plugin, "dynamic_triggers", False),
            clicked=lambda: self._open_plugin_triggers(plugin),
        )
        outputs = QDataPushButton(
            "Map Plugin Inputs",
            enabled=bool(plugin.model.rows()),
            clicked=lambda: self._map_plugin_inputs(plugin),
        )
        conditions = QDataPushButton(
            "Module Conditions",
            tooltip="List the conditions registered by this plugin instance",
            clicked=lambda: PluginModuleConditionsDialog(plugin, self.view).exec(),
        )
        layout.addWidget(getHContainer([triggers, outputs, conditions], widget_only=True))
        if plugin.web_panels:
            web_group = QRoundedGroupBox("Web Panels")
            web_buttons = []
            for page in plugin.web_panels:
                button = QDataPushButton(
                    f"Open {page.name}",
                    clicked=lambda checked=False, page=page: plugin.open_web_panel(page, self.view),
                )
                web_group.addWidget(button)
                web_buttons.append(button)
            AutoSize(web_buttons)
            destination = web_layout if web_layout is not None else layout
            destination.addWidget(web_group, alignment=QtCore.Qt.AlignmentFlag.AlignLeft)

    def _open_plugin_triggers(self, plugin):
        if plugin.triggers:
            PluginTriggerDialog(plugin, self.view).exec()
        else:
            MessageBoxWarning("Configure Triggers", "Add a trigger in the plugin settings first.", parent=self.view)

    def _map_plugin_inputs(self, plugin):
        device = plugin.input_device
        if self._open_input_device is not None and device is not None and self._open_input_device(device.device_guid):
            return
        PluginMappingDialog(plugin, self.view).exec()

    @QtCore.Slot()
    def _update_instance_name_cb(self):
        widget = self.sender()
        instance = widget.data
        name = widget.text()
        instance_widget = self.instance_widget_map[instance]
        self.rename_instance(instance, instance_widget, name)

    def _update_value_variable(self, data, widget, variable):
        if variable.type in [
            PluginVariableType.Bool,
            PluginVariableType.Float,
            PluginVariableType.Int,
            PluginVariableType.Mode,
            PluginVariableType.Selection,
            PluginVariableType.String,
        ]:
            variable.value = data["value"]
        elif variable.type == PluginVariableType.VirtualInput:
            variable.value = data
        elif variable.type == PluginVariableType.PhysicalInput:
            variable.value = data
            # Plugin config can be rebuilt/closed while InputListenerWidget is
            # still up. The QGridLayout is then a deleted C++ object.
            try:
                if widget is None or not Shiboken.isValid(widget):
                    variable.is_valid = True
                    return
                item = widget.itemAtPosition(1, 0) or widget.itemAtPosition(0, 1)
                button = item.widget() if item is not None else None
                if isinstance(button, QtWidgets.QWidget) and not isinstance(button, QtWidgets.QAbstractButton):
                    button = button.findChild(QtWidgets.QAbstractButton, "physical-input-value")
                if isinstance(button, QtWidgets.QAbstractButton) and Shiboken.isValid(button):
                    gremlin.user_plugin.PhysicalInputVariable.update_input_button(button, data)
            except RuntimeError:
                pass

        verbose = gremlin.config.Configuration().verbose_mode_plugin
        if verbose:
            syslog.info(f"plugin: update variable: {variable.name} to value: {variable.value}")
        variable.is_valid = True

    def _create_value_changed_cb(self, variable, widget, callback):
        return lambda data: callback(data, widget, variable)

    def _create_module_widget(self, module_data):
        # Create the module widget
        module_widget = ModuleWidget(module_data.file_name)
        module_widget.module_data = module_data
        for instance in module_data.instances:
            load_plugin_instance(instance)
            instance_widget = InstanceWidget(instance.name, module_widget)
            self._connect_instance_signals(instance, instance_widget)
            module_widget.add_instance(instance_widget)

        module_widget.btn_select.clicked.connect(lambda: self._select_module(module_data, module_widget))
        module_widget.btn_delete.clicked.connect(lambda x: self.remove_module(module_data.file_name))
        if module_widget.has_variables:
            module_widget.btn_add_instance.clicked.connect(lambda: self.create_new_module_instance(module_widget, module_data))
        self._update_instance_controls(module_data, module_widget)

        return module_widget

    def _update_instance_controls(self, module_data, module_widget):
        can_add = self._can_add_instance(module_data)
        if module_widget.has_variables:
            module_widget.btn_add_instance.setEnabled(can_add)
            module_widget.btn_add_instance.setToolTip("Add an instance" if can_add else "This plugin allows one instance per profile")
        for index in range(module_widget.instance_layout.count()):
            button = module_widget.instance_layout.itemAt(index).widget().btn_copy
            button.setEnabled(can_add)
            button.setToolTip("Copy this instance" if can_add else "This plugin allows one instance per profile")

    def _connect_instance_signals(self, instance, widget):
        self.instance_widget_map[instance] = widget
        widget.btn_configure.setEnabled(not (self.view.configuration_visible and widget.module_widget is self._selected_module))
        widget.btn_select.clicked.connect(lambda: self._select_instance(instance, widget))
        widget.renamed.connect(lambda x: self.rename_instance(instance, widget, x))
        widget.btn_delete.clicked.connect(lambda x: self.remove_instance(instance, widget))
        widget.btn_configure.clicked.connect(lambda: self.configure_instance(instance))
        widget.btn_copy.clicked.connect(lambda x: self.copy_instance(instance, widget))

    def _create_module_instance(self, name, module_data):
        # Create the model data side of things
        instance = gremlin.base_profile.PluginInstance(module_data)
        instance.name = name

        # Properly populate the new instance with default values for all
        # variables
        variables = gremlin.user_plugin.get_variable_definitions(instance.parent.file_name)
        for var in variables:
            if var.variable_type == PluginVariableType.Action:
                continue
            ivar = instance.get_variable(var.label)
            ivar.name = var.label
            ivar.type = var.variable_type
            ivar.value = var.value
            ivar.is_valid = var.value is not None

        module_data.instances.append(instance)
        load_plugin_instance(instance)

        return instance


def _configuration_scroll_area():
    panel = QtWidgets.QWidget()
    layout = QtWidgets.QVBoxLayout(panel)
    layout.setContentsMargins(8, 8, 8, 8)
    layout.setAlignment(QtCore.Qt.AlignmentFlag.AlignTop)
    panel.setSizePolicy(QtWidgets.QSizePolicy.Policy.Preferred, QtWidgets.QSizePolicy.Policy.Minimum)
    scroll = QtWidgets.QScrollArea()
    scroll.setWidgetResizable(True)
    scroll.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarPolicy.ScrollBarAsNeeded)
    scroll.setFrameShape(QtWidgets.QFrame.Shape.NoFrame)
    scroll.setWidget(panel)
    return scroll, panel


class ModuleManagementViewWidget(QtWidgets.QSplitter):
    """plugin tab device widget"""

    add_module = Signal(str)
    configuration_visibility_changed = Signal()
    displayed = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)

        self.controller = None
        self._splitter_restored = False
        config = gremlin.config.Configuration()
        self._configuration_sizes = config.plugin_splitter_sizes
        self._configuration_visible = config.plugin_configuration_visible

        # Create the left panel showing the modules and their instances

        # Displays the various modules and instances associated with them
        self.module_list = ModuleListWidget()

        # Button to add a new module
        self.add_widget = Buttons.getAddWidget("Add Plugin", tooltip="Adds a Python user plugin to the profile", callback=self._handle_add_module)
        self.configuration_show = Buttons.getOkWidget(
            "Show configuration panel",
            tooltip="Show configuration panel",
            no_keyboard=False,
        )
        self.configuration_show.clicked.connect(lambda: self._set_configuration_visible(True))
        self.configuration_show.setVisible(not self.configuration_visible)
        widget = getHContainer([self.configuration_show, self.add_widget], left_stretch=True, widget_only=True)

        info_widget = QInfoBox(
            """
Please add one or more Python modules to the profile. Each module will be loaded or reloaded at profile start and any errors will be shown at profile start.
Modules get reloaded at every profile start.
However module dependencies (imports), once loaded, will not be reloaded until GremlinEx is restarted.
This is due to the way dynamic module loading and packaging works in Python.
"""
        )

        widgets = [self.module_list, info_widget, widget]
        self.left_panel_widget, self.left_panel_layout = getVContainer(widgets, no_stretch=True)

        # Create the right panel which will show the parameters of a
        # selected module instance (scrollable — plugins can have many rows)
        self.configuration_panel = QtWidgets.QWidget()
        panel_layout = QtWidgets.QVBoxLayout(self.configuration_panel)
        panel_layout.setContentsMargins(8, 8, 8, 0)
        header = QtWidgets.QHBoxLayout()
        self.configuration_title = QLabel("")
        self.configuration_title.setTextFormat(QtCore.Qt.TextFormat.PlainText)
        self.configuration_title.setWordWrap(True)
        self.configuration_title.setSizePolicy(QtWidgets.QSizePolicy.Policy.Ignored, QtWidgets.QSizePolicy.Policy.Preferred)
        header.addWidget(self.configuration_title, 1)

        self.configuration_close = TitleBarButton(
            icon="mdi.close",
            tooltip="Hide configuration panel",
            callback=lambda: self._set_configuration_visible(False),
        )
        self.configuration_close.setAccessibleName("Hide configuration panel")
        # self.configuration_close.clicked.connect(lambda: self._set_configuration_visible(False))
        header.addWidget(self.configuration_close, alignment=QtCore.Qt.AlignmentFlag.AlignTop)
        panel_layout.addLayout(header)

        self.configuration_empty = QEmptyWidget()
        self.right_scroll, scroll_content = _configuration_scroll_area()
        scroll_layout = scroll_content.layout()
        scroll_layout.setContentsMargins(0, 0, 0, 0)
        self.web_panel_layout = QtWidgets.QVBoxLayout()
        self.web_panel_layout.setContentsMargins(8, 8, 8, 0)
        scroll_layout.addLayout(self.web_panel_layout)
        self.right_panel_widget = QtWidgets.QWidget()
        edit_layout = QtWidgets.QVBoxLayout(self.right_panel_widget)
        edit_layout.setContentsMargins(8, 8, 8, 8)
        scroll_layout.addWidget(self.right_panel_widget)
        panel_layout.addWidget(self.configuration_empty, 1)
        panel_layout.addWidget(self.right_scroll, 1)
        self.set_configuration_title(None)

        self.addWidget(self.left_panel_widget)
        self.addWidget(self.configuration_panel)
        self.setChildrenCollapsible(False)
        self.configuration_panel.setVisible(self.configuration_visible)
        self.splitterMoved.connect(self._remember_splitter_sizes)

    def set_profile_running(self, running):
        self.module_list.setEnabled(not running)
        self.add_widget.setEnabled(not running)
        self.right_panel_widget.setEnabled(not running)

    @property
    def configuration_visible(self):
        return self._configuration_visible

    def set_configuration_title(self, plugin_name):
        self.configuration_title.setText(plugin_name if plugin_name is not None else "No plugin selected")
        self.configuration_empty.setVisible(plugin_name is None)
        self.right_scroll.setVisible(plugin_name is not None)

    def _restore_configuration_sizes(self):
        if not self.configuration_visible:
            return
        if self._configuration_sizes and all(self._configuration_sizes):
            self.setSizes(self._configuration_sizes)
        else:
            available = self.contentsRect().width() - self.handleWidth()
            right = available // 3
            self.setSizes([available - right, right])

    @QtCore.Slot(bool)
    def _set_configuration_visible(self, visible):
        if visible == self.configuration_visible:
            return
        if not visible and all(self.sizes()):
            self._configuration_sizes = self.sizes()
        self._configuration_visible = visible
        self.configuration_show.setVisible(not visible)
        self.configuration_panel.setVisible(visible)
        if visible:
            # The splitter needs the toolbar's new minimum width after hiding the show button.
            QtCore.QTimer.singleShot(0, self, self._restore_configuration_sizes)
        gremlin.config.Configuration().plugin_configuration_visible = visible
        self.configuration_visibility_changed.emit()

    def showEvent(self, event):
        super().showEvent(event)
        if not self._splitter_restored:
            self._splitter_restored = True
            if self.configuration_visible:
                self._restore_configuration_sizes()
        self.displayed.emit()

    @QtCore.Slot(int, int)
    def _remember_splitter_sizes(self, position, _index):
        sizes = self.sizes()
        if self.configuration_visible and position >= 0 and all(sizes):
            self._configuration_sizes = sizes
            gremlin.config.Configuration().plugin_splitter_sizes = sizes

    @property
    def inputCount(self) -> int:
        """number of inputs in the device"""
        return 0

    @property
    def inputWidgetCount(self) -> int:
        """number of input widgets currently in the device"""
        return 0

    """ necessary for input handler and navigation """

    def refresh_ui(self):
        pass

    def ensureLoaded(self):
        # always loaded
        pass

    def refresh(self, emit=True):
        pass

    def isLoaded(self) -> bool:
        return True

    def _handle_add_module(self):
        """Asks the user to select the path to the module to add."""
        from gremlin.delivered_plugins import application_root

        folder = str(application_root() / "plugins")
        fname, _ = QtWidgets.QFileDialog.getOpenFileName(self, "Path to Python plugin", folder, "Python (*.py)")
        if os.path.isfile(fname):
            self.add_module.emit(fname)


class ModuleListWidget(QtWidgets.QScrollArea):
    """Displays a list of loaded modules."""

    def __init__(self, parent=None):
        super().__init__(parent)

        self.widget_list = []
        self.setWidgetResizable(True)

        self.content = QtWidgets.QWidget()
        self.content_layout = QtWidgets.QVBoxLayout()
        self.content_layout.addStretch()
        self.stretch_item = self.content_layout.itemAt(0).spacerItem()
        self.content.setLayout(self.content_layout)
        self.setWidget(self.content)

    def add_module(self, module_widget):
        # Insert provided widget as the last one in the list above the
        # stretcher item
        self.widget_list.append(module_widget)
        self.content_layout.insertWidget(self.content_layout.count() - 1, module_widget)

    def remove_module(self, module_widget):
        module_widget.hide()
        self.content_layout.removeWidget(module_widget)

        del self.widget_list[self.widget_list.index(module_widget)]
        module_widget.deleteLater()

    def clear(self):
        self.widget_list = []
        clear_layout(self.content_layout)
        self.content.layout().addStretch()


def _plugin_row_button(text):
    button = QtWidgets.QPushButton(text.replace("&", "&&"))
    button.setFlat(True)
    button.setStyleSheet("text-align: left;")
    return button


def _activate_plugin_row(widget, event):
    if event.button() != QtCore.Qt.MouseButton.LeftButton or not widget.rect().contains(event.position().toPoint()):
        return False
    event.accept()
    widget.btn_select.setFocus(QtCore.Qt.FocusReason.MouseFocusReason)
    widget.btn_select.click()
    return True


class ModuleWidget(QSideBarContainer):
    """ display widget for custom user modules to configure the plugin"""
    def __init__(self, module_path, parent=None):
        super().__init__(parent=parent)

        variables = gremlin.user_plugin.get_variable_definitions(module_path)
        self.has_variables = bool(variables) or gremlin.user_plugin.get_plugin_class(module_path) is not None
        self._module_path = module_path
        self.display_name = gremlin.user_plugin.get_plugin_name(module_path)
        self.version = gremlin.user_plugin.get_plugin_version(module_path)
        self.description = gremlin.user_plugin.get_plugin_description(module_path)

        header_layout = QtWidgets.QHBoxLayout()
        caption = self.display_name if self.version == "0.0.0" else f"{self.display_name} v{self.version}"
        self.btn_select = _plugin_row_button(caption)
        self.btn_select.setToolTip(module_path)
        self.btn_select.setCheckable(True)
        self.btn_select.setStyleSheet(
            f"QPushButton {{ text-align: left; font-weight: bold; }}QPushButton:checked {{ background-color: {Color().selectColor()}; }}"
        )
        header_layout.addWidget(self.btn_select, 1)

        if self.has_variables:
            icon = Icons.addIcon()
            self.btn_add_instance = QtWidgets.QPushButton(icon, "")
            header_layout.addWidget(self.btn_add_instance)

        icon = Icons.removeIcon()
        self.btn_delete = QtWidgets.QPushButton(icon, "")
        header_layout.addWidget(self.btn_delete)

        self.instance_layout = QtWidgets.QVBoxLayout()
        self.content_layout.addWidget(QHorizontalLine())
        self.content_layout.addLayout(header_layout)

        if self.description:
            description_label = QLabel(self.description)
            description_label.setWordWrap(True)
            self.content_layout.addWidget(description_label)
            description_label.setStyleSheet("font-style: italic;")
        self.content_layout.addLayout(self.instance_layout)

    def get_module_name(self):
        return self._module_path

    def mouseReleaseEvent(self, event):
        if not _activate_plugin_row(self, event):
            super().mouseReleaseEvent(event)

    def set_selected(self, selected, pane_visible):
        self.btn_select.setChecked(selected)
        for index in range(self.instance_layout.count()):
            instance = self.instance_layout.itemAt(index).widget()
            instance.btn_configure.setEnabled(not (selected and pane_visible))

    def add_instance(self, widget):
        self.instance_layout.addWidget(widget)

    def remove_instance(self, widget):
        widget.hide()
        self.instance_layout.removeWidget(widget)
        widget.deleteLater()


class InstanceWidget(QtWidgets.QWidget):
    """Shows the controls for a particular module instance."""

    renamed = Signal(str)

    def __init__(self, name, module_widget):
        super().__init__(module_widget)

        self.name = name
        self.module_widget = module_widget
        self.main_layout = QtWidgets.QHBoxLayout(self)
        self.main_layout.setContentsMargins(20, 0, 0, 0)
        self._create_ui()

    def _create_ui(self):
        if not Shiboken.isValid(self):
            return

        icon_color = Color().normalColor()

        self.btn_select = _plugin_row_button(self.name)

        self.btn_rename = QtWidgets.QPushButton(Icons.editIcon(), "")
        self.btn_rename.setToolTip("Rename this instance")

        self.btn_rename.clicked.connect(self.rename_instance)
        self.btn_configure = QtWidgets.QPushButton(Icons.gearIcon(qta_color=icon_color), "")
        self.btn_configure.setToolTip("Configure this instance")
        self.btn_delete = QtWidgets.QPushButton(Icons.removeIcon(), "")
        self.btn_delete.setToolTip("Delete this instance")

        self.btn_copy = QtWidgets.QPushButton(Icons.copyIcon(), "")
        self.btn_copy.setToolTip("Copy this instance")

        self.main_layout.addWidget(self.btn_select, 1)
        self.main_layout.addWidget(self.btn_rename)
        self.main_layout.addWidget(self.btn_configure)
        self.main_layout.addWidget(self.btn_delete)
        self.main_layout.addWidget(self.btn_copy)

    def mouseReleaseEvent(self, event):
        if not _activate_plugin_row(self, event):
            super().mouseReleaseEvent(event)

    def rename_instance(self):
        name, user_input = QtWidgets.QInputDialog.getText(self, "Instance name", "New name for this instance", QtWidgets.QLineEdit.Normal, self.name)

        if user_input:
            self.renamed.emit(name)

    def set_name(self, name):
        self.name = name
        self.btn_select.setText(name.replace("&", "&&"))


class pluginInputItem(InputItem):
    """A joystick input emitted by a user plugin."""

    def __init__(self, mode_node, input_id, plugin_name, name, description, tooltip, input_type=InputType.JoystickButton):
        self.plugin_name = plugin_name
        self.plugin_input_name = name
        super().__init__(
            mode_node,
            input_type,
            input_id=input_id,
            device_type=DeviceType.Plugins,
            custom_name_handler=lambda _: name,
            description=description,
            description_readonly=True,
            tooltip=tooltip,
        )

    def getDisplayName(self, include_device_name=True):
        name = self._input_name_handler(self) if self._input_name_handler else self.plugin_input_name
        if include_device_name:
            return f"{self.plugin_name}: {name}"
        return name


class pluginInputItemListModel(InputItemListModel):
    """The outputs registered by a single plugin instance."""

    def __init__(self, profile, device_guid=shared_state.plugins_tab_guid):
        super().__init__(
            profile,
            device_guid,
            shared_state.master_mode,
            allowed_types=[InputType.JoystickButton, InputType.JoystickAxis],
            custom_load_handler=lambda model: None,
        )

    def hashKey(self, filter=InputItemListModel.DEFAULT_FILTER):
        # Sorting changes row order without changing the set of matching items.
        return hash(tuple(self.getFilteredItems(filter)))


class pluginPanelWidget(QtWidgets.QWidget):
    """Optional configuration panel with hooks for profile XML."""

    TAG = "pluginPanel"

    def __init__(self, name=None, parent=None):
        super().__init__(parent)
        self.id = get_guid()
        self.name = name
        self.main_layout = QtWidgets.QVBoxLayout(self)
        self.main_layout.setContentsMargins(0, 0, 0, 0)

    def to_xml(self):
        node = etree.Element(self.TAG, id=self.id)
        if self.name is not None:
            node.set("name", self.name)
        return node

    def from_xml(self, node, data=None, extra_data: dict | None = None):
        self.name = node.get("name", self.name)
        self.id = node.get("id", self.id)


class PluginInputFilterWidget(QtWidgets.QWidget):
    """Sort and filter a plugin's view without changing its registered inputs."""

    changed = QtCore.Signal()

    def __init__(self, model, parent=None):
        super().__init__(parent)
        self.model = model
        self.search = QLineEdit(parent=self)
        self.search.setPlaceholderText("Filter inputs")
        self.clear_button = Buttons.getRemoveWidget(label=None, tooltip="Clear filter")
        self.clear_button.clicked.connect(self.search.clear)
        self.clear_button.setAccessibleName("Clear filter")
        self.clear_button.setFixedSize(24, 24)
        self.order = QtWidgets.QComboBox()
        self.order.addItems(["Plugin order", "Alpha A–Z", "Alpha Z–A"])
        self.order.setToolTip("Sort inputs")
        self.mapped = QDataCheckbox("Mapped inputs only", parent=self)
        self.counts = QtWidgets.QLabel()
        layout = QtWidgets.QGridLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.search, 0, 0)
        layout.addWidget(self.clear_button, 0, 1)
        layout.addWidget(self.order, 0, 2)
        layout.addWidget(self.mapped, 1, 0, 1, 2)
        layout.addWidget(self.counts, 1, 2)
        layout.setColumnStretch(0, 1)

        self._term = ""
        self._mapped_only = False
        model.setFilterCallback(self._matches)
        model.setSortCallback(self._sort_indices)
        model.setSortEnabled(False)
        model.addCallback(self._update_counts)
        self._update_counts()
        self._timer = QtCore.QTimer(self, singleShot=True, interval=150)
        self._timer.timeout.connect(self.changed)
        self.search.textChanged.connect(self._search_changed)
        self.search.returnPressed.connect(self._flush_search)
        self.order.currentIndexChanged.connect(self._apply_now)
        self.mapped.toggled.connect(self._apply_now)

    def _search_changed(self, text):
        if text and self.model.unfilteredCount() > 32:
            self._timer.start()
        else:
            self._apply_now()

    def _flush_search(self):
        if self._timer.isActive():
            self._apply_now()

    def _apply_now(self):
        self._timer.stop()
        self.changed.emit()

    def cancel_pending(self):
        self._timer.stop()

    def _matches(self, item, _filter):
        return (not self._mapped_only or bool(item.containers)) and self._term in item.short_display_name.casefold()

    def _sort_indices(self, items):
        # AbstractCallbackModel expects each item's destination index.
        ordered = sorted(items, key=lambda item: item.short_display_name.casefold(), reverse=self.order.currentIndex() == 2)
        positions = {item: index for index, item in enumerate(ordered)}
        return [positions[item] for item in items]

    def _update_counts(self, data=None, force=False):
        self.counts.setText(f"Viewing {self.model.count():,}/{self.model.unfilteredCount():,}")

    def apply(self, view):
        selected = view.getSelectedItem() if view is not None else None
        self._term = self.search.text().strip().casefold()
        self._mapped_only = self.mapped.isChecked()
        self.model.setSortEnabled(self.order.currentIndex() != 0)
        # Resolve the selection before drawing, so a sort doesn't build the
        # old page and immediately replace it with the newly selected page.
        if view is not None:
            view.pushSuspended()
        try:
            self.model.applyFilter()
            index = max(0, self.model.indexOf(selected)) if self.model.count() else -1
            if view is not None:
                view.setRedrawSelectedIndex(index)
            return index
        finally:
            if view is not None:
                view.popSuspended()


class PluginInputListView(InputItemListView):
    """list view that keeps user plugin pagination different from the joystick input pagination page size"""

    PAGE_SIZE_SETTING = "plugin_input_page_size"

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.row_cache_limit = 64


class PluginDeviceTab(BaseDeviceTabWidget):
    """Edit the input items owned by one class-based plugin instance."""

    input_list_view_class = PluginInputListView

    def __init__(self, plugin):
        device = plugin.input_device
        self.device_guid = device.device_guid
        super().__init__(device, plugin.profile, shared_state.master_mode, object_name=device.name)
        # The tab owns its view model. The plugin owns the items and serializes them.
        self.setInputItemListModel(plugin_input_view_model(plugin, device.device_guid))
        self._filter_widget = PluginInputFilterWidget(self.inputItemListModel)
        self.addLeftPanelHeaderWidget(self._filter_widget)
        self._filter_widget.changed.connect(self._apply_filter)

    def _cleanup_ui(self):
        self._filter_widget.cancel_pending()
        super()._cleanup_ui()

    def _apply_filter(self):
        index = self._filter_widget.apply(self.inputItemListView)
        if index < 0:
            self.showBlank()
        elif self.isInputListViewCreated():
            self.selectInputItemIndex(index, force=True)


def plugin_input_view_model(plugin, device_guid):
    model = pluginInputItemListModel(plugin.profile, device_guid)
    model.setItems(plugin.model)
    return model


class PluginModuleConditionsDialog(QtWidgets.QDialog):
    """Show the conditions registered by one plugin instance."""

    def __init__(self, plugin, parent=None):
        super().__init__(parent)
        self.setAttribute(QtCore.Qt.WidgetAttribute.WA_DeleteOnClose)
        self.setWindowTitle(f"{plugin.name} Module Conditions")
        self.resize(520, 300)

        layout = QtWidgets.QVBoxLayout(self)
        scroll, panel = _configuration_scroll_area()
        layout.addWidget(scroll, 1)

        conditions = sorted(plugin.registered_conditions, key=lambda entry: (entry.name.casefold(), entry.id))
        for condition in conditions:
            card = QRoundedGroupBox(parent=panel)
            title = QtWidgets.QLabel(condition.name, card)
            title.setTextFormat(QtCore.Qt.TextFormat.PlainText)
            title.setWordWrap(True)
            font = title.font()
            font.setBold(True)
            title.setFont(font)
            card.addWidget(title)
            if condition.description:
                description = QtWidgets.QLabel(condition.description, card)
                description.setTextFormat(QtCore.Qt.TextFormat.PlainText)
                description.setWordWrap(True)
                card.addWidget(description)
            panel.layout().addWidget(card)
        if not conditions:
            panel.layout().addWidget(QtWidgets.QLabel("This plugin instance has no module conditions."))

        buttons = QDataDialogButtonBox(QtWidgets.QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)


class PluginMappingDialog(QtWidgets.QDialog):
    def __init__(self, plugin, parent=None):
        super().__init__(parent)
        self.setAttribute(QtCore.Qt.WidgetAttribute.WA_DeleteOnClose)
        self.setWindowTitle(f"{plugin.name} Plugin Inputs")
        self.resize(1000, 650)
        self.model = plugin_input_view_model(plugin, shared_state.plugins_tab_guid)

        layout = QtWidgets.QVBoxLayout(self)
        splitter = QtWidgets.QSplitter()
        layout.addWidget(splitter, 1)
        left = QtWidgets.QWidget()
        left_layout = QtWidgets.QVBoxLayout(left)
        splitter.addWidget(left)
        self._filter_widget = PluginInputFilterWidget(self.model, left)
        left_layout.addWidget(self._filter_widget)
        scroll, panel = _configuration_scroll_area()
        self.mapping_layout = panel.layout()
        splitter.addWidget(scroll)
        splitter.setSizes([300, 700])
        self.view = PluginInputListView(
            parent=left,
            device_guid=shared_state.plugins_tab_guid,
            model=self.model,
            name=plugin.name,
            selection_changed_handler=self._selection_changed,
        )
        left_layout.addWidget(self.view, 1)
        left_layout.addWidget(PaginationWidget(self.view))

        def apply_filter():
            index = self._filter_widget.apply(self.view)
            if index < 0:
                self._selection_changed(None, None)
            else:
                self.view.selectItemAt(index, force=True)

        self._filter_widget.changed.connect(apply_filter)
        close = QDataPushButton("Close", clicked=self.reject, parent=self)
        layout.addWidget(getHContainer(close, left_stretch=True, auto_size=True, widget_only=True))
        self.view.redraw(force=True)
        apply_filter()

    def _selection_changed(self, old_widget, widget, emit=True):
        clear_layout(self.mapping_layout)
        if widget is not None:
            mapping = InputItemMappingWidget(widget.input_item, spacer_height=0)
            self.mapping_layout.addWidget(mapping)
            mapping.create_ui()

    def done(self, result):
        self._filter_widget.cancel_pending()
        clear_layout(self.mapping_layout)
        self.view._cleanup_ui()
        super().done(result)


def _plugin_osc_bindings(profile, *, exclude=None, drafts=None):
    """Yield the owner, OSC address, and configured OSC input key for each trigger."""
    osc_type = InputType.to_string(InputType.OpenSoundControl)
    for plugin in profile.plugins:
        for instance in plugin.instances:
            if instance.plugin_module is None:
                load_plugin_instance(instance)
            module = instance.plugin_module
            if module is not None:
                for trigger in module.triggers.values():
                    if drafts is not None:
                        trigger = drafts.get(trigger, trigger)
                    if trigger is not exclude:
                        binding = trigger.binding
                        key = binding.identifier if binding is not None and binding.event_type == InputType.OpenSoundControl else None
                        yield f"{instance.name} / {trigger.name}", trigger.osc_address, key
            elif instance.plugin_xml is not None:
                for node in instance.plugin_xml.findall("triggers/trigger"):
                    key = node.get("code") if node.get("type") == osc_type else None
                    yield f"{instance.name} / {node.get('name')}", node.get("osc-address"), key


def find_plugin_osc_address_conflict(profile, address, *, exclude=None, drafts=None):
    address = (address or "").strip().casefold()
    if address:
        for owner, other_address, _ in _plugin_osc_bindings(profile, exclude=exclude, drafts=drafts):
            if (other_address or "").strip().casefold() == address:
                return owner
    return None


def _find_osc_device_address_conflict(profile, address):
    device = profile.getDeviceNode(shared_state.osc_tab_guid)
    if device is not None:
        for mode_name, mode in device.modes.items():
            for item in mode.config.get(InputType.OpenSoundControl, {}).values():
                if not item.is_telemetry and (item.message or "").strip().casefold() == address:
                    return f"OSC device ({mode_name})"
    return None


def warn_osc_conflict(command, owner, parent):
    MessageBoxWarning("OSC Input Conflict", f"OSC command {command!r} is already used by {owner}. Choose a unique OSC command.", parent=parent)


class PluginOscAddressEdit(QLineEdit):
    """Edit a trigger's OSC address in either binding dialog."""

    def __init__(self, profile, parent=None, *, drafts=None):
        super().__init__(parent=parent)
        self._profile = profile
        self._drafts = drafts
        self._trigger = None
        self.setToolTip("Send 1 to press and 0 to release. Clear the field to restore the default address.")
        self.editingFinished.connect(self.save_address)

    def set_trigger(self, trigger):
        if trigger is self._trigger:
            return
        self.save_address()
        self._trigger = trigger
        self.setText(trigger.osc_address)

    def save_address(self):
        trigger = self._trigger
        if trigger is None or self.text() == trigger.osc_address:
            return True
        try:
            address = normalize_trigger_address(self.text())
        except ValueError as error:
            QtWidgets.QToolTip.showText(self.mapToGlobal(self.rect().bottomLeft()), str(error), self)
            self.setText(trigger.osc_address)
            return False

        command = address or trigger.default_osc_address
        if command and command != trigger.osc_address:
            owner = _find_osc_device_address_conflict(self._profile, command) or find_plugin_osc_address_conflict(
                self._profile,
                command,
                exclude=trigger,
                drafts=self._drafts,
            )
            if owner:
                self.setText(trigger.osc_address)
                warn_osc_conflict(command, owner, self)
                return False
        trigger.osc_address = address
        self.setText(trigger.osc_address)
        return True


class PluginOscBindingsDialog(QtWidgets.QDialog):
    """List the plugin-owned inputs on the OSC device."""

    def __init__(self, profile, parent=None):
        super().__init__(parent)
        self._drafts = {}
        self._editors = []
        self.setWindowTitle("Plugin OSC Bindings")
        self.resize(650, 340)
        layout = QtWidgets.QVBoxLayout(self)
        scroll, panel = _configuration_scroll_area()
        layout.addWidget(scroll, 1)
        form = QtWidgets.QFormLayout()
        panel.layout().addLayout(form)
        for plugin in profile.plugins:
            for instance in plugin.instances:
                load_plugin_instance(instance)
                module = instance.plugin_module
                if module is None:
                    continue
                for trigger in module.triggers.values():
                    draft = copy(trigger)
                    self._drafts[trigger] = draft
                    editor = PluginOscAddressEdit(profile, panel, drafts=self._drafts)
                    editor.set_trigger(draft)
                    self._editors.append(editor)
                    label = QLabel(f"{module.name} ({instance.name}) / {trigger.name}")
                    label.setTextFormat(QtCore.Qt.TextFormat.PlainText)
                    form.addRow(label, editor)
        if not form.rowCount():
            panel.layout().addWidget(QLabel("No plugin bindings in this profile."))
        buttons = QDataDialogButtonBox(QtWidgets.QDialogButtonBox.StandardButton.Ok | QtWidgets.QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def done(self, result):
        if result == QtWidgets.QDialog.DialogCode.Accepted:
            if not all(editor.save_address() for editor in self._editors):
                return
            for trigger, draft in self._drafts.items():
                trigger._osc_address = draft._osc_address
        super().done(result)


class PluginTriggerDialog(QtWidgets.QDialog):
    _input_received = QtCore.Signal(object)

    def __init__(self, plugin, parent=None):
        super().__init__(parent)
        self.setAttribute(QtCore.Qt.WidgetAttribute.WA_DeleteOnClose)
        self.setWindowTitle(f"{plugin.name} Trigger Bindings")
        self.resize(760, 420)
        self.plugin = plugin
        self._drafts = {trigger: copy(trigger) for trigger in plugin.triggers.values()}
        listener = event_handler.EventListener()
        self._input_signals = (listener.joystick_event_ui, listener.osc_event, listener.midi_event)
        self._listening = False
        self._input_received.connect(self._input_detected, QtCore.Qt.ConnectionType.QueuedConnection)
        layout = QtWidgets.QVBoxLayout(self)
        splitter = QtWidgets.QSplitter()
        layout.addWidget(splitter, 1)
        self.triggers = QtWidgets.QListWidget()
        for name in plugin.triggers:
            self.triggers.addItem(name)
        splitter.addWidget(self.triggers)

        right = QtWidgets.QWidget()
        form = QtWidgets.QFormLayout(right)
        splitter.addWidget(right)
        splitter.setSizes([250, 510])
        self.description = QLabel("")
        self.description.setWordWrap(True)
        form.addRow(self.description)
        self.binding = QLabel("")
        self.binding.setWordWrap(True)
        self.binding_keys = QKeyboardKeysWidget()
        form.addRow("Current binding:", getHContainer([self.binding, self.binding_keys], widget_only=True))
        self.osc_address = None
        if Configuration().startup_osc_enabled:
            self.osc_address = PluginOscAddressEdit(plugin.profile, self, drafts=self._drafts)
            form.addRow("OSC address", self.osc_address)
        self.mode = QDataComboBox(parent=right, auto_adjust=False)
        self.mode.addItem("All modes", None)
        for mode in plugin.profile.mode_list():
            if mode != shared_state.master_mode:
                self.mode.addItem(mode, mode)
        self.mode.currentIndexChanged.connect(self._change_mode)
        form.addRow("Mode", self.mode)
        self.device_widget = QDataComboBox(parent=right, auto_adjust=False)
        self.device_widget.addItem("Keyboard", None)
        self.device_widget.addItem("OSC", shared_state.osc_tab_guid)
        self.device_widget.addItem("MIDI", shared_state.midi_tab_guid)
        devices = joystick_handling.getValidJoystickDevicesMap().values()
        for device in sorted(devices, key=lambda item: item.name.casefold()):
            if not device.connected or device.disabled or not device.button_count:
                continue
            if device.device_type in (DeviceType.VJoy, DeviceType.Maestro) and device.is_virtual and not plugin.profile.settings.getVirtualAsInput(device):
                continue
            self.device_widget.addItem(device.name, device.device_guid)
        form.addRow("Device", self.device_widget)
        self.inputs = QDataComboBox(parent=right, auto_adjust=False)
        form.addRow("Input", self.inputs)
        self.keyboard_input_widget = KeyboardInputWidget(self._current_keys, allow_mouse=False, parent=self)
        self.keyboard_input_widget.listen_button.hide()
        self.keyboard_input_widget.keys_selected.connect(self._key_selected)
        self.listen_button = Buttons.getListenWidget(
            tooltip="Detect a joystick or gamepad button, OSC input, or MIDI input",
        )
        self.listen_button.clicked.connect(self._toggle_listen)
        self.assign_widget = QDataPushButton("Set Binding", clicked=self._assign, parent=right, tooltip="Assign the selected binding")
        self.clear_widget = QDataPushButton(
            "Clear Binding", clicked=lambda: self._update_binding(None), parent=right, icon="mdi.delete", tooltip="Clear (unassign) the current binding"
        )

        form.addRow(getHContainer([self.keyboard_input_widget, self.listen_button, self.assign_widget, self.clear_widget], widget_only=True))
        self.hint_widget = QLabel("")
        self.hint_widget.setWordWrap(True)
        form.addRow(self.hint_widget)
        info_box = QInfoBox(
            "State, voice and other specialized inputs can use the Map to OSC feature to trigger the OSC command above to trigger this binding."
        )
        form.addRow(info_box)
        self.device_widget.currentIndexChanged.connect(self._load_device)
        self.triggers.currentRowChanged.connect(self._show_trigger)
        self.triggers.setCurrentRow(0)
        self._load_device()
        buttons = QDataDialogButtonBox(QtWidgets.QDialogButtonBox.StandardButton.Ok | QtWidgets.QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    @property
    def trigger(self):
        return self._drafts[self.plugin.triggers[self.triggers.currentItem().text()]]

    def _show_trigger(self):
        self._stop_listen()
        trigger = self.trigger
        self.description.setText(trigger.description or "")
        keys = trigger.keyboard_keys()
        # Use the same text fallback as the Keyboard device for long chords.
        show_keycaps = 0 < len(keys) < 8
        self.binding_keys.setKeys(keys if show_keycaps else [])
        self.binding_keys.setVisible(show_keycaps)
        self.binding.setVisible(not show_keycaps)
        if not show_keycaps:
            self.binding.setText(trigger.display_name())
        if self.osc_address is not None:
            self.osc_address.set_trigger(trigger)
        with QtCore.QSignalBlocker(self.mode):
            index = self.mode.findData(trigger.mode)
            if index < 0:
                self.mode.addItem(trigger.mode, trigger.mode)
                index = self.mode.count() - 1
            self.mode.setCurrentIndex(index)
        self.clear_widget.setEnabled(trigger.binding is not None)

    def _change_mode(self):
        self.trigger.mode = self.mode.currentData()

    def _device_inputs(self, guid):
        if guid in (shared_state.osc_tab_guid, shared_state.midi_tab_guid):
            input_type = InputType.OpenSoundControl if guid == shared_state.osc_tab_guid else InputType.Midi
            device = self.plugin.profile.getDeviceNode(guid)
            entries = {}
            if device:
                for mode in device.modes.values():
                    for item in mode.config.get(input_type, {}).values():
                        if not item.is_axis and item.input_id.message_key:
                            entries.setdefault(item.input_id.message_key, item)
            for item in sorted(entries.values(), key=lambda item: item.display_name.casefold()):
                yield (
                    item.display_name,
                    event_handler.Event(
                        event_type=input_type,
                        device_guid=guid,
                        identifier=item.input_id,
                    ),
                )
        elif guid is not None:
            device = joystick_handling.getDevice(guid)
            if device is not None:
                for button_id in device.get_button_input_ids():
                    yield (
                        device.get_button_name(button_id),
                        event_handler.Event(
                            event_type=InputType.JoystickButton,
                            device_guid=guid,
                            identifier=button_id,
                        ),
                    )

    def _load_device(self):
        self._stop_listen()
        self.inputs.clear()
        guid = self.device_widget.currentData()
        self.inputs.setVisible(guid is not None)
        self.keyboard_input_widget.setVisible(guid is None)
        self.assign_widget.setVisible(guid is not None)
        for label, event in self._device_inputs(guid):
            self.inputs.addItem(label, event)
        self.assign_widget.setEnabled(self.inputs.count() > 0)
        self._show_listen_hint()

    def _show_listen_hint(self):
        if self._listening:
            self.hint_widget.setText("Press a joystick or gamepad button, or send a configured OSC or MIDI trigger.")
        elif self.device_widget.currentData() in (shared_state.osc_tab_guid, shared_state.midi_tab_guid) and not self.inputs.count():
            self.hint_widget.setText("Add a button, trigger, or on-change input in the device tab first.")
        else:
            self.hint_widget.clear()

    def _toggle_listen(self):
        if self._listening:
            self._stop_listen()
            return
        self._listening = True
        for signal in self._input_signals:
            signal.connect(self._queue_input)
        self.listen_button.setText("Cancel Listen")
        self.keyboard_input_widget.setEnabled(False)
        self._show_listen_hint()

    def _stop_listen(self):
        if self._listening:
            self._listening = False
            for signal in self._input_signals:
                signal.disconnect(self._queue_input)
            self.listen_button.setText("Listen")
            self.keyboard_input_widget.setEnabled(True)
            self._show_listen_hint()

    @staticmethod
    def _input_key(event):
        return event.event_type, getattr(event.identifier, "message_key", event.identifier)

    def _queue_input(self, event):
        self._input_received.emit(event)

    @QtCore.Slot(object)
    def _input_detected(self, event):
        if not self._listening or not event.is_pressed or event.is_axis:
            return
        if event.event_type not in (InputType.JoystickButton, InputType.OpenSoundControl, InputType.Midi):
            return
        guid = normalize_guid(event.device_guid)
        for device_index in range(1, self.device_widget.count()):
            selected_guid = self.device_widget.itemData(device_index)
            if normalize_guid(selected_guid) != guid:
                continue
            key = self._input_key(event)
            for input_index, (_, binding) in enumerate(self._device_inputs(selected_guid)):
                if self._input_key(binding) == key:
                    self._stop_listen()
                    self.device_widget.setCurrentIndex(device_index)
                    self.inputs.setCurrentIndex(input_index)
                    self._update_binding(binding)
                    return
            return

    def keyPressEvent(self, event):
        if self._listening and event.key() == QtCore.Qt.Key.Key_Escape:
            self._stop_listen()
            event.accept()
            return
        super().keyPressEvent(event)

    def done(self, result):
        self._stop_listen()
        if result == QtWidgets.QDialog.DialogCode.Accepted:
            if self.osc_address is not None and not self.osc_address.save_address():
                return
            for trigger, draft in self._drafts.items():
                trigger.binding = draft.binding
                trigger.label = draft.label
                trigger.mode = draft.mode
                trigger._osc_address = draft._osc_address
        super().done(result)

    def _assign(self):
        self._update_binding(self.inputs.currentData())

    def _current_keys(self):
        return self.trigger.keyboard_keys()

    def _key_selected(self, keys):
        primary = keyboard.KeyMap.get_latched_key(keys)
        event = None
        if primary is not None:
            event = event_handler.Event(
                event_type=InputType.Keyboard,
                device_guid=shared_state.keyboard_tab_guid,
                identifier=primary,
                virtual_code=primary.virtual_code,
            )
        self._update_binding(event)

    def _update_binding(self, event):
        if event is not None and event.event_type == InputType.OpenSoundControl:
            _, key = self._input_key(event)
            command = key.partition(" ")[0]
            for owner, address, other_key in _plugin_osc_bindings(self.plugin.profile, exclude=self.trigger, drafts=self._drafts):
                if other_key == key or (address and address.strip().casefold() == command.casefold()):
                    warn_osc_conflict(command, owner, self)
                    return
        self.trigger.bind(event)
        self._show_trigger()


class PluginTrigger:
    """A press binding and the plugin callback associated with it."""

    def __init__(self, name, description, tooltip, callback, *, default_osc_address=""):
        self.name = name
        self.description = description
        self.tooltip = tooltip
        self.callback = callback
        self.binding = None
        self.mode = None
        self.label = None
        self.default_osc_address = default_osc_address
        self._osc_address = ""

    @property
    def osc_address(self):
        return self._osc_address or self.default_osc_address

    @osc_address.setter
    def osc_address(self, address):
        self._osc_address = normalize_trigger_address(address)

    def bind(self, event):
        if event is None:
            self.binding = None
            self.label = None
            return
        input_type = event.event_type
        if input_type == InputType.KeyboardLatched:
            input_type = InputType.Keyboard
        if input_type not in BINDING_TYPES:
            raise ValueError(f"Unsupported plugin trigger input: {input_type}")
        identifier = event.identifier
        extra_keys = (event.extra_data or {}).get("plugin_chord_keys", ())
        virtual_code = event.virtual_code
        self.label = None
        if input_type in (InputType.OpenSoundControl, InputType.Midi):
            self.label = getattr(identifier, "display_name", None)
            identifier = getattr(identifier, "message_key", identifier)
        elif input_type == InputType.Keyboard and isinstance(identifier, keyboard.Key):
            extra_keys = tuple(key.index_tuple() for key in identifier.latched_keys)
            virtual_code = identifier.virtual_code
            identifier = identifier.index_tuple()
        self.binding = event_handler.Event(
            event_type=input_type,
            device_guid=event.device_guid,
            identifier=identifier,
            virtual_code=virtual_code,
            extra_data={"plugin_chord_keys": extra_keys},
        )

    def keyboard_keys(self):
        event = self.binding
        if event is None or event.event_type != InputType.Keyboard:
            return []
        keys = (keyboard.key_from_code(*key_id) for key_id in (event.identifier, *event.extra_data["plugin_chord_keys"]))
        return keyboard.sort_keys([key for key in keys if key is not None])

    def display_name(self):
        if self.binding is None:
            return "Unbound"
        event = self.binding
        if event.event_type == InputType.Keyboard:
            return " + ".join(key.name for key in self.keyboard_keys()) or str(event.identifier)
        if event.event_type in (InputType.OpenSoundControl, InputType.Midi):
            return self.label or str(event.identifier)
        device = joystick_handling.getDevice(event.device_guid)
        button = device.get_button_name(event.identifier) if device else f"Button {event.identifier}"
        return f"{device.name if device else event.device_guid} {button}"

    def to_xml(self, parent):
        node = etree.SubElement(parent, "trigger", name=self.name)
        if self._osc_address and self._osc_address != self.default_osc_address:
            node.set("osc-address", self._osc_address)
        if self.mode:
            node.set("mode", self.mode)
        if self.label:
            node.set("label", self.label)
        if self.binding is not None:
            event = self.binding
            node.set("device-guid", str(event.device_guid))
            node.set("type", InputType.to_string(event.event_type))
            if event.event_type == InputType.Keyboard:
                code, extended = event.identifier
                node.set("code", str(code))
                node.set("extended", str(extended))
                for scan_code, is_extended in event.extra_data["plugin_chord_keys"]:
                    etree.SubElement(node, "key", code=str(scan_code), extended=str(is_extended))
            else:
                node.set("code", str(event.identifier))

    def from_xml(self, node):
        self.bind(None)
        self.mode = node.get("mode")
        self._osc_address = ""
        try:
            self.osc_address = node.get("osc-address", "")
        except ValueError:
            syslog.warning("Invalid OSC address for plugin trigger %s", self.name)
        if "type" not in node.attrib:
            return
        input_type = InputType.to_enum(node.get("type"))
        code = node.get("code")
        extra_keys = ()
        if input_type in (InputType.Keyboard, InputType.KeyboardLatched):
            identifier = (int(code), read_bool(node, "extended", False))
            extra_keys = tuple((int(child.get("code")), read_bool(child, "extended", False)) for child in node.findall("key"))
        elif input_type == InputType.JoystickButton:
            identifier = int(code)
        else:
            identifier = code
        self.bind(
            event_handler.Event(
                event_type=input_type,
                device_guid=parse_guid(node.get("device-guid")),
                identifier=identifier,
                extra_data={"plugin_chord_keys": extra_keys},
            )
        )
        self.label = node.get("label")

    def execute(self):
        return self.callback(self.name)


class PluginWebPanel:
    """ base class for plugin defined web panels """
    def __init__(self, name, prefix, handler, post_handler, widget, *, list_in_index=True):
        self.name = name
        self.prefix = prefix
        self.handler = handler
        self.post_handler = post_handler
        self.widget = widget
        self.list_in_index = list_in_index
        self.mounted_prefix = None

    def mount(self, fallback_prefix):
        from gremlin.ui.obs_overlay.websocket_server import register_http_get_mount

        if self.mounted_prefix:
            return
        for prefix in (self.prefix or fallback_prefix, fallback_prefix):
            if register_http_get_mount(
                prefix, self.handler, page_name=self.name if self.list_in_index else None, post_handler=self.post_handler, replace=False
            ):
                self.mounted_prefix = prefix
                return
        raise ValueError(f"Web panel is already mounted: {self.name}")

    def unmount(self):
        from gremlin.ui.obs_overlay.websocket_server import unregister_http_get_mount

        if self.mounted_prefix:
            unregister_http_get_mount(self.mounted_prefix, self.handler)
            self.mounted_prefix = None


class AbstractPluginModule:
    """Base class for a GEX plugin module - supports registration of triggers, inputs, telemetry, input viewer widgets and web panels"""

    name = "<plugin_name>"  # plugin name - must be unique
    description = ""  # optional plugin description
    version = "<plugin_version>"  # plugin version string, e.g., "1.0.0"
    TAG = "PLUGIN"  # tag for persistence - must be unique
    live_axis_preview = False

    def __init__(self, profile=None, *, instance_id=None, singleton=True):
        """Initialize the plugin module instance.

        :params profile: The profile this plugin instance belongs to.
        :params instance_id: Unique identifier for this plugin instance.
        :params singleton: (optional) Whether this plugin should have a single instance per profile.
        """
        self.profile = profile if profile is not None else shared_state.current_profile
        self.id = gremlin.user_plugin.plugin_instance_id(instance_id)
        self.model = pluginInputItemListModel(self.profile)
        self.triggers = {}
        self.panels = {}
        self.input_viewers = {}
        self.web_panels = []
        self._web_events = None
        self._telemetry_host = None
        self._telemetry_sources = {}
        self._telemetry_events = None
        self._inputs = {}
        self._input_handlers = {}
        self._input_device = dinput.DeviceSummary()
        self._input_device.device_guid = self._input_device_guid()
        self._input_device.device_type = DeviceType.PluginDevice
        self._input_device.device_category = DeviceCategory.Special
        self._input_device.name = self.name
        plugin_class = type(self)
        description = plugin_class.description or plugin_class.__doc__ or ""
        self._input_device.data["plugin_description"] = cleandoc(description)
        self._input_device.setConnected(True)
        self._module_conditions = ModuleConditionRegistry()
        self._module_conditions_attached = False
        self._singleton: bool = singleton  # true if the plugin is intended to have a single instance per profile

    @property
    def singleton(self):
        """Return True if the plugin is intended to have a single instance per profile (only allow one copy)."""
        return self._singleton

    @property
    def input_device(self):
        """Return a tab summary when the plugin has registered mappable inputs."""
        return self._input_device if self._inputs else None

    def _input_device_guid(self):
        return dinput.GUID(uuid5(UUID(self.id), "gex:plugin-input-device"))

    @property
    def registered_conditions(self):
        """Return a snapshot of the module conditions registered by this instance."""
        return self._module_conditions.entries()

    def on_added(self):
        """Called when the user adds this plugin to a profile."""

    def on_loaded(self):
        """Called after the plugin's profile settings have been restored."""

    def register_telemetry(self):
        """Override to declare telemetry points after profile settings have been restored."""

    @property
    def telemetry_module(self) -> TelemetryModule | None:
        return self._telemetry_host.handler if self._telemetry_host else None

    @property
    def telemetry_module_path(self) -> str:
        return self._telemetry_host.path if self._telemetry_host else ""

    @property
    def telemetry_module_error(self) -> str:
        return self._telemetry_host.error if self._telemetry_host else ""

    def registerTelemetryModule(self, path: str | os.PathLike | None) -> TelemetryModule | None:
        """Select a trusted local Python handler, or pass None to remove it."""
        from gremlin.telemetry.module import TelemetryModuleHost

        if shared_state.is_running and self.profile is shared_state.current_profile:
            raise RuntimeError("Stop the profile before changing its telemetry module.")
        host = None
        if path:
            filename = os.path.abspath(os.path.expanduser(os.fspath(path)))
            node = etree.Element(TelemetryModuleHost.TAG)
            if self._telemetry_host and filename == self.telemetry_module_path:
                node = self._telemetry_host.serialize()
            node.set("file-name", filename)
            host = TelemetryModuleHost(self, node)
            host.load(selected=True, data=self.profile)
        if self._telemetry_host:
            self._telemetry_host.stop()
        self._telemetry_host = host
        if host and (host.handler.button_inputs or host.handler.axis_inputs):
            event_handler.EventListener().refresh_devices.emit()
        return self.telemetry_module

    def _register_module_inputs(self, handler):
        """Validate the complete declaration before adding any profile inputs."""
        pending = {}
        for labels, kind in ((handler.button_inputs, InputType.JoystickButton),
                             (handler.axis_inputs, InputType.JoystickAxis)):
            for key, label in labels.items():
                if not key.startswith("module:") or not key[7:] or not isinstance(label, str) or not label.strip():
                    raise ValueError("Telemetry inputs need a module:<key> identifier and a display name.")
                existing = self._inputs.get(key)
                if key in pending or (existing and existing[0].input_type != kind):
                    raise ValueError(f"Conflicting telemetry input types for {key}")
                pending[key] = (label, kind)
        for key, (label, kind) in pending.items():
            if key not in self._inputs:
                self.registerInputItem(label, input_key=key, input_type=kind)

    def registerTelemetrySource(
        self,
        module: str,
        *,
        commands: Iterable[TelemetryCommand],
        module_name: str | None = None,
        max_age: float = 2.0,
        on_change: TelemetryChangeHandler | None = None,
    ) -> PluginTelemetrySource:
        """Register read-only telemetry points and return their publisher.

        Each command uses an address of the form /module/path. The catalog is
        available in design mode and is released when this plugin is unloaded.
        on_change(command, old_args, new_args) runs on the publishing thread.
        """
        if module in self._telemetry_sources:
            raise ValueError(f"Plugin already registered telemetry namespace {module!r}")
        source = PluginTelemetrySource(module, commands=commands, module_name=module_name, max_age=max_age, on_change=on_change)
        self._telemetry_sources[module] = source
        if self._telemetry_events is None:
            self._telemetry_events = event_handler.EventListener()
            self._telemetry_events.profile_unloaded.connect(self._close_telemetry_sources)
            self._telemetry_events.shutdown.connect(self._close_telemetry_sources)
        if self._telemetry_host:
            self._telemetry_host.attach(source)
        return source

    def registerTelemetryHandler(self, module: str, callback: TelemetryChangeHandler) -> Callable[[], None]:
        """Observe this instance's source until unsubscribed or the source closes."""
        return self._telemetry_sources[module].register_change_handler(callback)

    def _close_telemetry_sources(self):
        if self._telemetry_host:
            self._telemetry_host.disconnect_sources()
        if self._telemetry_events is not None:
            self._telemetry_events.profile_unloaded.disconnect(self._close_telemetry_sources)
            self._telemetry_events.shutdown.disconnect(self._close_telemetry_sources)
            self._telemetry_events = None
        for source in self._telemetry_sources.values():
            source.close()
        self._telemetry_sources.clear()

    def register_conditions(self):
        """Override to register module conditions after profile settings have been restored."""

    def registerCondition(self, condition_id: str, name: str, callback: Callable[[], bool], description: str = ""):
        """Register a plugin condition the profile can evaluate at runtime."""
        entry = self._module_conditions.register(condition_id, name, callback, description)
        return self._publish_module_condition(entry)

    def registerConditionInputs(self, condition_id, name, inputs, description=""):
        """Register a callable returning the current inputs keyed by stable profile IDs."""
        entry = self._module_conditions.register_inputs(condition_id, name, inputs, description)
        return self._publish_module_condition(entry)

    def registerPresenceCondition(self, condition_id: str, name: str, description: str = ""):
        """Register a condition true while any instance of the plugin is in the profile."""
        entry = self._module_conditions.register_presence(condition_id, name, description)
        return self._publish_module_condition(entry)

    def _publish_module_condition(self, entry):
        if self._module_conditions_attached:
            try:
                self.profile.module_conditions.add_entries((entry,))
            except ValueError:
                self._module_conditions.discard(entry)
                raise
        return entry

    def unregisterCondition(self, condition_id: str):
        """unregister a module condition by its ID"""
        entry = self._module_conditions.unregister(condition_id)
        if entry is not None and self._module_conditions_attached:
            self.profile.module_conditions.discard(entry)
        return entry is not None

    def _attach_module_conditions(self):
        self.profile.module_conditions.add_entries(self._module_conditions.entries())
        self._module_conditions_attached = True

    def registerTrigger(
        self,
        trigger_name: str,
        description: str | None = None,
        tooltip: str | None = None,
        callback: Callable[[str], bool] | None = None,
    ):
        """Add a bindable press trigger.

        The callback receives the registered name and returns whether it handled the trigger.
        """
        if not callable(callback):
            raise TypeError("A plugin trigger requires a callable")
        if not trigger_name or trigger_name in self.triggers:
            raise ValueError(f"Invalid or duplicate trigger name: {trigger_name!r}")
        plugin_segment = re.sub(r"[^a-z0-9_-]+", "-", self.name.casefold()).strip("-") or "plugin"
        trigger_segment = re.sub(r"[^a-z0-9_-]+", "-", trigger_name.casefold()).strip("-") or "trigger"
        trigger = PluginTrigger(
            trigger_name,
            description,
            tooltip,
            callback,
            default_osc_address=f"/plugin/{plugin_segment}/{trigger_segment}",
        )
        self.triggers[trigger_name] = trigger
        return trigger

    def registerInputItem(
        self,
        name: str,
        mode: str = "master",
        description: str | None = None,
        tooltip: str | None = None,
        callback: Callable[[str], bool] | None = None,
        *,
        input_type: InputType = InputType.JoystickButton,
        input_key: str | None = None,
    ) -> pluginInputItem:
        """Expose a mappable button or axis. Master applies in every mode.

        An optional stable input key separates the saved identifier from the display name.

        An optional button callback receives the input name and can cancel its pulse.
        """
        if input_type not in (InputType.JoystickButton, InputType.JoystickAxis):
            raise ValueError("Plugin inputs must be buttons or axes")
        if callback is not None and input_type == InputType.JoystickAxis:
            raise TypeError("Only plugin buttons accept an input callback")
        key = input_key if input_key is not None else name
        if not name or not key or key in self._inputs:
            raise ValueError(f"Invalid or duplicate plugin input key: {key!r}")
        if callback is not None and not callable(callback):
            raise TypeError("A plugin input callback must be callable")
        mode = shared_state.master_mode if mode == "master" else mode
        mode_node = self.profile.getModeNode(
            shared_state.plugins_tab_guid,
            mode,
            is_system=mode == shared_state.master_mode,
            autocreate=True,
        )
        item = pluginInputItem(mode_node, self._input_id(key), self.name, name, description, tooltip, input_type)
        item.plugin_device_guid = self._input_device.device_guid
        item.live_axis_preview = self.live_axis_preview
        mode_node.addInputItem(item)
        self._inputs[key] = (item, callback)
        self.model.add(item)
        return item

    def registerInputHandler(self, callback: Callable[[pluginInputItem, event_handler.Event], None], *, input_key: str | None = None) -> Callable[[], None]:
        """Observe (item, event) for active button edges and axis samples. Return an unsubscribe function."""
        if not callable(callback):
            raise TypeError("A plugin input handler must be callable")
        item = self._inputs[input_key][0] if input_key is not None else None
        token = object()
        self._input_handlers[token] = (item, callback)

        def unsubscribe() -> None:
            self._input_handlers.pop(token, None)

        return unsubscribe

    def _emit_input_event(self, item: pluginInputItem, event: event_handler.Event) -> None:
        for target, callback in tuple(self._input_handlers.values()):
            if target is None or target is item:
                try:
                    callback(item, event)
                except Exception:
                    syslog.exception("Plugin %s input handler failed for %s", self.name, item.plugin_input_name)
        event_handler.EventListener().virtual_event.emit(event)

    def _input_id(self, name):
        return uuid5(UUID(self.id), name).int

    @property
    def bitfocus(self):
        """Access the current profile's shared Companion pages and feedback controller."""
        return self.profile.bitfocus

    def registerInputViewerWidget(self, name: str, factory: Callable[[], QtWidgets.QWidget]):
        """Offer a named viewer. The factory creates a fresh widget on the UI thread when selected.

        The viewer owns the widget and calls its optional unhook() before removing it.
        """
        name = name.strip()
        if not name or name in self.input_viewers:
            raise ValueError(f"Invalid or duplicate input viewer name: {name!r}")
        if not callable(factory):
            raise TypeError("An input viewer requires a widget factory")
        self.input_viewers[name] = factory
        event_handler.EventListener().plugin_viewers_changed.emit()

    def registerPanelWidget(self, name: str | None, widget: QtWidgets.QWidget):
        """Add a configuration widget. Widgets may implement to_xml and from_xml."""
        if not isinstance(widget, QtWidgets.QWidget):
            raise TypeError("A plugin configuration panel must be a QWidget")
        if name in self.panels or widget in self.panels.values():
            raise ValueError(f"Duplicate plugin panel: {name!r}")
        self.panels[name] = widget
        return widget

    def registerWebPanel(self, name, widget=None, *, prefix=None, handler, post_handler=None, list_in_index=True):
        """Register an HTTP page with optional JSON POST and an optional embedded view.

        Handlers run on the GEX web server threads. GET receives the relative
        path, POST receives the path and JSON object. Return status, bytes and MIME type.
        Set list_in_index=False for an alias to a page already in the web index.
        """
        if widget is not None:
            from PySide6.QtWebEngineWidgets import QWebEngineView

            if not isinstance(widget, QWebEngineView):
                raise TypeError("An embedded web panel must be a QWebEngineView")
        if not callable(handler) or (post_handler is not None and not callable(post_handler)):
            raise TypeError("A plugin web panel requires a GET handler and an optional POST handler")
        name = name or self.name
        if any(page.name == name for page in self.web_panels):
            raise ValueError(f"Duplicate plugin web panel: {name}")
        panel = PluginWebPanel(name, prefix, handler, post_handler, widget, list_in_index=list_in_index)
        self.web_panels.append(panel)
        return panel

    def _mount_web_panels(self, *, on_demand=False):
        if not self.web_panels or self.profile is not shared_state.current_profile:
            return None
        from gremlin.ui.obs_overlay import OverlayManager

        config = Configuration()
        if not (config.startup_overlay_enabled and config.overlay_web_services_enabled):
            return None
        manager = OverlayManager()
        automatic = shared_state.is_running or config.overlay_web_server_in_design_mode
        if not (automatic or on_demand or manager.web_index_requested):
            return None
        try:
            url = manager.web_index_url(on_demand=on_demand and not automatic)
            if url and self._register_web_panels():
                return QtCore.QUrl(url)
        except Exception:
            syslog.exception("Could not start the web server for %s", self.name)
        return None

    def _register_web_panels(self):
        if self.profile is not shared_state.current_profile or not self.web_panels:
            return False
        if self._web_events is not None:
            return True
        try:
            for index, panel in enumerate(self.web_panels, 1):
                panel.mount(f"/plugin-{UUID(self.id).hex}-{index}/")
            self._web_events = event_handler.EventListener()
            self._web_events.profile_unloaded.connect(self._unmount_web_panels)
            self._web_events.shutdown.connect(self._unmount_web_panels)
            self._web_events.config_option_changed.connect(self._check_web_panels)
            return True
        except Exception:
            self._unmount_web_panels()
            syslog.exception("Could not mount web panels for %s", self.name)
            return False

    def _check_web_panels(self, *args):
        from gremlin.ui.obs_overlay import OverlayManager

        config = Configuration()
        if (
            not (config.startup_overlay_enabled and config.overlay_web_services_enabled)
            or not shared_state.is_running
            and not config.overlay_web_server_in_design_mode
            and not OverlayManager().web_index_requested
        ):
            self._unmount_web_panels()

    def _unmount_web_panels(self, *args):
        for panel in self.web_panels:
            panel.unmount()
        if self._web_events is not None:
            self._web_events.profile_unloaded.disconnect(self._unmount_web_panels)
            self._web_events.shutdown.disconnect(self._unmount_web_panels)
            self._web_events.config_option_changed.disconnect(self._check_web_panels)
            self._web_events = None

    def open_web_panel(self, panel, parent=None):
        """Open the specified web panel in a dialog or external browser."""
        url = self._mount_web_panels(on_demand=True)
        if url is None:
            MessageBoxWarning(
                panel.name, "The GEX Web server is unavailable. Check that Overlay and Web Services are enabled and the configured port is available."
            )
            return
        url = url.resolved(QtCore.QUrl(panel.mounted_prefix))
        if panel.widget is None:
            QtGui.QDesktopServices.openUrl(url)
            return
        dialog = QtWidgets.QDialog(parent)
        dialog.setWindowTitle(panel.name)
        dialog.resize(1000, 700)
        layout = QtWidgets.QVBoxLayout(dialog)
        layout.addWidget(panel.widget)
        panel.widget.setUrl(url)
        panel.widget.show()
        try:
            dialog.exec()
        finally:
            panel.widget.hide()
            panel.widget.setParent(None)
            dialog.deleteLater()

    def start(self):
        """Start this instance's runtime services. (override in subclass)"""

    def stop(self):
        """Stop this instance's runtime services. (override in subclass)"""

    def _start_runtime(self):
        try:
            self.start()
            self._mount_web_panels()
            if self._telemetry_host:
                self._telemetry_host.start()
        except Exception:
            syslog.exception("Could not start plugin %s", self.name)
            self._stop_runtime()
            self._unmount_web_panels()

    def _stop_runtime(self):
        if self._telemetry_host:
            self._telemetry_host.stop()
        try:
            self.stop()
        except Exception:
            syslog.exception("Could not stop plugin %s", self.name)
        finally:
            if not self.live_axis_preview:
                for item, _ in self._inputs.values():
                    if item.input_type == InputType.JoystickAxis:
                        item.setAxisValue(0.0)
            if self._web_events is not None and not Configuration().overlay_web_server_in_design_mode:
                from gremlin.ui.obs_overlay import OverlayManager

                if not OverlayManager().web_index_requested:
                    self._unmount_web_panels()

    def migrate_variables(self, variables):
        """Return the names of legacy profile variables consumed by this instance."""
        return ()

    def triggerInputItem(self, name: str) -> bool:
        """Emit a press and release so the input's configured containers can run."""
        item, callback = self._inputs[name]
        if item.input_type != InputType.JoystickButton:
            raise TypeError("Only plugin buttons can emit a pulse")
        if not self._input_is_active(item):
            return False
        if callback is not None and not callback(name):
            return False

        for pressed in (True, False):
            self._emit_button_state(item, pressed)
        return True

    def setButtonInputState(self, name: str, pressed: bool, *, extra_data=None) -> bool:
        """Emit either edge of a mappable button, including held buttons."""
        item, _ = self._inputs[name]
        if item.input_type != InputType.JoystickButton:
            raise TypeError("Only plugin buttons have a pressed state")
        if not self._input_is_active(item):
            return False
        self._emit_button_state(item, pressed, extra_data)
        return True

    def _emit_button_state(self, item, pressed, extra_data=None):
        event = event_handler.Event(
            event_type=item.input_type,
            device_guid=item.device_guid,
            identifier=item.input_id,
            mode=item.profile_mode,
            is_pressed=pressed,
            value=pressed,
            extra_data={**(extra_data or {}), "input_item": item},
        )
        self._emit_input_event(item, event)

    def setAxisInputValue(self, name: str, value: float) -> bool:
        """Emit a normalized axis sample to the input's mapped containers."""
        item, _ = self._inputs[name]
        if item.input_type != InputType.JoystickAxis:
            raise TypeError("Only plugin axes accept a numeric sample")
        if not isfinite(value) or not -1.0 <= value <= 1.0:
            raise ValueError("Plugin axis values must be finite and within [-1, 1]")
        active = self._input_is_active(item)
        preview = self.live_axis_preview and self.profile is shared_state.current_profile
        if not active and not preview:
            return False

        item.setAxisValue(value)
        curve = item.curve_data
        event = event_handler.Event(
            event_type=InputType.JoystickAxis,
            device_guid=item.device_guid,
            identifier=item.input_id,
            mode=item.profile_mode,
            is_axis=True,
            value=value,
            raw_value=value,
            curved_value=curve.curve_value(value) if curve is not None else value,
            extra_data={"input_item": item, "curved": curve is not None},
        )
        listener = event_handler.EventListener()
        if preview:
            listener.joystick_event_ui.emit(event)
        if active:
            self._emit_input_event(item, event)
        return True

    def _input_is_active(self, item):
        if not shared_state.is_running or self.profile is not shared_state.current_profile:
            return False
        if item.profile_mode == shared_state.master_mode:
            return True
        runtime_mode = event_handler.EventHandler().runtime_mode
        return item.profile_mode in self.profile.get_mode_ancestors(runtime_mode, include_self=True)

    def register_runtime(self, handler):
        if self._telemetry_host:
            self._telemetry_host.register_runtime()
        osc_enabled = Configuration().startup_osc_enabled
        for trigger in self.triggers.values():
            binding = trigger.binding
            if osc_enabled:
                handler.add_plugin_osc_trigger(trigger.osc_address, trigger.execute, trigger.mode)
                if binding is not None and binding.event_type == InputType.OpenSoundControl and binding.identifier == trigger.osc_address:
                    # The same address can be configured as both the alias and a device binding.
                    continue
            if binding is not None:
                handler.add_plugin_trigger(binding, trigger.execute, trigger.mode)

    def detach(self):
        """Remove the instance's services, outputs, and module conditions."""
        if self.input_viewers:
            self.input_viewers.clear()
            event_handler.EventListener().plugin_viewers_changed.emit()
        if self._telemetry_host:
            self._telemetry_host.stop()
        for entry in self._module_conditions.entries():
            self.unregisterCondition(entry.id)
        self._module_conditions_attached = False
        self._input_handlers.clear()
        self._close_telemetry_sources()
        self._unmount_web_panels()
        for item, _ in self._inputs.values():
            self.profile.removeInputItem(item)

    def to_xml(self, parent_node=None):
        """Save the registered trigger bindings, input mappings and panel data."""
        node = etree.Element(self.TAG, name=self.name, id=self.id)
        triggers = etree.SubElement(node, "triggers")
        for trigger in self.triggers.values():
            trigger.to_xml(triggers)

        inputs = etree.SubElement(node, "inputs")
        for name, (item, _) in self._inputs.items():
            if item.profile_mode != shared_state.master_mode and self.profile.get_mode_object(item.profile_mode) is None:
                continue
            mode_node = etree.SubElement(inputs, "mode", name=item.profile_mode)
            tag = InputType.to_string(item.input_type)
            entry = etree.SubElement(mode_node, tag, name=name)
            if name.startswith("module:"):
                entry.set("module-label", item.plugin_input_name)
            item.to_xml(entry)

        panels = etree.SubElement(node, "panels")
        for name, panel in self.panels.items():
            serialize = getattr(panel, "to_xml", None)
            if callable(serialize):
                payload = serialize()
                if payload is not None:
                    entry = etree.SubElement(panels, "panel")
                    if name is not None:
                        entry.set("name", name)
                    entry.append(payload)
        if self._telemetry_host:
            node.append(self._telemetry_host.serialize())
        if parent_node is not None:
            parent_node.append(node)
        return node

    def from_xml(self, node, data=None, extra_data: dict | None = None):
        """Restore profile data into this instance's registrations."""
        instance_id = gremlin.user_plugin.ensure_plugin_instance_id(node, self.id)
        if instance_id != self.id:
            self.detach()
            self.id = instance_id
            self._input_device.device_guid = self._input_device_guid()
            for name, (item, _) in self._inputs.items():
                item.plugin_device_guid = self._input_device.device_guid
                item.setInputId(self._input_id(name))
                item.parent.addInputItem(item)

        for entry in node.findall("triggers/trigger"):
            trigger = self.triggers.get(entry.get("name"))
            if trigger is not None:
                trigger.from_xml(entry)

        for entry in node.findall("inputs/mode/*"):
            key = entry.get("name", "")
            registered = self._inputs.get(key)
            # Restore action containers without trusting or executing a script.
            if not registered and key.startswith("module:") and entry.get("module-label"):
                for kind in (InputType.JoystickButton, InputType.JoystickAxis):
                    if entry.tag == InputType.to_string(kind):
                        self.registerInputItem(entry.get("module-label"), input_key=key, input_type=kind)
                        registered = self._inputs[key]
                        break
            if registered is not None:
                item, _ = registered
                if entry.tag != InputType.to_string(item.input_type):
                    continue
                mode = entry.getparent().get("name")
                if mode and mode != item.profile_mode and (mode == shared_state.master_mode or self.profile.get_mode_object(mode)):
                    self.profile.removeInputItem(item)
                    item.parent = self.profile.getModeNode(
                        item.device_guid,
                        mode,
                        is_system=mode == shared_state.master_mode,
                        autocreate=True,
                    )
                    item.parent.addInputItem(item)
                item.from_xml(entry, data, {**(extra_data or {}), "mode_object": item.parent})

        for entry in node.findall("panels/panel"):
            panel = self.panels.get(entry.get("name"))
            deserialize = getattr(panel, "from_xml", None)
            if callable(deserialize) and len(entry):
                deserialize(entry[0], data, extra_data)

        custom = node.find("telemetry-module")
        if custom is not None:
            from gremlin.telemetry.module import TelemetryModuleHost

            if self._telemetry_host:
                self._telemetry_host.stop()
            self._telemetry_host = TelemetryModuleHost(self, custom)
            try:
                self._telemetry_host.load(data=data, extra_data=extra_data)
            except Exception as error:
                self._telemetry_host.error = str(error)
                syslog.warning("Cannot load telemetry module %s: %s", self.telemetry_module_path, error)
