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


"""profile tree module

Implements the various tree functions to manipulate a profile using a graph data structure

Root
    Device
        Mode (has a link to a parent mode, if any)
            InputType
                InputItem

"""

from __future__ import annotations  # deprecated with python 3.14+

import enum
import html
import logging
import os
from abc import ABC, abstractmethod
from enum import Enum, auto

import anytree
from anytree import NodeMixin

# from xml.dom import minidom
from lxml import etree
from lxml.etree import _Element as Element
from OdenGraphQt import BaseNode, NodeBaseWidget, NodeGraph
from OdenGraphQt.constants import LayoutDirectionEnum

# import networkx as nx
from PySide6 import QtCore, QtGui, QtWidgets

import dinput
import gremlin.base_profile
import gremlin.config
from gremlin import device_profiles
import gremlin.event_handler
import gremlin.joystick_handling
import gremlin.plugin_manager
import gremlin.shared_state
import gremlin.types
import gremlin.ui.ui_common
import gremlin.util

# from gremlin.input_types import InputType
from dinput import DeviceSummary
from gremlin.input_item import AbstractAction, AbstractContainer, ActionSet, InputItem
from gremlin.input_types import InputType
from gremlin.reporting import ReportTable
from gremlin.template_catalog import iter_live_xml

# from gremlin.util import *
from gremlin.types import DeviceType
from gremlin.ui import ui_common
from gremlin.ui.keyboard_device import KeyboardInputItem
from gremlin.ui.state_device import StateInputItem
from gremlin.ui.ui_common import (
    BaseDialogUi,
    QDataCheckbox,
    QDataComboBox,
    QDataLineEdit,
    QDataPushButton,
    QShowAtCursorDialog,
    QWarningWidget,
    clear_layout,
    getGridContainer,
    getHContainer,
    getVContainer,
    synchronize_grids,
)
from gremlin.ui.voice_device import VoiceInputItem
from gremlin.util import get_guid, parse_guid, read_bool, safe_format, safe_read, write_guid

syslog = logging.getLogger("system")


class ProfileNodeType(enum.Enum):
    """node types"""

    Profile = auto()  # root node
    Device = auto()
    Mode = auto()
    InputType = auto()
    Input = auto()  # holds input items
    Container = auto()  # holds containers
    ActionSet = auto()  # holds action sets
    Action = auto()  # holds actions
    MergedAxis = auto()


class ProfileBaseNode(ABC, NodeMixin):
    """abstract class for a profile node"""

    def __init__(self, node_type: ProfileNodeType):
        super().__init__()
        self.nodeType = node_type
        self.id = get_guid()
        self._description = None  # descriptive text for this node

    @abstractmethod
    def from_xml(self, node, data=None, extra_data=None):
        """ """

    @abstractmethod
    def to_xml(self):
        """returns a XML node"""

    @property
    def description(self):
        return self._description

    @description.setter
    def description(self, value):
        self._description = value


class ProfileRootNode(ProfileBaseNode):
    """profile root node"""

    def __init__(self, source_xml: str | None = None):
        super().__init__(ProfileNodeType.Profile)
        self.start_mode = None  # profile start mode
        self.default_start_mode = None  # profile default start mode
        self.restore_last_mode = False  # true if last mode is restored
        self.force_numlock_off = True  # true if numlock should be forced off on profile start
        self.devices = {}  # map of device to device node, keyed by device_guid
        self.simconnect_modes = {}  # map of simconnect key to profile mode
        self.source_xml = source_xml  # source file
        self._graph_modes = {}  # list of mode definitions in the graph
        self._load_default_devices()
        self._registry = gremlin.base_profile.ProfileRegistry(self)
        self.profile = gremlin.shared_state.current_profile

    @staticmethod
    def fromProfile(profile: gremlin.base_profile.Profile):
        """creates a graph from the profile"""
        root_node = ProfileRootNode()
        root_node.source_xml = profile.profile_file
        root_node.profile = profile
        for profile_device_node in profile.devices:
            device_node = ProfileDeviceNode.fromProfileDevice(profile_device_node, root_node)
            root_node.devices[device_node.device_guid] = device_node

        return root_node

    @property
    def registry(self):
        return self._registry

    def from_xml(self, node, data=None, extra_data=None):
        self._start_mode = None
        if "start_mode" in node.attrib:
            self.start_mode = node.get("start_mode")

        if "default_start_mode" in node.attrib:
            # older version of profile
            self.default_start_mode = node.get("default_start_mode")
        if "default_mode" in node.attrib:
            self.default_start_mode = node.get("default_mode")

        self.restore_last_mode = False
        if "restore_last" in node.attrib:
            self.restore_last_mode = safe_read(node, "restore_last", bool, False)

        if "force_numlock" in node.attrib:
            self.force_numlock_off = safe_read(node, "force_numlock", bool, True)

        # parse modes
        node_list = node.xpath("//profile/modes")
        self._graph_modes.clear()
        if node_list:
            mode_nodes = node_list[0]
            for mode_node in mode_nodes.iterchildren(tag=etree.Element):
                profile_mode_node = ProfileModeNode()
                profile_mode_node.from_xml(mode_node)
                self._graph_modes[profile_mode_node.name] = profile_mode_node

        for mode_name in self._graph_modes:
            profile_mode_node = self._graph_modes[mode_name]
            parent_name = profile_mode_node.inherit
            if parent_name:
                parent_mode_node = self._graph_modes.get(parent_name)
                profile_mode_node.parent = parent_mode_node

        # Parse each device
        self.devices = {}
        for child in iter_live_xml(node, "device"):
            if "type" not in child.attrib:
                # not a device node we are looking for
                continue

            device_node = ProfileDeviceNode(parent=self)
            device_node.from_xml(child, data)
            self.devices[device_node.device_guid] = device_node

        # Parse each vjoy device into separate DeviceConfiguration objects
        self.vjoy_devices = {}
        for child in iter_live_xml(node, "vjoy-device"):
            device_node = ProfileDeviceNode(parent=self)
            device_node.from_xml(child, data)
            self.vjoy_devices[device_node.device_guid] = device_node

        for child in iter_live_xml(node, "simconnect"):
            key_cp = safe_read(child, "key_cp", str, "")
            key_ap = safe_read(child, "key_ap", str, "")
            mode = safe_read(child, "mode", str, "")
            key = (key_cp, key_ap)
            self.simconnect_modes[key] = mode

        # legacy merge axis
        for child in iter_live_xml(node, "merge-axis"):
            merged_node = ProfileMergedAxisNode(self)
            merged_node.from_xml(child)

    def _load_default_devices(self):
        """loads default devices"""
        devices = gremlin.joystick_handling.physical_devices()
        device: dinput.DeviceSummary
        for device in devices:
            device_node = ProfileDeviceNode(device, parent=self)
            self.devices[device_node.device_guid] = device_node

    def to_xml(self):
        """writes a profile node"""

        node = etree.Element("profile")
        node.set("version", str(gremlin.profile.ProfileConverter.current_version))
        if not self.start_mode:
            self.start_mode = gremlin.shared_state.edit_mode
        node.set("start_mode", self.start_mode)
        node.set("default_mode", self.default_start_mode)
        node.set("restore_last", str(self.restore_last_mode))
        node.set("force_numlock", str(self.force_numlock_off))

        for child in self.children:
            child_node = child.to_xml()
            if child_node is not None:
                node.append(child_node)

        return node


class RemapData:
    """holds remap information"""

    def __init__(self, source_device, target_device, device_node):
        self.source_device: DeviceSummary = source_device  # source device from the input
        self.target_device: DeviceSummary = target_device  # target device to remap to
        self.device_node: ProfileDeviceNode = device_node  # source device node


class GraphConnectionDirection(Enum):
    INPUT = 1
    OUTPUT = 2


class GraphConnectionPoint:
    """represents a connection between nodes in the profile tree"""

    def __init__(self, direction: GraphConnectionDirection, name: str | None = None, multi: bool = False, index: int | None = None):
        self.id = gremlin.util.get_guid()
        self.direction = direction
        self.name = name
        self.index = index
        self.multi = multi

# base html table node for nodegraphqt

