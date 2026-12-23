# Copyright (C) 2026 EMCS (Gremlin Ex (GEX) contributions)
# Module created by Lolo350 for GremlinEx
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

from __future__ import annotations

import math
import os

from PySide6 import QtCore, QtGui, QtWidgets
from shiboken6 import Shiboken

import gremlin.config
import gremlin.event_handler
import gremlin.shared_state
import gremlin.ui.ui_common
import gremlin.util
from gremlin.ui.ui_common import (
    Buttons,
    Color,
    Icons,
    QDataComboBox,
    QDataLineEdit,
    QDataPushButton,
    QDataRadioButton,
    QDataRadioButtonGroup,
    QHeaderLabel,
    QHorizontalLine,
    QIconPushButton,
    QInfoBox,
    QStepTile,
    getFlowContainer,
    getHContainer,
)

from .images import (
    apply_image_to_item,
    clipboard_has_image,
    import_image_file,
    local_image_path_from_mime,
    qimage_from_clipboard,
    qimage_from_mime,
    save_qimage,
)
from .inspector import OverlayInspector, button_callback
from .model import (
    ANNUNCIATOR_GRID_LIMIT,
    DEFAULT_SIZES,
    PALETTE_GROUPS,
    WEB_COMPONENTS,
    WIDGET_PRESETS,
    annunciator_grid_items,
    SQUARE_BUTTON_TYPES,
    OverlayScene,
    is_interactive_overlay,
    is_websocket_mode,
    normalize_background_mode,
    overlay_path_for_profile,
    profile_display_name,
    profile_xml_path,
    widget_is_locked,
)
from .overlay_package import PACKAGE_FILTER, PACKAGE_SUFFIX, PackageImport, export_package, read_package, review_import
from .overlay_window import CROP_HANDLE_BASE, ROTATE_HANDLE, OverlayView
from .palette_preview import palette_icon, palette_tooltip
from .property_clipboard import (
    PropertyGroupsDialog,
    clipboard_groups,
    copy_widget_properties,
    has_property_clipboard,
    paste_clipboard_to_widgets,
)
from .qt_guard import alive, on_ui
from .selection_pane import OverlaySelectionPane
from .shapes import (
    _abs_point,
    _handle_point,
    _has_handles,
    button_uses_shape_path,
    closest_segment,
    default_shape_points,
    ensure_shape_points,
    expand_shape_widget_to_controls,
    insert_shape_point,
    is_shape_widget,
    normalize_shape_kind,
    remove_shape_point,
    save_custom_shape,
    scene_to_normalized,
    snap_handle_offset,
    snapshot_shape_points,
    uses_bezier_edit,
    uses_editable_points,
)
from .templates import (
    TEMPLATES,
    delete_user_template,
    list_user_templates,
    save_user_template,
    update_user_template,
)
from .variables_dialog import OverlayVariablesDialog
from .websocket_server import lan_ipv4_addresses, overlay_web_url
from .widgets import (
    apply_group_rotation_delta,
    apply_widget_rotation,
    normalize_rotation,
    scene_to_widget_local,
    widget_center,
    widget_contains_point,
    widget_local_to_scene,
    widget_rotated_bounds,
    widget_rotation_deg,
)

WIDGET_TITLES = {
    "axis_bar": "Bar",
    "axis_radio": "Radio",
    "axis_fader": "Fader",
    "axis_radial": "Radial",
    "custom_gauge": "Custom Gauge",
    "custom_button": "Custom Button",
    "axis_encoder": "Encoder",
    "axis_paddle": "Paddle",
    "axis_stick_square": "X/Y",
    "axis_crosshair": "Radar",
    "axis_stick_circle": "Circular",
    "axis_mouse": "Mouse",
    "axis_xyz": "3D axes",
    "axis_polar": "3D polar",
    "axis_ternary": "Triangle",
    "axis_radar": "Radar FoV",
    "axis_graph": "Temporal graph",
    "axis_bars": "Bar graph",
    "history": "History",
    "button": "Button",
    "push_button": "Push Button",
    "gps_button": "GPS Push Button",
    "display_button": "Display Button",
    "led": "LED Status Light",
    "segment_display": "Segment Display",
    "speed_tape": "Speed Tape",
    "altitude_tape": "Altitude Tape",
    "heading_tape": "Heading Tape",
    "toggle": "2-position switch",
    "hat": "Hat",
    "switch_4way": "4-way switch",
    "switch_2way": "2-way toggle",
    "switch_3way": "3-way switch",
    "rocker_2way": "2-position Rocker",
    "rocker_3way": "3-position Rocker",
    "metal_rocker": "Metal Rocker",
    "rotary_knob": "Endless Knob",
    "dual_shaft_knob": "Dual-shaft Knob",
    "thumbwheel": "Thumbwheel",
    "fcu_speed_knob": "Airbus Speed Knob",
    "fcu_altitude_knob": "Airbus Altitude Knob",
    "fcu_heading_knob": "Airbus Heading Knob",
    "efis_baro_knob": "Airbus Baro Knob",
    "efis_range_knob": "Airbus Range Knob",
    "boeing_course_knob": "Boeing Course Knob",
    "boeing_speed_knob": "Boeing IAS/Mach Knob",
    "boeing_heading_knob": "Boeing Heading Knob",
    "boeing_altitude_knob": "Boeing Altitude Knob",
    "boeing_vs_wheel": "Boeing Vertical Speed Thumbwheel",
    "selector_knob": "Selector Knob",
    "cockpit_panel": "Cockpit Back Panel",
    "annunciator_grid": "Annunciator Grid",
    "label": "Label",
    "backlit_label": "Backlit Label",
    "sys_stats": "Counter",
    "stopwatch": "Stopwatch",
    "input_display": "Keyboard / Mouse",
    "shape": "Shape",
    "image": "Image",
    "svg": "SVG Widget",
    "application": "Application",
    "remote_view": "Remote View",
    "streamdeck": "Stream Deck",
    "browser": "Web browser",
    "efb": "SC EFB",
    "ocr": "OCR",
}

WIDGET_TOOLTIPS = {
    "button": "On/off button. Bind a physical, virtual, state, mode, or keyboard input.",
    "push_button": "Square push button with a recessed pressed state and optional status light.",
    "gps_button": "Rectangular plastic push button with an optional status light.",
    "display_button": "Backlit square push button that displays an icon, a label, or both.",
    "led": "Single, dual, or triple status light driven by telemetry, states, or device buttons.",
    "segment_display": "Cockpit text and number display with 7 or 14 segments and a separate power binding.",
    "toggle": "Two-position switch (left/right). Bind Off and On separately.",
    "hat": "Hat / POV rose (4 or 8 positions).",
    "switch_4way": "Four-way cardinal switch (N/E/S/W).",
    "switch_2way": "Two-way toggle with a center rest.",
    "switch_3way": "Three-way switch (up / center / down).",
    "rocker_2way": "Latching rocker with two positions and adjustable orientation.",
    "rocker_3way": "Latching rocker with a center position and adjustable orientation.",
    "metal_rocker": "Two-position metal lever with adjustable orientation.",
    "rotary_knob": "Endless encoder with clockwise, counterclockwise, and push bindings.",
    "dual_shaft_knob": "GPS-style encoder with independent outer and inner rings and a center push button.",
    "thumbwheel": "Recessed black-plastic encoder with horizontal or vertical travel and optional return to center and center press.",
    "fcu_speed_knob": "Airbus FCU speed encoder with push and pull.",
    "fcu_altitude_knob": "Airbus FCU altitude encoder with push, pull, and a 100/1000 ft outer selector.",
    "fcu_heading_knob": "Airbus FCU heading encoder with push and pull.",
    "efis_baro_knob": "Airbus EFIS barometric pressure encoder with push, pull, and an inHg/hPa outer selector.",
    "efis_range_knob": "Airbus EFIS range selector with six positions from 10 to 320 NM.",
    "boeing_course_knob": "737-style course encoder for the captain or first officer.",
    "boeing_speed_knob": "737-style IAS/Mach encoder.",
    "boeing_heading_knob": "737-style heading encoder with a five-position bank-angle selector.",
    "boeing_altitude_knob": "737-style altitude encoder.",
    "boeing_vs_wheel": "737-style vertical speed thumbwheel. Drag vertically to increase or decrease.",
    "selector_knob": "Rotary mode selector with configurable detents and labels.",
    "cockpit_panel": "Raised backplate with optional corner screws.",
    "svg_annunciator": "Frosted plastic annunciator with animated SVG lighting and button travel on web panels.",
    "annunciator_grid": "Add a configurable grid of independently bindable annunciator buttons.",
    "annunciator_button": "Rectangular status light with optional spring-loaded or toggle button behavior.",
    "brushed_metal_panel": "Dark brushed backplate with flush screws and optional mounting details.",
    "axis_bar": "Single-axis bar meter.",
    "axis_radio": "Horizontal radio-style axis strip.",
    "axis_fader": "Slider / fader for one axis.",
    "axis_radial": "Radial gauge for one axis.",
    "custom_gauge": "Open the gauge designer for artwork, needles, input calibration, or example gauges.",
    "custom_button": "Design a push button or switch with artwork, position bindings, and an optional guard.",
    "axis_encoder": "Rotary encoder-style display.",
    "axis_paddle": "Paddle / throttle arc.",
    "axis_stick_square": "Two-axis stick in a square pad.",
    "axis_crosshair": "Two-axis radar / crosshair.",
    "axis_stick_circle": "Two-axis stick in a circular pad.",
    "axis_mouse": "Mouse displacement display (displacement or standard).",
    "axis_xyz": "Three-axis frame. X right, Y up, Z down-left. Drop to the horizontal plane, then project to X and Z. Appearance: dot, path, vector, grid, sphere, axis length/direction, bounds box.",
    "axis_polar": "Spherical tip from azimuth, elevation, and range. Same 3D frame as 3D axes, with a customizable vector and optional unit sphere.",
    "axis_ternary": "Power triangle. Center is 0,0,0. Top / left / right are full X / Y / Z. Fill and border apply to the triangle (no square). Dot is customizable.",
    "axis_radar": "Plan-position radar FoV. Angle off (slew), field of regard (±10°…±180°), and range. No tip dot — the wedge is the live value.",
    "axis_graph": "Scrolling temporal graph of one or more axes.",
    "axis_bars": "Bar graph of several axis datasets.",
    "history": "Live numeric value and a sparkline with a configurable number of points and an optional trend line.",
    "sys_stats": "Counter / stats (time, FPS, temperature, manual).",
    "speed_tape": "Scrolling HUD speed scale driven by an axis or numeric telemetry.",
    "altitude_tape": "Scrolling HUD altitude scale driven by an axis or numeric telemetry.",
    "heading_tape": "Scrolling compass that wraps through north.",
    "stopwatch": "Stopwatch (digital or analog).",
    "label": "Text label, or live current profile mode.",
    "backlit_label": "Text label with a colored backlight that can follow an input.",
    "input_display": "On-screen keyboard / mouse key highlighter.",
    "shape": "Rectangle, circle, freeform, and other shapes.",
    "svg": "Vector artwork with browser-side SVG animation on web panels.",
    "image": "Static image or SVG from a file, or a pasted screenshot. SVG stays sharp at any size.",
    "application": "Live capture of another application window.",
    "remote_view": "Video return from a remote GEX peer.",
    "streamdeck": "Live Stream Deck key grid on the overlay.",
    "browser": "Web page inside the widget. Windows default browser, or another installed browser.",
    "efb": "Local Star Citizen Electronic Flight Bag: browse and view JPG plates from a Delta Consulting install folder.",
    "ocr": "Detect on-screen text in the widget region (or full screen) and fire bindings.",
}

_OUTPUT_MODES = {
    "windowed": ("Windowed", "Windowed (OBS)"),
    "onscreen": ("On-screen", "On-screen (Game HUD)"),
    "websocket": ("Web", "Web Panel (Browser)"),
}

_OUTPUT_INSTRUCTIONS = {
    "windowed": (
        "Click <b>Show Overlay/Web</b> to open a separate window at the canvas size. In OBS, add it as a "
        "<b>Window Capture</b> source. If you use a solid key color, apply a <b>Chroma Key</b> filter."
    ),
    "onscreen": (
        "Choose a <b>Monitor</b> in the canvas inspector, then click <b>Show Overlay/Web</b>. The transparent HUD "
        "fills that monitor. Turn on <b>Interactive</b> to let supported widgets receive clicks or touch."
    ),
    "websocket": (
        "Turn on <b>Enable web services</b> in <b>Options → Overlay/Web</b>. Use <b>Open in browser</b> to preview "
        "locally, or click <b>Show Overlay/Web</b> and open the <b>LAN URL</b> on a device on the same network."
    ),
}

_BANNER_SETTINGS = ("Gremlin Ex", "Overlay")
_BANNER_PREF_KEY = "show_action_banner"
_PANE_PREF_KEY = "show_selection_pane"
_PALETTE_VIEW_KEY = "palette_view"
_PALETTE_DEFAULT_VIEW = "icons"
_PALETTE_VIEWS = {
    "list": "mdi6.format-list-bulleted",
    "wrap": "mdi6.wrap",
    "icons": "mdi6.view-grid",
}
_PANE_DEFAULT_WIDTH = 220
_PANE_MIN_WIDTH = 200
_PANE_MAX_WIDTH = 280
_PALETTE_DEFAULT_WIDTH = 280
_PALETTE_MIN_WIDTH = 220
_PALETTE_MAX_WIDTH = 320
# Inspector (right column): default = max so it never opens at the old 320/420 ≈ 75% width.
_INSPECTOR_MIN_WIDTH = 300
_INSPECTOR_WIDTH = 420

_COMMON_WIDGET_MOUSE = (
    "Drag to move (snaps to grid, guides, and other widgets). Drag corner/edge handles to resize; hold Shift to keep aspect ratio. "
    "Crop: Geometry, Sliders or Handles. Amber handles sit inside the border and crop one widget; the hidden part shows at 50% while it is selected. "
    "Drag the round handle above the widget to rotate; hold Shift to snap to 15°. "
    "Hold the middle mouse button to pan the canvas. "
    "Shift+click adds to the selection. Right-click: Copy, Duplicate, Copy properties, Paste properties, Delete, Bring forward, Send backward, Group, Ungroup."
)
_COMMON_WIDGET_KEYS = (
    "Delete removes. Ctrl+C copies, Ctrl+V pastes (widgets, or a screenshot as an Image). "
    "Ctrl+D duplicates. Arrow keys nudge (Shift = larger step). Ctrl+Z / Ctrl+Y undo/redo. "
    "Ctrl+G groups (two or more). Ctrl+Shift+G ungroups. Ctrl+A selects all. Ctrl+wheel zooms. Ctrl+0 resets zoom."
)
_COMMON_WIDGET_PALETTE = "With this widget selected, a palette click changes its type and keeps compatible settings."


def _banner_pref_visible() -> bool:
    return QtCore.QSettings(*_BANNER_SETTINGS).value(_BANNER_PREF_KEY, True, type=bool)


def _set_banner_pref_visible(visible: bool):
    QtCore.QSettings(*_BANNER_SETTINGS).setValue(_BANNER_PREF_KEY, bool(visible))


def _pane_pref_visible() -> bool:
    # Default True: selection pane opens at full width on first visit.
    raw = QtCore.QSettings(*_BANNER_SETTINGS).value(_PANE_PREF_KEY, True)
    if isinstance(raw, bool):
        return raw
    if isinstance(raw, (int, float)):
        return bool(int(raw))
    return str(raw or "").strip().casefold() in ("1", "true", "yes")


def _set_pane_pref_visible(visible: bool):
    QtCore.QSettings(*_BANNER_SETTINGS).setValue(_PANE_PREF_KEY, bool(visible))


def _palette_view_mode() -> str:
    raw = str(QtCore.QSettings(*_BANNER_SETTINGS).value(_PALETTE_VIEW_KEY, _PALETTE_DEFAULT_VIEW)).casefold()
    return raw if raw in _PALETTE_VIEWS else _PALETTE_DEFAULT_VIEW


def _set_palette_view_mode(mode: str):
    QtCore.QSettings(*_BANNER_SETTINGS).setValue(_PALETTE_VIEW_KEY, mode)


_PALETTE_MIME = "application/x-gex-overlay-preset"


class WidgetPaletteButton(QDataPushButton):
    def __init__(self, widget_type, title, description, icons_only, **kwargs):
        super().__init__("" if icons_only else title, tooltip=description, **kwargs)
        self._widget_type = widget_type
        self._title = title
        self._description = description
        self._drag_origin = None
        self.setAccessibleName(title)
        self.setAccessibleDescription(description)
        if icons_only:
            self.setIcon(palette_icon(widget_type))
            self.setIconSize(QtCore.QSize(62, 40))
            self.setFixedSize(68, 48)

    def mousePressEvent(self, event):
        if event.button() == QtCore.Qt.LeftButton and self._widget_type in WIDGET_PRESETS:
            self._drag_origin = event.position().toPoint()
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if (self._drag_origin is not None and event.buttons() & QtCore.Qt.LeftButton
                and (event.position().toPoint() - self._drag_origin).manhattanLength() >= QtWidgets.QApplication.startDragDistance()):
            self._drag_origin = None
            self.setDown(False)
            mime = QtCore.QMimeData()
            mime.setData(_PALETTE_MIME, self._widget_type.encode("ascii"))
            drag = QtGui.QDrag(self)
            drag.setMimeData(mime)
            preview = palette_icon(self._widget_type).pixmap(96, 68)
            drag.setPixmap(preview)
            drag.setHotSpot(preview.rect().center())
            drag.exec(QtCore.Qt.CopyAction)
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        self._drag_origin = None
        super().mouseReleaseEvent(event)

    def event(self, event):
        if event.type() == QtCore.QEvent.Type.ToolTip:
            tip = palette_tooltip(self._widget_type, self._title, self._description)
            QtWidgets.QToolTip.showText(event.globalPos(), tip, self, self.rect())
            return True
        return super().event(event)


