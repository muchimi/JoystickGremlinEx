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

import json
import logging
import os
import threading
import traceback
from collections.abc import Callable

from lxml import etree
from psygnal import Signal
from PySide6 import QtCore, QtGui, QtWidgets
from shiboken6 import Shiboken

import dinput
import gremlin
import gremlin.config
import gremlin.gamepad_handling
import gremlin.joystick_handling
import gremlin.profile_statistics
import gremlin.shared_state
import gremlin.singleton_decorator
import gremlin.ui.state_device
import gremlin.ui.ui_common
import gremlin.ui.virtual_keyboard
import gremlin.util
from gremlin.input_types import InputType
from gremlin.maestro_identity import joystick_number
from gremlin.types import EventSourceType, VisualizationType
from gremlin.ui.ui_common import (
    BaseDialogUi,
    Buttons,
    ConfirmBox,
    Icons,
    JoystickDeviceWidget,
    QActionCheckbox,
    QDataCheckbox,
    QDataComboBox,
    QDataPushButton,
    QEmptyWidget,
    QHorizontalLine,
    QInfoBox,
    QScrollAreaResizeCallback,
    QScrollLayout,
    getHContainer,
    getVContainer,
    resetWidgetSize,
)
from gremlin.util import safe_read
from gremlin.worker import with_wait_cursor
from gremlinEx import DeviceSummary

syslog = logging.getLogger("system")
QWIDGETSIZE_MAX = 16777215