class GraphTableNode(BaseNode):
    """A custom table node for the node graph that does not use any GDI handles to render text
        Text is rendered as an HTML table from a dictionary of key-value pairs.
        The node sizes automatically to fit the text content.
    """
    __identifier__ = 'com.custom'
    NODE_NAME = 'GEX Table Node'
    HEADER_HEIGHT = 45
    BOTTOM_PADDING = 15
    SIDE_PADDING = 12

    MIN_WIDTH = 220   # Hard minimum width floor
    MAX_WIDTH = 600   # Maximum width before auto-wrapping occurs
    MIN_HEIGHT = 80   # Minimum height floor

    def __init__(self):
        super().__init__()

        # Store key-value data in a dictionary property
        default_data = {
            'Status': 'Active',
            'Handle Info': 'Uses QPainter + QTextDocument for 0 native handle overhead.',
            'Notes': 'Supports multi-line text with automatic word wrapping across columns.'
        }
        self.create_property('table_data', default_data)
        self._data = default_data
        self._badge_color = None
        self._html = None # html content

        # Cache original paint method
        self._orig_paint = self.view.paint
        self.view.paint = self.custom_paint

        self.adjust_size_to_content()

    def setBadgeColor(self, color : tuple[int, int, int]):
        """ sets the badge color for the node - expects an rgb tuple (r, g, b)"""
        self.set_property('badge_color', color)
        self._badge_color = color
        self.view.update()

    def setFont(self, font_name : str):
        """ sets the font for the node - expects the name of the font as a string """
        self.set_property('font', font_name)
        self.view.update()

    def setFontSize(self, font_size : int):
        """ sets the font size for the node - expects an integer value """
        self.set_property('font_size', font_size)
        self.view.update()

    def clearBadgeColor(self):
        """ clears the badge color for the node """
        self.set_property('badge_color', None)
        self._badge_color = None
        self.view.update()

    def setIcon(self, icon: QtGui.QIcon):
        """ sets the icon for the node """
        self.set_property('icon', icon)
        self.view.update()

    def setTableData(self, table_data: dict[str, str]):
        """ sets the text to display in the node - expects a dictionary of string key-value pairs.
        The key is the label, and the value is the corresponding content.
        """
        # self.set_property('table_data', table_data)
        self._data = table_data
        self.adjust_size_to_content()

    def setHtml(self, html: str):
        """ sets the HTML content for the node """
        self.set_property('html', html)
        self._html = html
        self.adjust_size_to_content()


    def clearHtml(self):
        """ clears the HTML content for the node """
        self.set_property('html', None)
        self._html = None
        self.adjust_size_to_content()


    def getTableData(self) -> dict[str, str]:
        """ retrieves the current table data for the node """
        return self._data or {}


    def adjust_size_to_content(self):
        """updates the dynamic node width and height based on the table content and updates the connectors"""
        if not hasattr(self, 'view'):
            return

        # ideal width without line wrapping
        doc_unconstrained = self._build_html_document(width=None)
        ideal_content_width = doc_unconstrained.idealWidth()

        # clamp to min width if needed
        total_width = ideal_content_width + (self.SIDE_PADDING * 2)
        target_width = int(max(self.MIN_WIDTH, min(total_width, self.MAX_WIDTH)))
        content_width = target_width - (self.SIDE_PADDING * 2)

        # given the width, compute the height to include any wrapping
        doc_constrained = self._build_html_document(width=content_width)
        text_height = doc_constrained.size().height()
        calculated_height = int(self.HEADER_HEIGHT + text_height + self.BOTTOM_PADDING)

        # ensure min height
        target_height = max(calculated_height, self.MIN_HEIGHT)

        # update node size
        if self.view.width != target_width or self.view.height != target_height:
            # self.view.prepareGeometryChange()
            self.view.width = target_width
            self.view.height = target_height
            self.view.align_ports(v_offset = target_height/2)
            # self._update_ports()
            self.view.update()

    def update_ports(self):
        """ removes the display name from connectors """
        for port in list(self.inputs().values()) + list(self.outputs().values()):
            port.view.display_name = False

    # def _update_ports(self):
    #     """Manual port realignment accounting for port margins and node header space."""
    #     inputs = [p.view for p in self.inputs().values()]
    #     outputs = [p.view for p in self.outputs().values()]

    #     top_offset = self.HEADER_HEIGHT + 10
    #     available_height = max(10, self.view.height - top_offset - self.BOTTOM_PADDING)

    #     # input port
    #     if inputs:
    #         port_width = inputs[0].boundingRect().width()
    #         x_pos = -(port_width / 2.0)

    #         if len(inputs) == 1:
    #             spacing = available_height / 2.0
    #             inputs[0].setPos(x_pos, top_offset + spacing)
    #         else:
    #             spacing = available_height / (len(inputs) - 1)
    #             for i, port_item in enumerate(inputs):
    #                 port_item.setPos(x_pos, top_offset + (spacing * i))

    #     # output port
    #     if outputs:
    #         port_width = outputs[0].boundingRect().width()
    #         x_pos = self.view.width - (port_width / 2.0)

    #         if len(outputs) == 1:
    #             spacing = available_height / 2.0
    #             outputs[0].setPos(x_pos, top_offset + spacing)
    #         else:
    #             spacing = available_height / (len(outputs) - 1)
    #             for i, port_item in enumerate(outputs):
    #                 port_item.setPos(x_pos, top_offset + (spacing * i))

    #     # pipes
    #     all_ports = list(self.inputs().values()) + list(self.outputs().values())
    #     for port in all_ports:
    #         # Access connected pipes via port.view.connected_pipes
    #         for pipe in getattr(port.view, 'connected_pipes', []):
    #             if hasattr(pipe, 'draw_path'):
    #                 pipe.draw_path(pipe.input_port, pipe.output_port)

    def _build_html_document(self, width) -> QtGui.QTextDocument:
        """Builds an html table from the data dictionary and get a QTextDocument.   """
        # table_dict = self.get_property('table_data') or {}

        if self._html is not None:
            # use the html content
            html_content = self._html
        else:
            # use table data
            table_dict = self._data or {}

            rows_html = []
            for key, value in table_dict.items():
                clean_value = f"{value}".replace('\n', '<br>')
                rows_html.append(
                    f"<tr>"
                    f"  <td class='label'>{key}:</td>"
                    f"  <td class='value'>{clean_value}</td>"
                    f"</tr>"
                )



            html_content = f"""
            <html>
            <head>
            <style>
                table {{
                    width: 100%;
                    border-collapse: collapse;
                }}
                td {{
                    padding-bottom: 4px;
                    vertical-align: top;
                }}
                td.label {{
                    width: 30%;
                    padding-right: 8px;
                }}
                td.value {{
                    width: 70%;
                }}
            </style>
            </head>
            <body>
                <table>
                    {''.join(rows_html)}
                </table>
            </body>
            </html>
            """

        doc = QtGui.QTextDocument()
        font_name = self.get_property('font') or "Arial"
        font_size = self.get_property('font_size') or 9
        doc.setDefaultFont(QtGui.QFont(font_name, font_size))
        if width is not None:
            doc.setTextWidth(width)
        doc.setHtml(html_content)
        return doc

    def custom_paint(self, painter, option, widget=None):
        """custom paint to render the html table"""
        # Step A: Draw standard node geometry first
        self._orig_paint(painter, option, widget)

        table_dict = self.get_property('table_data') or {}
        if not table_dict:
            return

        painter.save()
        node_rect = self.view.boundingRect()

        # render badge if it has one
        badge_color = self._badge_color
        if badge_color is not None:
            painter.setBrush(QtGui.QColor(*badge_color))
            painter.setRenderHint(QtGui.QPainter.Antialiasing)
            # painter.setBrush(QtGui.QColor(76, 175, 80))
            painter.setPen(QtCore.Qt.NoPen)
            node_rect = self.view.boundingRect()
            painter.drawEllipse(QtCore.QPointF(node_rect.right() - 18, 14), 4, 4)

        # render icon if it has one
        if self.has_property('icon'):
            icon = self.get_property('icon')
            if icon:
                # compute icon rectangle and draw the icon
                icon_size = 18
                icon_rect = QtCore.QRect(
                    int(node_rect.right() - icon_size - 12),
                    int(node_rect.top() + (self.HEADER_HEIGHT - icon_size) / 2),
                    icon_size,
                    icon_size
                )
                icon.paint(painter, icon_rect, QtCore.Qt.AlignCenter)

        # render the text
        table_dict = self.get_property('table_data') or {}
        if table_dict:
            content_rect = node_rect.adjusted(
                self.SIDE_PADDING,
                self.HEADER_HEIGHT,
                -self.SIDE_PADDING,
                -self.BOTTOM_PADDING
            )

            doc = self._build_html_document(content_rect.width())

            painter.translate(content_rect.topLeft())
            clip_rect = QtCore.QRectF(0, 0, content_rect.width(), content_rect.height())
            doc.drawContents(painter, clip_rect)

        painter.restore()



    def set_property(self, name, value, push_undo=True):
        """Redraw when dictionary property is modified."""
        super().set_property(name, value, push_undo)
        # if name == 'table_data' and hasattr(self, 'view'):
        self.adjust_size_to_content()


def getGraphNodeColor(node_type: ProfileNodeType) -> str:
    """returns the color associated with a given node type as a tuple (r, g, b)"""

    # match node_type:
    #     case ProfileNodeType.Device:
    #         color = "#B43232"
    #     case ProfileNodeType.Input:
    #         color = "#32B432"
    #     case ProfileNodeType.InputType:
    #         color = "#32B4B4"
    #     case ProfileNodeType.Container:
    #         color = "#3232B4"
    #     case ProfileNodeType.ActionSet:
    #         color = "#B4B432"
    #     case ProfileNodeType.Action:
    #         color = "#B432B4"
    #     case ProfileNodeType.MergedAxis:
    #         color = "#32B4B4"
    #     case ProfileNodeType.Mode:
    #         color = "#B48232"
    #     case _:
    #         color = "#808080"

    match node_type:
        case ProfileNodeType.Device:
            color = "#FFB3BA"  # Pastel Coral / Soft Red
        case ProfileNodeType.Input:
            color = "#BAFFC9"  # Pastel Mint / Soft Green
        case ProfileNodeType.InputType | ProfileNodeType.MergedAxis:
            color = "#BAE1FF"  # Pastel Sky / Soft Cyan-Blue
        case ProfileNodeType.Container:
            color = "#C9C9FF"  # Pastel Lavender / Soft Blue
        case ProfileNodeType.ActionSet:
            color = "#FFFFBA"  # Pastel Butter / Soft Yellow
        case ProfileNodeType.Action:
            color = "#E8AEFF"  # Pastel Orchid / Soft Purple
        case ProfileNodeType.Mode:
            color = "#FFDFBA"  # Pastel Peach / Soft Orange
        case _:
            color = "#D3D3D3"  # Soft Light Grey

    return gremlin.util.hex_to_rgb(color)


class GraphBaseNode(GraphTableNode):
    """represents a base node in the profile tree"""

    __identifier__ = "gex.nodes"
    NODE_NAME = "base"

    def __init__(
        self,
        name: str | None = None,
        inputs: GraphConnectionPoint | list[GraphConnectionPoint] = None,
        outputs: GraphConnectionPoint | list[GraphConnectionPoint] = None,
    ):

        super().__init__()
        self._input_map = {}
        self._output_map = {}

        # layout related tracking items
        self.level = 0  # level
        self.position = 0  # index position of the child node
        self.x = 0  # x coordinate for layout
        self.y = 0  # y coordinate for layout

        if isinstance(inputs, GraphConnectionPoint):
            inputs = [inputs]
        if isinstance(outputs, GraphConnectionPoint):
            outputs = [outputs]

        if inputs:
            for input in inputs:
                self._input_map[input.id] = input
                if input.index is None:
                    input.index = len(self._input_map)
                port = self.add_input(input.name, multi_input=input.multi)
                port.view.display_name = False

        if outputs:
            for output in outputs:
                self._output_map[output.id] = output
                if output.index is None:
                    output.index = len(self._output_map)
                port = self.add_output(output.name, multi_output=output.multi)
                port.view.display_name = False

    def connect(self, target_node: GraphBaseNode, source_output_index: int = 0, target_input_index: int = 0):
        """connects this node's output to the target node's input"""
        # ensure the output/input ports at the requested indices exist, adding any that are missing
        while len(self.output_ports()) <= source_output_index:
            port = self.add_output(f"output_{len(self.output_ports())}")
            port.view.display_name = False
        while len(target_node.input_ports()) <= target_input_index:
            port = target_node.add_input(f"input_{len(target_node.input_ports())}")
            port.view.display_name = False
        self.set_output(source_output_index, target_node.input(target_input_index))

    @property
    def nodeName(self):
        return self.get_property("node_name")

    @nodeName.setter
    def nodeName(self, name: str):
        self.set_property("node_name", name)

    @staticmethod
    def instanceName(node):
        # Return the fully qualified node name based on the class name
        return f"{GraphBaseNode.__identifier__}.{node.__class__.__name__}"

    def load(self, data: ProfileBaseNode):
        """implemented by derived nodes based on what they need to show"""

    def ensure_input(self, input_index: int):
        """Ensures that the input port at the specified index exists, adding any that are missing."""
        while len(self.input_ports()) <= input_index:
            self.add_input(f"input_{len(self.input_ports())}", display_name=False)


    def ensure_output(self, output_index: int):
        """Ensures that the output port at the specified index exists, adding any that are missing."""
        while len(self.output_ports()) <= output_index:
            self.add_output(f"output_{len(self.output_ports())}", display_name=False)


    def setData(self, data: dict):
        """Sets the data for the node."""
        self._data = data
        self.setTableData(data)

class GraphProfileNode(GraphBaseNode):
    """represents a device node in the profile tree"""

    def __init__(self):
        super().__init__()

    def load(self, node: ProfileRootNode):
        profile = node.profile

        table = ReportTable(cellpadding=4)
        table.addField("Profile", os.path.basename(profile.profile_file) if profile and profile.profile_file else "n/a")
        self.setHtml(table.to_html())

        self.setBadgeColor(getGraphNodeColor(ProfileNodeType.Profile))
        self.set_name("Profile")


