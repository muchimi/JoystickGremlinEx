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

import fnmatch
import html
import logging
import random
import re
import threading
from itertools import islice
from typing import Any, Callable  # noqa: UP035

from lxml import etree as ElementTree
from psygnal import Signal
from PySide6 import QtCore, QtGui, QtWidgets
from PySide6.QtWidgets import QWidget
from shiboken6 import Shiboken

import gremlin.base_profile
import gremlin.config
import gremlin.event_handler
import gremlin.input_item
import gremlin.shared_state
import gremlin.ui.ui_common
import gremlin.util
from gremlin import execution_guard
from gremlin.base_classes import AbstractCallbackModel
from gremlin.input_item import (
    AbstractAction,
    AbstractCondition,
    AbstractConditionWidget,
    AbstractContainer,
    AbstractPaginatedView,
    BaseAbstractCondition,
    FilterControlWidget,
    InputItem,
    PaginationWidget,
)
from gremlin.input_types import InputType
from gremlin.singleton_decorator import SingletonDecorator
from gremlin.types import DeviceType
from gremlin.ui.ui_common import (
    Buttons,
    Color,
    ConfirmBox,
    ConfirmPushButton,
    Icons,
    MessageBox,
    QDataCheckbox,
    QDataComboBox,
    QDataLineEdit,
    QDataPushButton,
    QDataRadioButton,
    QFloatLineEdit,
    QFlowLayout,
    QHorizontalLine,
    QIconLabel,
    QInputLockWidget,
    QShowAtCursorDialog,
    QVBoxLayout,
    QWarningWidget,
    get_text_width,
    getGridContainer,
    getHContainer,
    getVContainer,
    synchronize_grids,
)
from gremlin.util import read_guid, safe_format, safe_read, write_guid

syslog = logging.getLogger("system")

# Only synchronous descendants share a path; independent threads start empty.
_state_change_context = threading.local()


class StateCategory:
    """holds a state category"""

    def __init__(self, name: str, id: str | None = None):
        assert id is None or isinstance(id, str)
        self._id = gremlin.util.get_guid() if id is None else id
        self._name = name.casefold().strip() if name else "Default"

    @property
    def name(self) -> str:
        return self._name

    @name.setter
    def name(self, value: str):
        if value:
            value = value.casefold().strip()
        if self._name != value:
            self._name = value

            # tell UI of category name change
            el = gremlin.event_handler.EventListener()
            el.state_category_name_change.emit(self)

    @property
    def key(self) -> str:
        if self._name:
            return self._name.casefold().strip()
        return None

    @property
    def id(self) -> str:
        return self._id

    @id.setter
    def id(self, value: str):
        assert value and isinstance(value, str), "Invalid value for ID"
        self._id = value

    def text(self) -> str:
        return self._name

    def __eq__(self, value):
        if value is None:
            return False
        if isinstance(value, str):
            return self._id == value
        elif isinstance(value, StateCategory):
            return self._id == value.id
        return False

    def __hash__(self):
        # make the data unique based on the ID only
        return hash(self._id)


@SingletonDecorator
class CategoryValidator(QtGui.QValidator):
    """validator for category selection"""

    def __init__(self):
        super().__init__()
        self._category_names = None
        self._cm = None
        self._cm = StateCategories()
        self._cm.changed.connect(self._update_categories)

    def _update_categories(self):
        if self._cm:
            self._category_names = self._cm.getCategoryNames()

    def validate(self, value, pos):
        if not self._category_names:
            self._update_categories()

        if not self._category_names:
            return QtGui.QValidator.State.Invalid

        clean_value = value.casefold().strip() if value else None
        if not clean_value or clean_value in self._category_names:
            # blank is ok
            return QtGui.QValidator.State.Acceptable
        # match all values starting with the text given
        try:
            r = re.compile(clean_value + "*")
            for _ in filter(r.match, self._category_names):
                return QtGui.QValidator.State.Intermediate
        except Exception:  # noqa: BLE001, S110
            # invalid regex - probably a special char
            pass
        return QtGui.QValidator.State.Invalid


@SingletonDecorator
class StateCategories(QtCore.QObject):
    """state categories"""

    changed = Signal()  # fires when the list of categories changes

    _default_category_id = "5e54b523700c4a5996bfea85ce1ea75e"
    _default_category = StateCategory("default", _default_category_id)

    def __init__(self):
        super().__init__()
        self.clear()

    def clear(self):
        """clears all categories"""
        self._categories = {}
        self._ensure_categories()

    def default(self) -> StateCategory:
        """returns the default category (hard coded) - states with no categories use this"""
        return self._default_category

    def addCategory(self, name: str) -> StateCategory:
        """adds a category"""
        if name:
            key = name.casefold().strip()
            if key not in self._categories:
                category = StateCategory(key)
                self._categories[key] = category
                el = gremlin.event_handler.EventListener()
                el.state_category_add.emit(category)
                return category

        return None

    def removeCategory(self, category):
        """removes a category if it exists"""
        # only delete if not the default category
        if category and category != self._default_category and category.key in self._categories:
            del self._categories[category.key]
            el = gremlin.event_handler.EventListener()
            el.state_category_delete.emit(category)

    def removeCategoryName(self, name: str):
        """removes a category by name if it exists"""
        if name:
            key = name.casefold().strip()
            if key in self._categories:
                category = self._categories[key]
                self.removeCategory(category)

    def renameCategory(self, old_name: str, new_name: str):
        """renames a category"""
        if old_name and new_name:
            n1 = old_name.casefold().strip()
            n2 = new_name.casefold().strip()
            if n1 != n2 and n1 in self._categories:
                category = self._categories[n1]
                if category != self._default_category:
                    category.name = n2
                    el = gremlin.event_handler.EventListener()
                    el.state_category_name_change.emit(category)

    def _ensure_categories(self):
        """adds the default category if missing"""
        self._categories[self._default_category.name] = self._default_category

    def from_xml(self, root: ElementTree.Element, data=None, extra_data=None):
        """reads the category"""
        self._categories = {}
        if root.tag == "categories":
            for node in root:
                if node.tag == "category":
                    name = safe_read(node, "name", str, "")
                    id = safe_read(node, "id", str, "")
                    category = StateCategory(name, id)
                    self._categories[name] = category

        self._ensure_categories()
        self.changed.emit()

    def to_xml(self) -> ElementTree.Element:
        """writes the category node"""
        root = ElementTree.Element("categories")
        for category in self._categories.values():
            if category.name:
                _node = ElementTree.SubElement(root, "category", name=category.name, id=category.id)

        return root

    def is_category(self, name: str):
        """true if the name is a valid category name"""
        return self.findByName(name) is not None

    def findById(self, id: str, default=None) -> StateCategory:
        """finds a category by ID"""
        category = next((cat for cat in self._categories.values() if cat.id == id), None)
        if not category:
            category = default
        return category

    def findByName(self, name: str, default=None) -> StateCategory:
        """finds a category by name"""
        category = default
        if name:
            name = name.casefold().strip()
            category = next((cat for cat in self._categories.values() if cat.name == name), None)

        if not category:
            category = default

        return category

    def getCategoryNames(self) -> list:
        """gets the list of categories"""
        return [name for name in self._categories]

    def _sort(self):
        """sorts the category list"""
        if self._categories:
            keys = list(self._categories)
            keys.sort()
            new_map = {}
            for key in keys:
                new_map[key] = self._categories[key]

            self._categories = new_map
            self.changed.emit()

    def getCategories(self):
        """gets all category items"""
        return self._categories

    def setCategories(self, categories: list):
        """updates the list of category objects - fires appropriate events on changes"""
        id_map = {}
        for category in self._categories.values():
            id_map[category.id] = category
        for category in categories:
            id = category.id
            if id in id_map:
                # look for name changes
                existing_category = id_map[id]
                if category.name != existing_category.name:
                    self.renameCategory(existing_category.name, category.name)
            else:
                self._categories[id] = category

        # get list of remove categories
        removed_list = [c for c in self._categories.values() if c not in categories]
        for category in removed_list:
            self.removeCategory(category)

        self._sort()

    def getSelector(
        self,
        changed_callback=None,
        default_category: StateCategory = None,
        editable=False,
    ) -> QDataComboBox:
        """gets a selector combo box for categories"""
        widget = QDataComboBox()
        widget.setEditable(editable)
        widget.setValidator(CategoryValidator())

        select_index = None
        default_id = default_category.id if default_category else None
        categories = []

        categories = [c for c in self._categories.values()]
        categories.sort(key=lambda x: x.name)
        for index, category in enumerate(categories):
            _key = category.key
            widget.addItem(category.name, category)
            if select_index is None and default_id and default_id == category.id:
                select_index = index


        widget.setMinimumWidth(200)
        if select_index is not None:
            widget.setCurrentIndex(select_index)
        if changed_callback:
            widget.currentIndexChanged.connect(changed_callback)

        return widget

    def updateSelector(self, widget):
        """refresh the selector with the updated data"""
        if Shiboken.isValid(widget):
            with QtCore.QSignalBlocker(widget):
                current = widget.currentData()
                widget.clear()
                widget.addItem(self._default_category.name, self._default_category)
                selected_index = None
                # add default category
                for index, category in enumerate(self._categories.values()):
                    widget.addItem(category.name, category)
                    if selected_index is None and current == category:
                        selected_index = index

                if selected_index is not None:
                    widget.setCurrentIndex(selected_index)


def _normalize_exclusive_keys(keys, self_key: str | None = None) -> list[str]:
    """Normalize exclusive peer keys: casefold, unique, drop blanks/self."""
    out: list[str] = []
    self_key = (self_key or "").casefold().strip()
    for raw in keys or []:
        key = str(raw or "").casefold().strip()
        if not key or key == self_key or key in out:
            continue
        out.append(key)
    return out


