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

from __future__ import annotations  # deprecated with python 3.14+

import copy
import enum
import inspect
import json
import logging
import math
import os
import tempfile
import threading
import time
import traceback
from collections.abc import Callable, Iterable
from typing import Any, ClassVar

import anytree
import qtawesome as qta
from PySide6 import QtCore, QtGui, QtWidgets
from PySide6.QtCore import (
    Property,
    QCoreApplication,
    QEasingCurve,
    QEvent,
    QMargins,
    QObject,
    QPoint,
    QPointF,
    QPropertyAnimation,
    QRect,
    QRectF,
    QSequentialAnimationGroup,
    QSize,
    Qt,
    QTimer,
    Slot,
)
from PySide6.QtGui import (
    QBrush,
    QColor,
    QFont,
    QFontMetrics,
    QIcon,
    QKeyEvent,
    QLinearGradient,
    QMouseEvent,
    QPainter,
    QPaintEvent,
    QPalette,
    QPen,
    QPixmap,
    QTextDocument,
    QWheelEvent,
)
from PySide6.QtWidgets import (
    QCheckBox,
    QFrame,
    QHBoxLayout,
    QMainWindow,
    QProxyStyle,
    QPushButton,
    QSizePolicy,
    QStyle,
    QStyledItemDelegate,
    QStyleFactory,
    QTabBar,
    QVBoxLayout,
    QWidget,
)
from shiboken6 import Shiboken

import dinput
import gremlin.config
import gremlin.error
import gremlin.event_handler
import gremlin.joystick_handling
import gremlin.keyboard
import gremlin.remote
import gremlin.shared_state
import gremlin.types
import gremlin.util
from dinput import DeviceSummary
from gremlin import device_profiles
from gremlin.input_types import InputType
from gremlin.singleton_decorator import SingletonDecorator
from gremlin.types import CallbackMode, EventSourceType, HatDirection, Interactions, SyncMode
from gremlin.util import load_icon, load_pixmap

syslog = logging.getLogger("system")


def clearStackedWidget(stacked_widget: QtWidgets.QStackedWidget):
    """deletes the contents of a stacked widget"""
    for i in range(stacked_widget.count() - 1, -1, -1):
        widget = stacked_widget.widget(i)
        stacked_widget.removeWidget(widget)
        gremlin.util.delete_widget(widget)


class Ansi:
    RED = "\033[31m"
    GREEN = "\033[32m"
    YELLOW = "\033[33m"
    ORANGE = "\033[38;5;208m"
    BOLD = "\033[1m"
    RESET = "\033[0m"


QWIDGETSIZE_MAX = 16_777_215


@SingletonDecorator
class Color:
    """general UI color and stylesheet handling"""

    class ColorName(enum.Enum):
        activeColor = 0

    def __init__(self):
        self.theme = "auto"  # default to automatic mode

        # Palette keys match the color accessor names below.
        self._color_map = {
            "dark": {
                "activeColor": "#51f56f",
                "alternateActiveColor": "#4fcc66",
                "inactiveColor": "#686a6e",
                "onColor": "#93f551",
                "offColor": "#6D6D6D",
                "normalColor": "#AAAAAA",
                "disabledColor": "#2E2E2E",
                "normalDarkColor": "#AAAAAA",
                "selectedDockTabBackgroundColor": "#303030",
                "textHighlightColor": "#AFC757",
                "normalLightColor": "#E9E9E9",
                "normalGradientColor": "#A7A7A7",
                "backgroundColor": "#212121",
                "backgroundLighterColor": "#0C0B0B",
                "watermarkColor": "#242424",
                "blueColor": "#34b7eb",
                "orangeColor": "#ebd034",
                "orangeOffColor": "#4e4511",
                "redColor": "#bd542a",
                "greenColor": "#2abd38",
                "yellowColor": "#d9eb34",
                "grayColor": "#949494",
                "groupBoxGreenColor": "#0f8633",
                "groupBoxBlueColor": "#78c5ff",
                "groupBoxOrangeColor": "#f4a261",
                "groupBoxGrayColor": "#949494",
                "buttonGradientStartColor": "#757575",
                "buttonGradientEndColor": "#5A5A5A",
                "buttonTextColor": "#AAAAAA",
                "buttonSelectedTextColor": "#AAAAAA",
                "buttonDisabledTextColor": "#1D1D1D",
                "selectedBackgroundColor": "#658265",
                "unselectedBackgroundColor": "#3F3F3F",
                "highlightBackgroundColor": "#66612f",
                "borderColor": "#585858",
                "menuSeparatorColor": "#CACACA",
                "titleBackgroundColor": "#222222",
                "selectColor": "#658265",
                "alternateSelectColor": "#8a761c",
                "selectGradientColor": "#448044",
                "selectEndGradientColor": "#61BB61",
                "alternateSelectGradientColor": "#677517",
                "alternateSelectEndGradientColor": "#ACC425",
                "ChannelColors": [
                    ("#448044", "#61BB61"),
                    ("#677517", "#ACC425"),
                    ("#177533", "#25C4B7"),
                    ("#5F1775", "#B725C4"),
                    ("#174875", "#504EC0"),
                    ("#A7A7A7", "#E4E4E4"),
                ],
                "extraChannelC1Color": "#ACC425",
                "selectGradientAltColor": "#448080",
                "selectEndGradientAltColor": "#8ac1be",
                "selectBorderColor": "#408540",
                "alternateSelectBorderColor": "#997e14",
                "expressionColor": "#cc7d1f",
                "rangeColor": "#8FBC8F",
                "alternateRangeColor": "#8fb9bc",
                "rangeBorderColor": "#8FBC8F",
                "actionIconBackgroundColor": "#424242",
                "keyBackgroundColor": "#424242",
                "keyHoverBackgroundColor": "#525252",
                "hoverBackgroundColor": "#525252",
                "keyHoverSelectedBackgroundColor": "#9ab19a",
                "keyEntryBackgroundColor": "#293d2d",
                "keyForegroundColor": "#AAAAAA",
                "keyBorderColor": "#AAAAAA",
                "hoverBorderColor": "#CCCCCC",
                "keyHoverBorderColor": "#CCCCCC",
                "containerBackgroundColor": "#101010",
                "actionBackgroundColor": "#202020",
                "sliderTickColor": "#303030",
                "sliderHandleColor": "#a7b59e",
                "sliderHandleBorderColor": "#e0e0e0",
                "sliderRangeBorderColor": "#8fb9bc",
                "sliderRangeColor": "#8fb9bc",
                "sliderAlternateRangeColor": "#8fb9bc",
                "sliderBackgroundColor": "#060606",
                "recordColor": "#c7450e",
                "activeContentColor": "#458ae6",
                "buttonBackgroundColor": "#414141",
                "checkboxBackgroundColor": "#414141",
                "buttonColor": "#AAAAAA",
                "buttonBorderColor": "#424242",
                "buttonHoverBorderColor": "#CCCCCC",
                "buttonHoverBackgroundColor": "#525252",
                "headerBarBackgroundColor": "#333333",
                "headerBarBorderColor": "#1F5C1C",
                "warningColor": "#ab8d18",
                "disconnectedBackgroundColor": "#ab8d18",
                "disconnectedColor": "#db6512",
                "unmappedColor": "#a1a1a1",
                "mappedColor": "#ffffff",
                "entryBackgroundColor": "#5D6B52",
                "listenColor": "#34b7eb",
                "infoBackgroundColor": "#658265",
                "infoColor": "#f1f1f1",
                "frameColor": "#8a8a8a",
                "inputTitleColor": "#5A725A",
                "inputTitleUnselectedColor": "#3A3A3A",
                "repeaterColor": "#0C8D12",
                "repeaterBackgroundColor": "#374438",
                "tabBackgroundColor": "#212121",
                "tabForegroundColor": "#B6B6B6",
                "tabMissingForegroundColor": "#8a761c",
                "tabUsedForegroundColor": "#FFFFFF",
                "tabUsedOtherForegroundColor": "#B9B9B9",
                "tabSelectedTextColor": "#FFFFFF",
                "tabHoverColor": "#303030",
                "tabTextColor": "#B6B6B6",
                "tabSelectedBackgroundColor": "#2b2b2b",
                "headerBackgroundColor": "#353535",
                "templateHeaderBackgroundColor": "#56612B",
                "templateHeaderBorderColor": "#AAB64E",
                "templateHeaderTextColor": "#F1F6CF",
                "categoryColor": "#09406D",
                "attributeColor": "#2D582E",
                "nameColor": "#4D4D4D",
                "PenColors": {
                    0: "#c0c0c0",
                    1: "#e41a1c",
                    2: "#377eb8",
                    3: "#4daf4a",
                    4: "#984ea3",
                    5: "#ff7f00",
                    6: "#ffff33",
                    7: "#9cad1c",
                    8: "#2cb2f5",
                },
            },
            "light": {
                "activeColor": "#3BAC41",
                "alternateActiveColor": "#3C8549",
                "inactiveColor": "#8c8c8c",
                "onColor": "#3BAC41",
                "offColor": "#8c8c8c",
                "normalColor": "#111111",
                "disabledColor": "#9C9C9C",
                "normalDarkColor": "#AAAAAA",
                "selectedDockTabBackgroundColor": "#DDDDDD",
                "textHighlightColor": "#A5B855",
                "normalLightColor": "#252525",
                "normalGradientColor": "#CCCCCC",
                "backgroundColor": "#EEEEEE",
                "backgroundLighterColor": "#C4C4C4",
                "watermarkColor": "#D3D3D3",
                "blueColor": "#0B15AA",
                "orangeColor": "#968215",
                "orangeOffColor": "#3D3B30",
                "redColor": "#bd542a",
                "greenColor": "#088814",
                "yellowColor": "#818b20",
                "grayColor": "#585858",
                "groupBoxGreenColor": "#0e5016",
                "groupBoxBlueColor": "#075a9c",
                "groupBoxOrangeColor": "#a24a00",
                "groupBoxGrayColor": "#585858",
                "buttonGradientStartColor": "#E2E2E2",
                "buttonGradientEndColor": "#BDBDBD",
                "buttonTextColor": "#000000",
                "buttonSelectedTextColor": "#000000",
                "buttonDisabledTextColor": "#111111",
                "selectedBackgroundColor": "#8FBC8F",
                "unselectedBackgroundColor": "#BDBDBD",
                "highlightBackgroundColor": "#FFF4B0",
                "borderColor": "#111111",
                "menuSeparatorColor": "#111111",
                "titleBackgroundColor": "#AAAAAA",
                "selectColor": "#8FBC8F",
                "alternateSelectColor": "#bcaf8f",
                "selectGradientColor": "#448044",
                "selectEndGradientColor": "#61BB61",
                "alternateSelectGradientColor": "#677517",
                "alternateSelectEndGradientColor": "#ACC425",
                "ChannelColors": [
                    ("#448044", "#61BB61"),
                    ("#7A8B14", "#8DA311"),
                    ("#177533", "#25C4B7"),
                    ("#5F1775", "#B725C4"),
                    ("#174875", "#504EC0"),
                    ("#494949", "#858585"),
                ],
                "extraChannelC1Color": "#ACC425",
                "selectGradientAltColor": "#568c8f",
                "selectEndGradientAltColor": "#8fb5bc",
                "selectBorderColor": "#76c276",
                "alternateSelectBorderColor": "#c2b476",
                "expressionColor": "#cc7d1f",
                "rangeColor": "#8FBC8F",
                "alternateRangeColor": "#8fb9bc",
                "rangeBorderColor": "#8FBC8F",
                "actionIconBackgroundColor": "#EEEEEE",
                "keyBackgroundColor": "#EEEEEE",
                "keyHoverBackgroundColor": "#F0F0F0",
                "hoverBackgroundColor": "#F0F0F0",
                "keyHoverSelectedBackgroundColor": "#F0F0F0",
                "keyEntryBackgroundColor": "#EEEEEE",
                "keyForegroundColor": "#000000",
                "keyBorderColor": "#000000",
                "hoverBorderColor": "#222222",
                "keyHoverBorderColor": "#222222",
                "containerBackgroundColor": "#EEEEEE",
                "actionBackgroundColor": "#CCCCCC",
                "sliderTickColor": "#232323",
                "sliderHandleColor": "#a7b59e",
                "sliderHandleBorderColor": "#e0e0e0",
                "sliderRangeBorderColor": "#8fb9bc",
                "sliderRangeColor": "#8fb9bc",
                "sliderAlternateRangeColor": "#8fb9bc",
                "sliderBackgroundColor": "#c3c3c3",
                "recordColor": "#c7450e",
                "activeContentColor": "#458ae6",
                "buttonBackgroundColor": "#CACACA",
                "checkboxBackgroundColor": "#E0E0E0",
                "buttonColor": "#111111",
                "buttonBorderColor": "#CDE0CD",
                "buttonHoverBorderColor": "#222222",
                "buttonHoverBackgroundColor": "#F0F0F0",
                "headerBarBackgroundColor": "#C5C5C5",
                "headerBarBorderColor": "#EEEEEE",
                "warningColor": "#fc1900",
                "disconnectedBackgroundColor": "#fc1900",
                "disconnectedColor": "#db6512",
                "unmappedColor": "#5a5a5a",
                "mappedColor": "#ffffff",
                "entryBackgroundColor": "#C5C5C5",
                "listenColor": "#0B15AA",
                "infoBackgroundColor": "#8FBC8F",
                "infoColor": "#3d3d3d",
                "frameColor": "#dddddd",
                "inputTitleColor": "#678867",
                "inputTitleUnselectedColor": "#C9C9C9",
                "repeaterColor": "#0C8D12",
                "repeaterBackgroundColor": "#829784",
                "tabBackgroundColor": "#EEEEEE",
                "tabForegroundColor": "#303030",
                "tabMissingForegroundColor": "#725919",
                "tabUsedForegroundColor": "#000000",
                "tabUsedOtherForegroundColor": "#777777",
                "tabSelectedTextColor": "#000000",
                "tabHoverColor": "#E0E0E0",
                "tabTextColor": "#303030",
                "tabSelectedBackgroundColor": "#DDDDDD",
                "headerBackgroundColor": "#DDDDDD",
                "templateHeaderBackgroundColor": "#E7EDB7",
                "templateHeaderBorderColor": "#7D8D30",
                "templateHeaderTextColor": "#292F12",
                "categoryColor": "#103C68",
                "attributeColor": "#3C5F3E",
                "nameColor": "#5F5F5F",
                "PenColors": {
                    0: "#111111",
                    1: "#e41a1c",
                    2: "#377eb8",
                    3: "#4daf4a",
                    4: "#984ea3",
                    5: "#ff7f00",
                    6: "#ffff33",
                    7: "#9cad1c",
                    8: "#2cb2f5",
                },
            },
            "custom": {},
        }

        self._non_customizable_colors = {
            "redColor",
            "blueColor",
            "orangeColor",
            "orangeOffColor",
            "greenColor",
            "yellowColor",
            "grayColor",
            "sliderTickColor",
            "sliderHandleColor",
            "sliderHandleBorderColor",
            "sliderRangeColor",
            "sliderAlternateRangeColor",
            "recordColor",
            "listenColor",
        }
        # convert to casefolded set for easier comparison
        self._non_customizable_colors = {name.casefold() for name in self._non_customizable_colors}

        # Copy nested color collections so custom edits preserve built-in themes.
        self.is_dark_theme = gremlin.shared_state.is_dark_theme
        default_theme = "dark" if self.is_dark_theme else "light"
        self._color_map["custom"] = copy.deepcopy(self._color_map[default_theme])
        user_folder = gremlin.config.Configuration().data_path()
        self._theme_path = os.path.join(user_folder, "theme.json")
        self.load_custom_theme()

    def _is_color_customizable(self, color_name: str) -> bool:
        """true if the color is customizable by the end user"""
        return color_name.casefold() not in self._non_customizable_colors

    def _color_description(self, color_name: str) -> str:
        """Return a human-readable description for a given color name."""
        descriptions = {
            "activeColor": "Active color",
            "inactiveColor": "Inactive color",
            "onColor": "On state color",
            "offColor": "Off state color",
            "normalColor": "Normal text color",
            "disabledColor": "Disabled color",
            "normalDarkColor": "Dark theme text color",
            "selectedDockTabBackgroundColor": "Selected dock tab background",
            "textHighlightColor": "Highlighted text color",
            "normalLightColor": "Light theme text color",
            "normalGradientColor": "Normal gradient color",
            "backgroundColor": "Background color",
            "backgroundLighterColor": "Lighter background color",
            "watermarkColor": "Watermark color",
            "blueColor": "Blue accent color",
            "orangeColor": "Orange accent color",
            "orangeOffColor": "Orange off-state color",
            "redColor": "Red accent color",
            "greenColor": "Green accent color",
            "yellowColor": "Yellow accent color",
            "grayColor": "Gray accent color",
            "groupBoxGreenColor": "Green group box border and title",
            "groupBoxBlueColor": "Blue group box border and title",
            "groupBoxOrangeColor": "Orange group box border and title",
            "groupBoxGrayColor": "Gray group box border and title",
            "buttonGradientStartColor": "Button gradient start color",
            "buttonGradientEndColor": "Button gradient end color",
            "buttonTextColor": "Button text color",
            "buttonSelectedTextColor": "Selected button text color",
            "buttonDisabledTextColor": "Disabled button text color",
            "selectedBackgroundColor": "Selected background color",
            "unselectedBackgroundColor": "Unselected background color",
            "highlightBackgroundColor": "Highlighted background color",
            "borderColor": "Border color",
            "menuSeparatorColor": "Menu separator color",
            "titleBackgroundColor": "Title background color",
            "selectColor": "Selection color",
            "alternateSelectColor": "Alternate selection color",
            "selectGradientColor": "Selection gradient start color",
            "selectEndGradientColor": "Selection gradient end color",
            "alternateSelectGradientColor": "Alternate selection gradient start color",
            "alternateSelectEndGradientColor": "Alternate selection gradient end color",
            "ChannelColors": "Channel color pairs",
            "extraChannelC1Color": "Additional channel color",
            "selectGradientAltColor": "Alternate selection gradient start color",
            "selectEndGradientAltColor": "Alternate selection gradient end color",
            "selectBorderColor": "Selection border color",
            "alternateSelectBorderColor": "Alternate selection border color",
            "expressionColor": "Expression color",
            "rangeColor": "Range color",
            "alternateRangeColor": "Alternate range color",
            "rangeBorderColor": "Range border color",
            "actionIconBackgroundColor": "Action icon background color",
            "keyBackgroundColor": "Key background color",
            "keyHoverBackgroundColor": "Key hover background color",
            "hoverBackgroundColor": "Hover background color",
            "keyHoverSelectedBackgroundColor": "Selected key hover background color",
            "keyEntryBackgroundColor": "Key entry background color",
            "keyForegroundColor": "Key foreground color",
            "keyBorderColor": "Key border color",
            "hoverBorderColor": "Hover border color",
            "keyHoverBorderColor": "Key hover border color",
            "containerBackgroundColor": "Container background color",
            "actionBackgroundColor": "Action background color",
            "sliderTickColor": "Slider tick color",
            "sliderHandleColor": "Slider handle color",
            "sliderHandleBorderColor": "Slider handle border color",
            "sliderRangeBorderColor": "Slider range border color",
            "sliderRangeColor": "Slider range color",
            "sliderAlternateRangeColor": "Alternate slider range color",
            "sliderBackgroundColor": "Slider background color",
            "recordColor": "Recording color",
            "activeContentColor": "Active content color",
            "buttonBackgroundColor": "Button background color",
            "checkboxBackgroundColor": "Checkbox background color",
            "buttonColor": "Button color",
            "buttonBorderColor": "Button border color",
            "buttonHoverBorderColor": "Button hover border color",
            "buttonHoverBackgroundColor": "Button hover background color",
            "headerBarBackgroundColor": "Header bar background color",
            "headerBarBorderColor": "Header bar border color",
            "warningColor": "Warning color",
            "disconnectedBackgroundColor": "Disconnected background color",
            "disconnectedColor": "Disconnected color",
            "unmappedColor": "Unmapped control color",
            "mappedColor": "Mapped control color",
            "entryBackgroundColor": "Entry background color",
            "listenColor": "Listening color",
            "infoBackgroundColor": "Information background color",
            "infoColor": "Information text color",
            "frameColor": "Frame color",
            "inputTitleColor": "Input title color",
            "inputTitleUnselectedColor": "Unselected input title color",
            "repeaterColor": "Repeater color",
            "repeaterBackgroundColor": "Repeater background color",
            "tabBackgroundColor": "Tab background color",
            "tabForegroundColor": "Tab foreground color",
            "tabMissingForegroundColor": "Missing tab foreground color",
            "tabUsedForegroundColor": "Used tab foreground color",
            "tabUsedOtherForegroundColor": "Other used tab foreground color",
            "tabSelectedTextColor": "Selected tab text color",
            "tabHoverColor": "Tab hover color",
            "tabTextColor": "Tab text color",
            "tabSelectedBackgroundColor": "Selected tab background color",
            "headerBackgroundColor": "Header background color",
            "templateHeaderBackgroundColor": "Template header background color",
            "templateHeaderBorderColor": "Template header border color",
            "templateHeaderTextColor": "Template header text color",
            "categoryColor": "Category color",
            "attributeColor": "Attribute color",
            "nameColor": "Name color",
            "PenColors": "Axis graph pen colors",
            "gradientStartColor": "Gradient start color",
            "gradientEndColor": "Gradient end color",
            "gradientSubStartColor": "Sub gradient start",
            "gradientSubEndColor": "Sub gradient end color",
        }
        return descriptions.get(color_name, color_name)

    def setTheme(self, theme: str):
        theme = theme.lower()
        assert theme in ("light", "dark", "custom", "auto"), "Invalid theme specified"
        self.theme = theme
        self.disabledColor = False
        self.custom_theme = False

        match theme:
            case "light":
                self.is_dark_theme = False
            case "dark":
                self.is_dark_theme = True
            case "custom":
                self.custom_theme = True
            case "auto":
                self.is_dark_theme = gremlin.shared_state.is_dark_theme

    def _decode_theme_color(self, value, default):
        """Validate JSON colors and restore the palette's collection types."""
        if isinstance(default, str):
            if not isinstance(value, str) or len(value) not in (7, 9) or not value.startswith("#"):
                raise ValueError("expected a #RRGGBB or #AARRGGBB color")
            if any(character not in "0123456789abcdefABCDEF" for character in value[1:]):
                raise ValueError("invalid hexadecimal color")
            return value
        if isinstance(default, dict):
            if not isinstance(value, dict):
                raise TypeError("expected a color dictionary")
            # JSON object keys are strings; restore integer keys such as PenColors.
            return {key: self._decode_theme_color(value.get(str(key), value.get(key, item)), item) for key, item in default.items()}
        if isinstance(default, (list, tuple)):
            if not isinstance(value, (list, tuple)) or len(value) != len(default):
                raise ValueError("unexpected color collection size")
            return type(default)(self._decode_theme_color(item, base) for item, base in zip(value, default))
        raise ValueError("unsupported palette value")

    def load_custom_theme(self) -> bool:
        """Load custom colors, falling back to the current base theme per entry.

        A missing sidecar is created with defaults. Invalid files are left intact.
        Returns True when the file was loaded or successfully created.
        """
        default_theme = "dark" if self.is_dark_theme else "light"
        defaults = self._color_map[default_theme]
        self._color_map["custom"] = copy.deepcopy(defaults)
        colors = {}
        if os.path.isfile(self._theme_path):
            try:
                with open(self._theme_path, "r", encoding="utf-8") as theme_file:
                    colors = json.load(theme_file)
                if not isinstance(colors, dict):
                    raise TypeError("theme.json must contain an object of named colors")
                return False
            except Exception:
                pass

        for name, default in defaults.items():
            if name not in colors:
                continue
            if not self._is_color_customizable(name):
                continue
            try:
                self._color_map["custom"][name] = self._decode_theme_color(colors[name], default)
            except ValueError as error:
                syslog.warning("Invalid custom theme color %s: %s", name, error)
        return True

    def save_custom_theme(self) -> bool:
        """Persist the custom palette atomically to the theme.json sidecar.

        Call after modifying self._color_map["custom"]. Returns False on failure.
        """
        temporary_path = None
        try:
            # Serialize first so invalid values cannot truncate the saved theme.
            # make a copy and remove the non customizable colors
            custom_colors = copy.deepcopy(self._color_map["custom"])
            for name in self._non_customizable_colors:
                if name in custom_colors:
                    del custom_colors[name]
            content = json.dumps(custom_colors, indent=4, ensure_ascii=False) + "\n"
            with tempfile.NamedTemporaryFile(
                mode="w",
                encoding="utf-8",
                dir=os.path.dirname(self._theme_path),
                prefix=".theme-",
                suffix=".tmp",
                delete=False,
            ) as theme_file:
                temporary_path = theme_file.name
                theme_file.write(content)
            gremlin.util.safeReplace(temporary_path, self._theme_path)
            return True
        except (OSError, TypeError, ValueError) as error:
            syslog.warning(f"Unable to save custom theme {self._theme_path}: {error}")
            return False
        finally:
            if temporary_path is not None and os.path.exists(temporary_path):
                try:
                    os.unlink(temporary_path)
                except OSError as error:
                    syslog.warning(f"Unable to remove temporary theme {temporary_path}: {error}")

    def _get_color(self, name):
        """Resolve the configured theme on each call so theme switches take effect."""
        theme = self.theme
        if theme == "auto" or theme not in self._color_map:
            theme = "dark" if gremlin.shared_state.is_dark_theme else "light"
        value = self._color_map[theme][name]
        return copy.deepcopy(value) if isinstance(value, (dict, list, tuple)) else value

    def activeColor(self):
        return self._get_color("activeColor")

    def alternateActiveColor(self):
        return self._get_color("alternateActiveColor")

    def inactiveColor(self):
        return self._get_color("inactiveColor")

    def onColor(self):
        return self._get_color("onColor")

    def offColor(self):
        return self._get_color("offColor")

    def normalColor(self):
        return self._get_color("normalColor")

    def disabledColor(self):
        return self._get_color("disabledColor")

    def normalDarkColor(self):
        return self._get_color("normalDarkColor")

    def selectedDockTabBackgroundColor(self):
        return self._get_color("selectedDockTabBackgroundColor")

    def textHighlightColor(self):
        return self._get_color("textHighlightColor")

    def normalLightColor(self):
        return self._get_color("normalLightColor")

    def normalGradientColor(self):
        return self._get_color("normalGradientColor")

    def backgroundColor(self):
        return self._get_color("backgroundColor")

    def backgroundLighterColor(self):
        return self._get_color("backgroundLighterColor")

    def watermarkColor(self):
        return self._get_color("watermarkColor")

    def blueColor(self):
        return self._get_color("blueColor")

    def orangeColor(self):
        return self._get_color("orangeColor")

    def orangeOffColor(self):
        return self._get_color("orangeOffColor")

    def redColor(self):
        return self._get_color("redColor")

    def greenColor(self):
        return self._get_color("greenColor")

    def yellowColor(self):
        return self._get_color("yellowColor")

    def grayColor(self):
        return self._get_color("grayColor")

    def groupBoxGreenColor(self):
        return self._get_color("groupBoxGreenColor")

    def groupBoxBlueColor(self):
        return self._get_color("groupBoxBlueColor")

    def groupBoxOrangeColor(self):
        return self._get_color("groupBoxOrangeColor")

    def groupBoxGrayColor(self):
        return self._get_color("groupBoxGrayColor")

    def buttonGradientStartColor(self):
        return self._get_color("buttonGradientStartColor")

    def buttonGradientEndColor(self):
        return self._get_color("buttonGradientEndColor")

    def buttonTextColor(self):
        return self._get_color("buttonTextColor")

    def buttonSelectedTextColor(self):
        return self._get_color("buttonSelectedTextColor")

    def buttonDisabledTextColor(self):
        return self._get_color("buttonDisabledTextColor")

    def selectedBackgroundColor(self):
        return self._get_color("selectedBackgroundColor")

    def unselectedBackgroundColor(self):
        return self._get_color("unselectedBackgroundColor")

    def highlightBackgroundColor(self):
        return self._get_color("highlightBackgroundColor")

    def borderColor(self):
        return self._get_color("borderColor")

    def menuSeparatorColor(self):
        return self._get_color("menuSeparatorColor")

    def titleBackgroundColor(self):
        return self._get_color("titleBackgroundColor")

    def selectColor(self):
        return self._get_color("selectColor")

    def alternateSelectColor(self):
        return self._get_color("alternateSelectColor")

    def selectGradientColor(self):
        return self._get_color("selectGradientColor")

    def selectEndGradientColor(self):
        return self._get_color("selectEndGradientColor")

    def alternateSelectGradientColor(self):
        return self._get_color("alternateSelectGradientColor")

    def alternateSelectEndGradientColor(self):
        return self._get_color("alternateSelectEndGradientColor")

    def ChannelColors(self):
        """pairs of channel colors"""
        return self._get_color("ChannelColors")

    def extraChannelC1Color(self):
        return self._get_color("extraChannelC1Color")

    def selectGradientAltColor(self):
        return self._get_color("selectGradientAltColor")

    def selectEndGradientAltColor(self):
        return self._get_color("selectEndGradientAltColor")

    def selectBorderColor(self):
        return self._get_color("selectBorderColor")

    def alternateSelectBorderColor(self):
        return self._get_color("alternateSelectBorderColor")

    def expressionColor(self):
        return self._get_color("expressionColor")

    def rangeColor(self):
        return self._get_color("rangeColor")

    def alternateRangeColor(self):
        return self._get_color("alternateRangeColor")

    def rangeBorderColor(self):
        return self._get_color("rangeBorderColor")

    def actionIconBackgroundColor(self):
        return self._get_color("actionIconBackgroundColor")

    def keyBackgroundColor(self):
        return self._get_color("keyBackgroundColor")

    def keyHoverBackgroundColor(self):
        return self._get_color("keyHoverBackgroundColor")

    def hoverBackgroundColor(self):
        return self._get_color("hoverBackgroundColor")

    def keyHoverSelectedBackgroundColor(self):
        return self._get_color("keyHoverSelectedBackgroundColor")

    def keyEntryBackgroundColor(self):
        return self._get_color("keyEntryBackgroundColor")

    def keyForegroundColor(self):
        return self._get_color("keyForegroundColor")

    def keyBorderColor(self):
        return self._get_color("keyBorderColor")

    def hoverBorderColor(self):
        return self._get_color("hoverBorderColor")

    def keyHoverBorderColor(self):
        return self._get_color("keyHoverBorderColor")

    def containerBackgroundColor(self):
        return self._get_color("containerBackgroundColor")

    def actionBackgroundColor(self):
        return self._get_color("actionBackgroundColor")

    def sliderTickColor(self):
        return self._get_color("sliderTickColor")

    def sliderHandleColor(self):
        return self._get_color("sliderHandleColor")

    def sliderHandleBorderColor(self):
        return self._get_color("sliderHandleBorderColor")

    def sliderRangeBorderColor(self):
        return self._get_color("sliderRangeBorderColor")

    def sliderRangeColor(self):
        return self._get_color("sliderRangeColor")

    def sliderAlternateRangeColor(self):
        return self._get_color("sliderAlternateRangeColor")

    def sliderBackgroundColor(self):
        return self._get_color("sliderBackgroundColor")

    def recordColor(self):
        return self._get_color("recordColor")

    def activeContentColor(self):
        return self._get_color("activeContentColor")

    def buttonBackgroundColor(self):
        return self._get_color("buttonBackgroundColor")

    def checkboxBackgroundColor(self):
        return self._get_color("checkboxBackgroundColor")

    def buttonColor(self):
        return self._get_color("buttonColor")

    def buttonBorderColor(self):
        return self._get_color("buttonBorderColor")

    def buttonHoverBorderColor(self):
        return self._get_color("buttonHoverBorderColor")

    def buttonHoverBackgroundColor(self):
        return self._get_color("buttonHoverBackgroundColor")

    def headerBarBackgroundColor(self):
        return self._get_color("headerBarBackgroundColor")

    def headerBarBorderColor(self):
        return self._get_color("headerBarBorderColor")

    def warningColor(self):  # color for the warning flag
        return self._get_color("warningColor")

    def disconnectedBackgroundColor(self):  # color for the disconnected device
        return self._get_color("disconnectedBackgroundColor")

    def disconnectedColor(self):  # color for the disconnected device
        return self._get_color("disconnectedColor")

    def unmappedColor(self):  # color for the unmapped device
        return self._get_color("unmappedColor")

    def mappedColor(self):  # color for the unmapped device
        return self._get_color("mappedColor")

    def entryBackgroundColor(self):
        return self._get_color("entryBackgroundColor")

    def listenColor(self):  # color used for listen type buttons
        return self._get_color("listenColor")

    def infoBackgroundColor(self):  # color used for information boxes
        return self._get_color("infoBackgroundColor")
        # return "#92882b" if gremlin.shared_state.is_dark_theme else "#dbd496"

    def infoColor(self):  # color used for information boxes
        return self._get_color("infoColor")

    def frameColor(self):  # color used for frame boxes
        return self._get_color("frameColor")

    def inputTitleColor(self):  # color for the input title bar
        return self._get_color("inputTitleColor")

    def inputTitleUnselectedColor(self):  # color for the input title bar
        return self._get_color("inputTitleUnselectedColor")

    def repeaterColor(self):  # color for repeaters
        return self._get_color("repeaterColor")

    def repeaterBackgroundColor(self):  # color for repeaters
        return self._get_color("repeaterBackgroundColor")

    def ansiRed(self, bold=False):
        if bold:
            return "\033[1;91m"
        return "\033[91m"

    def ansiGreen(self, bold=False):
        if bold:
            return "\033[1;92m"
        return "\033[92m"

    def ansiBold(self):
        return "\x1b[1m"

    def ansiBlue(self, bold=False):
        if bold:
            return "\033[1;94m"
        return "\033[94m"

    def ansiYellow(self, bold=False):
        if bold:
            return "\033[1;93m"
        return "\033[93m"

    def ansiMagenta(self, bold=False):
        if bold:
            return "\033[1;95m"
        return "\033[95m"

    def ansiCyan(self, bold=False):
        if bold:
            return "\033[1;96m"
        return "\033[96m"

    def ansiWhite(self, bold=False):
        if bold:
            return "\033[1;97m"
        return "\033[97m"

    def ansiReset(self):
        return "\033[0m"

    def tabBackgroundColor(self):
        return self._get_color("tabBackgroundColor")

    def tabForegroundColor(self):
        return self._get_color("tabForegroundColor")

    def tabMissingForegroundColor(self):
        return self._get_color("tabMissingForegroundColor")

    def tabUsedForegroundColor(self):
        return self._get_color("tabUsedForegroundColor")

    def tabUsedOtherForegroundColor(self):
        return self._get_color("tabUsedOtherForegroundColor")

    def tabSelectedTextColor(self):
        return self._get_color("tabSelectedTextColor")

    def tabHoverColor(self):
        return self._get_color("tabHoverColor")

    def tabTextColor(self):
        return self._get_color("tabTextColor")

    def tabSelectedBackgroundColor(self):
        return self._get_color("tabSelectedBackgroundColor")

    def headerBackgroundColor(self):
        return self._get_color("headerBackgroundColor")

    def templateHeaderBackgroundColor(self):
        return self._get_color("templateHeaderBackgroundColor")

    def templateHeaderBorderColor(self):
        return self._get_color("templateHeaderBorderColor")

    def templateHeaderTextColor(self):
        return self._get_color("templateHeaderTextColor")

    def categoryColor(self):
        return self._get_color("categoryColor")

    def attributeColor(self):
        return self._get_color("attributeColor")

    def nameColor(self):
        return self._get_color("nameColor")

    def getHoverColor(self, base_color: QColor, percent: float = 1.15) -> QColor:
        """Calculates a hover color by scaling the base color's lightness.
        percent > 1.0 lightens, percent < 1.0 darkens.
        """
        if not isinstance(base_color, QColor):
            base_color = QColor(base_color)
        hsl = base_color.toHsl()
        # HSL Lightness is typically in the range [0, 255] in Qt
        lightness = int(min(255, hsl.lightness() * percent))

        hover_color = QColor().fromHsl(hsl.hue(), hsl.saturation(), lightness)
        return hover_color

    def cssEntry(self) -> str:
        background_color = self.keyBackgroundColor()
        border_color = self.keyBorderColor()
        css = f"""
            QLabel {{
                background-color: {background_color};
                padding: 4px;
                border-radius: 8px;
                border: 2px solid {border_color};
                margin: 4px;
                }}
        """
        return css

    def cssSelectedInputHeader(self):
        # background_color = Color().inputTitleColor()
        button_background_color = Color().buttonBackgroundColor()
        bar_color = Color().getHoverColor(Color().selectColor()).name()
        css = f"#title_bar {{ background: {bar_color}; max-height = 32px; border: none;}} QPushButton {{ background: {button_background_color};}}"
        return css

    def cssUnselectedInputHeader(self):
        bar_color = Color().inputTitleUnselectedColor()
        button_background_color = Color().buttonBackgroundColor()
        css = f"#title_bar {{ background: {bar_color}; max-height = 32px; }} QPushButton {{ background: {button_background_color};}}"
        return css

    def cssButton(self):
        background_color = self.buttonBackgroundColor()
        hover_color = self.buttonHoverBackgroundColor()
        border_hover_color = self.buttonHoverBorderColor()
        border_normal_color = self.buttonBorderColor()
        css = f"""
          QPushButton {{ background: {background_color}; border: {border_normal_color}; border-radius: 6px; padding: 4px 6px; }}
          QPushButton:hover {{ background: {hover_color}; border: 1px {border_hover_color}; }}
        """

        # QPushButton:pressed {{ padding-top: 2px; padding-left: 2px; }}
        return css

    def cssRepeater(self):
        background_color = self.repeaterBackgroundColor()
        color = Color().repeaterColor()
        css = f"QProgressBar {{ background: {background_color}; color: {color}}}"
        return css

    def cssInfoBox(self):
        border_color = self.borderColor()
        background_color = self.infoBackgroundColor()
        foreground_color = self.infoColor()
        css = f"""
            background: {background_color};
            color: {foreground_color};
            QFrame {{
                border: 0px solid {border_color};

            }}
            QLabel {{
                border: none;
            }}

            """
        return css

    def cssInputHeaderButton(self, selected=False):
        background_color = self.buttonBackgroundColor()
        if selected:
            background_color = Color().selectColor()
        hover_color = Color().buttonHoverBackgroundColor()
        border_hover_color = Color().buttonHoverBorderColor()
        border_normal_color = Color().buttonBorderColor()
        css = f"""
            QWidget  {{ background-color: {background_color}; border: {border_normal_color}; border-radius: 6px; }}
            QWidget:hover {{ background-color: {hover_color}; border: 1px {border_hover_color}; }}
            """
        return css

    def cssNormalBox(self):
        border_color = self.borderColor()
        background_color = self.backgroundColor()
        css = f"""
            .QFrame {{
                border: 1px solid {border_color};
                background-color: {background_color};
            }}
            .QLabel {{
                border: none; background-color: transparent;
            }}
            """
        return css

    def cssTitleBox(
        self,
        fontSize=14,
        foreground_color=None,
        background_color=None,
        padding: int = 4,
    ):
        if background_color is None:
            background_color = self.normalColor()
        if foreground_color is None:
            foreground_color = self.backgroundColor()
        css = f"""
            .QLabel {{
                border: 0px solid {background_color};
                background-color: {background_color};
                color: {foreground_color};
                border-radius: 6px;
                font: bold {fontSize}px;
                padding: {padding}px;
            }}

            """
        return css

    def cssTitleBar(self):
        background_color = self.selectedBackgroundColor()
        css = f"""
            #title_bar {{
                background-color: {background_color};
                padding: 4px;
            }}
        """
        return css

    def cssTab(self):
        background_color = self.backgroundColor()
        tab_color = self.tabBackgroundColor()
        selected_tab_color = self.tabSelectedBackgroundColor()
        border_color = self.borderColor()
        text_color = self.tabTextColor()
        select_text_color = self.tabSelectedTextColor()
        hover_color = self.tabHoverColor()

        css = f"""


        QTabWidget {{
            background-color: {background_color};
        }}

        QTabBar::tab {{
            background-color: {tab_color};
            border: 1px solid {border_color};
            border-top-left-radius: 4px;
            border-top-right-radius: 12px;
            padding: 4px 6px;
            min-width: 80px;
            color: {text_color};
            }}

        QTabBar::tab:selected {{
            background-color: {selected_tab_color};
            border: 0px;
            border-top-left-radius: 4px;
            border-top-right-radius: 12px;
            border-bottom: none;
            color: {select_text_color};
            }}

        QTabBar::tab:hover {{
            background: {hover_color};
        }}

        QTabWidget::pane {{
            background-color: {selected_tab_color};
        }}


        QTabBar {{ background-color: {background_color}; }}



        """
        return css

    def cssVerticalTab(self):
        background_color = self.backgroundColor()
        tab_color = self.tabBackgroundColor()
        selected_tab_color = self.tabSelectedBackgroundColor()
        border_color = self.borderColor()
        text_color = self.tabTextColor()
        select_text_color = self.tabSelectedTextColor()
        hover_color = self.tabHoverColor()

        css = f"""


        QTabWidget {{
            background-color: {background_color};
        }}

        QTabBar::tab {{
            background-color: {tab_color};
            border: 1px solid {border_color};
            border-top-left-radius: 4px;
            border-top-right-radius: 12px;
            padding: 6px 4px;
            min-height: 80px;
            max-width: 34px;
            color: {text_color};
            }}

        QTabBar::tab:selected {{
            background-color: {selected_tab_color};
            border: 0px;
            border-top-left-radius: 4px;
            border-top-right-radius: 12px;
            border-bottom: none;
            color: {select_text_color};
            }}

        QTabBar::tab:hover {{
            background: {hover_color};
        }}

        QTabWidget::pane {{
            background-color: {selected_tab_color};
        }}



        """

        return css

    def cssTabContent(self):
        background_color = self.tabSelectedBackgroundColor()
        # background_color = "green"
        css = f"""
            background-color: {background_color};

        """
        return css

    def cssItemSelected(self):

        css = f"""
            {{
                background-color: {self.selectColor()};
                border: 2px solid {self.selectBorderColor()};
            }}
        """
        return css

    @staticmethod
    def cssCheckbox():
        relative_path = gremlin.util.resource_path("icons").replace("\\", "/") + "/"
        prefix = "dark_" if gremlin.shared_state.is_dark_theme else ""

        checkbox_unchecked = f"{prefix}checkbox_blank_outline.png"
        checkbox_unchecked_disabled = f"{prefix}checkbox_blank_outline_disabled.png"
        checkbox_checked = f"{prefix}checkbox.png"
        checkbox_checked_disabled = f"{prefix}checkbox_disabled.png"
        checkbox_indeterminate = f"{prefix}checkbox_intermediate.png"
        checkbox_indeterminate_disabled = f"{prefix}checkbox_intermediate_disabled.png"

        css = f"""
            QCheckBox::indicator {{
                width: 18px;
                height: 18px;
            }}
            QCheckBox::indicator:checked {{
                image: url("{relative_path}{checkbox_checked}");
            }}
            QCheckBox::indicator:unchecked {{
                image: url("{relative_path}{checkbox_unchecked}");
            }}
            QCheckBox::indicator:disabled {{
                image: url("{relative_path}{checkbox_unchecked_disabled}");
            }}
            QCheckBox::indicator:checked:disabled {{
                image: url("{relative_path}{checkbox_checked_disabled}");
            }}
            QCheckBox::indicator:indeterminate {{
                image: url("{relative_path}{checkbox_indeterminate}");
            }}
            QCheckBox::indicator:indeterminate:disabled {{
                image: url("{relative_path}{checkbox_indeterminate_disabled}");
            }}

            """
        return css

    def cssApplication(self):
        border_color = self.borderColor()
        _background_color = self.backgroundColor()
        hover_color = self.buttonHoverBackgroundColor()
        _foreground_color = self.normalColor()
        selected_background_color = self.selectedBackgroundColor()
        relative_path = gremlin.util.resource_path("icons").replace("\\", "/") + "/"
        prefix = "dark_" if gremlin.shared_state.is_dark_theme else ""

        checkbox_unchecked = f"{prefix}checkbox_blank_outline.png"
        checkbox_unchecked_disabled = f"{prefix}checkbox_blank_outline_disabled.png"
        checkbox_checked = f"{prefix}checkbox.png"
        checkbox_checked_disabled = f"{prefix}checkbox_disabled.png"
        checkbox_indeterminate = f"{prefix}checkbox_intermediate.png"
        checkbox_indeterminate_disabled = f"{prefix}checkbox_intermediate_disabled.png"
        checkbox_background_color = self.checkboxBackgroundColor()

        radio_unchecked = f"{prefix}radiobox_blank.png"
        radio_checked = f"{prefix}radiobox_marked.png"

        header_background_color = self.headerBackgroundColor()
        # button_background_color = self.buttonBackgroundColor()
        # button_hover_color = self.buttonHoverBackgroundColor()

        # progress_start, progress_stop = self.ChannelColors()[0]

        css = f"""

            QDialog {{
                background-color: {_background_color};
            }}

            QCheckBox::indicator {{
                width: 18px;
                height: 18px;

            }}
            QCheckBox::indicator:checked {{
                image: url("{relative_path}{checkbox_checked}");
                background-color: {checkbox_background_color};
                border-radius: 4px;
            }}
            QCheckBox::indicator:unchecked {{
                image: url("{relative_path}{checkbox_unchecked}");
                background-color: {checkbox_background_color};
                border-radius: 4px;

            }}
            QCheckBox::indicator:disabled {{
                image: url("{relative_path}{checkbox_unchecked_disabled}");
            }}
            QCheckBox::indicator:checked:disabled {{
                image: url("{relative_path}{checkbox_checked_disabled}");
            }}
            QCheckBox::indicator:indeterminate {{
                image: url("{relative_path}{checkbox_indeterminate}");
            }}
            QCheckBox::indicator:indeterminate:disabled {{
                image: url("{relative_path}{checkbox_indeterminate_disabled}");
            }}

            QRadioButton::indicator {{
                width: 18px;
                height: 18px;
                border-radius: 9px;
            }}
            QRadioButton::indicator:checked {{
                image: url("{relative_path}{radio_checked}");
                background-color: {checkbox_background_color};
            }}
            QRadioButton::indicator:unchecked {{
                image: url("{relative_path}{radio_unchecked}");
                background-color: {checkbox_background_color};
            }}
            QPlainTextEdit {{
                 border: 1px solid {border_color};
                 background-color: {self.backgroundLighterColor()};
            }}
            QMenu::separator {{
                border: {border_color};
            }}
            QMenuBar::item:hover {{
                background: {hover_color}
            }}
            QLineEdit {{
                border: 1px solid {border_color};
            }}
            QScrollArea {{
                border: 1px solid {border_color};
            }}
            QComboBox {{
                border: 1px solid {border_color};
            }}
            QListView::item:selected {{
                background: {selected_background_color}
            }}

            QListView {{
                border: 1px solid {border_color};
            }}

            QGroupBox::indicator:checked {{
                image: url("{relative_path}{checkbox_checked}");
            }}
            QGroupBox::indicator:unchecked {{
                image: url("{relative_path}{checkbox_unchecked}");
                width: 18px;
                height: 18px;
            }}
            QGroupBox  {{
                border: 1px solid {border_color};
                margin-top: 27px;
            }}

            QStackedWidget[class="hack"] {{
                margin-top: -30px;
            }}

            QMenuBar {{
                background-color: {self.backgroundColor()};
            }}
            QMenuBar::item {{
                background-color: {self.backgroundColor()};
                padding: 4px 10px;
                border-top-left-radius: 4px;
                border-top-right-radius: 4px;
            }}
            QMenuBar::item:hover {{
                background-color: {self.buttonHoverBackgroundColor()};
                padding: 4px 10px;
                border-top-left-radius: 4px;
                border-top-right-radius: 4px;
            }}

            QmenuBar::item:selected {{
                background-color: {self.selectedBackgroundColor()};
            }}

            QMenu::item:selected {{
                background-color: {self.selectedBackgroundColor()};
            }}

            QToolButton {{

                border-radius: 8px;

                background-color: {self.buttonBackgroundColor()};
                height: 24px;
                width: 24px;
                padding: 4px;
                margin-left: 2px;
                margin-right: 2px;
            }}

            QToolButton:hover {{
                border: none;
                background-color: {self.buttonHoverBackgroundColor()};
            }}
            QToolButton:pressed {{
                border: none;
                background-color: {self.buttonHoverBackgroundColor()};
                padding-right: 2px;
                padding-bottom: 2px;
            }}

            QWidget[cssClass="title_frame"]  {{
                        border: 4px solid orange;
                        border-radius: 8px;
                        background: green;
                        padding: 4px;
                        margin: 4px;
                    }}

            QWidget[cssClass="collapsible_title"]  {{
                        border: 4px solid {border_color};
                        border-radius: 8px;
                        background-color: {header_background_color};

                    }}

            QWidget[cssClass="template_container_title"] {{
                border: 4px solid {self.templateHeaderBorderColor()};
                border-radius: 8px;
                background-color: {self.templateHeaderBackgroundColor()};
            }}

            QWidget[cssClass="template_container_title"] QLabel,
            QWidget[cssClass="template_container_title"] QPushButton[collapsibleToggle="true"] {{
                color: {self.templateHeaderTextColor()};
            }}

            QWidget[cssClass="box_frame"]  {{
                        border: 1px solid {border_color};
                    }}


            """

        return css

    def cssProgressDialog(self):

        progress_start, progress_stop = self.ChannelColors()[0]
        css = f"""
            QProgressDialog QProgressBar {{
                border: 2px solid {self.borderColor()};
                border-radius: 5px;
                text-align: center;
                background-color: {self.backgroundColor()};
                color: {self.normalColor()}; /* Text color inside the bar */
            }}


            QProgressDialog QProgressBar::chunk {{
                background-color: {self.selectGradientAltColor()};
                width: 10px; /* Width of chunks for blocks, omit for smooth fill */
                margin: 0.5px;
            }}

            QProgressDialog QProgressBar:indeterminate {{
                background-color: {self.selectGradientAltColor()};
                border: 1px solid {self.borderColor()};
            }}

            QProgressDialog QProgressBar::chunk:indeterminate {{
                background-color: qlineargradient(x1:0, y1:0, x2:1, y2:0,
                                    stop:0 {progress_start}, stop:1 {progress_stop});
            }}


            """
        return css

    def cssButtonState(self):
        """gets a pushbutton state for the input viewer"""

        _normal_color = self.normalColor()
        _normal_gradient_color = self.normalGradientColor()
        background_color = self.keyBackgroundColor()

        _border_color = self.borderColor()
        selected_border_color = self.selectBorderColor()
        selected_color = self.selectColor()
        selected_gradient_color = self.selectGradientColor()
        gradient_start = self.buttonGradientStartColor()
        gradient_end = self.buttonGradientEndColor()
        css = f"""
        QPushButton {{
            border: 2px solid #8f8f91;
            border-radius: 15px;
            background-color: qlineargradient(x1: 0, y1: 0, x2: 0, y2: 1, stop: 0 {gradient_start}, stop: 1 {gradient_end});
            min-width: 30px;
            min-height: 30px;
            max-width: 30px;
            max-height: 30px;
        }}

        QPushButton:pressed {{
            background-color: qlineargradient(x1: 0, y1: 0, x2: 0, y2: 1, stop: 0 {selected_color}, stop: 1 {selected_gradient_color});
            border-color: {selected_border_color};
        }}

        QPushButton:checked {{
            background-color: qlineargradient(x1: 0, y1: 0, x2: 0, y2: 1, stop: 0 {selected_color}, stop: 1 {selected_gradient_color});
            border-color: {selected_border_color};
        }}

        QPushButton:flat {{
            border: none; /* no border for a flat push button */
        }}

        QPushButton:!enabled
        {{
             color: {background_color};
        }}
        """
        return css

    @staticmethod
    def _cssStateButton(
        font_size,
        background_start_color,
        background_end_color,
        foreground_color,
        selected_border_color,
        selected_color,
        selected_gradient_color,
        selected_foreground_color,
        disabled_foreground_color,
    ):
        min_size = font_size * 2
        radius = font_size
        css = f"""
        QPushButton {{
            border: 2px solid #8f8f91;
            border-radius: {radius}px;
            background-color: qlineargradient(x1: 0, y1: 0, x2: 0, y2: 1, stop: 0 {background_start_color}, stop: 1 {background_end_color});
            color: {foreground_color};
            min-width: {min_size}px;
            min-height: {min_size}px;
            padding-left: 4px;
            padding-right: 4px;
            font-size: {font_size}px;
        }}

        QPushButton:pressed {{
            background-color: qlineargradient(x1: 0, y1: 0, x2: 0, y2: 1, stop: 0 {selected_color}, stop: 1 {selected_gradient_color});
            border-color: {selected_border_color};
        }}

        QPushButton:checked {{
            background-color: qlineargradient(x1: 0, y1: 0, x2: 0, y2: 1, stop: 0 {selected_color}, stop: 1 {selected_gradient_color});
            border-color: {selected_border_color};
            color: {selected_foreground_color};
        }}


        QPushButton:flat {{
            border: none; /* no border for a flat push button */
        }}

        QPushButton:!enabled
        {{
             color: {disabled_foreground_color};
        }}
        """
        return css

    def cssStateButton(self, font_size=16):
        """gets a pushbutton state for the input viewer"""

        normal_color = self.buttonTextColor()
        background_start_color = self.buttonGradientStartColor()
        background_end_color = self.buttonGradientEndColor()
        selected_border_color = self.selectBorderColor()
        selected_color = self.selectColor()
        selected_foreground_color = self.buttonSelectedTextColor()
        selected_gradient_color = self.selectGradientColor()
        disabled_foreground_color = self.buttonDisabledTextColor()
        css = self._cssStateButton(
            font_size=font_size,
            background_start_color=background_start_color,
            background_end_color=background_end_color,
            foreground_color=normal_color,
            selected_border_color=selected_border_color,
            selected_color=selected_color,
            selected_gradient_color=selected_gradient_color,
            selected_foreground_color=selected_foreground_color,
            disabled_foreground_color=disabled_foreground_color,
        )

        return css

    def cssStateExpressionButton(self, font_size=16):
        """gets a pushbutton state for the input viewer"""

        background_start_color = self.buttonGradientStartColor()
        background_end_color = self.buttonGradientEndColor()
        normal_color = self.buttonTextColor()
        selected_border_color = self.alternateSelectBorderColor()
        selected_color = self.alternateSelectColor()
        selected_gradient_color = self.alternateSelectGradientColor()
        selected_foreground_color = self.buttonSelectedTextColor()
        disabled_foreground_color = self.buttonDisabledTextColor()
        css = self._cssStateButton(
            font_size=font_size,
            background_start_color=background_start_color,
            background_end_color=background_end_color,
            foreground_color=normal_color,
            selected_border_color=selected_border_color,
            selected_color=selected_color,
            selected_gradient_color=selected_gradient_color,
            selected_foreground_color=selected_foreground_color,
            disabled_foreground_color=disabled_foreground_color,
        )

        return css

    def PenColors(self):
        """list of pen colors"""
        return self._get_color("PenColors")

    def Pens(self):
        # Pre-defined colors for eight time series
        pens = {}
        colors = self.PenColors()
        for index in colors:
            pens[index] = QtGui.QPen(QtGui.QColor(colors[index]), 2 if index else 1)
        return pens


class Icons:
    """general UI icon handling"""

    @staticmethod
    def deviceMappingIcon() -> QtGui.QIcon:
        prefix = "dark_" if gremlin.shared_state.is_dark_theme else ""
        return gremlin.util.load_icon(f"{prefix}device_mapping.png")

    @staticmethod
    def pluginDeviceIcon() -> QtGui.QIcon:
        color = "#54D9EC" if gremlin.shared_state.is_dark_theme else "#007D91"
        return Icons._icon("mdi.puzzle-outline", color)

    @staticmethod
    def scanIcon(qta_color=None) -> QtGui.QIcon:
        if not qta_color:
            qta_color = Color().blueColor()
        return Icons._icon("mdi.scan-helper", qta_color)

    @staticmethod
    def containerIcon(qta_color=None) -> QtGui.QIcon:
        return Icons._icon("mdi.alpha-c-box-outline", qta_color)

    @staticmethod
    def listUpIcon(qta_color=None) -> QtGui.QIcon:
        return Icons._icon("ph.caret-circle-up-light", qta_color)

    @staticmethod
    def listDownIcon(qta_color=None) -> QtGui.QIcon:
        return Icons._icon("ph.caret-circle-down-light", qta_color)

    @staticmethod
    def listTopIcon(qta_color=None) -> QtGui.QIcon:
        return Icons._icon("ph.caret-circle-double-up-light", qta_color)

    @staticmethod
    def listBottomIcon(qta_color=None) -> QtGui.QIcon:
        return Icons._icon("ph.caret-circle-double-down-light", qta_color)

    @staticmethod
    def trashIcon(qta_color=None) -> QtGui.QIcon:
        if not qta_color:
            qta_color = Color().blueColor()
        return Icons._icon("ei.trash", qta_color)

    @staticmethod
    def eraserIcon(qta_color=None) -> QtGui.QIcon:
        if not qta_color:
            qta_color = Color().blueColor()
        return Icons._icon("fa6s.eraser", qta_color)

    @staticmethod
    def folderIcon(qta_color=None) -> QtGui.QIcon:
        if not qta_color:
            qta_color = Color().yellowColor()
        return Icons._icon("fa5s.folder-open", qta_color)

    @staticmethod
    def saveIcon(qta_color=None) -> QtGui.QIcon:
        if not qta_color:
            qta_color = Color().yellowColor()
        return Icons._icon("fa5s.save", qta_color)

    @staticmethod
    def keyboardIcon(qta_color=None) -> QtGui.QIcon:
        if not qta_color:
            qta_color = Color().blueColor()
        return Icons._icon("fa6s.keyboard", qta_color)

    @staticmethod
    def addIcon(qta_color=None) -> QtGui.QIcon:
        if not qta_color:
            qta_color = Color().blueColor()
        return Icons._icon("msc.diff-added", qta_color)

    @staticmethod
    def sortIcon(qta_color=None) -> QtGui.QIcon:
        if not qta_color:
            qta_color = Color().blueColor()
        return Icons._icon("fa5s.sort-amount-down-alt", qta_color)

    @staticmethod
    def removeIcon(qta_color=None) -> QtGui.QIcon:
        if not qta_color:
            qta_color = Color().blueColor()
        return Icons._icon("fa6s.minus", qta_color)

    @staticmethod
    def gearIcon(qta_color=None) -> QtGui.QIcon:
        return Icons._icon("fa6s.gear", qta_color)

    @staticmethod
    def findIcon(qta_color=None) -> QtGui.QIcon:
        if not qta_color:
            qta_color = Color().blueColor()
        return Icons._icon("ei.search", qta_color)

    @staticmethod
    def sortUpIcon(qta_color=None) -> QtGui.QIcon:
        return Icons._icon("mdi.sort-ascending", qta_color)

    @staticmethod
    def sortDownIcon(qta_color=None) -> QtGui.QIcon:
        return Icons._icon("mdi.sort-descending", qta_color)

    @staticmethod
    def moveUpIcon(qta_color=None) -> QtGui.QIcon:
        return Icons._icon("mdi.arrow-up", qta_color)

    @staticmethod
    def moveDownIcon(qta_color=None) -> QtGui.QIcon:
        return Icons._icon("mdi.arrow-down", qta_color)

    @staticmethod
    def moveTopIcon(qta_color=None) -> QtGui.QIcon:
        return Icons._icon("mdi.arrow-collapse-up", qta_color)

    @staticmethod
    def moveBottomIcon(qta_color=None) -> QtGui.QIcon:
        return Icons._icon("mdi.arrow-collapse-down", qta_color)

    @staticmethod
    def questionIcon(qta_color=None) -> QtGui.QIcon:
        if not qta_color:
            qta_color = Color().blueColor()
        return Icons._icon("fa5s.question-circle", qta_color)

    @staticmethod
    def refreshIcon(qta_color=None) -> QtGui.QIcon:
        return Icons._icon("ei.refresh", qta_color)

    @staticmethod
    def resizeIcon(qta_color=None) -> QtGui.QIcon:
        return Icons._icon("ph.frame-corners", qta_color)

    @staticmethod
    def copyIcon(qta_color=None) -> QtGui.QIcon:
        if not qta_color:
            qta_color = Color().blueColor()
        return Icons._icon("fa6.copy", qta_color)

    @staticmethod
    def pasteIcon(qta_color=None) -> QtGui.QIcon:
        if not qta_color:
            qta_color = Color().blueColor()
        return Icons._icon("fa6.paste", qta_color)

    @staticmethod
    def configureIcon(qta_color=None) -> QtGui.QIcon:
        return Icons._icon("fa6s.gear", qta_color)

    @staticmethod
    def editIcon(qta_color=None) -> QtGui.QIcon:
        if not qta_color:
            qta_color = Color().blueColor()
        return Icons._icon("mdi6.rename-box-outline", qta_color)

    @staticmethod
    def horizontalSeparatorIcon(qta_color=None) -> QtGui.QIcon:
        return Icons._icon("mdi.power-on", qta_color)

    @staticmethod
    def calculateIcon(qta_color=None) -> QtGui.QIcon:
        return Icons._icon("ph.math-operations", qta_color)

    @staticmethod
    def axisIcon(qta_color=None) -> QtGui.QIcon:
        return Icons._icon("mdi.axis", qta_color)

    @staticmethod
    def buttonIcon(qta_color=None) -> QtGui.QIcon:
        return Icons._icon("ri.radio-button-line", qta_color)

    @staticmethod
    def boxIcon(qta_color=None) -> QtGui.QIcon:
        return Icons._icon("ri.checkbox-blank-fill", qta_color)

    @staticmethod
    def hatIcon(qta_color=None) -> QtGui.QIcon:
        return Icons._icon("fa5s.arrows-alt", qta_color)

    @staticmethod
    def validIcon(qta_color="#2abd38") -> QtGui.QIcon:
        return Icons._icon("fa5.check-circle", qta_color=qta_color)

    @staticmethod
    def invalidIcon(qta_color="#b35f1b") -> QtGui.QIcon:
        return Icons._icon("ei.remove-circle", qta_color=qta_color)

    @staticmethod
    def recordIcon(qta_color="#c7450e"):
        return Icons._icon("mdi.checkbox-blank-circle", qta_color=qta_color)

    @staticmethod
    def stopIcon(qta_color="#c7450e"):
        return Icons._icon("mdi.stop", qta_color=qta_color)

    @staticmethod
    def pauseIcon(qta_color="#535353"):
        return Icons._icon("mdi.pause", qta_color=qta_color)

    @staticmethod
    def playIcon(qta_color="#0BA012"):
        return Icons._icon("fa6s.play", qta_color=qta_color)

    @staticmethod
    def listenIcon(qta_color="#34b7eb"):
        return Icons._icon("fa6s.microphone", qta_color=qta_color)

    @staticmethod
    def disconnectedIcon(qta_color=None):
        if qta_color is None:
            qta_color = Color().tabMissingForegroundColor()
        return Icons._icon("mdi.power-plug-off", qta_color=qta_color)

    @staticmethod
    def usedIcon(qta_color=None):
        if qta_color is None:
            qta_color = Color().tabUsedForegroundColor()
        return Icons._icon("fa6s.sitemap", qta_color=qta_color)

    @staticmethod
    def warningIcon(qta_color=None):
        if qta_color is None:
            qta_color = Color().yellowColor()
        return Icons._icon("ph.shield-warning-fill", qta_color=qta_color)

    @staticmethod
    def yellowWarningIcon(qta_color=None):
        if qta_color is None:
            qta_color = Color().yellowColor()
        return Icons._icon("ph.shield-warning-fill", qta_color=qta_color)

    @staticmethod
    def errorIcon(qta_color="#c7450e"):
        return Icons._icon("fa5s.error", qta_color=qta_color)

    @staticmethod
    def infoIcon(qta_color="#34b7eb"):
        return Icons._icon("fa5s.info-circle", qta_color=qta_color)

    @staticmethod
    def mappedOtherIcon(qta_color=None):
        if not qta_color:
            qta_color = Color().normalColor()
        return Icons._icon("ph.tree-structure-thin", qta_color=qta_color)

    @staticmethod
    def aircraftIcon():
        return Icons._icon("mdi.airplane")

    @staticmethod
    def lockIcon(qta_color=None):
        if not qta_color:
            qta_color = Color().orangeColor()
        return Icons._icon("fa5s.lock", qta_color=qta_color)

    @staticmethod
    def unlockIcon(qta_color=None):
        if not qta_color:
            qta_color = Color().greenColor()
        return Icons._icon("fa5s.lock-open", qta_color=qta_color)

    @staticmethod
    def filterIcon(qta_color=None):
        if not qta_color:
            qta_color = Color().blueColor()
        return Icons._icon("mdi.filter", qta_color=qta_color)

    @staticmethod
    def tabIcon(qta_color=None):
        if not qta_color:
            qta_color = Color().blueColor()
        return Icons._icon("mdi6.table-row", qta_color=qta_color)

    @staticmethod
    def noFilterIcon():
        return Icons._icon("mdi.filter-off")

    @staticmethod
    def mappedIcon(qta_color=None):
        if not qta_color:
            qta_color = Color().blueColor()
        return Icons._icon("ri.organization-chart", qta_color=qta_color)

    @staticmethod
    def noMappedIcon(qta_color=None):
        if not qta_color:
            qta_color = Color().grayColor()
        return Icons._icon("ri.organization-chart", qta_color=qta_color)

    @staticmethod
    def treeIcon(qta_color=None):
        if not qta_color:
            qta_color = Color().yellowColor()
        return Icons._icon("ph.tree-structure-thin", qta_color=qta_color)

    @staticmethod
    def chevronIcon(qta_color=None):
        if not qta_color:
            qta_color = Color().grayColor()
        return Icons._icon("ph.tag-chevron-fill", qta_color=qta_color)

    @staticmethod
    def emptyIcon(qta_color=None):
        if not qta_color:
            qta_color = Color().grayColor()
        return Icons._icon("mdi.circle-off-outline", qta_color=qta_color)

    @staticmethod
    def waitIcon(qta_color=None):
        if not qta_color:
            qta_color = Color().grayColor()
        return Icons._icon("mdi.refresh", qta_color=qta_color)

    @staticmethod
    def collapseAllIcon():
        return Icons._icon("mdi6.arrow-collapse-vertical")

    @staticmethod
    def expandAllIcon():
        return Icons._icon("mdi6.arrow-expand-vertical")

    @staticmethod
    def syncIcon():
        return Icons._icon("mdi6.format-horizontal-align-left")

    @staticmethod
    def remoteControlIcon():
        return Icons._icon("mdi.remote")

    @staticmethod
    def arrowIcon(direction: str = "right", qta_color=None):
        icon_map = {"right": "ei.arrow-right", "left": "ei.arrow-left", "up": "ei.arrow-up", "down": "ei.arrow-down"}
        icon_value = icon_map.get(direction, "mdi.arrow-right")
        return Icons._icon(icon_value, qta_color=qta_color)

    @staticmethod
    def focusIcon(qta_color=None):
        return Icons._icon("msc.debug-stackframe-focused", qta_color=qta_color)

    @staticmethod
    def viewIcon(qta_color=None):
        return Icons._icon("mdi.eye-outline", qta_color=qta_color)

    @staticmethod
    def circleArrowLeft(qta_color=None):
        return Icons._icon("mdi.arrow-left-circle", qta_color=qta_color)

    @staticmethod
    def circleArrowRight(qta_color=None):
        return Icons._icon("mdi.arrow-right-circle", qta_color=qta_color)

    @staticmethod
    def circleArrowUp(qta_color=None):
        return Icons._icon("mdi.arrow-up-circle", qta_color=qta_color)

    @staticmethod
    def circleArrowDown(qta_color=None):
        return Icons._icon("mdi.arrow-down-circle", qta_color=qta_color)

    @staticmethod
    def circleArrowLast(qta_color=None):
        return Icons._icon("mdi.page-last", qta_color=qta_color)

    @staticmethod
    def circleArrowFirst(qta_color=None):
        return Icons._icon("mdi.page-first", qta_color=qta_color)

    @staticmethod
    def arrowNext(qta_color=None):
        return Icons._icon("fa5s.angle-right", qta_color=qta_color)

    @staticmethod
    def arrowPrevious(qta_color=None):
        return Icons._icon("fa5s.angle-left", qta_color=qta_color)

    @staticmethod
    def arrowFirst(qta_color=None):
        return Icons._icon("fa5s.angle-double-left", qta_color=qta_color)

    @staticmethod
    def arrowLast(qta_color=None):
        return Icons._icon("fa5s.angle-double-right", qta_color=qta_color)

    @staticmethod
    def _icon(value: str, qta_color=None):
        if qta_color and isinstance(qta_color, str):
            qta_color = QtGui.QColor(qta_color)
        icon = load_icon(value, qta_color=qta_color) if qta_color is not None else load_icon(value)
        if icon is None:
            syslog.error(f"ICON: icon not found: [{value}]")
            icon = load_icon("mdi.alert-circle-outline", qta_color="#FFAE00")  # fallback icon
        return icon

    def to_pixmap(icon: QtGui.QIcon, pixels=24):
        """convers an icon to a pixmap"""
        # icon : QtGui.QIcon = Icons.warningIcon()
        return icon.pixmap(QtCore.QSize(pixels, pixels))


@SingletonDecorator
class Pixmaps:
    """holds common pixmaps"""

    def __init__(self):
        self._icon_size = QtCore.QSize(16, 16)
        on_icon = load_icon("mdi.checkbox-blank-circle", use_qta=True, qta_color=Color().onColor())
        self.onIconPixmap = on_icon.pixmap(self._icon_size)
        off_icon = load_icon("mdi.checkbox-blank-circle", use_qta=True, qta_color=Color().offColor())
        self.offIconPixmap = off_icon.pixmap(self._icon_size)
        self.warningIconPixmap = Icons.to_pixmap(Icons.warningIcon(), pixels=24)
        icon = Icons.horizontalSeparatorIcon()
        self.horizontalSeparatorPixmap = icon.pixmap(QtCore.QSize(24, 24))


class Buttons:
    """common UI button widgets"""

    maxHeight = 24  # max height in pixels
    # Optional parent applied when callers omit one (avoids top-level HWND flashes).
    _default_parent = None

    @staticmethod
    def _template(
        label: str = "",
        icon_source: str = "",
        tooltip: str | None = None,
        callback: Callable | None = None,
        callbackEx: Callable | None = None,
        no_keyboard: bool = True,
        data: object = None,
        width: int | None = None,
        height: int | None = None,
        size: int = 16,
        color=None,
        parent=None,
    ):

        assert isinstance(label, (type(None), str)), "invalid label"
        assert isinstance(icon_source, (type(None), str, QtGui.QIcon)), "invalid icon_source"
        assert isinstance(tooltip, (type(None), str)), "invalid tooltip"
        assert isinstance(callback, (type(None), Callable)), "invalid callback"
        assert isinstance(callbackEx, (type(None), Callable)), "invalid callbackEx"
        assert isinstance(no_keyboard, bool), "invalid no_keyboard"
        assert isinstance(data, (type(None), object)), "invalid data"
        assert isinstance(width, (type(None), int)), "invalid width"
        assert isinstance(height, (type(None), int)), "invalid height"
        assert isinstance(size, int), "invalid size"

        if parent is None:
            parent = Buttons._default_parent

        if no_keyboard:
            widget = NoKeyboardPushButton(parent=parent)
        else:
            widget = QIconPushButton(parent=parent)

        widget.data = data
        if label:
            widget.setText(label)

        if icon_source:
            if isinstance(icon_source, str):
                icon = gremlin.util.load_icon(icon_source, qta_color=color)
            elif isinstance(icon_source, QtGui.QIcon):
                icon = icon_source
            else:
                icon = None
            if icon:
                widget.setIcon(icon)
                widget.setIconSize(QtCore.QSize(size, size))
        widget.setSizePolicy(QtWidgets.QSizePolicy.Policy.Fixed, QtWidgets.QSizePolicy.Minimum)

        if tooltip:
            widget.setToolTip(tooltip)

        # hook callbacks
        widget.setCallback(callback)
        widget.setCallbackEx(callbackEx)

        widget.setMaximumHeight(Buttons.maxHeight)
        if width is not None:
            widget.setMaximumWidth(width)
        if height is not None:
            widget.setMaximumHeight(height)
        return widget

    @staticmethod
    def getDeleteWidget(
        label: str | None = None,
        tooltip: str | None = None,
        callback: Callable | None = None,
        no_keyboard: bool = True,
        data: object = None,
        size: int = 24,
        icon_size: int = 16,
        color=None,
    ):
        if not tooltip:
            tooltip = "Delete"
        button = Buttons._template(
            label=label,
            icon_source="mdi6.delete",
            tooltip=tooltip,
            callback=callback,
            no_keyboard=no_keyboard,
            data=data,
            size=icon_size,
            color=color,
        )
        if size is not None and not label:
            # only set the size if the label is not provided or autosize
            button.setFixedSize(size, size)
        return button

    @staticmethod
    def getAddWidget(
        label: str | None = "Add",
        tooltip: str | None = "Add",
        callback: Callable | None = None,
        no_keyboard: bool = True,
        data: object = None,
        color=None,
    ):
        """add button"""
        if not color:
            color = Color().blueColor()
        button = Buttons._template(
            label=label,
            icon_source="ri.add-box-fill",
            color=color,
            tooltip=tooltip,
            callback=callback,
            no_keyboard=no_keyboard,
            data=data,
        )
        return button

    @staticmethod
    def getRemoveWidget(
        label: str = "Remove",
        tooltip: str = "Remove",
        callback: Callable | None = None,
        no_keyboard: bool = True,
        data: object = None,
    ):
        return Buttons._template(
            label=label,
            icon_source="mdi6.close-thick",
            tooltip=tooltip,
            callback=callback,
            no_keyboard=no_keyboard,
            data=data,
        )

    @staticmethod
    def getEditWidget(
        label: str | None = None,
        tooltip: str = "Edit",
        callback: Callable | None = None,
        no_keyboard: bool = True,
        data: object = None,
    ):
        return Buttons._template(label=label, icon_source="msc.edit", tooltip=tooltip, callback=callback, no_keyboard=no_keyboard, data=data)

    @staticmethod
    def getSearchWidget(
        label: str | None = None,
        tooltip: str = "Search",
        callback: Callable | None = None,
        no_keyboard: bool = True,
        data: object = None,
    ):
        icon = Icons.findIcon()
        return Buttons._template(label=label, icon_source=icon, tooltip=tooltip, callback=callback, no_keyboard=no_keyboard, data=data)

    @staticmethod
    def getKeyboardWidget(
        label: str | None = None,
        tooltip: str = "Select Keys",
        callback: Callable | None = None,
        no_keyboard: bool = True,
        data: object = None,
    ):
        return Buttons._template(
            label=label,
            icon_source="fa5.keyboard",
            tooltip=tooltip,
            callback=callback,
            no_keyboard=no_keyboard,
            data=data,
        )

    @staticmethod
    def getHelpWidget(
        label: str | None = None,
        tooltip: str = "Help",
        callback: Callable | None = None,
        no_keyboard: bool = True,
        data: object = None,
    ):
        return Buttons._template(label=label, icon_source="mdi.help", tooltip=tooltip, callback=callback, no_keyboard=no_keyboard, data=data)

    @staticmethod
    def getGrabWidget(
        label: str | None = None,
        tooltip: str = "Grab Value",
        callback: Callable | None = None,
        no_keyboard: bool = True,
        data: object = None,
        width: int = 24,
    ):
        return Buttons._template(
            label=label,
            icon_source=Icons.recordIcon(),
            tooltip=tooltip,
            callback=callback,
            no_keyboard=no_keyboard,
            data=data,
            width=width,
        )

    @staticmethod
    def getListenWidget(
        label: str = "Listen",
        tooltip: str = "Listen for input",
        callback: Callable | None = None,
        no_keyboard: bool = True,
        data: object | None = None,
        width: int | None = None,
    ):
        return Buttons._template(
            label=label,
            icon_source=Icons.listenIcon(),
            tooltip=tooltip,
            callback=callback,
            no_keyboard=no_keyboard,
            data=data,
            width=width,
        )

    @staticmethod
    def getClearWidget(
        label: str = "Clear",
        tooltip: str = "Clear",
        callback: Callable | None = None,
        no_keyboard: bool = True,
        data: object = None,
        width: int | None = None,
        height: int | None = 24,
    ):
        return Buttons._template(
            label=label,
            icon_source=Icons.trashIcon(),
            tooltip=tooltip,
            callback=callback,
            no_keyboard=no_keyboard,
            data=data,
            width=width,
            height=height,
        )

    @staticmethod
    def getEraserWidget(
        label: str | None = None,
        tooltip: str = "Clear",
        callback: Callable | None = None,
        no_keyboard: bool = True,
        data: object = None,
        width: int = 24,
        height: int = 24,
    ):
        return Buttons._template(
            label=label,
            icon_source=Icons.eraserIcon(),
            tooltip=tooltip,
            callback=callback,
            no_keyboard=no_keyboard,
            data=data,
            width=width,
            height=height,
        )

    @staticmethod
    def getFolderWidget(
        label: str | None = None,
        tooltip: str | None = None,
        callback: Callable | None = None,
        no_keyboard: bool = True,
        data: object = None,
        width: int = 24,
        height: int = 24,
    ):
        return Buttons._template(
            label=label,
            icon_source=Icons.folderIcon(),
            tooltip=tooltip,
            callback=callback,
            no_keyboard=no_keyboard,
            data=data,
            width=width,
            height=height,
        )

    @staticmethod
    def getTabFilterWidget(
        label: str | None = None,
        tooltip: str | None = None,
        callback: Callable | None = None,
        no_keyboard: bool = True,
        data: object = None,
        width: int = 24,
        height: int = 24,
    ):
        return Buttons._template(
            label=label,
            icon_source=Icons.tabIcon(),
            tooltip=tooltip,
            callback=callback,
            no_keyboard=no_keyboard,
            data=data,
            width=width,
            height=height,
        )

    @staticmethod
    def getSaveWidget(
        label: str | None = None,
        tooltip: str | None = None,
        callback: Callable | None = None,
        no_keyboard: bool = True,
        data: object = None,
        width: int = 24,
        height: int = 24,
    ):
        return Buttons._template(
            label=label,
            icon_source=Icons.saveIcon(),
            tooltip=tooltip,
            callback=callback,
            no_keyboard=no_keyboard,
            data=data,
            width=width,
            height=height,
        )

    @staticmethod
    def getOkWidget(
        label: str = "Ok",
        tooltip: str = "Accept",
        callback: Callable | None = None,
        no_keyboard: bool = True,
        data: object = None,
    ):
        return Buttons._template(label=label, icon_source=None, tooltip=tooltip, callback=callback, no_keyboard=no_keyboard, data=data)

    @staticmethod
    def getCancelWidget(
        label: str = "Cancel",
        tooltip: str = "Cancel",
        callback: Callable | None = None,
        no_keyboard: bool = True,
        data: object = None,
    ):
        return Buttons._template(label=label, icon_source=None, tooltip=tooltip, callback=callback, no_keyboard=no_keyboard, data=data)

    @staticmethod
    def getSortUpWidget(
        label: str | None = None,
        tooltip: str = "Sort up",
        callback: Callable | None = None,
        no_keyboard: bool = True,
        data: object = None,
    ):
        icon = Icons.sortUpIcon()
        return Buttons._template(label=label, icon_source=icon, tooltip=tooltip, callback=callback, no_keyboard=no_keyboard, data=data)

    @staticmethod
    def getSortDownWidget(
        label: str | None = None,
        tooltip: str = "Sort Down",
        callback: Callable | None = None,
        no_keyboard: bool = True,
        data: object = None,
    ):
        icon = Icons.sortDownIcon()
        return Buttons._template(label=label, icon_source=icon, tooltip=tooltip, callback=callback, no_keyboard=no_keyboard, data=data)

    @staticmethod
    def getRefreshWidget(
        label: str | None = None,
        tooltip: str = "Refresh",
        callback: Callable | None = None,
        no_keyboard: bool = True,
        data: object = None,
    ):
        icon = Icons.refreshIcon(Color().greenColor())
        return Buttons._template(label=label, icon_source=icon, tooltip=tooltip, callback=callback, no_keyboard=no_keyboard, data=data)

    @staticmethod
    def getResizeWidget(
        label: str | None = None,
        tooltip: str = "AutoSize",
        callback: Callable | None = None,
        no_keyboard: bool = True,
        data: object = None,
    ):
        icon = Icons.resizeIcon()
        return Buttons._template(label=label, icon_source=icon, tooltip=tooltip, callback=callback, no_keyboard=no_keyboard, data=data)

    @staticmethod
    def getListSyncWidget(
        label: str | None = None,
        tooltip: str = "Find In List",
        callback: Callable | None = None,
        no_keyboard: bool = True,
        data: object = None,
        color=None,
    ):
        icon = Icons.syncIcon()
        return Buttons._template(
            label=label,
            icon_source=icon,
            tooltip=tooltip,
            callback=callback,
            no_keyboard=no_keyboard,
            data=data,
            color=color,
        )

    @staticmethod
    def getPasteWidget(tooltip: str = "Paste", callback: Callable | None = None, color=None):
        """creates a paste widget

        :param tooltip: the tooltip to show
        :callback : optional the callback on click
        """
        return Buttons._template(
            label=None,
            icon_source=Icons.pasteIcon(),
            tooltip=tooltip,
            callback=callback,
            no_keyboard=True,
            data=None,
            color=color,
        )

    @staticmethod
    def getCopyWidget(tooltip: str = "Copy", callback: Callable | None = None, color=None):
        """creates a copy widget

        :param tooltip: the tooltip to show
        :callback : optional the callback on click

        """
        return Buttons._template(
            label=None,
            icon_source=Icons.copyIcon(),
            tooltip=tooltip,
            callback=callback,
            no_keyboard=True,
            data=None,
            color=color,
        )

    @staticmethod
    def getCollapseAllWidget(tooltip: str = "Collapse All", callback: Callable | None = None, width: int = 24, height: int = 24):
        return Buttons._template(
            label=None,
            icon_source=Icons.collapseAllIcon(),
            tooltip=tooltip,
            callback=callback,
            width=width,
            height=height,
        )

    @staticmethod
    def getExpandAllWidget(tooltip: str = "Expland All", callback: Callable | None = None, width: int = 24, height: int = 24):
        return Buttons._template(
            label=None,
            icon_source=Icons.expandAllIcon(),
            tooltip=tooltip,
            callback=callback,
            width=width,
            height=height,
        )

    @staticmethod
    def getRecordWidget(tooltip: str = "Record", callback: Callable | None = None, width: int = 24, height: int = 24):
        return Buttons._template(label=None, icon_source=Icons.recordIcon(), tooltip=tooltip, callback=callback, width=width, height=height)

    @staticmethod
    def getPlayWidget(tooltip: str = "Play", callback: Callable | None = None, width: int = 24, height: int = 24):
        return Buttons._template(label=None, icon_source=Icons.playIcon(), tooltip=tooltip, callback=callback, width=width, height=height)

    @staticmethod
    def getMoveUpWidget(tooltip: str = "Move Up", callback: Callable | None = None, width: int = 24, height: int = 24, data: object = None):
        return Buttons._template(
            label=None,
            icon_source=Icons.moveUpIcon(),
            tooltip=tooltip,
            callback=callback,
            width=width,
            height=height,
            data=data,
        )

    @staticmethod
    def getMoveDownWidget(tooltip: str = "Move Down", callback: Callable | None = None, width: int = 24, height: int = 24, data: object = None):
        return Buttons._template(
            label=None,
            icon_source=Icons.moveDownIcon(),
            tooltip=tooltip,
            callback=callback,
            width=width,
            height=height,
            data=data,
        )

    @staticmethod
    def getMoveTopWidget(tooltip: str = "Move Top", callback: Callable | None = None, width: int = 24, height: int = 24, data: object = None):
        return Buttons._template(
            label=None,
            icon_source=Icons.moveTopIcon(),
            tooltip=tooltip,
            callback=callback,
            width=width,
            height=height,
            data=data,
        )

    @staticmethod
    def getMoveBottomWidget(tooltip: str = "Move Bottom", callback: Callable | None = None, width: int = 24, height: int = 24, data: object = None):
        return Buttons._template(
            label=None,
            icon_source=Icons.moveBottomIcon(),
            tooltip=tooltip,
            callback=callback,
            width=width,
            height=height,
            data=data,
        )


class WidgetTracker:
    def __init__(self):
        self._widget_cache = {}

    def registerWidget(self, widget):
        """registers widget for cleanup - this is needed because QT doesn't tell us when widgets are discarded so we need to manually track this here
        so widgets cleanup correctly and remove any hooks / references"""
        self._widget_cache[widget] = widget

    def unregisterWidget(self, widget):
        """removes a widget from the cleanup list"""
        if widget in self._widget_cache:
            del self._widget_cache[widget]
            gremlin.util.delete_widget(widget)

    def clearRegisteredWidgets(self):
        """cleanup all widgets"""
        widgets = list(self._widget_cache.values())
        self._widget_cache = {}
        for widget in widgets:
            gremlin.util.delete_widget(widget)
        verbose = gremlin.config.Configuration().verbose_mode_ui_level(1)
        if verbose:
            syslog.info("TRACKER: clear()")


@SingletonDecorator
class DeviceWidgetTracker:
    def __init__(self):
        self._widget_cache = {}
        self.any_mode = "[any]"

    @staticmethod
    def _normalize_device_guid(device_guid):
        if not isinstance(device_guid, str):
            return gremlin.util.normalize_guid(device_guid)
        return device_guid

    def registerWidget(self, widget, device_guid, mode, input_type, input_id, key):
        mode = mode or self.any_mode
        device_guid = self._normalize_device_guid(device_guid)
        by_mode = self._widget_cache.setdefault(device_guid, {})
        by_input_type = by_mode.setdefault(mode, {})
        by_input_id = by_input_type.setdefault(input_type, {})
        by_key = by_input_id.setdefault(input_id, {})
        by_key[key] = widget

    def unregisterWidget(self, device_guid, mode, input_type, input_id, key):
        mode = mode or self.any_mode
        device_guid = self._normalize_device_guid(device_guid)
        by_mode = self._widget_cache.get(device_guid)
        if not by_mode:
            return
        by_input_type = by_mode.get(mode)
        if not by_input_type:
            return
        by_input_id = by_input_type.get(input_type)
        if not by_input_id:
            return
        inner = by_input_id.get(input_id)
        if inner is not None and key in inner:
            inner[key] = None

    def clear(self):
        self._widget_cache = {}
        verbose = gremlin.config.Configuration().verbose_mode_ui_level(1)
        if verbose:
            syslog.info("DEVICE WIDGET TRACKER: clear()")

    def getWidget(self, device_guid, mode, input_type, input_id, key):
        mode = mode or self.any_mode
        device_guid = self._normalize_device_guid(device_guid)
        by_mode = self._widget_cache.get(device_guid)
        if not by_mode:
            return None
        by_input_type = by_mode.get(mode)
        if not by_input_type:
            return None
        by_input_id = by_input_type.get(input_type)
        if not by_input_id:
            return None
        by_key = by_input_id.get(input_id)
        if by_key is None:
            return None
        return by_key.get(key)

    def getCache(self, device_guid, mode, input_type):
        mode = mode or self.any_mode
        device_guid = self._normalize_device_guid(device_guid)
        by_mode = self._widget_cache.setdefault(device_guid, {})
        by_input_type = by_mode.setdefault(mode, {})
        return by_input_type.setdefault(input_type, {})


@SingletonDecorator
class StateTracker:
    def __init__(self):

        self._axis_cache = {}

        self._button_cache = {}
        self._state_cache = {}
        el = gremlin.event_handler.EventListener()
        el.button_state_change.connect(self._button_state_change)
        el.axis_state_change.connect(self._axis_state_change)
        el.select_input_completed.connect(self._select_input_completed)
        el.update_input_state.connect(self._update_input_state)
        self._queue = []

    @staticmethod
    def _normalize_device_guid(device_guid):
        if not isinstance(device_guid, str):
            return gremlin.util.normalize_guid(device_guid)
        return device_guid

    def _key(self, input_id):
        if hasattr(input_id, "message_key"):
            # item has a special key to use for indexing input ID
            return input_id.message_key
        return str(input_id)

    def _lookup_widget(self, cache, device_guid, input_type, input_id):
        device_guid = self._normalize_device_guid(device_guid)
        by_input_type = cache.get(device_guid)
        if not by_input_type:
            return None
        widget_map = by_input_type.get(input_type)
        if not widget_map:
            return None
        return widget_map.get(self._key(input_id))

    def registerButtonState(self, widget, device_guid, input_type, input_id):
        if not isinstance(device_guid, str):
            device_guid = gremlin.util.normalize_guid(device_guid)
        if device_guid not in self._button_cache:
            self._button_cache[device_guid] = {}
        if input_type not in self._button_cache[device_guid]:
            self._button_cache[device_guid][input_type] = {}
        key = self._key(input_id)
        if key:
            # print (f"Add button {key}")
            self._button_cache[device_guid][input_type][key] = widget

    def unregisterButtonState(self, device_guid, input_type, input_id):
        if not isinstance(device_guid, str):
            device_guid = gremlin.util.normalize_guid(device_guid)
        if device_guid in self._button_cache and input_type in self._button_cache[device_guid]:
            key = self._key(input_id)
            if key in self._button_cache[device_guid][input_type]:
                # print (f"Remove button {key}")
                del self._button_cache[device_guid][input_type][key]

    def registerAxisState(self, widget, device_guid, input_type, input_id):
        if hasattr(widget, "deleted"):
            widget.deleted.connect(self._widget_deleted)
        if not isinstance(device_guid, str):
            device_guid = gremlin.util.normalize_guid(device_guid)
        if device_guid not in self._axis_cache:
            self._axis_cache[device_guid] = {}
        if input_type not in self._axis_cache[device_guid]:
            self._axis_cache[device_guid][input_type] = {}
        key = self._key(input_id)
        # print (f"Add axis {key}")
        self._axis_cache[device_guid][input_type][key] = widget

    @QtCore.Slot(object)
    def _widget_deleted(self, widget):
        widget.deleted.disconnect(self._widget_deleted)
        self._delete_widget(widget)

    def _delete_widget(self, widget):
        """deletes a widget"""
        for device_guid in self._axis_cache:
            for input_type in self._axis_cache[device_guid]:
                for key in self._axis_cache[device_guid][input_type]:
                    if self._axis_cache[device_guid][input_type][key] == widget:
                        del self._axis_cache[device_guid][input_type][key]
                        break

    def clear(self):
        self._axis_cache.clear()
        self._button_cache.clear()

    def unregisterAxisState(self, device_guid, input_type, input_id):
        if not isinstance(device_guid, str):
            device_guid = gremlin.util.normalize_guid(device_guid)
        if device_guid in self._axis_cache and input_type in self._axis_cache[device_guid]:
            key = self._key(input_id)
            if key in self._axis_cache[device_guid][input_type]:
                del self._axis_cache[device_guid][input_type][key]

    def _button_state_change(self, event: gremlin.event_handler.Event):
        gremlin.util.InvokeUiMethod(self._button_state_change_ui, event)

    def _button_state_change_ui(self, event: gremlin.event_handler.Event):
        gremlin.util.assert_ui_thread()

        if gremlin.shared_state.is_running:
            # do not update while profile is running
            return

        if gremlin.shared_state.is_repeater_suspended():
            return

        self._process_event(event)

    def _process_event(self, event: gremlin.event_handler.Event):
        if event.is_axis:
            # ignore non button events
            return
        device_guid = event.device_guid
        input_type = event.event_type
        input_id = event.identifier
        match input_type:
            case InputType.JoystickButton | InputType.Midi | InputType.OpenSoundControl:
                state = event.is_pressed
            case InputType.JoystickHat:
                state = event.value
            case _:
                if hasattr(input_id, "button_value"):
                    state = input_id.button_value
                else:
                    state = input_id

        self._store_state(device_guid, input_type, input_id, state)
        self._update_widget(device_guid, input_type, input_id, state)

    def _get_device_state(self, device_guid, input_type, input_id):
        """gets the current state or value of the item"""
        state = None
        match input_type:
            case InputType.JoystickAxis:
                state = gremlin.joystick_handling.get_axis(device_guid, input_id)
            case InputType.JoystickButton:
                state = gremlin.joystick_handling.get_button(device_guid, input_id)
            case InputType.JoystickHat:
                value = gremlin.joystick_handling.get_hat(device_guid, input_id)
                import vjoy.vjoy

                if value in vjoy.vjoy.Hat.to_continuous_position:
                    state = vjoy.vjoy.Hat.to_continuous_position[value]

            case InputType.OpenSoundControl:
                pass
            case InputType.Midi:
                pass
            case InputType.KeyboardLatched:
                pass
        return state

    def _update_widget(self, device_guid, input_type, input_id, state):
        """updates the state of the widget"""

        gremlin.util.assert_ui_thread()

        from shiboken6 import Shiboken

        widget = self._lookup_widget(self._button_cache, device_guid, input_type, input_id)
        if widget is None:
            return
        if not Shiboken.isValid(widget) or not widget.enabled:
            return

        match input_type:
            case InputType.JoystickButton:
                if hasattr(widget, "_update_value"):
                    widget._update_value(state)
            case InputType.JoystickHat:
                if hasattr(widget, "_update_hat"):
                    widget._update_hat(state)
            case InputType.OpenSoundControl:
                if hasattr(widget, "_update_value"):
                    widget._update_value(state)
            case InputType.Midi:
                if hasattr(widget, "_update_value"):
                    widget._update_value(state)

    def _store_state(self, device_guid, input_type, input_id, state):
        """stores the last button state for the given input"""
        if not isinstance(device_guid, str):
            device_guid = gremlin.util.normalize_guid(device_guid)
        if device_guid not in self._state_cache:
            self._state_cache[device_guid] = {}
        if input_type not in self._state_cache[device_guid]:
            self._state_cache[device_guid][input_type] = {}
        # device_name = gremlin.joystick_handling.device_name_from_guid(device_guid)
        # print (f"Store: {device_name} {InputType.to_display_name(input_type)} {input_id} state: {state}")
        self._state_cache[device_guid][input_type][input_id] = state

    def _get_state(self, device_guid, input_type, input_id):
        """gets the last button state for the given input"""
        if not isinstance(device_guid, str):
            device_guid = gremlin.util.normalize_guid(device_guid)
        if device_guid in self._state_cache and input_type in self._state_cache[device_guid] and input_id in self._state_cache[device_guid][input_type]:
            return self._state_cache[device_guid][input_type][input_id]
        return None

    def _axis_state_change(self, event: gremlin.event_handler.Event):
        gremlin.util.InvokeUiMethod(self._axis_state_change_ui, event)

    def _axis_state_change_ui(self, event: gremlin.event_handler.Event):
        gremlin.util.assert_ui_thread()
        if gremlin.shared_state.is_running:
            # do not update while profile is running
            return
        if gremlin.shared_state.is_repeater_suspended():
            return

        device_guid = self._normalize_device_guid(event.device_guid)
        input_type = event.event_type
        input_id = event.identifier
        value = event.value

        widget = self._lookup_widget(self._axis_cache, device_guid, input_type, input_id)
        if widget is None:
            return

        try:
            if Shiboken.isValid(widget) and widget.enabled and hasattr(widget, "_update_value"):
                widget._update_value(value)
        except Exception:
            # discarded by QT - ignore
            pass

    def getButtonWidget(self, device_guid, input_type, input_id):
        """gets the widget registered for a button state tracking"""
        return self._lookup_widget(self._button_cache, device_guid, input_type, input_id)

    def getAxisWidget(self, device_guid, input_type, input_id):
        return self._lookup_widget(self._axis_cache, device_guid, input_type, input_id)

    @QtCore.Slot(object, object, object)
    def _select_input_completed(self, device_guid, input_type, input_id):
        gremlin.util.InvokeUiMethod(self._select_input_completed_ui, device_guid, input_type, input_id)

    def _select_input_completed_ui(self, device_guid, input_type, input_id):
        gremlin.util.assert_ui_thread()
        state = self._get_state(device_guid, input_type, input_id)
        # device_name = gremlin.joystick_handling.device_name_from_guid(device_guid)
        # print (f"Completed: {device_name} {InputType.to_display_name(input_type)} {input_id} state: {state}")
        if state is not None:
            self._update_widget(device_guid, input_type, input_id, state)

    @QtCore.Slot(object)
    def _update_input_state(self, device_guid):
        gremlin.util.InvokeUiMethod(self._update_input_state_ui, device_guid)

    def _update_input_state_ui(self, device_guid):
        gremlin.util.assert_ui_thread()
        """updates all the state widgets related to a single device based on stored state"""
        if not isinstance(device_guid, str):
            device_guid = gremlin.util.normalize_guid(device_guid)

        # buttons
        button_by_type = self._button_cache.get(device_guid)
        if button_by_type:
            for input_type, widget_map in button_by_type.items():
                for widget in widget_map.values():
                    if not Shiboken.isValid(widget):
                        continue
                    input_id = widget.input_id
                    state = self._get_device_state(device_guid, input_type, input_id)
                    if state is not None:
                        self._update_widget(device_guid, input_type, input_id, state)

        # axes
        axis_by_type = self._axis_cache.get(device_guid)
        if axis_by_type:
            for input_type, widget_map in axis_by_type.items():
                for widget in widget_map.values():
                    if not Shiboken.isValid(widget):
                        continue
                    input_id = widget.input_id
                    state = self._get_device_state(device_guid, input_type, input_id)
                    if state is not None:
                        self._update_widget(device_guid, input_type, input_id, state)


# _tabsplitter_tracker = WidgetTracker()
_state_tracker = StateTracker()


class LeftRightPushButton(QtWidgets.QPushButton):
    """Implements a push button that distinguishes between left and right
    mouse clicks."""

    # Signal emitted when the button is pressed using the right mouse button
    clicked_right = QtCore.Signal()

    def __init__(self, label=None, parent=None):
        """Creates a new button instance.

        :param label the text to display on the button
        :param parent the parent of this button
        """
        super().__init__(label, parent)

    def mousePressEvent(self, event):
        """Handles mouse press events.

        :param event the mouse press event to handle
        """
        if event.button() == QtCore.Qt.RightButton:
            self.clicked_right.emit()
        else:
            super().mousePressEvent(event)


class QLineEdit(QtWidgets.QLineEdit):
    focusOut = QtCore.Signal()

    def __init__(
        self,
        text: str | None = None,
        callback: Callable | None = None,
        parent=None,
        tooltip: str | None = None,
        readonly: bool | None = None,
        update_on_text_change: bool = False,
    ):
        super().__init__(text=text, parent=parent)
        self._callback = callback
        self.focusOut.connect(self._handle_text_changed)
        if update_on_text_change:
            self.textChanged.connect(self._handle_text_internal_changed)
        if tooltip:
            self.setToolTip(tooltip)
        if readonly is not None:
            self.setReadOnly(readonly)

    def _handle_text_internal_changed(self, value: str):
        if self._callback:
            self._callback(value)

    def _handle_text_changed(self):
        if self._callback:
            self._callback(self.text())

    def focusOutEvent(self, event):
        self.focusOut.emit()
        return super().focusOutEvent(event)


class QFloatLineEdit(QWidget):
    """double input validator with optional range limits for input axis

    this line edit behaves like a spin box so it's interchangeable

    """

    valueChanged = QtCore.Signal(float)  # fires when the value changes
    doubleClick = QtCore.Signal()  # fires when the input is double clicked
    enabledChanged = QtCore.Signal(bool)  # fires when the enabled state changes

    def __init__(
        self,
        data=None,
        min_range=-1.0,
        max_range=1.0,
        decimals=3,
        step=0.01,
        value=0.0,
        chars=8,
        callback=None,
        tooltip=None,
        parent=None,
    ):
        super().__init__(parent)
        self._min_range = min_range
        self._max_range = max_range
        self._step = step
        self._decimals = decimals
        self._value = None
        self.main_layout = QtWidgets.QHBoxLayout(self)
        self.main_layout.setContentsMargins(0, 0, 0, 0)
        self._widget = QLineEdit()
        self._widget.focusOut.connect(self._focus_out)
        self._supressed_stack = 0

        # validate on field lost focus only
        # self._widget.textChanged.connect(self._validate)

        self.main_layout.addWidget(self._widget)

        self.installEventFilter(self)
        # self.setText("0")
        self.setValue(value)
        self._data = data
        if chars > 0:
            self._chars = chars
            self._update_width(chars)
        else:
            self.chars = 0

        if tooltip:
            self.setToolTip(tooltip)
        if callback:
            self.valueChanged.connect(callback)

    def pushSuppressed(self):
        self._supressed_stack += 1

    def popSuppressed(self, reset: bool = False):
        if self._supressed_stack > 0:
            self._supressed_stack -= 1
        if reset:
            self._supressed_stack = 0

    def setSuppressed(self, value: bool):
        if value:
            self.pushSuppressed()
        else:
            self.popSuppressed()

    @property
    def isSuppressed(self) -> bool:
        return self._supressed_stack > 0

    def _focus_out(self):
        # syslog.info("focus loss")
        value = self._widget.text()
        try:
            value = float(value)
        except Exception:
            value = self.value()
        self.setValue(value)

    def setReadOnly(self, value: bool):
        """sets or clears readonly state"""
        if not Shiboken.isValid(self):
            return
        self._widget.setReadOnly(value)

    @property
    def chars(self) -> int:
        return self._chars

    @chars.setter
    def chars(self, value: int):
        if value > 0 and value != self._chars:
            self._chars = value
            self._update_width(value)
        else:
            self._chars = 0
            self.setMaximumWidth(QSize.maxQSize().width())

    def _update_width(self, chars):
        w = get_text_width(str("m" * chars))
        self.setMaximumWidth(w)

    def changeEvent(self, event):
        if event.type() == QtCore.QEvent.EnabledChange:
            self.enabledChanged.emit(self.isEnabled())
            super().changeEvent(event)

    def eventFilter(self, widget, event):
        t = event.type()
        if t == QtCore.QEvent.Type.Wheel:
            # handle wheel up/down change
            if self._widget.isReadOnly() or not self._widget.isEnabled():
                return True  # cannot change the value if readonly or if the widget is not enabled
            v = self._to_value()
            if v is not None:
                el = gremlin.event_handler.EventListener()
                is_shifted = el.get_shifted_state()
                factor = 0.1 if is_shifted else 1.0
                if event.angleDelta().y() > 0:
                    # up
                    v += self._step * factor
                else:
                    # down
                    v -= self._step * factor
                if v < self._min_range:
                    v = self._min_range
                elif v > self._max_range:
                    v = self._max_range
                # v = gremlin.util.clamp(v, self._min_range, self._max_range)
                self.setValue(v)

            return True  # filter the wheel event
        elif t == QtCore.QEvent.Type.FocusAboutToChange:
            syslog.info("focus about to change")
            value = self._to_value()
            if value is None:
                return True  # skip the event
        elif t == QtCore.QEvent.Type.FocusOut:
            # format the input to the correct decimals
            # syslog.info("focus loss")
            self.setValue(self.value())
        elif t == QtCore.QEvent.Type.MouseButtonDblClick and not self.isSuppressed():
            self.doubleClick.emit()

        return super().eventFilter(widget, event)

    def keyPressEvent(self, event):
        if event == QtGui.QKeySequence.StandardKey.Paste:
            text = QtWidgets.QApplication.clipboard().text()
            if text:
                text = text.strip()
            try:
                value = float(text)
                self.setValue(value)
                return True
            except Exception:
                pass

        return super().keyPressEvent(event)

    def _update_value(self, value, emit: bool = True, format: bool = True):
        gremlin.util.assert_ui_thread()
        if not Shiboken.isValid(self):
            return
        if value is None:
            return
        current_value = self._value

        if self._decimals > 0:
            s_value = f"{float(value):0.{self._decimals}f}"
        else:
            s_value = f"{int(value)}"
        with QtCore.QSignalBlocker(self):
            self._widget.setText(s_value)
        if current_value is None or current_value != value:
            self._value = value
            if emit and not self.isSuppressed:
                self.valueChanged.emit(value)

    @QtCore.Slot()
    def _validate(self):
        """called whenever the text changes"""
        text = self._widget.text()
        try:
            value = float(text)
            self._update_value(value, format=False)
            return True
        except Exception:
            return False

    def setValue(self, value: float, emit: bool = True):
        """sets the value"""
        # if not gremlin.util.is_close(self._value, value):
        gremlin.util.InvokeUiMethod(self._update_value, value, emit)

    def _to_value(self, text: str | None = None):
        if text is None:
            text = self._widget.text()
        try:
            if text:
                value = float(text)
            else:
                return None
        except Exception:
            return None

        if value < self._min_range:
            value = self._min_range
        elif value > self._max_range:
            value = self._max_range

        return value

    def value(self) -> float:
        """current value, None if not a valid input"""
        return self._value

    def isValid(self):
        """true if the input in the box is currently valid"""
        return self.hasAcceptableInput()

    def step(self):
        """mouse wheel step value"""
        return self._step

    def setStep(self, step):
        self._step = step

    def setSingleStep(self, step):
        self._step = step

    def decimals(self):
        return self._decimals

    def setDecimals(self, decimals):
        decimals = max(decimals, 0)
        if self._decimals != decimals:
            self._decimals = decimals
            v = self._to_value()
            if v is not None:
                # correct to the new number of decimals
                self.setValue(v)

    def setRange(self, bottom, top):
        if top < bottom:
            bottom, top = top, bottom
        self._min_range = bottom
        self._max_range = top

        # self._validator.setBottom(bottom)
        # self._validator.setTop(top)

        self._update_value(self.value())

    def setMaximum(self, top):
        self._max_range = top
        # self._validator.setTop(top)
        self._update_value(self.value())

    def setMinimum(self, bottom):
        self._min_range = bottom
        # self._validator.setBottom(bottom)
        self._update_value(self.value())

    def minimum(self):
        return self._min_range

    def maximum(self):
        return self._max_range

    @property
    def data(self):
        return self._data

    @data.setter
    def data(self, value):
        self._data = value


# alias
QDataFloatLineEdit = QFloatLineEdit


class QFloatLineEditEx(QWidget):
    """double input validator with optional range limits for input axis

    this line edit behaves like a spin box so it's interchangeable

    """

    valueChanged = QtCore.Signal(float)  # fires when the value changes
    doubleClick = QtCore.Signal()  # fires when the input is double clicked

    def __init__(
        self,
        data=None,
        min_range=-1.0,
        max_range=1.0,
        decimals=3,
        step=0.01,
        value=0.0,
        chars=8,
        callback=None,
        parent=None,
    ):
        super().__init__(parent)
        self.main_layout = QtWidgets.QHBoxLayout(self)
        self.main_layout.setContentsMargins(0, 0, 0, 0)
        self._widget = QtWidgets.QLineEdit()
        self.main_layout.addWidget(self._widget)

        self._min_range = min_range
        self._max_range = max_range
        self._step = step
        self._decimals = decimals
        self._value = None
        # self._validator = QFloatLineEdit.FloatValidator(bottom=min_range, top=max_range)
        self._validator = QtGui.QDoubleValidator(bottom=min_range, top=max_range)
        self._validator.setLocale(self.locale())  # handle correct floating point separator
        self._validator.setNotation(QtGui.QDoubleValidator.Notation.StandardNotation)
        self._widget.setValidator(self._validator)
        self._widget.textChanged.connect(self._validate)
        self.installEventFilter(self)
        # self.setText("0")
        self.setValue(value)
        self._data = data
        if chars > 0:
            self._chars = chars
            self._update_width(chars)
        else:
            self.chars = 0

        if callback:
            self.valueChanged.connect(callback)

    @property
    def chars(self) -> int:
        return self._chars

    @chars.setter
    def chars(self, value: int):
        if value > 0 and value != self._chars:
            self._chars = value
            self._update_width(value)
        else:
            self._chars = 0
            self.setMaximumWidth(QSize.maxQSize().width())

    def _update_width(self, chars):
        w = get_text_width(str("m" * chars))
        self.setMaximumWidth(w)

    def isReadOnly(self) -> bool:
        return self._widget.isReadOnly()

    def setReadOnly(self, value: bool):
        self._widget.setReadOnly(value)

    def eventFilter(self, widget, event):
        t = event.type()
        if t == QtCore.QEvent.Type.Wheel:
            # handle wheel up/down change
            if self.isReadOnly() or not self.isEnabled():
                return True  # cannot change the value if readonly or if the widget is not enabled
            v = self.value()
            if v is not None:
                eh = gremlin.event_handler.EventListener()
                is_shifted = eh.get_shifted_state()
                factor = 0.1 if is_shifted else 1.0
                if event.angleDelta().y() > 0:
                    # up
                    v += self._step * factor
                else:
                    # down
                    v -= self._step * factor
                v = gremlin.util.clamp(v, self._min_range, self._max_range)
                self.setValue(v)

            return True  # filter the wheel event
        elif t == QtCore.QEvent.Type.FocusAboutToChange:
            if not self.hasAcceptableInput():
                return True  # skip the event
        elif t == QtCore.QEvent.Type.FocusOut:
            if not self.hasAcceptableInput():
                return True  # skip the event
            # format the input to the correct decimals
            self.setValue(self.value())
        elif t == QtCore.QEvent.Type.MouseButtonDblClick:
            self.doubleClick.emit()
        return False

    def _update_value(self, value):
        if not Shiboken.isValid(self):
            return
        if value is None:
            return
        other = self._value
        if other is None or other != value:
            s_value = f"{float(value):0.{self._decimals}f}"
            self._value = value
            if s_value != self._widget.text():
                with QtCore.QSignalBlocker(self):
                    self._widget.setText(s_value)

            self.valueChanged.emit(value)

    @QtCore.Slot()
    def _validate(self):
        """called whenever the text changes"""
        if self._widget.hasAcceptableInput():
            value = self.value()
            self._update_value(value)

    def setValue(self, value: float):
        """sets the value"""
        self._update_value(value)

    def value(self) -> float:
        """current value, None if not a valid input"""
        if self._widget.hasAcceptableInput():
            return float(self._widget.text())
        try:
            text = self._widget.text()
            if text:
                v = float(text)
                return v
        except Exception:
            pass
        return None

    def isValid(self):
        """true if the input in the box is currently valid"""
        return self._widget.hasAcceptableInput()

    def step(self):
        """mouse wheel step value"""
        return self._step

    def setStep(self, step):
        self._step = step

    def setSingleStep(self, step):
        self._step = step

    def decimals(self):
        return self._decimals

    def setDecimals(self, decimals):
        decimals = max(decimals, 0)
        if self._decimals != decimals:
            self._decimals = decimals
            v = self.value()
            if v is not None:
                # correct to the new number of decimals
                self.setValue(v)

    def setRange(self, bottom, top):
        if top < bottom:
            bottom, top = top, bottom
        self._min_range = bottom
        self._max_range = top
        self._validator.setBottom(bottom)
        self._validator.setTop(top)
        self._update_value(self.value())

    def setMaximum(self, top):
        self._max_range = top
        self._validator.setTop(top)
        self._update_value(self.value())

    def setMinimum(self, bottom):
        self._min_range = bottom
        self._validator.setBottom(bottom)
        self._update_value(self.value())

    def minimum(self):
        return self._min_range

    def maximum(self):
        return self._max_range


# alias
QDataFloatLineEditEx = QFloatLineEditEx


class IntValidator(QtGui.QValidator):
    def __init__(self, min_range=None, max_range=None, parent=None):
        super().__init__(parent)
        self._min_range = min_range
        self._max_range = max_range

    def setBottom(self, value: int):
        self._min_range = value

    def setTop(self, value: int):
        self._max_range = value

    def validate(self, input_str, pos):
        # Implement your custom validation logic here
        # Return a tuple: (state, validated_string, cursor_position)
        # States: QValidator.Invalid, QValidator.Intermediate, QValidator.Acceptable

        if not input_str:
            return (QtGui.QValidator.Intermediate, input_str, pos)

        # invalid characters?
        if not gremlin.util.valid_integer_string(input_str):
            return (QtGui.QValidator.Invalid, input_str, pos)

        # convert

        try:
            _value = int(input_str)
        except Exception:
            return (QtGui.QValidator.Invalid, input_str, pos)

        return (QtGui.QValidator.Acceptable, input_str, pos)


class QIntLineEdit(QtWidgets.QLineEdit):
    """integer input validator with optional range limits for input axis

    this line edit behaves like a spin box so it's interchangeable

    """

    valueChanged = QtCore.Signal(int)  # fires when the value changes
    doubleClick = QtCore.Signal()  # fires when the input is double clicked
    invalid = QtCore.Signal()  # fires when there is an invalid value entered

    def __init__(
        self,
        data=None,
        min_range=None,
        max_range=None,
        step=1,
        value=0,
        chars=8,
        callback=None,
        callback_ex=None,
        tooltip=None,
        parent=None,
    ):
        super().__init__(parent)
        if min_range is not None and max_range is not None and min_range > max_range:
            max_range, min_range = min_range, max_range
        self._min_range = min_range
        self._max_range = max_range
        self._step = step

        self._supressed_stack = 0  # true if events are suppressed

        # self._validator = QtGui.QIntValidator(min_range, max_range)

        self._validator = IntValidator(min_range, max_range)
        self._validator.setLocale(self.locale())  # handle correct floating point separator
        # self.textChanged.connect(self._validate)
        self.setValidator(self._validator)
        self.installEventFilter(self)
        self.setValue(value)
        self._data = data
        if chars > 0:
            self._chars = chars
            self._update_width(chars)
        else:
            self.chars = 0

        if tooltip:
            self.setToolTip(tooltip)

        self._callback = callback
        # determine number of parameters

        self.valueChanged.connect(self._handle_changed)

        self._callback_ex = callback_ex

    @QtCore.Slot(int)
    def _handle_changed(self, value: int):
        if self._callback:
            self._callback(value)
        if self._callback_ex:
            self._callback_ex(self, value)

    def pushSuppressed(self):
        self._supressed_stack += 1

    def popSuppressed(self, reset: bool = False):
        if self._supressed_stack > 0:
            self._supressed_stack -= 1
        if reset:
            self._supressed_stack = 0

    def setSuppressed(self, value: bool):
        if value:
            self.pushSuppressed()
        else:
            self.popSuppressed()

    @property
    def isSuppressed(self) -> bool:
        return self._supressed_stack > 0

    def unhook(self):
        """called on widget delete"""
        self._supressed_stack = 1

    @property
    def chars(self) -> int:
        return self._chars

    @chars.setter
    def chars(self, value: int):
        if value > 0 and value != self._chars:
            self._chars = value
            self._update_width(value)
        else:
            self._chars = 0
            self.setMaximumWidth(QSize.maxQSize().width())

    def _update_width(self, chars):
        w = get_text_width(str("m" * chars))
        self.setMaximumWidth(w)

    @property
    def data(self):
        return self._data

    @data.setter
    def data(self, value):
        self._data = value

    def eventFilter(self, widget, event):
        if self.isSuppressed:
            return True
        t = event.type()
        if t == QtCore.QEvent.Type.Wheel:
            # handle wheel up/down change
            if self.isReadOnly() or not self.isEnabled():
                return True  # cannot change the value if readonly or if the widget is not enabled
            v = self.value()
            if v is not None:
                eh = gremlin.event_handler.EventListener()
                is_shifted = eh.get_shifted_state()
                factor = 2 if is_shifted else 1
                if event.angleDelta().y() > 0:
                    # up
                    v += self._step * factor
                else:
                    # down
                    v -= self._step * factor
                v = gremlin.util.clamp(v, self._min_range, self._max_range)
                self.setValue(v)

            return True  # filter the wheel event
        elif t == QtCore.QEvent.Type.FocusAboutToChange:
            # check the range
            value = self.value()
            if value is not None:
                if self._min_range is not None and value < self._min_range:
                    self.setValue(self._min_range)
                if self._max_range is not None and value > self._max_range:
                    self.setValue(self._max_range)

        elif t == QtCore.QEvent.Type.FocusOut:
            if not self.hasAcceptableInput():
                return True  # skip the event
            # format the input to the correct decimals
            self.setValue(self.value())
        elif t == QtCore.QEvent.Type.MouseButtonDblClick and not self.isSuppressed:
            self.doubleClick.emit()
        return False

    def _update_value(self, value: int, emit=True):
        if not Shiboken.isValid(self):
            return
        other = self.value()
        v1 = int(value)
        if value is None and other is None:
            return
        s_value = str(v1)
        if s_value != self.text():
            with QtCore.QSignalBlocker(self):
                self.setText(s_value)
        if emit and not self.isSuppressed and other is not None and other != value:
            self.valueChanged.emit(v1)

    @QtCore.Slot()
    def _validate(self):
        """called whenever the text changes"""
        if self.hasAcceptableInput():
            value = self.value()
            if not self.isSuppressed:
                self.valueChanged.emit(value)
        else:
            if not self.isSuppressed:
                self.invalid.emit()

    def setValue(self, value: int, emit=True):
        """sets the value"""
        v1 = int(value)
        self._update_value(v1, emit)
        if emit and not self.isSuppressed:
            self.valueChanged.emit(v1)

    def value(self) -> int:
        """current value, None if not a valid input"""
        if self.hasAcceptableInput():
            return int(self.text())
        try:
            text = self.text()
            if text:
                value = int(self.text())
                return value
        except Exception:
            pass
        return None

    def isValid(self):
        """true if the input in the box is currently valid"""
        return self.hasAcceptableInput()

    def step(self):
        """mouse wheel step value"""
        return self._step

    def setStep(self, step):
        self._step = step

    def setSingleStep(self, step: int):
        self._step = step

    def setRange(self, bottom, top):
        if bottom is not None and top is not None and top < bottom:
            bottom, top = top, bottom
        self._min_range = bottom
        self._max_range = top
        self._validator.setBottom(bottom)
        self._validator.setTop(top)
        value = int(self.text())
        v1 = int(gremlin.util.clamp(value, bottom, top))
        if v1 != value:
            self._update_value(value)

    def setMaximum(self, top):
        self._max_range = top
        self._validator.setTop(top)
        self._update_value(self.value())

    def setMinimum(self, bottom):
        self._min_range = bottom
        self._validator.setBottom(bottom)
        self._update_value(self.value())

    def minimum(self):
        return self._min_range

    def maximum(self):
        return self._max_range


# alias
QDataIntLineEdit = QIntLineEdit


class DynamicDoubleSpinBox(QFloatLineEdit):
    @property
    def decimal_point(self):
        return self.locale().decimalPoint


class DynamicDoubleSpinBox_legacy(QtWidgets.QDoubleSpinBox):
    """Implements a double spin box which dynamically overwrites entries."""

    valid_chars = [str(v) for v in [0, 1, 2, 3, 4, 5, 6, 7, 8, 9]] + ["-"]
    decimal_point = "."

    def __init__(self, parent=None, data=None):
        """Create a new instance with the specified parent.

        :param parent the parent of this widget
        """
        super().__init__(parent)
        DynamicDoubleSpinBox.decimal_point = self.locale().decimalPoint()
        if DynamicDoubleSpinBox.decimal_point not in DynamicDoubleSpinBox.valid_chars:
            DynamicDoubleSpinBox.valid_chars.append(DynamicDoubleSpinBox.decimal_point)

        self._data = data

    @property
    def data(self):
        return self._data

    @data.setter
    def data(self, value):
        self._data = value

    def validate(self, text, pos):
        """Validates the provided string.

        This takes the pre-validation string and formats it as a float of fixed
        length before submitting it for validation.

        :param text the input to be validated
        :param pos the position in the string
        """
        try:
            # Discard invalid characters
            if 0 <= pos - 1 < len(text) and text[pos - 1] not in DynamicDoubleSpinBox.valid_chars:
                text = text[: pos - 1] + text[pos:]
                pos -= 1

            # Replace empty parts with the value 0
            point = self.locale().decimalPoint()
            if point in text:
                parts = text.split(point)
                for part in parts:
                    if len(part) == 0:
                        part = "0"
                value_string = f"{parts[0]}.{parts[1]}"
            else:
                value_string = text

            # Convert number to a string representation we can convert to
            # a float so we can truncate the decimal places as required

            format_string = f"{{:.{self.decimals():d}f}}"

            try:
                value_string = format_string.format(float(value_string))
            except Exception:
                return False

            # Use decimal place separator dictated by the locale settings
            text = value_string.replace(".", DynamicDoubleSpinBox.decimal_point)

            return super().validate(text, pos)
        except ValueError, IndexError:
            return super().validate(text, pos)


class AbstractInputSelector(QWidget):
    include_hat_buttons = False
    input_changed = QtCore.Signal()  # fires when the input changes

    def __init__(
        self,
        activate_callback=None,
        selected_callback=None,
        valid_types=None,
        parent=None,
    ):
        if valid_types is None:
            valid_types = [InputType.JoystickAxis, InputType.JoystickButton, InputType.JoystickHat]
        super().__init__(parent)

        self.main_layout = QtWidgets.QVBoxLayout(self)
        self.grid_layout = QtWidgets.QGridLayout()
        self.main_layout.addLayout(self.grid_layout)

        self.grid_layout.addWidget(QWidget(), 0, 2)
        self.grid_layout.setColumnStretch(2, 2)

        self._callback = activate_callback
        self._selected_callback = selected_callback
        self.valid_types = valid_types
        self.device_list = []

        self.device_dropdown = None
        self.input_item_dropdowns = []
        self._device_id_registry = []
        self._input_type_registry = []

        self._initialize()
        self._create_device_dropdown()
        self._create_input_dropdown()

    def get_selection(self):
        device_id = None
        input_id = None
        input_type = None

        if not self.input_item_dropdowns:
            return None

        device_index = self.device_dropdown.currentIndex()
        if device_index != -1:
            device_id = self._device_id_registry[device_index]
            input_index = self.input_item_dropdowns[device_index].currentIndex()

            if input_index >= 0:
                input_type, input_id = self.input_item_dropdowns[device_index].itemData(input_index)

        return {"device_id": device_id, "input_id": input_id, "input_type": input_type}

    def set_selection(self, input_type, device_id, input_id, emit=False):
        device = None
        if isinstance(device_id, int):
            # vjoy device provided as the device number
            device = gremlin.joystick_handling.getDeviceFromVjoyId(device_id)
        elif device_id is not None:
            device = gremlin.joystick_handling.getDevice(device_id)

        if not device:
            with QtCore.QSignalBlocker(self.device_dropdown):
                self.device_dropdown.setCurrentIndex(-1)
            for dropdown in self.input_item_dropdowns:
                dropdown.setVisible(False)
            return
        device_guid = device.device_guid

        # Get the index of the combo box associated with this device
        dev_id = self.device_dropdown.findData(device_guid)
        if dev_id == -1:
            with QtCore.QSignalBlocker(self.device_dropdown):
                self.device_dropdown.setCurrentIndex(-1)
            for dropdown in self.input_item_dropdowns:
                dropdown.setVisible(False)
            syslog.error(f"INPUT SELECTOR: device not found in dropdown: derived id: [{device_guid}] input id: [{device_id}]")
            return

        # input_name = gremlin.common.input_to_ui_string(input_type, input_id)
        # entry_id = self.input_item_dropdowns[dev_id].findText(input_name)
        entry_id = -1
        # for some reason, findData doesn't work so we iterate manually
        item_count = self.input_item_dropdowns[dev_id].count()
        # print (f"looking for: {input_type} {input_id}   count of items: {item_count}")
        for index in range(item_count):
            match_input_type, match_input_id = self.input_item_dropdowns[dev_id].itemData(index)
            # print (f"match: type {match_input_type} id {match_input_id} ")
            if match_input_type == input_type and match_input_id == input_id:
                entry_id = index
                # print ("found!")
                break

        # Select and display correct combo boxes and entries within
        with QtCore.QSignalBlocker(self.device_dropdown):
            index = self.device_dropdown.findData(device_guid)
            if index != -1:
                self.device_dropdown.setCurrentIndex(index)
            else:
                syslog.error(f"INPUT SELECTOR: device not found in dropdown: derived id: [{device_guid}] input id: [{device_id}]")

            for entry in self.input_item_dropdowns:
                with QtCore.QSignalBlocker(entry):
                    entry.setVisible(False)

            entry = self.input_item_dropdowns[dev_id]
            with QtCore.QSignalBlocker(entry):
                entry.setVisible(True)
                entry.setCurrentIndex(entry_id)

        if emit:
            self.input_changed.emit()

    def _update_device(self, index):

        for entry in self.input_item_dropdowns:
            with QtCore.QSignalBlocker(entry):
                entry.setVisible(False)

        if index < 0 or index >= len(self.input_item_dropdowns):
            return

        # Show correct dropdown
        entry = self.input_item_dropdowns[index]
        with QtCore.QSignalBlocker(entry):
            entry.setVisible(True)
            entry.setCurrentIndex(0)
        self._execute_callback()
        self._execute_selected_callback()

    def _initialize(self):
        raise gremlin.error.MissingImplementationError("Missing implementation of AbstractInputSelector._initialize")

    def _format_device_name(self, device):
        raise gremlin.error.MissingImplementationError("Missing implementation of AbstractInputSelector._format_device_name")

    def _device_identifier(self, device):
        raise gremlin.error.MissingImplementationError("Missing implementation of AbstractInputSelector._device_identifier")

    def _create_device_dropdown(self):
        self.device_dropdown = QDataComboBox(self)
        for device in self.device_list:
            self.device_dropdown.addItem(self._format_device_name(device), device.device_guid)  # name, data = device_guid
            self._device_id_registry.append(self._device_identifier(device))
        self.grid_layout.addWidget(QtWidgets.QLabel("Device:"), 0, 0)
        self.grid_layout.addWidget(self.device_dropdown, 0, 1)
        # self.device_dropdown.activated.connect(self._update_device)
        self.device_dropdown.currentIndexChanged.connect(self._update_device)

    def _create_input_dropdown(self):

        try:
            count_map = {
                InputType.JoystickAxis: lambda x: x.axis_count,
                InputType.JoystickButton: lambda x: x.button_count,
                InputType.JoystickHat: lambda x: x.hat_count,
            }

            self.input_item_dropdowns = []
            self._input_type_registry = []

            # Create input item selections for the devices. Each selection
            # will be invisible unless it is selected as the active device
            for device in self.device_list:
                selection_widget = QDataComboBox(self)
                # limit drop down size
                selection_widget.setMaxVisibleItems(20)
                selection_widget.setStyleSheet("QComboBox { combobox-popup: 0; }")
                self._input_type_registry.append([])
                self.selection_widget = selection_widget
                selection_widget.currentIndexChanged.connect(self._input_changed)

                # Add items based on the input type
                _max_col = 32

                with QtCore.QSignalBlocker(selection_widget):
                    for input_type in self.valid_types:
                        if input_type == InputType.JoystickButton and (
                            self.include_hat_buttons or device.device_type == gremlin.types.DeviceType.Loopback
                        ):
                            button_ids = device.get_mappable_button_ids() if self.include_hat_buttons else device.get_button_input_ids()
                            for input_id in button_ids:
                                selection_widget.addItem(device.get_button_name(input_id), (input_type, input_id))
                                self._input_type_registry[-1].append(input_type)
                            continue
                        for i in range(count_map[input_type](device)):
                            if input_type == InputType.JoystickAxis:
                                # translate 0 based to actual axis index
                                input_id = device.axis_sequence_to_input_id(i)
                                s_ui = device.get_axis_name(input_id)
                            elif input_type == InputType.JoystickButton and device_profiles.model(device):
                                input_id = i + 1
                                s_ui = device.get_button_name(input_id)
                            else:
                                input_id = i + 1
                                s_ui = gremlin.common.input_to_ui_string(input_type, input_id)
                            selection_widget.addItem(s_ui, (input_type, input_id))

                            self._input_type_registry[-1].append(input_type)

                # Add the selection and hide it
                selection_widget.setVisible(False)
                selection_widget.activated.connect(self._execute_callback)
                self.grid_layout.addWidget(QtWidgets.QLabel("Input:"), 1, 0)
                self.grid_layout.addWidget(selection_widget, 1, 1)

                self.input_item_dropdowns.append(selection_widget)

                selection_widget.currentIndexChanged.connect(self._execute_callback)

            # Show the first entry by default
            if len(self.input_item_dropdowns) > 0:
                self.input_item_dropdowns[0].setVisible(True)

        except Exception as e:
            syslog.error("InputSelector: Failed to create input dropdown")
            syslog.error(f"Device list: count: [{len(self.device_list)}]")
            for index, device in enumerate(self.device_list):
                syslog.error(f"Device {index}: {device!s}")

            syslog.error(f"Error: {e}")
            syslog.error(traceback.format_exc())

    @QtCore.Slot()
    def _input_changed(self):
        """called when the input changes"""
        self._execute_selected_callback()

    def _execute_callback(self):
        data = self.get_selection()
        if data and self._callback:
            self._callback(data)

    def _execute_selected_callback(self):
        data = self.get_selection()
        if data:
            if self._selected_callback:
                self._selected_callback(data)
            self.input_changed.emit()

    def sync(self):
        """forces the change cb to be called to update dependents based on values"""
        self._execute_callback()


class JoystickSelector(AbstractInputSelector):
    """Widget allowing the selection of input items on a physical joystick."""

    include_hat_buttons = True

    def __init__(
        self,
        callback=None,
        valid_types=None,
        parent=None,
    ):
        """Creates a new JoystickSelector instance.

        :param change_cb function to call when changes occur
        :param valid_types valid input types for selection
        :param parent the parent of this widget
        """
        if valid_types is None:
            valid_types = [InputType.JoystickAxis, InputType.JoystickButton, InputType.JoystickHat]
        super().__init__(selected_callback=callback, valid_types=valid_types, parent=parent)

    def _initialize(self):
        potential_devices = sorted(
            gremlin.joystick_handling.filtered_input_devices(self.valid_types),
            key=lambda x: (x.name, x.device_guid),
        )
        for dev in potential_devices:
            if dev.disabled:
                continue
            input_counts = {
                InputType.JoystickAxis: dev.axis_count,
                InputType.JoystickButton: len(dev.get_mappable_button_ids()),
                InputType.JoystickHat: dev.hat_count,
            }

            has_inputs = False
            for valid_type in self.valid_types:
                if input_counts.get(valid_type, 0) > 0:
                    has_inputs = True

            if has_inputs:
                self.device_list.append(dev)

    def _format_device_name(self, device):
        return device_profiles.device_label(device)

    def _device_identifier(self, device):
        return device.device_guid


class VJoySelector(AbstractInputSelector):
    """Virtual output selector preserving numeric IDs for legacy vJoy callers."""

    def __init__(self, change_cb, valid_types, invalid_ids: list | None = None, parent=None, show_connected_only=True, *, include_disconnected=False):
        """Creates a widget to select a virtual joystick output.

        :param change_cb callback to execute when the widget changes
        :param valid_types the input type to present in the selection
        :param invalid_ids list of vid values of vjoy devices to not consider
        :param parent of this widget
        :param show_connected_only: if True, connected virtual outputs are shown.
            If False, only vJoy devices configured as input are shown.
        :param include_disconnected: include defined devices when listing all virtual outputs.
        """

        assert invalid_ids is None or isinstance(invalid_ids, list), "invalid_ids must be a list or None"
        self.invalid_ids = invalid_ids
        self.show_connected_only = show_connected_only
        self.include_disconnected = include_disconnected
        super().__init__(selected_callback=change_cb, valid_types=valid_types, parent=parent)

    def _initialize(self):
        if self.show_connected_only:
            potential_devices = sorted(
                gremlin.joystick_handling.virtual_output_devices(connected_only=not self.include_disconnected),
                key=lambda x: (x.name, str(x.device_guid)),
            )
        else:
            profile = gremlin.shared_state.current_profile
            configured_input_vids = set()
            if profile is not None and hasattr(profile, "settings"):
                configured_input_vids = set(profile.settings.getVirtualAsInputList())
            potential_devices = [
                dev
                for dev in sorted(
                    gremlin.joystick_handling.vjoy_devices(connected_only=False, resolve_failover=False),
                    key=lambda x: x.vjoy_id,
                )
                if dev.vjoy_id in configured_input_vids
            ]

        for dev in potential_devices:
            if dev.disabled:
                continue
            input_counts = {
                InputType.JoystickAxis: dev.axis_count,
                InputType.JoystickButton: dev.button_count,
                InputType.JoystickHat: dev.hat_count,
            }

            has_inputs = False
            for valid_type in self.valid_types:
                if input_counts.get(valid_type, 0) > 0:
                    has_inputs = True

            excluded = self.invalid_ids and dev.device_type == gremlin.types.DeviceType.VJoy and dev.vjoy_id in self.invalid_ids
            if self.invalid_ids is not None and dev.device_type == gremlin.types.DeviceType.Maestro:
                profile = gremlin.shared_state.current_profile
                if profile is not None:
                    excluded = profile.settings.getVirtualAsInput(dev.virtual_id, dev.device_type)
            if not excluded and has_inputs:
                self.device_list.append(dev)

    def _format_device_name(self, device):
        if self.include_disconnected and not device.connected:
            return f"{device.name} (disconnected)"
        return device.name

    def _device_identifier(self, device):
        return gremlin.joystick_handling.virtual_device_key(device)


class VirtualDeviceSelector(AbstractInputSelector):
    """Select any registered virtual joystick output by its stable GUID."""

    def __init__(self, change_cb, valid_types, parent=None):
        super().__init__(selected_callback=change_cb, valid_types=valid_types, parent=parent)

    def _initialize(self):
        devices = gremlin.joystick_handling.virtual_output_devices(connected_only=False)
        for device in sorted(devices, key=lambda dev: (dev.name, str(dev.device_guid))):
            if device.disabled:
                continue
            counts = {
                InputType.JoystickAxis: device.axis_count,
                InputType.JoystickButton: device.button_count,
                InputType.JoystickHat: device.hat_count,
            }
            if any(counts.get(kind, 0) > 0 for kind in self.valid_types):
                self.device_list.append(device)

    def _format_device_name(self, device):
        return device.name if device.connected else f"{device.name} (disconnected)"

    def _device_identifier(self, device):
        return device.device_guid

    def set_selection(self, input_type, device_id, input_id, emit=False):
        device = gremlin.joystick_handling.getDeviceFromVjoyId(device_id) if isinstance(device_id, int) else gremlin.joystick_handling.getDevice(device_id)
        if device is None or self.device_dropdown.findData(device.device_guid) == -1:
            with QtCore.QSignalBlocker(self.device_dropdown):
                self.device_dropdown.setCurrentIndex(-1)
            for dropdown in self.input_item_dropdowns:
                dropdown.setVisible(False)
            return
        super().set_selection(input_type, device.device_guid, input_id, emit)


class ModeStyle(anytree.AbstractStyle):
    """style for anytree mode rendering"""

    def __init__(self):
        super().__init__("\u2502 ", "\u251c\u2500 ", "\u2514\u2500 ")


def get_mode_list(profile):
    """gets a pairs (display_name, mode)"""

    profile = gremlin.shared_state.current_profile
    return profile.get_mode_display_list()


class ModeSelectorWidget(QWidget):
    """displays a mode selector drop down for the current profile modes"""

    modeChanged = QtCore.Signal(str)  # occurs whena mode is selected

    def __init__(self, text="Mode:", parent=None):
        super().__init__(parent)

        self._selector_widget = QDataComboBox()
        self._selector_widget.currentIndexChanged.connect(self._handle_mode_changed)
        if not text:
            text = "Mode:"

        widgets = [self._selector_widget]
        widget = getHContainer(widgets, text, widget_only=True)

        main_layout = QtWidgets.QVBoxLayout(self)
        main_layout.addWidget(widget)

        self._refresh_modes()

    def _handle_mode_changed(self):
        mode = self._selector_widget.currentData()
        self.modeChanged.emit(mode)

    def setMode(self, mode: str) -> bool:
        """selects a mode, mode must exist, true if selected"""
        index = self._selector_widget.findData(mode)
        if index != -1:
            self._selector_widget.setCurrentIndex(index)
            return True
        return False

    def mode(self) -> str:
        """gets the selected mode"""
        return self._selector_widget.currentData()

    def refresh(self, mode_to_select: str | None = None):
        """refresh"""
        gremlin.util.InvokeUiMethod(self._refresh_modes, mode_to_select)

    def _refresh_modes(self, mode_to_select: str | None = None):

        profile = gremlin.shared_state.current_profile

        with QtCore.QSignalBlocker(self._selector_widget):
            # modes = gremlin.shared_state.current_profile.get_modes()
            while self._selector_widget.count() > 0:
                self._selector_widget.removeItem(0)

            mode_list_pairs = get_mode_list(profile)
            self.mode_list = [x[1] for x in mode_list_pairs]

            # Add properly arranged mode names to the drop down list
            index = 0
            select_index = None

            master_mode = gremlin.shared_state.master_mode
            for display_name, mode_name in mode_list_pairs:
                if mode_name == master_mode:
                    continue
                self._selector_widget.addItem(display_name, mode_name)
                # self.mode_list.append(mode_name)
                if mode_to_select and select_index is None and mode_to_select == mode_name:
                    select_index = index
                index += 1

            if select_index is None:
                # select the default mode
                default_mode = gremlin.shared_state.current_profile.get_default_mode()
                index = self._selector_widget.findData(default_mode)
                if index != -1:
                    self._selector_widget.setCurrentIndex(index)


class ModeWidget(QWidget):
    """Displays the ui for mode selection and management of a device."""

    # Signal emitted when the mode changes
    edit_mode_changed = QtCore.Signal(str)  # when the edit mode changes

    def __init__(
        self,
        label="Profile Edit Mode",
        tooltip="Selects the active profile mode being edited",
        parent=None,
        *,
        auto_size=True,
    ):
        """Creates a new instance.

        :param parent the parent widget
        """

        QWidget.__init__(self, parent)

        self.mode_list = []

        self.profile = None
        self._label = label
        self._tooltip = tooltip
        self._auto_size = auto_size
        self.main_layout = QtWidgets.QHBoxLayout(self)
        self._create_widget()

        el = gremlin.event_handler.EventListener()
        el.mode_list_update.connect(self._mode_list_update)
        el.profile_modes_changed.connect(self._mode_list_update)

    def setRuntimeDisabled(self, value):
        """enables or disables profile runtime behavior"""

        el = gremlin.event_handler.EventListener()
        try:
            if value:
                # hook the profile start/stop to enable/disable at runtime
                el.profile_start.connect(self._profile_start_cb)
                el.profile_stop.connect(self._profile_stop_cb)
            else:
                el.profile_start.disconnect(self._profile_start_cb)
                el.profile_stop.disconnect(self._profile_stop_cb)
        except Exception:
            pass

    @QtCore.Slot()
    def _profile_start_cb(self):
        self.setEnabled(False)

    @QtCore.Slot()
    def _profile_stop_cb(self):
        self.setEnabled(True)

    def _mode_list_update(self):
        gremlin.util.InvokeUiMethod(self._mode_list_update_ui)  # ensure on UI thread

    def _mode_list_update_ui(self):
        """occurs when mode list may have changed"""
        profile = gremlin.shared_state.current_profile
        mode = gremlin.shared_state.current_mode
        self.populate_selector(profile, mode)
        self.select_mode(mode)

    def select_mode(self, mode: str):
        """selects the mode without firing a change event - ignored if the mode doesn't exist"""
        # syslog = logging.getLogger("system")
        verbose = gremlin.config.Configuration().verbose_mode_ui_level(1)
        if verbose:
            syslog.info(f"Mode: set edit selector mode to [{mode}]")
        index = self.edit_mode_selector.findData(mode)
        if index >= 0:
            if verbose:
                syslog.info("Mode: mode exists")
            with QtCore.QSignalBlocker(self.edit_mode_selector):
                self.edit_mode_selector.setCurrentIndex(index)
        else:
            # not found, update the selector
            if verbose:
                syslog.info("Mode: mode does not exist, repopulating")
            self.populate_selector(gremlin.shared_state.current_profile, mode)

    def populate_selector(self, profile, mode_to_select: str | None = None, emit: bool = False):
        """Adds entries for every mode present in the profile.

        :param profile_data the device for which the mode selection is generated
        :param current_mode the currently active mode
        """
        # Rebuilding the entries must not request intermediate mode changes.
        with QtCore.QSignalBlocker(self.edit_mode_selector):
            self.profile = profile
            hide_default_mode = gremlin.config.Configuration().hide_default_mode

            while self.edit_mode_selector.count() > 0:
                self.edit_mode_selector.removeItem(0)

            mode_list_pairs = get_mode_list(profile)
            self.mode_list = []

            master_mode = gremlin.shared_state.master_mode
            for display_name, mode_name in mode_list_pairs:
                if mode_name == master_mode:
                    continue
                if mode_name == "Default" and hide_default_mode:
                    continue
                self.edit_mode_selector.addItem(display_name, mode_name)
                self.mode_list.append(mode_name)

            if self._auto_size:
                self.edit_mode_selector.autoSize()

            # Preserve the requested mode across UI refreshes, then fall back
            # to a saved/default mode only if it is absent from the dropdown.
            last_edit_mode = gremlin.config.Configuration().get_profile_last_edit_mode()
            for mode in (mode_to_select, last_edit_mode, profile.get_default_mode()):
                select_index = self.edit_mode_selector.findData(mode) if mode else -1
                if select_index >= 0:
                    self.edit_mode_selector.setCurrentIndex(select_index)
                    break
            if not self._auto_size:
                self.edit_mode_selector.setToolTip(self.edit_mode_selector.currentText() or self._tooltip)

        if emit:
            self._edit_mode_changed_cb(self.edit_mode_selector.currentIndex())

    @QtCore.Slot(int)
    def _edit_mode_changed_cb(self, idx):
        """Callback function executed when the mode selection changes.

        :param idx id of the now selected entry
        """
        if idx < 0:
            return
        new_mode = self.edit_mode_selector.currentData()
        if not new_mode:
            return
        syslog.info(f"Mode: edit selector request change to [{new_mode}]")
        self.edit_mode_changed.emit(new_mode)

    def _create_widget(self):
        """Creates the mode selection and management dialog."""
        # Size policies used
        from gremlin.util import load_icon

        min_min_sp = QtWidgets.QSizePolicy(QtWidgets.QSizePolicy.Minimum, QtWidgets.QSizePolicy.Minimum)
        # exp_min_sp = QtWidgets.QSizePolicy(QtWidgets.QSizePolicy.MinimumExpanding, QtWidgets.QSizePolicy.Minimum)

        self.profile_options_button_widget = QIconPushButton(
            icon=Icons.gearIcon(),
            tooltip="Profile Options",
            callback=self._handle_profile_options_cb,
            height=24,
            width=24,
            icon_size=18,
        )

        # Create mode selector and related widgets
        self.edit_label = QtWidgets.QLabel(self._label)
        self.edit_label.setSizePolicy(min_min_sp)
        self.edit_mode_selector = QDataComboBox(tooltip=self._tooltip, callback_index=self._edit_mode_changed_cb)
        self.edit_mode_selector.setMaximumHeight(24)
        self.edit_mode_selector.setMinimumContentsLength(20)

        # add the mode change button
        # is_dark = gremlin.shared_state.is_dark_theme
        manage_modes_icon = load_icon("mdi6.file-tree-outline")  # ("dark_manage_modes.svg") if is_dark else load_icon("manage_modes.svg")

        self.mode_change = QIconPushButton(
            icon=manage_modes_icon,
            tooltip="Manage Profile Modes",
            callback=self._manage_modes_cb,
            height=24,
            width=24,
            icon_size=18,
        )

        # Add widgets to the layout
        # self.main_layout.addStretch(10)

        self.main_layout.addWidget(self.edit_label)
        self.main_layout.addWidget(self.edit_mode_selector)
        self.main_layout.addWidget(self.mode_change)
        self.main_layout.addWidget(self.profile_options_button_widget)

    def _manage_modes_cb(self):
        """calls up the mode change dialog"""

        if not self.profile.profile_file or not os.path.isfile(self.profile.profile_file):
            MessageBox(prompt="Please save the profile before configuring modes.")
            return

        import gremlin.shared_state

        ui = gremlin.shared_state.ui
        ui.manage_modes()

    def _handle_profile_options_cb(self, widget):
        import gremlin.ui.dialogs

        if not self.profile.profile_file or not os.path.isfile(self.profile.profile_file):
            MessageBox(prompt="Please save the profile before setting options.")
            return

        dialog = gremlin.ui.dialogs.ProfileOptionsUi()
        dialog.exec()

    def currentIndex(self) -> int:
        """current selector index"""
        return self.edit_mode_selector.currentIndex()

    def currentMode(self):
        """gets the current mode object"""
        return self.edit_mode_selector.currentData()

    def currentModeName(self) -> str:
        """gets the current mode name"""
        return self.edit_mode_selector.currentText()

    def setCurrentIndex(self, index):
        self.edit_mode_selector.setCurrentIndex(index)

    def setCurrentMode(self, current_mode):
        index = self.edit_mode_selector.findData(current_mode)
        if index != -1:
            with QtCore.QSignalBlocker(self):
                self.setCurrentIndex(index)
        else:
            syslog.error(f"SetModeError: mode '{current_mode}' is not defined")

    def setShowModeEdit(self, value):
        """determines if the mode edit button is visible or not"""
        self.mode_change.setVisible(value)

    def setShowProfileOptions(self, value):
        """determines if the profile option button is visible or not"""
        self.profile_options_button_widget.setVisible(value)

    def setLabelText(self, text):
        """changes the label text if needed"""
        self.edit_label.setText(text)


class QBoxFrame(QtWidgets.QFrame):
    """boxed frame widget"""

    def __init__(self, data=None, parent=None, selected=False, transparent=False):
        super().__init__(parent)
        self._transparent = transparent

        self.setFrameStyle(QtWidgets.QFrame.Plain | QtWidgets.QFrame.Box)
        self._update_css()

    def setTransparent(self, transparent: bool):
        self._transparent = transparent
        self._update_css()

    def _update_css(self):
        """internal style sheet update"""
        border_color = Color().borderColor()
        background_color = "none" if self._transparent else Color().backgroundColor()
        css = f"""
            QFrame {{
                border: 1px solid {border_color};
                background: {background_color};
            }}
            QLabel {{
                border: none;
            }}
            """
        self.setStyleSheet(css)

    @property
    def _identifier(self):
        return self._data

    @_identifier.setter
    def _identifier(self, value):
        self._data = value


class QBoxFrameLayout(QBoxFrame):
    def __init__(self, title=None, data=None, parent=None, selected=False, transparent=False):
        super().__init__(data, parent, selected, transparent)
        main_layout = QtWidgets.QVBoxLayout(self)

        self._layout = QtWidgets.QVBoxLayout()
        self._title_widget = QtWidgets.QLabel()

        main_layout.addWidget(self._title_widget)
        main_layout.addLayout(self._layout)
        main_layout.addStretch(1)

        if title:
            self._title_widget.setText(title)

    def setTitle(self, title):
        """sets the box title (optional)"""
        self._title_widget.setText(title)
        visible = bool(title)
        self._title_widget.setVisible(visible)

    def addWidget(self, widget):
        """adds a widget"""
        self._layout.addWidget(widget)

    def clearWidgets(self):
        """removes all widgets"""
        gremlin.util.clear_layout(self._layout)

    def removeWidget(self, widget):
        """removes a widget"""
        self._layout.removeWidget(widget)


class InputListenerWidget(QBoxFrame):
    """Widget overlaying the main gui while waiting for the user
    to press a key or a joystick button   - input listener"""

    item_selected = QtCore.Signal(object)  # called when the items are selected
    keyInput = QtCore.Signal(list)  # called when a keyboard input is made - the parameter will be a key if mouse/keyboard input
    closed = QtCore.Signal(bool)  # closed - passes the accepted flag

    def __init__(
        self,
        event_types=None,
        return_kb_event=False,
        multi_keys=False,
        filter_func=None,
        callback=None,
        virtual_only=False,
        any_button=False,
        parent=None,
        *,
        manual_selection=False,
        momentary_selection=False,
    ):
        """Creates a new instance.

        :param callback the function to pass the key pressed by the
            user to
        :param event_types the events to capture and return
        :param return_kb_event whether or not to return the kb event (True) or
            the key itself (False)
        :param multi_keys whether or not to return multiple key presses (True)
            or return after the first initial press (False)
        :param filter_func function applied to inputs which filters out more
            complex unwanted inputs
        :param callback : callback on selection
        :param parent the parent widget of this widget
        :param any_button whether or not to accept any button press as input
        :param manual_selection whether to offer a joystick device and input picker
        """

        if event_types is None:
            event_types = [InputType.JoystickAxis, InputType.JoystickButton, InputType.JoystickHat]
        super().__init__(parent)
        import gremlin.input_devices
        from gremlin.keyboard import key_from_name

        self._event_types = event_types
        self._return_kb_event = return_kb_event
        self._multi_keys = multi_keys
        self.filter_func = filter_func
        self._aborting = False
        self._closing = False
        self._picking_input = False
        self._momentary_selection = momentary_selection
        self._abort_timer = threading.Timer(1.0, self._abort_request)
        self._multi_key_storage = set()  # keys must be unique
        self._callback = callback
        self._accepted = False  # true if the input is accepted
        self._virtual_only = virtual_only  # only listen to virtual devices if set
        self.selection = None  # holds whatever was selecteed
        self._mouse_x = None  # mouse x coord for mouse move
        self._mouse_y = None  # mouse y coord for mouse move

        self._significant = gremlin.input_devices.JoystickInputSignificant()
        self._significant.reset()
        self._any_button = any_button
        self._listen_mouse = any_button or InputType.Mouse in event_types

        self._close_on_key = not any_button and not (InputType.Keyboard in event_types or InputType.KeyboardLatched in event_types)
        self._esc_key = key_from_name("esc")
        self._hooked = False

        # Create and configure the ui overlay
        self.main_layout = QtWidgets.QVBoxLayout(self)

        if self._multi_keys:
            self.main_layout.addWidget(QtWidgets.QLabel("<center>Multi-Key/Mouse Listen Mode</center>"))
            self.repeater_container_widget, self.repeater_container_layout = getHContainer()
            self.repeater_container_widget.setMinimumHeight(32)
            self.repeater_container_layout.addWidget(
                QtWidgets.QLabel(
                    "<i>waiting for input...</i>",
                    alignment=QtCore.Qt.AlignmentFlag.AlignHCenter,
                )
            )
            self.main_layout.addWidget(self.repeater_container_widget)

        self.key_widget = QKeyboardKeysWidget()  # holds the pressed keys
        self.main_layout.addWidget(getHContainer(["||", self.key_widget, "||"], widget_only=True))  # center

        label = QtWidgets.QLabel()
        self.main_layout.addWidget(label)

        if self._multi_keys:
            self.cancel_widget = Buttons.getCancelWidget(callback=self._cancel)
            self.ok_widget = Buttons.getOkWidget(callback=self._accept)
            widget = getHContainer([self.ok_widget, self.cancel_widget], widget_only=True, auto_size=True)
            self.main_layout.addWidget(widget, alignment=QtCore.Qt.AlignmentFlag.AlignHCenter)
            msg = """<center>Press Ok to accept, Cancel to quit.</center>"""
        else:
            msg = f"""<center>Please press the desired {self._valid_event_types_string()}.<br/><br/>Press ESC{"" if self._close_on_key else " and hold for one second"} to abort.</center>"""

        label.setText(msg)

        if manual_selection and not self._multi_keys:
            pick_button = QDataPushButton("Choose input…", tooltip="Select a joystick device and input from a list.")
            pick_button.clicked.connect(self._choose_joystick_input)
            self.main_layout.addWidget(pick_button, alignment=QtCore.Qt.AlignmentFlag.AlignHCenter)

        gremlin.shared_state.push_suspend_highlighting()
        gremlin.shared_state.push_suspend_ui_keyinput()  # prevent UI hotkeys from working

        self.setWindowModality(QtCore.Qt.ApplicationModal)
        self.setWindowFlags(QtCore.Qt.FramelessWindowHint | QtCore.Qt.WindowStaysOnTopHint)
        self.setFocusPolicy(QtCore.Qt.StrongFocus)
        self.setFrameStyle(QtWidgets.QFrame.Plain | QtWidgets.QFrame.Box)
        palette = QtGui.QPalette()
        palette.setColor(QtGui.QPalette.ColorRole.Window, QtGui.QColorConstants.DarkGray)
        self.setPalette(palette)

        # Start listening to user key presses
        el = gremlin.event_handler.EventListener()
        el.keyboard_event.connect(self._kb_event_cb)
        # if InputType.JoystickAxis in self._event_types or InputType.JoystickButton in self._event_types or InputType.JoystickHat in self._event_types:
        el.joystick_event_ui.connect(self._joy_event_cb)

        if self._listen_mouse:
            # hook the mouse
            mh = gremlin.windows_event_hook.MouseHook()
            mh.registerMouseMove(self._mouse_move_cb)
            mh.register(self._mouse_event_cb)  # trap clicks
        self._hooked = True

    def showEvent(self, event):
        super().showEvent(event)
        self.raise_()
        self.activateWindow()
        self.setFocus(QtCore.Qt.OtherFocusReason)

    def keyPressEvent(self, event: QtGui.QKeyEvent):
        if event.key() == QtCore.Qt.Key_Escape:
            self._abort_now()
            event.accept()
            return
        super().keyPressEvent(event)

    def unhook(self):
        """called on widget destruction"""
        if not self._hooked:
            return
        self._hooked = False
        el = gremlin.event_handler.EventListener()
        try:
            el.keyboard_event.disconnect(self._kb_event_cb)
        except Exception:
            pass
        try:
            el.joystick_event_ui.disconnect(self._joy_event_cb)
        except Exception:
            pass

        if self._listen_mouse:
            # unhook mouse callbacks
            mh = gremlin.windows_event_hook.MouseHook()
            mh.unregisterMouseMove(self._mouse_move_cb)
            mh.unregister(self._mouse_event_cb)

    def _is_escape(self, event=None, key=None) -> bool:
        """True if this is Escape. Key objects are copies, so identity comparison does not work."""
        if event is not None:
            if int(getattr(event, "virtual_code", 0) or 0) == 0x1B:
                return True
            ident = getattr(event, "identifier", None)
            if isinstance(ident, (tuple, list)) and ident and int(ident[0] or 0) == 0x01:
                return True
        if key is not None:
            if int(getattr(key, "virtual_code", 0) or 0) == 0x1B:
                return True
            if int(getattr(key, "scan_code", 0) or 0) == 0x01:
                return True
            name = (getattr(key, "name", None) or getattr(key, "lookup_name", None) or "").replace(" ", "").casefold()
            if name in ("esc", "escape"):
                return True
            if self._esc_key is not None:
                kt = getattr(key, "key_tuple", None)
                et = getattr(self._esc_key, "key_tuple", None)
                if kt is not None and kt == et:
                    return True
        return False

    def _abort_now(self):
        self._aborting = True
        if self._abort_timer:
            try:
                self._abort_timer.cancel()
            except Exception:
                pass
        self.close()

    @property
    def accepted(self) -> bool:
        """true if the input is accepted"""
        return self._accepted

    def _joy_event_cb(self, event):
        """Passes the pressed joystick event to the provided callback
        and closes the overlay.

        This only passes on joystick button presses.

        :param event the keypress event to be processed
        """
        # Only react to events we're interested in
        if self._picking_input or event.event_type not in self._event_types:
            return
        if self.filter_func is not None and not self.filter_func(event):
            return

        # syslog.info(f"listener: got event: {event}")

        # Ensure the event corresponds to a significant enough change in input
        if event.is_axis:
            process_event = self._significant.should_process(event, deviation=0.25)  # move 1/4
            syslog.info(f"axis move: result: {process_event}")

        if self._any_button or event.event_type == InputType.JoystickButton:
            process_event = event.is_pressed
        elif event.event_type == InputType.JoystickHat:
            process_event = event.value != (0, 0)

        if process_event:
            self._significant.reset()
            gremlin.util.InvokeUiMethod(self._selected_ui, event)

    def _selected_ui(self, event):
        """input selected - runs on UI thread"""
        if self._picking_input or not self._hooked or self._accepted:
            return
        if self._virtual_only:
            dev = gremlin.joystick_handling.getDevice(event.device_guid)
            if dev is None or not dev.is_virtual:
                return

        self.selection = event
        self._accepted = True
        if self._callback:
            self._callback(event)
        self.item_selected.emit(event)
        if self._hooked:
            self.close()

    def _choose_joystick_input(self):
        input_types = [
            kind for kind in self._event_types
            if kind in (InputType.JoystickAxis, InputType.JoystickButton, InputType.JoystickHat)
        ]
        if not input_types or self._picking_input:
            return

        dialog = QtWidgets.QDialog(self)
        dialog.setWindowTitle("Select Momentary Input" if self._momentary_selection else "Select Joystick Input")
        layout = QtWidgets.QVBoxLayout(dialog)
        if self._momentary_selection:
            from gremlin.ui.momentary_input import MomentaryInputSelector

            selector = MomentaryInputSelector(dialog, allow_hat=InputType.JoystickHat in input_types)
        else:
            selector = QJoystickSelectorWidget(input_types=input_types, virtual_only=self._virtual_only, parent=dialog)
        layout.addWidget(selector)
        status = QtWidgets.QLabel("Choose an input available for this mapping.")
        layout.addWidget(status)
        buttons = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.Ok | QtWidgets.QDialogButtonBox.Cancel)
        layout.addWidget(buttons)
        ok = buttons.button(QtWidgets.QDialogButtonBox.Ok)

        def selected_event():
            if self._momentary_selection:
                selection = selector.selected_input()
                if selection is None:
                    return None
                guid, kind, index, is_virtual = selection
            else:
                device, kind, index = selector.getSelectionData()
                if device is None or kind is None or index is None:
                    return None
                guid, is_virtual = device.device_guid, device.is_virtual
            event = gremlin.event_handler.Event(
                kind, index, guid, is_axis=kind == InputType.JoystickAxis,
                is_pressed=kind != InputType.JoystickAxis, is_virtual=is_virtual,
            )
            return event if self.filter_func is None or self.filter_func(event) else None

        def update_selection():
            valid = selected_event() is not None
            status.setVisible(not valid)
            ok.setEnabled(valid)

        selector.selectionChanged.connect(update_selection)
        if not self._momentary_selection:
            selector.device_selector_widget.currentIndexChanged.connect(update_selection)
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        update_selection()
        self._picking_input = True
        try:
            result = dialog.exec()
            event = selected_event() if result == QtWidgets.QDialog.Accepted else None
        finally:
            self._picking_input = False
            self._significant.reset()
            dialog.deleteLater()
        if event is not None:
            self._selected_ui(event)

    def _kb_event_cb(self, event):
        gremlin.util.InvokeUiMethod(self._kb_event_ui, event)

    def _kb_event_ui(self, event):
        """Passes the pressed key to the provided callback and closes
        the overlay.  Runs on UI thread.

        :param event
        the keypress event to be processed
        """

        if self._picking_input:
            return
        if self._aborting:
            self.close()
            return

        key = gremlin.keyboard.KeyMap.from_event(event)

        # syslog = logging.getLogger("system")
        verbose = gremlin.config.Configuration().verbose_mode_keyboard

        if verbose:
            syslog.info(f"LISTEN: Keyboard event: {event} {key}")

        if self._is_escape(event, key):
            if self._close_on_key:
                self._abort_now()
                return
            if event.is_pressed:
                if self._abort_timer and not self._abort_timer.is_alive():
                    self._abort_timer.start()
            else:
                if self._abort_timer:
                    try:
                        self._abort_timer.cancel()
                    except Exception:
                        pass
                    self._abort_timer = threading.Timer(1.0, self._abort_request)
            return

        if self._close_on_key:
            return  # ignore keys otherwise

        if not event.is_pressed:
            # ignore releases
            return

        # Return immediately once the first key press is detected
        valid = self._any_button or InputType.Keyboard in self._event_types or InputType.KeyboardLatched in self._event_types
        if not valid:
            return

        if not self._multi_keys:
            # single key mode
            if not self._return_kb_event:
                self.item_selected.emit([key])
            else:
                self.item_selected.emit(event)

            self.selection = [key]
            self._accepted = True
            if self._abort_timer:
                self._abort_timer.cancel()
            self.close()

        else:
            # multi-key mode

            if valid:
                if not self._return_kb_event:
                    self._multi_key_storage.add(key)
                else:
                    self._multi_key_storage.add(event)  # mouse event
                selection = list(self._multi_key_storage)
                self.keyInput.emit(selection)  # notify a key was pressed

                gremlin.keyboard.sort_keys(selection)
                self.selection = selection
                self._update_keys_ui()  # uses the selection

                if verbose:
                    syslog.info(f"multi-key storage: {self._multi_key_storage}")

    def _mouse_event_ui(self, event):
        """process mouse events on UI thread"""
        if self._picking_input:
            return
        verbose = gremlin.config.Configuration().verbose_mode_mouse_input
        if verbose:
            syslog.info(f"mouse event ui: {event}")
        if event.is_pressed:
            # only handle press events
            key = gremlin.keyboard.key_from_mousebutton(event.button_id)
            if self._multi_keys:
                # record event if multiple keys
                # make sure the mouse is not over the buttons
                pos = QtGui.QCursor.pos()
                widget = QtWidgets.QApplication.widgetAt(pos)
                if widget and isinstance(widget, QtWidgets.QPushButton):
                    return  # ignore if click is on the button
                self._multi_key_storage.add(key)
                self.selection = list(self._multi_key_storage)
                self.keyInput.emit(self.selection)  # notify a key was pressed

                self._update_keys_ui()
            else:
                # not listening to multiple keys
                self.keyInput.emit([key])  # notify a key was pressed
                self.item_selected.emit([key])
                self.selection = [key]
                self._accepted = True
                self.close()

    def _update_keys(self):
        """echoes the last keypress"""
        if self._multi_keys:
            gremlin.util.InvokeUiMethod(self._update_keys_ui)

    def _update_keys_ui(self):
        self.key_widget.setKeys(self.selection)

    def _accept(self):
        # multi key accept mode
        if self._abort_timer:
            self._abort_timer.cancel()
        self._accepted = True
        self.item_selected.emit(list(self._multi_key_storage))
        self.close()

    def _cancel(self):
        self._multi_key_storage.clear()
        if self._abort_timer:
            self._abort_timer.cancel()
        self.close()

    def _mouse_event_cb(self, event):
        gremlin.util.InvokeUiMethod(self._mouse_event_ui, event)

    def _mouse_move_cb(self, x, y):
        self._mouse_x = x
        self._mouse_y = y

    def getMousePosition(self):
        """gets the recorded mouse position"""
        return (self._mouse_x, self._mouse_y)

    def _abort_request(self):
        """runs when the abort timer lapses"""
        self._aborting = True
        self._abort_timer = None
        gremlin.util.InvokeUiMethod(self.close)

    def closeEvent(self, evt):
        """Closes the overlay window."""
        if self._abort_timer:
            try:
                self._abort_timer.cancel()
            except Exception:
                pass
        self.unhook()
        gremlin.shared_state.pop_suspend_highlighting()
        gremlin.shared_state.pop_suspend_ui_keyinput()
        self.closed.emit(self._accepted)
        return super().closeEvent(evt)

    def _valid_event_types_string(self):
        """Returns a formatted string containing the valid event types.

        :return string representing the valid event types
        """
        valid_str = []
        if InputType.JoystickAxis in self._event_types:
            valid_str.append("Axis")
        if InputType.JoystickButton in self._event_types:
            valid_str.append("Button")
        if InputType.JoystickHat in self._event_types:
            valid_str.append("Hat")
        if InputType.Keyboard in self._event_types or InputType.KeyboardLatched in self._event_types:
            valid_str.append("Key/Mouse")

        return ", ".join(valid_str)


def clear_layout(layout):
    """Removes all items from the given layout.

    :param layout the layout from which to remove all items
    """
    gremlin.util.clear_layout(layout)


class QComboBox(QtWidgets.QComboBox):
    """a max limited combo box"""

    def __init__(
        self,
        parent=None,
        width=None,
        maxItems=20,
    ):
        """combo box with max count

        :param parent: the parent widget of the combo box
        :param width: min width in pixels
        :param maxitems: max number of items to display

        """
        super().__init__(parent)

        # hack to ensure maximum items property is respected
        # self.setEditable(True) # this is so max items works
        # self.lineEdit().setFrame(False)
        # self.lineEdit().setReadOnly(True)
        self.setStyleSheet("QComboBox {combobox-popup: 0}")
        if width is not None:
            self.setMinimumWidth(width)
        else:
            # AUTOSIZE
            self.setSizePolicy(
                QtWidgets.QSizePolicy.Policy.Expanding,
                QtWidgets.QSizePolicy.Policy.Preferred,
            )
            self.setSizeAdjustPolicy(QtWidgets.QComboBox.SizeAdjustPolicy.AdjustToContents)

        self.setMaxVisibleItems(maxItems)


class NoWheelComboBox(QComboBox):
    """implements a combo box with no-wheel scrolling to avoid inadvertent switching of entries while scolling containers"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFocusPolicy(QtCore.Qt.FocusPolicy.StrongFocus)

    def wheelEvent(self, event) -> None:
        # blitz wheel events if the box is not in focus
        if self.hasFocus():
            return super().wheelEvent(event)


class ConfirmPushButton(QtWidgets.QPushButton):
    """confirmation push button"""

    confirmed = QtCore.Signal(object)

    def __init__(
        self,
        text=None,
        title="Confirmation Required",
        prompt="Are you sure?",
        show_callback=None,
        parent=None,
    ) -> None:
        """shows a confirm dialog box on click

        :param text button text
        :param title dialog title
        :param prompt dialog body (question)
        :param show_callback boolean callback that determines if the dialog should show (return true if it should)
        """
        super().__init__(parent)

        if text:
            self.setText(text)

        self.prompt = prompt
        self.title = title
        self.show_callback = show_callback

        self.clicked.connect(self._clicked_cb)

    def _clicked_cb(self):
        if self.show_callback is not None:
            result = self.show_callback()
            if not result:
                return

        message_box = QtWidgets.QMessageBox()
        # pixmap = load_pixmap("warning.svg")
        # pixmap = pixmap.scaled(32, 32, QtCore.Qt.KeepAspectRatio)
        pixmap = Icons.to_pixmap(Icons.warningIcon())
        message_box.setIconPixmap(pixmap)
        message_box.setText(self.title)
        message_box.setInformativeText(self.prompt)
        message_box.setStandardButtons(QtWidgets.QMessageBox.StandardButton.Ok | QtWidgets.QMessageBox.StandardButton.Cancel)
        message_box.setDefaultButton(QtWidgets.QMessageBox.StandardButton.Ok)
        gremlin.util.centerDialog(message_box)
        result = message_box.exec()
        if result == QtWidgets.QMessageBox.StandardButton.Ok:
            self.confirmed.emit(self)


class ConfirmBoxEx(QtWidgets.QDialog):
    def __init__(
        self,
        title="Confirmation Required",
        prompt="Are you sure?",
        again_prompt=False,
        again_prompt_text=None,
        parent=None,
    ):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setMinimumWidth(200)
        layout = QtWidgets.QVBoxLayout(self)
        label = QtWidgets.QLabel(prompt)
        layout.addWidget(label)
        self._result = QtWidgets.QMessageBox.StandardButton.Cancel
        self._cb = None
        if again_prompt:
            self._cb = QtWidgets.QCheckBox(again_prompt_text if again_prompt_text else "Don't show this again")
            layout.addWidget(self._cb)

        ok_button_widget = QDataPushButton("Ok")
        ok_button_widget.clicked.connect(self._execute_cb)
        cancel_button_widget = QDataPushButton("Cancel")
        cancel_button_widget.clicked.connect(self._close_cb)
        button_container_widget = getHContainer([ok_button_widget, cancel_button_widget], left_stretch=True, widget_only=True, auto_size=True)

        layout.addWidget(button_container_widget)

    @property
    def checked(self) -> bool:
        if self._cb:
            return self._cb.isChecked()
        return False

    @QtCore.Slot()
    def _execute_cb(self):
        self._result = QtWidgets.QMessageBox.StandardButton.Ok
        self.setResult(QtWidgets.QDialog.DialogCode.Accepted)
        self.close()

    @QtCore.Slot()
    def _close_cb(self):
        self.setResult(QtWidgets.QDialog.DialogCode.Rejected)
        self.close()

    @property
    def result(self):
        return self._result


def ConfirmBox(prompt="Are you sure", informative_text=None, parent=None) -> bool:

    result = False

    def set_result(value):
        nonlocal result
        result = value == QtWidgets.QMessageBox.StandardButton.Yes

    MessageBoxYesNo(prompt=prompt, informative_text=informative_text, callback=set_result, parent=parent)
    return result


def MessageBoxWarning(title="Warning", prompt="Operation", informative_text=None, parent=None, width=200, *, copy_text=None):
    _show_message_box(title, prompt, informative_text, "warning", parent=parent, width=width, copy_text=copy_text)


def MessageBoxInfo(title="Notice", prompt="Operation", informative_text=None, parent=None, width=200):
    _show_message_box(title, prompt, informative_text, "info", parent=parent, width=width)


def _callback_positional_count(callback):
    """Count callback parameters that can receive positional widget arguments."""
    return sum(
        parameter.kind in (inspect.Parameter.POSITIONAL_ONLY, inspect.Parameter.POSITIONAL_OR_KEYWORD, inspect.Parameter.VAR_POSITIONAL)
        for parameter in inspect.signature(callback).parameters.values()
    )


def MessageBoxYesNo(title="Notice", prompt="Operation", informative_text=None, callback=None, parent=None, width=300, data=None, *, default_button=None):
    _show_message_box(title, prompt, informative_text, "yesno", callback, parent, width, data, default_button)


def MessageBoxOkCancel(
    title="Notice",
    prompt="Operation",
    informative_text=None,
    callback=None,
    parent=None,
    width=300,
):
    _show_message_box(title, prompt, informative_text, "okcancel", callback, parent, width)


def MessageBox(
    title="Notice",
    prompt="Operation",
    informative_text=None,
    is_warning=True,
    callback=None,
    parent=None,
    width=300,
):
    mode = "warning" if is_warning else "info"
    _show_message_box(title, prompt, informative_text, mode, callback, parent, width)


def _show_message_box(*args, **kwargs):
    # Bind the dialog options before dispatching. InvokeUiMethod accepts up to eight arguments.
    gremlin.util.InvokeUiMethod(lambda: _message_box_ui(*args, **kwargs))


def _message_box_ui(
    title="Notice",
    prompt="Operation",
    informative_text=None,
    mode: str = "info",
    callback=None,
    parent=None,
    width=300,
    data=None,
    default_button=None,
    *,
    copy_text=None,
):
    buttons = QtWidgets.QMessageBox.StandardButton.Ok
    if parent is None:
        parent = gremlin.shared_state.ui
    match mode:
        case "warning":
            # warning icon
            icon = Icons.warningIcon()
        case "question" | "yesno":
            icon = Icons.questionIcon()
            buttons = QtWidgets.QMessageBox.StandardButton.Yes | QtWidgets.QMessageBox.StandardButton.No
        case "okcancel":
            icon = Icons.questionIcon()
            buttons = QtWidgets.QMessageBox.StandardButton.Ok | QtWidgets.QMessageBox.StandardButton.Cancel
        case _:
            icon = Icons.infoIcon()

    pixmap = icon.pixmap(48)
    msgbox = QtWidgets.QMessageBox(parent=parent)
    msgbox.setWindowTitle(title)
    msgbox.setIconPixmap(pixmap)
    if copy_text is not None:
        msgbox.setTextFormat(QtCore.Qt.TextFormat.PlainText)
        msgbox.setTextInteractionFlags(QtCore.Qt.TextInteractionFlag.TextSelectableByMouse)
        if copy_text != prompt:
            msgbox.setDetailedText(copy_text)
    msgbox.setText(prompt)
    if informative_text:
        msgbox.setInformativeText(informative_text)
    msgbox.setStandardButtons(buttons)
    if copy_text is not None:
        copy_button = msgbox.addButton("Copy error", QtWidgets.QMessageBox.ButtonRole.ActionRole)
        copy_button.clicked.connect(lambda: QtWidgets.QApplication.clipboard().setText(copy_text))
        msgbox.setDefaultButton(QtWidgets.QMessageBox.StandardButton.Ok)
    AutoSize(msgbox.buttons())
    if default_button is not None:
        msgbox.setDefaultButton(default_button)
    # bracket min size
    if not width or not isinstance(width, int) or width < 300:
        width = 300
    msgbox.setMinimumWidth(width)
    msgbox.setMinimumHeight(200)

    result = msgbox.exec()
    if callback:
        match _callback_positional_count(callback):
            case 0:
                callback()
            case 1:
                callback(result)
            case _:
                callback(result, data)


class QHLine(QtWidgets.QFrame):
    """horizontal line"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setContentsMargins(0, 1, 0, 1)
        self.setFrameShape(QtWidgets.QFrame.Shape.HLine)
        self.setFrameShadow(QtWidgets.QFrame.Shadow.Sunken)


class QWrapableLabel(QtWidgets.QLabel):
    """wrappable label"""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

    def setWordWrapAt(self, char):
        """sets the word wrap on a given character"""
        newtext = self.text().replace(char, f"{char}\u200b")
        self.setText(newtext)
        self.setWordWrap(True)


class QIconLabel(QWidget):
    """label with an icon using the QAWESEOME lib"""

    HorizontalSpacing = 2

    def __init__(
        self,
        icon_path=None,
        text=None,
        stretch=True,
        use_qta=False,
        icon_color=None,
        use_wrap=False,
        icon_size=16,
        data=None,
        tooltip=None,
        parent=None,
    ):
        super().__init__(parent)

        self.data = data

        if text is None and isinstance(icon_path, str):
            text = icon_path
            icon_path = None

        container_widget, container_layout = getHContainer()

        self.setSizePolicy(QtWidgets.QSizePolicy.Expanding, QtWidgets.QSizePolicy.Expanding)

        self._icon_size = QtCore.QSize(icon_size, icon_size)
        self._icon_widget = QtWidgets.QLabel()
        if icon_path:
            self.setIcon(icon_path, use_qta, color=icon_color)

        if use_wrap:
            self._label_widget = QWrapableLabel(text)
            self._label_widget.setWordWrap(True)
        else:
            self._label_widget = QtWidgets.QLabel(text)

        self._label_widget.setStyleSheet("background: none;")
        container_layout.addWidget(self._label_widget)

        if stretch:
            container_layout.addStretch()

        layout = QtWidgets.QGridLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        # layout.addWidget(self._icon_widget,0,0, alignment= QtCore.Qt.AlignmentFlag.AlignTop)
        layout.addWidget(self._icon_widget, 0, 0)
        layout.addWidget(container_widget, 0, 1)
        layout.addWidget(QWidget(), 0, 2)
        layout.setColumnStretch(2, 2)

        self.setContentsMargins(0, 0, 0, 0)

        if tooltip:
            self.setToolTip(tooltip)

    def setIcon(self, icon_or_path=None, use_qta=True, color=None):
        """sets the icon of the label, pass a blank or None path to clear the icon"""
        if isinstance(icon_or_path, QtGui.QIcon):
            pixmap = icon_or_path.pixmap(self._icon_size)

        elif isinstance(icon_or_path, str):
            ext = gremlin.util.get_ext(icon_or_path)
            if ext == ".png":
                icon_or_path = gremlin.util.find_icon(icon_or_path)
                if not icon_or_path:
                    # not found pixmap
                    pixmap = Icons.invalidIcon()
                else:
                    pixmap = load_pixmap(icon_or_path, self._icon_size, color)
            else:
                if use_qta:
                    try:
                        if color:
                            pixmap = qta.icon(icon_or_path, color=color).pixmap(self._icon_size)
                        else:
                            pixmap = qta.icon(icon_or_path).pixmap(self._icon_size)
                    except Exception:
                        icon = gremlin.util.get_generic_icon()
                        pixmap = icon.pixmap(self._icon_size)
                        syslog.error(f"ICON: (setIcon) QTA reported load error for [{icon_or_path}] color [{color}], using generic icon")
                        syslog.error(traceback.format_exc())
                else:
                    pixmap = load_pixmap(icon_or_path) if icon_or_path else None
        else:
            pixmap = None
        if pixmap:
            pixmap = pixmap.scaled(self._icon_size, QtCore.Qt.AspectRatioMode.KeepAspectRatio)
            self._icon_widget.setPixmap(pixmap)
        else:
            # clear the pixmap
            self._icon_widget.setPixmap(QtGui.QPixmap())

    def setText(self, text=None):
        """sets the text of the label"""
        if text:
            self._label_widget.setText(text)
        else:
            self._label_widget.setText("")

    def setTextMinWidth(self, value):
        self._label_widget.setMinimumWidth(value)

    def showIcon(self):
        """hides the icon"""
        self._icon_widget.setVisible(True)

    def hideIcon(self):
        """shows the icon"""
        self._icon_widget.setVisible(False)

    def text(self):
        """gets the text of the widget"""
        return self._icon_widget.text()


class QDataWidget(QWidget):
    """data widgets"""

    def __init__(self, data=None, parent=None):
        super().__init__(parent)
        self._data = data

    @property
    def data(self):
        return self._data

    @data.setter
    def data(self, value):
        self._data = value


class QDataLabel(QtWidgets.QLabel):
    """data enabled label widget"""

    def __init__(
        self,
        label: str | None = None,
        label_width: int | None = None,
        min_width: int = 100,
        data: object = None,
        tooltip: str | None = None,
        parent=None,
    ):
        super().__init__(parent)
        self._data = data
        self._text = None
        if label:
            self.setText(label, label_width=label_width, min_width=min_width)
        if tooltip:
            self.setToolTip(tooltip)

    def setText(self, text: str | None = None, label_width: int | None = None, min_width: int = 100):
        self._text = text
        if text and label_width is not None:
            width = get_text_width(text)
            if label_width is not None and width > label_width:
                fm = QtGui.QFontMetrics(QtGui.QFont())
                text = fm.elidedText(text, QtCore.Qt.ElideRight, label_width)
            super().setText(text)
            return
        super().setText(self._text)

    def getText(self):
        return self._text

    @property
    def data(self):
        return self._data

    @data.setter
    def data(self, value):
        self._data = value


class QDataCheckbox(QtWidgets.QCheckBox):
    """a checkbox that has a data property to track an object associated with the checkbox"""

    enabledChanged = QtCore.Signal(bool)  # fires when the enabled state changes

    def __init__(
        self,
        label: str | None = None,
        data=None,
        callback=None,
        callbackEx=None,
        value: bool | None = None,
        checked: bool | None = None,  # alt param for value
        tooltip: str | None = None,
        readonly: bool = False,
        parent=None,
    ):
        self._readonly = readonly
        """
        :param text: the label (optional, recommended)
        :param data: the data tracked by this control (optional)
        :param callback: the callback to call (checked)
        :param callbackEx: the extended callback to call (widget, checked)
        :param value: default value (optional)
        :param tooltip: tooltip to display (optional)
        :param parent: parent widget (optional)

        """

        super().__init__(label, parent)
        self._data = data
        self._ignore_keyboard = False
        self.installEventFilter(self)
        self._callback = callback
        self._callbackEx = callbackEx
        assert isinstance(value, (bool, type(None))), "value must be a boolean or None"
        is_checked = checked if checked is not None else value if value is not None else False
        self.setChecked(is_checked)
        self.setReadOnly(readonly)
        if callback and isinstance(callback, Callable):
            self._callback_param_count = _callback_positional_count(callback)
        else:
            self._callback_param_count = 0
        self.stateChanged.connect(self._handle_clicked)
        if tooltip:
            self.setToolTip(tooltip)

    def _handle_clicked(self):
        checked = self.isChecked()
        if self._callback:
            match self._callback_param_count:
                case 0:
                    self._callback()
                case 1:
                    self._callback(checked)
                case 2:
                    self._callback(self, checked)
                case _:
                    raise ValueError("Callback has an unsupported number of parameters, needs 1, 2 or 3")

        if self._callbackEx:
            self._callbackEx(self, checked)

    def setReadOnly(self, readonly: bool):
        """makes the checkbox readonly or not"""
        self._readonly = readonly
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, readonly)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus if readonly else Qt.FocusPolicy.StrongFocus)

    @property
    def data(self):
        return self._data

    @data.setter
    def data(self, value):
        self._data = value

    def eventFilter(self, widget, event):
        t = event.type()
        if t == QtCore.QEvent.Type.KeyPress and self._ignore_keyboard:
            return True
        return super().eventFilter(widget, event)

    def setIgnoreKeyboard(self, value: bool):
        self._ignore_keyboard = value

    def setValue(self, value: bool):
        """sets the checked state of the checkbox"""
        self.setChecked(value)

    def changeEvent(self, event):
        if event.type() == QtCore.QEvent.EnabledChange:
            self.enabledChanged.emit(self.isEnabled())
            super().changeEvent(event)


# alias
QDataCheckBox = QDataCheckbox


class QActionCheckbox(QWidget):
    """a checkbox that emits focus events"""

    clicked = QtCore.Signal(bool)

    def __init__(
        self,
        label: str | None = None,
        data=None,
        callback: Callable | None = None,
        callbackEx: Callable | None = None,
        value: bool | None = None,
        tooltip: str | None = None,
        parent=None,
        action_callback: Callable | None = None,
        action_icon=None,
        action_deselect_icon=None,
        action_size: int = 16,
        action_tooltip: str | None = None,
    ):
        """
        :param text: the label (optional, recommended)
        :param data: the data tracked by this control (optional)
        :param callback: the callback to call (checked)
        :param action_callback: the callback to call for action events - this will add an icon to the checkbox (optional)
        :param callbackEx: the extended callback to call (widget, checked)
        :param value: default value (optional)
        :param tooltip: tooltip to display (optional)
        :param parent: parent widget (optional)
        :param action_icon: the icon to display for the action button (optional)
        :param action_size: the size of the action button (optional, default is 24)
        """
        super().__init__(parent)
        self._checkbox = QDataCheckbox(label, data=data, callback=callback, callbackEx=callbackEx, value=value, tooltip=tooltip, parent=self)
        self._checkbox.clicked.connect(self._handle_checkbox_clicked)

        self._action_callback = action_callback
        self._action_icon = action_icon or Icons.circleArrowRight()
        self._action_deselect_icon = action_deselect_icon or Icons.circleArrowLeft()

        if action_callback:
            # create the action button with the provided icon and callback
            icon_size = action_size - 2 if action_size > 2 else action_size
            self._action_widget = QIconButton(icon=action_icon, callback=self._handle_action, parent=self, data=data, icon_size=icon_size)
            self._action_widget.setFixedSize(action_size, action_size)  # icon size
            if action_tooltip:
                self._action_widget.setToolTip(action_tooltip)
            self._update_action_icon()

            self._callback_param = _callback_positional_count(action_callback) > 0

        else:
            self._action_widget = None
            self._callback_param = False

        layout = QtWidgets.QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self._checkbox)
        if action_callback:
            layout.addWidget(self._action_widget, alignment=QtCore.Qt.AlignVCenter)
            layout.addStretch()
        self.setLayout(layout)

    def addViewButton(self, callback, size=20):
        """Add a separate navigation action for the currently selected item."""
        button = QIconButton(icon=Icons.viewIcon(), parent=self, icon_size=size - 2)
        button.setFixedSize(size, size)
        button.setToolTip("Scroll to this widget")
        button.setAccessibleName(f"View {self._checkbox.text()}")
        button.setEnabled(self.isChecked())
        self._checkbox.toggled.connect(button.setEnabled)
        button.clicked.connect(lambda: callback(self.data()))
        self.layout().insertWidget(1, button, alignment=QtCore.Qt.AlignVCenter)
        return button

    def _handle_checkbox_clicked(self, checked):
        self._update_action_icon()
        self.clicked.emit(checked)

    def _handle_action(self, widget=None):
        if self._action_callback:
            if self._callback_param:
                # pass the parameter to the callback if it takes one
                self._action_callback(self._checkbox)
            else:
                self._action_callback()
        self._update_action_icon()

    def _update_action_icon(self):
        if self._action_widget:
            if self._checkbox.isChecked():
                self._action_widget.setIcon(self._action_deselect_icon)
            else:
                self._action_widget.setIcon(self._action_icon)

    def setIgnoreKeyboard(self, value: bool):
        self._checkbox.setIgnoreKeyboard(value)

    def isChecked(self):
        return self._checkbox.isChecked()

    def setChecked(self, value: bool):
        if self._checkbox.isChecked() != value:
            self._checkbox.setChecked(value)

    def data(self):
        return self._checkbox.data

    def setData(self, value):
        self._checkbox.data = value


# alias
QActionCheckBox = QActionCheckbox


class QDataRadioButton(QtWidgets.QRadioButton):
    """a radio button that has a data property to track an object associated with the checkbox"""

    enabledChanged = QtCore.Signal(bool)  # fires when the enabled state changes

    def __init__(
        self,
        label: str | None = None,
        data=None,
        callback: Callable | None = None,
        callbackEx: Callable | None = None,
        value: bool | None = None,
        checked: bool | None = None,  # alt for value
        tooltip: str | None = None,
        parent=None,
    ):
        """data enabled checkbox
        :param text: the label (optional, recommended)
        :param data: the data tracked by this control (optional)
        :param value: default value (optional)
        :param callback: the callback to execute when the radio button state is changed, passes the checked (bool) value [bool] if provided
        :param callbackEx: the callback to execute when the radio button state is changed, passes the widget itself, and checked (bool) value  [widget, checked] if provided
        :param tooltip: tooltip to display (optional)
        :param parent: parent widget (optional)

        """
        super().__init__(label, parent)
        self._data = data

        is_checked = value or checked
        if is_checked:
            self.setChecked(is_checked)
        self._callback = callback
        self._callback_ex = callbackEx
        self.clicked.connect(self._handle_callback)
        if tooltip:
            self.setToolTip(tooltip)

    def changeEvent(self, event):
        if event.type() == QtCore.QEvent.EnabledChange:
            self.enabledChanged.emit(self.isEnabled())
        super().changeEvent(event)

    def _handle_callback(self):
        if self._callback:
            self._callback(self.isChecked())
        if self._callback_ex:
            self._callback_ex(self, self.isChecked())

    def unhook(self):
        self.clicked.disconnect(self._handle_callback)

    @property
    def data(self):
        return self._data

    @data.setter
    def data(self, value):
        self._data = value


class QDataRadioButtonGroup(QtWidgets.QWidget):
    """a group of QDataRadioButton widgets that allows only one to be selected at a time"""

    def __init__(
        self,
        options,
        value=None,
        callback: Callable | None = None,
        callbackEx: Callable | None = None,
        orientation=QtCore.Qt.Horizontal,
        label: str | None = None,
        add_stretch=True,
        parent=None,
    ):
        """constructor
        :param options: list of tuples containing the label and data and tooltip for each radio button (label, value, tooltip)
        :param value: the initially selected value (optional) - the value should match the value in one of the options
        :param callback: callback function to execute when a radio button is selected (optional)
        :param orientation: layout orientation, either QtCore.Qt.Vertical or QtCore.Qt.Horizontal (optional)
        :param label: label for the radio button group (optional)
        :param parent: parent widget (optional)

        """
        super().__init__(parent)
        self._options = options
        self._value = value
        self._callback = callback
        self._callback_ex = callbackEx
        self._widgets = []

        layout = QtWidgets.QVBoxLayout(self) if orientation == QtCore.Qt.Vertical else QtWidgets.QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setAlignment(QtCore.Qt.AlignLeft | QtCore.Qt.AlignVCenter)
        # Don't stretch across the form field column (avoids centered On/Off radios).
        self.setSizePolicy(QtWidgets.QSizePolicy.Maximum, QtWidgets.QSizePolicy.Preferred)

        widgets = []

        if label:
            widgets.append(QtWidgets.QLabel(label))

        for item in options:
            count = len(item)
            match count:
                case 3:
                    lbl, data, tooltip = item
                case 2:
                    lbl, data = item
                    tooltip = None
                case _:
                    lbl = item
                    data = item
                    tooltip = None

            widget = QDataRadioButton(
                lbl,
                data=data,
                value=(value == data),
                callbackEx=self._handle_button_clicked,
                tooltip=tooltip,
                parent=self,
            )
            widget.setSizePolicy(QtWidgets.QSizePolicy.Maximum, QtWidgets.QSizePolicy.Preferred)
            self._widgets.append(widget)
            widgets.append(widget)

        for widget in widgets:
            layout.addWidget(widget, 0, QtCore.Qt.AlignLeft | QtCore.Qt.AlignVCenter)

        if add_stretch:
            layout.addStretch()

    def _handle_button_clicked(self, widget, checked):
        if checked:
            self._value = widget.data
            for button in self._widgets:
                if button is not widget:
                    button.setChecked(False)
            if self._callback:
                self._callback(self._value)
            if self._callback_ex:
                self._callback_ex(widget, self._value)

    def currentData(self):
        """Selected option value (matches QComboBox.currentData naming used by callers)."""
        return self._value

    def value(self):
        return self._value

    def setValue(self, value, emit=False):
        """Select the option whose data matches value (combo-like API for callers)."""
        self._value = value
        matched = None
        for button in self._widgets:
            on = button.data == value
            button.blockSignals(True)
            button.setChecked(on)
            button.blockSignals(False)
            if on:
                matched = button
        if emit and matched is not None:
            if self._callback:
                self._callback(self._value)
            if self._callback_ex:
                self._callback_ex(matched, self._value)


class QDataPushButton(QtWidgets.QPushButton):
    """custom push button with data field and right click context events"""

    _clicked = QtCore.Signal(object)  # click internal (widget)
    clickedEx = QtCore.Signal(object, bool, bool, bool, bool)  # fires on control click (widget, ctrl, shft, right)

    """ a checkbox that has a data property to track an object associated with the checkbox """

    def __init__(
        self,
        text: str | None = None,
        data=None,
        parent=None,
        tooltip: str | None = None,
        callback: Callable | None = None,
        callbackEx: Callable | None = None,
        clicked: Callable | None = None,
        enabled: bool | None = None,
        enhanced: bool = False,
        css: str | None = None,
        icon: QtGui.QIcon | None = None,
        size: int | QtCore.QSize = None,
        height: int | None = None,
        width: int | None = None,
        icon_size: int | None = None,
        checkable: bool | None = None,
        font_size: int | None = None,
    ):
        """custom push button

        :param text: label for the button (optional )
        :param data: data object tracked with the button (optional)
        :param parent: parent widget (optional)
        :param tooltip: tooltip (optional)
        :param callback: click callback(widget) (optional)
        :param callback_ex: click callback (ctrl, shft, right) as boolean flags as parameters to the event (optional)
        :param clicked: click callback()
        :param enabled: default enabled state (optional) - button is enabled by default
        :param enhanced: true if the button monitors shift states and double click


        """

        if parent is None:
            parent = Buttons._default_parent
        super().__init__(text, parent)
        self._data = data
        if tooltip:
            self.setToolTip(tooltip)

        self._clicked.connect(self._handle_callback)
        self.clickedEx.connect(self._handle_callback_ex)

        assert isinstance(text, (type(None), str)), "invalid text"
        assert isinstance(callback, (type(None), Callable)), "invalid callback"
        assert isinstance(callbackEx, (type(None), Callable)), "invalid callbackEx"
        assert isinstance(clicked, (type(None), Callable)), "invalid clicked"
        assert isinstance(enabled, (type(None), bool)), "invalid enabled"
        assert isinstance(enhanced, (type(None), bool)), "invalid enhanced"
        assert isinstance(css, (type(None), str)), "invalid css"
        assert isinstance(icon, (type(None), (QtGui.QIcon, str))), "invalid icon"
        assert isinstance(size, (type(None), int, QtCore.QSize)), "invalid size"
        assert isinstance(height, (type(None), int)), "invalid height"
        assert isinstance(width, (type(None), int)), "invalid width"
        assert isinstance(icon_size, (type(None), int)), "invalid icon_size"
        assert isinstance(font_size, (type(None), int)), "invalid font_size"

        self.setCallback(callback)

        self._callback_ex = callbackEx
        self._enhanced = enhanced or callbackEx is not None

        if enabled is not None:
            self.setEnabled(enabled)
        if clicked:
            self.clicked.connect(clicked)
        if checkable is not None:
            self.setCheckable(checkable)

        self.installEventFilter(self)

        if size:
            if isinstance(size, int):
                self.setFixedSize(QtCore.QSize(size, size))
            elif isinstance(size, QtCore.QSize):
                self.setFixedSize(size)
        else:
            if height and width:
                self.setFixedSize(QtCore.QSize(width, height))
            elif height:
                self.setFixedHeight(height)
            elif width:
                self.setFixedWidth(width)

        if icon:
            if isinstance(icon, str):
                icon = gremlin.util.load_icon(icon)
            if isinstance(icon, QtGui.QIcon):
                self.setIcon(icon)
                if icon_size:
                    self.setIconSize(QtCore.QSize(icon_size, icon_size))

        if css:
            self.setStyleSheet(css)
        else:
            self.setStyleSheet(Color().cssButton())

        if font_size:
            font = self.font()
            font.setPointSize(font_size)
            self.setFont(font)

    def _handle_callback(self):
        if self._callback:
            # Determine if the callback expects parameters and call accordingly
            if self._callback_param:
                match self._callback_param_count:
                    case 0:
                        self._callback()
                    case 1:
                        self._callback(self)
                    case 2:
                        self._callback(self, self.data)
                    case _:
                        raise ValueError(f"Unsupported number of callback parameters (supports 0, 1, 2) - got {self._callback_param_count}")
            else:
                self._callback()

    def _handle_callback_ex(self, widget, is_ctrl: bool, is_shft: bool, is_alt: bool, is_right: bool):
        if self._callback_ex:
            self._callback_ex(widget, is_ctrl, is_shft, is_alt, is_right)

    def setCallback(self, callback):
        assert isinstance(callback, (type(None), Callable)), "invalid callback"
        self._callback = callback
        if self._callback:
            self._callback_param_count = _callback_positional_count(self._callback)
            self._callback_param = self._callback_param_count > 0
        else:
            self._callback_param = False

    def setCallbackEx(self, callback):
        assert isinstance(callback, (type(None), Callable)), "invalid callbackEx"
        self._callback_ex = callback

    def on_press(self):
        pass

    def on_release(self):
        pass

    def eventFilter(self, watched, event):
        if not Shiboken.isValid(self):
            return True
        if self.isEnabled():
            t = event.type()
            if t == QtCore.QEvent.Type.MouseButtonPress:
                button = event.buttons()
                # Check if Control modifier is active
                is_ctrl = bool(event.modifiers() & Qt.KeyboardModifier.ControlModifier)
                is_shft = bool(event.modifiers() & Qt.KeyboardModifier.ShiftModifier)
                is_alt = bool(event.modifiers() & Qt.KeyboardModifier.AltModifier)

                if button == QtCore.Qt.RightButton:
                    self.on_press()
                    if not Shiboken.isValid(self):
                        return True
                    self.clickedEx.emit(self, is_ctrl, is_shft, is_alt, True)  # extended click
                    return True  # handled
                elif button == QtCore.Qt.LeftButton:
                    self.on_press()
                    if not Shiboken.isValid(self):
                        return True
                    if self.menu() is not None:
                        self.clickedEx.emit(self, is_ctrl, is_shft, is_alt, False)
                        if not Shiboken.isValid(self):
                            return True
                        self._clicked.emit(self)
                        return not Shiboken.isValid(self)
                    if self.isCheckable():
                        self.setChecked(not self.isChecked())
                        if not Shiboken.isValid(self):
                            return True

                    # Callbacks may rebuild the UI and delete this button.
                    # Consume the event as soon as its Qt object is gone.
                    self.clickedEx.emit(self, is_ctrl, is_shft, is_alt, False)  # extended click
                    if not Shiboken.isValid(self):
                        return True
                    self._clicked.emit(self)
                    if not Shiboken.isValid(self):
                        return True
                    self.clicked.emit()
                    return True

            elif t == QtCore.QEvent.Type.MouseButtonRelease:
                self.on_release()
                if not Shiboken.isValid(self):
                    return True
                return self.menu() is None
            elif t == QtCore.QEvent.Type.MouseButtonDblClick:
                return self.menu() is None

        return super().eventFilter(watched, event)

    def unhook(self):
        self._callback = None
        self._callback_ex = None
        self._clicked.disconnect(self._handle_callback)
        self.clickedEx.disconnect(self._handle_callback_ex)

    @property
    def data(self):
        return self._data

    @data.setter
    def data(self, value):
        self._data = value


class QIconPushButton(QDataPushButton):
    """custom push button with data field and right click context events"""

    _clicked = QtCore.Signal(object)  # click internal (widget)
    clickedEx = QtCore.Signal(object, bool, bool, bool, bool)  # fires on control click (widget, ctrl, shft, right)

    """ a checkbox that has a data property to track an object associated with the checkbox """

    def __init__(
        self,
        text: str | None = None,
        icon: str | None = None,
        data=None,
        parent=None,
        tooltip: str | None = None,
        callback: Callable | None = None,
        callbackEx: Callable | None = None,
        clicked: Callable | None = None,
        enabled: bool | None = None,
        enhanced: bool = False,
        icon_size: int = 24,
        height: int | None = None,
        width: int | None = None,
        checkable: bool = False,
    ):
        """custom push button

        :param text: label for the button (optiona)
        :param data: data object tracked with the button (optional)
        :param parent: parent widget (optional)
        :param tooltip: tooltip (optional)
        :param callback: click callback(widget) (optional)
        :param callback_ex: click callback (ctrl, shft, right) as boolean flags as parameters to the event (optional)
        :param clicked: click callback()
        :param enabled: default enabled state (optional) - button is enabled by default
        :param enhanced: true if the button monitors shift states and double click
        :param icon_size: size of the icon in pixels (optional)


        """
        # if callback_ex:
        #     import inspect
        #     sig = inspect.signature(callback_ex)
        #     if len(sig.parameters) != 5:
        #         pass
        super().__init__(
            text=text,
            data=data,
            parent=parent,
            tooltip=tooltip,
            callback=callback,
            callbackEx=callbackEx,
            clicked=clicked,
            enabled=enabled,
            enhanced=enhanced,
            height=height,
            width=width,
            checkable=checkable,
        )
        self._icon_pressed = None
        self._icon_default = None

        if icon_size is not None:
            self.setIconSize(QtCore.QSize(icon_size, icon_size))

        if icon:
            self.setIcon(icon)

    def setIcon(self, icon):
        import gremlin.util

        icon: QIcon = gremlin.util.load_icon(icon) if icon else QIcon()
        super().setIcon(icon)
        if not icon:
            syslog.warning(f"Icon not found: {icon}")
            icon = Icons.questionIcon()
        try:
            self.icon = icon
            icon_size = self.iconSize()
            base_pixmap = icon.pixmap(icon_size)
            offset = QPoint(2, 2)
            offset_pixmap = QPixmap(base_pixmap.size() + QSize(offset.x(), offset.y()))
            offset_pixmap.fill(Qt.transparent)  # Ensure background is clear

            painter = QPainter(offset_pixmap)
            painter.drawPixmap(offset, base_pixmap)
            painter.end()
            self._icon_pressed = QIcon(offset_pixmap)

            self._icon_default = icon
        except Exception as e:
            import traceback

            syslog.error(f"Error setting icon: {icon}")
            syslog.error(f"Exception: {e}")
            syslog.error(traceback.format_exc())

    def on_press(self):
        """override when mouse is pressed"""
        super().on_press()
        if self._icon_pressed:
            super().setIcon(self._icon_pressed)
            self.repaint()  # force immediate repaint

    def on_release(self):
        """override when mouse is released"""
        super().on_release()
        if self._icon_default:
            super().setIcon(self._icon_default)
            self.repaint()  # force immediate repaint


class TitleBarButton(QtWidgets.QAbstractButton):
    """Button usable in the titlebar of dock widgets."""

    def __init__(self, parent=None, *, icon: str | QtGui.QIcon | None = None, tooltip: str | None = None, callback : Callable | None = None):
        super().__init__(parent)
        if icon is not None:
            self.setIcon(load_icon(icon) if isinstance(icon, str) else icon)
        if tooltip is not None:
            self.setToolTip(tooltip)
        if callback is not None:
            self.clicked.connect(callback)

    def sizeHint(self):
        """Returns the ideal size of this widget.

        :return ideal size of the widget
        """
        self.ensurePolished()

        size = 2 * self.style().pixelMetric(QtWidgets.QStyle.PM_DockWidgetTitleBarButtonMargin)

        if not self.icon().isNull():
            icon_size = self.style().pixelMetric(QtWidgets.QStyle.PM_SmallIconSize)
            sz = self.icon().actualSize(QtCore.QSize(icon_size, icon_size))
            size += max(sz.width(), sz.height())

        size = max(size, 12)

        return QtCore.QSize(size, size)

    def enterEvent(self, event):
        """Handles the event of the widget being entered.

        :param event the event to handle
        """
        if self.isEnabled():
            self.update()
        super().enterEvent(event)

    def leaveEvent(self, event):
        """Handles the event of leaving the widget.

        :param event the event to handle
        """
        if self.isEnabled():
            self.update()
        super().leaveEvent(event)

    def paintEvent(self, event):
        """Render the widget based on its current state.

        :param event the rendering event
        """

        # syslog.info("title paint start")
        p = QtGui.QPainter(self)

        options = QtWidgets.QStyleOptionToolButton()
        options.initFrom(self)
        options.state |= QtWidgets.QStyle.State_AutoRaise

        if self.style().styleHint(QtWidgets.QStyle.SH_DockWidget_ButtonsHaveFrame):
            if self.isEnabled() and self.underMouse() and not self.isChecked() and not self.isDown():
                options.state |= QtWidgets.QStyle.State_Raised
            if self.isChecked():
                options.state |= QtWidgets.QStyle.State_On
            if self.isDown():
                options.state |= QtWidgets.QStyle.State_Sunken
            self.style().drawPrimitive(QtWidgets.QStyle.PE_PanelButtonTool, options, p, self)

        options.icon = self.icon()
        options.subControls = QtWidgets.QStyle.SC_None
        options.activeSubControls = QtWidgets.QStyle.SC_None
        options.features = QtWidgets.QStyleOptionToolButton.None_
        options.arrowType = QtCore.Qt.NoArrow
        size = self.style().pixelMetric(QtWidgets.QStyle.PM_SmallIconSize)
        size = max(size, 12)
        options.iconSize = QtCore.QSize(size, size)
        self.style().drawComplexControl(QtWidgets.QStyle.CC_ToolButton, options, p, self)

        p.end()

        # syslog.info("title paint end")


class NoKeyboardPushButton(QIconPushButton):
    """Standard PushButton which does not react to keyboard input."""

    def __init__(self, text: str | None = None, icon: str | None = None, icon_size=24, data=None, parent=None, tooltip=None):
        """Creates a new instance."""
        super().__init__(text=text, icon=icon, icon_size=icon_size, data=data, parent=parent, tooltip=tooltip)

    def keyPressEvent(self, event):
        """Handles key press events by ignoring them.

        :param event the key event to handle
        """


class QIconButton(QIconPushButton):
    def __init__(
        self,
        text: str | None = None,
        icon: str | None = None,
        icon_size=24,
        data=None,
        parent=None,
        tooltip=None,
        callback: Callable | None = None,
        callbackEx: Callable | None = None,
        checkable=False,
    ):
        super().__init__(
            text=text,
            icon=icon,
            icon_size=icon_size,
            data=data,
            parent=parent,
            tooltip=tooltip,
            callback=callback,
            callbackEx=callbackEx,
            checkable=checkable,
        )


class QReorderToolbar(QWidget):
    """re-order control up/down/bottom/top"""

    moveRequested = QtCore.Signal(str)  # move direction

    def __init__(self, index: int, count: int, hide=False, parent=None):
        """
        _summary_

        Arguments:
            index -- index of the current toolbar
            count -- max number of items that can move

        Keyword Arguments:
            hide -- true if the icon should hide when top or bottom (default: {False})
            parent -- parent widget (default: {None})
        """
        super().__init__(parent)

        self.setContentsMargins(0, 0, 0, 0)

        self.up_widget = QIconButton(data="up", icon="ph.caret-circle-up-light", tooltip="Move up")
        self.up_widget.clicked.connect(self._move)

        self.down_widget = QIconButton(data="down", icon="ph.caret-circle-down-light", tooltip="Move down")
        self.down_widget.clicked.connect(self._move)

        self.top_widget = QIconButton(data="top", icon="ph.caret-circle-double-up-light", tooltip="Move top")
        self.top_widget.clicked.connect(self._move)

        self.bottom_widget = QIconButton(
            data="bottom",
            icon="ph.caret-circle-double-down-light",
            tooltip="Move bottom",
        )
        self.bottom_widget.clicked.connect(self._move)

        self._index = index
        self._count = count
        self._hide = hide

        widgets = [
            self.up_widget,
            self.down_widget,
            self.top_widget,
            self.bottom_widget,
        ]
        _, layout = getHContainer(widgets)
        layout.setSpacing(0)

        self.setLayout(layout)

        self._update(index)

    def _update(self, index: int):
        self._index = index
        count = self._count
        up_enabled = index > 0
        down_enabled = index < count - 1
        top_enabled = index > 1
        bottom_enabled = index < count - 2
        if self._hide:
            # visible on/off
            self.up_widget.setVisible(up_enabled)
            self.top_widget.setVisible(top_enabled)
            self.down_widget.setVisible(down_enabled)
            self.bottom_widget.setVisible(bottom_enabled)
        else:
            # enable/disable instead
            self.up_widget.setEnabled(up_enabled)
            self.top_widget.setEnabled(top_enabled)
            self.down_widget.setEnabled(down_enabled)
            self.bottom_widget.setEnabled(bottom_enabled)

    @QtCore.Slot()
    def _move(self):
        widget = self.sender()
        direction = widget.data
        self.moveRequested.emit(direction)

    def setIndex(self, index: int):
        index = gremlin.util.clamp(index, 0, self._count - 1)
        if index != self._index:
            self._update(index)


class QDataLineEdit(QtWidgets.QLineEdit):
    """custom line edit to enhance features of the base QT class"""

    valueChanged = QtCore.Signal()  # fires when the text has changed AND we lost the focus if that option is selected
    textChanged = QtCore.Signal(str)  # fires when the text has changed (includes the text)
    lostFocus = QtCore.Signal()  # fires when the input looses focus
    enterPressed = QtCore.Signal()  # indicates the enter key was pressed
    escPressed = QtCore.Signal()  # indicates the esc key was pressed

    def __init__(
        self,
        text: str | None = None,
        data=None,
        parent=None,
        width: int = 200,
        callback: Callable | None = None,
        callbackEx: Callable | None = None,
        tooltip: str | None = None,
    ):
        super().__init__(parent=parent)
        assert callbackEx is None or isinstance(callbackEx, Callable), "callbackEx must be callable"
        self.setText(text)
        self._data = data
        self._text_changed = True
        self.setAlignment(Qt.AlignLeft)
        # self.setStyleSheet("QLineEdit{border: #8FBC8F;}")
        super().textChanged.connect(self._text_changed_cb)
        self.setMinimumWidth(width)
        self._trigger_on_focus_loss = True

        self._callback = callback
        self._callback_ex = callbackEx

        if tooltip:
            self.setToolTip(tooltip)

        self.installEventFilter(self)

    def eventFilter(self, watched, event):
        t = event.type()
        if t == QtCore.QEvent.Type.KeyPress:
            if event.key() == Qt.Key.Key_Return or event.key() == Qt.Key.Key_Enter:
                self.enterPressed.emit()
                return True  # eat it
            if event.key() == Qt.Key.Key_Escape:
                self.escPressed.emit()
                return True  # eat it

        return super().eventFilter(watched, event)

    def setTriggerOnFocusOnly(self, value: bool):
        self._trigger_on_focus_loss = value

    def triggerOnFocusOnly(self) -> bool:
        """true if the widget triggers value changed only on focus loss"""
        return self._trigger_on_focus_loss

    def _text_changed_cb(self):
        self._text_changed = True
        if not self._trigger_on_focus_loss:
            # trigger on any text change
            self.valueChanged.emit()
            self.textChanged.emit(self.text())
        if self._callback:
            self._callback(self.text())
        if self._callback_ex:
            self._callback_ex(self, self.text())

    def focusOutEvent(self, event):
        if self._text_changed:
            self.lostFocus.emit()
            self.valueChanged.emit()
            self.textChanged.emit(self.text())
        return super().focusOutEvent(event)

    def setText(self, value):
        """sets the text"""
        if value is not None and not isinstance(value, str):
            value = str(value)
            syslog.warning(f"QDataLineEdit: Value for setText is not a string: {value}, converting to string.")
        super().setText(value)
        if self.isReadOnly():
            self.home(True)  # move the cursor left to left align the box in readonly mode
            self.deselect()  # deselect the text selected by the home command

    @property
    def data(self):
        return self._data

    @data.setter
    def data(self, value):
        self._data = value


class QDataIPLineEdit(QDataLineEdit):
    """IP input text box"""

    def __init__(self, text=None, data=None, tooltip: str | None = None, callback: Callable | None = None, parent=None):
        super().__init__(text=text, data=data, tooltip=tooltip, callback=callback, parent=parent)
        regex = r"^(([0-9]|[1-9][0-9]|1[0-9]{2}|2[0-4][0-9]|25[0-5]).){3}([0-9]|[1-9][0-9]|1[0-9]{2}|2[0-4][0-9]|25[0-5])$"
        validator = QtGui.QRegularExpressionValidator(regex)
        self.setValidator(validator)


class QDataComboBox(QComboBox):
    """a combo box that has a data property to track an object associated with the checkbox"""

    def __init__(
        self,
        data=None,
        callback: Callable | None = None,
        callback_index: Callable | None = None,
        parent=None,
        wheel_enabled: bool | None = None,
        auto_adjust: bool = True,
        source: list[tuple] | None = None,
        value=None,
        tooltip: str | None = None,
        max_items=20,
        html_content: bool = False,
    ):
        """creates a combo box
        :param data: data object the widget carries
        :callback: callback handler when the index changes (optional) - callback(data) - returns the data for the selected row
        :callback_index: callback handler when the index changes (optional) - callback_index(index) - returns the index of the selected row
        :wheel_enabled: true if mouse wheel is enabled on the combo box
        :auto_adjust: true if the combo box autosizes to contents
        :source: optional, list of tuples (display, data) to populate the combo box with
        :value: optional, if source is provided, the default display value to select
        :items: optional, list of tuples (display, data) to populate the combo box with

        """
        if parent is None:
            parent = Buttons._default_parent
        super().__init__(parent)
        self._data = data
        self._wheel_enabled = gremlin.config.Configuration().dropdown_use_mouse_wheel if wheel_enabled is None else wheel_enabled
        self.installEventFilter(self)
        self.setStyleSheet("QComboBox { padding: 5px; }")
        self._callback = callback
        self._callback_index = callback_index

        self.setMaxVisibleItems(max_items)
        self.setStyleSheet("QComboBox { combobox-popup: 0; }")

        if source:
            # source is expected to be a list of tuples of display/data
            for item in source:
                if isinstance(item, tuple):
                    count = len(item)
                    match count:
                        case 3:
                            display, item, _ = item
                            self.addItem(display, item)
                        case 2:
                            display, item = item
                            self.addItem(display, item)
                        case 1:
                            self.addItem(item, item)
                else:
                    self.addItem(item, item)

            if value is not None:
                index = self.findData(value)
                if index != -1:
                    self.setCurrentIndex(index)

        if auto_adjust:
            self.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToContents)
            self.adjustSize()

        self.currentIndexChanged.connect(self._handle_callback)

        if tooltip:
            self.setToolTip(tooltip)

    def autoSize(self, min_width: int = 32, margin: int = 4):
        """forces the drowpdown to size to its contents"""
        # autosize the combo box
        count = self.count()
        if count:
            all_items = [self.itemText(i) for i in range(count)]
            max_width = max(get_text_width(text) for text in all_items)
            max_width = max(max_width, min_width)
            self.setFixedWidth(max_width + margin * 2)

    def _handle_callback(self):
        if self._callback:
            # send the data
            with QtCore.QSignalBlocker(self):
                self._callback(self.currentData())
        if self._callback_index:
            # send the index
            with QtCore.QSignalBlocker(self):
                self._callback_index(self.currentIndex())

    def setCallback(self, callback):
        self._callback = callback

    def eventFilter(self, widget, event):

        if not self._wheel_enabled:
            t = event.type()
            if t == QtCore.QEvent.Type.Wheel and not gremlin.event_handler.EventListener().get_shifted_state():
                return True  # skip the event
        return super().eventFilter(widget, event)

    def setWheelEnabled(self, value: bool):
        """enables/disables the wheel function to change"""
        self._wheel_enabled = value

    @property
    def data(self):
        return self._data

    @data.setter
    def data(self, value):
        self._data = value

    def setWidthToContent(self, min_width=50):
        """updates the width of the combo box to its contents as autosize often does not work"""
        count = 0
        for i in range(self.count()):
            item_text = self.itemText(i)
            count = max(count, len(item_text))

        width = get_char_width(count + 4)
        width = max(width, min_width)
        self.setMaximumWidth(width)


class HtmlItemDelegate(QStyledItemDelegate):
    """a custom delegate that renders HTML content in combo box and list items"""

    def paint(self, painter, option, index):
        # Get HTML text from display role
        html_text = index.data(Qt.DisplayRole)

        if not html_text:
            super().paint(painter, option, index)
            return

        doc = QTextDocument()
        doc.setHtml(html_text)

        painter.save()

        # Draw background for selected items
        if option.state & QtWidgets.QStyle.State_Selected:
            painter.fillRect(option.rect, option.palette.highlight())

        painter.translate(option.rect.left() + 2, option.rect.top() + 2)
        doc.drawContents(painter)
        painter.restore()

    def sizeHint(self, option, index):
        # Get HTML text from display role
        html_text = index.data(Qt.DisplayRole)

        if not html_text:
            return super().sizeHint(option, index)

        doc = QTextDocument()
        doc.setHtml(html_text)
        # Add padding to height and width
        return QSize(int(doc.idealWidth()) + 4, int(doc.size().height()) + 4)


class QHtmlDataComboBox(QDataComboBox):
    """a custom combo box with HTML content rendering support"""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Apply HTML delegate
        delegate = HtmlItemDelegate()
        self.setItemDelegate(delegate)
        view = self.view()
        if view:
            view.setItemDelegate(delegate)

    def addItem(self, *args, **kwargs):
        """override addItem to handle HTML content - stores HTML version for rendering
        Supports: addItem(text), addItem(icon, text), addItem(text, userData), addItem(icon, text, userData)
        """
        from PySide6.QtGui import QIcon

        # Determine which variant was called and extract text
        text = None
        user_data = None
        icon = None

        if len(args) == 1:
            # addItem(text)
            text = args[0]
        elif len(args) == 2:
            # Could be addItem(icon, text) or addItem(text, userData)
            first_arg = args[0]
            if isinstance(first_arg, QIcon):
                # addItem(icon, text)
                icon = first_arg
                text = args[1]
            else:
                # addItem(text, userData)
                text = first_arg
                user_data = args[1]
        elif len(args) == 3:
            # addItem(icon, text, userData)
            icon = args[0]
            text = args[1]
            user_data = args[2]
        else:
            # Fallback for any other cases
            super().addItem(*args, **kwargs)
            return

        # Handle HTML content - store the HTML as display text
        if text and isinstance(text, str) and "<" in text:
            # Call parent with HTML text as-is
            if icon is not None:
                if user_data is not None:
                    super(QDataComboBox, self).addItem(icon, text, user_data)
                else:
                    super(QDataComboBox, self).addItem(icon, text)
            else:
                if user_data is not None:
                    super(QDataComboBox, self).addItem(text, user_data)
                else:
                    super(QDataComboBox, self).addItem(text)
        else:
            # No HTML content, just pass through to parent
            super().addItem(*args, **kwargs)

    def insertItem(self, index: int, *args, **kwargs):
        """override insertItem to handle HTML content
        Supports: insertItem(index, text), insertItem(index, icon, text), insertItem(index, text, userData), insertItem(index, icon, text, userData)
        """
        from PySide6.QtGui import QIcon

        # Determine which variant was called and extract text
        text = None
        user_data = None
        icon = None

        if len(args) == 1:
            # insertItem(index, text)
            text = args[0]
        elif len(args) == 2:
            # Could be insertItem(index, icon, text) or insertItem(index, text, userData)
            first_arg = args[0]
            if isinstance(first_arg, QIcon):
                # insertItem(index, icon, text)
                icon = first_arg
                text = args[1]
            else:
                # insertItem(index, text, userData)
                text = first_arg
                user_data = args[1]
        elif len(args) == 3:
            # insertItem(index, icon, text, userData)
            icon = args[0]
            text = args[1]
            user_data = args[2]
        else:
            # Fallback for any other cases
            super().insertItem(index, *args, **kwargs)
            return

        # Handle HTML content - store the HTML as display text
        if text and isinstance(text, str) and "<" in text:
            # Call parent with HTML text as-is
            if icon is not None:
                if user_data is not None:
                    super(QDataComboBox, self).insertItem(index, icon, text, user_data)
                else:
                    super(QDataComboBox, self).insertItem(index, icon, text)
            else:
                if user_data is not None:
                    super(QDataComboBox, self).insertItem(index, text, user_data)
                else:
                    super(QDataComboBox, self).insertItem(index, text)
        else:
            # No HTML content, just pass through to parent
            super().insertItem(index, *args, **kwargs)

    def showPopup(self):
        """override to ensure delegate is applied when popup is shown"""
        super().showPopup()
        view = self.view()
        if view and not isinstance(view.itemDelegate(), HtmlItemDelegate):
            delegate = HtmlItemDelegate()
            view.setItemDelegate(delegate)

    def sizeHint(self):
        """override to return proper size for HTML content display"""
        current_index = self.currentIndex()
        if current_index < 0:
            return super().sizeHint()

        html_text = self.model().data(self.model().index(current_index, 0), Qt.DisplayRole)
        if not html_text or "<" not in html_text:
            return super().sizeHint()

        # Create a QTextDocument to calculate the required size
        doc = QTextDocument()
        doc.setHtml(html_text)
        doc.setTextWidth(self.width() - 20 if self.width() > 20 else 200)

        # Return size with padding
        height = max(int(doc.size().height()) + 8, super().sizeHint().height())
        width = max(int(doc.idealWidth()) + 20, super().sizeHint().width())
        return QtCore.QSize(width, height)

    def paintEvent(self, event):
        """override to render HTML in the combo box display area"""
        # Get the HTML text for the current item
        current_index = self.currentIndex()
        if current_index < 0:
            super().paintEvent(event)
            return

        html_text = self.model().data(self.model().index(current_index, 0), Qt.DisplayRole)
        if not html_text or "<" not in html_text:
            super().paintEvent(event)
            return

        # Use custom painting for HTML
        painter = QtGui.QPainter(self)
        option = QtWidgets.QStyleOptionComboBox()
        self.initStyleOption(option)

        # Create a QTextDocument to render HTML
        doc = QTextDocument()
        doc.setHtml(html_text)
        doc.setTextWidth(self.width() - 20)

        # Paint the background and frame
        self.style().drawComplexControl(QtWidgets.QStyle.CC_ComboBox, option, painter, self)

        # Paint the text
        painter.save()
        painter.translate(option.rect.left() + 5, option.rect.top() + 2)
        doc.drawContents(painter)
        painter.restore()
        painter.end()


class QLimitedComboBox(QDataComboBox):
    """a row limited combo box"""

    def __init__(self, data=None, parent=None):
        super().__init__(data, parent)
        self.setMaxVisibleItems(20)
        self.setStyleSheet("QComboBox { combobox-popup: 0; }")


class QLabel(QtWidgets.QLabel):
    """styled label widget"""

    def __init__(self, text, parent=None):
        super().__init__(text, parent)
        self.setStyleSheet("background: none;")


class QHatSelectorComboBox(QDataComboBox):
    """a combo box for hat directions"""

    valueChanged = QtCore.Signal(HatDirection)  # fires when a value is selected

    def __init__(
        self,
        value: HatDirection = HatDirection.Center,
        callback=None,
        tooltip=None,
        data=None,
        parent=None,
    ):
        import vjoy.vjoy

        super().__init__(data, callback=callback, parent=parent)

        self._direction = HatDirection.Center
        _prefix = "dark_" if gremlin.shared_state.is_dark_theme else ""

        for position in HatDirection:
            icon = load_icon(vjoy.vjoy.Hat.direction_to_icon[position.value])

            self.addItem(
                icon,
                HatDirection.to_display_name(position),
                HatDirection.to_enum(position),
            )

        if value:
            index = self.findData(value)
            if index != -1:
                self.setCurrentIndex(index)

        if tooltip:
            self.setToolTip(tooltip)

        self.currentIndexChanged.connect(self._update_value)

    @property
    def direction(self) -> str:
        """direction selected"""
        return self.currentData(self.currentIndex())

    @property
    def value(self):
        """direction as a tuple"""
        direction = HatDirection.to_enum(self.currentData(self.currentIndex()))
        return direction.value

    def setValue(self, value, emit=False):
        """sets the value as a tuple"""

        with QtCore.QSignalBlocker(self):
            if isinstance(value, tuple):
                value = HatDirection(value)
            elif isinstance(value, str):
                value = HatDirection.to_enum(value)
            index = self.findData(value)
            if index != -1:
                self.setCurrentIndex(index)

        if emit:
            self._update_value()

    @QtCore.Slot()
    def _update_value(self):
        """index changed"""
        self.valueChanged.emit(self.currentData())


class QPathLineItem(QWidget):
    """An editable text input line with a file selector button"""

    open = QtCore.Signal(object)  # event that fires when the open button is clicked, and passes the control
    pathChanged = QtCore.Signal(object, str)  # fires when the line item changes

    IconSize = QtCore.QSize(16, 16)

    def __init__(
        self,
        header=None,
        text=None,
        data=None,
        dir_mode=False,
        parent=None,
        open_tooltip_text="Browse",
        callback=None,
        callback_open=None,
        button_label="...",
        empty_path=None,
    ):
        """
        displays the path to a file or a folder
        :param: header - the header text
        :param: text - the default content
        :data: optional data parameters
        :dir_mode: true if the entry is a folder, false if it's a file
        :param empty_path: optional fallback path shown when the entry is blank

        """
        super().__init__(parent)

        self._text = text
        self._header = header
        self._dir_mode = dir_mode
        self._empty_path = empty_path

        self._file_widget = QtWidgets.QLineEdit()
        if empty_path is not None:
            self._file_widget.setPlaceholderText(empty_path)
        self._file_widget.installEventFilter(self)
        self._file_widget.returnPressed.connect(self._open_button_cb)  # open the dialog on enter
        self._file_widget.setText(text)
        self._file_widget.textChanged.connect(self._file_changed)
        self._open_button = None
        if button_label:
            self._open_button = QtWidgets.QPushButton(button_label)
            if button_label == "...":
                self._open_button.setMaximumWidth(20)
            self._open_button.clicked.connect(self._open_button_cb)
            if open_tooltip_text:
                self._open_button.setToolTip(open_tooltip_text)

        self._icon_widget = QtWidgets.QLabel()
        self._icon_widget.setMaximumWidth(20)
        self._layout = QtWidgets.QHBoxLayout()

        if header:
            self._header_widget = QtWidgets.QLabel(header)
            self._layout.addWidget(self._header_widget)

        self._layout.addWidget(self._icon_widget)
        self._layout.addWidget(self._file_widget)
        if self._open_button:
            self._layout.addWidget(self._open_button)
        self._layout.setContentsMargins(0, 0, 0, 0)

        self._data = data
        self._callback = callback
        self._callback_open = callback_open
        self.pathChanged.connect(self._handle_path_changed)
        self.open.connect(self._handle_open)

        self._file_changed()

        self.setLayout(self._layout)

    @property
    def header_width(self):
        return self._header_widget.frameGeometry().width()

    @header_width.setter
    def header_width(self, value):
        self._header_widget.setMaximumWidth(value)
        self._header_widget.setMinimumWidth(value)

    @QtCore.Slot(object, str)
    def _handle_path_changed(self, widget, value: str):
        if self._callback:
            self._callback(widget, value)

    @QtCore.Slot(object)
    def _handle_open(self, widget):
        if self._callback_open:
            self._callback_open(widget)

    def _open_button_cb(self):
        self.open.emit(self)

    def eventFilter(self, widget, event):
        t = event.type()
        if t == QtCore.QEvent.Type.FocusOut:
            new_text = self._file_widget.text()
            if self._text != new_text:
                self._text = new_text
                self.pathChanged.emit(self, self._text)
        return super().eventFilter(widget, event)

    def _setIcon(self, icon_path=None, use_qta=True, color=None):
        """sets the icon of the label, pass a blank or None path to clear the icon"""
        if icon_path:
            if use_qta:
                try:
                    if color:
                        pixmap = qta.icon(icon_path, color=color).pixmap(self.IconSize)
                    else:
                        pixmap = qta.icon(icon_path).pixmap(self.IconSize)
                except Exception:
                    icon = gremlin.util.get_generic_icon()
                    pixmap = icon.pixmap(self.IconSize)
                    syslog.error(f"ICON: (QpathLineItem _setIcon) QTA reported load error for [{icon_path}] color [{color}], using generic icon")
                    syslog.error(traceback.format_exc())
            else:
                pixmap = load_pixmap(icon_path) if icon_path else None
        else:
            pixmap = None
        if pixmap:
            pixmap = pixmap.scaled(QPathLineItem.IconSize, QtCore.Qt.AspectRatioMode.KeepAspectRatio)
            self._icon_widget.setPixmap(pixmap)
        else:
            # clear the pixmap
            self._icon_widget.setPixmap(QtGui.QPixmap())

    def setText(self, text=None):
        """sets the text of the label"""
        with QtCore.QSignalBlocker(self._file_widget):
            if text:
                self._text = text
                self._file_widget.setText(text)
            else:
                self._text = ""
                self._file_widget.setText("")
        self._file_changed()

    def text(self):
        return self._text

    def showIcon(self):
        """hides the icon"""
        self._icon_widget.setVisible(True)

    def hideIcon(self):
        """shows the icon"""
        self._icon_widget.setVisible(False)

    def _file_changed(self):
        fname = self._file_widget.text()
        path = self._empty_path if self._empty_path is not None and not fname.strip() else fname
        valid = os.path.isdir(path) if self._dir_mode else os.path.isfile(path)
        if valid:
            self._setIcon("mdi.checkbox-marked-outline", color=Color().activeColor())
        else:
            self._setIcon("fa6s.circle-exclamation", color=Color().warningColor())
        self._text = fname
        self.pathChanged.emit(self, self._text)

    @property
    def valid(self):
        """true if the file exists"""
        return os.path.isfile(self._text)

    @property
    def data(self):
        """object reference for this widget"""
        return self._data

    @data.setter
    def data(self, value):
        self._data = value


class QProgressBar(QWidget):
    """visualizes a vertical or horizontal progress bar

    supports multiple values if the value is an iterating type like tuple or list.
    colors are also multiple values and will round robin if the number of colors is less than the number of values.

    values can be assigned as single float, or a list of values, displayed in sequence on the progress bar.
    if the value is None, the progress bar adds a blank bar.  The number of bars always matches however may values are entered

    Colors are assigned in roundrobin fashion for the next bar if the number of colors given is less than the numbers of bars to display

    """

    valueChanged = QtCore.Signal()  # fires when the value changes (and widget is not in readonly mode)
    sizeChanged = QtCore.Signal()  # fires when the number of rows in the progress bar changes

    def __init__(
        self,
        orientation: Qt.Orientation = Qt.Orientation.Vertical,
        value: float = 0,
        min: float = -1.0,
        max: float = 1.0,
        readonly: bool = True,
        step: float = 0.1,
        data=None,
        parent=None,
        **kwargs,
    ):
        super().__init__(parent=parent, **kwargs)
        self.parent = parent
        self.config = gremlin.config.Configuration()
        if orientation == Qt.Orientation.Vertical:
            self._desired_width = 10
            self._desired_height = 100

        else:
            self._desired_width = 100
            self._desired_height = 10

        self._valid = True  # true until the widget is no longer valid from Shibokent due to QT GC
        self._value = None
        self._orientation = orientation
        self._step = step
        self.setReadOnly(readonly)

        self._data = data
        self._percent = {}  # percent valuess of the progress bar by value index
        self._colors = {}  # color gradient assigned to a specific channel
        self._row_count = 1  # display rows by default
        self._last_percent_signature = None
        self._last_colors_signature = None
        self._pending_value = None
        self._render_timer = QtCore.QTimer(self)
        self._render_timer.setSingleShot(True)
        self._render_timer.timeout.connect(self._flush_pending_value_ui)

        self._start_color = {}  # color for each value band (start gradient)
        self._end_color = {}  # color for each value band (end gradient)

        # self.setMinimumSize(self.sizeHint())
        # self.setMaximumSize(self.sizeHint())

        self._background_color = Color().actionBackgroundColor()
        self._border_color = Color().selectBorderColor()

        pairs = Color().ChannelColors()
        for index, (c1, c2) in enumerate(pairs):
            # channel gradients
            self._start_color[index] = c1
            self._end_color[index] = c2

        self._sub_color_start = c1
        self._sub_color_end = c2

        self.setRange(min, max)
        self.setFocusPolicy(Qt.FocusPolicy.WheelFocus)
        self.installEventFilter(self)

        self._update_cursor()

        if value is not None:
            self._set_value_ui(value)

    def _update_cursor(self):
        """updates the cursor based on the readonly state"""
        if self._readOnly:
            self.setCursor(QtCore.Qt.CursorShape.ArrowCursor)
        else:
            self.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)

    @property
    def valid(self) -> bool:
        return self._valid

    def _update_tooltip(self, value):
        """updates the tooltip for the repeater"""

        stub = None
        if isinstance(value, gremlin.event_handler.AxisValues):
            # calibration data
            stub = f"Value: {value.actual:0.3f} [{self._to_percent(value.actual):0.2f}%]"
            if value.raw is not None and value.actual != value.raw:
                stub += f"\nRaw: {value.raw:0.3f} [{self._to_percent(value.raw):0.2f}%]"
            if value.calibrated is not None:
                stub += f"\nCalibrated: {value.calibrated:0.3f} [{self._to_percent(value.calibrated):0.2f}%]"
            if value.curved is not None:
                stub += f"\nCurved: {value.curved:0.3f} [{self._to_percent(value.curved):0.2f}%]"
        else:
            if value is not None:
                if isinstance(value, list):
                    stub = f"Value: {value[0]:0.3f} [{self._to_percent(value[0]):0.2f}%]"
                else:
                    stub = f"Value: {value:0.3f} [{self._to_percent(value):0.2f}%]"

        self.setToolTip(stub)

    def _to_percent(self, value):
        return gremlin.util.scale_to_range(value, target_min=0, target_max=100)

    @property
    def data(self):
        return self._data

    @data.setter
    def data(self, value):
        self._data = value

    def setReadOnly(self, value: bool):
        """sets the widget as readonly"""
        self._readOnly = value
        if value:
            self.installEventFilter(self)
        else:
            self.removeEventFilter(self)
        self._update_cursor()

    def isReadOnly(self):
        return self._readOnly

    def value(self):
        return self._value

    def handle_wheel_event(self, event):
        """handles the mouse wheel event"""
        if self._readOnly:
            return True  # cannot change the value if readonly
        v = self._value
        if v is not None:
            # keyboard shifted state
            eh = gremlin.event_handler.EventListener()
            is_shifted = eh.get_shifted_state()
            is_control = eh.get_control_state()
            if is_control and is_shifted:
                # double slow
                factor = 0.01
            elif is_control:
                # fast
                factor = 1.5
            elif is_shifted:
                # slow
                factor = 0.1
            else:
                # normal
                factor = 1.0

            if event.angleDelta().y() > 0:
                # up
                v += self._step * factor
            else:
                # down
                v -= self._step * factor

            v = gremlin.util.clamp(v, self._min_range, self._max_range)
            self.setValue(v)
            self.valueChanged.emit()

    def eventFilter(self, widget, event):

        t = event.type()
        if t == QtCore.QEvent.Type.Wheel:
            # handle wheel up/down change
            # syslog.info("PB: wheel!")
            if self._readOnly:
                return True  # cannot change the value if readonly
            v = self._value
            if v is not None:
                # keyboard shifted state
                eh = gremlin.event_handler.EventListener()
                is_shifted = eh.get_shifted_state()
                is_control = eh.get_control_state()
                if is_control and is_shifted:
                    # double slow
                    factor = 0.01
                elif is_control:
                    # fast
                    factor = 1.5
                elif is_shifted:
                    # slow
                    factor = 0.1
                else:
                    # normal
                    factor = 1.0

                if event.angleDelta().y() > 0:
                    # up
                    v += self._step * factor
                else:
                    # down
                    v -= self._step * factor

                v = gremlin.util.clamp(v, self._min_range, self._max_range)
                self.setValue(v)
                self.valueChanged.emit()
                return True  # indicate handled
        elif t == QtCore.QEvent.Type.MouseButtonDblClick:
            # set to 0 on double click
            if self._value != 0:
                self.setValue(0.0)
                self.valueChanged.emit()
            return True  # indicate handled
        return False  # not handled

    @property
    def channels(self) -> int:
        """returns the number of channels based on the last data set"""
        if self._percent:
            return len(self._percent)
        return 1

    @property
    def channelHeight(self) -> int:
        """height in pixels of a single channel"""
        return self._desired_height if self._orientation == Qt.Orientation.Horizontal else self._desired_width

    @property
    def backgroundColor(self):
        return self._background_color

    @backgroundColor.setter
    def backgroundColor(self, value):
        self._background_color = value
        try:
            self.update()
        except Exception:
            pass

    @property
    def borderColor(self):
        return self._border_color

    @borderColor.setter
    def borderColor(self, value):
        self._border_color = value
        try:
            self.update()
        except Exception:
            pass

    @property
    def gradientStartColor(self):
        if len(self._start_color) > 1:
            return [c for c in self._start_color.values()]
        return self._start_color[0]

    @gradientStartColor.setter
    def gradientStartColor(self, value):
        self._start_color.clear()
        if hasattr(value, "__iter__"):
            for index, color in enumerate(value):
                self._start_color[index] = QtGui.QColor(color)
        else:
            self._start_color[0] = QtGui.QColor(value)

        if Shiboken.isValid(self):
            self.update()

    @property
    def isMulti(self) -> bool:
        """true if the input has multiple values to display"""
        return hasattr(self._value, "__iter__")

    @property
    def gradientEndColor(self):
        if len(self._end_color) > 1:
            return [c for c in self._end_color.values()]
        return self._end_color[0]

    @gradientEndColor.setter
    def gradientEndColor(self, value):
        self._gradient_end_color = value
        self._end_color.clear()
        if hasattr(value, "__iter__"):
            for index, color in enumerate(value):
                self._end_color[index] = QtGui.QColor(color)
        else:
            self._end_color[0] = QtGui.QColor(value)

        if Shiboken.isValid(self):
            self.update()  # repaint

    @property
    def gradientSubStartColor(self):
        return self._sub_color_start

    @gradientSubStartColor.setter
    def gradientSubStartColor(self, value: str):
        self._sub_color_start = value
        if Shiboken.isValid(self):
            self.update()

    @property
    def gradientSubEndColor(self):
        return self._sub_color_start

    @gradientSubEndColor.setter
    def gradientSubEndColor(self, value: str):
        self._sub_color_end = value
        if Shiboken.isValid(self):
            self.update()

    def sizeHint(self) -> QtCore.QSize:
        """desired widget size"""
        count = self._row_count
        size = super().sizeHint()

        if count:
            if self._orientation == Qt.Orientation.Vertical:
                w = self._desired_width * count
                h = self._desired_height
            else:
                w = self._desired_width
                h = self._desired_height * count
        size = QtCore.QSize(w, h)
        return size

    def setRange(self, min: float, max: float):
        if min > max:
            min, max = max, min
        self._min_range = min
        self._max_range = max
        self._update_value()

    @staticmethod
    def _normalize_value_key(value):
        return _normalize_axis_value_key(value)

    def setValue(self, value: float | list):
        if value is not None:
            gremlin.util.InvokeUiMethod(self._queue_value_ui, value)

    def _queue_value_ui(self, value):
        assert gremlin.util.is_ui_thread(), "must be on ui thread"
        if not Shiboken.isValid(self):
            self._valid = False
            return

        if value is None:
            return

        if self._value is not None and self._normalize_value_key(value) == self._normalize_value_key(self._value):
            return

        self._pending_value = value
        if not self._render_timer.isActive():
            self._render_timer.start(0)

    def _flush_pending_value_ui(self):
        value = self._pending_value
        self._pending_value = None
        if value is not None:
            self._set_value_ui(value)

    def _set_value_ui(self, value):
        import gremlin.event_handler

        assert gremlin.util.is_ui_thread(), "must be on ui thread"
        if not Shiboken.isValid(self):
            self._valid = False
            return

        if self._value is not None and self._normalize_value_key(value) == self._normalize_value_key(self._value):
            return

        if isinstance(value, gremlin.event_handler.AxisValues):
            # axisvalue object
            if not self.config.splitJoystickRepeater:
                # hide split data
                value = value.actual

            else:
                # show split data
                value = value.toList()

            self._value = value
        elif hasattr(value, "__iter__"):
            # count non null entries
            # syslog.info(f"ProgressBar: {value}")
            if value[0] is not None:
                count = sum(1 for item in value if item is not None)
                if count == 1:
                    self._value = value[0]  # use the first value only
                else:
                    values = value
                    # remove the last values if NULL
                    while values and values[-1] is None:
                        values.pop()
                    self._value = values  # use all values
            else:
                self._value = value  # use the whole list
        else:
            self._value = value
        self._update_value_ui()

    def Value(self) -> float:
        return self._value

    def _update_value(self):
        gremlin.util.InvokeUiMethod(self._update_value_ui)

    def _update_value_ui(self):
        assert gremlin.util.is_ui_thread(), "must be on ui thread"

        if hasattr(self._value, "__iter__"):
            # count how many are not None
            values = self._value
        else:
            values = [self._value]

        new_percent = {}
        new_colors = {}
        start_index = 0
        end_index = 0
        index = 0
        for value in values:
            bump_start = True
            bump_end = True
            c1 = self._start_color[start_index]
            c2 = self._end_color[end_index]
            if value is None:
                new_percent[index] = None
            else:
                if hasattr(value, "__iter__"):
                    # sublist of values, like merged data
                    subvalues = value
                    if self._sub_color_start:
                        c1 = self._sub_color_start
                        bump_start = False
                    if self._sub_color_end:
                        c2 = self._sub_color_end
                        bump_end = False
                else:
                    subvalues = [value]
                for value in subvalues:
                    new_percent[index] = gremlin.util.scale_to_range(
                        value,
                        source_min=self._min_range,
                        source_max=self._max_range,
                        target_min=0.0,
                        target_max=1.0,
                    )
                    new_colors[index] = (c1, c2)

                    # round robin the colors
                    if bump_start:
                        start_index += 1
                        if start_index not in self._start_color:
                            start_index = 0

                    if bump_end:
                        end_index += 1
                        if end_index not in self._end_color:
                            end_index = 0

                    # next channel
                    index += 1

        percent_signature = tuple(new_percent.items())
        colors_signature = tuple(new_colors.items())
        changed = percent_signature != self._last_percent_signature or colors_signature != self._last_colors_signature

        self._percent = new_percent
        self._colors = new_colors

        count = len(self._percent)
        if count != self._row_count:
            self._row_count = count
            self.updateGeometry()
            self.sizeChanged.emit()
        elif changed:
            self.updateGeometry()

        if changed:
            self._last_percent_signature = percent_signature
            self._last_colors_signature = colors_signature
            self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)

        count = len(self._percent)  # how many bars to display
        if count:
            # something to paint
            x = 0
            y = 0
            r = 0  # radius
            w = self._desired_width  # width of one bar
            h = self._desired_height  # height of one bar

            is_vertical = self._orientation == Qt.Orientation.Vertical

            mw = w * count if is_vertical else w
            mh = h if is_vertical else h * count

            backgroundBrush = QBrush(self._background_color)
            borderPen = QtGui.QPen(QtGui.QColor(self._border_color))
            borderPen.setWidth(1)

            # draw bar background
            painter.setPen(borderPen)
            painter.setBrush(backgroundBrush)

            painter.drawRoundedRect(x, y, mw, mh, r, r)

            for index, percent in enumerate(self._percent.values()):
                if index not in self._colors:
                    # default colors if none found
                    c1, c2 = Color().ChannelColors()[0]
                else:
                    c1, c2 = self._colors[index]
                if is_vertical:
                    gradient = QLinearGradient(QPoint(x, y), QPoint(w, h))

                    gradient.setColorAt(0, c1)
                    gradient.setColorAt(1, c2)
                    painter.setBrush(gradient)
                    if percent is None:
                        v = 0
                    else:
                        v = int(h * (1.0 - percent))  # start from the bottom

                    painter.drawRoundedRect(x, y + v, w, h, r, r)
                    x += w  # next band
                else:
                    # horizontal
                    gradient = QLinearGradient(QPoint(x, y), QPoint(w, h))
                    gradient.setColorAt(0, c1)
                    gradient.setColorAt(1, c2)
                    painter.setBrush(gradient)
                    if percent is None:
                        v = 0
                    else:
                        v = int(w * percent)
                    painter.drawRoundedRect(x, y, x + v, h, r, r)
                    y += h  # next band

        painter.end()

        # syslog.info("progress paint end")

        # syslog.info(f"X: {x} y: {y} w: {w} h: {h} v:{v} value: {self._percent:0.3f}")


def _normalize_axis_value_key(value):
    import gremlin.event_handler

    if value is None:
        return None
    if isinstance(value, gremlin.event_handler.AxisValues):
        return tuple(value.toList(strip=False))
    if isinstance(value, (list, tuple)):
        return tuple(value)
    return value


_hook_registry = {}  # registers hook list [hook_id]


class QJoystickListener:
    def __init__(
        self,
        input_item=None,
        callback: Callable | None = None,
        description: str = "JoystickListener",
        source: EventSourceType = EventSourceType.Any,
        **kwargs,
    ):
        """creates a joystick axis visual repeater
        :param device_guid: optional, device GUID of the joystick
        :param input_id: optional if device guid not provided, required if provided, input_id of the axis to monitor
        :param callback: optiona, value callback, should return values and gets the axis event  callback(event) -> values : float | list[float)
        :param description: optional description for the widget
        """

        super().__init__()  # forward any unused args

        assert isinstance(callback, Callable) if callback is not None else True, "invalid callback"
        self.id = gremlin.util.get_guid()  # unique ID of this widget
        self._input_item: gremlin.input_item.InputItem = None
        self._device_guid: dinput.GUID = None
        self._input_type: InputType = None
        self._input_id: int | object = None
        self._connected: bool = False
        self._callback: Callable = callback
        self._description = description
        self._connected = False  # tracks connectivity to the event
        self._event_source = EventSourceType.Any if source == EventSourceType.notSet else source

        if input_item is not None:
            self.setInputItem(input_item, description)

    @property
    def device_guid(self) -> dinput.GUID:
        return self._device_guid

    @property
    def input_type(self) -> InputType:
        return self._input_type

    @property
    def input_id(self) -> int | object:
        return self._input_id

    @property
    def connected(self) -> bool:
        """true if listening to events"""
        return self._connected

    def setInputItem(self, input_item, description: str = "JoystickListener"):
        """sets hook data based on the input item"""
        if self._input_item != input_item:
            assert isinstance(input_item, gremlin.input_item.InputItem) if input_item is not None else True, "invalid input item"
            self._disconnect()  # disconnect old input
            input_type = input_item.getOverrideInputType()
            self.setInput(
                device_guid=input_item.device_guid,
                input_type=input_type,
                input_id=input_item.input_id,
                description=description,
            )

    def setInput(self, device_guid: dinput.GUID, input_type: InputType, input_id, description: str = "JoystickListener"):
        """sets hook data based on specific input"""
        if device_guid != self._device_guid or input_type != self._input_type or input_id != self._input_id:
            self._disconnect()
            if device_guid is not None and not isinstance(device_guid, dinput.GUID):
                device_guid = gremlin.util.to_guid(device_guid)
                assert isinstance(device_guid, dinput.GUID), "invalid device guid"

            self._device_guid = device_guid
            self._input_id = input_id
            self._input_type = input_type
            self._description = description
            self._input_source = None
            self._connect()

    def hook(self, input_item, description=None):
        """hooks an input item"""
        self._description = description or f"repeater (button): [{input_item.display_name}]"
        self.setInputItem(input_item)

    def hookDevice(self, hook_id, device_guid: dinput.GUID, input_type: InputType, input_id, description: str | None = None):
        """hooks a device input"""
        self._description = description or f"repeater (button): [{hook_id}]"
        self.setInput(device_guid=device_guid, input_type=input_type, input_id=input_id, description=description)

    def unhookDevice(self):
        """unhooks a device input"""
        self._disconnect()

    def unhook(self):
        self._disconnect()

    def _connect(self):
        """connect axis updates"""
        if not self._connected and self._device_guid is not None and self._input_id is not None and self._input_type is not None:
            verbose = gremlin.config.Configuration().verbose_mode_ui_level(2)
            jp = gremlin.event_handler.JoystickEventProcessor()
            jp.registerListenerUICallback(
                self._device_guid,
                self._input_type,
                self._input_id,
                self._callback,
                CallbackMode.Edit,
                source=self._event_source,
            )
            # direct to UI thread as these updates are on the UI thread
            self._connected = True
            device = gremlin.joystick_handling.getDevice(self._device_guid)
            if verbose:
                syslog.info(f"Repeater: connect: [{self._description}] [{self.id}] device: [{device.name}] axis: [{self._input_id}]")

    def _disconnect(self):
        if self._connected:
            verbose = gremlin.config.Configuration().verbose_mode_ui_level(2)
            jp = gremlin.event_handler.JoystickEventProcessor()
            jp.unregisterListenerUICallback(self._device_guid, self._input_type, self._input_id, self._callback)
            device = gremlin.joystick_handling.getDevice(self._device_guid)
            if verbose:
                syslog.info(f"Repeater: disconnect: [{self._description}] [{self.id}] device: [{device.name}] axis: [{self._input_id}]")
            self._connected = False

    def _cleanup_ui(self):
        # called when cleaning up - disconnect hooks
        self._disconnect()


class QAxisRepeaterProgressbar(QProgressBar, QJoystickListener):
    """axis repeater - shows a device axis and changes on live input"""

    def __init__(
        self,
        input_item=None,
        values: float | list[float] | None = None,
        callback: Callable | None = None,
        state_change_callback: Callable | None = None,
        description: str = "AxisRepeater",
        source: EventSourceType = EventSourceType.Any,
    ):
        """creates a joystick axis visual repeater
        :param device_guid: optional, device GUID of the joystick
        :param input_id: optional if device guid not provided, required if provided, input_id of the axis to monitor
        :param callback: optional, get values callback, should return and AxisValues object, the callback if provided gets the event passed as a parameter  callback(event:Event) -> values : AxisValues
        :param description: optional description for the widget
        """

        super().__init__(
            orientation=Qt.Orientation.Horizontal,
            callback=self._handle_update_ui,
            description=description,
            source=source,
        )

        self._state_change_callback = state_change_callback

        self._get_values_callback = callback
        if values is not None:
            self._set_value_ui(values)

        # QWidget invokes the listener mixin before its C++ object is valid.
        # Register only after construction so the deleted-owner guard accepts us.
        if input_item is not None:
            self.setInputItem(input_item, description)

    def _handle_update_ui(self, event: gremlin.event_handler.Event):
        """handles joystick event"""
        assert self._device_guid is not None and self._input_id is not None, "should not be connected if no inputs"
        assert gremlin.util.is_ui_thread()
        assert event.is_axis, "handler should not be called if the event is not an axis event"

        verbose = gremlin.config.Configuration().verbose_mode_ui_level(2)
        if verbose:
            device = gremlin.joystick_handling.getDevice(self._device_guid)
            syslog.info(
                f"Axis Repeater: event received: instance  [{self._description}] [{self.id}] device: [{device.name}] axis: [{self._input_id}] value: {event.value:0.3f} visible: {self.isVisible()}"
            )

        if self._get_values_callback:
            # get the values via the custom callback
            values = self._get_values_callback(event)
            if values is None:
                # do not update
                return
            else:
                assert isinstance(values, gremlin.event_handler.AxisValues), "invalid values - expecting AxisValues()"

        else:
            # parse the event
            values = gremlin.event_handler.AxisValues(event.value)
            extra_data = event.extra_data
            if extra_data:
                values.raw = event.raw_value
                if extra_data.get("calibrated"):
                    # has calibration data
                    values.calibrated = extra_data["calibrated_value"]

                if extra_data.get("curved"):
                    # has a curve applied
                    values.curved = event.curve_value

        if self._state_change_callback:
            self._state_change_callback(values)

        if self._value is not None and self._normalize_value_key(values) == self._normalize_value_key(self._value):
            return

        self._set_value_ui(values)

    def triggerUpdate(self):
        """update the widget"""
        if self._device_guid is None or self._input_id is None:
            return
        gremlin.util.InvokeUiMethod(self._trigger_update_ui)

    def _trigger_update_ui(self):
        import gremlin.event_handler
        import gremlin.joystick_handling

        assert gremlin.util.is_ui_thread()
        astate = gremlin.event_handler.AxisState()
        if self._device_guid == gremlin.shared_state.plugins_tab_guid:
            values = astate.getAxisValues(self._device_guid, self._input_id)
        else:
            data = astate.getAxisData(self._device_guid, self._input_id)
            value = gremlin.joystick_handling.get_axis(self._device_guid, self._input_id)
            values = data.getAxisValues(value) if data else gremlin.event_handler.AxisValues(value)
        self._set_value_ui(values)

        if not self.isVisible():
            self.setVisible(True)

    def _cleanup_ui(self):
        """widget is being deleted"""
        self._disconnect()  # disconnect handler


class QButtonStateWidget(QJoystickListener, QWidget):
    """visualizes the state of a button - button repeater"""

    def __init__(
        self,
        input_item,
        description: str | None = None,
        callback: Callable | None = None,
        state_change_callback: Callable | None = None,
        source: EventSourceType = EventSourceType.notSet,
        parent=None,
    ):
        """Initializes the QButtonStateWidget.
        :param input_item: The input item associated with this widget (InputItem)
        :param description: Optional description for the widget
        :param callback: Optional callback function to get the current button state for non joystick items
        :param parent: Optional parent widget
        """
        super().__init__(
            input_item=input_item,
            callback=self._handle_update_ui,
            description=description,
            source=source,
            parent=parent,
        )

        input_type = input_item.getOverrideInputType()
        assert input_type in (InputType.JoystickButton, InputType.JoystickHat), "invalid input type - must be button or hat"
        assert isinstance(callback, Callable) or callback is None, "invalid callback"
        assert isinstance(state_change_callback, Callable) or state_change_callback is None, "invalid state change callback"

        self.setContentsMargins(0, 0, 0, 0)
        self.main_layout = QtWidgets.QHBoxLayout(self)
        self.main_layout.setSpacing(0)
        self.main_layout.setContentsMargins(0, 0, 0, 0)

        self._icon_size = QtCore.QSize(16, 16)
        self._button_widget = QtWidgets.QLabel()
        self._button_widget.setContentsMargins(0, 0, 0, 0)
        height = self._icon_size.height() + 2
        self._button_widget.setMinimumHeight(height)
        self._button_widget.setMaximumHeight(height)
        self._last_state_value = None  # not set
        self._button_widget.setStyleSheet("")
        self._valid = True  # assume ok
        self._hat_icons = {}  # icon hats, keyed by position
        self.main_layout.addWidget(self._button_widget)
        self._get_state_callback = callback  # store the callback
        self._state_change_callback = state_change_callback

        config = gremlin.config.Configuration()
        config.changed.connect(self._config_changed)

        if input_type == InputType.JoystickButton:
            is_pressed = callback() if callback else gremlin.joystick_handling.get_button(self._device_guid, self.input_id)
            self._update_value_ui(is_pressed)
        else:
            # hat
            position = callback() if callback else gremlin.joystick_handling.get_hat_position(self._device_guid, self.input_id)
            self._update_hat_ui(position)

    def process_event_ui(self, event: gremlin.event_handler.Event):
        self.setState(event.is_pressed)

    def setState(self, is_pressed: bool):
        """Display a button state supplied directly on the UI thread."""
        self._update_value_ui(is_pressed)

    def desiredHeight(self):
        return self.sizeHint().height()

    def _config_changed(self, option, value):
        """called when a configuration option changes"""
        match option:
            case "highlight_input_axis":
                self._last_state_value = None
            case "highlight_device":
                self._last_state_value = None

    def _handle_update_ui(self, event: gremlin.event_handler.Event):
        verbose = gremlin.config.Configuration().verbose_mode_ui_level(2)
        if verbose:
            syslog.info(f"state button: {event.is_pressed}")
        input_type = event.getInputType()  # use override input type if needed
        match input_type:
            case InputType.JoystickButton:
                self._update_value_ui(event.is_pressed)
            case InputType.JoystickHat:
                self._update_hat_ui(event.value)
        # The main editor handles paired hat/button navigation, including
        # off-page rows. Keep both indicators live without selecting twice.
        metadata = event.extra_data or {}
        if self._state_change_callback and "hat_position_button" not in metadata and "position_of_hat" not in metadata:
            self._state_change_callback(event.is_pressed)

    def _update_value_ui(self, is_pressed: bool):
        gremlin.util.assert_ui_thread()
        if not Shiboken.isValid(self):
            self._value = False
            return
        if self._last_state_value is None or self._last_state_value != is_pressed:
            self._update_pixmap_ui(is_pressed)
            self._last_state_value = is_pressed

    def _update_pixmap_ui(self, state):
        """updates the visual, on UI thread"""
        if not Shiboken.isValid(self._button_widget):
            return
        if state:
            self._button_widget.setPixmap(Pixmaps().onIconPixmap)
        else:
            self._button_widget.setPixmap(Pixmaps().offIconPixmap)

    def _update_hat_ui(self, position):
        """updates a hat position"""
        if not Shiboken.isValid(self._button_widget):
            return
        prefix = "dark_" if gremlin.shared_state.is_dark_theme else ""
        if not isinstance(position, tuple):
            # convert from value to position tuple
            import vjoy.vjoy

            position = vjoy.vjoy.Hat.to_continuous_position[position]
        position = HatDirection.to_enum(position)

        if position not in self._hat_icons:
            match position:
                case HatDirection.Center:
                    png = "hat_ctr_inactive.png"
                    png_active = "hat_ctr_active.png"
                case HatDirection.North:
                    png = f"{prefix}hat_n.png"
                    png_active = "hat_n_active.png"
                case HatDirection.NorthEast:
                    png = f"{prefix}hat_ne.png"
                    png_active = "hat_ne_active.png"
                case HatDirection.NorthWest:
                    png = f"{prefix}hat_nw.png"
                    png_active = "hat_nw_active.png"
                case HatDirection.East:
                    png = f"{prefix}hat_e.png"
                    png_active = "hat_e_active.png"
                case HatDirection.South:
                    png = f"{prefix}hat_s.png"
                    png_active = "hat_s_active.png"
                case HatDirection.SouthEast:
                    png = f"{prefix}hat_se.png"
                    png_active = "hat_se_active.png"
                case HatDirection.SouthWest:
                    png = f"{prefix}hat_sw.png"
                    png_active = "hat_sw_active.png"
                case HatDirection.West:
                    png = f"{prefix}hat_w.png"
                    png_active = "hat_w_active.png"
            on_pixmap = load_icon(png_active).pixmap(self._icon_size)
            off_pixmap = load_icon(png).pixmap(self._icon_size)
            self._hat_icons[position] = (off_pixmap, on_pixmap)

        off_pixmap, on_pixmap = self._hat_icons[position]
        if position != HatDirection.Center:
            self._button_widget.setPixmap(Pixmaps().onIconPixmap)
        else:
            self._button_widget.setPixmap(Pixmaps().offIconPixmap)


class QOnOffStatusfWidget(QWidget):
    """on/off widget"""

    def __init__(
        self,
        state: bool = False,
        on_icon: str | None = None,
        off_icon: str | None = None,
        off_color: str | None = None,
        on_color: str | None = None,
        tooltip: str | None = None,
        icon_size=16,
        fixed_width=None,
        parent=None,
    ):
        super().__init__(parent)
        self._button_widget = QtWidgets.QLabel()
        self._button_widget.setContentsMargins(0, 0, 0, 0)
        self._button_widget.setFixedWidth(20)

        if not icon_size:
            icon_size = 16

        if fixed_width:
            self.setFixedWidth(fixed_width)

        icon_size = QtCore.QSize(icon_size, icon_size)
        if not off_color:
            off_color = Color().offColor()
        if not on_color:
            on_color = Color().onColor()

        if on_icon:
            icon = load_icon(on_icon, use_qta=True, qta_color=on_color)
            self._on_pixmap = icon.pixmap(icon_size)
        else:
            self._on_pixmap = Pixmaps().onIconPixmap

        if off_icon:
            icon = load_icon(off_icon, use_qta=True, qta_color=off_color)
            self._off_pixmap = icon.pixmap(icon_size)
        else:
            self._off_pixmap = Pixmaps().offIconPixmap

        layout = QtWidgets.QHBoxLayout(self)
        layout.addWidget(self._button_widget)
        self._set_state_ui(state)

        if tooltip:
            self.setToolTip(tooltip)

    def setState(self, state: bool):
        gremlin.util.InvokeUiMethod(self._set_state_ui, state)

    def _set_state_ui(self, state: bool):
        if state:
            self._button_widget.setPixmap(self._on_pixmap)
        else:
            self._button_widget.setPixmap(self._off_pixmap)


def _viewer_event_source(device):
    """Keep native input events out of a Maestro output-only layout."""
    if device.data.get("maestro_key") and not device.input_enabled:
        return EventSourceType.Virtual
    return EventSourceType.Any


class JoystickDeviceAxisStateWidget(QtWidgets.QGroupBox):
    """Displays the current state of all axes on a device (input viewer)"""

    def __init__(self, device: DeviceSummary, step=0.01, ui_only=False, parent=None):
        """Creates a new instance.

        :param device the device of which to display the axes sate
        :param parent the parent of this widget
        """
        super().__init__(parent)

        self._manual_lock = False  # semaphore for manual updates
        self.device = device
        self._event_device = device
        if device.device_type == gremlin.types.DeviceType.VJoy:
            target = gremlin.joystick_handling.get_output_target(device.vjoy_id)
            if target is not None and target.kind == "maestro":
                self._event_device = target.device
        source = _viewer_event_source(self._event_device)
        if self._event_device.data.get("maestro_key"):
            target = gremlin.joystick_handling.get_output_target(self._event_device.device_guid)
            if target is not None and target.kind == "maestro":
                # The output panel starts from the bridge value. Native HID
                # echoes can arrive later and describe a different axis layout.
                source = EventSourceType.Virtual
        self._readonly = True
        self._min_range = -1.0
        self._max_range = 1.0
        self._step = step

        self.main_layout = QtWidgets.QVBoxLayout(self)

        self.setTitle(f"{device_profiles.device_label(device)} - Axes")
        self._readonly = not device.is_virtual or device.data.get("maestro_inventory_only", False)

        self.show_raw = True  # show raw value
        self.axis_widgets = {}
        self.value_label_widgets = {}
        self.percent_widgets = {}
        self.index_map = {}
        axes_layout = QtWidgets.QGridLayout()
        axes_layout.setSpacing(0)
        # axis_list = device.axis_index_list()
        name_index = 0

        jep = gremlin.event_handler.JoystickEventProcessor()

        if device.axis_count:
            col = 0  # axis column
            for input_id in device.getAxisInputIdList():
                linear_id = device.getAxisLinearId(input_id)

                widget, layout = getVContainer()
                # widget.setStyleSheet("border: 1px solid;")
                widget.setFixedWidth(80)
                widget.setFixedHeight(150)
                sd = gremlin.event_handler.AxisState()

                name_index += 1
                axis_label = QtWidgets.QLabel(f"Axis {device.getAxisName(input_id)}")
                self.index_map[linear_id] = input_id
                values = (
                    gremlin.event_handler.AxisValues(gremlin.joystick_handling.get_virtual_output_axis(device, input_id))
                    if device.is_virtual
                    else sd.getAxisValues(device.device_guid, input_id)
                )
                if values is None:
                    syslog.error(f"AxisCurrentState: unregistered axis {device.getAxisName(input_id)}")
                    continue

                # get initial data
                astate = gremlin.event_handler.AxisState()
                if not device.is_virtual:
                    values = astate.getAxisValues(device.device_guid, input_id)

                axis_widget = QProgressBar(data=input_id, value=values, orientation=QtCore.Qt.Orientation.Vertical)

                # if device.is_virtual:
                #     syslog.info(f"AxisCurrentState: virtual device {device.name} axis {device.getAxisName(input_id)} value: {str(values)}")

                # hook the input both runtime and design time
                jep.registerListenerUICallback(
                    device_guid=self._event_device.device_guid,
                    input_type=InputType.JoystickAxis,
                    input_id=input_id,
                    callback=self.process_event_ui,
                    mode=CallbackMode.All,
                    source=source,
                )

                if not self._readonly:
                    axis_widget.valueChanged.connect(self._manual_bar_changed)  # axis set by the user
                axis_widget.setReadOnly(self._readonly)

                if values is None:
                    value = 0
                else:
                    value = values[0]

                # value = gremlin.joystick_handling.get_axis(device.device_guid, index)
                value_widget = QFloatLineEdit(data=input_id)
                value_widget.setValue(value, emit=False)
                if self.device.is_virtual:
                    value_widget.setReadOnly(self._readonly)
                    if not self._readonly:
                        value_widget.valueChanged.connect(self._manual_input_changed)
                else:
                    value_widget.setReadOnly(True)

                # axis.setValue(value)
                self.axis_widgets[input_id] = axis_widget
                self.value_label_widgets[input_id] = value_widget
                percent = gremlin.util.scale_to_range(value, target_min=0, target_max=100)

                percent_label = QtWidgets.QLabel(f"{percent:0.1f} %")
                self.percent_widgets[input_id] = percent_label
                axis_widget.setValue(values)

                bar_container, _ = getHContainer(["||", axis_widget, "||"])  # centered horizontally
                layout.addWidget(bar_container)
                row = 0
                axes_layout.addWidget(axis_label, row, col, alignment=QtCore.Qt.AlignCenter)
                row += 1
                axes_layout.addWidget(QtWidgets.QLabel(" "), row, col, alignment=QtCore.Qt.AlignCenter)  # spacer
                row += 1
                axes_layout.addWidget(widget, row, col, alignment=QtCore.Qt.AlignCenter)
                row += 1
                axes_layout.addWidget(value_widget, row, col, alignment=QtCore.Qt.AlignCenter)
                row += 1
                axes_layout.addWidget(percent_label, row, col, alignment=QtCore.Qt.AlignCenter)
                row += 1

                col += 1  # next column

            axes_layout.setColumnStretch(col + 1, 2)

        self.main_layout.addLayout(axes_layout)

    def _cleanup_ui(self):
        self.unhook()

    def unhook(self):
        """called when widget is being removed"""

        jep = gremlin.event_handler.JoystickEventProcessor()
        for input_id in self.axis_widgets:
            jep.unregisterListenerUICallback(
                device_guid=self._event_device.device_guid,
                input_type=InputType.JoystickAxis,
                input_id=input_id,
                callback=self.process_event_ui,
            )

        # disconnect widgets if needed
        if not self._readonly:
            for widget in self.axis_widgets.values():
                # remove data hook
                widget.valueChanged.disconnect(self._manual_bar_changed)
            for widget in self.value_label_widgets.values():
                widget.valueChanged.disconnect(self._manual_input_changed)
            # widget.unhook()

        # cleanup for GC
        self.axis_widgets.clear()
        self.value_label_widgets.clear()
        gremlin.util.clear_layout(self.main_layout)

    def process_event_ui(self, event):
        """Refresh the bar, numeric value and percentage without writing back."""
        assert gremlin.util.is_ui_thread()
        assert event.is_axis, "axis event required"
        if event.device_guid != self._event_device.device_guid or event.identifier not in self.axis_widgets:
            return
        if self.device.is_virtual or event.source == EventSourceType.Virtual:
            values = gremlin.event_handler.AxisValues(event.value)
        else:
            values = gremlin.event_handler.AxisState().getAxisValues(event.device_guid, event.identifier, event.value)
        if values is not None:
            self._set_value(event.identifier, values)

    def _handle_axis_value_changed(self, device_guid, input_type, input_id, values):
        """called by axis handler when axis value changes"""
        w1 = self.percent_widgets[input_id]
        w2 = self.value_label_widgets[input_id]
        if Shiboken.isValid(self) and Shiboken.isValid(w1) and Shiboken.isValid(w2):
            value = values.actual
            percent = gremlin.util.scale_to_range(value, target_min=0, target_max=100)
            w1.setText(f"{percent:0.1f} %")
            w2.setValue(value)

    def isReadOnly(self) -> bool:
        return self._readonly

    @QtCore.Slot()
    def _manual_bar_changed(self):
        """called when the axis is manually set"""
        if self._manual_lock:
            return

        if Shiboken.isValid(self):
            try:
                self._manual_lock = True
                widget = self.sender()
                axis_id = widget.data
                value = widget.value()
                key = gremlin.joystick_handling.virtual_device_key(self.device)
                gremlin.joystick_handling.set_axis(key, axis_id, value)
            finally:
                self._manual_lock = False

    @QtCore.Slot()
    def _manual_input_changed(self):
        """called when the axis is manually set"""
        if self._manual_lock:
            return

        if Shiboken.isValid(self):
            try:
                self._manual_lock = True
                widget = self.sender()
                axis_id = widget.data
                value = widget.value()
                key = gremlin.joystick_handling.virtual_device_key(self.device)
                gremlin.joystick_handling.set_axis(key, axis_id, value)
            finally:
                self._manual_lock = False

    def _set_value(self, axis_id: int, value):
        if not Shiboken.isValid(self) or axis_id not in self.axis_widgets:
            return
        actual = value.actual if hasattr(value, "actual") else value[0] if hasattr(value, "__iter__") else value
        bar = self.axis_widgets[axis_id]
        editor = self.value_label_widgets[axis_id]
        with QtCore.QSignalBlocker(bar), QtCore.QSignalBlocker(editor):
            bar.setValue(value)
            editor.setValue(actual, emit=False)
        percent = gremlin.util.scale_to_range(actual, target_min=0, target_max=100)
        self.percent_widgets[axis_id].setText(f"{percent:0.1f} %")


class HatWidget(QWidget):
    """Widget visualizing the state of a hat."""

    clicked = QtCore.Signal(tuple)  # click event (direction)

    # Polygon path for a triangle
    triangle = QtGui.QPolygon([QtCore.QPoint(-10, 0), QtCore.QPoint(10, 0), QtCore.QPoint(0, 15)])

    # Mapping from event values to rotation angles - center and 8 positions
    lookup: ClassVar[list[tuple[tuple[int, int], int]]] = [
        ((0, 0), -1),  # 0 center
        ((0, 1), 0),  # 1 N
        ((1, 1), 45),  # 2 NE
        ((1, 0), 90),  # 3 E
        ((1, -1), 135),  # 4 SE
        ((0, -1), 180),  # 5 S
        ((-1, -1), 225),  # 6 SW
        ((-1, 0), 270),  # 7 W
        ((-1, 1), 315),  # 8 NW
    ]

    def __init__(self, direction=None, data=None, parent=None):
        """Creates a new instance.

        :param parent the parent of this widget
        """
        super().__init__(parent)
        self.installEventFilter(self)
        self._data = data
        self._direction = direction
        self._radius = 35
        self._center = 50
        self._box = 24
        self._hotspots = []
        self.angle = -1
        self._directions = []
        self._angle_map = {}
        self._rect_map = {}
        self.setContentsMargins(0, 0, 0, 0)

    def _update_hotspots(self):
        self._hotspots = []
        self._directions = []

        for direction, angle in HatWidget.lookup:
            if angle != -1:
                angle = angle - 90
                if angle < 0:
                    angle += 360
            rect = self._get_rect(angle)
            self._hotspots.append(rect)
            self._directions.append(direction)
            self._angle_map[direction] = angle
            self._rect_map[rect] = direction

    def resizeEvent(self, event):
        self._update_hotspots()
        super().resizeEvent(event)

    def _get_rect(self, angle):
        """computes the click hotspot angle for the widget"""
        import math

        s = self._box
        s2 = s / 2
        cx = self._center
        cy = self._center

        if angle == -1:
            # center rect
            x = cx - s2
            y = cy - s2
        else:
            rad = math.radians(angle)
            x = cx + math.cos(rad) * self._radius - s2
            y = cy + math.sin(rad) * self._radius - s2
        rect = QtCore.QRect(x, y, s, s)

        return rect

    def eventFilter(self, widget, event):
        """grab mouse wheel events to avoid random scrolling"""
        t = event.type()
        if t == QtCore.QEvent.Type.MouseButtonPress:
            # mouse press
            button = event.buttons()
            if button == QtCore.Qt.LeftButton:
                pos = event.pos()
                # syslog.info(f"Click: {pos}")
                for index, rect in enumerate(self._hotspots):
                    if rect.contains(pos):
                        direction = self._rect_map[rect]  # self._directions[index]
                        # syslog.info(f"\tRect [{index}]: {direction} {rect} ")
                        self.clicked.emit(direction)
                        return True  # handled

        return False

    @property
    def data(self):
        return self._data

    @data.setter
    def data(self, value):
        self._data = value

    def minimumSizeHint(self):
        """Returns the minimum size of the widget.

        :return the widget's minimum size
        """
        return QtCore.QSize(120, 120)

    def set_angle(self, state):
        """Sets the current direction of the hat.

        :param state the direction of the hat
        """
        if not Shiboken.isValid(self):
            return
        if not self._angle_map:
            self._update_hotspots()
        self.angle = self._angle_map.get(state, -1)
        # syslog.info(f"SetAngle: {state} {self.angle}")
        self.update()

    def paintEvent(self, event):
        """Draws the entire hat state visualization.

        :param event the paint event
        """
        # Define pens and brushes

        # syslog.info("hat paint start")

        active_color = Color().activeColor()
        _border_color = Color().borderColor()
        inactive_color = Color().inactiveColor()

        normal_color = Color().normalColor()

        pen_default = QtGui.QPen(QtGui.QColor(normal_color))
        pen_default.setWidth(2)
        pen_active = QtGui.QPen(QtGui.QColor(active_color))
        pen_active.setWidth(2)
        brush_default = QtGui.QBrush(QtGui.QColor(inactive_color))
        brush_active = QtGui.QBrush(QtGui.QColor(active_color))

        # Prepare painter instance
        p = QtGui.QPainter(self)

        p.setRenderHint(QtGui.QPainter.Antialiasing | QtGui.QPainter.SmoothPixmapTransform)
        p.setPen(pen_default)
        p.setBrush(brush_default)

        # p.save()
        p.translate(self._center, self._center)

        # Center dot
        if self.angle == -1:
            p.setBrush(brush_active)
        p.drawEllipse(-8, -8, 16, 16)
        p.setBrush(brush_default)
        # Directions
        for angle in [0, 45, 90, 135, 180, 225, 270, 315]:
            p.save()
            p.rotate(angle - 90)
            p.translate(0, self._radius)

            if angle == self.angle:
                p.setBrush(brush_active)
                p.setPen(pen_active)

            p.drawPolygon(HatWidget.triangle)
            p.restore()

        # p.restore()
        # for rect in self._hotspots:
        #     p.drawRect(rect)

        p.end()

        # syslog.info("hat paint end")


class HatState(QtWidgets.QGroupBox):
    """Visualizes the sate of a device's hats."""

    def __init__(self, device, parent=None):
        """Creates a new instance.

        :param device the device of which to display the hat sate
        :param parent the parent of this widget
        """
        super().__init__(parent=parent)

        self._event_times = {}
        self.device = device

        self.setTitle(f"{device_profiles.device_label(device)} - Hats")

        jep = gremlin.event_handler.JoystickEventProcessor()

        self._hat_map = {}
        hat_layout = QFlowLayout()

        for i in range(device.hat_count):
            input_id = i + 1
            hat_widget = HatWidget(data=input_id)  # data is the hat #
            if device.is_virtual:
                # trap interaction by the user
                hat_widget.clicked.connect(self._hat_clicked)
            self._hat_map[input_id] = hat_widget
            hat_widget.set_angle(gremlin.joystick_handling.get_hat_position(device, input_id))
            hat_layout.addWidget(hat_widget)

            jep.registerListenerUICallback(
                device_guid=device.device_guid,
                input_type=InputType.JoystickHat,
                input_id=input_id,
                callback=self.process_event_ui,
                mode=CallbackMode.All,
                source=_viewer_event_source(device),
            )

        self.setLayout(hat_layout)

    def unhook(self):
        # cleanup
        jep = gremlin.event_handler.JoystickEventProcessor()
        for input_id in self._hat_map:
            jep.unregisterListenerUICallback(
                device_guid=self.device.device_guid,
                input_type=InputType.JoystickHat,
                input_id=input_id,
                callback=self.process_event_ui,
            )

    @QtCore.Slot(tuple)
    def _hat_clicked(self, direction):
        widget = self.sender()
        input_id = widget.data
        # input_id = self.device.vjoy_id
        device_guid = self.device.device_guid
        # syslog.info(f"Set Hat: {input_id}  {direction}")
        gremlin.joystick_handling.set_hat(device_guid, input_id, direction)

    def process_event(self, event: gremlin.event_handler.Event):
        """Updates state visualization based on the given event.

        :param event the event with which to update the state display
        """
        self.process_event_ui(event)

    def process_event_ui(self, event: gremlin.event_handler.Event):
        """Updates state visualization based on the given event.

        :param event the event with which to update the state display
        """
        if event.device_guid == self.device.device_guid and event.event_type == InputType.JoystickHat and event.identifier in self._hat_map:
            self._hat_map[event.identifier].set_angle(event.value)
            self._event_times[event.identifier] = time.time()


class AxesTimeline(QtWidgets.QGroupBox):
    """Visualizes axes state as a timeline."""

    def __init__(self, device, parent=None):
        """Creates a new instance.

        :param device the device of which to display the axes sate
        :param parent the parent of this widget
        """
        super().__init__(parent)

        self.device = device
        self.setTitle(f"{device_profiles.device_label(device)} - Axes")

        self.setLayout(QtWidgets.QVBoxLayout())
        layout = self.layout()
        font = QtGui.QFont("Arial", 8)
        self.scale_widget, _ = getVContainer(["+1", "||", "0", "||", "-1"], font=font)
        self.scale_widget.setMaximumWidth(20)
        self.plot_widget = TimeLinePlotWidget()
        self.legend_layout = QtWidgets.QHBoxLayout()

        self.input_id_list = device.getAxisInputIdList()
        for input_id in self.input_id_list:
            axis_name = device.get_axis_name(input_id)
            label = QtWidgets.QLabel(axis_name)
            label.setTextFormat(QtCore.Qt.TextFormat.PlainText)
            color = self.plot_widget.series_pen(input_id).color().name()
            css = f"QLabel {{ color: {color}; font-weight: bold }}"
            label.setStyleSheet(css)
            self.legend_layout.addWidget(label)

        self.legend_layout.addStretch()

        self.timeline_container, _ = getHContainer([self.scale_widget, self.plot_widget])
        self.scale_widget.setMinimumHeight(150)
        layout.addWidget(self.timeline_container)
        layout.addLayout(self.legend_layout)

        self.device_guid = device.device_guid
        self.interval = 1 / 60
        self._timer = QtCore.QTimer(self)
        self._timer.setInterval(round(self.interval * 1000))
        self._timer.timeout.connect(self._update_points)
        self._timer.start()

    def _update_points(self):
        astate = gremlin.event_handler.AxisState()
        for input_id in self.input_id_list:
            values = (
                gremlin.event_handler.AxisValues(gremlin.joystick_handling.get_virtual_output_axis(self.device, input_id))
                if self.device.is_virtual
                else astate.getAxisValues(self.device_guid, input_id)
            )
            if values is not None:
                self.add_point(values.actual, input_id)

    def unhook(self):
        if not Shiboken.isValid(self):
            return
        self._timer.stop()
        if Shiboken.isValid(self.plot_widget):
            self.plot_widget.unhook()
        gremlin.util.clear_layout(self.layout())

    def add_point(self, value, series_id):
        """Adds a new point to the timline.

        :param value the value to add
        :param series_id id of the axes to which to add the value
        """
        # invert the point
        value *= -1.0
        self.plot_widget.add_point(value, series_id)


class TimeLinePlotWidget(QWidget):
    """Visualizes temporal joystick data as a line graph."""

    def __init__(self, parent=None):
        """Creates a new instance.

        :param parent the parent of this widget
        """
        super().__init__(parent)

        self._background_color = Color().actionBackgroundColor()

        self._render_flags = QtGui.QPainter.Antialiasing | QtGui.QPainter.SmoothPixmapTransform

        # Plotting canvas
        self._pens = Color().Pens()
        self._series_pens = [pen for index, pen in self._pens.items() if index != 0]
        self._pixmap = QtGui.QPixmap(1000, 200)
        self._pixmap.fill()
        self._rect = QtCore.QRect(0, 0, 1000, 200)
        self._background_qcolor = QtGui.QColor(self._background_color)
        self._background_brush = QtGui.QBrush(self._background_qcolor)

        # Grid drawing variables
        self._horizontal_steps = 0
        self._vertical_timestep = time.time()

        # Last recorded value for a data series
        self._series = {}

        # Step size per update
        self._step_size = 1

        # Sampling, series updates and QPixmap painting share the GUI thread.
        # A parented timer also stops when Qt destroys the viewer, even if an
        # explicit unhook is missed; no worker keeps posting to a dead widget.
        self._timer = QtCore.QTimer(self)
        self._timer.setInterval(round(1000 / 60))
        self._timer.timeout.connect(self._handle_update_ui)
        self._timer.start()

    def _handle_update_ui(self):
        if Shiboken.isValid(self):
            self._update_pixmap()
            self.update()

    def unhook(self):
        """occurs on cleanup"""
        if Shiboken.isValid(self):
            self._timer.stop()

    def resizeEvent(self, event):
        """Handles resizing this widget.

        :param event the resize event
        """
        self._pixmap = QtGui.QPixmap(event.size())
        self._pixmap.fill(self._background_qcolor)
        self._horizontal_steps = 0
        self._vertical_timestep = time.time()

        super().resizeEvent(event)

    def minimumSizeHint(self):
        """Returns the minimum size of this widget.

        :return the widget's minimum size
        """
        return QtCore.QSize(400, 150)

    def paintEvent(self, event):
        """Refreshes the timeline view.

        :param event the paint event
        """

        # syslog.info("timeline paint start")
        p = QtGui.QPainter(self)

        p.drawPixmap(0, 0, self._pixmap)
        p.end()
        # syslog.info("timeline paint end")

    def add_point(self, value, series_id=0):
        """Adds a data point to a time series.

        :param value the value to add
        :param series_id the series to which to add the value
        """
        if series_id not in self._series:
            self._series[series_id] = [value, value]
        self._series[series_id][1] = value

    def series_pen(self, series_id):
        if series_id in self._pens:
            return self._pens[series_id]
        return self._series_pens[(series_id - 1) % len(self._series_pens)]

    def _update_pixmap(self):
        """Updates the pixmap that contains the moving timeline."""
        p = QtGui.QPainter(self._pixmap)
        p.setBackground(QtGui.QBrush(QtGui.QColor(self._background_color)))

        p.setRenderHint(self._render_flags)

        self._pixmap.scroll(
            -self._step_size,
            0,
            QtCore.QRect(0, 0, self._pixmap.width(), self._pixmap.height()),
        )
        p.eraseRect(self._pixmap.width() - self._step_size, 0, 1, self._pixmap.height())

        # Draw vertical line in one second intervals
        p.setPen(self._pens[0])
        if self._vertical_timestep < time.time() - 1:
            p.drawLine(
                self._pixmap.width() - 1,
                0,
                self._pixmap.width() - 1,
                self._pixmap.height(),
            )
            self._vertical_timestep = time.time()
        self._horizontal_steps += 1
        if self._horizontal_steps <= 5:
            quarter = int(self._pixmap.height() / 4)
            x = self._pixmap.width() - 1
            p.drawPoint(x, quarter)
            p.drawPoint(x, 2 * quarter)
            p.drawPoint(x, 3 * quarter)
        elif self._horizontal_steps > 10:
            self._horizontal_steps = 0

        # Draw onto the pixmap all series data that has been accumulated
        for key, value in self._series.items():
            p.setPen(self.series_pen(key))
            p.drawLine(
                self._pixmap.width() - self._step_size - 1,
                int(2 + (self._pixmap.height() - 4) * (value[0] + 1) / 2.0),
                self._pixmap.width() - 1,
                int(2 + (self._pixmap.height() - 4) * (value[1] + 1) / 2.0),
            )
            value[0] = value[1]

        p.end()


class VigemDeviceWidget(QWidget):
    """joystick visualization widget"""

    def __init__(self, device, vis_type, parent=None):
        super().__init__(parent)
        self.pad = device
        self.vis_type = vis_type
        self.widgets = []
        layout = QtWidgets.QHBoxLayout()
        layout.setContentsMargins(0, 0, 0, 0)
        self.setLayout(layout)
        self.vis_type = vis_type
        self._hooked = False

    def unhook(self):
        """unhooks events"""
        if not self._hooked:
            return
        vis_type = self.vis_type
        el = gremlin.event_handler.EventListener()
        match vis_type:
            case gremlin.types.VisualizationType.AxisCurrent:
                el.joystick_event.disconnect(self._current_axis_update)
            case gremlin.types.VisualizationType.AxisTemporal:
                el.joystick_event.disconnect(self._temporal_axis_update)
            case gremlin.types.VisualizationType.ButtonHat:
                el.joystick_event.disconnect(self._button_hat_update)
            case gremlin.types.VisualizationType.Button:
                el.joystick_event.disconnect(self._button_update)
            case gremlin.types.VisualizationType.Hat:
                el.joystick_event.disconnect(self._hat_update)

        self._hooked = False

    def _cleanup_ui(self):
        self.unhook()


def resetWidgetSize(widget):
    """undo fixed size on the widget"""
    if widget and Shiboken.isValid(widget):
        widget.setMinimumSize(QtCore.QSize(0, 0))
        widget.setMaximumSize(QtCore.QSize(16777215, 16777215))


def required_container_height(
    sizes: Iterable[tuple[int, int]],
    container_width: int,
    horizontal_spacing: int = 0,
    vertical_spacing: int = 0,
    top_margin: int = 0,
    bottom_margin: int = 0,
) -> int:
    """Return the height needed to arrange widgets in wrapping rows.

    Each size tuple is (width, height).
    """
    row_width = 0
    row_height = 0
    total_height = top_margin
    has_row = False
    row_count = 0
    col = 0
    widget_per_row = 0

    for width, height in sizes:
        syslog.info(f"Widget size: {width}x{height}  running width: {row_width}  max width: {container_width}  remaining width: {container_width - row_width}")
        if has_row and row_width + horizontal_spacing + width > container_width:
            # wider than will fit - bump to next row starting with the new widget
            total_height += row_height + vertical_spacing
            row_width = width + horizontal_spacing  # start with prior widget width
            syslog.info(
                f"new row: total_height={total_height}, row [{row_count}] height {row_height}, total rows [{row_count}], row columns: {col}  widget count: [{widget_per_row}]"
            )
            row_count += 1
            total_height += row_height
            col = 0
            widget_per_row = 0

        else:
            # normal width
            if has_row:
                row_width += horizontal_spacing  # not first widget, adjust for spacer
            row_width += width
            row_height = max(row_height, height)  # adjust height in case the widget is taller than previous widgets in the row
            has_row = True
            col += 1
            widget_per_row += 1
    if has_row:
        total_height += row_height
        syslog.info(f"final row: total_height={total_height}, row [{row_count}] height {row_height}, total rows [{row_count}], row columns: {col}")
        row_count += 1

    return total_height + bottom_margin


class JoystickDeviceWidget(QWidget):
    """joystick visualization widget in the input viewer"""

    def __init__(
        self,
        device: DeviceSummary,
        vis_type: gremlin.types.VisualizationType,
        parent=None,
    ):
        """Creates a new instance.

        :param device: the device itself
        :param vis_type: the visualization type to use
        :param input_id: the input id of the axis, button or hat
        :param parent the parent of this widget
        """
        super().__init__(parent)
        assert device is not None, "Device must be provided"

        self._device = device
        self.hook_id = gremlin.util.get_guid()
        self.vis_type = vis_type
        self._widgets = []  # holds the list of widgets in the display
        self._hat_widget = None  # hat widget if shown
        self._button_widget = None  # button widget if known

        # horizontal layout
        self.main_layout = QtWidgets.QHBoxLayout(self)
        self.main_layout.setContentsMargins(0, 0, 0, 0)
        self.vis_type = vis_type
        self._hooked = False
        self.show_raw = True  # true if raw value is displayed
        self._as = gremlin.event_handler.AxisState()

        el = gremlin.event_handler.EventListener()
        el.shutdown.connect(self._handle_shutdown)

    @property
    def lineCount(self):
        if self.vis_type == gremlin.types.VisualizationType.Button:
            widget = self._widgets[0] if self._widgets else None
            if widget:
                return widget.lineCount
        return 0

    def _handle_shutdown(self):
        self.unhook()

    @property
    def device_id(self):
        return self._device.device_id

    @property
    def device_guid(self):
        return self._device.device_guid

    def _create_visuals(self):
        """creates the visual for a given visualization type"""
        vis_type = self.vis_type
        if vis_type == gremlin.types.VisualizationType.AxisCurrent:
            self._create_current_axis()

        elif vis_type == gremlin.types.VisualizationType.AxisTemporal:
            self._create_temporal_axis()
            for widget in self._widgets:
                for input_id in self._device.axis_index_list():
                    value = gremlin.joystick_handling.get_axis(self.device_guid, input_id)
                    widget.add_point(value, input_id)
        elif vis_type == gremlin.types.VisualizationType.ButtonHat:
            self._create_button_hat()
        elif vis_type == gremlin.types.VisualizationType.Button:
            self._create_button()
        elif vis_type == gremlin.types.VisualizationType.Hat:
            self._create_hat()

    def hook(self):
        """hooks events"""
        if not Shiboken.isValid(self):
            return
        if self._hooked:
            return
        # Rehooking rebuilds the controls. Dispose of the previous controls
        # first so axes and their event subscriptions are not duplicated.
        if self._widgets:
            self._cleanup_ui()
        vis_type = self.vis_type
        # el = gremlin.event_handler.EventListener()
        jep = gremlin.event_handler.JoystickEventProcessor()

        match vis_type:
            case gremlin.types.VisualizationType.AxisCurrent:
                self._create_current_axis()

            case gremlin.types.VisualizationType.AxisTemporal:
                self._create_temporal_axis()

            case gremlin.types.VisualizationType.ButtonHat:
                self._create_button_hat()

            case gremlin.types.VisualizationType.Button:
                self._create_button()

            case gremlin.types.VisualizationType.Hat:
                self._create_hat()
                jep.registerListenerUICallback(
                    device_guid=self.device_guid,
                    input_type=InputType.JoystickHat,
                    input_id=-1,  # all inputs of that type
                    callback=self._hat_update_ui,
                    mode=CallbackMode.All,
                    source=_viewer_event_source(self._device),
                )  # event is processed on the UI thread

        self._hooked = True

    def unhook(self):
        """unhooks events"""
        if not Shiboken.isValid(self):
            return
        if not self._hooked:
            return
        vis_type = self.vis_type
        # el = gremlin.event_handler.EventListener()
        jep = gremlin.event_handler.JoystickEventProcessor()

        if vis_type == gremlin.types.VisualizationType.Hat:
            jep.unregisterListenerUICallback(
                device_guid=self.device_guid,
                input_type=InputType.JoystickHat,
                input_id=-1,  # all inputs of that type
                callback=self._hat_update_ui,
            )  # event is processed on the UI thread
        self._hooked = False

    def _cleanup_ui(self):
        if self._widgets:
            for widget in self._widgets:
                gremlin.util.delete_widget(widget)
            self._widgets.clear()

        self.unhook()

    def _create_button_hat(self):
        """Creates display for button and hat data."""
        self._widgets = []
        if self._device.button_count:
            widget = JoystickDeviceButtonStateWidget(self._device)
            self._button_widget = widget
            self._widgets.append(widget)
        if self._device.hat_count:
            widget = HatState(self._device)
            self._hat_widget = widget
            self._widgets.append(widget)
        if self._widgets:
            if len(self._widgets) > 1:
                widget = getHContainer(
                    self._widgets,
                    widget_only=True,
                    alignment=QtCore.Qt.AlignmentFlag.AlignTop,
                    right_stretch=False,
                )
                self.layout().addWidget(widget)
            else:
                self.layout().addWidget(self._widgets[0])

    def _create_hat(self):
        """Creates display for button and hat data."""
        self._widgets = []
        if self._device.hat_count:
            widget = HatState(self._device)
            self._hat_widget = widget
            self.layout().addWidget(widget)
            self._widgets = [widget]

    def _cleanup_ui(self):
        """cleanup"""
        self.unhook()
        self._button_widget = None
        self._hat_widget = None
        if self._widgets:
            for widget in self._widgets:
                gremlin.util.delete_widget(widget)
            self._widgets.clear()

    def _create_button(self):
        """Creates display for button and hat data."""
        self._widgets = []
        if self._device.button_count:
            widget = JoystickDeviceButtonStateWidget(self._device)
            self._button_widget = widget
            self.layout().addWidget(widget)
            self._widgets = [widget]

    def buttonWidget(self):
        """Returns the button widget if available."""
        return self._button_widget

    def hatWidget(self):
        """Returns the hat widget if available."""
        return self._hat_widget

    def _unhook_buttons(self):
        pass

    def _create_current_axis(self):
        """Creates display for current axes data."""
        widget = JoystickDeviceAxisStateWidget(self._device)
        widget.setMinimumHeight(300)
        self._widgets.append(widget)
        self.main_layout.addWidget(widget)

    def _create_temporal_axis(self):
        """Creates display for temporal axes data."""
        self._widgets = [AxesTimeline(self._device)]
        for widget in self._widgets:
            self.layout().addWidget(widget)

    # --------------

    def _button_hat_update(self, event: gremlin.event_handler.Event):
        """Updates the button and hat display.

        :param event the event to use in the update
        """
        if event.event_type in (
            InputType.JoystickButton,
            InputType.JoystickHat,
        ) and gremlin.util.compare_guid(self.device_guid, event.device_guid):
            self._button_hat_update_ui(event)
            # gremlin.util.InvokeUiMethod(self._button_hat_update_ui, event) # on ui thread

    def _button_hat_update_ui(self, event: gremlin.event_handler.Event):
        for widget in self._widgets:
            widget.process_event_ui(event)

    def _vjoy_button_hat_update(self, event: gremlin.event_handler.VjoyEvent):
        if self._device.vjoy_id != event.vjoy_id:
            return
        if event.input_type in (InputType.JoystickButton, InputType.JoystickHat):
            event = gremlin.event_handler.Event(
                event_type=event.input_type,
                identifier=event.input_id,
                is_pressed=event.value,
                is_virtual=True,
                device_guid=self.device_guid,
                value=event.value,
            )
            gremlin.util.InvokeUiMethod(self._vjoy_button_hat_update_ui, event)  # on ui thread

    def _vjoy_button_hat_update_ui(self, event: gremlin.event_handler.VjoyEvent):
        assert gremlin.util.is_ui_thread()
        for widget in self._widgets:
            widget.process_event_ui(event)

    # --------------

    # def _button_update(self, event: gremlin.event_handler.Event):
    #     """Updates the button and hat display.

    #     :param event the event to use in the update
    #     """
    #     if event.event_type == InputType.JoystickButton and gremlin.util.compare_guid(self.device_guid, event.device_guid):
    #         self._button_update_ui(event)
    #         # gremlin.util.InvokeUiMethod(self._button_update_ui, event) # on ui thread

    # def _button_update_ui(self, event: gremlin.event_handler.Event):
    #     for widget in self._widgets:
    #         widget.process_event_ui(event)

    # def _vjoy_button_update(self, event: gremlin.event_handler.VjoyEvent):
    #     if self._device.vjoy_id != event.vjoy_id:
    #         return
    #     if event.input_type == InputType.JoystickButton:
    #         event = gremlin.event_handler.Event(
    #             event_type=event.input_type,
    #             identifier=event.input_id,
    #             is_pressed=event.value,
    #             is_virtual=True,
    #             device_guid=self.device_guid,
    #             value=event.value,
    #         )
    #         gremlin.util.InvokeUiMethod(self._vjoy_button_update_ui, event)  # on ui thread

    # def _vjoy_button_update_ui(self, event: gremlin.event_handler.VjoyEvent):
    #     for widget in self._widgets:
    #         widget.process_event_ui(event)

    # --------------

    def _hat_update(self, event: gremlin.event_handler.Event):
        """Updates the button and hat display.

        :param event the event to use in the update
        """
        if not gremlin.util.compare_guid(self.device_guid, event.device_guid):
            return
        if event.event_type == InputType.JoystickHat:
            gremlin.util.InvokeUiMethod(self._hat_update_ui, event)  # on ui thread

    def _hat_update_ui(self, event: gremlin.event_handler.Event):
        for widget in self._widgets:
            widget.process_event_ui(event)

    def _vjoy_hat_update(self, event: gremlin.event_handler.VjoyEvent):
        if self._device.vjoy_id != event.vjoy_id:
            return
        if event.input_type == InputType.JoystickHat:
            event = gremlin.event_handler.Event(
                event_type=event.input_type,
                identifier=event.input_id,
                is_pressed=event.value,
                is_virtual=True,
                device_guid=self.device_guid,
                value=event.value,
            )
            gremlin.util.InvokeUiMethod(self._vjoy_hat_update_ui, event)  # on ui thread

    def _vjoy_hat_update_ui(self, event: gremlin.event_handler.VjoyEvent):
        for widget in self._widgets:
            widget.process_event_ui(event)

    # --------------

    def _current_axis_update(self, event: gremlin.event_handler.Event):
        if event.event_type == InputType.JoystickAxis and gremlin.util.compare_guid(self.device_guid, event.device_guid):
            self._current_axis_update_ui(event)
            # gremlin.util.InvokeUiMethod(self._current_axis_update_ui, event)

    def _current_axis_update_ui(self, event: gremlin.event_handler.Event):

        for widget in self._widgets:
            widget.show_raw = self.show_raw
            widget.process_event_ui(event)

    def _vjoy_current_axis_update(self, event: gremlin.event_handler.VjoyEvent):
        if self._device.vjoy_id != event.vjoy_id:
            return
        if event.input_type == InputType.JoystickAxis:
            verbose = gremlin.config.Configuration().verbose_mode_vjoy
            if verbose:
                syslog.info(f"vjoy event: device: [{event.vjoy_id}] input:[{event.input_id}] value: {event.value:0.3f}")
            event = gremlin.event_handler.Event(
                event_type=event.input_type,
                is_virtual=True,
                identifier=event.input_id,
                device_guid=self.device_guid,
                value=event.value,
                is_axis=True,
            )
            gremlin.util.InvokeUiMethod(self._vjoy_current_axis_update_ui, event)  # on ui thread

    def _vjoy_current_axis_update_ui(self, event: gremlin.event_handler.VjoyEvent):
        for widget in self._widgets:
            widget.process_event_ui(event)

    def _temporal_axis_update(self, event: gremlin.event_handler.Event, values=None):
        # if self.device_guid != event.device_guid:
        #     return
        # if event.event_type == InputType.JoystickAxis:
        gremlin.util.InvokeUiMethod(self._temporal_axis_update_ui, event, values)  # on ui thread

    def _temporal_axis_update_ui(self, event: gremlin.event_handler.Event, values=None):
        """Updates the temporal axes display.

        :param event the event to use in the update
        """
        for widget in self._widgets:
            widget.add_point(event.value, event.identifier)

    def _vjoy_temporal_axis_update(self, event: gremlin.event_handler.VjoyEvent):
        if self._device.vjoy_id != event.vjoy_id:
            return
        if event.input_type == InputType.JoystickAxis:
            gremlin.util.InvokeUiMethod(self._vjoy_temporal_axis_update_ui, event)  # on ui thread

    def _vjoy_temporal_axis_update_ui(self, event: gremlin.event_handler.VjoyEvent):
        for widget in self._widgets:
            widget.add_point(event.value, event.input_id)


class QUsedPushButton(QDataPushButton):
    """custom paint used button with a marker for used/unused"""

    def __init__(
        self,
        text=None,
        data=None,
        parent=None,
        tooltip=None,
        callback=None,
        callbackEx=None,
        used=False,
        marker: bool | None = None,
        used_device_guid=None,
        used_input_type=None,
        used_input_id=None,
        checkable=False,
        checked=None,
        interactive=True,
        size: int = 32,
        font_size: int | None = None,
        used_color=None,
    ):
        """Initializes a QUsedPushButton instance.

        :param text: the button text
        :param data: associated data
        :param parent: parent widget
        :param tooltip: tooltip text
        :param callback: callback function
        :param callbackEx: extended callback function
        :param used: indicates if the button is used
        :param marker: indicates if the marker is shown (null value indicates not visible)
        :param used_device_guid: GUID of the used device
        :param used_input_type: input type of the used device
        :param used_input_id: input ID of the used device
        :param checkable: indicates if the button is checkable
        :param checked: initial checked state
        """
        super().__init__(text, data, parent, tooltip, callback=callback, callbackEx=callbackEx, size=size, font_size=font_size)
        self._used_color = used_color
        self._used = used
        self._marker = marker
        self._device_guid = used_device_guid
        self._input_type = used_input_type
        self._input_id = used_input_id
        self._highlight = False
        self._pulse_timer = None

        if checkable is not None:
            self.setCheckable(checkable)
        if checked is not None:
            self.setChecked(checked)

        self._hook_requested = False

        if used_device_guid:
            # hook the callback
            self._hook_requested = True
            self._do_hook()

        self._is_hovered = False  # true when the button is hovered
        self._is_interactive = interactive  # true when the button is disabled

    def setInteractive(self, value: bool):
        self._is_interactive = value
        self.update()

    def hook(
        self,
        device_guid: dinput.GUID,
        input_type: InputType,
        input_id: int,
        source: EventSourceType = EventSourceType.Any,
    ):
        """hooks the button highlight to a button input"""
        jep = gremlin.event_handler.JoystickEventProcessor()
        assert isinstance(device_guid, dinput.GUID), "invalid device guid"
        assert isinstance(input_type, InputType), "invalid type"
        assert isinstance(input_id, int) and input_id > 0, "invalid input id"
        self._device_guid = device_guid
        self._input_type = input_type
        self._input_id = input_id

        jep.registerListenerUICallback(device_guid, input_type, input_id, self._handle_input_ui, mode=CallbackMode.Edit, source=source)

    def enterEvent(self, event):
        self._is_hovered = True
        self.update()  # Request a repaint
        super().enterEvent(event)

    def leaveEvent(self, event):
        self._is_hovered = False
        self.update()  # Request a repaint
        super().leaveEvent(event)

    def event(self, event):
        if event.type() == QEvent.Show:
            if self._hook_requested:
                self._do_hook()
        elif event.type() == QEvent.Hide:
            self.unhook()
        return super().event(event)

    def _do_hook(self):
        if self._hook_requested:
            el = gremlin.event_handler.EventListener()
            el.input_used_changed.connect(self._handle_used_changed)

    def unhook(self):
        if self._hook_requested:
            el = gremlin.event_handler.EventListener()
            el.input_used_changed.disconnect(self._handle_used_changed)

        jep = gremlin.event_handler.JoystickEventProcessor()
        jep.unregisterListenerUICallback(self._device_guid, self._input_type, self._input_id, self._handle_input_ui)

    def _handle_input_ui(self, event):
        # toggle highlight
        match self._input_type:
            case InputType.JoystickAxis:
                # pulse
                self.pulseHighlight()
            case InputType.JoystickButton:
                self._set_highlight_ui(event.is_pressed)

    def _handle_used_changed(self, device_guid, input_type, input_id, value: bool):
        # see if it's ours
        if device_guid != self._device_guid:
            return
        if input_type != self._input_type:
            return
        if input_id != self._input_id:
            return
        gremlin.util.InvokeUiMethod(self.setUsed, value)  # update on UI thread

    def setUsed(self, value: bool):
        """marks the button as used/unused"""
        self._used = value
        gremlin.util.InvokeUiMethod(self._repaint)

    def getUsed(self) -> bool:
        """returns the used state of the button"""
        return self._used

    def setMarker(self, value: bool):
        """sets the marker visibility on/off"""
        self._marker = value
        gremlin.util.InvokeUiMethod(self._repaint)

    def getMarker(self) -> bool:
        """returns the marker visibility state, None means not visible"""
        return self._marker

    def setHighlight(self, value: bool):
        """sets the button highlight effect on/off"""
        self._highlight = value
        if self._pulse_timer:
            self._pulse_timer.cancel()
            self._pulse_timer = None
        gremlin.util.InvokeUiMethod(self._repaint)

    def _set_highlight_ui(self, value: bool):
        """sets the button highlight effect on/off, ui thread"""
        self._highlight = value
        if self._pulse_timer:
            self._pulse_timer.cancel()
            self._pulse_timer = None
        self._repaint()

    def pulseHighlight(self, interval=0.25):
        """pulses the highlight effect on the button for a given duration"""
        if self._pulse_timer:
            self._pulse_timer.cancel()

        self._pulse_timer = threading.Timer(interval, self._stopHighlight)
        self._pulse_timer.start()
        self._highlight = True
        gremlin.util.InvokeUiMethod(self._repaint)

    def _stopHighlight(self):
        """stops the highlight effect for pulsed highlights"""
        self._highlight = False
        gremlin.util.InvokeUiMethod(self._repaint)

    def _repaint(self):
        if Shiboken.isValid(self):
            self.repaint()

    def paintEvent(self, event):
        super().paintEvent(event)

        # Create a QPainter object
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)

        color = (self._used_color or Color().greenColor()) if self._used else Color().grayColor()

        painter.setPen(QColor(color))
        painter.setBrush(QColor(color))
        painter.drawEllipse(QPoint(9, 9), 3, 3)

        w = self.width()
        h = self.height()

        if self._marker is not None:
            # marker visible
            color = Color().orangeColor() if self._marker else Color().grayColor()
            painter.setPen(QColor(color))
            painter.setBrush(QColor(color))
            painter.drawEllipse(QPoint(w - 9, 9), 3, 3)  # align RIGHT

        # highlight
        if self._highlight:
            c1 = QtGui.QColor(0, 255, 0, 32)
            c2 = QtGui.QColor(0, 255, 0, 64)

            if self._is_hovered and self._is_interactive:
                c1 = Color().getHoverColor(c1)
                c2 = Color().getHoverColor(c2)

            w2 = w / 2
            h2 = h / 2

            gradient = QtGui.QRadialGradient(QPointF(w2, h2), min(w, h) / 2, QPointF(w2, h2))

            gradient.setColorAt(0.0, c1)
            gradient.setColorAt(0.0, c2)

            painter.setPen(QtCore.Qt.NoPen)
            painter.setBrush(gradient)
            rect = QtCore.QRect(0, 0, w, h)
            painter.drawEllipse(rect)
        elif self._is_hovered and self._is_interactive:
            c = 200
            color = QtGui.QColor(c, c, c, 32)

            w2 = w / 2
            h2 = h / 2

            painter.setPen(QtCore.Qt.NoPen)
            painter.setBrush(color)
            rect = QtCore.QRect(0, 0, w, h)
            painter.drawEllipse(rect)

        painter.end()


class JoystickDeviceButtonStateWidget(QtWidgets.QGroupBox):
    """Widget representing the state of a device's buttons.  used in the input viewer and other places"""

    def __init__(self, device: DeviceSummary, parent=None):
        """Creates a new instance.

        :param device the device of which to display the button sate
        :param parent the parent of this widget
        """
        super().__init__(parent)

        self._event_times = {}
        self._device = device
        self.setObjectName("state_repeater")

        usage_state = gremlin.joystick_handling.VirtualDeviceUsageState()
        used_buttons = usage_state.used_button_list(device.device_guid) if device.is_virtual else []

        self.setTitle(f"{device_profiles.device_label(device)} - Buttons")
        is_disabled = not device.is_virtual or device.data.get("maestro_inventory_only", False)

        css = Color().cssRepeater()
        self.setStyleSheet(css)

        css = Color().cssButtonState()
        self._widget_map = {}
        self.flow_layout = QFlowLayout()
        # button_layout = QtWidgets.QGridLayout()
        profile = gremlin.shared_state.current_profile

        jep = gremlin.event_handler.JoystickEventProcessor()
        self._row_height = 0

        for input_id in device.get_button_input_ids():
            is_used = profile.isInputMapped(device.device_guid, InputType.JoystickButton, input_id) if profile else False
            is_marked = input_id in used_buttons
            used_device_guid = device.device_guid

            widget = QUsedPushButton(
                str(input_id),
                input_id,
                tooltip=device.get_button_name(input_id) if device.data.get("button_names") or device_profiles.model(device) else None,
                used=is_used,
                marker=is_marked,
                used_device_guid=used_device_guid,
                used_input_type=InputType.JoystickButton,
                used_input_id=input_id,
                callback=None if is_disabled else self._button_clicked,
                interactive=not is_disabled,
                size=38,
            )

            # hook the input
            jep.registerListenerUICallback(
                device_guid=used_device_guid,
                input_type=InputType.JoystickButton,
                input_id=input_id,
                callback=self.process_event_ui,
                mode=CallbackMode.All,
                source=_viewer_event_source(device),
            )

            widget.setStyleSheet(css)

            # widget.setDisabled(is_disabled)
            if not is_disabled:
                widget.setCheckable(True)  # set checkable for state retention

            # read the current state
            is_pressed = gremlin.joystick_handling.get_button(device, input_id)
            widget.setDown(is_pressed)
            widget.setChecked(is_pressed)
            widget._set_highlight_ui(is_pressed)
            self._widget_map[input_id] = widget

            self.flow_layout.addWidget(widget)
            if not self._row_height:
                self._row_height = widget.sizeHint().height()

        self.flow_layout.lineCountChanged.connect(self._handle_line_count_changed)
        self.main_layout = self.flow_layout
        self.setLayout(self.flow_layout)

        # self.flow_layout.setSizeConstraint(QLayout.SizeConstraint.SetFixedSize)

    @property
    def lineCount(self):
        """returns the current line count of the flow layout"""
        return self.flow_layout.lineCount

    def hasHeightForWidth(self):
        """indicate that the height of the widget depends on the width"""
        return True

    def _handle_line_count_changed(self, widget, count: int):
        """called when the line count of the flow layout changes"""
        self.updateGeometry()

    # def minimumSizeHint(self):
    #     """Provides a minimum size hint for the widget"""
    #     hint = super().minimumSizeHint()
    #     rows = max(1, self.flow_layout.lineCount)
    #     margin = 4
    #     return QtCore.QSize(hint.width(), (self._row_height + margin * 2 ) * rows )

    # def sizeHint(self):
    #     """Provides a size hint for the widget"""
    #     hint = super().sizeHint()
    #     rows = max(1, self.flow_layout.lineCount)
    #     margin = 4
    #     w = hint.width()
    #     h = (self._row_height + margin * 2 ) * rows
    #     syslog.info(f"button layout: {w}x{h}")
    #     return QtCore.QSize(w,h)

    @QtCore.Slot(object)
    def _button_clicked(self, btn):
        """called when the button is clicked"""
        input_id = btn.data
        device_guid = self._device.device_guid
        # set the button
        is_pressed = btn.isChecked()
        # is_pressed = not gremlin.joystick_handling.get_button(device_guid, input_id)

        # update the remote clients if needed
        gremlin.joystick_handling.set_button(device_guid, input_id, is_pressed, update_remote=True)

    def unhook(self):
        """Detach all button listeners before Qt tears down any children."""
        jep = gremlin.event_handler.JoystickEventProcessor()
        jep.unregisterListenerUICallback(callback=self.process_event_ui)

    def _cleanup_ui(self):
        """Release listeners and children, including partially destroyed grids."""
        self.unhook()
        widgets = tuple(self._widget_map.values())
        self._widget_map.clear()
        self._event_times.clear()
        layout = getattr(self, "main_layout", None)
        for widget in widgets:
            if Shiboken.isValid(widget):
                if layout is not None and Shiboken.isValid(layout):
                    layout.removeWidget(widget)
                gremlin.util.delete_widget(widget)

    def process_event_ui(self, event):
        """Updates state visualization based on the given event.

        :param event the event with which to update the state display
        """
        assert gremlin.util.is_ui_thread()
        if not Shiboken.isValid(self):
            self.unhook()
            return
        input_type = event.getInputType()
        if event.device_guid == self._device.device_guid and input_type == InputType.JoystickButton and event.identifier in self._widget_map:
            # is_pressed = event.is_pressed if event.is_pressed is not None else event.current
            state = event.is_pressed if event.is_pressed is not None else False
            widget = self._widget_map[event.identifier]
            if not Shiboken.isValid(widget):
                self._widget_map.pop(event.identifier, None)
                self._event_times.pop(event.identifier, None)
                gremlin.event_handler.JoystickEventProcessor().unregisterListenerUICallback(
                    device_guid=self._device.device_guid,
                    input_type=InputType.JoystickButton,
                    input_id=event.identifier,
                    callback=self.process_event_ui,
                )
                return
            with QtCore.QSignalBlocker(widget):
                widget.setChecked(state)
                widget.setDown(state)
            widget._set_highlight_ui(state)
            self._event_times[event.identifier] = time.time()


class QRowSelectorFrame(QtWidgets.QFrame):
    selected_changed = QtCore.Signal(object)

    def __init__(self, data=None, parent=None, selected=False):
        super().__init__(parent)
        self._emit = False
        self._selected = not selected  # force an update to the stylesheet
        self.selected = selected
        self._data = data
        self._emit = True
        self.installEventFilter(self)
        self._selectable = True

        border_color = Color().borderColor()
        background_color = Color().actionBackgroundColor()
        css = f"Qframe {{ border 1px solid {border_color}; border-top: none; background-color:{background_color} }}"
        self.setStyleSheet(css)

    def setSelectable(self, value):
        self._selectable = value

    def getSelectable(self):
        return self._selectable

    def eventFilter(self, widget, event):
        """ensure line changes are saved"""
        t = event.type()
        if self._selectable and t == QtCore.QEvent.Type.MouseButtonPress:
            self.selected = not self.selected
        return False

    @property
    def selected(self):
        return self._selected

    @selected.setter
    def selected(self, value):
        # change selection mode
        if value != self._selected:
            self._selected = value

            if value:
                background_color = Color().selectColor()
            else:
                background_color = Color().actionBackgroundColor()

            style = f"QRowSelectorFrame{{background-color: {background_color}; }}"
            self.setStyleSheet(style)
            if self._emit:
                self.selected_changed.emit(self)

    @property
    def data(self):
        return self._data

    @data.setter
    def data(self, value):
        self._data = value


def get_text_width(text, percent=30):
    """gets the average text width"""
    lbl = QtWidgets.QLabel("W")
    # width = lbl.sizeHint().width()
    char_width = lbl.fontMetrics().averageCharWidth()
    width = char_width * (len(text) if text else 1)
    if percent:
        width += int(width * percent / 100)
    return width


def get_text_height(text=None):
    """gets the average text width"""
    lbl = QtWidgets.QLabel(text if text else "M")
    fm = lbl.fontMetrics()
    rect = fm.boundingRect(QtCore.QRect(0, 0, 100, 100), QtCore.Qt.TextWordWrap, lbl.text())
    return rect.height()


def get_char_width(count=1):
    return get_text_width("W") * count


class QIconCheckbox(QCheckBox):
    """custom checkbox icons for checked/unchecked"""

    def __init__(
        self,
        checked_icon,
        unchecked_icon,
        size=24,
        parent=None,
    ):
        """:param checked_icon: QIcon for the checked state
        :param unchecked_icon: QIcon for the unchecked state
        :param size: size in pixels (height and width)
        :param parent: owner widget
        """

        super().__init__(parent)
        self._checked_pixmap = Icons.to_pixmap(checked_icon, pixels=size) if checked_icon else None
        self._unchecked_pixmap = Icons.to_pixmap(unchecked_icon, pixels=size) if unchecked_icon else None
        self._size = size

    def sizeHint(self):
        return QSize(self._size, self._size)

    def paintEvent(self, e: QPaintEvent):

        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)

        pixmap = self._checked_pixmap if self.isChecked() else self._unchecked_pixmap
        p.drawPixmap(0, 0, pixmap)
        p.end()


class QToggle(QCheckBox):
    _transparent_pen = QPen(Qt.transparent)
    _light_grey_pen = QPen(Qt.lightGray)

    def __init__(
        self,
        parent=None,
        bar_color=Qt.gray,
        checked_color="#8FBC8F",
        handle_color=Qt.white,
    ):
        super().__init__(parent)

        # Save our properties on the object via self, so we can access them later
        # in the paintEvent.
        self._bar_brush = QBrush(bar_color)
        self._bar_checked_brush = QBrush(QColor(checked_color).lighter())

        self._handle_brush = QBrush(handle_color)
        self._handle_checked_brush = QBrush(QColor(checked_color))

        # Setup the rest of the widget.

        self.setContentsMargins(8, 0, 8, 0)
        self._handle_position = 0

        self.stateChanged.connect(self.handle_state_change)

    def sizeHint(self):
        return QSize(48, 32)

    def hitButton(self, pos: QPoint):
        return self.contentsRect().contains(pos)

    def paintEvent(self, e: QPaintEvent):

        contRect = self.contentsRect()
        handleRadius = round(0.24 * contRect.height())

        # syslog.info("toggle paint start")

        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)

        p.setPen(self._transparent_pen)
        barRect = QRectF(0, 0, contRect.width() - handleRadius, 0.40 * contRect.height())
        barRect.moveCenter(contRect.center())
        rounding = barRect.height() / 2

        # the handle will move along this line
        trailLength = contRect.width() - 2 * handleRadius
        xPos = contRect.x() + handleRadius + trailLength * self._handle_position

        if self.isChecked():
            p.setBrush(self._bar_checked_brush)
            p.drawRoundedRect(barRect, rounding, rounding)
            p.setBrush(self._handle_checked_brush)

        else:
            p.setBrush(self._bar_brush)
            p.drawRoundedRect(barRect, rounding, rounding)
            p.setPen(self._light_grey_pen)
            p.setBrush(self._handle_brush)

        p.drawEllipse(QPointF(xPos, barRect.center().y()), handleRadius, handleRadius)

        p.end()

        # syslog.info("toggle paint end")

    @Slot(int)
    def handle_state_change(self, value):
        self._handle_position = 1 if value else 0

    @Property(float)
    def handle_position(self):
        return self._handle_position

    @handle_position.setter
    def handle_position(self, pos):
        """change the property
        we need to trigger QWidget.update() method, either by:
            1- calling it here [ what we're doing ].
            2- connecting the QPropertyAnimation.valueChanged() signal to it.
        """
        self._handle_position = pos
        self.update()

    @Property(float)
    def pulse_radius(self):
        return self._pulse_radius

    @pulse_radius.setter
    def pulse_radius(self, pos):
        self._pulse_radius = pos
        self.update()


class QLockToggle(QWidget):
    """toggle for a lock"""

    def __init__(self, parent=None):
        super().__init__(parent)

        main_layout = QtWidgets.QVBoxLayout(self)
        self._toggle_widget = QToggle()
        label = QtWidgets.QLabel()
        label.setPixmap(Pixmaps().warningIconPixmap)
        main_layout.addWidget(label)


class QAnimatedToggle(QToggle):
    _transparent_pen = QPen(Qt.transparent)
    _light_grey_pen = QPen(Qt.lightGray)

    def __init__(
        self,
        *args,
        pulse_unchecked_color="#44999999",
        pulse_checked_color="#4400B0EE",
        **kwargs,
    ):

        self._pulse_radius = 0

        super().__init__(*args, **kwargs)

        self.animation = QPropertyAnimation(self, b"handle_position", self)
        self.animation.setEasingCurve(QEasingCurve.InOutCubic)
        self.animation.setDuration(200)  # time in ms

        self.pulse_anim = QPropertyAnimation(self, b"pulse_radius", self)
        self.pulse_anim.setDuration(350)  # time in ms
        self.pulse_anim.setStartValue(10)
        self.pulse_anim.setEndValue(20)

        self.animations_group = QSequentialAnimationGroup()
        self.animations_group.addAnimation(self.animation)
        self.animations_group.addAnimation(self.pulse_anim)

        self._pulse_unchecked_animation = QBrush(QColor(pulse_unchecked_color))
        self._pulse_checked_animation = QBrush(QColor(pulse_checked_color))

    @Slot(int)
    def handle_state_change(self, value):
        self.animations_group.stop()
        if value:
            self.animation.setEndValue(1)
        else:
            self.animation.setEndValue(0)
        self.animations_group.start()

    def paintEvent(self, e: QPaintEvent):

        # syslog.info("animated toggle paint start")

        contRect = self.contentsRect()
        handleRadius = round(0.24 * contRect.height())

        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)

        p.setPen(self._transparent_pen)
        barRect = QRectF(0, 0, contRect.width() - handleRadius, 0.40 * contRect.height())
        barRect.moveCenter(contRect.center())
        rounding = barRect.height() / 2

        # the handle will move along this line
        trailLength = contRect.width() - 2 * handleRadius

        xPos = contRect.x() + handleRadius + trailLength * self._handle_position

        if self.pulse_anim.state() == QPropertyAnimation.Running:
            p.setBrush(self._pulse_checked_animation if self.isChecked() else self._pulse_unchecked_animation)
            p.drawEllipse(
                QPointF(xPos, barRect.center().y()),
                self._pulse_radius,
                self._pulse_radius,
            )

        if self.isChecked():
            p.setBrush(self._bar_checked_brush)
            p.drawRoundedRect(barRect, rounding, rounding)
            p.setBrush(self._handle_checked_brush)

        else:
            p.setBrush(self._bar_brush)
            p.drawRoundedRect(barRect, rounding, rounding)
            p.setPen(self._light_grey_pen)
            p.setBrush(self._handle_brush)

        p.drawEllipse(QPointF(xPos, barRect.center().y()), handleRadius, handleRadius)

        p.end()

        # syslog.info("animated toggle paint end")


class QToggleText(QWidget):
    """switched checkbox"""

    clicked = QtCore.Signal()

    def __init__(self, text=None, parent=None):
        super().__init__(parent)
        self.main_layout = QtWidgets.QHBoxLayout(self)
        self._button = QToggle()
        self.main_layout.addWidget(self._button)
        self._label = QtWidgets.QLabel()
        self.main_layout.addWidget(self._label)
        self.main_layout.addStretch()
        if text is not None:
            self._label.setText(text)
        self._button.clicked.connect(self._clicked_cb)

    @QtCore.Slot()
    def _clicked_cb(self):
        self.clicked.emit()

    def text(self):
        return self._label.text()

    def setText(self, value):
        self._label.setText(value)

    def isChecked(self):
        return self._button.isChecked()

    def setChecked(self, value):
        self._button.setChecked(value)

    @property
    def value(self):
        return self._button.isChecked()

    @value.setter
    def value(self, checked: bool):
        self._button.setChecked(checked)


class QDelayWidget(QWidget):
    """widget to collect a delay time in milliseconds"""

    valueChanged = QtCore.Signal(int)  # fired when the value changes
    invalid = QtCore.Signal()  # fires when the input is invalid

    def __init__(
        self,
        value=250,
        min_value_seconds=0,
        max_value_seconds=60,
        is_seconds=False,  # true if value is given in seconds, false if in milliseconds
        callback=None,
        invalid_callback=None,
        validation_callback=None,
        show_shortcuts=True,
        parent=None,
        label=None,
        tooltip=None,
        show_zero=False,
        shortcut_map: {str, float} = None,
        display_in_seconds=False,  # true if the value should be displayed in seconds, false if in milliseconds
    ):
        """
        Delay widget for specifying a time interval in milliseconds or seconds.

        :params value: default delay in milliseconds or seconds depending on is_seconds flag
        :params min_value_seconds: minimum allowed delay in seconds
        :params max_value_seconds: maximum allowed delay in seconds
        :params is_seconds: if True, the value is interpreted as seconds, otherwise as milliseconds
        :params callback: function receiving the new delay value
        :params invalid_callback: no-argument function called when the input is invalid
        :params validation_callback: function receiving the proposed delay and returning whether it is valid
        :params show_shortcuts: whether to show shortcut buttons for common delay values
        :params parent: parent widget
        :params label: label for the delay input
        :params tooltip: tooltip for the delay input
        :params show_zero: whether to show the "0s" shortcut
        :params shortcut_map: custom shortcut map for delay values dict of label, values (float)


        """
        super().__init__(parent)
        self._value = value
        self._supressed = False
        self.main_layout = QtWidgets.QHBoxLayout(self)
        self.main_layout.setContentsMargins(0, 0, 0, 0)
        self._callback = callback  # callback when value change
        self._invalid_callback = invalid_callback  # callback on invalid input
        self._validation_callback = validation_callback  # callback that accepts a value and returns True if the value can be used

        self._is_seconds = is_seconds
        self._display_in_seconds = display_in_seconds
        self._max_value = max_value_seconds * 1000  # max value possible
        self._min_value = min_value_seconds * 1000  # min value

        width = get_char_width(8)
        self.delay_label = QtWidgets.QLabel(label) if label else None
        if self._display_in_seconds:
            self._delay_widget = QFloatLineEdit(
                value=value,
                min_range=self._min_value / 1000.0,
                max_range=self._max_value / 1000.0,
                callback=self._value_changed,
            )
        else:
            if is_seconds:
                value = value / 1000.0
            self._delay_widget = QIntLineEdit(value=value, min_range=self._min_value, max_range=self._max_value, callback=self._value_changed)
            self._delay_widget.invalid.connect(self._handle_invalid_input)

        self._delay_widget.setMaximumWidth(width)

        if label:
            widgets = [self.delay_label, self._delay_widget]
        else:
            widgets = [self._delay_widget]

        self.main_layout.addWidget(getHContainer(widgets, widget_only=True))

        self._shortcut_buttons = {}
        if show_shortcuts:
            if shortcut_map is not None:
                shortcuts = shortcut_map  # use direct

            else:
                shortcuts = {
                    "0s": 0,
                    "1/10s": 100,
                    "1/8s": 125,
                    "1/4s": 250,
                    "1/2s": 500,
                    "3/4s": 750,
                    "1s": 1000,
                }
                if not show_zero:
                    del shortcuts["0s"]

            for lbl, value in shortcuts.items():
                self._shortcut_buttons[lbl] = QDataPushButton(lbl, data=value, callback=self._handle_shortcut)

            self.main_layout.addWidget(getHContainer(list(self._shortcut_buttons.values()), widget_only=True))

        self.main_layout.addStretch()

        if tooltip:
            self.setToolTip(tooltip)

    def setShortcutVisible(self, label: str, visible: bool):
        self._shortcut_buttons[label].setVisible(visible)

    def _handle_shortcut(self, widget):
        value = widget.data
        self.setValue(value)

    def setSuppressed(self, value: bool):
        """supresses events when on"""
        self._supressed = value

    def unhook(self):
        self._supressed = True

    def isValid(self) -> bool:
        """true if the delay value is valid"""
        return self._delay_widget.isValid()

    def _handle_invalid_input(self):
        if not self._supressed:
            if self._invalid_callback:
                self._invalid_callback()

            self.invalid.emit()

    def setSecondsMode(self, enabled: bool):
        self._is_seconds = enabled

    def value(self):
        """gets the delay in milliseconds"""
        return self._value

    def setValue(self, value: float, emit=True):
        """sets the widget value
        :param value: value in ms or in seconds if the widget mode is set to seconds, milliseconds if set to not display in seconds
        """
        if self._validation_callback and not self._validation_callback(value):
            return
        if value >= 0 and value != self._value:
            self._value = value
            self._delay_widget.pushSuppressed()
            self._delay_widget.setValue(value)
            self._delay_widget.popSuppressed()
            if emit and not self._supressed:
                if self._callback:
                    self._callback(value)
                self.valueChanged.emit(value)

    def setLabel(self, text: str):
        if self.delay_label:
            self.delay_label.setText(text)

    @QtCore.Slot(int)
    @QtCore.Slot(float)
    def _value_changed(self, value: float):
        if self._validation_callback and not self._validation_callback(value):
            self._delay_widget.setSuppressed(True)
            self._delay_widget.setValue(self._value)
            self._delay_widget.setSuppressed(False)
            return
        self._value = value
        if not self._supressed:
            if self._callback:
                self._callback(value)
            self.valueChanged.emit(value)


@SingletonDecorator
class QHelper:
    def __init__(self, show_percent=False, decimals=3, single_step=0.01):
        self._show_percent = show_percent
        self._decimals = decimals
        self._single_step = single_step
        self._min_range = -1.0
        self._max_range = 1.0

    @property
    def decimals(self):
        if self.show_percent:
            return 2
        return self._decimals

    @decimals.setter
    def decimals(self, value):
        self._decimals = value

    @property
    def single_step(self):
        if self.show_percent:
            return 0.1
        return self._single_step

    @property
    def min_range(self):
        """current min range"""
        return self._min_range

    @min_range.setter
    def min_range(self, value):
        self._min_range = value

    @property
    def max_range(self):
        """current max range"""
        return self._max_range

    @max_range.setter
    def max_range(self, value):
        self._max_range = value

    @property
    def show_percent(self):
        return self._show_percent

    @show_percent.setter
    def show_percent(self, value):
        self._show_percent = value

    def get_double_spinbox(self, id, value, min_range=-1.0, max_range=1.0) -> DynamicDoubleSpinBox:
        """creates a double spin box formatted for the display mode"""
        show_percent = self.show_percent
        assert isinstance(id, str)
        sb_widget = DynamicDoubleSpinBox(data=id)
        if show_percent:
            sb_widget.setMinimum(0)
            sb_widget.setMaximum(100)
            sb_widget.setDecimals(2)
            sb_widget.setSingleStep(0.1)
        else:
            sb_widget.setRange(min_range, max_range)
            sb_widget.setDecimals(self.decimals)
            sb_widget.setSingleStep(self.single_step)

        sb_widget.setValue(value)

        return sb_widget

    def to_value(self, value):
        """returns a [-1,+1] value converted to the range output"""
        if self.show_percent:
            return gremlin.util.scale_to_range(value, target_min=0, target_max=100)
        else:
            return gremlin.util.scale_to_range(value, target_min=self.min_range, target_max=self.max_range)


class QDoubleClickSpinBox(QtWidgets.QSpinBox):
    """double click to reset spinbox"""

    doubleClick = QtCore.Signal()

    def __init__(self, parent=None):
        super().__init__(parent=None)
        self.installEventFilter(self)

    def eventFilter(self, object, event):
        t = event.type()
        if t == QtCore.QEvent.Type.MouseButtonDblClick:
            self.doubleClick.emit()
        return False


class QFloatSpinBox(QtWidgets.QDoubleSpinBox):
    """Compact decimal editor with Qt's spin box range validation."""

    def __init__(self, parent=None, *, decimals=3):
        super().__init__(parent)
        self.setDecimals(decimals)
        self.setSizePolicy(QtWidgets.QSizePolicy.Policy.Maximum, QtWidgets.QSizePolicy.Policy.Fixed)


class DualSlider(QWidget):
    """Slider widget which provides two sliders to define a range. The
    lower and upper slider cannot pass through each other."""

    # Signal emitted when a value changes. (Handle, Value)
    valueChanged = QtCore.Signal(int, int)
    # Signal emitted when a handle is pressed (Handle)
    sliderPressed = QtCore.Signal(int)
    # Signal emitted when a handle is moved (Handle, Value)
    sliderMoved = QtCore.Signal(int, int)
    # Signal emitted when a handle is released (Handle)
    sliderReleased = QtCore.Signal(int)

    # Enumeration of handle codes used by the widget
    LowerHandle = 1
    UpperHandle = 2

    def __init__(self, parent=None):
        """Creates a new instance.

        :param parent the parent widget
        """
        super().__init__(parent)

        self._lower_position = 0
        self._upper_position = 100
        self._range = [0, 100]
        self._active_handle = None

    def setRange(self, min_val, max_val):
        """Sets the range of valid values of the slider.

        :param min_val the minimum value any slider can take on
        :param max_val the maximum value any slider can take on
        """
        if min_val > max_val:
            min_val, max_val = max_val, min_val
        self._range = [min_val, max_val]
        self._lower_position = min_val
        self._upper_position = max_val

    def range(self):
        """Returns the range, i.e. minimum and maximum of accepted
        values.

        :return pair containing (minimum, maximum) allowed values
        """
        return self._range

    def setPositions(self, lower, upper):
        """Sets the position of both handles.

        :param lower value of the lower handle
        :param upper value of the upper handle
        """
        lower = self._constrain_value(self.LowerHandle, lower)
        upper = self._constrain_value(self.UpperHandle, upper)
        self._lower_position = lower
        self._upper_position = upper
        self.valueChanged.emit(self.LowerHandle, lower)
        self.valueChanged.emit(self.UpperHandle, upper)
        self.update()

    def positions(self):
        """Returns the positions of both handles.

        :return tuple containing the values of (lower, upper) handle
        """
        return [self._lower_position, self._upper_position]

    def setLowerPosition(self, value):
        """Sets the position of the lower handle.

        :param value the new value of the lower handle
        """
        value = self._constrain_value(self.LowerHandle, value)
        self._lower_position = value
        self.valueChanged.emit(self.LowerHandle, value)
        self.update()

    def setUpperPosition(self, value):
        """Sets the position of the upper handle.

        :param value the new value of the upper handle
        """
        value = self._constrain_value(self.UpperHandle, value)
        self._upper_position = value
        self.valueChanged.emit(self.UpperHandle, value)
        self.update()

    def lowerPosition(self):
        """Returns the position of the lower handle.

        :return position of the lower handle
        """
        return self._lower_position

    def upperPosition(self):
        """Returns the position of the upper handle.

        :return position of the upper handle
        """
        return self._upper_position

    def _get_common_option(self):
        """Returns a QStyleOptionSlider object with the common options
        already specified.

        :return pre filled options object
        """
        option = QtWidgets.QStyleOptionSlider()
        option.initFrom(self)
        option.minimum = self._range[0]
        option.maximum = self._range[1]
        return option

    def _constrain_value(self, handle, value):
        """Returns a value constraint such that it is valid in the given
        setting.

        :param handle the handle for which this value is intended
        :param value the desired value for the handle
        :return a value constrained such that it is valid for the
            slider's current state
        """
        slider = self.style().subControlRect(
            QtWidgets.QStyle.CC_Slider,
            self._get_common_option(),
            QtWidgets.QStyle.SC_SliderHandle,
        )

        if handle == self.LowerHandle:
            return gremlin.util.clamp(
                value,
                self._range[0],
                self._upper_position - self._width_to_logical(slider.width()),
            )
        else:
            return gremlin.util.clamp(
                value,
                self._lower_position + self._width_to_logical(slider.width()),
                self._range[1],
            )

    def _width_to_logical(self, value):
        """Converts a width in pixels to the logical representation.

        :param value the width in pixels
        :return logical value corresponding to the provided width
        """
        groove_rect = self.style().subControlRect(
            QtWidgets.QStyle.CC_Slider,
            self._get_common_option(),
            QtWidgets.QStyle.SC_SliderGroove,
        )
        return round((value / groove_rect.width()) * (self._range[1] - self._range[0]))

    def _position_to_logical(self, pos):
        """Converts a pixel position on a slider to it's logical
        representation.

        :param pos the pixel position on the slider
        :return logical representation of the position on the slider
        """
        groove_rect = self.style().subControlRect(
            QtWidgets.QStyle.CC_Slider,
            self._get_common_option(),
            QtWidgets.QStyle.SC_SliderGroove,
        )

        return QtWidgets.QStyle.sliderValueFromPosition(
            self._range[0],
            self._range[1],
            pos - groove_rect.left(),
            groove_rect.right() - groove_rect.left(),
        )

    def sizeHint(self):
        """Returns the size hint for the widget in its current state.

        :return hint about the correct size of this widget
        """
        return QtWidgets.QSlider().sizeHint()

    def minimumSizeHint(self):
        """Returns the minimal size of this widget.

        :return minimal size of this widget
        """
        return QtCore.QSize(31, 17)

    def mousePressEvent(self, evt):
        """Tracks active state of the handles.

        :param evt the mouse event
        """
        position = QtCore.QPoint(evt.pos().x(), evt.pos().y())
        option = QtWidgets.QStyleOptionSlider(self._get_common_option())
        option.sliderPosition = self._lower_position
        option.sliderValue = self._lower_position
        option.subControls = QtWidgets.QStyle.SC_SliderHandle

        control = self.style().hitTestComplexControl(QtWidgets.QStyle.CC_Slider, option, position)
        lower_clicked = False
        if control == QtWidgets.QStyle.SC_SliderHandle:
            lower_clicked = True

        option.sliderPosition = self._upper_position
        option.sliderValue = self._upper_position
        control = self.style().hitTestComplexControl(QtWidgets.QStyle.CC_Slider, option, position)
        upper_clicked = False
        if control == QtWidgets.QStyle.SC_SliderHandle:
            upper_clicked = True

        if lower_clicked:
            self._active_handle = self.LowerHandle
            self.sliderPressed.emit(self.LowerHandle)
        elif upper_clicked:
            self._active_handle = self.UpperHandle
            self.sliderPressed.emit(self.UpperHandle)
        else:
            self._active_handle = None

        self.update()

    def mouseReleaseEvent(self, evt):
        """Ensures active handles get released.

        :param evt the mouse event
        """
        if self._active_handle is not None:
            self.sliderReleased.emit(self._active_handle)
            self._active_handle = None
            self.update()

    def mouseMoveEvent(self, evt):
        """Updates the position of the active slider if applicable.

        :param evt the mouse event
        """
        if self._active_handle:
            value = self._position_to_logical(evt.pos().x())
            if self._active_handle == self.LowerHandle:
                self._lower_position = self._constrain_value(self.LowerHandle, value)
                value = self._lower_position
            elif self._active_handle == self.UpperHandle:
                self._upper_position = self._constrain_value(self.UpperHandle, value)
                value = self._upper_position
            self.valueChanged.emit(self._active_handle, value)
            self.sliderMoved.emit(self._active_handle, value)
            self.update()

    def paintEvent(self, evt):
        """Repaints the entire widget.

        :param evt the paint event
        """

        # syslog.info("dual slider paint start")

        painter = QtWidgets.QStylePainter(self)

        common_option = self._get_common_option()

        # Draw the groove for the handles to move on
        option = QtWidgets.QStyleOptionSlider(common_option)
        option.subControls = QtWidgets.QStyle.SC_SliderGroove
        painter.drawComplexControl(QtWidgets.QStyle.CC_Slider, option)

        # Draw lower handle
        option_lower = QtWidgets.QStyleOptionSlider(common_option)
        option_lower.sliderPosition = self._lower_position
        option_lower.sliderValue = self._lower_position
        option_lower.subControls = QtWidgets.QStyle.SC_SliderHandle

        # Draw upper handle
        option_upper = QtWidgets.QStyleOptionSlider(common_option)
        option_upper.sliderPosition = self._upper_position
        option_upper.sliderValue = self._upper_position
        option_upper.subControls = QtWidgets.QStyle.SC_SliderHandle

        if self._active_handle:
            if self._active_handle == self.LowerHandle:
                option = option_lower
            else:
                option = option_upper
            option.activeSubControls = QtWidgets.QStyle.SC_SliderHandle
            option.state |= QtWidgets.QStyle.State_Sunken

        painter.drawComplexControl(QtWidgets.QStyle.CC_Slider, option_lower)
        painter.drawComplexControl(QtWidgets.QStyle.CC_Slider, option_upper)

        painter.end()

        # syslog.info("dual slider paint end")


class QCustomFlowLayout(QtWidgets.QLayout):
    def __init__(self, parent=None):
        super().__init__(parent)

        if parent is not None:
            self.setContentsMargins(QtCore.QMargins(0, 0, 0, 0))

        self._item_list = []

    def __del__(self):
        item = self.takeAt(0)
        while item:
            item = self.takeAt(0)

    def addItem(self, item):
        self._item_list.append(item)

    def count(self):
        return len(self._item_list)

    def itemAt(self, index):
        if 0 <= index < len(self._item_list):
            return self._item_list[index]

        return None

    def takeAt(self, index):
        if 0 <= index < len(self._item_list):
            return self._item_list.pop(index)

        return None

    def expandingDirections(self):
        return Qt.Orientation(0)

    def hasHeightForWidth(self):
        return True

    def heightForWidth(self, width):
        height = self._do_layout(QtCore.QRect(0, 0, width, 0), True)
        return height

    def setGeometry(self, rect):
        super().setGeometry(rect)
        self._do_layout(rect, False)

    def sizeHint(self):
        return self.minimumSize()

    def minimumSize(self):
        size = QSize()

        for item in self._item_list:
            size = size.expandedTo(item.minimumSize())

        size += QSize(2 * self.contentsMargins().top(), 2 * self.contentsMargins().top())
        return size

    def _do_layout(self, rect, test_only):
        x = rect.x()
        y = rect.y()
        line_height = 0
        spacing = self.spacing()

        for item in self._item_list:
            style = item.widget().style()
            layout_spacing_x = style.layoutSpacing(
                QtWidgets.QSizePolicy.PushButton,
                QtWidgets.QSizePolicy.PushButton,
                Qt.Orientation.Horizontal,
            )
            layout_spacing_y = style.layoutSpacing(
                QtWidgets.QSizePolicy.PushButton,
                QtWidgets.QSizePolicy.PushButton,
                Qt.Vertical,
            )
            space_x = spacing + layout_spacing_x
            space_y = spacing + layout_spacing_y
            next_x = x + item.sizeHint().width() + space_x
            if next_x - space_x > rect.right() and line_height > 0:
                x = rect.x()
                y = y + line_height + space_y
                next_x = x + item.sizeHint().width() + space_x
                line_height = 0

            if not test_only:
                item.setGeometry(QtCore.QRect(QPoint(x, y), item.sizeHint()))

            x = next_x
            line_height = max(line_height, item.sizeHint().height())

        return y + line_height - rect.y()


class QFlowLayout(QtWidgets.QLayout):
    """flow layout"""

    lineCountChanged = QtCore.Signal(QWidget, int)  # fires when line count changes

    def __init__(self, parent=None):
        super().__init__(parent)

        if parent is not None:
            self.setContentsMargins(QMargins(0, 0, 0, 0))

        self._item_list = []
        self._line_count = 0  # number of lines in the layout

    def __del__(self):
        self.clear()

    def clear(self):
        """removes all widgets"""
        item = self.takeAt(0)
        while item:
            item = self.takeAt(0)

    def addItem(self, item):
        self._item_list.append(item)

    def insertWidget(self, index: int, widget):
        """inserts a widget at the given index (negative or out of range appends)"""
        self.addChildWidget(widget)
        item = QtWidgets.QWidgetItem(widget)
        if index < 0 or index > len(self._item_list):
            index = len(self._item_list)
        self._item_list.insert(index, item)
        self.invalidate()

    def count(self):
        return len(self._item_list)

    def itemAt(self, index):
        if 0 <= index < len(self._item_list):
            return self._item_list[index]

        return None

    def takeAt(self, index):
        if 0 <= index < len(self._item_list):
            return self._item_list.pop(index)
        return None

    def sizeTable(self):
        """gets the actual size of each widget in the layout"""
        return [(widget.width(), widget.height()) for widget in [item.widget() for item in self._item_list]]

    def expandingDirections(self):
        return Qt.Orientation(0)

    def hasHeightForWidth(self):
        return True

    def heightForWidth(self, width):
        margins = self.contentsMargins()
        rect = QRect(0, 0, width, 0).marginsRemoved(margins)
        return self._do_layout(rect, True) + margins.top() + margins.bottom()

    def setGeometry(self, rect):
        super().setGeometry(rect)
        self._do_layout(rect.marginsRemoved(self.contentsMargins()), False)

    def sizeHint(self):
        return self.minimumSize()

    def minimumSize(self):
        size = QSize()

        for item in self._item_list:
            size = size.expandedTo(item.minimumSize())

        margins = self.contentsMargins()
        return size + QSize(margins.left() + margins.right(), margins.top() + margins.bottom())

    @property
    def lineCount(self):
        return self._line_count

    def _do_layout(self, rect, test_only):
        x = rect.x()
        y = rect.y()
        right = rect.x() + rect.width()
        line_height = 0
        line_count = 1
        spacing = self.spacing()
        style_spacing = {}

        for item in self._item_list:
            item_size = item.sizeHint()
            style = item.widget().style()
            spaces = style_spacing.get(style)
            if spaces is None:
                spaces = (
                    spacing
                    + style.layoutSpacing(
                        QSizePolicy.ControlType.PushButton,
                        QSizePolicy.ControlType.PushButton,
                        Qt.Orientation.Horizontal,
                    ),
                    spacing + style.layoutSpacing(QSizePolicy.ControlType.PushButton, QSizePolicy.ControlType.PushButton, Qt.Orientation.Vertical),
                )
                style_spacing[style] = spaces
            space_x, space_y = spaces
            next_x = x + item_size.width() + space_x
            if next_x - space_x > right and line_height > 0:
                x = rect.x()
                y = y + line_height + space_y
                next_x = x + item_size.width() + space_x
                line_height = 0
                line_count += 1

            if not test_only:
                item.setGeometry(QRect(QPoint(x, y), item_size))

            x = next_x
            line_height = max(line_height, item_size.height())

        if not test_only and line_count != self._line_count:
            self._line_count = line_count
            self.lineCountChanged.emit(self.parentWidget(), line_count)
        return y + line_height - rect.y()


class QManualLayout(QtWidgets.QLayout):
    """manual layout"""

    def __init__(self, callback: Callable, parent=None):
        """Creates a new manual layout.

        :param callback: a callable to be used for layout updates
        :param parent: the parent widget
        """
        super().__init__(parent)
        self._item_list = []
        self.setContentsMargins(0, 0, 0, 0)
        self.setSpacing(0)
        self._callback = callback
        self._desired_size = QSize()

    def addItem(self, item):
        self._item_list.append(item)

    def count(self):
        return len(self._item_list)

    def itemAt(self, index):
        if 0 <= index < len(self._item_list):
            return self._item_list[index]
        return None

    def takeAt(self, index):
        if 0 <= index < len(self._item_list):
            return self._item_list.pop(index)
        return None

    def setGeometry(self, rect):
        super().setGeometry(rect)
        if not self._item_list:
            return
        self._do_layout(rect, False)

    def _do_layout(self, rect, test_only):
        for item in self._item_list:
            widget = item.widget()
            wr: QRect = self._callback(widget)
            item.setGeometry(wr)

    def sizeHint(self):
        width = 0
        height = 0
        for item in self._item_list:
            size = item.sizeHint()
            width = max(width, size.width())
            height += size.height()
        self._desired_size = QSize(width, height)
        return self._desired_size


class QFlowWidget(QWidget):
    """flow layout widget"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.main_layout = QFlowLayout(self)

    def addWidget(self, widget):
        """adds widget to the flow layout"""
        self.main_layout.addWidget(widget)

    def insertWidget(self, index: int, widget):
        """inserts a widget at the given index in the flow layout"""

    def removeWidget(self, widget):
        """removes a widget from the flow layout"""
        self.main_layout.removeWidget(widget)

    def clear(self):
        """removes all widgets from the contents"""
        self.main_layout.clear()

    def getWidgets(self) -> list:
        """gets a list of widgets in the flow widget"""
        return gremlin.util.get_layout_widgets(self.main_layout)

    def count(self):
        """returns the number of widgets in the flow layout"""
        return len(self.getWidgets())


class QBubble(QtWidgets.QLabel):
    def __init__(self, text):
        super().__init__(text)
        self.word = text
        self.setContentsMargins(5, 5, 5, 5)

    def paintEvent(self, event):

        # syslog.info("bubble paint start")
        p = QtGui.QPainter(self)
        p.setRenderHint(QtGui.QPainter.Antialiasing, True)
        p.drawRoundedRect(0, 0, self.width() - 1, self.height() - 1, 5, 5)
        p.end()
        super().paintEvent(event)

        # syslog.info("bubble paint end")


class ActionLabel(QtWidgets.QLabel):
    """Handles showing the correct icon for the given action.  This control is used to display action icons in the input item."""

    def __init__(self, action_entry, parent=None):
        """Creates a new label for the given entry.

        :param action_entry: the entry to create the label for
        :param parent: the parent
        """
        QtWidgets.QLabel.__init__(self, parent)
        self._action = action_entry
        if self._action is not None:
            self._action.icon_changed.connect(self._update_icon)

        background_color = Color().actionIconBackgroundColor()
        border_color = Color().keyBorderColor()
        self.setStyleSheet(f"QLabel {{ border: 1px solid {border_color}; border-radius: 4px; padding: 1px; background-color: {background_color}; }}")
        self._update_icon()

    def _update_icon(self):
        """updates the icon"""
        icon = self._action.icon()
        if self._action:
            is_valid = self._action.hasOutput()
            self.setToolTip(self._action.display_name())

        if icon is None:
            icon = load_icon("fa6.circle-question")

        self._width = 20
        if isinstance(icon, str):
            # convert to icon if a path is given
            icon = load_icon(icon)

        if isinstance(icon, QtGui.QIcon):
            pixmap = icon.pixmap(self._width)
        else:
            pixmap = QtGui.QPixmap(icon)

        # mark the icon if not valid

        pixmap = pixmap.scaled(self._width, self._width, QtCore.Qt.KeepAspectRatio)

        if not is_valid:
            # mark the icon with a red border
            painter = QtGui.QPainter(pixmap)
            painter.setRenderHint(QtGui.QPainter.Antialiasing, True)
            painter.setPen(QtGui.QPen(QtCore.Qt.red, 2))
            painter.drawLine(0, 0, pixmap.width(), pixmap.height())
            painter.end()

        self.setPixmap(pixmap)
        self.setAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)


class QContentWidget(QWidget):
    """a widget that fires a resize event when its size changes"""

    resized = QtCore.Signal(int, int)

    def __init__(self, parent=None):
        super().__init__(parent)

    def resizeEvent(self, event):
        size = event.size()
        width = size.width()
        height = size.height()
        self.resized.emit(width, height)
        super().resizeEvent(event)


class QVContentWidget(QContentWidget):
    def __init__(self, parent=None):
        super().__init__(parent)

        self.main_layout = QtWidgets.QVBoxLayout(self)

    def addWidget(self, widget):
        self.main_layout.addWidget(widget)

    def insertWidget(self, index, widget):
        self.main_layout.insertWidget(index, widget)

    def addLayout(self, layout):
        self.main_layout.addLayout(layout)

    def removeWidget(self, widget):
        self.main_layout.removeWidget(widget)

    def clearLayout(self):
        gremlin.util.clear_layout(self.main_layout)

    def getWidgets(self):
        return gremlin.util.get_layout_widgets(self.main_layout)

    def getLayout(self):
        return self.main_layout


@gremlin.singleton_decorator.SingletonDecorator
class WidgetCacheTracker:
    """tracks mapping widgets to stay within QT memory budget"""

    def __init__(self):
        config = gremlin.config.Configuration()
        self._enabled = config.ui_max_input_enabled
        self._max_widgets = config.ui_max_input_maps  # -1 if disabled
        self._widget_map = {}  # list of widgets
        self._key_time_map = {}  # map of keys to time stamp
        self._param_map = {}  # list of paramaters to recreate the widget if needed

        el = gremlin.event_handler.EventListener()
        el.shutdown.connect(self.clear)  # cleanup on shutdown
        el.config_option_changed.connect(self._handle_config_changed)

    def _handle_config_changed(self):
        """update when configuraiton changes"""
        config = gremlin.config.Configuration()
        self._enabled = config.ui_max_input_enabled
        max_widgets = config.ui_max_input_maps
        if max_widgets != self._max_widgets:
            # change in cached queue size
            self._max_widgets = max_widgets
            if max_widgets > 0:
                # remove excess items from the queu
                while len(self._widget_map) > max_widgets:
                    key = self.oldestKey()
                    self._remove(key)
            else:
                # unlimited
                self._widget_map.clear()

    def _validate_key(self, key):
        assert isinstance(key, tuple), "key must be a tuple of 4 parameters"
        assert len(key) == 4, "key must be a tuple of 4 parameters (mode, device_guid, input_type, input_id)"

    def addWidget(self, key, widget):
        """adds a widget to the cache and drops the oldest one in round robin style if a cache size is specified
        if a replacement, the widget is added to the back of the queue

        :param key: unique key for the widget
        :param widget: widget to cache
        """

        assert hasattr(widget, "fromParams") and hasattr(widget, "params") and hasattr(widget, "expired"), (
            "Invalid widget for cache purposes - requires fromParams() and params methods and expired event"
        )

        # validate the key
        if __debug__:
            self._validate_key(key)

        params = widget.params
        # store the type name
        instance_type = type(widget)
        data = (
            instance_type,
            key,
            params,
        )  # store params to recreate the widget if needed

        self._param_map[key] = data
        max_widgets = self._max_widgets

        verbose = gremlin.config.Configuration().verbose_mode_ui_level(1)
        if self._enabled and max_widgets > 0:
            # queue check

            if len(self._widget_map) >= self._max_widgets:
                while len(self._widget_map) > max_widgets:
                    oldest_key = self.oldestKey()
                    if verbose:
                        syslog.info(f"WidgetCache: pop oldest widget key: [{oldest_key}] ")
                    self._remove(oldest_key)
            # add to the queue

        else:
            # cache disabled
            if len(self._widget_map):
                self._widget_map.clear()

        # add to the cache (could also replace)
        self._widget_map[key] = widget
        self._key_time_map[key] = time.time()

        if verbose:
            syslog.info(f"WidgetCache: added new widget - cache size: {len(self._widget_map)}  known widgets to the cache: [{len(self._param_map)}]")

    @property
    def cacheEnabled(self) -> bool:
        # true if cache is enabled
        return self._max_widgets >= 0

    def oldestKey(self):
        """returns the oldest key in the cache based on the time stamp"""
        if not self._key_time_map:
            return None
        return min(self._key_time_map, key=lambda k: self._key_time_map[k])

    def _remove(self, key):
        """removes a mapping and notifies the owner"""
        if not self._enabled:
            # caching disabled - never remove
            return

        if __debug__:
            self._validate_key(key)

        if key in self._widget_map:
            widget = self._widget_map[key]
            del self._widget_map[key]  # remove from the active widget list
            del self._key_time_map[key]
            del self._param_map[key]

            if Shiboken.isValid(widget):
                try:
                    widget.expired.emit(key, widget)
                    gremlin.util.delete_widget(widget)
                except Exception:
                    pass  # C++ exception might occur here

    def contains(self, key) -> bool:
        """true if the key is in the cache for a valid widget"""
        return key in self._widget_map

    def removed(self, key) -> bool:
        """true if the key was in the cache but no longer a valid widget"""
        return key in self._param_map and key not in self._widget_map

    def getParams(self, key) -> tuple[type, tuple]:
        """gets the data from the registered item"""
        if key in self._param_map:
            return self._param_map[key]
        return None

    def getWidget(self, key) -> tuple[QWidget, bool]:
        """gets an item from the cache and re-cache it"""
        created = False
        verbose = gremlin.config.Configuration().verbose_mode_ui_level(1)

        if key in self._param_map:
            if key not in self._widget_map:
                # recreate the widget using the original data
                try:
                    # params hold (instance_type, some_other_data, params)
                    data = self.getParams(key)
                    assert len(data) == 3, "expected 3 elements in the parameter tuple (instance_type, key, params)"
                    instance_type, _, params = data

                except Exception as e:
                    syslog.error(f"WidgetCache: failed to get parameters for key [{key}]")
                    syslog.error(f"\treturned params: {self.getParams(key)}")
                    syslog.error(f"\texception: {e}")
                    syslog.error(f"\tstack trace: {traceback.format_exc()}")
                    return (None, created)
                if verbose:
                    syslog.info(f"WidgetCache: create instance from parameter for key [{key}] [{instance_type.__name__}]")
                try:
                    widget = instance_type()
                    widget.fromParams(params)
                    self.addWidget(key, widget)  # update the cache
                    created = True
                except Exception as e:
                    syslog.error(f"WidgetCache: failed to create widget for key [{key}]")
                    syslog.error(f"\tparams: {params}")
                    syslog.error(f"\texception: {e}")
                    syslog.error(f"\tstack trace: {traceback.format_exc()}")
                    return (None, created)
            else:
                # existing widget in the cache
                widget = self._widget_map[key]
                if verbose:
                    syslog.info(f"WidgetCache: using cached widget [{type(widget).__name__}]")

            return (widget, created)
        # not in the cache and not able to re-create it
        return (None, created)

    def removeWidget(self, key, keep_params=True):
        """removes a widget from the cache, keeping the parameters optionally"""

        verbose = gremlin.config.Configuration().verbose_mode_ui_level(1)
        if key in self._param_map:
            self._remove(key)
            if verbose:
                syslog.info(f"WidgetCache: remove cached widget [{key}]")
            if not keep_params:
                if verbose:
                    syslog.info("\tremove params")
                del self._param_map[key]
            else:
                if verbose:
                    syslog.info("\tkeep params")

    def clear(self):
        """resets the cache - does not delete widgets from memory"""
        self._widget_map.clear()
        self._key_time_map.clear()
        self._param_map.clear()


class QSplitTabWidget(QDataWidget):
    """tab content widget split"""

    # Remember last user split across device tabs (same session). Stream Deck
    # designer tabs opt out via _share_splitter_sizes = False.
    _shared_splitter_sizes = None

    def __init__(self, object_name, device_guid, enable_filter=True, parent=None):
        """
        Creates a device split tab widget with inputs on the left and contents on the right

        :param object_name: device name
        :param device_guid: guid of the device
        :param parent: parent widget (optional)

        """
        super().__init__(parent)
        self.setObjectName(object_name)
        self._cleanup_started = False

        self.setStyleSheet(Color().cssTabContent())
        self.setContentsMargins(0, 0, 0, 0)

        self._id = gremlin.util.get_guid()  # unique ID
        self._blank_input_id = "blank_c9a484aedbab4f518e5bab7ec402df65"  # input ID to use for the blank pages
        self._device_guid = device_guid
        self._device_id = gremlin.util.normalize_guid(device_guid)
        self._filtered = False  # filter state for inputs
        self._input_filters_enabled = enable_filter  # true if filters are enabled

        self._lock = False
        self._tab_data = None
        # When True, user splitter moves are shared with other classic device tabs.
        self._share_splitter_sizes = True

        self.main_layout = QtWidgets.QVBoxLayout(self)
        self.main_layout.setContentsMargins(0, 0, 0, 0)
        self.setContentsMargins(0, 0, 0, 0)

        self._content_widget = QContentWidget()
        self._content_widget.resized.connect(self._handle_content_resized)
        self._content_widget.setContentsMargins(0, 0, 0, 0)

        self._splitter = QtWidgets.QSplitter(QtCore.Qt.Orientation.Horizontal, self._content_widget)
        self._splitter.splitterMoved.connect(self._splitter_moved)
        self._splitter.setChildrenCollapsible(False)
        self._last_sizes = None
        self._registered_widget_map = {}  # map of registered widget keys to widgets

        self._left_panel_widget, self._left_panel_layout = getVContainer()
        # self._left_panel_widget.setMinimumWidth(200)

        self._right_panel_widget, self._right_panel_layout = getVContainer()

        # left panel, list view on top, buttons on bottom
        self._left_container_widget, self._left_container_layout = getVContainer()
        # self._left_container_widget.setMinimumWidth(200)

        # right panel content
        self._right_container_widget, self._right_container_layout = getVContainer()

        # input configuration content - new in m76 - have QT track the widgets itself to avoid reference problems in pyside
        self._right_panel_stacked_widget = QtWidgets.QStackedWidget()

        # blank input - aligned top

        widget = getVContainer([QtWidgets.QLabel("No input selected"), "||", QEmptyWidget(), "||"], widget_only=True)
        widget.setContentsMargins(4, 4, 0, 0)

        self._right_panel_stacked_widget.addWidget(widget)  # index 0
        # self._right_panel_stacked_widget.setProperty("class", "hack")

        self.addRightPanelWidget(self._right_panel_stacked_widget)

        self._widget_config_index_map = {}  # map of input id to widget index
        self._widget_config_device_map = {}  # map of widget index to input id

        # place items in left_container_layout or right_container_layout
        self._left_panel_layout.addWidget(self._left_container_widget)
        self._right_panel_layout.addWidget(self._right_container_widget)

        # Right pane: allow the splitter to shrink freely; wide mapping toolbars
        # and action rows scroll horizontally instead of dictating pane min width.
        self._right_scroll_area = QtWidgets.QScrollArea()
        self._right_scroll_area.setObjectName("QSplitTabRightScroll")
        self._right_scroll_area.setFrameShape(QtWidgets.QFrame.Shape.NoFrame)
        self._right_scroll_area.setWidgetResizable(True)
        self._right_scroll_area.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self._right_scroll_area.setVerticalScrollBarPolicy(QtCore.Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        # Scroll viewport may shrink; content keeps its minimumSizeHint so an
        # H-scrollbar appears instead of crushing the mapping toolbar.
        self._right_scroll_area.setMinimumWidth(0)
        self._right_scroll_area.setSizePolicy(
            QtWidgets.QSizePolicy.Policy.Ignored,
            QtWidgets.QSizePolicy.Policy.Expanding,
        )
        self._right_scroll_area.setWidget(self._right_panel_widget)

        self._splitter.addWidget(self._left_panel_widget)
        self._splitter.addWidget(self._right_scroll_area)
        self._splitter_stretch = (1, 4)
        self._splitter.setStretchFactor(0, self._splitter_stretch[0])
        self._splitter.setStretchFactor(1, self._splitter_stretch[1])

        self.main_layout.addWidget(self._content_widget)

        self._registered_callbacks = []  # list of callbacks called when a widget is added to the registry
        self._unregistered_callbacks = []  # list of callbacks called when a widget is de-registered from the registry

        self._blank_input()

    @property
    def filtersEnabled(self) -> bool:
        """true if filtering is enabled on the inputs"""
        return self._input_filters_enabled

    def addRegisteredWidgetCallback(self, callback: Callable):
        """adds a new callback called when a registered content widget is added to this widget
        :param callback: callback(key, index, widget)
            key = the unique registraion key
            index = the index in the stacked container for the widget
            widget = the input mapping widget that was registered
        """
        assert isinstance(callback, Callable), "invalid callback"
        if not self._cleanup_started and callback not in self._registered_callbacks:
            self._registered_callbacks.append(callback)

    def addUnregisteredWidgetCallback(self, callback: Callable):
        """adds a new callback called when a registered content widget is removed from this widget
        :param callback: callback(key, index, widget)
            key = the unique registraion key
            index = the index in the stacked container for the widget
            widget = the input mapping widget that was registered
        """
        assert isinstance(callback, Callable), "invalid callback"
        if not self._cleanup_started and callback not in self._unregistered_callbacks:
            self._unregistered_callbacks.append(callback)

    def _handle_used_filter_changed(self, device_id, value):
        if self._device_id == device_id and self._filtered != value:
            self._filtered = value
            self.update_used_filter(value)

    def _update_container_view_blank_message_ui(
        self,
        input_item,
        suffix: str = "",
    ):
        """updates blank message for container"""
        widget = self.getContentWidget()
        if widget:
            container_view = widget.getContainerView()
            if container_view:
                msg = "Please add a container or action."
                container_view.setBlankMessage(msg)

    @property
    def inputItemCount(self) -> int:
        """number of inputs in the device"""
        assert False, "Must be implemented by derived class"

    @property
    def inputWidgetCount(self) -> int:
        """number of input widgets currently in the device"""
        assert False, "Must be implemented by derived class"

    @property
    def tabData(self):
        return self._tab_data

    @tabData.setter
    def tabData(self, value):
        if self._cleanup_started and value is not None:
            return
        if value is not self._tab_data:
            old_tab_data = self._tab_data
            if old_tab_data is not None:
                for signal, callback in (
                    (old_tab_data.filteredChanged, self._handle_tab_data_filtered_changed),
                    (old_tab_data.lockedChanged, self._handle_tab_data_locked_changed),
                ):
                    try:
                        signal.disconnect(callback)
                    except RuntimeError, TypeError, ValueError:
                        pass
            self._tab_data = value
            if value is not None and not self._cleanup_started:
                value.filteredChanged.connect(self._handle_tab_data_filtered_changed)
                value.lockedChanged.connect(self._handle_tab_data_locked_changed)

    def _handle_tab_data_filtered_changed(self, *args):
        if not self._cleanup_started:
            gremlin.util.InvokeUiMethod(self._handle_tab_data_filtered_changed_ui, *args)

    def _handle_tab_data_filtered_changed_ui(self, *args):
        gremlin.util.assert_ui_thread()
        if not self._cleanup_started and Shiboken.isValid(self):
            self._handle_used_filter_changed(*args)

    def _handle_tab_data_locked_changed(self, *args):
        if not self._cleanup_started:
            gremlin.util.InvokeUiMethod(self._handle_tab_data_locked_changed_ui, *args)

    def _handle_tab_data_locked_changed_ui(self, *args):
        gremlin.util.assert_ui_thread()
        if not self._cleanup_started and Shiboken.isValid(self):
            self._handle_locked_changed(*args)

    def _handle_used_filter_changed(self, value: bool):
        assert False, "Abstract member must be implemented in derived class"

    def _handle_locked_changed(self, value: bool):
        assert False, "Abstract member must be implemented in derived class"

    def _default_splitter_sizes(self, width: int) -> list[int]:
        """Left-biased default from stretch factors (classic tabs \u2248 1:4 / 200px)."""
        if width <= 0:
            return [200, 200]
        # QSplitter has setStretchFactor() but no stretchFactor() getter.
        s0, s1 = getattr(self, "_splitter_stretch", (1, 4))
        s0 = max(1, int(s0))
        s1 = max(1, int(s1))
        left = round(width * s0 / (s0 + s1))
        # Match pre-scroll-area behavior for classic device tabs.
        if s0 <= s1 and width >= 400:
            left = max(200, left)
        min_left = 60 if width > 160 else max(40, width // 2)
        min_right = 60 if width > 160 else max(40, width - min_left)
        left = max(min_left, min(left, width - min_right))
        return [left, width - left]

    def _resolve_splitter_sizes(self, width: int) -> list[int]:
        """Scale remembered / shared / default sizes to the current tab width."""
        sizes = self._last_sizes
        if (not sizes or len(sizes) < 2 or sum(sizes) <= 0) and self._share_splitter_sizes and QSplitTabWidget._shared_splitter_sizes:
            sizes = QSplitTabWidget._shared_splitter_sizes
        if not sizes or len(sizes) < 2 or sum(sizes) <= 0:
            return self._default_splitter_sizes(width)
        total = sum(sizes)
        left = round(sizes[0] * width / max(1, total))
        min_side = 60 if width > 160 else max(40, width // 2)
        left = max(min_side, min(left, width - min_side))
        return [left, width - left]

    def _apply_splitter_sizes(self, width: int | None = None):
        """Apply remembered split (or a left-biased default). Keeps H-scroll intact."""
        if self._cleanup_started or self._splitter is None or not Shiboken.isValid(self._splitter):
            return
        if width is None or width <= 0:
            width = self._content_widget.frameGeometry().width()
        if width <= 0:
            return
        sizes = self._resolve_splitter_sizes(width)
        self._splitter.setSizes(sizes)
        self._last_sizes = list(sizes)

    @QtCore.Slot(int, int)
    def _splitter_moved(self, pos, index):
        if self._cleanup_started or self._splitter is None or not Shiboken.isValid(self._splitter):
            return
        sizes = self._splitter.sizes()
        if pos < 0:
            # QT bug - position should never be negative
            width = self._content_widget.frameGeometry().width()
            sizes = self._resolve_splitter_sizes(width)
            self._splitter.setSizes(sizes)
        self._last_sizes = list(sizes)
        if self._share_splitter_sizes and sizes and sum(sizes) > 0:
            QSplitTabWidget._shared_splitter_sizes = list(sizes)

    @QtCore.Slot(int, int)
    def _handle_content_resized(self, width: int, height: int):
        # Queued resize events can outlive cleanup and the Qt splitter itself.
        if self._cleanup_started or self._splitter is None or not Shiboken.isValid(self._splitter):
            return
        # resize the splitter to the container's size as it doesn't happen by itself for some reason
        if width <= 0 or height <= 0:
            return
        self._splitter.setFixedWidth(width)
        self._splitter.setFixedHeight(height)
        # Re-apply remembered sizes when Qt's layout drifted (e.g. mid-split on
        # tab switch). Skip when already correct to avoid paste/rebuild churn.
        sizes = self._splitter.sizes()
        need = not self._last_sizes or len(sizes) < 2 or abs(sum(sizes) - width) > 2
        if not need and self._last_sizes and len(sizes) >= 2 and sum(self._last_sizes) > 0:
            # Detect ~50/50 snap after device switch with Ignored right pane.
            expected = self._resolve_splitter_sizes(width)
            if abs(sizes[0] - expected[0]) > max(20, width // 20):
                need = True
        if need:
            self._apply_splitter_sizes(width)

    @property
    def rightPanelLocked(self) -> bool:
        """true if right panel is locked"""
        unlocked = self._right_panel_widget.isEnabled()
        return not unlocked

    @rightPanelLocked.setter
    def rightPanelLocked(self, locked: bool):
        self._right_panel_widget.setEnabled(not locked)

    def _cleanup_ui(self):
        """remove"""
        if self._cleanup_started:
            return
        self._cleanup_started = True
        if self._content_widget is not None and Shiboken.isValid(self._content_widget):
            self._content_widget.resized.disconnect(self._handle_content_resized)
        if self._splitter is not None and Shiboken.isValid(self._splitter):
            self._splitter.splitterMoved.disconnect(self._splitter_moved)
        self.tabData = None
        self.unregisterAllWidgets()
        gremlin.util.clear_layout(self._left_container_layout)
        gremlin.util.clear_layout(self._right_container_layout)
        self._registered_callbacks.clear()
        self._unregistered_callbacks.clear()
        self._registered_widget_map.clear()
        gremlin.util.clear_widget_references(self)

    def registerMappingWidget(self, key, widget) -> int:
        """adds a new config input to the right panel"""
        if self._cleanup_started or not Shiboken.isValid(self) or not Shiboken.isValid(widget):
            return -1

        verbose = gremlin.config.Configuration().verbose_mode_ui_level(1)
        if verbose:
            syslog.info(f"RIGHT PANEL: Registering widget with key: [{key}]")

        assert widget is not None, "Invalid widget"
        index = self._right_panel_stacked_widget.indexOf(widget)
        if index != -1:
            # widget is already in the list
            return index

        self._right_panel_stacked_widget.addWidget(widget)
        index = self._right_panel_stacked_widget.indexOf(widget)
        self._widget_config_index_map[key] = index
        self._widget_config_device_map[index] = key
        self._registered_widget_map[key] = widget

        if hasattr(widget, "params"):
            # add to the cache and bounce the oldest iteration if a cache limit is set
            iim = WidgetCacheTracker()
            iim.addWidget(key, widget)
            widget.expired.connect(self._handle_expired_widget)

        for callback in self._registered_callbacks:
            callback(key, index, widget)

        return index

    def showInputItemMapping(self, input_item):
        """shows the mapping for the given input item in the right panel"""
        mapping_widget = self.getInputItemMappingWidget(input_item)
        if mapping_widget is not None:
            index = self._right_panel_stacked_widget.indexOf(mapping_widget)
            if index != -1:
                self._right_panel_stacked_widget.setCurrentIndex(index)
            else:
                syslog.warning(f"RIGHT PANEL: Mapping widget for input item [{input_item}] not found in stacked widget")

    def _handle_expired_widget(self, key, widget):
        if not Shiboken.isValid(self):
            return
        gremlin.util.InvokeUiMethod(self._handle_expired_widget_ui, key, widget)

    def _handle_expired_widget_ui(self, key, widget):
        """called by the widget cache when a widget is being removed from the cache"""
        if Shiboken.isValid(self) and Shiboken.isValid(widget):
            verbose = gremlin.config.Configuration().verbose_mode_ui_level(1)
            if key in self._widget_config_index_map:
                # one of ours - unregister it
                if verbose:
                    syslog.info(f" QtSplitTabWidget: Expired widget: [{key}]")
                index = self._right_panel_stacked_widget.indexOf(widget)
                if index != -1:
                    # one of ours
                    if verbose:
                        syslog.info("\tremoving widget from stacked widget")
                    try:
                        widget.expired.disconnect(self._handle_expired_widget)
                    except RuntimeError, TypeError:
                        pass
                    self.unregisterWidget(key, delete=False)

    def unload(self):
        """unloads UI resources used by a particular tab widget"""

    def selectRegisteredWidget(self, key_or_widget):
        """selects the content for the given device id if the content exists

        returns: the widget selected

        """
        assert key_or_widget is not None, "QSplitTabWidget: selectRegisteredWidget() key/widget cannot be NULL"

        if hasattr(key_or_widget, "__iter__"):
            widget = self.getRegisteredWidget(key_or_widget)
            assert widget is not None, f"Logic error - widget not found for key [{key_or_widget}]"
        else:
            widget = key_or_widget

        index = self._right_panel_stacked_widget.indexOf(widget)
        if index != -1:
            # update the widget if needed
            verbose = gremlin.config.Configuration().verbose_mode_ui_level(1)
            if verbose:
                syslog.info(f"RIGHT PANEL: select widget {index}")

            self._right_panel_stacked_widget.setCurrentIndex(index)
        else:
            widget = None  # raise ValueError("Unable to select widget in right panel: missing from right panel - did you register?")

        return widget

    def unregisterWidget(self, key, delete=True):
        """removes a widget from the cleanup list"""

        verbose = gremlin.config.Configuration().verbose_mode_ui_level(1)
        if verbose:
            syslog.info(f"RIGHT PANEL: Unregistering widget with key: [{key}]")

        if key in self._widget_config_index_map:
            index = self._widget_config_index_map[key]
            iis = WidgetCacheTracker()
            if iis.contains(key):
                # this will trigger the expired event that will remove the widget
                iis.removeWidget(key)

            if key in self._registered_widget_map:
                widget = self._registered_widget_map[key]

                if not Shiboken.isValid(widget):
                    self._widget_config_index_map.pop(key, None)
                    self._registered_widget_map.pop(key, None)
                    if index in self._widget_config_device_map:
                        del self._widget_config_device_map[index]
                    return

                index = -1
                for i in range(self._right_panel_stacked_widget.count()):
                    w = self._right_panel_stacked_widget.widget(i)
                    if w == widget:
                        index = i
                        break

                if index != -1:
                    # this will trigger the expired event on the widget
                    input_item = getattr(widget, "input_item", None)
                    if input_item is not None:
                        input_item.setMappingWidget(None)

                    if hasattr(widget, "clearInputItem"):
                        widget.clearInputItem()
                    self._right_panel_stacked_widget.removeWidget(widget)

                    # notify of the deletion
                    for callback in self._unregistered_callbacks:
                        callback(key, index, widget)

                    # not in the cache - straight up delete
                    if delete:
                        gremlin.util.delete_widget(widget)

                if key in self._widget_config_index_map:
                    del self._widget_config_index_map[key]
                if key in self._registered_widget_map:
                    del self._registered_widget_map[key]
                if index != -1 and index in self._widget_config_device_map:
                    del self._widget_config_device_map[index]

    def getCurrentRegisteredWidgetDevice(self):
        """gets the device ID for the currently selected device widget"""
        index = self._right_panel_stacked_widget.currentIndex()
        if index != -1:
            input_id = self._widget_config_device_map[index]
            return input_id
        return None

    def unregisterAllWidgets(self):
        """clears all device widgets"""

        verbose = gremlin.config.Configuration().verbose_mode_ui_level(1)
        if verbose:
            syslog.info("RIGHT PANEL: clear all widgets")

        # remove cached widgets
        iis = WidgetCacheTracker()
        keys = list(self._widget_config_index_map.keys())
        for key in keys:
            if iis.contains(key):
                iis.removeWidget(key)

            index = self._widget_config_index_map.get(key, -1)
            if index != -1:
                widget = self._right_panel_stacked_widget.widget(index)

                for callback in self._unregistered_callbacks:
                    callback(key, index, widget)

        clearStackedWidget(self._right_panel_stacked_widget)

        self._widget_config_index_map.clear()
        self._widget_config_device_map.clear()
        self._registered_widget_map.clear()

    def getRegisteredWidget(self, key) -> QWidget:
        """gets the widget for the given device id, None if not found"""
        if __debug__:
            # ensure key is hashable
            _h = hash(key)
        if key in self._widget_config_index_map:
            # see if widget needs to be recreated
            iim = WidgetCacheTracker()
            if iim.removed(key):
                # widget was cached but removed - recache it
                widget, recreated = iim.getWidget(key)
                if widget:
                    # widget in the cach or recreated
                    if recreated:
                        # register the widget if recreated
                        self.registerMappingWidget(key, widget)

                else:
                    # widget removed from cache - sync up if needed
                    if key in self._widget_config_index_map:
                        index = self._widget_config_index_map[key]
                        del self._widget_config_index_map[key]
                        del self._widget_config_device_map[index]
                        widget = self._registered_widget_map.get(key, None)
                        del self._registered_widget_map[key]
                        if widget and Shiboken.isValid(widget):
                            widget.hide()
                            self._right_panel_stacked_widget.removeWidget(widget)
                            gremlin.util.delete_widget(widget)
                    return None

            # return the registered widget if it exists
            widget = self._registered_widget_map.get(key, None)
            if widget and not Shiboken.isValid(widget):
                # discarded by QT
                del self._registered_widget_map[key]
                if key in self._widget_config_index_map:
                    index = self._widget_config_index_map[key]
                    del self._widget_config_index_map[key]
                    if index in self._widget_config_device_map:
                        del self._widget_config_device_map[index]
                return None

            return widget

        return None

    def getRegisteredWidgetIndex(self, key) -> int:
        if key in self._widget_config_index_map:
            return self._widget_config_index_map[key]
        return None

    def getRegisteredKeyIndex(self, index):
        """gets the registerted key for the specified index, starting at 0"""
        keys = [k for k in self._widget_config_index_map]
        if index < len(keys):
            return keys[index]
        return None

    def getContentWidget(self):
        """returns configuration items currently displayed in the UI"""
        import gremlin.input_item

        widget = self._right_panel_stacked_widget.currentWidget()
        if isinstance(widget, gremlin.input_item.InputItemMappingWidget):
            return widget
        return None

    def getInputItemWidgetKey(self, input_item: gremlin.input_item.InputItem):
        """gets the widget key for a given input"""
        input_id = input_item.input_id
        device_guid = input_item.device_id
        input_type = input_item.input_type

        if isinstance(input_id, list):
            input_id = tuple(input_id)  # convert to hashable type
        key = (gremlin.shared_state.edit_mode, device_guid, input_type, input_id)
        if __debug__:
            # ensure key is hashable
            _h = hash(key)
        return key

    def getWidgetKey(self, input_type, input_id):
        """gets the content widget compound key for the item / input combination"""
        if isinstance(input_id, list):
            input_id = tuple(input_id)  # convert to hashable type
        try:
            _h = hash(input_id)
        except Exception:
            input_id = tuple(input_id)
            try:
                _h = hash(input_id)
            except Exception as e:
                syslog.error(f"Failed to hash input_id after converting to tuple: {input_id} - {e}")

        key = (gremlin.shared_state.edit_mode, self._device_id, input_type, input_id)
        if __debug__:
            # ensure key is hashable
            try:
                _h = hash(key)
            except Exception as e:
                syslog.error(f"Failed to hash widget key: {key} - {e}")
        return key

    def getWidgetKeyForWidget(self, widget):
        """gets the content widget compound key for the given widget"""
        input_item = widget.input_item
        input_type = input_item.input_type
        input_id = input_item.input_id
        return self.getWidgetKey(input_type, input_id)

    def getContentInputId(self):
        """gets the input id currently displayed"""
        widget: gremlin.input_item.InputItemMappingWidget = self.getContentWidget()
        if widget:
            return widget.item_data.input_id
        return None

    def getContentInputItem(self):
        """gets the input id currently displayed"""
        widget: gremlin.input_item.InputItemMappingWidget = self.getContentWidget()
        if widget:
            return widget.item_data
        return None

    def setContentWidget(self, input_type, input_id):
        key = self.getWidgetKey(input_type, input_id)
        widget = self.getRegisteredWidget(key)
        if not widget:
            self._ensure_blank_widget()
            key = self.getWidgetKey(input_type, self._blank_input_id)
            widget = self.getRegisteredWidget(key)

        if widget:
            self._right_panel_stacked_widget.setCurrentWidget(widget)

        return widget

    def refresh(self, emit=True):
        assert False, "Required method Refresh() not implemented by derived class"

    def _blank_input(self):
        """sets a blank input"""
        self._ensure_blank_widget()

        # select it
        self.selectRegisteredWidget(self._blank_input_id)

    def _ensure_blank_widget(self):
        widget = self.getRegisteredWidget(self._blank_input_id)
        if not widget:
            label = QEmptyContainerWidget(f"Please select an input to configure for {self.objectName()}.")

            show_id = gremlin.config.Configuration().show_container_id
            if show_id:
                edit = QDataLineEdit(text=self._id)
                edit.setReadOnly(True)
                widget, _ = getHContainer([label, edit])
            else:
                widget = label

            contents, _ = getVContainer(widget)
            contents.setObjectName(f"Blank Input for [{self.objectName()}]")

            self.registerMappingWidget(self._blank_input_id, contents)

    def setLeftPanelWidget(self, widget: QWidget):
        """sets the left panel widget"""
        gremlin.util.clear_layout(self._left_container_layout)
        if widget is not None:
            self._left_container_layout.addWidget(widget)

    def addLeftPanelWidget(self, widget: QWidget):
        """sets the left panel widget"""
        if widget is not None:
            self._left_container_layout.addWidget(widget)

    def setRightPanelWidget(self, widget: QWidget):
        """sets the right panel widget (only contains a single widget)"""
        index = self._right_panel_stacked_widget.indexOf(widget)
        if index != -1:
            self._right_panel_stacked_widget.setCurrentWidget(widget)

    def addRightPanelWidget(self, widget: QWidget):
        """adds a widget to the top of the right panel, returns the key of the added object"""
        if widget is not None:
            self._right_container_layout.insertWidget(0, widget)

    def removeRightPanelWidget(self, widget: QWidget):
        """removes a widget from the right panel"""
        try:
            self._right_container_layout.removeWidget(widget)
        except Exception:
            # not found
            pass

    def clearLeftPanel(self):
        """removes all widgets from the left panel"""
        gremlin.util.clear_layout(self._left_container_layout)

    def clearRightPanel(self):
        """removes all widgets from the right panel"""
        gremlin.util.clear_layout(self._right_container_layout)

    def getRightPanelWidgets(self):
        """gets the widgets in the right panel"""
        return gremlin.util.get_layout_widgets(self._right_container_layout)

    def hasRightContent(self):
        """true if the widget has contents on the right"""
        widgets = gremlin.util.get_layout_widgets(self._right_container_layout)
        return len(widgets) > 0


class ResizableWindow(QMainWindow):
    def __init__(self, parent=None):
        super().__init__()
        self.resize(600, 400)

        # Setup main widget and layout
        self._central_widget = QWidget()
        self._central_layout = QVBoxLayout(self._central_widget)
        self.setCentralWidget(self._central_widget)

        # State tracking for resize events
        self._is_resizing = False
        self.resize_pixmap = None

        self._resize_timer = QTimer(self)
        self._resize_timer.setSingleShot(True)
        self._resize_timer.timeout.connect(self._stop_resize)

    def addWidget(self, widget):
        """adds a widget to the main window layout"""
        self._central_layout.addWidget(widget)

    def resizeEvent(self, event):
        # Trigger when resize starts
        if not self._is_resizing:
            self._is_resizing = True
            # bitmap image of content used while resizing (instead of redraw)
            self.resize_pixmap = QPixmap(self.size())
            self.render(self.resize_pixmap)
            # make main content invisible to speed up resize
            self._central_widget.setVisible(False)

        # Update the pixmap to the new sizing dimensions
        self.resize_pixmap = self.resize_pixmap.scaled(event.size())

        self._resize_timer.start(300)  # start or restart

        # Restart the timer or pass along to standard handler
        super().resizeEvent(event)

    def paintEvent(self, event):
        if self._is_resizing and self.resize_pixmap:
            painter = QPainter(self)
            painter.drawPixmap(0, 0, self.resize_pixmap)
            painter.end()

    def _stop_resize(self):
        if self._is_resizing:
            self._is_resizing = False
            self.resize_pixmap = None
            self._central_widget.setVisible(True)

            self.update()


class QRememberMainWindow(ResizableWindow):
    def __init__(self, key: str, parent=None):
        super().__init__(parent=parent)

        assert key, "unique key must be provided"
        self._window_key = key
        self.active_screen = self.getActiveScreen()
        self._shown = False

    def getActiveScreen(self):
        """gets the screen the window is on"""
        pos = self.frameGeometry().topLeft()  # save the position
        return QtWidgets.QApplication.screenAt(pos)

    def _apply_window_settings(self):
        """Restores the stored window geometry settings."""
        config = gremlin.config.Configuration()
        window_size = config.getWindowSize(self._window_key)

        if not window_size:
            # come up with a suitable default size if no config is found
            screen = self.getActiveScreen()
            if screen:
                screen_geometry = screen.availableGeometry()
                width = int(screen_geometry.width() * 0.5)
                height = int(screen_geometry.height() * 0.75)
                window_size = (width, height)

        window_location = config.getWindowLocation(self._window_key)

        if window_size and window_size[0] is not None and window_size[1] is not None:
            self.resize(window_size[0], window_size[1])
        if window_location and window_location[0] is not None and window_location[1] is not None:
            self.move(window_location[0], window_location[1])
        else:
            self.active_screen = QtWidgets.QApplication.screenAt(self.pos())

    def showEvent(self, event):
        if not self._shown:
            self._apply_window_settings()
            self._shown = True
        return super().showEvent(event)

    def closeEvent(self, event):
        # save the window position
        config = gremlin.config.Configuration()
        pos = self.frameGeometry().topLeft()  # save the position

        if pos is not None:
            # save position information
            config.setWindowLocation(self._window_key, pos.x(), pos.y())

        # save size information
        size = self.size()
        w = size.width()
        h = size.height()
        config.setWindowSize(self._window_key, w, h)
        return super().closeEvent(event)


def get_main_window():
    """Finds and returns the main QMainWindow instance."""
    for widget in QtWidgets.QApplication.instance():
        if isinstance(widget, QtWidgets.QMainWindow):
            return widget
    return None


class QShowAtCursorDialog(QtWidgets.QDialog):
    """a dialog that pops up near the cursor"""

    dialog_closed = QtCore.Signal(object)

    def __init__(self, key=None, parent=None):
        super().__init__(parent)

    def showEvent(self, event):
        # Show the dialog at the current mouse position
        geom = self.frameGeometry()
        geom.moveCenter(QtGui.QCursor.pos())

        # which screen is the main window on
        main_window = gremlin.shared_state.ui
        screen = main_window.getActiveScreen() if main_window else None
        if not screen:
            screen = QtWidgets.QApplication.primaryScreen()

        # stay in bounds if the screen

        screen_geometry = screen.availableGeometry()
        a = geom.bottom()
        b = screen_geometry.bottom()
        if a > b:
            geom.moveBottom(b)
        a = geom.top()
        b = screen_geometry.top()
        if a < b:
            geom.moveTop(b)
        a = geom.left()
        b = screen_geometry.left()
        if a < b:
            geom.moveLeft(b)
        a = geom.right()
        b = screen_geometry.right()
        if a > b:
            geom.moveRight(b)

        self.setGeometry(geom)

        super().showEvent(event)

    def closeEvent(self, event):
        self.dialog_closed.emit(self)
        return super().closeEvent(event)


class QRememberDialog(QtWidgets.QDialog):
    """a dialog window that remembers its size and location"""

    dialog_closed = QtCore.Signal(object)

    def __init__(self, key: str, width: int = 300, height: int = 200, parent=None):
        super().__init__(parent)

        assert key, "unique key must be provided"
        assert isinstance(width, int) and isinstance(height, int), "width and height must be integers"
        self._window_key = key
        self._moving = False
        self._resizable = True
        self._move_stack = []
        self._move_lock = False
        self._default_width = width or 300
        self._default_height = height or 200
        self._close_event_triggered = False

    def getResizable(self) -> bool:
        return self._resizable

    def setResizable(self, value: bool):
        self._resizable = value
        if value:
            self.layout().setSizeConstraint(QtWidgets.QLayout.SizeConstraint.SetNoConstraint)
        else:
            self.layout().setSizeConstraint(QtWidgets.QLayout.SizeConstraint.SetFixedSize)

    def apply_window_settings(self):
        gremlin.util.InvokeUiMethod(self._apply_window_settings_ui)

    def _apply_window_settings_ui(self):
        """Restores the stored window geometry settings."""
        restored_location = False
        try:
            config = gremlin.config.Configuration()
            window_size = config.getWindowSize(self._window_key)
            window_location = config.getWindowLocation(self._window_key)
            if window_size and window_size[0] is not None and window_size[1] is not None:
                self.resize(window_size[0], window_size[1])
            else:
                self.resize(self._default_width or 300, self._default_height or 200)
            if window_location and window_location[0] is not None and window_location[1] is not None:
                self.move(*window_location)
                restored_location = True
        except Exception:
            pass

        if restored_location:
            # use the save location
            self._ensure_visible_on_screen()
        else:
            # center on the parent or main UI if no restore or size location is available
            self._center_on_main_window()
        return restored_location

    def _center_on_main_window(self):
        """Place a new dialog over GEX, or over its parent before GEX is available."""
        main_window = getattr(getattr(gremlin, "shared_state", None), "ui", None)
        parent = self.parentWidget()
        parent_window = parent.window() if parent else None
        anchor = next(
            (
                window
                for window in (main_window, parent_window)
                if isinstance(window, QtWidgets.QWidget) and window is not self and window.isVisible() and not window.isMinimized()
            ),
            None,
        )
        screen = anchor.screen() if anchor is not None else self.screen()
        if screen not in QtWidgets.QApplication.screens():
            screen = QtWidgets.QApplication.primaryScreen()
        if screen is not None:
            center = anchor.frameGeometry().center() if anchor is not None else screen.availableGeometry().center()
            self._fit_on_screen(screen, center)

    def _ensure_visible_on_screen(self):
        """Keep the restored window frame inside a current screen's work area."""
        screens = QtWidgets.QApplication.screens()
        if not screens:
            return

        frame = self.frameGeometry()
        if any(screen.availableGeometry().contains(frame) for screen in screens):
            return

        def visible_area(screen):
            intersection = screen.availableGeometry().intersected(frame)
            return intersection.width() * intersection.height()

        screen = max(screens, key=visible_area)
        if visible_area(screen) == 0:
            parent = self.parentWidget()
            screen = (parent.screen() if parent else None) or QtWidgets.QApplication.primaryScreen() or screens[0]

        self._fit_on_screen(screen)

    def _fit_on_screen(self, screen, center=None):
        available = screen.availableGeometry()
        frame = self.frameGeometry()
        # Include the title bar and borders when fitting the client area.
        frame_width = frame.width() - self.width()
        frame_height = frame.height() - self.height()
        self.resize(
            min(self.width(), max(1, available.width() - frame_width)),
            min(self.height(), max(1, available.height() - frame_height)),
        )
        frame = self.frameGeometry()
        if center is not None:
            frame.moveCenter(center)
        # A fixed/minimum size may be larger than the screen; keep its title bar reachable.
        x = max(available.left(), min(frame.left(), available.right() - frame.width() + 1))
        y = max(available.top(), min(frame.top(), available.bottom() - frame.height() + 1))
        self.move(x, y)

    def preferredSize(self) -> QtCore.QSize:
        """preferred window size"""
        config = gremlin.config.Configuration()
        window_size = config.getWindowSize(self._window_key)
        hint_size = self.sizeHint()
        if window_size and window_size[0] is not None and window_size[1] is not None:
            size = QtCore.QSize(window_size[0], window_size[1])
            return size.expandedTo(hint_size)

        if self._default_height == -1 or self._default_width == -1:
            # size to a third of the display by default
            screen_size = QtWidgets.QApplication.primaryScreen().availableGeometry().size()
            if self._default_width == -1:
                self._default_width = max(400, screen_size.width() // 3)
            if self._default_height == -1:
                self._default_height = max(300, screen_size.height() // 3)

        return QtCore.QSize(self._default_width, self._default_height)

    def setVisible(self, visible):
        """Place the dialog before Qt shows it, then account for its native frame."""
        if not visible or self.isVisible():
            return super().setVisible(visible)

        restored_location = self._apply_window_settings_ui()
        super().setVisible(True)

        # Queue this after showEvent and any placement work it scheduled.
        def settle_position():
            if not self.isVisible():
                return
            if restored_location:
                self._ensure_visible_on_screen()
            else:
                self._center_on_main_window()

        QtCore.QTimer.singleShot(0, self, settle_position)

    def closeEvent(self, event):
        """occurs when window is closed"""
        if not self._close_event_triggered:
            self._save_position()
            self._close_event_triggered = True
            self.dialog_closed.emit(self)
        super().closeEvent(event)

    def hasConfig(self) -> bool:
        """checks if the window has saved geometry/position data"""
        config = gremlin.config.Configuration()
        window_location = config.getWindowLocation(self._window_key)
        return window_location is not None

    def _save_position(self):
        """saves the current configuration"""
        config = gremlin.config.Configuration()
        pos = self.frameGeometry().topLeft()  # save the position
        size = self.size()
        config.setWindowLocation(self._window_key, pos.x(), pos.y())
        config.setWindowSize(self._window_key, size.width(), size.height())
        config.save()

    def close(self):
        self._save_position()
        super().close()

    def accept(self):
        # accept routing does not call closeEvent
        if not self._close_event_triggered:
            self._save_position()
            self._close_event_triggered = True
            self.dialog_closed.emit(self)

        # You must call the parent class method to actually hide the dialog
        super().accept()

    def reject(self):
        # reject routing does not call closeEvent

        if not self._close_event_triggered:
            self._save_position()
            self._close_event_triggered = True
            self.dialog_closed.emit(self)
        super().reject()


class QCustomThemeDialog(QRememberDialog):
    """Edit a private copy of the custom palette and persist it on Save.

    Connect theme_saved to the application's stylesheet refresh handler if needed.
    The preview is local to this dialog; Cancel leaves the active palette untouched.
    """

    theme_saved = QtCore.Signal(object)  # a copy of the saved custom palette

    def __init__(self, parent=None, color_manager=None):
        super().__init__("QCustomThemeDialog", width=850, height=700, parent=parent)
        self.setWindowTitle("Custom Theme")
        self._colors = color_manager if color_manager is not None else Color()
        self._working_colors = copy.deepcopy(self._colors._color_map["custom"])
        # remove non-customizable colors from the working copy
        for name in list(self._working_colors.keys()):
            if not self._colors._is_color_customizable(name):
                del self._working_colors[name]

        self._editors = []
        self._invalid_paths = set()

        layout = QtWidgets.QVBoxLayout(self)
        description = QtWidgets.QLabel("Edit colors below. The preview shows unsaved changes; Save updates the custom theme.")
        description.setWordWrap(True)
        layout.addWidget(description)

        self._search = QtWidgets.QLineEdit()
        self._search.setPlaceholderText("Search colors\u2026")
        self._search.setClearButtonEnabled(True)
        self._search.textChanged.connect(self._filter_rows)
        layout.addWidget(self._search)

        self._table = QtWidgets.QTableWidget(0, 3)
        self._table.setHorizontalHeaderLabels(["Color", "Hex value", "Choose color"])
        self._table.verticalHeader().hide()
        self._table.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectionBehavior.SelectRows)
        self._table.setEditTriggers(QtWidgets.QAbstractItemView.EditTrigger.NoEditTriggers)
        self._table.horizontalHeader().setSectionResizeMode(0, QtWidgets.QHeaderView.ResizeMode.Stretch)
        self._table.horizontalHeader().setSectionResizeMode(1, QtWidgets.QHeaderView.ResizeMode.ResizeToContents)
        self._table.horizontalHeader().setSectionResizeMode(2, QtWidgets.QHeaderView.ResizeMode.ResizeToContents)
        layout.addWidget(self._table, 1)

        reset_layout = QtWidgets.QHBoxLayout()
        reset_layout.addWidget(QtWidgets.QLabel("Reset all colors to:"))
        self._base_theme = QtWidgets.QComboBox()
        self._base_theme.addItem("Dark defaults", "dark")
        self._base_theme.addItem("Light defaults", "light")
        self._base_theme.setCurrentIndex(0 if self._colors.is_dark_theme else 1)
        reset_layout.addWidget(self._base_theme)
        reset_button = QtWidgets.QPushButton("Reset colors")
        reset_button.clicked.connect(self._reset_colors)
        reset_layout.addWidget(reset_button)
        reset_layout.addStretch()
        layout.addLayout(reset_layout)

        self._preview = QtWidgets.QFrame()
        self._preview.setObjectName("customThemePreview")
        preview_layout = QtWidgets.QVBoxLayout(self._preview)
        preview_layout.addWidget(QtWidgets.QLabel("Theme preview"))
        preview_layout.addWidget(QtWidgets.QLabel("Normal text and background"))
        selected = QtWidgets.QLabel("Selected item")
        selected.setObjectName("customThemeSelection")
        preview_layout.addWidget(selected)
        preview_button = QtWidgets.QPushButton("Example button")
        preview_button.setAutoDefault(False)
        preview_layout.addWidget(preview_button)
        layout.addWidget(self._preview)

        self._status = QtWidgets.QLabel()
        self._status.setWordWrap(True)
        layout.addWidget(self._status)
        self._buttons = QDataDialogButtonBox(QtWidgets.QDialogButtonBox.StandardButton.Save | QtWidgets.QDialogButtonBox.StandardButton.Cancel)
        self._buttons.accepted.connect(self.accept)
        self._buttons.rejected.connect(self.reject)
        layout.addWidget(self._buttons)
        self._populate_rows()

    @staticmethod
    def _color_leaves(value, path=()):
        """Yield editable strings, including nested channel and pen colors."""
        if isinstance(value, dict):
            for key, item in value.items():
                yield from QCustomThemeDialog._color_leaves(item, path + (key,))
        elif isinstance(value, (list, tuple)):
            for index, item in enumerate(value):
                yield from QCustomThemeDialog._color_leaves(item, path + (index,))
        else:
            yield path, value

    @staticmethod
    def _replace_color(value, path, color):
        """Replace a nested leaf while preserving tuples and integer keys."""
        if not path:
            return color
        key, *remaining = path
        if isinstance(value, tuple):
            items = list(value)
            items[key] = QCustomThemeDialog._replace_color(items[key], remaining, color)
            return tuple(items)
        value[key] = QCustomThemeDialog._replace_color(value[key], remaining, color)
        return value

    def _populate_rows(self):
        self._editors.clear()
        self._invalid_paths.clear()
        self._table.setRowCount(0)
        for path, value in self._color_leaves(self._working_colors):
            row = self._table.rowCount()
            self._table.insertRow(row)
            color_key = str(path[0])
            description = self._colors._color_description(color_key)
            name = description + "".join(f"[{part}]" for part in path[1:])
            name_item = QtWidgets.QTableWidgetItem(name)
            if description != color_key:
                name_item.setToolTip(color_key)
                name_item.setData(QtCore.Qt.ItemDataRole.UserRole, color_key)
            self._table.setItem(row, 0, name_item)
            editor = QtWidgets.QLineEdit(value)
            editor.setAccessibleName(name + " hex color")
            editor.setToolTip("#RRGGBB or #AARRGGBB (alpha first)")
            editor.setMinimumWidth(110)
            swatch = QtWidgets.QPushButton("Choose\u2026")
            swatch.setAccessibleName("Choose " + name)
            swatch.setAutoDefault(False)
            self._style_swatch(swatch, value)
            editor.textChanged.connect(lambda text, p=path, e=editor, b=swatch: self._edit_color(p, e, b, text))
            swatch.clicked.connect(lambda checked=False, e=editor: self._choose_color(e))
            self._table.setCellWidget(row, 1, editor)
            self._table.setCellWidget(row, 2, swatch)
            self._editors.append((path, editor))
        self._filter_rows(self._search.text())
        self._update_validation()
        self._update_preview()

    @staticmethod
    def _style_swatch(button, value):
        color = QtGui.QColor(value)
        foreground = "#000000" if color.lightness() > 128 else "#ffffff"
        button.setStyleSheet(f"background-color: {value}; color: {foreground};")

    def _filter_rows(self, text):
        text = text.casefold().strip()
        for row in range(self._table.rowCount()):
            item = self._table.item(row, 0)
            key = item.data(QtCore.Qt.ItemDataRole.UserRole) or ""
            self._table.setRowHidden(row, text not in item.text().casefold() and text not in key.casefold())

    def _edit_color(self, path, editor, swatch, text):
        try:
            value = Color()._decode_theme_color(text.strip(), "#000000")
        except ValueError:
            self._invalid_paths.add(path)
            editor.setStyleSheet("border: 1px solid #bd542a;")
        else:
            self._invalid_paths.discard(path)
            editor.setStyleSheet("")
            self._working_colors = self._replace_color(self._working_colors, path, value)
            self._style_swatch(swatch, value)
            self._update_preview()
        self._update_validation()

    def _update_validation(self):
        valid = not self._invalid_paths
        self._buttons.button(QtWidgets.QDialogButtonBox.StandardButton.Save).setEnabled(valid)
        self._status.setText("" if valid else "Enter valid hex colors in the highlighted fields before saving.")

    def _choose_color(self, editor):
        initial = QtGui.QColor(editor.text().strip())
        if not initial.isValid():
            initial = QtGui.QColor("#ffffff")
        selected = QtWidgets.QColorDialog.getColor(initial, self, "Choose theme color", QtWidgets.QColorDialog.ColorDialogOption.ShowAlphaChannel)
        if selected.isValid():
            format_ = QtGui.QColor().NameFormat.HexArgb if selected.alpha() < 255 else QtGui.QColor().NameFormat.HexRgb
            editor.setText(selected.name(format_))

    def _update_preview(self):
        colors = self._working_colors
        self._preview.setStyleSheet(
            "QFrame#customThemePreview {"
            f"background-color: {colors['backgroundColor']}; color: {colors['normalColor']};"
            f"border: 1px solid {colors['borderColor']}; border-radius: 4px;"
            "} QFrame#customThemePreview QLabel {"
            f"color: {colors['normalColor']}; background-color: transparent; border: none;"
            "} QFrame#customThemePreview QLabel#customThemeSelection {"
            f"background-color: {colors['selectedBackgroundColor']}; color: {colors['normalColor']}; padding: 4px;"
            "} QFrame#customThemePreview QPushButton {"
            f"background-color: {colors['buttonBackgroundColor']}; color: {colors['buttonTextColor']};"
            f"border: 1px solid {colors['buttonBorderColor']}; padding: 5px;"
            "}"
        )

    def _reset_colors(self):
        self._working_colors = copy.deepcopy(self._colors._color_map[self._base_theme.currentData()])
        self._populate_rows()

    def accept(self):
        if self._invalid_paths:
            return
        previous = self._colors._color_map["custom"]
        for color, value in self._working_colors.items():
            self._colors._color_map["custom"][color] = copy.deepcopy(value)
        if not self._colors.save_custom_theme():
            self._colors._color_map["custom"] = previous
            self._status.setText("Unable to save the custom theme. Check that the theme folder is writable and try again.")
            return
        self.theme_saved.emit(copy.deepcopy(self._working_colors))
        super().accept()


class MarkdownDialog(QRememberDialog):
    """
    Dialog box for instructions in markdown format
    """

    def __init__(self, title="Markdown Instructions", source=None, parent=None):
        super().__init__(self.__class__.__name__, parent=parent)
        self.setWindowTitle(title)
        self.setWindowModality(QtCore.Qt.ApplicationModal)
        self._view = QtWidgets.QTextEdit()
        layout = QtWidgets.QVBoxLayout(self)
        layout.addWidget(self._view)
        if source is not None:
            self.load(source)

    def load(self, source: str):
        """loads a source"""
        if source is not None and os.path.isfile(source):
            location = source
        else:
            location = gremlin.util.find_file(source, gremlin.shared_state.root_path)
        if location is not None and os.path.isfile(location):
            syslog.info(f"dialog: found file : {location}")
            self._source = location
            with open(location, "+rt") as f:
                md = f.read()
            self._view.setMarkdown(md)
            return True
        return False


class BaseDialogUi(QRememberDialog):
    """Base class for all UI dialogs.

    The main purpose of this class is to provide the closed signal to dialogs
    so that the main application can react to the dialog being closed if
    desired.
    """

    # Signal emitted when the dialog is being closed
    closed = QtCore.Signal()

    def __init__(self, key: str | None = None, width: int = 400, height: int = 300, parent=None):
        """Creates a new options UI instance.
        :param key the unique key for this dialog
        :param width the default width of the dialog
        :param height the default height of the dialog
        :param parent the parent of this widget
        """
        assert key, "unique key must be provided"
        assert isinstance(width, int) and isinstance(height, int), "width and height must be integers"
        super().__init__(key, width=width, height=height, parent=parent)

    def closeEvent(self, event):
        """Closes the calibration window.

        :param event the close event
        """
        if hasattr(self, "confirmClose"):
            self.confirmClose(event)
        self.closed.emit()
        return super().closeEvent(event)


class QDataTab(QtWidgets.QTabWidget):
    """tab header with a data field"""

    def __init__(self, data=None, parent=None):
        super().__init__(parent)
        self._data = data

    @property
    def data(self):
        return self._data

    @data.setter
    def data(self, value):
        self._data = value


def getRadioContainer(
    label_data_pairs,
    callback,
    default=None,
    horizontal=True,
    label=None,
    parent=None,
    widget_only=False,
):
    """returns an H container for radio buttons
    :param label_data_pairs: list of tuples of (label, data, [tooltip]) for each radio button to create - tooltip is optional
    :param callback: the callback for each radio button - the data component will indicate which radio button was selected
    :param default: the default value to select, set to None to not select anything, if the default doesn't exist, nothing is selected
    :param label: label text to add, if any
    :param horizontal: creates an H container, if false, creates a V container
    """
    widget = QWidget(parent=parent)
    if horizontal:
        layout = QtWidgets.QHBoxLayout(widget)
    else:
        layout = QtWidgets.QVBoxLayout(widget)
    widget.setContentsMargins(0, 0, 0, 0)
    layout.setContentsMargins(0, 0, 0, 0)
    if label:
        layout.addWidget(QtWidgets.QLabel(label))
    for data in label_data_pairs:
        tooltip = None
        if len(data) == 2:
            text, data = data
        elif len(data) == 3:
            text, data, tooltip = data
        else:
            continue  # malformed
        rb = QDataRadioButton(text, data)
        if tooltip:
            rb.setToolTip(tooltip)
        if data == default:
            rb.setChecked(True)
        rb.clicked.connect(callback)
        layout.addWidget(rb)
    layout.addStretch()
    if widget_only:
        return widget
    return (widget, layout)


class QHorizontalSeparator(QtWidgets.QLabel):
    """horizontal separator widget"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setPixmap(Pixmaps().horizontalSeparatorPixmap)


class QHorizontalLine(QtWidgets.QFrame):
    def __init__(self, size=1, color=None, parent=None):
        super().__init__(parent)
        self.setFrameShape(QtWidgets.QFrame.Shape.HLine)
        if color is not None:
            self.setStyleSheet(f"color: {color};")
        self.setLineWidth(size)
        self.setFixedHeight(8)


def get_layout_widgets(layout: QtWidgets.QLayout) -> list:
    """returns a list of layout widgets"""
    widgets = []
    if layout:
        index = layout.count()
        while index >= 0:
            child = layout.itemAt(index)
            if child is not None:
                if child.layout():
                    widgets.extend(get_layout_widgets(child.layout()))
                elif child.widget():
                    widgets.append(child.widget())
            index -= 1

    return widgets


def getLayoutWidgetHeight(layout, max_height=None):
    """gets the maximum height of all the widgets in a layout - assume a horizontal layout up to maximum height if provided"""
    h = max(w.height() for w in get_layout_widgets(layout))
    if max_height:
        h = min(h, max_height)
    return h


def getHContainer(
    widget_or_list=None,
    label: str | None = None,
    parent=None,
    left_stretch: bool = False,
    right_stretch: bool = True,
    alignment=None,
    set_alignment: bool = True,
    min_height=None,
    use_vcontainers=False,
    font: str | None = None,
    left_margin: int = 0,
    right_margin: int = 0,
    top_margin: int = 0,
    bottom_margin: int = 0,
    no_stretch: bool = False,
    widget_only: bool = False,
    align_top: bool = False,
    auto_size: bool = False,
    tooltip: str | None = None,
):
    """gets a qt H container widget

    :param widget_or_list: list of widgets, or a single widget to add to the container - can contain strings that will be converted to a label automatically, use "|" for separator, "||" to insert a stretch
    :param label: label to add to the container (appears first if provided)
    :param parent: parent widget if any
    :param left_stretch: adds the stretch at the start of the container to right align it on the row
    :param use_vcontainers: individual items are wrapped in a vertical container to align top
    :param widget_only: returns just the widget, instead of a (widget, layout) tuple
    :param font: the font to use (optional)
    :param use_vcontainers: flag to place the horizontal container inside a vertical container (for vertical alignment)
    :param min_height: min height in pixels (optional)
    :param alignment: alignment
    :param set_alignment: if set, forces the alignment set with the alignment parameter
    :param auto_size: match widget widths to the widest item. Push button rows have a Cancel-sized minimum.

    """
    widget = QWidget(parent=parent)
    layout = QtWidgets.QHBoxLayout(widget)
    widget.setContentsMargins(0, 0, 0, 0)
    layout.setContentsMargins(left_margin, top_margin, right_margin, bottom_margin)

    stretch = False if no_stretch else left_stretch
    widgets = []

    if min_height is not None:
        widget.setMinimumHeight(min_height)

    if align_top:
        alignment = QtCore.Qt.AlignmentFlag.AlignTop
    elif alignment is None and set_alignment:
        alignment = QtCore.Qt.AlignmentFlag.AlignVCenter

    if label:
        layout.addWidget(QtWidgets.QLabel(label))
        if not no_stretch:
            stretch = True
    if widget_or_list:
        if isinstance(widget_or_list, dict):
            widget_or_list = list(widget_or_list.values())
        if isinstance(widget_or_list, (list, tuple, set)):
            for item in widget_or_list:
                stretch_factor = None
                if item is None:
                    continue  # skip blanks or empty widgets
                if isinstance(item, tuple):
                    # data is a (widget, stretch) tuple
                    item, stretch_factor = item
                if isinstance(item, str):
                    if item == "|":
                        # separator
                        item = QHorizontalSeparator()
                    elif item == "||":
                        layout.addStretch(1)
                        continue
                    else:
                        item = QtWidgets.QLabel(item)
                        if font:
                            item.setFont(font)
                else:
                    widgets.append(item)

                if use_vcontainers:
                    item, _ = getVContainer(item)

                if alignment:
                    if stretch_factor is not None:
                        layout.addWidget(item, stretch=stretch_factor, alignment=alignment)
                    else:
                        layout.addWidget(item, alignment=alignment)
                else:
                    if stretch_factor is not None:
                        layout.addWidget(item, stretch=stretch_factor)
                    else:
                        layout.addWidget(item)
        else:
            if isinstance(widget_or_list, str):
                widget_or_list = QtWidgets.QLabel(widget_or_list)
            else:
                widgets.append(widget_or_list)

            if use_vcontainers:
                widget_or_list, _ = getVContainer(widget_or_list)

            if alignment:
                layout.addWidget(widget_or_list, alignment=alignment)
            else:
                layout.addWidget(widget_or_list)
        stretch = True
    if stretch:
        if left_stretch:
            layout.insertStretch(0)
        else:
            if right_stretch:
                layout.addStretch()

    if tooltip:
        widget.setToolTip(tooltip)

    if auto_size:
        AutoSize(widgets)

    if widget_only:
        return widget

    return (widget, layout)


def getVContainer(
    widget_or_list=None,
    label=None,
    alignment=None,
    font=None,
    parent=None,
    left_margin: int = 0,
    right_margin: int = 0,
    top_margin: int = 0,
    bottom_margin: int = 0,
    no_stretch=False,
    bottom_stretch=False,
    top_stretch=False,
    widget_only=False,
    spacing=0,
):
    """gets a vertical container widget

    Args:
        widget_or_list: The widget or list of widgets to add to the container.
        label: Optional label to add at the top of the container.
        alignment: Alignment for the container.
        font: Font to apply to the label or widgets.
        parent: Parent widget.
        left_margin: Left margin for the layout.
        right_margin: Right margin for the layout.
        top_margin: Top margin for the layout.
        bottom_margin: Bottom margin for the layout.
        no_stretch: If True, disables adding stretch at the bottom.
        bottom_stretch: If True, adds stretch at the bottom.
        top_stretch: If True, adds stretch at the top.
        widget_only: If True, returns only the widget, not the layout.
        spacing: Spacing between items in the layout.
    """

    widget = QWidget(parent=parent)
    layout = QtWidgets.QVBoxLayout(widget)
    widget.setContentsMargins(0, 0, 0, 0)
    layout.setContentsMargins(left_margin, 0, 0, 0)
    if alignment is None:
        alignment = QtCore.Qt.AlignmentFlag.AlignTop
    layout.setAlignment(widget, alignment)
    if top_stretch:
        layout.addStretch()

    stretch = False
    if label:
        layout.addWidget(QtWidgets.QLabel(label))
        stretch = True
    if widget_or_list:
        if isinstance(widget_or_list, dict):
            widget_or_list = list(widget_or_list.values())
        if isinstance(widget_or_list, (list, tuple, set)):
            for item in widget_or_list:
                if item is None:
                    continue
                if isinstance(item, str):
                    if item == "|":
                        # separator
                        item = QHorizontalSeparator()
                    elif item == "||":
                        layout.addStretch(1)
                        continue
                    else:
                        item = QtWidgets.QLabel(item)
                        if font:
                            item.setFont(font)
                    layout.addWidget(item)
                else:
                    layout.addWidget(item)
        else:
            layout.addWidget(widget_or_list)
        stretch = True
    if (not no_stretch and stretch) or bottom_stretch:
        layout.addStretch()

    if widget_only:
        return widget
    return (widget, layout)


def getFlowContainer(widget_or_list=None, label=None, widget_only=False):
    """gets a QT custom flow container"""

    widget = QWidget()
    layout = QFlowLayout(widget)
    widget.setContentsMargins(0, 0, 0, 0)
    layout.setContentsMargins(0, 0, 0, 0)

    if widget_or_list:
        if isinstance(widget_or_list, (tuple, set)):
            widget_or_list = [item for item in widget_or_list]
        elif isinstance(widget_or_list, dict):
            widget_or_list = list(widget_or_list.values())
        elif not isinstance(widget_or_list, list):
            widget_or_list = [widget_or_list]

        if label and isinstance(label, str):
            if label == "|":
                # separator
                item = QHorizontalSeparator()
            else:
                item = QtWidgets.QLabel(label)
            widget_or_list.insert(0, item)

        for item in widget_or_list:
            if isinstance(item, str):
                if item == "|":
                    # separator
                    item = QHorizontalSeparator()
                else:
                    item = QtWidgets.QLabel(item)
            layout.addWidget(item)

    if widget_only:
        return widget
    return (widget, layout)


def getGridContainer(
    widget_or_list=None,
    label=None,
    alignment=QtCore.Qt.AlignmentFlag.AlignLeft,
    start_col=0,
    start_row=None,
    stretch_col=None,
    add_to_widget=None,
    widget_only=False,
    tooltip=None,
    left_margin=0,
    bottom_margin=0,
    align_top=False,
):
    """gets a qt grid container widget

    :param widget_or_list: the widget or widgets to add to the next row - if the item is a string, it's converted to a label, use "|" for a separator
    :param alignment: cell alignment
    :param start_col: starting column where to add the new widget, starting from the left column
    :param start_row: starting row where to add the new widgets
    :param add_to_widget: add widgets to an existing grid widget

    """

    if add_to_widget is not None:
        widget = add_to_widget
        layout: QtWidgets.QGridLayout = widget.layout()
        row = layout.rowCount() if start_row is None else start_row
        stretch = False

    else:
        widget = QWidget()
        layout = QtWidgets.QGridLayout(widget)
        widget.setContentsMargins(left_margin, 0, 0, bottom_margin)
        layout.setContentsMargins(0, 0, 0, 0)
        row = 0 if start_row is None else start_row
        stretch = True

    col = 0 if start_col is None else start_col

    if widget_or_list:
        if isinstance(widget_or_list, tuple):
            widget_or_list = [item for item in widget_or_list]
        elif not isinstance(widget_or_list, list):
            widget_or_list = [widget_or_list]

        if label and isinstance(label, str):
            if label == "|":
                # separator
                item = QHorizontalSeparator()
            else:
                item = QtWidgets.QLabel(label)
            widget_or_list.insert(0, item)

        for item in widget_or_list:
            if isinstance(item, str):
                if item == "|":
                    # separator
                    item = QHorizontalSeparator()
                else:
                    item = QtWidgets.QLabel(item)
            if align_top:
                item = getVContainer([item], widget_only=True)
            layout.addWidget(item, row, col)
            col += 1

    if stretch:
        if stretch_col is not None:
            col = stretch_col
        else:
            col = layout.columnCount()
        layout.addWidget(QWidget(), 0, col)
        layout.setColumnStretch(col, 2)

    if tooltip:
        widget.setToolTip(tooltip)

    if widget_only:
        return widget
    return (widget, layout)


def synchronize_grids(grid_widget_list: list, fill_buttons=True):
    """synchronizes cell widths between multiple grid layouts
    :param widget_or_list: the widget or widgets to add to the next row
    :param fill_buttons: if set, button widgets fill the column width

    """
    if len(grid_widget_list) < 2:
        return  # nothing to do

    g: QtWidgets.QGridLayout
    max_cols = 0
    layouts = [g.layout() for g in grid_widget_list]
    layouts = [ln for ln in layouts if isinstance(ln, QtWidgets.QGridLayout)]
    max_cols = max(g.columnCount() for g in layouts)

    for col in range(max_cols):
        width = 0
        widgets = []
        for g in layouts:
            rows = g.rowCount()
            if col < g.columnCount():
                for row in range(rows):
                    widget_item = g.itemAtPosition(row, col)
                    if widget_item is not None:
                        widget = widget_item.wid
                        if fill_buttons and isinstance(widget, QtWidgets.QPushButton) and widget.text():
                            # push button with text
                            widgets.append(widget)
                        width = max(width, widget_item.minimumSize().width())
                        # width = max(width, widget.sizeHint().width())

        for g in layouts:
            g.setColumnMinimumWidth(col, width)
            widget: QWidget
            for widget in widgets:
                widget.setMinimumWidth(width)


def getGroupContainer(widget_or_list=None, label=None, alignment=None, parent=None):
    """gets a qt H container widget"""
    widget = QtWidgets.QGroupBox(title=label, parent=parent)
    layout = QtWidgets.QVBoxLayout(widget)
    widget.setContentsMargins(0, 0, 0, 0)
    # layout.setContentsMargins(0,0,0,0)
    if alignment is None:
        alignment = QtCore.Qt.AlignmentFlag.AlignTop

    layout.setAlignment(widget, alignment)
    stretch = False
    if label:
        layout.addWidget(QtWidgets.QLabel(label))

        stretch = True
    if widget_or_list:
        if isinstance(widget_or_list, (list, tuple)):
            for item in widget_or_list:
                layout.addWidget(item)
        else:
            layout.addWidget(widget_or_list)
        stretch = True
    if stretch:
        layout.addStretch()
    return (widget, layout)


class QJoystickRangeWidget(QWidget):
    """a widget that displays and collects range information for a joytick"""

    valueChanged = QtCore.Signal(object)  # occurs when the data range value changes ((min,max)) or (value) - passes the normalized values or single value
    modeChanged = QtCore.Signal()  # occurs if the mode changes from single value to range mode
    rangeChanged = QtCore.Signal(object)  # occurs when the range (command) data changes  ((min,max)) or (value) - passes the new command data or single value
    invertChanged = QtCore.Signal()  # occurs when inversion flag is changed

    def __init__(
        self,
        data=None,
        min_cmd=-1,
        max_cmd=1,
        min_norm=-1,
        max_norm=1,
        decimals=3,
        min_range=-1,
        max_range=1,
        is_range=True,
        show_mode_change=False,
        show_inverted=True,
        show_command=True,
        inverted=False,
        step=0.1,
        parent=None,
    ):
        """
        :param data: the data object if any
        :param min_range: the default min range of the widget
        :param max_range: the default max range of the widget
        :param decimals: the number of decimal places to display
        :param is_range: if set, the widget displays a min/max range, if false displays a single value range
        """
        super().__init__(parent)

        self.data = data

        assert gremlin.util.valueInRange(min_norm, -1, 1)
        assert gremlin.util.valueInRange(max_norm, -1, 1)

        self._min_range = min_range  # min possible input range
        self._max_range = max_range  # max possible input range
        self._showCommandRange = True
        self._showNormalizedRange = True
        self._showPercentRange = True
        self._showDataRange = True
        self._showModeChange = show_mode_change
        self._decimals = decimals
        self._is_range = is_range
        self._inverted = inverted
        self._verbose = gremlin.config.Configuration().verbose_mode_ui_level(1)
        self._step = step

        min_cmd = gremlin.util.clamp(min_cmd, min_range, max_range)
        max_cmd = gremlin.util.clamp(max_cmd, min_range, max_range)

        self._last_cmd_min = min_cmd
        self._last_cmd_max = max_cmd

        self._last_min = min_cmd
        self._last_max = max_cmd

        main_layout = QtWidgets.QVBoxLayout(self)

        w = gremlin.shared_state.char_width * 12  # get_text_width("0000000.0000")

        output_data_entry_widget = QWidget()
        _output_data_entry_layout = QtWidgets.QGridLayout(output_data_entry_widget)

        # output range
        border_color = Color().warningColor()
        css = f"""
            QLineEdit {{
                border: 1px solid {border_color};
            }}
            """
        self._command_min_widget = QFloatLineEdit()
        self._command_min_widget.setRange(min_range, max_range)
        self._command_min_widget.setStep(step)
        self._command_min_widget.setStyleSheet(css)
        self._command_min_widget.setValue(min_cmd)
        self._command_min_widget.valueChanged.connect(self._update_command_min_range)
        self._command_min_widget.setMinimumWidth(w)

        # output value
        min_output = gremlin.util.scale_to_range(min_norm, target_min=min_cmd, target_max=max_cmd)
        max_output = gremlin.util.scale_to_range(max_norm, target_min=min_cmd, target_max=max_cmd)

        # output percentage
        min_percent = gremlin.util.scale_to_range(min_norm, target_min=0, target_max=100)
        max_percent = gremlin.util.scale_to_range(max_norm, target_min=0, target_max=100)

        # output range
        self._command_max_widget = QFloatLineEdit()
        self._command_max_widget.setRange(min_range, max_range)
        self._command_max_widget.setValue(max_cmd)
        self._command_max_widget.setStep(step)
        self._command_max_widget.setMinimumWidth(w)
        self._command_max_widget.valueChanged.connect(self._update_command_max_range)
        self._command_max_widget.setStyleSheet(css)

        # output min
        self._data_min_widget = QFloatLineEdit()
        self._data_min_widget.setRange(min_range, max_range)
        if min_range < -1 or max_range > 1:
            self._data_min_widget.setDecimals(0)
        self._data_min_widget.setValue(min_output)
        self._data_min_widget.setMinimumWidth(w)
        self._data_min_widget.valueChanged.connect(self._update_data_min_range)

        # output max
        self._data_max_widget = QFloatLineEdit()
        self._data_max_widget.setRange(min_range, max_range)
        if min_range < -1 or max_range > 1:
            self._data_max_widget.setDecimals(0)
        self._data_max_widget.setValue(max_output)
        self._data_max_widget.setMinimumWidth(w)
        self._data_max_widget.valueChanged.connect(self._update_data_max_range)

        # normalized is -1 to + 1
        self._normalized_min_widget = QFloatLineEdit()
        self._normalized_min_widget.setRange(-1, 1)
        self._normalized_min_widget.setValue(min_norm)
        self._normalized_min_widget.setMinimumWidth(w)
        self._normalized_min_widget.valueChanged.connect(self._update_from_normalized)

        self._normalized_max_widget = QFloatLineEdit()
        self._normalized_max_widget.setRange(-1, 1)
        self._normalized_max_widget.setValue(max_norm)
        self._normalized_max_widget.setMinimumWidth(w)

        self._normalized_max_widget.valueChanged.connect(self._update_from_normalized)

        self._percent_min_widget = QFloatLineEdit(decimals=2)
        # self._output_min_percent_range_widget.setReadOnly(True)
        self._percent_min_widget.setRange(0, 100)
        self._percent_min_widget.setValue(min_percent)
        self._percent_min_widget.setMinimumWidth(w)
        self._percent_min_widget.valueChanged.connect(self._update_from_percent)

        self._percent_max_widget = QFloatLineEdit(decimals=2)
        # self._output_max_percent_range_widget.setReadOnly(True)
        self._percent_max_widget.setRange(0, 100)
        self._percent_max_widget.setValue(max_percent)
        self._percent_max_widget.setMinimumWidth(w)
        self._percent_max_widget.valueChanged.connect(self._update_from_percent)

        # inverted flag
        self._invert_output_widget = QtWidgets.QCheckBox("Invert Output")
        self._invert_output_widget.setChecked(inverted)
        self._invert_output_widget.clicked.connect(self._inverted_changed)

        # options container
        widget, options_layout = getHContainer()
        options_layout.addWidget(self._invert_output_widget)

        main_layout.addWidget(widget)

        # single or range mode
        widgets = []
        widget = QDataRadioButton("Single Value", data=False)
        widget.clicked.connect(self._mode_changed)
        widgets.append(widget)
        widget = QDataRadioButton("Range Mode", data=True)
        widget.clicked.connect(self._mode_changed)
        widgets.append(widget)

        self._output_mode_widget, _ = getHContainer(widgets, "Output Mode:")

        options_layout.addWidget(self._output_mode_widget)
        options_layout.addStretch()

        grids = []

        self.grid_header, _ = getGridContainer(
            [
                QtWidgets.QLabel(""),
                QtWidgets.QLabel("Min:"),
                QtWidgets.QLabel("Max:"),
            ]
        )

        grids.append(self.grid_header)

        self.grid_data, _ = getGridContainer(
            [
                QtWidgets.QLabel("Output Value:"),
                self._data_min_widget,
                self._data_max_widget,
                "",
            ]
        )

        grids.append(self.grid_data)

        self.grid_normalized, _ = getGridContainer(
            [
                QtWidgets.QLabel("Normalized:"),
                self._normalized_min_widget,
                self._normalized_max_widget,
                "",
            ]
        )

        grids.append(self.grid_normalized)

        self.grid_percent, _ = getGridContainer(
            [
                QtWidgets.QLabel("Percent:"),
                self._percent_min_widget,
                self._percent_max_widget,
                "",
            ]
        )

        grids.append(self.grid_percent)

        self.grid_command, _ = getGridContainer(
            [
                QtWidgets.QLabel("Command Range:"),
                self._command_min_widget,
                self._command_max_widget,
                "(output is scaled to this range)",
            ]
        )

        grids.append(self.grid_command)

        for grid in grids:
            main_layout.addWidget(grid)

        # make the grids line up
        synchronize_grids(grids)

        # hide grids by default
        self.grid_data.setVisible(self._showDataRange)
        self.grid_command.setVisible(self._showCommandRange)
        self.grid_header.setVisible(is_range)
        self._percent_max_widget.setVisible(is_range)
        self._output_mode_widget.setVisible(show_mode_change)
        self._normalized_max_widget.setVisible(is_range)
        self._normalized_min_widget.setVisible(is_range)
        self._data_max_widget.setVisible(is_range)
        self._invert_output_widget.setVisible(is_range)

        if self._verbose:
            syslog.info(
                f"JRANGE: init():   output: {min_output:0.3f} {max_output:0.3f} normalized: {min_norm:0.3f} {max_norm:0.3f} percent: {min_percent:0.3f} {max_percent:0.3f} cmd: {min_cmd:0.3f} {max_cmd:0.3f} "
            )

        self._update_decimals()

    def _update_command_min_range(self, value):
        """called when min command value changes"""
        self._update_widget_decimals(self._command_min_widget)
        self._update_from_command(value)

    def _update_command_max_range(self, value):
        """called when max command value changes"""
        self._update_widget_decimals(self._command_max_widget)
        self._update_from_command(value)

    def _update_data_min_range(self, value):
        """called when min data value changes"""
        self._update_widget_decimals(self._data_min_widget)
        self._update_from_output(value)

    def _update_data_max_range(self, value):
        """called when max data value changes"""
        self._update_widget_decimals(self._data_max_widget)
        self._update_from_output(value)

    def _update_decimals(self):
        """updates decimal range based on the range values of each component"""
        widgets = [
            self._command_min_widget,
            self._command_max_widget,
            self._data_min_widget,
            self._data_max_widget,
        ]
        for widget in widgets:
            self._update_widget_decimals(widget)

    def _update_widget_decimals(self, widget):
        """updates decimal display for a given float line widget"""
        v1 = widget.minimum()
        v2 = widget.maximum()
        if v1 < -1 or v2 > 1:
            widget.setDecimals(0)
        else:
            widget.setDecimals(3)

    @QtCore.Slot(bool)
    def _inverted_changed(self, checked: bool):
        self.inverted = checked
        self.invertChanged.emit()

    @QtCore.Slot()
    def _mode_changed(self):
        """called when the mode changes from range (true) to single (false)"""
        widget = self.sender()
        self.isRange = widget.data
        is_range = widget.data
        self.isRange = is_range

    def _update_from_normalized(self, emit=True):

        min_cmd = self._command_min_widget.value()  # minimum range
        if min_cmd is None:
            return  # bad data

        max_cmd = self._command_max_widget.value()  # maximum range
        if max_cmd is None:
            return  # bad data

        min_norm = self._normalized_min_widget.value()
        if min_norm is None:
            return  # bad data
        max_norm = self._normalized_max_widget.value()
        if max_norm is None:
            return  # bad data
        min_cmd = self._command_min_widget.value()  # minimum range
        max_cmd = self._command_max_widget.value()  # maximum range

        min_value = gremlin.util.scale_to_range(
            min_norm,
            source_min=min_norm,
            source_max=max_norm,
            target_min=min_cmd,
            target_max=max_cmd,
        )
        max_value = gremlin.util.scale_to_range(
            max_norm,
            source_min=min_norm,
            source_max=max_norm,
            target_min=min_cmd,
            target_max=max_cmd,
        )

        if self._last_min != min_value or self._last_max != max_value:
            min_percent = gremlin.util.scale_to_range(
                min_value,
                source_min=min_cmd,
                source_max=max_cmd,
                target_min=0,
                target_max=100,
            )
            max_percent = gremlin.util.scale_to_range(
                max_value,
                source_min=min_cmd,
                source_max=max_cmd,
                target_min=0,
                target_max=100,
            )

            self._last_min = min_value
            self._last_max = max_value

            with QtCore.QSignalBlocker(self._data_min_widget):
                self._data_min_widget.setValue(min_value)
            with QtCore.QSignalBlocker(self._data_max_widget):
                self._data_max_widget.setValue(max_value)

            with QtCore.QSignalBlocker(self._percent_min_widget):
                self._percent_min_widget.setValue(min_percent)
            with QtCore.QSignalBlocker(self._percent_max_widget):
                self._percent_max_widget.setValue(max_percent)

            if self._verbose:
                syslog.info(
                    f"JRANGE: update from normalized:   output: {min_value:0.3f} {max_value:0.3f} normalized: {min_norm:0.3f} {max_norm:0.3f} percent: {min_percent:0.3f} {max_percent:0.3f} cmd: {min_cmd:0.3f} {max_cmd:0.3f} "
                )

            if emit:
                if self._is_range:
                    self.valueChanged.emit((min_norm, max_norm))
                else:
                    self.valueChanged.emit(min_norm)

    def _update_from_percent(self, value: float, emit=True):
        min_percent = self._percent_min_widget.value()
        if min_percent is None:
            return  # bad data
        max_percent = self._percent_max_widget.value()
        if max_percent is None:
            return  # bad data
        min_cmd = self._command_min_widget.value()  # minimum range
        if min_cmd is None:
            return  # bad data
        max_cmd = self._command_max_widget.value()  # maximum range
        if max_cmd is None:
            return  # bad data
        min_value = gremlin.util.scale_to_range(
            min_percent,
            source_min=0,
            source_max=100,
            target_min=min_cmd,
            target_max=max_cmd,
        )
        max_value = gremlin.util.scale_to_range(
            max_percent,
            source_min=0,
            source_max=100,
            target_min=min_cmd,
            target_max=max_cmd,
        )
        min_norm = gremlin.util.scale_to_range(min_value, source_min=min_cmd, source_max=max_cmd)  # to -1, 1
        max_norm = gremlin.util.scale_to_range(max_value, source_min=min_cmd, source_max=max_cmd)  # to -1, 1

        if self._last_min != min_value or self._last_max != max_value:
            self._last_min = min_value
            self._last_max = max_value

            with QtCore.QSignalBlocker(self._data_min_widget):
                self._data_min_widget.setValue(min_value)
            with QtCore.QSignalBlocker(self._data_max_widget):
                self._data_max_widget.setValue(max_value)

            with QtCore.QSignalBlocker(self._normalized_min_widget):
                self._normalized_min_widget.setValue(min_norm)
            with QtCore.QSignalBlocker(self._normalized_max_widget):
                self._normalized_max_widget.setValue(max_norm)

            if self._verbose:
                syslog.info(
                    f"JRANGE: update from percent:   output: {min_value:0.3f} {max_value:0.3f} normalized: {min_norm:0.3f} {max_norm:0.3f} percent: {min_percent:0.3f} {max_percent:0.3f} cmd: {min_cmd:0.3f} {max_cmd:0.3f} "
                )

            if emit:
                if self._is_range:
                    self.valueChanged.emit((min_norm, max_norm))
                else:
                    self.valueChanged.emit(min_norm)

    def _update_from_output(self, value, emit=True):
        min_cmd = self._command_min_widget.value()  # minimum range
        if min_cmd is None:
            return  # bad data

        max_cmd = self._command_max_widget.value()  # maximum range
        if max_cmd is None:
            return  # bad data

        min_norm = self._normalized_min_widget.value()
        if min_norm is None:
            return  # bad data
        max_norm = self._normalized_max_widget.value()
        if max_norm is None:
            return  # bad data
        min_cmd = self._command_min_widget.value()  # minimum range
        max_cmd = self._command_max_widget.value()  # maximum range

        min_source = self._data_min_widget.value()
        if min_source is None:
            return  # bad data
        max_source = self._data_max_widget.value()
        if max_source is None:
            return  # bad data

        min_range = self._min_range
        max_range = self._max_range

        min_value = gremlin.util.clamp(min_source, min_range, max_range)
        max_value = gremlin.util.clamp(max_source, min_range, max_range)

        min_norm = gremlin.util.scale_to_range(min_value, source_min=min_cmd, source_max=max_cmd)  # to -1, 1
        max_norm = gremlin.util.scale_to_range(max_value, source_min=min_cmd, source_max=max_cmd)  # to -1, 1
        min_percent = gremlin.util.scale_to_range(
            min_norm,
            source_min=min_norm,
            source_max=max_norm,
            target_min=0,
            target_max=100,
        )
        max_percent = gremlin.util.scale_to_range(
            max_norm,
            source_min=min_norm,
            source_max=max_norm,
            target_min=0,
            target_max=100,
        )

        self._last_cmd_min = min_cmd
        self._last_cmd_max = max_cmd

        self._last_min = min_value
        self._last_max = max_value

        with QtCore.QSignalBlocker(self._normalized_min_widget):
            self._normalized_min_widget.setValue(min_norm)
        with QtCore.QSignalBlocker(self._normalized_max_widget):
            self._normalized_max_widget.setValue(max_norm)

        with QtCore.QSignalBlocker(self._percent_min_widget):
            self._percent_min_widget.setValue(min_percent)
        with QtCore.QSignalBlocker(self._percent_max_widget):
            self._percent_max_widget.setValue(max_percent)

        if self._verbose:
            syslog.info(
                f"JRANGE: update from output:   output: {min_value:0.3f} {max_value:0.3f} normalized: {min_norm:0.3f} {max_norm:0.3f} percent: {min_percent:0.3f} {max_percent:0.3f} cmd: {min_cmd:0.3f} {max_cmd:0.3f} "
            )

        if emit:
            if self._is_range:
                self.valueChanged.emit((min_norm, max_norm))
            else:
                self.valueChanged.emit(min_norm)

    def _update_from_command(self, value, emit=True):

        min_cmd = self._command_min_widget.value()  # minimum range
        if min_cmd is None:
            return  # bad data

        max_cmd = self._command_max_widget.value()  # maximum range
        if max_cmd is None:
            return  # bad data

        min_norm = self._normalized_min_widget.value()
        if min_norm is None:
            return  # bad data
        max_norm = self._normalized_max_widget.value()
        if max_norm is None:
            return  # bad data

        if self._last_cmd_min != min_cmd or self._last_cmd_max != max_cmd:
            min_value = gremlin.util.scale_to_range(
                min_norm,
                source_min=min_norm,
                source_max=max_norm,
                target_min=min_cmd,
                target_max=max_cmd,
            )
            max_value = gremlin.util.scale_to_range(
                max_norm,
                source_min=min_norm,
                source_max=max_norm,
                target_min=min_cmd,
                target_max=max_cmd,
            )

            self._last_cmd_min = min_cmd
            self._last_cmd_max = max_cmd

            self._last_min = min_value
            self._last_max = max_value

            with QtCore.QSignalBlocker(self._data_min_widget):
                self._data_min_widget.setValue(min_value)
            with QtCore.QSignalBlocker(self._data_max_widget):
                self._data_max_widget.setValue(max_value)

            if self._verbose:
                min_percent = self._percent_min_widget.value()
                max_percent = self._percent_max_widget.value()
                if min_percent is None:
                    min_percent = self._percent_min_widget.value()
                    min_percent = 0
                if max_percent is None:
                    max_percent = 0

                syslog.info(
                    f"JRANGE: update from command:   output: {min_value:0.3f} {max_value:0.3f} normalized: {min_norm:0.3f} {max_norm:0.3f} percent: {min_percent:0.3f} {max_percent:0.3f} cmd: {min_cmd:0.3f} {max_cmd:0.3f} "
                )

            if emit:
                if self._is_range:
                    self.rangeChanged.emit((min_cmd, max_cmd))
                    self.valueChanged.emit((min_norm, max_norm))
                else:
                    self.rangeChanged.emit(min_cmd)
                    self.valueChanged.emit(min_norm)

    @property
    def min_range(self) -> float:
        return self._data_min_widget.value()

    @min_range.setter
    def min_range(self, value: float):
        if self._data_min_widget.value() != value:
            self._data_min_widget.setValue(value)

    @property
    def max_range(self) -> float:
        return self._data_max_widget.value()

    @max_range.setter
    def max_range(self, value: float):
        if self._data_max_widget.value() != value:
            self._data_max_widget.setValue(value)

    @property
    def min_command(self) -> float:
        return self._command_min_widget.value()

    @min_command.setter
    def min_command(self, value: float):
        if self._command_min_widget.value() != value:
            self._command_min_widget.setValue(value)

    @property
    def max_command(self) -> float:
        return self._command_max_widget.value()

    @max_command.setter
    def max_command(self, value: float):
        if self._command_max_widget.value() != value:
            self._command_max_widget.setValue(value)

    @property
    def inverted(self) -> bool:
        return self._inverted

    @inverted.setter
    def inverted(self, value: bool):
        if self._inverted != value:
            self._inverted = value
            self.invertChanged.emit()
            with QtCore.QSignalBlocker(self._invert_output_widget):
                self._invert_output_widget.setChecked(value)

    def setLimits(self, value: float, max_value: float | None = None):
        """sets the overall max values for command range and output values"""
        if value == max_value:
            # syslog = logging.getLogger("system")
            syslog.error(f"RANGE WIDGET: cannot set range to the same value: {value:0.3f} - skipping")
            return

        self._min_range = value
        self._max_range = value
        min_value = self._data_min_widget.value()
        max_value = self._data_min_widget.value()
        min_cmd = self._command_min_widget.value()
        max_cmd = self._command_max_widget.value()
        if not gremlin.util.valueInRange(min_value, self._min_range, self._max_range):
            value = gremlin.util.clamp(min_value, self._min_range, self._max_range)
            self._data_min_widget.setValue(value)
        if not gremlin.util.valueInRange(max_value, self._min_range, self._max_range):
            value = gremlin.util.clamp(max_value, self._min_range, self._max_range)
            self._data_max_widget.setValue(value)
        if not gremlin.util.valueInRange(min_cmd, self._min_range, self._max_range):
            value = gremlin.util.clamp(min_cmd, self._min_range, self._max_range)
            self._command_min_widget.setValue(value)
        if not gremlin.util.valueInRange(max_cmd, self._min_range, self._max_range):
            value = gremlin.util.clamp(max_cmd, self._min_range, self._max_range)
            self._command_max_widget.setValue(value)
        self._update_from_normalized()

    def setRange(self, value: float, max_value: float):
        """updates the overall command range min and max values"""

        with QtCore.QSignalBlocker(self._command_min_widget):
            # self._command_min_widget.setRange(value, max_value)
            self._command_min_widget.setValue(value)

        # with QtCore.QSignalBlocker(self._data_min_widget):
        #     self._data_min_widget.setRange(value, max_value)

        with QtCore.QSignalBlocker(self._command_max_widget):
            # self._command_max_widget.setRange(value, max_value)
            self._command_max_widget.setValue(max_value)

        # with QtCore.QSignalBlocker(self._data_max_widget):
        #     self._data_max_widget.setRange(value, max_value)

        self._update_from_command(None, False)

    def setPercent(self, percent: float, max_percent: float | None = None):
        """updates based on percentage"""
        percent = gremlin.util.clamp(percent, 0, 100)
        with QtCore.QSignalBlocker(self._percent_min_widget):
            self._percent_min_widget.setValue(percent)

        if self._is_range:
            assert max_percent is not None, "Missing max value must be provided in range mode"
            max_percent = gremlin.util.clamp(max_percent, 0, 100)
            with QtCore.QSignalBlocker(self._percent_max_widget):
                self._percent_max_widget.setValue(max_percent)
        self._update_from_percent(None, False)

    def setNormalized(self, norm: float, max_norm: float | None = None):
        """updates range from normalized values (-1 to +1)"""
        norm = gremlin.util.clamp(norm, -1, 1)
        with QtCore.QSignalBlocker(self._normalized_min_widget):
            self._normalized_min_widget.setValue(norm)

        if self._is_range:
            assert max_norm is not None, "Missing max value must be provided in range mode"
            max_norm = gremlin.util.clamp(max_norm, -1, 1)
            with QtCore.QSignalBlocker(self._normalized_max_widget):
                self._normalized_max_widget.setValue(max_norm)

        self._update_from_normalized(False)

    def setValue(self, value: float, max_value: float | None = None):
        """updates normalized value"""
        self.setNormalized(value, max_value)

    def setOutput(self, min_value, max_value=None):
        """sets the output range value"""

        if self._is_range and max_value is None:
            # if the widget is a range value, expecting two data points
            raise ValueError()
        elif not self._is_range and max_value is None:
            # not a range item, make max the same as min
            max_value = min_value

        # syslog = logging.getLogger("system")
        verbose = gremlin.config.Configuration().verbose_mode_detailed
        min_cmd = self._command_min_widget.value()
        if min_cmd is None:
            return  # bad data
        max_cmd = self._command_max_widget.value()
        if max_cmd is None:
            return  # bad data
        min_value = gremlin.util.clamp(min_value, min_cmd, max_cmd)
        max_value = gremlin.util.clamp(max_value, min_cmd, max_cmd)

        with QtCore.QSignalBlocker(self._data_min_widget):
            self._data_min_widget.setValue(min_value)
        with QtCore.QSignalBlocker(self._data_max_widget):
            self._data_max_widget.setValue(max_value)

        if verbose:
            syslog.info(f"Range widget set value: {min_value:0.3f} {max_value:0.3f}  commmand: {min_cmd:0.3f} {max_cmd:0.3f}")
        self._update_from_output(None, False)

    def getNormalized(self) -> tuple | float:
        """gets the normalized value"""
        if self._is_range:
            return (self._data_min_widget.value(), self._data_max_widget.value())
        else:
            return self._data_min_widget.value()

    def getValue(self) -> tuple | float:
        """returns normalized values -1 to + 1 (min,max)"""
        return self.getNormalized()

    def showCommandRange(self, value: bool):
        """show/hide the command range"""
        self._showCommandRange = value
        self.grid_command.setVisible(value)
        header_visible = not value and not self._is_range
        self.grid_header.setVisible(header_visible)

    def showPercentRange(self, value: bool):
        """show/hid the percentage range"""
        self._showPercentRange = value
        self.grid_percent.setVisible(value)

    def showNormalizedRange(self, value: bool):
        """show/hide the normalized range"""
        self._showNormalizedRange = value
        self.grid_normalized.setVisible(value)

    def showDataRange(self, value: bool):
        """show/hide the value range"""
        self._showDataRange = value
        self.grid_data.setVisible(value)

    def showModeChange(self, value: bool):
        """show/hide mode change radio buttons"""
        self._showModeChange = value
        self._output_mode_widget.setVisible(value)

    def showInverted(self, value: bool):
        self._showInverted = value
        self._invert_output_widget.setVisible(value)

    @property
    def isRange(self) -> bool:
        """enables single value mode if false or min/max mode if true"""
        return self._is_range

    @isRange.setter
    def isRange(self, value: bool):
        if value != self._is_range:
            self._is_range = value
            visible = value
            self._data_max_widget.setVisible(visible)
            self._normalized_max_widget.setVisible(visible)
            self._percent_max_widget.setVisible(visible)
            header_visible = self._is_range
            self.grid_header.setVisible(header_visible)
            self._invert_output_widget.setVisible(visible)
            self.modeChanged.emit()


class QPaginator(QWidget):
    """table view that displays paginated data"""

    pageChanged = QtCore.Signal(int, int, int)  # fires when the page is changed (page_number, start_index, end_index)

    def __init__(self, item_count=0, page_size=10):
        """setups the data model and callback to get a model by index"""
        super().__init__()
        self._item_count = item_count
        self._page_size = page_size
        self._current_page = 1
        self._total_pages = 0
        self._start_index = 0
        self._end_index = 0

        self.init_ui()
        self._update_data()

    @property
    def totalPages(self) -> int:
        """number of total pages"""
        return self._total_pages

    @property
    def startIndex(self) -> int:
        """gets the paginators first row index"""
        return self._start_index

    @property
    def endIndex(self) -> int:
        """gets the paginator end row index"""
        return self._end_index

    @property
    def itemCount(self) -> int:
        return self._item_count

    def _update_data(self, emit=True):
        self._total_pages = (self._item_count + self._page_size - 1) // self._page_size
        self._update_data_view(emit)

    def setItemCount(self, count, emit=True):
        self._item_count = count
        self._update_data(emit)

    def setPageSize(self, page_size: int, emit=True):
        if self._page_size != page_size:
            self._page_size = page_size
            self._update_data(emit)

    def setPageNumber(self, page_number: int, emit=True):
        """set page 1 to n"""
        page_number = max(page_number, 1)
        self._current_page = page_number
        self._update_data(emit)

    def init_ui(self):

        self._first_button_widget = QtWidgets.QPushButton()
        icon = load_icon("fa5s.angle-double-left")
        self._first_button_widget.setIcon(icon)
        self._first_button_widget.setToolTip("Previous")
        self._first_button_widget.clicked.connect(self._first_page)

        self._prev_button_widget = QtWidgets.QPushButton()
        icon = load_icon("fa5s.angle-left")
        self._prev_button_widget.setIcon(icon)
        self._prev_button_widget.setToolTip("Previous")
        self._prev_button_widget.clicked.connect(self._prev_page)

        self._next_button_widget = QtWidgets.QPushButton()
        icon = load_icon("fa5s.angle-right")
        self._next_button_widget.setIcon(icon)
        self._next_button_widget.setToolTip("Next")
        self._next_button_widget.clicked.connect(self._next_page)

        self._last_button_widget = QtWidgets.QPushButton()
        icon = load_icon("fa5s.angle-double-right")
        self._last_button_widget.setIcon(icon)
        self._last_button_widget.setToolTip("Next")
        self._last_button_widget.clicked.connect(self._last_page)

        self._page_label_widget = QtWidgets.QLabel()
        self._page_input_widget = QtWidgets.QLineEdit()
        self._page_input_widget.returnPressed.connect(self._go_to_page)

        widgets = [
            self._page_label_widget,
            self._first_button_widget,
            self._prev_button_widget,
            self._page_input_widget,
            self._next_button_widget,
            self._last_button_widget,
        ]

        _, layout = getHContainer(widgets)
        self.setLayout(layout)
        self._update_data()
        self._update_display()

    def _update_display(self):
        """updates the display items"""
        enabled = self._item_count > 0
        if enabled:
            self._page_label_widget.setText(f"Page {self._current_page} of {self._total_pages} ({self._start_index + 1}-{self._end_index})")
            with QtCore.QSignalBlocker(self._page_input_widget):
                self._page_input_widget.setText(f"{self._current_page}")
        else:
            # no data
            self._page_label_widget.setText("No items")
            self._page_input_widget.setText("")
        self.setEnabled(enabled)

    def _update_data_view(self, emit=True):
        """updates the widget when pagination changes"""
        if self._item_count:
            self._start_index = (self._current_page - 1) * self._page_size
            self._end_index = min(self._start_index + self._page_size, self._item_count)
            if emit:
                self.pageChanged.emit(self._current_page, self._start_index, self._end_index)
        self._update_display()

    @QtCore.Slot()
    def _prev_page(self):
        if self._current_page > 1:
            self._current_page -= 1
            self._update_data_view()

    @QtCore.Slot()
    def _next_page(self):
        if self._current_page < self._total_pages:
            self._current_page += 1
            self._update_data_view()

    @QtCore.Slot()
    def _first_page(self):
        if self._current_page > 1:
            self._current_page = 1
            self._update_data_view()

    @QtCore.Slot()
    def _last_page(self):
        last_page = self._total_pages
        if self._current_page != last_page:
            self._current_page = last_page
            self._update_data_view()

    def _go_to_page(self):
        text = self._page_input_widget.text()
        if text and text.isnumeric():
            page_num = int(text)
            if 1 <= page_num <= self._total_pages:
                self._current_page = page_num
                self._update_data_view()
            else:
                self._page_input_widget.clear()


class IconGenerator:
    def __init__(self):
        for index in range(128):
            text = f"{index + 1}"
            name = f"icon_button_{index + 1:03}"
            self.gen(text, name, False)
            self.gen(text, name, True)
        axes = ["X", "Y", "Z", "S1", "S2", "RX", "RY", "RZ"]
        for index, text in enumerate(axes):
            axis = index + 1
            name = f"icon_axis_{axis:03}"
            self.gen(text, name, False)
            self.gen(text, name, True)

    def gen(self, text: str, name: str, is_dark=False):
        """creates the background for the image"""
        size = 64

        image = QtGui.QImage(size, size, QtGui.QImage.Format.Format_ARGB32)
        painter = QtGui.QPainter(image)
        background_color = QtGui.QColor(0x00, 0x00, 0x00, 0x00)
        image.fill(background_color)

        foreground_color = QtGui.QColor(Color().normalDarkColor() if is_dark else Color().normalLightColor())
        painter.setPen(foreground_color)
        font = QtGui.QFont("Arial", 24)
        painter.setFont(font)

        metrics = QtGui.QFontMetrics(font)
        text_rect = metrics.boundingRect(text)
        widget_rect = QtCore.QRect(0, 0, size, size)

        text_y = widget_rect.y() + (widget_rect.height() - text_rect.height()) / 2 + metrics.ascent()
        text_x = widget_rect.x() + (widget_rect.width() - text_rect.width()) / 2

        painter.drawText(text_x, text_y, text)

        painter.end()

        prefix = "dark_" if is_dark else ""
        folder = os.path.join(gremlin.shared_state.root_path, "icons")
        if not os.path.isdir(folder):
            os.mkdir(folder)

        image_path = os.path.join(folder, f"{prefix}{name.casefold()}.png")
        if os.path.isfile(image_path):
            os.unlink(image_path)

        pixmap = QtGui.QPixmap.fromImage(image)
        pixmap.save(image_path, "PNG")


class QGroupBox(QtWidgets.QGroupBox):
    pass


class QRoundedGroupBox(QtWidgets.QGroupBox):
    """a group box with a rounded accent border, color, and an optional title."""

    def __init__(
        self,
        title: str | None = None,
        parent=None,
        *,
        radius: int = 4,
        color: str | None = None,
        layout: QtWidgets.QLayout | None = None,
    ):
        super().__init__(parent)
        self._radius = radius
        self._color = color or Color().groupBoxGrayColor()
        self.setLayout(layout if layout is not None else QtWidgets.QVBoxLayout())
        self.setTitle(title)

    @property
    def color(self) -> str:
        return self._color

    def setTitle(self, title: str | None):
        super().setTitle(title or "")
        title_spacing = "margin-top: 10px; padding-top: 12px;" if title else ""
        self.setStyleSheet(
            f"QRoundedGroupBox {{ border: 1px solid {self.color}; border-radius: {self._radius}px; {title_spacing} }}"
            f"QRoundedGroupBox::title {{ color: {self.color}; subcontrol-origin: margin; left: 10px; padding: 0 4px; }}"
        )

    def addWidget(self, widget: QWidget):
        """Add a child to the content layout."""
        self.layout().addWidget(widget)

    def removeWidget(self, widget: QWidget):
        """Detach a child so it can be used elsewhere."""
        layout = self.layout()
        if layout.indexOf(widget) >= 0:
            layout.removeWidget(widget)
            widget.setParent(None)

    def clearWidget(self, widget: QWidget | None = None):
        """Delete a child, or clear the content layout if no child is given."""
        layout = self.layout()
        if widget is None:
            gremlin.util.clear_layout(layout)
        elif layout.indexOf(widget) >= 0:
            layout.removeWidget(widget)
            gremlin.util.delete_widget(widget)


class QGroupBoxV(QtWidgets.QGroupBox):
    def __init__(self, title: str | None = None, value: bool | None = None, callback=None, parent=None):
        super().__init__(parent)
        self.setContentsMargins(0, 0, 0, 0)

        if title:
            self.setTitle(title)
        self.main_layout = QtWidgets.QVBoxLayout(self)
        self._callback = None
        if value is not None:
            self.setCheckable(True)
            self._callback = callback
            self.toggled.connect(self._handle_toggled)

        if title is None:
            # push the margin up
            self.setStyleSheet("QGroupBox{padding-top:0px; margin-top: 0px; }")

    def _handle_toggled(self, checked: bool):
        if self._callback:
            self._callback(checked)

    def addWidget(self, widget):
        self.main_layout.addWidget(widget)

    def clear(self):
        gremlin.util.clear_layout(self.main_layout)


class QHatDirectionSelector(QHatSelectorComboBox):
    pass


class QTypeSelectorWidget(QWidget):
    """implements a type selector widget to select a data type"""

    valueChanged = QtCore.Signal(type)  # fires when the data type changes

    def __init__(
        self,
        allowed_types=None,
        label="Datatype:",
        data_type=None,
        parent=None,
    ):
        super().__init__(parent)

        self._allowed_types = allowed_types if allowed_types is not None else [str, bool, int, float]
        self._data_type = data_type
        self._label = label
        self._widgets = None

        self.main_layout = QtWidgets.QHBoxLayout(self)
        self.main_layout.setContentsMargins(0, 0, 0, 0)

        self._build()

    def _build(self):
        widgets = []
        data = []
        if str in self._allowed_types:
            data.append(("String", str))
        if bool in self._allowed_types:
            data.append(("Bool", bool))
        if int in self._allowed_types:
            data.append(("Integer", int))
        if float in self._allowed_types:
            data.append(("Float", float))

        for label, datatype in data:
            widget = QDataRadioButton(label, data=datatype)
            if self._data_type == datatype:
                widget.setChecked(True)
            widget.clicked.connect(self._type_changed)
            widgets.append(widget)

        gremlin.util.clear_layout(self.main_layout)

        widget, _ = getHContainer(widgets, self._label)
        self.main_layout.addWidget(widget)
        self._widgets = widgets

    @QtCore.Slot()
    def _type_changed(self):
        verbose = gremlin.config.Configuration().verbose_mode_osc
        widget = self.sender()
        value = widget.data
        if verbose:
            syslog.info(f"OSC: data type changed to: {value}")
        self.valueChanged.emit(value)

    def value(self) -> type:
        for widget in self._widgets:
            if widget.isChecked():
                return widget.data

    def setValue(self, datatype: type):
        for widget in self._widgets:
            if widget.data == datatype:
                widget.setChecked(True)

    def allowedTypes(self) -> list:
        return self._allowed_types

    def setAllowedTypes(self, data: list):
        self._allowed_types = data
        self._build()


class QOnOffWidget(QWidget):
    """widget that has a radio button on/off - like a checkbox but spells out the values"""

    valueChanged = QtCore.Signal(bool)  # fires when the value changes

    def __init__(self, value: bool = True, label=None, parent=None):
        super().__init__(parent)

        self._on_widget = QDataRadioButton("On", data=True)
        self._on_widget.setChecked(value)
        self._on_widget.clicked.connect(self._update)
        self._off_widget = QDataRadioButton("Off", data=True)
        self._off_widget.setChecked(not value)
        self._off_widget.clicked.connect(self._update)

        self._value = value

        _widget, layout = getHContainer([self._on_widget, self._off_widget], label=label)
        self.setLayout(layout)

    @QtCore.Slot()
    def _update(self):
        widget = self.sender()
        self.setValue(widget.data)

    def value(self):
        return self._value

    def setValue(self, value: bool, emit=True):
        if value != self._value:
            self._value = value
            with QtCore.QSignalBlocker(self._on_widget):
                self._on_widget.setChecked(value)
            with QtCore.QSignalBlocker(self._off_widget):
                self._off_widget.setChecked(not value)
            if emit:
                self.valueChanged.emit(value)


class QAxisSourceSelector(QWidget):
    """axis input selector - lets the user pick an input device and an axis on that input device (physical or virtual)"""

    valueChanged = QtCore.Signal(object, int)  # fires when a device is selected

    def __init__(
        self,
        label="Device:",
        device_id=None,
        input_id=None,
        exclude_list=None,
        parent=None,
    ):
        """param: exclude_list : list of device ID (strings) to exclude from the drop down"""

        super().__init__(parent)

        widgets = []
        self._device_selector_widget = QDataComboBox()
        self._device_selector_widget.currentIndexChanged.connect(self._device_changed)
        self._axis_selector_widget = QDataComboBox()
        self._axis_selector_widget.currentIndexChanged.connect(self._axis_changed)

        self._refresh_widget = QDataPushButton()
        icon = load_icon("ei.refresh")
        self._refresh_widget.setIcon(icon)
        self._refresh_widget.setMaximumWidth(24)
        self._refresh_widget.setToolTip("Refresh device list")
        self._refresh_widget.clicked.connect(self.refresh)

        if label:
            widgets.append(QtWidgets.QLabel(label))
        widgets.append(self._device_selector_widget)
        widgets.append(QtWidgets.QLabel("Axis:"))
        widgets.append(self._axis_selector_widget)
        widgets.append(self._refresh_widget)

        widget = getHContainer(widgets, widget_only=True)

        self.main_layout = QtWidgets.QVBoxLayout(self)

        self.main_layout.addWidget(widget)
        self._exclude_list = exclude_list or []
        self.refresh()
        if device_id:
            self.setDeviceId(device_id)
        if input_id is not None:
            self.setInputId(input_id)

    def sync(self, device_id, input_id):
        """sync the widget with the given device/input"""
        if not isinstance(device_id, str):
            device_id = str(device_id)

        # sync device
        device = next(
            (device for device in gremlin.joystick_handling.all_joystick_devices() if device.device_id == device_id),
            None,
        )
        if device and device != self._device_selector_widget.currentData():
            # change the device
            index = self._device_selector_widget.findData(device)
            if index != -1:
                self._device_selector_widget.setCurrentIndex(index)
                self._refresh_axes()

        # sync axis
        if input_id is not None:
            index = self._axis_selector_widget.findData(input_id)
            if index != -1:
                self._axis_selector_widget.setCurrentIndex(index)

    @QtCore.Slot()
    def refresh(self):
        """refreshes the device data"""
        self._refresh_devices()
        self._refresh_axes()

    def _refresh_devices(self):
        """refreshes available devices"""

        device = self._device_selector_widget.currentData() if self._device_selector_widget.count() else None
        with QtCore.QSignalBlocker(self._device_selector_widget):
            self._device_selector_widget.clear()
            for device in gremlin.joystick_handling.axis_input_devices():
                if device.device_id in self._exclude_list or device.axis_count == 0:
                    continue  # skip this one
                self._device_selector_widget.addItem(device_profiles.device_label(device), device)

            if device is not None:
                index = self._device_selector_widget.findData(device)
                if index != -1:
                    self._device_selector_widget.setCurrentIndex(index)

    def _refresh_axes(self):
        """refresh available axes on the device"""
        if self._device_selector_widget.count() > 0:
            input_id = self._axis_selector_widget.currentData() if self._axis_selector_widget.count() > 0 else None
            with QtCore.QSignalBlocker(self._axis_selector_widget):
                self._axis_selector_widget.clear()
                device: DeviceSummary
                device = self._device_selector_widget.currentData()
                count = device.axis_count
                self._axis_selector_widget.clear()
                for i in range(count):
                    input_id = device.axis_sequence_to_input_id(i)
                    axis_name = device.get_axis_name(input_id)
                    self._axis_selector_widget.addItem(f"Axis {axis_name}", input_id)

            if input_id is not None:
                index = self._axis_selector_widget.findData(input_id)
                if index != -1:
                    self._axis_selector_widget.setCurrentIndex(index)

    def device(self) -> DeviceSummary:
        """gets the selected device"""
        if self._device_selector_widget.count() > 0:
            return self._device_selector_widget.currentData()
        return None

    def deviceId(self) -> str:
        """gets the selected device ID"""
        if self._device_selector_widget.count() > 0:
            device = self._device_selector_widget.currentData()
            return device.device_id
        return None

    def setDeviceId(self, device_id) -> bool:
        """selects the device with the given ID"""
        if not isinstance(device_id, str):
            # got a guid
            device_id = str(device_id)
        device = next(
            (device for device in gremlin.joystick_handling.all_joystick_devices() if device.device_id == device_id),
            None,
        )
        if device:
            index = self._device_selector_widget.findData(device)
            if index != -1:
                self._device_selector_widget.setCurrentIndex(index)
                return True
        return False

    def inputId(self) -> int:
        if self._axis_selector_widget.count() > 0:
            return self._axis_selector_widget.currentData()
        return None

    def setInputId(self, id: int):
        index = self._axis_selector_widget.findData(id)
        if index != -1:
            self._axis_selector_widget.setCurrentIndex(index)

    def axisName(self) -> str:
        if self._axis_selector_widget.count() > 0:
            return self._axis_selector_widget.currentText()
        return None

    @QtCore.Slot()
    def _device_changed(self):
        self._refresh_axes()
        self.valueChanged.emit(self.device(), self.inputId())

    @QtCore.Slot()
    def _axis_changed(self):
        self.valueChanged.emit(self.device(), self.inputId())


class QRangeWidget(QWidget):
    """range widget - two values, min/max"""

    valueChanged = QtCore.Signal(float, float)  # fires when min or max changed
    minChanged = QtCore.Signal(float)  # fires when min changes only
    maxChanged = QtCore.Signal(float)  # fires when max changes only

    def __init__(
        self,
        min_value: float,
        max_value=0,
        min_range: float = -1.0,
        max_range: float = 1.0,
        label=None,
        parent=None,
    ):
        """
        :param min_value: starting min value
        :param max_value: starting max value
        :param min_range: min range for the value
        :param max_range: max range for the value

        """

        super().__init__(parent)

        self._min_widget = QFloatLineEdit(min_value, min_range=min_range, max_range=max_range)
        self._min_widget.valueChanged.connect(self._min_changed)
        self._max_widget = QFloatLineEdit(max_value, min_range=min_range, max_range=max_range)
        self._min_widget.valueChanged.connect(self._max_changed)

        self._scale_widget, self._scale_layout = getHContainer(
            [
                QtWidgets.QLabel(f"{label + ' ' if label else ''}Min:"),
                self._min_widget,
                QtWidgets.QLabel("Max:"),
                self._max_widget,
            ]
        )

    def setRange(self, min_range: float, max_range: float):
        """updates control ranges"""
        self._min_widget.setRange(min_range, max_range)
        self._max_widget.setRange(min_range, max_range)

    def setMin(self, value: float):
        """sets the min range value"""
        self._min_widget.setValue(value)

    def setMax(self, value: float):
        """sets the max range value"""
        self._max_widget.setValue(value)

    def minValue(self) -> float:
        v1 = self._min_widget.value()
        return v1

    def maxValue(self) -> float:
        v2 = self._max_widget.value()
        return v2

    def value(self) -> tuple:
        v1 = self._min_widget.value()
        v2 = self._max_widget.value()
        return (v1, v2)

    @QtCore.Slot()
    def _min_changed(self):
        v1 = self._min_widget.value()
        v2 = self._max_widget.value()
        self.minChanged.emit(v1)
        self.valueChanged.emit(v1, v2)

    @QtCore.Slot()
    def _max_changed(self):
        v1 = self._min_widget.value()
        v2 = self._max_widget.value()
        self.maxChanged.emit(v2)
        self.valueChanged.emit(v1, v2)


class QExecuteWidget(QWidget):
    pressChanged = QtCore.Signal(bool)  # fires when press changes
    releaseChanged = QtCore.Signal(bool)  # fires when release changes
    valueChanged = QtCore.Signal(bool, bool)  # fires when either press or release changed

    """ widget presenting Execute on press, Execute on release options """

    def __init__(
        self,
        execute_on_press: bool = True,
        execute_on_release: bool = True,
        press_callback=None,
        release_callback=None,
        label=None,
        parent=None,
    ):
        super().__init__(parent)

        self._execute_on_press = execute_on_press
        self._execute_on_release = execute_on_release

        self._press_widget = QDataCheckbox(
            "Execute on press",
            value=execute_on_press,
            callback=self._press_changed,
            tooltip="If checked, commands sends on a press event",
        )

        self._release_widget = QDataCheckbox(
            "Execute on release",
            value=execute_on_release,
            callback=self._release_changed,
            tooltip="If checked, commands sends on a release event",
        )

        self._press_callback = press_callback
        self._release_callback = release_callback

        self.main_layout = QtWidgets.QVBoxLayout(self)
        self.main_layout.setContentsMargins(0, 0, 0, 0)

        widget = getHContainer([self._press_widget, self._release_widget], label=label, widget_only=True)
        self.main_layout.addWidget(widget)

    @QtCore.Slot(bool)
    def _press_changed(self, checked: bool):
        self._execute_on_press = checked
        v1 = checked
        v2 = self.execute_on_release
        if self._press_callback:
            self._press_callback(v1)
        self.pressChanged.emit(v1)
        self.valueChanged.emit(v1, v2)

    @QtCore.Slot(bool)
    def _release_changed(self, checked: bool):
        self._execute_on_release = checked
        v1 = self.execute_on_press
        v2 = checked
        if self._release_callback:
            self._release_callback(v2)
        self.releaseChanged.emit(v2)
        self.valueChanged.emit(v1, v2)

    @property
    def execute_on_press(self) -> bool:
        return self._execute_on_press

    @execute_on_press.setter
    def execute_on_press(self, value: bool):
        if value != self._execute_on_press:
            self._execute_on_press = value
            with QtCore.QSignalBlocker(self._press_widget):
                self._press_widget.setChecked(True)

    @property
    def execute_on_release(self) -> bool:
        return self._execute_on_release

    @execute_on_release.setter
    def execute_on_release(self, value: bool):
        if value != self._execute_on_release:
            self._execute_on_release = value
            with QtCore.QSignalBlocker(self._release_widget):
                self._release_widget.setChecked(True)


# adapted from GitHub example https://github.com/cameel/auto-resizing-text-edit/tree/master
class QAutoResizingTextEdit(QtWidgets.QTextEdit):
    def __init__(self, parent=None):
        super().__init__(parent)

        # This seems to have no effect. I have expected that it will cause self.hasHeightForWidth()
        # to start returning True, but it hasn't - that's why I hardcoded it to True there anyway.
        # I still set it to True in size policy just in case - for consistency.
        size_policy = self.sizePolicy()
        size_policy.setHeightForWidth(True)
        size_policy.setVerticalPolicy(QtWidgets.QSizePolicy.Preferred)
        self.setSizePolicy(size_policy)

        self.textChanged.connect(self.updateGeometry)

    def setMinimumLines(self, num_lines):
        """Sets minimum widget height to a value corresponding to specified number of lines
        in the default font."""

        self.setMinimumSize(self.minimumSize().width(), self.lineCountToWidgetHeight(num_lines))

    def hasHeightForWidth(self):
        return True

    def heightForWidth(self, width):
        margins = self.contentsMargins()

        if width >= margins.left() + margins.right():
            document_width = width - margins.left() - margins.right()
        else:
            # If specified width can't even fit the margin, there's no space left for the document
            document_width = 0
        document = self.document().clone()
        document.setTextWidth(document_width)

        return margins.top() + document.size().height() + margins.bottom()

    def sizeHint(self):
        original_hint = super().sizeHint()
        return QSize(original_hint.width(), self.heightForWidth(original_hint.width()))

    def lineCountToWidgetHeight(self, num_lines):
        """Returns the number of pixels corresponding to the height of specified number of lines
        in the default font."""

        assert num_lines >= 0

        widget_margins = self.contentsMargins()
        document_margin = self.document().documentMargin()
        font_metrics = QtGui.QFontMetrics(self.document().defaultFont())

        return widget_margins.top() + document_margin + max(num_lines, 1) * font_metrics.height() + self.document().documentMargin() + widget_margins.bottom()


class QFrameBox(QWidget):
    """widget for information text"""

    def __init__(self, text=None, css: str | None = None, wrap=False, parent=None):
        super().__init__(parent=parent)
        self._label_widget = QtWidgets.QLabel(text)
        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(4, 4, 4, 4)
        layout.addWidget(self._label_widget)
        layout.addStretch()

        if not css:
            border_color = Color().borderColor()
            background_color = Color().frameColor()
            css = f"""
            QWidget {{
                border: 2px solid {border_color};
                border-radius: 0px;
                background-color: {background_color};
                margin: 4px;
                padding: 4px;
            }}
            .QLabel {{ border: none; background-color: transparent; }}
            """

        self.setStyleSheet(css)

    def setText(self, text):
        if not Shiboken.isValid(self):
            return
        self._label_widget.setHtml(text)


class QInfoBox(QtWidgets.QFrame):
    """widget for information text"""

    def __init__(self, text=None, wrap=False, hide_key=None, parent=None):
        super().__init__(parent=parent)

        self.main_layout = QtWidgets.QVBoxLayout(self)
        self._label_widget = QAutoResizingTextEdit()
        self._label_widget.setReadOnly(True)
        self._hide_key = hide_key
        css = Color().cssInfoBox()
        if hide_key:
            config = gremlin.config.Configuration()
            hidden = config.visualHidden(hide_key)
            if hidden:
                return

            widget = QDataCheckbox("Do not show again", callback=self._handle_hide_visual)
            wcss = "font-weight:bold;"
            widget.setStyleSheet(wcss)
            self.main_layout.addWidget(getHContainer(widget, widget_only=True))
            self._hide_key = hide_key

        self.main_layout.addWidget(self._label_widget)
        self.setStyleSheet(css)

        if text:
            self.setText(text)

    def _handle_hide_visual(self, checked: bool):
        config = gremlin.config.Configuration()
        config.setVisualHidden(self._hide_key, True)
        self.setStyleSheet("")
        gremlin.util.clear_layout(self.main_layout)
        self._label_widget = None

    def setText(self, text):
        if not Shiboken.isValid(self):
            return
        if self._label_widget:
            self._label_widget.setHtml(text)


class GridClickWidget(QWidget):
    """implements a widget that reponds to a mouse click"""

    pressPos = None
    clicked = QtCore.Signal()

    def __init__(self, vjoy_id, input_type, vjoy_input_id, parent=None):
        super().__init__(parent=parent)
        self.vjoy_id = vjoy_id
        self.input_type = input_type
        self.vjoy_input_id = vjoy_input_id

    def mousePressEvent(self, event):
        if event.button() == QtCore.Qt.LeftButton:
            self.pressPos = event.pos()
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event):
        # ensure that the left button was pressed *and* released within the
        # geometry of the widget; if so, emit the signal;
        if self.pressPos is not None and event.button() == QtCore.Qt.LeftButton:
            pos = event.pos()
            rect = self.rect()
            if rect.contains(pos):
                self.clicked.emit()
        self.pressPos = None
        super().mouseReleaseEvent(event)


class QButtonGrid(QWidget):
    """button grid - displays joystick button grid and state"""

    def __init__(self, device, parent=None):
        """init"""

        super().__init__(parent)
        self._state = {}  # map of button number to state [id:int] = bool
        self._device: DeviceSummary = device
        self._device_guid = device.device_guid
        self._device_id = device.device_id
        self._button_count = device.button_count
        self.main_layout = QtWidgets.QVBoxLayout(self)
        self._create_input_grid()

    def from_device(self):
        """sets the state from the current device"""
        if not self._device:
            return
        self._state.clear()
        for id in range(1, self.button_count + 1):
            state = gremlin.joystick_handling.get_button(self._device_guid, id)
            self._state[id] = state
        self._populate_grid()

    def from_profile(self, profile):
        """reads the data from the current profile"""
        if not self._device:
            return
        self._state.clear()
        for id in range(1, self._button_count + 1):
            state = profile.getStartButtonState(self._device_id, id)
            if state is None:
                state = False  # default
            self._state[id] = state
        self._populate_grid()

    def all_on(self):
        for id in range(1, self._button_count + 1):
            self._state[id] = True
        self._populate_grid()

    def all_off(self):
        for id in range(1, self._button_count + 1):
            self._state[id] = False
        self._populate_grid()

    def to_profile(self, profile):
        """saves widget data to a profile"""
        for id, state in self._state.items():
            profile.setStartButtonState(self._device_id, id, state)

    def _populate_grid(self):
        gremlin.util.InvokeUiMethod(self._populate_grid_ui)

    def _populate_grid_ui(self):
        """updates the usage grid based on current VJOY mappings"""

        self._grid_widgets = {}

        for cb in self.button_group.buttons():
            id = self.button_group.id(cb)
            self._grid_widgets[id] = cb
            with QtCore.QSignalBlocker(cb):
                if id in self._state:
                    value = self._state[id]
                else:
                    value = False  # dafault
                    self._state[id] = False
                cb.setChecked(value)

    def _create_input_grid(self):
        """create a grid of buttons for easy selection"""

        gremlin.util.clear_layout(self.main_layout)

        self.button_grid_widget = QWidget()

        # link all radio buttons
        self.button_group = QtWidgets.QButtonGroup()
        self.button_group.buttonClicked.connect(self._select_changed)
        self.button_group.setExclusive(False)  # allow multiple selections
        self.icon_map = {}

        self.active_id = -1

        grid = QtWidgets.QGridLayout(self.button_grid_widget)
        grid.setSpacing(2)
        self.remap_type_layout = grid

        max_col = 16
        col = 0
        row = 0

        for id in range(1, self._button_count + 1):
            # container for the vertical box
            v_cont = QWidget()
            # v_cont.setFixedWidth(32)
            v_box = QtWidgets.QVBoxLayout(v_cont)
            v_box.setContentsMargins(0, 0, 0, 5)
            v_box.setAlignment(QtCore.Qt.AlignCenter)

            # line 1
            h_cont = QWidget()
            h_cont.setFixedWidth(36)
            h_box = QtWidgets.QHBoxLayout(h_cont)
            h_box.setContentsMargins(0, 0, 0, 0)
            h_box.setAlignment(QtCore.Qt.AlignCenter)
            cb = QDataRadioButton()

            self.button_group.addButton(cb)
            self.button_group.setId(cb, id)
            cb.data = id  # data has the button id

            name = str(id)
            h_box.addWidget(cb)
            v_box.addWidget(h_cont)

            # line 2
            line2_cont = GridClickWidget(self._device_guid, InputType.JoystickButton, id)
            line2_cont.setFixedWidth(36)
            h_box = QtWidgets.QHBoxLayout(line2_cont)
            h_box.setContentsMargins(0, 0, 0, 0)
            h_box.setSpacing(0)

            icon_lbl = QtWidgets.QLabel()

            lbl = QtWidgets.QLabel(name)
            lbl.setAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)

            self.icon_map[id] = icon_lbl

            h_box.addWidget(icon_lbl)
            h_box.addWidget(lbl)
            v_box.addWidget(line2_cont)

            # line2_cont.clicked.connect(self._grid_button_clicked)

            grid.addWidget(v_cont, row, col)
            col += 1
            if col == max_col:
                row += 1
                col = 0

        self.main_layout.addWidget(self.button_grid_widget)

    def _select_changed(self, rb):
        # called when a button is toggled
        button_id = self.button_group.checkedId()
        if button_id not in self._state:
            self._state[button_id] = False
        self._state[button_id] = not self._state[button_id]

    # @QtCore.Slot()
    # def _grid_button_clicked(self):
    #     sender = self.sender()
    #     pass


class QModeSelector(QWidget):
    """Allows selecting the mode in which Gremlin starts."""

    modeChanged = QtCore.Signal(str)  # profile selected (mode:str)

    def __init__(self, profile=None, title=None, parent=None):
        import gremlin.shared_state

        super().__init__(parent)
        self.main_layout = QtWidgets.QHBoxLayout(self)
        self.dropdown = QDataComboBox()
        if not profile:
            profile = gremlin.shared_state.current_profile

        for mode in profile.mode_list():
            self.dropdown.addItem(mode, mode)
        self.dropdown.setWidthToContent()
        self.dropdown.currentIndexChanged.connect(self._update_cb)

        if title:
            widget, _ = getHContainer(self.dropdown, title)
            self.main_layout.addWidget(widget)
        else:
            self.main_layout.addWidget(self.dropdown)
        self.main_layout.addStretch()

    def _update_cb(self, index):
        """Handles changes in the mode selection drop down.

        :param index the index of the entry selected
        """
        mode = self.dropdown.currentData()
        self.modeChanged.emit(mode)

    def setMode(self, mode):
        index = self.dropdown.findData(mode)
        if index != -1:
            with QtCore.QSignalBlocker(self.dropdown):
                self.dropdown.setCurrentIndex(index)
        else:
            syslog.error(f"MODE SELECTOR: invalid mode: [{mode}]")

    def setCurrentIndex(self, index):
        try:
            with QtCore.QSignalBlocker(self.dropdown):
                self.dropdown.setCurrentIndex(index)
        except Exception:
            syslog.error(f"MODE SELECTOR: invalid index: [{index}]")


class QInputDialog(QRememberDialog):
    """grabs user input, adds enter key accept - we use our own here to avoid focus issues and have control over the enter key to accept on enter"""

    def __init__(self, title="Input Dialog", label=None, text=None, parent=None, *, key=None):
        super().__init__(key or self.__class__.__name__, parent=parent)

        self.main_layout = QtWidgets.QVBoxLayout(self)
        self.setWindowTitle(title)

        if label:
            self.main_layout.addWidget(QtWidgets.QLabel(label))

        # edit box
        self._widget = QDataLineEdit(text)
        self._widget.enterPressed.connect(self._accept)
        self._widget.escPressed.connect(self._cancel)
        self.main_layout.addWidget(self._widget)

        self.cancel_widget = Buttons.getCancelWidget(callback=self._cancel)
        self.ok_widget = Buttons.getOkWidget(callback=self._accept)
        widget = getHContainer([self.ok_widget, self.cancel_widget], widget_only=True, auto_size=True)
        self.main_layout.addWidget(widget, alignment=QtCore.Qt.AlignmentFlag.AlignHCenter)

    def text(self) -> str:
        return self._widget.text()

    def setText(self, text: str):
        self._widget.setText(text)

    def _cancel(self):
        self.close()

    def _accept(self):
        self.accept()
        self.close()


class QWarningWidget(QWidget):
    """warning widget"""

    def __init__(
        self,
        text=None,
        split: bool = False,
        tooltip: str | None = None,
        icon: QIcon = None,
        autohide: bool = False,
        parent=None,
    ):
        super().__init__(parent)

        self._label_widget = QtWidgets.QLabel(text if split else None)
        main_layout = QtWidgets.QVBoxLayout(self)
        self.setContentsMargins(0, 0, 0, 0)
        main_layout.setContentsMargins(0, 0, 0, 0)

        if icon is None:
            icon = Icons.warningIcon()
        self._icon_widget = QIconLabel(icon_path=icon, text=text if not split else None)
        left_panel, _ = getVContainer(self._icon_widget)
        right_panel, _ = getVContainer(self._label_widget)

        self._split = split
        widget, _ = getHContainer([left_panel, right_panel], alignment=QtCore.Qt.AlignmentFlag.AlignTop)
        main_layout.addWidget(widget)
        self._text = text
        if tooltip:
            self.setToolTip(tooltip)
        self._auto_hide = autohide
        if autohide:
            self.setVisible(False)

    def _update_ui(self):
        if self._auto_hide:
            # only manage visiblity if flag is set
            visible = bool(self._label_widget.text()) if self._split else bool(self._icon_widget.text())
            self.setVisible(visible)

    def text(self) -> str:
        return self._text

    def setText(self, text: str):
        """sets the text of the widget"""
        gremlin.util.InvokeUiMethod(self._set_text_ui, text)

    def _set_text_ui(self, text: str):
        if self._split:
            self._label_widget.setText(text)
        else:
            self._icon_widget.setText(text)
        self._text = text
        self._update_ui()

    def hasText(self) -> bool:
        return bool(self._text)


class QJoystickInputWidget(QWidget):
    """widget to display joystick axis, button and hat counts"""

    def __init__(self, device_guid, parent=None):
        super().__init__(parent=parent)

        self.main_layout = QtWidgets.QVBoxLayout(self)
        self.device_guid = device_guid
        self.setSizePolicy(QtWidgets.QSizePolicy.Minimum, QtWidgets.QSizePolicy.Expanding)
        self._widget = None
        self._update_ui()

    def _update_ui(
        self,
        filtered_axis: int | None = None,
        filtered_button: int | None = None,
        filtered_hat: int | None = None,
        visible_count: int | None = None,
    ):
        if not Shiboken.isValid(self):
            return
        widgets = []
        fcolor = Color().blueColor()
        if self._widget:
            self.main_layout.removeWidget(self._widget)
            gremlin.util.delete_widget(self._widget)

        widget = None
        device = gremlin.joystick_handling.getDevice(self.device_guid)

        has_inputs = (filtered_axis or 0) + (filtered_button or 0) + (filtered_hat or 0)
        if not has_inputs:
            warning_color = Color().blueColor()
            widget = QIconLabel(
                "ph.shield-warning-fill",
                use_qta=True,
                icon_color=QtGui.QColor(warning_color),
                text="All inputs filtered.",
                use_wrap=False,
            )

            self._widget = widget
            self.main_layout.addWidget(widget)

            return

        if device:
            if device.axis_count:
                if filtered_axis is not None and filtered_axis > 0 and filtered_axis != device.axis_count:
                    icon = Icons.axisIcon(fcolor)
                    tooltip = f"Showing {filtered_axis} out of {device.axis_count} axis inputs"
                    widget = QIconLabel(
                        icon,
                        f"<span style='color: {fcolor}; font-weight: bold;'>{filtered_axis}</span>/{device.axis_count}",
                        tooltip=tooltip,
                    )
                else:
                    icon = Icons.axisIcon()
                    tooltip = f"Showing {device.axis_count} axis inputs"
                    widget = QIconLabel(icon, f"{device.axis_count}", tooltip=tooltip)
                widgets.append(widget)

            button_count = len(device.get_mappable_button_ids())
            if button_count:
                if filtered_button is not None and filtered_button != button_count:
                    icon = Icons.buttonIcon(fcolor)
                    tooltip = f"Showing {filtered_button} out of {button_count} button inputs"
                    widget = QIconLabel(
                        icon,
                        f"<span style='color: {fcolor}; font-weight: bold;'>{filtered_button}</span>/{button_count}",
                        tooltip=tooltip,
                    )
                else:
                    icon = Icons.buttonIcon()
                    tooltip = f"Showing {button_count} button inputs"
                    widget = QIconLabel(icon, f"{button_count}", tooltip=tooltip)
                widgets.append(widget)

            if device.hat_count:
                if filtered_hat is not None and filtered_hat > 0 and filtered_hat != device.hat_count:
                    icon = Icons.hatIcon(fcolor)
                    tooltip = f"Showing {filtered_hat} out of {device.hat_count} hat inputs"
                    widget = QIconLabel(
                        icon,
                        f"<span style='color: {fcolor}; font-weight: bold;'>{filtered_hat}</span>/{device.hat_count}",
                        tooltip=tooltip,
                    )
                else:
                    icon = Icons.hatIcon()
                    tooltip = f"Showing {device.hat_count} hat inputs"
                    widget = QIconLabel(icon, f"{device.hat_count}", tooltip=tooltip)
                widgets.append(widget)

            if visible_count:
                total_count = device.axis_count + button_count + device.hat_count
                tooltip = f"Showing {visible_count} out of {total_count} inputs"
                widget = QtWidgets.QLabel(f"(<span style='color: {fcolor}; font-weight: bold;'>{visible_count}</span>/{total_count})")
                widget.setToolTip(tooltip)
                widgets.append(widget)

            if widgets:
                widget = getHContainer(widgets, widget_only=True)

        if not widget:
            widget = QtWidgets.QLabel(f"Device not found: {gremlin.util.normalize_guid(self.device_guid)}")

        self._widget = widget
        self.main_layout.addWidget(widget)

    def setStats(self, stats):
        """sets the stats from a JoystickInputStats object"""
        f_axis = stats.visible_axis_count
        f_button = stats.visible_button_count
        f_hat = stats.visible_hat_count
        device = None
        if f_axis < 0:
            device = gremlin.joystick_handling.getDevice(stats.device_guid)
            syslog.warning(f"STATS: used axis count is reporting negative [{f_axis}] for device [{device.name}]")
            f_axis = 0
        if f_button < 0:
            if not device:
                device = gremlin.joystick_handling.getDevice(stats.device_guid)
            syslog.warning(f"STATS: used axis count is reporting negative [{f_button}] for device [{device.name}]")
            f_button = 0
        if f_hat < 0:
            if not device:
                device = gremlin.joystick_handling.getDevice(stats.device_guid)
            syslog.warning(f"STATS: used axis count is reporting negative [{f_hat}] for device [{device.name}]")
            f_hat = 0

        f_visible = f_axis + f_button + f_hat
        # run update on UI thread
        gremlin.util.InvokeUiMethod(self._update_ui, f_axis, f_button, f_hat, f_visible)


class QInputLockWidget(QWidget):
    """displays the global lock/unlock buttons"""

    filterChanged = QtCore.Signal(bool)  # fires when the filter is toggled
    mappedChanged = QtCore.Signal(bool)  # fires when the mapped filter is toggled

    def __init__(self, data=None, filter: bool = False, filter_enabled=False, parent=None):
        super().__init__(parent)

        self.data = data  # holds anything
        main_layout = QtWidgets.QVBoxLayout(self)
        self._filter = filter

        size = 16

        lock_widget = QIconPushButton(
            icon=Icons.lockIcon(),
            tooltip="Lock all inputs",
            callback=self._handle_lock,
            icon_size=size,
        )

        unlock_widget = QIconPushButton(
            icon=Icons.unlockIcon(),
            tooltip="Unlock all inputs",
            callback=self._handle_unlock,
            icon_size=size,
        )

        widgets = [lock_widget, unlock_widget]

        if filter_enabled:
            icon = Icons.filterIcon() if filter else Icons.noFilterIcon()
            self._filter_widget = QIconPushButton(
                icon=icon,
                tooltip=self._get_filter_tooltip(filter),
                callback=self._handle_used,
                callbackEx=self._handle_context,
            )

            widgets.insert(0, self._filter_widget)

        else:
            self._filter_widget = None

        widget, _ = getHContainer(widgets, left_stretch=True)
        main_layout.addWidget(widget)

    @property
    def filter(self) -> bool:
        return self._filter

    @filter.setter
    def filter(self, value: bool):
        if value != self._filter and self._filter_widget:
            self._filter = value
            self._filter_widget.setIcon(Icons.filterIcon() if value else Icons.noFilterIcon())
            self._filter_widget.setToolTip(self._get_filter_tooltip(value))
            self.filterChanged.emit(value)

    def _get_filter_tooltip(self, value: bool) -> str:
        return "Input Filter Options"

    def _handle_used(self, widget):
        # toggle filter
        self.filterChanged.emit(self.filter)
        # self.filter = not self.filter

    def _handle_context(self, widget, is_control: bool, is_shift: bool, is_alt: bool, is_right: bool):
        """right click of filter button"""
        if is_right:
            el = gremlin.event_handler.EventListener()
            el.jump_to_mapped_input.emit()  # request jump to first mapped input

    def _handle_lock(self, widget):

        el = gremlin.event_handler.EventListener()
        el.lock_inputs.emit(self.data)

    def _handle_unlock(self, widget):

        el = gremlin.event_handler.EventListener()
        el.unlock_inputs.emit(self.data)


class QHeaderLabel(QWidget):
    """header label widget"""

    def __init__(self, label=None, icon=None, icon_size=24, size=3, data=None, parent=None):
        super().__init__(parent)
        self.main_layout = QtWidgets.QVBoxLayout(self)
        self.main_layout.addWidget(QHorizontalLine(size))
        if icon:
            self.main_layout.addWidget(QIconLabel(icon, label, icon_size=icon_size or 24))
        else:
            self.main_layout.addWidget(QtWidgets.QLabel(label))
        self.data = data


class QCollapsible(QFrame):
    """A collapsible widget to hide and unhide child widgets.

    A signal is emitted when the widget is expanded (True) or collapsed (False).

    Based on https://stackoverflow.com/a/68141638 and borrowed from SuperQT

    """

    toggled = QtCore.Signal(bool)
    contentHeightChanged = QtCore.Signal(int)  # size to change to

    def __init__(
        self,
        title: str = "",  # title bar label
        titlebar_widget: QWidget | None = None,  # title bar widget if any
        titlecontent_widget: QWidget | None = None,  # title content widget if any
        content_widget: QWidget | None = None,  # content widget if any
        collapsed=False,  # initial state
        parent: QWidget | None = None,
        expandedIcon: QIcon | str | None = "\u25bc",
        collapsedIcon: QIcon | str | None = "\u25b2",
        header_class: str = "collapsible_title",
    ):
        super().__init__(parent)
        self._locked = False
        self._is_animating = False

        # main widget - this widget has two parts - a header title part and a collapsible content part.
        # the header has two rows - a top header bar holding the toggle switch and header components, and a bottom row for additional content if needed.
        layout = QVBoxLayout(self)
        layout.setAlignment(Qt.AlignmentFlag.AlignTop)

        self._toggle_widget = QPushButton()
        self._toggle_widget.setProperty("collapsibleToggle", True)
        self._toggle_widget.setCheckable(True)
        # self._toggle_widget.setMaximumHeight(32)

        self.setCollapsedIcon(icon=collapsedIcon)
        self.setExpandedIcon(icon=expandedIcon)
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Maximum)

        self._toggle_widget.setStyleSheet("text-align: left; border: none; outline: none;")
        self._toggle_widget.toggled.connect(self._toggle)

        # title section
        self._title_widget = QWidget()  # placeholder for title widget if needed
        self._title_widget.setProperty("cssClass", header_class)
        self._title_layout = QVBoxLayout(self._title_widget)

        # holds the collapse button
        title_button_widget = getVContainer(self._toggle_widget, widget_only=True)

        # holds the bar next to the collapse button
        self._top_bar_widget = AutohideContainer(name="top_bar_widget")
        self._top_bar_widget.setContentsMargins(0, 0, 0, 0)

        # row 1 of the title widget has the button and the optional main content
        self._title_label = QLabel(title, parent=self._title_widget)
        self._title_label.setTextFormat(Qt.TextFormat.PlainText)
        self.setTitle(title)
        widgets = [title_button_widget, self._title_label, "||", self._top_bar_widget]
        self._row_1_widget = getHContainer(widgets, widget_only=True)

        height = 40  # row 1 height
        self._top_bar_widget.setFixedHeight(height)
        title_button_widget.setFixedHeight(height)

        # row 2 of the title widget - optional content
        self._row_2_widget = AutohideContainer(name="row_2_widget")

        self._title_layout.addWidget(self._row_1_widget)
        self._title_layout.addWidget(self._row_2_widget)

        if titlebar_widget:
            self._top_bar_widget.setWidget(titlebar_widget)

        if titlecontent_widget:
            self._row_2_widget.setWidget(titlecontent_widget)

        layout.addWidget(self._title_widget)

        # content section
        self.content_widget, self.content_layout = getVContainer()
        layout.addWidget(self.content_widget)
        self._content = content_widget  # content for the collapsible section

        self._content_height = 0  # height of the content

        # Create animators
        self._animation = QPropertyAnimation(self, b"contentHeight")
        # self._animation.setPropertyName(b"maximumHeight")
        self._animation.setStartValue(0)
        self._animation.finished.connect(self._on_animation_done)
        self._animation.setTargetObject(self)
        self.setDuration(300)
        self.setEasingCurve(QEasingCurve.Type.InOutCubic)

        if collapsed:
            self.collapse(False)
        else:
            self.expand(False)

    def _cleanup_ui(self):
        """Cleans up the UI by clearing the layout."""
        gremlin.util.clear_widget_references(self)
        # el = gremlin.event_handler.EventListener()
        # el.config_changed.disconnect(self._update_title_height)

    def setTitleBarWidget(self, widget: QWidget) -> None:
        """Set the title bar widget."""
        self._top_bar_widget.setWidget(widget)

    def setTitleContentWidget(self, widget: QWidget) -> None:
        """Set the title content widget."""
        self._row_2_widget.setWidget(widget)

    def _update_title_height(self):
        """Update the height of the title container based on the title widget."""
        config = gremlin.config.Configuration()
        if not config.show_container_id:
            if self._title_widget:
                height = self._title_widget.sizeHint().height()
            else:
                height = 32
            self._row_1_widget.setMaximumHeight(height + 8)
        else:
            # clear max height limit
            self._row_1_widget.setMaximumHeight(16777215)

    def _getContentHeight(self) -> int:
        return self._content_height

    def _setContentHeight(self, value: int):
        """called when content height should change"""
        self.contentHeightChanged.emit(value)
        self._content_height = value
        if self._content:
            self._content.setMaximumHeight(value)
        self.contentHeightChanged.emit(value)

    # custom property target for the animation
    contentHeight = QtCore.Property(int, _getContentHeight, _setContentHeight)

    def toggleButton(self) -> QPushButton:
        """Return the toggle button."""
        return self._toggle_widget

    def setTitle(self, title: str) -> None:
        """Update the header label next to the collapse button."""
        self._title_label.setText(title)
        self._title_label.setVisible(bool(title))
        self._toggle_widget.setAccessibleName(f"Toggle {title}" if title else "Toggle section")

    def title(self) -> str:
        """Return the header label."""
        return self._title_label.text()

    def setText(self, text: str) -> None:
        """Set the text of the toggle button."""
        self._toggle_widget.setText(text)

    def text(self) -> str:
        """Return the text of the toggle button."""
        return self._toggle_widget.text()

    def getTitleWidget(self):
        """Return the title widget."""
        return self._top_bar_widget.widget()

    def setContentWidget(self, content: QWidget, own=True) -> None:
        """Replace central widget (the widget that gets expanded/collapsed)."""
        if self._content:
            widget = self._content
            gremlin.util.delete_widget(widget)

        self._content = content

        if own:
            self.content_layout.addWidget(self._content)

    def content(self) -> QWidget:
        """Return the current content widget."""
        return self._content

    def _convert_string_to_icon(self, symbol: str) -> QIcon:
        """Create a QIcon from a string."""
        size = self._toggle_widget.font().pointSize()
        pixmap = QPixmap(size, size)
        pixmap.fill(Qt.GlobalColor().transparent)
        painter = QPainter(pixmap)
        color = self._toggle_widget.palette().color(QPalette.ColorRole.WindowText)
        painter.setPen(color)
        painter.drawText(QRect(0, 0, size, size), Qt.AlignmentFlag.AlignCenter, symbol)
        painter.end()
        return QIcon(pixmap)

    def expandedIcon(self) -> QIcon:
        """Returns the icon used when the widget is expanded."""
        return self._expanded_icon

    def setExpandedIcon(self, icon: QIcon | str | None = None) -> None:
        """Set the icon on the toggle button when the widget is expanded."""
        if icon and isinstance(icon, QIcon):
            self._expanded_icon = icon
        elif icon and isinstance(icon, str):
            self._expanded_icon = self._convert_string_to_icon(icon)

        if self.isExpanded():
            self._toggle_widget.setIcon(self._expanded_icon)

    def collapsedIcon(self) -> QIcon:
        """Returns the icon used when the widget is collapsed."""
        return self._collapsed_icon

    def setCollapsedIcon(self, icon: QIcon | str | None = None) -> None:
        """Set the icon on the toggle button when the widget is collapsed."""
        if icon and isinstance(icon, QIcon):
            self._collapsed_icon = icon
        elif icon and isinstance(icon, str):
            self._collapsed_icon = self._convert_string_to_icon(icon)

        if not self.isExpanded():
            self._toggle_widget.setIcon(self._collapsed_icon)

    def setDuration(self, msecs: int) -> None:
        """Set duration of the collapse/expand animation."""
        self._animation.setDuration(msecs)

    def setEasingCurve(self, easing: QEasingCurve | QEasingCurve.Type) -> None:
        """Set the easing curve for the collapse/expand animation."""
        self._animation.setEasingCurve(easing)

    def addWidget(self, widget: QWidget) -> None:
        """Add a widget to the central content widget's layout."""
        widget.installEventFilter(self)
        self._content.layout().addWidget(widget)

    def removeWidget(self, widget: QWidget) -> None:
        """Remove widget from the central content widget's layout."""
        self._content.layout().removeWidget(widget)
        widget.removeEventFilter(self)

    def expand(self, animate: bool = True) -> None:
        """Expand (show) the collapsible section."""
        self._expand_collapse(QPropertyAnimation.Direction.Forward, animate)

    def collapse(self, animate: bool = True) -> None:
        """Collapse (hide) the collapsible section."""
        self._expand_collapse(QPropertyAnimation.Direction.Backward, animate)

    def isExpanded(self) -> bool:
        """Return whether the collapsible section is visible (expanded)"""
        return self._toggle_widget.isChecked()

    def isCollapsed(self) -> bool:
        """true if the collapsible section is collapsed (not visible)"""
        return not self._toggle_widget.isChecked()

    def setLocked(self, locked: bool = True) -> None:
        """Set whether collapse/expand is disabled."""
        if not Shiboken.isValid(self):
            return
        self._locked = locked
        self._toggle_widget.setCheckable(not locked)

    def locked(self) -> bool:
        """Return True if collapse/expand is disabled."""
        return self._locked

    def _expand_collapse(
        self,
        direction: QPropertyAnimation.Direction,
        animate: bool = True,
        emit: bool = True,
    ) -> None:
        """Set values for the widget based on whether it is expanding or collapsing.

        An emit flag is included so that the toggle signal is only called once (it
        was being emitted a few times via eventFilter when the widget was expanding
        previously).
        """
        if self._locked:
            return

        if not Shiboken.isValid(self):
            return

        forward = direction == QPropertyAnimation.Direction.Forward
        icon = self._expanded_icon if forward else self._collapsed_icon
        self._toggle_widget.setIcon(icon)
        self._toggle_widget.setChecked(forward)

        if self._content:
            _content_height = self._content.sizeHint().height() + 10
            if animate:
                self._animation.setDirection(direction)
                self._animation.setEndValue(_content_height)
                self._is_animating = True
                self._animation.start()
            else:
                self._content_height = _content_height
                if self._content:
                    self._content.setMaximumHeight(_content_height if forward else 0)
                self.contentHeightChanged.emit(_content_height)
        if emit:
            self.toggled.emit(direction == QPropertyAnimation.Direction.Forward)

    def _toggle(self) -> None:
        self.expand() if self.isExpanded() else self.collapse()

    def eventFilter(self, a0: QObject, a1: QEvent) -> bool:
        """If a child widget resizes, we need to update our expanded height."""
        if a1.type() == QEvent.Type.Resize and self.isExpanded() and not self._is_animating:
            self._expand_collapse(QPropertyAnimation.Direction.Forward, animate=False, emit=False)
        return False

    def _on_animation_done(self) -> None:
        self._is_animating = False


class QSyncModeWidget(QWidget):
    """control used to set the synchronize mode for some actions"""

    changed = QtCore.Signal(gremlin.types.SyncMode)  # called when a mode changes
    valueChanged = QtCore.Signal(object)  # called when the value is changed

    def __init__(
        self,
        mode=gremlin.types.SyncMode.Default,
        label=None,
        callback=None,
        input_type=None,
        default_value=None,
        sync_modes=None,
        parent=None,
    ):
        super().__init__(parent=parent)
        self._callback = callback  # change callback
        self._mode = mode
        self._default_value = default_value
        self._input_type = input_type
        self._value = None

        main_layout = QtWidgets.QVBoxLayout(self)

        modes = sync_modes if sync_modes else [mode for mode in gremlin.types.SyncMode]
        items = [(data.name, data) for data in modes]

        self._selector_widget = QDataComboBox(
            value=mode,
            source=items,
            auto_adjust=True,
            callback=self._handle_mode_changed,
        )

        widgets = [self._selector_widget]
        default_widgets = []

        # default value
        if input_type is not None:
            # show default values
            if input_type == InputType.JoystickAxis:
                if default_value is None:
                    default_value = 0.0
                self._default_widget = QFloatLineEdit()
                if default_value is not None:
                    self._default_widget.setValue(default_value)
                self._value = default_value
                self._default_widget.valueChanged.connect(self._axis_value_changed)

                default_widgets.append(self._default_widget)

            else:
                # button
                self.rb_start_released = QtWidgets.QRadioButton("Released")
                self.rb_start_pressed = QtWidgets.QRadioButton("Pressed")
                self.rb_start_ignored = QtWidgets.QRadioButton("Ignore")
                default_widgets.append(self.rb_start_pressed)
                default_widgets.append(self.rb_start_released)
                default_widgets.append(self.rb_start_ignored)
                if default_value is None:
                    self._value = None
                    self.rb_start_ignored.setChecked(True)
                elif default_value:
                    self._value = True
                    self.rb_start_pressed.setChecked(True)
                else:
                    self._value = False
                    self.rb_start_released.setChecked(True)
                self.rb_start_pressed.clicked.connect(self._pressed_changed)
                self.rb_start_released.clicked.connect(self._released_changed)
                self.rb_start_ignored.clicked.connect(self._ignore_changed)

        if default_widgets:
            self._default_container_widget, _ = getHContainer(default_widgets)
            widgets.append(self._default_container_widget)
        else:
            self._default_container_widget = None
        self._description_widget = QtWidgets.QLabel()

        widgets.append(self._description_widget)

        widget, _ = getHContainer(widgets, label if label else "Start Sync Mode:")

        main_layout.addWidget(widget)

        self._selector_widget.currentIndexChanged.connect(self._mode_changed)
        self._selector_widget.autoSize()

        self._mode_changed(emit=False)
        main_layout.setContentsMargins(0, 0, 0, 0)

    def _pressed_changed(self):
        self._value = True
        self.valueChanged.emit(self._value)

    def _released_changed(self):
        self._value = False
        self.valueChanged.emit(self._value)

    def _ignore_changed(self):
        self._value = None
        self.valueChanged.emit(self._value)

    def _axis_value_changed(self):
        """called when the value is changed (axis)"""
        self._value = self._default_widget.value()
        self.valueChanged.emit(self._value)

    @property
    def value(self) -> float | bool:
        """gets the selected start value"""
        return self._value

    def setValue(self, value: float | bool | None):
        """Set the default value without changing the selected sync mode."""
        gremlin.util.InvokeUiMethod(self._set_value_ui, value)

    def _set_value_ui(self, value: float | bool | None):
        if self._input_type == InputType.JoystickAxis:
            self._default_widget.setValue(value)
        elif self._input_type is not None:
            if value is None:
                radio, callback = self.rb_start_ignored, self._ignore_changed
            elif value:
                radio, callback = self.rb_start_pressed, self._pressed_changed
            else:
                radio, callback = self.rb_start_released, self._released_changed
            radio.setChecked(True)
            callback()

    @QtCore.Slot(object)
    def _handle_mode_changed(self, value):
        self._mode_changed()

    def _mode_changed(self, emit=True):
        """called when mode changes"""
        self._mode = self._selector_widget.currentData()
        description = gremlin.types.SyncMode.to_description(self._mode)
        self._description_widget.setText(f"({description})")
        if self._default_container_widget:
            visible = self._mode in (SyncMode.Default, SyncMode.LastOrDefault)
            self._default_container_widget.setVisible(visible)
        if emit:
            if self._callback:
                self._callback(self._mode)
            self.changed.emit(self._mode)

    @property
    def mode(self) -> SyncMode:
        return self._mode

    def setMode(self, value: SyncMode):
        gremlin.util.InvokeUiMethod(self._set_mode_ui, value)  # ensure on UI thread

    def _set_mode_ui(self, value: SyncMode):
        index = self._selector_widget.findData(value)
        if index != -1:
            with QtCore.QSignalBlocker(self._selector_widget):
                self._selector_widget.setCurrentIndex(index)


class QCurveWidget(QWidget):
    """curve button / clear / set"""

    curveChanged = QtCore.Signal(object)  # fires when the curve data changes (curve_data)

    def __init__(self, parent=None):
        super().__init__(parent=parent)
        import gremlin.curve_handler

        main_layout = QtWidgets.QVBoxLayout(self)

        self.curve_button_widget = QtWidgets.QPushButton("Output Curve")

        active_color = Color().activeColor()
        normal_color = Color().normalColor()
        self.curve_icon_inactive = load_icon("mdi.chart-bell-curve", qta_color=normal_color)
        self.curve_icon_active = load_icon("mdi.chart-bell-curve", qta_color=active_color)
        self.curve_button_widget.setToolTip("Curve output")
        self.curve_button_widget.clicked.connect(self._curve_button_cb)

        self.curve_clear_widget = QtWidgets.QPushButton("Clear curve")
        delete_icon = load_icon("mdi.delete")
        self.curve_clear_widget.setIcon(delete_icon)
        self.curve_clear_widget.setToolTip("Removes the curve output")
        self.curve_clear_widget.clicked.connect(self._curve_delete_button_cb)

        self.curve_data = gremlin.curve_handler.AxisCurveData()

        widgets = [self.curve_button_widget, self.curve_clear_widget]

        widget, _ = getHContainer(widgets)
        main_layout.addWidget(widget)
        self.curve_update_handler = None

    def setValue(self, value: float):
        """update the axis position in the dialog"""
        if self.curve_update_handler:
            self.curve_update_handler(value)

    QtCore.Slot()

    def _curve_button_cb(self):
        import gremlin.curve_handler

        if not self.curve_data:
            curve_data = gremlin.curve_handler.AxisCurveData()
            curve_data.curve_update()
            self.curve_data = curve_data

        syslog.info(f"Before curve update: {self.curve_data}")

        dialog = gremlin.curve_handler.AxisCurveDialog(self.curve_data)
        gremlin.util.centerDialog(dialog, dialog.width(), dialog.height())
        # setup the update handler for value inputs into the curve
        self.curve_update_handler = dialog.curve_update_handler
        # self._update_axis_widget()

        # disable highlighting
        gremlin.shared_state.push_suspend_highlighting()
        dialog.exec()
        gremlin.shared_state.pop_suspend_highlighting()
        self.curve_update_handler = None
        self.curve_data = dialog.getCurveData()
        self.curve_data.curve_update()  # update any changes to the curve

        syslog.info(f"After curve update: {self.curve_data}")

        self._update_curve_icon()
        self.curveChanged.emit(self.curve_data)

    QtCore.Slot()

    def _curve_delete_button_cb(self):
        """removes the curve data"""
        message_box = QtWidgets.QMessageBox()
        message_box.setText("Confirmation")
        message_box.setInformativeText("Delete curve data for this output?")
        message_box.setStandardButtons(QtWidgets.QMessageBox.StandardButton.Ok | QtWidgets.QMessageBox.StandardButton.Cancel)
        message_box.setDefaultButton(QtWidgets.QMessageBox.StandardButton.Ok)
        gremlin.util.centerDialog(message_box)

        response = message_box.exec()

        if response == QtWidgets.QMessageBox.StandardButton.Ok:
            self.curve_data = None
            self._update_curve_icon()
            self.curveChanged.emit(self.curve_data)

    def _update_curve_icon(self):
        if self.curve_data:
            self.curve_button_widget.setIcon(self.curve_icon_active)
            self.curve_clear_widget.setEnabled(True)
        else:
            self.curve_button_widget.setIcon(self.curve_icon_inactive)
            self.curve_clear_widget.setEnabled(False)


class QScrollableWidget(QWidget):
    """implements a scrollable widget"""

    def __init__(
        self,
        widget=None,
        stretch=True,
        vertical_scroll=True,
        horizontal_scroll=True,
        parent=None,
    ):
        super().__init__(parent=parent)

        self._scroll_area = QtWidgets.QScrollArea()
        self._scroll_area.setWidgetResizable(True)
        main_layout = QtWidgets.QVBoxLayout(self)
        self._content_widget = QWidget()
        self._content_layout = QtWidgets.QVBoxLayout(self._content_widget)
        self._scroll_area.setWidget(self._content_widget)
        main_layout.addWidget(self._scroll_area)

        if widget is not None:
            # add content if provided either as a single widget or a list of widgets
            if hasattr(widget, "__iter__"):
                # list
                for w in widget:
                    self._content_layout.addWidget(w)
            else:
                self._content_layout.addWidget(widget)
            if stretch:
                self._content_layout.addStretch()

        self.setVerticalScroll(vertical_scroll)
        self.setHorizontalScroll(horizontal_scroll)

    def addWidget(self, widget):
        """adds a widget"""
        self._content_layout.addWidget(widget)

    def insertWidget(self, index, widget):
        self._content_layout.insertWidget(index, widget)

    def addLayout(self, layout):
        self._content_layout.addLayout(layout)

    def removeWidget(self, widget):
        self._content_layout.removeWidget(widget)

    def clearLayout(self):
        gremlin.util.clear_layout(self._content_layout)

    def clear(self):
        """removes all widgets from the layout"""
        gremlin.util.clear_layout(self._content_layout)

    def getLayout(self):
        """returns the scrollable layout"""
        return self._content_layout

    def setVerticalScroll(self, enabled: bool):
        """enable or disable vertical scroll bar"""
        if enabled:
            self._scroll_area.setVerticalScrollBarPolicy(QtCore.Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        else:
            self._scroll_area.setVerticalScrollBarPolicy(QtCore.Qt.ScrollBarPolicy.ScrollBarAlwaysOff)

    def setHorizontalScroll(self, enabled: bool):
        """enable or disable horizontal scroll bar"""
        if enabled:
            self._scroll_area.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        else:
            self._scroll_area.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarPolicy.ScrollBarAlwaysOff)


class QJoystickSelectorWidget(QWidget):
    """selector widget for a joystick axis, button or hat"""

    selectionChanged = QtCore.Signal(tuple)  # when data is selected, returns (dev : DeviceSummary, inputType, inputId)

    def __init__(
        self,
        input_types=None,
        default_device=None,
        default_input_type: InputType | None = None,
        default_input_id: int | None = None,
        virtual_only=False,
        show_listen=False,  # true if show a listen button
        callback: Callable[[DeviceSummary, InputType, int], None] | None = None,
        parent=None,
    ):
        """
        :param input_types: list of selectable inputs

        """
        import gremlin.joystick_handling

        if input_types is None:
            input_types = [InputType.JoystickAxis, InputType.JoystickButton, InputType.JoystickHat]
        super().__init__(parent)
        main_layout = QtWidgets.QVBoxLayout(self)

        self._input_types = input_types
        self._selected_device = default_device
        self._selected_input_type = default_input_type
        self._selected_input_id = default_input_id
        self._last_key = None  # last event data
        self._key_map = {}  # map of input keys to input index
        self._virtual_only = virtual_only

        self._show_listen = show_listen

        self._devices = sorted(
            gremlin.joystick_handling.filtered_input_devices(self._input_types, virtual_only),
            key=lambda x: x.name,
        )

        # for dev in self._devices:
        #     syslog.info(f"Found device: {dev.name}")

        container_selector_widget = QWidget()
        main_layout.addWidget(container_selector_widget)
        grid = QtWidgets.QGridLayout(container_selector_widget)
        grid.setColumnStretch(3, 1)

        row = 0

        self.lbl_vjoy_device_selector = QtWidgets.QLabel("Device:")
        grid.addWidget(self.lbl_vjoy_device_selector, row, 0)
        self.device_selector_widget = QDataComboBox()
        grid.addWidget(self.device_selector_widget, row, 1)

        if show_listen:
            listen_widget = Buttons.getListenWidget(callback=self._handle_listen_request)
            grid.addWidget(listen_widget, row, 2)

        row += 1
        self.input_selector_widget = QDataComboBox()
        self.lbl_vjoy_input_selector = QtWidgets.QLabel("Input:")
        grid.addWidget(self.lbl_vjoy_input_selector, row, 0)
        grid.addWidget(self.input_selector_widget, row, 1)

        self._callback = callback
        self._update_devices()
        self._update_inputs(self._selected_device)
        self._last_key = self.getSelectionData()

        self.device_selector_widget.currentIndexChanged.connect(self._handle_device_changed)
        self.input_selector_widget.currentIndexChanged.connect(self._handle_input_changed)

    def select(self, device: DeviceSummary, input_type: InputType, input_id: int, emit: bool = False):
        """Select a device and input, notifying listeners when requested."""
        with QtCore.QSignalBlocker(self.device_selector_widget):
            index = self.device_selector_widget.findData(device) if device is not None else -1
            if index != -1:
                self.device_selector_widget.setCurrentIndex(index)
            self._selected_device = self.device_selector_widget.currentData()
            if index != -1:
                self._selected_input_type = input_type
                self._selected_input_id = input_id
            self._update_inputs(self._selected_device)
        if emit:
            self._emit()

    def _update_devices(self):
        """updates the device list"""
        with QtCore.QSignalBlocker(self.device_selector_widget):
            self.device_selector_widget.clear()
            dev: dinput.DeviceSummary
            for dev in self._devices:
                self.device_selector_widget.addItem(device_profiles.device_label(dev), dev)

            # select the current entry
            if self._selected_device:
                index = self.device_selector_widget.findData(self._selected_device)
                if index != -1:
                    self.device_selector_widget.setCurrentIndex(index)
                else:
                    self._selected_device = None

            if not self._selected_device:
                self._selected_device = self.device_selector_widget.currentData()  # new default

    def _update_inputs(self, dev):
        """updates the input list for a given device"""
        with QtCore.QSignalBlocker(self.input_selector_widget):
            self.input_selector_widget.clear()
            self._key_map.clear()
            if dev is None:
                self._selected_input_type = self._selected_input_id = None
                return
            index = 0
            for input_type in self._input_types:
                match input_type:
                    case InputType.JoystickAxis:
                        # add axes
                        if dev.axis_count:
                            for input_id in dev.getValidAxisInputIds():
                                axis_name = dev.get_axis_name(input_id)
                                key = (input_type, input_id)
                                self.input_selector_widget.addItem(f"Axis {input_id} ({axis_name})", key)
                                self._key_map[key] = index
                                index += 1
                    case InputType.JoystickButton:
                        # add buttons
                        if dev.button_count or getattr(dev, "hat_count", 0):
                            button_ids = dev.get_mappable_button_ids() if getattr(dev, "hat_count", 0) else dev.get_button_input_ids()
                            for input_id in button_ids:
                                key = (input_type, input_id)
                                self.input_selector_widget.addItem(dev.get_button_name(input_id), key)
                                self._key_map[key] = index
                                index += 1
                    case InputType.JoystickHat:
                        # add hats
                        if dev.hat_count:
                            for input_id in dev.get_hat_input_ids():
                                key = (input_type, input_id)
                                self.input_selector_widget.addItem(dev.get_hat_input_name(input_id), key)
                                self._key_map[key] = index
                                index += 1

            key = (self._selected_input_type, self._selected_input_id)
            if key in self._key_map:
                self.input_selector_widget.setCurrentIndex(self._key_map[key])
            self._selected_input_type, self._selected_input_id = self.input_selector_widget.currentData() or (None, None)

    @QtCore.Slot()
    def _handle_device_changed(self):
        self._selected_device = self.device_selector_widget.currentData()
        self._update_inputs(self._selected_device)
        self._emit()

    @QtCore.Slot()
    def _handle_input_changed(self):
        self._selected_input_type, self._selected_input_id = self.input_selector_widget.currentData() or (None, None)
        self._emit()

    def getSelectionData(self):
        """gets the current selection"""
        return (self._selected_device, self._selected_input_type, self._selected_input_id)

    def _emit(self):
        """fire the change event if the data is valid"""
        new_key = (
            self._selected_device,
            self._selected_input_type,
            self._selected_input_id,
        )
        if new_key == self._last_key:
            return
        self._last_key = new_key
        if None not in new_key:
            if self._callback:
                self._callback(*new_key)
            self.selectionChanged.emit(new_key)

    def _handle_listen_request(self):
        """calls up a listen box to select the input"""
        dialog = InputListenerWidget(
            event_types=self._input_types,
            return_kb_event=True,
            callback=self._handle_listen_selection,
            virtual_only=self._virtual_only,
        )

        root = self
        while root.parent():
            root = root.parent()
        geom = root.geometry()

        dialog.setGeometry(
            int(geom.x() + geom.width() / 2 - 150),
            int(geom.y() + geom.height() / 2 - 75),
            300,
            150,
        )

        dialog.show()

    def _handle_listen_selection(self, event):
        gremlin.util.InvokeUiMethod(self._handle_listen_selection_ui, event)

    def _handle_listen_selection_ui(self, event):
        dev = gremlin.joystick_handling.getDevice(event.device_guid)
        if dev is None or (self._virtual_only and not dev.is_virtual):
            return
        if event.event_type:
            selected_device = dev
            selected_input_type = event.event_type
            selected_input_id = event.identifier
            self.select(selected_device, selected_input_type, selected_input_id, emit=True)

        else:
            syslog.warning(f"INPUT SELECTION: received an invalid event with no input type: {event!s}")


class QJoystickSelectorDialog(QShowAtCursorDialog):
    def __init__(
        self,
        input_types=None,
        default_device=None,
        default_input_type=None,
        default_input_id=None,
        virtual_only: bool = False,
        parent=None,
    ):

        super().__init__(self.__class__.__name__, parent=parent)
        config = gremlin.config.Configuration()

        # recall defaults if not specified
        if default_device is None:
            default_device = config.last_selected_joystick_device
            if default_device:
                default_input_type = config.last_selected_joystick_input_type
                default_input_id = config.last_selected_joystick_input_id

        self._selected_data = (default_device, default_input_type, default_input_id)
        if input_types is None:
            input_types = [
                InputType.JoystickAxis,
                InputType.JoystickButton,
                InputType.JoystickHat,
            ]
        self._input_types = input_types
        self._selected_device = default_device
        self._selected_input_type = default_input_type
        self._selected_input_id = default_input_id
        self._virtual_only = virtual_only

        # self._sequence = InputKeyboardModel(sequence=sequence)
        self.setWindowTitle("Select Joystick Input")
        self.setWindowModality(QtCore.Qt.ApplicationModal)

        main_layout = QtWidgets.QVBoxLayout()
        self.setLayout(main_layout)

        self.selector_widget = QJoystickSelectorWidget(
            input_types=input_types,
            default_device=default_device,
            default_input_type=default_input_type,
            default_input_id=default_input_id,
            virtual_only=virtual_only,
        )
        self.selector_widget.selectionChanged.connect(self._handle_selection_changed)
        main_layout.addWidget(self.selector_widget)

        listen_widget = Buttons.getListenWidget(callback=self._handle_listen_request)

        ok_button_widget = QDataPushButton("Ok")
        ok_button_widget.clicked.connect(self._execute_cb)
        cancel_button_widget = QDataPushButton("Cancel")
        cancel_button_widget.clicked.connect(self._close_cb)
        buttons = getHContainer([ok_button_widget, cancel_button_widget], auto_size=True, widget_only=True)
        button_container_widget = getHContainer([listen_widget, "||", buttons], widget_only=True)

        main_layout.addWidget(button_container_widget)

    @QtCore.Slot(tuple)
    def _handle_selection_changed(self, data):
        self._selected_device, self._selected_input_type, self._selected_input_id = data
        self._selected_data = data

    def _handle_listen_request(self):
        """calls up a listen box to select the input"""
        dialog = InputListenerWidget(
            event_types=self._input_types,
            return_kb_event=True,
            callback=self._handle_listen_selection,
            virtual_only=self._virtual_only,
        )

        root = self
        while root.parent():
            root = root.parent()
        geom = root.geometry()

        dialog.setGeometry(
            int(geom.x() + geom.width() / 2 - 150),
            int(geom.y() + geom.height() / 2 - 75),
            300,
            150,
        )

        dialog.show()

    def _handle_listen_selection(self, event):
        gremlin.util.InvokeUiMethod(self._handle_listen_selection_ui, event)

    def _handle_listen_selection_ui(self, event):

        dev = gremlin.joystick_handling.getDevice(event.device_guid)
        if self._virtual_only and not dev.is_virtual:
            return
        if event.event_type:
            self._selected_device = dev
            self._selected_input_type = event.event_type
            self._selected_input_id = event.identifier
            self.selector_widget.select(
                self._selected_device,
                self._selected_input_type,
                self._selected_input_id,
            )
        else:
            syslog.warning(f"INPUT SELECTION: received an invalid event with no input type: {event!s}")

    @QtCore.Slot()
    def _close_cb(self):
        """cancel button pressed"""
        self._selected_data = None
        self.close()

    @QtCore.Slot()
    def _execute_cb(self):
        """ok button pressed"""
        import gremlin.input_types

        if self._selected_device is None or self._selected_input_type is None or self._selected_input_id is None:
            syslog.warn("INPUT SELECTION: invalid selection - missing device, type or input id")
            self._selected_data = None
        else:
            self._selected_data = (
                self._selected_device,
                gremlin.input_types.InputType(self._selected_input_type),
                self._selected_input_id,
            )

        # remember the selection
        if self._selected_device:
            config = gremlin.config.Configuration()
            config.last_selected_joystick_device_id = self._selected_device.device_id
            config.last_selected_joystick_input_type = self._selected_input_type
            config.last_selected_joystick_input_id = self._selected_input_id

        self.close()

    @property
    def selectedData(self) -> tuple:
        """dialog selection"""
        return self._selected_data


class QBorderWidget(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent=parent)

        # border_color = Color().borderColor()

        # self.setFrameShape(QtWidgets.QFrame.Box)

        self.main_layout = QtWidgets.QVBoxLayout(self)

    def addWidget(self, widget):
        self.main_layout.addWidget(widget)

    def insertWidget(self, index, widget):
        self.main_layout.insertWidget(index, widget)

    def addLayout(self, layout):
        self.main_layout.addLayout(layout)

    def removeWidget(self, widget):
        self.main_layout.removeWidget(widget)

    def clearLayout(self):
        gremlin.util.clear_layout(self.main_layout)

    def getWidgets(self):
        return gremlin.util.get_layout_widgets(self.main_layout)

    def getLayout(self):
        return self.main_layout

    def setBackgroundColor(self, color: str):
        """sets the background color of the title bar"""
        border_color = Color().borderColor()
        if color:
            css = f"# frame {{border: 1px solid {border_color}; background-color: {color}}}')"
        else:
            css = f"# frame {{border: 1px solid {border_color};}}')"
        self.setStyleSheet(css)


class QTimedLabel(QWidget):
    """timed label - shows text and makes it go away after a period of time"""

    def __init__(self, delay=2, parent=None):
        super().__init__(parent)
        self.main_layout = QtWidgets.QHBoxLayout(self)
        self._label_widget = QtWidgets.QLabel()
        self._interval = delay
        self._timer = None
        self.main_layout.addWidget(self._label_widget)

    def setText(self, text: str | None = None):
        gremlin.util.InvokeUiMethod(self._set_text_ui, text)

    def _set_text_ui(self, text: str):
        if Shiboken.isValid(self) and Shiboken.isValid(self._label_widget):
            self._label_widget.setText(text)
            if self._timer:
                self._timer.cancel()
            self._timer = threading.Timer(self._interval, self._handle_timer)
            self._timer.start()

    def closeEvent(self, event):
        if self._timer:
            self._timer.cancel()
        return super().closeEvent(event)

    def _handle_timer(self):
        gremlin.util.InvokeUiMethod(self._handle_timer_ui)

    def _handle_timer_ui(self):
        if Shiboken.isValid(self) and Shiboken.isValid(self._label_widget):
            self._label_widget.setText("")
        self._timer = None


class QUrlLabel(QtWidgets.QLabel):
    """URL label"""

    def __init__(self, url: str, caption: str | None = None, parent=None):
        super().__init__(parent=parent)
        self.setText(f"<a href='{url}'>{caption if caption else url}</a>")
        self.setOpenExternalLinks(True)


class FindWindowDialog(BaseDialogUi):
    def __init__(self, parent=None):
        super().__init__(self.__class__.__name__, parent=parent)
        self.setWindowTitle("Find Process Window")
        self.setModal(True)

        self.main_layout = QtWidgets.QVBoxLayout(self)
        self.data = []  # tuples of (class : str, title : str)
        self.selected_index = None  # nothing selected

        refresh_widget = Buttons.getRefreshWidget("Refresh", callback=self._update_data)

        self.scroll_area = QtWidgets.QScrollArea()
        self.scroll_widget = QWidget()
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

        headers = [
            "Process",
            "Window Title",
            "Process Path",
        ]

        self.table.setColumnCount(len(headers))
        self.table.setSizeAdjustPolicy(QtWidgets.QAbstractScrollArea.AdjustToContents)
        self.table.setHorizontalHeaderLabels(headers)
        self.table.verticalHeader().setVisible(False)
        self.table.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectRows)  # select the entire row
        self.table.setSelectionMode(QtWidgets.QAbstractItemView.SingleSelection)  # select a single row at a time
        self.table.currentItemChanged.connect(self._handle_row_changed)

        # self.table.setContextMenuPolicy(QtCore.Qt.ContextMenuPolicy.CustomContextMenu)
        # self.table.customContextMenuRequested.connect(self._context_menu_cb)
        # self.table.viewport().installEventFilter(self)

        self.ok_button = QDataPushButton("Ok")
        self.ok_button.clicked.connect(self._handle_ok)

        close_button = QDataPushButton("Cancel")
        close_button.clicked.connect(self._handle_cancel)

        buttons = getHContainer([self.ok_button, close_button], auto_size=True, widget_only=True)
        widget = getHContainer([refresh_widget, "||", buttons], widget_only=True)
        self.main_layout.addWidget(widget)

        self._update_data()

    def _handle_row_changed(self, current, previous):
        if current is not None:
            self.selected_index = current.row()
        self.ok_button.setEnabled(self.selected_index is not None)

    def getSelectedRow(table_widget):
        row = table_widget.currentRow()
        if row > -1:  # Check if a row is actually selected
            row_data = []
            for column in range(table_widget.columnCount()):
                item = table_widget.item(row, column)
                if item is not None:
                    row_data.append(item.text())
                else:
                    row_data.append("")  # Handle empty cells
            return row_data
        return None

    def _update_data(self):
        """updates the list of windows"""
        import gremlin.process

        pm = gremlin.process.ProcessHelper()
        self.data = pm.getWindows()
        self.selected_index = None

        self.table.clearContents()
        self.table.setRowCount(len(self.data))
        for i, item in enumerate(self.data):
            self.table.setItem(i, 0, QtWidgets.QTableWidgetItem(item["process_name"]))
            self.table.setItem(i, 1, QtWidgets.QTableWidgetItem(item["window_title"]))
            self.table.setItem(i, 2, QtWidgets.QTableWidgetItem(item["process_path"]))

        # resize
        self.table.resizeColumnsToContents()

        # ok button
        self.ok_button.setEnabled(self.selected_index is not None)

    def _handle_ok(self):
        self.selected = self.data[self.selected_index]
        self.close()

    def _handle_cancel(self):
        self.selected = None
        self.close()


class QProcessSelectorWidget(QWidget):
    """process selection widget by window or by exe file"""

    process_changed = QtCore.Signal(str)
    args_changed = QtCore.Signal(str)
    autostart_changed = QtCore.Signal(bool)
    timeout_changed = QtCore.Signal(float)

    def __init__(
        self,
        path: str,
        args: str | None = None,
        enable_autostart: bool = False,
        autostart: bool = False,
        timeout: float = 5,
        label: str = "Target Process:",
        callback_path=None,
        callback_args=None,
        callback_autostart=None,
        callback_timeout=None,
        parent=None,
    ):
        """
        Docstring for __init__


        :param path: path to the exe, can be None
        :param args: process start arguments, optional
        :param enable_autostart: true if autostart checkbox and timeout can be used
        :param autostart: start process flag, optional
        :param timeout: start timeout flag, time in second to wait for a process to autostart
        :param label: widget caption, optional
        :param parent: parent widget, optional
        """
        super().__init__(parent=parent)

        self._path = path
        self._args = args
        self._autostart = autostart
        self._timeout = timeout
        self._callback_path = callback_path
        self._callback_args = callback_args
        self._callback_timeout = callback_timeout
        self._callback_autostart = callback_autostart
        self._autostart_enabled = enable_autostart

        self.main_layout = QtWidgets.QVBoxLayout(self)

        self.process_path_widget = QPathLineItem(
            text=self._path,
            callback=self._handle_process_path_changed,
            callback_open=self._handle_find_window,
            button_label="Select Window...",
        )
        self.process_path_widget.setMaximumWidth(300)

        select_process = QDataPushButton("Select Executable...", callback=self._handle_select_executable)

        container_process = getHContainer([self.process_path_widget, select_process], widget_only=True)

        if enable_autostart:
            start_widget = QDataCheckbox(
                "Auto-start process if not running",
                value=self._autostart,
                callback=self._handle_autostart_changed,
                tooltip="Attemps to start the process if not running.",
            )

            self.timeout_widget = QFloatLineEdit(
                value=self._timeout,
                min_range=1,
                max_range=1000,
                step=1.0,
                callback=self._handle_timeout_changed,
            )

        self.args_widget = QLineEdit(
            self._args,
            callback=self._handle_args_changed,
            tooltip="Command line arguments to pass to the process (optional)",
        )

        margin = 12
        self.container_timeout = getHContainer(
            self.timeout_widget,
            "Process start timeout (s):",
            widget_only=True,
            left_margin=margin,
        )
        self.container_args = getHContainer(
            self.args_widget,
            "Process command line arguments:",
            widget_only=True,
            left_margin=margin,
        )
        widgets = []

        if label:
            widgets.append(label)

        widgets.append(container_process)
        if enable_autostart:
            widgets.append(start_widget)
            widgets.append(self.container_timeout)

        widgets.append(self.container_args)

        self.container = getVContainer(widgets, widget_only=True)
        self.main_layout.addWidget(self.container)

    @property
    def process(self) -> str:
        return self._path

    def setProcess(self, path: str):
        import gremlin.util

        gremlin.util.InvokeUiMethod(self._set_process_ui, path)

    @property
    def args(self) -> str:
        return self._args

    def setArgs(self, args: str):
        import gremlin.util

        gremlin.util.InvokeUiMethod(self._set_args, args)

    def _set_process_ui(self, path: str):
        self.process_path_widget.setText(path)

    def _set_args_ui(self, args: str):
        self.args_widget.setText(args)

    def _handle_process_path_changed(self, widget, path: str):
        if path != self._path:
            self._path = path
            self.process_changed.emit(path)
            if self._callback_path:
                self._callback_path(path)

    def _handle_select_executable(self, widget):
        """opens the process executable"""
        fname, _ = QtWidgets.QFileDialog.getOpenFileName(None, "Process", self.action_data.process_name, "Executable files (*.exe)")
        if fname and os.path.isfile(fname):
            self.process_name = fname
            with QtCore.QSignalBlocker(self.process_path_widget):
                self.process_path_widget.setText(fname)
            self._update_ui()

    @QtCore.Slot(bool)
    def _handle_autostart_changed(self, checked: bool):
        if checked != self._autostart:
            self._autostart = checked
            self._update_ui()
            self.autostart_changed.emit(checked)
            if self._callback_autostart:
                self._callback_autostart(checked)

    @QtCore.Slot(float)
    def _handle_timeout_changed(self, value: float):
        if value != self._timeout:
            self._timeout = value
            self.timeout_changed.emit(value)
            if self._callback_timeout:
                self._callback_timeout(value)

    @QtCore.Slot(str)
    def _handle_args_changed(self, value: str):
        if self._args != value:
            self._args = value if value else None
            self.args_changed.emit(self._args)
            if self._callback_args:
                self._callback_args(self._args)

    @QtCore.Slot(object)
    def _handle_find_window(self, widget):
        """show find window dialog"""
        self.dialog = FindWindowDialog()
        self.dialog.closed.connect(self._handle_dialog_closed)
        self.dialog.exec()

    @QtCore.Slot()
    def _handle_dialog_closed(self):
        selected = self.dialog.selected
        if selected:
            path = selected["process_path"]
            if path != self._path:
                with QtCore.QSignalBlocker(self.process_path_widget):
                    self.process_path_widget.setText(path)
                    self._path = path
                    self.process_changed.emit(path)
                    if self._callback_path:
                        self._callback_path(path)

    def _update_ui(self):
        enabled = self._autostart
        self.container_args.setEnabled(enabled)
        if self._autostart_enabled:
            self.container_timeout.setEnabled(enabled)


class QSendModeSelector(QWidget):
    """send mode selector for actions"""

    def __init__(
        self,
        value=gremlin.types.SendType.Normal,
        callback=None,
        tooltip=None,
        parent=None,
    ):
        super().__init__(parent=parent)

        if value is None:
            value = gremlin.types.SendType.Normal
        self.mode = value
        self._callback = callback

        main_layout = QtWidgets.QVBoxLayout(self)
        items = [
            ("Normal", gremlin.types.SendType.Normal),
            ("Local Only", gremlin.types.SendType.LocalOnly),
            ("Remote Only", gremlin.types.SendType.RemoteOnly),
            ("Local & Remote", gremlin.types.SendType.LocalAndRemote),
        ]
        self._selector_widget = QDataComboBox(source=items, value=value, callback=self._handle_mode_changed)

        icon = Icons.remoteControlIcon()
        widgets = [QIconLabel(icon, "Send:"), self._selector_widget, " "]
        widget = getGridContainer(widgets, widget_only=True)
        widget = getVContainer(widget, widget_only=True)
        self._tooltip = tooltip
        main_layout.addWidget(widget)
        self._update_tooltip()

    def _handle_mode_changed(self, value):
        self.mode = value
        self._update_tooltip()
        if self._callback:
            self._callback(value)

    def _update_tooltip(self):
        if not self._tooltip:
            self.setToolTip(f"Send mode: {gremlin.types.SendType.to_description(self.mode)}")


class QNoWheelPlainTextEdit(QtWidgets.QPlainTextEdit):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.installEventFilter(self)
        self._hover = False

    def eventFilter(self, object, event):
        t = event.type()
        if t == QtCore.QEvent.Type.Leave:
            self._hover = False
        elif t == QtCore.QEvent.Type.Enter:
            self._hover = True
        elif t == QtCore.QEvent.Type.Wheel and self._hover:
            # blitz wheel
            return True

        return False


class TargetProcessWidget(QWidget):
    """UI element that lets the user pick a target process name"""

    def __init__(self, config, parent=None):

        super().__init__(parent=parent)

        self.config: gremlin.remote.RemoteConfig = config
        self.main_layout = QtWidgets.QVBoxLayout(self)

        self.custom_widget = QDataCheckbox(
            "Target Process configuration",
            value=self.config.isProcess,
            callback=self._handle_custom_changed,
            tooltip="Enable send to a specific process title or path.\nIf no process is specified, the output is sent to the process currently with focus (default behavior).",
        )

        self.group_widget = QGroupBoxV()

        self.process_path_widget = QLineEdit(
            text=self.config.process,
            update_on_text_change=True,
            callback=self._handle_process_path_changed,
        )

        widget = getHContainer(self.process_path_widget, "Process title or path:", widget_only=True)
        # self.process_path_widget.setMinimumWidth(300)

        self.group_widget.addWidget(widget)
        select_window = QDataPushButton("Select Window...", callback=self._handle_find_window)
        select_process = QDataPushButton("Select Executable...", callback=self._handle_select_executable)

        self.group_widget.addWidget(self.process_path_widget)

        widget = getHContainer([select_window, select_process], widget_only=True)

        self.group_widget.addWidget(widget)

        partial_match_widget = QDataCheckbox(
            "Match partial entry",
            value=self.config.partialMatch,
            callback=self._handle_partial_match_changed,
            tooltip="Match title partially when locating a processss window by title or executable.",
        )

        self.group_widget.addWidget(partial_match_widget)

        msg = """Enter the process path or window title for the target process.
         If the target process is specified and it is not found when the profile is started, output will be disabled.
         If match on partial is enabled, GremlinEx will look for process windows containing the specified text, or for a specific .exe when locating for the target process.
         The search is not case sensitive and returns the first match.  If multiple matches are expected, use the process path (exe) instead.

        """
        widget = QInfoBox(msg, hide_key="target_process_widget")

        self.group_widget.addWidget(widget)
        self.main_layout.addWidget(self.custom_widget)
        self.main_layout.addWidget(self.group_widget)

        self._update_ui()

    def _handle_select_executable(self, widget):
        """opens the process executable"""
        fname, _ = QtWidgets.QFileDialog.getOpenFileName(None, "Process", self.config.process, "Executable files (*.exe)")
        if fname and os.path.isfile(fname):
            self.config.process = fname
            with QtCore.QSignalBlocker(self.process_path_widget):
                self.process_path_widget.setText(fname)
            self._update_ui()

    def _handle_custom_changed(self, checked: bool):
        self.config.isProcess = checked
        self._update_ui()

    @QtCore.Slot(bool)
    def _handle_partial_match_changed(self, checked: bool):
        self.config.partialMatch = checked

    @QtCore.Slot(object)
    def _handle_find_window(self, widget):
        """show find window dialog"""
        self.dialog = FindWindowDialog()
        self.dialog.closed.connect(self._handle_dialog_closed)
        self.dialog.exec()

    @QtCore.Slot()
    def _handle_dialog_closed(self):
        selected = self.dialog.selected
        if selected:
            # self.config.process = selected["process_path"]
            self.config.process = selected["window_title"]
            # self.config.window_class = selected["window_class"]
            # self.config.window_title = selected["window_title"]

            with QtCore.QSignalBlocker(self.process_path_widget):
                self.process_path_widget.setText(self.config.process)

    @QtCore.Slot(str)
    def _handle_process_path_changed(self, value: str):
        self.config.process = value

    def _update_ui(self):
        config = self.config
        if not config.isProcess:
            # custom output disabled - only show the checkbox
            self.group_widget.setVisible(False)
            return
        self.group_widget.setVisible(True)


@SingletonDecorator
class WidgetManager(QtWidgets.QDialog):
    """handles invisible widgets so they are not constantly created/recreated if needed"""

    def __init__(self, parent=None):
        super().__init__(parent)
        layout = QtWidgets.QVBoxLayout(self)
        self._stacked_widget = QtWidgets.QStackedWidget()
        layout.addWidget(self._stacked_widget)
        self.setWindowTitle("Widget Cache")

        self._cache = {}  # map of keys to widgets

        self.move_to_top_right()
        self.show()

        el = gremlin.event_handler.EventListener()
        el.shutdown.connect(self.close)

    def move_to_top_right(self):

        screen = QtWidgets.QApplication.primaryScreen().availableGeometry()
        window_width = self.frameGeometry().width()

        x = screen.width() - window_width
        y = screen.y()

        self.move(x, y)

    def closeEvent(self, event):
        # autoclear cache on close
        self.clear()

    def cache(self, widget: QWidget):
        """transfers a widget to the cache"""
        parent = widget.parent
        # ignore if alreayd cached
        if parent != self._stacked_widget:
            # remove from its current layout, if any
            if parent is not None and hasattr(parent, "layout"):
                parent.layout.removeWidget(widget)
            # transfer to our new layout - this prevents the widget from being garbage collected
            self._stacked_widget.addWidget(widget)

    def reparent(self, widget, parent: QtWidgets.QLayout):
        """reparents a widget to a new parent"""
        self._stacked_widget.removeWidget(widget)
        parent.addWidget(widget)

    def clear(self):
        """clears the cache"""
        self._cache.clear()
        while self._stacked_widget.count() > 0:
            widget = self._stacked_widget.widget(0)
            self._stacked_widget.removeWidget(widget)
            gremlin.util.delete_widget(widget)

    def registerWidget(self, key, widget):
        self._cache[key] = widget
        # give the widget a QT parent if the widget is not parented to avoid C++ garbage collection
        if widget.parent is None:
            self.cache(widget)

    def getWidget(self, key, new_parent: QtWidgets.QLayout = None) -> QWidget:
        """gets the widget"""
        if key in self._cache:
            widget = self._cache[key]
            if new_parent is not None:
                self.reparent(widget, new_parent)
            return widget
        return None

    def clearWidget(self, widget):
        """deletes the widget"""
        for key in self._cache:
            if widget == self._cache[key]:
                del self._cache[key]
                if self._stacked_widget.indexOf(widget) != -1:
                    self._stacked_widget.removeWidget(widget)
                gremlin.util.delete_widget(widget)


class QEmptyWidget(QWidget):
    """not loaded visual - indicates something is not loaded"""

    def __init__(self, mode="empty", parent=None):
        super().__init__(parent=parent)
        match mode:
            case "empty":
                icon = Icons.emptyIcon(Color().watermarkColor())
            case "wait":
                icon = Icons.waitIcon(Color().watermarkColor())
        pixmap = icon.pixmap(QSize(96, 96))
        label = QtWidgets.QLabel()
        label.setPixmap(pixmap)
        label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout = QVBoxLayout(self)
        layout.addWidget(label, alignment=Qt.AlignmentFlag.AlignCenter)
        self.setLayout(layout)


class QEmptyContainerWidget(QWidget):
    """not loaded visual - indicates something is not loaded with a label"""

    def __init__(self, text="No input selected", parent=None):
        super().__init__(parent=parent)
        widget = getVContainer([QtWidgets.QLabel(text), "||", QEmptyWidget(), "||"], widget_only=True)
        widget.setContentsMargins(4, 4, 0, 0)
        layout = QVBoxLayout(self)
        layout.addWidget(widget)
        self.setLayout(layout)


class QArrowPairWidget(QWidget):
    """widget showing a prefix and suffix separately with an arrow in between"""

    def __init__(self, direction="right", prefix: str | None = None, suffix: str | None = None, parent=None, size=24, qta_color=None):
        super().__init__(parent=parent)

        icon = Icons.arrowIcon(direction, qta_color=qta_color if qta_color is not None else Color().normalColor())
        pixmap = icon.pixmap(QSize(size, size))
        label = QtWidgets.QLabel()
        label.setPixmap(pixmap)
        label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout = QVBoxLayout(self)
        self.prefix_widget = QtWidgets.QLabel(prefix)
        self.suffix_widget = QtWidgets.QLabel(suffix)

        widget = getHContainer([self.prefix_widget, label, self.suffix_widget], widget_only=True)

        layout.addWidget(widget)
        self.setLayout(layout)

    def setPrefix(self, value: str):
        self.prefix_widget.setText(value)

    def setSuffix(self, value: str):
        self.suffix_widget.setText(value)

    def setText(self, prefix: str, suffix: str):
        self.setPrefix(prefix)
        self.setSuffix(suffix)


class WheelForwarder(QWidget):
    def __init__(self, target_scroll_area):
        super().__init__()
        self.scroll_area = target_scroll_area

    def eventFilter(self, watched, event):
        # Intercept wheel events before the child widget processes them
        if event.type() == QEvent.Type.Wheel:
            # Re-post the exact event directly to the scroll area
            QCoreApplication.postEvent(self.scroll_area.viewport(), QEvent(event))
            return True  # Stop the event from propagating further inside the child

        # Pass all other events (clicks, hovers) to the child normally
        return super().eventFilter(watched, event)


class ResizingStackedWidget(QtWidgets.QStackedWidget):
    heightChanged = QtCore.Signal(int)

    def __init__(self, zero_hide=False, parent=None):
        super().__init__(parent=parent)
        self._zero_hide = zero_hide
        # Connect the page change signal to recalculate geometry
        self.currentChanged.connect(self.update_geometry)

    def update_geometry(self):
        # Notify the parent layout that sizes have changed
        self.updateGeometry()
        self.heightChanged.emit(self.sizeHint().height())

    def setWidget(self, widget):
        if widget is None:
            while self.count() > 1:
                w = self.widget(1)
                self.removeWidget(w)
                gremlin.util.delete_widget(w)
            if self.count() == 0:
                self.addWidget(QWidget())  # ensure empty widget in slot 0
            self.setCurrentIndex(0)
            return

        self.addWidget(widget)
        self.setCurrentWidget(widget)

    def sizeHint(self):
        # Use the active widget's size hint instead of the largest page

        if self._zero_hide:
            index = self.currentIndex()
            if index == 0:
                # 0 height
                return QSize(0, 0)
        # # desired height
        # current_widget = self.currentWidget()
        # if current_widget:
        #     return current_widget.sizeHint()

        # default
        return super().sizeHint()

    def minimumSizeHint(self):
        # Use the active widget's minimum size hint
        if self._zero_hide:
            index = self.currentIndex()
            if index == 0:
                return QSize(0, 0)
        # current_widget = self.currentWidget()
        # if current_widget:
        #     return current_widget.minimumSizeHint()
        # default
        return super().minimumSizeHint()


# class AutoHideStackedWidget(QtWidgets.QStackedWidget):
#     """A stacked widget that collapses when it has no content."""

#     widgetChanged = QtCore.Signal()
#     sizeChanged = QtCore.Signal()

#     def __init__(
#         self,
#         widget: QWidget | None = None,
#         data=None,
#         name: str | None = None,
#         parent: QWidget | None = None,
#     ):
#         super().__init__(parent)

#         self._widget: QWidget | None = None
#         self.data = data
#         self._name = name
#         self._size_update_pending = False
#         self._updating_size = False

#         if name:
#             self.setObjectName(name)

#         # Target only this container instead of every descendant QWidget.
#         self.setStyleSheet("AutoHideStackedWidget { background: transparent; }")

#         self.setSizePolicy(
#             QtWidgets.QSizePolicy.Policy.Expanding,
#             QtWidgets.QSizePolicy.Policy.Minimum,
#         )

#         if widget is not None:
#             self.setWidget(widget)
#         else:
#             self._updateSize()

#     def widget(self) -> QWidget | None:
#         return self._widget

#     def setWidget(self, widget: QWidget | None) -> None:
#         """Replace the current content widget."""
#         if not Shiboken.isValid(self):
#             return
#         if widget is self._widget:
#             self.refreshSize()
#             return

#         old_widget = self._widget
#         self._widget = None

#         if old_widget is not None:
#             old_widget.removeEventFilter(self)
#             self.removeWidget(old_widget)

#         if widget is not None:
#             self._widget = widget
#             super().addWidget(widget)
#             self.setCurrentWidget(widget)
#             widget.installEventFilter(self)
#             widget.show()

#         if old_widget is not None:
#             gremlin.util.delete_widget(old_widget)

#         self._updateSize()
#         self.widgetChanged.emit()

#     def contentLayout(self) -> QtWidgets.QLayout:
#         """
#         Return the content widget's layout.

#         A container and QVBoxLayout are created when the stacked widget does
#         not currently contain a widget.
#         """
#         if self._widget is None:
#             container = QWidget()
#             layout = QtWidgets.QVBoxLayout(container)
#             layout.setContentsMargins(0, 0, 0, 0)
#             layout.setSpacing(0)
#             self.setWidget(container)
#             return layout

#         layout = self._widget.layout()

#         if layout is None:
#             layout = QtWidgets.QVBoxLayout(self._widget)
#             layout.setContentsMargins(0, 0, 0, 0)
#             layout.setSpacing(0)

#         return layout

#     def hasWidget(self) -> bool:
#         return self._widget is not None

#     def refreshSize(self) -> None:
#         """Schedule a size recalculation after pending layout changes."""
#         if self._size_update_pending:
#             return

#         self._size_update_pending = True
#         QtCore.QTimer.singleShot(0, self._updateSize)

#     def _contentMinimumSize(self) -> QSize:
#         """Return the minimum size required by the content widget."""
#         if self._widget is None:
#             return QSize(0, 0)

#         self._widget.ensurePolished()

#         # Read layout hints only — invalidate/activate here re-enters via
#         # LayoutRequest/Resize and freezes the UI thread.
#         layout = self._widget.layout()
#         minimum = self._widget.minimumSizeHint()

#         if not minimum.isValid():
#             minimum = QSize(0, 0)

#         minimum = minimum.expandedTo(self._widget.minimumSize())

#         if layout is not None:
#             minimum = minimum.expandedTo(layout.minimumSize())

#         frame_size = self.frameWidth() * 2
#         return minimum + QSize(frame_size, frame_size)

#     def _contentSizeHint(self) -> QSize:
#         """Return the preferred size of the content widget."""
#         if self._widget is None:
#             return QSize(0, 0)

#         self._widget.ensurePolished()

#         layout = self._widget.layout()
#         hint = self._widget.sizeHint()

#         if not hint.isValid():
#             hint = QSize(0, 0)

#         if layout is not None:
#             hint = hint.expandedTo(layout.sizeHint())

#         frame_size = self.frameWidth() * 2
#         hint += QSize(frame_size, frame_size)

#         return hint.expandedTo(self._contentMinimumSize())

#     def _updateSize(self) -> None:
#         """Update the container constraints from its current content."""
#         if not Shiboken.isValid(self):
#             return
#         self._size_update_pending = False
#         if self._updating_size:
#             return
#         self._updating_size = True
#         try:
#             if self._widget is None:
#                 self.setMinimumSize(0, 0)
#                 self.setMaximumHeight(0)
#                 self.hide()
#             else:
#                 self.show()

#                 # Restore the maximum height used by the empty state.
#                 self.setMaximumHeight(QWIDGETSIZE_MAX)
#                 minimum = self._contentMinimumSize()
#                 if self.minimumSize() != minimum:
#                     self.setMinimumSize(minimum)

#             self.updateGeometry()
#             parent = self.parentWidget()
#             if parent is not None:
#                 parent.updateGeometry()

#             self.sizeChanged.emit()
#         finally:
#             self._updating_size = False

#     def eventFilter(
#         self,
#         watched: QtCore.QObject,
#         event: QtCore.QEvent,
#     ) -> bool:
#         # Ignore Resize: our own setMinimumSize/updateGeometry causes it and
#         # would otherwise form a permanent layout feedback loop.
#         if (
#             not self._updating_size
#             and not self._size_update_pending
#             and watched is self._widget
#             and event.type()
#             in (
#                 QtCore.QEvent.Type.LayoutRequest,
#                 QtCore.QEvent.Type.Show,
#                 QtCore.QEvent.Type.Hide,
#                 QtCore.QEvent.Type.StyleChange,
#                 QtCore.QEvent.Type.FontChange,
#             )
#         ):
#             self.refreshSize()

#         return super().eventFilter(watched, event)

#     def resizeEvent(self, event: QtGui.QResizeEvent) -> None:
#         super().resizeEvent(event)
#         self.sizeChanged.emit()

#     def sizeHint(self) -> QSize:
#         if self._widget is None:
#             return QSize(0, 0)

#         return self._contentSizeHint()

#     def minimumSizeHint(self) -> QSize:
#         return self._contentMinimumSize()

#     def _cleanup_ui(self) -> None:
#         self.setWidget(None)


# class AutoHideStackedWidgetOld(QtWidgets.QStackedWidget):
#     """stacked widget that automatically hides itself if no widget is set"""

#     widgetChanged = QtCore.Signal()
#     sizeChanged = QtCore.Signal()

#     def __init__(self, widget: QWidget = None, data=None, name: str = None, parent=None):
#         super().__init__(parent=parent)
#         self._widget = widget
#         self.data = data
#         self._name = name
#         if name:
#             self.setObjectName(name)

#         if widget is not None:
#             self.addWidget(widget)
#         # prevent style sheet propagation
#         self.setStyleSheet("QWidget { background: transparent; }")

#     def widget(self):
#         return self._widget

#     def setWidget(self, widget: QWidget):
#         if self._widget is not None and widget != self._widget:
#             # delete the old widget
#             self.removeWidget(self._widget)
#             gremlin.util.delete_widget(self._widget)

#         # set the new widget
#         self._widget = widget
#         if widget is not None:
#             super().addWidget(widget)
#             self.setCurrentWidget(widget)
#             height = widget.sizeHint().height()
#             self.setFixedHeight(height)
#         else:
#             self.setFixedHeight(0)  # hide
#         self.widgetChanged.emit()

#     def layout(self):
#         if not self._widget:
#             # create a container for the widgets to get a layout
#             self._widget = QWidget()
#             QtWidgets.QVBoxLayout(self._widget)
#         if self._widget is not None:
#             return self._widget.layout()

#     def _cleanup_ui(self):
#         self.setWidget(None)

#     def hasWidget(self):
#         return self._widget is not None

#     def resizeEvent(self, event):
#         super().resizeEvent(event)
#         self.sizeChanged.emit()

#     def sizeHint(self):
#         if not self._widget:
#             # hide if no content
#             # syslog.info(f"{self.data}: AutoHideStackedWidget has no widget, returning QSize(0, 0)")
#             return QSize(0, 0)
#         hint = super().sizeHint()
#         # syslog.info(f"{self.data}: AutoHideStackedWidget has widget, returning {hint}")
#         return hint

#     def minimumSizeHint(self):
#         if not self._widget:
#             # hide if no content
#             return QSize(0, 0)
#         return super().minimumSizeHint()


class AutohideContainer(QtWidgets.QWidget):
    """autohide container widget - shows its content if set, otherwise hides the widget"""

    def __init__(self, widget: QtWidgets.QWidget = None, name: str | None = None, parent=None):
        super().__init__(parent=parent)
        self._content_widget = None
        self._main_layout = QtWidgets.QVBoxLayout(self)
        self._main_layout.setContentsMargins(0, 0, 0, 0)
        if name:
            self.setObjectName(name)
        if widget is not None:
            self.setContent(widget)

    def setWidget(self, widget: QtWidgets.QWidget):
        self.setContent(widget)

    def widget(self):
        """gets the content widget"""
        return self._content_widget

    def setContent(self, widget: QtWidgets.QWidget):
        if self._content_widget is not None:
            self._main_layout.removeWidget(self._content_widget)
            gremlin.util.delete_widget(self._content_widget)
        self._content_widget = widget
        if widget is not None:
            self._main_layout.addWidget(widget)
            self.setFixedHeight(widget.sizeHint().height())
        else:
            self.setFixedHeight(0)  # hide
        self.updateGeometry()

    def sizeHint(self):
        hint = super().sizeHint()
        if self._content_widget is None:
            hint.setHeight(0)
        return hint


class AutohideContainerIdWidget(AutohideContainer):
    """shows content based on the container id configuration property"""

    def __init__(self, widget: QtWidgets.QWidget = None, name: str | None = None, parent=None):
        super().__init__(widget=widget, name=name, parent=parent)
        config = gremlin.config.Configuration()
        config.changed.connect(self._config_changed)
        self._config_changed_ui()  # set initial visibility based on current config

    def _config_changed(self, filter, value):
        if filter == "show_container_id":
            import gremlin.util

            gremlin.util.invokeUiMethod(self._config_changed_ui)

    def _config_changed_ui(self):
        if gremlin.config.Configuration().show_container_id:
            self.setVisible(True)
        else:
            self.setVisible(False)


class AutoHideIconTextWidget(QtWidgets.QStackedWidget):
    """autohide label widget - shows a label if text is set, otherwise hides the widget"""

    def __init__(
        self,
        text: str | None = None,
        icon: QtGui.QIcon = None,
        size: int = 16,
        style: str | None = None,
        tooltip: str | None = None,
        data=None,
        parent=None,
    ):
        super().__init__(parent=parent)
        self.data = data
        self._text = text
        self._icon = icon
        self._size = size
        self._css = style
        self._tooltip = tooltip
        self._visible = True  # override for visibility flag
        widget = QtWidgets.QLabel(text)
        if self._css is not None:
            widget.setStyleSheet(self._css)
        if icon is not None:
            widget.setPixmap(icon.pixmap(self._size, self._size))
        if tooltip is not None:
            widget.setToolTip(tooltip)
        self.addWidget(widget)
        self._widget = widget
        self._update()

    def setVisible(self, visible: bool):
        self._visible = visible
        self._update()

    def _update(self):
        height = 0
        if self._visible and (self._text or self._icon):
            height = max(height, self._widget.sizeHint().height())
        self.setFixedHeight(height)

    def text(self):
        return self._widget.text() if self._widget is not None else None

    def setText(self, text: str, icon: QtGui.QIcon = None, size: int = 16, style: str | None = None):
        self._text = text
        self._icon = icon
        self._size = size
        self._css = style
        self._widget.setStyleSheet(style)
        self._widget.setText(text)
        if icon:
            self.setIcon(icon)
        else:
            self._update()

    def setIcon(self, icon: QtGui.QIcon):
        if icon:
            self._icon = icon
            if icon:
                self._widget.setPixmap(icon.pixmap(self._size, self._size))
            else:
                self._widget.setPixmap(None)
            self._update()

    def setTooltip(self, tooltip: str):
        self._tooltip = tooltip
        if self._widget is not None:
            self._widget.setToolTip(tooltip)

    def setStyleSheet(self, style: str):
        self._css = style
        if self._widget is not None:
            self._widget.setStyleSheet(style)

    def setIconSize(self, size: int):
        self._size = size
        if self._icon is not None:
            self._widget.setPixmap(self._icon.pixmap(self._size, self._size))
        self._update()


class QScrollLayout(QtWidgets.QLayout):
    """custom layout for scroll layouts that fills the scroll area width and positions items at the correct height as a workaround to QT not positioning items correctly"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._items = []

    def __del__(self):
        """cleanup"""
        while self._items:
            item = self.takeAt(0)
            if item:
                del item

    def addItem(self, item):
        self._items.append(item)

    def count(self):
        return len(self._items)

    def itemAt(self, index):
        if 0 <= index < len(self._items):
            return self._items[index]
        return None

    def takeAt(self, index):
        if 0 <= index < len(self._items):
            return self._items.pop(index)
        return None

    def setGeometry(self, rect):
        """compute the geometry of the layout and set the geometry of each item"""
        if self._items:
            # mx = self.contentsMargins().left()
            # mr = self.contentsMargins().right()
            x = rect.x()  # + mx
            y = rect.y()
            rw = rect.width()  # fill the available width
            height = 0
            for index, item in enumerate(self._items):
                hint = item.sizeHint()
                h = hint.height()
                w = hint.width()  # + mx + mr  # use the hint width for the item
                w = max(w, rw)  # minimum width
                item_rect = QtCore.QRect(x, y, w, h)
                item.setGeometry(item_rect)
                # syslog.info(f"QScrollLayout: setting geometry for item [{index}] to {item_rect} rw: {rw}")
                height += h
                y += h
            rect.setHeight(height)  # update the height of the rect to fit all items
        super().setGeometry(rect)

    def _get_total_height(self):
        total_height = 0
        for item in self._items:
            hint = item.sizeHint()
            total_height += hint.height()
        return total_height

    def sizeHint(self):
        if not self._items:
            return QSize(0, 0)
        width = 0
        height = 0
        for item in self._items:
            hint = item.sizeHint()
            width = max(width, hint.width())
            height += hint.height()

        # syslog.info(f"QScrollLayout: sizeHint: width={width}, height={height} for {len(self._items)} items")
        return QSize(width, height)

    def minimumSize(self):
        if not self._items:
            return QSize(0, 0)
        width = 0
        height = 0
        for item in self._items:
            hint = item.minimumSize()
            width = max(width, hint.width())
            height += hint.height()
        return QSize(width, height)


class GexAppStyle(QProxyStyle):
    def __init__(self):
        # Force the proxy base to use the "Fusion" style layout
        fusion_base = QStyleFactory.create("fusion")
        super().__init__(fusion_base)

    def drawComplexControl(self, control, option, painter, widget=None):
        # Target only toolbar buttons (QToolButton)
        # Check if the button is currently being pressed down
        if control == QStyle.ComplexControl.CC_ToolButton and option.state & QStyle.StateFlag.State_Sunken:
            painter.save()
            painter.translate(1, 1)  # offset button on press
            super().drawComplexControl(control, option, painter, widget)
            painter.restore()
            return

        # default style
        super().drawComplexControl(control, option, painter, widget)


class QInteractWidget(QtWidgets.QWidget):
    """interact widget"""

    interacted = QtCore.Signal(Interactions)

    def __init__(
        self,
        index: int = 0,
        max_index: int = 0,
        data: Any = None,
        size: int = 24,
        allowed_interactions: list[Interactions] | None = None,
        callback: Callable[[Interactions, int, Any], None] | None = None,
        auto_disable: bool = False,
        parent=None,
    ):
        """
        Initialize the interact widget.

        :param index: the current index of the item
        :param max_index: the maximum number of items
        :param data: the associated data for the item
        :param size: the size of the interaction buttons
        :param allowed_interactions: the list of allowed interactions
        :param callback: the callback function to handle interactions, handler parameters include the interaction clicked, the index, and whatever data was passed to the control (Interactions, index: int, data : Any)
        :param parent: the parent widget
        """
        super().__init__(parent)

        self._index = index  # current index of the item
        self._max_index = max_index  # max number of items
        self._interactions = allowed_interactions
        self._interact_callback = callback
        self.data = data
        self._auto_disable = auto_disable

        self.main_layout = QtWidgets.QVBoxLayout(self)
        self.remove_widget = None
        self.step_up_widget = None
        self.step_down_widget = None
        self.step_top_widget = None
        self.step_bottom_widget = None

        widgets = []

        if self._interactions is None or Interactions.Delete in self._interactions:
            self.remove_widget = Buttons.getDeleteWidget(callback=self._handle_delete_step, data=data)
            self.remove_widget.setFixedSize(size, size)
            widgets.append(self.remove_widget)

        if self._interactions is None or Interactions.Up in self._interactions:
            self.step_up_widget = Buttons.getMoveUpWidget(callback=self._handle_move_step_up, data=data)
            self.step_up_widget.setFixedSize(size, size)
            widgets.append(self.step_up_widget)

        if self._interactions is None or Interactions.Down in self._interactions:
            self.step_down_widget = Buttons.getMoveDownWidget(callback=self._handle_move_step_down, data=data)
            self.step_down_widget.setFixedSize(size, size)
            widgets.append(self.step_down_widget)

        if self._interactions is None or Interactions.Top in self._interactions:
            self.step_top_widget = Buttons.getMoveTopWidget(callback=self._handle_move_step_top, data=data)
            self.step_top_widget.setFixedSize(size, size)
            widgets.append(self.step_top_widget)

        if self._interactions is None or Interactions.Bottom in self._interactions:
            self.step_bottom_widget = Buttons.getMoveBottomWidget(callback=self._handle_move_step_bottom, data=data)
            self.step_bottom_widget.setFixedSize(size, size)
            widgets.append(self.step_bottom_widget)

        move_container = getHContainer(widgets, widget_only=True)

        widget = getVContainer([move_container], widget_only=True)
        self.has_edit_controls = len(widgets) > 0

        self.main_layout.addWidget(widget)

        self._update_buttons()  # update button state based on index

    @property
    def deleteEnabled(self) -> bool:
        """Return whether the delete button is enabled."""
        if self.remove_widget:
            return self.remove_widget.isEnabled()
        return False

    @deleteEnabled.setter
    def deleteEnabled(self, value: bool):
        if self.remove_widget:
            self.remove_widget.setEnabled(value)

    def updateIndex(self, index: int = 0, max_index: int = 0):
        self._index = index
        self._max_index = max_index
        self._update_buttons()

    def _update_buttons(self) -> None:
        """Update the enabled state of the move buttons based on the current index and max index."""
        if not self._auto_disable:
            # do not manage button states automatically
            return
        self.setEnabled(self._index > 0 or self._index < self._max_index - 1)
        if self.step_up_widget:
            self.step_up_widget.setEnabled(self._index > 0)
        if self.step_down_widget:
            self.step_down_widget.setEnabled(self._index < self._max_index - 1)
        if self.step_top_widget:
            self.step_top_widget.setEnabled(self._index > 0)
        if self.step_bottom_widget:
            self.step_bottom_widget.setEnabled(self._index < self._max_index - 1)

    def _handle_delete_step(self):
        self.interacted.emit(Interactions.Delete)
        if self._interact_callback:
            self._interact_callback(Interactions.Delete, self._index, self.data)

    def _handle_move_step_up(self):
        self.interacted.emit(Interactions.Up)
        if self._interact_callback:
            self._interact_callback(Interactions.Up, self._index, self.data)

    def _handle_move_step_down(self):
        self.interacted.emit(Interactions.Down)
        if self._interact_callback:
            self._interact_callback(Interactions.Down, self._index, self.data)

    def _handle_move_step_top(self):
        self.interacted.emit(Interactions.Top)
        if self._interact_callback:
            self._interact_callback(Interactions.Top, self._index, self.data)

    def _handle_move_step_bottom(self):
        self.interacted.emit(Interactions.Bottom)
        if self._interact_callback:
            self._interact_callback(Interactions.Bottom, self._index, self.data)

    # def changeEvent(self, event):
    #     if event.type() == QtCore.QEvent.Type.EnabledChange:
    #         if not self.isEnabled():
    #             syslog.info("Widget was disabled!")
    #         else:
    #             syslog.info("Widget was enabled!")
    #     super().changeEvent(event)


class QStepTile(QtWidgets.QWidget):
    """step title widget"""

    def __init__(
        self,
        label: str | None = None,
        icon=None,
        font_size=14,
        foreground_color=None,
        background_color=None,
        padding: int = 4,
        parent=None,
    ):
        super().__init__(parent)
        self.main_layout = QtWidgets.QVBoxLayout(self)
        self.main_layout.setContentsMargins(0, 0, 0, 0)
        self.setStyleSheet(
            Color().cssTitleBox(
                fontSize=font_size,
                foreground_color=foreground_color,
                background_color=background_color,
                padding=padding,
            )
        )
        if icon:
            self.icon_label = QIconLabel(icon, icon_size=16, text=label)
            self.main_layout.addWidget(self.icon_label)
        else:
            if label:
                self.label = QtWidgets.QLabel(label)
                self.main_layout.addWidget(self.label)

    def setText(self, text: str):
        if hasattr(self, "label"):
            self.label.setText(text)
        elif hasattr(self, "icon_label"):
            self.icon_label.setText(text)


class QScrollAreaResizeCallback(QtWidgets.QScrollArea):
    """scroll area widget that reports its size when the current widget changes"""

    def __init__(self, callback: Callable[[QtCore.QSize, QtCore.QSize], None] | None = None, parent=None):
        super().__init__(parent)
        self._resize_callback = callback

    def resizeEvent(self, event: QtGui.QResizeEvent):
        super().resizeEvent(event)
        if self._resize_callback:
            self._resize_callback(event.oldSize(), event.size())


class QAutoResizeStackedWidget(QtWidgets.QStackedWidget):
    """stacked widget that automatically resizes based on the current widget (not the largest widget)"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.currentChanged.connect(self.update_sizes)

    def addWidget(self, widget):
        # Default new widgets to Ignored until they are displayed
        widget.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Ignored)
        return super().addWidget(widget)

    def update_sizes(self, index):
        for i in range(self.count()):
            page = self.widget(i)
            if i == index:
                # Restore standard sizing for the active page
                page.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Preferred)
            else:
                # Force the layout engine to completely ignore hidden pages
                page.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Ignored)

        if self.currentWidget():
            self.currentWidget().adjustSize()
        self.adjustSize()

        # tell parent to adjust
        parent = self.parentWidget()
        if parent and hasattr(parent, "adjustSize"):
            parent.adjustSize()

    def sizeHint(self):
        # Dictate layout space solely based on the visible widget
        if self.currentWidget():
            return self.currentWidget().sizeHint()
        return super().sizeHint()

    def minimumSizeHint(self):
        # Override minimum space so the widget can shrink down
        if self.currentWidget():
            return self.currentWidget().minimumSizeHint()
        return super().minimumSizeHint()


class QSideBarContainer(QWidget):
    """A custom widget that features a colored vertical bar on its left side."""

    def __init__(self, widget=None, bar_width=5, bar_color=None, left_margin=8, spacing=8, parent=None):
        """constructor
        :param widget: The main content widget to be placed inside the sidebar container.
        :param bar_width: The width of the vertical bar on the left side.
        :param bar_color: The color of the vertical bar.
        :param left_margin: The left margin for the content area.
        :param parent: The parent widget of this container.
        """
        super().__init__(parent)

        if bar_color is None:
            bar_color = Color().selectColor()

        # Main horizontal layout to place the bar and content side-by-side
        self.main_layout = QHBoxLayout(self)
        self.main_layout.setContentsMargins(0, 0, 0, 0)
        self.main_layout.setSpacing(spacing)

        self.left_margin_bar = QWidget()
        self.left_margin_bar.setFixedWidth(left_margin)

        # 1. Create and style the vertical bar
        self.vertical_bar = QWidget()
        bar_width = max(bar_width, 2)  # Ensure the bar has a minimum width of 2 pixels
        self.vertical_bar.setFixedWidth(bar_width)
        css = f"background-color: {bar_color}; border-radius: {int(bar_width / 2)}px;"
        self.vertical_bar.setStyleSheet(css)

        # 2. Create the container for user content
        self.content_widget = QWidget()
        self.content_layout = QVBoxLayout(self.content_widget)
        self.content_layout.setContentsMargins(0, 0, 0, 0)

        self.main_layout.addWidget(self.left_margin_bar)
        self.main_layout.addWidget(self.vertical_bar)
        self.main_layout.addWidget(self.content_widget)

        if widget is not None:
            self.add_widget(widget)

    def add_widget(self, widget):
        """Helper method to add widgets to the internal content area."""
        self.content_layout.addWidget(widget)

    def addWidget(self, widget):
        """Helper method to add widgets to the internal content area."""
        self.content_layout.addWidget(widget)

    def set_layout(self, layout):
        """Helper method to set a custom layout for the internal content area."""
        # Clear default layout if replacing
        if self.content_widget.layout():
            QWidget().setLayout(self.content_widget.layout())
        self.content_widget.setLayout(layout)


class QKeyboardKeysWidget(QWidget):
    """widget that displays keyboard keys"""

    def __init__(self, keys: list[gremlin.keyboard.Key] | None = None, parent=None):
        super().__init__(parent)
        self.layout = QHBoxLayout(self)
        self.layout.setContentsMargins(0, 0, 0, 0)
        self._widget_map = {}  # list of widgets in the container
        self.keys = keys if keys is not None else []
        self._update_keys_ui()

    def setKeys(self, keys: list[gremlin.keyboard.Key]):
        self.keys = keys if keys is not None else []
        self._update_keys()

    def _update_keys(self):
        gremlin.util.InvokeUiMethod(self._update_keys_ui)

    def _update_keys_ui(self):
        if not hasattr(self, "_widget_map"):
            self._widget_map = {}
        for widget in self._widget_map.values():
            self.layout.removeWidget(widget)
            gremlin.util.delete_widget(widget)
        self._widget_map.clear()

        key_list = self.keys
        if not key_list:
            widget = QtWidgets.QLabel("(no keys selected)")
            self.layout.addWidget(widget)
            self._widget_map["no_keys"] = widget
            return

        # visual display should be sorted
        from gremlin.ui.virtual_keyboard import QKeyWidget

        gremlin.keyboard.sort_keys(key_list)
        for key in key_list:
            if not key.name:
                continue
            widget = QKeyWidget()
            icon = gremlin.keyboard.KeyMap.icon(key)
            name = gremlin.keyboard.KeyMap.get_name(key)
            tooltip = gremlin.keyboard.KeyMap.get_description(key, True)
            if icon:
                widget.setIcon(icon)
            if name:
                widget.setText(name)
            if tooltip:
                widget.setToolTip(tooltip)
            widget.keySize = 2
            widget.autoSize = True
            widget.setFixedHeight(28)
            widget.setReadOnly(True)
            self.layout.addWidget(widget)
            self._widget_map[key] = widget


class QAudioLevelMeter(QWidget):
    """
    Vertical dBFS audio meter with:
        - current level
        - peak marker
        - VAD threshold marker
    """

    def __init__(
        self,
        parent=None,
        min_db=-60.0,
        max_db=0.0,
        warning_db=-12.0,
        clip_db=-3.0,
    ):
        super().__init__(parent)

        self.min_db = min_db
        self.max_db = max_db

        self.warning_db = warning_db
        self.clip_db = clip_db

        self._level_db = min_db
        self._peak_db = min_db
        self._threshold_db = -40.0

        self._peak_decay = 0.5

        self.setMinimumWidth(60)
        self.setMinimumHeight(160)

    @Slot(float)
    def setLevel(self, level_db):
        level_db = max(self.min_db, min(self.max_db, float(level_db)))

        self._level_db = level_db

        if level_db > self._peak_db:
            self._peak_db = level_db
        else:
            self._peak_db = max(self.min_db, self._peak_db - self._peak_decay)

        self.update()

    @Slot(float)
    def setThreshold(self, threshold_db):
        self._threshold_db = max(self.min_db, min(self.max_db, float(threshold_db)))

        self.update()

    @Slot(float, float)
    def setLevels(self, level_db, threshold_db):
        """
        Convenience method for updating both in one signal.
        """
        self._threshold_db = max(self.min_db, min(self.max_db, float(threshold_db)))

        self.setLevel(level_db)

    def resetPeak(self):
        self._peak_db = self.min_db
        self.update()

    def _db_to_y(self, db, top, height):
        normalized = (db - self.min_db) / (self.max_db - self.min_db)

        normalized = max(0.0, min(1.0, normalized))

        return top + height * (1.0 - normalized)

    def paintEvent(self, event):
        painter = QPainter(self)

        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        rect = self.rect()

        label_width = 34

        meter_left = 4
        meter_top = 6
        meter_bottom = 6

        meter_width = rect.width() - label_width - meter_left - 4

        meter_height = rect.height() - meter_top - meter_bottom

        meter_right = meter_left + meter_width

        painter.fillRect(rect, self.palette().window())

        painter.fillRect(meter_left, meter_top, meter_width, meter_height, QColor(30, 30, 30))

        # Current level
        level_y = self._db_to_y(self._level_db, meter_top, meter_height)

        bottom_y = self._db_to_y(self.min_db, meter_top, meter_height)

        level_height = bottom_y - level_y

        if self._level_db >= self.clip_db:
            color = QColor(220, 60, 60)

        elif self._level_db >= self.warning_db:
            color = QColor(230, 190, 40)

        else:
            color = QColor(60, 200, 90)

        painter.fillRect(meter_left + 2, int(level_y), meter_width - 4, int(level_height), color)

        # VAD threshold marker
        threshold_y = self._db_to_y(self._threshold_db, meter_top, meter_height)

        threshold_pen = QPen(
            QColor(80, 170, 255),
            2,
            Qt.PenStyle.DashLine,
        )

        painter.setPen(threshold_pen)

        painter.drawLine(
            meter_left,
            int(threshold_y),
            meter_right,
            int(threshold_y),
        )

        # Peak marker
        peak_y = self._db_to_y(self._peak_db, meter_top, meter_height)

        painter.setPen(QPen(QColor(245, 245, 245), 2))

        painter.drawLine(meter_left + 1, int(peak_y), meter_right - 1, int(peak_y))

        # Border
        painter.setPen(QColor(100, 100, 100))

        painter.drawRect(meter_left, meter_top, meter_width, meter_height)

        # dB scale
        painter.setFont(QFont(painter.font().family(), 8))

        painter.setPen(self.palette().text().color())

        scale_values = [
            0,
            -6,
            -12,
            -18,
            -24,
            -36,
            -48,
            -60,
        ]

        for db in scale_values:
            if not (self.min_db <= db <= self.max_db):
                continue

            y = self._db_to_y(db, meter_top, meter_height)

            painter.drawLine(meter_right + 2, int(y), meter_right + 5, int(y))

            painter.drawText(meter_right + 7, int(y + 4), f"{db}")


class QVolumeKnob(QWidget):
    """A painted 0\u2013100 volume knob

    Controls:
      * Drag up/down or left/right to adjust.
      * Use the mouse wheel or arrow/Page Up/Page Down keys.
      * Double-click or press M to toggle mute.
      * Press Home/End for minimum/maximum.

    """

    valueChanged = QtCore.Signal(int)
    mutedChanged = QtCore.Signal(bool)

    _START_ANGLE = 225.0
    _SWEEP_ANGLE = 270.0

    def __init__(self, value: float = 50, callback: Callable[[int], None] | None = None, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._value = value
        self._muted = False
        self._saved_value = self._value
        self._drag_origin = QPointF()
        self._drag_value = self._value
        self._dragging = False
        self._step = 2
        self._drag_pixels_per_full_range = 180.0

        self.setMinimumSize(110, 130)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip("Drag or scroll to change volume; double-click to mute")
        self._callback = callback

    def value(self) -> int:
        return self._value

    def setValue(self, value: int) -> None:
        value = max(0, min(100, int(value)))
        value_changed = value != self._value
        mute_changed = self._muted

        self._value = value
        self._muted = False
        if value > 0:
            self._saved_value = value

        if value_changed:
            self.valueChanged.emit(value)
        if mute_changed:
            self.mutedChanged.emit(False)
        if value_changed or mute_changed:
            self.update()
        if self._callback and (value_changed or mute_changed):
            self._callback(self._value)

    def isMuted(self) -> bool:
        return self._muted

    def setMuted(self, muted: bool) -> None:
        muted = bool(muted)
        if muted == self._muted:
            return
        if muted and self._value > 0:
            self._saved_value = self._value
        self._muted = muted
        self.mutedChanged.emit(muted)
        self.update()

    def toggleMuted(self) -> None:
        self.setMuted(not self._muted)

    def step(self) -> int:
        return self._step

    def setStep(self, step: int) -> None:
        self._step = max(1, int(step))

    def effectiveValue(self) -> int:
        """Return the audible volume (zero while muted)."""
        return 0 if self._muted else self._value

    def sizeHint(self):
        from PySide6.QtCore import QSize

        return QSize(150, 170)

    def paintEvent(self, event) -> None:
        del event
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        side = min(self.width() - 20, self.height() - 42)
        side = max(20, side)
        knob = QRectF((self.width() - side) / 2, 10, side, side)
        center = knob.center()
        radius = side / 2
        ring = QRectF(center.x() - radius * 0.82, center.y() - radius * 0.82, radius * 1.64, radius * 1.64)

        # Outer body and subtle inner face.
        painter.setPen(QPen(QColor("#111827"), max(2.0, side * 0.025)))
        painter.setBrush(QColor("#252c38"))
        painter.drawEllipse(knob)
        inner = knob.adjusted(side * 0.08, side * 0.08, -side * 0.08, -side * 0.08)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor("#303947"))
        painter.drawEllipse(inner)

        # Background and active arcs. Qt's angles are counter-clockwise.
        arc_pen = QPen(QColor("#566171"), max(4.0, side * 0.055), Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
        painter.setPen(arc_pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawArc(ring, -45 * 16, int(-self._SWEEP_ANGLE * 16))

        shown_value = self.effectiveValue()
        active_color = QColor("#77808c") if self._muted else QColor("#35c6f4")
        painter.setPen(QPen(active_color, arc_pen.widthF(), Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        painter.drawArc(ring, -45 * 16, int(-self._SWEEP_ANGLE * shown_value / 100 * 16))

        # Indicator line.
        angle = math.radians(self._START_ANGLE - self._SWEEP_ANGLE * shown_value / 100)
        line_start = QPointF(center.x() + math.cos(angle) * radius * 0.23, center.y() - math.sin(angle) * radius * 0.23)
        line_end = QPointF(center.x() + math.cos(angle) * radius * 0.58, center.y() - math.sin(angle) * radius * 0.58)
        painter.setPen(QPen(active_color, max(3.0, side * 0.04), Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        painter.drawLine(line_start, line_end)

        text = "MUTED" if self._muted else f"{self._value}%"
        painter.setPen(QColor("#e8edf4"))
        font = painter.font()
        font.setBold(True)
        font.setPixelSize(max(12, int(side * 0.13)))
        painter.setFont(font)
        metrics = QFontMetrics(font)
        text_rect = QRectF(0, knob.bottom() + 7, self.width(), metrics.height() + 4)
        painter.drawText(text_rect, Qt.AlignmentFlag.AlignCenter, text)

        if self.hasFocus():
            painter.setPen(QPen(QColor("#9be4fb"), 1.5, Qt.PenStyle.DashLine))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRoundedRect(self.rect().adjusted(2, 2, -2, -2), 6, 6)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._dragging = True
            self._drag_origin = event.position()
            self._drag_value = self._value
            self.setFocus()
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if self._dragging:
            delta = (self._drag_origin.y() - event.position().y()) + (event.position().x() - self._drag_origin.x())
            value = self._drag_value + round(delta * 100 / self._drag_pixels_per_full_range)
            self.setValue(value)
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton and self._dragging:
            self._dragging = False
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self.toggleMuted()
            event.accept()
            return
        super().mouseDoubleClickEvent(event)

    def wheelEvent(self, event: QWheelEvent) -> None:
        degrees = event.angleDelta().y() / 120
        if degrees:
            self.setValue(self._value + round(degrees * self._step))
            event.accept()
            return
        super().wheelEvent(event)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        key = event.key()
        if key in (Qt.Key.Key_Up, Qt.Key.Key_Right):
            self.setValue(self._value + self._step)
        elif key in (Qt.Key.Key_Down, Qt.Key.Key_Left):
            self.setValue(self._value - self._step)
        elif key == Qt.Key.Key_PageUp:
            self.setValue(self._value + 10)
        elif key == Qt.Key.Key_PageDown:
            self.setValue(self._value - 10)
        elif key == Qt.Key.Key_Home:
            self.setValue(0)
        elif key == Qt.Key.Key_End:
            self.setValue(100)
        elif key == Qt.Key.Key_M:
            self.toggleMuted()
        else:
            super().keyPressEvent(event)
            return
        event.accept()


class QDataRepeaterWidget(QtWidgets.QWidget):
    def __init__(self, value: float = 0.0, decimals: int = 0, prefix: str | None = None, suffix: str | None = None, parent=None):
        super().__init__(parent)
        self._prefix = prefix
        self._suffix = suffix
        layout = QtWidgets.QHBoxLayout(self)
        self._decimals = decimals
        self._widget = QtWidgets.QLabel()
        layout.addWidget(self._widget)
        self._value = value

        border_color = Color().borderColor()

        css = f"""
            .QLabel {{
                font-size: 14px;
                border: 1px solid {border_color};
                padding: 4px;
            }}
            """
        self.setStyleSheet(css)

        self.setLayout(layout)
        self._update_value()

    def _update_value(self):
        if self._decimals > 0:
            self._widget.setText(f"{self._prefix or ''}{self._value:.{self._decimals}f}{self._suffix or ''}")
        else:
            self._widget.setText(f"{self._prefix or ''}{int(self._value)}{self._suffix or ''}")

    def setSuffix(self, suffix: str):
        self._suffix = suffix
        self._update_value()

    def setPrefix(self, prefix: str):
        self._prefix = prefix
        self._update_value()

    def setValue(self, value: float):
        self._value = value
        self._update_value()

    def value(self) -> float:
        return self._value


class FixedTabBar(QTabBar):
    """A standalone tab bar whose background is painted by its stylesheet."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("fixedTabBar")
        # The device header is renamed by Ui_Gremlin. cssTab() uses QTabBar
        # rather than the object name so icon/layout changes keep this backdrop.
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        # There is no QTabWidget pane here. Its native baseline would otherwise
        # draw native-colored lines across the themed background.
        self.setDrawBase(False)


class QTabHeader(FixedTabBar):
    """wrapper for tab bar to catch mouse events on tab bar"""

    tabMoveCompleted = QtCore.Signal(int, int)  # triggers once a tab moved has been completed
    tabChanged = QtCore.Signal(int)  # triggers when a tab is selected, aware of tab drag ops
    tabContextMenu = QtCore.Signal(int)  # triggers a context menu request (index of the tab)

    def __init__(self, parent=None):
        super().__init__(parent)

        self.installEventFilter(self)
        self._mouse_down = False
        self._to_index = None
        self._from_index = None
        self._mouse_down_index = None
        self._move_in_progress = False
        self.tabMoved.connect(self._tab_moved)

        self.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.customContextMenuRequested.connect(self._open_context_menu)

        self.setStyleSheet(Color().cssTab())

    def setTabIcon(self, index, icon):
        super().setTabIcon(index, icon)
        self._sync_header_height()

    def setIconSize(self, size):
        super().setIconSize(size)
        self._sync_header_height()

    def tabInserted(self, index):
        super().tabInserted(index)
        self._sync_header_height()

    def tabRemoved(self, index):
        super().tabRemoved(index)
        self._sync_header_height()

    def showEvent(self, event):
        super().showEvent(event)
        self._sync_header_height()

    def changeEvent(self, event):
        super().changeEvent(event)
        if event.type() in (QEvent.Type.StyleChange, QEvent.Type.FontChange):
            self._sync_header_height()

    def _sync_header_height(self):
        # An empty header has no height. When a profile populates it while its
        # parent is hidden, the surrounding layout can retain that zero-height
        # allocation even though the tabs now have valid size hints. Constrain
        # the widget itself and notify the layout when tabs, icons or fonts change.
        self.setMinimumHeight(max(0, self.sizeHint().height()))
        self.updateGeometry()

    @property
    def moveInProgress(self) -> bool:
        return self._move_in_progress or self._mouse_down

    @QtCore.Slot(int)
    def _tab_selected(self, index):
        self._current_index = index
        if not (self._move_in_progress or self._mouse_down):
            self.tabChanged.emit(index)

    @QtCore.Slot(int, int)
    def _tab_moved(self, from_index, to_index):
        self._move_in_progress = True
        self._from_index = from_index
        self._to_index = to_index

    @QtCore.Slot(QPoint)
    def _open_context_menu(self, position: QPoint):
        index = self.tabAt(position)
        if index != -1:
            self.tabContextMenu.emit(index)

    def eventFilter(self, widget, event):
        t = event.type()
        if t == QtCore.QEvent.Type.MouseButtonPress:
            self._mouse_down = True
            self._mouse_down_index = self.currentIndex()

        elif t == QtCore.QEvent.Type.MouseButtonRelease:
            self._mouse_down = False
            index = self.currentIndex()
            if self._move_in_progress:
                self._move_in_progress = False
                self.tabMoveCompleted.emit(self._from_index, self._to_index)
            elif index != self._mouse_down_index:
                # fire the tab change on release if there is a tab change
                self.tabChanged.emit(index)

        return super().eventFilter(widget, event)


class QMultiTabBar(QTabHeader):
    """A horizontal tab header that wraps up to a configurable row limit."""

    def __init__(self, parent=None):
        self._maximum_rows = 1
        self._tab_rects = {}
        self._overflow_rect = QRect()
        self._scroll_offset = 0
        self._scroll_limit = 0
        self._hover_index = -1
        self._pressed_tab = -1
        self._press_position = QPoint()
        self._drop_tab = -1
        self._scroll_buttons = []
        super().__init__(parent)
        self.setMouseTracking(True)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

        for arrow, step in ((Qt.ArrowType.LeftArrow, -1), (Qt.ArrowType.RightArrow, 1)):
            button = QtWidgets.QToolButton(self)
            button.setArrowType(arrow)
            button.setAccessibleName("Scroll tabs left" if step < 0 else "Scroll tabs right")
            button.setAutoRepeat(True)
            button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            button.clicked.connect(lambda checked=False, direction=step: self._scroll_tabs(direction))
            button.hide()
            self._scroll_buttons.append(button)
        self.currentChanged.connect(self._ensure_current_visible)

    def setMaximumRows(self, rows: int):
        rows = max(1, rows)
        if rows != self._maximum_rows:
            self._maximum_rows = rows
            self._sync_header_height()

    def sizeHint(self):
        hint = super().sizeHint()
        if self._tab_rects:
            hint.setHeight(max(rect.bottom() for rect in self._tab_rects.values()) + 1)
        return hint

    def minimumSizeHint(self):
        hint = super().minimumSizeHint()
        if self._maximum_rows > 1:
            return QSize(72, self.sizeHint().height())
        return hint

    def _sync_header_height(self):
        if self._scroll_buttons:
            self._layout_rows()
            self._ensure_current_visible(self.currentIndex())
        super()._sync_header_height()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._sync_header_height()

    def setTabText(self, index, text):
        super().setTabText(index, text)
        self._sync_header_height()

    def setTabVisible(self, index, visible):
        super().setTabVisible(index, visible)
        self._sync_header_height()

    def setCurrentIndex(self, index):
        super().setCurrentIndex(index)
        # Device selection sometimes blocks signals while setting the index.
        self._ensure_current_visible(self.currentIndex())

    def _layout_rows(self):
        self._tab_rects.clear()
        self._overflow_rect = QRect()
        self._scroll_limit = 0
        for button in self._scroll_buttons:
            button.hide()

        width = max(1, self.width())
        if self._maximum_rows > 1:
            sizes = [(index, self.tabSizeHint(index)) for index in range(self.count()) if self.isTabVisible(index)]
            if len(sizes) > 1 and sum(size.width() for _, size in sizes) > width:
                self._position_rows(sizes, width)

        # In one row, Qt handles its own painting, interaction and overflow.
        super().setUsesScrollButtons(not self._tab_rects)
        self._set_scroll_offset(self._scroll_offset)

    def _position_rows(self, sizes, width):
        row_height = max(size.height() for _, size in sizes)
        rows = [[]]
        row_width = 0
        for index, size in sizes:
            tab_width = min(width, size.width())
            if row_width and row_width + tab_width > width and len(rows) < self._maximum_rows:
                rows.append([])
                row_width = 0
            rows[-1].append((index, tab_width))
            row_width += tab_width

        if row_width > width:
            button_width = min(
                self.style().pixelMetric(QStyle.PixelMetric.PM_TabBarScrollButtonWidth, None, self),
                width // 3,
            )
            available = width - 2 * button_width
            top = (len(rows) - 1) * row_height
            self._overflow_rect = QRect(0, top, available, row_height)
            rows[-1] = [(index, min(available, tab_width)) for index, tab_width in rows[-1]]
            self._scroll_limit = sum(tab_width for _, tab_width in rows[-1]) - available
            for position, button in enumerate(self._scroll_buttons):
                button.setGeometry(available + position * button_width, top, button_width, row_height)
                button.show()
                button.raise_()

        for row, tabs in enumerate(rows):
            left = 0
            for index, tab_width in tabs:
                self._tab_rects[index] = QRect(left, row * row_height, tab_width, row_height)
                left += tab_width

    def _set_scroll_offset(self, offset):
        self._scroll_offset = max(0, min(offset, self._scroll_limit))
        self._scroll_buttons[0].setEnabled(self._scroll_offset > 0)
        self._scroll_buttons[1].setEnabled(self._scroll_offset < self._scroll_limit)
        self.update()

    def _scroll_tabs(self, direction):
        distance = max(1, self._overflow_rect.width() // 2)
        self._set_scroll_offset(self._scroll_offset + direction * distance)

    def _ensure_current_visible(self, index):
        rect = self._tab_rects.get(index)
        if rect is not None and self._scroll_limit and rect.top() == self._overflow_rect.top():
            left = rect.left()
            right = rect.right() - self._overflow_rect.width() + 1
            self._set_scroll_offset(min(left, max(right, self._scroll_offset)))

    def _tab_clip(self, rect):
        if self._scroll_limit and rect.top() == self._overflow_rect.top():
            return self._overflow_rect
        return self.rect()

    def tabRect(self, index):
        if not self._tab_rects:
            return super().tabRect(index)
        rect = self._tab_rects.get(index, QRect())
        if self._scroll_limit and rect.top() == self._overflow_rect.top():
            return rect.translated(-self._scroll_offset, 0)
        return QRect(rect)

    def tabAt(self, position):
        if not self._tab_rects:
            return super().tabAt(position)
        for index in self._tab_rects:
            rect = self.tabRect(index)
            if rect.contains(position) and self._tab_clip(rect).contains(position):
                return index
        return -1

    def paintEvent(self, event):
        if not self._tab_rects:
            super().paintEvent(event)
            return

        painter = QtWidgets.QStylePainter(self)
        indexes = list(self._tab_rects)
        current = self.currentIndex()
        if current in self._tab_rects:
            indexes.remove(current)
            indexes.append(current)
        for index in indexes:
            option = QtWidgets.QStyleOptionTab()
            self.initStyleOption(option, index)
            option.rect = self.tabRect(index)
            option.state &= ~QStyle.StateFlag.State_MouseOver
            if index == self._hover_index:
                option.state |= QStyle.StateFlag.State_MouseOver
            option.position = QtWidgets.QStyleOptionTab.TabPosition.OnlyOneTab
            option.selectedPosition = QtWidgets.QStyleOptionTab.SelectedPosition.NotAdjacent
            option.text = self.tabText(index)
            text_rect = self.style().subElementRect(QStyle.SubElement.SE_TabBarTabText, option, self)
            option.text = option.fontMetrics.elidedText(option.text, Qt.TextElideMode.ElideRight, text_rect.width())
            painter.save()
            painter.setClipRect(self._tab_clip(option.rect))
            painter.drawControl(QStyle.ControlElement.CE_TabBarTab, option)
            if index == self._drop_tab:
                x = option.rect.left() if index < self._pressed_tab else option.rect.right()
                painter.fillRect(QRect(x, option.rect.top(), 2, option.rect.height()), self.palette().highlight())
            painter.restore()
        painter.end()

    def eventFilter(self, widget, event):
        if self._tab_rects and event.type() in (QEvent.Type.MouseButtonPress, QEvent.Type.MouseButtonRelease):
            return False  # Wrapped tabs manage their own selection and drag coordinates.
        return super().eventFilter(widget, event)

    def mousePressEvent(self, event):
        if not self._tab_rects:
            super().mousePressEvent(event)
            return
        index = self.tabAt(event.position().toPoint())
        self.tabBarClicked.emit(index)
        if event.button() == Qt.MouseButton.LeftButton and index >= 0 and self.isTabEnabled(index):
            self._mouse_down = True
            self._pressed_tab = index
            self._press_position = event.position().toPoint()
            self._mouse_down_index = self.currentIndex()
            self.setFocus(Qt.FocusReason.MouseFocusReason)

    def mouseDoubleClickEvent(self, event):
        if not self._tab_rects:
            super().mouseDoubleClickEvent(event)
            return
        self.tabBarDoubleClicked.emit(self.tabAt(event.position().toPoint()))
        self.mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if not self._tab_rects:
            super().mouseMoveEvent(event)
            return
        position = event.position().toPoint()
        self._hover_index = self.tabAt(position)
        distance = (position - self._press_position).manhattanLength()
        dragging = self._mouse_down and self.isMovable() and distance >= QtWidgets.QApplication.startDragDistance()
        self._drop_tab = self._hover_index if dragging and self._hover_index != self._pressed_tab else -1
        self.update()

    def mouseReleaseEvent(self, event):
        if self._pressed_tab < 0:
            if not self._tab_rects:
                super().mouseReleaseEvent(event)
            return
        if event.button() != Qt.MouseButton.LeftButton:
            return

        source, target = self._pressed_tab, self._drop_tab
        released_tab = self.tabAt(event.position().toPoint())
        self._pressed_tab = self._drop_tab = -1
        moved = target >= 0 and released_tab == target
        if moved or released_tab == source:
            self.setCurrentIndex(source)
        if moved:
            self.moveTab(source, target)
            self._sync_header_height()
        self._mouse_down = self._move_in_progress = False
        if moved:
            self.tabMoveCompleted.emit(source, target)
        elif self.currentIndex() != self._mouse_down_index:
            self.tabChanged.emit(self.currentIndex())
        self.update()

    def leaveEvent(self, event):
        self._hover_index = self._drop_tab = -1
        self.update()
        super().leaveEvent(event)

    def event(self, event):
        if event.type() == QEvent.Type.ToolTip and self._tab_rects:
            index = self.tabAt(event.pos())
            text = (self.tabToolTip(index) or self.tabText(index)) if index >= 0 else ""
            if text:
                QtWidgets.QToolTip.showText(event.globalPos(), text, self)
            else:
                QtWidgets.QToolTip.hideText()
            return True
        return super().event(event)


def AutoSize(widgets):
    """Match widget widths, with a style-aware Cancel minimum for push button rows."""
    if not isinstance(widgets, (list, tuple)):
        return
    widgets = [widget for widget in widgets if widget is not None and Shiboken.isValid(widget)]
    if not widgets:
        return

    width = max(max(widget.sizeHint().width(), widget.minimumWidth()) for widget in widgets)
    button_row = all(isinstance(widget, QtWidgets.QPushButton) and widget.text() for widget in widgets)
    if button_row:
        cancel_text = QtCore.QCoreApplication.translate("QPlatformTheme", "Cancel")
        for button in widgets:
            option = QtWidgets.QStyleOptionButton()
            button.initStyleOption(option)
            option.text = cancel_text
            option.icon = QtGui.QIcon()
            text_size = option.fontMetrics.size(QtCore.Qt.TextFlag.TextShowMnemonic, cancel_text)
            cancel_size = button.style().sizeFromContents(
                QtWidgets.QStyle.ContentsType.CT_PushButton, option, text_size, button
            )
            width = max(width, cancel_size.width())

    for widget in widgets:
        widget.setMinimumWidth(width)
        if button_row:
            policy = widget.sizePolicy()
            policy.setHorizontalPolicy(QtWidgets.QSizePolicy.Policy.Fixed)
            widget.setSizePolicy(policy)


class QDataDialogButtonBox(QtWidgets.QDialogButtonBox):
    """Qt dialog roles and keyboard defaults with shared button sizing."""

    def showEvent(self, event):
        super().showEvent(event)
        AutoSize(self.buttons())


class QEnabledWidget(QDataPushButton):
    """a widget that displays a status"""

    def __init__(
        self,
        label: str | None = None,
        enabled=True,
        tooltip: str | None = None,
        data=None,
        callback: Callable | None = None,
        callbackEx: Callable | None = None,
        parent=None,
    ):
        super().__init__(text=label, data=data, tooltip=tooltip, callback=callback, callbackEx=callbackEx, parent=parent)
        self._enabled = enabled
        self._update_icon()

    def setEnabled(self, enabled: bool):
        self._enabled = enabled
        self._update_icon()

    def _update_icon(self):
        if self._enabled:
            self.setIcon(Icons.validIcon())
        else:
            self.setIcon(Icons.invalidIcon())


class QFailoverWidget(QDataPushButton):
    """Show virtual output failover and provide access to profile device remapping."""

    def __init__(
        self,
        label: str = "Failover mode",
        tooltip: str = "VJOY devices shown in this selector will map to corresponding HID Maestro devices if they exist.\nThese VJOY devices are created by GEX but do not exist.",
        parent=None,
        *,
        visibility_provider: Callable[[], bool] | None = None,
    ):
        super().__init__(
            text=label,
            icon=gremlin.util.load_icon("fa5s.info-circle", qta_color="#2abd38"),
            icon_size=20,
            tooltip=f"{tooltip}\nOpen Remap Profile Devices to convert vJoy references to GEX devices.",
            clicked=self._open_device_remapper,
            parent=parent,
        )
        self.setAutoDefault(False)
        self.setSizePolicy(QtWidgets.QSizePolicy.Policy.Maximum, QtWidgets.QSizePolicy.Policy.Fixed)

        self._visibility_provider = visibility_provider
        self._initialized = True
        el = gremlin.event_handler.EventListener()
        el.config_option_changed.connect(self.refresh)
        el.profile_loaded.connect(self.refresh)
        if visibility_provider is not None:
            el.device_initialized.connect(self.refresh)
            el.device_change_event.connect(self.refresh)

        self.refresh()

    def _open_device_remapper(self):
        ui = gremlin.shared_state.ui
        if ui is not None:
            ui._remap_profile_devices_cb()

    def _cleanup_ui(self):
        if self._initialized:
            self._initialized = False
            el = gremlin.event_handler.EventListener()
            el.config_option_changed.disconnect(self.refresh)
            el.profile_loaded.disconnect(self.refresh)
            if self._visibility_provider is not None:
                el.device_initialized.disconnect(self.refresh)
                el.device_change_event.disconnect(self.refresh)
                self._visibility_provider = None

    def refresh(self):
        if not Shiboken.isValid(self):
            self._cleanup_ui()
            return
        gremlin.util.InvokeUiMethod(self._refresh_ui)

    def _refresh_ui(self):
        if not self._initialized:
            return
        if self._visibility_provider is not None:
            visible = self._visibility_provider()
        else:
            config = gremlin.config.Configuration()
            visible = config.virtual_output_failover and config.vjoy_failover and not config.vjoy_installed
        self.setVisible(visible)


class QOperationDialog(BaseDialogUi):
    """UI for performing an operation with a remember dialog."""

    _operation_completed = QtCore.Signal(object, object)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.setModal(True)
        self._busy = False
        self._completion = None
        self._operation_completed.connect(self._completed, QtCore.Qt.ConnectionType.QueuedConnection)

        self.main_layout = QtWidgets.QVBoxLayout(self)
        self.content_layout = QtWidgets.QVBoxLayout()
        self.main_layout.addLayout(self.content_layout)

        self.status_widget = QDataLabel()
        self.status_widget.setWordWrap(True)
        self.status_widget.setTextFormat(QtCore.Qt.TextFormat.PlainText)
        self.main_layout.addWidget(self.status_widget)

        self.button_layout = QtWidgets.QHBoxLayout()
        self.main_layout.addLayout(self.button_layout)

    def _submit(self, operation, complete, message, *, suppress_device_changes=False, request_name: str | None = None):
        from gremlin.worker import WorkManager

        if self._busy:
            return
        self._busy = True
        wm = WorkManager()

        listener = None
        if suppress_device_changes:
            listener = gremlin.event_handler.EventListener()
            listener.pushDeviceChangeSuppression()
        self._completion = complete, listener
        self.status_widget.setText(message)
        self._update_ui()

        def run():
            result, error = None, None
            try:
                wm.pushCursor()
                result = operation()
            except Exception as exc:
                syslog.exception("Dialog operation failed")
                error = str(exc)
            finally:
                wm.popCursor()
            self._operation_completed.emit(result, error)

        try:
            threading.Thread(target=run, name=request_name or "dialog operation", daemon=True).start()
        except Exception as exc:
            self._completed(None, str(exc))

    @QtCore.Slot(object, object)
    def _completed(self, result, error):
        self._busy = False
        (complete, listener), self._completion = self._completion, None
        try:
            if error:
                self.status_widget.setText(f"The operation did not complete. {error}")
            else:
                complete(result)
        finally:
            if listener is not None:
                listener.popDeviceChangeSuppression()
            self._update_ui()

    def _update_ui(self):
        """override this method to update the UI based on the current state"""