class GraphDeviceNode(GraphBaseNode):
    """represents a device node in the profile tree"""

    def __init__(self):
        super().__init__()


    def load(self, node: ProfileDeviceNode):
        """implemented by derived nodes based on what they need to show"""

        # widget = DeviceNodeWidget(data.device, self.view)
        # self.add_custom_widget(widget)
        device = node.device

        if hasattr(device, "to_html"):
            self.setHtml(device.to_html())
        else:
            data = {
                "Device Name": html.escape(device_profiles.device_label(device)),
                "Device GUID": device.device_id,
                "Device Type": DeviceType.to_display_name(device.device_type),
                "Enabled": device.enabled,
                "Virtual": device.is_virtual,
                "Axis Count": device.axis_count,
                "Button Count": device.button_count,
                "Hat Count": device.hat_count,
            }
            self.setData(data)

        self.setBadgeColor(getGraphNodeColor(ProfileNodeType.Device))
        self.set_name(f"Device {device_profiles.device_label(device)}")






class GraphInputItemNode(GraphBaseNode):
    """represents an input item node in the profile tree"""

    def __init__(self):

        c1 = GraphConnectionPoint(direction=GraphConnectionDirection.INPUT, name="Device", multi=False)
        c2 = GraphConnectionPoint(direction=GraphConnectionDirection.OUTPUT, name="Container", multi=True)
        super().__init__(inputs=c1, outputs=c2)

    def load(self, node: ProfileInputItemNode):
        """implemented by derived nodes based on what they need to show"""

        input_item = node.input_item


        if hasattr(input_item, "to_html"):
            self.setHtml(input_item.to_html())
        else:


            data = {}
            match input_item.input_type:
                case InputType.JoystickAxis:
                    device: DeviceSummary = input_item.device
                    data["Axis"] = html.escape(device.get_axis_name(input_item.input_id))
                case InputType.JoystickButton:
                    data["Button"] = html.escape(input_item.short_display_name)
                case InputType.StarCitizen:
                    data["Telemetry"] = input_item.short_display_name
                case InputType.JoystickHat:
                    data["Hat"] = input_item.input_id
                case InputType.Keyboard | InputType.KeyboardLatched:
                    item: KeyboardInputItem = input_item
                    key = item.key
                    data["Key"] = str(key)
                case InputType.State:
                    item: StateInputItem = input_item
                    data["State"] = item.key
                case InputType.Voice:
                    item: VoiceInputItem = input_item
                    command_string = "|".join(c.key for c in item.commands)
                    data["Commands:"] = command_string
            self.setData(data)

        self.set_name(f"Input {InputType.to_display_name(input_item.input_type)}")
        self.setBadgeColor(getGraphNodeColor(ProfileNodeType.Input))


class GraphContainerNode(GraphBaseNode):
    """represents a container node in the profile tree"""

    def __init__(self):
        c1 = GraphConnectionPoint(direction=GraphConnectionDirection.INPUT, name="Input", multi=False)
        c2 = GraphConnectionPoint(direction=GraphConnectionDirection.OUTPUT, name="Action", multi=True)
        super().__init__(inputs=c1, outputs=c2)

    def load(self, node: ProfileContainerNode):
        """implemented by derived nodes based on what they need to show"""

        container = node.container
        if hasattr(container, "to_html"):
            self.setHtml(container.to_html())
        else:
            data = {
                "Container Name": container.name,
                "Container ID": container.id,
                "Description": container.description,
                "Action Count": container.action_count,
                "Condition Count": container.condition_count,
            }
            self.setData(data)


        self.set_name(f"Container {container.name}")

        self.setBadgeColor(getGraphNodeColor(ProfileNodeType.Container))



class GraphActionSetNode(GraphBaseNode):
    """represents an action set node in the profile tree"""

    def __init__(self):
        c1 = GraphConnectionPoint(direction=GraphConnectionDirection.INPUT, name="Container", multi=False)
        c2 = GraphConnectionPoint(direction=GraphConnectionDirection.OUTPUT, name="Action Set", multi=True)
        super().__init__(inputs=c1, outputs=c2)

    def load(self, data: ProfileActionSetNode):
        """implemented by derived nodes based on what they need to show"""


        self.setData({
            "Action Set Name": f"Action Set [{data.action_set.index}]",
            "Action Set ID": data.action_set.id,
            "Action Set Index": f"{data.action_set.index}",
            "Description": data.action_set.description,
            "Action Count": f"{len(data.action_set)}",
        })
        self.set_name("Action Set")
        self.setBadgeColor(getGraphNodeColor(ProfileNodeType.ActionSet))

class GraphActionNode(GraphBaseNode):
    """represents an action node in the profile tree"""

    def __init__(self):
        c1 = GraphConnectionPoint(direction=GraphConnectionDirection.INPUT, name="ActionSet", multi=False)
        super().__init__(inputs=c1)

    def load(self, node: ProfileActionNode):
        """implemented by derived nodes based on what they need to show"""

        action = node.action
        if hasattr(action, "to_html"):
            self.setHtml(action.to_html())
        else:
            data = {
                "Action Name": action.name,
                "Action ID": action.id,
                "Description": action.display_name(),
            }
            self.setData(data)

        self.set_name(f"Action {action.name}")

        self.setBadgeColor(getGraphNodeColor(ProfileNodeType.Action))

class GraphInputTypeNode(GraphBaseNode):
    """represents an input type node in the profile tree"""

    def __init__(self):
        c1 = GraphConnectionPoint(direction=GraphConnectionDirection.INPUT, name="Mode", multi=False)
        c2 = GraphConnectionPoint(direction=GraphConnectionDirection.OUTPUT, name="Inputs", multi=True)
        super().__init__(inputs=c1, outputs=c2)

    def load(self, data: ProfileInputTypeNode):
        """implemented by derived nodes based on what they need to show"""

        self.setData({
            "Input Type": data.input_type.name,
        })
        self.set_name("Input Type")
        self.setBadgeColor(getGraphNodeColor(ProfileNodeType.InputType))

class GraphModeNode(GraphBaseNode):
    """represents a mode node in the profile tree"""

    def __init__(self):
        c1 = GraphConnectionPoint(direction=GraphConnectionDirection.INPUT, name="Profile", multi=False)
        c2 = GraphConnectionPoint(direction=GraphConnectionDirection.OUTPUT, name="Mode", multi=True)
        super().__init__(inputs=c1, outputs=c2)

    def load(self, mode: str):
        """implemented by derived nodes based on what they need to show"""

        table = ReportTable(cellpadding=4)
        table.addField("Name", mode)
        self.setHtml(table.to_html())

        self.set_name("Mode")
        self.setBadgeColor(getGraphNodeColor(ProfileNodeType.Mode))


