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


import ipaddress
import json
import logging
import os
import shutil
import subprocess
import sys
from collections.abc import Callable
from html import escape

from lxml import etree
from psygnal import Signal
from PySide6 import QtCore, QtGui, QtNetwork, QtWidgets
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QAbstractItemView, QLabel, QListWidget, QListWidgetItem
from shiboken6 import Shiboken

import dinput
import gremlin
import gremlin.base_profile
import gremlin.config
import gremlin.event_handler
import gremlin.joystick_handling
import gremlin.process
import gremlin.profile
import gremlin.shared_state
import gremlin.types
import gremlin.util
from dinput import DeviceSummary
from gremlin.clipboard import Clipboard
from gremlin.input_types import InputType
from gremlin.network import (
    REMOTE_CONTROL_MULTICAST_GROUP,
    OverlayFirewallStatus,
    RemoteControlFirewallStatus,
    checkInboundRemoteControlFirewallRule,
    discover_windows_computers,
    ensure_overlay_http_firewall,
    ensureInboundRemoteControlFirewallRule,
)
from gremlin.tabstate import TabData
from gremlin.types import DeviceType
from gremlin.ui import ui_about
from gremlin.ui.ui_common import (
    BaseDialogUi,
    Buttons,
    Color,
    ConfirmBox,
    Icons,
    InputListenerWidget,
    MessageBox,
    MessageBoxWarning,
    MessageBoxYesNo,
    QBoxFrameLayout,
    QCustomThemeDialog,
    QDataCheckbox,
    QDataComboBox,
    QDataDialogButtonBox,
    QDataIPLineEdit,
    QDataLabel,
    QDataLineEdit,
    QDataPushButton,
    QDataRadioButton,
    QDelayWidget,
    QFloatLineEdit,
    QGroupBoxV,
    QHorizontalLine,
    QIconLabel,
    QInfoBox,
    QIntLineEdit,
    QLineEdit,
    QOperationDialog,
    QPathLineItem,
    QRememberDialog,
    QScrollableWidget,
    QWarningWidget,
    clear_layout,
    get_mode_list,
    get_text_width,
    getFlowContainer,
    getGridContainer,
    getHContainer,
    getVContainer,
    synchronize_grids,
)
from gremlin.util import load_icon

# autostart registry key
REG_KEY = "GremlinEx"

syslog = logging.getLogger("system")


class ProfileOptionsUi(QRememberDialog):
    """UI to set individual profile settings"""

    start_mode_changed = Signal(str)  # when the start mode changes

    def __init__(self, mode=None, parent=None):
        """creates a mode UI - if a mode is specified - selects that mode to start"""
        super().__init__(self.__class__.__name__, parent=parent)

        # make modal
        self.setWindowModality(QtCore.Qt.ApplicationModal)

        min_min_sp = QtWidgets.QSizePolicy(QtWidgets.QSizePolicy.Minimum, QtWidgets.QSizePolicy.Minimum)
        exp_min_sp = QtWidgets.QSizePolicy(QtWidgets.QSizePolicy.MinimumExpanding, QtWidgets.QSizePolicy.Minimum)

        # Actual configuration object being managed
        self.config = gremlin.config.Configuration()
        self.setMinimumWidth(400)

        self.mode_list = []
        self.profile = gremlin.shared_state.current_profile

        self.setWindowTitle("Profile Options")

        self.main_layout = QtWidgets.QVBoxLayout(self)

        self.numlock_off_widget = QDataCheckbox(
            "Force numlock off when profile start (Profile)",
            tooltip="When enabled, the numlock key will be turned off when the profile (re)activates",
            checked=self.profile.get_force_numlock(),
            callback=self._numlock_force_cb,
        )

        self.numlock_on_widget = QDataCheckbox(
            "Force numlock on when profile start (Profile)",
            tooltip="When enabled, the numlock key will be turned on when the profile (re)activates",
            checked=self.profile.get_force_numlock_on(),
            callback=self._numlock_force_on_cb,
        )

        self.profile: gremlin.base_profile.Profile = gremlin.shared_state.current_profile
        self.start_label = QtWidgets.QLabel("Start Mode")
        self.start_label.setSizePolicy(min_min_sp)
        self.start_mode_selector = QDataComboBox(
            tooltip="Selects the startup mode when the profile is activated and the restore last mode option is not set",
        )
        self.start_mode_selector.setSizePolicy(exp_min_sp)
        self.start_mode_selector.setMinimumContentsLength(20)
        self.start_mode_selector.currentIndexChanged.connect(self._start_mode_changed_cb)

        widgets = [
            self.start_mode_selector,
        ]

        self.container_start_mode_widget = getHContainer(widgets, "Start Mode:", widget_only=True)

        # Restore last mode on profile activate
        self.activate_restore_mode = QDataCheckbox(
            "Restore last mode on start",
            tooltip="When set, the last mode used by this profile will be set whenever the profile is activated",
            checked=self.profile.get_restore_mode(),
            callback=self._restore_mode_cb,
        )

        self.close_button = QDataPushButton("Close", callback=self._close_cb)

        close_button_widget = getHContainer([self.close_button, "||"], widget_only=True, auto_size=True)
        self.main_layout.addWidget(self.numlock_off_widget)
        self.main_layout.addWidget(self.numlock_on_widget)
        self.main_layout.addWidget(self.activate_restore_mode)
        self.main_layout.addWidget(self.container_start_mode_widget)
        from gremlin.ui.profile_settings import ProfileOutputProcessWidget

        self.main_layout.addWidget(ProfileOutputProcessWidget(self.profile.settings))
        telemetry_button = Buttons.getEditWidget(label="Telemetry…", callback=self._show_telemetry_settings)
        self.main_layout.addWidget(getHContainer([telemetry_button, "||"], widget_only=True))
        self.main_layout.addWidget(close_button_widget)

        self.populate_selector(mode)
        self._update_ui()

    def _show_telemetry_settings(self):
        from gremlin.telemetry.settings import show_telemetry_settings

        show_telemetry_settings(self)

    def populate_selector(self, mode=None):

        self.start_mode_selector.currentIndexChanged.disconnect(self._start_mode_changed_cb)
        while self.start_mode_selector.count() > 0:
            self.start_mode_selector.removeItem(0)

        start_mode = mode if mode else self.profile.get_start_mode()
        default_mode = self.profile.get_default_mode()
        if start_mode not in self.mode_list:
            # the start mode no longer exists - use the default mode
            syslog.warning(f"Specified start mode {start_mode} no longer exists - using default mode {default_mode}")
            default_mode = self.profile.get_default_mode()
            start_mode = default_mode
            self.profile.set_start_mode(default_mode)

        mode_list = get_mode_list(gremlin.shared_state.current_profile)
        current_index = 0
        self.mode_list = []
        for index, (display_name, mode_name) in enumerate(mode_list):
            self.start_mode_selector.addItem(display_name, mode_name)
            if mode_name == start_mode:
                current_index = index
            self.mode_list.append(mode_name)

        self.start_mode_selector.setCurrentIndex(current_index)

        self.start_mode_selector.currentIndexChanged.connect(self._start_mode_changed_cb)

    @QtCore.Slot(bool)
    def _numlock_force_cb(self, checked: bool):
        self.profile.set_force_numlock(checked)
        self._update_ui()

    @QtCore.Slot(bool)
    def _numlock_force_on_cb(self, checked: bool):
        self.profile.set_force_numlock_on(checked)

    def _update_ui(self):
        enabled = not self.numlock_off_widget.isChecked()
        self.numlock_on_widget.setEnabled(enabled)

    @QtCore.Slot(bool)
    def _restore_mode_cb(self, checked: bool):
        self.profile.set_restore_mode(checked)

    def _close_cb(self):
        self.close()

    @QtCore.Slot(int)
    def _start_mode_changed_cb(self, index):
        mode_name = self.mode_list[index]
        self.profile.set_start_mode(mode_name)
        self.start_mode_changed.emit(mode_name)


class NetworkComputerPicker(QOperationDialog):
    """Choose an IPv4 address found by Windows Network Discovery."""

    def __init__(self, parent, target):
        super().__init__(self.__class__.__name__, parent=parent)
        self.setWindowTitle("Network Computers")
        self._target = target
        self._computers = QDataComboBox()
        self._computers.setAccessibleName("Discovered network computers")
        self.content_layout.addWidget(QDataLabel(f"Select the {target} and its IPv4 address"))
        self.content_layout.addWidget(self._computers)

        self._select = QDataPushButton("Select", clicked=self.accept)
        self._cancel = QDataPushButton("Cancel", clicked=self.reject)
        self.button_layout.addStretch()
        self.button_layout.addWidget(getHContainer([self._select, self._cancel], auto_size=True, widget_only=True))

        self._submit(
            operation=discover_windows_computers,
            complete=self._populate,
            message="Looking for computers…",
            request_name="GEX Network Discovery",
        )

    @property
    def address(self):
        return self._computers.currentData()

    def _populate(self, computers):
        if not computers:
            self.status_widget.setText(f"Windows Network Discovery returned no computers with IPv4 addresses. Enter the {self._target} address manually.")
            return

        for name, address in computers:
            self._computers.addItem(f"{name} ({address})", address)
        self.status_widget.clear()

    def _update_ui(self):
        can_select = not self._busy and self._computers.count() > 0
        self._computers.setEnabled(can_select)
        self._select.setEnabled(can_select)
        self._cancel.setEnabled(not self._busy)


def _network_computer_browse_button(dialog, select_address, *, target="server", label="Browse…"):
    """Create a button that opens the Windows Network Discovery picker."""

    def browse():
        picker = NetworkComputerPicker(dialog, target)
        if picker.exec() == QtWidgets.QDialog.DialogCode.Accepted:
            select_address(picker.address)
        picker.deleteLater()

    button = QDataPushButton(label, clicked=browse)
    button.setAutoDefault(False)
    button.setToolTip("Choose an IPv4 address from discoverable local computers.")
    return button


class HostIpDialog(QOperationDialog):
    """Select a local interface or enter the address of a network host."""

    def __init__(self, host_ip: str | None = None, parent=None, *, browse_network=False):
        """
        :param host_ip: current host IP to display (optional)"""
        super().__init__(self.__class__.__name__, parent=parent)

        self._host_ip = host_ip
        self._ip_list = gremlin.util.getHostIp()  # get list of host IPs
        self.setWindowTitle("Broadcast Server" if browse_network else "Host IP Selection")
        self.status_widget.setVisible(browse_network)
        self._existing_only = False  # true if the dialog should only allow selecting an existing IP

        self._address_form = QtWidgets.QWidget()
        grid_layout = QtWidgets.QGridLayout(self._address_form)

        self._ip_list_widget = QDataComboBox()
        w = get_text_width("888.888.888.888 ")
        self._ip_list_widget.setMinimumWidth(w)
        self._ip_list_widget.currentIndexChanged.connect(self._ip_selection_changed)

        self._host_ip_widget = QDataIPLineEdit()
        self._host_ip_widget.setMinimumWidth(w)
        self._host_ip_widget.setText(self._host_ip or "")
        self._host_ip_widget.textChanged.connect(self._ip_host_changed)

        self._instruction_widget = QtWidgets.QLabel()

        refresh_widget = QDataPushButton()
        refresh_widget.setToolTip("Refresh")
        refresh_widget.clicked.connect(self._update_ip)
        icon = gremlin.util.load_icon("ei.refresh")
        refresh_widget.setIcon(icon)
        refresh_widget.setMaximumWidth(24)

        row = 0

        grid_layout.addWidget(self._instruction_widget, row, 0, 1, -1)

        row += 1
        grid_layout.addWidget(QtWidgets.QLabel("Local IPs" if browse_network else "Available IPs:"), row, 0)
        grid_layout.addWidget(self._ip_list_widget, row, 1)
        grid_layout.addWidget(refresh_widget, row, 2)
        grid_layout.addWidget(QtWidgets.QLabel(""), row, 3)
        row += 1

        grid_layout.addWidget(QtWidgets.QLabel("Server IPv4" if browse_network else "Host IP:"), row, 0)
        grid_layout.addWidget(self._host_ip_widget, row, 1)
        if browse_network:
            grid_layout.addWidget(_network_computer_browse_button(self, self._select_network_address), row, 2, 1, 2)

        grid_layout.setColumnStretch(3, 2)
        self.content_layout.addWidget(self._address_form)

        self._ok_button = QDataPushButton("OK", clicked=self._ok_cb)
        self._cancel_button = QDataPushButton("Cancel", clicked=self.reject)

        widget = getHContainer([self._ok_button, self._cancel_button], left_stretch=True, auto_size=True, widget_only=True)
        self.button_layout.addWidget(widget)

        self._update_ip()
        self._update_ui()

    def setExistingOnly(self, value: bool):
        """controls if the IP address can be random or must exist"""
        self._existing_only = value

        self._update_ip()
        self._update_ui()

    def _update_ip(self):
        """updates the available IP addresses"""
        self._ip_list = gremlin.util.getHostIp()  # get updated list of host IPs
        with QtCore.QSignalBlocker(self._ip_list_widget):
            self._ip_list_widget.clear()
            self._ip_list_widget.addItems(self._ip_list)
            self._ip_list_widget.setCurrentIndex(self._ip_list_widget.findText(self._host_ip or ""))

    def _update_ui(self):
        for widget in (self._address_form, self._ok_button, self._cancel_button):
            widget.setEnabled(not self._busy)
        self._host_ip_widget.setReadOnly(self._existing_only)

        msg = "Select an existing IP address from the drop down list:" if self._existing_only else "Select an IP address:"
        self._instruction_widget.setText(msg)

    @QtCore.Slot()
    def _ip_selection_changed(self):
        """drop down changed"""
        self._host_ip = self._ip_list_widget.currentText()
        with QtCore.QSignalBlocker(self._host_ip_widget):
            self._host_ip_widget.setText(self._host_ip)

    @QtCore.Slot()
    def _ip_host_changed(self):
        self._host_ip = self._host_ip_widget.text().strip()

    def _select_network_address(self, address):
        if address is not None:
            self._host_ip_widget.setText(address)

    @QtCore.Slot()
    def _ok_cb(self):
        if self._busy:
            return
        if not self._existing_only:
            try:
                self._host_ip = str(ipaddress.IPv4Address(self._host_ip))
            except ipaddress.AddressValueError:
                self.status_widget.setText("Enter a valid server IPv4 address.")
                self.status_widget.show()
                self._host_ip_widget.setFocus()
                return
        self.accept()

    def reject(self):
        if not self._busy:
            super().reject()


class RemoteClientsDialog(QOperationDialog):
    """Manage the client catalog shared by profiles on this instance."""

    def __init__(self, parent=None):
        from gremlin.remote import remote_client, remote_control

        super().__init__(self.__class__.__name__, parent=parent)
        self.setWindowTitle("Remote Clients")
        self.resize(480, 320)
        self._control = remote_control
        self._catalog_entries = None

        msg = "The list of clients shown here are the named clients known to this instance.  All GEX clients will receive output whether on this list or not, however only the clients on the list below can be actively managed by the profile at runtime."
        info_widget = QInfoBox(msg)
        self.content_layout.addWidget(info_widget)

        clients_group = QGroupBoxV("Known clients")
        self._catalog = QScrollableWidget(stretch=False, horizontal_scroll=False)
        self._catalog.setAccessibleName("Known remote clients")
        self._catalog.getLayout().setAlignment(Qt.AlignmentFlag.AlignTop)
        self._catalog.setMinimumHeight(150)
        clients_group.addWidget(self._catalog)
        self.content_layout.addWidget(clients_group, 1)

        self._address = QLineEdit()
        self._address.setPlaceholderText("IPv4 address or network name")
        self._address.setAccessibleName("Client address")
        self._address.textChanged.connect(self._update_ui)
        self._address.returnPressed.connect(self._add_client)
        self._browse = _network_computer_browse_button(self, self._select_network_address, target="client")
        self._add = QDataPushButton("Add", clicked=self._add_client)
        self.content_layout.addWidget(getHContainer([(self._address, 1), self._browse, self._add], right_stretch=False, widget_only=True))

        self._auto_discover = QDataPushButton(
            "Auto Discover",
            clicked=self._discover_clients,
            tooltip="Add computers found by Windows Network Discovery to the shared client list.",
        )
        self._refresh = QDataPushButton(
            "Refresh GEX Clients",
            clicked=remote_client.requestIdentify,
            tooltip="Ask running GEX clients to register with this instance.",
        )
        self._close = QDataPushButton("Close", clicked=self.accept)
        for button in (self._add, self._auto_discover, self._refresh, self._close):
            button.setAutoDefault(False)
        self.button_layout.addWidget(self._auto_discover)
        self.button_layout.addWidget(self._refresh)
        self.button_layout.addStretch()
        self.button_layout.addWidget(getHContainer(self._close, auto_size=True, widget_only=True))

        catalog_changed = gremlin.event_handler.EventListener().remote_control_client_change
        refresh = self._refresh_catalog
        catalog_changed.connect(refresh)
        self._catalog.getLayout().destroyed.connect(lambda: catalog_changed.disconnect(refresh))
        self._refresh_catalog()
        self._update_ui()

    @QtCore.Slot()
    def _refresh_catalog(self):
        if not Shiboken.isValid(self) or not Shiboken.isValid(self._catalog.getLayout()):
            return
        from gremlin.remote import remote_client_row_label

        clients = self._control.getKnownClients()
        if clients == self._catalog_entries:
            return
        self._catalog_entries = clients
        self._catalog.clear()
        if not clients:
            self._catalog.addWidget(QDataLabel("No clients are saved. Add an address or use Auto Discover."))
            return

        for address, details in sorted(clients.items()):
            label = remote_client_row_label(address, details)
            delete_label = f"Delete client {address}"
            delete = Buttons.getDeleteWidget(tooltip=delete_label, no_keyboard=False)
            delete.clicked.connect(lambda _checked=False, address=address: self._delete_client(address))
            delete.setAccessibleName(delete_label)
            delete.setAutoDefault(False)
            self._catalog.addWidget(getHContainer([(label, 1), delete], right_stretch=False, widget_only=True))

    @QtCore.Slot()
    def _update_ui(self):
        self._catalog.setEnabled(not self._busy)
        self._address.setEnabled(not self._busy)
        self._browse.setEnabled(not self._busy)
        self._add.setEnabled(not self._busy and bool(self._address.text().strip()))
        self._auto_discover.setEnabled(not self._busy)
        self._refresh.setEnabled(not self._busy and self._control.remoteEnabled())
        self._close.setEnabled(not self._busy)

    def _select_network_address(self, address):
        if address is not None:
            self._address.setText(address)

    @QtCore.Slot()
    def _discover_clients(self):
        self._submit(
            operation=discover_windows_computers,
            complete=self._discovery_complete,
            message="Looking for computers…",
            request_name="GEX Network Discovery",
        )

    def _discovery_complete(self, computers: list[tuple[str, str]]):
        if not computers:
            self.status_widget.setText("Windows Network Discovery found no computers with IPv4 addresses.")
            return

        # A computer with several network interfaces can appear once per IPv4 address.
        found = len({name for name, _ in computers})
        if found > 10:
            MessageBoxWarning(
                title="Remote Client Discovery",
                prompt=f"Windows Network Discovery found {found} computers on the local network.",
                parent=self,
            )
        try:
            added = self._control.addDiscoveredClients(computers)
        except OSError as error:
            self.status_widget.setText(f"Could not save discovered clients. {error}")
            return

        noun = "computer" if found == 1 else "computers"
        self.status_widget.setText(f"Found {found} network {noun} and added {added} to the client list.")

    @QtCore.Slot()
    def _add_client(self):
        if not self._add.isEnabled():
            return
        try:
            self._control.addKnownClient(self._address.text())
        except (OSError, ValueError) as error:
            self.status_widget.setText(str(error))
            return
        self._address.clear()
        self.status_widget.clear()

    def _delete_client(self, address):
        if self._busy:
            return
        try:
            self._control.removeKnownClient(address)
        except OSError as error:
            self.status_widget.setText(str(error))
            return
        self.status_widget.clear()

    def reject(self):
        if not self._busy:
            super().reject()


def show_remote_clients(parent):
    dialog = RemoteClientsDialog(parent)
    dialog.exec()
    dialog.deleteLater()


class FirewallRuleDialog(QOperationDialog):
    """UI for checking and managing inbound firewall rules."""

    def __init__(self, parent=None, *, port=None, host=None):
        super().__init__(self.__class__.__name__, parent=parent)
        self.setWindowTitle("Firewall Check")
        self.config = gremlin.config.Configuration()
        self._all_hosts = self.config.remote_control_firewall_all_hosts
        # A broadcasting server also receives the connection test's unicast request.
        self._include_unicast = self.config.enable_remote_broadcast
        self.rule_target = None

        any_host = QDataRadioButton("Allow from any host", checked=self._all_hosts)
        specific_host = QDataRadioButton("Allow from a specific host", checked=not self._all_hosts)
        any_host.toggled.connect(self._handle_firewall_rule_option_changed)
        self._scope_widget = getHContainer([any_host, specific_host], widget_only=True)
        self.content_layout.addWidget(self._scope_widget)

        self.host_widget = QDataIPLineEdit(self.config.broadcast_host_ip if host is None else host)
        self.host_widget.editingFinished.connect(self._update_status)
        browse_button = _network_computer_browse_button(self, self._select_network_address)
        self.host_container = getHContainer([self.host_widget, browse_button], "Server IPv4", widget_only=True)
        self.content_layout.addWidget(self.host_container)

        self.port_widget = QIntLineEdit(
            value=port if port is not None else self.config.server_port,
            min_range=4096,
            max_range=65535,
            tooltip="Local UDP port for this inbound firewall rule.",
        )
        self.port_widget.editingFinished.connect(self._update_status)
        self.content_layout.addWidget(getHContainer(self.port_widget, "UDP port", widget_only=True))

        self._add_button = QDataPushButton("Check / Add Rule", clicked=self._execute)
        self._add_button.setAutoDefault(False)
        self._add_button.setToolTip("Use an existing inbound rule or add one if needed, then apply these settings to Options.")
        self._apply_button = QDataPushButton("Apply", clicked=self._apply)
        self._apply_button.setDefault(True)
        self._apply_button.setToolTip("Apply these settings to Options.")
        self._cancel_button = QDataPushButton("Cancel", clicked=self.reject)
        self.button_layout.addWidget(getHContainer(["||", self._add_button, self._apply_button, self._cancel_button], widget_only=True, auto_size=True))

        self._update_status()
        self._update_ui()

    def _select_network_address(self, address):
        if address is not None:
            self.host_widget.setText(address)
        self._update_status()

    def _rule_target(self):
        port = self.port_widget.value()
        if port is None or not 4096 <= port <= 65535:
            self.status_widget.setText("Enter a UDP port from 4096 to 65535.")
            return None
        host = None
        if not self._all_hosts:
            try:
                address = ipaddress.IPv4Address(self.host_widget.text().strip())
            except ipaddress.AddressValueError:
                address = None
            if address is None or address.is_multicast or address.is_unspecified or int(address) == 0xFFFFFFFF:
                self.status_widget.setText("Enter the server's unicast IPv4 address.")
                return None
            host = str(address)
        return port, host

    def _update_status(self):
        if self._busy:
            return
        target = self._rule_target()
        if target is None:
            return
        port, host = target
        try:
            status = checkInboundRemoteControlFirewallRule(port, host, include_unicast=self._include_unicast)
        except OSError as err:
            syslog.warning("Firewall Check: %s", err)
            self.status_widget.setText(str(err))
        else:
            self._show_rule_status(status, port, host)

    def _show_rule_status(self, status, port, host):
        traffic = f"UDP multicast to {REMOTE_CONTROL_MULTICAST_GROUP}:{port} from {host or 'any host'}"
        if status is RemoteControlFirewallStatus.FOUND:
            message = f"An enabled inbound rule covers {traffic}."
        elif status is RemoteControlFirewallStatus.BLOCKED:
            message = f"Windows Firewall blocks {traffic}. Review the inbound block rule or active firewall profile."
        elif status is RemoteControlFirewallStatus.MANAGED:
            message = f"Windows Firewall policy prevents adding a local rule for {traffic}."
        else:
            message = f"No matching inbound allow rule covers {traffic} on the active firewall profiles."
        self.status_widget.setText(message)

    def _execute(self):
        target = self._rule_target()
        if target is None:
            return
        port, host = target
        include_unicast = self._include_unicast
        self._submit(
            operation=lambda: ensureInboundRemoteControlFirewallRule(port, host, include_unicast=include_unicast),
            complete=lambda status: self._complete(status, port, host),
            message="Checking the inbound firewall rule...",
            request_name="firewall rule operation",
        )

    def _complete(self, status, port, host):
        if status is RemoteControlFirewallStatus.FOUND:
            self.rule_target = port, host
            self.accept()
        else:
            self._show_rule_status(status, port, host)

    def _apply(self):
        self.rule_target = self._rule_target()
        if self.rule_target is not None:
            self.accept()

    def _handle_firewall_rule_option_changed(self, all_hosts):
        self._all_hosts = all_hosts
        self._update_ui()
        self._update_status()

    def _update_ui(self):
        self.host_container.setVisible(not self._all_hosts)
        for widget in (self._scope_widget, self.host_container, self.port_widget, self._add_button, self._apply_button, self._cancel_button):
            widget.setEnabled(not self._busy)

    def reject(self):
        if not self._busy:
            super().reject()


class OverlayWebSettingsWidget(QtWidgets.QWidget):
    """Web server controls shared by Options and the editor."""

    changed = Signal()

    def __init__(self, config, parent=None):
        super().__init__(parent)
        from gremlin.ui.obs_overlay.websocket_server import lan_ipv4_addresses

        self._config = config

        self._overlay_enabled = QDataCheckbox(
            "Enable overlay",
            tooltip="Enable or disable the GEX overlay feature",
            callback=self._handle_overlay_enabled_changed,
        )
        self._services = QDataCheckbox("Enable web services")
        self._design_mode = QDataCheckbox(
            "Keep web server running in design mode",
            tooltip="Serve the loaded profile’s Web pages while the profile is stopped.",
        )
        self._port = QtWidgets.QSpinBox()
        self._port.setRange(1024, 65534)
        self._port.setKeyboardTracking(False)
        self._port.setToolTip("Fixed HTTP port shared by all Web panel pages.")
        find_port = QDataPushButton(
            "Find available port",
            tooltip="Find an available HTTP port with the next port free for WebSocket.",
            clicked=self._find_port,
        )
        self._firewall = QDataPushButton(
            "Firewall Setup…",
            tooltip="Check or add a Private-network inbound TCP rule for the Web server port.",
            clicked=self._configure_firewall,
        )
        self._host = QDataComboBox(
            auto_adjust=False,
            wheel_enabled=False,
            tooltip="Choose the host IP address on the same network as your browser.",
        )
        self._host.setAccessibleName("Host IP")
        self._host.addItems(lan_ipv4_addresses())
        self._url = QDataLineEdit(
            "",
            width=220,
            tooltip="Link for the selected Web panel, or the first Web page if a different overlay is selected.",
        )
        self._url.setReadOnly(True)
        self._url.setAccessibleName("LAN URL")
        copy_button = Buttons.getCopyWidget("Copy URL to clipboard", callback=self._copy_url)
        copy_button.setAccessibleName("Copy URL")

        self._form = QtWidgets.QFormLayout()
        self._form.addRow("Web server port", getHContainer([self._port, find_port, self._firewall, "||"], widget_only=True))
        self._form.addRow("Host IP", self._host)
        self._form.addRow("LAN URL", getHContainer([self._url, copy_button, "||"], widget_only=True))
        layout = QtWidgets.QVBoxLayout(self)

        layout.addWidget(self._overlay_enabled)
        layout.addWidget(self._services)
        layout.addLayout(self._form)
        layout.addWidget(self._design_mode)

        layout.addWidget(QWarningWidget("Changes to this page require a GEX restart to take effect."))
        layout.addStretch()

        self._services.toggled.connect(self._on_changed)
        self._design_mode.toggled.connect(self._on_changed)
        self._port.valueChanged.connect(self._on_changed)
        self._host.currentIndexChanged.connect(self._refresh_url)
        self.load()

    def load(self):
        with (
            QtCore.QSignalBlocker(self._overlay_enabled),
            QtCore.QSignalBlocker(self._services),
            QtCore.QSignalBlocker(self._design_mode),
            QtCore.QSignalBlocker(self._port),
        ):
            self._overlay_enabled.setChecked(self._config.overlay_enabled)
            self._services.setChecked(self._config.overlay_web_services_enabled)
            self._design_mode.setChecked(self._config.overlay_web_server_in_design_mode)
            self._port.setValue(self._config.overlay_web_port)
        self._refresh_controls()

    def save(self):
        self._port.interpretText()
        enabled = self._services.isChecked()
        if not enabled and self._config.overlay_web_services_enabled:
            self._config.overlay_web_services_enabled = False
        port = self._port.value()
        if port != self._config.overlay_web_port:
            self._config.overlay_web_port = port
        design_mode = self._design_mode.isChecked()
        if design_mode != self._config.overlay_web_server_in_design_mode:
            self._config.overlay_web_server_in_design_mode = design_mode
        if enabled and not self._config.overlay_web_services_enabled:
            self._config.overlay_web_services_enabled = True

    def _handle_overlay_enabled_changed(self, checked):
        self._config.overlay_enabled = checked
        self._refresh_controls()
        self.changed.emit()

    def _on_changed(self):
        self._refresh_controls()
        self.changed.emit()

    def _refresh_controls(self):
        enabled = self._config.overlay_enabled
        self._services.setEnabled(enabled)
        enabled = enabled and self._config.overlay_web_services_enabled
        self._design_mode.setEnabled(enabled)
        self._firewall.setEnabled(enabled)
        self._form.setEnabled(enabled)
        self._refresh_url()

    def _refresh_url(self):
        from gremlin.ui.obs_overlay import OverlayManager
        from gremlin.ui.obs_overlay.websocket_server import overlay_web_url

        manager = OverlayManager.instance
        page_id = manager.web_link_target()[0] if manager is not None else None
        self._url.setText(overlay_web_url(self._host.currentText(), self._port.value(), page_id))

    def _copy_url(self):
        self._refresh_url()
        QtWidgets.QApplication.clipboard().setText(self._url.text())
        QtWidgets.QToolTip.showText(QtGui.QCursor.pos(), "URL copied", self)

    def _find_port(self):
        from gremlin.ui.obs_overlay.websocket_server import find_free_http_ws_ports

        try:
            http_port, _ = find_free_http_ws_ports(self._port.value())
        except RuntimeError as err:
            QtWidgets.QMessageBox.warning(self, "Web panel", str(err))
        else:
            self._port.setValue(http_port)

    def _configure_firewall(self):
        self._port.interpretText()
        OverlayFirewallDialog(self._port.value(), self).exec()