class CursorPositionLabel(QtWidgets.QLabel):
    """Show desktop coordinates while the keyboard/mouse viewer is visible."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._timer = QtCore.QTimer(self)
        self._timer.timeout.connect(self._update_position)

    def showEvent(self, event):
        super().showEvent(event)
        self._update_position()
        self._timer.start(50)

    def hideEvent(self, event):
        self._timer.stop()
        super().hideEvent(event)

    def _update_position(self):
        pos = QtGui.QCursor.pos()
        self.setText(f"Keyboard/Mouse Visualizer    Cursor X: {pos.x()}    Y: {pos.y()}")


@gremlin.singleton_decorator.SingletonDecorator
class VisualizationConfig:
    """stores data"""

    def __init__(self):
        self._config = {}  # map of device guid, input_type, input_id - selected flag
        self._device_map = {}  # map of key to device for mapping
        self._initialized = False
        self._lock = threading.Lock()

        # special keys
        device_id = gremlin.shared_state.state_tab_id
        self.state_key = (device_id, VisualizationType.State)

        device_id = gremlin.shared_state.keyboard_tab_id
        self.keyboard_key = (device_id, VisualizationType.Keyboard)

        el = gremlin.event_handler.EventListener()
        el.device_initialized.connect(self.reload)

    def register(self, key, device: DeviceSummary, visualization: VisualizationType):
        """registers a configuration entry

        :param key: key for the configuration entry
        :param device: device summary object
        :param visualization: visualization type
        """

        assert isinstance(key, tuple), "key must be a tuple"
        assert gremlin.util.isHashable(key), "key must be hashable"
        if key not in self._config:
            self._config[key] = {}
        if visualization not in self._config[key]:
            self._config[key][visualization] = None
        self._device_map[key] = device

    def registerKey(self, key: tuple, device: DeviceSummary):
        """registers a key to device mapping"""
        assert isinstance(key, tuple), "key must be a tuple"
        assert gremlin.util.isHashable(key), "key must be hashable"
        self._device_map[key] = device

    def getDevice(self, key: tuple):
        """returns the device for a given key"""

        assert isinstance(key, tuple), "key must be a tuple"
        assert gremlin.util.isHashable(key), "key must be hashable"

        return self._device_map.get(key, None)

    def getKey(self, device: DeviceSummary, visualization: VisualizationType):
        """returns the key for a given device and input_id"""
        assert isinstance(device, DeviceSummary), "invalid device object"
        return (device.key, visualization)

    def save(self):
        gremlin.util.InvokeUiMethod(self._save_ui)  # ensure save on UI thread

    def _save_ui(self):
        with self._lock:
            try:
                """ saves to the config file """
                fname = self.get_config()

                syslog = logging.getLogger("system")
                verbose = gremlin.config.Configuration().verbose_mode_inputs
                if verbose:
                    syslog.info("INPUT VIEWER: save configuration")

                root = etree.Element("config")
                for key in self._config:
                    assert isinstance(key, tuple), "key must be a tuple"
                    device = self.getDevice(key)
                    if not device:
                        continue
                    device_id = device.device_id
                    for vis in self._config[key]:
                        value = self._config[key][vis]
                        if not value:
                            continue  # don't save unselected items
                        node = etree.Element("data")
                        json_value = json.dumps(key)
                        node.set("device-guid", device_id)
                        node.set("vis", VisualizationType.toString(vis))
                        node.set("id", gremlin.util.safe_format(vis, int))  # visualization type
                        node.set("value", gremlin.util.safe_format(value, bool))
                        node.set("key", json_value)
                        node.set("description", f"{device.name}")
                        root.append(node)
                        if gremlin.joystick_handling.joystick_initialized():
                            device_name = gremlin.joystick_handling.device_name_from_guid(device_id)
                        else:
                            device_name = ""
                            input_type = VisualizationType(vis).name
                            node_comment = etree.Comment(f"{device_name} {device_id} type: {input_type}")
                            node.addprevious(node_comment)

                try:
                    tree = etree.ElementTree(root)
                    tree.write(fname, pretty_print=True, xml_declaration=True, encoding="utf-8")
                except Exception as err:
                    syslog.error("VIZ CONFIG SAVE (write error):")
                    syslog.error(f"{err}\n{traceback.format_exc()}")
            except Exception as err:
                syslog.error("VIZ CONFIG SAVE")
                syslog.error(f"{err}\n{traceback.format_exc()}")

    def clear(self):
        """clears config selection"""
        self._config.clear()

    def setValue(self, key, device: DeviceSummary, input_id, value):
        """saves a viewer config item"""
        assert isinstance(key, tuple), "key must be a tuple"
        if key[1] in (VisualizationType.State, VisualizationType.Keyboard):
            key = (None, key[1])
        self.register(key, device, input_id)
        self._config[key][input_id] = value
        self.save()

    def getValue(self, key, device: DeviceSummary, visualization: VisualizationType, default_value=False):
        """gets a value"""
        assert isinstance(key, tuple) if key is not None else True, "key must be a tuple"

        if not self._config:
            self.reload()

        # old style data
        if key is None or key not in self._config and visualization in (VisualizationType.State, VisualizationType.Keyboard):
            for k, v in self._config:
                if v == visualization:
                    key = (k, v)
                    break

        if key not in self._config:
            return default_value
        if visualization not in self._config[key]:
            return default_value
        value = self._config[key][visualization]
        if value is None:
            value = default_value
        return value

    def getConfig(self):
        return self._config

    def remap_devices(self, replacements):
        """Move saved repeaters to the new device, preserving their visualization types."""
        if self.reload(replacements):
            self.save()

    def reload(self, replacements=None):
        fname = self.get_config()
        load_successful = False
        remapped = False
        replacements = replacements or {}
        self._config.clear()
        if os.path.isfile(fname):
            try:
                parser = etree.XMLParser(remove_comments=True, remove_blank_text=True)
                t = etree.parse(fname, parser=parser)
                for node in t.findall(".//data"):
                    if "key" not in node.attrib:
                        # old format, ignore
                        continue
                    device_id = node.get("device-guid")
                    visualization = VisualizationType(safe_read(node, "id", int, 0))
                    value = safe_read(node, "value", bool, False)
                    device_key, saved_visualization = json.loads(node.get("key"))
                    native_slot = device_key[0] if isinstance(device_key, list) and device_key else None
                    target = replacements.get(gremlin.util.normalize_guid(device_id)) or replacements.get(native_slot)
                    if target is not None:
                        remapped = True
                        device = target
                        key = self.getKey(device, visualization)
                    else:
                        device = _viewer_device(device_id)
                        key = (tuple(device_key) if isinstance(device_key, list) else device_key, saved_visualization)
                    if device is None:
                        continue
                    self.register(key, device, visualization)
                    self._config[key][visualization] = bool(self._config[key][visualization] or value)
                load_successful = True
            except (OSError, TypeError, ValueError, etree.XMLSyntaxError):
                pass

        if not load_successful:
            self._config = {}
        return load_successful and remapped

    def get_config(self):
        fname = os.path.join(gremlin.shared_state.data_path, "inputViewer.xml")
        return fname


def _viewer_loopback_device():
    loopback = gremlin.joystick_handling.active_loopback()
    if loopback and (loopback.device.axis_count or loopback.device.button_count):
        return loopback.device
    return None


def _viewer_device(device_id):
    device = gremlin.joystick_handling.getDevice(device_id)
    if device is not None:
        return device
    guid = gremlin.util.to_guid(device_id)
    return next((cab for cab in gremlin.joystick_handling.active_maestro_inventory() if cab.device_guid == guid), None)


def _viewer_input_devices():
    devices = [*gremlin.joystick_handling.all_joystick_devices(), *gremlin.joystick_handling.active_maestro_inventory()]
    if loopback := _viewer_loopback_device():
        devices = [loopback, *devices]
    return [device for device in devices if device.connected and not device.disabled]


def _order_viewer_gex_devices(devices):
    """Sort GEX joysticks by service number within the existing device order."""
    numbered = []
    for index, device in enumerate(devices):
        if device.is_virtual:
            service_key = getattr(device, "data", {}).get("maestro_key")
            service_id = service_key.rsplit("/", 1)[-1] if service_key else device.name.casefold()
            if (number := joystick_number(service_id)) is not None:
                numbered.append((index, number, device))
    ordered = [device for _, _, device in sorted(numbered, key=lambda entry: entry[1])]
    for (index, _, _), device in zip(numbered, ordered):
        devices[index] = device
    return devices


class VisualizationSelector(QtWidgets.QWidget):
    """Presents a list of devices and visualization widgets."""

    # Event emitted when the visualization configuration changes
    changed = Signal(DeviceSummary, VisualizationType, bool)
    clear = Signal()  # delete all
    focus = Signal(DeviceSummary, VisualizationType, bool)  # focus on a specific device or visualization

    def __init__(self, change_callback: Callable, viewer, parent=None, focus_icon=None, unfocus_icon=None, focus_icon_size=16):
        """Creates a new instance.

        :param parent the parent of this widget
        """
        super().__init__(parent)
        self.focus_icon = focus_icon or Icons.circleArrowRight()
        self.unfocus_icon = unfocus_icon or Icons.circleArrowLeft()
        self.focus_icon_size = focus_icon_size

        self.viewer = viewer
        self._selector_widgets = {}  # created input checkbox widgets by key - if not in this list or None, not created
        self._selector_callbacks = {}  # maps (device_id, VisualizationType) to callback
        self._change_callback = change_callback
        self._callbacks = {}  # list of registered callbacks in the selector
        self._view_map = {}  # list of visualizations by key

        self._devices = self._available_devices()

        self.main_layout = QtWidgets.QVBoxLayout(self)
        self.main_layout.setContentsMargins(0, 0, 0, 0)

    def _available_devices(self):
        """Include connected inputs and outputs, retaining the user's tab order."""
        devices = _viewer_input_devices()
        # Use the native row to identify duplicate interfaces for the same
        # Maestro service. Display the bridge's output layout when it differs.
        devices.sort(
            key=lambda device: (
                bool(getattr(device, "input_enabled", False)),
                bool(getattr(device, "data", {}).get("maestro_key")),
            ),
            reverse=True,
        )
        unique, service_keys, identities, local_products = [], set(), set(), set()

        def identity(guid):
            return str(guid).strip("{}").replace("-", "").casefold()

        for device in devices:
            data = getattr(device, "data", {})
            service_key = data.get("maestro_key")
            # Native rows can precede GUID/token matching and have no service
            # key yet. GEX assigns a distinct PID to each managed controller.
            # Only merge local GEX virtual hardware, never remote bridge rows.
            local_service = data.get(
                "maestro_local_service", bool(service_key and (service_key.startswith(("maestro://127.", "maestro://0.0.0.0:"))))
            )
            product = None
            if (
                device.is_virtual
                and getattr(device, "vendor_id", None) == 1
                and 0x4701 <= getattr(device, "product_id", 0) <= 0x4804
                and (not service_key or local_service)
            ):
                product = (device.vendor_id, device.product_id)
            guids = {identity(device.device_guid)}
            guids.update(identity(guid) for guid in data.get("maestro_native_guids", ()))
            output = data.get("maestro_output_summary")
            if output is not None:
                guids.add(identity(output.device_guid))
            if (service_key and service_key in service_keys) or guids & identities or (product is not None and product in local_products):
                continue
            unique.append(output if output is not None else device)
            identities.update(guids)
            if product is not None:
                local_products.add(product)
            if service_key:
                service_keys.add(service_key)
        tab_ids = list(gremlin.shared_state.ui._get_tab_map())
        ordered = sorted(
            unique,
            key=lambda dev: (
                tab_ids.index(dev.device_id) if dev.device_id in tab_ids else len(tab_ids),
                dev.is_virtual,
                dev.virtual_id,
                dev.name.casefold(),
                str(dev.device_guid),
            ),
        )
        return _order_viewer_gex_devices(ordered)

    def getCallback(self, key):
        """gets callback associated with the key"""
        return self._selector_callbacks.get(key, None)

    def getViewMap(self):
        return self._view_map

    def widgetAt(self, index):
        """gets the widget at the specified index"""
        try:
            return self._selector_widgets[index]
        except IndexError:
            return None

    def updateSelector(self):
        gremlin.util.InvokeUiMethod(self._reload_selector_ui)

    def _reload_selector_ui(self):
        self._devices = self._available_devices()
        self._update_selector_ui()

    @with_wait_cursor
    def _update_selector_ui(self):
        """updates the selector with input options"""
        if not Shiboken.isValid(self):
            return

        combine_button_hats = gremlin.config.Configuration().input_viewer_combine_buttonhats

        for widget in gremlin.util.get_layout_widgets(self.main_layout):
            self.main_layout.removeWidget(widget)
            gremlin.util.delete_widget(widget)

        self._selector_widgets.clear()
        self._selector_callbacks.clear()
        self._callbacks.clear()  # callbacks capture the selector widgets being replaced
        self._view_map.clear()

        bh_cb = None
        at_cb = None
        ac_cb = None
        bo_cb = None
        ho_cb = None

        index = 0
        vc = VisualizationConfig()
        vc.reload()

        focus_icon_size = self.focus_icon_size

        device: dinput.DeviceSummary
        for device in self._devices:
            if getattr(device, "data", {}).get("maestro_inventory_only"):
                device_name = device.name
            else:
                device_name = gremlin.joystick_handling.getDeviceName(device.device_guid)
            box = QtWidgets.QGroupBox(device_name)
            layout = QtWidgets.QVBoxLayout()
            layout.setContentsMargins(0, 0, 0, 4)

            if device.axis_count:
                # has axes
                key = (device.key, VisualizationType.AxisTemporal)
                value = vc.getValue(key, device, VisualizationType.AxisTemporal)
                at_cb = QActionCheckbox("Axes - Temporal", data=key, value=value, action_size=focus_icon_size, action_callback=self._handle_visualizer_action)
                at_cb.setIgnoreKeyboard(True)
                callback = self._create_callback(device, VisualizationType.AxisTemporal, at_cb)
                at_cb.clicked.connect(callback)
                self._selector_callbacks[key] = callback
                layout.addWidget(at_cb)
                self._selector_widgets[key] = at_cb
                self._view_map[key] = index
                index += 1

                if "left" in device.name.casefold():
                    pass

                key = (device.key, VisualizationType.AxisCurrent)
                value = vc.getValue(key, device, VisualizationType.AxisCurrent)
                ac_cb = QActionCheckbox("Axes - Current", data=key, value=value, action_size=focus_icon_size, action_callback=self._handle_visualizer_action)
                ac_cb.setIgnoreKeyboard(True)
                callback = self._create_callback(device, VisualizationType.AxisCurrent, ac_cb)
                ac_cb.clicked.connect(callback)
                self._selector_callbacks[key] = callback
                layout.addWidget(ac_cb)
                self._selector_widgets[key] = ac_cb
                self._view_map[key] = index

                index += 1

            has_buttons = device.button_count > 0
            has_hats = device.hat_count > 0

            if combine_button_hats:
                # combination button/hat
                stub = ""
                if has_buttons:
                    stub = "Buttons"
                if has_hats:
                    if stub:
                        stub += " + "
                    stub += "Hats"

                if stub:
                    # has button or hats
                    key = (device.key, VisualizationType.ButtonHat)
                    value = vc.getValue(key, device, VisualizationType.ButtonHat)
                    bh_cb = QActionCheckbox(stub, data=key, value=value, action_size=focus_icon_size, action_callback=self._handle_visualizer_action)
                    bh_cb.setIgnoreKeyboard(True)
                    callback = self._create_callback(device, VisualizationType.ButtonHat, bh_cb)
                    bh_cb.clicked.connect(callback)
                    self._selector_callbacks[key] = callback
                    layout.addWidget(bh_cb)
                    self._selector_widgets[key] = bh_cb
                    self._view_map[key] = index

                    index += 1
            else:
                # buttons only
                if has_buttons:
                    key = (device.key, VisualizationType.Button)
                    value = vc.getValue(key, device, VisualizationType.Button)
                    bo_cb = QActionCheckbox("Buttons", data=key, value=value, action_size=focus_icon_size, action_callback=self._handle_visualizer_action)
                    bo_cb.setIgnoreKeyboard(True)
                    callback = self._create_callback(device, VisualizationType.Button, bo_cb)
                    bo_cb.clicked.connect(callback)
                    self._selector_callbacks[key] = callback
                    layout.addWidget(bo_cb)
                    self._selector_widgets[key] = bo_cb
                    self._view_map[key] = index

                    index += 1

                # hats only
                if has_hats:
                    key = (device.key, VisualizationType.Hat)
                    value = vc.getValue(key, device, VisualizationType.Hat)
                    ho_cb = QActionCheckbox("Hats", data=key, value=value, action_size=focus_icon_size, action_callback=self._handle_visualizer_action)
                    ho_cb.setIgnoreKeyboard(True)
                    callback = self._create_callback(device, VisualizationType.Hat, ho_cb)
                    ho_cb.clicked.connect(callback)
                    self._selector_callbacks[key] = callback
                    layout.addWidget(ho_cb)
                    self._selector_widgets[key] = ho_cb
                    self._view_map[key] = index

                    index += 1

            box.setLayout(layout)

            self.main_layout.addWidget(box)

        # Restore each saved visualizer once, after all selectors exist.
        for key, widget in self._selector_widgets.items():
            widget.addViewButton(lambda k: self.viewer.scrollToVisualizer(k), self.focus_icon_size)
            if Shiboken.isValid(widget) and widget.isChecked():
                callback = self._selector_callbacks.get(key, None)
                if callback:
                    callback()

    def _handle_visualizer_action(self, widget):
        if not Shiboken.isValid(widget):
            return
        key = widget.data
        device_id, visualization = key
        if isinstance(device_id, tuple):
            device = gremlin.joystick_handling.getDeviceFromVjoyId(device_id[0])
        else:
            device = _viewer_device(device_id)
        if not device:
            return
        checked = not widget.isChecked()
        widget.setChecked(checked)
        self.focus.emit(device, visualization, checked)
        if self._change_callback:
            self._change_callback(device, visualization, checked)

    def closeWidget(self, key):
        """closes the widget associated with the given key"""
        if key in self._view_map:
            widget = self._selector_widgets[key]
            widget.setChecked(False)

    @QtCore.Slot()
    def _clear_selection(self):
        """clears the selection of all widgets"""
        self.clear.emit()
        for widget in self._selector_widgets.values():
            if not Shiboken.isValid(widget):
                continue
            with QtCore.QSignalBlocker(widget):
                widget.setChecked(False)

    @QtCore.Slot()
    def _select_real(self):
        """selects all hardware inputs"""
        result = ConfirmBox(
            "Select all hardware inputs?",
            "This will select all non-temporal hardware inputs.<br>This could be extremely memory and performance intensive.<br>Are you sure you want to select all?",
            parent=self,
        )
        if not result:
            return
        for key, widget in self._selector_widgets.items():
            if not Shiboken.isValid(widget):
                continue
            device_id, visualization = key  # key (device_id, visualization)
            if isinstance(device_id, tuple):
                # vjoy input device, vjoyid is in the first element of the tuple
                device = gremlin.joystick_handling.getDeviceFromVjoyId(device_id[0])
            else:
                device = gremlin.joystick_handling.getDevice(device_id)
            if not device:
                # device not found or no longer connected
                continue

            if visualization != VisualizationType.AxisTemporal and not device.is_virtual:
                with QtCore.QSignalBlocker(widget):
                    widget.setChecked(True)
            else:
                widget.setChecked(False)
            self._create_callback(device, visualization, widget)()

    @QtCore.Slot()
    @with_wait_cursor
    def _select_vjoy(self):
        widget = self.sender()
        if not Shiboken.isValid(widget):
            return
        self.selectVirtualDevice(widget.data)

    def selectVirtualDevice(self, device_id):
        """Select current axes, buttons and hats for any virtual joystick provider."""
        device = gremlin.joystick_handling.get_virtual_device(device_id)
        if device is None:
            device = next((cab for cab in gremlin.joystick_handling.active_maestro_inventory() if cab.device_guid == device_id), None)
        if device is None or not device.connected or device.disabled:
            return
        service_key = getattr(device, "data", {}).get("maestro_key")
        if service_key:
            device = next((candidate for candidate in self._devices if getattr(candidate, "data", {}).get("maestro_key") == service_key), device)
        if not any(candidate.key == device.key for candidate in self._devices):
            self._reload_selector_ui()
        for key, widget in self._selector_widgets.items():
            if key[0] != device.key or not Shiboken.isValid(widget):
                continue
            _, visualization = key
            if visualization != VisualizationType.AxisTemporal and not widget.isChecked():
                with QtCore.QSignalBlocker(widget):
                    widget.setChecked(True)
                self._create_callback(device, visualization, widget)()

    @QtCore.Slot()
    @with_wait_cursor
    def _select_profile_outputs(self):
        """Add the profile's virtual joystick outputs to the selection."""
        profile = gremlin.shared_state.current_profile
        if profile is None:
            return
        statistics = gremlin.profile_statistics.collect_profile_statistics(profile, gremlin.shared_state.master_mode)
        for kind, device_id in statistics.outputs:
            if kind == "Virtual":
                self.selectVirtualDevice(device_id)

    @QtCore.Slot()
    @with_wait_cursor
    def _select_all(self):
        """selects all widgets"""
        vc = VisualizationConfig()
        for key, widget in self._selector_widgets.items():
            if Shiboken.isValid(widget):
                with QtCore.QSignalBlocker(widget):
                    widget.setChecked(True)
                _, visualization = key  # key (device.key, visualization)
                # skip temporal axes as that could kill performance fast
                if visualization == VisualizationType.AxisTemporal:
                    continue
                device = vc.getDevice(key)
                if device is None:
                    device_id = key[0]
                    if isinstance(device_id, tuple):
                        # vjoy device
                        vjoy_id = device_id[0]
                        device = gremlin.joystick_handling.getDeviceFromVjoyId(vjoy_id)
                    else:
                        device = gremlin.joystick_handling.getDevice(device_id)
                    if not device:
                        continue
                    vc.register(key, device, visualization)
                assert device is not None, "unregistered device in widget"
                self._create_callback(device, visualization, widget)()

    @with_wait_cursor
    def _select_used(self):
        """Rebuilds the selection using only mapped devices."""

        mapped_devices = {}
        for device_guid in gremlin.shared_state.ui.getMappedDeviceList():
            device = gremlin.joystick_handling.getDevice(device_guid)
            if device:
                mapped_devices[device.key] = device

        # Virtual outputs need not be configured as profile inputs.
        profile = gremlin.shared_state.current_profile
        if profile:
            for action in profile.list_actions():
                device = getattr(action, "virtual_device", None)
                output_id = getattr(action, "vjoy_id", None)
                if device is None and output_id:
                    device = gremlin.joystick_handling.get_virtual_device(output_id)
                if device:
                    mapped_devices[device.key] = device

        # Clear active visualizers and their saved selections before rebuilding.
        self.viewer._clear_all()
        self._devices = _order_viewer_gex_devices([device for device in _viewer_input_devices() if device.key in mapped_devices])
        self._update_selector_ui()

        for key, widget in self._selector_widgets.items():
            if not Shiboken.isValid(widget):
                continue
            device_key, visualization = key
            with QtCore.QSignalBlocker(widget):
                widget.setChecked(visualization != VisualizationType.AxisTemporal)
            self._create_callback(mapped_devices[device_key], visualization, widget)()

        if gremlin.shared_state.keyboard_tab_id in mapped_devices:
            with QtCore.QSignalBlocker(self.viewer.keyboard_widget_selector):
                self.viewer.keyboard_widget_selector.setChecked(True)
            self.viewer.showKeyboard()

        if gremlin.shared_state.state_tab_id in mapped_devices:
            with QtCore.QSignalBlocker(self.viewer.state_widget_selector):
                self.viewer.state_widget_selector.setChecked(True)
            self.viewer.showState()

    def _create_callback(self, device: dinput.DeviceSummary, visualization: VisualizationType, widget: QtWidgets.QWidget) -> Callable:
        """Creates the callback to trigger visualization updates.

        :param device_id the device ID being updated
        :param visualization visualization type being updated
        """
        assert isinstance(device, DeviceSummary), "invalid device object"
        assert isinstance(visualization, VisualizationType), "invalid visualization type"
        assert isinstance(widget, QtWidgets.QWidget), "invalid widget"

        key = (device.key, visualization)
        if key not in self._callbacks:
            self._callbacks[key] = lambda: self._callback(device, visualization, widget)
        return self._callbacks[key]

    @with_wait_cursor
    def _callback(self, device: dinput.DeviceSummary, visualization: VisualizationType, widget: QtWidgets.QWidget):

        assert isinstance(device, DeviceSummary), "invalid device object"
        assert isinstance(visualization, VisualizationType), "invalid visualization type"
        assert isinstance(widget, QtWidgets.QWidget), "invalid widget"
        if not Shiboken.isValid(widget):
            # removed already in the C++ layer
            return

        checked = widget.isChecked()
        config = VisualizationConfig()
        key = (device.key, visualization)
        config.setValue(key, device, visualization, checked)
        self.changed.emit(device, visualization, checked)
        if self._change_callback:
            self._change_callback(device, visualization, checked)

    def setSelector(self, key, enabled: bool):
        """sets the selector checkbox for the given key"""
        widget = self._selector_widgets.get(key, None)
        if widget and Shiboken.isValid(widget) and widget.isChecked() != enabled:
            with QtCore.QSignalBlocker(widget):
                widget.setChecked(enabled)