class ProfileTreeDialogUI(BaseDialogUi):
    """dialog that renders the profile tree in a NodeGraphQt graph view"""

    def __init__(self, graph: ProfileGraph, parent=None):
        super().__init__(self.__class__.__name__, parent=parent)
        self._graph = graph
        self._node_graph = None
        self.main_layout = QtWidgets.QVBoxLayout(self)
        self.setWindowTitle("Profile Tree")
        self._node_map = {}  # map of profile nodes to graph nodes

        self._fallback_widget = QtWidgets.QLabel(
            "NodeGraphQt is not installed or unavailable. Install the optional 'nodegraphqt' package to view the profile tree."
        )
        self._fallback_widget.setWordWrap(True)
        self._fallback_widget.setVisible(False)
        self.main_layout.addWidget(self._fallback_widget)

        wm = gremlin.worker.WorkManager()
        try:
            wm.pushCursor()
            self._node_graph = NodeGraph()  # the node graph instance
            self._node_graph.set_layout_direction(LayoutDirectionEnum.HORIZONTAL.value)  # horizontal layout

            # registered example nodes.
            self._node_graph.register_nodes(
                [
                    GraphProfileNode,
                    GraphModeNode,
                    GraphInputTypeNode,
                    GraphDeviceNode,
                    GraphInputItemNode,
                    GraphContainerNode,
                    GraphActionNode,
                    GraphActionSetNode,
                ]
            )

            registered_types = self._node_graph.registered_nodes()
            syslog.info("Registered node types:")
            for node_type in registered_types:
                syslog.info(f"Registered node type: {node_type}")

            self._node_graph_widget = self._node_graph.widget
            self._node_graph.set_layout_direction(LayoutDirectionEnum.HORIZONTAL)
            self._node_graph_widget.setMinimumSize(700, 500)
            self.main_layout.addWidget(self._node_graph_widget)

            view = self._node_graph.viewer()

            view.setUpdatesEnabled(False)
            self._node_graph.scene().blockSignals(True)

            try:
                wm.pushCursor()
                self._build_tree()
            finally:
                syslog.info("pop cursor after building tree")
                wm.popCursor(True)

            # self.apply_networkx_layout(self._node_map)

            view.setUpdatesEnabled(True)
            self._node_graph.scene().blockSignals(False)

            # recompute size of each node
            for node in self._node_map.values():
                node.adjust_size_to_content()

            self._node_graph.auto_layout_nodes()
            self._node_graph.fit_to_selection()


        except Exception as exc:  # pragma: no cover - optional dependency may be missing
            syslog.warning(f"ProfileTreeDialogUI: unable to initialize NodeGraphQt: {exc}")
            self._fallback_widget.setVisible(True)
            close_button = QDataPushButton("Close")
            close_button.clicked.connect(self.close)
            self.main_layout.addWidget(getHContainer(close_button, left_stretch=True, auto_size=True, widget_only=True))

    # def apply_networkx_layout(self, node_map: dict, rankdir="LR", nodesep=0.8, ranksep=1.5, scale=100.0, padding=50, min_x_gap=100.0, min_y_gap=60.0):
    #     """
    #     Applies a Graphviz 'dot' layout to NodeGraphQt nodes.

    #     Parameters:
    #         node_map (dict): Mapping of {anytree_node: nodegraphqt_node}.
    #         rankdir (str): Layout direction ('LR' for Left-to-Right, 'TB' for Top-to-Bottom).
    #         nodesep (float): Minimum space between adjacent nodes in the same rank (in inches).
    #         ranksep (float): Minimum space between ranks/levels (in inches).
    #         scale (float): Multiplier to scale Graphviz inch units to Qt scene pixels.

    #     """
    #     G = nx.DiGraph()

    #     # Force Qt event loop / view update to ensure dimensions are accurate
    #     try:
    #         QtWidgets.QApplication.processEvents()
    #     except Exception:
    #         pass

    #     # Add nodes and edges from parent-child relationships
    #     for tree_node, qt_node in node_map.items():
    #         G.add_node(tree_node)
    #         width_px = qt_node.view.width + padding
    #         height_px = qt_node.view.height + padding

    #         # Convert pixels to inches for Graphviz (Graphviz uses 72 points/inches)
    #         width_in = width_px / 72.0
    #         height_in = height_px / 72.0

    #         G.nodes[tree_node]["width"] = width_in
    #         G.nodes[tree_node]["height"] = height_in
    #         G.nodes[tree_node]["fixedsize"] = "true"  # Force Graphviz to honor width/height

    #         if tree_node.parent and tree_node.parent in node_map:
    #             G.add_edge(tree_node.parent, tree_node)

    #     graphviz_args = f"-Grankdir={rankdir} -Gnodesep={nodesep} -Granksep={ranksep} -Goverlap=false"
    #     # Generate tree layout positions
    #     pos = nx.drawing.nx_agraph.graphviz_layout(G, prog="dot", args=graphviz_args)

    #     SCALE_FACTOR = 1.8
    #     scaled_positions = {}

    #     for tree_node, (x, y) in pos.items():
    #         scaled_positions[tree_node] = [x * SCALE_FACTOR, -y * SCALE_FACTOR]

    #     # 5. Iterative Collision Resolution Pass (Post-Graphviz Safety Net)
    #     # Adjust Y coordinates for nodes at the same rank level if bounding boxes collide
    #     nodes_by_rank = {}
    #     for tree_node, (x, y) in scaled_positions.items():
    #         # Group nodes by approximate X coordinate (same depth level)
    #         rank_key = round(x / 50.0) * 50
    #         nodes_by_rank.setdefault(rank_key, []).append(tree_node)

    #     for rank_x, rank_nodes in nodes_by_rank.items():
    #         # Sort nodes vertically
    #         rank_nodes.sort(key=lambda n: scaled_positions[n][1])

    #         for i in range(1, len(rank_nodes)):
    #             prev_node = rank_nodes[i - 1]
    #             curr_node = rank_nodes[i]

    #             prev_qt = node_map[prev_node]
    #             curr_qt = node_map[curr_node]

    #             prev_h = prev_qt.view.boundingRect().height() if hasattr(prev_qt, "view") else 100.0
    #             curr_h = curr_qt.view.boundingRect().height() if hasattr(curr_qt, "view") else 100.0

    #             prev_y = scaled_positions[prev_node][1]
    #             curr_y = scaled_positions[curr_node][1]

    #             # Required Y clearance between centers
    #             min_required_dist = (prev_h / 2.0) + (curr_h / 2.0) + min_y_gap

    #             if (curr_y - prev_y) < min_required_dist:
    #                 # Push current node and subsequent nodes down
    #                 shift = min_required_dist - (curr_y - prev_y)
    #                 scaled_positions[curr_node][1] += shift

    #     # Apply positions to NodeGraphQt nodes
    #     for tree_node, (x, y) in scaled_positions.items():
    #         qt_node = node_map[tree_node]
    #         qt_node.set_pos(x * (scale / 72.0), y * (scale / 72.0))

    def _has_target_type_in_branch(self, node, node_type: ProfileNodeType):
        """checks if a node type is in the tree"""
        if any(d.nodeType == node_type for d in node.descendants):
            return True
        if any(a.nodeType == node_type for a in [node] + list(node.ancestors)):
            return True

        return False

    def _has_target_leaf_in_branch(self, node, target_type):
        """
        Returns True if any leaf node in this node's subtree
        (or the node itself if it's a leaf) matches target_type.
        """
        # nodes = [leaf for leaf in node.leaves]
        # container_nodes = [leaf for leaf in node.leaves if isinstance(leaf, ProfileContainerNode)]
        action_nodes = [leaf for leaf in node.leaves if isinstance(leaf, ProfileActionNode)]
        has_action_nodes = len(action_nodes) > 0
        return has_action_nodes

    def _get_first_ancestor_of_type(self, node, target_type):
        """
        Traverses upward from node.parent to root and returns
        the first ancestor that matches target_type.
        Returns None if no matching ancestor is found.
        """
        for ancestor in reversed(node.ancestors):
            if isinstance(ancestor, target_type):
                return ancestor
        return None

    def _build_tree(self):
        if self._node_graph is None:
            return

        # self._node_graph.clear_session()

        # root_label = "Root"
        # root_node = self._node_graph.create_node("gex.nodes.GraphProfileNode", root_label)
        # root_node.set_pos(0, 0)
        # self._node_map[self._graph.root] = root_node

        # self._graph.dump()

        device_node = None # current device node
        mode_node = None # current mode node
        input_type_node = None # current input type node
        input_item_node = None # current input item node

        container_node = None # holds the active container node in the current branch
        container = None # current container
        action_set_count = 0 # number of action sets in the current container


        # traverse the tree
        for node in anytree.PreOrderIter(self._graph.root):
            # verify the branch ends with an action
            action_nodes = [leaf for leaf in node.leaves if isinstance(leaf, ProfileActionNode)]
            valid = len(action_nodes) > 0
            if not valid:
                # ignore branches without a container node defined to reduce the tree size
                continue

            parent = node.parent
            level = node.depth + 1

            # get the parent graph node
            graph_parent = self._node_map.get(parent) if parent is not None else None

            match node.nodeType:
                case ProfileNodeType.Profile:
                    instance = GraphProfileNode

                case ProfileNodeType.Device:
                    instance = GraphDeviceNode
                    device_node = node
                    mode_node = None
                    input_type_node = None
                    input_item_node = None


                case ProfileNodeType.Input:
                    instance = GraphInputItemNode

                    input_item_node = node

                    # reset tracking data with each new input
                    container_node = None
                    container = None
                    action_set_count = 0

                    # attach inputs direct to modes
                    graph_node = self._node_map.get(mode_node)
                    if graph_node:
                        graph_parent = graph_node

                    if not graph_parent:

                        parent_node : ProfileModeNode = self._get_first_ancestor_of_type(node, ProfileModeNode)
                        if parent_node:
                            parent_node = self._node_map.get(parent_node)
                            if parent_node:
                                graph_parent = parent_node



                case ProfileNodeType.Container:
                    container_node = node
                    container = node.container
                    action_set_count = len(container.action_sets)
                    parent_node = self._node_map.get(input_item_node)
                    if parent_node:
                        graph_parent = parent_node
                    instance = GraphContainerNode

                case ProfileNodeType.Action:
                    instance = GraphActionNode
                    # attach action directly to container if there is only one action set
                    if action_set_count == 1:
                        # attach action direct to container if only one action set
                        graph_node = self._node_map.get(container_node)
                        if graph_node:
                            graph_parent = graph_node

                case ProfileNodeType.ActionSet:
                    if action_set_count == 1:
                        # skip node creation for single action set nodes
                        continue
                    instance = GraphActionSetNode

                case ProfileNodeType.Mode:
                    # only display modes that have containers somewhere in their branch
                    if not self._has_target_type_in_branch(node, ProfileNodeType.Container):
                        continue
                    mode_node = node
                    input_type_node = None
                    graph_node = self._node_map.get(device_node)
                    if graph_node:
                        graph_parent = graph_node
                    instance = GraphModeNode

                case ProfileNodeType.InputType:
                    continue # skip creation of input type nodes
                    input_type_node = node
                    graph_parent = mode_node
                    instance = GraphInputTypeNode

                case _:
                    continue

            instance_name = instance.type_
            graph_child = self._node_graph.create_node(instance_name)


            if graph_parent is not None:
                # link the parent graph node to its child
                graph_parent.ensure_output(0)  # Ensure the first output port exists
                graph_child.ensure_input(0)  # Ensure the first input port exists
                graph_parent.output(0).connect_to(graph_child.input(0))
            # else:
            #     syslog.info(f"Warning: No parent graph node found for node [{node.nodeType.name}]")

            graph_child.level = level
            graph_child.position = node.parent.children.index(node) if parent is not None else 0
            graph_child.load(node)  # populate the node with the relevant node information

            # store a reference for lookup
            self._node_map[node] = graph_child

    def _apply_layout(self, node_map: dict):

        margin_x = 100  # spacing between nodes horizontally
        margin_y = 100  # spacing between nodes vertically

        self.compute_graph_layout(node_map, margin_x, margin_y)

    def compute_graph_layout(self, node_map: dict, margin_x: int = 40, margin_y: int = 40):
        """
        Computes and sets the x and y coordinates for a list of node objects.

        Layout Style: Left-to-Right
        - Each 'level' is arranged as a vertical column.
        - Each 'position' at a level spreads out horizontally.
        """

        nodes = node_map.values()
        if not nodes:
            return

        # 1. Group nodes by level, then sort by their vertical position index
        levels_map = {}
        for node in nodes:
            levels_map.setdefault(node.level, []).append(node)

        # Sort levels sequentially, and sort the nodes inside each level by position
        sorted_levels = sorted(levels_map.keys())
        for lvl in sorted_levels:
            levels_map[lvl].sort(key=lambda n: n.position)

        # 2. Track the cumulative X coordinate and column widths
        # Stores the maximum width found at each level to push the next level forward
        current_x = 0

        for lvl in sorted_levels:
            level_nodes: list[GraphBaseNode] = levels_map[lvl]

            max_node_width = 0
            current_y = 0  # Reset vertical tracking for the start of this column

            for node in level_nodes:
                # Fetch actual node dimensions from its underlying Qt view
                node_view = node._view
                node_width = node_view.boundingRect().width()
                node_height = node_view.boundingRect().height()

                # Assign calculated coordinates to the custom node object properties
                node.x = current_x
                node.y = current_y

                # Also apply it directly to the NodeGraphQt node view wrapper if needed:
                node.set_pos(current_x, current_y)

                # Advance Y downward for the next node in this level
                # Uses individual node's margin requirements
                current_y += node_height + margin_y

                # Keep track of the widest node in this column level
                if node_width > max_node_width:
                    max_node_width = node_width

            # Advance X rightward for the next column level using the widest node found
            # Employs the last processed node's horizontal margin setting
            if level_nodes:
                current_x += max_node_width + margin_x

    @staticmethod
    def _node_label(node) -> str:
        if node.nodeType == ProfileNodeType.Device:
            name = getattr(node, "device_name", None) or getattr(node, "name", None) or "Device"
            return f"Device: {name}"
        if node.nodeType == ProfileNodeType.Mode:
            return f"Mode: {getattr(node, 'name', 'Unknown')}"
        if node.nodeType == ProfileNodeType.InputType:
            input_type = getattr(node, "input_type", None)
            return f"Input Type: {input_type.name if input_type else 'Unknown'}"
        if node.nodeType == ProfileNodeType.Input:
            input_item = getattr(node, "input_item", None)
            display_name = getattr(input_item, "display_name", None)
            if display_name:
                return f"Input: {display_name}"
            return f"Input: {getattr(node, 'input_id', 'Unknown')}"
        if node.nodeType == ProfileNodeType.Container:
            container = getattr(node, "container", None)
            if container is not None:
                return f"Container: {getattr(container, 'name', container.__class__.__name__)}"
            return "Container"
        if node.nodeType == ProfileNodeType.Action:
            return "Action"
        if node.nodeType == ProfileNodeType.MergedAxis:
            return "Merged Axis"
        return str(node.nodeType).split(".")[-1]


class DeviceCopyDialogUI(QShowAtCursorDialog):
    def __init__(self, device_guid=None, parent=None):
        super().__init__(self.__class__.__name__, parent=parent)

        self.setWindowTitle("Device Assignment Copy")
        self.setWindowModality(QtCore.Qt.ApplicationModal)
        self.main_layout = QtWidgets.QVBoxLayout(self)

        warning_widget = QWarningWidget("This is an experimental feature.")
        self.main_layout.addWidget(warning_widget)

        self.source_device = gremlin.joystick_handling.getDevice(device_guid)
        if not self.source_device:
            syslog.error(f"Device copy: source [{device_guid}] device not found")
            self.close()

        self.device_selector = QDataComboBox()
        devices = gremlin.joystick_handling.all_joystick_devices()
        devices = [dev for dev in devices if dev.device_guid != self.source_device.device_guid and dev.device_type == self.source_device.device_type]

        if not devices:
            syslog.error("Device copy: no valid target devices found.")
            self.close()

        for device in devices:
            self.device_selector.addItem(device.name, device)

        self.target_device = self.device_selector.currentData()
        self.device_selector.currentIndexChanged.connect(self._device_changed)

        widget = getHContainer(["Target Device:", self.device_selector], widget_only=True)
        self.main_layout.addWidget(widget)

        self.main_layout.addWidget(QtWidgets.QWidget())  # separator
        ok_button_widget = QDataPushButton("Ok")
        ok_button_widget.clicked.connect(self._execute_cb)
        cancel_button_widget = QDataPushButton("Cancel")
        cancel_button_widget.clicked.connect(self._close_cb)
        button_container_widget = getHContainer([ok_button_widget, cancel_button_widget], left_stretch=True, widget_only=True, auto_size=True)

        self.main_layout.addWidget(button_container_widget)

    @QtCore.Slot()
    def _device_changed(self):
        self.target_device = self.device_selector.currentData()

    @QtCore.Slot()
    def _execute_cb(self):
        self.setResult(QtWidgets.QDialog.DialogCode.Accepted)
        self.close()

    @QtCore.Slot()
    def _close_cb(self):
        self.setResult(QtWidgets.QDialog.DialogCode.Rejected)
        self.close()