class OverlayWebConfigureDialog(QtWidgets.QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Configure Web Server")
        self._settings = OverlayWebSettingsWidget(gremlin.config.Configuration())
        buttons = QDataDialogButtonBox(QtWidgets.QDialogButtonBox.StandardButton.Ok | QtWidgets.QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout = QtWidgets.QVBoxLayout(self)
        layout.addWidget(self._settings)
        layout.addWidget(buttons)

    def accept(self):
        self._settings.save()
        super().accept()


class OverlayFirewallDialog(QOperationDialog):
    def __init__(self, port: int, parent=None):
        super().__init__(self.__class__.__name__, parent=parent)
        self.setWindowTitle("Web Server Firewall Setup")
        self.content_layout.addWidget(QLabel(f"GEX Web Server on TCP port {port} · Private networks"))
        self._close_button = QDataPushButton("Close", clicked=self.reject)
        self.button_layout.addStretch()
        self.button_layout.addWidget(getHContainer(self._close_button, auto_size=True, widget_only=True))
        QtCore.QTimer.singleShot(
            0,
            self,
            lambda: self._submit(
                operation=lambda: ensure_overlay_http_firewall(port),
                complete=self._show_status,
                message="Checking the inbound firewall rule…",
                request_name="overlay firewall setup",
            ),
        )

    def _show_status(self, status):
        if status is OverlayFirewallStatus.FOUND:
            self.status_widget.setText("An enabled inbound rule allows HTTP traffic from the local network.")
        elif status is OverlayFirewallStatus.BLOCKED:
            self.status_widget.setText("Windows Firewall blocks this traffic on the Private profile.")
        elif status is OverlayFirewallStatus.MANAGED:
            self.status_widget.setText("Windows Firewall policy prevents adding a local rule.")

    def _update_ui(self):
        self._close_button.setEnabled(not self._busy)

    def reject(self):
        if not self._busy:
            super().reject()


class OptionsDialog(BaseDialogUi):
    """UI allowing the configuration of a variety of options."""

    queue_refresh = Signal()  # refresh request

    def __init__(self, parent=None):
        """Creates a new options UI instance.

        :param parent the parent of this widget
        """

        # default size is 1/3 of the screen
        super().__init__(self.__class__.__name__, width=-1, height=-1, parent=parent)

        # Actual configuration object being managed
        self._reload_needed = False  # true if UI reload is needed on option changes
        self._remote_connection_test = None
        self.restart_requested = False
        self.config = gremlin.config.Configuration()

        preferred = self.preferredSize()
        self.resize(preferred)  # read default size or size hint
        self._max_content_width = 800

        self._custom_host_name = self.config.custom_host_name  # to detect changes

        self.setWindowTitle("Options")

        self.dialog_layout = QtWidgets.QVBoxLayout()
        self.main_layout = QtWidgets.QVBoxLayout(self)
        self.main_layout.addLayout(self.dialog_layout)
        self.tab_container = QtWidgets.QTabWidget()
        self.tab_container.setStyleSheet(Color().cssTab())
        self.main_layout.addWidget(self.tab_container)

        self.closed.connect(self._save_on_close_cb)

        self._create_general_page()
        # self._create_exec_page() disable for now
        self._create_ui_options_page()
        self._create_filter_page()
        self._create_remote_control_page()
        self._create_tts_page()
        self._create_profile_page()
        self._create_verbose_page()
        self._create_osc_page()
        self._create_streamdeck_page()
        # Keep the settings accessible even when the main Overlay/Web editor is disabled.
        self._create_overlay_page()
        self._create_vigem_page()
        self._create_simconnect_page()
        self._create_reporting_page()
        self._create_runtime_page()
        self._create_modules_page()
        self._create_hidhide_page()

        # closing bar
        close_button = QDataPushButton("Close")
        close_button.clicked.connect(self.close)
        close_button.setToolTip("Save options and close")

        clear_windows = QDataPushButton("Clear Window Data")
        clear_windows.clicked.connect(self.config.clearWindowData)
        clear_windows.setToolTip("Clear dialog position and size data")

        options_container = QtWidgets.QWidget()
        options_layout = QtWidgets.QHBoxLayout(options_container)

        options_layout.addWidget(clear_windows)
        options_layout.addStretch()
        options_layout.addWidget(getHContainer(close_button, auto_size=True, widget_only=True))

        self.main_layout.addWidget(options_container)

        # select the last used tab
        index = self.config.last_options_tab
        if index != self.tab_container.currentIndex():
            self.tab_container.setCurrentIndex(index)

        self.queue_refresh.connect(self._populate_map)

        self._update_highlight_options()  # update highlight state for checkboxes

        self.tab_container.currentChanged.connect(self._tab_changed_cb)
        # self.setMinimumWidth(self._max_content_width)

    def sizeHint(self):
        # recommended size
        return QtCore.QSize(500, 300)

    @property
    def reload_profile(self) -> bool:
        """true if UI must refresh/profile reload after options changed"""
        return self._reload_needed

    def confirmClose(self, event):
        """override ability to close"""
        import gremlin.util

        self._profile_mapper.validate()
        if self._profile_mapper.valid:
            event.accept()
        else:
            # set the tab to the proper item

            # update the map with the errors
            self._populate_map()

            index = 1  # profile tab
            if index != self.tab_container.currentIndex():
                self.tab_container.setCurrentIndex(index)
            # display a message box
            message_box = QtWidgets.QMessageBox()
            message_box.setIcon(QtWidgets.QMessageBox.Icon.Warning)
            message_box.setText("Configuration Error")
            message_box.setInformativeText("The configuration is invalid.<br/>Press cancel to return,<br>or discard to remove the invalid entries.")
            message_box.setStandardButtons(QtWidgets.QMessageBox.StandardButton.Cancel | QtWidgets.QMessageBox.StandardButton.Discard)
            gremlin.util.centerDialog(message_box)
            result = message_box.exec()
            if result == QtWidgets.QMessageBox.StandardButton.Discard:
                event.accept()
            else:
                event.ignore()

        if event.isAccepted():
            enabled_modules = [name for setting, name in self._initially_disabled_modules.items() if getattr(self.config, setting)]
            if enabled_modules:
                MessageBoxYesNo(
                    title="Restart Required",
                    prompt="Restart GEX now to use the newly enabled features?",
                    informative_text=", ".join(enabled_modules),
                    callback=self._handle_restart_choice,
                    parent=self,
                    default_button=QtWidgets.QMessageBox.StandardButton.No,
                )

    def _handle_restart_choice(self, button):
        self.restart_requested = button == QtWidgets.QMessageBox.StandardButton.Yes

    def _save_on_close_cb(self):
        """occurs when the dialog is closed - autosave"""
        self._save_map_cb()

        el = gremlin.event_handler.EventListener()
        el.process_monitor_changed.emit()

        # change the host ip if needed
        el.host_ip_changed.emit(self._host_ip)

        if self._custom_host_name != self.config.custom_host_name:
            el.remote_control_identify.emit()  # indicate client name changed

        el.remote_control_state_change.emit()  # update the status bar

    def _tab_changed_cb(self, new_index):
        """occurs on tab change, save the last used tab index so we can restore it later"""
        self.config.last_options_tab = new_index

    def _create_hidhide_page(self):
        from gremlin.hidhide import is_installed

        if is_installed():
            from gremlin.ui.hidhide import HidHideDeviceWidget

            self.tab_container.addTab(HidHideDeviceWidget(self.tab_container), "HidHide")

    def _create_exec_page(self):
        """Creates the general execution page."""

        page_widget, page_layout = getVContainer()
        page_layout.setContentsMargins(4, 4, 4, 4)

        grid_widget, grid_layout = getGridContainer()
        col1_widget, col1_layout = getVContainer()
        col2_widget, _col2_layout = getVContainer()
        col3_widget, _col3_layout = getVContainer()

        bottom_widget = getVContainer(widget_only=True)

        grid_layout.addWidget(col1_widget, 0, 0)
        grid_layout.addWidget(col2_widget, 0, 1)
        grid_layout.addWidget(col3_widget, 0, 3)
        grid_layout.addWidget(QtWidgets.QWidget(), 0, 4)
        grid_layout.setColumnStretch(4, 2)

        page_layout.addWidget(grid_widget)
        page_layout.addWidget(bottom_widget)
        page_layout.addStretch()

        self.vjoy_use_time_widget = QtWidgets.QCheckBox("Use VJOY loopback timeout")
        self.vjoy_use_time_widget.setChecked(self.config.vjoy_loopback_use_time)
        self.vjoy_use_time_widget.clicked.connect(self._handle_vjoy_loopback_use_time)
        self.vjoy_use_time_widget.setToolTip(
            "When set, time will factor in suppressing VJOY Loopback events.\nLoopback events will be processed if different values are received.\nThis option will also factor time between events for any suppression."
        )

        self.vjoy_loopback_delay_widget = QDelayWidget(
            value=self.config.vjoy_loopback_delay,
            show_shortcuts=False,
            label="Loopback delay (ms):",
        )
        self.vjoy_loopback_delay_widget.valueChanged.connect(self._handle_loopback_delay)
        self.vjoy_loopback_delay_widget.setToolTip(
            "Loopback delay in milliseconds.\nProcessing of duplicate loopback events that occur before this delay will be ignored."
        )

        box = QBoxFrameLayout(title="Options", transparent=True)

        box.addWidget(self.vjoy_use_time_widget)
        box.addWidget(self.vjoy_loopback_delay_widget)

        col1_layout.addWidget(box)

        content_widget = QScrollableWidget(page_widget)
        self.tab_container.addTab(content_widget, "Execution")

    @QtCore.Slot(bool)
    def _handle_vjoy_loopback_use_time(self, checked: bool):
        self.config.vjoy_loopback_use_time = checked

    @QtCore.Slot(int)
    def _handle_loopback_delay(self, value: int):
        self.config.vjoy_loopback_delay = value

    # --------------------------------------------------------------------------------------------------------------------
    def _create_general_page(self):
        """Creates the general options page."""

        page_widget, page_layout = getVContainer()

        grid_widget, grid_layout = getGridContainer()
        col1_widget, col1_layout = getVContainer()
        col2_widget, col2_layout = getVContainer()
        col3_widget, col3_layout = getVContainer()

        bottom_widget, bottom_layout = getVContainer()

        grid_layout.addWidget(col1_widget, 0, 0)
        grid_layout.addWidget(col2_widget, 0, 1)
        grid_layout.addWidget(col3_widget, 0, 3)
        grid_layout.addWidget(QtWidgets.QWidget(), 0, 4)
        grid_layout.setColumnStretch(4, 2)

        page_layout.addWidget(grid_widget)
        page_layout.addWidget(bottom_widget)
        page_layout.addStretch()

        # Close to system tray option
        self.close_to_systray = QDataCheckbox("Closing minimizes to system tray", checked=self.config.close_to_tray, callback=self._close_to_systray)

        # show import dialog on missing devices
        self.import_prompt_widget = QDataCheckbox("Import prompt on missing devices", checked=self.config.import_prompt_enabled, callback=self._import_prompt)
        self.import_prompt_widget.setToolTip("When enabled, GremlinEx will prompt for profile import if a profile references a disconnected device")

        # synchronize action/container drop downs
        self.sync_last_selection = QDataCheckbox(
            "Sync action and container selections",
            checked=self.config.sync_last_selection,
            callback=self._sync_last_selection,
        )
        self.sync_last_selection.setToolTip("When enabled, action and container drop downs will remain synchronized with the last selected entry")

        # ignore device changes at runtime
        self.runtime_ignore_device_change = QDataCheckbox(
            "Ignore device change at runtime",
            checked=self.config.runtime_ignore_device_change,
            callback=self._runtime_ignore_device_change,
        )
        self.runtime_ignore_device_change.setToolTip("When enabled, device connect/disconnects will be ignored at runtime")

        self.show_input_enable = QDataCheckbox("Show input enable buttons", checked=self.config.show_input_enable, callback=self._show_input_enable)
        self.show_input_enable.setToolTip("When enabled, displays a toggle button for each input to enable or disable it in the profile")
        self.show_input_enable.setDisabled(True)

        self.start_on_f5 = QDataCheckbox("Start profile on F5", checked=self.config.start_on_f5, callback=self._start_on_f5)
        self.start_on_f5.setToolTip("When enabled, profiles can be started using the F5 key")

        # Start minimized option
        self.start_minimized = QDataCheckbox("Start Gremlin Ex minimized", checked=self.config.start_minimized, callback=self._start_minimized)

        # Start on user login
        self.start_with_windows = QDataCheckbox("Start Gremlin Ex with Windows", checked=self._start_windows_enabled(), callback=self._start_windows)
        self.start_with_windows.setToolTip("Enables starting GremlinEx at login (GremlinEx must run as administrator)")
        is_admin = self.is_admin()
        self.start_with_windows.setEnabled(is_admin)

        # Persist clipboard to file (user profile)
        self.persist_clipboard = QDataCheckbox(
            "Persist clipboard data between sessions",
            checked=self._persist_clipboard_enabled(),
            callback=self._persist_clipboard,
        )

        self.allow_invalid_container_build = QDataCheckbox(
            "Invalid container does not fail build",
            checked=self.config.allow_exec_tree_container_validation_fail,
            callback=self._allow_invalid_container_build,
        )
        self.allow_invalid_container_build.setToolTip("When enabled, an invalid container will not fail the execution build.")

        # allow partial plugin configurations
        self.partial_plugin_save = QDataCheckbox("Save partial user plugin data", checked=self.config.partial_plugin_save, callback=self._partial_plugin_save)
        self.partial_plugin_save.setToolTip(
            "When enabled, user-plugin configuration will be saved even if one or more input variable reports not-configured.<br>This feature allows saving of the configuration to date.<br>Incomplete configurations will not be activated at runtime even if this feature is used."
        )

        # range resolution - decimal
        self.range_precision_widget = QIntLineEdit(min_range=0, max_range=8, value=self.config.range_comparison_decimals)
        self.range_precision_widget.setToolTip("Number of decimals for floating point range comparisons")
        self.range_precision_widget.valueChanged.connect(self._range_precision_changed)

        # use version names in log files
        self.enable_version_log_widget = QDataCheckbox(
            "Version based Configuration Data (restart required)",
            checked=self.config.enable_log_version,
            callback=self._enable_version_log_changed,
        )
        self.enable_version_log_widget.setToolTip("If enabled, GremlinEx will use a versioned data folder.  Not recommended for normal usage.")

        # global numlock
        self.numlock_enabled = QDataCheckbox("Force Numlock Off (global)", checked=self.config.numlock_off, callback=self._numlock_off)
        self.numlock_enabled.setToolTip("When set, numlock will be turned off whenever a profile starts unless that profile has its own setting")

        # Show message on mode change
        self.show_mode_change_message = QDataCheckbox(
            "Show message when changing mode",
            checked=self.config.mode_change_message,
            callback=self._show_mode_change_message,
        )
        self.show_mode_change_message.setToolTip("Displays mode changes in the status bar when enabled.")

        # Default action selection

        self.default_action_dropdown = QDataComboBox(auto_adjust=True)
        self.default_action_widget, self.default_action_layout = getHContainer([self.default_action_dropdown, ("", 100)], "Default Action:")
        self._init_action_dropdown()

        # Macro axis polling rate
        self.macro_axis_polling_widget = QtWidgets.QWidget()
        self.macro_axis_polling_widget.setContentsMargins(0, 0, 0, 0)
        self.macro_axis_polling_layout = QtWidgets.QHBoxLayout(self.macro_axis_polling_widget)
        self.macro_axis_polling_layout.setContentsMargins(0, 0, 0, 0)

        self.macro_axis_polling_label = QtWidgets.QLabel("Macro axis polling rate")
        self.macro_axis_polling_value = QFloatLineEdit(
            min_range=0.001,
            max_range=1.0,
            step=0.05,
            decimals=3,
            value=self.config.macro_axis_polling_rate,
            callback=self._macro_axis_polling_rate,
        )
        self.macro_axis_polling_layout.addWidget(self.macro_axis_polling_label)
        self.macro_axis_polling_layout.addWidget(self.macro_axis_polling_value)
        self.macro_axis_polling_layout.addStretch()

        # Macro axis minimum change value
        self.macro_axis_minimum_change_widget = QtWidgets.QWidget()
        self.macro_axis_minimum_change_widget.setContentsMargins(0, 0, 0, 0)
        self.macro_axis_minimum_change_layout = QtWidgets.QHBoxLayout(self.macro_axis_minimum_change_widget)
        self.macro_axis_minimum_change_layout.setContentsMargins(0, 0, 0, 0)

        self.macro_axis_minimum_change_label = QtWidgets.QLabel("Macro axis minimum change value")
        self.macro_axis_minimum_change_value = QFloatLineEdit(
            min_range=0.00001,
            max_range=1.0,
            step=0.01,
            decimals=5,
            value=self.config.macro_axis_minimum_change_rate,
            tooltip="Macro axis minimum change value - the minimum deviation required for macro axis events to be processed.",
            callback=self._macro_axis_minimum_change_value,
        )

        self.macro_axis_minimum_change_layout.addWidget(self.macro_axis_minimum_change_label)
        self.macro_axis_minimum_change_layout.addWidget(self.macro_axis_minimum_change_value)
        self.macro_axis_minimum_change_layout.addStretch()

        self.mouse_wheel_delay_widget = QIntLineEdit(
            min_range=0,
            max_range=2000,
            value=self.config.mouse_wheel_autorelease_delay * 1000,
            tooltip="Mouse wheel autorelease timeout - this value in ms determines how long the wheel stops moving before triggering a wheel release event.",
        )

        self.mouse_wheel_delay_widget.valueChanged.connect(self._mouse_wheel_delay_change_value)

        # axis event filtering
        self.filter_axis_widget = QDataCheckbox(
            "Filter axis events",
            checked=self.config.filter_axis_events,
            callback=self._filter_axis_event_update,
            tooltip="If enabled, axis inputs will be filtered and require a minimum deviation before being processed by GremlinEx",
        )

        self.filter_axis_threshold_widget = QFloatLineEdit(min_range=0.0, max_range=1.0, step=0.001)
        self.filter_axis_threshold_widget.setValue(self.config.filter_axis_threshold)
        self.filter_axis_threshold_widget.valueChanged.connect(self._filter_axis_threshold_update)

        filter_widget = getHContainer(
            [
                self.filter_axis_widget,
                QtWidgets.QLabel("Threshold:"),
                self.filter_axis_threshold_widget,
            ],
            widget_only=True,
        )

        check_for_updates_widget = QDataCheckbox(
            "Check for updates",
            checked=self.config.check_for_updates_enabled,
            callback=self._handle_check_for_updates_changed,
            tooltip="Check GitHub on startup and show a prompt when a newer GremlinEx build is available.",
        )

        column_widget = QtWidgets.QWidget()
        column_widget.setContentsMargins(0, 0, 0, 0)
        column_layout = QtWidgets.QGridLayout(column_widget)
        column_layout.setContentsMargins(0, 0, 0, 0)

        # column 1

        col1_layout.addWidget(self.sync_last_selection)
        col1_layout.addWidget(self.close_to_systray)
        col1_layout.addWidget(self.start_minimized)
        col1_layout.addWidget(self.start_with_windows)
        col1_layout.addWidget(self.numlock_enabled)
        col1_layout.addWidget(check_for_updates_widget)

        # column 2
        col2_layout.addWidget(self.persist_clipboard)
        col2_layout.addWidget(self.partial_plugin_save)
        col2_layout.addWidget(self.runtime_ignore_device_change)
        col2_layout.addWidget(self.show_input_enable)
        col2_layout.addWidget(self.start_on_f5)

        # column 3

        col3_layout.addWidget(self.enable_version_log_widget)
        col3_layout.addWidget(filter_widget)
        col3_layout.addWidget(self.import_prompt_widget)
        col3_layout.addWidget(self.show_mode_change_message)
        col3_layout.addWidget(self.allow_invalid_container_build)

        # bottom layout

        widget = getHContainer(self.mouse_wheel_delay_widget, "Mouse Wheel Release delay (ms):", widget_only=True)
        bottom_layout.addWidget(widget)

        widget = getHContainer(self.range_precision_widget, "Range comparison decimals:", widget_only=True)
        bottom_layout.addWidget(widget)

        bottom_layout.addWidget(self.default_action_widget)
        bottom_layout.addWidget(self.macro_axis_minimum_change_widget)

        col1_layout.addStretch(1)
        col2_layout.addStretch(1)
        col3_layout.addStretch(1)
        bottom_layout.addStretch(1)

        content_widget = QScrollableWidget(page_widget)

        self.tab_container.addTab(content_widget, "General")

    # --------------------------------------------------------------------------------------------------------------------
    def _create_ui_options_page(self):
        """ui related options"""

        page_widget, page_layout = getGridContainer()

        col1_widget, col1_layout = getVContainer()
        col2_widget, col2_layout = getVContainer()

        page_layout.addWidget(col1_widget, 0, 0)
        page_layout.addWidget(col2_widget, 0, 1)

        # themes
        themes = [("Windows", "auto"), ("Light", "light"), ("Dark", "dark"), ("Custom", "custom")]

        widgets = []
        current_theme = self.config.theme
        for theme, data in themes:
            widget = QDataRadioButton(theme, data)
            if data == current_theme:
                widget.setChecked(True)
            widget.clicked.connect(self._theme_changed)
            widgets.append(widget)

        self.customize_theme_widget = QDataPushButton("Custom Colors...", tooltip="Customize theme", callback=self._handle_customize_theme)
        widgets.append("(Restart Required)")

        self.theme_widget = getHContainer(widgets, widget_only=True)
        self.theme_widget.setToolTip("Theme changes take effect at the next start.")

        box = QBoxFrameLayout(title="Theme", transparent=True)
        box.addWidget(self.theme_widget)
        box.addWidget(getHContainer([self.customize_theme_widget, "||"], widget_only=True))
        # self.customize_theme_widget.setEnabled(current_theme == "custom")

        col1_layout.addWidget(box)

        max_rows = QtWidgets.QSpinBox()
        max_rows.setRange(1, self.config.DEVICE_TAB_ROWS_LIMIT)
        max_rows.setValue(self.config.device_tab_max_rows)
        max_rows.setToolTip("Maximum number of rows for device tabs. Extra tabs scroll in the last row.")
        max_rows.valueChanged.connect(self._device_tab_max_rows_changed)
        label = QtWidgets.QLabel("Maximum rows")
        label.setBuddy(max_rows)
        box = QBoxFrameLayout(title="Device Tabs", transparent=True)
        box.addWidget(getHContainer([label, max_rows, "||"], widget_only=True))
        col1_layout.addWidget(box)

        # Switch to highlighted device (master switch)
        self.highlight_enabled = QDataCheckbox("Enable Input Highlighting", checked=self.config.highlight_enabled, callback=self._highlight_enabled_cb)
        self.highlight_enabled.clicked.connect(self._highlight_enabled_cb)
        self.highlight_enabled.setToolTip("Enable device highlighting.")
        self.highlight_enabled.setChecked(self.config.highlight_enabled)

        # highlight autoswitch
        self.highlight_autoswitch = QDataCheckbox(
            "Switch to new device on input highlight trigger",
            checked=self.config.highlight_autoswitch,
            callback=self._highlight_autoswitch,
        )
        self.highlight_autoswitch.setToolTip(
            "This option enables automatic device tab switching between device on device input triggers (physical hardware only).<br>Requires axis or button highlight options to be enabled as well."
        )

        self.highlight_hotkey_autoswitch = QDataCheckbox(
            "Allow autoswitch override on hotkey",
            checked=self.config.highlight_hotkey_autoswitch,
            callback=self._highlight_hotkey_autoswitch,
        )
        self.highlight_hotkey_autoswitch.setToolTip(
            "This option enables automatic device tab switching between device if the hotkeys are pressed for the axis/button overrides even when the autoswitch option is off."
        )

        # Highlight input option
        self.highlight_input_axis = QDataCheckbox(
            "Highlight currently triggered axis",
            checked=self.config.highlight_input_axis,
            callback=self._highlight_input_axis,
        )
        self.highlight_input_axis.setToolTip(
            "This otion will enable automatic selection and highlighting of detected axis input (physical hardware only).<br>To switch devices automatically, also enable the device switch option.<br>This can also be enabled temporarily while holding a control key while moving an input."
        )

        # Highlight input option buttons
        self.highlight_input_buttons = QDataCheckbox(
            "Highlight currently triggered button",
            checked=self.config.highlight_input_buttons,
            callback=self._highlight_input_buttons,
        )
        self.highlight_input_buttons.setToolTip(
            "This otion will enable automatic selection and highlighting of detected button input (physical hardware only).<br>To switch devices automatically, also enable the device switch option.<br>This can also be enabled temporarily while holding a shift key while pressing a button."
        )

        self.highlight_hat_center = QDataCheckbox(
            "Highlight hat center on return",
            checked=self.config.highlight_hat_center,
            callback=self._highlight_hat_center,
            tooltip="Select the Center button when a hat returns to center when highlighting is enabled. Leave off to keep the last direction selected instead of auto-selecting the hat center input",
        )

        box = QBoxFrameLayout(title="Highlight Options", transparent=True)
        box.addWidget(self.highlight_enabled)
        box.addWidget(self.highlight_hotkey_autoswitch)
        box.addWidget(self.highlight_autoswitch)
        box.addWidget(self.highlight_input_axis)
        box.addWidget(self.highlight_input_buttons)
        box.addWidget(self.highlight_hat_center)
        col1_layout.addWidget(box)

        # show live repeaters
        self.show_joystick_input_widget = QDataCheckbox(
            "Show live joystick inputs (restart required)",
            checked=self.config.show_input_axis,
            callback=self._show_joystick_input_cb,
            tooltip="When enabled, current state of hardware inputs will be displayed in the UI.\bGremlinEx must be restarted for this to take full effect when enabled.",
        )

        # device label visibility
        self.device_label_visible_widget = QDataCheckbox(
            "Show device label",
            checked=self.config.device_label_visible,
            callback=self._device_label_visible_cb,
            tooltip="When enabled, the device label will be shown in the UI.",
        )

        # show button grid
        self.show_button_grid_widget = QDataCheckbox(
            "Show button grid",
            checked=self.config.button_grid_visible,
            callback=self._show_button_grid_cb,
            tooltip="When enabled, Map to Vjoy remapper will display a button grid",
        )

        # split joystick repeaters raw/calibrated

        self.split_joystick_repeater_widget = QDataCheckbox(
            "Show Raw/Calibrated in repeaters",
            checked=self.config.splitJoystickRepeater,
            callback=self._split_joystick_repeater_cb,
            tooltip="When enabled, repeaters for axes that have calibration data will show the raw input and the calibrated input in the repeater.",
        )

        self.split_joystick_repeater_tooltip_widget = QDataCheckbox(
            "Show tooltips in repeaters",
            checked=self.config.showJoystickRepeaterTooltip,
            callback=self._show_joystick_repeater_tooltip_cb,
            tooltip="When enabled, repeaters for axes that have calibration data will show the raw input and the calibrated input in the repeater.",
        )

        # show parent mode in mode name drop downs
        self.show_parent_mode_widget = QDataCheckbox(
            "Show parent mode in mode selector",
            checked=self.config.show_parent_mode,
            callback=self._show_parent_mode_widget_cb,
        )
        self.show_parent_mode_widget.setToolTip("When enabled, shows the parent mode name in the mode drop downs")

        box = QBoxFrameLayout(title="Inputs & Repeaters", transparent=True)
        box.addWidget(self.device_label_visible_widget)
        box.addWidget(self.show_button_grid_widget)
        box.addWidget(self.split_joystick_repeater_widget)
        box.addWidget(self.split_joystick_repeater_tooltip_widget)
        box.addWidget(self.show_parent_mode_widget)
        box.addWidget(self.show_joystick_input_widget)
        msg = "Note: Repeaters only update on newly received axis movement data."
        infobox = QInfoBox(msg, hide_key="repeater_option_toggle")
        box.addWidget(infobox)

        col2_layout.addWidget(box)

        # show scan codes
        self.show_scancodes_widget = QDataCheckbox(
            "Show keyboard scancodes for keyboard inputs",
            checked=self.config.show_scancodes,
            callback=self._show_scancodes_cb,
        )
        self.show_scancodes_widget.setToolTip("When enabled, keyboard hexadecimal scan codes will be displayed in the keyboard input UI")

        box = QBoxFrameLayout(title="Keyboard", transparent=True)
        box.addWidget(self.show_scancodes_widget)
        col2_layout.addWidget(box)

        self.debug_ui = QtWidgets.QCheckBox("Show debug info")
        self.debug_ui.setToolTip(
            "Enabled additional diagnostics widgets on the UI - only use for troubleshooting/debug purposes<br>Restart required to take effect."
        )
        self.debug_ui.setChecked(self.config.debug_ui)
        self.debug_ui.clicked.connect(self._debug_ui)
        self.debug_ui.setVisible(self.config.is_debug)

        self.config.runtime_ui_update = False  # ensure disabled for performance reasons
        # self.runtime_ui_update = QtWidgets.QCheckBox("Update UI when profile is active")
        # self.runtime_ui_update.setChecked(self.config.runtime_ui_update)
        # self.runtime_ui_update.clicked.connect(self._runtime_ui_update)
        # self.runtime_ui_update.setToolTip(
        #     "When set, Joystick Gremlin Ex will update the UI on profile or mode changes at runtime - this can be turned off to enhance performance at runtime"
        # )
        # self.runtime_ui_update.setEnabled(False)

        self.show_id_widget = QDataCheckbox("Show container/action IDs", checked=self.config.show_container_id, callback=self._show_id_changed)

        log_description_widget = QDataCheckbox(
            "Log description action",
            tooltip="When set, a description action will create a log entry when executed.",
            callbackEx=self._handle_log_description_changed,
            checked=self.config.log_description,
        )

        box = QBoxFrameLayout(title="Debug", transparent=True)
        # box.addWidget(self.runtime_ui_update)
        box.addWidget(self.show_id_widget)
        box.addWidget(self.debug_ui)
        box.addWidget(log_description_widget)

        col2_layout.addWidget(box)

        box = QBoxFrameLayout(title="Options", transparent=True)

        widget = QDataCheckbox(
            "Enable mouse wheel in dropdowns",
            checked=self.config.dropdown_use_mouse_wheel,
            callback=self._handle_dropdown_wheel_changed,
            tooltip="When set, dropdown selection can be changed using the mouse wheel.  This option may sometimes interfere with vertical scrolling if the mouse is hovering above a drop down.",
        )

        box.addWidget(widget)

        # cache widgets
        cache_enabled = self.config.ui_max_input_enabled
        cache_count_enable_widget = QDataCheckbox(
            "Enable widget cache",
            callback=self._handle_cache_count_enable_changed,
            checked=cache_enabled,
            tooltip="Enables or disables the use of mapping widget cache. ",
        )

        self._cache_count_widget = QIntLineEdit(
            value=self.config.ui_max_input_maps,
            callback=self._handle_cache_count_changed,
        )
        self._cache_container_widget = getHContainer(
            ["Widgets to cache:", self._cache_count_widget],
            widget_only=True,
            tooltip="Number of mappings widget to cache, 0 for unlimited.  Warning: high settings can significantly impact memory usage.",
        )
        box.addWidget(cache_count_enable_widget)
        box.addWidget(self._cache_container_widget)
        self._cache_count_widget.setEnabled(cache_enabled)

        hide_default_mode_widget = QDataCheckbox(
            "Hide default mode",
            checked=self.config.hide_default_mode,
            tooltip="When set, the default mode won't be displayed if another root mode exists and no assignments to the default mode exist.",
            callback=self._hide_default_mode_changed,
        )
        box.addWidget(hide_default_mode_widget)

        # reset hidden info boxes
        widget = QDataPushButton(
            "Reset hidden UI elements",
            callback=self._handle_reset_hidden,
            tooltip="Reset previously hidden UI elements like information boxes",
        )
        container = getHContainer(widget, widget_only=True)
        box.addWidget(container)

        col1_layout.addWidget(box)

        widget, layout = getVContainer()
        layout.addWidget(page_widget)
        layout.addStretch()

        col1_layout.addStretch(1)
        col2_layout.addStretch(1)

        content_widget = QScrollableWidget(page_widget)

        self.tab_container.addTab(content_widget, "User Interface")

    # --------------------------------------------------------------------------------------------------------------------
    def _create_remote_control_page(self):
        import gremlin.remote

        page_widget, page_layout = getVContainer()
        page_widget.setMaximumWidth(self._max_content_width)

        # remote control section
        self.remote_control_widget = QtWidgets.QWidget()
        self.remote_control_widget.setContentsMargins(0, 0, 0, 0)
        self.remote_control_layout = QtWidgets.QHBoxLayout(self.remote_control_widget)
        self.remote_control_layout.setContentsMargins(0, 0, 0, 0)

        self.remote_control_label = QtWidgets.QLabel("Remote control")

        self.enable_remote_control_widget = QDataCheckbox(
            "Enable control of this client by a remote server",
            checked=self.config.enable_remote_control,
            tooltip="When set, this instance will accepts commands from a master computer on the local network when a profile runs.",
            callback=self._enable_remote_control,
        )

        self.enable_remote_broadcast_widget = QDataCheckbox(
            "Enable server broadcast (must be enabled to control remote clients)",
            checked=self.config.enable_remote_broadcast,
            tooltip="When set, this instance is a master control instance and sends data to local network clients",
            callback=self._enable_remote_broadcast,
        )

        page_layout.addWidget(self.enable_remote_control_widget)
        page_layout.addWidget(self.enable_remote_broadcast_widget)
        manage_clients = QDataPushButton("Manage Remote Clients…", clicked=lambda: show_remote_clients(self))
        page_layout.addWidget(manage_clients, alignment=Qt.AlignmentFlag.AlignLeft)

        self.client_name_widget = QLineEdit()
        self.client_name_widget.setText(self.config.client_name)
        self.client_name_widget.setToolTip("The name of this client as it will appear to the master server")
        self.client_name_widget.textChanged.connect(self._client_name_changed_cb)
        page_layout.addWidget(getHContainer(self.client_name_widget, "Client name:", widget_only=True))

        # Video return (client → master) — gated under remote control of this client.
        self._remote_video_group = QtWidgets.QGroupBox("Video return to master")
        video_layout = QtWidgets.QVBoxLayout(self._remote_video_group)
        self.enable_remote_video_widget = QDataCheckbox(
            "Send video feed back to master",
            checked=self.config.remote_video_enabled,
            tooltip="Send video feed back to master",
            callback=self._enable_remote_video,
        )
        self.enable_remote_video_widget.setToolTip(
            "When enabled, this client publishes a screen or application capture for Overlay/Web Remote View widgets on the master. "
            "Publishing runs only while a profile is active and stops when the profile is deactivated. "
            "Requires remote control of this client. Opens TCP port 6013 while running — allow it in the firewall."
        )
        self.enable_remote_video_widget.clicked.connect(self._enable_remote_video)
        video_layout.addWidget(self.enable_remote_video_widget)

        sources = [("Entire screen", "screen"), ("Application window", "window")]
        self.remote_video_source_widget = QDataComboBox(data=sources)
        src = self.config.remote_video_source
        self.remote_video_source_widget.setCurrentIndex(1 if src == "window" else 0)
        self.remote_video_source_widget.currentIndexChanged.connect(self._remote_video_source_changed)
        video_layout.addWidget(getHContainer(self.remote_video_source_widget, "Source:", widget_only=True))

        self.remote_video_monitor_widget = QDataComboBox(callback=self._remote_video_monitor_changed)
        self._refresh_remote_video_monitors()
        video_layout.addWidget(getHContainer(self.remote_video_monitor_widget, "Screen:", widget_only=True))

        self.remote_video_window_widget = QDataComboBox()
        self.remote_video_window_widget.setEditable(True)
        self._refresh_remote_video_windows()
        self.remote_video_window_widget.setCurrentText(self.config.remote_video_window_title or "")
        self.remote_video_window_widget.currentTextChanged.connect(self._remote_video_window_changed)
        refresh_windows = QDataPushButton("Refresh", callback=self._refresh_remote_video_windows)
        win_row, _ = getHContainer(
            [self.remote_video_window_widget, refresh_windows],
            "Application:",
        )
        video_layout.addWidget(win_row)

        self.remote_video_max_width_widget = QIntLineEdit(
            value=self.config.remote_video_max_width,
            callback=self._remote_video_max_width_changed,
            min_range=320,
            max_range=3840,
            tooltip="Longest edge width of the published stream (height scales).",
        )
        video_layout.addWidget(getHContainer(self.remote_video_max_width_widget, "Max width:", widget_only=True))

        self.remote_video_fps_widget = QIntLineEdit(
            value=self.config.remote_video_fps,
            callback=self._remote_video_fps_changed,
            min_range=1,
            max_range=30,
            tooltip="Target frames per second (1–30). Lower values reduce load on the client PC.",
        )
        video_layout.addWidget(getHContainer(self.remote_video_fps_widget, "FPS:", widget_only=True))

        self.remote_video_quality_widget = QIntLineEdit(
            value=self.config.remote_video_quality,
            callback=self._remote_video_quality_changed,
            min_range=1,
            max_range=100,
            tooltip="JPEG quality (1–100). Lower = less CPU/bandwidth on the client.",
        )
        video_layout.addWidget(getHContainer(self.remote_video_quality_widget, "Quality:", widget_only=True))

        self.remote_video_encoder_widget = QDataComboBox()
        for label, key in (
            ("Auto (H.264, JPEG fallback)", "auto"),
            ("H.264 software (x264)", "h264"),
            ("NVIDIA NVENC", "nvenc"),
            ("AMD AMF", "amf"),
            ("Intel QSV", "qsv"),
            ("JPEG / MJPEG", "jpeg"),
        ):
            self.remote_video_encoder_widget.addItem(label, key)
        enc = self.config.remote_video_encoder
        idx = max(0, self.remote_video_encoder_widget.findData(enc))
        self.remote_video_encoder_widget.setCurrentIndex(idx)
        self.remote_video_encoder_widget.currentIndexChanged.connect(self._remote_video_encoder_changed)
        video_layout.addWidget(getHContainer(self.remote_video_encoder_widget, "Encoder:", widget_only=True))

        self.remote_video_port_widget = QIntLineEdit(
            value=self.config.remote_video_port,
            callback=self._remote_video_port_changed,
            min_range=4096,
            max_range=65535,
            tooltip="TCP port this client listens on for the master's Overlay/Web Remote View connection.",
        )
        video_layout.addWidget(getHContainer(self.remote_video_port_widget, "Video port:", widget_only=True))

        page_layout.addWidget(self._remote_video_group)
        self._sync_remote_video_controls()

        host_widget = QLineEdit(text=gremlin.remote.remote_control.hostName, readonly=True)
        widget = getHContainer(
            host_widget,
            "Host Name:",
            widget_only=True,
            tooltip="Client host name (system defined - cannot be changed here)",
        )
        page_layout.addWidget(widget)

        self.custom_host_widget = QLineEdit(
            text=gremlin.remote.remote_control.customName,
            callback=self._handle_custom_host_changed,
        )
        widget = getHContainer(
            self.custom_host_widget,
            "Custom Client Name:",
            widget_only=True,
            tooltip="Custom client name (leave bank to use the host name)",
        )
        page_layout.addWidget(widget)

        self.remote_control_server_all_ip_widget = QtWidgets.QCheckBox("All IPs")
        self.remote_control_server_all_ip_widget.setToolTip("Bind unicast to all IPs")
        bind_all = self.config.broadcast_bind_all_ips
        self.remote_control_server_all_ip_widget.setChecked(bind_all)
        self.remote_control_server_all_ip_widget.clicked.connect(self._remote_control_all_ip_changed)

        self.remote_control_server_widget = QDataIPLineEdit(self.config.broadcast_host_ip)
        self.remote_control_server_widget.editingFinished.connect(self._remote_control_server_ip_changed)

        self.remote_control_master_widget = QDataCheckbox(
            "Current host is the master GEX server",
            value=self.config.master,
            callback=self._handle_master_changed,
            tooltip="Enable to make this the GremlinEx server on the network.\nClients should point to this machine as the broadcast host.\nOnly one machine should act as the server.",
        )

        self.remote_control_select_ip_widget = QDataPushButton(
            "Select",
            clicked=self._remote_control_server_ip_select,
        )

        self.remote_control_port_widget = QIntLineEdit(
            value=self.config.server_port,
            callback=self._handle_remote_server_port_changed,
            min_range=4096,
            max_range=65535,
            tooltip="UDP port used by GremlinEx remote control, including multicast.",
        )

        page_layout.addWidget(self.remote_control_server_all_ip_widget)

        self._remote_test_button = QDataPushButton("Test Connection", clicked=self._handle_test_remote_connection)
        self._add_firewall_rule_button = QDataPushButton("Firewall Check...", clicked=self._handle_firewall_check)

        test_widget = QtWidgets.QGroupBox("GEX connection test")
        test_layout = QtWidgets.QVBoxLayout(test_widget)

        self._remote_test_host = QDataIPLineEdit(self.config.broadcast_host_ip)
        self._remote_test_host.textChanged.connect(self._cancel_remote_connection_test)
        select_test_host_button = QDataPushButton(
            "Select",
            tooltip="Select the GremlinEx broadcast server's IPv4 address.",
            clicked=self._remote_control_server_ip_select,
        )
        discover_test_host_button = _network_computer_browse_button(self, self._set_remote_server_address, target="GEX master server", label="Discover…")
        self._remote_test_host_container = getHContainer(
            [self._remote_test_host, select_test_host_button, discover_test_host_button], "GEX Master Server IPv4:", widget_only=True
        )
        test_layout.addWidget(self._remote_test_host_container)
        test_layout.addWidget(getHContainer([self._remote_test_button, self._add_firewall_rule_button], widget_only=True))

        self._remote_test_status = QtWidgets.QLabel()
        self._remote_test_status.setWordWrap(True)
        self._remote_test_status.setTextFormat(Qt.TextFormat.PlainText)
        test_layout.addWidget(self._remote_test_status)

        self._remote_test_clients = QtWidgets.QListWidget()
        self._remote_test_clients.setAccessibleName("Clients that replied to the multicast ping")
        self._remote_test_clients.setMaximumHeight(150)
        test_layout.addWidget(self._remote_test_clients)

        self._master_server_container = getHContainer(
            ["GEX Master Server IPv4:", self.remote_control_server_widget, self.remote_control_select_ip_widget], widget_only=True
        )
        page_layout.addWidget(self.remote_control_master_widget)
        page_layout.addWidget(self._master_server_container)
        page_layout.addWidget(test_widget)

        widget, _ = getHContainer(self.remote_control_port_widget, "Broadcast Port:")
        page_layout.addWidget(widget)

        self.finished.connect(self._cancel_remote_connection_test)

        self._update_remote_test_controls()

        page_layout.addStretch()

        content_widget = QScrollableWidget(page_widget)
        self.tab_container.addTab(content_widget, "Remote Control")

    def _handle_check_for_updates_changed(self, checked: bool):
        self.config.check_for_updates_enabled = checked

    def _handle_firewall_check(self):
        """Checks firewall rules and applies the accepted settings to Options."""
        self._cancel_remote_connection_test()
        test_host = "" if self.config.enable_remote_broadcast else self._remote_test_host.text().strip()
        dialog = FirewallRuleDialog(
            self,
            port=self.remote_control_port_widget.value(),
            host=test_host or self.remote_control_server_widget.text(),
        )
        if dialog.exec() != QtWidgets.QDialog.DialogCode.Accepted:
            return

        port, host = dialog.rule_target
        self.remote_control_port_widget.setValue(port, emit=False)
        if host is not None:
            self.remote_control_server_widget.setText(host)
            if self._remote_test_host.text() in ("", self.config.broadcast_host_ip):
                self._remote_test_host.setText(host)
        self.config.apply_remote_control_firewall_settings(port, host)

    def _handle_customize_theme(self):
        # Implement the logic to customize the theme here
        dialog = QCustomThemeDialog(self)
        dialog.exec_()

    def _handle_cache_count_enable_changed(self, checked: bool):
        self.config.ui_max_input_enabled = checked
        self._cache_container_widget.setEnabled(checked)

    def _handle_cache_count_changed(self, value: int):
        self.config.ui_max_input_maps = value

    def _handle_custom_host_changed(self, value: str):
        self.config.custom_host_name = value

    def _handle_reset_hidden(self, widget):
        self.config.resetVisualHidden()

    def _handle_log_description_changed(self, widget, checked):
        self.config.log_description = checked

    def _create_reporting_page(self):
        page_widget, page_layout = getVContainer()
        page_layout.setContentsMargins(0, 0, 0, 0)

        content_widget = QScrollableWidget(page_widget)
        self.tab_container.addTab(content_widget, "Reporting Options")

        gp = os.path.dirname(self.config.graphviz_executable)

        self.graphviz_path_widget = QPathLineItem(header="GraphViz Folder", text=gp, dir_mode=True)
        self.graphviz_path_widget.pathChanged.connect(self._graphviz_path_changed)

        box = QBoxFrameLayout(title="GraphViz options", transparent=True)
        box.addWidget(self.graphviz_path_widget)
        page_layout.addWidget(box)

    @QtCore.Slot(object, str)
    def _graphviz_path_changed(self, widget, text):
        if os.path.isdir(text):
            self.config.graphviz_executable = text

    # --------------------------------------------------------------------------------------------------------------------
    def _create_filter_page(self):
        page_widget, page_layout = getVContainer()

        box1 = QBoxFrameLayout(title="Joystick Input Filter Options", transparent=True)
        margin = 12

        axis_widget = QIntLineEdit(
            value=self.config.device_filter_max_axis,
            min_range=0,
            max_range=8,
            callback=self._handle_filter_axis_changed,
            chars=3,
            tooltip="Default maximum axis count to filter when using the default filter option.",
        )

        button_widget = QIntLineEdit(
            value=self.config.device_filter_max_button,
            min_range=0,
            max_range=128,
            callback=self._handle_filter_button_changed,
            chars=3,
            tooltip="Default maximum button count to filter when using the default filter option.",
        )

        hat_widget = QIntLineEdit(
            value=self.config.device_filter_max_hat,
            min_range=0,
            max_range=4,
            callback=self._handle_filter_hat_changed,
            chars=3,
            tooltip="Default maximum hat count to filter when using the default filter option.",
        )

        widgets = [
            getGridContainer(axis_widget, "Default Axis count:", widget_only=True, left_margin=margin),
            getGridContainer(
                button_widget,
                "Default Button count:",
                widget_only=True,
                left_margin=margin,
            ),
            getGridContainer(hat_widget, "Default Hat count:", widget_only=True, left_margin=margin),
        ]

        # options
        widget = QDataCheckbox(
            "Auto unhide on highlight",
            value=self.config.filter_auto_unhide,
            callback=self._handle_checkbox_filter,
            tooltip="Makes the input automatically visible if it has been filtered (hidden) and highlighting mode is enabled for that input (input is triggered).\nWhen enabled, this will automatically unhide that input.  Defaults to enabled.",
            data="unhide_on_highlight",
        )
        widgets.append(widget)

        for widget in widgets:
            box1.addWidget(widget)

        synchronize_grids(widgets)

        box2 = QBoxFrameLayout(title="Joystick Axis Filter", transparent=True)
        box2.addWidget(
            QDataCheckbox(
                "Filter DirectInput and XInput axes in DILL",
                checked=self.config.use_dill_ema,
                callback=lambda checked: setattr(self.config, "use_dill_ema", checked),
                tooltip="Apply EMA smoothing before axis events reach Gremlin. When unchecked or using an older DILL, Gremlin filters the events.",
            )
        )
        delay_widget = QDelayWidget(
            show_shortcuts=False,
            value=self.config.axis_spam_delay * 1000,
            tooltip="Axis events received faster than this value will be discarded.\n0 to disable.  1 ms default recommended.",
            callback=self._handle_spam_delay,
            label=None,
        )
        delta_widget = QFloatLineEdit(
            value=self.config.axis_spam_delta,
            min_range=0,
            step=0.001,
            tooltip="Minimum axis movement required to trigger.\n0 to disable. 0.001 default recommended.\nSmaller values mean the input is more sensitive.",
            callback=self._handle_spam_delta,
        )

        widgets = [
            getGridContainer(delay_widget, "Delay (ms):", widget_only=True, left_margin=margin),
            getGridContainer(delta_widget, "Threshold:", widget_only=True, left_margin=margin),
        ]
        for widget in widgets:
            box2.addWidget(widget)
        synchronize_grids(widgets)

        box_container = getHContainer([box1, box2], widget_only=True, align_top=True)
        page_layout.addWidget(box_container)

        widgets = ["All device filters:"]
        widget = QDataPushButton(
            "Default",
            callback=self._handle_filter,
            tooltip="Set filter for all joystick devices to default",
            data="default",
        )
        widgets.append(widget)
        widget = QDataPushButton(
            "Mapped",
            callback=self._handle_filter,
            tooltip="Set filter for all joystick devices to mapped (used)",
            data="mapped",
        )
        widgets.append(widget)
        widget = QDataPushButton(
            "Hide All",
            callback=self._handle_filter,
            tooltip="Set filter for all joystick devices to hide all inputs",
            data="hide_all",
        )
        widgets.append(widget)

        widget = getFlowContainer(widgets, widget_only=True)
        page_layout.addWidget(widget)

        content_widget = QScrollableWidget(page_widget)
        self.tab_container.addTab(content_widget, "Filter")

    @QtCore.Slot()
    def _handle_checkbox_filter(self, widget, checked: bool):
        if widget.data == "unhide_on_highlight":
            self.config.filter_auto_unhide = checked

    @QtCore.Slot()
    def _handle_filter(self, widget):
        mode = widget.data
        match mode:
            case "default":
                stub = "This will apply the default mapping mode to all devices."
            case "mapped":
                stub = "This will filter all devices to mapped inputs only."
            case "hide_all":
                stub = "This will hide all inputs on all devices"
            case _:
                return

        MessageBoxYesNo(prompt=stub, callback=self._create_exec_callback(mode))

    def _create_exec_callback(self, mode: str):
        return lambda result: self._handle_callback_exec(result, mode)

    def _handle_callback_exec(self, result, mode: str):
        if result == QtWidgets.QMessageBox.Yes:
            profile = gremlin.shared_state.current_profile
            if profile is not None:
                profile.settings.setAllVisible(mode)

    def _handle_filter_axis_changed(self, value):
        self.config.device_filter_max_axis = value

    def _handle_filter_button_changed(self, value):
        self.config.device_filter_max_button = value

    def _handle_filter_hat_changed(self, value):
        self.config.device_filter_max_hat = value

    def _handle_spam_delay(self, value):
        self.config.axis_spam_delay = value / 1000

    def _handle_spam_delta(self, value):
        self.config.axis_spam_delta = value

    # --------------------------------------------------------------------------------------------------------------------
    def _create_runtime_page(self):
        page_widget, page_layout = getVContainer()
        affinity_widget = QDataCheckbox(
            "Sequence/Macro mode affinity",
            value=self.config.macro_mode_affinity,
            callback=self._handle_macro_mode_affinity_changed,
            tooltip="When set, sequences and macros can only run in the mode they are defined in. If the profile mode changes, running sequences or macros defined in another mode will terminate. Previously scheduled sequences or macros for another mode will not executed.",
        )

        concurrent_macro_widget = QIntLineEdit(
            max_range=10,
            value=self.config.max_concurrent_macro,
            callback=self._handle_macro_concurrent_count_changed,
        )

        concurrent_sequence_widget = QIntLineEdit(
            max_range=10,
            value=self.config.max_concurrent_sequence,
            callback=self._handle_sequence_concurrent_count_changed,
        )

        box = QBoxFrameLayout(title="Runtime Options:", transparent=True)
        box.addWidget(affinity_widget)

        widget = QDataCheckbox(
            "Mode change aborts running macros/sequences",
            value=self.config.mode_change_aborts_sequence,
            callback=self._handle_macro_abort_changed,
            tooltip="When set, a mode change will abort executing sequences or macros and the mode change happens immediately.  If not set, the mode change will be delayed until all macros/sequences are done running.",
        )

        box.addWidget(widget)

        widget = getHContainer(
            ["Concurrent macro limit:", concurrent_macro_widget],
            tooltip="Maximum number of concurrent macros the profile can execute at a time.  Set to 0 for no limit.",
            widget_only=True,
        )

        box.addWidget(widget)

        widget = getHContainer(
            ["Concurrent sequence limit:", concurrent_sequence_widget],
            tooltip="Maximum number of concurrent sequences the profile can execute at a time.  Set to 0 for no limit.",
            widget_only=True,
        )

        box.addWidget(widget)

        widget = QDataCheckbox(
            "Enable V2 Macro Execution Engine",
            value=self.config.use_v2_macro_mode,
            callback=self._handle_use_v2_macro_mode_changed,
            tooltip="When set, the application will use the V2 macro execution engine (restart required)",
        )

        box.addWidget(widget)

        # fail over mode
        widget = QDataCheckbox(
            "Enable Virtual Output Failover",
            value=self.config.virtual_output_failover,
            callback=self._handle_virtual_output_failover_changed,
            tooltip="When set, enables a missing VJOY device to use the Maestro device as a fallback, and vice versa.",
        )

        box.addWidget(widget)

        page_layout.addWidget(box)

        content_widget = QScrollableWidget(page_widget)
        self.tab_container.addTab(content_widget, "Runtime")

    def _handle_macro_mode_affinity_changed(self, checked: bool):
        self.config.macro_mode_affinity = checked

    def _handle_macro_abort_changed(self, checked: bool):
        self.config.mode_change_aborts_sequence = checked

    def _handle_macro_concurrent_count_changed(self, value):
        self.config.max_concurrent_macro = value

    def _handle_sequence_concurrent_count_changed(self, value):
        self.config.max_concurrent_sequence = value

    def _handle_use_v2_macro_mode_changed(self, checked: bool):
        self.config.use_v2_macro_mode = checked

    def _handle_virtual_output_failover_changed(self, checked: bool):
        self.config.virtual_output_failover = checked

    # --------------------------------------------------------------------------------------------------------------------
    def _create_tts_page(self):
        page_widget, page_layout = getVContainer()

        self.enable_broadcast_speech_widget = QDataCheckbox(
            "Enable TTS mode change cue on remote clients",
            value=self.config.enable_broadcast_speech,
            callback=self._enable_broadcast_speech,
            tooltip="When set, output an audio cue via TTS when the broadcast mode is changed, which can be changed by an action.",
        )

        self.tts_enabled_widget = QDataCheckbox(
            "Enable Voice (TTS)",
            value=self.config.tts_enabled,
            callback=self._tts_changed,
            tooltip="Enables or disables voice (text to speech)",
        )

        self.tts_mode_switch_enabled_widget = QDataCheckbox(
            "Enable voice on mode switch (TTS)",
            value=self.config.tts_mode_switch_enabled,
            callback=self._tts_mode_switch_changed,
            tooltip="Enables or disables the audible mode cue when a profile mode is changed at runtime.",
        )

        self.initial_load_mode_tts_widget = QDataCheckbox(
            "Say active mode on auto-load mode changes activation via TTS",
            value=self.config.initial_load_mode_tts,
            callback=self._tts_initial_load_mode_changed,
            tooltip="When set, GremlinEx will say that text-to-speech the profile mode whenever a profile is first loaded",
        )

        self.suppress_duplicate_widget = QDataCheckbox(
            "Suppress duplicate TTS speech by default",
            value=self.config.tts_suppress_duplicate,
            callback=self._tts_suppress_changed,
            tooltip="This option set the default value of new text to speech actions related to duplicate TTS speech.",
        )

        self.generate_on_load_widget = QDataCheckbox(
            "Generate TTS on load",
            value=gremlin.config.Configuration().tts_generate_on_load,
            callback=self._generate_on_load_changed,
            tooltip="When enabled, TTS entries will be generated automatically when the profile is loaded.\nThis could significantly increase the load time when enabled depending on entries to generate.",
        )

        self.skip_legacy_tts_conversion_widget = QDataCheckbox(
            "Skip legacy TTS conversion on profile load",
            value=self.config.skip_legacy_tts_conversion,
            callback=self._skip_legacy_tts_conversion_changed,
            tooltip="Load legacy Text to Speech and PyTTS actions without offering to convert them to Edge AI TTS.",
        )

        box = QBoxFrameLayout(title="Voice options", transparent=True)
        box.addWidget(self.tts_enabled_widget)
        box.addWidget(self.tts_mode_switch_enabled_widget)
        box.addWidget(self.enable_broadcast_speech_widget)
        box.addWidget(self.initial_load_mode_tts_widget)
        box.addWidget(self.suppress_duplicate_widget)
        box.addWidget(self.generate_on_load_widget)
        box.addWidget(self.skip_legacy_tts_conversion_widget)

        self.voice_widget = QDataComboBox()
        tts = gremlin.tts.TextToSpeech()
        for voice in tts.getVoices():
            self.voice_widget.addItem(voice.name, voice.id)
        index = self.config.TTSDefaultVoiceIndex
        if index < self.voice_widget.count():
            self.voice_widget.setCurrentIndex(index)
        self.voice_widget.currentIndexChanged.connect(self._voice_change_cb)

        self.apply_voice_index_widget = QDataPushButton("Apply")
        self.apply_voice_index_widget.setToolTip("Applies default selection to all TTS entries in the profile")
        self.apply_voice_index_widget.clicked.connect(self._handle_apply_voice_index)
        if not self.voice_widget.count():
            self.voice_widget.setPlaceholderText("No TTS voices available")
            self.voice_widget.setEnabled(False)
            self.apply_voice_index_widget.setEnabled(False)

        self.apply_voice_volume_widget = QDataPushButton("Apply")
        self.apply_voice_volume_widget.setToolTip("Applies default volume to all TTS entries in the profile")
        self.apply_voice_volume_widget.clicked.connect(self._handle_apply_voice_volume)

        self.apply_voice_rate_widget = QDataPushButton("Apply")
        self.apply_voice_rate_widget.setToolTip("Applies default playback rate (wpm) to all TTS entries in the profile")
        self.apply_voice_rate_widget.clicked.connect(self._handle_apply_voice_rate)

        self.tts_rate_widget = QIntLineEdit()
        self.tts_rate_widget.setRange(tts.rate_offset_min, tts.rate_offset_max)
        self.tts_rate_widget.setValue(self.config.initial_load_rate_tts)
        self.tts_rate_widget.valueChanged.connect(self._rate_changed_cb)
        self.tts_rate_widget.doubleClick.connect(self._rate_reset_cb)
        self.tts_rate_widget.setToolTip(f"Default playback rate in words per minute WPM ({tts.rate_offset_min}..{tts.rate_offset_max}")

        self.tts_volume_widget = QIntLineEdit()
        self.tts_volume_widget.setRange(0, 100)
        self.tts_volume_widget.setValue(self.config.initial_volume_tts)
        self.tts_volume_widget.valueChanged.connect(self._volume_changed_cb)
        self.tts_volume_widget.doubleClick.connect(self._volume_reset_cb)
        self.tts_volume_widget.setToolTip("Default volume percent (0..100)")

        widget, _ = getHContainer([self.voice_widget, self.apply_voice_index_widget], "  TTS Default Voice:")
        box.addWidget(widget)

        widget, _ = getHContainer(
            [self.tts_rate_widget, self.apply_voice_rate_widget],
            "  TTS Playback Rate (WPM):",
        )
        box.addWidget(widget)

        widget, _ = getHContainer(
            [self.tts_volume_widget, self.apply_voice_volume_widget],
            "  TTS Playback Volume:",
        )
        box.addWidget(widget)

        info_box = QInfoBox("Normal playback speed is 100 words per minute (WPM).")
        box.addWidget(info_box)

        page_layout.addWidget(box)

        content_widget = QScrollableWidget(page_widget)
        self.tab_container.addTab(content_widget, "Voice (TTS)")

    def _generate_on_load_changed(self, value):
        self.config.tts_generate_on_load = value

    def _skip_legacy_tts_conversion_changed(self, value: bool):
        self.config.skip_legacy_tts_conversion = value

    @QtCore.Slot()
    def _voice_change_cb(self):
        self.config.TTSDefaultVoiceIndex = self.voice_widget.currentIndex()

    @QtCore.Slot()
    def _handle_apply_voice_index(self):
        """applies the default voice to all TTS speech in the profile"""
        profile = gremlin.shared_state.current_profile
        if profile:
            voice_index = self.voice_widget.currentIndex()

            count = profile.apply_voice(voice_index=voice_index)

            if count:
                MessageBox(prompt=f"{count:,} TTS entries were changed.")

    @QtCore.Slot()
    def _handle_apply_voice_volume(self):
        """applies the default voice to all TTS speech in the profile"""
        profile = gremlin.shared_state.current_profile
        if profile:
            _voice_index = self.voice_widget.currentIndex()

            count = profile.apply_voice(voice_volume=self.config.initial_volume_tts)

            if count:
                MessageBox(prompt=f"{count:,} TTS entries were changed.")

    @QtCore.Slot()
    def _handle_apply_voice_rate(self):
        """applies the default voice to all TTS speech in the profile"""
        profile = gremlin.shared_state.current_profile
        if profile:
            count = profile.apply_voice(voice_rate=self.config.initial_load_rate_tts)

            if count:
                MessageBox(prompt=f"{count:,} TTS entries were changed.")

    # --------------------------------------------------------------------------------------------------------------------
    def _create_profile_page(self):
        """Creates the profile options page."""

        page_widget, page_layout = getVContainer()
        page_layout.setContentsMargins(6, 0, 6, 0)
        page_widget.setStyleSheet("background: black;")
        color = Color().tabBackgroundColor()
        css = f"background: {color};"
        page_widget.setStyleSheet(css)

        # holds the mapping of a process (.exe) to a profile (.xml)
        self._profile_mapper = gremlin.base_profile.ProfileMap()
        self._profile_map_exe_widgets = {}
        self._profile_map_xml_widgets = {}
        self._profile_map_mode_widgets = {}

        # Autoload profile option
        self.autoload_profile_widget = QDataCheckbox(
            "Automatically load a mapped profile based on current active process if a profile is mapped to that process",
            checked=self.config.autoload_profiles,
            tooltip='When set, GremlinEx will autoload and activate a mapped profile when in "run" mode on a process focus change',
            callback=self._autoload_mapped_profile,
        )

        self.keep_active_on_focus_lost_widget = QDataCheckbox("Keep last profile and mode active on focus loss")
        self.keep_active_on_focus_lost_widget.setToolTip(
            "If this option is set, the last active profile and mode will remain active until a different profile is loaded.\nThis can also happen if a new process has focus and that process maps to a different profile.\nWhen disabled, the active profile will be deactivated if the process does not have the focus."
        )
        self.keep_active_on_focus_lost_widget.clicked.connect(self._keep_focus)
        self.keep_active_on_focus_lost_widget.setChecked(self.config.keep_profile_active_on_focus_loss)

        self.keep_active_on_focus_lost_widget.setToolTip(
            "When set, GremlinEx will keep the profile active when the target application loses focus (such as on alt-tab).\nThis does not prevent a new profile from being loaded if mapped to another process."
        )

        # Activate profile on launch
        self.activate_on_launch_widget = QDataCheckbox(
            "Auto-Activate last profile on launch",
            checked=self.config.activate_on_launch,
            tooltip="When set, the last used profile will be automatically activated when GremlinEx starts",
            callback=self._activate_on_launch,
        )

        self.activate_on_process_focus_widget = QDataCheckbox(
            "Auto-Activate on process focus",
            checked=self.config.activate_on_process_focus,
            tooltip="When set, Gremlin Ex will automatically load and activate a profile when a mapped profile receives the focus regardless of other options",
            callback=self._activate_on_process_focus,
        )

        # Restore last mode on profile activate
        self.activate_restore_mode_widget = QDataCheckbox(
            "Restore last used mode on profile activation (global)",
            checked=self.config.restore_profile_mode_on_start,
            tooltip="""When set, activated profiles will use the last known mode the profile used. This is a global setting and overrides the per-profile option.
This setting is also available on a profile by profile basis on the profile tab, or in the modes editor.""",
            callback=self._restore_profile_mode,
        )

        self.reset_mode_on_process_activate_widget = QDataCheckbox(
            "Reset mode on process activation",
            checked=self.config.reset_mode_on_process_activate,
            tooltip="If set, the profile mode will be reset to the startup mode whenever the application has the focus",
            callback=self._reset_mode_on_process_activate,
        )

        # convert remap
        self.convert_vjoy_remap_widget = QDataCheckbox(
            "Convert legacy Remap",
            checked=self.config.convert_vjoy_remap,
            tooltip="When set, Remap actions will convert to Map To Vjoy when GremlinEx starts.\nThis will load a new, unsaved profile with the converted actions.",
            callback=self._convert_vjoy_remap,
        )

        # Activate profile on launch
        self.convert_response_curve_widget = QDataCheckbox(
            "Convert legacy Response Curve",
            checked=self.config.convert_response_curve,
            tooltip="When set, Response Curve actions will conver to the EX version when GremlinEx starts.",
            callback=self._convert_response_curve,
        )

        page_layout.addWidget(self.autoload_profile_widget)
        widget, _ = getHContainer(self.keep_active_on_focus_lost_widget, "  ")
        page_layout.addWidget(widget)
        widget, _ = getHContainer(self.activate_on_process_focus_widget, "  ")
        page_layout.addWidget(widget)
        widget, _ = getHContainer(self.activate_restore_mode_widget, "  ")
        page_layout.addWidget(widget)
        widget, _ = getHContainer(self.reset_mode_on_process_activate_widget, "  ")
        page_layout.addWidget(widget)

        page_layout.addWidget(self.activate_on_launch_widget)

        page_layout.addWidget(self.convert_vjoy_remap_widget)
        page_layout.addWidget(self.convert_response_curve_widget)

        # profile map widgets

        self.scroll_area = QtWidgets.QScrollArea()
        self.scroll_widget = QtWidgets.QWidget()
        self.scroll_layout = QtWidgets.QVBoxLayout()
        self.scroll_layout.setContentsMargins(6, 0, 6, 0)

        # Configure the widget holding the layout with all the buttons
        self.scroll_widget.setLayout(self.scroll_layout)
        # self.scroll_widget.setSizePolicy(QtWidgets.QSizePolicy.Expanding,QtWidgets.QSizePolicy.Expanding)
        self.scroll_area.setVerticalScrollBarPolicy(QtCore.Qt.ScrollBarAsNeeded)
        self.scroll_area.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarAsNeeded)

        # Configure the scroll area
        self.scroll_area.setMinimumWidth(300)
        self.scroll_area.setWidgetResizable(True)
        self.scroll_area.setWidget(self.scroll_widget)

        self.map_widget = QtWidgets.QWidget()
        self.map_layout = QtWidgets.QGridLayout()
        self.map_layout.setContentsMargins(0, 0, 0, 0)
        self.map_widget.setLayout(self.map_layout)

        self.scroll_layout.addWidget(self.map_widget)
        self.scroll_layout.setContentsMargins(6, 0, 6, 0)
        self.scroll_layout.addStretch()

        sort_profile_widget = QDataPushButton("Sort Profile", callback=self._sort_profile_cb, tooltip="Sorts mappings by profile")
        sort_process_widget = QDataPushButton("Sort Process", callback=self._sort_process_cb, tooltip="Sorts mappings by process")

        add_map_widget = QDataPushButton(
            "Add mapping",
            callback=self._add_profile_map_cb,
            tooltip="Adds a new application (process) to profile mapping entry",
        )
        icon = Icons.addIcon()
        add_map_widget.setIcon(icon)

        self.backup_count_widget = QIntLineEdit()
        self.backup_count_widget.setRange(0, 50)
        count = self.config.backup_count
        self.backup_count_widget.setValue(count)
        self.backup_count_widget.valueChanged.connect(self._backup_count_changed)
        self.backup_count_widget.setToolTip("Number of backups to make when saving a profile.\nSet to 0 to disable backups.")

        self.backup_count_disabled = QtWidgets.QLabel("(disabled)")
        self.backup_count_disabled.setVisible(count == 0)

        widgets = [
            "Profile backup count:",
            self.backup_count_widget,
            self.backup_count_disabled,
        ]
        backup_container = getHContainer(widgets, widget_only=True)
        page_layout.addWidget(backup_container)

        widgets = [
            "Process/Profile map:",
            "||",
            sort_profile_widget,
            sort_process_widget,
            add_map_widget,
        ]

        container_bar_widget = getHContainer(widgets, widget_only=True, left_margin=6, right_margin=6)

        # force a data reload
        self._profile_mapper.load_profile_map()
        self._populate_map()

        # enable/disable components
        self._autoload_mapped_profile(self.autoload_profile_widget.isChecked())

        page_layout.addWidget(container_bar_widget)
        page_layout.addWidget(self.scroll_area)

        self.tab_container.addTab(page_widget, "Profile Options")

    # --------------------------------------------------------------------------------------------------------------------
    def _create_verbose_page(self):
        """Creates the profile options page."""
        page_widget, page_layout = getVContainer()
        # page_widget.setMaximumWidth(self._max_content_width)

        column_widget = QtWidgets.QWidget()
        column_widget.setContentsMargins(0, 0, 0, 0)
        column_layout = QtWidgets.QGridLayout(column_widget)
        column_layout.setContentsMargins(0, 0, 0, 0)

        page_layout.addWidget(column_widget)

        verbose_widget = QtWidgets.QCheckBox("Enable Verbose Log Mode")
        verbose = self.config.verbose
        verbose_widget.setChecked(verbose)
        verbose_widget.clicked.connect(self._verbose_cb)
        page_layout.addWidget(verbose_widget)

        # verbose modes

        self._verbose_mode_widgets = {}
        box = QBoxFrameLayout(title="Verbose Modes", transparent=True)

        modes = [mode for mode in gremlin.config.VerboseMode]
        modes.sort(key=lambda x: x.name.casefold())

        width = 0

        for mode in modes:
            if mode in (
                gremlin.config.VerboseMode.NotSet,
                gremlin.config.VerboseMode.All,
            ):
                continue
            is_checked = self.config.is_verbose_mode(mode)
            widget = QDataCheckbox(mode.name, data=mode, callback=self._verbose_set_cb, value=is_checked)
            w = widget.sizeHint().width()
            width = max(width, w)

            self._verbose_mode_widgets[mode] = widget

        for widget in self._verbose_mode_widgets.values():
            widget.setMinimumWidth(width)

        container_widget = getFlowContainer(self._verbose_mode_widgets, widget_only=True)
        box.addWidget(container_widget)

        page_layout.addWidget(box)

        widget = QDataPushButton("All Off", callback=self._handle_verbose_all_off, tooltip="All options off")
        container = getHContainer(widget, widget_only=True)
        page_layout.addWidget(container)

        widget = QDataCheckbox(
            "Enable HID enumerations",
            value=self.config.hid_list_enabled,
            callback=self._handle_hid_list_enabled_changed,
            tooltip="Enables HID list enumeration on GremlinEx start (this can increase application load time as checks are performed).",
        )

        page_layout.addWidget(widget)
        container_widget.setEnabled(verbose)
        self._verbose_container_widget: QtWidgets.QWidget = container_widget

        # info box

        text = """Warning: these options can significantly degrade performance due to the amount of log data generated.
Log file size can grow quickly in the megabyte range. Please only use these modes to diagnose a specific subsystem.
Avoid detailed/extra mode unless directed to as these are very verbose.
"""
        box = QInfoBox(text)

        page_layout.addWidget(box)

        page_layout.addStretch()

        content_widget = QScrollableWidget(page_widget)
        self.tab_container.addTab(content_widget, "Verbosity")

    @QtCore.Slot(bool)
    def _show_id_changed(self, checked: bool):
        self.config.show_container_id = checked

    @QtCore.Slot(bool)
    def _handle_hid_list_enabled_changed(self, checked: bool):
        self.config.hid_list_enabled = checked

    @QtCore.Slot(bool)
    def _handle_dropdown_wheel_changed(self, checked: bool):
        self.config.dropdown_use_mouse_wheel = checked

    @QtCore.Slot(bool)
    def _hide_default_mode_changed(self, checked: bool):
        self.config.hide_default_mode = checked

    def _create_osc_page(self):
        page_widget = QtWidgets.QWidget()
        page_layout = QtWidgets.QVBoxLayout(page_widget)

        column_widget = QtWidgets.QWidget()
        column_widget.setContentsMargins(0, 0, 0, 0)
        column_layout = QtWidgets.QGridLayout(column_widget)
        column_layout.setContentsMargins(0, 0, 0, 0)

        page_layout.addWidget(column_widget)

        self.osc_enabled = QDataCheckbox(
            "Enable OSC",
            checked=self.config.osc_enabled,
            callback=self._osc_enabled,
            tooltip="When set, GremlinEx can receive or send OSC commands when a profile is activated.",
        )

        self.osc_pad_arg_widget = QDataCheckbox(
            "Pad zero argument commands",
            checked=self.config.osc_pad_args,
            callback=self._osc_pad_args,
            tooltip="When set, GremlinEx will add a default argument (1.0) to commands with no arguments - this is required by some target platforms to understand commands.",
        )

        self.osc_input_port = QIntLineEdit()
        self.osc_input_port.setRange(4096, 65535)
        self.osc_input_port.setEnabled(self.config.osc_enabled)
        port = self.config.osc_input_port
        self.osc_input_port.setValue(port)
        self.osc_input_port.valueChanged.connect(self._osc_input_port)

        self.osc_output_port = QIntLineEdit()
        self.osc_output_port.setRange(4096, 65535)
        self.osc_output_port.setEnabled(self.config.osc_enabled)
        port = self.config.osc_output_port
        self.osc_output_port.setValue(port)
        self.osc_output_port.valueChanged.connect(self._osc_output_port)

        w = get_text_width("MMM.MMM.MMM.MMM MM")

        remote_host_ip_widget = QDataIPLineEdit()
        remote_host_ip_widget.setText(self.config.osc_host)
        remote_host_ip_widget.setEnabled(self.config.osc_enabled)
        remote_host_ip_widget.lostFocus.connect(self._osc_host_exit)
        remote_host_ip_widget.setMinimumWidth(w)
        remote_host_ip_widget.setMaximumWidth(w)

        self.osc_no_args_autorelease_widget = QDataCheckbox(
            "Autorelease on no arg messages",
            checked=self.config.osc_no_arg_autorelease,
            callback=self._handle_osc_no_arg_autorelease_changed,
            tooltip="If set, inbound OSC messages with no parameter will be considered as an input trigger that auto-releases",
        )

        self.osc_autorelease_delay_widget = QDelayWidget(
            self.config.osc_default_autorelease_delay * 1000,
            callback=self._handle_osc_autorelease_delay_changed,
            label="Default Autorelease Delay:",
        )
        self.osc_autorelease_delay_widget.setToolTip("Default OSC autorelease")

        # midi enabled
        self.midi_enabled = QDataCheckbox(
            "Enable MIDI",
            checked=self.config.midi_enabled,
            callback=self._midi_enabled,
            tooltip="When set, GremlinEx will listen for MIDI data when a profile is activated.",
        )
        container = QtWidgets.QWidget()
        container.setContentsMargins(8, 0, 0, 0)
        layout = QtWidgets.QHBoxLayout(container)
        layout.setContentsMargins(0, 0, 0, 0)

        layout.addWidget(self.midi_enabled)

        page_layout.addWidget(QtWidgets.QLabel("MIDI Input Options:"))
        page_layout.addWidget(container)

        container = QtWidgets.QWidget()
        container.setContentsMargins(8, 0, 0, 0)
        layout = QtWidgets.QHBoxLayout(container)
        layout.setContentsMargins(0, 0, 0, 0)

        layout.addWidget(self.osc_enabled)

        page_layout.addWidget(QtWidgets.QLabel("OSC (Open Sound Control) Input Options:"))
        page_layout.addWidget(container)

        container = QtWidgets.QWidget()
        container.setContentsMargins(16, 0, 0, 0)
        layout = QtWidgets.QGridLayout(container)
        layout.setContentsMargins(0, 0, 0, 0)

        self._host_ip = self.config.hostIp
        if not self._host_ip:
            self._host_ip = next((ipa for ipa in gremlin.util.getHostIp()), None)
        if not self._host_ip:
            self._host_ip = "127.0.0.1"
        else:
            self.config.hostIp = self._host_ip

        # display the local host IP (this is the GremlinEx server IP and cannot be changed)
        self._local_host_ip_widget = QDataIPLineEdit()
        self._local_host_ip_widget.setText(self._host_ip)
        self._local_host_ip_widget.textChanged.connect(self._local_host_ip_changed)
        self._local_host_ip_widget.setReadOnly(True)
        self._local_host_ip_widget.setMinimumWidth(w)
        self._local_host_ip_widget.setMaximumWidth(w)

        self._select_ip_widget = QDataPushButton("Select")
        self._select_ip_widget.setToolTip("Selects a different IP address for the GremlinEx OSC listener if the host has more than one IP address.")
        self._select_ip_widget.clicked.connect(self._change_host_ip)

        row = 0
        col = 0
        layout.addWidget(QtWidgets.QLabel("GremlinEx IP:"), row, col)
        col += 1
        layout.addWidget(self._local_host_ip_widget, row, col)
        col += 1
        layout.addWidget(self._select_ip_widget, row, col)
        col += 1
        layout.addWidget(QtWidgets.QLabel("Input port:"), row, col)
        col += 1
        layout.addWidget(self.osc_input_port, row, col)
        col += 1
        layout.addWidget(QtWidgets.QLabel(""), row, col)
        stretch_col = col

        row += 1
        col = 0
        layout.addWidget(QtWidgets.QLabel("Output IP:"), row, col)
        col += 1
        layout.addWidget(remote_host_ip_widget, row, col)
        col += 2
        layout.addWidget(QtWidgets.QLabel("Output port:"), row, col)
        col += 1
        layout.addWidget(self.osc_output_port, row, col)

        row += 1
        col = 0
        layout.addWidget(self.osc_pad_arg_widget, row, col, 1, -1)
        row += 1
        col = 0
        layout.addWidget(self.osc_no_args_autorelease_widget, row, col, 1, -1)
        row += 1
        col = 0
        layout.addWidget(self.osc_autorelease_delay_widget, row, col, 1, -1)

        layout.setColumnStretch(stretch_col, 2)

        page_layout.addWidget(container)

        msg = """Please configure the network information used for the OSC components in GremlinEx:

The GremlinEx IP is the host IP address.
This IP is what GremlinEx will listen on for OSC data sent to it from a network client.
This IP address is selected from a drop down listing all known IP addresses for the current machine.
The host port number defaults to 8000, and is the UDP port GremlinEx will listen on for OSC packets.
This can be changed to any valid UDP port but cannot be the same as the send port below.

The second IP is where GremlinEx sends OSC data.
This entry is a manual entry for the IP of the client GremlinEx will send OSC data to.
The client port number defaults to 8001.  This can be changed to any valid UDP port and cannot be
the same as the host port.

Both IP addresses should be local subnet IP addresses.
Note that firewall rules must allow traffic on the selected IP addresses/ports for any data to be received or transmitted.



            """

        info_box = QInfoBox(msg)

        page_layout.addWidget(info_box)

        page_layout.addStretch()

        content_widget = QScrollableWidget(page_widget)
        self.tab_container.addTab(content_widget, "OSC/MIDI")

    def _create_streamdeck_page(self):
        """Creates the Stream Deck bridge / plugin options page."""
        page_widget = QtWidgets.QWidget()
        page_layout = QtWidgets.QVBoxLayout(page_widget)

        page_layout.addWidget(QtWidgets.QLabel("Stream Deck (Elgato plugin bridge):"))
        sd_container = QtWidgets.QWidget()
        sd_container.setContentsMargins(8, 0, 0, 0)
        sd_layout = QtWidgets.QGridLayout(sd_container)
        sd_layout.setContentsMargins(0, 0, 0, 0)

        self.streamdeck_enabled = QDataCheckbox(
            "Enable Stream Deck bridge",
            checked=self.config.streamdeck_enabled,
            callback=self._streamdeck_enabled,
            tooltip=(
                "When set, GremlinEx listens for the GEX Stream Deck plugin over a localhost WebSocket. "
                "Stream Deck software stays running (Wave Link / multi-deck safe)."
            ),
        )

        self.streamdeck_bridge_port = QIntLineEdit()
        self.streamdeck_bridge_port.setRange(4096, 65535)
        self.streamdeck_bridge_port.setValue(self.config.streamdeck_bridge_port)
        self.streamdeck_bridge_port.setEnabled(self.config.streamdeck_enabled)
        self.streamdeck_bridge_port.valueChanged.connect(self._streamdeck_bridge_port)

        sd_layout.addWidget(self.streamdeck_enabled, 0, 0, 1, 2)
        sd_layout.addWidget(QtWidgets.QLabel("Bridge port:"), 1, 0)
        sd_layout.addWidget(self.streamdeck_bridge_port, 1, 1)
        page_layout.addWidget(sd_container)

        install_row = QtWidgets.QWidget()
        install_row.setContentsMargins(8, 0, 0, 0)
        install_layout = QtWidgets.QHBoxLayout(install_row)
        install_layout.setContentsMargins(0, 0, 0, 0)
        self.streamdeck_install_plugin_btn = QDataPushButton(
            "Install Stream Deck plugin…",
            callback=self._streamdeck_install_plugin,
            tooltip="Copy the GEX plugin into Elgato Stream Deck’s Plugins folder.\nQuit Stream Deck software first, then relaunch it after install.",
        )

        install_layout.addWidget(self.streamdeck_install_plugin_btn)
        install_layout.addStretch()
        page_layout.addWidget(install_row)

        sd_msg = (
            "Install the GEX Stream Deck plugin (button above), keep Elgato Stream Deck software running, "
            "and place GEX Button / GEX Dial actions on keys. Icons and titles stay in Stream Deck software. "
            "Default bridge: ws://127.0.0.1:9020\n\n"
            "Plugin folder is normally:\n"
            "%AppData%\\Elgato\\StreamDeck\\Plugins\\"
        )
        page_layout.addWidget(QInfoBox(sd_msg))

        page_layout.addStretch()

        content_widget = QScrollableWidget(page_widget)
        self.tab_container.addTab(content_widget, "Stream Deck")

    def _create_overlay_page(self):
        settings = OverlayWebSettingsWidget(self.config)
        settings.changed.connect(settings.save)
        self._overlay_options_tab = QScrollableWidget(settings)
        self.tab_container.addTab(self._overlay_options_tab, "Overlay/Web")

        def refresh_on_open(index):
            if self.tab_container.widget(index) is self._overlay_options_tab:
                settings.load()

        self.tab_container.currentChanged.connect(refresh_on_open)

    def _create_modules_page(self):
        """Creates the module enable/disable page"""
        page_widget = QtWidgets.QWidget()
        page_layout = QtWidgets.QVBoxLayout(page_widget)

        # cache the current visibilty

        page_layout.addWidget(QtWidgets.QLabel("Module Configuration Options"))

        modules = [
            (
                "streamdeck",
                "StreamDeck Bridge",
                "GremlinEx enables the StreamDeck bridge module to manage Elgato StreamDecks.",
                "GEX_STREAMDECK_ENABLED",
            ),
            (
                "overlay",
                "Overlay/Web",
                "Enable the editor for desktop overlays and browser pages.",
                "GEX_OVERLAY_ENABLED",
            ),
            (
                "afcs",
                "AFCS",
                "When set, GremlinEx enables the AFCS visual axis-flow designer tab and Map to AFCS action.",
                "GEX_AFCS_ENABLED",
            ),
            (
                "midi",
                "MIDI",
                "When set, GremlinEx enables the MIDI module for interacting with MIDI devices.",
                "GEX_MIDI_ENABLED",
            ),
            (
                "osc",
                "OSC",
                "When set, GremlinEx enables the OSC module for interacting with OSC protocols including Bitfocus managed devices, and OSC control surfaces on the network.",
                "GEX_OSC_ENABLED",
            ),
            (
                "voice",
                "Voice",
                "When set, GremlinEx enabl es the voice module for voice command interactions.",
                "GEX_VOICE_ENABLED",
            ),
            (
                "octavi",
                "Octavi",
                "When set, GremlinEx enables the Octavi device module for interacting with Octavi devices.",
                "GEX_OCTAVI_ENABLED",
            ),
            (
                "loopback",
                "Loopback",
                "Enable the internal Loopback device and its virtual outputs after restarting GremlinEx.",
                "",
            ),
            (
                "space_mouse",
                "Space Mouse",
                "Enable 3Dconnexion Space Mouse inputs after restarting GremlinEx.",
                "",
            ),
            (
                "maestro",
                "Maestro",
                "When set, GremlinEx enables the Maestro bridge module for interacting with HID Maestro virtual controllers.",
                "GEX_MAESTRO_ENABLED",
            ),
            (
                "simconnect",
                "SimConnect (MSFS)",
                "Enable the SimConnect connection to Microsoft Flight Simulator and the Map to SimConnect action after restarting GremlinEx.",
                "GEX_SIMCONNECT_ENABLED",
            ),
        ]

        self._module_visible_map = {
            "streamdeck": self.config.isDeviceVisible(gremlin.shared_state.streamdeck_tab_guid),
            "overlay": self.config.isDeviceVisible(gremlin.shared_state.overlay_tab_guid),
            "afcs": self.config.isDeviceVisible(gremlin.shared_state.afcs_tab_guid),
            "midi": self.config.isDeviceVisible(gremlin.shared_state.midi_tab_guid),
            "osc": self.config.isDeviceVisible(gremlin.shared_state.osc_tab_guid),
            "voice": self.config.isDeviceVisible(gremlin.shared_state.voice_tab_guid),
            "octavi": self.config.isDeviceVisible(gremlin.shared_state.octavi_tab_guid),
            "loopback": self.config.isDeviceVisible(gremlin.shared_state.loopback_tab_guid),
            "maestro": self.config.maestro_enabled,
            "simconnect": self.config.simconnect_enabled,
        }

        widgets = []
        self._initially_disabled_modules = {}
        for data, name, description, env_var in modules:
            enabled = True
            match data:
                case "streamdeck":
                    value = self.config.streamdeck_enabled
                case "overlay":
                    value = self.config.overlay_enabled
                case "afcs":
                    value = self.config.afcs_enabled
                case "midi":
                    value = self.config.midi_enabled
                case "osc":
                    value = self.config.osc_enabled
                case "voice":
                    value = self.config.voice_enabled
                case "octavi":
                    value = self.config.octavi_enabled
                case "loopback":
                    value = self.config.loopback_enabled
                case "space_mouse":
                    value = self.config.space_mouse_enabled
                case "maestro":
                    value = self.config.maestro_enabled
                    enabled = False
                case "simconnect":
                    value = self.config.simconnect_enabled
                    enabled = gremlin.config.SIMCONNECT_ENABLED
                    if not enabled:
                        description = f"Disabled by {env_var}."
            if enabled and not value:
                self._initially_disabled_modules[f"{data}_enabled"] = name
            checkbox = QDataCheckbox(name, value=value, data=data, tooltip=description, callbackEx=self._handle_module_enabled_changed)
            checkbox.setEnabled(enabled)
            if data == "simconnect":
                self._simconnect_module_checkbox = checkbox
            if env_var and env_var in os.environ and os.environ[env_var].lower() in ("1", "true", "yes"):
                var_widget = QtWidgets.QLabel(f"({env_var} set)")
                widget = getHContainer([checkbox, var_widget, "||"], widget_only=True)
            else:
                widget = checkbox

            if data == "overlay":
                self._overlay_module_checkbox = checkbox
                settings_button = QDataPushButton(
                    "Overlay/Web settings…",
                    clicked=lambda: self.tab_container.setCurrentWidget(self._overlay_options_tab),
                )
                widget = getHContainer([widget, settings_button, "||"], widget_only=True)
            widgets.append(widget)
            if data == "maestro":
                widgets.append(
                    QDataCheckbox(
                        "Show the GEX Maestro Bridge migration reminder at startup",
                        value=self.config.show_bridge_nagging_message,
                        tooltip="Show the reminder when GEX detects vJoy but cannot find GEX Maestro Bridge.",
                        callback=lambda checked: setattr(self.config, "show_bridge_nagging_message", checked),
                    )
                )

        widgets.append(
            QDataCheckbox(
                "Show plugin inputs as device tabs",
                value=self.config.show_plugin_inputs_as_devices,
                tooltip="Show each plugin instance with mappable inputs as a device tab. You can always edit these mappings from the Plugins tab.",
                callback=self._show_plugin_inputs_as_devices_changed,
            )
        )

        widget = getVContainer(widgets, widget_only=True, left_margin=8)
        page_layout.addWidget(widget)

        page_layout.addWidget(QHorizontalLine())
        msg = """
Changing enabled module settings requires a GEX restart.
Profile data for a module may be deleted if the module is disabled.
Enabled modules may not show until the device filter is updated.
"""
        warning_widget = QInfoBox(msg)
        page_layout.addWidget(warning_widget)

        page_layout.addStretch()
        content_widget = QScrollableWidget(page_widget)

        self.tab_container.addTab(content_widget, "Modules")

        def refresh_on_open(index):
            if self.tab_container.widget(index) is content_widget:
                with QtCore.QSignalBlocker(self._overlay_module_checkbox):
                    self._overlay_module_checkbox.setChecked(self.config.overlay_enabled)

        self.tab_container.currentChanged.connect(refresh_on_open)

    def _show_plugin_inputs_as_devices_changed(self, checked: bool):
        self.config.show_plugin_inputs_as_devices = checked
        self._reload_needed = True

    def _handle_module_enabled_changed(self, widget, checked):
        """handle module activation/deactivation

        if a module is newly activated, the device filter is updated to make sure it is visible

        """
        data = widget.data

        match data:
            case "streamdeck":
                self.config.streamdeck_enabled = checked
                if checked and not self._module_visible_map[data]:
                    self.config.setDeviceVisible(gremlin.shared_state.streamdeck_tab_guid, True)
            case "overlay":
                self.config.overlay_enabled = checked
                if checked and not self._module_visible_map[data]:
                    self.config.setDeviceVisible(gremlin.shared_state.overlay_tab_guid, True)
            case "afcs":
                self.config.afcs_enabled = checked
                if checked and not self._module_visible_map[data]:
                    self.config.setDeviceVisible(gremlin.shared_state.afcs_tab_guid, True)
            case "midi":
                self.config.midi_enabled = checked
                if checked and not self._module_visible_map[data]:
                    self.config.setDeviceVisible(gremlin.shared_state.midi_tab_guid, True)
            case "osc":
                self.config.osc_enabled = checked
                if checked and not self._module_visible_map[data]:
                    self.config.setDeviceVisible(gremlin.shared_state.osc_tab_guid, True)
            case "voice":
                self.config.voice_enabled = checked
                if checked and not self._module_visible_map[data]:
                    self.config.setDeviceVisible(gremlin.shared_state.voice_tab_guid, True)
            case "octavi":
                self.config.octavi_enabled = checked
                if checked and not self._module_visible_map[data]:
                    self.config.setDeviceVisible(gremlin.shared_state.octavi_tab_guid, True)
            case "loopback":
                self.config.loopback_enabled = checked
                if checked and not self._module_visible_map[data]:
                    self.config.setDeviceVisible(gremlin.shared_state.loopback_tab_guid, True)
            case "space_mouse":
                self.config.space_mouse_enabled = checked
            case "maestro":
                self.config.maestro_enabled = checked
                # update visibility of tool
                self.config.maestro_enabled = checked
                gremlin.shared_state.ui.setMaestroEnabled(checked)
            case "simconnect":
                self._handle_simconnect_enabled_changed(checked)
            case "osc":
                self.config.osc_enabled = checked
                if checked and not self._module_visible_map[data]:
                    self.config.setDeviceVisible(gremlin.shared_state.osc_tab_guid, True)
            case "voice":
                self.config.voice_enabled = checked
                if checked and not self._module_visible_map[data]:
                    self.config.setDeviceVisible(gremlin.shared_state.voice_tab_guid, True)
            case "octavi":
                self.config.octavi_enabled = checked
                if checked and not self._module_visible_map[data]:
                    self.config.setDeviceVisible(gremlin.shared_state.octavi_tab_guid, True)
            case _:
                raise ValueError(f"Unknown module: {data}")

    def _handle_verbose_all_off(self, widget):
        for verbose_widget in self._verbose_mode_widgets.values():
            verbose_widget.setChecked(False)

    @QtCore.Slot(bool)
    def _handle_osc_no_arg_autorelease_changed(self, checked: bool):
        self.config.osc_no_arg_autorelease = checked

    def _handle_osc_autorelease_delay_changed(self, value):
        self.config.osc_default_autorelease_delay = value / 1000  # to seconds

    @QtCore.Slot(int)
    def _mouse_wheel_delay_change_value(self, value: int):
        value = value / 1000  # to seconds
        self.config.mouse_wheel_autorelease_delay = value

    @QtCore.Slot(bool)
    def _osc_pad_args(self, checked: bool):
        self.config.osc_pad_args = checked

    @QtCore.Slot()
    def _remote_control_server_ip_select(self):
        """Select the remote server or a local broadcast interface."""
        broadcasting = self.config.enable_remote_broadcast
        host = self._host_ip if broadcasting else self._remote_test_host.text()
        self._host_dialog = HostIpDialog(host, parent=self, browse_network=not broadcasting)
        self._host_dialog.accepted.connect(self._broadcast_host_ip_selected)
        self._host_dialog.setExistingOnly(broadcasting)
        self._host_dialog.exec()
        self._host_dialog = None

    @QtCore.Slot()
    def _broadcast_host_ip_selected(self):
        self._set_remote_server_address(self._host_dialog._host_ip)

    def _set_remote_server_address(self, host_ip):
        if not self.config.enable_remote_broadcast:
            self._remote_test_host.setText(host_ip)
        self.remote_control_server_widget.setText(host_ip)
        self._remote_control_server_ip_changed()

    @QtCore.Slot()
    def _change_host_ip(self):
        """select a host IP address for hosts with multiple IPs"""
        self._host_dialog = HostIpDialog(self._host_ip)
        self._host_dialog.accepted.connect(self._host_ip_selected)
        self._host_dialog.setExistingOnly(True)
        self._host_dialog.exec()
        self._host_dialog = None

    @QtCore.Slot()
    def _host_ip_selected(self):
        self._host_ip = self._host_dialog._host_ip
        self._local_host_ip_widget.setText(self._host_ip)

    @QtCore.Slot()
    def _local_host_ip_changed(self):
        host_ip = self._local_host_ip_widget.text()
        self.config.host_ip = host_ip

    def _create_simconnect_page(self):
        page_widget = QtWidgets.QWidget()
        page_layout = QtWidgets.QVBoxLayout(page_widget)

        page_layout.addWidget(QtWidgets.QLabel("MSFS SimConnect options:"))

        checkbox = QtWidgets.QCheckBox("Enable SimConnect")
        checkbox.setChecked(self.config.simconnect_enabled)
        checkbox.setEnabled(gremlin.config.SIMCONNECT_ENABLED)
        if not checkbox.isEnabled():
            checkbox.setToolTip("Disabled by GEX_SIMCONNECT_ENABLED.")
        checkbox.clicked.connect(self._handle_simconnect_enabled_changed)
        self._simconnect_options_checkbox = checkbox
        page_layout.addWidget(checkbox)

        widget = QtWidgets.QCheckBox("Show options button on toolbar")
        widget.setToolTip("Displays the Simconnect options icon on the toolbar for quick access")
        widget.setChecked(self.config.show_simconnect_options_on_toolbar)
        widget.clicked.connect(self._show_simconnect_options_on_toolbar)

        page_layout.addWidget(widget)

        widget = QDataCheckbox(
            "Change profile mode based on active aicraft",
            tooltip="When enabled, the profile mode will automatically change based on the mode associated with the active player aircraft in Flight Simulator",
            callback=self._auto_mode_select_cb,
            checked=self.config.simconnect_auto_mode_select,
        )

        page_layout.addWidget(widget)

        widget = QDataCheckbox(
            "Lock the mode to the active aicraft",
            tooltip="When enabled, the profile mode mapped to the aircraft will stay locked in that mode and other mode changes will be ignored.\nThis prevents inadvertent loss of control due to other GremlinEx actions.",
            callback=self._auto_mode_lock_cb,
            checked=self.config.simconnect_auto_mode_lock,
        )

        page_layout.addWidget(widget)

        widget = QDataCheckbox(
            "Stop profile on sim exit",
            tooltip="When enabled, the profile will stop when the simulator exits.",
            callback=self._stop_profile_on_sim_stop_cb,
            checked=self.config.simconnect_stop_profile_on_sim_stop,
        )

        page_layout.addWidget(widget)

        page_layout.addStretch()

        content_widget = QScrollableWidget(page_widget)
        self.tab_container.addTab(content_widget, "MSFS SimConnect")

    @QtCore.Slot(bool)
    def _handle_simconnect_enabled_changed(self, checked: bool):
        self.config.simconnect_enabled = checked
        with QtCore.QSignalBlocker(self._simconnect_module_checkbox):
            self._simconnect_module_checkbox.setChecked(checked)
        self._simconnect_options_checkbox.setChecked(checked)

    @QtCore.Slot(bool)
    def _auto_mode_select_cb(self, checked: bool):
        """auto mode changed"""
        self.config.simconnect_auto_mode_select = checked

    @QtCore.Slot(bool)
    def _auto_mode_lock_cb(self, checked: bool):
        """auto mode lock changed"""
        self.config.simconnect_auto_mode_lock = checked

    @QtCore.Slot(bool)
    def _stop_profile_on_sim_stop_cb(self, checked: bool):
        """auto mode lock changed"""
        self.config.simconnect_stop_profile_on_sim_stop = checked

    @QtCore.Slot(bool)
    def _show_simconnect_options_on_toolbar(self, checked: bool):
        self.config.show_simconnect_options_on_toolbar = checked
        el = gremlin.event_handler.EventListener()
        el.toolbar_changed.emit()  # tell the Ui to change the toolbar

    def _create_vigem_page(self):
        page_widget = QtWidgets.QWidget()
        page_layout = QtWidgets.QVBoxLayout(page_widget)

        page_layout.addWidget(QtWidgets.QLabel("VIGEM (Virtual Gamepad Emulator) options:"))

        # gamepad device count
        container = QtWidgets.QWidget()
        container.setContentsMargins(8, 0, 0, 0)
        layout = QtWidgets.QHBoxLayout(container)
        layout.setContentsMargins(0, 0, 0, 0)
        self.gamepad_device_count_widget = QtWidgets.QSpinBox()
        self.gamepad_device_count_widget.setRange(0, 4)  # 0 (none), 1 to 4 devices
        self.gamepad_device_count_widget.setValue(self.config.vigem_device_count)
        self.gamepad_device_count_widget.setToolTip("Number of virtual gamepad devices to create, 0 for none, 1 to 4")
        self.gamepad_device_count_widget.valueChanged.connect(self._vigem_device_count_changed)
        layout.addWidget(QtWidgets.QLabel("Gamepad count:"))
        layout.addWidget(self.gamepad_device_count_widget)
        layout.addStretch()

        page_layout.addWidget(container)

        label = QtWidgets.QLabel("Set the number of gamepads to zero (0) to disable VIGEM.")
        label.setContentsMargins(8, 0, 0, 0)
        page_layout.addWidget(label)

        msg = """VIGEM virtual game controllers are only available if separately installed."""
        info_box = QInfoBox(msg)
        page_layout.addWidget(info_box)

        page_layout.addStretch()

        content_widget = QScrollableWidget(page_widget)
        self.tab_container.addTab(content_widget, "VIGEM")

    def closeEvent(self, event):
        """Releases the test socket before saving Options."""
        self._cancel_remote_connection_test()
        self.save()

        gremlin.util.clear_widget_references(self)

        # forcibly garbage collect dialog widgets
        gremlin.util.clear_layout(self.main_layout)

        if self._reload_needed:
            el = gremlin.event_handler.EventListener()
            el.feature_changed.emit(None)  # tell the application to reload

        return super().closeEvent(event)

    def save(self):
        self.config.save()

    @QtCore.Slot(int)
    def _device_tab_max_rows_changed(self, rows: int):
        self.config.device_tab_max_rows = rows

    def _update_highlight_options(self):
        """enables/disables device highlight options based on state"""
        enabled = self.config.highlight_enabled
        self.highlight_autoswitch.setEnabled(enabled)
        self.highlight_input_buttons.setEnabled(enabled)
        self.highlight_hat_center.setEnabled(enabled and self.config.highlight_input_buttons)
        self.highlight_input_axis.setEnabled(enabled)
        self.highlight_hotkey_autoswitch.setEnabled(enabled)

    @QtCore.Slot()
    def _theme_changed(self):
        theme = self.sender().data
        self.config.theme = theme
        # self.customize_theme_widget.setEnabled(theme == "custom")
        app = QtWidgets.QApplication.instance()
        app.setStyleSheet(Color().cssApplication())

    @QtCore.Slot(bool)
    def _highlight_enabled_cb(self, checked: bool):
        self.config.highlight_enabled = checked
        self._update_highlight_options()

    @QtCore.Slot(int)
    def _rate_changed_cb(self, value: int):
        self.config.initial_load_rate_tts = value

    @QtCore.Slot()
    def _rate_reset_cb(self):
        self.tts_rate_widget.setValue(100)

    @QtCore.Slot(int)
    def _volume_changed_cb(self, value: int):
        self.config.initial_volume_tts = value

    @QtCore.Slot()
    def _volume_reset_cb(self):
        self.tts_rate_widget.setValue(80)

    @QtCore.Slot(bool)
    def _autoload_mapped_profile(self, checked: bool):
        """Stores profile autoloading preference.

        :param clicked whether or not the checkbox is ticked
        """
        self.keep_active_on_focus_lost_widget.setEnabled(checked)
        self.activate_on_process_focus_widget.setEnabled(checked)
        self.activate_restore_mode_widget.setEnabled(checked)
        self.reset_mode_on_process_activate_widget.setEnabled(checked)
        self.config.autoload_profiles = checked

    @QtCore.Slot()
    def _backup_count_changed(self):
        count = self.backup_count_widget.value()
        self.config.backup_count = count
        self.backup_count_disabled.setVisible(count == 0)

    @QtCore.Slot(bool)
    def _keep_focus(self, checked: bool):
        self.config.keep_profile_active_on_focus_loss = checked

    @QtCore.Slot(bool)
    def _activate_on_launch(self, checked: bool):
        self.config.activate_on_launch = checked

    @QtCore.Slot(bool)
    def _activate_on_process_focus(self, checked: bool):
        self.config.activate_on_process_focus = checked

    @QtCore.Slot(bool)
    def _runtime_ui_update(self, checked: bool):
        self.config.runtime_ui_update = checked

    @QtCore.Slot(bool)
    def _restore_profile_mode(self, checked: bool):
        self.config.restore_profile_mode_on_start = checked

    @QtCore.Slot(bool)
    def _convert_vjoy_remap(self, checked: bool):
        self.config.convert_vjoy_remap = checked

    @QtCore.Slot(bool)
    def _convert_response_curve(self, checked: bool):
        self.config.convert_response_curve = checked

    @QtCore.Slot(bool)
    def _tts_suppress_changed(self, checked: bool):
        self.config.tts_suppress_duplicate = checked

    @QtCore.Slot(bool)
    def _tts_initial_load_mode_changed(self, checked: bool):
        self.config.initial_load_mode_tts = checked

    @QtCore.Slot(bool)
    def _reset_mode_on_process_activate(self, checked: bool):
        self.config.reset_mode_on_process_activate = checked

    @QtCore.Slot(bool)
    def _close_to_systray(self, checked: bool):
        self.config.close_to_tray = checked

    @QtCore.Slot(bool)
    def _import_prompt(self, checked: bool):
        self.config.import_prompt_enabled = checked

    @QtCore.Slot(bool)
    def _debug_ui(self, checked: bool):
        self.config.debug_ui = checked

    @QtCore.Slot(bool)
    def _runtime_ui_active(self, checked: bool):
        self.config.runtime_ui_active = checked

    @QtCore.Slot(bool)
    def _sync_last_selection(self, checked: bool):
        self.config.sync_last_selection = checked

    @QtCore.Slot(bool)
    def _runtime_ignore_device_change(self, checked: bool):
        self.config.runtime_ignore_device_change = checked

    @QtCore.Slot(bool)
    def _show_input_enable(self, checked: bool):
        self.config.show_input_enable = checked

    @QtCore.Slot(bool)
    def _start_on_f5(self, checked: bool):
        self.config.start_on_f5 = checked

    @QtCore.Slot(bool)
    def _start_minimized(self, checked: bool):
        """Stores start minimized preference.

        :param clicked whether or not the checkbox is ticked
        """
        self.config.start_minimized = checked

    @QtCore.Slot(bool)
    def _persist_clipboard(self, checked: bool):
        self.config.persist_clipboard = checked

    @QtCore.Slot(bool)
    def _persist_clipboard_enabled(self):
        return self.config.persist_clipboard

    @QtCore.Slot(bool)
    def _show_scancodes_cb(self, checked: bool):
        self.config.show_scancodes = checked

    @QtCore.Slot(bool)
    def _show_joystick_input_cb(self, checked: bool):
        self.config.show_input_axis = checked

    @QtCore.Slot(bool)
    def _device_label_visible_cb(self, checked: bool):
        self.config.device_label_visible = checked

    @QtCore.Slot(bool)
    def _disable_joystick_input_cb(self, checked: bool):
        self.config.input_viewer_disables_repeaters = checked

    @QtCore.Slot(bool)
    def _show_button_grid_cb(self, checked: bool):
        self.config.button_grid_visible = checked

    @QtCore.Slot(bool)
    def _split_joystick_repeater_cb(self, checked: bool):
        self.config.splitJoystickRepeater = checked
        # tell UI options changed
        el = gremlin.event_handler.EventListener()
        el.calibration_options_changed.emit()

    @QtCore.Slot(bool)
    def _show_joystick_repeater_tooltip_cb(self, checked: bool):
        self.config.showJoystickRepeaterTooltip = checked
        # tell UI options changed
        el = gremlin.event_handler.EventListener()
        el.calibration_options_changed.emit()

    @QtCore.Slot(bool)
    def _show_parent_mode_widget_cb(self, checked: bool):
        self.config.show_parent_mode = checked
        el = gremlin.event_handler.EventListener()
        el.mode_list_update.emit()  # request mode list update

    @QtCore.Slot(bool)
    def _allow_invalid_container_build(self, checked: bool):
        self.config.allow_invalid_container_build = checked

    @QtCore.Slot(bool)
    def _partial_plugin_save(self, checked: bool):
        self.config.partial_plugin_save = checked

    @QtCore.Slot()
    def _range_precision_changed(self):
        self.config.range_comparison_decimals = self.range_precision_widget.value()

    @QtCore.Slot(bool)
    def _enable_version_log_changed(self, checked: bool):
        self.config.enable_log_version = checked

    @QtCore.Slot(bool)
    def _verbose_cb(self, checked: bool):
        """stores verbose setting"""
        self.config.verbose = checked
        self._verbose_container_widget.setEnabled(checked)
        # for widget in self._verbose_mode_widgets.values():
        #     widget.setEnabled(checked)

    def _verbose_set_cb(self, widget, checked: bool):
        # is_checked = self._verbose_mode_widgets[mode].isChecked()
        mode = widget.data
        self.config.verbose_set_mode(mode, checked)

    @QtCore.Slot(bool)
    def _numlock_off(self, checked: bool):
        self.config.numlock_off = checked

    @QtCore.Slot(bool)
    def _midi_enabled(self, checked: bool):
        self.config.midi_enabled = checked
        self._reload_needed = True

    @QtCore.Slot(bool)
    def _osc_enabled(self, checked: bool):
        self.config.setOscEnabled(checked)
        self.osc_input_port.setEnabled(checked)
        self._reload_needed = True

    @QtCore.Slot(bool)
    def _streamdeck_enabled(self, checked: bool):
        self.config.streamdeck_enabled = checked
        self.streamdeck_bridge_port.setEnabled(checked)
        self._reload_needed = True
        try:
            from gremlin.ui import streamdeck_device as streamdeck_ui

            if checked:
                streamdeck_ui.ensure_bridge_started()
            else:
                streamdeck_ui.StreamDeckBridge().stop()
        except Exception as err:
            syslog.error(f"STREAMDECK: enable toggle error: {err}")

    @QtCore.Slot()
    def _streamdeck_bridge_port(self):
        self.config.streamdeck_bridge_port = self.streamdeck_bridge_port.value()
        try:
            from gremlin.ui import streamdeck_device as streamdeck_ui

            if self.config.streamdeck_enabled:
                streamdeck_ui.StreamDeckBridge().stop()
                streamdeck_ui.ensure_bridge_started()
        except Exception as err:
            syslog.error(f"STREAMDECK: port change error: {err}")

    @QtCore.Slot()
    def _streamdeck_install_plugin(self):
        """Copy the bundled Stream Deck plugin into the user's Elgato Plugins folder."""
        from gremlin.ui import streamdeck_device as streamdeck_ui

        hint = streamdeck_ui.streamdeck_plugins_dir_hint()
        dest = streamdeck_ui.default_streamdeck_plugins_dir()

        if dest is None:
            QtWidgets.QMessageBox.information(
                self,
                "Select Stream Deck Plugins folder",
                "Could not find the usual Elgato Stream Deck Plugins folder.\n\n"
                "Please select the Plugins folder. It is normally located at:\n\n"
                f"{hint}\n\n"
                "(AppData → Roaming → Elgato → StreamDeck → Plugins)",
            )
            start_dir = os.path.dirname(hint) if hint else ""
            chosen = QtWidgets.QFileDialog.getExistingDirectory(
                self,
                "Select Stream Deck Plugins folder",
                start_dir,
                QtWidgets.QFileDialog.Option.ShowDirsOnly,
            )
            if not chosen:
                return
            dest = chosen
            # If the user picked StreamDeck or Elgato, prefer / create Plugins under StreamDeck.
            base = os.path.basename(dest.rstrip("\\/")).lower()
            if base == "streamdeck":
                dest = os.path.join(dest, "Plugins")
            elif base == "elgato":
                dest = os.path.join(dest, "StreamDeck", "Plugins")

        confirm = QtWidgets.QMessageBox.question(
            self,
            "Install Stream Deck plugin",
            f"Quit Stream Deck software before installing, then relaunch it afterward.\n\nInstall the GEX plugin into:\n{dest}\n\nContinue?",
            QtWidgets.QMessageBox.StandardButton.Yes | QtWidgets.QMessageBox.StandardButton.No,
            QtWidgets.QMessageBox.StandardButton.Yes,
        )
        if confirm != QtWidgets.QMessageBox.StandardButton.Yes:
            return

        ok, message = streamdeck_ui.install_streamdeck_plugin(dest)
        if ok:
            QtWidgets.QMessageBox.information(self, "Stream Deck plugin", message)
        else:
            QtWidgets.QMessageBox.warning(self, "Stream Deck plugin", message)

    @QtCore.Slot()
    def _osc_input_port(self):
        self.config.osc_input_port = self.osc_input_port.value()
        """ tell components the OSC port changed """
        el = gremlin.event_handler.EventListener()
        el.osc_input_port_changed.emit()

    @QtCore.Slot()
    def _osc_output_port(self):
        self.config.osc_output_port = self.osc_output_port.value()
        el = gremlin.event_handler.EventListener()
        el.osc_input_port_changed.emit()

    @QtCore.Slot()
    def _osc_host_exit(self):
        widget = self.sender()
        ip = widget.text()
        if gremlin.util.validateIp(ip):
            self.config.osc_host = ip
            el = gremlin.event_handler.EventListener()
            el.osc_output_server_changed.emit()

    def is_admin(self):
        """check to see if the user is an administrator"""
        return gremlin.util.is_user_admin()

    def _schedule_login_task(self):
        """schedule the program to run as a login task via Task Scheduler"""
        if not self.is_admin():
            MessageBoxWarning(prompt="This requires GremlinEx to run in Administrator mode.")
            return False
        if not self._is_scheduled_task():
            path = os.path.abspath(sys.argv[0])
            # path = "C:\\JoystickGremlin-develop\\dist\\gremlinEx\\gremlinEx.exe"
            result = subprocess.run(
                [
                    "schtasks",
                    "/Create",
                    "/sc",
                    "ONLOGON",
                    "/tn",
                    REG_KEY,
                    "/tr",
                    f'"{path}"',
                ],
                check=False,
                creationflags=subprocess.CREATE_NO_WINDOW,
                capture_output=True,
                text=True,
            )

            if result.returncode != 0:
                syslog.error("AUTOSTART: Error:")
                syslog.error(result.stderr)
                return False
            if result.stdout:
                syslog.info(f"AUTOSTART: {result.stdout}")
            return True

    def _unschedule_login_task(self):
        """removes a scheduled taxk"""

        if not self.is_admin():
            MessageBoxWarning(prompt="This requires GremlinEx to run in Administrator mode.")
            return False

        if self._is_scheduled_task():
            result = subprocess.run(
                ["schtasks", "/Delete", "/TN", REG_KEY, "/F"],
                check=False,
                creationflags=subprocess.CREATE_NO_WINDOW,
                capture_output=True,
                text=True,
            )
            if result.returncode != 0:
                syslog.error("AUTOSTART: Error:")
                syslog.error(result.stderr)
                return False
            if result.stdout:
                syslog.info(f"AUTOSTART: {result.stdout}")
            return True

    def _is_scheduled_task(self) -> bool:
        """true if the task is scheduled"""

        result = subprocess.run(
            ["schtasks", "/Query", "/TN", REG_KEY],
            check=False,
            creationflags=subprocess.CREATE_NO_WINDOW,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        return result.returncode == 0

    @QtCore.Slot(bool)
    def _start_windows(self, checked: bool):
        """Set registry entry to launch Joystick Gremlin on login.
        Hive location: Computer\\HKEY_CURRENT_USER\\Software\\Microsoft\\Windows\\CurrentVersion\\Run
        :param clicked True if launch should happen on login, False otherwise
        """
        is_error = False
        if checked:
            is_error = not self._schedule_login_task()

        else:
            is_error = not self._unschedule_login_task()

        if is_error:
            # undo box change
            with QtCore.QSignalBlocker(self.start_with_windows):
                self.start_with_windows.setChecked(self._is_scheduled_task())

        self.activateWindow()

    def _start_windows_enabled(self):
        """Returns whether or not Gremlin should launch on login.

        :return True if Gremlin launches on login, False otherwise
        """
        return self._is_scheduled_task()

        # key_handle = winreg.OpenKey(
        #         winreg.HKEY_CURRENT_USER,
        #         "Software\\Microsoft\\Windows\\CurrentVersion\\Run"
        #     )
        # key_info = winreg.QueryInfoKey(key_handle)

        # for i in range(key_info[1]):
        #     value_info = winreg.EnumValue(key_handle, i)
        #     if value_info[0] == REG_KEY:
        #         return True
        # return False

    def _vigem_device_count_changed(self):
        self.config.vigem_device_count = self.gamepad_device_count_widget.value()
        self._reload_needed = True  # this change requires a profile reload due to device changes

    @QtCore.Slot(bool)
    def _highlight_autoswitch(self, clicked):
        """Stores preference for input highlighting"""
        self.config.highlight_autoswitch = clicked
        el = gremlin.event_handler.EventListener()
        el.toggle_highlight.emit(clicked, None, None)

    @QtCore.Slot(bool)
    def _highlight_hotkey_autoswitch(self, clicked):
        """Stores preference for input highlighting"""
        self.config.highlight_hotkey_autoswitch = clicked

    @QtCore.Slot(bool)
    def _highlight_input_axis(self, clicked):
        """Stores preference for input highlighting.

        :param clicked whether or not the checkbox is ticked
        """
        self.config.highlight_input_axis = clicked
        el = gremlin.event_handler.EventListener()
        el.toggle_highlight.emit(None, clicked, None)

    @QtCore.Slot(bool)
    def _highlight_input_buttons(self, clicked):
        """Stores preference for input highlighting (buttons).

        :param clicked whether or not the checkbox is ticked
        """
        self.config.highlight_input_buttons = clicked
        self._update_highlight_options()
        el = gremlin.event_handler.EventListener()
        el.toggle_highlight.emit(None, None, clicked)

    @QtCore.Slot(bool)
    def _highlight_hat_center(self, checked: bool):
        self.config.highlight_hat_center = checked

    @QtCore.Slot(bool)
    def _highlight_enabled(self, clicked):
        """Stores preference for device highlighting.

        :param clicked whether or not the checkbox is ticked
        """
        self.config.highlight_enabled = clicked
        self.config.save()

    def _select_profile(self):
        """Displays a file selection dialog for a profile.

        If a valid file is selected the mapping from executable to
        profile is updated.
        """
        fname, _ = QtWidgets.QFileDialog.getOpenFileName(
            None,
            "Path to executable",
            gremlin.shared_state.data_path,
            "Profile (*.xml)",
        )
        if fname != "":
            self.profile_field.setText(fname)
            self.config.set_profile(self.executable_selection.currentText(), self.profile_field.text())

            self.queue_refresh.emit()

    def _show_executable(self, exec_path):
        """Displays the profile associated with the given executable.

        :param exec_path path to the executable to shop
        """
        self.profile_field.setText(self.config.get_profile(exec_path))

    @QtCore.Slot(bool)
    def _show_mode_change_message(self, clicked):
        """Stores the user's preference for mode change notifications.

        :param clicked whether or not the checkbox is ticked"""
        self.config.mode_change_message = clicked
        self.config.save()

    def _update_profile(self):
        """Updates the profile associated with the current executable."""
        self.config.set_profile(self.executable_selection.currentText(), self.profile_field.text())
        self._profile_mapper.validate()

    def _init_action_dropdown(self):
        """Initializes the action selection dropdown menu."""
        plugins = gremlin.plugin_manager.ActionPlugins()

        for act in sorted(plugins.repository.values(), key=lambda x: x.name):
            if not plugins.is_action_available(act):
                continue
            self.default_action_dropdown.addItem(act.name)
        self.default_action_dropdown.setCurrentText(self.config.default_action)
        self.default_action_dropdown.currentTextChanged.connect(self._update_default_action)

    def _update_default_action(self, value):
        """Updates the config with the newly selected action name.

        :param value the name of the newly selected action
        """
        self.config.default_action = value
        self.config.save()

    @QtCore.Slot(bool)
    def _enable_remote_control(self, clicked):
        """updates remote control flag"""
        self._cancel_remote_connection_test()
        self.config.enable_remote_control = clicked
        self._sync_remote_role_controls()

    @QtCore.Slot(str)
    def _client_name_changed_cb(self, text):
        """Updates the client name in the configuration.

        :param text the new client name"""
        self.config.client_name = text
        self.config.save()

    @QtCore.Slot(bool)
    def _enable_remote_video(self, clicked):
        self.config.remote_video_enabled = bool(clicked)
        self.config.save()
        self._sync_remote_video_controls()
        try:
            from gremlin.remote_video import sync_publisher_with_runtime

            sync_publisher_with_runtime()
        except Exception:
            pass
        try:
            import gremlin.remote

            gremlin.remote.remote_client.requestIdentify()
        except Exception:
            pass

    def _sync_remote_video_controls(self):
        enabled = bool(self.config.enable_remote_control)
        group = getattr(self, "_remote_video_group", None)
        if group is not None:
            group.setEnabled(enabled)
        video_on = enabled and bool(self.config.remote_video_enabled)
        is_window = self.config.remote_video_source == "window"
        for name in (
            "remote_video_source_widget",
            "remote_video_monitor_widget",
            "remote_video_window_widget",
            "remote_video_max_width_widget",
            "remote_video_fps_widget",
            "remote_video_quality_widget",
            "remote_video_encoder_widget",
            "remote_video_port_widget",
        ):
            widget = getattr(self, name, None)
            if widget is not None:
                widget.setEnabled(video_on)
        mon = getattr(self, "remote_video_monitor_widget", None)
        win = getattr(self, "remote_video_window_widget", None)
        if mon is not None:
            mon.setEnabled(video_on and not is_window)
        if win is not None:
            win.setEnabled(video_on and is_window)

    def _refresh_remote_video_monitors(self):
        from gremlin.remote_video import list_monitors

        widget = getattr(self, "remote_video_monitor_widget", None)
        if widget is None:
            return
        current = self.config.remote_video_monitor_index
        with QtCore.QSignalBlocker(widget):
            widget.clear()
            for index, label in list_monitors():
                widget.addItem(label, index)
            idx = widget.findData(current)
            widget.setCurrentIndex(max(idx, 0))

    def _refresh_remote_video_windows(self):
        from gremlin.remote_video import list_top_windows

        widget = getattr(self, "remote_video_window_widget", None)
        if widget is None:
            return
        current = widget.currentText() if widget.isEditable() else (self.config.remote_video_window_title or "")
        with QtCore.QSignalBlocker(widget):
            widget.clear()
            for _hwnd, title in list_top_windows():
                widget.addItem(title)
            if current:
                widget.setCurrentText(current)

    @QtCore.Slot(int)
    def _remote_video_source_changed(self, _index: int):
        key = self.remote_video_source_widget.currentData()
        self.config.remote_video_source = key
        self.config.save()
        self._sync_remote_video_controls()

    @QtCore.Slot(int)
    def _remote_video_monitor_changed(self, _index: int):
        data = self.remote_video_monitor_widget.currentData()
        if data is not None:
            self.config.remote_video_monitor_index = int(data)
            self.config.save()

    @QtCore.Slot(str)
    def _remote_video_window_changed(self, text: str):
        self.config.remote_video_window_title = text
        self.config.save()

    def _remote_video_max_width_changed(self, value: int):
        self.config.remote_video_max_width = value
        self.config.save()

    def _remote_video_fps_changed(self, value: int):
        self.config.remote_video_fps = value
        self.config.save()

    def _remote_video_quality_changed(self, value: int):
        self.config.remote_video_quality = value
        self.config.save()

    @QtCore.Slot(int)
    def _remote_video_encoder_changed(self, _index: int):
        self.config.remote_video_encoder = self.remote_video_encoder_widget.currentData()
        self.config.save()

    def _remote_video_port_changed(self, value: int):
        self.config.remote_video_port = value
        self.config.save()
        try:
            from gremlin.remote_video import sync_publisher_with_runtime

            sync_publisher_with_runtime()
        except Exception:
            pass

    @QtCore.Slot(bool)
    def _enable_remote_broadcast(self, clicked):
        """updates remote broadcast flag"""
        self._cancel_remote_connection_test()
        self.config.enable_remote_broadcast = clicked
        self._sync_remote_role_controls()

    def _sync_remote_role_controls(self):
        with QtCore.QSignalBlocker(self.enable_remote_control_widget), QtCore.QSignalBlocker(self.enable_remote_broadcast_widget):
            self.enable_remote_control_widget.setChecked(self.config.enable_remote_control)
            self.enable_remote_broadcast_widget.setChecked(self.config.enable_remote_broadcast)
        self._sync_remote_video_controls()
        self._update_remote_test_controls()

    @QtCore.Slot(bool)
    def _enable_broadcast_speech(self, clicked):
        self.config.enable_broadcast_speech = clicked
        self.config.save()

    @QtCore.Slot(int)
    def _handle_remote_server_port_changed(self, value: int):
        """updates the remote control server port"""
        if self.config.server_port != value:
            self._cancel_remote_connection_test()
            self.config.server_port = value

    @QtCore.Slot()
    def _handle_test_remote_connection(self):
        from gremlin.remote import RemoteBroadcastTest, RemoteConnectionTest

        self._remote_test_clients.clear()
        self._remote_test_clients.hide()
        self._remote_test_status.show()
        port = self.remote_control_port_widget.value()
        if port is None or not 4096 <= port <= 65535:
            self._remote_test_status.setText("Enter a Broadcast Port from 4096 to 65535.")
            self.remote_control_port_widget.setFocus()
            return

        if self.config.enable_remote_broadcast:
            self._handle_remote_server_port_changed(port)
            self._remote_test_status.setText(f"Pinging remote clients over UDP multicast on port {port}…")
            test = RemoteBroadcastTest(port, parent=self)
            test.finished.connect(self._remote_broadcast_test_finished)
        else:
            address = QtNetwork.QHostAddress(self._remote_test_host.text().strip())
            if (
                address.protocol() != QtNetwork.QAbstractSocket.NetworkLayerProtocol.IPv4Protocol
                or address.toIPv4Address() in (0, 0xFFFFFFFF)
                or address.isMulticast()
            ):
                self._remote_test_status.setText("Enter the IPv4 address of the GEX server.")
                self._remote_test_host.setFocus()
                return
            self._remote_test_status.setText(f"Testing GEX at {address.toString()}:{port}…")
            test = RemoteConnectionTest(address, port, True, parent=self)
            test.finished.connect(self._remote_test_finished)

        self._remote_test_button.setEnabled(False)
        self._remote_connection_test = test
        test.start()

    def _update_remote_test_controls(self):
        broadcasting = self.config.enable_remote_broadcast
        self._update_broadcast_server_controls()
        self._remote_test_button.setText("Check Broadcast" if broadcasting else "Test Connection")
        self._remote_test_host_container.setVisible(not broadcasting)
        self._master_server_container.setVisible(broadcasting)
        self._remote_test_status.hide()
        self._remote_test_clients.clear()
        self._remote_test_clients.hide()

    @QtCore.Slot(str)
    def _remote_test_finished(self, result):
        self._cancel_remote_connection_test()
        self._remote_test_status.setText(result)
        self._remote_test_status.show()

    @QtCore.Slot(str, list)
    def _remote_broadcast_test_finished(self, result, clients):
        self._remote_test_finished(result)
        if clients:
            self._remote_test_clients.addItems([f"{name} ({address})" if name else address for name, address in clients])
            self._remote_test_clients.show()

    @QtCore.Slot()
    def _cancel_remote_connection_test(self):
        test = self._remote_connection_test
        if test is not None:
            self._remote_connection_test = None
            test.cancel()
            test.deleteLater()
            self._remote_test_button.setEnabled(True)
            self._remote_test_status.hide()

    @QtCore.Slot()
    def _remote_control_server_ip_changed(self):
        try:
            host = str(ipaddress.IPv4Address(self.remote_control_server_widget.text().strip()))
        except ipaddress.AddressValueError:
            return
        if self.config.broadcast_host_ip != host:
            self._cancel_remote_connection_test()
            self.config.broadcast_host_ip = host

    @QtCore.Slot()
    def _handle_master_changed(self, checked):
        self.config.master = checked

    @QtCore.Slot(bool)
    def _remote_control_all_ip_changed(self, checked: bool):
        self._cancel_remote_connection_test()
        self.config.broadcast_bind_all_ips = checked
        self._update_broadcast_server_controls()

    def _update_broadcast_server_controls(self):
        broadcasting = self.config.enable_remote_broadcast
        enabled = not broadcasting or not self.config.broadcast_bind_all_ips
        tooltip = "Select a local IPv4 interface for broadcasting." if broadcasting else "Select the GremlinEx broadcast server's IPv4 address."
        self.remote_control_select_ip_widget.setEnabled(enabled)
        self.remote_control_server_widget.setEnabled(enabled)
        self.remote_control_select_ip_widget.setToolTip(tooltip)
        self.remote_control_server_widget.setToolTip(tooltip)

    @QtCore.Slot(float)
    def _macro_axis_polling_rate(self, value):
        """Updates the config with the newly set polling rate.

        :param value the new polling rate
        """
        self.config.macro_axis_polling_rate = value
        self.config.save()

    @QtCore.Slot(bool)
    def _filter_axis_event_update(self, checked: bool):
        self.config.filter_axis_events = checked

    @QtCore.Slot(bool)
    def _tts_changed(self, checked: bool):
        self.config.tts_enabled = checked
        el = gremlin.event_handler.EventListener()
        el.tts_change.emit(checked)

    @QtCore.Slot(bool)
    def _tts_mode_switch_changed(self, checked: bool):
        self.config.tts_mode_switch_enabled = checked

    @QtCore.Slot(float)
    def _filter_axis_threshold_update(self, value: float):
        self.config.filter_axis_threshold = value

    @QtCore.Slot(float)
    def _macro_axis_minimum_change_value(self, value):
        """Updates the config with the newly set minimum change value.

        :param value the new minimum change value
        """
        self.config.macro_axis_minimum_change_rate = value

    def _create_hg_cb(self, *params):
        return lambda x: self._update_hg_device(x, *params)

    def _update_hg_device(self, state, device):
        hg = gremlin.hid_guardian.HidGuardian()
        if state == QtCore.Qt.Checked.value:
            hg.add_device(device.vendor_id, device.product_id)
        else:
            hg.remove_device(device.vendor_id, device.product_id)

    def _sort_profile_cb(self):
        """sorts entries by profile"""
        self._profile_mapper.sort_profile()
        self._populate_map()

    def _sort_process_cb(self):
        """sorts entries by process"""
        self._profile_mapper.sort_process()
        self._populate_map()

    def _add_profile_map_cb(self):
        """adds a new profile mapping"""
        item = gremlin.base_profile.ProfileMapItem()
        self._profile_mapper.register(item)
        self._populate_map()

    def _save_map_cb(self):
        """saves the current mappings and options"""

        _syslog = logging.getLogger("system")

        # reflect any changes to the grid button
        eh = gremlin.event_handler.VjoyRemapEventHandler()
        eh.grid_visible_changed.emit(self.config.button_grid_visible)
        for item in self._profile_mapper.items():
            item.save()

        self._profile_mapper.save_profile_map()

    def _populate_map(self):
        gremlin.util.InvokeUiMethod(self._populate_map_ui)

    def _populate_map_ui(self):
        """populates the map of executables to profiles"""

        # figure out the size of the header part of the control so things line up
        lbl = QtWidgets.QLabel("w")
        char_width = lbl.fontMetrics().averageCharWidth()
        headers = ["Process:", "Profile:"]
        width = 0
        for header in headers:
            width = max(width, char_width * (len(header)))

        for widget in self._profile_map_exe_widgets.values():
            if widget:
                gremlin.util.delete_widget(widget)
        for widget in self._profile_map_xml_widgets.values():
            if widget:
                gremlin.util.delete_widget(widget)

        self._profile_map_exe_widgets = {}
        self._profile_map_xml_widgets = {}
        self._profile_map_mode_widgets = {}

        # clear the widgets
        clear_layout(self.map_layout)

        if not self._profile_mapper:
            missing = QtWidgets.QLabel("No mappings found.")
            missing.setAlignment(QtCore.Qt.AlignmentFlag.AlignTop)
            self.map_layout.addWidget(missing, 0, 0)
            return

        item: gremlin.base_profile.ProfileMapItem
        self._profile_mapper.validate()
        for index, item in enumerate(self._profile_mapper.items()):
            exe_widget = None
            xml_widget = None

            pd = item._get_profile_data()

            mode_enabled = bool(pd.mode_list)

            if item:
                # add a new item if it exists and either one of the profile/process entries are refined

                row = 0

                container_widget = QtWidgets.QWidget()
                container_layout = QtWidgets.QGridLayout()
                container_layout.setColumnStretch(0, 2)
                container_layout.setColumnStretch(1, 2)
                container_layout.setContentsMargins(0, 0, 0, 0)
                container_widget.setLayout(container_layout)

                exe_widget = QPathLineItem("Process:", item.process, item)
                exe_widget.pathChanged.connect(self._process_changed_cb)
                exe_widget.open.connect(self._process_open_cb)
                container_layout.addWidget(exe_widget, row, 0, 1, 2)
                row += 1

                xml_widget = QPathLineItem("Profile:", item.profile, item)
                xml_widget.pathChanged.connect(self._profile_changed_cb)
                xml_widget.open.connect(self._profile_open_cb)
                container_layout.addWidget(xml_widget, row, 0, 1, 2)
                row += 1

                restore_widget = QDataCheckbox("Restore last mode on start", item)
                restore_widget.setChecked(item.restore_last_mode_on_auto_activate)
                restore_widget.clicked.connect(self._restore_profile_last_mode_on_change)
                restore_widget.setToolTip("When set, restores the last used mode if the profile has been automatically loaded on process change")

                mode_widget = QDataComboBox(item)

                mode_widget.addItems(pd.mode_list)
                if mode_enabled:
                    if pd.default_mode:
                        mode_widget.setCurrentText(pd.default_mode)
                        item.default_mode = pd.default_mode
                    else:
                        item.default_mode = pd.mode_list[0]  # first item
                    mode_widget.setEnabled(True)
                else:
                    mode_widget.setEnabled(False)

                mode_widget.currentIndexChanged.connect(self._default_mode_changed)
                mode_widget.setToolTip("Default startup mode for this profile")

                widgets = ["Default start mode:", mode_widget, restore_widget]
                options_line = getHContainer(widgets, widget_only=True)

                container_layout.addWidget(options_line, row, 0, 1, -1)
                row += 1

                clear_button = QDataPushButton()
                clear_button.setIcon(load_icon("mdi.delete"))
                clear_button.setMaximumWidth(20)
                clear_button.data = item
                clear_button.clicked.connect(self._mapping_delete_cb)
                clear_button.setToolTip("Removes this entry")
                container_layout.addWidget(clear_button, 0, 3)

                duplicate_button = QDataPushButton()
                duplicate_button.setIcon(load_icon("mdi.content-duplicate"))
                duplicate_button.setMaximumWidth(20)
                duplicate_button.data = item
                duplicate_button.clicked.connect(self._mapping_duplicate_cb)
                duplicate_button.setToolTip("Duplicates this entry")
                container_layout.addWidget(duplicate_button, 1, 3)

                if not item.valid:
                    warning_color = Color().warningColor()
                    warning_widget = QIconLabel(
                        "ph.shield-warning-fill",
                        text=item.warning,
                        use_qta=True,
                        icon_color=QtGui.QColor(warning_color),
                    )
                    container_layout.addWidget(warning_widget, row, 0, 1, -1)
                    row += 1

                container_layout.addWidget(QHorizontalLine(), row, 0, 1, -1)

                item.index = index
                self.map_layout.addWidget(container_widget, index, 0)

                exe_widget.header_width = width
                xml_widget.header_width = width

            self._profile_map_exe_widgets[index] = exe_widget
            self._profile_map_xml_widgets[index] = xml_widget
            self._profile_map_mode_widgets[index] = mode_widget

    def _default_mode_changed(self):
        widget = self.sender()
        item: gremlin.base_profile.ProfileMapItem = widget.data
        item.default_mode = widget.currentText()

    def _restore_profile_last_mode_on_change(self, checked: bool):
        widget = self.sender()
        item: gremlin.base_profile.ProfileMapItem = widget.data
        item.restore_last_mode_on_auto_activate = checked

    def _force_numlock_cb(self, checked: bool):
        widget = self.sender()
        item: gremlin.base_profile.ProfileMapItem = widget.data
        item.numlock_force = checked

    def _process_open_cb(self, widget):
        """opens the process executable"""
        fname = widget.data.process
        self.executable_dialog = ProcessWindow(fname)
        self.executable_dialog.setWindowModality(QtCore.Qt.ApplicationModal)
        self.executable_dialog.data = widget
        self.executable_dialog.process_selected.connect(self._select_executable)
        self.executable_dialog.show()

    def _profile_open_cb(self, widget):
        """opens the profile list"""
        item = widget.data
        fname, _ = QtWidgets.QFileDialog.getOpenFileName(None, "Select Profile", gremlin.shared_state.data_path, "XML files (*.xml)")
        if fname:
            item.profile = fname
            with QtCore.QSignalBlocker(widget):
                widget.setText(fname)
            self._populate_map()

    def _select_executable(self, widget, fname):
        gremlin.util.InvokeUiMethod(self._select_executable_ui, widget, fname)  # run on UI thread if needed

    def _select_executable_ui(self, widget, fname):
        """Adds the provided executable to the list of configurations.

        :param fname the executable for which to add a mapping
        """
        # w = widget.data
        item = widget.data
        item.process = fname
        with QtCore.QSignalBlocker(widget):
            widget.setText(fname)
        self.queue_refresh.emit()

    def _mapping_delete_cb(self):
        import gremlin.util

        widget = self.sender()
        item = widget.data
        message_box = QtWidgets.QMessageBox()
        message_box.setText("Delete confirmation")
        message_box.setInformativeText("This will delete this profile association.\nAre you sure?")
        pixmap = Icons.to_pixmap(Icons.warningIcon())
        # pixmap = load_pixmap("warning.svg")
        # pixmap = pixmap.scaled(32, 32, QtCore.Qt.KeepAspectRatio)
        message_box.setIconPixmap(pixmap)
        message_box.setStandardButtons(QtWidgets.QMessageBox.StandardButton.Ok | QtWidgets.QMessageBox.StandardButton.Cancel)
        message_box.setDefaultButton(QtWidgets.QMessageBox.StandardButton.Ok)
        gremlin.util.centerDialog(message_box)
        result = message_box.exec()
        if result == QtWidgets.QMessageBox.StandardButton.Ok:
            self._delete_confirmed_cb(item)

    def _delete_confirmed_cb(self, item):
        self._profile_mapper.remove(item)
        self._populate_map()

    def _mapping_duplicate_cb(self):
        """duplicates the current entry"""
        widget = self.sender()
        item = widget.data
        duplicate_item = gremlin.base_profile.ProfileMapItem(item.profile, item.process)
        self._profile_mapper.register(duplicate_item)
        self.queue_refresh.emit()

    def _process_changed_cb(self, widget, text):
        """called when the process path changes"""
        item = widget.data
        item.process = text if widget.valid else None
        self.queue_refresh.emit()

    def _profile_changed_cb(self, widget, text):
        """called when the profile"""
        item = widget.data
        item.profile = text if widget.valid else None
        self.queue_refresh.emit()

    def get_profile_item(self, profile_path, executable_path):
        widget = QtWidgets.QWidget()
        layout = QtWidgets.QHBoxLayout()
        widget.setLayout(layout)

        profile_widget = QtWidgets.QLineEdit()
        layout.addWidget(profile_widget)

        exe_widget = QtWidgets.QLineEdit()
        layout.addWidget(exe_widget)


class ProcessWindow(BaseDialogUi):
    """Displays active processes in a window for the user to select."""

    # Signal emitted when the user selects a process
    process_selected = Signal(object, str)  # (widget, filename)

    def __init__(self, text=None, data=None, parent=None):
        """Creates a new instance.

        :param text: the process exe to select by default (if one is provided, and the item is not in the list, the file open will executed at that folder location)
        :param parent the parent of the widget
        """
        super().__init__(self.__class__.__name__, parent=parent)

        self.setWindowTitle("Process List")
        self.setMinimumWidth(400)
        self.setMinimumHeight(600)

        self.data = data

        self.main_layout = QtWidgets.QVBoxLayout(self)
        self.list_model = QtCore.QStringListModel()

        process_list = gremlin.process.list_current_processes()
        self.list_model.setStringList(process_list)

        self.filter_widget = QtWidgets.QLineEdit()
        self.filter_widget.textChanged.connect(self._filter_changed)
        self.filter_widget.setToolTip("Process filter")
        self.main_layout.addWidget(self.filter_widget)

        self.proxy_model = QtCore.QSortFilterProxyModel()
        self.proxy_model.setFilterCaseSensitivity(QtCore.Qt.CaseSensitivity.CaseInsensitive)
        self.proxy_model.setSourceModel(self.list_model)

        self.list_view = QtWidgets.QListView()
        self.list_view.setModel(self.proxy_model)
        self.list_view.setEditTriggers(QtWidgets.QAbstractItemView.NoEditTriggers)
        self.list_view.doubleClicked.connect(self._select)
        self._current_selection_qindex = None
        self.list_view.clicked.connect(self._selection_changed)

        self.button_bar_widget = QtWidgets.QWidget()
        self.button_bar_layout = QtWidgets.QHBoxLayout()
        self.button_bar_widget.setLayout(self.button_bar_layout)

        self.refresh_button = QDataPushButton("Refresh", icon=load_icon("ei.refresh", qta_color=Color().activeColor()), callback=self._refresh)

        self.main_layout.addWidget(self.list_view)

        self.select_button = QDataPushButton("Select", callback=self._select)
        self.main_layout.addWidget(self.select_button)

        self.browse_button = QDataPushButton("Browse...", clicked=lambda: self._browse())

        self.cancel_button = QDataPushButton("Cancel", callback=self._cancel)

        buttons = [self.refresh_button, self.select_button, self.browse_button, self.cancel_button]
        self.button_bar_layout.addWidget(getHContainer(buttons, auto_size=True, widget_only=True))

        self.main_layout.addWidget(self.button_bar_widget)

        # optional data item to track for this item
        self._data = None

        if text and os.path.isfile(text):
            if text not in process_list:
                # selected item is not in the running process list
                self._browse(text)

            else:
                # select the item in the list
                index = process_list.index(text)
                model_index = self.list_model.index(index)  # process_list.index(text)
                with QtCore.QSignalBlocker(self.list_view):
                    self.list_view.setCurrentIndex(model_index)
                    self._current_selection_qindex = model_index

    def _refresh(self):
        self.list_model.setStringList(gremlin.process.list_current_processes())

    def _cancel(self):
        """cancel clicked"""
        self.close()

    @QtCore.Slot()
    def _filter_changed(self):
        """text changed"""
        self.proxy_model.setFilterFixedString(self.filter_widget.text())

    @QtCore.Slot(int)
    def _selection_changed(self, index):
        self._current_selection_qindex = index

    def _select(self):
        """Emits the process_signal when the select button is pressed."""

        path = self.list_view.currentIndex().data()
        if path:
            self.process_selected.emit(self.data, path)
            self.close()

    def _browse(self, text=None):
        if not text and self._current_selection_qindex is not None:
            try:
                text = self.list_model.itemData(self._current_selection_qindex)[0]
            except Exception:
                pass

        if text and os.path.isfile(text):
            dir = os.path.dirname(text)
        else:
            dir = "C:\\"
        fname, _ = QtWidgets.QFileDialog.getOpenFileName(None, "Path to executable", dir, "EXE Files (*.exe);")
        if fname != "":
            self.process_selected.emit(self.data, fname)
            self.close()


# class LogWindowUi(BaseDialogUi):
#     """Window displaying log file content."""

#     def __init__(self, parent=None):
#         """Creates a new instance.

#         :param parent the parent of this widget
#         """
#         super().__init__(self.__class__.__name__, parent=parent)

#         self.setWindowTitle("Log Viewer")
#         self.setMinimumWidth(600)

#         self.main_layout = QtWidgets.QVBoxLayout(self)
#         self.tab_container = QtWidgets.QTabWidget()
#         self.main_layout.addWidget(self.tab_container)

#         info_widget = QWarningWidget(
#             "Legacy feature:\nThis log viewer can become extremely slow and resource intensive with large log files.\nPlease use an external log viewer where possible like LogExpert."
#         )
#         self.main_layout.addWidget(info_widget)

#         self._ui_elements = {}
#         log_path = gremlin.shared_state.system_log
#         self._create_log_display_ui(log_path, "System")
#         user_path = gremlin.shared_state.user_log
#         self._create_log_display_ui(user_path, "User")
#         self.watcher = gremlin.util.FileWatcher([log_path, user_path])
#         self.watcher.file_changed.connect(self._reload)

#     def closeEvent(self, event):
#         """Handles closing of the window.

#         :param event the closing event
#         """
#         self.watcher.stop()
#         return super().closeEvent(event)

#     def _create_log_display_ui(self, fname, title):
#         """Creates a new tab displaying log file contents.

#         :param fname path to the file whose content to display
#         :param title the title of the tab
#         """
#         gremlin.util.assert_ui_thread()
#         page = QtWidgets.QWidget()
#         layout = QtWidgets.QVBoxLayout(page)
#         log_display = QtWidgets.QTextEdit()
#         log_display.setText(open(fname).read())
#         button = QDataPushButton("Clear log", tooltip="Clears the log", callback=lambda f=fname: self._clear_log(f))

#         layout.addWidget(log_display)
#         layout.addWidget(button)

#         self._ui_elements[fname] = {
#             "page": page,
#             "layout": layout,
#             "button": button,
#             "log_display": log_display,
#         }

#         self.tab_container.addTab(self._ui_elements[fname]["page"], title)

#     def _clear_log(self, fname):
#         """Clears the specified log file.

#         :param fname path to the file to clear
#         """
#         open(fname, "w").close()

#     def _reload(self, fname):
#         gremlin.util.InvokeUiMethod(self._reload_ui, fname)

#     def _reload_ui(self, fname):
#         """Reloads the content of tab displaying the given file.

#         :param fname name of the file whose content to update
#         """
#         widget = self._ui_elements[fname]["log_display"]
#         widget.setText(open(fname).read())
#         widget.verticalScrollBar().setValue(widget.verticalScrollBar().maximum())


class AboutUi(BaseDialogUi):
    """Widget which displays information about the application."""

    def __init__(self, parent=None):
        """Creates a new about widget.

        This creates a simple widget which shows version information
        and various software licenses.

        :param parent parent of this widget
        """
        super().__init__(self.__class__.__name__, parent=parent)
        self.ui = ui_about.Ui_About()
        self.ui.setupUi(self)

        with open(gremlin.util.resource_path("about/joystick_gremlin.html")) as license_file:
            self.ui.jg_license.setHtml(license_file.read())

        license_list = [
            "about/third_party_licenses.html",
            "about/modernuiicons.html",
            "about/pyqt.html",
            "about/pywin32.html",
            "about/qt5.html",
            "about/reportlab.html",
            "about/vjoy.html",
        ]
        third_party_licenses = ""
        for fname in license_list:
            with open(gremlin.util.resource_path(fname)) as license_file:
                third_party_licenses += license_file.read()
            third_party_licenses += "<hr>"
        self.ui.third_party_licenses.setHtml(third_party_licenses)


class ModeManagerAddUI(BaseDialogUi):
    """presents an add dialog box for a new mode"""

    def __init__(self, profile, parent=None):
        super().__init__(self.__class__.__name__, parent=parent)
        self._profile: gremlin.base_profile.Profile = profile
        self.setWindowTitle("Mode Manager - Add Profile Mode")
        self.main_layout = QtWidgets.QVBoxLayout(self)

        self._edit_widget = QLineEdit()
        self._edit_widget.setToolTip("Name of the new mode (should be unique)")

        grid_widgets = []

        widgets = []
        widget = getGridContainer(["New mode:", self._edit_widget], widget_only=True)
        grid_widgets.append(widget)

        self._parent_widget = QDataComboBox(tooltip="Select the parent mode of the new mode.\nLeave blank if the new mode is a top level mode.")

        widget = getGridContainer(["Parent mode:", self._parent_widget], widget_only=True)
        grid_widgets.append(widget)

        widget = getVContainer(grid_widgets, widget_only=True)

        self.main_layout.addWidget(widget)

        mode_list: list = self._profile.get_modes()
        self._parent_widget.addItem("")
        for name in sorted(mode_list):
            self._parent_widget.addItem(name)

        self.main_layout.addWidget(widget)

        cancel_button_widget = QDataPushButton("Cancel", callback=self._cancel_cb)
        ok_button_widget = QDataPushButton("Ok", callback=self._close_cb)

        widget = getHContainer([ok_button_widget, cancel_button_widget], left_stretch=True, widget_only=True, auto_size=True)
        button_container_widget = widget

        self.main_layout.addWidget(button_container_widget)

        synchronize_grids(widgets)
        self.setModal(True)

    @property
    def added_mode(self) -> str:
        return self._edit_widget.text()

    @property
    def added_parent(self) -> str:
        name = self._parent_widget.currentText()
        if name:
            return name
        return None

    @QtCore.Slot()
    def _close_cb(self):
        # validate the mode name
        self.accept()
        self.close()

    @QtCore.Slot()
    def _cancel_cb(self):
        self.reject()
        self.close()

    def closeEvent(self, event):
        name = self._edit_widget.text()
        parent_name = self._parent_widget.currentText()

        if self._profile.add_mode(name, parent_name):
            self.accept()
            return super().closeEvent(event)
        return False  # don't close


class ModeManagerDialog(BaseDialogUi):
    """Enables the creation of modes and configuring their inheritance."""

    def __init__(self, profile, mode=None, parent=None):
        """Creates a new instance.

        :param profile: the profile to modify
        :param mode: the startup mode to select (optional)
        :param parent the parent of this widget
        """
        super().__init__(self.__class__.__name__, parent=parent)
        self._profile: gremlin.base_profile.Profile = profile
        self.setWindowTitle("Mode Manager")

        self.mode_dropdowns = {}
        self.mode_rename = {}
        self.mode_delete = {}
        self.mode_callbacks = {}
        self.is_modified = False  # true if the modes were modified
        self.selected_mode = mode

        self._create_ui()

        # Disable keyboard event handler
        el = gremlin.event_handler.EventListener()
        el.keyboard_hook.stop()

    def closeEvent(self, event):
        """Emits the closed event when this widget is being closed.

        :param event the close event details
        """
        # Re-enable keyboard event handler
        el = gremlin.event_handler.EventListener()
        if self.selected_mode:
            el.edit_mode_changed.emit(self.selected_mode)

        el.keyboard_hook.start()
        el.profile_modes_changed.emit()  # tell the UI the profile mode options have changed

        return super().closeEvent(event)

    def _create_ui(self):
        """Creates the required UII elements."""
        self.main_layout = QtWidgets.QVBoxLayout(self)

        self.scroll_area = QtWidgets.QScrollArea()
        self.scroll_widget = QtWidgets.QWidget()
        self.scroll_layout = QtWidgets.QVBoxLayout()

        # Configure the widget holding the layout with all the buttons
        self.scroll_widget.setLayout(self.scroll_layout)
        self.scroll_widget.setSizePolicy(QtWidgets.QSizePolicy.Expanding, QtWidgets.QSizePolicy.Expanding)
        self.scroll_area.setVerticalScrollBarPolicy(QtCore.Qt.ScrollBarAsNeeded)
        self.scroll_area.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarAsNeeded)

        # Configure the scroll area
        self.scroll_area.setMinimumWidth(300)
        self.scroll_area.setWidgetResizable(True)
        self.scroll_area.setWidget(self.scroll_widget)

        self.mode_widget = QtWidgets.QWidget()
        self.mode_layout = QtWidgets.QGridLayout()
        self.mode_widget.setLayout(self.mode_layout)

        self.scroll_layout.addWidget(self.mode_widget)
        self.scroll_layout.addStretch()

        self.add_button = QDataPushButton("Add Mode", callback=self._add_mode_cb, tooltip="Adds a new mode to the profile")

        label = QtWidgets.QLabel('A mode represents a unique set of mappings.A parent for a mode causes the the mode "inherits" all actions of the parent. ')
        label.setStyleSheet(f"QLabel {{ background-color : {Color().selectColor()}; }}")
        label.setWordWrap(True)
        label.setFrameShape(QtWidgets.QFrame.Box)
        label.setMargin(10)

        close_button_widget = QDataPushButton("Close")
        close_button_widget.clicked.connect(self._close_cb)

        self.mode_default_selector = QDataComboBox()
        self.mode_default_selector.currentIndexChanged.connect(self._change_default_mode_cb)
        self.mode_default_selector.setToolTip(
            "Specifies the default startup mode for this profile when it is loaded. This setting can be overriden if the restore last active mode option is set."
        )

        self.mode_restore_flag = QtWidgets.QCheckBox("Restore last mode on activation")
        self.mode_restore_flag.setToolTip("""When enabled, the last known active mode for this profile will be used when the profile is loaded or re-activated regardless of the default mode specified in the Modes Editor

The setting can be overriden by the global mode reload option set in Options for this profile.
""")
        self.mode_restore_flag.setChecked(gremlin.shared_state.current_profile.get_restore_mode())
        self.mode_restore_flag.clicked.connect(self._profile_restore_flag_cb)

        widget, layout = getHContainer(close_button_widget, left_stretch=True, auto_size=True)

        _button_container_layout = layout
        button_container_widget = widget

        hide_default_mode_widget = QDataCheckbox(
            "Hide 'Default' mode",
            value=gremlin.config.Configuration().hide_default_mode,
            tooltip="Hide or show 'Default' mode",
            callback=self._handle_hide_default_mode_changed,
        )

        options_container_widget = getHContainer([self.mode_restore_flag, "||", "Profile start mode:", self.mode_default_selector], widget_only=True)
        # layout.addWidget(self.mode_restore_flag)
        # layout.addStretch()
        # layout.addWidget(QtWidgets.QLabel("Profile start mode:"))
        # layout.addWidget(self.mode_default_selector)

        # options_container_widget = widget
        # _options_container_layout = layout

        # Add header information
        header_widget = getHContainer(["Profile mode definitions:", "||", self.add_button], widget_only=True)
        # header_widget, layout = getHContainer()
        # layout.addWidget(QtWidgets.QLabel("Profile mode definitions:"))
        # layout.addStretch()
        # layout.addWidget(self.add_button)

        self.main_layout.addWidget(header_widget)
        self.main_layout.addWidget(self.scroll_area)
        self.main_layout.addWidget(options_container_widget)
        self.main_layout.addWidget(hide_default_mode_widget)

        self.main_layout.addWidget(label)
        self.main_layout.addWidget(button_container_widget)

        self._populate_mode_layout()

    @QtCore.Slot(bool)
    def _handle_hide_default_mode_changed(self, checked: bool):
        gremlin.config.Configuration().hide_default_mode = checked

    @QtCore.Slot()
    def _close_cb(self):
        # tell the UI the modes may have changed
        el = gremlin.event_handler.EventListener()
        el.mode_list_update.emit()
        self.close()

    def _get_mode_list(self):
        """gets the mode list as a map keyed by mode name map[mode] = parent_mode (none if no parent)"""
        modes = self._profile.get_mode_map()
        master_mode = gremlin.shared_state.master_mode
        if master_mode in modes:
            del modes[master_mode]
        return modes

    def _populate_mode_layout(self):
        """Generates the mode layout UI displaying the different modes."""
        # Clear potentially existing content
        clear_layout(self.mode_layout)
        self.mode_dropdowns = {}
        self.mode_rename = {}
        self.mode_delete = {}
        self.mode_callbacks = {}
        self.mode_default = None  # default startup mode

        self._display_width = 0

        # Obtain mode names and the mode they inherit from
        mode_list = self._get_mode_list()
        with QtCore.QSignalBlocker(self.mode_default_selector):
            self.mode_default_selector.clear()
            self.mode_default_selector.addItems(sorted(mode_list))
            self.mode_default_selector.setCurrentText(self._profile.get_start_mode())

        # Create UI element for each mode

        self.mode_layout.addWidget(QtWidgets.QLabel("<b>Mode Name</b>"), 0, 0)
        self.mode_layout.addWidget(QtWidgets.QLabel("<b>Parent Mode</b>"), 0, 1)

        row = 1
        for mode, inherit in sorted(mode_list.items()):
            mode_widget = QDataLineEdit(mode, data=mode)
            mode_widget.setReadOnly(True)
            self.mode_layout.addWidget(mode_widget, row, 0)
            self.mode_dropdowns[mode] = QDataComboBox()
            self.mode_dropdowns[mode].addItem("None")
            self.mode_dropdowns[mode].setMinimumContentsLength(20)
            for name in sorted(mode_list.keys()):
                if name != mode:
                    self.mode_dropdowns[mode].addItem(name)

            self.mode_callbacks[mode] = self._create_inheritance_change_cb(mode)
            self.mode_dropdowns[mode].currentTextChanged.connect(self.mode_callbacks[mode])
            self.mode_dropdowns[mode].setCurrentText(inherit)

            # Rename mode button
            self.mode_rename[mode] = QDataPushButton(icon=load_icon("ei.edit"), tooltip="Edit", callback=self._create_rename_mode_cb(mode))
            self.mode_rename[mode].setMaximumWidth(20)
            self.mode_layout.addWidget(self.mode_rename[mode], row, 2)
            self.mode_rename[mode].setToolTip("Edit")

            # Delete mode button
            self.mode_delete[mode] = QDataPushButton(icon=load_icon("mdi.delete"), tooltip="Delete", callback=self._create_delete_mode_cb(mode))
            self.mode_delete[mode].setEnabled(len(mode_list) > 1)
            self.mode_delete[mode].setMaximumWidth(20)
            self.mode_layout.addWidget(self.mode_delete[mode], row, 3)

            self.mode_layout.addWidget(self.mode_dropdowns[mode], row, 1)

            # padd right column that expands
            self.mode_layout.addWidget(QtWidgets.QLabel(" "), row, 4)
            row += 1

        self.mode_layout.setColumnStretch(4, 2)

        # add the default mode selector
        self.container_default_widget = QtWidgets.QWidget()
        self.container_default_layout = QtWidgets.QHBoxLayout()
        self.container_default_layout.setContentsMargins(0, 0, 0, 0)
        self.container_default_widget.setLayout(self.container_default_layout)

    @QtCore.Slot(bool)
    def _profile_restore_flag_cb(self, checked: bool):
        """called when the restore last mode checked state is changed"""
        self._profile.set_restore_mode(checked)

    def _create_inheritance_change_cb(self, mode):
        """Returns a lambda function callback to change the inheritance of
        a mode.

        This is required as otherwise lambda functions created within a
        function do not behave as desired.

        :param mode the mode for which the callback is being created
        :return customized lambda function
        """
        return lambda x: self._change_mode_inheritance(mode, x)

    def _create_rename_mode_cb(self, mode):
        """Returns a lambda function callback to rename a mode.

        This is required as otherwise lambda functions created within a
        function do not behave as desired.

        :param mode the mode for which the callback is being created
        :return customized lambda function
        """
        return lambda: self._rename_mode(mode)

    def _create_delete_mode_cb(self, mode):
        """Returns a lambda function callback to delete the given mode.

        This is required as otherwise lambda functions created within a
        function do not behave as desired.

        :param mode the mode to remove
        :return lambda function to perform the removal
        """

        # modes can be deleted except the last one
        return lambda: self._delete_mode(mode)

    def _profile_modes(self) -> dict:
        """returns the list of modes defined in the profile"""
        mode_map = {}
        for device_guid in self._profile.devices:
            for mode in self._profile.devices[device_guid].modes:
                if mode not in mode_map:
                    mode_map[mode] = self._profile.devices[device_guid].modes[mode]
        return mode_map

    def _change_mode_inheritance(self, mode, inherit):
        """Updates the inheritance information of a given mode.

        :param mode the mode to update
        :param inherit the name of the mode this mode inherits from
        """

        self._profile.set_mode_parent(mode, inherit, emit=False)

    def _rename_mode(self, current_name):
        """Asks the user for the new name for the given mode.

        If the user provided name for the mode is invalid the
        renaming is aborted and no change made.

        :param mode_name new name for the mode
        """

        # Retrieve new name from the user
        new_name, user_input = QtWidgets.QInputDialog.getText(self, "Mode name", "", QtWidgets.QLineEdit.Normal, current_name)
        new_name = new_name.strip()
        if new_name == current_name:
            # nothing to change
            return

        if user_input and self._profile.rename_mode(current_name, new_name, emit=False):
            if self.selected_mode == current_name:
                self.selected_mode = new_name
            self._populate_mode_layout()

    def _delete_mode(self, mode_name):
        usage = self._profile.get_mode_removal_usage(mode_name)
        used = [f"{label}: {count}" for label, count in usage.items() if count]
        prompt = f"Delete mode <b>{escape(mode_name)}</b>?"
        details = None
        if used:
            prompt += "<br>This mode is used in the profile."
            details = "<br>".join(used)
            details += "<br><br>Confirm to remove the affected mappings and update dependent settings."
        if ConfirmBox(prompt=prompt, informative_text=details, parent=self):
            self._delete_mode_confirm(mode_name)

    def _delete_mode_confirm(self, mode_name):
        """Removes the specified mode.

        Performs an update of the inheritance of all modes that inherited
        from the deleted mode.

        :param mode_name the name of the mode to delete
        """
        # Obtain mode from which the mode we want to delete inherits

        if self._profile.remove_mode(mode_name, emit=False):
            default_mode = self._profile.get_start_mode()
            edit_mode_changed = gremlin.shared_state.edit_mode == mode_name
            if edit_mode_changed:
                gremlin.shared_state.edit_mode = default_mode
            if gremlin.shared_state.runtime_mode == mode_name:
                gremlin.shared_state.runtime_mode = default_mode
            if gremlin.shared_state.previous_runtime_mode == mode_name:
                gremlin.shared_state.previous_runtime_mode = default_mode
            if self.selected_mode == mode_name:
                self.selected_mode = default_mode

            # Update the ui
            self._populate_mode_layout()
            el = gremlin.event_handler.EventListener()
            el.profile_modes_changed.emit()
            if edit_mode_changed:
                el.edit_mode_changed.emit(default_mode)

    @QtCore.Slot()
    def _add_mode_cb(self):
        """Asks the user for a new mode to add.

        If the user provided name for the mode is invalid no mode is
        added.

        :param checked flag indicating whether or not the checkbox is active
        """

        self._add_mode_dialog = ModeManagerAddUI(self._profile, self)
        self._add_mode_dialog.accepted.connect(self._add_mode_confirm)
        self._add_mode_dialog.show()

    @QtCore.Slot()
    def _add_mode_confirm(self):
        mode_name = self._add_mode_dialog.added_mode
        if mode_name == gremlin.shared_state.master_mode:
            MessageBox(prompt="Special modes cannot be added or edited.")
            return
        parent_mode_name = self._add_mode_dialog.added_parent
        if self._profile.add_mode(mode_name, parent_mode_name, emit=False):
            self._populate_mode_layout()

    @QtCore.Slot(int)
    def _change_default_mode_cb(self, index):
        """occurs when the default mode is changed"""
        mode = self.mode_default_selector.currentText()
        self._profile.set_start_mode(mode)


class DeviceInformationDialog(BaseDialogUi):
    """Widget which displays information about all connected joystick
    devices."""

    def __init__(self, profile: gremlin.base_profile.Profile, parent=None):
        """Creates a new instance.

        :param parent the parent widget
        """
        super().__init__(self.__class__.__name__, parent=parent)
        assert isinstance(profile, gremlin.base_profile.Profile)

        self.profile = profile

        self.setWindowTitle("Device Information")

        self.main_layout = QtWidgets.QVBoxLayout(self)
        config = gremlin.config.Configuration()

        self.show_disconnected_widget = QDataCheckbox(
            "Show disconnected devices",
            callback=self._handle_disconnected_changed,
            value=config.show_disconnected,
        )
        self.refresh_widget = Buttons.getRefreshWidget(
            "Refresh",
            tooltip="Rescan Windows and Maestro Bridge devices",
            callback=lambda: self._update_data(refresh=True),
        )

        self.scroll_area = QtWidgets.QScrollArea()
        self.scroll_widget = QtWidgets.QWidget()
        self.scroll_layout = QtWidgets.QVBoxLayout()
        self.table = QtWidgets.QTableWidget()
        self.table.setSortingEnabled(True)

        self.scroll_widget.setLayout(self.scroll_layout)
        self.scroll_area.setVerticalScrollBarPolicy(QtCore.Qt.ScrollBarAlwaysOn)
        self.scroll_area.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarAsNeeded)

        # Configure the scroll area
        self.scroll_area.setMinimumWidth(400)
        self.scroll_area.setWidgetResizable(True)
        self.scroll_area.setWidget(self.scroll_widget)

        self.scroll_layout.addWidget(self.table)

        self.main_layout.addWidget(self.scroll_area)

        # row headers

        headers = [
            "Device Name",
            "Device Type",
            "Axis Count",
            "Buttons Count",
            "Hat Count",
            "Vendor ID",
            "Product ID",
            "GUID",
            "Device name (nocase)",
            "Connected",
            "Input muting",
        ]

        # table data

        self.table.setColumnCount(len(headers))
        self.table.setSizeAdjustPolicy(QtWidgets.QAbstractScrollArea.AdjustToContents)
        self.table.setHorizontalHeaderLabels(headers)
        self.table.horizontalHeader().moveSection(10, 1)  # Keep mute controls beside the device name.
        self.table.verticalHeader().setVisible(False)
        self.table.setContextMenuPolicy(QtCore.Qt.ContextMenuPolicy.CustomContextMenu)
        self.table.customContextMenuRequested.connect(self._context_menu_cb)
        self.table.viewport().installEventFilter(self)

        self.menu = None  # context menu for the table
        self.menu_item = None  # the cell item the menu applies to

        # legend

        color_connected = self._color(virtual=False, connected=True)
        connected_widget = QtWidgets.QLabel("Connected")
        connected_widget.setStyleSheet(f"background-color: {color_connected}; border-radius: 6px; padding: 5px;")
        color_disconnected = self._color(virtual=False, connected=False)
        disconnected_widget = QtWidgets.QLabel("Disconnected")
        disconnected_widget.setStyleSheet(f"background-color: {color_disconnected}; border-radius: 6px; padding: 5px;")
        color_virtual_connected = self._color(virtual=True, connected=True)
        virtual_connected_widget = QtWidgets.QLabel("Virtual Connected")
        virtual_connected_widget.setStyleSheet(f"background-color: {color_virtual_connected}; border-radius: 6px; padding: 5px;")
        color_virtual_disconnected = self._color(virtual=True, connected=False)
        virtual_disconnected_widget = QtWidgets.QLabel("Virtual Disconnected")
        virtual_disconnected_widget.setStyleSheet(f"background-color: {color_virtual_disconnected}; border-radius: 6px; padding: 5px;")

        legend_widgets = [
            "Legend:",
            connected_widget,
            disconnected_widget,
            virtual_connected_widget,
            virtual_disconnected_widget,
        ]
        legend_container = getHContainer(legend_widgets, widget_only=True, auto_size=True)
        self.main_layout.addWidget(legend_container)

        # toolbar

        self.script_copy_button = QDataPushButton("Generate plugin script header")
        self.script_copy_button.clicked.connect(self._copy_to_script)

        self.close_button = QDataPushButton("Close", callback=lambda: self.close())

        widgets = [
            self.show_disconnected_widget,
            "||",
            self.refresh_widget,
            self.script_copy_button,
            getHContainer(self.close_button, right_stretch=False, auto_size=True, widget_only=True),
        ]

        widget = getHContainer(widgets, widget_only=True)
        self.main_layout.addWidget(widget)

        # load the data
        self._update_data()

    def _color(self, virtual: bool, connected: bool) -> str:
        is_dark = gremlin.shared_state.is_dark_theme
        if virtual:
            if is_dark:
                color = "#466333" if connected else "#49451D"
            else:
                color = "#7BAC5A" if connected else "#9C923C"
        else:
            if is_dark:
                color = "#354927" if connected else "#5C432C"
            else:
                color = "#7BAC5A" if connected else "#B38255"
        return color

    @QtCore.Slot(bool)
    def _handle_disconnected_changed(self, checked: bool):
        config = gremlin.config.Configuration()
        config.show_disconnected = checked
        self._update_data()

    def _update_data(self, *, refresh=False):
        """Show known devices, with a full rescan only on request."""

        config = gremlin.config.Configuration()
        show_disconnected = config.show_disconnected

        devices = [
            device
            for device in gremlin.joystick_handling.display_devices(self.profile, refresh=refresh)
            if device.device_type in (DeviceType.Joystick, DeviceType.SpaceMouse, DeviceType.VJoy, DeviceType.Maestro) and not device.disabled
        ]

        connected_devices = [d for d in devices if d.connected and not d.is_virtual]  # list of connected hardware devices
        connected_vjoy_devices = [d for d in devices if d.connected and d.is_virtual]  # list of connected vjoy devices

        connected_devices.sort(key=lambda d: (d.device_type, d.vendor_id, d.name))
        connected_vjoy_devices.sort(key=lambda d: d.vjoy_id)

        if show_disconnected:
            disconnected_devices = [d for d in devices if not d.connected]  # list of disconnected devices, including vjoy devices
            disconnected_devices.sort(key=lambda d: (d.vjoy_id, d.device_type, d.vendor_id, d.name))
        else:
            disconnected_devices = []

        self.devices = connected_devices + connected_vjoy_devices + disconnected_devices

        sorting_enabled = self.table.isSortingEnabled()
        self.table.setSortingEnabled(False)
        self.table.clearContents()
        self.table.setRowCount(len(self.devices))
        from gremlin.ui.input_mutes import MuteButton, can_mute

        device: dinput.DeviceSummary
        for row, device in enumerate(self.devices):
            self.table.setItem(row, 0, QtWidgets.QTableWidgetItem(device.name))
            self.table.setItem(
                row,
                1,
                QtWidgets.QTableWidgetItem(
                    f"{device.device_type.name}{'/gamepad' if device.is_gamepad else ''}{'/failover' if device.data.get('failover') else ''}"
                ),
            )
            self.table.setItem(row, 2, QtWidgets.QTableWidgetItem(str(device.axis_count)))
            self.table.setItem(row, 3, QtWidgets.QTableWidgetItem(str(device.button_count)))
            self.table.setItem(row, 4, QtWidgets.QTableWidgetItem(str(device.hat_count)))
            self.table.setItem(row, 5, QtWidgets.QTableWidgetItem(f"{device.vendor_id:04X}"))
            self.table.setItem(row, 6, QtWidgets.QTableWidgetItem(f"{device.product_id:04X}"))
            self.table.setItem(row, 7, QtWidgets.QTableWidgetItem(str(device.device_guid)))
            self.table.setItem(row, 8, QtWidgets.QTableWidgetItem(device.name.lower()))
            self.table.setItem(row, 9, QtWidgets.QTableWidgetItem(f"{'Y' if device.connected else 'N'}"))

            if can_mute(device):
                self.table.setCellWidget(row, 10, MuteButton(device, name_widget=self.table.item(row, 0)))

            # row color
            color = self._color(device.is_virtual, device.connected)
            qc = QtGui.QColor(color)

            for col in range(10):
                self.table.item(row, col).setBackground(qc)

        # resize
        self.table.setSortingEnabled(sorting_enabled)
        self.table.resizeColumnsToContents()

    def eventFilter(self, source, event):
        """table event filter"""
        if isinstance(event, QtGui.QSinglePointEvent) and event.type() == QtCore.QEvent.MouseButtonPress and source is self.table.viewport():
            button = event.buttons()
            if button == QtCore.Qt.RightButton:
                pos = event.position().toPoint()
                item = self.table.itemAt(pos)
                if item is not None:
                    verbose = gremlin.config.Configuration().verbose
                    if verbose:
                        syslog.info(f"DeviceInfo: context click on: {item.row()} {item.column()} {item.text()}")
                    self.menu = QtWidgets.QMenu(self)
                    action = QtWidgets.QWidgetAction(self)
                    label = QtWidgets.QLabel(self)
                    label.setText("Copy")
                    label.setMargin(4)
                    action.setDefaultWidget(label)
                    action.triggered.connect(self._menu_copy)
                    self.menu.addAction(action)
                    self.menu_item = item
        return super().eventFilter(source, event)

    def _menu_copy(self, widget):
        """handles copy operation"""
        item = self.menu_item
        if item:
            # copy the data to the clipboard
            clipboard = Clipboard()
            clipboard.set_windows_clipboard_text(item.text())
            verbose = gremlin.config.Configuration().verbose
            if verbose:
                syslog.info(f"DeviceInfo: copy to clipboard Item: {item.row()} {item.column()} {item.text()}")

    def _context_menu_cb(self, loc):
        """context menu for the table"""
        if self.menu:
            self.menu.exec(self.table.mapToGlobal(loc))

    def _copy_to_script(self):
        """copies device entries to clipboard in script format"""
        import re

        s_list = []
        a_map = {}

        s_list.append("# GremlinEx plugin script device list\n")

        # grab all defined modes in the current profile
        mode_list = set()

        # sync the profile with the profile registy to ensure we have the full device list
        self.profile.sync()

        device: DeviceSummary

        for device in self.profile.devices.values():
            for mode in device.modes.values():
                if mode.name is None:
                    continue
                mode_list.add(mode.name)

        mode_list = list(mode_list)
        mode_list.sort()

        for device in self.devices:
            if device.is_virtual:
                # skip virtual devices
                continue
            var_name = re.sub("[^0-9a-zA-Z]+", "_", device.name)  # cleanup non alphanumeric in the name for clean variable names
            s_list.append(f"\n# device {device.name} - axis count: {device.axis_count}  hat count: {device.hat_count}  button count: {device.button_count}")
            s_list.append(f'{var_name}_NAME = "{device.name}"')
            s_list.append(f'{var_name}_GUID = "{device.device_guid}"')
            for mode_name in mode_list:
                mode_suffix = mode_name.replace(" ", "_")
                if mode_name not in a_map:
                    a_map[mode_name] = set()
                a_map[mode_name].add(f'{var_name}_{mode_suffix} = gremlin.input_devices.JoystickDecorator({var_name}_NAME, {var_name}_GUID, "{mode_name}")')

        script = ""
        for line in s_list:
            script += line + "\n"

        script += "\n# plugin decorator definitions\n"
        for mode_name, value in a_map.items():
            script += f"\n# decorators for mode {mode_name}\n"
            for line in value:
                script += line + "\n"

        # set the clipboard data
        clipboard = Clipboard()
        clipboard.set_windows_clipboard_text(script)