class VisualizerWidget(QtWidgets.QWidget):
    """visualizer widget for the input viewer."""

    closed = QtCore.Signal(object)  # request close (sends the key)

    def __init__(self, key, device: DeviceSummary, vis: VisualizationType, widget=None, parent=None, description: str | None = None):
        """Creates a new instance.

        :param parent the parent of this widget
        :param key the key associated with this visualizer
        :param device the device summary
        :param vis the visualization type
        :param widget the content widget to display
        :param description optional description of the visualizer
        """
        super().__init__(parent)
        self._id = gremlin.util.get_guid()

        self._debug_visuals = False
        self._parent_width = None
        self._parent_height = None

        self.main_layout = QtWidgets.QVBoxLayout(self)
        self.main_layout.setContentsMargins(4, 0, 4, 0)

        # self.setSizePolicy(QtWidgets.QSizePolicy.Policy.Expanding, QtWidgets.QSizePolicy.Policy.Minimum)
        # self.setSizePolicy(QtWidgets.QSizePolicy.Policy.Expanding, QtWidgets.QSizePolicy.Policy.Fixed)
        self.main_layout.setSizeConstraint(QtWidgets.QVBoxLayout.SetFixedSize)

        self._key = key
        self._device = device
        self._vis = vis
        self._widget = None  # content widget to show
        self._container = None  # container for the widget to show

        if self._debug_visuals:
            self.blank_widget = QtWidgets.QLabel(
                f"<font color='gray'>HIDE {key} {description if description else 'n/a'} id: {self._id} device: [{self._device.name}] visualization: [{self._vis.name}] </font> "
            )
            self.main_layout.addWidget(self.blank_widget)

        self._description = description
        self.setWidget(widget)

    @property
    def id(self):
        """widget id"""
        return self._id

    @property
    def key(self):
        return self._key

    @property
    def widget(self):
        """returns the current widget"""
        return self._widget

    def setWidget(self, widget: QtWidgets.QWidget):
        """sets the widget to display - returns True if success"""

        if widget is self._widget and (widget is None or Shiboken.isValid(widget)):
            return True
        result = True
        if widget and not Shiboken.isValid(widget):
            result = False
            widget = None

        if self._container is not None:
            previous = self._widget
            if previous is not None and Shiboken.isValid(previous):
                unhook = getattr(previous, "unhook", None)
                if callable(unhook):
                    unhook()
            self.main_layout.removeWidget(self._container)
            gremlin.util.delete_widget(self._container)
            self._container = None

        if widget is not None:
            # show the widget

            close_widget = Buttons.getDeleteWidget(size=20, tooltip="Close")
            close_widget.clicked.connect(lambda: self.closed.emit(self._key))

            # give the widget a 100x expansion ratio so it fills most of the available space horizontally
            widget.setFixedWidth(600)
            widget_container = getHContainer([(widget, 100), "||", close_widget], widget_only=True, alignment=QtCore.Qt.AlignTop)

            container_widget = QtWidgets.QWidget()
            container_layout = QtWidgets.QVBoxLayout(container_widget)
            container_layout.setContentsMargins(0, 0, 0, 0)
            container_layout.addWidget(QHorizontalLine())
            container_layout.addWidget(widget_container)
            self._container = container_widget

            if self._debug_visuals:
                self.blank_widget.setText(
                    f"<font color='green'>SHOW {self._key} {self._description if self._description else 'n/a'} id: {self._id} device: [{self._device.name}] visualization: [{self._vis.name}] </font>"
                )

            self.main_layout.addWidget(self._container)

            widget.show()

        self._widget = widget
        self._update_layout()

        return result

    def resizeEvent(self, event):
        super().resizeEvent(event)
        parent_size = self.parent().size() if self.parent() else None
        if parent_size:
            w = parent_size.width()
            h = parent_size.height()
            if w != self._parent_width or h != self._parent_height:
                self._parent_width = w
                self._parent_height = h
                self._update_layout()

    def _update_layout(self):
        if Shiboken.isValid(self):
            if self._widget and Shiboken.isValid(self._widget):
                match self._vis:
                    case VisualizationType.Button | VisualizationType.ButtonHat:
                        # SetFixedSize uses the flow layout's height-for-width through the nested layouts.
                        self.main_layout.activate()

                    case VisualizationType.State:
                        # handle state widget
                        h = self._container.sizeHint().height()
                        self.setFixedHeight(h)

                    case _:
                        # all others - free size
                        resetWidgetSize(self)
                return
            else:
                # hide
                self.setFixedHeight(0)

    def hideWidget(self):
        """hides the widget"""
        self.blank_widget.setText(f"<font color='gray'>SHOW {self._key} {self._description if self._description else 'n/a'} id: {self._id}</font>")

    def clearWidget(self):
        """clears the widget"""
        self.setWidget(None)