class DeviceRemapDialogUI(BaseDialogUi):
    """dialog box to handle a profile remap between like devices"""

    def __init__(self, graph: ProfileGraph, parent=None, device_guid=None):
        super().__init__(self.__class__.__name__, parent=parent)

        self._remap_map = {}  # map of profile device node ID to RemapData object holding the configured mapping information

        self.setWindowTitle("Device Remap Manager")
        # self.setModal(True)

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

        self.map_widget = QtWidgets.QWidget()
        self.map_layout = QtWidgets.QGridLayout(self.map_widget)

        self.scroll_layout.addWidget(self.map_widget)
        self.scroll_layout.addStretch()

        self._graph = graph

        # Add header information
        header_widget, layout = getHContainer(QtWidgets.QLabel("Joystick Device Mappings:"))

        ok_button_widget = QDataPushButton("Ok")
        ok_button_widget.clicked.connect(self._execute_cb)
        cancel_button_widget = QDataPushButton("Cancel")
        cancel_button_widget.clicked.connect(self._close_cb)
        button_container_widget, button_container_layout = getHContainer([ok_button_widget, cancel_button_widget], left_stretch=True, auto_size=True)

        profile_node = graph.root

        self.main_layout.addWidget(header_widget)
        self.main_layout.addWidget(self.scroll_area)
        self.main_layout.addWidget(button_container_widget)

        self._device_nodes, self._source_map = self._derive_source_device_data(profile_node, device_guid)

        self.update_ui(profile_node)

    @QtCore.Slot()
    def _execute_cb(self):
        if self.remap():
            self.close()

    @QtCore.Slot()
    def _close_cb(self):
        self.close()

    def closeEvent(self, event):

        # clear any remaining callbacks
        device_node: ProfileDeviceNode
        for device_node in self._device_nodes:
            device_node.enable_changed_callback = None

        return super().closeEvent(event)

    def _derive_source_device_data(self, profile_node: ProfileRootNode, device_guid=None):
        """looks at the profile tree to grab capabilities of the mapped input devices
        :param profile_node: root profile node
        :param device_guid: optional if limits the list to that specific device

        :returns (node_list, source_map[device_guid] = DeviceSummary of the source )

        """
        self._source_map = {}  # map of source devices keyed by device_guid -> DeviceSummary object
        device_node: ProfileDeviceNode
        mode_node: ProfileModeNode
        input_node: ProfileInputItemNode

        device_nodes = [node for node in profile_node.children if node.nodeType == ProfileNodeType.Device]

        if device_guid:
            # remap a single device
            device_id = gremlin.util.normalize_guid(device_guid) if not isinstance(device_guid, str) else device_guid
            device_nodes = [node for node in device_nodes if node.device_id == device_id]
        else:
            # remap all disconnected devices
            device_nodes = [node for node in device_nodes if not node.connected]

        source_map = {}
        for device_node in device_nodes:
            axis_set = set()
            button_set = set()
            hat_set = set()

            for mode_node in device_node.children:
                for input_node in mode_node.children:
                    input_id = input_node.input_id
                    match input_node.input_type:
                        case InputType.JoystickAxis:
                            axis_set.add(input_id)
                        case InputType.JoystickButton:
                            button_set.add(input_id)
                        case InputType.JoystickHat:
                            hat_set.add(input_id)

            source_device = DeviceSummary()
            source_device.axis_count = len(axis_set)
            source_device.button_count = len(button_set)
            source_device.hat_count = len(hat_set)
            source_device.name = device_node.device_name
            source_device.device_guid = device_node.device_guid
            source_device.device_type = device_node.device_type

            source_map[device_node.device_guid] = source_device

        return device_nodes, source_map

    def update_ui(self, profile_node):
        """populates the UI mapping for joysticks only - the other devices always map 1:1"""
        map_layout = self.map_layout
        clear_layout(map_layout)
        device_nodes = self._device_nodes
        row = 0

        self._target_device_type_map = {}
        self._target_device_guid_map = {}
        self._enabled_widget_map = {}  # holds the map of check boxes keyed by node

        device_node: ProfileDeviceNode

        select_all_widget = QDataPushButton("Select All")
        select_all_widget.clicked.connect(self._select_all)
        select_none_widget = QDataPushButton("Select None")
        select_none_widget.clicked.connect(self._select_none)

        widget = getHContainer([select_all_widget, select_none_widget], auto_size=True, widget_only=True)
        map_layout.addWidget(widget, row, 0, 1, 2, alignment=QtCore.Qt.AlignmentFlag.AlignLeft)
        map_layout.addWidget(QtWidgets.QLabel(""), row, 2)
        row += 1

        for device_node in device_nodes:
            if device_node.device_type in (DeviceType.Maestro, DeviceType.Joystick, DeviceType.SpaceMouse, DeviceType.VJoy):
                source_device: DeviceSummary = self._source_map[device_node.device_guid]

                enable_widget = QDataCheckbox("Enable", data=device_node)
                enable_widget.setToolTip("Enables remap")
                enable_widget.setChecked(device_node.enabled)
                enable_widget.clicked.connect(self._enabled_changed)
                self._enabled_widget_map[device_node] = enable_widget
                device_node.enable_changed_callback = self._enable_change_cb

                map_layout.addWidget(enable_widget, row, 0)
                row += 1

                source_device_name_widget = QDataLineEdit(device_node.device_name)
                source_device_name_widget.setReadOnly(True)

                source_device_guid_widget = QDataLineEdit(device_node.device_id)
                source_device_guid_widget.setReadOnly(True)

                source_device_type_widget = QDataLineEdit(device_node.device_type.name)
                source_device_type_widget.setReadOnly(True)

                target_device_list_widget = QDataComboBox(data=(source_device, device_node))
                self._populate_devices(target_device_list_widget, device_node)
                target_device: DeviceSummary = target_device_list_widget.currentData()

                target_id = target_device.device_id
                target_device_guid_widget = QDataLineEdit(target_id)
                target_device_guid_widget.setReadOnly(True)

                self._target_device_guid_map[device_node.id] = target_device_guid_widget

                target_device_type_widget = QDataLineEdit(target_device.device_type.name)
                target_device_type_widget.setReadOnly(True)
                self._target_device_type_map[device_node.id] = target_device_type_widget

                target_device_list_widget.currentIndexChanged.connect(self._target_device_changed)

                col = 0
                map_layout.addWidget(QtWidgets.QLabel("Source Device:"), row, col)
                col += 1
                map_layout.addWidget(source_device_name_widget, row, col)

                col += 1
                map_layout.addWidget(QtWidgets.QLabel("Target Device:"), row, col)
                col += 1
                map_layout.addWidget(target_device_list_widget, row, col)

                row += 1
                col = 0
                map_layout.addWidget(QtWidgets.QLabel("Source GUID:"), row, col)
                col += 1
                map_layout.addWidget(source_device_guid_widget, row, col)

                col += 1
                map_layout.addWidget(QtWidgets.QLabel("Target GUID:"), row, col)
                col += 1
                map_layout.addWidget(target_device_guid_widget, row, col)

                row += 1
                col = 0
                map_layout.addWidget(QtWidgets.QLabel("Source Type:"), row, col)
                col += 1
                map_layout.addWidget(source_device_type_widget, row, col)

                col += 1
                map_layout.addWidget(QtWidgets.QLabel("Target Type:"), row, col)
                col += 1
                map_layout.addWidget(target_device_type_widget, row, col)

                # row separator
                row += 1
                map_layout.addWidget(QtWidgets.QLabel(" "), row, 0)

                row += 1

    @QtCore.Slot()
    def _select_all(self):
        """deselects all mappings"""
        device_nodes = self._device_nodes
        for device in device_nodes:
            device.enabled = True

    @QtCore.Slot()
    def _select_none(self):
        """selects all mappings"""
        device_nodes = self._device_nodes
        for device in device_nodes:
            device.enabled = False

    def _enable_change_cb(self, device_node: ProfileDeviceNode):
        """callback when the device changes"""
        widget = self._enabled_widget_map[device_node]
        with QtCore.QSignalBlocker(widget):
            widget.setChecked(device_node.enabled)

    @QtCore.Slot(bool)
    def _enabled_changed(self, checked: bool):
        """individual mapping select for remap"""
        widget = self.sender()
        node = widget.data
        node.enabled = checked

    def _populate_devices(self, widget: QtWidgets.QComboBox, device_node: ProfileDeviceNode):
        """populates available devices to map to"""
        widget.clear()
        selected_index = None
        device_id = device_node.device_id
        match device_node.device_type:
            case DeviceType.Joystick | DeviceType.SpaceMouse:
                devices = gremlin.joystick_handling.all_joystick_devices()
                device: DeviceSummary
                for index, device in enumerate(devices):
                    widget.addItem(device.name, device)
                    if device.device_id == device_id:
                        selected_index = index

            case DeviceType.VJoy:
                devices = gremlin.joystick_handling.virtual_devices()
                device: DeviceSummary
                for index, device in enumerate(devices):
                    widget.addItem(device.name, device)
                    if device.device_id == device_id:
                        selected_index = index

            case DeviceType.Maestro:
                devices = gremlin.joystick_handling.maestro_devices()
                device: DeviceSummary
                for index, device in enumerate(devices):
                    widget.addItem(device.name, device)
                    if device.device_id == device_id:
                        selected_index = index

        if selected_index is not None:
            widget.setCurrentIndex(selected_index)

    @QtCore.Slot()
    def _target_device_changed(self):
        """target changed"""
        widget = self.sender()
        device_node: ProfileDeviceNode
        source_device: DeviceSummary
        source_device, device_node = widget.data
        target_device: DeviceSummary = widget.currentData()  # the device being mapped
        target_id = target_device.device_id
        _source_id = source_device.device_id
        node_id = device_node.id

        data = RemapData(source_device, target_device, device_node)
        self._remap_map[node_id] = data

        self._target_device_guid_map[node_id].setText(target_id)
        self._target_device_type_map[node_id].setText(target_device.device_type.name)

    def _merge_node(self, parent_node, node):
        """adds or merges a node recursively"""
        merge_node = None
        match node.nodeType:
            case ProfileNodeType.Mode:
                merge_node = next((n for n in parent_node.children if n.nodeType == ProfileNodeType.Mode and n.name == node.name), None)
            case ProfileNodeType.Input:
                merge_node = next((n for n in parent_node.children if n.nodeType == ProfileNodeType.Input and n.name == node.name), None)

        if merge_node:
            # merge node exists, re-use
            for child in node.children:
                self._merge_node(merge_node, child)
        else:
            # new node, just attach it
            node.parent = parent_node

    def _dump(self):
        """dumps the graph"""
        syslog.info("Profile Graph Tree:")
        root = self._graph.root
        if root:
            for pre, fill, node in anytree.RenderTree(root, style=anytree.AsciiStyle()):
                syslog.info(f"{pre}{node!s}")

    def _get_device_node(self, device_guid):
        return self._graph.get_device_node(device_guid)

    def remap(self) -> bool:

        data: RemapData
        has_changes = False
        self._dump()
        for data in self._remap_map.values():
            device_node = data.device_node
            if not device_node.enabled:
                # not enabled by the user - skip remap
                continue
            if data.source_device.device_guid != data.target_device.device_guid:
                # remap the device

                target_node = self._get_device_node(data.target_device.device_guid)
                source_node = self._get_device_node(data.source_device.device_guid)

                # merge the mode nodes
                for node in source_node.children:
                    self._merge_node(target_node, node)

                # remove the source node
                source_node.parent = None

                # device_node = data.device_node
                # device_node.device_name = data.target_device.name
                # device_node.device_id = data.target_device.device_id
                # device_node.device_guid = data.target_device.device_guid
                # device_node.device_type = data.target_device.device_type
                has_changes = True

        if has_changes:
            tmp_file = gremlin.util.getTemporaryFile(".xml")  # os.path.join(os.getenv("temp"), gremlin.util.get_guid() + ".xml")
            if self._graph.to_xml(tmp_file):
                # load it
                config = gremlin.config.Configuration()
                verbose = config.verbose_mode_extra and config.verbose
                if verbose:
                    gremlin.util.display_file(tmp_file)
                gremlin.shared_state.ui.registerTemporaryProfileLoadFile(tmp_file)
                el = gremlin.event_handler.EventListener()
                el.request_profile_reload.emit(tmp_file, True)

        return True