class SwapDevicesUi(BaseDialogUi):
    """UI Widget that allows users to swap identical devices."""

    def __init__(self, profile, parent=None):
        """Creates a new instance.

        :param profile the current profile
        :param parent the parent of this widget
        """
        super().__init__(self.__class__.__name__, parent=parent)

        self.profile = profile

        # Create UI elements
        self.setWindowTitle("Swap Devices")
        self.main_layout = QtWidgets.QVBoxLayout(self)
        self._create_swap_ui()

    def _create_swap_ui(self):
        """Displays possible groups of swappable devices."""
        clear_layout(self.main_layout)

        profile_modifier = gremlin.profile.ProfileModifier(self.profile)
        device_list = profile_modifier.device_information_list()

        device_layout = QtWidgets.QGridLayout()
        for i, data in enumerate(device_list):
            # Ignore the keyboard
            if data.device_guid == dinput.GUID_Keyboard:
                continue

            # Ignore devices with no remappable entries
            if (data.containers + data.conditions + data.merge_axis) == 0:
                continue

            # UI elements for this devic
            name = QtWidgets.QLabel(data.name)
            name.setAlignment(QtCore.Qt.AlignTop)
            labels = QtWidgets.QLabel("Containers\nConditions\nMerge Axis")
            counts = QtWidgets.QLabel(f"{data.containers:d}\n{data.conditions:d}\n{data.merge_axis:d}")
            counts.setAlignment(QtCore.Qt.AlignRight)
            record_button = QDataPushButton(f"Assigned to: {data.device_guid} - {data.name}")
            record_button.clicked.connect(self._create_request_user_input_cb(data.device_guid))

            # Combine labels and counts into it's own layout
            layout = QtWidgets.QHBoxLayout()
            layout.addWidget(labels)
            layout.addWidget(counts)
            layout.addStretch()

            # Put everything together
            device_layout.addWidget(name, i, 0)
            device_layout.addLayout(layout, i, 1)
            device_layout.addWidget(record_button, i, 2, QtCore.Qt.AlignTop)

        self.ok_widget = QDataPushButton("Ok")
        self.ok_widget.clicked.connect(self._ok)
        self.cancel_widget = QDataPushButton("Cancel")
        self.cancel_widget.clicked.connect(self._cancel)
        self.option_container_widget, self.option_container_layout = getHContainer([self.ok_widget, self.cancel_widget], left_stretch=True, auto_size=True)

        self.main_layout.addLayout(device_layout)
        self.main_layout.addWidget(self.option_container_widget)

    @QtCore.Slot()
    def _cancel(self):
        self.reject()

    @QtCore.Slot()
    def _ok(self):
        self.accept()

    def _create_request_user_input_cb(self, device_guid):
        """Creates the callback handling user device selection.

        :param device_guid GUID of the associated device
        :return callback function for user input selection handling
        """
        return lambda: self._request_user_input(lambda event: self._user_input_cb(event, device_guid))

    def _user_input_cb(self, event, device_guid):
        """Processes input events to update the UI and model.

        :param event the input event to process
        :param device_guid GUID of the selected device
        """
        profile_modifier = gremlin.profile.ProfileModifier(self.profile)
        profile_modifier.change_device_guid(device_guid, event.device_guid)

        self._create_swap_ui()

    def _request_user_input(self, callback):
        """Prompts the user for the input to bind to this item.

        :param callback function to call with the accepted input
        """
        self.input_dialog = InputListenerWidget(
            [InputType.JoystickAxis, InputType.JoystickButton, InputType.JoystickHat],
            return_kb_event=False,
            multi_keys=False,
        )
        self.input_dialog.item_selected.connect(callback)

        # Display the dialog centered in the middle of the UI
        root = self
        while root.parent():
            root = root.parent()
        geom = root.geometry()

        self.input_dialog.setGeometry(
            int(geom.x() + geom.width() / 2 - 150),
            int(geom.y() + geom.height() / 2 - 75),
            300,
            150,
        )
        self.input_dialog.show()