def _banner_type_help(item: dict) -> list[str]:
    """Inspector and mouse extras that apply only to this widget type."""
    widget_type = item.get("type")
    lines: list[str] = []
    if widget_type == "label":
        lines.append(
            "Inspector: type the caption, or check Show current mode to follow the active profile mode live. Fill, border, and font are in Label."
        )
    elif widget_type == "led":
        lines.append("Inspector: choose a variant and orientation in LED Status Light. Set lens colors and the round bezel in Appearance.")
    elif is_shape_widget(item):
        lines.append(
            "Inspector: pick Rectangle, Circle, Triangle, Diamond, Line, Freeform, or a saved custom shape. Uncheck Closed for an open path."
        )
        if uses_editable_points(item):
            if uses_bezier_edit(item):
                lines.append(
                    "Mouse: double-click the outline to add a point, then drag points to move them. "
                    "Yellow handles are Bézier controls — drag them to curve a corner. "
                    "Hold Ctrl to snap a handle to 15° steps. Hold Alt and drag a handle to move it independently. "
                    "Dragging a handle past the widget edge grows the shape. "
                    "Delete removes the selected point. Right-click Add point / Delete point."
                )
            else:
                lines.append(
                    "Mouse: double-click the outline to add a point. Drag points to reshape. "
                    "Delete removes the selected point. Right-click Add point / Delete point."
                )
        else:
            lines.append(
                "Mouse: resize from the handles. Switch to Freeform, Line, Triangle, or Diamond to edit points on the canvas."
            )
        lines.append(
            "Right-click: Turn into button to bind the same outline. Save as custom shape to add it to the Shape list."
        )
    elif button_uses_shape_path(item):
        lines.append(
            "This button uses a shape outline. Off/On fill follow press. Bind it like any button. Right-click: Turn into shape, or Save as custom shape."
        )
    elif widget_type in ("image", "svg"):
        lines.append(
            "Inspector Image section: browse to a PNG, WebP, GIF, JPEG, or BMP, or Paste a screenshot from the clipboard "
            "(Windows Snipping Tool / Win+Shift+S). Ctrl+V on the canvas does the same. Formats with alpha keep transparency. "
            "Keep aspect ratio is under Appearance. Right-click: Turn into button (image as off background, no label) "
            "or Turn into paddle (image rotates around its center)."
        )
    elif widget_type == "application":
        lines.append(
            "Inspector Application section: pick a running window to show inside this widget. Optional Launch path + Arguments start the "
            "program if it is not running. Refresh the list if the app was started later. "
            "Keep aspect ratio is under Appearance. This widget has no joystick binding."
        )
    elif widget_type == "remote_view":
        lines.append(
            "Inspector Remote section: pick the remote client and Refresh clients. Keep aspect ratio is under Appearance. No joystick binding."
        )
    elif widget_type == "streamdeck":
        lines.append(
            "Inspector Stream Deck section: pick the deck (or First connected), follow the GEX page or set a page, Fit to device. Bezel and fill are under Appearance. No joystick binding."
        )
    elif widget_type == "browser":
        lines.append(
            "Inspector Browser section: enter a URL. The page is drawn in the widget, so you can type and click it. "
            "Windows default is the browser Windows uses for links. You can also pick another installed browser, including DuckDuckGo. "
            "That choice is which browser the site sees. It does not switch to a browser you already have open. "
            "Uncheck Show URL field / Show scrollbars to show only the page. "
            "On the canvas, drag the :: grip to move it. No joystick binding."
        )
    elif widget_type == "efb":
        lines.append(
            "Inspector EFB Pack options: set the install folder (Desktop SC EFB), open the Delta download page, "
            "and optional Discord invite. Runtime shows search, system filters, section buttons, zoom, and draw. "
            "JPG plates only. No OCR and no web lookup. No joystick binding."
        )
    elif widget_type == "ocr":
        lines.append(
            "Inspector OCR section: widget region or full screen, min confidence, RapidOCR/Windows engine. "
            "Arming (Continuous Toggle/Hold, or Single/Multiple pulses) starts scanning. Rules: Exact/Contain and Map… "
            "for the output. Not shown as a filled widget on the live overlay — the designer box marks the capture region."
        )
    elif widget_type == "axis_graph":
        lines.append(
            "Inspector Graph and Datasets sections (under Geometry): add/remove physical or virtual axes (Listen…). Period, Min/Max, and Unit set the time plot. No single binding."
        )
    elif widget_type == "axis_bars":
        lines.append(
            "Inspector: Orientation (vertical/horizontal). Datasets are the bars — color and Range per axis "
            "(Auto, Centered −100…+100, or 0…100%). Auto range uses negatives only when a centered axis is selected."
        )
    elif widget_type == "sys_stats":
        lines.append(
            "Inspector: Datasets add one or more readings (time, FPS, CPU, GPU, RAM, manual tally), each with its own color. "
            "FPS is in-game via RTSS/Afterburner. Manual: bind Increment, Decrement, and optional Reset."
        )
    elif widget_type == "stopwatch":
        lines.append(
            "Inspector: Digital or Analog, mm:ss or hh:mm:ss. Bind Start / stop (press toggles; a state or mode follows on/off). "
            "Optional Reset binding. Analog: color, width, and arrow for hour, minute, and second needles."
        )
    elif widget_type == "input_display":
        lines.append(
            "Inspector: pick a preset (WASD + mouse, full keyboard, mouse only) or Select keys… on the virtual keyboard. "
            "Select all / Deselect all. Off/On fill, mouse Silhouette or Button map. Live presses light the selected keys and mouse buttons."
        )
    elif widget_type == "axis_mouse":
        lines.append(
            "Inspector: Displacement (arrow from rest) or Standard (mouse icon). Max displacement and idle recenter apply to Standard."
        )
    elif widget_type == "button":
        lines.append(
            "Inspector: shape, off/on fill. Binding is a physical, virtual, state, mode, or keyboard/mouse button (Listen or Select…)."
        )
    elif widget_type == "push_button":
        lines.append("Inspector: choose a cap color, edit the optional label, and bind a button input.")
    elif widget_type == "gps_button":
        lines.append("Inspector: choose a cap color and an optional status bar or dots. Bind the push button and status light separately.")
    elif widget_type == "display_button":
        lines.append("Inspector: set the icon in Appearance and the optional text in Label.")
    elif widget_type in ("rocker_2way", "rocker_3way"):
        lines.append("Inspector: choose vertical or horizontal orientation and bind each rocker position.")
    elif widget_type == "toggle":
        lines.append(
            "Inspector: horizontal or vertical track, corner radius, circle or square knob. "
            "Bind Off and On as separate buttons/keys (virtual devices, state, mode, or keyboard). "
            "On latches until Off is pressed (and the reverse). Interactive: tap a side to latch it."
        )
    elif widget_type == "hat":
        lines.append(
            "Inspector: 4- or 8-position, axis labels. Binding is a hat. Drag on an Interactive overlay if bound to a virtual device."
        )
    elif widget_type == "switch_4way":
        lines.append(
            "Inspector: Style Arrows or Arcs. Center size grows/shrinks the middle button and keeps a gap to the directions. "
            "Bind North, East, South, West, and optional Center as separate buttons. Interactive overlay springs back to center."
        )
    elif widget_type == "switch_2way":
        lines.append(
            "Inspector: Style Arrows/Arcs (like 4-way, North+South only) or Bars. "
            "Orientation flips N/S vs W/E. Bind Position 1, Center, and Position 2. "
            "Interactive overlay latches the last side (or center) you press."
        )
    elif widget_type == "switch_3way":
        lines.append(
            "Inspector: bind Up, Center, and Down. Center is optional when neither end is pressed. Interactive overlay springs back to center on lift."
        )
    elif widget_type == "axis_xyz":
        lines.append(
            "Inspector: Axis X, Y, and Z are independent. The tip drops to the horizontal plane, then projects to X and Z. "
            "Appearance: dot, path, vector, grid, sphere, axis length/invert, bounds box."
        )
    elif widget_type == "axis_polar":
        lines.append(
            "Inspector: Azimuth (−180°…180°), Elevation (−90°…90°), and Range (0…1 from −1…1). Same Look as 3D axes, plus vector and sphere."
        )
    elif widget_type == "axis_ternary":
        lines.append(
            "Inspector: Axis X, Axis Y, and Axis Z are independent (mix devices). The drawing is the live value. 100 is full axis, 0 is center."
        )
    elif widget_type == "axis_radar":
        lines.append(
            "Inspector: Angle off, FoR, and Range. Set slew L/R limits, FoR ±10°…±180°, and range min/max with ring count. "
            "The wedge is the live FoV — no tip dot."
        )
    elif widget_type in ("axis_stick_square", "axis_stick_circle", "axis_crosshair"):
        lines.append(
            "Inspector: Axis X and Axis Y are independent (mix devices). Dot, grid, and crosshair options. Drag on an Interactive overlay if bound to a virtual device."
        )
    elif widget_type in ("axis_bar", "axis_radio", "axis_fader"):
        lines.append("Inspector: Orientation, binding (Listen…). Drag on an Interactive overlay if bound to a virtual device.")
    elif widget_type == "axis_paddle":
        lines.append(
            "Inspector: Start/End angles (0° = tip up), CW or CCW travel, Off/On fills. "
            "Optional Custom image (PNG) replaces the built-in silhouette — pivot is the image center. "
            "Axis at start shows Off; moving toward end rotates and uses On fill. Drag on an Interactive overlay if bound to a virtual device."
        )
    elif widget_type in ("axis_radial", "axis_encoder", "axis_dial"):
        lines.append("Inspector: ticks/arc, binding (Listen…). Drag on an Interactive overlay if bound to a virtual device.")
    elif widget_type:
        lines.append("Inspector: size, visibility, appearance, and binding for this widget.")
    return lines


def action_banner_content(scene: OverlayScene) -> tuple[str, str]:
    """Title and HTML body for the designer action banner."""
    items = scene.selected_widgets()
    if not items:
        page = scene.page_by_id(scene.active_page_id) or {}
        name = str(page.get("name") or "Overlay")
        title = f"Canvas — {name}"
        body = (
            "<b>Mouse</b> — Click empty space to deselect. Drag empty space for a rubber-band (Shift adds). "
            "Hold the middle mouse button to pan. Drag a guide to move it. Ctrl+wheel zooms the designer (does not change overlay resolution).<br>"
            "<b>Keys</b> — Ctrl+A select all. Ctrl+C / Ctrl+V copy and paste widgets. "
            "Ctrl+V also pastes a screenshot as an Image when no widgets were copied. "
            "Ctrl+Z / Ctrl+Y undo/redo. Ctrl+0 reset zoom. Ctrl++ / Ctrl+− zoom.<br>"
            "<b>Pages</b> — Choose an output on the left. + adds a page to that output. "
            "Drag pages to reorder them or right-click a page to rename, duplicate, move, or delete it.<br>"
            "<b>Palette</b> — Click a type to add it at the center of the current view. Templates add a ready layout.<br>"
            "<b>Inspector</b> — Visible, Interactive, Toggle overlay, "
            "Show at profile start, Guides, and canvas size. Variables defines %name% tokens for labels."
        )
        return title, body

    grouped = any(str(item.get("group") or "").strip() for item in items)
    types = {item.get("type") for item in items}
    if len(items) == 1:
        item = items[0]
        kind = WIDGET_TITLES.get(item.get("type"), str(item.get("type") or "Widget").replace("_", " "))
        title = f"{kind} selected"
        extras = _banner_type_help(item)
        extra_html = "".join(f"<br><b>This widget</b> — {line}" for line in extras)
        body = f"<b>Mouse</b> — {_COMMON_WIDGET_MOUSE}<br><b>Keys</b> — {_COMMON_WIDGET_KEYS}<br><b>Palette</b> — {_COMMON_WIDGET_PALETTE}{extra_html}"
        return title, body

    type_names = ", ".join(sorted(WIDGET_TITLES.get(t, str(t or "").replace("_", " ")) for t in types))
    title = f"{len(items)} widgets selected"
    if grouped:
        title += " (grouped)"
    extra = ""
    if len(types) == 1:
        extra = "".join(f"<br><b>This type</b> — {line}" for line in _banner_type_help(items[0]))
    body = (
        f"<b>Mouse</b> — Drag moves every selected widget. Drag the dashed bounding-box handles to resize them together "
        f"(Shift keeps aspect). {_COMMON_WIDGET_MOUSE}<br>"
        f"<b>Keys</b> — {_COMMON_WIDGET_KEYS}<br>"
        f"<b>Palette</b> — A palette click converts every selected widget to that type when settings are compatible.<br>"
        f"<b>Inspector</b> — Shared properties only; edits apply to all selected widgets. Types: {type_names}."
        f"{extra}"
    )
    return title, body


class ActionBanner(QtWidgets.QFrame):
    """Context help at the top of the designer canvas column."""

    hide_requested = QtCore.Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("overlayActionBanner")
        layout = QtWidgets.QHBoxLayout(self)
        layout.setContentsMargins(10, 6, 6, 6)
        layout.setSpacing(8)
        col = QtWidgets.QVBoxLayout()
        col.setContentsMargins(0, 0, 0, 0)
        col.setSpacing(2)
        self._title = QtWidgets.QLabel()
        self._title.setStyleSheet("font-weight: bold;")
        self._body = QtWidgets.QLabel()
        self._body.setWordWrap(True)
        self._body.setTextInteractionFlags(QtCore.Qt.TextSelectableByMouse)
        col.addWidget(self._title)
        col.addWidget(self._body)
        layout.addLayout(col, 1)
        close = QtWidgets.QToolButton()
        close.setText("×")
        close.setAutoRaise(True)
        close.setToolTip("Hide this banner. Use Hints on the toolbar to show it again.")
        close.setFixedSize(22, 22)
        close.clicked.connect(self.hide_requested.emit)
        layout.addWidget(close, 0, QtCore.Qt.AlignTop)
        self._apply_style()

    def _apply_style(self):
        bg = Color().backgroundLighterColor()
        fg = Color().normalColor()
        border = Color().normalGradientColor()
        self.setStyleSheet(
            f"#overlayActionBanner {{ background: {bg}; border: 1px solid {border}; border-radius: 6px; }}"
            f"#overlayActionBanner QLabel {{ color: {fg}; background: transparent; }}"
        )

    def set_content(self, title: str, body: str):
        if not alive(self) or not alive(self._title) or not alive(self._body):
            return
        self._title.setText(title)
        self._body.setText(body)


class TemplateButton(QtWidgets.QPushButton):
    """Built-in or saved template. Saved templates can be updated or deleted from a right-click menu."""

    apply_requested = QtCore.Signal()
    update_requested = QtCore.Signal()
    delete_requested = QtCore.Signal()

    def __init__(self, label: str, editable: bool = False, parent=None):
        super().__init__(label, parent)
        self._editable = editable
        self.clicked.connect(button_callback(self.apply_requested.emit))
        if editable:
            self.setToolTip("Click to apply. Right-click to update with the current widgets or delete.")
            self.setContextMenuPolicy(QtCore.Qt.DefaultContextMenu)
        else:
            self.setToolTip("Click to add this template to the canvas.")
            self.setContextMenuPolicy(QtCore.Qt.NoContextMenu)

    def contextMenuEvent(self, event: QtGui.QContextMenuEvent):
        if not self._editable:
            return
        menu = QtWidgets.QMenu(self)
        update_action = menu.addAction("Update with current widgets")
        update_action.triggered.connect(button_callback(self.update_requested.emit))
        delete_action = menu.addAction("Delete template")
        delete_action.triggered.connect(button_callback(self.delete_requested.emit))
        menu.exec(event.globalPos())