class ProfileDeviceNode(ProfileBaseNode):
    """device node"""

    def __init__(self, device: dinput.DeviceSummary = None, parent: ProfileRootNode = None):
        super().__init__(ProfileNodeType.Device)
        self.modes = []  # list of defined modes for this node
        self.parent = parent
        self._device = device
        self._enabled = True  # flag to enable/disable the mapping
        self.enable_changed_callback = None  # callback when the enabled changed flag changes - callback gets the node as a parameter callback(node)
        self.label = None

    def setModesFromProfileDevice(self, profile_device_node: gremlin.base_profile.ProfileDeviceNode, parent: ProfileRootNode = None):
        """builds mode nodes from a profile device"""
        self.children = ()  # clear children
        for profile_mode_node in profile_device_node.modes.values():
            ProfileModeNode.fromProfileMode(mode_node=profile_mode_node, parent=self)

    @property
    def registry(self):
        if self.parent:
            return self.parent.registry
        return None

    @property
    def enabled(self) -> bool:
        return self._enabled

    @enabled.setter
    def enabled(self, value: bool):
        if self._enabled != value:
            self._enabled = value
            if self.enable_changed_callback:
                self.enable_changed_callback(self)

    @property
    def device_name(self) -> str:
        if self._device:
            return self._device.name
        return None

    @device_name.setter
    def device_name(self, value: str):
        if self._device:
            self._device.name = value

    @property
    def device_id(self) -> str:
        if self._device:
            return self._device.device_id
        return None

    @device_id.setter
    def device_id(self, value: str):
        if self._device:
            self._device.device_id = value
            self._device.device_guid = gremlin.util.parse_guid(value)

    @property
    def device_guid(self) -> dinput.GUID:
        if self._device:
            return self._device.device_guid
        return None

    @device_guid.setter
    def device_guid(self, value: dinput.GUID):
        if self._device:
            self._device.device_guid = value
            self._device.device_id = str(value)

    @property
    def virtual(self) -> bool:
        return self._device.is_virtual

    @virtual.setter
    def virtual(self, value: bool):
        self._device.setVirtual(value)

    @property
    def device_type(self) -> DeviceType:
        if self._device is not None:
            return self._device.device_type
        return None

    @device_type.setter
    def device_type(self, value: DeviceType):
        if self._device:
            if value is None:
                pass
            self._device.device_type = value

    @property
    def connected(self) -> bool:
        """true if the device is connected"""
        return self._device.connected

    def remap(self, device: DeviceSummary):
        """changes the device to another device"""
        self._device = device

    def isDevice(self, device: DeviceSummary) -> bool:
        """returns true if the device is the same"""
        return self.device_guid == device.device_guid

    def from_xml(self, node: Element, data=None, extra_data=None):
        """Populates this device based on the xml data.

        :param node the xml node to parse to populate this device
        """

        device_name = node.get("name")
        device_guid_str = node.get("device-guid")
        device_guid = parse_guid(device_guid_str)
        # device_id = str(self.device_guid)

        dt = safe_read(node, "type", str, "")
        if not dt:
            dt = DeviceType.NotSet
        device_type = DeviceType.to_enum(dt)
        self._device = self._get_device(device_name, device_guid, device_type)

        if "label" in node.attrib:
            self.label = safe_read(node, "label", str, "")
        else:
            self.label = None
        # self.connected = gremlin.joystick_handling.is_device_connected(self.device_guid)

        self.modes = []

        # load modes
        child: Element
        for child in node.iterchildren(tag=etree.Element):
            mode_node = ProfileModeNode()
            mode_node.from_xml(child, data)
            mode_node.parent = self
            mode_name = mode_node.name

            if mode_name not in self.modes:
                self.modes.append(mode_name)

    def to_xml(self) -> Element:
        """Returns a XML node representing this device's contents.

        :return xml node of this device's contents
        """
        device_type = self.device_type
        if device_type is None:
            device_type = DeviceType.Joystick
        node_tag = "device" if device_type != DeviceType.VJoy else "vjoy-device"
        node = etree.Element(node_tag)
        node.set("name", safe_format(self.device_name, str))
        if self.label:
            node.set("label", self.label)
        node.set("device-guid", write_guid(self.device_guid))
        device_type = DeviceType.to_string(device_type)

        node.set("type", device_type)

        for mode_node in self.children:
            node.append(mode_node.to_xml())
        return node

    def _get_device(self, device_name: str, device_guid: dinput.GUID, device_type: DeviceType = DeviceType.Joystick):
        """gets an existing device or creates a new device"""
        device = gremlin.joystick_handling.getDevice(device_guid) if device_guid else None
        if not device:
            # create a fake device
            device = DeviceSummary()
            device.device_guid = device_guid
            device.device_id = gremlin.util.normalize_guid(device_guid)
            device.name = device_name
            assert device_type is not None, "Invalid device type provided"
            device.device_type = device_type
            # default to max DInput as we don't know the capabilities
            device.axis_count = 8
            device.axis_names = gremlin.joystick_handling.AxisNames.joystick_linear_axis_names
            device.axismap_list = {}
            for i in range(device.axis_count):
                am = dinput.AxisMap()
                am.axis_index = i + 1
                am.linear_index = i + 1
                device.axismap_list[i] = am
            device.button_count = 128
            device.hat_count = 4
            if device_type == DeviceType.SpaceMouse:
                device.set_space_mouse_layout(128)
            device.input_enabled = True  # enable as input
            device._connected = False
        if device.device_type is None:
            device.device_type = DeviceType.Joystick
        assert device.device_type is not None
        return device

    @property
    def device(self) -> DeviceSummary:
        return self._device

    @device.setter
    def device(self, value: DeviceSummary):
        assert value is not None and value.device_type is not None, "Invalid device"
        self._device = value

    def __str__(self):
        return f"{self.nodeType.name}: device: {self.device_name} id: {self.device_id} virtual: {self.virtual} remap enabled: {self.enabled}"


class ProfileInputTypeNode(ProfileBaseNode):
    """input type for the profile graph"""

    def __init__(self, input_type: InputType = InputType.NotSet, parent: ProfileModeNode = None):
        super().__init__(ProfileNodeType.InputType)
        self.input_type = input_type
        self.parent: ProfileModeNode = parent

    def __str__(self):
        return f"{self.nodeType.name}: input type: {self.input_type.name if self.input_type else 'n/a'}"

    def from_xml(self, node: Element, data=None, extra_data=None):
        value = safe_read(node, "input-type", int, 0)
        self.input_type = InputType(value)
        device_node = self.parent.deviceNode
        for child in node.iterchildren(tag=etree.Element):
            input_node = ProfileInputItemNode(device_node=device_node, parent=self)
            input_node.from_xml(child, data, extra_data)

    def to_xml(self) -> Element:
        node = Element("input-type")
        node.set("input-type", safe_format(self.input_type.value, int))
        node.set("name", self.input_type.name)

        child: ProfileInputItemNode
        for child in self:
            child_node = child.to_xml()
            node.append(child_node)

        return node


class ProfileModeNode(ProfileBaseNode):
    """mode node"""

    def __init__(self, mode_name=None, inherit=None, parent: ProfileDeviceNode = None):
        super().__init__(ProfileNodeType.Mode)

        assert isinstance(mode_name, str) if mode_name is not None else True, "invalid mode name"
        assert isinstance(inherit, (bool, str)) if inherit is not None else True, "invalid inherit mode"
        self.name = mode_name  # mode name
        self.inherit = inherit

        if parent:
            self.parent = parent
        self.id = gremlin.util.get_guid()

    @staticmethod
    def fromProfileMode(mode_node: gremlin.base_profile.ProfileModeNode, parent: ProfileDeviceNode = None):
        """reads a profile mode node into the graph"""
        node = ProfileModeNode(mode_name=mode_node.name, inherit=mode_node.inherit)
        node.id = mode_node.id

        for input_type in mode_node._config:
            input_type_node = ProfileInputTypeNode(input_type, node)
            for input_id in mode_node._config[input_type]:
                input_item = mode_node._config[input_type][input_id]
                if input_item:
                    input_item_node = ProfileInputItemNode(parent, input_type_node, input_item)
                    input_item_node.input_item = input_item

        if parent:
            node.parent = parent
        return node

    # @property
    # def name(self) -> str:
    #     return self._name

    # @name.setter
    # def name(self, value: str):
    #     if value != "Default":
    #         pass
    #     self._name = value

    @property
    def parentMode(self) -> ProfileModeNode:
        """parent mode if this mode is inherited"""
        if self.inherit:
            device_node = self.parent
            for child in device_node:
                if isinstance(child, ProfileModeNode) and child.name == self.inherit:
                    return child
        return None

    @property
    def deviceNode(self) -> ProfileDeviceNode:
        return self.parent

    @property
    def registry(self):
        if self.parent:
            return self.parent.registry
        return None

    def from_xml(self, node: Element, data=None, extra_data=None):
        """Parses the XML mode data.

        :param node XML node to parse
        """
        assert "name" in node.attrib, f"invalid xml - missing name attribute - offending line: {node.sourceline}"

        name = html.unescape(node.get("name"))
        name = name.strip()
        self.name = name

        if "inherit" in node.attrib:
            self.inherit = html.unescape(node.get("inherit"))

        if "guid" in node.attrib:
            self.id = node.get("guid")

        if self.parent:
            child: Element
            for child in node.iterchildren(tag=etree.Element):
                # input types
                type_node = ProfileInputTypeNode(parent=self)
                type_node.from_xml(child, data, extra_data)

    def to_xml(self) -> Element:
        """Generates XML code for this DeviceConfiguration.

        :return XML node representing this object's data
        """
        node = etree.Element("mode")
        node.set("name", html.escape(self.name))
        if self.inherit is not None:
            node.set("inherit", html.escape(self.inherit))
        node.set("guid", self.id)  # unique mode ID

        child: ProfileInputTypeNode
        for child in self:
            child_node = child.to_xml()
            node.append(child_node)
        return node

    def __str__(self):
        mode_name = gremlin.shared_state.translateMode(self.name)
        return f"{self.nodeType.name}: mode: [{mode_name}] parent mode: [{self.inherit if self.inherit else 'n/a'}]"