class SubstituteDialog(QRememberDialog):
    """device substitution - allows the swap of one device_guid for another"""

    def __init__(self, device_guid, device_name, substitution_map: dict, parent=None):
        super().__init__(self.__class__.__name__, parent=parent)

        self.main_layout = QtWidgets.QVBoxLayout(self)
        self._device_guid = device_guid  # current device GUID
        self._device_name = device_name  # current device name

        _fm = QtGui.QFontMetrics(self.font())

        # get current profile
        profile: gremlin.base_profile.Profile = gremlin.shared_state.current_profile

        self.profile_device_widget = QDataComboBox()
        self.hardware_device_widget = QDataComboBox()

        self.replace_button_widget = QDataPushButton("Replace")
        self.replace_button_widget.clicked.connect(self._replace_cb)

        self.header_container_widget = QtWidgets.QWidget()
        self.header_container_layout = QtWidgets.QGridLayout(self.header_container_widget)

        self.header_container_layout.addWidget(QtWidgets.QLabel("Profile device: "), 0, 0)
        self.header_container_layout.addWidget(self.profile_device_widget, 0, 1)

        self.header_container_layout.addWidget(QtWidgets.QLabel("Replace with: "), 1, 0)
        self.header_container_layout.addWidget(self.hardware_device_widget, 1, 1)

        self.header_container_layout.addWidget(self.replace_button_widget, 1, 2)
        self.header_container_layout.addWidget(QtWidgets.QLabel(" "), 0, 3)
        self.header_container_layout.setColumnStretch(3, 2)

        self.main_layout.addWidget(
            QtWidgets.QLabel(
                "Device substitution enables the replacement of one device ID with another<br/>in case the hardware ID has changed since the profile was created."
            )
        )
        self.main_layout.addWidget(self.header_container_widget)
        self.main_layout.addStretch()

        self._profile_devices = [device for device in profile.devices.values() if device.type in (DeviceType.Joystick, DeviceType.SpaceMouse)]
        self._profile_devices.sort(key=lambda x: x.name.casefold())

        # populate devices currently connected
        self._hardware_devices = []
        for info in dinput.DILL.getDevices():
            if not info.is_virtual:
                # skip vjoy devices
                self._hardware_devices.append(info)

        # sort
        self._hardware_devices.sort(key=lambda x: x.name.casefold())
        for info in self._hardware_devices:
            self.hardware_device_widget.addItem(f"[{info.device_guid!s}] {info.name}", info)

        for info in self._profile_devices:
            self.profile_device_widget.addItem(f"[{info.device_guid!s}] {info.name}", info)

        self.hardware_device_widget.currentIndexChanged.connect(self._validate)
        self.profile_device_widget.currentIndexChanged.connect(self._validate)

        self._validate()

        self.setSizePolicy(QtWidgets.QSizePolicy.Expanding, QtWidgets.QSizePolicy.Expanding)

        self.ensurePolished()
        self.adjustSize()

    def sizeHint(self):
        return QtCore.QSize(700, 150)

    def confirm_message_box(self, content):
        message_box = QtWidgets.QMessageBox()
        message_box.setIcon(QtWidgets.QMessageBox.Icon.Warning)
        message_box.setText(content)
        message_box.setStandardButtons(QtWidgets.QMessageBox.StandardButton.Ok | QtWidgets.QMessageBox.StandardButton.Cancel)
        gremlin.util.centerDialog(message_box)
        result = message_box.exec()
        return result == QtWidgets.QMessageBox.StandardButton.Ok

    def _validate(self):
        self._hardware_device_guid = str(self.hardware_device_widget.currentData().device_guid)
        self._profile_device_guid = str(self.profile_device_widget.currentData().device_guid)
        is_enabled = self._hardware_device_guid != self._profile_device_guid
        self.replace_button_widget.setEnabled(is_enabled)

    @QtCore.Slot()
    def _replace_cb(self):

        current_guid = self._profile_device_guid
        current_name = self.profile_device_widget.currentData().name
        new_device_guid = self._hardware_device_guid
        new_device_name = self.hardware_device_widget.currentData().name

        if self.confirm_message_box(f"Replace ID '{current_guid}' with '{new_device_guid}' (no undo?)"):
            # read the XML as a text file

            profile: gremlin.base_profile.Profile = gremlin.shared_state.current_profile

            # make a backup of the profile just in case ... roundrobin file name ...
            xml_file = profile.profile_file
            backup_file = profile.profile_file
            dirname, base_file = os.path.split(backup_file)
            basename, _ = os.path.splitext(base_file)
            max_count = 5
            count = 0
            file_list = []
            while os.path.isfile(backup_file) and count < max_count:
                backup_file = os.path.join(dirname, f"{basename}_{count:02d}.xml")
                if os.path.isfile(backup_file):
                    file_list.append((backup_file, os.path.getmtime(backup_file)))
                count += 1
            if count == max_count:
                # ran out of roundrobin option - blitz the oldest file
                file_list.sort(key=lambda x: x[1])
                backup_file = file_list[-1][0]
                os.unlink(backup_file)

            try:
                shutil.copyfile(xml_file, backup_file)
            except Exception as err:
                syslog.error(f"Error backing up profile to :{backup_file}\n{err}")
                MessageBoxWarning(prompt="Error backing up the profile", parent=self)
                return

            parser = etree.XMLParser(remove_blank_text=True)
            root = gremlin.profile.parse_profile_xml(xml_file, parser)

            nodes = root.xpath("//device")  # iterate through all because we need to compare case for guid
            for node in nodes:
                tmp_guid = node.get("device-guid")
                if tmp_guid.casefold() == current_guid.casefold():
                    node.set("device-guid", new_device_guid)
                    node.set("name", new_device_name)
                    node_comment = etree.Comment(f"Substituted: [{current_guid}] {current_name} with [{new_device_guid}] {new_device_name}")
                    previous_node = node.getprevious()
                    if previous_node is not None:
                        previous_node.append(node_comment)
                    else:
                        parent_node = node.getparent()
                        parent_node.insert(0, node_comment)

            try:
                # save the file
                tree = root
                out_file = xml_file
                # dirname, basename = os.path.split(xml_file)
                # out_file = os.path.join(dirname, f"sub_{basename}")
                tree.write(out_file, pretty_print=True, xml_declaration=True, encoding="utf-8")
            except Exception as err:
                syslog.error(f"Error writing updated profile: {out_file}\n{err}")
                MessageBoxWarning(prompt="Error writing new profile", parent=self)
                return

            # reload the profile with the new changes
            self.accept()
            self.close()