# class StateInputItem(AbstractInputItem):
class StateInputItem(InputItem):
    """holds a single state"""

    changed = Signal(object)  # fires when a state changes (state)
    key_changed = Signal(object, str, str)  # fires when the key (StateInputItem, old_name, new_name)
    category_changed = Signal(object)  # fires when a category changes
    expression_changed = Signal(object)  # fires when the expression changes (if the state is an expression state)

    MAX_STACK_SIZE = 100  # maximum number of expressions in a stack (circuit breaker to detect recursion)

    def __init__(
        self,
        key: str | None = None,
        default_value: bool = False,
        description: str | None = None,
        is_expression=False,
        expression=None,
        category: StateCategory = None,
        autorelease: bool = False,
        autorelease_delay: int = 1,
        autorelease_mode: str = "toggle",
        autorelease_trigger_mode: str = "on",
        data=None,
        exclusive_keys=None,
        attributes: list[str] | None = None,
    ):
        master_mode = gremlin.shared_state.master_mode

        # get the mode object for this state input
        profile = gremlin.shared_state.current_profile
        # device = gremlin.joystick_handling.getDevice(StateDeviceTabWidget.device_guid)
        device_modes = profile.get_device_modes(
            gremlin.shared_state.state_tab_guid,
            DeviceType.State,
            DeviceType.to_string(DeviceType.State),
        )
        mode_object = device_modes.ensure_mode_exists(master_mode)
        self._key = key  # ok if None (blank)
        super().__init__(
            mode_node=mode_object,
            device_guid=StateDeviceTabWidget.device_guid,
            input_type=InputType.State,
            custom_input_id_handler=self._handle_input_id_callback,
        )
        default_value = bool(default_value)
        self._category = category  # category (StateCategory)
        self._default_value = default_value
        self._last_value = None
        self._value = default_value
        self._data = data
        self._type_cast = bool
        self.setDescription(description)  # parent property
        self._expression = expression  # expression to evaluate to derive a state
        self._is_expression = is_expression
        self._expression_stack = []  # expression stack to evaluate
        self._expression_dependencies = []  # reference to state dependencies for expressions
        self._dirty = True  # indicates the state is stale and must be recomputed (expressions only)
        self._expression_states = []  # dependent expression states - list of states that need to be evaluated when they change
        self._last_expression_value = False  # last computed expression result

        self._autorelease = autorelease  # true if autoreleases
        self._autorelease_delay = autorelease_delay  # auto toggle timer in seconds
        self._autorelease_mode = autorelease_mode  # autorelease behavior when the timer lapses
        self._autorelease_timer = None  # timer when triggered for autorelease
        self._autorelease_trigger_mode = autorelease_trigger_mode  # trigger mode required to enable the autorelease timer
        self._exclusive_keys = _normalize_exclusive_keys(exclusive_keys, self._key)
        self._applying_exclusive = False  # re-entrancy guard for mutual exclusion
        self._suppress_exclusive = False

        self._title_name = "State"
        self.setOverrideInputType(InputType.JoystickButton)
        self._emit = True  # enable events
        self._hooked = False
        self.hook()  # hook on creation
        self._profile_mode = gremlin.shared_state.master_mode_name  # states all belong to the master mode
        self._attributes = {}  # dictionary to store additional attributes for the state

        if attributes is not None:
            self.addAttribute(attributes)  # add each attribute with default value of None

    def setAttribute(self, key: str, value: Any = None):
        """set the value of a specific attribute"""
        self._attributes[key] = value

    def setAttributes(self, attributes: list[str]):
        """replaces the attribute keys, keeping the values of keys that remain"""
        self._attributes = {key: self._attributes.get(key) for key in attributes or []}

    def addAttribute(self, key: str | list[str] | tuple[str]):
        """adds an attribute with a default value of None"""
        if not key:
            return  # nothing to do
        if isinstance(key, str):
            self._attributes[key] = None
        elif isinstance(key, (list, tuple)):
            for k in key:
                self._attributes[k] = None

    def getAttribute(self, key: str, default: Any = None):
        """get the value of a specific attribute, return default if not found"""
        return self._attributes.get(key, default)

    def getAttributes(self) -> list[str]:
        """list of attributes defined in the state"""
        return list(self._attributes.keys())

    def removeAttribute(self, key: str):
        """removes an attribute if it exists"""
        self._attributes.pop(key, None)

    def getAttributeKeys(self) -> list[str]:
        """returns the attribute keys"""
        return list(self._attributes.keys())

    @property
    def attributes(self) -> dict[str, Any]:
        """returns the attribute keys"""
        return self.getAttributeKeys()

    def hasAttribute(self, key: str, case_sensitive: bool = True) -> bool:
        """check if the state has a specific attribute"""
        if case_sensitive:
            return key in self._attributes
        else:
            return any(k.lower() == key.lower() for k in self._attributes)

    def hasAttributes(self) -> bool:
        """check if the state has any attributes"""
        return bool(self._attributes)

    def _handle_input_id_callback(self):
        """input id is self for STATE"""
        return self

    def suppressEvents(self):
        """disable events"""
        self._emit = False

    def enableEvents(self):
        """enable events"""
        self._emit = True

    def clone(self):
        """clones the input item (gives it a new ID)"""

        return StateInputItem(
            self.key,
            self.default_value,
            self.description,
            self.isExpression,
            self.expression,
            self.category,
            self.autorelease,
            self.autorelease_delay,
            self.autorelease_mode,
            self.autorelease_trigger_mode,
            exclusive_keys=list(self._exclusive_keys),
        )._with_attributes(self._attributes)

    def _with_attributes(self, attributes: dict):
        self._attributes = dict(attributes)
        return self

    def getOverrideInputType(self):
        """override type"""
        return InputType.JoystickButton

    def hook(self):
        """called when the state is being created - hooks into the event model"""
        if not self._hooked:
            sd = gremlin.ui.state_device.StateData()
            sd.key_changed.connect(self._change_state_name)
            self._hooked = True
            el = gremlin.event_handler.EventListener()
            # el.state_name_change.connect(self._state_name_change)
            el.state_category_delete.connect(self._state_category_delete)
            el.state_category_name_change.connect(self._state_category_name_change)
            el.profile_unloaded.connect(self._handle_profile_unload)
            verbose = gremlin.config.Configuration().verbose_mode_state
            if verbose:
                syslog.info(f"STATE: hook [{self._key}] id: [{self._guid}]")

    def unhook(self):
        """called when the state should unhook itself because it is being discarded"""
        if self._hooked:
            sd = gremlin.ui.state_device.StateData()
            sd.key_changed.disconnect(self._change_state_name)
            # clear any dependencies
            for state in self._expression_dependencies:
                state.changed.disconnect(self._dependency_changed)
            self._expression_dependencies.clear()

            el = gremlin.event_handler.EventListener()
            # el.state_name_change.disconnect(self._state_name_change)
            el.state_category_delete.disconnect(self._state_category_delete)
            el.state_category_name_change.disconnect(self._state_category_name_change)
            el.profile_unloaded.disconnect(self._handle_profile_unload)
            self._hooked = False
            verbose = gremlin.config.Configuration().verbose_mode_state
            if verbose:
                syslog.info(f"STATE: unhook [{self._key}]  id: [{self._guid}]")

    def getDependencies(self) -> list:
        """gets a list of state dependencies if the state is an expression"""
        if self._is_expression:
            return self._expression_dependencies
        return []

    def _handle_profile_unload(self):
        """occurs on profile unload before a new profile is loaded"""
        self.unhook()

    @property
    def category(self) -> StateCategory:
        """category for the state"""
        if not self._category:
            # use default category
            cm = StateCategories()
            self._category = cm.default()
        return self._category

    def setCategory(self, category: StateCategory):
        if self._category != category:
            self._category = category

    @property
    def category_name(self) -> str:
        return self.category.name

    @property
    def category_id(self) -> str:
        return self.category.id

    @property
    def display_name(self):
        return self._key

    @property
    def display_value(self):
        if self.value:
            return "On (true/1)"
        return "Off (false/0)"

    @property
    def isExpression(self):
        return self._is_expression

    @isExpression.setter
    def isExpression(self, value: bool):
        self._is_expression = value

    @property
    def value(self) -> bool:
        """gets the state value"""
        if self._is_expression:
            return self.evaluate()
        return self._value or False  # default to False if value is None

    @value.setter
    def value(self, data: bool):
        self.setValue(data)

    def latch(self, delay: float):
        """latches the state if the state is OFF and the state is not an expression state
        :param delay: delay in seconds
        """
        if delay > 0 and not self._expression:
            if self._state_change_reentry():
                return
            self._autorelease_trigger_mode = "latch"
            self._autorelease_mode = "latch"
            self._autorelease_delay = delay
            self.autorelease = True
            self.setValue(True)  # turn ON

    @execution_guard.boundary
    def setValue(self, data: bool, force=False):
        """sets the state

        in latch mode, the state will ignore a retrigger while the timer is running

        """
        if self._state_change_reentry():
            return
        path = getattr(_state_change_context, "path", ())
        _state_change_context.path = (*path, self)
        try:
            self._set_value(data, force)
        finally:
            _state_change_context.path = path

    def _set_value(self, data: bool, force=False):
        """Apply a value while setValue owns this state's execution scope."""
        verbose = gremlin.config.Configuration().verbose_mode_state
        data = bool(self.default_value) if data is None else bool(data)

        is_auto = self._autorelease and self._autorelease_delay > 0

        if self._autorelease_trigger_mode == "latch" and data and self._value and self._autorelease_timer:
            # latch mode - state is ON, data is ON and timer has not lapsed yet - ignore
            if verbose:
                syslog.info(f"STATE: [{self.key}] latched mode retrigger - ignoring")
            return

        # verbose = gremlin.config.Configuration().verbose_mode_state
        # if verbose: syslog.info(f"STATE: set state: [{self.key}] -> [{data}]")
        if self._autorelease_timer:
            # cancel any current timer
            self._autorelease_timer.cancel()
            self._autorelease_timer = None

        if force or not self._expression and self._value != data:
            # only set value on non expression states and only if the value has changed
            self._last_value = self._value
            self._value = data

            if verbose:
                syslog.info(f"STATE setValue(): set [{self.key}]  -> [{data}]")

            self._dispatch_changed(data, self._last_value)

            if data and not self._applying_exclusive and not self._expression and self._exclusive_keys and not self._suppress_exclusive:
                self._apply_exclusive_off()

            if is_auto:
                trigger_mode = self._autorelease_trigger_mode
                trigger = False
                match trigger_mode:
                    case "any":
                        trigger = True
                    case "on":
                        trigger = data
                    case "off":
                        trigger = not data
                    case "latch":
                        trigger = True
                if trigger:
                    if verbose:
                        syslog.info(f"STATE: [{self.key}] start release timer")
                    self._autorelease_timer = threading.Timer(self._autorelease_delay, self._handle_autorelease)
                    self._autorelease_timer.start()

    def _apply_exclusive_off(self):
        """Force mutually exclusive peers Off when this state turns On."""
        if self._applying_exclusive or self._expression or not self._exclusive_keys:
            return
        self._applying_exclusive = True
        try:
            sd = StateData()
            for key in list(self._exclusive_keys):
                peer = sd.getState(key)
                if peer is None or peer is self or peer.isExpression:
                    continue
                if peer.value:
                    peer.setValue(False)
        finally:
            self._applying_exclusive = False

    def _handle_autorelease(self):
        """called when the auto release timer lapses"""
        verbose = gremlin.config.Configuration().verbose_mode_state
        if verbose:
            syslog.info(f"State: autorelease - mode {self._autorelease_mode}")
        match self._autorelease_mode:
            case "toggle":
                value = not self._value
            case "on":
                value = True
            case "latch":
                value = False
            case _:
                value = False
        self.setValue(value)

    @property
    def autorelease(self) -> bool:
        return self._autorelease

    @autorelease.setter
    def autorelease(self, value: bool):
        self._autorelease = value

    @property
    def autorelease_delay(self) -> float:
        return self._autorelease_delay

    @autorelease_delay.setter
    def autorelease_delay(self, value: float):
        if value >= 0:
            self._autorelease_delay = value

    @property
    def autorelease_mode(self) -> str:
        return self._autorelease_mode

    @autorelease_mode.setter
    def autorelease_mode(self, value: str):
        if value in ("toggle", "on", "off"):
            self._autorelease_mode = value

    @property
    def autorelease_trigger_mode(self) -> str:
        return self._autorelease_trigger_mode

    @autorelease_trigger_mode.setter
    def autorelease_trigger_mode(self, value: str):
        if value in ("any", "on", "off"):
            self._autorelease_trigger_mode = value

    @property
    def lastValue(self) -> bool | None:
        return self._last_value

    def toggle(self):
        """toggles the state"""
        if not self._expression:
            # only toggle non-expression states (via setValue so exclusive rules apply)
            self.setValue(not bool(self._value))
            return self._value
        return None

    @property
    def exclusive_keys(self) -> list[str]:
        """Keys of states mutually exclusive with this one (never includes self)."""
        return list(self._exclusive_keys)

    @exclusive_keys.setter
    def exclusive_keys(self, keys):
        self._exclusive_keys = _normalize_exclusive_keys(keys, self._key)

    @property
    def is_mutually_exclusive(self) -> bool:
        return bool(self._exclusive_keys)

    @property
    def default_value(self):
        """default value for the state (set in the state definition)"""
        return self._default_value

    @default_value.setter
    def default_value(self, data):
        if self._state_change_reentry():
            return
        data = bool(data)
        if self._default_value != data:
            self._default_value = data
            if data != self._value:
                previous_value = self._value
                self._value = data
                if self._emit:
                    self._fire_changed(data, previous_value)

    @property
    def key(self) -> str:
        return self._key

    @key.setter
    def key(self, value: str):
        value = value.casefold().strip()
        if self._key != value:
            old_name = self._key
            self._key = value
            if self._emit:
                self.key_changed.emit(self, old_name, value)
                sd = StateData()
                sd.update_key(self, old_name, value)

    @property
    def name(self) -> str:
        """alias to key"""
        return self._key

    @property
    def type_cast(self):
        return self._type_cast

    @property
    def message_key(self) -> str:
        """alias to key"""
        return self._key

    @property
    def expression(self) -> str:
        return self._expression

    @expression.setter
    def expression(self, value: str):
        if self._state_change_reentry():
            return
        if self._expression != value:
            self._expression = value
            self._dirty = True
            self._expression_stack = []
            derived_value = self.evaluate()
            if derived_value != self._value:
                previous_value = self._value
                self._value = derived_value
                if self._emit:
                    self.expression_changed.emit(self)
                    self._fire_changed(derived_value, previous_value)

    def stateInExpression(self, state) -> bool:
        """true if the key is found in the expression"""
        if self._is_expression and not self._expression_stack:
            self.evaluate()
        return False

    def _state_name_change(self, old_name, new_name, state):
        self._change_state_name(state, old_name, new_name)

    def _change_state_name(self, state, old_name, new_name):
        """called when a state name change happened"""
        if not self._is_expression or state == self:
            # ignore non expression states or self name changes
            return

        # process the expression
        expression = self._expression

        stack = self._postfix(self.expression)
        if stack:
            # valid expression
            # replace all occurences in the expression
            new_stack = [new_name if item == old_name else item for item in stack]
            if stack != new_stack:
                # convert back to infix if changes were made
                expression = self._infix(new_stack)
                if expression:
                    self.expression = expression

                self.evaluate()
                if self._emit:
                    self.expression_changed.emit(self)
                    sd = StateData()
                    sd.expression_changed.emit(self, old_name, new_name)

    def _state_category_delete(self, category: StateCategory):
        """called when a category is deleted"""
        if self._category == category:
            cm = StateCategories()
            default_category = cm.default()
            self._category = default_category  # replace with default category
            if self._emit:
                self.category_changed.emit(self)

    def _state_category_name_change(self, category: StateCategory):
        """called when a category is changed"""
        if self._category == category and self._emit:
            self.category_changed.emit(self)

    def to_xml(self) -> ElementTree.Element:
        """write XML state node"""

        node = ElementTree.Element("state", id=write_guid(self._id), key=self._key)
        value = bool(self._default_value)
        description = self.description

        node.set("id", write_guid(self._id))

        if description:
            node.set("description", html.escape(description))

        node.set("value", safe_format(value, bool))
        node.set("type", "bool")

        if self._category:
            _test = self._category.id
            node.set("category_id", self._category.id)

        if self._expression:
            node.set("expression", self._expression)
        node.set("is_expression", safe_format(self._is_expression, bool))

        node.set("autorelease", safe_format(self._autorelease, bool))
        node.set("autorelease-delay", safe_format(self._autorelease_delay, float))
        node.set("autorelease-mode", safe_format(self._autorelease_mode, str))
        node.set("autorelease-trigger", safe_format(self._autorelease_trigger_mode, str))
        if self._exclusive_keys:
            node.set("exclusive", ",".join(self._exclusive_keys))

        # write additional attributes
        if self._attributes:
            node_attributes = ElementTree.SubElement(node, "attributes")
            for key, value in self._attributes.items():
                a_node = ElementTree.SubElement(node_attributes, "attribute")
                a_node.set("key", html.escape(key))
                if isinstance(value, str):
                    a_node.set("value", html.escape(value))
                    a_node.set("type", "str")
                elif isinstance(value, bool):
                    a_node.set("value", safe_format(value, bool))
                    a_node.set("type", "bool")
                elif isinstance(value, int):
                    a_node.set("value", safe_format(value, int))
                    a_node.set("type", "int")
                elif isinstance(value, float):
                    a_node.set("value", safe_format(value, float))
                    a_node.set("type", "float")
                elif value is None:
                    # no value
                    pass
                else:
                    syslog.warning(f"XML: state: unsupported attribute type for key: {key} [{value}] - this attribute will not save")

        # write container data
        super().to_xml(node)

        return node

    def from_xml(self, node, data=None, extra_data=None, *, defer_containers=False):
        """read XML state node"""

        self._key = node.get("key", "").casefold().strip()
        if "id" in node.attrib:
            self.setId(read_guid(node, "id"))
        node_type = node.get("type")

        description = None
        if "description" in node.attrib:
            description = html.unescape(node.get("description"))

        self.setDescription(description)

        if "category_id" in node.attrib:
            cat_id = node.get("category_id")
            cm = StateCategories()
            category = cm.findById(cat_id)
            if category:
                self._category = category

        value = False

        if node_type == "str":
            value = safe_read(node, "value", str, "").strip().casefold() in ("true", "1", "yes", "on")
        elif node_type == "float":
            value = bool(safe_read(node, "value", float, 0.0))
        elif node_type == "int":
            value = bool(safe_read(node, "value", int, 0))
        elif node_type == "bool":
            value = safe_read(node, "value", bool, False)
        if "expression" in node.attrib:
            self._expression = node.get("expression")
            self._is_expression = True
        else:
            if "is_expression" in node.attrib:
                self._is_expression = safe_read(node, "is_expression", bool, False)
            else:
                # suitable default based on existing value
                self._is_expression = bool(self.expression)

        self.autorelease = safe_read(node, "autorelease", bool, False)
        self.autorelease_delay = safe_read(node, "autorelease-delay", float, 1.0)
        self.autorelease_mode = safe_read(node, "autorelease-mode", str, "toggle")
        self.autorelease_trigger_mode = safe_read(node, "autorelease-trigger", str, "on")
        exclusive_raw = node.get("exclusive") if "exclusive" in node.attrib else ""
        self._exclusive_keys = _normalize_exclusive_keys(
            [part.strip() for part in str(exclusive_raw or "").split(",") if part.strip()],
            self._key,
        )

        # read attributes if any (written under an <attributes> node)
        self._attributes = {}
        for attr_node in node.findall("attributes/attribute"):
            attr_key = html.unescape(attr_node.get("key") or "")
            if not attr_key:
                continue
            attr_value = attr_node.get("value")
            attr_type = attr_node.get("type")
            if attr_value is None or not attr_type:
                # key only
                self._attributes[attr_key] = None
            elif attr_type == "str":
                self._attributes[attr_key] = html.unescape(attr_value)
            elif attr_type == "int":
                self._attributes[attr_key] = safe_read(attr_node, "value", int, 0)
            elif attr_type == "float":
                self._attributes[attr_key] = safe_read(attr_node, "value", float, 0.0)
            elif attr_type == "bool":
                self._attributes[attr_key] = safe_read(attr_node, "value", bool, False)
            else:
                self._attributes[attr_key] = None

        super().from_xml(node, data, extra_data, defer_containers=defer_containers)

        self._default_value = bool(value)
        self._value = bool(value)

    def evaluate(self, as_tuple=False, force=False) -> bool | tuple:
        """evaluates the state

            if the state is an expression, returns the expression result (False if the expression cannot be evaluated)
            If the state is not an expression, returns the current state value

        :param as_tuple: returns the value, error flag, error message if any
        :returns: boolean or tuple (value, error, error message)

        """

        execution_guard.checkpoint()
        if self._state_change_reentry(warn=False):
            # Subscribers may read .value while this state is being dispatched.
            # Return the committed value without starting another evaluation.
            return (bool(self._value), False, None) if as_tuple else bool(self._value)

        if not self._expression:
            # no expression defined, return the curent state value
            return (bool(self._value), False, None) if as_tuple else bool(self._value)

        if not force and not self._dirty and self._last_expression_value is not None:
            # nothing changed since the expression was last evaluated - use the last value
            return (self._last_expression_value, False, None) if as_tuple else self._last_expression_value

        if not self._expression_stack:
            # not converted to postfix yet - get the precomputed evaluation stack
            self._last_expression_value = None
            if as_tuple:
                data = self._postfix(self._expression, as_tuple)
                self._expression_stack = data[0]
                if data[1]:
                    # error condition
                    return (data, True, "Invalid Expression")
            else:
                self._expression_stack = self._postfix(self._expression)

        if self._expression_stack:
            # update the data
            data = self._evaluate_stack(self._expression_stack, as_tuple)
            value = bool(data[0] if as_tuple else data)
            is_changed = value != self._last_expression_value
            if is_changed:
                previous_value = self._value
                self._value = value
                self._last_expression_value = value
                verbose = gremlin.config.Configuration().verbose_mode_state
                if verbose:
                    syslog.info(f"State: {self.key} new value: {self._last_expression_value}")
                self._fire_changed(value, previous_value)

        return (self._last_expression_value, False, None) if as_tuple else self._last_expression_value

    def _state_change_reentry(self, warn=True) -> bool:
        """Reject changes to a state still active on this execution path."""
        if warn:
            execution_guard.checkpoint()
        path = getattr(_state_change_context, "path", ())
        if not any(state is self for state in path):
            return False
        if warn:
            execution_guard.abort("STATE: re-entry blocked: " + " -> ".join(str(state.key) for state in (*path, self)))
        return True

    @execution_guard.boundary
    def _fire_changed(self, value: bool, previous_value: bool | None = None):
        """Notify subscribers and mappings once per state on the active path."""
        if self._state_change_reentry():
            return
        path = getattr(_state_change_context, "path", ())
        _state_change_context.path = (*path, self)
        try:
            self._dispatch_changed(value, previous_value)
        finally:
            _state_change_context.path = path

    def _dispatch_changed(self, value: bool, previous_value: bool | None = None):
        """Dispatch while setValue or _fire_changed owns the re-entry guard."""
        execution_guard.checkpoint()
        verbose = gremlin.config.Configuration().verbose_mode_state
        if verbose:
            # Reading self.value here would evaluate expression states again.
            syslog.info(f"STATE CHANGE: [{self.key}] current value: [{previous_value}] -> new value: [{value}]")
        self.changed.emit(self)
        execution_guard.checkpoint()

        event = gremlin.event_handler.Event(
            event_type=InputType.State,
            device_guid=StateDeviceTabWidget.device_guid,
            identifier=self.input_id,
            value=value,
            curved_value=None,
            raw_value=None,
            is_axis=False,
            is_virtual=True,
            is_pressed=value,
            override_input_type=InputType.JoystickButton,  # tell actions we're a button,
            extra_data={"input_item": self},
        )

        el = gremlin.event_handler.EventListener()
        el.state_event.emit(event)
        execution_guard.checkpoint(event=event)

        eh = gremlin.event_handler.EventHandler()
        eh.execute_event(event)
        execution_guard.checkpoint()

    def _valid_states(self):
        # remove any state named like a boolean or self
        sc = StateData()
        reserved = ["and", "or", "not", "xor", self.key]
        return [state for state in sc.getStateNames() if state not in reserved]

    def _is_operand(self, item):
        """true if the item is an operand (vs an operator)"""
        return item not in ["and", "or", "not", "xor"]

    def _infix(self, postfix_expression):
        """converts a postfix stack to an infix expression"""
        stack = []

        for item in postfix_expression:
            if self._is_operand(item):
                stack.append(item)
            else:  # It's an operator
                if len(stack) < 2:
                    syslog.error("Invalid postfix expression")
                    return None

                operand2 = stack.pop()
                operand1 = stack.pop()

                # Construct the new infix expression with parentheses
                new_infix = f"({operand1} {item} {operand2})"
                stack.append(new_infix)

        if len(stack) != 1:
            syslog.error("Invalid postfix expression")
            return None

        return stack.pop()

    def _postfix(self, expression, as_tuple=False) -> list | tuple:
        """converts the expression to a postfix stack for evaluation

        :returns: list (stack) or tuple (stack, is_error, error_message)

        """
        verbose = gremlin.config.Configuration().verbose_mode_state

        precedence = {"and": 2, "or": 1, "not": 3, "xor": 1}
        output = []
        stack = []

        expression = expression.replace("(", " ( ").replace(")", " ) ")
        expression = expression.strip().casefold()

        self._expression_states = []

        states = self._valid_states()

        sc = StateData()

        if not states:
            # nothing to evaluate if no states exist
            msg = "no valid states available for computation. Ensure the states are not using reserved names or self-reference"
            if verbose:
                syslog.info(f"STATE EXPRESSION: {msg}")
            if as_tuple:
                return ([], True, msg)
            return []

        key = self.key
        tokens = expression.split()
        for token in tokens:
            if token in states:
                # state
                if token not in self._expression_states:
                    # add to the dependent state list
                    self._expression_states.append(token)
                output.append(token)
            elif token == "(":
                stack.append(token)
            elif token == ")":
                if not stack:
                    msg = f"grouping mismatch: [{key}]"
                    if verbose:
                        syslog.info(f"STATE EXPRESSION: {msg}")
                    if as_tuple:
                        return ([], True, msg)
                    return []
                while stack and stack[-1] != "(":
                    output.append(stack.pop())
                if not stack:
                    msg = f"grouping mismatch: [{key}]"
                    if verbose:
                        syslog.info(f"STATE EXPRESSION: {msg}")
                    if as_tuple:
                        return ([], True, msg)
                    return []
                stack.pop()
            elif token in precedence:
                while stack and stack[-1] != "(" and precedence[token] <= precedence.get(stack[-1], 0):
                    output.append(stack.pop())
                stack.append(token)
            else:
                # token is not known
                msg = f"Unknown item in expression: [{token}]"
                if verbose:
                    syslog.info(f"STATE EXPRESSION: {msg}")
                if as_tuple:
                    return ([], True, msg)
                return []

        if len(stack) >= StateInputItem.MAX_STACK_SIZE:
            msg = "Expression too complex"
            if verbose:
                syslog.error(f"STATE EXPRESSION: {msg}")
            if as_tuple:
                return ([], True, msg)
            return []

        while stack:
            output.append(stack.pop())

        # clean hooks from any prior dependencies
        for state in self._expression_dependencies:
            state.changed.disconnect(self._dependency_changed)
        self._expression_dependencies.clear()

        # hook the dependent states
        self._expression_states_id = []
        for key in self._expression_states:
            state: StateInputItem
            state = sc.getState(key)
            if state is None:
                msg = f"Invalid state reference: [{key}]"
                if verbose:
                    syslog.info(f"STATE EXPRESSION: {msg}")
                if as_tuple:
                    return ([], True, msg)
                return []
            state.changed.connect(self._dependency_changed)
            state.key_changed.connect(self._state_name_changed)
            # remember the dependencies so we can clean them up later
            if state not in self._expression_dependencies:
                self._expression_dependencies.append(state)

        if as_tuple:
            return (output, False, None)
        return output

    def _state_name_changed(self, state: StateInputItem, old_name, new_name):
        """called when a dependent state changes its name"""
        self._change_state_name(old_name, new_name)

    def _dependency_changed(self, state: StateInputItem):
        verbose = gremlin.config.Configuration().verbose_mode_state
        if verbose:
            syslog.info(f"STATE: Dependent state change: {state.key}")
        self._dirty = True
        self.evaluate()

    def _evaluate_stack(self, postfix_stack: list, as_tuple=False) -> bool | tuple:
        """evaluates the expression if it has changed

        :param stack: the precomputed postfix expression
        :param as_tuple: returns the value, error flag, and any error message
        :returns: boolean, or a tuple (value, error_flag, error_message)

        """

        if not postfix_stack:
            # no stack = False
            return False

        stack = []

        operators = {"and", "or", "not", "xor"}

        tokens = postfix_stack.copy()
        states = self._valid_states()
        verbose = gremlin.config.Configuration().verbose_mode_state
        sc = StateData()

        if not states:
            # nothing to evaluate if no states exist
            msg = "Error: No valid states available for computation. Ensure the states are not using reserved names or self-reference"
            if verbose:
                syslog.info(f"STATE EXPRESSION: {msg}")
            if as_tuple:
                return ([], False, msg)
            return []

        for token in tokens:
            if token not in operators:
                value = sc.value(token)
                if value is None:
                    msg = f"Error: unable to get value for state [{token}]"
                    if verbose:
                        syslog.info(f"STATE EXPRESSION: {msg}")
                    if as_tuple:
                        return (False, True, msg)
                    return False
                if not isinstance(value, bool):
                    msg = f"Error: state [{token}] is not a boolean state."
                    if verbose:
                        syslog.info(f"STATE EXPRESSION: {msg}")
                    if as_tuple:
                        return (False, True, msg)
                    return False
                stack.append(value)
            else:
                opcount = 1 if token == "not" else 2
                if len(stack) < opcount:
                    msg = "Error: Invalid expression: insufficient operands for operator "
                    if verbose:
                        syslog.info(f"STATE EXPRESSION: {msg}")
                    if as_tuple:
                        return (False, True, msg)
                    return False
                result = None
                if token == "not":
                    v1 = stack.pop()
                    result = not v1
                else:
                    v2 = stack.pop()
                    v1 = stack.pop()
                    if token == "and":
                        result = v1 and v2
                    elif token == "or":
                        result = v1 or v2
                    elif token == "xor":
                        result = v1 ^ v2
                if result is None:
                    msg = f"unknown operator: {token}"
                    if verbose:
                        syslog.info(f"STATE EXPRESSION: {msg}")
                    if as_tuple:
                        return (False, True, msg)
                    return False

                stack.append(result)

                if len(stack) >= StateInputItem.MAX_STACK_SIZE:
                    break

        stack_size = len(stack)

        if stack_size >= StateInputItem.MAX_STACK_SIZE:
            # circuit breaker
            msg = "Invalid postfix expression: too complex and/or recursion detected.  Check there are no loops."
            if verbose:
                syslog.error(f"STATE EXPRESSION: {msg}")
            if as_tuple:
                return (False, True, msg)
            return False

        if stack_size != 1:
            msg = "Invalid postfix expression: too many operands or not enough operators"
            if verbose:
                syslog.info(f"STATE EXPRESSION: {msg}")
            if as_tuple:
                return (False, True, msg)
            return False

        self._dirty = False  # indicate evaluation ok and no errors
        value = stack.pop()
        value_str = "On (true/1)" if value else "Off (false/0)"
        if as_tuple:
            return (value, True, f"Result: {value_str}")
        return value

    def __str__(self):
        verbose = gremlin.config.Configuration().verbose_mode_ui
        if verbose:
            return f"State: [{self._key}] id: [{self._id}] Current value: [{self._value}]"
        return self._key if self._key else "n/a"

    def __eq__(self, other):
        if other is None:
            return False
        if not isinstance(other, StateInputItem):
            return False
        return self.key == other.key

    def __hash__(self):
        # use ID for hash
        return hash(self._id)

    def __setstate__(self, data):
        self.setId(data["id"])
        self._autorelease = data["autorelease"]
        self._autorelease_delay = data["autorelease_delay"]
        self._key = data["key"]

        self._input_description = data["input_description"]

        self._autorelease_mode = data["autorelease_mode"]
        self._is_expression = data["is_expression"]
        self._expression_states = [key for key in data["expression_states"]]
        self._expression = data["expression"]

    def __getstate__(self):
        data = {}
        data["id"] = self.id
        data["autorelease"] = self._autorelease
        data["autorelease_delay"] = self._autorelease_delay
        data["key"] = self._key
        data["is_expression"] = self._is_expression
        data["input_description"] = self._input_description
        data["expression_states"] = self._expression_states
        data["expression"] = self._expression

    def __deepcopy__(self, memo):
        # do not copy this object
        return self

    def to_html(self) -> str:
        """returns reporting graphviz data for this action"""
        from gremlin.reporting import ReportTable

        state = self
        table = ReportTable(cellpadding=4)
        table.addField("State", state.key)

        if self.description:
            table.addField("Description", html.escape(self.description))

        category_name = state.category_name
        if category_name:
            table.addField("Category", category_name)

        expression = state.expression
        if expression:
            table.addField("Expression", expression)
        else:
            table.addField("Default", "on" if state.default_value else "off")

        return table.to_html()