class PluginViewerSelector(QtWidgets.QGroupBox):
    """Keep plugin factories separate from joystick GUIDs and hardware remapping."""

    def __init__(self, viewer):
        super().__init__("Plugin Inputs", viewer)
        self.viewer = viewer
        self.selectors = {}
        self.panels = {}
        self._entries = {}
        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(9, self.fontMetrics().height() + 6, 9, 6)
        self.hide()

    @QtCore.Slot()
    def refresh(self):
        if self.viewer._viewer_closed:
            return
        entries = {}
        for plugin in getattr(gremlin.shared_state.current_profile, "plugins", ()):
            for instance in plugin.instances:
                module = getattr(instance, "plugin_module", None)
                for name, factory in getattr(module, "input_viewers", {}).items():
                    key = f"{module.id}:{name}"
                    label = name if name.casefold().startswith(module.name.casefold()) else f"{module.name} · {name}"
                    if instance.name and instance.name != "Default":
                        label += f" ({instance.name})"
                    entries[key] = (label, factory, module)

        for key in list(self.selectors):
            if self._entries[key] != entries.get(key):
                self._remove(key)
                selector = self.selectors.pop(key)
                self.layout().removeWidget(selector)
                gremlin.util.delete_widget(selector)
        self._entries = entries
        saved = gremlin.config.Configuration().input_viewer_plugins
        for key, (label, _, _) in entries.items():
            if key not in self.selectors:
                selector = QActionCheckbox(label, data=key, action_callback=self._focus, action_size=self.viewer.focus_icon_size)
                selector.addViewButton(lambda k: self.viewer.scrollToVisualizer(("plugin", k)), self.viewer.focus_icon_size)
                selector.setIgnoreKeyboard(True)
                selector.clicked.connect(lambda checked, k=key: self.toggle(k, checked))
                self.layout().addWidget(selector)
                self.selectors[key] = selector
            if key in saved and key not in self.panels:
                self.toggle(key, True, save=False)
        self.setVisible(bool(entries))
        self.viewer._update_ui()

    def _focus(self, checkbox):
        key = checkbox.data
        self.toggle(key, not checkbox.isChecked())
        if key in self.panels:
            self.viewer.scrollToVisualizer(("plugin", key))

    def toggle(self, key, enabled, *, save=True):
        if key not in self._entries:
            return
        if enabled and key not in self.panels:
            label, factory, module = self._entries[key]
            if module.input_viewers.get(key.split(":", 1)[1]) is not factory:
                self.refresh()
                return
            try:
                content = factory()
                if not isinstance(content, QtWidgets.QWidget) or not Shiboken.isValid(content):
                    raise TypeError("Expected a QWidget")
            except Exception:
                syslog.exception("Could not create input viewer %s", label)
                self.selectors[key].setChecked(False)
                return
            panel = VisualizerWidget(("plugin", key), None, None, widget=content, description=label)
            panel.closed.connect(lambda *_: self.toggle(key, False))
            self.panels[key] = panel
            self.viewer.views.add_widget(panel.key, panel)
            panel.show()
            if self.viewer._layout_width:
                content.setFixedWidth(max(0, self.viewer._layout_width - 8))
        elif not enabled:
            self._remove(key)
        self.selectors[key].setChecked(enabled)
        if save:
            config = gremlin.config.Configuration()
            saved = set(config.input_viewer_plugins)
            if enabled:
                saved.add(key)
            else:
                saved.discard(key)
            config.input_viewer_plugins = sorted(saved)
        self.viewer._update_ui()

    def _remove(self, key):
        panel = self.panels.pop(key, None)
        if panel is not None:
            panel.clearWidget()
            self.viewer.views.remove_widget(panel.key)

    def release(self):
        for key in list(self.panels):
            self._remove(key)

    def select_all(self, enabled):
        for key in self.selectors:
            self.toggle(key, enabled)