class CreateReportDialog(QRememberDialog):
    """creates a report and provides report options for the current profile"""

    def __init__(self, parent=None):
        import gremlin.config

        super().__init__(self.__class__.__name__, parent=parent)

        self.setWindowTitle("Profile Report Options")
        self.setModal(True)

        self.config = gremlin.config.Configuration()

        self.main_layout = QtWidgets.QVBoxLayout(self)

        label = QtWidgets.QLabel("Profile Report Options:")

        self.pdf_widget = QDataCheckbox(
            "PDF",
            tooltip="Portable Document Format",
            callback=self._handle_pdf_changed,
            value=self.config.ReportPdfEnabled,
        )
        self.svg_widget = QDataCheckbox(
            "SVG",
            tooltip="Scalable Vector Graphics format",
            callback=self._handle_svg_changed,
            value=self.config.ReportSvgEnabled,
        )
        self.open_files_widget = QDataCheckbox(
            "View output",
            tooltip="Opens the report after viewing using the system default viewer",
            callback=self._handle_open_files_changed,
            value=self.config.ReportOpenFilesEnabled,
        )

        self.show_files_widget = QDataCheckbox(
            "Open Folder",
            tooltip="Opens the report folder",
            callback=self._handle_show_folder_changed,
            value=self.config.ReportShowFolder,
        )

        self.show_profile_tree_widget = QDataCheckbox(
            "Show profile tree",
            tooltip="Opens the profile tree dialog after the report is generated",
            callback=self._handle_show_profile_tree_changed,
            value=self.config.ReportShowProfileTree,
        )

        self.main_layout.addWidget(label)
        widgets = [
            self.pdf_widget,
            self.svg_widget,
            self.open_files_widget,
            self.show_files_widget,
        ]

        if gremlin.config.Configuration().ReportShowProfileTree:
            widgets.append(self.show_profile_tree_widget)

        widgets.append(QHorizontalLine())

        widget = getVContainer(widgets, widget_only=True)
        widget.setContentsMargins(4, 0, 0, 0)
        self.main_layout.addWidget(widget)

        self.ok_widget = QDataPushButton("Ok")
        self.ok_widget.clicked.connect(self._ok_button_cb)

        self.cancel_widget = QDataPushButton("Cancel")
        self.cancel_widget.clicked.connect(self._cancel_button_cb)

        widget = getHContainer([self.ok_widget, self.cancel_widget], left_stretch=True, widget_only=True, auto_size=True)

        self.main_layout.addWidget(widget)

    @QtCore.Slot(bool)
    def _handle_pdf_changed(self, checked: bool):
        self.config.ReportPdfEnabled = checked

    @QtCore.Slot(bool)
    def _handle_svg_changed(self, checked: bool):
        self.config.ReportSvgEnabled = checked

    @QtCore.Slot(bool)
    def _handle_open_files_changed(self, checked: bool):
        self.config.ReportOpenFilesEnabled = checked

    @QtCore.Slot(bool)
    def _handle_show_folder_changed(self, checked: bool):
        self.config.ReportShowFolder = checked

    @QtCore.Slot(bool)
    def _handle_show_profile_tree_changed(self, checked: bool):
        self.config.ReportShowProfileTree = checked

    @QtCore.Slot()
    def _ok_button_cb(self):
        import gremlin.reporting

        if self.config.ReportShowProfileTree:
            profile = gremlin.shared_state.current_profile
            if profile is not None and getattr(profile, "graph", None) is not None:
                profile.graph.show_tree_dialog(self)
        else:
            import gremlin.reporting

            report = gremlin.reporting.ReportEngine()

            options = gremlin.reporting.ReportOptions()
            options.export_pdf = self.config.ReportPdfEnabled
            options.export_svg = self.config.ReportSvgEnabled
            options.open_files = self.config.ReportOpenFilesEnabled
            options.show_folder = self.config.ReportShowFolder

            report.generate(options)

        self.close()

    @QtCore.Slot()
    def _cancel_button_cb(self):
        self.close()