class StateInputItemWidget(gremlin.input_item.InputItemWidget):
    """widget for a state input"""

    def __init__(
        self,
        input_item: StateInputItem,
        populate_ui_callback=None,
        populate_name_callback=None,
        description_callback=None,
        selection_changed_callback=None,
        mapping_changed_callback=None,
        confirm_delete_callback=None,
        config_external=False,
        data=None,
        parent=None,
    ):
        assert isinstance(input_item, StateInputItem), "input_item must be an instance of StateInputItem"
        super().__init__(
            input_item=input_item,
            populate_ui_callback=populate_ui_callback,
            populate_name_callback=populate_name_callback,
            description_callback=description_callback,
            selection_changed_callback=selection_changed_callback,
            mapping_changed_callback=mapping_changed_callback,
            confirm_delete_callback=confirm_delete_callback,
            config_external=config_external,
            data=data,
            parent=parent,
        )


class BaseStateCondition(BaseAbstractCondition):
    """state condition"""

    def __init__(self, extra_data: dict | None = None, target: AbstractContainer | AbstractAction = None):
        super().__init__(extra_data, target=target)

        self.key = None
        self.description = None
        self.comparison = "pressed"
        self.ignore_release = False

    def from_xml(self, node, data=None, extra_data=None):

        super().from_xml(node, data, extra_data)

        condition_type = node.get("condition-type")
        if condition_type != "state":
            return

        self.key = node.get("key")
        if "description" in node.attrib:
            self.description = html.unescape(node.get("description"))
        self.comparison = safe_read(node, "comparison", str, "")
        self.ignore_release = safe_read(node, "ignore-release", bool, False)
        sd = gremlin.ui.state_device.StateData()
        sd.register(self.key, description=self.description)

    def to_xml(self):
        node = super().to_xml()
        node.set("comparison", str(self.comparison))
        node.set("condition-type", "state")
        node.set("key", self.key)
        node.set("ignore-release", safe_format(self.ignore_release, bool))
        if self.description:
            node.set("description", html.escape(self.description))

        return node

    def is_valid(self):
        """Returns whether or not a condition is fully specified.

        :return True if the condition is properly specified, False otherwise
        """
        return super().is_valid() and bool(self.key)

    def __str__(self):
        return f"State Condition: [{self.key}] comparison: {self.comparison}"

    def to_html(self) -> str:
        """html output version"""
        from gremlin.reporting import ReportTable

        table = ReportTable(cellpadding=4)
        table.addField("Condition", "State")
        table.addField("Comparison", self.comparison)
        table.addField("State", self.key)
        table.addField("Ignore release", "Yes" if self.ignore_release else "No")
        if self.description:
            table.addField("Description", self.description)
        return table.to_html()


class StateConditionWidget(AbstractConditionWidget):
    """state condition UI"""

    def __init__(
        self, condition: AbstractCondition | BaseAbstractCondition, remove_callback: Callable | None = None, extra_data: dict | None = None, parent=None
    ):

        super().__init__(condition, remove_callback=remove_callback, extra_data=extra_data, parent=parent)
        self.input_event = None
        self.setTitle("State Condition")

    def _create_ui(self, extra_data: dict | None = None):
        if not Shiboken.isValid(self):
            return
        self.delete_button_widget = Buttons.getDeleteWidget(
            callback=self.handle_remove,
            tooltip="Delete condition",
        )
        widget = getHContainer(self.delete_button_widget, left_stretch=True, widget_only=True)
        self.main_layout.addWidget(widget)

        self.state_selector = QDataComboBox()
        self.state_selector.currentIndexChanged.connect(self._state_changed)
        self.state_description_widget = QtWidgets.QLabel()
        widget = getHContainer(["State:", self.state_selector], widget_only=True)
        self.main_layout.addWidget(widget)

        widget = getHContainer(["Description:", self.state_description_widget], widget_only=True)
        self.main_layout.addWidget(widget)

        self.comparison_dropdown = QDataComboBox()
        self.comparison_dropdown.addItem("Pressed")
        self.comparison_dropdown.addItem("Released")
        self.comparison_dropdown.setWidthToContent()
        if self.condition.comparison:
            self.comparison_dropdown.setCurrentText(self.condition.comparison.capitalize())
        self.comparison_dropdown.currentTextChanged.connect(self._comparison_changed_cb)

        self.key_label = QtWidgets.QLabel("")

        self.grid_widget = QtWidgets.QWidget()
        self.grid_layout = QtWidgets.QGridLayout(self.grid_widget)
        self.grid_layout.addWidget(QtWidgets.QLabel("Activate if"), 0, 0)
        self.grid_layout.addWidget(self.key_label, 0, 1)
        self.grid_layout.addWidget(QtWidgets.QLabel("is"), 0, 2)
        self.grid_layout.addWidget(self.comparison_dropdown, 0, 3, alignment=QtCore.Qt.AlignLeft)
        self.grid_layout.addWidget(QtWidgets.QWidget(), 0, 4)

        self.ignore_release_widget = QtWidgets.QCheckBox("Apply condition on press only")
        self.ignore_release_widget.setToolTip(
            "When enabled, the condition will only apply to a press (on) event and always succeed on a release (off) event.\nThis option only has meaning on press events."
        )
        self.ignore_release_widget.setChecked(self.condition.ignore_release)
        self.ignore_release_widget.clicked.connect(self._ignore_release_cb)

        self.grid_layout.addWidget(self.ignore_release_widget, 0, 5)

        self.grid_layout.setColumnStretch(5, 2)

        self.main_layout.addWidget(self.grid_widget)

        self.populate_selector()

    @QtCore.Slot(bool)
    def _ignore_release_cb(self, checked: bool):
        self.condition.ignore_release = checked

    def setDescription(self, value):
        self.state_description_widget.setText(value if value else "n/a")

    @QtCore.Slot()
    def _state_changed(self):
        if Shiboken.isValid(self.state_selector):
            data = self.state_selector.currentData()
            description = data.description
            self.setDescription(description)
            self.condition.key = data.key
            self.condition.description = description

    @QtCore.Slot(str)
    def _comparison_changed_cb(self, text):
        """Updates the comparison operation to use.

        :param text the new comparison operation name
        """
        self.condition.comparison = text.lower()

    def populate_selector(self):
        """updates the available states"""

        with QtCore.QSignalBlocker(self.state_selector):
            self.state_selector.clear()
            sd = gremlin.ui.state_device.StateData()
            for key, data in sd.getStates().items():
                self.state_selector.addItem(key, data)

            self.state_selector.setWidthToContent()

            key = self.condition.key
            if key:
                index = self.state_selector.findText(key)
                if index >= 0:
                    self.state_selector.setCurrentIndex(index)
            else:
                # pick the first as the default
                self.condition.key = self.state_selector.currentText()

            if self.state_selector.count():
                data = self.state_selector.currentData()
                description = data.description
                self.setDescription(description)
                self.condition.description = description


class StateInputItemModel(gremlin.input_item.AdvancedInputItemListModel):
    """data model for state inputs"""

    def __init__(
        self,
        profile: gremlin.base_profile.Profile,
        custom_load_handler: Callable | None = None,
        custom_filter_handler: Callable | None = None,
        custom_change_handler: Callable | None = None,
        item_changed_handler: Callable | None = None,
    ):

        self.revealed_input_guid = None
        super().__init__(
            profile=profile,
            device_guid=StateDeviceTabWidget.device_guid,
            mode=gremlin.shared_state.master_mode,
            allowed_types=[InputType.State],
            custom_load_handler=custom_load_handler,
            custom_change_handler=custom_change_handler,
            custom_filter_handler=custom_filter_handler,
            show_master_mode=True,
        )

        if item_changed_handler:
            self.addOnItemChangedCallback(item_changed_handler)

    def _handle_custom_filter(self, item, filter=gremlin.input_item.InputItemListModel.DEFAULT_FILTER):
        if filter == self.DEFAULT_FILTER and self.revealed_input_guid == item.guid:
            return True
        return super()._handle_custom_filter(item, filter)