class DesignerCanvas(OverlayView):
    """Interactive canvas: select, move, resize, rubber-band."""

    def __init__(self, scene: OverlayScene, parent=None):
        super().__init__(scene, interactive=True, parent=parent)
        self._mode = None
        self._handle = -1
        self._guide_id = None
        self._last = QtCore.QPointF()
        self._origin = QtCore.QPointF()
        self._start_geom = {}
        self._start_geoms: dict[str, dict] = {}
        self._start_bounds: dict = {}
        self._shape_vertex = None
        self._shape_handle = None
        self._rotate_center = QtCore.QPointF()
        self._rotate_start_mouse = 0.0
        self._start_rotations: dict[str, float] = {}
        self._pan_last = QtCore.QPointF()
        self._move_press_pos = QtCore.QPointF()
        self.setAcceptDrops(True)
        self.setCursor(QtCore.Qt.ArrowCursor)
        self.setContextMenuPolicy(QtCore.Qt.DefaultContextMenu)
        self.scene.selection_changed.connect(self._clear_shape_vertex)
        self.destroyed.connect(self._detach_designer_canvas)

    def _detach_designer_canvas(self, *_args):
        try:
            if self._mode == "pan":
                self._end_pan()
        except Exception:
            pass
        try:
            self.scene.selection_changed.disconnect(self._clear_shape_vertex)
        except Exception:
            pass

    def _group_selected_with_name(self):
        if len(self.scene.selected_ids) < 2:
            return
        suggested = self.scene._next_group_name()
        name, ok = QtWidgets.QInputDialog.getText(
            self,
            "Group widgets",
            "Group name:",
            text=suggested,
        )
        if not ok:
            return
        self.scene.group_selected(name=str(name or "").strip() or suggested)
        self.detach_from_scene()

    def _clear_shape_vertex(self):
        if self._mode == "shape":
            return
        self._shape_vertex = None
        self._shape_handle = None

    def center_on_widgets(self, ids: list[str]):
        bounds = None
        for wid in ids or []:
            item = self.scene.widget_by_id(wid)
            if not item:
                continue
            rect = widget_rotated_bounds(item)
            bounds = rect if bounds is None else bounds.united(rect)
        if bounds is not None:
            self.center_on_scene_rect(bounds)
            self.update()

    def _runtime_locked(self) -> bool:
        """True while a profile is running — designer must not edit or show live input."""
        return bool(gremlin.shared_state.is_running)

    def _scroll_area(self) -> QtWidgets.QScrollArea | None:
        scroll = self.parent()
        while scroll is not None and not isinstance(scroll, QtWidgets.QScrollArea):
            scroll = scroll.parent()
        return scroll

    def _begin_pan(self, event: QtGui.QMouseEvent):
        self._mode = "pan"
        self._pan_last = QtCore.QPointF(event.globalPosition())
        self.grabMouse()
        self.setCursor(QtCore.Qt.ClosedHandCursor)

    def _pan_by(self, event: QtGui.QMouseEvent):
        scroll = self._scroll_area()
        if scroll is None:
            return
        current = QtCore.QPointF(event.globalPosition())
        delta = current - self._pan_last
        self._pan_last = current
        hbar = scroll.horizontalScrollBar()
        vbar = scroll.verticalScrollBar()
        hbar.setValue(int(hbar.value() - delta.x()))
        vbar.setValue(int(vbar.value() - delta.y()))

    def _end_pan(self):
        if self.mouseGrabber() is self:
            self.releaseMouse()
        self._mode = None
        self.setCursor(QtCore.Qt.ArrowCursor)

    def eventFilter(self, watched, event: QtCore.QEvent) -> bool:
        scroll = self._scroll_area()
        viewport = scroll.viewport() if scroll is not None else None
        if watched is viewport:
            if event.type() == QtCore.QEvent.MouseButtonPress and isinstance(event, QtGui.QMouseEvent):
                if event.button() == QtCore.Qt.MiddleButton:
                    self._begin_pan(event)
                    return True
            if self._mode == "pan":
                if event.type() == QtCore.QEvent.MouseMove and isinstance(event, QtGui.QMouseEvent):
                    if not (event.buttons() & QtCore.Qt.MiddleButton):
                        self._end_pan()
                        return True
                    self._pan_by(event)
                    return True
                if event.type() == QtCore.QEvent.MouseButtonRelease and isinstance(event, QtGui.QMouseEvent):
                    if event.button() == QtCore.Qt.MiddleButton:
                        self._end_pan()
                        return True
                if event.type() in (
                    QtCore.QEvent.Type.WindowDeactivate,
                    QtCore.QEvent.Type.FocusOut,
                    QtCore.QEvent.Type.Hide,
                ):
                    self._end_pan()
                    return False
        return super().eventFilter(watched, event)

    def mousePressEvent(self, event: QtGui.QMouseEvent):
        if event.button() == QtCore.Qt.MiddleButton:
            self._begin_pan(event)
            event.accept()
            return
        if self._runtime_locked():
            event.accept()
            return
        if event.button() != QtCore.Qt.LeftButton:
            return
        self.setFocus()
        pos = self.map_to_scene(event.position())
        vertex = self.shape_handle_at(pos)
        if vertex is not None:
            self.scene.push_undo()
            self._mode = "shape"
            self.scene.begin_geometry_gesture()
            self._shape_vertex, self._shape_handle = vertex
            self.update()
            return
        widget_id, handle = self.handle_at(pos)
        if handle >= CROP_HANDLE_BASE:
            item = self.scene.widget_by_id(widget_id) or self.scene.primary_selection()
            if widget_is_locked(item):
                self.scene.set_selection(
                    self.scene.expand_group_ids([widget_id] if widget_id else self.scene.selected_ids)
                )
                return
            self.scene.push_undo()
            self._mode = "crop"
            self.scene.begin_geometry_gesture()
            self._handle = handle
            self.update()
            return
        if handle == ROTATE_HANDLE:
            item = self.scene.widget_by_id(widget_id) or self.scene.primary_selection()
            if widget_is_locked(item):
                self.scene.set_selection(
                    self.scene.expand_group_ids([widget_id] if widget_id else self.scene.selected_ids)
                )
                return
            self.scene.push_undo()
            self._mode = "rotate"
            self.scene.begin_geometry_gesture()
            self._last = pos
            bounds = self._selected_bounds()
            item = self.scene.widget_by_id(widget_id) or self.scene.primary_selection()
            if len(self.scene.selected_ids) > 1 and bounds is not None:
                self._rotate_center = bounds.center()
            elif item:
                self._rotate_center = widget_center(item)
            else:
                self._rotate_center = pos
            self._rotate_start_mouse = math.degrees(
                math.atan2(pos.y() - self._rotate_center.y(), pos.x() - self._rotate_center.x())
            )
            self._start_rotations = {}
            self._start_geoms = {}
            for sid in self.scene.selected_ids:
                it = self.scene.widget_by_id(sid)
                if not it or widget_is_locked(it):
                    continue
                self._start_rotations[sid] = widget_rotation_deg(it)
                self._start_geoms[sid] = {
                    "x": float(it.get("x") or 0),
                    "y": float(it.get("y") or 0),
                    "w": float(it.get("w") or 1),
                    "h": float(it.get("h") or 1),
                    "rotation": widget_rotation_deg(it),
                }
            return
        if handle >= 0:
            item = self.scene.widget_by_id(widget_id) or self.scene.primary_selection()
            if widget_is_locked(item):
                self.scene.set_selection(
                    self.scene.expand_group_ids([widget_id] if widget_id else self.scene.selected_ids)
                )
                return
            self.scene.push_undo()
            self._mode = "resize"
            self.scene.begin_geometry_gesture()
            self._handle = handle
            self._last = pos
            self._start_geoms = {}
            for sid in self.scene.selected_ids:
                it = self.scene.widget_by_id(sid)
                if it and not widget_is_locked(it):
                    self._start_geoms[sid] = {
                        "x": float(it.get("x") or 0),
                        "y": float(it.get("y") or 0),
                        "w": float(it.get("w") or 1),
                        "h": float(it.get("h") or 1),
                    }
            bounds = self._selected_bounds()
            self._start_bounds = (
                {"x": bounds.x(), "y": bounds.y(), "w": bounds.width(), "h": bounds.height()}
                if bounds is not None
                else {}
            )
            item = self.scene.widget_by_id(widget_id) or self.scene.primary_selection()
            self._start_geom = dict(item) if item else {}
            return
        hit = self.scene.hit_test(pos.x(), pos.y())
        if hit is None and len(self.scene.selected_ids) == 1:
            current = self.scene.widget_by_id(self.scene.selected_ids[-1], self._page_id)
            if current is not None and widget_contains_point(current, pos.x(), pos.y(), cropped=False):
                hit = current
        if hit:
            additive = bool(event.modifiers() & QtCore.Qt.ShiftModifier)
            group_ids = self.scene.expand_group_ids([hit["id"]])
            if additive:
                self.scene.set_selection(group_ids, additive=True)
                self.scene.set_selection(self.scene.expand_group_ids(self.scene.selected_ids))
            elif hit["id"] not in self.scene.selected_ids:
                self.scene.set_selection(group_ids)
            if not any(widget_is_locked(self.scene.widget_by_id(sid)) is False for sid in self.scene.selected_ids):
                return
            self._mode = "move_pending"
            self._move_press_pos = event.globalPosition()
            return
        guide = self.guide_at(pos)
        if guide:
            self.scene.push_undo()
            self._mode = "guide"
            self.scene.begin_geometry_gesture()
            self._guide_id = guide.get("id")
            self.setCursor(QtCore.Qt.SizeVerCursor if guide.get("axis") == "h" else QtCore.Qt.SizeHorCursor)
            return
        if not (event.modifiers() & QtCore.Qt.ShiftModifier):
            self.scene.set_selection([])
        self._mode = "rubber"
        self._origin = pos
        self._rubber = QtCore.QRectF(pos, pos)
        self.update()

    def mouseMoveEvent(self, event: QtGui.QMouseEvent):
        if self._mode == "pan":
            if not (event.buttons() & QtCore.Qt.MiddleButton):
                self._end_pan()
                event.accept()
                return
            self._pan_by(event)
            event.accept()
            return
        if self._runtime_locked():
            event.accept()
            return
        pos = self.map_to_scene(event.position())
        if self._mode == "move_pending":
            if not (event.buttons() & QtCore.Qt.LeftButton):
                self._mode = None
                return
            offset = event.globalPosition() - self._move_press_pos
            if offset.manhattanLength() < QtWidgets.QApplication.startDragDistance():
                return
            self.scene.push_undo()
            self._mode = "move"
            self.scene.begin_geometry_gesture()
            self._last = self.map_to_scene(event.position() - offset)
            self.setCursor(QtCore.Qt.SizeAllCursor)

        if self._mode == "move":
            dx = pos.x() - self._last.x()
            dy = pos.y() - self._last.y()
            primary = self.scene.primary_selection()
            before = (float(primary["x"]), float(primary["y"])) if primary else None
            self.scene.move_selected(int(dx), int(dy), snap=True)
            # Only advance the drag anchor by how far the widget actually moved.
            # If snap held it in place, keep _last so further mouse travel accumulates
            # until the magnet releases — otherwise the cursor drifts while the widget stays put.
            if before is not None:
                primary = self.scene.primary_selection()
                if primary:
                    self._last = QtCore.QPointF(
                        self._last.x() + (float(primary["x"]) - before[0]),
                        self._last.y() + (float(primary["y"]) - before[1]),
                    )
                else:
                    self._last = pos
            else:
                self._last = pos
        elif self._mode == "shape":
            self._drag_shape_handle(pos, event.modifiers())
        elif self._mode == "rotate":
            self._rotate_to(pos, bool(event.modifiers() & QtCore.Qt.ShiftModifier))
        elif self._mode == "resize":
            self._resize_to(pos, bool(event.modifiers() & QtCore.Qt.ShiftModifier))
        elif self._mode == "crop":
            self._crop_to(pos)
        elif self._mode == "guide":
            self._drag_guide(pos)
        elif self._mode == "rubber":
            self._rubber = QtCore.QRectF(self._origin, pos)
            self.update()
        else:
            _, handle = self.handle_at(pos)
            if handle == ROTATE_HANDLE:
                self.setCursor(QtCore.Qt.OpenHandCursor)
                return
            if handle >= CROP_HANDLE_BASE:
                cursors = {
                    0: QtCore.Qt.SizeVerCursor,
                    1: QtCore.Qt.SizeHorCursor,
                    2: QtCore.Qt.SizeVerCursor,
                    3: QtCore.Qt.SizeHorCursor,
                }
                self.setCursor(cursors.get(handle - CROP_HANDLE_BASE, QtCore.Qt.ArrowCursor))
                return
            if handle >= 0:
                self.setCursor(self._resize_cursor(handle))
                return
            guide = self.guide_at(pos)
            if guide:
                self.setCursor(QtCore.Qt.SizeVerCursor if guide.get("axis") == "h" else QtCore.Qt.SizeHorCursor)
            else:
                self.setCursor(QtCore.Qt.ArrowCursor)

    def mouseReleaseEvent(self, event: QtGui.QMouseEvent):
        if self._mode == "pan":
            if event.button() == QtCore.Qt.MiddleButton:
                self._end_pan()
                event.accept()
            return
        if self._runtime_locked():
            was_geometry = self._mode in ("move", "resize", "rotate", "shape", "guide", "crop")
            self._mode = None
            if was_geometry:
                self.scene.end_geometry_gesture()
            event.accept()
            return
        if self._mode == "rubber":
            ids = self.scene.widgets_in_rect(
                self._rubber.x(), self._rubber.y(), self._rubber.width(), self._rubber.height()
            )
            ids = self.scene.expand_group_ids(ids)
            self.scene.set_selection(ids, additive=bool(event.modifiers() & QtCore.Qt.ShiftModifier))
            if event.modifiers() & QtCore.Qt.ShiftModifier:
                self.scene.set_selection(self.scene.expand_group_ids(self.scene.selected_ids))
            self._rubber = QtCore.QRectF()
        was_geometry = self._mode in ("move", "resize", "rotate", "shape", "guide", "crop")
        self._mode = None
        self._handle = -1
        self._guide_id = None
        self._shape_handle = None
        self._start_rotations = {}
        self._start_geoms = {}
        self._start_bounds = {}
        self.setCursor(QtCore.Qt.ArrowCursor)
        if was_geometry:
            self.scene.end_geometry_gesture()
        self.update()

    def keyPressEvent(self, event: QtGui.QKeyEvent):
        key = event.key()
        mods = event.modifiers()
        # Zoom shortcuts stay available while a profile is running (view-only).
        if self._runtime_locked():
            if (key in (QtCore.Qt.Key_Plus, QtCore.Qt.Key_Equal)) and mods & QtCore.Qt.ControlModifier:
                self._zoom_at(self.zoom * 1.1)
            elif key == QtCore.Qt.Key_Minus and mods & QtCore.Qt.ControlModifier:
                self._zoom_at(self.zoom / 1.1)
            elif key == QtCore.Qt.Key_0 and mods & QtCore.Qt.ControlModifier:
                self._zoom_at(1.0)
            else:
                event.accept()
            return
        step = 8 if self.scene.canvas.get("snap_to_grid") else 1
        if mods & QtCore.Qt.ShiftModifier:
            step *= 4
        if key == QtCore.Qt.Key_Delete:
            if self._delete_shape_vertex():
                return
            self.scene.remove_selected()
        elif key == QtCore.Qt.Key_D and mods & QtCore.Qt.ControlModifier:
            self.scene.duplicate_selected()
        elif key == QtCore.Qt.Key_C and mods & QtCore.Qt.ControlModifier:
            self.scene.copy_selected()
        elif key == QtCore.Qt.Key_V and mods & QtCore.Qt.ControlModifier:
            if self.scene.has_widget_clipboard():
                self.scene.paste_clipboard()
            elif clipboard_has_image():
                self.paste_clipboard_image()
        elif key == QtCore.Qt.Key_G and mods & QtCore.Qt.ControlModifier:
            if mods & QtCore.Qt.ShiftModifier:
                self.scene.ungroup_selected()
            else:
                self._group_selected_with_name()
        elif key == QtCore.Qt.Key_A and mods & QtCore.Qt.ControlModifier:
            self.scene.set_selection([w["id"] for w in self.scene.widgets])
        elif key == QtCore.Qt.Key_Z and mods & QtCore.Qt.ControlModifier:
            if mods & QtCore.Qt.ShiftModifier:
                self.scene.redo()
            else:
                self.scene.undo()
        elif key == QtCore.Qt.Key_Y and mods & QtCore.Qt.ControlModifier:
            self.scene.redo()
        elif key == QtCore.Qt.Key_Left:
            self.scene.push_undo()
            self.scene.move_selected(-step, 0)
        elif key == QtCore.Qt.Key_Right:
            self.scene.push_undo()
            self.scene.move_selected(step, 0)
        elif key == QtCore.Qt.Key_Up:
            self.scene.push_undo()
            self.scene.move_selected(0, -step)
        elif key == QtCore.Qt.Key_Down:
            self.scene.push_undo()
            self.scene.move_selected(0, step)
        elif key == QtCore.Qt.Key_0 and mods & QtCore.Qt.ControlModifier:
            self._zoom_at(1.0)
        elif (key in (QtCore.Qt.Key_Plus, QtCore.Qt.Key_Equal)) and mods & QtCore.Qt.ControlModifier:
            self._zoom_at(self.zoom * 1.1)
        elif key == QtCore.Qt.Key_Minus and mods & QtCore.Qt.ControlModifier:
            self._zoom_at(self.zoom / 1.1)
        else:
            super().keyPressEvent(event)

    def contextMenuEvent(self, event: QtGui.QContextMenuEvent):
        if self._runtime_locked():
            event.accept()
            return
        pos = self.map_to_scene(event.pos())
        hit = self.scene.hit_test(pos.x(), pos.y())
        if hit and hit["id"] not in self.scene.selected_ids:
            self.scene.set_selection(self.scene.expand_group_ids([hit["id"]]))
        self.show_widget_context_menu(event.globalPos(), scene_pos=pos)

    def show_widget_context_menu(self, global_pos, scene_pos: QtCore.QPointF | None = None):
        """Shared widget/group context menu (designer canvas and selection pane)."""
        if self._runtime_locked():
            return
        if scene_pos is None:
            bounds = self._selected_bounds()
            if bounds is not None:
                scene_pos = bounds.center()
            else:
                scene_pos = QtCore.QPointF(
                    float(self.scene.canvas.get("width") or 0) * 0.5,
                    float(self.scene.canvas.get("height") or 0) * 0.5,
                )
        menu = QtWidgets.QMenu(self)
        paste_widgets = menu.addAction("Paste")
        paste_widgets.setEnabled(self.scene.has_widget_clipboard())
        paste_image = menu.addAction("Paste image")
        paste_image.setEnabled(clipboard_has_image())
        if not self.scene.selected_ids:
            chosen = menu.exec(global_pos)
            if chosen is paste_widgets:
                self.scene.paste_clipboard()
            elif chosen is paste_image:
                self.paste_clipboard_image(scene_pos)
            return
        grouped = any(str(item.get("group") or "").strip() for item in self.scene.selected_widgets())
        menu.addSeparator()
        copy_widgets = menu.addAction("Copy")
        duplicate = menu.addAction("Duplicate")
        delete = menu.addAction("Delete")
        menu.addSeparator()
        copy_props = menu.addAction("Copy properties...")
        paste_props = menu.addAction("Paste properties...")
        paste_props.setEnabled(has_property_clipboard())
        menu.addSeparator()
        forward = menu.addAction("Bring forward")
        backward = menu.addAction("Send backward")
        menu.addSeparator()
        group = menu.addAction("Group")
        group.setEnabled(len(self.scene.selected_ids) >= 2)
        ungroup = menu.addAction("Ungroup")
        ungroup.setEnabled(grouped)
        add_point = None
        delete_point = None
        turn_button = None
        turn_shape = None
        turn_image_button = None
        turn_image_paddle = None
        save_custom = None
        item = self.scene.primary_selection()
        if uses_editable_points(item):
            menu.addSeparator()
            add_point = menu.addAction("Add point")
            delete_point = menu.addAction("Delete point")
            delete_point.setEnabled(self._shape_vertex is not None)
        if is_shape_widget(item) or button_uses_shape_path(item):
            menu.addSeparator()
            if is_shape_widget(item):
                turn_button = menu.addAction("Turn into button")
            if button_uses_shape_path(item):
                turn_shape = menu.addAction("Turn into shape")
            save_custom = menu.addAction("Save as custom shape…")
        images = [w for w in self.scene.selected_widgets() if (w.get("type") or "") == "image"]
        if images:
            menu.addSeparator()
            turn_image_button = menu.addAction("Turn into button")
            turn_image_paddle = menu.addAction("Turn into paddle")
        chosen = menu.exec(global_pos)
        if chosen is paste_widgets:
            self.scene.paste_clipboard()
        elif chosen is paste_image:
            self.paste_clipboard_image(scene_pos)
        elif chosen is copy_widgets:
            self.scene.copy_selected()
        elif chosen is duplicate:
            self.scene.duplicate_selected()
        elif chosen is delete:
            self.scene.remove_selected()
        elif chosen is copy_props:
            self._copy_widget_properties()
        elif chosen is paste_props:
            self._paste_widget_properties()
        elif chosen is forward:
            self.scene.bring_forward()
        elif chosen is backward:
            self.scene.send_backward()
        elif chosen is group:
            self._group_selected_with_name()
        elif chosen is ungroup:
            self.scene.ungroup_selected()
        elif chosen is add_point:
            if item:
                self.scene.push_undo()
                index, _dist = closest_segment(item, scene_pos)
                self._shape_vertex = insert_shape_point(item, index, scene_pos)
                self.scene._dirty = True
                self.scene.changed.emit()
        elif chosen is delete_point:
            self._delete_shape_vertex()
        elif chosen is turn_button:
            shapes = [w for w in self.scene.selected_widgets() if is_shape_widget(w)]
            self.scene.convert_widgets_to(shapes, "button")
        elif chosen is turn_shape:
            buttons = [w for w in self.scene.selected_widgets() if button_uses_shape_path(w)]
            self.scene.convert_widgets_to(buttons, "shape")
        elif chosen is turn_image_button:
            self.scene.convert_widgets_to(images, "button")
        elif chosen is turn_image_paddle:
            self.scene.convert_widgets_to(images, "axis_paddle")
        elif chosen is save_custom:
            self._save_custom_shape(item)

    def _copy_widget_properties(self):
        item = self.scene.primary_selection()
        if not item:
            return
        dialog = PropertyGroupsDialog("Copy properties", "Copy", parent=self)
        if dialog.exec() != QtWidgets.QDialog.Accepted:
            return
        copy_widget_properties(item, dialog.selected_groups())

    def _paste_widget_properties(self):
        items = self.scene.selected_widgets()
        if not items or not has_property_clipboard():
            return
        dialog = PropertyGroupsDialog("Paste properties", "Paste", groups=clipboard_groups(), parent=self)
        if dialog.exec() != QtWidgets.QDialog.Accepted:
            return
        paste_clipboard_to_widgets(self.scene, items, dialog.selected_groups())

    def wheelEvent(self, event: QtGui.QWheelEvent):
        if event.modifiers() & QtCore.Qt.ControlModifier:
            delta = event.angleDelta().y()
            if delta:
                factor = 1.1 if delta > 0 else 1.0 / 1.1
                self._zoom_at(self.zoom * factor, event.position())
                event.accept()
                return
        event.ignore()

    def _zoom_at(self, zoom: float, widget_pos: QtCore.QPointF | None = None):
        scroll = self._scroll_area()
        old_zoom = self.zoom
        if widget_pos is None:
            self.set_zoom(zoom)
            return
        scene_pos = QtCore.QPointF(widget_pos.x() / max(old_zoom, 0.01), widget_pos.y() / max(old_zoom, 0.01))
        viewport_pos = None
        if scroll is not None:
            viewport_pos = self.mapTo(scroll.viewport(), widget_pos.toPoint())
        self.set_zoom(zoom)
        if scroll is None or viewport_pos is None:
            return
        new_widget = QtCore.QPoint(int(scene_pos.x() * self.zoom), int(scene_pos.y() * self.zoom))
        scroll.horizontalScrollBar().setValue(new_widget.x() - viewport_pos.x())
        scroll.verticalScrollBar().setValue(new_widget.y() - viewport_pos.y())

    def _resize_cursor(self, handle: int):
        if handle == ROTATE_HANDLE:
            return QtCore.Qt.OpenHandCursor
        mapping = {
            0: QtCore.Qt.SizeFDiagCursor,
            1: QtCore.Qt.SizeVerCursor,
            2: QtCore.Qt.SizeBDiagCursor,
            3: QtCore.Qt.SizeHorCursor,
            4: QtCore.Qt.SizeFDiagCursor,
            5: QtCore.Qt.SizeVerCursor,
            6: QtCore.Qt.SizeBDiagCursor,
            7: QtCore.Qt.SizeHorCursor,
        }
        return mapping.get(handle, QtCore.Qt.ArrowCursor)

    def _crop_to(self, pos: QtCore.QPointF):
        if len(self.scene.selected_ids) != 1:
            return
        item = self.scene.widget_by_id(self.scene.selected_ids[-1], self._page_id)
        if not item:
            return
        from .widgets import clamp_crop, scene_to_widget_local, widget_rect

        local = scene_to_widget_local(item, pos.x(), pos.y())
        rect = widget_rect(item)
        raw = item.get("crop") if isinstance(item.get("crop"), dict) else {}
        left = raw.get("l") or 0
        top = raw.get("t") or 0
        right = raw.get("r") or 0
        bottom = raw.get("b") or 0
        index = self._handle - CROP_HANDLE_BASE
        if index == 3:
            left = local.x() - rect.x()
        elif index == 1:
            right = rect.right() - local.x()
        elif index == 0:
            top = local.y() - rect.y()
        elif index == 2:
            bottom = rect.bottom() - local.y()
        left, top, right, bottom = clamp_crop(rect.width(), rect.height(), left, top, right, bottom)
        if left == top == right == bottom == 0:
            item.pop("crop", None)
        else:
            item["crop"] = {"l": left, "t": top, "r": right, "b": bottom}
        self.scene._dirty = True
        self.scene._emit_geometry()
        self.update()

    def _rotate_to(self, pos: QtCore.QPointF, snap: bool = False):
        if not self._start_rotations:
            return
        angle = math.degrees(math.atan2(pos.y() - self._rotate_center.y(), pos.x() - self._rotate_center.x()))
        delta = angle - self._rotate_start_mouse
        if snap:
            # Snap the group angle as a whole so positions and rotations stay in sync.
            delta = round(delta / 15.0) * 15.0
        multi = len(self._start_geoms) > 1
        if multi:
            items = []
            for widget_id in self._start_geoms:
                item = self.scene.widget_by_id(widget_id)
                if item:
                    items.append(item)
            apply_group_rotation_delta(
                items,
                self._start_geoms,
                self._rotate_center.x(),
                self._rotate_center.y(),
                delta,
            )
        else:
            for widget_id, start in self._start_rotations.items():
                item = self.scene.widget_by_id(widget_id)
                if not item:
                    continue
                item["rotation"] = normalize_rotation(start + delta)
        self.scene._dirty = True
        # During a gesture, repaint this canvas immediately and coalesce geometry
        # notifies — critical for large image groups with drop shadows.
        if getattr(self.scene, "geometry_gesture", False):
            self.update()
            self.scene._geometry_pending = True
            if not self.scene._geometry_timer.isActive():
                self.scene._geometry_timer.start()
            return
        self.scene._emit_geometry()

    def _resize_to(self, pos: QtCore.QPointF, keep_aspect: bool = False):
        if len(self._start_geoms) > 1 and self._start_bounds:
            self._resize_group_to(pos, keep_aspect)
            return
        item = self.scene.primary_selection()
        if not item or not self._start_geom:
            return
        ox = float(self._start_geom["x"])
        oy = float(self._start_geom["y"])
        ow = float(self._start_geom["w"])
        oh = float(self._start_geom["h"])
        resize_pos = pos
        if abs(widget_rotation_deg(item)) >= 0.001:
            resize_pos = scene_to_widget_local(item, pos.x(), pos.y())
        x, y, w, h = self._bounds_from_handle(ox, oy, ow, oh, resize_pos)
        if keep_aspect or item["type"] in SQUARE_BUTTON_TYPES:
            x, y, w, h = self._lock_aspect(x, y, w, h, ox, oy, ow, oh)
            x, y, w, h = self._snap_locked_geom(x, y, w, h, ox, oy, ow, oh)
            item["x"] = int(round(x))
            item["y"] = int(round(y))
            item["w"] = max(8, int(round(w)))
            item["h"] = max(8, int(round(h)))
        else:
            item["x"] = self.scene.snap_value(x)
            item["y"] = self.scene.snap_value(y)
            item["w"] = max(8, self.scene.snap_value(w))
            item["h"] = max(8, self.scene.snap_value(h))
            x_edges, y_edges = self._handle_edges()
            from .widgets import crop_insets

            gx, gy, gw, gh = self.scene.snap_geom_to_guides(
                float(item["x"]),
                float(item["y"]),
                float(item["w"]),
                float(item["h"]),
                x_edges=x_edges,
                y_edges=y_edges,
                mode="resize",
                insets=crop_insets(item),
            )
            item["x"] = int(round(gx))
            item["y"] = int(round(gy))
            item["w"] = max(8, int(round(gw)))
            item["h"] = max(8, int(round(gh)))
        self.scene._dirty = True
        self.scene._emit_geometry()

    def _handle_edges(self) -> tuple[tuple[str, ...], tuple[str, ...]]:
        handle = self._handle
        x_edges = ()
        y_edges = ()
        if handle in (0, 6, 7):
            x_edges = ("left",)
        elif handle in (2, 3, 4):
            x_edges = ("right",)
        if handle in (0, 1, 2):
            y_edges = ("top",)
        elif handle in (4, 5, 6):
            y_edges = ("bottom",)
        return x_edges, y_edges

    def _bounds_from_handle(
        self, x0: float, y0: float, w0: float, h0: float, pos: QtCore.QPointF
    ) -> tuple[float, float, float, float]:
        x1, y1 = x0 + w0, y0 + h0
        px, py = pos.x(), pos.y()
        handle = self._handle
        if handle in (0, 6, 7):
            x0 = px
        if handle in (2, 3, 4):
            x1 = px
        if handle in (0, 1, 2):
            y0 = py
        if handle in (4, 5, 6):
            y1 = py
        x, y = min(x0, x1), min(y0, y1)
        w, h = max(8.0, abs(x1 - x0)), max(8.0, abs(y1 - y0))
        return x, y, w, h

    def _lock_aspect(self, x: float, y: float, w: float, h: float, ox: float, oy: float, ow: float, oh: float):
        """Keep the original aspect, anchored on the opposite edge or corner."""
        ow = max(1.0, ow)
        oh = max(1.0, oh)
        ratio = ow / oh
        handle = self._handle
        right = ox + ow
        bottom = oy + oh
        cx = ox + ow / 2.0
        cy = oy + oh / 2.0
        min_scale = max(8.0 / ow, 8.0 / oh)
        if handle in (0, 2, 4, 6):
            scale = max(w / ow, h / oh, min_scale)
            w = ow * scale
            h = oh * scale
            if handle == 0:
                x, y = right - w, bottom - h
            elif handle == 2:
                x, y = ox, bottom - h
            elif handle == 4:
                x, y = ox, oy
            else:
                x, y = right - w, oy
            return x, y, w, h
        if handle in (3, 7):
            w = max(8.0, w)
            h = max(8.0, w / ratio)
            y = cy - h / 2.0
            x = (right - w) if handle == 7 else ox
            return x, y, w, h
        h = max(8.0, h)
        w = max(8.0, h * ratio)
        x = cx - w / 2.0
        y = (bottom - h) if handle == 1 else oy
        return x, y, w, h

    def _snap_locked_geom(self, x: float, y: float, w: float, h: float, ox: float, oy: float, ow: float, oh: float):
        """Snap an aspect-locked rect to the grid without stretching it."""
        ow = max(1.0, ow)
        oh = max(1.0, oh)
        ratio = ow / oh
        sw = max(8.0, float(self.scene.snap_value(w)))
        sh = max(8.0, float(self.scene.snap_value(h)))
        from_w = (sw, max(8.0, sw / ratio))
        from_h = (max(8.0, sh * ratio), sh)
        err_w = abs(from_w[0] - w) + abs(from_w[1] - h)
        err_h = abs(from_h[0] - w) + abs(from_h[1] - h)
        nw, nh = from_w if err_w <= err_h else from_h
        return self._lock_aspect(x, y, nw, nh, ox, oy, ow, oh)

    def _resize_group_to(self, pos: QtCore.QPointF, keep_aspect: bool = False):
        ox = float(self._start_bounds.get("x") or 0)
        oy = float(self._start_bounds.get("y") or 0)
        ow = max(1.0, float(self._start_bounds.get("w") or 1))
        oh = max(1.0, float(self._start_bounds.get("h") or 1))
        nx, ny, nw, nh = self._bounds_from_handle(ox, oy, ow, oh, pos)
        if keep_aspect:
            nx, ny, nw, nh = self._lock_aspect(nx, ny, nw, nh, ox, oy, ow, oh)
        else:
            x_edges, y_edges = self._handle_edges()
            nx, ny, nw, nh = self.scene.snap_geom_to_guides(
                nx, ny, nw, nh, x_edges=x_edges, y_edges=y_edges, mode="resize"
            )
        min_w = min((max(1.0, g["w"]) for g in self._start_geoms.values()), default=8.0)
        min_h = min((max(1.0, g["h"]) for g in self._start_geoms.values()), default=8.0)
        if keep_aspect:
            scale = max(nw / ow, nh / oh, 8.0 / min_w, 8.0 / min_h)
            nw, nh = ow * scale, oh * scale
            nx, ny, nw, nh = self._lock_aspect(nx, ny, nw, nh, ox, oy, ow, oh)
            nx, ny, nw, nh = self._snap_locked_geom(nx, ny, nw, nh, ox, oy, ow, oh)
        else:
            nw = max(nw, 8.0 * ow / min_w)
            nh = max(nh, 8.0 * oh / min_h)
        sx = nw / ow
        sy = nh / oh
        self.scene._suspend += 1
        try:
            for widget_id, geom in self._start_geoms.items():
                item = self.scene.widget_by_id(widget_id)
                if not item:
                    continue
                item["x"] = int(round(nx + (geom["x"] - ox) * sx))
                item["y"] = int(round(ny + (geom["y"] - oy) * sy))
                item["w"] = max(8, int(round(geom["w"] * sx)))
                item["h"] = max(8, int(round(geom["h"] * sy)))
        finally:
            self.scene._suspend = max(0, self.scene._suspend - 1)
            self.scene._dirty = True
            self.scene._emit_geometry()

    def _drag_guide(self, pos: QtCore.QPointF):
        guide = self.scene.guide_by_id(self._guide_id) if self._guide_id else None
        if not guide:
            return
        cw, ch = self.canvas_size()
        if guide.get("axis") == "h":
            value = 0.0 if ch <= 0 else pos.y() / ch
        else:
            value = 0.0 if cw <= 0 else pos.x() / cw
        self.scene.update_guide(guide["id"], position=max(0.0, min(1.0, value)))

    def mouseDoubleClickEvent(self, event: QtGui.QMouseEvent):
        if self._runtime_locked():
            event.accept()
            return
        if event.button() != QtCore.Qt.LeftButton:
            return
        pos = self.map_to_scene(event.position())
        item = self.scene.primary_selection()
        if not uses_editable_points(item):
            hit = self.scene.hit_test(pos.x(), pos.y())
            if hit:
                self.scene.set_selection(self.scene.expand_group_ids([hit["id"]]))
                item = hit
        if not uses_editable_points(item):
            return
        self.scene.push_undo()
        local = scene_to_widget_local(item, pos.x(), pos.y())
        index, _dist = closest_segment(item, local)
        self._shape_vertex = insert_shape_point(item, index, local)
        self._shape_handle = "point"
        self.scene._dirty = True
        self.scene.changed.emit()

    def _bezier_handle_indices(self, item: dict, points: list) -> list[int]:
        if uses_bezier_edit(item):
            handled = [index for index, point in enumerate(points) if _has_handles(point)]
            if handled:
                return handled
            if normalize_shape_kind((item.get("style") or {}).get("shape_kind")) == "freeform":
                return list(range(len(points)))
        if self._shape_vertex is not None and 0 <= self._shape_vertex < len(points):
            return [self._shape_vertex]
        return []

    def shape_handle_at(self, pos: QtCore.QPointF):
        item = self.scene.primary_selection()
        if not uses_editable_points(item):
            return None
        points = ensure_shape_points(item)
        tol = 7.0 / max(self._zoom, 0.25)
        for index in self._bezier_handle_indices(item, points):
            point = points[index]
            origin = _abs_point(item, point)
            for kind in ("in", "out"):
                local = _handle_point(item, point, kind)
                if QtCore.QLineF(origin, local).length() < 4.0:
                    continue
                handle = widget_local_to_scene(item, local.x(), local.y())
                if abs(pos.x() - handle.x()) <= tol and abs(pos.y() - handle.y()) <= tol:
                    return index, kind
        for index, point in enumerate(points):
            local = _abs_point(item, point)
            origin = widget_local_to_scene(item, local.x(), local.y())
            if abs(pos.x() - origin.x()) <= tol and abs(pos.y() - origin.y()) <= tol:
                return index, "point"
        return None

    def _drag_shape_handle(self, pos: QtCore.QPointF, modifiers):
        item = self.scene.primary_selection()
        if not uses_editable_points(item) or self._shape_vertex is None:
            return
        points = ensure_shape_points(item)
        if self._shape_vertex < 0 or self._shape_vertex >= len(points):
            return
        point = points[self._shape_vertex]
        freeform = uses_bezier_edit(item)
        local = scene_to_widget_local(item, pos.x(), pos.y())
        if self._shape_handle == "point":
            nx, ny = scene_to_normalized(item, local, clamp=not freeform)
            point["x"] = nx
            point["y"] = ny
        else:
            origin = _abs_point(item, point)
            width = max(1.0, float(item["w"]))
            height = max(1.0, float(item["h"]))
            dx = (local.x() - origin.x()) / width
            dy = (local.y() - origin.y()) / height
            if modifiers & QtCore.Qt.ControlModifier:
                dx, dy = snap_handle_offset(dx, dy, width, height)
            kind = self._shape_handle or "out"
            point[f"{kind}_x"] = dx
            point[f"{kind}_y"] = dy
            if not (modifiers & QtCore.Qt.AltModifier):
                other = "in" if kind == "out" else "out"
                point[f"{other}_x"] = -dx
                point[f"{other}_y"] = -dy
        if freeform:
            expand_shape_widget_to_controls(item, points)
        item["points"] = points
        self.scene._dirty = True
        self.scene._emit_geometry()

    def _delete_shape_vertex(self) -> bool:
        item = self.scene.primary_selection()
        if not uses_editable_points(item) or self._shape_vertex is None:
            return False
        self.scene.push_undo()
        if not remove_shape_point(item, self._shape_vertex):
            return False
        self._shape_vertex = None
        self._shape_handle = None
        self.scene._dirty = True
        self.scene.changed.emit()
        return True

    def _save_custom_shape(self, item: dict | None):
        if not item or not (is_shape_widget(item) or button_uses_shape_path(item)):
            return
        suggested = str(item.get("label") or "").strip() or "Custom shape"
        name, ok = QtWidgets.QInputDialog.getText(
            self,
            "Save custom shape",
            "Name:",
            QtWidgets.QLineEdit.Normal,
            suggested,
        )
        if not ok:
            return
        name = str(name or "").strip()
        if not name:
            QtWidgets.QMessageBox.warning(self, "Save custom shape", "Enter a name for the shape.")
            return
        try:
            points, closed = snapshot_shape_points(item)
            kind = save_custom_shape(name, points, closed)
        except Exception as exc:
            QtWidgets.QMessageBox.warning(self, "Save custom shape", str(exc) or "Could not save the shape.")
            return
        self.scene.push_undo()
        item.setdefault("style", {})
        item["style"]["shape_kind"] = kind
        item["style"]["shape_closed"] = closed
        item["points"] = default_shape_points(kind)
        self.scene._dirty = True
        self.scene.changed.emit()
        self.scene.selection_changed.emit()

    def _image_origin(self, width: int, height: int, scene_pos: QtCore.QPointF | None = None) -> tuple[int, int]:
        canvas_w = max(1, int(self.scene.canvas.get("width") or 1280))
        canvas_h = max(1, int(self.scene.canvas.get("height") or 720))
        if scene_pos is not None:
            x = int(scene_pos.x() - width / 2)
            y = int(scene_pos.y() - height / 2)
        else:
            scroll = self._scroll_area()
            if scroll is not None:
                viewport = scroll.viewport()
                center = self.mapFrom(viewport, viewport.rect().center())
                scene = self.map_to_scene(QtCore.QPointF(center))
                x = int(scene.x() - width / 2)
                y = int(scene.y() - height / 2)
            else:
                x = int(canvas_w / 2 - width / 2)
                y = int(canvas_h / 2 - height / 2)
        return max(0, min(canvas_w - width, x)), max(0, min(canvas_h - height, y))

    def _place_image(
        self, path: str, image: QtGui.QImage | None = None, scene_pos: QtCore.QPointF | None = None, hit=None
    ) -> bool:
        if not path:
            return False
        from .images import image_intrinsic_size

        if image is None or image.isNull():
            image = QtGui.QImage(path)
        target = hit
        if target is None and scene_pos is None:
            target = self.scene.primary_selection()
        if target is not None and target.get("type") == "image":
            self.scene.push_undo()
            return apply_image_to_item(self.scene, target, path, image)
        width = 200
        height = 120
        size = None
        if image is not None and not image.isNull():
            size = (image.width(), image.height())
        if size is None:
            size = image_intrinsic_size(path)
        if size is not None:
            canvas_w = max(32, int(self.scene.canvas.get("width") or 1280))
            canvas_h = max(32, int(self.scene.canvas.get("height") or 720))
            scale = min(1.0, canvas_w / max(1, size[0]), canvas_h / max(1, size[1]))
            width = max(16, int(round(size[0] * scale)))
            height = max(16, int(round(size[1] * scale)))
        x, y = self._image_origin(width, height, scene_pos)
        item = self.scene.add_widget("image", x, y)
        item["w"] = width
        item["h"] = height
        item["x"] = x
        item["y"] = y
        apply_image_to_item(self.scene, item, path, image)
        return True

    def paste_clipboard_image(self, scene_pos: QtCore.QPointF | None = None) -> bool:
        image = qimage_from_clipboard()
        if image is None:
            return False
        path = save_qimage(self.scene, image)
        if not path:
            return False
        hit = None
        if scene_pos is not None:
            hit = self.scene.hit_test(scene_pos.x(), scene_pos.y())
        return self._place_image(path, image, scene_pos, hit)

    def _palette_drop_kind(self, mime):
        kind = bytes(mime.data(_PALETTE_MIME)).decode("ascii", errors="replace")
        if kind in WEB_COMPONENTS and not is_websocket_mode(self.scene.canvas):
            return None
        return kind if kind in WIDGET_PRESETS else None

    def dragEnterEvent(self, event: QtGui.QDragEnterEvent):
        if self._runtime_locked():
            event.ignore()
            return
        mime = event.mimeData()
        if mime.hasFormat(_PALETTE_MIME):
            if self._palette_drop_kind(mime):
                event.acceptProposedAction()
            else:
                event.ignore()
            return
        if local_image_path_from_mime(mime) or qimage_from_mime(mime) is not None:
            event.acceptProposedAction()
            return
        event.ignore()

    def dragMoveEvent(self, event: QtGui.QDragMoveEvent):
        if self._runtime_locked():
            event.ignore()
            return
        self.dragEnterEvent(event)

    def dropEvent(self, event: QtGui.QDropEvent):
        if self._runtime_locked():
            event.ignore()
            return
        mime = event.mimeData()
        scene_pos = self.map_to_scene(event.position())
        if mime.hasFormat(_PALETTE_MIME):
            if kind := self._palette_drop_kind(mime):
                x, y = self._image_origin(*WIDGET_PRESETS[kind][2], scene_pos)
                self.scene.add_widget(kind, x, y)
                self.setFocus()
                event.acceptProposedAction()
            else:
                event.ignore()
            return
        hit = self.scene.hit_test(scene_pos.x(), scene_pos.y())
        file_path = local_image_path_from_mime(mime)
        if file_path:
            path = import_image_file(self.scene, file_path)
            if self._place_image(path, None, scene_pos, hit):
                event.acceptProposedAction()
                return
        image = qimage_from_mime(mime)
        if image is not None:
            path = save_qimage(self.scene, image)
            if self._place_image(path, image, scene_pos, hit):
                event.acceptProposedAction()
                return
        event.ignore()

    def _paint_selection(self, painter: QtGui.QPainter):
        super()._paint_selection(painter)
        item = self.scene.primary_selection()
        if not uses_editable_points(item):
            return
        points = ensure_shape_points(item)
        hs = 4.0 / max(self._zoom, 0.25)
        painter.save()
        apply_widget_rotation(painter, item)
        for index, point in enumerate(points):
            origin = _abs_point(item, point)
            selected = index == self._shape_vertex
            painter.setPen(QtGui.QPen(QtGui.QColor("#ffe27a" if selected else "#7ec8ff"), 1.2))
            painter.setBrush(QtGui.QColor("#ffe27a" if selected else "#7ec8ff"))
            painter.drawEllipse(origin, hs, hs)
        for index in self._bezier_handle_indices(item, points):
            point = points[index]
            origin = _abs_point(item, point)
            selected = index == self._shape_vertex
            color = QtGui.QColor("#ffe27a" if selected else "#d4b84a")
            painter.setPen(QtGui.QPen(color, 1.0, QtCore.Qt.DashLine))
            for kind in ("in", "out"):
                handle = _handle_point(item, point, kind)
                if QtCore.QLineF(origin, handle).length() < 4.0:
                    continue
                painter.drawLine(origin, handle)
                painter.setBrush(color)
                painter.setPen(QtCore.Qt.NoPen)
                painter.drawEllipse(handle, hs * 0.85, hs * 0.85)
                painter.setPen(QtGui.QPen(color, 1.0, QtCore.Qt.DashLine))
        painter.restore()