class ReorderDeviceListWidget(QtWidgets.QWidget):
    def __init__(self, name: str, visible: bool, visible_change_callback: Callable, data: object, parent=None):
        super().__init__(parent=parent)
        self.data = data
        self.visible_widget = QDataCheckbox(callbackEx=visible_change_callback, value=visible, tooltip="Toggle visible", data=self)
        self.name_widget = QLabel(name)
        stream_receiver = data.data.get("streamed_receiver")
        receiver = stream_receiver() if stream_receiver is not None else None
        joystick = data.device_type in (DeviceType.Joystick, DeviceType.SpaceMouse, DeviceType.VJoy, DeviceType.Maestro)
        disconnected = joystick and not data.connected
        self.name_widget.setProperty("deviceDisconnected", disconnected)
        if receiver is not None:
            self.name_widget.setToolTip(receiver.status)
        elif disconnected:
            self.name_widget.setText(f"{name} (disconnected)")
            self.name_widget.setToolTip("Disconnected device referenced by the current profile")
        self.visible_widget.setAccessibleName(name)
        self.name_widget.setBuddy(self.visible_widget)
        self.visible_widget.toggled.connect(self._update_text_color)
        self._update_text_color(visible)
        layout = QtWidgets.QHBoxLayout(self)
        layout.setContentsMargins(2, 2, 2, 0)
        layout.addWidget(self.visible_widget)
        layout.addWidget(self.name_widget)
        layout.addStretch()

        self._list_widget = None

    def _update_text_color(self, visible: bool):
        self.name_widget.setProperty("deviceVisible", visible)
        self.name_widget.style().unpolish(self.name_widget)
        self.name_widget.style().polish(self.name_widget)
        self.name_widget.update()

    def setListWidget(self, list_widget):
        self._list_widget = list_widget

    def getListWidget(self):
        return self._list_widget

    def setDeviceVisible(self, visible: bool):
        gremlin.util.InvokeUiMethod(self._set_device_visible_ui, visible)

    def _set_device_visible_ui(self, visible: bool):
        with QtCore.QSignalBlocker(self.visible_widget):
            self.visible_widget.setValue(visible)
        self._update_text_color(visible)

    def setVisibleEnabled(self, value: bool):
        gremlin.util.InvokeUiMethod(self._set_visible_enabled_ui, value)

    def _set_visible_enabled_ui(self, value: bool):
        self.visible_widget.setEnabled(value)