@SingletonDecorator
class StateData:
    """holds state information"""

    changed = Signal(object)  # fires when the value changes (StateInputItem)
    crud = Signal()  # fires when a state is added or removed or changed
    key_changed = Signal(object, str, str)  # fires when a state key changes [StateInputItem, old_name, new_name]
    expression_changed = Signal(object)  # fires when a state expression changes (if the state is an expression state)

    def __init__(self):
        # super().__init__()
        self._data = {}
        self._id_map = {}
        self.changed.connect(self._state_changed)
        el = gremlin.event_handler.EventListener()
        el.profile_start.connect(self._reset)
        el.profile_unloaded.connect(self._handle_profile_unload)
        self._state_change_callbacks = {}
        self._hooked_states = set()

    def registerStateChangeCallback(self, key: str, callback: Callable[[StateInputItem], None]):
        """registers a callback to be invoked when a state changes"""
        key = key.casefold().strip()
        if key not in self._state_change_callbacks:
            self._state_change_callbacks[key] = []
        if callback not in self._state_change_callbacks[key]:
            self._state_change_callbacks[key].append(callback)

    def unregisterStateChangeCallback(self, key: str, callback):
        """unregisters a previously registered state change callback"""
        key = key.casefold().strip()
        callbacks = self._state_change_callbacks.get(key)
        if callbacks and callback in callbacks:
            callbacks.remove(callback)
            if not callbacks:
                self._state_change_callbacks.pop(key, None)

    def _fire_callbacks(self, state: StateInputItem):
        """invokes all registered state change callbacks for the given state"""
        key = state.key
        # syslog.info(f"State Fire change callbacks: [{key}] -> {gremlin.util.ansiBool(state.value)}")
        for callback in tuple(self._state_change_callbacks.get(key, ())):
            callback(state)

    def _handle_profile_unload(self):
        """occurs on profile unload before a new profile is loaded"""

        self.clear(emit=False)
        verbose = gremlin.config.Configuration().verbose_mode_state
        if verbose:
            syslog.info("STATE: clear data")
        sc = StateCategories()
        sc.clear()

    def _reset(self):
        """reset states to default values"""
        to_evaluate = []
        verbose = gremlin.config.Configuration().verbose_mode_state
        for state in self._data.values():
            if state.expression:
                # initial evaluation
                to_evaluate.append(state)
            else:
                state._suppress_exclusive = True
                try:
                    state.value = state.default_value
                finally:
                    state._suppress_exclusive = False
                if verbose:
                    syslog.info(f"STATE: profile start [{state.key}] set initial value to: [{'ON/PRESSED' if state.value else 'OFF/RELEASED'}]")

        # evaluate expressions based on initial data values
        if verbose:
            syslog.info("STATE: profile start expressions:")
        for state in to_evaluate:
            state.evaluate(force=True)
            if verbose:
                syslog.info(f"\t[{state.key}] expression: {state.value}")

        # output profile start values
        syslog.info("Startup state values:")
        sd = gremlin.ui.state_device.StateData()
        if sd.getCount():
            sd.dumpStates()
        else:
            syslog.info("\tNo states defined.")

    def _register(self, key: str, value=None, description=None) -> StateInputItem:
        """registers a new state"""
        if not key:
            return None
        key = key.casefold().strip()
        if key in self._data:
            # already in the list
            return self._data[key]

        state = StateInputItem(key, value, description)
        self._add_state(state)
        return state

    def _add_state(self, state: StateInputItem, *, emit=True):
        if state not in self._hooked_states:
            self._hooked_states.add(state)
            state.changed.connect(self._handle_state_changed)
        self._data[state.key] = state
        self._id_map[state.id] = state
        if emit and not gremlin.shared_state.profile_loading:
            self.crud.emit()

    def _handle_state_changed(self, state: StateInputItem):
        """called when a state change occurs"""
        self._fire_callbacks(state)  # fire registered callbacks to the state manager on state change

    def getCount(self) -> int:
        """returns the number of registered states"""
        return len(self._data)

    def dumpStates(self):
        """dumps current states to the log file"""
        syslog.info("Current states:")
        state: StateInputItem
        for state in self._data.values():
            syslog.info(f"\t{state.key}: {gremlin.util.ansiText('on', 'green') if state.value else gremlin.util.ansiText('off', 'red')}")

    def update_key(self, state, old_name, new_name):
        """occurs on a key change"""
        if state.id not in self._id_map:
            self._id_map[state.id] = state
        if state not in self._hooked_states:
            self._hooked_states.add(state)
            state.changed.connect(self._handle_state_changed)
        self._data[new_name] = state
        old_key = (old_name or "").casefold().strip()
        new_key = (new_name or "").casefold().strip()
        if old_key and new_key and old_key != new_key:
            for other in self._data.values():
                if other is state or not other.exclusive_keys:
                    continue
                keys = other.exclusive_keys
                if old_key in keys:
                    other.exclusive_keys = [new_key if k == old_key else k for k in keys]
            state.exclusive_keys = [k for k in state.exclusive_keys if k != new_key]
        self.key_changed.emit(state, old_name, new_name)
        # remove the old state AFTER updates or things referencing the old state won't find it
        if old_name in self._data:
            del self._data[old_name]
        if not gremlin.shared_state.profile_loading:
            self.crud.emit()

    def getCategories(self) -> list[str]:
        """returns a list of all categories"""
        categories = set()
        for state in self._data.values():
            if state.category:
                categories.add(state.category.name)
        return sorted(categories)

    def getAttributes(self) -> list[str]:
        """returns a list of all attributes"""
        attributes = set()
        for state in self._data.values():
            state_attributes = state.attributes or []
            if state_attributes:
                attributes.update(state_attributes)
        return sorted(attributes)

    def set_exclusive_group(self, anchor: StateInputItem, peer_keys: list[str] | None):
        """Rebuild one mutually exclusive clique from *anchor* + *peer_keys*.

        Every member gets the same exclusive set (minus itself). Former peers
        that drop out of the group are cleared. Expression states are ignored.
        """
        if anchor is None:
            return
        previous_keys = set(anchor.exclusive_keys or [])
        if anchor.key:
            previous_keys.add(anchor.key.casefold().strip())
        for key in list(previous_keys):
            peer = self.getState(key)
            if peer is None:
                continue
            previous_keys.update(peer.exclusive_keys or [])
            if peer.key:
                previous_keys.add(peer.key.casefold().strip())

        members: list[StateInputItem] = []
        if not anchor.isExpression:
            members.append(anchor)
        for key in _normalize_exclusive_keys(peer_keys, anchor.key):
            peer = self.getState(key)
            if peer is None or peer is anchor or peer.isExpression:
                continue
            if peer not in members:
                members.append(peer)
        member_keys = {(m.key or "").casefold().strip() for m in members if m.key}

        if len(members) < 2:
            for key in previous_keys:
                other = self.getState(key)
                if other is not None:
                    other.exclusive_keys = [k for k in other.exclusive_keys if k not in previous_keys]
            return

        for member in members:
            member.exclusive_keys = sorted(k for k in member_keys if k != member.key)
        for key in previous_keys:
            if key in member_keys:
                continue
            other = self.getState(key)
            if other is None:
                continue
            other.exclusive_keys = [k for k in other.exclusive_keys if k not in previous_keys and k not in member_keys]

    def clear_exclusive_group(self, state: StateInputItem | str | None):
        """Remove *state* from every peer exclusive list and clear its own."""
        if state is None:
            return
        if isinstance(state, str):
            state = self.getState(state)
        if state is None:
            return
        peers = list(state.exclusive_keys or [])
        self_key = (state.key or "").casefold().strip()
        state.exclusive_keys = []
        for key in peers:
            peer = self.getState(key)
            if peer is None:
                continue
            peer.exclusive_keys = [k for k in peer.exclusive_keys if k != self_key]

    def _expression_changed(self, state):
        self.expression_changed.emit(state)

    def register(self, key: str, value=None, description=None) -> StateInputItem:
        """registers a new state"""
        item = self._register(key, value, description)
        if item:
            self._sort()
        return item

    def unregister(self, key: str):
        """removes a state from the list"""
        key = key.casefold().strip()
        if key in self._data:
            state = self._data[key]
            self.clear_exclusive_group(state)

            state.unhook()
            state.changed.disconnect(self._handle_state_changed)
            if state in self._hooked_states:
                self._hooked_states.remove(state)

            id = state.id
            del self._data[key]
            del self._id_map[id]

    def value(self, key: str):
        """gets the state value"""
        key = key.casefold().strip()
        if key in self._data:
            return self._data[key].value or False
        return False

    def toggle(self, key: str):
        """toggles a state"""

        key = key.casefold().strip()
        if key in self._data:
            state = self._data[key]
            if state not in self._hooked_states:
                self._hooked_states.add(state)
                state.changed.connect(self._handle_state_changed)
            return self._data[key].toggle()
        return None

    def add(self, data: StateInputItem, emit=True):
        if data and data.key not in self._data:
            self._add_state(data)
            self._sort()

    def _sort(self):
        self._data = dict(sorted(self._data.items()))

    def getStates(self) -> dict:
        """gets state map"""
        return self._data

    def getCategory(self, key: str) -> StateCategory:
        """gets the category of a state"""
        key = key.casefold().strip()
        if key in self._data:
            return self._data[key].category
        return None

    def getStateNames(self):
        """gets the list of states currently defined"""
        return list(self._data.keys())

    def getInputItems(self):
        """gets a dict of input items for each state in the current profile"""
        input_items = {}
        for key, item in self._data.items():
            input_items[key] = item
        return input_items

    def getState(self, key: str) -> StateInputItem:
        """gets a state object for the given state name"""
        if key:
            key = key.casefold().strip()
            if key in self._data:
                return self._data[key]
        return None

    def getStateById(self, id: str) -> StateInputItem:
        """locates a state by id, None if not found"""
        if id in self._id_map:
            return self._id_map[id]
        sid = str(id).strip() if id is not None else ""
        if not sid:
            return None
        compact = sid.replace("-", "").replace("{", "").replace("}", "").casefold()
        for key, state in self._id_map.items():
            raw = str(key)
            if raw == sid or str(getattr(state, "id", "")) == sid:
                return state
            other = raw.replace("-", "").replace("{", "").replace("}", "").casefold()
            if compact and other == compact:
                return state
        return None

    def setValue(self, key: str, value, emit=True, force=False):
        """sets state value (and registers if needed)"""
        key = key.casefold().strip()
        verbose = gremlin.config.Configuration().verbose_mode_state
        if key in self._data:
            if verbose:
                syslog.info(f"STATE SET: set state [{key}] -> {value}")
            state = self._data[key]
            if state not in self._hooked_states:
                self._hooked_states.add(state)
                state.changed.connect(self._handle_state_changed)
            state.setValue(value, force)
        else:
            syslog.error(f"STATE: latch state: [{key}] not found")

    def getValue(self, key: str):
        """gets the state value"""
        key = key.casefold().strip()
        if key in self._data:
            return self._data[key].value
        return None

    def latch(self, key: str, delay: float):
        key = key.casefold().strip()
        verbose = gremlin.config.Configuration().verbose_mode_state

        if key in self._data:
            if verbose:
                syslog.info(f"STATE SET: latch state [{key}] delay: [{delay:0.3f}]")
            self._data[key].latch(delay)
        else:
            syslog.error(f"STATE: latch state: [{key}] not found")

    def description(self, key: str) -> str:
        """gets the description for the state"""
        key = key.casefold().strip()
        if key in self._data:
            return self._data[key].description
        return None

    def sorted_keys(self) -> list:
        """returns the keys in the state data sorted alphabetically"""
        return list(self._data.keys())

    def setDescription(self, key: str, description: str, emit=True):
        """sets the description on a state"""
        key = key.casefold().strip()
        if key in self._data and self._data[key].description != description:
            self._data[key].SetDescription(description)
            if self.emit:
                self.changed.emit(self._data[key])

    def exists(self, key: str | StateInputItem):
        """true if the key exists in the state data"""
        if isinstance(key, str):
            key = key.casefold().strip()
            return key in self._data

        data: StateInputItem = key
        if data.id in self._data.items():
            return True
        return data.key in self._data

    def isUsed(self, key: str | StateInputItem, return_usage: bool = False):
        """examines the profile to see if the state is referenced in a mapping or an expression

        :param key: state or state name (key)
        :param include_usage_data: if set, returns a (used : bool, where_used_name_list : list).  if not set returns used : bool


        """
        if isinstance(key, str):
            key = key.casefold().strip()

            if key not in self._data:
                return False

            state = self._data[key]

        else:
            state = key

        used_list = []
        key = state.key
        used = False
        # check other states for expressions
        other: StateInputItem
        for other in self._data.values():
            if not other.isExpression or other == state:
                continue
            if state in other.getDependencies():
                if return_usage:
                    used_list.append(f"Expression: State [{other.key}] Expression: [{other.expression}]")
                else:
                    return True  # used as a state in another's expression

        def _action_callback(action, extra_data: dict | None = None):
            nonlocal used, key, used_list
            if action.key == key:
                used = True  # state is used
                input_item = action.get_input_item()
                if return_usage:
                    used_list.append(f"Map to State: Device [{input_item.device_name}] Input [{input_item.display_name}]")
                else:
                    return False  # stop further processing
            return True

        def _condition_callback(input_item, owner, condition, extra_data: dict | None = None):
            nonlocal used, key, used_list
            import gremlin.input_item

            if isinstance(condition, BaseStateCondition) and condition.key == key:
                used = True  # state is used
                if return_usage:
                    stub = "Container" if isinstance(owner, gremlin.input_item.AbstractContainer) else "Action"
                    used_list.append(f"{stub} Condition: Device [{input_item.device_name}] Input [{input_item.display_name}] in [{owner.name}]")
                else:
                    return False  # stop further processing
            return True

        # look for map to state actions using this state in the profile
        profile: gremlin.base_profile.Profile = gremlin.shared_state.current_profile
        profile.filter_actions("map_to_state", _action_callback)

        # look for conditions using this state in the profile
        profile.filter_conditions(_condition_callback)
        if return_usage:
            return (used, used_list)
        return used

    def filterData(self, state: StateInputItem | str, filter: str) -> bool:
        """applies a filter to a state"""
        import fnmatch

        if isinstance(state, str):
            key = state.casefold().strip()
        else:
            key = state.key
        filter = filter.casefold().strip()
        if filter in key.casefold():
            return True
        return fnmatch.fnmatch(key, filter)

    def clear(self, *, emit=True):
        """clears all data"""
        had_states = bool(self._data)
        for state in self._hooked_states:
            state.changed.disconnect(self._handle_state_changed)
            state.unhook()
        self._hooked_states.clear()
        self._data.clear()
        self._id_map.clear()
        if had_states and emit and not gremlin.shared_state.profile_loading:
            self.crud.emit()

    def remove(self, state: StateInputItem | str):

        if isinstance(state, str):
            key = state.casefold().strip()
        else:
            key = state.key
        if key in self._data:
            data = self._data[key]
            self.clear_exclusive_group(data)
            if data in self._hooked_states:
                data.changed.disconnect(self._handle_state_changed)
                self._hooked_states.remove(data)
            data.unhook()
            del self._data[key]
            del self._id_map[data.id]
            if not gremlin.shared_state.profile_loading:
                self.crud.emit()

    def removeId(self, id: str):
        if id in self._id_map:
            data = self._id_map[id]
            self.clear_exclusive_group(data)
            data.unhook()
            key = data.key
            del self._data[key]
            del self._id_map[data.id]

    def index(self, item):
        """gets the index of the item in the current list"""
        if item.key in self._data:
            keys = list(self._data.keys())
            return keys.index(item.key)
        return -1

    def createDefault(self, count=5):
        """creates default states"""
        for index in range(count):
            key = f"default_{index + 1}"
            self._register(key, False, f"Default state {index + 1}")
        self._sort()

    def __iter__(self):
        return self._data.__iter__()

    def __next__(self):
        return self._data.__next__()

    def __len__(self):
        return len(self._data)

    def __getitem__(self, key):
        if key in self._data:
            return self._data[key]
        return None

    def to_xml(self):
        """persists the data to XML"""
        verbose = gremlin.config.Configuration().verbose_mode_state
        if verbose:
            syslog.info(f"Persisting states to XML - state count: {len(self._data)}")
        root = ElementTree.Element("states")
        for key in self._data:
            item = self._data[key]
            if item:
                node = item.to_xml()
                if node is not None:
                    root.append(node)

        # save defined categories to the state node
        sc = StateCategories()
        node = sc.to_xml()
        root.append(node)
        return root

    def __deepcopy__(self, memo):
        # deep copy returns self as this is a singleton object
        return self

    def from_xml(self, root, data=None, extra_data=None):
        """reads saved data"""

        self.clear(emit=False)

        # read categories first
        categories = root.find("categories")
        if categories is not None:
            sc = StateCategories()
            sc.from_xml(categories)

        # State actions can reference themselves or any State declared later in the XML.
        mappings = []
        for node in root.findall("state"):
            item = StateInputItem()
            item.from_xml(node, data, extra_data, defer_containers=True)
            self._add_state(item, emit=False)
            mappings.append((item, node))

        for item, node in mappings:
            item._load_containers_from_xml(node, extra_data)

    @QtCore.Slot(object)
    def _state_changed(self, input_item: StateInputItem):
        """called when a state changes"""
        if not gremlin.shared_state.is_running:
            return
        verbose = gremlin.config.Configuration().verbose_mode_state
        if verbose:
            syslog.info(f"STATE CHANGE: [{input_item.key}] value: {input_item.value}")
        event = gremlin.event_handler.Event(
            event_type=InputType.State,
            device_guid=StateDeviceTabWidget.device_guid,
            identifier=input_item.input_id,
            value=input_item.value,
            curved_value=None,
            raw_value=None,
            is_axis=False,
            is_virtual=True,
            is_pressed=input_item.value,
            override_input_type=InputType.JoystickButton,  # tell actions we're a button
            extra_data={"input_item": input_item},
        )
        eh = gremlin.event_handler.EventHandler()
        eh.execute_event(event)

        self._fire_callbacks(input_item.key, input_item.value)


class CategoryModel(QtCore.QAbstractListModel):
    """
    A custom list model that stores and provides a list of strings to a QListView.
    """

    def __init__(self, data=None, parent=None):
        super().__init__(parent)
        self._data = {}
        cb = StateCategories()
        self._source = data
        self._default_category = cb.default()
        self._category_names = []
        if data:
            for index, item in enumerate(data):
                self._data[index] = item

        self._update()

    def _update(self):
        self._category_names = []
        for item in self._data.values():
            self._category_names.append(item.name)

    def rowCount(self, parent=None):
        """Returns the number of rows in the model."""
        return len(self._data)

    def data(self, index, role=QtCore.Qt.DisplayRole):
        """
        Retrieves the data for a given item and role.
        """
        if not index.isValid() or not (0 <= index.row() < self.rowCount()):
            return None

        if role == QtCore.Qt.DisplayRole:
            item = self._data[index.row()]
            return item.text()

        elif role == QtCore.Qt.EditRole:
            return self._data[index.row()]
        elif role == QtCore.Qt.UserRole:
            return len(self._data[index.row()])
        return None

    def setData(self, index, value, role=QtCore.Qt.EditRole):
        """
        Sets the data for a given item and role.
        """
        if not index.isValid() or not (0 <= index.row() < self.rowCount()):
            return False

        if role == QtCore.Qt.EditRole:
            self._data[index.row()].name = value
            self._update()
            self.dataChanged.emit(index, index, [role])
            return True
        return False

    def flags(self, index):
        """
        Returns the item flags for a given index.
        """
        if not index.isValid():
            return QtCore.Qt.NoItemFlags

        # Make items selectable and editable
        return QtCore.Qt.ItemIsSelectable | QtCore.Qt.ItemIsEnabled | QtCore.Qt.ItemIsEditable

    def addData(self, item, role=QtCore.Qt.EditRole):
        """adds an item to the model"""
        if item.name not in self._category_names:
            self.beginResetModel()
            index = len(self._data)
            self._data[index] = item
            self._update()
            self.dataChanged.emit(index, index, [role])
            self.endResetModel()

    def itemAt(self, index):
        if index in self._data:
            return self._data[index]
        return

    @property
    def items(self):
        """gets the data in the model"""
        return self._data.values()

    def getItems(self):
        return self._data

    def getCategoryNames(self):
        """gets the list of categories by name"""
        return self._category_names

    def clear(self):
        self._data.clear()
        self._update()


class StateCategoryEditorDelegate(QtWidgets.QStyledItemDelegate):
    def __init__(self, parent=None):
        super().__init__(parent)
        cb = StateCategories()
        self._default_category = cb.default()

    def createEditor(self, parent, option, index):
        # Create and return the custom editor widget
        category = index.data(QtCore.Qt.EditRole)
        editor = StateCategoryEditor(category.name, parent)
        return editor

    def setModelData(self, editor, model, index):
        value = editor.text()
        if not value or not value.strip():
            MessageBox(title="Category Error", prompt="Category name cannot be blank.")
            return

        model.setData(index, value, QtCore.Qt.EditRole)


class StateCategoryEditor(QtWidgets.QDialog):
    def __init__(self, text=None, parent=None):
        super().__init__(parent)
        self.setModal(True)

        self._widget = QtWidgets.QLineEdit(text)
        self.ok_widget = QtWidgets.QPushButton("Ok")
        self.cancel_widget = QtWidgets.QPushButton("Cancel")

        widget = getHContainer([self.ok_widget, self.cancel_widget], left_stretch=True, widget_only=True)

        self.ok_widget.clicked.connect(self.accept)
        self.cancel_widget.clicked.connect(self.reject)

        main_layout = QtWidgets.QVBoxLayout(self)
        main_layout.addWidget(self._widget)
        main_layout.addWidget(widget)

        self._widget.setFocus()

    def showEvent(self, event):
        # Show the dialog at the current mouse position
        geom = self.frameGeometry()
        geom.moveCenter(QtGui.QCursor.pos())
        self.setGeometry(geom)
        super().showEvent(event)

    def text(self) -> str:
        return self._widget.text()

    def setText(self, text: str):
        self._widget.setText(text)


class StateCategoryListView(QtWidgets.QListView):
    edited = Signal()  # issued when edited
    lostFocus = Signal()  # issued on loss of focus

    def __init__(self, parent=None):
        super().__init__(parent)
        self.delegate = StateCategoryEditorDelegate(self)
        self.setItemDelegate(self.delegate)

        self.delegate.closeEditor.connect(self.handle_editor_closed)

    def handle_editor_closed(self, editor, hint):
        self.edited.emit()

    def focusOutEvent(self, event):
        self.lostFocus.emit()
        return super().focusOutEvent(event)