class OverlayDesignerWidget(QtWidgets.QWidget):
    """Overlay layout editor hosted on the Overlay device tab."""

    def __init__(self, scene: OverlayScene, overlay_manager=None, overlay_callback=None, parent=None):
        super().__init__(parent)
        self.scene = scene
        self._overlay_manager = overlay_manager
        self._overlay_callback = overlay_callback
        self.setMinimumSize(640, 480)

        root = QtWidgets.QVBoxLayout(self)
        root.setContentsMargins(8, 8, 8, 8)
        self._toolbar_bar = self._toolbar()
        root.addWidget(self._toolbar_bar)

        body = QtWidgets.QSplitter(QtCore.Qt.Horizontal)
        root.addWidget(body, 1)
        workspace = QtWidgets.QWidget()
        workspace_layout = QtWidgets.QVBoxLayout(workspace)
        workspace_layout.setContentsMargins(0, 0, 0, 0)
        self._output_headers = QtWidgets.QStackedWidget()
        for _, title in _OUTPUT_MODES.values():
            header = QStepTile(title)
            header.main_layout.setContentsMargins(0, 0, 0, 0)
            self._output_headers.addWidget(header)
        workspace_layout.addWidget(self._output_headers)
        self._output_info = QInfoBox(parent=self)
        self._output_info.setAccessibleName("Output instructions")
        self._output_info_mode = None
        self._active_page_key = None
        workspace_layout.addWidget(self._output_info)
        self._websocket_url_bar = self._build_websocket_url_bar()
        self._websocket_url_signature = None
        workspace_layout.addWidget(self._websocket_url_bar)
        self._refresh_overlay_button()

        sidebar = QtWidgets.QWidget()
        sidebar.setMinimumWidth(_PALETTE_MIN_WIDTH)
        sidebar.setMaximumWidth(_PALETTE_MAX_WIDTH)
        sidebar_layout = QtWidgets.QVBoxLayout(sidebar)
        sidebar_layout.setContentsMargins(0, 0, 0, 0)
        self._page_bar_widget = self._page_bar()
        sidebar_layout.addWidget(self._page_bar_widget, alignment=QtCore.Qt.AlignmentFlag.AlignTop)
        self._palette_panel = self._palette()
        sidebar_layout.addWidget(self._palette_panel, 1)
        sidebar_layout.addStretch()
        body.addWidget(sidebar)
        body.addWidget(workspace)
        body.setCollapsible(0, False)
        body.setCollapsible(1, False)
        body.setStretchFactor(1, 1)
        body.setSizes([_PALETTE_DEFAULT_WIDTH, 700 + _PANE_DEFAULT_WIDTH + _INSPECTOR_WIDTH])

        splitter = QtWidgets.QSplitter(QtCore.Qt.Horizontal)
        self.canvas = DesignerCanvas(scene)
        scroll = QtWidgets.QScrollArea()
        self._canvas_scroll = scroll
        scroll.setWidgetResizable(False)
        scroll.setAlignment(QtCore.Qt.AlignCenter)
        scroll.setWidget(self.canvas)
        scroll.viewport().installEventFilter(self.canvas)
        bg = Color().actionBackgroundColor()
        scroll.setStyleSheet(f"QScrollArea {{ background: {bg}; border: none; }}")
        scroll.viewport().setAutoFillBackground(True)
        scroll.viewport().setStyleSheet(f"background: {bg};")
        center = QtWidgets.QWidget()
        center.setMinimumWidth(200)
        self._canvas_page = QtWidgets.QWidget()
        center_layout = QtWidgets.QVBoxLayout(self._canvas_page)
        center_layout.setContentsMargins(0, 0, 0, 0)
        center_layout.setSpacing(6)
        self._action_banner = ActionBanner()
        self._action_banner.hide_requested.connect(lambda: self._set_hints_visible(False))
        center_layout.addWidget(self._action_banner)
        center_layout.addWidget(scroll, 1)
        self._canvas_stack = QtWidgets.QStackedWidget()
        self._canvas_stack.addWidget(self._canvas_page)
        self._empty_output = QtWidgets.QLabel("No overlays in this output. Click + to add one.")
        self._empty_output.setAlignment(QtCore.Qt.AlignmentFlag.AlignTop | QtCore.Qt.AlignmentFlag.AlignHCenter)
        self._empty_output.setContentsMargins(8, 8, 8, 0)
        self._empty_output.setWordWrap(True)
        self._canvas_stack.addWidget(self._empty_output)
        stack_layout = QtWidgets.QVBoxLayout(center)
        stack_layout.setContentsMargins(0, 0, 0, 0)
        stack_layout.addWidget(self._canvas_stack)
        splitter.addWidget(center)
        self._selection_pane = OverlaySelectionPane(scene, canvas=self.canvas)
        self._configure_pane_widget(False)
        splitter.addWidget(self._selection_pane)
        self.inspector = OverlayInspector(scene)
        self.inspector.setMinimumWidth(_INSPECTOR_MIN_WIDTH)
        self.inspector.setMaximumWidth(_INSPECTOR_WIDTH)
        splitter.addWidget(self.inspector)
        splitter.setStretchFactor(0, 1)
        splitter.setCollapsible(0, False)
        splitter.setCollapsible(1, True)
        splitter.setCollapsible(2, False)
        splitter.setSizes([700, _PANE_DEFAULT_WIDTH, _INSPECTOR_WIDTH])
        self._splitter = splitter
        self._pane_width = _PANE_DEFAULT_WIDTH
        self._pane_collapsed = False
        self._did_initial_fit = False
        workspace_layout.addWidget(splitter, 1)
        self.canvas.zoom_changed.connect(self._on_canvas_zoom)
        self.scene.changed.connect(self._on_scene_ui)
        self.scene.selection_changed.connect(self._refresh_action_banner)
        if self._overlay_manager is not None:
            try:
                self._overlay_manager.visibility_changed.connect(self._refresh_overlay_button)
                try:
                    self._overlay_manager.websocket_status_changed.connect(self._refresh_overlay_button)
                except Exception:
                    pass
            except Exception:
                pass
        self._set_hints_visible(_banner_pref_visible(), persist=False)
        self._hints_box.toggled.connect(self._set_hints_visible)
        self._pane_box.toggled.connect(self._set_pane_visible)
        self._set_pane_visible(_pane_pref_visible(), persist=False)
        self._on_scene_ui()
        paste = QtGui.QShortcut(QtGui.QKeySequence.StandardKey.Paste, self)
        paste.setContext(QtCore.Qt.ShortcutContext.WidgetWithChildrenShortcut)
        paste.activated.connect(self._paste_shortcut)
        copy = QtGui.QShortcut(QtGui.QKeySequence.StandardKey.Copy, self)
        copy.setContext(QtCore.Qt.ShortcutContext.WidgetWithChildrenShortcut)
        copy.activated.connect(self._copy_shortcut)

        try:
            el = gremlin.event_handler.EventListener()
            el.profile_loaded.connect(self.refresh_profile_title)
            el.profile_unloaded.connect(self.refresh_profile_title)
            el.profile_start.connect(self._on_profile_runtime_changed)
            # profile_stop fires while is_running is still True. Unlock only
            # after teardown has restored edit mode and cleared runtime state.
            el.profile_stopped.connect(self._on_profile_runtime_changed)
            self._profile_hooks = True
        except Exception:
            self._profile_hooks = False
        self.destroyed.connect(self._cleanup_ui)
        self._apply_runtime_lock()

    def _focus_wants_text_paste(self) -> bool:
        widget = QtWidgets.QApplication.focusWidget()
        while widget is not None:
            if isinstance(
                widget, (QtWidgets.QLineEdit, QtWidgets.QTextEdit, QtWidgets.QPlainTextEdit, QtWidgets.QAbstractSpinBox)
            ):
                return True
            if isinstance(widget, QtWidgets.QComboBox) and widget.isEditable():
                return True
            widget = widget.parentWidget()
        return False

    def _copy_shortcut(self):
        if gremlin.shared_state.is_running:
            return
        if self._focus_wants_text_paste():
            focus = QtWidgets.QApplication.focusWidget()
            if focus is not None and hasattr(focus, "copy"):
                focus.copy()
            return
        canvas = getattr(self, "canvas", None)
        if canvas is not None and alive(canvas):
            canvas.scene.copy_selected()

    def _paste_shortcut(self):
        if gremlin.shared_state.is_running and not self._focus_wants_text_paste():
            return
        if self._focus_wants_text_paste():
            focus = QtWidgets.QApplication.focusWidget()
            if isinstance(focus, QtWidgets.QAbstractSpinBox):
                line = focus.lineEdit()
                if line is not None:
                    line.paste()
                    return
            if focus is not None and hasattr(focus, "paste"):
                focus.paste()
            return
        if not self._selected_page_id():
            return
        canvas = getattr(self, "canvas", None)
        if canvas is not None and alive(canvas) and canvas.scene.has_widget_clipboard():
            canvas.scene.paste_clipboard()
            return
        if clipboard_has_image() and self.canvas.paste_clipboard_image():
                return

    def _cleanup_ui(self, *_args):
        """Disconnect scene/manager/profile hooks before Qt tears the widget down."""
        if getattr(self, "_cleaned", False):
            return
        self._cleaned = True
        if getattr(self, "scene", None) is not None and self.scene.dirty:
            self.scene.save_later()
        try:
            self.scene.changed.disconnect(self._on_scene_ui)
        except Exception:
            pass
        try:
            self.scene.selection_changed.disconnect(self._refresh_action_banner)
        except Exception:
            pass
        if self._overlay_manager is not None:
            try:
                self._overlay_manager.visibility_changed.disconnect(self._refresh_overlay_button)
                try:
                    self._overlay_manager.websocket_status_changed.disconnect(self._refresh_overlay_button)
                except Exception:
                    pass
            except Exception:
                pass
        if getattr(self, "_profile_hooks", False):
            try:
                el = gremlin.event_handler.EventListener()
                el.profile_loaded.disconnect(self.refresh_profile_title)
                el.profile_unloaded.disconnect(self.refresh_profile_title)
                el.profile_start.disconnect(self._on_profile_runtime_changed)
                el.profile_stopped.disconnect(self._on_profile_runtime_changed)
            except Exception:
                pass
            self._profile_hooks = False
        canvas = getattr(self, "canvas", None)
        if canvas is not None and alive(canvas):
            try:
                canvas.detach_from_scene()
            except Exception:
                pass
            try:
                canvas.detach_bus()
            except Exception:
                pass
        inspector = getattr(self, "inspector", None)
        if inspector is not None and alive(inspector):
            try:
                inspector._detach_scene()
            except Exception:
                pass

    @property
    def inputCount(self) -> int:
        return 0

    @property
    def inputWidgetCount(self) -> int:
        return 0

    def isLoaded(self) -> bool:
        return True

    def ensureLoaded(self):
        if self._overlay_manager is not None:
            self._overlay_manager._ensure_current_profile_scene()
        self.refresh_profile_title()

    def refresh(self, emit=True, force=False, **kwargs):
        self.refresh_profile_title()

    def refresh_ui(self):
        self.refresh_profile_title()

    def _on_zoom_slider(self, value: int):
        canvas = getattr(self, "canvas", None)
        if canvas is not None and alive(canvas):
            canvas.set_zoom(value / 100.0)
        zoom_value = getattr(self, "_zoom_value", None)
        if zoom_value is not None and alive(zoom_value):
            zoom_value.setText(f"{int(value)}%")

    def _set_zoom_percent(self, percent: int):
        slider = getattr(self, "_zoom_slider", None)
        if slider is not None and alive(slider):
            slider.setValue(int(percent))
        else:
            self._on_zoom_slider(int(percent))

    def _on_canvas_zoom(self, zoom: float):
        percent = round(float(zoom) * 100)
        slider = getattr(self, "_zoom_slider", None)
        if slider is not None and alive(slider):
            with QtCore.QSignalBlocker(slider):
                slider.setValue(percent)
        zoom_value = getattr(self, "_zoom_value", None)
        if zoom_value is not None and alive(zoom_value):
            zoom_value.setText(f"{percent}%")

    def _toolbar(self) -> QtWidgets.QWidget:
        bar = QtWidgets.QWidget()
        layout = QtWidgets.QHBoxLayout(bar)
        layout.setContentsMargins(0, 0, 0, 0)
        self._overlay_button = QDataPushButton(
            "Show Overlay/Web",
            tooltip=(
                "Show or hide the selected page in a live window or a browser. "
                "While shown from this button, all designer-visible widgets are drawn "
                "(visibility conditions are ignored until Hide or profile Activate)."
            ),
            clicked=self._toggle_overlay,
        )
        self._overlay_button_base_tip = self._overlay_button.toolTip()
        self._control_button = QDataPushButton(
            "Runtime control…",
            tooltip="Open the Overlay/Web control panel. Controls are active while the profile is running.",
            clicked=self._open_runtime_control,
        )
        self._interactive_box = QtWidgets.QCheckBox("Interactive")
        self._interactive_box.setToolTip(
            "On this page’s live overlay, touch or click widgets bound to a virtual device or GEX state. "
            "Physical bindings stay display-only. Empty space stays click-through."
        )
        self._interactive_box.setChecked(bool(self.scene.canvas.get("interactive")))
        self._interactive_box.toggled.connect(self._set_interactive)
        self._hints_box = QtWidgets.QCheckBox("Hints")
        self._hints_box.setToolTip(
            "Show or hide the action banner at the top of the canvas. The banner lists mouse and key actions for the current selection."
        )
        self._hints_box.setChecked(_banner_pref_visible())
        self._pane_box = QtWidgets.QCheckBox("Selection pane")
        self._pane_box.setToolTip("Show a PowerPoint-style list of widgets: name, type, show/hide, lock, group.")
        self._pane_box.setChecked(_pane_pref_visible())
        vars_btn = QDataPushButton(
            "Variables",
            tooltip="Define overlay variables such as %mining_signature%. Right-click a row to copy, edit, or delete.",
            clicked=self._open_variables,
        )
        self._vars_btn = vars_btn
        undo = QDataPushButton("Undo", clicked=self.scene.undo)
        self._undo_btn = undo
        redo = QDataPushButton("Redo", clicked=self.scene.redo)
        self._redo_btn = redo
        for widget in (
            self._interactive_box,
            self._pane_box,
            self._overlay_button,
            self._control_button,
            vars_btn,
            undo,
            redo,
        ):
            layout.addWidget(widget)
        layout.addStretch()
        layout.addWidget(self._hints_box)
        zoom_label = QtWidgets.QLabel("Zoom")
        self._zoom_slider = QtWidgets.QSlider(QtCore.Qt.Horizontal)
        self._zoom_slider.setRange(25, 400)
        self._zoom_slider.setValue(100)
        self._zoom_slider.setFixedWidth(140)
        self._zoom_slider.setToolTip(
            "Scale the designer canvas. Does not change the overlay resolution. Ctrl+wheel, Ctrl+0 reset."
        )
        self._zoom_slider.valueChanged.connect(self._on_zoom_slider)
        self._zoom_value = QtWidgets.QLabel("100%")
        self._zoom_value.setMinimumWidth(44)
        reset_zoom = QDataPushButton(
            "Fit",
            tooltip="Zoom the designer so the whole overlay fits in the center view",
            clicked=self._fit_canvas_to_viewport,
            width=48,
        )
        layout.addWidget(zoom_label)
        layout.addWidget(self._zoom_slider)
        layout.addWidget(self._zoom_value)
        layout.addWidget(reset_zoom)
        self._refresh_overlay_button()
        return bar

    def _page_bar(self) -> QtWidgets.QWidget:
        panel = QtWidgets.QWidget()
        layout = QtWidgets.QVBoxLayout(panel)
        layout.setContentsMargins(0, 0, 0, 0)
        add_widget = Buttons.getAddWidget(label="New Page", tooltip="Add a page to this output", callback=self._add_page)
        add_widget.setAccessibleName("Add a new page")
        import_btn = Buttons.getFolderWidget(
            tooltip="Import Overlay/Web from a package or layout JSON file",
            callback=self._import_overlay,
        )
        import_btn.setAccessibleName("Import Overlay/Web")
        export_btn = Buttons.getSaveWidget(
            tooltip="Export all Overlay/Web pages as a package or layout JSON file",
            callback=self._export_overlay,
        )
        export_btn.setAccessibleName("Export Overlay/Web")
        self._delete_page_button = Buttons.getDeleteWidget(
            tooltip="Delete the selected page", callback=self._delete_selected_page
        )
        self._delete_page_button.setAccessibleName("Delete the selected page")
        layout.addWidget(
            getHContainer(
                ["Overlays", "||", add_widget, import_btn, export_btn, self._delete_page_button],
                right_stretch=False,
                widget_only=True,
            )
        )

        self._output_tabs = QtWidgets.QTabWidget()
        self._output_tabs.setAccessibleName("Overlay output")
        self._output_tabs.setTabPosition(QtWidgets.QTabWidget.TabPosition.West)
        self._output_tabs.setStyleSheet(Color().cssVerticalTab() + "QTabBar::tab { min-height: 44px; }")
        self._page_lists = {}
        for mode, (label, description) in _OUTPUT_MODES.items():
            pages = QtWidgets.QListWidget()
            pages.setAccessibleName(description + " overlays")
            pages.setDragDropMode(QtWidgets.QAbstractItemView.DragDropMode.InternalMove)
            pages.setContextMenuPolicy(QtCore.Qt.ContextMenuPolicy.CustomContextMenu)
            pages.currentItemChanged.connect(self._on_page_selected)
            pages.itemDoubleClicked.connect(lambda item: self._rename_page(item.data(QtCore.Qt.ItemDataRole.UserRole)))
            pages.customContextMenuRequested.connect(lambda pos, view=pages: self._page_menu(view, pos))
            pages.model().rowsMoved.connect(lambda *_, view=pages, output=mode: self._reorder_pages(view, output))
            index = self._output_tabs.addTab(pages, label)
            self._output_tabs.tabBar().setTabData(index, mode)
            self._output_tabs.setTabToolTip(index, description)
            self._page_lists[mode] = pages
        self._output_tabs.setFixedHeight(self._output_tabs.tabBar().sizeHint().height() + 4)
        self._output_tabs.currentChanged.connect(self._on_output_changed)
        layout.addWidget(self._output_tabs)
        return panel

    def _selected_output(self) -> str:
        return self._output_tabs.tabBar().tabData(self._output_tabs.currentIndex())

    def _selected_page_id(self) -> str | None:
        page_id = self.scene.active_page_id
        if hasattr(self, "_output_tabs"):
            mode = normalize_background_mode(self.scene.canvas.get("background_mode"))
            if mode != self._selected_output():
                return None
        return page_id

    def _on_scene_ui(self):
        if not alive(self):
            return
        if not gremlin.util.is_ui_thread():
            on_ui(self, self._on_scene_ui)
            return
        self._refresh_page_lists()
        mode = self._selected_output()
        if mode != self._output_info_mode:
            self._output_headers.setCurrentIndex(self._output_tabs.currentIndex())
            self._output_info.setText(_OUTPUT_INSTRUCTIONS[mode])
            self._output_info_mode = mode
        has_page = bool(self._selected_page_id())
        self._delete_page_button.setEnabled(has_page and len(self.scene.pages) > 1)
        self._canvas_stack.setCurrentWidget(self._canvas_page if has_page else self._empty_output)
        self._refresh_web_palette()
        self._palette_panel.setVisible(has_page)
        self.inspector.setVisible(has_page)
        self._interactive_box.setVisible(has_page)
        self._configure_pane_widget(has_page and self._pane_box.isChecked())
        self._refresh_interactive_box()
        self._refresh_overlay_button()
        self._refresh_action_banner()

    def _build_websocket_url_bar(self):
        tooltip = "Open the selected Web page from a device on the same local network."
        self._websocket_url = QDataComboBox(auto_adjust=False, wheel_enabled=False, tooltip=tooltip)
        self._websocket_url.setEditable(True)
        field = QDataLineEdit("", width=220, tooltip=tooltip)
        field.setReadOnly(True)
        field.setAccessibleName("LAN URL")
        self._websocket_url.setLineEdit(field)
        copy_button = Buttons.getCopyWidget("Copy URL to clipboard", callback=self._copy_websocket_url)
        copy_button.setAccessibleName("Copy URL")
        open_button = QDataPushButton(
            "Open in browser",
            tooltip="Open this page in the default browser. Starts a Web preview if needed.",
            clicked=self._open_websocket_url,
            icon=gremlin.util.load_icon("mdi.web", qta_color=Color().blueColor()),
        )
        self._websocket_link_controls = getHContainer(
            ["LAN URL", self._websocket_url, copy_button, open_button],
            right_stretch=False,
            widget_only=True,
        )

        config_widget = QIconPushButton(
            "Configure…",
            icon=Icons.gearIcon(), icon_size=18,
            tooltip="Configures the web server",
            clicked=self._configure_web_overlay,
        )
        return getHContainer([self._websocket_link_controls, config_widget, "||"], widget_only=True)

    def _configure_web_overlay(self):
        from gremlin.ui.dialogs import OverlayWebConfigureDialog

        if OverlayWebConfigureDialog(self).exec() == QtWidgets.QDialog.DialogCode.Accepted:
            self._refresh_overlay_button()

    def _copy_websocket_url(self):
        url = self._websocket_url.currentText()
        if url:
            QtWidgets.QApplication.clipboard().setText(url)
            QtWidgets.QToolTip.showText(QtGui.QCursor.pos(), "URL copied", self)

    def _open_websocket_url(self):
        manager = self._overlay_manager
        page_id = self._selected_page_id()
        if not page_id or not self._web_controls_enabled():
            return
        if manager is not None and not manager.websocket_http_port(page_id):
            manager.show_overlay(auto=bool(gremlin.shared_state.is_running), page_ids=[page_id])
            if not manager.websocket_http_port(page_id):
                gremlin.ui.ui_common.MessageBoxWarning(
                    "Web Server", "Could not start the Web server.",
                    informative_text=manager.websocket_last_error(page_id) or None, parent=self,
                )
                return
            self._refresh_overlay_button()
        url = self._websocket_url.currentText()
        if url and not QtGui.QDesktopServices.openUrl(QtCore.QUrl(url)):
            gremlin.ui.ui_common.MessageBoxWarning("Web Server", "Could not open the default browser.", parent=self)

    def _refresh_websocket_url(self, page_id, visible):
        row = getattr(self, "_websocket_url_bar", None)
        if not alive(row):
            return
        canvas = self.scene.canvas_for(page_id)
        enabled = bool(page_id and is_websocket_mode(canvas) and self._web_controls_enabled())
        row.setVisible(hasattr(self, "_output_tabs") and self._selected_output() == "websocket")
        self._websocket_link_controls.setVisible(enabled)
        if not enabled:
            self._websocket_url_signature = None
            return

        port = gremlin.config.Configuration().overlay_web_port
        signature = (page_id, port, visible)
        if signature == self._websocket_url_signature:
            return
        urls = [overlay_web_url(ip, port, page_id) for ip in lan_ipv4_addresses()]
        box = self._websocket_url
        selected_host = QtCore.QUrl(box.currentText()).host()
        index = next((i for i, url in enumerate(urls) if QtCore.QUrl(url).host() == selected_host), 0)
        box.clear()
        box.addItems(urls)
        box.setCurrentIndex(index)
        self._websocket_url_signature = signature

    def _web_controls_enabled(self):
        if self._overlay_manager is not None:
            return self._overlay_manager.web_services_enabled
        return gremlin.config.Configuration().overlay_web_services_enabled

    def _refresh_action_banner(self):
        if not alive(self):
            return
        if not gremlin.util.is_ui_thread():
            on_ui(self, self._refresh_action_banner)
            return
        if gremlin.shared_state.is_running:
            return
        banner = getattr(self, "_action_banner", None)
        if banner is None or not alive(banner):
            return
        title, body = action_banner_content(self.scene)
        banner.set_content(title, body)

    def _set_hints_visible(self, visible: bool, persist: bool = True):
        banner = getattr(self, "_action_banner", None)
        if banner is not None and Shiboken.isValid(banner):
            banner.setVisible(bool(visible))
        box = getattr(self, "_hints_box", None)
        if box is not None and Shiboken.isValid(box) and box.isChecked() != bool(visible):
            with QtCore.QSignalBlocker(box):
                box.setChecked(bool(visible))
        if persist:
            _set_banner_pref_visible(bool(visible))

    def _configure_pane_widget(self, visible: bool):
        pane = getattr(self, "_selection_pane", None)
        if pane is None or not Shiboken.isValid(pane):
            return
        if visible and self._selected_page_id():
            pane.setMinimumWidth(_PANE_MIN_WIDTH)
            pane.setMaximumWidth(_PANE_MAX_WIDTH)
            pane.setVisible(True)
        else:
            pane.setMinimumWidth(0)
            pane.setMaximumWidth(0)
            pane.setVisible(False)

    def _apply_splitter_sizes(self, visible: bool):
        splitter = getattr(self, "_splitter", None)
        if splitter is None or not Shiboken.isValid(splitter):
            return
        # Always open side panels at their full default widths (not a shrunk remnant).
        insp = _INSPECTOR_WIDTH
        pane_w = _PANE_DEFAULT_WIDTH if visible else 0
        if visible:
            stored = int(getattr(self, "_pane_width", 0) or 0)
            if stored >= _PANE_MIN_WIDTH:
                pane_w = min(_PANE_MAX_WIDTH, stored)
        total = splitter.width()
        if total < 200:
            total = 700 + pane_w + insp
        handles = splitter.handleWidth() * max(0, splitter.count() - 1)
        canvas_w = total - pane_w - insp - handles
        canvas_w = max(canvas_w, 200)
        splitter.setCollapsible(1, not visible)
        splitter.setSizes([canvas_w, pane_w, insp])

    def _ensure_splitter_layout(self):
        if not alive(self):
            return
        splitter = getattr(self, "_splitter", None)
        pane = getattr(self, "_selection_pane", None)
        box = getattr(self, "_pane_box", None)
        if splitter is None or pane is None or not Shiboken.isValid(splitter) or not Shiboken.isValid(pane):
            return
        visible = bool(box.isChecked()) if box is not None and Shiboken.isValid(box) else False
        self._configure_pane_widget(visible)
        canvas_w, pane_w, inspector_w = splitter.sizes()
        pane_ok = (pane_w >= _PANE_MIN_WIDTH) if visible else (pane_w <= 2)
        if canvas_w >= 160 and pane_ok and inspector_w >= _INSPECTOR_WIDTH - 8:
            return
        self._apply_splitter_sizes(visible)

    def _fit_canvas_to_viewport(self):
        """Zoom the designer so the overlay canvas fits in the center scroll area."""
        if not alive(self):
            return
        scroll = getattr(self, "_canvas_scroll", None)
        canvas = getattr(self, "canvas", None)
        if scroll is None or canvas is None or not alive(scroll) or not alive(canvas):
            return
        viewport = scroll.viewport()
        if viewport is None or not alive(viewport):
            return
        content = canvas._content_rect()
        cw = max(1.0, float(content.width()))
        ch = max(1.0, float(content.height()))
        # Leave a little margin so the border is not clipped.
        margin = 24.0
        vw = max(64.0, float(viewport.width()) - margin)
        vh = max(64.0, float(viewport.height()) - margin)
        zoom = min(vw / cw, vh / ch, 1.0)
        zoom = max(0.25, min(4.0, zoom))
        zoom = round(zoom * 100.0) / 100.0
        self._set_zoom_percent(round(zoom * 100))
        # Center after the canvas resizes to the new zoom.
        QtCore.QTimer.singleShot(0, lambda: self._center_canvas_viewport())

    def _center_canvas_viewport(self):
        canvas = getattr(self, "canvas", None)
        if canvas is None or not alive(canvas):
            return
        try:
            rect = QtCore.QRectF(canvas._content_rect())
            canvas.center_on_scene_rect(rect)
        except Exception:
            pass

    def _initial_layout_pass(self):
        """Full side panels + autofit canvas once the Overlay tab is shown."""
        if not self._selected_page_id():
            return
        self._ensure_splitter_layout()
        self._apply_splitter_sizes(
            bool(self._pane_box.isChecked()) if getattr(self, "_pane_box", None) is not None else True
        )
        self._fit_canvas_to_viewport()
        self._did_initial_fit = True

    def _set_pane_visible(self, visible: bool, persist: bool = True):
        box = getattr(self, "_pane_box", None)
        if box is not None and Shiboken.isValid(box) and box.isChecked() != bool(visible):
            with QtCore.QSignalBlocker(box):
                box.setChecked(bool(visible))
        splitter = getattr(self, "_splitter", None)
        if splitter is not None and Shiboken.isValid(splitter) and not visible:
            sizes = splitter.sizes()
            if sizes[1] >= _PANE_MIN_WIDTH:
                self._pane_width = sizes[1]
        self._configure_pane_widget(bool(visible))
        self._pane_collapsed = not bool(visible)
        if splitter is not None and Shiboken.isValid(splitter):
            self._apply_splitter_sizes(bool(visible))
        if persist:
            _set_pane_pref_visible(bool(visible))

    def _refresh_page_lists(self):
        grouped = {mode: [] for mode in _OUTPUT_MODES}
        for page in self.scene.pages:
            mode = normalize_background_mode(page["canvas"].get("background_mode"))
            grouped[mode].append((page["id"], str(page.get("name") or "Overlay")))
        active_mode = normalize_background_mode(self.scene.canvas.get("background_mode"))
        active_key = (self.scene.active_page_id, active_mode)
        if active_key != self._active_page_key:
            self._active_page_key = active_key
            with QtCore.QSignalBlocker(self._output_tabs):
                self._output_tabs.setCurrentWidget(self._page_lists[active_mode])

        role = QtCore.Qt.ItemDataRole.UserRole
        for mode, pages in self._page_lists.items():
            previous = [(pages.item(row).data(role), pages.item(row).text()) for row in range(pages.count())]
            with QtCore.QSignalBlocker(pages):
                if previous != grouped[mode]:
                    pages.clear()
                    for page_id, name in grouped[mode]:
                        item = QtWidgets.QListWidgetItem(name)
                        item.setData(role, page_id)
                        item.setToolTip(name)
                        pages.addItem(item)
                if mode == active_mode:
                    for row, (page_id, _) in enumerate(grouped[mode]):
                        if page_id == self.scene.active_page_id:
                            pages.setCurrentRow(row)
                            break

    def _on_output_changed(self, _index: int):
        pages = self._output_tabs.currentWidget()
        item = pages.currentItem() or pages.item(0)
        if item:
            self._on_page_selected(item)
        else:
            self._on_scene_ui()

    def _on_page_selected(self, item, _previous=None):
        if item is None:
            return
        if not self.scene.set_active_page(item.data(QtCore.Qt.ItemDataRole.UserRole)):
            self._on_scene_ui()
        QtCore.QTimer.singleShot(0, self._initial_layout_pass)

    def _rename_page(self, page_id):
        page = self.scene.page_by_id(page_id)
        if page is None:
            return
        name, ok = QtWidgets.QInputDialog.getText(
            self, "Rename Overlay/Web page", "Name:", text=str(page.get("name") or "")
        )
        if ok and not gremlin.shared_state.is_running and self.scene.page_by_id(page_id):
            self.scene.rename_page(name, page_id)

    def _reorder_pages(self, pages, mode):
        role = QtCore.Qt.ItemDataRole.UserRole
        reordered = iter(pages.item(row).data(role) for row in range(pages.count()))
        order = [
            next(reordered) if normalize_background_mode(page["canvas"].get("background_mode")) == mode else page["id"]
            for page in self.scene.pages
        ]
        self.scene.reorder_pages(order)

    def _page_menu(self, pages, pos):
        item = pages.itemAt(pos)
        if item is None or gremlin.shared_state.is_running:
            return
        page_id = item.data(QtCore.Qt.ItemDataRole.UserRole)
        menu = QtWidgets.QMenu(self)
        rename = menu.addAction("Rename")
        duplicate = menu.addAction("Duplicate")
        move = menu.addMenu("Move to output")
        destinations = {
            move.addAction(label): mode for mode, (_, label) in _OUTPUT_MODES.items()
            if mode != self._selected_output()
        }
        delete = menu.addAction("Delete")
        delete.setEnabled(len(self.scene.pages) > 1)
        chosen = menu.exec(pages.viewport().mapToGlobal(pos))
        if gremlin.shared_state.is_running or self.scene.page_by_id(page_id) is None:
            return
        if chosen is rename:
            self._rename_page(page_id)
        elif chosen is duplicate:
            self.scene.duplicate_page(page_id)
        elif chosen in destinations:
            self.scene.set_active_page(page_id)
            self.scene.set_page_output_mode(destinations[chosen])
        elif chosen is delete:
            self._delete_page(page_id)

    def _add_page(self):
        if not gremlin.shared_state.is_running:
            self.scene.add_page(output_mode=self._selected_output())
            QtCore.QTimer.singleShot(0, self._initial_layout_pass)

    def _delete_selected_page(self):
        page_id = self._selected_page_id()
        if page_id and not gremlin.shared_state.is_running:
            self._delete_page(page_id)

    def _delete_page(self, page_id):
        if len(self.scene.pages) <= 1:
            QtWidgets.QMessageBox.information(self, "Overlay/Web", "Keep at least one overlay page.")
            return
        page = self.scene.page_by_id(page_id)
        name = (page or {}).get("name") or "this page"
        confirm = QtWidgets.QMessageBox.question(
            self,
            "Delete Overlay/Web page",
            f"Delete “{name}”? Widgets on this page are removed from the layout.",
        )
        if confirm == QtWidgets.QMessageBox.Yes and not gremlin.shared_state.is_running and self.scene.page_by_id(page_id):
            self.scene.delete_page(page_id)

    def _palette(self) -> QtWidgets.QWidget:
        panel = QtWidgets.QWidget()
        panel.setMinimumWidth(_PALETTE_MIN_WIDTH)
        panel.setMaximumWidth(_PALETTE_MAX_WIDTH)
        layout = QtWidgets.QVBoxLayout(panel)
        layout.setContentsMargins(6, 6, 6, 6)
        layout.setSpacing(6)

        view_row = QtWidgets.QWidget()
        view_layout = QtWidgets.QHBoxLayout(view_row)
        view_layout.setContentsMargins(0, 0, 0, 0)
        view_layout.setSpacing(8)
        view_layout.addWidget(QtWidgets.QLabel("Widgets"))
        self._palette_view = _palette_view_mode()
        view_layout.addStretch(1)
        view_mode = QDataRadioButtonGroup(
            [("", mode, mode.title()) for mode in _PALETTE_VIEWS],
            value=self._palette_view,
            callback=self._on_palette_view,
            add_stretch=False,
        )
        view_mode.setAccessibleName("Widget palette view")
        for button in view_mode.findChildren(QDataRadioButton):
            button.setAccessibleName(button.toolTip())
            button.setIcon(gremlin.util.load_icon(_PALETTE_VIEWS[button.data], use_qta=True))
        view_layout.addWidget(view_mode)
        layout.addWidget(view_row)
        layout.addWidget(QHorizontalLine())
        layout.addSpacing(4)

        self._palette_widgets_host = QtWidgets.QWidget()
        self._palette_widgets_layout = QtWidgets.QVBoxLayout(self._palette_widgets_host)
        self._palette_widgets_layout.setContentsMargins(0, 0, 0, 0)
        self._palette_widgets_layout.setSpacing(6)
        layout.addWidget(self._palette_widgets_host)
        self._rebuild_palette_widgets()

        layout.addSpacing(8)
        layout.addWidget(QtWidgets.QLabel("Templates"))
        templates_host, templates_flow = getFlowContainer()
        for name, tip, factory in TEMPLATES:
            btn = TemplateButton(name, editable=False)
            btn.setToolTip(tip)
            btn.apply_requested.connect(button_callback(self._apply_template, name, factory))
            templates_flow.addWidget(btn)
        layout.addWidget(templates_host)

        saved_header = QtWidgets.QWidget()
        saved_row = QtWidgets.QHBoxLayout(saved_header)
        saved_row.setContentsMargins(0, 0, 0, 0)
        saved_row.setSpacing(4)
        saved_row.addWidget(QtWidgets.QLabel("Saved templates"))
        add_template = Buttons.getAddWidget(
            label=None,
            tooltip="Save the current widgets as a global template (not profile-specific)",
            callback=self._save_template,
        )
        add_template.setFixedSize(24, 24)
        saved_row.addWidget(add_template)
        saved_row.addStretch()
        layout.addWidget(saved_header)
        self._user_templates_host = QtWidgets.QWidget()
        self._user_templates_layout = QtWidgets.QVBoxLayout(self._user_templates_host)
        self._user_templates_layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self._user_templates_host)
        self._refresh_user_templates()
        layout.addStretch()
        bg = Color().actionBackgroundColor()
        panel.setStyleSheet(f"QWidget {{ background: {bg}; }}")
        scroll = QtWidgets.QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarAlwaysOff)
        scroll.setWidget(panel)
        scroll.setMinimumWidth(220)
        scroll.setMaximumWidth(320)
        self._palette_scroll = scroll
        return scroll

    def _on_palette_view(self, mode: str):
        self._palette_view = mode if mode in _PALETTE_VIEWS else _PALETTE_DEFAULT_VIEW
        _set_palette_view_mode(self._palette_view)
        self._rebuild_palette_widgets()

    def _palette_type_button(self, widget_type: str) -> QDataPushButton:
        preset = WIDGET_PRESETS.get(widget_type)
        title = preset[0] if preset else WIDGET_TITLES.get(widget_type, widget_type)
        tip = WIDGET_TOOLTIPS.get(widget_type) or f"Add a {title}."
        if widget_type in WEB_COMPONENTS:
            component = WEB_COMPONENTS[widget_type][1]
            tip = f"{title}. Drag onto a Web page or click to add. Open in browser to use it."
            if component.startswith("sc:"):
                tip += " Requires the Star Citizen cockpit plugin."
            elif component == "sc-shields-demo":
                tip += " Standalone simulation with no game input."
        elif preset:
            tip += "\n\nDrag onto the canvas or click to add. Configure actions in Output mappings."
            if preset[3].get("svg_annunciator"):
                tip = f"{title}. Bind the lamp under Input Bindings > Status light. Drag onto the canvas or click to add."
        if not preset and widget_type not in ("annunciator_grid", "cockpit_panel", "custom_gauge", "custom_button"):
            tip = f"{tip}\n\nClick to add. With a widget selected, click to change its type."
        return WidgetPaletteButton(
            widget_type,
            title,
            tip,
            self._palette_view == "icons",
            clicked=button_callback(self._add_widget, widget_type),
        )

    def _rebuild_palette_widgets(self):
        layout = getattr(self, "_palette_widgets_layout", None)
        if layout is None:
            return
        while layout.count():
            item = layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                gremlin.util.delete_widget(widget)
            child = item.layout()
            if child is not None:
                gremlin.util.clear_layout(child)
        wrap_mode = getattr(self, "_palette_view", _palette_view_mode()) != "list"
        self._web_palette_widgets = []
        for index, (title, types) in enumerate(PALETTE_GROUPS):
            first = layout.count()
            if wrap_mode and index > 0:
                layout.addWidget(QHorizontalLine())
            layout.addWidget(QtWidgets.QLabel(title))
            if wrap_mode:
                host, flow = getFlowContainer()
                for widget_type in types:
                    flow.addWidget(self._palette_type_button(widget_type))
                layout.addWidget(host)
            else:
                for widget_type in types:
                    layout.addWidget(self._palette_type_button(widget_type))
            if all(key in WEB_COMPONENTS for key in types):
                self._web_palette_widgets.extend(layout.itemAt(i).widget() for i in range(first, layout.count()))
        self._refresh_web_palette()

    def _refresh_web_palette(self):
        visible = is_websocket_mode(self.scene.canvas)
        for widget in self._web_palette_widgets:
            widget.setVisible(visible)

    def _add_widget(self, widget_type: str):
        if gremlin.shared_state.is_running or (widget_type in WEB_COMPONENTS and not is_websocket_mode(self.scene.canvas)):
            return
        if widget_type in ("custom_gauge", "custom_button"):
            self._add_designed_widget(widget_type)
            return
        if widget_type == "annunciator_grid":
            self._add_annunciator_grid()
            return
        preset = WIDGET_PRESETS.get(widget_type)
        if not preset and widget_type != "cockpit_panel" and self.scene.convert_selected(widget_type):
            self.canvas.setFocus()
            return
        size = preset[2] if preset else DEFAULT_SIZES.get(widget_type, (80, 80))
        if widget_type == "streamdeck":
            size = self._streamdeck_add_size()
        x, y = self._viewport_add_origin(int(size[0]), int(size[1]))
        item = self.scene.add_widget(widget_type, x, y)
        if widget_type == "streamdeck" and item:
            item["w"] = int(size[0])
            item["h"] = int(size[1])
            self.scene._emit()
        self.canvas.setFocus()

    def _add_annunciator_grid(self):
        dialog = QtWidgets.QDialog(self)
        dialog.setWindowTitle("Annunciator Grid")
        form = QtWidgets.QFormLayout(dialog)
        rows = QtWidgets.QSpinBox(dialog)
        columns = QtWidgets.QSpinBox(dialog)
        for field, default in ((rows, 3), (columns, 5)):
            field.setRange(1, ANNUNCIATOR_GRID_LIMIT)
            field.setValue(default)
        form.addRow("Rows", rows)
        form.addRow("Columns", columns)
        backplate = QtWidgets.QCheckBox("Brushed metal backplate", dialog)
        backplate.setChecked(True)
        form.addRow(backplate)
        sample = QtWidgets.QCheckBox("Sample aircraft legends", dialog)
        sample.setChecked(True)
        form.addRow(sample)

        def update_sample_availability():
            sample.setEnabled((rows.value(), columns.value()) == (3, 5))

        rows.valueChanged.connect(update_sample_availability)
        columns.valueChanged.connect(update_sample_availability)
        buttons = QtWidgets.QDialogButtonBox(
            QtWidgets.QDialogButtonBox.StandardButton.Ok | QtWidgets.QDialogButtonBox.StandardButton.Cancel, dialog
        )
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        form.addRow(buttons)
        if dialog.exec() != QtWidgets.QDialog.DialogCode.Accepted:
            return
        items = annunciator_grid_items(
            rows.value(), columns.value(), 0, 0, backplate=backplate.isChecked(), sample=sample.isChecked(),
        )
        x, y = self._viewport_add_origin(
            max(item["x"] + item["w"] for item in items), max(item["y"] + item["h"] for item in items),
        )
        if self.scene.canvas.get("snap_to_grid"):
            grid = max(1, int(self.scene.canvas.get("grid_size", 8)))
            x, y = round(x / grid) * grid, round(y / grid) * grid
        for item in items:
            item["x"] += x
            item["y"] += y
        self.scene.add_widgets(items)
        self.canvas.setFocus()

    def _add_designed_widget(self, widget_type):
        from .button_designer import ButtonDesigner
        from .gauge_designer import GaugeDesigner

        page_id = self._selected_page_id()
        if not page_id:
            return
        designer = GaugeDesigner if widget_type == "custom_gauge" else ButtonDesigner
        dialog = designer(self.scene, parent=self)
        if dialog.exec() != QtWidgets.QDialog.DialogCode.Accepted:
            return
        if gremlin.shared_state.is_running or self._selected_page_id() != page_id:
            return
        item = dialog.result_widget()
        item["x"], item["y"] = self._viewport_add_origin(item["w"], item["h"])
        self.scene.add_widgets([item])
        self.canvas.setFocus()

    def _streamdeck_add_size(self) -> tuple[int, int]:
        try:
            from gremlin.ui.streamdeck_device import StreamDeckBridge

            from .widgets import streamdeck_preferred_size

            bridge = StreamDeckBridge()
            device_id = bridge.resolve_overlay_device_id("")
            info = bridge.devices.get(device_id, {}) if device_id else {}
            return streamdeck_preferred_size((info or {}).get("type"))
        except Exception:
            return DEFAULT_SIZES.get("streamdeck", (320, 208))

    def _viewport_add_origin(self, width: int, height: int) -> tuple[int, int]:
        scroll = getattr(self, "_canvas_scroll", None)
        canvas_w = max(1, int(self.scene.canvas.get("width") or 1280))
        canvas_h = max(1, int(self.scene.canvas.get("height") or 720))
        if scroll is not None:
            viewport = scroll.viewport()
            center = self.canvas.mapFrom(viewport, viewport.rect().center())
            scene = self.canvas.map_to_scene(QtCore.QPointF(center))
            x = int(scene.x() - width / 2)
            y = int(scene.y() - height / 2)
        else:
            x = int(canvas_w / 2 - width / 2)
            y = int(canvas_h / 2 - height / 2)
        return max(0, min(canvas_w - width, x)), max(0, min(canvas_h - height, y))

    def _apply_template(self, title: str, factory):
        if gremlin.shared_state.is_running:
            return
        items = factory()
        if not items:
            if title.lower().startswith("blank"):
                self.scene.clear_widgets()
            return
        self.scene.add_widgets(items)

    def _refresh_user_templates(self):
        layout = getattr(self, "_user_templates_layout", None)
        if layout is None:
            return
        while layout.count():
            item = layout.takeAt(0)
            widget = item.widget()
            if widget:
                gremlin.util.delete_widget(widget)
        entries = list_user_templates()
        if not entries:
            hint = QtWidgets.QLabel("None yet — use + to save the current widgets.")
            hint.setWordWrap(True)
            layout.addWidget(hint)
            return
        for name, tip, factory, filename in entries:
            btn = TemplateButton(name, editable=True)
            btn.setToolTip(f"{tip}. Click to apply. Right-click to update with the current widgets or delete.")
            btn.apply_requested.connect(button_callback(self._apply_template, name, factory))
            btn.update_requested.connect(button_callback(self._update_template, filename, name))
            btn.delete_requested.connect(button_callback(self._delete_template, filename, name))
            layout.addWidget(btn)

    def _update_template(self, filename: str, title: str):
        if not self.scene.widgets:
            QtWidgets.QMessageBox.information(self, "Overlay/Web", "Add widgets before updating a template.")
            return
        try:
            update_user_template(filename, self.scene.widgets)
        except Exception as err:
            QtWidgets.QMessageBox.warning(self, "Overlay/Web", f"Could not update template:\n{err}")
            return
        self._refresh_user_templates()
        QtWidgets.QToolTip.showText(QtGui.QCursor.pos(), f"Updated {title}", self)

    def _delete_template(self, filename: str, title: str):
        try:
            delete_user_template(filename)
        except Exception as err:
            QtWidgets.QMessageBox.warning(self, "Overlay/Web", f"Could not delete template:\n{err}")
            return
        self._refresh_user_templates()
        QtWidgets.QToolTip.showText(QtGui.QCursor.pos(), f"Deleted {title}", self)

    def _save_template(self):
        if not self.scene.widgets:
            QtWidgets.QMessageBox.information(self, "Overlay/Web", "Add widgets before saving a template.")
            return
        name, ok = QtWidgets.QInputDialog.getText(self, "Save template", "Template name:")
        if not ok or not str(name).strip():
            return
        try:
            path = save_user_template(str(name).strip(), self.scene.widgets)
        except Exception as err:
            QtWidgets.QMessageBox.warning(self, "Overlay/Web", f"Could not save template:\n{err}")
            return
        self._refresh_user_templates()
        QtWidgets.QToolTip.showText(QtGui.QCursor.pos(), f"Saved {path}", self)

    def _set_interactive(self, checked: bool):
        if gremlin.shared_state.is_running:
            return
        if bool(self.scene.canvas.get("interactive")) == bool(checked):
            return
        self.scene.canvas["interactive"] = bool(checked)
        self.scene._dirty = True
        self.scene.changed.emit()

    def _refresh_interactive_box(self):
        box = getattr(self, "_interactive_box", None)
        if box is None or not alive(box):
            return
        checked = is_interactive_overlay(self.scene.canvas)
        if box.isChecked() != checked:
            with QtCore.QSignalBlocker(box):
                box.setChecked(checked)

    def _toggle_overlay(self):
        manager = self._overlay_manager
        page_id = self._selected_page_id()
        if not page_id:
            return
        if manager is not None:
            if manager.page_is_visible(page_id):
                manager.hide_overlay_page(page_id)
            else:
                manager.show_overlay(page_ids=[page_id])
            self._refresh_overlay_button()
            return
        if callable(self._overlay_callback):
            self._overlay_callback()
        self._refresh_overlay_button()

    def _open_runtime_control(self):
        manager = self._overlay_manager
        if manager is not None:
            manager.open_control_panel(parent=self)
            return
        from .control_panel import open_overlay_control_panel

        open_overlay_control_panel(self.scene, parent=self)

    def _refresh_overlay_button(self):
        if not alive(self):
            return
        if not gremlin.util.is_ui_thread():
            on_ui(self, self._refresh_overlay_button)
            return
        button = getattr(self, "_overlay_button", None)
        if button is None or not alive(button):
            return
        page_id = self._selected_page_id()
        visible = bool(self._overlay_manager and page_id and self._overlay_manager.page_is_visible(page_id))
        self._refresh_websocket_url(page_id, visible)
        button.setText("Hide Overlay/Web" if visible else "Show Overlay/Web")
        web = bool(page_id and is_websocket_mode(self.scene.canvas_for(page_id)))
        if web and not self._web_controls_enabled():
            button.setEnabled(False)
            button.setToolTip("Enable web services in Options → Overlay/Web.")
            return
        button.setEnabled(bool(page_id))
        base_tip = self._overlay_button_base_tip if page_id else "Add a page to this output to preview it."
        try:
            if visible and web and self._overlay_manager is not None:
                n = self._overlay_manager.websocket_client_count(page_id)
                if n > 0:
                    button.setToolTip(f"Web server live — {n} client{'s' if n != 1 else ''} connected.")
                else:
                    button.setToolTip("Web server is live (waiting for LAN clients).")
                return
        except Exception:
            pass
        button.setToolTip(base_tip)

    def refresh_profile_title(self):
        if not alive(self):
            return
        if not gremlin.util.is_ui_thread():
            on_ui(self, self.refresh_profile_title)
            return
        title = getattr(self, "_title", None)
        if title is not None and alive(title):
            title.setText(f"Overlay/Web — {profile_display_name()}")
        self._refresh_overlay_button()
        # Profile switch replaces scene contents; force panes/canvas to catch up.
        pane = getattr(self, "_selection_pane", None)
        if pane is not None and alive(pane):
            pane._structure_sig = None
            pane._schedule_refresh()
        canvas = getattr(self, "canvas", None)
        if canvas is not None and alive(canvas):
            canvas._on_scene_changed()
        self._active_page_key = None
        self._on_scene_ui()

    def _overlay_file_start(self) -> str:
        sidecar = overlay_path_for_profile()
        if sidecar:
            return sidecar
        xml = profile_xml_path()
        folder = os.path.dirname(xml) if xml else (gremlin.shared_state.data_path or "")
        stem = profile_display_name().replace(" ", "_") or "overlay"
        if stem in ("No profile", "Unsaved profile"):
            stem = "overlay"
        return os.path.join(folder, f"{stem}.overlay.json")

    def _export_overlay(self):
        if gremlin.shared_state.is_running:
            return
        start = self._overlay_file_start().removesuffix(".overlay.json") + PACKAGE_SUFFIX
        path, selected = QtWidgets.QFileDialog.getSaveFileName(
            self,
            "Export Overlay/Web",
            start,
            f"{PACKAGE_FILTER};;Overlay/Web JSON (*.overlay.json *.json)",
        )
        if not path:
            return
        lower = path.casefold()
        package = lower.endswith(PACKAGE_SUFFIX) or (selected == PACKAGE_FILTER and not lower.endswith(".json"))
        try:
            if package:
                if not lower.endswith(PACKAGE_SUFFIX):
                    path += PACKAGE_SUFFIX
                export_package(self.scene, path)
            else:
                if not lower.endswith(".json"):
                    path += ".overlay.json"
                if not self.scene.save(path):
                    raise OSError(path)
        except Exception as err:
            QtWidgets.QMessageBox.warning(self, "Overlay/Web", f"Could not export overlay:\n{err}")
            return
        QtWidgets.QToolTip.showText(QtGui.QCursor.pos(), f"Exported {os.path.basename(path)}", self)

    def _import_overlay(self):
        if gremlin.shared_state.is_running:
            return
        start = self._overlay_file_start()
        directory = os.path.dirname(start) if start else ""
        path, _ = QtWidgets.QFileDialog.getOpenFileName(
            self,
            "Import Overlay/Web",
            directory,
            f"Overlay/Web files (*{PACKAGE_SUFFIX} *.json);;{PACKAGE_FILTER};;Overlay/Web JSON (*.overlay.json *.json)",
        )
        if not path:
            return
        try:
            plan = PackageImport(*read_package(path)) if path.casefold().endswith(PACKAGE_SUFFIX) else None
            result = review_import(self, plan)
            if result is None or gremlin.shared_state.is_running:
                return
            choices, create_states, replace = result
            if plan is not None:
                unbound = plan.install(self.scene, choices, create_states, replace=replace)
                if unbound:
                    QtWidgets.QMessageBox.information(
                        self, "Overlay/Web",
                        f"Imported overlay with {unbound} unbound device input(s). Assign them in the inspector.",
                    )
            elif not self.scene.load(path, replace=replace):
                raise ValueError("The overlay JSON could not be loaded.")
        except Exception as err:
            QtWidgets.QMessageBox.warning(self, "Overlay/Web", f"Could not import overlay:\n{err}")
            return
        self.refresh_profile_title()

    def _open_variables(self):
        if gremlin.shared_state.is_running:
            return
        OverlayVariablesDialog(self.scene, parent=self.window()).exec()

    def showEvent(self, event):
        if hasattr(self, "canvas") and Shiboken.isValid(self.canvas):
            if gremlin.shared_state.is_running:
                self.canvas.detach_bus()
            else:
                self.canvas.attach_bus()
        self._apply_runtime_lock()
        self._refresh_overlay_button()
        super().showEvent(event)
        QtCore.QTimer.singleShot(0, self._initial_layout_pass)

    def hideEvent(self, event):
        if hasattr(self, "canvas") and Shiboken.isValid(self.canvas):
            self.canvas.detach_bus()
        if self.scene.dirty:
            self.scene.save_later()
        self._did_initial_fit = False
        super().hideEvent(event)

    def _on_profile_runtime_changed(self):
        if not alive(self):
            return
        if not gremlin.util.is_ui_thread():
            on_ui(self, self._on_profile_runtime_changed)
            return
        self._apply_runtime_lock()
        if not gremlin.shared_state.is_running:
            self.inspector.rebuild()

    def _apply_runtime_lock(self):
        """While a profile runs: no live input preview and no designer edits."""
        if not alive(self):
            return
        locked = bool(gremlin.shared_state.is_running)
        canvas = getattr(self, "canvas", None)
        if canvas is not None and alive(canvas):
            if locked:
                canvas.detach_bus()
                canvas.update()
            elif self.isVisible():
                canvas.attach_bus()
                canvas.update()
        for attr in ("_palette_panel", "inspector", "_page_bar_widget", "_selection_pane"):
            widget = getattr(self, attr, None)
            if widget is not None and alive(widget):
                widget.setEnabled(not locked)
        # Keep Show Overlay/Web / Runtime control / Hints / Zoom usable; lock edit actions.
        for attr in (
            "_interactive_box",
            "_vars_btn",
            "_undo_btn",
            "_redo_btn",
        ):
            widget = getattr(self, attr, None)
            if widget is not None and alive(widget):
                widget.setEnabled(not locked)
        control = getattr(self, "_control_button", None)
        if control is not None and alive(control):
            control.setEnabled(True)
            control.setToolTip(
                "Open the Overlay/Web control panel. Controls inside are active while the profile is running."
            )
        banner = getattr(self, "_action_banner", None)
        if locked:
            if banner is not None and alive(banner):
                banner.set_content(
                    "Overlay/Web locked",
                    "The profile is running. The Overlay/Web tab is view-only: widgets stay idle (off), "
                    "and editing is disabled until the profile stops. Use <b>Show Overlay/Web</b> to display the selected page.",
                )
                banner.setVisible(True)
        else:
            self._refresh_action_banner()
            box = getattr(self, "_hints_box", None)
            if box is not None and alive(box) and banner is not None and alive(banner):
                banner.setVisible(bool(box.isChecked()))


OverlayDesignerDialog = OverlayDesignerWidget