class ReorderListWidget(QListWidget):
    """Reorder device rows and highlight the text of devices selected for display."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setDragEnabled(True)
        self.setAcceptDrops(True)
        self.setDragDropMode(QAbstractItemView.DragDropMode.InternalMove)
        self.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.setDropIndicatorShown(True)
        self.setStyleSheet(f"""
            QLabel[deviceVisible="true"] {{
                color: {Color().alternateActiveColor()};
            }}
            QLabel[deviceDisconnected="true"] {{
                color: {Color().disconnectedColor()};
            }}
        """)


class DeviceDisplayDialog(QRememberDialog):
    """dialog for drag drop re-ordering of device tabs and device filtering"""

    def __init__(self, parent=None):
        import gremlin.config
        import gremlin.joystick_handling

        super().__init__(self.__class__.__name__, parent=parent)

        self.setWindowTitle("Order Devices")
        self.setModal(True)

        self.config = gremlin.config.Configuration()

        self.main_layout = QtWidgets.QVBoxLayout(self)

        label = QLabel("Visibility and Device List:")
        self.main_layout.addWidget(label)

        list_widget = ReorderListWidget(self)

        all_devices = gremlin.joystick_handling.display_devices(refresh=True)
        loopback = gremlin.joystick_handling.active_loopback()
        if loopback is not None and all(device.device_guid != loopback.device.device_guid for device in all_devices):
            all_devices.append(loopback.device)
        all_devices.sort(key=lambda device: (DeviceType.tab_order_group(device.device_type, device.device_category), (device.name or "").casefold()))

        device: TabData
        self.visible_map = dict(self.config.device_visible_map)
        from gremlin.ui.input_mutes import MuteSettings

        self.mute_settings = MuteSettings()
        self._space_mouse_filter = None
        if self.config.startup_space_mouse_enabled:
            self._space_mouse_filter = QDataCheckbox(
                "Space Mouse",
                value=self.visible_map.get(gremlin.shared_state.space_mouse_filter_id, True),
                tooltip="Show Space Mouse tabs when devices are available. Individual device filters still apply.",
            )
            self.main_layout.addWidget(self._space_mouse_filter)
        self._order_changed = False
        list_widget.model().rowsMoved.connect(self._handle_order_changed)
        device: dinput.DeviceSummary

        midi_enabled = self.config.midi_enabled
        osc_enabled = self.config.osc_enabled
        streamdeck_enabled = self.config.streamdeck_enabled

        tab_map = {}
        for index, device in enumerate(all_devices):
            if device.disabled and device.device_type not in (DeviceType.Settings, DeviceType.Plugins):
                # skip disabled devices
                continue
            # hide devices associated with disabled features
            match device.device_type:
                case DeviceType.Midi:
                    if not midi_enabled:
                        continue
                case DeviceType.Osc:
                    if not osc_enabled:
                        continue
                case DeviceType.StreamDeck:
                    if not streamdeck_enabled:
                        continue
            device_id = device.device_id
            visible = self.visible_map.get(device_id, device.data.get("default_mute") != 1)
            tab_map[index] = (device, visible)

        self._list_widget = list_widget
        self._tab_map = tab_map

        self._populate_list_widget(tab_map)

        self.main_layout.addWidget(list_widget)

        default_order_widget = QDataPushButton("Default", tooltip="Default device order", callback=self._handle_default_order)

        save_order_widget = QDataPushButton("Save...", tooltip="Save device visibility", callback=self._handle_save_order)
        load_order_widget = QDataPushButton("Load...", tooltip="Load saved device visibility", callback=self._handle_load_order)
        select_all_widget = QDataPushButton("Select All", tooltip="Select all devices", callback=self._handle_select_all)
        select_none_widget = QDataPushButton("Select None", tooltip="Select no devices", callback=self._handle_select_none)

        self.last_order_widget = QDataPushButton("Load Last", tooltip="Load last saved device visibility", callback=self._handle_load_last_order)

        action_container_widget = getHContainer(
            [
                default_order_widget,
                select_all_widget,
                select_none_widget,
                "||",
                save_order_widget,
                self.last_order_widget,
                load_order_widget,
            ],
            widget_only=True,
            auto_size=True,
        )

        self.main_layout.addWidget(action_container_widget)

        cancel_button_widget = QDataPushButton("Cancel")
        cancel_button_widget.clicked.connect(self._cancel_cb)

        ok_button_widget = QDataPushButton("Ok")
        ok_button_widget.clicked.connect(self._close_cb)

        button_container_widget = getHContainer(
            [ok_button_widget, cancel_button_widget],
            left_stretch=True,
            widget_only=True,
            auto_size=True,
        )

        self.main_layout.addWidget(button_container_widget)

        self._update_ui()

    def _update_ui(self):
        """updates ui state"""
        fname = self.config.last_reorder_file
        enabled = fname != "" and os.path.isfile(fname) and os.path.getsize(fname) > 0
        self.last_order_widget.setEnabled(enabled)

    def _get_current_map(self):
        """gets the current data map from the list widget"""
        tab_map = {}
        items = [self._list_widget.item(i) for i in range(self._list_widget.count())]
        for index, item in enumerate(items):
            device, visible = item.data(QtCore.Qt.UserRole)
            tab_map[index] = (device.device_id, visible)  # use the string ID for JSON serialization

        return tab_map

    def _handle_visible_changed(self, widget, checked: bool):
        reorder_widget: ReorderDeviceListWidget = widget.data
        if reorder_widget.data.device_type in (DeviceType.Settings, DeviceType.Plugins):
            checked = True
            reorder_widget.setDeviceVisible(True)
        device_id = reorder_widget.data.device_id
        self.visible_map[device_id] = checked
        list_widget: QListWidgetItem = reorder_widget.getListWidget()
        list_widget.setData(QtCore.Qt.UserRole, (reorder_widget.data, checked))

    def _handle_order_changed(self, *_args):
        """Only deliberate row movement changes the user's tab order."""
        self._order_changed = True

    def _handle_save_order(self, widget):
        """Save visibility without serializing device positions."""
        visibility = dict(self._get_current_map().values())
        if self._space_mouse_filter is not None:
            visibility[gremlin.shared_state.space_mouse_filter_id] = self._space_mouse_filter.isChecked()
        if visibility:
            fname, _ = QtWidgets.QFileDialog.getSaveFileName(None, "Save Device Visibility", gremlin.shared_state.data_path, "JSON files (*.json)")
            if fname != "":
                try:
                    data = json.dumps(visibility, indent=4, sort_keys=True)
                    with open(fname, "w", encoding="utf-8") as h:
                        h.write(data)
                        h.flush()
                except Exception as err:
                    MessageBoxWarning("Error", f"Unable to save: {err}")
                    syslog.error(err)

    def _handle_load_last_order(self, widget):
        """loads the last reorder file if one exists"""
        fname = self.config.last_reorder_file
        if fname:
            self._load_order_file(fname)

    def _handle_load_order(self, widget):
        """Load visibility without changing the current device order."""
        fname, _ = QtWidgets.QFileDialog.getOpenFileName(
            None,
            "Load Device Visibility",
            gremlin.shared_state.data_path,
            "JSON files (*.json)",
        )

        if fname:
            self._load_order_file(fname)
            self._update_ui()

    def _handle_select_none(self, widget):
        """deselects all devices"""
        self._set_all_devices_visible(False)

    def _handle_select_all(self, widget):
        """selects all devices"""
        self._set_all_devices_visible(True)

    def _set_all_devices_visible(self, visible: bool):
        """Keep row indicators and saved visibility values in sync."""
        if self._space_mouse_filter is not None:
            self._space_mouse_filter.setChecked(visible)
        for index in range(self._list_widget.count()):
            item = self._list_widget.item(index)
            row = self._list_widget.itemWidget(item)
            if row is None or not row.visible_widget.isEnabled():
                continue
            row.setDeviceVisible(visible)
            # setDeviceVisible blocks checkbox signals, so update the model explicitly.
            self._handle_visible_changed(row.visible_widget, visible)

    def _load_order_file(self, fname: str):

        if fname and os.path.isfile(fname) and os.path.getsize(fname):
            try:
                with open(fname, "r", encoding="utf-8") as h:
                    tab_map = json.load(h)

                loaded_visibility = {}
                for key, pair in tab_map.items():
                    if isinstance(pair, bool):
                        device_id, visible = key, pair
                    elif isinstance(pair, str):
                        # Legacy layout without visibility information.
                        visible = True
                        device_id = pair
                    else:
                        # Legacy indexed layout: use flags, ignore positions.
                        device_id, visible = pair
                    loaded_visibility[gremlin.util.normalize_guid(device_id)] = visible

                # Apply saved flags to the current rows without moving them.
                rows = {}
                for index, (device_id, visible) in self._get_current_map().items():
                    device = gremlin.joystick_handling.getDevice(device_id)
                    if device is not None:
                        visible = loaded_visibility.get(gremlin.util.normalize_guid(device_id), visible)
                        rows[index] = (device, visible)
                self.visible_map.update(loaded_visibility)
                space_mouse_id = gremlin.shared_state.space_mouse_filter_id
                if self._space_mouse_filter is not None and space_mouse_id in loaded_visibility:
                    self._space_mouse_filter.setChecked(loaded_visibility[space_mouse_id])
                self._populate_list_widget(rows)

                self.config.last_reorder_file = fname
            except Exception as err:
                MessageBoxWarning("Error", f"Unable to read file: {err}")
                syslog.error(err)

    def _handle_default_order(self, widget):
        """orders using the default order"""

        import gremlin.shared_state

        ui = gremlin.shared_state.ui

        # load default device order
        data = ui._get_sorted_tab_map(reset=True)
        # tab_map = {}
        # for index, dev in enumerate(data["sorted"]):
        #     tab_map[index] = (dev, dev.visible)
        tab_map = {index: (dev, dev.visible) for index, dev in enumerate(data["sorted"])}

        self._populate_list_widget(tab_map)
        self._order_changed = True

    def _device_enabled(self, device):
        if device.device_type == DeviceType.Loopback:
            return self.config.startup_loopback_enabled
        if device.device_type == DeviceType.SpaceMouse and not self.config.startup_space_mouse_enabled:
            return False
        if device.data.get("streamed_receiver"):
            return True
        if not device.connected and device.device_type in (DeviceType.Joystick, DeviceType.SpaceMouse, DeviceType.VJoy, DeviceType.Maestro):
            profile = gremlin.shared_state.current_profile
            if profile is None:
                return False
            return device.device_guid in profile.devices or device.device_guid in profile.vjoy_devices
        if device.is_virtual:
            return any(dev.device_guid == device.device_guid for dev in gremlin.joystick_handling.virtual_input_devices())
        config = gremlin.config.Configuration()
        match device.device_type:
            case DeviceType.Osc:
                return config.osc_enabled
            case DeviceType.Midi:
                return config.midi_enabled
            case DeviceType.Voice:
                return config.voice_enabled
            case DeviceType.Overlay:
                return config.overlay_enabled
            case DeviceType.StreamDeck:
                return config.streamdeck_enabled
            case DeviceType.OctaviIFR1:
                return config.octavi_enabled
            case DeviceType.Afcs:
                return config.afcs_enabled
        return True

    def _populate_list_widget(self, tab_map):
        """populates the list widget with the tab_map"""
        from gremlin.ui.input_mutes import MuteButton, can_mute

        self._list_widget.clear()
        for device, visible in tab_map.values():
            if not isinstance(device, dinput.DeviceSummary):
                syslog.warning(f"DeviceDisplayDialog: got an invalid device: [{device}]")
                continue
            if not device.device_id:
                continue  # visibility is saved by device GUID
            fixed_tab = device.device_type in (DeviceType.Settings, DeviceType.Plugins)
            if device.disabled and not fixed_tab:
                # skip disabled devices
                continue
            # check for disabled devices from a configuration perspective
            if not self._device_enabled(device):
                continue
            if fixed_tab:
                visible = True
                self.visible_map[device.device_id] = True
            widget = ReorderDeviceListWidget(
                device.name or f"Unnamed device ({device.device_id})",
                visible=visible,
                visible_change_callback=self._handle_visible_changed,
                data=device,
            )
            if can_mute(device):
                widget.layout().addWidget(MuteButton(device, self.mute_settings, widget.name_widget))
            item = QListWidgetItem(self._list_widget)
            item.setData(QtCore.Qt.UserRole, (device, visible))
            item.setSizeHint(widget.sizeHint())
            widget.setListWidget(item)
            # the only two devices that cannot be disabled are Plugins and Settings - the two system devices  - all others can be disabled by the user if they so wish
            widget.setVisibleEnabled(not fixed_tab)
            self._list_widget.setItemWidget(item, widget)

    def _update_tabs(self):
        import gremlin.shared_state

        ui = gremlin.shared_state.ui

        tab_map = {}
        items = [self._list_widget.item(i) for i in range(self._list_widget.count())]
        for index, item in enumerate(items):
            device, visible = item.data(QtCore.Qt.UserRole)
            if self._device_enabled(device):
                if device.device_type in (DeviceType.Settings, DeviceType.Plugins):
                    visible = True
                tab_map[index] = (device.device_id, visible)
                self.visible_map[device.device_id] = visible
        if self._order_changed:
            self.config.tab_list = tab_map
        if self._space_mouse_filter is not None:
            self.visible_map[gremlin.shared_state.space_mouse_filter_id] = self._space_mouse_filter.isChecked()
        self.config.device_visible_map = dict(self.visible_map)

        # this will cause tab movement and/or tab redraw if devices visibility changed
        ui._create_tabs_ui()

    @QtCore.Slot()
    def _close_cb(self):
        # validate the mode name
        wm = gremlin.worker.WorkManager()
        try:
            wm.pushCursor()
            self.mute_settings.save()
            self._update_tabs()
            self.accept()
            self.close()
        finally:
            wm.popCursor()

    @QtCore.Slot()
    def _cancel_cb(self):
        self.reject()
        self.close()