class StateCategoryConfigDialog(QShowAtCursorDialog):
    """dialog showing the category configuration options"""

    def __init__(self, parent=None):
        """
        :param index - the input item index zero based
        :param identifier - the input item identifier
        """

        super().__init__(self.__class__.__name__, parent=parent)

        main_layout = QtWidgets.QVBoxLayout(self)
        self.setWindowTitle("Category Editor")
        self.setWindowModality(QtCore.Qt.ApplicationModal)
        self._parent = parent  # list view

        self._cm = StateCategories()
        self._default_category = self._cm.default()

        categories = [item for item in self._cm.getCategories().values()]
        self._model = CategoryModel(categories)

        self._category_names = self._cm.getCategoryNames()
        self._last_selected_category = None  # holds the last category selection

        self._list_view = StateCategoryListView()
        self._list_view.setModel(self._model)
        self._list_view.setSelectionMode(QtWidgets.QAbstractItemView.ExtendedSelection)
        self._list_view.edited.connect(self._handle_edited)
        self._list_view.selectionModel().selectionChanged.connect(self._selection_changed)
        self._list_view.lostFocus.connect(self._list_lost_focus)

        main_layout.addWidget(self._list_view)

        # add button
        self._add_button = QtWidgets.QPushButton("Add")
        self._add_button.setToolTip("Adds a new category")
        icon = Icons.addIcon()
        self._add_button.setIcon(icon)
        self._add_button.clicked.connect(self._add_input_cb)

        self._delete_button = QtWidgets.QPushButton()
        icon = Icons.trashIcon()
        self._delete_button.setIcon(icon)
        self._delete_button.setMaximumWidth(24)
        self._delete_button.setToolTip("Deletes the selected items")
        self._delete_button.clicked.connect(self._delete_cb)

        self._edit_widget = QDataLineEdit()
        self._edit_widget.setTriggerOnFocusOnly(False)  # trigger on every character

        self._edit_widget.valueChanged.connect(self._new_category_changed_cb)

        widget = getHContainer([self._edit_widget, self._add_button, self._delete_button], "New Category:", widget_only=True)
        main_layout.addWidget(widget)

        self.ok_widget = QtWidgets.QPushButton("Ok")
        self.ok_widget.clicked.connect(self._ok_button_cb)

        self.cancel_widget = QtWidgets.QPushButton("Cancel")
        self.cancel_widget.clicked.connect(self._cancel_button_cb)

        widget = getHContainer([self.ok_widget, self.cancel_widget], left_stretch=True, widget_only=True)

        main_layout.addWidget(widget)

        self._edit_widget.setFocus()
        self._update()

    def _handle_edited(self):
        """called when the list view has been edited"""

    def _list_lost_focus(self):
        """on focus loss, clear selection"""

    def category(self) -> StateCategory:
        """gets the selected category"""
        category = self._cm.findByName(self._last_selected_category)
        return category

    def _selection_changed(self, selected, deselected):
        selected_indexes = self._list_view.selectedIndexes()
        # You can iterate through selected_indexes to get the data of selected items
        enabled = True
        for index in selected_indexes:
            category_name = index.data().casefold().strip()
            self._last_selected_category = category_name
            if category_name == self._default_category.name:
                enabled = False
                break
        self._delete_button.setEnabled(enabled)

    def _update(self):
        name = self._last_selected_category
        add_enabled = False
        if name:
            name = name.casefold().strip()
            if name == self._default_category.name:
                add_enabled = False
            else:
                add_enabled = True
        self._add_button.setEnabled(add_enabled)

        selected_indexes = self._list_view.selectedIndexes()
        self._delete_button.setEnabled(len(selected_indexes) > 0)

    @QtCore.Slot()
    def _delete_cb(self):
        """Callback executed when the delete button is pressed."""

        indices = self._list_view.selectedIndexes()
        if not indices:
            # nothing to do
            return

        rows = [idx.row() for idx in indices]
        keep = []
        items = self._model.items

        for index, category in enumerate(items):
            if index in rows:
                if category == self._default_category:
                    MessageBox(
                        title="Category Error",
                        prompt="The default category cannot be removed.",
                    )
                    return
                continue  # delete
            keep.append(category)  # keep

        deleteCount = len(items) - len(keep)
        if not deleteCount:
            # nothing to delete
            return

        # confirm box
        msg = "Delete the selected entries?" if deleteCount > 1 else "Delete the selected entry?"
        msgbox = ConfirmBox(prompt=msg)
        result = msgbox.show()

        if result == QtWidgets.QMessageBox.StandardButton.Yes:
            self._model.clear()
            for item in keep:
                self._model.addData(item)

            role = QtCore.Qt.EditRole
            self._model.dataChanged.emit(index, index, [role])

            # select the first item kept
            if keep:
                index = self._model.index(0)
                self._list_view.setCurrentIndex(index)

    @QtCore.Slot()
    def _new_category_changed_cb(self):
        """called on name change"""
        name = self._edit_widget.text()
        enabled = False
        if name:
            # check it's not the default
            name = name.casefold().strip()
            if name not in self._model.getCategoryNames():
                self._last_selected_category = name
                enabled = True

        self._add_button.setEnabled(enabled)

    @QtCore.Slot()
    def _add_input_cb(self):
        name = self._last_selected_category
        if name:
            name = name.casefold().strip()
        if name:
            if self._cm.findByName(name):
                MessageBox(title="Category Error", prompt=f"Category [{name}] already exists.")
            else:
                item = StateCategory(name)
                self._model.addData(item)
                self._new_category_changed_cb()

    def _ok_button_cb(self):
        """ok button pressed"""

        # update categories
        category_names = self._model.getCategoryNames()
        for category_name in category_names:
            category = self._cm.findByName(category_name)
            if not category:
                self._cm.addCategory(category_name)
        # remove categories that no longer exist
        for category_name in self._cm.getCategoryNames():
            if category_name not in category_names:
                self._cm.removeCategoryName(category_name)
        self.accept()

    def _cancel_button_cb(self):
        """cancel button pressed"""
        self.reject()

    def getCategories(self) -> list:
        """gets a list of edited categories"""
        categories = [item for item in self._model.items]
        return categories

    def populate_ui(self):
        self._list_view.items().clear()
        for category in self._cm.getCategories():
            item = QtWidgets.QListWidgetItem()
            item.setText(category.name)
            item.setData(category)
            self._list_view.addItem(item)

    def selectedCategory(self):
        if not self._last_selected_category:
            return self._default_category.name
        return self._last_selected_category


class StateAttributeEditorWidget(QtWidgets.QWidget):
    """edits the key-only attributes of a StateInputItem in a sortable list"""

    attributes_changed = QtCore.Signal()

    _KEY_ROLE = QtCore.Qt.ItemDataRole.UserRole

    def __init__(self, state: StateInputItem, parent=None):
        super().__init__(parent)
        self._state = state
        self._loading = False

        self._list = QtWidgets.QListWidget()
        self._list.setSelectionMode(QtWidgets.QAbstractItemView.SelectionMode.ExtendedSelection)
        self._list.itemChanged.connect(self._item_changed)
        self._list.itemSelectionChanged.connect(self._update_buttons)

        self._add_button = QDataPushButton("Add")
        self._add_button.clicked.connect(self._add_clicked)
        self._edit_button = QDataPushButton("Edit")
        self._edit_button.clicked.connect(self._edit_clicked)
        self._remove_button = QDataPushButton("Remove")
        self._remove_button.clicked.connect(self._remove_clicked)
        self._sort_button = QDataPushButton("Sort A-Z", checkable=True)
        self._sort_button.toggled.connect(self._sort_toggled)
        self._clear_button = Buttons.getDeleteWidget(callback=self._handle_clear, tooltip="Clear all attributes", color=Color().blueColor())
        self._copy_button = Buttons.getCopyWidget(callback=self._handle_copy, color=Color().yellowColor())
        self._paste_button = Buttons.getPasteWidget(
            callback=self._handle_paste, tooltip="Paste attributes from clipboard.\nThe pasted content should be text and contain one attribute per line."
        )

        QtWidgets.QApplication.clipboard().dataChanged.connect(self._update_paste_button)

        widgets = [self._add_button, self._edit_button, self._remove_button, self._sort_button, self._clear_button, self._copy_button, self._paste_button]
        button_widget = getHContainer(widgets, widget_only=True, auto_size=True)

        layout = QtWidgets.QVBoxLayout(self)
        layout.addWidget(self._list)
        layout.addWidget(button_widget)

        self._sort_ascending = True
        self._list.setSortingEnabled(True)
        self._list.sortItems(QtCore.Qt.SortOrder.AscendingOrder)
        self.reload()

    def _handle_copy(self):
        items = self._list.selectedItems()
        if items:
            keys = [item.data(self._KEY_ROLE) for item in items]
            QtWidgets.QApplication.clipboard().setText("\n".join(keys))

    def _handle_paste(self):
        text = QtWidgets.QApplication.clipboard().text()
        for key in text.splitlines():
            key = key.strip()
            if key and not self._state.hasAttribute(key):
                self._state.setAttribute(key, None)
                self._add_list_item(key)
        self.attributes_changed.emit()

    def _handle_clear(self):
        result = ConfirmBox(prompt="Clear all attributes?", informative_text="Are you sure you want to clear all attributes?", parent=self)
        if result:
            for key in self._state.getAttributeKeys():
                self._state.removeAttribute(key)
            self.reload()
            self.attributes_changed.emit()

    def reload(self):
        """loads the list from the state"""
        self._loading = True
        self._list.clear()
        for key in self._state.getAttributeKeys():
            self._add_list_item(key)
        self._loading = False
        self._update_buttons()

    def _add_list_item(self, key: str):
        item = QtWidgets.QListWidgetItem(key)
        item.setFlags(item.flags() | QtCore.Qt.ItemFlag.ItemIsEditable)
        item.setData(self._KEY_ROLE, key)
        self._list.addItem(item)
        return item

    def _clipboard_valid(self):
        clipboard = QtWidgets.QApplication.clipboard()
        mime_data = clipboard.mimeData()
        if mime_data is None or not mime_data.hasText():
            return False
        for mime_type in mime_data.formats():
            if "xml" in mime_type.lower():
                return False
        text = mime_data.text()
        stripped_text = text.strip()
        return bool(stripped_text) and not stripped_text.startswith("<")

    def _update_paste_button(self):
        self._paste_button.setEnabled(self._clipboard_valid())

    def _update_buttons(self):
        selected = len(self._list.selectedItems())
        has_items = self._list.count() > 0

        self._edit_button.setEnabled(selected == 1)
        self._remove_button.setEnabled(selected > 0)
        self._copy_button.setEnabled(has_items)
        self._update_paste_button()
        self._clear_button.setEnabled(has_items)

    def _add_clicked(self):
        text, ok = QtWidgets.QInputDialog.getMultiLineText(self, "Add attributes", "Attribute names (one per line):")
        if not ok:
            return
        added = False
        self._loading = True
        for key in (line.strip() for line in text.splitlines()):
            if not key or self._state.hasAttribute(key):
                continue
            self._state.setAttribute(key, None)
            self._add_list_item(key)
            added = True
        self._loading = False
        if added:
            self.attributes_changed.emit()

    def _edit_clicked(self):
        items = self._list.selectedItems()
        if len(items) == 1:
            self._list.editItem(items[0])

    def _remove_clicked(self):
        for item in self._list.selectedItems():
            self._state.removeAttribute(item.data(self._KEY_ROLE))
            self._list.takeItem(self._list.row(item))
        self.attributes_changed.emit()

    def _sort_toggled(self, checked: bool):
        order = QtCore.Qt.SortOrder.DescendingOrder if checked else QtCore.Qt.SortOrder.AscendingOrder
        self._sort_button.setText("Sort Z-A" if checked else "Sort A-Z")
        self._list.sortItems(order)

    def _item_changed(self, item: QtWidgets.QListWidgetItem):
        if self._loading:
            return
        old_key = item.data(self._KEY_ROLE)
        new_key = item.text().strip()
        self._loading = True
        try:
            if new_key == old_key:
                item.setText(old_key)
            elif not new_key or self._state.hasAttribute(new_key):
                item.setText(old_key)  # blank or duplicate - revert
            else:
                value = self._state.getAttribute(old_key)
                self._state.removeAttribute(old_key)
                self._state.setAttribute(new_key, value)
                item.setText(new_key)
                item.setData(self._KEY_ROLE, new_key)
                self.attributes_changed.emit()
        finally:
            self._loading = False


class StateExclusivePickerDialog(QShowAtCursorDialog):
    """Multi-select popup to choose mutually exclusive peer states."""

    def __init__(self, current_key: str, selected_keys: list[str] | None = None, parent=None):
        super().__init__(self.__class__.__name__, parent=parent)
        self.setWindowTitle("Mutually Exclusive States")
        self.setWindowModality(QtCore.Qt.ApplicationModal)
        self.setMinimumSize(420, 480)
        self._current_key = (current_key or "").casefold().strip()
        self._selected = set(_normalize_exclusive_keys(selected_keys, self._current_key))
        self._search = ""
        self._category = None

        layout = QtWidgets.QVBoxLayout(self)
        hint = QtWidgets.QLabel(
            f"Select states that cannot be On at the same time as <b>{html.escape(current_key or '(this state)')}</b>. Expression states are not listed.",
            self,
        )
        hint.setWordWrap(True)
        layout.addWidget(hint)

        self._search_widget = QDataLineEdit()
        self._search_widget.setPlaceholderText("Search…")
        layout.addWidget(getHContainer(["Search:", self._search_widget], widget_only=True))

        self._list = QtWidgets.QListWidget(self)
        self._list.setSelectionMode(QtWidgets.QAbstractItemView.NoSelection)
        self._count_widget = QtWidgets.QLabel("", self)

        cm = StateCategories()
        self._category_widget = cm.getSelector(None, cm.default())
        with QtCore.QSignalBlocker(self._category_widget):
            self._category_widget.insertItem(0, "(all categories)", None)
            self._category_widget.setCurrentIndex(0)
        layout.addWidget(getHContainer(["Category:", self._category_widget], widget_only=True))
        layout.addWidget(self._list, 1)
        layout.addWidget(self._count_widget)

        ok = QtWidgets.QPushButton("Ok")
        ok.clicked.connect(self.accept)
        cancel = QtWidgets.QPushButton("Cancel")
        cancel.clicked.connect(self.reject)
        layout.addWidget(getHContainer([ok, cancel], left_stretch=True, widget_only=True))

        self._list.itemChanged.connect(self._item_changed)
        self._search_widget.textChanged.connect(self._search_changed)
        self._category_widget.currentIndexChanged.connect(self._category_changed)
        self._rebuild_list()

    def selected_keys(self) -> list[str]:
        return sorted(self._selected)

    def _search_changed(self, text: str):
        self._search = text or ""
        self._rebuild_list()

    def _category_changed(self, *_args):
        self._category = self._category_widget.currentData()
        self._rebuild_list()

    def _rebuild_list(self):
        if not hasattr(self, "_list") or self._list is None:
            return
        with QtCore.QSignalBlocker(self._list):
            self._list.clear()
            sd = StateData()
            decorated = gremlin.util.decorate_filter(self._search) if self._search else None
            shown = 0
            for state in sd.getStates().values():
                if not state or state.isExpression:
                    continue
                state_key = (state.key or "").casefold().strip()
                if not state_key or state_key == self._current_key:
                    continue
                if self._category is not None and state.category != self._category:
                    continue
                if decorated and not (fnmatch.fnmatch(state_key, decorated) or self._search.casefold() in state_key):
                    continue
                item = QtWidgets.QListWidgetItem(state.key)
                item.setFlags(item.flags() | QtCore.Qt.ItemIsUserCheckable)
                item.setCheckState(QtCore.Qt.Checked if state_key in self._selected else QtCore.Qt.Unchecked)
                item.setData(QtCore.Qt.UserRole, state_key)
                desc = (state.description or "").strip()
                if desc:
                    item.setToolTip(desc)
                self._list.addItem(item)
                shown += 1
        if hasattr(self, "_count_widget") and self._count_widget is not None:
            self._count_widget.setText(f"{shown} state(s) · {len(self._selected)} selected")

    def _item_changed(self, item: QtWidgets.QListWidgetItem):
        key = item.data(QtCore.Qt.UserRole)
        if not key:
            return
        if item.checkState() == QtCore.Qt.Checked:
            self._selected.add(key)
        else:
            self._selected.discard(key)
        self._count_widget.setText(f"{self._list.count()} state(s) · {len(self._selected)} selected")