class InputViewerDialog(BaseDialogUi):
    """Main UI dialog for the input viewer."""

    _rail_samples_received = QtCore.Signal(object, object)

    def __init__(self, parent=None):
        """Creates a new instance.

        :param parent the parent of this widget
        """
        super().__init__(self.__class__.__name__, parent=parent)

        self.setStyleSheet("QGroupBox { border: 0px }")  # turn group box borders off

        self.focus_icon_size = 20
        self.focus_icon = Icons.focusIcon()

        self.vis_selector = VisualizationSelector(
            change_callback=self._add_remove_visualization_widget, viewer=self, focus_icon=self.focus_icon, focus_icon_size=self.focus_icon_size
        )
        # self.vis_selector.changed.connect(self._add_remove_visualization_widget)
        self.vis_selector.clear.connect(self._clear)
        self._visualizer_widgets = {}  # created joystick visualizer widgets by key - if not in this list or None, not created - excludes state and keyboard visualizers
        self._visualizer_width: int = None  # width of the visualizers
        self._layout_width: int = None  # last width applied to visualizers to avoid redundant work
        self._viewer_widget_map = {}  # holds all the view items
        self._loopback = None
        self._viewer_closed = False
        self._rail_request_pending = False
        self._discover_rail = True
        self._rail_timer = QtCore.QTimer(self)
        self._rail_timer.setInterval(250)
        self._rail_timer.timeout.connect(self._poll_rail_cabs)
        self._rail_samples_received.connect(self._apply_rail_samples, QtCore.Qt.ConnectionType.QueuedConnection)

        self._lock = threading.Lock()
        self.setMinimumHeight(800)

        vc = VisualizationConfig()
        self._keyboard_visible = False
        self._state_visible = False

        self.setWindowTitle("GremlinEx Input Viewer")
        self.setWindowFlag(QtCore.Qt.WindowMaximizeButtonHint, True)
        self.setWindowFlag(QtCore.Qt.WindowMinimizeButtonHint, True)

        # sd = gremlin.ui.state_device.StateData()
        # sd.crud.connect(self._state_crud)

        self.devices = gremlin.joystick_handling.joystick_devices()
        self.gamepad_devices = gremlin.gamepad_handling.gamepadDevices()

        self.main_layout = QtWidgets.QVBoxLayout(self)

        self._keyboard_visualizer_widget = None
        self._state_visualizer_widget = None
        self._state_filter_widget = None
        self._state_buttons = {}  # map of key widget
        self._state_category_filter = None
        self.keyboard_widget = None  # keyboard widget

        self.view_container_widget = QtWidgets.QWidget()
        self.view_container_layout = QtWidgets.QVBoxLayout(self.view_container_widget)

        # self.views = InputViewerArea()
        self.views = InputViewerArea(callback=self._handle_view_resized)
        self.view_container_layout.addWidget(self.views)

        # configure the scroll area for the selectors (left side of the dialog)
        self.scroll_selector_layout = QtWidgets.QVBoxLayout()
        self.scroll_selector_area = QtWidgets.QScrollArea()
        self.scroll_selector_widget = QtWidgets.QWidget()

        # Configure the widget holding the layout with all the buttons
        self.scroll_selector_widget.setLayout(self.scroll_selector_layout)
        self.scroll_selector_widget.setSizePolicy(QtWidgets.QSizePolicy.Expanding, QtWidgets.QSizePolicy.Expanding)
        self.scroll_selector_area.setVerticalScrollBarPolicy(QtCore.Qt.ScrollBarAlwaysOn)
        self.scroll_selector_area.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarAsNeeded)

        self.scroll_selector_area.setMinimumWidth(200)
        self.scroll_selector_area.setWidgetResizable(True)
        self.scroll_selector_area.setWidget(self.scroll_selector_widget)

        device = gremlin.joystick_handling.getDevice(gremlin.shared_state.keyboard_tab_guid)
        key = vc.keyboard_key
        vc.registerKey(key, device)

        checked = vc.getValue(None, None, VisualizationType.Keyboard, False)
        self.keyboard_widget_selector = QActionCheckbox(
            "Keyboard/Mouse",
            value=checked,
            callback=self._toggle_keyboard_widget,
            action_size=self.focus_icon_size,
            action_callback=self._handle_keyboard_action,
            tooltip="Toggle keyboard/mouse visualizer",
            data=key,
        )
        self.keyboard_widget_selector.setIgnoreKeyboard(True)
        self.keyboard_widget_selector.addViewButton(self.scrollToVisualizer, self.focus_icon_size)
        self._visualizer_widgets[key] = self.keyboard_widget_selector

        show_keyboard = checked

        device = gremlin.joystick_handling.getDevice(gremlin.shared_state.state_tab_guid)
        key = vc.state_key
        vc.registerKey(key, device)
        checked = vc.getValue(None, None, VisualizationType.State, False)
        self.state_widget_selector = QActionCheckbox(
            "State",
            value=checked,
            callback=self._toggle_state_widget,
            action_size=self.focus_icon_size,
            action_callback=self._handle_state_action,
            tooltip="Toggle state visualizer",
            data=key,
        )
        self.state_widget_selector.setIgnoreKeyboard(True)
        self.state_widget_selector.addViewButton(self.scrollToVisualizer, self.focus_icon_size)
        self._visualizer_widgets[key] = self.state_widget_selector

        show_state = checked

        # option to combine hat/buttons
        config = gremlin.config.Configuration()
        self.combine_widget = QDataCheckbox(
            "Combine Button + Hats",
            callback=self._toggle_combine_button_hat,
            value=config.input_viewer_combine_buttonhats,
            tooltip="Uncheck to list buttons and hats as separate visuals",
        )
        self.combine_widget.setIgnoreKeyboard(True)

        options_widget = QtWidgets.QGroupBox("Options")
        options_layout = QtWidgets.QVBoxLayout(options_widget)
        options_layout.addWidget(self.combine_widget)
        options_layout.addStretch()

        system_selector_widget = QtWidgets.QGroupBox("System Inputs")
        system_selector_layout = QtWidgets.QVBoxLayout(system_selector_widget)

        system_selector_layout.addWidget(self.keyboard_widget_selector)
        system_selector_layout.addWidget(self.state_widget_selector)
        system_selector_layout.addStretch()

        self.scroll_selector_layout.addWidget(options_widget)
        self.scroll_selector_layout.addWidget(system_selector_widget)
        self.plugin_selector = PluginViewerSelector(self)
        self.scroll_selector_layout.addWidget(self.plugin_selector)
        self.scroll_selector_layout.addWidget(self.vis_selector)

        clear_widget = QDataPushButton("Clear")
        clear_widget.setToolTip("Clears the selection")
        clear_widget.clicked.connect(self._clear_all)

        used_widget = QDataPushButton("Select Used")
        used_widget.setToolTip("Selects only used inputs")
        used_widget.clicked.connect(self.vis_selector._select_used)

        select_all_widget = QDataPushButton("Select All")
        select_all_widget.setToolTip("Selects all (non temporal) inputs")
        select_all_widget.clicked.connect(self._select_all)

        select_real_widget = QDataPushButton("Select Hardware")
        select_real_widget.setToolTip("Selects all hardware inputs")
        select_real_widget.clicked.connect(self.vis_selector._select_real)

        profile_outputs_widget = QDataPushButton("Profile Outputs")
        profile_outputs_widget.setToolTip("Add the profile's virtual output devices to the selection")
        profile_outputs_widget.clicked.connect(self.vis_selector._select_profile_outputs)

        widgets = [clear_widget, used_widget, profile_outputs_widget, select_real_widget, select_all_widget]

        self.virtual_device_selector = QDataComboBox()
        self.select_virtual_widget = QDataPushButton("Select Virtual Device")
        self.select_virtual_widget.setToolTip("Select current axes, buttons and hats for the chosen virtual device")
        self.select_virtual_widget.clicked.connect(lambda: self.vis_selector.selectVirtualDevice(self.virtual_device_selector.currentData()))
        widgets.extend(["|", self.virtual_device_selector, self.select_virtual_widget])

        self._splitter = QtWidgets.QSplitter(QtCore.Qt.Orientation.Horizontal)

        options_widget = getHContainer(widgets, widget_only=True, auto_size=True)
        options_widget.setMaximumHeight(32)

        self.main_layout.addWidget(options_widget)
        self.main_layout.addWidget(self._splitter)

        self._left_panel_widget = QtWidgets.QWidget()
        self._left_panel_layout = QtWidgets.QVBoxLayout(self._left_panel_widget)
        self._left_panel_widget.setMinimumWidth(200)
        self._left_panel_widget.setSizePolicy(QtWidgets.QSizePolicy.Policy.Fixed, QtWidgets.QSizePolicy.Policy.Expanding)

        self._right_panel_widget = QtWidgets.QWidget()
        self._right_panel_layout = QtWidgets.QVBoxLayout(self._right_panel_widget)

        self._splitter.addWidget(self._left_panel_widget)
        self._splitter.addWidget(self._right_panel_widget)
        self._splitter.setStretchFactor(0, 1)
        self._splitter.setStretchFactor(1, 3)

        self._stacked_widget = QtWidgets.QStackedWidget()
        self._blank_widget = QtWidgets.QLabel("Please select a visualizer.")
        widget = getVContainer([self._blank_widget, "||", QEmptyWidget(), "||"], widget_only=True)
        widget.setContentsMargins(4, 4, 4, 4)
        widget.setProperty("cssClass", "box_frame")
        self._stacked_widget.setContentsMargins(0, 0, 0, 0)
        self._stacked_widget.addWidget(widget)  # index 0

        self._stacked_widget.addWidget(self.view_container_widget)  # index 1

        self._left_panel_layout.addWidget(self.scroll_selector_area)
        self._right_panel_layout.addWidget(self._stacked_widget)

        msg = """
Some visuals may capture the scrollwheel.<br>
Move the mouse to the scrollbar or off a visual to scroll the display if experiencing difficulty scrolling using the wheel.<br>
<br>
States can be toggled by clicking on the state button.  Expression states will update.

"""

        info_box = QInfoBox(msg, wrap=True, hide_key="input_viewer")
        self.view_container_layout.addWidget(info_box)

        self.closed.connect(self._closed)
        self.installEventFilter(self)

        self._event_data = {}

        self.load_viewer_widgets()

        if show_state:
            self.showState()

        if show_keyboard:
            self.showKeyboard()

        # update the visualizer
        self.vis_selector.updateSelector()

        self._update_ui()

        el = gremlin.event_handler.EventListener()
        el.profile_loaded.connect(self.refresh)
        el.plugin_viewers_changed.connect(self.plugin_selector.refresh, QtCore.Qt.ConnectionType.QueuedConnection)
        el.profile_unhook.connect(self.reload)
        el.device_initialized.connect(self.refresh)
        el.refresh_devices.connect(self.refresh)
        el.maestro_devices_changed.connect(self.refresh)
        el.profile_devices_remapped.connect(self._refresh_after_remap)
        self._rail_timer.start()

    @property
    def visualizerWidth(self) -> int:
        """returns the width of the visualizer widgets"""
        if self._visualizer_width is None:
            self.views.adjustSize()
            self.views.update()
            self._visualizer_width = self.views.width()
        return self._visualizer_width

    def _handle_view_resized(self, old_size: QtCore.QSize, new_size: QtCore.QSize):

        size = new_size
        margins = self.views.contentsMargins()
        bar_width = self.views.bar().width()
        offset = margins.left() + margins.right() + 2 * bar_width
        width = new_size.width() - offset
        # syslog.info(
        #     f"INPUT VIEWER: _handle_view_resized new width: {new_size.width()} offset: [{offset}] margins: {margins} bar_width: {bar_width} corrected width: {width}"
        # )
        size.setWidth(width)  # account for scroll bar
        self._update_layout(size)
        self._visualizer_width = width  # store for new visualizers that are added later

    def _handle_keyboard_action(self):
        """handles the focus action for keyboard selectors"""
        vc = VisualizationConfig()
        key = vc.keyboard_key
        self.keyboard_widget_selector.setChecked(not self.keyboard_widget_selector.isChecked())
        if self.keyboard_widget_selector.isChecked():
            self.scrollToVisualizer(key)

    def _handle_state_action(self):
        """handles the focus action for state and keyboard selectors"""
        vc = VisualizationConfig()
        key = vc.state_key
        self.state_widget_selector.setChecked(not self.state_widget_selector.isChecked())
        if self.state_widget_selector.isChecked():
            self.scrollToVisualizer(key)

    def scrollToVisualizer(self, key):
        """scrolls to the visualizer associated with the given key"""
        self.views.scrollToVisualizer(key)

    def _visualizer_count(self):
        """returns the number of visualizer widgets"""
        count = sum(1 for w in self._visualizer_widgets.values() if w is not None)
        count += len(self.plugin_selector.panels)
        if self._state_visible:
            count += 1
        if self._keyboard_visible:
            count += 1
        return count

    def _update_ui(self):
        """updates the UI elements"""
        if not Shiboken.isValid(self):
            return
        if not Shiboken.isValid(self._stacked_widget):
            return

        if self._visualizer_count():
            # display visualizers
            self._stacked_widget.setCurrentIndex(1)
        else:
            # display empty
            self._stacked_widget.setCurrentIndex(0)

    def closeSystemWidget(self, key):
        """closes the widget associated with the given key"""

        _, visualization_type = key
        match visualization_type:
            case VisualizationType.State:
                self.state_widget_selector.setChecked(False)
            case VisualizationType.Keyboard:
                self.keyboard_widget_selector.setChecked(False)
            case _:
                device = self._device_key_map.get(key)
                if device is not None:
                    self._add_remove_visualization_widget(device, visualization_type, False)

    def _update_virtual_selector(self):
        """Refresh all virtual providers while retaining the selected GUID."""
        previous = self.virtual_device_selector.currentData()
        with QtCore.QSignalBlocker(self.virtual_device_selector):
            self.virtual_device_selector.clear()
            devices = gremlin.joystick_handling.virtual_devices()
            guids = {device.device_guid for device in devices}
            devices.extend(cab for cab in gremlin.joystick_handling.active_maestro_inventory() if cab.device_guid not in guids)
            if loopback := _viewer_loopback_device():
                devices = [*devices, loopback]
            devices.sort(key=lambda dev: (dev.name.casefold(), str(dev.device_guid)))
            for device in _order_viewer_gex_devices(devices):
                if device.connected and not device.disabled:
                    self.virtual_device_selector.addItem(device.name, device.device_guid)
            index = self.virtual_device_selector.findData(previous)
            if index >= 0:
                self.virtual_device_selector.setCurrentIndex(index)
            self.virtual_device_selector.autoSize()
        self.select_virtual_widget.setEnabled(self.virtual_device_selector.count() > 0)

    def _watched_rail_cabs(self):
        return {
            device.data["maestro_key"]: device
            for key, device in self._device_key_map.items()
            if key in self._visualizer_widgets and getattr(device, "data", {}).get("maestro_inventory_only")
        }

    def _poll_rail_cabs(self):
        if self._viewer_closed or self._rail_request_pending:
            return

        from gremlin.maestro import Maestro

        keys = tuple(self._watched_rail_cabs())
        if not keys and not self._discover_rail:
            return
        maestro = Maestro()
        discover = self._discover_rail and not maestro.enabled
        self._discover_rail = False
        if not discover and not keys:
            return
        self._rail_request_pending = True

        def fetch():
            inventory, samples = None, {}
            try:
                if discover:
                    inventory = maestro.readRailInventory()
                if keys:
                    samples = maestro.readRailViewerStates(keys)
            finally:
                if Shiboken.isValid(self):
                    self._rail_samples_received.emit(inventory, samples)

        QtCore.QThreadPool.globalInstance().start(fetch)

    @QtCore.Slot(object, object)
    def _apply_rail_samples(self, inventory, samples):
        self._rail_request_pending = False
        if self._viewer_closed:
            return
        if inventory is not None:
            from gremlin.maestro import Maestro

            if not Maestro().enabled:
                gremlin.joystick_handling.set_maestro_inventory_devices(inventory)
                self.refresh()
        if not samples:
            return
        watched = self._watched_rail_cabs()
        # These samples update visualizers without feeding the profile's input mappings.
        output_ui = gremlin.event_handler.EventListener().vjoy_output_event_ui
        for key, (axes, buttons) in samples.items():
            device = watched.get(key)
            if device is None:
                continue
            previous_axes = device.data["maestro_viewer_axes"]
            previous_buttons = device.data["maestro_viewer_buttons"]
            device.data["maestro_viewer_axes"] = axes
            device.data["maestro_viewer_buttons"] = buttons
            for index, (previous, value) in enumerate(zip(previous_axes, axes), 1):
                if value != previous:
                    output_ui.emit(gremlin.event_handler.Event(
                        device_guid=device.device_guid, event_type=InputType.JoystickAxis, identifier=index,
                        value=value, is_axis=True, source=EventSourceType.Virtual,
                    ))
            for index in sorted(previous_buttons ^ buttons):
                pressed = index in buttons
                output_ui.emit(gremlin.event_handler.Event(
                    device_guid=device.device_guid, event_type=InputType.JoystickButton, identifier=index,
                    value=pressed, is_pressed=pressed, source=EventSourceType.Virtual,
                ))

    def _observe_loopback(self, loopback):
        if self._loopback is loopback:
            return
        if self._loopback is not None:
            self._loopback.definitions_changed.disconnect(self.refresh)
        self._loopback = loopback
        if loopback is not None:
            loopback.definitions_changed.connect(self.refresh)

    @with_wait_cursor
    def load_viewer_widgets(self):
        """loads the view widgets for all device inputs"""

        # build all possible visualizations for the devices - this is used to determine if a visualization is available for a device
        # Device inventory changes must not discard an active plugin's history.
        self.views.clear(keep={panel.key for panel in self.plugin_selector.panels.values()})
        self._viewer_widget_map = {}
        self._device_key_map = {}
        self._observe_loopback(gremlin.joystick_handling.active_loopback())
        self._update_virtual_selector()

        # state visualizer
        device = gremlin.joystick_handling.getDevice(gremlin.shared_state.state_tab_guid)
        self._add_widget(device, VisualizationType.State, description="State")

        # keyboard visualizer
        device = gremlin.joystick_handling.getDevice(gremlin.shared_state.keyboard_tab_guid)
        self._add_widget(device, VisualizationType.Keyboard, description="Keyboard")

        # joystic visualizers
        devices = self.vis_selector._available_devices()

        # filter disconnected/disabled
        devices = [device for device in devices if device.connected and not device.disabled]
        devices.sort(key=lambda device: (device.is_virtual, device.name.casefold(), str(device.device_guid)))
        _order_viewer_gex_devices(devices)
        verbose = False

        device: DeviceSummary
        for device in devices:
            if verbose:
                syslog.info(
                    f"INPUT VIEWER: load_viewer_widgets - device {device.name} ({device.device_id}) axes: {device.axis_count} buttons: {device.button_count} hats: {device.hat_count}"
                )
            if device.axis_count:
                self._add_widget(device, VisualizationType.AxisTemporal, description="Temporal Axis")
                if verbose:
                    syslog.info("\ttemporal axis")
                self._add_widget(device, VisualizationType.AxisCurrent, description="Current Axis")
                if verbose:
                    syslog.info("\tcurrent axis")
            if device.button_count or device.hat_count:
                self._add_widget(device, VisualizationType.ButtonHat, description="ButtonHat")
                if verbose:
                    syslog.info("\tbutton hat")
            if device.button_count:
                self._add_widget(device, VisualizationType.Button, description="Button")

                if verbose:
                    syslog.info("\tbutton")
            if device.hat_count:
                self._add_widget(device, VisualizationType.Hat, description="Hat")

                if verbose:
                    syslog.info("\that")

        self.devices = devices
        self.plugin_selector.refresh()

    def ensureWidget(self, device: DeviceSummary, visualization: VisualizationType):
        """ensures the widget is created for the given device and visualization type"""
        vc = VisualizationConfig()
        key = vc.getKey(device, visualization)
        if key not in self._viewer_widget_map:
            self._add_widget(device, visualization)

    def _update_layout(self, size: QtCore.QSize = None):
        widget: QtWidgets.QWidget
        margin = 8
        if size:
            width = size.width()
        else:
            width = self.views.width()

        if width == self._layout_width:
            return
        self._layout_width = width

        if self._state_visualizer_widget:
            if not Shiboken.isValid(self._state_visualizer_widget):
                return
            self._state_visualizer_widget.setFixedWidth(width)

        if self._keyboard_visualizer_widget:
            if not Shiboken.isValid(self._keyboard_visualizer_widget):
                return
            self._keyboard_visualizer_widget.setFixedWidth(width)

        target_width = max(0, width - margin)
        for widget in (*self._viewer_widget_map.values(), *self.plugin_selector.panels.values()):
            sub_widget = widget.widget
            if sub_widget and sub_widget.width() != target_width:
                sub_widget.setFixedWidth(target_width)

    def _add_widget(self, device: DeviceSummary, visualization: VisualizationType, description: str | None = None):
        vc = VisualizationConfig()
        key = vc.getKey(device, visualization)
        if key in self._viewer_widget_map:
            return

        widget = VisualizerWidget(key, device=device, vis=visualization, description=description)

        # widget.layout().addWidget(QtWidgets.QLabel(f"visualizer widget for device: [{device.name}] visualization: [{visualization.name}]"))
        widget.closed.connect(lambda key: self.closeSystemWidget(key))
        self._viewer_widget_map[key] = widget
        self._device_key_map[key] = device
        self.views.add_widget(key, widget)

        return widget

    @with_wait_cursor
    def _clear_all(self):
        """clears all items"""

        self.plugin_selector.select_all(False)
        vc = VisualizationConfig()
        for key in self._viewer_widget_map:
            device = vc.getDevice(key)
            _, visualization = key
            vc.setValue(key, device, visualization, False)

        self._clear_joystick_visualizers()
        self.hideKeyboard()
        self.hideState()

        self.vis_selector._clear_selection()
        self.saveKeyboardState(False)
        self.saveStateState(False)
        self.load_viewer_widgets()  # reload devices

    def saveKeyboardState(self, value: bool | None = None):
        """saves the keyboard state"""
        vc = VisualizationConfig()
        device = gremlin.joystick_handling.getDevice(gremlin.shared_state.keyboard_tab_guid)
        if value is None:
            value = self._keyboard_visible
        vc.setValue(vc.keyboard_key, device, VisualizationType.Keyboard, value)

    def saveStateState(self, value: bool | None = None):
        """saves the state visualizer state"""
        vc = VisualizationConfig()
        device = gremlin.joystick_handling.getDevice(gremlin.shared_state.state_tab_guid)
        if value is None:
            value = self._state_visible
        vc.setValue(vc.state_key, device, VisualizationType.State, value)

    def _select_all(self):
        # select keyboard and state

        result = ConfirmBox(
            "Select all non-temporal inputs?",
            "This will select all non-temporal inputs.<br>This could be extremely memory and performance intensive.<br>Are you sure you want to select all?",
            parent=self,
        )
        if not result:
            return

        self._keyboard_visible = True
        self._state_visible = True
        self.vis_selector._select_all()
        self.plugin_selector.select_all(True)

        vc = VisualizationConfig()
        device = gremlin.joystick_handling.getDevice(gremlin.shared_state.state_tab_guid)
        vc.setValue(vc.state_key, device, VisualizationType.State, True)
        device = gremlin.joystick_handling.getDevice(gremlin.shared_state.keyboard_tab_guid)
        vc.setValue(vc.keyboard_key, device, VisualizationType.Keyboard, True)
        self.showState()
        self.showKeyboard()

    def _select_used(self):
        """selects only used inputs"""
        self.vis_selector._select_used()

    def eventFilter(self, widget, event):
        # filter events for keys so the window hotkeys don't interfere with the keyboard repeater
        if self._keyboard_visible:
            # keyboard visible - filter keys
            t = event.type()
            if t in (QtCore.QEvent.Type.KeyPress, QtCore.QEvent.Type.KeyRelease):
                return True
        return super().eventFilter(widget, event)

    @QtCore.Slot()
    def _closed(self):
        """clean up"""
        self._viewer_closed = True
        self._rail_timer.stop()
        el = gremlin.event_handler.EventListener()
        el.profile_loaded.disconnect(self.refresh)
        el.plugin_viewers_changed.disconnect(self.plugin_selector.refresh)
        self.plugin_selector.release()
        el.profile_unhook.disconnect(self.reload)
        el.device_initialized.disconnect(self.refresh)
        el.refresh_devices.disconnect(self.refresh)
        el.maestro_devices_changed.disconnect(self.refresh)
        el.profile_devices_remapped.disconnect(self._refresh_after_remap)
        self._observe_loopback(None)

        self._cleanup_joystick_widgets()

        gremlin.util.clear_layout(self.main_layout)
        self._state_filter_widget = None
        self._state_visualizer_widget = None
        # self._state_buttons.clear()
        self._viewer_widget_map.clear()
        self._device_key_map.clear()
        self._event_data.clear()
        self._visualizer_widgets.clear()

        # sd = gremlin.ui.state_device.StateData()
        # sd.crud.disconnect(self._state_crud)

    def _delete_widget(self, widget):
        gremlin.util.delete_widget(widget)

    @QtCore.Slot()
    @with_wait_cursor
    def _clear(self):
        """clears all widgets"""
        assert gremlin.util.is_ui_thread()
        self.plugin_selector.release()

        self._delete_widget(self._state_filter_widget)
        self._delete_widget(self._state_visualizer_widget)

        self._state_filter_widget = None
        self._state_visualizer_widget = None

        self._delete_widget(self.keyboard_widget)
        self.keyboard_widget = None

        self._delete_widget(self._keyboard_visualizer_widget)
        self._keyboard_visualizer_widget = None

        self._cleanup_joystick_widgets()

        self.views.clear()
        self._visualizer_widgets.clear()
        self._update_ui()

    def reload(self):
        """reloads the ui"""
        if Shiboken.isValid(self):
            gremlin.util.InvokeUiMethod(self._reload_ui)  # refresh the visuals and selectors

    @with_wait_cursor
    def _reload_ui(self):
        if self._viewer_closed or not Shiboken.isValid(self) or not Shiboken.isValid(self.vis_selector):
            return
        show_state = self._state_visible
        show_keyboard = self._keyboard_visible

        self._reload_visualizers_ui()
        self._reload_states_ui()

        if show_state:
            self.showState()
        if show_keyboard:
            self.showKeyboard()

        self.vis_selector.updateSelector()
        self._update_ui()

    @QtCore.Slot(object)
    def _refresh_after_remap(self, _replacements):
        self.refresh()

    def _reload_visualizers_ui(self):
        """rebuilds the viewer widgets after a profile reset"""
        self._delete_widget(self._state_filter_widget)
        self._delete_widget(self._state_visualizer_widget)
        self._delete_widget(self.keyboard_widget)
        self._delete_widget(self._keyboard_visualizer_widget)

        self._state_filter_widget = None
        self._state_visualizer_widget = None
        self.keyboard_widget = None
        self._keyboard_visualizer_widget = None
        self._state_visible = False
        self._keyboard_visible = False

        self._cleanup_joystick_widgets()

        for key, widget in list(self._visualizer_widgets.items()):
            if widget not in (self.keyboard_widget_selector, self.state_widget_selector):
                del self._visualizer_widgets[key]

        self.load_viewer_widgets()

    def refresh(self):
        """refreshes the visualizers"""
        gremlin.util.InvokeUiMethod(self._reload_ui)  # refresh the visuals and selectors

    def _refresh_ui(self):
        self._clear()

        self.vis_selector.updateSelector()
        self._update_ui()

    def getVisualizerIndex(self, key):
        """returns the index of the visualizer in the view container"""
        view_map = self.vis_selector.getViewMap()
        if key in view_map:
            return view_map[key]
        return None

    @QtCore.Slot(DeviceSummary, VisualizationType, bool)
    @with_wait_cursor
    def _add_remove_visualization_widget(self, device: DeviceSummary, visualization: VisualizationType, enabled: bool | None):
        """Adds or removes a visualization widget.

        :param device: the device which is being updated (DeviceSummary)
        :param visualization: the visualization type being updated
        :param enabled: the state - if None, uses the current state
        """

        verbose = gremlin.config.Configuration().verbose_mode_ui
        assert gremlin.util.is_ui_thread()
        if not Shiboken.isValid(self):
            if verbose:
                syslog.info("InputViewer: add/remove widget - C++ GC - dialog no longer valid")
            return

        if verbose:
            syslog.info(f"InputViewer: add/remove widget - device: {device.name} visualization: {visualization.name} enabled: {enabled}")

        vc = VisualizationConfig()
        assert isinstance(device, DeviceSummary), "invalid device object"

        key = vc.getKey(device, visualization)
        if key not in self._viewer_widget_map:
            self._add_widget(device, visualization)
        assert key in self._viewer_widget_map, "visual not registered"
        assert device is not None, "invalid device"
        config = gremlin.config.Configuration()
        verbose = config.verbose_mode_ui
        # verbose = True
        combined_button_hat = config.input_viewer_combine_buttonhats
        if combined_button_hat:
            if visualization in (VisualizationType.Hat, VisualizationType.Button):
                # don't show separate button/hat if in combined mode
                return
        else:
            if visualization == VisualizationType.ButtonHat:
                # don't show combined button/hat if not in combined mode
                return

        vc = VisualizationConfig()

        if enabled is None:
            # use the existing value
            enabled = vc.getValue(device.key, device, visualization)
            if enabled is None:
                enabled = False

        if enabled:
            visualizer_widget = self._viewer_widget_map[key]
            # The displayed content is authoritative if a selector refresh has
            # invalidated its cache. Reuse it instead of adding another panel.
            widget = visualizer_widget.widget
            if widget is not None and Shiboken.isValid(widget):
                self._visualizer_widgets[key] = widget
            else:
                widget = self._visualizer_widgets.get(key, None)
            if widget is None or not Shiboken.isValid(widget):
                # widget does not exist, create
                if verbose:
                    syslog.info(f"\tCreating new vis: {device.name}: {visualization.name}  key: {key}")

                widget = JoystickDeviceWidget(device, visualization)
                visualizer_widget = self._viewer_widget_map[key]
                visualizer_widget.setWidget(widget)
                visualizer_widget.setFixedWidth(self.visualizerWidth)
                if verbose:
                    syslog.info(f"Setting widget for {device.name}: {visualization.name} key: {key}  viewer widget key: [{visualizer_widget.key}]")

                self._visualizer_widgets[key] = widget
                widget.hook()
                if verbose:
                    syslog.info(f"Create new vis: {device.name}: {visualization.name}  key: {key}")

        else:
            if verbose:
                syslog.info(f"\tRemove vis: {device.name}: {visualization.name}  key: {key}")
            if key in self._viewer_widget_map:
                # displayed
                if verbose:
                    syslog.info(f"Remove existing vis: {device.name}: {visualization.name} key: {key}")

                viewer_widget = self._viewer_widget_map[key]
                widget = viewer_widget.widget
                if widget:
                    viewer_widget.setWidget(None)
                    if Shiboken.isValid(widget):
                        widget.unhook()
                        gremlin.util.delete_widget(widget)

                # remove the widget
                if key in self._visualizer_widgets:
                    del self._visualizer_widgets[key]

        # synchronize with selector checkbox
        self.vis_selector.setSelector(key, enabled)

        # store the data
        vc.setValue(key, device, visualization, enabled)

        self._update_ui()

    def populateState(self):
        """execute on UI thread"""
        if Shiboken.isValid(self) and Shiboken.isValid(self._state_visualizer_widget):
            gremlin.util.InvokeUiMethod(self._populateState_ui)

    def _populateState_ui(self, layout):
        self._reload_states_ui()

    def _filter_data(self, state, filter: str) -> bool:
        """custom filter handler - true if the data is included in the filter, false otherwise"""
        import fnmatch

        key_filter = self._state_filter_widget.filter
        if not key_filter:
            return True  # no filter = match
        key = state.key
        if not key:
            # no key = match
            return True

        key = state.key.casefold().strip()
        if key_filter in key:
            return True
        return fnmatch.fnmatch(key, key_filter)

    def _reload_states(self):
        gremlin.util.InvokeUiMethod(self._reload_states_ui)  # ensure on UI thread

    def _reload_states_ui(self):
        """loads or reloads states"""
        if not self._state_visualizer_widget or not Shiboken.isValid(self._state_visualizer_widget):
            return

        self._state_visualizer_widget.reloadStates()

    @with_wait_cursor
    def showKeyboard(self):
        """keyboard device"""
        assert gremlin.util.is_ui_thread()
        if self._keyboard_visible:
            return

        if self.keyboard_widget_selector and not Shiboken.isValid(self.keyboard_widget_selector):
            return

        vc = VisualizationConfig()
        key = vc.keyboard_key
        viewer_widget = self._viewer_widget_map.get(key, None)

        if not viewer_widget or not Shiboken.isValid(viewer_widget):
            # check for C++ GC and/or need to create viewer slot
            device = gremlin.joystick_handling.getDevice(gremlin.shared_state.keyboard_tab_guid)
            viewer_widget = self._add_widget(device, VisualizationType.Keyboard)

        assert viewer_widget is not None, "keyboard view widget not in list yet - did you call load_viewer_widgets() first?"

        widget = self._keyboard_visualizer_widget
        if widget and not Shiboken.isValid(widget):
            # check for C++ GC
            self._keyboard_visualizer_widget = None
            widget = None

        if not widget:
            widget = QtWidgets.QWidget()
            layout = QtWidgets.QVBoxLayout(widget)
            layout.addWidget(CursorPositionLabel(widget))

            self.keyboard_widget = gremlin.ui.virtual_keyboard.QKeyboardWidget(release_wheel=True)
            # self.keyboard_widget.setSizePolicy(QtWidgets.QSizePolicy.Fixed, QtWidgets.QSizePolicy.Fixed)
            self.keyboard_widget.setReadonly(True)

            # place it in a scrolling container
            scroll_area = QtWidgets.QScrollArea()
            scroll_area.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarPolicy.ScrollBarAsNeeded)
            scroll_area.setVerticalScrollBarPolicy(QtCore.Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
            scroll_area.setWidgetResizable(True)
            scroll_area.setWidget(self.keyboard_widget)
            layout.addWidget(scroll_area)

            # layout.addWidget(self.keyboard_widget)

            self.keyboard_widget.hook()
            self._keyboard_visualizer_widget = widget
            self._keyboard_visible = True

            # if self._visualizer_width:
            #     widget.setFixedWidth(self._visualizer_width)

        viewer_widget.setWidget(self._keyboard_visualizer_widget)

        with QtCore.QSignalBlocker(self.keyboard_widget_selector):
            self.keyboard_widget_selector.setChecked(True)

        width = self.visualizerWidth
        viewer_widget.setFixedWidth(width)
        widget.setFixedWidth(width)
        self._keyboard_visible = True
        self._update_ui()

        # save keyboard state
        self.saveKeyboardState()

    @with_wait_cursor
    def hideKeyboard(self):
        if self._keyboard_visible:
            vc = VisualizationConfig()
            key = vc.keyboard_key
            if key in self._viewer_widget_map:
                viewer_widget = self._viewer_widget_map.get(key)
                viewer_widget.clearWidget()
                self._keyboard_visualizer_widget = None

            with QtCore.QSignalBlocker(self.keyboard_widget_selector):
                self.keyboard_widget_selector.setChecked(False)
            self._keyboard_visible = False
            self._update_ui()

            # store the state
            self.saveKeyboardState()

    @with_wait_cursor
    def showState(self):
        """state device"""

        if self._state_visible:
            return

        vc = VisualizationConfig()
        key = vc.state_key

        widget = self._state_visualizer_widget
        if widget and not Shiboken.isValid(widget):
            # check for C++ GC
            self._state_visualizer_widget = None
            widget = None

        # widget holding state information
        if not widget:
            widget = gremlin.ui.state_device.StateVisualizerWidget()
            self._state_visualizer_widget = widget

        viewer_widget = self._viewer_widget_map.get(key, None)
        if not viewer_widget or not Shiboken.isValid(viewer_widget):
            # check for C++ GC and/or need to create viewer slot
            device = gremlin.joystick_handling.getDevice(gremlin.shared_state.state_tab_guid)
            viewer_widget = self._add_widget(device, VisualizationType.State)

        assert viewer_widget is not None, "state view widget not in list yet - did you call load_viewer_widgets() first?"

        # self.populateState()
        viewer_widget.setWidget(widget)
        width = self.visualizerWidth
        viewer_widget.setFixedWidth(width)
        widget.setFixedWidth(viewer_widget.contentsRect().width())

        self._state_visible = True
        self._state_visualizer_widget.populateState()
        self._update_ui()
        # self.views.updateGeometry()

        # store the state
        self.saveStateState()

    @with_wait_cursor
    def hideState(self):
        """hides the state device"""
        if self._state_visible:
            vc = VisualizationConfig()
            key = vc.state_key

            if key in self._viewer_widget_map:
                viewer_widget = self._viewer_widget_map.get(key)
                assert viewer_widget is not None, "state view widget not in list yet - did you call load_viewer_widgets() first?"
                viewer_widget.clearWidget()
                gremlin.util.delete_widget(self._state_visualizer_widget)
                self._state_visualizer_widget = None

            self._state_visible = False
            with QtCore.QSignalBlocker(self.state_widget_selector):
                self.state_widget_selector.setChecked(False)
            self._update_ui()

            # store the state
            self.saveStateState()

    @QtCore.Slot(bool)
    def _toggle_keyboard_widget(self, checked: bool):
        if checked:
            self.showKeyboard()
        else:
            self.hideKeyboard()

        self._keyboard_visible = checked
        vc = VisualizationConfig()
        device = gremlin.joystick_handling.getDevice(gremlin.shared_state.keyboard_tab_guid)
        key = vc.keyboard_key
        vc.setValue(key, device, VisualizationType.State, checked)

    @QtCore.Slot(bool)
    def _toggle_state_widget(self, checked: bool):
        if checked:
            self.showState()
        else:
            self.hideState()

        self._state_visible = checked
        vc = VisualizationConfig()
        key = vc.state_key
        device = gremlin.joystick_handling.getDevice(gremlin.shared_state.state_tab_guid)
        vc.setValue(key, device, VisualizationType.State, checked)

    @QtCore.Slot(bool)
    @with_wait_cursor
    def _toggle_combine_button_hat(self, checked: bool):
        config = gremlin.config.Configuration()
        config.input_viewer_combine_buttonhats = checked

        # rebuild only button/hat visualizers; keep all other active visualizers intact
        self._clear_joystick_visualizers({VisualizationType.Button, VisualizationType.Hat, VisualizationType.ButtonHat})

        self.vis_selector.updateSelector()

    def _clear_joystick_visualizers(self, visualizations: set[VisualizationType] | None = None):
        """Clears active joystick content widgets, optionally filtered by visualization type."""
        for key, viewer_widget in list(self._viewer_widget_map.items()):
            _, visualization = key
            if visualization in (VisualizationType.State, VisualizationType.Keyboard):
                continue
            if visualizations is not None and visualization not in visualizations:
                continue

            widget = viewer_widget.widget if viewer_widget is not None else None
            if widget is not None:
                viewer_widget.setWidget(None)
                if Shiboken.isValid(widget):
                    widget.unhook()
                    gremlin.util.delete_widget(widget)

            if key in self._visualizer_widgets:
                del self._visualizer_widgets[key]

        self._update_ui()

    def _cleanup_joystick_widgets(self):
        for key, widget in self._viewer_widget_map.items():
            if widget is not None and Shiboken.isValid(widget):
                widget.clearWidget()  # unhook the repeater before deleting its container
                widget.hide()
                self.views.remove_widget(key)
        self._viewer_widget_map.clear()

    @QtCore.Slot(bool)
    @with_wait_cursor
    def _toggle_flow_layout(self, checked: bool):
        config = gremlin.config.Configuration()
        config.input_viewer_flow_layout = checked
        self.views.updateLayout()


class InputViewerArea(QtWidgets.QWidget):
    """Holds individual input visualization widgets."""

    def __init__(self, callback: Callable[[QtCore.QSize, QtCore.QSize], None] | None = None, parent=None):
        """Creates a new instance.

        :param parent the parent of this widget
        """
        super().__init__(parent)
        # self._size_changed_callback = callback
        layout = QtWidgets.QVBoxLayout(self)
        # layout.setContentsMargins(4, 0, 4, 0)

        self._viewer_widgets = {}  # holds view widgets by key

        self.scroll_area = QScrollAreaResizeCallback(callback)
        self.scroll_area.setWidgetResizable(True)
        # self.scroll_area.setVerticalScrollBarPolicy(QtCore.Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.scroll_area.setVerticalScrollBarPolicy(QtCore.Qt.ScrollBarPolicy.ScrollBarAlwaysOn)  # prevent flicker with nested scroll areas
        self.scroll_area.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarPolicy.ScrollBarAlwaysOff)

        self.scroll_widget = QtWidgets.QWidget()
        self.scroll_layout = QScrollLayout(self.scroll_widget)
        self.scroll_layout.setVerticalSizeConstraint(QtWidgets.QLayout.SizeConstraint.SetMinimumSize)
        self.scroll_widget.setSizePolicy(QtWidgets.QSizePolicy.Policy.Expanding, QtWidgets.QSizePolicy.Policy.Expanding)

        self.scroll_area.setWidget(self.scroll_widget)
        self.installEventFilter(self)

        layout.addWidget(self.scroll_area)

    def bar(self):
        """returns the vertical scroll bar"""
        return self.scroll_area.verticalScrollBar()

    def eventFilter(self, widget, event):
        if event.type() == QtCore.QEvent.Type.Wheel:
            # trap mouse wheel events and pass them to the hovered widget because the scroll area eats these events
            hovered_widget = QtWidgets.QApplication.widgetAt(event.globalPosition().toPoint())
            if hovered_widget and hasattr(hovered_widget, "handle_wheel_event"):
                hovered_widget.handle_wheel_event(event)
                return True
        return super().eventFilter(widget, event)

    def unhook(self):
        pass

    def add_widget(self, key: tuple, widget, index=None):
        """Adds the specified widget to the visualization area.

        :param widget the widget to add
        """
        assert gremlin.util.is_ui_thread()
        if not Shiboken.isValid(self):
            return

        if key in self._viewer_widgets:
            # remove it first
            current_widget = self._viewer_widgets.get(key)
            if widget == current_widget:
                # same - no need to remove and re-add
                return
            self.remove_widget(key)

        self._viewer_widgets[key] = widget
        self.scroll_layout.addWidget(widget)

    def remove_widget(self, key: tuple):
        """Removes a widget from the visualization area.

        :param widget the widget to remove
        """
        assert gremlin.util.is_ui_thread()
        if key in self._viewer_widgets:
            widget = self._viewer_widgets[key]
            if not Shiboken.isValid(self) or not Shiboken.isValid(widget):
                return
            if hasattr(widget, "unhook"):
                widget.unhook()
            self.scroll_layout.removeWidget(widget)
            del self._viewer_widgets[key]

            gremlin.util.delete_widget(widget)

    def clear(self, *, keep=()):
        """Clear the area, optionally retaining live plugin panels."""
        if not Shiboken.isValid(self):
            return
        for key in list(self._viewer_widgets):
            if key not in keep:
                self.remove_widget(key)

    def scrollToVisualizer(self, key: tuple):
        widget = self._viewer_widgets.get(key)
        if widget is None or not Shiboken.isValid(widget):
            return
        viewport = self.scroll_area.viewport()
        top = widget.mapTo(viewport, QtCore.QPoint()).y()
        bottom = top + widget.height()
        if top >= 0 and bottom <= viewport.height():
            return
        bar = self.scroll_area.verticalScrollBar()
        # A tall visualizer cannot fit in full. Bring its title into view.
        offset = top if top < 0 or widget.height() > viewport.height() else bottom - viewport.height()
        bar.setValue(bar.value() + offset)


_visualization_config = VisualizationConfig()