class ProfileInputItemNode(ProfileBaseNode):
    """input node - represents an input for a device"""

    def __init__(self, device_node: ProfileDeviceNode, parent: ProfileInputTypeNode, input_item: gremlin.input_item.InputItem = None):
        super().__init__(ProfileNodeType.Input)
        assert device_node is not None, "device node must be provided"
        self.device_node = device_node  # link to the device node this input belongs to

        self.input_type: InputType = InputType.NotSet  # input type
        self.input_id = None  # input id, numeric for a joystick or button, or an object for a keyboard, MIDI, OSC item
        self._calibration = None  # calibration data if the input has calibration data
        self.curve_data = None  # curve data if the input is curved
        self.always_execute = False
        self.parent = parent
        self.input_entry = None  # the identifier
        self._input_item = input_item  # the profile input item

        if device_node.device_type == DeviceType.ModeControl:
            # create the special input item

            profile = gremlin.shared_state.current_profile
            device_modes = profile.get_device_modes(gremlin.shared_state.mode_tab_guid, DeviceType.ModeControl, DeviceType.to_string(DeviceType.ModeControl))

            current_mode = gremlin.shared_state.edit_mode
            mode_object = device_modes.ensure_mode_exists(current_mode)

            self._input_item = gremlin.input_item.InputItem(mode_node=mode_object, input_type=InputType.ModeControl)
            self._input_item.setDeviceType(DeviceType.ModeControl)
            self._input_item.setInputId(0)

        if input_item is not None:
            for container in input_item.containers:
                container_node = ProfileContainerNode(parent=self, container=container)
                container_node.container = container

    @property
    def input_item(self) -> gremlin.input_item.InputItem:
        if self._input_item is None:
            registry = self.device_node.registry
            self._input_item = registry.getInputItem(device_guid=self.device_guid, input_type=self.input_type, input_id=self.input_id)
        return self._input_item

    @input_item.setter
    def input_item(self, value: gremlin.input_item.InputItem):

        self._input_item = value

    @property
    def device_guid(self):
        """device guid"""
        if self.device_node:
            return self.device_node.device_guid
        return None

    @property
    def message_key(self):
        # joystick inputs only - returns id of axis or button
        return self._input_id

    def callbackKey(self):
        """callback key unique to the input type, input id"""
        return (self.device_guid, self.input_type, self.input_id)

    @property
    def hasCalibration(self):
        """for axis input devices, returns True if the device has an active calibration"""
        return self._calibration is not None and self._calibration.hasData

    @property
    def calibration(self):
        """for axis input devices, returns the calibration data"""
        return self._calibration

    def from_xml(self, node: Element, data=None, extra_data=None):
        """reads an input node"""
        import gremlin.ui.octavi_device

        self.input_type = InputType.to_enum(node.tag)
        self.description = html.unescape(safe_read(node, "description", str, ""))
        self.always_execute = read_bool(node, "always-execute", False)

        container_plugins = gremlin.plugin_manager.ContainerPlugins()
        container_tag_map = container_plugins.tag_map

        mode_object = gremlin.base_profile.get_mode_object(node, extra_data)
        assert mode_object is not None, "Unable to derive mode object"

        input_entry = None
        if self.input_type in (InputType.KeyboardLatched, InputType.Keyboard):
            from gremlin.keyboard import Key
            from gremlin.ui.keyboard_device import KeyboardInputItem

            input_entry = KeyboardInputItem(mode_object)

            if "id" in node.attrib and node.tag == "key":
                # legacy format
                scan_code = safe_read(node, "id", int, 0)
                key = Key(scan_code=scan_code, is_extended=False, is_mouse=False)
                input_entry.key = key
            else:
                # see if old style keyboard entry
                if "extended" in node.attrib:
                    scan_code = self.input_id
                    is_extended = read_bool(node, "extended", False)
                    is_mouse = safe_read(node, "mouse", bool, False)
                    key = Key(scan_code=scan_code, is_extended=is_extended, is_mouse=is_mouse)
                    input_entry.key = key
                    for child in node:
                        if child.tag == "latched":
                            latched_key = Key(scan_code=safe_read(child, "id", int, 0), is_extended=read_bool(child, "extended"))
                            if latched_key not in key.latched_keys:
                                key.latched_keys.append(latched_key)
                else:
                    # new style
                    for child in node:
                        if child.tag == "input":
                            input_entry.parse_xml(child, input_entry)
                            break
            self.input_type = InputType.KeyboardLatched  # force new input type
            # syslog.info(f"Loaded key input: {input_item.display_name}")

            self.input_id = input_entry

        elif self.input_type == InputType.Midi:
            # midi data
            from gremlin.ui.midi_device import MidiInputItem

            midi_input_item = MidiInputItem(mode_object)
            for child in node:
                if child.tag == "input":
                    midi_input_item.parse_xml(child, midi_input_item)
            self.input_id = midi_input_item

        elif self.input_type == InputType.OpenSoundControl:
            # OSC data
            from gremlin.ui.osc_device import OscInputItem

            osc_input_item = OscInputItem(mode_object)
            for child in node:
                if child.tag == "input":
                    osc_input_item.parse_xml(child, osc_input_item)
            self.input_id = osc_input_item

        elif self.input_type == InputType.StreamDeck:
            from gremlin.ui.streamdeck_device import StreamDeckInputItem

            sd_input_item = StreamDeckInputItem(mode_object)
            for child in node:
                if child.tag == "input":
                    sd_input_item.parse_xml(child, sd_input_item)
            if node.tag == "input":
                sd_input_item.parse_xml(node, sd_input_item)
            self.input_id = sd_input_item

        elif self.input_type == InputType.OverlayButton:
            from gremlin.ui.obs_overlay.overlay_input import OverlayInputItem

            overlay_item = OverlayInputItem(mode_object)
            for child in node:
                if child.tag in ("input", "overlay"):
                    overlay_item.parse_xml(child, overlay_item)
            if node.tag in ("input", "overlay"):
                overlay_item.parse_xml(node, overlay_item)
            self.input_id = overlay_item

        elif self.input_type == InputType.ModeControl:
            # mode control entries - input id is the only item we need
            self.is_axis = False
            self.input_id = safe_read(node, "id", int, 0)

        elif self.input_type == InputType.JoystickAxis:
            # check for curve data
            for child in node.iterchildren(tag=etree.Element):
                if gremlin.input_item._is_curve_tag(child.tag):
                    self.curve_data = gremlin.curve_handler.AxisCurveData()
                    self.curve_data._parse_xml(child)
                    self.curve_data.calibration = gremlin.ui.axis_calibration.CalibrationManager().getCalibration(self.device_guid, self.input_id)
                    break
            if "id" in node.attrib:
                str_id = node.get("id")
                if not str_id.isnumeric():
                    self.input_id = gremlin.base_classes.SpecialInputItem(str_id)
                else:
                    self.input_id = safe_read(node, "id", int, 0)
            self.is_axis = True

        elif self.input_type in (InputType.JoystickButton, InputType.JoystickHat, InputType.StarCitizen):
            if "id" in node.attrib:
                str_id = node.get("id")
                if not str_id.isnumeric():
                    self.input_id = gremlin.base_classes.SpecialInputItem(str_id)
                else:
                    self.input_id = safe_read(node, "id", int, 0)
        elif self.input_type == InputType.ModeControl:
            # special mode
            if "id" in node.attrib:
                self.input_id = safe_read(node, "id", int, 0)
        elif self.input_type == InputType.OctaviIfr1:
            if "id" in node.attrib:
                button = safe_read(node, "id", int, 0)
                button = gremlin.ui.octavi_device.OctaviButton(button)
                self.input_id = button

        registry = gremlin.base_profile.ProfileRegistry()
        if not self.input_item:
            input_item = registry.getInputItem(self.device_guid, self.input_type, self.input_id)
            self.input_item = input_item
        else:
            input_item = self.input_item

        # add container nodes to the input node
        child: Element
        for child in node.iterchildren(tag=etree.Element):
            if child.tag in ("latched", "input", "keylatched") or gremlin.input_item._is_curve_tag(child.tag):
                # not a container
                continue
            if "type" not in child.attrib:
                syslog.error(f"XML {node.tag} is missing container 'type' attribute")
                continue
            container_type = child.get("type")
            if container_type not in container_tag_map:
                syslog.warning(f"Unknown container type used: {container_type}")
                continue

            container_node = ProfileContainerNode(parent=self)
            container_node.from_xml(child, input_item)

    def to_xml(self):
        """Generates a XML node representing this object's data.

        :return XML node representing this object
        """
        from gremlin.keyboard import Key

        node = etree.Element(InputType.to_string(self.input_type))

        if self.input_type in (InputType.Keyboard, InputType.KeyboardLatched):
            if self.input_id is None:
                node.set("id", "0")
                node.set("extended", safe_format(False, bool))
            elif isinstance(self.input_id, Key):
                # keyboard key item
                key: Key
                key = self.input_id
                node.set("id", safe_format(key.scan_code, int))
                node.set("extended", safe_format(key.is_extended, bool))
                for latched_key in key.latched_keys:
                    # latched keys
                    child = etree.Element("latched")
                    child.set("id", safe_format(latched_key.scan_code, int))
                    child.set("extended", safe_format(latched_key.is_extended, bool))
                    node.append(child)
            elif hasattr(self.input_id, "to_xml"):
                child = self.input_id.to_xml()
                node.append(child)
            elif isinstance(self.input_id, tuple) and len(self.input_id) >= 2:
                node.set("id", safe_format(self.input_id[0], int))
                node.set("extended", safe_format(self.input_id[1], bool))
            else:
                node.set("id", "0")
                node.set("extended", safe_format(False, bool))
        elif self.input_type in (InputType.Midi, InputType.OpenSoundControl):
            # write midi or OSC nodes
            child = self.input_id.to_xml()
            node.append(child)
        else:
            node.set("id", safe_format(self.input_id, int))

        if self.curve_data is not None:
            curve_node = self.curve_data._generate_xml()
            node.append(curve_node)

        if self.always_execute:
            node.set("always-execute", "True")

        if self.description:
            node.set("description", html.escape(safe_format(self._description, str)))
        else:
            node.set("description", "")

        # process child nodes
        for child in self.children:
            child_node = child.to_xml()
            node.append(child_node)
        return node

    def __str__(self):

        container_nodes = [node for node in self.children if node.nodeType == ProfileNodeType.Container]
        container_stub = f"{len(container_nodes)}"
        return f"{self.nodeType.name}: input item: [{self.input_item.display_name}] containers: {container_stub} "