class StateInputConfigDialog(QShowAtCursorDialog):
    """dialog showing the state input configuration options"""

    def __init__(
        self,
        state: StateInputItem,
        ref_state: StateInputItem,
        edit_mode: bool,
        parent=None,
    ):
        """
        :param index - the input item index zero based
        :param identifier - the input item identifier
        """

        super().__init__(self.__class__.__name__, parent=parent)

        gremlin.shared_state.push_suspend_highlighting()  # prevent device highlight changes while editing a state

        # self._sequence = InputKeyboardModel(sequence=sequence)
        self.setWindowTitle("State Editor")
        self.setWindowModality(QtCore.Qt.ApplicationModal)
        self._parent = parent  # list view
        self._is_edit = edit_mode  # edit mode vs new mode

        el = gremlin.event_handler.EventListener()

        main_layout = QtWidgets.QVBoxLayout()
        self.setLayout(main_layout)

        self._config_widget, self._config_layout = getGridContainer()
        self.data = state
        self.ref_data = ref_state  # reference state
        self._exclusive_keys = list(state.exclusive_keys or [])
        self._exclusive_enabled = bool(self._exclusive_keys)

        self._name_widget = QDataLineEdit()
        self._name_widget.setText(state.key)
        self._name_widget.textChanged.connect(self._name_changed)

        self._is_expression_widget = QtWidgets.QCheckBox("This state is an expression")
        self._is_expression_widget.setToolTip("If enabled, the state uses an expression to derive its value.  If not set, a default value on start can be set.")
        self._is_expression_widget.setChecked(self.data.isExpression)
        self._is_expression_widget.clicked.connect(self._is_expression_changed)

        self._expression_widget = QDataLineEdit()
        self._expression_widget.setText(state.expression)
        self._expression_widget.textChanged.connect(self._expression_changed)

        self._test_widget = QtWidgets.QPushButton("Test")
        self._test_widget.setToolTip("Tests the state expression")
        self._test_widget.clicked.connect(self._test_expression)
        self._test_widget.setEnabled(bool(state.expression))

        self._description_widget = QDataLineEdit()
        self._description_widget.setText(state._description)
        self._description_widget.textChanged.connect(self._description_changed)

        self._autorelease_widget = QDataCheckbox(
            "Autorelease",
            value=state.autorelease,
            callback=self._handle_autorelease_changed,
        )
        self._autorelease_delay_widget = QFloatLineEdit(
            min_range=0,
            max_range=1000,
            step=0.1,
            value=state.autorelease_delay,
            callback=self._handle_autorelease_delay_changed,
        )
        self._autorelease_mode_widget = QDataComboBox()
        modes = [
            ("Toggle", "toggle"),
            ("On", "on"),
            ("Off", "off"),
        ]
        for mode, data in modes:
            self._autorelease_mode_widget.addItem(mode, data)

        index = self._autorelease_mode_widget.findData(self.data.autorelease_mode)
        if index != -1:
            self._autorelease_mode_widget.setCurrentIndex(index)

        self._autorelease_mode_widget.currentIndexChanged.connect(self._handle_autorelease_mode_changed)

        self._autorelease_trigger_mode_widget = QDataComboBox()
        modes = [
            ("Any", "any"),
            ("On", "on"),
            ("Off", "off"),
        ]
        for mode, data in modes:
            self._autorelease_trigger_mode_widget.addItem(mode, data)

        index = self._autorelease_trigger_mode_widget.findData(self.data.autorelease_trigger_mode)

        if index != -1:
            self._autorelease_trigger_mode_widget.setCurrentIndex(index)

        self._autorelease_trigger_mode_widget.currentIndexChanged.connect(self._handle_autorelease_trigger_mode_changed)

        widgets = [
            "Delay (s):",
            self._autorelease_delay_widget,
        ]

        r1_widget = getHContainer(widgets, widget_only=True)

        widgets = [
            "Set Value:",
            self._autorelease_mode_widget,
        ]

        r2_widget = getHContainer(widgets, widget_only=True)

        widgets = ["Trigger on:", self._autorelease_trigger_mode_widget]

        r3_widget = getHContainer(widgets, widget_only=True)

        widgets = [r1_widget, r2_widget, r3_widget]

        self._autorelease_options_container_widget = getVContainer(widgets, left_margin=12, widget_only=True)

        widgets = [self._autorelease_widget, self._autorelease_options_container_widget]

        self._autorelease_container_widget = getVContainer(widgets, widget_only=True)

        self._exclusive_widget = QDataCheckbox(
            "Mutually exclusive",
            value=self._exclusive_enabled,
            callback=self._handle_exclusive_changed,
        )
        self._exclusive_widget.setToolTip(
            "When this state turns On, selected peer states are forced Off. The same exclusive group is written to every selected peer."
        )
        self._exclusive_summary_widget = QtWidgets.QLabel("")
        self._exclusive_summary_widget.setWordWrap(True)
        self._exclusive_select_widget = QtWidgets.QPushButton("Select…")
        self._exclusive_select_widget.setToolTip("Choose which states are mutually exclusive with this one.")
        self._exclusive_select_widget.clicked.connect(self._open_exclusive_picker)
        self._exclusive_options_widget = getHContainer(
            [self._exclusive_summary_widget, self._exclusive_select_widget],
            widget_only=True,
        )
        self._exclusive_container_widget = getVContainer(
            [self._exclusive_widget, self._exclusive_options_widget],
            widget_only=True,
        )
        self._refresh_exclusive_summary()

        self._status_widget = QWarningWidget()

        self._cm = StateCategories()

        selected_index = None
        self._category_selector_widget: QtWidgets.QComboBox = self._cm.getSelector()  # self._category_changed_cb)

        # update selector when categories change
        el.state_category_add.connect(self._category_change_cb)
        el.state_category_delete.connect(self._category_change_cb)
        el.state_category_name_change.connect(self._category_change_cb)

        if self.data.category:
            index = self._category_selector_widget.findData(self.data.category)
            if selected_index is None and index != -1:
                with QtCore.QSignalBlocker(self._category_selector_widget):
                    selected_index = index
                    self._category_selector_widget.setCurrentIndex(index)

        self._category_config_widget = QtWidgets.QPushButton()
        self._category_config_widget.setIcon(Icons.gearIcon())
        self._category_config_widget.setMaximumWidth(24)
        self._category_config_widget.clicked.connect(self._category_config_cb)
        self._category_config_widget.setToolTip("Edit categories")

        category_widget = getHContainer(
            [self._category_selector_widget, self._category_config_widget],
            widget_only=True,
        )

        row = 0
        col = 0
        self._config_layout.addWidget(QtWidgets.QLabel("Name:"), row, col)
        self._config_layout.addWidget(self._name_widget, row, col + 1)

        row += 1
        self._config_layout.addWidget(QtWidgets.QLabel("Description:"), row, col)
        self._config_layout.addWidget(self._description_widget, row, col + 1)

        row += 1
        self._config_layout.addWidget(QtWidgets.QLabel("Category:"), row, col)
        self._config_layout.addWidget(category_widget, row, col + 1)

        row += 1
        self._config_layout.addWidget(self._is_expression_widget, row, col, 1, -1)

        row += 1
        self._expression_container_widget = getHContainer(
            [self._expression_widget, self._test_widget],
            "Expression:",
            widget_only=True,
        )
        self._config_layout.addWidget(self._expression_container_widget, row, col, 1, -1)

        row += 1
        self._config_layout.addWidget(self._autorelease_container_widget, row, col, 1, -1)

        row += 1
        self._config_layout.addWidget(self._exclusive_container_widget, row, col, 1, -1)

        row += 1

        self._default_on_widget = QDataRadioButton("On", True)
        self._default_on_widget.setToolTip("If checked, the state will default to Active/On/Pressed")
        self._default_off_widget = QDataRadioButton("Off", False)
        self._default_on_widget.setToolTip("If checked, the state will default to Inactive/Off/Released")
        if state.default_value:
            self._default_on_widget.setChecked(True)
        else:
            self._default_off_widget.setChecked(True)
        self._default_off_widget.clicked.connect(self._default_changed)
        self._default_on_widget.clicked.connect(self._default_changed)

        self._default_container_widget = getHContainer(
            [self._default_on_widget, self._default_off_widget],
            "Default State:",
            widget_only=True,
        )
        self._config_layout.addWidget(self._default_container_widget, row, col, 1, -1)

        main_layout.addWidget(self._config_widget)

        main_layout.addWidget(self._status_widget)

        # state attributes section
        self._attributes_widget = StateAttributeEditorWidget(self.data)
        main_layout.addWidget(QtWidgets.QLabel("Attributes:"))
        main_layout.addWidget(self._attributes_widget)

        # dialog ok/cancel buttons section
        main_layout.addWidget(QHorizontalLine())
        self.ok_widget = QDataPushButton("Ok")
        self.ok_widget.clicked.connect(self._ok_button_cb)

        self.cancel_widget = QDataPushButton("Cancel")
        self.cancel_widget.clicked.connect(self._cancel_button_cb)

        button_container = getHContainer(["||", self.ok_widget, self.cancel_widget], widget_only=True, auto_size=True)

        main_layout.addWidget(button_container)

        self._update_ui()

    @property
    def editMode(self) -> bool:
        """true if the dialog was called in edit mode"""
        return self._is_edit

    @QtCore.Slot(bool)
    def _handle_autorelease_changed(self, checked: bool):
        self.data.autorelease = checked
        self._update_ui()

    @QtCore.Slot()
    def _handle_autorelease_mode_changed(self):
        self.data.autorelease_mode = self._autorelease_mode_widget.currentData()

    @QtCore.Slot()
    def _handle_autorelease_trigger_mode_changed(self):
        self.data.autorelease_trigger_mode = self._autorelease_trigger_mode_widget.currentData()

    def _handle_autorelease_delay_changed(self, value):
        self.data.autorelease_delay = value

    @QtCore.Slot(bool)
    def _handle_exclusive_changed(self, checked: bool):
        self._exclusive_enabled = bool(checked)
        if not self._exclusive_enabled:
            self._exclusive_keys = []
        self._refresh_exclusive_summary()
        self._update_ui()

    def _refresh_exclusive_summary(self):
        if not self._exclusive_enabled:
            self._exclusive_summary_widget.setText("")
            return
        if self._exclusive_keys:
            self._exclusive_summary_widget.setText(", ".join(self._exclusive_keys))
        else:
            self._exclusive_summary_widget.setText("None selected")

    def _open_exclusive_picker(self):
        dialog = StateExclusivePickerDialog(self.data.key, self._exclusive_keys, parent=self)
        if dialog.exec() == QtWidgets.QDialog.Accepted:
            self._exclusive_keys = dialog.selected_keys()
            self._exclusive_enabled = True
            with QtCore.QSignalBlocker(self._exclusive_widget):
                self._exclusive_widget.setChecked(True)
            self._refresh_exclusive_summary()
            self._update_ui()
        gremlin.util.delete_widget(dialog)

    def _set_status(self, text: str):
        """sets the status text"""
        self._status_widget.setText(text)
        self._update_ui()

    def _clear_status(self):
        """clears and hides the status text"""
        self._set_status(None)

    def category(self) -> StateCategory:
        """gets the current selected category"""
        return self._category_selector_widget.currentData()

    def _category_config_cb(self):
        self._category_dialog = StateCategoryConfigDialog()
        self._category_dialog.accepted.connect(self._category_dialog_ok)
        self._category_dialog.rejected.connect(self._handle_category_dialog_rejected)
        self._category_dialog.show()

    def _category_dialog_ok(self):
        """called when category data changes"""
        selected_category = self._category_dialog.category()
        self._cm.updateSelector(self._category_selector_widget)
        if selected_category:
            index = self._category_selector_widget.findData(selected_category)
            if index != -1:
                self._category_selector_widget.setCurrentIndex(index)

        gremlin.util.delete_widget(self._category_dialog)
        self._category_dialog = None

    def _handle_category_dialog_rejected(self):
        gremlin.util.delete_widget(self._category_dialog)
        self._category_dialog = None

    def _category_change_cb(self, category):
        """category was changed"""
        if not Shiboken.isValid(self._category_selector_widget):
            return
        self._cm.updateSelector(self._category_selector_widget)
        index = self._category_selector_widget.findData(category)
        if index == -1:
            # pick the default
            default_category = self._cm.default()
            index = self._category_selector_widget.findData(default_category)
        if index != -1:
            self._category_selector_widget.setCurrentIndex(index)

    def _validate(self):
        sd = StateData()
        msg = None
        key = self.data.key

        # blank
        enabled = bool(key)
        if not enabled:
            msg = "Name cannot be blank."

        # words
        if re.search(r"\s", key):
            enabled = False
            msg = "Name cannot include spaces"

        if enabled:
            state = sd.getState(self.data.key)
            if state and self.ref_data and state != self.ref_data:
                enabled = False
                msg = "Name is not case sensitive and must be unique."
        # check against reserved keywords
        if enabled and key in ("and", "or", "not", "xor"):
            enabled = False
            msg = "Name cannot be a reserved keyword."

        self.ok_widget.setEnabled(enabled)
        self._set_status(msg)

    @QtCore.Slot()
    def _name_changed(self):
        self.data.key = self._name_widget.text()
        self._validate()

    @QtCore.Slot()
    def _description_changed(self):
        description = self._description_widget.text()
        self.data.setDescription(description)

    @QtCore.Slot(bool)
    def _is_expression_changed(self, checked: bool):
        self.data.isExpression = checked
        self._update_ui()

    @QtCore.Slot()
    def _expression_changed(self):
        self.data.expression = self._expression_widget.text()
        self._test_widget.setEnabled(bool(self.data.expression))

    @QtCore.Slot()
    def _test_expression(self):
        value, is_error, error_msg = self.data.evaluate(as_tuple=True, force=True)
        value_str = "On (true/1)" if value else ("Off (false/0)")
        msg = error_msg if is_error else f"Result: {value_str}"
        MessageBox(title="Expression Evaluation", prompt=msg, is_warning=is_error)

    @QtCore.Slot(bool)
    def _default_changed(self, checked: bool):
        widget = self.sender()
        self.data.default_value = widget.data

    def _ok_button_cb(self):
        """ok button pressed"""
        # ensure the item is unique and not already used
        is_expression = False
        if self.data.expression:
            _, is_error, error_msg = self.data.evaluate(as_tuple=True, force=True)
            if is_error:
                MessageBox(
                    title="Expression Evaluation Error",
                    prompt=error_msg,
                    is_warning=is_error,
                )
                return
            is_expression = True

        key = self.data.key

        # update category if changed
        category = self._category_selector_widget.currentData()
        self.data.setCategory(category)

        if key:
            key_low = self.data.key.casefold().strip()
            if key_low:
                # validate if not editing
                if not self._is_edit and not is_expression:
                    id = self.data.id
                    sc = StateData()
                    data = sc.getStates()
                    states = [item.key for item in data.values() if item.id != id and key_low == item.key]
                    if states:
                        MessageBox(
                            title="State Error",
                            prompt=f"[{key}] is already defined as a state.\nState names must be unique and are not case sensitive.",
                        )
                        return

                if self.data.isExpression or not self._exclusive_enabled:
                    self.data.exclusive_keys = []
                else:
                    self.data.exclusive_keys = list(self._exclusive_keys)

                gremlin.shared_state.pop_suspend_highlighting()
                self.accept()
        else:
            MessageBox(title="State Error", prompt="A state name is required.")

    def _cancel_button_cb(self):
        """cancel button pressed"""
        gremlin.shared_state.pop_suspend_highlighting()
        self.reject()

    def _update_ui(self):
        """updates the dialog controls based on options"""
        expression_visible = self.data.isExpression
        self._expression_container_widget.setVisible(expression_visible)
        self._default_container_widget.setVisible(not expression_visible)
        self._status_widget.setVisible(bool(self._status_widget.text()))

        if expression_visible:
            self._autorelease_container_widget.setVisible(False)
            self._exclusive_container_widget.setVisible(False)

        else:
            self._autorelease_container_widget.setVisible(True)
            visible = self.data.autorelease
            self._autorelease_options_container_widget.setVisible(visible)
            self._exclusive_container_widget.setVisible(True)
            self._exclusive_options_widget.setVisible(self._exclusive_enabled)
            self._exclusive_select_widget.setEnabled(self._exclusive_enabled)


class StateFilterCountWidget(QtWidgets.QLabel):
    """shows filtered vs total state counts for a model"""

    def __init__(self, model=None, filter=StateInputItemModel.DEFAULT_FILTER, prefix: str | None = None, suffix: str | None = None, parent=None):
        super().__init__(parent)
        self._model = None
        self._filter = filter
        self._prefix = prefix
        self._suffix = suffix
        self._visible_count = None
        self.setModel(model)

    def setModel(self, model):
        if self._model is not None:
            self._model.removeCallback(self._handle_model_changed)
        self._model = model
        if model is not None:
            model.addCallback(self._handle_model_changed)
        self.updateCounts()

    def setFilter(self, filter):
        self._filter = filter
        self.updateCounts()

    def _handle_model_changed(self, data=None, force=False):
        gremlin.util.InvokeUiMethod(self.updateCounts)

    def setSuffix(self, suffix: str):
        """sets the suffix (optional) = None to clear"""
        self._suffix = suffix
        self.updateCounts()

    def setPrefix(self, prefix: str):
        """sets the prefix (optional) = None to clear"""
        self._prefix = prefix
        self.updateCounts()

    def setVisibleCount(self, count=None):
        self._visible_count = count
        self.updateCounts()

    def updateCounts(self):
        if not Shiboken.isValid(self):
            return
        model = self._model
        if model is None:
            self.setText("")
            return
        count = self._visible_count
        if count is None:
            count = model.count(filter=self._filter)
        total = model.rows()  # total items in the model
        if total == 0:
            self.setText("")
            return
        self.setText(f"<i>({self._prefix + ' ' if self._prefix else ''}showing {count:,} of {total:,}{' ' + self._suffix if self._suffix else ''})</i>")


class StateFilterWidget(FilterControlWidget):
    changed = QtCore.Signal()  # fires when the filter is changed

    def __init__(
        self, model: StateInputItemModel, profile=None, count_widget: StateFilterCountWidget = None, filter=StateInputItemModel.DEFAULT_FILTER, parent=None
    ):
        super().__init__(parent)
        self.model = None
        self.filter = filter  # filter to use on the model
        self.layout().setContentsMargins(0, 0, 0, 0)
        self.setSizePolicy(QtWidgets.QSizePolicy.Policy.Preferred, QtWidgets.QSizePolicy.Policy.Maximum)
        self.count_widget = count_widget
        self._last_hash = None  # tracks changes in the returned data

        if model:
            self.setModel(model)

        # hook the model filters
        self.searchChanged.connect(self.setSearchString)
        self.categoryChanged.connect(self.setCategory)
        self.attributesChanged.connect(self.setActiveAttributes)

        if profile:
            self.setProfile(profile.profile_file)

    def setModel(self, model: StateInputItemModel):
        """updates the state input model to use for the fitler"""
        if model != self.model:
            self._last_hash = None  # reset tracker
            if self.model is not None:
                self.model.unregisterFilteredDataChangeCallback(self.updateFilter)
            self.model = model
            if self.count_widget is not None:
                self.count_widget.setModel(model)
            if model:
                items = self.model.unfilteredItemsList()
                syslog.info(f"StateFilterWidget: setting input items [{len(items)}] found")
                self.setInputItems(items)
                self.model.registerFilteredDataChangeCallback(self.updateFilter)

    def ensureItems(self):
        if self.model and len(self.input_items) == 0:
            items = self.model.unfilteredItemsList()
            # syslog.info(f"StateFilterWidget: ensuring input items [{len(items)}] found")
            self.setInputItems(items)

    def setSearchString(self, search: str):
        if self.model is None:
            return
        self.model.setSearchString(search, filter=self.filter, emit=False)
        self.updateFilter()

    def setCategory(self, category: str | StateCategory):
        if self.model is None:
            return
        if isinstance(category, StateCategory):
            category = category.name
        self.model.setCategory(category, filter=self.filter, emit=False)
        self.updateFilter()

    def setActiveAttributes(self, attributes: list[str]):
        if self.model is None:
            return
        self.model.setActiveAttributes(attributes, filter=self.filter, emit=False)
        self.updateFilter()

    def updateFilter(self, force=False):
        if self.model is None:
            return
        # look for a change
        current_hash = self.model.hashKey(filter=self.filter)
        if not force and current_hash == self._last_hash:
            return
        self.ensureItems()
        self._last_hash = current_hash

        self.updateCounts()
        self.changed.emit()

    def updateCounts(self):
        if self.count_widget is not None:
            self.count_widget.updateCounts()


class StateRepeaterButton(QDataPushButton):
    """state repeater - hooks the state"""

    def __init__(self, state, callback=None, parent=None):
        super().__init__(state.key, parent=parent, data=state)

        font_size = int(gremlin.config.Configuration().input_viewer_button_size)
        self.setCheckable(True)
        css = Color().cssStateButton(font_size)
        cssAlternate = Color().cssStateExpressionButton(font_size)
        self.data = state
        if not state:
            syslog.warning("StateRepeater: State is not provided, setting checked to False")
            self.setChecked(False)
            return

        if state.expression:
            self.setEnabled(False)
            self.setStyleSheet(cssAlternate)
            self.setToolTip(f"State [{state.key}]\nExpression [{state.expression}]")
        else:
            self.setStyleSheet(css)
            self.setToolTip(f"State [{state.key}]")

        if isinstance(state.value, bool):
            self.setChecked(state.value)
        else:
            syslog.warning(f"StateRepeater: State value is not a boolean, converting to bool: state: [{state.key}] value: [{state.value}]")
            self.setChecked(bool(state.value))
        self.setCallback(callback)

    def toggle(self, emit=False):
        """toggle the repeater state"""
        self.setState(not self.isChecked(), emit)

    def setState(self, value: bool, emit=False):
        """sets the state of the repeater"""
        if emit:
            # fire the signal when checked
            self.setChecked(value)
        else:
            # block the signal
            with QtCore.QSignalBlocker(self):
                self.setChecked(value)


class StateVisualizerWidget(AbstractPaginatedView):
    """state visualization widget - input viewer"""

    VISUALIZER_FILTER = "visualizer"
    PAGE_SIZE_PRESETS = gremlin.config.STATE_VISUALIZER_PAGE_SIZES
    PAGE_SIZE_SETTING = "state_visualizer_page_size"

    def __init__(self, parent=None):
        config = gremlin.config.Configuration()
        self._rolling_updates = config.state_visualizer_rolling_updates
        self._observed_states = {}
        self._recent_states = {}  # insertion order, oldest update first
        self._rolling_filter = set()

        # Keep the viewer's model independent of the States tab and its lifetime.
        profile = gremlin.shared_state.current_profile
        model = StateInputItemModel(profile, custom_load_handler=self._load_states)
        model.registerFilter(self.VISUALIZER_FILTER)
        super().__init__(model=model, parent=parent)

        # self.setSizePolicy(QtWidgets.QSizePolicy.Policy.Expanding, QtWidgets.QSizePolicy.Policy.Minimum)

        self.initialized = False

        self.widgets = []
        self.main_layout = QtWidgets.QVBoxLayout(self)
        self.main_layout.setContentsMargins(0, 0, 0, 0)

        self.main_layout.addWidget(QtWidgets.QLabel("Profile States:"))

        self._widget_list = []  # list of widgets to include in max height computation

        config.changed.connect(self._config_changed)

        self._hooked = False

        self._state_buttons = {}  # holds the buttons created for each state

        # self.group_widget = QGroupBox("States")
        self.group_widget = QWidget()
        group_layout = QVBoxLayout(self.group_widget)

        count_widget = StateFilterCountWidget(filter=self.VISUALIZER_FILTER, suffix="states")

        self._state_filter_widget = StateFilterWidget(model=self.model, profile=profile, count_widget=count_widget, filter=self.VISUALIZER_FILTER)
        self._state_filter_widget.changed.connect(self._populateState_ui)  # update on filter change

        filter_container = getHContainer([self._state_filter_widget], widget_only=True)

        widgets = [filter_container, QHorizontalLine()]
        container = getHContainer(widgets, widget_only=True)
        self._widget_list.append(container)
        self.main_layout.addWidget(container)

        current_size = config.input_viewer_button_size
        font_sizes = (("small", 12), ("medium", 16), ("large", 20))
        self._rolling_widget = QDataCheckbox("Rolling Updates")
        self._rolling_widget.setToolTip("Show recently changed states with the newest last.")
        self._rolling_widget.setChecked(self._rolling_updates)
        self._rolling_widget.toggled.connect(self._set_rolling_updates)
        widgets = [count_widget, "|", self._rolling_widget, "|", "Button size:"]
        for label, size in font_sizes:
            rb = QDataRadioButton(label, size)
            if current_size == size:
                rb.setChecked(True)
                self._row_height = size + 4
            rb.clicked.connect(self._font_size_cb)
            widgets.append(rb)

        widgets.append("||")

        widget = getHContainer(widgets, widget_only=True)
        group_layout.addWidget(widget)

        self._pagination = PaginationWidget(self)
        group_layout.addWidget(self._pagination)
        self._button_widget = QWidget()
        self._button_layout = QFlowLayout(self._button_widget)

        group_layout.addWidget(self._button_widget)

        self.main_layout.addWidget(self.group_widget)

        self.model.applyFilter(filter=self.VISUALIZER_FILTER, emit=True)
        self._state_filter_widget.updateFilter()
        if self._rolling_updates:
            filtered = self.model.getFilteredItems(filter=self.VISUALIZER_FILTER)
            self._recent_states = {state.id: state for state in islice(filtered, self.page_size) if state.value is not None}
        self.initialized = True
        self._populateState_ui()
        StateData().crud.connect(self._state_crud)

    @staticmethod
    def _load_states(model):
        """Load profile states without requiring the States configuration tab."""
        # Reset this view's data without announcing deletion of profile inputs.
        AbstractCallbackModel.clear(model, emit=False)
        states = StateData().getStates()
        model.setItems((states[key] for key in sorted(states)), emit=False)

    def _handle_model_changed(self, data=None, force=False):
        # update the data
        if self.initialized:
            gremlin.util.InvokeUiMethod(self._populateState_ui)

    def _cleanup_ui(self):
        model = self.model
        if model is None:
            return
        self.initialized = False
        self.unhook()
        self._state_filter_widget.changed.disconnect(self._populateState_ui)  # disconnect filter change signal
        self._observe_states(())
        self._recent_states.clear()
        self._clear_state_buttons()
        self._pagination._cleanup_ui()
        self._state_filter_widget.setModel(None)
        self.setModel(None)
        model.dispose()
        StateData().crud.disconnect(self._state_crud)
        config = gremlin.config.Configuration()
        config.changed.disconnect(self._config_changed)

    def _observe_states(self, states):
        observed = {state.id: state for state in states}
        for state_id, state in self._observed_states.items():
            if observed.get(state_id) is not state:
                state.changed.disconnect(self._state_changed)
                self._recent_states.pop(state_id, None)
        for state_id, state in observed.items():
            if self._observed_states.get(state_id) is not state:
                state.changed.connect(self._state_changed)
        self._observed_states = observed

    def _clear_state_buttons(self):
        self._state_buttons.clear()
        gremlin.util.clear_layout(self._button_layout)

    @QtCore.Slot(bool)
    def _set_rolling_updates(self, enabled):
        self._rolling_updates = enabled
        self._recent_states = {button.data.id: button.data for button in self._state_buttons.values()} if enabled else {}
        gremlin.config.Configuration().state_visualizer_rolling_updates = enabled
        self._populateState_ui()

    @property
    def page_count(self) -> int:
        return 1 if self._rolling_updates else super().page_count

    @QtCore.Slot()
    def _font_size_cb(self):
        widget = self.sender()
        size = widget.data
        config = gremlin.config.Configuration()
        config.input_viewer_button_size = size
        self._row_height = size + 4
        self.reloadStates()

    def buttonWidget(self):
        return self._button_widget

    def _handle_filter_callback(self, item, filter):
        self.reloadStates()

    def populateState(self):
        """reloads profile state data in the UI"""
        self.reloadStates()

    def reloadStates(self):
        """reloads profile state data in the UI"""
        gremlin.util.InvokeUiMethod(self._reload_states_ui)

    def _reload_states_ui(self):
        if not self.initialized or not Shiboken.isValid(self):
            return
        self.initialized = False
        try:
            self.model.refresh()
            self._state_filter_widget.setInputItems(self.model.unfilteredItemsList())
            self._state_filter_widget.updateFilter(force=True)
        finally:
            self.initialized = True
        self._populateState_ui()

    def _item_count(self) -> int:
        return self.model.count(filter=self.VISUALIZER_FILTER) if self.model is not None else 0

    def setPageSize(self, size: int):
        if isinstance(size, int) and size in self.PAGE_SIZE_PRESETS:
            super().setPageSize(size)

    def redraw(self, force=False):
        gremlin.util.InvokeUiMethod(self._populateState_ui)

    def _filter_data(self, input_item, filter) -> bool:
        """custom filter handler - true if the data is included in the filter, false otherwise"""
        import fnmatch

        key_filter = self._state_filter_widget.filter
        if not key_filter:
            return True  # ok
        item: StateInputItem = input_item.input_id
        key = item.key
        if not key:
            # no key = match
            return True

        key = item.key.casefold().strip()
        if key_filter in key:
            return True
        return fnmatch.fnmatch(key, key_filter)

    def _populateState_ui(self):
        """loads or reloads states"""
        if not self.initialized or not self._button_widget or not Shiboken.isValid(self._button_widget):
            return

        # syslog.info(f"State Visualizer: populate state UI - width: {self.size().width()}")

        layout = self._button_layout  # layout that holds the state buttons
        config = gremlin.config.Configuration()
        verbose = config.verbose_mode_state
        # verbose = True

        self._clear_state_buttons()
        self._pagination.refresh()

        state_count = self.unfilteredCount()
        has_states = state_count > 0
        self._state_filter_widget.setVisible(has_states)

        if self._rolling_updates:
            self._observe_states(self.model.getUnfilteredItems())
            self._rolling_filter = {state.id for state in self.model.getFilteredItems(filter=self.VISUALIZER_FILTER)}
            self._render_rolling_states()
            return

        self._state_filter_widget.count_widget.setVisibleCount()
        start, end = self.pageRange()
        if verbose:
            syslog.info(f"viewer state: {end - start} items on this page, total states: {state_count}")

        if start < end:
            for index in range(start, end):
                state = self.model.filteredData(index, filter=self.VISUALIZER_FILTER)
                if state.value is None:
                    syslog.warning(f"viewer state: bad state data for state: {state.key} id [{state.id}] - null value - skipping display")
                    continue

                btn = StateRepeaterButton(state, callback=self._state_toggle)

                if verbose:
                    syslog.info(f"viewer state: {state.key}  value: {state.value}")

                layout.addWidget(btn)

                if state.key in self._state_buttons:
                    # remove the prior button reference
                    gremlin.util.delete_widget(self._state_buttons[state.key])

                self._state_buttons[state.key] = btn

        else:
            icon = Icons.warningIcon(Color().yellowColor())
            stub = f"Showing 0 out of {state_count}" if has_states else "No states available"
            widget = QWarningWidget(stub, icon=icon)
            layout.addWidget(widget)

        self._observe_states(btn.data for btn in self._state_buttons.values())
        self.updateLayout()

    def _render_rolling_states(self, changed=None):
        recent = (state for state_id, state in reversed(self._recent_states.items()) if state_id in self._rolling_filter)
        visible = list(islice(recent, self.page_size))[::-1]
        self._state_filter_widget.count_widget.setVisibleCount(len(visible))

        layout = self._button_layout
        if not visible:
            text = "No state updates yet" if self.unfilteredCount() else "No states available"
            layout.addWidget(QWarningWidget(text, icon=Icons.warningIcon(Color().yellowColor())))
        else:
            if not self._state_buttons:
                gremlin.util.clear_layout(layout)  # remove the empty message
            previous = self._state_buttons
            self._state_buttons = {}
            for state in visible:
                button = previous.pop(state.key, None)
                if button is None:
                    button = StateRepeaterButton(state, callback=self._state_toggle)
                else:
                    layout.removeWidget(button)
                    if state is changed:
                        button.setState(state.value)
                layout.addWidget(button)
                self._state_buttons[state.key] = button
            for button in previous.values():
                layout.removeWidget(button)
                button.hide()
                button.deleteLater()
        self.updateLayout()

    def updateLayout(self):
        """coerce QT into correct height information -  update the height for the flow layout - this is tricky because the flow layout adjusts based on width and contents which is dynamic"""
        self.adjustSize()

    @QtCore.Slot(object)
    def _category_filter_changed(self, category):
        """called when the state category filter is changed"""
        self.reloadStates()

    def _state_changed(self, state):
        # state changed received - ensure on UI thread
        gremlin.util.InvokeUiMethod(self._state_changed_ui, state)

    def _state_changed_ui(self, state):
        """called on state changes"""
        if not self.initialized or self._observed_states.get(state.id) is not state:
            return
        if self._rolling_updates:
            self._recent_states.pop(state.id, None)
            self._recent_states[state.id] = state
            if state.id in self._rolling_filter:
                last_button = next(reversed(self._state_buttons.values()), None)
                if last_button is not None and last_button.data is state:
                    last_button.setState(state.value)
                else:
                    self._render_rolling_states(changed=state)
            return
        verbose = gremlin.config.Configuration().verbose_mode_state
        if verbose:
            syslog.info(f"State Visualizer: state {state.key} changed {state.value}")
        if state.key in self._state_buttons:
            widget = self._state_buttons[state.key]
            if Shiboken.isValid(widget):
                widget.setState(state.value)
        else:
            if verbose:
                syslog.warning(f"State Visualizer: state {state.key} widget not found")

    @QtCore.Slot(str, object)
    def _config_changed(self, key, value):
        if key == "input_viewer_button_size":
            self.reloadStates()

    @QtCore.Slot()
    def _state_toggle(self, widget):
        state = widget.data
        key = state.key
        verbose = gremlin.config.Configuration().verbose_mode_state
        if verbose:
            syslog.info("-" * 50)
            syslog.info(f"Viewer: state {state.key} toggle")
        sc = gremlin.ui.state_device.StateData()
        sc.toggle(key)

    @QtCore.Slot()
    def _state_crud(self):
        # called on state create/add/remove/edit
        self.reloadStates()

    def unhook(self):
        """unhooks events"""
        if not self._hooked:
            return
        vis_type = self.vis_type
        el = gremlin.event_handler.EventListener()
        match vis_type:
            case gremlin.types.VisualizationType.State:
                el.joystick_event.disconnect(self._state_update)

        self._hooked = False