class ProfileContainerNode(ProfileBaseNode):
    """container node"""

    def __init__(self, parent=None, container: AbstractContainer = None):
        super().__init__(ProfileNodeType.Container)
        self.container = container
        self.parent = parent

        if container is not None:
            for action_set in container.action_sets:
                action_set_node = ProfileActionSetNode(action_set, parent=self)

    def from_xml(self, node: Element, data=None, extra_data=None):
        """reads container data from the profile xml"""
        container_type = node.get("type")

        input_node: ProfileInputItemNode = self.parent

        container_plugins = gremlin.plugin_manager.ContainerPlugins()
        container_tag_map = container_plugins.tag_map
        container = container_tag_map[container_type](self)
        container.from_xml(node, data)

        if hasattr(container, "action_model"):
            container.action_model = input_node.input_item.containers
        container_plugins.set_container_data(self, container)
        self.container = container

        # container actions
        count = len(container.action_sets)
        if count == 1:
            # go direct to actions
            action_set = container.action_sets[0]
            for action in action_set.actions:
                action_node = ProfileActionNode(action, parent=self)

        else:
            # multiple action sets
            for action_set in container.action_sets:
                action_set_node = ProfileActionSetNode(action_set, parent=self)

    def to_xml(self) -> Element:
        if self.container:
            return self.container.to_xml()

    def __str__(self):
        return f"{self.nodeType.name}: {self.container!s}"


class ProfileActionSetNode(ProfileBaseNode):
    """action set node"""

    def __init__(self, action_set: ActionSet, parent=None):
        super().__init__(ProfileNodeType.ActionSet)
        self.action_set = action_set
        self.parent = parent

        if self.action_set is not None:
            for action in self.action_set:
                action_node = ProfileActionNode(action, parent=self)

    def setActionSet(self, action_set: ActionSet):
        self.action_set = action_set

        for action in self.action_set:
            action_node = ProfileActionNode(action, parent=self)

    def from_xml(self, node: Element, data=None, extra_data=None):
        """reads action set data from the profile xml"""
        action_set_type = node.get("type")

        action_plugins = gremlin.plugin_manager.ActionPlugins()
        action_tag_map = action_plugins.tag_map
        action_set = action_tag_map[action_set_type](self)
        action_set.from_xml(node, data)

        self.action_set = action_set
        for action in self.action_set.actions:
            action_node = ProfileActionNode(action, parent=self)
            self.append(action_node)

    def to_xml(self) -> Element:
        if self.action_set:
            return self.action_set.to_xml()

    def __str__(self):
        return f"{self.nodeType.name}: {self.action_set!s}"


class ProfileActionNode(ProfileBaseNode):
    """action node"""

    def __init__(self, action: AbstractAction = None, parent=None):
        super().__init__(ProfileNodeType.Action)
        self.parent = parent
        self.setAction(action)

    def setAction(self, action: AbstractAction):
        self.action = action

    def from_xml(self, node: Element, data=None, extra_data=None):
        """reads action data from the profile xml"""
        action_type = node.get("type")

        action_plugins = gremlin.plugin_manager.ActionPlugins()
        action_tag_map = action_plugins.tag_map
        action = action_tag_map[action_type](self)
        action.from_xml(node, data)

        self.action = action

    def to_xml(self) -> Element:
        if self.action:
            return self.action.to_xml()

    def __str__(self):
        return f"{self.nodeType.name}: {self.action!s}"


class ProfileMergedAxisNode(ProfileBaseNode):
    """device node"""

    def __init__(self, parent=None):
        super().__init__(ProfileNodeType.MergedAxis)
        self.entry = None
        self.parent = parent

    def from_xml(self, node, data=None, extra_data=None):
        entry = {"mode": node.get("mode", None), "operation": gremlin.types.MergeAxisOperation.to_enum(safe_read(node, "operation", str, "average"))}
        tag = "vjoy"
        n = node.find(tag)
        if n is not None and "vjoy_id" in n.attrib and "axis_id" in n.attrib:
            entry[tag] = {
                "vjoy_id": safe_read(n, "vjoy-id", int, 1),
                "axis_id": safe_read(n, "axis-id", int, 1),
            }
        for tag in ["lower", "upper"]:
            n = node.find(tag)
            if n is not None and "device_guid" in n.attrib and "axis_id" in n.attrib:
                entry[tag] = {"device_guid": parse_guid(safe_read(n, "device-guid", str, "")), "axis_id": safe_read(n, "axis-id", int, 1)}

        self.entry = entry

    def to_xml(self):
        entry = self.entry
        node = etree.Element("merge-axis")
        if entry:
            node.set("mode", safe_format(entry["mode"], str))
            node.set("operation", safe_format(gremlin.types.MergeAxisOperation.to_string(entry["operation"]), str))
            for tag in ["vjoy"]:
                sub_node = etree.Element(tag)
                sub_node.set("vjoy-id", safe_format(entry[tag]["vjoy_id"], int))
                sub_node.set("axis-id", safe_format(entry[tag]["axis_id"], int))
                node.append(sub_node)
            for tag in ["lower", "upper"]:
                sub_node = etree.Element(tag)
                sub_node.set("device-guid", write_guid(entry[tag]["device_guid"]))
                sub_node.set("axis-id", safe_format(entry[tag]["axis_id"], int))
                node.append(sub_node)

        return node

    def __str__(self):
        return f"{self.nodeType.name}"


class ProfileGraph:
    """holds the profile graph"""

    def __init__(self):
        self._root = ProfileRootNode()
        self._source_xml = None  # source XML loaded
        self._remap_prompt_issued = False

    def getNodes(self) -> list[ProfileBaseNode]:
        """gets all nodes in the profile graph"""
        return list(anytree.PreOrderIter(self._root))

    def getModeList(self) -> list[str]:
        """gets the list of defined modes in the profile"""
        return list(self._root._graph_modes.keys())

    def getModeNode(self, mode_name) -> ProfileModeNode:
        """gets the profile graph mode for the specific mode ="""
        if mode_name in self._root._graph_modes:
            return self._root._graph_modes[mode_name]
        return None  # not found

    def set_mode_parent(self, name: str, parent_name: str | None):
        """Keep edited definitions available when the profile rebuilds its mode tree."""
        modes = self._root._graph_modes
        if name not in modes:
            modes[name] = ProfileModeNode()
            modes[name].name = name
        mode = modes[name]
        mode.inherit = parent_name
        mode.parent = modes.get(parent_name)

    def rename_mode(self, old_mode: str, new_mode: str):
        """Update the cached mode definitions used when reloading the mode tree."""
        modes = self._root._graph_modes
        if old_mode in modes:
            mode = modes.pop(old_mode)
            mode.name = new_mode
            modes[new_mode] = mode
        for mode in modes.values():
            if mode.inherit == old_mode:
                mode.inherit = new_mode

    def remove_mode(self, name: str, parent_name: str | None):
        """Drop a cached mode definition and retain its children's inheritance."""
        modes = self._root._graph_modes
        removed = modes.pop(name, None)
        if removed is not None:
            removed.parent = None
        for mode in modes.values():
            if mode.inherit == name:
                mode.inherit = parent_name
                mode.parent = modes.get(parent_name)

    def get_device_node(self, device_guid) -> ProfileDeviceNode:
        """gets the profile device node for the given device_guid, None if not found"""
        device_id = gremlin.util.normalize_guid(device_guid) if not isinstance(device_guid, str) else device_guid
        return next((node for node in self._root.children if node.nodeType == ProfileNodeType.Device and node.device_id == device_id), None)

    def dump(self):
        """dumps the graph"""
        syslog.info("Profile Graph Tree:")
        root = self._root
        if root:
            for pre, fill, node in anytree.RenderTree(root, style=anytree.AsciiStyle()):
                syslog.info(f"{pre}{node!s}")

    def from_xml(self, source_xml: str, data=None, fname_is_xml: bool = False, *, profile_xml=None, root=None):
        """Read the graph from a parsed profile root or an XML source."""
        if root is None:
            from gremlin.profile import parse_profile_xml

            parser = etree.XMLParser(remove_comments=True, remove_blank_text=True)
            xml_source = profile_xml if profile_xml is not None else source_xml
            tree = parse_profile_xml(xml_source, parser, from_memory=fname_is_xml or profile_xml is not None)
            root = tree.getroot()

        # self._root = ProfileRootNode(source_xml) # root node
        self._root.from_xml(root, data)

        self._source_xml = source_xml
        verbose = gremlin.config.Configuration().verbose_mode_device

        # add detected devices
        device: dinput.DeviceSummary
        active_devices = gremlin.joystick_handling.all_joystick_devices()

        for device in active_devices:
            if not self.get_device_node(device.device_guid):
                ProfileDeviceNode(device=device, parent=self._root)

        if verbose:
            self.dump()

        # # prompt for mapping if a device is not found

        _config = gremlin.config.Configuration()

    @staticmethod
    def fromProfile(profile: gremlin.base_profile.Profile):
        """creates a profile graph from a profile"""
        graph = ProfileGraph()
        root = graph.root
        for device_guid, profile_device_node in profile.devices.items():
            device = gremlin.joystick_handling.getDevice(device_guid)
            if device:
                node = ProfileDeviceNode(device, parent=root)
                node.setModesFromProfileDevice(profile_device_node)
                # graph.dump()
                # pass
        return graph

    def to_xml(self, target_xml: str) -> bool:
        """writes the profile graph to XML"""
        root = self._root.to_xml()
        # strip singleton devices that have no nodes
        device_nodes = root.xpath("//device")
        remove_nodes = []
        for node in device_nodes:
            children = node.getchildren()
            if not len(children):
                remove_nodes.append(node)

        for node in remove_nodes:
            node.getparent().remove(node)

        try:
            # save the file
            tree = etree.ElementTree(root)
            tree.write(target_xml, pretty_print=True, xml_declaration=True, encoding="utf-8")
            return True
        except Exception as err:
            syslog.error(f"ProfileGraph: unable to create XML: {target_xml}: {err}")
        return False

    def has_unknowns(self) -> bool:
        """true if the loaded profile has one or more joystick devices that aren't currently connected"""

        # get devices
        device_nodes = [node for node in self._root.children if node.nodeType == ProfileNodeType.Device]
        device_guids = [node.device_guid for node in device_nodes if node.device_type in (DeviceType.Joystick, DeviceType.SpaceMouse)]
        for device_guid in device_guids:
            info = gremlin.joystick_handling.getDevice(device_guid)
            if not info:
                return True
        return False

    def joystick_devices(self) -> list[DeviceSummary]:
        """gets a list of joystick devices defined in the profile"""
        device_nodes = [node for node in self._root.children if node.nodeType == ProfileNodeType.Device]
        device_list = [
            node.device for node in device_nodes
            if node.device_type in (DeviceType.Maestro, DeviceType.Joystick, DeviceType.SpaceMouse, DeviceType.VJoy) and not node.device.disabled
        ]
        return device_list

    def remap(self):
        """show the remap dialog"""
        dialog = DeviceRemapDialogUI(self)
        gremlin.util.centerDialog(dialog)
        dialog.exec()

    def show_tree_dialog(self, parent=None):
        """show the profile tree in a NodeGraphQt view"""
        profile = gremlin.shared_state.current_profile
        graph = gremlin.profile_graph.ProfileGraph.fromProfile(profile)
        dialog = ProfileTreeDialogUI(graph, parent=parent)
        gremlin.util.centerDialog(dialog)
        dialog.exec()

    @property
    def root(self):
        """root node"""
        return self._root

    def __str__(self):
        return "profile root"