class StateDeviceTabWidget(gremlin.input_item.BaseDeviceTabWidget):
    """Widget used to configure state change actions"""

    # IMPORTANT: MUST BE A DID FORMATTED ID ON CUSTOM INPUTS
    device_guid = gremlin.shared_state.state_tab_guid

    def __init__(
        self,
        profile: gremlin.base_profile.Profile,
        mode: str,
        object_name="State Device",
        parent=None,
    ):
        """Creates a new object instance.

        :param profile profile data of the entire device
        :param current_mode currently active mode
        :param parent the parent of this widget
        """

        device = gremlin.joystick_handling.getDevice(self.device_guid)
        super().__init__(
            device=device,
            profile=profile,
            mode=mode,
            object_name=object_name,
            custom_input_widget_callback=self._custom_widget_handler,
            blank_input_message="Please add a state.",
            parent=parent,
        )

        self._widget_map = {}

        button_container_widget = QtWidgets.QWidget()
        button_container_layout = QtWidgets.QHBoxLayout(button_container_widget)

        config = gremlin.config.Configuration()

        # lock widget
        lock_widget = QInputLockWidget(data=self.device_guid)
        count_widget = StateFilterCountWidget()
        widget = getHContainer(["State Inputs", count_widget, "||", lock_widget], widget_only=True)
        self.addLeftPanelHeaderWidget(widget)

        if config.show_container_id:
            device = gremlin.joystick_handling.get_device(self.device_guid)
            width = get_text_width(gremlin.util.get_guid())
            line_edit = QDataLineEdit()
            line_edit.setText(device.device_id)
            line_edit.setReadOnly(True)
            line_edit.setMinimumWidth(width)
            widget = getGridContainer(line_edit, "Device ID:", widget_only=True)
            self.addLeftPanelHeaderWidget(widget)
            w1 = widget

            line_edit = QDataLineEdit()
            line_edit.setText(device.name)
            line_edit.setReadOnly(True)
            line_edit.setMinimumWidth(width)
            widget = getGridContainer(line_edit, "Device Name:", widget_only=True)
            self.addLeftPanelHeaderWidget(widget)
            w2 = widget

            synchronize_grids([w1, w2])

        self._filter = gremlin.util.decorate_filter(config.state_filter)
        self._category_filter = config.state_category_filter

        # data model
        self.model = StateInputItemModel(
            profile,
            custom_load_handler=self._load_handler,
            custom_filter_handler=self._filter_data,
            item_changed_handler=self.onItemChanged,
        )

        self.model.pushSuspend()

        self.setInputItemListModel(self.model)

        profile = gremlin.shared_state.current_profile
        self._filter_widget = StateFilterWidget(self.model, profile=profile, count_widget=count_widget)
        self._filter_widget.changed.connect(self._handle_filter_changed)

        self.addLeftPanelHeaderWidget(self._filter_widget)

        # clear and add buttons to add/clear all states
        clear_button = ConfirmPushButton("Clear", show_callback=self._show_clear_cb)
        icon = Icons.trashIcon()
        clear_button.setIcon(icon)
        clear_button.setToolTip("Deletes all states")
        clear_button.confirmed.connect(self._confirm_clear_inputs_cb)
        button_container_layout.addWidget(clear_button)

        test_button = QDataPushButton("Test", callback=self._test_input_cb)
        button_container_layout.addWidget(test_button)

        # right align
        button_container_layout.addStretch(1)

        # sort states
        sort_button = QtWidgets.QPushButton("Sort")
        icon = Icons.sortIcon()
        sort_button.setIcon(icon)
        sort_button.clicked.connect(self._sort_input_cb)
        button_container_layout.addWidget(sort_button)

        # Key add button
        add_button = QtWidgets.QPushButton("Add")
        add_button.setToolTip("Adds a new state to the profile")
        icon = Icons.addIcon()
        add_button.setIcon(icon)
        add_button.clicked.connect(self._add_input_cb)

        button_container_layout.addWidget(add_button)

        # Handle user interaction
        self.addLeftPanelHeaderWidget(button_container_widget)

        self.inputItemListModel.refresh()

        # refresh on configuration change
        el = gremlin.event_handler.EventListener()
        # lock all inputs
        el.lock_inputs.connect(self._handle_lock_inputs)
        el.unlock_inputs.connect(self._handle_unlock_inputs)
        el.find_next.connect(self._handle_find_next)
        el.state_added.connect(self._handle_state_added)

        self.model.popSuspend()

        # tell the UI items that depend on the state model it changed
        el.state_model_change.emit(self.model)

    def _handle_filter_changed(self):
        if self.inputItemListView:
            self.inputItemListView.redraw()

    def ensureLoaded(self):
        super().ensureLoaded()
        # model_count = self.model.unfilteredCount()
        filter_count = len(self._filter_widget.input_items)
        # syslog.info(f"Model count: {model_count}, Filter count: {filter_count}")
        if filter_count == 0:
            # sync the data
            self._filter_widget.updateFilter()

    def _cleanup_ui(self):
        """called when the state device UI is being cleaned up"""

        self._widget_map.clear()
        self._filter_widget.changed.disconnect(self._handle_filter_changed)
        self._filter_widget.setModel(None)
        # self._filter_widget.select.disconnect(self._select_input_item_cb)

        self._filter_widget = None
        self._filter = None

        super()._cleanup_ui()

        el = gremlin.event_handler.EventListener()
        for signal, slot in (
            (el.lock_inputs, self._handle_lock_inputs),
            (el.unlock_inputs, self._handle_unlock_inputs),
            (el.find_next, self._handle_find_next),
            (el.state_added, self._handle_state_added),
        ):
            try:
                signal.disconnect(slot)
            except Exception:  # noqa: BLE001, S110
                pass

    def _handle_state_added(self, state):
        """called when a new state is added"""
        self.inputItemListModel.refresh()

    def onItemChanged(self, model, index, new_item, old_item, operation):
        redraw = False
        sd = StateData()
        match operation:
            case "add":
                # handle add operation
                sd.add(new_item)
                redraw = True
            case "remove":
                sd.remove(old_item)
                redraw = True
        if redraw:
            self.inputItemListView.redraw()  # tell the list it needs to update on add/remove operations

    def _test_input_cb(self):
        """called when the test button is pressed"""
        syslog.info("Test input callback triggered")
        # add random states

        def randomName(min_len=5, max_len=15):
            import string

            length = random.randint(min_len, max_len)
            letters = string.ascii_letters + string.digits
            return "".join(random.choices(letters, k=length))

        sd = self.profile.state
        count = 70
        self.inputItemListModel.pushSuspend()
        for i in range(count):  # add 50 random states
            key = randomName()
            state = sd.register(key)
            input_item = StateInputItem(key, data=state)
            self.inputItemListModel.add(input_item)
        self.inputItemListModel.popSuspend()

    def _load_handler(self, model: StateInputItemModel, emit=True) -> bool:
        """called when the data model for the input list needs to be updated - refreshes the model view"""
        state = self.profile.state
        self._input_items = {}

        keys = [key for key in state]
        keys.sort()

        model.pushSuspend()
        model.clear(emit=False)

        config = gremlin.config.Configuration()
        is_filter = config.state_filter_enabled

        cm = StateCategories()
        default_category = cm.default()
        category = None
        if is_filter:
            category_id = self._category_filter
            category = cm.findById(category_id)
            if not category:
                category = default_category

        for key in keys:
            data = state[key]
            if category and data.guid != model.revealed_input_guid:
                # apply filter
                item_category = data.category if data.category else default_category
                if item_category != category:
                    continue  # filter out

            self._input_items[key] = data

        model.setItems(self._input_items.values(), emit=False)
        model.popSuspend()

        changed = bool(self._input_items)
        if changed and emit:
            model.trigger()  # causes an update
        return changed

    def _filter_data(self, input_item, filter) -> bool:
        """custom filter handler - true if the data is included in the filter, false otherwise"""
        import fnmatch

        if not self._filter:
            return True  # ok
        item = getattr(input_item, "input_id", input_item)
        key = getattr(item, "key", None)
        if not key:
            # no key = match
            return True

        key = str(key).casefold().strip()
        if self._filter in key:
            return True
        return fnmatch.fnmatch(key, self._filter)

    def onInputListViewCreated(self):
        """called when list view is created"""
        self.inputItemListView.item_edit.connect(self._edit_item_cb)
        self.inputItemListView.item_closed.connect(self._close_item_cb)

    def onInputListViewRemoved(self):
        """called when list view is removed"""
        self.inputItemListView.item_edit.disconnect(self._edit_item_cb)
        self.inputItemListView.item_closed.disconnect(self._close_item_cb)

    def _handle_model_changed_cb(self, data=None, force: bool = False):
        """called when the model changes"""
        self._filter_widget.updateCounts()

    @property
    def inputCount(self) -> int:
        """number of inputs in the device"""
        return self.inputItemListModel.rows()

    @property
    def inputWidgetCount(self) -> int:
        """number of input widgets currently in the device"""
        return self.inputItemListView.count()

    def _handle_lock_inputs(self, data):
        gremlin.util.InvokeUiMethod(self._handle_lock_inputs_ui, data)  # ensure on UI thread

    def _handle_unlock_inputs(self, data):
        gremlin.util.InvokeUiMethod(self._handle_unlock_inputs_ui, data)  # ensure on UI thread

    def _handle_find_next(self):
        """finds the next item"""
        if gremlin.shared_state.current_tab_device_guid == gremlin.shared_state.state_tab_id:
            term = gremlin.config.Configuration().state_last_search_term  # last search term
            if term:
                gremlin.util.InvokeUiMethod(self._filter_widget.find_next, term)

    def _handle_lock_inputs_ui(self, data):
        """lock all inputs event"""

        if Shiboken.isValid(self) and data == self.device_guid:
            # ours
            self.setUpdatesEnabled(False)
            for input_item in self.inputItemListModel.getFilteredItems():
                input_item.locked = True
            self.setUpdatesEnabled(True)

    def _handle_unlock_inputs_ui(self, data):
        """unlock all inputs event"""
        if Shiboken.isValid(self) and data == self.device_guid:
            # ours
            self.setUpdatesEnabled(False)
            for input_item in self.inputItemListModel.getFilteredItems():
                input_item.locked = False
            self.setUpdatesEnabled(True)

    def _show_clear_cb(self):
        return self.inputItemListModel.rows() > 0

    def _config_changed_cb(self):
        gremlin.util.InvokeUiMethod(self._config_changed_ui)

    def _config_changed_ui(self):
        """called when configuraition has changed"""
        gremlin.util.assert_ui_thread()
        self.refresh()

    @QtCore.Slot(bool)
    def _filter_enabled_changed(self, is_filter):
        config = gremlin.config.Configuration()
        config.state_filter_enabled = is_filter
        self._filter_widget.setEnabled(is_filter)
        self.refresh()

    @QtCore.Slot(StateCategory)
    def _category_filter_changed(self, category):
        """called when the state category filter is changed"""
        self._category_filter = category
        self.refresh()

    def _filter_changed(self, filter):
        """called when the filter changes"""
        self._filter = gremlin.util.decorate_filter(filter)
        self.inputItemListModel.refresh(emit=False)
        self.inputItemListModel.applyFilter()
        self._filter_widget.updateCounts()

    @QtCore.Slot()
    def _find_input_cb(self):
        """finds a state"""
        name, ok = QtWidgets.QInputDialog.getText(self, "State Lookup", "Search for:")
        if ok:
            sc = StateData()
            if sc.exists(name):
                data = sc.getState(name)
                index = self._index_for_key(data)
                self.inputItemListView._select_item_ui(index, True)
            else:
                MessageBox(prompt=f"State [{name}] not found.")

    @QtCore.Slot()
    def _add_input_cb(self):
        """Adds a new state to the inputs list ADD STATE"""
        input_item = StateInputItem()
        input_item.suppressEvents()

        self._edit_dialog = StateInputConfigDialog(input_item, None, edit_mode=False, parent=self)
        self._edit_dialog.accepted.connect(self._dialog_ok_confirm_cb)
        self._edit_dialog.rejected.connect(self._dialog_cancel_cb)
        gremlin.util.centerDialog(self._edit_dialog)
        self._edit_dialog.showNormal()

    def _edit_item_cb(self, widget, index, input_item):
        """edit the state"""
        tmp_input_item = input_item.clone()
        tmp_input_item.suppressEvents()
        self._edit_dialog = StateInputConfigDialog(tmp_input_item, input_item, edit_mode=True, parent=self)
        self._edit_dialog.accepted.connect(self._dialog_ok_confirm_cb)
        self._edit_dialog.rejected.connect(self._dialog_cancel_cb)
        gremlin.util.centerDialog(self._edit_dialog)
        self._edit_dialog.showNormal()

    def _dialog_cancel_cb(self):
        gremlin.util.delete_widget(self._edit_dialog)
        self._edit_dialog = None

    def _dialog_ok_confirm_cb(self):
        """called when edit dialog closes with ok on a new state"""
        try:
            verbose = gremlin.config.Configuration().verbose_mode_state
            edit_mode = self._edit_dialog.editMode

            edited_input_item = self._edit_dialog.data
            input_item = self._edit_dialog.ref_data if edit_mode else edited_input_item

            sd = StateData()

            if not edit_mode:
                # add the new state
                index = self.inputItemListModel.add(input_item)
                if verbose:
                    syslog.info(f"adding id: [{input_item.id}]  key: [{input_item.key}] at index [{index}]")

                # change the state
                sd.add(edited_input_item)
                if edited_input_item.isExpression or not edited_input_item.exclusive_keys:
                    sd.clear_exclusive_group(edited_input_item)
                else:
                    sd.set_exclusive_group(edited_input_item, edited_input_item.exclusive_keys)
                self._filter_widget.updateCounts()

            else:
                # edit an existing state

                index = self.inputItemListModel.indexOf(input_item)
                assert index != -1, "Reference input is missing from model"
                if verbose:
                    syslog.info(f"modifying id: [{input_item.id}]  key: [{edited_input_item.key}] at index [{index}]")

                # copy changed data
                input_item.enableEvents()
                category = self._edit_dialog.category()
                input_item.setCategory(category)
                input_item.key = edited_input_item.key
                input_item.setDescription(edited_input_item.description)
                input_item.default_value = edited_input_item.default_value
                input_item.isExpression = edited_input_item.isExpression
                input_item.expression = edited_input_item.expression

                attributes = edited_input_item.getAttributes()
                input_item.setAttributes(attributes)

                input_item.autorelease = edited_input_item.autorelease
                input_item.autorelease_delay = edited_input_item.autorelease_delay
                input_item.autorelease_mode = edited_input_item.autorelease_mode
                input_item.autorelease_trigger_mode = edited_input_item.autorelease_trigger_mode

                if input_item.isExpression or not edited_input_item.exclusive_keys:
                    sd.clear_exclusive_group(input_item)
                else:
                    sd.set_exclusive_group(input_item, edited_input_item.exclusive_keys)

                # List view reuses the existing card when the model identity is
                # unchanged, so name/description/category must be applied in place.
                card = input_item.getInputWidget()
                if card is None:
                    card = self.inputItemListView.getWidgetAt(index)
                self._apply_state_list_card(card, input_item)

                self.inputItemListModel.refresh()
                self._filter_widget.updateCounts()

            index = self.inputItemListView.indexOf(input_item)
            if index < 0:
                index = self.inputItemListModel.indexOf(input_item)
            syslog.info(f"selecting state index: [{index}] for [{input_item.input_id}]")
            if index >= 0:
                self.selectInputItemIndex(index)

            el = gremlin.event_handler.EventListener()
            el.device_mapping_changed.emit(self._device_id)
        finally:
            gremlin.util.delete_widget(self._edit_dialog)
            self._edit_dialog = None
            self.inputItemListView.redraw()

    def _sort_input_cb(self):
        """sorts states by key name"""

        if not self.inputItemListModel.rows():
            # nothing to sort
            return

        # current selection (so we can select the item that was selected if the order changes)
        index = self._last_selected_index
        current_selection = None
        if index != -1:
            current_selection = self.inputItemListModel.data(index)

        self.inputItemListModel.sort(self._sort_callback)
        self.inputItemListView.redraw()

        if current_selection:
            # reselect the saved item
            new_index = self.inputItemListModel.indexOf(current_selection)
            if new_index >= 0:
                self.selectInputItemIndex(new_index)

    def _sort_callback(self, items: list):
        """callback for sorting inputs in this device — returns sorted items"""
        items = list(items)

        def _key(item):
            state = getattr(item, "input_id", item)
            key = getattr(state, "key", None)
            return key.casefold() if key else ""

        items.sort(key=_key)
        return items

    def _close_item_cb(self, widget, index, data):
        """called when the close button is clicked"""
        key = self.getRegisteredKeyIndex(index)
        self.unregisterWidget(key)
        if not self.inputItemListModel.rows():
            # display blank page if no item left
            self._blank_input()

    def _confirm_clear_inputs_cb(self):
        """clears all input keys"""
        sd = StateData()
        sd.clear()
        profile = gremlin.shared_state.current_profile
        profile.state.clear()

        self.inputItemListModel.clear()

        self._filter_widget.updateCounts()

        # add a blank input configuration if nothing is selected - the configuration widget is always the second widget of the main layout
        self._blank_input()

    def display_name(self, input_id):
        """returns the name for the given input ID"""
        return input_id.display_name

    def _state_list_title(self, input_item: StateInputItem) -> str:
        if gremlin.config.Configuration().show_container_id:
            return f"State: [{input_item.key}] [{input_item.id}]"
        return f"State: [{input_item.key}]"

    def _apply_state_list_card(self, widget, input_item: StateInputItem):
        """Paint name/description/category/default onto an existing list card."""
        if widget is None or not Shiboken.isValid(widget):
            return
        widget.setTitle(self._state_list_title(input_item))
        widget.clearWidgets()
        if input_item.description:
            widget.addWidget(QtWidgets.QLabel(f"{input_item.description}"))
        category_name = input_item.category_name
        if category_name:
            widget.addWidget(QtWidgets.QLabel(f"Category:  <b>{category_name}</b>"))

        attributes = input_item.attributes
        attribute_description = []
        attribute_text = None

        if attributes:
            # Use inline styles to zero out default block margins
            attribute_description = ["<p style='margin: 0;'>Attributes:</p><ul style='margin-top: 0; margin-bottom: 0;'>"]
            attribute_description.extend([f"<li>{key}</li>" for key in attributes])
            attribute_description.append("</ul>")
            attribute_text = "".join(attribute_description)

        if attribute_text:
            label = QtWidgets.QLabel(attribute_text)
            label.setTextFormat(QtCore.Qt.RichText)
            widget.addWidget(label)

        if input_item.expression:
            icon = Icons.calculateIcon(Color().expressionColor())
            expression_widget = QIconLabel(icon, input_item.expression, data=input_item)
            widget.addWidget(expression_widget)
            StateData().expression_changed.connect(self._create_expression_update_callback(input_item, expression_widget))
        else:
            widget.addWidget(QtWidgets.QLabel(f"Default: <b>{input_item.display_value}</b>"))

    def _index_for_key(self, input_id):
        """returns the index of the selected input id"""
        current_mode = gremlin.shared_state.edit_mode
        mode = self.profile.modes[current_mode]
        sorted_keys = list(mode.config[InputType.State].keys())
        return sorted_keys.index(input_id)

    def getWidgetKey(self, input_type, input_id):
        """gets the content widget compound key for the item / input combination"""
        return (self._device_guid, input_type, input_id)

    def _select_input_item_cb(self, input_item, emit=True):
        """select by input"""
        input_id = input_item.input_id
        index = self.inputItemListModel.indexOf(input_id)
        if index == -1:
            self.clearFilter()
            index = self.inputItemListModel.indexOf(input_id)
        if index != -1:
            self.selectInputItemIndex(index)

    def clearFilter(self):
        """clears the current data filter"""
        self._filter_widget.clearFilter()
        self.inputItemListModel.refresh()

    def revealFilteredInput(self, input_item: StateInputItem) -> int:
        """Show a requested state alongside the states matching the active filter."""
        if not isinstance(input_item, StateInputItem):
            return -1
        model = self.inputItemListModel
        model.revealed_input_guid = input_item.guid
        model.refresh(emit=False)
        model.applyFilter()
        self._filter_widget.updateCounts()
        return model.indexOf(input_item)

    def _custom_filter_handler(self, data) -> bool:
        """evaluates if the item should be included or not based on current input filters"""
        return True

    def _custom_widget_handler(self, list_view, index: int, identifier, data, parent=None):
        """creates a widget for the input

        the widget must have a selected property
        :param list_view The list view control the widget to create belongs to
        :param index The index in the list starting at 0 being the top item
        :param identifier the InpuIdentifier for the input list
        :param data the data associated with this input item

        """

        assert isinstance(data, StateInputItem), f"Unexpected type in widget handler - expected StateInputItem and got [{type(data).__name__}]"

        widget = StateInputItemWidget(
            input_item=identifier.input_item,
            populate_ui_callback=self._populate_input_widget_ui,
            mapping_changed_callback=self._update_input_widget,
            confirm_delete_callback=self._handle_confirm_delete,
            config_external=True,
            parent=parent,
            data=data,
        )
        widget._identifier = data
        widget.create_action_icons(data)
        input_item: StateInputItem = data

        widget.enable_edit()
        widget.enable_close()
        self._apply_state_list_card(widget, input_item)
        widget.setIcon("mdi.state-machine")

        # remember what widget is at what index
        widget.index = index
        return widget

    def _handle_confirm_delete(self, input_item: gremlin.input_item.InputItem):
        """confirms if a state can be deleted"""
        state: StateInputItem = input_item.input_id
        sd = StateData()
        is_used, usage_list = sd.isUsed(state, True)
        if is_used:
            title = f"<h2>Unable to remove state <b>[{state.key}]</b></h2>"
            msg = "Please remove references to this state in the profile before removing it.<br>"
            msg += "<h3>Usage Instances:</h3><ul>"
            for entry in usage_list:
                msg += f"<li>{entry}</li>"
            msg += "</ul><br>"

            icon = Icons.warningIcon()
            pixmap = icon.pixmap(48)
            msgbox = QtWidgets.QMessageBox()
            msgbox.setWindowTitle("Notice")
            msgbox.setIconPixmap(pixmap)
            msgbox.setInformativeText(msg)
            msgbox.setText(title)
            msgbox.setStandardButtons(QtWidgets.QMessageBox.StandardButton.Ok)
            msgbox.exec()

            return False
        return True

    def _create_expression_update_callback(self, state, widget):
        return lambda: gremlin.util.InvokeUiMethod(self._change_expression_callback_ui, state, widget)

    def _change_expression_callback(self, state, widget):
        gremlin.util.InvokeUiMethod(self._change_expression_callback_ui, state, widget)

    def _change_expression_callback_ui(self, state, widget):
        if Shiboken.isValid(widget) and widget.data.input_id == state:
            widget.setText(state.expression)

    def _set_status(self, widget, icon=None, status=None, use_qta=True, color=None):
        """sets the status of an input widget"""
        status_widget = widget.findChild(QIconLabel, "status")
        if color:
            status_widget.setIcon(icon, use_qta=use_qta, color=color)
        else:
            status_widget.setIcon(icon, use_qta=use_qta)

        status_widget.setText(status)
        status_widget.setVisible(status is not None)

    def _update_input_widget(self, input_widget, container_widget):
        """called when the widget has to update itself on a data change"""

    def _populate_input_widget_ui(self, input_widget, container_widget, data=None):
        """called when a button is created for custom content"""
        layout = QtWidgets.QVBoxLayout(container_widget)
        status_widget = QIconLabel()
        status_widget.setObjectName("status")
        layout.addWidget(status_widget)
        self._update_input_widget(input_widget, container_widget)

    def _index_for_key(self, input_id):
        """returns the index of the selected input id"""
        sd = StateData()
        return sd.index(input_id)

    def _create_change_cb(self, index):
        """Creates a callback handling content changes.

        :param index the index of the content being changed
        :return callback function redrawing changed content
        """
        return lambda: self.inputItemListModel.refresh()

    def set_mode(self, mode):
        """changes the mode of the tab"""
        self.current_mode = mode

        self.inputItemListModel.mode = mode

        # self.inputItemListView.select_item(-1)
        if gremlin.shared_state.isDeviceTabActive(self.device_guid):
            self.inputItemListModel.refresh()
            self.selectInputItemIndex(self._last_selected_index)


_state_categories = StateCategories()
_state_data = StateData()
_category_validator = CategoryValidator()
